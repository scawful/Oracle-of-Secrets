#!/usr/bin/env python3
"""Compiled 65816 LakeSnes tests for Minish Cap Roc's Feather Somersault Flip.

Assembles the real Items/jump_feather.asm (Bank $5F + Data/graphics/link/feather_flip.4bpp)
and real Items/gust_jar.asm (Bank $34 GustJar_NmiUpload -> FeatherFlip_NmiUpload tail-call)
into a synthetic 4 MiB LoROM image and executes real 65816 instructions on LakeSnes.

Covers:
  1. Art generator --check & 4BPP SP-7 Mail palette invariants (0..14, Mail indices 9..12)
  2. 16-bit MC Link Roc's Feather takeoff, 29-frame somersault timeline across all 4
     directions (Down, Up, Left, Right w/ H-flip), OAM slot layout, Shield suppression,
     bit-exact 128 B NMI VRAM upload into $4000/$4100, dropable VRAM safety, and clean
     restoration on landing
  3. Early termination on touchdown bounce ($02C6), landing ($5D=$00), enemy knockback
     ($4D=$01), pit fall ($5B!=0), or plunging into deep water ($5D=$04/$0345=1)
  4. GBC Link form (!CurrentMask=$06 / $BC=$3B / $02E0=1) completely bypasses the
     somersault flip and keeps existing jump physics & frames untouched (0 OAM / 0 DMA)
  5. All Masks ($01-$05, $07-$09 Epona), Swimming ($5D=$04), and King of Red Lions mount
     (KORL_Mounted=1) never corrupt VRAM or OAM, even if entered mid-jump
  6. Safe $0E menu overlay hold vs unsafe overlay skip, edge clipping, color-math rooms,
     and Bank $2B zero-byte / Bank $5F wiring contracts
"""
from __future__ import annotations

import ctypes as C
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

TESTS_DIR = Path(__file__).resolve().parent
ROOT = TESTS_DIR.parent
if str(TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(TESTS_DIR))
if str(ROOT / "Scripts/Generate") not in sys.path:
    sys.path.insert(0, str(ROOT / "Scripts/Generate"))

from _lakesnes_cache import find_lakesnes as _cache_find_lakesnes, load_lakesnes_lib  # noqa: E402
from d4_compiled_fight_check import Cpu, Fixture  # noqa: E402
import build_feather_flip_art as flip_art  # noqa: E402


def find_lakesnes() -> Path:
    path = _cache_find_lakesnes(root=ROOT, required=True)
    assert path is not None
    return path


# Exact transient WRAM addresses from Core/symbols.asm & Items/jump_feather.asm
FEATHER_MARKER = 0x7FF3F4
FEATHER_TIMER = 0x7FF3F6
FEATHER_FRAME = 0x7FF3F7
FEATHER_DIR = 0x7FF3F8
FEATHER_ACTIVE = 0x7FF3F9
FLIP_ROLL_TAG = 0x7FF3BB
FEATHER_MAGIC = 0x464C
FEATHER_DURATION = 29

KORL_MOUNTED = 0x7FF3D4
KORL_MARKER = 0x7FF3E2
KORL_MAGIC = 0x4B4C

IN_CUTSCENE = 0x7E037B  # matches Core/ram.asm InCutScene symbol in fixture

# Vanilla stub targets
STUB_RESET_SWIM = 0x07983A
STUB_FINAL_ADJ = 0x0DAA18
STUB_OAM_A = 0x0DBA80
STUB_OAM_B = 0x0DBA84
STUB_OAM_C = 0x0DBA88
STUB_OAM_D = 0x0DBA8C
STUB_OW_TILE_ACT = 0x1BBD7A
STUB_CANCEL_DASH = 0x0790B0
STUB_SPR_EXEC_SINGLE = 0x0684DA

# Protected Page 0 OBJ VRAM word ranges (must NEVER be touched by FeatherFlip_NmiUpload!)
# Link Head ($4000..$401F / $4100..$411F) + Link Body ($4020..$403F / $4120..$413F) are owned
# by Link and automatically restored by vanilla NMI ($008A0C) on landing.
PROTECTED_VRAM_RANGES = [
    ("Link Aux top ($04)", 0x4040, 0x4050),
    ("Link Aux bot ($14)", 0x4140, 0x4150),
    ("Sword top ($05/$06)", 0x4050, 0x4070),
    ("Sword bot ($15/$16)", 0x4150, 0x4170),
    ("Shield/DekuWings/GustJar top ($07)", 0x4070, 0x4080),
    ("Shield/DekuWings/GustJar bot ($17)", 0x4170, 0x4180),
    ("Rupee top ($0B)", 0x40B0, 0x40C0),
    ("Rupee bot ($1B)", 0x41B0, 0x41C0),
    ("Receipt/Bird top ($0E-$0F)", 0x40E0, 0x4100),
    ("Receipt/Bird bot ($1E-$1F)", 0x41E0, 0x4200),
    ("Follower/P2 top ($20-$25)", 0x4200, 0x4260),
    ("Follower/P2 bot ($30-$35)", 0x4300, 0x4360),
    ("Boomerang top ($26)", 0x4260, 0x4280),
    ("Boomerang bot ($36)", 0x4360, 0x4380),
    ("Shadow/Heart top ($28-$29)", 0x4280, 0x42A0),
    ("Shadow/Heart bot ($38-$39)", 0x4380, 0x43A0),
    ("Arrows top ($2A-$2D)", 0x42A0, 0x42E0),
    ("Arrows bot ($3A-$3D)", 0x43A0, 0x43E0),
    ("Bombchu top ($2E-$2F)", 0x42E0, 0x4300),
    ("Bombchu bot ($3E-$3F)", 0x43E0, 0x4400),
]

EXPECTED_TIMELINE = [
    0, 0, 0,
    1, 1, 1, 1, 1,
    2, 2, 2, 2, 2,
    3, 3, 3, 3, 3, 3,
    4, 4, 4, 4, 4,
    0, 0, 0, 0, 0,
]


def _assemble_feather_rom(folder: Path) -> tuple[bytes, dict[str, int]]:
    folder.mkdir(parents=True, exist_ok=True)
    # 4 MiB LoROM image covering Banks $00..$7F (including Bank $5F at PC $2F8000!)
    image = bytearray(b"\xFF" * 0x400000)

    def put_rom(snes_addr: int, data: bytes) -> None:
        pc = ((snes_addr >> 16) & 0x7F) * 0x8000 + (snes_addr & 0x7FFF)
        image[pc : pc + len(data)] = data

    # Preimages asserted by Items/jump_feather.asm
    put_rom(0x0DA94B, bytes.fromhex("C2 30 A6 72"))
    put_rom(0x008A5C, bytes.fromhex("A9 7E 8D 04 43"))  # vanilla $008A5C Link DMA continuation
    # Vanilla LinkOAM_ElfBufferOffsetPointers ($0DA114) -> SetA=$A128, SetB=$A138
    put_rom(0x0DA114, bytes.fromhex("28 A1 38 A1"))
    # Minimal SetA/SetB OAM byte offset tables at $0DA128/$0DA138 (Head slot at +$00 / +$08)
    put_rom(0x0DA128, bytes([0x00, 0x08, 0x10, 0x18] * 4))
    put_rom(0x0DA138, bytes([0x04, 0x0C, 0x14, 0x1C] * 4))

    # Preimages asserted by Items/gust_jar.asm
    put_rom(0x0DA435, bytes.fromhex("8C 54 03 C0 05"))
    put_rom(0x0683A1, bytes.fromhex("8E A0 0F 20 E2 84"))
    put_rom(0x08832D, bytes.fromhex("8E A0 0F BD 4A 0C"))
    put_rom(STUB_SPR_EXEC_SINGLE, bytes.fromhex("6B"))
    # Vanilla Link_ResetSwimmingState ($07983A) stubbed as RTL ($6B)
    put_rom(STUB_RESET_SWIM, bytes.fromhex("6B"))

    rom_path = folder / "feather_fixture.sfc"
    rom_path.write_bytes(image)

    asm = folder / "feather_fixture.asm"
    asm.write_text(
        f"""lorom
!DISABLE_ITEMS = 0
!LOG_ITEMS = 0
macro log_end(name, flag)
endmacro
macro a8()
  SEP #$20
endmacro
macro a16()
  REP #$20
endmacro
macro m8()
  SEP #$20
endmacro
macro m16()
  REP #$20
endmacro

; Core symbols matching Core/symbols.asm & Core/ram.asm
!CurrentMask = $02B2
!LinkGraphics = $BC
InCutScene = $7E037B
Link_ResetSwimmingState = ${STUB_RESET_SWIM:06X}
SwitchHookOwned = $7EF3AE
ItemBindingButton = $7E02B6
GameState = $7EF3C5
CameraCache = $7E0618
Link_CancelDash = ${STUB_CANCEL_DASH:06X}
Sprite_IceBlock = $D5
Sprite_SwapDiamond = $D6
!Stone_Marker = $E6
SprY = $0D00
SprX = $0D10
SprYH = $0D20
SprXH = $0D30
SprYSpeed = $0D40
SprXSpeed = $0D50
SprYRound = $0D60
SprXRound = $0D70
SprFrame = $0D90
SprState = $0DD0
SprTimerA = $0DF0
SprType = $0E20
SprSubtype = $0E30
SprNbrOAM = $0E40
SprHealth = $0E50
SprGfxProps = $0E60
SprRecoil = $0EA0
SprFloor = $0F20
SprYRecoil = $0F30
SprXRecoil = $0F40
SprHitbox = $0F60
SprHeight = $0F70
SprTimerF = $0F80
SprStunTimer = $0B58
SprDefl = $0CAA
SprMiscA = $0DA0
SprMiscC = $0DC0
SprDeath = $0E80
SprBulletproof = $0BA0
Stone_SwitchX = $2B8000
Stone_SwitchY = $2B8008
Ancilla_CheckSpriteCollision_long = $088D68
ApplyLinksMovementToCamera = $028053
Overworld_OperateCameraScroll_Long = $028053
SpriteSFX_QueueSFX2WithPan = $028053
Sprite_GetTileAttr = $028053

; Assemble real Items/jump_feather.asm (defines !FEATHER_FLIP_DEFINED = 1 in Bank $5F!)
incsrc "{(ROOT / 'Items/jump_feather.asm').as_posix()}"

; Assemble real Items/gust_jar.asm AFTER jump_feather.asm (chains GustJar_NmiUpload -> FeatherFlip_NmiUpload!)
incsrc "{(ROOT / 'Items/gust_jar.asm').as_posix()}"

; Harness wrapper for testing LinkOAM_DrawPose ($0DA94B) hook cleanly from LakeSnes:
; Calls the actual 4-byte JSL at $0DA94B, then records whether it returned to vanilla
; continuation ($0DA94F -> Test_PoseVanilla = 1) or jumped to LinkOAM_RunFinalAdjustments
; ($0DAA18 -> Test_PoseFlipDrawn = 1).
org $0DA94F
  SEP #$30
  LDA.b #$01 : STA.l $7E1F90 ; Test_PoseVanillaFlag
  TXA : STA.l $7E1F92        ; captured X (low byte)
  RTL

org ${STUB_FINAL_ADJ:06X}
  SEP #$30
  LDA.b #$01 : STA.l $7E1F91 ; Test_PoseFlipFlag
  RTL

; $008A0C In-Place Link DMA Prefix continuation harnesses (installed AFTER jump_feather.asm preimage assert):
; $008A12 = vanilla native fallback (expects VMADDR=$4100, FlipRoll_UploadedTag=$FF)
org $008A12
  LDA.b #$01 : STA.l $7E1F93 ; Test_DmaNative8A12
  RTL

; $008A5C = vanilla Sword/Shield/Rupee continuation (expects VMADDR=$4050, X=$0040, M8/X16/DB00)
org $008A5C
  LDA.b #$01 : STA.l $7E1F94 ; Test_DmaCont8A5C
  STX.w $1F96                ; capture 16-bit X
  RTL
"""
    )

    res = subprocess.run(
        [
            "asar",
            "--no-title-check",
            "--fix-checksum=off",
            "--symbols=wla",
            f"-I{ROOT}",
            f"-I{ROOT / 'Items'}",
            str(asm),
            str(rom_path),
        ],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
    )
    assert res.returncode == 0, f"asar failed:\n{res.stdout}\n{res.stderr}"
    labels = {
        m[3]: int(m[1] + m[2], 16)
        for m in re.finditer(
            r"(?m)^([\da-fA-F]{2}):([\da-fA-F]{4}) (\S+)$",
            rom_path.with_suffix(".sym").read_text(),
        )
    }
    return rom_path.read_bytes(), labels


class FeatherFlipFixture(Fixture):
    def __init__(self, lib, rom: bytes, labels: dict[str, int]):
        super().__init__(lib, rom, labels)
        self.stubs = {
            STUB_RESET_SWIM: "reset_swim",
            STUB_OAM_A: "oam_a",
            STUB_OAM_B: "oam_b",
            STUB_OAM_C: "oam_c",
            STUB_OAM_D: "oam_d",
            STUB_OW_TILE_ACT: "ow_tile_act",
            STUB_CANCEL_DASH: "cancel_dash",
            STUB_SPR_EXEC_SINGLE: "spr_exec_single",
        }
        self.reset_swim_calls = 0
        self.hw_regs: dict[int, int] = {
            0x2116: 0,
            0x2117: 0,
            0x4302: 0,
            0x4303: 0,
            0x4304: 0x7E,
            0x4305: 0,
            0x4306: 0,
        }
        self.vram = bytearray(0x10000)
        self.dma_transfers: list[tuple[int, int, int, bytes]] = []  # (vram_word, src_snes, size, payload)
        self.cpu.db = 0x07

    def write(self, addr: int, val: int) -> None:
        bank = (addr >> 16) & 0xFF
        off = addr & 0xFFFF
        if bank in (0x00, 0x7E) or (bank < 0x40 and off < 0x6000):
            if off in (0x2116, 0x2117, 0x4302, 0x4303, 0x4304, 0x4305, 0x4306):
                self.hw_regs[off] = val & 0xFF
                return
            if off == 0x420B:
                if val & 0x01:
                    vm = self.hw_regs[0x2116] | (self.hw_regs[0x2117] << 8)
                    src_lo = self.hw_regs[0x4302] | (self.hw_regs[0x4303] << 8)
                    src_bank = self.hw_regs[0x4304]
                    size = self.hw_regs[0x4305] | (self.hw_regs[0x4306] << 8)
                    if size == 0:
                        size = 0x10000
                    payload = bytes(self.read((src_bank << 16) | ((src_lo + i) & 0xFFFF)) for i in range(size))
                    vbyte = (vm * 2) & 0xFFFF
                    self.vram[vbyte : vbyte + size] = payload
                    self.dma_transfers.append((vm, (src_bank << 16) | src_lo, size, payload))
                    # Hardware-accurate $4302/$2116 auto-increment
                    new_src = (src_lo + size) & 0xFFFF
                    self.hw_regs[0x4302] = new_src & 0xFF
                    self.hw_regs[0x4303] = (new_src >> 8) & 0xFF
                    new_vm = (vm + (size // 2)) & 0xFFFF
                    self.hw_regs[0x2116] = new_vm & 0xFF
                    self.hw_regs[0x2117] = (new_vm >> 8) & 0xFF
                    self.hw_regs[0x4305] = 0
                    self.hw_regs[0x4306] = 0
                return
        super().write(addr, val)

    def stub(self, name: str) -> None:
        if name == "reset_swim":
            self.reset_swim_calls += 1

    def set_word(self, addr: int, val: int) -> None:
        self.put(addr, val & 0xFF)
        self.put(addr + 1, (val >> 8) & 0xFF)

    def get_word(self, addr: int) -> int:
        return self.get(addr) | (self.get(addr + 1) << 8)

    def init_mc_link_gameplay(
        self,
        facing: int = 0x02,
        module: int = 0x09,
        sx: int = 120,
        sy: int = 96,
        cam_x: int = 0x0100,
        cam_y: int = 0x0200,
    ) -> None:
        """Configure clean 16-bit Minish Cap Human Link on ground in active gameplay."""
        self.put(0x10, module)      # Module ($07 UW / $09 OW / $0B Special OW)
        self.put(0x11, 0x00)        # Submodule 0
        self.put(0x1B, 0x00 if module != 0x07 else 0x01)
        self.put(0x02B2, 0x00)      # !CurrentMask = Human 16-bit Link
        self.put(0xBC, 0x10)        # !LinkGraphics = Bank $10 (mc_link_sheet)
        self.put(0x02E0, 0x00)      # Not bunny
        self.put(0x5D, 0x00)        # LinkState_Default
        self.put(0x4D, 0x00)
        self.put(0x46, 0x00)
        self.put(0x5B, 0x00)
        self.put(0x02C6, 0x00)      # Bounce counter 0
        self.put(0x0345, 0x00)      # Not in deep water
        self.put(IN_CUTSCENE, 0x00)
        self.put(0x2F, facing)      # LinkFaceDir
        self.put(0x24, 0x00)        # AirZ = 0
        self.put(0x25, 0x00)
        self.put(0x4B, 0x00)        # Visible
        self.set_word(0xE2, cam_x)
        self.set_word(0xE8, cam_y)
        self.set_word(0x22, cam_x + sx)
        self.set_word(0x20, cam_y + sy)
        self.put(0x64, 0x00)
        self.put(0x65, 0x20)        # Standard OBJ priority 2
        self.set_word(0x0346, 0x0E00)  # Normal SP-7 palette ($0347 = $0E)
        self.set_word(0x0352, 0x0020)  # Player OAM buffer base
        self.put(0x72, 0x00)        # SetA
        self.put(0x04, 0x00)        # Slot index 0 -> +$00 -> OAM offset $0020
        self.put(0x0273, 0x00)      # GustJarState = idle
        self.put(KORL_MOUNTED, 0x00)
        self.set_word(KORL_MARKER, KORL_MAGIC)
        # Sentinel-fill Link's OAM region so we can verify exact writes
        for off in range(0x0000, 0x0060):
            self.put(0x0800 + off, 0xAA)
        for off in range(0x0000, 0x0018):
            self.put(0x0A20 + off, 0x55)

    def run_jsl(
        self,
        label_or_addr: str | int,
        *,
        db: int = 0x07,
        m16: bool = False,
        x16: bool = False,
        a: int = 0,
        x: int = 0,
        y: int = 0,
        limit: int = 20000,
    ) -> bool:
        """Execute a JSL target and return Carry flag."""
        c = self.cpu
        c.db = db
        c.dp = 0
        c.mf = not m16
        c.xf = not x16
        c.a = a & (0xFFFF if m16 else 0xFF)
        c.x = x & (0xFFFF if x16 else 0xFF)
        c.y = y & (0xFFFF if x16 else 0xFF)
        c.c = False
        target = self.labels[label_or_addr] if isinstance(label_or_addr, str) else label_or_addr
        c.k, c.pc = target >> 16, target & 0xFFFF
        sp = c.sp
        self.put(sp, c.k)
        self.put(sp - 1, 0x6F)
        self.put(sp - 2, 0xFF)
        c.sp -= 3
        sentinel = (target & 0xFF0000) | 0x7000
        for _ in range(limit):
            pc = (c.k << 16) | c.pc
            if pc == sentinel:
                assert c.sp == sp, f"{label_or_addr}: stack imbalance {c.sp:#x} != {sp:#x}"
                assert not self.bad_writes, f"{label_or_addr}: bad writes {self.bad_writes}"
                return bool(c.c)
            if pc in self.stubs:
                self.stub(self.stubs[pc])
            self.lib.cpu_runOpcode(self.p)
        raise AssertionError(f"{label_or_addr}: exceeded {limit} opcodes at {pc:#08x}")

    def run_draw_pose_hook(self) -> tuple[bool, bool]:
        """Run the actual 4-byte JSL hook at $0DA94B (DBR=$0D, M8/X8).
        Returns (flip_drawn, vanilla_taken)."""
        self.put(0x7E1F90, 0x00)
        self.put(0x7E1F91, 0x00)
        self.put(0x7E1F92, 0x00)
        self.run_jsl(0x0DA94B, db=0x0D, m16=False, x16=False)
        return bool(self.get(0x7E1F91)), bool(self.get(0x7E1F90))

    def run_nmi_upload(
        self,
        *,
        entry: str = "GustJar_NmiUpload",
        a: int = 0x5A,
        x: int = 0x1357,
        y: int = 0x2468,
        anim_src: int = 0x9A3C,
    ) -> list[tuple[int, int, int, bytes]]:
        """Run legacy GustJar_NmiUpload -> FeatherFlip_NmiUpload tail chain (must perform 0 flip DMA)."""
        self.dma_transfers.clear()
        self.set_word(0x0ADC, anim_src)
        self.hw_regs[0x4302] = anim_src & 0xFF
        self.hw_regs[0x4303] = (anim_src >> 8) & 0xFF
        self.hw_regs[0x4304] = 0x7E
        self.run_jsl(entry, db=0x00, m16=False, x16=True, a=a, x=x, y=y)
        return list(self.dma_transfers)

    def run_dma_prefix(self) -> tuple[bool, bool, list[tuple[int, int, int, bytes]], int, int]:
        """Run FeatherFlip_LinkDmaPrefix in exact $008A0C entry state (M=8, X=16, DBR=$00, $4304=$10).
        Returns (cont_8a5c, native_8a12, dma_transfers, x_out, vmaddr_out)."""
        self.dma_transfers.clear()
        self.put(0x7E1F93, 0)
        self.put(0x7E1F94, 0)
        self.set_word(0x1F96, 0xBEEF)
        self.hw_regs[0x2116] = 0x00
        self.hw_regs[0x2117] = 0x00
        self.hw_regs[0x4304] = 0x10  # Link GFX bank from $008A01
        self.run_jsl("FeatherFlip_LinkDmaPrefix", db=0x00, m16=False, x16=True, a=0x10, x=0x1234, y=0x5678)
        vm = self.hw_regs[0x2116] | (self.hw_regs[0x2117] << 8)
        return (
            bool(self.get(0x7E1F94)),
            bool(self.get(0x7E1F93)),
            list(self.dma_transfers),
            self.get_word(0x1F96),
            vm,
        )


class FeatherFlipTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory(prefix="oos_feather_flip_")
        d = Path(cls._tmp.name)
        lakesnes = find_lakesnes()
        lib = load_lakesnes_lib(lakesnes=lakesnes, root=ROOT, cpu_cls=Cpu)
        assert lib is not None
        cls.lib = lib
        cls.rom, cls.labels = _assemble_feather_rom(d / "build")
        cls.gfx_bytes = (ROOT / "Data/graphics/link/feather_flip.4bpp").read_bytes()

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmp.cleanup()

    def make_fx(self) -> FeatherFlipFixture:
        return FeatherFlipFixture(self.lib, self.rom, self.labels)

    def assert_no_protected_vram_touched(self, transfers: list[tuple[int, int, int, bytes]]) -> None:
        for vm_start, _src, size, _payload in transfers:
            vm_end = vm_start + (size // 2)
            for name, lo, hi in PROTECTED_VRAM_RANGES:
                overlaps = vm_start < hi and vm_end > lo
                self.assertFalse(
                    overlaps,
                    f"DMA [${vm_start:04X}..${vm_end:04X}) touched protected VRAM {name} [${lo:04X}..${hi:04X})",
                )

    def test_art_generator_and_palette_invariants(self) -> None:
        res = subprocess.run(
            ["python3", str(ROOT / "Scripts/Generate/build_feather_flip_art.py"), "--check"],
            capture_output=True,
            text=True,
        )
        self.assertEqual(res.returncode, 0, f"--check failed:\n{res.stdout}\n{res.stderr}")
        self.assertEqual(len(self.gfx_bytes), 15 * 256)
        self.assertEqual(self.gfx_bytes, flip_art.build_4bpp())

        # Verify every full-scale frame partitions losslessly into 2 x 16x16 tiles,
        # stays strictly within SP-7 indices 0..14 (zero C15), uses Mail shades 9..12,
        # and matches the assembled ASM offset tables bit-for-bit!
        def read_rom_s8(label: str, idx: int) -> int:
            addr = self.labels[label] + idx
            pc = ((addr >> 16) & 0x7F) * 0x8000 + (addr & 0x7FFF)
            v = self.rom[pc]
            return v - 256 if v >= 128 else v

        for idx, spec in enumerate(flip_art.FRAMES):
            grid = flip_art.parse_full_grid(spec)
            t0, t1 = flip_art.split_into_two_tiles(spec)
            used = {v for row in grid for v in row}
            self.assertNotIn(15, used, f"{spec.name} must never use index 15")
            self.assertTrue(used & {9, 10, 11, 12}, f"{spec.name} must use Mail-recolored tunic shades 9..12")
            self.assertIn(5, used, f"{spec.name} must have C05 charcoal outline")
            # True full-scale dimensions (16..20 wide, 17..22 tall)
            self.assertGreaterEqual(len(grid), 17, f"{spec.name} should be full-scale height (>=17px)")
            self.assertGreaterEqual(len(grid[0]), 16, f"{spec.name} should be full-scale width (>=16px)")
            # Both tiles carry opaque pixels (genuine 2-tile full-scale composition)
            self.assertGreater(sum(1 for r in t0 for v in r if v), 0, f"{spec.name} Tile 0 empty")
            self.assertGreater(sum(1 for r in t1 for v in r if v), 0, f"{spec.name} Tile 1 empty")
            # Exact Python <-> ASM signed OAM offset parity
            asm_offs = (
                read_rom_s8("FeatherFlip_Tile0X", idx),
                read_rom_s8("FeatherFlip_Tile0Y", idx),
                read_rom_s8("FeatherFlip_Tile1X", idx),
                read_rom_s8("FeatherFlip_Tile1Y", idx),
            )
            self.assertEqual(asm_offs, spec.oam_offsets, f"{spec.name} ASM offset table drifted from generator")

    def test_16bit_mc_link_somersault_lifecycle_all_4_directions(self) -> None:
        dir_cases = [
            ("Down",  0x02, 0,  0x04, False, 0x00,  0x17),
            ("Up",    0x00, 10, 0x08, False, 0x00,  0xE9),
            ("Left",  0x04, 5,  0x02, False, 0xE9,  0x00),
            ("Right", 0x06, 5,  0x01, True,  0x17,  0x00),
        ]

        for dir_name, facing, dir_base, dpad_bit, expect_hflip, exp_vx, exp_vy in dir_cases:
            with self.subTest(direction=dir_name):
                fx = self.make_fx()
                fx.init_mc_link_gameplay(facing=facing, module=0x09, sx=112, sy=88)
                fx.put(0xF0, dpad_bit)

                # 1. Trigger Roc's Feather jump
                fx.run_jsl("LinkItem_JumpFeather", db=0x07)
                self.assertEqual(fx.get(0x5D), 0x02, "JumpFeather must set $5D=$02")
                self.assertEqual(fx.get(0x4D), 0x02, "JumpFeather must set $4D=$02")
                self.assertEqual(fx.get(0x46), 0x20, "JumpFeather must set $46=$20")
                self.assertEqual(fx.get(0x29), 0x24, "JumpFeather must set $29=$24")
                self.assertEqual(fx.get(0x02C7), 0x24, "JumpFeather must set $02C7=$24")
                self.assertEqual(fx.get(0x28), exp_vx, "Horizontal recoil speed mismatch")
                self.assertEqual(fx.get(0x27), exp_vy, "Vertical recoil speed mismatch")

                # Somersault armed immediately on takeoff!
                self.assertEqual(fx.get_word(FEATHER_MARKER), FEATHER_MAGIC)
                self.assertEqual(fx.get(FEATHER_TIMER), FEATHER_DURATION)
                self.assertEqual(fx.get(FEATHER_DIR), facing)
                self.assertEqual(fx.get(FEATHER_ACTIVE), 1)
                self.assertEqual(fx.get(FEATHER_FRAME), dir_base + EXPECTED_TIMELINE[0])

                # FeatherFlip_IsActive returns C=1 in BOTH M16/X16 (Shield check) and M8/X8!
                self.assertTrue(fx.run_jsl("FeatherFlip_IsActive", db=0x0D, m16=True, x16=True, a=0x1234, x=0x5678, y=0x9ABC))
                self.assertEqual((fx.cpu.a, fx.cpu.x, fx.cpu.y, fx.cpu.mf, fx.cpu.xf), (0x1234, 0x5678, 0x9ABC, False, False))

                # 2. Step across ALL 29 active frames and verify OAM + In-Place $008A0C Prefix DMA!
                prev_uploaded_frame: int | None = None
                upload_frames = 0
                zero_dma_frames = 0
                for step in range(FEATHER_DURATION):
                    exp_frame = dir_base + EXPECTED_TIMELINE[step]
                    self.assertEqual(fx.get(FEATHER_FRAME), exp_frame, f"{dir_name} step {step} frame mismatch")

                    # Simulated parabolic AirZ height during jump arc
                    air_z = max(0, 20 - abs(step - 14))
                    fx.put(0x24, air_z)

                    # OAM Pose hook draws TWO full-scale 16x16 flip tiles:
                    #   Head slot ($0800+slot) = Tile 0 (CHR $00)
                    #   Body slot ($0804+slot) = Tile 1 (CHR $02)
                    flip_drawn, vanilla_taken = fx.run_draw_pose_hook()
                    self.assertTrue(flip_drawn, f"{dir_name} step {step}: expected flip OAM draw")
                    self.assertFalse(vanilla_taken)

                    slot = 0x0020  # $0352=$0020 + SetA[0]=$00
                    dx0, dy0, dx1, dy1 = flip_art.FRAMES[exp_frame].oam_offsets
                    if expect_hflip:
                        dx0 = -dx0
                        dx1 = -dx1
                    exp_attr = 0x20 | 0x0E | (0x40 if expect_hflip else 0x00)

                    # Tile 0 (Head slot, CHR $00)
                    self.assertEqual(fx.get(0x0800 + slot), (112 + dx0) & 0xFF, f"{dir_name} step {step} Tile0 X mismatch")
                    self.assertEqual(fx.get(0x0801 + slot), (88 - air_z + dy0) & 0xFF, f"{dir_name} step {step} Tile0 Y mismatch")
                    self.assertEqual(fx.get(0x0802 + slot), 0x00, "Tile0 CHR must be $00")
                    self.assertEqual(fx.get(0x0803 + slot), exp_attr, f"{dir_name} Tile0 OAM attr mismatch")
                    self.assertEqual(fx.get(0x0A20 + (slot >> 2)), 0x02, "Tile0 OAM must be 16x16 onscreen")

                    # Tile 1 (Body slot, CHR $02)
                    self.assertEqual(fx.get(0x0804 + slot), (112 + dx1) & 0xFF, f"{dir_name} step {step} Tile1 X mismatch")
                    self.assertEqual(fx.get(0x0805 + slot), (88 - air_z + dy1) & 0xFF, f"{dir_name} step {step} Tile1 Y mismatch")
                    self.assertEqual(fx.get(0x0806 + slot), 0x02, "Tile1 CHR must be $02")
                    self.assertEqual(fx.get(0x0807 + slot), exp_attr, f"{dir_name} Tile1 OAM attr mismatch")
                    self.assertEqual(fx.get(0x0A21 + (slot >> 2)), 0x02, "Tile1 OAM must be 16x16 onscreen")

                    # In-Place $008A0C Prefix DMA: 256 B on pose-change frames, 0 B on held frames!
                    cont_8a5c, native_8a12, xfers, x_out, vm_out = fx.run_dma_prefix()
                    self.assertTrue(cont_8a5c, f"{dir_name} step {step}: must skip vanilla 320 B -> $008A5C")
                    self.assertFalse(native_8a12)
                    self.assertEqual(x_out, 0x0040, "Must leave X=$0040 for $008A5C Sword/Shield/Rupee DMA")
                    self.assertEqual(vm_out, 0x4050, "Must leave VMADDR=$4050 for $008A5C top-row DMA")
                    self.assertEqual(fx.get(FLIP_ROLL_TAG), exp_frame)
                    if exp_frame != prev_uploaded_frame:
                        upload_frames += 1
                        self.assertEqual(len(xfers), 2, "Pose-change frame must stream 2 x 128 B (256 B total)")
                        self.assertEqual([t[0] for t in xfers], [0x4000, 0x4100])
                        self.assertEqual([t[2] for t in xfers], [0x80, 0x80])
                        self.assertEqual(
                            xfers[0][3] + xfers[1][3],
                            self.gfx_bytes[exp_frame * 256 : (exp_frame + 1) * 256],
                            f"{dir_name} step {step} VRAM bytes mismatch for frame {exp_frame}",
                        )
                        self.assert_no_protected_vram_touched(xfers)
                        prev_uploaded_frame = exp_frame
                    else:
                        zero_dma_frames += 1
                        self.assertEqual(xfers, [], f"{dir_name} step {step}: held frame must perform 0 B DMA!")

                    # Legacy GustJar_NmiUpload -> FeatherFlip_NmiUpload tail must perform 0 redundant DMA!
                    self.assertEqual(fx.run_nmi_upload(), [], "Tail NmiUpload must perform 0 redundant DMA")

                    # Advance 1 gameplay frame via FeatherFlip_FrameTick
                    # Also flip $2F mid-air to prove latched takeoff dir does NOT jitter!
                    fx.put(0x2F, (facing + 2) & 0x06)
                    fx.run_jsl("FeatherFlip_FrameTick", db=0x07)

                self.assertEqual(upload_frames, 6, "29f timeline has 6 pose changes (0->1->2->3->4->0)")
                self.assertEqual(zero_dma_frames, 23, "23 held frames must perform 0 B DMA")

                # 3. After 29th tick: cleanly restored to native Link & $008A12 fallback!
                self.assertEqual(fx.get(FEATHER_TIMER), 0)
                self.assertEqual(fx.get(FEATHER_ACTIVE), 0)
                self.assertFalse(fx.run_jsl("FeatherFlip_IsActive", db=0x0D, m16=True, x16=True))
                flip_drawn, vanilla_taken = fx.run_draw_pose_hook()
                self.assertFalse(flip_drawn)
                self.assertTrue(vanilla_taken, "Must restore vanilla LinkOAM_DrawPose after flip ends")
                cont_8a5c, native_8a12, xfers, _, vm_out = fx.run_dma_prefix()
                self.assertFalse(cont_8a5c)
                self.assertTrue(native_8a12, "Inactive prefix must fall through to vanilla $008A12")
                self.assertEqual(vm_out, 0x4100, "Native fallback must set VMADDR=$4100")
                self.assertEqual(xfers, [])
                self.assertEqual(fx.get(FLIP_ROLL_TAG), 0xFF, "Inactive prefix must invalidate cache to $FF")

    def test_early_landing_bounce_knockback_and_pit_restore_immediately(self) -> None:
        interrupts = [
            ("touchdown_bounce_$02C6", lambda fx: fx.put(0x02C6, 0x01)),
            ("landed_$5D=0",           lambda fx: (fx.put(0x5D, 0x00), fx.put(0x4D, 0x00))),
            ("damage_knockback_$4D=1", lambda fx: fx.put(0x4D, 0x01)),
            ("pit_fall_$5B=1",         lambda fx: fx.put(0x5B, 0x01)),
            ("deep_water_$0345=1",     lambda fx: fx.put(0x0345, 0x01)),
            ("swimming_$5D=4",         lambda fx: fx.put(0x5D, 0x04)),
            ("cutscene_active",        lambda fx: fx.put(IN_CUTSCENE, 0x01)),
            ("scroll_transition_$11",  lambda fx: fx.put(0x11, 0x01)),
        ]
        for label, mutate in interrupts:
            with self.subTest(interrupt=label):
                fx = self.make_fx()
                fx.init_mc_link_gameplay(facing=0x02)
                fx.run_jsl("LinkItem_JumpFeather", db=0x07)
                for _ in range(10):
                    fx.run_jsl("FeatherFlip_FrameTick", db=0x07)
                self.assertEqual(fx.get(FEATHER_ACTIVE), 1)

                # Mutate state BEFORE DrawPoseHook (simulating LinkState_Recoil landing on same frame!)
                mutate(fx)
                self.assertFalse(fx.run_jsl("FeatherFlip_IsActive", db=0x0D, m16=True, x16=True))
                flip_drawn, vanilla_taken = fx.run_draw_pose_hook()
                self.assertFalse(flip_drawn, f"{label} must immediately abort flip OAM")
                self.assertTrue(vanilla_taken, f"{label} must return cleanly to vanilla LinkOAM_DrawPose")
                self.assertEqual(fx.get(FEATHER_ACTIVE), 0)
                self.assertEqual(fx.get(FEATHER_TIMER), 0)
                self.assertEqual(fx.run_nmi_upload(), [], f"{label} must issue 0 NMI DMA")

    def test_gbc_link_form_bypasses_somersault_and_preserves_existing_jump(self) -> None:
        gbc_cases = [
            ("GBC_Abyss_02B2=06_BC=3B", 0x06, 0x3B, 0x00),
            ("GBC_BankOnly_BC=3B",      0x00, 0x3B, 0x00),
            ("GBC_MaskOnly_02B2=06",    0x06, 0x10, 0x00),
            ("Pearlless_02E0=01",       0x00, 0x10, 0x01),
        ]
        for label, mask_id, gfx_bank, bunny_flag in gbc_cases:
            with self.subTest(gbc_case=label):
                fx = self.make_fx()
                fx.init_mc_link_gameplay(facing=0x02)
                fx.put(0x02B2, mask_id)
                fx.put(0xBC, gfx_bank)
                fx.put(0x02E0, bunny_flag)
                fx.put(0xF0, 0x04)  # Hold Down

                # Roc's Feather jump physics still execute identically for GBC Link!
                fx.run_jsl("LinkItem_JumpFeather", db=0x07)
                self.assertEqual(fx.get(0x5D), 0x02)
                self.assertEqual(fx.get(0x4D), 0x02)
                self.assertEqual(fx.get(0x46), 0x20)
                self.assertEqual(fx.get(0x29), 0x24)
                self.assertEqual(fx.get(0x27), 0x17)

                # Somersault flip MUST be bypassed!
                self.assertEqual(fx.get(FEATHER_TIMER), 0, f"{label}: timer must remain 0")
                self.assertEqual(fx.get(FEATHER_ACTIVE), 0, f"{label}: active must remain 0")
                self.assertFalse(fx.run_jsl("FeatherFlip_IsActive", db=0x0D, m16=True, x16=True))

                # OAM hook replays vanilla $0DA94B without modifying OAM sentinel bytes!
                flip_drawn, vanilla_taken = fx.run_draw_pose_hook()
                self.assertFalse(flip_drawn)
                self.assertTrue(vanilla_taken)
                self.assertEqual(fx.get(0x0820), 0xAA, "GBC OAM slot must stay untouched by FeatherFlip")
                self.assertEqual(fx.get(0x0825), 0xAA, "GBC Body OAM slot must stay untouched")

                # NMI upload performs ZERO DMA!
                self.assertEqual(fx.run_nmi_upload(), [], f"{label}: must perform 0 NMI DMA")

    def test_masks_swimming_and_mounts_never_corrupt_vram_or_oam(self) -> None:
        # 1. All Mask IDs ($01 Deku, $02 Zora, $03 Wolf, $04 Bunny, $05 Minish, $07 Moosh, $08 Garo, $09 Epona)
        mask_cases = [
            ("Deku",   0x01, 0x35),
            ("Zora",   0x02, 0x36),
            ("Wolf",   0x03, 0x38),
            ("Bunny",  0x04, 0x37),
            ("Minish", 0x05, 0x39),
            ("Moosh",  0x07, 0x33),
            ("Garo",   0x08, 0x42),
            ("Epona",  0x09, 0x10),
        ]
        for name, mask_id, gfx_bank in mask_cases:
            with self.subTest(mask=name):
                fx = self.make_fx()
                fx.init_mc_link_gameplay(facing=0x06)
                fx.put(0x02B2, mask_id)
                fx.put(0xBC, gfx_bank)
                fx.run_jsl("LinkItem_JumpFeather", db=0x07)
                self.assertEqual(fx.get(FEATHER_ACTIVE), 0)
                self.assertEqual(fx.get(FEATHER_TIMER), 0)
                flip_drawn, vanilla_taken = fx.run_draw_pose_hook()
                self.assertFalse(flip_drawn)
                self.assertTrue(vanilla_taken)
                self.assertEqual(fx.get(0x0820), 0xAA)
                self.assertEqual(fx.run_nmi_upload(), [])

        # 2. King of Red Lions mounted (even with Human Link $02B2=0, $BC=$10!)
        fx_korl = self.make_fx()
        fx_korl.init_mc_link_gameplay(facing=0x04)
        fx_korl.set_word(KORL_MARKER, KORL_MAGIC)
        fx_korl.put(KORL_MOUNTED, 0x01)
        fx_korl.run_jsl("LinkItem_JumpFeather", db=0x07)
        self.assertEqual(fx_korl.get(FEATHER_ACTIVE), 0)
        self.assertEqual(fx_korl.run_nmi_upload(), [])

        # 3. Mid-flip transform into a mask (e.g. Zora/Deku/GBC) cancels cleanly with 0 VRAM/OAM corruption
        fx_mid = self.make_fx()
        fx_mid.init_mc_link_gameplay(facing=0x00)
        fx_mid.run_jsl("LinkItem_JumpFeather", db=0x07)
        self.assertEqual(fx_mid.get(FEATHER_ACTIVE), 1)
        fx_mid.put(0x02B2, 0x02)  # Zora Mask
        fx_mid.put(0xBC, 0x36)
        fx_mid.run_jsl("FeatherFlip_FrameTick", db=0x07)
        self.assertEqual(fx_mid.get(FEATHER_ACTIVE), 0)
        self.assertEqual(fx_mid.get(FEATHER_TIMER), 0)
        self.assertEqual(fx_mid.run_nmi_upload(), [])

        # 4. Cold-boot garbage WRAM in $7FF3F4..$7FF3F9 (wrong magic marker) never corrupts OAM or VRAM!
        fx_cold = self.make_fx()
        fx_cold.init_mc_link_gameplay(facing=0x02)
        fx_cold.put(0x5D, 0x02)
        fx_cold.put(0x4D, 0x02)
        fx_cold.set_word(FEATHER_MARKER, 0xDEAD)  # uninitialized garbage!
        fx_cold.put(FEATHER_TIMER, 0x15)
        fx_cold.put(FEATHER_ACTIVE, 0x01)
        self.assertFalse(fx_cold.run_jsl("FeatherFlip_IsActive", db=0x0D, m16=True, x16=True))
        flip_drawn, vanilla_taken = fx_cold.run_draw_pose_hook()
        self.assertFalse(flip_drawn)
        self.assertTrue(vanilla_taken)
        self.assertEqual(fx_cold.run_nmi_upload(), [])

    def test_fierce_deity_mc_somersault_and_bank5e_dma(self) -> None:
        fd_gfx_path = ROOT / "Data/graphics/link/feather_flip_fd.4bpp"
        fd_gfx_bytes = fd_gfx_path.read_bytes()
        self.assertEqual(len(fd_gfx_bytes), 15 * 256)
        self.assertEqual(self.labels["FeatherFlip_FdGfx"], 0x5ED100)
        self.assertEqual(self.labels["FeatherFlip_FdGfxEnd"], 0x5EE000)

        dir_cases = [
            ("Down",  0x02, 0,  False),
            ("Up",    0x00, 10, False),
            ("Left",  0x04, 5,  False),
            ("Right", 0x06, 5,  True),
        ]
        for dir_name, facing, dir_base, expect_hflip in dir_cases:
            with self.subTest(fd_direction=dir_name):
                fx = self.make_fx()
                fx.init_mc_link_gameplay(facing=facing, module=0x09, sx=112, sy=88)
                fx.put(0x02B2, 0x0D)       # Fierce Deity Mask active
                fx.put(0x7EF468, 0x01)     # FierceDeityMaskOwned == 1
                fx.put(0xBC, 0x7D)         # Bank $7D MC Fierce Deity sheet

                fx.run_jsl("LinkItem_JumpFeather", db=0x07)
                self.assertEqual(fx.get(FEATHER_ACTIVE), 1)
                self.assertEqual(fx.get(FEATHER_TIMER), FEATHER_DURATION)
                self.assertEqual(fx.get(FEATHER_FRAME), dir_base + EXPECTED_TIMELINE[0])

                prev_frame = None
                upload_frames = 0
                zero_dma_frames = 0
                for step in range(FEATHER_DURATION):
                    exp_frame = dir_base + EXPECTED_TIMELINE[step]
                    self.assertEqual(fx.get(FEATHER_FRAME), exp_frame)
                    fx.put(0x24, max(0, 20 - abs(step - 14)))

                    flip_drawn, vanilla_taken = fx.run_draw_pose_hook()
                    self.assertTrue(flip_drawn)
                    self.assertFalse(vanilla_taken)
                    exp_attr = 0x20 | 0x0E | (0x40 if expect_hflip else 0x00)
                    self.assertEqual(fx.get(0x0823), exp_attr)
                    self.assertEqual(fx.get(0x0827), exp_attr)

                    cont_8a5c, native_8a12, xfers, x_out, vm_out = fx.run_dma_prefix()
                    self.assertTrue(cont_8a5c and not native_8a12)
                    self.assertEqual((x_out, vm_out), (0x0040, 0x4050))
                    self.assertEqual(fx.get(FLIP_ROLL_TAG), 0x20 | exp_frame)
                    if exp_frame != prev_frame:
                        upload_frames += 1
                        self.assertEqual(len(xfers), 2)
                        self.assertEqual([t[0] for t in xfers], [0x4000, 0x4100])
                        self.assertEqual([t[2] for t in xfers], [0x80, 0x80])
                        self.assertEqual(
                            xfers[0][1],
                            0x5ED100 + exp_frame * 256,
                            "FD flip burst 1 must read from Bank $5E FeatherFlip_FdGfx",
                        )
                        self.assertEqual(
                            xfers[1][1],
                            0x5ED100 + exp_frame * 256 + 128,
                            "FD flip burst 2 must read from Bank $5E FeatherFlip_FdGfx+128",
                        )
                        self.assertEqual(
                            xfers[0][3] + xfers[1][3],
                            fd_gfx_bytes[exp_frame * 256 : (exp_frame + 1) * 256],
                            "FD flip DMA bytes must match feather_flip_fd.4bpp bit-for-bit",
                        )
                        prev_frame = exp_frame
                    else:
                        zero_dma_frames += 1
                        self.assertEqual(xfers, [])

                    fx.run_jsl("FeatherFlip_FrameTick", db=0x07)

                self.assertEqual(upload_frames, 6)
                self.assertEqual(zero_dma_frames, FEATHER_DURATION - 6)
                self.assertEqual(fx.get(FEATHER_ACTIVE), 0)
                cont_end, nat_end, x_end, _, vm_end = fx.run_dma_prefix()
                self.assertFalse(cont_end)
                self.assertTrue(nat_end)
                self.assertEqual(vm_end, 0x4100)
                self.assertEqual(x_end, [])
                self.assertEqual(fx.get(FLIP_ROLL_TAG), 0xFF)

        # Negative guards: unowned $0D, wrong bank under $0D, and Human $02B2=0 with $BC=$7D
        neg_cases = [
            ("Unowned FD",   0x0D, 0x00, 0x7D),
            ("FD bank $10",  0x0D, 0x01, 0x10),
            ("Human bank7D", 0x00, 0x01, 0x7D),
        ]
        for label, mask_id, owned, gfx_bank in neg_cases:
            with self.subTest(fd_reject=label):
                fx = self.make_fx()
                fx.init_mc_link_gameplay(facing=0x02)
                fx.put(0x02B2, mask_id)
                fx.put(0x7EF468, owned)
                fx.put(0xBC, gfx_bank)
                fx.run_jsl("LinkItem_JumpFeather", db=0x07)
                self.assertEqual(fx.get(FEATHER_ACTIVE), 0)
                flip_drawn, vanilla_taken = fx.run_draw_pose_hook()
                self.assertFalse(flip_drawn)
                self.assertTrue(vanilla_taken)
                self.assertEqual(fx.run_nmi_upload(), [])

    def test_pause_overlay_edge_clipping_and_colormath_room(self) -> None:
        # 1. Safe $0E overlay (Item Menu $11=$01): FrameTick freezes timer, NMI keeps streaming frame
        fx = self.make_fx()
        fx.init_mc_link_gameplay(facing=0x02, module=0x07)  # Underworld dungeon jump
        fx.run_jsl("LinkItem_JumpFeather", db=0x07)
        for _ in range(13):
            fx.run_jsl("FeatherFlip_FrameTick", db=0x07)
        saved_timer = fx.get(FEATHER_TIMER)
        saved_frame = fx.get(FEATHER_FRAME)
        self.assertEqual(saved_frame, 3)  # Down Invert180 apex!

        fx.put(0x10, 0x0E)
        fx.put(0x11, 0x01)  # Safe Item Menu overlay
        fx.run_jsl("FeatherFlip_FrameTick", db=0x07)
        self.assertEqual(fx.get(FEATHER_TIMER), saved_timer, "Safe $0E overlay must hold timer frozen")
        # First prefix call uploads frame 3 (256 B -> $008A5C); second held call performs 0 B DMA!
        cont1, nat1, x1, x_out1, vm1 = fx.run_dma_prefix()
        self.assertTrue(cont1 and not nat1)
        self.assertEqual(len(x1), 2, "Safe $0E overlay uploads pose on first cache miss")
        self.assertEqual((x_out1, vm1), (0x0040, 0x4050))
        cont2, nat2, x2, x_out2, vm2 = fx.run_dma_prefix()
        self.assertTrue(cont2 and not nat2)
        self.assertEqual(x2, [], "Safe $0E overlay subsequent held frame must perform 0 B DMA")
        self.assertEqual((x_out2, vm2), (0x0040, 0x4050))

        # Unsafe $0E overlay (World Map $11=$07 with $0200=$01): fall through to $008A12 & reset cache $FF!
        fx.put(0x11, 0x07)
        fx.put(0x0200, 0x01)
        self.assertFalse(fx.run_jsl("FeatherFlip_IsActive", db=0x00, m16=False, x16=True))
        cont3, nat3, x3, _, vm3 = fx.run_dma_prefix()
        self.assertFalse(cont3)
        self.assertTrue(nat3, "Unsafe $0E overlay must fall through to vanilla $008A12")
        self.assertEqual(vm3, 0x4100)
        self.assertEqual(x3, [])
        self.assertEqual(fx.get(FLIP_ROLL_TAG), 0xFF, "Unsafe $0E overlay must invalidate cache to $FF")

        # 2. Color-math dark room ($0347 = $00) & offscreen edge clipping & invisible ($4B=$0C)
        fx_cm = self.make_fx()
        fx_cm.init_mc_link_gameplay(facing=0x06, sx=100, sy=80)
        fx_cm.run_jsl("LinkItem_JumpFeather", db=0x07)
        fx_cm.set_word(0x0346, 0x0000)  # Color-math room palette
        fx_cm.put(0x65, 0x30)           # High-priority bridge
        flip_drawn, _ = fx_cm.run_draw_pose_hook()
        self.assertTrue(flip_drawn)
        self.assertEqual(fx_cm.get(0x0823), 0x30 | 0x40, "Tile 0 must respect $0347=$00 + $65=$30 + Right H-flip $40")
        self.assertEqual(fx_cm.get(0x0827), 0x30 | 0x40, "Tile 1 must respect $0347=$00 + $65=$30 + Right H-flip $40")

        # Offscreen top-left wraparound guard (SX = -20) hides BOTH tiles cleanly
        fx_cm.set_word(0x22, (fx_cm.get_word(0xE2) - 20) & 0xFFFF)
        flip_drawn, _ = fx_cm.run_draw_pose_hook()
        self.assertTrue(flip_drawn)
        self.assertEqual(fx_cm.get(0x0821), 0xF0, "Offscreen Link must hide Tile 0 OAM cleanly")
        self.assertEqual(fx_cm.get(0x0A28), 0x01, "Offscreen Link must set Tile 0 Hi X-MSB=1")
        self.assertEqual(fx_cm.get(0x0825), 0xF0, "Offscreen Link must hide Tile 1 OAM cleanly")
        self.assertEqual(fx_cm.get(0x0A29), 0x01, "Offscreen Link must set Tile 1 Hi X-MSB=1")

        # Invisible Link ($4B == $0C) hides BOTH tiles cleanly
        fx_cm.set_word(0x22, fx_cm.get_word(0xE2) + 100)
        fx_cm.put(0x4B, 0x0C)
        flip_drawn, _ = fx_cm.run_draw_pose_hook()
        self.assertTrue(flip_drawn)
        self.assertEqual(fx_cm.get(0x0821), 0xF0, "Invisible Link must hide Tile 0")
        self.assertEqual(fx_cm.get(0x0825), 0xF0, "Invisible Link must hide Tile 1")
        self.assertEqual(fx_cm.get(0x0A28), 0x01)
        self.assertEqual(fx_cm.get(0x0A29), 0x01)

    def test_bank_and_wiring_source_contracts(self) -> None:
        # Bank $5F placement & 0 bytes in Bank $2B
        start = self.labels["FeatherFlip_Bank5FStart"]
        end = self.labels["FeatherFlip_Bank5FEnd"]
        self.assertEqual(start >> 16, 0x5F)
        self.assertGreaterEqual(start & 0xFFFF, 0xE800)
        self.assertLessEqual(end, 0x600000)
        self.assertEqual(self.labels["LinkItem_JumpFeather"] >> 16, 0x5F)
        self.assertEqual(self.labels["FeatherFlip_Gfx"] >> 16, 0x5F)

        # Static wiring checks across Core/symbols.asm, Masks/mask_routines.asm, Masks/korl_mount.asm
        sym_txt = (ROOT / "Core/symbols.asm").read_text(encoding="utf-8")
        mask_txt = (ROOT / "Masks/mask_routines.asm").read_text(encoding="utf-8")
        korl_txt = (ROOT / "Masks/korl_mount.asm").read_text(encoding="utf-8")
        self.assertIn("FeatherFlip_Marker   = $7FF3F4", sym_txt)
        self.assertIn("FeatherFlip_Active   = $7FF3F9", sym_txt)
        self.assertIn("JSL FeatherFlip_FrameTick", mask_txt)
        self.assertIn("JSL FeatherFlip_IsActive : BCS .no_shield", mask_txt)
        self.assertIn("JML FeatherFlip_LinkDmaPrefix", korl_txt)

    def test_pegasus_boots_sprint_dash_jump_y_and_x_and_charge_guard(self) -> None:
        # 1. Active Pegasus Boots sprint ($5D=$11, $0372=1, $0374=0) with Feather on Y and NO D-pad
        #    held -> FeatherFlip_FrameTick intercepts, launches dash jump with $1E in facing direction
        #    ($2F), clears stale dash latches, and arms MC somersault flip.
        for label, facing, exp_vx, exp_vy in [
            ("Up",    0x00, 0x00, 0xE2),
            ("Down",  0x02, 0x00, 0x1E),
            ("Left",  0x04, 0xE2, 0x00),
            ("Right", 0x06, 0x1E, 0x00),
        ]:
            with self.subTest(dash_dir=label):
                fx = self.make_fx()
                fx.init_mc_link_gameplay(facing=facing, module=0x07)
                fx.put(0x5D, 0x11)
                fx.put(0x0372, 0x01)
                fx.put(0x0374, 0x00)
                fx.put(0x036C, 0x02)
                fx.put(0x0306, 0x02)
                fx.put(0x5E, 0x04)
                fx.put(0x3A, 0x80)
                fx.put(0x7EF34D, 0x01)  # Roc's Feather owned
                fx.put(0x0202, 0x11)    # Bound on Y
                fx.put(0xF0, 0x00)      # No D-pad held — only A+Y
                fx.put(0xF4, 0x40)      # Fresh Y press
                fx.run_jsl("FeatherFlip_FrameTick", db=0x07)
                self.assertEqual(fx.get(0x5D), 0x02, "Dash jump must enter airborne recoil $5D=$02")
                self.assertEqual(fx.get(0x4D), 0x02)
                self.assertEqual(fx.get(0x28), exp_vx, f"{label}: expected Boots+Feather vx=${exp_vx:02X}")
                self.assertEqual(fx.get(0x27), exp_vy, f"{label}: expected Boots+Feather vy=${exp_vy:02X}")
                self.assertEqual(fx.get(0x0372), 0x00, "Must clear $0372 dash flag")
                self.assertEqual(fx.get(0x036C), 0x00, "Must clear $036C dash state")
                self.assertEqual(fx.get(0x5E), 0x00, "Must clear $5E dash speed")
                self.assertEqual(fx.get(0x3A) & 0x80, 0x00, "Must clear $3A bit 7")
                self.assertEqual(fx.get(FEATHER_ACTIVE), 1, "Must arm MC somersault flip")

        # 2. Feather bound to X ($7EF3B9=1, $7EF3BB=$11) + fresh X press ($F6=$40) launches too!
        fx_x = self.make_fx()
        fx_x.init_mc_link_gameplay(facing=0x04, module=0x07)
        fx_x.put(0x5D, 0x11); fx_x.put(0x0372, 0x01); fx_x.put(0x0374, 0x00)
        fx_x.put(0x7EF34D, 0x01)
        fx_x.put(0x7EF3B9, 0x01); fx_x.put(0x7EF3BB, 0x11)
        fx_x.put(0xF6, 0x40)  # Fresh X press
        fx_x.run_jsl("FeatherFlip_FrameTick", db=0x07)
        self.assertEqual(fx_x.get(0x5D), 0x02)
        self.assertEqual(fx_x.get(0x28), 0xE2)
        self.assertEqual(fx_x.get(0x02B5), 0x11)
        self.assertEqual(fx_x.get(0x02B6), 0x01)

        # 3. Guards: stationary charge ($0374 > 0), unowned ($7EF34D=0), wrong item, or Deku mask must NOT trigger!
        for guard_name, mut in [
            ("charging_in_place", lambda f: f.put(0x0374, 0x10)),
            ("feather_unowned",   lambda f: f.put(0x7EF34D, 0x00)),
            ("wrong_y_item",      lambda f: f.put(0x0202, 0x05)),
            ("deku_mask_active",  lambda f: f.put(0x02B2, 0x01)),
        ]:
            with self.subTest(guard=guard_name):
                fx_g = self.make_fx()
                fx_g.init_mc_link_gameplay(facing=0x04, module=0x07)
                fx_g.put(0x5D, 0x11); fx_g.put(0x0372, 0x01); fx_g.put(0x0374, 0x00)
                fx_g.put(0x7EF34D, 0x01); fx_g.put(0x0202, 0x11); fx_g.put(0xF4, 0x40)
                mut(fx_g)
                fx_g.run_jsl("FeatherFlip_FrameTick", db=0x07)
                self.assertEqual(fx_g.get(0x5D), 0x11, f"{guard_name}: must stay in $5D=$11")


if __name__ == "__main__":
    unittest.main()

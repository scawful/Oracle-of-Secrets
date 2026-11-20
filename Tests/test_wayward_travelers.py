#!/usr/bin/env python3
"""Asar + LakeSnes compiled 65816 tests for Wayward Village <-> Loom Ranch Wave 1:
  - Sprite_WaywardVillager ($30): Sub $00 (Horse & Lon Lon Milk Cart) & Sub $01 (Malon Market)
  - Direct $3C Ranch Girl V2 MC Malon visual upgrade (Sprites/NPCs/ranch_girl.asm)
  - WaywardTravel_Tick day/night traveling schedule engine + corridor road-enemy thinning
  - 8-stage NMI VRAM streamer (WaywardNpc_NmiUpload tail-chained from PunchGoron_NmiUpload)
  - Epona ($2D, $02B2 == #$09) coexistence & solid-collision yield
  - Deterministic V2 4BPP art & Yaze editable PNG / 4BPP round-trip verification
"""
from __future__ import annotations

import ctypes as C
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from d4_compiled_fight_check import Cpu  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Scripts" / "Generate"))
import build_wayward_npcs_art as gfx_wayward  # noqa: E402

# ALTTP sprite WRAM arrays
SPR_Y, SPR_X, SPR_YH, SPR_XH = 0x0D00, 0x0D10, 0x0D20, 0x0D30
SPR_ACTION, SPR_FRAME, SPR_MISCA, SPR_MISCB, SPR_GFX = 0x0D80, 0x0D90, 0x0DA0, 0x0DB0, 0x0DC0
SPR_STATE, SPR_MISCC, SPR_TIMERA, SPR_TYPE = 0x0DD0, 0x0DE0, 0x0DF0, 0x0E20
SPR_SUBTYPE, SPR_PROPS0, SPR_MISCD, SPR_BOSS = 0x0E30, 0x0E40, 0x0E90, 0x0B6B
SPR_FLOOR = 0x0F20

CAM_X, CAM_Y = 0x00E2, 0x00E8
LINK_Y, LINK_X = 0x0020, 0x0022
OAM, OAM_HI = 0x0800, 0x0A20

# Transient WRAM (Core/symbols.asm)
PG_VRAM_STATE = 0x7F57E7
WW_VRAM_STATE = 0x7F57EA
WW_LAST_AREA = 0x7F57EB
WW_LAST_IND = 0x7F57EC
WT_LAST_AREA = 0x7F57ED
WT_LAST_IND = 0x7F57EE
WT_LAST_HOUR = 0x7F57EF
WT_LAST_FLAGS = 0x7F57F0

# Game / SRAM state
WORLDFLAG = 0x7E0FFF
TIME_HOURS = 0x7EE000
SIDEQUEST2 = 0x7EF3D8
FLUTE_FLAG = 0x7EF34C
RUPEES = 0x7EF360
BOTTLES = 0x7EF35C
CHOICE_IDX = 0x1CE8
CURRENT_MASK = 0x02B2

SUB_MILK_CART = 0x00
SUB_MALON_MARKET = 0x01
SPR_ID_WAYWARD = 0x30
HORSE_MASK_ID = 0x09


def find_lakesnes() -> Path | None:
    for cand in (
        ROOT.parent / "lakesnes",
        ROOT.parent.parent / "lakesnes",
        Path("/Users/scawful/src/hobby/lakesnes"),
    ):
        if (cand / "snes" / "cpu.c").is_file():
            return cand
    return None


def parse_sym(sym_path: Path) -> dict[str, int]:
    labels: dict[str, int] = {}
    for line in sym_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        m = re.match(r"^([0-9A-Fa-f]{2}):([0-9A-Fa-f]{4})\s+(\S+)$", line.strip())
        if m and ":" not in m.group(3):
            labels[m.group(3)] = (int(m.group(1), 16) << 16) | int(m.group(2), 16)
    return labels


def lorom_pc(addr: int) -> int:
    return ((addr >> 16) & 0x7F) * 0x8000 + (addr & 0x7FFF)


HARNESS_ASM = r"""
lorom
!DISABLE_ITEMS = 0
!DISABLE_SPRITES = 0
!SPECIAL_OVERWORLD_NATIVE = 0
incsrc "Config/feature_flags.asm"
incsrc "Config/module_flags.asm"
incsrc "Core/sram.asm"
incsrc "Core/structs.asm"
incsrc "Core/symbols.asm"
incsrc "Core/sprite_macros.asm"
incsrc "Sprites/sprite_registry_ids.asm"

; Stub targets for standalone assembly (intercepted by LakeSnes Harness)
Sprite_CheckActive = $30FE00
SpriteDraw_RaceGameLady = $30FE04
Link_ReceiveItem = $0791B3

; Bank $1A stub for ChickenLady's local JSR Sprite_CheckIfActive_Bank1A ($1AF954)
org $1AF954
  RTS

org $308000
incsrc "Core/sprite_new_table.asm"

org $328000
incsrc "Sprites/NPCs/wayward_villager.asm"
incsrc "Sprites/NPCs/ranch_girl.asm"
incsrc "Sprites/NPCs/ranch_milk.asm"
incsrc "Sprites/NPCs/punching_goron_gfx.asm"
"""


def build_rom() -> tuple[bytes, dict[str, int], str]:
    asar = shutil.which("asar")
    if not asar:
        raise AssertionError("asar binary required")
    with tempfile.TemporaryDirectory(prefix="oos-wayward-test-") as tmp:
        td = Path(tmp)
        src, rom, sym = td / "main.asm", td / "test.sfc", td / "test.sym"
        src.write_text(HARNESS_ASM, encoding="utf-8")
        buf = bytearray(0x200000)
        # Seed pre-patch vanilla $0DB080+$3C byte expected by wayward_villager.asm assert
        buf[lorom_pc(0x0DB080 + 0x3C)] = 0x82
        rom.write_bytes(buf)
        res = subprocess.run(
            [asar, "--no-title-check", "-I" + str(ROOT), "--symbols=wla",
             f"--symbols-path={sym}", str(src), str(rom)],
            cwd=str(ROOT), capture_output=True, text=True, errors="replace",
        )
        if res.returncode != 0:
            raise AssertionError(f"asar failed:\n{res.stdout}\n{res.stderr}")
        return rom.read_bytes(), parse_sym(sym), res.stdout + res.stderr


_LIB = None
_TMP = None


def lakesnes_lib():
    global _LIB, _TMP
    if _LIB is not None:
        return _LIB
    src = find_lakesnes()
    if src is None:
        return None
    _TMP = tempfile.TemporaryDirectory(prefix="oos-wayward-lakesnes-")
    so = Path(_TMP.name) / "libcpu.dylib"
    subprocess.run(
        ["cc", "-shared", "-fPIC", "-O2",
         str(src / "snes" / "cpu.c"), str(src / "snes" / "statehandler.c"),
         "-o", str(so)],
        check=True,
    )
    lib = C.CDLL(str(so))
    lib.cpu_init.argtypes = [C.c_void_p, C.c_void_p, C.c_void_p, C.c_void_p]
    lib.cpu_init.restype = C.POINTER(Cpu)
    lib.cpu_runOpcode.argtypes = [C.POINTER(Cpu)]
    lib.cpu_runOpcode.restype = C.c_int
    _LIB = lib
    return lib


class Harness:
    def __init__(self, lib, rom: bytes, labels: dict[str, int]):
        self.lib = lib
        self.rom = rom
        self.labels = labels
        self.ram = bytearray(0x20000)
        self.vram = bytearray(0x10000)  # 64 KB SNES VRAM
        self.stubs: dict[int, str] = {}
        self.handlers: dict[str, object] = {}
        self.calls: list[str] = []
        self.dma_transfers: list[tuple[int, int, int]] = []
        self.io: dict[int, int] = {}
        self.talk_accept = False
        self.msg_log: list[int] = []
        self.received_items: list[int] = []
        self.solid_count = 0
        self.spawn_fail = False
        self._read_cb = C.CFUNCTYPE(C.c_uint8, C.c_void_p, C.c_uint32)(lambda _, a: self.read(a))
        self._write_cb = C.CFUNCTYPE(None, C.c_void_p, C.c_uint32, C.c_uint8)(lambda _, a, v: self.write(a, v))
        self._idle_cb = C.CFUNCTYPE(None, C.c_void_p, C.c_bool)(lambda *_: None)
        self.p = lib.cpu_init(None, self._read_cb, self._write_cb, self._idle_cb)
        self.cpu = self.p.contents
        self._install_stubs()

    def addr(self, name: str) -> int:
        return self.labels[name]

    @staticmethod
    def ram_offset(addr: int) -> int | None:
        bank = (addr >> 16) & 0xFF
        lo = addr & 0xFFFF
        if bank in (0x7E, 0x7F):
            return addr - 0x7E0000
        if (bank & 0x7F) < 0x40 and lo < 0x2000:
            return lo
        return None

    def read(self, addr: int) -> int:
        if addr in self.stubs:
            return 0x6B  # RTL
        off = self.ram_offset(addr)
        if off is not None:
            return self.ram[off]
        lo = addr & 0xFFFF
        if lo in self.io:
            return self.io[lo]
        if addr & 0x8000:
            pc = lorom_pc(addr)
            return self.rom[pc] if pc < len(self.rom) else 0
        return 0

    def write(self, addr: int, val: int) -> None:
        val &= 0xFF
        off = self.ram_offset(addr)
        if off is not None:
            self.ram[off] = val
            return
        lo = addr & 0xFFFF
        if 0x2100 <= lo <= 0x43FF:
            self.io[lo] = val
            if lo == 0x420B and (val & 0x01):
                vm = self.io.get(0x2116, 0) | (self.io.get(0x2117, 0) << 8)
                src = (self.io.get(0x4302, 0)
                       | (self.io.get(0x4303, 0) << 8)
                       | (self.io.get(0x4304, 0) << 16))
                sz = self.io.get(0x4305, 0) | (self.io.get(0x4306, 0) << 8)
                self.dma_transfers.append((vm, src, sz))
                # Emulate DMA0 -> VRAM byte copy at word addr vm (byte addr vm*2)
                dst = (vm * 2) & 0xFFFF
                for i in range(sz):
                    self.vram[(dst + i) & 0xFFFF] = self.read((src & 0xFF0000) | ((src + i) & 0xFFFF))

    def get(self, addr: int) -> int:
        return self.read(addr)

    def get16(self, addr: int) -> int:
        return self.get(addr) | (self.get(addr + 1) << 8)

    def put(self, addr: int, val: int) -> None:
        self.write(addr, val)

    def put16(self, addr: int, val: int) -> None:
        self.put(addr, val & 0xFF)
        self.put(addr + 1, (val >> 8) & 0xFF)

    def set_spr_pos(self, x: int, y: int, slot: int = 0) -> None:
        self.put(SPR_X + slot, x & 0xFF)
        self.put(SPR_XH + slot, (x >> 8) & 0xFF)
        self.put(SPR_Y + slot, y & 0xFF)
        self.put(SPR_YH + slot, (y >> 8) & 0xFF)

    def get_spr_pos(self, slot: int) -> tuple[int, int]:
        x = self.get(SPR_X + slot) | (self.get(SPR_XH + slot) << 8)
        y = self.get(SPR_Y + slot) | (self.get(SPR_YH + slot) << 8)
        return x, y

    def read_oam(self, count: int) -> list[tuple[int, int, int, int, int]]:
        """Return list of (x, y, chr_id, prop, hi_bits) for OAM entries 0..count-1."""
        out = []
        for i in range(count):
            base = OAM + i * 4
            out.append((
                self.get(base + 0),
                self.get(base + 1),
                self.get(base + 2),
                self.get(base + 3),
                self.get(OAM_HI + i),
            ))
        return out

    def add_stub_addr(self, addr: int, name: str, handler) -> None:
        self.stubs[addr] = name
        self.handlers[name] = handler

    def add_stub(self, name: str, handler) -> None:
        self.add_stub_addr(self.addr(name), name, handler)

    def _install_stubs(self) -> None:
        def nop(h: "Harness") -> None:
            return None

        def check_active(h: "Harness") -> None:
            h.cpu.c = h.get(SPR_STATE + (h.cpu.x & 0xFF)) == 0x09

        def prep_oam(h: "Harness") -> None:
            h.cpu.c = False
            h.put16(0x90, OAM)
            h.put16(0x92, OAM_HI)
            slot = h.cpu.x & 0xFF
            sx = (h.get(SPR_X + slot) | (h.get(SPR_XH + slot) << 8)) - h.get16(CAM_X)
            sy = (h.get(SPR_Y + slot) | (h.get(SPR_YH + slot) << 8)) - h.get16(CAM_Y)
            h.put16(0x00, sx & 0xFFFF)
            h.put16(0x02, sy & 0xFFFF)

        def solid_collide(h: "Harness") -> None:
            h.solid_count += 1

        def solicit_msg(h: "Harness") -> None:
            msg_id = (h.cpu.a & 0xFF) | ((h.cpu.y & 0xFF) << 8)
            if h.talk_accept:
                h.msg_log.append(msg_id)
                h.put(0x10, 0x0E)
                h.cpu.c = True
            else:
                h.cpu.c = False

        def uncond_msg(h: "Harness") -> None:
            msg_id = (h.cpu.a & 0xFF) | ((h.cpu.y & 0xFF) << 8)
            h.msg_log.append(msg_id)
            h.put(0x10, 0x0E)

        def receive_item(h: "Harness") -> None:
            h.received_items.append(h.cpu.y & 0xFF)

        def spawn_dynamically(h: "Harness") -> None:
            # Emulate ALTTP Sprite_SpawnDynamically: clobbers DP $00-$08, finds free slot 0..$0F
            spr_id = h.cpu.a & 0xFF
            for dp in range(0x00, 0x09):
                h.put(dp, 0xAA)
            if h.spawn_fail:
                h.cpu.y = 0xFF
                h.cpu.n = True
                return
            for slot in range(0x0F, -1, -1):
                if h.get(SPR_STATE + slot) == 0:
                    h.put(SPR_STATE + slot, 0x09)
                    h.put(SPR_TYPE + slot, spr_id)
                    h.put(SPR_PROPS0 + slot, 0x87 if spr_id == SPR_ID_WAYWARD else 0x00)
                    h.put(SPR_BOSS + slot, 0x00)
                    h.cpu.y = slot
                    h.cpu.n = False
                    return
            h.cpu.y = 0xFF
            h.cpu.n = True

        self.add_stub("Sprite_CheckActive", check_active)
        self.add_stub("Sprite_PrepOamCoord", prep_oam)
        self.add_stub("Sprite_OAM_AllocateDeferToPlayer", nop)
        self.add_stub("Sprite_PlayerCantPassThrough", solid_collide)
        self.add_stub("Sprite_ShowSolicitedMessageIfPlayerFacing", solicit_msg)
        self.add_stub("Sprite_ShowMessageUnconditional", uncond_msg)
        self.add_stub("Link_ReceiveItem", receive_item)
        self.add_stub("Sprite_SpawnDynamically", spawn_dynamically)
        self.add_stub("SpriteDraw_RaceGameLady", nop)

    def call_jsl(self, target: int, *, a: int = 0, x: int = 0, y: int = 0,
                 mf: bool = True, xf: bool = True, dbr: int = 0, max_ops: int = 50000) -> int:
        c = self.cpu
        c.e = False
        c.mf, c.xf = mf, xf
        c.a, c.x, c.y = a, x, y
        c.db, c.dp = dbr, 0
        sentinel = 0x7E1FFE
        self.ram[0x1FF0] = (sentinel >> 16) & 0xFF
        self.ram[0x1FEF] = (sentinel >> 8) & 0xFF
        self.ram[0x1FEE] = sentinel & 0xFF
        c.sp = 0x1FED
        c.k = (target >> 16) & 0xFF
        c.pc = target & 0xFFFF
        for ops in range(max_ops):
            pc24 = (c.k << 16) | c.pc
            if pc24 == 0x7E1FFF:
                if c.sp != 0x1FF0:
                    raise AssertionError(f"Unbalanced stack SP={hex(c.sp)} after call to {hex(target)}")
                return ops
            if pc24 in self.stubs:
                name = self.stubs[pc24]
                self.calls.append(name)
                self.handlers[name](self)
            self.lib.cpu_runOpcode(self.p)
        raise AssertionError(f"Instruction budget exceeded in call to {hex(target)} at {hex((c.k << 16) | c.pc)}")


class WaywardTravelersTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.rom, cls.labels, cls.asm_out = build_rom()
        cls.lib = lakesnes_lib()
        if cls.lib is None:
            raise unittest.SkipTest("lakesnes CPU library not found")

    def new_harness(self) -> Harness:
        return Harness(self.lib, self.rom, self.labels)

    def test_art_generator_rom_embed_and_yaze_roundtrip(self) -> None:
        # 1. Exact 2,048 B binary matches tracked file & embedded ROM slice in Bank $34
        expected = gfx_wayward.build_wave1_bytes()
        self.assertEqual(len(expected), 2048)
        self.assertEqual((ROOT / "Data/graphics/npcs/wayward_wave1.4bpp").read_bytes(), expected)

        start = self.labels["WaywardWave1_GfxStart"]
        end = self.labels["WaywardWave1_GfxEnd"]
        self.assertEqual(end - start, 2048)
        self.assertEqual(start >> 16, 0x34)
        self.assertEqual(start >> 16, (end - 1) >> 16)
        self.assertEqual(self.rom[lorom_pc(start):lorom_pc(end)], expected)

        # 2. Yaze editable bundle lossless round-trip (both indexed PNG and linear 4BPP .bin)
        png_grid = gfx_wayward.decode_editable_png(gfx_wayward.OUT_EDITABLE_PNG)
        self.assertEqual(gfx_wayward.encode_rom_blocks(png_grid), expected)
        bin_grid = gfx_wayward.decode_yaze_4bpp(gfx_wayward.OUT_YAZE_4BPP.read_bytes())
        self.assertEqual(gfx_wayward.encode_rom_blocks(bin_grid), expected)
        self.assertEqual(len(gfx_wayward.OUT_YAZE_PAL.read_bytes()), 32)

        # 3. CLI --check passes cleanly
        res = subprocess.run(
            [sys.executable, str(ROOT / "Scripts/Generate/build_wayward_npcs_art.py"), "--check"],
            cwd=str(ROOT), capture_output=True, text=True,
        )
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)

    def test_nmi_8stage_upload_and_punchgoron_tail_chain(self) -> None:
        h = self.new_harness()
        h.put(0x10, 0x09)
        h.put(0x8A, 0x23)
        h.put16(0x0ADC, 0x1234)
        h.put(PG_VRAM_STATE, 0x00)

        # Idle fast-exit through PunchGoron_NmiUpload -> JML WaywardNpc_NmiUpload
        h.call_jsl(self.labels["PunchGoron_NmiUpload"], a=0x5A, x=0x1122, y=0x3344, mf=True, xf=False, dbr=0x00)
        self.assertEqual(h.dma_transfers, [])
        self.assertEqual(h.cpu.a & 0xFF, 0x5A)
        self.assertEqual(h.cpu.x, 0x1122)
        self.assertEqual(h.cpu.y, 0x3344)

        # Arm VRAM upload via WaywardNpc_EnsureVram
        h.call_jsl(self.labels["WaywardNpc_EnsureVram"], dbr=0x05)
        self.assertEqual(h.get(WW_VRAM_STATE), 0x80)
        self.assertEqual(h.get(WW_LAST_AREA), 0x23)
        self.assertEqual(h.get(WW_LAST_IND), 0x00)

        # Menu/dialogue ($10 == $0E) must NOT stream or mutate state
        h.put(0x10, 0x0E)
        h.call_jsl(self.labels["PunchGoron_NmiUpload"], mf=True, xf=False, dbr=0x00)
        self.assertEqual(h.dma_transfers, [])
        self.assertEqual(h.get(WW_VRAM_STATE), 0x80)

        # Stream all 8 stages in active OW ($10 == $09) via PunchGoron_NmiUpload tail chain
        h.put(0x10, 0x09)
        for frame in range(8):
            before = len(h.dma_transfers)
            h.call_jsl(self.labels["PunchGoron_NmiUpload"], a=0x77, x=0xCAFE, y=0xBEEF, mf=True, xf=False, dbr=0x00)
            frame_dmas = h.dma_transfers[before:]
            self.assertEqual(len(frame_dmas), 4, f"Stage {frame+1} should issue 4 x 64B DMAs")
            self.assertEqual(sum(sz for _, _, sz in frame_dmas), 256)
            for vm, src, sz in frame_dmas:
                self.assertEqual(sz, 64)
                # Strictly within OBJ Page 1 Slot 1 ($5400..$57FF) — never touches Epona $5000-$51FF or Poe $5EC0/$5EE0
                self.assertTrue(0x5400 <= vm <= 0x57E0, f"Unexpected VRAM word addr {hex(vm)}")
                self.assertEqual(src >> 16, 0x34)
            # DMA0 restore & register preservation
            self.assertEqual(h.io.get(0x4304), 0x7E)
            self.assertEqual(h.io.get(0x4302) | (h.io.get(0x4303) << 8), 0x1234)
            self.assertEqual(h.cpu.a & 0xFF, 0x77)
            self.assertEqual(h.cpu.x, 0xCAFE)
            self.assertEqual(h.cpu.y, 0xBEEF)
            expected_state = 0x01 if frame == 7 else (0x81 + frame)
            self.assertEqual(h.get(WW_VRAM_STATE), expected_state)

        # Verify total streamed bytes = 2,048 and frame 9 fast-exits with 0 DMAs
        self.assertEqual(sum(sz for _, _, sz in h.dma_transfers), 2048)
        self.assertTrue(all(b == 0 for b in h.vram[0x5000 * 2:0x5400 * 2]))
        self.assertTrue(all(b == 0 for b in h.vram[0x5800 * 2:0x6000 * 2]))
        h.call_jsl(self.labels["PunchGoron_NmiUpload"], mf=True, xf=False, dbr=0x00)
        self.assertEqual(len(h.dma_transfers), 32)

        # Changing area ($8A = $11) re-arms upload
        h.put(0x8A, 0x11)
        h.call_jsl(self.labels["WaywardNpc_EnsureVram"], dbr=0x05)
        self.assertEqual(h.get(WW_VRAM_STATE), 0x80)
        self.assertEqual(h.get(WW_LAST_AREA), 0x11)

    def test_ranch_girl_3c_malon_upgrade_and_milk_sale(self) -> None:
        # $0DB080+$3C OAM slot budget bumped $82 -> $84
        self.assertEqual(self.rom[lorom_pc(0x0DB080 + 0x3C)], 0x84)

        h = self.new_harness()
        slot = 3
        h.put(0x10, 0x09)
        h.put(0x8A, 0x00)
        h.put16(CAM_X, 0x0100)
        h.put16(CAM_Y, 0x0100)
        h.set_spr_pos(0x01E0, 0x0190, slot)  # live Loom Ranch $3C placement
        h.put(SPR_STATE + slot, 0x09)
        h.put(SPR_MISCA + slot, 0xFF)  # Prove $3C ignores SprMiscA and never H-flips

        # Frame 0: arms VRAM, does not flash uninitialized OAM tiles
        h.call_jsl(self.labels["ChickenLady"], x=slot, dbr=0x05)
        self.assertEqual(h.get(WW_VRAM_STATE), 0x80)
        self.assertNotIn("SpriteDraw_RaceGameLady", h.calls)
        self.assertEqual(h.get(OAM + 2), 0x00)

        # Complete VRAM upload -> Pose 0 (Stand: $48/$6C/$6D)
        h.put(WW_VRAM_STATE, 0x01)
        h.put(0x1A, 0x00)  # $1A >> 4 & 1 == 0 -> Pose 0
        h.put(SPR_GFX + slot, 0x00)
        h.call_jsl(self.labels["ChickenLady"], x=slot, dbr=0x05)
        oam = h.read_oam(3)
        self.assertEqual([(c, p, hi) for _, _, c, p, hi in oam], [
            (0x48, 0x29, 0x02),
            (0x6C, 0x29, 0x00),
            (0x6D, 0x29, 0x00),
        ])
        self.assertEqual([(x, y) for x, y, _, _, _ in oam], [(0xE0, 0x88), (0xE0, 0x98), (0xE8, 0x98)])

        # Pose 1 (Wave: $4A/$7C/$7D)
        h.put(0x1A, 0x10)
        h.put(SPR_GFX + slot, 0x01)
        h.call_jsl(self.labels["ChickenLady"], x=slot, dbr=0x05)
        oam = h.read_oam(3)
        self.assertEqual([c for _, _, c, _, _ in oam], [0x4A, 0x7C, 0x7D])

        # Verify $3C curse Ocarina grant & milk-sale preservation
        h.put(FLUTE_FLAG, 0x00)
        h.put(SIDEQUEST2, 0x00)
        h.put(SPR_TIMERA + slot, 0x01)
        h.call_jsl(self.labels["ChickenLady"], x=slot, dbr=0x05)
        self.assertEqual(h.msg_log, [0x01BE])
        self.assertEqual(h.get(SIDEQUEST2) & 0x01, 0x01)
        self.assertEqual(h.get(SPR_MISCD + slot), 0x01)

        # Close box -> grants Ocarina ($14) + Epona's Song
        h.put(0x10, 0x09)
        h.put(SPR_TIMERA + slot, 0x00)
        h.call_jsl(self.labels["ChickenLady"], x=slot, dbr=0x05)
        self.assertEqual(h.received_items, [0x14])
        self.assertEqual(h.get(FLUTE_FLAG), 0x01)

        # Subsequent visit sells milk for 30r
        h.put16(RUPEES, 50)
        h.put(BOTTLES, 0x02)
        h.put(SPR_TIMERA + slot, 0x01)
        h.call_jsl(self.labels["ChickenLady"], x=slot, dbr=0x05)
        self.assertEqual(h.msg_log[-1], 0x0187)
        h.put(0x10, 0x09)
        h.put(SPR_TIMERA + slot, 0x00)
        h.put(CHOICE_IDX, 0x00)
        h.call_jsl(self.labels["ChickenLady"], x=slot, dbr=0x05)
        self.assertEqual(h.msg_log[-1], 0x0188)
        self.assertEqual(h.get16(RUPEES), 20)
        self.assertEqual(h.get(BOTTLES), 0x0A)

    def test_milk_cart_oam_hflip_clipping_pet_and_epona_yield(self) -> None:
        h = self.new_harness()
        slot = 2
        h.put(0x10, 0x09)
        h.put(0x8A, 0x00)
        h.put16(CAM_X, 0x0100)
        h.put16(CAM_Y, 0x0100)
        h.set_spr_pos(0x01A0, 0x0190, slot)
        h.put(SPR_STATE + slot, 0x09)
        h.put(SPR_SUBTYPE + slot, SUB_MILK_CART)

        h.call_jsl(self.labels["Sprite_WaywardVillager_Prep"], x=slot, dbr=0x00)
        self.assertEqual(h.get(WW_VRAM_STATE), 0x80)
        h.put(WW_VRAM_STATE, 0x01)

        # Frame 0, Facing Left ($29): $40/$42/$44/$60/$62/$64 at (-16, 0, +16) x (-16, 0)
        h.put(SPR_MISCA + slot, 0x00)
        h.put(0x1A, 0x00)
        h.call_jsl(self.labels["Sprite_WaywardVillager_Long"], x=slot, dbr=0x00)
        oam = h.read_oam(6)
        self.assertEqual([c for _, _, c, _, _ in oam], [0x40, 0x42, 0x44, 0x60, 0x62, 0x64])
        self.assertEqual([p for _, _, _, p, _ in oam], [0x29] * 6)
        self.assertEqual([(x, y) for x, y, _, _, _ in oam], [
            (0x90, 0x80), (0xA0, 0x80), (0xB0, 0x80),
            (0x90, 0x90), (0xA0, 0x90), (0xB0, 0x90),
        ])
        self.assertEqual(h.solid_count, 1)

        # Frame 1, Facing Right H-flip ($69): mirrored X (+16, 0, -16) & $46/$42/$44/$66/$68/$6A
        h.put(SPR_MISCA + slot, 0x01)
        h.put(SPR_FRAME + slot, 0x01)
        h.put(0x1A, 0x20)
        h.call_jsl(self.labels["Sprite_WaywardVillager_Long"], x=slot, dbr=0x00)
        oam = h.read_oam(6)
        self.assertEqual([c for _, _, c, _, _ in oam], [0x46, 0x42, 0x44, 0x66, 0x68, 0x6A])
        self.assertEqual([p for _, _, _, p, _ in oam], [0x69] * 6)
        self.assertEqual([(x, y) for x, y, _, _, _ in oam], [
            (0xB0, 0x80), (0xA0, 0x80), (0x90, 0x80),
            (0xB0, 0x90), (0xA0, 0x90), (0x90, 0x90),
        ])

        # 9-bit negative-X clipping on left screen edge: sx = 4 -> left tile dx=-16 -> x=-12 ($F4, hi=$03)
        h.put(SPR_MISCA + slot, 0x00)
        h.set_spr_pos(0x0104, 0x0190, slot)
        h.call_jsl(self.labels["Sprite_WaywardVillager_Long"], x=slot, dbr=0x00)
        oam = h.read_oam(6)
        self.assertEqual(oam[0][0], 0xF4)
        self.assertEqual(oam[0][4], 0x03)  # 16x16 ($02) | negative X MSB ($01)
        # Fully past -15 (sx = -2 -> x = -18): clipped offscreen (Y = $F0)
        h.set_spr_pos(0x00FE, 0x0190, slot)
        h.call_jsl(self.labels["Sprite_WaywardVillager_Long"], x=slot, dbr=0x00)
        oam = h.read_oam(6)
        self.assertEqual(oam[0][1], 0xF0)

        # Gentle A-press chime on foot (SFX2.$20)
        h.set_spr_pos(0x01A0, 0x0190, slot)
        h.put16(LINK_X, 0x01B0)
        h.put16(LINK_Y, 0x0198)
        h.put(0xF6, 0x80)
        h.put(SPR_TIMERA + slot, 0x00)
        h.put(0x012E, 0x00)
        h.call_jsl(self.labels["Sprite_WaywardVillager_Long"], x=slot, dbr=0x00)
        self.assertEqual(h.get(0x012E), 0x20)
        self.assertEqual(h.get(0xF6) & 0x80, 0x00)
        self.assertEqual(h.get(SPR_TIMERA + slot), 0x1E)

        # Epona coexistence ($02B2 == #$09): MUST skip solid collision & ignore A-press!
        solid_before = h.solid_count
        h.put(CURRENT_MASK, HORSE_MASK_ID)
        h.put(SPR_TIMERA + slot, 0x00)
        h.put(0xF6, 0x80)
        h.put(0x012E, 0x00)
        h.call_jsl(self.labels["Sprite_WaywardVillager_Long"], x=slot, dbr=0x00)
        self.assertEqual(h.solid_count, solid_before, "Cart must yield solid push-back to mounted Epona!")
        self.assertEqual(h.get(0x012E), 0x00)
        self.assertEqual(h.get(0xF6) & 0x80, 0x80)

    def test_malon_market_vendor_and_epona_yield(self) -> None:
        h = self.new_harness()
        slot = 4
        h.put(0x10, 0x09)
        h.put(0x8A, 0x23)
        h.put16(CAM_X, 0x0680)
        h.put16(CAM_Y, 0x08C0)
        h.set_spr_pos(0x0720, 0x0920, slot)
        h.put(SPR_STATE + slot, 0x09)
        h.put(SPR_SUBTYPE + slot, SUB_MALON_MARKET)
        h.put(SPR_MISCA + slot, 0x01)  # H-flip right -> bottom 8x8 tiles swap X!
        h.put(WW_VRAM_STATE, 0x01)
        h.put(WW_LAST_AREA, 0x23)
        h.put(SPR_GFX + slot, 0x02)  # Side1 ($4C/$6E/$6F)

        # Mounted on Epona -> draws H-flipped Malon, skips solid collision AND solicited talk!
        h.put(CURRENT_MASK, HORSE_MASK_ID)
        h.talk_accept = True
        h.call_jsl(self.labels["Sprite_WaywardVillager_Long"], x=slot, dbr=0x00)
        oam = h.read_oam(3)
        self.assertEqual([(c, p) for _, _, c, p, _ in oam], [(0x4C, 0x69), (0x6E, 0x69), (0x6F, 0x69)])
        # On H-flip, Tile 1 ($6E) moves to x+8 ($A8) and Tile 2 ($6F) moves to x+0 ($A0)
        self.assertEqual([x for x, _, _, _, _ in oam], [0xA0, 0xA8, 0xA0])
        self.assertEqual(h.solid_count, 0)
        self.assertEqual(h.msg_log, [])

        # On foot: offers $0187 and delegates milk sale to RanchGirl_SellMilk_Long
        h.put(CURRENT_MASK, 0x00)
        h.put16(RUPEES, 50)
        h.put(BOTTLES, 0x02)
        h.call_jsl(self.labels["Sprite_WaywardVillager_Long"], x=slot, dbr=0x00)
        self.assertEqual(h.solid_count, 1)
        self.assertEqual(h.msg_log, [0x0187])
        self.assertEqual(h.get(SPR_MISCD + slot), 0x02)

        # Box closes with Buy (choice 0)
        h.put(0x10, 0x09)
        h.put(CHOICE_IDX, 0x00)
        h.talk_accept = False
        h.call_jsl(self.labels["Sprite_WaywardVillager_Long"], x=slot, dbr=0x00)
        self.assertEqual(h.msg_log, [0x0187, 0x0188])
        self.assertEqual(h.get(SPR_MISCD + slot), 0x00)
        self.assertEqual(h.get16(RUPEES), 20)
        self.assertEqual(h.get(BOTTLES), 0x0A)

    def _active_wayward(self, h: Harness) -> list[tuple[int, int, int, int]]:
        out = []
        for s in range(16):
            if h.get(SPR_STATE + s) != 0 and h.get(SPR_TYPE + s) == SPR_ID_WAYWARD:
                x, y = h.get_spr_pos(s)
                out.append((h.get(SPR_SUBTYPE + s), h.get(SPR_MISCA + s), x, y))
        out.sort()
        return out

    def test_travel_schedule_cold_zero_all_phases_and_no_despawn(self) -> None:
        # 1. Cold zero WRAM on Loom Ranch ($00) at 00:00 uncured MUST spawn parked Milk Cart!
        h = self.new_harness()
        h.put(0x10, 0x09)
        h.put(0x8A, 0x00)
        h.put(TIME_HOURS, 0)
        h.put(SIDEQUEST2, 0x00)
        h.call_jsl(self.labels["WaywardTravel_Tick"], dbr=0x00)
        self.assertEqual(h.get(WT_LAST_IND), 0x80)
        self.assertEqual(self._active_wayward(h), [(SUB_MILK_CART, 0x01, 0x01A0, 0x0190)])
        self.assertEqual(h.get(WW_VRAM_STATE), 0x80)

        # 2. Pre-cure on $23 Midday or $11 Dusk spawns NOTHING
        for area, hr in ((0x23, 13), (0x11, 18)):
            h2 = self.new_harness()
            h2.put(0x10, 0x09)
            h2.put(0x8A, area)
            h2.put(TIME_HOURS, hr)
            h2.put(SIDEQUEST2, 0x00)
            h2.call_jsl(self.labels["WaywardTravel_Tick"], dbr=0x00)
            self.assertEqual(self._active_wayward(h2), [])

        # 3. Post-cure full 4-phase schedule (Morning $00, Midday $23, Dusk $11, Night wrap $00)
        expectations = [
            (0x00, 7,  [(SUB_MILK_CART, 0x01, 0x01A0, 0x0190)]),
            (0x23, 10, [(SUB_MILK_CART, 0x01, 0x06F0, 0x0920), (SUB_MALON_MARKET, 0x00, 0x0720, 0x0920)]),
            (0x23, 16, [(SUB_MILK_CART, 0x01, 0x06F0, 0x0920), (SUB_MALON_MARKET, 0x00, 0x0720, 0x0920)]),
            (0x11, 17, [(SUB_MILK_CART, 0x00, 0x0390, 0x0540), (SUB_MALON_MARKET, 0x00, 0x03C0, 0x0540)]),
            (0x11, 19, [(SUB_MILK_CART, 0x00, 0x0390, 0x0540), (SUB_MALON_MARKET, 0x00, 0x03C0, 0x0540)]),
            (0x00, 22, [(SUB_MILK_CART, 0x01, 0x01A0, 0x0190)]),
            (0x00, 2,  [(SUB_MILK_CART, 0x01, 0x01A0, 0x0190)]),
            # Off-schedule maps/hours stay empty
            (0x00, 13, []),
            (0x23, 22, []),
            (0x11, 12, []),
        ]
        for area, hr, expected in expectations:
            hc = self.new_harness()
            hc.put(0x10, 0x09)
            hc.put(0x8A, area)
            hc.put(TIME_HOURS, hr)
            hc.put(SIDEQUEST2, 0x01)
            hc.call_jsl(self.labels["WaywardTravel_Tick"], dbr=0x00)
            self.assertEqual(self._active_wayward(hc), expected, f"Area ${area:02X} Hour {hr}")

        # 4. Zero double-spawns & zero mid-screen despawn when clock crosses 16 -> 17 on $23
        hd = self.new_harness()
        hd.put(0x10, 0x09)
        hd.put(0x8A, 0x23)
        hd.put(TIME_HOURS, 15)
        hd.put(SIDEQUEST2, 0x01)
        hd.call_jsl(self.labels["WaywardTravel_Tick"], dbr=0x00)
        self.assertEqual(len(self._active_wayward(hd)), 2)

        # Same hour fast-path, next hour in window, and pause round-trip -> still exactly 2
        hd.call_jsl(self.labels["WaywardTravel_Tick"], dbr=0x00)
        hd.put(TIME_HOURS, 16)
        hd.call_jsl(self.labels["WaywardTravel_Tick"], dbr=0x00)
        hd.put(0x10, 0x0E)
        hd.call_jsl(self.labels["WaywardTravel_Tick"], dbr=0x00)
        self.assertEqual(hd.get(WT_LAST_IND), 0x80)  # Pause preserves outdoor cache
        hd.put(0x10, 0x09)
        hd.put(TIME_HOURS, 17)  # Hour rolls past Midday window while on screen!
        hd.call_jsl(self.labels["WaywardTravel_Tick"], dbr=0x00)
        self.assertEqual(len(self._active_wayward(hd)), 2, "Must NEVER mid-screen despawn active travelers!")

        # Entering indoors ($1B = 1) invalidates cache ($01) so re-entering OW resyncs
        hd.put(0x1B, 0x01)
        hd.call_jsl(self.labels["WaywardTravel_Tick"], dbr=0x00)
        self.assertEqual(hd.get(WT_LAST_IND), 0x01)

    def test_road_enemy_thinning_and_epona_coexistence(self) -> None:
        h = self.new_harness()
        h.put(0x10, 0x09)
        h.put(0x8A, 0x11)  # Ranch Path corridor road
        h.put(TIME_HOURS, 18)  # Dusk: Milk Cart ($0390,$0540) + Malon ($03C0,$0540)
        h.put(SIDEQUEST2, 0x01)

        def seed(slot: int, spr_id: int, x: int, y: int, *, props0: int = 0x00, boss: int = 0x00) -> None:
            h.put(SPR_STATE + slot, 0x09)
            h.put(SPR_TYPE + slot, spr_id)
            h.set_spr_pos(x, y, slot)
            h.put(SPR_PROPS0 + slot, props0)
            h.put(SPR_BOSS + slot, boss)

        # Must be CLEARED:
        seed(0, 0x41, 0x0200, 0x0540)  # Slot-1 $BC Blue Soldier (even far away)
        seed(1, 0x0D, 0x03D0, 0x0560)  # Nearby Buzzblob within 128px of traveler
        # Must be PRESERVED:
        seed(2, 0x08, 0x0220, 0x0540)  # Distant Octorok (> 128px away)
        seed(3, 0x0B, 0x03B0, 0x0540)  # Cucco
        seed(4, 0x2D, 0x03A0, 0x0548)  # Epona!
        seed(5, 0xB4, 0x03B8, 0x0544)  # NightPoe
        seed(6, 0x53, 0x03B0, 0x0540, boss=0x02)    # Boss flag
        seed(7, 0x99, 0x03B0, 0x0540, props0=0x80)  # Harmless flag

        h.call_jsl(self.labels["WaywardTravel_Tick"], dbr=0x00)

        self.assertEqual(len(self._active_wayward(h)), 2)
        self.assertEqual(h.get(SPR_STATE + 0), 0x00, "Slot-1 $BC guard must be cleared on traveler road")
        self.assertEqual(h.get(SPR_STATE + 1), 0x00, "Nearby hostile road enemy must be cleared")
        for kept, desc in (
            (2, "distant Octorok"),
            (3, "Cucco"),
            (4, "Epona ($2D)"),
            (5, "NightPoe ($B4)"),
            (6, "Boss"),
            (7, "Harmless NPC"),
        ):
            self.assertEqual(h.get(SPR_STATE + kept), 0x09, f"{desc} must be preserved!")

        # Non-corridor village map ($23) must NOT run road-enemy thinning
        hv = self.new_harness()
        hv.put(0x10, 0x09)
        hv.put(0x8A, 0x23)
        hv.put(TIME_HOURS, 13)
        hv.put(SIDEQUEST2, 0x01)
        hv.put(SPR_STATE + 0, 0x09)
        hv.put(SPR_TYPE + 0, 0x0D)
        hv.set_spr_pos(0x0710, 0x0920, 0)
        hv.call_jsl(self.labels["WaywardTravel_Tick"], dbr=0x00)
        self.assertEqual(hv.get(SPR_STATE + 0), 0x09)


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
"""LakeSNES 65816 + ROM + asset parity tests for Wave 2 4BPP:
  - Minecarts ($A3) & SwitchTrack ($B0) in Bank $74 tail ($74D280..$74FFFF)
  - Village Cats ($28 Action 3) & Cuccos ($0B) in Bank $73 ($739E00..$73DFFF)
  - WRAM partition strictly inside $7F5AE0..$7F5AEF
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
from _lakesnes_cache import Cpu, load_lakesnes_lib  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Scripts" / "Generate"))
import build_minecart_switch_4bpp as mc4  # noqa: E402
import sync_yaze_editable_art as yaze_sync  # noqa: E402

SPR_ACTION = 0x0D80
SPR_GFX = 0x0DC0
SPR_STATE = 0x0DD0
SPR_TIMERA = 0x0DF0
SPR_TYPE = 0x0E20
SPR_SUBTYPE = 0x0E30
SPR_NBROAM = 0x0E40
SPR_GFXPROPS = 0x0E60
SPR_DELAY = 0x0E80
SPR_MISCE = 0x0EB0
SPR_PROPS = 0x0F50
SPR_HEIGHT = 0x0F70

OAM = 0x0800
OAM_HI = 0x0A20

PALB_SPR6A = 0x7EC4C0
PAL_SPR6A = 0x7EC6C0
WRAM_WORLD = 0x7EF3CA

# Exact WRAM partition ($7F5AE0..$7F5AEF)
MINECART_VRAM_STATE = 0x7F5AE0
MINECART_LAST_ROOM_LO = 0x7F5AE1
MINECART_LAST_ROOM_HI = 0x7F5AE2
MINECART_LAST_IND = 0x7F5AE3
MINECART_PAL_APPLIED = 0x7F5AE4
CAT_VRAM_STATE = 0x7F5AE6
CAT_LAST_AREA = 0x7F5AE7
CAT_LAST_ROOM_HI = 0x7F5AE8
CAT_LAST_IND = 0x7F5AE9
CAT_COAT_PAGE = 0x7F5AEA
CAT_STAGE_MASK = 0x7F5AEB
CUCCO_VRAM_STATE = 0x7F5AEC
CUCCO_LAST_AREA = 0x7F5AED
CUCCO_LAST_IND = 0x7F5AEE
CUCCO_LAYOUT_MODE = 0x7F5AEF


def find_asar() -> str | None:
    return shutil.which("z3asm") or shutil.which("asar")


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
incsrc "Util/macros.asm"
incsrc "Config/feature_flags.asm"
incsrc "Config/module_flags.asm"
!DISABLE_ITEMS = 0
!DISABLE_SPRITES = 0
!SPECIAL_OVERWORLD_NATIVE = 0
!NMI_ARBITER_DEFINED = 1
incsrc "Core/structs.asm"
incsrc "Core/ram.asm"

namespace Oracle
  incsrc "Core/sram.asm"
  incsrc "Core/symbols.asm"
namespace off

incsrc "Core/sprite_macros.asm"
incsrc "Sprites/sprite_registry_ids.asm"

NmiArbiter_TrySpend = $68FE00
ExpandedObj_Bank73_End = $73A800
MapleEvent_Bank74End = $74D280
VillageDog_FormInteractLong = $2B8000
Sprite_ShowSolicitedMessageIfPlayerFacing = $05FB00
Sprite_CheckDamageFromPlayer = $05FB10
Sprite_CheckDamageToPlayer = $05FB20
Sprite_MoveLong = $05FB30
Sprite_IsToRightOfPlayer = $05FB40
Sound_SetSfx2PanLong = $05FB50
Sound_SetSfx3PanLong = $05FB60

SpriteDraw_Tabulated = $05DF75
Sprite_DrawShadow = $06DC54
Sprite_PrepOamCoord = $06E416
OAM_AllocateFromRegionB = $0DBA84
SpriteDraw_SingleLarge_long = $06DBF0

; Bank $06 wrapper trampolines into hooked vanilla sites
org $06F900
Test_CuccoDrawCall:
  JSR $A5D7
  RTL

org $06F910
Test_CatDrawCall:
  JSR $AF1A
  RTL

namespace Oracle
  incsrc "Sprites/Objects/minecart_4bpp.asm"
  incsrc "Sprites/NPCs/cats_cuccos_4bpp.asm"
  org $2BDC00
  incsrc "Sprites/NPCs/village_animals.asm"
namespace off
"""


def compile_standalone() -> tuple[bytes, dict[str, int]]:
    asar = find_asar()
    if not asar:
        raise AssertionError("z3asm/asar binary required")
    with tempfile.TemporaryDirectory(prefix="oos-wave2-4bpp-") as tmp:
        td = Path(tmp)
        src, rom, sym = td / "main.asm", td / "test.sfc", td / "test.sym"
        src.write_text(HARNESS_ASM, encoding="utf-8")
        buf = bytearray(0x400000)

        # Pre-seed vanilla hook bytes checked by cats_cuccos_4bpp.asm & village_animals.asm
        seeds = {
            0x06A5D7: bytes.fromhex("20 10 DC BD B0 0E 60"),
            0x06DBF0: bytes.fromhex("8B 4B AB 20"),
            0x06F244: bytes.fromhex("BD 20 0E C9 0B F0 0C C9 4A F0 08"),
            0x05A8CE: bytes.fromhex("20 93 AB 20 ED F9"),
            0x068CA1: bytes.fromhex("A5 A0 A0 00 D9 99 8C F0 03 C8 D0 F8"),
            0x06AE34: bytes.fromhex("BD F0 0D D0 19"),
            0x06AF1A: bytes.fromhex("BD 80 0E 0A 7D C0 0D 60"),
        }
        for snes_addr, raw in seeds.items():
            pc = lorom_pc(snes_addr)
            buf[pc : pc + len(raw)] = raw

        rom.write_bytes(buf)
        cmd = [asar]
        if Path(asar).name != "z3asm":
            cmd.append("--no-title-check")
        cmd.extend([f"-I{ROOT}", "--symbols=wla", f"--symbols-path={sym}", str(src), str(rom)])
        res = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True, errors="replace")
        if res.returncode != 0:
            raise AssertionError(f"asar failed:\n{res.stdout}\n{res.stderr}")
        return rom.read_bytes(), parse_sym(sym)


class Harness:
    def __init__(self, lib, rom: bytes, labels: dict[str, int]):
        self.lib = lib
        self.rom = rom
        self.labels = labels
        self.ram = bytearray(0x20000)
        self.stubs: dict[int, object] = {}
        self.io: dict[int, int] = {}
        self.dmas: list[tuple[int, int, int]] = []
        self.vram_slots: dict[int, bytes] = {}
        self.vblank_budget_full = False
        self.tryspend_calls: list[int] = []
        self.screen = (0x0080, 0x0070)
        self.offscreen = False
        self.shadow_calls: list[tuple[int, int, int, int]] = []
        self.single_large_calls: list[int] = []
        self.tabulated_calls: list[tuple[int, int]] = []
        self._read_cb = C.CFUNCTYPE(C.c_uint8, C.c_void_p, C.c_uint32)(lambda _, a: self.read(a))
        self._write_cb = C.CFUNCTYPE(None, C.c_void_p, C.c_uint32, C.c_uint8)(lambda _, a, v: self.write(a, v))
        self._idle_cb = C.CFUNCTYPE(None, C.c_void_p, C.c_bool)(lambda *_: None)
        self.p = lib.cpu_init(None, self._read_cb, self._write_cb, self._idle_cb)
        self.cpu = self.p.contents
        self._install_stubs()

    def addr(self, name: str) -> int:
        return self.labels.get(name) or self.labels[f"Oracle_{name}"]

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
        if (addr & 0x7FFFFF) in self.stubs:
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
                src = (
                    self.io.get(0x4302, 0)
                    | (self.io.get(0x4303, 0) << 8)
                    | (self.io.get(0x4304, 0) << 16)
                )
                sz = self.io.get(0x4305, 0) | (self.io.get(0x4306, 0) << 8)
                self.dmas.append((vm, src, sz))
                pc = lorom_pc(src)
                self.vram_slots[vm] = self.rom[pc : pc + sz]

    def get(self, addr: int) -> int:
        return self.read(addr)

    def get16(self, addr: int) -> int:
        return self.get(addr) | (self.get(addr + 1) << 8)

    def put(self, addr: int, val: int) -> None:
        self.write(addr, val)

    def put16(self, addr: int, val: int) -> None:
        self.put(addr, val & 0xFF)
        self.put(addr + 1, (val >> 8) & 0xFF)

    def _install_stubs(self) -> None:
        def stub_tryspend(h: "Harness") -> None:
            h.tryspend_calls.append(h.cpu.a & 0xFFFF)
            h.cpu.c = h.vblank_budget_full

        def stub_prep_oam(h: "Harness") -> None:
            h.cpu.c = h.offscreen
            h.put16(0x00, h.screen[0] & 0xFFFF)
            h.put16(0x02, h.screen[1] & 0xFFFF)
            h.put(0x05, 0x20)
            h.put16(0x90, OAM)
            h.put16(0x92, OAM_HI)

        def stub_alloc_oam(h: "Harness") -> None:
            h.put16(0x90, OAM)
            h.put16(0x92, OAM_HI)

        def stub_shadow(h: "Harness") -> None:
            slot_idx = h.cpu.x & 0xFF
            nbroam = h.get(SPR_NBROAM + slot_idx)
            h.shadow_calls.append((slot_idx, h.get16(0x00), h.get16(0x02), nbroam))

        def stub_single_large(h: "Harness") -> None:
            h.single_large_calls.append(h.cpu.x & 0xFF)

        def stub_tabulated(h: "Harness") -> None:
            h.tabulated_calls.append((h.get(0x06), h.get(0x07)))

        for target, fn in (
            (self.addr("NmiArbiter_TrySpend"), stub_tryspend),
            (self.addr("Sprite_PrepOamCoord"), stub_prep_oam),
            (self.addr("OAM_AllocateFromRegionB"), stub_alloc_oam),
            (self.addr("Sprite_DrawShadow"), stub_shadow),
            (self.addr("SpriteDraw_SingleLarge_long"), stub_single_large),
            (self.addr("SpriteDraw_Tabulated"), stub_tabulated),
        ):
            self.stubs[target & 0x7FFFFF] = fn

    def call_jsl(
        self,
        target: int,
        *,
        a: int = 0,
        x: int = 0,
        y: int = 0,
        mf: bool = True,
        xf: bool = True,
        dbr: int = 0,
        max_ops: int = 50000,
    ) -> None:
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
        for _ in range(max_ops):
            pc24 = (c.k << 16) | c.pc
            if pc24 == 0x7E1FFF:
                return
            masked = pc24 & 0x7FFFFF
            if masked in self.stubs:
                self.stubs[masked](self)
            self.lib.cpu_runOpcode(self.p)
        raise AssertionError(f"call_jsl(${target:06X}) exceeded {max_ops} ops at ${c.k:02X}:{c.pc:04X}")


class TestCatsCuccosMinecarts4Bpp(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.rom, cls.labels = compile_standalone()
        cls.lib = load_lakesnes_lib(root=ROOT, cpu_cls=Cpu, optional=False)

    def _new(self) -> Harness:
        return Harness(self.lib, self.rom, self.labels)

    def test_01_assets_manifest_and_bank_wram_bounds(self) -> None:
        mc4.check_assets()
        manifest = yaze_sync.load_manifest()
        ids = {e["id"] for e in manifest["assets"]}
        self.assertTrue({"village_cats_4bpp", "village_cuccos_4bpp", "minecart_switch"} <= ids)

        cats_raw = (ROOT / "Data/graphics/npcs/village_cats_4bpp.4bpp").read_bytes()
        cuccos_raw = (ROOT / "Data/graphics/npcs/village_cuccos_4bpp.4bpp").read_bytes()
        mc_raw = (ROOT / "Data/graphics/sprites/minecart_switch.4bpp").read_bytes()
        mc_pal = (ROOT / "Data/graphics/sprites/minecart_switch.pal").read_bytes()
        self.assertEqual(len(cats_raw), 8192)
        self.assertEqual(len(cuccos_raw), 2048)
        self.assertEqual(len(mc_raw), 2048)
        self.assertEqual(len(mc_pal), 32)

        # ROM bank partitions: Bank $73 ($73A800..$73DFFF) & Bank $74 tail ($74D280..$74FFFF)
        b73_s = self.labels["Oracle_CatsCuccos4Bpp_Bank73Start"]
        b73_e = self.labels["Oracle_CatsCuccos4Bpp_Bank73End"]
        b74_s = self.labels["Oracle_Minecart4Bpp_Bank74Start"]
        b74_e = self.labels["Oracle_Minecart4Bpp_Bank74End"]
        self.assertEqual(b73_s, 0x73A800)
        self.assertLessEqual(b73_e, 0x73E000)
        self.assertEqual(b74_s, 0x74D280)
        self.assertLessEqual(b74_e, 0x750000)

        # Exact payload parity in ROM
        cats_pc = lorom_pc(self.labels["Oracle_Cats_GfxStart"])
        cuccos_pc = lorom_pc(self.labels["Oracle_Cuccos_GfxStart"])
        mc_pc = lorom_pc(self.labels["Oracle_Minecart_GfxStart"])
        pal_pc = lorom_pc(self.labels["Oracle_Minecart_PalStart"])
        self.assertEqual(self.rom[cats_pc : cats_pc + 8192], cats_raw)
        self.assertEqual(self.rom[cuccos_pc : cuccos_pc + 2048], cuccos_raw)
        self.assertEqual(self.rom[mc_pc : mc_pc + 2048], mc_raw)
        self.assertEqual(self.rom[pal_pc : pal_pc + 32], mc_pal)

        # WRAM strict bounds ($7F5AE0..$7F5AEF), zero overlap with RunningMan ($7F5ADB..$7F5ADD) or Lane C ($7F5AF0+)
        wram_addrs = [
            self.labels["Oracle_Minecart_VramState"],
            self.labels["Oracle_Minecart_LastRoomLo"],
            self.labels["Oracle_Minecart_LastRoomHi"],
            self.labels["Oracle_Minecart_LastInd"],
            self.labels["Oracle_Minecart_PalApplied"],
            self.labels["Oracle_Minecart_LastWorld"],
            self.labels["Oracle_Cat_VramState"],
            self.labels["Oracle_Cat_LastArea"],
            self.labels["Oracle_Cat_LastRoomHi"],
            self.labels["Oracle_Cat_LastInd"],
            self.labels["Oracle_Cat_CoatPage"],
            self.labels["Oracle_Cat_StageMask"],
            self.labels["Oracle_Cucco_VramState"],
            self.labels["Oracle_Cucco_LastArea"],
            self.labels["Oracle_Cucco_LastInd"],
            self.labels["Oracle_Cucco_LayoutMode"],
        ]
        self.assertEqual(len(set(wram_addrs)), 16)
        self.assertEqual(min(wram_addrs), 0x7F5AE0)
        self.assertEqual(max(wram_addrs), 0x7F5AEF)

    def test_02_minecart_vram_dma_palette_sync_and_exit_cleanup(self) -> None:
        ensure = self._new().addr("Minecart_EnsureVramLoaded")
        nmi = self._new().addr("Minecart_NmiUpload")
        cleanup = self._new().addr("Minecart_CleanupOnRoomOrAreaChange")
        mc_raw = (ROOT / "Data/graphics/sprites/minecart_switch.4bpp").read_bytes()
        mc_pal = (ROOT / "Data/graphics/sprites/minecart_switch.pal").read_bytes()

        # 1) Room $0077 (SwitchTrack $B0 only) during fade ($11=1) arms $80 and syncs SP-6 C1..C15
        h = self._new()
        h.put(0x1B, 0x01)
        h.put16(0xA0, 0x0077)
        h.put(0x11, 0x01)
        h.put(SPR_STATE + 2, 0x09)
        h.put(SPR_TYPE + 2, 0xB0)
        h.put16(0x0ADC, 0x1E00)
        h.call_jsl(ensure, a=0x1234, x=0x5678, y=0x9ABC, mf=False, xf=False, dbr=0x31)
        self.assertEqual((h.cpu.a, h.cpu.x, h.cpu.y, h.cpu.db), (0x1234, 0x5678, 0x9ABC, 0x31))
        self.assertFalse(h.cpu.mf)
        self.assertFalse(h.cpu.xf)
        self.assertEqual(h.get(MINECART_VRAM_STATE), 0x80)
        self.assertEqual(h.get(MINECART_PAL_APPLIED), 0x01)
        self.assertEqual(h.get(0x15), 0x01)
        # C1..C15 written to both PALB_SPR6A ($7EC4C2) and PAL_SPR6A ($7EC6C2)
        self.assertEqual(bytes(h.get(PALB_SPR6A + i) for i in range(2, 32)), mc_pal[2:32])
        self.assertEqual(bytes(h.get(PAL_SPR6A + i) for i in range(2, 32)), mc_pal[2:32])

        # Once $11 == 0, Minecart_EnsureVramLoaded promotes PalApplied -> 2 and resyncs if clobbered
        h.put(0x11, 0x00)
        h.put16(PAL_SPR6A + 30, 0x0000)
        h.call_jsl(ensure, a=0x0002, x=0x0002, y=0x0000, dbr=0x31)
        self.assertEqual(h.get(MINECART_PAL_APPLIED), 0x02)
        self.assertEqual(bytes(h.get(PAL_SPR6A + i) for i in range(2, 32)), mc_pal[2:32])

        # 2) Budget denial yields cleanly
        h.vblank_budget_full = True
        h.call_jsl(nmi, mf=True, xf=False)
        self.assertFalse(h.cpu.c)
        self.assertEqual(h.dmas, [])
        h.vblank_budget_full = False

        # 3) 8 stages upload bit-exact 2,048 B into Slot 1 ($5400..$57FF)
        for stage in range(8):
            h.call_jsl(nmi, mf=True, xf=False)
            self.assertTrue(h.cpu.c)
            self.assertEqual(h.io.get(0x4304), 0x7E)
            self.assertEqual(h.get(MINECART_VRAM_STATE), 0x01 if stage == 7 else 0x81 + stage)
        self.assertEqual([(vm, sz) for vm, _, sz in h.dmas], [(0x5400 + s * 0x80, 256) for s in range(8)])
        self.assertEqual(b"".join(h.vram_slots[0x5400 + s * 0x80] for s in range(8)), mc_raw)

        # 4) Cleanup on exit scrubs C8..C15 and clears VramState + PalApplied
        h.put(0x15, 0x00)
        h.put(CAT_VRAM_STATE, 0x01)
        h.put(CUCCO_VRAM_STATE, 0x01)
        h.call_jsl(cleanup, a=0x55, x=0x12, y=0x34, dbr=0x34)
        self.assertEqual((h.cpu.a & 0xFF, h.cpu.x & 0xFF, h.cpu.y & 0xFF, h.cpu.db), (0x55, 0x12, 0x34, 0x34))
        self.assertEqual(h.get(MINECART_VRAM_STATE), 0x00)
        self.assertEqual(h.get(MINECART_PAL_APPLIED), 0x00)
        self.assertEqual(h.get(CAT_VRAM_STATE), 0x00)
        self.assertEqual(h.get(CUCCO_VRAM_STATE), 0x00)
        self.assertEqual(h.get(0x15), 0x01)
        self.assertEqual(bytes(h.get(PALB_SPR6A + i) for i in range(16, 32)), bytes(16))
        self.assertEqual(bytes(h.get(PAL_SPR6A + i) for i in range(16, 32)), bytes(16))
        # C1..C7 preserved untouched
        self.assertEqual(bytes(h.get(PAL_SPR6A + i) for i in range(2, 16)), mc_pal[2:16])

        # 5) Abyss WORLDFLAG == #$40 stays inert
        h2 = self._new()
        h2.put(0x1B, 0x01)
        h2.put16(0xA0, 0x0087)
        h2.put(WRAM_WORLD, 0x40)
        h2.put(SPR_STATE + 0, 0x09)
        h2.put(SPR_TYPE + 0, 0xA3)
        h2.call_jsl(ensure)
        self.assertEqual(h2.get(MINECART_VRAM_STATE), 0x00)

    def test_03_cucco_vram_modes_runningman_coexistence_and_draw_oam(self) -> None:
        cucco_draw = self._new().addr("Test_CuccoDrawCall")
        cucco_nmi = self._new().addr("Cucco_NmiUpload")
        cuccos_raw = (ROOT / "Data/graphics/npcs/village_cuccos_4bpp.4bpp").read_bytes()

        # Mode 1: OW $00 (Toto Ranch) streams 1,024 B (Row 0+1) -> $5200..$53FF (0 overlap w/ RunningMan $5C00..$5FFF!)
        h = self._new()
        h.put(0x1B, 0x00)
        h.put(0x8A, 0x00)
        h.put(WRAM_WORLD, 0x00)
        h.put16(0x0ADC, 0x1E00)
        h.put(SPR_STATE + 0, 0x09)
        h.put(SPR_TYPE + 0, 0x0B)
        h.put(SPR_MISCE + 0, 0x05)  # verify returned A == $0EB0,X
        h.call_jsl(cucco_draw, x=0, dbr=0x06)
        self.assertEqual(h.get(CUCCO_VRAM_STATE), 0x80)
        self.assertEqual(h.get(CUCCO_LAYOUT_MODE), 0x01)
        self.assertEqual(h.single_large_calls, [])  # hides during staging (zero wrong-color vanilla Cucco flash)
        self.assertEqual(h.cpu.a & 0xFF, 0x05)

        for _ in range(4):
            h.call_jsl(cucco_nmi, mf=True, xf=False)
            self.assertTrue(h.cpu.c)
        self.assertEqual(h.get(CUCCO_VRAM_STATE), 0x01)
        self.assertEqual([(vm, sz) for vm, _, sz in h.dmas], [(0x5200 + s * 0x80, 256) for s in range(4)])
        self.assertEqual(b"".join(h.vram_slots[0x5200 + s * 0x80] for s in range(4)), cuccos_raw[:1024])

        # Draw live OW $00 Cuccos: variant 0 (White Idle $20, attr $29), variant 3 peck (White Peck $22, NOT wings-up $28!)
        h.screen = (0x0120, 0x0060)
        h.put(SPR_GFX + 0, 0x00)
        h.put(SPR_PROPS + 0, 0x00)  # unflipped left
        h.put(SPR_GFXPROPS + 0, 0x10)
        h.call_jsl(cucco_draw, x=0, dbr=0x06)
        self.assertEqual((h.get(OAM + 0), h.get(OAM + 1), h.get(OAM + 2), h.get(OAM + 3), h.get(OAM_HI)), (0x20, 0x60, 0x20, 0x29, 0x03))
        self.assertEqual(h.get(SPR_MISCE + 0), h.cpu.a & 0xFF)
        self.assertEqual(len(h.shadow_calls), 1)
        h.put(SPR_STATE + 3, 0x09)
        h.put(SPR_TYPE + 3, 0x0B)
        h.put(SPR_GFX + 3, 0x01)
        h.put(SPR_PROPS + 3, 0x00)
        h.call_jsl(cucco_draw, x=3, dbr=0x06)
        self.assertEqual((h.get(OAM + 2), h.get(OAM + 3)), (0x22, 0x29))  # White Peck, never $28 flap on ground

        # OW $00 RunningMan active ($7F5ADB != 0): while Cucco streams ($80), skip garbled vanilla $EA/$EC fallback
        h_rm = self._new()
        h_rm.put(0x1B, 0x00)
        h_rm.put(0x8A, 0x00)
        h_rm.put(0x7F5ADB, 0x01)  # RunningMan_VramState == live in Slot 3
        h_rm.put(SPR_STATE + 0, 0x09)
        h_rm.put(SPR_TYPE + 0, 0x0B)
        h_rm.put(SPR_GFXPROPS + 0, 0x10)
        h_rm.call_jsl(cucco_draw, x=0, dbr=0x06)
        self.assertEqual(h_rm.get(CUCCO_VRAM_STATE), 0x80)
        self.assertEqual(h_rm.single_large_calls, [])  # suppressed garbled Slot-3 fallback!
        self.assertEqual(len(h_rm.shadow_calls), 1)

        # Mode 4: OW $23 (Wayward Village) streams tile-carved 768 B (256+256+128+128) into
        # $5C40..$5CFF + $5D40..$5DFF (CHR $C4..$CF / $D4..$DF), preserving OldSnitch ($3D:
        # $C0..$C3, $D0..$D3, $E0..$E9, $F0..$F9), VillageDog ($25: Slot 0), & vanilla $EA/$EC!
        h23 = self._new()
        h23.put(0x1B, 0x00)
        h23.put(0x8A, 0x23)
        h23.put(SPR_STATE + 1, 0x09)
        h23.put(SPR_TYPE + 1, 0x0B)
        h23.put(SPR_STATE + 2, 0x09)
        h23.put(SPR_TYPE + 2, 0x0B)
        h23.put16(0x0ADC, 0x1E00)
        h23.call_jsl(cucco_draw, x=1, dbr=0x06)
        self.assertEqual(h23.get(CUCCO_LAYOUT_MODE), 0x04)
        self.assertEqual(h23.get(CUCCO_VRAM_STATE), 0x80)
        self.assertEqual(h23.single_large_calls, [])  # hides during staging (zero wrong-color vanilla Cucco flash)
        for _ in range(4):
            h23.call_jsl(cucco_nmi, mf=True, xf=False)
            self.assertTrue(h23.cpu.c)
        self.assertEqual(h23.get(CUCCO_VRAM_STATE), 0x01)
        self.assertEqual(h23.tryspend_calls, [256, 256, 128, 128])
        self.assertEqual(
            [(vm, sz) for vm, _, sz in h23.dmas],
            [(0x5C40, 256), (0x5D40, 256), (0x5CC0, 128), (0x5DC0, 128)],
        )
        # Bit-exact VRAM payload verification for White ($000/$200) and Gold ($140/$340) slices
        self.assertEqual(h23.vram_slots[0x5C40], cuccos_raw[0x000:0x100])
        self.assertEqual(h23.vram_slots[0x5D40], cuccos_raw[0x200:0x300])
        self.assertEqual(h23.vram_slots[0x5CC0], cuccos_raw[0x140:0x1C0])
        self.assertEqual(h23.vram_slots[0x5DC0], cuccos_raw[0x340:0x3C0])
        # Prove zero overlap with OldSnitch ($3D) VRAM words [$5C00..$5C3F, $5D00..$5D3F, $5E00..$5F9F]
        for vm, _, sz in h23.dmas:
            words = set(range(vm, vm + sz // 2))
            self.assertTrue(words.isdisjoint(range(0x5000, 0x5400)))  # VillageDog Slot 0
            self.assertTrue(words.isdisjoint(range(0x5C00, 0x5C40)))  # OldSnitch $C0/$C2 top
            self.assertTrue(words.isdisjoint(range(0x5D00, 0x5D40)))  # OldSnitch $C0/$C2 bot
            self.assertTrue(words.isdisjoint(range(0x5E00, 0x6000)))  # OldSnitch $E0..$E8, Cat, NightPoe, $EA/$EC

        # Mode 4 OAM CHR: slot 1 White Carried Flap ($CA, $69), slot 2 Gold Idle ($CC, $29) & Flap ($CE, $69)
        h23.screen = (0x0050, 0x0070)
        h23.put(SPR_GFX + 1, 0x01)
        h23.put(SPR_PROPS + 1, 0x40)
        h23.put(SPR_STATE + 1, 0x0A)
        h23.call_jsl(cucco_draw, x=1, dbr=0x06)
        self.assertEqual((h23.get(OAM + 2), h23.get(OAM + 3)), (0xCA, 0x69))
        h23.put(SPR_GFX + 2, 0x00)
        h23.put(SPR_PROPS + 2, 0x00)
        h23.call_jsl(cucco_draw, x=2, dbr=0x06)
        self.assertEqual((h23.get(OAM + 2), h23.get(OAM + 3)), (0xCC, 0x29))
        h23.put(SPR_HEIGHT + 2, 0x04)
        h23.put(SPR_PROPS + 2, 0x40)
        h23.call_jsl(cucco_draw, x=2, dbr=0x06)
        self.assertEqual((h23.get(OAM + 2), h23.get(OAM + 3)), (0xCE, 0x69))

        # Mode 0: Room $0108 (Chicken House, no Cat) streams full 2,048 B -> $5C00..$5FFF
        h2 = self._new()
        h2.put(0x1B, 0x01)
        h2.put16(0xA0, 0x0108)
        h2.put(SPR_STATE + 1, 0x09)
        h2.put(SPR_TYPE + 1, 0x0B)
        h2.put(SPR_STATE + 3, 0x09)
        h2.put(SPR_TYPE + 3, 0x0B)
        h2.put16(0x0ADC, 0x1E00)
        h2.call_jsl(cucco_draw, x=1, dbr=0x06)
        self.assertEqual(h2.get(CUCCO_LAYOUT_MODE), 0x00)
        for _ in range(8):
            h2.call_jsl(cucco_nmi, mf=True, xf=False)
            self.assertTrue(h2.cpu.c)
        self.assertEqual(h2.get(CUCCO_VRAM_STATE), 0x01)
        self.assertEqual(b"".join(h2.vram_slots[0x5C00 + s * 0x80] for s in range(8)), cuccos_raw)

        # Yellow Cucco (slot 1, frame 1 -> $E2) & Carried Flap (SprState=$0A -> $E6),
        # plus slot 3 (v3) stays consistent left-facing White ($C0/$C2/$C4/$C6) instead of backwards $E8/$EA!
        h2.screen = (0x0050, 0x0070)
        h2.put(SPR_GFX + 1, 0x01)
        h2.put(SPR_PROPS + 1, 0x40)  # H-flipped right -> attr $69
        h2.put(SPR_STATE + 1, 0x0A)  # Carried => flaps ($E6)
        h2.call_jsl(cucco_draw, x=1, dbr=0x06)
        self.assertEqual((h2.get(OAM + 2), h2.get(OAM + 3)), (0xE6, 0x69))
        h2.put(SPR_GFX + 3, 0x00)
        h2.put(SPR_PROPS + 3, 0x00)
        h2.call_jsl(cucco_draw, x=3, dbr=0x06)
        self.assertEqual((h2.get(OAM + 2), h2.get(OAM + 3)), (0xC0, 0x29))

        # Transition deferral ($11 != 0) & vanilla incremental sprite upload ($19 != 0) safety
        ht = self._new()
        ht.put(0x1B, 0x00)
        ht.put(0x8A, 0x23)
        ht.put(0x11, 0x03)  # OW scroll transition active
        ht.put(SPR_STATE + 0, 0x09)
        ht.put(SPR_TYPE + 0, 0x0B)
        ht.call_jsl(cucco_draw, x=0, dbr=0x06)
        self.assertEqual(ht.get(CUCCO_VRAM_STATE), 0x00)  # deferred arming during $11 != 0
        ht.put(0x11, 0x00)
        ht.call_jsl(cucco_draw, x=0, dbr=0x06)
        self.assertEqual(ht.get(CUCCO_VRAM_STATE), 0x80)  # arms once $11 == 0
        ht.put(0x11, 0x06)  # submodule becomes nonzero before NMI
        ht.call_jsl(cucco_nmi, mf=True, xf=False)
        self.assertFalse(ht.cpu.c)
        self.assertEqual(ht.dmas, [])
        self.assertEqual(ht.get(CUCCO_VRAM_STATE), 0x80)  # preserved while deferred
        ht.put(0x11, 0x00)
        ht.put(0x19, 0x01)  # incremental sprite GFX upload active -> abort to $00 for clean restart
        ht.call_jsl(cucco_nmi, mf=True, xf=False)
        self.assertFalse(ht.cpu.c)
        self.assertEqual(ht.get(CUCCO_VRAM_STATE), 0x00)

        # Abyss ($7EF3CA == #$40) and non-village map (OW $51) cleanly fall back to SpriteDraw_SingleLarge_long
        for indoors, area, world in ((0x00, 0x00, 0x40), (0x00, 0x51, 0x00), (0x01, 0x73, 0x00)):
            h3 = self._new()
            h3.put(0x1B, indoors)
            h3.put(0x8A, area)
            h3.put16(0xA0, area)
            h3.put(WRAM_WORLD, world)
            h3.call_jsl(cucco_draw, x=2, dbr=0x06)
            self.assertEqual(h3.get(CUCCO_VRAM_STATE), 0x00)
            self.assertEqual(h3.single_large_calls, [2])

    def test_04_village_cat_coats_nmi_oam_shadow_safety_and_coexistence(self) -> None:
        cat_draw = self._new().addr("Test_CatDrawCall")
        cat_nmi = self._new().addr("Cat_NmiUpload")
        cucco_nmi = self._new().addr("Cucco_NmiUpload")
        cats_raw = (ROOT / "Data/graphics/npcs/village_cats_4bpp.4bpp").read_bytes()

        # 1) Library Room $0107 (no Cucco): Coat 1 (White Emerald-Eyes), Mode 0 ($5D00..$5FFF, 6 stages = 1,536 B)
        # Never writes to Slot 1 ($5400..$57FF), preserving Hylian Guard DMA cleanly!
        h = self._new()
        h.put(0x1B, 0x01)
        h.put16(0xA0, 0x0107)
        h.put(0x0AA3, 0x46)
        h.put(SPR_STATE + 2, 0x09)
        h.put(SPR_TYPE + 2, 0x28)
        h.put(SPR_DELAY + 2, 0x03)  # Cat action
        h.put(SPR_NBROAM + 2, 0x01)
        h.put16(0x0ADC, 0x1E00)

        h.call_jsl(cat_draw, x=2, dbr=0x06)
        self.assertEqual(h.get(CAT_VRAM_STATE), 0x80)
        self.assertEqual(h.get(CAT_COAT_PAGE), 0x01)
        self.assertEqual(h.get(CAT_STAGE_MASK), 0x00)
        self.assertEqual(h.tabulated_calls, [(1, 0)])  # falls back cleanly until VRAM is ready

        for stage in range(6):
            h.call_jsl(cat_nmi, mf=True, xf=False)
            self.assertTrue(h.cpu.c)
        self.assertEqual(h.get(CAT_VRAM_STATE), 0x01)
        self.assertEqual([(vm, sz) for vm, _, sz in h.dmas], [(0x5D00 + s * 0x80, 256) for s in range(6)])
        # Verify exact Coat 1 Rows 1..3 slice (coat*2048 + 512 .. +2048)
        self.assertEqual(b"".join(h.vram_slots[0x5D00 + s * 0x80] for s in range(6)), cats_raw[2048 + 512 : 4096])
        self.assertTrue(all(not (0x5400 <= vm < 0x5800) for vm, _, _ in h.dmas))

        # Draw Sit cat (slot 2 ^ $07 -> odd -> Sleep? Wait 2 ^ 7 = 5 -> odd -> Sleep; test Sit w/ SprTimerA != 0!)
        h.put(SPR_TIMERA + 2, 0x10)  # petted -> Sit pose ($E8/$EA + ear $DA)
        h.put(SPR_PROPS + 2, 0x00)   # unflipped right -> attr $29
        h.screen = (0x0080, 0x0070)
        h.call_jsl(cat_draw, x=2, dbr=0x06)
        self.assertEqual((h.get(OAM + 2), h.get(OAM + 3)), (0xE8, 0x29))
        self.assertEqual((h.get(OAM + 6), h.get(OAM + 7)), (0xEA, 0x29))
        self.assertEqual((h.get(OAM + 10), h.get(OAM + 11)), (0xDA, 0x29))
        self.assertEqual(h.get(OAM + 13), 0xF0)  # unused ear2 hidden
        # Shadow placed safely at OAM Slot 4 ($0E40=4 during call, then restored to 1)
        # (Index 0 is from the staging-frame legacy $BC fallback at line 563.)
        self.assertEqual(h.shadow_calls, [(2, 0x0000, 0x0000, 0x01), (2, 0x0080, 0x0070, 0x04)])
        self.assertEqual(h.get(SPR_NBROAM + 2), 0x01)

        # Walking (SprHeight > 0) + H-flip ($40) swaps L/R and flips ear1
        h.put(SPR_HEIGHT + 2, 0x02)
        h.put(0x1A, 0x00)  # Walk1
        h.put(SPR_PROPS + 2, 0x40)
        h.call_jsl(cat_draw, x=2, dbr=0x06)
        self.assertEqual((h.get(OAM + 0), h.get(OAM + 2), h.get(OAM + 3)), (0x88, 0xE0, 0x69))  # +8
        self.assertEqual((h.get(OAM + 4), h.get(OAM + 6), h.get(OAM + 7)), (0x78, 0xE2, 0x69))  # -8
        self.assertEqual((h.get(OAM + 8), h.get(OAM + 10), h.get(OAM + 11)), (0x80, 0xD2, 0x69))  # 0
        self.assertEqual((h.get(OAM + 12), h.get(OAM + 14), h.get(OAM + 15)), (0x78, 0xD3, 0x69))  # -8

        # 2) Co-located Cat ($28) + Cucco ($0B) in OW $23: strictly disjoint VRAM
        #    Cucco Mode 4 ($5C40..$5CFF/$5D40..$5DFF) vs Cat Mode 1 ($5E00..$5FFF) + preserves OldSnitch ($3D)!
        h2 = self._new()
        h2.put(0x1B, 0x00)
        h2.put(0x8A, 0x23)
        h2.put(SPR_STATE + 0, 0x09)
        h2.put(SPR_TYPE + 0, 0x0B)
        h2.put(SPR_STATE + 1, 0x09)
        h2.put(SPR_TYPE + 1, 0x28)
        h2.put(SPR_DELAY + 1, 0x03)
        h2.put(SPR_SUBTYPE + 1, 0x04)  # Orange coat override (coat 3)
        h2.put16(0x0ADC, 0x1E00)

        h2.call_jsl(h2.addr("Cucco_EnsureVramLoaded"), x=0, dbr=0x06)
        h2.call_jsl(h2.addr("Cat_EnsureVramLoaded"), x=1, dbr=0x06)
        self.assertEqual(h2.get(CUCCO_LAYOUT_MODE), 0x04)
        self.assertEqual(h2.get(CAT_STAGE_MASK), 0x01)
        self.assertEqual(h2.get(CAT_COAT_PAGE), 0x03)

        for _ in range(4):
            h2.call_jsl(cucco_nmi, mf=True, xf=False)
            h2.call_jsl(cat_nmi, mf=True, xf=False)
        cucco_vms = {vm for vm, _, _ in h2.dmas if vm < 0x5E00}
        cat_vms = {vm for vm, _, _ in h2.dmas if vm >= 0x5E00}
        self.assertEqual(cucco_vms, {0x5C40, 0x5D40, 0x5CC0, 0x5DC0})
        self.assertEqual(cat_vms, {0x5E00 + s * 0x80 for s in range(4)})
        self.assertTrue(cucco_vms.isdisjoint(cat_vms))
        self.assertEqual(b"".join(h2.vram_slots[0x5E00 + s * 0x80] for s in range(4)), cats_raw[3 * 2048 + 1024 : 4 * 2048])

        # 3) Room $000F (spriteset $45) preserves legacy vanilla Cat path cleanly (C=0, A=$06 -> $06:AF21)
        h3 = self._new()
        h3.put(0x1B, 0x01)
        h3.put16(0xA0, 0x000F)
        h3.put(0x0AA3, 0x45)
        h3.put(SPR_DELAY + 0, 0x03)
        h3.call_jsl(cat_draw, x=0, dbr=0x06)
        self.assertEqual(h3.get(CAT_VRAM_STATE), 0x00)
        self.assertEqual(h3.tabulated_calls, [])
        self.assertEqual(h3.cpu.a & 0xFF, 0x06)

        # 4) Room $0103 (Tavern): Cat ($28) forces StageMask=1 ($5E00..$5FFF) even without Cuccos,
        # preserving Innkeeper ($35: $C4/$D4,$CA/$DA) & Blind's Hut Guy ($29: $CA/$DA) in $5C00..$5DFF.
        h4 = self._new()
        h4.put(0x1B, 0x01)
        h4.put16(0xA0, 0x0103)
        h4.put(SPR_STATE + 3, 0x09)
        h4.put(SPR_TYPE + 3, 0x28)
        h4.put(SPR_DELAY + 3, 0x03)
        h4.put16(0x0ADC, 0x1E00)
        h4.call_jsl(h4.addr("Cat_EnsureVramLoaded"), x=3, dbr=0x06)
        self.assertEqual(h4.get(CAT_STAGE_MASK), 0x01)
        self.assertEqual(h4.get(CAT_COAT_PAGE), 0x03)  # Orange Ginger
        for _ in range(4):
            h4.call_jsl(cat_nmi, mf=True, xf=False)
            self.assertTrue(h4.cpu.c)
        self.assertEqual(h4.get(CAT_VRAM_STATE), 0x01)
        self.assertEqual([(vm, sz) for vm, _, sz in h4.dmas], [(0x5E00 + s * 0x80, 256) for s in range(4)])

        # 5) Room $0119 (Town Hall): Cucco ($0B) uses LayoutMode=3 ($5E00..$5FFF, CHR $E0..$EC),
        # preserving Blind's Hut Guy ($29: $CA/$DA) in $5C00..$5DFF, hiding partial fallback >= $81,
        # and fixing slot 3 peck to $E2 (not wings-up $E8).
        cucco_draw = self._new().addr("Test_CuccoDrawCall")
        cuccos_raw = (ROOT / "Data/graphics/npcs/village_cuccos_4bpp.4bpp").read_bytes()
        h5 = self._new()
        h5.put(0x1B, 0x01)
        h5.put16(0xA0, 0x0119)
        h5.put(SPR_STATE + 0, 0x09)
        h5.put(SPR_TYPE + 0, 0x0B)
        h5.put(SPR_STATE + 3, 0x09)
        h5.put(SPR_TYPE + 3, 0x0B)
        h5.put16(0x0ADC, 0x1E00)
        h5.call_jsl(cucco_draw, x=0, dbr=0x06)
        self.assertEqual(h5.get(CUCCO_LAYOUT_MODE), 0x03)
        self.assertEqual(h5.single_large_calls, [])  # Stage $80 suppresses wrong-color vanilla Cucco fallback!
        h5.call_jsl(cucco_nmi, mf=True, xf=False)
        self.assertEqual(h5.get(CUCCO_VRAM_STATE), 0x81)
        h5.call_jsl(cucco_draw, x=0, dbr=0x06)
        self.assertEqual(h5.single_large_calls, [])  # Stage >= $81 suppresses partial fallback too!
        for _ in range(3):
            h5.call_jsl(cucco_nmi, mf=True, xf=False)
            self.assertTrue(h5.cpu.c)
        self.assertEqual(h5.get(CUCCO_VRAM_STATE), 0x01)
        self.assertEqual([(vm, sz) for vm, _, sz in h5.dmas], [(0x5E00 + s * 0x80, 256) for s in range(4)])
        self.assertEqual(b"".join(h5.vram_slots[0x5E00 + s * 0x80] for s in range(4)), cuccos_raw[:1024])
        h5.screen = (0x0060, 0x0070)
        h5.put(SPR_GFX + 0, 0x00)
        h5.put(SPR_PROPS + 0, 0x00)
        h5.call_jsl(cucco_draw, x=0, dbr=0x06)
        self.assertEqual((h5.get(OAM + 2), h5.get(OAM + 3)), (0xE0, 0x29))
        h5.put(SPR_GFX + 3, 0x01)
        h5.put(SPR_PROPS + 3, 0x00)
        h5.call_jsl(cucco_draw, x=3, dbr=0x06)
        self.assertEqual((h5.get(OAM + 2), h5.get(OAM + 3)), (0xE2, 0x29))  # fixed White Peck, not $E8 flap

        # 6) Cat transition deferral ($11 != 0) & $19 abort
        hc = self._new()
        hc.put(0x1B, 0x01)
        hc.put16(0xA0, 0x0107)
        hc.put(0x11, 0x01)
        hc.put(SPR_STATE + 2, 0x09)
        hc.put(SPR_TYPE + 2, 0x28)
        hc.put(SPR_DELAY + 2, 0x03)
        hc.call_jsl(hc.addr("Cat_EnsureVramLoaded"), x=2, dbr=0x06)
        self.assertEqual(hc.get(CAT_VRAM_STATE), 0x00)
        hc.put(0x11, 0x00)
        hc.call_jsl(hc.addr("Cat_EnsureVramLoaded"), x=2, dbr=0x06)
        self.assertEqual(hc.get(CAT_VRAM_STATE), 0x80)
        hc.put(0x19, 0x01)
        hc.call_jsl(cat_nmi, mf=True, xf=False)
        self.assertFalse(hc.cpu.c)
        self.assertEqual(hc.get(CAT_VRAM_STATE), 0x00)


if __name__ == "__main__":
    unittest.main()

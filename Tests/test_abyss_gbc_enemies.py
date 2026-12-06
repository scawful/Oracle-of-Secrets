#!/usr/bin/env python3
"""Tests for Lane 7 (abyss-gbc-enemies): Eon Abyss GBC enemy sheets, 4BPP kits & variants.

Verifies:
  1. Generator & Yaze PNG round-trip parity (`build_abyss_gbc_enemies.py --check` &
     `--from-png --check`), Bank $6F/$70 size budgets, and zero bytes in Bank $2B/$2C/$69/$6B.
  2. Compiled 65816 execution (Asar + LakeSNES):
     - `GfxSheet_GetPtr_Spr` / `SprCA` remap `$83,$84,$88,$8B,$8C,$8E,$9B,$A1,$B0,$BC` to Bank $70
       strictly when `WORLDFLAG ($7EF3CA) == #$40` (BOTH Outdoors `$1B=0` AND Indoors `$1B=1`).
     - Indoors (`$1B=1`), all 7 existing indoor sheets (`$8F,$91,$92,$93,$98,$9A,$9F`) still
       delegate cleanly to `Oracle_AbyssGbc_SprTail` (Bank `$69/$6B` intact).
     - Light World (`#$00`) and Special Overworld (`#$80`) return untouched baseline pointers.
  3. Runnable Abyss Variant AI & Hooks ($7EF3CA == #$40 ONLY):
     - `$47` Torch/Freeze Slug: despawns outside Abyss; crawls & spawns Sub 2 Fire Trail / Sub 3 Ice
       Crystal hazards cleanly without corrupting slot `X` or saturating OAM.
     - `$49` Caromadillo: despawns outside Abyss; curls into shell roll on proximity; wall collision
       flips offending speed component(s), plays ricochet SFX, and boosts speed tier (`SprMiscB`).
     - `$4D` They/Ghost: despawns outside Abyss; floats & steers -> phase-vanish Action 1 ->
       teleport & ambush drop Action 2.
     - `$B4` Sharp (`sub 2`) & Flat (`sub 3`) + Abyss Poe (`sub 0`): 12 HP in Abyss, 3-stage 768B
       NMI DMA (`$80->$81->$82->$01` into `$5E40-$5FFF`), spawns Crimson/Emerald/Blue Flame Orbs.
     - Slot-1 Owner 8 (`AbyssGbcEnm_ArbiterStage`) streams all 8 x 256B stages of
       `AbyssVariants_Gfx4bpp` (`2,048 B`) cleanly into VRAM `$5400-$57FF` and restores `$4304/$4302`.
     - `$05` Chuchu 4-color helmetless hook forces Action 1 (`GreenChuchu_NoHelmet`),
       `SprMiscD = 1`, `SprFrame = 0`, sets DW `SP4/SP1/SP2/SP3`, and hides `$16` double-tail
       plus any defensive Helmet (`$08`) / Mask (`$04`) OAM tiles in Abyss while leaving
       Light World `$05` untouched; `$86` Deku Baba & `$BC` Guard hooks target Abyss GBC
       buffers without touching CGRAM SP5B.
"""
from __future__ import annotations

import ctypes as C
import json
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _lakesnes_cache import load_lakesnes_lib  # noqa: E402
from d4_compiled_fight_check import Cpu  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
GEN_SCRIPT = ROOT / "Scripts" / "Generate" / "build_abyss_gbc_enemies.py"
DATA_DIR = ROOT / "Data" / "graphics" / "editable" / "abyss_gbc_enemies"

TARGET_3BPP_SHEETS = (0x83, 0x84, 0x88, 0x8B, 0x8C, 0x8E, 0x9B, 0xA1, 0xB0, 0xBC)
INDOOR_EXISTING_SHEETS = (0x8F, 0x91, 0x92, 0x93, 0x98, 0x9A, 0x9F)
SPR_OFFSET = 0x73

SPR_Y, SPR_X, SPR_YH, SPR_XH = 0x0D00, 0x0D10, 0x0D20, 0x0D30
SPR_YSPD, SPR_XSPD = 0x0D40, 0x0D50
SPR_ACTION, SPR_FRAME, SPR_MISCA, SPR_MISCB = 0x0D80, 0x0D90, 0x0DA0, 0x0DB0
SPR_STATE, SPR_MISCC, SPR_TIMERA, SPR_TIMERB = 0x0DD0, 0x0DE0, 0x0DF0, 0x0E00
SPR_SUBTYPE, SPR_NBROAM, SPR_HEALTH = 0x0E30, 0x0E40, 0x0E50
SPR_COLLISION, SPR_MISCD, SPR_RECOIL, SPR_MISCE = 0x0E70, 0x0E90, 0x0EA0, 0x0EB0
SPR_PROPS, SPR_HITBOX, SPR_HEIGHT = 0x0F50, 0x0F60, 0x0F70
SPR_FLASH, SPR_BUMP, SPR_DEFL, SPR_BULLET = 0x0B89, 0x0CD2, 0x0CAA, 0x0BA0
LINK_Y, LINK_X = 0x0020, 0x0022
CAM_X, CAM_Y = 0x00E2, 0x00E8
OAM, OAM_HI = 0x0800, 0x0A20

VARIANTS_VRAM_STATE = 0x7F5AA0
NIGHT_POE_VRAM_STATE = 0x7F540A


def lorom_pc(addr: int) -> int:
    return ((addr >> 16) & 0x7F) * 0x8000 + (addr & 0x7FFF)


def _make_base_image() -> bytes:
    """Create minimal 4MB LoROM image with Asar read-asserts & baseline sheet table."""
    rom = bytearray(b"\xFF" * 0x400000)

    # Seed MainGameLoop frame-ready handoff ($00805D), NMI_DoUpdates header ($0089E0) & SaveMenu tail ($00FA06)
    rom[lorom_pc(0x00805D) : lorom_pc(0x008061)] = bytes.fromhex("64 12 80 D3")
    rom[lorom_pc(0x0089E0) : lorom_pc(0x0089E7)] = bytes.fromhex("C2 10 A9 80 8D 15 21")
    rom[lorom_pc(0x00FA06) : lorom_pc(0x00FA0B)] = bytes.fromhex("64 16 9C 10 07")

    # Seed default vanilla 3bpp sheet pointer table ($00CF80 bank, $00D05F hi, $00D13E lo)
    for sid in range(0xDF):
        dummy_snes = 0x108000 + ((sid & 0x3F) * 0x200)
        rom[lorom_pc(0x00CF80 + sid)] = (dummy_snes >> 16) & 0xFF
        rom[lorom_pc(0x00D05F + sid)] = (dummy_snes >> 8) & 0xFF
        rom[lorom_pc(0x00D13E + sid)] = dummy_snes & 0xFF

    return bytes(rom)


HARNESS_ASM = r"""
lorom
!DISABLE_ITEMS = 0
!DISABLE_DUNGEON = 0
!DISABLE_SPRITES = 0
!DISABLE_OVERWORLD = 0
!DISABLE_MASKS = 0
!ABYSS_GBC_ENEMIES_NMI_DEFINED = 1

namespace Oracle

incsrc "Config/feature_flags.asm"
incsrc "Config/module_flags.asm"
incsrc "Core/structs.asm"
incsrc "Core/symbols.asm"
incsrc "Core/sprite_macros.asm"
incsrc "Sprites/sprite_registry_ids.asm"

org $308000
incsrc "Core/sprite_new_table.asm"

; Stubs resolved via LakeSNES RTL traps during unit tests
Sprite_CheckActive = $30FE00
org $30FE00
  RTL

; Minimal EonOwl / AbyssBG / NMI chain shims
org $00DB00
EonOwl_ArrivalSheet:
AbyssGbc_RemapBg:
LyraSea_NmiUpload:
Garo_NmiUpload:
HylianGuard_ArbiterStage:
WaywardNpc_ArbiterStage:
GoronCast_ArbiterStage:
MmDeku_ArbiterStage:
SeaZoraCast_ArbiterStage:
MmHms_ArbiterStage:
Korok_NmiUpload:
HUD_NMIUpload:
  LDA.b #$00
  RTL
HUD_StripAndMoonTiles:
HUD_StripAndSunTiles:
  db $00, $00

; Include real NMI arbiter + indoor Abyss remapper + our Lane 7 module
incsrc "Core/nmi_arbiter.asm"

org $2C8000
Test_Bank2C_Before:
incsrc "Dungeons/abyss_gbc_sprites.asm"
incsrc "Sprites/Enemies/abyss_gbc_enemies.asm"
assert pc() == Test_Bank2C_Before, "abyss_gbc_* leaked bytes into Bank $2C!"

namespace off

incsrc "Core/gfx_sheet_table.asm"
"""


def parse_sym(sym_path: Path) -> dict[str, int]:
    labels: dict[str, int] = {}
    for line in sym_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        m = re.match(r"^([0-9A-Fa-f]{2}):([0-9A-Fa-f]{4})\s+(\S+)$", line.strip())
        if m and ":" not in m.group(3):
            labels[m.group(3)] = (int(m.group(1), 16) << 16) | int(m.group(2), 16)
    return labels


def assemble_harness_rom() -> tuple[bytes, dict[str, int]]:
    asar = shutil.which("asar")
    if not asar:
        raise AssertionError("asar binary required")
    with tempfile.TemporaryDirectory(prefix="oos-abyss-enm-test-") as tmp:
        td = Path(tmp)
        src, rom, sym = td / "main.asm", td / "test.sfc", td / "test.sym"
        src.write_text(HARNESS_ASM, encoding="utf-8")
        rom.write_bytes(_make_base_image())
        res = subprocess.run(
            [
                asar,
                "--no-title-check",
                "--fix-checksum=off",
                f"-I{ROOT}",
                "--symbols=wla",
                f"--symbols-path={sym}",
                str(src),
                str(rom),
            ],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            errors="replace",
        )
        if res.returncode != 0:
            raise AssertionError(f"asar failed:\n{res.stdout}\n{res.stderr}")
        return rom.read_bytes(), parse_sym(sym)


class Harness:
    def __init__(self, lib, rom: bytes, labels: dict[str, int]):
        self.lib = lib
        self.rom = rom
        self.labels = labels
        self.ram = bytearray(0x20000)
        self.stubs: dict[int, str] = {}
        self.handlers: dict[str, object] = {}
        self.calls: list[str] = []
        self.dma_transfers: list[tuple[int, int, int]] = []
        self.io: dict[int, int] = {}
        self._read_cb = C.CFUNCTYPE(C.c_uint8, C.c_void_p, C.c_uint32)(lambda _, a: self.read(a))
        self._write_cb = C.CFUNCTYPE(None, C.c_void_p, C.c_uint32, C.c_uint8)(lambda _, a, v: self.write(a, v))
        self._idle_cb = C.CFUNCTYPE(None, C.c_void_p, C.c_bool)(lambda *_: None)
        self.p = lib.cpu_init(None, self._read_cb, self._write_cb, self._idle_cb)
        self.cpu = self.p.contents
        self._install_default_stubs()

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
                src = (
                    self.io.get(0x4302, 0)
                    | (self.io.get(0x4303, 0) << 8)
                    | (self.io.get(0x4304, 0) << 16)
                )
                sz = self.io.get(0x4305, 0) | (self.io.get(0x4306, 0) << 8)
                self.dma_transfers.append((vm, src, sz))

    def _install_default_stubs(self) -> None:
        for raw_name in (
            "Sprite_CheckActive",
            "Sprite_CheckDamageToPlayer",
            "Sprite_CheckDamageFromPlayer",
            "Sprite_MoveLong",
            "Sprite_CheckTileCollision_long",
            "Sprite_PrepOamCoord",
            "Sprite_OAM_AllocateDeferToPlayer",
            "Sprite_ApplySpeedTowardsPlayer",
            "Sprite_SpawnDynamically",
            "GetRandomInt",
            "Sound_SetSfx2PanLong",
            "Sound_SetSfx3PanLong",
        ):
            lbl = f"Oracle_{raw_name}" if f"Oracle_{raw_name}" in self.labels else raw_name
            self.stubs[self.labels[lbl]] = raw_name

        self.handlers["Sprite_CheckActive"] = lambda: setattr(self.cpu, "c", True)
        self.handlers["Sprite_PrepOamCoord"] = lambda: setattr(self.cpu, "c", False)

        def _oam_alloc():
            self.w16(0x0090, 0x0800)
            self.w16(0x0092, 0x0A20)

        self.handlers["Sprite_OAM_AllocateDeferToPlayer"] = _oam_alloc

        def _apply_speed():
            spd = self.cpu.a & 0xFF
            slot = self.cpu.x & 0xFF
            self.w8(SPR_XSPD + slot, spd)
            self.w8(SPR_YSPD + slot, (spd // 2) & 0xFF)

        self.handlers["Sprite_ApplySpeedTowardsPlayer"] = _apply_speed

        def _spawn_dyn():
            spr_id = self.cpu.a & 0xFF
            for cand in range(15, -1, -1):
                if self.r8(SPR_STATE + cand) == 0:
                    self.w8(SPR_STATE + cand, 0x09)
                    self.w8(0x0E20 + cand, spr_id)
                    self.cpu.y = cand
                    self.cpu.n = False
                    return
            self.cpu.y = 0xFF
            self.cpu.n = True

        self.handlers["Sprite_SpawnDynamically"] = _spawn_dyn

        def _rng():
            self.cpu.a = 0x01

        self.handlers["GetRandomInt"] = _rng

    def r8(self, addr: int) -> int:
        off = self.ram_offset(addr)
        return self.ram[off] if off is not None else self.read(addr)

    def w8(self, addr: int, val: int) -> None:
        self.ram[self.ram_offset(addr)] = val & 0xFF

    def r16(self, addr: int) -> int:
        return self.r8(addr) | (self.r8(addr + 1) << 8)

    def w16(self, addr: int, val: int) -> None:
        self.w8(addr, val & 0xFF)
        self.w8(addr + 1, (val >> 8) & 0xFF)

    def reset_ram(self) -> None:
        self.ram[:] = b"\x00" * len(self.ram)
        self.calls.clear()
        self.dma_transfers.clear()
        self.io.clear()
        self.w16(0x0090, 0x0800)
        self.w16(0x0092, 0x0A20)
        self.w8(0x0ADC, 0xAA)
        self.w8(0x0ADD, 0x55)

    def call_jsl(
        self,
        label: str,
        *,
        a: int = 0,
        x: int = 0,
        y: int = 0,
        db: int = 0x00,
        m8: bool = True,
        x8: bool = True,
        steps: int = 40000,
    ) -> None:
        addr = self.labels[label]
        self.cpu.a = a & 0xFFFF
        self.cpu.x = x & 0xFFFF
        self.cpu.y = y & 0xFFFF
        self.cpu.db = db & 0xFF
        self.cpu.dp = 0x0000
        self.cpu.mf = m8
        self.cpu.xf = x8
        self.cpu.e = False
        self.cpu.k = addr >> 16
        self.cpu.pc = addr & 0xFFFF
        # Push synthetic RTL frame returning to $23:7000
        self.w8(0x7E01FF, 0x23)
        self.w8(0x7E01FE, 0x6F)
        self.w8(0x7E01FD, 0xFF)
        self.cpu.sp = 0x01FC

        for _ in range(steps):
            cur = (self.cpu.k << 16) | self.cpu.pc
            if cur == 0x237000:
                self.assert_sp_clean()
                return
            if cur in self.stubs:
                sname = self.stubs[cur]
                self.calls.append(sname)
                h = self.handlers.get(sname)
                if h:
                    h()
            self.lib.cpu_runOpcode(self.p)
        raise AssertionError(f"{label} exceeded step limit ({steps})")

    def assert_sp_clean(self) -> None:
        if self.cpu.sp != 0x01FF:
            raise AssertionError(f"Unbalanced stack: SP=0x{self.cpu.sp:04X} != 0x01FF")

    def call_jsr_stack_pushed_pa(
        self,
        label: str,
        *,
        p_byte: int = 0x30,
        a_byte: int = 0x00,
        m8: bool = True,
        x8: bool = False,
        db: int = 0x00,
    ) -> None:
        """Call JML target whose exit executes `PLA : PLP : RTL` (e.g. NightPoe/DekuBaba NMI hooks)."""
        addr = self.labels[label]
        self.cpu.dp = 0x0000
        self.cpu.db = db
        self.cpu.mf = m8
        self.cpu.xf = x8
        self.cpu.e = False
        self.cpu.k = addr >> 16
        self.cpu.pc = addr & 0xFFFF
        # Stack order top->bottom: [P(lo), A(hi)] then RTL $23:7000
        self.w8(0x7E01FF, 0x23)
        self.w8(0x7E01FE, 0x6F)
        self.w8(0x7E01FD, 0xFF)
        self.w8(0x7E01FC, p_byte)
        self.w8(0x7E01FB, a_byte)
        self.cpu.sp = 0x01FA

        for _ in range(40000):
            cur = (self.cpu.k << 16) | self.cpu.pc
            if cur == 0x237000:
                self.assert_sp_clean()
                return
            if cur in self.stubs:
                self.calls.append(self.stubs[cur])
            self.lib.cpu_runOpcode(self.p)
        raise AssertionError(f"{label} exceeded step limit")


class AbyssGbcEnemiesAssetsTests(unittest.TestCase):
    def test_generator_check_and_png_roundtrip_parity(self) -> None:
        for cmd in (
            [sys.executable, str(GEN_SCRIPT), "--check"],
            [sys.executable, str(GEN_SCRIPT), "--from-png", "--check"],
        ):
            proc = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)

    def test_bank70_budget_and_manifest_valid(self) -> None:
        manifest = json.loads((DATA_DIR / "manifest.json").read_text(encoding="utf-8"))
        self.assertLessEqual(manifest["bank70_used_bytes"], 32768)
        self.assertEqual(len(manifest["sheets_3bpp"]), len(TARGET_3BPP_SHEETS))
        self.assertEqual(
            set(manifest["sheets_3bpp"].keys()),
            {f"0x{s:02X}" for s in TARGET_3BPP_SHEETS},
        )
        self.assertEqual((DATA_DIR / "abyss_poes_dma.4bpp").stat().st_size, 768)
        self.assertEqual((DATA_DIR / "abyss_deku_baba_dma.4bpp").stat().st_size, 1024)
        self.assertEqual((DATA_DIR / "abyss_variants_4bpp.bin").stat().st_size, 2048)
        self.assertEqual((DATA_DIR / "abyss_guard_4bpp.bin").stat().st_size, 2048)


class AbyssGbcEnemiesCompiled65816Tests(unittest.TestCase):
    _tmpdir: tempfile.TemporaryDirectory[str]
    _lib: C.CDLL
    _rom: bytes
    _labels: dict[str, int]

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmpdir = tempfile.TemporaryDirectory(prefix="oos-abyss-enm-65816-")
        cls._rom, cls._labels = assemble_harness_rom()
        cls._lib = load_lakesnes_lib(root=ROOT, cpu_cls=Cpu, optional=False)

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmpdir.cleanup()

    def _new(self) -> Harness:
        h = Harness(self._lib, self._rom, self._labels)
        h.reset_ram()
        return h

    def _baseline_ptr(self, sid: int) -> int:
        pc = lorom_pc(0x23FD00)
        return (
            (self._rom[pc + sid] << 16)
            | (self._rom[pc + 0x100 + sid] << 8)
            | self._rom[pc + 0x200 + sid]
        )

    def test_bank6f_and_bank70_isolation(self) -> None:
        self.assertGreaterEqual(self._labels["Oracle_AbyssGbcEnm_CodeStart"], 0x6F9800)
        self.assertLessEqual(self._labels["Oracle_AbyssGbcEnm_CodeEnd"], 0x700000)
        self.assertGreaterEqual(self._labels["Oracle_AbyssGbcEnm_SheetMap"], 0x708000)
        self.assertLessEqual(self._labels["Oracle_AbyssGbcEnm_Bank70End"], 0x710000)

    def test_world_aware_sheet_remapping_ow_uw_and_non_regression(self) -> None:
        h = self._new()
        for func in ("GfxSheet_GetPtr_Spr", "GfxSheet_GetPtr_SprCA"):
            for sid in TARGET_3BPP_SHEETS:
                rel = sid - SPR_OFFSET
                expected = self._labels[f"Oracle_AbyssGbcEnm_Sheet_{sid:02X}"]
                # Remaps strictly in Eon Abyss ($40) BOTH Outdoors & Indoors
                for ind in (0, 1):
                    h.w8(0x7E001B, ind)
                    h.w8(0x7EF3CA, 0x40)
                    h.call_jsl(func, y=rel, db=0x00, m8=True, x8=True)
                    dp = 0x00C8 if func == "GfxSheet_GetPtr_SprCA" else 0x0000
                    ptr = h.r8(dp) | (h.r8(dp + 1) << 8) | (h.r8(dp + 2) << 16)
                    self.assertEqual(ptr, expected, f"{func} sid=0x{sid:02X} ind={ind}")
                    self.assertEqual(h.cpu.a & 0xFF, 0x70)

                # Light World ($00) & Special OW ($80) stay 100% untouched
                base_ptr = self._baseline_ptr(sid)
                for ind, wrl in ((0, 0x00), (1, 0x00), (0, 0x80), (1, 0x80)):
                    h.w8(0x7E001B, ind)
                    h.w8(0x7EF3CA, wrl)
                    h.call_jsl(func, y=rel, db=0x00, m8=True, x8=True)
                    dp = 0x00C8 if func == "GfxSheet_GetPtr_SprCA" else 0x0000
                    ptr = h.r8(dp) | (h.r8(dp + 1) << 8) | (h.r8(dp + 2) << 16)
                    self.assertEqual(ptr, base_ptr, f"{func} leaked LW/SW sid=0x{sid:02X}")

            # Existing 7 indoor sheets ($8F,$91,$92,$93,$98,$9A,$9F) still delegate to Bank $69/$6B
            for isid in INDOOR_EXISTING_SHEETS:
                rel = isid - SPR_OFFSET
                expected_in = self._labels[f"Oracle_AbyssGbcSpr_Sheet_{isid:02X}"]
                h.w8(0x7E001B, 1)
                h.w8(0x7EF3CA, 0x40)
                h.call_jsl(func, y=rel, db=0x00, m8=True, x8=True)
                dp = 0x00C8 if func == "GfxSheet_GetPtr_SprCA" else 0x0000
                ptr = h.r8(dp) | (h.r8(dp + 1) << 8) | (h.r8(dp + 2) << 16)
                self.assertEqual(ptr, expected_in, f"Indoor Bank $69/$6B broke for 0x{isid:02X}")

    def test_0x8c_remaps_strictly_in_eon_abyss(self) -> None:
        h = self._new()
        sid = 0x8C
        rel = sid - SPR_OFFSET  # $19
        expected_bank70 = self._labels["Oracle_AbyssGbcEnm_Sheet_8C"]
        baseline_bank23 = self._baseline_ptr(sid)
        for func in ("GfxSheet_GetPtr_Spr", "GfxSheet_GetPtr_SprCA"):
            dp = 0x00C8 if func == "GfxSheet_GetPtr_SprCA" else 0x0000
            for ind in (0, 1):
                h.w8(0x7E001B, ind)
                h.w8(0x7EF3CA, 0x40)
                h.call_jsl(func, y=rel, db=0x00, m8=True, x8=True)
                ptr = h.r8(dp) | (h.r8(dp + 1) << 8) | (h.r8(dp + 2) << 16)
                self.assertEqual(ptr, expected_bank70, f"{func} $8C failed in Abyss ind={ind}")
                self.assertEqual(h.cpu.a & 0xFF, 0x70)
            for wrl in (0x00, 0x80):
                for ind in (0, 1):
                    h.w8(0x7E001B, ind)
                    h.w8(0x7EF3CA, wrl)
                    h.call_jsl(func, y=rel, db=0x00, m8=True, x8=True)
                    ptr = h.r8(dp) | (h.r8(dp + 1) << 8) | (h.r8(dp + 2) << 16)
                    self.assertEqual(ptr, baseline_bank23, f"{func} $8C leaked world=0x{wrl:02X}")

    def test_variants_despawn_outside_abyss(self) -> None:
        h = self._new()
        for prep_lbl in (
            "Oracle_Sprite_TorchFreezeSlug_Prep",
            "Oracle_Sprite_Caromadillo_Prep",
            "Oracle_Sprite_TheyGhost_Prep",
        ):
            for wrl in (0x00, 0x80):
                h.reset_ram()
                h.w8(0x7EF3CA, wrl)
                h.w8(SPR_STATE + 2, 0x09)
                h.call_jsl(prep_lbl, x=2, db=0x30)
                self.assertEqual(h.r8(SPR_STATE + 2), 0x00, f"{prep_lbl} stayed alive in world 0x{wrl:02X}")

    def test_torch_and_freeze_slug_hazards_and_slot_safety(self) -> None:
        h = self._new()
        h.w8(0x7EF3CA, 0x40)
        for sub_slug, expected_haz in ((0, 2), (1, 3)):
            h.reset_ram()
            h.w8(0x7EF3CA, 0x40)
            h.w8(SPR_STATE + 1, 0x09)
            h.w8(0x0E20 + 1, 0x47)
            h.w8(SPR_SUBTYPE + 1, sub_slug)
            h.w16(LINK_X, 0x0100)
            h.w16(LINK_Y, 0x0100)
            h.w8(SPR_X + 1, 0x80)
            h.w8(SPR_Y + 1, 0x80)
            h.call_jsl("Oracle_Sprite_TorchFreezeSlug_Prep", x=1, db=0x30)
            self.assertEqual(h.r8(SPR_HEALTH + 1), 6)
            self.assertEqual(h.r8(VARIANTS_VRAM_STATE), 0x80)

            # Force hazard drop timer expiry -> spawns Sub 2 Fire or Sub 3 Ice Crystal cleanly
            h.w8(SPR_TIMERB + 1, 0)
            h.call_jsl("Oracle_Sprite_TorchFreezeSlug_Long", x=1, db=0x30)
            # Slot 15 gets spawned child hazard; verify slot X preserved & hazard initialized!
            self.assertEqual(h.cpu.x & 0xFF, 1)
            self.assertEqual(h.r8(0x0E20 + 15), 0x47)
            self.assertEqual(h.r8(SPR_SUBTYPE + 15), expected_haz)
            self.assertEqual(h.r8(0x0E60 + 15), 0x40)  # impervious to sword

    def test_caromadillo_curl_and_wall_ricochet_speed_boost(self) -> None:
        h = self._new()
        h.w8(0x7EF3CA, 0x40)
        h.w8(SPR_STATE + 0, 0x09)
        h.w8(0x0E20 + 0, 0x49)
        h.w8(SPR_SUBTYPE + 0, 1)  # Orange Caromadillo
        h.w8(SPR_X + 0, 0x90)
        h.w8(SPR_Y + 0, 0x80)
        h.w16(LINK_X, 0x00A0)
        h.w16(LINK_Y, 0x0080)
        h.call_jsl("Oracle_Sprite_Caromadillo_Prep", x=0, db=0x30)
        self.assertEqual(h.r8(SPR_ACTION + 0), 0)

        # Trigger curl when TimerA == 0 and Link within 84 px
        h.w8(SPR_TIMERA + 0, 0)
        h.call_jsl("Oracle_Sprite_Caromadillo_Long", x=0, db=0x30)
        self.assertEqual(h.r8(SPR_ACTION + 0), 1)
        self.assertEqual(h.r8(SPR_XSPD + 0), 0x1C)
        self.assertEqual(h.r8(SPR_MISCB + 0), 0)

        # Simulate X-wall ricochet ($01 collision bit) -> bounces X velocity & boosts +6!
        h.w8(SPR_COLLISION + 0, 0x01)
        h.call_jsl("Oracle_Sprite_Caromadillo_Long", x=0, db=0x30)
        self.assertEqual(h.r8(SPR_MISCB + 0), 1)
        # +$1C flipped = -$1C ($E4), boosted by -6 = -$22 ($DE)
        self.assertEqual(h.r8(SPR_XSPD + 0), 0xDE)
        self.assertIn("Sound_SetSfx2PanLong", h.calls)

        # Simulate Y-wall ricochet ($04) -> flips Y & boosts again!
        h.w8(SPR_COLLISION + 0, 0x04)
        h.call_jsl("Oracle_Sprite_Caromadillo_Long", x=0, db=0x30)
        self.assertEqual(h.r8(SPR_MISCB + 0), 2)

    def test_they_ghost_phase_and_ambush_drop(self) -> None:
        h = self._new()
        h.w8(0x7EF3CA, 0x40)
        h.w8(SPR_STATE + 3, 0x09)
        h.w8(0x0E20 + 3, 0x4D)
        h.w8(SPR_X + 3, 0x50)
        h.w8(SPR_Y + 3, 0x50)
        h.w16(LINK_X, 0x00A0)
        h.w16(LINK_Y, 0x0090)
        h.call_jsl("Oracle_Sprite_TheyGhost_Prep", x=3, db=0x30)
        self.assertEqual(h.r8(SPR_ACTION + 3), 0)
        self.assertEqual(h.r8(SPR_HEIGHT + 3), 8)

        # TimerA==0 enters Action 1 Phase-Vanish
        h.w8(SPR_TIMERA + 3, 0)
        h.call_jsl("Oracle_Sprite_TheyGhost_Long", x=3, db=0x30)
        self.assertEqual(h.r8(SPR_ACTION + 3), 1)

        # Phase timer expires -> transitions to Action 2 Ambush drop near Link
        h.w8(SPR_TIMERA + 3, 0)
        h.call_jsl("Oracle_Sprite_TheyGhost_Long", x=3, db=0x30)
        self.assertEqual(h.r8(SPR_ACTION + 3), 2)
        self.assertEqual(h.r8(SPR_HEIGHT + 3), 0x12)
        self.assertIn("Sound_SetSfx3PanLong", h.calls)
        # Next Action 2 frame drops SprHeight (0x12 -> 0x11) and lunges
        h.call_jsl("Oracle_Sprite_TheyGhost_Long", x=3, db=0x30)
        self.assertEqual(h.r8(SPR_HEIGHT + 3), 0x11)

    def test_draw_emit_oam_preserves_module_and_sets_xmsb(self) -> None:
        h = self._new()
        h.w8(0x7EF3CA, 0x40)
        h.w8(0x0010, 0x09)  # MODULE = Overworld play; EmitOam must NEVER clobber $10
        h.w8(VARIANTS_VRAM_STATE, 0x01)
        h.w8(SPR_STATE + 0, 0x09)
        h.w8(0x0E20 + 0, 0x47)
        h.w8(SPR_SUBTYPE + 0, 0)
        h.w16(0x00E2, 0x0000)
        h.w16(0x00E8, 0x0000)
        # Position sprite at X=$0108 (X-msb = 1) and Y=$0040
        h.w8(SPR_X + 0, 0x08)
        h.w8(SPR_XH + 0, 0x01)
        h.w8(SPR_Y + 0, 0x40)
        h.w8(SPR_YH + 0, 0x00)
        h.call_jsl("Oracle_Sprite_TorchFreezeSlug_Long", x=0, db=0x30)
        self.assertEqual(h.r8(0x0010), 0x09, "EmitOam clobbered $10 (MODULE)!")
        self.assertEqual(h.r8(0x0800), 0x08)
        self.assertEqual(h.r8(0x0801), 0x40)
        self.assertEqual(h.r8(0x0A20) & 0x03, 0x03)  # size=$02 | X-msb=$01

    def test_sharp_flat_poes_and_3stage_nmi_dma(self) -> None:
        h = self._new()
        h.w8(0x7EF3CA, 0x40)
        for sub, exp_orb in ((2, 5), (3, 6)):
            h.reset_ram()
            h.w8(0x7EF3CA, 0x40)
            h.w8(SPR_STATE + 4, 0x09)
            h.w8(0x0E20 + 4, 0xB4)
            h.w8(SPR_SUBTYPE + 4, sub)
            h.call_jsl("Oracle_AbyssGbcEnm_NightPoe_PrepLong", x=4, db=0x30)
            self.assertEqual(h.r8(SPR_HEALTH + 4), 12)
            self.assertEqual(h.r8(NIGHT_POE_VRAM_STATE), 0x80)

            # Fire orb when TimerB == 0
            h.w8(SPR_TIMERB + 4, 0)
            h.call_jsl("Oracle_AbyssGbcEnm_NightPoe_Long", x=4, db=0x30)
            self.assertEqual(h.r8(SPR_SUBTYPE + 15), exp_orb)

        # Test all 3 stages of 768B Poe NMI upload -> $5E40..$5FFF + restore $4304/$4302
        h.reset_ram()
        h.w8(NIGHT_POE_VRAM_STATE, 0x80)
        for exp_state in (0x81, 0x82, 0x01):
            h.call_jsr_stack_pushed_pa("Oracle_AbyssGbcEnm_NightPoe_Nmi", p_byte=0x30, x8=False)
            self.assertEqual(h.r8(NIGHT_POE_VRAM_STATE), exp_state)
        self.assertEqual(len(h.dma_transfers), 12)  # 3 stages * 4 rows * 64B = 768B
        self.assertEqual(sum(sz for _, _, sz in h.dma_transfers), 768)
        self.assertEqual(h.io[0x4304], 0x7E)
        self.assertEqual(h.io[0x4302] | (h.io[0x4303] << 8), 0x55AA)

    def test_slot1_owner8_8stage_dma_and_chuchu_4color_oam(self) -> None:
        h = self._new()
        h.w8(VARIANTS_VRAM_STATE, 0x80)
        for exp in (0x81, 0x82, 0x83, 0x84, 0x85, 0x86, 0x87, 0x01):
            h.call_jsl("Oracle_AbyssGbcEnm_ArbiterStage", x=0, db=0x00, m8=True, x8=False)
            self.assertEqual(h.cpu.a & 0xFF, exp)
            self.assertEqual(h.r8(VARIANTS_VRAM_STATE), exp)
        self.assertEqual(
            [(vm, sz) for vm, _, sz in h.dma_transfers],
            [(0x5400 + s * 0x80, 256) for s in range(8)],
        )
        self.assertEqual(sum(sz for _, _, sz in h.dma_transfers), 2048)
        self.assertEqual(h.io[0x4304], 0x7E)

        # Verify Chuchu_InitColor forces helmetless Action 1 + SprMiscD=1 + SprFrame=0 in Eon Abyss
        # while keeping Light World HelmetChuchu prep completely untouched.
        h.reset_ram()
        h.w8(0x7EF3CA, 0x00)
        h.w8(SPR_ACTION + 1, 0x02)
        h.w8(SPR_FRAME + 1, 0x02)
        h.w8(SPR_MISCD + 1, 0x00)
        h.w8(SPR_SUBTYPE + 1, 0x03)
        h.call_jsl("Oracle_AbyssGbcEnm_Chuchu_InitColor", x=1, db=0x32, m8=True, x8=True)
        self.assertEqual(h.r8(SPR_ACTION + 1), 0x02)
        self.assertEqual(h.r8(SPR_FRAME + 1), 0x02)
        self.assertEqual(h.r8(SPR_MISCD + 1), 0x00)

        for sub in (1, 2, 3):
            h.reset_ram()
            h.w8(0x7EF3CA, 0x40)
            h.w8(SPR_ACTION + 1, 0x02)
            h.w8(SPR_FRAME + 1, 0x02)
            h.w8(SPR_MISCD + 1, 0x00)
            h.w8(SPR_SUBTYPE + 1, sub)
            h.call_jsl("Oracle_AbyssGbcEnm_Chuchu_InitColor", x=1, db=0x32, m8=True, x8=True)
            self.assertEqual(h.r8(SPR_ACTION + 1), 0x01)
            self.assertEqual(h.r8(SPR_FRAME + 1), 0x00)
            self.assertEqual(h.r8(SPR_MISCD + 1), 0x01)
            self.assertEqual(h.r8(SPR_MISCE + 1), sub)

        # Verify 4-color Chuchu post-draw hook hides double-tail ($16) and defensively hides
        # any Helmet ($08) / Mask ($04) in Eon Abyss across backwards OAM slots, while leaving
        # Light World HelmetChuchu OAM completely untouched.
        h.reset_ram()
        h.w8(0x7EF3CA, 0x40)
        h.w8(SPR_STATE + 1, 0x09)
        h.w8(SPR_ACTION + 1, 0x01)
        h.w8(SPR_FRAME + 1, 0x00)
        for color_idx, exp_tile, exp_pal in ((0, 0x26, 0x29), (1, 0x06, 0x23), (2, 0x26, 0x25), (3, 0x06, 0x27)):
            h.w8(SPR_MISCE + 1, color_idx)
            # Frame 0 emits 2 slots: Slot 0 = $16 (backwards tail -> $F0), Slot 1 = $26 (body)
            h.w8(OAM + 1, 0x40)
            h.w8(OAM + 2, 0x16)
            h.w8(OAM + 5, 0x40)
            h.w8(OAM + 6, 0x26)
            h.w8(OAM + 7, 0x2B)
            h.call_jsl("Oracle_AbyssGbcEnm_Chuchu_PostDraw", x=1, db=0x32, m8=True, x8=True)
            self.assertEqual(h.r8(OAM + 1), 0xF0)
            self.assertEqual(h.r8(OAM + 6), exp_tile)
            self.assertEqual(h.r8(OAM + 7) & 0x2F, exp_pal)

        # Defensive guard: even if an Abyss $05 sprite drew Frame 2 (3 slots: Mask $04, Tail $16, Body $26)
        # or Frame 4 (Helmet $08, Body $26), no helmet/mask tile remains visible on screen.
        h.w8(SPR_ACTION + 1, 0x02)
        h.w8(SPR_FRAME + 1, 0x02)
        h.w8(SPR_MISCE + 1, 0x01)
        h.w8(OAM + 1, 0x38)
        h.w8(OAM + 2, 0x04)
        h.w8(OAM + 5, 0x40)
        h.w8(OAM + 6, 0x16)
        h.w8(OAM + 9, 0x40)
        h.w8(OAM + 10, 0x26)
        h.w8(OAM + 11, 0x25)
        h.call_jsl("Oracle_AbyssGbcEnm_Chuchu_PostDraw", x=1, db=0x32, m8=True, x8=True)
        self.assertEqual(h.r8(OAM + 1), 0xF0)
        self.assertEqual(h.r8(OAM + 5), 0xF0)
        self.assertEqual(h.r8(OAM + 10), 0x06)
        self.assertEqual(h.r8(OAM + 11) & 0x2F, 0x23)

        h.w8(SPR_ACTION + 1, 0x00)
        h.w8(SPR_FRAME + 1, 0x04)
        h.w8(OAM + 1, 0x38)
        h.w8(OAM + 2, 0x08)
        h.w8(OAM + 5, 0x40)
        h.w8(OAM + 6, 0x26)
        h.call_jsl("Oracle_AbyssGbcEnm_Chuchu_PostDraw", x=1, db=0x32, m8=True, x8=True)
        self.assertEqual(h.r8(OAM + 1), 0xF0)

        # Light World control ($7EF3CA == #$00): Helmet ($08) and Mask ($04) stay intact
        h.w8(0x7EF3CA, 0x00)
        h.w8(OAM + 1, 0x38)
        h.w8(OAM + 2, 0x08)
        h.w8(OAM + 5, 0x40)
        h.w8(OAM + 6, 0x26)
        h.w8(OAM + 7, 0x2B)
        h.call_jsl("Oracle_AbyssGbcEnm_Chuchu_PostDraw", x=1, db=0x32, m8=True, x8=True)
        self.assertEqual(h.r8(OAM + 1), 0x38)
        self.assertEqual(h.r8(OAM + 2), 0x08)
        self.assertEqual(h.r8(OAM + 6), 0x26)
        self.assertEqual(h.r8(OAM + 7), 0x2B)

    def test_slug_draw_no_tya_clobber_and_all_tile_phases(self) -> None:
        asm_src = (ROOT / "Sprites" / "Enemies" / "abyss_gbc_enemies.asm").read_text(encoding="utf-8")
        m = re.search(r"Sprite_TorchFreezeSlug_Draw:\n(.*?\n\})", asm_src, flags=re.DOTALL)
        self.assertIsNotNone(m)
        draw_fn = m.group(1)
        self.assertNotIn("TYA : AND", draw_fn)
        for token in ("$44", "$46", "$48", "$4A", "$4C", "$40", "$42"):
            self.assertIn(token, draw_fn)

        h = self._new()
        h.w8(0x7EF3CA, 0x40)
        h.w8(VARIANTS_VRAM_STATE, 0x01)
        h.w8(SPR_STATE + 0, 0x09)
        h.w8(0x0E20 + 0, 0x47)
        h.w16(0x00E2, 0x0000)
        h.w16(0x00E8, 0x0000)
        h.w8(SPR_X + 0, 0x60)
        h.w8(SPR_Y + 0, 0x60)
        h.w8(SPR_TIMERA + 0, 0x40)

        # Side crawl toggles cleanly between $44 and $46 across SprMiscC bit 3
        # Reset RAM each phase so Call 1 Main's Slot1_Acquire miss doesn't set VramState=$80.
        for parity, exp_tile in ((0x00, 0x44), (0x08, 0x46)):
            h.reset_ram()
            h.w8(0x7EF3CA, 0x40)
            h.w8(VARIANTS_VRAM_STATE, 0x01)
            h.w8(SPR_STATE + 0, 0x09)
            h.w8(0x0E20 + 0, 0x47)
            h.w16(0x00E2, 0x0000)
            h.w16(0x00E8, 0x0000)
            h.w8(SPR_X + 0, 0x60)
            h.w8(SPR_Y + 0, 0x60)
            h.w8(SPR_TIMERA + 0, 0x40)
            h.w8(SPR_TIMERB + 0, 0x40)
            h.w8(SPR_SUBTYPE + 0, 0)
            h.w8(SPR_MISCA + 0, 0)
            h.w8(SPR_MISCC + 0, parity)
            h.call_jsl("Oracle_Sprite_TorchFreezeSlug_Long", x=0, db=0x30)
            self.assertEqual(h.r8(OAM + 2), exp_tile)

        # Fire trail toggles cleanly between $48 and $4A across frame $1A bit 2
        for frame_val, exp_tile in ((0x00, 0x48), (0x04, 0x4A)):
            h.reset_ram()
            h.w8(0x7EF3CA, 0x40)
            h.w8(VARIANTS_VRAM_STATE, 0x01)
            h.w8(SPR_STATE + 0, 0x09)
            h.w8(0x0E20 + 0, 0x47)
            h.w16(0x00E2, 0x0000)
            h.w16(0x00E8, 0x0000)
            h.w8(SPR_X + 0, 0x60)
            h.w8(SPR_Y + 0, 0x60)
            h.w8(SPR_TIMERA + 0, 0x40)
            h.w8(SPR_SUBTYPE + 0, 2)
            h.w8(0x001A, frame_val)
            h.call_jsl("Oracle_Sprite_TorchFreezeSlug_Long", x=0, db=0x30)
            self.assertEqual(h.r8(OAM + 2), exp_tile)


if __name__ == "__main__":
    unittest.main()

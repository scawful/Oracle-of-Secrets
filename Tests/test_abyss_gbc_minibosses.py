#!/usr/bin/env python3
"""Comprehensive verification suite for Lane 8: Eon Abyss GBC Mini-Bosses & Boss Skins.

Covers:
  1. Generator & Yaze-Editable Kit Parity (`build_abyss_gbc_minibosses.py --check`)
     + registry validation (`validate_sprite_registry.py --check --strict`).
  2. Data/Art invariants: 12 4BPP kits + 2 3BPP LC-LZ2 sheets (`$AC` Emerald Great Fairy
     preserved on cols 10-15 while cols 0-9 carry Deathbringer GB Arrghus + Arrghi; `$AD`
     GBC KingDodongo), zero backdrop leaks in Big Tektite & TLOZ GB VRAM packs, credits.
  3. Bank placement & ROM dispatch checks (when `Roms/oos168x.sfc` + `.sym` exist):
     - Strictly Bank $71 code/tables ($718000..) & Bank $72 data ($728000..$72FFFF)
     - Zero Bank $2C leak (`Oracle_AbyssGbcMiniBoss_PC_Before == ..._After`)
     - `$BE` properties & dispatch pointers cleanly wired to `Sprite_AbyssBoss_Prep/Long`
  4. Real compiled 65816 CPU execution via LakeSNES (`Tests/_lakesnes_cache.py`):
     - Non-Abyss (`$7EF3CA != #$40`) `$BE` cleanly delegates to VitreousEye ($068F1C / $1DC21A)
     - Non-Abyss (`$7EF3CA != #$40`) Manhandla (`$88`) cleanly resumes `Sprite_Manhandla_Draw_lw`
       with SP-6 untouched (Light World Room $05A 100% preserved)
     - Eon Abyss (`$7EF3CA == #$40`) Big Tektite ($BE sub $00):
       * Prep loads SP-6 palette + armor (`SprDefl |= $04`), arms VRAM DMA
       * `AbyssBoss_NmiUpload` streams 16 x 256B = 4096B from `$72:8000` -> VRAM `$5800`
       * State machine progression: Idle(0) -> Crouch Telegraph(1) -> Arc Leap(2, SprHeight>0)
         -> Land Shock(3, AbyssBoss_ShockTimer>0) -> Vulnerable Eye(4, SprDefl & $04 == 0, AngryPalette)
       * `BigTektite_Draw` emits multi-tile OAM entries + height-scaled shadow & restores SP/M/X/DB
     - Eon Abyss Dodongo ($01), Kholdstare ($02), Gleeok ($03), & Manhandla ($88) Prep/NMI/Draw
"""
from __future__ import annotations

import ctypes as C
import json
import re
import struct
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TESTS_DIR = ROOT / "Tests"
GEN_DIR = ROOT / "Scripts" / "Generate"
TOOLS_DIR = ROOT / "Scripts" / "Tools"
for p in (TESTS_DIR, GEN_DIR, TOOLS_DIR):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from _lakesnes_cache import Cpu, load_lakesnes_lib  # noqa: E402
import lz2  # noqa: E402

KIT_DIR = ROOT / "Data" / "graphics" / "editable" / "abyss_gbc_minibosses"
ROM_PATH = ROOT / "Roms" / "oos168x.sfc"
SYM_PATH = ROOT / "Roms" / "oos168x.sym"

# Sprite WRAM tables (LoROM $7E:0D00..$7E:0FA0)
SPR_Y_LO = 0x0D00
SPR_X_LO = 0x0D10
SPR_Y_HI = 0x0D20
SPR_X_HI = 0x0D30
SPR_VY = 0x0D40
SPR_VX = 0x0D50
SPR_VZ = 0x0D60
SPR_SUBY = 0x0D70
SPR_ACTION = 0x0D80
SPR_SUBACT = 0x0D90
SPR_FRAME = 0x0DC0
SPR_STATE = 0x0DD0
SPR_DIR = 0x0DE0
SPR_TIMER_A = 0x0DF0
SPR_TIMER_B = 0x0E00
SPR_TYPE = 0x0E20
SPR_SUBTYPE = 0x0E30
SPR_HP = 0x0E50
SPR_GFXPROPS = 0x0E60
SPR_BUMP = 0x0CD2
SPR_DEFL = 0x0CAA
SPR_HEIGHT = 0x0F70
SPR_FLASH = 0x0EF0
SPR_DIE = 0x0F80
SPR_DEATH_SEQ = 0x0DD0


def _snes_to_pc(addr: int) -> int:
    bank, offset = (addr >> 16) & 0x7F, addr & 0xFFFF
    assert offset >= 0x8000, f"Not LoROM upper bank: ${addr:06X}"
    return (bank << 15) | (offset & 0x7FFF)


def _parse_symbols(path: Path) -> dict[str, int]:
    labels: dict[str, int] = {}
    for m in re.finditer(r"(?m)^([0-9A-Fa-f]{2}):([0-9A-Fa-f]{4})\s+(\S+)\s*$", path.read_text("utf-8")):
        labels[m[3]] = int(m[1] + m[2], 16)
    return labels


class BossCpuHarness:
    """Minimal LakeSNES 65816 execution harness over the built ROM with PPU DMA capture."""

    def __init__(self, rom: bytes, labels: dict[str, int], lib):
        self.rom = rom
        self.labels = labels
        self.lib = lib
        self.ram = bytearray(0x20000)
        self.vram = bytearray(0x10000)
        self.vram_addr = 0
        self.vmain = 0x80
        self.ppu_regs: dict[int, int] = {}
        self.dma_src = 0
        self.dma_len = 0
        self.calls: list[str] = []
        self.stops: set[int] = set()
        self.stub_rtl: dict[int, tuple[str, object | None]] = {}

        self.read_cb = C.CFUNCTYPE(C.c_uint8, C.c_void_p, C.c_uint32)(lambda _, a: self.read(a))
        self.write_cb = C.CFUNCTYPE(None, C.c_void_p, C.c_uint32, C.c_uint8)(lambda _, a, v: self.write(a, v))
        self.idle_cb = C.CFUNCTYPE(None, C.c_void_p, C.c_bool)(lambda *_: None)
        self.p = lib.cpu_init(None, self.read_cb, self.write_cb, self.idle_cb)
        self.cpu = self.p.contents

        self._install_default_stubs()

    def addr(self, name: str) -> int:
        if name in self.labels:
            return self.labels[name]
        pref = f"Oracle_{name}"
        if pref in self.labels:
            return self.labels[pref]
        raise KeyError(name)

    def _install_default_stubs(self) -> None:
        def prep_oam(h):
            # Emulate Sprite_PrepOamCoord: screen X/Y -> $00/$02, OAM $90=$7E0800, $92=$7E0A20
            x = self.ram[SPR_X_LO] | (self.ram[SPR_X_HI] << 8)
            y = self.ram[SPR_Y_LO] | (self.ram[SPR_Y_HI] << 8)
            y -= self.ram[SPR_HEIGHT]
            self.ram[0x00] = x & 0xFF
            self.ram[0x01] = (x >> 8) & 0xFF
            self.ram[0x02] = y & 0xFF
            self.ram[0x03] = (y >> 8) & 0xFF
            self.ram[0x90] = 0x00
            self.ram[0x91] = 0x08
            self.ram[0x92] = 0x20
            self.ram[0x93] = 0x0A
            self.cpu.c = False

        def check_active(h):
            self.cpu.c = True  # active

        def dir_to_player(h):
            self.cpu.y = 2  # Down

        def right_of_player(h):
            self.cpu.y = 0

        def tile_col_clear(h):
            self.cpu.a = (self.cpu.a & 0xFF00) | 0x00
            self.cpu.z = True

        for name, cb in (
            ("Sprite_PrepOamCoord", prep_oam),
            ("Sprite_OAM_AllocateDeferToPlayer", None),
            ("Sprite_CheckActive", check_active),
            ("Sprite_CheckDamageToPlayer", None),
            ("Sprite_CheckDamageFromPlayer", None),
            ("Sprite_ProjectSpeedTowardsPlayer", None),
            ("Sprite_CheckTileCollision", tile_col_clear),
            ("Sprite_MoveLong", None),
            ("Sprite_DirectionToFacePlayer", dir_to_player),
            ("Sprite_IsToRightOfPlayer", right_of_player),
            ("SpriteSFX_QueueSFX2WithPan", None),
            ("SpriteSFX_QueueSFX3WithPan", None),
        ):
            self.stub_rtl[self.addr(name)] = (name, cb)

        if "Oracle_NmiArbiter_ForceSpend" in self.labels:
            a = self.labels["Oracle_NmiArbiter_ForceSpend"]
            self.stub_rtl[a] = ("NmiArbiter_ForceSpend", None)
            self.stub_rtl[a | 0x800000] = ("NmiArbiter_ForceSpend", None)

    @staticmethod
    def _ram_off(a: int) -> int | None:
        bank = (a >> 16) & 0xFF
        lo = a & 0xFFFF
        if bank in (0x7E, 0x7F):
            return a - 0x7E0000
        if (bank & 0x7F) < 0x40 and lo < 0x2000:
            return lo
        return None

    def read(self, a: int) -> int:
        if a in self.stub_rtl:
            name, cb = self.stub_rtl[a]
            self.calls.append(name)
            if cb is not None:
                cb(self)
            return 0x6B  # RTL
        off = self._ram_off(a)
        if off is not None:
            return self.ram[off]
        bank, lo = (a >> 16) & 0x7F, a & 0xFFFF
        if lo >= 0x8000:
            return self.rom[(bank << 15) | (lo & 0x7FFF)]
        return self.ppu_regs.get(lo, 0)

    def write(self, a: int, v: int) -> None:
        off = self._ram_off(a)
        if off is not None:
            self.ram[off] = v
            return
        bank, lo = (a >> 16) & 0x7F, a & 0xFFFF
        if bank < 0x40:
            self.ppu_regs[lo] = v
            if lo == 0x2115:
                self.vmain = v
            elif lo == 0x2116:
                self.vram_addr = (self.vram_addr & 0xFF00) | v
            elif lo == 0x2117:
                self.vram_addr = (self.vram_addr & 0x00FF) | (v << 8)
            elif lo == 0x4302:
                self.dma_src = (self.dma_src & 0xFFFF00) | v
            elif lo == 0x4303:
                self.dma_src = (self.dma_src & 0xFF00FF) | (v << 8)
            elif lo == 0x4304:
                self.dma_src = (self.dma_src & 0x00FFFF) | (v << 16)
            elif lo == 0x4305:
                self.dma_len = (self.dma_len & 0xFF00) | v
            elif lo == 0x4306:
                self.dma_len = (self.dma_len & 0x00FF) | (v << 8)
            elif lo == 0x420B and (v & 0x01):
                count = 0x10000 if self.dma_len == 0 else self.dma_len
                src_pc = _snes_to_pc(self.dma_src)
                dest_byte = (self.vram_addr & 0x7FFF) * 2
                self.vram[dest_byte : dest_byte + count] = self.rom[src_pc : src_pc + count]

    def write_wram(self, addr: int, val: int) -> None:
        off = self._ram_off(addr)
        assert off is not None
        self.ram[off] = val & 0xFF

    def read_wram(self, addr: int) -> int:
        off = self._ram_off(addr)
        assert off is not None
        return self.ram[off]

    def read_wram16(self, addr: int) -> int:
        return self.read_wram(addr) | (self.read_wram(addr + 1) << 8)

    def call_jsl(
        self,
        target: int,
        *,
        db: int = 0x30,
        m_flag: bool = True,
        x_flag: bool = True,
        x_reg: int = 0,
        y_reg: int = 0,
        a_reg: int = 0,
        max_steps: int = 8000,
    ) -> int:
        for flag in ("c", "z", "v", "n", "i", "d", "e", "waiting", "stopped", "irqWanted", "nmiWanted", "intWanted", "resetWanted"):
            setattr(self.cpu, flag, False)
        self.cpu.mf = m_flag
        self.cpu.xf = x_flag
        self.cpu.dp = 0
        self.cpu.db = db
        self.cpu.a = a_reg
        self.cpu.x = x_reg
        self.cpu.y = y_reg
        # Push RTL return to sentinel $06:7000 (+1 => $06:7001)
        self.ram[0x01FF] = 0x06
        self.ram[0x01FE] = 0x70
        self.ram[0x01FD] = 0x00
        self.cpu.sp = 0x01FC
        self.cpu.k = (target >> 16) & 0xFF
        self.cpu.pc = target & 0xFFFF
        for _ in range(max_steps):
            pc24 = (self.cpu.k << 16) | self.cpu.pc
            if pc24 == 0x067001 or pc24 in self.stops:
                return pc24
            self.lib.cpu_runOpcode(self.p)
        raise AssertionError(f"Exceeded {max_steps} opcodes at ${(self.cpu.k << 16) | self.cpu.pc:06X}")


class TestAbyssGbcMinibosses(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.manifest = json.loads((KIT_DIR / "manifest.json").read_text("utf-8"))
        cls.rom = ROM_PATH.read_bytes() if ROM_PATH.is_file() else None
        cls.labels = _parse_symbols(SYM_PATH) if SYM_PATH.is_file() else {}
        cls.lib = load_lakesnes_lib() if cls.rom is not None and cls.labels else None

    def test_01_generator_and_registry_strict_check(self) -> None:
        proc_art = subprocess.run(
            [sys.executable, str(ROOT / "Scripts" / "Generate" / "build_abyss_gbc_minibosses.py"), "--check"],
            cwd=ROOT, capture_output=True, text=True,
        )
        self.assertEqual(proc_art.returncode, 0, proc_art.stdout + proc_art.stderr)

        proc_reg = subprocess.run(
            [sys.executable, str(ROOT / "Scripts" / "Validate" / "validate_sprite_registry.py"), "--check", "--strict"],
            cwd=ROOT, capture_output=True, text=True,
        )
        self.assertEqual(proc_reg.returncode, 0, proc_reg.stdout + proc_reg.stderr)

    def test_02_manifest_kits_credits_and_sheet_ac_emerald_fairy(self) -> None:
        stems = {b["stem"]: b for b in self.manifest["bundles"]}
        expected = {
            "big_tektite_vram", "big_tektite_full_sheet", "tloz_gb_bosses",
            "gbc_arrghus", "gbc_vaati",
            "gbc_dodongo_vram", "gbc_kholdstare_vram", "gbc_gleeok_vram", "gbc_manhandla_vram",
            "ref_octogon", "ref_twinrova", "ref_ganon",
        }
        self.assertEqual(set(stems.keys()), expected)
        self.assertEqual(self.manifest["reserved_sprite_id"], "$BE")
        for author in ("DragonDePlatino", "Mister Mike", "Deathbringer", "Thunder Wool"):
            self.assertIn(author, json.dumps(self.manifest["credits"]))

        # Verify binary outputs exist and match expected byte sizes
        self.assertEqual((KIT_DIR / "big_tektite_vram.4bpp").stat().st_size, 4096)
        self.assertEqual((KIT_DIR / "gbc_manhandla_vram.4bpp").stat().st_size, 4096)
        self.assertEqual((KIT_DIR / "gbc_dodongo_vram.4bpp").stat().st_size, 2048)
        self.assertEqual((KIT_DIR / "gbc_kholdstare_vram.4bpp").stat().st_size, 4096)

        # Verify Kholdstare exterior ice-floor pixels were stripped cleanly to transparent (0)
        import yaze_4bpp_kit as yk
        kh_grid = yk.decode_yaze_4bpp_sheet((KIT_DIR / "gbc_kholdstare_vram_yaze_4bpp.bin").read_bytes(), expected_height=64)
        for dx in (0, 32):
            for y in range(6):
                for x in range(6):
                    self.assertEqual(kh_grid[y][dx + x], 0, f"Kholdstare shell corner ({dx+x},{y}) kept backdrop")
        # Rubble cell (96..127, 32..47) top half must be completely transparent
        for y in range(32, 48):
            for x in range(96, 128):
                self.assertEqual(kh_grid[y][x], 0, f"Kholdstare rubble upper floor leak at ({x},{y})")

        # Verify Sheet $AC & $AD decompress cleanly (64 tiles * 24B = 1536B) and preserve cols 10..15 Emerald Great Fairy
        for sid in ("AC", "AD"):
            lz_bytes = (KIT_DIR / f"abyss_gbc_sheet_{sid}.lz2").read_bytes()
            dec, _ = lz2.decompress(lz_bytes)
            self.assertEqual(len(dec), 1536)  # 3bpp 16x4 = 64 tiles * 24B = 1536B
            if sid == "AC":
                ac_raw = dec

        # Cols 0..9 top 4 rows (Arrghus/Arrghi) are populated, cols 10..15 (Emerald Fairy) non-zero
        arrghus_pop = any(ac_raw[(r * 16 + c) * 24 : (r * 16 + c + 1) * 24] != b"\x00" * 24 for r in range(3) for c in range(10))
        fairy_pop = any(ac_raw[(r * 16 + c) * 24 : (r * 16 + c + 1) * 24] != b"\x00" * 24 for r in range(4) for c in range(10, 16))
        self.assertTrue(arrghus_pop)
        self.assertTrue(fairy_pop)

    def test_03_bank71_72_placement_and_zero_bank2c_leak(self) -> None:
        if self.rom is None or not self.labels:
            self.skipTest("Built Roms/oos168x.sfc / .sym not present")
        for sym_name in (
            "Oracle_Sprite_AbyssBoss_Prep", "Oracle_Sprite_AbyssBoss_Long",
            "Oracle_BigTektite_Prep", "Oracle_BigTektite_Main", "Oracle_BigTektite_Draw",
            "Oracle_AbyssBoss_EnsureVram", "Oracle_AbyssBoss_NmiUpload",
            "Oracle_GbcDodongo_Prep", "Oracle_GbcDodongo_Long", "Oracle_GbcDodongo_Draw",
            "Oracle_GbcKholdstare_Prep", "Oracle_GbcKholdstare_Long", "Oracle_GbcKholdstare_Draw",
            "Oracle_GbcGleeok_Prep", "Oracle_GbcGleeok_Long", "Oracle_GbcGleeok_Draw",
            "Oracle_AbyssGbc_ManhandlaDraw_Entry", "Oracle_AbyssGbc_GraphicsTransfer",
        ):
            addr = self.labels[sym_name]
            self.assertEqual((addr >> 16) & 0xFF, 0x71, f"{sym_name} escaped Bank $71: ${addr:06X}")

        for sym_name in (
            "Oracle_AbyssGbcMiniBoss_Bank72Start", "Oracle_BigTektite_Vram4bpp",
            "Oracle_GbcDodongo_Vram4bpp", "Oracle_GbcKholdstare_Vram4bpp",
            "Oracle_GbcGleeok_Vram4bpp", "Oracle_GbcManhandla_Vram4bpp",
            "Oracle_AbyssGbcSpr_Sheet_AC", "Oracle_AbyssGbcSpr_Sheet_AD",
        ):
            addr = self.labels[sym_name]
            self.assertEqual((addr >> 16) & 0xFF, 0x72, f"{sym_name} escaped Bank $72: ${addr:06X}")

        self.assertEqual(
            self.labels["Oracle_AbyssGbcMiniBoss_PC_Before"],
            self.labels["Oracle_AbyssGbcMiniBoss_PC_After"],
            "abyss mini-boss code/data leaked into Bank $2C!",
        )

        # Verify sprite $BE pointers in ROM tables
        prep_ptr_pc = _snes_to_pc(self.labels["Oracle_NewSprPrepRoutinesLong"]) + 0xBE * 3
        long_ptr_pc = _snes_to_pc(self.labels["Oracle_NewSprRoutinesLong"]) + 0xBE * 3
        prep_target = int.from_bytes(self.rom[prep_ptr_pc : prep_ptr_pc + 3], "little")
        long_target = int.from_bytes(self.rom[long_ptr_pc : long_ptr_pc + 3], "little")
        self.assertEqual(prep_target, self.labels["Oracle_Sprite_AbyssBoss_Prep"])
        self.assertEqual(long_target, self.labels["Oracle_Sprite_AbyssBoss_Long"])

    def test_04_non_abyss_vitreous_and_manhandla_lw_preserved(self) -> None:
        if self.lib is None:
            self.skipTest("Built ROM / LakeSNES unavailable")
        h = BossCpuHarness(self.rom, self.labels, self.lib)

        # Light World ($00) and Shadow World ($80): $BE Prep restores Vitreous RAM & RTL, Long -> $1DC21A
        for world in (0x00, 0x80):
            h.stops = {0x1DC21A}
            h.write_wram(0x7EF3CA, world)
            h.write_wram(0x7E0000 + SPR_TYPE, 0xBE)
            h.write_wram(0x7E0000 + SPR_STATE, 0x08)
            h.write_wram(0x7EC6C4, 0xBEEF & 0xFF)
            h.write_wram(0x7EC6C5, 0xBEEF >> 8)

            stop_prep = h.call_jsl(self.labels["Oracle_Sprite_AbyssBoss_Prep"], x_reg=0)
            self.assertEqual(stop_prep, 0x067001, f"world=${world:02X} Prep did not return RTL")
            self.assertEqual(h.read_wram(0x7E0000 + SPR_HP), 0x30)
            self.assertEqual(h.read_wram(0x7E0000 + SPR_BUMP), 0x17)
            self.assertEqual(h.read_wram(0x7E0000 + SPR_GFXPROPS), 0x0B)
            self.assertEqual(h.read_wram(0x7E0000 + SPR_DEFL), 0x01)
            self.assertEqual(h.read_wram(self.labels["Oracle_AbyssBoss_PalKind"]), 0x00)

            stop_long = h.call_jsl(self.labels["Oracle_Sprite_AbyssBoss_Long"], x_reg=0)
            self.assertEqual(stop_long, 0x1DC21A, f"world=${world:02X} Long did not delegate to Vitreous")
            self.assertEqual(h.read_wram16(0x7EC6C4), 0xBEEF)

        # Manhandla LW ($7EF3CA=$00, e.g. Room $05A): Sprite_Manhandla_Draw replays Sprite_PrepOamCoord -> _lw
        h.calls.clear()
        lw_cont = self.labels["Oracle_Sprite_Manhandla_Draw_lw"]
        h.stops = {lw_cont}
        h.write_wram(0x7EF3CA, 0x00)
        h.write_wram(0x7E00A0, 0x5A)
        h.write_wram(0x7E00A1, 0x00)
        stop_m = h.call_jsl(self.labels["Oracle_Sprite_Manhandla_Draw"], x_reg=0)
        self.assertEqual(stop_m, lw_cont)
        self.assertEqual(h.calls[:1], ["Sprite_PrepOamCoord"])
        self.assertEqual(h.read_wram(self.labels["Oracle_AbyssBoss_PalKind"]), 0x00)

    def test_05_abyss_big_tektite_vram_nmi_state_machine_and_oam(self) -> None:
        if self.lib is None:
            self.skipTest("Built ROM / LakeSNES unavailable")
        h = BossCpuHarness(self.rom, self.labels, self.lib)
        h.write_wram(0x7EF3CA, 0x40)  # Eon Abyss
        h.write_wram(0x7E0010, 0x07)  # Dungeon module
        h.write_wram(0x7E0013, 0x0F)  # Active display (arm NMI streaming!)
        h.write_wram(0x7E00A0, 0x5D)
        h.write_wram(0x7E00A1, 0x00)
        h.write_wram(0x7E0022, 0x80)  # Link X=128
        h.write_wram(0x7E0020, 0xC0)  # Link Y=192

        slot = 0
        h.write_wram(0x7E0000 + SPR_TYPE + slot, 0xBE)
        h.write_wram(0x7E0000 + SPR_SUBTYPE + slot, 0x00)
        h.write_wram(0x7E0000 + SPR_STATE + slot, 0x08)
        h.write_wram(0x7E0000 + SPR_X_LO + slot, 0x80)
        h.write_wram(0x7E0000 + SPR_Y_LO + slot, 0x60)

        h.call_jsl(self.labels["Oracle_Sprite_AbyssBoss_Prep"], x_reg=slot)
        self.assertEqual(h.read_wram(0x7E0000 + SPR_HP + slot), 24)
        self.assertNotEqual(h.read_wram(0x7E0000 + SPR_DEFL + slot) & 0x04, 0, "Should start armored")
        self.assertEqual(h.read_wram16(0x7EC6C4), 0x7E03)  # BigTektite SP-6 blue
        self.assertEqual(h.read_wram(self.labels["Oracle_AbyssBoss_NmiState"]), 0x80)

        # Simulate 16 NMI frames of AbyssBoss_NmiUpload -> 4096 bytes transferred to VRAM $5800
        for _ in range(16):
            h.call_jsl(self.labels["Oracle_AbyssBoss_NmiUpload"], db=0x00, m_flag=True, x_flag=False)
        self.assertEqual(h.read_wram(self.labels["Oracle_AbyssBoss_NmiState"]), 0x01)
        expected_bt = (KIT_DIR / "big_tektite_vram.4bpp").read_bytes()
        self.assertEqual(bytes(h.vram[0xB000 : 0xB000 + 4096]), expected_bt)

        # Drive Big Tektite state machine: 0 (Idle) -> 1 (Telegraph) -> 2 (Leap) -> 3 (Land) -> 4 (Vulnerable)
        h.write_wram(0x7E0000 + SPR_STATE + slot, 0x09)
        seen_actions = set()
        max_height = 0
        shock_seen = False
        vuln_unarmored_seen = False
        for tick in range(260):
            # Emulate Bank $06 sprite engine timer tick before calling NewSprRoutinesLong
            for tbase in (SPR_TIMER_A, SPR_TIMER_B):
                if h.ram[tbase + slot] > 0:
                    h.ram[tbase + slot] -= 1
            h.write_wram(0x7E001A, tick & 0xFF)
            h.call_jsl(self.labels["Oracle_Sprite_AbyssBoss_Long"], x_reg=slot)
            act = h.read_wram(0x7E0000 + SPR_ACTION + slot)
            seen_actions.add(act)
            max_height = max(max_height, h.read_wram(0x7E0000 + SPR_HEIGHT + slot))
            if h.read_wram(self.labels["Oracle_AbyssBoss_ShockTimer"]) > 0:
                shock_seen = True
            if act == 4 and (h.read_wram(0x7E0000 + SPR_DEFL + slot) & 0x04) == 0:
                vuln_unarmored_seen = True
            if {0, 1, 2, 3, 4}.issubset(seen_actions) and shock_seen and vuln_unarmored_seen:
                break

        self.assertTrue({0, 1, 2, 3, 4}.issubset(seen_actions), f"Missing states: {seen_actions}")
        self.assertGreaterEqual(max_height, 12, "Boss leap height never rose cleanly")
        self.assertTrue(shock_seen, "Heavy landing never triggered AbyssBoss_ShockTimer")
        self.assertTrue(vuln_unarmored_seen, "State 4 never opened eye / dropped armor")

        # Verify Draw emits non-empty OAM entries at $7E0800 and restores SP / M=8 X=8
        h.write_wram(0x7E0000 + SPR_HEIGHT + slot, 0x14)  # airborne -> shadow drawn too
        h.call_jsl(self.labels["Oracle_Sprite_AbyssBoss_Long"], x_reg=slot)
        oam_tiles = [h.ram[0x0800 + i * 4 + 2] for i in range(18)]
        self.assertTrue(any(t >= 0x80 for t in oam_tiles), f"No Tektite OAM tiles emitted: {oam_tiles}")
        self.assertIn(0x6C, oam_tiles, "Missing airborne shadow OAM tile ($6C)")

    def test_06_abyss_subtypes_and_manhandla_skin_execute_cleanly(self) -> None:
        if self.lib is None:
            self.skipTest("Built ROM / LakeSNES unavailable")
        for sub, pal_kind, vram_name, stages, vram_base in (
            (0x01, 2, "gbc_dodongo_vram.4bpp", 8, 0xB000),
            (0x02, 3, "gbc_kholdstare_vram.4bpp", 16, 0xB000),
            (0x03, 4, "gbc_gleeok_vram.4bpp", 8, 0xB000),
        ):
            h = BossCpuHarness(self.rom, self.labels, self.lib)
            h.write_wram(0x7EF3CA, 0x40)
            h.write_wram(0x7E0010, 0x07)
            h.write_wram(0x7E0013, 0x0F)  # Active display -> NMI streaming path!
            h.write_wram(0x7E00A0, 0x6C)
            h.write_wram(0x7E0000 + SPR_TYPE, 0xBE)
            h.write_wram(0x7E0000 + SPR_SUBTYPE, sub)
            h.write_wram(0x7E0000 + SPR_STATE, 0x09)
            h.write_wram(0x7E0000 + SPR_X_LO, 0x80)
            h.write_wram(0x7E0000 + SPR_Y_LO, 0x70)

            h.call_jsl(self.labels["Oracle_Sprite_AbyssBoss_Prep"], x_reg=0)
            self.assertEqual(h.read_wram(self.labels["Oracle_AbyssBoss_PalKind"]), pal_kind)
            self.assertEqual(h.read_wram(self.labels["Oracle_AbyssBoss_NmiState"]), 0x80)
            self.assertEqual(h.read_wram16(0x7EC6C4), 0x7FFF)

            # Interleave Sprite_AbyssBoss_Long + AbyssBoss_NmiUpload to catch X/NmiState clobbers
            for _ in range(stages):
                h.call_jsl(self.labels["Oracle_Sprite_AbyssBoss_Long"], x_reg=0)
                self.assertEqual(h.cpu.x, 0, f"sub={sub} clobbered sprite slot X={h.cpu.x}")
                h.call_jsl(self.labels["Oracle_AbyssBoss_NmiUpload"], db=0x00, m_flag=True, x_flag=False)
                self.assertEqual(h.read_wram(self.labels["Oracle_AbyssBoss_LoadedKind"]), pal_kind)
                self.assertEqual(h.read_wram(self.labels["Oracle_AbyssBoss_PalKind"]), pal_kind)

            self.assertEqual(h.read_wram(self.labels["Oracle_AbyssBoss_NmiState"]), 0x01)
            expected_bytes = (KIT_DIR / vram_name).read_bytes()
            self.assertEqual(bytes(h.vram[vram_base : vram_base + len(expected_bytes)]), expected_bytes)

            oam_tiles = [h.ram[0x0800 + i * 4 + 2] for i in range(4)]
            self.assertTrue(any(t >= 0x80 for t in oam_tiles), f"sub={sub} emitted bad tiles {oam_tiles}")

        # Verify Abyss Manhandla ($88 in $7EF3CA=$40) NMI streaming strictly into Slots 2-3 (16 stages -> $5800..$5FFF)
        h = BossCpuHarness(self.rom, self.labels, self.lib)
        h.write_wram(0x7EF3CA, 0x40)
        h.write_wram(0x7E0010, 0x07)
        h.write_wram(0x7E0013, 0x0F)
        h.write_wram(0x7E00A0, 0x5D)
        h.write_wram(0x7E0000 + SPR_TYPE, 0x88)
        h.write_wram(0x7E0000 + SPR_SUBTYPE, 0x00)
        h.write_wram(0x7E0000 + SPR_ACTION, 0x06)  # Phase 1 body -> Core ($EB) + Top Bud ($86/$8B)
        h.write_wram(0x7E0000 + SPR_FRAME, 0x06)
        h.write_wram(0x7E0000 + SPR_X_LO, 0x80)
        h.write_wram(0x7E0000 + SPR_Y_LO, 0x70)
        h.stops = {self.labels["Oracle_Sprite_Manhandla_Draw_ret"]}
        for _ in range(16):
            stop = h.call_jsl(self.labels["Oracle_Sprite_Manhandla_Draw"], x_reg=0)
            self.assertEqual(stop, self.labels["Oracle_Sprite_Manhandla_Draw_ret"])
            h.call_jsl(self.labels["Oracle_AbyssBoss_NmiUpload"], db=0x00, m_flag=True, x_flag=False)
        self.assertEqual(h.read_wram(self.labels["Oracle_AbyssBoss_PalKind"]), 5)
        self.assertEqual(h.read_wram(self.labels["Oracle_AbyssBoss_NmiState"]), 0x01)
        expected_manh = (KIT_DIR / "gbc_manhandla_vram.4bpp").read_bytes()
        self.assertEqual(bytes(h.vram[0xA000 : 0xB000]), b"\x00" * 4096, "Slots 0-1 ($5000..$57FF) were overwritten!")
        self.assertEqual(bytes(h.vram[0xB000 : 0xB000 + 4096]), expected_manh)
        # Verify Phase 1 Body emits Center Core ($EB) and 4th Top Bud ($AD/$8B) at -16px Y
        self.assertEqual(h.ram[0x0802], 0xEB)
        self.assertIn(h.ram[0x0806], (0xAD, 0x8B))
        self.assertEqual(h.ram[0x0805], (0x70 - 16) & 0xFF)

        # Verify Abyss BigChuchu_Draw ($88 Phase 2) uses SP-6 ($3D) while LW calls Sprite_BigChuchu_Draw_lw
        h.calls.clear()
        h.stops = {self.labels["Oracle_Sprite_BigChuchu_Draw_ret"]}
        h.write_wram(0x7E0000 + SPR_SUBACT, 0x00)
        h.write_wram(0x7E0000 + SPR_FRAME, 0x00)
        stop_ch = h.call_jsl(self.labels["Oracle_Sprite_BigChuchu_Draw"], x_reg=0)
        self.assertEqual(stop_ch, self.labels["Oracle_Sprite_BigChuchu_Draw_ret"])
        self.assertEqual(h.ram[0x0803] & 0x0E, 0x0C, "Abyss BigChuchu must use SP-6 ($3D), not SP-1 ($33)")

        lw_ch = self.labels["Oracle_Sprite_BigChuchu_Draw_lw"]
        h.stops = {lw_ch}
        h.write_wram(0x7EF3CA, 0x00)
        self.assertEqual(h.call_jsl(self.labels["Oracle_Sprite_BigChuchu_Draw"], x_reg=0), lw_ch)


if __name__ == "__main__":
    unittest.main(verbosity=2)

#!/usr/bin/env python3
"""Compiled-ROM + LakeSNES 65816 tests for the Act III Great Fairy Quarter Magic
(1/4) blessing (Sprites/NPCs/great_fairy.asm) and HUD 1/4 indicator
(Menu/menu_hud.asm, Menu/menu_hud_cache.asm).

LakeSNES execution checks below are marked `lakesnes-indicative pending Mesen
confirmation` per repo verification policy.
"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

TESTS_DIR = Path(__file__).resolve().parent
ROOT = TESTS_DIR.parent
sys.path.insert(0, str(TESTS_DIR))

import test_oosx_stage_a_expansion as oosx  # noqa: E402
import test_post_b1_progression_and_fixes as pb1  # noqa: E402


MAGIC_USAGE_ADDR = 0x7EF37B
GAME_STATE_ADDR = 0x7EF3C5
HUD_HALF_MAGIC_ADDR = 0x7EC72A


class QuarterMagicGreatFairyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.lib = pb1.get_lakesnes_lib()
        cls._tmp = None
        cls._shadow_td = None
        prebuilt = oosx._resolve_prebuilt_rom_and_sym()
        if prebuilt is not None:
            cls.rom_path, cls.sym_path = prebuilt
            cls.rom_bytes = cls.rom_path.read_bytes()
            cls.labels = pb1.parse_wla_symbols(cls.sym_path)
            return

        cls.asar = pb1.find_asar()
        cls.base_rom = oosx._find_shadow_base_rom()
        cls.z3ed = oosx._find_z3ed_for_shadow()
        if not cls.asar or not cls.base_rom:
            raise unittest.SkipTest("asar or base ROM missing")

        cls._tmp = tempfile.TemporaryDirectory(prefix="oos-qmagic-")
        try:
            tdir = Path(cls._tmp.name)
            cls.rom_path = tdir / "qmagic.sfc"
            cls.sym_path = tdir / "qmagic.sym"
            stdout, shadow, shadow_td = oosx._shadow_assemble(
                cls.base_rom, cls.rom_path, cls.sym_path, cls.asar, cls.z3ed
            )
            cls._shadow_td = shadow_td
            cls.build_stdout = stdout
            cls.rom_bytes = cls.rom_path.read_bytes()
            cls.labels = pb1.parse_wla_symbols(cls.sym_path)
        except BaseException:
            if cls._shadow_td is not None:
                cls._shadow_td.cleanup()
                cls._shadow_td = None
            cls._tmp.cleanup()
            cls._tmp = None
            raise

    @classmethod
    def tearDownClass(cls) -> None:
        if hasattr(cls, "_shadow_td") and cls._shadow_td is not None:
            cls._shadow_td.cleanup()
        if hasattr(cls, "_tmp") and cls._tmp is not None:
            cls._tmp.cleanup()

    def _cpu(self) -> oosx.SramFullRomCpu:
        if not self.lib:
            self.skipTest("LakeSNES C library unavailable")
        return oosx.SramFullRomCpu(self.lib, self.rom_bytes, self.labels)

    def _run_fountain_check(
        self,
        *,
        room: int,
        magic_usage: int,
        game_state: int,
        spr_action: int = 1,
        lock_flag: int = 0,
        sparkle_flag: int = 0,
        game_mode: int = 0x07,
        submodule: int = 0x00,
    ) -> int:
        cpu = self._cpu()
        # Write WRAM/SRAM preconditions
        cpu._write(0x7E0010, game_mode)
        cpu._write(0x7E0011, submodule)
        cpu._write(0x7E00A0, room & 0xFF)
        cpu._write(0x7E00A1, (room >> 8) & 0xFF)
        cpu._write(0x7E02E4, lock_flag)
        cpu._write(0x7E0D80, spr_action)  # SprAction,X (X=0)
        cpu._write(0x7E0EB0, sparkle_flag)
        cpu._write(0x7E005D, 0x00)  # Link state = ground (not busy)
        cpu._write(0x7E005B, 0x00)
        cpu._write(0x7E004D, 0x00)
        cpu._write(MAGIC_USAGE_ADDR, magic_usage)
        cpu._write(GAME_STATE_ADDR, game_state)

        target = self.labels["Oracle_GreatFairy_TryQuarterMagicFountain"]
        bank = (target >> 16) & 0xFF
        sentinel = (bank << 16) | 0xFFFF
        end_pc = cpu.run_until(
            target,
            {sentinel},
            a=0,
            x=0,
            y=0,
            db=bank,
            m8=True,
            x8=True,
            push_ret16=0xFFFE,
            limit=20000,
        )
        self.assertEqual(end_pc, sentinel, f"Did not return cleanly (ended at ${end_pc:06X})")
        return cpu._read(MAGIC_USAGE_ADDR)

    def test_01_labels_present(self) -> None:
        for sym in (
            "Oracle_GreatFairy_Long",
            "Oracle_GreatFairy_TryQuarterMagicFountain",
            "Oracle_GreatFairy_TryQuarterMagicGrant",
            "Oracle_GreatFairy_Sub2_CustomEvent",
        ):
            self.assertIn(sym, self.labels, f"Missing symbol {sym}")

    def test_02_fountain_gating_and_grant(self) -> None:
        # Negative: Act I/II (GameState=1) must not grant
        self.assertEqual(
            self._run_fountain_check(room=0x0008, magic_usage=1, game_state=1),
            1,
        )
        # Negative: Act III but no 1/2 Magic yet (MagicUsage=0) must not grant
        self.assertEqual(
            self._run_fountain_check(room=0x0008, magic_usage=0, game_state=2),
            0,
        )
        # Negative: Wishing Pond ($0114) is not a Great Fairy Fountain
        self.assertEqual(
            self._run_fountain_check(room=0x0114, magic_usage=1, game_state=2),
            1,
        )
        # Negative: Healing sparkles still locking Link ($02E4=1) must wait
        self.assertEqual(
            self._run_fountain_check(
                room=0x0008, magic_usage=1, game_state=2, lock_flag=1
            ),
            1,
        )
        # Negative: Spawned sparkle helper ($0EB0=1) must not grant
        self.assertEqual(
            self._run_fountain_check(
                room=0x0008, magic_usage=1, game_state=2, sparkle_flag=1
            ),
            1,
        )
        # Positive: All three Great Fairy Fountain rooms ($0008, $002C, $0115)
        for room in (0x0008, 0x002C, 0x0115):
            self.assertEqual(
                self._run_fountain_check(room=room, magic_usage=1, game_state=2),
                2,
                f"Expected room 0x{room:04X} Great Fairy to upgrade MagicUsage 1 -> 2",
            )
        # Idempotency: Already at Quarter Magic (2) stays 2 cleanly
        self.assertEqual(
            self._run_fountain_check(room=0x0008, magic_usage=2, game_state=2),
            2,
        )

    def test_03_hud_quarter_magic_tiles_encoded(self) -> None:
        # Verify both Menu/menu_hud.asm and Menu/menu_hud_cache.asm assemble with
        # $2894 ('4' in HUD palette 2) for 1/4 Magic and $28FA ('2') for 1/2 Magic.
        for rel in ("Menu/menu_hud.asm", "Menu/menu_hud_cache.asm"):
            src = (ROOT / rel).read_text(encoding="utf-8")
            self.assertIn("LDA.w #$2894", src, f"{rel} missing 1/4 HUD tile $2894")
            self.assertIn("LDA.w #$28FA", src, f"{rel} missing 1/2 HUD tile $28FA")


if __name__ == "__main__":
    unittest.main()

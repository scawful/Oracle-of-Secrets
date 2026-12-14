#!/usr/bin/env python3
"""Compiled 65816 CPU regression tests for Discord #043 (Mirror-to-Prison GBC Link hijack).

Verifies that D3Prison_TryResumeLoadCheckpoint and D3Prison_ApplyCellProfile:
  1. Never hijack Dark World / Eon Abyss (SavedWorld=$40) in-dungeon Mirror warps
     (e.g. Shrine of Power $040C=$06, Shrine of Courage $040C=$00) or file loads into
     Light World Castle cell $065 or strip Link's sword.
  2. Never hijack Light World non-Castle in-dungeon Mirror warps (e.g. D1 $040C=$0C,
     D4 $040C=$16) into Castle cell $065.
  3. Preserve genuine Kalyxo Castle hall ambush capture ($1B=1, $040C=$10, $010E=$0032,
     SavedWorld=0) and cold file load / Death-Continue recovery ($1B=0, SavedWorld=0).
"""
from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

TESTS_DIR = Path(__file__).resolve().parent
if str(TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(TESTS_DIR))

import test_d3_prison_cpu as _d3  # noqa: E402
from _lakesnes_cache import Cpu, load_lakesnes_lib  # noqa: E402

CELL_BYTES = _d3.CELL_BYTES
CELL_WORDS = _d3.CELL_WORDS
FLAGS = _d3.FLAGS
SWORD = _d3.SWORD
CpuMachine = _d3.CpuMachine
get_p = _d3.get_p
parse_symbols = _d3.parse_symbols
resolve_sym = _d3.resolve_sym

SAVED_WORLD = 0x7EF3CA
SPAWN_POINT = 0x7EF3C8


class TestD3PrisonMirrorGuard(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        env_cand = os.environ.get("OOS_D3_CANDIDATE_ROM")
        env_sym = os.environ.get("OOS_D3_CANDIDATE_SYM")
        if env_cand or env_sym:
            cand_rom = Path(env_cand) if env_cand else Path(env_sym).with_suffix(".sfc")
            cand_sym = Path(env_sym) if env_sym else cand_rom.with_suffix(".sym")
        else:
            cand_rom, cand_sym, _ = _d3.TestD3PrisonCpu._build_temp_roms()
        if not (cand_rom.is_file() and cand_sym.is_file()):
            raise unittest.SkipTest(f"Candidate ROM/sym not found ({cand_rom} / {cand_sym})")
        cls.rom = cand_rom.read_bytes()
        cls.labels = parse_symbols(cand_sym)
        cls.lib = load_lakesnes_lib(root=TESTS_DIR.parent, cpu_cls=Cpu, optional=False)

    def _sym(self, name: str) -> int:
        return resolve_sym(self.labels, name)

    def _new(self) -> CpuMachine:
        m = CpuMachine(self.lib, self.rom, self.labels)
        self.addCleanup(m.close)
        return m

    def _seed_common(
        self,
        m: CpuMachine,
        *,
        mod: int = 0x05,
        indoors: int = 0x01,
        dungeon: int = 0x06,
        entrance: int = 0x0009,
        room: int = 0x0084,
        world: int = 0x40,
        flags: int = 0x29,
        sword: int = 0x02,
        spawn: int = 0x01,
    ) -> None:
        m.put(0x7E0010, mod)
        m.put(0x7E0011, 0x00)
        m.put(0x7E001B, indoors)
        m.put(0x7E040C, dungeon)
        m.word(0x7E010E, entrance)
        m.word(0x7E00A0, room)
        m.word(0x7E048E, room)
        m.word(0x7E04AA, 0x0000)
        m.put(SAVED_WORLD, world)
        m.put(FLAGS, flags)
        m.put(SWORD, sword)
        m.put(SPAWN_POINT, spawn)

    def test_01_shrine_of_power_dark_world_mirror_not_hijacked(self) -> None:
        """Exact Discord #043 repro: Mirror in DW Shrine of Power must NOT warp to Castle $065 or wipe Sword."""
        # Stage 1: Module05 D3Prison_TryResumeLoadCheckpoint must refuse (C=0) and preserve Shrine entrance $0009.
        m1 = self._new()
        self._seed_common(m1, indoors=1, dungeon=0x06, entrance=0x0009, room=0x0084, world=0x40, flags=0x29, sword=2)
        m1.run(self._sym("D3Prison_TryResumeLoadCheckpoint"), a=0xAB00, x=5, y=0x42, p=0x35, db=2)
        self.assertEqual(get_p(m1.cpu) & 1, 0, "DW Shrine of Power Mirror must not arm Castle prison checkpoint")
        self.assertEqual(m1.get16(0x7E010E), 0x0009, "Shrine of Power entrance must stay intact")
        self.assertEqual(m1.get(SAVED_WORLD), 0x40, "SavedWorld must remain Eon Abyss ($40)")

        # Stage 2: Underworld_LoadEntrance -> D3Prison_ApplyCellProfile must take .native, keep room $0084 & Sword=2.
        m2 = self._new()
        self._seed_common(m2, indoors=1, dungeon=0x06, entrance=0x0009, room=0x0084, world=0x40, flags=0x29, sword=2)
        m2.run(self._sym("D3Prison_ApplyCellProfile"), a=0xBE11, x=0x0012, y=0x0024, p=0x25, db=2)
        self.assertEqual(m2.cpu.a & 0xFF, 0x80)
        self.assertEqual(m2.get(0x7E0045), 0x80)
        self.assertEqual(m2.get16(0x7E00A0), 0x0084, "ApplyCellProfile must not overwrite room to Castle cell $065")
        self.assertEqual(m2.get16(0x7E010E), 0x0009, "ApplyCellProfile must not overwrite entrance to $0032")
        self.assertEqual(m2.get(SWORD), 2, "ApplyCellProfile must not strip Link's sword")
        self.assertEqual(m2.get(FLAGS), 0x29, "CastleAmbushFlags must remain untouched")
        self.assertEqual(m2.get(SAVED_WORLD), 0x40)

    def test_02_other_dw_and_lw_dungeon_mirrors_not_hijacked(self) -> None:
        """Shrine of Courage (DW $040C=$00), D1 (LW $040C=$0C), and D4 (LW $040C=$16) Mirror warps stay intact."""
        cases = (
            ("shrine-courage-dw-id00", 0x00, 0x000C, 0x0053, 0x40, 0x21, 0),
            ("fos-dw-id1A", 0x1A, 0x0037, 0x000C, 0x40, 0x29, 2),
            ("d1-grotto-lw-id0C", 0x0C, 0x0026, 0x004A, 0x00, 0x29, 2),
            ("d4-zora-lw-id16", 0x16, 0x0025, 0x0028, 0x00, 0x21, 0),
        )
        for name, dungeon, entrance, room, world, flags, sword in cases:
            with self.subTest(case=name):
                m1 = self._new()
                self._seed_common(m1, indoors=1, dungeon=dungeon, entrance=entrance, room=room, world=world, flags=flags, sword=sword)
                m1.run(self._sym("D3Prison_TryResumeLoadCheckpoint"), a=0xAB00, x=5, y=0x42, p=0x35, db=2)
                self.assertEqual(get_p(m1.cpu) & 1, 0, f"{name}: TryResumeLoadCheckpoint hijacked non-Castle Mirror")
                self.assertEqual(m1.get16(0x7E010E), entrance)

                m2 = self._new()
                self._seed_common(m2, indoors=1, dungeon=dungeon, entrance=entrance, room=room, world=world, flags=flags, sword=sword)
                m2.run(self._sym("D3Prison_ApplyCellProfile"), a=0xBE11, x=0x0012, y=0x0024, p=0x25, db=2)
                self.assertEqual(m2.get16(0x7E00A0), room, f"{name}: ApplyCellProfile hijacked room to $0065")
                self.assertEqual(m2.get(SWORD), sword, f"{name}: ApplyCellProfile mutated sword")

    def test_03_positive_controls_castle_capture_and_lw_cold_continue_still_work(self) -> None:
        """Real Kalyxo Castle hall capture and LW cold load/Continue still land in cell $065 unarmed."""
        # Control A: Castle hall ambush capture (d3_prison_hall.asm -> MirrorFade -> Module05)
        m1 = self._new()
        self._seed_common(m1, indoors=1, dungeon=0x10, entrance=0x0032, room=0x0056, world=0x00, flags=0x21, sword=0)
        m1.run(self._sym("D3Prison_TryResumeLoadCheckpoint"), a=0xAB00, x=5, y=0x42, p=0x35, db=2)
        self.assertEqual(get_p(m1.cpu) & 1, 1, "Castle hall capture must arm checkpoint")
        self.assertEqual(m1.get16(0x7E010E), 0x0032)

        m2 = self._new()
        self._seed_common(m2, indoors=1, dungeon=0x10, entrance=0x0032, room=0x0055, world=0x00, flags=0x21, sword=0)
        m2.run(self._sym("D3Prison_ApplyCellProfile"), a=0xBE11, x=0x0012, y=0x0024, p=0x25, db=2)
        self.assertEqual(m2.get16(0x7E00A0), CELL_WORDS[0x7E00A0])
        self.assertEqual(m2.get16(0x7E0020), CELL_WORDS[0x7E0020])
        self.assertEqual(m2.get16(0x7E0022), CELL_WORDS[0x7E0022])
        self.assertEqual(m2.get(0x7E040C), CELL_BYTES[0x7E040C])

        # Control B: LW cold load / Death-Continue ($1B=0, SavedWorld=0, reclaimed unfinished $29)
        m3 = self._new()
        self._seed_common(m3, indoors=0, dungeon=0x00, entrance=0x0000, room=0x0000, world=0x00, flags=0x29, sword=2)
        m3.run(self._sym("D3Prison_TryResumeLoadCheckpoint"), a=0xAB00, x=5, y=0x42, p=0x35, db=2)
        self.assertEqual(get_p(m3.cpu) & 1, 1, "LW cold load / Continue must arm cell $32")
        self.assertEqual(m3.get16(0x7E010E), 0x0032)

        # After Underworld_LoadEntrance loads Ent $32 ($040C=$10, $010E=$0032):
        m4 = self._new()
        self._seed_common(m4, indoors=1, dungeon=0x10, entrance=0x0032, room=0x0055, world=0x00, flags=0x29, sword=2)
        m4.run(self._sym("D3Prison_ApplyCellProfile"), a=0xBE11, x=0x0012, y=0x0024, p=0x25, db=2)
        self.assertEqual(m4.get16(0x7E00A0), 0x0065)
        self.assertEqual(m4.get(FLAGS), 0x21, "Reclaimed unfinished escape must restart unarmed on cold load")
        self.assertEqual(m4.get(SWORD), 0)

        # Control C: DW stale Spawn_Prison selector on uncaptured file still migrates -> Sanctuary (1) and returns C=0.
        m5 = self._new()
        self._seed_common(m5, indoors=0, dungeon=0x00, entrance=0x0000, room=0x0000, world=0x40, flags=0x00, sword=2, spawn=2)
        m5.run(self._sym("D3Prison_TryResumeLoadCheckpoint"), a=0xAB00, x=5, y=0x42, p=0x35, db=2)
        self.assertEqual(get_p(m5.cpu) & 1, 0)
        self.assertEqual(m5.get(SPAWN_POINT), 1)


if __name__ == "__main__":
    unittest.main()

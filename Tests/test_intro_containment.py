#!/usr/bin/env python3
"""Unit and compiled 65816 execution tests for Part 0 intro containment."""
from __future__ import annotations

from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Scripts" / "Build"))
sys.path.insert(0, str(ROOT / "Tests"))

import check_intro_containment as cic  # noqa: E402
from test_bosses_sfx_polish import CpuHarness, find_asar, get_lakesnes_lib, parse_sym  # noqa: E402

LIVE_PROJECT_ROM = Path.home() / "Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/rom"


def _extract_deku_scrub_prep(src: str) -> str:
    start = src.index("Sprite_DekuScrub_Prep:")
    end = src.index("Sprite_DekuScrub_Main:", start)
    return src[start:end]


class IntroContainmentTests(unittest.TestCase):
    def test_static_asm_and_permission_table_pass(self) -> None:
        report = cic.audit_intro_containment(None, root=ROOT)
        self.assertEqual(report["status"], "passed", report["errors"])
        self.assertEqual(report["errors"], [])

    @unittest.skipUnless(LIVE_PROJECT_ROM.is_file(), "Live project ROM unavailable")
    def test_live_rom_bfs_locks_out_goron_and_deku_maze(self) -> None:
        rom = LIVE_PROJECT_ROM.read_bytes()
        report = cic.audit_intro_containment(rom, root=ROOT)
        self.assertEqual(report["status"], "passed", report["errors"])
        guarded = {int(x, 16) for x in report["reachable_guarded"]}
        unguarded = {int(x, 16) for x in report["reachable_unguarded"]}
        self.assertLessEqual(guarded, cic.ALLOWED_INTRO_MAPS)
        self.assertGreaterEqual(guarded, cic.REQUIRED_CORE_INTRO_MAPS)
        # Without the guard, Goron Mines ($36), Tail Palace ($2F), and Deku Maze ($2E) leak
        for leaked in (0x35, 0x36, 0x37, 0x2F, 0x2E, 0x2D, 0x1B):
            self.assertIn(leaked, unguarded, f"Expected 0x{leaked:02X} in unguarded BFS")
            self.assertNotIn(leaked, guarded, f"0x{leaked:02X} leaked past intro guard")

    @unittest.skipUnless(LIVE_PROJECT_ROM.is_file(), "Live project ROM unavailable")
    def test_negative_regression_opening_34_east_exposes_goron_and_deku(self) -> None:
        rom = LIVE_PROJECT_ROM.read_bytes()
        base_perms = cic.parse_intro_permissions(ROOT)

        # Single-bit breach on Loom Beach NE $34 -> $35 must fail audit
        breach = list(base_perms)
        breach[0x34] |= cic.EG_R
        rep_single = cic.audit_intro_containment(rom, root=ROOT, intro_perms_override=tuple(breach))
        self.assertEqual(rep_single["status"], "failed")
        self.assertIn("0x35", rep_single["disallowed_leaks"])

        # Reopening the eastern corridor reproduces the exact reported Goron Mines -> Deku Maze path
        corridor = list(base_perms)
        corridor[0x34] |= cic.EG_R
        for m in (0x35, 0x36, 0x37, 0x2F):
            corridor[m] = cic.EG_ALL
        rep_corridor = cic.audit_intro_containment(rom, root=ROOT, intro_perms_override=tuple(corridor))
        self.assertEqual(rep_corridor["status"], "failed")
        leaks = {int(x, 16) for x in rep_corridor["disallowed_leaks"]}
        for target in (0x35, 0x36, 0x37, 0x2F, 0x2E):
            self.assertIn(target, leaks)

    def test_compiled_deku_scrub_prep_gates_peacetime_until_post_d2(self) -> None:
        lib = get_lakesnes_lib()
        asar = find_asar()
        if lib is None or asar is None:
            self.skipTest("LakeSnes or asar unavailable")

        deku_src = (ROOT / "Sprites" / "NPCs" / "deku_scrub.asm").read_text(encoding="utf-8")
        prep_src = _extract_deku_scrub_prep(deku_src)
        harness = f"""
lorom
SprAction    = $0D80
SprFrame     = $0D90
SprSubtype   = $0E30
SprState     = $0DD0
SprDefl      = $0CAA
AreaIndex    = $8A
GameState    = $7EF3C5
Crystals     = $7EF37A
!GameState_KydrogComplete = $02
!Crystal_D2_TailPalace    = $10

org $348000
{prep_src}
"""
        with tempfile.TemporaryDirectory(prefix="oos-deku-prep-") as td:
            tmp = Path(td)
            asm_p = tmp / "deku_prep.asm"
            rom_p = tmp / "deku_prep.sfc"
            sym_p = tmp / "deku_prep.sym"
            rom_p.write_bytes(bytes(0x40 * 0x8000))
            asm_p.write_text(harness, encoding="utf-8")
            res = subprocess.run(
                [asar, "--no-title-check", "--fix-checksum=off", "--symbols=wla",
                 f"--symbols-path={sym_p}", str(asm_p), str(rom_p)],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(res.returncode, 0, res.stderr or res.stdout)
            syms = parse_sym(sym_p)
            cpu = CpuHarness(lib, rom_p.read_bytes(), syms)
            entry = syms["Sprite_DekuScrub_Prep"]
            for area, expected_act, expected_frm in ((0x2E, 7, 3), (0x2F, 8, 4)):
                # 1. Part 0 intro (GameState=0, Crystals=0) -> despawn
                cpu.put(0x7E008A, area)
                cpu.put(0x7E0DD0, 0x09)
                cpu.put(0x7E0D80, 0x00)
                cpu.put(0x7E0D90, 0x00)
                cpu.put(0x7E0E30, 0x00)
                cpu.put(0x7EF3C5, 0x00)
                cpu.put(0x7EF37A, 0x00)
                cpu.call_jsl(entry, a=0, x=0, y=0)
                self.assertEqual(cpu.get(0x7E0DD0), 0x00, f"Area ${area:02X} stayed alive in Part 0")

                # 2. Post-Abyss pre-D2 (GameState=2, Crystals=0) -> despawn
                cpu.put(0x7E008A, area)
                cpu.put(0x7E0DD0, 0x09)
                cpu.put(0x7EF3C5, 0x02)
                cpu.put(0x7EF37A, 0x00)
                cpu.call_jsl(entry, a=0, x=0, y=0)
                self.assertEqual(cpu.get(0x7E0DD0), 0x00, f"Area ${area:02X} stayed alive pre-D2")

                # 3. Post-D2 peacetime (GameState=2, Crystals=$10) -> active Butler/Princess
                cpu.put(0x7E008A, area)
                cpu.put(0x7E0DD0, 0x09)
                cpu.put(0x7E0D80, 0x00)
                cpu.put(0x7E0D90, 0x00)
                cpu.put(0x7EF3C5, 0x02)
                cpu.put(0x7EF37A, 0x10)
                cpu.call_jsl(entry, a=0, x=0, y=0)
                self.assertEqual(cpu.get(0x7E0DD0), 0x09)
                self.assertEqual(cpu.get(0x7E0D80), expected_act)
                self.assertEqual(cpu.get(0x7E0D90), expected_frm)

            # 4. Unrelated area (e.g., Withering Deku on $10) unaffected
            cpu.put(0x7E008A, 0x10)
            cpu.put(0x7E0DD0, 0x09)
            cpu.put(0x7E0D80, 0x00)
            cpu.put(0x7E0E30, 0x00)
            cpu.put(0x7EF301, 0x00)
            cpu.put(0x7EF3C5, 0x00)
            cpu.put(0x7EF37A, 0x00)
            cpu.call_jsl(entry, a=0, x=0, y=0)
            self.assertEqual(cpu.get(0x7E0DD0), 0x09)
            self.assertEqual(cpu.get(0x7E0D80), 0x00)

    def test_compiled_boat_travel_blocked_gates_part0(self) -> None:
        lib = get_lakesnes_lib()
        asar = find_asar()
        if lib is None or asar is None:
            self.skipTest("LakeSnes or asar unavailable")

        boat_src = (ROOT / "Overworld" / "kalyxo_boat.asm").read_text(encoding="utf-8")
        body = boat_src.split("Boat_TravelBlocked:", 1)[1].split("Boat_StartCrossingFromNpc:", 1)[0]
        harness = f"""
lorom
FollowerId     = $7EF3CC
SavedWorld     = $7EF3CA
GameState      = $7EF3C5
StoryProgress2 = $7EF3C6
Crystals       = $7EF37A
!GameState_KydrogComplete = $02
!Crystal_D3_KalyxoCastle  = $40
!Story2_Part0Storm        = $80
!Story2_KydrogEncounter   = $04

org $3A8000
Boat_TravelBlocked:
{body.split("{", 1)[1].rsplit("}", 1)[0]}
Call_BoatTravelBlocked:
  JSR Boat_TravelBlocked
  LDA.b #$00 : BCC + : LDA.b #$01 : +
  RTL
"""
        with tempfile.TemporaryDirectory(prefix="oos-boat-gate-") as td:
            tmp = Path(td)
            asm_p = tmp / "boat_gate.asm"
            rom_p = tmp / "boat_gate.sfc"
            sym_p = tmp / "boat_gate.sym"
            rom_p.write_bytes(bytes(0x40 * 0x8000))
            asm_p.write_text(harness, encoding="utf-8")
            res = subprocess.run(
                [asar, "--no-title-check", "--fix-checksum=off", "--symbols=wla",
                 f"--symbols-path={sym_p}", str(asm_p), str(rom_p)],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(res.returncode, 0, res.stderr or res.stdout)
            syms = parse_sym(sym_p)
            cpu = CpuHarness(lib, rom_p.read_bytes(), syms)
            entry = syms["Call_BoatTravelBlocked"]
            for gs, s2, crystals, expected_blocked in (
                (0x00, 0x90, 0x40, 1),
                (0x01, 0x90, 0x40, 1),
                (0x02, 0x80, 0x40, 1),
                (0x02, 0x84, 0x40, 0),
                (0x02, 0x00, 0x40, 0),
                # Act I harbor close: closed until D3 Kalyxo Castle is done.
                (0x02, 0x84, 0x00, 1),
                (0x02, 0x00, 0x10, 1),
            ):
                for addr in (0x7E001B, 0x7E0112, 0x7E02E4, 0x7E0FFC, 0x7E04C6,
                             0x7EF3CC, 0x7EF3CA, 0x7E005D, 0x7E004B, 0x7E004D, 0x7E0308):
                    cpu.put(addr, 0)
                cpu.put(0x7EF3C5, gs)
                cpu.put(0x7EF3C6, s2)
                cpu.put(0x7EF37A, crystals)
                cpu.call_jsl(entry, a=0xAA, x=0, y=0)
                self.assertEqual(
                    cpu.cpu.a & 0xFF, expected_blocked,
                    f"gs={gs} s2=${s2:02X} crystals=${crystals:02X}",
                )


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
"""Unit and regression tests for build-time guardrails.

Covers:
  - Scripts/Build/check_asm_hygiene.py
  - Scripts/Build/check_overworld_overlay_and_doors.py
  - Scripts/Build/build_rom.sh guardrail wiring (syntax + check presence)

All live-ROM checks are strictly read-only; negative tests mutate only
in-memory bytearrays or disposable copies inside TemporaryDirectory.
"""
from __future__ import annotations

import io
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout, redirect_stderr

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from _test_rom import LIVE_PROJECT_ROM, rom_required, selected_rom  # noqa: E402

# The ROM the runner selected (OOS_TEST_ROM), else the live project ROM.
LIVE_ROM = selected_rom(LIVE_PROJECT_ROM) or LIVE_PROJECT_ROM

for _rel in ("Scripts/Build", "Scripts/Tools"):
    _p = str(REPO_ROOT / _rel)
    if _p not in sys.path:
        sys.path.insert(0, _p)

import check_asm_hygiene as asm_hygiene  # noqa: E402
import check_overworld_overlay_and_doors as ow_guard  # noqa: E402
import check_overworld_tile_integrity as coti  # noqa: E402
import check_tile16_pins as ctp  # noqa: E402
import lyra_native_loaders as lnl  # noqa: E402


def _reseal_test_rom(mutated: bytearray, orig_rom: bytes) -> bytes:
    """Recompute the Lyra native directory CRC on a disposable in-memory test ROM."""
    info = lnl.read_native_directory(orig_rom, experimental_page_tile16=True)
    if info is None:
        return bytes(mutated)
    capacity, bank, entries_map = info
    revision = struct.unpack_from("<H", orig_rom, lnl.DIRECTORY_PC + 8)[0]
    entries = [(eid, addr, rows) for eid, (addr, rows) in entries_map.items()]
    sealed_dir = lnl._encode_native_directory(
        bytes(mutated),
        entries,
        tail_actor_bank=bank,
        capacity=capacity,
        revision=revision,
    )
    mutated[lnl.DIRECTORY_PC : lnl.DIRECTORY_PC + lnl.DIRECTORY_SIZE] = sealed_dir
    return bytes(mutated)


class TestAsmHygieneGuardrail(unittest.TestCase):
    def test_current_repo_passes(self) -> None:
        out = io.StringIO()
        err = io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            rc = asm_hygiene.main(["--root", str(REPO_ROOT), "--json"])
        self.assertEqual(rc, 0, msg=err.getvalue() + out.getvalue())
        report = json.loads(out.getvalue())
        self.assertGreater(report["files_scanned"], 100)
        self.assertEqual(report["violation_count"], 0)

    def test_catches_bne_literal_address_regression(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = root / "Masks" / "garo_mask.asm"
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(
                "\n".join(
                    [
                        "GaroMask_Hook:",
                        "  LDA $0E20,X : BNE $06ED9F",
                        "  beq $008B50 ; trailing comment",
                        "  BRA $ABCD",
                        "  bcs $123456",
                        "  RTL",
                    ]
                )
                + "\n",
                encoding="utf-8",
            )
            out = io.StringIO()
            err = io.StringIO()
            with redirect_stdout(out), redirect_stderr(err):
                rc = asm_hygiene.main(["--root", str(root), "--json"])
            self.assertEqual(rc, 1)
            report = json.loads(out.getvalue())
            self.assertEqual(report["files_scanned"], 1)
            self.assertEqual(report["violation_count"], 4)
            matches = [v["match"] for v in report["violations"]]
            self.assertIn("BNE $06ED9F", matches)
            self.assertIn("beq $008B50", matches)
            self.assertIn("BRA $ABCD", matches)
            self.assertIn("bcs $123456", matches)

    def test_ignores_comments_strings_and_valid_branches(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = root / "Core" / "clean.asm"
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(
                "\n".join(
                    [
                        "; Comment mentioning BNE $06ED9F and BRA $099BA1",
                        'assert read4($0DA319) == $44D004C9, "Expected CMP #4 / BNE $A361"',
                        'print "BEQ $008B50"',
                        "db $80, $099BA1-$099B97 ; BRA $099BA1",
                        "  BNE .done",
                        "  BEQ +",
                        "  BRL $06ED9F",
                        "  JMP $06ED9F",
                        "  JML $06ED9F",
                        ".done:",
                        "  RTL",
                    ]
                )
                + "\n",
                encoding="utf-8",
            )
            out = io.StringIO()
            err = io.StringIO()
            with redirect_stdout(out), redirect_stderr(err):
                rc = asm_hygiene.main(["--root", str(root), "--json"])
            self.assertEqual(rc, 0, msg=err.getvalue() + out.getvalue())
            report = json.loads(out.getvalue())
            self.assertEqual(report["violation_count"], 0)


@unittest.skipUnless(LIVE_ROM.is_file() or rom_required(), f"Live ROM not found at {LIVE_ROM}")
class TestOverworldOverlayAndDoorsGuardrail(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.live_rom = LIVE_ROM.read_bytes()
        cls.t16_base = ctp.tile16_table_pc(cls.live_rom)

    def test_live_rom_passes_cleanly(self) -> None:
        out = io.StringIO()
        err = io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            rc = ow_guard.main(
                ["--rom", str(LIVE_ROM), "--root", str(REPO_ROOT), "--json"]
            )
        self.assertEqual(rc, 0, msg=err.getvalue() + out.getvalue())
        report = json.loads(out.getvalue())
        self.assertEqual(report["error_count"], 0)
        self.assertGreaterEqual(report["overlay_audit"]["overlays_checked"], 7)
        self.assertGreaterEqual(report["door_hood_audit"]["wayward_checked"], 8)
        self.assertGreaterEqual(report["door_hood_audit"]["entrances_checked"], 70)
        allowlisted_ids = {
            (e["phys_map"], e["entrance_id"])
            for e in report["door_hood_audit"]["allowlisted_ground_hatches"]
        }
        self.assertIn(("0x2C", "0x43"), allowlisted_ids)

    def test_catches_non_slot7_rain_tile_on_0x9F(self) -> None:
        # Tile16 0x012 is placed on overlay 0x9F. Mutate quadrant 2 from Slot 7
        # (0x1ED) to Slot 2 (0x09B) — reproducing the exact historical rain bug.
        mutated = bytearray(self.live_rom)
        off = self.t16_base + 0x012 * 8 + 2 * 2
        orig_word = struct.unpack_from("<H", mutated, off)[0]
        bad_word = (orig_word & ~0x03FF) | 0x09B  # Slot 2 char
        struct.pack_into("<H", mutated, off, bad_word)

        with tempfile.TemporaryDirectory() as tmp:
            tmp_rom = Path(tmp) / "bad_rain.sfc"
            tmp_rom.write_bytes(_reseal_test_rom(mutated, self.live_rom))
            out = io.StringIO()
            err = io.StringIO()
            with redirect_stdout(out), redirect_stderr(err):
                rc = ow_guard.main(
                    ["--rom", str(tmp_rom), "--root", str(REPO_ROOT), "--json"]
                )
        self.assertEqual(rc, 1)
        report = json.loads(out.getvalue())
        codes = [e["code"] for e in report["errors"]]
        self.assertIn("rain_overlay_non_slot7", codes)
        rain_err = next(e for e in report["errors"] if e["code"] == "rain_overlay_non_slot7")
        self.assertEqual(rain_err["details"]["slot"], 2)

    def test_catches_rain_host_slot7_sheet_mismatch(self) -> None:
        # Mutate Wayward Village (parent 0x23) Slot 7 from 0x5B to 0x59.
        mutated = bytearray(self.live_rom)
        aud = coti.OverworldTileIntegrityAuditor(self.live_rom, root=REPO_ROOT)
        gfx_base = aud.tables["gfx"]
        slot7_off = gfx_base + 0x23 * 8 + 7
        self.assertEqual(mutated[slot7_off], 0x5B)
        mutated[slot7_off] = 0x59

        report = ow_guard.run_audit(_reseal_test_rom(mutated, self.live_rom), root=REPO_ROOT)
        self.assertGreater(report["error_count"], 0)
        codes = [e["code"] for e in report["errors"]]
        self.assertIn("rain_overlay_slot7_sheet_mismatch", codes)

    def test_rain_checks_selected_runtime_stream_not_clean_physical_map(self) -> None:
        aud = coti.OverworldTileIntegrityAuditor(self.live_rom, root=REPO_ROOT)
        table = aud.ctx.map32_table

        def rain_only(quads):
            return all(
                (word & 0x3FF) // 64 == 7
                for tid in quads
                for word in struct.unpack_from("<4H", self.live_rom, self.t16_base + tid * 8)
            )

        good = next(i for i, quads in enumerate(table) if rain_only(quads))
        bad = next(i for i, quads in enumerate(table) if not rain_only(quads))
        for map32_id, expected_error in ((good, False), (bad, True)):
            with self.subTest(map32_id=map32_id):
                # Disposable synthetic loader table. Physical map $9F and its
                # native streams remain untouched in both controls.
                mutated = bytearray(self.live_rom)
                base = 0x2EE000
                mutated[base:base + 0x120] = bytes(0x120)
                mutated[base:base + 4] = b"OOSV"
                struct.pack_into("<5H", mutated, base + 4, 1, 16, 0x90, 8, 3)
                for offset, pointer in ((0x10, 0x5DE020), (0x14, 0x5DE050),
                                        (0x20 + 15 * 3, 0x5DE100),
                                        (0x50 + 15 * 3, 0x5DE110)):
                    mutated[base + offset:base + offset + 3] = pointer.to_bytes(3, "little")
                # LC-LZ2 byte-fill command, 256 Map32 cells per plane.
                mutated[base + 0x100:base + 0x104] = bytes((0xE4, 0xFF, map32_id >> 8, 0xFF))
                mutated[base + 0x110:base + 0x114] = bytes((0xE4, 0xFF, map32_id & 0xFF, 0xFF))
                findings, summary = ow_guard.audit_subscreen_overlays(bytes(mutated), aud, REPO_ROOT)
                rain = next(row for row in summary["overlays"] if row["overlay"] == "0x9F")
                self.assertEqual(rain["stream_source"], "OOSV")
                self.assertEqual(any(f.code == "rain_overlay_non_slot7" for f in findings), expected_error)

    def test_canopy_checks_selected_runtime_stream_not_clean_physical_map(self) -> None:
        aud = coti.OverworldTileIntegrityAuditor(self.live_rom, root=REPO_ROOT)
        table = aud.ctx.map32_table

        def slots_for(quads):
            return {
                (word & 0x3FF) // 64
                for tid in quads
                for word in struct.unpack_from("<4H", self.live_rom, self.t16_base + tid * 8)
            }

        good = next(i for i, quads in enumerate(table) if slots_for(quads) == {4})
        # Prefer a Slot-7-only (rain) Map32 where every LW canopy host shares 0x5B,
        # proving overlay_unexpected_slot catches foreign slots even without sheet divergence.
        bad = next(
            (i for i, quads in enumerate(table) if slots_for(quads) == {7}),
            next(i for i, quads in enumerate(table) if not slots_for(quads).issubset({4})),
        )
        for map32_id, expected_error in ((good, False), (bad, True)):
            with self.subTest(map32_id=map32_id):
                # Disposable synthetic OOSV table populating slot 14 (0x9E) only;
                # physical map $9E and its native streams remain untouched.
                mutated = bytearray(self.live_rom)
                base = 0x2EE000
                mutated[base:base + 0x120] = bytes(0x120)
                mutated[base:base + 4] = b"OOSV"
                struct.pack_into("<5H", mutated, base + 4, 1, 16, 0x90, 8, 3)
                for offset, pointer in ((0x10, 0x5DE020), (0x14, 0x5DE050),
                                        (0x20 + 14 * 3, 0x5DE100),
                                        (0x50 + 14 * 3, 0x5DE110)):
                    mutated[base + offset:base + offset + 3] = pointer.to_bytes(3, "little")
                # LC-LZ2 byte-fill command, 256 Map32 cells per plane.
                mutated[base + 0x100:base + 0x104] = bytes((0xE4, 0xFF, map32_id >> 8, 0xFF))
                mutated[base + 0x110:base + 0x114] = bytes((0xE4, 0xFF, map32_id & 0xFF, 0xFF))
                findings, summary = ow_guard.audit_subscreen_overlays(bytes(mutated), aud, REPO_ROOT)
                canopy = next(row for row in summary["overlays"] if row["overlay"] == "0x9E")
                self.assertEqual(canopy["stream_source"], "OOSV")
                self.assertEqual(
                    any(
                        f.code == "overlay_unexpected_slot" and f.details["overlay"] == "0x9E"
                        for f in findings
                    ),
                    expected_error,
                )

    def test_catches_non_rain_overlay_slot_divergence(self) -> None:
        # Overlay 0x95 uses Slot 1 across hosts 0x04..0x07 (all 0x2D).
        # Mutate area 0x04 Slot 1 from 0x2D to 0x3B and verify failure.
        mutated = bytearray(self.live_rom)
        aud = coti.OverworldTileIntegrityAuditor(self.live_rom, root=REPO_ROOT)
        gfx_base = aud.tables["gfx"]
        slot1_off = gfx_base + 0x04 * 8 + 1
        self.assertEqual(mutated[slot1_off], 0x2D)
        mutated[slot1_off] = 0x3B

        report = ow_guard.run_audit(_reseal_test_rom(mutated, self.live_rom), root=REPO_ROOT)
        self.assertGreater(report["error_count"], 0)
        codes = [e["code"] for e in report["errors"]]
        self.assertIn("overlay_slot_sheet_divergence", codes)

    def test_catches_wayward_p0000_hood_tile_left_and_right(self) -> None:
        # Wayward E40 (0x24) uses dy=0 dx=0 hood Tile16 0x66A (P=1111) and
        # Wayward E49 (0x23) uses dy=0 dx=+1 hood Tile16 0x7FB (P=1111).
        for tid, expected_eid, expected_dx in ((0x66A, "0x40", 0), (0x7FB, "0x49", 1)):
            with self.subTest(tile16=f"0x{tid:03X}", entrance=expected_eid):
                mutated = bytearray(self.live_rom)
                base = self.t16_base + tid * 8
                for q in range(4):
                    w = struct.unpack_from("<H", mutated, base + q * 2)[0]
                    struct.pack_into("<H", mutated, base + q * 2, w & ~0x2000)

                report = ow_guard.run_audit(_reseal_test_rom(mutated, self.live_rom), root=REPO_ROOT)
                self.assertGreater(report["error_count"], 0)
                matching = [
                    e
                    for e in report["errors"]
                    if e["code"] == "entrance_hood_zero_priority"
                    and e["details"]["entrance_id"] == expected_eid
                    and e["details"]["dx"] == expected_dx
                    and e["details"]["tile16"] == f"0x{tid:03X}"
                ]
                self.assertTrue(
                    matching,
                    msg=f"Expected entrance_hood_zero_priority for {expected_eid} dx={expected_dx}; got {report['errors']}",
                )

    def test_ground_hatch_e43_tavern_back_allowlisted(self) -> None:
        # Clearing priority on E43 Tavern Back (0x2C) dy=0 tiles (0x4DA, 0x4E9)
        # must still pass because E43 is an explicitly allowlisted ground hatch.
        mutated = bytearray(self.live_rom)
        for tid in (0x4DA, 0x4E9):
            base = self.t16_base + tid * 8
            for q in range(4):
                w = struct.unpack_from("<H", mutated, base + q * 2)[0]
                struct.pack_into("<H", mutated, base + q * 2, w & ~0x2000)

        report = ow_guard.run_audit(_reseal_test_rom(mutated, self.live_rom), root=REPO_ROOT)
        self.assertEqual(report["error_count"], 0, msg=report["errors"])


class TestBuildRomGuardrailWiring(unittest.TestCase):
    def test_build_rom_syntax_and_guardrail_wiring(self) -> None:
        build_sh = REPO_ROOT / "Scripts" / "Build" / "build_rom.sh"
        syntax = subprocess.run(
            ["bash", "-n", str(build_sh)],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(syntax.returncode, 0, msg=syntax.stderr)

        content = build_sh.read_text(encoding="utf-8")
        self.assertIn(
            'run_check asm_hygiene 1 python3 "$repo_root/Scripts/Build/check_asm_hygiene.py"',
            content,
        )
        self.assertIn(
            'run_check overworld_overlay_and_doors 1 python3 "$repo_root/Scripts/Build/check_overworld_overlay_and_doors.py"',
            content,
        )
        self.assertIn(
            'run_check compiled_overworld_overlay_and_doors 1 python3 "$repo_root/Scripts/Build/check_overworld_overlay_and_doors.py" \\\n  --root "$repo_root" --rom "$patched_rom"',
            content,
        )
        self.assertIn(
            'run_check sprite_vram_collisions 1 python3 "$repo_root/Scripts/Build/check_sprite_vram_collisions.py"',
            content,
        )
        self.assertIn(
            'run_check night_sprite_sets 1 python3 "$repo_root/Scripts/Generate/sync_sprite_sets_night_p2_vram.py"',
            content,
        )


if __name__ == "__main__":
    unittest.main()

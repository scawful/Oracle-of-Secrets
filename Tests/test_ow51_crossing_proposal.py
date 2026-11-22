#!/usr/bin/env python3
"""Unit tests for Scripts/Proposals/stage_ow51_ordinary_crossing.py.

Runs completely offline with a byte-backed synthetic 192-map OverworldContext
fixture so CI and local tests verify preimage validation, protected-path
guards, z3ed flush diff checks, and real `audit_route` blocked->clear_static
transitions without requiring a local ROM or z3ed binary.
"""
from __future__ import annotations

from hashlib import sha256
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
for _rel in ("Scripts/Proposals", "Scripts/Build"):
    _p = str(ROOT / _rel)
    if _p not in sys.path:
        sys.path.insert(0, _p)

import check_overworld_seams as cos  # noqa: E402
import stage_ow51_ordinary_crossing as prop  # noqa: E402


def _make_fixture_payload() -> dict:
    grid51 = [[0x0307 for _ in range(32)] for _ in range(32)]
    for col in range(11, 23):
        grid51[11][col] = 0x0311
        grid51[12][col] = 0x0312
        for row in (15, 16, 17, 18):
            grid51[row][col] = 0x0697
    grid51[21][11] = 0x0321
    for col in range(12, 22):
        grid51[21][col] = 0x0322
    grid51[21][22] = 0x0323
    return {
        "capacity": 192,
        "tile16_table": [0] * 0x700,
        "ow_tt": [0] * 0x200,
        "page_tile16": {},
        "grid51": grid51,
        "extra_diff": {},
    }


def _encode_fixture(payload: dict) -> bytes:
    return json.dumps(payload, sort_keys=True).encode("utf-8")


class _FakeOverworldContext:
    def __init__(self, rom_bytes: bytes) -> None:
        self.rom = rom_bytes
        data = json.loads(rom_bytes.decode("utf-8"))
        self.capacity = data["capacity"]
        self.tile16_table = data["tile16_table"]
        self.ow_tt = data["ow_tt"]
        self.page_tile16 = data["page_tile16"]
        self._grid51 = data["grid51"]
        self._extra_diff = data.get("extra_diff", {})

    def parent_and_size(self, area_id: int) -> tuple[int, int]:
        return (area_id, 0)

    def area_grid(self, map_id: int) -> tuple[int, int, list[list[int]]]:
        return (map_id, 0, self.screen_grid(map_id))

    def screen_grid(self, map_id: int) -> list[list[int]]:
        if map_id == prop.AREA:
            return [list(r) for r in self._grid51]
        grid = [[0x0307 for _ in range(32)] for _ in range(32)]
        key = str(map_id)
        if key in self._extra_diff:
            x, y, val = self._extra_diff[key]
            grid[y][x] = val
        return grid

    def tile16_words(self, map_id: int, tid: int) -> tuple[int, int, int, int]:
        return (tid, tid, tid, tid)

    def tile16_quadrant_types(self, map_id: int, tid: int) -> tuple[int, int, int, int]:
        if tid == prop.EXPECTED_GAP_TILE16:
            return (0x65, 0x65, 0x65, 0x65)
        return (0x00, 0x00, 0x00, 0x00)

    def tile16_quadrant_classes(self, map_id: int, tid: int) -> tuple[str, str, str, str]:
        q = self.tile16_quadrant_types(map_id, tid)
        return tuple(cos.classify_tiletype(t) for t in q)


def _fake_flush_writes(rom_path: Path, edits: list[tuple[int, int, int, int, int]]) -> int:
    data = json.loads(rom_path.read_text(encoding="utf-8"))
    for area, x, y, old, new in edits:
        assert area == prop.AREA
        assert data["grid51"][y][x] == old
        data["grid51"][y][x] = new
    rom_path.write_bytes(_encode_fixture(data))
    return len(edits)


class Ow51CrossingProposalTests(unittest.TestCase):
    def test_validate_safe_write_target_blocks_protected_locations(self):
        for forbidden in (
            Path("/tmp/Oracle-of-Secrets.yazeproj/rom"),
            ROOT / "Roms" / "oos168.sfc",
            ROOT / "DevBuilds" / "test.sfc",
            ROOT / "staged_copy",
        ):
            with self.assertRaises(RuntimeError):
                prop.validate_safe_write_target(forbidden)

        main_checkout = ROOT.parent.parent / "oracle-of-secrets"
        if main_checkout.exists():
            with self.assertRaises(RuntimeError):
                prop.validate_safe_write_target(main_checkout / "staged.sfc")

        with tempfile.TemporaryDirectory() as td:
            prop.validate_safe_write_target(Path(td) / "ow51.sfc")

    def test_dry_run_static_without_rom(self):
        with mock.patch("sys.stdout", new_callable=io.StringIO) as out:
            rc = prop.main(["--dry-run", "--json"])
        self.assertEqual(rc, 0)
        rep = json.loads(out.getvalue())
        self.assertEqual(rep["mode"], "dry-run-static")
        self.assertEqual(rep["expected_edit_count"], 48)

    def test_dry_run_with_rom_verifies_48_edits_and_zero_writes(self):
        with tempfile.TemporaryDirectory() as td:
            rom_path = Path(td) / "ro_base.sfc"
            raw = _encode_fixture(_make_fixture_payload())
            rom_path.write_bytes(raw)
            rom_path.chmod(0o444)
            with mock.patch.object(prop, "OverworldContext", _FakeOverworldContext):
                report = prop.dry_run_crossing(rom_path, expected_sha256=sha256(raw).hexdigest())
            self.assertEqual(report["mode"], "dry-run")
            self.assertEqual(report["edit_count"], 48)
            self.assertTrue(
                all(r["status"] == "blocked" and r["first_contact"]["tile_type"] == "$65" for r in report["before"])
            )
            self.assertEqual(rom_path.read_bytes(), raw)

    def test_preimage_mismatch_is_rejected(self):
        payload = _make_fixture_payload()
        payload["grid51"][16][10] = 0x0999
        with tempfile.TemporaryDirectory() as td:
            rom_path = Path(td) / "bad_anchor.sfc"
            rom_path.write_bytes(_encode_fixture(payload))
            with mock.patch.object(prop, "OverworldContext", _FakeOverworldContext), \
                    mock.patch("sys.stderr", new_callable=io.StringIO):
                rc = prop.main(["--rom", str(rom_path), "--dry-run"])
            self.assertEqual(rc, 4)

    def test_stage_crossing_writes_only_48_tiles_and_clears_gbc_route(self):
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            rom_path = td_path / "base.sfc"
            raw = _encode_fixture(_make_fixture_payload())
            rom_path.write_bytes(raw)
            rom_path.chmod(0o444)
            stage_dir = td_path / "staged"

            sprites = [{"id": 0x10, "x": 12, "y": 8}]
            with mock.patch.object(prop, "OverworldContext", _FakeOverworldContext), \
                    mock.patch.object(prop, "_flush_z3ed_tile_writes", side_effect=_fake_flush_writes), \
                    mock.patch.object(prop, "sprite_list", return_value=sprites):
                report = prop.stage_crossing(rom_path, stage_dir)

                # Overwrite guard triggers without --overwrite
                with self.assertRaises(RuntimeError):
                    prop.stage_crossing(rom_path, stage_dir)

                # Corrupting another map during flush fails strict 192-map diff check
                def stray_flush(path: Path, edits: list[tuple[int, int, int, int, int]]) -> int:
                    n = _fake_flush_writes(path, edits)
                    d = json.loads(path.read_text(encoding="utf-8"))
                    d["extra_diff"]["0"] = [1, 1, 0x0999]
                    path.write_bytes(_encode_fixture(d))
                    return n

                with mock.patch.object(prop, "_flush_z3ed_tile_writes", side_effect=stray_flush):
                    with self.assertRaises(RuntimeError):
                        prop.stage_crossing(rom_path, stage_dir, overwrite=True)

            self.assertEqual(report["edit_count"], 48)
            self.assertTrue(report["actors_unchanged"])
            self.assertTrue(all(r["status"] == "clear_static" for r in report["after"]))
            self.assertEqual(rom_path.read_bytes(), raw)

    def test_cli_error_codes(self):
        with mock.patch("sys.stderr", new_callable=io.StringIO):
            self.assertEqual(prop.main(["--stage-dir", "/tmp/out"]), 2)
            self.assertEqual(prop.main(["--rom", "/tmp/definitely_missing_ow51.sfc", "--dry-run"]), 2)
        with tempfile.TemporaryDirectory() as td:
            rom_path = Path(td) / "base.sfc"
            rom_path.write_bytes(_encode_fixture(_make_fixture_payload()))
            with mock.patch.object(prop, "OverworldContext", _FakeOverworldContext), \
                    mock.patch("sys.stderr", new_callable=io.StringIO):
                self.assertEqual(
                    prop.main(["--rom", str(rom_path), "--stage-dir", str(ROOT / "Roms" / "nope")]),
                    3,
                )


if __name__ == "__main__":
    unittest.main()

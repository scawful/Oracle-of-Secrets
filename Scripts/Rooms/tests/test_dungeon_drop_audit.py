"""Check drop sample projection, footing and report identity."""

import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import dungeon_drop_audit
from dungeon_drop_audit import audit_drop, audit_drop_batch, main as drop_main


def room(number, fill, rom="a" * 64):
    return {"room": number, "rom_sha256": rom, "collision": {},
            "tile_kinds": {"0": "floor", "1": "solid", "32": "pit"},
            "layers": {"upper": {"attributes": [fill] * 4096},
                       "lower": {"attributes": [1] * 4096}}}


class DropAuditTest(unittest.TestCase):
    def setUp(self):
        self.contract = {"schema_version": 1, "source_room": "0x88", "destination_room": "0xB8",
                         "source_layer": "upper", "destination_layer": "upper",
                         "fall_origins_px": [16, 16, 16, 8], "arrival_offset_px": [0, 0],
                         "return_stance_px": [40, 40]}

    def test_all_landings_must_pass(self):
        source, destination = room("0x088", 32), room("0x0B8", 0)
        result = audit_drop(source, destination, self.contract)
        self.assertEqual((result["passed"], result["sample_count"]), (2, 2))

        # Only the second arrival's full footprint touches this pit tile.
        destination["layers"]["upper"]["attributes"][3 * 64 + 4] = 32
        result = audit_drop(source, destination, self.contract)
        self.assertEqual(result["passed"], 1)
        self.assertEqual(result["samples"][1]["status"], "unsafe_landing")

    def test_dry_landing_can_be_cut_off_from_return(self):
        source, destination = room("0x088", 32), room("0x0B8", 0)
        for row in range(64):
            destination["layers"]["upper"]["attributes"][row * 64 + 4] = 1
        self.contract["fall_origins_px"] = [16, 16, 8, 8]
        result = audit_drop(source, destination, self.contract)
        self.assertEqual(result["samples"][0]["status"], "no_walk_route")

    def test_rejects_mixed_roms(self):
        with self.assertRaisesRegex(ValueError, "same ROM body"):
            audit_drop(room("0x088", 32), room("0x0B8", 0, "b" * 64), self.contract)

    def test_batch_manifest_with_exported_reports_and_pass_fail_aggregation(self):
        with TemporaryDirectory(prefix="oos-drop-batch-") as tmpdir:
            tmp = Path(tmpdir)
            src = room("0x088", 32)
            dst_ok = room("0x0B8", 0)
            dst_bad = room("0x0D7", 0)
            dst_bad["layers"]["upper"]["attributes"][3 * 64 + 4] = 32
            (tmp / "088.json").write_text(json.dumps(src))
            (tmp / "0B8.json").write_text(json.dumps(dst_ok))
            (tmp / "0D7.json").write_text(json.dumps(dst_bad))
            contract_file = tmp / "c2.json"
            contract_file.write_text(json.dumps({
                "schema_version": 1, "source_room": "0x88", "destination_room": "0xD7",
                "source_layer": "upper", "destination_layer": "upper",
                "fall_origins_px": [16, 16, 16, 8], "arrival_offset_px": [0, 0],
                "return_stance_px": [40, 40],
            }))

            manifest = {
                "schema_version": 1,
                "reports": {"0x088": "088.json"},
                "drops": [
                    {"name": "clean_drop", "destination": "0B8.json", "contract": self.contract},
                    {"name": "unsafe_drop", "source": "088.json", "destination": "0D7.json",
                     "contract": "c2.json"},
                ],
            }
            manifest_path = tmp / "manifest.json"
            manifest_path.write_text(json.dumps(manifest))
            out_path = tmp / "summary.json"

            rc = drop_main(["--batch", str(manifest_path), "--json", str(out_path)])
            self.assertEqual(rc, 1)
            summary = json.loads(out_path.read_text())
            self.assertEqual(summary["status"], "finding")
            self.assertEqual((summary["drop_count"], summary["passed_drops"], summary["failed_drops"]),
                             (2, 1, 1))
            self.assertEqual((summary["sample_total"], summary["sample_passed"]), (4, 3))

            # Clean-only manifest exits 0.
            manifest["drops"] = [manifest["drops"][0]]
            manifest_path.write_text(json.dumps(manifest))
            self.assertEqual(drop_main(["--batch", str(manifest_path), "--json", str(out_path)]), 0)
            self.assertEqual(json.loads(out_path.read_text())["status"], "passed")

    def test_batch_manifest_with_rom_caches_room_audits_and_validates_errors(self):
        with TemporaryDirectory(prefix="oos-drop-rom-") as tmpdir:
            tmp = Path(tmpdir)
            rom_path = tmp / "game.sfc"
            comp_path = tmp / "comp.sfc"
            rom_path.write_bytes(b"\x00" * 16)
            comp_path.write_bytes(b"\x01" * 16)
            cached_rooms = {
                0x88: room("0x088", 32),
                0xB8: {**room("0x0B8", 0), "collision": {"custom_tile_types": "unrecognized", "dispatch_resolved": True}},
            }
            manifest_path = tmp / "manifest.json"
            manifest_path.write_text(json.dumps({
                "schema_version": 1,
                "drops": [
                    {**self.contract, "name": "drop_a"},
                    {**self.contract, "name": "drop_b", "fall_origins_px": [16, 16, 8, 8]},
                ],
            }))

            calls = []
            def fake_audit(rom, room_id, z3ed, intent, attributes, ctx, compiled_rom=None, custom_collision_cache=None):
                calls.append(room_id)
                return cached_rooms[room_id]

            out_path = tmp / "batch.json"
            with mock.patch.object(dungeon_drop_audit, "export_all_custom_collision", return_value={}), \
                 mock.patch.object(dungeon_drop_audit, "audit_room", side_effect=fake_audit):
                rc = drop_main(["--batch", str(manifest_path), "--rom", str(rom_path),
                                "--compiled-rom", str(comp_path), "--json", str(out_path)])
            self.assertEqual(rc, 0)
            # Each unique room is audited once across both drops in the manifest.
            self.assertEqual(calls, [0x88, 0xB8])
            summary = json.loads(out_path.read_text())
            self.assertEqual((summary["drop_count"], summary["passed_drops"]), (2, 2))

            with self.assertRaisesRegex(ValueError, "no --rom"):
                audit_drop_batch({"schema_version": 1, "drops": [self.contract]})
            self.assertEqual(drop_main(["--batch", str(manifest_path), "--source", str(out_path)]), 2)


if __name__ == "__main__":
    unittest.main()

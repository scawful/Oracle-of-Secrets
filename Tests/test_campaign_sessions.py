"""The shared bookmark catalog preserves the origin and evidence of a saved scene."""
import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import sys as _sys
from pathlib import Path as _Path
_REPO_ROOT = str(_Path(__file__).resolve().parents[1])
if _REPO_ROOT not in _sys.path:
    _sys.path.insert(0, _REPO_ROOT)  # allow `python3 Tests/<file>.py` as well as -m unittest
from Scripts.QA import campaign_play, campaign_sessions as sessions


class BookmarkEvidenceTest(unittest.TestCase):
    def test_live_frame_uses_the_owned_session_and_existing_image(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            with patch.dict(os.environ, OOS_NATIVE_SESSIONS_DIR=str(root / "registry")):
                out = root / "episode"
                out.mkdir()
                session = sessions.start("unit-test", "watch", out, 10, out / "run.json")
                write = Mock()
                journal = sessions.live_journal(session, out, write)
                frame = {"state": {"module": 0, "sub": 0}, "timeline_frame": 5, "image": "still.png"}
                (out / "still.png").write_bytes(b"existing frame")
                run = {"initial": frame, "rom": {"sha256": "test"}, "decision_count": 0}
                journal(out, run, "initial")
                write.assert_called_once_with(out, run, "initial")
                row = json.loads(sessions.session_records.record_path(session).read_text())
                self.assertEqual(row["live_frame"]["image"], str(out / "still.png"))
                self.assertEqual((row["live_frame"]["frame"], row["live_frame"]["step"]), (5, 0))
                with self.assertRaisesRegex(ValueError, "does not belong"):
                    sessions.live_journal(session, root, write)

    def test_resumed_checkpoint_keeps_verified_origin(self):
        with tempfile.TemporaryDirectory() as folder:
            receipt = Path(folder) / "run.json"
            cache = {}
            for source, expected in (
                ({"kind": "cold_boot_blank_sram"}, "natural"),
                ({"kind": "cold_boot_supplied_sram"}, "unknown"),
                ({"kind": "placed_lakesnes_fixture", "placement": {"earned": False}}, "fixture"),
                ({"kind": "placed_lakesnes_fixture", "placement": {"earned": False, "provenance": "warp"}}, "warp"),
            ):
                parent = {"rom": {"sha256": "rom"}, "start": source, "checkpoint": {"sha256": "state"}}
                raw = json.dumps(parent).encode()
                receipt.write_bytes(raw)
                start = {"kind": "resumed_lakesnes_checkpoint", "checkpoint": {"sha256": "state"},
                         "prior_run": {"sha256": hashlib.sha256(raw).hexdigest(), "source": str(receipt),
                                       "bytes": len(raw)}}
                child = {"rom": parent["rom"], "start": start}
                with self.subTest(expected=expected):
                    self.assertEqual(sessions.provenance(child, cache), expected)
                    self.assertEqual(sessions.provenance({**child, "rom": {"sha256": "other"}}, cache), "unknown")
                    start["checkpoint"] = {"sha256": "wrong"}
                    self.assertEqual(sessions.provenance(child, cache), "unknown")

    def test_assisted_parent_cannot_become_natural_on_resume(self):
        with tempfile.TemporaryDirectory() as folder:
            receipt = Path(folder) / "run.json"
            rom = {"sha256": "rom"}
            parent = {"rom": rom, "start": {"kind": "cold_boot_blank_sram"},
                      "checkpoint": {"sha256": "state"},
                      "runtime_inputs": {"rom": rom, "first_wram_write": {"address": 0x7EF36D}}}
            raw = json.dumps(parent).encode()
            receipt.write_bytes(raw)
            start = {"kind": "resumed_lakesnes_checkpoint", "checkpoint": parent["checkpoint"],
                     "prior_run": campaign_play.source_record(receipt, raw)}
            inputs = {"rom": rom, "seed": {"sha256": "state", "kind": "state"}}
            child = {"rom": rom, "start": start, "runtime_inputs": inputs}
            cache = {}
            self.assertEqual(sessions.provenance(child, cache), "fixture")
            # A child assist must not change the cached origin for a clean sibling.
            del parent["runtime_inputs"]["first_wram_write"]
            raw = json.dumps(parent).encode()
            receipt.write_bytes(raw)
            start["prior_run"] = campaign_play.source_record(receipt, raw)
            inputs["first_wram_write"] = {"address": 0x7EF36D}
            self.assertEqual(sessions.provenance(child, cache), "fixture")
            del inputs["first_wram_write"]
            self.assertEqual(sessions.provenance(child, cache), "natural")
            inputs["seed"]["sha256"] = "wrong"
            self.assertEqual(sessions.provenance(child, cache), "unknown")
            inputs["seed"]["sha256"] = "state"
            inputs["first_reload"] = {"kind": "sram"}
            self.assertEqual(sessions.provenance(child, cache), "unknown")

    def test_cartridge_save_carries_only_verified_ancestry(self):
        with tempfile.TemporaryDirectory() as directory:
            save = Path(directory) / "cartridge.srm"
            save.write_bytes(b"export")
            record = campaign_play.source_record(save, save.read_bytes())
            receipt = save.with_name("run.json")
            export = {"path": save.name, "bytes": record["bytes"], "sha256": record["sha256"]}
            for start, expected in [({"kind": "cold_boot_blank_sram"}, "natural"),
                                    ({"kind": "placed_lakesnes_fixture"}, "fixture"),
                                    ({"kind": "placed_lakesnes_fixture", "placement": {"provenance": "warp"}}, "warp")]:
                parent = {"schema": campaign_play.SCHEMA, "status": "complete", "rom": {"sha256": "rom"},
                          "start": start, "sram_export": export}
                receipt.write_text(json.dumps(parent))
                pin = campaign_play.sram_parent(save, record, "rom")
                child = {"rom": parent["rom"], "start": {"kind": "cold_boot_supplied_sram",
                                                         "sram": record, "prior_run": pin}}
                cache = {}
                self.assertEqual(sessions.provenance(child, cache), expected)
                receipt.write_text(json.dumps({**parent, "status": "running"}))
                self.assertEqual(sessions.provenance(child, cache), "unknown")
                self.assertIsNone(campaign_play.sram_parent(save, record, "rom"))
            receipt.write_text(json.dumps(parent))
            for changed in ({"bytes": 0}, {"sha256": "different"}, {"source": str(save.with_suffix(".copy"))}):
                self.assertIsNone(campaign_play.sram_parent(save, {**record, **changed}, "rom"))
            self.assertIsNone(campaign_play.sram_parent(save, record, "other ROM"))
            receipt.unlink()
            self.assertIsNone(campaign_play.sram_parent(save, record, "rom"))

    def test_location_change_skips_menu_and_doorway_frames(self):
        def frame(room, sub=0):
            return {"state": {"module": 7, "sub": sub, "indoors": 1, "room": room}}
        run = {"initial": frame(0x3B), "steps": [
            {"step": 1, "after": frame(0x5B, 1)}, {"step": 2, "after": frame(0x5B)},
            {"step": 3, "after": frame(0x5B, 3)}]}
        self.assertEqual(sessions.last_transition(run), {"from": sessions.location_label(run["initial"]),
                         "to": sessions.location_label(frame(0x5B)), "step": 2})
        self.assertIsNone(sessions.last_transition({**run, "steps": run["steps"][:1]}))

    def test_registered_name_and_recorded_changes_use_real_endpoints(self):
        state = {"module": 7, "sub": 0, "bright_q": 15, "indoors": 1, "room": 0x108, "area": 0,
                 "x": 100, "y": 200, "msg_sub": 0, "saved_world": 0}
        before = {"frame": 1, "timeline_frame": 50, "image": "a.png", "state": state,
                  "observer": {"resources": {"small_keys": 2}, "health": 12}}
        after = {"frame": 11, "timeline_frame": 60, "image": "b.png", "state": {**state, "y": 195},
                 "observer": {"resources": {"small_keys": 1}, "health": 8}}
        self.assertIn("Ranch House", sessions.location_label(before))
        inputs = {"button": "up", "hold_frames": 8, "release_frames": 2}
        motion = sessions.telemetry({"initial": before, "steps": [
            {"step": 1, "input": inputs, "before": before, "after": after}]})
        self.assertEqual(motion["metrics"]["position_delta"], 5)
        self.assertEqual(motion["moments"], [{"step": 1, "input": inputs,
            "before": {"frame": 50, "image": "a.png", "xy": [100, 200]},
            "after": {"frame": 60, "image": "b.png", "xy": [100, 195]},
            "changes": {"resources.small_keys": [2, 1], "health": [12, 8]}, "events": []}])


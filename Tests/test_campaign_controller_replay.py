"""The ordinary agent route can be continued using only fresh controller inputs."""
import hashlib
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Scripts/QA"))
from campaign_controller_replay import START_KIND, EpisodeClock, chain, require_fresh_inputs
from overworld_edges import OverworldEdgeRecorder


class FreshControllerTest(unittest.TestCase):
    def test_only_a_blank_root_and_hash_bound_children_can_continue(self):
        sha = "a" * 64
        def receipt(kind):
            return {"rom": {"sha256": sha}, "runtime_sha256": "runtime", "status": "complete",
                    "runtime_inputs": {"rom": {"sha256": sha}}, "start": {"kind": kind}}
        with tempfile.TemporaryDirectory() as tmp, patch(
                "campaign_controller_replay.load_run", side_effect=lambda p: json.loads(p.read_text())):
            parent, child = Path(tmp) / "first.json", Path(tmp) / "next.json"
            parent.write_text(json.dumps(receipt("cold_boot_blank_sram")))
            doc = receipt(START_KIND)
            raw = parent.read_bytes()
            doc["start"]["prior_run"] = {"source": str(parent), "bytes": len(raw),
                                        "sha256": hashlib.sha256(raw).hexdigest()}
            child.write_text(json.dumps(doc))
            self.assertEqual([p for p, _ in chain(child, sha, "runtime")], [parent.resolve(), child.resolve()])
            parent.write_text(json.dumps(receipt("placed_lakesnes_fixture")))
            with self.assertRaisesRegex(ValueError, "parent receipt changed"):
                chain(child, sha, "runtime")
            for kind in ("placed_lakesnes_fixture", "resumed_lakesnes_checkpoint", "cold_boot_supplied_sram"):
                parent.write_text(json.dumps(receipt(kind)))
                with self.assertRaisesRegex(ValueError, "blank SRAM"):
                    chain(parent, sha, "runtime")
        for key in ("seed", "first_reload", "first_wram_write"):
            with self.assertRaisesRegex(ValueError, "unmodified"):
                require_fresh_inputs({"rom": {"sha256": sha}, key: {}}, sha)

    def test_edge_recorder_excludes_already_replayed_prefix_and_binds_new_controls(self):
        with tempfile.TemporaryDirectory() as tmp:
            native = SimpleNamespace(frames_run=2400, rom_sha256="b" * 64,
                                     frame_observer=None, input_evidence={},
                                     u16=lambda _: 0, screenshot_rgba=lambda: bytes(256 * 224 * 4))
            episode = EpisodeClock(native)
            recorder = OverworldEdgeRecorder(episode, Path(tmp) / "edges")
            for index, (area, sub) in enumerate(((51, 0), (35, 1), (35, 0)), 1):
                native.frames_run = 2400 + index
                native.u8 = {0x7E0010:9, 0x7E001B:0, 0x7E0011:sub, 0x7E008A:area, 0x7E0095:7}.__getitem__
                stats = SimpleNamespace(mosaic_size=1, mosaic_layers=1, tm=1, ts=0, brightness=15,
                                        forced_blank=0, lag_frame=0, nmi_sampled=1)
                native.frame_observer(native, stats, "UP")
            run = Path(tmp) / "run.json"
            run.write_text(json.dumps({"schema": "oracle.campaign-play.v1", "rom": {"sha256": native.rom_sha256},
                                       "initial": {"frame": 0}, "steps": [{"before":{"frame":0}, "after":{"frame":3},
                                       "input":{"button":"up", "hold_frames":3, "release_frames":0}}]}))
            recorder.close(run_path=run)
            self.assertIsNone(native.frame_observer)
            edge = json.loads((Path(tmp) / "edges/edges.json").read_text())["edges"][0]
            self.assertEqual((edge["from_area"], edge["to_area"], edge["end_frame"]), (51, 35, 3))

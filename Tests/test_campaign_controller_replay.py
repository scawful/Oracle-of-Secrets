"""The ordinary agent route can be continued using only fresh controller inputs."""
import hashlib
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Scripts/QA"))
from campaign_controller_replay import START_KIND, EpisodeClock, chain, require_fresh_inputs
from overworld_edges import OverworldEdgeRecorder


class FreshControllerTest(unittest.TestCase):
    def test_replay_stopped_by_tripwire_keeps_first_hit_in_failed_receipt(self):
        import campaign_play as play
        from tripwires import TripwireHit

        hit = TripwireHit("black_screen", 68797, "901 consecutive black frames")
        for first in (hit, None):
            with self.subTest(hit=bool(first)), tempfile.TemporaryDirectory() as tmp:
                out = Path(tmp)
                args = SimpleNamespace(mode="scripted", tripwires=True, rom=out / "test.sfc",
                                       lakesnes=None, sram=None, resume_from=True, _wall_deadline=None,
                                       export_checkpoint=False)
                args.rom.write_bytes(b"test")
                run = {"start": {}, "rom": {"sha256": "abc"}, "runtime_sha256": ""}
                native = MagicMock(rom_sha256="abc", frames_run=68797, input_evidence={})
                monitor = SimpleNamespace(first_hit=first, frames_checked=68797)
                with (patch.object(play.campaign_journal, "recover", return_value=run),
                      patch.object(play.campaign_journal, "write") as write,
                      patch.object(play, "LakeSnesRuntime", return_value=native),
                      patch("tripwires.make_monitor", return_value=monitor),
                      patch("campaign_controller_replay.bound_parent"),
                      patch("campaign_controller_replay.chain"),
                      patch("campaign_controller_replay.replay", side_effect=ValueError("pose diverged"))):
                    self.assertEqual(play.worker(args, out), 1)
                write.assert_called_with(out, run, "final")
                self.assertEqual(run["status"], "failed")
                self.assertEqual(run["stop_reason"], "tripwire:black_screen" if first else "error")
                self.assertEqual(run["hit"], first.to_dict() if first else None)
                self.assertEqual(run["frames_checked"], 68797)
                self.assertIn("pose diverged", run.get("secondary_error", run["error"]))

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

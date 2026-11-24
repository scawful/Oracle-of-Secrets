"""Campaign report contract for both runner modes and interrupted episodes."""

from __future__ import annotations

from contextlib import redirect_stderr
import io
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Scripts" / "QA"))
import campaign_report as report


class CampaignReportTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.episode = self.root / "Episode (new)"
        self.episode.mkdir()
        self.path = self.episode / "run.json"
        self.initial = self.capture("file select.png", 600, module=1)
        self.destination = self.capture("tail.png", 612, module=9, area=0x2F, crystals=0x10)
        self.step = {
            "step": 1, "action": "start", "cue": "I see [Tail Palace] | maybe\ncredits",
            "expectation": "I will finish the game.",
            "input": {"button": "start", "hold_frames": 4, "release_frames": 8},
            "before": {**self.initial, "screen_text": "FILE SELECT"}, "after": self.destination,
        }
        self.run = {
            "schema": report.SCHEMA, "status": "complete", "mode": "model_control",
            "model": "local-model", "perception": "ocr", "rom": self.source("oracle.sfc", "a"),
            "start": {"kind": "cold_boot_supplied_sram", "sram": self.source("99%-done.srm", "b"),
                      "warmup_frames": 600},
            "limits": {"max_frames": 1000}, "initial": self.initial, "steps": [self.step],
            "frames_run": 612, "decision_count": 1, "stop_reason": "decision_limit",
        }

    @staticmethod
    def source(name, pattern):
        return {"source": name, "sha256": pattern * 64, "bytes": 64}

    def capture(self, name, frame, **state):
        (self.episode / name).write_bytes(b"\x89PNG\r\n\x1a\n")
        return {"image": name, "frame": frame,
                "state": {**dict.fromkeys(report.STATE_FIELDS, 0), **state}}

    def write(self, run, filename="run.json"):
        path = self.episode / filename
        path.write_text(json.dumps(run), encoding="utf-8")
        return path

    def test_report_uses_actual_captures_and_keeps_model_claims_in_their_column(self):
        self.write(self.run)
        export_dir = self.root / "report"
        export_dir.mkdir()
        out = export_dir / "review.md"
        self.assertEqual(report.main([str(self.path), "--out", str(out)]), 0)
        markdown = out.read_text()
        self.assertIn("| File select | [Episode 1, frame 600]", markdown)
        self.assertIn("| Regional peacetime | [Episode 1, frame 612]", markdown)
        self.assertIn("| Ending credits | Unvisited in captured evidence |", markdown)
        self.assertIn("Tail Palace (peacetime condition met)", markdown)
        self.assertIn("Player cue and expectation | Measured result", markdown)
        self.assertIn(r"I see \[Tail Palace\] \| maybe credits · I will finish the game.", markdown)
        self.assertIn("../Episode%20%28new%29/file%20select.png", markdown)
        self.assertIn("Cold boot with supplied SRAM `" + "b" * 64 + "`", markdown)
        self.assertNotIn("99%-done", markdown)

    def test_separate_rom_group_and_interrupted_outcome(self):
        self.write(self.run)
        timed_out = {**self.run, "status": "timed_out", "rom": self.source("oracle.sfc", "c"),
                     "mode": "scripted_control", "stop_reason": "wall_timeout",
                     "steps": [{**self.step, "before": self.initial, "after": None}]}
        other = self.write(timed_out, "other.json")
        episodes = [(path, report.load_run(path)) for path in (self.path, other)]
        markdown = report.render_report(episodes, self.root)
        second_rom = markdown.split("## ROM `" + "c" * 64)[1]
        self.assertIn("### Episode 2", second_rom)
        self.assertIn("Runner status **timed_out** (wall\\_timeout)", second_rom)
        self.assertIn("No outcome capture", second_rom)
        self.assertIn("| Regional peacetime | Unvisited in captured evidence |", second_rom)

    def test_same_rom_keeps_episodes_separate_and_peacetime_needs_crystal_bits(self):
        self.write(self.run)
        late_location = self.capture("before-crystal.png", 600, module=9, area=0x2F)
        second_run = {**self.run, "initial": late_location, "steps": [], "frames_run": 600,
                      "decision_count": 0, "mode": "scripted_control"}
        other = self.write(second_run, "same-rom.json")
        episodes = [(path, report.load_run(path)) for path in (self.path, other)]
        markdown = report.render_report(episodes, self.root)
        self.assertEqual(markdown.count("## ROM"), 1)
        self.assertIn("### Episode 1", markdown)
        self.assertIn("### Episode 2", markdown)
        row = next(line for line in markdown.splitlines() if line.startswith("| Regional peacetime"))
        self.assertIn("Episode 1, frame 612", row)
        self.assertNotIn("Episode 2", row)

    def test_rejects_bad_continuity_and_missing_screenshot(self):
        self.step["before"] = {**self.initial, "frame": 601}
        self.write(self.run)
        with self.assertRaisesRegex(ValueError, "continuity"):
            report.load_run(self.path)
        self.step["before"] = self.initial
        self.destination["image"] = "missing.png"
        self.write(self.run)
        stderr = io.StringIO()
        with redirect_stderr(stderr), self.assertRaises(SystemExit) as raised:
            report.main([str(self.path)])
        self.assertEqual(raised.exception.code, 1)
        self.assertIn("missing.png", stderr.getvalue())

    def test_preboot_failure_has_no_coverage(self):
        failed = {**self.run, "initial": None, "steps": [], "frames_run": 0, "decision_count": 0,
                  "status": "failed", "stop_reason": "worker_exit", "error": "Worker failed"}
        self.write(failed)
        markdown = report.render_report([(self.path, report.load_run(self.path))], self.root)
        self.assertIn("Runner error · Worker failed", markdown)
        self.assertEqual(markdown.count("Unvisited in captured evidence"), len(report.PHASES))


if __name__ == "__main__":
    unittest.main()

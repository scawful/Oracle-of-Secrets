"""Unit tests for Scripts/Farm/mm_vlm_multiscout.py (no SSH or live GPU required)."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[1]


def load_mod():
    spec = importlib.util.spec_from_file_location(
        "mm_vlm_multiscout", REPO / "Scripts/Farm/mm_vlm_multiscout.py"
    )
    mod = importlib.util.module_from_spec(spec)
    sys.modules["mm_vlm_multiscout"] = mod
    spec.loader.exec_module(mod)
    return mod


class MultiScoutUnitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mod = load_mod()

    def test_parse_scout_spec_variants(self):
        s1 = self.mod.parse_scout_spec("intro")
        self.assertEqual((s1.name, s1.sram, s1.mode, s1.objective), ("intro", None, "model", None))

        s2 = self.mod.parse_scout_spec("d2:/tmp/d2.srm:model:")
        self.assertEqual((s2.name, s2.sram, s2.mode, s2.objective), ("d2", "/tmp/d2.srm", "model", None))

        s3 = self.mod.parse_scout_spec("ft::first-time:Exit house: fast")
        self.assertEqual(
            (s3.name, s3.sram, s3.mode, s3.objective),
            ("ft", None, "first-time", "Exit house: fast"),
        )

        with self.assertRaises(ValueError):
            self.mod.parse_scout_spec("bad::model:objective not allowed in model mode")

        with self.assertRaises(ValueError):
            self.mod.parse_scout_spec("bad::unknown:")

    def test_run_multiscout_parallel_dispatch_and_judge(self):
        with tempfile.TemporaryDirectory(prefix="multiscout-test-") as tmp:
            root = Path(tmp)
            rom = root / "cand.sfc"
            rom.write_bytes(b"ROM")
            out_root = root / "out"
            calls = []

            def fake_run(cmd, capture_output=True, text=True, timeout=120):
                calls.append(cmd)
                if str(self.mod.CAMPAIGN_PLAY) in cmd:
                    out_dir = Path(cmd[cmd.index("--out") + 1])
                    out_dir.mkdir(parents=True, exist_ok=True)
                    (out_dir / "run.json").write_text(json.dumps({
                        "status": "complete",
                        "stop_reason": "decision_limit",
                        "distinct_pictures": 5,
                        "steps": [{"after": {"frame": 120}}, {"after": {"frame": 240}}],
                    }))
                elif str(self.mod.CAMPAIGN_JUDGE) in cmd:
                    out_md = Path(cmd[cmd.index("--out") + 1])
                    out_md.write_text("# Judge OK\n")
                return subprocess.CompletedProcess(cmd, 0, "", "")

            specs = [
                self.mod.parse_scout_spec("s1"),
                self.mod.parse_scout_spec("s2::first-time:Explore village"),
            ]
            with (
                patch.object(self.mod, "wait_for_vlm", return_value={"data": [{"id": "qwen3-vl-8b-instruct"}]}),
                patch.object(self.mod.subprocess, "run", side_effect=fake_run),
            ):
                summary = self.mod.run_multiscout(
                    specs,
                    rom=rom,
                    out_root=out_root,
                    no_tunnel=True,
                    decisions=2,
                    judge=True,
                )

            self.assertEqual(summary["scouts_ok"], 2)
            self.assertEqual(summary["total_decisions"], 4)
            self.assertEqual(summary["judges_ok"], 2)
            self.assertTrue((out_root / "multiscout_summary.json").is_file())
            self.assertEqual(len(calls), 4)


if __name__ == "__main__":
    unittest.main()

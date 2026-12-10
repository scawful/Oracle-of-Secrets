"""Verification for chained campaign receipts and owned process cleanup."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import struct
import subprocess
import tempfile
import textwrap
import time
import unittest
from unittest.mock import patch

import sys as _sys
from pathlib import Path as _Path
_REPO_ROOT = str(_Path(__file__).resolve().parents[1])
if _REPO_ROOT not in _sys.path:
    _sys.path.insert(0, _REPO_ROOT)  # allow `python3 Tests/<file>.py` as well as -m unittest
from Scripts.QA import campaign_series as series


class CampaignSeriesTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.out = self.root / "series"
        context = patch.dict(os.environ, OOS_NATIVE_SESSIONS_DIR=str(self.root / "sessions"))
        context.start()
        self.addCleanup(context.stop)

    def args(self, *extra):
        return series.parse_args([
            "--rom", str(self.root / "source.sfc"),
            "--out", str(self.out),
            "--endpoint", "http://127.0.0.1:1234/v1",
            "--model", "local-vision",
            *extra,
        ])

    def read(self, receipt):
        return json.loads(receipt.read_text(encoding="utf-8"))

    def test_resume_bookmark_binds_earned_and_fixture_artifacts(self):
        self.args()  # Load the parser's sibling modules before mocking runtime discovery.
        path = self.root / "bookmark.json"
        rom = self.root / "source.sfc"
        rom.write_bytes(b"selected ROM")
        state = self.root / "checkpoint.lssf"
        state.write_bytes(struct.pack("<4sII", b"LSSF", 2, 24) + bytes(12))
        image = self.root / "initial.png"
        image.write_bytes(b"\x89PNG\r\n\x1a\nverified frame")
        receipt = self.root / "run.json"
        runtime = "a" * 64

        def artifact(file: Path, key="path"):
            raw = file.read_bytes()
            return {key: str(file), "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}

        checkpoint = {
            **artifact(state), "path": state.name, "version": 2, "format": "LakeSnes LSSF",
            "runtime_sha256": runtime, "timeline_frame": 0,
            "observation": {**artifact(image, "image"), "image": image.name},
        }
        run = {
            "schema": "oracle.campaign-play.v1", "status": "complete", "run_id": "test",
            "rom": artifact(rom, "source"), "checkpoint": checkpoint, "steps": [],
            "initial": {"timeline_frame": 0, "frame": 0, "image": image.name, "state": {}},
            "frames_run": 0, "player_history": [],
        }
        manifest = {
            "schema": "oracle.playtest-bookmark.v1", "engine": "LakeSnes", "frame": 0,
            "state": {**artifact(state), "format": "LakeSnes LSSF"}, "screenshot": artifact(image),
            "rom": run["rom"], "runtime_sha256": runtime, "recording": str(receipt),
        }
        for source in ("cold_boot_blank_sram", "placed_lakesnes_fixture"):
            with self.subTest(source=source):
                run["start"] = {"kind": source}
                receipt.write_text(json.dumps(run))
                manifest["receipt_sha256"] = artifact(receipt)["sha256"]
                with patch("Scripts.QA.lakesnes_gauntlet.find_lakesnes", return_value=self.root), \
                     patch("Scripts.QA.campaign_play.fingerprint_runtime", return_value=runtime):
                    path.write_text(json.dumps(manifest))
                    self.assertEqual(series.campaign_sessions.resolve_bookmark(path, rom), receipt)
                    with patch("sys.stderr"), self.assertRaises(SystemExit):
                        self.args("--resume-bookmark", str(path))
                    for field, value in (
                        ("rom", {**manifest["rom"], "sha256": "0" * 64}),
                        ("runtime_sha256", "0" * 64),
                        ("receipt_sha256", "0" * 64),
                        ("state", {**manifest["state"], "sha256": "0" * 64}),
                        ("screenshot", {**manifest["screenshot"], "path": str(self.root / "substitute.png")}),
                    ):
                        with self.subTest(mismatch=field), patch("sys.stderr"):
                            path.write_text(json.dumps({**manifest, field: value}))
                            with self.assertRaises((ValueError, OSError)):
                                series.campaign_sessions.resolve_bookmark(path, rom)

    def test_mesen_bookmark_fails_with_matching_engine_instruction(self):
        bookmark = self.root / "mss-bookmark.json"
        bookmark.write_text(json.dumps({"schema": "oracle.playtest-bookmark.v1", "engine": "mesen2-oos"}))
        for path in (bookmark, self.root / "state.mss"):
            with self.subTest(path=path), patch("sys.stderr") as err, self.assertRaises(SystemExit):
                try:
                    self.args("--resume-bookmark", str(path))
                finally:
                    self.assertIn("requires a fresh file", "".join(x.args[0] for x in err.write.call_args_list))
        with patch("sys.stderr"), self.assertRaises(SystemExit):
            self.args("--resume-bookmark", str(bookmark), "--resume-from", str(self.root / "run.json"))

    def test_chains_receipts_without_resetting_player_history(self):
        with patch("sys.stderr"), self.assertRaises(SystemExit):
            self.args("--sram", str(self.root / "source.srm"))
        args = self.args("--warmup-frames", "1500")
        commands = []

        def play(command, log, deadline):
            commands.append(command)
            self.assertGreater(deadline - time.monotonic(), 0)
            episode = Path(command[command.index("--out") + 1])
            episode.mkdir()
            (episode / "run.json").write_text("{}")
            log.write_text("episode log")
            return 0

        with (patch.object(series, "_run_play", side_effect=play),
              patch.object(series.campaign_report, "load_run", return_value={
                  "status": "complete", "decision_count": 2, "checkpoint": {"path": "checkpoint.lssf"},
              }),
              patch.object(series.campaign_report, "render_report", return_value="# Coverage\n") as report):
            receipt = self.read(series.run_series(args))

        self.assertEqual(receipt["status"], "complete")
        session = self.read(self.root / "sessions" / (receipt["session_id"] + ".json"))
        self.assertEqual((session["state"], session["lane"]), ("done", "lakesnes"))
        self.assertEqual(session["recording"]["path"], str(self.out / "series.json"))
        self.assertNotIn("--resume-from", commands[0])
        self.assertNotIn("--sram", commands[0])
        self.assertEqual(commands[0][commands[0].index("--warmup-frames") + 1], "1500")
        for number, command in enumerate(commands, 1):
            self.assertNotIn("--export-checkpoint", command)
            self.assertIn("--export-sram", command)
            self.assertNotIn("--fresh-memory", command)
            if number > 1:
                self.assertNotIn("--sram", command)
                self.assertNotIn("--warmup-frames", command)
                self.assertEqual(command[command.index("--resume-from") + 1],
                                 str(self.out / f"episode-{number - 1:03d}/run.json"))
        self.assertEqual(len(commands), 3)
        self.assertEqual(len(report.call_args.args[0]), 3)
        self.assertEqual((self.out / "coverage.md").read_text(), "# Coverage\n")

    def test_newest_cooperative_checkpoint_is_used_for_the_next_episode(self):
        commands = []

        def play(command, log, deadline):
            commands.append(command)
            out = Path(command[command.index("--out") + 1])
            out.mkdir()
            (out / "run.json").write_text("{}")
            return 0 if len(commands) == 1 else 17

        with (patch.object(series, "_run_play", side_effect=play),
              patch.object(series.campaign_report, "load_run", return_value={
                  "status": "complete", "decision_count": 2,
                  "stop_reason": "wall_budget_checkpoint", "checkpoint": {"path": "checkpoint.lssf"},
              }),
              patch.object(series.campaign_report, "render_report", return_value="# Coverage\n")):
            result = self.read(series.run_series(self.args("--episodes", "2")))
        self.assertEqual(result["resume_receipt"], "episode-001/run.json")
        self.assertEqual(result["episodes"][0]["stop_reason"], "wall_budget_checkpoint")
        self.assertIn(str(self.out / "episode-001/run.json"), commands[1])

    def test_stops_at_first_failing_episode_and_records_returncode(self):
        args = self.args("--resume-from", str(self.root / "prior/run.json"), "--fresh-memory")
        with patch.object(series, "_run_play", return_value=17) as play:
            receipt = self.read(series.run_series(args))
        self.assertEqual(receipt["stop_reason"], "episode_exit")
        self.assertEqual(receipt["episodes"][0]["returncode"], 17)
        self.assertIn(str(self.root / "prior/run.json"), play.call_args.args[0])
        self.assertIn("--fresh-memory", play.call_args.args[0])
        self.assertEqual(play.call_count, 1)
        with self.assertRaises(FileExistsError):
            series.run_series(args)

    def test_drains_real_group_after_child_exit_or_wall_timeout(self):
        fixture = self.root / "play.py"
        marker = self.root / "descendant.pid"
        fixture.write_text(textwrap.dedent(f"""
            import os, pathlib, subprocess, sys, time
            assert os.environ["OOS_CAMPAIGN_SERIES_PGID"] == str(os.getpgrp()) == str(os.getpid())
            child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
            pathlib.Path({str(marker)!r}).write_text(str(child.pid))
            if sys.argv[1] == "timeout":
                time.sleep(30)
            raise SystemExit(17)
        """))
        for mode in ("failure", "timeout"):
            with self.subTest(mode=mode), patch.object(series, "PLAY", fixture):
                deadline = time.monotonic() + (2 if mode == "timeout" else 5)
                if mode == "timeout":
                    with self.assertRaises(subprocess.TimeoutExpired):
                        series._run_play([mode], self.root / "timeout.log", deadline)
                else:
                    self.assertEqual(series._run_play([mode], self.root / "failure.log", deadline), 17)
                pid = int(marker.read_text())
                status = subprocess.run(["/bin/ps", "-p", str(pid), "-o", "stat="],
                                        capture_output=True, text=True).stdout.strip()
                self.assertTrue(not status or status.startswith("Z"), (pid, status))

    def test_timeout_retains_partial_receipt_and_stops_the_series(self):
        args = self.args("--timeout", "2")

        def play(command, log, deadline):
            episode = Path(command[command.index("--out") + 1])
            episode.mkdir()
            (episode / "run.json").write_text("{}")
            raise subprocess.TimeoutExpired("campaign episode", 1)

        with (patch.object(series, "_run_play", side_effect=play) as launch,
              patch.object(series.campaign_report, "load_run", return_value={
                  "status": "running", "decision_count": 1,
              }),
              patch.object(series.campaign_report, "render_report", return_value="# Coverage\n")):
            receipt = self.read(series.run_series(args))
        self.assertEqual(receipt["status"], "timed_out")
        self.assertEqual(receipt["episodes"][0]["receipt"], "episode-001/run.json")
        self.assertEqual(launch.call_count, 1)

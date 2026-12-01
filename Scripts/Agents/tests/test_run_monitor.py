"""Unit tests for Lane T3: walk_progress.py, run_monitor.py, and swarm_health.py stall rules."""
from __future__ import annotations

import datetime as dt
import importlib.util
import json
import os
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest import mock
import zlib

REPO = Path(__file__).resolve().parents[3]
AGENTS_DIR = REPO / "Scripts" / "Agents"


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, AGENTS_DIR / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


wp = _load("walk_progress")
rm = _load("run_monitor")
sh = _load("swarm_health")


def _make_tiny_png(path: Path) -> Path:
    """Write a valid 2x2 RGBA PNG without requiring Pillow."""
    def _chunk(tag: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(tag + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", 2, 2, 8, 6, 0, 0, 0)
    raw = b"\x00" + (b"\x20\x80\xff\xff" * 2) + b"\x00" + (b"\xff\x40\x20\xff" * 2)
    png = b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", zlib.compress(raw)) + _chunk(b"IEND", b"")
    path.write_bytes(png)
    return path


class WalkProgressTests(unittest.TestCase):
    def test_reporter_throttling_and_triggers(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            run_dir = Path(td)
            frame = _make_tiny_png(run_dir / "frame0.png")
            clock_val = [100.0]

            rep = wp.WalkProgressReporter(
                run_dir,
                owner="t3-test",
                lane="lakesnes",
                rom_sha="c9007e50deadbeef",
                session_id="t3-test_walk_20261201-120000-aaaa",
                provenance="natural",
                min_interval_s=10.0,
                notify_native_session=False,
                clock=lambda: clock_val[0],
            )

            # First call always emits
            r1 = rep.maybe_report(
                room=0xDB, x=120, y=140, ee=0, module=0x07, hp=40, max_hp=40,
                step_label="enter $DB", last_frame_path=frame,
            )
            self.assertIsNotNone(r1)
            self.assertEqual(r1["schema"], "oos.walk_progress.v1")
            self.assertEqual(r1["room"], 0xDB)
            self.assertEqual(r1["room_hex"], "0xDB")
            self.assertEqual(r1["ee"], 0)
            self.assertEqual(r1["hp"], 40)
            self.assertEqual(r1["provenance"], "natural")

            # 3s later, same room, alive -> throttled
            clock_val[0] = 103.0
            self.assertIsNone(
                rep.maybe_report(room=0xDB, x=125, y=140, ee=0, module=0x07, hp=32, max_hp=40, step_label="walk")
            )

            # 1s later, room changes -> emits immediately as room_change
            clock_val[0] = 104.0
            r2 = rep.maybe_report(room=0xBE, x=64, y=200, ee=1, module=0x07, hp=32, max_hp=40, step_label="enter $BE")
            self.assertIsNotNone(r2)
            self.assertEqual(r2["event"], "room_change")
            self.assertEqual(r2["ee"], 1)

            # 1s later, HP hits 0 -> emits immediately as death
            clock_val[0] = 105.0
            r3 = rep.maybe_report(room=0xBE, x=64, y=200, ee=1, module=0x07, hp=0, max_hp=40, step_label="died")
            self.assertIsNotNone(r3)
            self.assertEqual(r3["event"], "death")

            # 1s later, tripwire hit -> emits immediately as tripwire
            clock_val[0] = 106.0
            r4 = rep.maybe_report(
                room=0xBE, x=64, y=200, ee=1, module=0x00, hp=0, max_hp=40,
                step_label="reset", tripwire="module_zero",
            )
            self.assertIsNotNone(r4)
            self.assertEqual(r4["event"], "tripwire")
            self.assertEqual(r4["tripwire"], "module_zero")

            # 10s later -> heartbeat
            clock_val[0] = 116.5
            r5 = rep.maybe_report(room=0xBE, x=64, y=200, ee=1, module=0x07, hp=24, max_hp=40, step_label="alive")
            self.assertIsNotNone(r5)
            self.assertEqual(r5["event"], "heartbeat")

            lines = [json.loads(line) for line in (run_dir / "progress.jsonl").read_text(encoding="utf-8").splitlines()]
            self.assertEqual(len(lines), 5)
            self.assertEqual([x["event"] for x in lines], ["step", "room_change", "death", "tripwire", "heartbeat"])

    def test_native_session_progress_called_when_env_present_and_cli_hex(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            run_dir = Path(td)
            fake_env = {
                "OOS_NATIVE_SESSION_REGISTRY": str(run_dir / "owned_pids.jsonl"),
                "OOS_NATIVE_SESSION_RECORD_ID": "t3_walk_20261201-120000-1111",
                "OOS_NATIVE_SESSION_LANE": "lakesnes",
                "OOS_NATIVE_SESSION_RUN_DIR": str(run_dir),
            }
            with mock.patch.dict(os.environ, fake_env, clear=False):
                with mock.patch.object(wp.subprocess, "run", return_value=mock.Mock(returncode=0)) as mock_run:
                    rc = wp.main([
                        "--owner", "t3-cli",
                        "--room", "$CE",
                        "--x", "0x80",
                        "--y", "160",
                        "--ee", "1",
                        "--module", "$07",
                        "--hp", "24",
                        "--max-hp", "40",
                        "--step", "opened chest",
                        "--provenance", "natural",
                    ])
                    self.assertEqual(rc, 0)
                    self.assertEqual(mock_run.call_count, 1)
                    cmd = mock_run.call_args[0][0]
                    self.assertIn("progress", cmd)
                    self.assertIn("--step", cmd)
                    step_val = cmd[cmd.index("--step") + 1]
                    self.assertIn("room=$CE", step_val)
                    self.assertIn("hp=24/40", step_val)
                    self.assertIn("opened chest", step_val)

            rows = [json.loads(l) for l in (run_dir / "progress.jsonl").read_text(encoding="utf-8").splitlines()]
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["room"], 0xCE)
            self.assertEqual(rows[0]["x"], 0x80)
            self.assertEqual(rows[0]["lane"], "lakesnes")


class RunMonitorTests(unittest.TestCase):
    def test_fast_mtime_indexed_scan_skips_old_files(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            sdir = Path(td) / "sessions"
            sdir.mkdir()
            now = dt.datetime(2026, 12, 1, 17, 0, 0, tzinfo=dt.timezone.utc)
            now_ts = now.timestamp()
            old_ts = now_ts - 48 * 3600

            # Create 400 old files (deliberately invalid JSON to prove they are never parsed!)
            for i in range(400):
                p = sdir / f"old_{i:04d}.json"
                p.write_text("{not valid json", encoding="utf-8")
                os.utime(p, (old_ts, old_ts))

            # Create 2 recent files
            for lane, sid in (("lakesnes", "s_lake"), ("mesen", "s_mesen")):
                p = sdir / f"{sid}.json"
                p.write_text(
                    json.dumps({
                        "id": sid,
                        "owner": f"owner-{lane}",
                        "purpose": f"test {lane}",
                        "lane": lane,
                        "state": "done",
                        "started_at": "2026-12-01T16:50:00+00:00",
                        "ended_at": "2026-12-01T16:51:00+00:00",
                    }),
                    encoding="utf-8",
                )
                os.utime(p, (now_ts - 30, now_ts - 30))

            data = rm.collect_monitor_data(sessions_dir=sdir, hours=24.0, now=now)
            self.assertEqual(data["total_session_files"], 402)
            self.assertEqual(data["parsed_session_files"], 2)
            self.assertIn("lakesnes", data["lane_totals"])
            self.assertIn("mesen", data["lane_totals"])

    def test_active_run_timeline_lane_totals_html_and_route(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            sdir = root / "sessions"
            sdir.mkdir()
            run_dir = root / "run_lake"
            run_dir.mkdir()
            frame = _make_tiny_png(run_dir / "frame_be.png")
            now = dt.datetime(2026, 12, 1, 17, 0, 0, tzinfo=dt.timezone.utc)
            now_ts = now.timestamp()

            # 1. Active lakesnes walk with progress.jsonl (2 rooms, 1 death, 1 tripwire, frame)
            sid_lake = "walker_d5_20261201-115500-1234"
            log_lake = run_dir / "session.log"
            log_lake.write_text(
                f"2026-12-01T16:58:00+00:00 [{sid_lake}] start: owner walker\n"
                f"2026-12-01T16:58:02+00:00 [{sid_lake}] lakesnes lock acquired\n",
                encoding="utf-8",
            )
            wp.emit_progress(
                run_dir, owner="walker", lane="lakesnes", session_id=sid_lake, rom_sha="abc123",
                room=0xDB, x=100, y=100, ee=0, module=0x07, hp=40, max_hp=40,
                step_label="enter $DB", provenance="natural", ts="2026-12-01T16:58:10+00:00",
                notify_native_session=False,
            )
            wp.emit_progress(
                run_dir, owner="walker", lane="lakesnes", session_id=sid_lake, rom_sha="abc123",
                room=0xBE, x=80, y=120, ee=0, module=0x07, hp=0, max_hp=40,
                step_label="fell in pit", event="death", provenance="natural",
                ts="2026-12-01T16:59:10+00:00", notify_native_session=False,
            )
            wp.emit_progress(
                run_dir, owner="walker", lane="lakesnes", session_id=sid_lake, rom_sha="abc123",
                room=0xBE, x=80, y=120, ee=0, module=0x07, hp=24, max_hp=40,
                step_label="recovered", tripwire="hp_drop", last_frame_path=frame,
                provenance="natural", ts="2026-12-01T16:59:45+00:00", notify_native_session=False,
            )
            p_lake = sdir / f"{sid_lake}.json"
            p_lake.write_text(json.dumps({
                "id": sid_lake,
                "owner": "walker",
                "purpose": "D5 walk",
                "lane": "lakesnes",
                "host": "test-host",
                "pid": os.getpid(),
                "run_dir": str(run_dir),
                "log": str(log_lake),
                "started_at": "2026-12-01T16:58:00+00:00",
                "state": "running",
            }), encoding="utf-8")
            os.utime(p_lake, (now_ts - 10, now_ts - 10))

            # 2. Finished mesen run that waited 5m in queue and ran 1m
            run_mesen = root / "run_mesen"
            run_mesen.mkdir()
            sid_mesen = "mesen_proof_20261201-114000-5678"
            log_mesen = run_mesen / "session.log"
            log_mesen.write_text(
                f"2026-12-01T16:40:00+00:00 [{sid_mesen}] start: owner proof\n"
                f"2026-12-01T16:45:00+00:00 [{sid_mesen}] mesen lock acquired\n",
                encoding="utf-8",
            )
            p_mesen = sdir / f"{sid_mesen}.json"
            p_mesen.write_text(json.dumps({
                "id": sid_mesen,
                "owner": "proof",
                "purpose": "Mesen proof",
                "lane": "mesen",
                "run_dir": str(run_mesen),
                "log": str(log_mesen),
                "started_at": "2026-12-01T16:40:00+00:00",
                "ended_at": "2026-12-01T16:46:00+00:00",
                "state": "done",
                "exit_code": 0,
            }), encoding="utf-8")
            os.utime(p_mesen, (now_ts - 60, now_ts - 60))

            data = rm.collect_monitor_data(
                sessions_dir=sdir, hours=24.0, now=now, pid_alive_fn=lambda _pid: True
            )
            self.assertEqual(data["active_count"], 1)
            active = data["active_runs"][0]
            self.assertEqual(active["current_room"], "$BE")
            self.assertEqual(active["hp"], 24)
            self.assertEqual(active["max_hp"], 40)
            self.assertEqual(active["death_count"], 1)
            self.assertEqual(active["last_tripwire"], "hp_drop")
            self.assertEqual(active["queue_wait_s"], 2.0)
            self.assertEqual(active["run_time_s"], 118.0)
            self.assertEqual(len(active["timeline"]), 2)
            self.assertEqual(active["timeline"][0]["location"], "$DB")
            self.assertEqual(active["timeline"][0]["duration_s"], 60.0)
            self.assertEqual(active["timeline"][1]["location"], "$BE")
            self.assertEqual(active["timeline"][1]["deaths"], 1)

            self.assertEqual(data["lane_totals"]["mesen"]["total_queue_wait_s"], 300.0)
            self.assertEqual(data["lane_totals"]["mesen"]["total_run_time_s"], 60.0)
            self.assertEqual(data["lane_totals"]["lakesnes"]["total_queue_wait_s"], 2.0)

            page = rm.render_html(data, embed_thumbnails=True)
            self.assertIn("$BE", page)
            self.assertIn("24/40", page)
            self.assertIn("data:image/png;base64,", page)
            self.assertIn("hp_drop", page)
            self.assertIn("lakesnes", page)
            self.assertIn("mesen", page)

            # Route helper check
            res_html = rm.handle_http_request("/run-monitor", sessions_dir=sdir)
            self.assertIsNotNone(res_html)
            self.assertEqual(res_html[0], 200)
            self.assertIn("text/html", res_html[1])
            res_json = rm.handle_http_request("/api/run-monitor", sessions_dir=sdir)
            self.assertIsNotNone(res_json)
            self.assertEqual(res_json[0], 200)
            self.assertEqual(json.loads(res_json[2].decode("utf-8"))["schema"], "oos.run_monitor.v1")
            self.assertIsNone(rm.handle_http_request("/api/review-items", sessions_dir=sdir))


class SwarmHealthStallRulesTests(unittest.TestCase):
    def test_stall_rules_no_progress_deaths_and_queue_wait(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            sdir = root / "sessions"
            sdir.mkdir()
            now = dt.datetime(2026, 12, 1, 17, 0, 0, tzinfo=dt.timezone.utc)
            now_ts = now.timestamp()

            # 1. Running session with no progress for 180s (>120s) AND 2 deaths (>=2)
            r1_dir = root / "r1"
            r1_dir.mkdir()
            sid1 = "stalled_walker_20261201-115000-aaaa"
            wp.emit_progress(
                r1_dir, owner="stalled", lane="lakesnes", session_id=sid1,
                room=0xCF, hp=0, max_hp=40, step_label="death 1",
                ts="2026-12-01T16:55:00+00:00", notify_native_session=False,
            )
            wp.emit_progress(
                r1_dir, owner="stalled", lane="lakesnes", session_id=sid1,
                room=0xCF, hp=24, max_hp=40, step_label="respawn",
                ts="2026-12-01T16:56:00+00:00", notify_native_session=False,
            )
            wp.emit_progress(
                r1_dir, owner="stalled", lane="lakesnes", session_id=sid1,
                room=0xCF, hp=0, max_hp=40, step_label="death 2",
                ts="2026-12-01T16:57:00+00:00", notify_native_session=False,
            )
            p1 = sdir / f"{sid1}.json"
            p1.write_text(json.dumps({
                "id": sid1,
                "owner": "stalled",
                "purpose": "D5 CF",
                "lane": "lakesnes",
                "pid": os.getpid(),
                "run_dir": str(r1_dir),
                "started_at": "2026-12-01T16:54:00+00:00",
                "state": "running",
            }), encoding="utf-8")
            os.utime(p1, (now_ts - 180, now_ts - 180))

            # 2. Waiting session queued for 12 min (>10 min = 600s)
            sid2 = "queued_mesen_20261201-114800-bbbb"
            p2 = sdir / f"{sid2}.json"
            p2.write_text(json.dumps({
                "id": sid2,
                "owner": "queued-agent",
                "purpose": "Mesen queue test",
                "lane": "mesen",
                "pid": os.getpid(),
                "started_at": "2026-12-01T16:48:00+00:00",
                "state": "waiting",
            }), encoding="utf-8")
            os.utime(p2, (now_ts - 720, now_ts - 720))

            # 3. Healthy active session (progress 15s ago, 1 death)
            r3_dir = root / "r3"
            r3_dir.mkdir()
            sid3 = "healthy_walker_20261201-115900-cccc"
            wp.emit_progress(
                r3_dir, owner="healthy", lane="lakesnes", session_id=sid3,
                room=0xDC, hp=0, max_hp=40, step_label="one death ok",
                ts="2026-12-01T16:59:30+00:00", notify_native_session=False,
            )
            wp.emit_progress(
                r3_dir, owner="healthy", lane="lakesnes", session_id=sid3,
                room=0xDC, hp=32, max_hp=40, step_label="moving",
                ts="2026-12-01T16:59:45+00:00", notify_native_session=False,
            )
            p3 = sdir / f"{sid3}.json"
            p3.write_text(json.dumps({
                "id": sid3,
                "owner": "healthy",
                "purpose": "Healthy walk",
                "lane": "lakesnes",
                "pid": os.getpid(),
                "run_dir": str(r3_dir),
                "started_at": "2026-12-01T16:59:00+00:00",
                "state": "running",
            }), encoding="utf-8")
            os.utime(p3, (now_ts - 15, now_ts - 15))

            rs = sh.collect_run_stalls(
                sessions_dir=sdir, now=now, pid_alive_fn=lambda _pid: True
            )
            self.assertTrue(rs["available"])
            self.assertEqual(rs["active_runs"], 3)
            self.assertEqual(len(rs["no_progress_stalls"]), 1)
            self.assertEqual(rs["no_progress_stalls"][0]["id"], sid1)
            self.assertEqual(len(rs["repeated_deaths"]), 1)
            self.assertEqual(rs["repeated_deaths"][0]["death_count"], 2)
            self.assertEqual(len(rs["long_queue_waits"]), 1)
            self.assertEqual(rs["long_queue_waits"][0]["id"], sid2)
            self.assertEqual(len(rs["warnings"]), 3)

            # Verify integration into collect_swarm_health + render_text
            fake_repo = root / "no-repo"
            bundle = root / "Bundle.yazeproj"
            bundle.mkdir()
            (bundle / "rom").write_bytes(b"ROM")
            snap = sh.collect_swarm_health(
                oos_repo=fake_repo,
                yaze_repo=fake_repo,
                bundle_dir=bundle,
                leases_file=root / "none.json",
                build_mode_file=root / "none_mode",
                runway_state_file=root / "none_runway.json",
                codex_sessions_dir=root / "codex",
                brain_dir=root / "brain",
                native_sessions_dir=sdir,
                now=now,
                ps_output="",
                run_stalls=rs,
            )
            self.assertFalse(snap["healthy"])
            self.assertTrue(any("no progress for 180s" in w for w in snap["warnings"]))
            self.assertTrue(any("hit 0 HP 2 times" in w for w in snap["warnings"]))
            self.assertTrue(any("waited 720s in queue" in w for w in snap["warnings"]))
            rendered = sh.render_text(snap)
            self.assertIn("RunStalls: active=3 no_progress>120s=1 deaths>=2=1 queue_wait>600s=1", rendered)


if __name__ == "__main__":
    unittest.main()

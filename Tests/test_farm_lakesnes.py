"""Unit tests for --engine lakesnes mode in Scripts/Farm/farm.py and farm_host.py."""
from __future__ import annotations

import contextlib
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[1]


def load(name: str, path: Path, env: dict | None = None):
    old = dict(os.environ)
    os.environ.update(env or {})
    try:
        spec = importlib.util.spec_from_file_location(name, path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
    finally:
        os.environ.clear()
        os.environ.update(old)


class LakeSnesPoolIsolationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="farm-lakesnes-pool-")
        self.farm_dir = Path(self.tmp.name)
        self.host = load(
            "farm_host_ls_pool",
            REPO / "Scripts/Farm/farm_host.py",
            {"OOS_FARM_HOME": str(self.farm_dir)},
        )

    def tearDown(self):
        self.tmp.cleanup()

    def test_mesen_and_lakesnes_slot_pools_are_independent(self):
        m0, hm0 = self.host.take_slot(1, wait=0, engine="mesen")
        self.assertEqual(m0, 0)
        self.assertEqual(self.host.take_slot(1, wait=0, engine="mesen"), (None, None))

        # Filling mesen pool must not block lakesnes slots.
        l0, hl0 = self.host.take_slot(2, wait=0, engine="lakesnes")
        l1, hl1 = self.host.take_slot(2, wait=0, engine="lakesnes")
        self.assertEqual((l0, l1), (0, 1))
        self.assertEqual(self.host.take_slot(2, wait=0, engine="lakesnes"), (None, None))

        hm0.close()
        hl0.close()
        hl1.close()

    def test_status_reports_both_pools(self):
        (self.farm_dir / "host.json").write_text(json.dumps({
            "mesen": "/nonexistent/Mesen",
            "slots": 2,
            "lakesnes_slots": 4,
            "env": {},
        }))
        _, hl0 = self.host.take_slot(4, wait=0, engine="lakesnes")
        (self.farm_dir / "slots-lakesnes" / "slot-0.job").write_text(
            json.dumps({"id": "ls-job-1", "pid": os.getpid(), "since": "now", "engine": "lakesnes"})
        )
        try:
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = self.host.status(as_json=True)
            self.assertEqual(rc, 0)
            rep = json.loads(buf.getvalue())
            self.assertEqual(len(rep["slots"]), 2)
            self.assertEqual(len(rep["lakesnes_slots"]), 4)
            self.assertEqual(sum(s["busy"] for s in rep["slots"]), 0)
            self.assertEqual(sum(s["busy"] for s in rep["lakesnes_slots"]), 1)
            self.assertEqual(rep["lakesnes_slots"][0]["job"]["id"], "ls-job-1")

            human = io.StringIO()
            with contextlib.redirect_stdout(human):
                self.host.status(as_json=False)
            text = human.getvalue()
            self.assertIn("0/2 slots busy", text)
            self.assertIn("lakesnes 1/4 busy", text)
            self.assertIn("lakesnes slot 0: ls-job-1", text)
        finally:
            hl0.close()


class LakeSnesRunJobTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="farm-lakesnes-run-")
        self.root = Path(self.tmp.name)
        self.farm_dir = self.root / "farm"
        self.farm_dir.mkdir()
        (self.farm_dir / "host.json").write_text(json.dumps({
            "mesen": "/definitely/does/not/exist/Mesen",
            "slots": 1,
            "lakesnes_slots": 4,
            "lakesnes_dir": str(self.root / "fake-lakesnes"),
            "lakesnes_python": sys.executable,
            "env": {"TEST_BASE_ENV": "1"},
            "lakesnes_env": {"TEST_LS_ENV": "yes"},
        }))
        self.host = load(
            "farm_host_ls_run",
            REPO / "Scripts/Farm/farm_host.py",
            {"OOS_FARM_HOME": str(self.farm_dir)},
        )

    def tearDown(self):
        self.tmp.cleanup()

    def _stage_job(self, name: str, command: list[str], deadline_s: float = 30.0) -> Path:
        staging = self.root / f"staging-{name}"
        (staging / "inputs").mkdir(parents=True)
        (staging / "inputs" / "test.sfc").write_bytes(b"ROMDATA")
        (staging / "inputs" / "save.srm").write_bytes(b"SRMDATA")
        job = {
            "id": name,
            "engine": "lakesnes",
            "rom": "test.sfc",
            "battery": "save.srm",
            "command": command,
            "deadline_s": deadline_s,
            "priority": 0,
            "cached": {},
        }
        (staging / "job.json").write_text(json.dumps(job))
        return staging

    def test_lakesnes_job_skips_mesen_and_returns_outputs(self):
        script = (
            "import json, os, pathlib, sys; "
            "out = pathlib.Path(sys.argv[1]); "
            "payload = {"
            "'rom': sys.argv[2], "
            "'battery': sys.argv[3], "
            "'slot': sys.argv[4], "
            "'engine': os.environ.get('FARM_ENGINE'), "
            "'lakesnes_dir': os.environ.get('OOS_LAKESNES'), "
            "'base_env': os.environ.get('TEST_BASE_ENV'), "
            "'ls_env': os.environ.get('TEST_LS_ENV'), "
            "'rom_bytes': len(pathlib.Path(sys.argv[2]).read_bytes())"
            "}; "
            "(out / 'probe.json').write_text(json.dumps(payload))"
        )
        staging = self._stage_job(
            "ls-smoke-1",
            ["{lakesnes_python}", "-c", script, "{out}", "{rom}", "{battery}", "{slot}"],
        )
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = self.host.run_job(staging, wait=5)
        self.assertEqual(rc, 0)
        res = json.loads((staging / "result.json").read_text())
        self.assertEqual(res["state"], "done")
        self.assertEqual(res["engine"], "lakesnes")
        self.assertEqual(res["exit_code"], 0)
        self.assertFalse((staging / "mesen.log").exists())

        probe = json.loads((staging / "out" / "probe.json").read_text())
        self.assertEqual(probe["engine"], "lakesnes")
        self.assertEqual(probe["slot"], "0")
        self.assertEqual(probe["base_env"], "1")
        self.assertEqual(probe["ls_env"], "yes")
        self.assertEqual(probe["lakesnes_dir"], str(self.root / "fake-lakesnes"))
        self.assertEqual(probe["rom_bytes"], 7)
        self.assertTrue(probe["battery"].endswith("save.srm"))

    def test_lakesnes_deadline_kills_child_and_frees_slot(self):
        staging = self._stage_job(
            "ls-timeout-1",
            [sys.executable, "-c", "import time; time.sleep(30)"],
            deadline_s=0.6,
        )
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = self.host.run_job(staging, wait=5)
        self.assertEqual(rc, self.host.EXIT_DEADLINE)
        res = json.loads((staging / "result.json").read_text())
        self.assertEqual(res["state"], "deadline")
        self.assertEqual(res["reason"], "deadline")
        # Slot 0 must be released immediately after deadline teardown.
        slot, handle = self.host.take_slot(4, wait=0, engine="lakesnes")
        self.assertEqual(slot, 0)
        handle.close()


class LakeSnesDispatcherTests(unittest.TestCase):
    def setUp(self):
        self.farm = load("farm_ls_dispatch", REPO / "Scripts/Farm/farm.py")

    def test_default_mm_config_has_expanded_lakesnes_slots(self):
        self.assertGreaterEqual(self.farm.DEFAULT_HOSTS["mm"]["lakesnes_slots"], 20)
        self.assertEqual(self.farm.DEFAULT_HOSTS["mm"]["slots"], 8)

    def test_choose_host_uses_lakesnes_pool_separately(self):
        statuses = {
            "mm": {
                "slots": [{"slot": i, "busy": True} for i in range(8)],
                "lakesnes_slots": [{"slot": i, "busy": i < 2} for i in range(20)],
                "load": [1.0],
                "cpus": 24,
            },
            "eva-02": {
                "slots": [{"slot": i, "busy": False} for i in range(6)],
                "lakesnes_slots": [{"slot": i, "busy": i < 5} for i in range(6)],
                "load": [0.5],
                "cpus": 8,
            },
        }
        # Mesen prefers eva-02 (6 free vs 0 free); LakeSnes prefers mm (18 free vs 1 free).
        self.assertEqual(self.farm.choose_host(statuses, {}, {}, engine="mesen"), "eva-02")
        self.assertEqual(self.farm.choose_host(statuses, {}, {}, engine="lakesnes"), "mm")

    def test_run_staged_skips_live_puller_for_lakesnes(self):
        with tempfile.TemporaryDirectory() as tmp:
            os.environ["OOS_FARM_CACHE_MEMO"] = str(Path(tmp) / "memo")
            try:
                farm = load("farm_ls_puller", REPO / "Scripts/Farm/farm.py")
                local = Path(tmp) / "run"
                (local / "inputs").mkdir(parents=True)
                (local / "inputs" / "oos.sfc").write_bytes(b"rom")
                job = {"id": "j-ls", "engine": "lakesnes", "cached": {}, "deadline_s": 10}
                puller_started = []

                def fake_scp(src, dest, recursive=False, timeout=300):
                    if not dest.startswith("mm:"):
                        Path(dest).mkdir(parents=True)
                        (Path(dest) / "result.json").write_text(json.dumps({"state": "done", "exit_code": 0}))

                farm.scp = fake_scp
                farm.ssh = lambda *a, **k: subprocess.CompletedProcess([], 0, "", "")
                farm.ssh_windows = lambda *a, **k: None
                farm.LivePuller.start = lambda self: puller_started.append(True)
                h = {"ssh": "mm", "remote_staging": "s", "wsl_staging": "/s", "farm_home": "/f", "python": "p"}
                res = farm.run_once(h, job, local, 1, 1, lambda m: None, host="mm")
                self.assertEqual(res["state"], "done")
                self.assertEqual(puller_started, [])
            finally:
                os.environ.pop("OOS_FARM_CACHE_MEMO", None)

    def test_submit_records_lakesnes_engine_and_lane(self):
        with tempfile.TemporaryDirectory() as tmp:
            os.environ["OOS_NATIVE_SESSIONS_DIR"] = str(Path(tmp) / "records")
            try:
                farm = load("farm_ls_submit", REPO / "Scripts/Farm/farm.py")
                rom = Path(tmp) / "t.sfc"
                rom.write_bytes(b"rom")
                seen_job = {}
                seen_rec = {}

                def fake_run_once(h, job, local, attempt, wait, log, host=""):
                    seen_job.update(job)
                    seen_rec.update(farm.records.load(job["id"]))
                    return {"state": "done", "exit_code": 0, "slot": 3}

                farm.run_once = fake_run_once
                with patch.object(
                    farm.rom_guard.gameplay_cartridge,
                    "selected_cartridge",
                    return_value=(Path("t.sfc"), hashlib.sha256(b"rom").hexdigest()),
                ):
                    args = farm.main.__globals__["argparse"].Namespace(
                        command=["--", "python3", "-c", "print(1)"],
                        host="mm",
                        owner="unit",
                        purpose="ls-test",
                        rom=str(rom),
                        battery=None,
                        file=[],
                        deadline=60,
                        stall=30,
                        wait=1,
                        retries=0,
                        run_dir=str(Path(tmp) / "run"),
                        realtime=False,
                        priority=0,
                        engine="lakesnes",
                    )
                    out = io.StringIO()
                    with contextlib.redirect_stdout(out):
                        rc = farm.cmd_submit(args)
                self.assertEqual(rc, 0)
                self.assertEqual(seen_job["engine"], "lakesnes")
                self.assertEqual(seen_rec["lane"], "farm:mm:lakesnes")
                self.assertEqual(seen_rec["farm_engine"], "lakesnes")
            finally:
                os.environ.pop("OOS_NATIVE_SESSIONS_DIR", None)

    def test_scp_retries_transient_connection_closed(self):
        farm = load("farm_ls_scp_retry", REPO / "Scripts/Farm/farm.py")
        calls = []

        def fake_run(cmd, capture_output=True, text=True, timeout=300):
            calls.append(cmd)
            if len(calls) < 3:
                return subprocess.CompletedProcess(cmd, 1, "", "scp: Connection closed\n")
            return subprocess.CompletedProcess(cmd, 0, "", "")

        with patch.object(farm.subprocess, "run", side_effect=fake_run), patch.object(farm.time, "sleep"):
            farm.scp("/tmp/a", "mm:b", retries=4)
        self.assertEqual(len(calls), 3)


if __name__ == "__main__":
    unittest.main()

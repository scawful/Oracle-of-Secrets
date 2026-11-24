"""Session records, profile trim, stale-endpoint gc and the pinned agent runtime."""
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

REPO = Path(__file__).resolve().parents[1]
NATIVE = REPO / "Scripts/Agents/native_session.py"
RUNTIME = REPO / "Scripts/Mesen2/mesen2_agent_runtime.py"


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class SessionRecordTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="native-records-test-")
        root = Path(self.tmp.name)
        self.env = dict(
            os.environ,
            OOS_NATIVE_SESSIONS_DIR=str(root / "records"),
            OOS_NATIVE_SPECTATE="0",
            OOS_HEAVY_LOCK=str(root / "heavy.lock"),
            OOS_MESEN_LOCK=str(root / "mesen.lock"),
            OOS_HEAVY_LOCK_ARCHIVE=str(root / "archive"),
            OOS_BUILD_MODE_FILE=str(root / "build_mode"),
        )
        for key in ("OOS_NATIVE_SESSION_REGISTRY", "OOS_NATIVE_SESSION_INSTANCE", "OOS_NATIVE_SESSION_RUN_DIR"):
            self.env.pop(key, None)
        self.root = root

    def tearDown(self):
        self.tmp.cleanup()

    def run_session(self, code, purpose="unit run"):
        run_dir = self.root / "run"
        proc = subprocess.run(
            [sys.executable, str(NATIVE), "run", "--owner", "Test Agent", "--purpose", purpose,
             "--run-dir", str(run_dir), "--deadline", "30", "--wait", "5", "--",
             sys.executable, "-c", code],
            env=self.env, capture_output=True, text=True, timeout=60)
        recs = [json.loads(p.read_text()) for p in (self.root / "records").glob("*.json")]
        return proc, recs, run_dir

    def test_record_done_with_id_and_env(self):
        code = ("import os,pathlib;pathlib.Path(os.environ['OOS_NATIVE_SESSION_RUN_DIR'],'env.txt')"
                ".write_text(os.environ['OOS_NATIVE_SESSION_INSTANCE'])")
        proc, recs, run_dir = self.run_session(code)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(len(recs), 1)
        rec = recs[0]
        self.assertRegex(rec["id"], r"^test-agent_unit-run_\d{8}-\d{6}-[0-9a-f]{4}$")
        self.assertEqual(rec["state"], "done")
        self.assertEqual(rec["exit_code"], 0)
        self.assertTrue(rec["teardown"]["clean"])
        self.assertEqual((run_dir / "env.txt").read_text(), rec["id"])

    def test_record_failed_exit_code(self):
        proc, recs, _ = self.run_session("raise SystemExit(7)")
        self.assertEqual(proc.returncode, 7)
        self.assertEqual(recs[0]["state"], "failed")
        self.assertEqual(recs[0]["exit_code"], 7)

    def test_list_marks_dead_running_record_orphaned(self):
        env_records = self.root / "records"
        env_records.mkdir()
        (env_records / "a.b.20260101-000000-abcd.json").write_text(json.dumps({
            "id": "a.b.20260101-000000-abcd", "state": "running", "pid": 999999,
            "started_at": "2026-01-01T00:00:00+00:00", "mesens": []}))
        out = subprocess.run([sys.executable, str(NATIVE), "list", "--json"], env=self.env,
                             capture_output=True, text=True, check=True).stdout
        rows = json.loads(out)
        self.assertEqual(rows[0]["shown_state"], "orphaned")


class TrimAndGcTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="native-trim-test-")
        self.root = Path(self.tmp.name)
        os.environ["OOS_NATIVE_SESSIONS_DIR"] = str(self.root / "records")
        self.records = load("session_records_test", REPO / "Scripts/Agents/session_records.py")

    def tearDown(self):
        os.environ.pop("OOS_NATIVE_SESSIONS_DIR", None)
        self.tmp.cleanup()

    def test_trim_keeps_saves(self):
        home = self.root / "mesen-homes" / "x.y.20260101-000000-abcd-1"
        (home / "Saves").mkdir(parents=True)
        (home / "Saves" / "game.srm").write_bytes(b"s")
        (home / "settings.json").write_text("{}")
        (home / "MesenCore.dylib").write_bytes(b"x" * 100)
        (home / "MesenNesDB.txt").write_text("db")
        removed = self.records.trim_homes(self.root)
        self.assertEqual(removed, 102)
        self.assertTrue((home / "Saves" / "game.srm").exists())
        self.assertTrue((home / "settings.json").exists())
        self.assertFalse((home / "MesenCore.dylib").exists())

    def test_gc_removes_only_dead_endpoints(self):
        tmp = self.root / "tmp"
        tmp.mkdir()
        (tmp / "mesen2-dead.status").write_text(json.dumps({"pid": 999999}))
        (tmp / "mesen2-dead.sock").write_text("")
        (tmp / "mesen2-live.status").write_text(json.dumps({"pid": os.getpid()}))
        (tmp / "mesen2-oos-rc-play.status").write_text(json.dumps({"pid": 999999}))
        dry = self.records.gc(apply=False, tmp=tmp)
        self.assertEqual([Path(e["status"]).name for e in dry["stale_endpoints"]], ["mesen2-dead.status"])
        self.assertTrue((tmp / "mesen2-dead.status").exists())
        self.records.gc(apply=True, tmp=tmp)
        self.assertFalse((tmp / "mesen2-dead.status").exists())
        self.assertFalse((tmp / "mesen2-dead.sock").exists())
        self.assertTrue((tmp / "mesen2-live.status").exists())
        self.assertTrue((tmp / "mesen2-oos-rc-play.status").exists())

    def test_longest_id_fits_probes_rule(self):
        sid = self.records.new_session_id("x" * 40, "y" * 40) + "-12"
        self.assertRegex(sid, r"^[A-Za-z0-9_-]{1,64}$")

    def test_spectator_id_from_socket(self):
        self.assertEqual(self.records.spectator_id("/tmp/mesen2-a.b.20260101-000000-abcd-1.sock"),
                         "a.b.20260101-000000-abcd-1")


class RuntimePinTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="runtime-pin-test-")
        self.root = Path(self.tmp.name)
        self.env = dict(os.environ, OOS_MESEN_RUNTIMES=str(self.root / "runtimes"))

    def tearDown(self):
        self.tmp.cleanup()

    def fake_app(self, name, core):
        app = self.root / name / "Mesen2 OOS.app"
        macos = app / "Contents" / "MacOS"
        macos.mkdir(parents=True)
        (macos / "Mesen.dll").write_bytes(b"ui")
        (macos / "MesenCore.dylib").write_bytes(core)
        return app

    def cli(self, *args):
        return subprocess.run([sys.executable, str(RUNTIME), *args], env=self.env,
                              capture_output=True, text=True)

    def test_pin_rollback_prune(self):
        first = json.loads(self.cli("pin", "--from", str(self.fake_app("a", b"core1"))).stdout)
        second = json.loads(self.cli("pin", "--from", str(self.fake_app("b", b"core2"))).stdout)
        self.assertNotEqual(first["id"], second["id"])
        self.assertEqual(second["previous"], first["id"])
        self.assertEqual(self.cli("path").stdout.strip(), str(self.root / "runtimes" / second["id"] / "Mesen2 OOS.app"))
        self.cli("rollback")
        self.assertIn(first["id"], self.cli("path").stdout)
        third = json.loads(self.cli("pin", "--from", str(self.fake_app("c", b"core3"))).stdout)
        removed = json.loads(self.cli("prune").stdout)["removed"]
        self.assertEqual(removed, [second["id"]])
        self.assertTrue((self.root / "runtimes" / third["id"]).is_dir())

    def test_pin_same_bundle_is_noop(self):
        app = self.fake_app("a", b"core1")
        self.cli("pin", "--from", str(app))
        again = json.loads(self.cli("pin", "--from", str(app)).stdout)
        self.assertFalse(again["changed"])

    def test_path_without_pin_fails(self):
        self.assertEqual(self.cli("path").returncode, 1)


if __name__ == "__main__":
    unittest.main()

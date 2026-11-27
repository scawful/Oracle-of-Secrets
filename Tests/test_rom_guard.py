"""Pre-launch ROM guard: test floor, repeat failures, farm hint (no emulator, no ssh)."""
import datetime as dt
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
import zlib

REPO = Path(__file__).resolve().parents[1]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


guard = load("rom_guard_test", REPO / "Scripts/Agents/rom_guard.py")
receipt_mod = load("build_receipt_test", REPO / "Scripts/Build/build_receipt.py")
native = load("native_session_guard_test", REPO / "Scripts/Agents/native_session.py")


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True,
                          text=True).stdout.strip()


class GuardTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="rom-guard-")
        self.root = Path(self.tmp.name)
        self.saved = {k: os.environ.get(k) for k in ("OOS_NATIVE_SESSIONS_DIR", "OOS_NATIVE_TEST_FLOOR")}
        os.environ["OOS_NATIVE_SESSIONS_DIR"] = str(self.root / "records")
        os.environ["OOS_NATIVE_TEST_FLOOR"] = str(self.root / "floor.json")
        self.repo = self.root / "repo"
        self.repo.mkdir()
        git(self.repo, "init", "-q")
        git(self.repo, "config", "user.email", "t@example.invalid")
        git(self.repo, "config", "user.name", "t")
        self.commits = []
        for n in range(3):
            (self.repo / "f.txt").write_text(str(n))
            git(self.repo, "add", "f.txt")
            git(self.repo, "commit", "-q", "-m", f"c{n}")
            self.commits.append(git(self.repo, "rev-parse", "HEAD"))
        self.floor = {"commit": self.commits[1], "reason": "engine fixes"}
        self.messages = []

    def tearDown(self):
        for key, value in self.saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        self.tmp.cleanup()

    def rom(self, name="cand.sfc", content=b"ROM", commit=None, receipt=True, receipt_bytes=None):
        path = self.root / name
        path.write_bytes(content)
        if receipt:
            data = {"root": str(self.repo), "artifacts": {"output_rom": {
                "sha256": hashlib.sha256(receipt_bytes or content).hexdigest()}}}
            if commit:
                data["git"] = {"commit": commit, "dirty": False}
            path.with_name(path.name + ".build.json").write_text(json.dumps(data))
        return path

    def evaluate(self, rom, owner=None, session_records=(), env=None):
        return guard.evaluate(rom, owner, floor=self.floor, session_records=list(session_records),
                              env=env or {}, log=self.messages.append)

    def test_rom_built_before_floor_is_refused_unless_reason_given(self):
        rom = self.rom(commit=self.commits[0])
        code, entry = self.evaluate(rom)
        self.assertEqual(code, guard.REFUSED)
        self.assertEqual(entry["base"], "stale")
        self.assertIn("OOS_ALLOW_STALE_ROM", self.messages[-1])
        code, entry = self.evaluate(rom, env={"OOS_ALLOW_STALE_ROM": "pinned fixture"})
        self.assertEqual(code, 0)
        self.assertEqual(entry["overrides"], {"stale": "pinned fixture"})

    def test_rom_containing_floor_passes(self):
        code, entry = self.evaluate(self.rom(commit=self.commits[2]))
        self.assertEqual((code, entry["base"]), (0, "ok"))

    def test_missing_or_mismatched_receipt_only_warns(self):
        code, entry = self.evaluate(self.rom("a.sfc", receipt=False))
        self.assertEqual((code, entry["base"]), (0, "unknown"))
        code, entry = self.evaluate(self.rom("b.sfc", commit=self.commits[0], receipt_bytes=b"other"))
        self.assertEqual((code, entry["base"]), (0, "unknown"))
        code, entry = self.evaluate(self.rom("c.sfc"))  # receipt from before git was recorded
        self.assertEqual((code, entry["base"]), (0, "unknown"))

    def test_allowlisted_sha_passes(self):
        rom = self.rom(commit=self.commits[0])
        self.floor["allow"] = [{"sha256": hashlib.sha256(b"ROM").hexdigest()[:12], "reason": "campaign"}]
        code, entry = self.evaluate(rom)
        self.assertEqual((code, entry["base"]), (0, "allowed"))

    def record(self, n, owner, state, crc=None, sha=None):
        started = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(minutes=60 - n)).isoformat()
        record = {"id": f"r{n}", "owner": owner, "state": state, "started_at": started}
        if crc:
            record["native_samples"] = {"s": {"rom": {"crc32": crc}}}
        if sha:
            record["roms"] = [{"sha256": sha}]
        return record

    def test_third_straight_failure_on_same_bytes_refuses_next_run(self):
        rom = self.rom(commit=self.commits[2])
        crc = f"{zlib.crc32(b'ROM') & 0xFFFFFFFF:08X}"
        sha = hashlib.sha256(b"ROM").hexdigest()
        history = [self.record(1, "neon", "failed", crc=crc),
                   self.record(2, "neon", "failed", sha=sha),
                   self.record(3, "other", "done", crc=crc),
                   self.record(4, "neon", "failed", crc=crc)]
        code, entry = self.evaluate(rom, "neon", history)
        self.assertEqual(code, guard.REFUSED)
        self.assertIn("r4", self.messages[-1])
        code, _ = self.evaluate(rom, "neon", history, env={"OOS_ALLOW_REPEAT_RUN": "driver waits for $10"})
        self.assertEqual(code, 0)
        # A success on the same bytes resets the streak; other bytes never count.
        self.assertEqual(self.evaluate(rom, "neon", history[:1] + [self.record(2, "neon", "done", crc=crc)]
                                       + history[3:])[0], 0)
        self.assertEqual(self.evaluate(rom, "neon", [self.record(n, "neon", "failed", crc="DEADBEEF")
                                                     for n in range(5)])[0], 0)

    def test_check_writes_verdict_into_session_record(self):
        rom = self.rom(commit=self.commits[2])
        guard.records.start("sess1", owner="neon", purpose="p", lane="mesen", run_dir=self.root,
                            deadline=10, pid=os.getpid())
        self.assertEqual(guard.check(rom, "neon", "sess1", floor=self.floor, session_records=[],
                                     env={}, log=self.messages.append), 0)
        stored = guard.records.load("sess1")["roms"][0]
        self.assertEqual((stored["base"], stored["sha256"]), ("ok", hashlib.sha256(b"ROM").hexdigest()))

    def test_launcher_refuses_stale_rom_inside_owned_session(self):
        Path(os.environ["OOS_NATIVE_TEST_FLOOR"]).write_text(json.dumps(self.floor))
        rom = self.rom("stale_candidate.sfc", commit=self.commits[0])
        env = dict(os.environ, OOS_NATIVE_SESSION_RECORD_ID="sess-launch")
        proc = subprocess.run(["bash", str(REPO / "Scripts/Mesen2/mesen2_launch_instance.sh"), "--headless",
                               "--no-register", "--instance", "guard-test", "--rom", str(rom)],
                              cwd=REPO, env=env, capture_output=True, text=True, timeout=60)
        self.assertEqual(proc.returncode, 4, proc.stderr[-600:])
        self.assertIn("STALE ROM", proc.stderr)

    def test_build_receipt_records_commit_and_dirty_state(self):
        state = receipt_mod.git_state(self.repo)
        self.assertEqual((state["commit"], state["dirty"]), (self.commits[2], False))
        (self.repo / "f.txt").write_text("edited")
        self.assertTrue(receipt_mod.git_state(self.repo)["dirty"])
        self.assertEqual(receipt_mod.git_state(self.root / "nowhere"), {"status": "unavailable"})


class FarmHintTests(unittest.TestCase):
    class FakeFarm:
        def __init__(self, statuses):
            self.statuses = statuses

        def hosts(self):
            return {name: {"name": name} for name in self.statuses}

        def host_status(self, host):
            return self.statuses[host["name"]]

    def test_names_hosts_with_free_slots(self):
        farm = self.FakeFarm({"mm": {"slots": [{"busy": False}, {"busy": True}]}, "eva": None,
                              "full": {"slots": [{"busy": True}]}})
        line = native.farm_hint_line("neon", "d6 rescue", farm=farm)
        self.assertIn("mm 1/2 free", line)
        self.assertNotIn("eva", line)
        self.assertNotIn("full", line)
        self.assertIn("--owner neon", line)

    def test_no_line_when_nothing_free(self):
        self.assertIsNone(native.farm_hint_line("o", "p", farm=self.FakeFarm({"mm": None})))


if __name__ == "__main__":
    unittest.main()

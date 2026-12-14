"""Tests for Scripts/Agents/heavy_lock.py (shared heavy lock with dead-owner reclaim).

Each test points the module at a lock path inside a temporary directory;
nothing touches /tmp/oos-heavy.lock.
"""
from __future__ import annotations

import importlib.util
import datetime
from unittest.mock import patch
import json
import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
SCRIPT = REPO / "Scripts" / "Agents" / "heavy_lock.py"
spec = importlib.util.spec_from_file_location("heavy_lock", SCRIPT)
hl = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = hl
spec.loader.exec_module(hl)


def dead_pid() -> int:
    proc = subprocess.Popen(["/usr/bin/true"])
    proc.wait()
    return proc.pid


class HeavyLockTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        env_patch = patch.dict(os.environ, {"OOS_HEAVY_SKIP_DISK_CHECK": "1"})
        env_patch.start()
        self.addCleanup(env_patch.stop)
        self.saved = (hl.LOCK, hl.ARCHIVE, hl.MODE_FILE)
        hl.LOCK = root / "oos-heavy.lock"
        hl.ARCHIVE = root / "reclaimed"
        hl.MODE_FILE = root / "build_mode"  # missing = laptop

    def tearDown(self):
        hl.LOCK, hl.ARCHIVE, hl.MODE_FILE = self.saved
        self.tmp.cleanup()

    def write_owner(self, data):
        hl.LOCK.mkdir()
        text = data if isinstance(data, str) else json.dumps(data)
        (hl.LOCK / "owner").write_text(text, encoding="utf-8")

    def test_acquire_release(self):
        token = hl.acquire("t", "unit test")
        self.assertIsNotNone(token)
        owner = hl.read_owner()
        self.assertEqual(owner["pid"], os.getpid())
        self.assertEqual(owner["pid_start"], hl.process_start(os.getpid()))
        self.assertEqual(hl.status()["state"], "held")
        self.assertTrue(hl.release(token))
        self.assertEqual(hl.status()["state"], "free")

    def test_release_wrong_token_refused(self):
        token = hl.acquire("t", "unit test")
        self.assertFalse(hl.release("not-the-token"))
        self.assertTrue(hl.LOCK.exists())
        self.assertTrue(hl.release(token))

    def test_live_owner_kept(self):
        self.write_owner({"owner": "other", "token": "x", "pid": os.getpid(),
                          "pid_start": hl.process_start(os.getpid())})
        self.assertIsNone(hl.acquire("t", "unit test", wait=0))
        self.assertEqual(hl.read_owner()["owner"], "other")

    def test_dead_owner_reclaimed_and_archived(self):
        self.write_owner({"owner": "gone", "token": "x", "pid": dead_pid()})
        token = hl.acquire("t", "unit test", wait=0)
        self.assertIsNotNone(token)
        self.assertEqual(hl.read_owner()["owner"], "t")
        archived = list(hl.ARCHIVE.glob("*-owner.json"))
        self.assertEqual(len(archived), 1)
        self.assertEqual(json.loads(archived[0].read_text())["owner"], "gone")
        self.assertIn("has exited", next(hl.ARCHIVE.glob("*-reason.txt")).read_text())

    def test_reused_pid_reclaimed(self):
        self.write_owner({"owner": "old", "token": "x", "pid": os.getpid(),
                          "pid_start": "Mon Jan  1 00:00:00 2001"})
        self.assertEqual(hl.status()["state"], "stale")
        self.assertIsNotNone(hl.acquire("t", "unit test", wait=0))

    def test_codex_process_identity_format(self):
        start = hl.process_start(os.getpid())
        self.write_owner({"owner": "codex", "token": "x", "pid": os.getpid(),
                          "process_identity": f"{start}     /bin/sh"})
        self.assertEqual(hl.status()["state"], "held")
        (hl.LOCK / "owner").write_text(json.dumps(
            {"owner": "codex", "token": "x", "pid": os.getpid(),
             "process_identity": "Mon Jan  1 00:00:00 2001     /bin/sh"}))
        self.assertEqual(hl.status()["state"], "stale")

    def test_legacy_owner_kept(self):
        self.write_owner("owner=someone\n")
        st = hl.status()
        self.assertEqual(st["state"], "held")
        self.assertIn("legacy", st["reason"])
        self.assertIsNone(hl.acquire("t", "unit test", wait=0))
        self.assertTrue(hl.LOCK.exists())

    def test_orphan_dir_reclaimed_only_when_old(self):
        hl.LOCK.mkdir()
        self.assertEqual(hl.status()["state"], "held")
        old = time.time() - hl.ORPHAN_AGE - 5
        os.utime(hl.LOCK, (old, old))
        self.assertEqual(hl.status()["state"], "stale")
        self.assertIsNotNone(hl.acquire("t", "unit test", wait=0))

    def test_wait_times_out(self):
        self.write_owner({"owner": "other", "token": "x", "pid": os.getpid()})
        t0 = time.monotonic()
        self.assertIsNone(hl.acquire("t", "unit test", wait=0.3, poll=0.05))
        self.assertGreaterEqual(time.monotonic() - t0, 0.25)

    def test_reclaim_excludes_release_and_new_acquire(self):
        self.write_owner({"owner": "gone", "token": "old", "pid": dead_pid()})
        original = hl.slot_status
        def interleave(path):
            snapshot = original(path)
            self.assertFalse(hl.release("old", retry=0))
            self.assertIsNone(hl.acquire("new", "test"))
            return snapshot
        with patch.object(hl, "slot_status", side_effect=interleave):
            self.assertIsNotNone(hl.reclaim_if_stale())
        token = hl.acquire("new", "test")
        self.assertIsNotNone(token)
        self.assertFalse(hl.release("old"))
        self.assertEqual(hl.read_owner()["token"], token)

    def test_release_excludes_reclaim_and_new_acquire(self):
        self.write_owner({"owner": "gone", "token": "old", "pid": dead_pid()})
        original = hl.read_owner
        def interleave(path=None):
            snapshot = original(path)
            self.assertIsNone(hl.reclaim_if_stale())
            self.assertIsNone(hl.acquire("new", "test"))
            return snapshot
        with patch.object(hl, "read_owner", side_effect=interleave):
            self.assertTrue(hl.release("old"))
        token = hl.acquire("new", "test")
        self.assertIsNotNone(token)
        self.assertFalse(hl.release("old"))
        self.assertEqual(hl.status()["state"], "held")

    def test_failed_ps_keeps_live_owner_and_refuses_acquire(self):
        token = hl.acquire("live", "test")
        for reply in (subprocess.CompletedProcess([], 1, "", "failed"),
                      subprocess.CompletedProcess([], 0, "", "")):
            with patch.object(hl.subprocess, "run", return_value=reply):
                self.assertEqual(hl.status()["state"], "held")
                self.assertIsNone(hl.reclaim_if_stale())
                self.assertIsNone(hl.acquire("other", "test"))
        self.assertTrue(hl.release(token))

    def test_dead_or_invalid_worker_refused(self):
        for pid in (dead_pid(), 0, -1, True):
            self.assertIsNone(hl.acquire("dead", "test", pid=pid))
            self.assertFalse(hl.LOCK.exists())

    def test_same_second_archives_are_distinct(self):
        class FrozenDatetime(datetime.datetime):
            @classmethod
            def now(cls, tz=None):
                return cls(2026, 10, 23, 20, 0, 0, tzinfo=tz)
        with patch.object(hl.dt, "datetime", FrozenDatetime):
            for owner in ("first", "second"):
                self.write_owner({"owner": owner, "pid": dead_pid()})
                self.assertIsNotNone(hl.reclaim_if_stale())
        receipts = list(hl.ARCHIVE.glob("*-owner.json"))
        self.assertEqual({json.loads(p.read_text())["owner"] for p in receipts}, {"first", "second"})
        self.assertEqual(len(list(hl.ARCHIVE.glob("*-reason.txt"))), 2)

    def test_cli_exit_codes(self):
        env = dict(os.environ, OOS_HEAVY_LOCK=str(hl.LOCK), OOS_HEAVY_LOCK_ARCHIVE=str(hl.ARCHIVE),
                   OOS_BUILD_MODE_FILE=str(hl.MODE_FILE))
        run = lambda *a: subprocess.run([sys.executable, str(SCRIPT), *a], env=env,
                                        capture_output=True, text=True)
        got = run("acquire", "--owner", "cli", "--purpose", "unit test", "--pid", str(os.getpid()))
        self.assertEqual(got.returncode, 0, got.stderr)
        token = got.stdout.strip()
        self.assertEqual(run("acquire", "--owner", "cli2", "--purpose", "x", "--wait", "0").returncode, 3)
        self.assertEqual(run("release", "--token", "wrong").returncode, 1)
        self.assertEqual(run("release", "--token", token).returncode, 0)
        self.assertEqual(json.loads(run("status").stdout)["state"], "free")
        self.assertEqual(run("mode").stdout.split()[0], "laptop")
        self.assertEqual(run("mode", "desk").stdout.split()[0], "desk")
        self.assertEqual(hl.MODE_FILE.read_text().strip(), "desk")

    def test_unknown_mode_is_laptop(self):
        hl.MODE_FILE.write_text("turbo\n")
        self.assertEqual(hl.mode(), "laptop")
        with self.assertRaises(ValueError):
            hl.set_mode("turbo")

    def test_desk_allows_three_holders(self):
        hl.set_mode("desk")
        tokens = [hl.acquire(f"t{i}", "unit test") for i in range(3)]
        self.assertTrue(all(tokens))
        self.assertEqual(len(set(tokens)), 3)
        self.assertIsNone(hl.acquire("t3", "unit test"))
        st = hl.status()
        self.assertEqual((st["mode"], st["capacity"], st["held"]), ("desk", 3, 3))
        self.assertTrue(hl.release(tokens[1]))
        self.assertFalse(hl.slot_paths()[1].exists())
        self.assertTrue(hl.slot_paths()[0].exists())
        self.assertIsNotNone(hl.acquire("t4", "unit test"))

    def test_laptop_drains_desk_holders(self):
        hl.set_mode("desk")
        first, second = hl.acquire("a", "x"), hl.acquire("b", "x")
        self.assertTrue(hl.release(first))
        hl.set_mode("laptop")
        self.assertEqual(hl.status()["state"], "held")  # slot 1 still held
        self.assertIsNone(hl.acquire("c", "x"))
        self.assertTrue(hl.release(second))
        self.assertIsNotNone(hl.acquire("c", "x"))
        self.assertTrue(hl.LOCK.exists())

    def test_stale_extra_slot_reclaimed(self):
        hl.set_mode("desk")
        extra = hl.slot_paths()[2]
        extra.mkdir()
        (extra / "owner").write_text(json.dumps({"owner": "gone", "pid": dead_pid()}))
        hl.set_mode("laptop")
        self.assertIsNotNone(hl.acquire("t", "x"))
        self.assertFalse(extra.exists())
        self.assertEqual(len(list(hl.ARCHIVE.glob("*-owner.json"))), 1)

    def test_external_flock_regular_file_blocks_without_crashing(self):
        holder = subprocess.Popen(
            [
                sys.executable,
                "-c",
                (
                    "import fcntl, sys; "
                    "f = open(sys.argv[1], 'a+'); "
                    "fcntl.flock(f, fcntl.LOCK_EX); "
                    "sys.stdout.write('locked\\n'); sys.stdout.flush(); "
                    "sys.stdin.read()"
                ),
                str(hl.LOCK),
            ],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
        )
        try:
            self.assertEqual(holder.stdout.readline().strip(), "locked")
            self.assertEqual(hl.status()["state"], "held")
            self.assertIsNone(hl.read_owner())
            self.assertIsNone(hl.reclaim_if_stale())
            self.assertIsNone(hl.acquire("t", "unit test", wait=0))
        finally:
            if holder.stdin:
                holder.stdin.close()
            holder.wait(timeout=5)
        self.assertEqual(hl.status()["state"], "stale")
        token = hl.acquire("t", "unit test", wait=0)
        self.assertIsNotNone(token)
        self.assertTrue(hl.LOCK.is_dir())
        self.assertTrue(hl.release(token))

    def test_stale_unlocked_regular_file_reclaimed(self):
        hl.LOCK.write_text("", encoding="utf-8")
        self.assertEqual(hl.status()["state"], "stale")
        token = hl.acquire("t", "unit test", wait=0)
        self.assertIsNotNone(token)
        self.assertTrue(hl.LOCK.is_dir())
        reasons = list(hl.ARCHIVE.glob("*-reason.txt"))
        self.assertEqual(len(reasons), 1)
        self.assertIn("regular file", reasons[0].read_text())
        self.assertTrue(hl.release(token))


    # ---- waiting line (tickets) ----

    def waiter(self, name: str, wait: float = 20) -> subprocess.Popen:
        """A separate process that waits in line, then prints its name and holds briefly."""
        code = (f"import sys; sys.path.insert(0, {str(SCRIPT.parent)!r}); import heavy_lock as hl; "
                f"from pathlib import Path; hl.LOCK = Path({str(hl.LOCK)!r}); "
                f"hl.ARCHIVE = Path({str(hl.ARCHIVE)!r}); hl.MODE_FILE = Path({str(hl.MODE_FILE)!r}); "
                f"hl.QUEUE_POLL = 0.05; "
                f"t = hl.acquire({name!r}, 'queue test', wait={wait}, poll=0.05); "
                f"print({name!r} if t else 'timeout', flush=True); "
                f"open({str(Path(self.tmp.name) / 'order.txt')!r}, 'a').write({name!r} + '\\n') if t else None; "
                f"import time; time.sleep(0.2); hl.release(t) if t else None")
        return subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, text=True)

    def wait_for_tickets(self, count: int, timeout: float = 10):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if len(hl.tickets()) >= count:
                return
            time.sleep(0.02)
        self.fail(f"expected {count} tickets, saw {hl.tickets()}")

    def test_waiters_get_the_lock_in_ticket_order(self):
        token = hl.acquire("holder", "unit test")
        procs = []
        for i, name in enumerate(("first", "second", "third")):
            procs.append(self.waiter(name))
            self.wait_for_tickets(i + 1)
        self.assertEqual([t["owner"] for t in hl.tickets()], ["first", "second", "third"])
        q = hl.queue_status("heavy")
        self.assertEqual(q["holders"][0]["owner"], "holder")
        self.assertIn("1. first", hl.format_queue(q))
        self.assertTrue(hl.release(token))
        for proc in procs:
            proc.communicate(timeout=20)
        order = (Path(self.tmp.name) / "order.txt").read_text().split()
        self.assertEqual(order, ["first", "second", "third"])
        self.assertEqual(hl.tickets(), [])
        self.assertEqual(hl.status()["state"], "free")

    def test_wait_zero_caller_does_not_jump_the_line(self):
        sleeper = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
        try:
            qdir = hl.queue_dir()
            qdir.mkdir(parents=True)
            (qdir / "00000000000000000001-aaaaaaaa.json").write_text(json.dumps(
                {"owner": "earlier", "pid": sleeper.pid, "pid_start": hl.process_start(sleeper.pid)}))
            self.assertEqual(hl.status()["state"], "free")
            self.assertIsNone(hl.acquire("late", "unit test", wait=0))  # free, but not first
            self.assertEqual([t["owner"] for t in hl.tickets()], ["earlier"])
        finally:
            sleeper.kill()
            sleeper.wait()
        self.assertIsNotNone(hl.acquire("late", "unit test", wait=0))  # earlier ticket died

    def test_dead_ticket_is_archived_and_skipped(self):
        qdir = hl.queue_dir()
        qdir.mkdir(parents=True)
        (qdir / "00000000000000000001-deadbeef.json").write_text(json.dumps(
            {"owner": "crashed", "pid": dead_pid(), "pid_start": "Mon Jan  1 00:00:00 2001"}))
        self.assertEqual(hl.tickets(), [])  # not live
        token = hl.acquire("t", "unit test", wait=0)
        self.assertIsNotNone(token)
        self.assertEqual(list(qdir.glob("*.json")), [])
        self.assertEqual(len(list(hl.ARCHIVE.glob("*dead-ticket*"))), 1)
        hl.release(token)

    def test_dead_holder_reclaimed_by_next_ticket_and_record_kept(self):
        holder = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
        try:
            token = hl.acquire("crashing-holder", "unit test", pid=holder.pid)
            self.assertIsNotNone(token)
            proc = self.waiter("next")
            self.wait_for_tickets(1)
            self.assertEqual(hl.status()["state"], "held")
        finally:
            holder.kill()
            holder.wait()
        out, _ = proc.communicate(timeout=20)
        self.assertEqual(out.strip(), "next")
        archived = list(hl.ARCHIVE.glob("*-owner.json"))
        self.assertEqual(len(archived), 1)
        self.assertEqual(json.loads(archived[0].read_text())["owner"], "crashing-holder")
        self.assertIn("has exited", next(hl.ARCHIVE.glob("*-reason.txt")).read_text())

    def test_overdue_holder_is_flagged_not_signalled(self):
        token = hl.acquire("slow", "unit test", max_run=0.01)
        time.sleep(0.05)
        q = hl.queue_status("heavy")
        self.assertTrue(q["holders"][0]["overdue"])
        self.assertIn("OVERDUE", hl.format_queue(q))
        self.assertEqual(hl.status()["state"], "held")
        hl.release(token)

    def test_run_cap(self):
        self.assertEqual(hl.run_cap("mesen", 0), (900, hl.run_cap("mesen", 0)[1]))
        self.assertIn("capped to 900s", hl.run_cap("mesen", 5400)[1])
        self.assertEqual(hl.run_cap("mesen", 300), (300, None))
        deadline, note = hl.run_cap("mesen", 0, max_run=5400)
        self.assertEqual(deadline, 5400)
        self.assertIn("raised to 5400s", note)
        self.assertEqual(hl.run_cap("heavy", 0), (0, None))

    # ---- run-under-lock wrapper ----

    def _cli_env(self, **extra):
        env = dict(os.environ, OOS_HEAVY_LOCK=str(hl.LOCK),
                   OOS_HEAVY_LOCK_ARCHIVE=str(hl.ARCHIVE),
                   OOS_BUILD_MODE_FILE=str(hl.MODE_FILE))
        env.update(extra)
        return env

    def test_run_holds_lock_for_child_lifetime_and_releases_on_exit(self):
        child_code = (
            "import os, sys; "
            "print(os.getpid(), os.environ.get('OOS_HEAVY_LOCK_LANE'), "
            "os.environ.get('OOS_HEAVY_LOCK_OWNER_PID'), flush=True); "
            "sys.stdin.read()"
        )
        proc = subprocess.Popen(
            [sys.executable, str(SCRIPT), "run", "--owner", "runner", "--purpose", "build",
             "--", sys.executable, "-c", child_code],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, env=self._cli_env(),
        )
        try:
            line = proc.stdout.readline().strip()
            self.assertTrue(line, "child produced no output")
            _child_pid, lane_env, owner_pid_s = line.split()
            self.assertEqual(lane_env, "heavy")
            self.assertEqual(int(owner_pid_s), proc.pid)
            st = hl.status()
            self.assertEqual(st["state"], "held")
            self.assertEqual(st["owner"]["owner"], "runner")
            self.assertEqual(st["owner"]["pid"], proc.pid)
            self.assertIsNone(hl.acquire("competitor", "should wait", wait=0))
            proc.stdin.close()
            self.assertEqual(proc.wait(timeout=10), 0)
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait(timeout=5)
            for stream in (proc.stdin, proc.stdout, proc.stderr):
                if stream is not None:
                    stream.close()
        self.assertEqual(hl.status()["state"], "free")
        self.assertEqual(list(hl.ARCHIVE.glob("*")), [])

    def test_run_propagates_nonzero_exit_and_releases_lock(self):
        got = subprocess.run(
            [sys.executable, str(SCRIPT), "run", "--owner", "runner", "--purpose", "fail",
             "--", sys.executable, "-c", "import sys; sys.exit(42)"],
            capture_output=True, text=True, env=self._cli_env(),
        )
        self.assertEqual(got.returncode, 42, got.stderr)
        self.assertEqual(hl.status()["state"], "free")

    def test_run_releases_lock_when_child_is_killed(self):
        proc = subprocess.Popen(
            [sys.executable, str(SCRIPT), "run", "--owner", "runner", "--purpose", "kill-child",
             "--", sys.executable, "-c", "import os, time; print(os.getpid(), flush=True); time.sleep(60)"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=self._cli_env(),
        )
        try:
            child_pid = int(proc.stdout.readline().strip())
            self.assertEqual(hl.status()["state"], "held")
            self.assertEqual(hl.read_owner()["pid"], proc.pid)
            self.assertIsNone(hl.acquire("competitor", "busy", wait=0))
            os.kill(child_pid, signal.SIGKILL)
            self.assertEqual(proc.wait(timeout=10), 128 + signal.SIGKILL)
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait(timeout=5)
            for stream in (proc.stdout, proc.stderr):
                if stream is not None:
                    stream.close()
        self.assertEqual(hl.status()["state"], "free")
        self.assertEqual(list(hl.ARCHIVE.glob("*")), [])

    def test_run_releases_lock_and_stops_child_on_wrapper_sigterm(self):
        proc = subprocess.Popen(
            [sys.executable, str(SCRIPT), "run", "--owner", "runner", "--purpose", "sigterm",
             "--", sys.executable, "-c", "import os, time; print(os.getpid(), flush=True); time.sleep(60)"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=self._cli_env(),
        )
        try:
            child_pid = int(proc.stdout.readline().strip())
            self.assertEqual(hl.status()["state"], "held")
            proc.terminate()
            self.assertEqual(proc.wait(timeout=10), 128 + signal.SIGTERM)
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait(timeout=5)
            for stream in (proc.stdout, proc.stderr):
                if stream is not None:
                    stream.close()
        self.assertEqual(hl.status()["state"], "free")
        self.assertIsNone(hl.process_start(child_pid))

    def test_stop_child_group_escalates_to_sigkill(self):
        child = subprocess.Popen(
            [sys.executable, "-c",
             "import signal, time; signal.signal(signal.SIGTERM, signal.SIG_IGN); "
             "print('ready', flush=True); time.sleep(60)"],
            stdout=subprocess.PIPE, text=True, start_new_session=True,
        )
        try:
            self.assertEqual(child.stdout.readline().strip(), "ready")
            hl._stop_child_group(child, signal.SIGTERM, term_wait=0.2)
            self.assertEqual(child.returncode, -signal.SIGKILL)
        finally:
            if child.poll() is None:
                child.kill()
                child.wait(timeout=5)
            if child.stdout is not None:
                child.stdout.close()

    def test_run_refuses_when_lock_busy_without_running_child(self):
        token = hl.acquire("holder", "busy")
        marker = Path(self.tmp.name) / "ran.txt"
        try:
            got = subprocess.run(
                [sys.executable, str(SCRIPT), "run", "--owner", "runner", "--purpose", "blocked",
                 "--wait", "0", "--", sys.executable, "-c",
                 f"from pathlib import Path; Path({str(marker)!r}).write_text('ran')"],
                capture_output=True, text=True, env=self._cli_env(),
            )
            self.assertEqual(got.returncode, 3)
            self.assertFalse(marker.exists())
            self.assertEqual(hl.read_owner()["token"], token)
        finally:
            hl.release(token)

    def test_run_usage_exec_errors_and_flag_forwarding(self):
        env = self._cli_env()
        for bad in (["run", "--owner", "r", "--purpose", "p"],
                    ["run", "--owner", "r", "--purpose", "p", "--"]):
            got = subprocess.run([sys.executable, str(SCRIPT), *bad],
                                 capture_output=True, text=True, env=env)
            self.assertEqual(got.returncode, 2)
            self.assertEqual(hl.status()["state"], "free")

        missing = subprocess.run(
            [sys.executable, str(SCRIPT), "run", "--owner", "r", "--purpose", "p",
             "--", "/nonexistent-oos-heavy-lock-command"],
            capture_output=True, text=True, env=env,
        )
        self.assertEqual(missing.returncode, 127)
        self.assertEqual(hl.status()["state"], "free")

        forwarded = subprocess.run(
            [sys.executable, str(SCRIPT), "run", "--owner", "outer", "--purpose", "flags",
             "--", sys.executable, "-c", "import sys; print(' '.join(sys.argv[1:]))",
             "--owner", "inner", "--wait", "99"],
            capture_output=True, text=True, env=env,
        )
        self.assertEqual(forwarded.returncode, 0, forwarded.stderr)
        self.assertEqual(forwarded.stdout.strip(), "--owner inner --wait 99")
        self.assertEqual(hl.status()["state"], "free")

    def test_run_wrapper_sigkill_keeps_lock_held_until_child_exits(self):
        proc = subprocess.Popen(
            [sys.executable, str(SCRIPT), "run", "--owner", "runner", "--purpose", "sigkill-wrapper",
             "--", sys.executable, "-c",
             "import os, time; print(os.getpid(), flush=True); time.sleep(60)"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=self._cli_env(),
        )
        child_pid = None
        child_start = None
        try:
            line = proc.stdout.readline().strip()
            self.assertTrue(line, "child produced no output")
            child_pid = int(line)
            child_start = hl.process_start(child_pid)
            self.assertIsNotNone(child_start)

            # Wait briefly for run_locked to record child_pid after Popen returns.
            owner = None
            deadline = time.monotonic() + 5.0
            while time.monotonic() < deadline:
                owner = hl.read_owner()
                if (
                    owner
                    and owner.get("child_pid") == child_pid
                    and owner.get("child_pid_start") == child_start
                ):
                    break
                time.sleep(0.02)
            self.assertIsNotNone(owner)
            self.assertEqual(owner.get("pid"), proc.pid)
            self.assertEqual(owner.get("child_pid"), child_pid)
            self.assertEqual(owner.get("child_pid_start"), child_start)

            # SIGKILL the wrapper only: the child survives and must keep the lock held.
            os.kill(proc.pid, signal.SIGKILL)
            self.assertEqual(proc.wait(timeout=10), -signal.SIGKILL)
            self.assertIsNone(hl.process_start(proc.pid))
            self.assertEqual(hl.process_start(child_pid), child_start)

            st = hl.status()
            self.assertEqual(st["state"], "held")
            self.assertIn(f"child pid {child_pid}", st["reason"])
            self.assertIn("has exited", st["reason"])
            self.assertIsNone(hl.reclaim_if_stale())
            self.assertIsNone(hl.acquire("competitor", "mid-build", wait=0))
            self.assertEqual(list(hl.ARCHIVE.glob("*")), [])

            # Once the orphaned child exits, the slot becomes stale and reclaimable.
            os.kill(child_pid, signal.SIGKILL)
            reap_deadline = time.monotonic() + 5.0
            while time.monotonic() < reap_deadline:
                try:
                    if hl.process_start(child_pid) != child_start:
                        break
                except hl.ProcessInspectionError:
                    pass
                time.sleep(0.02)
            self.assertNotEqual(hl.process_start(child_pid), child_start)

            st_after = hl.status()
            self.assertEqual(st_after["state"], "stale")
            self.assertIn(f"child pid {child_pid}", st_after["reason"])
            token = hl.acquire("next-caller", "after-child-exit", wait=0)
            self.assertIsNotNone(token)
            try:
                archived = list(hl.ARCHIVE.glob("*-owner.json"))
                self.assertEqual(len(archived), 1)
                archived_owner = json.loads(archived[0].read_text(encoding="utf-8"))
                self.assertEqual(archived_owner["pid"], proc.pid)
                self.assertEqual(archived_owner["child_pid"], child_pid)
            finally:
                self.assertTrue(hl.release(token))
            self.assertEqual(hl.status()["state"], "free")
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait(timeout=5)
            if child_pid is not None and child_start is not None:
                try:
                    if hl.process_start(child_pid) == child_start:
                        os.kill(child_pid, signal.SIGKILL)
                except (OSError, hl.ProcessInspectionError):
                    pass
            for stream in (proc.stdout, proc.stderr):
                if stream is not None:
                    stream.close()

    def test_run_normal_exit_releases_lock_without_archive(self):
        proc = subprocess.Popen(
            [sys.executable, str(SCRIPT), "run", "--owner", "runner", "--purpose", "normal-exit",
             "--", sys.executable, "-c",
             "import os, sys; print(os.getpid(), flush=True); sys.stdin.read()"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, env=self._cli_env(),
        )
        try:
            line = proc.stdout.readline().strip()
            self.assertTrue(line, "child produced no output")
            self.assertEqual(hl.status()["state"], "held")
            proc.stdin.close()
            self.assertEqual(proc.wait(timeout=10), 0)
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait(timeout=5)
            for stream in (proc.stdin, proc.stdout, proc.stderr):
                if stream is not None:
                    stream.close()
        self.assertEqual(hl.status()["state"], "free")
        self.assertEqual(list(hl.ARCHIVE.glob("*")), [])

    def test_slot_status_reused_child_pid_is_reclaimable(self):
        self.write_owner({
            "owner": "runner",
            "token": "x",
            "pid": dead_pid(),
            "child_pid": os.getpid(),
            "child_pid_start": "Mon Jan  1 00:00:00 2001",
        })
        st = hl.status()
        self.assertEqual(st["state"], "stale")
        self.assertIn("child pid", st["reason"])
        self.assertIn("was reused", st["reason"])
        token = hl.acquire("next", "reclaim-reused-child", wait=0)
        self.assertIsNotNone(token)
        self.assertTrue(hl.release(token))

    def test_slot_status_uninspectable_child_pid_stays_held(self):
        dead = dead_pid()
        self.write_owner({
            "owner": "runner",
            "token": "x",
            "pid": dead,
            "child_pid": os.getpid(),
            "child_pid_start": hl.process_start(os.getpid()),
        })

        def fake_start(pid: int):
            if pid == dead:
                return None
            raise hl.ProcessInspectionError("ps failed")

        with patch.object(hl, "process_start", side_effect=fake_start):
            st = hl.status()
            self.assertEqual(st["state"], "held")
            self.assertIn(f"child pid {os.getpid()}", st["reason"])
            self.assertIsNone(hl.reclaim_if_stale())
            self.assertIsNone(hl.acquire("other", "blocked", wait=0))

    def test_run_sigterm_still_stops_child_process_group(self):
        child_code = (
            "import os, subprocess, sys; "
            "grand = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)']); "
            "print(os.getpid(), grand.pid, flush=True); "
            "grand.wait()"
        )
        proc = subprocess.Popen(
            [sys.executable, str(SCRIPT), "run", "--owner", "runner", "--purpose", "pg-sigterm",
             "--", sys.executable, "-c", child_code],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=self._cli_env(),
        )
        child_pid = None
        child_start = None
        grand_pid = None
        grand_start = None
        try:
            line = proc.stdout.readline().strip()
            self.assertTrue(line, "child produced no output")
            child_pid_s, grand_pid_s = line.split()
            child_pid, grand_pid = int(child_pid_s), int(grand_pid_s)
            child_start = hl.process_start(child_pid)
            grand_start = hl.process_start(grand_pid)
            self.assertIsNotNone(child_start)
            self.assertIsNotNone(grand_start)
            self.assertEqual(hl.status()["state"], "held")
            proc.terminate()
            self.assertEqual(proc.wait(timeout=10), 128 + signal.SIGTERM)
            self.assertEqual(hl.status()["state"], "free")
            self.assertNotEqual(hl.process_start(child_pid), child_start)
            reap_deadline = time.monotonic() + 5.0
            while time.monotonic() < reap_deadline:
                try:
                    if hl.process_start(grand_pid) != grand_start:
                        break
                except hl.ProcessInspectionError:
                    pass
                time.sleep(0.02)
            self.assertNotEqual(hl.process_start(grand_pid), grand_start)
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait(timeout=5)
            for pid, start in ((grand_pid, grand_start), (child_pid, child_start)):
                if pid is not None and start is not None:
                    try:
                        if hl.process_start(pid) == start:
                            os.kill(pid, signal.SIGKILL)
                    except (OSError, hl.ProcessInspectionError):
                        pass
            for stream in (proc.stdout, proc.stderr):
                if stream is not None:
                    stream.close()

    def test_record_run_child_writes_child_pid_before_process_start(self):
        token = hl.acquire("runner", "order-check")
        self.assertIsNotNone(token)
        child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
        real_process_start = hl.process_start
        observed_before_ps: list[tuple[int | None, str | None]] = []

        def spy_process_start(pid: int) -> str | None:
            if pid == child.pid:
                owner_now = hl.read_owner() or {}
                observed_before_ps.append(
                    (owner_now.get("child_pid"), owner_now.get("child_pid_start"))
                )
            return real_process_start(pid)

        try:
            with patch.object(hl, "process_start", side_effect=spy_process_start):
                self.assertTrue(hl._record_run_child(token, child))
            self.assertEqual(observed_before_ps, [(child.pid, None)])
            owner_after = hl.read_owner()
            self.assertIsNotNone(owner_after)
            self.assertEqual(owner_after.get("child_pid"), child.pid)
            self.assertEqual(owner_after.get("child_pid_start"), real_process_start(child.pid))
        finally:
            if child.poll() is None:
                child.kill()
                child.wait(timeout=5)
            hl.release(token)

    def test_slot_status_holds_lock_with_child_pid_only_before_start_recorded(self):
        child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
        try:
            self.write_owner({
                "owner": "runner",
                "token": "x",
                "pid": dead_pid(),
                "child_pid": child.pid,
            })
            st = hl.status()
            self.assertEqual(st["state"], "held")
            self.assertIn(f"child pid {child.pid}", st["reason"])
            self.assertIsNone(hl.reclaim_if_stale())
            self.assertIsNone(hl.acquire("competitor", "blocked", wait=0))
        finally:
            if child.poll() is None:
                child.kill()
                child.wait(timeout=5)
        self.assertEqual(hl.status()["state"], "stale")
        token = hl.acquire("next", "after-child-exit", wait=0)
        self.assertIsNotNone(token)
        self.assertTrue(hl.release(token))

    def test_run_logs_warning_when_record_run_child_fails(self):
        logs: list[str] = []
        with patch.object(hl, "_attach_child_owner", return_value=False):
            rc = hl.run_locked(
                [sys.executable, "-c", "import time; time.sleep(0.15)"],
                "runner",
                "warn-on-record-failure",
                log=logs.append,
            )
        self.assertEqual(rc, 0)
        self.assertEqual(hl.status()["state"], "free")
        self.assertTrue(
            any("warning:" in line and "child pid" in line for line in logs),
            f"expected child-pid warning in logs, got {logs!r}",
        )

    def test_run_no_warning_on_normal_fast_child(self):
        logs: list[str] = []
        rc = hl.run_locked(["/usr/bin/true"], "runner", "fast-control", log=logs.append)
        self.assertEqual(rc, 0)
        self.assertEqual(hl.status()["state"], "free")
        self.assertEqual(logs, [])

    def test_run_fast_shell_child_sigkill_wrapper_immediately(self):
        env = self._cli_env()
        proc = subprocess.Popen(
            [
                sys.executable,
                str(SCRIPT),
                "run",
                "--owner",
                "runner",
                "--purpose",
                "fast-shell-sigkill",
                "--",
                "/bin/sh",
                "-c",
                "echo $$; exec sleep 30",
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            env=env,
        )
        child_pid = None
        child_start = None
        try:
            line = proc.stdout.readline().strip()
            self.assertTrue(line, "shell child produced no output")
            child_pid = int(line)
            os.kill(proc.pid, signal.SIGKILL)
            self.assertEqual(proc.wait(timeout=10), -signal.SIGKILL)
            child_start = hl.process_start(child_pid)
            self.assertIsNotNone(child_start, "shell child should survive wrapper SIGKILL")

            busy = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPT),
                    "acquire",
                    "--owner",
                    "competitor",
                    "--purpose",
                    "mid-build",
                    "--wait",
                    "0",
                    "--pid",
                    str(os.getpid()),
                ],
                capture_output=True,
                text=True,
                env=env,
            )
            if busy.returncode == 0:
                subprocess.run(
                    [sys.executable, str(SCRIPT), "release", "--token", busy.stdout.strip()],
                    capture_output=True,
                    text=True,
                    env=env,
                )
            self.assertEqual(busy.returncode, 3, "competitor reclaimed lock while fast shell child lived")

            os.kill(child_pid, signal.SIGKILL)
            reap_deadline = time.monotonic() + 5.0
            while time.monotonic() < reap_deadline:
                try:
                    if hl.process_start(child_pid) != child_start:
                        break
                except hl.ProcessInspectionError:
                    pass
                time.sleep(0.02)
            token = hl.acquire("next", "after-shell-child-exit", wait=0)
            self.assertIsNotNone(token)
            self.assertTrue(hl.release(token))
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait(timeout=5)
            if child_pid is not None and child_start is not None:
                try:
                    if hl.process_start(child_pid) == child_start:
                        os.kill(child_pid, signal.SIGKILL)
                except (OSError, hl.ProcessInspectionError):
                    pass
            for stream in (proc.stdout, proc.stderr):
                if stream is not None:
                    stream.close()

    def test_active_slot_pids_respects_child_pid_and_reuse(self):
        child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
        try:
            my_start = hl.process_start(os.getpid())
            child_start = hl.process_start(child.pid)
            dead = dead_pid()
            self.write_owner({"owner": "r", "pid": dead, "child_pid": child.pid, "child_pid_start": child_start})
            self.assertEqual(hl.active_slot_pids(hl.LOCK), {child.pid})

            (hl.LOCK / "owner").write_text(json.dumps({
                "owner": "r", "pid": os.getpid(), "pid_start": my_start,
                "child_pid": child.pid, "child_pid_start": child_start,
            }), encoding="utf-8")
            self.assertEqual(hl.active_slot_pids(hl.LOCK), {os.getpid(), child.pid})

            (hl.LOCK / "owner").write_text(json.dumps({
                "owner": "r", "pid": os.getpid(), "pid_start": "Mon Jan  1 00:00:00 2001",
                "child_pid": child.pid, "child_pid_start": child_start,
            }), encoding="utf-8")
            self.assertEqual(hl.active_slot_pids(hl.LOCK), {child.pid})

            (hl.LOCK / "owner").write_text(json.dumps({
                "owner": "r", "pid": dead,
                "child_pid": child.pid, "child_pid_start": "Mon Jan  1 00:00:00 2001",
            }), encoding="utf-8")
            self.assertEqual(hl.active_slot_pids(hl.LOCK), set())

            (hl.LOCK / "owner").write_text(json.dumps({"owner": "r", "pid": dead, "child_pid": dead}), encoding="utf-8")
            self.assertEqual(hl.active_slot_pids(hl.LOCK), set())
        finally:
            if child.poll() is None:
                child.kill()
                child.wait(timeout=5)


if __name__ == "__main__":
    unittest.main()

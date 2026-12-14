"""Tests for Scripts/Agents/native_session.py (owned native runs and teardown).

A fake Mesen is a `sleep` outside the caller's process group with a status
file beside a socket path, as Mesen writes one. Every test points the heavy
lock at a temporary directory; nothing touches /tmp/oos-heavy.lock.
"""
from __future__ import annotations

import importlib.util
import json
import os
import shutil
import signal
import socket as ipc
import subprocess
import sys
import tempfile
import textwrap
import time
import unittest
from unittest import mock
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
SCRIPT = REPO / "Scripts" / "Agents" / "native_session.py"
spec = importlib.util.spec_from_file_location("native_session", SCRIPT)
ns = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = ns
spec.loader.exec_module(ns)
hl = ns.heavy_lock


FAKE_DIR = tempfile.TemporaryDirectory()
FAKE_MESEN = Path(FAKE_DIR.name) / "fake-mesen"  # a sleep whose name passes the Mesen check
if sys.platform == "darwin":  # macOS names a script's process after its interpreter
    shutil.copyfile("/bin/sleep", FAKE_MESEN)
else:  # a copied multi-call coreutils binary refuses to run as "fake-mesen"
    FAKE_MESEN.write_text(f"#!{sys.executable}\nimport sys, time\ntime.sleep(float(sys.argv[1]))\n",
                          encoding="utf-8")
FAKE_MESEN.chmod(0o755)


def spawn_orphan(binary: Path | str = FAKE_MESEN) -> int:
    """`sleep 120` run from `binary`, whose parent exits at once so init reaps
    it (like `open -n`). The executable file's name, which the Mesen check
    reads, comes from `binary`."""
    helper = ("import subprocess, sys; p = subprocess.Popen(['sleep', '120'], executable=sys.argv[1], "
              "stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, "
              "start_new_session=True); print(p.pid)")
    out = subprocess.run([sys.executable, "-c", helper, str(binary)],
                         capture_output=True, text=True, check=True)
    return int(out.stdout.strip())


def alive(pid: int) -> bool:
    return hl.process_start(pid) is not None


def write_status(socket: Path, pid: int, socket_field: str | None = None) -> None:
    ns.status_path(socket).write_text(json.dumps(
        {"pid": pid, "socketPath": socket_field or str(socket)}), encoding="utf-8")


class NativeSessionTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        environment = mock.patch.dict(os.environ, OOS_NATIVE_SESSIONS_DIR=str(self.root / "sessions"),
                                      OOS_NATIVE_SPECTATE="0",
                                      OOS_HEAVY_SKIP_DISK_CHECK="1")
        environment.start()
        self.addCleanup(environment.stop)
        self.saved = (hl.LOCK, hl.ARCHIVE, hl.MODE_FILE, os.environ.pop(ns.REGISTRY_ENV, None))
        hl.LOCK = self.root / "oos-heavy.lock"
        hl.ARCHIVE = self.root / "reclaimed"
        hl.MODE_FILE = self.root / "build_mode"
        self.strays: list[int] = []

    def tearDown(self):
        for pid in self.strays:
            try:
                os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        hl.LOCK, hl.ARCHIVE, hl.MODE_FILE, registry = self.saved
        if registry is not None:
            os.environ[ns.REGISTRY_ENV] = registry
        self.tmp.cleanup()

    def fake_mesen(self, name: str) -> tuple[int, Path]:
        pid = spawn_orphan()
        self.strays.append(pid)
        socket = self.root / f"mesen2-{name}.sock"
        write_status(socket, pid)
        return pid, socket

    def session(self, **kwargs) -> ns.NativeSession:
        kwargs.setdefault("deadline", 60)
        kwargs.setdefault("term_wait", 2)
        return ns.NativeSession("Unit Test", "native_session test", self.root / "run", **kwargs)

    def log_text(self) -> str:
        return (self.root / "run" / "session.log").read_text(encoding="utf-8")

    def test_teardown_stops_registered_pid_and_releases_lock(self):
        since = time.time()
        pid, socket = self.fake_mesen("a")
        with self.session() as session:
            self.assertEqual(hl.status()["state"], "held")
            self.assertEqual(session.register(socket, since=since, timeout=5), pid)
        self.assertFalse(alive(pid))
        self.assertEqual(hl.status()["state"], "free")
        self.assertIn("teardown: stopped 1 pids, lock released", self.log_text())
        self.assertFalse(ns.status_path(socket).exists())

    def test_unregistered_and_reused_pids_are_not_stopped(self):
        stranger, _ = self.fake_mesen("stranger")
        reused, _ = self.fake_mesen("reused")
        with self.session() as session:
            session.registry.add({"pid": reused, "pid_start": "Mon Jan  1 00:00:00 2001"})
        self.assertTrue(alive(stranger))
        self.assertTrue(alive(reused))
        self.assertEqual(session.teardown_result["reused"], 1)
        self.assertIn("teardown: stopped 0 pids, lock released", self.log_text())

    def test_teardown_preserves_a_replacement_socket(self):
        since = time.time()
        pid, endpoint = self.fake_mesen("replaced")
        with ipc.socket(ipc.AF_UNIX) as original, ipc.socket(ipc.AF_UNIX) as replacement:
            original.bind(str(endpoint))
            with self.session() as session:
                self.assertEqual(session.register(endpoint, since, 1), pid)
                endpoint.unlink()
                replacement.bind(str(endpoint))
            self.assertTrue(endpoint.is_socket())

    def test_library_reports_incomplete_teardown(self):
        with self.assertRaises(ns.CleanupError):
            with self.session() as session:
                session.registry.add({"pending": True, "since": time.time(),
                                      "socket": str(self.root / "never-started.sock")})
        self.assertFalse(session.teardown_result["clean"])

    def test_status_file_for_another_socket_older_or_non_mesen_process_is_refused(self):
        since = time.time()
        pid, socket = self.fake_mesen("mismatch")
        write_status(socket, pid, socket_field="/tmp/mesen2-someone-else.sock")
        older, older_socket = self.fake_mesen("older")
        stranger = spawn_orphan(shutil.which("sleep"))
        self.strays.append(stranger)
        stranger_socket = self.root / "mesen2-stranger.sock"
        write_status(stranger_socket, stranger)
        with self.assertRaises(ns.CleanupError), self.session() as session:
            with self.assertRaisesRegex(ns.LaunchError, "another socket"):
                session.register(socket, since=since, timeout=0.5)
            with self.assertRaisesRegex(ns.LaunchError, "before this launch"):
                session.register(older_socket, since=time.time() + 3600, timeout=0.5)
            with self.assertRaisesRegex(ns.LaunchError, "not a mesen process"):
                session.register(stranger_socket, since=since, timeout=0.5)
        for survivor in (pid, older, stranger):
            self.assertTrue(alive(survivor))
        self.assertEqual(session.registry.entries(), [])
        self.assertIn("pending launch still unidentified", self.log_text())

    def test_deadline_interrupts_and_tears_down(self):
        since = time.time()
        pid, socket = self.fake_mesen("deadline")
        with self.assertRaises(ns.SessionInterrupted) as caught:
            with self.session(deadline=0.5) as session:
                session.register(socket, since=since, timeout=5)
                time.sleep(10)
        self.assertEqual(caught.exception.exit_code, 124)
        self.assertFalse(alive(pid))
        self.assertEqual(hl.status()["state"], "free")
        self.assertIn("interrupted: deadline", self.log_text())

    def test_case_body_cannot_swallow_the_interrupt(self):
        cases = []
        with self.assertRaises(ns.SessionInterrupted):
            with self.session(deadline=0.3):
                for case in (1, 2, 3):
                    try:
                        cases.append(case)
                        time.sleep(5)
                    except Exception:
                        continue
        self.assertEqual(cases, [1])

    def test_cancelled_run_stops_the_command_and_owned_pids(self):
        case_script = self.root / "cases.py"
        marker = self.root / "cases.txt"
        case_script.write_text(textwrap.dedent(f"""
            import json, os, subprocess, sys, time
            from pathlib import Path
            for case in (1, 2, 3):
                with open({str(marker)!r}, "a") as out:
                    out.write(f"case {{case}} start\\n")
                since = time.time()
                fake = subprocess.Popen(["sleep", "120"], executable={str(FAKE_MESEN)!r},
                                        start_new_session=True,
                                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                socket = Path({str(self.root)!r}) / f"mesen2-case{{case}}.sock"
                socket.with_suffix(".status").write_text(
                    json.dumps({{"pid": fake.pid, "socketPath": str(socket)}}))
                subprocess.run([sys.executable, {str(SCRIPT)!r}, "register", "--registry",
                                os.environ[{ns.REGISTRY_ENV!r}], "--socket", str(socket),
                                "--since", str(since), "--timeout", "5"], check=True)
                time.sleep(60)
                with open({str(marker)!r}, "a") as out:
                    out.write(f"case {{case}} end\\n")
        """), encoding="utf-8")
        env = dict(os.environ, OOS_HEAVY_LOCK=str(hl.LOCK), OOS_HEAVY_LOCK_ARCHIVE=str(hl.ARCHIVE),
                   OOS_BUILD_MODE_FILE=str(hl.MODE_FILE))
        run_dir = self.root / "run"
        wrapper = subprocess.Popen(
            [sys.executable, str(SCRIPT), "run", "--owner", "Unit Test", "--purpose", "cancel demo",
             "--run-dir", str(run_dir), "--deadline", "120", "--", sys.executable, str(case_script)],
            env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        registry = run_dir / "owned_pids.jsonl"
        end = time.monotonic() + 20
        while time.monotonic() < end and not registry.exists():
            time.sleep(0.1)
        entries = ns.Registry(registry).entries()
        self.assertEqual(len(entries), 1)
        owned = entries[0]["pid"]
        self.strays.append(owned)
        self.assertTrue(alive(owned))
        self.assertEqual(hl.status()["state"], "held")

        wrapper.send_signal(signal.SIGTERM)
        self.assertEqual(wrapper.wait(timeout=40), 128 + signal.SIGTERM)
        self.assertFalse(alive(owned))
        self.assertEqual(hl.status()["state"], "free")
        self.assertEqual(marker.read_text(encoding="utf-8"), "case 1 start\n")
        log = (run_dir / "session.log").read_text(encoding="utf-8")
        self.assertIn("interrupted: signal SIGTERM", log)
        self.assertIn("teardown: stopped 1 pids, lock released", log)

    def test_mesen_that_comes_up_after_a_failed_register_is_stopped(self):
        since = time.time()
        socket = self.root / "mesen2-late.sock"
        with self.session() as session:
            with self.assertRaises(ns.LaunchError):
                session.register(socket, since=since, timeout=0.3)
            self.assertEqual(len(session.registry.pending()), 1)
            pid = spawn_orphan()
            self.strays.append(pid)
            write_status(socket, pid)
        self.assertFalse(alive(pid))
        self.assertIn(f"late registration: pid {pid}", self.log_text())
        self.assertIn("teardown: stopped 1 pids, lock released", self.log_text())

    def run_command(self, code, *, deadline=5, bootstrap=None):
        env = dict(os.environ, OOS_HEAVY_LOCK=str(hl.LOCK),
                   OOS_HEAVY_LOCK_ARCHIVE=str(hl.ARCHIVE),
                   OOS_BUILD_MODE_FILE=str(hl.MODE_FILE))
        # A shorter escalation window keeps the real SIGKILL fixture fast.
        runner = (f"import sys; sys.path.insert(0, {str(SCRIPT.parent)!r}); "
                  "import native_session as ns; ns.GROUP_WAIT = 0.15; "
                  + (bootstrap or "") + "sys.exit(ns.main(sys.argv[1:]))")
        return subprocess.run(
            [sys.executable, "-c", runner, "run", "--owner", "Unit Test",
             "--purpose", "group cleanup", "--run-dir", str(self.root / "run"),
             "--lane", "heavy", "--deadline", str(deadline), "--", sys.executable, "-c", code],
            env=env, capture_output=True, text=True, timeout=10)

    def test_run_drains_stubborn_group_after_success_failure_and_deadline(self):
        # Install SIGTERM ignore before reporting readiness. The command group
        # leader can then exit while the descendant still needs SIGKILL.
        descendant = ("import os,signal,time; "
                      "signal.signal(signal.SIGTERM, signal.SIG_IGN); "
                      "print(os.getpid(), flush=True); time.sleep(120)")
        for code in (0, 17, 124):
            with self.subTest(expected=code):
                marker = self.root / f"stray-{code}.pid"
                leader = textwrap.dedent(f"""
                    import subprocess, sys, time
                    from pathlib import Path
                    child = subprocess.Popen([sys.executable, "-c", {descendant!r}],
                                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
                    Path({str(marker)!r}).write_text(child.stdout.readline())
                    {"time.sleep(20)" if code == 124 else f"raise SystemExit({code})"}
                """)
                try:
                    result = self.run_command(leader, deadline=1 if code == 124 else 5)
                finally:
                    if marker.exists():
                        pid = int(marker.read_text())
                        if alive(pid):
                            self.strays.append(pid)
                self.assertEqual(result.returncode, code, result.stderr)
                self.assertIn("still running after SIGTERM", result.stderr)
                self.assertFalse(alive(pid))
                self.assertEqual(hl.status()["state"], "free")

    def test_run_fallback_observes_exit_before_reap(self):
        result = self.run_command(
            "raise SystemExit(23)",
            bootstrap="ns.os.__dict__.pop('WNOWAIT', None); ")
        self.assertEqual(result.returncode, 23, result.stderr)

    def test_run_reports_unresolved_launch_and_preserves_command_failure(self):
        script = textwrap.dedent(f"""
            import json, os, sys, time
            from pathlib import Path
            Path(os.environ[{ns.REGISTRY_ENV!r}]).write_text(json.dumps({{
                "pending": True, "since": time.time(), "socket": {str(self.root / "never.sock")!r},
                "instance": os.environ[{ns.INSTANCE_ENV!r}],
            }}) + chr(10))
        """)
        for code in (0, 17):
            with self.subTest(command_code=code):
                result = self.run_command(script + f"\nraise SystemExit({code})")
                self.assertEqual(result.returncode, code or 1, result.stderr)
                self.assertIn("pending launch still unidentified", result.stderr)
                self.assertIn("lock kept", result.stderr)
        self.assertEqual(ns.main(["teardown", "--owner", "Unit Test", "--registry",
                                 str(self.root / "run" / "owned_pids.jsonl")]), 1)

    def test_run_reports_unverified_cleanup_or_lock_release_refusal(self):
        for override in ("ns._stop_group = lambda *args: False; ",
                         "ns.heavy_lock.release = lambda *args, **kwargs: False; "):
            with self.subTest(override=override):
                self.assertEqual(self.run_command("pass", bootstrap=override).returncode, 1)
                self.assertEqual(self.run_command("raise SystemExit(17)", bootstrap=override).returncode, 17)

    def test_nested_close_does_not_stop_parent_pids(self):
        since = time.time()
        parent_pid, parent_socket = self.fake_mesen("parent")
        child_pid, child_socket = self.fake_mesen("child")
        with self.session(deadline=0) as parent:
            parent.register(parent_socket, since=since, timeout=5)
            with mock.patch.dict(os.environ, {ns.REGISTRY_ENV: str(parent.registry.path)}):
                with self.session(deadline=0) as child:
                    child.register(child_socket, since=since, timeout=5)
            self.assertTrue(alive(parent_pid))
            self.assertFalse(alive(child_pid))
        self.assertFalse(alive(parent_pid))

    def test_teardown_command_cleans_up_after_a_killed_wrapper(self):
        since = time.time()
        pid, socket = self.fake_mesen("killed")
        registry = self.root / "owned.jsonl"
        ns.register(ns.Registry(registry), socket, since, 5, "killed-run")
        self.assertEqual(ns.main(["teardown", "--registry", str(registry)]), 0)
        self.assertFalse(alive(pid))

    def test_teardown_refuses_another_owners_run_without_force_owner(self):
        since = time.time()
        pid, socket = self.fake_mesen("foreign")
        registry = self.root / "foreign.jsonl"
        instance = ns.records.new_session_id("Claude-D8", "probe")
        ns.records.start(instance, owner="Claude-D8", purpose="probe", lane="mesen",
                         run_dir=self.root / "d8", deadline=60, pid=os.getpid())
        ns.register(ns.Registry(registry), socket, since, 5, instance)
        with mock.patch.dict(os.environ, {"AGENT_NAME": "Claude-Other"}):
            self.assertEqual(ns.main(["teardown", "--registry", str(registry)]), 2)
            self.assertTrue(alive(pid))
            self.assertEqual(ns.main(["teardown", "--registry", str(registry),
                                      "--force-owner", "  "]), 2)
            self.assertTrue(alive(pid))
        os.environ.pop("AGENT_NAME", None)
        self.assertEqual(ns.main(["teardown", "--registry", str(registry)]), 2)
        self.assertTrue(alive(pid))
        self.assertEqual(ns.main(["teardown", "--registry", str(registry),
                                  "--owner", "claude-d8"]), 0)
        self.assertFalse(alive(pid))

    def test_teardown_force_owner_stops_another_owners_run(self):
        since = time.time()
        pid, socket = self.fake_mesen("forced")
        registry = self.root / "forced.jsonl"
        instance = ns.records.new_session_id("Claude-D8", "probe")
        ns.records.start(instance, owner="Claude-D8", purpose="probe", lane="mesen",
                         run_dir=self.root / "d8", deadline=60, pid=os.getpid())
        ns.register(ns.Registry(registry), socket, since, 5, instance)
        self.assertEqual(ns.main(["teardown", "--registry", str(registry), "--owner", "Claude-Other",
                                  "--force-owner", "owner session crashed, confirmed by scawful"]), 0)
        self.assertFalse(alive(pid))


    def test_mesen_run_cap_stops_own_run_and_releases_lock(self):
        # deadline 0 used to mean "no timer": one run held the lane for 26+ minutes.
        since = time.time()
        pid, socket = self.fake_mesen("capped")
        with mock.patch.object(hl, "MESEN_RUN_CAP", 0.5):
            with self.assertRaises(ns.SessionInterrupted) as caught:
                with self.session(deadline=0, lane="mesen") as session:
                    session.register(socket, since=since, timeout=5)
                    self.assertTrue(hl.read_owner()["expires_at"])
                    time.sleep(10)
        self.assertEqual(caught.exception.exit_code, 124)
        self.assertFalse(alive(pid))
        self.assertEqual(hl.status()["state"], "free")
        log = self.log_text()
        self.assertIn("deadline none capped to 0.5s", log)
        self.assertIn("interrupted: deadline 0.5s", log)
        self.assertIn("lock released", log)

    def test_mesen_max_run_raises_the_cap_and_is_logged(self):
        with mock.patch.object(hl, "MESEN_RUN_CAP", 1):
            session = self.session(deadline=5000, lane="mesen", max_run=3)
            self.assertEqual(session.deadline, 3)
            self.assertIn("run cap raised to 3s by --max-run", session.cap_note)
            self.assertEqual(self.session(deadline=0, lane="heavy").deadline, 0)

    def test_queue_command_lists_holder_and_line(self):
        with self.session():
            q = hl.queue_status("heavy")
            self.assertEqual(q["holders"][0]["owner"], "Unit Test")
            self.assertIn("native_session test", hl.format_queue(q))

    def test_disk_circuit_breaker_returns_exit_4_cleanly(self):
        run_dir = self.root / "run-low-disk"
        with mock.patch.dict(os.environ, {"OOS_HEAVY_SKIP_DISK_CHECK": "0"}), mock.patch.object(
            hl.shutil, "disk_usage", return_value=mock.Mock(free=int(12.5 * (1024 ** 3)))
        ):
            rc = ns.main([
                "run",
                "--owner", "Unit Test",
                "--purpose", "low disk check",
                "--run-dir", str(run_dir),
                "--lane", "heavy",
                "--",
                "/usr/bin/true",
            ])
        self.assertEqual(rc, 4)
        self.assertIn("disk circuit breaker", (run_dir / "session.log").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()

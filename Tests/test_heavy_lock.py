"""Process-exit observation and conservative heavy-lease regression checks."""

import importlib.util
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock


class HeavyLockProcessTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if os.name != "posix":
            raise unittest.SkipTest("heavy_lock uses POSIX process and lease APIs")
        path = Path(__file__).resolve().parents[1] / "Scripts/Agents/heavy_lock.py"
        spec = importlib.util.spec_from_file_location("heavy_lock_process_test", path)
        cls.heavy = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.heavy)

    def result(self, code=0, stdout="Thu Nov 5 01:00:00 2026\n"):
        return subprocess.CompletedProcess([], code, stdout, "")

    def test_live_identity_is_normalized(self):
        with mock.patch.object(self.heavy.os, "kill") as probe, mock.patch.object(
            self.heavy.subprocess, "run", return_value=self.result(stdout=" Thu  Nov 5 01:00:00 2026\n")
        ):
            self.assertEqual(self.heavy.process_start(12345), "Thu Nov 5 01:00:00 2026")
            probe.assert_called_once_with(12345, 0)

    def test_pid_absent_before_ps(self):
        with mock.patch.object(self.heavy.os, "kill", side_effect=ProcessLookupError), mock.patch.object(
            self.heavy.subprocess, "run"
        ) as inspect:
            self.assertIsNone(self.heavy.process_start(12345))
            inspect.assert_not_called()

    def test_permission_to_probe_still_uses_ps(self):
        with mock.patch.object(self.heavy.os, "kill", side_effect=PermissionError), mock.patch.object(
            self.heavy.subprocess, "run", return_value=self.result()
        ):
            self.assertEqual(self.heavy.process_start(12345), "Thu Nov 5 01:00:00 2026")

    def test_exit_between_probe_and_failed_ps(self):
        for result in (self.result(1, ""), self.result(0, ""), self.result(1, "old identity")):
            with self.subTest(result=result), mock.patch.object(
                self.heavy.os, "kill", side_effect=[None, ProcessLookupError()]
            ) as probe, mock.patch.object(self.heavy.subprocess, "run", return_value=result):
                self.assertIsNone(self.heavy.process_start(12345))
                self.assertEqual(probe.call_args_list, [mock.call(12345, 0)] * 2)

    def test_failed_ps_keeps_live_or_unknown_identity_protected(self):
        for second_probe in (None, PermissionError(), OSError("probe unavailable")):
            with self.subTest(second_probe=second_probe), mock.patch.object(
                self.heavy.os, "kill", side_effect=[None, second_probe]
            ), mock.patch.object(self.heavy.subprocess, "run", return_value=self.result(1, "")):
                with self.assertRaises(self.heavy.ProcessInspectionError):
                    self.heavy.process_start(12345)

    def test_unavailable_ps_remains_unknown(self):
        with mock.patch.object(self.heavy.os, "kill") as probe, mock.patch.object(
            self.heavy.subprocess, "run", side_effect=FileNotFoundError("ps unavailable")
        ):
            with self.assertRaises(self.heavy.ProcessInspectionError):
                self.heavy.process_start(12345)
            probe.assert_called_once_with(12345, 0)

    def test_unknown_identity_cannot_reclaim_lease(self):
        with tempfile.TemporaryDirectory(prefix="heavy-process-test-") as root:
            root = Path(root)
            lock = root / "heavy.lock"
            lock.mkdir()
            owner = json.dumps({"pid": 12345, "pid_start": "original identity", "token": "owned-token"})
            (lock / "owner").write_text(owner)
            with mock.patch.object(self.heavy, "ARCHIVE", root / "archive"), mock.patch.object(
                self.heavy.os, "kill"
            ), mock.patch.object(self.heavy.subprocess, "run", return_value=self.result(1, "")):
                self.assertIsNone(self.heavy._reclaim_if_stale(lock))
            self.assertEqual((lock / "owner").read_text(), owner)
            self.assertFalse((root / "archive").exists())

    def test_real_child_exit_between_probe_and_ps(self):
        # Reap our own child before the real ps call to reproduce the exit race.
        child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
        real_run = subprocess.run

        def exit_before_ps(*args, **kwargs):
            child.terminate()
            child.wait(timeout=5)
            return real_run(*args, **kwargs)

        try:
            with mock.patch.object(self.heavy.subprocess, "run", side_effect=exit_before_ps):
                self.assertIsNone(self.heavy.process_start(child.pid))
            self.assertIsNotNone(child.returncode)
        finally:
            if child.poll() is None:
                child.kill()
                child.wait(timeout=5)


class YazeBuildLaneTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if os.name != "posix":
            raise unittest.SkipTest("heavy_lock uses POSIX process and lease APIs")
        cls.script = Path(__file__).resolve().parents[1] / "Scripts/Agents/heavy_lock.py"
        spec = importlib.util.spec_from_file_location("heavy_lock_yaze_build_test", cls.script)
        cls.heavy = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.heavy)

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="heavy-yaze-build-test-")
        root = Path(self.tmp.name)
        env_patch = mock.patch.dict(os.environ, {"OOS_HEAVY_SKIP_DISK_CHECK": "1"})
        env_patch.start()
        self.addCleanup(env_patch.stop)
        self.saved = (
            self.heavy.LOCK,
            self.heavy.ARCHIVE,
            self.heavy.MESEN_LOCK,
            self.heavy.MESEN_ARCHIVE,
            self.heavy.YAZE_BUILD_LOCK,
            self.heavy.YAZE_BUILD_ARCHIVE,
            self.heavy.MODE_FILE,
        )
        self.heavy.LOCK = root / "heavy.lock"
        self.heavy.ARCHIVE = root / "heavy-reclaimed"
        self.heavy.MESEN_LOCK = root / "mesen.lock"
        self.heavy.MESEN_ARCHIVE = root / "mesen-reclaimed"
        self.heavy.YAZE_BUILD_LOCK = root / "yaze-build.lock"
        self.heavy.YAZE_BUILD_ARCHIVE = root / "yaze-build-reclaimed"
        self.heavy.MODE_FILE = root / "build_mode"

    def tearDown(self):
        (
            self.heavy.LOCK,
            self.heavy.ARCHIVE,
            self.heavy.MESEN_LOCK,
            self.heavy.MESEN_ARCHIVE,
            self.heavy.YAZE_BUILD_LOCK,
            self.heavy.YAZE_BUILD_ARCHIVE,
            self.heavy.MODE_FILE,
        ) = self.saved
        self.tmp.cleanup()

    def test_prune_survives_ticket_removed_after_glob(self):
        # A waiter that takes its slot (or prunes) removes its ticket between our glob
        # and our read; prune must skip it, not raise FileNotFoundError.
        qdir = self.heavy.queue_dir("heavy")
        qdir.mkdir(parents=True, exist_ok=True)
        gone = qdir / "00000000000000000001-deadbeef.json"
        gone.write_text("{}", encoding="utf-8")
        real_read = self.heavy._read_ticket

        def vanish(path):
            if path == gone:
                path.unlink()
                return None
            return real_read(path)

        with mock.patch.object(self.heavy, "_read_ticket", side_effect=vanish):
            self.assertEqual(self.heavy.tickets("heavy", prune=True), [])
        self.assertFalse(gone.exists())

    def test_yaze_build_lane_defaults_and_strict_single_slot(self):
        self.assertIn("yaze-build", self.heavy.LANES)
        self.assertEqual(self.heavy.DEFAULT_YAZE_BUILD_LOCK, Path("/tmp/oos-yaze-build.lock"))
        self.assertEqual(self.heavy.YAZE_BUILD_SLOTS, {"laptop": 1, "desk": 1})
        self.assertEqual(self.heavy.slot_paths(lane="yaze-build"), [self.heavy.YAZE_BUILD_LOCK])

    def test_yaze_build_strictly_one_holder_even_in_desk_mode(self):
        self.heavy.set_mode("desk")
        heavy_tok = self.heavy.acquire("agent-heavy", "rom build", lane="heavy")
        self.assertIsNotNone(heavy_tok)
        try:
            tok1 = self.heavy.acquire("agent-yaze-1", "local mac yaze build", lane="yaze-build")
            self.assertIsNotNone(tok1)
            st = self.heavy.status(lane="yaze-build")
            self.assertEqual((st["lane"], st["mode"], st["capacity"], st["held"], st["state"]),
                             ("yaze-build", "desk", 1, 1, "held"))
            # Second concurrent local Mac Yaze build must be refused even in desk mode.
            self.assertIsNone(
                self.heavy.acquire("agent-yaze-2", "second mac yaze build", wait=0, lane="yaze-build")
            )
            all_st = self.heavy.status(lane="all")
            self.assertIn("yaze-build", all_st["lanes"])
            self.assertEqual(all_st["lanes"]["yaze-build"]["state"], "held")
            self.assertTrue(self.heavy.release(tok1, lane="yaze-build"))
            self.assertEqual(self.heavy.status(lane="yaze-build")["state"], "free")
        finally:
            self.heavy.release(heavy_tok, lane="heavy")

    def test_yaze_build_reclaims_dead_owner_and_cli_roundtrip(self):
        proc = subprocess.Popen(["/usr/bin/true"])
        proc.wait()
        self.heavy.YAZE_BUILD_LOCK.mkdir()
        (self.heavy.YAZE_BUILD_LOCK / "owner").write_text(
            json.dumps({"owner": "crashed-builder", "token": "dead", "pid": proc.pid}),
            encoding="utf-8",
        )
        env = dict(
            os.environ,
            OOS_HEAVY_LOCK=str(self.heavy.LOCK),
            OOS_MESEN_LOCK=str(self.heavy.MESEN_LOCK),
            OOS_YAZE_BUILD_LOCK=str(self.heavy.YAZE_BUILD_LOCK),
            OOS_YAZE_BUILD_LOCK_ARCHIVE=str(self.heavy.YAZE_BUILD_ARCHIVE),
            OOS_BUILD_MODE_FILE=str(self.heavy.MODE_FILE),
        )
        run = lambda *a: subprocess.run(
            [sys.executable, str(self.script), *a], env=env, capture_output=True, text=True
        )
        self.heavy.set_mode("desk")
        got = run("acquire", "--lane", "yaze-build", "--owner", "builder-1", "--purpose", "mac-ai",
                  "--pid", str(os.getpid()))
        self.assertEqual(got.returncode, 0, got.stderr)
        token = got.stdout.strip()
        self.assertTrue(list(self.heavy.YAZE_BUILD_ARCHIVE.glob("*-owner.json")))
        busy = run("acquire", "--lane", "yaze-build", "--owner", "builder-2", "--purpose", "mac-ai",
                   "--wait", "0")
        self.assertEqual(busy.returncode, 3)
        status_out = json.loads(run("status", "--lane", "all").stdout)
        self.assertEqual(status_out["lanes"]["yaze-build"]["capacity"], 1)
        self.assertEqual(status_out["lanes"]["yaze-build"]["state"], "held")
        rel = run("release", "--lane", "yaze-build", "--token", token)
        self.assertEqual(rel.returncode, 0, rel.stderr)
        self.assertEqual(json.loads(run("status", "--lane", "yaze-build").stdout)["state"], "free")


class HeavyLockRunWrapperTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if os.name != "posix":
            raise unittest.SkipTest("heavy_lock uses POSIX process and lease APIs")
        cls.script = Path(__file__).resolve().parents[1] / "Scripts/Agents/heavy_lock.py"
        spec = importlib.util.spec_from_file_location("heavy_lock_run_wrapper_test", cls.script)
        cls.heavy = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.heavy)

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="heavy-run-wrapper-test-")
        root = Path(self.tmp.name)
        env_patch = mock.patch.dict(os.environ, {"OOS_HEAVY_SKIP_DISK_CHECK": "1"})
        env_patch.start()
        self.addCleanup(env_patch.stop)
        self.saved = (
            self.heavy.LOCK,
            self.heavy.ARCHIVE,
            self.heavy.YAZE_BUILD_LOCK,
            self.heavy.YAZE_BUILD_ARCHIVE,
            self.heavy.MODE_FILE,
        )
        self.heavy.LOCK = root / "heavy.lock"
        self.heavy.ARCHIVE = root / "heavy-reclaimed"
        self.heavy.YAZE_BUILD_LOCK = root / "yaze-build.lock"
        self.heavy.YAZE_BUILD_ARCHIVE = root / "yaze-build-reclaimed"
        self.heavy.MODE_FILE = root / "build_mode"

    def tearDown(self):
        (
            self.heavy.LOCK,
            self.heavy.ARCHIVE,
            self.heavy.YAZE_BUILD_LOCK,
            self.heavy.YAZE_BUILD_ARCHIVE,
            self.heavy.MODE_FILE,
        ) = self.saved
        self.tmp.cleanup()

    def _env(self):
        return dict(
            os.environ,
            OOS_HEAVY_LOCK=str(self.heavy.LOCK),
            OOS_HEAVY_LOCK_ARCHIVE=str(self.heavy.ARCHIVE),
            OOS_YAZE_BUILD_LOCK=str(self.heavy.YAZE_BUILD_LOCK),
            OOS_YAZE_BUILD_LOCK_ARCHIVE=str(self.heavy.YAZE_BUILD_ARCHIVE),
            OOS_BUILD_MODE_FILE=str(self.heavy.MODE_FILE),
        )

    def test_acquire_without_pid_lapses_when_subshell_exits_and_explicit_pid_survives(self):
        env = self._env()
        lapsed = subprocess.run(
            [
                "/bin/sh",
                "-c",
                '"$1" "$2" acquire --owner subshell --purpose lapse-demo; rc=$?; exit "$rc"',
                "sh",
                sys.executable,
                str(self.script),
            ],
            env=env,
            capture_output=True,
            text=True,
        )
        self.assertEqual(lapsed.returncode, 0, lapsed.stderr)
        st = self.heavy.status(lane="heavy")
        self.assertEqual(st["state"], "stale")
        self.assertIn("has exited", st["reason"])

        pinned = subprocess.run(
            [
                "/bin/sh",
                "-c",
                '"$1" "$2" acquire --owner pinned --purpose live-pid --pid "$3"; rc=$?; exit "$rc"',
                "sh",
                sys.executable,
                str(self.script),
                str(os.getpid()),
            ],
            env=env,
            capture_output=True,
            text=True,
        )
        self.assertEqual(pinned.returncode, 0, pinned.stderr)
        token = pinned.stdout.strip()
        try:
            self.assertEqual(self.heavy.status(lane="heavy")["state"], "held")
            self.assertEqual(self.heavy.read_owner(lane="heavy")["pid"], os.getpid())
        finally:
            rel = subprocess.run(
                [sys.executable, str(self.script), "release", "--token", token],
                env=env,
                capture_output=True,
                text=True,
            )
            self.assertEqual(rel.returncode, 0, rel.stderr)
        self.assertEqual(self.heavy.status(lane="heavy")["state"], "free")

    def test_run_wrapper_holds_yaze_build_lane_and_releases_on_child_kill(self):
        env = self._env()
        proc = subprocess.Popen(
            [
                sys.executable,
                str(self.script),
                "run",
                "--lane",
                "yaze-build",
                "--owner",
                "builder",
                "--purpose",
                "compile",
                "--",
                sys.executable,
                "-c",
                "import os, time; print(os.getpid(), flush=True); time.sleep(60)",
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            env=env,
        )
        try:
            child_pid = int(proc.stdout.readline().strip())
            st = self.heavy.status(lane="yaze-build")
            self.assertEqual(st["state"], "held")
            self.assertEqual(st["owner"]["pid"], proc.pid)
            busy = subprocess.run(
                [
                    sys.executable,
                    str(self.script),
                    "run",
                    "--lane",
                    "yaze-build",
                    "--owner",
                    "builder-2",
                    "--purpose",
                    "blocked",
                    "--wait",
                    "0",
                    "--",
                    sys.executable,
                    "-c",
                    "pass",
                ],
                capture_output=True,
                text=True,
                env=env,
            )
            self.assertEqual(busy.returncode, 3)
            os.kill(child_pid, signal.SIGKILL)
            self.assertEqual(proc.wait(timeout=10), 128 + signal.SIGKILL)
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait(timeout=5)
            for stream in (proc.stdout, proc.stderr):
                if stream is not None:
                    stream.close()
        self.assertEqual(self.heavy.status(lane="yaze-build")["state"], "free")

    def test_run_wrapper_sigkill_keeps_yaze_build_lock_held_until_child_exits(self):
        env = self._env()
        proc = subprocess.Popen(
            [
                sys.executable,
                str(self.script),
                "run",
                "--lane",
                "yaze-build",
                "--owner",
                "builder",
                "--purpose",
                "sigkill-compile",
                "--",
                sys.executable,
                "-c",
                "import os, time; print(os.getpid(), flush=True); time.sleep(60)",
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
            self.assertTrue(line, "child produced no output")
            child_pid = int(line)
            child_start = self.heavy.process_start(child_pid)
            self.assertIsNotNone(child_start)
            deadline = time.monotonic() + 5.0
            owner = None
            while time.monotonic() < deadline:
                owner = self.heavy.read_owner(lane="yaze-build")
                if owner and owner.get("child_pid") == child_pid:
                    break
                time.sleep(0.02)
            self.assertIsNotNone(owner)
            self.assertEqual(owner.get("child_pid"), child_pid)
            os.kill(proc.pid, signal.SIGKILL)
            self.assertEqual(proc.wait(timeout=10), -signal.SIGKILL)
            self.assertEqual(self.heavy.status(lane="yaze-build")["state"], "held")
            busy = subprocess.run(
                [
                    sys.executable,
                    str(self.script),
                    "run",
                    "--lane",
                    "yaze-build",
                    "--owner",
                    "builder-2",
                    "--purpose",
                    "blocked-mid-build",
                    "--wait",
                    "0",
                    "--",
                    sys.executable,
                    "-c",
                    "pass",
                ],
                capture_output=True,
                text=True,
                env=env,
            )
            self.assertEqual(busy.returncode, 3)
            os.kill(child_pid, signal.SIGKILL)
            reap_deadline = time.monotonic() + 5.0
            while time.monotonic() < reap_deadline:
                try:
                    if self.heavy.process_start(child_pid) != child_start:
                        break
                except self.heavy.ProcessInspectionError:
                    pass
                time.sleep(0.02)
            self.assertNotEqual(self.heavy.process_start(child_pid), child_start)
            self.assertEqual(self.heavy.status(lane="yaze-build")["state"], "stale")
            after = subprocess.run(
                [
                    sys.executable,
                    str(self.script),
                    "run",
                    "--lane",
                    "yaze-build",
                    "--owner",
                    "builder-2",
                    "--purpose",
                    "after-orphan-exit",
                    "--wait",
                    "0",
                    "--",
                    sys.executable,
                    "-c",
                    "pass",
                ],
                capture_output=True,
                text=True,
                env=env,
            )
            self.assertEqual(after.returncode, 0, after.stderr)
            self.assertEqual(self.heavy.status(lane="yaze-build")["state"], "free")
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait(timeout=5)
            if child_pid is not None and child_start is not None:
                try:
                    if self.heavy.process_start(child_pid) == child_start:
                        os.kill(child_pid, signal.SIGKILL)
                except (OSError, self.heavy.ProcessInspectionError):
                    pass
            for stream in (proc.stdout, proc.stderr):
                if stream is not None:
                    stream.close()


class HeavyLockDiskCircuitBreakerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if os.name != "posix":
            raise unittest.SkipTest("heavy_lock uses POSIX process and lease APIs")
        cls.script = Path(__file__).resolve().parents[1] / "Scripts/Agents/heavy_lock.py"
        spec = importlib.util.spec_from_file_location("heavy_lock_disk_test", cls.script)
        cls.heavy = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.heavy)

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="heavy-disk-test-")
        root = Path(self.tmp.name)
        self.saved = (
            self.heavy.LOCK,
            self.heavy.ARCHIVE,
            self.heavy.MODE_FILE,
        )
        self.heavy.LOCK = root / "heavy.lock"
        self.heavy.ARCHIVE = root / "heavy-reclaimed"
        self.heavy.MODE_FILE = root / "build_mode"

    def tearDown(self):
        self.heavy.LOCK, self.heavy.ARCHIVE, self.heavy.MODE_FILE = self.saved
        self.tmp.cleanup()

    def test_low_disk_fails_fast_and_opt_out_env_bypasses(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop(self.heavy.SKIP_DISK_CHECK_ENV, None)
            with mock.patch.object(self.heavy, "free_space_gib", return_value=25.5):
                with self.assertRaises(self.heavy.InsufficientDiskSpaceError) as ctx:
                    self.heavy.acquire("agent-1", "bundle copy", wait=0, lane="heavy")
                self.assertIn("25.5 GiB", str(ctx.exception))
                self.assertIn("40 GiB", str(ctx.exception))
                self.assertIn("daily_storage_guard.py", str(ctx.exception))
                self.assertFalse(self.heavy.LOCK.exists())

            # Bypass via opt-out env var allows acquire even under floor.
            with mock.patch.dict(os.environ, {self.heavy.SKIP_DISK_CHECK_ENV: "1"}), mock.patch.object(
                self.heavy, "free_space_gib", return_value=5.0
            ):
                tok = self.heavy.acquire("agent-1", "test bypass", wait=0, lane="heavy")
                self.assertIsNotNone(tok)
                self.assertTrue(self.heavy.release(tok, lane="heavy"))

    def test_above_floor_control_succeeds(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop(self.heavy.SKIP_DISK_CHECK_ENV, None)
            with mock.patch.object(self.heavy, "free_space_gib", return_value=120.0):
                tok = self.heavy.acquire("agent-1", "ok build", wait=0, lane="heavy")
                self.assertIsNotNone(tok)
                self.assertTrue(self.heavy.release(tok, lane="heavy"))

    def test_cli_acquire_and_run_return_exit_4_without_spawning_child(self):
        marker = Path(self.tmp.name) / "child-ran"
        base_env = dict(
            os.environ,
            OOS_HEAVY_LOCK=str(self.heavy.LOCK),
            OOS_HEAVY_LOCK_ARCHIVE=str(self.heavy.ARCHIVE),
            OOS_BUILD_MODE_FILE=str(self.heavy.MODE_FILE),
            OOS_HEAVY_MIN_FREE_GIB="999999999",
        )
        base_env.pop(self.heavy.SKIP_DISK_CHECK_ENV, None)

        acq = subprocess.run(
            [sys.executable, str(self.script), "acquire", "--owner", "a", "--purpose", "p", "--pid", str(os.getpid())],
            env=base_env,
            capture_output=True,
            text=True,
        )
        self.assertEqual(acq.returncode, self.heavy.DISK_EXIT_CODE)
        self.assertIn("disk circuit breaker", acq.stderr)

        ran = subprocess.run(
            [
                sys.executable,
                str(self.script),
                "run",
                "--owner",
                "a",
                "--purpose",
                "p",
                "--",
                sys.executable,
                "-c",
                f"from pathlib import Path; Path({str(marker)!r}).write_text('ran')",
            ],
            env=base_env,
            capture_output=True,
            text=True,
        )
        self.assertEqual(ran.returncode, self.heavy.DISK_EXIT_CODE)
        self.assertIn("disk circuit breaker", ran.stderr)
        self.assertFalse(marker.exists())

        # With opt-out env var, CLI run proceeds cleanly.
        bypass_env = dict(base_env, **{self.heavy.SKIP_DISK_CHECK_ENV: "1"})
        ok = subprocess.run(
            [
                sys.executable,
                str(self.script),
                "run",
                "--owner",
                "a",
                "--purpose",
                "p",
                "--",
                sys.executable,
                "-c",
                f"from pathlib import Path; Path({str(marker)!r}).write_text('ran')",
            ],
            env=bypass_env,
            capture_output=True,
            text=True,
        )
        self.assertEqual(ok.returncode, 0, ok.stderr)
        self.assertTrue(marker.exists())

    def test_scene_director_and_cli_exit_4_on_low_disk(self):
        agents_dir = str(Path(__file__).resolve().parents[1] / "Scripts" / "Agents")
        if agents_dir not in sys.path:
            sys.path.insert(0, agents_dir)
        import scene as scene_cli
        from scene_director import runner as sd_runner

        fake_hl = mock.Mock()
        fake_hl.QUEUE_POLL = 0.01
        fake_hl.run_cap.return_value = (0, None)
        fake_hl.InsufficientDiskSpaceError = self.heavy.InsufficientDiskSpaceError
        fake_hl.acquire.side_effect = self.heavy.InsufficientDiskSpaceError("disk circuit breaker (mesen lane): low")

        with mock.patch.object(sd_runner, "_load_heavy_lock", return_value=fake_hl):
            with self.assertRaises(sd_runner.DiskSpaceError):
                sd_runner._acquire_lane_lock("owner", "purpose", "mesen")

        scene_file = Path(self.tmp.name) / "dummy.scene.json"
        scene_file.write_text("{}", encoding="utf-8")
        fake_rom = Path(self.tmp.name) / "dummy.sfc"
        fake_rom.write_bytes(b"rom")

        with mock.patch.object(scene_cli, "load_scene", return_value=mock.Mock(name="dummy")), \
                mock.patch.object(sd_runner, "run_scene", side_effect=sd_runner.DiskSpaceError("low disk")):
            rc_run = scene_cli.main(["run", str(scene_file), "--rom", str(fake_rom)])
        self.assertEqual(rc_run, 4)

        with mock.patch.object(scene_cli, "load_scene", return_value=mock.Mock(name="dummy")), \
                mock.patch.object(sd_runner, "run_batch", side_effect=sd_runner.DiskSpaceError("low disk")):
            rc_batch = scene_cli.main(["batch", str(scene_file), "--rom", str(fake_rom)])
        self.assertEqual(rc_batch, 4)


if __name__ == "__main__":
    unittest.main()

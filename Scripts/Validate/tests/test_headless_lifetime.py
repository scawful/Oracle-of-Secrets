"""The shared launcher must reap its own child even if an episode drops its socket."""

import hashlib
import os
import json
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest

REPO = Path(__file__).resolve().parents[3]
LAUNCHER = REPO / "Scripts/Mesen2/mesen2_launch_instance.sh"
SUPERVISOR = REPO / "Scripts/Mesen2/headless_lifetime.py"
FAKE = """#!/usr/bin/env python3
import json, os, signal, socket, time
from pathlib import Path
signal.signal(signal.SIGTERM, signal.SIG_IGN)
sock = socket.socket(socket.AF_UNIX)
sock.bind(os.environ['MESEN2_SOCKET_PATH'])
Path(os.environ['MESEN2_HOME'], 'pid').write_text(str(os.getpid()))
endpoint = Path(os.environ['MESEN2_SOCKET_PATH'])
endpoint.with_suffix('.status').write_text(json.dumps({'socketPath': str(endpoint), 'pid': os.getpid()}))
while True:
    time.sleep(60)
"""


class HeadlessLifetimeTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir="/tmp")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.home = self.root / "private profile"
        self.home.mkdir()
        (self.home / "settings.json").write_text('{"Input": {}, "Preferences": {}}')
        self.socket = self.root / "endpoint.sock"
        self.app = self.root / "Mesen.app"
        self.binary = self.app / "Contents/MacOS/Mesen"
        self.binary.parent.mkdir(parents=True)
        self.binary.write_text(FAKE)
        self.binary.chmod(0o755)

    def wait_for_exit(self, pid, timeout=8):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                return
            time.sleep(0.05)
        self.fail(f"owned child {pid} survived teardown")

    def launch(self, owner=None):
        rom = self.root / "fixture.sfc"
        rom.touch()
        rom_sha = hashlib.sha256(rom.read_bytes()).hexdigest()
        project = self.root / "project.yaze"
        project.write_text("[files]\nrom_filename=fixture.sfc\n[build]\nbuild_target=fixture.sfc\n")
        selection = self.root / "gameplay_cartridge.json"
        selection.write_text(json.dumps({
            "version": 1,
            "current": {
                "project": str(project),
                "editable": str(rom),
                "editable_sha256": rom_sha,
                "playable": str(rom),
                "playable_sha256": rom_sha,
            },
        }))
        instance = f"lifetime-{self.root.name}"
        log = Path("/tmp") / f"mesen2_{instance}.log"
        self.addCleanup(log.unlink, missing_ok=True)
        env = dict(os.environ, OOS_NATIVE_SESSIONS_DIR=str(self.root / "records"),
                   OOS_GAMEPLAY_SELECTION=str(selection),
                   OOS_NATIVE_SPECTATE="0", OOS_NATIVE_RECORD="0")
        env.pop("OOS_GAMEPLAY_LANE", None)
        env.pop("OOS_NATIVE_SESSION_REGISTRY", None)
        env.pop("OOS_NATIVE_SESSION_OWNER_PID", None)
        if owner is not None:
            env["OOS_NATIVE_SESSION_OWNER_PID"] = str(owner)
        result = subprocess.run(
            ["bash", str(LAUNCHER), "--headless", "--no-register", "--no-save-settings",
             "--no-copy-settings", "--instance", instance, "--socket", str(self.socket),
             "--home", str(self.home), "--rom", str(rom), "--app", str(self.app)],
            env=env, capture_output=True, text=True, timeout=12,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(f"export MESEN2_SOCKET_PATH={self.socket}", result.stdout.splitlines())
        pid = int((self.home / "pid").read_text())
        self.assertIn(f"Headless PID: {pid}\n", result.stdout)
        return pid

    def test_unwrapped_owned_child_is_visible_and_cleared_when_it_exits(self):
        pid = self.launch()
        records = self.root / "records"
        try:
            end = time.monotonic() + 5
            record = {}
            while time.monotonic() < end:
                paths = list(records.glob("*.json"))
                if paths:
                    record = json.loads(paths[0].read_text())
                    if record.get("mesens"):
                        break
                time.sleep(0.05)
            self.assertEqual(record.get("state"), "running")
            self.assertEqual(record.get("ownership"), "headless_supervisor")
            self.assertEqual(record["mesens"][0]["pid"], pid)
        finally:
            shutil.rmtree(self.home)
            self.wait_for_exit(pid)
        end = time.monotonic() + 5
        while time.monotonic() < end:
            record = json.loads(paths[0].read_text())
            if record.get("teardown"):
                break
            time.sleep(0.05)
        self.assertTrue(record["teardown"]["clean"])
        self.assertEqual(record["teardown"]["child_pid"], pid)

    def test_removed_endpoint_reaps_child_and_preserves_replacement(self):
        self.binary.write_text(FAKE.replace(
            "signal.SIG_IGN", "lambda *_: Path(os.environ['MESEN2_SOCKET_PATH']).unlink()"))
        pid = self.launch()
        self.socket.unlink()
        with socket.socket(socket.AF_UNIX) as replacement:
            replacement.bind(str(self.socket))
            self.wait_for_exit(pid)
            self.assertTrue(self.socket.is_socket())

    def test_removed_profile_reaps_child_with_socket_still_present(self):
        pid = self.launch()
        shutil.rmtree(self.home)
        self.wait_for_exit(pid)

    def test_wrapper_exit_reaps_child_with_both_paths_still_present(self):
        with subprocess.Popen([sys.executable, "-c", "import time; time.sleep(15)"]) as owner:
            try:
                pid = self.launch(owner.pid)
            finally:
                owner.terminate()
        self.wait_for_exit(pid)

    def test_failed_startup_reaps_unbound_child(self):
        env = dict(os.environ, MESEN2_HOME=str(self.home), MESEN2_SOCKET_PATH=str(self.socket))
        pidfile = self.home / "pid"
        command = "import os,sys,time; open(sys.argv[1],'w').write(str(os.getpid())); time.sleep(60)"
        result = subprocess.run(
            [sys.executable, "-c", "import headless_lifetime as h, sys; "
             "h.supervise(sys.argv[1:], startup_timeout=0.5)",
             sys.executable, "-c", command, str(pidfile)],
            env=env, cwd=SUPERVISOR.parent, capture_output=True, text=True, timeout=5,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("startup timed out", result.stderr)
        self.wait_for_exit(int(pidfile.read_text()))

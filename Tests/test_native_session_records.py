"""Session records, profile trim, stale-endpoint gc and the pinned agent runtime."""
import base64
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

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


    def test_driver_can_update_live_progress_inside_existing_record(self):
        code = (
            "import os,pathlib,subprocess,sys;"
            "run=pathlib.Path(os.environ['OOS_NATIVE_SESSION_RUN_DIR']);"
            f"tool={str(NATIVE)!r};"
            "subprocess.run([sys.executable,tool,'progress','--step','Crossing Ranch',"
            "'--recording',str(run/'movie.avi')],check=True)"
        )
        proc, records, run_dir = self.run_session(code)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(records[0]["progress"]["step"], "Crossing Ranch")
        self.assertEqual(records[0]["recording"]["path"], str((run_dir / "movie.avi").resolve()))

    def test_detached_command_cannot_capture_target_by_socket_environment(self):
        proc = subprocess.run(
            [sys.executable, str(NATIVE), "bookmark", "Lon Lon Ranch"],
            env=dict(self.env, MESEN2_SOCKET_PATH="/tmp/mesen2-oos-rc-play.sock"),
            capture_output=True, text=True,
        )
        self.assertEqual(proc.returncode, 1)
        self.assertIn("owning native_session.py", proc.stderr)


class BookmarkCaptureTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.binary = self.root / "Mesen"
        self.binary.write_bytes(b"executable")
        self.evidence = load("native_evidence_test", REPO / "Scripts/Agents/native_evidence.py")

    def client(self, after=100):
        frames = iter([100, after, after])
        scene = {"game": {"mode": 9}, "link": {"x": 402, "y": 618}}
        def send(command, params, timeout):
            if command == "STATE":
                result = {"paused": True, "frame": next(frames)}
            elif command == "ROMINFO":
                result = {"sha1": "1" * 40, "format": "Sfc"}
            elif command == "GAMESTATE":
                result = scene
            elif command == "SCREENSHOT":
                result = base64.b64encode(self.evidence.PNG + b"fake image").decode()
            elif command == "SAVESTATE":
                Path(params["path"]).write_bytes(b"real state placeholder")
                result = {}
            else:
                raise AssertionError(command)
            return {"success": True, "data": result}
        class Client:
            send_command = staticmethod(send)
        return Client()

    def capture(self, client):
        return self.evidence.bookmark(
            client, self.root / "bookmarks", name="Lon Lon Ranch", provenance="fixture",
            session={"id": "owned", "owner": "tester"},
            endpoint={"binary": str(self.binary), "runtime": "fixture"}, at="2026-11-24T12:00:00Z",
            still_owned=lambda: True,
        )

    def test_bookmark_pair_has_native_identity_digests_and_provenance(self):
        result = self.capture(self.client())
        row = json.loads(result.read_text())
        self.assertEqual((row["frame"], row["provenance"], row["scene"]["x"]),
                         (100, "fixture", 402))
        for field in ("screenshot", "state"):
            path = result.parent / row[field]["path"]
            self.assertEqual(self.evidence.artifact(path), {k: v for k, v in row[field].items() if k != "format"})

    def test_frame_change_rolls_back_capture(self):
        with self.assertRaisesRegex(ValueError, "frame changed"):
            self.capture(self.client(after=101))
        self.assertEqual(list((self.root / "bookmarks").iterdir()), [])

    def test_paused_recording_resamples_pixels_and_identity_without_spending_history(self):
        native = load("paused_recording", NATIVE)
        timeline = native.EndpointRecording(self.root / "observations")
        state = {"paused": True, "frame": 98}
        rom = {"sha1": "1" * 40, "filename": "first.sfc"}
        pixels = [native.evidence.PNG + b"first"]
        commands = []

        def send(name, params, timeout):
            commands.append(name)
            result = {"ROMINFO": dict(rom), "STATE": dict(state),
                      "SCREENSHOT": base64.b64encode(pixels[0]).decode()}[name]
            return {"success": True, "data": result}

        client = SimpleNamespace(send_command=send)
        self.assertEqual(timeline.observe(client, 0)["rom"], rom)
        for now in range(10, 120, 10):
            self.assertIsNone(timeline.observe(client, now))
        self.assertEqual(commands.count("SCREENSHOT"), 2)
        self.assertEqual(timeline.number, 1)

        pixels[0] += b"edit at same frame"
        self.assertEqual(timeline.observe(client, 120)["sample_number"], 2)
        rom.update(sha1="2" * 40, filename="replacement.sfc")
        self.assertEqual(timeline.observe(client, 180)["rom"], rom)
        state["paused"] = False
        self.assertEqual(timeline.observe(client, 190)["sample_number"], 4)
        state.update(frame=1, paused=True)
        self.assertEqual(timeline.observe(client, 200)["frame"], 1)

    def test_closed_socket_retries_without_shutdown_noise_and_reports_persistent_failure(self):
        native = load("recording_disconnect", NATIVE)
        tick = [0]
        owned = {"pid": 1, "socket": "/tmp/recording-test.sock"}
        missing = {"pid": 2, "socket": "/tmp/missing-test.sock"}
        checks, logs = [], []
        session = SimpleNamespace(registry=SimpleNamespace(entries=lambda: [owned, missing]),
                                  run_dir=self.root, instance="test", log=logs.append)
        for duration in (1, 6):
            tick[0] = 0
            checks.clear()
            logs.clear()
            stop = SimpleNamespace(is_set=lambda: tick[0] >= duration,
                                   wait=lambda _: tick.__setitem__(0, tick[0] + 1))
            def owns(entry):
                checks.append(entry["pid"])
                return entry == owned
            with (patch.object(native, "owns_endpoint", side_effect=owns),
                  patch.object(native.evidence, "connect", side_effect=ConnectionRefusedError("socket closed")),
                  patch.object(native.time, "monotonic", side_effect=lambda: tick[0])):
                native.record_samples(session, stop)
            self.assertEqual(len(logs), int(duration > 1))
            self.assertEqual(checks.count(2), 1)


    def test_old_runtime_scene_fallback_reads_wram_consistently(self):
        ram = bytearray(162)
        ram[0x10], ram[0x8A], ram[0xA0] = 9, 0x58, 0x4A
        ram[0x22:0x24] = (402).to_bytes(2, "little")
        calls = []

        class Client:
            def send_command(self, command, params, timeout):
                calls.append(command)
                if command == "GAMESTATE":
                    return {"success": False}
                return {"success": True, "data": ram.hex()}

        client = Client()
        a = self.evidence.game_observation(client)
        b = self.evidence.game_observation(client, wram=True)
        self.assertEqual(a, b)
        self.assertEqual(calls, ["GAMESTATE", "READBLOCK", "READBLOCK"])
        self.assertEqual((a["game"]["overworld_area"], a["link"]["x"]), (0x58, 402))

    def test_default_sample_retains_png_and_identifies_non_atomic_observation(self):
        target = self.root / "recording"
        row = self.evidence.sample(self.client(), target, 1, "2026-11-24T12:00:00Z")
        self.assertEqual(row["kind"], "non_atomic_sample")
        self.assertEqual(json.loads((target / "samples.jsonl").read_text()), row)
        self.assertTrue((target / row["image"]).read_bytes().startswith(self.evidence.PNG))


    def test_owner_keeps_sampling_with_bounded_files_after_history_fills(self):
        native = load("native_recording_test", NATIVE)
        record = {}
        indexes = []
        socket = "/tmp/mesen2-test.sock"
        current = 0

        def update(instance, mutate):
            mutate(record)
            indexes.append(dict(record["recording"]))

        def send(command, params, timeout):
            if command == "ROMINFO":
                data = {"sha1": "1" * 40}
            elif command == "STATE":
                data = {"frame": 100 + current}
            elif command == "SCREENSHOT":
                data = base64.b64encode(native.evidence.PNG + bytes([current])).decode()
            else:
                self.fail(f"Unexpected active command: {command}")
            return {"success": True, "data": data}

        def wait(seconds):
            nonlocal current
            current += 1

        stop = SimpleNamespace(is_set=lambda: current == 5, wait=wait)
        session = SimpleNamespace(
            registry=SimpleNamespace(entries=lambda: [{"pid": 42, "socket": socket}]),
            run_dir=self.root, instance="test", log=self.fail,
        )
        with (patch.object(native, "owns_endpoint", return_value=True),
              patch.object(native.records, "update", side_effect=update),
              patch.object(native.evidence, "connect", return_value=SimpleNamespace(send_command=send)),
              patch.object(native.evidence, "SAMPLE_LIMIT", 2),
              patch.object(native.time, "monotonic", side_effect=lambda: current * 10.0)):
            native.record_samples(session, stop)

        self.assertEqual([row["frame"] for row in indexes], [100, 101, 102, 103, 104])
        self.assertEqual([row["retention"] for row in indexes], ["archived"] * 2 + ["live_only"] * 3)
        latest = record["native_samples"][socket]
        self.assertEqual(latest, record["recording"])
        archive = Path(latest["path"])
        history = [json.loads(line) for line in archive.read_text().splitlines()]
        self.assertEqual([row["sample_number"] for row in history], [1, 2])
        self.assertEqual([row["image"] for row in history], ["frame-0001.png", "frame-0002.png"])
        self.assertEqual(
            [(archive.parent / row["image"]).read_bytes() for row in history],
            [native.evidence.PNG + b"\x00", native.evidence.PNG + b"\x01"],
        )
        live = json.loads(Path(latest["latest_sample"]).read_text())
        self.assertEqual(live["sample_number"], latest["sample_number"])
        self.assertEqual(live["state"]["frame"], 104)
        image = Path(latest["latest_image"]).read_bytes()
        self.assertEqual(image, native.evidence.PNG + b"\x04")
        self.assertEqual(live["image_sha256"], hashlib.sha256(image).hexdigest())
        self.assertEqual(latest["image_sha256"], live["image_sha256"])
        self.assertEqual(
            sorted(path.name for path in archive.parent.iterdir()),
            ["frame-0001.png", "frame-0002.png", "live.json", "live.png", "samples.jsonl"],
        )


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

    def test_gc_keeps_remote_owner_with_pid_absent_on_this_host(self):
        self.records.start("remote-run", owner="farm", purpose="room", lane="lakesnes",
                           run_dir=self.root, deadline=120, pid=999999)
        self.records.update("remote-run", lambda r: r.update(host="remote-worker", state="running"))
        self.assertEqual(self.records.gc(apply=True, tmp=self.root)["orphaned_sessions"], [])
        self.assertEqual(self.records.load("remote-run")["state"], "running")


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

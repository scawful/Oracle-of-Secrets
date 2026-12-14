"""Tests for the LakeSnes lane split (Lane T2): heavy_lock, native_session, swarm_health."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[3]
AGENTS_DIR = REPO / "Scripts" / "Agents"


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, AGENTS_DIR / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


hl = _load("heavy_lock")
ns = _load("native_session")
sh = _load("swarm_health")


class LakeSnesInputTests(unittest.TestCase):
    def test_completed_control_mismatch_assist_and_partial_log(self):
        with tempfile.TemporaryDirectory() as temp:
            rom = Path(temp) / "test.sfc"
            rom.write_bytes(b"selected cartridge")
            log = Path(temp) / "inputs.jsonl"
            opened = {"event": "rom", "runtime": "one", "sha256": hashlib.sha256(rom.read_bytes()).hexdigest()}
            seed = {"event": "seed", "runtime": "one", "kind": "sram", "sha256": "supplied", "frame": 0}
            write = {"event": "first_wram_write", "runtime": "one", "address": 0x7EF36D,
                     "value": 32, "width": 1, "frame": 1633}
            done = {"event": "command_exit", "code": 0}
            command = ["check-inputs", str(log), "--rom", str(rom)]
            for events, strict, normal in (
                ([opened, seed, done], 0, 0),
                ([opened, seed, write, done], 1, 0),
                ([opened, {**opened, "runtime": "other", "sha256": "different"}, done], 1, 1),
                ([opened, seed], 1, 1),
                ([opened, {**done, "code": 2}], 1, 1),
                ([done], 1, 1),
            ):
                log.write_text("".join(json.dumps(event) + "\n" for event in events))
                with self.subTest(events=events), mock.patch("builtins.print"):
                    self.assertEqual(ns.main(command + ["--no-wram-writes"]), strict)
                    self.assertEqual(ns.main(command), normal)


class LakeSnesHeavyLockTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        env_patch = mock.patch.dict(os.environ, {"OOS_HEAVY_SKIP_DISK_CHECK": "1"})
        env_patch.start()
        self.addCleanup(env_patch.stop)
        self.saved = (
            hl.LOCK,
            hl.ARCHIVE,
            hl.MESEN_LOCK,
            hl.MESEN_ARCHIVE,
            hl.LAKESNES_LOCK,
            hl.LAKESNES_ARCHIVE,
            hl.MODE_FILE,
        )
        hl.LOCK = self.root / "oos-heavy.lock"
        hl.ARCHIVE = self.root / "heavy-reclaimed"
        hl.MESEN_LOCK = self.root / "oos-mesen-headless.lock"
        hl.MESEN_ARCHIVE = self.root / "mesen-reclaimed"
        hl.LAKESNES_LOCK = self.root / "oos-lakesnes.lock"
        hl.LAKESNES_ARCHIVE = self.root / "lakesnes-reclaimed"
        hl.MODE_FILE = self.root / "build_mode"  # missing => laptop

    def tearDown(self) -> None:
        (
            hl.LOCK,
            hl.ARCHIVE,
            hl.MESEN_LOCK,
            hl.MESEN_ARCHIVE,
            hl.LAKESNES_LOCK,
            hl.LAKESNES_ARCHIVE,
            hl.MODE_FILE,
        ) = self.saved
        self.tmp.cleanup()

    def test_defaults_and_slot_capacities(self) -> None:
        self.assertIn("lakesnes", hl.LANES)
        self.assertEqual(hl.DEFAULT_LAKESNES_LOCK, Path("/tmp/oos-lakesnes.lock"))
        self.assertEqual(hl.MESEN_SLOTS["laptop"], 1)
        self.assertEqual(hl.LAKESNES_SLOTS, {"laptop": 6, "desk": 6})
        paths = hl.slot_paths("lakesnes")
        self.assertEqual(len(paths), 6)
        self.assertEqual(paths[0], hl.LAKESNES_LOCK)
        self.assertEqual(paths[1].name, "oos-lakesnes.lock.1")
        self.assertEqual(paths[5].name, "oos-lakesnes.lock.5")

    def test_two_holders_acquire_at_once_on_laptop_and_mesen_stays_one(self) -> None:
        self.assertEqual(hl.mode(), "laptop")
        t1 = hl.acquire("walk-1", "d5", lane="lakesnes", wait=0)
        t2 = hl.acquire("walk-2", "d6", lane="lakesnes", wait=0)
        self.assertIsNotNone(t1)
        self.assertIsNotNone(t2)
        st = hl.status("lakesnes")
        self.assertEqual(st["capacity"], 6)
        self.assertEqual(st["held"], 2)

        # Mesen stays independent and capped at 1 slot on laptop
        m1 = hl.acquire("mesen-1", "proof", lane="mesen", wait=0)
        m2 = hl.acquire("mesen-2", "proof", lane="mesen", wait=0)
        self.assertIsNotNone(m1)
        self.assertIsNone(m2)

        self.assertTrue(hl.release(t1, lane="lakesnes"))
        self.assertTrue(hl.release(t2, lane="lakesnes"))
        self.assertTrue(hl.release(m1, lane="mesen"))

    def test_seventh_holder_waits_until_slot_released(self) -> None:
        for mode_name in ("laptop", "desk"):
            hl.set_mode(mode_name)
            tokens = [
                hl.acquire(f"w{i}", f"walk {i}", lane="lakesnes", wait=0)
                for i in range(6)
            ]
            self.assertTrue(all(tokens), f"expected 6 slots in {mode_name} mode")
            # Immediate 7th acquire is refused
            self.assertIsNone(hl.acquire("w7", "overflow", lane="lakesnes", wait=0))

            # Waiting 7th holder blocks until one of the 6 releases, then succeeds
            acquired_7th: list[str | None] = []
            started = threading.Event()

            def _waiter() -> None:
                started.set()
                acquired_7th.append(
                    hl.acquire("w7-wait", "queued", lane="lakesnes", wait=3.0, poll=0.05)
                )

            thread = threading.Thread(target=_waiter)
            thread.start()
            started.wait(timeout=1.0)
            time.sleep(0.15)
            self.assertTrue(thread.is_alive(), "7th holder should be waiting while 6 slots held")
            self.assertTrue(hl.release(tokens[0], lane="lakesnes"))
            thread.join(timeout=3.0)
            self.assertFalse(thread.is_alive())
            self.assertEqual(len(acquired_7th), 1)
            self.assertIsNotNone(acquired_7th[0])

            for tok in tokens[1:] + [acquired_7th[0]]:
                self.assertTrue(hl.release(tok, lane="lakesnes"))
            self.assertEqual(hl.status("lakesnes")["held"], 0)


class LakeSnesNativeSessionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.env_patch = mock.patch.dict(
            os.environ,
            {
                "OOS_NATIVE_SESSIONS_DIR": str(self.root / "sessions"),
                "OOS_NATIVE_SPECTATE": "0",
                "OOS_LAKESNES_LOCK": str(self.root / "oos-lakesnes.lock"),
                "OOS_LAKESNES_LOCK_ARCHIVE": str(self.root / "lakesnes-reclaimed"),
                "OOS_BUILD_MODE_FILE": str(self.root / "build_mode"),
                "OOS_HEAVY_SKIP_DISK_CHECK": "1",
            },
        )
        self.env_patch.start()
        self.addCleanup(self.env_patch.stop)
        self.saved = (
            ns.heavy_lock.LAKESNES_LOCK,
            ns.heavy_lock.LAKESNES_ARCHIVE,
            ns.heavy_lock.MODE_FILE,
            os.environ.pop(ns.REGISTRY_ENV, None),
            os.environ.pop(ns.LANE_ENV, None),
        )
        ns.heavy_lock.LAKESNES_LOCK = self.root / "oos-lakesnes.lock"
        ns.heavy_lock.LAKESNES_ARCHIVE = self.root / "lakesnes-reclaimed"
        ns.heavy_lock.MODE_FILE = self.root / "build_mode"

    def tearDown(self) -> None:
        (
            ns.heavy_lock.LAKESNES_LOCK,
            ns.heavy_lock.LAKESNES_ARCHIVE,
            ns.heavy_lock.MODE_FILE,
            reg,
            lane_env,
        ) = self.saved
        if reg is not None:
            os.environ[ns.REGISTRY_ENV] = reg
        if lane_env is not None:
            os.environ[ns.LANE_ENV] = lane_env
        self.tmp.cleanup()

    def test_launch_mesen_refused_under_lakesnes_lane(self) -> None:
        run_dir = self.root / "run-refuse"
        with ns.NativeSession("Unit Test", "lakesnes walk", run_dir, deadline=30, lane="lakesnes") as sess:
            self.assertEqual(sess.lane, "lakesnes")
            self.assertEqual(ns.heavy_lock.status("lakesnes")["held"], 1)
            with self.assertRaises(ns.LaunchError) as ctx:
                sess.launch_mesen(self.root / "fake.sfc")
            self.assertIn("lakesnes", str(ctx.exception).lower())
        self.assertEqual(ns.heavy_lock.status("lakesnes")["held"], 0)

    def test_cli_run_accepts_lakesnes_and_blocks_mesen_register(self) -> None:
        run_dir = self.root / "run-cli"
        out_file = self.root / "lane.txt"
        rc = ns.main(
            [
                "run",
                "--owner",
                "Unit Test",
                "--purpose",
                "lakesnes cli",
                "--run-dir",
                str(run_dir),
                "--lane",
                "lakesnes",
                "--deadline",
                "30",
                "--",
                sys.executable,
                "-c",
                f"import os, pathlib; pathlib.Path({str(out_file)!r}).write_text(os.environ.get('OOS_NATIVE_SESSION_LANE', ''))",
            ]
        )
        self.assertEqual(rc, 0)
        self.assertEqual(out_file.read_text(encoding="utf-8"), "lakesnes")

        # cmd_register must also refuse when OOS_NATIVE_SESSION_LANE=lakesnes
        with mock.patch.dict(os.environ, {ns.LANE_ENV: "lakesnes"}):
            reg_rc = ns.main(
                [
                    "register",
                    "--registry",
                    str(run_dir / "owned_pids.jsonl"),
                    "--socket",
                    str(self.root / "mesen2-nope.sock"),
                ]
            )
            self.assertEqual(reg_rc, 1)


class LakeSnesMesenLauncherGuardTests(unittest.TestCase):
    """Review 2026-12-02 HIGH 8: the launcher must refuse before starting Mesen."""

    def test_launcher_refuses_under_lakesnes_lane_before_launch(self) -> None:
        import subprocess

        with tempfile.TemporaryDirectory() as td:
            fake_app = Path(td) / "Fake Mesen.app"
            env = {**os.environ, "OOS_NATIVE_SESSION_LANE": "lakesnes"}
            proc = subprocess.run(
                [
                    "bash", str(REPO / "Scripts/Mesen2/mesen2_launch_instance.sh"),
                    "--headless", "--no-register", "--app", str(fake_app),
                    "--home", str(Path(td) / "home"), "--socket", str(Path(td) / "s.sock"),
                ],
                env=env, capture_output=True, text=True, timeout=30,
            )
            self.assertEqual(proc.returncode, 2, proc.stderr)
            self.assertIn("lakesnes", proc.stderr)
            self.assertFalse((Path(td) / "home").exists())


class LakeSnesSwarmHealthTests(unittest.TestCase):
    def test_swarm_health_shows_lakesnes_lane(self) -> None:
        self.assertIn("lakesnes", sh.LOCK_SLOT_MAP)
        self.assertEqual(len(sh.LOCK_SLOT_MAP["lakesnes"]), 6)

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            slot0 = root / "oos-lakesnes.lock"
            slot0.mkdir()
            (slot0 / "owner").write_text(
                json.dumps({"owner": "walk-d5", "purpose": "glacia", "pid": os.getpid()}),
                encoding="utf-8",
            )
            lock_map = {
                "heavy": [root / "oos-heavy.lock"],
                "mesen": [root / "oos-mesen-headless.lock"],
                "yaze-build": [root / "oos-yaze-build.lock"],
                "lakesnes": [slot0] + [root / f"oos-lakesnes.lock.{i}" for i in range(1, 6)],
            }
            locks = sh.collect_heavy_locks(root / "no_mode", lock_map=lock_map)
            self.assertEqual(locks["lanes"]["lakesnes"]["held"], 1)
            self.assertEqual(len(locks["lanes"]["lakesnes"]["slots"]), 6)

            fake_repo = root / "no-repo"
            bundle = root / "Bundle.yazeproj"
            bundle.mkdir()
            (bundle / "rom").write_bytes(b"ROM")
            lq = sh.collect_lakesnes_queue(
                queue_fn=lambda lane: {
                    "lane": lane,
                    "mode": "laptop",
                    "capacity": 6,
                    "holders": [{"owner": "walk-d5", "held_s": 12}],
                    "queue": [],
                }
            )
            self.assertTrue(lq["available"])
            self.assertEqual(lq["capacity"], 6)
            self.assertEqual(len(lq["holders"]), 1)

            snap = sh.collect_swarm_health(
                oos_repo=fake_repo,
                yaze_repo=fake_repo,
                bundle_dir=bundle,
                leases_file=root / "none.json",
                build_mode_file=root / "none_mode",
                runway_state_file=root / "none_runway.json",
                codex_sessions_dir=root / "codex",
                brain_dir=root / "brain",
                ps_output="",
                lakesnes_queue=lq,
            )
            self.assertIn("lakesnes", snap["heavy_locks"]["lanes"])
            self.assertEqual(snap["lakesnes_queue"]["capacity"], 6)
            rendered = sh.render_text(snap)
            self.assertIn("LakeSnesQueue: capacity=6 holders=1 (walk-d5 12s) line=0", rendered)


if __name__ == "__main__":
    unittest.main()

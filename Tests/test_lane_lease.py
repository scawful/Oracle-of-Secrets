"""Unit tests for Scripts/Agents/lane_lease.py."""
from __future__ import annotations

import datetime as dt
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "Scripts" / "Agents" / "lane_lease.py"
spec = importlib.util.spec_from_file_location("lane_lease_test_mod", SCRIPT)
ll = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = ll
spec.loader.exec_module(ll)


class LaneLeaseTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="lane-lease-test-")
        self.root = Path(self.tmp.name)
        self.leases_file = self.root / "leases.json"
        self.t0 = dt.datetime(2026, 11, 22, 18, 0, 0, tzinfo=dt.timezone.utc)

    def tearDown(self):
        self.tmp.cleanup()

    def run_cli(self, *args: str, env_extra: dict[str, str] | None = None) -> subprocess.CompletedProcess:
        env = dict(os.environ)
        env.pop(ll.ENV_LEASES_FILE, None)
        if env_extra:
            env.update(env_extra)
        return subprocess.run(
            [sys.executable, str(SCRIPT), *args],
            env=env,
            capture_output=True,
            text=True,
        )

    def test_claim_check_list_release_lifecycle(self):
        ok, res = ll.claim_lease(
            self.leases_file,
            owner="agent-a",
            scope="sky-islands",
            maps=["$81", "0x87"],
            rooms=["0xD8"],
            files=["Scripts/Proposals/stage_sky_islands_overworld.py", "Menu/"],
            ttl_min=60,
            now=self.t0,
        )
        self.assertTrue(ok)
        self.assertEqual(res["lease"]["maps"], ["0x81", "0x87"])
        self.assertEqual(res["lease"]["rooms"], ["0xD8"])
        self.assertEqual(
            res["lease"]["files"],
            ["Menu", "Scripts/Proposals/stage_sky_islands_overworld.py"],
        )

        # Same owner checking or renewing must succeed.
        ok_self, _ = ll.check_leases(
            self.leases_file, owner="agent-a", maps=["0x81"], files=["Menu/debug.asm"], now=self.t0
        )
        self.assertTrue(ok_self)

        # Disjoint owner on disjoint resources succeeds.
        ok_disjoint, _ = ll.check_leases(
            self.leases_file,
            owner="agent-b",
            scope="d4-water",
            maps=["0x95"],
            rooms=["0x25"],
            files=["Dungeons/d4_water_control.asm"],
            now=self.t0,
        )
        self.assertTrue(ok_disjoint)

        # Overlapping map, room, scope, or file prefix must fail with conflict details.
        for label, kwargs in (
            ("same-scope", {"scope": "SKY-ISLANDS"}),
            ("map-overlap", {"maps": ["129"]}),  # 129 == 0x81
            ("room-overlap", {"rooms": ["$d8"]}),
            ("dir-contains-file", {"files": ["Menu/debug_console.asm"]}),
            ("parent-dir-contains-claimed-file", {"files": ["Scripts/Proposals"]}),
        ):
            with self.subTest(case=label):
                ok_other, payload = ll.check_leases(
                    self.leases_file, owner="agent-b", now=self.t0, **kwargs
                )
                self.assertFalse(ok_other)
                self.assertEqual(len(payload["conflicts"]), 1)
                self.assertEqual(payload["conflicts"][0]["owner"], "agent-a")

                # Claim also refuses and does not clobber registry.
                ok_claim, _ = ll.claim_lease(
                    self.leases_file,
                    owner="agent-b",
                    scope=kwargs.get("scope", "other-scope"),
                    maps=kwargs.get("maps"),
                    rooms=kwargs.get("rooms"),
                    files=kwargs.get("files"),
                    now=self.t0,
                )
                self.assertFalse(ok_claim)

        listed = ll.list_leases(self.leases_file, now=self.t0)
        self.assertEqual(len(listed["active"]), 1)
        self.assertEqual(listed["active"][0]["owner"], "agent-a")

        released_ok, rel = ll.release_leases(self.leases_file, owner="agent-a", now=self.t0)
        self.assertTrue(released_ok)
        self.assertEqual(len(rel["released"]), 1)
        self.assertEqual(ll.list_leases(self.leases_file, now=self.t0)["active"], [])

    def test_ttl_auto_expiry(self):
        ok, _ = ll.claim_lease(
            self.leases_file,
            owner="agent-a",
            scope="short-lane",
            maps=["0x88"],
            ttl_min=30,
            now=self.t0,
        )
        self.assertTrue(ok)
        # 29 minutes later: still held.
        t_live = self.t0 + dt.timedelta(minutes=29)
        self.assertFalse(ll.check_leases(self.leases_file, owner="agent-b", maps=["0x88"], now=t_live)[0])
        # 30 minutes later: expired and automatically pruned on claim.
        t_exp = self.t0 + dt.timedelta(minutes=30)
        self.assertTrue(ll.check_leases(self.leases_file, owner="agent-b", maps=["0x88"], now=t_exp)[0])
        ok_b, payload_b = ll.claim_lease(
            self.leases_file,
            owner="agent-b",
            scope="short-lane",
            maps=["0x88"],
            ttl_min=60,
            now=t_exp,
        )
        self.assertTrue(ok_b)
        self.assertEqual(payload_b["pruned"], 1)

    def test_dead_and_reused_pid_auto_expiry(self):
        proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
        try:
            ok, res = ll.claim_lease(
                self.leases_file,
                owner="worker-1",
                scope="pid-lane",
                rooms=["0x25"],
                ttl_min=120,
                pid=proc.pid,
                now=self.t0,
            )
            self.assertTrue(ok)
            self.assertEqual(res["lease"]["pid"], proc.pid)
            self.assertTrue(res["lease"]["pid_start"])
            # Live PID blocks another owner.
            self.assertFalse(
                ll.check_leases(self.leases_file, owner="worker-2", rooms=["0x25"], now=self.t0)[0]
            )
            # Simulated PID reuse expires the lease.
            with mock.patch.object(ll, "process_start", return_value="Mon Jan 1 00:00:00 2001"):
                listed = ll.list_leases(self.leases_file, now=self.t0, include_expired=True)
                self.assertEqual(listed["active"], [])
                self.assertEqual(listed["expired_count"], 1)
                self.assertIn("reused", listed["expired"][0]["expired_reason"])
        finally:
            proc.terminate()
            proc.wait(timeout=5)

        # Real dead PID auto-expires and is pruned.
        listed = ll.list_leases(self.leases_file, now=self.t0, include_expired=True, prune=True)
        self.assertEqual(listed["active"], [])
        self.assertEqual(listed["expired_count"], 1)
        self.assertIn("exited", listed["expired"][0]["expired_reason"])
        self.assertEqual(json.loads(self.leases_file.read_text(encoding="utf-8"))["leases"], [])

    def test_cli_exit_codes_and_env_override(self):
        env = {ll.ENV_LEASES_FILE: str(self.leases_file)}
        now = "2026-11-22T18:00:00Z"

        # Empty check passes even before file exists.
        r0 = self.run_cli("check", "--maps", "0x81", "--now", now, env_extra=env)
        self.assertEqual(r0.returncode, 0, r0.stderr)

        # Claim via CLI with comma-separated + multi-arg resources.
        r1 = self.run_cli(
            "claim",
            "--owner", "coord-1",
            "--scope", "d4-room25",
            "--maps", "0x81,0x82",
            "--rooms", "0x25", "0x27",
            "--files", "Dungeons/d4_water_control.asm",
            "--ttl-min", "120",
            "--now", now,
            "--json",
            env_extra=env,
        )
        self.assertEqual(r1.returncode, 0, r1.stderr)
        data = json.loads(r1.stdout)
        self.assertTrue(data["ok"])
        self.assertEqual(data["lease"]["maps"], ["0x81", "0x82"])
        self.assertEqual(data["lease"]["rooms"], ["0x25", "0x27"])

        # Conflicting check exits 2.
        r2 = self.run_cli(
            "check",
            "--owner", "coord-2",
            "--rooms", "$27",
            "--now", now,
            env_extra=env,
        )
        self.assertEqual(r2.returncode, 2)

        # Conflicting claim exits 2.
        r3 = self.run_cli(
            "claim",
            "--owner", "coord-2",
            "--scope", "other",
            "--maps", "0x82",
            "--now", now,
            env_extra=env,
        )
        self.assertEqual(r3.returncode, 2)

        # List with --file flag works both before and after subcommand.
        r4 = self.run_cli("--file", str(self.leases_file), "list", "--json", "--now", now)
        self.assertEqual(r4.returncode, 0, r4.stderr)
        self.assertEqual(len(json.loads(r4.stdout)["active"]), 1)

        # Release unknown owner exits 1; release real owner exits 0.
        self.assertEqual(self.run_cli("release", "--owner", "nobody", "--now", now, env_extra=env).returncode, 1)
        self.assertEqual(self.run_cli("release", "--owner", "coord-1", "--now", now, env_extra=env).returncode, 0)
        self.assertEqual(
            self.run_cli("check", "--owner", "coord-2", "--rooms", "$27", "--now", now, env_extra=env).returncode,
            0,
        )


if __name__ == "__main__":
    unittest.main()

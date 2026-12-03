"""Farm slot locking and host config merge (no ssh, no emulator)."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[1]


def load(name, path, env=None):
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


class SlotTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="farm-test-")
        self.host = load("farm_host_test", REPO / "Scripts/Farm/farm_host.py", {"OOS_FARM_HOME": self.tmp.name})

    def tearDown(self):
        self.tmp.cleanup()

    def test_slots_fill_then_refuse_then_free(self):
        a, ha = self.host.take_slot(2, wait=0)
        b, hb = self.host.take_slot(2, wait=0)
        self.assertEqual((a, b), (0, 1))
        self.assertEqual(self.host.take_slot(2, wait=0), (None, None))
        ha.close()
        c, hc = self.host.take_slot(2, wait=0)
        self.assertEqual(c, 0)
        hb.close()
        hc.close()

    def waiter(self, priority, label):
        code = ("import importlib.util,sys,time;"
                "s=importlib.util.spec_from_file_location('h',sys.argv[1]);m=importlib.util.module_from_spec(s);"
                "s.loader.exec_module(m);n,h=m.take_slot(1,30,int(sys.argv[2]),sys.argv[3]);"
                "print(sys.argv[3],time.time(),flush=True);time.sleep(1.5)")
        env = dict(os.environ, OOS_FARM_HOME=self.tmp.name)
        return subprocess.Popen([sys.executable, "-c", code, str(REPO / "Scripts/Farm/farm_host.py"),
                                 str(priority), label], stdout=subprocess.PIPE, text=True, env=env)

    def wait_queued(self, count):
        import time
        for _ in range(50):
            if len(list((Path(self.tmp.name) / "queue").glob("*.ticket"))) >= count:
                return
            time.sleep(0.1)
        self.fail("waiters did not queue")

    def test_higher_priority_waiter_goes_first(self):
        n, held = self.host.take_slot(1, wait=0)
        low = self.waiter(-10, "low")
        self.wait_queued(1)
        high = self.waiter(10, "high")
        self.wait_queued(2)
        self.assertEqual([r["priority"] for r in self.host.queue_rows()], [10, -10])
        held.close()
        got = {}
        for proc in (low, high):
            label, at = proc.stdout.readline().split()
            got[label] = float(at)
            proc.wait()
        self.assertLess(got["high"], got["low"])

    def test_dead_waiter_ticket_does_not_block(self):
        n, held = self.host.take_slot(1, wait=0)
        ahead = self.waiter(50, "ahead")
        self.wait_queued(1)
        ahead.kill()
        ahead.wait()
        held.close()
        n, handle = self.host.take_slot(1, wait=3, priority=0)
        self.assertEqual(n, 0)
        handle.close()
        self.assertEqual(list((Path(self.tmp.name) / "queue").glob("*.ticket")), [])

    def test_priority_names(self):
        farm = load("farm_test8", REPO / "Scripts/Farm/farm.py")
        self.assertEqual([farm.priority_value(v) for v in ("high", "normal", "low", "-5")], [10, 0, -10, -5])
        with self.assertRaises(Exception):
            farm.priority_value("100")

    def test_slot_freed_when_holder_process_dies(self):
        code = ("import importlib.util,os,sys,time;"
                "s=importlib.util.spec_from_file_location('h',sys.argv[1]);m=importlib.util.module_from_spec(s);"
                "s.loader.exec_module(m);n,h=m.take_slot(1,0);print(n,flush=True);time.sleep(30)")
        env = dict(os.environ, OOS_FARM_HOME=self.tmp.name)
        child = subprocess.Popen([sys.executable, "-c", code, str(REPO / "Scripts/Farm/farm_host.py")],
                                 stdout=subprocess.PIPE, text=True, env=env)
        self.assertEqual(child.stdout.readline().strip(), "0")
        self.assertEqual(self.host.take_slot(1, wait=0), (None, None))
        child.kill()
        child.wait()
        n, handle = self.host.take_slot(1, wait=2)
        self.assertEqual(n, 0)
        handle.close()


class HostConfigTests(unittest.TestCase):
    def test_user_hosts_merge_over_defaults(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "hosts.json"
            path.write_text(json.dumps({"mm": {"slots": 4}, "eva-02": {"ssh": "eva-02", "slots": 6}}))
            farm = load("farm_test", REPO / "Scripts/Farm/farm.py")
            os.environ["OOS_FARM_HOSTS"] = str(path)
            try:
                hosts = farm.hosts()
            finally:
                os.environ.pop("OOS_FARM_HOSTS")
        self.assertEqual(hosts["mm"]["slots"], 4)
        self.assertEqual(hosts["mm"]["wsl"], "Ubuntu")
        self.assertEqual(hosts["eva-02"]["slots"], 6)

    def test_quiet_drops_ssh_pq_warning(self):
        farm = load("farm_test2", REPO / "Scripts/Farm/farm.py")
        text = "** WARNING: connection is not using a post-quantum key exchange algorithm.\nreal line\r\n"
        self.assertEqual(farm.quiet(text), "real line")


class LivePullerTests(unittest.TestCase):
    def test_pull_names_frame_and_sets_record(self):
        farm = load("farm_test3", REPO / "Scripts/Farm/farm.py")
        with tempfile.TemporaryDirectory() as tmp:
            remote = Path(tmp) / "remote"
            remote.mkdir()
            (remote / "latest.png").write_bytes(b"png")
            (remote / "live.json").write_text(json.dumps({"frame": 42, "module": 7, "indoors": 1, "room": 0x104,
                                                          "area": 0, "at": "t1", "slot": 3}))
            farm.scp = lambda src, dest, **kw: __import__("shutil").copytree(remote, dest)
            seen = {}
            farm.records.update = lambda sid, mutate: mutate(seen)
            puller = farm.LivePuller({"ssh": "x", "remote_staging": "s"}, "r", Path(tmp), "job", "mm")
            puller.dir.mkdir()
            puller.pull()
            self.assertEqual(seen["live_frame"]["location"], "mm slot 3 · module 0x07 · room 0x104")
            self.assertTrue(Path(seen["live_frame"]["image"]).name == "frame-00000042.png")
            self.assertTrue(Path(seen["live_frame"]["image"]).exists())


class HostCacheTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="farm-cache-")
        self.root = Path(self.tmp.name)
        self.host = load("farm_host_cache", REPO / "Scripts/Farm/farm_host.py",
                         {"OOS_FARM_HOME": str(self.root / "farm")})
        self.staging = self.root / "staging"
        (self.staging / "cache").mkdir(parents=True)
        self.inputs = self.root / "inputs"
        self.inputs.mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def sha(self, data):
        import hashlib
        return hashlib.sha256(data).hexdigest()

    def test_sent_file_is_kept_then_reused(self):
        sha = self.sha(b"rom")
        (self.staging / "cache" / sha).write_bytes(b"rom")
        job = {"cached": {"oos.sfc": sha}}
        self.assertEqual(self.host.fill_cached(job, self.staging, self.inputs), [])
        self.assertEqual((self.inputs / "oos.sfc").read_bytes(), b"rom")
        (self.staging / "cache" / sha).unlink()
        (self.inputs / "oos.sfc").unlink()
        self.assertEqual(self.host.fill_cached(job, self.staging, self.inputs), [])
        self.assertEqual((self.inputs / "oos.sfc").read_bytes(), b"rom")

    def test_unknown_hash_is_missing(self):
        self.assertEqual(self.host.fill_cached({"cached": {"oos.sfc": "0" * 64}}, self.staging, self.inputs),
                         ["oos.sfc"])

    def test_corrupt_upload_is_refused(self):
        (self.staging / "cache" / ("1" * 64)).write_bytes(b"not it")
        with self.assertRaises(RuntimeError):
            self.host.fill_cached({"cached": {"oos.sfc": "1" * 64}}, self.staging, self.inputs)
        self.assertFalse((self.root / "farm" / "cache" / ("1" * 64)).exists())

    def test_prune_keeps_newest(self):
        self.host.CACHE_KEEP = 2
        for n in range(3):
            data = f"rom{n}".encode()
            (self.staging / "cache" / self.sha(data)).write_bytes(data)
            self.host.fill_cached({"cached": {f"r{n}.sfc": self.sha(data)}}, self.staging, self.inputs)
            os.utime(self.root / "farm" / "cache" / self.sha(data), (1000 + n, 1000 + n))
        self.host.fill_cached({}, self.staging, self.inputs)
        kept = sorted(f.name for f in (self.root / "farm" / "cache").iterdir() if len(f.name) == 64)
        self.assertEqual(kept, sorted([self.sha(b"rom1"), self.sha(b"rom2")]))


class DispatchCacheTests(unittest.TestCase):
    def test_known_hash_not_sent_and_miss_resends(self):
        with tempfile.TemporaryDirectory() as tmp:
            os.environ["OOS_FARM_CACHE_MEMO"] = str(Path(tmp) / "memo")
            try:
                farm = load("farm_test7", REPO / "Scripts/Farm/farm.py")
                local = Path(tmp) / "run"
                (local / "inputs").mkdir(parents=True)
                (local / "inputs" / "oos.sfc").write_bytes(b"rom")
                (local / "inputs" / "drv.py").write_text("x")
                sha = farm.sha256(local / "inputs" / "oos.sfc")
                job = {"id": "j", "cached": {"oos.sfc": sha}, "deadline_s": 1}
                farm.memo_update("mm", add={sha})
                staged, replies = [], [{"state": "cache-miss", "missing": ["oos.sfc"]}, {"state": "done", "exit_code": 0}]

                def fake_scp(src, dest, recursive=False, timeout=300):
                    if dest.startswith("mm:"):  # upload: record what was staged
                        staged.append(sorted(str(p.relative_to(src)) for p in Path(src).rglob("*") if p.is_file()))
                    else:  # download: the host's result
                        Path(dest).mkdir(parents=True)
                        (Path(dest) / "result.json").write_text(json.dumps(replies.pop(0)))

                farm.scp = fake_scp
                farm.ssh = lambda *a, **k: subprocess.CompletedProcess([], 0, "", "")
                farm.ssh_windows = lambda *a, **k: None
                farm.LivePuller.start = lambda self: None
                farm.LivePuller.join = lambda self, timeout=None: None
                h = {"ssh": "mm", "remote_staging": "s", "wsl_staging": "/s", "farm_home": "/f", "python": "p"}
                result = farm.run_once(h, job, local, 1, 1, lambda m: None, host="mm")
                self.assertEqual(result["state"], "done")
                self.assertEqual(staged[0], ["inputs/drv.py", "job.json"])  # hash known: ROM not sent
                self.assertEqual(staged[1], [f"cache/{sha}", "inputs/drv.py", "job.json"])
                self.assertIn(sha, farm.memo_update("mm"))
            finally:
                os.environ.pop("OOS_FARM_CACHE_MEMO", None)


def status(busy, total, load=0.0, cpus=12):
    return {"slots": [{"slot": n, "busy": n < busy} for n in range(total)], "load": [load], "cpus": cpus}


class ChooseHostTests(unittest.TestCase):
    def setUp(self):
        self.farm = load("farm_test5", REPO / "Scripts/Farm/farm.py")

    def test_most_free_slots_wins(self):
        self.assertEqual(self.farm.choose_host({"mm": status(6, 8), "eva-02": status(1, 6)}, {}, {}), "eva-02")

    def test_tie_goes_to_lower_load_per_cpu(self):
        self.assertEqual(self.farm.choose_host({"mm": status(0, 4, load=6), "eva-02": status(0, 4, load=1)},
                                               {}, {}), "eva-02")

    def test_unreachable_host_skipped_and_none_when_all_down(self):
        self.assertEqual(self.farm.choose_host({"mm": None, "eva-02": status(5, 6)}, {}, {}), "eva-02")
        self.assertIsNone(self.farm.choose_host({"mm": None}, {}, {}))

    def test_local_jobs_not_yet_on_a_slot_count_as_busy(self):
        # mm reports 2 busy, but this Mac has 7 jobs heading there.
        self.assertEqual(self.farm.choose_host({"mm": status(2, 8), "eva-02": status(0, 6)},
                                               {}, {"mm": 7}), "eva-02")

    def test_all_full_goes_to_biggest_host(self):
        self.assertEqual(self.farm.choose_host({"mm": status(8, 8), "eva-02": status(6, 6)}, {}, {}), "mm")


class SubmitRecordTests(unittest.TestCase):
    def setUp(self):
        # Dispatch-only tests use the three-byte cartridge below on a fake host.
        farm = load("farm_fixture", REPO / "Scripts/Farm/farm.py")
        self.enterContext(patch.object(farm.rom_guard.gameplay_cartridge, "selected_cartridge",
                                      return_value=(Path("t.sfc"), hashlib.sha256(b"rom").hexdigest())))

    def test_auto_spreads_a_burst_across_hosts(self):
        with tempfile.TemporaryDirectory() as tmp:
            os.environ["OOS_NATIVE_SESSIONS_DIR"] = str(Path(tmp) / "records")
            try:
                farm = load("farm_test6", REPO / "Scripts/Farm/farm.py")
                farm.hosts = lambda: {"mm": {"slots": 2}, "eva-02": {"slots": 2}}
                farm.host_status = lambda h: status(0, h["slots"])
                rom = Path(tmp) / "t.sfc"
                rom.write_bytes(b"rom")
                picked = []

                def fake_run_once(h, job, local, attempt, wait, log, host=""):
                    picked.append(host)
                    raise KeyboardInterrupt  # leave the record running, like a job in flight

                farm.run_once = fake_run_once
                farm.records.finish = lambda *a, **k: None
                for n in range(4):
                    args = farm.main.__globals__["argparse"].Namespace(
                        command=["--", "true"], host="auto", owner="unit", purpose=f"burst{n}", rom=str(rom),
                        battery=None, file=[], deadline=60, stall=30, wait=1, retries=0,
                        run_dir=str(Path(tmp) / f"run{n}"), realtime=False, priority=0)
                    with self.assertRaises(KeyboardInterrupt):
                        farm.cmd_submit(args)
                self.assertEqual(sorted(picked), ["eva-02", "eva-02", "mm", "mm"])
            finally:
                os.environ.pop("OOS_NATIVE_SESSIONS_DIR", None)


    def test_record_keeps_dispatcher_host_so_a_dead_dispatcher_shows_orphaned(self):
        import socket
        with tempfile.TemporaryDirectory() as tmp:
            os.environ["OOS_NATIVE_SESSIONS_DIR"] = str(Path(tmp) / "records")
            try:
                farm = load("farm_test4", REPO / "Scripts/Farm/farm.py")
                rom = Path(tmp) / "t.sfc"
                rom.write_bytes(b"rom")
                seen = {}

                def fake_run_once(h, job, local, attempt, wait, log, host=""):
                    seen.update(farm.records.load(job["id"]))
                    raise KeyboardInterrupt  # dispatcher dies mid-job

                farm.run_once = fake_run_once
                farm.records.finish = lambda *a, **k: None  # a hard kill skips teardown
                args = farm.main.__globals__["argparse"].Namespace(
                    command=["--", "true"], host="mm", owner="unit", purpose="crash", rom=str(rom),
                    battery=None, file=[], deadline=60, stall=30, wait=1, retries=0,
                    run_dir=str(Path(tmp) / "run"), realtime=False, priority=0)
                with self.assertRaises(KeyboardInterrupt):
                    farm.cmd_submit(args)
                self.assertEqual(seen["host"], socket.gethostname())
                self.assertEqual(seen["farm_host"], "mm")
                self.assertEqual(seen["lane"], "farm:mm")
                self.assertEqual(seen["state"], "running")
                farm.records.update(seen["id"], lambda r: r.update(pid=2**22 + 12345))  # no such pid
                shown = {r["id"]: r["shown_state"] for r in farm.records.records()}
                self.assertEqual(shown[seen["id"]], "orphaned")
            finally:
                os.environ.pop("OOS_NATIVE_SESSIONS_DIR", None)


class StatusTests(unittest.TestCase):
    def test_hosts_asked_in_parallel_with_bounded_timeout(self):
        import contextlib
        import io
        import time
        farm = load("farm_test9", REPO / "Scripts/Farm/farm.py")
        farm.hosts = lambda: {n: {"ssh": n, "python": "python3", "farm_home": "/f"} for n in ("mm", "eva-02", "slow")}
        calls = []

        def fake_status_ssh(h, args, timeout=120, check=True, stream_to=None, opts=()):
            calls.append((h["ssh"], timeout, tuple(opts)))
            time.sleep(0.5)
            if h["ssh"] == "eva-02":  # stalls in key exchange until the subprocess timeout
                raise subprocess.TimeoutExpired(["ssh", "eva-02"], timeout)
            return subprocess.CompletedProcess([], 0, f"{h['ssh']}: 0/8 slots busy\n", "")

        farm.ssh = lambda h, args, **kw: fake_status_ssh(h, args, **kw)
        for host, want in ((None, ["mm", "eva-02", "slow"]), ("mm", ["mm"])):
            calls.clear()
            out = io.StringIO()
            start = time.monotonic()
            with contextlib.redirect_stdout(out):
                self.assertEqual(farm.cmd_status(farm.main.__globals__["argparse"].Namespace(host=host)), 0)
            self.assertLess(time.monotonic() - start, 1.2)  # three 0.5 s hosts at once, not 1.5 s in a row
            lines = out.getvalue().splitlines()
            self.assertEqual([line.split(":")[0] for line in lines], want)  # config order, not finish order
            self.assertEqual(sorted(c[0] for c in calls), sorted(want))
            for _, timeout, opts in calls:
                self.assertEqual(timeout, farm.STATUS_TIMEOUT)
                self.assertIn("ServerAliveInterval=5", opts)
                self.assertIn("ServerAliveCountMax=1", opts)
        self.assertTrue(out.getvalue().startswith("mm: 0/8 slots busy"))
        self.assertEqual(farm.STATUS_TIMEOUT, 10)


if __name__ == "__main__":
    unittest.main()

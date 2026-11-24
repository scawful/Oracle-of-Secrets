"""Farm slot locking and host config merge (no ssh, no emulator)."""
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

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
                        run_dir=str(Path(tmp) / f"run{n}"), realtime=False)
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
                    run_dir=str(Path(tmp) / "run"), realtime=False)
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


if __name__ == "__main__":
    unittest.main()

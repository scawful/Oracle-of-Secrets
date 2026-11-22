#!/usr/bin/env python3
"""Unit and concurrency tests for Tests/_lakesnes_cache.py."""
from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
import ctypes as C
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
import unittest
from unittest import mock

TESTS_DIR = Path(__file__).resolve().parent
if str(TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(TESTS_DIR))

import _lakesnes_cache as lc  # noqa: E402
import run_fast_tests as rft  # noqa: E402


def _worker_load_in_subprocess(cache_dir: str, lakesnes_dir: str) -> tuple[str, int, int]:
    """ProcessPoolExecutor helper: load cached lib and execute a tiny 65816 snippet."""
    os.environ["OOS_LAKESNES_CACHE_DIR"] = cache_dir
    path = lc.get_lakesnes_path(lakesnes=lakesnes_dir)
    lib = lc.load_lakesnes_lib(lakesnes=lakesnes_dir)
    assert lib is not None

    mem = bytearray(0x10000)
    # 00:8000: LDA #$21 (A9 21), CLC (18), ADC #$21 (69 21), STP (DB)
    code = bytes([0xA9, 0x21, 0x18, 0x69, 0x21, 0xDB])
    mem[0x8000 : 0x8000 + len(code)] = code

    read_cb = C.CFUNCTYPE(C.c_uint8, C.c_void_p, C.c_uint32)(
        lambda _, adr: mem[adr & 0xFFFF]
    )
    write_cb = C.CFUNCTYPE(None, C.c_void_p, C.c_uint32, C.c_uint8)(
        lambda _, adr, val: mem.__setitem__(adr & 0xFFFF, val & 0xFF)
    )
    idle_cb = C.CFUNCTYPE(None, C.c_void_p, C.c_bool)(lambda *_: None)

    p = lib.cpu_init(None, read_cb, write_cb, idle_cb)
    try:
        cpu = p.contents
        for flag in (
            "c",
            "z",
            "v",
            "n",
            "i",
            "d",
            "e",
            "waiting",
            "stopped",
            "irqWanted",
            "nmiWanted",
            "intWanted",
            "resetWanted",
        ):
            setattr(cpu, flag, False)
        cpu.mf = True
        cpu.xf = True
        cpu.sp = 0x01FF
        cpu.k = 0x00
        cpu.pc = 0x8000
        for _ in range(16):
            if cpu.stopped:
                break
            lib.cpu_runOpcode(p)
        return (str(path), path.stat().st_ino, cpu.a & 0xFF)
    finally:
        lib.cpu_free(p)


class LakeSnesCacheTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.lakesnes = lc.find_lakesnes()
        if cls.lakesnes is None:
            raise unittest.SkipTest("LakeSnes source tree required for cache tests")

    def test_find_lakesnes_env_root_and_missing(self) -> None:
        self.assertTrue((self.lakesnes / "snes" / "cpu.c").is_file())
        with tempfile.TemporaryDirectory(prefix="oos-find-lake-") as td:
            root = Path(td)
            fake_lake = root / "lakesnes" / "snes"
            fake_lake.mkdir(parents=True)
            (fake_lake / "cpu.c").write_text("// stub", encoding="utf-8")
            (fake_lake / "statehandler.c").write_text("// stub", encoding="utf-8")

            with mock.patch.dict(os.environ, {"OOS_LAKESNES": str(root / "lakesnes")}, clear=False):
                self.assertEqual(lc.find_lakesnes(), root / "lakesnes")

            with mock.patch.dict(os.environ, {"OOS_LAKESNES": "", "LAKESNES_DIR": ""}, clear=False):
                self.assertEqual(lc.find_lakesnes(root=root), root / "lakesnes")
                self.assertEqual(
                    lc.find_lakesnes(explicit=root / "lakesnes"), root / "lakesnes"
                )

            with self.assertRaises(FileNotFoundError):
                lc.find_lakesnes(explicit=root / "missing-lakesnes")

    def test_cache_miss_then_hit_avoids_recompilation(self) -> None:
        with tempfile.TemporaryDirectory(prefix="oos-cache-hit-") as td:
            with mock.patch.dict(os.environ, {"OOS_LAKESNES_CACHE_DIR": td}):
                compile_calls = 0
                orig_compile = lc._compile_dylib

                def wrapped_compile(cmd, out_path):
                    nonlocal compile_calls
                    compile_calls += 1
                    return orig_compile(cmd, out_path)

                with mock.patch.object(lc, "_compile_dylib", side_effect=wrapped_compile):
                    p1 = lc.get_lakesnes_path(lakesnes=self.lakesnes)
                    self.assertRegex(p1.name, r"^libcpu-[0-9a-f]{16}\.(dylib|so|dll)$")
                    self.assertTrue(p1.is_file())
                    self.assertEqual(compile_calls, 1)
                    inode1 = p1.stat().st_ino
                    mtime1 = p1.stat().st_mtime_ns

                    p2 = lc.get_lakesnes_path(lakesnes=self.lakesnes)
                    self.assertEqual(p1, p2)
                    self.assertEqual(compile_calls, 1)
                    self.assertEqual(p2.stat().st_ino, inode1)
                    self.assertEqual(p2.stat().st_mtime_ns, mtime1)

                    lib = lc.load_lakesnes_lib(lakesnes=self.lakesnes)
                    self.assertIsNotNone(lib)
                    self.assertEqual(compile_calls, 1)

                leftovers = [f.name for f in Path(td).iterdir() if ".dylib." in f.name]
                self.assertEqual(leftovers, [])

    def test_unwritable_cache_dir_falls_back_to_tempdir(self) -> None:
        with tempfile.TemporaryDirectory(prefix="oos-cache-ro-") as td:
            blocker = Path(td) / "file_not_dir"
            blocker.write_text("not a directory", encoding="utf-8")
            with mock.patch.dict(
                os.environ, {"OOS_LAKESNES_CACHE_DIR": str(blocker / "nested")}
            ):
                resolved = lc.get_cache_dir()
                self.assertTrue(resolved.is_dir())
                self.assertNotEqual(resolved, blocker / "nested")
                path = lc.get_lakesnes_path(lakesnes=self.lakesnes)
                self.assertTrue(path.is_file())
                self.assertEqual(path.parent, resolved)

    def test_corrupt_cache_recovery(self) -> None:
        with tempfile.TemporaryDirectory(prefix="oos-cache-corrupt-") as td:
            with mock.patch.dict(os.environ, {"OOS_LAKESNES_CACHE_DIR": td}):
                path = lc.get_lakesnes_path(lakesnes=self.lakesnes)
                self.assertTrue(path.is_file())

                # Case 1: tiny garbage payload caught before dlopen
                path.write_bytes(b"corrupt")
                rebuilt = lc.get_lakesnes_path(lakesnes=self.lakesnes)
                self.assertEqual(rebuilt, path)
                self.assertGreater(rebuilt.stat().st_size, 1024)

                # Case 2: valid Mach-O/ELF magic prefix + >=1024 bytes, truncated body
                # caught during CDLL load and transparently rebuilt
                magic = (
                    b"\xcf\xfa\xed\xfe"
                    if sys.platform == "darwin"
                    else b"\x7fELF"
                )
                path.write_bytes(magic + b"\x00" * 2048)
                lib = lc.load_lakesnes_lib(lakesnes=self.lakesnes)
                self.assertIsNotNone(lib)
                self.assertGreater(path.stat().st_size, 4096)

    def test_hash_changes_on_source_header_and_flags(self) -> None:
        with tempfile.TemporaryDirectory(prefix="oos-cache-hash-") as td:
            root = Path(td)
            lake_copy = root / "lakesnes"
            shutil.copytree(self.lakesnes / "snes", lake_copy / "snes")
            cache_dir = root / "cache"

            with mock.patch.dict(os.environ, {"OOS_LAKESNES_CACHE_DIR": str(cache_dir)}):
                p_base = lc.get_lakesnes_path(lakesnes=lake_copy)

                # Changing a local header (cpu.h) must produce a new cache key
                cpu_h = lake_copy / "snes" / "cpu.h"
                cpu_h.write_text(cpu_h.read_text(encoding="utf-8") + "\n/* hdr-bump */\n", encoding="utf-8")
                p_hdr = lc.get_lakesnes_path(lakesnes=lake_copy)
                self.assertNotEqual(p_base.name, p_hdr.name)

                # Changing cpu.c must produce yet another cache key
                cpu_c = lake_copy / "snes" / "cpu.c"
                cpu_c.write_text(cpu_c.read_text(encoding="utf-8") + "\n/* src-bump */\n", encoding="utf-8")
                p_src = lc.get_lakesnes_path(lakesnes=lake_copy)
                self.assertNotIn(p_src.name, {p_base.name, p_hdr.name})

                # Changing compiler flags must produce yet another cache key
                p_flag = lc.get_lakesnes_path(lakesnes=lake_copy, extra_cflags=("-O1",))
                self.assertNotIn(p_flag.name, {p_base.name, p_hdr.name, p_src.name})

    def test_concurrent_threads_and_processes_cold_cache(self) -> None:
        # ThreadPoolExecutor race on cold cache
        with tempfile.TemporaryDirectory(prefix="oos-cache-threads-") as td:
            with mock.patch.dict(os.environ, {"OOS_LAKESNES_CACHE_DIR": td}):
                compile_calls = 0
                orig_compile = lc._compile_dylib

                def counted_compile(cmd, out_path):
                    nonlocal compile_calls
                    compile_calls += 1
                    return orig_compile(cmd, out_path)

                with mock.patch.object(lc, "_compile_dylib", side_effect=counted_compile):
                    with ThreadPoolExecutor(max_workers=8) as pool:
                        paths = list(
                            pool.map(
                                lambda _: lc.get_lakesnes_path(lakesnes=self.lakesnes),
                                range(16),
                            )
                        )
                self.assertEqual(len(set(paths)), 1)
                self.assertEqual(compile_calls, 1)

        # ProcessPoolExecutor race on cold cache
        with tempfile.TemporaryDirectory(prefix="oos-cache-procs-") as td:
            with ProcessPoolExecutor(max_workers=4) as pool:
                futures = [
                    pool.submit(_worker_load_in_subprocess, td, str(self.lakesnes))
                    for _ in range(8)
                ]
                results = [f.result() for f in futures]
            self.assertEqual(len({r[0] for r in results}), 1)
            self.assertEqual(len({r[1] for r in results}), 1)
            self.assertTrue(all(r[2] == 0x42 for r in results))
            dylibs = [p for p in Path(td).iterdir() if re.match(r"^libcpu-[0-9a-f]{16}\.", p.name)]
            self.assertEqual(len(dylibs), 1)

    def test_cpu_struct_execution_and_extra_blobs(self) -> None:
        with tempfile.TemporaryDirectory(prefix="oos-cache-exec-") as td:
            with mock.patch.dict(os.environ, {"OOS_LAKESNES_CACHE_DIR": td}):
                lib = lc.load_lakesnes_lib(lakesnes=self.lakesnes)
                self.assertIsNotNone(lib)
                self.assertIs(lib.cpu_init.restype, C.POINTER(lc.Cpu))
                self.assertEqual(lib.cpu_free.argtypes, [C.POINTER(lc.Cpu)])
                self.assertEqual(lib.cpu_reset.argtypes, [C.POINTER(lc.Cpu), C.c_bool])
                self.assertEqual(lib.cpu_runOpcode.argtypes, [C.POINTER(lc.Cpu)])

                mem = bytearray(0x10000)
                # 00:8000: REP #$20 (C2 20), LDA #$1234 (A9 34 12), CLC (18), ADC #$0010 (69 10 00), STP (DB)
                prog = bytes([0xC2, 0x20, 0xA9, 0x34, 0x12, 0x18, 0x69, 0x10, 0x00, 0xDB])
                mem[0x8000 : 0x8000 + len(prog)] = prog
                writes: list[tuple[int, int]] = []

                read_cb = C.CFUNCTYPE(C.c_uint8, C.c_void_p, C.c_uint32)(
                    lambda _, adr: mem[adr & 0xFFFF]
                )
                write_cb = C.CFUNCTYPE(None, C.c_void_p, C.c_uint32, C.c_uint8)(
                    lambda _, adr, val: writes.append((adr, val))
                )
                idle_cb = C.CFUNCTYPE(None, C.c_void_p, C.c_bool)(lambda *_: None)

                p = lib.cpu_init(None, read_cb, write_cb, idle_cb)
                try:
                    lib.cpu_reset(p, True)
                    cpu = p.contents
                    cpu.resetWanted = False
                    cpu.e = False
                    cpu.mf = True
                    cpu.xf = True
                    cpu.sp = 0x01FF
                    cpu.k = 0x00
                    cpu.pc = 0x8000
                    for _ in range(16):
                        if cpu.stopped:
                            break
                        lib.cpu_runOpcode(p)
                    self.assertTrue(cpu.stopped)
                    self.assertEqual(cpu.a, 0x1244)
                    self.assertFalse(cpu.mf)
                    self.assertFalse(cpu.c)
                    self.assertFalse(cpu.z)
                    self.assertFalse(cpu.n)
                finally:
                    lib.cpu_free(p)

                # Test extra_blobs (e.g. custom C harness compiled alongside cpu.c)
                helper_c = (
                    '#include "snes/cpu.h"\n'
                    "int oos_test_add(int x, int y) { return x + y; }\n"
                )
                custom_lib = lc.load_lakesnes_lib(
                    lakesnes=self.lakesnes,
                    extra_blobs={"helper.c": helper_c},
                )
                self.assertIsNotNone(custom_lib)
                custom_lib.oos_test_add.argtypes = [C.c_int, C.c_int]
                custom_lib.oos_test_add.restype = C.c_int
                self.assertEqual(custom_lib.oos_test_add(19, 23), 42)


class RunFastTestsSuiteTests(unittest.TestCase):
    def test_parallel_json_top10_and_strict_nonzero_exit(self) -> None:
        with tempfile.TemporaryDirectory(prefix="oos-rft-suite-") as td:
            root = Path(td)
            pass_test = root / "test_ok.py"
            pass_test.write_text(
                "import unittest\n"
                "class OkTest(unittest.TestCase):\n"
                "    def test_ok(self):\n"
                "        self.assertEqual(1 + 1, 2)\n",
                encoding="utf-8",
            )
            fail_test = root / "test_fail.py"
            fail_test.write_text(
                "import unittest\n"
                "class FailTest(unittest.TestCase):\n"
                "    def test_bad(self):\n"
                "        self.assertEqual(1, 2)\n",
                encoding="utf-8",
            )
            cli_test = root / "test_cli_compiled.py"
            cli_test.write_text(
                "import argparse\n"
                "ap = argparse.ArgumentParser()\n"
                "ap.add_argument('--rom', required=True)\n",
                encoding="utf-8",
            )
            script_test = root / "test_script.py"
            script_test.write_text(
                "if __name__ == '__main__':\n"
                "    assert 2 + 2 == 4\n",
                encoding="utf-8",
            )

            with mock.patch.object(
                rft,
                "discover_test_files",
                return_value=[pass_test, cli_test, script_test],
            ):
                report = rft.run_suite(jobs=2, stream_progress=False)
            self.assertEqual(report["exit_code"], 0)
            self.assertEqual(report["status"], "PASS")
            self.assertEqual(report["passed_files"], 2)
            self.assertEqual(report["cli_skipped_files"], 1)
            self.assertEqual(report["total_tests_run"], 1)
            self.assertEqual(len(report["top_slowest"]), 2)

            with mock.patch.object(
                rft,
                "discover_test_files",
                return_value=[pass_test, fail_test],
            ):
                fail_report = rft.run_suite(jobs=2, stream_progress=False)
            self.assertEqual(fail_report["exit_code"], 1)
            self.assertEqual(fail_report["status"], "FAIL")
            self.assertEqual(fail_report["failed_files"], 1)

    def test_changed_from_filter_and_prioritize(self) -> None:
        with tempfile.TemporaryDirectory(prefix="oos-rft-changed-") as td:
            root = Path(td)
            t1 = root / "test_alpha.py"
            t1.write_text(
                "import unittest\n"
                "# touches Sprites/NPCs/alpha.asm\n"
                "class A(unittest.TestCase):\n"
                "    def test_a(self): pass\n",
                encoding="utf-8",
            )
            t2 = root / "test_beta.py"
            t2.write_text(
                "import unittest\n"
                "class B(unittest.TestCase):\n"
                "    def test_b(self): pass\n",
                encoding="utf-8",
            )
            with mock.patch.object(rft, "discover_test_files", return_value=[t1, t2]), mock.patch.object(
                rft, "_git_changed_paths", return_value={"Sprites/NPCs/alpha.asm"}
            ):
                filtered = rft.run_suite(
                    jobs=2, changed_from="master", changed_mode="filter", stream_progress=False
                )
                self.assertEqual(filtered["total_files"], 1)
                self.assertEqual(filtered["results"][0]["file"], str(t1.resolve()))

                prioritized = rft.run_suite(
                    jobs=1, changed_from="master", changed_mode="prioritize", stream_progress=False
                )
                self.assertEqual(prioritized["total_files"], 2)
                impacted = [r for r in prioritized["results"] if r["impacted"]]
                self.assertEqual(len(impacted), 1)
                self.assertEqual(impacted[0]["file"], str(t1.resolve()))

    def test_explicit_files_mode(self) -> None:
        with tempfile.TemporaryDirectory(prefix="oos-rft-files-") as td:
            root = Path(td)
            t_pass = root / "test_one.py"
            t_pass.write_text(
                "import unittest\n"
                "class OneTest(unittest.TestCase):\n"
                "    def test_ok(self):\n"
                "        self.assertTrue(True)\n",
                encoding="utf-8",
            )
            t_other = root / "test_two.py"
            t_other.write_text(
                "import unittest\n"
                "class TwoTest(unittest.TestCase):\n"
                "    def test_bad(self):\n"
                "        self.fail('should not execute')\n",
                encoding="utf-8",
            )
            report = rft.run_suite(jobs=2, files=[t_pass], stream_progress=False)
            self.assertEqual(report["exit_code"], 0)
            self.assertEqual(report["total_files"], 1)
            self.assertEqual(report["passed_files"], 1)
            self.assertEqual(report["results"][0]["file"], str(t_pass.resolve()))


if __name__ == "__main__":
    unittest.main()

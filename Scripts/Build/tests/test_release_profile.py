#!/usr/bin/env python3
"""Release (1.0) profile: flag generation, compiled-flag proof, packaging, strict tests."""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import textwrap
import unittest
from unittest import mock
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
BUILD = ROOT / "Scripts" / "Build"
if str(BUILD) not in sys.path:
    sys.path.insert(0, str(BUILD))

import check_release_flags as crf  # noqa: E402
import package_beta_bps as pbps  # noqa: E402
import set_feature_flags as sff  # noqa: E402

SET_FLAGS = BUILD / "set_feature_flags.py"
CHECK = BUILD / "check_release_flags.py"
STRICT = ROOT / "Scripts" / "QA" / "strict_unittest.py"
MACROS = ROOT / "Util" / "macros.asm"


def _flags(*extra: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SET_FLAGS), "--macros", str(MACROS), "--dry-run", *extra],
        capture_output=True, text=True,
    )


def _parse(text: str) -> dict[str, int]:
    out = {}
    for line in text.splitlines():
        if line.startswith("!ENABLE_"):
            name, value = line[1:].split("=")
            out[name.strip()] = int(value)
    return out


def _sym(labels: list[str], sources: list[str]) -> str:
    lines = ["; wla symbolic information file", "", "[labels]"]
    lines += [f"60:{0xC000 + i:04X} {name}" for i, name in enumerate(labels)]
    lines += ["", "[source files]"]
    lines += [f"{i:04x} 00000000 {src}" for i, src in enumerate(sources)]
    return "\n".join(lines) + "\n"


def _rom(rng_bytes: bytes = crf.RNG_PIN_OFF_BYTES, size: int = 0x80000) -> bytes:
    data = bytearray((i * 7 + 3) & 0xFF for i in range(size))
    data[crf.RNG_PIN_PC:crf.RNG_PIN_PC + 3] = rng_bytes
    return bytes(data)


class ReleaseFlagProfileTest(unittest.TestCase):
    def test_release_profile_turns_forbidden_flags_off_and_keeps_the_rest(self) -> None:
        defaults = _parse(_flags("--profile", "defaults").stdout)
        proc = _flags("--profile", "release")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        release = _parse(proc.stdout)
        for name in sff.RELEASE_FORCED_OFF:
            self.assertEqual(release[name], 0, name)
        for name, value in defaults.items():
            if name not in sff.RELEASE_FORCED_OFF:
                self.assertEqual(release[name], value, name)
        self.assertEqual(defaults["ENABLE_BETA1_TEMP_UNLOCKS"], 1, "beta default should still be on")

    def test_release_profile_refuses_enabling_a_forbidden_flag(self) -> None:
        proc = _flags("--profile", "release", "--enable", "beta1_temp_unlocks")
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("ENABLE_BETA1_TEMP_UNLOCKS", proc.stderr)

    def test_build_rom_help_lists_release_profile(self) -> None:
        text = (BUILD / "build_rom.sh").read_text(encoding="utf-8")
        self.assertIn("defaults|release|all-on|all-off", text)
        self.assertIn("check_release_flags.py", text)


class CheckReleaseFlagsTest(unittest.TestCase):
    def _run(self, rom: bytes, sym: str) -> dict:
        with tempfile.TemporaryDirectory() as tmp:
            rom_p, sym_p = Path(tmp) / "c.sfc", Path(tmp) / "c.sym"
            rom_p.write_bytes(rom)
            sym_p.write_text(sym, encoding="utf-8")
            result = crf.check(rom_p, sym_p)
            cli = subprocess.run([sys.executable, str(CHECK), "--rom", str(rom_p)],
                                 capture_output=True, text=True)
            result["cli_rc"] = cli.returncode
            return result

    def test_clean_release_passes(self) -> None:
        r = self._run(_rom(), _sym(["Oracle_HorseForm_FrameTick"], ["Oracle_main.asm"]))
        self.assertTrue(r["release_clean"], r["violations"])
        self.assertEqual(r["cli_rc"], 0)

    def test_beta_unlock_labels_or_source_fail(self) -> None:
        r = self._run(_rom(), _sym(["Oracle_Beta1_TempUnlocks_Tick"], ["Core/beta1_temp_unlocks.asm"]))
        self.assertFalse(r["release_clean"])
        self.assertEqual([v["flag"] for v in r["violations"]], ["ENABLE_BETA1_TEMP_UNLOCKS"])
        self.assertEqual(r["cli_rc"], 1)

    def test_debug_tools_source_fails(self) -> None:
        r = self._run(_rom(), _sym(["DebugTools_Tick"], ["Util/item_cheat.asm"]))
        self.assertEqual([v["flag"] for v in r["violations"]], ["ENABLE_DEBUG_TOOLS"])

    def test_rng_pin_bytes_fail(self) -> None:
        r = self._run(_rom(crf.RNG_PIN_ON_BYTES), _sym(["Oracle_X"], ["Oracle_main.asm"]))
        self.assertEqual([v["flag"] for v in r["violations"]], ["ENABLE_RNG_PIN"])
        self.assertEqual(r["violations"][0]["state"], "pinned")

    def test_non_asar_sym_is_bad_input(self) -> None:
        r_code = None
        with tempfile.TemporaryDirectory() as tmp:
            rom_p, sym_p = Path(tmp) / "c.sfc", Path(tmp) / "c.sym"
            rom_p.write_bytes(_rom())
            sym_p.write_text("nothing here\n", encoding="utf-8")
            r_code = subprocess.run([sys.executable, str(CHECK), "--rom", str(rom_p)],
                                    capture_output=True, text=True).returncode
        self.assertEqual(r_code, 2)


class ReleasePackagingTest(unittest.TestCase):
    def setUp(self) -> None:
        try:
            self.flips = pbps.find_flips_bin()
        except FileNotFoundError:
            self.skipTest("flips binary not installed in this environment")

    def _package(self, tmp: Path, sym_text: str, **kwargs) -> dict:
        base, target = tmp / "base.sfc", tmp / "target.sfc"
        base.write_bytes(bytes((i * 37) & 0xFF for i in range(0x10000)))
        target.write_bytes(_rom())
        target.with_suffix(".sym").write_text(sym_text, encoding="utf-8")
        return pbps.package_beta_release(
            label="rel-test", out_dir=tmp / "out", vanilla_path=base, rom_path=target,
            flips_bin=self.flips, allow_custom_vanilla=True, profile="release",
            **kwargs,
        )

    # Static gates need a real Oracle ROM, so these tests stub the gate runner.
    # The compiled-flag proof runs before the gates either way.
    def test_release_refuses_rom_with_beta_unlocks(self) -> None:
        with mock.patch.object(pbps, "run_static_gates", return_value=(True, [])) as gates:
            with tempfile.TemporaryDirectory() as tmp:
                with self.assertRaisesRegex(RuntimeError, "ENABLE_BETA1_TEMP_UNLOCKS"):
                    self._package(Path(tmp), _sym(["Oracle_Beta1_TempUnlocks_Tick"],
                                                  ["Core/beta1_temp_unlocks.asm"]))
                self.assertFalse(list((Path(tmp) / "out").glob("*.bps")))
            gates.assert_not_called()

    def test_release_packages_clean_rom_without_showcase(self) -> None:
        with mock.patch.object(pbps, "run_static_gates", return_value=(True, [])):
            with tempfile.TemporaryDirectory() as tmp:
                manifest = self._package(Path(tmp), _sym(["Oracle_X"], ["Oracle_main.asm"]))
                self.assertEqual(manifest["profile"], "release")
                self.assertIsNone(manifest["showcase_srm"])
                self.assertTrue(manifest["release_flags"]["release_clean"])
                sym_out = Path(tmp) / "out" / manifest["symbols"]["file"]
                self.assertEqual(sym_out.read_text(encoding="utf-8"),
                                 (Path(tmp) / "target.sym").read_text(encoding="utf-8"))
                self.assertEqual(list((Path(tmp) / "out").glob("*.srm")), [])
                draft = (Path(tmp) / "out" / manifest["discord_draft_file"]).read_text(encoding="utf-8")
                self.assertIn("Release `rel-test`", draft)
                self.assertNotIn("Showcase", draft)

    def test_release_cannot_skip_gates(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ValueError, "cannot skip gates"):
                self._package(Path(tmp), _sym(["Oracle_X"], ["Oracle_main.asm"]), skip_gates=True)

    def test_cli_requires_profile(self) -> None:
        proc = subprocess.run([sys.executable, str(BUILD / "package_beta_bps.py"), "--label", "x"],
                              capture_output=True, text=True)
        self.assertEqual(proc.returncode, 2)
        self.assertIn("--profile", proc.stderr)


class StrictUnittestTest(unittest.TestCase):
    def _run(self, body: str) -> subprocess.CompletedProcess[str]:
        with tempfile.TemporaryDirectory() as tmp:
            test_file = Path(tmp) / "test_sample.py"
            test_file.write_text(textwrap.dedent(body), encoding="utf-8")
            # Relative path, as run_fast_tests.sh passes them from the repo root.
            return subprocess.run([sys.executable, str(STRICT), test_file.name],
                                  capture_output=True, text=True, cwd=tmp)

    def test_skip_fails(self) -> None:
        proc = self._run("""
            import unittest
            class T(unittest.TestCase):
                def test_ok(self): pass
                @unittest.skip("no rom")
                def test_rom(self): pass
        """)
        self.assertEqual(proc.returncode, 1, proc.stderr)
        self.assertIn("SKIP", proc.stderr)
        self.assertIn("no rom", proc.stderr)

    def test_all_pass(self) -> None:
        proc = self._run("""
            import unittest
            class T(unittest.TestCase):
                def test_ok(self): pass
        """)
        self.assertEqual(proc.returncode, 0, proc.stderr)


class SelectedRomTest(unittest.TestCase):
    def setUp(self) -> None:
        sys.path.insert(0, str(ROOT / "Tests"))
        import _test_rom
        self.mod = _test_rom
        self._env = {k: os.environ.get(k) for k in ("OOS_TEST_ROM", "OOS_TEST_ROM_REQUIRED")}

    def tearDown(self) -> None:
        for k, v in self._env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    def test_env_rom_wins_over_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            chosen, other = Path(tmp) / "chosen.sfc", Path(tmp) / "other.sfc"
            chosen.write_bytes(b"a")
            other.write_bytes(b"b")
            os.environ["OOS_TEST_ROM"] = str(chosen)
            self.assertEqual(self.mod.selected_rom(other), chosen)

    def test_required_without_env_raises_instead_of_falling_back(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            other = Path(tmp) / "other.sfc"
            other.write_bytes(b"b")
            os.environ.pop("OOS_TEST_ROM", None)
            os.environ["OOS_TEST_ROM_REQUIRED"] = "1"
            with self.assertRaises(FileNotFoundError):
                self.mod.selected_rom(other)

    def test_missing_env_rom_raises(self) -> None:
        os.environ["OOS_TEST_ROM"] = "/nonexistent/oos.sfc"
        os.environ.pop("OOS_TEST_ROM_REQUIRED", None)
        with self.assertRaises(FileNotFoundError):
            self.mod.selected_rom()


if __name__ == "__main__":
    unittest.main()

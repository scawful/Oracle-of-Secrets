#!/usr/bin/env python3
"""Native tests boot from the tracked oos168x.srm and fail loudly when it is missing."""
from __future__ import annotations

import importlib
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
NATIVE = ROOT / "Tests" / "native"
sys.path.insert(0, str(NATIVE))

import seed_save  # noqa: E402

SCRIPTS = ("dungeon_smoke", "dng01_softlock_proof", "special_soaring_bird", "whirlpool_goriya", "suite_runner",
           "spr02_quick_sprite_fixes", "twinrova_gbc_warp_proof")


def _load(name: str):
    try:
        return importlib.import_module(name)
    except ImportError as exc:  # mesen2_client_lib lives outside the repo
        raise unittest.SkipTest(f"{name}: {exc}")


class SeedSaveTests(unittest.TestCase):
    def test_missing_seed_raises_before_launch(self):
        for seed in (None, Path("/nonexistent/oos168x.srm")):
            with self.assertRaisesRegex(seed_save.MissingSeedError, "name entry"):
                seed_save.require_seed(seed)

    def test_existing_seed_is_returned(self):
        with tempfile.TemporaryDirectory() as tmp:
            srm = Path(tmp) / "x.srm"
            srm.write_bytes(b"\0" * 8192)
            self.assertEqual(seed_save.require_seed(str(srm)), srm)

    def test_resolve_prefers_this_checkout_then_common(self):
        with tempfile.TemporaryDirectory() as tmp:
            local, common = Path(tmp) / "wt", Path(tmp) / "main"
            self.assertEqual(seed_save.resolve_default_seed(local, common), common / seed_save.SEED_REL)
            (local / seed_save.SEED_REL).parent.mkdir(parents=True)
            (local / seed_save.SEED_REL).write_bytes(b"\0")
            self.assertEqual(seed_save.resolve_default_seed(local, common), local / seed_save.SEED_REL)

    def test_no_script_points_at_the_deleted_fixture(self):
        for name in SCRIPTS:
            src = (NATIVE / f"{name}.py").read_text(encoding="utf-8")
            code = "\n".join(line for line in src.splitlines() if not line.lstrip().startswith("#"))
            self.assertNotIn("claude-d8-boss-20261116", code, name)
            self.assertIn("seed_save import", src, name)


class ScriptDefaultsTests(unittest.TestCase):
    def test_default_seed_is_the_tracked_savestate(self):
        for name in ("dungeon_smoke", "dng01_softlock_proof", "spr02_quick_sprite_fixes"):
            mod = _load(name)
            self.assertTrue(str(mod.DEFAULT_SEED).endswith(str(seed_save.SEED_REL)), name)

    def test_dungeon_smoke_fails_loudly_on_missing_seed(self):
        mod = _load("dungeon_smoke")
        with tempfile.TemporaryDirectory() as tmp:
            rom = Path(tmp) / "x.sfc"
            rom.write_bytes(b"\0" * 1024)
            with self.assertRaisesRegex(seed_save.MissingSeedError, "name entry"):
                mod.main(["--rom", str(rom), "--seed", str(Path(tmp) / "gone.srm"), "--dry-run"])

    def test_dng01_fails_loudly_when_default_seed_is_gone(self):
        mod = _load("dng01_softlock_proof")
        with patch.object(mod, "DEFAULT_SEED", Path("/nonexistent/oos168x.srm")):
            with self.assertRaises(seed_save.MissingSeedError):
                mod.resolve_seed()

    def test_whirlpool_fails_loudly_on_missing_seed(self):
        mod = _load("whirlpool_goriya")
        self.assertTrue(str(mod.DEFAULT_SEED).endswith(str(seed_save.SEED_REL)))
        with tempfile.TemporaryDirectory() as tmp:
            rom = Path(tmp) / "x.sfc"
            rom.write_bytes(b"\0")
            rom.with_suffix(".sym").write_text("")
            with self.assertRaisesRegex(seed_save.MissingSeedError, "name entry"):
                mod.main(["--rom", str(rom), "--seed", str(Path(tmp) / "gone.srm")])

    def test_spr02_rejects_missing_seed_before_preparing_output(self):
        mod = _load("spr02_quick_sprite_fixes")
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "missing.srm"
            out = Path(tmp) / "proof"
            with patch.object(sys, "argv", ["spr02", "--rom", "unused.sfc", "--seed", str(missing), "--out", str(out)]):
                with self.assertRaisesRegex(seed_save.MissingSeedError, "SPR-02"):
                    mod.main()
            self.assertFalse(out.exists())

    def test_twinrova_runtime_uses_the_chosen_save(self):
        mod = _load("twinrova_gbc_warp_proof")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            args = (root / "rom.sfc", root / "work", root / "artifacts", {})
            with self.assertRaisesRegex(seed_save.MissingSeedError, "Twinrova"):
                mod.TwinrovaProofRuntime(*args, seed=root / "missing.srm")
            seed = root / "custom.srm"
            seed.write_bytes(bytes(8192))
            self.assertEqual(mod.TwinrovaProofRuntime(*args, seed=seed).seed, seed)
            self.assertEqual(mod.DEFAULT_SEED, seed_save.resolve_default_seed())

    def test_soaring_bird_default_seed(self):
        mod = _load("special_soaring_bird")
        self.assertTrue(str(mod.DEFAULT_SEED).endswith(str(seed_save.SEED_REL)))


if __name__ == "__main__":
    unittest.main()

"""Unit tests for Scripts/Farm/gpu_frame_triage.py (CPU fallback + optional CUDA parity)."""
from __future__ import annotations

import importlib.util
from pathlib import Path
import random
import tempfile
import unittest

from PIL import Image

REPO = Path(__file__).resolve().parents[1]
WINDBELL_GARBLED = Path(
    "/Users/scawful/src/hobby/oracle-of-secrets-scratch/qa-sweep-20261207/"
    "monkey_fuzz/episodes/WindBell_s0/tripwire/tripwire_pc_out_of_range_f1.png"
)
CLEAN_GAUNTLET_DIR = Path(
    "/Users/scawful/src/hobby/oracle-of-secrets-scratch/qa-sweep-20261207/gauntlet_clean"
)


def load_triage():
    spec = importlib.util.spec_from_file_location("gpu_frame_triage", REPO / "Scripts/Farm/gpu_frame_triage.py")
    mod = importlib.util.module_from_spec(spec)
    import sys
    sys.modules["gpu_frame_triage"] = mod
    spec.loader.exec_module(mod)
    return mod


def make_smooth_clean_frame(seed: int = 0) -> Image.Image:
    """Create a clean 256x224 synthetic SNES-like room frame (smooth walls, floor, HUD bar)."""
    im = Image.new("RGB", (256, 224))
    px = im.load()
    for y in range(224):
        for x in range(256):
            if y < 24:
                # Dark HUD bar with simple clean red heart block
                if 16 <= x < 64 and 8 <= y < 16:
                    px[x, y] = (210, 40, 40)
                else:
                    px[x, y] = (18, 22, 34)
            elif x < 24 or x >= 232 or y < 40 or y >= 204:
                # Smooth stone wall border
                px[x, y] = (92 + (seed % 7), 86, 104)
            else:
                # Subtle textured cobble floor
                shade = 128 + ((x // 4 + y // 4 + seed) % 3) * 8
                px[x, y] = (shade, shade - 8, shade - 14)
    return im


def make_blank_frame() -> Image.Image:
    return Image.new("RGB", (256, 224), (0, 0, 0))


def make_hud_garbled_frame() -> Image.Image:
    im = make_smooth_clean_frame(1)
    px = im.load()
    rng = random.Random(42)
    for y in range(24):
        for x in range(256):
            v = 250 if ((x + y) % 2 == 0) else rng.randint(0, 30)
            px[x, y] = (v, 255 - v, rng.randint(0, 255))
    return im


def make_tile_scrambled_frame() -> Image.Image:
    im = Image.new("RGB", (256, 224))
    px = im.load()
    rng = random.Random(99)
    for y in range(224):
        for x in range(256):
            v = rng.randint(0, 255)
            px[x, y] = (v, (v * 3) & 255, 255 - v)
    return im


class GpuFrameTriageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mod = load_triage()

    def test_synthetic_detectors_catch_each_anomaly_and_pass_clean(self):
        with tempfile.TemporaryDirectory(prefix="triage-test-") as tmp:
            root = Path(tmp)
            clean_a = root / "01_clean.png"
            clean_b = root / "02_clean_distinct.png"
            dup_b = root / "03_clean_dup.png"
            blank = root / "04_blank.png"
            hud_bad = root / "05_hud_garbled.png"
            vram_bad = root / "06_vram_scrambled.png"

            make_smooth_clean_frame(0).save(clean_a)
            make_smooth_clean_frame(4).save(clean_b)
            make_smooth_clean_frame(4).save(dup_b)
            make_blank_frame().save(blank)
            make_hud_garbled_frame().save(hud_bad)
            make_tile_scrambled_frame().save(vram_bad)

            # Batch size 2 exercises cross-batch consecutive duplicate handling too.
            rep = self.mod.triage_paths(
                [clean_a, clean_b, dup_b, blank, hud_bad, vram_bad],
                device="cpu",
                batch_size=2,
            )
            by_name = {Path(f["path"]).name: f for f in rep["frames"]}
            self.assertEqual(by_name["01_clean.png"]["flags"], [])
            self.assertEqual(by_name["02_clean_distinct.png"]["flags"], [])
            self.assertIn("stuck_duplicate", by_name["03_clean_dup.png"]["flags"])
            self.assertIn("blank_screen", by_name["04_blank.png"]["flags"])
            self.assertIn("hud_anomaly", by_name["05_hud_garbled.png"]["flags"])
            self.assertIn("tile_glitch", by_name["06_vram_scrambled.png"]["flags"])

    def test_windbell_garbled_flagged_without_false_flagging_clean_gauntlet(self):
        if not WINDBELL_GARBLED.is_file() or not CLEAN_GAUNTLET_DIR.is_dir():
            self.skipTest("QA sweep scratch screenshots not present on this host")
        clean_imgs = [
            p for p in self.mod.collect_pngs([CLEAN_GAUNTLET_DIR])
            if "savemenu_plain" not in p.name  # exact duplicate of savemenu_dirty in same dir
        ]
        rep = self.mod.triage_paths([WINDBELL_GARBLED, *clean_imgs], device="cpu", batch_size=32)
        by_path = {Path(f["path"]).resolve(): f for f in rep["frames"]}
        wb = by_path[WINDBELL_GARBLED.resolve()]
        self.assertIn("tile_glitch", wb["flags"], f"Expected WindBell $0147 flagged, got: {wb}")
        self.assertGreaterEqual(wb["glitch_score"], 0.7)
        false_flags = [
            (p.name, by_path[p]["flags"])
            for p in clean_imgs
            if any(fl in ("blank_screen", "tile_glitch", "hud_anomaly") for fl in by_path[p]["flags"])
        ]
        self.assertEqual(false_flags, [], f"False positives on clean gameplay frames: {false_flags}")


if __name__ == "__main__":
    unittest.main()

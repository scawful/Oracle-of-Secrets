"""Regression tests for Wing 3 timber wall-kit convex corners (104-107 / 10C-10F).

Guards against the inverted concave-template bug where bright ceiling-rim chars
($43/$44/$4B/$51/$67) bled across outer edges of interior pillars and partitions
in Rooms $011D (Blind's Hut), $0104 (Link's House), $010F (Kaly Hotel), $0106,
and $011A.
"""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import unittest

REPO = Path(__file__).resolve().parents[1]
WP_DIR = REPO / "Dungeons/Data/wall_profiles"

TIMBER_WORD_FILES = (
    "lw_houses_timber.words.json",
    "lw_ranch_timber.words.json",
    "lw_fortune_smith_timber.words.json",
)

# Bright ceiling-rim chars that must NEVER appear on convex corner classes 104-107/10C-10F.
FORBIDDEN_CEILING_RIM_CHARS = {0x43, 0x44, 0x4B, 0x51, 0x67}


def _flip_word(ws: str, *, fh: bool = False, fv: bool = False) -> str:
    w = int(ws.lstrip("$"), 16)
    if fh:
        w ^= 0x4000
    if fv:
        w ^= 0x8000
    return f"${w:04X}"


def _mirror_4x4(words: list[str], *, fh: bool = False, fv: bool = False) -> list[str]:
    out = [""] * 16
    for c in range(4):
        for r in range(4):
            nc = (3 - c) if fh else c
            nr = (3 - r) if fv else r
            out[nc * 4 + nr] = _flip_word(words[c * 4 + r], fh=fh, fv=fv)
    return out


class TimberConvexCornerTests(unittest.TestCase):
    def test_convex_corners_free_of_ceiling_rim_bleed_and_symmetric(self) -> None:
        base_104: list[str] | None = None
        for name in TIMBER_WORD_FILES:
            data = json.loads((WP_DIR / name).read_text())
            cl = data["classes"]
            c104 = cl["104"]
            self.assertEqual(len(c104), 16, f"{name}: 104 must be 16 words")
            if base_104 is None:
                base_104 = c104
            else:
                self.assertEqual(c104, base_104, f"{name}: 104 diverged from lw_houses_timber")

            # Verify exact H/V mirror symmetry across 104(SE), 105(NE), 106(SW), 107(NW)
            self.assertEqual(cl["105"], _mirror_4x4(c104, fh=False, fv=True), f"{name}: 105 != V-flip(104)")
            self.assertEqual(cl["106"], _mirror_4x4(c104, fh=True, fv=False), f"{name}: 106 != H-flip(104)")
            self.assertEqual(cl["107"], _mirror_4x4(c104, fh=True, fv=True), f"{name}: 107 != HV-flip(104)")

            # Verify BG2 convex corners 10C..10F match 104..107 chars & flips using darker Pal 4 ($10xx)
            def _to_pal4(words: list[str]) -> list[str]:
                out = []
                for ws in words:
                    w = int(ws.lstrip("$"), 16)
                    if (w & 0x1C00) == 0x0800:
                        w = (w & ~0x1C00) | 0x1000
                    out.append(f"${w:04X}")
                return out
            self.assertEqual(cl["10C"], _to_pal4(cl["104"]), f"{name}: 10C != Pal4(104)")
            self.assertEqual(cl["10D"], _to_pal4(cl["105"]), f"{name}: 10D != Pal4(105)")
            self.assertEqual(cl["10E"], _to_pal4(cl["106"]), f"{name}: 10E != Pal4(106)")
            self.assertEqual(cl["10F"], _to_pal4(cl["107"]), f"{name}: 10F != Pal4(107)")

            # No bright ceiling-rim chars on any convex corner class
            for cls_id in ("104", "105", "106", "107", "10C", "10D", "10E", "10F"):
                for ws in cl[cls_id]:
                    ch = int(ws.lstrip("$"), 16) & 0x3FF
                    self.assertNotIn(
                        ch,
                        FORBIDDEN_CEILING_RIM_CHARS,
                        f"{name} class {cls_id} contains ceiling-rim char ${ch:02X} ({ws})",
                    )

            # Verify 104 off-diagonal triangles align seamlessly with 001 (below-left) & 061 (above-right)
            self.assertEqual(c104[1:4], ["$0845", "$C847", "$C849"], f"{name}: 104 col0 must match 001 rows 1..3")
            self.assertEqual(c104[4], "$884C", f"{name}: 104 (1,0) must match 061 col1")
            self.assertEqual(c104[8:10], ["$C84F", "$4853"], f"{name}: 104 col2 rows 0..1 must match 061 col2")
            self.assertEqual(c104[12:15], ["$C850", "$4854", "$C850"], f"{name}: 104 col3 rows 0..2 must match 061 col3")

    def test_generated_wall_profiles_up_to_date(self) -> None:
        res = subprocess.run(
            [sys.executable, str(REPO / "Scripts/Generate/gen_wall_profiles.py"), "build", "--check"],
            cwd=REPO,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(res.returncode, 0, f"gen_wall_profiles.py build --check failed:\n{res.stdout}\n{res.stderr}")


if __name__ == "__main__":
    unittest.main()

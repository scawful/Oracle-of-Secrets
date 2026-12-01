#!/usr/bin/env python3
"""Stage the Clean Sky Cloud Purge + Vanilla ALTTP 0x95 Animated $59 Cloud Sea.

Deterministic, strictly isolated, and byte-reversible stager transforming an
editable OOSOW192 baseline ROM into a clean post-purge image without touching
live `.yazeproj/`, `Roms/`, or `DevBuilds/`:

  1. Extracts the 23 classic ALTTP Death Mountain cloud Tile16s from vanilla
     Map 0x95 (`0x78000`, `0xD40..0xD59` excluding forest `< 0x160`), mapping:
       - `0x16F` -> `0x1DE7` (Slot 7 `$27`, pure white `[7]`, pal 7)
       - `0x17F` -> `0x1DEB` (Slot 7 `$2B`, soft cyan shadow `[5]`, pal 7)
       - `0x1D6..0x1DD` -> `0x1DD6..0x1DDD` (live animated `$59` edges, H/V flip preserved)
       - `< 0x160` -> `0x1DE3` (Slot 7 `$23`, transparent `$764C` sky void, pal 7)
     and writes them into the 10 `$94`-exclusive slots (`0x07D, 0x0C1, 0x0D0,
     0x0E7, 0x0F8, 0x0FD, 0x105, 0x10D, 0x118, 0x119`) + 13 verified `0`-use
     `0`-pin free `< 0xC00` slots (`0x15F..0x800` incl. `0x3E0, 0x668, 0x669,
     0x66A, 0x66C, 0x800`, keeping `0x018` and `0x196` untouched).
  2. Composes Map `$94` via `--clouds-94 sweeping32|vanilla95` (default
     `sweeping32`: grand asymmetric sweeping classic ALTTP cumulus ridges over
     ~53% open azure sky; zero oval egg clusters, zero hatched insides) and
     verifies every Tile8 pixel seam across the 32x32 wrapping torus.
  3. Syncs `0x16E, 0x7FF, 0x8CE, 0x8DC, 0x8F4, 0xC04, 0xC05` & kept `MC_BRIDGE_*`
     / `SPIRE_STAIR_*` Tile16 words from literal-donor `sky_cloud_cliffs_catalog.json`
     and neutralizes ONLY un-repurposed Sky purged procedural cloud slots to `0x128`.
  4. Across `$84-$86, $8D-$8F`: replaces all `MC_CLF_CLD_*` skirts with crisp
     Minish Cap cliff feet and purges all `MC_CLD_*` belly/blob cells to `0x128`.
     On `$87`: replaces `SPIRE_CLF_CLD_*` skirts with snow-cliff feet, preserves
     `gF2` step-downs, and strips all 80 static cloud cells to `0x128`.
  5. Preserves 100% of the 183 non-Sky maps, `$8C` layout, locked `$8E/$8F`
     bridge end art, entrances/exits, `16/16` Sky NPCs, and Wind Tribe Tile16s.

Usage:
  python3 Scripts/Proposals/stage_sky_cloud_purge.py --in <base.sfc> --out <staged.sfc> [--clouds-94 sweeping32|vanilla95] [--dry-run]
  python3 Scripts/Proposals/stage_sky_cloud_purge.py --in <base.sfc> --out <staged.sfc> [--clouds-94 sweeping32|vanilla95] --verify
  python3 Scripts/Proposals/stage_sky_cloud_purge.py --revert --receipt <receipt.json> --out <target.sfc>
"""
from __future__ import annotations

import argparse
import hashlib
import json
import struct
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
BUILD_DIR = ROOT / "Scripts" / "Build"
PROPOSAL_DIR = ROOT / "Scripts" / "Proposals"
GEN_DIR = ROOT / "Scripts" / "Generate"

for p in (BUILD_DIR, PROPOSAL_DIR, GEN_DIR):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import check_overworld_seams as cos  # noqa: E402
import check_tile16_pins as ctp  # noqa: E402
import install_sky_cloud_cliffs_kit as ikit  # noqa: E402
import lyra_native_loaders as lnl  # noqa: E402
import patch_sky_87_tower_entrance as p87  # noqa: E402
import sheet_codec  # noqa: E402
import stage_sky_islands_overworld as ssio  # noqa: E402

SCRATCH_DIR = Path("/Users/scawful/src/hobby/oracle-of-secrets-scratch/sky-87-rebase-20261125")
DEFAULT_IN = SCRATCH_DIR / "baseline_9146c52d.sfc"
DEFAULT_OUT = SCRATCH_DIR / "candidate_B_purge_v2_87fix_base.sfc"
DEFAULT_VANILLA_ROM = Path("/Users/scawful/src/hobby/oracle-of-secrets/Roms/vanilla.sfc")
CATALOG_PATH = ROOT / "Data" / "graphics" / "sky_overworld" / "sky_cloud_cliffs_catalog.json"
GF1_TXT_PATH = ROOT / "Data" / "graphics" / "sky_overworld" / "gF1.txt"
GE2_TXT_PATH = ROOT / "Data" / "graphics" / "sky_overworld" / "gE2.txt"

TILE16_PC = 0x1E8000
VANILLA_TILE16_PC = 0x78000
SKY_MAPS_EDITED = (0x84, 0x85, 0x86, 0x87, 0x8C, 0x8D, 0x8E, 0x8F)

# 23 vanilla ALTTP Death Mountain Overlay 0x95 cloud Tile16s (0xD40..0xD59 minus forest-only 0xD52/0xD57/0xD58)
# placed into 10 $94-exclusive IDs + 13 verified 0-use 0-pin free < 0xC00 slots (keeping 0x018 & 0x196 untouched).
VANILLA95_TO_TARGET_TILE16: dict[int, int] = {
    0xD40: 0x0F8,
    0xD41: 0x07D,
    0xD42: 0x0C1,
    0xD43: 0x0D0,
    0xD44: 0x0E7,
    0xD45: 0x0FD,
    0xD46: 0x105,
    0xD47: 0x10D,
    0xD48: 0x118,
    0xD49: 0x119,
    0xD4A: 0x15F,
    0xD4B: 0x161,
    0xD4C: 0x16A,
    0xD4D: 0x326,
    0xD4E: 0x800,
    0xD4F: 0x3CE,
    0xD50: 0x3D0,
    0xD51: 0x3DF,
    0xD53: 0x3E0,
    0xD54: 0x668,
    0xD55: 0x669,
    0xD56: 0x66A,
    0xD59: 0x66C,
}

# Canonical 4-word definitions mapped from vanilla 0x95 (0x16F->0x1DE7, 0x17F->0x1DEB, 0x1D6..0x1DD->pal7, <0x160->0x1DE3)
CLOUD95_TILE16_DEFS: dict[int, tuple[int, int, int, int]] = {
    0x0F8: (0x1DE7, 0x1DE7, 0x1DE7, 0x1DE7),  # v0xD40: pure white body [7]
    0x07D: (0x1DE7, 0x1DD9, 0x1DD9, 0x1DEB),  # v0xD41: white->cyan SE diagonal
    0x0C1: (0x1DD8, 0x5DD8, 0x1DEB, 0x1DEB),  # v0xD42: white center -> cyan saddle
    0x0D0: (0x5DD9, 0x1DE7, 0x1DEB, 0x5DD9),  # v0xD43: white->cyan SW diagonal
    0x0E7: (0x1DE7, 0x1DD9, 0x1DE7, 0x9DD9),  # v0xD44: white w/ R dimple
    0x0FD: (0x1DEB, 0x1DD7, 0x1DD7, 0x1DE3),  # v0xD45: cyan SE outer lobe
    0x105: (0x1DE3, 0x5DDB, 0x5DDB, 0x1DE7),  # v0xD46: NW ascending outer crest
    0x10D: (0x1DEB, 0x1DEB, 0x1DEB, 0x1DEB),  # v0xD47: solid cyan shadow [5]
    0x118: (0x1DEB, 0x1DD7, 0x1DD7, 0x1DE3),  # v0xD48: cyan SE outer lobe (variant)
    0x119: (0x5DD7, 0x1DEB, 0x1DE3, 0x5DD7),  # v0xD49: cyan SW outer lobe
    0x15F: (0x1DD8, 0x5DD8, 0x1DD6, 0x5DD6),  # v0xD4A: scalloped cyan arch under white
    0x161: (0x1DDB, 0x1DE3, 0x1DE7, 0x1DDB),  # v0xD4B: NE descending outer crest
    0x16A: (0x1DE3, 0x5DDB, 0x1DE3, 0x5DDC),  # v0xD4C: upper-left rounded cap
    0x326: (0x1DEB, 0x1DEB, 0x1DD6, 0x5DD6),  # v0xD4D: scalloped cyan arch under cyan
    0x800: (0x5DD7, 0x1DEB, 0x1DE3, 0x5DD7),  # v0xD4E: cyan SW outer lobe (variant)
    0x3CE: (0x5DD9, 0x1DE7, 0xDDD9, 0x1DE7),  # v0xD4F: white w/ L dimple
    0x3D0: (0x1DDB, 0x1DE3, 0x1DDC, 0x1DE3),  # v0xD50: upper-right rounded cap
    0x3DF: (0x1DE3, 0x5DDD, 0x1DE3, 0x5DD7),  # v0xD51: left overhang undercut
    0x3E0: (0x1DDD, 0x1DE3, 0x1DD7, 0x1DE3),  # v0xD53: right overhang undercut
    0x668: (0x1DDA, 0x5DDB, 0x1DE7, 0x1DE7),  # v0xD54: top white crest (dip)
    0x669: (0x1DDA, 0x5DDA, 0x1DE7, 0x1DE7),  # v0xD55: top white crest (smooth)
    0x66A: (0x1DDB, 0x1DE3, 0x1DE7, 0x1DDB),  # v0xD56: NE descending outer crest (variant)
    0x66C: (0x1DE3, 0x5DDB, 0x5DDB, 0x1DE7),  # v0xD59: NW ascending outer crest (variant)
}

RESTORED_94_CLOUD_TILE16 = CLOUD95_TILE16_DEFS

# Cloned pre_fy Minish Cap cliff-foot Tile16s stored in verified 0-use 0-pin Sky slots
# so c3a3de2f Red Rock / Snowpeak tiles 0x46E, 0x47F, 0x529 remain 100% byte-identical.
SKY_CLIFF_FOOT_DEFS: dict[int, tuple[int, int, int, int]] = {
    0x6E0: (0x8C61, 0xCC50, 0x8C62, 0xCC66),  # pre_fy 0x46E: MC_CLF_CLD_SW foot
    0x6E1: (0x8C4F, 0xCC50, 0x8C67, 0xCC69),  # pre_fy 0x47F: MC_CLF_CLD_S foot
    0x6E2: (0x8C4F, 0xCC6B, 0x8C6C, 0xCC6D),  # pre_fy 0x529: MC_CLF_CLD_SE foot
}

LEGACY_PRESERVED_TILE16_SLOTS: tuple[int, ...] = (
    0x018, 0x196, 0x46E, 0x47F, 0x529, 0x7F4, 0x7F7, 0x818, 0x819, 0x81B,
    0xC9C, 0xC9D, 0xCC9, 0xCED, 0xCF1,
)

# Exact vanilla ALTTP Map 0x95 16x16 repeating cloud pattern (tiled 2x2 across 32x32, forest < 0x160 -> 0x018)
_VANILLA95_16X16_TOKENS: tuple[tuple[str, ...], ...] = (
    ("D40", "D40", "D40", "D40", "D41", "D42", "D43", "D40", "D40", "D40", "D40", "D44", "D45", ".",   ".",   "D46"),
    ("D40", "D40", "D40", "D41", "D47", "D48", "D49", "D4A", "D43", "D40", "D40", "D40", "D4B", ".",   "D4C", "D40"),
    ("D40", "D40", "D41", "D4D", "D45", ".",   ".",   ".",   "D4E", "D4F", "D40", "D40", "D40", "D50", "D51", "D43"),
    ("D4A", "D4A", "D48", ".",   ".",   ".",   ".",   ".",   "D4C", "D40", "D40", "D40", "D41", "D53", ".",   "D49"),
    (".",   ".",   ".",   ".",   ".",   ".",   ".",   ".",   "D51", "D43", "D41", "D42", "D45", ".",   ".",   "."  ),
    (".",   ".",   ".",   ".",   ".",   ".",   ".",   ".",   ".",   "D49", "D4D", "D48", ".",   ".",   ".",   "."  ),
    (".",   ".",   ".",   ".",   ".",   ".",   ".",   ".",   ".",   ".",   ".",   "D46", "D54", "D55", "D56", "."  ),
    ("D4B", ".",   ".",   ".",   ".",   ".",   ".",   ".",   ".",   ".",   "D4C", "D40", "D40", "D40", "D40", "D55"),
    ("D40", "D50", ".",   ".",   ".",   ".",   ".",   ".",   ".",   ".",   "D51", "D43", "D40", "D40", "D40", "D40"),
    ("D41", "D53", ".",   ".",   ".",   ".",   ".",   ".",   ".",   ".",   ".",   "D49", "D4A", "D4A", "D43", "D40"),
    ("D45", ".",   ".",   ".",   ".",   ".",   ".",   ".",   ".",   ".",   ".",   ".",   ".",   ".",   "D4E", "D4A"),
    (".",   ".",   ".",   ".",   ".",   ".",   ".",   ".",   ".",   ".",   ".",   ".",   ".",   ".",   ".",   "."  ),
    (".",   ".",   ".",   ".",   ".",   ".",   ".",   "D46", "D54", "D55", "D56", ".",   ".",   ".",   ".",   "."  ),
    (".",   ".",   ".",   ".",   "D59", "D55", "D55", "D40", "D40", "D40", "D40", "D55", "D4B", ".",   ".",   "."  ),
    (".",   "D46", "D54", "D55", "D40", "D40", "D40", "D40", "D40", "D40", "D40", "D40", "D40", "D50", ".",   "."  ),
    ("D59", "D40", "D40", "D40", "D40", "D40", "D40", "D40", "D40", "D40", "D40", "D40", "D41", "D53", ".",   "."  ),
)

# Sweeping 32x32 asymmetric classic ALTTP cumulus formations (542/1024 = 52.9% open azure sky, zero oval egg clusters)
_SWEEPING32_TOKEN_ROWS: tuple[str, ...] = (
    "D40 D40 D40 D40 D40 D40 D40 D40 D55 D56  .   .   .   .   .   .   .   .   .   .   .   .  D49 D4A D43 D40 D40 D40 D40 D40 D40 D40",
    "D40 D40 D40 D40 D40 D40 D40 D40 D40 D40 D56  .   .   .   .   .   .   .   .   .   .   .   .   .  D4E D4A D43 D40 D40 D40 D40 D40",
    "D40 D40 D40 D40 D40 D40 D40 D40 D40 D40 D40 D55 D55 D56  .   .   .  D46 D54 D55 D55 D56  .   .   .   .  D49 D4A D43 D40 D40 D40",
    "D40 D40 D40 D40 D40 D40 D40 D40 D40 D40 D40 D40 D40 D40 D50  .  D4C D40 D40 D40 D40 D40 D50  .   .   .   .   .  D4E D4A D43 D40",
    "D4A D4A D43 D40 D40 D40 D40 D41 D42 D42 D42 D42 D42 D42 D53  .  D51 D43 D40 D40 D40 D41 D53  .   .   .   .   .   .   .  D49 D4A",
    " .   .  D49 D4A D43 D40 D41 D4D D4D D4D D4D D4D D4D D45  .   .   .  D49 D4A D4A D4A D48  .   .   .   .   .   .   .   .   .   . ",
    " .   .   .   .  D49 D4A D48  .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   . ",
    " .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   . ",
    " .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   . ",
    " .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .  D46 D54 D55 D55 D55 D56  .   .   .   .   .   .   . ",
    " .   .  D46 D54 D54 D55 D56  .   .   .   .   .   .   .   .  D46 D54 D54 D55 D40 D40 D40 D40 D40 D40 D55 D56  .   .   .   .   . ",
    " .  D4C D40 D40 D40 D40 D40 D55 D56  .   .   .   .  D46 D55 D40 D40 D40 D40 D40 D40 D40 D40 D40 D40 D40 D40 D55 D56  .   .   . ",
    " .  D51 D43 D40 D40 D40 D40 D40 D40 D56  .   .  D4C D40 D40 D40 D40 D40 D40 D40 D40 D40 D40 D40 D40 D40 D40 D40 D40 D55 D56  . ",
    " .   .  D49 D4A D4A D43 D40 D40 D40 D40 D50  .  D51 D43 D40 D40 D40 D40 D40 D40 D40 D40 D40 D40 D40 D40 D40 D40 D40 D40 D40 D50",
    " .   .   .   .   .  D49 D4A D43 D41 D42 D53  .   .  D49 D4A D43 D40 D40 D40 D40 D40 D40 D40 D40 D40 D40 D40 D40 D40 D40 D41 D53",
    " .   .   .   .   .   .   .  D4E D4D D48  .   .   .   .   .  D49 D4A D4A D4A D4A D4A D4A D4A D4A D43 D41 D42 D42 D42 D42 D48  . ",
    " .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .  D4E D4D D4D D4D D4D D48  .   . ",
    " .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   . ",
    " .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   . ",
    " .   .   .   .   .   .   .   .   .  D46 D54 D55 D55 D55 D55 D55 D56  .   .   .   .   .   .   .   .   .   .   .   .   .   .   . ",
    " .   .   .   .  D46 D54 D55 D55 D55 D40 D40 D40 D40 D40 D40 D40 D40 D56  .   .   .   .   .   .   .   .   .   .   .   .   .   . ",
    " .   .   .  D46 D40 D40 D40 D40 D40 D40 D40 D40 D40 D40 D40 D40 D40 D40 D56  .   .   .  D46 D55 D54 D55 D56  .   .   .   .   . ",
    " .   .  D4C D40 D40 D40 D40 D40 D40 D40 D40 D40 D40 D40 D40 D40 D40 D40 D40 D50  .  D4C D40 D40 D40 D40 D40 D55 D55 D56  .   . ",
    " .   .  D51 D43 D40 D40 D40 D40 D40 D40 D41 D42 D42 D42 D42 D42 D42 D42 D42 D53  .  D51 D43 D40 D40 D40 D40 D40 D40 D40 D50  . ",
    " .   .   .  D4E D4A D4A D43 D40 D40 D41 D4D D4D D4D D4D D4D D4D D4D D4D D48  .   .   .  D49 D4A D43 D41 D42 D42 D42 D42 D53  . ",
    " .   .   .   .   .   .  D49 D4A D4A D45  .   .   .   .   .   .   .   .   .   .   .   .   .   .  D49 D4D D4D D4D D4D D48  .   . ",
    " .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   . ",
    " .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .  D46 D55 D54 D55 D55 D56  .   .   .   .   . ",
    " .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .  D46 D40 D40 D40 D40 D40 D40 D56  .   .   .   . ",
    " .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .  D4C D40 D40 D40 D40 D40 D40 D40 D40 D55 D55 D56  . ",
    "D55 D56  .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .   .  D51 D43 D40 D40 D40 D40 D40 D40 D40 D40 D40 D40 D55",
    "D40 D40 D55 D54 D54 D54 D55 D56  .   .   .   .   .   .   .   .   .   .   .   .  D49 D4A D43 D40 D40 D40 D40 D40 D40 D40 D40 D40",
)

# Purged procedural cloud Tile16 IDs (must appear 0 times on all 8 Sky maps after purge)
MC_CLOUD_BLOBS: frozenset[int] = frozenset({
    0xC9C, 0xC9D, 0xCED, 0xCEE, 0xCF0, 0xCF1,  # unused legacy side/stair skirt slots
    0xC9F, 0xCA4, 0xCAF, 0xCB4,                 # MC_CLD_BELLY_*
    0xCB5, 0xCC9, 0xCD6, 0xCD8, 0xCDD, 0xCE0, 0xCE1, 0xCE2, 0xCE3,  # MC_CLD_* blobs
})
MC_CLOUD_SKIRTS: frozenset[int] = frozenset({0xC06, 0xC6B, 0xC6D, 0xC6E, 0xC93, 0xC94})

SPIRE_CLOUD_SKIRTS: frozenset[int] = frozenset({0xABC, 0xABF, 0xACB, 0xAE9})
SPIRE_CLOUD_BELLIES: frozenset[int] = frozenset({0xB03, 0xB0C, 0xB84})

PURGED_TILE16_ALL: frozenset[int] = MC_CLOUD_BLOBS | MC_CLOUD_SKIRTS | SPIRE_CLOUD_SKIRTS | SPIRE_CLOUD_BELLIES

# Exact legacy Sky cloud 4-word Tile16 definitions (from baseline_live_37e4524d).
# If a slot in PURGED_TILE16_ALL differs from these bytes OR is used on any of
# the 184 non-Sky maps, it has been repurposed (e.g. 0xC9C/0xC9D/0xCC9/0xCED/0xCF1
# in eaad3ac9) and must NEVER be neutralized.
LEGACY_PURGED_TILE16_WORDS: dict[int, tuple[int, int, int, int]] = {
    0xABC: (0x11E0, 0x11E1, 0x11E2, 0x11E4),
    0xABF: (0x51E1, 0x51E0, 0x51E4, 0x51E2),
    0xACB: (0x11E5, 0x11E6, 0x11EB, 0x11EC),
    0xAE9: (0x11EE, 0x11F0, 0x11F1, 0x11F3),
    0xB03: (0x1DF4, 0x1DF5, 0x1DF6, 0x1DF8),
    0xB0C: (0x5DF5, 0x5DF4, 0x5DF8, 0x5DF6),
    0xB84: (0x1DF9, 0x1DFA, 0x1DFB, 0x1DFC),
    0xC06: (0x10C3, 0x10C4, 0x10C5, 0x10C6),
    0xC6B: (0x50C4, 0x50C3, 0x50C6, 0x50C5),
    0xC6D: (0x50C4, 0x10C4, 0x50C6, 0x10C6),
    0xC6E: (0x10C7, 0x50C7, 0x10C9, 0x50C9),
    0xC93: (0x50C4, 0x10CA, 0x50C6, 0x10CE),
    0xC94: (0x50CA, 0x10C4, 0x50CE, 0x10C6),
    0xC9C: (0x50C4, 0x10D0, 0x50C6, 0x10D1),
    0xC9D: (0x50D0, 0x10C4, 0x50D1, 0x10C6),
    0xC9F: (0x10D6, 0x10DD, 0x10DF, 0x10E4),
    0xCA4: (0x50DD, 0x50D6, 0x50E4, 0x50DF),
    0xCAF: (0x10DD, 0x10DD, 0x10E4, 0x10E4),
    0xCB4: (0x10E8, 0x10E8, 0x10EC, 0x10EC),
    0xCB5: (0x10ED, 0x10EE, 0x10EF, 0x10F7),
    0xCC9: (0x10FB, 0x10FB, 0x10F7, 0x10F7),
    0xCD6: (0x50EE, 0x50ED, 0x50F7, 0x50EF),
    0xCD8: (0x10FD, 0x10F7, 0x10FD, 0x10F7),
    0xCDD: (0x10F7, 0x10F7, 0x10F7, 0x10F7),
    0xCE0: (0x50F7, 0x50FD, 0x50F7, 0x50FD),
    0xCE1: (0x10D6, 0x10DD, 0x10DF, 0x10E4),
    0xCE2: (0x10DD, 0x10DD, 0x10E4, 0x10E4),
    0xCE3: (0x50DD, 0x50D6, 0x50E4, 0x50DF),
    0xCED: (0x10D2, 0x10D3, 0x10D5, 0x10D7),
    0xCEE: (0x90D5, 0x90D7, 0x90D2, 0x90D3),
    0xCF0: (0x50D3, 0x50D2, 0x50D7, 0x50D5),
    0xCF1: (0xD0D7, 0xD0D5, 0xD0D3, 0xD0D2),
}

# All legacy static white cloud tiles on $87 (21 NW/NE upper puff cells + 59 E/W flanking wing cells -> 0x128)
STATIC_CLOUD_87: frozenset[int] = frozenset({
    0x56B, 0x5CC, 0x5CD, 0x604, 0x606, 0x608, 0x663, 0x664, 0x6EE, 0x7A1,
})

# Exact floating NW and NE upper white static cloud puffs on $87 (verified 0x128 after purge)
SPIRE87_NW_NE_PUFF_CELLS: frozenset[tuple[int, int]] = frozenset({
    # NW upper puff (x=2..6, y=5..7)
    (3, 5), (4, 5), (5, 5),
    (2, 6), (3, 6), (4, 6), (5, 6), (6, 6),
    (3, 7), (4, 7), (5, 7), (6, 7),
    # NE upper puff (x=25..28, y=4..6)
    (25, 4), (26, 4), (27, 4),
    (24, 5), (25, 5), (26, 5), (27, 5), (28, 5),
    (25, 6), (26, 6), (27, 6), (28, 6),
})

LOCKED_BRIDGE_BOXES: dict[int, tuple[range, range]] = {
    0x8E: (range(22, 32), range(13, 19)),
    0x8F: (range(0, 4), range(13, 19)),
}


def _assert_safe_target(path: Path, *, in_rom: Path | None = None) -> None:
    """Refuse protected/live paths or overwriting input baseline with rc=3."""
    ssio._assert_safe_out_path(path)
    resolved = path.resolve()
    name = resolved.name
    if (
        name.startswith("baseline_live_")
        or name == "base_rom.sfc"
        or name.startswith("rom.pre")
        or (in_rom is not None and resolved == in_rom.resolve())
    ):
        print(f"ERROR: Refusing protected or input ROM target: {resolved}", file=sys.stderr)
        sys.exit(3)


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _transform_grass_snow_cliff_grid(map_id: int, grid: list[list[int]]) -> list[list[int]]:
    """Replace all cloud skirts/bellies/blobs on $84-$86, $8D-$8F using neighbor geometry."""
    out = [list(row) for row in grid]
    for y in range(32):
        for x in range(32):
            tid = grid[y][x]
            if tid in MC_CLOUD_BLOBS:
                out[y][x] = 0x128
            elif tid == 0xC06:  # MC_CLF_CLD_SW (under 0x8D9)
                out[y][x] = 0x6E0
            elif tid == 0xC6B:  # MC_CLF_CLD_SE (under 0x8E0, or 0x8EA bridge return on $8D (29,13))
                north = grid[y - 1][x] if y > 0 else -1
                if north == 0x8EA:
                    out[y][x] = 0x128
                elif north == 0x8E0:
                    out[y][x] = 0x6E2
                else:
                    raise ValueError(f"Map 0x{map_id:02X} ({x},{y}): unexpected N=0x{north:03X} above 0xC6B")
            elif tid in (0xC6D, 0xC6E):  # MC_CLF_CLD_S_A / S_B (under 0x8DA)
                out[y][x] = 0x6E1
            elif tid == 0xC93:  # MC_CLF_CLD_IN_SW (below 0x8DC)
                south = grid[y + 1][x] if y < 31 else -1
                if south == 0x8D9:
                    out[y][x] = 0x8F2
                elif south == 0x8BF:
                    out[y][x] = 0x8BF
                else:
                    raise ValueError(f"Map 0x{map_id:02X} ({x},{y}): unexpected S=0x{south:03X} below 0xC93")
            elif tid == 0xC94:  # MC_CLF_CLD_IN_SE (below 0xC04)
                south = grid[y + 1][x] if y < 31 else -1
                if south == 0x8E0:
                    out[y][x] = 0x8F1
                elif south == 0x8D7:
                    out[y][x] = 0x8D7
                else:
                    raise ValueError(f"Map 0x{map_id:02X} ({x},{y}): unexpected S=0x{south:03X} below 0xC94")
    return out


def _transform_spire_87_grid(grid: list[list[int]]) -> list[list[int]]:
    """Replace $87 snow-cliff skirts, bellies, and ALL static cloud wings/puffs (keep native gF2 step-downs)."""
    out = [list(row) for row in grid]
    for y in range(32):
        for x in range(32):
            tid = grid[y][x]
            if tid in STATIC_CLOUD_87 or (x, y) in SPIRE87_NW_NE_PUFF_CELLS:
                out[y][x] = 0x128
            elif tid == 0xABC:
                out[y][x] = 0x6E0
            elif tid in (0xACB, 0xAE9):
                out[y][x] = 0x6E1
            elif tid == 0xABF:
                out[y][x] = 0x6E2
            elif tid in SPIRE_CLOUD_BELLIES:
                out[y][x] = 0x128
    return out


def _catalog_tile16_updates(catalog_path: Path) -> dict[int, tuple[int, int, int, int]]:
    """Extract literal-donor Tile16 updates (in-place fixes + kept $DF/$E2 tiles) from catalog."""
    cat = json.loads(catalog_path.read_text(encoding="utf-8"))
    updates: dict[int, tuple[int, int, int, int]] = {}
    for k, info in cat["in_place_corner_fixes"].items():
        tid = int(k, 0)
        ws = tuple(int(w, 0) for w in info["global_words"])
        assert len(ws) == 4
        updates[tid] = ws  # type: ignore[assignment]
    for entry in cat["tiles"]:
        if entry["group"] in ("cloud_cliffs_df", "aether_spire_e2"):
            tid = int(entry["id"], 0)
            ws = tuple(int(w, 0) for w in entry["global_words"])
            assert len(ws) == 4
            updates[tid] = ws  # type: ignore[assignment]
    return updates


def _parse_sheet_8x8(path: Path) -> list[list[list[int]]]:
    """Parse a 128x32 3BPP sheet .txt into 64 8x8 pixel matrices (row-major 16x4)."""
    grid = sheet_codec.text_to_grid(path.read_text(encoding="utf-8"))
    tiles: list[list[list[int]]] = []
    for ty in range(4):
        for tx in range(16):
            tiles.append([[grid[ty * 8 + y][tx * 8 + x] for x in range(8)] for y in range(8)])
    return tiles


def _map_vanilla_cloud_word(w: int) -> int:
    """Map one vanilla Map 0x95 Tile16 quadrant word into Oracle Slot 7 Pal 7."""
    ch = w & 0x3FF
    flip = w & 0xC000
    if ch < 0x160:
        return 0x1DE3
    if ch == 0x16F:
        return 0x1DE7
    if ch == 0x17F:
        return 0x1DEB
    if 0x1D6 <= ch <= 0x1DD:
        return flip | (7 << 10) | ch
    raise ValueError(f"Unexpected vanilla Map 0x95 Tile8 char 0x{ch:03X} in word 0x{w:04X}")


def extract_vanilla95_cloud_blockset(
    vanilla_rom: Path | None = DEFAULT_VANILLA_ROM,
) -> tuple[dict[int, tuple[int, int, int, int]], list[list[int]]]:
    """Extract (target_tid -> 4-word def, 32x32 vanilla95 grid) from vanilla.sfc or canonical table."""
    def token_grid(tokens: tuple[tuple[str, ...], ...]) -> list[list[int]]:
        base16: list[list[int]] = []
        for row in tokens:
            out_row: list[int] = []
            for tk in row:
                if tk == ".":
                    out_row.append(0x018)
                else:
                    out_row.append(VANILLA95_TO_TARGET_TILE16[int(tk, 16)])
            base16.append(out_row)
        return [list(base16[y % 16]) + list(base16[y % 16]) for y in range(32)]

    canonical_grid = token_grid(_VANILLA95_16X16_TOKENS)
    if vanilla_rom is None or not vanilla_rom.is_file():
        return dict(CLOUD95_TILE16_DEFS), canonical_grid

    v_bytes = vanilla_rom.read_bytes()
    defs: dict[int, tuple[int, int, int, int]] = {}
    for v_tid in sorted(VANILLA95_TO_TARGET_TILE16):
        raw_ws = struct.unpack_from("<4H", v_bytes, VANILLA_TILE16_PC + v_tid * 8)
        if all((w & 0x3FF) < 0x160 for w in raw_ws):
            raise AssertionError(f"Vanilla Tile16 0x{v_tid:03X} unexpectedly forest-only!")
        mapped_ws = tuple(_map_vanilla_cloud_word(w) for w in raw_ws)
        t_tid = VANILLA95_TO_TARGET_TILE16[v_tid]
        if mapped_ws != CLOUD95_TILE16_DEFS[t_tid]:
            raise AssertionError(
                f"Vanilla 0x{v_tid:03X} -> 0x{t_tid:03X} word drift: {mapped_ws} != {CLOUD95_TILE16_DEFS[t_tid]}"
            )
        defs[t_tid] = mapped_ws  # type: ignore[assignment]

    v_m32 = ctp.decode_map32_table(v_bytes)
    g95 = ctp.decode_map16_grid(v_bytes, 0x95, v_m32, {})
    extracted_grid = [
        [VANILLA95_TO_TARGET_TILE16[tid] if tid in VANILLA95_TO_TARGET_TILE16 else 0x018 for tid in row]
        for row in g95
    ]
    if extracted_grid != canonical_grid:
        raise AssertionError("Extracted vanilla Map 0x95 grid diverged from canonical _VANILLA95_16X16_TOKENS!")
    return defs, extracted_grid


def build_cloud_94_grid(mode: str, *, vanilla_rom: Path | None = DEFAULT_VANILLA_ROM) -> list[list[int]]:
    """Build the 32x32 Map $94 Tile16 grid for mode='sweeping32' or mode='vanilla95'."""
    if mode == "vanilla95":
        _, grid = extract_vanilla95_cloud_blockset(vanilla_rom)
        return grid
    if mode == "sweeping32":
        grid: list[list[int]] = []
        for line in _SWEEPING32_TOKEN_ROWS:
            row: list[int] = []
            for tk in line.split():
                if tk == ".":
                    row.append(0x018)
                else:
                    row.append(VANILLA95_TO_TARGET_TILE16[int(tk, 16)])
            if len(row) != 32:
                raise ValueError(f"Expected 32 columns in sweeping32 row, got {len(row)}")
            grid.append(row)
        if len(grid) != 32:
            raise ValueError(f"Expected 32 rows in sweeping32, got {len(grid)}")
        return grid
    raise ValueError(f"Unsupported --clouds-94 mode: {mode!r}")


def _tile16_slot7_pixels(ws: tuple[int, int, int, int], sheet_tiles: list[list[list[int]]]) -> list[list[int]]:
    """Render one Slot-7 Tile16 (or 0x018 void) to 16x16 palette-index pixels (0=sky, 5=cyan, 7=white)."""
    out = [[0] * 16 for _ in range(16)]
    for q, w in enumerate(ws):
        ch = (w & 0x3FF) - 0x1C0
        if ch < 0 or ch >= 64:
            raise ValueError(f"Map $94 Tile16 word 0x{w:04X} references non-Slot-7 char 0x{w & 0x3FF:03X}")
        hf = bool(w & 0x4000)
        vf = bool(w & 0x8000)
        t8 = sheet_tiles[ch]
        qx, qy = (q & 1) * 8, (q >> 1) * 8
        for y in range(8):
            sy = 7 - y if vf else y
            for x in range(8):
                sx = 7 - x if hf else x
                out[qy + y][qx + x] = t8[sy][sx]
    return out


def verify_94_tile8_seams(rom_bytes: bytes, grid_94: list[list[int]]) -> dict[str, Any]:
    """Verify every adjacent Tile8 seam on Map $94 (including x=0/31 and y=0/31 wrap seams)
    matches vanilla 0x95 white/cyan/sky continuity with 0 hard cutoffs on both gF1 and gE2."""
    gf1_tiles = _parse_sheet_8x8(GF1_TXT_PATH)
    ge2_tiles = _parse_sheet_8x8(GE2_TXT_PATH)

    # Confirm shared Slot-7 cloud shadow $2B + void $23 + white $27 + anim=$59 $00..$1F parity
    for loc in list(range(0x20)) + [0x23, 0x27, 0x2B]:
        if ge2_tiles[loc] != gf1_tiles[loc]:
            raise AssertionError(f"gE2.txt char 0x{loc:02X} differs from gF1.txt (breaks cross-map $94 parity)!")

    # Build exact valid Tile8 8px edge transition whitelist from vanilla 0x95
    _, van95_grid = extract_vanilla95_cloud_blockset(None)
    van_px = {
        tid: _tile16_slot7_pixels(ws, gf1_tiles)
        for tid, ws in {0x018: (0x1DC2, 0x1DC2, 0x1DC2, 0x1DC2), **CLOUD95_TILE16_DEFS}.items()
    }
    valid_h_seams: set[tuple[tuple[int, ...], tuple[int, ...]]] = set()
    valid_v_seams: set[tuple[tuple[int, ...], tuple[int, ...]]] = set()
    for y16 in range(32):
        for x16 in range(32):
            p = van_px[van95_grid[y16][x16]]
            pr = van_px[van95_grid[y16][(x16 + 1) % 32]]
            pb = van_px[van95_grid[(y16 + 1) % 32][x16]]
            for half in range(2):
                y0 = half * 8
                valid_h_seams.add((tuple(p[y0 + k][7] for k in range(8)), tuple(p[y0 + k][8] for k in range(8))))
                valid_h_seams.add((tuple(p[y0 + k][15] for k in range(8)), tuple(pr[y0 + k][0] for k in range(8))))
                x0 = half * 8
                valid_v_seams.add((tuple(p[7][x0 + k] for k in range(8)), tuple(p[8][x0 + k] for k in range(8))))
                valid_v_seams.add((tuple(p[15][x0 + k] for k in range(8)), tuple(pb[0][x0 + k] for k in range(8))))

    # Read actual Tile16 definitions from ROM for every Tile16 ID on Map $94
    used_94 = sorted({tid for row in grid_94 for tid in row})
    rom_defs = {tid: struct.unpack_from("<4H", rom_bytes, TILE16_PC + tid * 8) for tid in used_94}
    allowed_ids = {0x018} | set(CLOUD95_TILE16_DEFS)
    allowed_word_sets = set(CLOUD95_TILE16_DEFS.values()) | {rom_defs[0x018]} if 0x018 in rom_defs else set(CLOUD95_TILE16_DEFS.values())
    unexpected = sorted(t for t in used_94 if t not in allowed_ids and rom_defs[t] not in allowed_word_sets)
    if unexpected:
        raise AssertionError(f"Map $94 grid references non-0x95 Tile16 IDs: {[f'0x{t:03X}' for t in unexpected]}")

    hard_cutoff_pairs = {
        ((7,) * 8, (0,) * 8), ((0,) * 8, (7,) * 8),
        ((5,) * 8, (0,) * 8), ((0,) * 8, (5,) * 8),
        ((7,) * 8, (5,) * 8), ((5,) * 8, (7,) * 8),
    }

    seams_checked = 0
    for sheet_name, tiles in (("gF1", gf1_tiles), ("gE2", ge2_tiles)):
        px_cache = {tid: _tile16_slot7_pixels(ws, tiles) for tid, ws in rom_defs.items()}
        for y16 in range(32):
            for x16 in range(32):
                p = px_cache[grid_94[y16][x16]]
                pr = px_cache[grid_94[y16][(x16 + 1) % 32]]
                pb = px_cache[grid_94[(y16 + 1) % 32][x16]]
                for half in range(2):
                    y0 = half * 8
                    for kind, ea, eb in (
                        ("H_in", tuple(p[y0 + k][7] for k in range(8)), tuple(p[y0 + k][8] for k in range(8))),
                        ("H_edge", tuple(p[y0 + k][15] for k in range(8)), tuple(pr[y0 + k][0] for k in range(8))),
                    ):
                        seams_checked += 1
                        if (ea, eb) in hard_cutoff_pairs or (ea, eb) not in valid_h_seams:
                            raise AssertionError(
                                f"Map $94 {sheet_name} {kind} seam mismatch at ({x16},{y16}) half={half} "
                                f"(0x{grid_94[y16][x16]:03X}->0x{grid_94[y16][(x16 + 1) % 32]:03X}): {ea} -> {eb}"
                            )
                    x0 = half * 8
                    for kind, ea, eb in (
                        ("V_in", tuple(p[7][x0 + k] for k in range(8)), tuple(p[8][x0 + k] for k in range(8))),
                        ("V_edge", tuple(p[15][x0 + k] for k in range(8)), tuple(pb[0][x0 + k] for k in range(8))),
                    ):
                        seams_checked += 1
                        if (ea, eb) in hard_cutoff_pairs or (ea, eb) not in valid_v_seams:
                            raise AssertionError(
                                f"Map $94 {sheet_name} {kind} seam mismatch at ({x16},{y16}) half={half} "
                                f"(0x{grid_94[y16][x16]:03X}->0x{grid_94[(y16 + 1) % 32][x16]:03X}): {ea} -> {eb}"
                            )

    sky_tiles = sum(tid == 0x018 for row in grid_94 for tid in row)
    f1_cache = {tid: _tile16_slot7_pixels(ws, gf1_tiles) for tid, ws in rom_defs.items()}
    sky_pixels = sum(
        val == 0
        for row in grid_94
        for tid in row
        for prow in f1_cache[tid]
        for val in prow
    )
    return {
        "seams_checked": seams_checked,
        "seam_errors": 0,
        "sky_tile_count": sky_tiles,
        "sky_tile_pct": round(sky_tiles / 1024.0 * 100.0, 2),
        "sky_pixel_pct": round(sky_pixels / (512.0 * 512.0) * 100.0, 2),
    }


def _scan_nonsky_tile16_usage(ctx: cos.OverworldContext) -> tuple[set[int], list[int]]:
    """Scan all 183 non-Sky maps (excluding $84-$87, $8C-$8F, and $94) and return (used_tile16s, map_ids)."""
    unchanged_maps = [m for m in range(ctx.capacity) if m not in SKY_MAPS_EDITED and m != 0x94]
    used: set[int] = set()
    for m in unchanged_maps:
        grid = ctx.screen_grid(m)
        for row in grid:
            used.update(row)
    return used, unchanged_maps


def _partition_purged_tile16s(
    before_rom: bytes,
    nonsky_used_tile16s: set[int],
) -> tuple[list[int], dict[int, list[str]]]:
    """Split PURGED_TILE16_ALL into safe-to-neutralize vs protected repurposed/non-Sky slots."""
    neutralized: list[int] = []
    protected: dict[int, list[str]] = {}
    for tid in sorted(PURGED_TILE16_ALL):
        before_ws = struct.unpack_from("<4H", before_rom, TILE16_PC + tid * 8)
        reasons: list[str] = []
        if tid in nonsky_used_tile16s:
            reasons.append("used_in_nonsky")
        if before_ws != LEGACY_PURGED_TILE16_WORDS.get(tid):
            reasons.append("differs_from_legacy_sky")
        if reasons:
            protected[tid] = reasons
        else:
            neutralized.append(tid)
    return neutralized, protected


def _assert_free_94_slots_unclaimed(
    before_rom: bytes,
    before_ctx: cos.OverworldContext,
    cat_updates: dict[int, tuple[int, int, int, int]],
) -> None:
    """Verify all 23 Map $94 cloud slots and 3 cloned cliff-foot slots are unpinned & collision-free."""
    all_pins = ctp.collect_all_pins(before_rom, ROOT)
    forbidden = set(range(0xD28, 0xD37)) | set(range(0xEB1, 0xED8)) | {
        0x018, 0x128, 0x196, 0x46E, 0x47F, 0x529, 0x7F4, 0x7F7, 0x818, 0x819, 0x81B,
        0xC9C, 0xC9D, 0xCC9, 0xCED, 0xCF1,
    }
    cat = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    cat_all = {int(t["id"], 0) for t in cat["tiles"]} | {int(k, 0) for k in cat["in_place_corner_fixes"]}

    used_other: set[int] = set()
    used_all: set[int] = set()
    for m in range(before_ctx.capacity):
        grid = before_ctx.screen_grid(m)
        for row in grid:
            used_all.update(row)
            if m != 0x94:
                used_other.update(row)

    for tid in sorted(CLOUD95_TILE16_DEFS):
        if tid >= 0xC00:
            raise AssertionError(f"Map $94 slot 0x{tid:03X} expected < 0xC00")
        if tid in used_other:
            raise AssertionError(f"Map $94 Tile16 0x{tid:03X} used on another map!")
        if tid in all_pins:
            raise AssertionError(f"Map $94 Tile16 0x{tid:03X} is engine-pinned: {all_pins[tid]}")
        if tid in forbidden or tid in PURGED_TILE16_ALL or tid in cat_all or tid in cat_updates:
            raise AssertionError(f"Map $94 Tile16 0x{tid:03X} hits forbidden/catalog/purged slot!")

    for tid in sorted(SKY_CLIFF_FOOT_DEFS):
        if tid in used_all:
            raise AssertionError(f"Cloned Sky cliff-foot slot 0x{tid:03X} is already used on a map!")
        if tid in all_pins:
            raise AssertionError(f"Cloned Sky cliff-foot slot 0x{tid:03X} is engine-pinned: {all_pins[tid]}")
        if tid in forbidden or tid in PURGED_TILE16_ALL or tid in cat_all or tid in cat_updates or tid in CLOUD95_TILE16_DEFS:
            raise AssertionError(f"Cloned Sky cliff-foot slot 0x{tid:03X} collides with reserved slots!")


def _assert_purged_invariants(
    before_rom: bytes,
    after_rom: bytes,
    catalog_path: Path,
    *,
    clouds_94: str = "sweeping32",
    vanilla_rom: Path | None = DEFAULT_VANILLA_ROM,
) -> dict[str, Any]:
    """Verify every required Tile16, map, seam, bridge, entrance, and sprite invariant."""
    before_ctx = cos.OverworldContext(before_rom, ROOT)
    after_ctx = cos.OverworldContext(after_rom, ROOT)
    nonsky_used, unchanged_maps = _scan_nonsky_tile16_usage(before_ctx)
    neutralized_tids, protected_tids = _partition_purged_tile16s(before_rom, nonsky_used)
    cat_updates = _catalog_tile16_updates(catalog_path)

    # 0. Guard all 23 Map $94 cloud slots + 3 cloned cliff-foot slots have 0 collisions/pins
    _assert_free_94_slots_unclaimed(before_rom, before_ctx, cat_updates)

    # 1. Verify all 23 Map $94 Tile16 definitions + 3 cliff-foot clones + preserved legacy slots + $94 seams
    expected_defs, _ = extract_vanilla95_cloud_blockset(vanilla_rom)
    for tid, expected_ws in expected_defs.items():
        actual_ws = struct.unpack_from("<4H", after_rom, TILE16_PC + tid * 8)
        if actual_ws != expected_ws:
            raise AssertionError(f"Map $94 Tile16 0x{tid:03X} mismatch: got {actual_ws}, expected {expected_ws}")
    for tid, expected_ws in SKY_CLIFF_FOOT_DEFS.items():
        actual_ws = struct.unpack_from("<4H", after_rom, TILE16_PC + tid * 8)
        if actual_ws != expected_ws:
            raise AssertionError(f"Cloned cliff-foot Tile16 0x{tid:03X} mismatch: got {actual_ws}, expected {expected_ws}")
    for tid in LEGACY_PRESERVED_TILE16_SLOTS:
        if after_rom[TILE16_PC + tid * 8 : TILE16_PC + (tid + 1) * 8] != before_rom[TILE16_PC + tid * 8 : TILE16_PC + (tid + 1) * 8]:
            raise AssertionError(f"Preserved non-Sky/protected Tile16 0x{tid:03X} mutated unexpectedly!")

    expected_94_grid = build_cloud_94_grid(clouds_94, vanilla_rom=vanilla_rom)
    actual_94_grid = after_ctx.screen_grid(0x94)
    if actual_94_grid != expected_94_grid:
        raise AssertionError(f"Map $94 layout does not match --clouds-94={clouds_94}!")
    seam_94_stats = verify_94_tile8_seams(after_rom, actual_94_grid)

    _, tables = ctp._native_table_addresses(after_rom)
    anim94 = after_rom[tables["animated"] + 0x94]
    bg94 = struct.unpack_from("<H", after_rom, tables["bg_color"] + 0x94 * 2)[0]
    ov94 = struct.unpack_from("<H", after_rom, tables["overlay"] + 0x94 * 2)[0]
    if (anim94, bg94, ov94) != (0x59, 0x764C, 0x0094):
        raise AssertionError(f"Map $94 metadata mismatch: anim=0x{anim94:02X}, bg=0x{bg94:04X}, ov=0x{ov94:04X}")

    # 2. Kept catalog fixes, safe neutralized purged slots, and byte-exact non-Sky Tile16 preservation
    cat_coll = sorted(set(cat_updates) & nonsky_used)
    if cat_coll:
        raise AssertionError(f"Catalog Tile16 update collides with non-Sky map usage: {[f'0x{t:03X}' for t in cat_coll]}")
    for tid, expected_ws in cat_updates.items():
        actual_ws = struct.unpack_from("<4H", after_rom, TILE16_PC + tid * 8)
        if actual_ws != expected_ws:
            raise AssertionError(f"Catalog Tile16 0x{tid:03X} mismatch: got {actual_ws}, expected {expected_ws}")
    for tid in neutralized_tids:
        actual_ws = struct.unpack_from("<4H", after_rom, TILE16_PC + tid * 8)
        if actual_ws != (0x1CB6, 0x1CB6, 0x1CB6, 0x1CB6):
            raise AssertionError(f"Purged Tile16 slot 0x{tid:03X} was not reset to sky void 0x128: {actual_ws}")
    for tid in protected_tids:
        if after_rom[TILE16_PC + tid * 8 : TILE16_PC + (tid + 1) * 8] != before_rom[TILE16_PC + tid * 8 : TILE16_PC + (tid + 1) * 8]:
            raise AssertionError(f"Protected repurposed/non-Sky slot 0x{tid:03X} mutated!")

    nonsky_preserved_ids = sorted(nonsky_used)
    for tid in nonsky_preserved_ids:
        if after_rom[TILE16_PC + tid * 8 : TILE16_PC + (tid + 1) * 8] != before_rom[TILE16_PC + tid * 8 : TILE16_PC + (tid + 1) * 8]:
            raise AssertionError(f"Non-Sky used Tile16 0x{tid:03X} mutated!")

    # 3. Wind Tribe & protected non-Sky Tile16s untouched
    for tid in list(range(0xD28, 0xD37)) + list(range(0xEBD, 0xECF)):
        if after_rom[TILE16_PC + tid * 8 : TILE16_PC + (tid + 1) * 8] != before_rom[TILE16_PC + tid * 8 : TILE16_PC + (tid + 1) * 8]:
            raise AssertionError(f"Protected Wind Tribe / non-Sky Tile16 0x{tid:03X} mutated!")

    # 4. 183/183 non-Sky maps untouched; zero purged or $94 cloud tiles on SKY_MAPS_EDITED ($84-$87, $8C-$8F)
    for m in unchanged_maps:
        if after_ctx.screen_grid(m) != before_ctx.screen_grid(m):
            raise AssertionError(f"Unedited map 0x{m:02X} grid changed!")

    purged_hits = 0
    for m in SKY_MAPS_EDITED:
        g = after_ctx.screen_grid(m)
        for y in range(32):
            for x in range(32):
                if g[y][x] in PURGED_TILE16_ALL:
                    purged_hits += 1
                    raise AssertionError(f"Purged Tile16 0x{g[y][x]:03X} still on Sky map 0x{m:02X} ({x},{y})!")
                if g[y][x] in CLOUD95_TILE16_DEFS:
                    raise AssertionError(f"Map $94 Tile16 0x{g[y][x]:03X} leaked onto Sky map 0x{m:02X} ({x},{y})!")

    # 5. $87 static cloud wings + NW/NE puffs strictly 0x128
    g87 = after_ctx.screen_grid(0x87)
    for y in range(32):
        for x in range(32):
            if g87[y][x] in STATIC_CLOUD_87:
                raise AssertionError(f"Map $87 static cloud cell ({x},{y}) is 0x{g87[y][x]:03X}, expected 0x128")
    for x, y in SPIRE87_NW_NE_PUFF_CELLS:
        if g87[y][x] != 0x128:
            raise AssertionError(f"Map $87 puff cell ({x},{y}) is 0x{g87[y][x]:03X}, expected 0x128")

    # 6. Locked $8E/$8F bridge end art byte-exact
    for m, (xr, yr) in LOCKED_BRIDGE_BOXES.items():
        bg = before_ctx.screen_grid(m)
        ag = after_ctx.screen_grid(m)
        for y in yr:
            for x in xr:
                if ag[y][x] != bg[y][x]:
                    raise AssertionError(f"Locked bridge end art changed on 0x{m:02X} ({x},{y}): 0x{bg[y][x]:03X} -> 0x{ag[y][x]:03X}")

    # 7. Entrances, Exits (preserving all other slots; $87 Ent #98 / Exit #66 aligned), Bank $2B, Bank $47
    if after_rom[0x158000:0x160000] != before_rom[0x158000:0x160000]:
        raise AssertionError("Bank $2B modified unexpectedly!")
    if any(after_rom[0x238000:0x240000]):
        raise AssertionError("Bank $47 must remain all zero on un-assembled staged ROM!")
    sky87_st = p87.read_rom_sky87_state(after_rom)
    if not sky87_st["aligned"]:
        raise AssertionError(f"$87 Sky Tower Ent #98 / Exit #66 misaligned: {sky87_st}")
    before_mut = bytearray(before_rom)
    ssio._update_aether_spire_entrance_exit(before_mut)
    if (
        after_rom[0x0DB96F:0x0DBC00] != bytes(before_mut[0x0DB96F:0x0DBC00])
        or after_rom[0x015D8A:0x016300] != bytes(before_mut[0x015D8A:0x016300])
    ):
        raise AssertionError("Overworld entrance/exit tables outside $87 fix modified unexpectedly!")

    seam_rep = cos.audit_overworld_seams(
        after_rom,
        maps="84,85,86,87,8C,8D,8E,8F",
        root=ROOT,
    )
    seam_errs = (
        seam_rep["total_seam_error_tiles"]
        + seam_rep["exit_error_count"]
        + seam_rep["entrance_error_count"]
        + seam_rep["cached_landing_error_count"]
    )
    if seam_errs:
        raise AssertionError(
            f"Sky seam audit returned {seam_errs} errors: "
            f"seams={seam_rep['seam_errors'][:3]}, exits={seam_rep['exit_findings'][:3]}, "
            f"entrances={seam_rep['entrance_findings'][:3]}"
        )

    return {
        "verified": True,
        "non_sky_maps_preserved": len(unchanged_maps),
        "nonsky_tile16s_preserved": len(nonsky_preserved_ids),
        "neutralized_purged_tile16_count": len(neutralized_tids),
        "protected_purged_tile16s": {f"0x{t:03X}": rs for t, rs in protected_tids.items()},
        "sky_purged_map_cells_remaining": purged_hits,
        "sky_seam_errors": seam_errs,
        "seams_checked": seam_rep["seams_checked"],
        "sky87_entrance_exit": sky87_st,
        "clouds_94_mode": clouds_94,
        "map94_tile8_seams": seam_94_stats,
        "map94_meta": {"animated": f"0x{anim94:02X}", "bg_color": f"0x{bg94:04X}", "overlay": f"0x{ov94:04X}"},
    }


def run_stage(
    in_rom: Path,
    out_rom: Path,
    receipt_path: Path,
    *,
    clouds_94: str = "sweeping32",
    vanilla_rom: Path | None = DEFAULT_VANILLA_ROM,
    inject_bank23_preview: bool = False,
    dry_run: bool = False,
    verify: bool = False,
) -> dict[str, Any]:
    _assert_safe_target(out_rom, in_rom=in_rom)
    _assert_safe_target(receipt_path, in_rom=in_rom)

    before_bytes = in_rom.read_bytes()
    if any(before_bytes[0x238000:0x240000]):
        raise ValueError("Input ROM has non-zero Bank $47; expected editable OOSOW192 base ROM")

    ctx = cos.OverworldContext(before_bytes, ROOT)
    nonsky_used, _ = _scan_nonsky_tile16_usage(ctx)
    neutralized_tids, protected_tids = _partition_purged_tile16s(before_bytes, nonsky_used)
    cap, tail_bank, entries_map = lnl.read_native_directory(before_bytes, experimental_page_tile16=True)
    _cap, tables = ctp._native_table_addresses(before_bytes)

    cloud_defs, _ = extract_vanilla95_cloud_blockset(vanilla_rom)
    grid_94 = build_cloud_94_grid(clouds_94, vanilla_rom=vanilla_rom)
    before_94 = [list(r) for r in ctx.screen_grid(0x94)]

    before_grids = {m: [list(r) for r in ctx.screen_grid(m)] for m in SKY_MAPS_EDITED}
    after_grids: dict[int, list[list[int]]] = {}
    for m in SKY_MAPS_EDITED:
        if m == 0x87:
            after_grids[m] = _transform_spire_87_grid(before_grids[m])
        elif m == 0x8C:
            after_grids[m] = [list(r) for r in before_grids[m]]
        else:
            after_grids[m] = _transform_grass_snow_cliff_grid(m, before_grids[m])
    after_grids[0x94] = grid_94

    tile_deltas = {
        f"0x{m:02X}": sum(1 for y in range(32) for x in range(32) if before_grids[m][y][x] != after_grids[m][y][x])
        for m in SKY_MAPS_EDITED
    }
    tile_deltas["0x94"] = sum(1 for y in range(32) for x in range(32) if before_94[y][x] != grid_94[y][x])

    summary: dict[str, Any] = {
        "mode": "verify" if verify else ("dry-run" if dry_run else "apply"),
        "clouds_94": clouds_94,
        "in_rom": str(in_rom),
        "out_rom": str(out_rom),
        "in_sha256": _sha256_bytes(before_bytes),
        "tile_deltas": tile_deltas,
        "total_map_cells_changed": sum(tile_deltas.values()),
        "cloud95_23_tile16_ids": [f"0x{t:03X}" for t in sorted(cloud_defs)],
        "sky_cliff_foot_3_tile16_ids": [f"0x{t:03X}" for t in sorted(SKY_CLIFF_FOOT_DEFS)],
        "nonsky_used_tile16_count": len(nonsky_used),
        "purged_tile16_count": len(neutralized_tids),
        "protected_purged_tile16s": {f"0x{t:03X}": rs for t, rs in protected_tids.items()},
    }

    if verify:
        after_bytes = out_rom.read_bytes()
        summary["out_sha256"] = _sha256_bytes(after_bytes)
        summary["checks"] = _assert_purged_invariants(
            before_bytes, after_bytes, CATALOG_PATH, clouds_94=clouds_94, vanilla_rom=vanilla_rom
        )
        return summary

    if dry_run:
        return summary

    cat_updates = _catalog_tile16_updates(CATALOG_PATH)
    _assert_free_94_slots_unclaimed(before_bytes, ctx, cat_updates)
    cat_coll = sorted(set(cat_updates) & nonsky_used)
    if cat_coll:
        raise AssertionError(f"Refusing apply: catalog Tile16 collides with non-Sky maps: {[f'0x{t:03X}' for t in cat_coll]}")

    rom = bytearray(before_bytes)

    # 1. Install the 23 vanilla Map 0x95 animated $59 cloud Tile16s across 10 $94-exclusive + 13 free <0xC00 slots
    for tid, ws in cloud_defs.items():
        struct.pack_into("<4H", rom, TILE16_PC + tid * 8, *ws)

    # 1b. Install the 3 cloned pre_fy Sky Minish Cap cliff feet in dedicated Sky slots (0x46E/0x47F/0x529 untouched)
    for tid, ws in SKY_CLIFF_FOOT_DEFS.items():
        struct.pack_into("<4H", rom, TILE16_PC + tid * 8, *ws)

    # 2. Apply literal-donor corner/bridge/stair Tile16 updates and clear ONLY un-repurposed Sky purged slots to 0x128 void
    for tid, ws in cat_updates.items():
        struct.pack_into("<4H", rom, TILE16_PC + tid * 8, *ws)
    for tid in neutralized_tids:
        struct.pack_into("<4H", rom, TILE16_PC + tid * 8, 0x1CB6, 0x1CB6, 0x1CB6, 0x1CB6)

    # 2b. Ensure OW $87 Sky Tower Ent #98 / Exit #66 are aligned
    ssio._update_aether_spire_entrance_exit(rom)

    # 3. Repack Map32 planes cleanly across the 8 edited Sky maps + Map $94
    m32_stats = ssio._write_sky_map32_planes(rom, ctx, tables, after_grids)
    summary["map32"] = m32_stats

    if inject_bank23_preview:
        cat_obj = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
        summary["preview_sheets_injected"] = ikit._inject_bank23_preview_sheets(rom, cat_obj)

    dir_entries = [(eid, addr, rows) for eid, (addr, rows) in entries_map.items()]
    new_dir = lnl._encode_native_directory(bytes(rom), dir_entries, tail_actor_bank=tail_bank, capacity=cap, revision=5)
    rom[lnl.DIRECTORY_PC : lnl.DIRECTORY_PC + lnl.DIRECTORY_SIZE] = new_dir

    after_bytes = bytes(rom)
    summary["checks"] = _assert_purged_invariants(
        before_bytes, after_bytes, CATALOG_PATH, clouds_94=clouds_94, vanilla_rom=vanilla_rom
    )
    summary["out_sha256"] = _sha256_bytes(after_bytes)

    out_rom.parent.mkdir(parents=True, exist_ok=True)
    out_rom.write_bytes(after_bytes)

    receipt = ssio._compute_byte_diff_receipt(before_bytes, after_bytes)
    receipt["summary"] = summary
    receipt_path.parent.mkdir(parents=True, exist_ok=True)
    receipt_path.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    summary["receipt"] = str(receipt_path)
    summary["receipt_runs"] = len(receipt["runs"])
    return summary


def run_revert(receipt_path: Path, out_rom: Path) -> dict[str, Any]:
    _assert_safe_target(out_rom)
    receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    rom = bytearray(out_rom.read_bytes())
    if _sha256_bytes(bytes(rom)) != receipt["after_sha256"]:
        raise ValueError("Target ROM SHA-256 does not match receipt after_sha256!")
    for run in receipt["runs"]:
        off = int(run["pc"], 0)
        before_raw = bytes.fromhex(run["before"])
        after_raw = bytes.fromhex(run["after"])
        if bytes(rom[off : off + len(after_raw)]) != after_raw:
            raise ValueError(f"Mismatch at {run['pc']} during revert")
        rom[off : off + len(before_raw)] = before_raw
    reverted = bytes(rom)
    rev_sha = _sha256_bytes(reverted)
    if rev_sha != receipt["before_sha256"]:
        raise AssertionError(f"Reverted SHA-256 {rev_sha} != {receipt['before_sha256']}")
    out_rom.write_bytes(reverted)
    return {"mode": "revert", "reverted_sha256": rev_sha, "matches_before": True}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--in", dest="in_rom", type=Path, default=DEFAULT_IN)
    ap.add_argument("--out", dest="out_rom", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--receipt", type=Path, default=None)
    ap.add_argument("--clouds-94", choices=("sweeping32", "vanilla95"), default="sweeping32")
    ap.add_argument("--vanilla-rom", type=Path, default=DEFAULT_VANILLA_ROM)
    ap.add_argument("--inject-bank23-preview", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--verify", action="store_true")
    ap.add_argument("--revert", action="store_true")
    args = ap.parse_args(argv)

    receipt = args.receipt or args.out_rom.with_suffix(".receipt.json")
    if args.revert:
        res = run_revert(receipt, args.out_rom)
    else:
        res = run_stage(
            args.in_rom,
            args.out_rom,
            receipt,
            clouds_94=args.clouds_94,
            vanilla_rom=args.vanilla_rom,
            inject_bank23_preview=args.inject_bank23_preview,
            dry_run=args.dry_run,
            verify=args.verify,
        )
    print(json.dumps(res, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Minish Cap donor manifest: Oracle dungeon kit -> donor PNG crop regions.

Every coordinate below was read from builder code (Scripts/Generate) or
mc_kit JSON during the 2026-12-06 dungeon graphics style audit (read-only).
Tile-unit crops (x, y, tw, th) are written as w = tw*8, h = th*8.

Donor images live outside the repo. Roots come from the environment:
  OOS_REFERENCE_LIBRARY  default ~/Zelda/ReferenceLibrary
  OOS_AFS_PROJECT        default ~/.context/projects/oracle-of-secrets
Missing donor files are reported, not fatal; the review page simply shows
no donor strip for them.

Usage (standalone): python3 donor_manifest.py [--out donors.json] [--repo DIR]
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
GEN = REPO / "Scripts/Generate"
REFLIB = Path(os.environ.get("OOS_REFERENCE_LIBRARY", str(Path.home() / "Zelda/ReferenceLibrary"))).expanduser()
AFS_PROJECT = Path(os.environ.get("OOS_AFS_PROJECT", str(Path.home() / ".context/projects/oracle-of-secrets"))).expanduser()
MC_DIR = REFLIB / "sources/documents-zelda/SePH Folder/Christmas_Present_2/_MC Style"
MC_ALT = REFLIB / "organized/minish-cap/raw/mcgfx"
GF = REFLIB / "sources/documents-zelda/Graphics/MCGFX"

# Render-profile kit name -> manifest kit name(s) to show when the set has no entry of its own.
DONOR_ALIAS = {"glacia_estate_first_floor": ["glacia_estate_timber"]}


def mc(name: str) -> Path:
    """interiors_mc_common.resolve_donor order: _MC Style first, then mcgfx raw."""
    for base in (MC_DIR, MC_ALT):
        if (base / name).is_file():
            return base / name
    return MC_DIR / name


MD01, MD02, MD03, MD04 = (mc(f"minish_dungeon_0{i}.png") for i in (1, 2, 3, 4))
MC01, MC03 = mc("minish_castle_01.png"), mc("minish_castle_03.png")
MI01, MI02, MI03, MI04 = (mc(f"minish_inside_0{i}.png") for i in (1, 2, 3, 4))
EX24 = mc("minish_example_24.png")
MDHC = mc("MinishDarkHyruleCastle.png")
CAVE2 = mc("MinishCave2.png")
DWS1, TOD1, COF1, POW2, INT5 = (GF / n for n in (
    "DeepwoodShrine1.png", "TempleOfDroplets1.png", "CaveOfFlames1.png", "PalaceOfWinds2.png", "Interior5.png"))
ZELDA3 = REFLIB / "sources/documents-zelda/Graphics/zelda_3.png"
POW_UP = REFLIB / "exports/yaze-minish-catalog/pages/mc-palaceofwinds-upper/source.png"
POW_LO = REFLIB / "exports/yaze-minish-catalog/pages/mc-palaceofwinds-lower/source.png"
HOUSE4 = REFLIB / "sources/github/minish-resource-pack/data/tilesets/inside/House-Type4.tiles.png"
LIB = REFLIB / "organized/minish-cap/assembled/official_maps/royal_hyrule_library_mc2.png"
HANDOFF = AFS_PROJECT / "scratchpad/handoffs/dungeon_wall_completion_2026-11-05/glacia-door-source-reference-v1"
ACORN = REPO / "Data/graphics/d1_giant_props/src/acorn_48x40.png"
LEAF = REPO / "Data/graphics/d1_giant_props/src/leaf_64x48.png"
RUB_LOOSE = REPO / "Dungeons/Objects/Data/loose_rubble.png"
RUB_CRACK = REPO / "Dungeons/Objects/Data/cracked_rubble.png"


def R(role, x, y, w, h, note="", used=True):
    r = {"role": role, "x": x, "y": y, "w": w, "h": h, "note": note}
    if not used:
        r["used"] = False
    return r


def D(path: Path, regions, note="", used=None):
    d = {"path": str(path), "exists": path.is_file(), "regions": regions}
    if note:
        d["note"] = note
    if used is False or (used is None and not regions):
        d["used"] = False
    return d


def B(name):
    """Builder script, repo-relative."""
    return "Scripts/Generate/" + name


# ---------- shared region sets ----------
def md01_walls_w1(src="build_wave1_dungeon_kits.py", moss=""):
    return [
        R("wall_N", 256, 0, 16, 32, f"2x4 tiles{moss}"),
        R("wall_S", 256, 32, 16, 32, f"2x4 tiles{moss}"),
        R("wall_W", 224, 0, 32, 16, f"4x2 tiles{moss}"),
        R("wall_E", 192, 0, 32, 16, f"4x2 tiles; separate crop, not hflip(W){moss}"),
    ]


def md01_doors_wave2b():
    return [
        R("door_key_N", 336, 128, 48, 32, "6x4; Passage_N/Key_N"),
        R("door_key_S", 432, 128, 48, 32, "6x4"),
        R("door_key_W", 448, 80, 32, 48, "4x6; E = hflip(W)"),
        R("bigkey_lock", 432, 168, 16, 16, "2x2"),
        R("shutter_NS", 400, 0, 16, 16, "2x2"),
        R("shutter_WE", 384, 0, 16, 16, "2x2"),
        R("stair_up_inner", 368, 176, 16, 16, "2x2"),
        R("stair_down_inner", 368, 208, 16, 16, "2x2"),
    ]


def beam(variant):
    if variant in ("knob", "knob_smooth"):
        p, x, y = MC01, 256, 0
    elif variant == "wood":
        p, x, y = MD02, 192, 80
    else:
        p, x, y = MDHC, 192, 96
    extra = " smoothed (restore_corner_beams.smooth: brick faces flattened, knob+beam kept)" if variant.endswith("_smooth") else ""
    return p, R(f"corner_beam_{variant}", x, y, 32, 32,
                f"restore_corner_beams.py VARIANTS NW outer corner 32x32, luminance-ranked to wall indices{extra}")


def md03_grotto():
    return [
        R("wall_N", 256, 0, 16, 32, "2x4"), R("wall_S", 256, 32, 16, 32, "2x4"),
        R("wall_W", 224, 0, 32, 16, "4x2; E = hflip(W)"),
        R("banister_H", 432, 0, 48, 16, "6x2 horizontal rail"), R("banister_V", 368, 0, 16, 48, "2x6 vertical rail"),
        R("door_key_N", 336, 128, 48, 32, "6x4"), R("lock_N", 352, 144, 16, 16, "2x2 lock centre"),
        R("door_key_S", 432, 128, 48, 32, "6x4; also Grandexit_S centre opened to dark, flanked by S wall"),
        R("lock_S", 448, 128, 16, 16, "2x2"),
        R("door_key_W", 448, 80, 32, 48, "4x6; E = hflip(W)"), R("lock_W", 464, 96, 16, 16, "2x2"),
        R("bigkey_N_center", 432, 232, 16, 16, "2x2"), R("bigkey_S_center", 432, 168, 16, 16, "2x2"),
        R("shutter_N", 400, 0, 16, 16, "2x2"), R("shutter_S", 416, 0, 16, 16, "2x2"), R("shutter_W", 384, 0, 16, 16, "2x2"),
    ]


def wall_tpl(n, s, w, onw, inw, doors=True):
    regs = [R("wall_N", *n, 16, 32), R("wall_S", *s, 16, 32), R("wall_W", *w, 32, 16),
            R("corner_outer_NW", *onw, 32, 32), R("corner_inner_NW", *inw, 32, 32)]
    if doors:
        regs += [R("door_N_open", 320, 64, 48, 32), R("door_N_key", 336, 128, 48, 32)]
    return regs


kits: dict[str, dict] = {}


def K(name, builder, donors, status, notes, **extra):
    e = {"builder": builder, "donors": donors, "status": status, "notes": notes}
    e.update(extra)
    kits[name] = e


# ---------- wave1: d2_tail_palace, zora_dark_v10 ----------
w1_doors = [
    R("door_key_N", 336, 128, 48, 32, "6x4; Key_N and Passage_N"),
    R("door_key_S", 432, 128, 48, 32, "6x4"),
    R("door_key_W", 448, 80, 32, 48, "4x6; E = hflip(W)"),
    R("stair_up_N", 352, 160, 48, 32, "superseded by imc.vanilla_stair_words (vanilla_stairs=True); tiles still allocated", used=False),
    R("stair_down_N", 352, 192, 48, 32, "superseded by imc.vanilla_stair_words (vanilla_stairs=True); tiles still allocated", used=False),
    R("bigkey_lock", 432, 168, 16, 16, "2x2"),
    R("shutter_NS", 400, 0, 16, 16, "2x2"),
    R("shutter_WE", 384, 0, 16, 16, "2x2"),
]
K("d2_tail_palace", B("build_wave1_dungeon_kits.py"), [
    D(MD01, md01_walls_w1() + copy.deepcopy(w1_doors)),
    D(MDHC, [R("grandexit_S", 288, 48, 80, 48, "10x6 Grandexit_S")]),
    D(ZELDA3, [R("wall_crest", 2632, 1576, 32, 24,
                 "code comment: crop (1480,872,2888,2720) then box (1152,704,1184,728); absolute = crop origin + box, "
                 "assumes no scaling between steps; pixels are baked as literal rows 5..20, left half only (H-symmetric)")]),
    D(DWS1, [], "loaded as dws1, never cropped"),
], "mc", "Editable: Data/graphics/editable/mc_kits/d2_tail_palace. Sealed rocks are a literal 16x10 cut of a vanilla z3ed render of room $114 "
   "(no file); trim tile is vanilla ROM sheet $20 index $33. No corner-beam variant.", editable="d2_tail_palace")

zp, zb = beam("knob_smooth")
K("zora_dark_v10", B("build_wave1_dungeon_kits.py"), [
    D(MD01, md01_walls_w1() + copy.deepcopy(w1_doors)),
    D(zp, [zb]),
    D(DWS1, [], "loaded as dws1, never cropped"),
], "mc", "Editable: d4_zora_temple. grandexit_style 'south_door' = own Passage_S + S wall (no extra crop). Corner beam knob_smooth via restore_corner_beams.py.",
  editable="d4_zora_temple")

# ---------- wave2b: D3 castle family, prison/sewer, S1, S2 ----------
d3_main_mc01 = [
    R("wall_N", 224, 32, 16, 32, "2x4"), R("wall_S", 192, 32, 16, 32, "2x4"),
    R("wall_W", 192, 96, 32, 16, "4x2; E = hflip(W)"),
    R("door_N", 320, 128, 48, 32, "6x4; Door_S = vflip of this crop"),
    R("door_S_keyhole", 336, 144, 16, 16, "2x2 upright keyhole overlaid on Door_S"),
    R("door_W", 448, 160, 32, 48, "4x6; E = hflip(W)"),
    R("grandexit_S", 320, 208, 80, 48, "10x6"),
]
d3_main_md01 = [
    R("bigkey_lock", 432, 168, 16, 16, "2x2"), R("shutter_NS", 400, 0, 16, 16, "2x2"),
    R("shutter_WE", 384, 0, 16, 16, "2x2"), R("stair_up_inner", 368, 176, 16, 16, "2x2"),
    R("stair_down_inner", 368, 208, 16, 16, "2x2"),
]
dp, db = beam("darkcap")
db["note"] += "; mitre_kit_corners.py keeps only knob+beam pixels (+2 px shadow) over the kit's own mitred walls for $100-$103"


def d3_main_donors():
    return [D(MC01, copy.deepcopy(d3_main_mc01)), D(MD01, copy.deepcopy(d3_main_md01)), D(dp, [copy.deepcopy(db)])]


K("d3_kalyxo_main", B("build_wave2b_dungeon_kits.py"), d3_main_donors(), "mc",
  "No Key_N/Key_S/Bigkey_S stamps. Outer corners $100-$103 owned by mitre_kit_corners.py (group d3_kalyxo_main). Editable asset d3_kalyxo_castle.",
  editable="d3_kalyxo_castle")
K("d3_kalyxo_castle", B("build_wave2b_dungeon_kits.py"), d3_main_donors(), "mc",
  "Shares d3_kalyxo_main streams (sync_streams WallSel_KitRemap_d3_kalyxo_main_*); same donor pixels.",
  inherits_from="d3_kalyxo_main", editable="d3_kalyxo_castle")
K("d3_kalyxo_throne_059", B("build_wave2b_dungeon_kits.py"), d3_main_donors(), "mc",
  "Shares d3_kalyxo_main streams; Castle stamps on pal 5. Slot3/5/6 crest and arch sheets were added in commit 43903037d with no generator "
  "or donor traced (untraced art).", inherits_from="d3_kalyxo_main", editable="d3_kalyxo_throne_059",
  untraced=["slot3/5/6 crest + arch sheets (commit 43903037d)"])

pp, pb = beam("knob")


def prison_donors(moss=" (clean_moss)"):
    return [D(MD01, md01_walls_w1(moss=moss) + md01_doors_wave2b()), D(pp, [copy.deepcopy(pb)])]


K("d3_kalyxo_prison", B("build_wave2b_dungeon_kits.py"), prison_donors(), "mc",
  "md01 walls with clean_moss. Corner beam knob.", editable="d3_kalyxo_prison")
K("d3_kalyxo_prison_4f", B("build_wave2b_dungeon_kits.py"), prison_donors(), "mc",
  "Derived from d3_kalyxo_prison (shares prison slot0); uses only Passage_N/Passage_W/Passage_E stamps. Corner beam knob.",
  inherits_from="d3_kalyxo_prison", editable="d3_kalyxo_prison")
sp, sb = beam("darkcap")
K("d3_kalyxo_sewer", B("build_wave2b_dungeon_kits.py"),
  [D(MD01, md01_walls_w1(moss=" (clean_moss)") + md01_doors_wave2b()), D(sp, [sb])], "mc",
  "md01 walls with clean_moss; shares prison slot1. Corner beam darkcap.", editable="d3_kalyxo_sewer")
wp, wb = beam("wood")
K("d3_kalyxo_sewer_072", B("build_wave2b_dungeon_kits.py"),
  [D(MD01, md01_walls_w1(moss=" (clean_moss)") + md01_doors_wave2b()), D(wp, [wb])], "mc",
  "Derived: syncs prison slot1 + sewer slot3. Corner beam wood.", inherits_from="d3_kalyxo_sewer", editable="d3_kalyxo_sewer")
s1p, s1b = beam("knob_smooth")
K("s1_shrine_wisdom", B("build_wave2b_dungeon_kits.py"),
  [D(MD01, md01_walls_w1(moss=" (clean_moss=False)") + md01_doors_wave2b()), D(s1p, [s1b])], "mc",
  "Sealed/Blasted skipped. Trim tile is vanilla ROM sheet $26 tile $33. Corner beam knob_smooth.", editable="s1_shrine_wisdom")
s2_md01 = md01_walls_w1(moss=" (clean_moss)") + md01_doors_wave2b() + [
    R("cave_exit_S", 416, 48, 48, 32, "S2PowerArt_CaveExit_S, 6x4 unflipped; named in builder comment, appended by hand to the pattern file (not emitted by the builder)")]
K("shrine_power_lava", B("build_wave2b_dungeon_kits.py"), [
    D(MD01, s2_md01),
    D(COF1, [R("lava_anim", 233, 107, 16, 16,
               "$5D sync stream Data/graphics/editable/mc_kits/shrine_power_earth_boulders/shrine_power_lava_anim.lz2, 3 frames, "
               "built by build_shrine_power_redrock_kit.py")]),
], "mc", "S2 Shrine of Power. Sealed/Blasted skipped. Editable: s2_shrine_power.", editable="s2_shrine_power")

# ---------- d1 grotto / s3 ----------
K("d1_grotto_v6", B("build_d1_grotto_kit.py"), [D(MD03, md03_grotto())], "mc",
  "Wall profile d1_a3052e1d (wall_profiles.json id 1) uses this kit.", editable="d1_grotto_v6")
K("s3_courage", B("build_wave2a_kits.py"), [D(MD03, md03_grotto())], "mc",
  "build_wave2a_kits.build_s3_courage calls the same md03 crop functions as build_d1_grotto_kit.py.", editable="s3_courage")

# ---------- d1 giant arena ----------
K("d1_giant_arena", B("build_d1_giant_props.py"), [
    D(ACORN, [R("acorn", 0, 0, 48, 40, "whole repo source PNG read by builder")]),
    D(LEAF, [R("leaf", 0, 0, 64, 48, "whole repo source PNG read by builder")]),
], "other",
  "Props sheet for room $5B slot 5. Docstring says 'Minish Cap Minish Path acorn and leaf' but no MC file or crop is traced; "
  "donors are the repo's hand-prepared src PNGs.", upstream_mc_donor=None)

# ---------- d6 goron ----------
d6_common = lambda used_we: [  # noqa: E731
    R("wall_N", 256, 0, 16, 32, "2x4"), R("wall_S", 256, 32, 16, 32, "2x4"),
    R("wall_W", 224, 0, 32, 16, "4x2; E = hflip(W)"),
    R("door_key_N_arch", 336, 128, 48, 32, "6x4"),
    R("door_key_W", 448, 80, 32, 48, "4x6" + ("" if used_we else "; overwritten: timber W/E stamps are transposed N stamps"), used=used_we),
    R("door_key_E", 400, 80, 32, 48, "4x6" + ("" if used_we else "; overwritten: timber W/E stamps are transposed N stamps"), used=used_we),
    R("bigkey_N", 400, 208, 80, 48, "10x6 box; only cells rows 3..4, cols 4..5 used"),
]
tp, tb = beam("wood")
K("d6_goron_timber", B("build_d6_goron_kits.py"), [
    D(MD02, d6_common(False) + [
        R("shutter_WE", 384, 0, 16, 32, "2x4; overwritten: timber W/E stamps are transposed N stamps", used=False), tb]),
    D(MD04, [R("shutter_N", 400, 0, 32, 16, "4x2")]),
    D(RUB_LOOSE, [R("rubble_loose", 0, 0, 16, 16, "repo object art, no external donor")]),
    D(RUB_CRACK, [R("rubble_cracked", 0, 0, 16, 16, "repo object art, no external donor")]),
], "mc", "Corner beam wood (md02 192,80).", editable="d6_goron_timber")
K("d6_goron_faceted", B("build_d6_goron_kits.py"), [
    D(MD04, d6_common(True) + [
        R("shutter_N", 400, 0, 32, 16, "4x2"),
        R("native_door_arch_lock", 336, 128, 48, 32, "native door cells"),
        R("native_door_W", 448, 80, 24, 48, "3x6 native door cells")]),
    D(MD02, [R("shutter_WE", 384, 0, 16, 32, "2x4")]),
    D(EX24, [R("native_door_open_W", 272, 80, 32, 48, "4x6 hflip")]),
    D(RUB_LOOSE, [R("rubble_loose", 0, 0, 16, 16, "repo object art, no external donor")]),
    D(RUB_CRACK, [R("rubble_cracked", 0, 0, 16, 16, "repo object art, no external donor")]),
], "mc", "", editable="d6_goron_faceted")

# ---------- glacia ----------
glacia_md04 = [
    R("north_2x4", 256, 0, 16, 32, "mc_kit.json wall_donors"),
    R("south_2x4", 256, 32, 16, 32, "mc_kit.json wall_donors"),
    R("west_4x2", 224, 0, 32, 16, "mc_kit.json wall_donors"),
    R("corner_nw", 192, 64, 32, 32, "mc_kit.json wall_donors"),
    R("diag_nw", 192, 128, 32, 32, "listed in mc_kit.json; diagonals are synthesized from N", used=False),
    R("north_locked_6x4", 336, 128, 48, 32, "mc_kit.json door_donors"),
    R("north_shutter_4x2", 400, 0, 32, 16, "mc_kit.json door_donors"),
    R("north_bigkey_6x4", 416, 219, 48, 32, "mc_kit.json box; code crops only (432,235,16,16)"),
    R("north_bigkey_center", 432, 235, 16, 16, "actual code crop (box +16,+16)"),
    R("south_bigkey_6x4", 416, 160, 48, 32, "mc_kit.json box; code crops only (432,162,16,16)"),
    R("south_bigkey_center", 432, 162, 16, 16, "actual code crop"),
    R("west_locked_4x6", 448, 80, 32, 48, "mc_kit.json door_donors"),
    R("west_shutter_2x4", 384, 0, 16, 32, "mc_kit.json door_donors"),
    R("west_lock_hardcoded", 448, 80, 24, 48, "hardcoded in mc_dungeon_kit.py"),
]
glacia_ex24 = [
    R("north_open_6x4", 208, 16, 48, 32, "mc_kit.json door_donors"),
    R("east_open_4x6", 272, 80, 32, 48, "mc_kit.json door_donors; hflip"),
    R("west_shutter_hardcoded", 24, 104, 24, 48, "hardcoded in mc_dungeon_kit.py"),
]
for name, extra in (("glacia_cave_art17", {}), ("glacia_cave_b2_red", {"inherits_from": "glacia_cave_art17"})):
    K(name, B("mc_dungeon_kit.py"), [
        D(MD04, copy.deepcopy(glacia_md04)), D(EX24, copy.deepcopy(glacia_ex24)),
        D(TOD1, [], "listed as tod1, never cropped"),
    ], "mc",
      "extract_glacia_droplets with Dungeons/Data/mc_kits/glacia_droplets_cave.mc_kit.json. Crystal ice anim synthesized from ROM sheet $5D."
      + (" Shares art17 rows (share_row_kit)." if extra else ""), editable="glacia_droplets_cave", **extra)

K("glacia_estate_timber", B("build_glacia_estate_mca_kit.py"), [
    D(MDHC, [
        R("wall_N", 224, 208, 16, 32, "W/E and corners are synthesized from N/S"),
        R("wall_S", 224, 160, 16, 32, ""),
        R("door_tile_8x8", 296, 14, 8, 8, "mc_dungeon_kit.extract_glacia_estate"),
        R("door_tile_8x8", 304, 14, 8, 8, "mc_dungeon_kit.extract_glacia_estate"),
        R("door_tile_8x8", 296, 22, 8, 8, "mc_dungeon_kit.extract_glacia_estate"),
        R("door_tile_8x8", 296, 30, 8, 8, "mc_dungeon_kit.extract_glacia_estate"),
    ] + [R("calibration_box", x, y, w, h, "calibration only, not stamped", used=False) for x, y, w, h in (
        (224, 208, 16, 32), (224, 160, 16, 32), (240, 192, 32, 16), (192, 192, 32, 16), (192, 96, 32, 32),
        (192, 128, 32, 32), (224, 96, 32, 32), (224, 128, 32, 32), (192, 160, 32, 32))]),
    D(MD04, [
        R("door_lock", 336, 128, 48, 32, "extract_glacia_estate"),
        R("door_bigkey", 416, 160, 48, 32, "extract_glacia_estate"),
        R("shutter", 400, 0, 32, 16, "extract_glacia_estate and build_glacia_estate_doors"),
        R("door_lock_W", 448, 80, 24, 48, "extract_glacia_estate"),
        R("lock_N", 352, 143, 16, 16, "build_glacia_estate_doors kn"),
        R("lock_S", 448, 129, 16, 16, "build_glacia_estate_doors ks"),
        R("lock_W", 463, 96, 16, 16, "build_glacia_estate_doors kw"),
        R("bigkey_N", 432, 235, 16, 16, "build_glacia_estate_doors bkn"),
        R("bigkey_S", 432, 165, 16, 16, "build_glacia_estate_doors bks"),
    ]),
    D(EX24, [R("shutter_W", 24, 104, 24, 48, "extract_glacia_estate")]),
    D(MI03, [R("crate", 384, 54, 16, 16, "build_glacia_estate_furniture.py")]),
    D(MI02, [R("hearth", 400, 40, 32, 32, "comment reference only in build_glacia_estate_furniture.py", used=False)], used=False),
    D(TOD1, [], "icicle trim named in docstring, never cropped"),
    D(LIB, [], "LIB_PNG defined in build_glacia_estate_furniture.py, never cropped"),
    D(HANDOFF / "wood-native-north-frame32.png", [], "mc_kit.json donor linkshouse_north; not read by code"),
    D(HANDOFF / "wood-native-south-frame32.png", [], "mc_kit.json donor linkshouse_south; not read by code"),
], "mc",
  "Builders: build_glacia_estate_mca_kit.py (walls), mc_dungeon_kit.extract_glacia_estate + glacia_estate_timber.mc_kit.json, "
  "build_glacia_estate_doors.py, build_glacia_estate_furniture.py. Wall profile glacia_frozen_timber (id 2) uses this kit.",
  editable="glacia_estate_timber")

# ---------- d8 ----------
K("d8_spire_marble", B("build_d8_spire_marble_kit.py"), [
    D(MC03, [
        R("wall_N", 224, 128, 16, 32, "both builders"), R("wall_S", 224, 64, 16, 32, "both builders"),
        R("wall_W", 256, 96, 32, 16, "both builders"), R("wall_E", 192, 96, 32, 16, "build_d8_spire_marble_kit"),
    ] + [R(f"corner_{c}", x, y, 32, 32, "build_d8_spire_marble_kit") for c, x, y in (
        ("100", 256, 0), ("101", 256, 32), ("102", 288, 0), ("103", 288, 32),
        ("104", 256, 128), ("105", 256, 64), ("106", 192, 128), ("107", 192, 64))] + [
        R("door_surround", 328, 128, 8, 32), R("door_arch", 328, 128, 24, 24), R("door_keystone", 368, 160, 8, 8),
        R("lock_gate", 328, 128, 24, 24), R("shutter", 376, 128, 24, 24), R("alcove", 216, 0, 8, 16),
        R("W_top", 416, 96, 32, 16, "hflip"), R("W_lock", 456, 208, 24, 48, "hflip"),
        R("W_shutter_raw", 416, 112, 16, 8), R("S_door_wall", 224, 64, 16, 32),
    ]),
    D(POW_UP, [R("medallion", 0, 96, 16, 32)]),
    D(POW_LO, [R("banner_top", 144, 64, 16, 8), R("banner_body", 144, 72, 16, 16)]),
    D(MD01, [
        R("door_key_N", 336, 128, 48, 32, "build_wave2a_kits.build_d8_spire_marble (Bank $70)"),
        R("door_key_S", 432, 128, 48, 32, "wave2a Bank $70"), R("door_key_W", 448, 80, 32, 48, "wave2a Bank $70"),
        R("bigkey_N_center", 432, 232, 16, 16, "wave2a"), R("bigkey_S_center", 432, 168, 16, 16, "wave2a"),
        R("shutter_N", 400, 0, 16, 16, "wave2a"), R("shutter_S", 416, 0, 16, 16, "wave2a"), R("shutter_W", 384, 0, 16, 16, "wave2a"),
        R("grandexit_S", 416, 48, 48, 32, "wave2a; stamps.pop('Grandexit_S'): native exit kept", used=False),
    ], "loaded but unused in build_d8_spire_marble_kit.py; used by wave2a"),
], "mc",
  "OOSG $EE/$EF/$F0/$F1 from build_d8_spire_marble_kit.py; Bank $70 slot0/slot2 from build_wave2a_kits.build_d8_spire_marble. "
  "Big-key seal synthesized. build_d8_door_frames.py reads only editable sheets.", editable="d8_spire_marble, d8_spire_marble_bank70")
K("d8_aether_sandstone", B("build_wave2a_kits.py"), [
    D(MD03, [
        R("wall_N", 256, 0, 16, 32), R("wall_S", 256, 32, 16, 32), R("wall_W", 224, 0, 32, 16),
        R("door_key_N", 336, 128, 48, 32), R("door_key_S", 432, 128, 48, 32), R("door_key_W", 448, 80, 32, 48),
        R("lock_N", 352, 144, 16, 16), R("lock_S", 448, 128, 16, 16), R("lock_W", 464, 96, 16, 16),
        R("bigkey_N_center", 432, 232, 16, 16), R("bigkey_S_center", 432, 168, 16, 16),
        R("shutter_N", 400, 0, 16, 16), R("shutter_S", 416, 0, 16, 16), R("shutter_W", 384, 0, 16, 16),
        R("grandexit_S", 432, 48, 48, 32, "stamps.pop('Grandexit_S'): native exit kept", used=False),
        R("sheetEC_outer_NW", 192, 64, 32, 32, "stage_wall_kit mc_sandstone -> build_aether_spire_sheets.py OOSG $EC"),
        R("sheetEC_inner_NW", 224, 160, 32, 32, "stage_wall_kit mc_sandstone"),
        R("sheetEC_door_N_open", 320, 64, 48, 32, "stage_wall_kit mc_sandstone"),
    ]),
    D(POW2, [R("grandexit_crest", 24, 192, 16, 8, "stamped into Grandexit_S which is popped: unused", used=False)]),
    D(MD01, [R("stair_column", 352, 160, 8, 24, "build_wind_tribe_stair_kit.py $E3/$E4 stairs; rest synthesized")]),
], "mc", "wave2a build_wt_sandstone. OOSG $EC from mc_sandstone glyphs (same md03 wall/door-key coords).",
  editable="d8_aether_sandstone, d8_aether_sandstone_bank70, mc_sandstone")

# ---------- interiors ----------
lw = [
    D(MI04, [
        R("wall_N", 256, 192, 16, 32, "S = vflip(N)"), R("wall_W", 352, 32, 32, 16, "E = hflip(W)"),
        R("corner_outer_NW", 192, 32, 32, 32, "SW = vflip"), R("passage_N", 240, 128, 48, 32, "S = vflip"),
        R("passage_W", 192, 192, 32, 48),
    ]),
    D(MI01, [R("window", 224, 0, 16, 16)]),
    D(MC01, [
        R("badge_key_N", 336, 144, 16, 16), R("badge_key_W", 464, 176, 16, 16), R("badge_shutter", 384, 144, 16, 16),
        R("loaded_unused", 320, 128, 48, 32, used=False), R("loaded_unused", 448, 160, 32, 48, used=False),
        R("loaded_unused", 448, 208, 32, 48, used=False), R("badge_unused", 448, 224, 16, 16, used=False),
    ]),
]
K("lw_houses_timber", B("build_lw_houses_mc_kits.py"), copy.deepcopy(lw), "mc", "", editable="lw_houses_timber")
for n in ("lw_ranch_timber", "lw_fortune_smith_timber", "lw_fortune_teller_timber"):
    K(n, B("build_lw_houses_mc_kits.py"), copy.deepcopy(lw), "mc", "Shares lw_houses_timber streams.", inherits_from="lw_houses_timber")

ds = [
    D(MD02, [R("banister_H", 432, 0, 48, 16), R("banister_V", 368, 0, 16, 48),
             R("bigkey_N_center", 432, 232, 16, 16), R("bigkey_S_center", 432, 168, 16, 16)]),
    D(MI04, [R("wall_N", 256, 192, 16, 32, "S = vflip(N)"), R("wall_W", 352, 32, 32, 16),
             R("door_key_N", 240, 128, 48, 32, "S = vflip"), R("arch_W", 192, 192, 24, 48)]),
    D(MC01, [R("badge_N", 336, 144, 16, 16), R("badge_W", 464, 176, 16, 16), R("badge_shutter", 384, 144, 16, 16)]),
    D(HOUSE4, [R("bombable_sealed", 48, 1052, 48, 18), R("bombable_open", 96, 1052, 48, 18)]),
]
K("dragon_ship_timber", B("build_wave2a_kits.py"), copy.deepcopy(ds), "mc", "wave2a build_d7_dragon_ship.", editable="dragon_ship_timber")
for n in ("dragon_ship_timber_0c0", "dragon_ship_timber_bs09"):
    K(n, B("build_wave2a_kits.py"), copy.deepcopy(ds), "mc", "Shares dragon_ship_timber streams.", inherits_from="dragon_ship_timber")

hos = [
    D(INT5, [R("bark_lobe", 68, 7, 16, 24), R("cap_rows", 68, 13, 16, 7),
             R("log_post", 0, 96, 16, 32, "LOG_POST box (0,96,16,128)"),
             R("beam_end", 120, 0, 16, 16), R("beam_mid", 136, 0, 16, 16)]),
    D(MI04, [R("window", 224, 0, 16, 16)]),
    D(MD03, [R("badge_N", 352, 144, 16, 16), R("badge_S", 448, 128, 16, 16), R("badge_W", 464, 96, 16, 16),
             R("badge_E", 400, 96, 16, 16), R("bars", 304, 176, 16, 16, "rotated 90 for W/E")]),
]
K("hos_timber_a", B("build_hos_nexus_mc_kits.py"), copy.deepcopy(hos), "mc",
  "Kit note and builder string still claim 'minish_dungeon_03 4-tile walls' (stale: walls are Interior5 bark/log).", editable="hos_timber_a")
K("hos_nexus_020", B("build_hos_nexus_mc_kits.py"), copy.deepcopy(hos), "mc", "Shares hos_timber_a streams.", inherits_from="hos_timber_a")


def cave(divider=True):
    regs = [R("wall_N", 288, 64, 16, 32, "shifted up 4 px; S = vflip(N)"),
            R("wall_W", 192, 64, 32, 16, "shifted left 2 px; E = hflip(W)"),
            R("corner_outer_NW", 192, 0, 32, 32, "SW = vflip")]
    if divider:
        regs.append(R("divider", 288, 64, 16, 16, "kalyxo only"))
    return [D(CAVE2, regs),
            D(EX24, [R("open_N", 208, 16, 48, 32), R("open_W", 272, 80, 32, 48, "hflip")]),
            D(MD04, [R("badge_N", 352, 144, 16, 16), R("badge_S", 448, 128, 16, 16), R("badge_W", 464, 96, 16, 16),
                     R("badge_E", 400, 96, 16, 16), R("bars", 312, 190, 16, 16)])]


K("kalyxo_regional_caves", B("build_kalyxo_caves_mc_kits.py"), cave(), "mc", "", editable="kalyxo_regional_caves")
K("graveyard_cavern", B("build_kalyxo_caves_mc_kits.py"), cave(False), "mc", "Same coordinates with its own ramp.", editable="graveyard_cavern")
for n in ("kalyxo_regional_caves_p02", "kalyxo_regional_caves_p0e", "kalyxo_caves_ice_slate", "kalyxo_fairy_fountain",
          "frostpeak_caves", "frostpeak_caves_p0e"):
    K(n, B("build_kalyxo_caves_mc_kits.py"), cave(), "mc", "Shares kalyxo_regional_caves streams.", inherits_from="kalyxo_regional_caves")
K("goron_storage", B("build_special_interiors_mc_kits.py"), cave(), "mc",
  "Shares kalyxo_regional_caves $8C cave streams.", inherits_from="kalyxo_regional_caves")

K("zora_jabu_chambers", B("build_special_interiors_mc_kits.py"), [
    D(MD03, [R("wall_N", 256, 0, 16, 32, "S = vflip(N)"), R("wall_W", 224, 0, 32, 16, "E = hflip(W)"),
             R("corner_outer_NW", 192, 64, 32, 32, "SW = vflip"), R("corner_inner_NW", 224, 160, 32, 32),
             R("door_key_N", 336, 128, 48, 32, "Passage S = vflip"), R("door_key_W", 448, 80, 32, 48, "Passage E = hflip"),
             R("badge_N", 352, 144, 16, 16), R("badge_S", 448, 128, 16, 16), R("badge_W", 464, 96, 16, 16),
             R("badge_E", 400, 96, 16, 16), R("bars", 304, 176, 16, 16)]),
    D(MD04, [], "passed to builder, never cropped"),
], "mc", "", editable="zora_jabu_chambers")
K("triforce_sanctuary", B("build_special_interiors_mc_kits.py"), [
    D(MC01, [R("wall_N", 224, 32, 16, 32, "S = vflip(N)"), R("wall_W", 192, 0, 32, 16, "E = hflip(W)"),
             R("corner_outer_NW", 256, 0, 32, 32), R("passage_W", 448, 160, 32, 48, "plus W wall col 0"),
             R("badge_key", 336, 144, 16, 16)]),
], "mc", "", editable="triforce_sanctuary")

# ---------- editable-only folders (not Dungeons/Data/kits kits) ----------
K("mc_mine_timber", B("stage_wall_kit.py"), [D(MD02, wall_tpl((256, 0), (256, 32), (224, 0), (192, 80), (224, 208)))], "mc",
  "stage_wall_kit template; editable folder only.", kind="editable_only")
K("mc_deepwood_lava", B("stage_wall_kit.py"), [D(MD01, wall_tpl((256, 0), (256, 32), (224, 0), (192, 80), (224, 208)))], "mc",
  "stage_wall_kit template; editable folder only.", kind="editable_only")
K("mc_earth_boulders", B("stage_wall_kit.py"), [D(CAVE2, wall_tpl((288, 64), (256, 64), (192, 64), (192, 0), (256, 0), doors=False))], "mc",
  "stage_wall_kit template; no doors; editable folder only.", kind="editable_only")
K("mc_sandstone", B("stage_wall_kit.py"), [D(MD03, wall_tpl((256, 0), (256, 32), (224, 0), (192, 64), (224, 160)))], "mc",
  "stage_wall_kit template; feeds d8_aether_sandstone OOSG $EC.", kind="editable_only")
shared_doors_tail = [R("door_lock_arch", 336, 128, 48, 32), R("door_bigkey", 416, 160, 48, 32),
                     R("shutter_N", 400, 0, 32, 16), R("door_lock_W", 448, 80, 24, 48)]
K("shrine_power_redrock", B("build_shrine_power_redrock_kit.py"), [
    D(MD01, wall_tpl((256, 0), (256, 32), (224, 0), (192, 80), (224, 208), doors=False)
      + [R("door_N_open", 320, 64, 48, 32, "temple")] + copy.deepcopy(shared_doors_tail)),
    D(EX24, [R("door_W_open", 272, 80, 32, 48, "hflip"), R("door_W_shutter", 24, 104, 24, 48)]),
], "mc", "Proposal kit, door_style temple; editable folder only.", kind="editable_only")
K("shrine_power_earth_boulders", B("build_shrine_power_redrock_kit.py"), [
    D(CAVE2, wall_tpl((288, 64), (256, 64), (192, 64), (192, 0), (256, 0), doors=False)),
    D(EX24, [R("door_N_open", 208, 16, 48, 32, "cavern"), R("door_W_open", 272, 80, 32, 48, "hflip"),
             R("door_W_shutter", 24, 104, 24, 48)]),
    D(MD04, copy.deepcopy(shared_doors_tail)),
    D(COF1, [R("lava_anim", 233, 107, 16, 16, "shrine_power_lava_anim.lz2, used by shrine_power_lava $5D")]),
], "mc", "Proposal kit, door_style cavern; editable folder only.", kind="editable_only")

# ---------- wall profiles without a kit ----------
for p in ("abyss_gbc_ee_p5", "abyss_gbc_ee_p3", "abyss_gbc_ec_p5", "abyss_gbc_ec_p3"):
    K(p, None, None, "other",
      "Words-only wall profile (Q-OOS-21 single-course GBC interior walls), extracted from a candidate ROM by gen_wall_profiles.py extract. "
      "GBC art comes from the gen_abyss_gbc.py style pipeline (Oracles GBC tile grids); no per-region donor crop traced.",
      kind="wall_profile", donor=None)
K("castle_beam", None, None, "vanilla",
  "Dungeons/Data/wall_profiles/castle_beam.words.json holds vanilla words; not listed in wall_profiles.json profiles.",
  kind="wall_profile", donor=None)

# ---------- editable folder index ----------
EDITABLE = {
    "d1_grotto_v6": ["d1_grotto_v6"], "d2_tail_palace": ["d2_tail_palace"],
    "d3_kalyxo_castle": ["d3_kalyxo_main", "d3_kalyxo_castle"], "d3_kalyxo_prison": ["d3_kalyxo_prison", "d3_kalyxo_prison_4f"],
    "d3_kalyxo_sewer": ["d3_kalyxo_sewer", "d3_kalyxo_sewer_072"], "d3_kalyxo_throne_059": ["d3_kalyxo_throne_059"],
    "d4_zora_temple": ["zora_dark_v10"], "d6_goron_faceted": ["d6_goron_faceted"], "d6_goron_timber": ["d6_goron_timber"],
    "d8_aether_sandstone": ["d8_aether_sandstone"], "d8_aether_sandstone_bank70": ["d8_aether_sandstone"],
    "d8_spire_marble": ["d8_spire_marble"], "d8_spire_marble_bank70": ["d8_spire_marble"],
    "dragon_ship_timber": ["dragon_ship_timber"], "glacia_droplets_cave": ["glacia_cave_art17", "glacia_cave_b2_red"],
    "glacia_estate_timber": ["glacia_estate_timber"], "graveyard_cavern": ["graveyard_cavern"], "hos_timber_a": ["hos_timber_a"],
    "kalyxo_regional_caves": ["kalyxo_regional_caves"], "lw_houses_timber": ["lw_houses_timber"],
    "mc_deepwood_lava": ["mc_deepwood_lava"], "mc_earth_boulders": ["mc_earth_boulders"], "mc_mine_timber": ["mc_mine_timber"],
    "mc_sandstone": ["mc_sandstone"], "s1_shrine_wisdom": ["s1_shrine_wisdom"], "s2_shrine_power": ["shrine_power_lava"],
    "s3_courage": ["s3_courage"], "shrine_power_earth_boulders": ["shrine_power_earth_boulders"],
    "shrine_power_redrock": ["shrine_power_redrock"], "triforce_sanctuary": ["triforce_sanctuary"],
    "zora_jabu_chambers": ["zora_jabu_chambers"],
}


def build_manifest(repo: Path = REPO) -> dict:
    """Return the donors document. Kit/editable drift against `repo` is reported, not fatal."""
    repo = Path(repo)
    kit_ids = sorted(p.name[:-9] for p in (repo / "Dungeons/Data/kits").glob("*.kit.json"))
    for k in kit_ids:
        if k in kits:
            kits[k].setdefault("kind", "kit")
    untraced_kits = sorted(set(kit_ids) - set(kits))
    ed_root = repo / "Data/graphics/editable/mc_kits"
    ed_dirs = sorted(p.name for p in ed_root.iterdir() if p.is_dir()) if ed_root.is_dir() else []
    editable_drift = sorted(set(ed_dirs) ^ set(EDITABLE))
    from PIL import Image
    sizes, problems = {}, []
    for name, e in kits.items():
        for d in e.get("donors") or []:
            d["exists"] = Path(d["path"]).is_file()
            if not d["exists"]:
                continue
            sz = sizes.setdefault(d["path"], Image.open(d["path"]).size)
            d["size"] = list(sz)
            for r in d["regions"]:
                if r["x"] < 0 or r["y"] < 0 or r["x"] + r["w"] > sz[0] or r["y"] + r["h"] > sz[1]:
                    problems.append((name, d["path"], r))
    missing_files = sorted({d["path"] for e in kits.values() for d in (e.get("donors") or []) if not d["exists"]})
    return {
        "generated": "2026-12-06",
        "repo": str(repo),
        "units": "donor-image pixels; tile crops (x,y,tw,th) recorded as w=tw*8, h=th*8",
        "kits": kits,
        "editable_folders": EDITABLE,
        "untraced_kits": untraced_kits,
        "editable_drift": editable_drift,
        "missing_donor_files": missing_files,
        "out_of_bounds_regions": [{"kit": k, "path": p, "region": r} for k, p, r in problems],
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, help="write the manifest JSON here (default: print a summary only)")
    ap.add_argument("--repo", type=Path, default=REPO, help="source tree to check kit ids against (default: this repo)")
    args = ap.parse_args(argv)
    doc = build_manifest(args.repo)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(doc, indent=1) + "\n")
    with_regions = [k for k, e in kits.items() if e.get("donors") and any(
        r.get("used", True) for d in e["donors"] for r in d["regions"])]
    print("entries", len(kits), "with used regions", len(with_regions))
    print("kits without a manifest entry:", doc["untraced_kits"] or "none")
    print("editable folder drift:", doc["editable_drift"] or "none")
    print("missing donor files:", len(doc["missing_donor_files"]))
    print("out-of-bounds regions:", len(doc["out_of_bounds_regions"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())

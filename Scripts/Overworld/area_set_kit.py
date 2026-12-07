#!/usr/bin/env python3
"""Read-only per-area-set Overworld Kit Extractor, Census, Visual Plate & Design Auditor.

Classifies all 192 ZSCustomOverworld / OOSOW192 maps ($00-$BF) by exact
(world, 8-sheet graphics, animated sheet) area set, extracts Tile16 vocabularies,
4-way adjacency graphs, north-backdrop ratios, terrain contour complexity, and
authored multi-tile stamps from existing maps, renders optional visual atlas &
stamp plates via z3ed overworld-render, and audits candidate overworld edits
against their baseline area-set kit.

Strict read-only guarantees:
  - Never writes to any ROM image (reads bytes into memory only; uses
    scene_intent_common.staged_ro_rom when invoking z3ed overworld-render).
  - Reuses repo decoders in Scripts/Build/ and Scripts/Tools/ directly.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import struct
import sys
from typing import Any

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[2]
for _rel in ("Scripts/Build", "Scripts/Tools"):
    _p = str(ROOT / _rel)
    if _p not in sys.path:
        sys.path.insert(0, _p)

import check_overworld_seams as cos  # noqa: E402
import check_tile16_pins as ctp  # noqa: E402
import overworld_region_board as orb  # noqa: E402
import scene_intent_common as sic  # noqa: E402


SCHEMA_VERSION = 1

# Exact (world, 8-sheet graphics tuple, anim_sheet) -> canonical area-set slug.
AREA_SET_BY_PROFILE: dict[tuple[str, tuple[int, ...], int], str] = {
    # Light World / Kalyxo ($00-$3F)
    ("LW", (0x3A, 0x3B, 0x3C, 0xFF, 0x53, 0x4D, 0xFF, 0x5B), 0x5B): "lw-toto-ranch",
    ("LW", (0x3A, 0x3B, 0x3C, 0x66, 0x35, 0x36, 0xFF, 0x5B), 0x5B): "lw-unique-02",
    ("LW", (0x3A, 0x2D, 0x3C, 0xFF, 0x37, 0x2E, 0xFF, 0x5B), 0x5B): "lw-snowpeak",
    ("LW", (0x3A, 0x3B, 0x3C, 0xFF, 0x51, 0x4E, 0xFF, 0x5B), 0x5B): "lw-sanctuary-highlands",
    ("LW", (0x3A, 0x3B, 0x3C, 0xFF, 0x52, 0x49, 0xFF, 0x5B), 0x5B): "lw-kalyxo-castle-towns",
    ("LW", (0x3A, 0x3B, 0x3C, 0xFF, 0x55, 0x54, 0xFF, 0x5B), 0x5B): "lw-unique-0d",
    ("LW", (0x3A, 0x3B, 0x3C, 0xFF, 0x50, 0x4B, 0xFF, 0x5B), 0x5B): "lw-graveyard-hall",
    ("LW", (0x3A, 0x3B, 0x3C, 0xFF, 0x57, 0x4C, 0xFF, 0x5B), 0x5B): "lw-deku-forest",
    ("LW", (0x3A, 0x3B, 0x3C, 0xFF, 0x2F, 0x30, 0xFF, 0x5B), 0x5B): "lw-central-wayward",
    ("LW", (0x3A, 0x3B, 0x3C, 0xFF, 0x55, 0x4A, 0xFF, 0x5B), 0x5B): "lw-zora-falls",
    ("LW", (0x3A, 0x3B, 0x3C, 0xFF, 0x64, 0x2E, 0xFF, 0x5B), 0x5B): "lw-docks-coast",
    ("LW", (0x3A, 0x3B, 0x3C, 0xFF, 0x2B, 0x2C, 0xFF, 0x5B), 0x5B): "lw-tail-coast",
    ("LW", (0x3A, 0x3B, 0x3C, 0xE4, 0xE5, 0xE6, 0xE3, 0x5B), 0x5B): "lw-docks-harbor",
    ("LW", (0x3A, 0x3B, 0x3C, 0xFF, 0x47, 0x48, 0xE3, 0x5B), 0x5B): "lw-unique-32",
    ("LW", (0x3A, 0x3B, 0x3C, 0xFF, 0x47, 0x48, 0xFF, 0x5B), 0x5B): "lw-loom-secret-coast",
    ("LW", (0x3A, 0x3B, 0x3C, 0xF9, 0x31, 0x32, 0xFF, 0x5B), 0x5B): "lw-red-rock-desert",
    # Dark World / Eon Abyss ($40-$7F)
    ("DW", (0x42, 0x43, 0x44, 0x66, 0x34, 0x33, 0xFF, 0x59), 0x5B): "dw-abyss-courtyard",
    ("DW", (0x42, 0x43, 0x44, 0x68, 0x67, 0x33, 0xFF, 0x59), 0x5B): "dw-volcanic",
    ("DW", (0x42, 0x43, 0x44, 0x66, 0x35, 0x36, 0xFF, 0x59), 0x5B): "dw-unique-4a",
    ("DW", (0x42, 0x43, 0x44, 0x66, 0x56, 0x4F, 0xFF, 0x59), 0x5B): "dw-lupo-fortress",
    ("DW", (0x42, 0x43, 0x44, 0x66, 0x65, 0x33, 0xFF, 0x59), 0x5B): "dw-abyss-mainlands",
    ("DW", (0xF3, 0x43, 0x44, 0x66, 0x65, 0x33, 0xFF, 0x59), 0x5B): "dw-unique-5a",
    ("DW", (0x42, 0x43, 0x44, 0x66, 0x65, 0x33, 0x3F, 0x59), 0x5B): "dw-abyss-sw-woods",
    ("DW", (0x42, 0x43, 0x44, 0x66, 0x34, 0x33, 0x3F, 0x59), 0x5B): "dw-abyss-bridge-woods",
    ("DW", (0x42, 0x43, 0x44, 0x66, 0xF7, 0x33, 0xF8, 0x59), 0x5B): "dw-abyss-central-oost",
    ("DW", (0x42, 0x43, 0x44, 0x66, 0x2D, 0x2E, 0xFF, 0x59), 0x5B): "dw-abyss-ice",
    ("DW", (0x42, 0x43, 0x44, 0x66, 0x6A, 0x6B, 0xFF, 0x59), 0x5B): "dw-abyss-south-woods",
    ("DW", (0x42, 0x43, 0x44, 0x66, 0x6A, 0x6B, 0x3F, 0x59), 0x5B): "dw-abyss-south-meadow",
    ("DW", (0x42, 0x43, 0x44, 0x66, 0x6A, 0x48, 0xFF, 0x59), 0x5B): "dw-abyss-se-coast",
    ("DW", (0x42, 0x43, 0x44, 0x66, 0x6A, 0x33, 0xFF, 0x59), 0x5B): "dw-unique-7a",
    # Special / Lyra Overworld ($80-$BF)
    ("SW", (0x3A, 0x3B, 0x3C, 0x3D, 0x38, 0x45, 0xFF, 0x5B), 0x5B): "sw-korok-cove",
    ("SW", (0x3A, 0x3B, 0x3C, 0x3D, 0x6F, 0x70, 0x3E, 0x5B), 0x5B): "sw-garrison",
    ("SW", (0xEB, 0xF5, 0xEC, 0xDF, 0xE1, 0xEF, 0xF0, 0xF1), 0x59): "sw-sky-nw",
    ("SW", (0xEB, 0xF5, 0xEC, 0xDF, 0x3B, 0xEF, 0xF0, 0xF1), 0x59): "sw-sky-islands",
    ("SW", (0x5E, 0x3B, 0xFC, 0x6E, 0x47, 0x48, 0x3E, 0x5B), 0x5B): "sw-sea-zora",
    ("SW", (0x3A, 0x3B, 0x3C, 0x06, 0x47, 0x48, 0x3E, 0x5B), 0x5B): "sw-north-reef",
    ("SW", (0x3A, 0x3B, 0x3C, 0x3D, 0x47, 0x48, 0x3E, 0x5B), 0x5B): "sw-lyra-sea",
    ("SW", (0x3A, 0x3B, 0x3C, 0x3D, 0x47, 0x60, 0x3E, 0x5B), 0x5B): "sw-lyra-fishing-village",
    ("SW", (0x69, 0x3B, 0x3C, 0x6C, 0x6D, 0x6E, 0x96, 0x5B), 0x5B): "sw-courage-jungle",
    ("SW", (0x3A, 0x3B, 0x3C, 0x3D, 0x2B, 0x2C, 0x3E, 0x5B), 0x5B): "sw-deku-grove-sea",
    ("SW", (0x3A, 0x3B, 0x3C, 0xF9, 0x31, 0x32, 0x96, 0x5B), 0x5B): "sw-volcanic-isles",
    ("SW", (0xFA, 0x3B, 0x3C, 0xFB, 0x47, 0x48, 0x3E, 0x5B), 0x5B): "sw-ghost-ship-isles",
    ("SW", (0x3A, 0x3B, 0x3C, 0x63, 0x5F, 0x60, 0x3E, 0x5B), 0x5B): "sw-frost-glacier",
}

# Signature / intentional-only tiles that must NEVER be spammed as generic substitutes.
INTENTIONAL_ONLY_TILES: dict[str, dict[int, str]] = {
    "lw-snowpeak": {
        0x08B: "Snow Minish bridge south rail/shadow (intentional Minish bridge only)",
        0x0E6: "Snow Minish bridge north rail (intentional Minish bridge only)",
        0x416: "Snow Minish bridge snow deck (intentional Minish bridge only)",
    },
}

# Known overlay-reveal tiles whose pixels draw a parallax background instead of rock.
OVERLAY_BACKDROP_TILES: frozenset[int] = frozenset({0x8F3})

# Unified Slot-1 0x3B (Kalyxo) / 0x2D (Snowpeak) cliff Tile16 semantic role sets.
# Both biomes share identical cliff rim/cap/lip geometry and Tile16 IDs, differing
# visually via Sheet 1 (0x3B brown vs 0x2D ice-stone) and Snowpeak triple-fluted walls.
KALYXO_CLIFF_ROLES: dict[str, frozenset[int]] = {
    "wall_face_brown": frozenset({0x0C9, 0x158}),
    "wall_face_snow": frozenset({0x7C2, 0x7C3, 0x7CA}),
    "wall_face_all": frozenset({0x0C9, 0x158, 0x7C2, 0x7C3, 0x7CA}),
    "walkable_ground": frozenset({0x034, 0x0E1, 0x0E2, 0x152, 0x0C6, 0x37E, 0x036, 0x0A5}),
    "south_footing": frozenset({0x0E3, 0x0DB, 0x7BF}),
    "west_lip": frozenset({0x0CE, 0x0D3, 0x124, 0x53E}),
    "east_lip": frozenset({0x0D5, 0x0D7, 0x15B, 0x539}),
    "crest_rim": frozenset({0x31A, 0x7B8, 0x7B9, 0x7B7, 0x7C1, 0x0CC, 0x965, 0x155, 0x274}),
}

# Curated multi-tile stamps mined from Scawful's authored baseline screens.
# Tuple format: (stamp_id, title, screen_id, x0, y0, width, height, role, usage_note)
CURATED_STAMPS: dict[str, list[tuple[str, str, int, int, int, int, int, str, str]]] = {
    "lw-snowpeak": [
        (
            "north-horizon-clouds",
            "North Horizon Cloud-Forest ($03 y=0..2)",
            0x03, 0, 0, 8, 3, "backdrop",
            "Row 0 alternates 7D2/7D4, Row 1 alternates 7D1/7D3 over BG 7BDC (ov=00FF).",
        ),
        (
            "north-forest-overlay",
            "North Snowy Forest Overlay ($05 8F3)",
            0x05, 11, 0, 8, 4, "backdrop",
            "Solid 8F3 reveals BG1 snowy-forest parallax behind $05/$06/$07 (ov=0095).",
        ),
        (
            "snow-minish-bridge",
            "Single Snow Minish Bridge ($03->$04)",
            0x03, 19, 3, 10, 7, "intentional-bridge",
            "Use ONCE with explicit Minish intent: 0E6 / 416 / 08B framed by 0D5 & 0CE.",
        ),
        (
            "wood-bridge-valley",
            "Alpine Wood Bridge & 8F3 Gorge ($05)",
            0x05, 9, 12, 9, 9, "bridge-and-step",
            "Wooden A4B/A4A/A43 across 8F3 gap; framed by 7B9/7BB/7FC & 154/183.",
        ),
        (
            "west-cliff-cave-trail",
            "Cliff Crest, Cave $84 & Dirt Trail ($03)",
            0x03, 2, 16, 10, 10, "cliff-cave-path",
            "965/155/274 crest -> 7B7/7C2/7C3 wall -> DFB/E03/757/729 -> 09E..0AD trail.",
        ),
        (
            "stacked-cliff-caves",
            "Dual-Tier Cliff Caves $20/$1F & Ledge ($04)",
            0x04, 15, 5, 9, 14, "cliff-cave-step",
            "Proper 0E3 footing, 274 one-way ledge drop, 154/183 step & 0C8/0D5 shoulder.",
        ),
        (
            "glacia-estate-facade",
            "Existing 8x6 Glacia Estate Facade ($06)",
            0x06, 5, 9, 11, 9, "landmark",
            "74D..764 manor framed by 7B8/31A & 234/7B0/225; custom exterior GFX TBD.",
        ),
        (
            "cave-and-cliff-stairs",
            "Cave Mouth + 184/185 Cliff Stairs ($07)",
            0x07, 17, 13, 10, 8, "cliff-stairs",
            "DFB/E03 cave beside flush 184/185 stone staircase between cliffs & snow.",
        ),
        (
            "transition-04-05",
            "Natural $04->$05 Wood Bridge & Chasm",
            0x04, 20, 22, 12, 8, "transition",
            "Bridge A4B/A4A/A43 over 0A7 chasm anchored to 7B8/31A & 0CE/124 peak.",
        ),
    ],
    "dw-volcanic": [
        (
            "u-caldera-arch-lavafall",
            "U-Caldera Shrine, Arch & Lavafall ($44)",
            0x44, 0, 4, 13, 19, "caldera-hero",
            "E52/40F/E59..E64 shrine, 320/321/31B/31C crags, U-ridge E4A/E49/E57/E56, arches & fall.",
        ),
        (
            "rescue-cave-stepped-wall",
            "Stepped Basalt Rescue Cave $4F & Shore ($43)",
            0x43, 18, 8, 11, 10, "cave-and-shore",
            "L-stepped 440/443/445/446/448 wall, E41/E40 mouth, flat 432 ash & 4A4/4D0/4D9 bay.",
        ),
        (
            "protected-ent19-shrine",
            "Protected Ent $19 Moss Shrine ($46)",
            0x46, 10, 8, 13, 12, "protected-landmark",
            "Preserved 347/32B/332..306 overgrown courtyard + E3B/435/E33 south berm.",
        ),
        (
            "nw-basalt-bastion-6c",
            "Asymmetric NW Basalt Tower $6C ($45)",
            0x45, 2, 4, 11, 11, "bastion",
            "31B/31C jagged north ridge + sloped east cliff 43E/444/44A descending to lava.",
        ),
        (
            "volcanic-canyon-shores",
            "Dual Lavafall Canyon & Magma Vents ($47)",
            0x47, 14, 12, 12, 16, "shore-and-vents",
            "43D/E38/4D9/4EA stepped shores, 4A4 causeway, 410/413/417/418 & 412 vents.",
        ),
    ],
}

WALKABLE_TYPES = frozenset({0x00, 0x22, 0x48, 0x64, 0x65})


def parse_map_spec(spec: str, capacity: int = 192, sets_by_slug: dict[str, list[int]] | None = None) -> list[int]:
    """Parse hex list/ranges ('0x03-0x07,0x43') or an area-set slug into sorted unique map IDs."""
    text = spec.strip()
    if sets_by_slug and text in sets_by_slug:
        return list(sets_by_slug[text])

    out: set[int] = set()
    for part in text.split(","):
        tok = part.strip()
        if not tok:
            continue
        if "-" in tok:
            lo_s, hi_s = tok.split("-", 1)
            lo = int(lo_s.strip().lstrip("$"), 16)
            hi = int(hi_s.strip().lstrip("$"), 16)
            if lo > hi:
                raise ValueError(f"Invalid descending range: {tok}")
            for mid in range(lo, hi + 1):
                if not (0 <= mid < capacity):
                    raise ValueError(f"Map ID out of range 0x00..0x{capacity - 1:02X}: 0x{mid:02X}")
                out.add(mid)
        else:
            mid = int(tok.lstrip("$"), 16)
            if not (0 <= mid < capacity):
                raise ValueError(f"Map ID out of range 0x00..0x{capacity - 1:02X}: 0x{mid:02X}")
            out.add(mid)
    return sorted(out)


def is_tile_solid_for_contour(ctx: cos.OverworldContext, map_id: int, tile16_id: int) -> bool:
    """Return True if all 4 quadrants are non-walkable terrain for contour complexity checks."""
    return not any(t in WALKABLE_TYPES for t in ctx.tile16_quadrant_types(map_id, tile16_id))


def count_contour_turns(ctx: cos.OverworldContext, map_id: int) -> int:
    """Count 90-degree solid-vs-walkable corners (2x2 neighborhoods with 1 or 3 solid cells)."""
    grid = ctx.screen_grid(map_id)
    sol = [[is_tile_solid_for_contour(ctx, map_id, grid[y][x]) for x in range(32)] for y in range(32)]
    turns = 0
    for y in range(31):
        for x in range(31):
            cnt = int(sol[y][x]) + int(sol[y][x + 1]) + int(sol[y + 1][x]) + int(sol[y + 1][x + 1])
            if cnt in (1, 3):
                turns += 1
    return turns


def classify_area_sets(rom_bytes: bytes) -> dict[str, Any]:
    """Classify all maps (typically 192: $00-$BF) by (world, 8-sheet gfx, anim_sheet)."""
    cap, tables = ctp._native_table_addresses(rom_bytes)
    by_profile: dict[tuple[str, tuple[int, ...], int], list[int]] = defaultdict(list)
    map_profiles: dict[int, dict[str, Any]] = {}

    for m in range(cap):
        world = "LW" if m < 0x40 else ("DW" if m < 0x80 else "SW")
        gfx8 = tuple(rom_bytes[tables["gfx"] + m * 8 : tables["gfx"] + m * 8 + 8])
        anim = rom_bytes[tables["animated"] + m]
        area_gfx = rom_bytes[tables["area_gfx"] + m]
        pal = rom_bytes[tables["palette_set"] + m]
        mpal = rom_bytes[tables["main_palette"] + m]
        bg = struct.unpack_from("<H", rom_bytes, tables["bg_color"] + m * 2)[0]
        ov = struct.unpack_from("<H", rom_bytes, tables["overlay"] + m * 2)[0]
        prof_key = (world, gfx8, anim)
        by_profile[prof_key].append(m)
        map_profiles[m] = {
            "map": f"0x{m:02X}",
            "map_id": m,
            "world": world,
            "gfx8": [f"0x{b:02X}" for b in gfx8],
            "anim": f"0x{anim:02X}",
            "area_gfx": f"0x{area_gfx:02X}",
            "palette_set": f"0x{pal:02X}",
            "main_palette": f"0x{mpal:02X}",
            "bg_color": f"0x{bg:04X}",
            "overlay": f"0x{ov:04X}",
        }

    sets: dict[str, dict[str, Any]] = {}
    used_slugs: set[str] = set()
    map_to_slug: dict[int, str] = {}

    for prof_key, maps in sorted(by_profile.items(), key=lambda kv: (-len(kv[1]), kv[1][0])):
        world, gfx8, anim = prof_key
        slug = AREA_SET_BY_PROFILE.get(prof_key)
        if slug is None:
            if len(maps) == 1:
                slug = f"{world.lower()}-unique-{maps[0]:02x}"
            else:
                slug = f"{world.lower()}-set-{'-'.join(f'{m:02x}' for m in maps[:3])}"
        base_slug = slug
        suffix = 2
        while slug in used_slugs:
            slug = f"{base_slug}-{suffix}"
            suffix += 1
        used_slugs.add(slug)

        for m in maps:
            map_to_slug[m] = slug
            map_profiles[m]["slug"] = slug

        pals = sorted({map_profiles[m]["palette_set"] for m in maps})
        mpals = sorted({map_profiles[m]["main_palette"] for m in maps})
        ovs = sorted({map_profiles[m]["overlay"] for m in maps})
        bgs = sorted({map_profiles[m]["bg_color"] for m in maps})
        sets[slug] = {
            "slug": slug,
            "world": world,
            "gfx8": [f"0x{b:02X}" for b in gfx8],
            "anim": f"0x{anim:02X}",
            "maps": maps,
            "map_hexes": [f"0x{m:02X}" for m in maps],
            "map_count": len(maps),
            "palette_sets": pals,
            "main_palettes": mpals,
            "overlays": ovs,
            "bg_colors": bgs,
        }

    return {
        "capacity": cap,
        "set_count": len(sets),
        "sets": sets,
        "map_to_slug": map_to_slug,
        "map_profiles": map_profiles,
    }


def compute_screen_metrics(ctx: cos.OverworldContext, map_id: int) -> dict[str, Any]:
    """Compute tile counts, north backdrop coverage, and contour turn metrics for one screen."""
    grid = ctx.screen_grid(map_id)
    all_cnt: Counter[int] = Counter()
    north_cnt: Counter[int] = Counter()
    for y in range(32):
        for x in range(32):
            t = grid[y][x]
            all_cnt[t] += 1
            if y < 3:
                north_cnt[t] += 1

    # Identify atmospheric/backdrop tiles for rows y=0..2:
    # either explicit overlay reveal tiles (0x8F3) or non-walkable horizon tiles concentrated in y=0..2.
    north_tiles: set[int] = set()
    for t, nc in north_cnt.items():
        if t in OVERLAY_BACKDROP_TILES:
            north_tiles.add(t)
            continue
        tot = all_cnt[t]
        solid_all = is_tile_solid_for_contour(ctx, map_id, t)
        if solid_all and (nc / max(1, tot) >= 0.35 or nc >= 16):
            north_tiles.add(t)

    north_hits = sum(north_cnt[t] for t in north_tiles)
    return {
        "map_id": map_id,
        "map": f"0x{map_id:02X}",
        "distinct_tile16_count": len(all_cnt),
        "contour_turn_count": count_contour_turns(ctx, map_id),
        "north_backdrop_tiles": sorted(north_tiles),
        "north_backdrop_ratio": round(north_hits / 96.0, 4),
        "top_tiles": [[f"0x{t:03X}", c] for t, c in all_cnt.most_common(10)],
        "top_north_tiles": [[f"0x{t:03X}", c] for t, c in north_cnt.most_common(6)],
        "tile_counts": dict(all_cnt),
    }


def extract_area_set_kit(
    rom_bytes: bytes,
    ctx: cos.OverworldContext,
    classification: dict[str, Any],
    slug: str,
) -> dict[str, Any]:
    """Extract full Tile16 inventory, 4-way adjacencies, screen baselines, and stamps for slug."""
    if slug not in classification["sets"]:
        raise KeyError(f"Unknown area-set slug: {slug}")
    info = classification["sets"][slug]
    maps: list[int] = info["maps"]
    intentional_map = INTENTIONAL_ONLY_TILES.get(slug, {})

    total_counts: Counter[int] = Counter()
    north_counts: Counter[int] = Counter()
    rep_pos: dict[int, tuple[int, int, int]] = {}
    adjacencies: set[tuple[int, str, int]] = set()
    adj_counts: Counter[tuple[int, str, int]] = Counter()
    screen_metrics: dict[int, dict[str, Any]] = {}

    for m in maps:
        grid = ctx.screen_grid(m)
        screen_metrics[m] = compute_screen_metrics(ctx, m)
        for y in range(32):
            for x in range(32):
                t = grid[y][x]
                total_counts[t] += 1
                if y < 3:
                    north_counts[t] += 1
                if t not in rep_pos:
                    rep_pos[t] = (m, x, y)
                if y > 0:
                    pair_n = (t, "N", grid[y - 1][x])
                    adjacencies.add(pair_n)
                    adj_counts[pair_n] += 1
                if y < 31:
                    pair_s = (t, "S", grid[y + 1][x])
                    adjacencies.add(pair_s)
                    adj_counts[pair_s] += 1
                if x > 0:
                    pair_w = (t, "W", grid[y][x - 1])
                    adjacencies.add(pair_w)
                    adj_counts[pair_w] += 1
                if x < 31:
                    pair_e = (t, "E", grid[y][x + 1])
                    adjacencies.add(pair_e)
                    adj_counts[pair_e] += 1

    tile_inventory: dict[str, dict[str, Any]] = {}
    for tid, count in sorted(total_counts.items()):
        rm, rx, ry = rep_pos[tid]
        nc = north_counts[tid]
        q_classes = list(ctx.tile16_quadrant_classes(rm, tid))
        if tid in intentional_map:
            tier = "intentional_only"
        elif count <= 10:
            tier = "rare_signature"
        elif count <= 60:
            tier = "accent"
        else:
            tier = "common"

        if tid in intentional_map:
            role = "Rare/Intentional"
        elif tid in OVERLAY_BACKDROP_TILES or (all(q == "solid" for q in q_classes) and nc >= max(6, int(count * 0.35))):
            role = "North/Backdrop"
        elif all(q == "walkable" for q in q_classes):
            role = "Ground"
        elif all(q == "solid" for q in q_classes):
            role = "Cliffs/Walls"
        else:
            role = "Edges/Doors/Props"

        tile_inventory[f"0x{tid:03X}"] = {
            "tile16": f"0x{tid:03X}",
            "tile16_id": tid,
            "count": count,
            "north_count": nc,
            "tier": tier,
            "role": role,
            "quadrant_classes": q_classes,
            "sample_pos": {"map": f"0x{rm:02X}", "map_id": rm, "x": rx, "y": ry},
            "note": intentional_map.get(tid, ""),
        }

    stamps_out: list[dict[str, Any]] = []
    if slug in CURATED_STAMPS:
        for sid, title, m, x0, y0, w, h, role, note in CURATED_STAMPS[slug]:
            g = ctx.screen_grid(m)
            matrix = [[f"0x{g[y0 + dy][x0 + dx]:03X}" for dx in range(w)] for dy in range(h)]
            stamps_out.append({
                "id": sid,
                "title": title,
                "map": f"0x{m:02X}",
                "map_id": m,
                "x": x0,
                "y": y0,
                "w": w,
                "h": h,
                "role": role,
                "note": note,
                "matrix": matrix,
            })
    else:
        # Generic fallback: pick top non-dominant accent cluster bounding boxes per screen.
        for m in maps[:4]:
            g = ctx.screen_grid(m)
            mc = Counter(t for row in g for t in row)
            if not mc:
                continue
            dom = mc.most_common(1)[0][0]
            best_box = None
            best_unique = 0
            for y0 in range(0, 26, 4):
                for x0 in range(0, 25, 4):
                    w, h = 8, 6
                    sub = [g[y0 + dy][x0 + dx] for dy in range(h) for dx in range(w)]
                    uniq = len(set(sub) - {dom})
                    if uniq > best_unique:
                        best_unique = uniq
                        best_box = (x0, y0, w, h)
            if best_box is not None:
                x0, y0, w, h = best_box
                matrix = [[f"0x{g[y0 + dy][x0 + dx]:03X}" for dx in range(w)] for dy in range(h)]
                stamps_out.append({
                    "id": f"auto-{m:02x}-{x0}-{y0}",
                    "title": f"Authored Cluster (${m:02X} {x0},{y0})",
                    "map": f"0x{m:02X}",
                    "map_id": m,
                    "x": x0,
                    "y": y0,
                    "w": w,
                    "h": h,
                    "role": "authored-sample",
                    "note": "Highest-variety 8x6 cluster extracted directly from baseline screen.",
                    "matrix": matrix,
                })

    mean_distinct = round(sum(sm["distinct_tile16_count"] for sm in screen_metrics.values()) / max(1, len(maps)), 2)
    mean_turns = round(sum(sm["contour_turn_count"] for sm in screen_metrics.values()) / max(1, len(maps)), 2)

    return {
        "schema_version": SCHEMA_VERSION,
        "slug": slug,
        "area_set": info,
        "summary": {
            "distinct_tile16_total": len(tile_inventory),
            "mean_distinct_per_screen": mean_distinct,
            "mean_contour_turns_per_screen": mean_turns,
            "adjacency_pair_count": len(adjacencies),
            "intentional_only_tiles": [f"0x{t:03X}" for t in sorted(intentional_map)],
        },
        "screen_baselines": {f"0x{m:02X}": {k: v for k, v in sm.items() if k != "tile_counts"} for m, sm in screen_metrics.items()},
        "tile_inventory": tile_inventory,
        "stamps": stamps_out,
        "_adjacencies": adjacencies,
        "_adj_counts": adj_counts,
        "_screen_metrics_raw": screen_metrics,
    }


def _save_serializable_kit(kit: dict[str, Any], out_path: Path) -> None:
    """Write JSON-safe kit without private runtime sets."""
    clean = {k: v for k, v in kit.items() if not k.startswith("_")}
    clean["adjacencies"] = [
        [f"0x{a:03X}", d, f"0x{b:03X}", c]
        for (a, d, b), c in sorted(kit["_adj_counts"].items(), key=lambda kv: (-kv[1], kv[0]))
    ]
    out_path.write_text(json.dumps(clean, indent=2) + "\n", encoding="utf-8")


def render_kit_plates(
    rom_path: Path,
    ctx: cos.OverworldContext,
    kit: dict[str, Any],
    out_dir: Path,
    project_context: Path | None = None,
) -> tuple[Path, Path]:
    """Render pixel-accurate 2x Tile16 Atlas and Stamp Reference Plates via z3ed overworld-render."""
    slug = kit["slug"]
    maps: list[int] = kit["area_set"]["maps"]
    screen_imgs = orb.render_grid_screens(rom_path, ctx, [maps], cell_px=512, use_z3ed=True, project_context=project_context)

    font_title = orb._load_font(16)
    font_sub = orb._load_font(11)
    font_small = orb._load_font(10)

    # 1. Atlas plate: group tiles by semantic role, crop 16x16 from true z3ed render, scale 2x (32x32).
    role_order = ("North/Backdrop", "Ground", "Cliffs/Walls", "Edges/Doors/Props", "Rare/Intentional")
    by_role: dict[str, list[dict[str, Any]]] = {r: [] for r in role_order}
    for entry in kit["tile_inventory"].values():
        by_role.setdefault(entry["role"], []).append(entry)
    for r in by_role:
        by_role[r].sort(key=lambda e: (-e["count"], e["tile16_id"]))

    cols = 14
    cell_w, cell_h = 54, 52
    margin = 18
    header_h = 52
    section_gap = 28

    total_h = header_h + margin
    for r in role_order:
        items = by_role.get(r, [])
        if not items:
            continue
        rows = (len(items) + cols - 1) // cols
        total_h += section_gap + rows * cell_h + 10
    canvas_w = max(820, margin * 2 + cols * cell_w)
    atlas_im = Image.new("RGBA", (canvas_w, total_h + margin), (18, 22, 29, 255))
    draw = ImageDraw.Draw(atlas_im)

    draw.text((margin, 12), f"Area Set Tile16 Atlas: {slug} ({len(kit['tile_inventory'])} tiles across {len(maps)} maps)", fill=(238, 242, 248, 255), font=font_title)
    draw.text((margin, 33), f"GFX8={' '.join(kit['area_set']['gfx8'])} | anim={kit['area_set']['anim']} | Pals={','.join(kit['area_set']['palette_sets'])} | Green=walk Orange=solid Gold=intentional", fill=(162, 178, 198, 255), font=font_sub)

    cur_y = header_h + 8
    for r in role_order:
        items = by_role.get(r, [])
        if not items:
            continue
        draw.text((margin, cur_y), f"{r} ({len(items)})", fill=(250, 204, 80, 255), font=font_sub)
        cur_y += section_gap
        for idx, entry in enumerate(items):
            row_i, col_i = divmod(idx, cols)
            px = margin + col_i * cell_w
            py = cur_y + row_i * cell_h
            sm = entry["sample_pos"]["map_id"]
            sx, sy = entry["sample_pos"]["x"], entry["sample_pos"]["y"]
            tile_crop = screen_imgs[sm].crop((sx * 16, sy * 16, sx * 16 + 16, sy * 16 + 16)).resize((32, 32), Image.Resampling.NEAREST)
            atlas_im.paste(tile_crop, (px + 8, py))
            tier = entry["tier"]
            q_cls = entry["quadrant_classes"]
            if tier == "intentional_only":
                border_col = (245, 200, 66, 255)
            elif all(q == "walkable" for q in q_cls):
                border_col = (72, 210, 130, 255)
            elif all(q == "solid" for q in q_cls):
                border_col = (235, 138, 45, 255)
            else:
                border_col = (105, 165, 235, 255)
            draw.rectangle([px + 7, py - 1, px + 40, py + 32], outline=border_col, width=1)
            lbl_col = (250, 215, 100, 255) if tier == "intentional_only" else border_col
            draw.text((px + 6, py + 34), f"{entry['tile16'][2:]}x{entry['count']}", fill=lbl_col, font=font_small)
        rows = (len(items) + cols - 1) // cols
        cur_y += rows * cell_h + 10

    atlas_path = out_dir / f"{slug}_atlas.png"
    atlas_im.save(atlas_path)

    # 2. Stamps plate: pack 2x cropped authored stamps with captions cleanly into columns.
    stamps = kit["stamps"]
    stamp_panels: list[tuple[dict[str, Any], Image.Image]] = []
    for st in stamps:
        m = st["map_id"]
        x0, y0, w, h = st["x"], st["y"], st["w"], st["h"]
        crop = screen_imgs[m].crop((x0 * 16, y0 * 16, (x0 + w) * 16, (y0 + h) * 16))
        scaled = crop.resize((w * 32, h * 32), Image.Resampling.NEAREST)
        stamp_panels.append((st, scaled))

    col_count = 3 if len(stamp_panels) >= 5 else 2
    col_x = [margin]
    col_w = max(430, max((im.width for _, im in stamp_panels), default=320) + 32)
    for _ in range(1, col_count):
        col_x.append(col_x[-1] + col_w + 16)
    col_heights = [header_h + 10] * col_count
    placements: list[tuple[int, int, dict[str, Any], Image.Image]] = []
    for st, im in stamp_panels:
        c_idx = min(range(col_count), key=lambda i: col_heights[i])
        px = col_x[c_idx]
        py = col_heights[c_idx]
        placements.append((px, py, st, im))
        col_heights[c_idx] += im.height + 54

    plate_w = col_x[-1] + col_w + margin
    plate_h = max(col_heights) + margin
    stamps_im = Image.new("RGBA", (plate_w, plate_h), (18, 22, 29, 255))
    sdraw = ImageDraw.Draw(stamps_im)
    sdraw.text((margin, 12), f"Area Set Reference Stamps (2x Real ROM Render): {slug}", fill=(238, 242, 248, 255), font=font_title)
    sdraw.text((margin, 33), "Authoritative multi-tile assemblies extracted verbatim from Scawful's screens — reuse rather than generating rectangles.", fill=(162, 178, 198, 255), font=font_sub)

    for px, py, st, im in placements:
        title_txt = st["title"][:44] + f" [{st['role']}]"
        note_txt = f"{st['map']} ({st['x']},{st['y']}) {st['w']}x{st['h']} — {st['note']}"
        if len(note_txt) > 58:
            note_txt = note_txt[:55] + "..."
        sdraw.text((px, py), title_txt, fill=(250, 210, 90, 255), font=font_sub)
        sdraw.text((px, py + 15), note_txt, fill=(175, 190, 208, 255), font=font_small)
        stamps_im.paste(im, (px, py + 31))
        sdraw.rectangle([px - 1, py + 30, px + im.width, py + 31 + im.height], outline=(95, 120, 150, 255), width=1)

    stamps_path = out_dir / f"{slug}_stamps.png"
    stamps_im.save(stamps_path)
    return atlas_path, stamps_path


def _craft_defects_on_grid(grid: list[list[int]]) -> set[tuple[str, int, int, str]]:
    """Return {(code, x, y, detail)} for GBC multi-tile stamp splits, baked-BG
    polarity mismatches, stacked 1-row Minish bridges, and unclosed grass fills."""
    defects: set[tuple[str, int, int, str]] = set()
    h = len(grid)
    w = len(grid[0]) if h else 0

    def at(x: int, y: int) -> int:
        if 0 <= x < w and 0 <= y < h:
            return grid[y][x]
        return -1

    # 1. STAMP-SPLIT: 2x2 GBC tree (329/328 top, 330/331 bottom)
    tree_offsets = {
        0x329: (0, 0),
        0x328: (-1, 0),
        0x330: (0, -1),
        0x331: (-1, -1),
    }
    tree_expected = ((0, 0, 0x329), (1, 0, 0x328), (0, 1, 0x330), (1, 1, 0x331))
    checked_trees: set[tuple[int, int]] = set()
    for y in range(h):
        for x in range(w):
            t = grid[y][x]
            if t in tree_offsets:
                ox, oy = x + tree_offsets[t][0], y + tree_offsets[t][1]
                if (ox, oy) in checked_trees:
                    continue
                checked_trees.add((ox, oy))
                if not all(at(ox + dx, oy + dy) == exp for dx, dy, exp in tree_expected):
                    defects.add(("STAMP-SPLIT", ox, oy, "incomplete 2x2 tree (329/328/330/331)"))

    # 2. STAMP-SPLIT: 3x3 ancient stump (146/144, 141/142/143, 145)
    stump_offsets = {
        0x146: (0, 0),
        0x144: (-1, 0),
        0x141: (0, -1),
        0x142: (-1, -1),
        0x143: (-2, -1),
        0x145: (-1, -2),
    }
    stump_expected = (
        (0, 0, 0x146), (1, 0, 0x144),
        (0, 1, 0x141), (1, 1, 0x142), (2, 1, 0x143),
        (1, 2, 0x145),
    )
    checked_stumps: set[tuple[int, int]] = set()
    for y in range(h):
        for x in range(w):
            t = grid[y][x]
            if t in stump_offsets:
                ox, oy = x + stump_offsets[t][0], y + stump_offsets[t][1]
                if (ox, oy) in checked_stumps:
                    continue
                checked_stumps.add((ox, oy))
                if not all(at(ox + dx, oy + dy) == exp for dx, dy, exp in stump_expected):
                    defects.add(("STAMP-SPLIT", ox, oy, "incomplete 3x3 stump (146/144/141/142/143/145)"))

    # 3. STAMP-SPLIT: stacked 1-row Minish bridge (0x697 on 0x697)
    for y in range(h - 1):
        for x in range(w):
            if grid[y][x] == 0x697 and grid[y + 1][x] == 0x697:
                defects.add(("STAMP-SPLIT", x, y, "stacked 1-row Minish bridge (0x697 on 0x697)"))

    # 4. BG-MISMATCH: grass-backed pond/cliff top rim (6A1/620/621) on olive ground (0x307)
    grass_rims = {0x6A1, 0x620, 0x621}
    stump_tiles = set(stump_offsets.keys())
    light_grass = {0x172, 0x32B, 0x305, 0x341, 0x2FE, 0x347, 0x332, 0x340, 0x306}
    for y in range(h):
        for x in range(w):
            t = grid[y][x]
            if t in grass_rims and y > 0 and grid[y - 1][x] == 0x307:
                defects.add(("BG-MISMATCH", x, y, f"grass-backed rim 0x{t:03X} sits directly below olive ground 0x307"))
            if t in stump_tiles:
                for nx, ny in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
                    if at(nx, ny) in light_grass:
                        defects.add(("BG-MISMATCH", x, y, f"olive-backed stump 0x{t:03X} touches light-green grass 0x{at(nx, ny):03X}"))
                        break

    # 5. GRASS-UNCLOSED: light-green grass interior (0x172) directly abutting olive ground (0x307)
    for y in range(h):
        for x in range(w):
            if grid[y][x] == 0x172:
                for nx, ny in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
                    if at(nx, ny) == 0x307:
                        defects.add(("GRASS-UNCLOSED", x, y, "grass fill 0x172 touches olive ground 0x307 without border tile"))
                        break

    return defects


def audit_craft_integrity(
    base_grid: list[list[int]],
    after_grid: list[list[int]],
    map_id: int,
) -> list[dict[str, Any]]:
    """Return new craft-integrity ERROR findings introduced by editing map_id."""
    before = _craft_defects_on_grid(base_grid)
    after = _craft_defects_on_grid(after_grid)
    new_defects = sorted(after - before)
    findings: list[dict[str, Any]] = []
    for code, x, y, detail in new_defects:
        findings.append({
            "code": code,
            "severity": "ERROR",
            "map": f"0x{map_id:02X}",
            "tile": [x, y],
            "message": f"${map_id:02X}({x},{y}): {detail}",
        })
    return findings


def audit_against_kit(
    base_bytes: bytes,
    after_bytes: bytes,
    map_ids: list[int],
    *,
    area_slug: str | None = None,
    allow_rare: set[int] | None = None,
) -> dict[str, Any]:
    """Audit edited maps in after_bytes against base_bytes area-set baseline kit."""
    allow_rare = allow_rare or set()
    base_cls = classify_area_sets(base_bytes)
    base_ctx = cos.OverworldContext(base_bytes)
    after_ctx = cos.OverworldContext(after_bytes)

    if area_slug is None:
        slugs = {base_cls["map_to_slug"][m] for m in map_ids}
        if len(slugs) != 1:
            raise ValueError(f"Maps span multiple area sets {sorted(slugs)}; pass --set explicitly.")
        area_slug = next(iter(slugs))

    kit = extract_area_set_kit(base_bytes, base_ctx, base_cls, area_slug)
    allowed_adj: set[tuple[int, str, int]] = kit["_adjacencies"]
    intentional_tiles = INTENTIONAL_ONLY_TILES.get(area_slug, {})

    findings: list[dict[str, Any]] = []
    novel_agg: dict[tuple[int, str, int], list[tuple[int, int, int]]] = defaultdict(list)

    base_total_counts: Counter[int] = Counter()
    after_total_counts: Counter[int] = Counter()
    base_unique_all: set[int] = set()
    after_unique_all: set[int] = set()
    base_turns_sum = 0
    after_turns_sum = 0

    for m in map_ids:
        gb = base_ctx.screen_grid(m)
        ga = after_ctx.screen_grid(m)
        for y in range(32):
            for x in range(32):
                tb, ta = gb[y][x], ga[y][x]
                base_total_counts[tb] += 1
                after_total_counts[ta] += 1
                base_unique_all.add(tb)
                after_unique_all.add(ta)
                # Check ADJ-NOVEL on any cell touching an edited cell
                for d_ch, nx, ny in (("N", x, y - 1), ("S", x, y + 1), ("W", x - 1, y), ("E", x + 1, y)):
                    if not (0 <= nx < 32 and 0 <= ny < 32):
                        continue
                    if gb[y][x] == ga[y][x] and gb[ny][nx] == ga[ny][nx]:
                        continue
                    pair = (ta, d_ch, ga[ny][nx])
                    if pair not in allowed_adj:
                        novel_agg[pair].append((m, x, y))

        # North atmospheric backdrop check
        sm_b = kit["_screen_metrics_raw"].get(m) or compute_screen_metrics(base_ctx, m)
        north_tiles = set(sm_b["north_backdrop_tiles"])
        base_ratio = sm_b["north_backdrop_ratio"]
        after_north_hits = sum(1 for y in range(3) for x in range(32) if ga[y][x] in north_tiles)
        after_ratio = round(after_north_hits / 96.0, 4)
        if base_ratio >= 0.40 and after_ratio < base_ratio * 0.50:
            findings.append({
                "code": "BACKDROP-LOSS",
                "severity": "ERROR",
                "map": f"0x{m:02X}",
                "message": (
                    f"${m:02X} loses north atmospheric backdrop coverage "
                    f"({base_ratio * 100:.1f}% -> {after_ratio * 100:.1f}% across rows y=0..2; "
                    f"baseline backdrop tiles={[f'0x{t:03X}' for t in sorted(north_tiles)]})"
                ),
            })

        # Per-screen contour turn complexity
        tb_cnt = sm_b["contour_turn_count"]
        ta_cnt = count_contour_turns(after_ctx, m)
        base_turns_sum += tb_cnt
        after_turns_sum += ta_cnt
        if tb_cnt >= 20 and ta_cnt <= tb_cnt * 0.65:
            sev = "ERROR" if ta_cnt <= tb_cnt * 0.55 else "WARN"
            findings.append({
                "code": "SHAPE-DOWNGRADE",
                "severity": sev,
                "map": f"0x{m:02X}",
                "message": (
                    f"${m:02X} simplifies terrain contour turns by {(1 - ta_cnt / tb_cnt) * 100:.1f}% "
                    f"({tb_cnt} -> {ta_cnt} boundary corners; avoid boxy rectangles)"
                ),
            })

    # Emit grouped ADJ-NOVEL findings
    for (ta, d_ch, tb), locs in sorted(novel_agg.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        samples = [f"${m:02X}({x},{y})" for m, x, y in locs[:4]]
        findings.append({
            "code": "ADJ-NOVEL",
            "severity": "ERROR",
            "map": f"0x{locs[0][0]:02X}",
            "pair": [f"0x{ta:03X}", d_ch, f"0x{tb:03X}"],
            "count": len(locs),
            "message": (
                f"Novel ungrammatical tile pair 0x{ta:03X} --({d_ch})--> 0x{tb:03X} "
                f"x{len(locs)} (never occurs in baseline {area_slug}; e.g. {', '.join(samples)})"
            ),
        })

    # Emit structural craft integrity findings (STAMP-SPLIT, BG-MISMATCH, GRASS-UNCLOSED)
    for m in map_ids:
        gb = base_ctx.screen_grid(m)
        ga = after_ctx.screen_grid(m)
        findings.extend(audit_craft_integrity(gb, ga, m))

    # Emit RARE-SPAM findings
    for tid in sorted(set(base_total_counts) | set(after_total_counts)):
        if tid in allow_rare:
            continue
        bc = base_total_counts[tid]
        ac = after_total_counts[tid]
        if tid in intentional_tiles and ac >= max(bc * 2, bc + 6):
            findings.append({
                "code": "RARE-SPAM",
                "severity": "ERROR",
                "tile16": f"0x{tid:03X}",
                "message": (
                    f"Intentional-only tile 0x{tid:03X} ({intentional_tiles[tid]}) overused "
                    f"({bc} -> {ac} cells across edited maps; pass --allow-rare only if intentional)"
                ),
            })
        elif 0 < bc <= 10 and ac >= max(bc * 3, bc + 12):
            findings.append({
                "code": "RARE-SPAM",
                "severity": "WARN",
                "tile16": f"0x{tid:03X}",
                "message": f"Rare baseline tile 0x{tid:03X} surged ({bc} -> {ac} cells)",
            })

    # Aggregate vocabulary drop across edited maps
    if len(base_unique_all) > 0 and len(after_unique_all) <= len(base_unique_all) * 0.75:
        drop_pct = (1.0 - len(after_unique_all) / len(base_unique_all)) * 100.0
        findings.append({
            "code": "SHAPE-DOWNGRADE",
            "severity": "ERROR" if drop_pct >= 35.0 or (base_turns_sum > 0 and after_turns_sum <= base_turns_sum * 0.75) else "WARN",
            "map": ",".join(f"0x{m:02X}" for m in map_ids),
            "message": (
                f"Edited {area_slug} maps drop distinct Tile16 vocabulary by {drop_pct:.1f}% "
                f"({len(base_unique_all)} -> {len(after_unique_all)} unique Tile16s; contours {base_turns_sum} -> {after_turns_sum})"
            ),
        })

    err_cnt = sum(1 for f in findings if f["severity"] == "ERROR")
    warn_cnt = sum(1 for f in findings if f["severity"] == "WARN")
    return {
        "schema_version": SCHEMA_VERSION,
        "slug": area_slug,
        "maps": [f"0x{m:02X}" for m in map_ids],
        "summary": {
            "error_count": err_cnt,
            "warning_count": warn_cnt,
            "finding_count": len(findings),
            "base_distinct_tile16": len(base_unique_all),
            "after_distinct_tile16": len(after_unique_all),
            "base_contour_turns": base_turns_sum,
            "after_contour_turns": after_turns_sum,
            "novel_pair_kinds": len(novel_agg),
        },
        "findings": findings,
    }


def audit_kalyxo_snowpeak_cliffs(
    rom_bytes: bytes,
    map_ids: list[int] | None = None,
) -> dict[str, Any]:
    """Audit Light World Slot-1 0x3B (Kalyxo) and 0x2D (Snowpeak) maps for structural cliff defects."""
    ctx = cos.OverworldContext(rom_bytes)
    target_maps = map_ids if map_ids is not None else list(range(0x40))

    wall_all = KALYXO_CLIFF_ROLES["wall_face_all"]
    wall_brown = KALYXO_CLIFF_ROLES["wall_face_brown"]
    wall_snow = KALYXO_CLIFF_ROLES["wall_face_snow"]
    walkable = KALYXO_CLIFF_ROLES["walkable_ground"]

    scanned_maps: list[int] = []
    findings: list[dict[str, Any]] = []
    for m in target_maps:
        if not (0 <= m < 0x40):
            continue
        slots = sic.load_area_static_graphics(rom_bytes, m)
        if slots[1] not in (0x3B, 0x2D):
            continue
        scanned_maps.append(m)
        is_snow = 0x03 <= m <= 0x07
        group = "SNOWPEAK" if is_snow else "KALYXO"
        g = ctx.screen_grid(m)
        g_south = ctx.screen_grid(m + 8) if m + 8 < 0x40 else None

        for y in range(32):
            for x in range(32):
                t = g[y][x]
                s = g[y + 1][x] if y < 31 else (g_south[0][x] if g_south is not None else None)
                w = g[y][x - 1] if x > 0 else None
                e = g[y][x + 1] if x < 31 else None

                def emit(code: str, sev: str, msg: str) -> None:
                    findings.append({
                        "group": group,
                        "code": code,
                        "severity": sev,
                        "map": f"0x{m:02X}",
                        "map_id": m,
                        "x": x,
                        "y": y,
                        "tile16": f"0x{t:03X}",
                        "message": msg,
                    })

                if t == 0x0CE and s == 0x0D3:
                    emit(
                        "CLIFF-CAP-ORDER",
                        "ERROR",
                        f"${m:02X}({x},{y}): inverted 0CE above 0D3 vertical cap (place 0D3 step cap above 0CE)",
                    )
                if (not is_snow) and t in wall_snow:
                    emit(
                        "CLIFF-BIOME-LEAK",
                        "ERROR",
                        f"${m:02X}({x},{y}): Snowpeak cliff face 0x{t:03X} placed on Kalyxo 0x3B grass map",
                    )
                if t in wall_all and s in walkable:
                    where = f"across south seam to ${m + 8:02X}" if y == 31 else f"above walkable 0x{s:03X}"
                    emit(
                        "CLIFF-UNFOOTED-BOTTOM",
                        "ERROR",
                        f"${m:02X}({x},{y}): bare cliff wall 0x{t:03X} {where} (missing 0E3/0DB/7BF foot)",
                    )
                if (not is_snow) and t in walkable and (w in wall_brown or e in wall_brown):
                    bad = w if w in wall_brown else e
                    emit(
                        "CLIFF-SIDE-UNLIPPED",
                        "ERROR",
                        f"${m:02X}({x},{y}): walkable 0x{t:03X} abuts raw cliff face 0x{bad:03X} horizontally (missing 124/15B/53E/539 lip)",
                    )
                if t == 0x0D5 and w in walkable:
                    emit(
                        "CLIFF-EAST-LIP-MISSING-15B",
                        "WARN",
                        f"${m:02X}({x},{y}): 0D5 east cliff drop sits next to walkable 0x{w:03X} without 15B buffer rim",
                    )
                if t == 0x7B9 and w not in (0x31A, 0x7B8, 0x0CC, 0x7C1):
                    emit(
                        "CLIFF-CREST-UNPAIRED",
                        "WARN",
                        f"${m:02X}({x},{y}): 7B9 NE crest corner lacks paired west crest/wall (w=0x{w or 0:03X})",
                    )
                if t == 0x7B8 and e not in (0x31A, 0x7B9, 0x7B7):
                    emit(
                        "CLIFF-CREST-UNPAIRED",
                        "WARN",
                        f"${m:02X}({x},{y}): 7B8 NW crest corner lacks paired east crest/wall (e=0x{e or 0:03X})",
                    )
                if y == 31 and is_snow and g_south is not None and not (0x03 <= (m + 8) <= 0x07):
                    if t in wall_snow and g_south[0][x] in wall_brown:
                        emit(
                            "SEAM-SNOW-BROWN-SWITCH",
                            "INFO",
                            f"${m:02X}({x},31)->${m + 8:02X}({x},0): snow cliff 0x{t:03X} switches straight into brown 0x{g_south[0][x]:03X}",
                        )

    err_cnt = sum(1 for f in findings if f["severity"] == "ERROR")
    warn_cnt = sum(1 for f in findings if f["severity"] == "WARN")
    info_cnt = sum(1 for f in findings if f["severity"] == "INFO")
    return {
        "schema_version": SCHEMA_VERSION,
        "scanned_maps": [f"0x{m:02X}" for m in scanned_maps],
        "summary": {
            "scanned_map_count": len(scanned_maps),
            "error_count": err_cnt,
            "warning_count": warn_cnt,
            "info_count": info_cnt,
            "finding_count": len(findings),
        },
        "findings": findings,
    }


def _v_seam_diff(top_char: tuple[int, ...], bot_char: tuple[int, ...]) -> int:
    """Count mismatched 8px bottom-row vs top-row palette indices across a vertical Tile8 join."""
    return sum(top_char[56 + x] != bot_char[x] for x in range(8))


def _h_seam_diff(left_char: tuple[int, ...], right_char: tuple[int, ...]) -> int:
    """Count mismatched 8px right-col vs left-col palette indices across a horizontal Tile8 join."""
    return sum(left_char[y * 8 + 7] != right_char[y * 8] for y in range(8))


def audit_cliff_tile8_patterns(
    rom_bytes: bytes,
    map_ids: list[int] | None = None,
) -> dict[str, Any]:
    """Deep Tile8 pixel-level audit of Kalyxo (0x3B) and Snowpeak (0x2D) cliff strata."""
    ctx = cos.OverworldContext(rom_bytes)
    t16 = sic.decode_tile16_table(rom_bytes)
    sheets = sic.decode_sheet_chars(rom_bytes, [0x2D, 0x3B])
    s2d = sheets[0x2D]
    s3b = sheets[0x3B]

    target_maps = map_ids if map_ids is not None else list(range(0x40))
    scanned_maps: list[int] = []
    findings: list[dict[str, Any]] = []
    per_map_counts: dict[str, Counter[str]] = {}
    code_counts: Counter[str] = Counter()

    def _c(words: tuple[int, int, int, int]) -> list[int]:
        return [w & 0x3FF for w in words]

    # Measure empirical 8x8 border mismatches directly on ROM Tile8 sheets.
    seam_scores = {
        "kalyxo_0x3B": {
            "clean_0C9_above_158": _v_seam_diff(s3b[0x13], s3b[0x23]) + _v_seam_diff(s3b[0x14], s3b[0x24]),
            "clean_158_above_0C9": _v_seam_diff(s3b[0x25], s3b[0x03]) + _v_seam_diff(s3b[0x26], s3b[0x04]),
            "clean_0C9_above_0E3": _v_seam_diff(s3b[0x13], s3b[0x23]) + _v_seam_diff(s3b[0x14], s3b[0x24]),
            "bad_0C9_above_0C9": _v_seam_diff(s3b[0x13], s3b[0x03]) + _v_seam_diff(s3b[0x14], s3b[0x04]),
            "bad_158_above_0E3": _v_seam_diff(s3b[0x25], s3b[0x23]) + _v_seam_diff(s3b[0x26], s3b[0x24]),
        },
        "snowpeak_0x2D": {
            "clean_R01_above_R23": _v_seam_diff(s2d[0x03], s2d[0x13]) + _v_seam_diff(s2d[0x04], s2d[0x14]),
            "clean_R23_above_R01": _v_seam_diff(s2d[0x23], s2d[0x00]) + _v_seam_diff(s2d[0x24], s2d[0x01]),
            "internal_7C2_broken_BL": _v_seam_diff(s2d[0x13], s2d[0x03]) + _v_seam_diff(s2d[0x14], s2d[0x24]),
            "internal_7C3_scrambled": _v_seam_diff(s2d[0x14], s2d[0x03]) + _v_seam_diff(s2d[0x03], s2d[0x04]),
            "internal_clean_PW_R23": _v_seam_diff(s2d[0x13], s2d[0x23]) + _v_seam_diff(s2d[0x14], s2d[0x24]),
        },
    }

    tile16_checks: list[dict[str, Any]] = []
    has_7c2_bug = False
    has_7c3_bug = False
    has_cave_mix = False
    if len(t16) > 0xDFC:
        c7c2 = _c(t16[0x7C2])
        if c7c2 == [0x053, 0x054, 0x043, 0x064]:
            has_7c2_bug = True
            tile16_checks.append({
                "code": "SNOW-T16-7C2-BL",
                "severity": "ERROR",
                "tile16": "0x7C2",
                "quadrants": [f"0x{x:03X}" for x in c7c2],
                "expected": ["0x053", "0x054", "0x063", "0x064"],
                "message": "0x7C2 BL quadrant uses 0x043 instead of 0x063 (sheet 0x2D Row 3 Left; internal V-seam diff 7/16 vs 4/16)",
            })
        c7c3 = _c(t16[0x7C3])
        if c7c3 == [0x054, 0x043, 0x043, 0x044]:
            has_7c3_bug = True
            tile16_checks.append({
                "code": "SNOW-T16-7C3-SCRAMBLED",
                "severity": "ERROR",
                "tile16": "0x7C3",
                "quadrants": [f"0x{x:03X}" for x in c7c3],
                "expected": ["0x063", "0x064", "0x040", "0x041"],
                "message": "0x7C3 quadrants [054,043/043,044] scramble Row 2 Right & Row 1 Left diagonally (internal V-seam diff 13/16)",
            })
        cdfb = _c(t16[0xDFB])
        cdfc = _c(t16[0xDFC])
        if cdfb[:2] != cdfc[:2]:
            has_cave_mix = True
            tile16_checks.append({
                "code": "SNOW-CAVE-HEADER-MIX",
                "severity": "WARN",
                "tile16": "0xDFB/0xDFC",
                "quadrants": [f"0x{x:03X}" for x in cdfb[:2] + cdfc[:2]],
                "expected": ["0x043", "0x044", "0x043", "0x044"],
                "message": "Cave top pair 0xDFB uses different upper rock chars than adjacent 0xDFC",
            })

    for m in target_maps:
        if not (0 <= m < 0x40):
            continue
        slots = sic.load_area_static_graphics(rom_bytes, m)
        if slots[1] not in (0x3B, 0x2D):
            continue
        scanned_maps.append(m)
        is_snow = 0x03 <= m <= 0x07
        m_key = f"0x{m:02X}"
        mc: Counter[str] = Counter()
        per_map_counts[m_key] = mc
        g = ctx.screen_grid(m)

        def emit(code: str, sev: str, x: int, y: int, t: int, msg: str) -> None:
            mc[code] += 1
            code_counts[code] += 1
            findings.append({
                "group": "SNOWPEAK" if is_snow else "KALYXO",
                "code": code,
                "severity": sev,
                "map": m_key,
                "map_id": m,
                "x": x,
                "y": y,
                "tile16": f"0x{t:03X}",
                "message": msg,
            })

        for y in range(32):
            for x in range(32):
                t = g[y][x]
                s = g[y + 1][x] if y < 31 else None
                e = g[y][x + 1] if x < 31 else None

                if not is_snow:
                    if t == 0x0C9 and s == 0x0C9:
                        emit("STRATA-REPEAT-0C9", "WARN", x, y, t, f"${m:02X}({x},{y}): 0x0C9 stacked above 0x0C9 (skips 0x158 Rows 2-3; seam diff {seam_scores['kalyxo_0x3B']['bad_0C9_above_0C9']}/16 vs 5/16)")
                    if t == 0x158 and s == 0x158:
                        emit("STRATA-REPEAT-158", "WARN", x, y, t, f"${m:02X}({x},{y}): 0x158 stacked above 0x158 (skips 0x0C9 Rows 0-1)")
                    if t == 0x158 and s in (0x0E3, 0x0DB):
                        emit("STRATA-FOOT-PHASE", "WARN", x, y, t, f"${m:02X}({x},{y}): 0x158 (Row 3) directly above foot 0x{s:03X} (Foot Row 2; seam diff {seam_scores['kalyxo_0x3B']['bad_158_above_0E3']}/16 vs 5/16)")
                    if (t == 0x0C9 and e == 0x158) or (t == 0x158 and e == 0x0C9):
                        emit("STRATA-H-MISMATCH", "INFO", x, y, t, f"${m:02X}({x},{y}): horizontal strata shift 0x{t:03X}|0x{e:03X} across column boundary")
                else:
                    if t == 0x7C3 and has_7c3_bug:
                        emit("SNOW-WALL-0X7C3", "WARN", x, y, t, f"${m:02X}({x},{y}): scrambled 0x7C3 tile ([054,043/043,044]) on Snowpeak wall")
                    elif t == 0x7C2 and has_7c2_bug:
                        emit("SNOW-WALL-0X7C2", "INFO", x, y, t, f"${m:02X}({x},{y}): broken-BL 0x7C2 tile ([053,054/043,064]) on Snowpeak wall")
                    if t == 0xDFB and e == 0xDFC and has_cave_mix:
                        emit("SNOW-CAVE-HEADER-MIX", "WARN", x, y, t, f"${m:02X}({x},{y}): cave top 0xDFB|0xDFC mixes PW Row 1 beside PW Row 2")
                    if t in (0x7CA, 0x7C2, 0x7C3, 0x0C9) and s == t:
                        emit("SNOW-STRATA-NONALT", "INFO", x, y, t, f"${m:02X}({x},{y}): Snowpeak cliff 0x{t:03X} repeated vertically without alternating")

    top_maps = [
        {"map": m_hex, "total": sum(cnt.values()), "by_code": dict(sorted(cnt.items()))}
        for m_hex, cnt in sorted(per_map_counts.items(), key=lambda kv: (-sum(kv[1].values()), kv[0]))
        if sum(cnt.values()) > 0
    ]

    return {
        "schema_version": SCHEMA_VERSION,
        "scanned_maps": [f"0x{m:02X}" for m in scanned_maps],
        "summary": {
            "scanned_map_count": len(scanned_maps),
            "tile16_internal_check_count": len(tile16_checks),
            "finding_count": len(findings),
            "by_code": dict(sorted(code_counts.items())),
        },
        "seam_scores": seam_scores,
        "tile16_internal_checks": tile16_checks,
        "top_maps": top_maps,
        "findings": findings,
    }


def _cmd_census(args: argparse.Namespace) -> int:
    rom_path = Path(args.rom)
    rom_bytes = rom_path.read_bytes()
    cls = classify_area_sets(rom_bytes)
    ctx = cos.OverworldContext(rom_bytes)

    enriched_sets = []
    for slug, info in sorted(cls["sets"].items(), key=lambda kv: (kv[1]["world"], -kv[1]["map_count"], kv[1]["maps"][0])):
        kit = extract_area_set_kit(rom_bytes, ctx, cls, slug)
        entry = {
            **info,
            "distinct_tile16_total": kit["summary"]["distinct_tile16_total"],
            "mean_distinct_per_screen": kit["summary"]["mean_distinct_per_screen"],
            "mean_contour_turns_per_screen": kit["summary"]["mean_contour_turns_per_screen"],
            "north_backdrop_samples": {
                m_hex: sm["north_backdrop_ratio"]
                for m_hex, sm in kit["screen_baselines"].items()
                if sm["north_backdrop_ratio"] >= 0.35
            },
        }
        enriched_sets.append(entry)

    out_payload = {
        "schema_version": SCHEMA_VERSION,
        "rom": str(rom_path),
        "rom_sha256": hashlib.sha256(rom_bytes).hexdigest(),
        "capacity": cls["capacity"],
        "set_count": cls["set_count"],
        "sets": enriched_sets,
    }
    if args.out_json:
        Path(args.out_json).write_text(json.dumps(out_payload, indent=2) + "\n", encoding="utf-8")

    if args.format == "json":
        print(json.dumps(out_payload, indent=2))
    else:
        print(f"Area Set Census: {cls['capacity']} maps -> {cls['set_count']} area sets")
        for s in enriched_sets:
            maps_s = ",".join(s["map_hexes"][:8]) + (f"...(+{s['map_count'] - 8})" if s["map_count"] > 8 else "")
            print(
                f"  {s['slug']:24s} {s['world']} maps({s['map_count']:2d})={maps_s:32s} "
                f"uniq={s['distinct_tile16_total']:3d} turns/scr={s['mean_contour_turns_per_screen']:5.1f} "
                f"gfx=[{' '.join(x[2:] for x in s['gfx8'])}] anim={s['anim']}"
            )
    return 0


def _cmd_extract(args: argparse.Namespace) -> int:
    rom_path = Path(args.rom)
    rom_bytes = rom_path.read_bytes()
    cls = classify_area_sets(rom_bytes)
    ctx = cos.OverworldContext(rom_bytes)
    kit = extract_area_set_kit(rom_bytes, ctx, cls, args.set)

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    kit_json = out_dir / f"{args.set}_kit.json"
    _save_serializable_kit(kit, kit_json)
    print(f"Wrote {kit_json} ({kit['summary']['distinct_tile16_total']} tiles, {kit['summary']['adjacency_pair_count']} legal pairs, {len(kit['stamps'])} stamps)")

    if args.render_plates:
        atlas_p, stamps_p = render_kit_plates(rom_path, ctx, kit, out_dir, args.project_context)
        print(f"Rendered {atlas_p} and {stamps_p}")
    return 0


def _cmd_audit(args: argparse.Namespace) -> int:
    base_bytes = Path(args.baseline).read_bytes()
    after_bytes = Path(args.rom).read_bytes()
    base_cls = classify_area_sets(base_bytes)
    map_ids = parse_map_spec(args.maps, capacity=base_cls["capacity"], sets_by_slug={k: v["maps"] for k, v in base_cls["sets"].items()})
    allow_rare = {int(t.strip().lstrip("$"), 16) for t in args.allow_rare.split(",") if t.strip()} if args.allow_rare else set()

    report = audit_against_kit(base_bytes, after_bytes, map_ids, area_slug=args.set, allow_rare=allow_rare)
    if args.format == "json":
        print(json.dumps(report, indent=2))
    else:
        s = report["summary"]
        print(
            f"[area-set-audit] {report['slug']} ({', '.join(report['maps'])}) | "
            f"errors={s['error_count']} warnings={s['warning_count']} | "
            f"distinct={s['base_distinct_tile16']}->{s['after_distinct_tile16']} | "
            f"contours={s['base_contour_turns']}->{s['after_contour_turns']} | "
            f"novel_pairs={s['novel_pair_kinds']}"
        )
        for f in report["findings"][:30]:
            print(f"  [{f['severity']:5s}] {f['code']:14s}: {f['message']}")
        if len(report["findings"]) > 30:
            print(f"  ... ({len(report['findings']) - 30} more findings omitted in text mode)")
    if s_err := report["summary"]["error_count"]:
        return 1
    if args.strict and report["summary"]["warning_count"] > 0:
        return 1
    return 0


def _cmd_cliff_audit(args: argparse.Namespace) -> int:
    rom_bytes = Path(args.rom).read_bytes()
    cls = classify_area_sets(rom_bytes)
    map_ids: list[int] | None = None
    if args.maps:
        map_ids = parse_map_spec(
            args.maps,
            capacity=cls["capacity"],
            sets_by_slug={k: v["maps"] for k, v in cls["sets"].items()},
        )
    report = audit_kalyxo_snowpeak_cliffs(rom_bytes, map_ids=map_ids)
    if args.format == "json":
        print(json.dumps(report, indent=2))
    else:
        s = report["summary"]
        print(
            f"[lw-cliff-audit] scanned={s['scanned_map_count']} maps | "
            f"errors={s['error_count']} warnings={s['warning_count']} info={s['info_count']}"
        )
        for f in report["findings"]:
            print(f"  [{f['severity']:5s}] [{f['group']:8s}] {f['code']:26s}: {f['message']}")
    if args.fail_on_error and report["summary"]["error_count"] > 0:
        return 1
    if args.strict and (report["summary"]["error_count"] > 0 or report["summary"]["warning_count"] > 0):
        return 1
    return 0


def _cmd_tile8_cliff_audit(args: argparse.Namespace) -> int:
    rom_bytes = Path(args.rom).read_bytes()
    cls = classify_area_sets(rom_bytes)
    map_ids: list[int] | None = None
    if args.maps:
        map_ids = parse_map_spec(
            args.maps,
            capacity=cls["capacity"],
            sets_by_slug={k: v["maps"] for k, v in cls["sets"].items()},
        )
    report = audit_cliff_tile8_patterns(rom_bytes, map_ids=map_ids)
    if args.format == "json":
        print(json.dumps(report, indent=2))
    else:
        s = report["summary"]
        print(
            f"[tile8-cliff-audit] scanned={s['scanned_map_count']} maps | "
            f"tile16_checks={s['tile16_internal_check_count']} findings={s['finding_count']}"
        )
        for chk in report["tile16_internal_checks"]:
            print(f"  [{chk['severity']:5s}] {chk['code']:22s}: {chk['message']}")
        for code, cnt in sorted(s["by_code"].items()):
            print(f"  [MAP  ] {code:22s}: x{cnt}")
        if report["top_maps"]:
            top_s = ", ".join(f"{e['map']}({e['total']})" for e in report["top_maps"][:8])
            print(f"  top_maps: {top_s}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Per-area-set Overworld Kit extractor & design auditor (read-only).")
    sub = p.add_subparsers(dest="cmd", required=True)

    pc = sub.add_parser("census", help="Classify all 192 maps into area sets and summarize baselines.")
    pc.add_argument("--rom", required=True)
    pc.add_argument("--out-json")
    pc.add_argument("--format", choices=("text", "json"), default="text")
    pc.set_defaults(func=_cmd_census)

    pe = sub.add_parser("extract", help="Extract Tile16 kit, adjacencies, stamps & visual plates for one area set.")
    pe.add_argument("--rom", required=True)
    pe.add_argument("--set", required=True)
    pe.add_argument("--out-dir", required=True)
    pe.add_argument("--project-context", type=Path, help="Descriptor matched to a scratch Oracle ROM")
    pe.add_argument("--render-plates", action="store_true")
    pe.set_defaults(func=_cmd_extract)

    pa = sub.add_parser("audit", help="Audit modified maps against their baseline area-set kit.")
    pa.add_argument("--baseline", required=True)
    pa.add_argument("--rom", required=True)
    pa.add_argument("--maps", required=True, help="Hex map list/range ('0x03-0x07') or area-set slug.")
    pa.add_argument("--set", help="Explicit area-set slug if --maps spans sets.")
    pa.add_argument("--allow-rare", default="", help="Comma-separated hex Tile16 IDs intentionally permitted.")
    pa.add_argument("--strict", action="store_true")
    pa.add_argument("--format", choices=("text", "json"), default="text")
    pa.set_defaults(func=_cmd_audit)

    pca = sub.add_parser("cliff-audit", help="Audit Kalyxo (0x3B) and Snowpeak (0x2D) Light World cliffs for structural errors.")
    pca.add_argument("--rom", required=True)
    pca.add_argument("--maps", default="", help="Optional hex map list/range or area-set slug (defaults to all LW $00-$3F).")
    pca.add_argument("--fail-on-error", action="store_true")
    pca.add_argument("--strict", action="store_true")
    pca.add_argument("--format", choices=("text", "json"), default="text")
    pca.set_defaults(func=_cmd_cliff_audit)

    pt8 = sub.add_parser("tile8-cliff-audit", help="Deep Tile8 pixel-level cliff strata & quadrant audit (0x3B vs 0x2D).")
    pt8.add_argument("--rom", required=True)
    pt8.add_argument("--maps", default="", help="Optional hex map list/range or area-set slug (defaults to all LW $00-$3F).")
    pt8.add_argument("--format", choices=("text", "json"), default="text")
    pt8.set_defaults(func=_cmd_tile8_cliff_audit)
    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())

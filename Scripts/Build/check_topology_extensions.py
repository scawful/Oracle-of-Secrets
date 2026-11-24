#!/usr/bin/env python3
"""Modular Oracle of Secrets overworld topology checks: doorways, bottlenecks, mosaic seams."""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import deque
from pathlib import Path
from typing import Any

_BUILD_DIR = Path(__file__).resolve().parent
_SCRIPTS_DIR = _BUILD_DIR.parent
for _p in (_BUILD_DIR, _SCRIPTS_DIR / "Tools", _SCRIPTS_DIR / "Overworld"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from check_overworld_seams import (  # type: ignore
    classify_tiletype,
    enumerate_active_seams,
)
from check_ow_grammar import GrammarContext  # type: ignore
from scene_intent_common import load_rom_bytes  # type: ignore

# Bidirectional walkable land/door/warp TileTypes for 8x8 quadrant BFS
WALKABLE_QUADRANT_TTS = {0x00, 0x20, 0x2A, 0x40, 0x42, 0x4B, 0x65}

# Explicit area+cell or tile special doorway handlers in Overworld/entrances.asm
SPECIAL_ENTRANCE_RULES: list[dict[str, Any]] = [
    {
        "name": "wayward_tavern_back_door",
        "map_id": 0x23,
        "cells": {0x11DA, 0x11DC, 0x115A, 0x115C},
        "source": "Overworld/entrances.asm:232-251",
    },
    {
        "name": "sky_87_stone_arch",
        "map_id": 0x87,
        "cells": {0x071E},
        "east_bl_br": (0x01AD, 0x01AE),
        "source": "Overworld/entrances.asm:260-268",
    },
    {
        "name": "crenel_36_west_cliff_cave",
        "map_id": 0x36,
        "cells": {0x0E04, 0x0E06},
        "tile16s": {0x04F6, 0x04FF},
        "source": "Overworld/entrances.asm:286-295",
    },
    {
        "name": "shrine_of_power_arch_and_mid",
        "map_id": 0xB0,
        "cells": {0x0AAA, 0x0AAC, 0x0FF6, 0x0FF7, 0x0FF8},
        "east_bl_br_set": {(0x00EA, 0x00E9), (0x00CB, 0x00CB)},
        "source": "Overworld/entrances.asm:303-319",
    },
    {
        "name": "d4_zora_entrance_alcove",
        "map_id": 0x1E,
        "cells": {0x0164, 0x0166},
        "source": "Overworld/entrances.asm:323-326",
    },
    {
        "name": "dw_70_recessed_caves",
        "map_id": 0x70,
        "east_bl_br": (0x0154, 0x0155),
        "source": "Overworld/entrances.asm:330-334",
    },
    {
        "name": "sw_80_old_maku_mouth",
        "map_id": 0x80,
        "cells": {0x058E, 0x0590},
        "east_bl_br": (0x014B, 0x015A),
        "source": "Overworld/entrances.asm:340-350",
    },
    {
        "name": "docks_30_boat_hatch",
        "map_id": 0x30,
        "cells": {0x0BD6, 0x0BD8, 0x0956, 0x0958},
        "source": "Overworld/entrances.asm:354-371",
    },
    {
        "name": "glacia_06_citadel_arch",
        "map_id": 0x06,
        "cells": {0x0714},
        "tile16s": {0x0DAC},
        "east_bl_br": (0x00FE, 0x00C1),
        "source": "Overworld/entrances.asm:359-365",
    },
]


def _parse_dw_section(text: str, start_lbl: str, end_lbl: str) -> list[int]:
    m = re.search(rf"{re.escape(start_lbl)}\s*:(.*?){re.escape(end_lbl)}", text, re.DOTALL)
    if not m:
        raise ValueError(f"Could not find dw section {start_lbl}..{end_lbl}")
    vals: list[int] = []
    for line in m.group(1).splitlines():
        code = line.split(";", 1)[0].strip()
        if code.startswith("dw "):
            for tok in code[3:].split(","):
                tok = tok.strip()
                if tok.startswith("$"):
                    vals.append(int(tok[1:], 16))
    return vals


def parse_entrance_door_tables(root: Path) -> dict[str, Any]:
    """Parse ValidDoorTypesExpanded & OverworldDoorStyles from Overworld/entrances.asm."""
    ent_path = root / "Overworld/entrances.asm"
    text = ent_path.read_text(encoding="utf-8", errors="replace")
    styles = _parse_dw_section(text, "OverworldDoorStyles", "OverworldDoorStyles_end")
    closed_style_tiles: set[int] = set()
    open_style_tiles: set[int] = set()
    for i in range(0, len(styles), 4):
        closed_style_tiles.update((styles[i], styles[i + 1]))
        open_style_tiles.update((styles[i + 2], styles[i + 3]))
    low = _parse_dw_section(text, "ValidDoorTypesExpanded_low", "ValidDoorTypesExpanded_high")
    high = _parse_dw_section(text, "ValidDoorTypesExpanded_high", "ValidDoorTypesExpanded_end")
    valid_pairs = list(zip(low, high))
    return {
        "closed_style_tiles": closed_style_tiles,
        "open_style_tiles": open_style_tiles,
        "valid_bl_br_pairs": set(valid_pairs),
        "valid_pair_count": len(valid_pairs),
    }


def _match_special_entrance(
    e: dict[str, Any],
    cell_tid: int,
    east_bl_br: tuple[int, int] | None,
) -> tuple[str | None, str | None]:
    mid = e["map_id"]
    tcell = e["tile_cell"]
    for rule in SPECIAL_ENTRANCE_RULES:
        if rule["map_id"] != mid:
            continue
        if "cells" in rule and tcell in rule["cells"]:
            if "tile16s" in rule and cell_tid not in rule["tile16s"]:
                continue
            return rule["name"], rule["source"]
        if "east_bl_br" in rule and east_bl_br == rule["east_bl_br"]:
            return rule["name"], rule["source"]
        if "east_bl_br_set" in rule and east_bl_br in rule["east_bl_br_set"]:
            return rule["name"], rule["source"]

    # Hardcoded Shrine of Courage $A6 rule (expected jamb at $FA5 vs legacy cell)
    if mid == 0xA6 and tcell in (0x036C, 0x046A, 0x046C):
        if east_bl_br == (0x00F8, 0x00F9):
            return "shrine_of_courage_arch", "Overworld/entrances.asm:274-281"
        return "shrine_of_courage_jamb_mismatch", "Overworld/entrances.asm:274-281"
    return None, None


def run_doorway_scanner(ctx: GrammarContext, root: Path) -> dict[str, Any]:
    """Audit every overworld entrance target cell against Overworld/entrances.asm doorway patterns."""
    tables = parse_entrance_door_tables(root)
    valid_pairs: set[tuple[int, int]] = tables["valid_bl_br_pairs"]
    closed_styles: set[int] = tables["closed_style_tiles"]

    ents = ctx.read_entrances()
    matched = 0
    special_matched = 0
    findings: list[dict[str, Any]] = []

    for e in ents:
        _, _, grid = ctx.area_grid(e["parent_id"])
        h, w = len(grid), len(grid[0])
        x, y = e["local_tile_x"], e["local_tile_y"]
        mid = e["map_id"]

        table_hits: list[str] = []
        cell_tid = grid[y][x] if (0 <= y < h and 0 <= x < w) else -1
        east_bl_br: tuple[int, int] | None = None
        cell_tts: list[str] = []

        for label, cx, cy in (("cell", x, y), ("east", x + 1, y), ("south", x, y + 1)):
            if not (0 <= cy < h and 0 <= cx < w):
                continue
            tid = grid[cy][cx]
            words = ctx.tile16_words(mid, tid)
            bl, br = words[2] & 0x1FF, words[3] & 0x1FF
            if label == "east":
                east_bl_br = (bl, br)
            if label == "cell":
                cell_tts = [f"0x{t:02X}" for t in ctx.tile16_quadrant_types(mid, tid)]
            if (bl, br) in valid_pairs:
                table_hits.append(f"{label}:ValidDoorPair(0x{bl:03X},0x{br:03X})")
            if tid in closed_styles:
                table_hits.append(f"{label}:ClosedDoorStyle(0x{tid:04X})")
            if (words[1] & 0x41FF) in (0x00E9, 0x0149, 0x0169):
                table_hits.append(f"{label}:TRDoor(0x{words[1] & 0x41FF:04X})")
            if (words[0] & 0x41FF) in (0x40E9, 0x4149, 0x4169):
                table_hits.append(f"{label}:TLDoor(0x{words[0] & 0x41FF:04X})")

        if table_hits:
            matched += 1
            continue

        rule_name, rule_src = _match_special_entrance(e, cell_tid, east_bl_br)
        if rule_name and rule_name != "shrine_of_courage_jamb_mismatch":
            special_matched += 1
            continue

        # Flag genuine unmatched or mismatched doorway target cells
        code = "DOORWAY_JAMB_MISMATCH" if rule_name == "shrine_of_courage_jamb_mismatch" else "UNRECOGNIZED_DOORWAY_PATTERN"
        if mid == 0x36 and cell_tid in (0x04F6, 0x04FF):
            msg = (
                f"map 0x36 cell 0x{e['tile_cell']:04X} (ent 0x{e['entrance_id']:02X} -> room 0x{e['room_id']:03X}) "
                f"uses crimson cave tile 0x{cell_tid:04X}, which Overworld/entrances.asm hardcodes only for cell 0x0E04/0x0E06"
            )
        elif rule_name == "shrine_of_courage_jamb_mismatch":
            msg = (
                f"map 0xA6 cell 0x{e['tile_cell']:04X} (ent 0x{e['entrance_id']:02X}) east jamb words "
                f"{[f'0x{v:03X}' for v in east_bl_br] if east_bl_br else None} do not match expected (0x00F8, 0x00F9)"
            )
        else:
            msg = (
                f"ow_idx=0x{e['ow_ent_index']:02X} ent=0x{e['entrance_id']:02X} room=0x{e['room_id']:03X} "
                f"map=0x{mid:02X} ({x},{y}) cell=0x{e['tile_cell']:04X} tile16=0x{cell_tid:04X} tt={cell_tts} "
                f"does not match ValidDoorTypesExpanded, OverworldDoorStyles, or special handlers"
            )
        findings.append(
            {
                "severity": "warning",
                "code": code,
                "message": msg,
                "detail": {
                    "ow_ent_index": f"0x{e['ow_ent_index']:02X}",
                    "entrance_id": f"0x{e['entrance_id']:02X}",
                    "room_id": f"0x{e['room_id']:03X}",
                    "map_id": f"0x{mid:02X}",
                    "tile_cell": f"0x{e['tile_cell']:04X}",
                    "local_xy": [x, y],
                    "cell_tile16": f"0x{cell_tid:04X}",
                    "cell_tts": cell_tts,
                    "east_bl_br": [f"0x{v:03X}" for v in east_bl_br] if east_bl_br else None,
                    "rule_source": rule_src,
                },
            }
        )

    return {
        "total_entrances": len(ents),
        "table_matched": matched,
        "special_handler_matched": special_matched,
        "valid_pair_count": tables["valid_pair_count"],
        "closed_style_count": len(closed_styles),
        "finding_count": len(findings),
        "findings": findings,
    }


def _submap_for_coord(parent_id: int, grid_dim: int, tx: int, ty: int) -> int:
    if grid_dim == 64:
        return parent_id + (1 if tx >= 32 else 0) + (8 if ty >= 32 else 0)
    return parent_id


def run_bottleneck_quadrants(ctx: GrammarContext, radius: int = 6) -> dict[str, Any]:
    """Detect single-8x8-quadrant pinched chokepoints near exit landing routes."""
    exits = ctx.read_exits()
    findings: list[dict[str, Any]] = []

    for ex in exits:
        m_parent = ex["parent_id"]
        fx, fy = ex["foot_tile_x"], ex["foot_tile_y"]
        _, _, g = ctx.area_grid(m_parent)
        h, w = len(g), len(g[0])

        xmin, xmax = max(0, fx - radius), min(w - 1, fx + radius)
        ymin, ymax = max(0, fy - radius), min(h - 1, fy + radius)
        gw = (xmax - xmin + 1) * 2
        gh = (ymax - ymin + 1) * 2
        pgrid = [[False] * gw for _ in range(gh)]
        qinfo: list[list[tuple[int, int, int, int, int, tuple[int, ...]] | None]] = [
            [None] * gw for _ in range(gh)
        ]

        for ty in range(ymin, ymax + 1):
            for tx in range(xmin, xmax + 1):
                tid = g[ty][tx]
                sub_m = _submap_for_coord(m_parent, h, tx, ty)
                tts = ctx.tile16_quadrant_types(sub_m, tid)
                for qidx, (qx, qy) in enumerate(((0, 0), (1, 0), (0, 1), (1, 1))):
                    gx = (tx - xmin) * 2 + qx
                    gy = (ty - ymin) * 2 + qy
                    tt = tts[qidx]
                    qinfo[gy][gx] = (tx, ty, tid, qidx, tt, tts)
                    if tt in WALKABLE_QUADRANT_TTS:
                        pgrid[gy][gx] = True

        def bfs(start: tuple[int, int], blocked: tuple[int, int] | None = None) -> set[tuple[int, int]]:
            seen = {start}
            q = deque([start])
            while q:
                cx, cy = q.popleft()
                for nx, ny in ((cx + 1, cy), (cx - 1, cy), (cx, cy + 1), (cx, cy - 1)):
                    if 0 <= nx < gw and 0 <= ny < gh and pgrid[ny][nx]:
                        if (nx, ny) != blocked and (nx, ny) not in seen:
                            seen.add((nx, ny))
                            q.append((nx, ny))
            return seen

        candidates: list[tuple[int, int]] = []
        for dx, dy in ((0, 1), (0, 0), (-1, 1), (1, 1), (-1, 0), (1, 0)):
            for qy in (0, 1):
                for qx in (0, 1):
                    gx = (fx + dx - xmin) * 2 + qx
                    gy = (fy + dy - ymin) * 2 + qy
                    if 0 <= gx < gw and 0 <= gy < gh and pgrid[gy][gx]:
                        candidates.append((gx, gy))
        if not candidates:
            continue

        best_reach: set[tuple[int, int]] | None = None
        best_start: tuple[int, int] | None = None
        visited_seeds: set[tuple[int, int]] = set()
        for cand in candidates:
            if cand in visited_seeds:
                continue
            r = bfs(cand)
            visited_seeds |= r
            if best_reach is None or len(r) > len(best_reach):
                best_reach = r
                best_start = cand

        if best_reach is None or best_start is None or len(best_reach) < 16:
            continue

        pinch_points: list[dict[str, Any]] = []
        for qpt in sorted(best_reach):
            if qpt == best_start:
                continue
            info = qinfo[qpt[1]][qpt[0]]
            assert info is not None
            tx, ty, tid, qidx, tt, tts = info
            if abs(tx - fx) > 5 or abs(ty - fy) > 5:
                continue
            pass_count = sum(1 for t in tts if t in WALKABLE_QUADRANT_TTS)
            if pass_count >= 4:
                continue
            without = bfs(best_start, blocked=qpt)
            cut = len(best_reach) - len(without) - 1
            if cut >= 12 and len(without) >= 8:
                pinch_points.append(
                    {
                        "tile_x": tx,
                        "tile_y": ty,
                        "tile16": f"0x{tid:04X}",
                        "quadrant": ("TL", "TR", "BL", "BR")[qidx],
                        "tt": f"0x{tt:02X}",
                        "all_tts": [f"0x{t:02X}" for t in tts],
                        "passable_quads_in_tile": pass_count,
                        "cut_quadrants": cut,
                        "total_reach": len(best_reach),
                    }
                )

        if pinch_points:
            # Order by highest cut impact so the tightest chokepoint leads
            pinch_points.sort(key=lambda p: (-p["cut_quadrants"], p["passable_quads_in_tile"]))
            top = pinch_points[0]
            findings.append(
                {
                    "severity": "warning",
                    "code": "SINGLE_QUADRANT_LANDING_BOTTLENECK",
                    "message": (
                        f"exit 0x{ex['exit_id']:02X} (map 0x{ex['map_id']:02X}, room 0x{ex['room_id']:03X}) "
                        f"route pinches through 8x8 quadrant {top['quadrant']} of Tile16 {top['tile16']} "
                        f"at ({top['tile_x']},{top['tile_y']}) [cut={top['cut_quadrants']}/{top['total_reach']} quadrants]"
                    ),
                    "detail": {
                        "exit_id": f"0x{ex['exit_id']:02X}",
                        "map_id": f"0x{ex['map_id']:02X}",
                        "room_id": f"0x{ex['room_id']:03X}",
                        "foot_xy": [fx, fy],
                        "top_bottleneck": top,
                        "bottleneck_quadrants": pinch_points,
                    },
                }
            )

    findings.sort(key=lambda f: -f["detail"]["top_bottleneck"]["cut_quadrants"])
    return {
        "total_exits_scanned": len(exits),
        "bottleneck_exit_count": len(findings),
        "findings": findings,
    }


def _evaluate_seam_mosaic(
    ctx: GrammarContext,
    a: int,
    b: int,
    axis: str,
    cross_world: bool,
) -> dict[str, Any]:
    """Evaluate SpecialOverworld_ShouldMosaic conditions in both directions (a->b and b->a)."""
    ma = ctx.area_metadata(a)
    mb = ctx.area_metadata(b)
    pa, _ = ctx.parent_and_size(a)
    pb, _ = ctx.parent_and_size(b)

    if pa == pb:
        return {
            "a": f"0x{a:02X}",
            "b": f"0x{b:02X}",
            "axis": axis,
            "cross_world": cross_world,
            "same_parent": True,
            "should_mosaic": False,
            "causes": [],
        }

    # H: a is west of b -> a->b uses R(0x01)/opp L(0x02), b->a uses L(0x02)/opp R(0x01)
    # V: a is north of b -> a->b uses D(0x04)/opp U(0x08), b->a uses U(0x08)/opp D(0x04)
    if axis == "H":
        fwd_out_bit, fwd_in_bit = 0x01, 0x02
        rev_out_bit, rev_in_bit = 0x02, 0x01
    else:
        fwd_out_bit, fwd_in_bit = 0x04, 0x08
        rev_out_bit, rev_in_bit = 0x08, 0x04

    mos_a = ma["mosaic"]
    mos_b = mb["mosaic"]
    explicit_fwd = bool((mos_a & fwd_out_bit) or (mos_b & fwd_in_bit))
    explicit_rev = bool((mos_b & rev_out_bit) or (mos_a & rev_in_bit))

    causes: list[str] = []
    if explicit_fwd or explicit_rev:
        causes.append(f"explicit_mosaic_bits(a=0x{mos_a:02X}, b=0x{mos_b:02X})")
    if ma["overlay"] != mb["overlay"]:
        causes.append(f"overlay(0x{ma['overlay']:04X}!=0x{mb['overlay']:04X})")
    if ma["main_pal"] != mb["main_pal"]:
        causes.append(f"main_pal(0x{ma['main_pal']:02X}!=0x{mb['main_pal']:02X})")
    if ma["pal_set"] != mb["pal_set"]:
        causes.append(f"pal_set(0x{ma['pal_set']:02X}!=0x{mb['pal_set']:02X})")

    gfx_diffs = [
        f"slot{s}:0x{ga:02X}!=0x{gb:02X}"
        for s, (ga, gb) in enumerate(zip(ma["gfx8"], mb["gfx8"]))
        if ga != gb
    ]
    if gfx_diffs:
        causes.append("gfx8[" + ",".join(gfx_diffs) + "]")
    if ma["anim_gfx"] != mb["anim_gfx"]:
        causes.append(f"anim_gfx(0x{ma['anim_gfx']:02X}!=0x{mb['anim_gfx']:02X})")

    return {
        "a": f"0x{a:02X}",
        "b": f"0x{b:02X}",
        "parent_a": f"0x{pa:02X}",
        "parent_b": f"0x{pb:02X}",
        "axis": axis,
        "cross_world": cross_world,
        "same_parent": False,
        "explicit_mosaic_fwd": explicit_fwd,
        "explicit_mosaic_rev": explicit_rev,
        "mosaic_bytes": [f"0x{mos_a:02X}", f"0x{mos_b:02X}"],
        "should_mosaic": len(causes) > 0,
        "causes": causes,
        "metadata_diff": {
            "overlay": [f"0x{ma['overlay']:04X}", f"0x{mb['overlay']:04X}"],
            "main_pal": [f"0x{ma['main_pal']:02X}", f"0x{mb['main_pal']:02X}"],
            "pal_set": [f"0x{ma['pal_set']:02X}", f"0x{mb['pal_set']:02X}"],
            "gfx8": [[f"0x{x:02X}" for x in ma["gfx8"]], [f"0x{x:02X}" for x in mb["gfx8"]]],
            "anim_gfx": [f"0x{ma['anim_gfx']:02X}", f"0x{mb['anim_gfx']:02X}"],
        },
    }


def _seam_has_passable_edge(ctx: GrammarContext, a: int, b: int, axis: str) -> bool:
    ga = ctx.screen_grid(a)
    gb = ctx.screen_grid(b)
    if axis == "H":
        pairs = ((ga[y][31], gb[y][0]) for y in range(32))
    else:
        pairs = ((ga[31][x], gb[0][x]) for x in range(32))

    for tid_a, tid_b in pairs:
        ta = ctx.tile16_quadrant_classes(a, tid_a)
        tb = ctx.tile16_quadrant_classes(b, tid_b)
        edges = ((ta[1], tb[0]), (ta[3], tb[2])) if axis == "H" else ((ta[2], tb[0]), (ta[3], tb[1]))
        for ca, cb in edges:
            if ca == "walkable" and cb == "walkable":
                return True
            if ca == "water" and cb == "water":
                return True
    return False


def run_seam_mosaic_audit(ctx: GrammarContext) -> dict[str, Any]:
    """Evaluate SpecialOverworld_ShouldMosaic conditions across all active seams."""
    active, blocked_edge_count = enumerate_active_seams(ctx)
    seam_reports: list[dict[str, Any]] = []
    findings: list[dict[str, Any]] = []

    mosaic_seams = 0
    unexpected_passable_mosaic = 0

    for a, b, axis, cross_world in active:
        rep = _evaluate_seam_mosaic(ctx, a, b, axis, cross_world)
        if rep["same_parent"]:
            continue
        passable_edge = _seam_has_passable_edge(ctx, a, b, axis)
        rep["passable_edge"] = passable_edge
        same_world = (a >> 6) == (b >> 6)
        rep["same_world"] = same_world
        seam_reports.append(rep)

        if rep["should_mosaic"]:
            mosaic_seams += 1
            # Unexpected mosaic: walkable/swim same-world seam WITHOUT explicit mosaic bits
            if (
                passable_edge
                and same_world
                and not rep["explicit_mosaic_fwd"]
                and not rep["explicit_mosaic_rev"]
            ):
                unexpected_passable_mosaic += 1
                findings.append(
                    {
                        "severity": "warning",
                        "code": "UNEXPECTED_MOSAIC_TRANSITION",
                        "message": (
                            f"Passable seam 0x{a:02X} <-> 0x{b:02X} ({axis}) triggers unrequested mosaic: "
                            + "; ".join(rep["causes"])
                        ),
                        "detail": rep,
                    }
                )
            elif rep["explicit_mosaic_fwd"] != rep["explicit_mosaic_rev"]:
                findings.append(
                    {
                        "severity": "warning",
                        "code": "ASYMMETRIC_MOSAIC_BITS",
                        "message": (
                            f"Asymmetric explicit mosaic bits on 0x{a:02X} <-> 0x{b:02X}: "
                            f"fwd={rep['explicit_mosaic_fwd']} rev={rep['explicit_mosaic_rev']}"
                        ),
                        "detail": rep,
                    }
                )

    return {
        "cross_parent_seams_evaluated": len(seam_reports),
        "mosaic_seams_count": mosaic_seams,
        "unexpected_passable_mosaic_count": unexpected_passable_mosaic,
        "seams": seam_reports,
        "findings": findings,
    }


def run_all_checks(rom_path: Path, root: Path, check_mode: str = "all") -> dict[str, Any]:
    rom = load_rom_bytes(rom_path)
    ctx = GrammarContext(rom, root)

    results: dict[str, Any] = {}
    all_findings: list[dict[str, Any]] = []

    if check_mode in ("all", "doorways"):
        dw = run_doorway_scanner(ctx, root)
        results["doorways"] = {k: v for k, v in dw.items() if k != "findings"}
        all_findings.extend(dw["findings"])
    if check_mode in ("all", "bottlenecks"):
        bn = run_bottleneck_quadrants(ctx)
        results["bottlenecks"] = {k: v for k, v in bn.items() if k != "findings"}
        all_findings.extend(bn["findings"])
    if check_mode in ("all", "mosaic"):
        ms = run_seam_mosaic_audit(ctx)
        results["mosaic"] = {k: v for k, v in ms.items() if k not in ("findings", "seams")}
        results["mosaic_seams"] = [s for s in ms["seams"] if s["should_mosaic"]]
        all_findings.extend(ms["findings"])

    errors = [f for f in all_findings if f["severity"] == "error"]
    warnings = [f for f in all_findings if f["severity"] == "warning"]
    return {
        "schema_version": 1,
        "rom_path": str(rom_path),
        "check_mode": check_mode,
        "ok": len(errors) == 0,
        "error_count": len(errors),
        "warning_count": len(warnings),
        "summary": results,
        "findings": all_findings,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[2], help="Repo root")
    parser.add_argument("--rom", type=Path, required=True, help="ROM path to audit")
    parser.add_argument(
        "--check",
        choices=("all", "doorways", "bottlenecks", "mosaic"),
        default="all",
        help="Subcheck to run",
    )
    parser.add_argument("--json", action="store_true", help="Emit JSON output")
    parser.add_argument("--strict", action="store_true", help="Exit non-zero on warnings too")
    args = parser.parse_args(argv)

    report = run_all_checks(args.rom.resolve(), args.root.resolve(), args.check)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(
            f"Topology Extensions ({args.check}): ok={report['ok']} "
            f"errors={report['error_count']} warnings={report['warning_count']}"
        )
        for f in report["findings"]:
            print(f"  [{f['severity'].upper()}] {f['code']}: {f['message']}")

    if report["error_count"] > 0:
        return 1
    if args.strict and report["warning_count"] > 0:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Compile declarative Tile8 pit/cut specs into guarded object plans and audit intents.

Supports two terrain modes:
  - closed_rim: full two-tile deep rim loop around interior void, with corners
    derived from dungeon_route_audit.oriented_rim_corners() and openings for
    declared rim_ports (rails, stairs).
  - wall_abutted_cut: void cut meeting room layout walls along specified
    wall_abutted_edges, suppressing rim objects along those edges and emitting
    adjacent:"pit" wall_contacts for dungeon_route_audit.py.

Pit masks tile into minimal 0xC2 (4x4 scalable) and 0xC3 (3x3 scalable) native
objects; optional lower_walk_rects_tile8 tile into lower_material_id (default
0xE0, 4x4 scalable on list=1). When --rom or --extents-json is provided, old pit
objects inside remove_bounds_tile8 can be replaced while preserving 0x31/0x32
rails above the pit draw order.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from dungeon_route_audit import (  # noqa: E402
    DEEP_RIM_CORNERS,
    GRID,
    oriented_rim_corners,
    rectangle_cells,
    rim_cells,
)

PIT_MASK_4X4 = 0xC2
PIT_MASK_3X3 = 0xC3
RAIL_IDS = (0x31, 0x32)
DEFAULT_LOWER_MATERIAL_ID = 0xE0
SCALABLE_4X4_IDS = {0xC2, 0xC5, 0xD1, 0xD2, 0xD9, 0xDF, 0xE0, 0xE1}
DEFAULT_REMOVE_PIT_IDS = {
    0xC2,
    0xC3,
    0x07,
    0x08,
    0x67,
    0x68,
    *DEEP_RIM_CORNERS,
}
# Subtype-3 concave corners (0xFA2..0xFA5) encode part of their identity in
# the ROM size nibble, which z3ed dungeon-apply-object-plan enforces strictly.
CORNER_CANONICAL_SIZES = {
    0x118: 0,
    0x119: 0,
    0x11A: 0,
    0x11B: 0,
    0xFA2: 8,
    0xFA3: 12,
    0xFA4: 1,
    0xFA5: 5,
}
CONVEX_CORNERS = {0x118, 0x119, 0x11A, 0x11B}
CONCAVE_CORNERS = {0xFA2, 0xFA3, 0xFA4, 0xFA5}


def find_default_z3ed() -> Path | None:
    """Locate z3ed via $YAZE_Z3ED, $Z3ED, PATH, or ~/.local/bin/z3ed."""
    for env_name in ("YAZE_Z3ED", "Z3ED"):
        value = os.environ.get(env_name)
        if value:
            return Path(value)
    found = shutil.which("z3ed")
    if found:
        return Path(found)
    local_bin = Path.home() / ".local" / "bin" / "z3ed"
    if local_bin.is_file() and os.access(local_bin, os.X_OK):
        return local_bin
    return None


def resolve_z3ed(explicit: str | Path | None) -> Path:
    """Resolve an executable z3ed path or fail with clear instructions."""
    if explicit:
        candidate = Path(explicit)
        if candidate.is_file():
            return candidate
        resolved = shutil.which(str(explicit))
        if resolved:
            return Path(resolved)
        raise ValueError(f"z3ed executable not found: {explicit}")
    found = find_default_z3ed()
    if found is None or not found.is_file():
        raise ValueError(
            "z3ed executable not found on PATH or at ~/.local/bin/z3ed; "
            "pass --z3ed or set YAZE_Z3ED"
        )
    return found


def parse_int(value: int | str, name: str) -> int:
    if isinstance(value, bool):
        raise ValueError(f"{name} must be an integer or hex string, not bool")
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        try:
            return int(value, 0)
        except ValueError as exc:
            raise ValueError(f"Invalid integer for {name}: {value!r}") from exc
    raise ValueError(f"{name} must be an integer or hex string")


def parse_rect(rect: list[int], name: str) -> tuple[int, int, int, int]:
    if (
        not isinstance(rect, list)
        or len(rect) != 4
        or any(type(v) is not int for v in rect)
        or not (0 <= rect[0] < rect[2] <= GRID and 0 <= rect[1] < rect[3] <= GRID)
    ):
        raise ValueError(
            f"{name} must be [left, top, right, bottom] integers within 0..{GRID} with left<right and top<bottom"
        )
    return (rect[0], rect[1], rect[2], rect[3])


def format_hex(value: int, width: int = 2) -> str:
    return f"0x{value:0{width}X}"


def make_obj(object_id: int, x: int, y: int, size: int = 0, layer: int = 0) -> dict:
    return {"id": object_id, "x": x, "y": y, "size": size, "list": layer}


def boxes_intersect(a: tuple[int, int, int, int], b: tuple[int, int, int, int]) -> bool:
    return max(a[0], b[0]) < min(a[2], b[2]) and max(a[1], b[1]) < min(a[3], b[3])


def _extract_cw_polygon(cells: set[tuple[int, int]]) -> list[tuple[int, int]]:
    """Extract a single clockwise simple rectilinear polygon from unit Tile8 cells."""
    if not cells:
        raise ValueError("Pit cut contains zero Tile8 cells")
    adj: dict[tuple[int, int], list[tuple[int, int]]] = {}
    edge_count = 0

    def add_edge(p0: tuple[int, int], p1: tuple[int, int]) -> None:
        nonlocal edge_count
        adj.setdefault(p0, []).append(p1)
        edge_count += 1

    for x, y in sorted(cells):
        if (x, y - 1) not in cells:
            add_edge((x, y), (x + 1, y))
        if (x + 1, y) not in cells:
            add_edge((x + 1, y), (x + 1, y + 1))
        if (x, y + 1) not in cells:
            add_edge((x + 1, y + 1), (x, y + 1))
        if (x - 1, y) not in cells:
            add_edge((x, y + 1), (x, y))

    pinches = [pt for pt, outs in adj.items() if len(outs) != 1]
    if pinches:
        raise ValueError(
            f"Pit cut has diagonal corner pinch(es) at {sorted(pinches)[:4]} that cannot form a continuous rim"
        )

    start = min(adj)
    loop: list[tuple[int, int]] = []
    curr = start
    visited_edges = 0
    while True:
        loop.append(curr)
        nxt = adj[curr][0]
        visited_edges += 1
        curr = nxt
        if curr == start:
            break
        if visited_edges > edge_count:
            raise ValueError("Malformed boundary while tracing pit cut")

    if visited_edges != edge_count:
        raise ValueError(
            "Pit cut must be a single connected simple region without holes or disconnected islands"
        )

    # Merge collinear consecutive edges into corner vertices.
    vertices: list[tuple[int, int]] = []
    n = len(loop)
    for i in range(n):
        px, py = loop[i - 1]
        x, y = loop[i]
        nx, ny = loop[(i + 1) % n]
        if (x - px, y - py) != (nx - x, ny - y):
            vertices.append((x, y))

    area2 = sum(
        x * ny - nx * y
        for (x, y), (nx, ny) in zip(vertices, vertices[1:] + vertices[:1])
    )
    if area2 <= 0:
        raise ValueError("Internal error: extracted boundary is not clockwise")
    return vertices


def _rasterize_cw_polygon(vertices: list[tuple[int, int]]) -> set[tuple[int, int]]:
    """Rasterize a simple rectilinear polygon (Tile8 vertices) into unit cells."""
    ys = sorted({y for _, y in vertices})
    min_y, max_y = ys[0], ys[-1]
    edges = list(zip(vertices, vertices[1:] + vertices[:1]))
    vertical = [(x0, min(y0, y1), max(y0, y1)) for (x0, y0), (x1, y1) in edges if x0 == x1]
    cells: set[tuple[int, int]] = set()
    for y in range(min_y, max_y):
        xs = sorted(x for x, y0, y1 in vertical if y0 <= y < y1)
        if len(xs) % 2 != 0:
            raise ValueError(f"Polygon parity mismatch at row {y}")
        for i in range(0, len(xs), 2):
            for x in range(xs[i], xs[i + 1]):
                cells.add((x, y))
    return cells


def _cells_to_rects(cells: set[tuple[int, int]]) -> list[list[int]]:
    """Compress a set of unit cells into maximal row-merged Tile8 rectangles."""
    by_row: dict[int, list[tuple[int, int]]] = {}
    ys = sorted({y for _, y in cells})
    for y in ys:
        xs = sorted(x for cx, cy in cells if cy == y for x in (cx,))
        spans: list[tuple[int, int]] = []
        start = prev = xs[0]
        for x in xs[1:]:
            if x == prev + 1:
                prev = x
            else:
                spans.append((start, prev + 1))
                start = prev = x
        spans.append((start, prev + 1))
        by_row[y] = spans

    rects: list[list[int]] = []
    active: dict[tuple[int, int], int] = {}
    for y in range(min(ys), max(ys) + 2):
        row_spans = set(by_row.get(y, []))
        for span in list(active):
            if span not in row_spans:
                y0 = active.pop(span)
                rects.append([span[0], y0, span[1], y])
        for span in sorted(row_spans):
            if span not in active:
                active[span] = y
    rects.sort(key=lambda r: (r[1], r[0], r[3], r[2]))
    return rects


def _corner_facing_from_id(corner_id: int) -> int:
    if corner_id in CONVEX_CORNERS:
        return corner_id - 0x118
    if corner_id in CONCAVE_CORNERS:
        return corner_id - 0xFA2
    raise ValueError(f"Unexpected corner object id 0x{corner_id:X}")


def _rim_loop_from_cut_polygon(vertices: list[tuple[int, int]]) -> tuple[list[tuple[int, int]], dict[tuple[int, int], int]]:
    """Derive closed-rim 2x2 corner anchors and corner IDs from the CW cut polygon."""
    cut_corners = oriented_rim_corners(vertices)
    rim_vertices: list[tuple[int, int]] = []
    for vx, vy in vertices:
        facing = _corner_facing_from_id(cut_corners[(vx, vy)])
        rx = vx - (2 if (facing & 2) else 0)
        ry = vy - (2 if (facing & 1) else 0)
        if not (0 <= rx < GRID - 1 and 0 <= ry < GRID - 1):
            raise ValueError(f"Rim corner ({rx}, {ry}) extends out of 64x64 room bounds")
        rim_vertices.append((rx, ry))

    # Every rim edge must preserve the non-zero cardinal direction of the cut edge
    # (catches < 4-tile narrow peninsulas or recesses where opposite 2-tile rims collide).
    n = len(vertices)
    for i in range(n):
        vx0, vy0 = vertices[i]
        vx1, vy1 = vertices[(i + 1) % n]
        rx0, ry0 = rim_vertices[i]
        rx1, ry1 = rim_vertices[(i + 1) % n]
        cdx, cdy = vx1 - vx0, vy1 - vy0
        rdx, rdy = rx1 - rx0, ry1 - ry0
        if (cdx != 0 and rdx * cdx <= 0) or (cdy != 0 and rdy * cdy <= 0):
            raise ValueError(
                f"Closed rim edge ({vx0},{vy0})->({vx1},{vy1}) is too narrow (< 4 Tile8) for opposing 2-tile rims"
            )
    # Validate using dungeon_route_audit's exact rim helpers.
    rim_cells(rim_vertices)
    rim_corners = oriented_rim_corners(rim_vertices)
    return rim_vertices, rim_corners


def _cut_polygon_from_rim_loop(rim_vertices: list[tuple[int, int]]) -> tuple[list[tuple[int, int]], set[tuple[int, int]]]:
    """Recover the CW outer cut polygon and interior cells from a rim_loop_tile8."""
    rim_cells(rim_vertices)
    rim_corners = oriented_rim_corners(rim_vertices)
    area2 = sum(
        x * ny - nx * y
        for (x, y), (nx, ny) in zip(rim_vertices, rim_vertices[1:] + rim_vertices[:1])
    )
    ordered = list(rim_vertices) if area2 > 0 else list(reversed(rim_vertices))
    cut_vertices: list[tuple[int, int]] = []
    for rx, ry in ordered:
        facing = _corner_facing_from_id(rim_corners[(rx, ry)])
        vx = rx + (2 if (facing & 2) else 0)
        vy = ry + (2 if (facing & 1) else 0)
        if not (0 <= vx <= GRID and 0 <= vy <= GRID):
            raise ValueError(f"Cut boundary vertex ({vx}, {vy}) falls outside 0..{GRID}")
        cut_vertices.append((vx, vy))
    cut_cells = _rasterize_cw_polygon(cut_vertices)
    # Confirm round-trip matches the supplied rim loop.
    derived_vertices, _ = _rim_loop_from_cut_polygon(_extract_cw_polygon(cut_cells))
    if not _loops_equivalent(ordered, derived_vertices):
        raise ValueError("Rim loop encloses collapsed or self-overlapping 2-tile rims")
    return cut_vertices, cut_cells


def _canonical_cycle(loop: list[tuple[int, int]]) -> tuple[tuple[int, int], ...]:
    n = len(loop)
    candidates = []
    for seq in (loop, list(reversed(loop))):
        idx = min(range(n), key=lambda i: seq[i])
        candidates.append(tuple(seq[idx:] + seq[:idx]))
    return min(candidates)


def _loops_equivalent(a: list[tuple[int, int]], b: list[tuple[int, int]]) -> bool:
    return len(a) == len(b) and _canonical_cycle(a) == _canonical_cycle(b)


def _tile_scalable_blocks(
    required: set[tuple[int, int]],
    allowed_strict: set[tuple[int, int]],
    allowed_relaxed: set[tuple[int, int]],
    families: tuple[tuple[int, int], ...],
    layer: int,
    label: str,
) -> list[dict]:
    """Cover `required` cells with minimal scalable ALTTP objects.

    Each family is (object_id, unit_step) where unit_step is 4 (for 0xC2/0xE0)
    or 3 (for 0xC3), supporting 1..4 multiples on X and Y with
    size = ((nx - 1) << 2) | (ny - 1).
    """
    if not required:
        return []
    uncovered_rows = [0] * GRID
    for x, y in required:
        uncovered_rows[y] |= 1 << x
    remaining = len(required)

    def build_candidates(allowed: set[tuple[int, int]]) -> list[tuple[int, int, int, int, int, int, int]]:
        # 2D prefix sums over 0..GRID for O(1) containment check.
        psum = [[0] * (GRID + 1) for _ in range(GRID + 1)]
        for y in range(GRID):
            row_sum = 0
            py = psum[y]
            cy = psum[y + 1]
            for x in range(GRID):
                if (x, y) in allowed:
                    row_sum += 1
                cy[x + 1] = py[x + 1] + row_sum
        min_x = min(x for x, _ in allowed)
        max_x = max(x for x, _ in allowed) + 1
        min_y = min(y for _, y in allowed)
        max_y = max(y for _, y in allowed) + 1
        cands = []
        for obj_id, step in families:
            prefer_4x4 = 1 if step == 4 else 0
            for nx in range(1, 5):
                w = step * nx
                if w > max_x - min_x:
                    continue
                for ny in range(1, 5):
                    h = step * ny
                    if h > max_y - min_y:
                        continue
                    area = w * h
                    size = ((nx - 1) << 2) | (ny - 1)
                    for oy in range(min_y, max_y - h + 1):
                        y1 = oy + h
                        for ox in range(min_x, max_x - w + 1):
                            x1 = ox + w
                            inside = psum[y1][x1] - psum[oy][x1] - psum[y1][ox] + psum[oy][ox]
                            if inside == area:
                                cands.append((obj_id, ox, oy, w, h, size, prefer_4x4))
        return cands

    strict_cands = build_candidates(allowed_strict)
    relaxed_cands: list[tuple[int, int, int, int, int, int, int]] | None = None
    placed: list[dict] = []
    cands = strict_cands
    used_relaxed = False

    while remaining > 0:
        best_score = None
        best = None
        for obj_id, ox, oy, w, h, size, prefer_4x4 in cands:
            mask = ((1 << w) - 1) << ox
            gain = 0
            for y in range(oy, oy + h):
                gain += bin(uncovered_rows[y] & mask).count("1")
            if gain == 0:
                continue
            area = w * h
            overlap = area - gain
            score = (gain, prefer_4x4, area, -overlap, -oy, -ox)
            if best_score is None or score > best_score:
                best_score = score
                best = (obj_id, ox, oy, w, h, size)
        if best is None:
            if not used_relaxed and allowed_relaxed != allowed_strict:
                used_relaxed = True
                if relaxed_cands is None:
                    relaxed_cands = build_candidates(allowed_relaxed)
                cands = relaxed_cands
                continue
            leftover = [
                (x, y)
                for y in range(GRID)
                if uncovered_rows[y]
                for x in range(GRID)
                if (uncovered_rows[y] >> x) & 1
            ]
            raise ValueError(
                f"Cannot cover {label} cells {leftover[:8]} with {families} objects inside allowed bounds"
            )
        obj_id, ox, oy, w, h, size = best
        mask = ((1 << w) - 1) << ox
        clear_mask = ~mask
        for y in range(oy, oy + h):
            hit = bin(uncovered_rows[y] & mask).count("1")
            remaining -= hit
            uncovered_rows[y] &= clear_mask
        placed.append(make_obj(obj_id, ox, oy, size, layer))
    return placed


def _normalize_wall_abutted_edge(entry: dict, index: int) -> dict:
    """Normalize a wall_abutted_edges spec entry into a wall_contacts record."""
    if not isinstance(entry, dict):
        raise ValueError(f"wall_abutted_edges[{index}] must be an object")
    layer = entry.get("layer", "upper")
    if layer != "upper":
        raise ValueError(f"wall_abutted_edges[{index}]: only layer='upper' is supported")
    if "wall_tile8" in entry:
        wt = entry["wall_tile8"]
        if not isinstance(wt, list) or len(wt) != 2 or any(type(v) is not int for v in wt):
            raise ValueError(f"wall_abutted_edges[{index}].wall_tile8 must be [x, y] integers")
        length = entry.get("length")
        if type(length) is not int or not 0 < length <= GRID:
            raise ValueError(f"wall_abutted_edges[{index}].length must be 1..{GRID}")
        floor_side = entry.get("floor_side")
        if floor_side not in ("north", "south", "east", "west"):
            raise ValueError(f"wall_abutted_edges[{index}].floor_side must be north/south/east/west")
        wx, wy = wt
    elif "edge" in entry:
        edge = entry["edge"]
        start = entry.get("start")
        end = entry.get("end")
        coord = entry.get("coord")
        if any(type(v) is not int for v in (start, end, coord)) or start >= end:
            raise ValueError(f"wall_abutted_edges[{index}] requires integer start < end and coord")
        length = end - start
        if edge == "north":
            wx, wy, floor_side = start, coord - 1, "south"
        elif edge == "south":
            wx, wy, floor_side = start, coord, "north"
        elif edge == "west":
            wx, wy, floor_side = coord - 1, start, "east"
        elif edge == "east":
            wx, wy, floor_side = coord, start, "west"
        else:
            raise ValueError(f"wall_abutted_edges[{index}].edge must be north/south/east/west")
    else:
        raise ValueError(
            f"wall_abutted_edges[{index}] must provide either (wall_tile8, length, floor_side) or (edge, start, end, coord)"
        )

    dx, dy = {"north": (0, -1), "south": (0, 1), "east": (1, 0), "west": (-1, 0)}[floor_side]
    walls = [(wx + abs(dy) * i, wy + abs(dx) * i) for i in range(length)]
    adj = [(cx + dx, cy + dy) for cx, cy in walls]
    if any(not (0 <= cx < GRID and 0 <= cy < GRID) for cx, cy in walls + adj):
        raise ValueError(f"wall_abutted_edges[{index}] extends outside 64x64 room")

    name = entry.get("name") or f"Wall contact ({wx},{wy}) {floor_side}"
    return {
        "name": name,
        "wall_tile8": [wx, wy],
        "length": length,
        "floor_side": floor_side,
        "layer": "upper",
        "adjacent": "pit",
    }


def _wall_unit_edges(wall_contact: dict) -> set[tuple[tuple[int, int], tuple[int, int]]]:
    """Return directed CW boundary unit edges of the pit cut abutted by wall_contact."""
    wx, wy = wall_contact["wall_tile8"]
    length = wall_contact["length"]
    side = wall_contact["floor_side"]
    if side == "south":
        y = wy + 1
        return {((wx + i, y), (wx + i + 1, y)) for i in range(length)}
    if side == "north":
        y = wy
        return {((wx + i + 1, y), (wx + i, y)) for i in range(length)}
    if side == "east":
        x = wx + 1
        return {((x, wy + i + 1), (x, wy + i)) for i in range(length)}
    # side == "west"
    x = wx
    return {((x, wy + i), (x, wy + i + 1)) for i in range(length)}


def _normalize_rim_ports(raw_ports: list[dict]) -> list[dict]:
    ports = []
    seen_cells: set[tuple[int, int]] = set()
    for i, entry in enumerate(raw_ports):
        if not isinstance(entry, dict):
            raise ValueError(f"rim_ports[{i}] must be an object")
        bounds = parse_rect(entry["bounds_tile8"], f"rim_ports[{i}].bounds_tile8")
        raw_ids = entry.get("object_ids")
        if not isinstance(raw_ids, list) or not raw_ids:
            raise ValueError(f"rim_ports[{i}].object_ids must be a nonempty array")
        oids = [parse_int(v, f"rim_ports[{i}].object_ids") for v in raw_ids]
        cells = rectangle_cells(list(bounds))
        if cells & seen_cells:
            raise ValueError(f"rim_ports[{i}] overlaps an earlier rim_port")
        seen_cells |= cells
        carve = entry.get("carve")
        if carve is None:
            carve = not all(oid in RAIL_IDS for oid in oids)
        else:
            carve = bool(carve)
        ports.append(
            {
                "bounds": bounds,
                "cells": cells,
                "object_ids": oids,
                "carve": carve,
                "audit": {
                    "bounds_tile8": list(bounds),
                    "object_ids": [format_hex(oid) for oid in oids],
                },
            }
        )
    return ports


def _subtract_intervals(base: tuple[int, int], cuts: list[tuple[int, int]]) -> list[tuple[int, int]]:
    intervals = [base]
    for c0, c1 in cuts:
        nxt: list[tuple[int, int]] = []
        for s0, s1 in intervals:
            if c1 <= s0 or c0 >= s1:
                nxt.append((s0, s1))
            else:
                if s0 < c0:
                    nxt.append((s0, c0))
                if c1 < s1:
                    nxt.append((c1, s1))
        intervals = nxt
    return intervals


def _tile_straight_rim_span(
    obj_id: int,
    horizontal: bool,
    fixed_coord: int,
    start: int,
    end: int,
    can_overlap_start: bool,
    can_overlap_end: bool,
) -> list[dict]:
    """Tile a 2-tile-thick rim run across [start, end) using sizes 0..15 (lengths 2..32)."""
    length = end - start
    if length <= 0:
        return []
    if length == 1:
        if can_overlap_start and start > 0:
            pos = start - 1
        elif can_overlap_end and end < GRID:
            pos = start
        else:
            raise ValueError(
                f"Cannot fit 2-tile rim object 0x{obj_id:03X} into a 1-tile exposed gap at [{start}, {end})"
            )
        return [make_obj(obj_id, pos if horizontal else fixed_coord, fixed_coord if horizontal else pos, 0, 0)]

    pieces: list[dict] = []
    pos = start
    rem = length
    while rem > 32:
        chunk = 32 if rem - 32 >= 2 else 30
        size = chunk // 2 - 1
        pieces.append(make_obj(obj_id, pos if horizontal else fixed_coord, fixed_coord if horizontal else pos, size, 0))
        pos += chunk
        rem -= chunk
    if rem % 2 == 0:
        size = rem // 2 - 1
        pieces.append(make_obj(obj_id, pos if horizontal else fixed_coord, fixed_coord if horizontal else pos, size, 0))
    else:
        # Odd length >= 3: emit rem - 1 (even >= 2), then a 2-tile piece overlapping at end - 2.
        even_len = rem - 1
        pieces.append(
            make_obj(
                obj_id,
                pos if horizontal else fixed_coord,
                fixed_coord if horizontal else pos,
                even_len // 2 - 1,
                0,
            )
        )
        tail_pos = end - 2
        pieces.append(
            make_obj(
                obj_id,
                tail_pos if horizontal else fixed_coord,
                fixed_coord if horizontal else tail_pos,
                0,
                0,
            )
        )
    return pieces


def _compile_rim_objects(
    cut_vertices: list[tuple[int, int]],
    abutted_unit_edges: set[tuple[tuple[int, int], tuple[int, int]]],
    ports: list[dict],
) -> tuple[list[dict], list[dict]]:
    """Build (straight_runs, corners) rim objects along the CW cut polygon."""
    n = len(cut_vertices)
    cut_corners = oriented_rim_corners(cut_vertices)

    # Split each polygon edge into contiguous (exposed / abutted) runs.
    segments: list[dict] = []
    for edge_idx in range(n):
        p0 = cut_vertices[edge_idx]
        p1 = cut_vertices[(edge_idx + 1) % n]
        x0, y0 = p0
        x1, y1 = p1
        dist = abs(x1 - x0) + abs(y1 - y0)
        dx, dy = (x1 - x0) // dist, (y1 - y0) // dist

        cur_start = p0
        cur_abutted = (p0, (x0 + dx, y0 + dy)) in abutted_unit_edges
        for step in range(1, dist):
            u0 = (x0 + dx * step, y0 + dy * step)
            u1 = (x0 + dx * (step + 1), y0 + dy * (step + 1))
            step_abutted = (u0, u1) in abutted_unit_edges
            if step_abutted != cur_abutted:
                segments.append(
                    {
                        "p0": cur_start,
                        "p1": u0,
                        "dx": dx,
                        "dy": dy,
                        "abutted": cur_abutted,
                        "start_is_poly_vertex": cur_start == p0,
                        "end_is_poly_vertex": False,
                    }
                )
                cur_start = u0
                cur_abutted = step_abutted
        segments.append(
            {
                "p0": cur_start,
                "p1": p1,
                "dx": dx,
                "dy": dy,
                "abutted": cur_abutted,
                "start_is_poly_vertex": cur_start == p0,
                "end_is_poly_vertex": True,
            }
        )

    # Map each polygon vertex to its incoming and outgoing segments.
    incoming_by_vertex: dict[tuple[int, int], dict] = {}
    outgoing_by_vertex: dict[tuple[int, int], dict] = {}
    for seg in segments:
        if seg["start_is_poly_vertex"]:
            outgoing_by_vertex[seg["p0"]] = seg
        if seg["end_is_poly_vertex"]:
            incoming_by_vertex[seg["p1"]] = seg

    placed_corners: dict[tuple[int, int], tuple[int, int, int]] = {}
    corners_list: list[dict] = []
    for vx, vy in cut_vertices:
        if incoming_by_vertex[(vx, vy)]["abutted"] or outgoing_by_vertex[(vx, vy)]["abutted"]:
            continue
        corner_id = cut_corners[(vx, vy)]
        facing = _corner_facing_from_id(corner_id)
        rx = vx - (2 if (facing & 2) else 0)
        ry = vy - (2 if (facing & 1) else 0)
        corner_box = (rx, ry, rx + 2, ry + 2)
        suppressed = any(
            port["carve"]
            and boxes_intersect(corner_box, port["bounds"])
            and corner_id not in port["object_ids"]
            for port in ports
        )
        if not suppressed:
            placed_corners[(vx, vy)] = (corner_id, rx, ry)
            corners_list.append(make_obj(corner_id, rx, ry, CORNER_CANONICAL_SIZES[corner_id], 0))

    straight_runs: list[dict] = []
    for seg in segments:
        if seg["abutted"]:
            continue
        p0, p1 = seg["p0"], seg["p1"]
        dx, dy = seg["dx"], seg["dy"]
        trim_start = 0
        trim_end = 0
        overlap_start = False
        overlap_end = False

        if p0 in placed_corners:
            overlap_start = True
            if placed_corners[p0][0] in CONVEX_CORNERS:
                trim_start = 2
        if p1 in placed_corners:
            overlap_end = True
            if placed_corners[p1][0] in CONVEX_CORNERS:
                trim_end = 2

        if dy == 0:
            horizontal = True
            if dx > 0:
                # Top edge (CW East): solid North, pit South -> 0x007 at y = y0.
                obj_id = 0x007
                fixed_coord = p0[1]
                span0 = p0[0] + trim_start
                span1 = p1[0] - trim_end
                can_ov_low, can_ov_high = overlap_start, overlap_end
            else:
                # Bottom edge (CW West): solid South, pit North -> 0x008 at y = y0 - 2.
                obj_id = 0x008
                fixed_coord = p0[1] - 2
                span0 = p1[0] + trim_end
                span1 = p0[0] - trim_start
                can_ov_low, can_ov_high = overlap_end, overlap_start
            band_y0, band_y1 = fixed_coord, fixed_coord + 2
            port_cuts = [
                (port["bounds"][0], port["bounds"][2])
                for port in ports
                if port["carve"] and max(band_y0, port["bounds"][1]) < min(band_y1, port["bounds"][3])
            ]
        else:
            horizontal = False
            if dy < 0:
                # Left edge (CW North): solid West, pit East -> 0x067 at x = x0.
                obj_id = 0x067
                fixed_coord = p0[0]
                span0 = p1[1] + trim_end
                span1 = p0[1] - trim_start
                can_ov_low, can_ov_high = overlap_end, overlap_start
            else:
                # Right edge (CW South): solid East, pit West -> 0x068 at x = x0 - 2.
                obj_id = 0x068
                fixed_coord = p0[0] - 2
                span0 = p0[1] + trim_start
                span1 = p1[1] - trim_end
                can_ov_low, can_ov_high = overlap_start, overlap_end
            band_x0, band_x1 = fixed_coord, fixed_coord + 2
            port_cuts = [
                (port["bounds"][1], port["bounds"][3])
                for port in ports
                if port["carve"] and max(band_x0, port["bounds"][0]) < min(band_x1, port["bounds"][2])
            ]

        if span0 >= span1:
            continue
        for sub0, sub1 in _subtract_intervals((span0, span1), port_cuts):
            straight_runs.extend(
                _tile_straight_rim_span(
                    obj_id,
                    horizontal,
                    fixed_coord,
                    sub0,
                    sub1,
                    can_overlap_start=can_ov_low or sub0 > span0,
                    can_overlap_end=can_ov_high or sub1 < span1,
                )
            )

    return straight_runs, corners_list


def fetch_room_extents(z3ed: Path, rom: Path, room_id: int) -> list[dict]:
    proc = subprocess.run(
        [
            str(z3ed),
            "dungeon-object-extents",
            f"--room=0x{room_id:X}",
            f"--rom={rom}",
            "--format=json",
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    payload = json.loads(proc.stdout[proc.stdout.index("{") :])
    return payload["Dungeon Object Extents"]["objects"]


def _plan_removals_and_rails(
    extents: list[dict] | None,
    spec: dict,
    cut_bounds: tuple[int, int, int, int],
    lower_material_id: int,
    has_lower_walk: bool,
) -> tuple[list[dict], list[dict]]:
    if extents is None:
        return [], []
    preserve_rails = spec.get("preserve_rails", True)
    if type(preserve_rails) is not bool:
        raise ValueError("preserve_rails must be a boolean")

    raw_remove_bounds = spec.get("remove_bounds_tile8")
    remove_bounds = (
        parse_rect(raw_remove_bounds, "remove_bounds_tile8")
        if raw_remove_bounds is not None
        else None
    )

    if "remove_object_ids" in spec and spec["remove_object_ids"] is not None:
        raw_ids = spec["remove_object_ids"]
        if not isinstance(raw_ids, list):
            raise ValueError("remove_object_ids must be an array")
        remove_ids = {parse_int(v, "remove_object_ids") for v in raw_ids}
        explicit_ids = True
    else:
        remove_ids = set(DEFAULT_REMOVE_PIT_IDS)
        if has_lower_walk:
            remove_ids.add(lower_material_id)
        explicit_ids = False

    if "remove_layers" in spec and spec["remove_layers"] is not None:
        remove_layers = {parse_int(v, "remove_layers") for v in spec["remove_layers"]}
    else:
        remove_layers = None

    removals: list[dict] = []
    preserved_rails: list[dict] = []
    rail_check_box = remove_bounds or cut_bounds

    for entry in sorted(extents, key=lambda row: row["index"]):
        oid = entry["id"]
        ax, ay = entry["anchor_x"], entry["anchor_y"]
        w, h = entry["w"], entry["h"]
        layer = entry["layer"]
        before = make_obj(oid, ax, ay, entry["size"], layer)
        box = (ax, ay, ax + max(1, w), ay + max(1, h))

        is_rail = layer == 0 and oid in RAIL_IDS
        if is_rail and preserve_rails and boxes_intersect(box, rail_check_box):
            removals.append({"op": "remove", "index": entry["index"], "before": before})
            preserved_rails.append(before)
            continue

        if remove_bounds is None:
            continue
        if oid not in remove_ids:
            continue
        if not (remove_bounds[0] <= ax < remove_bounds[2] and remove_bounds[1] <= ay < remove_bounds[3]):
            continue
        if remove_layers is not None:
            layer_ok = layer in remove_layers
        elif explicit_ids:
            layer_ok = True
        elif oid == lower_material_id and has_lower_walk and oid not in DEFAULT_REMOVE_PIT_IDS:
            layer_ok = layer == 1
        else:
            layer_ok = layer == 0
        if layer_ok:
            removals.append({"op": "remove", "index": entry["index"], "before": before})

    return removals, preserved_rails


def compile_pit_spec(
    spec: dict,
    *,
    rom_bytes: bytes | None = None,
    extents: list[dict] | None = None,
) -> tuple[dict, dict]:
    """Compile a declarative pit/cut spec into (object_plan_dict, route_audit_intent_dict)."""
    if not isinstance(spec, dict):
        raise ValueError("Pit spec must be a JSON object")
    schema_version = spec.get("schema_version", 1)
    if schema_version != 1:
        raise ValueError(f"Unsupported pit spec schema_version: {schema_version!r}")

    if "room_id" not in spec:
        raise ValueError("Pit spec requires room_id")
    room_id = parse_int(spec["room_id"], "room_id")
    if not 0 <= room_id < 0x1000:
        raise ValueError(f"room_id out of range: 0x{room_id:X}")

    mode = spec.get("mode")
    if mode not in ("closed_rim", "wall_abutted_cut"):
        raise ValueError("Pit spec mode must be 'closed_rim' or 'wall_abutted_cut'")

    spec_sha = spec.get("rom_sha256")
    if spec_sha is not None:
        if not isinstance(spec_sha, str) or len(spec_sha) != 64:
            raise ValueError("spec.rom_sha256 must be a 64-character hex SHA-256 string")
        spec_sha = spec_sha.lower()
    if rom_bytes is not None:
        actual_sha = hashlib.sha256(rom_bytes).hexdigest()
        if spec_sha is not None and spec_sha != actual_sha:
            raise ValueError(
                f"ROM SHA-256 mismatch: spec declares {spec_sha}, --rom is {actual_sha}"
            )
        rom_sha256 = actual_sha
    elif spec_sha is not None:
        rom_sha256 = spec_sha
    else:
        raise ValueError("rom_sha256 is required (pass --rom or set rom_sha256 in spec)")

    lower_material_id = parse_int(
        spec.get("lower_material_id", DEFAULT_LOWER_MATERIAL_ID), "lower_material_id"
    )
    if lower_material_id not in SCALABLE_4X4_IDS:
        raise ValueError(
            f"Unsupported 4x4 scalable lower_material_id 0x{lower_material_id:02X}; "
            f"expected one of {sorted(hex(v) for v in SCALABLE_4X4_IDS)}"
        )

    raw_ports = spec.get("rim_ports", [])
    if not isinstance(raw_ports, list):
        raise ValueError("rim_ports must be a list")
    ports = _normalize_rim_ports(raw_ports)

    raw_overdraw = spec.get("allow_overdraw_tile8", [])
    if not isinstance(raw_overdraw, list):
        raise ValueError("allow_overdraw_tile8 must be a list of rectangles")
    overdraw_rects = [list(parse_rect(r, f"allow_overdraw_tile8[{i}]")) for i, r in enumerate(raw_overdraw)]
    overdraw_cells: set[tuple[int, int]] = set()
    for rect in overdraw_rects:
        overdraw_cells |= rectangle_cells(rect)

    has_cut_rects = spec.get("cut_rects_tile8") is not None
    has_rim_loop = spec.get("rim_loop_tile8") is not None
    if not has_cut_rects and not has_rim_loop:
        raise ValueError("Pit spec requires cut_rects_tile8 or rim_loop_tile8")

    wall_contacts: list[dict] = []
    abutted_unit_edges: set[tuple[tuple[int, int], tuple[int, int]]] = set()
    rim_loop_tile8: list[list[int]] | None = None

    if mode == "closed_rim":
        if spec.get("wall_abutted_edges"):
            raise ValueError("wall_abutted_edges is only valid with mode='wall_abutted_cut'")
        if has_cut_rects:
            raw_cuts = spec["cut_rects_tile8"]
            if not isinstance(raw_cuts, list) or not raw_cuts:
                raise ValueError("cut_rects_tile8 must be a nonempty list")
            cut_cells: set[tuple[int, int]] = set()
            for i, rect in enumerate(raw_cuts):
                cut_cells |= rectangle_cells(list(parse_rect(rect, f"cut_rects_tile8[{i}]")))
            cut_vertices = _extract_cw_polygon(cut_cells)
            rim_vertices, _ = _rim_loop_from_cut_polygon(cut_vertices)
            if has_rim_loop:
                supplied_rim = [tuple(p) for p in spec["rim_loop_tile8"]]
                rim_cells(supplied_rim)
                if not _loops_equivalent(rim_vertices, supplied_rim):
                    raise ValueError(
                        "cut_rects_tile8 and rim_loop_tile8 disagree on closed rim geometry"
                    )
                rim_vertices = supplied_rim
        else:
            rim_vertices = [tuple(p) for p in spec["rim_loop_tile8"]]
            cut_vertices, cut_cells = _cut_polygon_from_rim_loop(rim_vertices)

        rim_loop_cells = rim_cells(rim_vertices)
        for port in ports:
            if not port["cells"] <= rim_loop_cells:
                raise ValueError(
                    f"Rim port {list(port['bounds'])} must lie on the declared rim_loop_tile8"
                )
        rim_loop_tile8 = [[x, y] for x, y in rim_vertices]
    else:
        if not has_cut_rects:
            raise ValueError("mode='wall_abutted_cut' requires cut_rects_tile8")
        raw_cuts = spec["cut_rects_tile8"]
        if not isinstance(raw_cuts, list) or not raw_cuts:
            raise ValueError("cut_rects_tile8 must be a nonempty list")
        cut_cells = set()
        for i, rect in enumerate(raw_cuts):
            cut_cells |= rectangle_cells(list(parse_rect(rect, f"cut_rects_tile8[{i}]")))
        cut_vertices = _extract_cw_polygon(cut_cells)

        raw_walls = spec.get("wall_abutted_edges")
        if not isinstance(raw_walls, list) or not raw_walls:
            raise ValueError("mode='wall_abutted_cut' requires nonempty wall_abutted_edges")
        polygon_unit_edges: set[tuple[tuple[int, int], tuple[int, int]]] = set()
        for i in range(len(cut_vertices)):
            p0 = cut_vertices[i]
            p1 = cut_vertices[(i + 1) % len(cut_vertices)]
            dist = abs(p1[0] - p0[0]) + abs(p1[1] - p0[1])
            dx, dy = (p1[0] - p0[0]) // dist, (p1[1] - p0[1]) // dist
            for s in range(dist):
                polygon_unit_edges.add(
                    ((p0[0] + dx * s, p0[1] + dy * s), (p0[0] + dx * (s + 1), p0[1] + dy * (s + 1)))
                )
        for idx, wall_entry in enumerate(raw_walls):
            wc = _normalize_wall_abutted_edge(wall_entry, idx)
            w_edges = _wall_unit_edges(wc)
            missing = w_edges - polygon_unit_edges
            if missing:
                raise ValueError(
                    f"wall_abutted_edges[{idx}] ({wc['name']}) does not match the cut boundary "
                    f"(first unmatched unit edge: {sorted(missing)[0]})"
                )
            overlap = w_edges & abutted_unit_edges
            if overlap:
                raise ValueError(f"wall_abutted_edges[{idx}] overlaps an earlier wall_abutted_edges span")
            abutted_unit_edges |= w_edges
            wall_contacts.append(wc)

    min_x = min(x for x, _ in cut_cells)
    min_y = min(y for _, y in cut_cells)
    max_x = max(x for x, _ in cut_cells) + 1
    max_y = max(y for _, y in cut_cells) + 1
    cut_bounds = (min_x, min_y, max_x, max_y)

    # 1. Pit masks (0xC2 4x4 + 0xC3 3x3).
    mask_objs = _tile_scalable_blocks(
        cut_cells,
        cut_cells,
        cut_cells | overdraw_cells,
        ((PIT_MASK_4X4, 4), (PIT_MASK_3X3, 3)),
        layer=0,
        label="pit mask",
    )

    # 2. Rim runs and corners.
    straight_rim_objs, corner_rim_objs = _compile_rim_objects(
        cut_vertices, abutted_unit_edges, ports
    )

    # 3. Optional lower walk material (list=1).
    raw_lower = spec.get("lower_walk_rects_tile8", [])
    if not isinstance(raw_lower, list):
        raise ValueError("lower_walk_rects_tile8 must be a list")
    lower_cells: set[tuple[int, int]] = set()
    for i, rect in enumerate(raw_lower):
        lower_cells |= rectangle_cells(list(parse_rect(rect, f"lower_walk_rects_tile8[{i}]")))
    lower_objs = _tile_scalable_blocks(
        lower_cells,
        lower_cells,
        lower_cells | cut_cells,
        ((lower_material_id, 4),),
        layer=1,
        label="lower walk surface",
    )

    # 4. Existing removals & preserved 0x31/0x32 rails.
    removals, preserved_rails = _plan_removals_and_rails(
        extents, spec, cut_bounds, lower_material_id, bool(lower_objs)
    )

    edits: list[dict] = list(removals)
    for obj in mask_objs + straight_rim_objs + corner_rim_objs + preserved_rails + lower_objs:
        edits.append({"op": "append", "object": obj})

    plan = {
        "version": 1,
        "room": room_id,
        "rom_sha256": rom_sha256,
        "edits": edits,
    }

    bounds_tile8 = (
        list(parse_rect(spec["bounds_tile8"], "bounds_tile8"))
        if spec.get("bounds_tile8") is not None
        else [min_x, min_y, max_x, max_y]
    )
    pit_name = spec.get("name") or f"Room 0x{room_id:02X} {mode.replace('_', ' ')}"
    pit_entry: dict = {
        "name": pit_name,
        "bounds_tile8": bounds_tile8,
    }
    if overdraw_rects:
        pit_entry["allow_overdraw_tile8"] = overdraw_rects
    if "bed_object_ids" in spec and spec["bed_object_ids"] is not None:
        pit_entry["bed_object_ids"] = [
            format_hex(parse_int(v, "bed_object_ids")) for v in spec["bed_object_ids"]
        ]
    elif lower_objs:
        pit_entry["bed_object_ids"] = [format_hex(lower_material_id)]
    if "walk_surface_ids" in spec and spec["walk_surface_ids"] is not None:
        pit_entry["walk_surface_ids"] = [
            format_hex(parse_int(v, "walk_surface_ids")) for v in spec["walk_surface_ids"]
        ]
    elif lower_objs:
        pit_entry["walk_surface_ids"] = [format_hex(lower_material_id)]

    if mode == "closed_rim":
        pit_entry["rim_loop_tile8"] = rim_loop_tile8
        pit_entry["rim_ports"] = [port["audit"] for port in ports]
        pit_entry["verify_rim_orientation"] = True

    intent: dict = {
        "schema_version": 1,
        "room_id": f"0x{room_id:02X}",
        "routes": spec.get("routes", []),
        "pit_masks": [pit_entry],
        "door_access": spec.get("door_access", []),
    }
    if wall_contacts:
        intent["wall_contacts"] = wall_contacts

    return plan, intent


def run_plan_dry_run(
    z3ed: Path,
    rom: Path,
    plan: dict,
    *,
    experimental_page_tile16: bool = True,
) -> dict:
    """Validate a generated plan using z3ed dungeon-apply-object-plan (dry-run)."""
    import tempfile

    with tempfile.NamedTemporaryFile("w", suffix=".json", encoding="utf-8") as tf:
        json.dump(plan, tf, indent=2)
        tf.flush()
        cmd = [
            str(z3ed),
            "dungeon-apply-object-plan",
            f"--room=0x{plan['room']:X}",
            f"--rom={rom}",
            f"--object-plan={tf.name}",
            "--format=json",
        ]
        if experimental_page_tile16:
            cmd.append("--experimental-page-tile16")
        proc = subprocess.run(cmd, capture_output=True, text=True)
        if proc.returncode != 0:
            raise ValueError(
                f"z3ed dungeon-apply-object-plan dry-run failed (rc={proc.returncode}): "
                f"{(proc.stderr or proc.stdout).strip()}"
            )
        return json.loads(proc.stdout[proc.stdout.index("{") :])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--spec", required=True, type=Path, help="Declarative Tile8 pit/cut JSON spec")
    parser.add_argument("--rom", type=Path, help="Read-only ROM for sha256 binding and object extents")
    parser.add_argument(
        "--extents-json",
        type=Path,
        help="Optional pre-captured `z3ed dungeon-object-extents` JSON (offline test mode)",
    )
    parser.add_argument("--z3ed", default=None, help="Path to z3ed binary")
    parser.add_argument("--plan-out", type=Path, help="Output path for z3ed dungeon-apply-object-plan v1 JSON")
    parser.add_argument("--intent-out", type=Path, help="Output path for dungeon_route_audit.py intent JSON")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Run `z3ed dungeon-apply-object-plan` dry-run against --rom after compiling",
    )
    parser.add_argument(
        "--no-experimental-page-tile16",
        action="store_true",
        help="Omit --experimental-page-tile16 during --dry-run validation",
    )
    args = parser.parse_args(argv)

    try:
        spec = json.loads(args.spec.read_text(encoding="utf-8"))
        rom_bytes = args.rom.read_bytes() if args.rom else None
        extents = None
        if args.extents_json:
            ext_doc = json.loads(args.extents_json.read_text(encoding="utf-8"))
            extents = (
                ext_doc["Dungeon Object Extents"]["objects"]
                if "Dungeon Object Extents" in ext_doc
                else ext_doc["objects"]
            )
        elif args.rom and (
            spec.get("remove_bounds_tile8") is not None or spec.get("preserve_rails", True)
        ):
            z3ed = resolve_z3ed(args.z3ed)
            room_id = parse_int(spec["room_id"], "room_id")
            extents = fetch_room_extents(z3ed, args.rom, room_id)

        plan, intent = compile_pit_spec(spec, rom_bytes=rom_bytes, extents=extents)

        dry_run_receipt = None
        if args.dry_run:
            if not args.rom:
                raise ValueError("--dry-run requires --rom")
            z3ed = resolve_z3ed(args.z3ed)
            dry_run_receipt = run_plan_dry_run(
                z3ed,
                args.rom,
                plan,
                experimental_page_tile16=not args.no_experimental_page_tile16,
            )

        if args.plan_out:
            args.plan_out.parent.mkdir(parents=True, exist_ok=True)
            args.plan_out.write_text(json.dumps(plan, indent=2) + "\n", encoding="utf-8")
        if args.intent_out:
            args.intent_out.parent.mkdir(parents=True, exist_ok=True)
            args.intent_out.write_text(json.dumps(intent, indent=2) + "\n", encoding="utf-8")

        summary = {
            "room": f"0x{plan['room']:02X}",
            "mode": spec["mode"],
            "rom_sha256": plan["rom_sha256"],
            "edit_count": len(plan["edits"]),
            "plan_out": str(args.plan_out) if args.plan_out else None,
            "intent_out": str(args.intent_out) if args.intent_out else None,
        }
        if dry_run_receipt is not None:
            summary["dry_run"] = dry_run_receipt
        if not args.plan_out and not args.intent_out:
            print(json.dumps({"plan": plan, "intent": intent, **summary}, indent=2))
        else:
            print(json.dumps(summary, indent=2))
        return 0
    except subprocess.CalledProcessError as error:
        print(f"dungeon_pit_compiler: z3ed failed ({error.returncode}): {error.stderr.strip()}", file=sys.stderr)
    except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError) as error:
        print(f"dungeon_pit_compiler: {error}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())

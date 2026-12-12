#!/usr/bin/env python3
"""Fit an authored canopy kit to a resolved coastal ground grid. Output a design study."""

from __future__ import annotations

import argparse
from collections import deque
import json
import math
from pathlib import Path
import random


def neighbors(p):
    x, y = p
    return ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1))


def line(a, b):
    x, y = a
    dx, dy = b[0] - x, b[1] - y
    if dx and dy:
        raise ValueError("corridor segment must align to a map axis")
    step_x = (dx > 0) - (dx < 0)
    step_y = (dy > 0) - (dy < 0)
    return [(x + i * step_x, y + i * step_y) for i in range(max(abs(dx), abs(dy)) + 1)]


def path_between(a, b, allowed, rng):
    """Find a shortest land route between two design anchors, preferring long directional runs."""

    def score(p):
        return abs(b[0] - p[0]) + abs(b[1] - p[1])

    if a not in allowed or b not in allowed:
        raise ValueError(f"route anchor lies outside eligible ground: {a}, {b}")
    joints = [(a[0], b[1]), (b[0], a[1])]
    rng.shuffle(joints)
    for joint in joints:
        route = line(a, joint) + line(joint, b)[1:]
        if all(p in allowed for p in route):
            return route
    queue = deque([a])
    prev = {a: None}
    while queue:
        here = queue.popleft()
        if here == b:
            route = []
            while here is not None:
                route.append(here)
                here = prev[here]
            return route[::-1]
        for p in sorted(neighbors(here), key=score):
            if p in allowed and p not in prev:
                prev[p] = here
                queue.append(p)
    raise ValueError(f"no land route between {a} and {b}")


def web_inlet(route, walk, eligible, basin, rng):
    """Grow an optional landing behind a two-Tile16 mouth and leave approach space for the Jar."""
    candidates = []
    route_set = set(route)
    for ax, ay in sorted(route_set):
        for reach in (1, 2, 3):
            x, y = ax, ay - reach
            mouth = (x, y)
            approach = set(line((ax, ay), (x, y + 1)))
            pocket = {
                mouth,
                (x, y - 1),
                (x, y - 2),
                (x - 1, y - 2),
                (x + 1, y - 2),
                (x, y - 3),
            }
            walls = {
                (px + i, py + j)
                for px, py in pocket
                for i in (-1, 0, 1)
                for j in (-1, 0, 1)
            }
            walls -= pocket | {(x, y + 1)}
            if (pocket | walls) & walk or not (pocket | walls | approach) <= eligible:
                continue
            covered = len((pocket | walls) & basin)
            if covered < len(pocket | walls) * 0.65:
                continue
            score = (covered, -reach, rng.random())
            candidates.append((score, mouth, pocket, walls, approach, (ax, ay)))
    if not candidates:
        raise ValueError("no enclosed inlet with room for the web, stance and exit")
    _, mouth, pocket, walls, approach, junction = max(candidates)
    return mouth, pocket, walls, approach, junction


def contour(occupied, width, height, closed, kit):
    """Choose the authored convex/concave Tile16 for each 2x2 cell boundary."""

    def inside(x, y):
        if x < 0 or x >= width or y < 0 or y >= height:
            if x < 0 and "west" not in closed or x >= width and "east" not in closed:
                return False
            if y < 0 and "north" not in closed or y >= height and "south" not in closed:
                return False
            x, y = min(max(x, 0), width - 1), min(max(y, 0), height - 1)
        return (x // 2, y // 2) in occupied

    out = {}
    for bx, by in occupied:
        for y in (2 * by, 2 * by + 1):
            for x in (2 * bx, 2 * bx + 1):
                directions = [(0, -1, "N"), (0, 1, "S"), (-1, 0, "W"), (1, 0, "E")]
                missing = "".join(
                    label for dx, dy, label in directions if not inside(x + dx, y + dy)
                )
                if not missing:
                    concave = [
                        name
                        for dx, dy, name in (
                            (-1, -1, "nw"),
                            (1, -1, "ne"),
                            (-1, 1, "sw"),
                            (1, 1, "se"),
                        )
                        if not inside(x + dx, y + dy)
                    ]
                    missing = "".join(concave) or "fill"
                if missing not in kit:
                    raise ValueError(
                        f"no authored canopy tile for {missing} at {(x, y)}"
                    )
                out[x, y] = kit[missing]
    return out


def fit_trees(bed, kit, tree, width, height, closed, rng, reserved):
    if not tree or not tree[0] or any(len(row) != len(tree[0]) for row in tree):
        raise ValueError("tree formation must be rectangular and nonempty")
    h, w = len(tree), len(tree[0])
    legal = []
    for y in range(1 - h, height):
        for x in range(1 - w, width):
            if (
                x < 0
                and "west" not in closed
                or x + w > width
                and "east" not in closed
                or y < 0
                and "north" not in closed
                or y + h > height
                and "south" not in closed
            ):
                continue
            cells = {
                (x + i, y + j)
                for i in range(w)
                for j in range(h)
                if 0 <= x + i < width and 0 <= y + j < height
            }
            if (
                len(cells) >= max(1, w * h // 3)
                and cells.isdisjoint(reserved)
                and all(bed.get(p) == kit["fill"] for p in cells)
            ):
                legal.append(((x, y), cells))
    best = []
    best_score = -1
    for _ in range(12):
        order = legal.copy()
        rng.shuffle(order)
        # Prefer complete trees. Random ordering within that group staggers adjacent crowns.
        order.sort(key=lambda choice: len(choice[1]) < w * h)
        planted, used = [], set()
        for origin, cells in order:
            if cells.isdisjoint(used):
                planted.append((origin, cells))
                used.update(cells)
        if len(used) > best_score:
            best, best_score = planted, len(used)
    for (x, y), cells in best:
        for px, py in cells:
            bed[px, py] = tree[py - y][px - x]
    return [
        {"xy": list(origin), "visible_tiles": len(cells)} for origin, cells in best
    ], len(legal)


def feature_cells(formations, eligible):
    """Resolve authored features at tile scale. Null leaves the terrain visible."""
    painted = {}
    names = []
    for formation in formations:
        name = formation["name"]
        x, y = formation["origin"]
        if not (isinstance(x, int) and not isinstance(x, bool) and
                isinstance(y, int) and not isinstance(y, bool)):
            raise ValueError(f"{name}: origin must be integers, got {formation['origin']}")
        tiles = formation["tiles"]
        if not tiles or not tiles[0] or any(len(row) != len(tiles[0]) for row in tiles):
            raise ValueError(f"{name}: use a rectangular Tile16 formation")
        cells = {}
        for dy, row in enumerate(tiles):
            for dx, tile in enumerate(row):
                if tile is None:
                    continue
                position = (x + dx, y + dy)
                if type(tile) is not int or not 0 <= tile <= 0xFFF:
                    raise ValueError(f"{name}: invalid Tile16 {tile!r}")
                if position not in eligible or position in painted:
                    raise ValueError(
                        f"{name}: protected ground or another formation at {position}"
                    )
                cells[position] = tile
        if not cells:
            raise ValueError(f"{name}: empty formation")
        painted.update(cells)
        names.append({"name": name, "origin": [x, y], "painted_tile16": len(cells)})
    return painted, names


def generate(ground, eligible_cells, spec, seed):
    """Return a new Tile16 grid and a reproducible layout. All inputs stay unchanged."""
    if not ground or not ground[0]:
        raise ValueError("ground grid must be nonempty")
    height, width = len(ground), len(ground[0])
    if width % 2 or height % 2 or any(len(row) != width for row in ground):
        raise ValueError("use a rectangular grid with even Tile16 dimensions")
    eligible_cells = set(map(tuple, eligible_cells))
    if any(not (0 <= x < width and 0 <= y < height) for x, y in eligible_cells):
        raise ValueError("eligibility mask extends outside the ground grid")
    if any(rx <= 0 or ry <= 0 for _, _, rx, ry in spec["lobes"]):
        raise ValueError("canopy lobe radii must be positive")
    closed = set(spec["closed_edges"])
    if closed - {"north", "east", "south", "west"}:
        raise ValueError("unknown closed edge")
    paint, features = feature_cells(spec.get("formations", []), eligible_cells)
    eligible = {
        (x // 2, y // 2)
        for x, y in eligible_cells
        if x % 2 == 0
        and y % 2 == 0
        and {(x + 1, y), (x, y + 1), (x + 1, y + 1)} <= eligible_cells
    }
    rng = random.Random(seed)
    phases = [rng.uniform(-math.pi, math.pi) for _ in range(2)]
    basin = set()
    for x, y in sorted(eligible):
        wobble = 0.13 * math.sin(0.61 * x + phases[0]) + 0.11 * math.cos(
            0.76 * y + phases[1]
        )
        if any(
            ((x - cx) / rx) ** 2 + ((y - cy) / ry) ** 2 < 1 + wobble
            for cx, cy, rx, ry in spec["lobes"]
        ):
            basin.add((x, y))
    anchors = [tuple(p) for p in spec["route_anchors"]]
    if len(anchors) < 2:
        raise ValueError("two or more route anchors required")
    route = [anchors[0]]
    for a, b in zip(anchors, anchors[1:]):
        unused = eligible - (set(route) - {a})
        route.extend(path_between(a, b, unused, rng)[1:])
    walk = set(route)
    # Widen turns onto safe ground; maintain occasional 32px straight approaches.
    for a, b, c in zip(route, route[1:], route[2:]):
        if a[0] != c[0] and a[1] != c[1]:
            corner = (a[0] + c[0] - b[0], a[1] + c[1] - b[1])
            if corner in eligible:
                walk.add(corner)
    mouth, pocket, walls, approach, junction = web_inlet(
        route, walk, eligible, basin, rng
    )
    basin = (basin | walls) - walk - pocket - approach
    kit = spec["edge_tiles"]
    bed = contour(basin, width, height, closed, kit)
    out = [row.copy() for row in ground]
    placements, legal = fit_trees(
        bed, kit, spec["tree_tiles"], width, height, closed, rng, paint.keys()
    )
    bed.update(paint)
    for (x, y), t in bed.items():
        out[y][x] = t
    assert set(bed) <= eligible_cells
    layout = {
        "seed": seed,
        "block_pixels": 32,
        "eligible_blocks": len(eligible),
        "basin_tile16": len(basin) * 4,
        "legal_tree_origins_before_packing": legal,
        "trees": placements,
        "main_block_route": route,
        "turning_floor_blocks": sorted(walk - set(route)),
        "web_mouth_tile16": [2 * mouth[0], 2 * mouth[1]],
        "web_stance_block": [mouth[0], mouth[1] + 1],
        "web_pocket_block": [mouth[0], mouth[1] - 2],
        "web_junction_block": junction,
    }
    if features:
        layout["authored_features"] = features
    return out, layout


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "spec",
        type=Path,
        help="JSON with resolved ground, eligibility mask, canopy kit and route anchors",
    )
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument(
        "--out", type=Path, required=True, help="output JSON containing grid and layout"
    )
    args = parser.parse_args()
    spec = json.loads(args.spec.read_text())
    if args.out.resolve() == args.spec.resolve():
        parser.error("choose a separate output path")
    grid, layout = generate(
        spec["ground"], set(map(tuple, spec["eligible_cells"])), spec, args.seed
    )
    args.out.write_text(
        json.dumps({"grid": grid, "layout": layout}, separators=(",", ":")) + "\n"
    )


if __name__ == "__main__":
    main()

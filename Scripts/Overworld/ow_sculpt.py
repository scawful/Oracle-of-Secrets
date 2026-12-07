#!/usr/bin/env python3
"""Declarative Overworld Island Autotiler & Multi-Tile Stamp Sculptor.

Solves 4-neighbor / 8-neighbor ALTTP / Oracle of Secrets terrain transitions
(deep water, shallow water, sand beach, flat grass, paths/stone plazas, and
raised grass cliffs / jungle terraces) from a declarative 32x32 or 64x64
ASCII/JSON blueprint, places verified multi-tile stamps with hard overlap,
ground-type, and clearance checks, auto-clears stray ``0xC80``/``0xC7C``/``0x387``
border crumbs unless explicitly walled, and emits/applies native ``z3ed
overworld-set-tiles`` plans.

STRICT NATIVE-Z3ED RULE:
  This script NEVER opens or mutates ROM bytes directly. Every ROM write is
  executed exclusively by invoking installed Dev ``z3ed overworld-set-tiles``
  against an explicit scratch ROM path (dry-run by default; live project ROMs,
  ``Roms/``, and ``DevBuilds/`` are unconditionally refused).

Usage:
  # Dry-run plan generation + native z3ed validation (default, zero writes):
  python3 Scripts/Overworld/ow_sculpt.py \\
      --blueprint island.json --rom /path/to/scratch.sfc --out-plan plan.json

  # Apply cleanly to an explicit scratch ROM via native Dev z3ed:
  python3 Scripts/Overworld/ow_sculpt.py \\
      --blueprint island.json --rom /path/to/scratch.sfc --out-plan plan.json --write
"""
from __future__ import annotations

import argparse
from collections import deque
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
for _rel in ("Scripts/Build", "Scripts/Overworld", "Scripts/Tools"):
    _p = str(REPO_ROOT / _rel)
    if _p not in sys.path:
        sys.path.insert(0, _p)

import lyra_biome_catalog as lbc  # noqa: E402

PLAN_SCHEMA = "oos_ow_sculpt_plan_v1"
BLUEPRINT_SCHEMA = "oos_ow_blueprint_v1"

DEFAULT_DEV_Z3ED = Path.home() / ".local" / "yaze" / "dev" / "current" / "z3ed"

# Declarative ASCII terrain legend:
#   ~ : deep water (level 0)
#   r : rough water 0x81A (level 0)
#   < : strong sea current W 0x7F4 (level 0)
#   > : strong sea current E 0x7F6 (level 0)
#   # : explicit closed wall 0xC80 (level 0)
#   . : shallow water (level 1)
#   s : sand beach (level 2)
#   g : flat grass (level 3)
#   p : path / stone plaza / stepping stones (level 3)
#   c : raised cliff plateau / jungle terrace (level 4)
#   = : wooden stairs cut into south cliff face (level 4)
TERRAIN_LEVEL: dict[str, int] = {
    "~": 0,
    "r": 0,
    "<": 0,
    ">": 0,
    "#": 0,
    ".": 1,
    "s": 2,
    "g": 3,
    "p": 3,
    "c": 4,
    "=": 4,
}

VALID_GRID_DIMS: frozenset[tuple[int, int]] = frozenset({
    (32, 32),
    (64, 32),
    (32, 64),
    (64, 64),
})

PROTECTED_ROM_FRAGMENTS: tuple[str, ...] = (
    "oracle-of-secrets.yazeproj",
    "/zelda/devbuilds/",
    "/oracle-of-secrets/roms/",
)


class SculptError(ValueError):
    """Base exception for blueprint validation, overlap, clearance, or safety failures."""


class MorphologyError(SculptError):
    """Raised when terrain geometry has broken corners, 1-tile pinches, or skipped tiers."""


class OverlapError(SculptError):
    """Raised when stamps overlap each other or intrude into reserved zones."""


class ClearanceError(SculptError):
    """Raised when a stamp lacks valid ground, front walkable plaza, or beach reachability."""


class ProtectedRomError(SculptError):
    """Raised when attempting to write to a protected/live ROM path."""


def parse_hex_int(value: str | int) -> int:
    if isinstance(value, int):
        return value
    s = str(value).strip()
    if s.startswith("$"):
        return int(s[1:], 16)
    return int(s, 0)


def resolve_z3ed_bin(explicit: Path | None = None) -> Path:
    candidates: list[Path] = []
    if explicit:
        candidates.append(explicit.expanduser())
    env_bin = os.environ.get("OOS_Z3ED_BIN")
    if env_bin:
        candidates.append(Path(env_bin).expanduser())
    candidates.append(DEFAULT_DEV_Z3ED)
    on_path = shutil.which("z3ed")
    if on_path:
        candidates.append(Path(on_path))
    for cand in candidates:
        if cand.is_file() and os.access(cand, os.X_OK):
            return cand.resolve()
    raise FileNotFoundError(
        f"Executable Dev z3ed not found (checked --z3ed, OOS_Z3ED_BIN, {DEFAULT_DEV_Z3ED}, PATH)"
    )


def assert_scratch_rom_path(rom_path: Path) -> None:
    """Unconditionally refuse writes to live project ROMs, Roms/, or DevBuilds/ (case-insensitive for APFS)."""
    expanded = rom_path.expanduser()
    resolved_path = expanded.resolve()
    candidates = {expanded.as_posix().lower(), resolved_path.as_posix().lower()}
    for norm in candidates:
        for frag in PROTECTED_ROM_FRAGMENTS:
            if frag in norm:
                raise ProtectedRomError(
                    f"Refusing write to protected ROM path '{resolved_path}' (matched '{frag}'). "
                    "Copy the ROM to an isolated scratch path first."
                )
    # Also refuse any path directly inside a Roms/ directory outside scratch/temp roots.
    parent_names = {p.name.lower() for p in (*expanded.parents, *resolved_path.parents)}
    resolved_lower = resolved_path.as_posix().lower()
    if (
        "roms" in parent_names
        and "oracle-of-secrets-scratch" not in resolved_lower
        and "/tmp/" not in resolved_lower
        and "/var/folders/" not in resolved_lower
    ):
        raise ProtectedRomError(
            f"Refusing write inside a Roms/ directory: '{resolved_path}'. Use an explicit scratch ROM copy."
        )


def load_blueprint(path: Path) -> dict[str, Any]:
    """Load a JSON or header+ASCII blueprint file."""
    text = path.read_text(encoding="utf-8")
    stripped = text.lstrip()
    if stripped.startswith("{"):
        return json.loads(text)
    # Lightweight ASCII format: JSON metadata block followed by '---' line and ASCII grid.
    if "\n---\n" in text:
        header_txt, grid_txt = text.split("\n---\n", 1)
        bp = json.loads(header_txt)
        rows = [line.rstrip("\r") for line in grid_txt.splitlines() if line.strip()]
        bp["terrain"] = rows
        return bp
    raise SculptError(f"Unsupported blueprint format in {path}: expected JSON or '<json>\\n---\\n<ascii grid>'")


def _parse_terrain_grid(bp: dict[str, Any]) -> list[str]:
    rows = bp.get("terrain")
    if not isinstance(rows, list) or not rows:
        raise SculptError("Blueprint 'terrain' must be a non-empty list of equal-length ASCII strings")
    grid = [str(r) for r in rows]
    h = len(grid)
    w = len(grid[0])
    if any(len(r) != w for r in grid):
        bad = [i for i, r in enumerate(grid) if len(r) != w]
        raise SculptError(f"Blueprint terrain rows have inconsistent widths (expected {w}, bad rows: {bad[:5]})")
    if (w, h) not in VALID_GRID_DIMS:
        raise SculptError(
            f"Blueprint terrain dimensions {w}x{h} unsupported; expected one of {sorted(VALID_GRID_DIMS)}"
        )
    for y, row in enumerate(grid):
        for x, ch in enumerate(row):
            if ch not in TERRAIN_LEVEL:
                raise SculptError(
                    f"Unknown terrain symbol '{ch}' at ({x},{y}); valid symbols: {''.join(sorted(TERRAIN_LEVEL))}"
                )
    return grid


def _level_at(grid: list[str], x: int, y: int) -> int:
    h = len(grid)
    w = len(grid[0])
    # Clamp out-of-bounds to the edge cell so cross-seam islands stay open & continuous.
    cx = min(max(x, 0), w - 1)
    cy = min(max(y, 0), h - 1)
    return TERRAIN_LEVEL[grid[cy][cx]]


def _char_at(grid: list[str], x: int, y: int) -> str:
    h = len(grid)
    w = len(grid[0])
    cx = min(max(x, 0), w - 1)
    cy = min(max(y, 0), h - 1)
    return grid[cy][cx]


def _is_covered_by_2x2(mask_fn, x: int, y: int) -> bool:
    """True iff (x,y) belongs to at least one complete 2x2 block inside mask_fn."""
    for ox in (-1, 0):
        for oy in (-1, 0):
            if (
                mask_fn(x + ox, y + oy)
                and mask_fn(x + ox + 1, y + oy)
                and mask_fn(x + ox, y + oy + 1)
                and mask_fn(x + ox + 1, y + oy + 1)
            ):
                return True
    return False


def _check_mask_autotile_valid(
    mask_fn,
    w: int,
    h: int,
    layer_name: str,
    *,
    allow_double_diagonals: bool = False,
    require_2x2: bool = True,
) -> list[str]:
    """Validate that a binary elevation/layer mask has zero impossible ALTTP corners."""
    errors: list[str] = []
    for y in range(h):
        for x in range(w):
            if not mask_fn(x, y):
                continue
            n = not mask_fn(x, y - 1)
            s = not mask_fn(x, y + 1)
            ww = not mask_fn(x - 1, y)
            e = not mask_fn(x + 1, y)
            if (n and s) or (ww and e):
                errors.append(
                    f"1-tile pinch in '{layer_name}' at ({x},{y}) (out: N={n} S={s} W={ww} E={e}); widen to >=2 tiles"
                )
                continue
            if require_2x2 and not _is_covered_by_2x2(mask_fn, x, y):
                errors.append(
                    f"1-tile spike/finger in '{layer_name}' at ({x},{y}) not covered by any 2x2 block; "
                    "widen to >=2x2 or prune spike"
                )
                continue
            if not (n or s or ww or e) and not allow_double_diagonals:
                diags = [
                    name
                    for name, cond in (
                        ("NW", not mask_fn(x - 1, y - 1)),
                        ("NE", not mask_fn(x + 1, y - 1)),
                        ("SW", not mask_fn(x - 1, y + 1)),
                        ("SE", not mask_fn(x + 1, y + 1)),
                    )
                    if cond
                ]
                if len(diags) > 1:
                    errors.append(
                        f"Multi-diagonal inner corner {diags} in '{layer_name}' at ({x},{y}); "
                        "ALTTP Tile16 only supports single-diagonal inner bevels"
                    )
    return errors


def normalize_terrain_grid(grid: list[str]) -> list[str]:
    """Deterministically normalize a rough ASCII island blueprint to clean ALTTP morphology.

    Guarantees:
      1. >=2x2 grass polygon thickness (prunes 1-tile spikes/fingers without touching cliffs 'c'/'=').
      2. >=1 full interior 0xC82 sand tile between grass ('g'/'p') and sand-to-shallow shore tiles.
      3. No 1-tile-wide south cove notches in sand (so 0xB02/0xB0A emit cleanly).
      4. >=1 shallow collar around all sand edges with >=2x2 shallow thickness (zero sand->deep snaps).
    """
    h = len(grid)
    w = len(grid[0])
    cells = [list(r) for r in grid]

    def lvl(x: int, y: int) -> int:
        cx = min(max(x, 0), w - 1)
        cy = min(max(y, 0), h - 1)
        return TERRAIN_LEVEL[cells[cy][cx]]

    # 1. Iteratively prune 1-tile grass spikes/fingers (only mutable 'g', never cliffs/paths).
    for _ in range(4):
        changed = False
        mask_g = lambda x, y: lvl(x, y) >= 3
        to_demote = [
            (x, y)
            for y in range(h)
            for x in range(w)
            if cells[y][x] == "g" and not _is_covered_by_2x2(mask_g, x, y)
        ]
        for x, y in to_demote:
            cells[y][x] = "s"
            changed = True
        if not changed:
            break

    # 2. Dilate >=2-tile sand buffer around every grass/cliff cell (Chebyshev dist 1..2 -> sand),
    # guaranteeing every sand cell cardinally adjacent to grass has all 8 neighbors >= sand (pure 0xC82).
    grass_pts = [(x, y) for y in range(h) for x in range(w) if TERRAIN_LEVEL[cells[y][x]] >= 3]
    for gx, gy in grass_pts:
        # Ring 1: direct 8-neighbors of grass -> at least sand
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                nx, ny = gx + dx, gy + dy
                if 0 <= nx < w and 0 <= ny < h and cells[ny][nx] != "#" and TERRAIN_LEVEL[cells[ny][nx]] < 2:
                    cells[ny][nx] = "s"
        # Ring 2 around cardinal neighbors of grass -> ensure those cardinal sand cells stay pure 0xC82
        for cdx, cdy in ((0, -1), (0, 1), (-1, 0), (1, 0)):
            sx, sy = gx + cdx, gy + cdy
            if 0 <= sx < w and 0 <= sy < h and TERRAIN_LEVEL[cells[sy][sx]] == 2:
                for dy in (-1, 0, 1):
                    for dx in (-1, 0, 1):
                        nx, ny = sx + dx, sy + dy
                        if 0 <= nx < w and 0 <= ny < h and cells[ny][nx] != "#" and TERRAIN_LEVEL[cells[ny][nx]] < 2:
                            cells[ny][nx] = "s"

    # 3. Fill 1-tile notches/pinches in sand (especially 1-tile south bays that break B02/B0A) & prune spikes.
    for _ in range(4):
        changed = False
        for y in range(1, h - 1):
            for x in range(1, w - 1):
                if cells[y][x] in (".", "~") and TERRAIN_LEVEL[cells[y][x]] < 2:
                    w_s = lvl(x - 1, y) >= 2
                    e_s = lvl(x + 1, y) >= 2
                    n_s = lvl(x, y - 1) >= 2
                    s_s = lvl(x, y + 1) >= 2
                    if (w_s and e_s) or (n_s and s_s):
                        cells[y][x] = "s"
                        changed = True
        mask_s = lambda x, y: lvl(x, y) >= 2
        for y in range(h):
            for x in range(w):
                if cells[y][x] == "s" and not _is_covered_by_2x2(mask_s, x, y):
                    # Only prune if not directly buffering grass.
                    if all(lvl(x + dx, y + dy) < 3 for dx in (-1, 0, 1) for dy in (-1, 0, 1)):
                        cells[y][x] = "."
                        changed = True
        if not changed:
            break

    # 4. Auto-dilate rounded octagonal shallow collar around every sand cell
    #    (cardinal dist <= 2, diagonal dist <= 1) so outer shallow corners are naturally beveled
    #    with zero sharp 90-degree fangs (H 2DA|2F6, H 2F6|B04, H 2DB|2D9, H 2D9|2DC).
    sand_pts = [(x, y) for y in range(h) for x in range(w) if TERRAIN_LEVEL[cells[y][x]] >= 2]
    for sx, sy in sand_pts:
        for dy in (-2, -1, 0, 1, 2):
            for dx in (-2, -1, 0, 1, 2):
                if abs(dx) + abs(dy) > 2:
                    continue
                nx, ny = sx + dx, sy + dy
                if 0 <= nx < w and 0 <= ny < h and cells[ny][nx] in ("~", "r", "<", ">"):
                    cells[ny][nx] = "."
    # Ensure shallow bays >= 2 tiles wide and bevel any sharp 90-degree shallow outer corners
    # that aren't directly buffering sand.
    for _ in range(4):
        changed = False
        for y in range(1, h - 1):
            for x in range(1, w - 1):
                if cells[y][x] in ("~", "r", "<", ">"):
                    if (lvl(x - 1, y) >= 1 and lvl(x + 1, y) >= 1) or (lvl(x, y - 1) >= 1 and lvl(x, y + 1) >= 1):
                        cells[y][x] = "."
                        changed = True
        mask_sh = lambda x, y: lvl(x, y) >= 1
        for y in range(h):
            for x in range(w):
                if cells[y][x] == ".":
                    if not _is_covered_by_2x2(mask_sh, x, y):
                        if all(lvl(x + dx, y + dy) < 2 for dx in (-1, 0, 1) for dy in (-1, 0, 1)):
                            cells[y][x] = "~"
                            changed = True
                            continue
                    # Bevel sharp 90-degree shallow corners (N&W with NE&SW deep, etc.) if not touching sand.
                    n_d = not mask_sh(x, y - 1)
                    s_d = not mask_sh(x, y + 1)
                    w_d = not mask_sh(x - 1, y)
                    e_d = not mask_sh(x + 1, y)
                    is_sharp_90 = (
                        (n_d and w_d and not mask_sh(x + 1, y - 1) and not mask_sh(x - 1, y + 1))
                        or (n_d and e_d and not mask_sh(x - 1, y - 1) and not mask_sh(x + 1, y + 1))
                        or (s_d and w_d and not mask_sh(x + 1, y + 1) and not mask_sh(x - 1, y - 1))
                        or (s_d and e_d and not mask_sh(x - 1, y + 1) and not mask_sh(x + 1, y - 1))
                    )
                    if is_sharp_90 and all(lvl(x + dx, y + dy) < 2 for dx in (-1, 0, 1) for dy in (-1, 0, 1)):
                        cells[y][x] = "~"
                        changed = True
        if not changed:
            break

    return ["".join(r) for r in cells]


def _extract_cliff_components(grid: list[str]) -> list[set[tuple[int, int]]]:
    h = len(grid)
    w = len(grid[0])
    visited: set[tuple[int, int]] = set()
    comps: list[set[tuple[int, int]]] = []
    for y in range(h):
        for x in range(w):
            if grid[y][x] in ("c", "=") and (x, y) not in visited:
                comp: set[tuple[int, int]] = set()
                q = deque([(x, y)])
                visited.add((x, y))
                while q:
                    cx, cy = q.popleft()
                    comp.add((cx, cy))
                    for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                        nx, ny = cx + dx, cy + dy
                        if 0 <= nx < w and 0 <= ny < h and grid[ny][nx] in ("c", "=") and (nx, ny) not in visited:
                            visited.add((nx, ny))
                            q.append((nx, ny))
                comps.append(comp)
    return comps


def validate_terrain_morphology(grid: list[str], biome_def: dict[str, Any], path_style: str) -> None:
    """Validate elevation buffering, corner solvability, and cliff geometry."""
    h = len(grid)
    w = len(grid[0])
    errors: list[str] = []

    # 1. Elevation jump check (cannot skip shallow between deep & sand, sand between shallow & grass, etc.)
    for y in range(h):
        for x in range(w):
            lvl = TERRAIN_LEVEL[grid[y][x]]
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    if dx == 0 and dy == 0:
                        continue
                    nlvl = _level_at(grid, x + dx, y + dy)
                    if abs(lvl - nlvl) > 1:
                        errors.append(
                            f"Elevation jump ({lvl} -> {nlvl}) between ({x},{y}) '{grid[y][x]}' "
                            f"and ({x+dx},{y+dy}) '{_char_at(grid, x+dx, y+dy)}': insert intermediate terrain band"
                        )
                        if len(errors) >= 12:
                            break
                if len(errors) >= 12:
                    break
            if len(errors) >= 12:
                break
        if len(errors) >= 12:
            break

    # 2. Check shallow, sand, grass autotile masks for >=2x2 thickness, pinches, and unsolvable corners.
    if not errors:
        errors.extend(_check_mask_autotile_valid(lambda x, y: _level_at(grid, x, y) >= 1, w, h, "shallow"))
        errors.extend(_check_mask_autotile_valid(lambda x, y: _level_at(grid, x, y) >= 2, w, h, "sand"))
        errors.extend(_check_mask_autotile_valid(lambda x, y: _level_at(grid, x, y) >= 3, w, h, "grass"))

    # 2b. Enforce >=1 full interior 0xC82 sand tile between grass (F60..F6B) and shoreline tiles,
    #     and forbid 1-tile-wide south cove notches in sand (which break B02/B0A).
    if not errors:
        for y in range(h):
            for x in range(w):
                lvl = TERRAIN_LEVEL[grid[y][x]]
                if lvl >= 3:
                    for dx, dy in ((0, -1), (0, 1), (-1, 0), (1, 0)):
                        sx, sy = x + dx, y + dy
                        if 0 <= sx < w and 0 <= sy < h and TERRAIN_LEVEL[grid[sy][sx]] == 2:
                            if any(
                                _level_at(grid, sx + ndx, sy + ndy) <= 1
                                for ndx in (-1, 0, 1)
                                for ndy in (-1, 0, 1)
                            ):
                                errors.append(
                                    f"Grass at ({x},{y}) touches shoreline sand at ({sx},{sy}) with no full 0xC82 "
                                    "sand buffer (would produce V F60/B10, V C90/F62, or V F68/542); widen sand band "
                                    "by >=1 tile or use --auto-smooth"
                                )
                                break
                elif lvl == 2:
                    # Forbid 1-tile south shallow bay notch directly below sand (not sw and not se -> breaks B02/B0A).
                    s_out = _level_at(grid, x, y + 1) < 2
                    n_out = _level_at(grid, x, y - 1) < 2
                    w_out = _level_at(grid, x - 1, y) < 2
                    e_out = _level_at(grid, x + 1, y) < 2
                    if s_out and not (n_out or w_out or e_out):
                        sw_out = _level_at(grid, x - 1, y + 1) < 2
                        se_out = _level_at(grid, x + 1, y + 1) < 2
                        if not sw_out and not se_out:
                            errors.append(
                                f"1-tile-wide south cove notch below sand at ({x},{y}) breaks 0xB02/0xB0A cove pairing; "
                                "widen south cove to >=2 shallow tiles or fill notch"
                            )
                if len(errors) >= 16:
                    break
            if len(errors) >= 16:
                break

    # 3. Check path mask if autotile_8 path style is used.
    paths = biome_def["terrain"].get("paths", {})
    if any("p" in row for row in grid):
        if path_style not in paths:
            errors.append(f"Unknown path_style '{path_style}' for biome '{biome_def['id']}'; choices: {sorted(paths)}")
        else:
            pdef = paths[path_style]
            if pdef.get("style") == "autotile_8":
                errors.extend(
                    _check_mask_autotile_valid(
                        lambda x, y: _char_at(grid, x, y) == "p",
                        w,
                        h,
                        f"path({path_style})",
                        allow_double_diagonals=(path_style == "stone_plaza"),
                    )
                )
            # Ensure path cells sit on interior grass (not clobbering grass/sand transition edges).
            for y in range(h):
                for x in range(w):
                    if grid[y][x] == "p":
                        if any(_level_at(grid, x + dx, y + dy) < 3 for dx in (-1, 0, 1) for dy in (-1, 0, 1)):
                            errors.append(
                                f"Path cell 'p' at ({x},{y}) touches sand/water; keep >=1 grass buffer tile around paths"
                            )

    # 4. Validate cliff components according to biome cliff style.
    cliff_def = biome_def["terrain"]["cliff_plateau"]
    cliff_style = cliff_def["style"]
    comps = _extract_cliff_components(grid)
    if cliff_style == "jungle_terrace":
        if comps:
            errors.extend(_check_mask_autotile_valid(lambda x, y: _level_at(grid, x, y) >= 4, w, h, "jungle_terrace"))
            for y in range(h):
                for x in range(w):
                    if grid[y][x] == "=":
                        errors.append(f"Stairs marker '=' at ({x},{y}) is only supported for raised_grass_cliff")
    elif cliff_style == "raised_grass_cliff":
        min_w = int(cliff_def.get("min_width", 5))
        min_h = int(cliff_def.get("min_height", 6))
        for idx, comp in enumerate(comps):
            xs = [p[0] for p in comp]
            ys = [p[1] for p in comp]
            x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
            cw, ch = x1 - x0 + 1, y1 - y0 + 1
            if cw < min_w or ch < min_h:
                errors.append(
                    f"Raised cliff plateau #{idx} at ({x0}..{x1},{y0}..{y1}) is {cw}x{ch}; "
                    f"minimum size for clean ALTTP cliff walls is {min_w}x{min_h}"
                )
            expected = {(x, y) for y in range(y0, y1 + 1) for x in range(x0, x1 + 1)}
            if comp != expected:
                errors.append(
                    f"Raised cliff plateau #{idx} at ({x0}..{x1},{y0}..{y1}) must be a solid rectangle "
                    "for clean 2-row north bevel + 3-row south cliff wall framing"
                )
            # Ensure at least 1 interior grass cell surrounds the cliff plateau cleanly.
            for x in range(x0 - 1, x1 + 2):
                for y in (y0 - 1, y1 + 1):
                    if 0 <= x < w and 0 <= y < h and _level_at(grid, x, y) < 3:
                        errors.append(f"Raised cliff #{idx} touches non-grass at ({x},{y}); add >=1 grass margin")
            # Validate optional '=' stair markers on south wall.
            stair_cells = sorted(p for p in comp if grid[p[1]][p[0]] == "=")
            if stair_cells:
                stair_xs = sorted({p[0] for p in stair_cells})
                if len(stair_xs) != 2 or stair_xs[1] != stair_xs[0] + 1:
                    errors.append(
                        f"Cliff #{idx} stairs '=' must span exactly 2 adjacent columns (got cols {stair_xs})"
                    )
                elif stair_xs[0] < x0 + 2 or stair_xs[1] > x1 - 2:
                    errors.append(
                        f"Cliff #{idx} stairs at cols {stair_xs} need >=2 cliff wall columns on both sides"
                    )

    if errors:
        raise MorphologyError("Terrain morphology validation failed:\n  - " + "\n  - ".join(errors[:20]))


def _solve_8neighbor(mask_fn, x: int, y: int, edges: dict[str, str], fill: str) -> int:
    n = not mask_fn(x, y - 1)
    s = not mask_fn(x, y + 1)
    w = not mask_fn(x - 1, y)
    e = not mask_fn(x + 1, y)
    nw = not mask_fn(x - 1, y - 1)
    ne = not mask_fn(x + 1, y - 1)
    sw = not mask_fn(x - 1, y + 1)
    se = not mask_fn(x + 1, y + 1)

    if n and w:
        key = "outer_NW"
    elif n and e:
        key = "outer_NE"
    elif s and w:
        key = "outer_SW"
    elif s and e:
        key = "outer_SE"
    elif n:
        key = "N"
    elif s:
        key = "S"
    elif w:
        key = "W"
    elif e:
        key = "E"
    elif nw:
        key = "inner_NW"
    elif ne:
        key = "inner_NE"
    elif sw:
        key = "inner_SW"
    elif se:
        key = "inner_SE"
    else:
        return parse_hex_int(fill)
    return parse_hex_int(edges[key])


def _solve_shallow_tile(grid: list[str], x: int, y: int, sh_def: dict[str, Any]) -> int:
    e = sh_def["edges_to_deep"]
    out = lambda px, py: _level_at(grid, px, py) < 1
    n, s, w, ee = out(x, y - 1), out(x, y + 1), out(x - 1, y), out(x + 1, y)
    nw, ne, sw, se = out(x - 1, y - 1), out(x + 1, y - 1), out(x - 1, y + 1), out(x + 1, y + 1)

    if n:
        if w and sw:
            key = "outer_NW_steep"
        elif ee and se:
            key = "outer_NE_steep"
        elif not ne and not ee:
            key = "outer_NW"
        elif not nw and not w:
            key = "outer_NE"
        else:
            key = "N"
    elif s:
        if w and nw:
            key = "outer_SW"
        elif ee and ne:
            key = "outer_SE"
        elif not se and not ee:
            key = "outer_SW_diag"
        elif not sw and not w:
            key = "outer_SE_diag"
        else:
            key = "S"
    elif w:
        key = "W"
    elif ee:
        key = "E"
    elif nw:
        key = "inner_NW"
    elif ne:
        key = "inner_NE"
    elif sw:
        key = "inner_SW"
    elif se:
        key = "inner_SE"
    else:
        return parse_hex_int(sh_def["fill"])
    return parse_hex_int(e[key])


def _solve_sand_tile(grid: list[str], x: int, y: int, sd_def: dict[str, Any]) -> tuple[int, bool]:
    """Return (tile16_id, is_interior_sand)."""
    e = sd_def["edges_to_shallow"]
    out = lambda px, py: _level_at(grid, px, py) < 2
    n, s, w, ee = out(x, y - 1), out(x, y + 1), out(x - 1, y), out(x + 1, y)
    nw, ne, sw, se = out(x - 1, y - 1), out(x + 1, y - 1), out(x - 1, y + 1), out(x + 1, y + 1)

    if n and w:
        return parse_hex_int(e["outer_NW"]), False
    if n and ee:
        return parse_hex_int(e["outer_NE"]), False
    if s and w:
        return parse_hex_int(e["outer_SW_cap"] if se else e["outer_SW"]), False
    if s and ee:
        return parse_hex_int(e["outer_SE_cap"] if sw else e["outer_SE"]), False
    if n:
        return parse_hex_int(e["N"]), False
    if s:
        if not sw and se:
            return parse_hex_int(e["cove_S_left"]), False
        if not se and sw:
            return parse_hex_int(e["cove_S_right"]), False
        return parse_hex_int(e["S"]), False
    if w:
        return parse_hex_int(e["W"]), False
    if ee:
        return parse_hex_int(e["E"]), False
    if nw:
        return parse_hex_int(e["inner_NW"]), False
    if ne:
        return parse_hex_int(e["inner_NE"]), False
    if sw:
        return parse_hex_int(e["inner_SW"]), False
    if se:
        return parse_hex_int(e["inner_SE"]), False
    return parse_hex_int(sd_def["fill"]), True


def _solve_grass_tile(grid: list[str], x: int, y: int, gr_def: dict[str, Any]) -> tuple[int, bool]:
    """Return (tile16_id, is_interior_grass)."""
    tid = _solve_8neighbor(
        lambda px, py: _level_at(grid, px, py) >= 3,
        x,
        y,
        gr_def["edges_to_sand"],
        gr_def["fill"],
    )
    fill_id = parse_hex_int(gr_def["fill"])
    return tid, (tid == fill_id)


def _solve_raised_grass_cliff(
    grid: list[str],
    comp: set[tuple[int, int]],
    cliff_def: dict[str, Any],
    tiles: list[list[int]],
    ground_kind: list[list[str]],
) -> None:
    xs = [p[0] for p in comp]
    ys = [p[1] for p in comp]
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)

    def T(key: str) -> int:
        return parse_hex_int(cliff_def[key])

    for y in range(y0, y1 + 1):
        for x in range(x0, x1 + 1):
            is_left_outer = x == x0
            is_left_inner = x == x0 + 1
            is_right_outer = x == x1
            is_right_inner = x == x1 - 1

            if y == y0:
                tid = T("top_nw") if is_left_outer else (T("top_ne") if is_right_outer else T("top_n"))
                gkind = "cliff_wall"
            elif y == y0 + 1:
                if is_left_outer:
                    tid = T("lip_nw_outer")
                elif is_left_inner:
                    tid = T("lip_nw_inner")
                elif is_right_outer:
                    tid = T("lip_ne_outer")
                elif is_right_inner:
                    tid = T("lip_ne_inner")
                else:
                    tid = T("lip_n")
                gkind = "cliff_wall"
            elif y == y1 - 2:
                if is_left_outer:
                    tid = T("south_rim_sw_outer")
                elif is_left_inner:
                    tid = T("south_rim_sw_inner")
                elif is_right_outer:
                    tid = T("south_rim_se_outer")
                elif is_right_inner:
                    tid = T("south_rim_se_inner")
                else:
                    tid = T("south_rim")
                gkind = "cliff_wall"
            elif y == y1 - 1:
                if is_left_outer:
                    tid = T("south_wall_sw")
                elif is_right_outer:
                    tid = T("south_wall_se")
                else:
                    tid = T("south_wall_alt") if ((x - x0) % 2 == 1) else T("south_wall")
                gkind = "cliff_wall"
            elif y == y1:
                if is_left_outer:
                    tid = T("south_foot_sw")
                elif is_right_outer:
                    tid = T("south_foot_se")
                else:
                    tid = T("south_foot")
                gkind = "cliff_wall"
            else:
                if is_left_outer:
                    tid, gkind = T("side_w_outer"), "cliff_wall"
                elif is_left_inner:
                    tid, gkind = T("side_w_lip"), "cliff_wall"
                elif is_right_outer:
                    tid, gkind = T("side_e_outer"), "cliff_wall"
                elif is_right_inner:
                    tid, gkind = T("side_e_lip"), "cliff_wall"
                else:
                    tid, gkind = T("interior"), "cliff_top"
            tiles[y][x] = tid
            ground_kind[y][x] = gkind

    # Carve optional '=' wooden stairs cleanly into the south cliff face.
    stair_cells = sorted(p for p in comp if grid[p[1]][p[0]] == "=")
    if stair_cells:
        sx = min(p[0] for p in stair_cells)
        st = cliff_def["stairs"]
        # Top posts sit 1 row above south rim (y1 - 3), stairs cut through y1-2..y1.
        y_post = y1 - 3
        y_rim = y1 - 2
        y_wall = y1 - 1
        y_foot = y1
        if y_post >= y0 + 2:
            tiles[y_post][sx] = parse_hex_int(st["post_l"])
            tiles[y_post][sx + 1] = parse_hex_int(st["post_r"])
            ground_kind[y_post][sx] = "cliff_stairs"
            ground_kind[y_post][sx + 1] = "cliff_stairs"
        tiles[y_rim][sx - 1] = parse_hex_int(st["rim_l"])
        tiles[y_rim][sx] = parse_hex_int(st["top_l"])
        tiles[y_rim][sx + 1] = parse_hex_int(st["top_r"])
        tiles[y_rim][sx + 2] = parse_hex_int(st["rim_r"])
        tiles[y_wall][sx] = parse_hex_int(st["step_l"])
        tiles[y_wall][sx + 1] = parse_hex_int(st["step_r"])
        tiles[y_foot][sx] = parse_hex_int(st["step_l"])
        tiles[y_foot][sx + 1] = parse_hex_int(st["step_r"])
        for sy in (y_rim, y_wall, y_foot):
            ground_kind[sy][sx] = "cliff_stairs"
            ground_kind[sy][sx + 1] = "cliff_stairs"


def solve_terrain(
    grid: list[str],
    biome_def: dict[str, Any],
    *,
    path_style: str = "meadow_path",
) -> tuple[list[list[int]], list[list[str]]]:
    """Solve terrain Tile16 grid and semantic ground_kind grid."""
    validate_terrain_morphology(grid, biome_def, path_style)
    h = len(grid)
    w = len(grid[0])
    terrain = biome_def["terrain"]
    deep_def = terrain["deep_water"]
    sh_def = terrain["shallow_water"]
    sd_def = terrain["sand"]
    gr_def = terrain["grass"]

    tiles = [[0] * w for _ in range(h)]
    ground_kind = [["deep"] * w for _ in range(h)]

    for y in range(h):
        for x in range(w):
            ch = grid[y][x]
            if ch == "~":
                tiles[y][x] = parse_hex_int(deep_def["fill"])
                ground_kind[y][x] = "deep"
            elif ch == "r":
                tiles[y][x] = parse_hex_int(deep_def["rough_water"])
                ground_kind[y][x] = "deep"
            elif ch == "<":
                tiles[y][x] = parse_hex_int(deep_def["strong_current_w"])
                ground_kind[y][x] = "deep"
            elif ch == ">":
                tiles[y][x] = parse_hex_int(deep_def["strong_current_e"])
                ground_kind[y][x] = "deep"
            elif ch == "#":
                tiles[y][x] = parse_hex_int(deep_def["closed_wall"])
                ground_kind[y][x] = "wall"
            elif ch == ".":
                tiles[y][x] = _solve_shallow_tile(grid, x, y, sh_def)
                ground_kind[y][x] = "shallow"
            elif ch == "s":
                tid, is_inner = _solve_sand_tile(grid, x, y, sd_def)
                tiles[y][x] = tid
                ground_kind[y][x] = "sand" if is_inner else "sand_edge"
            elif ch in ("g", "p"):
                tid, is_inner = _solve_grass_tile(grid, x, y, gr_def)
                tiles[y][x] = tid
                ground_kind[y][x] = "grass" if is_inner else "grass_edge"
            elif ch in ("c", "="):
                # Populated in cliff pass below.
                tiles[y][x] = parse_hex_int(gr_def["fill"])
                ground_kind[y][x] = "cliff_top"

    # Path overlay pass.
    if any("p" in row for row in grid):
        pdef = terrain["paths"][path_style]
        style = pdef["style"]
        for y in range(h):
            for x in range(w):
                if grid[y][x] != "p":
                    continue
                if style == "single_tile":
                    tiles[y][x] = parse_hex_int(pdef["fill"])
                elif style == "boardwalk_2row":
                    # Paint clean 2-col vertical boardwalk or 2-row horizontal boardwalk.
                    has_n = y > 0 and grid[y - 1][x] == "p"
                    has_s = y + 1 < h and grid[y + 1][x] == "p"
                    has_w = x > 0 and grid[y][x - 1] == "p"
                    has_e = x + 1 < w and grid[y][x + 1] == "p"
                    is_vert_2col = (
                        (has_n or has_s)
                        and "vert_l" in pdef
                        and (
                            (not has_w and has_e and (x + 2 >= w or grid[y][x + 2] != "p"))
                            or (has_w and not has_e and (x - 2 < 0 or grid[y][x - 2] != "p"))
                        )
                    )
                    if is_vert_2col:
                        tiles[y][x] = parse_hex_int(pdef["vert_r"] if has_w else pdef["vert_l"])
                    else:
                        is_bot = has_n and not has_s
                        k = ("bot_r" if (x % 2 == 1) else "bot_l") if is_bot else ("top_r" if (x % 2 == 1) else "top_l")
                        tiles[y][x] = parse_hex_int(pdef[k])
                elif style == "autotile_8":
                    tid = _solve_8neighbor(
                        lambda px, py: _char_at(grid, px, py) == "p",
                        x,
                        y,
                        pdef["edges"],
                        pdef["fill"],
                    )
                    if path_style == "stone_plaza" and tid == parse_hex_int(pdef["fill"]):
                        alts = [pdef["fill"], *pdef.get("fill_alts", [])]
                        tid = parse_hex_int(alts[(x * 3 + y) % len(alts)])
                    tiles[y][x] = tid
                ground_kind[y][x] = "path"

    # Cliff / terrace pass.
    cliff_def = terrain["cliff_plateau"]
    comps = _extract_cliff_components(grid)
    if cliff_def["style"] == "raised_grass_cliff":
        for comp in comps:
            _solve_raised_grass_cliff(grid, comp, cliff_def, tiles, ground_kind)
    elif cliff_def["style"] == "jungle_terrace":
        j_fill = parse_hex_int(cliff_def["fill"])
        for y in range(h):
            for x in range(w):
                if grid[y][x] == "c":
                    tid = _solve_8neighbor(
                        lambda px, py: _level_at(grid, px, py) >= 4,
                        x,
                        y,
                        cliff_def["edges"],
                        cliff_def["fill"],
                    )
                    tiles[y][x] = tid
                    ground_kind[y][x] = "cliff_top" if tid == j_fill else "cliff_wall"

    return tiles, ground_kind


def _resolve_stamp_tiles(
    stamp_def: dict[str, Any],
    placement: dict[str, Any],
) -> list[list[int | None]]:
    """Resolve concrete 2D Tile16 grid for a stamp placement (handling parameterized stele_4x4)."""
    w = int(stamp_def["width"])
    h = int(stamp_def["height"])
    custom_tiles = placement.get("tiles")
    base_tile = placement.get("base_tile16")
    if custom_tiles is not None:
        if len(custom_tiles) != h or any(len(r) != w for r in custom_tiles):
            raise SculptError(
                f"Stamp '{placement.get('label', stamp_def['id'])}' custom 'tiles' must be {w}x{h}"
            )
        return [[lbc.parse_hex_tile(c) for c in row] for row in custom_tiles]
    if base_tile is not None:
        b = parse_hex_int(base_tile)
        return [[b + dy * w + dx for dx in range(w)] for dy in range(h)]
    return [[lbc.parse_hex_tile(c) for c in row] for row in stamp_def["tiles"]]


def _expand_reserved_cells(bp: dict[str, Any], w: int, h: int) -> dict[tuple[int, int], str]:
    reserved: dict[tuple[int, int], str] = {}
    for idx, z in enumerate(bp.get("reserved_zones", [])):
        name = str(z.get("name", f"reserved_{idx}"))
        zx = int(z["x"])
        zy = int(z["y"])
        zw = int(z.get("w", 1))
        zh = int(z.get("h", 1))
        for dy in range(zh):
            for dx in range(zw):
                cx, cy = zx + dx, zy + dy
                if 0 <= cx < w and 0 <= cy < h:
                    reserved[(cx, cy)] = name
    return reserved


def _is_cell_walkable_for_link(gkind: str, blocked_cells: set[tuple[int, int]], x: int, y: int) -> bool:
    if (x, y) in blocked_cells:
        return False
    return gkind in ("grass", "grass_edge", "sand", "sand_edge", "path", "cliff_top", "cliff_stairs")


def apply_stamps_with_checks(
    tiles: list[list[int]],
    ground_kind: list[list[str]],
    bp: dict[str, Any],
    catalog: dict[str, Any],
    biome_id: str,
) -> dict[str, Any]:
    """Place named stamps with strict overlap, ground, reserved-zone, and clearance checks."""
    h = len(tiles)
    w = len(tiles[0])
    stamps_catalog = catalog["stamps"]
    placements = bp.get("stamps", [])
    reserved_cells = _expand_reserved_cells(bp, w, h)

    occupied: dict[tuple[int, int], str] = {}
    blocking_occupied: dict[tuple[int, int], str] = {}
    placed_records: list[dict[str, Any]] = []
    clearance_checks: list[dict[str, Any]] = []

    # First pass: validate bounds, biome, ground compatibility, overlap, reserved zones, and paint.
    resolved_placements: list[tuple[dict[str, Any], dict[str, Any], list[list[int | None]], str]] = []
    for idx, pl in enumerate(placements):
        sid = str(pl["stamp"])
        if sid not in stamps_catalog:
            raise SculptError(f"Placement #{idx}: unknown stamp '{sid}'; available: {sorted(stamps_catalog)}")
        sdef = stamps_catalog[sid]
        label = str(pl.get("label") or f"{sid}@{pl['x']},{pl['y']}")
        if biome_id not in sdef["biomes"]:
            raise SculptError(
                f"Stamp '{label}' ('{sid}') is incompatible with biome '{biome_id}' (allowed: {sdef['biomes']})"
            )
        ox, oy = int(pl["x"]), int(pl["y"])
        sw, sh = int(sdef["width"]), int(sdef["height"])
        if ox < 0 or oy < 0 or ox + sw > w or oy + sh > h:
            raise SculptError(f"Stamp '{label}' ({sw}x{sh} at {ox},{oy}) extends outside {w}x{h} map")

        grid_t = _resolve_stamp_tiles(sdef, pl)
        allowed = set(sdef["allowed_ground"])
        # Allow stamps that permit 'grass' to also accept 'path' only if explicitly listed,
        # and prevent multi-tile stamps from stomping grass_edge/sand_edge shore transitions.
        blocks_walk = bool(sdef.get("clearance", {}).get("blocks_walk", True))
        allow_overlap = bool(pl.get("allow_overlap", False))

        cells_touched: list[tuple[int, int]] = []
        for dy in range(sh):
            for dx in range(sw):
                tid = grid_t[dy][dx]
                if tid is None:
                    continue
                cx, cy = ox + dx, oy + dy
                gkind = ground_kind[cy][cx]
                if gkind not in allowed:
                    raise ClearanceError(
                        f"Stamp '{label}' cell ({cx},{cy}) requires ground in {sorted(allowed)}, "
                        f"but found '{gkind}' (would corrupt shore/cliff or sit on invalid terrain)"
                    )
                if not allow_overlap and (cx, cy) in occupied:
                    raise OverlapError(
                        f"Stamp '{label}' overlaps '{occupied[(cx, cy)]}' at ({cx},{cy})"
                    )
                if blocks_walk and (cx, cy) in reserved_cells:
                    raise OverlapError(
                        f"Blocking stamp '{label}' intrudes into reserved zone '{reserved_cells[(cx, cy)]}' at ({cx},{cy})"
                    )
                cells_touched.append((cx, cy))

        tile_meta = catalog.get("tile_metadata", {})
        for cx, cy in cells_touched:
            occupied[(cx, cy)] = label
            if blocks_walk:
                blocking_occupied[(cx, cy)] = label
            tid = grid_t[cy - oy][cx - ox]
            assert tid is not None
            tiles[cy][cx] = tid
            if not blocks_walk and ground_kind[cy][cx] in ("deep", "shallow", "cliff_wall"):
                tcol = tile_meta.get(lbc.fmt_tile(tid), {}).get("collision", "walkable")
                if tcol != "solid":
                    # Walkable pier decks / staircase steps make the traversed cell walkable.
                    ground_kind[cy][cx] = "path"

        resolved_placements.append((pl, sdef, grid_t, label))
        placed_records.append({
            "label": label,
            "stamp": sid,
            "x": ox,
            "y": oy,
            "width": sw,
            "height": sh,
            "blocks_walk": blocks_walk,
            "cells": len(cells_touched),
        })

    # Second pass: verify breathing-room padding, front_walkable_rect clearance, and beach reachability.
    blocked_set = set(blocking_occupied.keys())
    # Beach / landing seed cells (walkable sand or sand_edge adjacent to shallow water).
    landing_seeds: list[tuple[int, int]] = []
    for y in range(h):
        for x in range(w):
            if _is_cell_walkable_for_link(ground_kind[y][x], blocked_set, x, y) and ground_kind[y][x] in ("sand", "sand_edge"):
                landing_seeds.append((x, y))

    # Flood walkable ground from beach landings (if island has sand beaches).
    reachable_from_beach: set[tuple[int, int]] = set()
    if landing_seeds:
        q = deque(landing_seeds)
        reachable_from_beach.update(landing_seeds)
        while q:
            cx, cy = q.popleft()
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                nx, ny = cx + dx, cy + dy
                if (
                    0 <= nx < w
                    and 0 <= ny < h
                    and (nx, ny) not in reachable_from_beach
                    and _is_cell_walkable_for_link(ground_kind[ny][nx], blocked_set, nx, ny)
                ):
                    reachable_from_beach.add((nx, ny))
                    q.append((nx, ny))

    for pl, sdef, _grid_t, label in resolved_placements:
        ox, oy = int(pl["x"]), int(pl["y"])
        sw, sh = int(sdef["width"]), int(sdef["height"])
        clr = sdef.get("clearance", {})
        pad = int(pl.get("padding", clr.get("padding", 0)))

        # Check breathing-room halo against OTHER blocking stamps (e.g. trees next to stele/hut).
        if pad > 0:
            for cy in range(max(0, oy - pad), min(h, oy + sh + pad)):
                for cx in range(max(0, ox - pad), min(w, ox + sw + pad)):
                    if ox <= cx < ox + sw and oy <= cy < oy + sh:
                        continue
                    other = blocking_occupied.get((cx, cy))
                    if other and other != label:
                        raise ClearanceError(
                            f"Stamp '{label}' requires {pad}-tile clearance halo, but blocking stamp "
                            f"'{other}' intrudes at ({cx},{cy})"
                        )

        # Check front_walkable_rect (e.g. reading plaza in front of stele or doorstep of hut).
        frect = pl.get("front_walkable_rect", clr.get("front_walkable_rect"))
        if frect is not None:
            fdx, fdy, fw, fh = [int(v) for v in frect]
            fx0, fy0 = ox + fdx, oy + fdy
            if fx0 < 0 or fy0 < 0 or fx0 + fw > w or fy0 + fh > h:
                raise ClearanceError(
                    f"Stamp '{label}' front walkable clearance rect ({fx0}..{fx0+fw-1},{fy0}..{fy0+fh-1}) "
                    "falls outside map bounds"
                )
            front_cells: list[tuple[int, int]] = []
            for cy in range(fy0, fy0 + fh):
                for cx in range(fx0, fx0 + fw):
                    # Allow the stamp's own non-blocking doorstep tiles (e.g. hut row 4) inside front rect.
                    owner = blocking_occupied.get((cx, cy))
                    if owner is not None and owner != label:
                        raise ClearanceError(
                            f"Stamp '{label}' front walkable clearance blocked at ({cx},{cy}) by '{owner}'"
                        )
                    if not _is_cell_walkable_for_link(ground_kind[cy][cx], blocked_set - {(cx, cy)} if owner == label else blocked_set, cx, cy):
                        raise ClearanceError(
                            f"Stamp '{label}' front walkable clearance at ({cx},{cy}) is non-walkable ('{ground_kind[cy][cx]}')"
                        )
                    front_cells.append((cx, cy))

            if landing_seeds and not any(c in reachable_from_beach for c in front_cells):
                raise ClearanceError(
                    f"Stamp '{label}' front plaza ({fx0}..{fx0+fw-1},{fy0}..{fy0+fh-1}) is unreachable "
                    "from any sand beach landing (blocked by cliffs, water, or trees)"
                )
            clearance_checks.append({
                "label": label,
                "front_rect": [fx0, fy0, fw, fh],
                "walkable_ok": True,
                "beach_reachable": bool(not landing_seeds or any(c in reachable_from_beach for c in front_cells)),
            })

    return {
        "stamps_placed": placed_records,
        "clearance_checks": clearance_checks,
        "landing_cells": len(landing_seeds),
        "reachable_walkable_cells": len(reachable_from_beach),
    }


def _read_rom_area_grid(rom_path: Path, map_id: int, w: int, h: int) -> list[list[int]]:
    """Read existing Tile16 grid for map_id (32x32, 64x32, 32x64, or 64x64) read-only."""
    import check_overworld_seams as cos  # noqa: E402

    ctx = cos.OverworldContext(rom_path.read_bytes())
    cols = w // 32
    rows = h // 32
    out = [[0] * w for _ in range(h)]
    for sy in range(rows):
        for sx in range(cols):
            child_id = map_id + sy * 8 + sx
            sg = ctx.screen_grid(child_id)
            for y in range(32):
                for x in range(32):
                    out[sy * 32 + y][sx * 32 + x] = sg[y][x]
    return out


def _preserved_mask(bp: dict[str, Any], w: int, h: int) -> set[tuple[int, int]]:
    keep: set[tuple[int, int]] = set()
    depth = int(bp.get("preserve_edge_depth", 1))
    edges = {str(e).lower() for e in bp.get("preserve_edges", [])}
    if "north" in edges:
        for y in range(min(depth, h)):
            for x in range(w):
                keep.add((x, y))
    if "south" in edges:
        for y in range(max(0, h - depth), h):
            for x in range(w):
                keep.add((x, y))
    if "west" in edges:
        for y in range(h):
            for x in range(min(depth, w)):
                keep.add((x, y))
    if "east" in edges:
        for y in range(h):
            for x in range(max(0, w - depth), w):
                keep.add((x, y))
    for rect in bp.get("preserve_rects", []):
        rx, ry = int(rect["x"]), int(rect["y"])
        rw, rh = int(rect["w"]), int(rect["h"])
        for y in range(max(0, ry), min(h, ry + rh)):
            for x in range(max(0, rx), min(w, rx + rw)):
                keep.add((x, y))
    return keep


def sculpt_blueprint(
    bp: dict[str, Any],
    catalog: dict[str, Any],
    *,
    existing_grid: list[list[int]] | None = None,
    only_changed: bool = True,
) -> dict[str, Any]:
    """Compile a declarative blueprint into a native z3ed overworld-set-tiles plan."""
    biome_id = str(bp.get("biome", "lyra_std"))
    if biome_id not in catalog["biomes"]:
        raise SculptError(f"Unknown biome '{biome_id}'; available: {sorted(catalog['biomes'])}")
    biome_def = catalog["biomes"][biome_id]
    map_id = parse_hex_int(bp["map"])
    default_path = next(iter(biome_def["terrain"].get("paths", {}).keys()), "dirt_path")
    path_style = str(bp.get("path_style", default_path))
    clear_crumbs = bool(bp.get("clear_border_crumbs", True))

    grid = _parse_terrain_grid(bp)
    if bp.get("auto_smooth", False):
        grid = normalize_terrain_grid(grid)
    h, w = len(grid), len(grid[0])

    tiles, ground_kind = solve_terrain(grid, biome_def, path_style=path_style)
    stamp_report = apply_stamps_with_checks(tiles, ground_kind, bp, catalog, biome_id)

    # Self-verify solved interior terrain against deterministic seam/corner grammar before preservation overlay.
    self_audit = audit_tile_grid(tiles, catalog, map_label=f"0x{map_id:02X}")
    if self_audit:
        details = "\n  - ".join(f"{f['code']} at ({f['x']},{f['y']}): {f['message']}" for f in self_audit[:12])
        raise MorphologyError(f"Post-solve corner/seam self-audit found {len(self_audit)} error(s):\n  - {details}")

    preserved = _preserved_mask(bp, w, h)
    crumb_tiles = {parse_hex_int(t) for t in catalog.get("border_crumb_tiles", ["0xC80", "0xC7C", "0x387"])}
    deep_fill = parse_hex_int(biome_def["terrain"]["deep_water"]["fill"])

    # Apply preservation masks from existing_grid (if provided).
    if existing_grid is not None:
        for px, py in preserved:
            tiles[py][px] = existing_grid[py][px]

    # Auto-clean any stray border crumbs on non-preserved edges unless explicitly walled ('#').
    if clear_crumbs:
        for y in range(h):
            for x in range(w):
                is_border = x == 0 or y == 0 or x == w - 1 or y == h - 1
                if is_border and (x, y) not in preserved and grid[y][x] != "#":
                    if tiles[y][x] in crumb_tiles:
                        tiles[y][x] = deep_fill

    # Build native z3ed overworld-set-tiles changes array.
    changes: list[dict[str, Any]] = []
    crumbs_cleared = 0
    for y in range(h):
        for x in range(w):
            after = tiles[y][x]
            before = existing_grid[y][x] if existing_grid is not None else None
            if before is not None and before in crumb_tiles and after not in crumb_tiles:
                crumbs_cleared += 1
            if only_changed and before is not None and before == after:
                continue
            entry: dict[str, Any] = {
                "map": f"0x{map_id:02X}",
                "x": x,
                "y": y,
                "after": f"0x{after:04X}",
            }
            if before is not None:
                entry["before"] = f"0x{before:04X}"
            changes.append(entry)

    return {
        "schema": PLAN_SCHEMA,
        "blueprint_name": str(bp.get("name", f"map_0x{map_id:02X}")),
        "map": f"0x{map_id:02X}",
        "biome": biome_id,
        "width": w,
        "height": h,
        "path_style": path_style,
        "stats": {
            "total_cells": w * h,
            "change_count": len(changes),
            "preserved_cells": len(preserved),
            "border_crumbs_cleared": crumbs_cleared,
            "stamps_placed": len(stamp_report["stamps_placed"]),
            "landing_cells": stamp_report["landing_cells"],
            "reachable_walkable_cells": stamp_report["reachable_walkable_cells"],
        },
        "stamps_placed": stamp_report["stamps_placed"],
        "clearance_checks": stamp_report["clearance_checks"],
        "changes": changes,
        "_resolved_grid": tiles,
    }


DEEP_WATER_TILES: frozenset[int] = frozenset({0x2C3, 0x2F9, 0x2FA, 0x2FB, 0x81A, 0x7F4, 0x7F6})
SAND_SHORE_TILES: frozenset[int] = frozenset({
    0xC90, 0xB10, 0xB14, 0xAFF, 0xB09, 0xC88, 0xC91, 0xC92,
    0xB11, 0xB0E, 0xB07, 0xB0A, 0xB0F, 0xB08, 0x542, 0xB02, 0xB0D,
})
ALL_SAND_TILES: frozenset[int] = SAND_SHORE_TILES | frozenset({0xC82})
GRASS_AND_EDGE_TILES: frozenset[int] = frozenset({0x034, *range(0xF60, 0xF6C)})
SHALLOW_OUTER_CORNERS: frozenset[int] = frozenset({0x2D8, 0x2DB, 0x2D7, 0x2DC, 0x2DA, 0xB04, 0xB13, 0xB12})


def audit_tile_grid(
    tiles: list[list[int]],
    catalog: dict[str, Any],
    *,
    map_label: str = "grid",
) -> list[dict[str, Any]]:
    """Deterministically audit a Tile16 grid for coast, grass, shallow, and cliff corner defects."""
    h = len(tiles)
    w = len(tiles[0]) if h else 0
    raw_edges = catalog.get("grass_sand_edges", {})
    gs_edges: dict[int, dict[str, str]] = {parse_hex_int(k): v for k, v in raw_edges.items()}
    findings: list[dict[str, Any]] = []

    def add(code: str, x: int, y: int, msg: str) -> None:
        findings.append({"map": map_label, "code": code, "x": x, "y": y, "message": msg})

    for y in range(h):
        for x in range(w):
            t = tiles[y][x]
            right = tiles[y][x + 1] if x + 1 < w else None
            down = tiles[y + 1][x] if y + 1 < h else None

            # 1. Sand touching deep water directly without a shallow buffer.
            if t in ALL_SAND_TILES:
                if right is not None and right in DEEP_WATER_TILES:
                    add("SAND-TOUCHES-DEEP", x, y, f"H 0x{t:03X}|0x{right:03X}: sand touches deep water directly (missing shallow collar)")
                if down is not None and down in DEEP_WATER_TILES:
                    add("SAND-TOUCHES-DEEP", x, y, f"V 0x{t:03X}/0x{down:03X}: sand touches deep water directly (missing shallow collar)")
            if t in DEEP_WATER_TILES:
                if right is not None and right in ALL_SAND_TILES:
                    add("SAND-TOUCHES-DEEP", x + 1, y, f"H 0x{t:03X}|0x{right:03X}: deep water touches sand directly (missing shallow collar)")
                if down is not None and down in ALL_SAND_TILES:
                    add("SAND-TOUCHES-DEEP", x, y + 1, f"V 0x{t:03X}/0x{down:03X}: deep water touches sand directly (missing shallow collar)")

            # 2. South-coast cove/headland missing 0xB02 / 0xB0A pairing.
            if right is not None:
                if t == 0x542 and right == 0xB10:
                    add("S-COVE-MISSING-B02-B0A", x, y, "H 0x542|0xB10: missing 0xB02 cove transition (use 0x542|0xB02|0xB10)")
                elif t == 0xB10 and right == 0xB07:
                    add("S-COVE-MISSING-B02-B0A", x, y, "H 0xB10|0xB07: missing 0xB0A headland transition (use 0xB10|0xB0A|0xB07)")

            # 3. Grass/grass-edge touching sand shoreline directly (missing >=1 full 0xC82 sand buffer).
            if t in GRASS_AND_EDGE_TILES:
                if right is not None and right in SAND_SHORE_TILES:
                    add("GRASS-SHORE-NO-SAND-BUFFER", x, y, f"H 0x{t:03X}|0x{right:03X}: grass edge touches shoreline without full 0xC82 sand buffer")
                if down is not None and down in SAND_SHORE_TILES:
                    add("GRASS-SHORE-NO-SAND-BUFFER", x, y, f"V 0x{t:03X}/0x{down:03X}: grass edge touches shoreline without full 0xC82 sand buffer")
            if t in SAND_SHORE_TILES:
                if right is not None and right in GRASS_AND_EDGE_TILES:
                    add("GRASS-SHORE-NO-SAND-BUFFER", x + 1, y, f"H 0x{t:03X}|0x{right:03X}: shoreline touches grass edge without full 0xC82 sand buffer")
                if down is not None and down in GRASS_AND_EDGE_TILES:
                    add("GRASS-SHORE-NO-SAND-BUFFER", x, y + 1, f"V 0x{t:03X}/0x{down:03X}: shoreline touches grass edge without full 0xC82 sand buffer")

            # 4. Exact 2-subtile grass/sand edge parity (catches stray F62/F6A over C82, inverted corners, etc.).
            if t in gs_edges:
                if right is not None and right in gs_edges:
                    if gs_edges[t]["E"] != gs_edges[right]["W"]:
                        add(
                            "GRASS-EDGE-SEAM-MISMATCH",
                            x,
                            y,
                            f"H 0x{t:03X}|0x{right:03X}: east edge '{gs_edges[t]['E']}' != west edge '{gs_edges[right]['W']}'",
                        )
                if down is not None and down in gs_edges:
                    if gs_edges[t]["S"] != gs_edges[down]["N"]:
                        add(
                            "GRASS-EDGE-SEAM-MISMATCH",
                            x,
                            y,
                            f"V 0x{t:03X}/0x{down:03X}: south edge '{gs_edges[t]['S']}' != north edge '{gs_edges[down]['N']}'",
                        )

            # 5. Shallow-to-deep squared collars & inside-shallow sawtooth corners.
            if t == 0x2BC:
                if right is not None and right in DEEP_WATER_TILES:
                    add("SHALLOW-SEAM-MISMATCH", x, y, f"H 0x2BC|0x{right:03X}: raw shallow fill touches deep water")
                if down is not None and down in DEEP_WATER_TILES:
                    add("SHALLOW-SEAM-MISMATCH", x, y, f"V 0x2BC/0x{down:03X}: raw shallow fill touches deep water")
            if t in DEEP_WATER_TILES:
                if right is not None and right == 0x2BC:
                    add("SHALLOW-SEAM-MISMATCH", x + 1, y, f"H 0x{t:03X}|0x2BC: deep water touches raw shallow fill")
                if down is not None and down == 0x2BC:
                    add("SHALLOW-SEAM-MISMATCH", x, y + 1, f"V 0x{t:03X}/0x2BC: deep water touches raw shallow fill")
            if down is not None:
                if t in (0x2DD, 0x2DC, 0x2F5, 0x2DB) and down in DEEP_WATER_TILES:
                    add("SHALLOW-SEAM-MISMATCH", x, y, f"V 0x{t:03X}/0x{down:03X}: vertical shallow edge/shoulder ends squarely on deep water")
                if t in DEEP_WATER_TILES and down in (0x2DD, 0x2F5, 0x2DA, 0xB04):
                    add("SHALLOW-SEAM-MISMATCH", x, y + 1, f"V 0x{t:03X}/0x{down:03X}: deep water above vertical/south shallow edge")
            if right is not None:
                if (t, right) in (
                    (0x2DA, 0x2F6), (0x2F6, 0xB04), (0x2DB, 0x2D9), (0x2D9, 0x2DC),
                    (0x2D8, 0x2D9), (0x2D9, 0x2D7), (0xB13, 0x2F6), (0x2F6, 0xB12),
                ):
                    add(
                        "SHALLOW-SEAM-MISMATCH",
                        x,
                        y,
                        f"H 0x{t:03X}|0x{right:03X}: sharp 90-degree shallow corner fang (bevel shallow corner by 1 tile)",
                    )
                if (t, right) in (
                    (0x2DB, 0x2D8), (0x2D7, 0x2DC), (0x2DA, 0xB13), (0xB12, 0xB04),
                    (0x2D8, 0x2D8), (0x2D7, 0x2D7), (0xB13, 0xB13), (0xB12, 0xB12),
                    (0x2D7, 0x2D8), (0x2D8, 0x2D7), (0xB12, 0xB13), (0xB13, 0xB12),
                ):
                    add(
                        "SHALLOW-SEAM-MISMATCH",
                        x,
                        y,
                        f"H 0x{t:03X}|0x{right:03X}: invalid adjacent/opposing/shoulder shallow diagonal pair",
                    )
                if y > 0:
                    up_l, up_r = tiles[y - 1][x], tiles[y - 1][x + 1]
                    if t == 0x2D9 and right == 0x2BC and up_l in DEEP_WATER_TILES and up_r not in DEEP_WATER_TILES:
                        add("SHALLOW-SEAM-MISMATCH", x, y, "H 0x2D9|0x2BC: missing NW shallow diagonal (use 0x2D8)")
                    if t == 0x2BC and right == 0x2D9 and up_l not in DEEP_WATER_TILES and up_r in DEEP_WATER_TILES:
                        add("SHALLOW-SEAM-MISMATCH", x + 1, y, "H 0x2BC|0x2D9: missing NE shallow diagonal (use 0x2D7)")
                if y + 1 < h:
                    dn_l, dn_r = tiles[y + 1][x], tiles[y + 1][x + 1]
                    if t == 0x2F6 and right == 0x2BC and dn_l in DEEP_WATER_TILES and dn_r not in DEEP_WATER_TILES:
                        add("SHALLOW-SEAM-MISMATCH", x, y, "H 0x2F6|0x2BC: missing SW shallow diagonal (use 0xB13)")
                    if t == 0x2BC and right == 0x2F6 and dn_l not in DEEP_WATER_TILES and dn_r in DEEP_WATER_TILES:
                        add("SHALLOW-SEAM-MISMATCH", x + 1, y, "H 0x2BC|0x2F6: missing SE shallow diagonal (use 0xB12)")
            if t in SHALLOW_OUTER_CORNERS:
                has_deep_nbr = any(
                    0 <= x + dx < w and 0 <= y + dy < h and tiles[y + dy][x + dx] in DEEP_WATER_TILES
                    for dx in (-1, 0, 1)
                    for dy in (-1, 0, 1)
                    if not (dx == 0 and dy == 0)
                )
                if not has_deep_nbr and 0 < x < w - 1 and 0 < y < h - 1:
                    add("SHALLOW-SEAM-MISMATCH", x, y, f"0x{t:03X}: shallow outer corner sits inside shallow with no deep neighbor")

            # 6. Dangling vertical cliff wall abruptly terminating in flat 0x034 grass.
            if down is not None:
                if (t in (0x0CE, 0x0D5) and down == 0x034) or (t == 0x034 and down in (0x0CE, 0x0D5)):
                    add(
                        "CLIFF-DEAD-END",
                        x,
                        y,
                        f"V 0x{t:03X}/0x{down:03X}: vertical cliff wall abruptly terminates in flat grass (missing cliff corner cap)",
                    )

    return findings


def audit_rom_maps(rom_path: Path, map_ids: list[int], catalog: dict[str, Any]) -> dict[str, Any]:
    """Read-only terrain corner/seam/cliff audit of selected maps in a ROM (stitched by parent area)."""
    import check_overworld_seams as cos  # noqa: E402

    ctx = cos.OverworldContext(rom_path.read_bytes())
    footprints = {0: (1, 1), 1: (2, 2), 2: (2, 1), 3: (1, 2)}
    parents_seen: list[int] = []
    for m in map_ids:
        parent, _ = ctx.parent_and_size(m)
        if parent not in parents_seen:
            parents_seen.append(parent)

    all_findings: list[dict[str, Any]] = []
    per_area: dict[str, int] = {}
    for parent in parents_seen:
        _, size_code = ctx.parent_and_size(parent)
        cols, rows = footprints[size_code]
        grid = _read_rom_area_grid(rom_path, parent, cols * 32, rows * 32)
        label = f"0x{parent:02X}"
        f = audit_tile_grid(grid, catalog, map_label=label)
        per_area[label] = len(f)
        all_findings.extend(f)

    by_code: dict[str, int] = {}
    for item in all_findings:
        by_code[item["code"]] = by_code.get(item["code"], 0) + 1

    return {
        "rom": str(rom_path.expanduser().resolve()),
        "areas_checked": [f"0x{p:02X}" for p in parents_seen],
        "total_findings": len(all_findings),
        "by_code": by_code,
        "per_area": per_area,
        "findings": all_findings,
    }


def _parse_map_list(spec: str) -> list[int]:
    out: list[int] = []
    for tok in spec.split(","):
        tok = tok.strip()
        if not tok:
            continue
        if "-" in tok:
            a_s, b_s = tok.split("-", 1)
            a = parse_hex_int(a_s if a_s.strip().startswith(("0x", "$")) else "0x" + a_s.strip())
            b = parse_hex_int(b_s if b_s.strip().startswith(("0x", "$")) else "0x" + b_s.strip())
            out.extend(range(a, b + 1))
        else:
            out.append(parse_hex_int(tok if tok.startswith(("0x", "$")) else "0x" + tok))
    return out


def _extract_json_object(stdout_text: str) -> dict[str, Any]:
    start = stdout_text.find("{")
    if start < 0:
        raise RuntimeError(f"z3ed output contained no JSON payload:\n{stdout_text[:500]}")
    return json.loads(stdout_text[start:])


def _z3ed_supports_flag(z3ed_bin: Path, subcommand: str, flag: str) -> bool:
    proc = subprocess.run([str(z3ed_bin), subcommand, "--help"], capture_output=True, text=True)
    return flag in (proc.stdout + proc.stderr)


def invoke_z3ed_set_tiles(
    z3ed_bin: Path,
    rom_path: Path,
    plan_path: Path,
    *,
    write: bool = False,
    allow_lyra_layout_writes: bool = False,
    check_placements: bool = False,
) -> dict[str, Any]:
    """Execute a sculpt plan strictly via native Dev z3ed overworld-set-tiles."""
    if write:
        assert_scratch_rom_path(rom_path)

    cmd = [
        str(z3ed_bin),
        "overworld-set-tiles",
        f"--rom={rom_path.expanduser().resolve()}",
        f"--changes={plan_path.expanduser().resolve()}",
        "--format=json",
    ]
    if allow_lyra_layout_writes:
        cmd.append("--allow-lyra-layout-writes")
    if check_placements and _z3ed_supports_flag(z3ed_bin, "overworld-set-tiles", "--check-placements"):
        cmd.append("--check-placements")
    if write:
        cmd.append("--write")

    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(
            f"z3ed overworld-set-tiles exited with code {proc.returncode}:\n"
            f"STDOUT:\n{proc.stdout[-1500:]}\nSTDERR:\n{proc.stderr[-1500:]}"
        )
    return _extract_json_object(proc.stdout)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--blueprint", type=Path, help="Declarative JSON or ASCII island blueprint")
    parser.add_argument("--rom", type=Path, help="Explicit scratch ROM path (NEVER live ROM)")
    parser.add_argument("--audit-rom", type=Path, help="Read-only ROM path to audit for coast/grass/cliff corner defects")
    parser.add_argument("--maps", help="Comma-separated hex map IDs for --audit-rom (e.g. 0xA3,0xA4,0xA5,0xAC,0xB3)")
    parser.add_argument("--catalog", type=Path, default=lbc.DEFAULT_CATALOG_PATH, help="Biome catalog JSON path")
    parser.add_argument("--out-plan", type=Path, help="Write native z3ed overworld-set-tiles plan JSON here")
    parser.add_argument("--z3ed", type=Path, help="Explicit Dev z3ed binary (defaults to ~/.local/yaze/dev/current/z3ed)")
    parser.add_argument("--auto-smooth", action="store_true", help="Normalize 1-tile spikes & dilate sand/shallow collars before solving")
    parser.add_argument("--write", action="store_true", help="Apply changes to --rom via native z3ed (default: dry-run)")
    parser.add_argument("--no-z3ed", action="store_true", help="Emit/validate plan JSON only without invoking z3ed")
    parser.add_argument("--all-tiles", action="store_true", help="Emit all WxH cells instead of changed cells only")
    parser.add_argument("--allow-lyra-layout-writes", action="store_true", help="Pass --allow-lyra-layout-writes to z3ed")
    parser.add_argument("--check-placements", action="store_true", help="Pass --check-placements to z3ed if supported")
    parser.add_argument("--json", action="store_true", help="Print compact JSON summary to stdout")
    args = parser.parse_args(argv)

    catalog = lbc.load_catalog(args.catalog)

    if args.audit_rom:
        if not args.audit_rom.is_file():
            parser.error(f"ROM not found: {args.audit_rom}")
        if not args.maps:
            parser.error("--audit-rom requires --maps <hex,...>")
        report = audit_rom_maps(args.audit_rom, _parse_map_list(args.maps), catalog)
        if args.json:
            print(json.dumps(report, indent=2))
        else:
            print(
                f"[AUDIT] {args.audit_rom.name}: {len(report['areas_checked'])} areas, "
                f"{report['total_findings']} findings {report['by_code']}"
            )
            for item in report["findings"][:40]:
                print(f"  [{item['code']}] {item['map']} ({item['x']},{item['y']}): {item['message']}")
        return 1 if report["total_findings"] else 0

    if not args.blueprint or not args.rom:
        parser.error("Specify --blueprint and --rom (or --audit-rom with --maps)")
    if not args.rom.is_file():
        parser.error(f"ROM not found: {args.rom}")
    if args.write:
        assert_scratch_rom_path(args.rom)

    bp = load_blueprint(args.blueprint)
    if args.auto_smooth:
        bp = dict(bp)
        bp["auto_smooth"] = True
    grid = _parse_terrain_grid(bp)
    map_id = parse_hex_int(bp["map"])
    existing = _read_rom_area_grid(args.rom, map_id, len(grid[0]), len(grid))

    plan = sculpt_blueprint(bp, catalog, existing_grid=existing, only_changed=not args.all_tiles)
    plan_for_disk = {k: v for k, v in plan.items() if not k.startswith("_")}

    if args.out_plan:
        args.out_plan.parent.mkdir(parents=True, exist_ok=True)
        args.out_plan.write_text(json.dumps(plan_for_disk, indent=2) + "\n", encoding="utf-8")

    z3ed_result: dict[str, Any] | None = None
    if not args.no_z3ed:
        if not plan_for_disk["changes"]:
            z3ed_result = {"skipped": True, "reason": "0 tiles changed"}
        else:
            z3ed_bin = resolve_z3ed_bin(args.z3ed)
            if args.out_plan:
                z3ed_result = invoke_z3ed_set_tiles(
                    z3ed_bin,
                    args.rom,
                    args.out_plan,
                    write=args.write,
                    allow_lyra_layout_writes=args.allow_lyra_layout_writes,
                    check_placements=args.check_placements,
                )
            else:
                with tempfile.TemporaryDirectory(prefix="oos_sculpt_") as tmp:
                    tmp_plan = Path(tmp) / "plan.json"
                    tmp_plan.write_text(json.dumps(plan_for_disk, indent=2), encoding="utf-8")
                    z3ed_result = invoke_z3ed_set_tiles(
                        z3ed_bin,
                        args.rom,
                        tmp_plan,
                        write=args.write,
                        allow_lyra_layout_writes=args.allow_lyra_layout_writes,
                        check_placements=args.check_placements,
                    )

    summary = {
        "mode": "write" if args.write else ("plan-only" if args.no_z3ed else "dry-run"),
        "blueprint": plan_for_disk["blueprint_name"],
        "map": plan_for_disk["map"],
        "biome": plan_for_disk["biome"],
        "stats": plan_for_disk["stats"],
        "plan_path": str(args.out_plan) if args.out_plan else None,
        "z3ed_verified": None if z3ed_result is None else (
            z3ed_result.get("Overworld Tiles Write", {}).get("verified_grid")
            if isinstance(z3ed_result, dict) and "Overworld Tiles Write" in z3ed_result
            else z3ed_result
        ),
        "z3ed_readback_mismatches": None if z3ed_result is None else (
            z3ed_result.get("Overworld Tiles Write", {}).get("readback_mismatches")
            if isinstance(z3ed_result, dict) and "Overworld Tiles Write" in z3ed_result
            else 0
        ),
    }
    if args.json:
        print(json.dumps(summary, indent=2))
    else:
        st = summary["stats"]
        print(
            f"[{summary['mode'].upper()}] {summary['blueprint']} ({summary['map']} / {summary['biome']}): "
            f"{st['change_count']} tile changes, {st['border_crumbs_cleared']} crumbs cleared, "
            f"{st['stamps_placed']} stamps placed, landing={st['landing_cells']} cells, "
            f"z3ed_verified={summary['z3ed_verified']}, readback_mismatches={summary['z3ed_readback_mismatches']}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

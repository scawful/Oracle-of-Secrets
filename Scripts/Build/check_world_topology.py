#!/usr/bin/env python3
"""192-map Overworld Progression & Reachability Graph Validator G = (V, E).

Models exact ALTTP cardinal 3-probe collision (bank_07 TileDetect_Movement) and
Oracle's MinishTile_AllQuadrants check (Masks/mask_routines.asm) across four
traversal modes: normal, normal_cut, minish_nocut, zora_swim.

Automated checks:
  a) Part 0 Intro Containment: BFS from OW $33 under .IntroPermissions
  b) Minish Portal & Corridor Connectivity: Toadstool/Lost Woods ($29, $28,
     $18/$19/$20/$21) + all LW portal areas
  c) Isolated Exit-Yard / One-Way Trap Audit: exits trapped in normal mode
     that require Minish form retention across LW cave/house exits (verified
     against Masks/gbc_form.asm LoadOverworld_CheckForGbcLink)
"""
from __future__ import annotations

import argparse
from collections import deque
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
import time
from typing import Any, Callable

ROOT = Path(__file__).resolve().parents[2]
for _rel in ("Scripts/Build", "Scripts/Tools"):
    _p = str(ROOT / _rel)
    if _p not in sys.path:
        sys.path.insert(0, _p)

import check_intro_containment as cic  # noqa: E402
import check_overworld_seams as cos  # noqa: E402
import scene_intent_common as sic  # noqa: E402

# ---------------------------------------------------------------------------
# Constants: Traversal Modes, Bank $07 Probes, and Tile8 Semantics
# ---------------------------------------------------------------------------
MODES: tuple[str, ...] = ("normal", "normal_cut", "minish_nocut", "zora_swim")
MODE_BITS: dict[str, int] = {
    "normal": 0x01,
    "normal_cut": 0x02,
    "minish_nocut": 0x04,
    "zora_swim": 0x08,
}
PORTAL_BIT = 0x10

# Exact ALTTP cardinal movement probes from bank_07 TileDetect_Movement
# ($07:CD7B-$07:CE84), relative to Link's top-left pixel coordinate (lx, ly).
PROBE_OFFSETS: dict[str, tuple[tuple[int, int], tuple[int, int], tuple[int, int]]] = {
    "up": ((0, 8), (8, 8), (15, 8)),
    "down": ((0, 24), (8, 24), (15, 24)),
    "left": ((0, 8), (0, 16), (0, 23)),
    "right": ((15, 8), (15, 16), (15, 23)),
}

# Bank $07 OverworldTileTypes that do not set collision $0E (or deep water $0341)
WALK_BASE_TYPES: frozenset[int] = frozenset({
    0x00, 0x05, 0x06, 0x07, 0x09, 0x0A, 0x0E, 0x0F,
    0x14, 0x15, 0x16, 0x17, 0x1D, 0x1E, 0x1F,
    0x21, 0x22, 0x23, 0x24, 0x25, 0x26,
    *range(0x30, 0x40),
    0x3D, 0x3E, 0x3F,
    0x40, 0x48, 0x4A, 0x4F, 0x64,
})
CUTTABLE_BUSH_TYPES: frozenset[int] = frozenset({0x50, 0x51})
WATER_SWIM_TYPES: frozenset[int] = frozenset({
    0x08, 0x0B, 0x4B,
    0x68, 0x69, 0x6A, 0x6B,  # Strong Sea Currents
    0x6C, 0x6D, 0x6E, 0x6F,  # Rough-Water Zora Swim Gates
})

# Masks/mask_routines.asm MinishTile_AllQuadrants
MINISH_ALLOWED_QUADRANT_TYPES: frozenset[int] = frozenset({0x65, 0x48, 0x00, 0x01, 0x02})
MINISH_WALK_OK_QUADRANT_TYPES: frozenset[int] = frozenset({0x65, 0x48, 0x00})

PART0_ENDGAME_AREAS: tuple[int, ...] = (0x2E, 0x35, 0x36, 0x2F, 0x0B, 0x28, 0x29)
WOODS_PHYSICAL_MAPS: frozenset[int] = frozenset({0x18, 0x19, 0x20, 0x21, 0x28, 0x29})
WOODS_PARENT_AREAS: tuple[int, ...] = (0x18, 0x28, 0x29)

# Precompiled byte regexes matching any byte with bit B set for C-speed run scan
_MODE_RUN_PATTERNS: dict[str, re.Pattern[bytes]] = {
    mode: re.compile(b"[" + re.escape(bytes(v for v in range(256) if v & bit)) + b"]+")
    for mode, bit in MODE_BITS.items()
}


# ---------------------------------------------------------------------------
# Exact ALTTP 3-Probe Collision & MinishTile_AllQuadrants Helpers
# ---------------------------------------------------------------------------

def minish_tile_all_quadrants(quadrants: tuple[int, int, int, int]) -> bool:
    """Match Masks/mask_routines.asm MinishTile_AllQuadrants exactly.

    All 4 quadrants of the Tile16 must belong to {0x65, 0x48, 0x00, 0x01, 0x02}
    and at least 2 quadrants must belong to {0x65, 0x48, 0x00}.
    """
    if len(quadrants) != 4:
        return False
    walk_count = 0
    for tt in quadrants:
        if tt not in MINISH_ALLOWED_QUADRANT_TYPES:
            return False
        if tt in MINISH_WALK_OK_QUADRANT_TYPES:
            walk_count += 1
    return walk_count >= 2


def is_quadrant_passable(
    tile_type: int,
    quadrants: tuple[int, int, int, int],
    mode: str,
) -> bool:
    """Return True if an 8x8 quadrant is passable under the given traversal mode."""
    if mode not in MODE_BITS:
        raise ValueError(f"Unknown mode {mode!r}")
    if tile_type in WALK_BASE_TYPES:
        return True
    if mode == "normal_cut" and tile_type in CUTTABLE_BUSH_TYPES:
        return True
    if mode == "minish_nocut" and tile_type == 0x65:
        return minish_tile_all_quadrants(quadrants)
    if mode == "zora_swim" and tile_type in WATER_SWIM_TYPES:
        return True
    return False


def check_3probe_pixel_probes(
    sample_tile8_fn: Callable[[int, int], tuple[int, tuple[int, int, int, int]]],
    lx: int,
    ly: int,
    direction: str,
    mode: str,
    bounds_px: tuple[int, int] | None = None,
) -> tuple[bool, list[dict[str, Any]]]:
    """Evaluate all 3 bank_07 movement probes for Link at pixel origin (lx, ly).

    sample_tile8_fn(px, py) -> (tile_type, (tl, tr, bl, br)) for pixel (px, py).
    """
    if direction not in PROBE_OFFSETS:
        raise ValueError(f"Unknown direction {direction!r}")
    results: list[dict[str, Any]] = []
    all_ok = True
    for ox, oy in PROBE_OFFSETS[direction]:
        px, py = lx + ox, ly + oy
        if bounds_px is not None and not (0 <= px < bounds_px[0] and 0 <= py < bounds_px[1]):
            all_ok = False
            results.append({"px": px, "py": py, "passable": False, "reason": "oob"})
            continue
        tt, qt = sample_tile8_fn(px, py)
        ok = is_quadrant_passable(tt, qt, mode)
        if not ok:
            all_ok = False
        results.append({
            "px": px,
            "py": py,
            "tile_type": tt,
            "quadrants": qt,
            "passable": ok,
        })
    return all_ok, results


def can_step_8px(
    sample_tile8_fn: Callable[[int, int], tuple[int, tuple[int, int, int, int]]],
    gx: int,
    gy: int,
    direction: str,
    mode: str,
    dims8: tuple[int, int],
) -> bool:
    """Check an 8px-aligned cardinal step from 16x16 body (gx, gy) via exact 3-probe rules.

    At body lattice (gx, gy), Link's 16x16 body covers pixel box
    [8*gx .. 8*gx+15] x [8*gy .. 8*gy+15], corresponding to sprite top-left
    (lx = 8*gx, ly = 8*gy - 8).
    """
    w8, h8 = dims8
    bounds_px = (w8 * 8, h8 * 8)
    lx = gx * 8
    ly = gy * 8 - 8
    if direction == "right":
        if gx + 2 >= w8:
            return False
        ok, _ = check_3probe_pixel_probes(sample_tile8_fn, lx + 1, ly, "right", mode, bounds_px)
        return ok
    if direction == "left":
        if gx - 1 < 0:
            return False
        ok, _ = check_3probe_pixel_probes(sample_tile8_fn, lx - 1, ly, "left", mode, bounds_px)
        return ok
    if direction == "up":
        if gy - 1 < 0:
            return False
        ok, _ = check_3probe_pixel_probes(sample_tile8_fn, lx, ly - 1, "up", mode, bounds_px)
        return ok
    if direction == "down":
        if gy + 2 >= h8:
            return False
        ok, _ = check_3probe_pixel_probes(sample_tile8_fn, lx, ly, "down", mode, bounds_px)
        return ok
    raise ValueError(f"Unknown direction {direction!r}")


# ---------------------------------------------------------------------------
# ASM Parsers: Edge Guard & Minish Form Retention
# ---------------------------------------------------------------------------

def load_special_edge_permissions(root: Path = ROOT) -> tuple[int, ...]:
    """Parse Special Overworld ($80-$BF) .Permissions from edge_guard.asm."""
    asm_path = root / "Overworld" / "special_overworld" / "edge_guard.asm"
    if not asm_path.is_file():
        return cos.load_lyra_edge_permissions(root)

    symbols = {
        "!EG_NONE": cos.EG_NONE,
        "!EG_R": cos.EG_R,
        "!EG_L": cos.EG_L,
        "!EG_D": cos.EG_D,
        "!EG_U": cos.EG_U,
        "!EG_ALL": cos.EG_ALL,
    }
    in_perms = False
    perms: list[int] = []
    for raw in asm_path.read_text(encoding="utf-8", errors="replace").splitlines():
        code = raw.split(";", 1)[0].strip()
        if not code:
            continue
        if code.startswith(".Permissions"):
            in_perms = True
            continue
        if not in_perms:
            continue
        if code.startswith(".") or code.startswith("}") or code.startswith("print"):
            break
        if code.lower().startswith("db "):
            for tok in code[3:].split(","):
                expr = tok.strip()
                if not expr:
                    continue
                val = 0
                for part in expr.split("|"):
                    part = part.strip()
                    if part in symbols:
                        val |= symbols[part]
                    elif part.startswith("$"):
                        val |= int(part[1:], 16)
                    else:
                        val |= int(part, 0)
                perms.append(val)
    return tuple(perms) if len(perms) == 64 else cos.load_lyra_edge_permissions(root)


def _extract_asm_block(text: str, label: str) -> str | None:
    m = re.search(rf"^{re.escape(label)}:\s*$", text, re.MULTILINE)
    if m is None:
        return None
    brace_start = text.find("{", m.end())
    if brace_start < 0:
        return None
    depth = 1
    idx = brace_start + 1
    while idx < len(text) and depth > 0:
        if text[idx] == "{":
            depth += 1
        elif text[idx] == "}":
            depth -= 1
        idx += 1
    return text[m.start():idx]


def inspect_minish_retention_asm(
    root: Path = ROOT,
    *,
    simulate_strip: bool = False,
) -> dict[str, Any]:
    """Inspect Masks/gbc_form.asm LoadOverworld_CheckForGbcLink for LW Minish retention."""
    gbc_path = root / "Masks" / "gbc_form.asm"
    if simulate_strip:
        return {
            "source_path": str(gbc_path),
            "present": gbc_path.is_file(),
            "lw_minish_retained": False,
            "simulated_strip": True,
            "guard_detail": "simulated_lw_minish_strip",
            "status": "stripped",
            "errors": ["Simulated LoadOverworld_CheckForGbcLink LW Minish stripping"],
        }

    if not gbc_path.is_file():
        return {
            "source_path": str(gbc_path),
            "present": False,
            "lw_minish_retained": None,
            "simulated_strip": False,
            "guard_detail": "missing_masks_gbc_form_asm",
            "status": "unknown",
            "errors": [f"Missing {gbc_path}"],
        }

    text = gbc_path.read_text(encoding="utf-8", errors="replace")
    block = _extract_asm_block(text, "LoadOverworld_CheckForGbcLink")
    if block is None:
        return {
            "source_path": str(gbc_path),
            "present": True,
            "lw_minish_retained": None,
            "simulated_strip": False,
            "guard_detail": "missing_LoadOverworld_CheckForGbcLink",
            "status": "unknown",
            "errors": ["Masks/gbc_form.asm missing LoadOverworld_CheckForGbcLink"],
        }

    # Analyze the preamble before `.return_lw` / `SavedWorld`:
    # When !CurrentMask == $05, CMP.b #$06 : BCC .refresh (or explicit CMP.b #$05 : BEQ .refresh)
    # skips SavedWorld -> .return_lw (STZ.w $02B2). Old CMP.b #$05 : BCC .refresh falls through
    # to STZ.w $02B2 in Light World, stripping Minish form!
    pre_lw = block.split("SavedWorld", 1)[0]
    code_lines = [line.split(";", 1)[0].strip() for line in pre_lw.splitlines()]
    code_blob = "\n".join(c for c in code_lines if c)

    has_cmp6_bcc = bool(re.search(r"CMP(?:\.b)?\s+#\$0?6\s*:\s*BCC\s+\.refresh", code_blob, re.IGNORECASE))
    has_cmp6_bne = bool(re.search(r"CMP(?:\.b)?\s+#\$0?6\s*:\s*BNE\s+\.refresh", code_blob, re.IGNORECASE))
    has_cmp5_beq = bool(re.search(r"CMP(?:\.b)?\s+#\$0?5\s*:\s*BEQ\s+\.refresh", code_blob, re.IGNORECASE))
    has_old_cmp5_bcc = bool(re.search(r"CMP(?:\.b)?\s+#\$0?5\s*:\s*BCC\s+\.refresh", code_blob, re.IGNORECASE))

    # Also verify .refresh itself doesn't clear $02B2
    post_lw = block.split(".return_lw", 1)[1] if ".return_lw" in block else ""
    refresh_section = post_lw.split(".refresh", 1)[1].split(".done", 1)[0] if ".refresh" in post_lw else ""
    refresh_clears_mask = bool(re.search(r"STZ(?:\.w)?\s+\$02B2", refresh_section, re.IGNORECASE))

    retained = (has_cmp6_bcc or has_cmp6_bne or has_cmp5_beq) and not refresh_clears_mask
    errors: list[str] = []
    if has_old_cmp5_bcc and not retained:
        detail = "CMP.b #$05 : BCC .refresh strips Minish ($05) via .return_lw STZ.w $02B2"
        errors.append(f"LoadOverworld_CheckForGbcLink strips LW Minish: {detail}")
    elif retained:
        if has_cmp6_bcc:
            detail = "CMP.b #$06 : BCC .refresh"
        elif has_cmp6_bne:
            detail = "CMP.b #$06 : BNE .refresh"
        else:
            detail = "CMP.b #$05 : BEQ .refresh"
    else:
        detail = "unrecognized_mask_guard"
        errors.append("LoadOverworld_CheckForGbcLink lacks verified Minish ($05) retention guard")

    return {
        "source_path": str(gbc_path),
        "present": True,
        "lw_minish_retained": retained,
        "simulated_strip": False,
        "guard_detail": detail,
        "status": "retained" if retained else "stripped",
        "errors": errors,
    }


# ---------------------------------------------------------------------------
# Lightweight Synthetic Context (for unit tests without ROM files)
# ---------------------------------------------------------------------------

class SyntheticOverworldContext:
    """In-memory OverworldContext-compatible world for deterministic unit tests."""

    def __init__(
        self,
        *,
        capacity: int = 192,
        area_grids: dict[int, list[list[int]]] | None = None,
        tile16_quads: dict[int, tuple[int, int, int, int]] | None = None,
        parent_sizes: dict[int, tuple[int, int]] | None = None,
        exits: list[dict[str, Any]] | None = None,
        entrances: list[dict[str, Any]] | None = None,
        edge_perms: tuple[int, ...] | None = None,
        intro_perms: tuple[int, ...] | None = None,
    ) -> None:
        self.capacity = capacity
        self._area_grids = area_grids or {}
        self._tile16_quads = dict(tile16_quads or {})
        self._tile16_quads.setdefault(0, (0x00, 0x00, 0x00, 0x00))
        self._tile16_quads.setdefault(1, (0x01, 0x01, 0x01, 0x01))
        self._parent_sizes = parent_sizes or {}
        self._exits = exits or []
        self._entrances = entrances or []
        self.edge_perms = edge_perms if edge_perms is not None else cos.DEFAULT_LYRA_EDGE_PERMS
        self.intro_perms = intro_perms
        self.overlay_maps: set[int] = set()
        self.rom = b"SYNTHETIC_WORLD"

        # Fast-path attributes matching OverworldContext
        max_tid = max(self._tile16_quads.keys(), default=1) + 1
        self.ow_tt = list(range(0x200))
        self.tile16_table = [
            self._tile16_quads.get(tid, (0x01, 0x01, 0x01, 0x01))
            for tid in range(max_tid)
        ]
        self.page_tile16: dict[tuple[int, int], tuple[int, int, int, int]] = {}
        self._solid_screen = [[1] * 32 for _ in range(32)]

    def parent_and_size(self, area_id: int) -> tuple[int, int]:
        return self._parent_sizes.get(area_id, (area_id, 0))

    def screen_grid(self, map_id: int) -> list[list[int]]:
        p, sz = self.parent_and_size(map_id)
        if p in self._area_grids:
            full = self._area_grids[p]
            dx = 32 if (map_id - p) & 1 else 0
            dy = 32 if (map_id - p) & 8 else 0
            if dy + 32 <= len(full) and dx + 32 <= len(full[0]):
                return [row[dx:dx + 32] for row in full[dy:dy + 32]]
        return self._area_grids.get(map_id, self._solid_screen)

    def area_grid(self, map_id: int) -> tuple[int, int, list[list[int]]]:
        p, sz = self.parent_and_size(map_id)
        if p in self._area_grids:
            return p, sz, self._area_grids[p]
        return p, sz, self._solid_screen

    def tile16_quadrant_types(self, map_id: int, tid: int) -> tuple[int, int, int, int]:
        return self._tile16_quads.get(tid, (0x01, 0x01, 0x01, 0x01))

    def read_exits(self) -> list[dict[str, Any]]:
        return list(self._exits)

    def read_entrances(self) -> list[dict[str, Any]]:
        return list(self._entrances)


# ---------------------------------------------------------------------------
# Fast Row-Run Union-Find & Topology Graph Builder
# ---------------------------------------------------------------------------

def _encode_tile16_quad_info(
    qt: tuple[int, int, int, int],
) -> tuple[tuple[int, int, int, int], int]:
    """Return ((q0_mask, q1_mask, q2_mask, q3_mask), tile_meta_flags).

    tile_meta_flags:
      bit 0 (0x01): contains 0x64 (Minish portal)
      bit 1 (0x02): contains 0x65 (Minish path/bridge)
      bit 2 (0x04): contains cardinal ledge (0x28..0x2B)
      bit 3 (0x08): minish_tile_all_quadrants(qt) passed
    """
    minish_ok = minish_tile_all_quadrants(qt)
    out: list[int] = []
    meta = 0x08 if minish_ok else 0x00
    for t in qt:
        m = 0
        if t in WALK_BASE_TYPES:
            m |= 0x0F
        else:
            if t in CUTTABLE_BUSH_TYPES:
                m |= MODE_BITS["normal_cut"]
            if t == 0x65 and minish_ok:
                m |= MODE_BITS["minish_nocut"]
            if t in WATER_SWIM_TYPES:
                m |= MODE_BITS["zora_swim"]
        if t == 0x64:
            m |= PORTAL_BIT
            meta |= 0x01
        elif t == 0x65:
            meta |= 0x02
        elif 0x28 <= t <= 0x2B:
            meta |= 0x04
        out.append(m)
    return (out[0], out[1], out[2], out[3]), meta


def _label_runs(
    body_rows: list[bytes],
    wb: int,
    hb: int,
    pat: re.Pattern[bytes],
) -> tuple[list[list[tuple[int, int, int]]], list[int], list[tuple[int, int]], list[bool]]:
    """Label 4-connected components from 2x2-body-passable row bytes in C-regex speed."""
    parent_uf: list[int] = []
    run_rows: list[list[tuple[int, int, int]]] = []
    for y in range(hb):
        row_runs: list[tuple[int, int, int]] = []
        for m in pat.finditer(body_rows[y]):
            rid = len(parent_uf)
            parent_uf.append(rid)
            row_runs.append((m.start(), m.end(), rid))
        run_rows.append(row_runs)
        if y > 0:
            prev = run_rows[y - 1]
            i = j = 0
            na, nb = len(prev), len(row_runs)
            while i < na and j < nb:
                a0, a1, ra = prev[i]
                b0, b1, rb = row_runs[j]
                if a1 > b0 and b1 > a0:
                    while parent_uf[ra] != ra:
                        parent_uf[ra] = parent_uf[parent_uf[ra]]
                        ra = parent_uf[ra]
                    while parent_uf[rb] != rb:
                        parent_uf[rb] = parent_uf[parent_uf[rb]]
                        rb = parent_uf[rb]
                    if ra != rb:
                        parent_uf[rb] = ra
                if a1 < b1:
                    i += 1
                else:
                    j += 1

    root_to_cid: dict[int, int] = {}
    sizes: list[int] = []
    sample_xy: list[tuple[int, int]] = []
    touches_border: list[bool] = []
    for y, rr in enumerate(run_rows):
        new_rr: list[tuple[int, int, int]] = []
        is_tb_y = (y == 0 or y == hb - 1)
        for x0, x1, rid in rr:
            r = rid
            while parent_uf[r] != r:
                r = parent_uf[r]
            cid = root_to_cid.get(r)
            if cid is None:
                cid = len(sizes)
                root_to_cid[r] = cid
                sizes.append(0)
                sample_xy.append((x0, y))
                touches_border.append(False)
            sizes[cid] += (x1 - x0)
            if is_tb_y or x0 == 0 or x1 == wb:
                touches_border[cid] = True
            new_rr.append((x0, x1, cid))
        run_rows[y] = new_rr
    return run_rows, sizes, sample_xy, touches_border


def _lookup_comp(run_rows: list[list[tuple[int, int, int]]], gx: int, gy: int) -> int:
    """O(log R) lookup of component ID at 8px body lattice (gx, gy), or -1 if solid."""
    if not (0 <= gy < len(run_rows)):
        return -1
    row = run_rows[gy]
    if not row:
        return -1
    # Find rightmost run with x0 <= gx
    lo, hi = 0, len(row) - 1
    while lo <= hi:
        mid = (lo + hi) >> 1
        x0, x1, cid = row[mid]
        if gx < x0:
            hi = mid - 1
        elif gx >= x1:
            lo = mid + 1
        else:
            return cid
    return -1


@dataclass
class AreaTopology:
    parent_id: int
    w16: int
    h16: int
    w8: int
    h8: int
    wb: int
    hb: int
    grid: list[list[int]]
    rows8_mask: list[bytes]
    run_rows: dict[str, list[list[tuple[int, int, int]]]]
    comp_sizes: dict[str, list[int]]
    comp_samples: dict[str, list[tuple[int, int]]]
    comp_borders: dict[str, list[bool]]
    comp_maps: dict[str, list[set[int]]]
    comp_portals: dict[str, dict[int, list[tuple[int, int, int]]]]
    portals: list[tuple[int, int, int]]  # (phys_map, t16_x, t16_y)
    tile65_cells: list[tuple[int, int, int, bool]]  # (phys_map, t16_x, t16_y, minish_all_quad_ok)
    ledge_edges: dict[str, set[tuple[int, int, str]]]


def _node_id(parent_id: int, mode: str, cid: int) -> str:
    return f"A{parent_id:02X}:{mode}:C{cid}"


def _build_area_topologies(
    ctx: Any,
    global_qmasks: list[tuple[int, int, int, int]],
    global_metas: list[int],
    global_qts: list[tuple[int, int, int, int]],
    override_qmasks: dict[tuple[int, int], tuple[int, int, int, int]],
    override_metas: dict[tuple[int, int], int],
    override_qts: dict[tuple[int, int], tuple[int, int, int, int]],
) -> dict[int, AreaTopology]:
    parents = sorted({ctx.parent_and_size(m)[0] for m in range(ctx.capacity)})
    area_map: dict[int, AreaTopology] = {}
    n_global = len(global_qmasks)

    for p in parents:
        _, _, grid = ctx.area_grid(p)
        h16, w16 = len(grid), len(grid[0])
        w8, h8 = w16 * 2, h16 * 2
        wb, hb = w8 - 1, h8 - 1

        rows8_mask: list[bytes] = []
        portals: list[tuple[int, int, int]] = []
        tile65_cells: list[tuple[int, int, int, bool]] = []
        ledge_quads: list[tuple[int, int, int]] = []

        for y16 in range(h16):
            row = grid[y16]
            py_hi = 8 if y16 >= 32 else 0
            r0 = bytearray(w8)
            r1 = bytearray(w8)
            for x16 in range(w16):
                tid = row[x16]
                phys = p + py_hi + (1 if x16 >= 32 else 0)
                if override_qmasks and (phys, tid) in override_qmasks:
                    qm = override_qmasks[(phys, tid)]
                    meta = override_metas[(phys, tid)]
                    qt = override_qts[(phys, tid)]
                elif tid < n_global:
                    qm = global_qmasks[tid]
                    meta = global_metas[tid]
                    qt = global_qts[tid]
                else:
                    qm = (0, 0, 0, 0)
                    meta = 0
                    qt = (1, 1, 1, 1)

                x2 = x16 * 2
                r0[x2] = qm[0]
                r0[x2 + 1] = qm[1]
                r1[x2] = qm[2]
                r1[x2 + 1] = qm[3]

                if meta & 0x07:
                    if meta & 0x01:
                        portals.append((phys, x16, y16))
                    if meta & 0x02:
                        tile65_cells.append((phys, x16, y16, bool(meta & 0x08)))
                    if meta & 0x04:
                        y2 = y16 * 2
                        for q_idx, t in enumerate(qt):
                            if 0x28 <= t <= 0x2B:
                                ledge_quads.append((x2 + (q_idx & 1), y2 + (q_idx >> 1), t))
            rows8_mask.append(bytes(r0))
            rows8_mask.append(bytes(r1))

        h_ints = [
            int.from_bytes(r[:-1], "big") & int.from_bytes(r[1:], "big")
            for r in rows8_mask
        ]
        body_rows = [
            (h_ints[y] & h_ints[y + 1]).to_bytes(wb, "big")
            for y in range(hb)
        ]

        run_rows_map: dict[str, list[list[tuple[int, int, int]]]] = {}
        comp_sizes: dict[str, list[int]] = {}
        comp_samples: dict[str, list[tuple[int, int]]] = {}
        comp_borders: dict[str, list[bool]] = {}
        comp_maps: dict[str, list[set[int]]] = {}
        comp_portals: dict[str, dict[int, list[tuple[int, int, int]]]] = {}
        ledge_edges: dict[str, set[tuple[int, int, str]]] = {}

        for mode in MODES:
            rr, sizes, samples, borders = _label_runs(body_rows, wb, hb, _MODE_RUN_PATTERNS[mode])
            run_rows_map[mode] = rr
            comp_sizes[mode] = sizes
            comp_samples[mode] = samples
            comp_borders[mode] = borders

            maps_per_c: list[set[int]] = [set() for _ in range(len(sizes))]
            for y, row_runs in enumerate(rr):
                dy_map = 8 if y >= 64 else 0
                for x0, x1, cid in row_runs:
                    if x0 < 64:
                        maps_per_c[cid].add(p + dy_map)
                    if x1 > 64:
                        maps_per_c[cid].add(p + dy_map + 1)
            comp_maps[mode] = maps_per_c

            p_map: dict[int, list[tuple[int, int, int]]] = {}
            for phys, x16, y16 in portals:
                tid = grid[y16][x16]
                qt = override_qts.get((phys, tid)) or (global_qts[tid] if tid < n_global else (1, 1, 1, 1))
                touched_cids: set[int] = set()
                for q_idx, t in enumerate(qt):
                    if t == 0x64:
                        qx = x16 * 2 + (q_idx & 1)
                        qy = y16 * 2 + (q_idx >> 1)
                        for gx in (qx - 1, qx):
                            for gy in (qy - 1, qy):
                                c = _lookup_comp(rr, gx, gy)
                                if c >= 0:
                                    touched_cids.add(c)
                for c in touched_cids:
                    p_map.setdefault(c, []).append((phys, x16, y16))
            comp_portals[mode] = p_map

            ledges_mode: set[tuple[int, int, str]] = set()
            for qx, qy, ltt in ledge_quads:
                if ltt == 0x29:
                    for bx in (qx - 1, qx):
                        src = _lookup_comp(rr, bx, qy - 2)
                        if src >= 0:
                            for jump in range(1, 9):
                                dst = _lookup_comp(rr, bx, qy + jump)
                                if dst >= 0:
                                    if dst != src:
                                        ledges_mode.add((src, dst, "S"))
                                    break
                elif ltt == 0x28:
                    for bx in (qx - 1, qx):
                        src = _lookup_comp(rr, bx, qy + 1)
                        if src >= 0:
                            for jump in range(2, 10):
                                dst = _lookup_comp(rr, bx, qy - jump)
                                if dst >= 0:
                                    if dst != src:
                                        ledges_mode.add((src, dst, "N"))
                                    break
                elif ltt in (0x2A, 0x2B):
                    for by in (qy - 1, qy):
                        src_w = _lookup_comp(rr, qx - 2, by)
                        if src_w >= 0:
                            for jump in range(1, 9):
                                dst_e = _lookup_comp(rr, qx + jump, by)
                                if dst_e >= 0:
                                    if dst_e != src_w:
                                        ledges_mode.add((src_w, dst_e, "E"))
                                    break
                        src_e = _lookup_comp(rr, qx + 1, by)
                        if src_e >= 0:
                            for jump in range(2, 10):
                                dst_w = _lookup_comp(rr, qx - jump, by)
                                if dst_w >= 0:
                                    if dst_w != src_e:
                                        ledges_mode.add((src_e, dst_w, "W"))
                                    break
            ledge_edges[mode] = ledges_mode

        area_map[p] = AreaTopology(
            parent_id=p,
            w16=w16,
            h16=h16,
            w8=w8,
            h8=h8,
            wb=wb,
            hb=hb,
            grid=grid,
            rows8_mask=rows8_mask,
            run_rows=run_rows_map,
            comp_sizes=comp_sizes,
            comp_samples=comp_samples,
            comp_borders=comp_borders,
            comp_maps=comp_maps,
            comp_portals=comp_portals,
            portals=portals,
            tile65_cells=tile65_cells,
            ledge_edges=ledge_edges,
        )
    return area_map


def _map_local_box_in_parent(map_id: int, parent_id: int) -> tuple[int, int]:
    """Return 8x8 origin (ox8, oy8) of physical map_id inside parent area's 8x8 grid."""
    diff = map_id - parent_id
    return (64 if (diff & 1) else 0, 64 if (diff & 8) else 0)


def _compute_seam_edges(
    ctx: Any,
    area_map: dict[int, AreaTopology],
    special_perms: tuple[int, ...],
    intro_perms: tuple[int, ...] | None,
) -> tuple[list[dict[str, Any]], list[tuple[int, int]]]:
    """Build cross-area seam edges across all modes and Part 0 map-border crossings."""
    edges_all: list[dict[str, Any]] = []
    part0_map_seams: list[tuple[int, int]] = []

    seams: list[tuple[int, int, str, bool]] = []
    worlds = [(0x00, min(0x40, ctx.capacity)), (0x40, min(0x80, ctx.capacity))]
    if ctx.capacity > 0x80:
        worlds.append((0x80, min(0xC0, ctx.capacity)))

    for w_start, w_end in worlds:
        for m in range(w_start, w_end):
            local = m - w_start
            col = local % 8
            row = local // 8
            if col < 7 and m + 1 < w_end:
                seams.append((m, m + 1, "H", False))
            if row < 7 and m + 8 < w_end:
                seams.append((m, m + 8, "V", False))

    if ctx.capacity >= 0xC0:
        for lw_m, sw_m in cos.CROSS_WORLD_SEAMS:
            if lw_m < ctx.capacity and sw_m < ctx.capacity:
                seams.append((lw_m, sw_m, "H", True))

    for ma, mb, axis, is_cw in seams:
        pa, _ = ctx.parent_and_size(ma)
        pb, _ = ctx.parent_and_size(mb)
        ta = area_map.get(pa)
        tb = area_map.get(pb)
        if ta is None or tb is None:
            continue

        if (ma, mb, axis) in cos.SELF_LOOP_ONLY_SEAMS:
            allow_ab_normal = False
            allow_ba_normal = False
        elif 0x80 <= ma < 0xC0 and 0x80 <= mb < 0xC0:
            perm_a = special_perms[ma - 0x80]
            perm_b = special_perms[mb - 0x80]
            if axis == "H":
                allow_ab_normal = bool(perm_a & cos.EG_R)
                allow_ba_normal = bool(perm_b & cos.EG_L)
            else:
                allow_ab_normal = bool(perm_a & cos.EG_D)
                allow_ba_normal = bool(perm_b & cos.EG_U)
        else:
            allow_ab_normal = True
            allow_ba_normal = True

        if intro_perms is not None and ma < 0x40:
            perm_ia = intro_perms[ma]
            allow_ab_part0 = bool(perm_ia & (cos.EG_R if axis == "H" else cos.EG_D))
        else:
            allow_ab_part0 = allow_ab_normal

        if intro_perms is not None and mb < 0x40 and not is_cw:
            perm_ib = intro_perms[mb]
            allow_ba_part0 = bool(perm_ib & (cos.EG_L if axis == "H" else cos.EG_U))
        else:
            allow_ba_part0 = allow_ab_normal if not is_cw else False

        ox_a, oy_a = _map_local_box_in_parent(ma, pa)
        ox_b, oy_b = _map_local_box_in_parent(mb, pb)

        if pa == pb:
            # Intra-parent border crossing check (for Part 0 .IntroPermissions map graph)
            if allow_ab_part0 or allow_ba_part0:
                rr_n = ta.run_rows["normal"]
                rr_z = ta.run_rows["zora_swim"]
                has_cross = False
                if axis == "H":
                    for y in range(63):
                        if (_lookup_comp(rr_n, ox_a + 62, oy_a + y) >= 0 and _lookup_comp(rr_n, ox_b, oy_b + y) >= 0) or (
                            _lookup_comp(rr_z, ox_a + 62, oy_a + y) >= 0 and _lookup_comp(rr_z, ox_b, oy_b + y) >= 0
                        ):
                            has_cross = True
                            break
                else:
                    for x in range(63):
                        if (_lookup_comp(rr_n, ox_a + x, oy_a + 62) >= 0 and _lookup_comp(rr_n, ox_b + x, oy_b) >= 0) or (
                            _lookup_comp(rr_z, ox_a + x, oy_a + 62) >= 0 and _lookup_comp(rr_z, ox_b + x, oy_b) >= 0
                        ):
                            has_cross = True
                            break
                if has_cross:
                    if allow_ab_part0:
                        part0_map_seams.append((ma, mb))
                    if allow_ba_part0:
                        part0_map_seams.append((mb, ma))
            continue

        any_walk_cross = False
        for mode in MODES:
            rr_a = ta.run_rows[mode]
            rr_b = tb.run_rows[mode]
            pairs: set[tuple[int, int]] = set()
            if axis == "H":
                for y in range(63):
                    ca = _lookup_comp(rr_a, ox_a + 62, oy_a + y)
                    if ca < 0:
                        continue
                    cb = _lookup_comp(rr_b, ox_b, oy_b + y)
                    if cb >= 0:
                        pairs.add((ca, cb))
            else:
                for x in range(63):
                    ca = _lookup_comp(rr_a, ox_a + x, oy_a + 62)
                    if ca < 0:
                        continue
                    cb = _lookup_comp(rr_b, ox_b + x, oy_b)
                    if cb >= 0:
                        pairs.add((ca, cb))
            if pairs:
                any_walk_cross = True
            for ca, cb in sorted(pairs):
                na = _node_id(pa, mode, ca)
                nb = _node_id(pb, mode, cb)
                if allow_ab_normal:
                    edges_all.append({
                        "src": na,
                        "dst": nb,
                        "kind": "seam",
                        "mode": mode,
                        "directed": True,
                        "meta": {
                            "src_map": f"0x{ma:02X}",
                            "dst_map": f"0x{mb:02X}",
                            "axis": axis,
                            "cross_world": is_cw,
                            "part0_allowed": allow_ab_part0,
                        },
                    })
                if allow_ba_normal:
                    edges_all.append({
                        "src": nb,
                        "dst": na,
                        "kind": "seam",
                        "mode": mode,
                        "directed": True,
                        "meta": {
                            "src_map": f"0x{mb:02X}",
                            "dst_map": f"0x{ma:02X}",
                            "axis": axis,
                            "cross_world": is_cw,
                            "part0_allowed": allow_ba_part0,
                        },
                    })
        if any_walk_cross:
            if allow_ab_part0:
                part0_map_seams.append((ma, mb))
            if allow_ba_part0:
                part0_map_seams.append((mb, ma))

    return edges_all, part0_map_seams


def _find_exit_landing_cell(
    topo: AreaTopology,
    fx: int,
    fy: int,
) -> tuple[int, int] | None:
    """Resolve 8px body lattice landing (lgx, lgy) for an exit foot tile (fx, fy)."""
    rr_n = topo.run_rows["normal"]
    rr_m = topo.run_rows["minish_nocut"]
    rr_z = topo.run_rows["zora_swim"]
    # Step south along ddx=0 first (standard ALTTP door walkout), then small +/-1 lateral fallback
    for dy8 in range(0, 8):
        gx, gy = fx * 2, fy * 2 + dy8
        if _lookup_comp(rr_n, gx, gy) >= 0 or _lookup_comp(rr_m, gx, gy) >= 0 or _lookup_comp(rr_z, gx, gy) >= 0:
            return (gx, gy)
    for dy8 in range(0, 8):
        for dx8 in (-1, 1):
            gx, gy = fx * 2 + dx8, fy * 2 + dy8
            if _lookup_comp(rr_n, gx, gy) >= 0 or _lookup_comp(rr_m, gx, gy) >= 0 or _lookup_comp(rr_z, gx, gy) >= 0:
                return (gx, gy)
    return None


def _find_entrance_approach_cell(
    topo: AreaTopology,
    cx: int,
    cy: int,
) -> tuple[int, int] | None:
    """Resolve 8px body lattice approach (gx, gy) for an entrance trigger tile (cx, cy)."""
    rr_n = topo.run_rows["normal"]
    rr_m = topo.run_rows["minish_nocut"]
    for dx16, dy16 in ((0, 0), (0, 1), (0, 2), (0, 3), (-1, 0), (1, 0), (0, -1)):
        gx, gy = (cx + dx16) * 2, (cy + dy16) * 2
        if _lookup_comp(rr_n, gx, gy) >= 0 or _lookup_comp(rr_m, gx, gy) >= 0:
            return (gx, gy)
    return None


# ---------------------------------------------------------------------------
# Automated Audits (a), (b), (c)
# ---------------------------------------------------------------------------

def _audit_part0_containment(
    ctx: Any,
    area_map: dict[int, AreaTopology],
    part0_map_seams: list[tuple[int, int]],
    edges: list[dict[str, Any]],
    node_index: dict[str, dict[str, Any]],
    intro_perms: tuple[int, ...],
    asm_root: Path,
    *,
    run_asm_gates: bool = True,
) -> dict[str, Any]:
    """Check (a): Part 0 Intro Containment BFS from OW $33 under .IntroPermissions."""
    table_errors = cic.validate_intro_permissions_table(intro_perms)
    asm_errors = (
        cic.verify_asm_gates(asm_root)
        if (run_asm_gates and (asm_root / "Overworld" / "special_overworld" / "edge_guard.asm").is_file())
        else []
    )
    errors = list(table_errors) + list(asm_errors)

    # 1. Physical map-seam BFS from OW $33 over verified 16px-body crossings under .IntroPermissions
    map_adj: dict[int, list[int]] = {}
    for src_m, dst_m in part0_map_seams:
        map_adj.setdefault(src_m, []).append(dst_m)

    visited_maps: set[int] = {0x33} if 0x33 in area_map or ctx.capacity > 0x33 else set()
    mq: deque[int] = deque(visited_maps)
    while mq:
        cm = mq.popleft()
        for nm in map_adj.get(cm, ()):
            if nm not in visited_maps:
                visited_maps.add(nm)
                mq.append(nm)

    # 2. Multi-mode component-graph BFS from OW $33 under part0_allowed seams
    #    (proves that even with bush-cutting, Minish, swimming, ledges, portals,
    #    and indoor transitions, zero leaks escape the approved Part 0 cluster).
    p0_comp_adj: dict[str, list[str]] = {}
    norm_comp_adj: dict[str, list[str]] = {}
    for e in edges:
        k = e["kind"]
        if k == "seam":
            if not e["meta"].get("part0_allowed"):
                continue
            p0_comp_adj.setdefault(e["src"], []).append(e["dst"])
            if e["mode"] == "normal":
                norm_comp_adj.setdefault(e["src"], []).append(e["dst"])
        elif k in ("ledge", "room_transition", "room_transition_minish_retained", "room_transition_strips_minish"):
            p0_comp_adj.setdefault(e["src"], []).append(e["dst"])
            if k in ("ledge", "room_transition") and e.get("mode") == "normal":
                norm_comp_adj.setdefault(e["src"], []).append(e["dst"])
        elif k == "minish_portal":
            p0_comp_adj.setdefault(e["src"], []).append(e["dst"])
            p0_comp_adj.setdefault(e["dst"], []).append(e["src"])

    # Also bridge same-cell mode upgrades within Part 0 components (normal -> normal_cut/zora_swim)
    topo_33 = area_map.get(0x33)
    start_comp_ids: list[str] = []
    start_norm_ids: list[str] = []
    if topo_33 is not None:
        for mode in MODES:
            for c, maps in enumerate(topo_33.comp_maps[mode]):
                if 0x33 in maps:
                    nid = _node_id(0x33, mode, c)
                    start_comp_ids.append(nid)
                    if mode == "normal":
                        start_norm_ids.append(nid)

    # Link overlapping components across modes on Part 0 areas (only when seam-safe)
    for nid, ninfo in node_index.items():
        if ninfo["area_id"] < 0x40 and ninfo["mode"] == "normal":
            # Connect normal node to matching normal_cut / zora_swim node at its sample cell
            p = ninfo["area_id"]
            topo = area_map[p]
            sx, sy = ninfo["sample_xy"]
            for alt_mode in ("normal_cut", "zora_swim"):
                ac = _lookup_comp(topo.run_rows[alt_mode], sx, sy)
                if ac >= 0:
                    anid = _node_id(p, alt_mode, ac)
                    p0_comp_adj.setdefault(nid, []).append(anid)
                    p0_comp_adj.setdefault(anid, []).append(nid)

    vis_comp_multi: set[str] = set(start_comp_ids)
    cq: deque[str] = deque(start_comp_ids)
    while cq:
        u = cq.popleft()
        for v in p0_comp_adj.get(u, ()):
            if v not in vis_comp_multi:
                vis_comp_multi.add(v)
                cq.append(v)

    vis_comp_norm: set[str] = set(start_norm_ids)
    nq: deque[str] = deque(start_norm_ids)
    while nq:
        u = nq.popleft()
        for v in norm_comp_adj.get(u, ()):
            if v not in vis_comp_norm:
                vis_comp_norm.add(v)
                nq.append(v)

    comp_multi_maps: set[int] = set()
    for nid in vis_comp_multi:
        for mhex in node_index[nid]["physical_maps"]:
            comp_multi_maps.add(int(mhex, 16))
    comp_norm_maps: set[int] = set()
    for nid in vis_comp_norm:
        for mhex in node_index[nid]["physical_maps"]:
            comp_norm_maps.add(int(mhex, 16))

    # Note: in multi-mode, a Large area component covers only maps allowed by .IntroPermissions
    # (already checked by validate_intro_permissions_table). Filter comp_multi_maps via visited_maps
    # union for leak reporting, and check both independently for leaks!
    all_reached = visited_maps | comp_multi_maps
    approved = sorted(cic.ALLOWED_INTRO_MAPS)
    missing_approved = sorted(m for m in cic.ALLOWED_INTRO_MAPS if m not in visited_maps)
    leaks = sorted(m for m in all_reached if m not in cic.ALLOWED_INTRO_MAPS)
    endgame_reached = sorted(m for m in PART0_ENDGAME_AREAS if m in all_reached)

    if leaks:
        errors.append(
            "Part 0 BFS leaked outside approved intro cluster: "
            + ", ".join(f"0x{m:02X}" for m in leaks)
        )
    if missing_approved:
        errors.append(
            "Part 0 BFS failed to reach approved intro maps: "
            + ", ".join(f"0x{m:02X}" for m in missing_approved)
        )

    return {
        "passed": len(errors) == 0,
        "start_area": "0x33",
        "start_node_count": len(start_comp_ids),
        "reachable_maps": [f"0x{m:02X}" for m in sorted(visited_maps)],
        "component_normal_reachable_maps": [f"0x{m:02X}" for m in sorted(comp_norm_maps)],
        "component_multimode_reachable_maps": [f"0x{m:02X}" for m in sorted(comp_multi_maps)],
        "approved_maps": [f"0x{m:02X}" for m in approved],
        "missing_approved_maps": [f"0x{m:02X}" for m in missing_approved],
        "disallowed_leaks": [f"0x{m:02X}" for m in leaks],
        "endgame_unreachable": {f"0x{m:02X}": (m not in all_reached) for m in PART0_ENDGAME_AREAS},
        "endgame_reached": [f"0x{m:02X}" for m in endgame_reached],
        "asm_gate_errors": asm_errors,
        "errors": errors,
    }


def _audit_minish_portals_and_corridors(
    ctx: Any,
    area_map: dict[int, AreaTopology],
    seam_edges: list[dict[str, Any]],
) -> dict[str, Any]:
    """Check (b): Minish portal & corridor connectivity across Woods & LW portal areas."""
    errors: list[str] = []

    # Build minish_nocut world graph (seams + minish_nocut ledges) for cross-area checks
    minish_adj: dict[str, set[str]] = {}
    for e in seam_edges:
        if e["mode"] == "minish_nocut":
            minish_adj.setdefault(e["src"], set()).add(e["dst"])
    for p, topo in area_map.items():
        for src_c, dst_c, _ in topo.ledge_edges["minish_nocut"]:
            minish_adj.setdefault(_node_id(p, "minish_nocut", src_c), set()).add(
                _node_id(p, "minish_nocut", dst_c)
            )

    def reachable_from_minish_node(start_nid: str) -> set[str]:
        vis = {start_nid}
        q = deque([start_nid])
        while q:
            u = q.popleft()
            for v in minish_adj.get(u, ()):
                if v not in vis:
                    vis.add(v)
                    q.append(v)
        return vis

    # 1. Toadstool & Lost Woods ($29, $28, $18/$19/$20/$21)
    blocked_65_woods: list[dict[str, Any]] = []
    narrow_65_corridors: list[dict[str, Any]] = []
    woods_reports: list[dict[str, Any]] = []
    total_woods_portals = 0
    connected_woods_portals = 0

    for p in WOODS_PARENT_AREAS:
        topo = area_map.get(p)
        if topo is None:
            continue
        rr_m = topo.run_rows["minish_nocut"]
        for phys, x16, y16, ok in topo.tile65_cells:
            if not ok:
                blocked_65_woods.append({
                    "parent_id": f"0x{p:02X}",
                    "map_id": f"0x{phys:02X}",
                    "tile16_xy": [x16, y16],
                    "quadrants": [f"0x{t:02X}" for t in ctx.tile16_quadrant_types(phys, topo.grid[y16][x16])],
                })
            # Check pure (0x65, 0x65, 0x65, 0x65) corridors are reachable by a 2x2 body
            qt = ctx.tile16_quadrant_types(phys, topo.grid[y16][x16])
            if qt == (0x65, 0x65, 0x65, 0x65):
                cid = _lookup_comp(rr_m, x16 * 2, y16 * 2)
                if cid < 0:
                    narrow_65_corridors.append({
                        "parent_id": f"0x{p:02X}",
                        "map_id": f"0x{phys:02X}",
                        "tile16_xy": [x16, y16],
                    })

        portal_details: list[dict[str, Any]] = []
        comp_ids_seen: set[int] = set()
        for phys, x16, y16 in topo.portals:
            total_woods_portals += 1
            cids = sorted({
                c
                for q_idx, t in enumerate(ctx.tile16_quadrant_types(phys, topo.grid[y16][x16]))
                if t == 0x64
                for gx in (x16 * 2 + (q_idx & 1) - 1, x16 * 2 + (q_idx & 1))
                for gy in (y16 * 2 + (q_idx >> 1) - 1, y16 * 2 + (q_idx >> 1))
                for c in (_lookup_comp(rr_m, gx, gy),)
                if c >= 0
            })
            comp_ids_seen.update(cids)
            portal_details.append({
                "map_id": f"0x{phys:02X}",
                "tile16_xy": [x16, y16],
                "minish_comps": cids,
            })

        single_comp = len(comp_ids_seen) == 1 and bool(topo.portals) and all(bool(d["minish_comps"]) for d in portal_details)
        if single_comp:
            connected_woods_portals += len(topo.portals)
        elif not topo.portals:
            errors.append(f"Woods area 0x{p:02X} has 0 $64 Minish portals")
        else:
            errors.append(
                f"Woods area 0x{p:02X} portals do not share a single minish_nocut component: "
                f"comps={sorted(comp_ids_seen)} details={portal_details}"
            )

        # Count how many distinct normal components merge inside the portal minish component
        merged_normal_count = 0
        if len(comp_ids_seen) == 1:
            mcid = next(iter(comp_ids_seen))
            rr_n = topo.run_rows["normal"]
            merged_n: set[int] = set()
            for y, rlist in enumerate(rr_m):
                for x0, x1, cid in rlist:
                    if cid == mcid:
                        for x in range(x0, x1):
                            nc = _lookup_comp(rr_n, x, y)
                            if nc >= 0:
                                merged_n.add(nc)
            merged_normal_count = len(merged_n)

        woods_reports.append({
            "parent_id": f"0x{p:02X}",
            "portal_count": len(topo.portals),
            "single_minish_component": single_comp,
            "minish_component_ids": sorted(comp_ids_seen),
            "merged_normal_components": merged_normal_count,
            "tile65_count": len(topo.tile65_cells),
            "portals": portal_details,
        })

    if blocked_65_woods:
        errors.append(
            f"Blocked $65 corridor tiles in Toadstool/Lost Woods: {len(blocked_65_woods)}"
        )
    if narrow_65_corridors:
        errors.append(
            f"Narrow pure-$65 corridor tiles failing 3-probe body fit in Woods: {len(narrow_65_corridors)}"
        )

    # 2. All Light World areas ($00-$3F) with $64 portals
    lw_portal_areas: list[dict[str, Any]] = []
    for p, topo in sorted(area_map.items()):
        if p >= 0x40 or not topo.portals:
            continue
        rr_m = topo.run_rows["minish_nocut"]
        p_info: list[dict[str, Any]] = []
        cids_seen: set[int] = set()
        for phys, x16, y16 in topo.portals:
            cids = sorted({
                c
                for q_idx, t in enumerate(ctx.tile16_quadrant_types(phys, topo.grid[y16][x16]))
                if t == 0x64
                for gx in (x16 * 2 + (q_idx & 1) - 1, x16 * 2 + (q_idx & 1))
                for gy in (y16 * 2 + (q_idx >> 1) - 1, y16 * 2 + (q_idx >> 1))
                for c in (_lookup_comp(rr_m, gx, gy),)
                if c >= 0
            })
            cids_seen.update(cids)
            p_info.append({"map_id": f"0x{phys:02X}", "tile16_xy": [x16, y16], "minish_comps": cids})
            if not cids:
                errors.append(f"LW portal on map 0x{phys:02X} at ({x16},{y16}) is unreachable in minish_nocut")

        bad_65 = sum(1 for _, _, _, ok in topo.tile65_cells if not ok)
        # Check if multiple local minish comps connect via world graph (ledges + seams)
        connected_world = len(cids_seen) == 1
        if len(cids_seen) > 1:
            reach_sets = [
                reachable_from_minish_node(_node_id(p, "minish_nocut", c))
                for c in cids_seen
            ]
            # Connected if any directed path links them or a shared hub exists
            nids = [_node_id(p, "minish_nocut", c) for c in cids_seen]
            connected_world = any(all(n in rs for n in nids) for rs in reach_sets)

        lw_portal_areas.append({
            "parent_id": f"0x{p:02X}",
            "portal_count": len(topo.portals),
            "single_local_minish_component": len(cids_seen) == 1,
            "connected_in_world_graph": connected_world,
            "minish_component_ids": sorted(cids_seen),
            "blocked_65_count": bad_65,
            "portals": p_info,
        })

    return {
        "passed": len(errors) == 0,
        "target_areas": [f"0x{p:02X}" for p in WOODS_PARENT_AREAS],
        "total_target_portals": total_woods_portals,
        "connected_target_portals": connected_woods_portals,
        "blocked_65_tiles_woods": blocked_65_woods,
        "narrow_65_corridors_woods": narrow_65_corridors,
        "woods_areas": woods_reports,
        "all_lw_portal_areas": lw_portal_areas,
        "errors": errors,
    }


def _audit_isolated_exit_yards(
    ctx: Any,
    area_map: dict[int, AreaTopology],
    asm_retention: dict[str, Any],
    *,
    strict_asm: bool = False,
) -> dict[str, Any]:
    """Check (c): Detect isolated exit yards and classify Minish form-retention safety."""
    errors: list[str] = []
    landing_errors: list[dict[str, Any]] = []
    dependencies: list[dict[str, Any]] = []
    hazards: list[dict[str, Any]] = []
    one_way_traps: list[dict[str, Any]] = []
    all_flagged: list[dict[str, Any]] = []

    lw_retained = asm_retention.get("lw_minish_retained")
    if strict_asm and lw_retained is not True:
        errors.extend(asm_retention.get("errors") or ["ASM Minish retention check failed"])

    # Precompute per-area ledge escape capability per normal/normal_cut component
    def _can_escape_via_ledge(
        topo: AreaTopology,
        mode: str,
        start_cid: int,
    ) -> bool:
        if start_cid < 0:
            return False
        if topo.comp_borders[mode][start_cid] or bool(topo.comp_portals[mode].get(start_cid)):
            return True
        adj: dict[int, list[int]] = {}
        for s, d, _ in topo.ledge_edges[mode]:
            adj.setdefault(s, []).append(d)
        vis = {start_cid}
        q = deque([start_cid])
        while q:
            u = q.popleft()
            for v in adj.get(u, ()):
                if v not in vis:
                    if topo.comp_borders[mode][v] or bool(topo.comp_portals[mode].get(v)):
                        return True
                    vis.add(v)
                    q.append(v)
        return False

    entrances_by_parent: dict[int, list[dict[str, Any]]] = {}
    for en in ctx.read_entrances():
        entrances_by_parent.setdefault(en["parent_id"], []).append(en)

    exits = ctx.read_exits()
    for ex in exits:
        p = ex["parent_id"]
        topo = area_map.get(p)
        if topo is None:
            continue
        fx, fy = ex["foot_tile_x"], ex["foot_tile_y"]
        land = _find_exit_landing_cell(topo, fx, fy)
        if land is None:
            item = {
                "exit_id": ex["exit_id"],
                "exit_hex": f"0x{ex['exit_id']:02X}",
                "room_id": f"0x{ex['room_id']:04X}",
                "map_id": f"0x{ex['map_id']:02X}",
                "parent_id": f"0x{p:02X}",
                "foot_tile": [fx, fy],
                "kind": "exit_landing_blocked",
                "severity": "error",
            }
            landing_errors.append(item)
            errors.append(
                f"Exit {item['exit_hex']} (map {item['map_id']} room {item['room_id']} foot=({fx},{fy})) has no walkable 16x16 landing"
            )
            continue

        lgx, lgy = land
        cn = _lookup_comp(topo.run_rows["normal"], lgx, lgy)
        cnc = _lookup_comp(topo.run_rows["normal_cut"], lgx, lgy)
        cm = _lookup_comp(topo.run_rows["minish_nocut"], lgx, lgy)

        norm_size = topo.comp_sizes["normal"][cn] if cn >= 0 else 0
        cut_size = topo.comp_sizes["normal_cut"][cnc] if cnc >= 0 else 0
        minish_size = topo.comp_sizes["minish_nocut"][cm] if cm >= 0 else 0

        norm_has_portal = bool(topo.comp_portals["normal"].get(cn)) if cn >= 0 else False
        norm_border = topo.comp_borders["normal"][cn] if cn >= 0 else False
        cut_has_portal = bool(topo.comp_portals["normal_cut"].get(cnc)) if cnc >= 0 else False
        cut_border = topo.comp_borders["normal_cut"][cnc] if cnc >= 0 else False
        minish_has_portal = bool(topo.comp_portals["minish_nocut"].get(cm)) if cm >= 0 else False
        minish_border = topo.comp_borders["minish_nocut"][cm] if cm >= 0 else False

        norm_can_escape = _can_escape_via_ledge(topo, "normal", cn)
        cut_can_escape = _can_escape_via_ledge(topo, "normal_cut", cnc)

        # Isolated exit-yard check: normal component has NO $64 portal, cannot escape
        # to area border (even via bushes/ledges), and Minish component is strictly larger
        # and escapes (reaches a $64 portal, reaches area border, or bridges to larger yard).
        minish_escapes = (
            minish_size > norm_size
            and not norm_has_portal
            and not norm_can_escape
            and not cut_can_escape
            and (minish_has_portal or minish_border or minish_size >= 2 * max(1, norm_size))
        )

        # Also check simpler synthetic isolated-yard case where cut isn't involved
        if minish_escapes:
            is_lw = ex["map_id"] < 0x40
            if is_lw and lw_retained is False:
                classification = "TRAPPED_MINISH_STRIPPED"
                severity = "error"
                safe = False
                errors.append(
                    f"Exit {ex['exit_id']} (0x{ex['exit_id']:02X}) map 0x{ex['map_id']:02X} "
                    f"room 0x{ex['room_id']:04X} foot=({fx},{fy}) norm_comp={norm_size} -> "
                    f"TRAPPED_MINISH_STRIPPED (minish_comp={minish_size}, LoadOverworld_CheckForGbcLink strips Minish)"
                )
            else:
                classification = "SAFE_REQUIRES_MINISH_RETENTION"
                severity = "info"
                safe = True

            record = {
                "exit_id": ex["exit_id"],
                "exit_hex": f"0x{ex['exit_id']:02X}",
                "room_id": f"0x{ex['room_id']:04X}",
                "map_id": f"0x{ex['map_id']:02X}",
                "parent_id": f"0x{p:02X}",
                "foot_tile": [fx, fy],
                "landing_8px_body": [lgx, lgy],
                "norm_comp": norm_size,
                "norm_cut_comp": cut_size,
                "minish_comp": minish_size,
                "norm_has_portal": norm_has_portal,
                "minish_has_portal": minish_has_portal,
                "norm_touches_border": norm_border,
                "minish_touches_border": minish_border,
                "cut_touches_border": cut_border,
                "cut_has_portal": cut_has_portal,
                "classification": classification,
                "severity": severity,
                "safe": safe,
            }
            all_flagged.append(record)
            if safe:
                dependencies.append(record)
            else:
                hazards.append(record)
        elif not norm_has_portal and not norm_can_escape and not cut_can_escape and minish_size == norm_size:
            # Check if yard has ANY return entrance inside its component (or is an interior room return)
            has_return_ent = False
            for en in entrances_by_parent.get(p, []):
                app = _find_entrance_approach_cell(topo, en["local_tile_x"], en["local_tile_y"])
                if app is not None and _lookup_comp(topo.run_rows["normal"], app[0], app[1]) == cn:
                    has_return_ent = True
                    break
            if not has_return_ent and ex["map_id"] not in ctx.overlay_maps and p not in ctx.overlay_maps:
                trap_rec = {
                    "exit_id": ex["exit_id"],
                    "exit_hex": f"0x{ex['exit_id']:02X}",
                    "room_id": f"0x{ex['room_id']:04X}",
                    "map_id": f"0x{ex['map_id']:02X}",
                    "parent_id": f"0x{p:02X}",
                    "foot_tile": [fx, fy],
                    "norm_comp": norm_size,
                    "minish_comp": minish_size,
                    "classification": "ONE_WAY_ISOLATED_YARD",
                    "severity": "warn",
                }
                one_way_traps.append(trap_rec)

    return {
        "passed": len(errors) == 0,
        "total_exits_checked": len(exits),
        "landing_errors": landing_errors,
        "lw_minish_retained": lw_retained,
        "dependencies": dependencies,
        "hazards": hazards,
        "one_way_traps": one_way_traps,
        "all_flagged": all_flagged,
        "errors": errors,
    }


# ---------------------------------------------------------------------------
# Full World Topology Pipeline & Exporters
# ---------------------------------------------------------------------------

def analyze_world_topology(
    ctx: Any,
    *,
    asm_root: Path = ROOT,
    rom_path: str | None = None,
    rom_sha256: str | None = None,
    strict_asm: bool = False,
    simulate_lw_minish_strip: bool = False,
    include_graph: bool = False,
) -> dict[str, Any]:
    """Build G = (V, E) and run Part 0, Minish Portal/Corridor, and Exit-Yard audits."""
    t_start = time.perf_counter()

    ow_tt = ctx.ow_tt
    global_qmasks: list[tuple[int, int, int, int]] = []
    global_metas: list[int] = []
    global_qts: list[tuple[int, int, int, int]] = []
    for w0, w1, w2, w3 in ctx.tile16_table:
        qt = (ow_tt[w0 & 0x1FF], ow_tt[w1 & 0x1FF], ow_tt[w2 & 0x1FF], ow_tt[w3 & 0x1FF])
        qm, meta = _encode_tile16_quad_info(qt)
        global_qmasks.append(qm)
        global_metas.append(meta)
        global_qts.append(qt)

    override_qmasks: dict[tuple[int, int], tuple[int, int, int, int]] = {}
    override_metas: dict[tuple[int, int], int] = {}
    override_qts: dict[tuple[int, int], tuple[int, int, int, int]] = {}
    for (mid, tid), (w0, w1, w2, w3) in ctx.page_tile16.items():
        qt = (ow_tt[w0 & 0x1FF], ow_tt[w1 & 0x1FF], ow_tt[w2 & 0x1FF], ow_tt[w3 & 0x1FF])
        qm, meta = _encode_tile16_quad_info(qt)
        override_qmasks[(mid, tid)] = qm
        override_metas[(mid, tid)] = meta
        override_qts[(mid, tid)] = qt
    t_pre = time.perf_counter()

    area_map = _build_area_topologies(
        ctx,
        global_qmasks,
        global_metas,
        global_qts,
        override_qmasks,
        override_metas,
        override_qts,
    )
    t_comp = time.perf_counter()

    special_perms = getattr(ctx, "edge_perms", None) or load_special_edge_permissions(asm_root)
    intro_perms = getattr(ctx, "intro_perms", None)
    if intro_perms is None:
        edge_asm = asm_root / "Overworld" / "special_overworld" / "edge_guard.asm"
        if edge_asm.is_file():
            intro_perms = cic.parse_intro_permissions(asm_root)
        else:
            intro_perms = tuple(cos.EG_ALL for _ in range(64))

    asm_retention = inspect_minish_retention_asm(asm_root, simulate_strip=simulate_lw_minish_strip)

    # Assemble graph nodes V and edges E
    nodes: list[dict[str, Any]] = []
    node_index: dict[str, dict[str, Any]] = {}
    for p, topo in sorted(area_map.items()):
        for mode in MODES:
            sizes = topo.comp_sizes[mode]
            samples = topo.comp_samples[mode]
            borders = topo.comp_borders[mode]
            maps_list = topo.comp_maps[mode]
            p_map = topo.comp_portals[mode]
            for cid, sz in enumerate(sizes):
                nid = _node_id(p, mode, cid)
                portals_here = [
                    {"map_id": f"0x{pm:02X}", "tile16_xy": [x16, y16]}
                    for pm, x16, y16 in p_map.get(cid, [])
                ]
                node = {
                    "id": nid,
                    "area_id": p,
                    "area_hex": f"0x{p:02X}",
                    "mode": mode,
                    "comp_id": cid,
                    "size_cells": sz,
                    "sample_xy": [samples[cid][0], samples[cid][1]],
                    "physical_maps": [f"0x{m:02X}" for m in sorted(maps_list[cid])],
                    "has_portal": bool(portals_here),
                    "portals": portals_here,
                    "touches_border": borders[cid],
                    "exits": [],
                    "entrances": [],
                }
                nodes.append(node)
                node_index[nid] = node

    # Attach exits & entrances to their nodes
    exits = ctx.read_exits()
    entrances = ctx.read_entrances()
    exit_nodes: dict[int, dict[str, str]] = {}
    for ex in exits:
        p = ex["parent_id"]
        topo = area_map.get(p)
        if topo is None:
            continue
        land = _find_exit_landing_cell(topo, ex["foot_tile_x"], ex["foot_tile_y"])
        if land is None:
            continue
        en_map: dict[str, str] = {}
        for mode in MODES:
            cid = _lookup_comp(topo.run_rows[mode], land[0], land[1])
            if cid >= 0:
                nid = _node_id(p, mode, cid)
                node_index[nid]["exits"].append(ex["exit_id"])
                en_map[mode] = nid
        exit_nodes[ex["exit_id"]] = en_map

    entrance_nodes: dict[int, dict[str, str]] = {}
    for en in entrances:
        p = en["parent_id"]
        topo = area_map.get(p)
        if topo is None:
            continue
        app = _find_entrance_approach_cell(topo, en["local_tile_x"], en["local_tile_y"])
        if app is None:
            continue
        em: dict[str, str] = {}
        for mode in MODES:
            cid = _lookup_comp(topo.run_rows[mode], app[0], app[1])
            if cid >= 0:
                nid = _node_id(p, mode, cid)
                node_index[nid]["entrances"].append(en["ow_ent_index"])
                em[mode] = nid
        entrance_nodes[en["ow_ent_index"]] = em

    # Edges E
    seam_edges, part0_map_seams = _compute_seam_edges(ctx, area_map, special_perms, intro_perms)
    edges: list[dict[str, Any]] = list(seam_edges)

    # 1. $64 Minish portal edges: normal/normal_cut <-> minish_nocut
    for p, topo in sorted(area_map.items()):
        rr_n = topo.run_rows["normal"]
        rr_nc = topo.run_rows["normal_cut"]
        rr_m = topo.run_rows["minish_nocut"]
        for phys, x16, y16 in topo.portals:
            qt = ctx.tile16_quadrant_types(phys, topo.grid[y16][x16])
            c_m_set: set[int] = set()
            c_n_set: set[int] = set()
            c_nc_set: set[int] = set()
            for q_idx, t in enumerate(qt):
                if t == 0x64:
                    qx, qy = x16 * 2 + (q_idx & 1), y16 * 2 + (q_idx >> 1)
                    for gx in (qx - 1, qx):
                        for gy in (qy - 1, qy):
                            cm = _lookup_comp(rr_m, gx, gy)
                            cn = _lookup_comp(rr_n, gx, gy)
                            cnc = _lookup_comp(rr_nc, gx, gy)
                            if cm >= 0:
                                c_m_set.add(cm)
                            if cn >= 0:
                                c_n_set.add(cn)
                            if cnc >= 0:
                                c_nc_set.add(cnc)
            for cm in sorted(c_m_set):
                nm = _node_id(p, "minish_nocut", cm)
                for cn in sorted(c_n_set):
                    nn = _node_id(p, "normal", cn)
                    edges.append({
                        "src": nn, "dst": nm, "kind": "minish_portal",
                        "mode": "normal<->minish_nocut", "directed": False,
                        "meta": {"map_id": f"0x{phys:02X}", "tile16_xy": [x16, y16]},
                    })
                for cnc in sorted(c_nc_set):
                    nnc = _node_id(p, "normal_cut", cnc)
                    edges.append({
                        "src": nnc, "dst": nm, "kind": "minish_portal",
                        "mode": "normal_cut<->minish_nocut", "directed": False,
                        "meta": {"map_id": f"0x{phys:02X}", "tile16_xy": [x16, y16]},
                    })

    # 2. One-way ledge edges within area
    for p, topo in sorted(area_map.items()):
        for mode in MODES:
            for src_c, dst_c, direction in sorted(topo.ledge_edges[mode]):
                edges.append({
                    "src": _node_id(p, mode, src_c),
                    "dst": _node_id(p, mode, dst_c),
                    "kind": "ledge",
                    "mode": mode,
                    "directed": True,
                    "meta": {"area_id": f"0x{p:02X}", "direction": direction},
                })

    # 3. Form-retention edges across overworld entrances -> room -> exits
    exits_by_room: dict[int, list[dict[str, Any]]] = {}
    for ex in exits:
        exits_by_room.setdefault(ex["room_id"], []).append(ex)
    lw_retained = asm_retention.get("lw_minish_retained") is True
    for en in entrances:
        em = entrance_nodes.get(en["ow_ent_index"])
        if not em:
            continue
        en_is_dw = bool(en["map_id"] & 0x40)
        for ex in exits_by_room.get(en["room_id"], ()):
            if bool(ex["map_id"] & 0x40) != en_is_dw:
                continue
            exm = exit_nodes.get(ex["exit_id"])
            if not exm:
                continue
            if "normal" in em and "normal" in exm:
                edges.append({
                    "src": em["normal"], "dst": exm["normal"],
                    "kind": "room_transition", "mode": "normal", "directed": True,
                    "meta": {
                        "room_id": f"0x{en['room_id']:04X}",
                        "entrance_index": en["ow_ent_index"],
                        "exit_id": ex["exit_id"],
                    },
                })
            if "minish_nocut" in em:
                is_lw_exit = ex["map_id"] < 0x40
                retains = lw_retained if is_lw_exit else True
                dst_mode = "minish_nocut" if retains else "normal"
                if dst_mode in exm:
                    edges.append({
                        "src": em["minish_nocut"],
                        "dst": exm[dst_mode],
                        "kind": "room_transition_minish_retained" if retains else "room_transition_strips_minish",
                        "mode": f"minish_nocut->{dst_mode}",
                        "directed": True,
                        "meta": {
                            "room_id": f"0x{en['room_id']:04X}",
                            "entrance_index": en["ow_ent_index"],
                            "exit_id": ex["exit_id"],
                            "preserves_minish": retains,
                        },
                    })

    t_edges = time.perf_counter()

    # Run the 3 automated checks
    check_a = _audit_part0_containment(
        ctx, area_map, part0_map_seams, edges, node_index, intro_perms, asm_root,
        run_asm_gates=(getattr(ctx, "intro_perms", None) is None),
    )
    check_b = _audit_minish_portals_and_corridors(ctx, area_map, seam_edges)
    check_c = _audit_isolated_exit_yards(ctx, area_map, asm_retention, strict_asm=strict_asm)
    t_checks = time.perf_counter()

    all_errors = list(check_a["errors"]) + list(check_b["errors"]) + list(check_c["errors"])
    nodes_by_mode = {m: sum(1 for n in nodes if n["mode"] == m) for m in MODES}
    edges_by_kind: dict[str, int] = {}
    for e in edges:
        k = e["kind"]
        edges_by_kind[k] = edges_by_kind.get(k, 0) + 1

    elapsed_ms = round((t_checks - t_start) * 1000.0, 2)
    report: dict[str, Any] = {
        "schema_version": "1.0",
        "rom_path": rom_path,
        "rom_sha256": rom_sha256,
        "maps_capacity": ctx.capacity,
        "parent_areas": len(area_map),
        "elapsed_ms": elapsed_ms,
        "timings_ms": {
            "precompute_ms": round((t_pre - t_start) * 1000.0, 2),
            "components_ms": round((t_comp - t_pre) * 1000.0, 2),
            "edges_ms": round((t_edges - t_comp) * 1000.0, 2),
            "checks_ms": round((t_checks - t_edges) * 1000.0, 2),
        },
        "asm_minish_retention": asm_retention,
        "graph_summary": {
            "node_count": len(nodes),
            "edge_count": len(edges),
            "nodes_by_mode": nodes_by_mode,
            "edges_by_kind": edges_by_kind,
        },
        "checks": {
            "part0_intro_containment": check_a,
            "minish_portal_connectivity": check_b,
            "isolated_exit_yards": check_c,
        },
        "errors": all_errors,
        "warnings": check_c["one_way_traps"],
        "status": "passed" if not all_errors else "failed",
    }
    if include_graph:
        report["graph"] = {
            "node_count": len(nodes),
            "edge_count": len(edges),
            "nodes": nodes,
            "edges": edges,
        }
    return report


def export_topology_dot(report: dict[str, Any]) -> str:
    """Serialize world topology graph G = (V, E) as Graphviz DOT."""
    graph = report.get("graph")
    if graph is None:
        raise ValueError("Report must be generated with include_graph=True for DOT export")

    mode_colors = {
        "normal": "#2b6cb0",
        "normal_cut": "#2f855a",
        "minish_nocut": "#b7791f",
        "zora_swim": "#0987a0",
    }
    kind_styles = {
        "seam": 'color="#4a5568"',
        "minish_portal": 'color="#d69e2e" style="bold" dir="both"',
        "ledge": 'color="#805ad5" style="dashed"',
        "room_transition": 'color="#718096" style="dotted"',
        "room_transition_minish_retained": 'color="#38a169" style="bold"',
        "room_transition_strips_minish": 'color="#e53e3e" style="bold"',
    }

    lines = [
        "digraph WorldTopology {",
        '  graph [rankdir=LR, overlap=false, splines=true, fontname="Helvetica"];',
        '  node [shape=box, style=filled, fillcolor="#f7fafc", fontname="Helvetica", fontsize=10];',
        '  edge [fontname="Helvetica", fontsize=9];',
    ]

    flagged_exits = {
        item["exit_id"]: item["classification"]
        for item in report.get("checks", {}).get("isolated_exit_yards", {}).get("all_flagged", [])
    }

    for n in graph["nodes"]:
        color = mode_colors.get(n["mode"], "#4a5568")
        tags = [f"{n['area_hex']} {n['mode']} C{n['comp_id']}", f"cells={n['size_cells']}"]
        if n["has_portal"]:
            tags.append("portal=$64")
        if n["exits"]:
            ex_tags = []
            for eid in n["exits"]:
                cls = flagged_exits.get(eid)
                ex_tags.append(f"ex{eid}({cls})" if cls else f"ex{eid}")
            tags.append(",".join(ex_tags))
        label = "\\n".join(tags).replace('"', '\\"')
        fill = "#fed7d7" if any(flagged_exits.get(e) == "TRAPPED_MINISH_STRIPPED" for e in n["exits"]) else (
            "#fefcbf" if any(e in flagged_exits for e in n["exits"]) else "#f7fafc"
        )
        lines.append(f'  "{n["id"]}" [label="{label}", color="{color}", fillcolor="{fill}"];')

    for e in graph["edges"]:
        style = kind_styles.get(e["kind"], 'color="#718096"')
        lines.append(f'  "{e["src"]}" -> "{e["dst"]}" [label="{e["kind"]}", {style}];')

    lines.append("}")
    return "\n".join(lines) + "\n"


def format_text_summary(report: dict[str, Any], *, show_timing: bool = False) -> str:
    """Format concise human-readable summary of world topology validation."""
    gs = report["graph_summary"]
    ca = report["checks"]["part0_intro_containment"]
    cb = report["checks"]["minish_portal_connectivity"]
    cc = report["checks"]["isolated_exit_yards"]
    asm = report["asm_minish_retention"]

    lines = [
        f"[*] World Topology Graph ({report['status']}, {report['maps_capacity']} maps, "
        f"{report['parent_areas']} parent areas): V={gs['node_count']} nodes, E={gs['edge_count']} edges",
        f"  [a] Part 0 Intro Containment: {'PASS' if ca['passed'] else 'FAIL'} "
        f"(reachable={len(ca['reachable_maps'])}/{len(ca['approved_maps'])}, leaks={len(ca['disallowed_leaks'])})",
        f"  [b] Minish Portals & Corridors: {'PASS' if cb['passed'] else 'FAIL'} "
        f"(woods portals={cb['connected_target_portals']}/{cb['total_target_portals']}, "
        f"blocked_$65={len(cb['blocked_65_tiles_woods'])}, narrow_$65={len(cb['narrow_65_corridors_woods'])})",
        f"  [c] Isolated Exit-Yard Audit: {'PASS' if cc['passed'] else 'FAIL'} "
        f"(exits={cc['total_exits_checked']}, lw_minish_retained={asm['lw_minish_retained']} "
        f"[{asm['guard_detail']}], safe_deps={len(cc['dependencies'])}, hazards={len(cc['hazards'])})",
    ]
    for dep in cc["dependencies"]:
        lines.append(
            f"      - [SAFE DEP] exit_id={dep['exit_id']} ({dep['exit_hex']}) "
            f"map={dep['map_id']} room={dep['room_id']} foot={tuple(dep['foot_tile'])} "
            f"norm_comp={dep['norm_comp']} minish_comp={dep['minish_comp']} -> {dep['classification']}"
        )
    for haz in cc["hazards"]:
        lines.append(
            f"      - [HAZARD] exit_id={haz['exit_id']} ({haz['exit_hex']}) "
            f"map={haz['map_id']} room={haz['room_id']} foot={tuple(haz['foot_tile'])} "
            f"norm_comp={haz['norm_comp']} minish_comp={haz['minish_comp']} -> {haz['classification']}"
        )
    for err in report["errors"]:
        lines.append(f"  [ERROR] {err}")
    if show_timing:
        tm = report["timings_ms"]
        lines.append(
            f"  [timing] elapsed_ms={report['elapsed_ms']} "
            f"(pre={tm['precompute_ms']}, comps={tm['components_ms']}, "
            f"edges={tm['edges_ms']}, checks={tm['checks_ms']})"
        )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    ap.add_argument("--rom", type=Path, default=ROOT / "Roms" / "oos168x.sfc", help="Path to ROM (.sfc)")
    ap.add_argument("--asm-root", type=Path, default=ROOT, help="Repository ASM root for edge_guard.asm & gbc_form.asm")
    ap.add_argument("--json", action="store_true", help="Print JSON summary report to stdout")
    ap.add_argument("--export-dot", type=Path, help="Write full G = (V, E) Graphviz .dot to path")
    ap.add_argument("--export-json", type=Path, help="Write full report + G = (V, E) JSON to path")
    ap.add_argument("--strict", action="store_true", help="Exit nonzero when any check fails")
    ap.add_argument("--strict-asm", action="store_true", help="Require ASM Minish retention check to pass")
    ap.add_argument("--timing", action="store_true", help="Report wall-clock elapsed_ms breakdown")
    args = ap.parse_args(argv)

    t0 = time.perf_counter()
    rom_path = args.rom.expanduser().resolve()
    asm_root = args.asm_root.expanduser().resolve()
    rom = sic.load_rom_bytes(rom_path)
    rom_hash = sha256(rom).hexdigest()
    ctx = cos.OverworldContext(rom, root=asm_root)
    t_ctx = time.perf_counter()

    need_full_graph = bool(args.export_dot or args.export_json)
    report = analyze_world_topology(
        ctx,
        asm_root=asm_root,
        rom_path=str(rom_path),
        rom_sha256=rom_hash,
        strict_asm=args.strict_asm,
        include_graph=need_full_graph,
    )
    # Include context load time in total wall-clock elapsed_ms
    total_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    report["timings_ms"]["rom_context_ms"] = round((t_ctx - t0) * 1000.0, 2)
    report["elapsed_ms"] = total_ms

    if args.export_json:
        args.export_json.parent.mkdir(parents=True, exist_ok=True)
        args.export_json.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    if args.export_dot:
        args.export_dot.parent.mkdir(parents=True, exist_ok=True)
        args.export_dot.write_text(export_topology_dot(report), encoding="utf-8")

    stdout_report = {k: v for k, v in report.items() if k != "graph"}
    if args.json:
        print(json.dumps(stdout_report, indent=2))
    else:
        print(format_text_summary(stdout_report, show_timing=args.timing))

    if (args.strict or args.strict_asm) and report["status"] != "passed":
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Overworld & Special-Overworld Sprite Placement Ground Validator (RETRO Change H).

Audits overworld ($00-$7F) and special-overworld ($80-$BF) sprite placements
across phases 0, 1, and 2 on a rev5 OOSOW192 / ZSCustomOverworld ROM.

Features:
  - Uses `z3ed overworld-placement-audit` when supported by the selected z3ed
    binary, falling back cleanly to the shared repo native loader
    (`GrammarContext` / `OverworldContext`, honoring Record 413 page_tile16
    overrides and Sky TileTypes).
  - Evaluates the underlying Tile16 and all 4 Tile8 quadrant OverworldTileTypes
    against sprite habitat classes (ground, amphibious, coastal, water_only,
    aerial_perched), rejecting actors standing on solid trees/cliffs/walls,
    pits, deep water, ledges, or unintended blockers.
  - Supports `--forbid-tile16` / `--require-tile16` policies (e.g., grass-only
    placement checks that reject path tiles) and `--proposals <json>` preflight
    before committing placements to a ROM.
  - Optionally renders an annotated contact-sheet PNG (`--contact-sheet`) of
    `16x16`-tile neighborhoods around audited sprites (using `z3ed
    overworld-render` on a staged read-only ROM copy with a matched project)
    so agents visually verify placements before presenting them to scawful.

Usage:
  python3 Scripts/Overworld/check_placement_ground.py --rom <rom.sfc> --maps 0x36,0x37,0xB0,0xB1
  python3 Scripts/Overworld/check_placement_ground.py --rom <rom.sfc> --maps goron-coast --phases 1,2 --contact-sheet /tmp/goron_ground.png --crop-scope all
  python3 Scripts/Overworld/check_placement_ground.py --rom <rom.sfc> --maps 0xA8,0xA9 --forbid-tile16 0x034,0x035 --out-json /tmp/deku_ground.json
"""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
import math
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from typing import Any

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[2]
for _rel in ("Scripts/Overworld", "Scripts/Build", "Scripts/Tools"):
    _p = str(ROOT / _rel)
    if _p not in sys.path:
        sys.path.insert(0, _p)

import check_overworld_seams as cos  # noqa: E402
import check_ow_grammar as owg  # noqa: E402
import check_sprite_sheet_compat as cssc  # noqa: E402
import overworld_region_board as orb  # noqa: E402
import scene_intent_common as sic  # noqa: E402

TOOL_NAME = "oos-placement-ground"
SCHEMA_VERSION = 1

SEVERITY_RANK = {"OK": 0, "INFO": 1, "WARN": 2, "ERROR": 3}

# Habitat classes grounded in ALTTP + Oracle custom sprite tables.
AERIAL_OR_PERCHED_SPRITES: frozenset[int] = owg.NON_GROUND_SPRITES
WATER_ONLY_SPRITES: frozenset[int] = frozenset(cssc.WATER_ONLY_SPRITES) | frozenset({
    0xA2,  # Sprite_Octoboss (Abyss water boss)
    0xAB,  # Sprite_CheepCheep / Blooper
    0xBA,  # Whirlpool
    0xC0,  # Catfish
})
COASTAL_SPRITES: frozenset[int] = frozenset(cssc.COASTAL_WATER_SPRITES) | frozenset({
    0xB8,  # SeaZora / Princess
    0xF0,  # Mermaid
})
AMPHIBIOUS_SPRITES: frozenset[int] = frozenset({
    0x77,  # Sprite_DekuLeaf (floating lily pad on water OR Deku Flower on grass)
})

# OverworldTileTypes 0x27 is a doorway/cave threshold tile (pass-through trigger).
DOOR_THRESHOLD_TT = 0x27

QUADRANT_COLORS_RGBA: dict[str, tuple[int, int, int, int]] = {
    "walkable": (46, 204, 113, 120),
    "shallow_water": (0, 215, 240, 145),
    "deep_water": (32, 96, 235, 165),
    "solid": (235, 92, 30, 165),
    "pit": (180, 40, 220, 175),
    "ledge": (245, 210, 60, 155),
    "interactive": (175, 215, 55, 145),
}

STATUS_BORDER_RGB: dict[str, tuple[int, int, int]] = {
    "OK": (58, 186, 106),
    "INFO": (92, 168, 228),
    "WARN": (236, 174, 48),
    "ERROR": (228, 68, 68),
}


def classify_quadrant_tiletype(tt: int) -> str:
    """Classify one OverworldTileTypes byte with explicit pit separation."""
    if tt in cos.PIT_TT:
        return "pit"
    return cos.classify_tiletype(tt)


def sprite_habitat(sid: int) -> str:
    """Return habitat category for an overworld sprite ID."""
    if sid in AERIAL_OR_PERCHED_SPRITES:
        return "aerial_perched"
    if sid in WATER_ONLY_SPRITES:
        return "water_only"
    if sid in COASTAL_SPRITES:
        return "coastal"
    if sid in AMPHIBIOUS_SPRITES:
        return "amphibious"
    return "ground"


def parse_hex_set(spec: str | None) -> set[int]:
    """Parse comma-separated hex/decimal integers (e.g. '0x034,$035,54')."""
    if not spec:
        return set()
    out: set[int] = set()
    for raw in spec.split(","):
        tok = raw.strip()
        if not tok:
            continue
        if tok.startswith("$"):
            out.add(int(tok[1:], 16))
        elif tok.lower().startswith("0x"):
            out.add(int(tok, 16))
        else:
            out.add(int(tok, 0))
    return out


def parse_phases(spec: str) -> list[int]:
    phases: list[int] = []
    for tok in (spec or "0,1,2").split(","):
        tok = tok.strip()
        if not tok:
            continue
        p = int(tok, 0)
        if p not in (0, 1, 2):
            raise ValueError(f"Invalid phase {p!r}; expected 0, 1, or 2")
        if p not in phases:
            phases.append(p)
    if not phases:
        raise ValueError("At least one phase (0, 1, 2) must be specified")
    return phases


def _z3ed_supports_placement_audit(z3ed_bin: Path | None) -> bool:
    if z3ed_bin is None or not z3ed_bin.is_file():
        return False
    try:
        proc = subprocess.run(
            [str(z3ed_bin), "overworld-placement-audit", "--help"],
            capture_output=True,
            text=True,
            timeout=5,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    combined = (proc.stdout or "") + "\n" + (proc.stderr or "")
    return proc.returncode == 0 and "overworld-placement-audit" in combined and "Unknown command" not in combined


def _query_z3ed_placement_audit(
    z3ed_bin: Path,
    rom_path: Path,
    phases: list[int],
) -> dict[str, Any] | None:
    """Optionally invoke `z3ed overworld-placement-audit` on a staged RO ROM copy."""
    if not _z3ed_supports_placement_audit(z3ed_bin):
        return None
    with sic.staged_ro_rom(rom_path) as (ro_copy, _sha):
        cmd = [
            str(z3ed_bin),
            "overworld-placement-audit",
            f"--rom={ro_copy}",
            "--format=json",
        ]
        if len(phases) == 1:
            cmd.append(f"--phase={phases[0]}")
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        except (OSError, subprocess.SubprocessError):
            return None
        if proc.returncode != 0:
            return None
        try:
            return json.loads(proc.stdout)
        except json.JSONDecodeError:
            return None


def _count_walkable_neighbors(
    ctx: owg.GrammarContext,
    parent_id: int,
    agrid: list[list[int]],
    sx: int,
    sy: int,
) -> int:
    dim_h, dim_w = len(agrid), len(agrid[0])
    walkable_neighbors = 0
    for dx, dy in ((0, -1), (0, 1), (-1, 0), (1, 0)):
        nx, ny = sx + dx, sy + dy
        if not (0 <= nx < dim_w and 0 <= ny < dim_h):
            continue
        n_phys = parent_id + (8 if ny >= 32 else 0) + (1 if nx >= 32 else 0)
        n_tid = agrid[ny][nx]
        n_tts = ctx.tile16_quadrant_types(n_phys, n_tid)
        n_qs = tuple(classify_quadrant_tiletype(t) for t in n_tts)
        if any(q in ("walkable", "shallow_water") for q in n_qs) and "pit" not in n_qs:
            walkable_neighbors += 1
    return walkable_neighbors


def evaluate_placement(
    ctx: owg.GrammarContext,
    *,
    parent_id: int,
    phase: int,
    sx: int,
    sy: int,
    raw_x: int,
    raw_y: int,
    sid: int,
    agrid: list[list[int]],
    forbid_tile16: set[int] | None = None,
    require_tile16: set[int] | None = None,
    source: str = "rom",
) -> dict[str, Any]:
    """Evaluate a single sprite placement and return a structured placement record."""
    dim_h, dim_w = len(agrid), len(agrid[0])
    name = ctx.sprite_name(sid)
    habitat = sprite_habitat(sid)
    findings: list[dict[str, Any]] = []

    def add_finding(rule_id: str, severity: str, message: str, fix_hint: str) -> None:
        findings.append({
            "rule_id": rule_id,
            "severity": severity,
            "message": message,
            "fix_hint": fix_hint,
        })

    if sx < 0 or sy < 0 or sx >= dim_w or sy >= dim_h or raw_x >= 64 or raw_y >= 64:
        phys = parent_id
        add_finding(
            "GROUND-OOB",
            "ERROR",
            f"Sprite 0x{sid:02X} ({name}) at phase {phase} ({sx},{sy}) raw=({raw_x},{raw_y}) is OOB for {dim_w}x{dim_h} area 0x{parent_id:02X}.",
            f"Move sprite inside 0..{dim_w - 1} x 0..{dim_h - 1} or remove stale placement.",
        )
        return {
            "source": source,
            "parent_id": f"0x{parent_id:02X}",
            "map_id": f"0x{phys:02X}",
            "map_label": ctx.map_label(phys),
            "phase": phase,
            "x": sx,
            "y": sy,
            "local_x": sx % 32,
            "local_y": sy % 32,
            "raw_x": raw_x,
            "raw_y": raw_y,
            "sprite_id": f"0x{sid:02X}",
            "sprite_name": name,
            "habitat": habitat,
            "tile16": None,
            "quadrant_types": [],
            "quadrant_classes": [],
            "walkable_neighbors": 0,
            "status": "ERROR",
            "finding_key": f"ground:0x{phys:02X}:p{phase}:{sx},{sy}:0x{sid:02X}:GROUND-OOB",
            "findings": findings,
        }

    phys = parent_id + (8 if sy >= 32 else 0) + (1 if sx >= 32 else 0)
    tid = agrid[sy][sx]
    tts = ctx.tile16_quadrant_types(phys, tid)
    qs = tuple(classify_quadrant_tiletype(t) for t in tts)
    has_door = DOOR_THRESHOLD_TT in tts
    n_solid = sum(1 for c in qs if c == "solid")
    n_deep = sum(1 for c in qs if c == "deep_water")
    n_shallow = sum(1 for c in qs if c == "shallow_water")
    n_water = n_deep + n_shallow
    n_walkable = sum(1 for c in qs if c == "walkable")
    n_ledge = sum(1 for c in qs if c == "ledge")
    n_pit = sum(1 for c in qs if c == "pit")
    n_interactive = sum(1 for c in qs if c == "interactive")
    walkable_neighbors = _count_walkable_neighbors(ctx, parent_id, agrid, sx, sy)

    if habitat == "aerial_perched":
        pass
    elif habitat == "water_only":
        if n_water == 0:
            add_finding(
                "GROUND-WATER-REQUIRED",
                "ERROR",
                f"Water-only sprite 0x{sid:02X} ({name}) placed on dry/non-water Tile16 0x{tid:03X} ({list(qs)}).",
                "Relocate aquatic sprite onto deep or shallow water tiles.",
            )
    else:
        if n_pit > 0:
            add_finding(
                "GROUND-PIT",
                "ERROR",
                f"Sprite 0x{sid:02X} ({name}) stands on pit/void Tile16 0x{tid:03X} (tt={[f'0x{t:02X}' for t in tts]}).",
                "Move sprite onto solid walkable ground away from pit tiles.",
            )
        if n_ledge > 0:
            add_finding(
                "GROUND-LEDGE",
                "ERROR",
                f"Sprite 0x{sid:02X} ({name}) stands on jump-ledge Tile16 0x{tid:03X} (tt={[f'0x{t:02X}' for t in tts]}).",
                "Move sprite onto flat walkable ground off the ledge lip.",
            )
        if not has_door:
            if n_solid >= 3:
                add_finding(
                    "GROUND-SOLID",
                    "ERROR",
                    f"Sprite 0x{sid:02X} ({name}) embedded in solid tree/cliff/wall Tile16 0x{tid:03X} ({n_solid}/4 solid quadrants, tt={[f'0x{t:02X}' for t in tts]}).",
                    "Relocate sprite onto an open walkable tile clear of trees, cliffs, and walls.",
                )
            elif n_solid in (1, 2):
                add_finding(
                    "GROUND-SOLID-EDGE",
                    "WARN",
                    f"Sprite 0x{sid:02X} ({name}) clips a solid tree/cliff/wall edge on Tile16 0x{tid:03X} ({n_solid}/4 solid quadrants, tt={[f'0x{t:02X}' for t in tts]}).",
                    "Nudge sprite 1 tile away from the solid edge so all 4 quadrants are open.",
                )
        if habitat == "ground":
            if n_deep >= 2 or (n_deep >= 1 and n_walkable == 0):
                add_finding(
                    "GROUND-WATER",
                    "ERROR",
                    f"Land sprite 0x{sid:02X} ({name}) placed on deep-water Tile16 0x{tid:03X} ({list(qs)}).",
                    "Relocate land sprite onto dry walkable ground or swap to an aquatic actor.",
                )
            elif n_interactive >= 2:
                add_finding(
                    "GROUND-BLOCKER",
                    "WARN",
                    f"Sprite 0x{sid:02X} ({name}) overlaps interactive blocker Tile16 0x{tid:03X} (bush/rock/sign/peg, tt={[f'0x{t:02X}' for t in tts]}).",
                    "Verify blocker overlap is intentional (e.g. under-bush pickup) or move to open ground.",
                )
        elif habitat == "amphibious":
            if n_interactive >= 2:
                add_finding(
                    "GROUND-BLOCKER",
                    "WARN",
                    f"Amphibious object 0x{sid:02X} ({name}) overlaps interactive blocker Tile16 0x{tid:03X}.",
                    "Place Deku Flower / lily pad on unobstructed turf or open water.",
                )

        if habitat in ("ground", "amphibious") and not findings and n_walkable > 0 and walkable_neighbors == 0:
            add_finding(
                "GROUND-TRAPPED",
                "WARN",
                f"Sprite 0x{sid:02X} ({name}) sits on an isolated 1x1 walkable pocket (0 walkable orthogonal neighbors).",
                "Ensure at least one adjacent tile is passable so Link can reach/interact with the sprite.",
            )

    if forbid_tile16 and tid in forbid_tile16:
        add_finding(
            "GROUND-TILE-POLICY",
            "ERROR",
            f"Sprite 0x{sid:02X} ({name}) sits on forbidden Tile16 0x{tid:03X} (--forbid-tile16 policy).",
            "Move sprite onto an approved terrain Tile16 (e.g. grass instead of path).",
        )
    if require_tile16 and tid not in require_tile16:
        add_finding(
            "GROUND-TILE-POLICY",
            "ERROR",
            f"Sprite 0x{sid:02X} ({name}) sits on Tile16 0x{tid:03X}, outside --require-tile16 allowlist.",
            "Move sprite onto one of the required terrain Tile16 IDs.",
        )

    status = "OK"
    for f in findings:
        if SEVERITY_RANK[f["severity"]] > SEVERITY_RANK[status]:
            status = f["severity"]
    rule_tag = "+".join(f["rule_id"] for f in findings) if findings else "OK"

    return {
        "source": source,
        "parent_id": f"0x{parent_id:02X}",
        "map_id": f"0x{phys:02X}",
        "map_label": ctx.map_label(phys),
        "phase": phase,
        "x": sx,
        "y": sy,
        "local_x": sx % 32,
        "local_y": sy % 32,
        "raw_x": raw_x,
        "raw_y": raw_y,
        "sprite_id": f"0x{sid:02X}",
        "sprite_name": name,
        "habitat": habitat,
        "tile16": f"0x{tid:03X}",
        "quadrant_types": [f"0x{t:02X}" for t in tts],
        "quadrant_classes": list(qs),
        "walkable_neighbors": walkable_neighbors,
        "status": status,
        "finding_key": f"ground:0x{phys:02X}:p{phase}:{sx},{sy}:0x{sid:02X}:{rule_tag}",
        "findings": findings,
    }


def _load_proposals(proposals_path: Path) -> list[dict[str, Any]]:
    data = json.loads(proposals_path.read_text(encoding="utf-8"))
    if isinstance(data, dict) and "placements" in data:
        rows = data["placements"]
    elif isinstance(data, list):
        rows = data
    else:
        raise ValueError("Proposals JSON must be a list or {\"placements\": [...]}")
    out: list[dict[str, Any]] = []
    for idx, row in enumerate(rows):
        if not isinstance(row, dict):
            raise ValueError(f"Proposal entry {idx} must be an object")
        m_val = row.get("map", row.get("map_id"))
        s_val = row.get("sprite", row.get("sprite_id"))
        if m_val is None or s_val is None or "x" not in row or "y" not in row:
            raise ValueError(f"Proposal entry {idx} requires map, x, y, and sprite")
        map_id = int(str(m_val).replace("$", "0x"), 0)
        sid = int(str(s_val).replace("$", "0x"), 0)
        phase = int(row.get("phase", 1))
        x = int(row["x"])
        y = int(row["y"])
        out.append({"map_id": map_id, "phase": phase, "x": x, "y": y, "sid": sid})
    return out


def audit_placement_ground(
    rom_path: Path,
    *,
    maps_spec: str = "all",
    phases: list[int] | None = None,
    sprite_filter: set[int] | None = None,
    forbid_tile16: set[int] | None = None,
    require_tile16: set[int] | None = None,
    proposals: list[dict[str, Any]] | None = None,
    baseline_keys: set[str] | None = None,
    use_z3ed: bool = True,
    z3ed_bin: Path | None = None,
    root: Path = ROOT,
) -> tuple[dict[str, Any], owg.GrammarContext]:
    """Run deterministic placement ground validation on a ROM (read-only)."""
    phases = phases or [0, 1, 2]
    rom = sic.load_rom_bytes(rom_path)
    rom_sha = hashlib.sha256(rom).hexdigest()
    ctx = owg.GrammarContext(rom, root=root)
    selected = owg.parse_map_spec(maps_spec, ctx.capacity)

    resolved_z3ed = (z3ed_bin or sic.find_z3ed_bin()) if use_z3ed else None
    z3ed_payload = _query_z3ed_placement_audit(resolved_z3ed, rom_path, phases) if resolved_z3ed else None
    backend = "z3ed+native" if z3ed_payload is not None else "native-loader"

    records: list[dict[str, Any]] = []
    seen_parents: set[int] = set()
    for m in sorted(selected):
        par, _sz = ctx.parent_and_size(m)
        if par in seen_parents:
            continue
        seen_parents.add(par)
        _, _, agrid = ctx.area_grid(par)
        for ph in phases:
            for sp in ctx.read_raw_sprites(par, ph):
                sid = sp["sid"]
                if sprite_filter and sid not in sprite_filter:
                    continue
                sx, sy = sp["x"], sp["y"]
                phys = par + (8 if sy >= 32 else 0) + (1 if sx >= 32 else 0)
                if phys not in selected and par not in selected:
                    continue
                rec = evaluate_placement(
                    ctx,
                    parent_id=par,
                    phase=ph,
                    sx=sx,
                    sy=sy,
                    raw_x=sp["raw_x"],
                    raw_y=sp["raw_y"],
                    sid=sid,
                    agrid=agrid,
                    forbid_tile16=forbid_tile16,
                    require_tile16=require_tile16,
                    source="rom",
                )
                records.append(rec)

    if proposals:
        for prop in proposals:
            par, _sz = ctx.parent_and_size(prop["map_id"])
            _, _, agrid = ctx.area_grid(par)
            rec = evaluate_placement(
                ctx,
                parent_id=par,
                phase=prop["phase"],
                sx=prop["x"],
                sy=prop["y"],
                raw_x=prop["x"],
                raw_y=prop["y"],
                sid=prop["sid"],
                agrid=agrid,
                forbid_tile16=forbid_tile16,
                require_tile16=require_tile16,
                source="proposal",
            )
            records.append(rec)

    baseline_set = baseline_keys or set()
    active_errors = 0
    active_warns = 0
    baselined_count = 0
    by_rule: Counter[str] = Counter()
    for rec in records:
        is_baselined = rec["status"] != "OK" and rec["finding_key"] in baseline_set
        rec["baselined"] = is_baselined
        if is_baselined:
            baselined_count += 1
        elif rec["status"] == "ERROR":
            active_errors += 1
        elif rec["status"] == "WARN":
            active_warns += 1
        for f in rec["findings"]:
            by_rule[f["rule_id"]] += 1

    # Also compute day/night (phase 1 vs phase 2) placement count parity per parent map.
    phase_parity: list[dict[str, Any]] = []
    if 1 in phases and 2 in phases:
        p1_by_par: dict[str, Counter[str]] = {}
        p2_by_par: dict[str, Counter[str]] = {}
        for rec in records:
            if rec["source"] != "rom":
                continue
            target = p1_by_par if rec["phase"] == 1 else (p2_by_par if rec["phase"] == 2 else None)
            if target is not None:
                target.setdefault(rec["parent_id"], Counter())[rec["sprite_id"]] += 1
        for par_hex in sorted(set(p1_by_par) | set(p2_by_par)):
            c1 = p1_by_par.get(par_hex, Counter())
            c2 = p2_by_par.get(par_hex, Counter())
            diffs = []
            for sid_hex in sorted(set(c1) | set(c2)):
                if c1[sid_hex] != c2[sid_hex]:
                    diffs.append({"sprite_id": sid_hex, "phase1": c1[sid_hex], "phase2": c2[sid_hex]})
            if diffs:
                phase_parity.append({"parent_id": par_hex, "diffs": diffs})

    report = {
        "tool": TOOL_NAME,
        "schema_version": SCHEMA_VERSION,
        "backend": backend,
        "rom": str(rom_path),
        "rom_sha256": rom_sha,
        "maps_spec": maps_spec,
        "selected_map_count": len(selected),
        "phases": phases,
        "summary": {
            "total_placements": len(records),
            "ok": sum(1 for r in records if r["status"] == "OK"),
            "errors": active_errors,
            "warnings": active_warns,
            "baselined": baselined_count,
            "by_rule": dict(sorted(by_rule.items())),
        },
        "phase_parity_notes": phase_parity,
        "placements": records,
    }
    return report, ctx


def _render_area_images(
    rom_path: Path,
    ctx: owg.GrammarContext,
    parent_ids: list[int],
    *,
    use_z3ed: bool = True,
    z3ed_bin: Path | None = None,
    project_context: Path | None = None,
) -> dict[int, Image.Image]:
    """Render full parent-area RGBA images (512x512, 1024x512, 512x1024, or 1024x1024)."""
    area_images: dict[int, Image.Image] = {}
    unique_parents = sorted(set(parent_ids))
    if not unique_parents:
        return area_images

    # Collect every physical sub-map needed so orb.render_grid_screens renders at native 512px.
    sub_maps: list[int] = []
    parent_members: dict[int, tuple[int, list[int]]] = {}
    for par in unique_parents:
        _, sz = ctx.parent_and_size(par)
        if sz == 1:
            members = [par, par + 1, par + 8, par + 9]
        elif sz == 2:
            members = [par, par + 1]
        elif sz == 3:
            members = [par, par + 8]
        else:
            members = [par]
        parent_members[par] = (sz, members)
        sub_maps.extend(members)

    screens = orb.render_grid_screens(
        rom_path,
        ctx,
        [sub_maps],
        cell_px=512,
        use_z3ed=use_z3ed,
        z3ed_bin=z3ed_bin,
        project_context=project_context,
    )
    for par, (sz, members) in parent_members.items():
        w = 1024 if sz in (1, 2) else 512
        h = 1024 if sz in (1, 3) else 512
        canvas = Image.new("RGBA", (w, h), (18, 20, 26, 255))
        for m in members:
            dx = (m - par) % 8
            dy = (m - par) // 8
            canvas.paste(screens[m], (dx * 512, dy * 512))
        area_images[par] = canvas
    return area_images


def render_contact_sheet(
    rom_path: Path,
    ctx: owg.GrammarContext,
    placements: list[dict[str, Any]],
    out_path: Path,
    *,
    crop_tiles: int = 16,
    scale: int = 1,
    columns: int = 4,
    use_z3ed: bool = True,
    z3ed_bin: Path | None = None,
    project_context: Path | None = None,
) -> Path:
    """Render an annotated contact-sheet PNG of NxN-tile crops around audited sprites."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    font_hdr = orb._load_font(12)
    font_sub = orb._load_font(11)

    crop_native = crop_tiles * 16
    crop_px = crop_native * scale
    hdr_h = 26
    ftr_h = 34
    border = 4
    pad = 10
    card_w = crop_px + border * 2
    card_h = crop_px + hdr_h + ftr_h + border * 2

    if not placements:
        empty = Image.new("RGBA", (540, 96), (20, 24, 32, 255))
        draw = ImageDraw.Draw(empty)
        draw.text((16, 36), "check_placement_ground: 0 placements matched crop scope", fill=(230, 236, 245, 255), font=font_hdr)
        empty.convert("RGB").save(out_path)
        return out_path

    parents = [int(p["parent_id"], 16) for p in placements]
    area_images = _render_area_images(rom_path, ctx, parents, use_z3ed=use_z3ed, z3ed_bin=z3ed_bin, project_context=project_context)

    cols = max(1, min(columns, len(placements)))
    rows = math.ceil(len(placements) / cols)
    title_h = 38
    n_err = sum(1 for p in placements if p["status"] == "ERROR")
    n_warn = sum(1 for p in placements if p["status"] == "WARN")
    n_ok = sum(1 for p in placements if p["status"] == "OK")
    title_text = (
        f"Placement Ground Crops ({crop_tiles}x{crop_tiles} tiles) | "
        f"{len(placements)} shown: {n_err} ERR, {n_warn} WARN, {n_ok} OK"
    )
    if not use_z3ed:
        title_text += " | Diagnostic Python render"
    probe_draw = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
    title_bbox = probe_draw.textbbox((0, 0), title_text, font=font_hdr)
    min_title_w = (title_bbox[2] - title_bbox[0]) + pad * 2 + 8
    sheet_w = max(cols * card_w + (cols + 1) * pad, min_title_w)
    sheet_h = title_h + rows * card_h + (rows + 1) * pad

    sheet = Image.new("RGBA", (sheet_w, sheet_h), (16, 19, 26, 255))
    sdraw = ImageDraw.Draw(sheet)
    sdraw.text(
        (pad, 10),
        title_text,
        fill=(240, 244, 252, 255),
        font=font_hdr,
    )

    half = crop_tiles // 2
    for idx, rec in enumerate(placements):
        col = idx % cols
        row = idx // cols
        cx = pad + col * (card_w + pad)
        cy = title_h + pad + row * (card_h + pad)

        par = int(rec["parent_id"], 16)
        area_im = area_images.get(par)
        sx, sy = int(rec["x"]), int(rec["y"])

        crop = Image.new("RGBA", (crop_native, crop_native), (28, 30, 38, 255))
        if area_im is not None:
            aw, ah = area_im.size
            # Center the crop around (sx, sy) Tile16, clamping cleanly at edges.
            left_tile = sx - half
            top_tile = sy - half
            src_x0 = left_tile * 16
            src_y0 = top_tile * 16
            # Compute intersection with area_im
            ix0 = max(0, src_x0)
            iy0 = max(0, src_y0)
            ix1 = min(aw, src_x0 + crop_native)
            iy1 = min(ah, src_y0 + crop_native)
            if ix1 > ix0 and iy1 > iy0:
                patch = area_im.crop((ix0, iy0, ix1, iy1))
                crop.paste(patch, (ix0 - src_x0, iy0 - src_y0))

        # Overlay 4-quadrant collision tint on the center sprite tile16 cell.
        tx_px = half * 16
        ty_px = half * 16
        q_classes = rec.get("quadrant_classes", [])
        if len(q_classes) == 4:
            overlay = Image.new("RGBA", crop.size, (0, 0, 0, 0))
            odraw = ImageDraw.Draw(overlay)
            q_offsets = ((0, 0), (8, 0), (0, 8), (8, 8))
            for (qx, qy), qcls in zip(q_offsets, q_classes):
                rgba = QUADRANT_COLORS_RGBA.get(qcls, (220, 220, 220, 120))
                odraw.rectangle(
                    [tx_px + qx, ty_px + qy, tx_px + qx + 7, ty_px + qy + 7],
                    fill=rgba,
                )
            crop = Image.alpha_composite(crop, overlay)

        if scale != 1:
            crop = crop.resize((crop_px, crop_px), Image.Resampling.NEAREST)

        # Draw crisp crosshair and center Tile16 frame on scaled crop.
        cdraw = ImageDraw.Draw(crop)
        bx0 = half * 16 * scale
        by0 = half * 16 * scale
        bx1 = bx0 + 16 * scale - 1
        by1 = by0 + 16 * scale - 1
        status = rec["status"]
        bcol = STATUS_BORDER_RGB.get(status, (220, 220, 220))
        # Subtle crosshair lines outside the tile box
        mid_x = (bx0 + bx1) // 2
        mid_y = (by0 + by1) // 2
        cdraw.line([(mid_x, 0), (mid_x, max(0, by0 - 3))], fill=(*bcol, 160), width=1)
        cdraw.line([(mid_x, min(crop_px - 1, by1 + 3)), (mid_x, crop_px - 1)], fill=(*bcol, 160), width=1)
        cdraw.line([(0, mid_y), (max(0, bx0 - 3), mid_y)], fill=(*bcol, 160), width=1)
        cdraw.line([(min(crop_px - 1, bx1 + 3), mid_y), (crop_px - 1, mid_y)], fill=(*bcol, 160), width=1)
        # Double-stroked tile box for maximum legibility over bright or dark grass
        cdraw.rectangle([bx0 - 1, by0 - 1, bx1 + 1, by1 + 1], outline=(0, 0, 0, 240), width=1)
        cdraw.rectangle([bx0, by0, bx1, by1], outline=(*bcol, 255), width=2)

        # Assemble card
        card = Image.new("RGBA", (card_w, card_h), (24, 28, 38, 255))
        card_draw = ImageDraw.Draw(card)
        card_draw.rectangle([0, 0, card_w - 1, card_h - 1], outline=(*bcol, 255), width=border)
        short_name = rec["sprite_name"].removeprefix("Sprite_")
        hdr_prefix = f"{rec['map_id']} p{rec['phase']} ({sx},{sy}) {rec['sprite_id']} "
        hdr_text = hdr_prefix + short_name
        max_text_w = card_w - border * 2 - 10
        while len(hdr_text) > len(hdr_prefix) + 1:
            tb = card_draw.textbbox((0, 0), hdr_text, font=font_hdr)
            if (tb[2] - tb[0]) <= max_text_w:
                break
            hdr_text = hdr_text[:-2] + "…"
        card_draw.rectangle([border, border, card_w - border - 1, border + hdr_h - 1], fill=(20, 24, 34, 255))
        card_draw.text((border + 5, border + 6), hdr_text, fill=(244, 246, 252, 255), font=font_hdr)
        card.paste(crop, (border, border + hdr_h))

        ftr_y = border + hdr_h + crop_px
        card_draw.rectangle([border, ftr_y, card_w - border - 1, card_h - border - 1], fill=(18, 22, 30, 255))
        rules = ",".join(f["rule_id"].replace("GROUND-", "") for f in rec["findings"]) or "OK"
        tid_str = rec["tile16"] or "OOB"
        q_abbr = "/".join(c[:3] for c in q_classes) if q_classes else "oob"
        card_draw.text((border + 5, ftr_y + 3), f"{status}: {rules[:28]}", fill=(*bcol, 255), font=font_sub)
        card_draw.text((border + 5, ftr_y + 17), f"t16={tid_str} [{q_abbr}]", fill=(196, 206, 222, 255), font=font_sub)

        sheet.paste(card, (cx, cy))

    sheet.convert("RGB").save(out_path)
    return out_path


def format_markdown_report(report: dict[str, Any]) -> str:
    s = report["summary"]
    lines = [
        f"# Overworld Sprite Placement Ground Report (`{report['maps_spec']}`)",
        "",
        f"- **ROM:** `{report['rom']}` (`{report['rom_sha256'][:12]}`)",
        f"- **Backend:** `{report['backend']}` | **Phases:** `{report['phases']}` | **Maps:** `{report['selected_map_count']}`",
        f"- **Placements:** `{s['total_placements']}` total (`{s['ok']}` OK, `{s['errors']}` ERROR, `{s['warnings']}` WARN, `{s['baselined']}` baselined)",
        "",
    ]
    flagged = [r for r in report["placements"] if r["status"] != "OK"]
    if not flagged:
        lines.append("All audited sprite placements sit on valid terrain.")
    else:
        lines.extend([
            "| Status | Map | Phase | Pos | Sprite | Habitat | Tile16 | Quadrants | Rules |",
            "|---|---|---|---|---|---|---|---|---|",
        ])
        for r in flagged:
            rules = ", ".join(f["rule_id"] for f in r["findings"])
            qs = "/".join(r["quadrant_classes"]) if r["quadrant_classes"] else "OOB"
            tag = f"{r['status']} (base)" if r.get("baselined") else r["status"]
            lines.append(
                f"| {tag} | `{r['map_id']}` ({r['map_label']}) | p{r['phase']} | "
                f"`({r['x']},{r['y']})` | `{r['sprite_id']}` {r['sprite_name']} | "
                f"{r['habitat']} | `{r['tile16'] or 'OOB'}` | `{qs}` | `{rules}` |"
            )
    if report.get("phase_parity_notes"):
        lines.extend(["", "## Day/Night Phase Parity Notes (p1 vs p2)", ""])
        for item in report["phase_parity_notes"]:
            diff_str = ", ".join(f"{d['sprite_id']} (p1={d['phase1']}, p2={d['phase2']})" for d in item["diffs"])
            lines.append(f"- Parent `{item['parent_id']}`: {diff_str}")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rom", type=Path, required=True, help="Target ROM path (read-only)")
    parser.add_argument("--maps", default="all", help="Map filter: all, kalyxo, abyss, special, region preset, or hex IDs/ranges")
    parser.add_argument("--phases", default="0,1,2", help="Comma-separated phases to audit (default: 0,1,2)")
    parser.add_argument("--sprites", default=None, help="Optional comma-separated hex sprite IDs to filter")
    parser.add_argument("--forbid-tile16", default=None, help="Optional comma-separated Tile16 IDs rejected for placements")
    parser.add_argument("--require-tile16", default=None, help="Optional comma-separated Tile16 IDs required for placements")
    parser.add_argument("--proposals", type=Path, default=None, help="Optional JSON file of candidate placements to preflight")
    parser.add_argument("--baseline", type=Path, default=None, help="Optional baseline JSON of accepted finding keys")
    parser.add_argument("--write-baseline", type=Path, default=None, help="Write current non-OK finding keys to a baseline JSON")
    parser.add_argument("--contact-sheet", type=Path, default=None, help="Output path for annotated 16x16-tile crop contact-sheet PNG")
    parser.add_argument("--crop-scope", choices=("flagged", "all"), default="flagged", help="Which placements to include in contact-sheet (default: flagged)")
    parser.add_argument("--crop-tiles", type=int, default=16, help="Neighborhood crop width/height in Tile16 units (default: 16)")
    parser.add_argument("--scale", type=int, default=1, help="Integer nearest-neighbor zoom factor for crops (default: 1)")
    parser.add_argument("--columns", type=int, default=4, help="Contact-sheet grid columns (default: 4)")
    parser.add_argument("--out-json", type=Path, default=None, help="Write full structured JSON report")
    parser.add_argument("--out-md", type=Path, default=None, help="Write Markdown report")
    parser.add_argument("--fail-on", choices=("error", "warn", "none"), default="error", help="Exit 1 when active findings meet threshold (default: error)")
    parser.add_argument("--z3ed", type=Path, default=None, help="Explicit z3ed binary path")
    parser.add_argument("--project-context", type=Path, help="Descriptor matched to a scratch Oracle ROM")
    parser.add_argument("--no-z3ed", action="store_true", help="Use the diagnostic Python renderer")
    parser.add_argument("--json", action="store_true", dest="print_json", help="Print JSON report to stdout")
    args = parser.parse_args(argv)

    phases = parse_phases(args.phases)
    sprite_filter = parse_hex_set(args.sprites) or None
    forbid_t16 = parse_hex_set(args.forbid_tile16) or None
    require_t16 = parse_hex_set(args.require_tile16) or None
    proposals = _load_proposals(args.proposals) if args.proposals else None

    baseline_keys: set[str] = set()
    if args.baseline and args.baseline.is_file():
        bdata = json.loads(args.baseline.read_text(encoding="utf-8"))
        baseline_keys = set(bdata.get("finding_keys", []))

    report, ctx = audit_placement_ground(
        args.rom,
        maps_spec=args.maps,
        phases=phases,
        sprite_filter=sprite_filter,
        forbid_tile16=forbid_t16,
        require_tile16=require_t16,
        proposals=proposals,
        baseline_keys=baseline_keys,
        use_z3ed=not args.no_z3ed,
        z3ed_bin=args.z3ed,
    )

    if args.write_baseline:
        args.write_baseline.parent.mkdir(parents=True, exist_ok=True)
        keys = sorted({r["finding_key"] for r in report["placements"] if r["status"] != "OK"})
        args.write_baseline.write_text(
            json.dumps({"tool": TOOL_NAME, "schema_version": SCHEMA_VERSION, "finding_keys": keys}, indent=2) + "\n",
            encoding="utf-8",
        )

    if args.contact_sheet:
        if args.crop_scope == "all":
            crop_rows = report["placements"]
        else:
            crop_rows = [r for r in report["placements"] if r["status"] != "OK" and not r.get("baselined")]
        render_contact_sheet(
            args.rom,
            ctx,
            crop_rows,
            args.contact_sheet,
            crop_tiles=args.crop_tiles,
            scale=args.scale,
            columns=args.columns,
            use_z3ed=not args.no_z3ed,
            z3ed_bin=args.z3ed,
            project_context=args.project_context,
        )
        report["contact_sheet"] = str(args.contact_sheet)

    if args.out_json:
        args.out_json.parent.mkdir(parents=True, exist_ok=True)
        args.out_json.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    if args.out_md:
        args.out_md.parent.mkdir(parents=True, exist_ok=True)
        args.out_md.write_text(format_markdown_report(report), encoding="utf-8")

    s = report["summary"]
    if args.print_json:
        print(json.dumps(report, indent=2))
    else:
        print(
            f"[{'!' if s['errors'] else '+'}] {TOOL_NAME} ({report['backend']}): "
            f"{s['total_placements']} placements across {report['selected_map_count']} map(s) "
            f"-> {s['ok']} OK, {s['errors']} ERROR, {s['warnings']} WARN ({s['baselined']} baselined)"
        )
        for rec in report["placements"]:
            if rec["status"] == "OK" or rec.get("baselined"):
                continue
            rules = ", ".join(f["rule_id"] for f in rec["findings"])
            print(
                f"  [{rec['status']}] {rec['map_id']} p{rec['phase']} ({rec['x']},{rec['y']}) "
                f"{rec['sprite_id']} {rec['sprite_name']} tid={rec['tile16'] or 'OOB'} "
                f"quads={rec['quadrant_classes']} :: {rules}"
            )
        if args.contact_sheet:
            print(f"[i] Contact sheet written: {args.contact_sheet}")

    if args.fail_on == "error" and s["errors"] > 0:
        return 1
    if args.fail_on == "warn" and (s["errors"] > 0 or s["warnings"] > 0):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

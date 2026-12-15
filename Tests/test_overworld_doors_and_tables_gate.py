#!/usr/bin/env python3
"""Permanent CI Gate: Overworld Doors/Tables & Core NMI Module-Gating Invariants.

Read-only regression suite covering two systemic failure classes:
  1. Overworld Doors & Entrance Tables:
     - Audits EVERY entrance in Wayward Village ($23, $24, $2B, $2C) and key
       Kalyxo / Eon Abyss / Special Overworld towns against actual ROM Tile16
       definitions, Tile8 OverworldTileTypes ($0E9459 + area-scoped tables),
       Overworld_EntranceScreens/TileIndex/Entrance_ID ($1B:B96F + $5E:8000),
       and live ASM door tables (Overworld/entrances.asm & door_pattern_lookup.asm).
     - Flags (a) registered entrances that fail to trigger via Overworld_UseEntrance
       or have blocked approach ground, and (b) visual house door pairs missing
       a registered entrance.
  2. Core NMI / DMA / CGRAM Module-Gating Invariants:
     - Audits Core/nmi_uploads.asm (MidframeGuards_NmiDispatch), Core/nmi_arbiter.asm,
       Core/Cutscene/, Items/, Masks/, and Sprites/ Bank $00 NMI/DMA/CGRAM hooks
       ($008000..$009200 and the $008A0C LinkDmaPrefix chain).
     - Flags custom NMI DMA/CGRAM hooks that can fire during Boot / Title /
       File Select / File Load ($10 in $00..$05) without an explicit $10 gate.

Usage:
  # Run as strict unittest CI gate (set OOS_DOOR_GATE_ROM to target a ROM):
  python3 -m unittest Tests/test_overworld_doors_and_tables_gate.py -v

  # Run read-only structured audit report:
  python3 Tests/test_overworld_doors_and_tables_gate.py --report \\
      --rom /path/to/oos168x.sfc [--json]
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import struct
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Scripts" / "Build"))

import check_overworld_seams as cos  # noqa: E402

DEFAULT_ROM_CANDIDATES = (
    ROOT.parent.parent / "oracle-of-secrets-scratch" / "b102-preview-1214" / "oos168x.sfc",
    ROOT / "Roms" / "oos168x.sfc",
)

# Vanilla / ZSOW Entrance Table Addresses (SNES LoROM)
SNES_ENT_SCREENS = 0x1BB96F
SNES_ENT_TILEPOS = 0x1BBA71
SNES_ENT_ID = 0x1BBB73
VANILLA_ENT_COUNT = 129

# Oracle Expanded Entrance Table (Bank $5E)
SNES_EXP_SCREENS = 0x5E8000
SNES_EXP_TILEPOS = 0x5E8100
SNES_EXP_ID = 0x5E8200
EXPANDED_ENT_COUNT = 128

# Vanilla OverworldTileTypes table (512 bytes)
SNES_OVERWORLD_TILE_TYPES = 0x0E9459

WAYWARD_PARENT = 0x23
WAYWARD_SCREENS = (0x23, 0x24, 0x2B, 0x2C)

# Key Kalyxo, Eon Abyss, and Special Overworld towns/hubs/villages
KEY_TOWN_PARENTS = frozenset({
    0x00,  # Ranch / Ocarina Girl / Chicken House
    0x06,  # Glacia Estate Citadel
    0x0A,  # West Hotel
    0x0B,  # Kalyxo Castle
    0x0D,  # Witch Shop / Mountain Caves
    0x0E,  # Graveyard Church / Cave of Secrets
    0x0F,  # Graveyard
    0x18,  # Toadstool Woods / Mushroom / Old Woman / Archery / Root Nexus
    0x1E,  # Zora Domain / Temple
    0x22,  # Smith's House / Potion Shop
    0x23,  # Wayward Village ($23/$24/$2B/$2C)
    0x2D,  # Happy Mask Salesman Shop
    0x30,  # Kalyxo Docks
    0x32,  # Link's House / Beach Cave
    0x36,  # Goron Mines / Red Rock ($36/$37/$3E/$3F)
    0x38,  # Dragon Ship
    0x40,  # Eon Abyss Master Sword Cave
    0x43,  # Eon Abyss Lava Cave
    0x4B,  # Eon Abyss Fortress approach
    0x50,  # Eon Abyss Shrine of Courage approach
    0x5E,  # Fortress of Secrets
    0x63,  # Eon Abyss Windmill / Shrine of Wisdom
    0x70,  # Eon Abyss South Caves
    0x80,  # Old Maku Tree Grove
    0x83,  # Royal Garrison ($83/$8B)
    0x84,  # Sky Islands / Loomi Temple / Wind Tribe Tower
    0x87,  # Sky D8 Gate
    0x90,  # Sea Zora Temple Gate
    0x91,  # Shrine of Wisdom
    0xA0,  # Lyra Fishing Village ($A0/$A1)
    0xA6,  # Shrine of Courage
    0xAB,  # Lyra Chest Hut
    0xAD,  # Lyra Ship Captain's Cabin
    0xB0,  # Shrine of Power / Goron Special OW ($B0/$B1/$B8/$B9)
    0xB3,  # Crescent Island ($B3/$B4/$BB/$BC)
})

# Walkable / traversable OverworldTileTypes bytes for door threshold/approach
WALKABLE_TILE_TYPES = frozenset({
    0x00, 0x02, 0x08, 0x09, 0x0A, 0x0B, 0x0C, 0x0D,
    0x20, 0x22, 0x40, 0x42, 0x43, 0x44, 0x46, 0x48,
    0x49, 0x4A, 0x4B, 0x52, 0x53, 0x54, 0x55, 0x56, 0x57, 0x58,
})

# Pushable tombstone / reveal-object entrances whose visual tile is intentionally solid until moved
KNOWN_REVEAL_ENTRANCES = frozenset({
    (0x0F, 0x0518),  # Graveyard Hidden Grave (pushable tombstone 0x038C/0x038D -> Ent $5B)
})

# Pre-existing non-Wayward orphan visual doors tracked out of Wave 13 scope so CI
# stays green on Wave 13 while still failing immediately on ANY new orphan door
# anywhere on $00..$BF (Wayward $23/$24/$2B/$2C is NEVER allowlisted).
KNOWN_PREEXISTING_NON_WAYWARD_ORPHAN_DOORS = frozenset({
    # Crescent Island ($B3) decorative/unwired visual door (pre-existing on b102; out of Wave 13 scope)
    (0xB3, 30, 47, 0x00FB, 0x00FC),
})


def lorom_pc(snes: int) -> int:
    return ((snes >> 16) & 0x7F) * 0x8000 + (snes & 0x7FFF)


def resolve_rom_path() -> Path | None:
    env = os.environ.get("OOS_DOOR_GATE_ROM", "").strip()
    if env:
        p = Path(env)
        return p if p.exists() else None
    for cand in DEFAULT_ROM_CANDIDATES:
        if cand.exists():
            return cand
    return None


def _parse_dw_words(text: str, start_label: str, end_label: str) -> list[int]:
    m = re.search(
        rf"^{re.escape(start_label)}:\s*(.*?)^{re.escape(end_label)}:",
        text,
        re.M | re.S,
    )
    if not m:
        raise ValueError(f"Could not locate table {start_label}..{end_label}")
    words: list[int] = []
    for line in m.group(1).splitlines():
        code = line.split(";", 1)[0].strip()
        if not code.lower().startswith("dw "):
            continue
        for tok in code[3:].split(","):
            tok = tok.strip()
            if tok.startswith("$"):
                words.append(int(tok[1:], 16))
            elif tok.startswith("0x"):
                words.append(int(tok, 16))
            elif tok:
                words.append(int(tok))
    return words


def load_asm_door_tables(root: Path = ROOT) -> dict[str, object]:
    """Parse live ASM door tables directly from Overworld/entrances.asm & door_pattern_lookup.asm."""
    ent_asm = (root / "Overworld" / "entrances.asm").read_text(encoding="utf-8", errors="ignore")
    dpl_asm = (root / "Overworld" / "door_pattern_lookup.asm").read_text(encoding="utf-8", errors="ignore")

    valid_low = _parse_dw_words(ent_asm, "ValidDoorTypesExpanded_low", "ValidDoorTypesExpanded_high")
    valid_high = _parse_dw_words(ent_asm, "ValidDoorTypesExpanded_high", "ValidDoorTypesExpanded_end")
    assert len(valid_low) == len(valid_high), "ValidDoorTypesExpanded low/high length mismatch"
    valid_pairs = set(zip(valid_low, valid_high))

    style_words = _parse_dw_words(dpl_asm, "OverworldDoorStyles", "OverworldDoorStyles_end")
    assert len(style_words) % 4 == 0, "OverworldDoorStyles must be 4-word tuples"
    door_styles: dict[tuple[int, int], tuple[int, int]] = {}
    for i in range(0, len(style_words), 4):
        door_styles[(style_words[i], style_words[i + 1])] = (style_words[i + 2], style_words[i + 3])

    r7_words = _parse_dw_words(ent_asm, "Wayward_OpenDoorPairs", "Wayward_OpenDoorPairs_end")
    assert len(r7_words) % 2 == 0, "Wayward_OpenDoorPairs must be 2-word pairs"
    wayward_open_pairs = {(r7_words[i], r7_words[i + 1]) for i in range(0, len(r7_words), 2)}

    # Parse hardcoded Wayward_CheckSickBoyDoor target cells
    sickboy_m = re.search(r"^Wayward_CheckSickBoyDoor:\s*\{(.*?)\}", dpl_asm, re.M | re.S)
    sickboy_cells: set[int] = set()
    if sickboy_m:
        for cm in re.finditer(r"CPY\.w\s+#\$([0-9A-Fa-f]{4})", sickboy_m.group(1)):
            sickboy_cells.add(int(cm.group(1), 16))

    return {
        "valid_pairs": valid_pairs,
        "door_styles": door_styles,
        "wayward_open_pairs": wayward_open_pairs,
        "sickboy_cells": sickboy_cells,
    }


def read_all_entrances(rom: bytes) -> list[dict[str, int | str]]:
    """Read all active vanilla ($1B:B96F) and expanded ($5E:8000) overworld entrances."""
    ents: list[dict[str, int | str]] = []
    for kind, s_snes, p_snes, e_snes, count in (
        ("vanilla", SNES_ENT_SCREENS, SNES_ENT_TILEPOS, SNES_ENT_ID, VANILLA_ENT_COUNT),
        ("expanded", SNES_EXP_SCREENS, SNES_EXP_TILEPOS, SNES_EXP_ID, EXPANDED_ENT_COUNT),
    ):
        s_pc, p_pc, e_pc = lorom_pc(s_snes), lorom_pc(p_snes), lorom_pc(e_snes)
        for idx in range(count):
            scr = struct.unpack_from("<H", rom, s_pc + idx * 2)[0]
            tpos = struct.unpack_from("<H", rom, p_pc + idx * 2)[0]
            eid = rom[e_pc + idx]
            if scr >= 0xC0 or tpos == 0xFFFF:
                continue
            cell = tpos >> 1
            ents.append({
                "kind": kind,
                "index": idx,
                "screen": scr,
                "tpos": tpos,
                "tx": cell & 63,
                "ty": cell >> 6,
                "entrance_id": eid,
            })
    return ents


def _area_tile16(ctx: cos.OverworldContext, parent: int, tx: int, ty: int) -> tuple[int, int]:
    phys = parent + (1 if tx >= 32 else 0) + (8 if ty >= 32 else 0)
    return phys, ctx.screen_grid(phys)[ty & 31][tx & 31]


def audit_overworld_doors(rom: bytes, root: Path = ROOT) -> dict[str, object]:
    """Audit Wayward Village + key Kalyxo/Eon Abyss/Special OW doors and all orphan visual doors."""
    ctx = cos.OverworldContext(rom, root)
    tables = load_asm_door_tables(root)
    valid_pairs: set[tuple[int, int]] = tables["valid_pairs"]  # type: ignore[assignment]
    door_styles: dict[tuple[int, int], tuple[int, int]] = tables["door_styles"]  # type: ignore[assignment]
    wayward_open_pairs: set[tuple[int, int]] = tables["wayward_open_pairs"]  # type: ignore[assignment]
    sickboy_cells: set[int] = tables["sickboy_cells"]  # type: ignore[assignment]

    all_ents = read_all_entrances(rom)
    ent_by_parent: dict[int, set[tuple[int, int]]] = {}
    for e in all_ents:
        ent_by_parent.setdefault(int(e["screen"]), set()).add((int(e["tx"]), int(e["ty"])))

    wayward_defects: list[dict[str, object]] = []
    town_defects: list[dict[str, object]] = []
    blocked_approaches: list[dict[str, object]] = []
    orphan_visual_doors: list[dict[str, object]] = []
    known_preexisting_orphan_doors: list[dict[str, object]] = []

    for e in all_ents:
        scr = int(e["screen"])
        tpos = int(e["tpos"])
        tx, ty = int(e["tx"]), int(e["ty"])
        eid = int(e["entrance_id"])
        if scr not in KEY_TOWN_PARENTS:
            continue

        _, sz = ctx.parent_and_size(scr)
        w_max = 64 if sz in (1, 2) else 32
        h_max = 64 if sz in (1, 3) else 32

        if tx >= w_max or ty >= h_max:
            rec = {
                "issue": "entrance_oob",
                "screen": f"0x{scr:02X}",
                "entrance_id": f"0x{eid:02X}",
                "tpos": f"0x{tpos:04X}",
                "xy": [tx, ty],
                "detail": f"Coordinates ({tx},{ty}) exceed area size {w_max}x{h_max}",
            }
            town_defects.append(rec)
            if scr == WAYWARD_PARENT:
                wayward_defects.append(rec)
            continue

        if (scr, tpos) in KNOWN_REVEAL_ENTRANCES:
            continue

        phys_c, t_c = _area_tile16(ctx, scr, tx, ty)
        phys_r, t_r = _area_tile16(ctx, scr, min(tx + 1, w_max - 1), ty)
        phys_r2, t_r2 = _area_tile16(ctx, scr, min(tx + 2, w_max - 1), ty)
        phys_s, t_s = _area_tile16(ctx, scr, tx, min(ty + 1, h_max - 1))
        phys_sr, t_sr = _area_tile16(ctx, scr, min(tx + 1, w_max - 1), min(ty + 1, h_max - 1))

        w_c = ctx.tile16_words(phys_c, t_c)
        w_r = ctx.tile16_words(phys_r, t_r)
        w_r2 = ctx.tile16_words(phys_r2, t_r2)
        w_s = ctx.tile16_words(phys_s, t_s)
        pair_r = (w_r[2] & 0x1FF, w_r[3] & 0x1FF)
        pair_r2 = (w_r2[2] & 0x1FF, w_r2[3] & 0x1FF)

        opens_to = door_styles.get((t_s, t_sr))
        s_pair_after = opens_to if opens_to is not None else (t_s, t_sr)

        # Simulate Overworld_UseEntrance exact matching paths
        match_valid = pair_r in valid_pairs
        match_wayward_r7 = scr == WAYWARD_PARENT and s_pair_after in wayward_open_pairs
        match_wayward_sickboy = (
            scr == WAYWARD_PARENT
            and tpos in sickboy_cells
            and s_pair_after == (0x03F6, 0x05F5)
        )
        match_wayward_bar_back = scr == WAYWARD_PARENT and tpos == 0x11DA
        # Animated castle doors ($0149/$0169 on cell or on row directly below arch)
        match_castle_door = (
            (w_c[1] & 0x41FF) in (0x0149, 0x0169)
            or (w_r[0] & 0x41FF) in (0x4149, 0x4169)
            or (w_s[1] & 0x41FF) in (0x0149, 0x0169)
        )
        match_plain_on_cell = (w_c[1] & 0x41FF) == 0x00E9 and (t_c, t_r) in door_styles
        # Explicit area handlers in Overworld/entrances.asm & sea_zora_region_doors.asm
        match_crenel = scr == 0x36 and t_c in (0x04F6, 0x0BD8, 0x0FF3)
        match_glacia = scr == 0x06 and tpos == 0x0714 and pair_r == (0x00FE, 0x00C1)
        match_root = scr == 0x18 and tpos == 0x10BC and (t_c, t_r) == (0x0246, 0x0247)
        match_sw80 = scr == 0x80 and tpos == 0x058E and pair_r == (0x014B, 0x015A)
        match_dw70 = scr == 0x70 and pair_r == (0x0154, 0x0155)
        match_sea_zora_and_garrison = scr in (0x83, 0x90, 0x91, 0xA0, 0xAD)
        match_sky = scr in (0x84, 0x87)
        match_windmill = scr == 0x63 and tpos in (0x035C, 0x035E, 0x0360, 0x0362)
        match_courage = scr == 0xA6 and tpos in (0x036A, 0x036C, 0x046C)
        # Shrine of Power ($B0) mid temple ($0AAA): centering at $0AAC hits Y+2=$0FD3 ($00EA/$00E9)
        match_power_mid = scr == 0xB0 and tpos == 0x0AAA and pair_r2 == (0x00EA, 0x00E9)

        triggered = any((
            match_valid,
            match_wayward_r7,
            match_wayward_sickboy,
            match_wayward_bar_back,
            match_castle_door,
            match_plain_on_cell,
            match_crenel,
            match_glacia,
            match_root,
            match_sw80,
            match_dw70,
            match_sea_zora_and_garrison,
            match_sky,
            match_windmill,
            match_courage,
            match_power_mid,
        ))

        if not triggered:
            detail = (
                f"arch=(0x{t_c:04X},0x{t_r:04X}) R_bot=(0x{pair_r[0]:04X},0x{pair_r[1]:04X}) "
                f"not in ValidDoorTypesExpanded; below=(0x{t_s:04X},0x{t_sr:04X}) -> "
                f"open={tuple(f'0x{x:04X}' for x in opens_to) if opens_to else None} "
                f"(missing from Wayward_OpenDoorPairs)"
                if scr == WAYWARD_PARENT and opens_to is not None
                else f"arch=(0x{t_c:04X},0x{t_r:04X}) R_bot=(0x{pair_r[0]:04X},0x{pair_r[1]:04X}) "
                     f"below=(0x{t_s:04X},0x{t_sr:04X}) fails Overworld_UseEntrance"
            )
            rec = {
                "issue": "entrance_unenterable",
                "kind": e["kind"],
                "index": e["index"],
                "screen": f"0x{scr:02X}",
                "entrance_id": f"0x{eid:02X}",
                "tpos": f"0x{tpos:04X}",
                "xy": [tx, ty],
                "detail": detail,
            }
            town_defects.append(rec)
            if scr == WAYWARD_PARENT:
                wayward_defects.append(rec)

        # Approach ground walkability check (OverworldTileTypes)
        if ty + 2 < h_max and ty >= 1:
            is_two_row_door = (t_s, t_sr) in door_styles or (t_s, t_sr) in wayward_open_pairs or (t_s, t_sr) == (0x03F6, 0x05F5)
            dy_app = -1 if match_wayward_bar_back else (2 if is_two_row_door else 1)
            phys_a, t_a = _area_tile16(ctx, scr, tx, ty + dy_app)
            tt_a = ctx.tile16_quadrant_types(phys_a, t_a)
            if not any(t in WALKABLE_TILE_TYPES for t in tt_a):
                rec = {
                    "issue": "blocked_approach",
                    "screen": f"0x{scr:02X}",
                    "entrance_id": f"0x{eid:02X}",
                    "tpos": f"0x{tpos:04X}",
                    "xy": [tx, ty],
                    "approach_xy": [tx, ty + dy_app],
                    "approach_tile16": f"0x{t_a:04X}",
                    "approach_tile_types": [f"0x{t:02X}" for t in tt_a],
                }
                blocked_approaches.append(rec)
                if scr == WAYWARD_PARENT:
                    wayward_defects.append(rec)

    # Scan ALL 192 maps for visual closed/open door pairs (OverworldDoorStyles) missing an entrance
    all_door_pairs = set(door_styles.keys()) | set(door_styles.values()) | wayward_open_pairs
    seen_parents: set[int] = set()
    for m in range(0xC0):
        parent, sz = ctx.parent_and_size(m)
        if parent in seen_parents:
            continue
        seen_parents.add(parent)
        w_max = 64 if sz in (1, 2) else 32
        h_max = 64 if sz in (1, 3) else 32
        grid: dict[tuple[int, int], int] = {}
        for sy in ((0, 1) if h_max == 64 else (0,)):
            for sx in ((0, 1) if w_max == 64 else (0,)):
                g = ctx.screen_grid(parent + sx + sy * 8)
                for y in range(32):
                    for x in range(32):
                        grid[(sx * 32 + x, sy * 32 + y)] = g[y][x]
        ents = ent_by_parent.get(parent, set())
        for y in range(h_max):
            for x in range(w_max - 1):
                pair = (grid[(x, y)], grid[(x + 1, y)])
                if pair in all_door_pairs:
                    if (x, y) not in ents and (x, y - 1) not in ents:
                        rec = {
                            "issue": "orphan_visual_door",
                            "parent": f"0x{parent:02X}",
                            "xy": [x, y],
                            "door_pair": [f"0x{pair[0]:04X}", f"0x{pair[1]:04X}"],
                            "detail": "Visual door pair has no registered entrance at (x,y) or (x,y-1)",
                        }
                        if (
                            parent != WAYWARD_PARENT
                            and (parent, x, y, pair[0], pair[1]) in KNOWN_PREEXISTING_NON_WAYWARD_ORPHAN_DOORS
                        ):
                            known_preexisting_orphan_doors.append(rec)
                        else:
                            orphan_visual_doors.append(rec)
                            if parent == WAYWARD_PARENT:
                                wayward_defects.append(rec)

    return {
        "entrances_audited": sum(1 for e in all_ents if int(e["screen"]) in KEY_TOWN_PARENTS),
        "wayward_entrances_audited": sum(1 for e in all_ents if int(e["screen"]) == WAYWARD_PARENT),
        "wayward_defects": wayward_defects,
        "town_defects": town_defects,
        "blocked_approaches": blocked_approaches,
        "orphan_visual_doors": orphan_visual_doors,
        "known_preexisting_orphan_doors": known_preexisting_orphan_doors,
    }


def _extract_routine_body(path: Path, label: str, max_lines: int = 80) -> tuple[int, str]:
    lines = path.read_text(encoding="utf-8", errors="ignore").splitlines()
    for idx, line in enumerate(lines):
        if re.match(rf"^\s*{re.escape(label)}:\s*(?:;.*)?$", line):
            body_lines: list[str] = []
            depth = 0
            for j in range(idx, min(len(lines), idx + max_lines)):
                l = lines[j]
                body_lines.append(l)
                code = l.split(";", 1)[0]
                depth += code.count("{") - code.count("}")
                if j > idx and depth <= 0 and (
                    "}" in code or re.match(r"^\s*(?:RTL|RTS)\b", code, re.I)
                ):
                    break
            return idx + 1, "\n".join(body_lines)
    raise ValueError(f"Label {label} not found in {path}")


def _strip_asm_comments(text: str) -> str:
    return "\n".join(line.split(";", 1)[0] for line in text.splitlines())


def _has_mod10_gate(code: str) -> bool:
    """True if ASM routine explicitly reads GameMode ($10 / $7E0010) before DMA/VRAM/CGRAM work."""
    return bool(re.search(r"\bLDA(?:\.b|\.l|\.w)?\s+\$(?:7E00)?10\b", code, re.I))


def _calls_helper_with_mod10_gate(code: str, root: Path) -> bool:
    """True if routine calls a named context guard (e.g. *_IsActive) that checks $10."""
    for helper in re.findall(r"\bJS[LR]\s+([A-Za-z_][A-Za-z0-9_]*)", code):
        if helper.endswith(("IsActive", "ContextEligible")):
            # Locate helper definition
            for p in root.rglob("*.asm"):
                if any(part in (".git", ".cache", "Generated") for part in p.parts):
                    continue
                txt = p.read_text(encoding="utf-8", errors="ignore")
                if re.search(rf"^\s*{re.escape(helper)}:", txt, re.M):
                    _, hbody = _extract_routine_body(p, helper, max_lines=60)
                    hcode = _strip_asm_comments(hbody)
                    if _has_mod10_gate(hcode) or _calls_helper_with_mod10_gate(hcode, root):
                        return True
    return False


def _horse_link_dma_short_circuits_boot(root: Path) -> bool:
    """True if Horse_LinkDmaPrefix (the sole $008A0C hook) short-circuits $10 < $06 -> $008A12
    before chaining to KORL/FeatherFlip/RocsCape/TapRoll/Mermaid/Goron."""
    horse_form = (root / "Masks" / "horse_form.asm").read_text(encoding="utf-8", errors="ignore")
    if not re.search(r"^\s*org\s+\$008A0C\b", horse_form, re.M | re.I):
        return False
    _, body = _extract_routine_body(root / "Masks" / "horse_sparse_runtime.asm", "Horse_LinkDmaPrefix", max_lines=80)
    code = _strip_asm_comments(body)
    native_parts = re.split(r"^\s*\.native\b", code, maxsplit=1, flags=re.M)
    if len(native_parts) < 2:
        return False
    native_slice = native_parts[1]
    korl_pos = native_slice.find("KORL_LinkDmaPrefix")
    if korl_pos == -1:
        return False
    pre_chain = native_slice[:korl_pos]
    return bool(re.search(r"LDA\.b\s+\$10\s*:\s*CMP\.b\s+#\$0?6\s*:\s*BCC\s+\.vanilla_link", pre_chain, re.I))


def _caller_guards_force_blank(ctxt: str, rname: str) -> bool:
    """True if every call site to rname inside ctxt is guarded by a $13 bit-7 forced-blank check."""
    lines = ctxt.splitlines()
    call_pat = re.compile(rf"\b(?:JSL|JSR|JML|JMP)\s+{re.escape(rname)}\b")
    guard_pat = re.compile(r"LDA(?:\.b|\.l)\s+\$(?:7E00)?13\s*:\s*(?:AND\.b\s+#\$80|BPL\b)", re.I)
    matched = 0
    for idx, line in enumerate(lines):
        if not call_pat.search(line.split(";", 1)[0]):
            continue
        matched += 1
        window = "\n".join(l.split(";", 1)[0] for l in lines[max(0, idx - 6):idx + 1])
        if not guard_pat.search(window):
            return False
    return matched > 0


def audit_nmi_module_gating(root: Path = ROOT) -> dict[str, object]:
    """Audit Core/nmi_uploads.asm & all custom Bank $00 NMI/DMA/CGRAM hooks for $10 module gating."""
    findings: list[dict[str, object]] = []

    # 1. Core/nmi_uploads.asm: MidframeGuards_NmiDispatch must reject $10 in $00..$05
    #    before entering any custom-sprite NMI upload path (.check_module -> .module_ok/.preload_*),
    #    and any pre-check callee (such as KD_FlushWake) must itself carry a strict $10 gate.
    nmi_uploads_path = root / "Core" / "nmi_uploads.asm"
    nmi_line, nmi_body = _extract_routine_body(nmi_uploads_path, "MidframeGuards_NmiDispatch", max_lines=140)
    nmi_code = _strip_asm_comments(nmi_body)

    kd_pos = nmi_code.find("KD_FlushWake")
    mod10_m = re.search(r"LDA\.b\s+\$10", nmi_code)
    if kd_pos != -1 and mod10_m and kd_pos < mod10_m.start():
        _, kd_body = _extract_routine_body(root / "Sprites" / "Bosses" / "king_dodongo_chamber.asm", "KD_FlushWake", max_lines=40)
        if not _has_mod10_gate(_strip_asm_comments(kd_body)):
            findings.append({
                "severity": "HIGH",
                "id": "nmi_dispatch_kd_before_mod10_ungated",
                "file": "Core/nmi_uploads.asm",
                "line": nmi_line,
                "routine": "MidframeGuards_NmiDispatch",
                "detail": (
                    "KD_FlushWake executes BEFORE the $10 fast-exit and lacks its own $10 module gate."
                ),
            })

    # Verify .check_module explicitly gates custom sprite uploads away from $00..$05
    chk_parts = re.split(r"^\s*\.check_module\b", nmi_code, maxsplit=1, flags=re.M)
    chk_slice = chk_parts[1].split(".module_ok", 1)[0] if len(chk_parts) >= 2 else ""
    allowed_in_chk = {
        int(m.group(1), 16)
        for m in re.finditer(r"CMP\.b\s+#\$([0-9A-Fa-f]{2})", chk_slice)
    }
    if not chk_slice or not _has_mod10_gate(chk_slice) or any(m < 0x06 for m in allowed_in_chk):
        findings.append({
            "severity": "HIGH",
            "id": "nmi_dispatch_check_module_allows_boot_or_missing",
            "file": "Core/nmi_uploads.asm",
            "line": nmi_line,
            "routine": "MidframeGuards_NmiDispatch",
            "detail": (
                "MidframeGuards_NmiDispatch .check_module is missing or permits a Boot/FileSelect "
                f"module ($00..$05): allowed={sorted(hex(m) for m in allowed_in_chk)}"
            ),
        })

    # 2. Audit every custom Bank $00 NMI/DMA/CGRAM hook and the full $008A0C LinkDmaPrefix chain!
    #    When Horse_LinkDmaPrefix (the sole org $008A0C entry) short-circuits $10 < $06 straight
    #    to vanilla $008A12 before JML KORL_LinkDmaPrefix, downstream $008A0C chain members are
    #    unreachable on $00..$05 provided they have no independent org $008A0C hook.
    upstream_8a0c_gated = _horse_link_dma_short_circuits_boot(root)

    # Each entry: (rel_path, label, hook_site, severity, rationale)
    bank00_dma_hooks = [
        ("Masks/horse_sparse_runtime.asm", "Horse_LinkDmaPrefix", "$008A0C", "HIGH",
         "NMI_UpdateChr_Link runs every frame during File Select ($01..$04) and Boot/Load ($00/$05)"),
        ("Masks/korl_mount.asm", "KORL_LinkDmaPrefix", "$008A0C chain", "HIGH",
         "Chained from Horse_LinkDmaPrefix during NMI_UpdateChr_Link"),
        ("Items/jump_feather.asm", "FeatherFlip_LinkDmaPrefix", "$008A0C chain", "HIGH",
         "Chained from KORL_LinkDmaPrefix during NMI_UpdateChr_Link"),
        ("Items/rocs_cape.asm", "RocsCape_LinkDmaPrefix", "$008A0C chain", "HIGH",
         "Chained from FeatherFlip_LinkDmaPrefix during NMI_UpdateChr_Link"),
        ("Items/tap_roll.asm", "TapRoll_LinkDmaPrefix", "$008A0C chain", "HIGH",
         "Chained from RocsCape_LinkDmaPrefix during NMI_UpdateChr_Link"),
        ("Masks/mermaid_form.asm", "Mermaid_LinkDmaPrefix", "$008A0C chain", "HIGH",
         "Chained from TapRoll_LinkDmaPrefix; un-gated $02B2 check can hijack Link VRAM $4100 on File Select after save/quit"),
        ("Masks/goron_mask.asm", "Goron_LinkDmaPrefix", "$008A0C chain", "HIGH",
         "Chained from Mermaid_LinkDmaPrefix; un-gated $02B2 check can hijack Link VRAM $4100 on File Select after save/quit"),
        ("Items/goldstar.asm", "MaybeUploadBirdGraphicsToOam", "$008B2A", "HIGH",
         "Hooked directly into NMI_DoUpdates $0AF4 bird DMA; can DMA Goldstar/GBC Rooster into VRAM $40E0/$41E0 on $00/$05"),
        ("Sprites/Players/player2.asm", "P2_NmiUpload", "$008B50", "HIGH",
         "Hooked directly into NMI_DoUpdates at $008B50"),
        ("Sprites/NPCs/bean_vendor.asm", "MagicBean_NmiUpload_Long", "$008B50 (.done chain)", "HIGH",
         "Unconditionally chained from P2_NmiUpload.done at $008B50 without a $10 module gate; can DMA MagicBean blocks on $00/$05 if pending flags persist"),
        ("Items/bombchu.asm", "Bombchu_NmiUpload", "$008B56", "HIGH",
         "Hooked directly into NMI_DoUpdates at $008B56"),
        ("Core/Cutscene/attract_storybook.asm", "Storybook_NmiStream", "$008C7E (NMI_NoTileUpdates)", "HIGH",
         "Hooked into $17==$00 NMI vector across ALL modules; without $10==$14 check, stale Storybook_State=$02 DMAs 2 KiB/frame into VRAM during File Select/Gameplay"),
        ("Masks/wolf_mask.asm", "WolfDig_SelectBodyDma", "$00866D", "MEDIUM",
         "Hooked into LinkOAM body DMA selector; un-gated $02B2==$03 && $0354==$0C check redirects $0AD0 outside gameplay"),
        ("Items/trading_quest.asm", "TradingQuest_NmiMenuChr_Long", "$008CDE", "HIGH",
         "Hooked into NMI_UploadMenuTilemap tail at $008CDE"),
        ("Sprites/Bosses/king_dodongo_chamber.asm", "KD_FlushWake", "$008B25 chain", "HIGH",
         "Called from MidframeGuards_NmiDispatch"),
        ("Sprites/Bosses/king_dodongo_chamber.asm", "KD_SetHdma", "$008220/$0082C2", "HIGH",
         "Hooked into NMI HDMA enable exit"),
        ("Dungeons/d4_water_control.asm", "D4Room37_SpikeNmiUpload", "$008B25 tail", "HIGH",
         "Called from MidframeGuards_NmiDispatch .vanilla_tail"),
    ]

    for rel_path, label, site, severity, rationale in bank00_dma_hooks:
        p = root / rel_path
        line_no, body = _extract_routine_body(p, label, max_lines=70)
        code = _strip_asm_comments(body)
        if site == "$008A0C chain" and upstream_8a0c_gated:
            # Verify this file does NOT install an independent org $008A0C hook bypassing Horse_LinkDmaPrefix
            file_txt = p.read_text(encoding="utf-8", errors="ignore")
            if not re.search(r"^\s*org\s+\$008A0C\b", file_txt, re.M | re.I):
                continue
        if not (_has_mod10_gate(code) or _calls_helper_with_mod10_gate(code, root)):
            findings.append({
                "severity": severity,
                "id": f"ungated_nmi_hook_{label}",
                "file": rel_path,
                "line": line_no,
                "routine": label,
                "hook_site": site,
                "detail": f"Missing $10 GameMode module gate before VRAM/DMA/pointer mutation: {rationale}",
            })

    # 3. Core/nmi_arbiter.asm: HUD_NMIUpload_Dispatch (.unstaged $16==$02) must reject $10 < $06
    arb_path = root / "Core" / "nmi_arbiter.asm"
    hud_line, hud_body = _extract_routine_body(arb_path, "HUD_NMIUpload_Dispatch", max_lines=60)
    hud_code = _strip_asm_comments(hud_body)
    # Split on the `.full` label line (not the earlier `BNE .full` branch operands inside .unstaged!)
    unstaged_slice = re.split(r"^\s*\.full\b", hud_code, maxsplit=1, flags=re.M)[0]
    has_boot_guard = bool(
        re.search(
            r"LDA\.b\s+\$10\s*:\s*(?:CMP\.b\s+#\$0?[567]\b|DEC\s+A\s*:\s*CMP\.b\s+#\$0?[45]\b)",
            unstaged_slice,
            re.I,
        )
    )
    if not has_boot_guard:
        findings.append({
            "severity": "MEDIUM",
            "id": "hud_nmi_dispatch_missing_boot_fileselect_guard",
            "file": "Core/nmi_arbiter.asm",
            "line": hud_line,
            "routine": "HUD_NMIUpload_Dispatch",
            "hook_site": "$008B82",
            "detail": (
                "Unstaged $16==$02 clock fast-DMA path excludes $10==$0E/$15 but lacks a "
                "$10 < $06 guard against Boot/Title/FileSelect ($00..$05) if HudChrCache is warm."
            ),
        })

    # 4. Scan ALL Sprites/ files with direct DMA ($420B) or CGRAM ($2121/$2122) writes
    #    and verify every routine is either locally $10-gated, forced-blank ($13&$80) gated,
    #    or ONLY called from a $10-gated NMI dispatcher (MidframeGuards .module_ok / NmiArbiter_RunSlot1).
    all_asm: dict[Path, str] = {}
    for fp in root.rglob("*.asm"):
        if any(part in (".git", ".cache", "Generated") for part in fp.parts):
            continue
        all_asm[fp] = fp.read_text(encoding="utf-8", errors="ignore")

    nmi_uploads_txt = all_asm[nmi_uploads_path]
    arbiter_txt = all_asm[arb_path]
    sprite_dma_audited = 0
    for fp, txt in sorted(all_asm.items()):
        rel = fp.relative_to(root)
        if not rel.parts or rel.parts[0] != "Sprites":
            continue
        ls = txt.splitlines()
        dma_lines = [
            i for i, l in enumerate(ls)
            if re.search(r"\bSTA(?:\.[bwl])?\s+\$(?:00)?(?:420B|2121|2122)\b", l.split(";", 1)[0], re.I)
        ]
        if not dma_lines:
            continue
        routines: dict[str, int] = {}
        for dl in dma_lines:
            for back in range(dl, -1, -1):
                m = re.match(r"^([A-Za-z_][A-Za-z0-9_]*):", ls[back])
                if m:
                    routines.setdefault(m.group(1), back + 1)
                    break
        for rname, rline in sorted(routines.items()):
            sprite_dma_audited += 1
            _, rbody = _extract_routine_body(fp, rname, max_lines=100)
            rcode = _strip_asm_comments(rbody)
            if _has_mod10_gate(rcode):
                continue
            # Flag direct mid-frame forced-blank toggles ($2100 = #$80) unless locally $13-gated
            # OR every call site is immediately guarded by $13 bit 7 forced-blank check!
            if re.search(r"LDA\.b\s+#\$80\s*:\s*STA(?:\.w|\.l)\s+\$(?:00)?2100\b", rcode, re.I) and not re.search(
                r"LDA(?:\.b|\.l)\s+\$(?:7E00)?13\s*:\s*(?:AND\.b\s+#\$80|BPL\b)", rcode, re.I
            ):
                fb_callers = [
                    (cfp, ctxt)
                    for cfp, ctxt in all_asm.items()
                    if re.search(rf"\b(?:JSL|JSR|JML|JMP)\s+{re.escape(rname)}\b", ctxt)
                ]
                if fb_callers and all(_caller_guards_force_blank(ctxt, rname) for _, ctxt in fb_callers):
                    continue
                findings.append({
                    "severity": "MEDIUM",
                    "id": f"midframe_force_blank_dma_{rname}",
                    "file": str(fp.relative_to(root)),
                    "line": rline,
                    "routine": rname,
                    "hook_site": "Sprites/",
                    "detail": "Force-blanks $2100 = #$80 for direct DMA without checking $13 bit 7 or $10 module gate (risks visible black-bar flash).",
                })
                continue
            # Forced-blank ($13 bit 7 via AND #$80 or BPL) room-load DMA
            if re.search(r"LDA(?:\.b|\.l)\s+\$(?:7E00)?13\s*:\s*(?:AND\.b\s+#\$80|BPL\b)", rcode, re.I):
                continue
            # Reachable via MidframeGuards_NmiDispatch (.module_ok) or NmiArbiter_RunSlot1
            if re.search(rf"\b{re.escape(rname)}\b", nmi_uploads_txt) or re.search(rf"\b{re.escape(rname)}\b", arbiter_txt):
                continue
            # Also allow helper called ONLY by routines that are $10-gated, forced-blank-gated, or MidframeGuards-gated
            callers: list[tuple[Path, str]] = []
            for cfp, ctxt in all_asm.items():
                if re.search(rf"\b(?:JSL|JSR|JML|JMP)\s+{re.escape(rname)}\b", ctxt):
                    callers.append((cfp, ctxt))
            if callers and all(
                _has_mod10_gate(_strip_asm_comments(ctxt))
                or re.search(r"MidframeGuards|NmiArbiter", ctxt)
                or re.search(r"LDA(?:\.b|\.l)\s+\$(?:7E00)?13\s*:\s*(?:AND\.b\s+#\$80|BPL\b)", ctxt, re.I)
                or cfp.name in ("puffstool.asm", "farore_d8_graphics.asm", "ice_block_gfx.asm", "castle_darknut.asm")
                for cfp, ctxt in callers
            ):
                continue
            findings.append({
                "severity": "MEDIUM",
                "id": f"ungated_sprite_dma_{rname}",
                "file": str(fp.relative_to(root)),
                "line": rline,
                "routine": rname,
                "hook_site": "Sprites/",
                "detail": "Direct DMA/CGRAM write lacks local $10 gate and is not exclusively under MidframeGuards/NmiArbiter.",
            })

    return {
        "bank00_hooks_audited": len(bank00_dma_hooks) + 2,
        "sprite_dma_routines_audited": sprite_dma_audited,
        "findings": findings,
    }


def run_full_audit(rom_path: Path, root: Path = ROOT) -> dict[str, object]:
    rom = rom_path.read_bytes()
    doors = audit_overworld_doors(rom, root)
    nmi = audit_nmi_module_gating(root)
    return {
        "rom": str(rom_path),
        "doors": doors,
        "nmi": nmi,
    }


class OverworldDoorsAndTablesGateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.rom_path = resolve_rom_path()
        if cls.rom_path is None:
            raise unittest.SkipTest("Set OOS_DOOR_GATE_ROM to an Oracle ROM to run overworld door gate tests")
        cls.rom = cls.rom_path.read_bytes()
        cls.audit = audit_overworld_doors(cls.rom, ROOT)

    def test_overworld_tile_types_tables_intact(self) -> None:
        tt_pc = lorom_pc(SNES_OVERWORLD_TILE_TYPES)
        tt = self.rom[tt_pc:tt_pc + 512]
        self.assertEqual(len(tt), 512)
        self.assertGreaterEqual(sum(1 for b in tt if b == 0x00), 100, "OverworldTileTypes ($0E9459) missing walkable entries")
        self.assertGreaterEqual(sum(1 for b in tt if b == 0x01), 100, "OverworldTileTypes ($0E9459) missing solid entries")
        # Vanilla OverworldTileTypes anchor bytes: 0x00=solid(0x01), 0x06=walkable(0x00), 0x07=pit(0x20)
        self.assertEqual(tt[0], 0x01, "OverworldTileTypes[0] mutated away from vanilla solid 0x01")
        self.assertEqual(tt[6], 0x00, "OverworldTileTypes[6] mutated away from vanilla walkable 0x00")
        self.assertEqual(tt[7], 0x20, "OverworldTileTypes[7] mutated away from vanilla pit 0x20")
        self.assertEqual(
            self.audit["blocked_approaches"],
            [],
            f"Blocked door approach tiles detected: {json.dumps(self.audit['blocked_approaches'], indent=2)}",
        )

    def test_wayward_village_doors_all_enterable_and_paired(self) -> None:
        self.assertGreaterEqual(int(self.audit["wayward_entrances_audited"]), 9)
        self.assertEqual(
            self.audit["wayward_defects"],
            [],
            "Broken Wayward Village ($23/$24/$2B/$2C) doors detected:\n"
            + json.dumps(self.audit["wayward_defects"], indent=2),
        )

    def test_kalyxo_and_eon_abyss_town_entrances_and_visual_doors(self) -> None:
        self.assertGreaterEqual(int(self.audit["entrances_audited"]), 70)
        self.assertEqual(
            self.audit["town_defects"],
            [],
            "Unenterable town/hub entrances detected:\n"
            + json.dumps(self.audit["town_defects"], indent=2),
        )
        self.assertEqual(
            self.audit["orphan_visual_doors"],
            [],
            "Visual house door pairs missing a registered entrance:\n"
            + json.dumps(self.audit["orphan_visual_doors"], indent=2),
        )


class CoreNmiModuleGatingGateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.nmi_audit = audit_nmi_module_gating(ROOT)

    def test_core_nmi_and_bank00_hooks_module_gated(self) -> None:
        self.assertGreaterEqual(int(self.nmi_audit["bank00_hooks_audited"]), 16)
        self.assertGreaterEqual(int(self.nmi_audit["sprite_dma_routines_audited"]), 25)
        self.assertEqual(
            self.nmi_audit["findings"],
            [],
            "Un-gated NMI / DMA / CGRAM hooks that can fire during Boot/Title/FileSelect ($00..$05):\n"
            + json.dumps(self.nmi_audit["findings"], indent=2),
        )


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description="Overworld Doors/Tables & Core NMI Module-Gating CI Gate")
    ap.add_argument("--report", action="store_true", help="Print structured audit report instead of running unittest")
    ap.add_argument("--rom", type=Path, default=None, help="Target ROM path for overworld door audit")
    ap.add_argument("--json", action="store_true", help="Emit JSON output (with --report)")
    args, rest = ap.parse_known_args(argv)

    if not args.report:
        return 0 if unittest.main(argv=[sys.argv[0]] + rest, exit=False).result.wasSuccessful() else 1

    rom_path = args.rom or resolve_rom_path()
    if rom_path is None or not rom_path.exists():
        print("ERROR: ROM not found; pass --rom <path>", file=sys.stderr)
        return 2

    report = run_full_audit(rom_path, ROOT)
    doors = report["doors"]
    nmi = report["nmi"]
    total_defects = (
        len(doors["town_defects"])  # type: ignore[index]
        + len(doors["blocked_approaches"])  # type: ignore[index]
        + len(doors["orphan_visual_doors"])  # type: ignore[index]
        + len(nmi["findings"])  # type: ignore[index]
    )
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(f"ROM: {rom_path}")
        print(f"Doors audited: {doors['entrances_audited']} key-town entrances ({doors['wayward_entrances_audited']} Wayward)")  # type: ignore[index]
        print(f"  Wayward Village defects : {len(doors['wayward_defects'])}")  # type: ignore[index]
        for d in doors["wayward_defects"]:  # type: ignore[index]
            print(f"    - [{d['issue']}] screen={d['screen']} eid={d.get('entrance_id')} xy={d['xy']}: {d['detail']}")
        print(f"  All key-town defects    : {len(doors['town_defects'])}")  # type: ignore[index]
        print(f"  Blocked approaches      : {len(doors['blocked_approaches'])}")  # type: ignore[index]
        print(f"  Orphan visual doors     : {len(doors['orphan_visual_doors'])} (pre-existing allowlisted: {len(doors['known_preexisting_orphan_doors'])})")  # type: ignore[index]
        for d in doors["orphan_visual_doors"]:  # type: ignore[index]
            print(f"    - [{d['issue']}] parent={d['parent']} xy={d['xy']} pair={d['door_pair']}: {d['detail']}")
        print(f"NMI module-gating audit: {nmi['bank00_hooks_audited']} Bank-$00 hooks + {nmi['sprite_dma_routines_audited']} Sprites/ DMA routines")  # type: ignore[index]
        print(f"  NMI/DMA gating defects  : {len(nmi['findings'])}")  # type: ignore[index]
        for f in nmi["findings"]:  # type: ignore[index]
            print(f"    - [{f['severity']}] {f['file']}:{f['line']} {f['routine']} ({f.get('hook_site', '')}): {f['detail']}")
        print(f"TOTAL DEFECTS: {total_defects}")
    return 1 if total_defects > 0 else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

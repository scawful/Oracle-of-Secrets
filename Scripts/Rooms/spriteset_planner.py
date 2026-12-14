#!/usr/bin/env python3
"""Spriteset slot & dynamic-VRAM planner for Oracle of Secrets rooms and overworld maps.

Given a set of sprites (`--sprites a,b,c`) and an optional dungeon room (`--room`)
or overworld map (`--map`) context, consults `Data/qa/sprite_requirements.json` and
`Scripts/Build/check_sprite_sheet_compat.py` to:
  1. List every existing valid-format spriteset (`SpriteBlockset` entry) that can
     host the requested set without static sheet mismatches or dynamic-VRAM / NMI
     tile collisions, OR
  2. Report the smallest conflict (which two sprites fight over which slot / tiles),
     distinguishing intrinsic pairwise slot/VRAM incompatibilities from catalog gaps
     where a theoretical 4-slot `[Slot0, Slot1, Slot2, Slot3]` sheet tuple exists
     but no current `SpriteBlockset` row loads it.

Strictly read-only: never modifies ROM images, manifests, or baselines.
"""

from __future__ import annotations

import argparse
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import sys
from typing import Any, Iterator

ROOMS_DIR = Path(__file__).resolve().parent
REPO_ROOT = ROOMS_DIR.parents[1]
BUILD_DIR = REPO_ROOT / "Scripts" / "Build"
TOOLS_DIR = REPO_ROOT / "Scripts" / "Tools"
AGENTS_DIR = REPO_ROOT / "Scripts" / "Agents"

for _p in (BUILD_DIR, TOOLS_DIR, AGENTS_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import check_sprite_sheet_compat as cssc  # noqa: E402
import check_tile16_pins as ctp  # noqa: E402
import scene_intent_common as sic  # noqa: E402

SPRITESET_PLAN_SCHEMA = "oracle.spriteset_plan.v1"
DEFAULT_INVENTORY_JSON = REPO_ROOT / "Docs" / "Technical" / "Sheets" / "gfx_sheet_inventory.json"


def _fmt_hex2(val: int) -> str:
    return f"0x{val:02X}"


def _fmt_hex4(val: int) -> str:
    return f"0x{val:04X}"


def _parse_int_id(raw: str, label: str, *, lo: int, hi: int) -> int:
    s = raw.strip()
    if not s:
        raise ValueError(f"{label}: empty value")
    try:
        if s.startswith(("0x", "0X")):
            val = int(s, 16)
        elif s.startswith("$"):
            val = int(s[1:], 16)
        elif re.fullmatch(r"[0-9]+", s):
            val = int(s, 10)
        elif re.fullmatch(r"[0-9A-Fa-f]+", s):
            val = int(s, 16)
        else:
            raise ValueError(f"invalid integer literal {raw!r}")
    except ValueError as exc:
        raise ValueError(f"{label}: cannot parse {raw!r} as ID") from exc
    if not (lo <= val <= hi):
        raise ValueError(f"{label}: 0x{val:X} outside valid range [0x{lo:X}, 0x{hi:X}]")
    return val


def _normalize_name(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", name.lower())


@contextmanager
def _temporary_requirements(requirements_path: Path | None) -> Iterator[dict[str, Any]]:
    """Temporarily apply a custom sprite_requirements.json without leaking global mutations."""
    if requirements_path is None:
        yield cssc.SPRITE_REQUIREMENTS_DOC
        return
    saved_doc = dict(cssc.SPRITE_REQUIREMENTS_DOC)
    try:
        custom_doc = cssc.load_sprite_requirements(requirements_path)
        cssc.apply_sprite_requirements(custom_doc)
        yield custom_doc
    finally:
        cssc.apply_sprite_requirements(saved_doc)


def build_sprite_name_index(root: Path = REPO_ROOT) -> dict[str, list[int]]:
    """Build normalized-name -> sorted sprite IDs lookup from requirements + registry.csv."""
    index: dict[str, set[int]] = {}

    def _add(raw_name: str, sid: int) -> None:
        norm = _normalize_name(raw_name)
        if norm:
            index.setdefault(norm, set()).add(sid)
        for part in re.split(r"[_/]+", raw_name):
            pnorm = _normalize_name(part)
            if len(pnorm) >= 3:
                index.setdefault(pnorm, set()).add(sid)

    for sid, entry in cssc.SPRITE_REQUIREMENTS_BY_ID.items():
        _add(str(entry["name"]), sid)
        for ov in entry.get("overrides", ()):
            if isinstance(ov, dict) and isinstance(ov.get("name"), str):
                _add(ov["name"], sid)
    for sid, cname in cssc.load_custom_sprite_names(root).items():
        if 0x00 <= sid <= 0xF2:
            _add(cname, sid)
    return {k: sorted(v) for k, v in index.items()}


def parse_sprite_tokens(
    raw_tokens: str | list[str | int],
    *,
    root: Path = REPO_ROOT,
) -> list[int]:
    """Parse comma/whitespace-separated sprite IDs (0x5D, $5D, 93) or sprite names."""
    if isinstance(raw_tokens, str):
        parts = [tok.strip() for tok in re.split(r"[,\s]+", raw_tokens.strip()) if tok.strip()]
    else:
        parts = []
        for item in raw_tokens:
            if isinstance(item, int):
                if not (0x00 <= item <= 0xFF):
                    raise ValueError(f"sprite ID 0x{item:X} outside [0x00, 0xFF]")
                parts.append(f"0x{item:02X}")
            else:
                for sub in re.split(r"[,\s]+", str(item).strip()):
                    if sub.strip():
                        parts.append(sub.strip())

    if not parts:
        raise ValueError("no sprites specified")

    name_idx: dict[str, list[int]] | None = None
    exact_idx: dict[str, int] = {
        _normalize_name(str(entry["name"])): sid
        for sid, entry in cssc.SPRITE_REQUIREMENTS_BY_ID.items()
    }

    resolved: list[int] = []
    seen: set[int] = set()
    for tok in parts:
        sid: int | None = None
        if tok.startswith(("0x", "0X")):
            sid = _parse_int_id(tok, "sprite", lo=0x00, hi=0xFF)
        elif tok.startswith("$"):
            sid = _parse_int_id(tok, "sprite", lo=0x00, hi=0xFF)
        elif re.fullmatch(r"[0-9]+", tok):
            sid = _parse_int_id(tok, "sprite", lo=0x00, hi=0xFF)
        elif re.fullmatch(r"[0-9A-Fa-f]{1,2}", tok) and any(c in "ABCDEFabcdef" for c in tok):
            # 1-2 char hex token like 'A9' or '5D' unless it exact-matches a sprite name
            norm = _normalize_name(tok)
            if norm in exact_idx:
                sid = exact_idx[norm]
            else:
                sid = int(tok, 16)
        else:
            norm = _normalize_name(tok)
            if norm in exact_idx:
                sid = exact_idx[norm]
            else:
                if name_idx is None:
                    name_idx = build_sprite_name_index(root)
                hits = name_idx.get(norm, [])
                if len(hits) == 1:
                    sid = hits[0]
                elif len(hits) > 1:
                    opts = ", ".join(
                        f"0x{h:02X} ({cssc.SPRITE_REQUIREMENTS_BY_ID.get(h, {}).get('name', '?')})"
                        for h in hits
                    )
                    raise ValueError(f"ambiguous sprite name {tok!r}; matches: {opts}")
                else:
                    raise ValueError(f"unknown sprite identifier {tok!r}")

        if sid >= 0xF3:
            raise ValueError(
                f"sprite ID 0x{sid:02X} is an Overlord/Spawner ID ($F3-$FF), not a standard sprite ($00-$F2)"
            )
        if sid not in seen:
            seen.add(sid)
            resolved.append(sid)
    return resolved


def resolve_default_rom_path(root: Path = REPO_ROOT) -> Path | None:
    """Resolve a read-only ROM image without requiring one when unavailable."""
    env_rom = os.environ.get("OOS_PLANNER_ROM") or os.environ.get("OOS_LIVE_PROJECT_ROM")
    if env_rom:
        p = Path(env_rom).expanduser()
        if p.is_file():
            return p
    try:
        import gameplay_cartridge as gc

        playable_path, _sha = gc.selected_cartridge()
        if playable_path.is_file():
            return playable_path
    except Exception:
        pass
    for rel in ("Roms/oos168x.sfc", "Roms/oos168.sfc"):
        cand = root / rel
        if cand.is_file():
            return cand
    return None


def load_blocksets_from_rom(rom: bytes) -> dict[int, list[int]]:
    """Decode all 144 SpriteBlockset rows (0x00..0x8F) from ROM bytes."""
    return {
        bid: cssc.decode_sprite_blockset(rom, bid)
        for bid in range(cssc.MAX_VALID_SPRITE_BLOCKSET)
    }


def load_blocksets_from_inventory_json(path: Path) -> dict[int, list[int]]:
    """Decode SpriteBlockset rows from Docs/Technical/Sheets/gfx_sheet_inventory.json."""
    doc = json.loads(path.read_text(encoding="utf-8"))
    raw_sets = doc.get("spritesets")
    if not isinstance(raw_sets, dict):
        raise ValueError(f"{path}: missing 'spritesets' object")
    out: dict[int, list[int]] = {}
    for k, vals in raw_sets.items():
        bid = int(str(k), 0)
        if 0 <= bid < cssc.MAX_VALID_SPRITE_BLOCKSET and isinstance(vals, list) and len(vals) == 4:
            # gfx_sheet_inventory.json stores raw ROM bytes (0 = empty, nonzero = global_sheet - 0x73)
            # OR already-global sheets (>= 0x74) in custom fixtures. Detect cleanly:
            if all(isinstance(v, int) and (v == 0 or v >= 0x74) for v in vals) and any(v >= 0x74 for v in vals):
                out[bid] = [int(v) for v in vals]
            else:
                out[bid] = [(int(v) + 0x73) if int(v) != 0 else 0 for v in vals]
    return out


def read_room_context_from_rom(rom: bytes, room_id: int) -> dict[str, Any]:
    """Read a dungeon room's current header spriteset, blockset, and placed sprite IDs."""
    layout = cssc.RoomLayout.read(rom)
    if not (0 <= room_id < layout.count):
        raise ValueError(f"room 0x{room_id:04X} outside ROM room count ({layout.count})")
    rh = sic.read_room_header(rom, room_id, layout)
    if not rh:
        raise ValueError(f"room 0x{room_id:04X} header is unreadable")

    spr_tbl_pc = cssc.lorom_span(
        rom, 0x090000 | ctp.read_u16(rom, cssc.ROOMS_SPRITE_PTR_PC), cssc.LEGACY_ROOM_COUNT * 2
    )
    sprite_tables = [(0, spr_tbl_pc)]
    for start, end, address in (
        (cssc.LEGACY_ROOM_COUNT, min(cssc.V2_BASE, layout.count), layout.sprite_table_v1),
        (cssc.V2_BASE, layout.count, layout.sprite_table_v2),
    ):
        if end > start:
            sprite_tables.append((start, cssc.lorom_span(rom, address, (end - start) * 2)))

    first_room, table = next(row for row in reversed(sprite_tables) if row[0] <= room_id)
    ptr = ctp.read_u16(rom, table + 2 * (room_id - first_room))
    p = ctp.snes_to_pc(0x090000 | ptr) + 1  # skip sort byte

    placed: list[int] = []
    seen_ids: set[int] = set()
    seen_in_room = 0
    while p + 2 < len(rom) and rom[p] != 0xFF and seen_in_room < 64:
        b0, b1, sid = rom[p], rom[p + 1], rom[p + 2]
        seen_in_room += 1
        p += 3
        if sid == 0xE4 and b0 in (0xFD, 0xFE):
            continue
        if b1 >= 0xE0:
            continue
        if sid not in seen_ids:
            seen_ids.add(sid)
            placed.append(sid)

    ss = int(rh["spriteset"])
    eff_blockset = ss if (room_id == 0x00C9 and ss == 0x22) else (ss + 0x40)
    return {
        "room_id": room_id,
        "room_spriteset": ss,
        "blockset_id": eff_blockset,
        "loaded_sheets": cssc.decode_sprite_blockset(rom, eff_blockset),
        "placed_sprites": placed,
    }


def read_ow_context_from_rom(rom: bytes, map_id: int, phase: int | None = None) -> dict[str, Any]:
    """Read an overworld map's spriteset(s) and placed sprite IDs from ROM."""
    capacity, native_tables = ctp._native_table_addresses(rom)
    if not (0 <= map_id < capacity):
        raise ValueError(f"map 0x{map_id:02X} outside ROM overworld capacity (0x{capacity:02X})")
    tail_bank = native_tables.get("_tail_actor_bank", 0x4C)
    if map_id < 0xA0:
        parent = sic.area_parent_id(rom, map_id)
    else:
        parent = rom[native_tables["parent"] + map_id]

    def _ow_spr_gfx(ph: int) -> int:
        if parent < 0x40:
            return rom[cssc.OW_SPR_GFX_PC + parent + ph * 0x40]
        if parent < 0x80:
            return rom[cssc.OW_SPR_GFX_PC + parent + 0x80]
        if parent < 0xA0:
            return rom[cssc.SW_SPR_GFX_PC + (parent - 0x80)]
        gk = ("special_sprite_gfx", "special_sprite_gfx_phase1", "special_sprite_gfx_phase2")[ph]
        return rom[native_tables[gk] + parent]

    phases_to_read = [phase] if phase is not None else [0, 1, 2]
    placed: list[int] = []
    seen_ids: set[int] = set()
    phase_spr_gfx: dict[int, int] = {}
    for ph in phases_to_read:
        phase_spr_gfx[ph] = _ow_spr_gfx(ph)
        if map_id < 0xA0:
            ptr = ctp.read_u16(rom, cssc.OW_SPR_PTRS_EXPANDED[ph] + map_id * 2)
            p = ctp.snes_to_pc(0x090000 | ptr) if ptr >= 0x8000 else -1
        else:
            nt_key = ("sprite_phase0", "sprite_phase1", "sprite_phase2")[ph]
            if nt_key in native_tables:
                ptr = ctp.read_u16(rom, native_tables[nt_key] + map_id * 2)
                p = ctp.snes_to_pc((tail_bank << 16) | ptr) if ptr >= 0x8000 else -1
            else:
                p = -1
        count = 0
        if p >= 0:
            while p + 2 < len(rom) and rom[p] != 0xFF and count < 64:
                sid = rom[p + 2]
                p += 3
                count += 1
                if sid >= 0xF3:
                    continue
                if sid not in seen_ids:
                    seen_ids.add(sid)
                    placed.append(sid)

    chosen_phase = phase if phase is not None else 2
    sg = phase_spr_gfx.get(chosen_phase, _ow_spr_gfx(chosen_phase))
    return {
        "map_id": map_id,
        "parent_id": parent,
        "phase": chosen_phase,
        "spr_gfx": sg,
        "phase_spr_gfx": phase_spr_gfx,
        "loaded_sheets": cssc.decode_sprite_blockset(rom, sg),
        "placed_sprites": placed,
    }


def sprite_display_name(sid: int) -> str:
    entry = cssc.SPRITE_REQUIREMENTS_BY_ID.get(sid)
    if entry is not None:
        return str(entry["name"])
    if sid in cssc.PAGE0_INDEPENDENT_SPRITES:
        return cssc.PAGE0_INDEPENDENT_SPRITES[sid]
    if sid in cssc.DYNAMIC_VRAM_SPRITES:
        return cssc.DYNAMIC_VRAM_SPRITES[sid]["name"]
    if sid in cssc.SPRITE_SHEET_RULES:
        return cssc.SPRITE_SHEET_RULES[sid]["name"]
    return f"Unknown_0x{sid:02X}"


def _build_runtime_writers(
    spr_ids: set[int],
    scope: str,
    context_id: int,
    blockset_id: int,
    contracts: dict[str, Any],
    *,
    phase: int = -1,
    sheets: list[int] | None = None,
    include_spriteset_bound_hooks: bool = True,
) -> tuple[list[dict[str, Any]], dict[int, list[tuple[str, int, set[int], set[int] | None]]]]:
    """Collect all dynamic-VRAM and scene-hook writers for a sprite set + context.

    Extends `cssc._detect_runtime_vram_collisions` so ALL 23 `dynamic_vram` sprites
    (sub-slot NMI tile uploaders, full-slot NMI streamers, `full_slots`, and `boss_dma`
    engines) participate in slot planning and pairwise conflict diagnosis.
    """
    writers: list[dict[str, Any]] = []
    reader_overrides: dict[int, list[tuple[str, int, set[int], set[int] | None]]] = {}

    gm_area = contracts.get("girl_maku_area", 0x5A)
    if scope == "ow" and context_id == gm_area:
        writers.append({
            "writer": "GirlMaku_BlankedGraphics/ScrollSprites",
            "owner_id": 0x9E if 0x9E in spr_ids else None,
            "owner_label": "0x9E (GirlMaku)" if 0x9E in spr_ids else f"OW_0x{gm_area:02X}_GirlMakuHook",
            "slots": {sl: -1 for sl in contracts["girl_maku_slots"]},
            "tiles": None,
            "self_exempt": {0x9E},
        })

    if scope == "ow" and 0x7B in spr_ids and context_id == contracts.get("kydrog_ambush_area", 0x80):
        k_slots = {sl: sh for sl, sh in contracts["kydrog_stalfos_slots"]}
        d_slot, d_sheet = contracts.get("kydrog_ambush_draw", (1, 0xB6))
        writers.append({
            "writer": "KydrogAmbush_LoadStalfosArt",
            "owner_id": 0x7B,
            "owner_label": "0x7B (KydrogNPC_Ambush)",
            "slots": k_slots,
            "tiles": None,
            "self_exempt": {0x7B} | set(contracts.get("kydrog_ambush_cleared", set())),
        })
        reader_overrides[0x7B] = [("KydrogNPC_AmbushSheet", d_slot, {d_sheet}, None)]

    arr = contracts["eon_owl_arrival"]
    if (
        include_spriteset_bound_hooks
        and scope == "ow"
        and context_id == arr["area"]
        and blockset_id == arr["spriteset"]
        and 0x0A in spr_ids
    ):
        writers.append({
            "writer": "EonOwl_ArrivalSheet",
            "owner_id": 0x0A,
            "owner_label": "0x0A (EonOwl_ArrivalSheet)",
            "slots": {arr["slot"]: arr["sheet"]},
            "tiles": None,
            "self_exempt": {0x0A},
        })

    if scope == "ow" and context_id == 0x81 and 0xF1 not in spr_ids:
        writers.append({
            "writer": "ApplyKorokSpriteSheets",
            "owner_id": None,
            "owner_label": "OW_0x81_KorokAreaHook",
            "slots": {sl: -1 for sl in contracts["korok_slots"]},
            "tiles": None,
            "self_exempt": {0xF1},
        })

    if (
        scope == "ow"
        and context_id in cssc._get_sea_zora_cast_ow_areas(contracts)
        and 0xB8 in spr_ids
    ):
        writers.append({
            "writer": "SeaZoraCast_EnsureVram",
            "owner_id": 0xB8,
            "owner_label": "0xB8 (SeaZoraCast)",
            "slots": {1: -1},
            "tiles": None,
            "self_exempt": {0xB8},
        })

    for dyn_id in sorted(spr_ids):
        dyn = cssc.DYNAMIC_VRAM_SPRITES.get(dyn_id)
        if dyn is None:
            dyn = cssc._resolve_dynamic_vram_override(
                dyn_id, scope, context_id, phase, blockset_id, sheets, contracts
            )
        if dyn is None:
            continue
        vram_slots = set(dyn.get("vram_slots", set()))
        full_slots = set(dyn.get("full_slots", set()))
        if dyn_id == 0xA9:
            vram_slots |= set(contracts.get("wolfos_slots", {2, 3}))
            full_slots |= set(contracts.get("wolfos_slots", {2, 3}))
        elif dyn_id == 0xF1:
            vram_slots |= set(contracts.get("korok_slots", {0, 1, 2}))
            full_slots |= set(contracts.get("korok_slots", {0, 1, 2}))

        if not vram_slots:
            continue

        tiles = dyn.get("tiles")
        is_boss_dma = bool(dyn.get("boss_dma"))
        sub_slots = vram_slots - full_slots
        if full_slots or is_boss_dma or not tiles:
            target_full = vram_slots if (is_boss_dma or not tiles) else full_slots
            writers.append({
                "writer": f"{dyn['name']} ({'boss DMA' if is_boss_dma else 'full-slot dynamic VRAM'})",
                "owner_id": dyn_id,
                "owner_label": f"0x{dyn_id:02X} ({dyn['name']})",
                "slots": {sl: -1 for sl in sorted(target_full)},
                "tiles": None,
                "self_exempt": {dyn_id},
            })
        if tiles and not is_boss_dma and sub_slots:
            writers.append({
                "writer": f"{dyn['name']} (sub-slot NMI tiles)",
                "owner_id": dyn_id,
                "owner_label": f"0x{dyn_id:02X} ({dyn['name']})",
                "slots": {sl: -1 for sl in sorted(sub_slots)},
                "tiles": set(tiles),
                "self_exempt": {dyn_id},
            })

    return writers, reader_overrides


def _writers_conflict_on_slot(
    w1: dict[str, Any],
    w2: dict[str, Any],
    slot: int,
) -> tuple[bool, list[int] | None]:
    """Check whether two runtime VRAM writers collide on `slot`."""
    if w1["owner_id"] is not None and w1["owner_id"] == w2["owner_id"]:
        return False, None
    if w1["owner_id"] in w2["self_exempt"] or w2["owner_id"] in w1["self_exempt"]:
        return False, None
    sh1 = w1["slots"][slot]
    sh2 = w2["slots"][slot]
    if sh1 is not None and sh2 is not None and sh1 >= 0 and sh1 == sh2:
        return False, None
    t1 = w1["tiles"]
    t2 = w2["tiles"]
    if t1 is not None and t2 is not None:
        overlap = sorted(t1 & t2)
        if not overlap:
            return False, None
        return True, overlap
    return True, None


def _writer_conflicts_with_reader(
    writer: dict[str, Any],
    reader_sid: int,
    slot: int,
    allowed_sheets: set[int],
    reader_tiles: set[int] | None,
) -> tuple[bool, list[int] | None]:
    """Check whether a runtime VRAM writer clobbers a static-sheet reader on `slot`."""
    if reader_sid in writer["self_exempt"]:
        return False, None
    if slot not in writer["slots"]:
        return False, None
    new_sheet = writer["slots"][slot]
    if new_sheet is not None and new_sheet >= 0 and new_sheet in allowed_sheets:
        return False, None
    w_tiles = writer["tiles"]
    if w_tiles is not None and reader_tiles is not None:
        overlap = sorted(w_tiles & reader_tiles)
        if not overlap:
            return False, None
        return True, overlap
    return True, None


def _sprite_options_for_context(
    sid: int,
    scope: str,
    context_id: int,
    phase: int,
    blockset_id: int,
    sheets: list[int] | None,
    contracts: dict[str, Any],
    reader_overrides: dict[int, list[tuple[str, int, set[int], set[int] | None]]],
) -> dict[str, Any]:
    """Return resolved classification and `(slot, allowed_sheets, specific_tiles)` options for `sid`."""
    if sid in reader_overrides:
        opts = []
        for label, sl, allowed, s_tiles in reader_overrides[sid]:
            opts.append({
                "label": label,
                "slot": sl,
                "allowed_sheets": set(allowed),
                "specific_tiles": set(s_tiles) if s_tiles is not None else None,
                "is_alt": False,
            })
        return {"kind": "static_sheet", "name": opts[0]["label"], "options": opts}

    if sid in cssc.PAGE0_INDEPENDENT_SPRITES:
        return {"kind": "page0", "name": cssc.PAGE0_INDEPENDENT_SPRITES[sid], "options": []}
    dyn = cssc.DYNAMIC_VRAM_SPRITES.get(sid)
    if dyn is None:
        dyn = cssc._resolve_dynamic_vram_override(
            sid, scope, context_id, phase, blockset_id, sheets, contracts
        )
    if dyn is not None:
        read_opts = []
        for rslot in sorted(dyn.get("reads_slots", set())):
            # If a future dynamic_vram entry also reads a static sheet via shadowed_static_rule
            srule = cssc.SPRITE_SHEET_RULES.get(sid)
            if srule and srule["slot"] == rslot:
                read_opts.append({
                    "label": dyn["name"],
                    "slot": rslot,
                    "allowed_sheets": set(srule["sheets"]),
                    "specific_tiles": cssc._specific_tiles_for_sprite(sid, rslot, scope, context_id, blockset_id),
                    "is_alt": False,
                })
        return {"kind": "dynamic_vram", "name": dyn["name"], "options": read_opts, "dynamic_vram": dyn}

    resolved = cssc._resolve_sprite_requirement(
        sid, scope, context_id, phase, blockset_id, sheets, contracts
    )
    if resolved is None:
        return {"kind": "exempt", "name": sprite_display_name(sid), "options": []}
    label, slot, allowed, alt = resolved
    if slot < 0:
        return {"kind": "unmapped", "name": sprite_display_name(sid), "options": []}

    opts = [
        {
            "label": label,
            "slot": slot,
            "allowed_sheets": set(allowed),
            "specific_tiles": cssc._specific_tiles_for_sprite(sid, slot, scope, context_id, blockset_id),
            "is_alt": False,
        }
    ]
    if alt is not None:
        alt_slot, alt_allowed = alt
        opts.append({
            "label": label,
            "slot": alt_slot,
            "allowed_sheets": set(alt_allowed),
            "specific_tiles": cssc._specific_tiles_for_sprite(sid, alt_slot, scope, context_id, blockset_id),
            "is_alt": True,
        })
    return {"kind": "static_sheet", "name": label, "options": opts}


def evaluate_blockset(
    *,
    blockset_id: int,
    sheets: list[int],
    sprite_ids: list[int],
    scope: str,
    context_id: int,
    phase: int,
    contracts: dict[str, Any],
    custom_spr_sheets: set[int],
    sheet_worlds: dict[int, set[int]],
    oosg_info: dict[str, Any] | None = None,
    allow_empty_blockset: bool = False,
) -> dict[str, Any]:
    """Evaluate whether a single SpriteBlockset entry can host `sprite_ids` cleanly."""
    if scope == "dungeon":
        world_id: int | None = 3
        header_ss = (
            0x22
            if (context_id == 0x00C9 and blockset_id == 0x22)
            else (blockset_id - 0x40 if blockset_id >= 0x40 else blockset_id)
        )
    else:
        world_id = cssc._world_id_for_ow(context_id) if context_id >= 0 else 0
        header_ss = blockset_id

    is_all_zero = all(x == 0 for x in sheets)
    format_errors = cssc._check_sheet_format(
        sheets, custom_spr_sheets, world_id, sheet_worlds, oosg_info
    )
    spr_set = set(sprite_ids)
    eff_sheets = cssc._compute_effective_sheets(
        sheets, scope, context_id, blockset_id, spr_set, contracts
    )
    eff_format_errors = cssc._check_sheet_format(
        eff_sheets, custom_spr_sheets, world_id, sheet_worlds, oosg_info
    )

    writers, reader_overrides = _build_runtime_writers(
        spr_set, scope, context_id, blockset_id, contracts,
        phase=phase, sheets=eff_sheets, include_spriteset_bound_hooks=True,
    )

    writer_conflicts: list[dict[str, Any]] = []
    for i in range(len(writers)):
        for j in range(i + 1, len(writers)):
            w1, w2 = writers[i], writers[j]
            for sl in sorted(set(w1["slots"]) & set(w2["slots"])):
                bad, overlap = _writers_conflict_on_slot(w1, w2, sl)
                if bad:
                    writer_conflicts.append({
                        "kind": "dynamic_vs_dynamic",
                        "slot": sl,
                        "sprite_a": _fmt_hex2(w1["owner_id"]) if w1["owner_id"] is not None else w1["owner_label"],
                        "sprite_a_name": w1["owner_label"],
                        "sprite_b": _fmt_hex2(w2["owner_id"]) if w2["owner_id"] is not None else w2["owner_label"],
                        "sprite_b_name": w2["owner_label"],
                        **({"overlapping_tiles": [_fmt_hex2(t) for t in overlap]} if overlap else {}),
                        "reason": (
                            f"{w1['writer']} and {w2['writer']} both write Slot {sl}"
                            + (
                                f" overlapping tiles {', '.join(_fmt_hex2(t) for t in overlap)}"
                                if overlap
                                else " (full-slot / non-carved dynamic VRAM)"
                            )
                        ),
                    })

    assignments: list[dict[str, Any]] = []
    unsatisfied: list[dict[str, Any]] = []
    tile_carvings: list[dict[str, Any]] = []

    for sid in sprite_ids:
        info = _sprite_options_for_context(
            sid, scope, context_id, phase, blockset_id, sheets, contracts, reader_overrides
        )
        kind = info["kind"]
        name = info["name"]

        if kind in ("page0", "exempt"):
            assignments.append({
                "sprite_id": _fmt_hex2(sid),
                "name": name,
                "kind": kind,
                "slot": None,
                "sheet": None,
            })
            continue

        if kind == "unmapped":
            unsatisfied.append({
                "sprite_id": _fmt_hex2(sid),
                "name": name,
                "reason": "unmapped_sprite",
                "options": [],
            })
            continue

        if kind == "dynamic_vram" and not info["options"]:
            dyn_spec = info.get("dynamic_vram") or cssc.DYNAMIC_VRAM_SPRITES[sid]
            dyn_w = [w for w in writers if w["owner_id"] == sid]
            used_slots = sorted({sl for w in dyn_w for sl in w["slots"]})
            tiles = dyn_spec.get("tiles")
            assignments.append({
                "sprite_id": _fmt_hex2(sid),
                "name": name,
                "kind": "dynamic_vram",
                "vram_slots": used_slots,
                "sub_slot_tiles_count": len(tiles) if (tiles and not dyn_spec.get("boss_dma")) else None,
            })
            continue

        # Static-sheet sprite (or dynamic_vram with static reads_slots)
        chosen: dict[str, Any] | None = None
        chosen_carvings: list[dict[str, Any]] = []
        option_failures: list[dict[str, Any]] = []

        for opt in info["options"]:
            sl = opt["slot"]
            allowed = opt["allowed_sheets"]
            s_tiles = opt["specific_tiles"]
            loaded_sh = eff_sheets[sl]
            # Note: `sheets[sl]` vs `eff_sheets[sl]` - check `eff_sheets[sl] in allowed`
            if loaded_sh not in allowed:
                option_failures.append({
                    "slot": sl,
                    "is_alt": opt["is_alt"],
                    "failure": "sheet_mismatch",
                    "loaded_sheet": _fmt_hex2(loaded_sh),
                    "expected_sheets": [_fmt_hex2(x) for x in sorted(allowed)],
                })
                continue

            vram_clashes = []
            opt_carvings = []
            for w in writers:
                if sl not in w["slots"] or sid in w["self_exempt"]:
                    continue
                bad, overlap = _writer_conflicts_with_reader(w, sid, sl, allowed, s_tiles)
                if bad:
                    vram_clashes.append({
                        "writer": w["writer"],
                        "owner": w["owner_label"],
                        **({"overlapping_tiles": [_fmt_hex2(t) for t in overlap]} if overlap else {}),
                    })
                elif w["tiles"] is not None and s_tiles is not None:
                    opt_carvings.append({
                        "slot": sl,
                        "static_sprite": f"{_fmt_hex2(sid)} ({name})",
                        "dynamic_writer": w["owner_label"],
                        "static_tiles_count": len(s_tiles),
                        "dynamic_tiles_count": len(w["tiles"]),
                    })

            if vram_clashes:
                option_failures.append({
                    "slot": sl,
                    "is_alt": opt["is_alt"],
                    "failure": "runtime_vram_collision",
                    "loaded_sheet": _fmt_hex2(loaded_sh),
                    "expected_sheets": [_fmt_hex2(x) for x in sorted(allowed)],
                    "clashes": vram_clashes,
                })
                continue

            chosen = {
                "sprite_id": _fmt_hex2(sid),
                "name": name,
                "kind": kind,
                "slot": sl,
                "sheet": _fmt_hex2(loaded_sh),
                "used_alt_slot": bool(opt["is_alt"]),
            }
            chosen_carvings = opt_carvings
            break

        if chosen is not None:
            assignments.append(chosen)
            tile_carvings.extend(chosen_carvings)
        else:
            unsatisfied.append({
                "sprite_id": _fmt_hex2(sid),
                "name": name,
                "reason": "no_valid_slot_in_spriteset",
                "option_failures": option_failures,
            })

    valid_format = not format_errors and not eff_format_errors and (not is_all_zero or allow_empty_blockset)
    compatible = valid_format and not writer_conflicts and not unsatisfied

    return {
        "scope": scope,
        "spriteset_id": _fmt_hex2(header_ss),
        "spriteset_int": header_ss,
        "blockset_id": _fmt_hex2(blockset_id),
        "blockset_int": blockset_id,
        "loaded_sheets": [_fmt_hex2(x) for x in sheets],
        "effective_sheets": [_fmt_hex2(x) for x in eff_sheets],
        "is_empty_blockset": is_all_zero,
        "format_errors": format_errors or eff_format_errors,
        "valid_format": valid_format,
        "compatible": compatible,
        "assignments": assignments,
        "tile_carvings": tile_carvings,
        "writer_conflicts": writer_conflicts,
        "unsatisfied_sprites": unsatisfied,
    }


def _solve_intrinsic_conflicts(
    *,
    sprite_ids: list[int],
    scope: str,
    context_id: int,
    phase: int,
    contracts: dict[str, Any],
) -> dict[str, Any]:
    """Find the minimum-conflict slot assignment across `sprite_ids` independent of existing blocksets.

    Evaluates all `2^k` primary/alt slot combinations (`k <= 24` in practice) to determine:
      - Whether a theoretical 4-slot `[Slot0, Slot1, Slot2, Slot3]` sheet tuple exists with
        ZERO conflicts (meaning the failure is a spriteset catalog gap rather than an
        impossible sprite combination), OR
      - The smallest unavoidable set of pairwise `(sprite_a, sprite_b, slot)` conflicts.
    """
    spr_set = set(sprite_ids)
    # Build context writers that fire regardless of spriteset ID.
    writers, reader_overrides = _build_runtime_writers(
        spr_set, scope, context_id, -1, contracts,
        phase=phase, sheets=None, include_spriteset_bound_hooks=False,
    )

    fixed_conflicts: list[dict[str, Any]] = []
    for i in range(len(writers)):
        for j in range(i + 1, len(writers)):
            w1, w2 = writers[i], writers[j]
            for sl in sorted(set(w1["slots"]) & set(w2["slots"])):
                bad, overlap = _writers_conflict_on_slot(w1, w2, sl)
                if bad:
                    fixed_conflicts.append({
                        "kind": "dynamic_vs_dynamic",
                        "slot": sl,
                        "sprite_a": _fmt_hex2(w1["owner_id"]) if w1["owner_id"] is not None else w1["owner_label"],
                        "sprite_a_name": w1["owner_label"],
                        "sprite_b": _fmt_hex2(w2["owner_id"]) if w2["owner_id"] is not None else w2["owner_label"],
                        "sprite_b_name": w2["owner_label"],
                        **({"overlapping_tiles": [_fmt_hex2(t) for t in overlap]} if overlap else {}),
                        "reason": (
                            f"{w1['owner_label']} and {w2['owner_label']} both write dynamic VRAM to Slot {sl}"
                            + (
                                f" (overlapping tiles: {', '.join(_fmt_hex2(t) for t in overlap)})"
                                if overlap
                                else " (full-slot / non-disjoint DMA)"
                            )
                        ),
                    })

    choice_Static: list[tuple[int, str, list[dict[str, Any]]]] = []
    for sid in sprite_ids:
        # Collect union of normal options + any context-specific blockset-bound override options
        base_info = _sprite_options_for_context(
            sid, scope, context_id, phase, -1, None, contracts, reader_overrides
        )
        if base_info["kind"] == "unmapped":
            fixed_conflicts.append({
                "kind": "unmapped_sprite",
                "slot": -1,
                "sprite_a": _fmt_hex2(sid),
                "sprite_a_name": base_info["name"],
                "sprite_b": None,
                "sprite_b_name": None,
                "reason": f"0x{sid:02X} ({base_info['name']}) has no sprite_requirements mapping",
            })
            continue

        opts = list(base_info["options"])
        # Also include spriteset-gated overrides when context_id matches (e.g. Room 0x00A8/0x00A9 ss=0x4A, OW 0x40 ss=0x18)
        for cand_ss in (0x18, 0x4A, 0x51):
            extra_info = _sprite_options_for_context(
                sid, scope, context_id, phase, cand_ss, None, contracts, reader_overrides
            )
            for eopt in extra_info["options"]:
                if not any(
                    o["slot"] == eopt["slot"] and o["allowed_sheets"] == eopt["allowed_sheets"]
                    for o in opts
                ):
                    opts.append({**eopt, "requires_blockset": cand_ss})

        if opts:
            choice_Static.append((sid, base_info["name"], opts))

    best_conflicts: list[dict[str, Any]] | None = None
    best_template: list[set[int] | None] | None = None

    def _evaluate_choice(chosen_opts: list[tuple[int, str, dict[str, Any]]]) -> tuple[list[dict[str, Any]], list[set[int] | None]]:
        pair_conflicts: list[dict[str, Any]] = []
        by_slot: dict[int, list[tuple[int, str, dict[str, Any]]]] = {0: [], 1: [], 2: [], 3: []}
        for sid, sname, opt in chosen_opts:
            by_slot[opt["slot"]].append((sid, sname, opt))

        slot_intersections: list[set[int] | None] = [None, None, None, None]

        for sl in range(4):
            items = by_slot[sl]
            if items:
                common = set(items[0][2]["allowed_sheets"])
                for _, _, opt in items[1:]:
                    common &= opt["allowed_sheets"]
                slot_intersections[sl] = common

                if not common:
                    # Identify pairwise disjoint static sprites on `sl`
                    found_pair = False
                    for idx_a in range(len(items)):
                        for idx_b in range(idx_a + 1, len(items)):
                            sid_a, name_a, opt_a = items[idx_a]
                            sid_b, name_b, opt_b = items[idx_b]
                            if opt_a["allowed_sheets"].isdisjoint(opt_b["allowed_sheets"]):
                                found_pair = True
                                sh_a = "/".join(_fmt_hex2(x) for x in sorted(opt_a["allowed_sheets"]))
                                sh_b = "/".join(_fmt_hex2(x) for x in sorted(opt_b["allowed_sheets"]))
                                pair_conflicts.append({
                                    "kind": "static_vs_static",
                                    "slot": sl,
                                    "sprite_a": _fmt_hex2(sid_a),
                                    "sprite_a_name": name_a,
                                    "sprite_b": _fmt_hex2(sid_b),
                                    "sprite_b_name": name_b,
                                    "sprite_a_sheets": [_fmt_hex2(x) for x in sorted(opt_a["allowed_sheets"])],
                                    "sprite_b_sheets": [_fmt_hex2(x) for x in sorted(opt_b["allowed_sheets"])],
                                    "reason": (
                                        f"0x{sid_a:02X} ({name_a}) and 0x{sid_b:02X} ({name_b}) "
                                        f"fight over Slot {sl}: disjoint static sheets ({sh_a} vs {sh_b})"
                                    ),
                                })
                    if not found_pair:
                        # 3-way empty intersection where every pair overlaps (rare)
                        names = ", ".join(f"0x{s:02X} ({n})" for s, n, _ in items)
                        pair_conflicts.append({
                            "kind": "static_multiway",
                            "slot": sl,
                            "sprite_a": _fmt_hex2(items[0][0]),
                            "sprite_a_name": items[0][1],
                            "sprite_b": _fmt_hex2(items[1][0]),
                            "sprite_b_name": items[1][1],
                            "reason": f"No single sheet satisfies all Slot {sl} static sprites ({names})",
                        })

            # Check runtime writers vs static items on `sl`
            for w in writers:
                if sl not in w["slots"]:
                    continue
                for sid_s, name_s, opt_s in items:
                    bad, overlap = _writer_conflicts_with_reader(
                        w, sid_s, sl, opt_s["allowed_sheets"], opt_s["specific_tiles"]
                    )
                    if bad:
                        sh_s = "/".join(_fmt_hex2(x) for x in sorted(opt_s["allowed_sheets"]))
                        if overlap:
                            detail = (
                                f"overlapping Page-1 tiles {', '.join(_fmt_hex2(t) for t in overlap)} "
                                f"on Slot {sl}"
                            )
                        elif w["tiles"] is not None and opt_s["specific_tiles"] is None:
                            detail = (
                                f"{w['writer']} writes {len(w['tiles'])} tiles into Slot {sl} while "
                                f"0x{sid_s:02X} ({name_s}, sheet {sh_s}) has uncarved whole-slot OAM rules"
                            )
                        else:
                            detail = (
                                f"{w['writer']} overwrites Slot {sl} while "
                                f"0x{sid_s:02X} ({name_s}) requires static sheet {sh_s}"
                            )
                        pair_conflicts.append({
                            "kind": "dynamic_vs_static",
                            "slot": sl,
                            "sprite_a": _fmt_hex2(w["owner_id"]) if w["owner_id"] is not None else w["owner_label"],
                            "sprite_a_name": w["owner_label"],
                            "sprite_b": _fmt_hex2(sid_s),
                            "sprite_b_name": name_s,
                            **({"overlapping_tiles": [_fmt_hex2(t) for t in overlap]} if overlap else {}),
                            "sprite_b_sheets": [_fmt_hex2(x) for x in sorted(opt_s["allowed_sheets"])],
                            "reason": (
                                f"{w['owner_label']} and 0x{sid_s:02X} ({name_s}) fight over Slot {sl}: {detail}"
                            ),
                        })

        return fixed_conflicts + pair_conflicts, slot_intersections

    cur_chosen: list[tuple[int, str, dict[str, Any]]] = []

    def _dfs(idx: int) -> None:
        nonlocal best_conflicts, best_template
        if best_conflicts is not None and len(best_conflicts) == len(fixed_conflicts):
            return
        if idx == len(choice_Static):
            confs, tmpl = _evaluate_choice(cur_chosen)
            if best_conflicts is None or len(confs) < len(best_conflicts):
                best_conflicts = confs
                best_template = tmpl
            return
        sid, sname, opts = choice_Static[idx]
        for opt in opts:
            cur_chosen.append((sid, sname, opt))
            _dfs(idx + 1)
            cur_chosen.pop()

    _dfs(0)
    assert best_conflicts is not None and best_template is not None

    synthesized_template: dict[str, list[str] | str] = {}
    for sl in range(4):
        cset = best_template[sl]
        if cset is None:
            w_on_sl = [w["owner_label"] for w in writers if sl in w["slots"] and w["tiles"] is None]
            if w_on_sl:
                synthesized_template[f"slot_{sl}"] = f"<dynamic:{'+'.join(w_on_sl)}>"
            else:
                synthesized_template[f"slot_{sl}"] = "<any>"
        elif cset:
            synthesized_template[f"slot_{sl}"] = [_fmt_hex2(x) for x in sorted(cset)]
        else:
            synthesized_template[f"slot_{sl}"] = "<CONFLICT>"

    return {
        "intrinsically_compatible": len(best_conflicts) == 0,
        "smallest_intrinsic_conflicts": best_conflicts,
        "required_slot_sheets": synthesized_template,
    }


def _summarize_closest_blocksets(
    evaluations: list[dict[str, Any]],
    *,
    current_blockset_id: int | None = None,
    limit: int = 3,
) -> list[dict[str, Any]]:
    """Rank valid-format candidate spritesets by fewest total failures to show nearest existing options."""
    valid_evals = [e for e in evaluations if e["valid_format"]]
    if not valid_evals:
        return []

    def _rank_key(ev: dict[str, Any]) -> tuple[int, int, int]:
        total_bad = len(ev["unsatisfied_sprites"]) + len(ev["writer_conflicts"])
        is_not_current = 0 if (current_blockset_id is not None and ev["blockset_int"] == current_blockset_id) else 1
        return (total_bad, is_not_current, ev["blockset_int"])

    ranked = sorted(valid_evals, key=_rank_key)
    out: list[dict[str, Any]] = []
    for ev in ranked[:limit]:
        # Identify which satisfied sprite(s) in this spriteset currently occupy the slot(s) needed by unsatisfied sprites
        slot_holders: dict[int, list[str]] = {0: [], 1: [], 2: [], 3: []}
        for asg in ev["assignments"]:
            if asg.get("slot") is not None:
                slot_holders[int(asg["slot"])].append(f"{asg['sprite_id']} ({asg['name']})")
            for sl in asg.get("vram_slots", ()):
                slot_holders[int(sl)].append(f"{asg['sprite_id']} ({asg['name']} [dynamic])")

        slot_fights = []
        for uns in ev["unsatisfied_sprites"]:
            for ofail in uns.get("option_failures", ()):
                sl = int(ofail["slot"])
                slot_fights.append({
                    "unsatisfied_sprite": f"{uns['sprite_id']} ({uns['name']})",
                    "slot": sl,
                    "used_alt_option": bool(ofail.get("is_alt")),
                    "failure": ofail["failure"],
                    "loaded_sheet": ofail.get("loaded_sheet"),
                    "expected_sheets": ofail.get("expected_sheets", []),
                    "co_present_holders_on_slot": slot_holders.get(sl, []),
                    **(
                        {"clashes": ofail["clashes"]}
                        if "clashes" in ofail
                        else {}
                    ),
                })

        out.append({
            "spriteset_id": ev["spriteset_id"],
            "blockset_id": ev["blockset_id"],
            "effective_sheets": ev["effective_sheets"],
            "is_current_context_spriteset": (
                current_blockset_id is not None and ev["blockset_int"] == current_blockset_id
            ),
            "unsatisfied_count": len(ev["unsatisfied_sprites"]) + len(ev["writer_conflicts"]),
            "satisfied_assignments": [
                a for a in ev["assignments"] if a.get("slot") is not None or a.get("vram_slots")
            ],
            "slot_fights": slot_fights,
            "writer_conflicts": ev["writer_conflicts"],
        })
    return out


def plan_spritesets(
    sprite_ids: list[int] | str,
    *,
    scope: str = "dungeon",
    room_id: int | None = None,
    map_id: int | None = None,
    phase: int | None = None,
    rom: bytes | None = None,
    blocksets: dict[int, list[int]] | None = None,
    requirements_path: Path | None = None,
    include_placed: bool = False,
    allow_empty_blockset: bool = False,
    root: Path = REPO_ROOT,
) -> dict[str, Any]:
    """Plan valid hosting spritesets or compute smallest slot/VRAM conflicts for `sprite_ids`."""
    if room_id is not None and map_id is not None:
        raise ValueError("--room and --map are mutually exclusive")
    if room_id is not None:
        scope = "dungeon"
    elif map_id is not None:
        scope = "ow"
    if scope not in ("dungeon", "ow", "both"):
        raise ValueError(f"invalid scope {scope!r}; expected 'dungeon', 'ow', or 'both'")

    with _temporary_requirements(requirements_path):
        context_info: dict[str, Any] | None = None
        current_blockset_id: int | None = None
        if rom is not None and room_id is not None:
            context_info = read_room_context_from_rom(rom, room_id)
            current_blockset_id = context_info["blockset_id"]
        elif rom is not None and map_id is not None:
            context_info = read_ow_context_from_rom(rom, map_id, phase=phase)
            current_blockset_id = context_info["spr_gfx"]

        parsed_sprites: list[int] = []
        if isinstance(sprite_ids, str):
            if sprite_ids.strip():
                parsed_sprites = parse_sprite_tokens(sprite_ids, root=root)
        elif sprite_ids:
            parsed_sprites = parse_sprite_tokens(list(sprite_ids), root=root)

        if include_placed or not parsed_sprites:
            if context_info is None:
                raise ValueError(
                    "--sprites is required unless --room/--map is paired with a readable ROM"
                )
            for psid in context_info["placed_sprites"]:
                if psid not in parsed_sprites:
                    parsed_sprites.append(psid)

        if not parsed_sprites:
            raise ValueError("target room/map has 0 placed sprites and --sprites was empty")

        if blocksets is None:
            if rom is not None:
                blocksets = load_blocksets_from_rom(rom)
            elif DEFAULT_INVENTORY_JSON.is_file():
                blocksets = load_blocksets_from_inventory_json(DEFAULT_INVENTORY_JSON)
            else:
                raise ValueError("no SpriteBlockset source provided (pass rom, blocksets, or inventory JSON)")

        contracts = cssc.parse_runtime_vram_contracts(root)
        custom_spr_sheets = cssc.load_custom_3bpp_sprite_sheets(root)
        sheet_worlds = cssc.load_custom_3bpp_sprite_sheet_worlds(root)
        oosg_info = None
        if rom is not None:
            oosg_info = cssc._decode_oosg_header(rom)
            if oosg_info is not None and oosg_info["window_bank_pc"] >= 0:
                wb = oosg_info["window_bank_pc"]
                oosg_info["bank_bytes"] = rom[wb : wb + oosg_info["stride"]]

        eff_phase = phase if phase is not None else (context_info["phase"] if context_info and "phase" in context_info else -1)

        primary_scope = "dungeon" if scope in ("dungeon", "both") else "ow"
        primary_cid = room_id if room_id is not None else (map_id if map_id is not None else -1)
        primary_phase = eff_phase if primary_scope == "ow" else -1
        ctx_sheets = (
            context_info["loaded_sheets"]
            if context_info and "loaded_sheets" in context_info
            else None
        )

        requested_meta = []
        for sid in parsed_sprites:
            entry = cssc.SPRITE_REQUIREMENTS_BY_ID.get(sid)
            ctx_dyn = (
                cssc._resolve_dynamic_vram_override(
                    sid,
                    primary_scope,
                    primary_cid,
                    primary_phase,
                    current_blockset_id if current_blockset_id is not None else -1,
                    ctx_sheets,
                    contracts,
                )
                if sid not in cssc.DYNAMIC_VRAM_SPRITES and scope != "both"
                else None
            )
            if ctx_dyn is not None:
                kind = "dynamic_vram"
            else:
                kind = entry.get("kind", "static_sheet") if entry else (
                    "page0" if sid in cssc.PAGE0_INDEPENDENT_SPRITES
                    else "dynamic_vram" if sid in cssc.DYNAMIC_VRAM_SPRITES
                    else "static_sheet" if sid in cssc.SPRITE_SHEET_RULES
                    else "unmapped"
                )
            rec: dict[str, Any] = {
                "id": _fmt_hex2(sid),
                "id_int": sid,
                "name": ctx_dyn["name"] if ctx_dyn is not None else sprite_display_name(sid),
                "kind": kind,
            }
            if kind == "dynamic_vram":
                dv = ctx_dyn if ctx_dyn is not None else cssc.DYNAMIC_VRAM_SPRITES[sid]
                rec["vram_slots"] = sorted(dv.get("vram_slots", set()))
                if dv.get("full_slots"):
                    rec["full_slots"] = sorted(dv["full_slots"])
                if dv.get("boss_dma"):
                    rec["boss_dma"] = True
                if dv.get("tiles") and not dv.get("boss_dma"):
                    rec["sub_slot_tiles"] = len(dv["tiles"])
            requested_meta.append(rec)

        def _candidates_for_scope(sc: str) -> list[int]:
            if sc == "dungeon":
                cands = [bid for bid in sorted(blocksets) if 0x40 <= bid < cssc.MAX_VALID_SPRITE_BLOCKSET]
                if room_id == 0x00C9 and 0x22 in blocksets:
                    cands = [0x22] + cands
                return cands
            # OW uses 0x00..0x3F primarily (and checks up to 0x8F only if explicitly present in current context)
            cands = [bid for bid in sorted(blocksets) if 0x00 <= bid < 0x40]
            if current_blockset_id is not None and current_blockset_id in blocksets and current_blockset_id not in cands:
                cands.append(current_blockset_id)
                cands.sort()
            return cands

        scopes_to_run = ["dungeon", "ow"] if scope == "both" else [scope]
        all_evaluations: list[dict[str, Any]] = []
        compatible_hosts: list[dict[str, Any]] = []

        for sc in scopes_to_run:
            cid = room_id if (sc == "dungeon" and room_id is not None) else (
                map_id if (sc == "ow" and map_id is not None) else -1
            )
            ph = eff_phase if sc == "ow" else -1
            for bid in _candidates_for_scope(sc):
                ev = evaluate_blockset(
                    blockset_id=bid,
                    sheets=blocksets[bid],
                    sprite_ids=parsed_sprites,
                    scope=sc,
                    context_id=cid,
                    phase=ph,
                    contracts=contracts,
                    custom_spr_sheets=custom_spr_sheets,
                    sheet_worlds=sheet_worlds,
                    oosg_info=oosg_info,
                    allow_empty_blockset=allow_empty_blockset,
                )
                all_evaluations.append(ev)
                if ev["compatible"]:
                    compatible_hosts.append({
                        "scope": ev["scope"],
                        "spriteset_id": ev["spriteset_id"],
                        "spriteset_int": ev["spriteset_int"],
                        "blockset_id": ev["blockset_id"],
                        "blockset_int": ev["blockset_int"],
                        "loaded_sheets": ev["loaded_sheets"],
                        "effective_sheets": ev["effective_sheets"],
                        "is_current_context_spriteset": (
                            current_blockset_id is not None and ev["blockset_int"] == current_blockset_id
                        ),
                        "assignments": ev["assignments"],
                        "tile_carvings": ev["tile_carvings"],
                    })

        intrinsic = _solve_intrinsic_conflicts(
            sprite_ids=parsed_sprites,
            scope=primary_scope,
            context_id=primary_cid,
            phase=primary_phase,
            contracts=contracts,
        )

        current_eval: dict[str, Any] | None = None
        if current_blockset_id is not None:
            for ev in all_evaluations:
                if ev["blockset_int"] == current_blockset_id:
                    current_eval = ev
                    break

        if compatible_hosts:
            status = "HOST_FOUND"
        elif not intrinsic["intrinsically_compatible"]:
            status = "INTRINSIC_CONFLICT"
        else:
            status = "CATALOG_GAP"

        closest = [] if compatible_hosts else _summarize_closest_blocksets(
            all_evaluations, current_blockset_id=current_blockset_id, limit=3
        )

        return {
            "schema": SPRITESET_PLAN_SCHEMA,
            "status": status,
            "scope": scope,
            "context": {
                "room_id": _fmt_hex4(room_id) if room_id is not None else None,
                "map_id": _fmt_hex2(map_id) if map_id is not None else None,
                "phase": eff_phase if map_id is not None else None,
                "current_spriteset": (
                    _fmt_hex2(context_info["room_spriteset"])
                    if context_info and "room_spriteset" in context_info
                    else (_fmt_hex2(context_info["spr_gfx"]) if context_info and "spr_gfx" in context_info else None)
                ),
                "current_blockset": _fmt_hex2(current_blockset_id) if current_blockset_id is not None else None,
                "current_loaded_sheets": (
                    [_fmt_hex2(x) for x in context_info["loaded_sheets"]]
                    if context_info and "loaded_sheets" in context_info
                    else None
                ),
                "current_compatible": current_eval["compatible"] if current_eval is not None else None,
            },
            "requested_sprites": requested_meta,
            "compatible_spritesets": compatible_hosts,
            "intrinsic_analysis": intrinsic,
            "closest_existing_spritesets": closest,
        }


def format_plan_text(plan: dict[str, Any]) -> str:
    """Render a concise, human-readable summary of a `plan_spritesets` result."""
    lines: list[str] = []
    ctx = plan["context"]
    ctx_parts = [f"scope={plan['scope']}"]
    if ctx.get("room_id"):
        ctx_parts.append(f"room={ctx['room_id']}")
    if ctx.get("map_id"):
        ctx_parts.append(f"map={ctx['map_id']} (phase={ctx['phase']})")
    if ctx.get("current_spriteset"):
        compat_tag = "OK" if ctx.get("current_compatible") else "FAIL"
        ctx_parts.append(
            f"current={ctx['current_spriteset']} (blockset {ctx['current_blockset']} "
            f"[{', '.join(ctx['current_loaded_sheets'] or [])}], {compat_tag})"
        )

    spr_desc = ", ".join(
        f"{s['id']} {s['name']} [{s['kind']}]" for s in plan["requested_sprites"]
    )
    lines.append(f"Spriteset Plan ({', '.join(ctx_parts)})")
    lines.append(f"Requested ({len(plan['requested_sprites'])}): {spr_desc}")
    lines.append(f"Status: {plan['status']}")

    hosts = plan["compatible_spritesets"]
    if hosts:
        lines.append(f"Compatible existing spritesets ({len(hosts)}):")
        for h in hosts:
            cur_mark = " *CURRENT*" if h.get("is_current_context_spriteset") else ""
            lbl = (
                f"dungeon ss={h['spriteset_id']} (blockset {h['blockset_id']})"
                if h["scope"] == "dungeon"
                else f"ow spr_gfx={h['spriteset_id']}"
            )
            sheets_s = ", ".join(h["effective_sheets"])
            slot_bits = []
            for a in h["assignments"]:
                if a.get("slot") is not None:
                    alt_s = " [alt]" if a.get("used_alt_slot") else ""
                    slot_bits.append(f"{a['sprite_id']}->S{a['slot']}({a['sheet']}){alt_s}")
                elif a.get("vram_slots"):
                    tiles_n = a.get("sub_slot_tiles_count")
                    t_s = f",{tiles_n}t" if tiles_n else ",full"
                    slot_bits.append(f"{a['sprite_id']}->dynS{a['vram_slots']}{t_s}")
            carve_s = ""
            if h["tile_carvings"]:
                carve_pairs = ", ".join(
                    f"S{c['slot']}({c['static_sprite']} + {c['dynamic_writer']})"
                    for c in h["tile_carvings"]
                )
                carve_s = f" | tile-carved: {carve_pairs}"
            lines.append(f"  - {lbl} [{sheets_s}]{cur_mark}: {', '.join(slot_bits)}{carve_s}")
    else:
        intr = plan["intrinsic_analysis"]
        confs = intr["smallest_intrinsic_conflicts"]
        if confs:
            lines.append(f"Smallest intrinsic slot/VRAM conflicts ({len(confs)}):")
            for c in confs:
                lines.append(f"  - [Slot {c['slot']}] {c['reason']}")
        else:
            tmpl = intr["required_slot_sheets"]
            tmpl_s = ", ".join(
                f"S{sl}={tmpl[f'slot_{sl}']}" for sl in range(4)
            )
            lines.append(
                f"Zero intrinsic pairwise conflicts — catalog gap! Theoretical 4-slot template: {tmpl_s}"
            )

        if plan["closest_existing_spritesets"]:
            lines.append("Closest existing spritesets:")
            for cl in plan["closest_existing_spritesets"]:
                cur_mark = " *CURRENT*" if cl.get("is_current_context_spriteset") else ""
                sheets_s = ", ".join(cl["effective_sheets"])
                lines.append(
                    f"  - ss={cl['spriteset_id']} (blockset {cl['blockset_id']}) [{sheets_s}]{cur_mark} "
                    f"(unsatisfied={cl['unsatisfied_count']}):"
                )
                for sf in cl["slot_fights"]:
                    holders = (
                        f"held by {', '.join(sf['co_present_holders_on_slot'])}"
                        if sf["co_present_holders_on_slot"]
                        else f"loads {sf['loaded_sheet']}"
                    )
                    exp_s = "/".join(sf["expected_sheets"])
                    lines.append(
                        f"      * {sf['unsatisfied_sprite']} needs Slot {sf['slot']} ({exp_s}), "
                        f"but Slot {sf['slot']} {holders} [{sf['failure']}]"
                    )
                for wc in cl["writer_conflicts"]:
                    lines.append(f"      * [Slot {wc['slot']}] {wc['reason']}")

    return "\n".join(lines)


def build_arg_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    ap.add_argument(
        "--sprites",
        type=str,
        default="",
        help="Comma-separated sprite IDs (0x5D, $5D, 93) or names (Roller_Down, DekuLeaf). "
        "Optional when --room/--map is paired with a ROM (plans for that room/map's placed sprites).",
    )
    ctx_group = ap.add_mutually_exclusive_group()
    ctx_group.add_argument(
        "--room",
        type=str,
        default=None,
        help="Dungeon room ID (e.g. 0x008F, $8F, 143) for dungeon context & load-time overrides.",
    )
    ctx_group.add_argument(
        "--map",
        type=str,
        default=None,
        help="Overworld map ID (e.g. 0x40, $80, 0xA6) for OW world-format & area runtime hooks.",
    )
    ap.add_argument(
        "--scope",
        choices=("dungeon", "ow", "both"),
        default="dungeon",
        help="Spriteset search scope when neither --room nor --map is given (default: dungeon).",
    )
    ap.add_argument(
        "--phase",
        type=int,
        choices=(0, 1, 2),
        default=None,
        help="Overworld game phase (0=peacetime, 1=act1, 2=act2) when --map is used.",
    )
    ap.add_argument(
        "--include-placed",
        action="store_true",
        help="Union --sprites with the sprites already placed in --room or --map.",
    )
    ap.add_argument(
        "--rom",
        type=Path,
        default=None,
        help="Optional read-only ROM path (auto-resolves playable cartridge or falls back to gfx_sheet_inventory.json).",
    )
    ap.add_argument(
        "--blocksets-json",
        type=Path,
        default=None,
        help="Optional SpriteBlockset JSON (Docs/Technical/Sheets/gfx_sheet_inventory.json shape) for ROM-free runs.",
    )
    ap.add_argument(
        "--requirements",
        type=Path,
        default=None,
        help="Optional override path for Data/qa/sprite_requirements.json.",
    )
    ap.add_argument(
        "--json",
        action="store_true",
        help="Print structured oracle.spriteset_plan.v1 JSON to stdout.",
    )
    ap.add_argument(
        "--out-json",
        type=Path,
        default=None,
        help="Write structured oracle.spriteset_plan.v1 JSON to file.",
    )
    ap.add_argument(
        "--strict",
        action="store_true",
        help="Exit with code 1 when no existing compatible spriteset can host the requested set.",
    )
    return ap


def main(argv: list[str] | None = None) -> int:
    ap = build_arg_parser()
    args = ap.parse_args(argv)

    try:
        room_id = _parse_int_id(args.room, "--room", lo=0x0000, hi=0x014F) if args.room is not None else None
        map_id = _parse_int_id(args.map, "--map", lo=0x00, hi=0xBF) if args.map is not None else None

        rom_bytes: bytes | None = None
        blocksets: dict[int, list[int]] | None = None
        if args.blocksets_json is not None:
            blocksets = load_blocksets_from_inventory_json(args.blocksets_json)
        if args.rom is not None:
            rom_bytes = args.rom.expanduser().read_bytes()
        elif blocksets is None:
            auto_rom = resolve_default_rom_path(REPO_ROOT)
            if auto_rom is not None:
                rom_bytes = auto_rom.read_bytes()

        plan = plan_spritesets(
            args.sprites,
            scope=args.scope,
            room_id=room_id,
            map_id=map_id,
            phase=args.phase,
            rom=rom_bytes,
            blocksets=blocksets,
            requirements_path=args.requirements,
            include_placed=args.include_placed,
            root=REPO_ROOT,
        )
    except (ValueError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    if args.out_json is not None:
        args.out_json.parent.mkdir(parents=True, exist_ok=True)
        args.out_json.write_text(json.dumps(plan, indent=2) + "\n", encoding="utf-8")

    if args.json:
        print(json.dumps(plan, indent=2))
    else:
        print(format_plan_text(plan))

    if args.strict and not plan["compatible_spritesets"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

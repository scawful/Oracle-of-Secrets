#!/usr/bin/env python3
"""Static Spriteset & Dynamic NMI Slot-Ownership Ledger (Q-SlotOwnership).

Audits all 192 Overworld maps (x 3 GameState phases: p0 < 2, p1 == 2, p2 >= 3)
and 296 Dungeon rooms keyed by `(location, phase, slot 0..3)`, correlating:
  1. Placed ROM sprites & SpriteBlockset sheets ($00DB57 + OW/SW/Tail/UW tables)
  2. Dynamic NMI VRAM uploaders parsed from ASM sources:
       - Slot 1 ($5400-$57FF, CHR $40-$7F):
           WaywardNpc, HylianGuard, GoronCast, MmDeku, SeaZoraCast, MmHms
       - Slot 2 ($5800-$5BFF, CHR $80-$BF):
           DekuLeaf, DekuBaba
       - Slot 3 ($5C00-$5FFF, CHR $C0-$FF):
           PigMoblin, LyraSea, NightPoe
     Plus key static/special Slot consumers:
       - IntroPatrol ($3F/$42 on p0, OW $22/$23, requires static Slot 1 $80)
       - Wolfos ($A9, claims $5800-$5FFF; flags Night HylianGuard+Wolfos conflicts)

Usage:
  python3 Scripts/Validate/check_spriteset_slot_ownership.py --rom <rom.sfc> [--out-json <p>] [--strict]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "Scripts" / "Build"))
sys.path.insert(0, str(ROOT / "Scripts" / "Tools"))

import check_sprite_sheet_compat as cs  # noqa: E402
import check_tile16_pins as ctp  # noqa: E402
import scene_intent_common as sic  # noqa: E402

SOLDIER_IDS = {0x41, 0x42, 0x43, 0x44, 0x45, 0x48, 0x4B}
GUARD_OR_STALFOS_ALL = SOLDIER_IDS | {0x47, 0x49, 0x4A}

PHASE_LABELS = {
    0: "GameState<2 (Intro/Storm)",
    1: "GameState==2 (Day/Midgame)",
    2: "GameState>=3 (Night/Post-Agahnim)",
}


@dataclass(frozen=True)
class UploaderSpec:
    name: str
    slot: int
    vram_range: str
    chr_blocks: frozenset[int]
    source_file: str


# Exact VRAM CHR tile allocations verified in Sprites/**/*.asm
UPLOADERS: dict[str, UploaderSpec] = {
    "WaywardNpc": UploaderSpec(
        "WaywardNpc", 1, "$5400-$57FF", frozenset(range(0x40, 0x80)), "Sprites/NPCs/wayward_villager.asm"
    ),
    "HylianGuard": UploaderSpec(
        "HylianGuard", 1, "$5400-$57FF", frozenset(range(0x40, 0x80)), "Sprites/Enemies/hylian_guard.asm"
    ),
    "GoronCast": UploaderSpec(
        "GoronCast", 1, "$5400-$57FF", frozenset(range(0x40, 0x80)), "Sprites/NPCs/goron_villager_cast.asm"
    ),
    "MmDeku": UploaderSpec(
        "MmDeku", 1, "$5400-$57FF", frozenset(range(0x40, 0x80)), "Sprites/NPCs/mm_deku_cast.asm"
    ),
    "SeaZoraCast": UploaderSpec(
        "SeaZoraCast", 1, "$5400-$57FF", frozenset(range(0x40, 0x80)), "Sprites/NPCs/sea_zora_cast.asm"
    ),
    "MmHms": UploaderSpec(
        "MmHms", 1, "$5400-$57FF", frozenset(range(0x40, 0x80)), "Sprites/NPCs/mask_salesman.asm"
    ),
    "DekuLeaf": UploaderSpec(
        "DekuLeaf", 2, "$5800-$5B3F", frozenset({0x80, 0x82, 0xA0, 0xA2}), "Sprites/Objects/deku_flower_gfx.asm"
    ),
    "DekuBaba": UploaderSpec(
        "DekuBaba",
        2,
        "$5840-$5BBF",
        frozenset({0x84, 0x86, 0x88, 0x8A, 0x8C, 0x8E, 0xAA, 0xAB, 0xAC, 0xBA, 0xBB}),
        "Sprites/Enemies/deku_baba.asm",
    ),
    # Post-5f7fab160 (Sprites/Enemies/pig_moblin.asm:25-34, 847-888):
    # stages 1-4 write $5C00-$5DFF ($C0-$DF); stage 5 writes $5EA0/$5FA0 ($EA,$EB,$FA,$FB)
    # and $5EC0/$5FC0 ($EC,$ED,$FC,$FD), overlapping NightPoe ($EC/$FC) and LyraSea ($C8/$CA/$EA).
    "PigMoblin": UploaderSpec(
        "PigMoblin",
        3,
        "$5C00-$5FDF",
        frozenset(range(0xC0, 0xE0)) | frozenset({0xEA, 0xEB, 0xEC, 0xED, 0xFA, 0xFB, 0xFC, 0xFD}),
        "Sprites/Enemies/pig_moblin.asm",
    ),
    "LyraSea": UploaderSpec(
        "LyraSea", 3, "$5C80-$5FBF", frozenset({0xC8, 0xCA, 0xE8, 0xEA}), "Sprites/Enemies/lyra_sea_enemies.asm"
    ),
    "NightPoe": UploaderSpec(
        "NightPoe", 3, "$5EC0-$5FFF", frozenset({0xEC, 0xEE, 0xFC, 0xFE}), "Sprites/Enemies/night_poe.asm"
    ),
}

# Slot-1 mutual exclusions documented in ASM (e.g. HylianGuard yields to live Wayward $30 / OW $00 $3D)
SLOT1_YIELD_PAIRS: frozenset[frozenset[str]] = frozenset({
    frozenset({"WaywardNpc", "HylianGuard"}),
})


PACK0_SUBTYPES = {"!Sub_Wayward_MilkCart", "!Sub_Wayward_MalonMarket", "0", "$00", "1", "$01"}
PACK2_SUBTYPES = {
    "!Sub_Wayward_Anju", "!Sub_Wayward_SweetGranny",
    "!Sub_Wayward_Talon", "!Sub_Wayward_McElder",
    "6", "$06", "11", "$0B", "16", "$10", "17", "$11",
}


@dataclass
class WaywardContract:
    has_gamestate_ge2_guard: bool
    has_storm_guard: bool = False
    has_follower_guard: bool = False
    has_cutscene_lock_guard: bool = False
    scheduled_areas: dict[int, list[dict[str, Any]]] = field(default_factory=dict)

    @property
    def event_guards_complete(self) -> bool:
        return self.has_gamestate_ge2_guard and self.has_storm_guard and self.has_follower_guard

    def to_guards_dict(self) -> dict[str, bool]:
        return {
            "gamestate_ge2": self.has_gamestate_ge2_guard,
            "part0_storm_zero": self.has_storm_guard,
            "follower_zero": self.has_follower_guard,
            "cutscene_lock_zero": self.has_cutscene_lock_guard,
            "all_core_event_guards": self.event_guards_complete,
        }


def _strip_asm_comment(line: str) -> str:
    return line.split(";", 1)[0].strip()


def _parse_asm_int(tok: str) -> int:
    t = tok.strip()
    if t.startswith("$"):
        return int(t[1:], 16)
    return int(t, 10)


def _subtype_pack(subtype_tok: str) -> int:
    tok = subtype_tok.strip()
    if tok in PACK0_SUBTYPES:
        return 0
    if tok in PACK2_SUBTYPES:
        return 2
    if tok.startswith("$") or tok.isdigit():
        val = _parse_asm_int(tok)
        if val <= 1:
            return 0
        if val in (0x06, 0x0B, 0x10, 0x11):
            return 2
    return 1


def _hour_in_window(hour: int, hr_start: int, hr_end: int) -> bool:
    if hr_start <= hr_end:
        return hr_start <= hour <= hr_end
    return hour >= hr_start or hour <= hr_end


def find_multipack_schedule_overlaps(contract: WaywardContract) -> list[dict[str, Any]]:
    """Detect any (area, hour, cured_state) where >1 Slot-1 Wayward pack is active."""
    overlaps: list[dict[str, Any]] = []
    for area_id, rows in sorted(contract.scheduled_areas.items()):
        for cured in (False, True):
            for hour in range(24):
                packs: dict[int, list[str]] = {}
                for row in rows:
                    req = row["flags_req"]
                    if req == 0x01 and not cured:
                        continue
                    if req == 0x81 and cured:
                        continue
                    if _hour_in_window(hour, row["hr_start"], row["hr_end"]):
                        packs.setdefault(row["pack"], []).append(row["subtype"])
                if len(packs) > 1:
                    overlaps.append({
                        "area_id": f"0x{area_id:02X}",
                        "hour": hour,
                        "ranch_cured": cured,
                        "packs": {f"pack_{p}": subs for p, subs in sorted(packs.items())},
                    })
    return overlaps


def parse_wayward_contract(wayward_text: str) -> WaywardContract:
    """Inspect WaywardTravel_Tick for event-section guards & active scheduled areas."""
    lines = wayward_text.splitlines()
    # Locate WaywardTravel_Tick body
    tick_start = None
    tick_end = None
    for idx, line in enumerate(lines):
        if "WaywardTravel_Tick:" in line:
            tick_start = idx
        elif tick_start is not None and idx > tick_start + 5 and line.strip().startswith("}"):
            tick_end = idx
            break
    tick_body = "\n".join(lines[tick_start:tick_end]) if tick_start is not None else wayward_text
    # Check active non-comment instructions referencing GameState, Part0Storm, FollowerId, cutscene lock
    active_tick = "\n".join(_strip_asm_comment(l) for l in tick_body.splitlines())
    has_gs = bool(re.search(r"\b(GameState|\$7EF3C5)\b", active_tick))
    has_storm = bool(re.search(r"(StoryProgress2|OOSPROG2|Story2_Part0Storm|\$7EF3C6)", active_tick))
    has_follower = bool(re.search(r"\b(FollowerId|Follower|\$7EF3CC)\b", active_tick))
    has_cutscene = bool(re.search(r"(02E4|PlayerBusy|Cutscene)", active_tick))

    # Parse active schedule rows in WaywardTravel_ScheduleTable
    sched_start = None
    sched_end = None
    for idx, line in enumerate(lines):
        if "WaywardTravel_ScheduleTable:" in line:
            sched_start = idx
        elif sched_start is not None and ("db $FF" in _strip_asm_comment(line) or "WaywardNpc_NmiUpload:" in line):
            sched_end = idx
            break

    scheduled: dict[int, list[dict[str, Any]]] = {}
    if sched_start is not None:
        sub_lines = lines[sched_start + 1 : sched_end]
        for line in sub_lines:
            code = _strip_asm_comment(line)
            if not code.startswith("db "):
                continue
            head = code.split(":", 1)[0][3:].strip()
            parts = [p.strip() for p in head.split(",")]
            if len(parts) >= 6:
                try:
                    area_id = _parse_asm_int(parts[1])
                    hr_start = _parse_asm_int(parts[2])
                    hr_end = _parse_asm_int(parts[3])
                    flags_req = _parse_asm_int(parts[4])
                except ValueError:
                    continue
                scheduled.setdefault(area_id, []).append({
                    "subtype": parts[0],
                    "pack": _subtype_pack(parts[0]),
                    "hr_start": hr_start,
                    "hr_end": hr_end,
                    "flags_req": flags_req,
                })

    return WaywardContract(
        has_gamestate_ge2_guard=has_gs,
        has_storm_guard=has_storm,
        has_follower_guard=has_follower,
        has_cutscene_lock_guard=has_cutscene,
        scheduled_areas=scheduled,
    )


def parse_ow_table_areas(text: str, table_label: str) -> set[int]:
    """Parse non-empty 7B or 4B Overworld subtype override rows for a cast table."""
    lines = text.splitlines()
    start = None
    for idx, line in enumerate(lines):
        if f"{table_label}:" in line:
            start = idx
            break
    if start is None:
        return set()
    areas: set[int] = set()
    for line in lines[start + 1 : start + 40]:
        code = _strip_asm_comment(line)
        if not code:
            continue
        if code.startswith("db $FF") or code.startswith("fillbyte") or code.endswith("End:"):
            break
        if code.startswith("db "):
            first = code[3:].split(",", 1)[0].strip()
            try:
                val = _parse_asm_int(first)
                if val != 0xFF:
                    areas.add(val)
            except ValueError:
                pass
    return areas


def _read_ow_sprites(rom: bytes, m: int, phase: int, native_tables: dict[str, Any], tail_bank: int) -> list[tuple[int, int, int]]:
    sprs: list[tuple[int, int, int]] = []
    if m < 0xA0:
        ptr = ctp.read_u16(rom, cs.OW_SPR_PTRS_EXPANDED[phase] + m * 2)
        p = ctp.snes_to_pc(0x090000 | ptr)
    else:
        nt_key = ("sprite_phase0", "sprite_phase1", "sprite_phase2")[phase]
        ptr = ctp.read_u16(rom, native_tables[nt_key] + m * 2)
        p = ctp.snes_to_pc((tail_bank << 16) | ptr) if ptr >= 0x8000 else -1
    if p >= 0:
        while p + 2 < len(rom) and rom[p] != 0xFF and len(sprs) < 64:
            sprs.append((rom[p + 1] & 0x3F, rom[p] & 0x3F, rom[p + 2]))
            p += 3
    return sprs


def _ow_spr_meta(rom: bytes, parent: int, phase: int, native_tables: dict[str, Any]) -> tuple[int, int]:
    if parent < 0x40:
        return rom[cs.OW_SPR_GFX_PC + parent + phase * 0x40], rom[cs.OW_SPR_PAL_PC + parent + phase * 0x40]
    if parent < 0x80:
        return rom[cs.OW_SPR_GFX_PC + parent + 0x80], rom[cs.OW_SPR_PAL_PC + parent + 0x80]
    if parent < 0xA0:
        return rom[cs.SW_SPR_GFX_PC + (parent - 0x80)], rom[cs.SW_SPR_PAL_PC + (parent - 0x80)]
    gk = ("special_sprite_gfx", "special_sprite_gfx_phase1", "special_sprite_gfx_phase2")[phase]
    pk = ("special_sprite_palettes", "special_sprite_palettes_phase1", "special_sprite_palettes_phase2")[phase]
    return rom[native_tables[gk] + parent], rom[native_tables[pk] + parent]


def _read_room_sprites(rom: bytes, spr_tbl_pc: int, room_id: int) -> list[tuple[int, int, int]]:
    ptr = ctp.read_u16(rom, spr_tbl_pc + room_id * 2)
    p = ctp.snes_to_pc(0x090000 | ptr) + 1
    out: list[tuple[int, int, int]] = []
    while p + 2 < len(rom) and rom[p] != 0xFF and len(out) < 64:
        out.append((rom[p + 1] & 0x1F, rom[p] & 0x1F, rom[p + 2]))
        p += 3
    return out


def _detect_active_uploaders(
    *,
    scope: str,
    loc_id: int,
    phase: int | None,
    sids: set[int],
    sheets: list[int],
    wayward_contract: WaywardContract,
    goron_ow_areas: set[int],
    seazora_ow_areas: set[int],
    mmdeku_ow_areas: set[int],
) -> tuple[list[str], list[str]]:
    """Return (dynamic_uploaders, static_slot1_readers) for a given scene+phase."""
    dyn: list[str] = []
    static_s1: list[str] = []

    # 1. WaywardNpc ($30, $3D on OW $00, or dynamic WaywardTravel_Tick)
    wayward_scheduled = False
    if scope == "ow" and loc_id in wayward_contract.scheduled_areas:
        if phase is not None and phase >= 1:
            wayward_scheduled = True
        elif not (wayward_contract.has_gamestate_ge2_guard or wayward_contract.has_storm_guard):
            # Without GameState >= 2 or Part0Storm guard, flags_req == $00 entries fire during p0 (GameState < 2)!
            if any(row["flags_req"] == 0x00 for row in wayward_contract.scheduled_areas[loc_id]):
                wayward_scheduled = True
    if 0x30 in sids or (scope == "ow" and loc_id == 0x00 and 0x3D in sids) or wayward_scheduled:
        dyn.append("WaywardNpc")

    # 2. IntroPatrol ($3F TutorialGuard / $42 intro patrol on OW p0 using Slot 1 Sheet $80)
    if scope == "ow" and phase == 0 and (0x3F in sids or 0x42 in sids):
        static_s1.append("IntroPatrol")

    # 3. HylianGuard ($41..$45, $48, $4B when Slot 1 == Sheet $BC)
    if (sids & SOLDIER_IDS) and sheets[1] == 0xBC:
        if not (scope == "ow" and phase == 0 and loc_id in (0x22, 0x23)):
            dyn.append("HylianGuard")

    # 4. GoronCast ($F2 when registered in GoronCast_OwAreaTable; dungeon subtype $03-$06 unknown statically)
    if 0xF2 in sids and scope == "ow" and loc_id in goron_ow_areas:
        dyn.append("GoronCast")

    # 5. MmDeku ($34 RiverZora, or $A0 when in MMDeku_OwSubtypeTable)
    if 0x34 in sids or (0xA0 in sids and scope == "ow" and loc_id in mmdeku_ow_areas):
        dyn.append("MmDeku")

    # 6. SeaZoraCast ($B8 when in SeaZoraCast_OwAreaTable)
    if 0xB8 in sids and scope == "ow" and loc_id in seazora_ow_areas:
        dyn.append("SeaZoraCast")

    # 7. MmHms ($E8 indoors only)
    if scope == "dungeon" and 0xE8 in sids:
        dyn.append("MmHms")

    # 8-11. Slot 2 & Slot 3 uploaders
    if 0x77 in sids:
        dyn.append("DekuLeaf")
    if 0x86 in sids:
        dyn.append("DekuBaba")
    if 0x9C in sids:
        dyn.append("PigMoblin")
    if 0xAB in sids:
        dyn.append("LyraSea")
    if 0xB4 in sids:
        dyn.append("NightPoe")

    return dyn, static_s1


def _find_slot_chr_overlaps(
    slot_idx: int,
    dyn: list[str],
    sids: set[int],
) -> list[tuple[str, str, list[int]]]:
    """Return (writer_a, writer_b, sorted_overlap_chr) pairs for Slot 2 or Slot 3."""
    slot_dyn = [u for u in dyn if UPLOADERS[u].slot == slot_idx]
    claims: list[tuple[str, frozenset[int]]] = [
        (u, UPLOADERS[u].chr_blocks) for u in slot_dyn
    ]
    if 0xA9 in sids:
        r = range(0x80, 0xC0) if slot_idx == 2 else range(0xC0, 0x100)
        claims.append(("Wolfos", frozenset(r)))
    overlaps: list[tuple[str, str, list[int]]] = []
    for i in range(len(claims)):
        for j in range(i + 1, len(claims)):
            u_a, chr_a = claims[i]
            u_b, chr_b = claims[j]
            overlap = sorted(chr_a & chr_b)
            if overlap:
                overlaps.append((u_a, u_b, overlap))
    return overlaps


def scan_spriteset_slot_ownership(
    rom: bytes,
    *,
    root: Path = ROOT,
    wayward_src_override: str | None = None,
    synthetic_ow_overrides: dict[tuple[int, int], tuple[list[int], set[int]]] | None = None,
) -> dict[str, Any]:
    """Build static slot-ownership ledger across all OW maps x phases and UW rooms."""
    wayward_text = (
        wayward_src_override
        if wayward_src_override is not None
        else (root / "Sprites" / "NPCs" / "wayward_villager.asm").read_text(encoding="utf-8")
    )
    goron_text = (root / "Sprites" / "NPCs" / "goron_villager_cast.asm").read_text(encoding="utf-8")
    seazora_text = (root / "Sprites" / "NPCs" / "sea_zora_cast.asm").read_text(encoding="utf-8")
    mmdeku_text = (root / "Sprites" / "NPCs" / "mm_deku_cast.asm").read_text(encoding="utf-8")

    wayward_contract = parse_wayward_contract(wayward_text)
    goron_ow = parse_ow_table_areas(goron_text, "GoronCast_OwAreaTable")
    seazora_ow = parse_ow_table_areas(seazora_text, "SeaZoraCast_OwAreaTable")
    mmdeku_ow = parse_ow_table_areas(mmdeku_text, "MMDeku_OwSubtypeTable") | parse_ow_table_areas(
        mmdeku_text, "MMDeku_ZoraOwTable"
    )

    capacity, native_tables = ctp._native_table_addresses(rom)
    tail_bank = native_tables.get("_tail_actor_bank", 0x4C)
    spr_tbl_pc = ctp.snes_to_pc(0x090000 | ctp.read_u16(rom, cs.ROOMS_SPRITE_PTR_PC))

    ledger: dict[str, dict[str, Any]] = {}
    conflicts: list[dict[str, Any]] = []

    def audit_scene(
        *,
        scope: str,
        loc_id: int,
        phase: int | None,
        sheets: list[int],
        sids: set[int],
    ) -> None:
        key = f"{scope}:0x{loc_id:02X}:p{phase}" if scope == "ow" else f"room:0x{loc_id:04X}"
        dyn, static_s1 = _detect_active_uploaders(
            scope=scope,
            loc_id=loc_id,
            phase=phase,
            sids=sids,
            sheets=sheets,
            wayward_contract=wayward_contract,
            goron_ow_areas=goron_ow,
            seazora_ow_areas=seazora_ow,
            mmdeku_ow_areas=mmdeku_ow,
        )

        # Build slot 0..3 ownership map
        slots_view: dict[str, dict[str, Any]] = {}
        for slot_idx in range(4):
            writers = [u for u in dyn if UPLOADERS[u].slot == slot_idx]
            readers = list(static_s1) if slot_idx == 1 else []
            if 0xA9 in sids and slot_idx in (2, 3):
                writers.append("Wolfos")
            slots_view[f"slot_{slot_idx}"] = {
                "rom_sheet": f"0x{sheets[slot_idx]:02X}",
                "dynamic_writers": writers,
                "static_consumers": readers,
            }

        ledger[key] = {
            "scope": scope,
            "id": f"0x{loc_id:02X}" if scope == "ow" else f"0x{loc_id:04X}",
            "phase": phase,
            "phase_label": PHASE_LABELS.get(phase, "Room") if phase is not None else "Dungeon",
            "placed_sprites": sorted(f"0x{s:02X}" for s in sids),
            "slots": slots_view,
        }

        # Check 1: Unarbitrated Slot-1 dynamic writer vs static consumer (WaywardTravel_Tick vs IntroPatrol on OW $23 p0)
        s1_dyn = [u for u in dyn if UPLOADERS[u].slot == 1]
        if static_s1 and s1_dyn:
            conflicts.append({
                "kind": "slot1_dynamic_vs_static",
                "severity": "error",
                "key": key,
                "slot": 1,
                "writers": s1_dyn + static_s1,
                "rom_slot1_sheet": f"0x{sheets[1]:02X}",
                "message": (
                    f"{key} Slot 1 ($5400-$57FF): dynamic writer(s) {s1_dyn} conflict with static "
                    f"ROM sheet consumer(s) {static_s1} (sheet 0x{sheets[1]:02X})"
                ),
            })

        # Check 2: Multiple dynamic Slot-1 uploaders in same scene without documented yield
        if len(s1_dyn) > 1:
            allowed_pair = len(s1_dyn) == 2 and frozenset(s1_dyn) in SLOT1_YIELD_PAIRS
            if not allowed_pair:
                conflicts.append({
                    "kind": "slot1_multiple_dynamic_writers",
                    "severity": "error",
                    "key": key,
                    "slot": 1,
                    "writers": s1_dyn,
                    "rom_slot1_sheet": f"0x{sheets[1]:02X}",
                    "message": f"{key} Slot 1 ($5400-$57FF): competing dynamic writers {s1_dyn}",
                })

        # Check 3: Night (phase 2) Guard ($41..$4B) vs Wolfos ($A9) Slot-1 conflicts (OW $1A,$1B,$1C,$32,$35 on .yazeproj)
        if scope == "ow" and phase == 2 and (sids & SOLDIER_IDS) and 0xA9 in sids:
            conflicts.append({
                "kind": "night_hylianguard_vs_wolfos_slot1",
                "severity": "error",
                "key": key,
                "slot": 1,
                "writers": ["HylianGuard", "Wolfos"],
                "placed_guards": sorted(f"0x{s:02X}" for s in (sids & SOLDIER_IDS)),
                "rom_slot1_sheet": f"0x{sheets[1]:02X}",
                "message": (
                    f"{key} Night Slot 1 conflict: placed Guard(s) {sorted(hex(s) for s in (sids & SOLDIER_IDS))} "
                    f"co-located with Night Wolfos (0xA9) on Slot 1 sheet 0x{sheets[1]:02X}"
                ),
            })

        # Check 4: Slot 2 & Slot 3 exact CHR sub-range collisions across dynamic writers + Wolfos ($5800-$5FFF)
        for slot_idx in (2, 3):
            for u_a, u_b, overlap in _find_slot_chr_overlaps(slot_idx, dyn, sids):
                conflicts.append({
                    "kind": f"slot{slot_idx}_chr_overlap",
                    "severity": "error",
                    "key": key,
                    "slot": slot_idx,
                    "writers": [u_a, u_b],
                    "overlap_chr": [f"0x{c:02X}" for c in overlap[:16]],
                    "message": f"{key} Slot {slot_idx}: {u_a} and {u_b} overlap CHR {[hex(c) for c in overlap[:8]]}",
                })

    for m in range(capacity):
        parent = sic.area_parent_id(rom, m) if m < 0xA0 else rom[native_tables["parent"] + m]
        for phase in (0, 1, 2):
            if synthetic_ow_overrides and (m, phase) in synthetic_ow_overrides:
                sheets, sids = synthetic_ow_overrides[(m, phase)]
            else:
                sg, _ = _ow_spr_meta(rom, parent, phase, native_tables)
                sheets = cs.decode_sprite_blockset(rom, sg)
                sids = {sp[2] for sp in _read_ow_sprites(rom, m, phase, native_tables, tail_bank)}
            audit_scene(scope="ow", loc_id=m, phase=phase, sheets=sheets, sids=sids)

    for room_id in range(296):
        rh = sic.read_room_header(rom, room_id)
        if not rh:
            continue
        ss = rh["spriteset"]
        eff_ss = ss if (room_id == 0x00C9 and ss == 0x22) else (ss + 0x40)
        sheets = cs.decode_sprite_blockset(rom, eff_ss)
        sids = {sp[2] for sp in _read_room_sprites(rom, spr_tbl_pc, room_id)}
        audit_scene(scope="dungeon", loc_id=room_id, phase=None, sheets=sheets, sids=sids)

    # Check 5: Wayward multi-pack schedule disjointness (no >1 Slot-1 pack in same area+hour)
    multipack_overlaps = find_multipack_schedule_overlaps(wayward_contract)
    # Collapse per (area_id, cured) to avoid emitting 24 duplicate conflicts for one overlapping window
    seen_mp: set[tuple[str, bool]] = set()
    for ov in multipack_overlaps:
        mkey = (ov["area_id"], ov["ranch_cured"])
        if mkey in seen_mp:
            continue
        seen_mp.add(mkey)
        conflicts.append({
            "kind": "wayward_multipack_schedule_overlap",
            "severity": "error",
            "key": f"ow:{ov['area_id']}:p1+",
            "slot": 1,
            "writers": ["WaywardNpc:Pack0", "WaywardNpc:Pack1"],
            "hour_sample": ov["hour"],
            "ranch_cured": ov["ranch_cured"],
            "packs": ov["packs"],
            "message": (
                f"ow:{ov['area_id']} hour={ov['hour']:02d} (cured={ov['ranch_cured']}): "
                f"competing Slot-1 Wayward packs {ov['packs']}"
            ),
        })

    by_kind: dict[str, int] = {}
    for c in conflicts:
        by_kind[c["kind"]] = by_kind.get(c["kind"], 0) + 1

    return {
        "schema": "oos-spriteset-slot-ownership-v1",
        "wayward_has_gamestate_ge2_guard": wayward_contract.has_gamestate_ge2_guard,
        "wayward_event_guards": wayward_contract.to_guards_dict(),
        "wayward_multipack_overlap_hours": len(multipack_overlaps),
        "wayward_scheduled_areas": sorted(f"0x{a:02X}" for a in wayward_contract.scheduled_areas),
        "goron_ow_areas": sorted(f"0x{a:02X}" for a in goron_ow),
        "seazora_ow_areas": sorted(f"0x{a:02X}" for a in seazora_ow),
        "mmdeku_ow_areas": sorted(f"0x{a:02X}" for a in mmdeku_ow),
        "scenes_audited": len(ledger),
        "conflict_count": len(conflicts),
        "conflicts_by_kind": by_kind,
        "conflicts": conflicts,
        "ledger": ledger,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Static spriteset & dynamic NMI slot-ownership ledger audit")
    parser.add_argument("--rom", type=Path, required=True, help="ROM path to audit (read-only)")
    parser.add_argument("--out-json", type=Path, default=None, help="Optional JSON report output path")
    parser.add_argument("--strict", action="store_true", help="Exit 1 if any slot-ownership conflicts are found")
    args = parser.parse_args(argv)

    rom_bytes = args.rom.read_bytes()
    report = scan_spriteset_slot_ownership(rom_bytes)

    if args.out_json is not None:
        args.out_json.parent.mkdir(parents=True, exist_ok=True)
        args.out_json.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    sys.stdout.write(
        f"spriteset-slot-ownership: scenes={report['scenes_audited']} conflicts={report['conflict_count']} "
        f"wayward_gamestate_guard={report['wayward_has_gamestate_ge2_guard']} by_kind={report['conflicts_by_kind']}\n"
    )
    for c in report["conflicts"]:
        sys.stdout.write(f"  - [{c['kind']}] {c['message']}\n")

    if args.strict and report["conflict_count"] > 0:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Vanilla ALTTP (US 1.0) profile and constants for Oracle QA tools (`--vanilla`).

Provides clean separation between Oracle of Secrets (expanded ROM, ZSCustomOverworld,
Roc's Feather, minecart tracks, transformation masks, sliding ice blocks $D5) and
vanilla ALTTP US 1.0 (1 MB LoROM, standard overworld, vanilla items/controls/tables).

Read-only metadata module: never modifies any ROM.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

# Canonical No-Intro US 1.0 unheadered ALTTP ROM (1,048,576 bytes)
VANILLA_US_SHA256 = "66871d66be19ad2c34c927d6b14cd8eb6fc3181965b6e517cb361f7316009cfb"
VANILLA_ROM_SIZE = 0x100000  # 1 MiB LoROM

# Oracle-only ROM signatures that must NOT be assumed on vanilla ROMs
OOSX_META_PC = 0x342000
CUSTOM_COLLISION_TABLE_PC = 0x128090
EXPANDED_ENTRANCE_SIG_PC = 0x01599F
EXPANDED_ENTRANCE_SIG = b"\x22\x00\x80\x5E"

# Vanilla capabilities: no Roc's Feather ('feather'), no Oracle minecarts ('cart')
VANILLA_CAPABILITIES: frozenset[str] = frozenset({"foot", "unreachable"})

# Vanilla controls / item differences vs Oracle of Secrets
VANILLA_FEATURES: dict[str, Any] = {
    "profile": "vanilla_alttp_us",
    "has_zscustom_overworld": False,
    "has_custom_collision": False,
    "has_masks": False,
    "has_rocs_feather": False,
    "has_minecart_tracks": False,
    "has_minish": False,
    "has_song_bits": False,
    "has_ice_block_sprite_d5": False,
    "capabilities": sorted(VANILLA_CAPABILITIES),
}

# Vanilla-only block/statue sprites (no Oracle $D5 sliding ice blocks, no pit recovery)
VANILLA_BLOCK_SPRITE_IDS: frozenset[int] = frozenset({0x1C})
VANILLA_PIT_RECOVERY_ROOMS: frozenset[int] = frozenset()
VANILLA_CROSS_FLOOR_DROP_ROOMS: frozenset[int] = frozenset()

# Vanilla layer-lint overrides: strip Oracle-only 0xA3 (Minecart) and 0xD5 (Ice Block)
VANILLA_NON_KILL_TARGET_SPRITE_IDS: frozenset[int] = frozenset({
    0xE4,  # Small Key
    0xE5,  # Big Key
})

VANILLA_ORACLE_ONLY_LAYER_EXEMPT_IDS: frozenset[int] = frozenset({
    0xA3,  # Kholdstare's shell in vanilla (Minecart in Oracle)
    0xD5,  # Unused/vanilla sprite (Ice Block in Oracle)
})


@dataclass(frozen=True)
class VanillaDungeon:
    """Static definition of a vanilla ALTTP dungeon."""

    stop_id: str
    label: str
    owner_ids: tuple[str, ...]
    anchor_room: int
    entrance_room: int
    boss_room: int
    expected_hearts: int
    expected_mail: str
    dungeon_item: str
    world: str  # "LW" | "DW"
    is_main_12: bool
    rooms: tuple[int, ...]


# All 12 main ALTTP dungeons (EP..GT) plus Hyrule Castle/Sewers prologue (HC).
# Room lists match z3ed `dungeon-key-balance` on canonical US 1.0 zelda3.sfc.
VANILLA_DUNGEONS: tuple[VanillaDungeon, ...] = (
    VanillaDungeon(
        stop_id="HC",
        label="Hyrule Castle & Sewers",
        owner_ids=("ID02", "ID00"),
        anchor_room=0x61,
        entrance_room=0x61,
        boss_room=0x80,
        expected_hearts=3,
        expected_mail="green",
        dungeon_item="Boomerang (Blue)",
        world="LW",
        is_main_12=False,
        rooms=(
            0x01, 0x02, 0x11, 0x12, 0x21, 0x22, 0x32, 0x41, 0x42,
            0x50, 0x51, 0x52, 0x60, 0x61, 0x62, 0x70, 0x71, 0x72,
            0x80, 0x81, 0x82,
        ),
    ),
    VanillaDungeon(
        stop_id="EP",
        label="Eastern Palace",
        owner_ids=("ID04",),
        anchor_room=0xC9,
        entrance_room=0xC9,
        boss_room=0xC8,
        expected_hearts=3,
        expected_mail="green",
        dungeon_item="Bow",
        world="LW",
        is_main_12=True,
        rooms=(
            0x89, 0x99, 0xA8, 0xA9, 0xAA, 0xB8, 0xB9, 0xBA,
            0xC8, 0xC9, 0xD8, 0xD9, 0xDA,
        ),
    ),
    VanillaDungeon(
        stop_id="DP",
        label="Desert Palace",
        owner_ids=("ID06",),
        anchor_room=0x84,
        entrance_room=0x84,
        boss_room=0x33,
        expected_hearts=4,
        expected_mail="green",
        dungeon_item="Power Glove",
        world="LW",
        is_main_12=True,
        rooms=(0x33, 0x43, 0x53, 0x63, 0x73, 0x74, 0x75, 0x83, 0x84, 0x85),
    ),
    VanillaDungeon(
        stop_id="TH",
        label="Tower of Hera",
        owner_ids=("ID14",),
        anchor_room=0x77,
        entrance_room=0x77,
        boss_room=0x07,
        expected_hearts=5,
        expected_mail="green",
        dungeon_item="Moon Pearl",
        world="LW",
        is_main_12=True,
        rooms=(0x07, 0x17, 0x27, 0x31, 0x77, 0x87, 0xA7),
    ),
    VanillaDungeon(
        stop_id="AT",
        label="Agahnim's Tower",
        owner_ids=("ID08",),
        anchor_room=0xE0,
        entrance_room=0xE0,
        boss_room=0x20,
        expected_hearts=6,
        expected_mail="green",
        dungeon_item="None (Master Sword gate)",
        world="LW",
        is_main_12=True,
        rooms=(0x20, 0x30, 0x40, 0xB0, 0xC0, 0xD0, 0xE0),
    ),
    VanillaDungeon(
        stop_id="PD",
        label="Palace of Darkness",
        owner_ids=("ID0C",),
        anchor_room=0x4A,
        entrance_room=0x4A,
        boss_room=0x5A,
        expected_hearts=7,
        expected_mail="green",
        dungeon_item="Magic Hammer",
        world="DW",
        is_main_12=True,
        rooms=(
            0x09, 0x0A, 0x0B, 0x19, 0x1A, 0x1B, 0x2A, 0x2B,
            0x3A, 0x3B, 0x4A, 0x4B, 0x5A, 0x6A,
        ),
    ),
    VanillaDungeon(
        stop_id="SP",
        label="Swamp Palace",
        owner_ids=("ID0A",),
        anchor_room=0x28,
        entrance_room=0x28,
        boss_room=0x06,
        expected_hearts=8,
        expected_mail="green",
        dungeon_item="Hookshot",
        world="DW",
        is_main_12=True,
        rooms=(
            0x06, 0x16, 0x26, 0x28, 0x34, 0x35, 0x36, 0x37,
            0x38, 0x46, 0x54, 0x66, 0x76,
        ),
    ),
    VanillaDungeon(
        stop_id="SW",
        label="Skull Woods",
        owner_ids=("ID10",),
        anchor_room=0x58,
        entrance_room=0x58,
        boss_room=0x29,
        expected_hearts=9,
        expected_mail="green",
        dungeon_item="Fire Rod",
        world="DW",
        is_main_12=True,
        rooms=(0x29, 0x39, 0x49, 0x56, 0x57, 0x58, 0x59, 0x67, 0x68),
    ),
    VanillaDungeon(
        stop_id="TT",
        label="Thieves' Town",
        owner_ids=("ID16",),
        anchor_room=0xDB,
        entrance_room=0xDB,
        boss_room=0xAC,
        expected_hearts=10,
        expected_mail="green",
        dungeon_item="Titan's Mitt",
        world="DW",
        is_main_12=True,
        rooms=(
            0x44, 0x45, 0x64, 0x65, 0xAB, 0xAC, 0xBB, 0xBC,
            0xCB, 0xCC, 0xDB, 0xDC,
        ),
    ),
    VanillaDungeon(
        stop_id="IP",
        label="Ice Palace",
        owner_ids=("ID12",),
        anchor_room=0x0E,
        entrance_room=0x0E,
        boss_room=0xDE,
        expected_hearts=11,
        expected_mail="green",
        dungeon_item="Blue Mail",
        world="DW",
        is_main_12=True,
        rooms=(
            0x0E, 0x1E, 0x1F, 0x2E, 0x3E, 0x3F, 0x4E, 0x4F,
            0x5E, 0x5F, 0x6E, 0x7E, 0x7F, 0x8E, 0x9E, 0x9F,
            0xAE, 0xAF, 0xBE, 0xBF, 0xCE, 0xDE,
        ),
    ),
    VanillaDungeon(
        stop_id="MM",
        label="Misery Mire",
        owner_ids=("ID0E",),
        anchor_room=0x98,
        entrance_room=0x98,
        boss_room=0x90,
        expected_hearts=12,
        expected_mail="blue",
        dungeon_item="Cane of Somaria",
        world="DW",
        is_main_12=True,
        rooms=(
            0x90, 0x91, 0x92, 0x93, 0x97, 0x98, 0xA0, 0xA1,
            0xA2, 0xA3, 0xB1, 0xB2, 0xB3, 0xC1, 0xC2, 0xC3,
            0xD1, 0xD2,
        ),
    ),
    VanillaDungeon(
        stop_id="TR",
        label="Turtle Rock",
        owner_ids=("ID18",),
        anchor_room=0xD6,
        entrance_room=0xD6,
        boss_room=0xA4,
        expected_hearts=13,
        expected_mail="blue",
        dungeon_item="Mirror Shield",
        world="DW",
        is_main_12=True,
        rooms=(
            0x04, 0x13, 0x14, 0x15, 0x23, 0x24, 0xA4, 0xB4,
            0xB5, 0xB6, 0xB7, 0xC4, 0xC5, 0xC6, 0xC7, 0xD5,
            0xD6,
        ),
    ),
    VanillaDungeon(
        stop_id="GT",
        label="Ganon's Tower",
        owner_ids=("ID1A",),
        anchor_room=0x0C,
        entrance_room=0x0C,
        boss_room=0x0D,
        expected_hearts=14,
        expected_mail="blue",
        dungeon_item="Red Mail",
        world="DW",
        is_main_12=True,
        rooms=(
            0x0C, 0x0D, 0x1C, 0x1D, 0x3D, 0x4C, 0x4D, 0x5B,
            0x5C, 0x5D, 0x6B, 0x6C, 0x6D, 0x7B, 0x7C, 0x7D,
            0x8B, 0x8C, 0x8D, 0x95, 0x96, 0x9B, 0x9C, 0x9D,
            0xA5, 0xA6,
        ),
    ),
)

VANILLA_DUNGEON_BY_ID: dict[str, VanillaDungeon] = {
    d.stop_id: d for d in VANILLA_DUNGEONS
}

VANILLA_MAIN_12_IDS: tuple[str, ...] = tuple(
    d.stop_id for d in VANILLA_DUNGEONS if d.is_main_12
)

VANILLA_STOPS: list[tuple[str, str, int]] = [
    (d.stop_id, d.label, d.anchor_room) for d in VANILLA_DUNGEONS
]

VANILLA_HEARTS: dict[str, int] = {
    d.stop_id: d.expected_hearts for d in VANILLA_DUNGEONS
}

VANILLA_MAIL: dict[str, str] = {
    d.stop_id: d.expected_mail for d in VANILLA_DUNGEONS
}

# Room groups for layer_lint.py / block_solver.py `--vanilla --group <name>`
VANILLA_ROOM_GROUPS: dict[str, list[int]] = {
    d.stop_id: list(d.rooms) for d in VANILLA_DUNGEONS
}


def is_vanilla_rom(rom_bytes: bytes) -> bool:
    """Return True if rom_bytes looks like an unexpanded vanilla ALTTP ROM."""
    if len(rom_bytes) == VANILLA_ROM_SIZE:
        return True
    if len(rom_bytes) >= OOSX_META_PC + 6 and rom_bytes[OOSX_META_PC:OOSX_META_PC + 6] == b"OOSX\x01\x00":
        return False
    if (
        len(rom_bytes) >= EXPANDED_ENTRANCE_SIG_PC + len(EXPANDED_ENTRANCE_SIG)
        and rom_bytes[EXPANDED_ENTRANCE_SIG_PC:EXPANDED_ENTRANCE_SIG_PC + len(EXPANDED_ENTRANCE_SIG)]
        == EXPANDED_ENTRANCE_SIG
    ):
        return False
    return len(rom_bytes) <= VANILLA_ROM_SIZE


def vanilla_room_to_stop(
    selected_stops: set[str] | None = None,
    include_prologue: bool = True,
) -> dict[int, tuple[str, str]]:
    """Map vanilla room_id -> (stop_id, label) for all selected vanilla dungeons."""
    out: dict[int, tuple[str, str]] = {}
    for d in VANILLA_DUNGEONS:
        if not include_prologue and not d.is_main_12:
            continue
        if selected_stops and d.stop_id not in selected_stops:
            continue
        for rid in d.rooms:
            out[rid] = (d.stop_id, d.label)
    return out


def default_vanilla_rom_candidates() -> list[Path]:
    """Return common local paths for clean vanilla ALTTP US 1.0 ROM."""
    home = Path.home()
    return [
        home / "src" / "hobby" / "yaze" / "roms" / "zelda3.sfc",
        home / "src" / "hobby" / "yaze" / "zelda3.sfc",
    ]

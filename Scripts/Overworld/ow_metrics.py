#!/usr/bin/env python3
"""Advisory Overworld Design Metrics vs Vanilla ALTTP 5-95 Percentile Band (L332).

Static, read-only overworld design analyzer comparing Oracle of Secrets screens
(192-map rev5 OOSOW192 / ZSCustomOverworld) against Vanilla ALTTP (US 1.0)
using the exact same metric definitions on both ROMs.

Per physical 512x512 screen (32x32 Tile16 / 64x64 Tile8):
  1. min_main_route_lane_width : widest-path bottleneck width (Tile16) across
                                 the Maximum Spanning Tree of main route portals
  2. dead_end_count            : distinct cul-de-sac dead-end tips + sealed
                                 unreachable walkable pockets
  3. walkable_fraction         : fraction of 64x64 Tile8 subtiles that are
                                 walkable land or shallow water (0.0 .. 1.0)
  4. sprite_count              : total overworld sprites placed on this screen
                                 (parent-owned lists bucketed by sub-screen)
  5. hazard_count              : hostile enemies + environmental/trap hazard
                                 sprites on this screen (respecting Oracle
                                 sprite registry in Oracle mode, ROM tables in
                                 vanilla mode)
  6. secret_density            : unique active hidden items + overworld holes
                                 per 100 walkable Tile16 cells

Advisory only: never writes or modifies any ROM and never gates builds (valid
runs always exit 0).

Usage:
  python3 Scripts/Overworld/ow_metrics.py \\
    --rom Roms/oos168x.sfc \\
    --vanilla-rom ~/src/hobby/yaze/roms/zelda3.sfc \\
    --out-json /tmp/ow_metrics.json \\
    --out-md /tmp/ow_metrics.md

  # Save reusable vanilla baseline JSON once, then compare quickly:
  python3 Scripts/Overworld/ow_metrics.py \\
    --vanilla-rom ~/src/hobby/yaze/roms/zelda3.sfc \\
    --write-vanilla-baseline /tmp/vanilla_ow_metrics.json
  python3 Scripts/Overworld/ow_metrics.py \\
    --rom Roms/oos168x.sfc \\
    --vanilla-baseline-in /tmp/vanilla_ow_metrics.json \\
    --out-json /tmp/ow_metrics.json --out-md /tmp/ow_metrics.md
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict, deque
import hashlib
import heapq
import json
import math
from pathlib import Path
import re
import sys
from typing import Any, Callable, Iterable

ROOT = Path(__file__).resolve().parents[2]
for _rel in ("Scripts/Build", "Scripts/Tools", "Scripts/QA"):
    _p = str(ROOT / _rel)
    if _p not in sys.path:
        sys.path.insert(0, _p)

import check_tile16_pins as ctp  # noqa: E402
import oracle_sprite_registry as osr  # noqa: E402
import vanilla_profile  # noqa: E402

try:
    import check_overworld_seams as cos  # noqa: E402
except ImportError:  # pragma: no cover - bare stdlib fallback without Pillow
    cos = None  # type: ignore[assignment]

try:
    import scene_intent_common as sic  # noqa: E402
except ImportError:  # pragma: no cover - bare stdlib fallback without Pillow
    sic = None  # type: ignore[assignment]

TOOL_NAME = "oos-ow-metrics"
SCHEMA_VERSION = 1

# ---------------------------------------------------------------------------
# Metric specification (order used in JSON summaries and Markdown tables)
# ---------------------------------------------------------------------------
METRIC_SPECS: tuple[tuple[str, str, str], ...] = (
    ("min_main_route_lane_width", "Min Lane Width", "tile16"),
    ("dead_end_count", "Dead-End Count", "count"),
    ("walkable_fraction", "Walkable Fraction", "fraction"),
    ("sprite_count", "Sprite Count", "count"),
    ("hazard_count", "Hazard Count", "count"),
    ("secret_density", "Secret Density", "per_100_walkable_tile16"),
)
METRIC_NAMES: tuple[str, ...] = tuple(spec[0] for spec in METRIC_SPECS)
METRIC_LABELS: dict[str, str] = {k: label for k, label, _ in METRIC_SPECS}
METRIC_UNITS: dict[str, str] = {k: unit for k, _, unit in METRIC_SPECS}

# ---------------------------------------------------------------------------
# ROM table offsets & terrain constants (ALTTP US 1.0 + ZSv3 + rev5 OOSOW192)
# ---------------------------------------------------------------------------
PC_TILETYPE = 0x71459
PC_ZS_VERSION = 0x140145
PC_ZS_PARENT_EXPANDED = 0x140998
PC_VANILLA_PARENT = 0x125EC
PC_SCREEN_SIZE = 0x1788D  # Vanilla: 0=Large, 1=Small; ZSv3+: 0=Small, 1=Large, 2=Wide, 3=Tall

# Vanilla / ZSv3 sprite pointer tables (bank $09 for maps < $A0)
VANILLA_SPRITE_PTRS: tuple[tuple[int, int], ...] = (
    (0x04C881, 64),   # Phase 0: Beginning (LW $00-$3F only)
    (0x04C901, 144),  # Phase 1: Pre-Agahnim / Day ($00-$8F)
    (0x04CA21, 144),  # Phase 2: Post-Agahnim / Night ($00-$8F)
)
ZSV3_SPRITE_PTRS: tuple[int, int, int] = (0x141438, 0x141578, 0x1416B8)

# Sprite property tables (Bank $0D + Bank $06, identical offsets in vanilla & Oracle)
SPRITE_OAM_HARMLESS_PC = 0x6B080  # $0DB080: bit 7 (0x80) = Harmless flag
SPRITE_HEALTH_PC = 0x6B173        # $0DB173: 256 bytes HP
SPRITE_BUMP_PC = 0x6B266          # $0DB266: 256 bytes (low nibble = bump damage class 0..9)
BUMP_DAMAGE_GROUPS_PC = 0x037427  # $06F427: 10 classes x 3 bytes (green, blue, red)

# Hidden overworld items (yaze overworld_item.h / overworld_item.cc)
PC_OW_ITEMS_PTR_LONG = 0x0DC8B9  # 3-byte SNES pointer to u16 table (vanilla $1BC2F9 -> 0x0DC2F9)
PC_OW_ITEMS_BANK = 0x0DC8BF      # 1-byte bank (vanilla $1B; shared even in rev5 native!)
HIDDEN_ITEM_NOTHING_IDS = frozenset({0x00, 0x16})

# Overworld holes (yaze overworld_entrance.h / overworld_entrance.cc)
PC_OW_HOLE_POS = 0x0DB800       # 19 x u16
PC_OW_HOLE_AREA = 0x0DB826      # 19 x u16
PC_OW_HOLE_ENTRANCE = 0x0DB84C  # 19 x u8
OW_HOLE_COUNT = 0x13
PC_OW_EXPANDED_ENT_MARKER = 0x0DB895  # != 0xB8 indicates expanded entrance/hole table

# Overworld entrances & exits (identical offsets in vanilla & Oracle)
PC_OW_ENT_AREA = 0x0DB96F
PC_OW_ENT_POS = 0x0DBA71
PC_OW_ENT_ID = 0x0DBB73
OW_ENT_COUNT = 129

PC_OW_EXIT_ROOM = 0x15D8A
PC_OW_EXIT_AREA = 0x15E28
PC_OW_EXIT_Y = 0x16051
PC_OW_EXIT_X = 0x160EF
OW_EXIT_COUNT = 0x4F

# Overlay/curtain/unlinked Special OW pages excluded by default in Oracle mode
# (matches Scripts/Overworld/check_ow_grammar.py NON_PLAYABLE_SW_PAGES).
NON_PLAYABLE_SW_PAGES = frozenset({
    0x84, 0x85, 0x86, 0x88,
    0x93, 0x94, 0x95, 0x96, 0x97,
    0x9B, 0x9C, 0x9D, 0x9E, 0x9F,
})

# Vanilla special playable screens (optional via --include-vanilla-special)
VANILLA_SPECIAL_PLAYABLE_PAGES = frozenset({0x80, 0x81, 0x82, 0x89, 0x8A})

# Terrain type sets (reuse check_overworld_seams constants when imported)
DEEP_WATER_TT = cos.DEEP_WATER_TT if cos is not None else frozenset({0x08, 0x4B, *range(0x68, 0x70), 0x80})
SHALLOW_WATER_TT = cos.SHALLOW_WATER_TT if cos is not None else frozenset({0x09})
LEDGE_TT = cos.LEDGE_TT if cos is not None else frozenset(range(0x28, 0x30))
INTERACTIVE_TT = cos.INTERACTIVE_TT if cos is not None else frozenset(range(0x50, 0x58))
WALKABLE_TT = cos.WALKABLE_TT if cos is not None else frozenset({
    0x00, 0x05, 0x06, 0x07, 0x0E, 0x0F,
    0x14, 0x15, 0x16, 0x17,
    0x21, 0x22, 0x23, 0x24, 0x25, 0x26,
    *range(0x30, 0x40),
    0x40, 0x46, 0x48, 0x4A, 0x4F,
    0x64, 0x65,
})
PIT_TT = cos.PIT_TT if cos is not None else frozenset({0x20})
DAMAGE_FLOOR_TT = frozenset({0x60, 0x61, 0x62, 0x63})

WALKABLE_LAND_CLASSES = frozenset({"walkable", "shallow_water"})
CROSS_WORLD_SEAMS = (
    cos.CROSS_WORLD_SEAMS
    if cos is not None
    else ((0x1F, 0x98), (0x27, 0xA0), (0x2F, 0xA8), (0x37, 0xB0), (0x3F, 0xB8))
)
EG_R = cos.EG_R if cos is not None else 0x01
EG_L = cos.EG_L if cos is not None else 0x02
EG_D = cos.EG_D if cos is not None else 0x04
EG_U = cos.EG_U if cos is not None else 0x08

# Vanilla environmental/trap overworld hazard sprite IDs (invincible/0-HP traps
# or projectiles that deal contact damage or knockback even if HP is 0/255).
# In Oracle mode, oracle_sprite_registry overrides hijacked slots first (e.g.
# $66 Stretch-Mushroom is hazard_exempt=True in Oracle, Wall Cannon in vanilla).
VANILLA_ENV_HAZARD_IDS: frozenset[int] = frozenset({
    0x55,  # Zora (water turret)
    0x56,  # Zora Fireball
    0x59,  # Boulder / Falling Rock
    0x65, 0x66, 0x67,  # Wall Cannons / Fireball Shooters
    0x8A,  # Spike Block
    0x94, 0x95, 0x96,  # Eye Laser / Firebar / Pirogusu
    0xA1,  # Freezor
    0xAA,  # Falling Rock (Death Mountain)
    0xBA,  # Whirlpool
    0xC7,  # Fuzzy Stack
    0xCA,  # Chain Chomp
    0xEF,  # Poltergeist
    0xF4,  # Whirlpool (overworld)
})

# Persistent Oracle NPCs that are always non-hazard even if ROM header omits bit 7
ORACLE_NON_HAZARD_NPC_IDS: frozenset[int] = frozenset({
    0x07,  # BeanVendor
    0x14,  # BusinessScrub
    0x25,  # VillageDog
    0x52,  # Goron / ZoraKing
    0x73,  # Farore
    0x7B,  # KydrogNPC
    0x9E,  # MakuTree
    0xA0,  # DekuScrubNPC
    0xB2,  # WindmillGuy
    0xB8,  # SeaZora_Princess
    0xD7,  # Vasu
    0xE8,  # MaskSalesman
    0xF0,  # Mermaid
    0xF1,  # Korok
})

# Vanilla harmless ambient / pickup / neutral sprites
VANILLA_HARMLESS_OVERRIDE_IDS: frozenset[int] = frozenset({
    0x25,  # Talking Tree
    0x2C,  # Lumberjacks
    0xAC,  # Apple (dash-tree drop)
    0xB3,  # Pedestal / Plaque
    0xF3,  # Overworld ambient swarm
})


# ---------------------------------------------------------------------------
# Low-level ROM helpers
# ---------------------------------------------------------------------------
def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def load_rom_bytes(path: Path) -> bytes:
    """Load an SFC/SMC ROM into unheadered LoROM byte space (strictly read-only)."""
    if sic is not None:
        return sic.load_rom_bytes(path)
    raw = path.read_bytes()
    for off in (0, 512, len(raw) % 0x8000):
        if off + 0x8000 <= len(raw):
            title = raw[off + 0x7FC0:off + 0x7FC0 + 21]
            if sum(32 <= b < 127 for b in title) >= 16:
                return raw[off:]
    if len(raw) % 0x8000 == 512 and len(raw) > 512:
        return raw[512:]
    return raw


def zs_version(rom: bytes) -> int:
    if len(rom) <= PC_ZS_VERSION:
        return 0
    v = rom[PC_ZS_VERSION]
    return 0 if v == 0xFF else v


def classify_tiletype(tt: int) -> str:
    if cos is not None:
        return cos.classify_tiletype(tt)
    if tt in DEEP_WATER_TT:
        return "deep_water"
    if tt in SHALLOW_WATER_TT:
        return "shallow_water"
    if tt in WALKABLE_TT:
        return "walkable"
    if tt in LEDGE_TT:
        return "ledge"
    if tt in INTERACTIVE_TT:
        return "interactive"
    return "solid"


def tile16_summary_class_from_quadrants(classes: tuple[str, str, str, str]) -> str:
    """Dominant terrain class of a Tile16 from its 4 Tile8 quadrant classes.

    Matches check_overworld_seams.OverworldContext.tile16_summary_class exactly.
    """
    if all(c == "deep_water" for c in classes):
        return "deep_water"
    if any(c == "deep_water" for c in classes) and not any(c == "walkable" for c in classes):
        return "deep_water"
    if all(c in ("shallow_water", "deep_water") for c in classes):
        return "shallow_water"
    if any(c == "shallow_water" for c in classes) and not any(c == "solid" for c in classes):
        return "shallow_water"
    if all(c == "walkable" for c in classes):
        return "walkable"
    if any(c == "solid" for c in classes):
        if sum(1 for c in classes if c == "solid") >= 2:
            return "solid"
        if any(c == "walkable" for c in classes):
            return "walkable"
        return "solid"
    if any(c == "ledge" for c in classes):
        return "ledge"
    if any(c == "interactive" for c in classes):
        return "interactive"
    return "walkable"


def _decode_tile16_table_fallback(rom: bytes) -> list[tuple[int, int, int, int]]:
    if sic is not None:
        return sic.decode_tile16_table(rom)
    v = zs_version(rom)
    exp16 = len(rom) >= 0x200000 and v != 0 and (v >= 3 or rom[0x02FD28] != 0x0F)
    base = 0x1E8000 if exp16 else 0x78000
    count = 4096 if exp16 else 3752
    out: list[tuple[int, int, int, int]] = []
    for i in range(count):
        off = base + i * 8
        if off + 8 > len(rom):
            break
        out.append((
            ctp.read_u16(rom, off),
            ctp.read_u16(rom, off + 2),
            ctp.read_u16(rom, off + 4),
            ctp.read_u16(rom, off + 6),
        ))
    return out


def _load_resource_labels_safe(repo_root: Path = ROOT) -> dict[str, str]:
    if sic is not None:
        return sic.load_resource_labels(repo_root).get("overworld_map", {})
    out: dict[str, str] = {}
    for rel in ("Docs/Dev/Planning/oracle_room_labels.json",
                "Docs/Dev/Planning/oracle_resource_labels.json"):
        p = repo_root / rel
        if not p.is_file():
            continue
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        src = data.get("resource_labels", data)
        if isinstance(src.get("overworld_map"), dict):
            out.update({str(k).lower(): str(v) for k, v in src["overworld_map"].items()})
    return out


def read_bump_damage_groups(rom: bytes | None) -> tuple[tuple[int, int, int], ...]:
    """Read 10x3 Sprite_BumpDamageGroups table from ROM bytes, or fallback table."""
    if rom is None or len(rom) < BUMP_DAMAGE_GROUPS_PC + 30:
        return osr.BUMP_DAMAGE_GROUPS
    return tuple(
        (
            rom[BUMP_DAMAGE_GROUPS_PC + i * 3],
            rom[BUMP_DAMAGE_GROUPS_PC + i * 3 + 1],
            rom[BUMP_DAMAGE_GROUPS_PC + i * 3 + 2],
        )
        for i in range(10)
    )


def read_sprite_table_entries(rom: bytes) -> list[tuple[bool, int, int]]:
    """Return 256 tuples of (harmless_bit, hp, damage_class) from Bank $0D."""
    needed = max(SPRITE_OAM_HARMLESS_PC, SPRITE_HEALTH_PC, SPRITE_BUMP_PC) + 256
    if len(rom) < needed:
        return [(True, 0, 2)] * 256
    return [
        (
            bool(rom[SPRITE_OAM_HARMLESS_PC + sid] & 0x80),
            rom[SPRITE_HEALTH_PC + sid],
            rom[SPRITE_BUMP_PC + sid] & 0x0F,
        )
        for sid in range(256)
    ]


def damage_class_to_green_hp(
    damage_class: int | None,
    groups: tuple[tuple[int, int, int], ...] = osr.BUMP_DAMAGE_GROUPS,
) -> int:
    if damage_class is None or damage_class < 0 or damage_class >= len(groups):
        return 0
    return groups[damage_class][0]


# ---------------------------------------------------------------------------
# Pure coordinate & sub-screen bucketing helpers (unit-testable without ROM)
# ---------------------------------------------------------------------------
def resolve_subscreen(
    parent: int,
    size_code: int,
    x_tile: int,
    y_tile: int,
    capacity: int = 192,
) -> tuple[int, int, int] | None:
    """Map parent-relative Tile16 coords (0..63) to (physical_map_id, lx, ly).

    size_code: 0=Small (32x32), 1=Large (64x64), 2=Wide (64x32), 3=Tall (32x64).
    Returns None when coordinates are out of bounds for the area's dimensions.
    """
    max_x = 64 if size_code in (1, 2) else 32
    max_y = 64 if size_code in (1, 3) else 32
    if not (0 <= x_tile < max_x and 0 <= y_tile < max_y):
        return None
    dx = 1 if x_tile >= 32 else 0
    dy = 1 if y_tile >= 32 else 0
    phys = parent + dy * 8 + dx
    if not (0 <= phys < capacity):
        return None
    return phys, x_tile % 32, y_tile % 32


def parse_sprites_for_rom(
    rom: bytes,
    *,
    phase: int,
    capacity: int,
    zs_ver: int,
    native_tables: dict[str, int],
    parent_and_size_fn: Callable[[int], tuple[int, int]],
) -> dict[int, list[tuple[int, int, int]]]:
    """Decode parent-owned overworld sprite lists and bucket into physical screens.

    Matches yaze overworld_sprite_io.cc / overworld.cc:
      - Only parent screens (parent == map_id) own sprite lists.
      - Coordinates (sx, sy) in 0..63 are bucketed into the physical 32x32
        sub-screen via resolve_subscreen().
      - Vanilla ROMs use $04C881 / $04C901 / $04CA21 (counts 64 / 144 / 144).
      - ZSv3 ROMs use $141438 / $141578 / $1416B8 (160 entries, bank $09).
      - Rev5 native ROMs additionally read $A0-$BF from native_tables["sprite_phase*"]
        using tail_actor_bank.
    """
    if phase not in (0, 1, 2):
        raise ValueError(f"Invalid sprite phase {phase!r}; expected 0, 1, or 2")

    out: dict[int, list[tuple[int, int, int]]] = defaultdict(list)
    tail_bank = native_tables.get("_tail_actor_bank", 0x4C)
    nt_key = ("sprite_phase0", "sprite_phase1", "sprite_phase2")[phase]

    if native_tables:
        max_maps = capacity
    elif zs_ver >= 3:
        max_maps = min(capacity, 160)
    else:
        _, vanilla_count = VANILLA_SPRITE_PTRS[phase]
        max_maps = min(capacity, vanilla_count)

    for map_id in range(max_maps):
        parent, sz = parent_and_size_fn(map_id)
        if parent != map_id:
            continue

        if nt_key in native_tables:
            ptr_off = native_tables[nt_key] + map_id * 2
            if ptr_off + 2 > len(rom):
                continue
            ptr = ctp.read_u16(rom, ptr_off)
            if ptr < 0x8000:
                continue
            bank = tail_bank if map_id >= 0xA0 else 0x09
            pc = ctp.snes_to_pc((bank << 16) | ptr)
        elif map_id >= 0xA0:
            continue
        elif zs_ver >= 3:
            ptr_off = ZSV3_SPRITE_PTRS[phase] + map_id * 2
            if ptr_off + 2 > len(rom):
                continue
            ptr = ctp.read_u16(rom, ptr_off)
            if ptr < 0x8000:
                continue
            pc = ctp.snes_to_pc(0x090000 | ptr)
        else:
            table_pc, vanilla_count = VANILLA_SPRITE_PTRS[phase]
            if map_id >= vanilla_count:
                continue
            ptr_off = table_pc + map_id * 2
            if ptr_off + 2 > len(rom):
                continue
            ptr = ctp.read_u16(rom, ptr_off)
            if ptr < 0x8000:
                continue
            pc = ctp.snes_to_pc(0x090000 | ptr)

        if not (0 <= pc < len(rom)):
            continue
        p = pc
        count = 0
        while p < len(rom) and rom[p] != 0xFF and count < 64:
            if p + 2 >= len(rom):
                break
            sy = rom[p] & 0x3F
            sx = rom[p + 1] & 0x3F
            sid = rom[p + 2]
            p += 3
            count += 1
            resolved = resolve_subscreen(parent, sz, sx, sy, capacity=capacity)
            if resolved is None:
                continue
            phys, lx, ly = resolved
            out[phys].append((lx, ly, sid))
    return dict(out)


def parse_hidden_items_for_rom(
    rom: bytes,
    *,
    capacity: int,
    zs_ver: int,
    native_tables: dict[str, int],
    parent_and_size_fn: Callable[[int], tuple[int, int]],
) -> dict[int, list[tuple[int, int, int]]]:
    """Decode parent-owned hidden overworld items and bucket into physical screens.

    Matches yaze overworld_item.cc::LoadItems:
      - Vanilla: 3-byte SNES pointer at 0x0DC8B9 -> 0x0DC2F9 (128 maps, $00-$7F).
      - ZSv3: 3-byte SNES pointer at 0x0DC8B9 -> 0x012784 (160 maps, $00-$9F).
      - Rev5 native: Record 23 (`native_tables["hidden_items"]`, 192 maps).
      - Bank byte is ALWAYS `rom[0x0DC8BF] & 0x7F` (even on rev5 native ROMs).
      - Skips child pages of multi-screen areas and skips `Nothing` IDs ($00, $16).
    """
    out: dict[int, list[tuple[int, int, int]]] = defaultdict(list)
    if PC_OW_ITEMS_BANK >= len(rom):
        return {}

    bank_raw = rom[PC_OW_ITEMS_BANK]
    if bank_raw in (0x7E, 0x7F):
        return {}
    bank = bank_raw & 0x7F

    is_native = "hidden_items" in native_tables
    if is_native:
        table_pc = native_tables["hidden_items"]
        max_maps = capacity
    else:
        if PC_OW_ITEMS_PTR_LONG + 3 > len(rom):
            return {}
        snes_ptr = ctp.read_u24(rom, PC_OW_ITEMS_PTR_LONG)
        if snes_ptr == 0:
            return {}
        table_pc = ctp.snes_to_pc(snes_ptr)
        max_maps = min(capacity, 160 if zs_ver >= 3 else 128)

    for map_id in range(max_maps):
        parent, sz = parent_and_size_fn(map_id)
        if sz != 0 and parent != map_id:
            continue
        ptr_off = table_pc + map_id * 2
        if ptr_off + 2 > len(rom):
            continue
        ptr = ctp.read_u16(rom, ptr_off)
        if ptr < 0x8000:
            continue
        pc = ctp.snes_to_pc((bank << 16) | ptr)
        if not (0 <= pc < len(rom)):
            continue
        limit = min(len(rom), (pc // 0x8000 + 1) * 0x8000) if is_native else len(rom)
        p = pc
        guard = 0
        while p + 1 < limit and guard < 256:
            b1 = rom[p]
            b2 = rom[p + 1]
            if b1 == 0xFF and b2 == 0xFF:
                break
            if p + 2 >= limit:
                break
            item_id = rom[p + 2]
            p += 3
            guard += 1
            if item_id in HIDDEN_ITEM_NOTHING_IDS:
                continue
            pos = (((b2 & 0x1F) << 8) + b1) >> 1
            x = pos % 64
            y = pos >> 6
            resolved = resolve_subscreen(parent, sz, x, y, capacity=capacity)
            if resolved is None:
                continue
            phys, lx, ly = resolved
            out[phys].append((lx, ly, item_id))
    return dict(out)


def parse_holes_for_rom(
    rom: bytes,
    *,
    capacity: int,
    is_vanilla: bool,
    parent_and_size_fn: Callable[[int], tuple[int, int]],
) -> dict[int, list[tuple[int, int, int]]]:
    """Decode overworld drop-in holes (legacy 19-entry table + expanded 0x8000 bit)."""
    out: dict[int, list[tuple[int, int, int]]] = defaultdict(list)
    seen: set[tuple[int, int, int]] = set()

    if PC_OW_HOLE_ENTRANCE + OW_HOLE_COUNT <= len(rom):
        for i in range(OW_HOLE_COUNT):
            pos = ctp.read_u16(rom, PC_OW_HOLE_POS + i * 2)
            area = ctp.read_u16(rom, PC_OW_HOLE_AREA + i * 2)
            eid = rom[PC_OW_HOLE_ENTRANCE + i]
            if pos == 0xFFFF or area >= capacity:
                continue
            parent, sz = parent_and_size_fn(area)
            p = ((pos + 0x400) & 0xFFFF) >> 1
            x = p % 64
            y = p >> 6
            resolved = resolve_subscreen(parent, sz, x, y, capacity=capacity)
            if resolved is None:
                continue
            phys, lx, ly = resolved
            key = (phys, lx, ly)
            if key not in seen:
                seen.add(key)
                out[phys].append((lx, ly, eid))

    # Expanded ZSv3/Oracle entrance table can also carry holes via bit 15 of pos
    if (
        not is_vanilla
        and PC_OW_EXPANDED_ENT_MARKER < len(rom)
        and rom[PC_OW_EXPANDED_ENT_MARKER] != 0xB8
        and PC_OW_ENT_ID + OW_ENT_COUNT <= len(rom)
    ):
        for i in range(OW_ENT_COUNT):
            area = ctp.read_u16(rom, PC_OW_ENT_AREA + i * 2)
            tile = ctp.read_u16(rom, PC_OW_ENT_POS + i * 2)
            eid = rom[PC_OW_ENT_ID + i]
            if area == 0xFFFF or tile == 0xFFFF or area >= capacity:
                continue
            if (tile & 0x8000) == 0:
                continue
            parent, sz = parent_and_size_fn(area)
            idx = (tile & 0x7FFF) >> 1
            x = idx % 64
            y = idx >> 6
            resolved = resolve_subscreen(parent, sz, x, y, capacity=capacity)
            if resolved is None:
                continue
            phys, lx, ly = resolved
            key = (phys, lx, ly)
            if key not in seen:
                seen.add(key)
                out[phys].append((lx, ly, eid))

    return dict(out)


def parse_entrances_and_exits_for_rom(
    rom: bytes,
    *,
    capacity: int,
    parent_and_size_fn: Callable[[int], tuple[int, int]],
) -> tuple[dict[int, list[tuple[int, int]]], dict[int, list[tuple[int, int]]]]:
    """Decode active OW entrance and exit Tile16 coords bucketed by physical screen."""
    entrances_by_screen: dict[int, list[tuple[int, int]]] = defaultdict(list)
    exits_by_screen: dict[int, list[tuple[int, int]]] = defaultdict(list)

    if PC_OW_ENT_ID + OW_ENT_COUNT <= len(rom):
        for i in range(OW_ENT_COUNT):
            scr = ctp.read_u16(rom, PC_OW_ENT_AREA + i * 2)
            tile = ctp.read_u16(rom, PC_OW_ENT_POS + i * 2)
            eid = rom[PC_OW_ENT_ID + i]
            if scr == 0xFFFF or tile == 0xFFFF or eid >= 133 or scr >= capacity:
                continue
            parent, sz = parent_and_size_fn(scr)
            idx = (tile & 0x7FFF) >> 1
            cx = idx % 64
            cy = idx >> 6
            resolved = resolve_subscreen(parent, sz, cx, cy, capacity=capacity)
            if resolved is None:
                continue
            phys, lx, ly = resolved
            entrances_by_screen[phys].append((lx, ly))

    if PC_OW_EXIT_X + OW_EXIT_COUNT * 2 <= len(rom):
        for i in range(OW_EXIT_COUNT):
            mp = rom[PC_OW_EXIT_AREA + i]
            yp = ctp.read_u16(rom, PC_OW_EXIT_Y + i * 2)
            xp = ctp.read_u16(rom, PC_OW_EXIT_X + i * 2)
            if (xp == 0xFFFF and yp == 0xFFFF) or mp >= capacity:
                continue
            parent, sz = parent_and_size_fn(mp)
            local_m = parent & 0x3F
            origin_x = (local_m % 8) * 512
            origin_y = (local_m // 8) * 512
            fx = (xp - origin_x + 8) // 16
            fy = (yp - origin_y + 16) // 16
            resolved = resolve_subscreen(parent, sz, fx, fy, capacity=capacity)
            if resolved is None:
                continue
            phys, lx, ly = resolved
            exits_by_screen[phys].append((lx, ly))

    return dict(entrances_by_screen), dict(exits_by_screen)


# ---------------------------------------------------------------------------
# Sprite & Hazard classification (pure, testable without ROM)
# ---------------------------------------------------------------------------
def classify_overworld_sprite(
    sprite_id: int,
    *,
    is_vanilla: bool,
    sprite_props: list[tuple[bool, int, int]],
    damage_groups: tuple[tuple[int, int, int], ...] = osr.BUMP_DAMAGE_GROUPS,
    oracle_registry: dict[str, Any] | None = None,
) -> str:
    """Classify an overworld sprite ID into 'enemy', 'env_hazard', or 'harmless'.

    `hazard_count` counts both 'enemy' and 'env_hazard' sprites.
    In Oracle mode (`not is_vanilla`), `oracle_registry` overrides hijacked
    vanilla slots (e.g., $66 Stretch-Mushroom is harmless/exempt in Oracle,
    while $66 Wall Cannon is an env_hazard in vanilla).
    """
    sid = sprite_id & 0xFF

    if not is_vanilla and oracle_registry:
        reg = osr.resolve_oracle_sprite(oracle_registry, sid)
        if reg is not None:
            cat = str(reg.get("category") or "").lower()
            if (
                reg.get("hazard_exempt")
                or reg.get("harmless")
                or cat in ("npc", "utility", "decor", "object")
            ):
                return "harmless"
            if cat in ("enemy", "boss"):
                return "enemy"
            if damage_class_to_green_hp(reg.get("damage_class"), damage_groups) > 0:
                return "env_hazard"
            return "harmless"

    if not is_vanilla and sid in ORACLE_NON_HAZARD_NPC_IDS:
        return "harmless"
    if not is_vanilla and sid in osr.ORACLE_HAZARD_EXEMPT_IDS:
        return "harmless"
    if is_vanilla and sid in VANILLA_HARMLESS_OVERRIDE_IDS:
        return "harmless"

    if sid in VANILLA_ENV_HAZARD_IDS:
        return "env_hazard"

    if 0 <= sid < len(sprite_props):
        harmless_bit, hp, dmg_class = sprite_props[sid]
    else:
        harmless_bit, hp, dmg_class = True, 0, 2

    hit_hp = damage_class_to_green_hp(dmg_class, damage_groups)
    if (not harmless_bit) and hit_hp > 0:
        if 0 < hp < 255:
            return "enemy"
        return "env_hazard"
    return "harmless"


# ---------------------------------------------------------------------------
# Pure geometric metric algorithms (32x32 Tile16 & 64x64 Tile8 grids)
# ---------------------------------------------------------------------------
def compute_square_cover_widths(walk: list[list[bool]]) -> list[list[int]]:
    """Compute exact local lane width for every walkable cell.

    `width[y][x]` is the side length `k` of the largest all-walkable `k x k`
    square covering `(x, y)` (0 for non-walkable cells).
    - Straight 1-tile corridor -> every cell has width 1
    - Straight 2-tile corridor -> every cell has width 2
    - L-bend of width 2 -> every cell including corner has width 2
    - 1-tile choke neck -> neck cell has width 1

    Strictly dominated squares (contained in a strictly larger square at
    (bx+1, by), (bx, by+1), or (bx+1, by+1)) are pruned losslessly before
    stamping.
    """
    h = len(walk)
    w = len(walk[0]) if h else 0
    dp = [[0] * w for _ in range(h)]
    for y in range(h):
        row_w = walk[y]
        row_dp = dp[y]
        prev_dp = dp[y - 1] if y > 0 else None
        for x in range(w):
            if not row_w[x]:
                continue
            if x == 0 or y == 0:
                row_dp[x] = 1
            else:
                row_dp[x] = 1 + min(prev_dp[x], row_dp[x - 1], prev_dp[x - 1])

    widths = [[0] * w for _ in range(h)]
    for by in range(h):
        row_dp = dp[by]
        next_dp = dp[by + 1] if by + 1 < h else None
        for bx in range(w):
            k = row_dp[bx]
            if k == 0:
                continue
            if bx + 1 < w and row_dp[bx + 1] > k:
                continue
            if next_dp is not None and next_dp[bx] > k:
                continue
            if next_dp is not None and bx + 1 < w and next_dp[bx + 1] > k:
                continue
            y0 = by - k + 1
            x0 = bx - k + 1
            for y in range(y0, by + 1):
                wrow = widths[y]
                for x in range(x0, bx + 1):
                    if k > wrow[x]:
                        wrow[x] = k
    return widths


def _nearest_walkable_cell(
    walk: list[list[bool]],
    tx: int,
    ty: int,
    max_radius: int = 2,
) -> tuple[int, int] | None:
    """Return nearest walkable cell to (tx, ty), preferring (tx, ty) then (tx, ty+1)."""
    h = len(walk)
    w = len(walk[0]) if h else 0
    if 0 <= tx < w and 0 <= ty < h and walk[ty][tx]:
        return (tx, ty)
    # Prefer stepping south of a cave/house door first (ALTTP doorway approach)
    if 0 <= tx < w and 0 <= ty + 1 < h and walk[ty + 1][tx]:
        return (tx, ty + 1)
    best: tuple[int, int, int] | None = None
    for dy in range(-max_radius, max_radius + 1):
        for dx in range(-max_radius, max_radius + 1):
            dist = abs(dx) + abs(dy)
            if dist == 0 or dist > max_radius:
                continue
            nx, ny = tx + dx, ty + dy
            if 0 <= nx < w and 0 <= ny < h and walk[ny][nx]:
                cand = (dist, ny, nx)
                if best is None or cand < best:
                    best = cand
    return (best[2], best[1]) if best is not None else None


def _cluster_interior_anchors(
    cells: list[tuple[int, int]],
    merge_dist: int = 4,
) -> list[set[tuple[int, int]]]:
    """Merge co-located interior entrance/exit anchors within Manhattan distance <= merge_dist."""
    unique = sorted(set(cells))
    visited: set[tuple[int, int]] = set()
    clusters: list[set[tuple[int, int]]] = []
    for pt in unique:
        if pt in visited:
            continue
        comp: set[tuple[int, int]] = set()
        q = deque([pt])
        visited.add(pt)
        while q:
            cx, cy = q.popleft()
            comp.add((cx, cy))
            for other in unique:
                if other not in visited and abs(other[0] - cx) + abs(other[1] - cy) <= merge_dist:
                    visited.add(other)
                    q.append(other)
        clusters.append(comp)
    return clusters


def _connected_components_4(walk: list[list[bool]]) -> tuple[list[list[int]], list[set[tuple[int, int]]]]:
    """Label 4-connected walkable components -> (comp_id_grid, list_of_cell_sets)."""
    h = len(walk)
    w = len(walk[0]) if h else 0
    comp_id = [[-1] * w for _ in range(h)]
    comps: list[set[tuple[int, int]]] = []
    for y in range(h):
        for x in range(w):
            if not walk[y][x] or comp_id[y][x] != -1:
                continue
            cid = len(comps)
            cells: set[tuple[int, int]] = set()
            q = deque([(x, y)])
            comp_id[y][x] = cid
            while q:
                cx, cy = q.popleft()
                cells.add((cx, cy))
                for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                    nx, ny = cx + dx, cy + dy
                    if 0 <= nx < w and 0 <= ny < h and walk[ny][nx] and comp_id[ny][nx] == -1:
                        comp_id[ny][nx] = cid
                        q.append((nx, ny))
            comps.append(cells)
    return comp_id, comps


def _widest_path_bottlenecks(
    walk: list[list[bool]],
    widths: list[list[int]],
    source_cells: set[tuple[int, int]],
    target_groups: list[set[tuple[int, int]]],
) -> list[int]:
    """Max-min Dijkstra from source_cells to each target group (0 if unreachable)."""
    h = len(walk)
    w = len(walk[0]) if h else 0
    best = [[0] * w for _ in range(h)]
    heap: list[tuple[int, int, int]] = []
    for sx, sy in source_cells:
        sw = widths[sy][sx]
        if sw > best[sy][sx]:
            best[sy][sx] = sw
            heapq.heappush(heap, (-sw, sx, sy))
    while heap:
        neg_w, cx, cy = heapq.heappop(heap)
        cw = -neg_w
        if cw < best[cy][cx]:
            continue
        for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            nx, ny = cx + dx, cy + dy
            if 0 <= nx < w and 0 <= ny < h and walk[ny][nx]:
                nw = cw if cw < widths[ny][nx] else widths[ny][nx]
                if nw > best[ny][nx]:
                    best[ny][nx] = nw
                    heapq.heappush(heap, (-nw, nx, ny))
    out: list[int] = []
    for grp in target_groups:
        val = 0
        for tx, ty in grp:
            if best[ty][tx] > val:
                val = best[ty][tx]
        out.append(val)
    return out


def _mst_min_bottleneck(portal_groups: list[set[tuple[int, int]]], walk: list[list[bool]], widths: list[list[int]]) -> int | None:
    """Compute the minimum edge weight of the Maximum Spanning Tree over portal_groups."""
    m = len(portal_groups)
    if m < 2:
        return None
    edges: list[tuple[int, int, int]] = []
    for i in range(m - 1):
        targets = portal_groups[i + 1:]
        bws = _widest_path_bottlenecks(walk, widths, portal_groups[i], targets)
        for off, bw in enumerate(bws):
            if bw > 0:
                edges.append((bw, i, i + 1 + off))
    if not edges:
        return None

    # Kruskal's Maximum Spanning Tree
    edges.sort(key=lambda e: -e[0])
    parent = list(range(m))

    def find(a: int) -> int:
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    mst_weights: list[int] = []
    for bw, u, v in edges:
        ru, rv = find(u), find(v)
        if ru != rv:
            parent[ru] = rv
            mst_weights.append(bw)
            if len(mst_weights) == m - 1:
                break
    return min(mst_weights) if mst_weights else None


def _bfs_distances_in_subset(
    allowed: set[tuple[int, int]],
    sources: Iterable[tuple[int, int]],
    start_val: int = 0,
) -> dict[tuple[int, int], int]:
    dist: dict[tuple[int, int], int] = {}
    q: deque[tuple[int, int]] = deque()
    for pt in sources:
        if pt in allowed and pt not in dist:
            dist[pt] = start_val
            q.append(pt)
    while q:
        cx, cy = q.popleft()
        nd = dist[(cx, cy)] + 1
        for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            nb = (cx + dx, cy + dy)
            if nb in allowed and nb not in dist:
                dist[nb] = nd
                q.append(nb)
    return dist


def _connected_subsets_4(cells: set[tuple[int, int]]) -> list[set[tuple[int, int]]]:
    visited: set[tuple[int, int]] = set()
    comps: list[set[tuple[int, int]]] = []
    for pt in cells:
        if pt in visited:
            continue
        comp: set[tuple[int, int]] = set()
        q = deque([pt])
        visited.add(pt)
        while q:
            cx, cy = q.popleft()
            comp.add((cx, cy))
            for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                nb = (cx + dx, cy + dy)
                if nb in cells and nb not in visited:
                    visited.add(nb)
                    q.append(nb)
        comps.append(comp)
    return comps


def _connected_subsets_8(cells: set[tuple[int, int]]) -> list[set[tuple[int, int]]]:
    visited: set[tuple[int, int]] = set()
    comps: list[set[tuple[int, int]]] = []
    for pt in cells:
        if pt in visited:
            continue
        comp: set[tuple[int, int]] = set()
        q = deque([pt])
        visited.add(pt)
        while q:
            cx, cy = q.popleft()
            comp.add((cx, cy))
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    if dx == 0 and dy == 0:
                        continue
                    nb = (cx + dx, cy + dy)
                    if nb in cells and nb not in visited:
                        visited.add(nb)
                        q.append(nb)
        comps.append(comp)
    return comps


def _count_prominent_tips(
    comp: set[tuple[int, int]],
    dist_from_mouth: dict[tuple[int, int], int],
    prominence_threshold: int = 3,
) -> int:
    """Count distinct dead-end tips inside a 1-mouth cul-de-sac component.

    Uses superlevel-set union-find on `dist_from_mouth`:
      - Straight or single-chamber dead end -> 1 tip.
      - Y- or T-shaped blind alley with two >= 3-tile arms -> 2 tips.
    """
    ordered = sorted(comp, key=lambda pt: (-dist_from_mouth[pt], pt[1], pt[0]))
    parent: dict[tuple[int, int], tuple[int, int]] = {}
    peak: dict[tuple[int, int], int] = {}
    extra_tips = 0

    def find(u: tuple[int, int]) -> tuple[int, int]:
        while parent[u] != u:
            parent[u] = parent[parent[u]]
            u = parent[u]
        return u

    for pt in ordered:
        h = dist_from_mouth[pt]
        parent[pt] = pt
        peak[pt] = h
        cx, cy = pt
        neighbor_roots: set[tuple[int, int]] = set()
        for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            nb = (cx + dx, cy + dy)
            if nb in parent:
                neighbor_roots.add(find(nb))
        if not neighbor_roots:
            continue
        # Merge all neighbor roots plus pt into the highest-peak root
        all_roots = sorted(neighbor_roots | {pt}, key=lambda r: (-peak[r], r[1], r[0]))
        winner = all_roots[0]
        for other in all_roots[1:]:
            if other != pt and peak[other] - h >= prominence_threshold:
                extra_tips += 1
            parent[other] = winner
            if peak[other] > peak[winner]:
                peak[winner] = peak[other]
    return 1 + extra_tips


def analyze_screen_topology(
    walk: list[list[bool]],
    *,
    open_border_cells: dict[str, set[tuple[int, int]]] | None = None,
    interior_anchors: list[tuple[int, int]] | None = None,
    secret_positions: set[tuple[int, int]] | None = None,
    terrain_classes: list[list[str]] | None = None,
) -> dict[str, Any]:
    """Compute main-route lane width and dead-end topology on a 32x32 walkable grid.

    Parameters
    ----------
    walk:
        32x32 boolean grid (`True` for walkable land / shallow water).
    open_border_cells:
        Optional mapping `{"N": set(...), "S": set(...), "W": set(...), "E": set(...)}`
        of border cells whose seam to the neighboring screen is open & passable.
        When `None` (standalone synthetic grids), all walkable cells on each of
        the 4 screen edges are treated as open border portals.
    interior_anchors:
        Optional list of (tx, ty) active OW entrance / exit coordinates on this screen.
    secret_positions:
        Optional set of (tx, ty) hidden item / hole coordinates for reward tagging.
    terrain_classes:
        Optional 32x32 dominant terrain class grid; when provided, disconnected
        walkable islands abutting `deep_water` or `ledge` are not misclassified
        as trapped sealed pockets.
    """
    h = len(walk)
    w = len(walk[0]) if h else 0
    secrets = secret_positions or set()
    walkable_tile16_count = sum(1 for row in walk for cell in row if cell)

    if walkable_tile16_count == 0:
        return {
            "min_main_route_lane_width": None,
            "route_kind": "none",
            "portal_count": 0,
            "border_portal_sides": [],
            "interior_portal_count": 0,
            "dead_end_count": 0,
            "cul_de_sac_count": 0,
            "sealed_pocket_count": 0,
            "rewarded_dead_end_count": 0,
            "unrewarded_dead_end_count": 0,
            "walkable_tile16_count": 0,
        }

    # Resolve open cardinal border cells
    if open_border_cells is None:
        borders: dict[str, set[tuple[int, int]]] = {
            "N": {(x, 0) for x in range(w) if walk[0][x]},
            "S": {(x, h - 1) for x in range(w) if walk[h - 1][x]},
            "W": {(0, y) for y in range(h) if walk[y][0]},
            "E": {(w - 1, y) for y in range(h) if walk[y][w - 1]},
        }
    else:
        borders = {
            side: {(x, y) for (x, y) in open_border_cells.get(side, set()) if 0 <= x < w and 0 <= y < h and walk[y][x]}
            for side in ("N", "S", "W", "E")
        }

    # Resolve interior entrance / exit approach cells and cluster co-located pairs
    snapped_interior: list[tuple[int, int]] = []
    for ax, ay in (interior_anchors or ()):
        pt = _nearest_walkable_cell(walk, ax, ay, max_radius=2)
        if pt is not None:
            snapped_interior.append(pt)
    interior_clusters = _cluster_interior_anchors(snapped_interior, merge_dist=4)

    comp_id_grid, comps = _connected_components_4(walk)
    widths = compute_square_cover_widths(walk)

    # Group border portals and interior portals by connected component
    comp_border_portals: dict[int, dict[str, set[tuple[int, int]]]] = defaultdict(lambda: defaultdict(set))
    for side in ("N", "S", "W", "E"):
        for x, y in borders[side]:
            cid = comp_id_grid[y][x]
            if cid >= 0:
                comp_border_portals[cid][side].add((x, y))

    comp_interior_portals: dict[int, list[set[tuple[int, int]]]] = defaultdict(list)
    for cl in interior_clusters:
        by_cid: dict[int, set[tuple[int, int]]] = defaultdict(set)
        for x, y in cl:
            cid = comp_id_grid[y][x]
            if cid >= 0:
                by_cid[cid].add((x, y))
        for cid, pts in by_cid.items():
            comp_interior_portals[cid].append(pts)

    # --- Metric: min_main_route_lane_width ---
    # Evaluate significant multi-portal components (ignoring tiny decorative slivers
    # when a larger primary traversable region exists).
    min_significant_size = max(16, int(0.15 * walkable_tile16_count))
    component_routes: list[tuple[int, int, str]] = []  # (comp_size, bottleneck, route_kind)
    for cid, comp_cells in enumerate(comps):
        b_groups = [pts for _, pts in sorted(comp_border_portals[cid].items()) if pts]
        i_groups = comp_interior_portals[cid]
        if len(b_groups) >= 2:
            bw = _mst_min_bottleneck(b_groups, walk, widths)
            if bw is not None:
                component_routes.append((len(comp_cells), bw, "border_to_border"))
        elif len(b_groups) == 1 and len(i_groups) >= 1:
            bw = _mst_min_bottleneck(b_groups + i_groups, walk, widths)
            if bw is not None:
                component_routes.append((len(comp_cells), bw, "border_to_interior"))
        elif len(b_groups) == 0 and len(i_groups) >= 2:
            bw = _mst_min_bottleneck(i_groups, walk, widths)
            if bw is not None:
                component_routes.append((len(comp_cells), bw, "interior_to_interior"))

    min_lane_width: int | None = None
    route_kind = "none"
    if component_routes:
        sig = [r for r in component_routes if r[0] >= min_significant_size]
        chosen = sig if sig else [max(component_routes, key=lambda r: r[0])]
        min_lane_width = min(r[1] for r in chosen)
        # Prefer reporting the kind from the tightest bottleneck route
        tightest = min(chosen, key=lambda r: (r[1], -r[0]))
        route_kind = tightest[2]

    # --- Metric: dead_end_count (cul-de-sacs + sealed pockets) ---
    cul_de_sac_count = 0
    sealed_pocket_count = 0
    rewarded_dead_ends = 0

    def _touches_secret(cells: set[tuple[int, int]]) -> bool:
        if not secrets:
            return False
        for cx, cy in cells:
            if (cx, cy) in secrets:
                return True
            for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                if (cx + dx, cy + dy) in secrets:
                    return True
        return False

    def _touches_water_or_ledge(cells: set[tuple[int, int]]) -> bool:
        if terrain_classes is None:
            return False
        for cx, cy in cells:
            for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                nx, ny = cx + dx, cy + dy
                if 0 <= nx < w and 0 <= ny < h:
                    if terrain_classes[ny][nx] in ("deep_water", "ledge"):
                        return True
        return False

    for cid, comp_cells in enumerate(comps):
        all_portals: list[set[tuple[int, int]]] = (
            [pts for _, pts in sorted(comp_border_portals[cid].items()) if pts]
            + list(comp_interior_portals[cid])
        )
        if not all_portals:
            # Disconnected walkable pocket with zero portals
            if len(comp_cells) >= 4 and not _touches_water_or_ledge(comp_cells):
                sealed_pocket_count += 1
                if _touches_secret(comp_cells):
                    rewarded_dead_ends += 1
            continue

        # Build portal-route backbone (union of all portal cells + geodesic hulls)
        backbone: set[tuple[int, int]] = set()
        for pgrp in all_portals:
            backbone.update(pgrp)

        if len(all_portals) >= 2:
            dists = [_bfs_distances_in_subset(comp_cells, pgrp, start_val=0) for pgrp in all_portals]
            for i in range(len(all_portals)):
                di = dists[i]
                for j in range(i + 1, len(all_portals)):
                    dj = dists[j]
                    pair_dist = min((di[pt] for pt in all_portals[j] if pt in di), default=None)
                    if pair_dist is None:
                        continue
                    cutoff = pair_dist + 2
                    for pt in comp_cells:
                        if pt in di and pt in dj and di[pt] + dj[pt] <= cutoff:
                            backbone.add(pt)

        # Iteratively absorb multi-mouth bypass loops into backbone so blind
        # alleys branching off loops or behind mouth pillars are still detected.
        for _round in range(4):
            remainder = comp_cells - backbone
            if not remainder:
                break
            grew = False
            for sub in _connected_subsets_4(remainder):
                mouth = {
                    (cx, cy)
                    for (cx, cy) in sub
                    if any((cx + dx, cy + dy) in backbone for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)))
                }
                if not mouth:
                    continue
                mouth_clusters = _connected_subsets_8(mouth)
                if len(mouth_clusters) >= 2:
                    # Multi-mouth loop/bypass: absorb shortest connections between mouths
                    mdists = [_bfs_distances_in_subset(sub, mc, start_val=0) for mc in mouth_clusters]
                    for a in range(len(mouth_clusters)):
                        backbone.update(mouth_clusters[a])
                        da = mdists[a]
                        for b in range(a + 1, len(mouth_clusters)):
                            db = mdists[b]
                            pdist = min((da[pt] for pt in mouth_clusters[b] if pt in da), default=None)
                            if pdist is None:
                                continue
                            cutoff = pdist + 2
                            for pt in sub:
                                if pt in da and pt in db and da[pt] + db[pt] <= cutoff:
                                    backbone.add(pt)
                    grew = True
            if not grew:
                break

        # Final pass: evaluate remaining 1-mouth components as candidate cul-de-sacs
        remainder = comp_cells - backbone
        for sub in _connected_subsets_4(remainder):
            mouth = {
                (cx, cy)
                for (cx, cy) in sub
                if any((cx + dx, cy + dy) in backbone for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)))
            }
            if not mouth:
                continue
            mouth_clusters = _connected_subsets_8(mouth)
            if len(mouth_clusters) != 1:
                continue
            dist_m = _bfs_distances_in_subset(sub, mouth, start_val=1)
            if not dist_m:
                continue
            max_depth = max(dist_m.values())
            mouth_span = len(mouth)
            if max_depth >= 3 and max_depth >= mouth_span:
                tips = _count_prominent_tips(sub, dist_m, prominence_threshold=3)
                cul_de_sac_count += tips
                if _touches_secret(sub):
                    rewarded_dead_ends += 1

    dead_end_count = cul_de_sac_count + sealed_pocket_count
    active_border_sides = sorted(s for s, pts in borders.items() if pts)
    return {
        "min_main_route_lane_width": min_lane_width,
        "route_kind": route_kind,
        "portal_count": len(active_border_sides) + len(interior_clusters),
        "border_portal_sides": active_border_sides,
        "interior_portal_count": len(interior_clusters),
        "dead_end_count": dead_end_count,
        "cul_de_sac_count": cul_de_sac_count,
        "sealed_pocket_count": sealed_pocket_count,
        "rewarded_dead_end_count": rewarded_dead_ends,
        "unrewarded_dead_end_count": max(0, dead_end_count - rewarded_dead_ends),
        "walkable_tile16_count": walkable_tile16_count,
    }


def compute_secret_density(
    secret_count: int,
    walkable_tile16_count: int,
    interactive_tile16_count: int = 0,
) -> float:
    """Compute secret density = unique secrets per 100 walkable Tile16 cells.

    Returns 0.0 when secret_count == 0. For rocky/bushy screens with very few
    walkable cells (< 16) but non-zero secrets, floors denominator at
    max(walkable + interactive, 16) to avoid divide-by-zero spikes.
    """
    if secret_count <= 0:
        return 0.0
    if walkable_tile16_count >= 16:
        denom = walkable_tile16_count
    else:
        denom = max(walkable_tile16_count + interactive_tile16_count, 16)
    return round((secret_count * 100.0) / denom, 4)


# ---------------------------------------------------------------------------
# Percentile statistics & Vanilla 5-95 band comparison (pure)
# ---------------------------------------------------------------------------
def percentile(values: list[float], pct: float) -> float | None:
    """Linearly interpolated percentile matching Scripts/Rooms/alttp_room_corpus.py."""
    if not values:
        return None
    s = sorted(float(v) for v in values)
    if len(s) == 1:
        return round(s[0], 4)
    idx = (len(s) - 1) * pct
    lo = math.floor(idx)
    hi = math.ceil(idx)
    if lo == hi:
        return round(s[lo], 4)
    return round(s[lo] + (s[hi] - s[lo]) * (idx - lo), 4)


def summarize_metric_distribution(
    screen_records: list[dict[str, Any]],
    metric_name: str,
) -> dict[str, Any]:
    """Summarize numeric distribution & 5-95 percentile band for one metric."""
    raw = [rec["metrics"].get(metric_name) for rec in screen_records]
    vals = [float(v) for v in raw if v is not None]
    skipped = len(raw) - len(vals)
    if not vals:
        return {
            "metric": metric_name,
            "label": METRIC_LABELS.get(metric_name, metric_name),
            "unit": METRIC_UNITS.get(metric_name, ""),
            "count": 0,
            "skipped_none": skipped,
            "min": None,
            "p05": None,
            "p25": None,
            "p50": None,
            "p75": None,
            "p95": None,
            "max": None,
            "mean": None,
        }
    return {
        "metric": metric_name,
        "label": METRIC_LABELS.get(metric_name, metric_name),
        "unit": METRIC_UNITS.get(metric_name, ""),
        "count": len(vals),
        "skipped_none": skipped,
        "min": round(min(vals), 4),
        "p05": percentile(vals, 0.05),
        "p25": percentile(vals, 0.25),
        "p50": percentile(vals, 0.50),
        "p75": percentile(vals, 0.75),
        "p95": percentile(vals, 0.95),
        "max": round(max(vals), 4),
        "mean": round(sum(vals) / len(vals), 4),
    }


def compute_bands(screen_records: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {m: summarize_metric_distribution(screen_records, m) for m in METRIC_NAMES}


def compare_against_vanilla_bands(
    oracle_screens: list[dict[str, Any]],
    vanilla_bands: dict[str, dict[str, Any]],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Flag Oracle screen metrics strictly outside the vanilla [p05, p95] band."""
    metric_rank = {m: idx for idx, m in enumerate(METRIC_NAMES)}
    outliers: list[dict[str, Any]] = []
    by_metric_counts: dict[str, dict[str, int]] = {m: {"low": 0, "high": 0, "total": 0} for m in METRIC_NAMES}
    by_world_screens: dict[str, set[str]] = defaultdict(set)
    outlier_screen_ids: set[str] = set()

    for rec in oracle_screens:
        screen_outliers: list[dict[str, Any]] = []
        for m in METRIC_NAMES:
            val = rec["metrics"].get(m)
            band = vanilla_bands.get(m) or {}
            p05 = band.get("p05")
            p95 = band.get("p95")
            if val is None or p05 is None or p95 is None:
                continue
            fval = float(val)
            direction: str | None = None
            delta = 0.0
            excess = 0.0
            span = float(p95) - float(p05)
            if fval < float(p05):
                direction = "LOW"
                delta = round(fval - float(p05), 4)
                excess = round((float(p05) - fval) / span, 4) if span > 0 else round(float(p05) - fval, 4)
            elif fval > float(p95):
                direction = "HIGH"
                delta = round(fval - float(p95), 4)
                excess = round((fval - float(p95)) / span, 4) if span > 0 else round(fval - float(p95), 4)

            if direction is not None:
                entry = {
                    "map_id": rec["map_id"],
                    "map_id_int": rec["map_id_int"],
                    "label": rec["label"],
                    "world": rec["world"],
                    "metric": m,
                    "metric_label": METRIC_LABELS[m],
                    "unit": METRIC_UNITS[m],
                    "value": val,
                    "vanilla_p05": p05,
                    "vanilla_p50": band.get("p50"),
                    "vanilla_p95": p95,
                    "direction": direction,
                    "delta_from_band": delta,
                    "relative_excess": excess,
                    "details": _outlier_detail_note(rec, m),
                }
                outliers.append(entry)
                screen_outliers.append({
                    "metric": m,
                    "direction": direction,
                    "value": val,
                    "vanilla_p05": p05,
                    "vanilla_p95": p95,
                    "delta_from_band": delta,
                })
                by_metric_counts[m][direction.lower()] += 1
                by_metric_counts[m]["total"] += 1
                outlier_screen_ids.add(rec["map_id"])
                by_world_screens[rec["world"]].add(rec["map_id"])
        rec["outliers"] = screen_outliers

    outliers.sort(key=lambda o: (-o["relative_excess"], metric_rank[o["metric"]], o["map_id_int"]))
    summary = {
        "oracle_screens_evaluated": len(oracle_screens),
        "outlier_screen_count": len(outlier_screen_ids),
        "outlier_metric_count": len(outliers),
        "by_metric": by_metric_counts,
        "by_world_outlier_screens": {w: len(s) for w, s in sorted(by_world_screens.items())},
    }
    return outliers, summary


def _outlier_detail_note(rec: dict[str, Any], metric: str) -> str:
    bd = rec.get("breakdown") or {}
    if metric == "min_main_route_lane_width":
        sides = ",".join(bd.get("border_portal_sides") or []) or "none"
        return f"route={bd.get('route_kind', 'n/a')} borders=[{sides}] doors={bd.get('interior_portal_count', 0)}"
    if metric == "dead_end_count":
        return (
            f"cul_de_sac={bd.get('cul_de_sac_count', 0)} "
            f"sealed={bd.get('sealed_pocket_count', 0)} "
            f"unrewarded={bd.get('unrewarded_dead_end_count', 0)}"
        )
    if metric == "walkable_fraction":
        return (
            f"deep_water={bd.get('deep_water_fraction', 0.0):.2f} "
            f"solid={bd.get('solid_fraction', 0.0):.2f} "
            f"traversable={bd.get('traversable_fraction', 0.0):.2f}"
        )
    if metric in ("sprite_count", "hazard_count"):
        return (
            f"enemies={bd.get('enemy_count', 0)} "
            f"env_hazards={bd.get('env_hazard_sprite_count', 0)} "
            f"harmless={bd.get('harmless_sprite_count', 0)}"
        )
    if metric == "secret_density":
        return (
            f"secrets={bd.get('secret_count', 0)} "
            f"(items={bd.get('hidden_item_count', 0)}, holes={bd.get('hole_count', 0)}) "
            f"walkable_t16={bd.get('walkable_tile16_count', 0)}"
        )
    return ""


# ---------------------------------------------------------------------------
# Full ROM Context (Vanilla ALTTP US 1.0, ZSv3, and Rev5 OOSOW192)
# ---------------------------------------------------------------------------
class OverworldMetricsContext:
    """Read-only overworld decoder supporting both Vanilla US 1.0 and Oracle rev5."""

    def __init__(
        self,
        rom: bytes,
        *,
        is_vanilla: bool | None = None,
        phase: int = 1,
        root: Path = ROOT,
        use_oracle_registry: bool = True,
    ) -> None:
        self.rom = rom
        self.root = root
        self.phase = phase
        self.zs_ver = zs_version(rom)
        native_cap, self.native_tables = ctp._native_table_addresses(rom)
        if is_vanilla is None:
            self.is_vanilla = (
                not self.native_tables
                and self.zs_ver == 0
                and vanilla_profile.is_vanilla_rom(rom)
            )
        else:
            self.is_vanilla = bool(is_vanilla)

        if self.native_tables:
            self.capacity = native_cap
        elif self.zs_ver >= 3:
            self.capacity = 160
        else:
            self.capacity = 160 if len(rom) >= 0x100000 else 128

        self.map32_table = ctp.decode_map32_table(rom) if len(rom) >= 0x267F0 else []
        self.tile16_table = _decode_tile16_table_fallback(rom)
        self.world_tile16_tables = (
            {}
            if (self.is_vanilla or sic is None)
            else sic.decode_oost_world_tile16_tables(rom)
        )
        self.page_tile16 = (
            {}
            if (self.is_vanilla or cos is None)
            else cos.load_page_tile16_overrides(rom, self.capacity)
        )
        self.ow_tt = (
            list(rom[PC_TILETYPE:PC_TILETYPE + 0x200])
            if PC_TILETYPE + 0x200 <= len(rom)
            else [0x00] * 0x200
        )
        self.edge_perms = (
            cos.load_lyra_edge_permissions(root)
            if (not self.is_vanilla and cos is not None)
            else ()
        )
        self.sprite_props = read_sprite_table_entries(rom)
        self.damage_groups = read_bump_damage_groups(rom)
        self.oracle_registry: dict[str, Any] | None = None
        if not self.is_vanilla and use_oracle_registry:
            reg_path = root / "Data" / "qa" / "oracle_sprite_registry.json"
            if reg_path.is_file():
                try:
                    self.oracle_registry = osr.load_oracle_sprite_registry(reg_path)
                except (OSError, json.JSONDecodeError):
                    self.oracle_registry = None
        self.labels = {} if self.is_vanilla else _load_resource_labels_safe(root)

        self._parent_cache: dict[int, tuple[int, int]] = {}
        self._grid_cache: dict[int, list[list[int]]] = {}
        self._class_grid_cache: dict[int, list[list[str]]] = {}

        # Pre-bucket parent-owned entity tables into physical screens
        self.sprites_by_screen = parse_sprites_for_rom(
            rom,
            phase=phase,
            capacity=self.capacity,
            zs_ver=self.zs_ver,
            native_tables=self.native_tables,
            parent_and_size_fn=self.parent_and_size,
        )
        self.hidden_items_by_screen = parse_hidden_items_for_rom(
            rom,
            capacity=self.capacity,
            zs_ver=self.zs_ver,
            native_tables=self.native_tables,
            parent_and_size_fn=self.parent_and_size,
        )
        self.holes_by_screen = parse_holes_for_rom(
            rom,
            capacity=self.capacity,
            is_vanilla=self.is_vanilla,
            parent_and_size_fn=self.parent_and_size,
        )
        self.entrances_by_screen, self.exits_by_screen = parse_entrances_and_exits_for_rom(
            rom,
            capacity=self.capacity,
            parent_and_size_fn=self.parent_and_size,
        )

    def parent_and_size(self, area_id: int) -> tuple[int, int]:
        """Return (parent_id, size_code: 0=Small, 1=Large, 2=Wide, 3=Tall).

        Verified against yaze OverworldMap::LoadAreaInfo() (overworld_map.cc:505-547):
          - Vanilla (< $80): parent from $125EC; size from $1788D where 0=Large, 1=Small.
          - Vanilla ($81/$82/$89/$8A): Zora's Domain Large area (parent=$81, size=1).
          - ZSv3 (< $A0): parent from $140998; size enum from $1788D (0/1/2/3).
          - Rev5 native (>= $A0): parent and size enum from native directory.
        """
        cached = self._parent_cache.get(area_id)
        if cached is not None:
            return cached

        if (
            "parent" in self.native_tables
            and "area_size" in self.native_tables
            and self.native_tables["parent"] + area_id < len(self.rom)
        ):
            p = self.rom[self.native_tables["parent"] + area_id]
            parent = p if p < self.capacity else area_id
            sz_off = self.native_tables["area_size"] + parent
            sz = self.rom[sz_off] if sz_off < len(self.rom) else 0
            if sz > 3:
                sz = 0
        elif area_id >= 0xA0:
            parent, sz = area_id, 0
        elif self.zs_ver >= 3 and PC_ZS_PARENT_EXPANDED + area_id < len(self.rom):
            p = self.rom[PC_ZS_PARENT_EXPANDED + area_id]
            parent = p if p < self.capacity else area_id
            sz = self.rom[PC_SCREEN_SIZE + parent] if PC_SCREEN_SIZE + parent < len(self.rom) else 0
            if sz > 3:
                sz = 0
        else:
            if area_id < 0x80:
                base = 0x40 if area_id >= 0x40 else 0x00
                off = PC_VANILLA_PARENT + (area_id & 0x3F)
                parent = (base + self.rom[off]) if off < len(self.rom) else area_id
                if PC_SCREEN_SIZE + parent < len(self.rom):
                    sz = 1 if self.rom[PC_SCREEN_SIZE + parent] == 0 else 0
                else:
                    sz = 0
            elif area_id in (0x81, 0x82, 0x89, 0x8A):
                parent, sz = 0x81, 1
            else:
                parent, sz = area_id, 0

        self._parent_cache[area_id] = (parent, sz)
        return parent, sz

    def screen_grid(self, map_id: int) -> list[list[int]]:
        g = self._grid_cache.get(map_id)
        if g is None:
            if not self.map32_table:
                g = [[0] * 32 for _ in range(32)]
            else:
                g = ctp.decode_map16_grid(self.rom, map_id, self.map32_table, self.native_tables)
            self._grid_cache[map_id] = g
        return g

    def tile16_words(self, map_id: int, tid: int) -> tuple[int, int, int, int]:
        if not self.is_vanilla:
            override = self.page_tile16.get((map_id, tid))
            if override is not None:
                return override
            world = map_id // 0x40
            table = self.world_tile16_tables.get(world, self.tile16_table)
        else:
            table = self.tile16_table
        if 0 <= tid < len(table):
            return table[tid]
        return (0, 0, 0, 0)

    def tile16_quadrant_types(self, map_id: int, tid: int) -> tuple[int, int, int, int]:
        w0, w1, w2, w3 = self.tile16_words(map_id, tid)
        if self.is_vanilla or cos is None:
            return (
                self.ow_tt[w0 & 0x1FF],
                self.ow_tt[w1 & 0x1FF],
                self.ow_tt[w2 & 0x1FF],
                self.ow_tt[w3 & 0x1FF],
            )
        return (
            cos.effective_tile8_type(map_id, w0, self.ow_tt),
            cos.effective_tile8_type(map_id, w1, self.ow_tt),
            cos.effective_tile8_type(map_id, w2, self.ow_tt),
            cos.effective_tile8_type(map_id, w3, self.ow_tt),
        )

    def class_grid(self, map_id: int) -> list[list[str]]:
        cached = self._class_grid_cache.get(map_id)
        if cached is not None:
            return cached
        sg = self.screen_grid(map_id)
        cls_grid: list[list[str]] = []
        for y in range(32):
            row: list[str] = []
            for x in range(32):
                q_types = self.tile16_quadrant_types(map_id, sg[y][x])
                q_cls = (
                    classify_tiletype(q_types[0]),
                    classify_tiletype(q_types[1]),
                    classify_tiletype(q_types[2]),
                    classify_tiletype(q_types[3]),
                )
                row.append(tile16_summary_class_from_quadrants(q_cls))
            cls_grid.append(row)
        self._class_grid_cache[map_id] = cls_grid
        return cls_grid

    def special_seam_permitted(self, map_a: int, map_b: int, axis: str) -> bool:
        if self.is_vanilla:
            # Vanilla special areas only connect internally within Zora's Domain ($81/$82/$89/$8A)
            zora = {0x81, 0x82, 0x89, 0x8A}
            return map_a in zora and map_b in zora
        if not (0x80 <= map_a < 0xC0 and 0x80 <= map_b < 0xC0):
            return True
        if len(self.edge_perms) < 64:
            return True
        pa = self.edge_perms[map_a - 0x80]
        pb = self.edge_perms[map_b - 0x80]
        if axis == "H":
            return bool((pa & EG_R) or (pb & EG_L))
        return bool((pa & EG_D) or (pb & EG_U))

    def cardinal_neighbors(self, map_id: int) -> dict[str, int | None]:
        """Return permitted neighbor map IDs for N, S, W, E (or None at world boundary)."""
        ws = map_id & 0xC0
        local = map_id - ws
        col, row = local % 8, local // 8
        out: dict[str, int | None] = {"N": None, "S": None, "W": None, "E": None}

        if row > 0:
            nb = map_id - 8
            if ws < 0x80 or self.special_seam_permitted(nb, map_id, "V"):
                out["N"] = nb
        if row < 7 and map_id + 8 < self.capacity:
            nb = map_id + 8
            if ws < 0x80 or self.special_seam_permitted(map_id, nb, "V"):
                out["S"] = nb
        if col > 0:
            nb = map_id - 1
            if ws < 0x80 or self.special_seam_permitted(nb, map_id, "H"):
                out["W"] = nb
        if col < 7 and map_id + 1 < self.capacity:
            nb = map_id + 1
            if ws < 0x80 or self.special_seam_permitted(map_id, nb, "H"):
                out["E"] = nb

        if not self.is_vanilla:
            for lw_map, sw_map in CROSS_WORLD_SEAMS:
                if sw_map >= self.capacity:
                    continue
                if map_id == lw_map:
                    out["E"] = sw_map
                elif map_id == sw_map:
                    out["W"] = lw_map

        return out

    def open_border_cells(self, map_id: int, walk: list[list[bool]]) -> dict[str, set[tuple[int, int]]]:
        """Return walkable border cells whose opposing neighbor cell is also walkable land."""
        neighbors = self.cardinal_neighbors(map_id)
        borders: dict[str, set[tuple[int, int]]] = {"N": set(), "S": set(), "W": set(), "E": set()}

        nb_n = neighbors["N"]
        if nb_n is not None:
            n_cls = self.class_grid(nb_n)
            for x in range(32):
                if walk[0][x] and n_cls[31][x] in WALKABLE_LAND_CLASSES:
                    borders["N"].add((x, 0))

        nb_s = neighbors["S"]
        if nb_s is not None:
            s_cls = self.class_grid(nb_s)
            for x in range(32):
                if walk[31][x] and s_cls[0][x] in WALKABLE_LAND_CLASSES:
                    borders["S"].add((x, 31))

        nb_w = neighbors["W"]
        if nb_w is not None:
            w_cls = self.class_grid(nb_w)
            for y in range(32):
                if walk[y][0] and w_cls[y][31] in WALKABLE_LAND_CLASSES:
                    borders["W"].add((0, y))

        nb_e = neighbors["E"]
        if nb_e is not None:
            e_cls = self.class_grid(nb_e)
            for y in range(32):
                if walk[y][31] and e_cls[y][0] in WALKABLE_LAND_CLASSES:
                    borders["E"].add((31, y))

        return borders

    def world_name(self, map_id: int) -> str:
        if self.is_vanilla:
            if map_id < 0x40:
                return "LW"
            if map_id < 0x80:
                return "DW"
            return "SW"
        if map_id < 0x40:
            return "Kalyxo"
        if map_id < 0x80:
            return "Abyss"
        return "Special"

    def screen_label(self, map_id: int) -> str:
        key = f"0x{map_id:02x}"
        if key in self.labels:
            return self.labels[key]
        return f"{self.world_name(map_id)} ${map_id:02X}"

    def default_maps(
        self,
        *,
        include_non_playable: bool = False,
        include_vanilla_special: bool = False,
    ) -> list[int]:
        if self.is_vanilla:
            maps = list(range(0x00, min(0x80, self.capacity)))
            if include_vanilla_special:
                maps.extend(m for m in sorted(VANILLA_SPECIAL_PLAYABLE_PAGES) if m < self.capacity)
            return maps
        return [
            m
            for m in range(self.capacity)
            if include_non_playable or m not in NON_PLAYABLE_SW_PAGES
        ]

    def measure_screen(self, map_id: int) -> dict[str, Any]:
        """Compute all 6 design metrics + full breakdown for one physical screen."""
        parent, sz = self.parent_and_size(map_id)
        sg = self.screen_grid(map_id)
        cls_grid = self.class_grid(map_id)

        # Subtile (64x64) terrain class counts and terrain hazard tiles
        sub_counts: Counter[str] = Counter()
        terrain_hazard_tiles = 0
        for ty in range(32):
            for tx in range(32):
                q_types = self.tile16_quadrant_types(map_id, sg[ty][tx])
                for tt in q_types:
                    sub_counts[classify_tiletype(tt)] += 1
                    if tt in PIT_TT or tt in DAMAGE_FLOOR_TT:
                        terrain_hazard_tiles += 1

        walkable_subtiles = sub_counts["walkable"] + sub_counts["shallow_water"]
        walkable_fraction = round(walkable_subtiles / 4096.0, 4)
        shallow_water_fraction = round(sub_counts["shallow_water"] / 4096.0, 4)
        deep_water_fraction = round(sub_counts["deep_water"] / 4096.0, 4)
        interactive_fraction = round(sub_counts["interactive"] / 4096.0, 4)
        solid_fraction = round(sub_counts["solid"] / 4096.0, 4)
        traversable_fraction = round(
            (walkable_subtiles + sub_counts["deep_water"]) / 4096.0, 4
        )

        walk = [[cls_grid[y][x] in WALKABLE_LAND_CLASSES for x in range(32)] for y in range(32)]
        interactive_t16 = sum(1 for y in range(32) for x in range(32) if cls_grid[y][x] == "interactive")

        # Secrets (deduplicated hidden items + overworld holes)
        hidden_items = self.hidden_items_by_screen.get(map_id, [])
        holes = self.holes_by_screen.get(map_id, [])
        secret_positions: set[tuple[int, int]] = set()
        for lx, ly, _item_id in hidden_items:
            secret_positions.add((lx, ly))
        for lx, ly, _eid in holes:
            secret_positions.add((lx, ly))
        secret_count = len(secret_positions)

        # Topology (min main-route lane width + dead-end count)
        borders = self.open_border_cells(map_id, walk)
        interior_anchors = (
            list(self.entrances_by_screen.get(map_id, []))
            + list(self.exits_by_screen.get(map_id, []))
            + [(lx, ly) for lx, ly, _ in holes]
        )
        topo = analyze_screen_topology(
            walk,
            open_border_cells=borders,
            interior_anchors=interior_anchors,
            secret_positions=secret_positions,
            terrain_classes=cls_grid,
        )

        # Sprites & hazards
        sprites = self.sprites_by_screen.get(map_id, [])
        enemy_count = 0
        env_hazard_count = 0
        harmless_count = 0
        for _lx, _ly, sid in sprites:
            kind = classify_overworld_sprite(
                sid,
                is_vanilla=self.is_vanilla,
                sprite_props=self.sprite_props,
                damage_groups=self.damage_groups,
                oracle_registry=self.oracle_registry,
            )
            if kind == "enemy":
                enemy_count += 1
            elif kind == "env_hazard":
                env_hazard_count += 1
            else:
                harmless_count += 1
        sprite_count = len(sprites)
        hazard_count = enemy_count + env_hazard_count

        secret_density = compute_secret_density(
            secret_count,
            topo["walkable_tile16_count"],
            interactive_t16,
        )

        return {
            "map_id": f"0x{map_id:02X}",
            "map_id_int": map_id,
            "parent_id": f"0x{parent:02X}",
            "area_size": ("Small", "Large", "Wide", "Tall")[sz] if 0 <= sz <= 3 else "Small",
            "world": self.world_name(map_id),
            "label": self.screen_label(map_id),
            "metrics": {
                "min_main_route_lane_width": topo["min_main_route_lane_width"],
                "dead_end_count": topo["dead_end_count"],
                "walkable_fraction": walkable_fraction,
                "sprite_count": sprite_count,
                "hazard_count": hazard_count,
                "secret_density": secret_density,
            },
            "breakdown": {
                "route_kind": topo["route_kind"],
                "portal_count": topo["portal_count"],
                "border_portal_sides": topo["border_portal_sides"],
                "interior_portal_count": topo["interior_portal_count"],
                "cul_de_sac_count": topo["cul_de_sac_count"],
                "sealed_pocket_count": topo["sealed_pocket_count"],
                "rewarded_dead_end_count": topo["rewarded_dead_end_count"],
                "unrewarded_dead_end_count": topo["unrewarded_dead_end_count"],
                "walkable_subtiles": walkable_subtiles,
                "walkable_tile16_count": topo["walkable_tile16_count"],
                "interactive_tile16_count": interactive_t16,
                "shallow_water_fraction": shallow_water_fraction,
                "deep_water_fraction": deep_water_fraction,
                "interactive_fraction": interactive_fraction,
                "solid_fraction": solid_fraction,
                "traversable_fraction": traversable_fraction,
                "terrain_hazard_tiles": terrain_hazard_tiles,
                "enemy_count": enemy_count,
                "env_hazard_sprite_count": env_hazard_count,
                "harmless_sprite_count": harmless_count,
                "secret_count": secret_count,
                "hidden_item_count": len(hidden_items),
                "hole_count": len(holes),
            },
        }


# ---------------------------------------------------------------------------
# Map selection parsing
# ---------------------------------------------------------------------------
def _parse_map_token(tok: str) -> int:
    t = tok.strip()
    if t.startswith("$"):
        return int(t[1:], 16)
    if t.lower().startswith("0x"):
        return int(t, 16)
    if re.fullmatch(r"[0-9A-Fa-f]{1,2}", t):
        return int(t, 16)
    return int(t, 0)


def parse_map_spec(
    spec: str,
    *,
    capacity: int,
    default_maps: list[int],
) -> list[int]:
    """Parse --maps / --vanilla-maps spec into sorted physical map IDs."""
    s = (spec or "all").strip()
    low = s.lower()
    if low == "all":
        return sorted(default_maps)

    selected: set[int] = set()
    for part in s.split(","):
        tok = part.strip()
        if not tok:
            continue
        tlow = tok.lower()
        if tlow == "all":
            selected.update(default_maps)
        elif tlow in ("lw", "kalyxo"):
            selected.update(m for m in range(0x00, min(0x40, capacity)))
        elif tlow in ("dw", "abyss"):
            selected.update(m for m in range(0x40, min(0x80, capacity)))
        elif tlow in ("sw", "special"):
            sw_defaults = [m for m in default_maps if m >= 0x80]
            if sw_defaults:
                selected.update(sw_defaults)
            else:
                selected.update(m for m in range(0x80, capacity))
        elif cos is not None and tlow in cos.REGION_CORE_MAPS:
            selected.update(m for m in cos.REGION_CORE_MAPS[tlow] if m < capacity)
        else:
            sep = ".." if ".." in tok else ("-" if "-" in tok else None)
            if sep is not None:
                a_s, b_s = tok.split(sep, 1)
                a, b = _parse_map_token(a_s), _parse_map_token(b_s)
                if a > b:
                    raise ValueError(f"Descending map range: {tok!r}")
                for m in range(a, b + 1):
                    if 0 <= m < capacity:
                        selected.add(m)
            else:
                m = _parse_map_token(tok)
                if not (0 <= m < capacity):
                    raise ValueError(f"Map ID 0x{m:02X} out of ROM capacity {capacity}")
                selected.add(m)

    if not selected:
        raise ValueError(f"Empty map selection from {spec!r}")
    return sorted(selected)


# ---------------------------------------------------------------------------
# Report assembly & Markdown formatting
# ---------------------------------------------------------------------------
def build_vanilla_baseline_payload(
    vanilla_screens: list[dict[str, Any]],
    *,
    vanilla_rom_path: str | None,
    vanilla_sha256: str | None,
    canonical_us_1_0: bool,
    phase: int,
    warnings: list[str] | None = None,
) -> dict[str, Any]:
    lw_screens = [s for s in vanilla_screens if s["map_id_int"] < 0x40]
    dw_screens = [s for s in vanilla_screens if 0x40 <= s["map_id_int"] < 0x80]
    return {
        "tool": TOOL_NAME,
        "kind": "vanilla_overworld_baseline",
        "schema_version": SCHEMA_VERSION,
        "advisory": True,
        "phase": phase,
        "vanilla_rom": {
            "path": vanilla_rom_path,
            "sha256": vanilla_sha256,
            "canonical_us_1_0": canonical_us_1_0,
            "expected_us_1_0_sha256": vanilla_profile.VANILLA_US_SHA256,
        },
        "warnings": list(warnings or []),
        "screen_count": len(vanilla_screens),
        "bands": compute_bands(vanilla_screens),
        "world_bands": {
            "LW": compute_bands(lw_screens),
            "DW": compute_bands(dw_screens),
        },
        "screens": vanilla_screens,
    }


def build_comparison_report(
    oracle_screens: list[dict[str, Any]],
    vanilla_baseline: dict[str, Any],
    *,
    oracle_rom_path: str | None,
    oracle_sha256: str | None,
    phase: int,
    warnings: list[str] | None = None,
) -> dict[str, Any]:
    # Deep-copy screen dicts slightly so comparing doesn't mutate caller lists unexpectedly
    screens_copy = [dict(rec) for rec in oracle_screens]
    vanilla_bands = vanilla_baseline["bands"]
    outliers, summary = compare_against_vanilla_bands(screens_copy, vanilla_bands)
    all_warnings = list(vanilla_baseline.get("warnings") or []) + list(warnings or [])

    return {
        "tool": TOOL_NAME,
        "kind": "overworld_metrics_comparison",
        "schema_version": SCHEMA_VERSION,
        "advisory": True,
        "phase": phase,
        "oracle_rom": {
            "path": oracle_rom_path,
            "sha256": oracle_sha256,
        },
        "vanilla_rom": vanilla_baseline.get("vanilla_rom", {}),
        "vanilla_screen_count": vanilla_baseline.get("screen_count", len(vanilla_baseline.get("screens", []))),
        "warnings": all_warnings,
        "summary": summary,
        "vanilla_bands": vanilla_bands,
        "oracle_bands": compute_bands(screens_copy),
        "outliers": outliers,
        "oracle_screens": screens_copy,
    }


def _fmt_num(val: Any) -> str:
    if val is None:
        return "n/a"
    if isinstance(val, int):
        return str(val)
    if isinstance(val, float):
        if val.is_integer():
            return f"{val:.1f}"
        return f"{val:.4f}".rstrip("0").rstrip(".")
    return str(val)


def render_markdown_report(report: dict[str, Any]) -> str:
    """Render advisory JSON comparison report into a Markdown outlier table."""
    lines: list[str] = []
    oracle_info = report.get("oracle_rom") or {}
    vanilla_info = report.get("vanilla_rom") or {}
    summary = report.get("summary") or {}
    vanilla_bands = report.get("vanilla_bands") or {}
    oracle_bands = report.get("oracle_bands") or {}
    outliers = report.get("outliers") or []
    warnings = report.get("warnings") or []

    lines.append("# Overworld Design Metrics vs Vanilla ALTTP (5-95 Percentile Band)")
    lines.append("")
    lines.append("> Advisory report (`ow_metrics.py`, no gate). Oracle screens outside the vanilla ALTTP `[p05, p95]` percentile band are listed for design review.")
    lines.append("")
    lines.append(f"- **Oracle ROM:** `{oracle_info.get('path') or 'n/a'}` (SHA-256: `{(oracle_info.get('sha256') or 'n/a')[:16]}`)")
    lines.append(
        f"- **Vanilla ROM:** `{vanilla_info.get('path') or 'baseline'}` "
        f"(SHA-256: `{(vanilla_info.get('sha256') or 'n/a')[:16]}`, "
        f"canonical US 1.0: `{vanilla_info.get('canonical_us_1_0')}`)"
    )
    lines.append(
        f"- **Sprite Phase:** `{report.get('phase', 1)}` | "
        f"**Vanilla Screens:** `{report.get('vanilla_screen_count', 0)}` | "
        f"**Oracle Screens:** `{summary.get('oracle_screens_evaluated', 0)}`"
    )
    lines.append(
        f"- **Outliers:** `{summary.get('outlier_metric_count', 0)}` metric outlier(s) across "
        f"`{summary.get('outlier_screen_count', 0)}` Oracle screen(s)"
    )
    if warnings:
        lines.append("")
        for w in warnings:
            lines.append(f"- **WARNING:** {w}")
    lines.append("")

    # Band summary table
    lines.append("## Vanilla 5-95 Percentile Bands vs Oracle Distribution")
    lines.append("")
    lines.append("| Metric | Unit | Vanilla n | Vanilla p05 | Vanilla p50 | Vanilla p95 | Oracle p50 | Oracle Low | Oracle High |")
    lines.append("|---|---|---:|---:|---:|---:|---:|---:|---:|")
    by_metric = summary.get("by_metric") or {}
    for m in METRIC_NAMES:
        vb = vanilla_bands.get(m) or {}
        ob = oracle_bands.get(m) or {}
        mc = by_metric.get(m) or {}
        lines.append(
            f"| {METRIC_LABELS[m]} | `{METRIC_UNITS[m]}` | {vb.get('count', 0)} | "
            f"{_fmt_num(vb.get('p05'))} | {_fmt_num(vb.get('p50'))} | {_fmt_num(vb.get('p95'))} | "
            f"{_fmt_num(ob.get('p50'))} | {mc.get('low', 0)} | {mc.get('high', 0)} |"
        )
    lines.append("")

    # Per-world summary
    by_world = summary.get("by_world_outlier_screens") or {}
    if by_world:
        world_parts = [f"{w}: {cnt}" for w, cnt in sorted(by_world.items())]
        lines.append(f"**Outlier screens by world:** {', '.join(world_parts)}")
        lines.append("")

    # Outlier table
    lines.append("## Oracle Outlier Table (Outside Vanilla p05-p95)")
    lines.append("")
    if not outliers:
        lines.append("No Oracle screens fall outside the vanilla 5-95 percentile band for the evaluated metrics.")
    else:
        lines.append("| Map | Label | World | Metric | Oracle | Vanilla p05-p95 | Dir | Delta | Details |")
        lines.append("|---|---|---|---|---:|---|---|---:|---|")
        for o in outliers:
            band_str = f"[{_fmt_num(o['vanilla_p05'])}, {_fmt_num(o['vanilla_p95'])}]"
            delta_val = o["delta_from_band"]
            delta_str = f"+{_fmt_num(delta_val)}" if delta_val > 0 else _fmt_num(delta_val)
            lines.append(
                f"| `{o['map_id']}` | {o['label']} | {o['world']} | {o['metric_label']} | "
                f"{_fmt_num(o['value'])} | {band_str} | **{o['direction']}** | {delta_str} | {o['details']} |"
            )
    lines.append("")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Vanilla ROM resolution & CLI entry point
# ---------------------------------------------------------------------------
def resolve_vanilla_rom_path(explicit: Path | None) -> Path | None:
    if explicit is not None:
        return explicit.expanduser()
    candidates = list(vanilla_profile.default_vanilla_rom_candidates())
    if sic is not None:
        candidates.append(sic.DEFAULT_VANILLA_ROM)
    else:
        candidates.append(Path.home() / "src/hobby/roms/Legend of Zelda, The - A Link to the Past (USA).sfc")
    for cand in candidates:
        if cand.is_file():
            return cand
    return None


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="Advisory overworld design metrics vs vanilla ALTTP 5-95 percentile band (no gate)."
    )
    ap.add_argument("--rom", type=Path, default=None, help="Oracle of Secrets ROM path (read-only)")
    ap.add_argument(
        "--vanilla-rom",
        type=Path,
        default=None,
        help="Vanilla ALTTP US 1.0 ROM path (read-only; auto-detected if omitted)",
    )
    ap.add_argument(
        "--allow-nonstandard-vanilla",
        action="store_true",
        help="Allow a vanilla ROM whose SHA-256 differs from No-Intro US 1.0 (emits warning)",
    )
    ap.add_argument(
        "--vanilla-baseline-in",
        type=Path,
        default=None,
        help="Load precomputed vanilla baseline JSON instead of scanning --vanilla-rom",
    )
    ap.add_argument(
        "--write-vanilla-baseline",
        type=Path,
        default=None,
        help="Write computed vanilla baseline JSON to this path for reuse",
    )
    ap.add_argument(
        "--maps",
        default="all",
        help="Oracle map filter (default: all playable; supports kalyxo, abyss, special, regions, hex IDs/ranges)",
    )
    ap.add_argument(
        "--vanilla-maps",
        default="all",
        help="Vanilla map filter (default: all $00-$7F; supports lw, dw, hex IDs/ranges)",
    )
    ap.add_argument(
        "--include-non-playable",
        action="store_true",
        help="Include overlay/curtain/unlinked Special OW pages in Oracle evaluation",
    )
    ap.add_argument(
        "--include-vanilla-special",
        action="store_true",
        help="Include vanilla special playable maps ($80, $81/$82/$89/$8A) in vanilla baseline",
    )
    ap.add_argument(
        "--phase",
        type=int,
        choices=(0, 1, 2),
        default=1,
        help="Overworld sprite phase (0=Beginning, 1=Day/Pre-Agahnim [default], 2=Night/Post-Agahnim)",
    )
    ap.add_argument(
        "--no-oracle-registry",
        action="store_true",
        help="Disable Data/qa/oracle_sprite_registry.json overlay in Oracle mode",
    )
    ap.add_argument("--out-json", type=Path, default=None, help="Write JSON report to this path")
    ap.add_argument("--out-md", type=Path, default=None, help="Write Markdown outlier table to this path")
    ap.add_argument("--json", action="store_true", dest="stdout_json", help="Print JSON report to stdout")
    args = ap.parse_args(argv)

    if args.rom is None and args.write_vanilla_baseline is None:
        print("ERROR: specify --rom <oracle.sfc> (or --write-vanilla-baseline <path>).", file=sys.stderr)
        return 2

    # 1. Obtain vanilla baseline (either from cached JSON or by scanning vanilla ROM)
    vanilla_baseline: dict[str, Any]
    if args.vanilla_baseline_in is not None:
        if not args.vanilla_baseline_in.is_file():
            print(f"ERROR: vanilla baseline JSON not found: {args.vanilla_baseline_in}", file=sys.stderr)
            return 2
        vanilla_baseline = json.loads(args.vanilla_baseline_in.read_text(encoding="utf-8"))
        if "bands" not in vanilla_baseline:
            print(f"ERROR: invalid vanilla baseline JSON (missing 'bands'): {args.vanilla_baseline_in}", file=sys.stderr)
            return 2
    else:
        v_path = resolve_vanilla_rom_path(args.vanilla_rom)
        if v_path is None or not v_path.is_file():
            print(
                "ERROR: vanilla ALTTP US 1.0 ROM not found. Pass --vanilla-rom <path> or --vanilla-baseline-in <json>.",
                file=sys.stderr,
            )
            return 2
        v_bytes = load_rom_bytes(v_path)
        v_sha = sha256_bytes(v_bytes)
        is_canonical = v_sha == vanilla_profile.VANILLA_US_SHA256
        v_warnings: list[str] = []
        if not is_canonical:
            msg = (
                f"Vanilla ROM SHA-256 {v_sha[:16]} differs from canonical No-Intro US 1.0 "
                f"{vanilla_profile.VANILLA_US_SHA256[:16]} ({v_path})."
            )
            if not args.allow_nonstandard_vanilla:
                print(f"ERROR: {msg} Pass --allow-nonstandard-vanilla to proceed anyway.", file=sys.stderr)
                return 2
            v_warnings.append(msg)

        v_ctx = OverworldMetricsContext(
            v_bytes,
            is_vanilla=True,
            phase=args.phase,
            root=ROOT,
            use_oracle_registry=False,
        )
        v_default = v_ctx.default_maps(include_vanilla_special=args.include_vanilla_special)
        v_maps = parse_map_spec(args.vanilla_maps, capacity=v_ctx.capacity, default_maps=v_default)
        v_screens = [v_ctx.measure_screen(m) for m in v_maps]
        vanilla_baseline = build_vanilla_baseline_payload(
            v_screens,
            vanilla_rom_path=str(v_path),
            vanilla_sha256=v_sha,
            canonical_us_1_0=is_canonical,
            phase=args.phase,
            warnings=v_warnings,
        )
        if args.write_vanilla_baseline is not None:
            args.write_vanilla_baseline.parent.mkdir(parents=True, exist_ok=True)
            args.write_vanilla_baseline.write_text(
                json.dumps(vanilla_baseline, indent=2) + "\n", encoding="utf-8"
            )
            if args.rom is None:
                if args.stdout_json:
                    print(json.dumps(vanilla_baseline, indent=2))
                else:
                    print(
                        f"Wrote vanilla baseline ({len(v_screens)} screens, phase {args.phase}) -> "
                        f"{args.write_vanilla_baseline}"
                    )
                return 0

    # 2. Measure Oracle ROM and compare against vanilla 5-95 percentile bands
    if args.rom is None:
        return 0
    o_path = args.rom.expanduser()
    if not o_path.is_file():
        print(f"ERROR: Oracle ROM not found: {o_path}", file=sys.stderr)
        return 2

    o_bytes = load_rom_bytes(o_path)
    o_sha = sha256_bytes(o_bytes)
    o_warnings: list[str] = []
    if vanilla_baseline.get("phase") is not None and vanilla_baseline.get("phase") != args.phase:
        o_warnings.append(
            f"Vanilla baseline was computed for sprite phase {vanilla_baseline.get('phase')}, "
            f"while Oracle was evaluated with --phase {args.phase}."
        )

    o_ctx = OverworldMetricsContext(
        o_bytes,
        is_vanilla=False,
        phase=args.phase,
        root=ROOT,
        use_oracle_registry=not args.no_oracle_registry,
    )
    o_default = o_ctx.default_maps(include_non_playable=args.include_non_playable)
    o_maps = parse_map_spec(args.maps, capacity=o_ctx.capacity, default_maps=o_default)
    o_screens = [o_ctx.measure_screen(m) for m in o_maps]

    report = build_comparison_report(
        o_screens,
        vanilla_baseline,
        oracle_rom_path=str(o_path),
        oracle_sha256=o_sha,
        phase=args.phase,
        warnings=o_warnings,
    )
    md_text = render_markdown_report(report)

    if args.out_json is not None:
        args.out_json.parent.mkdir(parents=True, exist_ok=True)
        args.out_json.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    if args.out_md is not None:
        args.out_md.parent.mkdir(parents=True, exist_ok=True)
        args.out_md.write_text(md_text, encoding="utf-8")

    if args.stdout_json:
        print(json.dumps(report, indent=2))
    else:
        s = report["summary"]
        print(
            f"ow_metrics (advisory): {s['oracle_screens_evaluated']} Oracle screens vs "
            f"{report['vanilla_screen_count']} vanilla screens (phase {args.phase}) -> "
            f"{s['outlier_metric_count']} outlier(s) across {s['outlier_screen_count']} screen(s)"
        )
        if args.out_json is not None:
            print(f"  JSON: {args.out_json}")
        if args.out_md is not None:
            print(f"  MD:   {args.out_md}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

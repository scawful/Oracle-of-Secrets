#!/usr/bin/env python3
"""Difficulty census: compare per-room enemy hit damage against stop-save hearts.

Runs `z3ed dungeon-encounter-census` against a ROM copy and compares each room's
enemy single-hit damage (converted from vanilla ALTTP `Sprite_BumpDamageGroups`
at $06F427 / PC 0x037427) against `stop_saves.HEARTS` for that dungeon stop.

If `z3ed dungeon-encounter-census` fails (e.g. upstream SIGBUS/SIGSEGV on
certain ROMs), automatically falls back to `z3ed dungeon-key-balance` +
`z3ed dungeon-list-sprites` + direct ROM sprite property tables
(`0x6B173` HP, `0x6B266` bump damage class, `0x6B632` prize pack).

Flags:
  - `one_hit_danger`: single hit costs > 1/4 max HP (configurable `--threshold`).
  - `hazard_near_path`: hazard or high-damage enemy sits beside a forced path /
    doorway / portal (uses `--path-audit` portals when provided, else standard
    room doorway border zones).

Read-only: never modifies any ROM file.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
import json
from pathlib import Path
import subprocess
import sys
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import oracle_sprite_registry  # noqa: E402
import stop_saves  # noqa: E402
import vanilla_profile  # noqa: E402

DEFAULT_Z3ED = Path.home() / ".local" / "yaze" / "dev" / "current" / "z3ed"

# Vanilla / Oracle LoROM PC offsets (usdasm bank_06.asm:22774, yaze dungeon_sprite_audits.h)
BUMP_DAMAGE_GROUPS_PC = 0x037427  # $06F427: 10 classes x 3 bytes (green, blue, red) in 1/8 hearts
SPRITE_HEALTH_PC = 0x6B173        # $0DB173: 256 bytes
SPRITE_BUMP_PC = 0x6B266          # $0DB266: 256 bytes (low nibble = damage class 0..9)
SPRITE_PRIZE_PACK_PC = 0x6B632    # $0DB632: 256 bytes (low nibble = prize pack)

# Vanilla fallback table if ROM bytes are not supplied (e.g. pure JSON unit tests)
VANILLA_BUMP_DAMAGE_GROUPS: tuple[tuple[int, int, int], ...] = (
    (0x02, 0x01, 0x01),  # 0: 0.25 / 0.125 / 0.125 hearts
    (0x04, 0x04, 0x04),  # 1: 0.50 / 0.50 / 0.50
    (0x00, 0x00, 0x00),  # 2: 0.00 (custom/projectile-only)
    (0x08, 0x04, 0x02),  # 3: 1.00 / 0.50 / 0.25
    (0x08, 0x08, 0x08),  # 4: 1.00 / 1.00 / 1.00
    (0x10, 0x08, 0x04),  # 5: 2.00 / 1.00 / 0.50
    (0x20, 0x10, 0x08),  # 6: 4.00 / 2.00 / 1.00
    (0x20, 0x18, 0x10),  # 7: 4.00 / 3.00 / 2.00
    (0x18, 0x10, 0x08),  # 8: 3.00 / 2.00 / 1.00
    (0x40, 0x30, 0x18),  # 9: 8.00 / 6.00 / 3.00
)

MAIL_INDEX = {"green": 0, "blue": 1, "red": 2}

# Known static/trap/corridor-blocking hazard sprite IDs (vanilla ALTTP IDs):
# includes 0-HP traps like Poltergeist (0xEF) and SpikeBlock/EyeLaser/Cannons.
HAZARD_SPRITE_IDS: frozenset[int] = frozenset({
    0x65, 0x66, 0x67,  # Wall cannons / fireball shooters
    0x8A,              # SpikeBlock (moving spike trap)
    0x94, 0x95, 0x96,  # EyeLaser / Firebar / Pirogusu
    0xA1,              # Freezor / IceMan
    0xC7, 0xCA,        # FuzzyStack / ChainChomp
    0xEF,              # Poltergeist (0-HP awake trap)
})

# Standard ALTTP doorway / stair-throat border zones in 16x16 sprite tile coords (0..31)
# N/S center & quadrant doors: x in [5..9, 13..18, 22..26], y near 2..5 or 26..29
# W/E center & quadrant doors: y in [5..9, 13..18, 22..26], x near 2..5 or 26..29
DOOR_ANCHOR_COORDS: tuple[tuple[int, int], ...] = (
    (7, 3), (15, 3), (24, 3),      # North doors
    (7, 28), (15, 28), (24, 28),   # South doors
    (3, 7), (3, 15), (3, 24),      # West doors
    (28, 7), (28, 15), (28, 24),   # East doors
)


@dataclass
class SpriteProperties:
    hp: int
    bump: int
    prize_pack: int

    @property
    def damage_class(self) -> int:
        return self.bump & 0x0F

    def is_enemy(self, overlord: bool = False) -> bool:
        return (not overlord) and 0 < self.hp < 255


@dataclass
class EnemyFlag:
    sprite_id: str
    name: str
    count: int
    damage_class: int
    hit_hp: int
    hit_hearts: float
    hp_fraction: float
    placements: list[dict[str, int]] = field(default_factory=list)


@dataclass
class HazardFlag:
    sprite_id: str
    name: str
    x: int
    y: int
    reason: str
    hit_hp: int
    nearest_anchor: tuple[int, int]
    distance: int


@dataclass
class RoomDifficultyResult:
    room_id: int
    stop_id: str
    stop_label: str
    stop_hearts: int
    max_hp: int
    threshold_hp: float
    max_hit_hp: int
    enemy_count: int
    one_hit_danger: bool
    hazard_near_path: bool
    dangerous_enemies: list[EnemyFlag] = field(default_factory=list)
    path_hazards: list[HazardFlag] = field(default_factory=list)

    @property
    def flagged(self) -> bool:
        return self.one_hit_danger or self.hazard_near_path

    def to_dict(self) -> dict[str, Any]:
        return {
            "room": f"0x{self.room_id:03X}",
            "stop": self.stop_id,
            "stop_label": self.stop_label,
            "stop_hearts": self.stop_hearts,
            "max_hp": self.max_hp,
            "threshold_hp": self.threshold_hp,
            "max_hit_hp": self.max_hit_hp,
            "max_hit_hearts": round(self.max_hit_hp / 8.0, 3),
            "enemy_count": self.enemy_count,
            "one_hit_danger": self.one_hit_danger,
            "hazard_near_path": self.hazard_near_path,
            "flagged": self.flagged,
            "dangerous_enemies": [
                {
                    "sprite_id": e.sprite_id,
                    "name": e.name,
                    "count": e.count,
                    "damage_class": e.damage_class,
                    "hit_hp": e.hit_hp,
                    "hit_hearts": round(e.hit_hearts, 3),
                    "hp_fraction": round(e.hp_fraction, 3),
                    "placements": e.placements,
                }
                for e in self.dangerous_enemies
            ],
            "path_hazards": [
                {
                    "sprite_id": h.sprite_id,
                    "name": h.name,
                    "x": h.x,
                    "y": h.y,
                    "reason": h.reason,
                    "hit_hp": h.hit_hp,
                    "nearest_anchor": list(h.nearest_anchor),
                    "distance": h.distance,
                }
                for h in self.path_hazards
            ],
        }


def read_bump_damage_groups(rom_bytes: bytes | None) -> tuple[tuple[int, int, int], ...]:
    """Read 10x3 Sprite_BumpDamageGroups table from ROM bytes, or return vanilla."""
    if rom_bytes is None or len(rom_bytes) < BUMP_DAMAGE_GROUPS_PC + 30:
        return VANILLA_BUMP_DAMAGE_GROUPS
    return tuple(
        (
            rom_bytes[BUMP_DAMAGE_GROUPS_PC + i * 3],
            rom_bytes[BUMP_DAMAGE_GROUPS_PC + i * 3 + 1],
            rom_bytes[BUMP_DAMAGE_GROUPS_PC + i * 3 + 2],
        )
        for i in range(10)
    )


def read_sprite_properties(rom_bytes: bytes) -> list[SpriteProperties]:
    """Read 256 sprite HP/bump/prize-pack entries directly from ROM."""
    needed = max(SPRITE_HEALTH_PC, SPRITE_BUMP_PC, SPRITE_PRIZE_PACK_PC) + 256
    if len(rom_bytes) < needed:
        raise ValueError(f"ROM too small ({len(rom_bytes)} bytes) to read sprite properties")
    return [
        SpriteProperties(
            hp=rom_bytes[SPRITE_HEALTH_PC + sid],
            bump=rom_bytes[SPRITE_BUMP_PC + sid],
            prize_pack=rom_bytes[SPRITE_PRIZE_PACK_PC + sid] & 0x0F,
        )
        for sid in range(256)
    ]


def damage_class_to_hp(
    damage_class: int,
    mail: str = "green",
    groups: tuple[tuple[int, int, int], ...] = VANILLA_BUMP_DAMAGE_GROUPS,
) -> int:
    """Convert ALTTP bump damage class (0..9) to 1/8-heart HP units."""
    if damage_class < 0 or damage_class >= len(groups):
        return 0
    return groups[damage_class][MAIL_INDEX[mail]]


def parse_hex_int(value: str | int) -> int:
    if isinstance(value, int):
        return value
    s = str(value).strip()
    if s.startswith("$"):
        s = "0x" + s[1:]
    return int(s, 16)


def parse_path_audit_portals(path_audit_json: dict[str, Any] | None) -> dict[int, list[tuple[int, int]]]:
    """Extract per-room portal coords (converted from 8x8 tile to 16x16 sprite grid)."""
    if not path_audit_json:
        return {}
    portals_by_room: dict[int, list[tuple[int, int]]] = {}
    rooms = path_audit_json.get("rooms") or []
    for entry in rooms:
        raw_room = entry.get("room") or entry.get("room_id")
        if raw_room is None:
            continue
        room_id = parse_hex_int(raw_room)
        pts: list[tuple[int, int]] = []
        for portal in entry.get("portals") or []:
            tx = portal.get("x")
            ty = portal.get("y")
            if tx is None or ty is None:
                continue
            # path-audit uses 8x8 tiles (0..63); sprites use 16x16 tiles (0..31)
            pts.append((int(tx) // 2, int(ty) // 2))
        if pts:
            portals_by_room[room_id] = pts
    return portals_by_room


def run_z3ed_encounter_census(
    z3ed_path: Path,
    rom_path: Path,
    timeout_s: int = 30,
) -> tuple[dict[str, Any] | None, str | None]:
    """Run `z3ed dungeon-encounter-census --no-overworld --format=json`."""
    cmd = [
        str(z3ed_path),
        "dungeon-encounter-census",
        f"--rom={rom_path}",
        "--no-overworld",
        "--format=json",
    ]
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout_s,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return None, str(exc)

    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "").strip()
        return None, f"exit {proc.returncode}" + (f": {err[:200]}" if err else "")
    text = proc.stdout.strip()
    if not text:
        return None, "empty stdout"
    idx = text.find("{")
    if idx < 0:
        return None, "no JSON object in stdout"
    try:
        return json.loads(text[idx:]), None
    except json.JSONDecodeError as exc:
        return None, f"invalid JSON: {exc}"


def run_z3ed_key_balance(z3ed_path: Path, rom_path: Path, timeout_s: int = 30) -> dict[str, Any]:
    cmd = [
        str(z3ed_path),
        "dungeon-key-balance",
        f"--rom={rom_path}",
        "--format=json",
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout_s, check=False)
    text = (proc.stdout or "").strip()
    idx = text.find("{")
    if idx >= 0:
        return json.loads(text[idx:])
    raise RuntimeError(
        f"z3ed dungeon-key-balance failed (rc={proc.returncode}): {(proc.stderr or text)[:200]}"
    )


def run_z3ed_list_sprites(
    z3ed_path: Path,
    rom_path: Path,
    room_id: int,
    timeout_s: int = 15,
) -> list[dict[str, Any]]:
    cmd = [
        str(z3ed_path),
        "dungeon-list-sprites",
        f"--rom={rom_path}",
        f"--room=0x{room_id:03X}",
        "--format=json",
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout_s, check=True)
    data = json.loads(proc.stdout)
    container = data.get("Dungeon Room Sprites", data)
    return list(container.get("sprites") or [])


def build_stop_room_map(
    keys_json: dict[str, Any] | None,
    census_json: dict[str, Any] | None = None,
    selected_stops: set[str] | None = None,
    *,
    vanilla: bool = False,
) -> dict[int, tuple[str, str]]:
    """Map room_id -> (stop_id, stop_label) using stop_saves.STOPS or vanilla_profile."""
    if vanilla:
        return vanilla_profile.vanilla_room_to_stop(selected_stops=selected_stops)

    groups: dict[int, list[int]] = {}
    if keys_json:
        groups = stop_saves.owner_rooms(keys_json)
    elif census_json:
        for d in census_json.get("dungeons") or []:
            rooms = [parse_hex_int(r) for r in d.get("rooms") or []]
            for r in rooms:
                groups[r] = rooms

    room_to_stop: dict[int, tuple[str, str]] = {}
    for stop in stop_saves.STOPS:
        sid, label, _beat, anchor = stop[0], stop[1], stop[2], stop[3]
        if selected_stops and sid not in selected_stops:
            continue
        rooms = groups.get(anchor, [anchor])
        for r in rooms:
            room_to_stop[r] = (sid, label)
    return room_to_stop


def build_fallback_census_rooms(
    z3ed_path: Path,
    rom_path: Path,
    rom_bytes: bytes,
    room_ids: list[int],
    max_workers: int = 8,
) -> list[dict[str, Any]]:
    """Build census-compatible room dicts using `dungeon-list-sprites` + ROM tables."""
    props = read_sprite_properties(rom_bytes)

    def fetch_one(rid: int) -> dict[str, Any]:
        sprites = run_z3ed_list_sprites(z3ed_path, rom_path, rid)
        by_type: dict[int, dict[str, Any]] = {}
        raw_sprites: list[dict[str, Any]] = []
        for sp in sprites:
            sid = parse_hex_int(sp["sprite_id"])
            name = sp.get("name") or f"Sprite_{sid:02X}"
            x = int(sp.get("x", 0))
            y = int(sp.get("y", 0))
            subtype = int(sp.get("subtype", 0))
            overlord = subtype == 7
            prop = props[sid] if 0 <= sid < 256 else SpriteProperties(0, 0, 0)
            raw_sprites.append({
                "sprite_id": f"0x{sid:02X}",
                "name": name,
                "subtype": subtype,
                "x": x,
                "y": y,
                "hp": prop.hp,
                "damage": prop.damage_class,
                "overlord": overlord,
            })
            if not prop.is_enemy(overlord=overlord):
                continue
            entry = by_type.setdefault(
                sid,
                {
                    "sprite_id": f"0x{sid:02X}",
                    "name": name,
                    "count": 0,
                    "hp": prop.hp,
                    "damage": prop.damage_class,
                    "prize_pack": prop.prize_pack,
                    "placements": [],
                },
            )
            entry["count"] += 1
            entry["placements"].append({"x": x, "y": y})
        enemies = list(by_type.values())
        return {
            "room": f"0x{rid:03X}",
            "enemy_count": sum(e["count"] for e in enemies),
            "enemies": enemies,
            "all_sprites": raw_sprites,
        }

    results: list[dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        for item in pool.map(fetch_one, sorted(room_ids)):
            results.append(item)
    return results


def evaluate_room(
    room_entry: dict[str, Any],
    stop_id: str,
    stop_label: str,
    *,
    mail: str = "green",
    threshold: float = 0.25,
    hazard_radius: int = 4,
    damage_groups: tuple[tuple[int, int, int], ...] = VANILLA_BUMP_DAMAGE_GROUPS,
    portal_anchors: list[tuple[int, int]] | None = None,
    stop_hearts_override: int | None = None,
    vanilla: bool = False,
    sprite_registry: dict[str, Any] | None = None,
) -> RoomDifficultyResult:
    """Evaluate one room's encounter list against the stop's HEARTS budget."""
    room_id = parse_hex_int(room_entry["room"])
    stop_hearts = (
        stop_hearts_override
        if stop_hearts_override is not None
        else stop_saves.HEARTS[stop_id]
    )
    max_hp = stop_hearts * 8
    threshold_hp = max_hp * threshold

    if vanilla:
        eff_registry: dict[str, Any] | None = None
        eff_hazard_ids: frozenset[int] = HAZARD_SPRITE_IDS
    else:
        eff_registry = (
            sprite_registry
            if sprite_registry is not None
            else oracle_sprite_registry.load_oracle_sprite_registry()
        )
        exempt_ids = frozenset(
            parse_hex_int(x) for x in (eff_registry.get("hazard_exempt_ids") or ())
        )
        eff_hazard_ids = HAZARD_SPRITE_IDS - exempt_ids

    anchors = portal_anchors if portal_anchors else list(DOOR_ANCHOR_COORDS)
    enemies = room_entry.get("enemies") or []
    dangerous: list[EnemyFlag] = []
    path_hazards: list[HazardFlag] = []
    seen_hazard_keys: set[tuple[str, int, int]] = set()
    max_hit_hp = 0
    total_enemies = 0

    for enemy in enemies:
        count = int(enemy.get("count", 1))
        dclass = int(enemy.get("damage", 0))
        sid_str = str(enemy.get("sprite_id", "0x00"))
        sid_int = parse_hex_int(sid_str)
        name = str(enemy.get("name", sid_str))
        meta = (
            oracle_sprite_registry.resolve_oracle_sprite(
                eff_registry,
                sid_int,
                subtype=enemy.get("subtype"),
                room_id=room_id,
            )
            if eff_registry is not None
            else None
        )
        is_hazard_exempt = False
        if meta is not None:
            name = str(meta.get("oracle_name") or name)
            if meta.get("harmless") or meta.get("category") in ("decor", "utility", "npc"):
                continue
            is_hazard_exempt = bool(meta.get("hazard_exempt"))
            if meta.get("damage_class") is not None:
                dclass = int(meta["damage_class"])

        total_enemies += count
        hit_hp = damage_class_to_hp(dclass, mail=mail, groups=damage_groups)
        max_hit_hp = max(max_hit_hp, hit_hp)
        placements = [
            {"x": int(p["x"]), "y": int(p["y"])}
            for p in (enemy.get("placements") or [])
            if "x" in p and "y" in p
        ]

        is_one_hit = hit_hp > threshold_hp
        if is_one_hit:
            dangerous.append(
                EnemyFlag(
                    sprite_id=sid_str,
                    name=name,
                    count=count,
                    damage_class=dclass,
                    hit_hp=hit_hp,
                    hit_hearts=hit_hp / 8.0,
                    hp_fraction=hit_hp / max_hp if max_hp > 0 else 0.0,
                    placements=placements,
                )
            )

        is_hazard_type = (sid_int in eff_hazard_ids) and not is_hazard_exempt
        if is_hazard_type or is_one_hit:
            for p in placements:
                best_anchor = min(anchors, key=lambda a: abs(p["x"] - a[0]) + abs(p["y"] - a[1]))
                dist = abs(p["x"] - best_anchor[0]) + abs(p["y"] - best_anchor[1])
                if dist <= hazard_radius:
                    key = (sid_str, p["x"], p["y"])
                    if key not in seen_hazard_keys:
                        seen_hazard_keys.add(key)
                        reason = "hazard_sprite_near_path" if is_hazard_type else "high_dmg_enemy_near_path"
                        path_hazards.append(
                            HazardFlag(
                                sprite_id=sid_str,
                                name=name,
                                x=p["x"],
                                y=p["y"],
                                reason=reason,
                                hit_hp=hit_hp,
                                nearest_anchor=best_anchor,
                                distance=dist,
                            )
                        )

    # Also check 0-HP static hazards (e.g. SpikeBlock 0x8A; Poltergeist 0xEF in vanilla only) if raw sprites are present
    for sp in room_entry.get("all_sprites") or []:
        sid_str = str(sp.get("sprite_id", "0x00"))
        sid_int = parse_hex_int(sid_str)
        meta = (
            oracle_sprite_registry.resolve_oracle_sprite(
                eff_registry,
                sid_int,
                subtype=sp.get("subtype"),
                room_id=room_id,
            )
            if eff_registry is not None
            else None
        )
        if meta is not None and (meta.get("harmless") or meta.get("hazard_exempt")):
            continue
        if sid_int not in eff_hazard_ids:
            continue
        x, y = int(sp.get("x", 0)), int(sp.get("y", 0))
        key = (sid_str, x, y)
        if key in seen_hazard_keys:
            continue
        best_anchor = min(anchors, key=lambda a: abs(x - a[0]) + abs(y - a[1]))
        dist = abs(x - best_anchor[0]) + abs(y - best_anchor[1])
        if dist <= hazard_radius:
            seen_hazard_keys.add(key)
            dclass = int(sp.get("damage", 0))
            sp_name = str(sp.get("name", sid_str))
            if meta is not None:
                sp_name = str(meta.get("oracle_name") or sp_name)
                if meta.get("damage_class") is not None:
                    dclass = int(meta["damage_class"])
            hit_hp = damage_class_to_hp(dclass, mail=mail, groups=damage_groups)
            path_hazards.append(
                HazardFlag(
                    sprite_id=sid_str,
                    name=sp_name,
                    x=x,
                    y=y,
                    reason="hazard_sprite_near_path",
                    hit_hp=hit_hp,
                    nearest_anchor=best_anchor,
                    distance=dist,
                )
            )

    return RoomDifficultyResult(
        room_id=room_id,
        stop_id=stop_id,
        stop_label=stop_label,
        stop_hearts=stop_hearts,
        max_hp=max_hp,
        threshold_hp=threshold_hp,
        max_hit_hp=max_hit_hp,
        enemy_count=total_enemies,
        one_hit_danger=bool(dangerous),
        hazard_near_path=bool(path_hazards),
        dangerous_enemies=dangerous,
        path_hazards=path_hazards,
    )


def read_room_raw_sprites_from_rom(
    rom_bytes: bytes | None,
    room_id: int,
    props: list[SpriteProperties],
) -> list[dict[str, Any]]:
    """Decode a dungeon room's raw sprite list (including 0-HP traps) directly from ROM."""
    if rom_bytes is None or len(rom_bytes) < 0x04C29A or not (0 <= room_id <= 0x1FF):
        return []
    tbl_addr = int.from_bytes(rom_bytes[0x04C298:0x04C29A], "little")
    if tbl_addr == 0:
        return []
    tbl_pc = (((0x090000 | tbl_addr) & 0x7F0000) >> 1) | ((0x090000 | tbl_addr) & 0x7FFF)
    if tbl_pc + room_id * 2 + 2 > len(rom_bytes):
        return []
    spr_addr = int.from_bytes(rom_bytes[tbl_pc + room_id * 2:tbl_pc + room_id * 2 + 2], "little")
    if spr_addr == 0:
        return []
    p = ((((0x090000 | spr_addr) & 0x7F0000) >> 1) | ((0x090000 | spr_addr) & 0x7FFF)) + 1
    out: list[dict[str, Any]] = []
    limit = min(len(rom_bytes), p + 256)
    while p + 2 < limit and rom_bytes[p] != 0xFF:
        b0, b1, sid = rom_bytes[p], rom_bytes[p + 1], rom_bytes[p + 2]
        p += 3
        if b1 in (0xFE, 0xFD) and sid == 0xE4:
            continue
        y = b0 & 0x1F
        x = b1 & 0x1F
        subtype = ((b0 & 0x60) >> 3) | ((b1 & 0x60) >> 5)
        overlord = (b0 & 0x60) == 0x60 and (b1 & 0x60) == 0x60
        prop = props[sid] if 0 <= sid < len(props) else SpriteProperties(0, 0, 0)
        out.append({
            "sprite_id": f"0x{sid:02X}",
            "name": f"Sprite_{sid:02X}",
            "subtype": 7 if overlord else subtype,
            "x": x,
            "y": y,
            "hp": prop.hp,
            "damage": prop.damage_class,
            "overlord": overlord,
        })
    return out


def run_difficulty_census(
    *,
    rom_path: Path | None = None,
    z3ed_path: Path = DEFAULT_Z3ED,
    census_json: dict[str, Any] | None = None,
    keys_json: dict[str, Any] | None = None,
    path_audit_json: dict[str, Any] | None = None,
    selected_stops: set[str] | None = None,
    mail: str = "green",
    threshold: float = 0.25,
    hazard_radius: int = 4,
    vanilla: bool = False,
    sprite_registry: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Run the full difficulty census and return structured report dict."""
    rom_bytes: bytes | None = rom_path.read_bytes() if rom_path else None
    damage_groups = read_bump_damage_groups(rom_bytes)
    portals_by_room = parse_path_audit_portals(path_audit_json)
    eff_registry = (
        None
        if vanilla
        else (
            sprite_registry
            if sprite_registry is not None
            else oracle_sprite_registry.load_oracle_sprite_registry()
        )
    )
    rom_props = read_sprite_properties(rom_bytes) if rom_bytes is not None else []

    data_source = "provided_json"
    z3ed_census_error: str | None = None

    if census_json is None:
        if rom_path is None:
            raise ValueError("Either --rom or --census-json must be provided")
        census_json, z3ed_census_error = run_z3ed_encounter_census(z3ed_path, rom_path)
        if census_json is not None:
            data_source = "z3ed_census"
        else:
            data_source = "rom_fallback"

    if not vanilla and keys_json is None and rom_path is not None:
        keys_json = run_z3ed_key_balance(z3ed_path, rom_path)

    room_to_stop = build_stop_room_map(
        keys_json, census_json, selected_stops=selected_stops, vanilla=vanilla
    )

    if data_source == "rom_fallback":
        assert rom_path is not None and rom_bytes is not None
        census_rooms = build_fallback_census_rooms(
            z3ed_path, rom_path, rom_bytes, sorted(room_to_stop.keys())
        )
    else:
        assert census_json is not None
        census_rooms = list(census_json.get("rooms") or [])
        if rom_bytes is not None:
            enriched_rooms: list[dict[str, Any]] = []
            for entry in census_rooms:
                if "all_sprites" not in entry:
                    rid_tmp = parse_hex_int(entry["room"])
                    raw_sp = read_room_raw_sprites_from_rom(rom_bytes, rid_tmp, rom_props)
                    if raw_sp:
                        entry = {**entry, "all_sprites": raw_sp}
                enriched_rooms.append(entry)
            census_rooms = enriched_rooms

    stops_table = vanilla_profile.VANILLA_STOPS if vanilla else stop_saves.STOPS
    hearts_table = vanilla_profile.VANILLA_HEARTS if vanilla else stop_saves.HEARTS
    stop_order = [s[0] for s in stops_table]

    room_results: list[RoomDifficultyResult] = []
    for entry in census_rooms:
        rid = parse_hex_int(entry["room"])
        if rid not in room_to_stop:
            continue
        sid, slabel = room_to_stop[rid]
        eff_mail = (
            vanilla_profile.VANILLA_MAIL.get(sid, "green")
            if (vanilla and mail == "auto")
            else ("green" if mail == "auto" else mail)
        )
        res = evaluate_room(
            entry,
            sid,
            slabel,
            mail=eff_mail,
            threshold=threshold,
            hazard_radius=hazard_radius,
            damage_groups=damage_groups,
            portal_anchors=portals_by_room.get(rid),
            stop_hearts_override=hearts_table[sid],
            vanilla=vanilla,
            sprite_registry=eff_registry,
        )
        room_results.append(res)

    room_results.sort(key=lambda r: (
        stop_order.index(r.stop_id),
        r.room_id,
    ))

    by_stop: dict[str, dict[str, Any]] = {}
    for stop in stops_table:
        sid, slabel = stop[0], stop[1]
        if selected_stops and sid not in selected_stops:
            continue
        s_rooms = [r for r in room_results if r.stop_id == sid]
        flagged = [r for r in s_rooms if r.flagged]
        one_hit = [r for r in s_rooms if r.one_hit_danger]
        hazards = [r for r in s_rooms if r.hazard_near_path]
        by_stop[sid] = {
            "stop": sid,
            "label": slabel,
            "hearts": hearts_table[sid],
            "max_hp": hearts_table[sid] * 8,
            "threshold_hp": hearts_table[sid] * 8 * threshold,
            "rooms_checked": len(s_rooms),
            "flagged_rooms": len(flagged),
            "one_hit_danger_rooms": len(one_hit),
            "hazard_near_path_rooms": len(hazards),
            "max_hit_hearts": round(max((r.max_hit_hp for r in s_rooms), default=0) / 8.0, 3),
        }

    coverage_errors: list[str] = []
    if not room_results:
        coverage_errors.append(
            f"0 rooms checked (census rooms={len(census_rooms)}, stop-map rooms={len(room_to_stop)})"
        )
    if selected_stops:
        for sid in sorted(selected_stops):
            if sid not in by_stop:
                coverage_errors.append(f"selected stop {sid} is not a known stop")
            elif by_stop[sid]["rooms_checked"] == 0:
                coverage_errors.append(f"selected stop {sid} checked 0 rooms")

    return {
        "profile": "vanilla" if vanilla else "oracle",
        "coverage_errors": coverage_errors,
        "sprite_registry": "vanilla" if vanilla else "oracle",
        "data_source": data_source,
        "z3ed_census_error": z3ed_census_error,
        "mail": mail,
        "threshold": threshold,
        "hazard_radius": hazard_radius,
        "total_rooms_checked": len(room_results),
        "total_flagged_rooms": sum(1 for r in room_results if r.flagged),
        "one_hit_danger_rooms": sum(1 for r in room_results if r.one_hit_danger),
        "hazard_near_path_rooms": sum(1 for r in room_results if r.hazard_near_path),
        "stops": list(by_stop.values()),
        "flagged": [r.to_dict() for r in room_results if r.flagged],
    }


def format_text_report(report: dict[str, Any]) -> str:
    lines = [
        f"Difficulty Census (source={report['data_source']}, mail={report['mail']}, "
        f"threshold=>{report['threshold']*100:.0f}% max HP)",
    ]
    if report.get("z3ed_census_error"):
        lines.append(f"  note: z3ed dungeon-encounter-census failed ({report['z3ed_census_error']}); used ROM fallback")
    lines.append(
        f"Summary: {report['total_flagged_rooms']}/{report['total_rooms_checked']} rooms flagged "
        f"(one_hit_danger={report['one_hit_danger_rooms']}, hazard_near_path={report['hazard_near_path_rooms']})"
    )
    for err in report.get("coverage_errors", []):
        lines.append(f"  FAIL [coverage] {err}")
    lines.append("")
    lines.append("Stop  Label                 Hearts  Thresh  Checked  Flagged  1-Hit  PathHaz  MaxHit")
    for s in report["stops"]:
        lines.append(
            f"{s['stop']:<5} {s['label']:<21} {s['hearts']:>6}  "
            f"{s['threshold_hp']/8:>5.2f}H  {s['rooms_checked']:>7}  "
            f"{s['flagged_rooms']:>7}  {s['one_hit_danger_rooms']:>5}  "
            f"{s['hazard_near_path_rooms']:>7}  {s['max_hit_hearts']:>5.2f}H"
        )
    if report["flagged"]:
        lines.append("")
        lines.append("Flagged rooms:")
        for r in report["flagged"]:
            tags = []
            if r["one_hit_danger"]:
                names = ", ".join(
                    f"{e['name']}({e['sprite_id']} {e['hit_hearts']:.2f}H x{e['count']})"
                    for e in r["dangerous_enemies"]
                )
                tags.append(f"1-HIT: {names}")
            if r["hazard_near_path"]:
                hnames = ", ".join(
                    f"{h['name']}({h['sprite_id']}@{h['x']},{h['y']} d={h['distance']})"
                    for h in r["path_hazards"]
                )
                tags.append(f"PATH-HAZARD: {hnames}")
            lines.append(f"  [{r['stop']}] {r['room']} ({r['stop_hearts']}H): " + " | ".join(tags))
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--rom", type=Path, help="Path to ROM COPY to inspect (read-only)")
    ap.add_argument("--z3ed", type=Path, default=DEFAULT_Z3ED, help="Path to z3ed binary")
    ap.add_argument("--census-json", type=Path, help="Pre-generated z3ed dungeon-encounter-census JSON")
    ap.add_argument("--keys-json", type=Path, help="Pre-generated z3ed dungeon-key-balance JSON")
    ap.add_argument("--path-audit", type=Path, help="Optional z3ed dungeon-path-audit JSON for portal proximity")
    ap.add_argument("--stop", action="append", help="Filter to specific stop ID(s), e.g. D1, D5, D6 (or EP, IP, TR with --vanilla)")
    ap.add_argument("--mail", choices=("green", "blue", "red", "auto"), default="green", help="Mail tier (default: green; 'auto' uses expected mail per dungeon in --vanilla)")
    ap.add_argument("--vanilla", action="store_true", help="Use vanilla ALTTP (US 1.0) dungeon stops, heart curve, and tables")
    ap.add_argument("--threshold", type=float, default=0.25, help="One-hit max-HP fraction threshold (default: 0.25)")
    ap.add_argument("--hazard-radius", type=int, default=4, help="Manhattan tile radius for path hazards (default: 4)")
    ap.add_argument("--format", choices=("text", "json"), default="text", help="Output format")
    ap.add_argument("--fail-on-flags", action="store_true", help="Exit 1 if any rooms are flagged")
    args = ap.parse_args(argv)

    if not args.rom and not args.census_json:
        ap.error("provide --rom or --census-json")

    census_json = json.loads(args.census_json.read_text()) if args.census_json else None
    keys_json = json.loads(args.keys_json.read_text()) if args.keys_json else None
    path_audit_json = json.loads(args.path_audit.read_text()) if args.path_audit else None
    selected_stops = {s.upper() for s in args.stop} if args.stop else None

    report = run_difficulty_census(
        rom_path=args.rom,
        z3ed_path=args.z3ed,
        census_json=census_json,
        keys_json=keys_json,
        path_audit_json=path_audit_json,
        selected_stops=selected_stops,
        mail=args.mail,
        threshold=args.threshold,
        hazard_radius=args.hazard_radius,
        vanilla=args.vanilla,
    )

    if args.format == "json":
        print(json.dumps(report, indent=2))
    else:
        print(format_text_report(report))

    if report["coverage_errors"]:
        # Checked nothing: never a pass, with or without --fail-on-flags.
        return 2
    if args.fail_on_flags and report["total_flagged_rooms"] > 0:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

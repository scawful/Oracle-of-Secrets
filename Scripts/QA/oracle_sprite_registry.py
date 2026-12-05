#!/usr/bin/env python3
"""Oracle of Secrets custom sprite & ASM damage-stats registry.

Provides:
  1. `load_oracle_sprite_registry()`: fast loader for `Data/qa/oracle_sprite_registry.json`.
  2. `resolve_oracle_sprite()`: resolve true Oracle display name, ASM damage class,
     HP, harmless status, and combat-hazard exemption for a given sprite ID
     (optionally refined by subtype and/or room_id).
  3. `--generate` CLI: deterministically rebuilds `Data/qa/oracle_sprite_registry.json`
     from `Sprites/registry.csv`, ASM sprite headers, `Dungeons/enemy_damage.asm`,
     `Core/early_game_balance.asm`, and audited runtime `SprBump` overrides.
"""
from __future__ import annotations

import argparse
import csv
from functools import lru_cache
import json
from pathlib import Path
import re
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parents[1]
DEFAULT_REGISTRY_PATH = REPO_ROOT / "Data" / "qa" / "oracle_sprite_registry.json"

# Vanilla / Oracle Sprite_BumpDamageGroups ($06F427) in 1/8 hearts (green, blue, red)
BUMP_DAMAGE_GROUPS: tuple[tuple[int, int, int], ...] = (
    (0x02, 0x01, 0x01),  # 0: 0.25 / 0.125 / 0.125
    (0x04, 0x04, 0x04),  # 1: 0.50 / 0.50 / 0.50
    (0x00, 0x00, 0x00),  # 2: 0.00 / 0.00 / 0.00
    (0x08, 0x04, 0x02),  # 3: 1.00 / 0.50 / 0.25
    (0x08, 0x08, 0x08),  # 4: 1.00 / 1.00 / 1.00
    (0x10, 0x08, 0x04),  # 5: 2.00 / 1.00 / 0.50
    (0x20, 0x10, 0x08),  # 6: 4.00 / 2.00 / 1.00
    (0x20, 0x18, 0x10),  # 7: 4.00 / 3.00 / 2.00
    (0x18, 0x10, 0x08),  # 8: 3.00 / 2.00 / 1.00
    (0x40, 0x30, 0x18),  # 9: 8.00 / 6.00 / 3.00
)

# Vanilla ALTTP sprite names for key hijacked/patched slots (for audit diff clarity)
VANILLA_SLOT_NAMES: dict[int, str] = {
    0x03: "Kalyxo/Unused",
    0x05: "Unused",
    0x07: "Unused",
    0x08: "Octorok",
    0x0A: "Moldorm (unused)",
    0x0E: "Snapdragon",
    0x11: "Hinox",
    0x12: "Moblin",
    0x14: "MiniHelmasaur",
    0x1D: "Unused",
    0x20: "Sluggula",
    0x22: "Ropa",
    0x23: "RedBari",
    0x25: "TalkingTree",
    0x2C: "Lumberjacks",
    0x46: "Unused",
    0x47: "Buzzblob",
    0x49: "RedBari (unused)",
    0x4D: "Toppo",
    0x53: "ArmosKnight",
    0x55: "Zora",
    0x56: "ZoraFireball",
    0x5D: "RollerVerticalDown",
    0x5E: "RollerVerticalUp",
    0x5F: "RollerHorizontalRight",
    0x60: "RollerHorizontalLeft",
    0x66: "WallCannon",
    0x7A: "Agahnim (unused)",
    0x86: "Kodongo",
    0x88: "Mothula",
    0x8C: "Arrghus",
    0x8D: "Arrgi",
    0x8E: "Terrorpin",
    0x91: "StalfosKnight",
    0x92: "HelmasaurKing",
    0x9B: "Wizzrobe",
    0x9C: "Zoro",
    0xA2: "Kholdstare",
    0xA3: "KholdstareShell",
    0xA4: "FallingIce",
    0xA8: "Zazak",
    0xA9: "Stalfos",
    0xAB: "Gibo",
    0xAE: "Popo",
    0xAF: "Popo2",
    0xB0: "Wallmaster",
    0xB1: "Pirogusu",
    0xB4: "Poe",
    0xB7: "DwarvenSmithy",
    0xB8: "Locksmith/Zora",
    0xBE: "VitreousEye",
    0xC1: "AgahnimTeleport",
    0xC3: "Gibo",
    0xCA: "ChainChomp",
    0xCB: "TrinexxBody",
    0xCC: "TrinexxFireHead",
    0xCD: "TrinexxIceHead",
    0xCE: "Blind",
    0xCF: "Swamola",
    0xD3: "Stal",
    0xD5: "PushSwitch",
    0xEF: "Poltergeist",
}

# Decor/utility slots explicitly exempted from combat-hazard flags in Oracle mode
ORACLE_HAZARD_EXEMPT_IDS: frozenset[int] = frozenset({
    0x66,  # Stretch-Mushroom utility launch pad (hijacks vanilla Wall Cannon 0x66)
    0xEF,  # Poltergeist haunted-manor furniture (kept for atmosphere in D5 Glacia Estate)
})

# Audited runtime SprBump / HP overrides where Prep/Main ASM sets SprBump dynamically
# (overriding header !Damage or unpatched base ROM bytes) or hooks a vanilla slot.
RUNTIME_ASM_OVERRIDES: dict[int, dict[str, Any]] = {
    0x88: {
        "oracle_name": "Manhandla (D1 Boss)",
        "category": "boss",
        "harmless": False,
        "damage_class": 1,
        "hp": 8,
        "asm_source": "Sprites/Bosses/manhandla_grotto.asm",
        "notes": (
            "GrottoManhandla_TryPrep (L55), Intro Heads (L124), and Spores (L1035) in Room $005A "
            "set SprBump=#$01 (class 1 = 0.50H across all mails). Base ROM still holds vanilla "
            "Mothula class 5 (2.00H)."
        ),
    },
    0x92: {
        "oracle_name": "King Dodongo (D6 Boss)",
        "category": "boss",
        "hijacked_vanilla": True,
        "harmless": False,
        "damage_class": 3,
        "hp": 40,
        "asm_source": "Sprites/Bosses/king_dodongo_4bpp.asm",
        "notes": (
            "King Dodongo hooks vanilla Helmasaur King ($92). king_dodongo_4bpp.asm L534/L540 set "
            "SprHealth=#$28 (40 HP) and SprBump=#$83 (class 3 = 1.00H green / 0.50H blue / 0.25H red). "
            "Base ROM holds vanilla Helmasaur class 6 (4.00H)."
        ),
    },
    0xCE: {
        "oracle_name": "Twinrova (D5 Boss)",
        "category": "boss",
        "harmless": False,
        "damage_class": 4,
        "hp": 90,
        "asm_source": "Sprites/Bosses/twinrova.asm",
        "notes": (
            "twinrova.asm L114/L116 set SprHealth=#$5A (90 HP) and SprBump=#$04 "
            "(class 4 = 1.00H across all mails; ASM comment says '4 hearts' but class 4 is 1.00H). "
            "Base ROM holds vanilla Blind class 5 (2.00H)."
        ),
    },
    0xCB: {
        "oracle_name": "Kydrog (D7 Boss)",
        "category": "boss",
        "harmless": False,
        "damage_class": 7,
        "hp": 160,
        "asm_source": "Sprites/Bosses/kydrog_boss.asm",
        "notes": (
            "kydrog_boss.asm L74/L78 set SprHealth=#$A0 (160 HP) and SprBump=#$07 "
            "(class 7 = 4.00H green / 3.00H blue / 2.00H red; phase transition drops to class 5 = 2.00H at L753)."
        ),
    },
    0x7A: {
        "oracle_name": "Kydreeok (D7 Boss Body)",
        "category": "boss",
        "harmless": False,
        "damage_class": 9,
        "hp": 200,
        "asm_source": "Sprites/Bosses/kydreeok.asm",
        "notes": (
            "kydreeok.asm L211 sets SprBump=#$09 (class 9 = 8.00H green / 6.00H blue / 3.00H red) "
            "on body contact; spawned fire/ice projectiles use class 4 (1.00H)."
        ),
    },
    0xCF: {
        "oracle_name": "Kydreeok Head (D7 Boss)",
        "category": "boss",
        "harmless": False,
        "damage_class": 7,
        "hp": 200,
        "asm_source": "Sprites/Bosses/kydreeok_head.asm",
        "notes": (
            "kydreeok_head.asm L78-L79 set SprHealth=#$C8 (200 HP) and SprBump=#$07 "
            "(class 7 = 4.00H green / 3.00H blue / 2.00H red); breath attacks use class 4 (1.00H)."
        ),
    },
    0xC3: {
        "oracle_name": "Twin Cloud Mantas (D8 Boss)",
        "category": "boss",
        "harmless": False,
        "damage_class": 5,
        "hp": 100,
        "asm_source": "Sprites/Bosses/d8_boss_storm.asm",
        "notes": (
            "d8_boss.asm header uses !Damage=00/!Harmless=01 while d8_boss_storm.asm L541 sets "
            "SprBump=#$05 (class 5 = 2.00H green / 1.00H blue / 0.50H red) on storm dive and "
            "class 4 (1.00H) on orbs (L1233 / d8_boss_draw.asm L791)."
        ),
    },
    0x11: {
        "oracle_name": "Keese (Ice/Fire)",
        "category": "enemy",
        "harmless": False,
        "damage_class": 0,
        "hp": 1,
        "asm_source": "Sprites/Enemies/keese.asm",
        "notes": (
            "Hijacks vanilla Hinox ($11, class 8 = 3.00H). Default subtypes $00/$01 are 1-HP Ice/Fire "
            "Keese (class 0 = 0.25H); subtype $02 is Vampire Bat (32 HP, class 0); subtype $03 in Room "
            "$0046 is D4 Pressure Warden (24 HP, class 3 = 1.00H)."
        ),
        "subtype_overrides": {
            "0x00": {"oracle_name": "Keese (Ice)", "category": "enemy", "damage_class": 0, "hp": 1},
            "0x01": {"oracle_name": "Keese (Fire)", "category": "enemy", "damage_class": 0, "hp": 1},
            "0x02": {
                "oracle_name": "Vampire Bat (Miniboss)",
                "category": "boss",
                "damage_class": 0,
                "hp": 32,
                "asm_source": "Sprites/Bosses/vampire_bat.asm",
            },
            "0x03": {
                "oracle_name": "D4 Pressure Warden (Room $0046)",
                "category": "boss",
                "damage_class": 3,
                "hp": 24,
                "room_ids": ["0x046"],
                "asm_source": "Sprites/Bosses/d4_pressure_warden.asm",
            },
        },
    },
    0xBE: {
        "oracle_name": "Big Tektite / VitreousEye",
        "category": "boss",
        "harmless": False,
        "damage_class": 7,
        "hp": 48,
        "asm_source": "Sprites/Bosses/abyss_big_tektite.asm",
        "notes": (
            "abyss_big_tektite.asm L124-L125 set SprHealth=#$30 (48 HP) and SprBump=#$17 "
            "(class 7 = 4.00H green / 3.00H blue / 2.00H red). LW Room $0007 delegates to VitreousEye."
        ),
    },
    0xA2: {
        "oracle_name": "Octoboss",
        "category": "boss",
        "harmless": False,
        "damage_class": 7,
        "hp": 64,
        "asm_source": "Sprites/Bosses/octoboss.asm",
        "notes": "Hooks vanilla Kholdstare ($A2) main; inherits ROM class 7 (4.00H) and 64 HP.",
    },
    0xC1: {
        "oracle_name": "Dark Link (Boss)",
        "category": "boss",
        "harmless": False,
        "damage_class": 0,
        "hp": 192,
        "asm_source": "Sprites/Bosses/dark_link.asm",
        "notes": "dark_link.asm sets !Damage=0 and SprHealth=#$C0 (192 HP); contact uses class 0 (0.25H).",
    },
    0xD3: {
        "oracle_name": "Ganondorf (Finale Phase 1)",
        "category": "boss",
        "harmless": False,
        "damage_class": 4,
        "hp": 255,
        "asm_source": "Sprites/Bosses/ganondorf.asm",
        "notes": "ganondorf.asm sets !Damage=04 (class 4 = 1.00H); hits tracked in SprMiscF.",
    },
    0xA9: {
        "oracle_name": "Wolfos",
        "category": "enemy",
        "harmless": False,
        "damage_class": 3,
        "hp": 30,
        "asm_source": "Sprites/Bosses/wolfos.asm",
        "notes": (
            "wolfos.asm L325 sets SprBump=#$03 (class 3 = 1.00H green / 0.50H blue / 0.25H red) "
            "for Alpha/Ice Wolfos and #$01 (0.50H) for standard variants."
        ),
    },
    0x1D: {
        "oracle_name": "Darknut",
        "category": "enemy",
        "harmless": False,
        "damage_class": 3,
        "hp": 12,
        "asm_source": "Sprites/Enemies/darknut.asm",
        "notes": "Walk contact class 1 (0.50H); lunge contact !Darknut_LungeBump=$03 (class 3 = 1.00H).",
    },
    0xA4: {
        "oracle_name": "Pols Voice",
        "category": "enemy",
        "harmless": False,
        "damage_class": 1,
        "hp": 8,
        "asm_source": "Sprites/Enemies/pols_voice.asm",
        "notes": "pols_voice.asm sets !Health=08 and !Damage=01 (class 1 = 0.50H). Base ROM holds class 3 (1.00H).",
    },
    0x9C: {
        "oracle_name": "Pig Moblin",
        "category": "enemy",
        "harmless": False,
        "damage_class": 4,
        "hp": 12,
        "asm_source": "Sprites/Enemies/pig_moblin.asm",
        "notes": (
            "Green Fortress Guard ($00): !Damage=04 (class 4 = 1.00H across all mails). "
            "Blue Elite Captain ($01): SprBump=#$08 (class 8 = 3.00H green / 2.00H blue / 1.00H red)."
        ),
        "subtype_overrides": {
            "0x00": {"oracle_name": "Pig Moblin (Green Fortress Guard)", "damage_class": 4, "hp": 12},
            "0x01": {"oracle_name": "Pig Moblin (Blue Elite Captain)", "damage_class": 8, "hp": 20},
        },
    },
    0xA8: {
        "oracle_name": "Anti Kirby",
        "category": "enemy",
        "harmless": False,
        "damage_class": 8,
        "hp": 20,
        "asm_source": "Sprites/Enemies/anti_kirby.asm",
        "notes": "anti_kirby.asm .bump_damage table sets $81/$88/$88/$88 (class 1=0.50H or class 8=3.00H).",
    },
    0xCD: {
        "oracle_name": "Thunder Ghost",
        "category": "enemy",
        "harmless": False,
        "damage_class": 3,
        "hp": 16,
        "asm_source": "Sprites/Enemies/thunder_ghost.asm",
        "notes": "Body !Damage=01 (0.50H); spawned lightning bolts set SprBump=#$03 (class 3 = 1.00H).",
    },
    0xAE: {
        "oracle_name": "Sea Urchin",
        "category": "enemy",
        "harmless": False,
        "damage_class": 1,
        "hp": 4,
        "asm_source": "Sprites/Enemies/sea_urchin.asm",
        "notes": "Under !ENABLE_EARLY_GAME_BALANCE=1: !Health=04, !Damage=01 (class 1 = 0.50H).",
    },
    0xEF: {
        "oracle_name": "Poltergeist (Haunted Furniture)",
        "category": "decor",
        "harmless": False,
        "hazard_exempt": True,
        "damage_class": 4,
        "hp": 1,
        "asm_source": "Sprites/Enemies/poltergeist.asm",
        "notes": (
            "Haunted-manor furniture (subtypes $00-$15) in D5 Glacia Estate. "
            "Exempted from combat-hazard flags per scawful design intent (preserve haunted furniture density)."
        ),
    },
    0x66: {
        "oracle_name": "Stretch-Mushroom (Utility Pad)",
        "category": "utility",
        "harmless": True,
        "hazard_exempt": True,
        "damage_class": 0,
        "hp": 0,
        "asm_source": "Sprites/Objects/stretch_mushroom.asm",
        "notes": (
            "Hijacks vanilla Wall Cannon ($66). Minish Cap chasm-launch utility pad (!Harmless=01, !Damage=00). "
            "Exempted from combat-hazard flags."
        ),
    },
}

# Vanilla sprite property table patches in Dungeons/enemy_damage.asm & Core/early_game_balance.asm
# (These do not hijack the sprite identity, only patch $0DB266/$0DB173 in Oracle ASM builds.)
VANILLA_DAMAGE_PATCHES: dict[int, dict[str, Any]] = {
    0x12: {"oracle_name": "Moblin", "damage_class": 1, "asm_source": "Dungeons/enemy_damage.asm", "notes": "org $0DB266+$12 : db $01 (0.50H)"},
    0x20: {"oracle_name": "Sluggula", "damage_class": 4, "asm_source": "Core/early_game_balance.asm", "notes": "org $0DB266+$20 : db $04 (class 6 -> 4, 1.00H)"},
    0x23: {"oracle_name": "Red Bari", "damage_class": 1, "asm_source": "Core/early_game_balance.asm", "notes": "org $0DB266+$23 : db $01 (class 3 -> 1, 0.50H)"},
    0x53: {"oracle_name": "Armos Knight", "damage_class": 3, "hp": 64, "asm_source": "Dungeons/enemy_damage.asm", "notes": "org $0DB266+$53 : db $13 (class 3 = 1.00H), HP=64"},
    0x55: {"oracle_name": "Zora", "damage_class": 3, "asm_source": "Dungeons/enemy_damage.asm", "notes": "org $0DB266+$55 : db $03 (1.00H)"},
    0x56: {"oracle_name": "Zora Fireball", "damage_class": 3, "asm_source": "Dungeons/enemy_damage.asm", "notes": "org $0DB266+$56 : db $03 (1.00H)"},
    0x58: {"oracle_name": "Crab", "damage_class": 1, "asm_source": "Core/early_game_balance.asm", "notes": "org $0DB266+$58 : db $01 (class 3 -> 1, 0.50H)"},
    0x5D: {"oracle_name": "Roller (Vertical Down)", "damage_class": 5, "asm_source": "Dungeons/enemy_damage.asm", "notes": "org $0DB266+$5D : db $05 (2.00H)"},
    0x5E: {"oracle_name": "Roller (Vertical Up)", "damage_class": 5, "asm_source": "Dungeons/enemy_damage.asm", "notes": "org $0DB266+$5E : db $05 (2.00H)"},
    0x5F: {"oracle_name": "Roller (Horizontal Right)", "damage_class": 5, "asm_source": "Dungeons/enemy_damage.asm", "notes": "org $0DB266+$5F : db $05 (2.00H)"},
    0x60: {"oracle_name": "Roller (Horizontal Left)", "damage_class": 5, "asm_source": "Dungeons/enemy_damage.asm", "notes": "org $0DB266+$60 : db $05 (2.00H)"},
    0x8C: {"oracle_name": "Arrghus", "damage_class": 4, "asm_source": "Dungeons/enemy_damage.asm", "notes": "org $0DB266+$8C : db $14 (class 4 = 1.00H)"},
    0x8D: {"oracle_name": "Arrgi", "damage_class": 4, "asm_source": "Dungeons/enemy_damage.asm", "notes": "org $0DB266+$8D : db $14 (class 4 = 1.00H)"},
    0x91: {"oracle_name": "Stalfos Knight", "damage_class": 4, "asm_source": "Dungeons/enemy_damage.asm", "notes": "org $0DB266+$91 : db $04 (class 5 -> 4, 1.00H)"},
    0x9B: {"oracle_name": "Wizzrobe", "damage_class": 3, "asm_source": "Core/early_game_balance.asm", "notes": "org $0DB266+$9B : db $03 (class 6 -> 3, 1.00H)"},
    0x99: {"oracle_name": "Pengator", "damage_class": 3, "asm_source": "Core/early_game_balance.asm", "notes": "org $0DB266+$99 : db $03 (class 5 -> 3, 1.00H)"},
    0xA1: {"oracle_name": "Freezor", "damage_class": 5, "asm_source": "Core/early_game_balance.asm", "notes": "org $0DB266+$A1 : db $05 (class 6 -> 5, 2.00H)"},
    0xC9: {"oracle_name": "Tektite / Firebat", "damage_class": 3, "asm_source": "Core/early_game_balance.asm", "notes": "org $0DB266+$C9 : db $03 (class 5 -> 3, 1.00H)"},
    0xCA: {"oracle_name": "Chain Chomp", "damage_class": 5, "asm_source": "Dungeons/enemy_damage.asm", "notes": "org $0DB330 ($0DB266+$CA) : db $05 (class 6 -> 5, 2.00H)"},
}


def _parse_asm_int(raw: str | None) -> int | None:
    if not raw:
        return None
    s = raw.strip()
    try:
        if s.startswith("$"):
            return int(s[1:], 16)
        if s.lower().startswith("0x"):
            return int(s, 16)
        return int(s, 10)
    except ValueError:
        return None


def _parse_hex_id(raw: str | int) -> int:
    if isinstance(raw, int):
        return raw
    s = str(raw).strip()
    if s.startswith("$"):
        s = "0x" + s[1:]
    return int(s, 16)


def _damage_hearts(damage_class: int | None) -> tuple[float | None, float | None, float | None]:
    if damage_class is None or not (0 <= damage_class < len(BUMP_DAMAGE_GROUPS)):
        return (None, None, None)
    g, b, r = BUMP_DAMAGE_GROUPS[damage_class]
    return (round(g / 8.0, 3), round(b / 8.0, 3), round(r / 8.0, 3))


def _extract_asm_header(repo_root: Path, paths: list[str]) -> dict[str, int | None]:
    out: dict[str, int | None] = {"hp": None, "damage": None, "harmless": None, "boss": None}
    for rel in paths:
        fp = repo_root / rel
        if not fp.exists():
            continue
        txt = fp.read_text(errors="ignore")
        for key, field in (("!Health", "hp"), ("!Damage", "damage"), ("!Harmless", "harmless"), ("!Boss", "boss")):
            m = re.search(rf"^\s*{re.escape(key)}\s*=\s*([^\s;]+)", txt, re.M)
            if m and out[field] is None:
                out[field] = _parse_asm_int(m.group(1))
    return out


def _infer_category(paths: list[str], boss_flag: int | None, harmless_flag: int | None) -> str:
    if any("Bosses/" in p for p in paths) or boss_flag == 1:
        return "boss"
    if any("Enemies/" in p for p in paths):
        return "enemy"
    if all("NPCs/" in p for p in paths if p):
        return "npc"
    if any("Objects/" in p for p in paths):
        return "utility" if harmless_flag == 1 else "object"
    return "npc" if harmless_flag == 1 else "object"


def _extract_room_ids(room_scope: str) -> list[str]:
    found = re.findall(r"Room\s+\$([0-9A-Fa-f]{2,4})", room_scope or "")
    return [f"0x{int(h, 16):03X}" for h in found]


def generate_registry(repo_root: Path = REPO_ROOT) -> dict[str, Any]:
    """Build the complete Oracle sprite registry dict from repo CSV + ASM sources."""
    csv_path = repo_root / "Sprites" / "registry.csv"
    rows = list(csv.DictReader(csv_path.open(encoding="utf-8")))
    by_id: dict[int, list[dict[str, str]]] = {}
    for row in rows:
        sid = _parse_hex_id(row["id"])
        by_id.setdefault(sid, []).append(row)

    sprites: dict[str, dict[str, Any]] = {}

    for sid in sorted(by_id):
        rs = by_id[sid]
        primary = rs[0]
        paths = sorted({p.strip() for r in rs for p in r["paths"].split(";") if p.strip()})
        hdr = _extract_asm_header(repo_root, paths)
        category = _infer_category(paths, hdr["boss"], hdr["harmless"])
        harmless = bool(hdr["harmless"] == 1) or category in ("npc", "utility")
        if sid in (0xEF,):
            harmless = False
        damage_class = (hdr["damage"] & 0x0F) if hdr["damage"] is not None else (0 if harmless else None)
        hp = hdr["hp"]
        oracle_name = primary["display_label"].strip() or primary["name"].strip()
        asm_source = paths[0] if paths else "Sprites/registry.csv"
        notes = primary["notes"].strip()
        hazard_exempt = sid in ORACLE_HAZARD_EXEMPT_IDS or harmless

        subtypes: dict[str, dict[str, Any]] = {}
        for r in rs:
            sub_raw = (r.get("subtype") or "").strip()
            if not sub_raw or sub_raw == "*":
                continue
            sub_int = _parse_hex_id(sub_raw)
            sub_key = f"0x{sub_int:02X}"
            if sub_key not in subtypes:
                sub_entry: dict[str, Any] = {
                    "oracle_name": (r.get("display_label") or r.get("name") or oracle_name).strip(),
                    "world_scope": (r.get("world_scope") or "Any").strip(),
                    "room_scope": (r.get("room_scope") or "Any").strip(),
                }
                room_ids = _extract_room_ids(sub_entry["room_scope"])
                if room_ids:
                    sub_entry["room_ids"] = room_ids
                subtypes[sub_key] = sub_entry

        override = RUNTIME_ASM_OVERRIDES.get(sid)
        if override:
            oracle_name = override.get("oracle_name", oracle_name)
            category = override.get("category", category)
            harmless = override.get("harmless", harmless)
            hazard_exempt = override.get("hazard_exempt", sid in ORACLE_HAZARD_EXEMPT_IDS or harmless)
            damage_class = override.get("damage_class", damage_class)
            hp = override.get("hp", hp)
            asm_source = override.get("asm_source", asm_source)
            notes = override.get("notes", notes)
            for sub_k, sub_ov in (override.get("subtype_overrides") or {}).items():
                merged = dict(subtypes.get(sub_k, {}))
                merged.update(sub_ov)
                subtypes[sub_k] = merged

        dg, db, dr = _damage_hearts(damage_class)
        sid_key = f"0x{sid:02X}"
        entry: dict[str, Any] = {
            "sprite_id": sid_key,
            "oracle_name": oracle_name,
            "vanilla_name": VANILLA_SLOT_NAMES.get(sid),
            "category": category,
            "hijacked_vanilla": True,
            "harmless": harmless,
            "hazard_exempt": hazard_exempt,
            "damage_class": damage_class,
            "damage_hearts_green": dg,
            "damage_hearts_blue": db,
            "damage_hearts_red": dr,
            "hp": hp,
            "asm_source": asm_source,
            "notes": notes,
        }
        if subtypes:
            entry["subtypes"] = subtypes
        sprites[sid_key] = entry

    # Add curated hijacked sprites not present in Sprites/registry.csv (e.g. $92 King Dodongo)
    for sid, override in sorted(RUNTIME_ASM_OVERRIDES.items()):
        sid_key = f"0x{sid:02X}"
        if sid_key in sprites:
            continue
        damage_class = override.get("damage_class")
        dg, db, dr = _damage_hearts(damage_class)
        harmless = bool(override.get("harmless", False))
        sprites[sid_key] = {
            "sprite_id": sid_key,
            "oracle_name": override["oracle_name"],
            "vanilla_name": VANILLA_SLOT_NAMES.get(sid),
            "category": override.get("category", "boss"),
            "hijacked_vanilla": bool(override.get("hijacked_vanilla", True)),
            "harmless": harmless,
            "hazard_exempt": bool(override.get("hazard_exempt", sid in ORACLE_HAZARD_EXEMPT_IDS or harmless)),
            "damage_class": damage_class,
            "damage_hearts_green": dg,
            "damage_hearts_blue": db,
            "damage_hearts_red": dr,
            "hp": override.get("hp"),
            "asm_source": override["asm_source"],
            "notes": override.get("notes", ""),
        }

    # Add vanilla sprite damage table patches (Dungeons/enemy_damage.asm, Core/early_game_balance.asm)
    for sid, patch in sorted(VANILLA_DAMAGE_PATCHES.items()):
        sid_key = f"0x{sid:02X}"
        if sid_key in sprites:
            continue
        damage_class = patch["damage_class"]
        dg, db, dr = _damage_hearts(damage_class)
        sprites[sid_key] = {
            "sprite_id": sid_key,
            "oracle_name": patch["oracle_name"],
            "vanilla_name": VANILLA_SLOT_NAMES.get(sid, patch["oracle_name"]),
            "category": "enemy",
            "hijacked_vanilla": False,
            "harmless": False,
            "hazard_exempt": False,
            "damage_class": damage_class,
            "damage_hearts_green": dg,
            "damage_hearts_blue": db,
            "damage_hearts_red": dr,
            "hp": patch.get("hp"),
            "asm_source": patch["asm_source"],
            "notes": patch["notes"],
        }

    ordered_sprites = {k: sprites[k] for k in sorted(sprites, key=lambda x: int(x, 16))}
    return {
        "schema_version": 1,
        "description": (
            "Oracle of Secrets custom sprite & ASM damage-stats registry. "
            "Maps hijacked vanilla sprite slots, runtime SprBump classes, "
            "vanilla damage-table patches, and decor/utility hazard exemptions "
            "for QA tools running in Oracle mode (vanilla=False)."
        ),
        "sources": [
            "Sprites/registry.csv",
            "Dungeons/enemy_damage.asm",
            "Core/early_game_balance.asm",
            "Sprites/Bosses/*.asm",
            "Sprites/Enemies/*.asm",
            "Sprites/Objects/*.asm",
        ],
        "hazard_exempt_ids": [f"0x{sid:02X}" for sid in sorted(ORACLE_HAZARD_EXEMPT_IDS)],
        "sprite_count": len(ordered_sprites),
        "sprites": ordered_sprites,
    }


@lru_cache(maxsize=4)
def load_oracle_sprite_registry(path: Path | str | None = None) -> dict[str, Any]:
    """Load `Data/qa/oracle_sprite_registry.json` (cached)."""
    target = Path(path) if path is not None else DEFAULT_REGISTRY_PATH
    return json.loads(target.read_text(encoding="utf-8"))


def resolve_oracle_sprite(
    registry: dict[str, Any] | None,
    sprite_id: int | str,
    *,
    subtype: int | str | None = None,
    room_id: int | str | None = None,
) -> dict[str, Any] | None:
    """Resolve effective Oracle sprite metadata for `(sprite_id, subtype, room_id)`.

    Returns None when `registry` is None or `sprite_id` is not registered (vanilla sprite).
    """
    if not registry:
        return None
    sid_int = _parse_hex_id(sprite_id)
    sid_key = f"0x{sid_int:02X}"
    base = (registry.get("sprites") or {}).get(sid_key)
    if not base:
        return None

    resolved = dict(base)
    subtypes = base.get("subtypes") or {}

    if subtype is not None:
        sub_int = _parse_hex_id(subtype)
        sub_key = f"0x{sub_int:02X}"
        if sub_key in subtypes:
            for k, v in subtypes[sub_key].items():
                if v is not None:
                    resolved[k] = v
    elif room_id is not None and subtypes:
        rid_key = f"0x{_parse_hex_id(room_id):03X}"
        for sub_entry in subtypes.values():
            if rid_key in (sub_entry.get("room_ids") or []):
                for k, v in sub_entry.items():
                    if v is not None:
                        resolved[k] = v
                break

    return resolved


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--generate", action="store_true", help="Regenerate Data/qa/oracle_sprite_registry.json")
    ap.add_argument("--output", type=Path, default=DEFAULT_REGISTRY_PATH, help="Output JSON path")
    ap.add_argument("--repo-root", type=Path, default=REPO_ROOT, help="Repository root")
    args = ap.parse_args(argv)

    if args.generate:
        data = generate_registry(args.repo_root)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        print(f"Wrote {data['sprite_count']} entries to {args.output}")
        return 0

    data = load_oracle_sprite_registry(args.output)
    print(f"Loaded {data.get('sprite_count', len(data.get('sprites', {})))} Oracle sprite entries from {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

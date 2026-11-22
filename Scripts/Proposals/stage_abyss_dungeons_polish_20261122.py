#!/usr/bin/env python3
"""Guarded, idempotent object, door, and header polish stager for Eon Abyss dungeons.

Covers the 25 Fortress of Secrets (22) + Kydreeok & Ganon Finale (3) rooms on an
unpatched base ROM copy via ``z3ed`` (dry-run -> --write -> cold readback).

Scope strictly excludes:
  - Sprites / spritesets (owned by abyss-gbc-indoor-enemies)
  - GBC sheet / style / ASM door hooks (owned by abyss-gbc-anim-doors)
  - Inside Lord Jabu-Jabu ($0130..$0134, Beta 4 out of scope)
  - Protected paths (Roms/, DevBuilds/, *.yazeproj)
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any


TARGET_ROOMS: tuple[int, ...] = (
    # Fortress of Secrets (22)
    0x00C, 0x01C, 0x04C, 0x05C, 0x06B, 0x06C, 0x06D, 0x04D, 0x05D,
    0x07B, 0x07C, 0x07D, 0x08B, 0x08C, 0x08D, 0x09B, 0x09C, 0x09D,
    0x02D, 0x03D, 0x00D, 0x01D,
    # Kydreeok & Ganon Finale (3)
    0x002, 0x000, 0x010,
)


def obj(oid: int, x: int, y: int, size: int = 0, layer: int = 0) -> dict[str, int]:
    """Build a canonical z3ed room object record."""
    return {"id": oid, "x": x, "y": y, "size": size, "list": layer}


def objects_signature(records: list[dict[str, int]]) -> str:
    """Return a deterministic SHA-256 digest of a room's object list."""
    payload = json.dumps(records, separators=(",", ":"), sort_keys=True).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def ensure_safe_path(path: Path, source_rom: Path | None = None) -> Path:
    """Reject protected repository directories and self-overwrite targets."""
    resolved = path.resolve()
    for part in resolved.parts:
        low = part.casefold()
        if low in ("roms", "devbuilds") or low.endswith(".yazeproj"):
            raise ValueError(f"Refusing protected output path: {resolved}")
    if source_rom is not None and resolved == source_rom.resolve():
        raise ValueError(f"Output path must differ from source ROM: {resolved}")
    return resolved


def run_z3ed(z3ed: str, command: str, rom: Path, *options: str) -> dict[str, Any]:
    """Invoke z3ed and parse its JSON response."""
    argv = [z3ed, command, f"--rom={rom}", "--format=json", *options]
    proc = subprocess.run(argv, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(
            f"{command} failed ({proc.returncode}): {proc.stderr.strip()} {proc.stdout.strip()}"
        )
    idx = proc.stdout.find("{")
    if idx < 0:
        raise RuntimeError(f"{command} returned non-JSON output: {proc.stdout[:240]}")
    return json.loads(proc.stdout[idx:])


def read_objects(z3ed: str, rom: Path, room_hex: str) -> list[dict[str, int]]:
    doc = run_z3ed(z3ed, "dungeon-list-objects", rom, f"--room={room_hex}")
    rows = doc["Dungeon Room Objects"]["objects"]
    return [
        {
            "id": int(r["id"]),
            "x": int(r["x"]),
            "y": int(r["y"]),
            "size": int(r["size"]),
            "list": int(r["layer"]),
        }
        for r in rows
    ]


def describe_room(z3ed: str, rom: Path, room_hex: str) -> dict[str, Any]:
    return run_z3ed(
        z3ed,
        "dungeon-describe-room",
        rom,
        f"--room={room_hex}",
        "--include-objects",
        "--include-staircase-resolution",
    )


def get_room_header_pc(rom_bytes: bytes | bytearray, rid: int) -> int:
    """Return PC offset of the 14-byte ALTTP dungeon room header ($22:8000+ table)."""
    lo = int.from_bytes(rom_bytes[0x110000 + rid * 2 : 0x110002 + rid * 2], "little")
    return 0x110000 + (lo - 0x8000)


# ---------------------------------------------------------------------------
# Guarded 25-Room Polish Specification
# ---------------------------------------------------------------------------
# Indices refer to exact pre-edit baseline object list on unpatched oos168.sfc.
# Edits execute in safe order: replace (pre-removal indices) -> remove (desc) -> append.
ROOM_SPECS: dict[int, dict[str, Any]] = {
    0x000: {
        "title": "Finale: Ganon Chamber",
        "expect_count": 24,
        "remove": [(15, 0x0076, 32, 7, 2), (16, 0x0077, 61, 7, 2)],
        "replace": {},
        "append": [],
        "remove_doors": [],
        "property_overrides": {},
        "header_overrides": {},
    },
    0x002: {
        "title": "Kydreeok Boss Chamber",
        "expect_count": 33,
        "remove": [(29, 0x0076, 32, 15, 0), (30, 0x0077, 61, 15, 0)],
        "replace": {},
        "append": [],
        "remove_doors": [],
        "property_overrides": {},
        "header_overrides": {},
    },
    0x00C: {
        "title": "FOS Entrance Hub: Twin-Wing Vestibule & Fixture Beacons",
        "expect_count": 55,
        # Keep all 10 paired pot/fake-pot objects [31..40] & 8 outer statues untouched.
        "remove": [
            (8, 0x003A, 26, 4, 1),
            (27, 0x0088, 18, 34, 8),
            (28, 0x0088, 18, 18, 6),
            (29, 0x0088, 44, 18, 6),
            (30, 0x0088, 44, 34, 8),
            (46, 0x0124, 30, 30, 0),
        ],
        "replace": {},
        "append": [
            obj(0x005E, 22, 31, 0),
            obj(0x005E, 39, 30, 0),
            obj(0x0120, 15, 18, 0),
            obj(0x0120, 15, 12, 0),
            obj(0x005E, 38, 12, 0),
            obj(0x005E, 49, 18, 0),
        ],
        "remove_doors": [],
        "property_overrides": {},
        "header_overrides": {},
    },
    0x00D: {
        "title": "Dark Link Boss Chamber (Kept Bare)",
        "expect_count": 20,
        "remove": [],
        "replace": {},
        "append": [],
        "remove_doors": [],
        "property_overrides": {},
        "header_overrides": {},
    },
    0x010: {
        "title": "Finale: Evacuation Corridor (Already Clean)",
        "expect_count": 71,
        "remove": [],
        "replace": {},
        "append": [],
        "remove_doors": [],
        "property_overrides": {},
        "header_overrides": {},
    },
    0x01C: {
        "title": "FOS Ice Armos Wing: Clean GBC Walls & Lit Torches",
        "expect_count": 48,
        "remove": [
            (2, 0x003A, 42, 36, 1),
            (3, 0x0076, 34, 43, 1),
            (4, 0x0077, 59, 43, 1),
            (18, 0x0082, 27, 15, 0),
            (19, 0x0076, 2, 15, 0),
            (20, 0x0076, 2, 47, 0),
            (21, 0x003B, 10, 27, 1),
            (22, 0x003A, 10, 36, 1),
            (23, 0x0077, 27, 43, 1),
            (26, 0x003A, 10, 4, 1),
            (27, 0x003A, 42, 4, 1),
        ],
        "replace": {
            24: (obj(0x0129, 38, 8, 0), obj(0x0120, 38, 8, 0)),
            25: (obj(0x0129, 54, 8, 0), obj(0x0120, 54, 8, 0)),
        },
        "append": [],
        "remove_doors": [],
        "property_overrides": {},
        "header_overrides": {},
    },
    0x01D: {
        "title": "Dark Link Pre-Sanctuary: De-Cluttered Hall & SyncStyle Door Removal",
        "expect_count": 66,
        "remove": [
            (3, 0x0FC9, 28, 52, 6),
            (6, 0x0076, 2, 11, 1),
            (7, 0x0077, 59, 11, 1),
            (28, 0x003A, 22, 36, 2),
            (29, 0x003B, 26, 59, 1),
            (39, 0x0FC9, 18, 42, 6),
            (48, 0x0FC9, 44, 54, 6),
            (49, 0x0FC9, 14, 56, 6),
            (53, 0x005E, 18, 12, 6),
            (59, 0x003D, 28, 6, 1),
            (63, 0x00DE, 6, 10, 3),
            (64, 0x003A, 8, 4, 0),
            (65, 0x003A, 20, 4, 0),
        ],
        "replace": {
            9: (obj(0x003D, 13, 22, 6), obj(0x003D, 14, 22, 1)),
            46: (obj(0x0129, 15, 48, 0), obj(0x0120, 15, 48, 0)),
            47: (obj(0x0129, 44, 48, 0), obj(0x0120, 44, 48, 0)),
        },
        "append": [],
        # Paired SyncStyle blink fix with 0x02D N(30,4):
        "remove_doors": [{"x": 30, "y": 58, "expect_type": "0x00"}],
        "property_overrides": {},
        "header_overrides": {},
    },
    0x02D: {
        "title": "Flame Wing Upper: True Void Pits, Resolved (14,4) Stair, Visible Piers",
        "expect_count": 63,
        "remove": [
            (36, 0x0094, 14, 10, 6),
            (37, 0x00BA, 14, 36, 1),
            (38, 0x003A, 10, 4, 5),
            (45, 0x0094, 30, 10, 6),
            (46, 0x0094, 46, 10, 8),
            (47, 0x00BA, 22, 34, 1),
            (48, 0x00BA, 22, 38, 1),
            (51, 0x00BA, 38, 50, 2),
            (52, 0x00BA, 38, 46, 2),
            (54, 0x00BA, 30, 34, 3),
            (55, 0x00BA, 10, 10, 2),
            (56, 0x005E, 18, 10, 0),
            (57, 0x005E, 12, 10, 0),
            (58, 0x00BA, 28, 10, 0),
            (59, 0x00BA, 32, 10, 0),
        ],
        "replace": {
            # Split top bottom-walls cleanly around (14..17) and (46..49) stair mouths
            0: (obj(0x0003, 39, 10, 7), obj(0x0003, 39, 10, 2)),
            7: (obj(0x0003, 9, 10, 15), obj(0x0003, 9, 10, 1)),
            41: (obj(0x0129, 26, 6, 0), obj(0x0120, 26, 6, 0)),
            42: (obj(0x0129, 34, 6, 0), obj(0x0120, 34, 6, 0)),
            # Put 0x138 (46,4) BEFORE 0x139 (14,4) so $06B0 slots resolve BOTH stairs!
            60: (obj(0x0139, 14, 4, 0), obj(0x0138, 46, 4, 0)),
            61: (obj(0x0138, 46, 4, 0), obj(0x0139, 14, 4, 0)),
        },
        "append": [
            # Remaining split segments of top bottom-wall
            obj(0x0003, 18, 10, 10),
            obj(0x0003, 50, 10, 1),
            # Visible Floor 1 (0x00C4) stair plateaus & north Portal Rod stepping piers
            obj(0x00C4, 10, 10, 0x04),
            obj(0x00C4, 20, 10, 0x00),
            obj(0x00C4, 26, 10, 0x04),
            obj(0x00C4, 35, 10, 0x00),
            obj(0x00C4, 44, 10, 0x04),
            # Visible Floor 1 lower fire piers + brazier beacons
            obj(0x00C4, 18, 40, 0x05),
            obj(0x00C4, 26, 40, 0x08),
            obj(0x00C4, 38, 40, 0x05),
            obj(0x011C, 20, 42, 0),
            obj(0x011C, 42, 42, 0),
        ],
        "remove_doors": [{"x": 30, "y": 4, "expect_type": "0x00"}],
        # floor2=0x0E + bg2_mode=0 eliminates Wave 5 orange pit-floor inversion
        "property_overrides": {"floor2": 0x0E},
        "header_overrides": {"bg2_mode": 0},
    },
    0x03D: {
        "title": "Flame Wing Vault: Anchor Torches, Corner Pots & Clean North Wall",
        "expect_count": 32,
        "remove": [
            (1, 0x003B, 42, 59, 1),
            (4, 0x003A, 38, 4, 2),
            (5, 0x003A, 42, 4, 1),
        ],
        "replace": {
            28: (obj(0x0129, 20, 8, 0), obj(0x0120, 20, 8, 0)),
            31: (obj(0x0129, 8, 8, 0), obj(0x0120, 8, 8, 0)),
        },
        "append": [
            obj(0x0120, 14, 12, 0),
            obj(0x0120, 39, 35, 0),
            obj(0x0095, 6, 52, 1),
        ],
        "remove_doors": [],
        "property_overrides": {},
        "header_overrides": {},
    },
    0x04C: {
        "title": "FOS Conveyor Wing: Clean Walls, Torches & Scrap Trim Removal",
        "expect_count": 19,
        "remove": [
            (3, 0x0076, 2, 43, 1),
            (4, 0x0077, 27, 43, 1),
            (5, 0x0077, 27, 11, 1),
            (6, 0x0076, 2, 11, 1),
            (12, 0x003A, 6, 4, 2),
            (13, 0x003B, 6, 59, 2),
            (14, 0x0034, 13, 56, 1),
        ],
        "replace": {
            7: (obj(0x0129, 10, 8, 0), obj(0x0120, 10, 8, 0)),
            8: (obj(0x0129, 18, 8, 0), obj(0x0120, 18, 8, 0)),
        },
        "append": [],
        "remove_doors": [],
        "property_overrides": {},
        "header_overrides": {},
    },
    0x04D: {
        "title": "Interior Seal Bridge: 6-Sage Hex Pillars & Clean North Wall",
        "expect_count": 112,
        "remove": [(73, 0x003A, 18, 4, 3)],
        "replace": {},
        "append": [
            # 6 symmetric Sage-Seal beacons on existing bridge & pre-framed SW/SE flank islands
            obj(0x0120, 16, 22, 0),
            obj(0x0120, 44, 22, 0),
            obj(0x0120, 15, 39, 0),
            obj(0x0120, 47, 39, 0),
            obj(0x0120, 22, 44, 0),
            obj(0x0120, 38, 44, 0),
        ],
        "remove_doors": [],
        "property_overrides": {},
        "header_overrides": {},
    },
    0x05C: {
        "title": "FOS Red Mail Vault: Clean GBC Walls & Center Brazier",
        "expect_count": 70,
        "remove": [
            (42, 0x0082, 41, 19, 2),
            (43, 0x0081, 34, 19, 2),
            (54, 0x0077, 27, 43, 1),
            (57, 0x003A, 8, 4, 0),
            (58, 0x003A, 20, 4, 0),
            (59, 0x003A, 14, 4, 0),
            (64, 0x003B, 8, 27, 0),
            (65, 0x003B, 20, 27, 0),
            (66, 0x003A, 10, 36, 1),
        ],
        "replace": {
            27: (obj(0x0129, 14, 46, 0), obj(0x011C, 14, 46, 0)),
        },
        "append": [],
        "remove_doors": [],
        "property_overrides": {},
        "header_overrides": {},
    },
    0x05D: {
        "title": "FOS Gauntlet 1/2/3: Remove Clipped Columns/Decors & Replace Hearths",
        "expect_count": 67,
        "remove": [
            (0, 0x003A, 10, 4, 1),
            (23, 0x0076, 2, 43, 1),
            (24, 0x003A, 42, 36, 1),
            (25, 0x003B, 42, 27, 1),
            (53, 0x003B, 10, 59, 1),
            (56, 0x0075, 12, 5, 1),
            (57, 0x0075, 18, 5, 1),
            (63, 0x0081, 6, 15, 0),
            (64, 0x0076, 34, 11, 1),
            (65, 0x0077, 59, 11, 1),
        ],
        "replace": {
            19: (obj(0x0129, 41, 40, 0), obj(0x0120, 41, 40, 0)),
            20: (obj(0x0129, 51, 40, 0), obj(0x0120, 51, 40, 0)),
        },
        "append": [],
        "remove_doors": [],
        "property_overrides": {},
        "header_overrides": {},
    },
    0x06B: {
        "title": "FOS Mimics Wing: Remove Posterized Large Decors & Scrap Trim",
        "expect_count": 58,
        "remove": [
            (0, 0x003A, 6, 4, 0),
            (6, 0x0FEB, 22, 10, 14),
            (7, 0x0FEB, 38, 10, 14),
            (24, 0x0076, 2, 7, 2),
            (25, 0x0077, 59, 7, 2),
            (26, 0x003B, 6, 27, 6),
            (43, 0x0034, 45, 54, 2),
            (47, 0x0FEB, 30, 10, 14),
            (52, 0x003A, 22, 4, 2),
            (53, 0x003A, 54, 4, 0),
        ],
        "replace": {},
        "append": [],
        "remove_doors": [],
        "property_overrides": {},
        "header_overrides": {},
    },
    0x06C: {
        "title": "FOS Lanmolas Wing: Remove Floor Plaques & Replace LR Hearths",
        "expect_count": 50,
        "remove": [
            (10, 0x0076, 34, 43, 1),
            (16, 0x003A, 10, 4, 1),
            (17, 0x003A, 10, 36, 1),
            (24, 0x003B, 10, 27, 1),
            (25, 0x003A, 42, 36, 1),
            (26, 0x003B, 42, 27, 1),
            (33, 0x0077, 59, 43, 1),
            (34, 0x0077, 59, 11, 1),
            (35, 0x0077, 27, 11, 1),
            (36, 0x0076, 34, 11, 1),
            (39, 0x0076, 2, 11, 1),
            (45, 0x0FC9, 20, 18, 6),
            (46, 0x0FC9, 10, 24, 6),
            (49, 0x0077, 27, 43, 1),
        ],
        "replace": {
            40: (obj(0x0129, 41, 42, 0), obj(0x0120, 41, 42, 0)),
            41: (obj(0x0129, 51, 42, 0), obj(0x0120, 51, 42, 0)),
            42: (obj(0x0129, 41, 52, 0), obj(0x0120, 41, 52, 0)),
            43: (obj(0x0129, 51, 52, 0), obj(0x0120, 51, 52, 0)),
        },
        "append": [],
        "remove_doors": [],
        "property_overrides": {},
        "header_overrides": {},
    },
    0x06D: {
        "title": "FOS Gauntlet 4/5: Clean GBC Walls & Lit Torches",
        "expect_count": 81,
        "remove": [
            (35, 0x0076, 34, 9, 2),
            (36, 0x0077, 59, 9, 2),
            (39, 0x003A, 40, 4, 0),
            (40, 0x003A, 52, 4, 0),
            (52, 0x003B, 38, 59, 2),
            (61, 0x003A, 10, 4, 1),
            (62, 0x003B, 10, 27, 1),
            (63, 0x0077, 27, 43, 1),
            (64, 0x0076, 2, 43, 1),
            (65, 0x0076, 34, 43, 1),
            (66, 0x0077, 59, 43, 1),
        ],
        "replace": {
            33: (obj(0x0129, 40, 10, 0), obj(0x0120, 40, 10, 0)),
            34: (obj(0x0129, 52, 10, 0), obj(0x0120, 52, 10, 0)),
        },
        "append": [],
        "remove_doors": [],
        "property_overrides": {},
        "header_overrides": {},
    },
    0x07B: {
        "title": "FOS Switch Maze: Clean West Wall Decor",
        "expect_count": 91,
        "remove": [(49, 0x0076, 2, 39, 2)],
        "replace": {},
        "append": [],
        "remove_doors": [],
        "property_overrides": {},
        "header_overrides": {},
    },
    0x07C: {
        "title": "FOS Big Key / Exploding Wall Wing: Clean GBC Walls",
        "expect_count": 34,
        "remove": [
            (21, 0x003A, 10, 4, 1),
            (27, 0x0077, 27, 11, 1),
            (28, 0x0076, 2, 11, 1),
        ],
        "replace": {},
        "append": [],
        "remove_doors": [],
        "property_overrides": {},
        "header_overrides": {},
    },
    0x07D: {
        "title": "FOS Warp Maze: Remove Floor Plaque & Wall Decors",
        "expect_count": 93,
        "remove": [
            (25, 0x003A, 42, 36, 1),
            (26, 0x003B, 42, 59, 1),
            (66, 0x003A, 10, 36, 1),
            (73, 0x0FC9, 20, 8, 6),
            (74, 0x0081, 2, 9, 2),
            (75, 0x0082, 59, 9, 2),
            (80, 0x003B, 42, 27, 1),
        ],
        "replace": {
            68: (obj(0x0129, 8, 12, 0), obj(0x0120, 8, 12, 0)),
            69: (obj(0x0129, 8, 20, 0), obj(0x0120, 8, 20, 0)),
        },
        "append": [],
        "remove_doors": [],
        "property_overrides": {},
        "header_overrides": {},
    },
    0x08B: {
        "title": "FOS Block/Star Wing: Clean N/S Wall Decors",
        "expect_count": 16,
        "remove": [
            (6, 0x003A, 22, 4, 2),
            (7, 0x003B, 22, 27, 2),
        ],
        "replace": {},
        "append": [],
        "remove_doors": [],
        "property_overrides": {},
        "header_overrides": {},
    },
    0x08C: {
        "title": "Frost Wing Abyss: Walkable 0x00C4 Piers, Scrap Trim Removal & Stair0=0x01C",
        "expect_count": 95,
        "remove": [
            (93, 0x0034, 45, 24, 4),
            (94, 0x0034, 45, 31, 4),
        ],
        "replace": {},
        "append": [
            # Solid Floor 1 (0x00C4) piers: symmetric 24px-48px Portal Rod hops (0x00 floor)
            obj(0x00C4, 46, 17, 0x00),
            obj(0x00C4, 44, 37, 0x04),
            obj(0x0095, 8, 10, 1),
            obj(0x0095, 8, 44, 1),
        ],
        "remove_doors": [],
        "property_overrides": {},
        "header_overrides": {"stair0": 0x01C},
    },
    0x08D: {
        "title": "FOS Conveyor Tile Puzzle: Remove UR Plaque & Replace Hearths",
        "expect_count": 42,
        "remove": [
            (4, 0x003A, 42, 4, 1),
            (37, 0x0FC9, 40, 22, 6),
        ],
        "replace": {
            39: (obj(0x0129, 51, 15, 0), obj(0x0120, 51, 15, 0)),
            40: (obj(0x0129, 46, 20, 0), obj(0x0120, 46, 20, 0)),
        },
        "append": [],
        "remove_doors": [],
        "property_overrides": {},
        "header_overrides": {},
    },
    0x09B: {
        "title": "FOS Spike Warp Room: Clean North Decor & Replace Hearth",
        "expect_count": 14,
        "remove": [(5, 0x003A, 22, 4, 2)],
        "replace": {
            0: (obj(0x0129, 54, 40, 0), obj(0x0120, 54, 40, 0)),
        },
        "append": [],
        "remove_doors": [],
        "property_overrides": {},
        "header_overrides": {},
    },
    0x09C: {
        "title": "Frost Wing Causeway: Drop-Safe Piers, Plaques Removed",
        "expect_count": 58,
        "remove": [
            (5, 0x003A, 10, 4, 1),
            (6, 0x0077, 59, 43, 1),
            (7, 0x0076, 2, 43, 1),
            (48, 0x0FC9, 14, 18, 6),
            (49, 0x0FC9, 20, 16, 6),
            (54, 0x003B, 20, 59, 0),
            (55, 0x003B, 42, 59, 0),
        ],
        "replace": {},
        "append": [
            # Raised Frost pads + spine beacons strictly under $04D solid bridge/ledges
            obj(0x00E0, 26, 38, 0x05),
            obj(0x00E0, 44, 10, 0x05),
            obj(0x00E0, 12, 10, 0x05),
            obj(0x0120, 24, 38, 0),
            obj(0x0120, 36, 38, 0),
            obj(0x0095, 8, 50, 1),
        ],
        "remove_doors": [],
        "property_overrides": {},
        "header_overrides": {},
    },
    0x09D: {
        "title": "FOS Chasm Maze: Convert 11 Invisible Floors to Visible 0x00C4 Piers",
        "expect_count": 93,
        "remove": [
            (70, 0x003A, 42, 4, 1),
            (71, 0x0006, 7, 58, 8),
        ],
        "replace": {
            59: (obj(0x0094, 32, 24, 1), obj(0x00C4, 32, 24, 0x01)),
            60: (obj(0x0094, 32, 36, 1), obj(0x00C4, 32, 36, 0x01)),
            61: (obj(0x00BA, 32, 42, 2), obj(0x00C4, 32, 42, 0x08)),
            62: (obj(0x0094, 38, 30, 1), obj(0x00C4, 38, 30, 0x01)),
            63: (obj(0x00BA, 32, 28, 1), obj(0x00C4, 32, 28, 0x04)),
            64: (obj(0x00BA, 26, 36, 3), obj(0x00C4, 26, 36, 0x0C)),
            65: (obj(0x0094, 48, 16, 3), obj(0x00C4, 48, 16, 0x03)),
            66: (obj(0x0094, 46, 30, 1), obj(0x00C4, 46, 30, 0x01)),
            67: (obj(0x00BA, 32, 20, 1), obj(0x00C4, 32, 20, 0x04)),
            68: (obj(0x0094, 36, 16, 1), obj(0x00C4, 36, 16, 0x01)),
            69: (obj(0x0094, 42, 44, 0), obj(0x00C4, 42, 44, 0x00)),
        },
        "append": [],
        "remove_doors": [],
        "property_overrides": {},
        "header_overrides": {},
    },
}


def compute_expected_after(before_objs: list[dict[str, int]], spec: dict[str, Any]) -> list[dict[str, int]]:
    """Deterministically transform baseline objects matching ALTTP layer stream order."""
    out = [dict(o) for o in before_objs]
    for idx, (old_expected, new_obj) in spec["replace"].items():
        if out[idx] != old_expected:
            raise ValueError(
                f"Replace mismatch at index {idx}: got {out[idx]}, expected {old_expected}"
            )
        out[idx] = dict(new_obj)
    for idx, oid, x, y, sz in sorted(spec["remove"], key=lambda t: t[0], reverse=True):
        expected = obj(oid, x, y, sz)
        if out[idx] != expected:
            raise ValueError(
                f"Remove mismatch at index {idx}: got {out[idx]}, expected {expected}"
            )
        del out[idx]
    for extra in spec["append"]:
        out.append(dict(extra))
    # ALTTP serializes room objects monotonically grouped by layer list (0 -> 1 -> 2).
    return sorted(out, key=lambda o: o["list"])


def build_object_edits(before_objs: list[dict[str, int]], spec: dict[str, Any]) -> list[dict[str, Any]]:
    """Build guarded z3ed object plan edits: replace -> remove(desc) -> append."""
    edits: list[dict[str, Any]] = []
    for idx in sorted(spec["replace"]):
        old_expected, new_obj = spec["replace"][idx]
        if before_objs[idx] != old_expected:
            raise ValueError(
                f"Replace guard mismatch at [{idx}]: {before_objs[idx]} != {old_expected}"
            )
        edits.append(
            {"op": "replace", "index": idx, "before": before_objs[idx], "object": new_obj}
        )
    for idx, oid, x, y, sz in sorted(spec["remove"], key=lambda t: t[0], reverse=True):
        expected = obj(oid, x, y, sz)
        if before_objs[idx] != expected:
            raise ValueError(
                f"Remove guard mismatch at [{idx}]: {before_objs[idx]} != {expected}"
            )
        edits.append({"op": "remove", "index": idx, "before": before_objs[idx]})
    for new_obj in spec["append"]:
        edits.append({"op": "append", "object": new_obj})
    return edits


def _door_present(doors: list[dict[str, Any]], x: int, y: int, expect_type: str) -> bool:
    want = int(expect_type, 16)
    return any(
        int(d["tile_x"]) == x
        and int(d["tile_y"]) == y
        and int(d["type_id"], 16) == want
        for d in doors
    )


def _header_matches(rom_bytes: bytes | bytearray, rid: int, overrides: dict[str, int]) -> bool:
    hpc = get_room_header_pc(rom_bytes, rid)
    for key, val in overrides.items():
        if key == "stair0" and rom_bytes[hpc + 10] != (val & 0xFF):
            return False
        if key == "bg2_mode" and ((rom_bytes[hpc] >> 5) & 0x07) != (val & 0x07):
            return False
    return True


def _apply_header_overrides(rom: Path, rid: int, overrides: dict[str, int]) -> bool:
    buf = bytearray(rom.read_bytes())
    if _header_matches(buf, rid, overrides):
        return False
    hpc = get_room_header_pc(buf, rid)
    for key, val in overrides.items():
        if key == "stair0":
            buf[hpc + 10] = val & 0xFF
        elif key == "bg2_mode":
            buf[hpc] = (buf[hpc] & 0x1F) | ((val & 0x07) << 5)
        else:
            raise ValueError(f"Unsupported header override: {key}")
    rom.write_bytes(bytes(buf))
    return True


def _is_room_already_staged(
    objs: list[dict[str, int]],
    desc: dict[str, Any],
    rom_bytes: bytes,
    rid: int,
    spec: dict[str, Any],
) -> bool:
    """Return True iff the room already reflects every edit in spec."""
    expected_len = spec["expect_count"] - len(spec["remove"]) + len(spec["append"])
    if len(objs) != expected_len:
        return False
    if spec["append"]:
        for layer_id in sorted({o["list"] for o in spec["append"]}):
            layer_appends = [o for o in spec["append"] if o["list"] == layer_id]
            layer_objs = [o for o in objs if o["list"] == layer_id]
            if layer_objs[-len(layer_appends):] != layer_appends:
                return False
    if spec["replace"]:
        removed_idxs = {t[0] for t in spec["remove"]}
        for orig_idx, (_, new_obj) in spec["replace"].items():
            shift = sum(1 for r in removed_idxs if r < orig_idx)
            if objs[orig_idx - shift] != new_obj:
                return False
    for dr in spec["remove_doors"]:
        if _door_present(desc.get("doors", []), dr["x"], dr["y"], dr["expect_type"]):
            return False
    for prop, val in spec["property_overrides"].items():
        if int(desc.get("properties", {}).get(prop, -1)) != val:
            return False
    if not _header_matches(rom_bytes, rid, spec["header_overrides"]):
        return False
    return True


def stage_rooms(
    z3ed: str,
    rom: Path,
    manifest: Path,
    dry_run: bool,
    scratch_dir: Path,
    rooms: tuple[int, ...] = TARGET_ROOMS,
) -> dict[str, Any]:
    """Validate and optionally write all room polish edits on a safe ROM copy."""
    if set(rooms) - set(ROOM_SPECS):
        unknown = sorted(hex(r) for r in (set(rooms) - set(ROOM_SPECS)))
        raise ValueError(f"Rooms outside scope: {unknown}")

    per_room: list[dict[str, Any]] = []
    staged_count = 0
    already_clean_count = 0

    for rid in rooms:
        spec = ROOM_SPECS[rid]
        room_hex = f"0x{rid:03X}"
        objs = read_objects(z3ed, rom, room_hex)
        desc = describe_room(z3ed, rom, room_hex)
        rom_bytes = rom.read_bytes()

        if _is_room_already_staged(objs, desc, rom_bytes, rid, spec):
            already_clean_count += 1
            per_room.append(
                {
                    "room": room_hex,
                    "title": spec["title"],
                    "status": "already_staged",
                    "objects": len(objs),
                    "doors": len(desc.get("doors", [])),
                }
            )
            continue

        if len(objs) != spec["expect_count"]:
            raise ValueError(
                f"{room_hex}: object count mismatch ({len(objs)} != {spec['expect_count']}) and not already staged"
            )

        expected_after = compute_expected_after(objs, spec)
        after_sig = objects_signature(expected_after)
        edits = build_object_edits(objs, spec)

        plan_applied = False
        if edits:
            plan_file = scratch_dir / f"plan_{rid:03X}.json"
            plan_file.write_text(
                json.dumps(
                    {
                        "version": 1,
                        "room": rid,
                        "rom_sha256": sha256_bytes(rom_bytes),
                        "edits": edits,
                    },
                    indent=2,
                )
                + "\n"
            )
            pre_dry = sha256_bytes(rom_bytes)
            run_z3ed(
                z3ed,
                "dungeon-apply-object-plan",
                rom,
                f"--room={room_hex}",
                f"--manifest={manifest}",
                f"--object-plan={plan_file}",
            )
            if sha256_bytes(rom.read_bytes()) != pre_dry:
                raise RuntimeError(f"{room_hex}: dungeon-apply-object-plan dry-run modified ROM")

            if not dry_run:
                run_z3ed(
                    z3ed,
                    "dungeon-apply-object-plan",
                    rom,
                    f"--room={room_hex}",
                    f"--manifest={manifest}",
                    f"--object-plan={plan_file}",
                    "--write",
                )
                plan_applied = True

        # Verify door removal targets exist before writing (dry-run and write)
        doors_removed = 0
        for dr in spec["remove_doors"]:
            if not _door_present(desc.get("doors", []), dr["x"], dr["y"], dr["expect_type"]):
                raise ValueError(
                    f"{room_hex}: expected door ({dr['x']},{dr['y']}) type {dr['expect_type']} missing"
                )
            if not dry_run:
                run_z3ed(
                    z3ed,
                    "dungeon-remove-door",
                    rom,
                    f"--room={room_hex}",
                    f"--x={dr['x']}",
                    f"--y={dr['y']}",
                    f"--expect-type={dr['expect_type']}",
                    f"--manifest={manifest}",
                    "--write",
                )
                doors_removed += 1

        props_updated = 0
        if not dry_run:
            for prop, val in spec["property_overrides"].items():
                run_z3ed(
                    z3ed,
                    "dungeon-set-room-property",
                    rom,
                    f"--room={room_hex}",
                    f"--property={prop}",
                    f"--value=0x{val:02X}",
                    f"--manifest={manifest}",
                )
                props_updated += 1
            if spec["header_overrides"]:
                if _apply_header_overrides(rom, rid, spec["header_overrides"]):
                    props_updated += len(spec["header_overrides"])

        # Cold readback validation when staged
        if not dry_run:
            cold_objs = read_objects(z3ed, rom, room_hex)
            if objects_signature(cold_objs) != after_sig:
                raise RuntimeError(f"{room_hex}: cold readback object list mismatch")
            cold_desc = describe_room(z3ed, rom, room_hex)
            for dr in spec["remove_doors"]:
                if _door_present(cold_desc.get("doors", []), dr["x"], dr["y"], dr["expect_type"]):
                    raise RuntimeError(f"{room_hex}: door removal failed cold readback")
            for prop, val in spec["property_overrides"].items():
                if int(cold_desc.get("properties", {}).get(prop, -1)) != val:
                    raise RuntimeError(f"{room_hex}: property {prop} failed cold readback")
            if not _header_matches(rom.read_bytes(), rid, spec["header_overrides"]):
                raise RuntimeError(f"{room_hex}: header override failed cold readback")
            # Ensure staircases remain resolved and pot_items paired
            for st in cold_desc.get("staircase_resolution", {}).get("objects", []):
                if st.get("status") != "resolved":
                    raise RuntimeError(f"{room_hex}: staircase unresolved after edit: {st}")
            for pi in cold_desc.get("pot_items", {}).get("items", []):
                if pi.get("pair_status") != "paired":
                    raise RuntimeError(f"{room_hex}: pot_item unpaired after edit: {pi}")
            staged_count += 1
            per_room.append(
                {
                    "room": room_hex,
                    "title": spec["title"],
                    "status": "staged",
                    "objects_before": len(objs),
                    "objects_after": len(cold_objs),
                    "doors_removed": doors_removed,
                    "property_or_header_updates": props_updated,
                    "after_sha256": after_sig,
                }
            )
        else:
            per_room.append(
                {
                    "room": room_hex,
                    "title": spec["title"],
                    "status": "dry_run_ok",
                    "objects_before": len(objs),
                    "objects_after": len(expected_after),
                    "plan_edits": len(edits),
                    "planned_door_removals": len(spec["remove_doors"]),
                    "planned_property_or_header_updates": (
                        len(spec["property_overrides"]) + len(spec["header_overrides"])
                    ),
                    "after_sha256": after_sig,
                }
            )

    return {
        "mode": "dry-run" if dry_run else "staged",
        "rooms_checked": len(rooms),
        "rooms_staged": staged_count,
        "rooms_already_clean": already_clean_count,
        "per_room": per_room,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--rom", type=Path, required=True, help="Read-only base ROM path")
    ap.add_argument("--manifest", type=Path, required=True, help="Compatible hack_manifest.json")
    ap.add_argument("--z3ed", default="z3ed", help="Path to z3ed CLI")
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true", help="Validate without mutating output")
    mode.add_argument("--stage-rom", type=Path, help="Safe scratch output ROM path")
    args = ap.parse_args(argv)

    try:
        src_rom = args.rom.resolve(strict=True)
        manifest = args.manifest.resolve(strict=True)
        with tempfile.TemporaryDirectory(prefix="oos-abyss-dungeons-") as td:
            tdir = Path(td)
            if args.stage_rom is not None:
                out_rom = ensure_safe_path(args.stage_rom, source_rom=src_rom)
                out_rom.parent.mkdir(parents=True, exist_ok=True)
                tmp_rom = tdir / out_rom.name
                shutil.copyfile(src_rom, tmp_rom)
                result = stage_rooms(args.z3ed, tmp_rom, manifest, dry_run=False, scratch_dir=tdir)
                shutil.copyfile(tmp_rom, out_rom)
                result["target_rom"] = str(out_rom)
                result["target_sha256"] = sha256_bytes(out_rom.read_bytes())
            else:
                ro_copy = tdir / "dryrun_copy.sfc"
                shutil.copyfile(src_rom, ro_copy)
                pre_hash = sha256_bytes(ro_copy.read_bytes())
                result = stage_rooms(args.z3ed, ro_copy, manifest, dry_run=True, scratch_dir=tdir)
                if sha256_bytes(ro_copy.read_bytes()) != pre_hash:
                    raise RuntimeError("Dry-run unexpectedly altered temporary ROM copy")
                result["target_rom"] = None
                result["verified_unchanged_sha256"] = pre_hash
        print(json.dumps(result, indent=2))
        return 0
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as exc:
        print(f"stage_abyss_dungeons_polish_20261122: error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Stage Eon Abyss Layer 1 spriteset unification, border/shore rosters, and OOB cleanup.

Implements approved Option 1A (strictly data-only, 0 ASM edits) from the
2026-11-22 abyss_region_rosters proposal:
  - Allocates three genuinely free (< 0x40) OW SpriteBlocksets at $00:DB57:
      0x34 = [0x16, 0x0F, 0x18, 0x3B] -> global [0x89, 0x82, 0x8B, 0xAE] (Woods/Interior)
      0x35 = [0x3D, 0x0F, 0x18, 0x15] -> global [0xB0, 0x82, 0x8B, 0x88] (Night-Haunt/Border)
      0x36 = [0x16, 0x0F, 0x18, 0x1B] -> global [0x89, 0x82, 0x8B, 0x8E] (Forest of Dreams L$58)
  - Reassigns DW $40-$7F single sprGfx bytes ($00:FB01 / PC 0x007B01) and updates
    Phase 1 (day) / Phase 2 (night) sprite lists via z3ed while honoring all
    static 4-slot OAM sheet contracts and dynamic NMI CHR exclusions.
  - Unifies Sea Shore L$76 ($76/$77/$7E/$7F) child quadrants onto 0x16 and adds
    a Night (p2) coastal roster without SeaUrchin/Cucco $EC overlap against NightPoe.
  - Cleans all 8 verified stale GROUND-OOB sprites ($5B p1, $5D p2, $65 p1/p2, $75 p1).
  - Explicitly guards and preserves protected Large Areas L$4B ($4B,$4C,$53,$54),
    L$63 ($63,$64,$6B,$6C), $50 (Maku Tree 0x0C), $5B (0x16), and $75 (0x19).

Dry-run by default. Pass --write --rom <scratch_copy.sfc> to mutate a scratch copy.
Never writes to .yazeproj, Roms/, DevBuilds/, main checkout, or any git worktree.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "Scripts" / "Build"))

import check_tile16_pins as ctp  # noqa: E402

SPRITE_BLOCKSET_PC = 0x005B57  # $00:DB57 (144 entries x 4 bytes; global = raw + 0x73 if raw != 0)
OW_SPR_GFX_DW_PC = 0x007B01    # $00:FB01 (64 bytes for DW $40-$7F, shared across phases 0/1/2)
OW_SPR_PTRS_EXPANDED = (0x141438, 0x141578, 0x1416B8)

# Scawful's protected Large Areas (must never be mutated by this script)
PROTECTED_LARGE_AREAS: dict[int, tuple[int, ...]] = {
    0x4B: (0x4B, 0x4C, 0x53, 0x54),
    0x63: (0x63, 0x64, 0x6B, 0x6C),
}
PROTECTED_AREA_IDS = frozenset(m for group in PROTECTED_LARGE_AREAS.values() for m in group)

# Allocated free <0x40 OW SpriteBlockset entries: (preimage_bytes, staged_bytes)
SPRITE_BLOCKSET_EDITS: dict[int, tuple[tuple[int, int, int, int], tuple[int, int, int, int]]] = {
    0x34: ((0x00, 0x00, 0x00, 0x00), (0x16, 0x0F, 0x18, 0x3B)),  # $89,$82,$8B,$AE
    0x35: ((0x00, 0x00, 0x00, 0x00), (0x3D, 0x0F, 0x18, 0x15)),  # $B0,$82,$8B,$88
    0x36: ((0x00, 0x00, 0x00, 0x00), (0x16, 0x0F, 0x18, 0x1B)),  # $89,$82,$8B,$8E
}

# DW area -> (expected_original_spr_gfx, staged_spr_gfx)
AREA_SPR_GFX_EDITS: dict[int, tuple[int, int]] = {
    # Woods + dry Yesterwind interior -> 0x34
    0x52: (0x16, 0x34),
    0x5A: (0x16, 0x34),
    0x5C: (0x13, 0x34),
    0x62: (0x16, 0x34),
    0x68: (0x26, 0x34),
    0x69: (0x26, 0x34),
    0x6A: (0x26, 0x34),
    # Night-Haunt / Border -> 0x35
    0x51: (0x14, 0x35),
    0x5D: (0x13, 0x35),
    0x65: (0x13, 0x35),
    0x6D: (0x13, 0x35),
    # Forest of Dreams L$58 (all 4 quadrants) -> 0x36
    0x58: (0x13, 0x36),
    0x59: (0x13, 0x36),
    0x60: (0x13, 0x36),
    0x61: (0x13, 0x36),
    # Sea Shore L$76 child quadrant parity (0x76 remains 0x16)
    0x77: (0x1A, 0x16),
    0x7E: (0x1A, 0x16),
    0x7F: (0x1A, 0x16),
}

PRESERVED_AREA_SPR_GFX: dict[int, int] = {
    0x4B: 0x13,
    0x4C: 0x19,
    0x50: 0x0C,
    0x53: 0x19,
    0x54: 0x19,
    0x5B: 0x16,
    0x63: 0x16,
    0x64: 0x16,
    0x6B: 0x16,
    0x6C: 0x16,
    0x75: 0x16,
    0x76: 0x16,
}

# Exact target (sprite_id, x, y) lists per (parent_area, phase).
# Every coordinate is pre-verified 4/4 walkable (or 4/4 deep_water for 0x55) via
# check_placement_ground.py, and every roster obeys Slot 0..3 static + NMI CHR isolation:
#   - 0x86 DekuBaba (Slot 2 $84-$8E/$AA-$BB) never paired with Water Octorok ($AA)
#   - 0x77 DekuLeaf (Slot 2 $80/$82/$A0/$A2) never paired with 0x08 Octorok
#   - 0xB4 NightPoe (Slot 3 $EC-$FF) never paired with SwordShield ($52@0x58)/SeaUrchin/Cucco
TARGET_SPRITE_LISTS: dict[tuple[int, int], list[tuple[int, int, int]]] = {
    # 0x51 (0x35): preserve p1 Bully+Cucco; expand p2 with PolsVoice, Booki, NightPoe
    (0x51, 2): [
        (0xB9, 4, 9),
        (0xA4, 16, 5),
        (0xCC, 25, 15),
        (0xB4, 25, 25),
    ],
    # 0x52 (0x34): Woods edge (Scrub, Puffstool, Land Octorok, DekuBaba / Night PolsVoice, NightPoe)
    (0x52, 1): [
        (0x14, 7, 16),
        (0xB1, 22, 10),
        (0x08, 19, 23),
        (0x86, 13, 9),
    ],
    (0x52, 2): [
        (0x08, 19, 22),
        (0xA4, 13, 9),
        (0xB4, 22, 10),
        (0xB1, 7, 16),
    ],
    # L$58 (0x36): preserve 0x52 Meadow Blade Sword&Shield + 0x14 Scrub; purge AA/0E/1D leaks
    (0x58, 1): [
        (0x52, 43, 23),
        (0x14, 34, 52),
        (0x08, 20, 21),
        (0x14, 51, 48),
        (0x86, 16, 42),
        (0x08, 54, 33),
        (0x86, 24, 15),
        (0x14, 49, 36),
    ],
    (0x58, 2): [
        (0x52, 43, 23),
        (0x14, 34, 52),
        (0xA4, 26, 15),
        (0xA4, 51, 48),
        (0x08, 16, 42),
        (0xA4, 23, 57),
    ],
    # 0x5A (0x34): dry Yesterwind off Shore 0x16
    (0x5A, 1): [
        (0x14, 23, 25),
        (0xB1, 25, 4),
        (0x86, 18, 12),
        (0x08, 7, 17),
    ],
    (0x5A, 2): [
        (0x08, 18, 12),
        (0xA4, 25, 4),
        (0xB4, 8, 17),
        (0xB1, 23, 25),
    ],
    # 0x5B (0x16 preserved): clean ONLY the 2 §4.4 OOB p1 entries; keep all 6 in-bounds p1 & all 5 p2
    (0x5B, 1): [
        (0x55, 12, 23),
        (0x0D, 17, 12),
        (0x25, 20, 26),
        (0x14, 7, 5),
        (0x17, 10, 13),
        (0xB8, 28, 23),
    ],
    # 0x5C (0x34): replace Fortress 0x13 Darknut/Leever
    (0x5C, 1): [
        (0x14, 10, 24),
        (0xB1, 22, 12),
        (0x08, 15, 20),
        (0x86, 7, 7),
    ],
    (0x5C, 2): [
        (0xA4, 13, 19),
        (0xB4, 22, 12),
        (0xB1, 8, 26),
        (0x08, 7, 7),
    ],
    # 0x5D (0x35): Border Night-Haunt + purge 2x OOB 0xB3@(53,24)
    (0x5D, 1): [
        (0x05, 11, 12),
        (0x08, 18, 22),
        (0x86, 11, 17),
    ],
    (0x5D, 2): [
        (0xCC, 12, 20),
        (0xA4, 23, 10),
        (0x19, 18, 22),
        (0xB4, 11, 17),
    ],
    # 0x62 (0x34): dry Yesterwind off Shore 0x16
    (0x62, 1): [
        (0xB1, 4, 5),
        (0x08, 18, 23),
        (0x08, 14, 9),
        (0x14, 8, 19),
        (0x86, 20, 21),
    ],
    (0x62, 2): [
        (0x08, 9, 22),
        (0xA4, 18, 24),
        (0xB4, 26, 14),
        (0xB1, 4, 5),
    ],
    # 0x65 (0x35): Border Night-Haunt + purge OOB p1 0x52@(6,44) and OOB p2 0x1D@(6,40)
    (0x65, 1): [
        (0x05, 6, 22),
        (0x08, 24, 19),
        (0x86, 23, 6),
    ],
    (0x65, 2): [
        (0xCC, 9, 8),
        (0xA4, 22, 14),
        (0x19, 6, 22),
        (0xB4, 24, 19),
    ],
    # 0x68 (0x34): South Woods off Volcano/Fortress 0x26
    (0x68, 1): [
        (0xB1, 23, 13),
        (0x08, 11, 15),
        (0x14, 8, 4),
        (0x86, 27, 18),
    ],
    (0x68, 2): [
        (0xA4, 23, 13),
        (0xB4, 10, 5),
        (0xB1, 27, 19),
        (0x08, 11, 14),
    ],
    # 0x69 (0x34): South Woods off 0x26 (land Octorok at walkable 11,17 & 23,24)
    (0x69, 1): [
        (0x08, 23, 24),
        (0x86, 11, 17),
        (0xB1, 12, 13),
        (0x14, 5, 12),
    ],
    (0x69, 2): [
        (0xA4, 12, 13),
        (0xB4, 5, 25),
        (0xB1, 22, 24),
        (0x08, 11, 17),
    ],
    # 0x6A (0x34): preserve Heart Piece 0xEB@(6,4); replace 0xA8/0x55 leaks
    (0x6A, 1): [
        (0xEB, 6, 4),
        (0xB1, 27, 16),
        (0x14, 13, 19),
        (0x86, 20, 12),
        (0x08, 8, 10),
    ],
    (0x6A, 2): [
        (0xEB, 6, 4),
        (0xA4, 27, 16),
        (0xB4, 13, 19),
        (0xB1, 20, 12),
        (0x08, 8, 10),
    ],
    # 0x6D (0x35): Border Night-Haunt (also clears 0x6D p2 (9,19) GROUND-BLOCKER warn)
    (0x6D, 1): [
        (0x05, 13, 21),
        (0x08, 24, 10),
        (0x86, 19, 15),
    ],
    (0x6D, 2): [
        (0xCC, 7, 14),
        (0xA4, 25, 8),
        (0x19, 14, 22),
        (0xB4, 19, 15),
    ],
    # 0x75 (0x19 preserved): clean ONLY the 2 §4.4 OOB Crabs; keep Octoboss 0xA2@(13,18)
    (0x75, 1): [
        (0xA2, 13, 18),
    ],
    # L$76 (0x16 unified): keep p1 intact; populate p2 Sea Shore Night roster (no SeaUrchin/Cucco)
    (0x76, 2): [
        (0xB8, 27, 26),
        (0xB8, 46, 22),
        (0x55, 24, 22),
        (0x55, 5, 58),
        (0xB4, 10, 35),
        (0xB4, 42, 56),
        (0x08, 47, 18),
    ],
}

# Slot contract declarations for self-verification
STATIC_SLOT_REQUIREMENTS: dict[int, tuple[int, set[int]]] = {
    0x14: (0, {0x89}),
    0xCC: (0, {0xB0}),
    0x05: (0, {0xB0}),
    0xCD: (0, {0xB0}),
    0xB8: (1, {0xCA}),
    0xA4: (1, {0x82}),
    0x08: (2, {0x8B}),
    0x55: (2, {0x8B}),  # Eon Abyss L$76/5B also has 0x8C in Slot 3
    0xB1: (3, {0xAE}),
    0x19: (3, {0x88}),
    0xB9: (3, {0x88}),
    0x0B: (3, {0x88, 0x8C}),
    0x25: (3, {0x8C}),
}


def find_z3ed_bin() -> Path:
    env_bin = os.environ.get("Z3ED_BIN")
    if env_bin and Path(env_bin).is_file():
        return Path(env_bin)
    local_bin = Path.home() / ".local" / "bin" / "z3ed"
    if local_bin.is_file():
        return local_bin
    which = shutil.which("z3ed")
    if which:
        return Path(which)
    raise FileNotFoundError("Could not find z3ed binary (checked $Z3ED_BIN, ~/.local/bin/z3ed, PATH)")


def validate_safe_write_target(target: Path) -> Path:
    """Block writes to live .yazeproj, Roms/, DevBuilds/, main checkout, or any git worktree."""
    resolved = target.expanduser().resolve()
    parts_lower = [p.lower() for p in resolved.parts]
    if any(p.endswith(".yazeproj") for p in parts_lower):
        raise PermissionError(f"Refusing write inside .yazeproj bundle: {resolved}")
    if "roms" in parts_lower or "devbuilds" in parts_lower:
        raise PermissionError(f"Refusing write inside protected Roms/DevBuilds directory: {resolved}")

    repo_roots = [ROOT.resolve(), Path("/Users/scawful/src/hobby/oracle-of-secrets").resolve()]
    for r in repo_roots:
        if resolved == r or resolved.is_relative_to(r):
            raise PermissionError(f"Refusing write inside repository/worktree {r}: {resolved}")

    if not resolved.is_file():
        raise FileNotFoundError(f"Target scratch ROM does not exist: {resolved}")
    if resolved.suffix.lower() != ".sfc":
        raise ValueError(f"Target must be a .sfc file: {resolved}")
    return resolved


def decode_blockset_global(raw: tuple[int, int, int, int] | list[int]) -> list[int]:
    return [(b + 0x73) if b != 0 else 0 for b in raw]


def read_ow_sprites_rom(rom: bytes, area_id: int, phase: int) -> list[tuple[int, int, int]]:
    """Read raw Bank $09 overworld sprite entries as [(sprite_id, x, y), ...]."""
    ptr_off = OW_SPR_PTRS_EXPANDED[phase] + area_id * 2
    ptr16 = int.from_bytes(rom[ptr_off:ptr_off + 2], "little")
    pc = 0x048000 + (ptr16 & 0x7FFF)
    out: list[tuple[int, int, int]] = []
    while pc + 3 <= len(rom):
        y = rom[pc]
        if y == 0xFF:
            break
        x = rom[pc + 1]
        sid = rom[pc + 2]
        out.append((sid, x, y))
        pc += 3
    return out


def snapshot_protected_areas(rom: bytes) -> dict[str, Any]:
    """Capture immutable snapshot of L$4B, L$63, and preserved areas for before/after verification."""
    snap: dict[str, Any] = {"spr_gfx": {}, "sprites": {}}
    for area_id in sorted(PROTECTED_AREA_IDS | set(PRESERVED_AREA_SPR_GFX)):
        snap["spr_gfx"][area_id] = rom[OW_SPR_GFX_DW_PC + (area_id - 0x40)]
    for parent_id in sorted(PROTECTED_LARGE_AREAS):
        for ph in (0, 1, 2):
            snap["sprites"][(parent_id, ph)] = read_ow_sprites_rom(rom, parent_id, ph)
    for ph in (0, 1, 2):
        snap["sprites"][(0x50, ph)] = read_ow_sprites_rom(rom, 0x50, ph)
    snap["sprites"][(0x76, 1)] = read_ow_sprites_rom(rom, 0x76, 1)
    snap["sprites"][(0x75, 2)] = read_ow_sprites_rom(rom, 0x75, 2)
    snap["sprites"][(0x5B, 2)] = read_ow_sprites_rom(rom, 0x5B, 2)
    snap["sprites"][(0x51, 1)] = read_ow_sprites_rom(rom, 0x51, 1)
    return snap


def check_preimages(rom: bytes) -> list[str]:
    """Return errors if ROM matches neither expected base preimage nor already-staged state."""
    errors: list[str] = []
    for bs_id, (pre, target) in sorted(SPRITE_BLOCKSET_EDITS.items()):
        off = SPRITE_BLOCKSET_PC + bs_id * 4
        cur = tuple(rom[off:off + 4])
        if cur not in (pre, target):
            errors.append(f"SpriteBlockset 0x{bs_id:02X} unexpected bytes {cur} (expected {pre} or {target})")

    for area_id, (pre, target) in sorted(AREA_SPR_GFX_EDITS.items()):
        if area_id in PROTECTED_AREA_IDS:
            errors.append(f"Internal error: protected area 0x{area_id:02X} present in AREA_SPR_GFX_EDITS")
            continue
        cur = rom[OW_SPR_GFX_DW_PC + (area_id - 0x40)]
        if cur not in (pre, target):
            errors.append(f"Area 0x{area_id:02X} sprGfx unexpected 0x{cur:02X} (expected 0x{pre:02X} or 0x{target:02X})")

    for area_id, expected in sorted(PRESERVED_AREA_SPR_GFX.items()):
        cur = rom[OW_SPR_GFX_DW_PC + (area_id - 0x40)]
        if cur != expected:
            errors.append(f"Preserved area 0x{area_id:02X} sprGfx mismatch: 0x{cur:02X} != 0x{expected:02X}")

    return errors


def _run_z3ed(z3ed_bin: Path, args: list[str]) -> dict[str, Any]:
    cmd = [str(z3ed_bin), *args]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"z3ed command failed ({res.returncode}): {' '.join(cmd)}\n{res.stderr}")
    stdout = res.stdout
    idx = stdout.find("{")
    if idx != -1:
        return json.loads(stdout[idx:])
    return {"raw_stdout": stdout}


def _cleanup_new_baks(rom_path: Path, existing_baks: set[Path]) -> None:
    for p in rom_path.parent.glob(f"{rom_path.name}*.bak*"):
        if p not in existing_baks and p.is_file():
            p.unlink()


def sync_area_sprite_list_z3ed(
    z3ed_bin: Path,
    rom_path: Path,
    area_id: int,
    phase: int,
    target: list[tuple[int, int, int]],
    *,
    write: bool,
) -> tuple[bool, int, int]:
    """Synchronize (area_id, phase) sprite list to exact target via z3ed.

    Returns (changed, removed_count, added_count). Preserves existing identical entries
    and emits zero writes when the list already matches target (strict idempotency).
    """
    rom = rom_path.read_bytes()
    current = read_ow_sprites_rom(rom, area_id, phase)
    if current == target:
        return False, 0, 0
    if not write:
        return True, len(current), len(target)

    # Compute common prefix with target if possible, otherwise keep exact preserved prefix
    keep_len = 0
    for cur_item, tgt_item in zip(current, target):
        if cur_item == tgt_item:
            keep_len += 1
        else:
            break

    removed = 0
    for idx in range(len(current) - 1, keep_len - 1, -1):
        sid = current[idx][0]
        _run_z3ed(
            z3ed_bin,
            [
                "overworld-remove-sprite",
                f"--rom={rom_path}",
                f"--screen=0x{area_id:02X}",
                f"--phase={phase}",
                f"--index={idx}",
                f"--expect-id=0x{sid:02X}",
                "--write",
                "--format=json",
            ],
        )
        removed += 1

    added = 0
    for sid, x, y in target[keep_len:]:
        _run_z3ed(
            z3ed_bin,
            [
                "overworld-add-sprite",
                f"--rom={rom_path}",
                f"--screen=0x{area_id:02X}",
                f"--phase={phase}",
                f"--id=0x{sid:02X}",
                f"--x={x}",
                f"--y={y}",
                "--write",
                "--format=json",
            ],
        )
        added += 1

    return True, removed, added


def verify_staged_rom(rom: bytes) -> list[str]:
    """Verify all staged spritesets, area assignments, slot contracts, and invariants."""
    errors: list[str] = []

    for bs_id, (_, target) in sorted(SPRITE_BLOCKSET_EDITS.items()):
        off = SPRITE_BLOCKSET_PC + bs_id * 4
        cur = tuple(rom[off:off + 4])
        if cur != target:
            errors.append(f"Blockset 0x{bs_id:02X} = {cur}, expected {target}")

    for area_id, (_, target) in sorted(AREA_SPR_GFX_EDITS.items()):
        cur = rom[OW_SPR_GFX_DW_PC + (area_id - 0x40)]
        if cur != target:
            errors.append(f"Area 0x{area_id:02X} sprGfx = 0x{cur:02X}, expected 0x{target:02X}")

    for area_id, expected in sorted(PRESERVED_AREA_SPR_GFX.items()):
        cur = rom[OW_SPR_GFX_DW_PC + (area_id - 0x40)]
        if cur != expected:
            errors.append(f"Preserved area 0x{area_id:02X} sprGfx = 0x{cur:02X}, expected 0x{expected:02X}")

    for (area_id, phase), expected in sorted(TARGET_SPRITE_LISTS.items()):
        cur = read_ow_sprites_rom(rom, area_id, phase)
        if cur != expected:
            errors.append(f"Area 0x{area_id:02X} p{phase} list mismatch: {cur} != {expected}")
        spr_gfx = rom[OW_SPR_GFX_DW_PC + (area_id - 0x40)]
        bs_off = SPRITE_BLOCKSET_PC + spr_gfx * 4
        sheets = decode_blockset_global(rom[bs_off:bs_off + 4])
        sids = {s[0] for s in cur}

        # Verify static slot sheets + dynamic CHR exclusivity
        for sid in sids:
            if sid == 0x52 and area_id == 0x58:
                if sheets[3] != 0x8E:
                    errors.append(f"0x58 p{phase}: Sword&Shield 0x52 needs Slot 3 0x8E, got 0x{sheets[3]:02X}")
            elif sid in STATIC_SLOT_REQUIREMENTS:
                slot_idx, allowed = STATIC_SLOT_REQUIREMENTS[sid]
                if sheets[slot_idx] not in allowed:
                    errors.append(
                        f"0x{area_id:02X} p{phase}: sprite 0x{sid:02X} needs Slot {slot_idx} in "
                        f"{sorted(hex(x) for x in allowed)}, got 0x{sheets[slot_idx]:02X}"
                    )

        if 0x77 in sids and 0x08 in sids:
            errors.append(f"0x{area_id:02X} p{phase}: DekuLeaf (0x77) + Octorok (0x08) Slot 2 CHR overlap")
        if 0xB4 in sids and (sids & {0xAE, 0x0B} or (area_id == 0x58 and 0x52 in sids)):
            errors.append(f"0x{area_id:02X} p{phase}: NightPoe (0xB4) Slot 3 $EC-$FF overlap")
        if 0x86 in sids and (sids & {0x58, 0x0E, 0x71}):
            errors.append(
                f"0x{area_id:02X} p{phase}: DekuBaba (0x86) Slot 2 $84-$BB overlaps Crab/Piratian/Leever"
            )

    # Verify zero OOB coordinates on all 32x32 target maps & §4.4 maps
    for area_id in (0x51, 0x52, 0x5A, 0x5B, 0x5C, 0x5D, 0x62, 0x65, 0x68, 0x69, 0x6A, 0x6D, 0x75):
        for ph in (0, 1, 2):
            for sid, x, y in read_ow_sprites_rom(rom, area_id, ph):
                if x >= 32 or y >= 32:
                    errors.append(f"OOB sprite on 32x32 area 0x{area_id:02X} p{ph}: 0x{sid:02X}@({x},{y})")

    return errors


def stage_layer1_rosters(
    rom_path: Path,
    *,
    write: bool = False,
    z3ed_bin: Path | None = None,
) -> dict[str, Any]:
    """Plan or apply Option 1A Layer 1 edits cleanly and idempotently."""
    target = validate_safe_write_target(rom_path) if write else rom_path.expanduser().resolve()
    if not target.is_file():
        raise FileNotFoundError(f"ROM not found: {target}")

    resolved_z3ed = z3ed_bin or find_z3ed_bin()
    initial_bytes = target.read_bytes()
    before_sha = hashlib.sha256(initial_bytes).hexdigest()

    pre_errs = check_preimages(initial_bytes)
    if pre_errs:
        raise ValueError("Preimage check failed:\n  " + "\n  ".join(pre_errs))

    before_snap = snapshot_protected_areas(initial_bytes)
    existing_baks = set(target.parent.glob(f"{target.name}*.bak*"))

    sprite_changes: list[dict[str, Any]] = []
    for (area_id, phase), tgt_list in sorted(TARGET_SPRITE_LISTS.items()):
        if area_id in PROTECTED_AREA_IDS:
            raise PermissionError(f"Refusing to mutate protected area 0x{area_id:02X}")
        changed, removed, added = sync_area_sprite_list_z3ed(
            resolved_z3ed, target, area_id, phase, tgt_list, write=write
        )
        if changed:
            sprite_changes.append(
                {
                    "area_id": f"0x{area_id:02X}",
                    "phase": phase,
                    "removed": removed,
                    "added": added,
                }
            )

    if write:
        _cleanup_new_baks(target, existing_baks)

    # Re-read after z3ed native saves (which rebuild bank $09 tables), then patch blocksets & area sprGfx
    buf = bytearray(target.read_bytes())
    blockset_changes: list[dict[str, Any]] = []
    for bs_id, (_, tgt_raw) in sorted(SPRITE_BLOCKSET_EDITS.items()):
        off = SPRITE_BLOCKSET_PC + bs_id * 4
        cur = tuple(buf[off:off + 4])
        if cur != tgt_raw:
            blockset_changes.append(
                {
                    "spriteset_id": f"0x{bs_id:02X}",
                    "from": [f"0x{b:02X}" for b in cur],
                    "to": [f"0x{b:02X}" for b in tgt_raw],
                    "global": [f"0x{g:02X}" for g in decode_blockset_global(tgt_raw)],
                }
            )
            if write:
                buf[off:off + 4] = bytes(tgt_raw)

    area_gfx_changes: list[dict[str, Any]] = []
    for area_id, (_, tgt_gfx) in sorted(AREA_SPR_GFX_EDITS.items()):
        off = OW_SPR_GFX_DW_PC + (area_id - 0x40)
        cur = buf[off]
        if cur != tgt_gfx:
            area_gfx_changes.append(
                {
                    "area_id": f"0x{area_id:02X}",
                    "from": f"0x{cur:02X}",
                    "to": f"0x{tgt_gfx:02X}",
                }
            )
            if write:
                buf[off] = tgt_gfx

    if write and (blockset_changes or area_gfx_changes):
        target.write_bytes(buf)

    final_bytes = target.read_bytes() if write else bytes(buf)
    after_sha = hashlib.sha256(final_bytes).hexdigest()

    if write:
        after_snap = snapshot_protected_areas(final_bytes)
        if after_snap != before_snap:
            raise RuntimeError(
                "Protected/preserved invariant violated after staging!\n"
                f"before={before_snap}\nafter={after_snap}"
            )
        verify_errs = verify_staged_rom(final_bytes)
        if verify_errs:
            raise RuntimeError("Post-staging verification failed:\n  " + "\n  ".join(verify_errs))

    return {
        "mode": "write" if write else "dry-run",
        "rom": str(target),
        "before_sha256": before_sha,
        "after_sha256": after_sha,
        "idempotent_noop": before_sha == after_sha and not (sprite_changes or blockset_changes or area_gfx_changes),
        "blockset_changes": blockset_changes,
        "area_gfx_changes": area_gfx_changes,
        "sprite_list_changes": sprite_changes,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rom", required=True, help="Path to private scratch ROM copy (.sfc)")
    parser.add_argument("--write", action="store_true", help="Apply staged edits (default: --dry-run)")
    parser.add_argument("--dry-run", action="store_true", help="Report planned edits without writing")
    parser.add_argument("--verify-only", action="store_true", help="Verify ROM against staged Option 1A state")
    parser.add_argument("--z3ed", help="Optional path to z3ed binary")
    parser.add_argument("--json", action="store_true", help="Print JSON summary")
    args = parser.parse_args(argv)

    if args.write and args.dry_run:
        parser.error("Cannot pass both --write and --dry-run")

    rom_path = Path(args.rom)
    if args.verify_only:
        errs = verify_staged_rom(rom_path.read_bytes())
        if args.json:
            print(json.dumps({"verify_only": True, "ok": not errs, "errors": errs}, indent=2))
        elif errs:
            for e in errs:
                print(f"ERROR: {e}", file=sys.stderr)
        else:
            print(f"[ok] {rom_path} matches Option 1A Layer 1 staged state")
        return 1 if errs else 0

    z3ed_bin = Path(args.z3ed) if args.z3ed else None
    summary = stage_layer1_rosters(rom_path, write=bool(args.write), z3ed_bin=z3ed_bin)
    if args.json:
        print(json.dumps(summary, indent=2))
    else:
        print(
            f"[{summary['mode']}] {summary['rom']} | blocksets={len(summary['blockset_changes'])} "
            f"area_gfx={len(summary['area_gfx_changes'])} sprite_lists={len(summary['sprite_list_changes'])} "
            f"sha={summary['after_sha256'][:12]}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Staged Night-Phase VRAM Contention, Map $2F Palette Parity & Defensive Pit Hygiene.

Stages three verified post-Beta-1 ROM data fixes onto a disposable ROM copy:
  1. Five Overworld Night Phase (p2) VRAM contention maps ($1A, $1B, $1C, $32, $35):
     - Wolfos ($A9) DMAs 4,096 B to VRAM $5800-$5FFF (Slots 2 & 3), while HylianGuard
       / Stalfos ($41/$45) share Slot 1 ($5400-$57FF) and coastal/field enemies
       ($08 Octorok, $55 FireBallZora, $58 Crab) use Slots 2 & 3 ($7F/$84).
     - On Castle Quest Grounds ($1A, $1B, $1C p2), retain Wolfos ($A9) for the Wolf
       Mask quest and replace Slot 1/2 guards & Octoroks with Page-0 nighttime enemies
       Booki ($CC) / ThunderGhost ($CD) from universal Sheet $B0 ($5000-$53FF).
     - On Southern/Eastern Shore ($32, $35 p2), replace Wolfos ($A9) with Booki ($CC)
       so coastal Zoras ($55), Crabs ($58), and night patrols ($41) stay intact.
  2. Map $2F Phase 0 `spr_pal` parity (`$01 -> $13` for `Spr $A0` Deku Scrub, matching
     Phases 1 & 2, idempotent when already `$13`).
  3. Defensive `holewarp` hygiene on `Rm $0015` (`$00 -> $15`), `Rm $00AF` (`$02 -> $AF`),
     `Rm $00BF` (`$02 -> $BF`), and `Rm $00FA` (`$00 -> $FA`) so unguarded pits cannot
     warp to `Rm $0000` (Triforce) or `Rm $0002` (Kydreeok) while remaining 100%
     disjoint from `D5_GLACIA_CHUTES` (`$AE/$AF/$BF/$CF/$DD` object/door/pot streams).

Defaults to `--dry-run` (read-only audit, zero writes). Refuses any write target
inside live `.yazeproj/` or `Roms/`.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Sequence

LIVE_YAZE_DIR = Path("/Users/scawful/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj")
LIVE_ROMS_DIR = Path("/Users/scawful/src/hobby/oracle-of-secrets/Roms")
REPO_ROMS_DIR = Path(__file__).resolve().parents[2] / "Roms"

OW_SPR_PAL_PC = 0x007B41
MAP_2F_P0_PAL_PC = OW_SPR_PAL_PC + 0x2F
MAP_2F_TARGET_PAL = 0x13

OW_SPR_PTRS_EXPANDED = (0x141438, 0x141578, 0x1416B8)
DEFAULT_SPRITE_BANK = 0x09

ROOM_HDR_PTR_OPERAND_BANK_PC = 0x0B5E7
ROOM_HDR_PTR_TABLE_PC = 0x110000

CASTLE_QUEST_NIGHT_MAPS = (0x1A, 0x1B, 0x1C)
COAST_NIGHT_MAPS = (0x32, 0x35)
NIGHT_CONTENTION_MAPS = CASTLE_QUEST_NIGHT_MAPS + COAST_NIGHT_MAPS

# Page-0 ($5000-$53FF, universal Sheet $B0) nighttime replacements for conflicting slots.
SPR_BOOKI = 0xCC
SPR_THUNDER_GHOST = 0xCD
SPR_WOLFOS = 0xA9

# Castle maps keep $A9 (Wolf Mask quest) and clear guards/Octoroks/stale Slot 1/2 entries.
CASTLE_REPLACE_BY_ID = {
    0x41: SPR_BOOKI,
    0x42: SPR_BOOKI,
    0x43: SPR_BOOKI,
    0x44: SPR_BOOKI,
    0x45: SPR_THUNDER_GHOST,
    0x08: SPR_BOOKI,
    0x05: SPR_BOOKI,
}

# Defensive self-reset holewarp targets (id = room low byte).
HOLEWARP_SELF_RESET_ROOMS: tuple[tuple[int, int, str], ...] = (
    (0x0015, 0x15, "ID08 Rm $0015 pit room: avoid $0000 Triforce fallback"),
    (0x00AF, 0xAF, "D5 Glacia Rm $00AF: avoid $0002 Kydreeok boss fallback"),
    (0x00BF, 0xBF, "D5 Glacia Rm $00BF: avoid $0002 Kydreeok boss fallback"),
    (0x00FA, 0xFA, "INT Rm $00FA: avoid $0000 Triforce fallback"),
)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def is_protected_write_target(path: Path) -> str | None:
    """Return an error reason if `path` targets a live .yazeproj or Roms/ directory."""
    resolved = path.resolve(strict=False)
    for protected_root, label in (
        (LIVE_YAZE_DIR.resolve(strict=False), "live .yazeproj"),
        (LIVE_ROMS_DIR.resolve(strict=False), "live Roms/"),
        (REPO_ROMS_DIR.resolve(strict=False), "worktree Roms/"),
    ):
        if resolved == protected_root or protected_root in resolved.parents:
            return f"refusing write targeting {label}: {resolved}"
    for part in resolved.parts:
        low = part.lower()
        if low.endswith(".yazeproj") or low == "roms":
            return f"refusing write inside protected path component '{part}': {resolved}"
    return None


def snes_to_pc(addr: int) -> int:
    return ((addr >> 16) & 0x7F) * 0x8000 + (addr & 0x7FFF)


def resolve_room_header_pc(rom_data: bytearray | bytes, room_id: int) -> int:
    """Resolve 14-byte room header PC address dynamically from ROM bank $01/$22 tables."""
    if not (0 <= room_id < 296):
        raise ValueError(f"room_id out of range: 0x{room_id:04X}")
    bank = rom_data[ROOM_HDR_PTR_OPERAND_BANK_PC]
    ptr_off = ROOM_HDR_PTR_TABLE_PC + room_id * 2
    addr16 = int.from_bytes(rom_data[ptr_off:ptr_off + 2], "little")
    if addr16 < 0x8000:
        raise ValueError(f"room 0x{room_id:04X} header ptr ${bank:02X}:{addr16:04X} is not LoROM")
    return snes_to_pc((bank << 16) | addr16)


def _decode_ow_sprite_list_pc(rom_data: bytearray | bytes, map_id: int, phase: int) -> tuple[int, int]:
    ptr_pc = OW_SPR_PTRS_EXPANDED[phase] + map_id * 2
    ptr16 = int.from_bytes(rom_data[ptr_pc:ptr_pc + 2], "little")
    if ptr16 < 0x8000:
        raise ValueError(f"Map 0x{map_id:02X} p{phase} sprite ptr 0x{ptr16:04X} < 0x8000")
    return ptr16, snes_to_pc((DEFAULT_SPRITE_BANK << 16) | ptr16)


def _collect_shared_p2_pointers(rom_data: bytearray | bytes, targets: Sequence[int]) -> dict[int, list[int]]:
    """Verify target Night Phase pointers are not aliased by non-target maps."""
    target_ptrs = {m: _decode_ow_sprite_list_pc(rom_data, m, 2)[0] for m in targets}
    by_ptr: dict[int, list[int]] = {}
    for m in range(0xA0):
        ptr16, _ = _decode_ow_sprite_list_pc(rom_data, m, 2)
        if ptr16 in target_ptrs.values():
            by_ptr.setdefault(ptr16, []).append(m)
    return {m: by_ptr[ptr16] for m, ptr16 in target_ptrs.items() if len(by_ptr[ptr16]) > 1}


def _read_ow_sprite_entries(rom_data: bytearray | bytes, list_pc: int) -> list[tuple[int, int, int, int]]:
    entries: list[tuple[int, int, int, int]] = []
    pos = list_pc
    while pos + 2 < len(rom_data) and rom_data[pos] != 0xFF and len(entries) < 64:
        entries.append((pos, rom_data[pos], rom_data[pos + 1], rom_data[pos + 2]))
        pos += 3
    if pos >= len(rom_data) or rom_data[pos] != 0xFF:
        raise ValueError(f"Unterminated OW sprite list at PC 0x{list_pc:06X}")
    return entries


def apply_night_vram_fixes(buf: bytearray) -> list[dict]:
    shared = _collect_shared_p2_pointers(buf, NIGHT_CONTENTION_MAPS)
    if shared:
        raise ValueError(f"Shared OW Night Phase sprite pointers detected: {shared}")
    actions: list[dict] = []
    for map_id in NIGHT_CONTENTION_MAPS:
        ptr16, list_pc = _decode_ow_sprite_list_pc(buf, map_id, 2)
        entries = _read_ow_sprite_entries(buf, list_pc)
        before_ids = [sid for _, _, _, sid in entries]
        edits: list[str] = []
        for entry_pc, _y, _x, sid in entries:
            new_sid = sid
            if map_id in CASTLE_QUEST_NIGHT_MAPS:
                new_sid = CASTLE_REPLACE_BY_ID.get(sid, sid)
            elif map_id in COAST_NIGHT_MAPS and sid == SPR_WOLFOS:
                new_sid = SPR_BOOKI
            if new_sid != sid:
                buf[entry_pc + 2] = new_sid
                edits.append(f"${sid:02X}->${new_sid:02X}@0x{entry_pc + 2:06X}")
        after_ids = [buf[pos + 2] for pos, _, _, _ in entries]
        actions.append({
            "name": f"ow_night_map_{map_id:02x}",
            "pc_offset": f"0x{list_pc:06X}",
            "status": "applied" if edits else "already_clean",
            "before": " ".join(f"${s:02X}" for s in before_ids),
            "after": " ".join(f"${s:02X}" for s in after_ids),
            "rationale": (
                f"Map ${map_id:02X} p2 (ptr ${ptr16:04X}): "
                + (", ".join(edits) if edits else "no Wolfos/Slot-1/Slot-2 contention")
            ),
        })
    return actions


def apply_map_2f_palette_parity(buf: bytearray) -> dict:
    before = buf[MAP_2F_P0_PAL_PC]
    p1 = buf[OW_SPR_PAL_PC + 0x40 + 0x2F]
    p2 = buf[OW_SPR_PAL_PC + 0x80 + 0x2F]
    if before == MAP_2F_TARGET_PAL:
        status = "already_clean"
    else:
        buf[MAP_2F_P0_PAL_PC] = MAP_2F_TARGET_PAL
        status = "applied"
    return {
        "name": "map_2f_p0_spr_pal",
        "pc_offset": f"0x{MAP_2F_P0_PAL_PC:06X}",
        "status": status,
        "before": f"0x{before:02X}",
        "after": f"0x{buf[MAP_2F_P0_PAL_PC]:02X}",
        "rationale": f"Map $2F spr_pal parity p0->0x{MAP_2F_TARGET_PAL:02X} (p1=0x{p1:02X}, p2=0x{p2:02X})",
    }


def apply_holewarp_hygiene(buf: bytearray) -> list[dict]:
    actions: list[dict] = []
    for room_id, target_warp, rationale in HOLEWARP_SELF_RESET_ROOMS:
        hdr_pc = resolve_room_header_pc(buf, room_id)
        hw_pc = hdr_pc + 9
        before = buf[hw_pc]
        if before == target_warp:
            status = "already_clean"
        else:
            buf[hw_pc] = target_warp
            status = "applied"
        actions.append({
            "name": f"room_{room_id:04x}_holewarp",
            "pc_offset": f"0x{hw_pc:06X}",
            "status": status,
            "before": f"0x{before:02X}",
            "after": f"0x{buf[hw_pc]:02X}",
            "rationale": rationale,
        })
    return actions


def audit_rm_0079_pit_damage(rom_data: bytearray | bytes) -> dict:
    """Audit Rm $0079 pit protection in base $00:990C or extended $33:F860 table."""
    scan_len = int.from_bytes(rom_data[0x394A6:0x394A8], "little")  # $07:94A6
    tbl_snes = int.from_bytes(rom_data[0x394AB:0x394AE], "little")  # $07:94AB
    tbl_pc = snes_to_pc(tbl_snes)
    entries: list[int] = []
    if tbl_pc + scan_len + 2 <= len(rom_data):
        entries = [
            int.from_bytes(rom_data[tbl_pc + off:tbl_pc + off + 2], "little")
            for off in range(0, scan_len + 2, 2)
        ]
    in_table = 0x0079 in entries
    hdr_pc = resolve_room_header_pc(rom_data, 0x0079)
    return {
        "name": "room_0079_pit_damage_audit",
        "pc_offset": f"0x{tbl_pc:06X}",
        "status": "already_clean" if in_table else "unpatched_base_only",
        "before": f"table=${tbl_snes:06X} count={len(entries)} has_0079={in_table}",
        "after": f"holewarp=0x{rom_data[hdr_pc + 9]:02X}",
        "rationale": (
            "Rm $0079 guarded in compiled RoomsWithPitDamage_Ext"
            if in_table
            else "Input ROM uses uncompiled base $00:990C; asar build adds $0079 in Dungeons/sky_pit_damage.asm"
        ),
    }


def plan_and_apply(buf: bytearray) -> list[dict]:
    actions: list[dict] = []
    actions.extend(apply_night_vram_fixes(buf))
    actions.append(apply_map_2f_palette_parity(buf))
    actions.extend(apply_holewarp_hygiene(buf))
    actions.append(audit_rm_0079_pit_damage(buf))
    return actions


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--rom",
        type=Path,
        default=REPO_ROMS_DIR / "oos168.sfc",
        help="Read-only source ROM path (default: %(default)s)",
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="Report planned edits without writing (default)")
    mode.add_argument(
        "--stage-dir",
        type=Path,
        default=None,
        help="Write patched copy inside this non-protected directory",
    )
    parser.add_argument(
        "--output-name",
        default="staged_night_vram_and_pits.sfc",
        help="Filename to write inside --stage-dir (default: %(default)s)",
    )
    parser.add_argument("--json", action="store_true", help="Emit JSON report")
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    src_path: Path = args.rom
    if not src_path.is_file():
        print(f"error: input ROM not found: {src_path}", file=sys.stderr)
        return 2

    out_path: Path | None = None
    if args.stage_dir is not None and not args.dry_run:
        stage_dir: Path = args.stage_dir
        out_path = stage_dir / args.output_name
        for candidate in (stage_dir, out_path):
            reason = is_protected_write_target(candidate)
            if reason is not None:
                print(f"error: {reason}", file=sys.stderr)
                return 3
        if out_path.resolve(strict=False) == src_path.resolve(strict=False):
            print(f"error: staged output resolves to input --rom: {out_path}", file=sys.stderr)
            return 3

    raw = src_path.read_bytes()
    before_sha = sha256_bytes(raw)
    buf = bytearray(raw)
    try:
        actions = plan_and_apply(buf)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 4

    after_sha = sha256_bytes(bytes(buf))
    mode_label = "stage" if out_path is not None else "dry-run"
    if out_path is not None:
        args.stage_dir.mkdir(parents=True, exist_ok=True)
        out_path.write_bytes(buf)

    payload = {
        "mode": mode_label,
        "input_rom": str(src_path),
        "staged_rom": str(out_path) if out_path is not None else None,
        "input_sha256": before_sha,
        "output_sha256": after_sha,
        "patch_count": sum(1 for a in actions if a["status"] == "applied"),
        "actions": actions,
    }
    if args.json:
        print(json.dumps(payload, indent=2))
    else:
        print(f"[{mode_label}] input={src_path} sha256={before_sha[:12]} -> {after_sha[:12]}")
        if out_path is not None:
            print(f"[{mode_label}] wrote staged copy: {out_path}")
        for act in actions:
            print(
                f"  {act['status']:18s} {act['name']:26s} {act['pc_offset']} "
                f"{act['before']}->{act['after']} | {act['rationale']}"
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Stage Light World Twinrova (Koume & Kotake, $2E) encounters on a disposable ROM.

Stages Sprite_GlaciaWitches ($2E) in BOTH Day (Phase 1) and Night (Phase 2):
  - Encounter 1 (Primary):       OW $06 Glacia Estate Courtyard @ (10, 17)
  - Encounter 2 (Complementary): OW $07 Snow Mountain SE Plaza  @ (24, 21)

Single-actor controller design: one $2E entry draws BOTH Koume (SP3) and Kotake
(SP4) symmetrically at safe ground anchors ((8,18)/(13,18) on OW $06; (22,21)/(26,21)
on OW $07), keeping Entrance $34 (10,14) and Wolfos/Mountain trails unobstructed.

Native Revision 3/4/5 (OOSOW192) vs legacy support:
  - When OOSOW192 native tables are present (PC 0x147000), updates both legacy Bank $09
    and native OOSOW192 tables (16, 17, 18, 412 + directory CRCs) via z3ed
    overworld-add-sprite / overworld-remove-sprite.
  - Otherwise falls back to clean Bank $09 slack relocation in PC 0x4D234..0x4D27D.

Safety & reversibility:
  - Defaults to read-only check/preview mode; pass --write to mutate a disposable ROM.
  - Strictly refuses writes inside live .yazeproj/, live/worktree Roms/, or master ROMs.
  - Supports --revert to strip $2E cleanly.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Sequence

LIVE_YAZE_DIR = Path("/Users/scawful/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj")
LIVE_ROMS_DIR = Path("/Users/scawful/src/hobby/oracle-of-secrets/Roms")
REPO_ROMS_DIR = Path(__file__).resolve().parents[2] / "Roms"
DEFAULT_Z3ED = Path("/Users/scawful/.local/bin/z3ed")

NATIVE_MAGIC_PC = 0x147000
NATIVE_MAGIC = b"OOSOW192"

# ZSCustomOverworld expanded Light/Dark OW sprite pointer tables (16-bit ptrs into Bank $09)
OW_SPR_PTRS_EXPANDED = (0x141438, 0x141578, 0x1416B8)
BANK09_PC_BASE = 0x048000
BANK09_PC_LIMIT = 0x050000

# Free 0xFF slack window inside Bank $09 OW sprite block ($09:D234..$09:D27D)
SLACK_MIN_PC = 0x04D234
SLACK_MAX_PC = 0x04D27E  # exclusive; Sky Loomi ($2F) / Wind Tribe ($3E) start at 0x04D27E

SPR_GLACIA_WITCHES = 0x2E

# Target placements: (map_id, phases, x_tile, y_tile, label)
PLACEMENTS: tuple[tuple[int, tuple[int, ...], int, int, str], ...] = (
    (0x06, (1, 2), 10, 17, "OW $06 Glacia Estate Courtyard (Koume/Kotake twin ambush)"),
    (0x07, (1, 2), 24, 21, "OW $07 Snow Mountain SE Plaza (Wolfos Cave / Old Man route)"),
)

_TILE_RE = re.compile(r"^\s*\(\s*(\d+)\s*,\s*(\d+)\s*\)\s*$")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def is_protected_write_target(path: Path) -> str | None:
    """Refuse writes targeting live .yazeproj, live Roms/, or worktree Roms/."""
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


def is_native_overworld_rom(data: bytes | bytearray) -> bool:
    return len(data) >= NATIVE_MAGIC_PC + len(NATIVE_MAGIC) and (
        bytes(data[NATIVE_MAGIC_PC:NATIVE_MAGIC_PC + len(NATIVE_MAGIC)]) == NATIVE_MAGIC
    )


def resolve_z3ed(explicit: Path | None = None) -> Path:
    candidates: list[Path] = []
    if explicit is not None:
        candidates.append(explicit)
    env_bin = os.environ.get("OOS_Z3ED")
    if env_bin:
        candidates.append(Path(env_bin))
    which_bin = shutil.which("z3ed")
    if which_bin:
        candidates.append(Path(which_bin))
    candidates.append(DEFAULT_Z3ED)
    for cand in candidates:
        if cand.is_file() and os.access(cand, os.X_OK):
            return cand
    raise FileNotFoundError("Could not find executable z3ed binary; pass --z3ed or set OOS_Z3ED")


def _extract_json_payload(stdout: str) -> dict:
    """Parse the trailing JSON object emitted after z3ed [INFO] log lines."""
    decoder = json.JSONDecoder()
    for line_idx, line in enumerate(stdout.splitlines(keepends=True)):
        if line.lstrip().startswith("{"):
            offset = sum(len(l) for l in stdout.splitlines(keepends=True)[:line_idx])
            obj, _ = decoder.raw_decode(stdout[offset:])
            return obj
    raise ValueError(f"z3ed output contained no JSON payload:\n{stdout}")


def _run_z3ed(z3ed_bin: Path, args: Sequence[str]) -> dict:
    proc = subprocess.run(
        [str(z3ed_bin), *args],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"z3ed failed ({proc.returncode}) for {' '.join(args)}:\n"
            f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
        )
    return _extract_json_payload(proc.stdout)


def _list_z3ed_sprites(z3ed_bin: Path, rom_path: Path, map_id: int, phase: int) -> list[dict]:
    data = _run_z3ed(
        z3ed_bin,
        [
            "overworld-list-sprites",
            f"--rom={rom_path}",
            f"--screen=0x{map_id:02X}",
            f"--phase={phase}",
            "--format=json",
        ],
    )
    return list(data.get("Overworld Sprites", {}).get("sprites", []))


def _parse_tile(tile_str: str) -> tuple[int, int]:
    match = _TILE_RE.match(tile_str)
    if not match:
        raise ValueError(f"Unexpected z3ed tile format: {tile_str!r}")
    return int(match.group(1)), int(match.group(2))


def apply_placements_native(
    work_rom: Path,
    *,
    z3ed_bin: Path,
    revert: bool = False,
) -> dict:
    """Mutate a disposable native OOSOW192 ROM copy cleanly via z3ed."""
    actions: list[dict] = []
    for map_id, phs, x_tile, y_tile, label in PLACEMENTS:
        for ph in phs:
            sprites = _list_z3ed_sprites(z3ed_bin, work_rom, map_id, ph)
            matches = [
                s for s in sprites
                if int(s["sprite_id"], 16) == SPR_GLACIA_WITCHES
            ]
            if revert:
                if not matches:
                    actions.append({
                        "map": f"0x{map_id:02X}",
                        "phase": ph,
                        "status": "already_reverted",
                        "entries": len(sprites),
                    })
                    continue
                for entry in sorted(matches, key=lambda s: int(s["list_index"]), reverse=True):
                    _run_z3ed(
                        z3ed_bin,
                        [
                            "overworld-remove-sprite",
                            f"--rom={work_rom}",
                            f"--screen=0x{map_id:02X}",
                            f"--phase={ph}",
                            f"--index={int(entry['list_index'])}",
                            f"--expect-id=0x{SPR_GLACIA_WITCHES:02X}",
                            "--write",
                            "--allow-project-rom",
                            "--format=json",
                        ],
                    )
                after = _list_z3ed_sprites(z3ed_bin, work_rom, map_id, ph)
                actions.append({
                    "map": f"0x{map_id:02X}",
                    "phase": ph,
                    "label": label,
                    "status": "reverted",
                    "entries": [
                        (*_parse_tile(s["tile"]), s["sprite_id"])
                        for s in after
                    ],
                })
                continue

            if len(matches) == 1 and _parse_tile(matches[0]["tile"]) == (x_tile, y_tile):
                actions.append({
                    "map": f"0x{map_id:02X}",
                    "phase": ph,
                    "status": "already_staged",
                    "entries": len(sprites),
                })
                continue

            for entry in sorted(matches, key=lambda s: int(s["list_index"]), reverse=True):
                _run_z3ed(
                    z3ed_bin,
                    [
                        "overworld-remove-sprite",
                        f"--rom={work_rom}",
                        f"--screen=0x{map_id:02X}",
                        f"--phase={ph}",
                        f"--index={int(entry['list_index'])}",
                        f"--expect-id=0x{SPR_GLACIA_WITCHES:02X}",
                        "--write",
                        "--allow-project-rom",
                        "--format=json",
                    ],
                )
            _run_z3ed(
                z3ed_bin,
                [
                    "overworld-add-sprite",
                    f"--rom={work_rom}",
                    f"--screen=0x{map_id:02X}",
                    f"--phase={ph}",
                    f"--id=0x{SPR_GLACIA_WITCHES:02X}",
                    f"--x={x_tile}",
                    f"--y={y_tile}",
                    "--write",
                    "--allow-project-rom",
                    "--format=json",
                ],
            )
            after = _list_z3ed_sprites(z3ed_bin, work_rom, map_id, ph)
            actions.append({
                "map": f"0x{map_id:02X}",
                "phase": ph,
                "label": label,
                "status": "staged",
                "entries": [
                    (*_parse_tile(s["tile"]), s["sprite_id"])
                    for s in after
                ],
            })

    return {
        "backend": "z3ed_native_oosow192",
        "sprite_id": f"0x{SPR_GLACIA_WITCHES:02X}",
        "actions": actions,
    }


def snes_to_pc_bank09(ptr16: int) -> int:
    if ptr16 < 0x8000:
        raise ValueError(f"Invalid Bank $09 LoROM pointer 0x{ptr16:04X} (< 0x8000)")
    return BANK09_PC_BASE + (ptr16 - 0x8000)


def pc_to_snes16_bank09(pc: int) -> int:
    if not (BANK09_PC_BASE <= pc < BANK09_PC_LIMIT):
        raise ValueError(f"PC 0x{pc:06X} outside Bank $09")
    return 0x8000 + (pc - BANK09_PC_BASE)


def decode_ow_sprite_ptr(rom: bytes | bytearray, map_id: int, phase: int) -> tuple[int, int]:
    ptr_pc = OW_SPR_PTRS_EXPANDED[phase] + map_id * 2
    ptr16 = int.from_bytes(rom[ptr_pc:ptr_pc + 2], "little")
    return ptr16, snes_to_pc_bank09(ptr16)


def write_ow_sprite_ptr(rom: bytearray, map_id: int, phase: int, ptr16: int) -> None:
    ptr_pc = OW_SPR_PTRS_EXPANDED[phase] + map_id * 2
    rom[ptr_pc:ptr_pc + 2] = ptr16.to_bytes(2, "little")


def read_ow_sprite_entries(rom: bytes | bytearray, list_pc: int) -> list[tuple[int, int, int]]:
    """Return [(x_tile, y_tile, sprite_id), ...] from a Bank $09 0xFF-terminated list."""
    out: list[tuple[int, int, int]] = []
    pos = list_pc
    while pos < len(rom) and rom[pos] != 0xFF and len(out) < 64:
        if pos + 2 >= len(rom):
            raise ValueError(f"Truncated OW sprite entry at PC 0x{pos:06X}")
        y_tile = rom[pos] & 0x3F
        x_tile = rom[pos + 1] & 0x3F
        sid = rom[pos + 2]
        out.append((x_tile, y_tile, sid))
        pos += 3
    if pos >= len(rom) or rom[pos] != 0xFF:
        raise ValueError(f"Unterminated OW sprite list at PC 0x{list_pc:06X}")
    return out


def encode_ow_sprite_entries(entries: Sequence[tuple[int, int, int]]) -> bytes:
    buf = bytearray()
    for x_tile, y_tile, sid in entries:
        buf.extend((y_tile & 0x3F, x_tile & 0x3F, sid & 0xFF))
    buf.append(0xFF)
    return bytes(buf)


def collect_non_target_ptrs(rom: bytes | bytearray, targets: set[tuple[int, int]]) -> set[int]:
    used: set[int] = set()
    for phase in (0, 1, 2):
        for map_id in range(0xA0):
            if (map_id, phase) in targets:
                continue
            ptr16, _ = decode_ow_sprite_ptr(rom, map_id, phase)
            used.add(ptr16)
    return used


def find_bank09_free_tail(rom: bytes | bytearray, needed: int, alloc_ceiling: int) -> int:
    """Allocate `needed` contiguous 0xFF bytes top-down ending at `alloc_ceiling`."""
    start = alloc_ceiling - needed
    if start < SLACK_MIN_PC:
        raise ValueError(
            f"Insufficient Bank $09 OW sprite slack: need {needed} B below 0x{alloc_ceiling:06X}, "
            f"floor is 0x{SLACK_MIN_PC:06X}"
        )
    window = rom[start:alloc_ceiling]
    if any(b != 0xFF for b in window):
        raise ValueError(
            f"Bank $09 slack region 0x{start:06X}..0x{alloc_ceiling:06X} is not empty (non-0xFF)"
        )
    return start


def apply_placements(buf: bytearray, *, revert: bool = False) -> dict:
    """Legacy ZSCustomOverworld Bank $09 in-memory placer/reverter."""
    target_pairs = {(m, ph) for m, phs, _, _, _ in PLACEMENTS for ph in phs}
    other_ptrs = collect_non_target_ptrs(buf, target_pairs)

    used_slack_ranges: list[tuple[int, int]] = []
    for map_id, phs, _, _, _ in PLACEMENTS:
        for ph in phs:
            ptr16, list_pc = decode_ow_sprite_ptr(buf, map_id, ph)
            if ptr16 in other_ptrs:
                raise ValueError(
                    f"Target OW ${map_id:02X} ph{ph} ptr ${ptr16:04X} aliases another map"
                )
            if SLACK_MIN_PC <= list_pc < SLACK_MAX_PC:
                raw_len = len(encode_ow_sprite_entries(read_ow_sprite_entries(buf, list_pc)))
                used_slack_ranges.append((list_pc, list_pc + raw_len))

    alloc_cursor = min((r[0] for r in used_slack_ranges), default=SLACK_MAX_PC)
    actions: list[dict] = []

    for map_id, phs, x_tile, y_tile, label in PLACEMENTS:
        for ph in phs:
            ptr16, list_pc = decode_ow_sprite_ptr(buf, map_id, ph)
            entries = read_ow_sprite_entries(buf, list_pc)
            has_witch = any(sid == SPR_GLACIA_WITCHES for _, _, sid in entries)

            if revert:
                if not has_witch:
                    actions.append({
                        "map": f"0x{map_id:02X}",
                        "phase": ph,
                        "status": "already_reverted",
                        "entries": len(entries),
                    })
                    continue
                new_entries = [e for e in entries if e[2] != SPR_GLACIA_WITCHES]
            else:
                if has_witch and (x_tile, y_tile, SPR_GLACIA_WITCHES) in entries:
                    actions.append({
                        "map": f"0x{map_id:02X}",
                        "phase": ph,
                        "status": "already_staged",
                        "ptr": f"${ptr16:04X}",
                        "entries": len(entries),
                    })
                    continue
                new_entries = [e for e in entries if e[2] != SPR_GLACIA_WITCHES]
                new_entries.append((x_tile, y_tile, SPR_GLACIA_WITCHES))

            payload = encode_ow_sprite_entries(new_entries)
            if len(payload) <= len(encode_ow_sprite_entries(entries)):
                buf[list_pc:list_pc + len(payload)] = payload
                new_ptr16 = ptr16
                new_pc = list_pc
            else:
                new_pc = find_bank09_free_tail(buf, len(payload), alloc_cursor)
                alloc_cursor = new_pc
                buf[new_pc:new_pc + len(payload)] = payload
                new_ptr16 = pc_to_snes16_bank09(new_pc)
                write_ow_sprite_ptr(buf, map_id, ph, new_ptr16)

            actions.append({
                "map": f"0x{map_id:02X}",
                "phase": ph,
                "label": label,
                "status": "reverted" if revert else "staged",
                "old_ptr": f"${ptr16:04X}",
                "new_ptr": f"${new_ptr16:04X}",
                "new_pc": f"0x{new_pc:06X}",
                "entries": [(x, y, f"0x{s:02X}") for x, y, s in new_entries],
            })

    return {
        "backend": "legacy_bank09",
        "sprite_id": f"0x{SPR_GLACIA_WITCHES:02X}",
        "slack_floor": f"0x{SLACK_MIN_PC:06X}",
        "slack_cursor_after": f"0x{alloc_cursor:06X}",
        "slack_remaining_bytes": alloc_cursor - SLACK_MIN_PC,
        "actions": actions,
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rom", required=True, type=Path, help="Input ROM path")
    parser.add_argument("--output", type=Path, help="Optional output ROM path (default: in-place if --write)")
    parser.add_argument("--z3ed", type=Path, help="Path to z3ed binary for OOSOW192 native ROMs")
    parser.add_argument("--write", action="store_true", help="Write changes (dry-run audit if omitted)")
    parser.add_argument("--revert", action="store_true", help="Strip $2E placements from target maps")
    parser.add_argument("--format", choices=("text", "json"), default="json")
    args = parser.parse_args(argv)

    target = args.output or args.rom
    if args.write:
        blocked = is_protected_write_target(target)
        if blocked:
            raise SystemExit(f"ERROR: {blocked}")

    orig = args.rom.read_bytes()
    if is_native_overworld_rom(orig):
        z3ed_bin = resolve_z3ed(args.z3ed)
        with tempfile.TemporaryDirectory(prefix="lw_twinrova_stage_") as tmpdir:
            work_rom = Path(tmpdir) / "work.sfc"
            work_rom.write_bytes(orig)
            os.chmod(work_rom, 0o644)
            report = apply_placements_native(work_rom, z3ed_bin=z3ed_bin, revert=args.revert)
            out_bytes = work_rom.read_bytes()
    else:
        buf = bytearray(orig)
        report = apply_placements(buf, revert=args.revert)
        out_bytes = bytes(buf)

    report["mode"] = "write" if args.write else "dry_run"
    report["input_rom"] = str(args.rom)
    report["input_sha256"] = sha256_bytes(orig)
    report["output_sha256"] = sha256_bytes(out_bytes)

    if args.write:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(out_bytes)
        os.chmod(target, 0o644)
        report["written_rom"] = str(target)

    if args.format == "json":
        print(json.dumps(report, indent=2))
    else:
        for act in report["actions"]:
            print(act)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

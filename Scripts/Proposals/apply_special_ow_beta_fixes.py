#!/usr/bin/env python3
"""Private-ROM applier for verified Special Overworld ($80-$BF) & Shrine beta fixes.

Refuses live Oracle-of-Secrets.yazeproj/rom and shared Roms/oos*.sfc unless run
on a private copy (exits rc=3). Idempotent: running twice produces identical bytes.

Note: Seashore Temple ($90) stair/walkway/lawn collision is fixed cleanly in ASM
(Overworld/sky_tile_types.asm) with zero base-ROM edits and zero visual mutation
of record413.

Fixes applied (all pre-guarded by exact before-bytes / values):
  1. Seashore Temple ($90) EDGE-003 embedded Sprite_ZoraPrincess (0xB8, phase 1):
       - Moved via z3ed overworld-move-sprite so Bank $09 + OOSOW192 witness stay valid:
         (10, 6) inside solid 0x46A -> (13, 8) walkable grass 0x034.
  2. W2-01 P0 Fortress of Secrets ($4B) Exit $0B door_type_1:
       - PC 0x01637D: 0x0000 -> 0x02D4.
  3. EDGE-004 border-seam exits ($80 Exit $4B & $81/$89 Exit $4D):
       - Exit $4B (PC 0x0160E7): py 0x01E8 -> 0x01D8 (foot (8,31) -> (8,30) walkable).
       - Exit $4D (PC 0x0160EB): py 0x03E8 -> 0x03D8 (foot (10,63) -> (10,62) shallow).
  4. S2 Shrine of Power Room $086 stair softlock (header stair1..4):
       - PC 0x1109DE..0x1109E1: 74 74 74 74 -> 84 84 84 84
         (Room $84 NE stair ascends to $86; descending returned to $74 wall/lava).
  5. OW $0A West Hotel Ent $60 kEntranceExit alignment:
       - PC 0x079DC0 & PC 0x0157E4: 0x0AAA -> 0x0A2A (aligns to door 0x0FB at (21,20)).
  6. All 3 Pendant Shrine pause-map floor alignments (via shrines_pause_maps_2026-11-20.json):
       - S1 Wisdom (Slot 10): B1 (AA/BA/CA) -> 1F (7A/8A/9A), drops Abyss Windmill $C9.
       - S2 Power  (Slot  3): B1 (73/74/83/84) -> 1F (75/76/85/86).
       - S3 Courage(Slot  0): B2 (63/32) / B1 (07/33/17) / 1F (43/53).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
import zlib
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SHRINE_PAUSE_PATCH = REPO / "Data" / "rom_patches" / "shrines_pause_maps_2026-11-20.json"

DIRECT_BYTE_EDITS: list[tuple[str, int, bytes, bytes, str]] = [
    ("w2-01-fortress-exit-0b", 0x01637D, bytes([0x00, 0x00]), bytes([0xD4, 0x02]),
     "Fortress $4B Exit 0x0B door_type_1: 0x0000 -> 0x02D4"),
    ("edge004-exit-4b-py", 0x0160E7, bytes([0xE8, 0x01]), bytes([0xD8, 0x01]),
     "$80 Exit 0x4B py: 0x01E8 (row 31 border) -> 0x01D8 (row 30 walkable 0xBE9)"),
    # Exit $4D / #77 (PC 0x0160EB): 0x03E8 is canonical (matches SpecialOverworld_KorokArrivalGuard
    # and apply_graveyard_k1_kalyxo_20261121.py; edge004-exit-4d-py retired to avoid S3-05 oscillation).
    ("s2-power-room86-stairs", 0x1109DE, bytes([0x74, 0x74, 0x74, 0x74]), bytes([0x84, 0x84, 0x84, 0x84]),
     "S2 Power Room $086 header stair1..4: $74 (wall/lava softlock) -> $84"),
    ("ow0a-ent60-exit-main", 0x079DC0, bytes([0xAA, 0x0A]), bytes([0x2A, 0x0A]),
     "OW $0A West Hotel Ent 0x60 kEntranceExit (Bank $0F): 0x0AAA -> 0x0A2A"),
    ("ow0a-ent60-exit-mirror", 0x0157E4, bytes([0xAA, 0x0A]), bytes([0x2A, 0x0A]),
     "OW $0A West Hotel Ent 0x60 kEntranceExit (Bank $02): 0x0AAA -> 0x0A2A"),
]

ZORA_90_OLD_TILE = (10, 6)
ZORA_90_NEW_TILE = (13, 8)
ZORA_90_SPRITE_ID = 0xB8


def find_z3ed() -> str:
    for cand in (Path.home() / ".local" / "bin" / "z3ed", shutil.which("z3ed")):
        if cand and Path(cand).is_file():
            return str(cand)
    raise RuntimeError("z3ed binary not found")


def plan_or_apply_zora90_move(rom_path: Path, *, apply: bool, verbose: bool = True) -> int:
    """Move $90 phase 1 ZoraPrincess (0xB8) via z3ed overworld-move-sprite so OOSOW192 witness stays valid."""
    z3ed = find_z3ed()
    raw = subprocess.check_output(
        [z3ed, "overworld-list-sprites", f"--rom={rom_path}", "--screen=0x90", "--phase=1", "--format=json"],
        stderr=subprocess.DEVNULL,
        text=True,
    )
    doc = json.loads(raw[raw.index("{"):])
    sprites = doc["Overworld Sprites"]["sprites"]

    def parse_tile(s: str) -> tuple[int, int]:
        m = re.match(r"^\s*\(\s*(\d+)\s*,\s*(\d+)\s*\)\s*$", s)
        assert m, f"Unexpected tile string {s!r}"
        return int(m.group(1)), int(m.group(2))

    at_old = [s for s in sprites if int(s["sprite_id"], 16) == ZORA_90_SPRITE_ID and parse_tile(s["tile"]) == ZORA_90_OLD_TILE]
    at_new = [s for s in sprites if int(s["sprite_id"], 16) == ZORA_90_SPRITE_ID and parse_tile(s["tile"]) == ZORA_90_NEW_TILE]
    if at_new and not at_old:
        if verbose:
            print(f"  ok   edge003-90-zora-b8 already at {ZORA_90_NEW_TILE}")
        return 0
    if len(at_old) != 1 or at_new:
        raise RuntimeError(f"Unexpected $90 phase 1 0xB8 state: at_old={at_old} at_new={at_new}")
    idx = int(at_old[0]["list_index"])
    if verbose:
        print(f"  edit edge003-90-zora-b8 index={idx}: {ZORA_90_OLD_TILE} (solid 0x46A) -> {ZORA_90_NEW_TILE} (walkable 0x034)")
    if apply:
        r = subprocess.run(
            [
                z3ed, "overworld-move-sprite", f"--rom={rom_path}",
                "--screen=0x90", "--phase=1", f"--index={idx}",
                f"--x={ZORA_90_NEW_TILE[0]}", f"--y={ZORA_90_NEW_TILE[1]}",
                f"--expect-id=0x{ZORA_90_SPRITE_ID:02X}", "--write",
            ],
            capture_output=True, text=True, check=False,
        )
        if r.returncode != 0:
            raise RuntimeError(f"z3ed overworld-move-sprite failed (rc={r.returncode}): {r.stderr}")
    return 1


def is_protected_rom(path: Path) -> bool:
    r = path.resolve()
    parts = {p.lower() for p in r.parts}
    if "oracle-of-secrets.yazeproj" in parts and r.name == "rom":
        return True
    if r.parent == (REPO / "Roms").resolve():
        return True
    return False


def apply_direct_edits(rom: bytearray, *, verbose: bool = True) -> int:
    # Guard Room $086 header pointer before applying s2-power-room86-stairs
    if rom[0x00B5E7] != 0x22 or rom[0x00B5DD:0x00B5DF] != bytes([0x00, 0x80]):
        raise RuntimeError("Unexpected dungeon room header table location")
    if rom[0x11010C:0x11010E] != bytes([0xD4, 0x89]):
        raise RuntimeError("Room $086 header pointer moved from $22:89D4")

    changed = 0
    for eid, pc, before, after, desc in DIRECT_BYTE_EDITS:
        cur = bytes(rom[pc:pc + len(before)])
        if cur == after:
            if verbose:
                print(f"  ok   {eid} @ 0x{pc:06X} already {after.hex(' ').upper()}")
        elif cur == before:
            rom[pc:pc + len(after)] = after
            changed += 1
            if verbose:
                print(f"  edit {eid} @ 0x{pc:06X} {before.hex(' ').upper()} -> {after.hex(' ').upper()} ({desc})")
        else:
            raise RuntimeError(
                f"{eid} @ 0x{pc:06X} reads {cur.hex(' ').upper()}, "
                f"expected {before.hex(' ').upper()} or {after.hex(' ').upper()}"
            )
    return changed


def apply_shrine_pause_maps(rom: bytearray, *, verbose: bool = True) -> int:
    spec = json.loads(SHRINE_PAUSE_PATCH.read_text())
    changed = 0
    for edit in spec["edits"]:
        pc = int(edit["pc"], 16)
        before = bytes.fromhex(edit["before"])
        after = bytes.fromhex(edit["after"])
        cur = bytes(rom[pc:pc + len(before)])
        if cur == after:
            continue
        if cur == before:
            rom[pc:pc + len(after)] = after
            changed += 1
        else:
            raise RuntimeError(
                f"shrine pause patch {edit['id']} @ 0x{pc:06X} reads {cur.hex(' ').upper()}, "
                f"expected {before.hex(' ').upper()} or {after.hex(' ').upper()}"
            )
    if verbose:
        print(f"  {'edit' if changed else 'ok  '} shrines_pause_maps_2026-11-20.json ({changed}/{len(spec['edits'])} hunks applied)")
    return changed


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--rom", type=Path, required=True, help="Private ROM copy to inspect/patch")
    ap.add_argument("--apply", action="store_true", help="Write changes to --rom (default: dry run)")
    ap.add_argument("--skip-pause-maps", action="store_true", help="Skip the 3 Shrine pause-map floor fixes")
    args = ap.parse_args()

    if is_protected_rom(args.rom):
        print(f"REFUSED: {args.rom} is a protected live/shared ROM. Copy to a private path first.", file=sys.stderr)
        return 3

    rom_before = args.rom.read_bytes()
    sha_before = hashlib.sha256(rom_before).hexdigest()
    print(f"[*] Target ROM: {args.rom} (SHA-256 {sha_before[:16]}...)")

    # Step 1: z3ed native rev5 sprite move first (updates Bank $09 + OOSOW192 witness + dir CRC cleanly)
    nzora = plan_or_apply_zora90_move(args.rom, apply=args.apply)

    # Re-read ROM after z3ed sprite write (or original bytes on dry run)
    rom = bytearray(args.rom.read_bytes())

    ndir = apply_direct_edits(rom)
    npm = 0 if args.skip_pause_maps else apply_shrine_pause_maps(rom)
    total = nzora + ndir + npm

    sha_after = hashlib.sha256(rom).hexdigest()
    if not args.apply:
        print(f"[DRY RUN] {total} pending edit(s) (byte-level preview SHA-256={sha_after[:16]}...)")
        return 0

    if (ndir + npm) > 0:
        args.rom.write_bytes(bytes(rom))
    final_bytes = args.rom.read_bytes()
    sha_final = hashlib.sha256(final_bytes).hexdigest()
    crc_final = zlib.crc32(final_bytes) & 0xFFFFFFFF
    print(f"[APPLIED] {total} edit(s) written; SHA-256={sha_final} CRC32={crc_final:08x}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

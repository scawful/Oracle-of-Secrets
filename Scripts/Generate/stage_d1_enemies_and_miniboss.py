#!/usr/bin/env python3
"""Deterministic, dry-run-by-default ROM stager for D1 Mushroom Grotto enemies & miniboss:
  - Room 0x003B (SE miniboss chamber): replace relocated Vampire Bat ($11 sub 2 at 24,23)
    with Giant Helmet ChuChu Miniboss ($05 sub 1 at 24,23), preserving all other 0x003B
    original enemies (FireBlade $7E, Red/Blue Bari $23/$24, Beamos $61, $80, $D1, $A4).
  - D1 Puffshroom rooms (spr=43, Slot 2 = Sheet 0xB0 via helmet_chuchu.asm):
    add Helmet ChuChus ($05 sub 0) alongside Puffstools ($B1) in 0x004A, 0x003A, and 0x002B.

Dry-run by default. Pass `--apply --output <out.sfc>` to write an isolated ROM.
Refuses writes to .yazeproj, Roms/, DevBuilds/, or the main checkout.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import struct
import sys
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
PROPOSALS_DIR = ROOT / "Scripts/Proposals"
if str(PROPOSALS_DIR) not in sys.path:
    sys.path.insert(0, str(PROPOSALS_DIR))

import stage_dungeon_overhaul_20261123 as p2  # noqa: E402

MAIN_CHECKOUT_ROOT = Path("/Users/scawful/src/hobby/oracle-of-secrets").resolve()

# Helmet ChuChu ($05 sub 0) additions for D1 Puffshroom rooms (spr=43 -> Slot 2 0xB0)
D1_HELMET_CHUCHU_ADDS: dict[int, list[tuple[int, int, int, int]]] = {
    # room_id: [(sid, x, y, sub), ...]
    0x004A: [(0x05, 10, 14, 0)],          # Foyer alongside Puffstools
    0x003A: [(0x05, 11, 16, 0), (0x05, 20, 16, 0)],  # Central hub alongside Puffstools
    0x002B: [(0x05, 14, 15, 0)],          # East wing alongside Puffstools & Baris
}


def check_protected_write_path(target: Path) -> None:
    resolved = target.expanduser().resolve()
    parts_lower = [part.lower() for part in resolved.parts]
    if any(part.endswith(".yazeproj") for part in parts_lower):
        raise PermissionError(f"Refusing write inside protected .yazeproj path: {resolved}")
    if "roms" in parts_lower or "devbuilds" in parts_lower:
        raise PermissionError(f"Refusing write inside protected Roms/ or DevBuilds/ path: {resolved}")
    try:
        resolved.relative_to(MAIN_CHECKOUT_ROOT)
    except ValueError:
        return
    raise PermissionError(f"Refusing write inside main checkout: {resolved}")


def _read_room_sprites(buf: bytearray, rid: int) -> tuple[int, list[tuple[int, int, int, int, int]]]:
    ptr16 = struct.unpack_from("<H", buf, p2.SPRITE_PTR_TABLE_PC + rid * 2)[0]
    pc = p2.snes_to_pc(0x090000 | ptr16)
    sort_byte = buf[pc]
    out: list[tuple[int, int, int, int, int]] = []
    i = pc + 1
    while buf[i] != 0xFF:
        b0, b1, sid = buf[i], buf[i + 1], buf[i + 2]
        layer = (b0 >> 7) & 1
        y = b0 & 0x1F
        x = b1 & 0x1F
        sub = (((b0 >> 5) & 0x03) << 2) | ((b1 >> 5) & 0x03)
        out.append((sid, x, y, sub, layer))
        i += 3
    return sort_byte, out


def stage_d1_enemies_and_miniboss(buf: bytearray) -> dict[str, Any]:
    """Apply D1 Giant Helmet ChuChu (0x003B) and regular Helmet ChuChu additions in-memory."""
    alloc09 = p2.Bank09SpriteAllocator(buf)
    report: dict[str, Any] = {}

    # 1. Room 0x003B: replace Vampire Bat ($11 sub 2 at 24,23) with Giant Helmet ChuChu ($05 sub 1)
    sort3b, cur3b = _read_room_sprites(buf, 0x003B)
    new3b_tuples: list[tuple[int, int, int, int, int]] = []
    replaced = False
    for sid, x, y, sub, layer in cur3b:
        if sid == 0x11 and sub == 2:
            new3b_tuples.append((0x05, x, y, 1, layer))
            replaced = True
        else:
            new3b_tuples.append((sid, x, y, sub, layer))
    if not replaced and not any(s == 0x05 and sub == 1 for s, _, _, sub, _ in new3b_tuples):
        new3b_tuples.append((0x05, 24, 23, 1, 0))
    new3b_recs = [p2._sp(sid, x, y, sub=sub, layer=layer) for sid, x, y, sub, layer in new3b_tuples]
    report["room_003B"] = {
        "replaced_vampire_bat": replaced,
        "count": len(new3b_recs),
        "write": alloc09.write_room_sprites(0x003B, sort3b, new3b_recs),
    }

    # 2. D1 Puffshroom rooms (spr=43): append Helmet ChuChus ($05 sub 0) idempotently
    for rid, adds in D1_HELMET_CHUCHU_ADDS.items():
        sort_b, cur = _read_room_sprites(buf, rid)
        merged = list(cur)
        added = 0
        for sid, x, y, sub in adds:
            if not any(c[0] == sid and c[1] == x and c[2] == y and c[3] == sub for c in merged):
                merged.append((sid, x, y, sub, 0))
                added += 1
        recs = [p2._sp(s, x, y, sub=sub, layer=layer) for s, x, y, sub, layer in merged]
        report[f"room_{rid:04X}"] = {
            "added_helmet_chuchus": added,
            "count": len(recs),
            "write": alloc09.write_room_sprites(rid, sort_b, recs),
        }

    return report


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument(
        "--source",
        type=Path,
        default=Path("/Users/scawful/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/rom"),
        help="Input base/combined ROM path (read-only)",
    )
    ap.add_argument("--apply", action="store_true", help="Write staged ROM to --output")
    ap.add_argument("--output", type=Path, help="Isolated output ROM path (required with --apply)")
    args = ap.parse_args()

    src = args.source.expanduser().resolve()
    raw = src.read_bytes()
    buf = bytearray(raw)
    result = {
        "source": str(src),
        "source_sha256": hashlib.sha256(raw).hexdigest(),
        "applied": bool(args.apply),
        "edits": stage_d1_enemies_and_miniboss(buf),
    }
    if args.apply:
        if not args.output:
            raise SystemExit("--output is required with --apply")
        out = args.output.expanduser().resolve()
        check_protected_write_path(out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(buf)
        result["output"] = str(out)
        result["output_sha256"] = hashlib.sha256(buf).hexdigest()
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Guarded, idempotent stager for Room $011A (OW $0E Graveyard Church) palette & layout fix.

Decoupled from Wave 6 Hall of Secrets ($0012/$0022/$0129) and Gate-3 Option A/B
wall kit binaries (extracted from post-b1/w6-hos-timber-walls-20261122 @ bb0ce85c):
  - Room $011A (OW $0E Graveyard Church via Ent $5D / Exit #05):
    - Fixes pal_set=$16 (pink ranch palette) -> pal_set=$02 (cathedral sandstone & oak).
    - Preserves blockset=$03 (existing dungeon blockset; zero Gate-3 wall kit dependency).
    - Converts split layout=1 (b1=0x04) to self-contained SE chapel layout=7 (b1=0x1C)
      at $A7:F580 (PC 0x13F580), dropping unused NE floor blocks [20..23], closing the
      vertical wall between 0x100 and 0x101, painting exterior void (0x0C0) over unused
      NW/SW/NE margins, closing East/South chapel walls, and preserving South exit
      doors [(0x81, 0x00), (0x81, 0x12)] -> Exit #05.

Strict write guard: exits with rc=3 if --apply or --output targets any protected
path (main checkout, .yazeproj, Roms/, DevBuilds/, /Applications/, etc.).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import struct
import sys
from pathlib import Path

ROM_SIZE = 0x400000
MAIN_CHECKOUT_ROOT = Path("/Users/scawful/src/hobby/oracle-of-secrets").resolve()

ROOM_HDR_PTR_TBL_PC = ((0x22 & 0x7F) << 15) | 0x0000   # $22:8000 (0x110000)
ROOM_HDR_BANK = 0x22
ROOM_OBJ_PTR_TBL_PC = ((0x1F & 0x7F) << 15) | 0x0000   # $1F:8000 (0x0F8000)

RM11A_OBJ_SNES = 0xA7F580
RM11A_OBJ_PC = ((0xA7 & 0x7F) << 15) | (0xF580 & 0x7FFF)

ENT_5D_PC_IDX = 0x5D
ZSCREAM_ROOM_PC = ((0x0F & 0x7F) << 15) | (0x8000 & 0x7FFF)
ZSCREAM_EXIT_PC = ((0x0F & 0x7F) << 15) | (0x9B00 & 0x7FFF)
EXIT_ROOM_PC = ((0x02 & 0x7F) << 15) | (0xDD8A & 0x7FFF)


class StagingInvariantError(RuntimeError):
    """Raised when pre-staging or post-staging invariants fail."""


def snes_to_pc(addr: int) -> int:
    return ((addr >> 16) & 0x7F) * 0x8000 + (addr & 0x7FFF)


def _u16(buf: bytes | bytearray, off: int) -> int:
    return struct.unpack_from("<H", buf, off)[0]


def _u24(buf: bytes | bytearray, off: int) -> int:
    return int.from_bytes(buf[off : off + 3], "little")


def check_protected_write_path(target: Path) -> None:
    """Exit with code 3 when targeting any protected workspace, project, or live ROM path."""
    resolved = target.expanduser().resolve()
    raw_str = str(resolved)
    home = Path.home().resolve()
    forbidden_prefixes = (
        MAIN_CHECKOUT_ROOT,
        Path("/Applications").resolve(),
        home / ".yaze",
        home / ".local/bin",
    )
    for prefix in forbidden_prefixes:
        if resolved == prefix or prefix in resolved.parents:
            print(f"REFUSING protected write target (rc=3): {resolved}", file=sys.stderr)
            raise SystemExit(3)
    parts_lower = {p.lower() for p in resolved.parts}
    if any(p.endswith(".yazeproj") for p in parts_lower) or "roms" in parts_lower or "devbuilds" in parts_lower:
        print(f"REFUSING protected project/ROM dir (rc=3): {resolved}", file=sys.stderr)
        raise SystemExit(3)
    if "/Users/scawful/Zelda/Projects" in raw_str:
        print(f"REFUSING live Zelda project tree (rc=3): {resolved}", file=sys.stderr)
        raise SystemExit(3)


def enc_sub1(oid: int, x: int, y: int, size: int = 0) -> bytes:
    return bytes([((x & 0x3F) << 2) | ((size >> 2) & 0x03), ((y & 0x3F) << 2) | (size & 0x03), oid & 0xFF])


def encode_room_stream(
    b0: int,
    b1: int,
    layer0: list[bytes],
    layer1: list[bytes] | None = None,
    layer2: list[bytes] | None = None,
    doors: list[tuple[int, int]] | None = None,
) -> bytes:
    out = bytearray([b0 & 0xFF, b1 & 0xFF])
    out.extend(b"".join(layer0))
    out.extend(b"\xFF\xFF")
    out.extend(b"".join(layer1 or []))
    out.extend(b"\xFF\xFF")
    out.extend(b"".join(layer2 or []))
    if doors:
        out.extend(b"\xF0\xFF")
        for d0, d1 in doors:
            out.extend(bytes([d0 & 0xFF, d1 & 0xFF]))
    out.extend(b"\xFF\xFF")
    return bytes(out)


def parse_room_stream(buf: bytes, room_id: int) -> tuple[int, int, int, int, list[list[bytes]], list[tuple[int, int]]]:
    snes_p = _u24(buf, ROOM_OBJ_PTR_TBL_PC + room_id * 3)
    pc = snes_to_pc(snes_p)
    b0, b1 = buf[pc], buf[pc + 1]
    i = pc + 2
    layers: list[list[bytes]] = [[], [], []]
    doors: list[tuple[int, int]] = []
    cur = 0
    while cur < 3:
        x0, x1 = buf[i], buf[i + 1]
        if x0 == 0xFF and x1 == 0xFF:
            cur += 1
            i += 2
        elif x0 == 0xF0 and x1 == 0xFF:
            i += 2
            while not (buf[i] == 0xFF and buf[i + 1] == 0xFF):
                doors.append((buf[i], buf[i + 1]))
                i += 2
            i += 2
            cur = 3
            break
        else:
            layers[cur].append(bytes(buf[i : i + 3]))
            i += 3
    return pc, i - pc, b0, b1, layers, doors


def read_room_hdr(buf: bytes, room_id: int) -> tuple[int, bytearray]:
    w = _u16(buf, ROOM_HDR_PTR_TBL_PC + room_id * 2)
    pc = snes_to_pc((ROOM_HDR_BANK << 16) | w)
    return pc, bytearray(buf[pc : pc + 14])


def validate_preconditions(raw: bytes) -> dict:
    if len(raw) != ROM_SIZE:
        raise StagingInvariantError(f"Expected 4 MiB ROM, got 0x{len(raw):X}")

    ent5d_rm = _u16(raw, ZSCREAM_ROOM_PC + ENT_5D_PC_IDX * 2)
    ent5d_ex = raw[ZSCREAM_EXIT_PC + ENT_5D_PC_IDX]
    exit05_rm = _u16(raw, EXIT_ROOM_PC + 0x05 * 2)
    if ent5d_rm != 0x011A:
        raise StagingInvariantError(f"Unexpected Ent5D target: 0x{ent5d_rm:03X}")
    if exit05_rm != 0x011A:
        raise StagingInvariantError(f"Unexpected Exit05 target: 0x{exit05_rm:03X}")

    pc11a, hdr11a = read_room_hdr(raw, 0x11A)
    if hdr11a[2] != 0x03:
        raise StagingInvariantError(f"Expected blockset $03 on Rm $011A, got 0x{hdr11a[2]:02X}")

    st_pc11a, st_len11a, b0_11a, b1_11a, l11a, d11a = parse_room_stream(raw, 0x11A)

    a7_11a = raw[RM11A_OBJ_PC : RM11A_OBJ_PC + 200]
    if any(b not in (0x00, 0xFF) for b in a7_11a):
        cur_11a_ptr = _u24(raw, ROOM_OBJ_PTR_TBL_PC + 0x11A * 3)
        if cur_11a_ptr != RM11A_OBJ_SNES:
            raise StagingInvariantError(f"Bank $A7 target 0x{RM11A_OBJ_PC:06X} already occupied")

    return {
        "ent5d_ex": ent5d_ex,
        "pc11a": pc11a,
        "hdr11a": bytes(hdr11a),
        "st_pc11a": st_pc11a,
        "st_len11a": st_len11a,
        "b0_11a": b0_11a,
        "b1_11a": b1_11a,
        "l11a": l11a,
        "d11a": d11a,
    }


def apply_rm011a_church_fix(raw: bytes) -> tuple[bytes, dict]:
    pre = validate_preconditions(raw)
    out = bytearray(raw)

    hdr11a = bytearray(pre["hdr11a"])
    hdr11a[1] = 0x02  # Fix pink ranch palette ($16) -> sandstone & oak ($02)
    out[pre["pc11a"] : pre["pc11a"] + 14] = hdr11a

    if _u24(raw, ROOM_OBJ_PTR_TBL_PC + 0x11A * 3) == RM11A_OBJ_SNES and pre["b1_11a"] == 0x1C:
        rm11a_stream = raw[RM11A_OBJ_PC : RM11A_OBJ_PC + pre["st_len11a"]]
    else:
        l0_11a = []
        for idx, obj in enumerate(pre["l11a"][0]):
            if idx in (20, 21, 22, 23):
                continue
            if idx == 24:
                l0_11a.append(enc_sub1(0x061, 34, 38, 0x07))
                continue
            l0_11a.append(obj)
        for vx, vy in [
            (2, 2), (2, 18), (2, 34), (2, 46),
            (18, 2), (18, 18), (18, 34), (18, 46),
            (34, 2), (34, 18), (46, 2), (46, 18),
        ]:
            l0_11a.append(enc_sub1(0x0C0, vx, vy, 0x0F))
        l0_11a.append(enc_sub1(0x062, 58, 38, 0x06))
        l0_11a.append(enc_sub1(0x002, 42, 58, 0x05))
        rm11a_stream = encode_room_stream(
            pre["b0_11a"], 0x1C, l0_11a, pre["l11a"][1], pre["l11a"][2], pre["d11a"]
        )

    out[RM11A_OBJ_PC : RM11A_OBJ_PC + len(rm11a_stream)] = rm11a_stream
    out[ROOM_OBJ_PTR_TBL_PC + 0x11A * 3 : ROOM_OBJ_PTR_TBL_PC + 0x11A * 3 + 3] = RM11A_OBJ_SNES.to_bytes(3, "little")

    assert _u16(out, ZSCREAM_ROOM_PC + ENT_5D_PC_IDX * 2) == 0x011A
    assert out[ZSCREAM_EXIT_PC + ENT_5D_PC_IDX] == pre["ent5d_ex"]
    assert _u16(out, EXIT_ROOM_PC + 0x05 * 2) == 0x011A

    return bytes(out), {
        "rm011A_pal_before": f"0x{pre['hdr11a'][1]:02X}",
        "rm011A_pal_after": "0x02",
        "rm011A_blk": f"0x{hdr11a[2]:02X}",
        "rm011A_b1_after": "0x1C",
        "rm011A_obj_snes": f"${RM11A_OBJ_SNES:06X}",
        "rm011A_stream_len": len(rm11a_stream),
        "rm011A_stream_budget": pre["st_len11a"],
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--rom", type=Path, required=True, help="Input ROM (read-only unless --apply).")
    ap.add_argument("--output", type=Path, default=None, help="Guarded output ROM path.")
    ap.add_argument("--apply", action="store_true", help="Write staged bytes to --output (or safe --rom).")
    ap.add_argument("--dry-run", action="store_true", help="Validate & print summary without writing.")
    args = ap.parse_args(argv)

    write_requested = (args.apply or args.output is not None) and not args.dry_run
    target = args.output if args.output is not None else (args.rom if args.apply else None)
    if target is not None:
        check_protected_write_path(target)

    raw = args.rom.read_bytes()
    staged, info = apply_rm011a_church_fix(raw)
    result = {
        "input_rom": str(args.rom),
        "input_sha256": hashlib.sha256(raw).hexdigest(),
        "output_sha256": hashlib.sha256(staged).hexdigest(),
        "wrote": False,
        **info,
    }
    if write_requested and target is not None:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(staged)
        result["wrote"] = True
        result["output_rom"] = str(target)

    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

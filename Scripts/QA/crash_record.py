#!/usr/bin/env python3
"""Decode the Oracle crash record from a cartridge SRAM (.srm) file.

Core/crash_handler.asm writes a 64-byte record at SRAM $70:1E00 (file offset
0x1E00, inside the vanilla FREESRAM block $701E00-$701FFD) when a native BRK
or COP executes. Offsets here must match the CrashRecord_* constants there;
Tests/test_crash_handler.py checks both.

Exit status: 0 = valid record or no record, 1 = record present but its
checksum or version does not match, 2 = unreadable or too-short input.
"""
from __future__ import annotations

import argparse
import json
import struct
import sys
from pathlib import Path

SRAM_BASE = 0x700000
RECORD_ADDR = 0x701E00
RECORD_OFFSET = RECORD_ADDR - SRAM_BASE
RECORD_SIZE = 0x40
MAGIC = b"OOCR"
VERSION = 1
CAUSES = {1: "BRK", 2: "COP"}

# name: (offset, size) inside the record; size 1/2 = little-endian unsigned.
FIELDS = {
    "magic": (0x00, 4),
    "version": (0x04, 1),
    "cause": (0x05, 1),
    "count": (0x06, 2),
    "a": (0x08, 2),
    "x": (0x0A, 2),
    "y": (0x0C, 2),
    "sp": (0x0E, 2),
    "d": (0x10, 2),
    "dbr": (0x12, 1),
    "p": (0x13, 1),
    "pc": (0x14, 2),
    "pb": (0x16, 1),
    "module": (0x17, 1),
    "submodule": (0x18, 1),
    "indoor": (0x19, 1),
    "room": (0x1A, 2),
    "area": (0x1C, 1),
    "frame": (0x1D, 1),
    "stack": (0x1E, 16),
    "reserved": (0x2E, 16),
    "checksum": (0x3E, 2),
}


def checksum(record: bytes) -> int:
    """16-bit sum of the 31 little-endian words before the checksum."""
    return sum(struct.unpack_from("<31H", record, 0)) & 0xFFFF


def _field(record: bytes, name: str):
    offset, size = FIELDS[name]
    raw = record[offset:offset + size]
    if size == 1:
        return raw[0]
    if size == 2:
        return struct.unpack("<H", raw)[0]
    return raw


def decode(sram: bytes) -> dict:
    """Return a JSON-ready dict; status is 'none', 'valid' or 'corrupt'."""
    if len(sram) < RECORD_OFFSET + RECORD_SIZE:
        raise ValueError(
            f"SRAM is {len(sram)} bytes; the crash record needs "
            f"{RECORD_OFFSET + RECORD_SIZE} (record at file offset 0x{RECORD_OFFSET:X})")
    record = bytes(sram[RECORD_OFFSET:RECORD_OFFSET + RECORD_SIZE])
    if record[:4] != MAGIC:
        return {"status": "none", "address": f"${RECORD_ADDR:06X}"}
    stored = _field(record, "checksum")
    computed = checksum(record)
    version = _field(record, "version")
    problems = []
    if version != VERSION:
        problems.append(f"version {version} (decoder knows {VERSION})")
    if stored != computed:
        problems.append(f"checksum stored ${stored:04X} != computed ${computed:04X}")
    cause = _field(record, "cause")
    pb, pc = _field(record, "pb"), _field(record, "pc")
    result = {
        "status": "corrupt" if problems else "valid",
        "problems": problems,
        "address": f"${RECORD_ADDR:06X}",
        "version": version,
        "cause": CAUSES.get(cause, f"unknown({cause})"),
        "count": _field(record, "count"),
        # The CPU pushes the address after the 2-byte BRK/COP instruction.
        "return_address": f"${pb:02X}:{pc:04X}",
        "crash_address": f"${pb:02X}:{(pc - 2) & 0xFFFF:04X}",
        "registers": {name: f"${_field(record, name):04X}" for name in ("a", "x", "y", "sp", "d")},
        "dbr": f"${_field(record, 'dbr'):02X}",
        "p": f"${_field(record, 'p'):02X}",
        "module": f"${_field(record, 'module'):02X}",
        "submodule": f"${_field(record, 'submodule'):02X}",
        "indoor": _field(record, "indoor"),
        "room": f"${_field(record, 'room'):04X}",
        "area": f"${_field(record, 'area'):02X}",
        "frame": _field(record, "frame"),
        "stack": _field(record, "stack").hex(" "),
        "checksum": f"${stored:04X}",
        "raw": record.hex(),
    }
    return result


def render(result: dict) -> str:
    if result["status"] == "none":
        return f"no crash record (no OOCR magic at {result['address']})"
    regs = result["registers"]
    lines = [
        f"crash record {result['status']} at {result['address']}"
        + (f": {'; '.join(result['problems'])}" if result["problems"] else ""),
        f"  {result['cause']} at {result['crash_address']} (return {result['return_address']}),"
        f" count {result['count']}",
        f"  A={regs['a']} X={regs['x']} Y={regs['y']} SP={regs['sp']} D={regs['d']}"
        f" DBR={result['dbr']} P={result['p']}",
        f"  module {result['module']}/{result['submodule']} indoor={result['indoor']}"
        f" room {result['room']} area {result['area']} frame {result['frame']}",
        f"  stack[SP+5..] {result['stack']}",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("srm", type=Path, help="cartridge SRAM file (.srm, 8 KiB)")
    ap.add_argument("--json", action="store_true", help="print JSON")
    args = ap.parse_args(argv)
    try:
        result = decode(args.srm.read_bytes())
    except (OSError, ValueError) as error:
        print(f"crash_record: {error}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2) if args.json else render(result))
    return 1 if result["status"] == "corrupt" else 0


if __name__ == "__main__":
    sys.exit(main())

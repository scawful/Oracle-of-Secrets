#!/usr/bin/env python3
"""Stage Layer A Eon Abyss indoor GBC enemy rosters & conflict-free spritesets.

Upgrades broken/vanilla ALTTP indoor combat rooms across Eon Abyss caves,
houses, and Fortress of Secrets while preserving all NPCs, bosses, mechanical
traps/fixtures, Key Drops, Overlords, and shared Light World rooms (fixing only
broken spriteset `0x2A -> 0x28` on shared shop `0x11E`).

Allocates unused dungeon spritesets `0x35..0x38` (eff `0x75..0x78` at
`$00:DB57`) and rewrites unshared Bank `$09` sprite streams strictly in-place
with exact byte parity.

Default mode is `--dry-run`. Writing requires `--write --output <path>`, and
strictly refuses main checkout, `master`, `Roms/`, `DevBuilds/`, live
`.yazeproj`, or Codex scratch directories.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import struct
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
TOOLS_DIR = REPO_ROOT / "Scripts" / "Tools"
BUILD_DIR = REPO_ROOT / "Scripts" / "Build"
for p in (TOOLS_DIR, BUILD_DIR):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import scene_intent_common as sic  # noqa: E402

SPRITE_BLOCKSET_PC = 0x005B57
ROOMS_SPRITE_PTR_PC = 0x04D2B2
BANK09_PC_BASE = 0x048000
SPR_SHEET_OFFSET = 0x73

ABYSS_INDOOR_ROOMS = (
    0x000, 0x002, 0x004, 0x005, 0x00C, 0x00D, 0x00F, 0x010, 0x013, 0x014, 0x015,
    0x01C, 0x01D, 0x023, 0x024, 0x02D, 0x03D, 0x04C, 0x04D, 0x05C, 0x05D, 0x06B,
    0x06C, 0x06D, 0x07B, 0x07C, 0x07D, 0x08B, 0x08C, 0x08D, 0x09B, 0x09C, 0x09D,
    0x0C9, 0x0D0, 0x0D1, 0x0D2, 0x0F4, 0x0F5, 0x0F6, 0x100, 0x102, 0x107, 0x10E,
    0x110, 0x112, 0x114, 0x116, 0x117, 0x11C, 0x11E, 0x122, 0x123, 0x124, 0x125,
)

SHARED_LW_ROOMS = (0x102, 0x107, 0x10E, 0x114, 0x11E, 0x122, 0x124)

# Unused dungeon spritesets 0x35..0x38 (eff 0x75..0x78) -> raw bytes (global - 0x73).
SPRITESET_PATCHES: dict[int, dict[str, Any]] = {
    0x35: {
        "eff": 0x75,
        "global_sheets": (0xB0, 0x82, 0x98, 0xC5),
        "raw_bytes": bytes((0xB0 - 0x73, 0x82 - 0x73, 0x98 - 0x73, 0xC5 - 0x73)),
        "note": "Booki/HelmetChuchu + PolsVoice + GBC Wizzrobe + WizzrobeBeam/Switch",
    },
    0x36: {
        "eff": 0x76,
        "global_sheets": (0xB0, 0x82, 0x8F, 0x00),
        "raw_bytes": bytes((0xB0 - 0x73, 0x82 - 0x73, 0x8F - 0x73, 0x00)),
        "note": "Booki/HelmetChuchu + PolsVoice + GBC Keese/Rope",
    },
    0x37: {
        "eff": 0x77,
        "global_sheets": (0xB0, 0x82, 0x8B, 0xAB),
        "raw_bytes": bytes((0xB0 - 0x73, 0x82 - 0x73, 0x8B - 0x73, 0xAB - 0x73)),
        "note": "HelmetChuchu + PolsVoice + Octorok + Goriya",
    },
    0x38: {
        "eff": 0x78,
        "global_sheets": (0x81, 0x82, 0x8B, 0xC3),
        "raw_bytes": bytes((0x81 - 0x73, 0x82 - 0x73, 0x8B - 0x73, 0xC3 - 0x73)),
        "note": "Shopkeeper + PolsVoice + Octorok + Puffstool/Shopkeeper",
    },
}

# Room patches: exact before/after spritesets and unshared Bank $09 in-place streams.
ROOM_PATCHES: dict[int, dict[str, Any]] = {
    0x03D: {
        "name": "FOS Fire/Soldier Trap Room",
        "before_ss": 0x24,
        "after_ss": 0x35,
        "before_stream": bytes.fromhex(
            "00 080a41 080542 100543 0e0c43 11169b 11199b 11099b 14069b 161b41 161442 ff"
        ),
        "after_stream": bytes.fromhex(
            "00 080aa4 080505 1005a4 0e0c05 11169b 11199b 11099b 14069b 161ba4 161405 ff"
        ),
        "summary": "Keep 4x Wizzrobe (0x9B); replace 6x broken Soldiers with 3x PolsVoice + 3x HelmetChuchu",
    },
    0x0D0: {
        "name": "Eon Abyss Cave West",
        "before_ss": 0x01,
        "after_ss": 0x36,
        "before_stream": bytes.fromhex(
            "00 1707ad 0c176a 060a6e 12166f 17146e 171a6e 060644 ff"
        ),
        "after_stream": bytes.fromhex(
            "00 1707ad 0c17cc 060a6e 12166f 1714a4 171a05 060605 ff"
        ),
        "summary": "Keep 0xAD + Keese + Rope; replace knights/extra Ropes with Booki + PolsVoice + 2x HelmetChuchu",
    },
    0x0D1: {
        "name": "Eon Abyss Cave Center",
        "before_ss": 0x1D,
        "after_ss": 0x1D,
        "before_stream": bytes.fromhex(
            "00 1b077d 0b054e 0b0a4e 0a1523 151723 051a20 ff"
        ),
        "after_stream": bytes.fromhex(
            "00 1b077d 0b054e 0b2ab4 0a1523 151723 051a20 ff"
        ),
        "summary": "Keep BigSpike + RedBari + Sluggula + 1x Popo (Zol); replace 1x Popo with NightPoe (sub=1)",
    },
    0x0D2: {
        "name": "Eon Abyss Cave East",
        "before_ss": 0x1D,
        "after_ss": 0x35,
        "before_stream": bytes.fromhex(
            "00 050520 0b0b20 051a9b 0b159b 1506a7 1a0aa7 151523 1a1a23 ff"
        ),
        "after_stream": bytes.fromhex(
            "00 0505cc 0b0b05 051a9b 0b159b 1506a4 1a0a05 1515a4 1a1acc ff"
        ),
        "summary": "Keep 2x Wizzrobe; upgrade remaining 6 enemies to 2x Booki + 2x PolsVoice + 2x HelmetChuchu",
    },
    0x0F6: {
        "name": "Eon Abyss Cave South",
        "before_ss": 0x13,
        "after_ss": 0x37,
        "before_stream": bytes.fromhex(
            "00 041018 0e0b18 1c0918 0b0324 0c1c24 ff"
        ),
        "after_stream": bytes.fromhex(
            "00 041005 0e0ba4 1c0908 0b032c 0c1c2c ff"
        ),
        "summary": "Upgrade 3x MiniMoldorm + 2x BlueBari to HelmetChuchu + PolsVoice + Octorok + 2x Goriya",
    },
    0x11E: {
        "name": "Shared Fairy/Shop Cave",
        "before_ss": 0x2A,
        "after_ss": 0x28,
        "before_stream": None,
        "after_stream": None,
        "summary": "Fix Shopkeeper (0xBB) broken spriteset 0x2A -> 0x28 (preserves 4x Fairy + Shopkeeper)",
    },
    0x123: {
        "name": "Eon Abyss Mini-Shop Cave",
        "before_ss": 0x28,
        "after_ss": 0x38,
        "before_stream": bytes.fromhex(
            "00 160318 160c18 170818 1a0318 0508bb ff"
        ),
        "after_stream": bytes.fromhex(
            "00 1603a4 160c08 1708b1 1a03a4 0508bb ff"
        ),
        "summary": "Preserve Shopkeeper (0xBB); upgrade 4x MiniMoldorm to 2x PolsVoice + Octorok + Puffstool",
    },
}

PROTECTED_EXACT_DIRS = (
    Path("/Users/scawful/src/hobby/oracle-of-secrets"),
    Path("/Users/scawful/Zelda/Projects/Oracle-of-Secrets"),
    Path("/Users/scawful/Zelda/DevBuilds"),
)


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def ensure_writable_target_safe(target: Path) -> None:
    """Refuse writes to main checkout, live project, DevBuilds, Roms/, or Codex dirs."""
    resolved = target.resolve()
    parts = resolved.parts
    if "Roms" in parts:
        raise PermissionError(f"Refusing write inside Roms/: {resolved}")
    for p in parts:
        if p.startswith("codex-") or p.endswith(".yazeproj"):
            if "/Users/scawful/Zelda/" in str(resolved) or "codex-" in p:
                raise PermissionError(f"Refusing write to protected dir ({p}): {resolved}")
    for root in PROTECTED_EXACT_DIRS:
        root_res = root.resolve()
        if resolved == root_res or root_res in resolved.parents:
            # Main checkout oracle-of-secrets is strictly blocked (worktrees are in oracle-of-secrets-worktrees)
            raise PermissionError(f"Refusing write inside protected tree {root_res}: {resolved}")


def _read_room_sprite_stream(rom: bytes, rid: int) -> tuple[int, bytes, list[int]]:
    addr = struct.unpack_from("<H", rom, ROOMS_SPRITE_PTR_PC + rid * 2)[0]
    if not (0x8000 <= addr <= 0xFFFF):
        raise ValueError(f"Room 0x{rid:03X} has invalid Bank $09 ptr 0x{addr:04X}")
    pc = BANK09_PC_BASE + (addr - 0x8000)
    cur = pc + 1
    while cur < len(rom) and rom[cur] != 0xFF:
        cur += 3
    end = cur + 1
    sharers = [
        r
        for r in range(296)
        if struct.unpack_from("<H", rom, ROOMS_SPRITE_PTR_PC + r * 2)[0] == addr
    ]
    return pc, bytes(rom[pc:end]), sharers


def stage_rom(rom_bytes: bytes, *, verify_only: bool = False) -> tuple[bytes, dict[str, Any]]:
    data = bytearray(rom_bytes)
    report: dict[str, Any] = {
        "schema": "abyss-indoor-enemies-layer-a/v1",
        "sha256_before": _sha256(rom_bytes),
        "spritesets": {},
        "rooms": {},
        "idempotent_noop": False,
    }

    # Check whether any non-patched room uses 0x35..0x38
    for rid in range(296):
        if rid in ROOM_PATCHES:
            continue
        hdr = sic.read_room_header(data, rid)
        if hdr["spriteset"] in SPRITESET_PATCHES:
            raise ValueError(
                f"Room 0x{rid:03X} unexpectedly uses reserved spriteset 0x{hdr['spriteset']:02X}"
            )

    already_staged = True

    # 1. Stage unused spritesets 0x35..0x38
    for ss, spec in SPRITESET_PATCHES.items():
        pc = SPRITE_BLOCKSET_PC + spec["eff"] * 4
        cur = bytes(data[pc : pc + 4])
        target = spec["raw_bytes"]
        if cur == target:
            state = "already_staged"
        elif cur == b"\x00\x00\x00\x00":
            already_staged = False
            state = "staged"
            if not verify_only:
                data[pc : pc + 4] = target
        else:
            raise ValueError(
                f"Spriteset 0x{ss:02X} (eff 0x{spec['eff']:02X} @ 0x{pc:06X}) "
                f"has unexpected bytes {cur.hex()}"
            )
        report["spritesets"][f"0x{ss:02X}"] = {
            "eff": f"0x{spec['eff']:02X}",
            "pc": f"0x{pc:06X}",
            "before": cur.hex(),
            "after": target.hex(),
            "global_sheets": [f"0x{s:02X}" for s in spec["global_sheets"]],
            "state": state,
        }

    # 2. Stage room headers and in-place sprite streams
    for rid, spec in ROOM_PATCHES.items():
        hdr = sic.read_room_header(data, rid)
        ss_pc = hdr["header_pc"] + 3
        cur_ss = data[ss_pc]
        exp_before_ss = spec["before_ss"]
        exp_after_ss = spec["after_ss"]

        if cur_ss == exp_after_ss and exp_before_ss != exp_after_ss:
            ss_state = "already_staged"
        elif cur_ss == exp_before_ss:
            ss_state = "staged" if exp_before_ss != exp_after_ss else "unchanged"
            if exp_before_ss != exp_after_ss:
                already_staged = False
                if not verify_only:
                    data[ss_pc] = exp_after_ss
        else:
            raise ValueError(
                f"Room 0x{rid:03X} spriteset @ 0x{ss_pc:06X} is 0x{cur_ss:02X}, "
                f"expected 0x{exp_before_ss:02X} or 0x{exp_after_ss:02X}"
            )

        stream_info: dict[str, Any] = {"unchanged": True}
        if spec["before_stream"] is not None:
            pc, cur_stream, sharers = _read_room_sprite_stream(data, rid)
            if sharers != [rid]:
                raise ValueError(
                    f"Room 0x{rid:03X} sprite stream @ 0x{pc:06X} is shared with {[hex(r) for r in sharers]}"
                )
            b_exp = spec["before_stream"]
            a_exp = spec["after_stream"]
            assert len(b_exp) == len(a_exp), f"Length mismatch on room 0x{rid:03X}"
            if cur_stream == a_exp:
                st_state = "already_staged"
            elif cur_stream == b_exp:
                already_staged = False
                st_state = "staged"
                if not verify_only:
                    data[pc : pc + len(a_exp)] = a_exp
            else:
                raise ValueError(
                    f"Room 0x{rid:03X} sprite stream @ 0x{pc:06X} mismatch: "
                    f"got {cur_stream.hex()}, expected {b_exp.hex()} or {a_exp.hex()}"
                )
            stream_info = {
                "unchanged": False,
                "pc": f"0x{pc:06X}",
                "len": len(a_exp),
                "before_hex": b_exp.hex(),
                "after_hex": a_exp.hex(),
                "state": st_state,
            }

        report["rooms"][f"0x{rid:03X}"] = {
            "name": spec["name"],
            "header_ss_pc": f"0x{ss_pc:06X}",
            "before_ss": f"0x{exp_before_ss:02X}",
            "after_ss": f"0x{exp_after_ss:02X}",
            "ss_state": ss_state,
            "stream": stream_info,
            "summary": spec["summary"],
        }

    out_bytes = bytes(data)
    report["sha256_after"] = _sha256(out_bytes)
    report["idempotent_noop"] = already_staged and (out_bytes == rom_bytes)
    return out_bytes, report


def verify_staged_rom(rom_bytes: bytes) -> dict[str, Any]:
    """Cold-readback verification asserting every spriteset and room matches target state."""
    for ss, spec in SPRITESET_PATCHES.items():
        pc = SPRITE_BLOCKSET_PC + spec["eff"] * 4
        got = bytes(rom_bytes[pc : pc + 4])
        if got != spec["raw_bytes"]:
            raise AssertionError(
                f"Readback failed spriteset 0x{ss:02X}: got {got.hex()}, expected {spec['raw_bytes'].hex()}"
            )
    for rid, spec in ROOM_PATCHES.items():
        hdr = sic.read_room_header(rom_bytes, rid)
        if hdr["spriteset"] != spec["after_ss"]:
            raise AssertionError(
                f"Readback failed room 0x{rid:03X} spriteset: got 0x{hdr['spriteset']:02X}"
            )
        if spec["after_stream"] is not None:
            pc, cur_stream, sharers = _read_room_sprite_stream(rom_bytes, rid)
            if sharers != [rid]:
                raise AssertionError(f"Readback failed room 0x{rid:03X} sharers={sharers}")
            if cur_stream != spec["after_stream"]:
                raise AssertionError(
                    f"Readback failed room 0x{rid:03X} stream @ 0x{pc:06X}: {cur_stream.hex()}"
                )
    return {"ok": True, "spritesets": len(SPRITESET_PATCHES), "rooms": len(ROOM_PATCHES)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rom", type=Path, required=True, help="Input ROM path")
    parser.add_argument("--write", action="store_true", help="Write staged ROM (default: dry-run)")
    parser.add_argument("--output", type=Path, default=None, help="Output ROM path for --write")
    parser.add_argument("--rollback", type=Path, default=None, help="Optional backup path before write")
    parser.add_argument("--verify-readback", action="store_true", help="Re-read output ROM after write")
    parser.add_argument("--verify-only", action="store_true", help="Verify an already-staged ROM")
    parser.add_argument("--json-report", type=Path, default=None, help="Write JSON report")
    args = parser.parse_args(argv)

    if not args.rom.exists():
        print(f"ERROR: input ROM not found: {args.rom}", file=sys.stderr)
        return 2

    in_bytes = args.rom.read_bytes()

    if args.verify_only:
        res = verify_staged_rom(in_bytes)
        print(json.dumps(res, indent=2))
        return 0

    out_bytes, report = stage_rom(in_bytes, verify_only=not args.write)

    if args.write:
        if args.output is None:
            print("ERROR: --write requires explicit --output <path>", file=sys.stderr)
            return 2
        ensure_writable_target_safe(args.output)
        if args.rollback is not None:
            ensure_writable_target_safe(args.rollback)
            args.rollback.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(args.rom, args.rollback)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_bytes(out_bytes)
        if args.verify_readback:
            readback = verify_staged_rom(args.output.read_bytes())
            report["readback"] = readback
    else:
        report["mode"] = "dry-run"

    if args.json_report is not None:
        args.json_report.parent.mkdir(parents=True, exist_ok=True)
        args.json_report.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

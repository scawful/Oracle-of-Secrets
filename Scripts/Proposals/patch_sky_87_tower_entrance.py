#!/usr/bin/env python3
"""Standalone surgical patcher & verifier for OW $87 Sky Tower Entrance/Exit.

Ensures live/candidate OOSOW192 ROMs have aligned OW Ent #98 ($29) <-> Room $0090
(OW Exit #66) on the elevated Aeranima Tower archway (15,9) mpos=0x049E, and verifies
Overworld/sky_tile_types.asm & Overworld/entrances.asm lintel/archway invariants.

Refuses live `.yazeproj/`, `Roms/`, `DevBuilds/`, or dirty main checkout paths.

Usage:
  python3 Scripts/Proposals/patch_sky_87_tower_entrance.py --in <in.sfc> --out <out.sfc>
  python3 Scripts/Proposals/patch_sky_87_tower_entrance.py --verify --out <target.sfc>
  python3 Scripts/Proposals/patch_sky_87_tower_entrance.py --revert --receipt <r.json> --out <target.sfc>
"""
from __future__ import annotations

import argparse
import hashlib
import json
import struct
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
PROPOSAL_DIR = ROOT / "Scripts" / "Proposals"
if str(PROPOSAL_DIR) not in sys.path:
    sys.path.insert(0, str(PROPOSAL_DIR))

import stage_sky_islands_overworld as ssio  # noqa: E402

ENT_SLOT = 98
ENT_MAP_EXPECTED = 0x0087
ENT_MPOS_EXPECTED = 0x049E
ENT_ID_EXPECTED = 0x29

EXIT_SLOT = 66
EXIT_ROOM_EXPECTED = 0x0090
EXIT_AREA_EXPECTED = 0x87
EXIT_LINK_X = 0x0EF8
EXIT_LINK_Y = 0x00A8
EXIT_SCROLL_X = 0x0E80
EXIT_SCROLL_Y = 0x0038

LINTEL_TILE8_REQUIRED_SOLID = (0x0DC, 0x0E0, 0x0E1, 0x176)


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _parse_sky_tile_types(asm_path: Path, label: str) -> list[int]:
    out: list[int] = []
    in_tbl = False
    for raw in asm_path.read_text(encoding="utf-8").splitlines():
        s = raw.split(";", 1)[0].strip()
        if s == f"{label}:":
            in_tbl = True
            continue
        if in_tbl:
            if s.endswith(":") and not s.lower().startswith("db "):
                break
            if s.lower().startswith("db "):
                for tok in s[3:].split(","):
                    t = tok.strip()
                    if t.startswith("$"):
                        out.append(int(t[1:], 16))
                    elif t:
                        out.append(int(t, 0))
    if len(out) != 512:
        raise RuntimeError(f"{label} parsed {len(out)} bytes (expected 512)")
    return out


def verify_asm_contracts(root: Path = ROOT) -> dict[str, Any]:
    """Verify Overworld/entrances.asm & Overworld/sky_tile_types.asm encode the $87 Tower fix."""
    ent_src = (root / "Overworld" / "entrances.asm").read_text(encoding="utf-8")
    for marker in (".sky87_aera_left", ".sky87_aera_right", "#$049E", "#$04A0", "#$0097"):
        if marker not in ent_src:
            raise AssertionError(f"Overworld/entrances.asm missing $87 fix marker {marker!r}")

    stt_path = root / "Overworld" / "sky_tile_types.asm"
    results: dict[str, dict[str, str]] = {}
    for tbl in ("SkyTileTypes", "SkyTileTypes_WestLanding"):
        vals = _parse_sky_tile_types(stt_path, tbl)
        results[tbl] = {}
        for ch in LINTEL_TILE8_REQUIRED_SOLID:
            if vals[ch] not in (0x01, 0x02):
                raise AssertionError(
                    f"{tbl}[0x{ch:03X}] = 0x{vals[ch]:02X}; expected solid 0x01/0x02 to block row-8 roof clip"
                )
            results[tbl][f"0x{ch:03X}"] = f"0x{vals[ch]:02X}"
    return {"entrances_asm_ok": True, "sky_tile_types": results}


def read_rom_sky87_state(rom: bytes) -> dict[str, Any]:
    ent_area = struct.unpack_from("<H", rom, 0x0DB96F + ENT_SLOT * 2)[0]
    ent_mpos = struct.unpack_from("<H", rom, 0x0DBA71 + ENT_SLOT * 2)[0]
    ent_id = rom[0x0DBB73 + ENT_SLOT]

    ex = EXIT_SLOT
    room = struct.unpack_from("<H", rom, 0x015D8A + ex * 2)[0]
    area = rom[0x015E28 + ex]
    vram = struct.unpack_from("<H", rom, 0x015E77 + ex * 2)[0]
    scroll_y = struct.unpack_from("<H", rom, 0x015F15 + ex * 2)[0]
    scroll_x = struct.unpack_from("<H", rom, 0x015FB3 + ex * 2)[0]
    link_y = struct.unpack_from("<H", rom, 0x016051 + ex * 2)[0]
    link_x = struct.unpack_from("<H", rom, 0x0160EF + ex * 2)[0]
    cam_y = struct.unpack_from("<H", rom, 0x01618D + ex * 2)[0]
    cam_x = struct.unpack_from("<H", rom, 0x01622B + ex * 2)[0]

    return {
        "ent_98": {"area": f"0x{ent_area:04X}", "mpos": f"0x{ent_mpos:04X}", "eid": f"0x{ent_id:02X}"},
        "exit_66": {
            "room": f"0x{room:04X}",
            "area": f"0x{area:02X}",
            "vram": f"0x{vram:04X}",
            "player": [f"0x{link_x:04X}", f"0x{link_y:04X}"],
            "scroll": [f"0x{scroll_x:04X}", f"0x{scroll_y:04X}"],
            "cam": [f"0x{cam_x:04X}", f"0x{cam_y:04X}"],
        },
        "aligned": (
            ent_area == ENT_MAP_EXPECTED
            and ent_mpos == ENT_MPOS_EXPECTED
            and ent_id == ENT_ID_EXPECTED
            and room == EXIT_ROOM_EXPECTED
            and area == EXIT_AREA_EXPECTED
            and link_x == EXIT_LINK_X
            and link_y == EXIT_LINK_Y
            and scroll_x == EXIT_SCROLL_X
            and scroll_y == EXIT_SCROLL_Y
        ),
    }


def apply_patch(in_rom: Path, out_rom: Path, receipt_path: Path) -> dict[str, Any]:
    ssio._assert_safe_out_path(out_rom)
    ssio._assert_safe_out_path(receipt_path)
    if out_rom.resolve() == in_rom.resolve():
        print(f"ERROR: Refusing in-place overwrite of {in_rom}", file=sys.stderr)
        sys.exit(3)

    before_bytes = in_rom.read_bytes()
    rom = bytearray(before_bytes)
    ssio._update_aether_spire_entrance_exit(rom)
    after_bytes = bytes(rom)

    asm_status = verify_asm_contracts(ROOT)
    rom_status = read_rom_sky87_state(after_bytes)
    if not rom_status["aligned"]:
        raise AssertionError(f"Sky $87 entrance/exit state failed alignment: {rom_status}")

    out_rom.parent.mkdir(parents=True, exist_ok=True)
    out_rom.write_bytes(after_bytes)
    receipt = ssio._compute_byte_diff_receipt(before_bytes, after_bytes)
    receipt["asm"] = asm_status
    receipt["rom_state"] = rom_status
    receipt_path.parent.mkdir(parents=True, exist_ok=True)
    receipt_path.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")

    return {
        "mode": "apply",
        "in_sha256": _sha256_bytes(before_bytes),
        "out_sha256": _sha256_bytes(after_bytes),
        "byte_runs": len(receipt["runs"]),
        "asm": asm_status,
        "rom_state": rom_status,
        "receipt": str(receipt_path),
    }


def verify_target(target_rom: Path) -> dict[str, Any]:
    data = target_rom.read_bytes()
    asm_status = verify_asm_contracts(ROOT)
    rom_status = read_rom_sky87_state(data)
    if not rom_status["aligned"]:
        raise AssertionError(f"Sky $87 entrance/exit state misaligned: {rom_status}")
    return {
        "mode": "verify",
        "rom": str(target_rom),
        "sha256": _sha256_bytes(data),
        "asm": asm_status,
        "rom_state": rom_status,
    }


def revert_target(receipt_path: Path, out_rom: Path) -> dict[str, Any]:
    ssio._assert_safe_out_path(out_rom)
    receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    rom = bytearray(out_rom.read_bytes())
    if _sha256_bytes(bytes(rom)) != receipt["after_sha256"]:
        raise ValueError("Target SHA-256 mismatch against receipt after_sha256")
    for run in receipt["runs"]:
        off = int(run["pc"] if "pc" in run else run["offset"], 0)
        old_b = bytes.fromhex(run["before"] if "before" in run else run["before_hex"])
        new_b = bytes.fromhex(run["after"] if "after" in run else run["after_hex"])
        if bytes(rom[off : off + len(new_b)]) != new_b:
            raise ValueError(f"Mismatch at 0x{off:06X}")
        rom[off : off + len(old_b)] = old_b
    out_rom.write_bytes(bytes(rom))
    return {"mode": "revert", "reverted_sha256": _sha256_bytes(bytes(rom))}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--in", dest="in_rom", type=Path)
    ap.add_argument("--out", dest="out_rom", type=Path, required=True)
    ap.add_argument("--receipt", type=Path)
    ap.add_argument("--verify", action="store_true")
    ap.add_argument("--revert", action="store_true")
    args = ap.parse_args(argv)

    if args.verify:
        res = verify_target(args.out_rom)
    elif args.revert:
        receipt = args.receipt or args.out_rom.with_suffix(".sky87.receipt.json")
        res = revert_target(receipt, args.out_rom)
    else:
        if args.in_rom is None:
            ap.error("--in is required unless --verify or --revert is passed")
        receipt = args.receipt or args.out_rom.with_suffix(".sky87.receipt.json")
        res = apply_patch(args.in_rom, args.out_rom, receipt)
    print(json.dumps(res, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

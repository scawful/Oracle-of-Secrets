#!/usr/bin/env python3
"""Dry-run-by-default D6 Story Treatment 1 ("Restart the Mine Line") Room $98 stager.

Sets Room 0x98's spriteset from 0x0A -> 0x2E (['0xa2', '0x82', '0x85', '0xa4'],
matching 0xD7 so Minecart $A3 on Slot 1 [0x82], Leever $71 on Slot 2 [0x85], and
D6 Shift Foreman $F2 on Slot 2 [0x85] coexist cleanly with zero Slot 1 DMA) and
places the Shift Foreman ($F2 sub=0) at (23, 25) right beside Track 0's (25, 24)
boarding stop.

Dry-run (default) clones --rom into a temporary file, runs all edits, verifies
cold readback and sprite-sheet compatibility, and leaves --rom untouched. Pass
--write to modify --rom.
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

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_MANIFEST = ROOT / "Roms" / "hack_manifest.json"
DEFAULT_Z3ED = Path("/Users/scawful/.local/bin/z3ed")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def assert_safe_target_rom(rom_path: Path) -> None:
    resolved = rom_path.resolve()
    parts_str = str(resolved)
    for token in ("Oracle-of-Secrets.yazeproj", "/DevBuilds", "/oracle-of-secrets/Roms"):
        if token in parts_str:
            raise ValueError(f"Refusing to operate directly on protected ROM path: {resolved}")


def run_z3ed(z3ed_bin: Path, args: list[str]) -> dict[str, Any]:
    cmd = [str(z3ed_bin), *args]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(
            f"z3ed failed (rc={proc.returncode}): {' '.join(cmd)}\n"
            f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
        )
    text = proc.stdout.strip()
    return json.loads(text) if text else {}


def list_sprites(z3ed_bin: Path, rom: Path, room_hex: str) -> list[dict[str, Any]]:
    data = run_z3ed(
        z3ed_bin,
        ["dungeon-list-sprites", f"--room={room_hex}", f"--rom={rom}", "--format=json"],
    )
    return list(data["Dungeon Room Sprites"]["sprites"])


def read_room_header(z3ed_bin: Path, rom: Path, manifest: Path, room_hex: str) -> dict[str, Any]:
    data = run_z3ed(
        z3ed_bin,
        [
            "dungeon-room-header",
            f"--room={room_hex}",
            f"--rom={rom}",
            f"--manifest={manifest}",
            "--format=json",
        ],
    )
    return dict(data["Room Header Debug"]["decoded"])


def apply_foreman_edits(work_rom: Path, manifest: Path, z3ed_bin: Path) -> list[dict[str, Any]]:
    common = [
        f"--manifest={manifest}",
        "--experimental-page-tile16",
        f"--rom={work_rom}",
        "--format=json",
    ]
    log: list[dict[str, Any]] = []

    hdr = read_room_header(z3ed_bin, work_rom, manifest, "0x98")
    ss = int(hdr["spriteset"])
    if ss not in (0x0A, 0x2E):
        raise AssertionError(f"0x98: expected spriteset 0x0A or 0x2E before edit, got 0x{ss:02X}")

    sprites = list_sprites(z3ed_bin, work_rom, "0x98")
    if any(s["sprite_id"].upper() == "0XF2" and int(s["x"]) == 23 and int(s["y"]) == 25 for s in sprites):
        raise AssertionError("0x98: Shift Foreman 0xF2 already exists at (23, 25)")

    carts = [
        (int(s["x"]), int(s["y"]), int(s["subtype"]))
        for s in sprites
        if s["sprite_id"].upper() == "0XA3"
    ]
    if carts != [(25, 24, 0)]:
        raise AssertionError(f"0x98: expected sole deduplicated cart [(25, 24, 0)], got {carts}")

    if ss != 0x2E:
        res_hdr = run_z3ed(
            z3ed_bin,
            [
                "dungeon-set-room-property",
                "--room=0x98",
                "--property=spriteset",
                "--value=0x2E",
                *common,
            ],
        )
        log.append({"step": "0x98 spriteset 0x0A -> 0x2E", "res": res_hdr})

    res_spr = run_z3ed(
        z3ed_bin,
        [
            "dungeon-place-sprite",
            "--room=0x98",
            "--id=0xF2",
            "--x=23",
            "--y=25",
            "--subtype=0",
            "--layer=0",
            "--write",
            *common,
        ],
    )
    log.append({"step": "0x98 place Foreman 0xF2 @(23,25) sub=0", "res": res_spr})
    return log


def verify_cold_readback(work_rom: Path, manifest: Path, z3ed_bin: Path) -> dict[str, Any]:
    hdr = read_room_header(z3ed_bin, work_rom, manifest, "0x98")
    ss = int(hdr["spriteset"])
    if ss != 0x2E:
        raise AssertionError(f"0x98 cold readback spriteset=0x{ss:02X}, expected 0x2E")

    sprs = list_sprites(z3ed_bin, work_rom, "0x98")
    carts = [
        (int(s["x"]), int(s["y"]), int(s["subtype"]))
        for s in sprs
        if s["sprite_id"].upper() == "0XA3"
    ]
    if carts != [(25, 24, 0)]:
        raise AssertionError(f"0x98 cold readback carts={carts}, expected [(25, 24, 0)]")

    foremen = [
        (int(s["x"]), int(s["y"]), int(s["subtype"]), int(s["layer"]))
        for s in sprs
        if s["sprite_id"].upper() == "0XF2"
    ]
    if foremen != [(23, 25, 0, 0)]:
        raise AssertionError(f"0x98 cold readback 0xF2={foremen}, expected [(23, 25, 0, 0)]")

    # Verify sprite-sheet compatibility & zero runtime VRAM clashes in 0x0098
    with tempfile.TemporaryDirectory(prefix="d6_compat_") as td:
        out_json = Path(td) / "compat.json"
        proc = subprocess.run(
            [
                sys.executable,
                str(ROOT / "Scripts/Build/check_sprite_sheet_compat.py"),
                "--rom",
                str(work_rom),
                "--out-json",
                str(out_json),
            ],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
        )
        if not out_json.is_file():
            raise RuntimeError(f"check_sprite_sheet_compat failed to write JSON:\n{proc.stdout}\n{proc.stderr}")
        compat = json.loads(out_json.read_text(encoding="utf-8"))

    room98_findings: list[dict[str, Any]] = []
    for bucket in (
        "dungeon_sprite_mismatches",
        "dungeon_unmapped_sprites",
        "dungeon_runtime_vram_collisions",
        "dungeon_invalid_sheet_fmt",
    ):
        for item in compat.get(bucket, []):
            if str(item.get("room_id", "")).upper() in ("0X0098", "0X98"):
                room98_findings.append({"bucket": bucket, **item})
    if room98_findings:
        raise AssertionError(f"0x98 sprite-sheet compat failures: {room98_findings}")

    return {
        "cold_readback": "passed",
        "spriteset_0x98": f"0x{ss:02X}",
        "foreman_0x98": foremen,
        "carts_0x98": carts,
        "room98_compat_findings": 0,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--rom", required=True, type=Path, help="Target working copy ROM (never live .yazeproj)")
    ap.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST, help="Hack manifest JSON")
    ap.add_argument("--z3ed", type=Path, default=DEFAULT_Z3ED, help="Path to z3ed binary")
    ap.add_argument("--write", action="store_true", help="Write changes to --rom (default is dry-run)")
    ap.add_argument("--json", action="store_true", help="Print JSON summary")
    args = ap.parse_args(argv)

    assert_safe_target_rom(args.rom)
    if not args.rom.is_file():
        raise FileNotFoundError(f"ROM not found: {args.rom}")
    if not args.manifest.is_file():
        raise FileNotFoundError(f"Manifest not found: {args.manifest}")

    before_sha = sha256_file(args.rom)
    if args.write:
        steps = apply_foreman_edits(args.rom, args.manifest, args.z3ed)
        readback = verify_cold_readback(args.rom, args.manifest, args.z3ed)
        after_sha = sha256_file(args.rom)
        mode = "write"
    else:
        with tempfile.TemporaryDirectory(prefix="d6_foreman_") as td:
            scratch = Path(td) / args.rom.name
            shutil.copy2(args.rom, scratch)
            steps = apply_foreman_edits(scratch, args.manifest, args.z3ed)
            readback = verify_cold_readback(scratch, args.manifest, args.z3ed)
        after_sha = sha256_file(args.rom)
        if after_sha != before_sha:
            raise AssertionError("Dry-run modified --rom unexpectedly")
        mode = "dry-run"

    summary = {
        "mode": mode,
        "rom": str(args.rom),
        "before_sha256": before_sha,
        "after_sha256": after_sha,
        "step_count": len(steps),
        **readback,
    }
    if args.json:
        print(json.dumps(summary, indent=2))
    else:
        print(
            f"[OK] {mode}: {len(steps)} steps, cold_readback={readback['cold_readback']}, "
            f"0x98 spriteset={readback['spriteset_0x98']}, compat_findings=0, "
            f"sha256 {before_sha[:12]} -> {after_sha[:12]}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Dry-run-by-default D6 Goron Mines duplicate minecart cleanup stager.

Removes duplicate overlapping $A3 minecart sprites on shared D6 rail stops so
each connected rail network has one cart, and snaps $A8/$DA carts onto their
stop tiles:
  - 0x98: remove (27,24 sub=3), (27,24 sub=2), (25,24 sub=1); keep (25,24 sub=0)
  - 0x97: remove (8,6 sub=2), (4,22 sub=1); keep (4,22 sub=0) & (8,6 sub=3)
  - 0x87: remove (23,16 sub=2), (7,13 sub=2), (23,24 sub=2); keep all 4 sub=3 stops
  - 0x88: remove (22,13 sub=2); keep (22,13 sub=3)
  - 0xA8: move (7,24 sub=5) -> (7,22 sub=5)
  - 0xDA: move (26,6 sub=11) -> (26,5 sub=11)

Dry-run (default) clones --rom into a temporary file, runs all edits, verifies
cold readback, and leaves --rom untouched. Pass --write to modify --rom.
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


def assert_sprite_at(
    sprites: list[dict[str, Any]],
    index: int,
    *,
    room_hex: str,
    sprite_id: str,
    x: int,
    y: int,
    subtype: int,
) -> None:
    if index >= len(sprites):
        raise AssertionError(f"{room_hex}: missing sprite[{index}] (len={len(sprites)})")
    sp = sprites[index]
    got = (sp["sprite_id"].upper(), int(sp["x"]), int(sp["y"]), int(sp["subtype"]))
    exp = (sprite_id.upper(), x, y, subtype)
    if got != exp:
        raise AssertionError(f"{room_hex}[{index}]: expected {exp}, got {got}")


def apply_dedup_edits(work_rom: Path, manifest: Path, z3ed_bin: Path) -> list[dict[str, Any]]:
    common = [
        f"--manifest={manifest}",
        "--experimental-page-tile16",
        f"--rom={work_rom}",
        "--format=json",
    ]
    log: list[dict[str, Any]] = []

    removals: tuple[tuple[str, tuple[tuple[int, int, int, int], ...]], ...] = (
        ("0x98", ((8, 27, 24, 3), (7, 27, 24, 2), (6, 25, 24, 1))),
        ("0x97", ((7, 8, 6, 2), (5, 4, 22, 1))),
        ("0x87", ((9, 23, 16, 2), (8, 7, 13, 2), (1, 23, 24, 2))),
        ("0x88", ((3, 22, 13, 2),)),
    )
    for room_hex, specs in removals:
        sprites = list_sprites(z3ed_bin, work_rom, room_hex)
        for idx, x, y, sub in specs:
            assert_sprite_at(sprites, idx, room_hex=room_hex, sprite_id="0xA3", x=x, y=y, subtype=sub)
        for idx, x, y, sub in specs:
            res = run_z3ed(
                z3ed_bin,
                ["dungeon-remove-sprite", f"--room={room_hex}", f"--index={idx}", "--write", *common],
            )
            log.append({"step": f"{room_hex} remove [{idx}] ({x},{y} sub={sub})", "res": res})

    moves: tuple[tuple[str, int, int, int, int, int, int], ...] = (
        ("0xA8", 6, 7, 24, 5, 7, 22),
        ("0xDA", 10, 26, 6, 11, 26, 5),
    )
    for room_hex, idx, old_x, old_y, sub, new_x, new_y in moves:
        sprites = list_sprites(z3ed_bin, work_rom, room_hex)
        assert_sprite_at(sprites, idx, room_hex=room_hex, sprite_id="0xA3", x=old_x, y=old_y, subtype=sub)
        res = run_z3ed(
            z3ed_bin,
            [
                "dungeon-move-sprite",
                f"--room={room_hex}",
                f"--index={idx}",
                f"--x={new_x}",
                f"--y={new_y}",
                "--write",
                *common,
            ],
        )
        log.append({"step": f"{room_hex} move [{idx}] ({old_x},{old_y})->({new_x},{new_y}) sub={sub}", "res": res})

    return log


def verify_cold_readback(work_rom: Path, z3ed_bin: Path) -> dict[str, Any]:
    expected: dict[str, list[tuple[int, int, int]]] = {
        "0x98": [(25, 24, 0)],
        "0x97": [(4, 22, 0), (8, 6, 3)],
        "0x87": [(7, 13, 3), (23, 16, 3), (22, 3, 3), (23, 24, 3)],
        "0x88": [(22, 13, 3)],
        "0xA8": [(7, 22, 5)],
        "0xDA": [(26, 5, 11)],
    }
    observed: dict[str, list[tuple[int, int, int]]] = {}
    for room_hex, exp_carts in expected.items():
        sprs = list_sprites(z3ed_bin, work_rom, room_hex)
        carts = [
            (int(s["x"]), int(s["y"]), int(s["subtype"]))
            for s in sprs
            if s["sprite_id"].upper() == "0xA3".upper()
        ]
        if carts != exp_carts:
            raise AssertionError(f"{room_hex} cold readback carts {carts} != expected {exp_carts}")
        observed[room_hex] = carts
    return {"cold_readback": "passed", "carts_by_room": observed}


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
        steps = apply_dedup_edits(args.rom, args.manifest, args.z3ed)
        readback = verify_cold_readback(args.rom, args.z3ed)
        after_sha = sha256_file(args.rom)
        mode = "write"
    else:
        with tempfile.TemporaryDirectory(prefix="d6_mc_dedup_") as td:
            scratch = Path(td) / args.rom.name
            shutil.copy2(args.rom, scratch)
            steps = apply_dedup_edits(scratch, args.manifest, args.z3ed)
            readback = verify_cold_readback(scratch, args.z3ed)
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
        print(f"[OK] {mode}: {len(steps)} steps, cold_readback={readback['cold_readback']}, sha256 {before_sha[:12]} -> {after_sha[:12]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

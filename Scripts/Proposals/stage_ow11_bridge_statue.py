#!/usr/bin/env python3
"""Stage or inspect the OW $11 west bridge statue clearance fix cleanly.

Reads OW $11 around the west bridge approach from --rom (read-only) and reports
whether the legacy oos168 2x3 stone statue ((9..10, 19..21): 0x067B..0x0687) is
hugging the NW corner of the bridge at (11, 21) = 0x050B, or whether the area
already uses the open post-statue bridge geometry (x=12, y=22..25).

Safety contract:
  - Dry-run by default (never mutates --rom or writes anything unless --stage-dir
    is explicitly provided).
  - Never touches --rom in place.
  - Refuses any --stage-dir / output path inside .yazeproj, Roms/, DevBuilds/,
    the main checkout, or matching --rom (exits with code 3).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
MAIN_CHECKOUT = Path("/Users/scawful/src/hobby/oracle-of-secrets")
DEFAULT_SOURCE_ROM = MAIN_CHECKOUT / "Roms" / "oos168.sfc"

# Legacy oos168.sfc OW $11 stone statue abutting bridge corner (11,21)=0x050B.
LEGACY_STATUE_TILES: list[tuple[int, int, int, int]] = [
    (9, 19, 0x067B, 0x0034),
    (10, 19, 0x067C, 0x0034),
    (9, 20, 0x0680, 0x020F),
    (10, 20, 0x0681, 0x0034),
    (9, 21, 0x0686, 0x0034),
    (10, 21, 0x0687, 0x0034),
]


def find_z3ed(explicit: str | None = None) -> str:
    """Locate the read/write z3ed CLI binary."""
    cands = []
    if explicit:
        cands.append(Path(explicit))
    cands.append(Path.home() / ".local" / "bin" / "z3ed")
    which = shutil.which("z3ed")
    if which:
        cands.append(Path(which))
    for cand in cands:
        if cand.is_file():
            return str(cand)
    raise RuntimeError("z3ed binary not found")


def is_protected_path(path: Path, source_rom: Path | None = None) -> bool:
    """Return True if path resolves inside a protected ROM/project/repo location."""
    res = path.expanduser().resolve()
    raw = str(path).lower()
    res_s = str(res).lower()
    if source_rom is not None:
        src_res = source_rom.expanduser().resolve()
        if res == src_res or res == src_res.parent:
            return True
    for p in res.parts:
        pl = p.lower()
        if pl.endswith(".yazeproj") or pl in ("roms", "devbuilds", ".yaze"):
            return True
    for forbidden_root in (MAIN_CHECKOUT.resolve(), REPO.resolve()):
        if res == forbidden_root or str(res).startswith(str(forbidden_root) + os.sep):
            return True
    if ".yazeproj" in raw or ".yazeproj" in res_s:
        return True
    if str(res).startswith("/applications"):
        return True
    return False


def get_tile(z3ed: str, rom: Path, x: int, y: int) -> int:
    """Query one OW $11 Tile16 ID via z3ed overworld-get-tile."""
    out = subprocess.check_output(
        [z3ed, "overworld-get-tile", f"--rom={rom}", "--map=0x11", f"--x={x}", f"--y={y}", "--format=json"],
        stderr=subprocess.DEVNULL,
        text=True,
    )
    doc = json.loads(out[out.index("{"):])
    return int(doc["Overworld Tile"]["tile_id"], 16)


def set_tile(z3ed: str, rom: Path, x: int, y: int, tile16: int) -> None:
    """Write one OW $11 Tile16 ID on a private staged ROM via z3ed overworld-set-tile."""
    r = subprocess.run(
        [
            z3ed, "overworld-set-tile", f"--rom={rom}",
            "--map=0x11", f"--x={x}", f"--y={y}", f"--tile=0x{tile16:03X}", "--write",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if r.returncode != 0:
        raise RuntimeError(f"z3ed overworld-set-tile ({x},{y}) -> 0x{tile16:03X} failed: {r.stderr.strip()}")


def inspect_ow11(z3ed: str, rom: Path) -> dict:
    """Inspect OW $11 west bridge approach tiles and sprites."""
    statue_cells = {
        f"{x},{y}": f"0x{get_tile(z3ed, rom, x, y):04X}"
        for x, y, _, _ in LEGACY_STATUE_TILES
    }
    bridge_legacy = (
        get_tile(z3ed, rom, 11, 21) == 0x050B
        and get_tile(z3ed, rom, 11, 22) == 0x0510
        and get_tile(z3ed, rom, 11, 23) == 0x0510
    )
    bridge_yaze = (
        get_tile(z3ed, rom, 12, 22) == 0x050B
        and get_tile(z3ed, rom, 12, 23) == 0x0510
        and get_tile(z3ed, rom, 12, 24) == 0x0510
    )
    legacy_statue_present = all(
        int(statue_cells[f"{x},{y}"], 16) == expected
        for x, y, expected, _ in LEGACY_STATUE_TILES
    )

    sprites_west: list[dict] = []
    for phase in (0, 1, 2):
        out = subprocess.check_output(
            [z3ed, "overworld-list-sprites", f"--rom={rom}", "--screen=0x11", f"--phase={phase}", "--format=json"],
            stderr=subprocess.DEVNULL,
            text=True,
        )
        doc = json.loads(out[out.index("{"):])
        for spr in doc.get("Overworld Sprites", {}).get("sprites", []):
            sprites_west.append({"phase": phase, "sprite_id": spr["sprite_id"], "tile": spr["tile"], "name": spr.get("name", "")})

    pending: list[dict] = []
    if bridge_legacy and legacy_statue_present:
        status = "legacy_statue_present"
        for x, y, before, after in LEGACY_STATUE_TILES:
            pending.append({
                "x": x, "y": y,
                "before": f"0x{before:04X}",
                "after": f"0x{after:04X}",
                "reason": "Clear legacy 2x3 stone statue abutting OW $11 west bridge corner (11,21)=0x050B",
            })
    elif bridge_yaze and not legacy_statue_present:
        status = "already_clear"
    elif bridge_legacy and not legacy_statue_present:
        status = "already_clear_legacy_bridge"
    else:
        status = "custom_layout"

    return {
        "map": "0x11",
        "status": status,
        "bridge_legacy": bridge_legacy,
        "bridge_yaze": bridge_yaze,
        "statue_cells": statue_cells,
        "sprites": sprites_west,
        "pending_edits": pending,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--rom", type=Path, default=DEFAULT_SOURCE_ROM, help="Read-only source ROM")
    ap.add_argument("--dry-run", action="store_true", help="Inspect only without writing staged artifacts (default)")
    ap.add_argument("--stage-dir", type=Path, default=None, help="Disposable directory for staged ROM copy + JSON report")
    ap.add_argument("--z3ed", default=None, help="Path to z3ed binary")
    ap.add_argument("--json", action="store_true", help="Print JSON summary")
    args = ap.parse_args(argv)

    if args.dry_run and args.stage_dir is not None:
        print("ERROR: --dry-run and --stage-dir are mutually exclusive.", file=sys.stderr)
        return 2

    if not args.rom.is_file():
        print(f"ERROR: source ROM not found: {args.rom}", file=sys.stderr)
        return 2

    if args.stage_dir is not None:
        if is_protected_path(args.stage_dir, args.rom):
            print(f"REFUSED: --stage-dir points to a protected path: {args.stage_dir}", file=sys.stderr)
            return 3
        staged_rom_candidate = args.stage_dir / "ow11_bridge_statue_staged.sfc"
        if is_protected_path(staged_rom_candidate, args.rom):
            print(f"REFUSED: output path is protected: {staged_rom_candidate}", file=sys.stderr)
            return 3

    z3ed = find_z3ed(args.z3ed)
    src_sha256 = hashlib.sha256(args.rom.read_bytes()).hexdigest()

    if args.stage_dir is None:
        with tempfile.TemporaryDirectory(prefix="ow11_statue_ro_") as tmp:
            probe_rom = Path(tmp) / "probe.sfc"
            shutil.copy2(args.rom, probe_rom)
            report = inspect_ow11(z3ed, probe_rom)
            report["mode"] = "dry-run"
            report["source_rom"] = str(args.rom)
            report["source_sha256"] = src_sha256
    else:
        args.stage_dir.mkdir(parents=True, exist_ok=True)
        staged_rom = args.stage_dir / "ow11_bridge_statue_staged.sfc"
        shutil.copy2(args.rom, staged_rom)
        report = inspect_ow11(z3ed, staged_rom)
        applied = 0
        for edit in report["pending_edits"]:
            set_tile(z3ed, staged_rom, edit["x"], edit["y"], int(edit["after"], 16))
            if get_tile(z3ed, staged_rom, edit["x"], edit["y"]) != int(edit["after"], 16):
                raise RuntimeError(f"Cold readback mismatch after setting ({edit['x']},{edit['y']})")
            applied += 1
        staged_bytes = staged_rom.read_bytes()
        report["mode"] = "stage-dir"
        report["source_rom"] = str(args.rom)
        report["source_sha256"] = src_sha256
        report["staged_rom"] = str(staged_rom)
        report["staged_sha256"] = hashlib.sha256(staged_bytes).hexdigest()
        report["applied_edits"] = applied
        if applied > 0:
            report["post_stage"] = inspect_ow11(z3ed, staged_rom)
        (args.stage_dir / "ow11_bridge_statue_report.json").write_text(json.dumps(report, indent=2) + "\n")

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(f"[ow11-bridge-statue] mode={report['mode']} status={report['status']} pending={len(report['pending_edits'])}")
        if "staged_rom" in report:
            print(f"  staged={report['staged_rom']} applied={report['applied_edits']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

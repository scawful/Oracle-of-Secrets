#!/usr/bin/env python3
"""Reversible Minish Cap-Style $94 Sky Subscreen Cloud Sea Proposal.

Upgrades the Sky Overworld BG1 parallax subscreen ($94) from 83% flat blue +
10 sparse vanilla cloud puffs into a 3-tier, seamlessly wrapping Minish Cap
Cloud Tops / Palace of Winds cumulus sea using ONLY the already-installed
Wind Tribe Sky Kit tiles (Slot 6 $F0: 0xD28-0xD33; Slot 7 $F1: 0xEBD-0xECA):

  - Tier 0 (Deep Azure Sky Rifts): SKY_VOID (0xD33) -> rich $764C backdrop
  - Tier 1 (Far-Below Misty Clouds & Drifting Wisps): SKY_CLD_* (0xD28-0xD32)
  - Tier 2 (Mid-Altitude Sunlit Billowing Cumulus Ridges): TERRACE_* (0xEBD-0xECA)

Zero new graphics sheets, zero palette edits, zero ASM edits, zero changes to
any map other than $94, and zero Bank $47 writes.

Safety:
  - Strictly refuses live `.yazeproj/rom` and shared `Roms/` output targets (exit 3).
  - Applies atomically through `z3ed overworld-import-maps --maps 0x94`.
  - Supports `--mode apply` and `--mode revert` (with `--baseline-rom` for exact revert).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
for _rel in ("Scripts/Build", "Scripts/Tools"):
    _p = str(ROOT / _rel)
    if _p not in sys.path:
        sys.path.insert(0, _p)

import check_overworld_seams as cos  # noqa: E402
import scene_intent_common as sic  # noqa: E402

SKY_CLD_TL = 0xD28
SKY_CLD_TOP = 0xD29
SKY_CLD_TR = 0xD2A
SKY_CLD_L = 0xD2B
SKY_CLD_MID = 0xD2C
SKY_CLD_R = 0xD2D
SKY_CLD_BL = 0xD2E
SKY_CLD_BOT = 0xD2F
SKY_CLD_BR = 0xD30
SKY_PUFF_SM = 0xD31
SKY_WISP = 0xD32
SKY_VOID = 0xD33

TERRACE_NW = 0xEBD
TERRACE_RIM_N = 0xEBE
TERRACE_NE = 0xEBF
TERRACE_RIM_W = 0xEC0
TERRACE_SNOW = 0xEC1
TERRACE_RIM_E = 0xEC2
TERRACE_SW = 0xEC3
TERRACE_CLIFF_T = 0xEC4
TERRACE_CLIFF_B = 0xEC5
TERRACE_SE = 0xEC6
TERRACE_IN_SW = 0xEC7
TERRACE_IN_SE = 0xEC8
TERRACE_WIND_A = 0xEC9
TERRACE_WIND_B = 0xECA


def build_minish_cap_94_grid() -> list[list[int]]:
    """Return the seamless 32x32 Minish Cap Cloud Tops Tile16 grid for $94."""
    g = [[SKY_VOID for _ in range(32)] for _ in range(32)]

    def put(x: int, y: int, tid: int) -> None:
        g[y % 32][x % 32] = tid

    def stamp_organic_mist(x0: int, y0: int, rows: list[str]) -> None:
        mask = {(dx, dy) for dy, row in enumerate(rows) for dx, ch in enumerate(row) if ch == "#"}
        for dx, dy in sorted(mask):
            n = (dx, dy - 1) in mask
            s = (dx, dy + 1) in mask
            w = (dx - 1, dy) in mask
            e = (dx + 1, dy) in mask
            if not n and not w:
                tid = SKY_CLD_TL
            elif not n and not e:
                tid = SKY_CLD_TR
            elif not n:
                tid = SKY_CLD_TOP
            elif not s and not w:
                tid = SKY_CLD_BL
            elif not s and not e:
                tid = SKY_CLD_BR
            elif not s:
                tid = SKY_CLD_BOT
            elif not w:
                tid = SKY_CLD_L
            elif not e:
                tid = SKY_CLD_R
            else:
                tid = SKY_CLD_MID
            put(x0 + dx, y0 + dy, tid)

    def stamp_cumulus_cluster(x0: int, y0: int, rows: list[str]) -> None:
        mask = set()
        accents: dict[tuple[int, int], int] = {}
        for dy, row in enumerate(rows):
            for dx, ch in enumerate(row):
                if ch in ("#", "~", "^"):
                    mask.add((dx, dy))
                    if ch == "~":
                        accents[(dx, dy)] = TERRACE_WIND_A
                    elif ch == "^":
                        accents[(dx, dy)] = TERRACE_WIND_B
        for dx, dy in sorted(mask):
            if (dx, dy + 1) not in mask and (dx - 1, dy) in mask and (dx + 1, dy) in mask:
                put(x0 + dx, y0 + dy + 1, TERRACE_CLIFF_B)
        for dx, dy in sorted(mask):
            n = (dx, dy - 1) in mask
            s = (dx, dy + 1) in mask
            w = (dx - 1, dy) in mask
            e = (dx + 1, dy) in mask
            sw_diag = (dx - 1, dy + 1) in mask
            se_diag = (dx + 1, dy + 1) in mask
            if not n and not w:
                tid = TERRACE_NW
            elif not n and not e:
                tid = TERRACE_NE
            elif not n:
                tid = TERRACE_RIM_N
            elif not s and not w:
                tid = TERRACE_SW
            elif not s and not e:
                tid = TERRACE_SE
            elif not s:
                tid = TERRACE_CLIFF_T
            elif not w:
                tid = TERRACE_RIM_W
            elif not e:
                tid = TERRACE_RIM_E
            elif not sw_diag:
                tid = TERRACE_IN_SW
            elif not se_diag:
                tid = TERRACE_IN_SE
            else:
                tid = accents.get((dx, dy), TERRACE_SNOW)
            put(x0 + dx, y0 + dy, tid)

    # Tier 1: Far-below organic misty clouds ($F0)
    stamp_organic_mist(13, 0, ["..####..", ".######.", "#######.", ".#####.."])
    stamp_organic_mist(25, 2, [".#####..", "#######.", ".######.", "..####.."])
    stamp_organic_mist(1, 10, ["..####..", ".######.", "######..", ".####..."])
    stamp_organic_mist(11, 11, [".####...", "######..", ".#####.."])
    stamp_organic_mist(28, 12, ["..####..", ".######.", "#######.", "..####.."])
    stamp_organic_mist(16, 16, [".#####..", "#######.", ".#####.."])
    stamp_organic_mist(0, 24, ["..#####.", ".#######", "######..", ".####..."])
    stamp_organic_mist(11, 25, [".####...", "######..", ".#####.."])
    stamp_organic_mist(24, 28, ["..#####.", ".#######", "..#####."])

    # Tier 2: Sunlit multi-lobed Minish Cap cumulus domes ($F1)
    stamp_cumulus_cluster(2, 2, ["..####...", ".##~###..", "####^###.", "########.", ".######..", "..####..."])
    stamp_cumulus_cluster(18, 7, ["..#####..", ".###~###.", "###^#####", "#########", ".#######.", "..#####.."])
    stamp_cumulus_cluster(5, 16, [".#####...", "##~#####.", "###^####.", ".######..", "..####..."])
    stamp_cumulus_cluster(24, 19, ["..####..", ".##~###.", "###^####", "########", ".######."])
    stamp_cumulus_cluster(12, 13, [".###.", "##~##", "#####", ".###."])
    stamp_cumulus_cluster(16, 25, [".#####.", "##^####", "#######", ".#####."])

    # Tier 1B: Drifting puffs & wisps in open azure sky rifts
    puffs = [
        (11, 2), (23, 1), (10, 7), (1, 8), (29, 7),
        (17, 5), (14, 19), (2, 21), (22, 23), (10, 29),
        (30, 26), (9, 12), (23, 15), (15, 22),
    ]
    wisps = [
        (10, 0), (22, 4), (0, 6), (16, 10), (11, 17),
        (28, 17), (13, 21), (4, 29), (22, 30), (7, 0),
        (25, 0), (19, 14), (2, 15), (20, 20), (14, 23),
        (30, 10), (8, 23), (23, 26),
    ]
    for px, py in puffs:
        if g[py % 32][px % 32] == SKY_VOID:
            put(px, py, SKY_PUFF_SM)
    for wx, wy in wisps:
        if g[wy % 32][wx % 32] == SKY_VOID:
            put(wx, wy, SKY_WISP)
    return g


def _assert_safe_out_path(path: Path) -> None:
    resolved = path.resolve()
    text = str(resolved)
    if ".yazeproj" in text or "/Roms/" in text or resolved.parent.name == "Roms":
        print(
            f"ERROR: Refusing to write live/shared ROM target: {resolved}\n"
            "Write to a private copy (e.g. /tmp/...) for review first.",
            file=sys.stderr,
        )
        sys.exit(3)


def _sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def _export_native_source(z3ed_bin: Path, rom_path: Path) -> dict:
    proc = subprocess.run(
        [
            str(z3ed_bin),
            "overworld-export-native-source",
            f"--rom={rom_path}",
            "--allow-lyra-layout-writes",
            "--format=json",
        ],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"z3ed overworld-export-native-source failed:\n{proc.stdout}\n{proc.stderr}")
    raw = proc.stdout
    return json.loads(raw[raw.index("{") :])["native_source"]


def apply_overlay_94(
    *,
    in_rom: Path,
    out_rom: Path,
    mode: str = "apply",
    baseline_rom: Path | None = None,
    dry_run: bool = False,
) -> dict:
    if not dry_run:
        _assert_safe_out_path(out_rom)

    kit_check = subprocess.run(
        [sys.executable, str(ROOT / "Scripts/Generate/install_wind_tribe_kit.py"), "--rom", str(in_rom), "--check"],
        capture_output=True,
        text=True,
    )
    if kit_check.returncode != 0:
        raise RuntimeError(f"Wind Tribe Sky Kit is not installed on {in_rom}:\n{kit_check.stdout}\n{kit_check.stderr}")

    if mode == "apply":
        target_grid = build_minish_cap_94_grid()
    else:
        if baseline_rom is None:
            raise ValueError("--baseline-rom is required for --mode revert")
        target_grid = cos.OverworldContext(baseline_rom.read_bytes()).screen_grid(0x94)

    flat_target = [tid for row in target_grid for tid in row]
    in_ctx = cos.OverworldContext(in_rom.read_bytes())
    cur_grid = in_ctx.screen_grid(0x94)
    changed_cells = sum(
        1 for y in range(32) for x in range(32) if cur_grid[y][x] != target_grid[y][x]
    )

    summary = {
        "mode": mode,
        "dry_run": dry_run,
        "in_rom": str(in_rom),
        "out_rom": str(out_rom),
        "in_sha256": _sha256_bytes(in_rom.read_bytes()),
        "map_id": "0x94",
        "changed_cells": changed_cells,
    }
    if dry_run:
        return summary

    z3ed_bin = sic.find_z3ed_bin()
    if z3ed_bin is None or not z3ed_bin.is_file():
        raise RuntimeError("z3ed binary not found")

    ns = _export_native_source(z3ed_bin, in_rom)
    found = False
    for page in ns["pages"]:
        if page.get("map_id") == 0x94:
            page["tiles"] = flat_target
            found = True
            break
    if not found:
        raise RuntimeError("Map 0x94 not found in exported native_source.pages")

    out_rom.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="oos-sky94-") as td:
        ns_path = Path(td) / "native_source_94.json"
        ns_bytes = json.dumps(ns, separators=(",", ":")).encode("utf-8")
        ns_path.write_bytes(ns_bytes)
        ns_sha = _sha256_bytes(ns_bytes)

        imp = subprocess.run(
            [
                str(z3ed_bin),
                "overworld-import-maps",
                f"--rom={in_rom}",
                f"--native-source={ns_path}",
                f"--native-source-sha256={ns_sha}",
                "--allow-lyra-layout-writes",
                "--maps=0x94",
                f"--output={out_rom}",
                "--write",
                "--format=json",
            ],
            capture_output=True,
            text=True,
        )
        if imp.returncode != 0:
            raise RuntimeError(f"z3ed overworld-import-maps failed:\n{imp.stdout}\n{imp.stderr}")

    # Verify exact persistence on $94 and ZERO changes on all other maps!
    out_bytes = out_rom.read_bytes()
    out_ctx = cos.OverworldContext(out_bytes)
    got_94 = out_ctx.screen_grid(0x94)
    if got_94 != target_grid:
        raise AssertionError("Post-write $94 grid mismatch!")
    other_diffs = []
    for m in range(192):
        if m == 0x94:
            continue
        if in_ctx.screen_grid(m) != out_ctx.screen_grid(m):
            other_diffs.append(f"0x{m:02X}")
    if other_diffs:
        raise AssertionError(f"Unexpected tile diffs on non-$94 maps: {other_diffs}")
    if any(out_bytes[0x238000:0x240000]):
        raise AssertionError("Bank $47 became non-zero!")

    summary["out_sha256"] = _sha256_bytes(out_bytes)
    return summary


def verify_rom(out_rom: Path) -> dict:
    z3ed_bin = sic.find_z3ed_bin()
    if z3ed_bin is None:
        raise RuntimeError("z3ed binary not found")
    cmds = {
        "overworld_validate": [str(z3ed_bin), "overworld-validate", f"--rom={out_rom}", "--include-tail", "--check-tile16"],
        "tile16_pins": [sys.executable, str(ROOT / "Scripts/Build/check_tile16_pins.py"), "--rom", str(out_rom)],
        "overlay_tile16": [sys.executable, str(ROOT / "Scripts/Build/check_overlay_tile16.py"), "--rom", str(out_rom)],
        "wind_tribe_kit": [sys.executable, str(ROOT / "Scripts/Generate/install_wind_tribe_kit.py"), "--rom", str(out_rom), "--check"],
    }
    res = {}
    for k, cmd in cmds.items():
        p = subprocess.run(cmd, capture_output=True, text=True)
        if p.returncode != 0:
            raise RuntimeError(f"{k} failed:\n{p.stdout}\n{p.stderr}")
        res[f"{k}_rc"] = p.returncode
    return res


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--in-rom", required=True, type=Path)
    ap.add_argument("--out-rom", required=True, type=Path)
    ap.add_argument("--mode", choices=("apply", "revert"), default="apply")
    ap.add_argument("--baseline-rom", type=Path, default=None)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--verify", action="store_true")
    args = ap.parse_args(argv)

    summary = apply_overlay_94(
        in_rom=args.in_rom,
        out_rom=args.out_rom,
        mode=args.mode,
        baseline_rom=args.baseline_rom,
        dry_run=args.dry_run,
    )
    if args.verify and not args.dry_run:
        summary["verify"] = verify_rom(args.out_rom)
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

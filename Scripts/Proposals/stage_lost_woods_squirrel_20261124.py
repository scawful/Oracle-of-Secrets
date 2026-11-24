#!/usr/bin/env python3
"""Stage Lost Woods Warning Squirrel (Sprite $5A on OW $29) on a disposable ROM.

Places Sprite $5A at walkable clearing tile (29, 11) in BOTH Phase 1 (day) and
Phase 2 (night / post-state), nudged 1 tile east of (28, 11) so all 4 Tile8
quadrants on Tile16 0x034 pass Scripts/Overworld/check_placement_ground.py with
zero GROUND-SOLID-EDGE warnings.

Safety:
  - Refuses writes inside live .yazeproj/, live Roms/, worktree Roms/, or DevBuilds/.
  - Supports --assemble to compile Oracle_main.asm onto the staged candidate ROM
    using an isolated project-context / cache copy.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
LIVE_YAZEPROJ = Path.home() / "Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj"
DEFAULT_Z3ED = (
    Path.home() / ".yaze/gateway/z3ed"
    if (Path.home() / ".yaze/gateway/z3ed").exists()
    else Path("/Users/scawful/.local/bin/z3ed")
)
DEFAULT_ASAR = Path("/Users/scawful/src/third_party/asar-repo/build/asar/bin/asar")

SPR_SQUIRREL = 0x5A
TARGET_MAP = 0x29
DEFAULT_X = 29
DEFAULT_Y = 11
TARGET_PHASES = (1, 2)

_TILE_RE = re.compile(r"^\s*\(\s*(\d+)\s*,\s*(\d+)\s*\)\s*$")


def refuse_unsafe_path(path: Path) -> None:
    resolved = path.resolve(strict=False)
    for part in (*path.parts, *resolved.parts):
        if part.casefold() in ("roms", "devbuilds") or part.casefold().endswith(".yazeproj"):
            raise ValueError(f"refusing write targeting protected path segment '{part}': {path}")
    for forbidden in (
        LIVE_YAZEPROJ.resolve(strict=False),
        (REPO_ROOT / "Roms").resolve(strict=False),
        (REPO_ROOT / "DevBuilds").resolve(strict=False),
        (Path.home() / "src/hobby/oracle-of-secrets/Roms").resolve(strict=False),
    ):
        if resolved == forbidden or forbidden in resolved.parents:
            raise ValueError(f"refusing protected write target: {resolved}")


def _run_z3ed(z3ed_bin: Path, args: list[str]) -> dict:
    proc = subprocess.run([str(z3ed_bin), *args], capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(
            f"z3ed {' '.join(args)} failed (rc={proc.returncode}): {proc.stderr}\n{proc.stdout}"
        )
    idx = proc.stdout.find("{")
    if idx < 0:
        return {"raw": proc.stdout.strip()}
    return json.loads(proc.stdout[idx:])


def _list_sprites(z3ed_bin: Path, rom: Path, phase: int) -> list[dict]:
    data = _run_z3ed(
        z3ed_bin,
        [
            "overworld-list-sprites",
            f"--rom={rom}",
            f"--screen=0x{TARGET_MAP:02X}",
            f"--phase={phase}",
            "--format=json",
        ],
    )
    return data.get("Overworld Sprites", {}).get("sprites", [])


def _parse_tile(tile_str: str) -> tuple[int, int]:
    m = _TILE_RE.match(tile_str or "")
    if not m:
        raise ValueError(f"unexpected tile format: {tile_str!r}")
    return int(m.group(1)), int(m.group(2))


def stage_squirrel(
    base_rom: Path,
    out_rom: Path,
    *,
    x_tile: int = DEFAULT_X,
    y_tile: int = DEFAULT_Y,
    revert: bool = False,
    assemble: bool = False,
    z3ed_bin: Path = DEFAULT_Z3ED,
    asar_bin: Path = DEFAULT_ASAR,
) -> dict:
    refuse_unsafe_path(out_rom)
    if not base_rom.is_file():
        raise FileNotFoundError(f"base ROM not found: {base_rom}")

    out_rom.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(base_rom, out_rom)

    actions = []
    for phase in TARGET_PHASES:
        existing = _list_sprites(z3ed_bin, out_rom, phase)
        matches = [s for s in existing if int(s["sprite_id"], 16) == SPR_SQUIRREL]
        for entry in sorted(matches, key=lambda s: int(s["list_index"]), reverse=True):
            _run_z3ed(
                z3ed_bin,
                [
                    "overworld-remove-sprite",
                    f"--rom={out_rom}",
                    f"--screen=0x{TARGET_MAP:02X}",
                    f"--phase={phase}",
                    f"--index={int(entry['list_index'])}",
                    f"--expect-id=0x{SPR_SQUIRREL:02X}",
                    "--write",
                    "--allow-project-rom",
                    "--format=json",
                ],
            )
        if not revert:
            _run_z3ed(
                z3ed_bin,
                [
                    "overworld-add-sprite",
                    f"--rom={out_rom}",
                    f"--screen=0x{TARGET_MAP:02X}",
                    f"--phase={phase}",
                    f"--id=0x{SPR_SQUIRREL:02X}",
                    f"--x={x_tile}",
                    f"--y={y_tile}",
                    "--write",
                    "--allow-project-rom",
                    "--format=json",
                ],
            )
        after = _list_sprites(z3ed_bin, out_rom, phase)
        actions.append({
            "phase": phase,
            "sprite_count": len(after),
            "squirrel_tiles": [
                _parse_tile(s["tile"]) for s in after if int(s["sprite_id"], 16) == SPR_SQUIRREL
            ],
        })

    if assemble:
        assemble_private_rom(out_rom, z3ed_bin=z3ed_bin, asar_bin=asar_bin)

    return {
        "base_rom": str(base_rom),
        "out_rom": str(out_rom),
        "out_sha256": hashlib.sha256(out_rom.read_bytes()).hexdigest(),
        "map": f"0x{TARGET_MAP:02X}",
        "sprite_id": f"0x{SPR_SQUIRREL:02X}",
        "tile": [x_tile, y_tile],
        "revert": revert,
        "assembled": assemble,
        "actions": actions,
    }


def assemble_private_rom(
    staged_rom: Path,
    *,
    z3ed_bin: Path = DEFAULT_Z3ED,
    asar_bin: Path = DEFAULT_ASAR,
) -> None:
    refuse_unsafe_path(staged_rom)
    with tempfile.TemporaryDirectory(prefix="oos-stage-sq-") as tmp:
        td = Path(tmp)
        editable_copy = td / "editable.sfc"
        shutil.copy2(staged_rom, editable_copy)
        sym_path = td / "staged.sym"
        proj_dir = td / "proj"
        proj_dir.mkdir()
        src_proj = LIVE_YAZEPROJ / "project.yaze"
        rom_sha1 = hashlib.sha1(editable_copy.read_bytes()).hexdigest()
        spec_sha1 = hashlib.sha1(
            (REPO_ROOT / "Data/graphics/source_sprite_sheets.json").read_bytes()
        ).hexdigest()
        proj_text = re.sub(
            r"^source_spec_sha1=.*$",
            f"source_spec_sha1={spec_sha1}",
            re.sub(
                r"^expected_hash=.*$",
                f"expected_hash={rom_sha1}",
                src_proj.read_text(encoding="utf-8").replace(
                    "code_folder=../../../../src/hobby/oracle-of-secrets",
                    f"code_folder={REPO_ROOT}",
                ),
                flags=re.MULTILINE,
            ),
            flags=re.MULTILINE,
        )
        proj_file = proj_dir / "project.yaze"
        proj_file.write_text(proj_text, encoding="utf-8")
        for sub in ("assets", "project", "source-native"):
            (proj_dir / sub).symlink_to(LIVE_YAZEPROJ / sub)

        cache_dir = REPO_ROOT / ".cache"
        cache_dir.mkdir(exist_ok=True)
        subprocess.run(
            [sys.executable, "Scripts/Rooms/d4_water_rooms.py", "--derive-saved",
             "--root", ".", "--source", str(editable_copy),
             "--output", "Dungeons/generated", "--z3ed", str(z3ed_bin)],
            cwd=REPO_ROOT, check=True,
        )
        subprocess.run(
            [sys.executable, "Scripts/Generate/generate_water_fill_table.py",
             "--rom", str(editable_copy), "--count-width", "8",
             "--out-asm", "Dungeons/generated/water_fill_table.asm"],
            cwd=REPO_ROOT, check=True,
        )
        native_cmd = [
            sys.executable, "Scripts/Build/lyra_native_loaders.py",
            "--rom", str(editable_copy),
            "--constants", str(cache_dir / "special_overworld_reader_constants.asm"),
            "--build-cache", str(cache_dir),
            "--experimental-page-tile16",
            "--project-context", str(proj_file),
            "--z3ed", str(z3ed_bin),
        ]
        subprocess.run(native_cmd, cwd=REPO_ROOT, check=True)
        subprocess.run(
            [str(asar_bin), "--symbols=wla", f"--symbols-path={sym_path}",
             "Oracle_main.asm", str(staged_rom)],
            cwd=REPO_ROOT, check=True,
        )
        marker = cache_dir / "special_overworld_native_source.json"
        if marker.is_file():
            subprocess.run(
                [sys.executable, "Scripts/Build/lyra_native_loaders.py",
                 "--rom", str(editable_copy),
                 "--seal-compiled", str(staged_rom),
                 "--symbols", str(sym_path),
                 "--build-cache", str(cache_dir),
                 "--experimental-page-tile16",
                 "--project-context", str(proj_file),
                 "--z3ed", str(z3ed_bin)],
                cwd=REPO_ROOT, check=True,
            )
            if (cache_dir / "binaries/special-overworld-directory.bin").is_file():
                shutil.copy2(editable_copy, staged_rom)
                subprocess.run(
                    [str(asar_bin), "--symbols=wla", f"--symbols-path={sym_path}",
                     "Oracle_main.asm", str(staged_rom)],
                    cwd=REPO_ROOT, check=True,
                )
        shutil.copy2(sym_path, staged_rom.with_suffix(".sym"))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--base-rom", type=Path, required=True)
    ap.add_argument("--out-rom", type=Path, required=True)
    ap.add_argument("--x", type=int, default=DEFAULT_X)
    ap.add_argument("--y", type=int, default=DEFAULT_Y)
    ap.add_argument("--revert", action="store_true")
    ap.add_argument("--assemble", action="store_true")
    ap.add_argument("--z3ed", type=Path, default=DEFAULT_Z3ED)
    ap.add_argument("--asar", type=Path, default=DEFAULT_ASAR)
    args = ap.parse_args()
    res = stage_squirrel(
        args.base_rom,
        args.out_rom,
        x_tile=args.x,
        y_tile=args.y,
        revert=args.revert,
        assemble=args.assemble,
        z3ed_bin=args.z3ed,
        asar_bin=args.asar,
    )
    print(json.dumps(res, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

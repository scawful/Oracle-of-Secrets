#!/usr/bin/env python3
"""Stage verified Kalyxo Docks (`OW $30/$31`) ROM spriteset fixes onto an isolated copy.

Applies the scoped spriteset fix authorized for Wave 3 (`intro-docks-bugfix`):
  - `sprSet $3C` (`PC 0x005C47..0x005C4A`, `$00:DB57 + $3C * 4`):
      [$56, $57, $62, $63] -> [$4B, $57, $62, $56]
    which updates global OAM slots 0..3 for OW `$30/$31/$38/$39`:
      [$C9, $CA, $D5, $D6] -> [$BE, $CA, $D5, $C9]
    placing Shopkeeper/Ferryman (`$BE`) in Slot 0 for Ferryman (`$D0`) and moving
    Sea Zora (`$C9`) to Slot 3 (`$D6` blank sheet removed).

Does NOT touch Overworld `Map32`/`Tile16` terrain (`.yazeproj/rom` is already the
authoritative map source; `SH2-F5` Docks rain gating lives in `Overworld/ZSCustomOverworld.asm`).
Dry-run by default; refuses writes into `.yazeproj/`, `Roms/`, `DevBuilds/`,
main checkout, worktree checkout, `/Applications/`, or `~/.yaze/`.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any, Sequence

REPO_ROOT = Path(__file__).resolve().parents[2]
MAIN_CHECKOUT = Path("/Users/scawful/src/hobby/oracle-of-secrets")
LIVE_YAZEPROJ = Path("/Users/scawful/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj")

SPRITE_BLOCKSET_PC = 0x005B57
OW_SPR_GFX_PC = 0x007A41
SPRSET_3C_ID = 0x3C
SPRSET_3C_PC = SPRITE_BLOCKSET_PC + SPRSET_3C_ID * 4  # 0x005C47

SPRSET_3C_BEFORE = bytes((0x56, 0x57, 0x62, 0x63))
SPRSET_3C_AFTER = bytes((0x4B, 0x57, 0x62, 0x56))
EXPECTED_GLOBAL_BEFORE = [0xC9, 0xCA, 0xD5, 0xD6]
EXPECTED_GLOBAL_AFTER = [0xBE, 0xCA, 0xD5, 0xC9]
EXPECTED_SPRSET_3C_PARENTS = (0x30, 0x38)  # wide children $31, $39 inherit parent $30, $38

DEFAULT_OUTPUT_NAME = "staged_intro_docks.sfc"


def _is_relative_to(path: Path, ancestor: Path) -> bool:
    try:
        path.relative_to(ancestor)
        return True
    except ValueError:
        return False


def validate_safe_write_target(target: Path) -> Path:
    """Reject any path inside protected `.yazeproj`, `Roms/`, `DevBuilds/`, repo, or app roots."""
    resolved = target.expanduser().resolve(strict=False)
    for raw_or_resolved in (target.expanduser(), resolved):
        parts_lower = [part.lower() for part in raw_or_resolved.parts]
        if any(part == ".yazeproj" or part.endswith(".yazeproj") for part in parts_lower):
            raise PermissionError(f"Refusing protected .yazeproj target: {target}")
        if any(part in ("roms", "devbuilds") for part in parts_lower):
            raise PermissionError(f"Refusing protected ROM/DevBuilds target: {target}")

    protected_roots = (
        MAIN_CHECKOUT.resolve(strict=False),
        REPO_ROOT.resolve(strict=False),
        LIVE_YAZEPROJ.resolve(strict=False),
        Path("/Applications").resolve(strict=False),
        (Path.home() / ".yaze").resolve(strict=False),
        (Path.home() / ".local").resolve(strict=False),
    )
    for root in protected_roots:
        if _is_relative_to(resolved, root):
            raise PermissionError(f"Refusing protected path inside {root}: {target}")
    return resolved


def decode_sprset_global(raw4: bytes) -> list[int]:
    """Convert 4 raw SpriteBlockset bytes at `$00:DB57` to global sheet IDs."""
    return [(b + 0x73) & 0xFF if b else 0 for b in raw4]


def find_sprset_3c_owners(rom: bytes) -> list[dict[str, Any]]:
    """List every LW/DW Overworld (parent, phase) slot referencing `sprSet $3C`."""
    owners: list[dict[str, Any]] = []
    # 0..0x3F LW ph0 (+0x00), ph1 (+0x40), ph2 (+0x80 -> shares offset with DW $40..$7F at +0x80)
    for ph in (0, 1, 2):
        base = OW_SPR_GFX_PC + (ph * 0x40)
        limit = 0x40 if ph < 2 else 0x80
        for idx in range(limit):
            if ph == 2 and idx >= 0x40:
                area = idx
                label = f"dw:0x{area:02X}"
            else:
                area = idx
                label = f"lw:0x{area:02X}:p{ph}"
            if rom[base + idx] == SPRSET_3C_ID:
                owners.append({"area": area, "phase": ph, "label": label})
    return owners


def inspect_rom(rom_bytes: bytes) -> dict[str, Any]:
    """Validate ROM size, `sprSet $3C` preimage/postimage, and `sprSet $3C` owners."""
    if len(rom_bytes) < 0x100000:
        raise ValueError(f"Unexpected short ROM length: {len(rom_bytes)} bytes")

    cur_bytes = rom_bytes[SPRSET_3C_PC : SPRSET_3C_PC + 4]
    if cur_bytes == SPRSET_3C_BEFORE:
        state = "needs_patch"
    elif cur_bytes == SPRSET_3C_AFTER:
        state = "already_applied"
    else:
        raise ValueError(
            f"sprSet $3C preimage mismatch at 0x{SPRSET_3C_PC:06X}: "
            f"got {cur_bytes.hex()}, expected {SPRSET_3C_BEFORE.hex()} or {SPRSET_3C_AFTER.hex()}"
        )

    owners = find_sprset_3c_owners(rom_bytes)
    owner_areas = sorted({o["area"] for o in owners})
    unexpected = [a for a in owner_areas if a not in (0x30, 0x31, 0x38, 0x39)]
    if unexpected:
        raise ValueError(f"Unexpected areas referencing sprSet $3C: {[hex(a) for a in unexpected]}")
    for req in EXPECTED_SPRSET_3C_PARENTS:
        if req not in owner_areas:
            raise ValueError(f"Expected area 0x{req:02X} to reference sprSet $3C, owners={owners}")

    return {
        "sprset_id": f"0x{SPRSET_3C_ID:02X}",
        "pc_offset": f"0x{SPRSET_3C_PC:06X}",
        "state": state,
        "raw4_current": [f"0x{b:02X}" for b in cur_bytes],
        "global_current": [f"0x{g:02X}" for g in decode_sprset_global(cur_bytes)],
        "raw4_target": [f"0x{b:02X}" for b in SPRSET_3C_AFTER],
        "global_target": [f"0x{g:02X}" for g in decode_sprset_global(SPRSET_3C_AFTER)],
        "owners": owners,
    }


def plan_or_stage(
    rom_path: Path | None = None,
    *,
    stage_dir: Path | None = None,
    output_name: str = DEFAULT_OUTPUT_NAME,
    expected_sha256: str | None = None,
    overwrite: bool = False,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Inspect `--rom` (read-only) and optionally emit patched copy inside `--stage-dir`."""
    if stage_dir is not None:
        validate_safe_write_target(stage_dir)
        validate_safe_write_target(stage_dir / output_name)

    if rom_path is None:
        if stage_dir is not None and not dry_run:
            raise ValueError("--rom is required when staging to --stage-dir")
        return {
            "mode": "dry-run-static",
            "sprset_id": f"0x{SPRSET_3C_ID:02X}",
            "pc_offset": f"0x{SPRSET_3C_PC:06X}",
            "raw4_before": [f"0x{b:02X}" for b in SPRSET_3C_BEFORE],
            "raw4_after": [f"0x{b:02X}" for b in SPRSET_3C_AFTER],
            "global_before": [f"0x{g:02X}" for g in EXPECTED_GLOBAL_BEFORE],
            "global_after": [f"0x{g:02X}" for g in EXPECTED_GLOBAL_AFTER],
            "writes_performed": 0,
        }

    rom_bytes = rom_path.read_bytes()
    base_sha = hashlib.sha256(rom_bytes).hexdigest()
    if expected_sha256 is not None and base_sha != expected_sha256:
        raise ValueError(f"Input ROM sha256 {base_sha} != expected {expected_sha256}")

    insp = inspect_rom(rom_bytes)
    if stage_dir is None or dry_run:
        return {
            "mode": "dry-run",
            "rom": str(rom_path),
            "sha256_input": base_sha,
            "writes_performed": 0,
            **insp,
        }

    safe_dir = validate_safe_write_target(stage_dir)
    staged_path = validate_safe_write_target(safe_dir / output_name)
    if staged_path.resolve(strict=False) == rom_path.resolve(strict=False):
        raise PermissionError(f"Refusing in-place overwrite of --rom: {staged_path}")
    if staged_path.exists() and not overwrite:
        raise FileExistsError(f"Staged ROM already exists (pass --overwrite to replace): {staged_path}")

    buf = bytearray(rom_bytes)
    applied = insp["state"] == "needs_patch"
    if applied:
        buf[SPRSET_3C_PC : SPRSET_3C_PC + 4] = SPRSET_3C_AFTER

    safe_dir.mkdir(parents=True, exist_ok=True)
    staged_path.write_bytes(buf)

    staged_bytes = staged_path.read_bytes()
    if hashlib.sha256(rom_path.read_bytes()).hexdigest() != base_sha:
        raise RuntimeError("Input --rom SHA-256 mutated unexpectedly")

    post_insp = inspect_rom(staged_bytes)
    if post_insp["state"] != "already_applied":
        raise RuntimeError(f"Post-stage verification failed: {post_insp}")

    return {
        "mode": "stage",
        "rom": str(rom_path),
        "staged": str(staged_path),
        "sha256_input": base_sha,
        "sha256_staged": hashlib.sha256(staged_bytes).hexdigest(),
        "applied_patch": applied,
        "writes_performed": 1,
        **post_insp,
    }


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--rom", type=Path, default=None, help="Read-only input ROM path.")
    ap.add_argument("--stage-dir", type=Path, default=None, help="Safe non-repo, non-.yazeproj output directory.")
    ap.add_argument("--output-name", default=DEFAULT_OUTPUT_NAME, help="Output filename inside --stage-dir.")
    ap.add_argument("--dry-run", action="store_true", help="Inspect and validate without writing files (default when no --stage-dir).")
    ap.add_argument("--overwrite", action="store_true", help="Overwrite an existing staged ROM inside --stage-dir.")
    ap.add_argument("--expected-sha256", default=None, help="Optional expected SHA-256 of input --rom.")
    ap.add_argument("--json", action="store_true", help="Emit JSON output (always JSON; kept for CLI parity).")
    return ap.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    report = plan_or_stage(
        args.rom,
        stage_dir=args.stage_dir,
        output_name=args.output_name,
        expected_sha256=args.expected_sha256,
        overwrite=args.overwrite,
        dry_run=args.dry_run,
    )
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

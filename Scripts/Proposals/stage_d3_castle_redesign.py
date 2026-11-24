#!/usr/bin/env python3
"""Validate, dry-run, and stage the 6 guarded D3 Kalyxo Castle object plans onto a private ROM copy."""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

BASELINE_SHA256 = "9304017d631bc9d15815118041cc963c1c01cac16d905119989eab01b06944d2"

PLANS_DIR = Path(__file__).resolve().parents[1] / "Rooms" / "data" / "d3_castle"
DEFAULT_Z3ED = Path("/Users/scawful/.local/bin/z3ed")

ROOM_PLANS: tuple[tuple[int, str], ...] = (
    (0x59, "0x59_entry_sightline.json"),
    (0x56, "0x56_west_hall.json"),
    (0x55, "0x55_prison_escape.json"),
    (0x71, "0x71_basement_br.json"),
    (0x48, "0x48_tr_bridge.json"),
    (0x39, "0x39_preboss_throne.json"),
)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def assert_safe_target_rom(rom_path: Path, *, allow_live_rom: bool = False) -> None:
    if allow_live_rom:
        return
    resolved = rom_path.resolve()
    parts = set(resolved.parts)
    if (
        "Oracle-of-Secrets.yazeproj" in str(resolved)
        or "Roms" in parts
        or "DevBuilds" in parts
    ):
        raise ValueError(
            f"Refusing to write protected live/shared ROM path without --allow-live-rom: {resolved}"
        )


def resolve_z3ed(explicit: Path | None) -> Path:
    if explicit is not None:
        return explicit
    which = shutil.which("z3ed")
    if which:
        return Path(which)
    if DEFAULT_Z3ED.is_file():
        return DEFAULT_Z3ED
    raise FileNotFoundError("Unable to locate z3ed binary; pass --z3ed")


def run_plan(
    z3ed_bin: Path,
    rom_path: Path,
    room_id: int,
    plan_path: Path,
    *,
    write: bool = False,
) -> dict[str, Any]:
    cmd = [
        str(z3ed_bin),
        "dungeon-apply-object-plan",
        f"--room=0x{room_id:02X}",
        f"--object-plan={plan_path}",
        f"--rom={rom_path}",
        "--format=json",
    ]
    if write:
        cmd.append("--write")
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(
            f"z3ed failed for 0x{room_id:02X} ({plan_path.name}) write={write}: "
            f"{res.stderr.strip() or res.stdout.strip()}"
        )
    return json.loads(res.stdout) if res.stdout.strip() else {}


def _write_rebased_plan(src_plan: Path, dst_plan: Path, target_sha256: str) -> Path:
    plan_data = json.loads(src_plan.read_text(encoding="utf-8"))
    plan_data["rom_sha256"] = target_sha256
    dst_plan.write_text(json.dumps(plan_data, indent=2) + "\n", encoding="utf-8")
    return dst_plan


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline-rom", required=True, type=Path, help="Input baseline ROM copy in scratch")
    parser.add_argument("--out-rom", type=Path, help="Output staged ROM copy in scratch (required unless --dry-run-only)")
    parser.add_argument("--dry-run-only", action="store_true", help="Validate plans against baseline without writing --out-rom")
    parser.add_argument("--rebase-sha256", action="store_true", help="Rebase plan rom_sha256 to target ROM during dry-run/staging")
    parser.add_argument("--allow-live-rom", action="store_true", help="Allow writing under Oracle-of-Secrets.yazeproj, Roms/, or DevBuilds/")
    parser.add_argument("--z3ed", type=Path, default=None, help="Path to z3ed binary")
    parser.add_argument("--json", action="store_true", help="Print JSON summary")
    args = parser.parse_args(argv)

    if not args.dry_run_only and args.out_rom is None:
        parser.error("--out-rom is required unless --dry-run-only is set")
    if not args.baseline_rom.is_file():
        raise FileNotFoundError(f"Baseline ROM not found: {args.baseline_rom}")
    if args.out_rom is not None:
        assert_safe_target_rom(args.out_rom, allow_live_rom=args.allow_live_rom)
        if not args.dry_run_only and args.out_rom.resolve() == args.baseline_rom.resolve():
            raise ValueError(f"Refusing to overwrite --baseline-rom in place: {args.out_rom}")

    z3ed_bin = resolve_z3ed(args.z3ed)
    in_sha = sha256_file(args.baseline_rom)
    if in_sha != BASELINE_SHA256 and not args.json:
        print(f"INFO: baseline ROM sha256 {in_sha} != historical {BASELINE_SHA256}")

    # 1. Dry-run every plan independently against the unmodified baseline ROM.
    dry_run_results: list[dict[str, Any]] = []
    with tempfile.TemporaryDirectory(prefix="d3_dryrun_") as dry_tmp:
        dry_dir = Path(dry_tmp)
        for room_id, fname in ROOM_PLANS:
            plan_path = PLANS_DIR / fname
            use_plan = (
                _write_rebased_plan(plan_path, dry_dir / fname, in_sha)
                if (args.rebase_sha256 or not args.dry_run_only)
                else plan_path
            )
            res = run_plan(z3ed_bin, args.baseline_rom, room_id, use_plan, write=False)
            dry_run_results.append({"room": f"0x{room_id:02X}", "plan": fname, "result": res})
            if not args.json:
                print(f"[dry-run] 0x{room_id:02X} ({fname}): OK -> {res.get('status', res.get('preflight_status', 'valid'))}")

    if sha256_file(args.baseline_rom) != in_sha:
        raise AssertionError(f"Dry-run unexpectedly mutated baseline ROM: {args.baseline_rom}")

    if args.dry_run_only:
        if args.json:
            print(json.dumps({
                "mode": "dry-run",
                "baseline_rom": str(args.baseline_rom),
                "baseline_sha256": in_sha,
                "plans": dry_run_results,
            }, indent=2))
        return 0

    assert args.out_rom is not None
    # 2. Sequentially apply all plans onto a private scratch output copy.
    args.out_rom.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(args.baseline_rom, args.out_rom)

    write_results: list[dict[str, Any]] = []
    with tempfile.TemporaryDirectory(prefix="d3_stage_") as tmp:
        tmp_dir = Path(tmp)
        for room_id, fname in ROOM_PLANS:
            cur_sha = sha256_file(args.out_rom)
            tmp_plan = _write_rebased_plan(PLANS_DIR / fname, tmp_dir / fname, cur_sha)
            res = run_plan(z3ed_bin, args.out_rom, room_id, tmp_plan, write=True)
            write_results.append({"room": f"0x{room_id:02X}", "plan": fname, "result": res})
            if not args.json:
                print(f"[write]   0x{room_id:02X} ({fname}): OK -> {res.get('write_status', res.get('status', 'written'))}")

    out_sha = sha256_file(args.out_rom)
    if args.json:
        print(json.dumps({
            "mode": "write",
            "baseline_rom": str(args.baseline_rom),
            "baseline_sha256": in_sha,
            "out_rom": str(args.out_rom),
            "out_sha256": out_sha,
            "plans": write_results,
        }, indent=2))
    else:
        print(f"Staged ROM: {args.out_rom} (sha256={out_sha})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

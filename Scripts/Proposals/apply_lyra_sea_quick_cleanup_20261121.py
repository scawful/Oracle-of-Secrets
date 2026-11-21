#!/usr/bin/env python3
"""Automated Lyra Sea ($80-$BF) quick-cleanup proposal script (2026-11-21).

Applies targeted, low-risk rev5 OOSOW192 fixes across Lyra Sea & cross-world seams:
  1. Seam errors (10 pairs: 6 intra-SW + 4 cross-world):
     - Cross-world: 0x1F<->0x98 (edits 0x1F only), 0x2F<->0xA8 (edits 0xA8 only),
       0x37<->0xB0, 0x3F<->0xB8 (edits 0xB8 only).
     - Intra-SW: 0x8A<->0x92, 0x98<->0xA0 (edits 0xA0 only), 0xA8<->0xB0,
       0xA9<->0xB1, 0xB1<->0xB2, 0xB9<->0xBA.
  2. INT-002 ledge-into-solid traps (5 maps):
     - 0x81 (17,21 & 21..25,21), 0x91 (21,5..8), 0xB0 (17..18,5),
       0xB1 (28..29,14 & 28..29,24), 0xB9 (9..10,7; 14..21,10; 22..26,13).
  3. Mosaic parent/child parity:
     - Child 0x82, 0x8A (parent 0x81 mosaic=01), Child 0x8B (parent 0x83 mosaic=01).

Strict ownership boundaries (0 conflicts with @docks-intro-doors):
  - NEVER touches SW 0x90/0x98, SW 0xAB (19,16), 0xB5/0xBD g8, Child 0x89 spr_pal,
    Pit[0..4], or SW 0x80 day/night sprites.
  - Leaves optional $93-$9F layout polish and SPR-004 recommendations unapplied and
    prints/records them separately.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import struct
import subprocess
import sys
from pathlib import Path

sys.dont_write_bytecode = True

REPO = Path(__file__).resolve().parents[2]
for _rel in ("Scripts/Build", "Scripts/Tools", "Scripts/Overworld"):
    _p = str(REPO / _rel)
    if _p not in sys.path:
        sys.path.insert(0, _p)

import check_overworld_seams as cos  # noqa: E402
import check_tile16_pins as ctp  # noqa: E402
import lyra_native_loaders as lnl  # noqa: E402
import scene_intent_common as sic  # noqa: E402

DEFAULT_SOURCE_ROM = Path(
    "/Users/scawful/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/rom"
)

FORBIDDEN_TILE_MAPS = frozenset({0x90, 0x98})
FORBIDDEN_COORDS = frozenset({(0xAB, 19, 16)})

# Each entry: (tag, map_id, x, y, new_tile16)
TILE_PLAN: list[tuple[str, int, int, int, int]] = []


def _add_rect(tag: str, map_id: int, xs, ys, tid: int) -> None:
    for y in ys:
        for x in xs:
            TILE_PLAN.append((tag, map_id, x, y, tid))


# --- 1. Cross-world seams ---
# 0x1F <-> 0x98 (edit ONLY 0x1F; 0x98 is untouched)
_add_rect("seam_0x1F_0x98", 0x1F, (31,), range(0, 22), 0x0D5)
_add_rect("seam_0x1F_0x98", 0x1F, (31,), (31,), 0x11C)

# 0x2F <-> 0xA8 + 0xA8 <-> 0xB0 (x=0)
_add_rect("seam_0x2F_0xA8", 0xA8, (0,), range(0, 8), 0x152)
_add_rect("seam_0x2F_0xA8", 0xA8, (0,), (8,), 0x16B)
_add_rect("seam_0x2F_0xA8", 0xA8, (0,), (17,), 0x11C)
_add_rect("seam_0x2F_0xA8_0xB0", 0xA8, (0,), range(18, 32), 0x152)

# 0x37 <-> 0xB0
_add_rect("seam_0x37_0xB0", 0x37, (31,), range(0, 22), 0x152)
_add_rect("seam_0x37_0xB0", 0xB0, (0,), range(22, 26), 0x53E)
_add_rect("seam_0x37_0xB0", 0x37, (30, 31), (29,), 0x16B)
_add_rect("seam_0x37_0xB0", 0x37, (30, 31), (30,), 0x158)

# 0x3F <-> 0xB8 (edit ONLY 0xB8 x=0)
_add_rect("seam_0x3F_0xB8", 0xB8, (0,), (7, 8, 9), 0x539)
_add_rect("seam_0x3F_0xB8", 0xB8, (0,), (15,), 0x53E)
TILE_PLAN.extend([
    ("seam_0x3F_0xB8", 0xB8, 0, 19, 0x31A),
    ("seam_0x3F_0xB8", 0xB8, 0, 20, 0x0C9),
    ("seam_0x3F_0xB8", 0xB8, 0, 21, 0x345),
])

# --- 2. Intra-SW seams ---
# 0x8A <-> 0x92 (keep 0x8A (31,31) == 0x0CE so 0x8A<->0x8B stays unbroken)
_add_rect("seam_0x8A_0x92", 0x8A, (30,), (31,), 0x034)
_add_rect("seam_0x8A_0x92", 0x92, (31,), (0,), 0x158)

# 0x98 <-> 0xA0 (edit 0xA0 + 0x27 corner only; 0x98 is untouched, 0x27<->0xA0 stays clean)
_add_rect("seam_0x98_0xA0", 0x27, (31,), (0,), 0x1C2)
_add_rect("seam_0x98_0xA0", 0xA0, (0, 1, 2), (0,), 0x1C2)
_add_rect("seam_0x98_0xA0", 0xA0, range(3, 10), (0,), 0x034)
_add_rect("seam_0x98_0xA0", 0xA0, (10,), (0,), 0x539)
_add_rect("seam_0x98_0xA0", 0xA0, range(3, 11), (1, 2), 0x034)

# 0xA8 <-> 0xB0 (x=29..31) & 0xA9 <-> 0xB1 (x=0..2, 4, 21..31)
_add_rect("seam_0xA8_0xB0", 0xA8, (29, 30, 31), (31,), 0x1C2)
_add_rect("seam_0xA9_0xB1", 0xA9, (0, 1, 2), (31,), 0x1C2)
_add_rect("seam_0xA9_0xB1", 0xB1, (4,), (0,), 0x152)
_add_rect("seam_0xA9_0xB1", 0xA9, range(21, 32), (31,), 0x1C2)

# 0xB1 <-> 0xB2
_add_rect("seam_0xB1_0xB2", 0xB2, (0,), (2,), 0x3A6)

# 0xB9 <-> 0xBA
_add_rect("seam_0xB9_0xBA", 0xBA, (0,), (21, 22, 23), 0x2BC)
_add_rect("seam_0xB9_0xBA", 0xB9, (31,), (24,), 0xF83)
_add_rect("seam_0xB9_0xBA", 0xBA, (0,), (24, 25, 26, 27), 0xC80)

# --- 3. INT-002 ledge-into-solid fixes ---
_add_rect("int002_0x81", 0x81, (17, 21, 22, 23, 24, 25), (21,), 0x03C)
_add_rect("int002_0x91", 0x91, (21,), (5, 6, 7, 8), 0x53E)
_add_rect("int002_0xB0", 0xB0, (17, 18), (5,), 0x303)
_add_rect("int002_0xB1", 0xB1, (28, 29), (14,), 0x303)
_add_rect("int002_0xB1", 0xB1, (28, 29), (24,), 0x16A)
_add_rect("int002_0xB9", 0xB9, (9, 10), (7,), 0x16A)
_add_rect("int002_0xB9", 0xB9, range(14, 22), (10,), 0x16A)
_add_rect("int002_0xB9", 0xB9, range(22, 27), (13,), 0x16A)

# (child_map, expected_parent, target_mosaic)
MOSAIC_FIXES: tuple[tuple[int, int, int], ...] = (
    (0x82, 0x81, 0x01),
    (0x8A, 0x81, 0x01),
    (0x8B, 0x83, 0x01),
)

OPTIONAL_RECOMMENDATIONS: list[dict[str, str]] = [
    {
        "id": "SW-93-9F",
        "scope": "SW $93-$9F",
        "summary": (
            "Unfinished/unpolished cliff and coast transition screens in the $93-$9F band "
            "require deliberate designer layout decisions rather than automated border patching."
        ),
    },
    {
        "id": "SPR-004",
        "scope": "SW $80-$BF sprite day/night parity",
        "summary": (
            "Audit remaining SPR-004 day/night palette & phase roster mismatches across "
            "$80-$BF separately (preserving @docks-intro-doors Child $89 spr_pal and $80 sprites)."
        ),
    },
]


def _refuse_if_unsafe_direct_path(path: Path) -> None:
    resolved = str(path.resolve()).lower()
    if (
        ".yazeproj" in resolved
        or "/roms/" in resolved
        or resolved.endswith("/roms")
        or "/devbuilds/" in resolved
        or resolved.endswith("/devbuilds")
    ):
        raise SystemExit(
            f"Refusing direct write to protected project/shared ROM path: {path}. "
            "Pass --dry-run, --stage-dir DIR, or a disposable /tmp ROM path."
        )


def _validate_ownership_guards() -> None:
    for tag, map_id, x, y, _tid in TILE_PLAN:
        if map_id in FORBIDDEN_TILE_MAPS:
            raise AssertionError(f"Ownership violation ({tag}): forbidden map 0x{map_id:02X}")
        if (map_id, x, y) in FORBIDDEN_COORDS:
            raise AssertionError(f"Ownership violation ({tag}): forbidden coord 0x{map_id:02X} ({x},{y})")


def _parse_exclude_maps(raw: str | None) -> frozenset[int]:
    if not raw:
        return frozenset()
    out: set[int] = set()
    for token in raw.split(","):
        tok = token.strip()
        if not tok:
            continue
        out.add(int(tok, 16) if tok.lower().startswith("0x") else int(tok, 16))
    return frozenset(out)


def plan_changes(
    rom_bytes: bytes,
    *,
    exclude_maps: frozenset[int] | set[int] = frozenset(),
) -> dict:
    """Compute exact tile and mosaic changes against rom_bytes without mutating it."""
    _validate_ownership_guards()
    excluded = frozenset(exclude_maps)
    ctx = cos.OverworldContext(rom_bytes)
    nt = ctp._native_table_addresses(rom_bytes)[1]
    grids: dict[int, list[list[int]]] = {}

    tile_diffs: list[dict] = []
    seen_coords: dict[tuple[int, int, int], dict] = {}
    for tag, map_id, x, y, after in TILE_PLAN:
        if map_id in excluded:
            continue
        if map_id not in grids:
            grids[map_id] = ctx.screen_grid(map_id)
        before = grids[map_id][y][x]
        if before == after:
            continue
        entry = {
            "tag": tag,
            "map_id": f"0x{map_id:02X}",
            "map_int": map_id,
            "x": x,
            "y": y,
            "before": f"0x{before:03X}",
            "after": f"0x{after:03X}",
            "after_int": after,
        }
        seen_coords[(map_id, x, y)] = entry

    tile_diffs = list(seen_coords.values())

    mosaic_diffs: list[dict] = []
    for child, expected_parent, target in MOSAIC_FIXES:
        if child in excluded:
            continue
        parent = rom_bytes[nt["parent"] + child]
        if parent != expected_parent:
            raise RuntimeError(
                f"Unexpected parent for child 0x{child:02X}: got 0x{parent:02X}, expected 0x{expected_parent:02X}"
            )
        parent_mosaic = rom_bytes[nt["mosaic"] + parent]
        before = rom_bytes[nt["mosaic"] + child]
        if parent_mosaic != target:
            raise RuntimeError(
                f"Parent 0x{parent:02X} mosaic is 0x{parent_mosaic:02X}, expected 0x{target:02X}"
            )
        if before != target:
            mosaic_diffs.append({
                "child": f"0x{child:02X}",
                "child_int": child,
                "parent": f"0x{parent:02X}",
                "before": f"0x{before:02X}",
                "after": f"0x{target:02X}",
                "after_int": target,
            })

    return {
        "in_sha256": hashlib.sha256(rom_bytes).hexdigest(),
        "excluded_maps": [f"0x{m:02X}" for m in sorted(excluded)],
        "tile_writes": tile_diffs,
        "mosaic_updates": mosaic_diffs,
        "optional_recommendations": OPTIONAL_RECOMMENDATIONS,
    }


def _flush_tile_writes_via_z3ed(rom_path: Path, tile_writes: list[dict]) -> int:
    if not tile_writes:
        return 0
    rom = rom_path.read_bytes()
    nt = ctp._native_table_addresses(rom)[1]
    collapsed: dict[tuple[int, int, int], int] = {}
    for w in tile_writes:
        map_id = w["map_int"]
        lx, ly = w["x"], w["y"]
        parent = sic.area_parent_id(rom, map_id) if map_id < 0xA0 else rom[nt["parent"] + map_id]
        gx = lx + (32 if (map_id - parent) % 8 == 1 else 0)
        gy = ly + (32 if (map_id - parent) // 8 == 1 else 0)
        collapsed[(parent, gx, gy)] = w["after_int"]

    z3ed = sic.find_z3ed_bin()
    if z3ed is None:
        raise RuntimeError("z3ed binary not found")
    for (parent, gx, gy), tid in collapsed.items():
        proc = subprocess.run(
            [
                str(z3ed),
                "overworld-set-tile",
                f"--rom={rom_path}",
                f"--map=0x{parent:02X}",
                f"--x={gx}",
                f"--y={gy}",
                f"--tile=0x{tid:04X}",
                "--write",
                "--allow-lyra-layout-writes",
            ],
            capture_output=True,
            text=True,
        )
        if proc.returncode != 0:
            raise RuntimeError(
                f"z3ed overworld-set-tile failed at parent 0x{parent:02X} ({gx},{gy}) -> 0x{tid:04X}:\n"
                f"{proc.stdout}\n{proc.stderr}"
            )
    return len(collapsed)


def apply_cleanup(
    source_rom: Path,
    *,
    dry_run: bool = False,
    stage_dir: Path | None = None,
    exclude_maps: frozenset[int] | set[int] = frozenset(),
) -> tuple[dict, Path | None]:
    """Plan and optionally write Lyra Sea quick cleanup fixes to stage_dir or disposable source_rom."""
    rom_bytes = source_rom.read_bytes()
    plan = plan_changes(rom_bytes, exclude_maps=exclude_maps) if exclude_maps else plan_changes(rom_bytes)
    plan["source_rom"] = str(source_rom)
    plan["dry_run"] = dry_run

    if dry_run:
        return plan, None

    if stage_dir is not None:
        stage_dir.mkdir(parents=True, exist_ok=True)
        out_name = source_rom.name if source_rom.suffix else "oos_lyra_cleanup.sfc"
        target_rom = stage_dir / out_name
        _refuse_if_unsafe_direct_path(target_rom)
        if source_rom.resolve() != target_rom.resolve():
            shutil.copy2(source_rom, target_rom)
    else:
        _refuse_if_unsafe_direct_path(source_rom)
        target_rom = source_rom

    plan["target_rom"] = str(target_rom)

    if plan["mosaic_updates"]:
        rom = bytearray(target_rom.read_bytes())
        raw_dir = bytes(rom[lnl.DIRECTORY_PC : lnl.DIRECTORY_PC + lnl.DIRECTORY_SIZE])
        if not raw_dir.startswith(lnl.MAGIC):
            raise RuntimeError("Target ROM does not have an OOSOW192 native directory at PC 0x147000")
        revision = struct.unpack_from("<H", raw_dir, 8)[0]
        capacity, tail_actor_bank, entries_map = lnl.read_native_directory(
            bytes(rom), experimental_page_tile16=True
        )
        nt = ctp._native_table_addresses(bytes(rom))[1]
        for mu in plan["mosaic_updates"]:
            cid = mu["child_int"]
            val = mu["after_int"]
            rom[nt["mosaic"] + cid] = val
            if cid < 0xA0:
                rom[0x140200 + cid] = val

        dir_entries = [(eid, addr, rows) for eid, (addr, rows) in entries_map.items()]
        new_dir = lnl._encode_native_directory(
            bytes(rom),
            dir_entries,
            tail_actor_bank=tail_actor_bank,
            capacity=capacity,
            revision=revision,
        )
        rom[lnl.DIRECTORY_PC : lnl.DIRECTORY_PC + lnl.DIRECTORY_SIZE] = new_dir
        lnl.read_native_directory(bytes(rom), experimental_page_tile16=True)
        target_rom.write_bytes(rom)

    flushed = _flush_tile_writes_via_z3ed(target_rom, plan["tile_writes"])
    lnl.read_native_directory(target_rom.read_bytes(), experimental_page_tile16=True)
    plan["flushed_unique_tiles"] = flushed
    plan["out_sha256"] = hashlib.sha256(target_rom.read_bytes()).hexdigest()
    return plan, target_rom


def _verify_staged(rom_path: Path) -> dict:
    z3ed = sic.find_z3ed_bin()
    if z3ed is None:
        raise RuntimeError("z3ed binary not found")
    val = subprocess.run(
        [str(z3ed), "overworld-validate", f"--rom={rom_path}", "--include-tail", "--check-tile16"],
        capture_output=True,
        text=True,
        check=True,
    )
    seams = cos.audit_overworld_seams(rom_path.read_bytes())
    target_pairs = {
        (0x1F, 0x98), (0x2F, 0xA8), (0x37, 0xB0), (0x3F, 0xB8),
        (0x8A, 0x92), (0x98, 0xA0), (0xA8, 0xB0), (0xA9, 0xB1),
        (0xB1, 0xB2), (0xB9, 0xBA),
    }
    remaining = [
        f"{e['map_a']}<->{e['map_b']}:{e['error_tile_count']}"
        for e in seams["seam_errors"]
        if (e["map_a_int"], e["map_b_int"]) in target_pairs
    ]
    return {
        "z3ed_validate_rc": val.returncode,
        "seam_error_pair_count": seams["seam_error_pair_count"],
        "total_seam_error_tiles": seams["total_seam_error_tiles"],
        "remaining_target_seam_errors": remaining,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--rom", type=Path, default=DEFAULT_SOURCE_ROM, help="Source ROM (never mutated if --dry-run or --stage-dir)")
    ap.add_argument("--dry-run", action="store_true", help="Inspect planned edits and recommendations without writing")
    ap.add_argument("--stage-dir", type=Path, default=None, help="Copy source ROM to DIR and apply fixes safely inside DIR")
    ap.add_argument("--out-json", type=Path, default=None, help="Optional JSON receipt output path")
    ap.add_argument("--verify", action="store_true", help="Run z3ed overworld-validate and seam checks on staged output")
    ap.add_argument("--exclude-maps", default="", help="Comma-separated hex map IDs to skip (e.g. Yaze-edited maps)")
    args = ap.parse_args(argv)

    exclude_maps = _parse_exclude_maps(args.exclude_maps)
    plan, target = apply_cleanup(
        args.rom,
        dry_run=args.dry_run,
        stage_dir=args.stage_dir,
        exclude_maps=exclude_maps,
    )
    if args.verify and target is not None:
        plan["verification"] = _verify_staged(target)
    if args.out_json is not None:
        args.out_json.parent.mkdir(parents=True, exist_ok=True)
        args.out_json.write_text(json.dumps(plan, indent=2) + "\n")

    mode = "DRY-RUN" if args.dry_run else "APPLIED"
    print(f"[{mode}] tile_writes={len(plan['tile_writes'])} mosaic_updates={len(plan['mosaic_updates'])}")
    if target is not None:
        print(f"  staged_rom: {target} (sha256={plan['out_sha256'][:16]})")
    if "verification" in plan:
        print(f"  verify: {plan['verification']}")
    print("  Optional follow-ups (intentionally NOT auto-applied):")
    for rec in plan["optional_recommendations"]:
        print(f"    - {rec['id']} ({rec['scope']}): {rec['summary']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

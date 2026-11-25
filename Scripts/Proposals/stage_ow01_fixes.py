#!/usr/bin/env python3
"""OW-01 private-ROM stager: Special-OW seams, P1-1 Pool sync, arrivals, alcoves.

Never writes live `Oracle-of-Secrets.yazeproj/rom`, shared `Roms/`, or DevBuilds.
Default `--plan` is read-only. `--apply` requires an explicit private output path.

Scoped deliverables (Batch-First; Integrator owns combined build + Mesen2):
  1. Special-OW seam tile recipes (live 4 remaining; base historical 9/10).
  2. W2-02..W2-06 recessed-alcove attestation + base Windmill flat-wall recipe.
  3. P1-1 Pool ActualScreenID_New ($A0-$BF) sync from native parent table.
  4. Base-ROM EXIT 0x4E disable + ENT #45 remap (already present on live).
  5. LW $31 warp-corner static attestation + $60-$6D Tile16 read-copy diagnosis.
  6. Planned Boat/Soaring cache landing nudges (ASM sources outside this lease).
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
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "Scripts" / "Build"), str(ROOT / "Scripts" / "Tools")]

import check_overworld_seams as cos  # noqa: E402
import scene_intent_common as sic  # noqa: E402

POOL_ACTUAL_SCREEN_PC = 0x140998  # $288998
POOL_BG_PC = 0x140000
POOL_MAIN_PAL_PC = 0x140160
POOL_OVERLAY_PC = 0x140340
POOL_GFX_PC = 0x140480
EXIT_YP_PC = 0x16051
EXIT_XP_PC = 0x160EF
ENT_SCR_PC = 0x0DB96F
ENT_TILE_PC = 0x0DBA71
ENT_ID_PC = 0x0DBB73

# Live authoring seam recipes use physical screen_grid 32x32 coords (z3ed --map).
# Prefer leased-map edits; neighbor maps need --allow-neighbor-maps.
LIVE_SEAM_TILE_EDITS: list[dict[str, Any]] = [
    # 0x98 <-> 0x99 @ y=30:
    # - Live authoring ROM: $98 east is solid 0x1EA, $99 west is 0x827 -> patch $99 to 0x1EA.
    # - Base ROM (oos168.sfc): $98 east is 0x2C3 and $99 west is 0x2C3 (already clean).
    {
        "id": "seam-98-99-y30",
        "map": 0x99,
        "x": 0,
        "y": 30,
        "before": 0x827,
        "after": 0x1EA,
        "clean_tiles": (0x2C3,),
        "pair": (0x98, 31, 30),
        "why": "Clear walkable_into_solid on $98<$99 at row 30 (lease map $99).",
    },
]

# Neighbor-map recipes (Integrator / --allow-neighbor-maps). Not applied by default.
# Wide $A0 parent coords: $A1 screen (x,y) == parent (32+x, y). Never pass --map=$A1
# alone for north-lip writes — z3ed remaps child (0,0) onto parent (0,0).
NEIGHBOR_SEAM_TILE_EDITS: list[dict[str, Any]] = [
    # NW corner must satisfy both $98 south (walkable) and $27 east (W/W/S/S) → 0x1C2.
    {"id": "seam-a0-nw-corner", "map": 0xA0, "x": 0, "y": 0, "before": 0x0D5, "after": 0x1C2,
     "why": "Clear $98<$A0 @0 and CW $27<$A0 @0 with mixed W/W/S/S Tile16 0x1C2."},
    # x=10 south of $98 is 0x2AB (L/S/W/S); mirror it on $A0 north.
    {"id": "seam-98-a0-x10", "map": 0xA0, "x": 10, "y": 0, "before": 0x0C8, "after": 0x2AB,
     "why": "Clear $98<$A0 @10 by mirroring 0x2AB."},
    *[{"id": f"seam-98-a0-x{x}", "map": 0xA0, "x": x, "y": 0, "before": None, "after": 0x034,
       "why": "Clear $98<$A0 walkable_into_solid with beach 0x034."}
      for x in list(range(1, 10)) + list(range(17, 32))],
    # $99<$A1: open parent $A0 east-half north lip (x=32..35).
    *[{"id": f"seam-99-a1-px{32+x}", "map": 0xA0, "x": 32 + x, "y": 0, "before": None, "after": 0x034,
       "why": "Clear $99<$A1 via Wide parent $A0 (32+x,0) beach open."}
      for x in range(0, 4)],
]

# Base-ROM Windmill flat wall -> 2-row recessed mouth using live Tile16 IDs.
BASE_WINDMILL_ALCOVE: list[dict[str, Any]] = [
    {"id": "w2-06-windmill-door-l", "map": 0x63, "x": 47, "y": 6, "after": 0x0FE6,
     "why": "W2-06 DW Windmill door face (left)."},
    {"id": "w2-06-windmill-door-c", "map": 0x63, "x": 48, "y": 6, "after": 0x0FE7,
     "why": "W2-06 DW Windmill door face (center)."},
    {"id": "w2-06-windmill-door-r", "map": 0x63, "x": 49, "y": 6, "after": 0x0FE8,
     "why": "W2-06 DW Windmill door face (right)."},
    {"id": "w2-06-windmill-mouth-l", "map": 0x63, "x": 47, "y": 7, "after": 0x0FEB,
     "why": "W2-06 recessed walkable mouth row."},
    {"id": "w2-06-windmill-mouth-c", "map": 0x63, "x": 48, "y": 7, "after": 0x0FEC,
     "why": "W2-06 recessed walkable mouth row."},
    {"id": "w2-06-windmill-mouth-r", "map": 0x63, "x": 49, "y": 7, "after": 0x0FEB,
     "why": "W2-06 recessed walkable mouth row."},
]

# Out-of-lease ASM landing nudges for Integrator (documented only).
ASM_CACHE_NUDGES: list[dict[str, Any]] = [
    {
        "id": "boat-cache-1-99",
        "file": "Data/overworld/kalyxo_boat_placements.asm",
        "label": "Boat_IslandCache",
        "from_tile": [23, 20],
        "to_tile": [23, 19],
        "note": "Land on plank Tile16 $085E (23,19) instead of deep water (23,20) on base terrain.",
    },
    {
        "id": "soaring-cache-2-99",
        "file": "Items/special_soaring.asm",
        "label": "SpecialSoaring_Caches[$99]",
        "from_tile": [9, 18],
        "to_tile": [9, 17],
        "note": "Nudge Y/X landing onto walkable quay tile north of deep water.",
    },
    {
        "id": "abyss-soaring-cache-1-63",
        "file": "Items/special_soaring.asm",
        "label": "AbyssSoaring_Caches[$63]",
        "from_tile": [46, 10],
        "to_tile": [47, 8],
        "note": "Land on Windmill plaza south of door mouth; was blocked/deep on some builds.",
    },
]


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def is_protected_rom(path: Path) -> bool:
    r = path.resolve()
    parts_l = [p.lower() for p in r.parts]
    parts = set(parts_l)
    joined = "/".join(parts_l)
    if "oracle-of-secrets.yazeproj" in parts and r.name == "rom":
        return True
    if r.parent.name.lower() == "roms" and r.suffix.lower() in {".sfc", ".smc"}:
        # Shared checkout, worktree, or Documents Roms trees
        if any("oracle-of-secrets" in p or "oracleofsecrets" in p for p in parts_l):
            return True
    if "devbuilds" in parts or "/devbuilds/" in joined:
        return True
    return False


def find_z3ed() -> str:
    for cand in (Path.home() / ".local" / "bin" / "z3ed", shutil.which("z3ed")):
        if cand and Path(cand).is_file():
            return str(cand)
    raise RuntimeError("z3ed binary not found")


def diagnose_60_6d(rom: bytes) -> dict[str, Any]:
    """Explain why OW $60-$6D Tile16s fail on some read copies."""
    ctx = cos.OverworldContext(rom)
    rows: list[dict[str, Any]] = []
    for m in range(0x60, 0x6E):
        parent, sz, grid = ctx.area_grid(m)
        uniq = {t for row in grid for t in row}
        high = sum(1 for t in uniq if t >= 0x800)
        sheets = list(rom[POOL_GFX_PC + m * 8 : POOL_GFX_PC + m * 8 + 8])
        rows.append({
            "map": f"0x{m:02X}",
            "parent": f"0x{parent:02X}",
            "size": sz,
            "unique_tile16": len(uniq),
            "tile16_ge_0x800": high,
            "pool_gfx_sheets": sheets,
            "identical_to_parent_map": (
                parent != m and {t for row in grid for t in row}
                == {t for row in ctx.area_grid(parent)[2] for t in row}
            ),
        })
    return {
        "summary": (
            "$60/$61 are Large children of $58 (bit-identical map32). "
            "$63/$64/$6B/$6C load sheets $F7/$F8 (247/248); read copies that skip "
            "OOSG window / expanded Tile16 banks show blank or garbage CHR for those "
            "high Tile16 IDs. $62/$65/$6A/$6D use the narrower $34/$3F sheet pair."
        ),
        "maps": rows,
        "fix_hint": (
            "Open read copies through the native Lyra/OOSG loader (or a built oos168x), "
            "not a raw ZScream-only Tile16 bank. Do not duplicate $58 art into $60."
        ),
    }


def plan_pool_parent_sync(rom: bytes) -> list[dict[str, Any]]:
    ctx = cos.OverworldContext(rom)
    if "parent" not in ctx.native_tables:
        return []
    native_pc = ctx.native_tables["parent"]
    edits: list[dict[str, Any]] = []
    for m in range(0xA0, 0xC0):
        pool_p = rom[POOL_ACTUAL_SCREEN_PC + m]
        native_p = rom[native_pc + m]
        if pool_p != native_p:
            edits.append({
                "id": f"p1-1-pool-parent-{m:02x}",
                "pc": POOL_ACTUAL_SCREEN_PC + m,
                "before": pool_p,
                "after": native_p,
                "map": m,
                "why": f"P1-1 sync Pool ActualScreenID_New $A0-$BF from native parent "
                       f"(0x{pool_p:02X} -> 0x{native_p:02X})",
            })
    return edits


def plan_base_arrival_fixes(rom: bytes) -> list[dict[str, Any]]:
    """EXIT 0x4E disable + ENT #45 remap to match live authoring."""
    edits: list[dict[str, Any]] = []
    i = 0x4E
    yp = struct.unpack_from("<H", rom, EXIT_YP_PC + i * 2)[0]
    xp = struct.unpack_from("<H", rom, EXIT_XP_PC + i * 2)[0]
    if yp != 0xFFFF or xp != 0xFFFF:
        edits.append({
            "id": "exit-4e-disable-yp",
            "pc": EXIT_YP_PC + i * 2,
            "before": yp,
            "after": 0xFFFF,
            "why": "Disable EXIT 0x4E OOB landing @[8,-15] on map $88 (match live).",
        })
        edits.append({
            "id": "exit-4e-disable-xp",
            "pc": EXIT_XP_PC + i * 2,
            "before": xp,
            "after": 0xFFFF,
            "why": "Disable EXIT 0x4E X alongside Y.",
        })
    i = 45
    scr = struct.unpack_from("<H", rom, ENT_SCR_PC + i * 2)[0]
    tile = struct.unpack_from("<H", rom, ENT_TILE_PC + i * 2)[0]
    eid = rom[ENT_ID_PC + i]
    # Live authoring remapped this overflow slot to SW $80 Maku mouth.
    if (scr, tile, eid) == (0x33, 0x4D0A, 0x71):
        edits.append({
            "id": "ent45-scr",
            "pc": ENT_SCR_PC + i * 2,
            "before": scr,
            "after": 0x0080,
            "why": "ENT #45 was OOB on $33 @[5,154]; remap to SW $80 Maku mouth.",
        })
        edits.append({
            "id": "ent45-tile",
            "pc": ENT_TILE_PC + i * 2,
            "before": tile,
            "after": 0x058E,
            "why": "ENT #45 tile index -> $058E (Maku mouth).",
        })
        edits.append({
            "id": "ent45-eid",
            "pc": ENT_ID_PC + i,
            "before": eid,
            "after": 0x02,
            "why": "ENT #45 entrance id -> $02.",
        })
    return edits


def read_tile16(ctx: cos.OverworldContext, map_id: int, x: int, y: int) -> int:
    """Read Tile16 ID at (x, y) in area coordinates matching z3ed overworld-get-tile."""
    _parent, _sz, grid = ctx.area_grid(map_id)
    if 0 <= y < len(grid) and 0 <= x < len(grid[0]):
        return grid[y][x]
    sgrid = ctx.screen_grid(map_id)
    return sgrid[y][x]


def filter_tile_edits(
    ctx: cos.OverworldContext,
    edits: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Filter tile edit recipes against current ROM tiles.

    Skips edits whose target tile already holds ``after`` or an explicitly
    declared already-clean tile (``clean_tiles``, matching ``pair`` if given).
    """
    needed: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    for ed in edits:
        cur = read_tile16(ctx, ed["map"], ed["x"], ed["y"])
        after = int(ed["after"])
        clean_tiles = {int(v) for v in ed.get("clean_tiles", ())}
        if cur == after:
            skipped.append({
                "id": ed["id"],
                "map": f"0x{ed['map']:02X}",
                "x": ed["x"],
                "y": ed["y"],
                "tile16": f"0x{cur:03X}",
                "reason": "already_target",
            })
            continue
        if cur in clean_tiles:
            pair = ed.get("pair")
            if pair is None or read_tile16(ctx, *pair) == cur:
                skipped.append({
                    "id": ed["id"],
                    "map": f"0x{ed['map']:02X}",
                    "x": ed["x"],
                    "y": ed["y"],
                    "tile16": f"0x{cur:03X}",
                    "reason": "already_clean",
                })
                continue
        needed.append(ed)
    return needed, skipped


def build_plan(rom: bytes, *, allow_neighbor: bool) -> dict[str, Any]:
    ctx = cos.OverworldContext(rom)
    focus = cos.audit_ow01_focus(rom)
    raw_tile_edits = list(LIVE_SEAM_TILE_EDITS)
    if allow_neighbor:
        raw_tile_edits.extend(NEIGHBOR_SEAM_TILE_EDITS)
    tile_edits, skipped_tile_edits = filter_tile_edits(ctx, raw_tile_edits)
    # Only keep alcove base recipe when Windmill is still flat.
    alcove_edits: list[dict[str, Any]] = []
    for a in focus["alcove_findings"]:
        if a.get("kind") == "alcove_flat_wall" and a.get("map_id") == "0x63":
            alcove_edits = list(BASE_WINDMILL_ALCOVE)
            break
    return {
        "ow01": True,
        "focus_summary": {
            "special_seam_error_count": focus["special_seam_error_count"],
            "alcove_flat_count": focus["alcove_flat_count"],
            "pool_parent_mismatch_count": focus["pool_parent_mismatch_count"],
            "lw31_ok": focus["lw31_warp_corners"]["ok"],
            "exit_error_count": focus["exit_error_count"],
            "entrance_error_count": focus["entrance_error_count"],
            "cached_landing_error_count": focus["cached_landing_error_count"],
        },
        "special_seam_errors": focus["special_seam_errors"],
        "alcove_findings": focus["alcove_findings"],
        "tile_edits": tile_edits,
        "skipped_tile_edits": skipped_tile_edits,
        "alcove_tile_edits": alcove_edits,
        "pool_parent_sync": plan_pool_parent_sync(rom),
        "base_arrival_fixes": plan_base_arrival_fixes(rom),
        "asm_cache_nudges_out_of_lease": ASM_CACHE_NUDGES,
        "lw31_warp_corners": focus["lw31_warp_corners"],
        "diag_60_6d": diagnose_60_6d(rom),
        "notes": [
            "Live authoring ROM already has recessed W2 alcoves and LW $31 warp patch.",
            "Pool $A0-$BF ActualScreenID_New is stale vs native (P1-1); sync is the data fix.",
            "Neighbor seam tiles ($A0 row 0) need --allow-neighbor-maps for Integrator apply.",
            "Boat/Soaring ASM cache files are outside the OW-01 file lease; nudges are documented only.",
            "Mesen2 LW $31 corner softlock proof is Integrator Batch-First T2 work.",
        ],
    }


def apply_direct_u16(rom: bytearray, pc: int, before: int, after: int, eid: str) -> bool:
    cur = struct.unpack_from("<H", rom, pc)[0]
    if cur == after:
        print(f"  ok   {eid} @ 0x{pc:06X} already {after:#06x}")
        return False
    if cur != before:
        raise RuntimeError(
            f"{eid} @ 0x{pc:06X} reads {cur:#06x}, expected {before:#06x} or {after:#06x}"
        )
    struct.pack_into("<H", rom, pc, after)
    print(f"  edit {eid} @ 0x{pc:06X} {before:#06x} -> {after:#06x}")
    return True


def apply_direct_u8(rom: bytearray, pc: int, before: int, after: int, eid: str) -> bool:
    cur = rom[pc]
    if cur == after:
        print(f"  ok   {eid} @ 0x{pc:06X} already {after:#04x}")
        return False
    if cur != before:
        raise RuntimeError(
            f"{eid} @ 0x{pc:06X} reads {cur:#04x}, expected {before:#04x} or {after:#04x}"
        )
    rom[pc] = after
    print(f"  edit {eid} @ 0x{pc:06X} {before:#04x} -> {after:#04x}")
    return True


def apply_pool_sync(rom: bytearray, edits: list[dict[str, Any]]) -> int:
    n = 0
    for e in edits:
        if apply_direct_u8(rom, e["pc"], e["before"], e["after"], e["id"]):
            n += 1
    return n


def apply_arrival_fixes(rom: bytearray, edits: list[dict[str, Any]]) -> int:
    n = 0
    for e in edits:
        if e["id"].endswith("-eid") or e["pc"] == ENT_ID_PC + 45:
            if apply_direct_u8(rom, e["pc"], e["before"], e["after"], e["id"]):
                n += 1
        else:
            if apply_direct_u16(rom, e["pc"], e["before"], e["after"], e["id"]):
                n += 1
    return n


def _probe_tile_id(z3ed: str, rom_path: Path, ed: dict[str, Any]) -> int:
    probe = subprocess.run(
        [
            z3ed,
            "overworld-get-tile",
            f"--rom={rom_path}",
            f"--map=0x{ed['map']:02X}",
            f"--x={ed['x']}",
            f"--y={ed['y']}",
            "--format=json",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if probe.returncode != 0 or "{" not in probe.stdout:
        raise RuntimeError(
            f"z3ed overworld-get-tile failed for {ed['id']} "
            f"map=0x{ed['map']:02X} ({ed['x']},{ed['y']}) "
            f"(rc={probe.returncode}): stdout={probe.stdout!r} stderr={probe.stderr!r}"
        )
    try:
        doc = json.loads(probe.stdout[probe.stdout.index("{"):])
        node = doc["Overworld Tile"] if isinstance(doc.get("Overworld Tile"), dict) else doc
        raw_tid: Any = None
        for key in ("tile_id", "tile", "tile16", "Tile16"):
            if key in node and node[key] is not None:
                raw_tid = node[key]
                break
        if raw_tid is None:
            raise KeyError(f"missing tile_id key in {sorted(node.keys())}")
        return int(str(raw_tid), 0)
    except (json.JSONDecodeError, ValueError, KeyError, TypeError) as exc:
        raise RuntimeError(
            f"unexpected z3ed overworld-get-tile JSON for {ed['id']} "
            f"map=0x{ed['map']:02X} ({ed['x']},{ed['y']}): {exc}; "
            f"stdout={probe.stdout!r} stderr={probe.stderr!r}"
        ) from exc


def apply_tile_edits(rom_path: Path, edits: list[dict[str, Any]], *, dry_run: bool) -> int:
    if not edits:
        return 0
    z3ed = find_z3ed()
    changed = 0
    for ed in edits:
        args = [
            z3ed, "overworld-set-tile", f"--rom={rom_path}",
            f"--map=0x{ed['map']:02X}", f"--x={ed['x']}", f"--y={ed['y']}",
            f"--tile=0x{ed['after']:03X}",
        ]
        if dry_run:
            print(f"  plan {ed['id']}: {' '.join(args[1:])}")
            continue
        cur = _probe_tile_id(z3ed, rom_path, ed)
        after = int(ed["after"])
        clean_tiles = {int(v) for v in ed.get("clean_tiles", ())}
        if cur == after:
            print(f"  ok   {ed['id']} already 0x{after:03X}")
            continue
        if cur in clean_tiles:
            print(f"  ok   {ed['id']} already clean (0x{cur:03X})")
            continue
        if ed.get("before") is not None and cur != int(ed["before"]):
            raise RuntimeError(
                f"{ed['id']} map=0x{ed['map']:02X} ({ed['x']},{ed['y']}) "
                f"reads 0x{cur:03X}, expected before 0x{int(ed['before']):03X}"
            )
        args.append("--write")
        r = subprocess.run(args, capture_output=True, text=True, check=False)
        if r.returncode != 0:
            raise RuntimeError(
                f"z3ed overworld-set-tile failed for {ed['id']} "
                f"(rc={r.returncode}): {r.stderr or r.stdout}"
            )
        print(f"  edit {ed['id']} map=0x{ed['map']:02X} ({ed['x']},{ed['y']}) -> 0x{after:03X}")
        changed += 1
    return changed


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--rom", type=Path, required=True, help="Input ROM (read-only unless --apply)")
    ap.add_argument("--apply", action="store_true", help="Write a private output ROM")
    ap.add_argument("--out", type=Path, help="Private output ROM path (required with --apply)")
    ap.add_argument("--out-json", type=Path, help="Write plan/report JSON")
    ap.add_argument("--allow-neighbor-maps", action="store_true",
                    help="Include non-leased neighbor seam tiles ($A0 etc.) for Integrator")
    ap.add_argument("--skip-tiles", action="store_true", help="Skip z3ed tile edits")
    args = ap.parse_args(argv)

    rom_path = args.rom.resolve()
    if not rom_path.is_file():
        print(f"error: ROM not found: {rom_path}", file=sys.stderr)
        return 2

    raw = sic.load_rom_bytes(rom_path)
    plan = build_plan(raw, allow_neighbor=args.allow_neighbor_maps)
    plan["input_rom"] = str(rom_path)
    plan["input_sha256"] = sha256_file(rom_path)

    if args.out_json:
        args.out_json.parent.mkdir(parents=True, exist_ok=True)
        args.out_json.write_text(json.dumps(plan, indent=2) + "\n", encoding="utf-8")
        print(f"wrote plan {args.out_json}")

    print("[*] OW-01 plan summary:")
    for k, v in plan["focus_summary"].items():
        print(f"    {k}={v}")
    print(f"    pool_sync_edits={len(plan['pool_parent_sync'])}")
    print(f"    arrival_edits={len(plan['base_arrival_fixes'])}")
    print(f"    leased_tile_edits={len(plan['tile_edits'])}")
    print(f"    alcove_tile_edits={len(plan['alcove_tile_edits'])}")
    print(f"    diag_60_6d: {plan['diag_60_6d']['summary'][:120]}...")

    if not args.apply:
        print("[*] plan-only (pass --apply --out <private.sfc> to write)")
        return 0

    if not args.out:
        print("error: --out is required with --apply", file=sys.stderr)
        return 2
    out = args.out.resolve()
    if is_protected_rom(out) or is_protected_rom(rom_path):
        print("error: refusing protected/live/shared ROM path", file=sys.stderr)
        return 3
    if out.exists() and is_protected_rom(out):
        print("error: refusing to overwrite protected ROM", file=sys.stderr)
        return 3

    shutil.copy2(rom_path, out)
    rom = bytearray(out.read_bytes())
    changed = 0
    changed += apply_pool_sync(rom, plan["pool_parent_sync"])
    changed += apply_arrival_fixes(rom, plan["base_arrival_fixes"])
    out.write_bytes(rom)

    if not args.skip_tiles:
        changed += apply_tile_edits(out, plan["tile_edits"] + plan["alcove_tile_edits"], dry_run=False)

    # Re-audit
    after = cos.audit_ow01_focus(out.read_bytes())
    report = {
        "changed_ops": changed,
        "output_rom": str(out),
        "output_sha256": sha256_file(out),
        "after_focus_summary": {
            "special_seam_error_count": after["special_seam_error_count"],
            "alcove_flat_count": after["alcove_flat_count"],
            "pool_parent_mismatch_count": after["pool_parent_mismatch_count"],
            "lw31_ok": after["lw31_warp_corners"]["ok"],
        },
    }
    print(json.dumps(report, indent=2))
    if args.out_json:
        merged = dict(plan)
        merged["apply_report"] = report
        args.out_json.write_text(json.dumps(merged, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

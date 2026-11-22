#!/usr/bin/env python3
"""Reversible ROM placement stager for Toto / Lon Lon Ranch NPCs (`Room $101`, `Room $108`, `OW $00`).

NEVER touches live `.yazeproj/`, `Roms/`, `DevBuilds/`, main checkout, or worktree.
Runs `--dry-run` by default (zero filesystem writes). When `--stage-dir` is given
with `--apply`, copies `--source-rom` (read-only) into `--stage-dir`, stages the
Room `$101` Ranch Girl House NPC placements via `z3ed dungeon-place-sprite`,
verifies all protected invariants, and emits a compare-and-swap manifest so
`--revert` restores the exact pre-patch SHA-256 bit-for-bit.

Staged placements (`Room $0101` Farmhouse & `Room $0108` Chicken House, UW Spriteset `$0F`/`$4F`):
  - `Room $0101`: Preserves `0x33 PullForRupees` at `(7, 21)` (Left Wing `$3E` Milk Shed stays uncluttered!)
    and Back Room cursed Cucco pot item (`item=0x0E` at `tile16=(23, 4)` in Bank `$5C`)!
  - `Room $0101`: Adds `0x30` (`WaywardVillager`), `subtype=0x10` (Talon) at `(25, 22)` — Right Wing `$3F` Farmhouse
  - `Room $0101`: Adds `0x30` (`WaywardVillager`), `subtype=0x01` (Malon) at `(22, 22)` — Right Wing `$3F` Farmhouse (cured + Night `20..05` only)
  - `Room $0108`: Preserves all 4x `0x0B` Cuccos at `(9,22), (12,22), (9,25), (6,26)`
  - `Room $0108`: Adds `0x30` (`WaywardVillager`), `subtype=0x12` (Ranch Dairy Hand) at `(5, 24)` — Spacious Chicken House

Protected invariants verified before AND after staging:
  - `OW $00` Running Man (`0x74`) strictly at `(33, 28)` in BOTH Phase 1 and Phase 2
    (preserves Scawful's Epona north-lane clearance fix!)
  - `Room $0108` Chicken House preserves all 4x `0x0B` Cuccos at `(9,22), (12,22), (9,25), (6,26)`
  - `Room $0101` preserves `0x33 PullForRupees` at `(7, 21)` and Back Room pot Cucco (`item=0x0E` at `tile16=(23,4)`)
  - `OW $23` Richard Lady (`0x3D`) exact ROM placement audit: 1 in Phase 1 `(9,26)`, 1 in Phase 2 `(9,26)`, 0 in `Room $0106`
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import shutil
import struct
import subprocess
import sys
from typing import Any, Sequence

REPO_ROOT = Path(__file__).resolve().parents[2]
MAIN_CHECKOUT = Path("/Users/scawful/src/hobby/oracle-of-secrets")
LIVE_YAZEPROJ = Path("/Users/scawful/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj")

DEFAULT_OUTPUT_NAME = "staged_ranch_npcs.sfc"

ROOM_101_ID = 0x0101
ROOM_106_ID = 0x0106
ROOM_108_ID = 0x0108
OW_RANCH_ID = 0x00

ROOM_101_REQUIRED_EXISTING = (
    {"id": 0x33, "x": 7, "y": 21, "subtype": 0, "layer": 0, "label": "PullForRupees"},
)

ROOM_101_STAGE_SPRITES = (
    {"room": ROOM_101_ID, "id": 0x30, "x": 25, "y": 22, "subtype": 0x10, "layer": 0, "label": "Talon (Room $101 Farmhouse)"},
    {"room": ROOM_101_ID, "id": 0x30, "x": 22, "y": 22, "subtype": 0x01, "layer": 0, "label": "Malon (Room $101 Farmhouse Night)"},
)

ROOM_108_STAGE_SPRITES = (
    {"room": ROOM_108_ID, "id": 0x30, "x": 5, "y": 24, "subtype": 0x12, "layer": 0, "label": "Ranch Dairy Hand (Room $108 Chicken House)"},
)

ALL_STAGE_SPRITES = ROOM_101_STAGE_SPRITES + ROOM_108_STAGE_SPRITES

ROOM_108_PROTECTED_CUCCOS = (
    (9, 22),
    (12, 22),
    (9, 25),
    (6, 26),
)

ROOM_101_BACKROOM_POT_CUCCO = (46, 8, 0, 0x0E)  # tile8=(46,8) -> tile16=(23,4), layer=0, item=0x0E (Cucco)
OW_00_PROTECTED_RUNNER_TILE = (33, 28)
OW_23_RICHARD_LADY_TILE = (9, 26)


def _is_relative_to(path: Path, ancestor: Path) -> bool:
    try:
        path.relative_to(ancestor)
        return True
    except ValueError:
        return False


def validate_safe_write_target(target: Path) -> Path:
    """Refuse writes into protected `.yazeproj`, `Roms/`, `DevBuilds/`, repo, or app roots."""
    resolved = target.expanduser().resolve(strict=False)
    for cand in (target.expanduser(), resolved):
        parts_lower = [p.lower() for p in cand.parts]
        if any(p == ".yazeproj" or p.endswith(".yazeproj") for p in parts_lower):
            raise PermissionError(f"Refusing protected .yazeproj target: {target}")
        if any(p in ("roms", "devbuilds") for p in parts_lower):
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


def find_z3ed(explicit: str | None = None) -> str:
    cands = [explicit] if explicit else []
    cands.extend([str(Path.home() / ".local" / "bin" / "z3ed"), shutil.which("z3ed")])
    for cand in cands:
        if cand and Path(cand).is_file():
            return str(cand)
    raise RuntimeError("z3ed binary not found")


def _run_z3ed_json(z3ed: str, args: list[str]) -> dict[str, Any]:
    res = subprocess.run([z3ed, *args, "--format=json"], capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"z3ed {' '.join(args)} failed ({res.returncode}):\n{res.stdout}\n{res.stderr}")
    idx = res.stdout.find("{")
    if idx < 0:
        raise RuntimeError(f"z3ed produced non-JSON output:\n{res.stdout}")
    return json.loads(res.stdout[idx:])


def _parse_int(val: Any) -> int:
    if isinstance(val, int):
        return val
    return int(str(val), 0)


def _parse_tile(tile_str: str) -> tuple[int, int]:
    s = tile_str.strip().strip("()")
    xs, ys = s.split(",")
    return int(xs.strip()), int(ys.strip())


def list_room_sprites(z3ed: str, rom_path: Path, room_id: int) -> list[dict[str, int]]:
    data = _run_z3ed_json(z3ed, ["dungeon-list-sprites", f"--rom={rom_path}", f"--room=0x{room_id:03X}"])
    raw = data.get("Dungeon Room Sprites", {}).get("sprites", [])
    return [
        {
            "id": _parse_int(s["sprite_id"]),
            "x": int(s["x"]),
            "y": int(s["y"]),
            "subtype": int(s["subtype"]),
            "layer": int(s["layer"]),
        }
        for s in raw
    ]


def read_room_pot_items(rom_path: Path, room_id: int) -> list[tuple[int, int, int, int]]:
    """Read Oracle expanded Bank $5C pot secret items (tile8_x, tile8_y, layer, item_id)."""
    rom = rom_path.read_bytes()
    ptr = struct.unpack_from("<H", rom, 0x00DB69 + room_id * 2)[0]
    p = 0x2E0000 + (ptr - 0x8000)
    out: list[tuple[int, int, int, int]] = []
    i = p
    while i + 2 < len(rom) and len(out) < 64:
        pos = struct.unpack_from("<H", rom, i)[0]
        if pos == 0xFFFF:
            break
        item = rom[i + 2]
        layer = 1 if (pos & 0x8000) else 0
        idx = (pos & 0x7FFF) // 2
        out.append((idx % 64, idx // 64, layer, item))
        i += 3
    return out


def verify_protected_invariants(z3ed: str, rom_path: Path) -> dict[str, Any]:
    """Verify OW $00 Running Man (33,28), Room $108 4x Cuccos, Room $101 PullForRupees + Back Room Cucco pot, and OW $23 Richard Lady."""
    # 1. OW $00 Running Man (0x74) at (33, 28) in BOTH ph1 & ph2
    ow_data = _run_z3ed_json(z3ed, ["overworld-list-sprites", f"--rom={rom_path}", "--screen=0x00"])
    ow_sprites = ow_data.get("Overworld Sprites", {}).get("sprites", [])
    runners_by_phase: dict[int, list[tuple[int, int]]] = {}
    for s in ow_sprites:
        if _parse_int(s["sprite_id"]) == 0x74:
            runners_by_phase.setdefault(int(s["phase"]), []).append(_parse_tile(s["tile"]))
    for ph in (1, 2):
        tiles = runners_by_phase.get(ph, [])
        if tiles != [OW_00_PROTECTED_RUNNER_TILE]:
            raise RuntimeError(
                f"OW $00 ph{ph} Running Man ($74) invariant violated: found {tiles}, "
                f"expected [{OW_00_PROTECTED_RUNNER_TILE}] (Scawful's Epona north-lane fix!)"
            )

    # 2. Room $108 4x Cuccos preserved
    r108 = list_room_sprites(z3ed, rom_path, ROOM_108_ID)
    cucco_xy = sorted((s["x"], s["y"]) for s in r108 if s["id"] == 0x0B)
    if cucco_xy != sorted(ROOM_108_PROTECTED_CUCCOS):
        raise RuntimeError(
            f"Room $108 Cucco invariant violated: found {cucco_xy}, expected {sorted(ROOM_108_PROTECTED_CUCCOS)}"
        )

    # 3. Room $101 PullForRupees + Back Room cursed Cucco pot (tile16=(23,4), item=0x0E) preserved
    r101 = list_room_sprites(z3ed, rom_path, ROOM_101_ID)
    for req in ROOM_101_REQUIRED_EXISTING:
        if not any(
            s["id"] == req["id"] and s["x"] == req["x"] and s["y"] == req["y"]
            and s["subtype"] == req["subtype"] and s["layer"] == req["layer"]
            for s in r101
        ):
            raise RuntimeError(f"Room $101 missing protected sprite {req}: found {r101}")
    pots_101 = read_room_pot_items(rom_path, ROOM_101_ID)
    if ROOM_101_BACKROOM_POT_CUCCO not in pots_101:
        raise RuntimeError(
            f"Room $101 Back Room cursed Cucco pot {ROOM_101_BACKROOM_POT_CUCCO} missing: {pots_101}"
        )

    # 4. OW $23 Richard Lady (0x3D) ROM count audit (1 in ph1, 1 in ph2, 0 in Room $106)
    ow23_data = _run_z3ed_json(z3ed, ["overworld-list-sprites", f"--rom={rom_path}", "--screen=0x23"])
    ow23_sprites = ow23_data.get("Overworld Sprites", {}).get("sprites", [])
    richard_by_phase: dict[int, list[tuple[int, int]]] = {}
    for s in ow23_sprites:
        if _parse_int(s["sprite_id"]) == 0x3D:
            richard_by_phase.setdefault(int(s["phase"]), []).append(_parse_tile(s["tile"]))
    for ph in (1, 2):
        tiles = richard_by_phase.get(ph, [])
        if tiles != [OW_23_RICHARD_LADY_TILE]:
            raise RuntimeError(f"OW $23 ph{ph} Richard Lady ($3D) count mismatch: {tiles}")
    r106 = list_room_sprites(z3ed, rom_path, ROOM_106_ID)
    if any(s["id"] == 0x3D for s in r106):
        raise RuntimeError(f"Room $106 should have 0 ROM-placed 0x3D (spawned dynamically): {r106}")

    return {
        "ow00_running_man": {f"ph{ph}": runners_by_phase[ph] for ph in (1, 2)},
        "ow23_richard_lady": {f"ph{ph}": richard_by_phase[ph] for ph in (1, 2)},
        "room108_cuccos": cucco_xy,
        "room108_sprites": r108,
        "room101_sprites": r101,
        "room101_backroom_cucco_pot": list(ROOM_101_BACKROOM_POT_CUCCO),
    }


def compute_cas_hunks(before: bytes, after: bytes) -> list[dict[str, Any]]:
    """Compute minimal contiguous byte-diff hunks for exact compare-and-swap revert."""
    if len(before) != len(after):
        raise ValueError(f"ROM size changed unexpectedly: {len(before)} -> {len(after)}")
    hunks: list[dict[str, Any]] = []
    n = len(before)
    i = 0
    while i < n:
        if before[i] != after[i]:
            start = i
            while i < n and before[i] != after[i]:
                i += 1
            hunks.append({
                "pc": start,
                "pc_hex": f"0x{start:06X}",
                "length": i - start,
                "before_hex": before[start:i].hex(),
                "after_hex": after[start:i].hex(),
            })
        else:
            i += 1
    return hunks


def apply_staging(
    source_rom: Path,
    target_rom: Path,
    *,
    z3ed: str,
    apply: bool,
    manifest_path: Path | None = None,
) -> dict[str, Any]:
    if not source_rom.is_file():
        raise FileNotFoundError(f"Source ROM not found: {source_rom}")

    pre_inv = verify_protected_invariants(z3ed, source_rom)
    existing_by_room = {
        ROOM_101_ID: pre_inv["room101_sprites"],
        ROOM_108_ID: pre_inv["room108_sprites"],
    }

    pending: list[dict[str, Any]] = []
    already: list[dict[str, Any]] = []
    for sp in ALL_STAGE_SPRITES:
        present = any(
            s["id"] == sp["id"] and s["x"] == sp["x"] and s["y"] == sp["y"]
            and s["subtype"] == sp["subtype"] and s["layer"] == sp["layer"]
            for s in existing_by_room[sp["room"]]
        )
        (already if present else pending).append(sp)

    source_bytes = source_rom.read_bytes()
    sha_before = hashlib.sha256(source_bytes).hexdigest()

    if not apply:
        return {
            "mode": "dry-run",
            "source_rom": str(source_rom),
            "sha256_before": sha_before,
            "invariants_ok": True,
            "already_present": [s["label"] for s in already],
            "pending_placements": [s["label"] for s in pending],
            "ow00_running_man": pre_inv["ow00_running_man"],
            "ow23_richard_lady": pre_inv["ow23_richard_lady"],
            "room108_cuccos": pre_inv["room108_cuccos"],
            "room101_backroom_cucco_pot": pre_inv["room101_backroom_cucco_pot"],
        }

    safe_target = validate_safe_write_target(target_rom)
    safe_target.parent.mkdir(parents=True, exist_ok=True)
    if safe_target != source_rom.resolve(strict=False):
        safe_target.write_bytes(source_bytes)

    for sp in pending:
        _run_z3ed_json(
            z3ed,
            [
                "dungeon-place-sprite",
                f"--rom={safe_target}",
                f"--room=0x{sp['room']:03X}",
                f"--id=0x{sp['id']:02X}",
                f"--x={sp['x']}",
                f"--y={sp['y']}",
                f"--subtype={sp['subtype']}",
                f"--layer={sp['layer']}",
                "--write",
                "--allow-lyra-layout-writes",
            ],
        )

    post_inv = verify_protected_invariants(z3ed, safe_target)
    post_by_room = {
        ROOM_101_ID: post_inv["room101_sprites"],
        ROOM_108_ID: post_inv["room108_sprites"],
    }
    for sp in ALL_STAGE_SPRITES:
        if not any(
            s["id"] == sp["id"] and s["x"] == sp["x"] and s["y"] == sp["y"]
            and s["subtype"] == sp["subtype"] and s["layer"] == sp["layer"]
            for s in post_by_room[sp["room"]]
        ):
            raise RuntimeError(f"Post-write verification failed: missing {sp} in {post_by_room[sp['room']]}")

    after_bytes = safe_target.read_bytes()
    sha_after = hashlib.sha256(after_bytes).hexdigest()
    hunks = compute_cas_hunks(source_bytes, after_bytes)

    manifest = {
        "tool": "stage_ranch_npcs",
        "schema_version": 2,
        "source_rom": str(source_rom),
        "staged_rom": str(safe_target),
        "sha256_before": sha_before,
        "sha256_after": sha_after,
        "placed_count": len(pending),
        "already_present_count": len(already),
        "room101_sprites_after": post_inv["room101_sprites"],
        "room108_sprites_after": post_inv["room108_sprites"],
        "ow00_running_man": post_inv["ow00_running_man"],
        "ow23_richard_lady": post_inv["ow23_richard_lady"],
        "room108_cuccos": post_inv["room108_cuccos"],
        "room101_backroom_cucco_pot": post_inv["room101_backroom_cucco_pot"],
        "hunks": hunks,
    }
    mpath = manifest_path or safe_target.with_suffix(".ranch_npcs_manifest.json")
    safe_manifest = validate_safe_write_target(mpath)
    safe_manifest.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

    return {
        "mode": "apply",
        "staged_rom": str(safe_target),
        "manifest": str(safe_manifest),
        "sha256_before": sha_before,
        "sha256_after": sha_after,
        "placed": [s["label"] for s in pending],
        "already_present": [s["label"] for s in already],
        "cas_hunk_count": len(hunks),
        "cas_total_bytes": sum(h["length"] for h in hunks),
        "room101_sprites_after": post_inv["room101_sprites"],
        "room108_sprites_after": post_inv["room108_sprites"],
    }


def revert_staging(rom_path: Path, manifest_path: Path) -> dict[str, Any]:
    """Compare-and-swap revert using saved manifest, verifying exact sha256_before restore."""
    safe_rom = validate_safe_write_target(rom_path)
    if not safe_rom.is_file():
        raise FileNotFoundError(f"Target ROM not found: {safe_rom}")
    if not manifest_path.is_file():
        raise FileNotFoundError(f"Manifest not found: {manifest_path}")

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    buf = bytearray(safe_rom.read_bytes())
    cur_sha = hashlib.sha256(buf).hexdigest()
    if cur_sha == manifest["sha256_before"]:
        return {"mode": "revert", "status": "already_reverted", "rom": str(safe_rom), "sha256": cur_sha}

    if cur_sha != manifest["sha256_after"]:
        raise ValueError(
            f"Compare-and-swap mismatch on {safe_rom}: SHA {cur_sha} != expected staged SHA {manifest['sha256_after']}"
        )

    for hunk in manifest["hunks"]:
        pc = int(hunk["pc"])
        before = bytes.fromhex(hunk["before_hex"])
        after = bytes.fromhex(hunk["after_hex"])
        cur = bytes(buf[pc : pc + len(after)])
        if cur != after:
            raise ValueError(f"CAS byte mismatch at PC 0x{pc:06X}: got {cur.hex()}, expected {after.hex()}")
        buf[pc : pc + len(before)] = before

    restored_sha = hashlib.sha256(buf).hexdigest()
    if restored_sha != manifest["sha256_before"]:
        raise RuntimeError(f"Restored SHA {restored_sha} != expected sha256_before {manifest['sha256_before']}")

    safe_rom.write_bytes(buf)
    return {
        "mode": "revert",
        "status": "reverted",
        "rom": str(safe_rom),
        "sha256_restored": restored_sha,
        "hunks_reverted": len(manifest["hunks"]),
    }


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--source-rom", type=Path, help="Read-only base ROM snapshot to stage from.")
    ap.add_argument("--stage-dir", type=Path, help="Safe disposable staging directory (refuses .yazeproj/Roms/repo).")
    ap.add_argument("--rom", type=Path, help="Explicit safe disposable target ROM path (for --apply or --revert).")
    ap.add_argument("--manifest", type=Path, help="Compare-and-swap manifest JSON path.")
    ap.add_argument("--z3ed", type=str, default=None, help="Path to z3ed binary.")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="Inspect and report without writing (default).")
    mode.add_argument("--apply", action="store_true", help="Apply Room $101 placements to staged ROM copy.")
    mode.add_argument("--revert", action="store_true", help="Compare-and-swap revert a staged ROM using --manifest.")
    args = ap.parse_args(argv)

    if args.revert:
        if not args.rom or not args.manifest:
            ap.error("--revert requires --rom and --manifest")
        report = revert_staging(args.rom, args.manifest)
        print(json.dumps(report, indent=2))
        return 0

    src = args.source_rom or args.rom
    if not src:
        ap.error("Specify --source-rom (or --rom)")

    z3ed = find_z3ed(args.z3ed)
    if args.apply:
        if args.stage_dir:
            target = args.stage_dir / DEFAULT_OUTPUT_NAME
        elif args.rom:
            target = args.rom
        else:
            ap.error("--apply requires --stage-dir or a safe disposable --rom")
        report = apply_staging(src, target, z3ed=z3ed, apply=True, manifest_path=args.manifest)
    else:
        report = apply_staging(src, src, z3ed=z3ed, apply=False)

    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

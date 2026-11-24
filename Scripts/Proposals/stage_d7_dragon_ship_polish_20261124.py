#!/usr/bin/env python3
"""Stage the unified D7 Dragon Ship (Dread Galleon) encounter & port polish pass.

Chains:
  1. Data/dungeons/ship_c3_somaria_deck.json object/tentacle edits on Ship $C3
     (leaves Sheet $07 untouched in base ROM because Data/graphics/dungeon_bg_sheets.json
     + Scripts/Generate/dungeon_bg_overrides.py injects d7_fd0_floor_plate at build time)
  2. Scripts/Proposals/stage_ship_c4_stepped_hold.py (Ship $C4 stepped hold & pot switch)
  3. Data/dungeons/d7_dragon_ship_polish_20261124.json:
     - hold_clean_pass ($A1,$A2,$B1,$B2,$C1,$C2) with blockset=3, palette=0x1F
     - rest_clean_pass ($D6,$D5,$A5,$C3) with blockset=3, palette=5
     - $C5 crew berth preserved (8x 0x0128 bunks, 0x13E bar, 0x124 dresser) + 0x093 peg fix
     - $0B5 dark pit maze preserved (is_dark=1, tag1=0x17, 9x 0x0C2 pits) & $0C6/$0C7 intact
     - Church-object + stained-glass window removal across all 8 converted rooms
     - $A5 Wizzrobe Coven overhaul (tag2=0x0A trigger, 4x Wizzrobe + 2x EyeLaser)
     - All D7 sprite-sheet mismatch fixes while preserving all 7 key drops (0xFD/0xFE)

Safety:
  Refuses writing directly to Roms/, DevBuilds/, or *.yazeproj/.
  Defaults to --dry-run unless --stage-dir or --out is supplied.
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

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_RECIPE = REPO_ROOT / "Data" / "dungeons" / "d7_dragon_ship_polish_20261124.json"
DEFAULT_C3_RECIPE = REPO_ROOT / "Data" / "dungeons" / "ship_c3_somaria_deck.json"
DEFAULT_MANIFEST = REPO_ROOT / "Roms" / "hack_manifest.json"

CHURCH_OBJECT_IDS = frozenset({0x13C, 0x13E, 0x13F, 0x124, 0x129})
SANCTUARY_WINDOW_IDS = frozenset({0x076, 0x083, 0x084})
CONVERTED_SHIP_ROOMS = (0xA1, 0xA2, 0xB1, 0xB2, 0xC1, 0xC2, 0xD5, 0xD6)
D7_ROOMS = (
    0xA1, 0xA2, 0xA3, 0xA4, 0xA5,
    0xB1, 0xB2, 0xB3, 0xB4, 0xB5, 0xB6, 0xB7,
    0xC1, 0xC2, 0xC3, 0xC4, 0xC5, 0xC6, 0xC7,
    0xD4, 0xD5, 0xD6,
)
ROOMS_SPRITE_PTR_OPERAND_PC = 0x04C298
ROOM_HEADER_PTR_OPERAND_PC = 0x00B5DD
ROOM_HEADER_BANK_OPERAND_PC = 0x00B5E7


def _snes_to_pc(snes_addr: int) -> int:
    return ((snes_addr >> 16) & 0x7F) * 0x8000 + (snes_addr & 0x7FFF)


def resolve_room_header_pc(rom_bytes: bytes, room_id: int) -> int:
    """Resolve raw 14-byte room header PC offset via Bank $00 pointer table."""
    tbl_snes = int.from_bytes(
        rom_bytes[ROOM_HEADER_PTR_OPERAND_PC : ROOM_HEADER_PTR_OPERAND_PC + 3], "little"
    )
    hdr_bank = rom_bytes[ROOM_HEADER_BANK_OPERAND_PC]
    tbl_pc = _snes_to_pc(tbl_snes)
    hdr_off = int.from_bytes(rom_bytes[tbl_pc + room_id * 2 : tbl_pc + room_id * 2 + 2], "little")
    return _snes_to_pc((hdr_bank << 16) | hdr_off)


def read_room_header_dark_bit(rom_bytes: bytes, room_id: int) -> int:
    hdr_pc = resolve_room_header_pc(rom_bytes, room_id)
    return rom_bytes[hdr_pc] & 0x01


def set_room_header_dark_bit(rom_path: Path, room_id: int, is_dark: bool) -> dict[str, Any]:
    """Update only bit 0 of room header byte 0 (RMFADE $7EC005 dark-room flag)."""
    guard_protected_path(rom_path)
    raw = bytearray(rom_path.read_bytes())
    hdr_pc = resolve_room_header_pc(bytes(raw), room_id)
    before = raw[hdr_pc]
    after = (before | 0x01) if is_dark else (before & ~0x01)
    raw[hdr_pc] = after
    rom_path.write_bytes(raw)
    return {"hdr_pc": hex(hdr_pc), "before_byte0": hex(before), "after_byte0": hex(after)}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def guard_protected_path(target: Path) -> None:
    parts = target.resolve().parts
    for p in parts:
        low = p.casefold()
        if low.endswith(".yazeproj") or low in ("roms", "devbuilds"):
            raise ValueError(f"Refusing to write inside protected path: {target}")


def find_z3ed(explicit: str | None) -> str:
    if explicit:
        return explicit
    for cand in ("/Users/scawful/.local/bin/z3ed", shutil.which("z3ed") or ""):
        if cand and Path(cand).exists():
            return cand
    raise FileNotFoundError("Could not locate z3ed binary")


def prepare_compatible_manifest(base_manifest: Path, work_dir: Path) -> Path:
    """Return a scratch manifest ensuring OOSR 320-room pot_items compatibility for z3ed."""
    data = json.loads(base_manifest.read_text())
    pot = data.setdefault("dungeon_stream_regions", {}).setdefault("pot_items", {})
    changed = False
    if pot.get("pointer_count") != 320:
        pot["pointer_count"] = 320
        changed = True
    regions = pot.get("data_regions", [])
    if not regions or regions[0].get("end", "").upper() == "0X5CFFFE":
        pot["data_regions"] = [{"start": "0x5C8000", "end": "0x5D8000"}]
        pot["allocation_regions"] = [{"start": "0x5C8000", "end": "0x5CFFFE"}]
        changed = True
    if not changed:
        return base_manifest
    out = work_dir / "hack_manifest_d7_compat.json"
    out.write_text(json.dumps(data, indent=2))
    return out


def run_cmd(cmd: list[str], *, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    proc = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(
            f"Command failed ({proc.returncode}): {' '.join(cmd)}\n"
            f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
        )
    return proc


def describe_room(z3ed: str, rom: Path, room_hex: str, *, include_objects: bool = True) -> dict[str, Any]:
    cmd = [z3ed, "dungeon-describe-room", f"--rom={rom}", f"--room={room_hex}", "--format=json"]
    if include_objects:
        cmd.append("--include-objects")
    cmd.append("--include-relationships")
    return json.loads(run_cmd(cmd).stdout)


def list_room_objects(z3ed: str, rom: Path, room_hex: str) -> list[dict[str, Any]]:
    proc = run_cmd([z3ed, "dungeon-list-objects", f"--rom={rom}", f"--room={room_hex}", "--format=json"])
    return json.loads(proc.stdout)["Dungeon Room Objects"]["objects"]


def obj_key(row: dict[str, Any]) -> dict[str, int]:
    oid = int(row["object_id"], 16) if isinstance(row.get("object_id"), str) else int(row["id"])
    return {
        "id": oid,
        "x": int(row["x"]),
        "y": int(row["y"]),
        "size": int(row["size"]),
        "list": int(row.get("object_list", row.get("layer", 0))),
    }


def parse_obj_spec(obj: dict[str, Any]) -> dict[str, int]:
    oid = int(str(obj["id"]), 0)
    return {
        "id": oid,
        "x": int(obj["x"]),
        "y": int(obj["y"]),
        "size": int(obj.get("size", 0)),
        "list": int(obj.get("list", obj.get("layer", 0))),
    }


def apply_object_plan_verified(
    z3ed: str,
    rom: Path,
    manifest: Path,
    room_hex: str,
    plan_path: Path,
) -> None:
    """Dry-run first asserting zero ROM mutation, then write with full validation flags."""
    base_args = [
        z3ed,
        "dungeon-apply-object-plan",
        f"--rom={rom}",
        f"--room={room_hex}",
        f"--manifest={manifest}",
        f"--object-plan={plan_path}",
        "--experimental-page-tile16",
        "--allow-lyra-layout-writes",
        "--format=json",
    ]
    pre_hash = sha256_file(rom)
    run_cmd(base_args)
    if sha256_file(rom) != pre_hash:
        raise ValueError(f"{room_hex}: dungeon-apply-object-plan dry-run modified ROM")
    run_cmd([*base_args, "--write"])


def stage_ship_c3_layout_only(z3ed: str, rom: Path, manifest: Path, work_dir: Path) -> dict[str, Any]:
    """Apply Ship $C3 Somaria object/tentacle edits without mutating reserved Sheet $07."""
    recipe = json.loads(DEFAULT_C3_RECIPE.read_text(encoding="utf-8"))
    info = describe_room(z3ed, rom, "0xC3", include_objects=True)
    props = info["properties"]
    if props["tag1"] != 0 or props["tag2"] != 0:
        raise ValueError(f"$C3 tags must stay 0/0, got {props['tag1']}/{props['tag2']}")
    doors = [
        {"tile_x": d["tile_x"], "tile_y": d["tile_y"], "type_id": d["type_id"]}
        for d in info["doors"]
    ]
    if doors != recipe["expected_doors"]:
        raise ValueError(f"$C3 doors differ from designed layout: {doors}")

    objects = [obj_key(row) for row in info["objects"]]
    edits = recipe["edits"]
    already_applied = all(objects[e["index"]] == e["object"] for e in edits)
    if not already_applied:
        for e in edits:
            actual = objects[e["index"]]
            if actual != e["before"]:
                raise ValueError(f"$C3 object[{e['index']}] mismatch: got {actual}, expected {e['before']}")
        plan_payload: dict[str, Any] = {
            "version": 1,
            "room": recipe["room_decimal"],
            "rom_sha256": sha256_file(rom),
            "edits": edits,
        }
        stream_sha = info.get("inspection", {}).get("object_stream_sha256")
        if stream_sha:
            plan_payload["object_stream_sha256"] = stream_sha
        plan_path = work_dir / "c3-somaria-layout.plan.json"
        plan_path.write_text(json.dumps(plan_payload, indent=2) + "\n")
        apply_object_plan_verified(z3ed, rom, manifest, "0xC3", plan_path)

    after = describe_room(z3ed, rom, "0xC3", include_objects=True)
    after_objects = [obj_key(row) for row in after["objects"]]
    for e in edits:
        if after_objects[e["index"]] != e["object"]:
            raise ValueError(f"$C3 object[{e['index']}] failed cold readback")

    nw_tentacles = [
        s for s in after["sprites"]
        if s["sprite_id"] in ("0x4E", "0x4F") and s["x"] < 16 and s["y"] < 16
    ]
    if len(nw_tentacles) not in (0, 4):
        raise ValueError(f"unexpected NW tentacle sprite count in $C3: {len(nw_tentacles)}")
    for sp in reversed(nw_tentacles):
        run_cmd([
            z3ed, "dungeon-remove-sprite", f"--rom={rom}", "--room=0xC3",
            f"--x={sp['x']}", f"--y={sp['y']}", f"--manifest={manifest}",
            "--allow-lyra-layout-writes", "--format=json", "--write",
        ])

    rows = json.loads(run_cmd([
        z3ed, "dungeon-tile-types", f"--rom={rom}", "--room=0xC3", "--layer=upper", "--format=json"
    ]).stdout)["layers"][0]["rows"]
    grid = [[int(cell, 16) for cell in r.split()] for r in rows]
    px, py = recipe["plate_tile8"]
    plate_cells = [[f"0x{grid[py + dy][px + dx]:02X}" for dx in (0, 1)] for dy in (0, 1)]
    if plate_cells != [["0x24", "0x24"], ["0x24", "0x24"]]:
        raise ValueError(f"$C3 plate cells at ({px},{py}) expected 0x24: {plate_cells}")
    cx, cy = recipe["chest_tile8"]
    chest_cells = [[f"0x{grid[cy + dy][cx + dx]:02X}" for dx in (0, 1)] for dy in (0, 1)]
    if chest_cells != [["0x00", "0x00"], ["0x00", "0x00"]]:
        raise ValueError(f"$C3 chest site ({cx},{cy}) must be clear ($00): {chest_cells}")

    return {"removed_tentacles": len(nw_tentacles), "plate_cells": plate_cells}


def build_room_object_plan(
    room_id: int,
    rom_sha: str,
    live_objs: list[dict[str, Any]],
    room_spec: dict[str, Any],
) -> dict[str, Any]:
    """Order edits strictly: (1) replace, (2) descending index removes, (3) append."""
    consumed: set[int] = set()
    replace_ops: list[dict[str, Any]] = []
    remove_ops: list[dict[str, Any]] = []
    append_ops: list[dict[str, Any]] = []

    def claim_by_key(oid: int, x: int, y: int) -> tuple[int, dict[str, int]]:
        for idx, o in enumerate(live_objs):
            k = obj_key(o)
            if idx not in consumed and k["id"] == oid and k["x"] == x and k["y"] == y:
                consumed.add(idx)
                return idx, k
        raise LookupError(f"Room 0x{room_id:03X}: missing object 0x{oid:03X}@{x},{y}")

    def claim_exact(spec: dict[str, Any]) -> tuple[int, dict[str, int]]:
        oid = int(str(spec["id"]), 0)
        x, y, sz, lay = int(spec["x"]), int(spec["y"]), int(spec["size"]), int(spec.get("list", spec.get("layer", 0)))
        for idx, o in enumerate(live_objs):
            k = obj_key(o)
            if idx not in consumed and (k["id"], k["x"], k["y"], k["size"], k["list"]) == (oid, x, y, sz, lay):
                consumed.add(idx)
                return idx, k
        raise LookupError(f"Room 0x{room_id:03X}: missing exact object {spec}")

    for rep in room_spec.get("replace_exact", []):
        idx, before = claim_exact(rep["old"])
        replace_ops.append({"op": "replace", "index": idx, "before": before, "object": parse_obj_spec(rep["new"])})

    for rk in room_spec.get("remove_keys", []):
        oid_s, xy_s = rk.split("@")
        x_s, y_s = xy_s.split(",")
        idx, before = claim_by_key(int(oid_s, 16), int(x_s), int(y_s))
        remove_ops.append({"op": "remove", "index": idx, "before": before})

    for re_spec in room_spec.get("remove_exact", []):
        idx, before = claim_exact(re_spec)
        remove_ops.append({"op": "remove", "index": idx, "before": before})

    remove_ops.sort(key=lambda op: op["index"], reverse=True)

    for plc in room_spec.get("place", []):
        append_ops.append({"op": "append", "object": parse_obj_spec(plc)})

    return {
        "version": 1,
        "room": room_id,
        "rom_sha256": rom_sha,
        "edits": [*replace_ops, *remove_ops, *append_ops],
    }


def apply_room_edits(
    z3ed: str,
    rom: Path,
    manifest: Path,
    plan_dir: Path,
    recipe: dict[str, Any],
) -> dict[str, Any]:
    applied_rooms: dict[str, Any] = {}
    for rid_hex in recipe["room_order"]:
        room_id = int(rid_hex, 16)
        rspec = recipe["rooms"][rid_hex]
        info = describe_room(z3ed, rom, rid_hex, include_objects=True)
        live_objs = info["objects"]
        plan = build_room_object_plan(room_id, sha256_file(rom), live_objs, rspec)
        stream_sha = info.get("inspection", {}).get("object_stream_sha256")
        if stream_sha:
            plan["object_stream_sha256"] = stream_sha
        plan_path = plan_dir / f"plan_{rid_hex}.json"
        plan_path.write_text(json.dumps(plan, indent=2) + "\n")

        if plan["edits"]:
            apply_object_plan_verified(z3ed, rom, manifest, rid_hex, plan_path)

        for prop, raw_val in rspec.get("header", {}).items():
            val_int = int(str(raw_val), 0)
            if prop == "is_dark":
                set_room_header_dark_bit(rom, room_id, bool(val_int & 0x01))
                continue
            hex_val = f"0x{val_int:02X}"
            run_cmd([
                z3ed, "dungeon-set-room-property", f"--rom={rom}", f"--room={rid_hex}",
                f"--property={prop}", f"--value={hex_val}",
                "--allow-lyra-layout-writes", "--format=json", "--write",
            ])

        applied_rooms[rid_hex] = {
            "edit_count": len(plan["edits"]),
            "headers": rspec.get("header", {}),
        }
    return applied_rooms


def decode_room_sprite_stream(rom: bytes, room_id: int) -> tuple[int, int, list[tuple[int, int, int]]]:
    lo = rom[ROOMS_SPRITE_PTR_OPERAND_PC] | (rom[ROOMS_SPRITE_PTR_OPERAND_PC + 1] << 8)
    tbl_pc = 0x048000 + (lo - 0x8000)
    ptr = rom[tbl_pc + room_id * 2] | (rom[tbl_pc + room_id * 2 + 1] << 8)
    pc = 0x048000 + (ptr - 0x8000)
    sort_flag = rom[pc]
    triplets: list[tuple[int, int, int]] = []
    i = pc + 1
    while i + 2 < len(rom) and rom[i] != 0xFF:
        triplets.append((rom[i], rom[i + 1], rom[i + 2]))
        i += 3
    if rom[i] != 0xFF:
        raise ValueError(f"Room 0x{room_id:03X} sprite stream missing 0xFF terminator at 0x{pc:06X}")
    return pc, sort_flag, triplets


def triplet_xy(b0: int, b1: int) -> tuple[int, int]:
    return (b1 & 0x1F, b0 & 0x1F)


def is_key_drop_triplet(b0: int, b1: int, b2: int) -> bool:
    return b0 in (0xFD, 0xFE) and b1 == 0x00 and b2 in (0xE4, 0xE5)


def apply_sprite_edits_preserve_drops(rom_path: Path, recipe: dict[str, Any]) -> dict[str, Any]:
    """Update Bank $09 sprite streams directly so trailing (0xFE/0xFD,0x00,0xE4) key drops stay attached."""
    raw = bytearray(rom_path.read_bytes())
    summary: dict[str, Any] = {}

    for rid_hex, spec in recipe["sprite_edits"].items():
        room_id = int(rid_hex, 16)
        pc, sort_flag, triplets = decode_room_sprite_stream(bytes(raw), room_id)
        orig_len = len(triplets) * 3 + 2
        new_triplets = list(triplets)

        for rep in spec.get("replace", []):
            old_id = int(rep["old_id"], 16)
            new_id = int(rep["new_id"], 16)
            tx, ty = int(rep["x"]), int(rep["y"])
            matched = False
            for idx, (b0, b1, b2) in enumerate(new_triplets):
                if is_key_drop_triplet(b0, b1, b2):
                    continue
                if b2 == old_id and triplet_xy(b0, b1) == (tx, ty):
                    new_triplets[idx] = (b0, b1, new_id)
                    matched = True
                    break
            if not matched:
                raise LookupError(f"Room {rid_hex}: sprite 0x{old_id:02X}@({tx},{ty}) not found for replace")

        for rem in spec.get("remove", []):
            rem_id = int(rem["id"], 16)
            tx, ty = int(rem["x"]), int(rem["y"])
            matched_idx = -1
            for idx, (b0, b1, b2) in enumerate(new_triplets):
                if is_key_drop_triplet(b0, b1, b2):
                    continue
                if b2 == rem_id and triplet_xy(b0, b1) == (tx, ty):
                    if idx + 1 < len(new_triplets) and is_key_drop_triplet(*new_triplets[idx + 1]):
                        raise ValueError(f"Refusing to remove sprite carrying key drop in {rid_hex}: {rem}")
                    matched_idx = idx
                    break
            if matched_idx < 0:
                raise LookupError(f"Room {rid_hex}: sprite 0x{rem_id:02X}@({tx},{ty}) not found for remove")
            new_triplets.pop(matched_idx)

        encoded = bytearray([sort_flag])
        for b0, b1, b2 in new_triplets:
            encoded.extend((b0, b1, b2))
        encoded.append(0xFF)
        if len(encoded) > orig_len:
            raise ValueError(f"Room {rid_hex} sprite stream grew ({len(encoded)} > {orig_len})")
        encoded.extend(b"\xFF" * (orig_len - len(encoded)))
        raw[pc : pc + orig_len] = encoded
        summary[rid_hex] = {
            "replaced": len(spec.get("replace", [])),
            "removed": len(spec.get("remove", [])),
        }

    rom_path.write_bytes(raw)
    return summary


def verify_staged_rom(z3ed: str, rom: Path, recipe: dict[str, Any]) -> dict[str, Any]:
    raw = rom.read_bytes()
    church_found: list[tuple[str, int, int, int]] = []
    banned_converted = CHURCH_OBJECT_IDS | SANCTUARY_WINDOW_IDS
    for rid in CONVERTED_SHIP_ROOMS:
        rhex = f"0x{rid:03X}"
        for o in list_room_objects(z3ed, rom, rhex):
            if o["id"] in banned_converted:
                church_found.append((rhex, o["id"], o["x"], o["y"]))
    if church_found:
        raise AssertionError(f"Church/window objects still present in converted D7 rooms: {church_found}")

    found_drops: dict[str, list[dict[str, Any]]] = {}
    for rid in D7_ROOMS:
        _, _, triplets = decode_room_sprite_stream(raw, rid)
        r_drops = []
        for idx, (b0, b1, b2) in enumerate(triplets):
            if is_key_drop_triplet(b0, b1, b2):
                if idx == 0:
                    raise AssertionError(f"Orphan key drop at start of room 0x{rid:03X}")
                cb0, cb1, cb2 = triplets[idx - 1]
                cx, cy = triplet_xy(cb0, cb1)
                r_drops.append({"id": f"0x{cb2:02X}", "x": cx, "y": cy, "drop": f"0x{b0:02X}"})
        if r_drops:
            found_drops[f"0x{rid:03X}"] = r_drops

    if found_drops != recipe["key_drops_expected"]:
        raise AssertionError(f"Key drop mismatch:\nexpected={recipe['key_drops_expected']}\nactual={found_drops}")

    d_b5 = describe_room(z3ed, rom, "0x0B5", include_objects=False)["properties"]
    if d_b5["tag1"] != 0x17:
        raise AssertionError(f"0x0B5 tag1 expected 0x17, got {d_b5['tag1']}")
    if read_room_header_dark_bit(raw, 0x0B5) != 1:
        raise AssertionError("0x0B5 raw header dark bit expected 1, got 0")
    b5_objs = list_room_objects(z3ed, rom, "0x0B5")
    b5_pits = sum(1 for o in b5_objs if o["id"] == 0x0C2)
    if b5_pits < 9:
        raise AssertionError(f"0x0B5 expected >= 9 pits (0x0C2), got {b5_pits}")
    b5_wave5 = [o for o in b5_objs if o["id"] in (0x050, 0x120)]
    if b5_wave5:
        raise AssertionError(f"0x0B5 contains unwanted Wave-5 0x050/0x120 objects: {b5_wave5}")

    pit_counts = {"0x0B5": b5_pits}
    for pr in ("0x0C6", "0x0C7"):
        pcnt = sum(1 for o in list_room_objects(z3ed, rom, pr) if o["id"] == 0x0C2)
        if pcnt < 9:
            raise AssertionError(f"{pr} expected >= 9 pits (0x0C2), got {pcnt}")
        pit_counts[pr] = pcnt
    if read_room_header_dark_bit(raw, 0x0C7) != 1:
        raise AssertionError("0x0C7 raw header dark bit expected 1, got 0")

    c5_objs = list_room_objects(z3ed, rom, "0x0C5")
    c5_beds = [o for o in c5_objs if o["id"] == 0x128]
    if len(c5_beds) != 8:
        raise AssertionError(f"0x0C5 expected 8x 0x0128 crew beds, got {len(c5_beds)}")
    if not any(o["id"] == 0x13E and o["x"] == 44 and o["y"] == 39 for o in c5_objs):
        raise AssertionError("0x0C5 missing preserved 0x13E@44,39 bar shelf")
    if not any(o["id"] == 0x124 and o["x"] == 54 and o["y"] == 38 for o in c5_objs):
        raise AssertionError("0x0C5 missing preserved 0x124@54,38 plate dresser")
    if not any(o["id"] == 0x093 and o["x"] == 10 and o["y"] == 40 and o["size"] == 4 for o in c5_objs):
        raise AssertionError("0x0C5 expected fixed 0x093@10,40 size=4 peg switch")

    d_a5 = describe_room(z3ed, rom, "0x0A5", include_objects=False)["properties"]
    if d_a5["tag2"] != 0x0A:
        raise AssertionError(f"0x0A5 tag2 expected 0x0A, got {d_a5['tag2']}")

    doc_json = json.loads(run_cmd([z3ed, "dungeon-doctor", f"--rom={rom}", "--all", "--format=json"]).stdout)
    kb_json = json.loads(run_cmd([z3ed, "dungeon-key-balance", f"--rom={rom}", "--all", "--format=json"]).stdout)

    return {
        "church_remaining": 0,
        "key_drops_verified": sum(len(v) for v in found_drops.values()),
        "pit_counts": pit_counts,
        "c5_bed_count": len(c5_beds),
        "room_0B5_props": {**d_b5, "is_dark": read_room_header_dark_bit(raw, 0x0B5)},
        "room_0A5_props": d_a5,
        "dungeon_doctor_status": doc_json.get("status", "ok"),
        "dungeon_key_balance_status": kb_json.get("status", "ok"),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rom", type=Path, required=True, help="Source read-only base ROM")
    parser.add_argument("--recipe", type=Path, default=DEFAULT_RECIPE)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--z3ed", default=None)
    parser.add_argument("--retail-rom", type=Path, default=None, help="Optional US retail ROM for $C4 Sheet $29 graft")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="Verify preimages and execute inside disposable temp dir only")
    mode.add_argument("--stage-dir", type=Path, default=None, help="Output directory for d7_dragon_ship_polished_base.sfc")
    mode.add_argument("--out", type=Path, default=None, help="Exact output .sfc path")
    args = parser.parse_args()

    if not args.dry_run and not args.stage_dir and not args.out:
        args.dry_run = True

    if args.stage_dir:
        guard_protected_path(args.stage_dir)
    if args.out:
        guard_protected_path(args.out)

    z3ed = find_z3ed(args.z3ed)
    recipe = json.loads(args.recipe.read_text())

    with tempfile.TemporaryDirectory(prefix="oos-d7-polish-") as td:
        tdir = Path(td)
        compat_manifest = prepare_compatible_manifest(args.manifest, tdir)
        c3_c4_dir = tdir / "c3_c4"
        c3_c4_dir.mkdir()
        work_rom = c3_c4_dir / "work_c3.sfc"
        shutil.copy2(args.rom, work_rom)

        # 1. Stage $C3 Somaria object layout & tentacle removal (preserving Sheet $07 for build-time override)
        c3_summary = stage_ship_c3_layout_only(z3ed, work_rom, compat_manifest, c3_c4_dir)

        # 2. Stage $C4 stepped hold on top of $C3
        c4_cmd = [
            sys.executable,
            str(REPO_ROOT / "Scripts/Proposals/stage_ship_c4_stepped_hold.py"),
            "--rom", str(work_rom),
            "--manifest", str(compat_manifest),
            "--z3ed", z3ed,
            "--stage-dir", str(c3_c4_dir),
        ]
        if args.retail_rom:
            c4_cmd.extend(["--retail-rom", str(args.retail_rom)])
        run_cmd(c4_cmd)
        work_rom = c3_c4_dir / "ship-c4-stepped-hold.sfc"

        plan_dir = tdir / "plans"
        plan_dir.mkdir()

        # 3 & 4. Apply room objects/headers + sprite updates inside disposable temp ROM
        room_summary = apply_room_edits(z3ed, work_rom, compat_manifest, plan_dir, recipe)
        spr_summary = apply_sprite_edits_preserve_drops(work_rom, recipe)
        verification = verify_staged_rom(z3ed, work_rom, recipe)

        if args.dry_run:
            report = {
                "mode": "dry-run",
                "base_rom_sha256": sha256_file(args.rom),
                "c3_layout": c3_summary,
                "rooms_validated": len(room_summary),
                "sprites_validated": spr_summary,
                "verification": verification,
            }
            print(json.dumps(report, indent=2))
            return 0

        out_path = args.out if args.out else (args.stage_dir / "d7_dragon_ship_polished_base.sfc")
        out_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(work_rom, out_path)

        report = {
            "mode": "staged",
            "base_rom_sha256": sha256_file(args.rom),
            "staged_rom": str(out_path),
            "staged_rom_sha256": sha256_file(out_path),
            "c3_layout": c3_summary,
            "rooms_applied": room_summary,
            "sprites_applied": spr_summary,
            "verification": verification,
        }
        report_path = out_path.with_suffix(".report.json")
        report_path.write_text(json.dumps(report, indent=2) + "\n")
        print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

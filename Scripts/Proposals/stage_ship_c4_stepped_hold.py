#!/usr/bin/env python3
"""Stage Kydrog's Ship ($C4) stepped hold layout, rail collision, art graft, and two-sided access verification."""
from __future__ import annotations

import argparse
from collections import deque
from functools import cache
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "Scripts" / "Generate"))
import lz2  # noqa: E402
import sheet_table as tables  # noqa: E402

RECIPE = ROOT / "Data/dungeons/ship_c4_stepped_hold.json"
DEFAULT_RETAIL_ROM = Path.home() / "src/hobby/roms/Legend of Zelda, The - A Link to the Past (USA).sfc"
CANONICAL_RETAIL_SHA256 = "66871d66be19ad2c34c927d6b14cd8eb6fc3181965b6e517cb361f7316009cfb"


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def ensure_safe_stage_dir(stage_dir: Path | None) -> Path | None:
    if stage_dir is None:
        return None
    resolved = stage_dir.resolve()
    for part in resolved.parts:
        low = part.casefold()
        if low in ("roms", "devbuilds") or low.endswith(".yazeproj"):
            raise ValueError(
                f"refusing protected stage directory outside private workspace: {resolved}"
            )
    resolved.mkdir(parents=True, exist_ok=True)
    return resolved


def run_z3ed(z3ed: str, command: str, rom: Path, *options: str) -> dict:
    argv = [z3ed, command, f"--rom={rom}", "--format=json", *options]
    proc = subprocess.run(argv, capture_output=True, text=True)
    if proc.returncode != 0:
        raise ValueError(f"{command}: {proc.stderr.strip()} {proc.stdout.strip()}")
    return json.loads(proc.stdout)


def obj_key(row: dict) -> dict:
    return {
        "id": int(row["object_id"], 16)
        if isinstance(row.get("object_id"), str)
        else int(row["id"]),
        "x": int(row["x"]),
        "y": int(row["y"]),
        "size": int(row["size"]),
        "list": int(row.get("object_list", row.get("layer", 0))),
    }


def check_two_sided_rail_access(
    room_info: dict,
    grid: list[list[int]],
    doors_by_room: dict[str, list[dict]],
    *,
    lift_slots: tuple[int, ...] = (7,),
) -> dict:
    """Verify two-sided $C4 rail routing, Hookshot gap, and north Boss Door access."""
    cleared_pots = {0x70 + slot for slot in lift_slots}
    switches = [
        (s["x"] * 2, s["y"] * 2)
        for s in room_info["sprites"]
        if int(s["sprite_id"], 16) == 0x1E
    ]
    locks = [
        (obj["x"], obj["y"])
        for obj in room_info["objects"]
        if obj["object_id"].lower() == "0xf98"
    ]
    lock_tiles = [grid[y][x] for x, y in locks]
    if len(locks) != 3 or lock_tiles != [0x58, 0x59, 0x5A]:
        raise ValueError(f"$C4 key locks mismatch: locks={locks}, tiles={lock_tiles}")

    crystal_cells = {
        (x + dx, y + dy) for x, y in switches for dx in (0, 1) for dy in (0, 1)
    }
    directions = ((1, 0), (-1, 0), (0, 1), (0, -1))

    def inside(x: int, y: int) -> bool:
        width = 4 if y >= 38 else 12 if y >= 28 else 20 if y >= 18 else 28
        return 7 <= y <= 57 and width <= x < 64 - width

    @cache
    def components(color: int, opened: int) -> dict[tuple[int, int], tuple[int, int]]:
        allowed = (
            {0, color}
            | cleared_pots
            | {tile for k, tile in enumerate(lock_tiles) if opened & (1 << k)}
        )
        positions = {
            (x, y)
            for y in range(7, 57)
            for x in range(4, 59)
            if all(
                inside(i, j)
                and (i, j) not in crystal_cells
                and grid[j][i] in allowed
                for i in (x, x + 1)
                for j in (y, y + 1)
            )
        }
        groups: dict[tuple[int, int], tuple[int, int]] = {}
        for origin in sorted(positions):
            if origin in groups:
                continue
            groups[origin] = origin
            todo = deque([origin])
            while todo:
                x, y = todo.popleft()
                for dx, dy in directions:
                    nxt = (x + dx, y + dy)
                    if nxt in positions and nxt not in groups:
                        groups[nxt] = origin
                        todo.append(nxt)
        return groups

    def has_crystal_line(x: int, y: int) -> bool:
        for a, b in switches:
            if x == a and abs(y - b) <= 8:
                if all(
                    grid[j][x] in (0, 0x20, 0x66, 0x67)
                    for j in range(min(y, b) + 1, max(y, b))
                ):
                    return True
            if y == b and abs(x - a) <= 8:
                if all(
                    grid[y][i] in (0, 0x20, 0x66, 0x67)
                    for i in range(min(x, a) + 1, max(x, a))
                ):
                    return True
        return False

    @cache
    def toggle_sites(color: int, opened: int) -> dict:
        groups = components(color, opened)
        other = components(0x66 + 0x67 - color, opened)
        result: dict = {}
        for pos, group in groups.items():
            if pos in other and has_crystal_line(*pos):
                result.setdefault(group, {})[other[pos]] = pos
        return result

    places = {
        "east door": (56, 47),
        "west door": (5, 47),
        "north door approach": (30, 8),
        "west rail bank": (26, 54),
        "far rail bank": (44, 54),
        "fore aisle": (48, 42),
    }
    lip = all(grid[48][x] == 0x28 for x in range(44, 52))
    retaining_wall = (
        all(grid[47][x] == 0x02 for x in range(44, 52))
        and grid[47][43] == 0x20
        and grid[47][52] == 0x27
    )
    hop = [((48, 50), (48, 42))] if lip and retaining_wall else []
    if not hop:
        raise ValueError("expected $C4 stepped hold ledge lip + retaining wall north hop")
    hooks = [((46, 42), (34, 42)), ((34, 44), (44, 44))]
    ferry = [
        (places["west rail bank"], places["far rail bank"]),
        (places["far rail bank"], places["west rail bank"]),
    ]

    def route(start: tuple[int, int], color: int, budget: int, tools: list[str], initial: int = 0) -> dict:
        base = components(color, initial)
        if start not in base:
            return {}
        state = (color, initial, base[start])
        todo = deque([state])
        history = {state: []}
        results = {}
        while todo:
            state = todo.popleft()
            cur_color, opened, group = state
            groups = components(cur_color, opened)
            for name, point in places.items():
                if groups.get(point) == group and name not in results:
                    results[name] = history[state]
            events = []
            other = 0x66 + 0x67 - cur_color
            for target, pos in toggle_sites(cur_color, opened).get(group, {}).items():
                events.append(((other, opened, target), f"toggle at {pos}"))
            for name, edges in (("Hookshot", hooks), ("Cane", ferry), ("ledge", hop)):
                if name not in tools and name != "ledge":
                    continue
                for a, b in edges:
                    if groups.get(a) == group and b in groups:
                        events.append(((cur_color, opened, groups[b]), f"{name} {a} to {b}"))
            if (opened ^ initial).bit_count() < budget:
                for k, (x, y) in enumerate(locks):
                    if opened & (1 << k):
                        continue
                    for pos in ((x, y - 2), (x, y + 2)):
                        if groups.get(pos) == group:
                            nxt_open = opened | (1 << k)
                            events.append(
                                (
                                    (cur_color, nxt_open, components(cur_color, nxt_open)[pos]),
                                    f"key {k + 1} at {(x, y)} from {pos}",
                                )
                            )
            for target, event in events:
                if target not in history:
                    history[target] = history[state] + [event]
                    todo.append(target)
        return results

    rows = []
    for color in (0x66, 0x67):
        for start in ("east door", "west door"):
            for toolset in ([], ["Hookshot"], ["Cane"], ["Hookshot", "Cane"]):
                for budget in range(4):
                    rows.append(
                        {
                            "start": start,
                            "down": hex(color),
                            "keys": budget,
                            "tools": toolset,
                            "reachable": route(places[start], color, budget, toolset),
                        }
                    )

    def reach(start: str, color: int, keys: int, tools: list[str]) -> dict:
        return next(
            r["reachable"]
            for r in rows
            if (r["start"], r["down"], r["keys"], r["tools"])
            == (start, hex(color), keys, tools)
        )

    for color in (0x66, 0x67):
        if "west door" in reach("east door", color, 0, []):
            raise ValueError(f"east->west should not be walkable at 0 keys (color {color:#x})")
        if "west door" not in reach("east door", color, 0, ["Hookshot"]):
            raise ValueError(f"east->west must work with Hookshot (color {color:#x})")
        for keys in range(4):
            if "far rail bank" in reach("east door", color, keys, ["Hookshot"]):
                raise ValueError(f"Hookshot must not reach far rail bank (color {color:#x})")
        if "fore aisle" not in reach("west door", color, 0, ["Cane"]):
            raise ValueError(f"Cane ferry + hop must reach fore aisle at 0 keys (color {color:#x})")
        if "north door approach" in reach("west door", color, 1, ["Cane"]):
            raise ValueError(f"1 key must not reach north door approach (color {color:#x})")
        if "north door approach" not in reach("west door", color, 2, ["Cane"]):
            raise ValueError(f"2 keys with Cane must reach north door approach (color {color:#x})")

    return {
        "locks": locks,
        "crystals": switches,
        "cleared_pots": list(lift_slots),
        "door_endpoints": doors_by_room,
        "tool_contacts": {"hook": hooks, "ferry": ferry, "north_hop": hop},
        "two_sided_checks_passed": True,
    }


def build_art_grafts(
    rom_bytes: bytes, recipe: dict, retail_rom: Path | None
) -> dict:
    """Build deterministic BG Sheet $23 rail graft and (when donor provided) OBJ Sheet $29 Somaria platform graft."""
    cfg = recipe["art_graft"]
    bg_base = tables.decomp(rom_bytes, tables.ptr(rom_bytes, cfg["bg_base_sheet"]))[0]
    bg_src = tables.decomp(rom_bytes, tables.ptr(rom_bytes, cfg["bg_rail_donor_sheet"]))[0]
    lo_t, hi_t = cfg["bg_rail_tile_range"]
    lo, hi = lo_t * 24, hi_t * 24
    if len(bg_base) != 1536 or len(bg_src) != 1536:
        raise ValueError("unexpected BG sheet decompressed size")
    if bg_base[lo:hi] == bg_src[lo:hi]:
        raise ValueError("BG Sheet $23 already matches donor rail glyphs unexpectedly")
    bg_desired = bg_base[:lo] + bg_src[lo:hi] + bg_base[hi:]
    bg_lz2 = lz2.compress(bg_desired)
    if lz2.decompress(bg_lz2)[0] != bg_desired:
        raise ValueError("BG rail lz2 roundtrip mismatch")

    result = {
        "bg_sheet_bytes": bg_desired,
        "bg_lz2": bg_lz2,
        "bg_rail_tiles": [f"0x{t:02X}" for t in range(lo_t, hi_t)],
        "obj_platform_grafted": False,
        "obj_lz2": None,
        "obj_changed_tiles": [],
        "preserved_wizzrobe_tiles": len(cfg["wizzrobe_preserved_tiles"]),
    }

    if retail_rom is not None and retail_rom.is_file():
        us_bytes = retail_rom.read_bytes()
        obj_chrs = set(cfg["obj_platform_tiles"])
        wizz = set(cfg["wizzrobe_preserved_tiles"])
        if wizz & obj_chrs or len(wizz) != 26:
            raise ValueError("Wizzrobe preserved tile set overlaps platform tiles")
        obj_orig = tables.decomp(
            rom_bytes, tables.ptr(rom_bytes, 0x73 + cfg["obj_target_sheet"])
        )[0]
        obj_donor = tables.decomp(
            us_bytes, tables.ptr(us_bytes, 0x73 + cfg["obj_donor_sheet"])
        )[0]
        slices = lambda b: [b[i : i + 24] for i in range(0, len(b), 24)]
        orig_tiles = slices(obj_orig)
        donor_tiles = slices(obj_donor)
        obj_desired = b"".join(
            donor_tiles[i] if i in obj_chrs else t for i, t in enumerate(orig_tiles)
        )
        obj_lz2 = lz2.compress(obj_desired)
        if lz2.decompress(obj_lz2)[0] != obj_desired:
            raise ValueError("OBJ Somaria platform lz2 roundtrip mismatch")
        changed = {
            i for i, (a, b) in enumerate(zip(orig_tiles, slices(obj_desired))) if a != b
        }
        if changed != obj_chrs:
            raise ValueError(f"OBJ Sheet $29 changed unexpected tiles: {changed}")
        for w in wizz:
            if slices(obj_desired)[w] != orig_tiles[w]:
                raise ValueError(f"Wizzrobe tile 0x{w:02X} was modified")
        result.update(
            obj_platform_grafted=True,
            obj_lz2=obj_lz2,
            obj_changed_tiles=sorted(f"0x{c:02X}" for c in changed),
        )
    return result


def stage(args: argparse.Namespace, folder: Path) -> tuple[Path, dict, dict]:
    recipe = json.loads(RECIPE.read_text(encoding="utf-8"))
    private = folder / "ship-c4-stepped-hold.sfc"
    shutil.copyfile(args.rom, private)
    manifest_arg = f"--manifest={args.manifest.resolve(strict=True)}"
    common_write = [
        manifest_arg,
        "--experimental-page-tile16",
        "--allow-lyra-layout-writes",
        "--write",
    ]

    before_room = run_z3ed(
        args.z3ed,
        "dungeon-describe-room",
        private,
        "--room=0xC4",
        "--include-objects",
        "--include-relationships",
    )
    doors = [
        {"tile_x": d["tile_x"], "tile_y": d["tile_y"], "type_id": d["type_id"]}
        for d in before_room["doors"]
    ]
    if doors != recipe["expected_doors"]:
        raise ValueError(f"$C4 doors differ from expected ship hold: {doors}")

    before_objs = [obj_key(row) for row in before_room["objects"]]
    replacements = {int(k): v for k, v in recipe["replacements"].items()}
    chain_objs = replacements[87]
    expected_staged_len = recipe["expected_before_object_count"] + sum(
        len(v) - 1 for v in replacements.values()
    )
    already_staged = (
        len(before_objs) == expected_staged_len
        and before_objs[32] == replacements[32][0]
        and all(item in before_objs for item in chain_objs)
    )

    if already_staged:
        candidate = before_objs
    else:
        if len(before_objs) != recipe["expected_before_object_count"]:
            raise ValueError(
                f"unexpected $C4 object count {len(before_objs)} != {recipe['expected_before_object_count']}"
            )
        for k_str, expected in recipe["expected_before_by_index"].items():
            idx = int(k_str)
            if before_objs[idx] != expected:
                raise ValueError(
                    f"$C4 object[{idx}] mismatch: got {before_objs[idx]}, expected {expected}"
                )
        candidate = [
            item
            for idx, val in enumerate(before_objs)
            for item in replacements.get(idx, [val])
        ]
        edits = [
            {"op": "remove", "index": idx, "before": before_objs[idx]}
            for idx in range(len(before_objs) - 1, 31, -1)
        ]
        edits += [{"op": "append", "object": item} for item in candidate[32:]]
        plan_payload = {
            "version": 1,
            "room": recipe["room_decimal"],
            "rom_sha256": sha256_bytes(private.read_bytes()),
            "edits": edits,
        }
        stream_sha = before_room.get("inspection", {}).get("object_stream_sha256")
        if stream_sha:
            plan_payload["object_stream_sha256"] = stream_sha
        plan_path = folder / "c4-stepped-hold-plan.json"
        plan_path.write_text(json.dumps(plan_payload, indent=2) + "\n", encoding="utf-8")

        pre_hash = sha256_bytes(private.read_bytes())
        run_z3ed(
            args.z3ed,
            "dungeon-apply-object-plan",
            private,
            "--room=0xC4",
            f"--object-plan={plan_path}",
            manifest_arg,
            "--experimental-page-tile16",
            "--allow-lyra-layout-writes",
        )
        if sha256_bytes(private.read_bytes()) != pre_hash:
            raise ValueError("dungeon-apply-object-plan dry-run modified ROM")
        run_z3ed(
            args.z3ed,
            "dungeon-apply-object-plan",
            private,
            "--room=0xC4",
            f"--object-plan={plan_path}",
            *common_write,
        )

    # Move switch (index 1) and Bubble (index 5 -> dry foredeck (20, 10)).
    for move in recipe["sprite_moves"]:
        row = run_z3ed(
            args.z3ed, "dungeon-describe-room", private, "--room=0xC4"
        )["sprites"][move["index"]]
        if row["sprite_id"] != move["sprite_id"]:
            raise ValueError(f"$C4 sprite[{move['index']}] ID mismatch: {row}")
        pos = [row["x"], row["y"]]
        if pos == move["to"]:
            continue
        if pos != move["from"]:
            raise ValueError(f"$C4 sprite[{move['index']}] moved unexpectedly: {pos}")
        run_z3ed(
            args.z3ed,
            "dungeon-move-sprite",
            private,
            "--room=0xC4",
            f"--index={move['index']}",
            f"--x={move['to'][0]}",
            f"--y={move['to'][1]}",
            *common_write,
        )

    # Pair pot #5 rupee drop (0x174C -> 0x1144).
    pot_cfg = recipe["pot_item_fix"]
    pot_desc = run_z3ed(
        args.z3ed,
        "dungeon-describe-room",
        private,
        "--room=0xC4",
        "--include-relationships",
    )
    pot5 = pot_desc["pot_items"]["items"][pot_cfg["index"]]
    if pot5["position"] != pot_cfg["new_position"]:
        if pot5["position"] != pot_cfg["expect_position"] or pot5["item_id"] != pot_cfg["expect_item"]:
            raise ValueError(f"$C4 pot[{pot_cfg['index']}] unexpected before state: {pot5}")
        run_z3ed(
            args.z3ed,
            "dungeon-set-pot-item",
            private,
            "--room=0xC4",
            f"--index={pot_cfg['index']}",
            f"--expect-position={pot_cfg['expect_position']}",
            f"--new-position={pot_cfg['new_position']}",
            f"--expect-item={pot_cfg['expect_item']}",
            f"--item={pot_cfg['new_item']}",
            *common_write,
        )

    # Cold readback after layout, sprite, and pot updates.
    after_room = run_z3ed(
        args.z3ed,
        "dungeon-describe-room",
        private,
        "--room=0xC4",
        "--include-objects",
        "--include-relationships",
    )
    if any(item["pair_status"] != "paired" for item in after_room["pot_items"]["items"]):
        raise ValueError("$C4 pot items still contain unpaired rows")

    # Apply timber rail custom collision (0xB6 station ends, 0xB0 horizontal rail interior).
    ends = sorted(
        (v["x"], v["y"])
        for v in after_room["objects"]
        if int(v["object_id"], 16) == 0xF83
    )
    if len(ends) != 2 or ends[0] == ends[1]:
        raise ValueError(f"$C4 expected 2 distinct 0xF83 rail endpoints, got {ends}")
    (x1, y1), (x2, y2) = ends
    horizontal = y1 == y2
    if not (horizontal or x1 == x2):
        raise ValueError(f"$C4 rail endpoints must align cardinally: {ends}")
    interior_tile = 0xB0 if horizontal else 0xB1
    rail_cells = {
        (x, y): (0xB6 if (x, y) in ends else interior_tile)
        for y in range(y1, y2 + 1)
        for x in range(x1, x2 + 1)
    }
    coll_before = run_z3ed(
        args.z3ed,
        "dungeon-list-custom-collision",
        private,
        "--room=0xC4",
        "--nonzero",
    )["Dungeon Custom Collision"]
    existing_map = {
        (t["x"], t["y"]): int(t["tile"], 16) for t in coll_before.get("tiles", [])
    }
    if existing_map != rail_cells:
        tile_spec = ";".join(
            f"{x},{y},0x{val:02X}" for (x, y), val in sorted(rail_cells.items())
        )
        run_z3ed(
            args.z3ed,
            "dungeon-set-collision-tile",
            private,
            "--room=0xC4",
            f"--tiles={tile_spec}",
            "--allow-lyra-layout-writes",
            "--write",
        )
        coll_readback = run_z3ed(
            args.z3ed,
            "dungeon-list-custom-collision",
            private,
            "--room=0xC4",
            "--nonzero",
        )["Dungeon Custom Collision"]
    else:
        coll_readback = coll_before
    if coll_readback["nonzero_tiles"] != len(rail_cells):
        raise ValueError(
            f"$C4 custom collision expected {len(rail_cells)} tiles, got {coll_readback['nonzero_tiles']}"
        )

    # Check two-sided rail access model on staged upper tile-type grid.
    grid_rows = run_z3ed(
        args.z3ed, "dungeon-tile-types", private, "--room=0xC4", "--layer=upper"
    )["layers"][0]["rows"]
    grid = [[int(cell, 16) for cell in row.split()] for row in grid_rows]
    doors_by_room = {}
    for rid in ("c5", "c4", "c3", "b3", "b4"):
        d = run_z3ed(args.z3ed, "dungeon-describe-room", private, f"--room=0x{rid}")
        doors_by_room[rid] = [
            {"side": v["direction"], "x": v["tile_x"], "y": v["tile_y"], "kind": v["type"]}
            for v in d["doors"]
        ]
    access_report = check_two_sided_rail_access(after_room, grid, doors_by_room)

    # Art graft synthesis (BG Sheet $23 rail glyphs + optional retail OBJ Sheet $29 platform graft).
    retail_path = args.retail_rom
    if retail_path is not None and not retail_path.is_file():
        if args.require_retail_rom:
            raise ValueError(f"missing required retail ROM: {retail_path}")
        retail_path = None
    art_result = build_art_grafts(private.read_bytes(), recipe, retail_path)

    for backup in folder.glob("*_backup_*"):
        backup.unlink()

    summary = {
        "room": "0xC4",
        "sha256": sha256_bytes(private.read_bytes()),
        "object_records": len(after_room["objects"]),
        "sprite_count": len(after_room["sprites"]),
        "bubble_pos": [after_room["sprites"][5]["x"], after_room["sprites"][5]["y"]],
        "pot5_paired": after_room["pot_items"]["items"][5]["pair_status"] == "paired",
        "rail_endpoints": ends,
        "rail_collision_tiles": len(rail_cells),
        "rail_interior_tile": f"0x{interior_tile:02X}",
        "access_check": access_report,
        "art_graft": {
            "bg_rail_tiles": art_result["bg_rail_tiles"],
            "bg_lz2_bytes": len(art_result["bg_lz2"]),
            "obj_platform_grafted": art_result["obj_platform_grafted"],
            "obj_changed_tiles": art_result["obj_changed_tiles"],
            "preserved_wizzrobe_tiles": art_result["preserved_wizzrobe_tiles"],
        },
    }
    return private, summary, art_result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rom", type=Path, required=True, help="read-only authoring ROM")
    parser.add_argument("--manifest", type=Path, required=True, help="matching hack_manifest.json")
    parser.add_argument(
        "--retail-rom",
        type=Path,
        default=DEFAULT_RETAIL_ROM,
        help="optional US ALTTP retail ROM for Sheet $29 4-tile Somaria platform graft",
    )
    parser.add_argument("--require-retail-rom", action="store_true")
    parser.add_argument("--z3ed", default="z3ed")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--stage-dir", type=Path, help="destination for ship-c4-stepped-hold.sfc")
    args = parser.parse_args()
    try:
        out = ensure_safe_stage_dir(args.stage_dir)
        with tempfile.TemporaryDirectory(dir=out) as tmp:
            staged, summary, art_result = stage(args, Path(tmp))
            digest = summary["sha256"]
            if out is not None:
                target = out / staged.name
                if target.is_symlink() or target.resolve() == args.rom.resolve():
                    raise ValueError(f"invalid stage target: {target}")
                try:
                    os.link(staged, target)
                except FileExistsError:
                    if not target.is_file() or sha256_bytes(target.read_bytes()) != digest:
                        raise ValueError(f"stage target already contains different data: {target}")
                (out / "ship_cargo_rail.slot5.lz2").write_bytes(art_result["bg_lz2"])
                if art_result["obj_lz2"] is not None:
                    (out / "ship_cargo_platform.obj2.lz2").write_bytes(art_result["obj_lz2"])
                (out / "ship-c4-stepped-hold.summary.json").write_text(
                    json.dumps(summary, indent=2) + "\n", encoding="utf-8"
                )
            print(json.dumps(summary, indent=2))
    except (OSError, ValueError) as error:
        parser.exit(1, f"{parser.prog}: {error}\n")


if __name__ == "__main__":
    main()

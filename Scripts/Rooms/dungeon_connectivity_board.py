#!/usr/bin/env python3
"""Stitch native room renders on the underworld address grid.

Ticks indicate reciprocal, aligned outer door records, not playable routes.
Stairs are listed separately; they never move rooms or invent adjacency.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "Scripts" / "Tools"))
import oracle_render

ROOM_PX = 512
LABEL_H = 18
GAP = 8
BG = (12, 18, 32, 255)


def z3ed_bin() -> Path:
    return oracle_render.resolve_tool()


def run_json(cmd: list[str]) -> dict:
    out = subprocess.run(cmd, capture_output=True, text=True)
    if out.returncode != 0:
        raise RuntimeError(f"{' '.join(cmd[:4])}…: {out.stderr.strip()[:400]}")
    text = out.stdout
    result = json.loads(text[text.index("{") :])
    if result.get("status") in ("error", "failed") or result.get("error"):
        raise RuntimeError(f"Native command failed: {result}")
    return result


def export_doors_and_stairs(
    z3ed: Path, rom: Path, project: Path, room: int
) -> tuple[list[dict], list[dict]]:
    j = run_json(
        [
            str(z3ed),
            "dungeon-export-room",
            f"--rom={rom}",
            f"--project-context={project}",
            f"--room={room:#x}",
            "--format=json",
        ]
    )
    return list(j.get("doors") or []), list(j.get("staircases") or j.get("stairs") or [])


def render_room(
    z3ed: Path,
    rom: Path,
    project: Path,
    room: int,
    out: Path,
    entrance: int,
    ignore_legacy: bool,
) -> Path:
    out.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        str(z3ed),
        "dungeon-render",
        f"--rom={rom}",
        f"--project-context={project}",
        f"--room={room:#x}",
        f"--graphics-entrance={entrance:#x}",
        f"--output={out}",
        "--format=json",
    ]
    if ignore_legacy:
        cmd.append("--ignore-legacy-tile-patterns")
    run_json(cmd)
    return out


def grid_neighbors(room: int) -> dict[str, int]:
    neighbors = {}
    if room >= 0x10:
        neighbors["North"] = room - 0x10
    if room < 0x140:
        neighbors["South"] = room + 0x10
    if room % 16:
        neighbors["West"] = room - 1
    if room % 16 != 15:
        neighbors["East"] = room + 1
    return neighbors


def outer_door(door: dict) -> bool:
    x, y = door.get("tile_x"), door.get("tile_y")
    if type(x) is not int or type(y) is not int or not (0 <= x < 64 and 0 <= y < 64):
        return False
    return {"North": y <= 8, "South": y >= 56,
            "West": x <= 8, "East": x >= 56}.get(door.get("direction"), False)


def paired_doors(rooms: list[int], door_map: dict[int, list[dict]]) -> list[dict]:
    """Conservative static matches; excludes stairs, missing coords and row wrap.

    Matching records do not prove door type compatibility, state, or traversal.
    Keep both source records so a reviewer can inspect those separate questions.
    """
    result = []
    for room in rooms:
        for door in door_map.get(room, []):
            direction = door.get("direction")
            if direction not in ("East", "South") or not outer_door(door):
                continue
            target = grid_neighbors(room).get(direction)
            if target not in rooms:
                continue
            opposite = "West" if direction == "East" else "North"
            axis = "tile_y" if direction == "East" else "tile_x"
            for partner in door_map.get(target, []):
                if (partner.get("direction") == opposite and outer_door(partner)
                        and door[axis] == partner[axis]):
                    result.append({"source": room, "target": target,
                                   "direction": direction, "axis_tile": door[axis],
                                   "source_door": door, "target_door": partner,
                                   "evidence": "aligned_reciprocal_records",
                                   "traversal_proven": False})
    return result


def stair_targets(stairs: list[dict]) -> list[int]:
    out = []
    for stair in stairs:
        label = str(stair.get("label") or "")
        # z3ed labels spiral stairs as "To <decimal room id>".
        if not label.lower().startswith("to "):
            continue
        try:
            out.append(int(label.split()[-1], 0))
        except ValueError:
            continue
    return out


def place_rooms(
    rooms: list[int],
    door_map: dict[int, list[dict]],
    stair_map: dict[int, list[dict]] | None = None,
) -> dict[int, tuple[int, int]]:
    """Preserve physical address positions even when disconnected or on stairs."""
    if not rooms:
        return {}
    origin = rooms[0]
    return {room: (room % 16 - origin % 16, room // 16 - origin // 16)
            for room in rooms}


def stitch(
    placements: dict[int, tuple[int, int]],
    pngs: dict[int, Path],
    labels: dict[int, str],
    out: Path,
    connections: list[dict] | None = None,
) -> dict:
    xs = [p[0] for p in placements.values()]
    ys = [p[1] for p in placements.values()]
    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)
    cols = max_x - min_x + 1
    rows = max_y - min_y + 1
    cell_w = ROOM_PX + GAP
    cell_h = ROOM_PX + LABEL_H + GAP
    board = Image.new("RGBA", (cols * cell_w + GAP, rows * cell_h + GAP + LABEL_H), BG)
    draw = ImageDraw.Draw(board)
    try:
        font = ImageFont.load_default()
    except Exception:
        font = None
    draw.text((GAP, rows * cell_h + GAP),
              "Address grid. Blue: aligned door records, not proven routes. Stairs: JSON.",
              fill=(220, 230, 245, 255), font=font)
    meta = {"cells": {}, "cols": cols, "rows": rows}
    for room, (gx, gy) in placements.items():
        col = gx - min_x
        row = gy - min_y
        x = GAP + col * cell_w
        y = GAP + row * cell_h
        label = labels.get(room, f"${room:02X}")
        draw.text((x + 4, y), label, fill=(220, 230, 245, 255), font=font)
        img = Image.open(pngs[room]).convert("RGBA")
        if img.size != (ROOM_PX, ROOM_PX):
            img = img.resize((ROOM_PX, ROOM_PX), Image.NEAREST)
        board.alpha_composite(img, (x, y + LABEL_H))
        meta["cells"][f"{room:#x}"] = {
            "grid": [gx, gy],
            "px": [x, y + LABEL_H],
            "label": label,
        }
    # Only actual aligned door records get ticks, at their native door axis.
    for connection in connections or []:
        gx, gy = placements[connection["source"]]
        ax = GAP + (gx - min_x) * cell_w
        ay = GAP + (gy - min_y) * cell_h + LABEL_H
        axis_px = connection["axis_tile"] * 8 + 16
        if connection["direction"] == "East":
            x0, y0 = ax + ROOM_PX, ay + axis_px
            draw.rectangle([x0, y0 - 3, x0 + GAP, y0 + 3], fill=(90, 160, 220, 255))
        else:
            x0, y0 = ax + axis_px, ay + ROOM_PX
            draw.rectangle([x0 - 3, y0, x0 + 3, y0 + LABEL_H + GAP], fill=(90, 160, 220, 255))
    out.parent.mkdir(parents=True, exist_ok=True)
    board.save(out)
    meta["out"] = str(out)
    meta["size"] = list(board.size)
    return meta


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--rom", type=Path, required=True)
    ap.add_argument("--project-context", type=Path, required=True)
    ap.add_argument(
        "--rooms",
        required=True,
        help="comma-separated hex room ids, first room is board origin",
    )
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--graphics-entrance", type=lambda s: int(s, 0), required=True)
    ap.add_argument("--cache-dir", type=Path)
    ap.add_argument("--ignore-legacy-tile-patterns", action="store_true", default=True)
    ap.add_argument("--no-ignore-legacy-tile-patterns", action="store_false", dest="ignore_legacy_tile_patterns")
    ap.add_argument("--labels", type=Path, help="optional JSON map of room hex -> label")
    args = ap.parse_args()

    rooms = [int(part.strip(), 0) for part in args.rooms.split(",") if part.strip()]
    if not rooms:
        ap.error("no rooms")
    if any(not 0 <= room < 0x150 for room in rooms) or len(set(rooms)) != len(rooms):
        ap.error("rooms must be unique ids in 0x000..0x14F")
    source_sha = hashlib.sha256(args.rom.read_bytes()).hexdigest()
    oracle_render.matched_project(args.rom, args.project_context)
    z3ed = z3ed_bin()
    cache = args.cache_dir or (args.out.parent / "room_pngs")
    labels = {}
    if args.labels and args.labels.exists():
        raw = json.loads(args.labels.read_text())
        labels = {int(k, 0): v for k, v in raw.items()}
    for room in rooms:
        labels.setdefault(room, f"${room:03X}")

    door_map = {}
    stair_map = {}
    pngs = {}
    for room in rooms:
        doors, stairs = export_doors_and_stairs(
            z3ed, args.rom, args.project_context, room
        )
        door_map[room] = doors
        stair_map[room] = stairs
        png = cache / f"{room:02X}.png"
        render_room(
            z3ed,
            args.rom,
            args.project_context,
            room,
            png,
            args.graphics_entrance,
            args.ignore_legacy_tile_patterns,
        )
        pngs[room] = png

    placements = place_rooms(rooms, door_map, stair_map)
    if hashlib.sha256(args.rom.read_bytes()).hexdigest() != source_sha:
        raise RuntimeError("ROM changed during board export; discard mixed-source renders")
    connections = paired_doors(rooms, door_map)
    meta = stitch(placements, pngs, labels, args.out, connections)
    meta.update({"rom_sha256": source_sha,
                 "graphics_entrance": args.graphics_entrance,
                 "layout": "underworld_address_grid",
                 "evidence": "static door records; not traversal or floor/storey proof",
                 "connections": connections,
                 "stairs": {f"{r:#x}": s for r, s in stair_map.items()},
                 "stair_targets": {f"{r:#x}": stair_targets(s) for r, s in stair_map.items()}})
    meta["doors"] = {
        f"{room:#x}": [
            {
                "direction": d.get("direction"),
                "type": d.get("type"),
                "type_id": d.get("type_id"),
                "tile": [d.get("tile_x"), d.get("tile_y")],
            }
            for d in doors
        ]
        for room, doors in door_map.items()
    }
    meta_path = args.out.with_suffix(".json")
    meta_path.write_text(json.dumps(meta, indent=2) + "\n")
    print(json.dumps({"out": str(args.out), "meta": str(meta_path), "placements": {
        f"{r:#x}": list(p) for r, p in placements.items()
    }}, indent=2))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (RuntimeError, ValueError, OSError) as exc:
        print(f"dungeon_connectivity_board: {exc}", file=sys.stderr)
        raise SystemExit(1)

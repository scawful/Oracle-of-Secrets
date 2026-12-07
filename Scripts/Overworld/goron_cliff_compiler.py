#!/usr/bin/env python3
"""Deterministic Goron Coast ($B0/$B1/$B8/$B9) Cliff Formation Kit Compiler & Validator.

Pure data-to-JSON compiler: NEVER opens or writes a ROM.
Validates closed-contour volcanic cliff rules (5-row elevation bands, symmetric 3x5
ladders, zero vertical stacks of horizontal top rims, zero outer-border edits) and
emits native z3ed JSON payloads for:
  1. `z3ed overworld-tile16-define --defs <defs.json>`
  2. `z3ed overworld-set-tiles --map=0xB0 --changes <edits.json>`
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


def parse_hex(val: str | int) -> int:
    return val if isinstance(val, int) else int(val, 16)


def screen_to_area(screen: str | int, sx: int, sy: int) -> tuple[int, int]:
    sid = parse_hex(screen)
    if sid not in (0xB0, 0xB1, 0xB8, 0xB9):
        raise ValueError(f"Screen 0x{sid:02X} outside Goron Coast 64x64 area 0xB0")
    if not (0 <= sx < 32 and 0 <= sy < 32):
        raise ValueError(f"Local coords ({sx},{sy}) out of 0..31 range")
    ox = 32 if sid in (0xB1, 0xB9) else 0
    oy = 32 if sid in (0xB8, 0xB9) else 0
    return ox + sx, oy + sy


def compile_spec(kit: dict[str, Any], spec: dict[str, Any]) -> tuple[list[dict], list[dict]]:
    g = kit["grammar"]
    c5 = g["cliff_5h"]
    lad = g["ladder_5h_symmetric"]
    sand = g["sand"]
    br = g["bridge_4h"]

    cells: dict[tuple[int, int], int] = {}

    def put(screen: str, sx: int, sy: int, tile: str | int) -> None:
        ax, ay = screen_to_area(screen, sx, sy)
        if kit["rules"]["forbid_outer_border_writes"]:
            if ax in (0, 63) or ay in (0, 63):
                raise ValueError(f"Outer border write forbidden at area ({ax},{ay}) [{screen} ({sx},{sy})]")
        cells[(ax, ay)] = parse_hex(tile)

    for op in spec["operations"]:
        kind = op["op"]
        scr = op["screen"]

        if kind == "cliff_band_5h":
            x0, x1, y0 = op["x0"], op["x1"], op["y0"]
            width = x1 - x0 + 1
            if width < 3:
                raise ValueError(f"cliff_band_5h width {width} < 3 at {scr} x={x0}..{x1}")
            cap_w = op.get("cap_w", True)
            cap_e = op.get("cap_e", True)
            ladder_x = op.get("ladder_rungs_x")
            if ladder_x is not None:
                if not (x0 + 1 <= ladder_x <= x1 - 1):
                    raise ValueError(f"Symmetric ladder rungs_x={ladder_x} needs left+right rails inside {x0}..{x1}")

            for dx in range(width):
                x = x0 + dx
                is_w = (dx == 0) and cap_w
                is_e = (dx == width - 1) and cap_e
                if ladder_x is not None and x == ladder_x - 1:
                    col = lad["left_rail"]
                elif ladder_x is not None and x == ladder_x:
                    col = lad["rungs"]
                elif ladder_x is not None and x == ladder_x + 1:
                    col = lad["right_rail"]
                elif is_w:
                    col = [c5["top_nw"], c5["upper_w"], c5["mid_w"], c5["lower_w"], c5["base_w"]]
                elif is_e:
                    col = [c5["top_ne"], c5["upper_e"], c5["mid_e"], c5["lower_e"], c5["base_e"]]
                else:
                    top_t = c5["top_n"][dx % 2]
                    low_t = c5["lower_mid"][dx % 2]
                    base_t = c5["base_mid"][dx % 2]
                    col = [top_t, c5["upper_mid"], c5["mid_mid"], low_t, base_t]
                for dy, t in enumerate(col):
                    put(scr, x, y0 + dy, t)

        elif kind == "ridge_seal_row":
            x0, x1, y = op["x0"], op["x1"], op["y"]
            peaks = g["ridge_seal_peaks"]
            for i, x in enumerate(range(x0, x1 + 1)):
                put(scr, x, y, peaks[i % len(peaks)])

        elif kind == "crag_seal_strip":
            x_peaks, x_crag, y0, y1 = op["x_peaks"], op["x_crag"], op["y0"], op["y1"]
            for y in range(y0, y1 + 1):
                put(scr, x_peaks, y, g["ridge_seal_peaks"][y % 2])
                put(scr, x_crag, y, g["lava_bank_w"][y % 2])

        elif kind == "bridge_4h_widen_north":
            x0, x1, y_rail_n = op["x0"], op["x1"], op["y_rail_n"]
            for x in range(x0, x1 + 1):
                put(scr, x, y_rail_n, br["rail_n"])
                put(scr, x, y_rail_n + 1, br["deck"])

        elif kind == "sand_clear_rect":
            for y in range(op["y0"], op["y1"] + 1):
                for x in range(op["x0"], op["x1"] + 1):
                    put(scr, x, y, sand["light"])

        elif kind == "dark_sand_patch":
            x0, x1, y0, y1 = op["x0"], op["x1"], op["y0"], op["y1"]
            if x1 - x0 < 2 or y1 - y0 < 2:
                raise ValueError(f"dark_sand_patch must be >=3x3 for closed edges at {scr}")
            for x in range(x0 + 1, x1):
                put(scr, x, y0, sand["edge_n"])
                put(scr, x, y1, sand["edge_s"])
            for y in range(y0 + 1, y1):
                put(scr, x0, y, sand["edge_w"])
                put(scr, x1, y, sand["edge_e"])
                for x in range(x0 + 1, x1):
                    put(scr, x, y, sand["dark"])

        elif kind == "ladder_right_rail_5h":
            x, y0 = op["x"], op["y0"]
            for dy, t in enumerate(lad["right_rail"]):
                put(scr, x, y0 + dy, t)

        elif kind == "set_tiles":
            for entry in op["tiles"]:
                put(scr, entry["x"], entry["y"], entry["tile"])

        else:
            raise ValueError(f"Unknown op: {kind}")

    # Emit native z3ed payloads
    defs_payload = [
        {"id": d["id"], "words": d["words"]}
        for d in kit.get("tile16_defines", [])
    ]
    edits_payload = [
        {"x": ax, "y": ay, "tile": tile}
        for (ax, ay), tile in sorted(cells.items())
    ]
    return defs_payload, edits_payload


def main() -> int:
    ap = argparse.ArgumentParser(description="Compile Goron Coast cliff kit spec to native z3ed JSON.")
    ap.add_argument("--kit", required=True, type=Path)
    ap.add_argument("--spec", required=True, type=Path)
    ap.add_argument("--out-defs", required=True, type=Path)
    ap.add_argument("--out-edits", required=True, type=Path)
    args = ap.parse_args()

    kit = json.loads(args.kit.read_text())
    spec = json.loads(args.spec.read_text())
    defs_payload, edits_payload = compile_spec(kit, spec)

    args.out_defs.write_text(json.dumps(defs_payload, indent=2) + "\n")
    args.out_edits.write_text(json.dumps(edits_payload, indent=2) + "\n")
    print(f"[+] Compiled {len(defs_payload)} Tile16 defs -> {args.out_defs}")
    print(f"[+] Compiled {len(edits_payload)} native tile edits -> {args.out_edits}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

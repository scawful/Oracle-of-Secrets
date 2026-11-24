#!/usr/bin/env python3
"""Stage D5 Glacia v4 palettes, Room 0x0BE diag fix, and Snowpeak pines ($E7).

Dry-run by default; requires `--out` and refuses live `.yazeproj` / `Roms/` paths.
Carries ONLY the scoped changes without touching layout, cliffs, stairs, or shelves:
  1. Compress `Data/graphics/snowpeak_pine/snowpeak_pine_gE7_slot0.txt` (LZ2) into
     free Bank $23 space and bind Bank $23 global sheet $E7 to it.
  2. Set Slot 0 = $E7 on Maps $03-$07 in both PC_ZS_TILE_GFX_ARR (0x140480) and
     OOSOW192 `gfx` table, and reseal OOSOW192 directory CRC (`lnl`/`ctp`).
  3. Define 16 unused Tile16s (`0x74D..0x751, 0x753, 0x755, 0x759..0x75C, 0x75F, 0x763, 0x764, 0x76D, 0x79F`)
     for the 4x4 conifer tree (`Pal 6 HIGH`, original quadrant priority preserved) and swap ONLY
     the snowy tree Tile16 cells (`0x6E2..0x6E1`) on Maps $03 (104 cells / 7 trees
     incl. seam-left) and $04 (72 cells / 4.5 trees incl. seam-right).
  4. Patch Room 0x0BE object [30] at PC 0x148B6F: `88 b3 11` -> `88 b3 0D`.
  5. Write promoted v4 90-word palettes from `glacia_cave_art17.kit.json` and
     `glacia_estate_timber.kit.json` into `dungeon_main[18]` ($24, PC 0x0DE3DC) and
     `dungeon_main[19]` ($26, PC 0x0DE490) for live Yaze Palette Editor editing.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import struct
import sys
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "Scripts" / "Build"))
sys.path.insert(0, str(ROOT / "Scripts" / "Generate"))
sys.path.insert(0, str(ROOT / "Scripts" / "Proposals"))

import check_tile16_pins as ctp  # noqa: E402
import gen_wall_profiles as gw  # noqa: E402
import lyra_native_loaders as lnl  # noqa: E402
import lz2 as lz2_mod  # noqa: E402
import sheet_codec  # noqa: E402
import stage_glacia_citadel_exterior as sgce  # noqa: E402

PINE_SHEET_ID = 0xE7
PINE_SOURCE = ROOT / "Data" / "graphics" / "snowpeak_pine" / "snowpeak_pine_gE7_slot0.txt"
SNOWPEAK_MAPS = (0x03, 0x04, 0x05, 0x06, 0x07)
PINE_TARGET_MAPS = (0x03, 0x04)

PC_ZS_TILE_GFX_ARR = 0x140480
PC_OOSG_GLOBAL_BANK = sgce.snes_to_pc(0x23FD00)
PC_OOSG_GLOBAL_HIGH = sgce.snes_to_pc(0x23FE00)
PC_OOSG_GLOBAL_LOW = sgce.snes_to_pc(0x23FF00)

PC_ROOM_0BE_DIAG_30 = 0x148B6F
ROOM_0BE_PREIMAGE = b"\x88\xb3\x11"
ROOM_0BE_AFTER = b"\x88\xb3\x0d"

PC_DUNGEON_MAIN_18 = 0x0DE3DC  # $24 Glacia Caves B1
PC_DUNGEON_MAIN_19 = 0x0DE490  # $26 Glacia Citadel Upper

ORIG_TREE_GRID: tuple[tuple[int, ...], ...] = (
    (0x6E2, 0x36A, 0x36B, 0x6E3),
    (0x36F, 0x370, 0x371, 0x372),
    (0x376, 0x377, 0x378, 0x379),
    (0x6E0, 0xDE1, 0xDE2, 0x6E1),
)
PINE_TREE_GRID: tuple[tuple[int, ...], ...] = (
    (0x74D, 0x74E, 0x74F, 0x750),
    (0x751, 0x753, 0x755, 0x759),
    (0x75A, 0x75B, 0x75C, 0x75F),
    (0x763, 0x764, 0x76D, 0x79F),
)
ORIG_TO_PINE: dict[int, int] = {
    ORIG_TREE_GRID[r][c]: PINE_TREE_GRID[r][c]
    for r in range(4)
    for c in range(4)
}

PINE_TILE16_DEFS: tuple[tuple[int, tuple[int, int, int, int], tuple[int, int, int, int]], ...] = (
    (0x74D, (0x196A, 0x1941, 0x1950, 0x1951), (0x193B, 0x193B, 0x1803, 0x1800)),
    (0x74E, (0x1942, 0x1942, 0x1952, 0x1953), (0x3801, 0x3802, 0xB808, 0xF809)),
    (0x74F, (0x1960, 0x1961, 0x1970, 0x1971), (0x7802, 0x7801, 0xB809, 0xF808)),
    (0x750, (0x3962, 0x7962, 0x3971, 0xF971), (0x193B, 0x193B, 0x5800, 0x5803)),
    (0x751, (0x194B, 0x194C, 0x195B, 0x195C), (0x3806, 0x380A, 0xF816, 0x3811)),
    (0x753, (0x596B, 0x187B, 0x5959, 0x597C), (0xF824, 0xF810, 0xF812, 0xF813)),
    (0x755, (0x5961, 0x5960, 0x5971, 0x5970), (0xB810, 0xB824, 0xB813, 0xB812)),
    (0x759, (0x195A, 0x595A, 0x1977, 0x5977), (0x780A, 0x7806, 0x7811, 0xB816)),
    (0x75A, (0x394C, 0x394C, 0x3CC4, 0x3CC5), (0xB826, 0xB814, 0x9827, 0xF815)),
    (0x75B, (0x394C, 0x394C, 0x7CC5, 0x7CC4), (0x3804, 0xB805, 0xB820, 0xB821)),
    (0x75C, (0x195B, 0x195C, 0x1943, 0x5943), (0xF805, 0x7804, 0xF821, 0xF820)),
    (0x75F, (0x195C, 0x195C, 0x1943, 0x5943), (0xF814, 0xF826, 0xB815, 0xD827)),
    (0x763, (0x1965, 0x5965, 0x08A0, 0x08A0), (0x9830, 0x9822, 0x5831, 0x193B)),
    (0x764, (0x196C, 0x196C, 0x1942, 0x1942), (0xD823, 0xD825, 0x9832, 0x9836)),
    (0x76D, (0x08B6, 0x585A, 0x585A, 0x08F1), (0x9825, 0x9823, 0xD836, 0xD832)),
    (0x79F, (0x19A4, 0x59A4, 0x08F1, 0x08F1), (0xD822, 0xD830, 0x193B, 0xD837)),
)


def _kit_full_palette_bytes(rom: bytes, kit_name: str) -> bytes:
    kit = json.loads((ROOT / "Dungeons" / "Data" / "kits" / f"{kit_name}.kit.json").read_text(encoding="utf-8"))
    pal_spec = kit["palette"]
    words = list(gw.palette(rom, gw.hx(pal_spec["copy_of"])))
    for sp in pal_spec["splices"]:
        first = int(sp["first"])
        for i, ws in enumerate(sp["words"]):
            words[first + i] = gw.hx(ws)
    assert len(words) == 90
    return struct.pack("<90H", *words)


def _write_snes_ptr(buf: bytearray, sheet_id: int, snes_addr: int) -> None:
    buf[PC_OOSG_GLOBAL_BANK + sheet_id] = (snes_addr >> 16) & 0xFF
    buf[PC_OOSG_GLOBAL_HIGH + sheet_id] = (snes_addr >> 8) & 0xFF
    buf[PC_OOSG_GLOBAL_LOW + sheet_id] = snes_addr & 0xFF


def _stage_pine_sheet(buf: bytearray, *, apply: bool) -> dict[str, Any]:
    raw_sheet = sheet_codec.grid_to_sheet(sheet_codec.text_to_grid(PINE_SOURCE.read_text(encoding="utf-8")))
    comp = lz2_mod.compress(raw_sheet)
    cur_snes = sgce._sheet_snes(buf, PINE_SHEET_ID)
    if cur_snes not in (0, 0xFFFFFF):
        cur_pc = sgce.snes_to_pc(cur_snes)
        existing = bytes(buf[cur_pc : cur_pc + len(comp)])
        if existing == comp:
            return {
                "sheet_id": f"0x{PINE_SHEET_ID:02X}",
                "status": "already_applied",
                "snes_addr": f"${cur_snes:06X}",
                "pc_offset": f"0x{cur_pc:06X}",
                "compressed_bytes": len(comp),
            }
        raise RuntimeError(
            f"Sheet $E7 already claimed at ${cur_snes:06X} with different content ({len(comp)} B)"
        )

    exts = sgce._occupied_sheet_extents(bytes(buf))
    dest_pc = sgce._find_free_bank23_span(buf, exts, len(comp))
    if not all(b in (0x00, 0xFF) for b in buf[dest_pc : dest_pc + len(comp)]):
        raise RuntimeError(f"Bank $23 target 0x{dest_pc:06X}..0x{dest_pc + len(comp):06X} is not uniform fill")
    snes_addr = sgce.pc_to_snes(dest_pc)
    if apply:
        buf[dest_pc : dest_pc + len(comp)] = comp
        _write_snes_ptr(buf, PINE_SHEET_ID, snes_addr)
    return {
        "sheet_id": f"0x{PINE_SHEET_ID:02X}",
        "status": "pending",
        "snes_addr": f"${snes_addr:06X}",
        "pc_offset": f"0x{dest_pc:06X}",
        "compressed_bytes": len(comp),
        "decoded_sha256": hashlib.sha256(raw_sheet).hexdigest(),
    }


def stage_glacia_v4_and_snowpeak_pines(
    rom_path: Path, *, out_path: Path | None = None, z3ed_bin: str | None = None
) -> dict[str, Any]:
    apply_now = out_path is not None
    safe_out = sgce.validate_safe_output(out_path, rom_path) if apply_now else None
    z3ed = sgce.find_z3ed(z3ed_bin)

    raw = rom_path.read_bytes()
    before_sha = sgce.sha256_bytes(raw)
    revision = struct.unpack_from("<H", raw, lnl.DIRECTORY_PC + 8)[0]
    capacity, tail_actor_bank, entries_map = lnl.read_native_directory(
        raw, experimental_page_tile16=True
    )
    dir_entries = [(eid, addr, sz) for eid, (addr, sz) in sorted(entries_map.items())]
    native_tables = ctp.table_family_addresses(entries_map)
    pc_t16 = ctp.tile16_table_pc(raw)
    buf = bytearray(raw)

    # 1. Stage Sheet $E7 into Bank $23
    sheet_rep = _stage_pine_sheet(buf, apply=apply_now)

    # 2. Set Slot 0 = $E7 on Maps $03-$07 in both PC_ZS_TILE_GFX_ARR and OOSOW192 gfx
    gfx_actions: list[dict[str, Any]] = []
    for map_id in SNOWPEAK_MAPS:
        for tbl_name, tbl_pc in (("PC_ZS_TILE_GFX_ARR", PC_ZS_TILE_GFX_ARR), ("OOSOW192_gfx", native_tables["gfx"])):
            off = tbl_pc + map_id * 8
            cur = buf[off]
            if cur == PINE_SHEET_ID:
                status = "already_applied"
            elif cur == 0x3A:
                status = "pending"
                if apply_now:
                    buf[off] = PINE_SHEET_ID
            else:
                raise RuntimeError(f"{tbl_name} map 0x{map_id:02X} slot 0 unexpected byte 0x{cur:02X} (expected 0x3A or 0xE7)")
            gfx_actions.append({"table": tbl_name, "map": f"0x{map_id:02X}", "status": status})

    # 3. Patch Room 0x0BE [30] diag 0x0011 -> 0x000D
    cur_diag = bytes(buf[PC_ROOM_0BE_DIAG_30 : PC_ROOM_0BE_DIAG_30 + 3])
    if cur_diag == ROOM_0BE_AFTER:
        diag_status = "already_applied"
    elif cur_diag == ROOM_0BE_PREIMAGE:
        diag_status = "pending"
        if apply_now:
            buf[PC_ROOM_0BE_DIAG_30 : PC_ROOM_0BE_DIAG_30 + 3] = ROOM_0BE_AFTER
    else:
        raise RuntimeError(f"Room 0x0BE diag [30] preimage mismatch: got {cur_diag.hex()}")
    diag_rep = {
        "name": "room_0BE_diag_30",
        "pc_offset": f"0x{PC_ROOM_0BE_DIAG_30:06X}",
        "status": diag_status,
    }

    # 4. Sync dungeon_main[18] ($24) and dungeon_main[19] ($26) with promoted v4 kit palettes
    pal_actions: list[dict[str, Any]] = []
    for idx, off, kname in (
        (18, PC_DUNGEON_MAIN_18, "glacia_cave_art17"),
        (19, PC_DUNGEON_MAIN_19, "glacia_estate_timber"),
    ):
        target_pal = _kit_full_palette_bytes(raw, kname)
        cur_pal = bytes(buf[off : off + 180])
        if cur_pal == target_pal:
            status = "already_applied"
        else:
            status = "pending"
            if apply_now:
                buf[off : off + 180] = target_pal
        pal_actions.append({
            "group": "dungeon_main",
            "index": idx,
            "kit": kname,
            "pc_offset": f"0x{off:06X}",
            "status": status,
        })

    # 5. Verify 16 free Tile16 defs preimage
    t16_pending: list[dict[str, Any]] = []
    t16_already = 0
    for tid, pre_q, post_q in PINE_TILE16_DEFS:
        cur_q = struct.unpack_from("<4H", raw, pc_t16 + tid * 8)
        if cur_q == post_q:
            t16_already += 1
        elif cur_q == pre_q:
            t16_pending.append({"id": f"0x{tid:03X}", "quads": [f"0x{w:04X}" for w in post_q]})
        else:
            raise RuntimeError(f"Tile16 0x{tid:03X} preimage mismatch: got {[hex(x) for x in cur_q]}")

    # 6. Collect Map $03 & $04 snowy tree Tile16 swaps
    map32_table = ctp.decode_map32_table(raw)
    pine_values = set(ORIG_TO_PINE.values())
    ow_pending: list[dict[str, Any]] = []
    ow_already = 0
    for map_id in PINE_TARGET_MAPS:
        grid = ctp.decode_map16_grid(raw, map_id, map32_table, native_tables)
        for y, row in enumerate(grid):
            for x, val in enumerate(row):
                if val in ORIG_TO_PINE:
                    ow_pending.append({
                        "map": f"0x{map_id:02X}", "x": x, "y": y, "tile": f"0x{ORIG_TO_PINE[val]:04X}"
                    })
                elif val in pine_values:
                    ow_already += 1

    pending_total = (
        (1 if sheet_rep["status"] != "already_applied" else 0)
        + sum(1 for a in gfx_actions if a["status"] != "already_applied")
        + (1 if diag_rep["status"] != "already_applied" else 0)
        + sum(1 for p in pal_actions if p["status"] != "already_applied")
        + len(t16_pending)
        + len(ow_pending)
    )

    after_sha: str | None = None
    if apply_now:
        assert safe_out is not None
        safe_out.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="oos-glacia-v4-stage-") as td:
            work = Path(td) / "work.sfc"
            new_dir = lnl._encode_native_directory(
                bytes(buf), dir_entries, tail_actor_bank=tail_actor_bank, capacity=capacity, revision=revision
            )
            buf[lnl.DIRECTORY_PC : lnl.DIRECTORY_PC + lnl.DIRECTORY_SIZE] = new_dir
            lnl.read_native_directory(bytes(buf), experimental_page_tile16=True)
            work.write_bytes(bytes(buf))

            if t16_pending:
                defs_file = Path(td) / "pine_t16_defs.json"
                defs_file.write_text(json.dumps(t16_pending, indent=2) + "\n", encoding="utf-8")
                next_work = Path(td) / "work_t16.sfc"
                sgce.run_z3ed(z3ed, [
                    "overworld-tile16-define",
                    f"--rom={work}",
                    f"--defs={defs_file}",
                    f"--out={next_work}",
                    "--experimental-page-tile16",
                ])
                shutil.move(str(next_work), str(work))

            if ow_pending:
                tiles_file = Path(td) / "pine_ow_tiles.json"
                tiles_file.write_text(json.dumps(ow_pending, indent=2) + "\n", encoding="utf-8")
                sgce.run_z3ed(z3ed, [
                    "overworld-set-tiles",
                    f"--rom={work}",
                    f"--changes={tiles_file}",
                    "--write",
                    "--experimental-page-tile16",
                    "--format=json",
                ])

            # Cold readback check on staged output
            chk = work.read_bytes()
            _, _, chk_entries = lnl.read_native_directory(chk, experimental_page_tile16=True)
            chk_tables = ctp.table_family_addresses(chk_entries)
            chk_t16 = ctp.tile16_table_pc(chk)
            for map_id in SNOWPEAK_MAPS:
                assert chk[PC_ZS_TILE_GFX_ARR + map_id * 8] == PINE_SHEET_ID
                assert chk[chk_tables["gfx"] + map_id * 8] == PINE_SHEET_ID
            assert chk[PC_ROOM_0BE_DIAG_30 : PC_ROOM_0BE_DIAG_30 + 3] == ROOM_0BE_AFTER
            for tid, _, post_q in PINE_TILE16_DEFS:
                assert struct.unpack_from("<4H", chk, chk_t16 + tid * 8) == post_q
            chk_m32 = ctp.decode_map32_table(chk)
            for map_id in PINE_TARGET_MAPS:
                cg = ctp.decode_map16_grid(chk, map_id, chk_m32, chk_tables)
                rem = sum(1 for row in cg for v in row if v in ORIG_TO_PINE)
                assert rem == 0, f"Map 0x{map_id:02X} still has {rem} snowy tree cells!"

            shutil.copy2(work, safe_out)
            after_sha = sgce.sha256_file(safe_out)

    return {
        "mode": "apply" if apply_now else "dry-run",
        "input_rom": str(rom_path),
        "input_sha256": before_sha,
        "output_rom": str(safe_out) if safe_out else None,
        "output_sha256": after_sha,
        "pending_ops": pending_total,
        "pine_sheet": sheet_rep,
        "gfx_slots": gfx_actions,
        "room_0BE_diag_30": diag_rep,
        "dungeon_main_palettes": pal_actions,
        "tile16": {"total": len(PINE_TILE16_DEFS), "pending": len(t16_pending), "already_applied": t16_already},
        "snowpeak_tree_cells": {"pending": len(ow_pending), "already_applied": ow_already},
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--rom", type=Path, required=True, help="Input unpatched Rev5 ROM")
    ap.add_argument("--out", type=Path, default=None, help="Output staged ROM path (omit for dry-run)")
    ap.add_argument("--z3ed", type=str, default=None, help="Explicit path to z3ed binary")
    args = ap.parse_args(argv)
    try:
        report = stage_glacia_v4_and_snowpeak_pines(args.rom, out_path=args.out, z3ed_bin=args.z3ed)
    except PermissionError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 3
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

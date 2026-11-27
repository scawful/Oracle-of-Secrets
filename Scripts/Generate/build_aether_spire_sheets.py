#!/usr/bin/env python3
"""Build and verify Aether Spire (D8) OOSG v1 World-3 3BPP sheets & Yaze-editable packs.

Solves Q-OOS-03 (Slot-4 rolling BG1 clouds + Slot-6 Sheet $16 golden pipes coexistence)
and builds the D8 Palace-of-Winds Sandstone Slot-1 wall kit using OOSG v1 World-3:

  1. World-3 $EB (Slot 4, BG $100-$13F, LOW palette half):
     - Starts from base ROM Sheet $0E with Data/graphics/dungeon_bg_sheets.json 0x0E
       patches applied, preserving all 17 live-verified D8/$8C/$9C used Slot-4 tiles
       ($06,$07,$08,$0C,$16,$17,$18,$20,$21,$26,$27,$28,$2C,$30,$31,$38,$3C)
       plus all remaining 22 untouched tiles bit-for-bit.
     - Packs all 25 rolling BG1 cloud tiles ($00..$18 from sky-clouds-EA.txt)
       into 25 verified-free Slot-4 locals ($00..$05, $09..$0B, $0D..$15, $19..$1F).
     - Remaps Dungeons/sky_room_sky_data.asm (370 cells, 1110 B) to those exact locals.

  2. World-3 $ED (Slot 6, BG $180-$1BF, LOW palette half):
     - Starts from base ROM Sheet $1B, preserving $28..$3F bit-for-bit.
     - Grafts all 34 vanilla ALTTP Sheet $16 pipe tiles ($00..$0D, $10..$1D,
       $20..$21, $24..$27) with vanilla matte index 7 -> 0 so rounded pipe
       mouths render cleanly with zero yellow-square artifacts.

  3. World-3 $EC (Slot 1, BG $040-$07F, HIGH palette half):
     - Starts from base ROM Sheet $01, preserving $38..$3F ($078..$07F) bit-for-bit.
     - Packs all 56 unique Minish Cap Palace-of-Winds Sandstone glyphs
       (Data/graphics/editable/mc_kits/mc_sandstone/mc_sandstone_yaze_4bpp.bin)
       into $00..$37 ($040..$077) with exact WallSel words & collision tile_types.

Yaze/Aseprite-editable masters (128x40 indexed PNG with 8px bottom swatch strip + .pal)
live under Data/graphics/editable/aether_spire/.

Usage:
  python3 Scripts/Generate/build_aether_spire_sheets.py --base-rom <base.sfc>
  python3 Scripts/Generate/build_aether_spire_sheets.py --base-rom <base.sfc> --check
  python3 Scripts/Generate/build_aether_spire_sheets.py --from-png
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import struct
import sys
from pathlib import Path
from typing import Any

from PIL import Image

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "Scripts/Generate"))
import dungeon_bg_overrides as dbg  # noqa: E402
import gen_wall_profiles as gw  # noqa: E402
import lz2  # noqa: E402
import sheet_codec  # noqa: E402
import sheet_table  # noqa: E402

SKY_DIR = REPO / "Data/graphics/sky_tower"
EDIT_DIR = REPO / "Data/graphics/editable/aether_spire"
MC_SANDSTONE_DIR = REPO / "Data/graphics/editable/mc_kits/mc_sandstone"
WALL_PROFILES_DIR = REPO / "Dungeons/Data/wall_profiles"
KITS_DIR = REPO / "Dungeons/Data/kits"
SKY_DATA_ASM = REPO / "Dungeons/sky_room_sky_data.asm"
LEGACY_EA_TXT = SKY_DIR / "sky-clouds-EA.txt"
DEFAULT_VANILLA = Path("/Users/scawful/src/hobby/oracle-of-secrets/Roms/vanilla.sfc")

D8_ROOMS: tuple[int, ...] = (0x90, 0x91, 0x92, 0x93, 0x94, 0x95, 0x96, 0xA0, 0xA6, 0xA7, 0xB0)
D8_WALL_CLASSES: tuple[int, ...] = (
    0x001, 0x002, 0x061, 0x062,
    0x100, 0x101, 0x102, 0x103, 0x104, 0x105, 0x106, 0x107,
)

# Live LakeSNES 13-room census ($90..$96,$A0,$A6,$A7,$B0 + $8C,$9C) + open Big Chest:
# Exact used Slot-4 ($100..$13F) local indices (17 used, 47 free).
SLOT4_USED_LOCALS: frozenset[int] = frozenset({
    0x06, 0x07, 0x08, 0x0C, 0x16, 0x17, 0x18,
    0x20, 0x21, 0x26, 0x27, 0x28, 0x2C, 0x30, 0x31, 0x38, 0x3C,
})
MIRROR_LIGHT_SLOT4_LOCALS: frozenset[int] = frozenset({
    0x32, 0x33, 0x34, 0x35, 0x36, 0x37, 0x39, 0x3A, 0x3B, 0x3D,
})

# Exact mapping of SkyRoom_Clouds source indices ($00..$18 from sky-clouds-EA.txt)
# into 25 guaranteed-free Slot-4 locals ($00..$05, $09..$0B, $0D..$15, $19..$1F),
# keeping open-chest tiles $06,$07,$16,$17 untouched and avoiding MirrorLight locals.
CLOUD_SRC_TO_SLOT4: dict[int, int] = {
    **{i: i for i in range(0x00, 0x06)},          # 0x00..0x05 -> 0x00..0x05 (0x00 = plain sky)
    0x06: 0x1C,                                   # 0x06 -> 0x1C (displaced off open chest TL 0x06)
    0x07: 0x1D,                                   # 0x07 -> 0x1D (displaced off open chest TR 0x07)
    **{i: i + 1 for i in range(0x08, 0x0B)},      # 0x08..0x0A -> 0x09..0x0B (skips used 0x08)
    **{i: i + 2 for i in range(0x0B, 0x14)},      # 0x0B..0x13 -> 0x0D..0x15 (skips used 0x0C)
    0x14: 0x1E,                                   # 0x14 -> 0x1E (displaced off open chest ML 0x16)
    0x15: 0x1F,                                   # 0x15 -> 0x1F (displaced off open chest MR 0x17)
    **{i: i + 3 for i in range(0x16, 0x19)},      # 0x16..0x18 -> 0x19..0x1B (skips used 0x18)
}
PREVIOUS_SLOT4_CLOUD_RELOC: dict[int, int] = {
    0x06: 0x1C,
    0x07: 0x1D,
    0x16: 0x1E,
    0x17: 0x1F,
}
assert len(CLOUD_SRC_TO_SLOT4) == 25
assert not (set(CLOUD_SRC_TO_SLOT4.values()) & SLOT4_USED_LOCALS)
assert not (set(CLOUD_SRC_TO_SLOT4.values()) & MIRROR_LIGHT_SLOT4_LOCALS)

# Slot-1 ($040..$07F) preserved range ($078..$07F -> locals $38..$3F; live census uses $078,$079).
SLOT1_FREE_CELLS: tuple[int, ...] = tuple(range(0x040, 0x078))

# Vanilla Sheet $16 pipe tiles ($00..$0D, $10..$1D, $20..$21, $24..$27 = 34 tiles).
PIPE_SLOT6_LOCALS: tuple[int, ...] = (
    0x00, 0x01, 0x02, 0x03, 0x04, 0x05, 0x06, 0x07,
    0x08, 0x09, 0x0A, 0x0B, 0x0C, 0x0D,
    0x10, 0x11, 0x12, 0x13, 0x14, 0x15, 0x16, 0x17,
    0x18, 0x19, 0x1A, 0x1B, 0x1C, 0x1D,
    0x20, 0x21, 0x24, 0x25, 0x26, 0x27,
)

# Canonical Sky Tower palettes (BGR555 words)
SKY_FLOOR_COLORS: tuple[int, ...] = (0x20C7, 0x210C, 0x21B4, 0x2E79, 0x473D, 0x63BF, 0x5DC7)
SKY_ROOM_COLORS: tuple[int, ...] = (0x7EAF, 0x7FD3, 0x7FF7)
SKY_CLOUD_EDIT_PAL: tuple[int, ...] = (
    0x0000, 0x7EAF, 0x7FD3, 0x7FF7, 0x4609, 0x460A, 0x5ED1, 0x6B36,
    0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000,
)

# Canonical cloud cell lattice (370 cells, 32x32 period, original $EA indices before Slot-4 remap)
# Parsed once from sky_room_sky_data.asm if still $EA-indexed, or inverted cleanly from Slot-4 map.
SLOT4_TO_CLOUD_SRC: dict[int, int] = {v: k for k, v in CLOUD_SRC_TO_SLOT4.items()}


def snes_pc(addr: int) -> int:
    return ((addr & 0x7F0000) >> 1) | (addr & 0x7FFF)


def bgr555_to_rgb(w: int) -> tuple[int, int, int]:
    r = ((w >> 0) & 31) * 255 // 31
    g = ((w >> 5) & 31) * 255 // 31
    b = ((w >> 10) & 31) * 255 // 31
    return (r, g, b)


def read_pal_words(path: Path) -> list[int]:
    raw = path.read_bytes()
    return [struct.unpack_from("<H", raw, i)[0] for i in range(0, len(raw), 2)]


def write_pal_words(path: Path, words16: list[int]) -> bytes:
    assert len(words16) == 16
    return b"".join(struct.pack("<H", w & 0x7FFF) for w in words16)


def make_yaze_editable_png_bytes(grid: list[list[int]], pal16: list[int]) -> Image.Image:
    """Create a 128x40 indexed 16-color PNG (128x32 tiles + 8px bottom swatch strip)."""
    assert len(grid) == 32 and all(len(r) == 128 for r in grid)
    assert len(pal16) == 16
    img = Image.new("P", (128, 40), 0)
    flat_pal: list[int] = []
    for i in range(256):
        if i < 16:
            flat_pal.extend(bgr555_to_rgb(pal16[i]))
        else:
            flat_pal.extend((0, 0, 0))
    img.putpalette(flat_pal)
    px = img.load()
    for y in range(32):
        for x in range(128):
            v = grid[y][x]
            assert 0 <= v <= 7, f"3bpp pixel out of range at ({x},{y}): {v}"
            px[x, y] = v
    # 8px bottom swatch strip (16 swatches x 8px wide)
    for y in range(32, 40):
        for x in range(128):
            px[x, y] = x // 8
    return img


def read_yaze_editable_png(path: Path) -> list[list[int]]:
    img = Image.open(path)
    if img.mode != "P" or img.size not in ((128, 40), (128, 32)):
        raise ValueError(f"{path}: expected 128x40 or 128x32 indexed ('P') PNG, got {img.mode} {img.size}")
    px = img.load()
    grid: list[list[int]] = []
    for y in range(32):
        row = []
        for x in range(128):
            v = int(px[x, y])
            if not 0 <= v <= 7:
                raise ValueError(f"{path}: pixel ({x},{y}) = {v} > 7 (not 3BPP-safe)")
            row.append(v)
        grid.append(row)
    return grid


def vanilla_sheet_grid(van: bytes, sid: int) -> list[list[int]]:
    bk, hi, lo = van[0x4F80 + sid], van[0x505F + sid], van[0x513E + sid]
    raw, _ = lz2.decompress(van, snes_pc((bk << 16) | (hi << 8) | lo))
    return sheet_codec.sheet_to_grid(raw)


def base_sheet_grid(base: bytes, sid: int) -> list[list[int]]:
    raw, _ = sheet_table.decomp(base, sheet_table.ptr(base, sid))
    return sheet_codec.sheet_to_grid(raw)


def copy_tile(src: list[list[int]], src_tid: int, dst: list[list[int]], dst_tid: int) -> None:
    sx, sy = (src_tid & 0xF) * 8, (src_tid >> 4) * 8
    dx, dy = (dst_tid & 0xF) * 8, (dst_tid >> 4) * 8
    for y in range(8):
        dst[dy + y][dx : dx + 8] = list(src[sy + y][sx : sx + 8])


def load_mc_sandstone_tiles() -> dict[int, list[list[int]]]:
    raw = (MC_SANDSTONE_DIR / "mc_sandstone_yaze_4bpp.bin").read_bytes()
    out: dict[int, list[list[int]]] = {}
    for idx in range(len(raw) // 32):
        off = idx * 32
        tile: list[list[int]] = []
        for r in range(8):
            b0, b1 = raw[off + r * 2], raw[off + r * 2 + 1]
            b2, b3 = raw[off + 16 + r * 2], raw[off + 16 + r * 2 + 1]
            row = []
            for x in range(8):
                bit = 7 - x
                v = (
                    ((b0 >> bit) & 1)
                    | (((b1 >> bit) & 1) << 1)
                    | (((b2 >> bit) & 1) << 2)
                    | (((b3 >> bit) & 1) << 3)
                )
                if v > 7:
                    raise ValueError(f"mc_sandstone tile 0x{idx:02X} pixel {v} > 7")
                row.append(v)
            tile.append(row)
        if idx < 0x40:
            out[0x0C0 + idx] = tile
        elif idx < 0x80:
            out[0x180 + (idx - 0x40)] = tile
    return out


def build_slot4_clouds_grid(base: bytes) -> list[list[int]]:
    raw0e, _ = dbg._decode_3bpp_sheet(base, 0x0E)
    spec = dbg.read_spec(REPO / dbg.SPEC)
    entry0e = next(e for e in spec["sheets"] if dbg.number(e["global_sheet"]) == 0x0E)
    digest0e = hashlib.sha256(raw0e).hexdigest()
    if digest0e != entry0e["base_sha256"]:
        raise ValueError(f"sheet $0E: base sheet changed ({digest0e})")
    out = sheet_codec.sheet_to_grid(raw0e)
    for patch in spec["patches"]:
        if dbg.number(patch["sheet"]) != 0x0E:
            continue
        if patch["kind"] != "tile_8x8":
            raise ValueError(f"{patch['name']}: unsupported 0x0E patch kind {patch['kind']!r}")
        tile = dbg.number(patch["tile"])
        expected = dbg._parse_rows(patch["expected_rows"], 8, 8, f"{patch['name']}.expected_rows")
        if dbg._tile_slice(out, tile) != expected:
            raise ValueError(f"{patch['name']}: base tile $0E:${tile:02X} pixels do not match audited baseline")
        dbg._set_tile(out, tile, dbg._parse_rows(patch["rows"], 8, 8, f"{patch['name']}.rows"))
    gea = sheet_codec.text_to_grid(LEGACY_EA_TXT.read_text(encoding="utf-8"))
    for src_tid, dst_tid in sorted(CLOUD_SRC_TO_SLOT4.items()):
        assert dst_tid not in SLOT4_USED_LOCALS, f"Slot-4 collision on local 0x{dst_tid:02X}"
        copy_tile(gea, src_tid, out, dst_tid)
    return out


def build_slot6_pipes_grid(base: bytes, van: bytes) -> list[list[int]]:
    g1b = base_sheet_grid(base, 0x1B)
    g16 = vanilla_sheet_grid(van, 0x16)
    out = [list(row) for row in g1b]
    for tid in PIPE_SLOT6_LOCALS:
        copy_tile(g16, tid, out, tid)
        dx, dy = (tid & 0xF) * 8, (tid >> 4) * 8
        for y in range(8):
            for x in range(8):
                if out[dy + y][dx + x] == 7:
                    out[dy + y][dx + x] = 0
    return out


def build_slot1_sandstone_pack(base: bytes) -> dict[str, Any]:
    mc_tiles = load_mc_sandstone_tiles()
    wdoc = json.loads((MC_SANDSTONE_DIR / "mc_sandstone.words.json").read_text(encoding="utf-8"))
    used_ms_chars = sorted({
        int(w.lstrip("$"), 16) & 0x3FF
        for cid in D8_WALL_CLASSES
        for w in wdoc["classes"][f"{cid:03X}"]
    })
    assert len(used_ms_chars) <= len(SLOT1_FREE_CELLS), "Not enough free Slot-1 cells"
    char_map = {src: SLOT1_FREE_CELLS[i] for i, src in enumerate(used_ms_chars)}

    remapped_classes: dict[str, list[str]] = {}
    tile_types: dict[str, str] = {}
    for cid in D8_WALL_CLASSES:
        cur_ws = gw.class_words(base, base, cid)
        ms_strs = wdoc["classes"][f"{cid:03X}"]
        out_ws: list[str] = []
        for cur_w, ms_s in zip(cur_ws, ms_strs):
            raw_w = int(ms_s.lstrip("$"), 16)
            dst_ch = char_map[raw_w & 0x3FF]
            new_w = (raw_w & ~0x3FF) | dst_ch
            assert ((new_w >> 10) & 7) == 5, f"Expected pal 5 on {cid:03X}"
            assert 0x040 <= dst_ch <= 0x077, f"Expected Slot-1 char on {cid:03X}"
            out_ws.append(f"${new_w:04X}")
            cur_tt = gw.tile_type(base, cur_w & 0x3FF) or 0
            # Custom MC Palace-of-Winds sandstone wall rims paint solid masonry
            # rather than thin walkable floor trim; match d6_goron_faceted (R1 parity).
            if cur_tt == 0x00:
                cur_tt = 0x01
            key = f"{dst_ch:03X}"
            if key in tile_types and int(tile_types[key], 16) != cur_tt:
                raise RuntimeError(f"Tile type conflict on relocated 0x{key}")
            tile_types[key] = f"0x{cur_tt:02X}"
        remapped_classes[f"{cid:03X}"] = out_ws

    g01 = base_sheet_grid(base, 0x01)
    out = [list(row) for row in g01]
    for src_ch, dst_ch in sorted(char_map.items()):
        local = dst_ch - 0x040
        dx, dy = (local & 0xF) * 8, (local >> 4) * 8
        tile = mc_tiles[src_ch]
        for y in range(8):
            out[dy + y][dx : dx + 8] = list(tile[y])

    walls_row5 = read_pal_words(MC_SANDSTONE_DIR / "walls_row5.pal")
    return {
        "grid": out,
        "char_map": {f"{k:03X}": f"{v:03X}" for k, v in sorted(char_map.items())},
        "classes": remapped_classes,
        "tile_types": dict(sorted(tile_types.items())),
        "walls_row5_pal16": walls_row5,
        "walls_row5_7": walls_row5[1:8],
    }


def build_remapped_sky_data_asm(existing_asm: str) -> str:
    """Remap SkyRoom_Clouds tile indices from legacy $EA ($00..$18) to Slot-4 $EB locals.

    Idempotent: detects if already Slot-4 remapped via header tag and verifies exact entries.
    """
    already_slot4 = "Q-OOS-03 Slot-4 $EB" in existing_asm
    rows: list[tuple[int, int]] = []
    for line in existing_asm.splitlines():
        m = re.search(r"dw\s+\$([0-9A-Fa-f]+)\s*:\s*db\s+\$([0-9A-Fa-f]+)", line)
        if m:
            off = int(m.group(1), 16)
            tb = int(m.group(2), 16)
            flips = tb & 0xC0
            tid = tb & 0x3F
            if already_slot4:
                new_tid = PREVIOUS_SLOT4_CLOUD_RELOC.get(tid, tid)
                assert new_tid in SLOT4_TO_CLOUD_SRC, f"Invalid Slot-4 cloud tile 0x{tid:02X}"
            else:
                assert tid in CLOUD_SRC_TO_SLOT4, f"Unexpected legacy $EA cloud tile 0x{tid:02X}"
                new_tid = CLOUD_SRC_TO_SLOT4[tid]
            rows.append((off, flips | new_tid))
    assert len(rows) == 370, f"Expected 370 cloud cells, got {len(rows)}"

    header = [
        "; GENERATED by Scripts/Generate/build_aether_spire_sheets.py (Q-OOS-03 Slot-4 $EB). Do not hand-edit.",
        "; v3d cloud lattice remapped from legacy Slot-6 $EA ($00..$18) into verified-free Slot-4 $EB locals",
        "; ($00..$05, $09..$0B, $0D..$15, $19..$1F), freeing Slot 6 ($ED) for vanilla Sheet $16 pipe skyways.",
        "!SKY_ROOM_COLOR1 = $7EAF",
        "!SKY_ROOM_COLOR2 = $7FD3",
        "!SKY_ROOM_COLOR3 = $7FF7",
        "; Period 32x32 cells; 370 cloud cells. Plain sky = Slot-4 $EB tile $00 (BG1 word $1D00).",
        "; Cloud cells: dw BG1 buffer byte offset of the copy at cells x<32,y<32 (copies at +$40/+$1000/+$1040),",
        ";              db bits0-5 Slot-4 $EB local tile, bit6 hflip, bit7 vflip (= tilemap bits14-15 after XBA).",
        "SkyRoom_Clouds:",
    ]
    body = [f"  dw ${off:04X} : db ${tb:02X}" for off, tb in rows]
    return "\n".join(header + body + ["SkyRoom_CloudsEnd:"]) + "\n"


def build_words_json_doc(sand: dict[str, Any], base_sha: str) -> dict[str, Any]:
    return {
        "profile": "d8_aether_sandstone",
        "source_rom_sha256": base_sha,
        "base_rom_sha256": base_sha,
        "reference_rom_sha256": None,
        "note": "D8 Aether Spire Palace-of-Winds Sandstone (mc_sandstone_yaze_4bpp.bin) -> OOSG World-3 $EC (Slot 1 $040..$077)",
        "classes": sand["classes"],
    }


def build_kit_json_doc(sand: dict[str, Any], base_sha: str, ec_sha: str) -> dict[str, Any]:
    walls_words = [f"${w:04X}" for w in sand["walls_row5_7"]]
    floor_words = [f"${w:04X}" for w in SKY_FLOOR_COLORS]
    sky_words = [f"${w:04X}" for w in SKY_ROOM_COLORS]
    remaps: list[dict[str, Any]] = []
    e3_p = SKY_DIR / "wind_tribe_slot0_stairs_E3.txt"
    e4_p = SKY_DIR / "wind_tribe_slot2_stairs_E4.txt"
    if e3_p.is_file():
        remaps.append({
            "slot": 0,
            "remap_from": "0x0A",
            "oosg_sheet": "0xE3",
            "world": 3,
            "source": "Data/graphics/sky_tower/wind_tribe_slot0_stairs_E3.txt",
            "decoded_sha256": sheet_sha(sheet_codec.text_to_grid(e3_p.read_text(encoding="utf-8"))),
        })
    remaps.append({
        "slot": 1,
        "remap_from": "0x01",
        "oosg_sheet": "0xEC",
        "world": 3,
        "source": "Data/graphics/sky_tower/sky_slot1_sandstone_EC.txt",
        "decoded_sha256": ec_sha,
    })
    if e4_p.is_file():
        e4_sha = sheet_sha(sheet_codec.text_to_grid(e4_p.read_text(encoding="utf-8")))
        for rf in ("0xE8", "0x15"):
            remaps.append({
                "slot": 2,
                "remap_from": rf,
                "oosg_sheet": "0xE4",
                "world": 3,
                "source": "Data/graphics/sky_tower/wind_tribe_slot2_stairs_E4.txt",
                "decoded_sha256": e4_sha,
            })
    return {
        "kit": "d8_aether_sandstone",
        "inventory_id": "D8SP",
        "verdict": "routed",
        "profile": "d8_aether_sandstone",
        "stream_bank": "0x63",
        "sync_style": "0x86",
        "source_rom_sha256": base_sha,
        "origin_rom_sha256": base_sha,
        "base_rom_sha256": base_sha,
        "rooms": [f"{r:03X}" for r in D8_ROOMS],
        "base_blockset": "0x0A",
        "base_palette": "0x1C",
        "private_row": None,
        "sheets": [],
        "oosg_remaps": remaps,
        "char_map": {},
        "in_place": [],
        "tile_types": sand["tile_types"],
        "palette": None,
        "expanded_palette": {
            "copy_of": "0x04",
            "copy_offset": "0x0168",
            "splices": [
                {"first": 23, "words": floor_words},
                {"first": 45, "words": walls_words},
                {"first": 53, "words": walls_words},
                {"first": 75, "words": sky_words},
            ],
        },
        "blocked": [],
        "free_chars_left": 0,
        "note": (
            "D8 Aether Spire Palace-of-Winds Sandstone kit (OOSG World-3 $EC Slot-1, sync_style $86). "
            "Relocates 56 mc_sandstone glyphs into free Slot-1 cells $040..$077 (preserving $078..$07F, "
            "100% of Slot-3 $E9 sky cracks/cliffs/floors, Slot-4 $EB clouds, and Slot-6 $ED pipes). "
            "Consumes 0 PRIVATE_ROWS, 0 PRIVATE_PALETTES, and 0 B Bank $2B; AbyssGbc_SyncStyle guarantees "
            "full 8-slot reload and palette restore across D8 <-> $8C/$9C/$CA boundaries."
        ),
        "classes": [f"{cid:03X}" for cid in D8_WALL_CLASSES],
    }


def sheet_sha(grid: list[list[int]]) -> str:
    return hashlib.sha256(sheet_codec.grid_to_sheet(grid)).hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--base-rom", type=Path, help="Editable base ROM (read-only)")
    ap.add_argument("--vanilla-rom", type=Path, default=DEFAULT_VANILLA, help="Vanilla US ALTTP ROM for Sheet $16 pipes")
    ap.add_argument("--from-png", action="store_true", help="Import Yaze-edited PNGs back into Data/graphics/sky_tower/*.txt")
    ap.add_argument("--check", action="store_true", help="Verify all generated sheets/PNGs/JSONs/ASM match without writing")
    args = ap.parse_args()

    out_eb_txt = SKY_DIR / "sky_slot4_clouds_EB.txt"
    out_ec_txt = SKY_DIR / "sky_slot1_sandstone_EC.txt"
    out_ed_txt = SKY_DIR / "sky_slot6_pipes_ED.txt"
    out_eb_png = EDIT_DIR / "sky_slot4_clouds_EB.png"
    out_ec_png = EDIT_DIR / "sky_slot1_sandstone_EC.png"
    out_ed_png = EDIT_DIR / "sky_slot6_pipes_ED.png"
    out_eb_pal = EDIT_DIR / "sky_slot4_clouds_EB.pal"
    out_ec_pal = EDIT_DIR / "sky_slot1_sandstone_EC.pal"
    out_ed_pal = EDIT_DIR / "sky_slot6_pipes_ED.pal"

    if args.from_png:
        for png_p, txt_p in ((out_eb_png, out_eb_txt), (out_ec_png, out_ec_txt), (out_ed_png, out_ed_txt)):
            grid = read_yaze_editable_png(png_p)
            txt = sheet_codec.grid_to_text(grid)
            if args.check:
                if not txt_p.is_file() or txt_p.read_text(encoding="utf-8") != txt:
                    print(f"FAIL: {txt_p} differs from {png_p}", file=sys.stderr)
                    return 1
            else:
                txt_p.write_text(txt, encoding="utf-8")
            print(f"{png_p.name} -> {txt_p.name}: decoded_sha256={sheet_sha(grid)}")
        return 0

    if not args.base_rom:
        ap.error("--base-rom is required unless --from-png is set")

    base = args.base_rom.read_bytes()
    van = args.vanilla_rom.read_bytes()
    base_sha = hashlib.sha256(base).hexdigest()

    g_eb = build_slot4_clouds_grid(base)
    g_ed = build_slot6_pipes_grid(base, van)
    sand = build_slot1_sandstone_pack(base)
    g_ec = sand["grid"]

    eb_txt = sheet_codec.grid_to_text(g_eb)
    ec_txt = sheet_codec.grid_to_text(g_ec)
    ed_txt = sheet_codec.grid_to_text(g_ed)
    eb_sha, ec_sha, ed_sha = sheet_sha(g_eb), sheet_sha(g_ec), sheet_sha(g_ed)

    pal_eb = list(SKY_CLOUD_EDIT_PAL)
    pal_ec = list(sand["walls_row5_pal16"])
    pal_ed = list(sand["walls_row5_pal16"])

    sky_asm = build_remapped_sky_data_asm(SKY_DATA_ASM.read_text(encoding="utf-8"))
    words_txt = json.dumps(build_words_json_doc(sand, base_sha), indent=1) + "\n"
    kit_txt = json.dumps(build_kit_json_doc(sand, base_sha, ec_sha), indent=1) + "\n"

    words_path = WALL_PROFILES_DIR / "d8_aether_sandstone.words.json"
    kit_path = KITS_DIR / "d8_aether_sandstone.kit.json"

    if args.check:
        errors: list[str] = []
        for p, expected in (
            (out_eb_txt, eb_txt),
            (out_ec_txt, ec_txt),
            (out_ed_txt, ed_txt),
            (SKY_DATA_ASM, sky_asm),
            (words_path, words_txt),
            (kit_path, kit_txt),
        ):
            if not p.is_file() or p.read_text(encoding="utf-8") != expected:
                errors.append(f"stale or missing: {p}")
        for p, pal in ((out_eb_pal, pal_eb), (out_ec_pal, pal_ec), (out_ed_pal, pal_ed)):
            if not p.is_file() or p.read_bytes() != write_pal_words(p, pal):
                errors.append(f"stale or missing pal: {p}")
        for png_p, g_exp in ((out_eb_png, g_eb), (out_ec_png, g_ec), (out_ed_png, g_ed)):
            if not png_p.is_file() or read_yaze_editable_png(png_p) != g_exp:
                errors.append(f"stale or missing png: {png_p}")
        if errors:
            for e in errors:
                print("FAIL:", e, file=sys.stderr)
            return 1
        print(json.dumps({
            "status": "OK",
            "EB_decoded_sha256": eb_sha,
            "EC_decoded_sha256": ec_sha,
            "ED_decoded_sha256": ed_sha,
        }, indent=2))
        return 0

    EDIT_DIR.mkdir(parents=True, exist_ok=True)
    out_eb_txt.write_text(eb_txt, encoding="utf-8")
    out_ec_txt.write_text(ec_txt, encoding="utf-8")
    out_ed_txt.write_text(ed_txt, encoding="utf-8")
    make_yaze_editable_png_bytes(g_eb, pal_eb).save(out_eb_png)
    make_yaze_editable_png_bytes(g_ec, pal_ec).save(out_ec_png)
    make_yaze_editable_png_bytes(g_ed, pal_ed).save(out_ed_png)
    out_eb_pal.write_bytes(write_pal_words(out_eb_pal, pal_eb))
    out_ec_pal.write_bytes(write_pal_words(out_ec_pal, pal_ec))
    out_ed_pal.write_bytes(write_pal_words(out_ed_pal, pal_ed))
    SKY_DATA_ASM.write_text(sky_asm, encoding="utf-8")
    words_path.write_text(words_txt, encoding="utf-8")
    kit_path.write_text(kit_txt, encoding="utf-8")

    print(json.dumps({
        "status": "WROTE",
        "EB_decoded_sha256": eb_sha,
        "EC_decoded_sha256": ec_sha,
        "ED_decoded_sha256": ed_sha,
        "slot4_cloud_locals": [f"0x{v:02X}" for v in sorted(CLOUD_SRC_TO_SLOT4.values())],
        "slot1_sandstone_chars": len(sand["char_map"]),
        "slot6_pipe_tiles": len(PIPE_SLOT6_LOCALS),
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

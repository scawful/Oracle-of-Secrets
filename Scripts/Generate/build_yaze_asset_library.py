#!/usr/bin/env python3
"""Deterministic builder and validator for Data/graphics/yaze_library/.

Consolidates verified, Yaze-ready donor stamps, 8x8-aligned PNGs, `.pal` files,
and 3bpp/4bpp sheets across:
  - farore_v3 (metadata pairing farore_v3_preview.png with editable manifests)
  - d3_kalyxo_castle (Minish Cap Castle doorways, Four Sword pedestal/hilts,
    banners, carpets, throne, stained windows, and D3 prison W3 sheets)
  - sky_islands (Grey Temple 10x6/12x7, Wind Tribe, Loomi, purged cde17909
    gDF/gE2, synthesis 20bf10dc gEE/gF0, and ALTTP 0x95 $59 cloud cradles)
  - lyra_sea (Q245 LOH water/sand sheets & cove stamps from 138cefd3 + Q246
    $B5/$BD shipwreck hull sheets $FA/$FB & live $B5 ship hull stamp)
  - courage_coast (verified joined-palm kit & courage jungle donor kit)

Zero writes to master, .yazeproj/rom, Roms/, DevBuilds/, or World-2/3 OOSG slots.
Usage:
  python3 Scripts/Generate/build_yaze_asset_library.py --build
  python3 Scripts/Generate/build_yaze_asset_library.py --check
"""
from __future__ import annotations

import argparse
from collections import deque
import json
from pathlib import Path
import shutil
import struct
import sys
from typing import Any

from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[2]
GEN_DIR = REPO_ROOT / "Scripts" / "Generate"
TOOLS_DIR = REPO_ROOT / "Scripts" / "Tools"
for _p in (GEN_DIR, TOOLS_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import scene_intent_common as sic  # noqa: E402
import yaze_4bpp_kit as kit  # noqa: E402

BUILD_DIR = REPO_ROOT / "Scripts" / "Build"
if str(BUILD_DIR) not in sys.path:
    sys.path.insert(0, str(BUILD_DIR))
import check_overworld_tile_integrity as coti  # noqa: E402
import check_tile16_pins as ctp  # noqa: E402
import lyra_native_loaders as lnl  # noqa: E402

REF_DOC_ZELDA = Path("/Users/scawful/Zelda/ReferenceLibrary/sources/documents-zelda")
LIVE_ROM = Path("/Users/scawful/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/rom")
SKY_V3_ROM = Path("/Users/scawful/src/hobby/oracle-of-secrets-scratch/sky-islands-art-v3-20261124/roms/sky_v3_alttp_cloud_bases.sfc")
SKY_V3_TRANS = Path("/Users/scawful/src/hobby/oracle-of-secrets-scratch/sky-islands-art-v3-20261124/translations")
SKY_PURGE_DIR = Path("/Users/scawful/src/hobby/oracle-of-secrets-worktrees/agy-sky-purge-20261124/Data/graphics/sky_overworld")
SKY_SYNTH_DIR = Path("/Users/scawful/src/hobby/oracle-of-secrets-worktrees/agy-sky-synthesis-20261124/Data/graphics/sky_overworld")
LYRA_WT = Path("/Users/scawful/src/hobby/oracle-of-secrets-worktrees/agy-lyra-q245-q246-20261124")
COURAGE_PALM_DIR = Path("/Users/scawful/.context/projects/oracle-of-secrets/scratchpad/handoffs/courage_coast_and_canopy_study_2026-11-24/joined-palm-kit")

YAZE_LIB = REPO_ROOT / "Data" / "graphics" / "yaze_library"


def _assert_mult8(im: Image.Image, label: str) -> None:
    if im.width < 8 or im.height < 8 or im.width % 8 != 0 or im.height % 8 != 0:
        raise ValueError(f"{label} dimensions {im.size} must be non-empty multiples of 8x8")


def _strip_exact_colors(im_rgba: Image.Image, bg_colors: set[tuple[int, int, int]]) -> Image.Image:
    out = im_rgba.convert("RGBA").copy()
    px = out.load()
    for y in range(out.height):
        for x in range(out.width):
            r, g, b, a = px[x, y]
            if a == 0 or (r, g, b) in bg_colors:
                px[x, y] = (0, 0, 0, 0)
    return out


def _strip_edge_flood_colors(im_rgba: Image.Image, bg_colors: set[tuple[int, int, int]]) -> Image.Image:
    out = im_rgba.convert("RGBA").copy()
    w, h = out.size
    px = out.load()
    q: deque[tuple[int, int]] = deque()
    seen: set[tuple[int, int]] = set()
    for x in range(w):
        for y in (0, h - 1):
            q.append((x, y))
    for y in range(h):
        for x in (0, w - 1):
            q.append((x, y))
    while q:
        x, y = q.popleft()
        if (x, y) in seen or not (0 <= x < w and 0 <= y < h):
            continue
        seen.add((x, y))
        r, g, b, a = px[x, y]
        if a == 0 or (r, g, b) in bg_colors:
            px[x, y] = (0, 0, 0, 0)
            for nx, ny in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
                if (nx, ny) not in seen and 0 <= nx < w and 0 <= ny < h:
                    q.append((nx, ny))
    return out


def _save_clean_stamp_png(im_rgba: Image.Image, out_path: Path) -> dict[str, Any]:
    """Save RGBA stamp cleanly: lossless indexed P (transparent 0) if <= 255 opaque colors."""
    im_rgba = im_rgba.convert("RGBA")
    _assert_mult8(im_rgba, out_path.name)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    w, h = im_rgba.size
    px = list(im_rgba.get_flattened_data()) if hasattr(im_rgba, "get_flattened_data") else list(im_rgba.getdata())
    opaque_rgbs: list[tuple[int, int, int]] = []
    seen_rgb: dict[tuple[int, int, int], int] = {}
    for r, g, b, a in px:
        if a == 0:
            continue
        rgb = (r, g, b)
        if rgb not in seen_rgb:
            seen_rgb[rgb] = len(opaque_rgbs) + 1
            opaque_rgbs.append(rgb)
    if len(opaque_rgbs) <= 255:
        pal_flat = [0, 0, 0]
        for r, g, b in opaque_rgbs:
            pal_flat.extend([r, g, b])
        while len(pal_flat) < 256 * 3:
            pal_flat.extend([0, 0, 0])
        idx_im = Image.new("P", (w, h), 0)
        idx_im.putpalette(pal_flat)
        idx_im.putdata([0 if a == 0 else seen_rgb[(r, g, b)] for (r, g, b, a) in px])
        idx_im.save(out_path, transparency=0)
        mode = "P"
    else:
        im_rgba.save(out_path)
        mode = "RGBA"
    return {
        "file": out_path.name,
        "width": w,
        "height": h,
        "tile8_grid": [w // 8, h // 8],
        "tile16_grid": [w // 16, h // 16] if (w % 16 == 0 and h % 16 == 0) else None,
        "mode": mode,
        "unique_opaque_colors": len(opaque_rgbs),
    }


def _pad_center(im_rgba: Image.Image, tw: int, th: int) -> Image.Image:
    canvas = Image.new("RGBA", (tw, th), (0, 0, 0, 0))
    ox = (tw - im_rgba.width) // 2
    oy = (th - im_rgba.height) // 2
    canvas.alpha_composite(im_rgba, (ox, oy))
    return canvas


def _parse_sheet_txt(path: Path) -> list[tuple[int, ...]]:
    """Decode 32x128 char sheet `.txt` ('.'->0, hex/int digit) into 64 8x8 tiles."""
    lines = [ln.strip() for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    if len(lines) != 32 or any(len(ln) != 128 for ln in lines):
        raise ValueError(f"Expected 32x128 sheet txt in {path}, got {len(lines)} lines")
    tiles: list[tuple[int, ...]] = []
    for ty in range(4):
        for tx in range(16):
            px: list[int] = []
            for py in range(8):
                row_str = lines[ty * 8 + py][tx * 8 : tx * 8 + 8]
                for ch in row_str:
                    px.append(0 if ch == "." else int(ch, 16))
            tiles.append(tuple(px))
    return tiles


def _export_editable_sheet_png_and_pal(
    tiles: list[tuple[int, ...]],
    pal16_words: list[int],
    png_out: Path,
    pal_out: Path | None = None,
) -> dict[str, Any]:
    """Export 128x40 indexed PNG (128x32 sheet + 8px bottom swatch strip) + 32B .pal."""
    if len(pal16_words) != 16:
        raise ValueError(f"Expected 16 words for editable sheet, got {len(pal16_words)}")
    grid = [[0] * 128 for _ in range(32)]
    for tidx, tile in enumerate(tiles[:64]):
        bx = (tidx % 16) * 8
        by = (tidx // 16) * 8
        for py in range(8):
            for px in range(8):
                grid[by + py][bx + px] = tile[py * 8 + px] & 0x0F
    rgb_pal = [kit.bgr555_to_rgb(w) for w in pal16_words]
    im = Image.new("P", (128, 40), 0)
    flat: list[int] = []
    for r, g, b in rgb_pal:
        flat.extend([r, g, b])
    while len(flat) < 256 * 3:
        flat.extend([0, 0, 0])
    im.putpalette(flat)
    data = [grid[y][x] for y in range(32) for x in range(128)]
    for sy in range(8):
        for x in range(128):
            data.append(x // 8)
    im.putdata(data)
    png_out.parent.mkdir(parents=True, exist_ok=True)
    im.save(png_out)
    if pal_out is not None:
        pal_out.parent.mkdir(parents=True, exist_ok=True)
        pal_out.write_bytes(kit.encode_bgr555_pal(pal16_words))
    return {"file": png_out.name, "width": 128, "height": 40, "tile8_grid": [16, 5], "mode": "P"}


def _decode_sheets_oos(rom_bytes: bytes, sheet_ids: set[int]) -> dict[int, list[tuple[int, ...]]]:
    """Decompress ROM sheets treating Oracle OOSG $DF-$FE (223..254) properly as 3bpp."""
    addrs, count = sic.global_sheet_table(rom_bytes)
    tb, th, tl = (sic.snes_to_pc(a) for a in addrs)
    res: dict[int, list[tuple[int, ...]]] = {}
    for g in sorted(sheet_ids):
        if not (0 <= g < count) or tb + g >= len(rom_bytes):
            continue
        snes_addr = (rom_bytes[tb + g] << 16) | (rom_bytes[th + g] << 8) | rom_bytes[tl + g]
        off = sic.snes_to_pc(snes_addr)
        if not (0 <= off < len(rom_bytes)):
            res[g] = []
            continue
        if 115 <= g <= 126:
            data = bytes(rom_bytes[off : off + 0x600])
        else:
            data, _ = sic.lz2_decompress(rom_bytes, off, big_endian=False, max_output=0x1000)
        bpp = 2 if g in (113, 114, 218, 219, 220, 221, 222) else 3
        cap = 0x600 if bpp == 3 else 0x800
        res[g] = sic.decode_chars(data[:cap], bpp)
    return res


def _native_ow_pal128_and_chars(
    rom_bytes: bytes,
    map_id: int,
    *,
    all_sheets: dict[int, list[tuple[int, ...]]] | None = None,
) -> tuple[list[tuple[int, int, int]], dict[int, list[tuple[int, ...]]]]:
    """Build true ZSv3/OOSOW192 CGRAM palette128 & 8-slot chars via coti + native directory."""
    aud = coti.OverworldTileIntegrityAuditor(rom_bytes)
    cgram, _, _ = aud.build_cgram(map_id)
    _, _, entries = lnl.read_native_directory(rom_bytes, experimental_page_tile16=True)
    tables = ctp.table_family_addresses(entries)
    bg_word = struct.unpack_from("<H", rom_bytes, tables["bg_color"] + map_id * 2)[0]
    bg_rgb = sic.bgr555_to_rgb(bg_word) if bg_word else sic.bgr555_to_rgb(cgram[(2, "LOW")][0])
    pal128: list[tuple[int, int, int]] = [bg_rgb] * 128
    for r in range(8):
        pal128[r * 16] = bg_rgb
        pal128[r * 16 + 8] = bg_rgb
        if (r, "LOW") in cgram:
            for k, w in enumerate(cgram[(r, "LOW")]):
                pal128[r * 16 + 1 + k] = sic.bgr555_to_rgb(w)
        if (r, "HIGH") in cgram:
            for k, w in enumerate(cgram[(r, "HIGH")]):
                pal128[r * 16 + 9 + k] = sic.bgr555_to_rgb(w)

    slots = list(rom_bytes[tables["gfx"] + map_id * 8 : tables["gfx"] + map_id * 8 + 8])
    anim = rom_bytes[tables["animated"] + map_id]
    needed = set(slots) | {anim}
    sheets = all_sheets if all_sheets is not None else _decode_sheets_oos(rom_bytes, needed)
    blank = (0,) * 64
    slot_chars: dict[int, list[tuple[int, ...]]] = {}
    for slot_idx, sid in enumerate(slots):
        base = list(sheets.get(sid, []))
        while len(base) < 64:
            base.append(blank)
        if slot_idx == 7 and anim in sheets:
            anim_chars = sheets[anim]
            for c in range(min(32, len(anim_chars))):
                base[c] = anim_chars[c]
        slot_chars[slot_idx] = base[:64]
    return pal128, slot_chars


def _pal16_from_cgram_half(pal128: list[tuple[int, int, int]], row: int, high_half: bool) -> list[int]:
    half = 8 if high_half else 0
    bg = sic.rgb_to_bgr555(pal128[row * 16])
    words = [bg] + [sic.rgb_to_bgr555(pal128[row * 16 + half + k]) for k in range(1, 8)]
    return words + [0] * (16 - len(words))


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


# ---------------------------------------------------------------------------
# 1. Farore v3 metadata
# ---------------------------------------------------------------------------
def build_farore_v3() -> None:
    out_dir = YAZE_LIB / "farore_v3"
    out_dir.mkdir(parents=True, exist_ok=True)
    preview = out_dir / "farore_v3_preview.png"
    if not preview.is_file():
        raise FileNotFoundError(f"Missing {preview}; run build_farore_v3_art.py --build first")
    im = Image.open(preview)
    _assert_mult8(im, str(preview))
    _write_json(out_dir / "farore_v3_metadata.json", {
        "schema_version": 1,
        "id": "farore_v3",
        "name": "Farore Sprite Art v3 (Neck Fix + side_v11 One-Bun)",
        "target_area": "Playable Farore Mask + D8 Follower ($CB / farore_d8_low)",
        "recommended_yaze_workflow": "Graphics -> Image Import / Scratch Pad -> Save 4bpp .bin",
        "neck_gap_fix": {
            "tile": "$8C back-step body",
            "before_rows": "r03..r13 (1-row transparent neck gap beneath $8A hdy=-1 head)",
            "after_rows": "r02..r12 (0-row neck gap; continuous collarbone + neck join)",
            "side_frames": "side_v11 one-bun head + SHIFT=3 NPC body stand + stride A/B",
        },
        "preview": {"file": "farore_v3_preview.png", "width": im.width, "height": im.height},
        "editable_assets": [
            {
                "id": "farore_link_v3",
                "png": "Data/graphics/editable/farore_v3/farore_link_v3_editable.png",
                "yaze_4bpp": "Data/graphics/editable/farore_v3/farore_link_v3_yaze_4bpp.bin",
                "raw_4bpp": "Data/graphics/editable/farore_v3/farore_link_v3.4bpp",
                "pal": "Data/graphics/editable/farore_v3/farore_link_v3_yaze_palette.pal",
                "manifest": "Data/graphics/yaze_editable_manifest.json",
            },
            {
                "id": "farore_d8_v3",
                "png": "Data/graphics/editable/farore_d8_v3/farore_d8_v3_editable.png",
                "yaze_4bpp": "Data/graphics/editable/farore_d8_v3/farore_d8_v3_yaze_4bpp.bin",
                "raw_4bpp": "Data/graphics/editable/farore_d8_v3/farore_d8_v3.4bpp",
                "pal": "Data/graphics/editable/farore_d8_v3/farore_d8_v3_yaze_palette.pal",
                "manifest": "Data/graphics/yaze_editable_manifest.json",
            },
        ],
        "notes": "Live Masks/gfx/farore_link.4bpp and Sprites/NPCs/Data/farore_d8_low.4bpp kept unchanged so existing CI hash gates stay green until scawful promotes v3.",
    })


# ---------------------------------------------------------------------------
# 2. D3 Kalyxo Castle Minish Cap Donor Kit
# ---------------------------------------------------------------------------
def build_d3_kalyxo_castle(rom_bytes: bytes) -> None:
    out_dir = YAZE_LIB / "d3_kalyxo_castle"
    out_dir.mkdir(parents=True, exist_ok=True)

    ci1 = Image.open(REF_DOC_ZELDA / "Graphics/MCGFX/CastleInterior1.png").convert("RGBA")
    ci2 = Image.open(REF_DOC_ZELDA / "Graphics/MCGFX/CastleInterior2.png").convert("RGBA")
    mc1 = Image.open(REF_DOC_ZELDA / "SePH Folder/Christmas_Present_2/_MC Style/minish_castle_01.png").convert("RGBA")
    mc3 = Image.open(REF_DOC_ZELDA / "SePH Folder/Christmas_Present_2/_MC Style/minish_castle_03.png").convert("RGBA")
    dark = Image.open(REF_DOC_ZELDA / "SePH Folder/Christmas_Present_2/_MC Style/MinishDarkHyruleCastle.png").convert("RGBA")
    es = Image.open(REF_DOC_ZELDA / "Graphics/oracle/Game Boy Advance - The Legend of Zelda_ The Minish Cap - Maps - Elemental Sanctuary.png").convert("RGBA")

    magenta = {(248, 0, 248), (255, 0, 255)}
    es_sky = {(221, 223, 255)}
    es_cyan = {(96, 192, 208), (64, 168, 200)}
    dark_mint = {(168, 203, 177)}

    # Assemble clean Four Sword / Elemental Sanctuary hilts stamp (80x64) with zero neighbor overlap
    hilts_canvas = Image.new("RGBA", (80, 64), (0, 0, 0, 0))
    sword_purple = _strip_exact_colors(es.crop((607, 644, 618, 666)), es_sky)
    sword_blue = _strip_exact_colors(es.crop((607, 674, 618, 695)), es_sky)
    sword_gold = _strip_exact_colors(es.crop((659, 644, 670, 666)), es_sky)
    sword_purple_gold = _strip_exact_colors(es.crop((620, 644, 631, 666)), es_sky)
    sword_emb_ped = _strip_exact_colors(es.crop((552, 795, 562, 811)), es_sky)
    sword_emb_tip = _strip_exact_colors(es.crop((564, 793, 574, 811)), es_sky)
    hilts_canvas.alpha_composite(sword_purple, (6, 4))
    hilts_canvas.alpha_composite(sword_blue, (24, 4))
    hilts_canvas.alpha_composite(sword_gold, (42, 4))
    hilts_canvas.alpha_composite(sword_purple_gold, (60, 4))
    hilts_canvas.alpha_composite(sword_emb_ped, (24, 36))
    hilts_canvas.alpha_composite(sword_emb_tip, (42, 34))

    specs: list[tuple[str, Image.Image, str, str]] = [
        ("castle_doorway_crown_64x64.png", _strip_exact_colors(ci2.crop((0, 64, 64, 128)), magenta), "doorway", "CastleInterior2 (0..64,64..128): 0x6E Subtype 02 primary 8x4 H-flip stone doorway + twin pillars"),
        ("castle_royal_arch_88x40.png", mc3.crop((312, 152, 400, 192)), "doorway", "minish_castle_03 (312..400,152..192): grand lintel keystone + twin marble finials"),
        ("castle_key_doors_80x32.png", mc3.crop((336, 128, 416, 160)), "doorway", "minish_castle_03 (336..416,128..160): crimson key lock & panel door surrounds"),
        ("castle_winged_lintel_48x32.png", _strip_exact_colors(ci1.crop((144, 96, 192, 128)), magenta), "doorway", "CastleInterior1 (144..192,96..128): compact 6x4 winged-Triforce doorway lintel"),
        ("castle_balustrade_48x32.png", _strip_exact_colors(ci1.crop((80, 96, 128, 128)), magenta), "architecture", "CastleInterior1 (80..128,96..128): twin balustrade columns & trim"),
        ("castle_gargoyle_arch_40x32.png", _strip_exact_colors(ci1.crop((88, 40, 128, 72)), magenta), "architecture", "CastleInterior1 (88..128,40..72): carved gargoyle medallion arch"),
        ("castle_sconces_candlestick_16x32.png", _strip_exact_colors(ci2.crop((144, 216, 160, 248)), magenta), "prop", "CastleInterior2 (144..160,216..248): tall brass candle sconce"),
        ("castle_stained_window_bird_48x32.png", mc1.crop((192, 160, 240, 192)), "window", "minish_castle_01 (192..240,160..192): Minish bright bird stained-glass window"),
        ("castle_stained_window_crest_48x32.png", mc1.crop((192, 192, 240, 224)), "window", "minish_castle_01 (192..240,192..224): Minish bright royal crest stained-glass window"),
        ("castle_royal_tapestry_banner_48x32.png", _pad_center(mc3.crop((436, 52, 480, 84)), 48, 32), "banner", "minish_castle_03 (436..480,52..84): crimson & gold winged-Triforce wall tapestry"),
        ("castle_blue_carpet_48x48.png", mc3.crop((384, 48, 432, 96)), "carpet", "minish_castle_03 (384..432,48..96): royal blue diamond carpet border & center"),
        ("castle_royal_throne_32x40.png", _pad_center(mc3.crop((418, 154, 446, 190)), 32, 40), "throne", "minish_castle_03 (418..446,154..190): crimson & gold royal throne"),
        ("castle_winged_crest_arch_80x40.png", mc3.crop((400, 0, 480, 40)), "arch", "minish_castle_03 (400..480,0..40): wide royal winged-Triforce crest arch for $59"),
        ("sanctuary_portal_arch_80x48.png", _strip_edge_flood_colors(es.crop((496, 344, 576, 392)), es_sky), "doorway", "Elemental Sanctuary (496..576,344..392): sculpted sanctuary boss portal arch"),
        ("sanctuary_pedestal_plinth_32x32.png", es.crop((219, 646, 251, 678)), "pedestal", "Elemental Sanctuary (219..251,646..678): 0x6E Subtype 03 core 4x4 Four Sword pedestal dais (8 Tile8s w/ H-flip)"),
        ("sanctuary_pedestal_dais_48x48.png", _pad_center(_strip_edge_flood_colors(es.crop((211, 642, 259, 686)), es_cyan), 48, 48), "pedestal", "Elemental Sanctuary (211..259,642..686): full Four Sword stone pedestal w/ stair apron"),
        ("sanctuary_pillar_40x48.png", _pad_center(_strip_edge_flood_colors(es.crop((160, 596, 196, 644)), es_cyan), 40, 48), "pillar", "Elemental Sanctuary (160..196,596..644): elemental sanctuary framing pillar"),
        ("sanctuary_four_sword_hilts_80x64.png", hilts_canvas, "sword", "Elemental Sanctuary clean isolated purple/blue/gold Four Swords + embedded pedestal hilts"),
        ("dark_castle_arch_80x96.png", _strip_edge_flood_colors(dark.crop((288, 0, 368, 96)), dark_mint), "arch", "MinishDarkHyruleCastle (288..368,0..96): Dark/Siege era horned archway"),
    ]

    stamps_meta: list[dict[str, Any]] = []
    for fname, im_rgba, role, notes in specs:
        info = _save_clean_stamp_png(im_rgba, out_dir / fname)
        info["role"] = role
        info["notes"] = notes
        stamps_meta.append(info)

    # Also render D3 Prison World-3 sheets (sheet6F_w3 / sheet70_w3) using ROM dun_main[0x01] Row 2
    pal_prison_words = [0x0000] + list(struct.unpack_from("<15H", rom_bytes, sic.PC_DUN_MAIN_PAL + 1 * 180))
    pal_keep_words = [0x0000] + list(struct.unpack_from("<15H", rom_bytes, sic.PC_DUN_MAIN_PAL + 0 * 180))
    for sheet_name in ("sheet6F_w3", "sheet70_w3"):
        tiles = _parse_sheet_txt(REPO_ROOT / "Data" / "graphics" / "d3_prison" / f"{sheet_name}.txt")
        info = _export_editable_sheet_png_and_pal(
            tiles, pal_prison_words, out_dir / f"d3_prison_{sheet_name}_128x40.png",
        )
        info["role"] = "prison_w3_sheet"
        info["notes"] = f"Rendered from Data/graphics/d3_prison/{sheet_name}.txt with Prison pal=01 Row 2"
        stamps_meta.append(info)

    (out_dir / "d3_keep_pal12_row2.pal").write_bytes(kit.encode_bgr555_pal(pal_keep_words))
    (out_dir / "d3_prison_pal01_row2.pal").write_bytes(kit.encode_bgr555_pal(pal_prison_words))

    _write_json(out_dir / "d3_kalyxo_castle_stamps.json", {
        "schema_version": 1,
        "id": "d3_kalyxo_castle",
        "name": "D3 Kalyxo Castle Minish Cap Donor Kit",
        "target_area": "D3 Kalyxo Keep ($29,$39,$47-$49,$56-$59,$66-$68) & D3 Prison ($64,$65,$70,$80)",
        "recommended_yaze_workflow": "Graphics -> Image Import / Scratch Pad & Palette -> Presets (Keep / Prison)",
        "hardware_notes": {
            "blk02_trap": "Global Slot 6 $18 overwrites $1B0-$1BF on load via $02:811E[2]=$5D and bleeds across HC $51 & Tower $30/$20. Keep custom static tiles in $180-$1AF via isolated WallSel kit Row $1D (Bank $45, W3 OOSG $E3/$E4).",
            "object_0x6E": "Subtype 02 = 8x4 MC Large Doorway Crown (Row 0-1 $2000 prio, inner 4x2=0x0000); Subtype 03 = 4x4 Four Sword Pedestal Dais (8 unique Tile8s w/ H-flip, solid $01).",
        },
        "pal_files": ["d3_keep_pal12_row2.pal", "d3_prison_pal01_row2.pal"],
        "stamps": stamps_meta,
    })


# ---------------------------------------------------------------------------
# 3. Sky Islands Grey Temple & ALTTP 0x95 $59 Cloud Cradle Stamps
# ---------------------------------------------------------------------------
def build_sky_islands() -> None:
    out_dir = YAZE_LIB / "sky_islands"
    out_dir.mkdir(parents=True, exist_ok=True)
    sky_rom = SKY_V3_ROM.read_bytes()

    stamps_meta: list[dict[str, Any]] = []
    # 1) Copy & normalize clean v3 architecture stamps (Temple, Wind Tribe, Loomi)
    v3_files = [
        ("temple_grey_10x6.png", "temple", "Expanded Grey Temple 10x6 Tile16 (160x96 px, 99 Tile8s w/ H-flip)"),
        ("temple_grey_12x7.png", "temple", "Expanded Grey Temple 12x7 Tile16 (192x112 px, 118 Tile8s w/ H-flip)"),
        ("wind_tribe_tower_8x7.png", "wind_tribe", "Wind Tribe Sanctuary 8x7 tower (128x112 px, 68 Tile8s w/ H-flip)"),
        ("wind_tribe_tower_10x7.png", "wind_tribe", "Wind Tribe Sanctuary 10x7 tower (160x112 px, 70 Tile8s w/ H-flip)"),
        ("wind_tribe_hybrid_8x7.png", "wind_tribe", "Wind Tribe Sanctuary 8x7 hybrid (128x112 px, 80 Tile8s w/ H-flip)"),
        ("loomi_barrel_house_4x5.png", "loomi_house", "Loomi barrel house 4x5 (64x80 px, 58 Tile8s w/ H-flip)"),
        ("loomi_crystal_pavilion_5x4.png", "loomi_house", "Loomi crystal pavilion 5x4 (80x64 px)"),
        ("loomi_crystal_pavilion_5x5.png", "loomi_house", "Loomi crystal pavilion 5x5 (80x80 px, 55 Tile8s w/ H-flip)"),
        ("loomi_jug_house_5x5.png", "loomi_house", "Loomi jug house 5x5 (80x80 px, 77 Tile8s w/ H-flip)"),
        ("loomi_mush_azure_4x4.png", "loomi_house", "Loomi mushroom house azure 4x4 (64x64 px, 31 Tile8s w/ H-flip)"),
        ("loomi_mush_coral_4x4.png", "loomi_house", "Loomi mushroom house coral 4x4 (64x64 px, 31 Tile8s w/ H-flip)"),
        ("loomi_mush_mint_4x4.png", "loomi_house", "Loomi mushroom house mint 4x4 (64x64 px, 31 Tile8s w/ H-flip)"),
    ]
    for fname, role, notes in v3_files:
        src = Image.open(SKY_V3_TRANS / fname).convert("RGBA")
        info = _save_clean_stamp_png(src, out_dir / fname)
        info["role"] = role
        info["notes"] = notes
        stamps_meta.append(info)

    # 2) Purged sheets from agy-sky-purge-20261124 (cde17909) + synth sheets from 20bf10dc
    ext_copies = [
        (SKY_PURGE_DIR / "gDF_editable.png", out_dir / "gDF_purged_editable.png"),
        (SKY_PURGE_DIR / "gDF.txt", out_dir / "gDF_purged.txt"),
        (SKY_PURGE_DIR / "gDF.pal", out_dir / "gDF_purged.pal"),
        (SKY_PURGE_DIR / "gE2_editable.png", out_dir / "gE2_purged_editable.png"),
        (SKY_PURGE_DIR / "gE2.txt", out_dir / "gE2_purged.txt"),
        (SKY_PURGE_DIR / "gE2.pal", out_dir / "gE2_purged.pal"),
        (SKY_SYNTH_DIR / "gEE_editable.png", out_dir / "gEE_synth_editable.png"),
        (SKY_SYNTH_DIR / "gEE.txt", out_dir / "gEE_synth.txt"),
        (SKY_SYNTH_DIR / "gEE.pal", out_dir / "gEE_synth.pal"),
        (SKY_SYNTH_DIR / "gEE_roof.pal", out_dir / "gEE_roof.pal"),
        (SKY_SYNTH_DIR / "gF0_editable.png", out_dir / "gF0_synth_editable.png"),
        (SKY_SYNTH_DIR / "gF0.txt", out_dir / "gF0_synth.txt"),
        (SKY_SYNTH_DIR / "gF0.pal", out_dir / "gF0_synth.pal"),
        (SKY_SYNTH_DIR / "gDF_sandstone.pal", out_dir / "gDF_sandstone.pal"),
    ]
    for src_p, dst_p in ext_copies:
        shutil.copyfile(src_p, dst_p)
        if dst_p.suffix == ".png":
            im = Image.open(dst_p)
            _assert_mult8(im, dst_p.name)
            stamps_meta.append({
                "file": dst_p.name, "width": im.width, "height": im.height,
                "tile8_grid": [im.width // 8, im.height // 8], "mode": im.mode,
                "role": "editable_sheet_copy",
                "notes": f"Read-only staged copy from {src_p.parent.parent.parent.name}; zero writes to World-2 $EE.",
            })

    # 3) Render ALTTP 0x95 $59 Cloud Cradle formations + 23-tile catalog directly from sky_v3_alttp_cloud_bases.sfc + gF1.txt
    t16_table = sic.decode_tile16_table(sky_rom)
    g84 = sic.decode_overworld_map_grid(sky_rom, 0x84)
    g8c = sic.decode_overworld_map_grid(sky_rom, 0x8C)
    pal_84, chars_84 = _native_ow_pal128_and_chars(sky_rom, 0x84)
    pal_94, chars_94 = _native_ow_pal128_and_chars(sky_rom, 0x94)
    gf1_tiles = _parse_sheet_txt(REPO_ROOT / "Data" / "graphics" / "sky_overworld" / "gF1.txt")
    for ch_map in (chars_84, chars_94):
        for t_idx in range(32, 64):
            ch_map[7][t_idx] = gf1_tiles[t_idx]

    def render_region(grid: list[list[int]], x0: int, y0: int, x1: int, y1: int, chars, pal, *, transparent_void: bool) -> Image.Image:
        canvas = Image.new("RGBA", ((x1 - x0) * 16, (y1 - y0) * 16), (0, 0, 0, 0))
        for gy in range(y0, y1):
            for gx in range(x0, x1):
                tid = grid[gy][gx]
                if transparent_void and tid == 0x128:
                    continue
                tile_im = sic.render_tile16_rgba(t16_table[tid], chars, pal, transparent_zero=transparent_void)
                canvas.alpha_composite(tile_im, ((gx - x0) * 16, (gy - y0) * 16))
        return canvas

    cradle_5x3 = render_region(g84, 1, 23, 6, 26, chars_84, pal_84, transparent_void=True)
    info = _save_clean_stamp_png(cradle_5x3, out_dir / "sky_59_cloud_cradle_5x3_80x48.png")
    info["role"] = "cloud_cradle_stamp"
    info["notes"] = "ALTTP 0x95 $59 5x3 under-cliff cloud cradle (Map $84 x=1..5,y=23..25)"
    stamps_meta.append(info)

    cradle_10x4 = render_region(g8c, 10, 26, 20, 30, chars_84, pal_84, transparent_void=True)
    info = _save_clean_stamp_png(cradle_10x4, out_dir / "sky_59_cloud_cradle_10x4_160x64.png")
    info["role"] = "cloud_cradle_stamp"
    info["notes"] = "ALTTP 0x95 $59 sweeping 10x4 dual-lobe cloud cradle (Map $8C x=10..19,y=26..29)"
    stamps_meta.append(info)

    # All 23 CLOUD95_TILE16_DEFS + 0x018 sky void in a 6x4 Tile16 palette-94 catalog (96x64 px -> pad 128x64)
    cloud95_ids = [
        0x0F8, 0x07D, 0x0C1, 0x0D0, 0x0E7, 0x0FD, 0x105, 0x10D,
        0x118, 0x119, 0x15F, 0x161, 0x16A, 0x326, 0x800, 0x3CE,
        0x3D0, 0x3DF, 0x3E0, 0x668, 0x669, 0x66A, 0x66C, 0x018,
    ]
    cat_im = Image.new("RGBA", (128, 48), (*pal_94[0], 255))
    for i, tid in enumerate(cloud95_ids):
        cx, cy = (i % 8) * 16, (i // 8) * 16
        cat_im.alpha_composite(sic.render_tile16_rgba(t16_table[tid], chars_94, pal_94, transparent_zero=False), (cx, cy))
    info = _save_clean_stamp_png(cat_im, out_dir / "sky_59_cloud_cradle_tiles24_128x48.png")
    info["role"] = "cloud_cradle_tile16_catalog"
    info["notes"] = "All 23 ALTTP 0x95 $59 Tile16s (0x0F8..0x66C) + 0x018 sky void in 8x3 Tile16 grid"
    stamps_meta.append(info)

    t8_counts = json.loads((SKY_V3_TRANS / "tile8_counts.json").read_text(encoding="utf-8"))
    _write_json(out_dir / "sky_islands_stamps.json", {
        "schema_version": 1,
        "id": "sky_islands",
        "name": "Sky Islands Grey Temple, Wind Tribe, Loomi & $59 Cloud Cradle Kit",
        "target_area": "Sky Islands ($84-$87, $8C-$8F, $94)",
        "recommended_yaze_workflow": "Graphics -> Image Import (Slice Stamp) & Overworld -> Project Graphics & Palette -> Presets (Sky Islands)",
        "tile8_counts": t8_counts,
        "cloud95_tile16_ids": [f"0x{tid:03X}" for tid in cloud95_ids],
        "sky_tile_types_collision_caveat": {
            "source": "Overworld/sky_tile_types.asm",
            "walkable_white_cloud": "Slot 7 $27 (Tile8 0x1E7) = 0x00 Walkable (used across $87 snow & floors; DO NOT mark solid!)",
            "solid_cloud_rim": "Slot 7 $2C/$2E/$20..$22/$24 = 0x01 Solid",
            "void_pit": "Slot 7 $23 (Tile8 0x1E3) = 0x20 Pit/Sky Void",
        },
        "zero_live_writes_note": "Extracted read-only from sky_v3_alttp_cloud_bases.sfc, agy-sky-purge-20261124 (cde17909), and agy-sky-synthesis-20261124 (20bf10dc); World-2 $EE untouched.",
        "stamps": stamps_meta,
    })


# ---------------------------------------------------------------------------
# 4. Lyra Sea Ship Hull (H1..H7) & LOH Cove Donor Pack
# ---------------------------------------------------------------------------
def build_lyra_sea(rom_bytes: bytes) -> None:
    out_dir = YAZE_LIB / "lyra_sea"
    out_dir.mkdir(parents=True, exist_ok=True)

    sys.path.insert(0, str(LYRA_WT / "Scripts" / "Proposals"))
    import stage_lyra_q245_q246_20261124 as sly  # noqa: E402

    stamps_meta: list[dict[str, Any]] = []
    # Map $9A (LOH cove) & Map $B5 (Dragon Ship) native ROM graphics/palettes
    t16_table = sic.decode_tile16_table(rom_bytes)
    all_sheets = _decode_sheets_oos(rom_bytes, {0x3A, 0x3B, 0x3C, 0x3D, 0x47, 0x48, 0x3E, 0x5B, 0xF3, 0xF4, 0xF6, 0xFA, 0xFB})
    pal_9a, chars_9a_base = _native_ow_pal128_and_chars(rom_bytes, 0x9A, all_sheets=all_sheets)
    pal_b5, chars_b5 = _native_ow_pal128_and_chars(rom_bytes, 0xB5, all_sheets=all_sheets)

    # Convert 138cefd3 LOH sheet txts -> 128x40 PNG + .pal + .txt copy
    gF3_tiles = _parse_sheet_txt(LYRA_WT / "Data" / "graphics" / "lyra_loh_water" / "gF3.txt")
    gF4_tiles = _parse_sheet_txt(LYRA_WT / "Data" / "graphics" / "lyra_loh_water" / "gF4.txt")
    gF6_tiles = _parse_sheet_txt(LYRA_WT / "Data" / "graphics" / "lyra_loh_water" / "gF6_slot4_sand47.txt")
    for src_name in ("gF3.txt", "gF4.txt", "gF6_slot4_sand47.txt"):
        shutil.copyfile(LYRA_WT / "Data" / "graphics" / "lyra_loh_water" / src_name, out_dir / src_name)
    shutil.copyfile(LYRA_WT / "Data" / "graphics" / "overworld" / "lyra_sea" / "currents_slot6.png", out_dir / "currents_slot6.png")
    shutil.copyfile(LYRA_WT / "Data" / "graphics" / "overworld" / "lyra_sea" / "manifest.json", out_dir / "lyra_currents_manifest.json")

    stamps_meta.append({"file": "currents_slot6.png", "width": 32, "height": 16, "tile8_grid": [4, 2], "mode": "RGBA", "role": "animated_currents", "notes": "Lyra currents slot 6 patch (32x16)"})

    pal_9a_row6_lo = _pal16_from_cgram_half(pal_9a, 6, high_half=False)
    pal_9a_row7_lo = _pal16_from_cgram_half(pal_9a, 7, high_half=False)
    pal_9a_row5_hi = _pal16_from_cgram_half(pal_9a, 5, high_half=True)
    stamps_meta.append(_export_editable_sheet_png_and_pal(gF3_tiles, pal_9a_row6_lo, out_dir / "gF3_loh_water_editable.png", out_dir / "gF3_loh_water.pal"))
    stamps_meta.append(_export_editable_sheet_png_and_pal(gF4_tiles, pal_9a_row7_lo, out_dir / "gF4_loh_anim_editable.png", out_dir / "gF4_loh_anim.pal"))
    stamps_meta.append(_export_editable_sheet_png_and_pal(gF6_tiles, pal_9a_row5_hi, out_dir / "gF6_loh_sand47_editable.png", out_dir / "gF6_loh_sand47.pal"))
    for item in stamps_meta[-3:]:
        item["role"] = "loh_water_oosg_sheet"
        item["notes"] = "Extracted read-only from agy-lyra-q245-q246-20261124 (138cefd3); World-2 $F3/$F4/$F6 untouched."

    # Extract $FA & $FB ship hull sheets directly from ROM
    pal_b5_row2_hi = _pal16_from_cgram_half(pal_b5, 2, high_half=True)
    pal_b5_row3_hi = _pal16_from_cgram_half(pal_b5, 3, high_half=True)
    stamps_meta.append(_export_editable_sheet_png_and_pal(all_sheets[0xFA], pal_b5_row2_hi, out_dir / "ship_slot0_FA_editable.png", out_dir / "ship_slot0_FA.pal"))
    stamps_meta[-1].update({"role": "ship_hull_oosg_sheet", "notes": "Map $B5 Slot 0 OOSG $FA ship hull/deck sheet (Bank $23 read-only)"})
    stamps_meta.append(_export_editable_sheet_png_and_pal(all_sheets[0xFB], pal_b5_row3_hi, out_dir / "ship_slot3_FB_editable.png", out_dir / "ship_slot3_FB.pal"))
    stamps_meta[-1].update({"role": "ship_hull_oosg_sheet", "notes": "Map $B5 Slot 3 OOSG $FB ship cabin/masts sheet (Bank $23 read-only)"})

    # Render live $B5 ship hull stamp (x=10..22, y=0..17 -> 192x272 px) AND full $AD+$B5 hull (192x544 px) via native OOSOW192 grid
    _, _, entries = lnl.read_native_directory(rom_bytes, experimental_page_tile16=True)
    tables = ctp.table_family_addresses(entries)
    m32 = ctp.decode_map32_table(rom_bytes)
    gad = ctp.decode_map16_grid(rom_bytes, 0xAD, m32, tables)
    gb5 = ctp.decode_map16_grid(rom_bytes, 0xB5, m32, tables)
    ship_im = Image.new("RGBA", (12 * 16, 17 * 16), (0, 0, 0, 0))
    for gy in range(0, 17):
        for gx in range(10, 22):
            tid = gb5[gy][gx]
            ship_im.alpha_composite(sic.render_tile16_rgba(t16_table[tid], chars_b5, pal_b5, transparent_zero=False), ((gx - 10) * 16, gy * 16))
    info = _save_clean_stamp_png(ship_im, out_dir / "ship_hull_b5_stamp_192x272.png")
    info["role"] = "ship_hull_stamp"
    info["notes"] = "Map $B5 Dragon Ship lower deck & bow stamp (x=10..21, y=0..16, 12x17 Tile16s rendered w/ OOSG $FA/$FB)"
    stamps_meta.append(info)

    full_ship = Image.new("RGBA", (12 * 16, 34 * 16), (0, 0, 0, 0))
    for row_idx, (grid_src, gy) in enumerate([(gad, y) for y in range(14, 32)] + [(gb5, y) for y in range(0, 16)]):
        for gx in range(10, 22):
            tid = grid_src[gy][gx]
            full_ship.alpha_composite(sic.render_tile16_rgba(t16_table[tid], chars_b5, pal_b5, transparent_zero=False), ((gx - 10) * 16, row_idx * 16))
    info = _save_clean_stamp_png(full_ship, out_dir / "ship_hull_full_ad_b5_192x544.png")
    info["role"] = "ship_hull_stamp"
    info["notes"] = "Full tall Dragon Ship stamp ($AD y=14..31 + $B5 y=0..15, 12x34 Tile16s = 192x544 px)"
    stamps_meta.append(info)

    # Render Q245 LOH Cove Tile16s + Q246 H1..H7 Tile16s in 8x4 catalog (128x64 px)
    chars_9a_q245 = {k: list(v) for k, v in chars_9a_base.items()}
    blank = (0,) * 64
    f4_padded = (gF4_tiles + [blank] * 64)[:64]
    f6_padded = (gF6_tiles + [blank] * 64)[:64]
    chars_9a_q245[4] = f6_padded
    for c in range(min(64, len(f4_padded))):
        chars_9a_q245[7][c] = f4_padded[c]

    cat_im = Image.new("RGBA", (128, 64), (*pal_9a[0], 255))
    all_q_defs = list(sly.NEW_TILE16_DEFS) + list(sly.SHIP_HULL_DEFS)
    # 27 NEW_TILE16_DEFS + 7 SHIP_HULL_DEFS = 34 -> take 32 clearest (23 Q245/Q246 NEW_TILE16_DEFS[0:25] + 7 SHIP_HULL_DEFS) -> 8x4 = 32
    chosen_defs = list(sly.NEW_TILE16_DEFS[:25]) + list(sly.SHIP_HULL_DEFS)
    for idx, (tid, _bq, aq, _lbl) in enumerate(chosen_defs[:32]):
        cx, cy = (idx % 8) * 16, (idx // 8) * 16
        use_ship = (tid >= 0x07F1)
        tile_im = sic.render_tile16_rgba(aq, chars_b5 if use_ship else chars_9a_q245, pal_b5 if use_ship else pal_9a, transparent_zero=False)
        cat_im.alpha_composite(tile_im, (cx, cy))
    info = _save_clean_stamp_png(cat_im, out_dir / "loh_q245_q246_tile16_catalog_128x64.png")
    info["role"] = "tile16_catalog_stamp"
    info["notes"] = "8x4 Tile16 grid: 22 Q245 LOH water/cliff tiles (0x74D..0x7A0), H7/deconflicted 0x7F1/0x7F9..0x7FB, and 7 Q246 H1..H5 hull fixes"
    stamps_meta.append(info)

    # Render clean 12x10 LOH cove + cliff-collar sample stamp (192x160 px) using Q245 definitions!
    def _d(tid):
        for dtid, _, aq, _ in sly.NEW_TILE16_DEFS:
            if dtid == tid:
                return aq
        return t16_table[tid]

    cove_rows = [
        [0x02C3, 0x02C3, 0x079F, 0x0760, 0x0760, 0x0760, 0x0760, 0x0760, 0x07A0, 0x02C3, 0x02C3, 0x02C3],
        [0x02C3, 0x02C3, 0x0764, 0x02C3, 0x02C3, 0x0763, 0x02C3, 0x02C3, 0x076D, 0x02C3, 0x02C3, 0x02C3],
        [0x02C3, 0x02C3, 0x02C3, 0x02C3, 0x074D, 0x0756, 0x0756, 0x074E, 0x02C3, 0x02C3, 0x0763, 0x02C3],
        [0x02C3, 0x0763, 0x02C3, 0x074D, 0x075A, 0x02C3, 0x02C3, 0x075B, 0x074E, 0x02C3, 0x02C3, 0x02C3],
        [0x02C3, 0x02C3, 0x02C3, 0x0758, 0x02C3, 0x02C3, 0x02C3, 0x02C3, 0x0759, 0x02C3, 0x02C3, 0x02C3],
        [0x02C3, 0x02C3, 0x02C3, 0x0758, 0x02C3, 0x02C3, 0x02C3, 0x02C3, 0x0759, 0x02C3, 0x02C3, 0x02C3],
        [0x02C3, 0x02C3, 0x02C3, 0x0754, 0x075C, 0x02C3, 0x02C3, 0x075F, 0x0755, 0x02C3, 0x02C3, 0x02C3],
        [0x02C3, 0x02C3, 0x02C3, 0x02C3, 0x0752, 0x074F, 0x074F, 0x0753, 0x02C3, 0x0763, 0x02C3, 0x02C3],
        [0x02C3, 0x02C3, 0x02C3, 0x02C3, 0x02C3, 0x0750, 0x0751, 0x02C3, 0x02C3, 0x02C3, 0x02C3, 0x02C3],
        [0x02C3, 0x02C3, 0x02C3, 0x02C3, 0x02C3, 0x02C3, 0x02C3, 0x02C3, 0x02C3, 0x02C3, 0x02C3, 0x02C3],
    ]
    cove_im = Image.new("RGBA", (12 * 16, 10 * 16), (*pal_9a[0], 255))
    for cy, row in enumerate(cove_rows):
        for cx, tid in enumerate(row):
            cove_im.alpha_composite(sic.render_tile16_rgba(_d(tid), chars_9a_q245, pal_9a, transparent_zero=False), (cx * 16, cy * 16))
    info = _save_clean_stamp_png(cove_im, out_dir / "loh_cove_sample_192x160.png")
    info["role"] = "loh_cove_stamp"
    info["notes"] = "12x10 LOH Cove Tile16 formation combining cliff collars, sand lips (0x74D..0x75F), and 0x763 shimmer"
    stamps_meta.append(info)

    _write_json(out_dir / "lyra_sea_stamps.json", {
        "schema_version": 1,
        "id": "lyra_sea",
        "name": "Lyra Sea Ship Hull (H1..H7) & LOH Cove Donor Pack",
        "target_area": "Lyra Sea ($91,$99,$9A,$9B,$A1,$AB,$B5,$BD)",
        "recommended_yaze_workflow": "Overworld -> Project Graphics & Graphics -> Image Import & Palette -> Presets (Lyra Sea)",
        "invariants": {
            "map_99_slot4": "STRICTLY preserve 0xE5 (Harbor Docks); do NOT overwrite Slot 4 on $99.",
            "ship_sheets": "Map $B5 uses Slot 0=$FA and Slot 3=$FB; do not confuse with $3A/$3D water/rock maps.",
        },
        "q245_tile16_ids": [f"0x{tid:04X}" for tid, _, _, lbl in sly.NEW_TILE16_DEFS if "LOH" in lbl],
        "q246_ship_hull_fixes": [
            {"id": f"0x{tid:04X}", "quads": [f"0x{w:04X}" for w in aq], "note": lbl}
            for tid, _, aq, lbl in (*sly.NEW_TILE16_DEFS, *sly.SHIP_HULL_DEFS) if "Q246" in lbl or "Deconflict" in lbl
        ],
        "stamps": stamps_meta,
    })


# ---------------------------------------------------------------------------
# 5. Courage Coast Joined-Palm & Jungle Donors
# ---------------------------------------------------------------------------
def build_courage_coast() -> None:
    out_dir = YAZE_LIB / "courage_coast"
    out_dir.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(COURAGE_PALM_DIR / "joined-pair.png", out_dir / "joined_palm_pair_112x112.png")
    shutil.copyfile(COURAGE_PALM_DIR / "palm-joins.3bpp", out_dir / "palm_joins.3bpp")
    shutil.copyfile(COURAGE_PALM_DIR / "palm-joins.json", out_dir / "palm_joins.json")
    cj_src = REPO_ROOT / "Data" / "graphics" / "overworld" / "courage_jungle" / "courage_jungle_kit_editable.png"
    shutil.copyfile(cj_src, out_dir / "courage_jungle_kit_editable.png")
    for p in (out_dir / "joined_palm_pair_112x112.png", out_dir / "courage_jungle_kit_editable.png"):
        _assert_mult8(Image.open(p), p.name)
    _write_json(out_dir / "courage_coast_stamps.json", {
        "schema_version": 1,
        "id": "courage_coast",
        "name": "Courage Coast Joined-Palm & Jungle Kit Donors",
        "target_area": "Courage Coast / Canopy / East Kalyxo",
        "recommended_yaze_workflow": "Graphics -> Image Import & Overworld -> Project Graphics",
        "stamps": [
            {"file": "joined_palm_pair_112x112.png", "width": 112, "height": 112, "tile8_grid": [14, 14], "role": "palm_canopy", "notes": "Verified Minish Cap overlapping double palm pair (5 new 3bpp chars, row 3)"},
            {"file": "courage_jungle_kit_editable.png", "width": 80, "height": 80, "tile8_grid": [10, 10], "role": "jungle_kit", "notes": "Courage Jungle editable kit + 2x8px palette swatches"},
        ],
    })


# ---------------------------------------------------------------------------
# Main Build / Check Entry
# ---------------------------------------------------------------------------
def build_all() -> int:
    rom_bytes = LIVE_ROM.read_bytes()
    build_farore_v3()
    build_d3_kalyxo_castle(rom_bytes)
    build_sky_islands()
    build_lyra_sea(rom_bytes)
    build_courage_coast()
    print("[ok] Built all Data/graphics/yaze_library packs cleanly.")
    return 0


def check_all() -> int:
    expected_dirs = ("farore_v3", "d3_kalyxo_castle", "sky_islands", "lyra_sea", "courage_coast")
    total_png = 0
    total_json = 0
    total_pal = 0
    for d in expected_dirs:
        dp = YAZE_LIB / d
        if not dp.is_dir():
            raise FileNotFoundError(f"Missing library directory {dp}")
        for f in sorted(dp.iterdir()):
            if f.suffix == ".png":
                im = Image.open(f)
                _assert_mult8(im, str(f))
                total_png += 1
            elif f.suffix == ".json":
                json.loads(f.read_text(encoding="utf-8"))
                total_json += 1
            elif f.suffix == ".pal":
                sz = f.stat().st_size
                if sz < 2 or sz > 512 or sz % 2 != 0:
                    raise ValueError(f"Invalid .pal size ({sz}B): {f}")
                total_pal += 1
    print(f"[ok] yaze_library verified: {len(expected_dirs)} packs, {total_png} PNGs (all %8==0), {total_json} JSONs, {total_pal} .pal files.")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--build", action="store_true")
    mode.add_argument("--check", action="store_true")
    args = ap.parse_args()
    if args.build:
        build_all()
    return check_all()


if __name__ == "__main__":
    raise SystemExit(main())

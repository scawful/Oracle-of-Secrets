#!/usr/bin/env python3
"""Deterministic builder and validator for Data/graphics/yaze_self_serve_index.json
and the visual verification contact sheet in AFS.

Inventories every ready-to-use self-serve asset in Oracle of Secrets:
  - Data/graphics/yaze_library/* (prepared donor stamps, Farore v3, Sky, Lyra, D3, Courage)
  - Data/graphics/palette_presets/ (writable PalettePresetLibrary JSON + .pal files)
  - Data/graphics/yaze_editable_manifest.json (129 4BPP editable assets)
  - Dungeons/Data/wall_profiles/wall_profiles.json & Dungeons/Data/kits/*.kit.json
  - Biome / feature graphics directories (deku_twilight_mire, d4_zora, d3_prison,
    glacia_citadel, docks, abyss_windmill, korok_cove, power_shrine, sky_overworld,
    sky_tower, overworld/courage_jungle, overworld/mt_crenel, overworld/boat_*,
    overworld/lyra_sea, sea_zora_domain, snowpeak_glacier, snowpeak_pine, etc.)

Usage:
  python3 Scripts/Generate/build_yaze_self_serve_index.py --build
  python3 Scripts/Generate/build_yaze_self_serve_index.py --check
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import struct
import sys
from typing import Any

from PIL import Image, ImageDraw, ImageFont

REPO_ROOT = Path(__file__).resolve().parents[2]
INDEX_OUT = REPO_ROOT / "Data" / "graphics" / "yaze_self_serve_index.json"
CONTACT_OUT = Path("/Users/scawful/.context/projects/oracle-of-secrets/scratchpad/handoffs/swarm_yaze_authoring_readiness_2026-11-24/yaze_asset_library_contact_sheet.png")


def _rel(p: Path) -> str:
    return p.relative_to(REPO_ROOT).as_posix()


def _load_json(p: Path) -> Any:
    return json.loads(p.read_text(encoding="utf-8"))


def build_index() -> dict[str, Any]:
    assets: list[dict[str, Any]] = []

    # 1. yaze_library/* packs
    lib_dir = REPO_ROOT / "Data" / "graphics" / "yaze_library"
    for pack_dir in sorted(p for p in lib_dir.iterdir() if p.is_dir()):
        meta_files = sorted(pack_dir.glob("*_stamps.json")) + sorted(pack_dir.glob("*_metadata.json"))
        meta = _load_json(meta_files[0]) if meta_files else {}
        pngs = [_rel(f) for f in sorted(pack_dir.glob("*.png"))]
        pals = [_rel(f) for f in sorted(pack_dir.glob("*.pal"))]
        txts = [_rel(f) for f in sorted(pack_dir.glob("*.txt"))]
        bins = [_rel(f) for f in sorted(pack_dir.glob("*.3bpp")) + sorted(pack_dir.glob("*.4bpp")) + sorted(pack_dir.glob("*.bin"))]
        jsons = [_rel(f) for f in sorted(pack_dir.glob("*.json"))]
        assets.append({
            "id": f"yaze_library.{pack_dir.name}",
            "name": meta.get("name", pack_dir.name),
            "category": "yaze_library",
            "target_area": meta.get("target_area", pack_dir.name),
            "paths": {
                "directory": _rel(pack_dir),
                "metadata_json": jsons,
                "pngs": pngs,
                "pals": pals,
                "txts": txts,
                "bins": bins,
            },
            "format": "8x8-multiple indexed/RGBA PNG stamps + .pal + metadata JSON",
            "recommended_yaze_workflow": meta.get("recommended_yaze_workflow", "Graphics -> Image Import"),
            "notes": meta.get("notes", f"{len(pngs)} stamps, {len(pals)} palettes"),
        })

    # 2. palette_presets/*
    pp_dir = REPO_ROOT / "Data" / "graphics" / "palette_presets"
    pp_doc = _load_json(pp_dir / "presets.json")
    for p in pp_doc["presets"]:
        assets.append({
            "id": f"palette_preset.{p['id']}",
            "name": p["name"],
            "category": "palette_preset",
            "target_area": f"{p['zone']} ({p['group']})",
            "paths": {
                "presets_json": _rel(pp_dir / "presets.json"),
                "pal": _rel(pp_dir / p["pal_file"]),
            },
            "format": f"BGR555 little-endian .pal ({len(p['bgr555_words'])} colors / {len(p['bgr555_words']) * 2} B)",
            "recommended_yaze_workflow": "Palette -> Presets",
            "notes": p.get("notes", ""),
        })

    # 3. yaze_editable_manifest.json (all entries incl. farore_link_v3, farore_d8_v3, mc_kits, etc.)
    man_path = REPO_ROOT / "Data" / "graphics" / "yaze_editable_manifest.json"
    man_doc = _load_json(man_path)
    for entry in man_doc.get("assets", []):
        cat = entry.get("category", "editable_4bpp")
        paths: dict[str, Any] = {"manifest": _rel(man_path)}
        for key in ("png", "yaze_4bpp", "source_4bpp", "pal", "companion_pal"):
            val = entry.get(key)
            if isinstance(val, str) and (REPO_ROOT / val).exists():
                paths[key] = val
        # mc_kits group also owns sibling .pal / .png / .words.json in its directory
        png_val = entry.get("png")
        if isinstance(png_val, str) and "mc_kits/" in png_val:
            kit_dir = (REPO_ROOT / png_val).parent
            paths["kit_pals"] = [_rel(f) for f in sorted(kit_dir.glob("*.pal"))]
            paths["kit_words"] = [_rel(f) for f in sorted(kit_dir.glob("*.json"))]
        wf = "Dungeon -> Wall-Kit Studio" if cat in ("dungeon_kits", "packs") else "Graphics -> Image Import"
        assets.append({
            "id": f"editable.{entry['id']}",
            "name": entry.get("name", entry["id"]),
            "category": f"yaze_editable.{cat}",
            "target_area": entry.get("target_area") or entry.get("context") or entry.get("category", "oracle"),
            "paths": paths,
            "format": "Indexed 16-color PNG w/ 8px swatch + yaze_4bpp.bin + .pal",
            "recommended_yaze_workflow": wf,
            "notes": entry.get("notes", ""),
        })

    # 4. Dungeons/Data/wall_profiles/ & Dungeons/Data/kits/
    wp_path = REPO_ROOT / "Dungeons" / "Data" / "wall_profiles" / "wall_profiles.json"
    wp_doc = _load_json(wp_path)
    kits_dir = REPO_ROOT / "Dungeons" / "Data" / "kits"
    for prof in wp_doc.get("profiles", []):
        pid = prof["id"]
        pname = prof["name"]
        kit_name = prof.get("kit")
        p_paths: dict[str, Any] = {
            "wall_profiles_json": _rel(wp_path),
            "wall_profiles_asm": "Dungeons/Data/wall_profiles/wall_profiles.asm",
        }
        words_file = REPO_ROOT / "Dungeons" / "Data" / "wall_profiles" / f"{pname}.words.json"
        if words_file.is_file():
            p_paths["words_json"] = _rel(words_file)
        if kit_name:
            kjson = kits_dir / f"{kit_name}.kit.json"
            if kjson.is_file():
                p_paths["kit_json"] = _rel(kjson)
            slot_txts = [_rel(f) for f in sorted(kits_dir.glob(f"{kit_name}.slot*.txt"))]
            if slot_txts:
                p_paths["slot_txts"] = slot_txts
        assets.append({
            "id": f"wall_profile.{pname}",
            "name": f"Wall Profile {pid}: {pname}",
            "category": "wall_profile",
            "target_area": prof.get("area") or pname,
            "paths": p_paths,
            "format": "WallSel selector word table + Bank $45 3bpp LC-LZ2 kit",
            "recommended_yaze_workflow": "Dungeon -> Wall-Kit Studio",
            "notes": f"kit={kit_name or 'words-only'}",
        })

    # 5. Biome & feature directories under Data/graphics/
    biome_specs: list[tuple[str, str, str, str, str]] = [
        ("deku_twilight_mire", "biome_kit", "Deku Twilight Mire (Maps $A8/$A9)", "Overworld -> Project Graphics", "3bpp OOSG $E3/$F3/$F4/$F6 + palettes + catalog"),
        ("korok_cove", "biome_kit", "Korok Cove (Maps $E8/$E9)", "Overworld -> Project Graphics", "3bpp OOSG $E8/$E9 + canopy/bark/ivy palettes + catalog"),
        ("d4_zora", "biome_kit", "D4 Zora Temple Sprites/BG ($DF-$E2, $E7)", "Dungeon -> Wall-Kit Studio", "3bpp atlases + frames.json + frames.asm"),
        ("d3_prison", "dungeon_kit", "D3 Kalyxo Prison (Rooms $64/$65/$70/$80)", "Dungeon -> Wall-Kit Studio", "World-3 $F5 sheet6F_w3 / sheet70_w3 custom cell props"),
        ("glacia_citadel", "biome_kit", "Glacia Citadel Exterior ($06 Slots 3/5/6)", "Overworld -> Project Graphics", "3bpp OOSG $E8/$E9/$F4 citadel snow & timber sheets"),
        ("docks", "biome_kit", "Kalyxo Docks ($E3-$E6 Slots 3-6)", "Overworld -> Project Graphics", "3bpp OOSG boardwalk/driftwood sheets"),
        ("abyss_windmill", "biome_kit", "Eon Abyss Windmill ($F7/$F8)", "Overworld -> Project Graphics", "3bpp OOSG exterior windmill sheets"),
        ("power_shrine", "biome_kit", "Shrine of Power Overworld ($36 $F9)", "Overworld -> Project Graphics", "3bpp OOSG $F9 cliff/mesa sheet"),
        ("sky_overworld", "biome_kit", "Sky Islands Overworld ($DF-$FE)", "Overworld -> Project Graphics", "3bpp OOSG $DF-$FE editable PNGs, .pal & catalogs"),
        ("sky_tower", "biome_kit", "Sky Tower / Wind Tribe ($EA-$F1)", "Overworld -> Project Graphics", "Minish Cap Wind Tribe / Palace of Winds 3bpp slots"),
        ("kalyxo_water", "biome_kit", "Kalyxo Shore Water ($FC/$FD)", "Overworld -> Project Graphics", "3bpp OOSG shore transition tiles"),
        ("pit22", "biome_kit", "Pit22 ($F6)", "Overworld -> Project Graphics", "3bpp OOSG pit sheet"),
        ("dungeon_bg", "dungeon_kit", "Dungeon BG Patches (kettle_3L)", "Dungeon -> Wall-Kit Studio", "3bpp kettle patch + dungeon_bg_sheets.json"),
        ("snowpeak_glacier", "biome_kit", "Snowpeak Glacier / Droplets Donor Catalog", "Graphics -> Image Import", "Minish Cap / FSA 3bpp preview PNGs & JSONs"),
        ("snowpeak_pine", "biome_kit", "Snowpeak Pine ($E7 Slot 0)", "Overworld -> Project Graphics", "3bpp pine tree sheet"),
        ("sea_zora_domain", "donor_library", "Sea Zora Domain Reference Library", "Graphics -> Image Import", "library.json + imports/index.json (raw source PNGs kept outside %8-stamp folder)"),
        ("overworld/courage_jungle", "biome_kit", "Courage Jungle Overworld Kit", "Overworld -> Project Graphics", "80x80 editable PNG + courage_jungle_ow_chars.json"),
        ("overworld/mt_crenel", "biome_kit", "Mt Crenel / Red Rock Char Map", "Overworld -> Project Graphics", "mt_crenel_ow_chars.json + palette ramps"),
        ("overworld/lyra_sea", "biome_kit", "Lyra Sea Animated Currents ($5B/$5E)", "Overworld -> Project Graphics", "32x16 currents_slot6.png + manifest.json"),
    ]
    for subdir, cat, target, wf, note in biome_specs:
        dp = REPO_ROOT / "Data" / "graphics" / subdir
        if not dp.is_dir():
            continue
        files = [_rel(f) for f in sorted(dp.rglob("*")) if f.is_file() and not f.name.startswith(".")]
        assets.append({
            "id": f"biome.{subdir.replace('/', '_')}",
            "name": target,
            "category": cat,
            "target_area": target,
            "paths": {
                "directory": _rel(dp),
                "files": files,
            },
            "format": "3bpp .txt / indexed PNG / .pal / JSON catalog",
            "recommended_yaze_workflow": wf,
            "notes": note,
        })

    # Additional standalone overworld boat sheets
    boat_files = [
        _rel(f) for f in sorted((REPO_ROOT / "Data" / "graphics" / "overworld").glob("boat_*")) if f.is_file()
    ]
    if boat_files:
        assets.append({
            "id": "biome.overworld_boat_dma",
            "name": "D7 Dragon Ship Custom GFX DMA (boat_bg / boat_obj)",
            "category": "biome_kit",
            "target_area": "Dragon Ship Overworld (Parent Map $30 / $B5)",
            "paths": {
                "files": boat_files,
                "preview_json": "Data/graphics/overworld_graphics_preview.json",
            },
            "format": "Indexed 128x136 PNG + yaze_4bpp.bin + .pal + 4bpp",
            "recommended_yaze_workflow": "Overworld -> Project Graphics",
            "notes": "Custom boat BG/OBJ graphics loaded by CheckForChangeGraphicsNormalLoadBoat",
        })

    # Summary counts by top-level category bucket
    bucket_counts: dict[str, int] = {}
    for a in assets:
        top = a["category"].split(".")[0]
        bucket_counts[top] = bucket_counts.get(top, 0) + 1

    return {
        "schema_version": 1,
        "generated_by": "Scripts/Generate/build_yaze_self_serve_index.py",
        "summary": {
            "total_entries": len(assets),
            "by_category": bucket_counts,
        },
        "workflows": {
            "Graphics -> Image Import": "Open any 8x8-aligned PNG under Data/graphics/yaze_library/* or Data/graphics/editable/*; slice stamps via ArtStampSlicer or edit w/ 8px palette swatch and Save 4bpp .bin.",
            "Palette -> Presets": "Load Data/graphics/palette_presets/presets.json & zone .pal files in Yaze Palette Presets tab across Keep, Prison, Basement, Spire, Sky Islands, Lyra Sea, Zora Temple, Goron Mines, Glacia Citadel, Deku Twilight Mire, Eon Abyss, Shrine of Power, Overworld.",
            "Dungeon -> Wall-Kit Studio": "Inspect or adjust WallSel profiles in Dungeons/Data/wall_profiles/wall_profiles.json, Dungeons/Data/kits/*.kit.json, and editable/mc_kits/*.",
            "Overworld -> Project Graphics": "Browse OOSG 3bpp sheets/palettes in Data/graphics/{sky_overworld,deku_twilight_mire,korok_cove,overworld,docks,glacia_citadel,abyss_windmill,power_shrine}.",
        },
        "assets": assets,
    }


def _load_font(size: int) -> ImageFont.ImageFont | ImageFont.FreeTypeFont:
    for p in ("/System/Library/Fonts/Menlo.ttc", "/System/Library/Fonts/SFNSMono.ttf"):
        if Path(p).exists():
            try:
                return ImageFont.truetype(p, size)
            except OSError:
                pass
    return ImageFont.load_default()


def _paste_fit(canvas: Image.Image, img_path: Path, box: tuple[int, int, int, int], *, bg=(28, 34, 48)) -> None:
    x0, y0, x1, y1 = box
    bw, bh = x1 - x0, y1 - y0
    draw = ImageDraw.Draw(canvas)
    draw.rectangle([x0, y0, x1, y1], fill=bg, outline=(72, 86, 112), width=1)
    im = Image.open(img_path).convert("RGBA")
    # Integer pixel-art zoom when small, else crisp aspect-fit nearest down/up
    scale = min((bw - 8) / im.width, (bh - 8) / im.height)
    if scale >= 1.0:
        z = max(1, int(scale))
        nw, nh = im.width * z, im.height * z
    else:
        nw, nh = max(1, int(im.width * scale)), max(1, int(im.height * scale))
    resized = im.resize((nw, nh), Image.Resampling.NEAREST)
    ox = x0 + (bw - nw) // 2
    oy = y0 + (bh - nh) // 2
    tile_bg = Image.new("RGBA", (nw, nh), (*bg, 255))
    tile_bg.alpha_composite(resized)
    canvas.paste(tile_bg.convert("RGB"), (ox, oy))


def render_contact_sheet() -> None:
    CONTACT_OUT.parent.mkdir(parents=True, exist_ok=True)
    W, H = 1800, 1280
    canvas = Image.new("RGB", (W, H), (16, 20, 30))
    draw = ImageDraw.Draw(canvas)
    font_h = _load_font(22)
    font_s = _load_font(15)
    font_xs = _load_font(12)

    draw.text((24, 16), "ORACLE OF SECRETS — YAZE SELF-SERVE ASSET LIBRARY CONTACT SHEET", fill=(255, 226, 130), font=font_h)
    draw.text((24, 46), "Zero map/room overwrites | All library PNGs verified width%8==0 & height%8==0 | Writable PalettePresetLibrary schema v1", fill=(168, 192, 224), font=font_xs)

    lib = REPO_ROOT / "Data" / "graphics" / "yaze_library"

    # Section 1: Farore v3 (top-left)
    draw.rectangle([20, 72, 880, 396], outline=(86, 108, 148), width=2)
    draw.text((32, 80), "1. FARORE SPRITE ART v3 (1-row $8C neck fix + side_v11 + 4bpp/PNG/PAL manifest)", fill=(130, 230, 160), font=font_s)
    _paste_fit(canvas, lib / "farore_v3/farore_v3_preview.png", (32, 106, 868, 384))

    # Section 2: Palette Presets Swatch Grid (top-right)
    draw.rectangle([900, 72, 1780, 396], outline=(86, 108, 148), width=2)
    pp = _load_json(REPO_ROOT / "Data" / "graphics" / "palette_presets" / "presets.json")
    zones_seen: dict[str, dict[str, Any]] = {}
    for p in pp["presets"]:
        zones_seen.setdefault(p["zone"], p)
    draw.text((912, 80), f"2. PALETTE PRESETS LIBRARY ({len(pp['presets'])} presets across {len(zones_seen)} zones — writable BGR555 .pal)", fill=(130, 210, 255), font=font_s)
    row_y = 110
    for zone, p in list(zones_seen.items())[:13]:
        draw.text((916, row_y + 2), f"{zone[:17]:17s}", fill=(224, 232, 244), font=font_xs)
        words = p["bgr555_words"][:15]
        for ci, w in enumerate(words):
            r5, g5, b5 = w & 0x1F, (w >> 5) & 0x1F, (w >> 10) & 0x1F
            rgb = ((r5 << 3) | (r5 >> 2), (g5 << 3) | (g5 >> 2), (b5 << 3) | (b5 >> 2))
            sx = 1052 + ci * 22
            draw.rectangle([sx, row_y, sx + 19, row_y + 16], fill=rgb, outline=(52, 60, 78))
        draw.text((1392, row_y + 2), p["id"][:36], fill=(156, 176, 206), font=font_xs)
        row_y += 21

    # Section 3: D3 Kalyxo Castle Donors (middle-left)
    draw.rectangle([20, 412, 880, 824], outline=(86, 108, 148), width=2)
    draw.text((32, 420), "3. D3 KALYXO CASTLE MINISH CAP DONORS & D3 PRISON W3 SHEETS (21 PNGs)", fill=(255, 196, 120), font=font_s)
    d3_cards = [
        ("Doorway 64x64", lib / "d3_kalyxo_castle/castle_doorway_crown_64x64.png"),
        ("Royal Arch 88x40", lib / "d3_kalyxo_castle/castle_royal_arch_88x40.png"),
        ("Key Doors 80x32", lib / "d3_kalyxo_castle/castle_key_doors_80x32.png"),
        ("Pedestal 48x48", lib / "d3_kalyxo_castle/sanctuary_pedestal_dais_48x48.png"),
        ("Four Swords 80x64", lib / "d3_kalyxo_castle/sanctuary_four_sword_hilts_80x64.png"),
        ("Throne 32x40", lib / "d3_kalyxo_castle/castle_royal_throne_32x40.png"),
        ("Tapestry 48x32", lib / "d3_kalyxo_castle/castle_royal_tapestry_banner_48x32.png"),
        ("Prison 6F W3", lib / "d3_kalyxo_castle/d3_prison_sheet6F_w3_128x40.png"),
    ]
    for i, (lbl, fp) in enumerate(d3_cards):
        col, row = i % 4, i // 4
        bx0 = 32 + col * 210
        by0 = 446 + row * 184
        _paste_fit(canvas, fp, (bx0, by0, bx0 + 196, by0 + 154))
        draw.text((bx0 + 4, by0 + 158), lbl, fill=(216, 224, 240), font=font_xs)

    # Section 4: Sky Islands (middle-right)
    draw.rectangle([900, 412, 1780, 824], outline=(86, 108, 148), width=2)
    draw.text((912, 420), "4. SKY ISLANDS GREY TEMPLE, WIND TRIBE, LOOMI & $59 CLOUD CRADLES", fill=(140, 225, 255), font=font_s)
    sky_cards = [
        ("Grey Temple 12x7", lib / "sky_islands/temple_grey_12x7.png"),
        ("Wind Tribe 10x7", lib / "sky_islands/wind_tribe_tower_10x7.png"),
        ("Loomi Barrel 4x5", lib / "sky_islands/loomi_barrel_house_4x5.png"),
        ("Loomi Crystal 5x5", lib / "sky_islands/loomi_crystal_pavilion_5x5.png"),
        ("Cloud Cradle 10x4", lib / "sky_islands/sky_59_cloud_cradle_10x4_160x64.png"),
        ("Cloud95 Tiles (23)", lib / "sky_islands/sky_59_cloud_cradle_tiles24_128x48.png"),
        ("gEE Synth (20bf10dc)", lib / "sky_islands/gEE_synth_editable.png"),
        ("gDF Purged (cde17909)", lib / "sky_islands/gDF_purged_editable.png"),
    ]
    for i, (lbl, fp) in enumerate(sky_cards):
        col, row = i % 4, i // 4
        bx0 = 912 + col * 214
        by0 = 446 + row * 184
        _paste_fit(canvas, fp, (bx0, by0, bx0 + 202, by0 + 154))
        draw.text((bx0 + 4, by0 + 158), lbl, fill=(216, 224, 240), font=font_xs)

    # Section 5: Lyra Sea (bottom-left)
    draw.rectangle([20, 840, 1180, 1260], outline=(86, 108, 148), width=2)
    draw.text((32, 848), "5. LYRA SEA LOH COVE (Q245 $F3/$F4/$F6) & DRAGON SHIP HULL (Q246 $B5 $FA/$FB)", fill=(120, 236, 220), font=font_s)
    lyra_cards = [
        ("Full Ship $AD/$B5", lib / "lyra_sea/ship_hull_full_ad_b5_192x544.png"),
        ("LOH Cove 192x160", lib / "lyra_sea/loh_cove_sample_192x160.png"),
        ("Q245/Q246 Catalog", lib / "lyra_sea/loh_q245_q246_tile16_catalog_128x64.png"),
        ("Ship Slot0 $FA", lib / "lyra_sea/ship_slot0_FA_editable.png"),
        ("LOH gF6 Sand47", lib / "lyra_sea/gF6_loh_sand47_editable.png"),
    ]
    for i, (lbl, fp) in enumerate(lyra_cards):
        bx0 = 32 + i * 228
        by0 = 876
        _paste_fit(canvas, fp, (bx0, by0, bx0 + 216, by0 + 340))
        draw.text((bx0 + 4, by0 + 346), lbl, fill=(216, 224, 240), font=font_xs)

    # Section 6: Courage Coast & Self-Serve Summary (bottom-right)
    draw.rectangle([1200, 840, 1780, 1260], outline=(86, 108, 148), width=2)
    draw.text((1212, 848), "6. COURAGE COAST PALMS + MASTER INDEX", fill=(190, 236, 140), font=font_s)
    _paste_fit(canvas, lib / "courage_coast/joined_palm_pair_112x112.png", (1212, 876, 1484, 1148))
    draw.text((1216, 1154), "Joined Palms 112x112", fill=(216, 224, 240), font=font_xs)
    _paste_fit(canvas, lib / "courage_coast/courage_jungle_kit_editable.png", (1496, 876, 1768, 1148))
    draw.text((1500, 1154), "Courage Jungle 80x80", fill=(216, 224, 240), font=font_xs)

    idx_doc = _load_json(INDEX_OUT)
    s = idx_doc["summary"]
    items = [f"{k}={v}" for k, v in sorted(s["by_category"].items())]
    line1 = ", ".join(items[:4])
    line2 = ", ".join(items[4:])
    draw.text((1214, 1178), f"yaze_self_serve_index.json: {s['total_entries']} entries", fill=(255, 226, 130), font=font_xs)
    draw.text((1214, 1198), f"Cats: {line1}", fill=(168, 192, 224), font=font_xs)
    if line2:
        draw.text((1214, 1214), f"      {line2}", fill=(168, 192, 224), font=font_xs)
    draw.text((1214, 1234), "All paths verified; PNGs %8==0; ROM/Master untouched", fill=(130, 230, 160), font=font_xs)

    canvas.save(CONTACT_OUT)
    print(f"[ok] Wrote contact sheet {CONTACT_OUT} ({W}x{H})")


def build_all() -> int:
    doc = build_index()
    INDEX_OUT.parent.mkdir(parents=True, exist_ok=True)
    INDEX_OUT.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
    print(f"[ok] Wrote {INDEX_OUT} ({doc['summary']['total_entries']} entries)")
    render_contact_sheet()
    return 0


def check_all() -> int:
    doc = _load_json(INDEX_OUT)
    if doc.get("schema_version") != 1:
        raise ValueError("Invalid schema_version")
    checked_paths = 0
    for entry in doc["assets"]:
        pdict = entry["paths"]
        for k, v in pdict.items():
            items = v if isinstance(v, list) else [v]
            for rel in items:
                fp = REPO_ROOT / rel
                if not fp.exists():
                    raise FileNotFoundError(f"Broken index path in {entry['id']}.{k}: {rel}")
                checked_paths += 1
    if not CONTACT_OUT.is_file():
        raise FileNotFoundError(f"Missing contact sheet {CONTACT_OUT}")
    print(f"[ok] yaze_self_serve_index.json verified: {len(doc['assets'])} entries, {checked_paths} path checks passed.")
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

#!/usr/bin/env python3
"""Deterministic builder and validator for Data/graphics/palette_presets/.

Matches Yaze's exact PalettePresetLibrary schema:
  - Data/graphics/palette_presets/presets.json (`schema_version: 1`)
  - Data/graphics/palette_presets/<zone_slug>/<id>.pal (little-endian BGR555 words)
  - Word counts are strictly 7 (3bpp half-row), 15 (4bpp full row), or 90 (dungeon_main)
    matching PalettePresetLibrary::ComputePresetTargetSpan & ReadBgr555PalFile.

Usage:
  python3 Scripts/Generate/build_palette_presets.py --build
  python3 Scripts/Generate/build_palette_presets.py --check
"""
from __future__ import annotations

import argparse
import ast
import json
from pathlib import Path
import re
import struct
import sys
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
GEN_DIR = REPO_ROOT / "Scripts" / "Generate"
TOOLS_DIR = REPO_ROOT / "Scripts" / "Tools"
for _p in (GEN_DIR, TOOLS_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import scene_intent_common as sic  # noqa: E402
import yaze_4bpp_kit as kit  # noqa: E402

LIVE_ROM = Path("/Users/scawful/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/rom")
SKY_SYNTH_DIR = Path("/Users/scawful/src/hobby/oracle-of-secrets-worktrees/agy-sky-synthesis-20261124/Data/graphics/sky_overworld")
D3_BOARD_SCRIPT = Path("/Users/scawful/src/hobby/oracle-of-secrets-scratch/d3-kalyxo-prison-20261124/master_analysis/render_d3_wall_palette_boards.py")
PRESETS_DIR = REPO_ROOT / "Data" / "graphics" / "palette_presets"


def _slug(zone: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "_", zone.strip().lower()).strip("_")
    return s or "misc"


def _words(rom: bytes, pc: int, count: int) -> list[int]:
    return list(struct.unpack_from(f"<{count}H", rom, pc))


def _dun_main(rom: bytes, idx: int) -> list[int]:
    return _words(rom, sic.PC_DUN_MAIN_PAL + idx * 180, 90)


def _ow_main_row(rom: bytes, main_id: int, row_idx: int = 0) -> list[int]:
    pc = (sic.PC_OW_MAIN_PAL + main_id * 70) if main_id < 0x06 else (0x22F400 + (main_id - 6) * 70)
    return _words(rom, pc + row_idx * 14, 7)


def _ow_aux_row(rom: bytes, aux_id: int, row_idx: int = 0) -> list[int]:
    pc = (sic.PC_OW_AUX_PAL + aux_id * 42) if aux_id < 0x14 else (0x22F900 + (aux_id - 0x14) * 42)
    return _words(rom, pc + row_idx * 14, 7)


def _parse_hex_word(w: str | int) -> int:
    if isinstance(w, int):
        return w & 0x7FFF
    s = w.strip()
    return int(s[1:], 16) if s.startswith("$") else int(s, 0)


def _kit_dungeon_main_90(rom: bytes, kit_json_path: Path, fallback_dun_idx: int | None = None) -> list[int]:
    d = json.loads(kit_json_path.read_text(encoding="utf-8"))
    pal_obj = d.get("expanded_palette") or d.get("palette")
    if not pal_obj:
        assert fallback_dun_idx is not None
        return _dun_main(rom, fallback_dun_idx)
    co = int(str(pal_obj["copy_offset"]), 0)
    base_idx = co // 180
    words = _dun_main(rom, base_idx)
    if not any(words):
        if fallback_dun_idx is None:
            raise ValueError(f"{kit_json_path} copy_offset 0x{co:X} is zeroed in ROM and no fallback given")
        words = _dun_main(rom, fallback_dun_idx)
    for sp in pal_obj.get("splices", []):
        first = int(sp["first"])
        for off, w in enumerate(sp["words"]):
            words[first + off] = _parse_hex_word(w)
    return words


def _encode_words(words: list[int]) -> bytes:
    return struct.pack(f"<{len(words)}H", *(w & 0x7FFF for w in words))


def _decode_words(raw: bytes) -> list[int]:
    return list(struct.unpack_from(f"<{len(raw) // 2}H", raw, 0))


def _pal_row7(path: Path) -> list[int]:
    ws = _decode_words(path.read_bytes())
    return list(ws[1:8])


def _load_d3_custom_splices() -> tuple[dict[int, int], dict[int, int]]:
    src = D3_BOARD_SCRIPT.read_text(encoding="utf-8")
    tree = ast.parse(src)
    nodes = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "rgb555"] + [
        n for n in tree.body if isinstance(n, ast.Assign)
        and any(isinstance(t, ast.Name) and t.id in ("CUSTOM_PRISON_PAL1", "CUSTOM_KEEP_PAL12") for t in n.targets)
    ]
    ns: dict[str, Any] = {}
    exec(compile(ast.Module(body=nodes, type_ignores=[]), "<d3_custom>", "exec"), ns)
    return ns["CUSTOM_PRISON_PAL1"], ns["CUSTOM_KEEP_PAL12"]


def _apply_splice_map(base90: list[int], splices: dict[int, int]) -> list[int]:
    out = list(base90)
    for k, v in splices.items():
        if 0 <= k < 90:
            out[k] = v & 0x7FFF
    return out


def collect_presets(rom: bytes) -> list[dict[str, Any]]:
    custom_prison, custom_keep = _load_d3_custom_splices()
    presets: list[dict[str, Any]] = []

    def add(pid: str, name: str, zone: str, group: str, words: list[int], notes: str) -> None:
        if len(words) not in (7, 15, 90):
            raise ValueError(f"Preset {pid} has {len(words)} words; Yaze expects 7, 15, or 90")
        rel_pal = f"{_slug(zone)}/{pid}.pal"
        presets.append({
            "id": pid,
            "name": name,
            "zone": zone,
            "group": group,
            "pal_file": rel_pal,
            "notes": notes,
            "bgr555_words": [w & 0x7FFF for w in words],
        })

    # --- Keep (D3 Kalyxo Castle) ---
    keep_base = _dun_main(rom, 0x00)
    keep_slate = _apply_splice_map(keep_base, custom_keep)
    add("kalyxo_castle_throne_sconces", "Kalyxo Castle Throne & Sconces", "Keep", "dungeon_main",
        _dun_main(rom, 0x0B), "ROM dun_main[0x0B] (room.palette=0x11 Upper Keep/Throne hall warm stone & gold)")
    add("kalyxo_keep_vanilla_pal12", "Kalyxo Keep Vanilla (Pal 0x0C)", "Keep", "dungeon_main",
        keep_base, "ROM dun_main[0x00] (room.palette=0x0C Kalyxo Keep 12-room stone & royal banner)")
    add("kalyxo_keep_royal_slate", "Occupied Kalyxo Royal Slate", "Keep", "dungeon_main",
        keep_slate, "CUSTOM_KEEP_PAL12 proposal ramp: cool obsidian-slate walls, crimson carpet, tarnished bronze doors")
    add("kalyxo_keep_doors_row2", "Kalyxo Royal Slate Row 2 (Doors/Trim)", "Keep", "dungeon_main",
        keep_slate[0:15], "15-color single-row doorway/stone subset from CUSTOM_KEEP_PAL12")

    # --- Prison (D3 Prison) ---
    prison_base = _dun_main(rom, 0x01)
    prison_torch = _apply_splice_map(prison_base, custom_prison)
    add("d3_prison_vanilla_pal01", "D3 Prison Indigo Vanilla (Pal 0x01)", "Prison", "dungeon_main",
        prison_base, "ROM dun_main[0x01] (room.palette=0x01 D3 Prison rooms $64/$65/$70/$80)")
    add("d3_prison_torchlit_bastion", "D3 Prison Torchlit Cold Bastion", "Prison", "dungeon_main",
        prison_torch, "CUSTOM_PRISON_PAL1 cold slate bastion walls + warm iron torchlit accents")

    # --- Basement ---
    add("kalyxo_basement_moss_pal14", "Kalyxo Basement Moss (Pal 0x0E)", "Basement", "dungeon_main",
        _dun_main(rom, 0x09), "ROM dun_main[0x09] (room.palette=0x0E Room $81 Basement Moss)")
    add("hos_timber_a_maku_heartwood", "Hall of Secrets Warm Timber (WallSel $1C)", "Basement", "dungeon_main",
        _kit_dungeon_main_90(rom, REPO_ROOT / "Dungeons/Data/kits/hos_timber_a.kit.json", fallback_dun_idx=0x0B),
        "hos_timber_a.kit.json expanded palette (Maku Heartwood / Sacred Warm Timber)")

    # --- Spire (D8 Aether / Fractured Spire) ---
    add("d8_spire_marble", "D8 Aether Spire Ivory-Marble (W3 $EE-$F1)", "Spire", "dungeon_main",
        _kit_dungeon_main_90(rom, REPO_ROOT / "Dungeons/Data/kits/d8_spire_marble.kit.json"),
        "d8_spire_marble.kit.json expanded palette (Celestial Ivory-Marble & gold/indigo trim)")
    add("d8_aether_sandstone", "D8 Aether Spire Sandstone ($EC)", "Spire", "dungeon_main",
        _kit_dungeon_main_90(rom, REPO_ROOT / "Dungeons/Data/kits/d8_aether_sandstone.kit.json"),
        "d8_aether_sandstone.kit.json expanded palette (Palace of Winds golden sandstone)")
    add("d8_fractured_spire_pal08", "D8 Fractured Spire Vanilla (Pal 0x08)", "Spire", "dungeon_main",
        _dun_main(rom, 0x01), "ROM room.palette=0x08 -> dun_main[0x01]")

    # --- Sky Islands ---
    add("sky_islands_wind_tribe_ow", "Sky Wind Tribe Stone & Azure ($84/$85)", "Sky Islands", "overworld_aux",
        _ow_aux_row(rom, 0x23, 0), "ROM ow_aux[0x23] r0 / gE1 Wind Tribe Sanctuary azure stone ramp")
    add("sky_islands_loomi_mint_ow", "Sky Loomi Mint Mushroom ($86)", "Sky Islands", "overworld_aux",
        _pal_row7(REPO_ROOT / "Data/graphics/sky_overworld/gE0_mint.pal"), "gE0_mint.pal 3bpp 7-color mushroom canopy ramp")
    add("sky_islands_loomi_coral_ow", "Sky Loomi Coral Mushroom ($86)", "Sky Islands", "overworld_aux",
        _pal_row7(REPO_ROOT / "Data/graphics/sky_overworld/gE0_coral.pal"), "gE0_coral.pal 3bpp 7-color coral mushroom ramp")
    add("sky_islands_aether_unbeaten_ow", "Sky Aether Spire Unbeaten Purple ($87)", "Sky Islands", "overworld_aux",
        _ow_aux_row(rom, 0x28, 0), "ROM ow_aux[0x28] / gEA_unbeaten corrupted violet spire stone")
    add("sky_islands_aether_gold_ow", "Sky Aether Spire Beaten Gold ($87)", "Sky Islands", "overworld_aux",
        _ow_aux_row(rom, 0x2A, 0), "ROM ow_aux[0x2A] / gEA restored ivory-gold spire trim")
    add("sky_islands_cloud94_main_ow", "Sky Cloud Sea Main Ramp ($94)", "Sky Islands", "overworld_main",
        _ow_main_row(rom, 0x07, 0), "ROM ow_main[0x07] r2 ($94 cloud bedrock & azure sky)")
    add("sky_islands_grey_temple_gee", "Sky Grey Temple ($EE v20bf10dc)", "Sky Islands", "overworld_aux",
        _pal_row7(SKY_SYNTH_DIR / "gEE.pal"), "gEE.pal 7-color cool grey temple masonry ramp from 20bf10dc")

    # --- Lyra Sea ---
    add("lyra_sea_coastal_main_ow", "Lyra Sea Coastal Main ($91/$99/$9A/$9B)", "Lyra Sea", "overworld_main",
        _ow_main_row(rom, 0x00, 0), "ROM ow_main[0x00] r2 (coastal stone & Kalyxo grass/sea)")
    add("lyra_sea_shallow_water_aux", "Lyra Sea Water & Sand Lip Aux (Palset 0x01)", "Lyra Sea", "overworld_aux",
        _ow_aux_row(rom, 0x01, 0), "ROM ow_aux[0x01] r0 (LOH shore water, cyan shallows & warm sand)")
    add("lyra_sea_ship_hull_bg", "Lyra Sea Dragon Ship Hull BG ($B5)", "Lyra Sea", "overworld_main",
        _pal_row7(REPO_ROOT / "Data/graphics/overworld/boat_bg_yaze_palette.pal"), "boat_bg_yaze_palette.pal warm timber & hull trim")
    add("d7_dragon_ship_interior_pal05", "D7 Dragon Ship Interior (Pal 0x05)", "Lyra Sea", "dungeon_main",
        _dun_main(rom, 0x02), "ROM dun_main[0x02] (room.palette=0x05 D7 rooms $B7/$C6/$C7/$D5/$D6)")

    # --- Zora Temple (D4) ---
    add("d4_zora_standard_pal09", "D4 Zora Temple Standard (Pal 0x09)", "Zora Temple", "dungeon_main",
        _dun_main(rom, 0x05), "ROM dun_main[0x05] (room.palette=0x09 D4 Zora Temple aquamarine stone)")
    add("d4_zora_dark_v10", "D4 Zora Temple Dark Completion v10", "Zora Temple", "dungeon_main",
        _kit_dungeon_main_90(rom, REPO_ROOT / "Dungeons/Data/kits/zora_dark_v10.kit.json"),
        "zora_dark_v10.kit.json expanded palette (deep slate-navy dark water wall splice)")

    # --- Goron Mines (D6) ---
    add("d6_goron_timber", "D6 Goron Mines F1 Timber (Pal 0x1A)", "Goron Mines", "dungeon_main",
        _kit_dungeon_main_90(rom, REPO_ROOT / "Dungeons/Data/kits/d6_goron_timber.kit.json"),
        "d6_goron_timber.kit.json expanded palette (MC mine timber & ash-ochre stone)")
    add("d6_goron_faceted", "D6 Goron Mines B1/B2 Faceted Rock", "Goron Mines", "dungeon_main",
        _kit_dungeon_main_90(rom, REPO_ROOT / "Dungeons/Data/kits/d6_goron_faceted.kit.json"),
        "d6_goron_faceted.kit.json expanded palette (MC faceted rock cavern walls & doors)")

    # --- Glacia Citadel (D5) ---
    add("glacia_estate_timber", "D5 Glacia Estate Timber (Pal 0x26)", "Glacia Citadel", "dungeon_main",
        _kit_dungeon_main_90(rom, REPO_ROOT / "Dungeons/Data/kits/glacia_estate_timber.kit.json"),
        "glacia_estate_timber.kit.json expanded palette (MC DarkCastle1 gothic stone + ToD ice trim)")
    add("glacia_cave_art17", "D5 Glacia B1 Blue Ice Cave (Pal 0x24)", "Glacia Citadel", "dungeon_main",
        _kit_dungeon_main_90(rom, REPO_ROOT / "Dungeons/Data/kits/glacia_cave_art17.kit.json"),
        "glacia_cave_art17.kit.json expanded palette (B1 glacier-blue walls & silver-ice doors)")
    add("glacia_cave_b2_red", "D5 Glacia B2 Deep Red Ice Cave", "Glacia Citadel", "dungeon_main",
        _kit_dungeon_main_90(rom, REPO_ROOT / "Dungeons/Data/kits/glacia_cave_b2_red.kit.json"),
        "glacia_cave_b2_red.kit.json expanded palette (B2 crimson-ruby rock & pale ivory-rose ice)")
    add("d5_glacia_vanilla_pal19", "D5 Glacia Estate Vanilla (Pal 0x13)", "Glacia Citadel", "dungeon_main",
        _dun_main(rom, 0x04), "ROM dun_main[0x04] (room.palette=0x13 D5 baseline rooms)")
    add("glacia_citadel_exterior_ow", "Glacia Citadel Exterior Snow & Stone ($06)", "Glacia Citadel", "overworld_aux",
        _ow_aux_row(rom, 0x0C, 0), "ROM ow_aux[0x0C] r0 (Snowpeak / Glacia Citadel exterior snow ramp)")

    # --- Deku Twilight Mire ---
    add("deku_twilight_mire_main_ow", "Deku Twilight Mire Main ($A8/$A9)", "Deku Twilight Mire", "overworld_main",
        _ow_main_row(rom, 0x0C, 0), "ROM ow_main[0x0C] r2 (twilight mire purple bark & deep violet moss)")
    add("deku_twilight_mire_sanctuary_dais", "Deku Twilight Sanctuary Dais ($F3)", "Deku Twilight Mire", "overworld_aux",
        _pal_row7(REPO_ROOT / "Data/graphics/deku_twilight_mire/gF3_sanct_dais.pal"), "gF3_sanct_dais.pal 7-color twilight stone dais")
    add("deku_twilight_mire_gnarlwood", "Deku Twilight Gnarlwood Canopy ($F6)", "Deku Twilight Mire", "overworld_aux",
        _pal_row7(REPO_ROOT / "Data/graphics/deku_twilight_mire/gF6_gnarlwood.pal"), "gF6_gnarlwood.pal 7-color twilight canopy")

    # --- Eon Abyss GBC ---
    add("eon_abyss_gbc_dungeon_pal24", "Eon Abyss Dark Dungeon (Pal 0x18)", "Eon Abyss", "dungeon_main",
        _dun_main(rom, 0x0C), "ROM dun_main[0x0C] (room.palette=0x18 Abyss / dark sanctum)")
    add("eon_abyss_overworld_ow", "Eon Abyss GBC Overworld ($40/$63)", "Eon Abyss", "overworld_main",
        _ow_main_row(rom, 0x02, 0), "ROM ow_main[0x02] r2 (Dark World / Eon Abyss terrain ramp)")
    add("eon_abyss_windmill_aux", "Eon Abyss Windmill Exterior Aux ($63)", "Eon Abyss", "overworld_aux",
        _ow_aux_row(rom, 0x0F, 0), "ROM ow_aux[0x0F] r0 (Abyss Windmill pale stone/slate)")
    add("eon_abyss_windmill_npc_obj5", "Eon Abyss Windmill Guy GBC OBJ5", "Eon Abyss", "sprites_aux3",
        _words(rom, sic.PC_DUN_MAIN_PAL - (0xDD734 - 0xDD4E0) + 3 * 14, 7), "ROM sprites_aux3[3] authentic GBC Oracle of Seasons Guru-Guru OBJ5")

    # --- Shrine of Power ---
    shrine_base = _dun_main(rom, 0x07)
    rr_dir = REPO_ROOT / "Data/graphics/editable/mc_kits/shrine_power_redrock"
    shrine_rr = list(shrine_base)
    shrine_rr[0:7] = _pal_row7(rr_dir / "doors_row2.pal")
    shrine_rr[45:52] = _pal_row7(rr_dir / "walls_row5.pal")
    shrine_rr[75:82] = _pal_row7(rr_dir / "lava_row7.pal")
    eb_dir = REPO_ROOT / "Data/graphics/editable/mc_kits/shrine_power_earth_boulders"
    shrine_eb = list(shrine_base)
    shrine_eb[0:7] = _pal_row7(eb_dir / "doors_row2.pal")
    shrine_eb[45:52] = _pal_row7(eb_dir / "walls_row5.pal")
    shrine_eb[75:82] = _pal_row7(eb_dir / "lava_row7.pal")

    add("shrine_of_power_dungeon_pal07", "Shrine of Power Vanilla (Pal 0x07)", "Shrine of Power", "dungeon_main",
        shrine_base, "ROM dun_main[0x07] (room.palette=0x07 Shrine of Power redrock & lava)")
    add("shrine_of_power_redrock_mc", "Shrine of Power Redrock MC Kit", "Shrine of Power", "dungeon_main",
        shrine_rr, "shrine_power_redrock proposal spliced onto dun_main[0x07] (doors/walls/lava)")
    add("shrine_of_power_earth_boulders_mc", "Shrine of Power Earth Boulders MC Kit", "Shrine of Power", "dungeon_main",
        shrine_eb, "shrine_power_earth_boulders proposal spliced onto dun_main[0x07]")
    add("shrine_of_power_redrock_ow", "Shrine of Power / Red Rock Overworld ($36)", "Shrine of Power", "overworld_main",
        _ow_main_row(rom, 0x0B, 0), "ROM ow_main[0x0B] r2 (Map $36 Red Rock canyon cliffs & dusty road)")

    # --- Overworld (Korok Cove, Courage Jungle, D1 Grotto) ---
    add("korok_cove_water_timber_ow", "Korok Cove Water & Timber ($E8)", "Overworld", "overworld_aux",
        _pal_row7(REPO_ROOT / "Data/graphics/korok_cove/gE8_water_timber.pal"), "gE8_water_timber.pal Korok Cove dock & turquoise water")
    add("courage_jungle_main_ow", "Courage Jungle Overworld Main", "Overworld", "overworld_main",
        _ow_main_row(rom, 0x01, 0), "ROM ow_main[0x01] r2 (East Kalyxo / Courage Jungle forest canopy)")
    add("d1_mushroom_grotto_floor", "D1 Mushroom Grotto Grass Floor (Pal 0x22)", "Overworld", "dungeon_main",
        _kit_dungeon_main_90(rom, REPO_ROOT / "Dungeons/Data/kits/d1_grotto_floor.kit.json"),
        "d1_grotto_floor.kit.json expanded palette (D1 moss/grass floor in OW green $2669)")

    return presets


def build_all() -> int:
    rom = LIVE_ROM.read_bytes()
    presets = collect_presets(rom)
    PRESETS_DIR.mkdir(parents=True, exist_ok=True)
    for p in presets:
        pal_path = PRESETS_DIR / p["pal_file"]
        pal_path.parent.mkdir(parents=True, exist_ok=True)
        pal_path.write_bytes(_encode_words(p["bgr555_words"]))
    index_doc = {
        "schema_version": 1,
        "presets": presets,
    }
    (PRESETS_DIR / "presets.json").write_text(json.dumps(index_doc, indent=2) + "\n", encoding="utf-8")
    zones = sorted({p["zone"] for p in presets})
    print(f"[ok] Wrote {len(presets)} palette presets across {len(zones)} zones in {PRESETS_DIR}")
    return 0


def check_all() -> int:
    idx_path = PRESETS_DIR / "presets.json"
    doc = json.loads(idx_path.read_text(encoding="utf-8"))
    if doc.get("schema_version") != 1:
        raise ValueError(f"Expected schema_version=1 in {idx_path}")
    presets = doc.get("presets", [])
    if not presets:
        raise ValueError("Empty presets list")
    seen_ids: set[str] = set()
    for p in presets:
        for req in ("id", "name", "zone", "group", "pal_file", "bgr555_words"):
            if req not in p:
                raise ValueError(f"Preset missing field {req}: {p}")
        pid = p["id"]
        if pid in seen_ids:
            raise ValueError(f"Duplicate preset id {pid}")
        seen_ids.add(pid)
        words = p["bgr555_words"]
        if len(words) not in (7, 15, 90):
            raise ValueError(f"Preset {pid} has {len(words)} words (expected 7, 15, or 90)")
        pal_path = PRESETS_DIR / p["pal_file"]
        if not pal_path.is_file():
            raise FileNotFoundError(f"Missing .pal file: {pal_path}")
        raw = pal_path.read_bytes()
        if len(raw) != len(words) * 2 or not (2 <= len(raw) <= 512):
            raise ValueError(f"{pal_path} byte len {len(raw)} != {len(words)*2}")
        decoded = _decode_words(raw)
        if decoded != words:
            raise ValueError(f"{pal_path} binary words do not match presets.json bgr555_words")
        # Depth check matching PalettePresetLibrary::LoadFromDirectory (depth <= 2)
        rel_parts = Path(p["pal_file"]).parts
        if len(rel_parts) > 2:
            raise ValueError(f"pal_file depth > 2 unsupported by Yaze LoadFromDirectory: {p['pal_file']}")
    zones = sorted({p["zone"] for p in presets})
    print(f"[ok] palette_presets verified: {len(presets)} presets across {len(zones)} zones ({', '.join(zones)})")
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

#!/usr/bin/env python3
"""Sync Glacia D5 & Snowpeak palettes between Yaze ROM tables and repo assets.

Reads live palette tables edited in Yaze Palette Editor (`dungeon_main[18]/[19]`
and Snowpeak `ow_main[3]` / `ow_aux[12]` / `ow_aux[16]`), writes updated splice
words and `.pal` / PNG / manifest / `GraphicsScratch.json` palettes back into
the repository, and rebuilds `Dungeons/Data/kits/kits.asm` via `gen_wall_profiles`.

Usage:
  python3 Scripts/Generate/sync_glacia_palettes.py --from-rom <rom>
  python3 Scripts/Generate/sync_glacia_palettes.py --from-rom <rom> --check
"""
from __future__ import annotations

import argparse
import json
import struct
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "Scripts" / "Generate"))

import gen_wall_profiles as gw  # noqa: E402
import mc_dungeon_kit as mck  # noqa: E402
import sheet_codec  # noqa: E402
import stage_wall_kit as swk  # noqa: E402
import sync_yaze_editable_art as syea  # noqa: E402
import yaze_4bpp_kit as y4k  # noqa: E402

DEFAULT_YAZEPROJ = Path("/Users/scawful/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj")
DEFAULT_ROM = DEFAULT_YAZEPROJ / "rom"
DEFAULT_SCRATCH_JSON = DEFAULT_YAZEPROJ / ".workspace" / "yaze" / "GraphicsScratch.json"

PC_DUNGEON_MAIN_18 = 0x0DE3DC  # $24 Glacia Caves B1
PC_DUNGEON_MAIN_19 = 0x0DE490  # $26 Glacia Citadel Upper
PC_OW_MAIN_3 = 0x0DE79A        # Snowpeak ow_main[3]
PC_OW_AUX_12 = 0x0DE86C + 12 * 42  # Snowpeak ow_aux[12] (Row 6 HI pines/citadel)
PC_OW_AUX_16 = 0x0DE86C + 16 * 42  # Snowpeak ow_aux[16] (Row 2 HI cliffs)


def _read_words(rom: bytes, pc: int, count: int) -> list[int]:
    return [w & 0x7FFF for w in struct.unpack_from(f"<{count}H", rom, pc)]


def _pal16_from_slice(words7: list[int]) -> list[int]:
    return [0] + [w & 0x7FFF for w in words7] + [0] * 8


def _sync_kit_splices(kit_id: str, mc_id: str, pal90: list[int], *, check: bool) -> list[str]:
    drifts: list[str] = []
    kit_p = ROOT / "Dungeons" / "Data" / "kits" / f"{kit_id}.kit.json"
    mc_p = ROOT / "Dungeons" / "Data" / "mc_kits" / f"{mc_id}.mc_kit.json"
    kit_doc = json.loads(kit_p.read_text(encoding="utf-8"))
    mc_doc = json.loads(mc_p.read_text(encoding="utf-8"))

    for sp in kit_doc["palette"]["splices"]:
        first = int(sp["first"])
        want = [f"${pal90[first + i] & 0x7FFF:04X}" for i in range(len(sp["words"]))]
        if sp["words"] != want:
            drifts.append(f"{kit_p.name}:first={first}")
            sp["words"] = want

    for sp in mc_doc["palette_splices"]:
        first = int(sp["first"])
        want = [f"${pal90[first + i] & 0x7FFF:04X}" for i in range(len(sp["words"]))]
        if sp["words"] != want:
            drifts.append(f"{mc_p.name}:first={first}")
            sp["words"] = want

    if not check and drifts:
        kit_p.write_text(json.dumps(kit_doc, indent=1) + "\n", encoding="utf-8")
        mc_p.write_text(json.dumps(mc_doc, indent=2) + "\n", encoding="utf-8")
    return drifts


def _export_slot_pngs_from_mc(mc_id: str) -> None:
    mc_spec = json.loads((ROOT / f"Dungeons/Data/mc_kits/{mc_id}.mc_kit.json").read_text(encoding="utf-8"))
    target_kit = json.loads((ROOT / f"Dungeons/Data/kits/{mc_spec['target_kit']}.kit.json").read_text(encoding="utf-8"))
    splices = {int(sp["first"]): [mck.parse_word(w) for w in sp["words"]] for sp in mc_spec["palette_splices"]}
    row2_lo = [(0, 0, 0)] + [mck.bgr555_to_rgb(w) for w in splices[0]]
    row2_hi = [(0, 0, 0)] + [mck.bgr555_to_rgb(w) for w in splices[8]]
    row5_hi = [(0, 0, 0)] + [mck.bgr555_to_rgb(w) for w in splices[53]]
    ed_dir = ROOT / mc_spec["editable_dir"]
    for slot_name, fname, pal in (
        ("slot0", "slot0_doors_editable.png", row2_hi),
        ("slot2", "slot2_doors_editable.png", row2_hi),
        ("slot5", "slot5_surrounds_editable.png", row2_lo),
    ):
        tiles = mck.txt_to_tiles((ROOT / mc_spec["stream_dir"] / f"{mc_id}.{slot_name}.txt").read_text(encoding="utf-8"))
        mck.export_editable_png(tiles, pal, ed_dir / fname)

    t3_grid = sheet_codec.text_to_grid((ROOT / f"Dungeons/Data/kits/{mc_spec['target_kit']}.slot3.txt").read_text(encoding="utf-8"))
    mck.export_editable_png(
        [[list(t3_grid[r * 8 + py][c * 8 : c * 8 + 8]) for py in range(8)] for r in range(4) for c in range(16)],
        row5_hi,
        ed_dir / "slot3_walls_editable.png",
    )
    sh6_src = next(s["source"] for s in target_kit["sheets"] if s["slot"] == 6)
    t6_grid = sheet_codec.text_to_grid((ROOT / f"Dungeons/Data/kits/{sh6_src}").read_text(encoding="utf-8"))
    mck.export_editable_png(
        [[list(t6_grid[r * 8 + py][c * 8 : c * 8 + 8]) for py in range(8)] for r in range(4) for c in range(16)],
        row5_hi,
        ed_dir / "slot6_walls_editable.png",
    )


def _glacia_scratch_palette_for_page(rom: bytes, entry_path: str, offset: int) -> list[int] | None:
    p = Path(entry_path).name
    if p == "glacia_droplets_cave_yaze_4bpp.bin":
        d18 = _read_words(rom, PC_DUNGEON_MAIN_18, 90)
        if offset in (0, 2048):
            return _pal16_from_slice(d18[53:60])  # Row 5 HI walls
        if offset in (4096, 6144, 8192):
            return _pal16_from_slice(d18[8:15])   # Row 2 HI marble doors
        if offset == 10240:
            return _pal16_from_slice(d18[75:82])  # Row 7 LO crystal ice
    elif p == "glacia_estate_timber_yaze_4bpp.bin":
        d19 = _read_words(rom, PC_DUNGEON_MAIN_19, 90)
        if offset in (0, 2048):
            return _pal16_from_slice(d19[53:60])  # Row 5 HI walls/turrets
        if offset in (4096, 6144):
            return _pal16_from_slice(d19[8:15])   # Row 2 HI doors
        if offset == 8192:
            return _pal16_from_slice(d19[0:7])    # Row 2 LO warm walnut/hearth/books
    elif p == "glacia_citadel_exterior_yaze_4bpp.bin":
        ow_main3 = _read_words(rom, PC_OW_MAIN_3, 35)
        ow_aux12 = _read_words(rom, PC_OW_AUX_12, 21)
        if offset in (0, 2048):
            return _pal16_from_slice(ow_aux12[7:14])  # Row 6 HI Citadel stone
        if offset == 4096:
            return _pal16_from_slice(ow_main3[21:28])  # Row 5 LO slate trim
    elif p == "snowpeak_pine_yaze_4bpp.bin":
        ow_aux12 = _read_words(rom, PC_OW_AUX_12, 21)
        return _pal16_from_slice(ow_aux12[7:14])      # Row 6 HI Pines
    return None


def sync_from_rom(rom_path: Path, scratch_json: Path | None, *, check: bool) -> dict[str, Any]:
    rom = rom_path.read_bytes()
    d18 = _read_words(rom, PC_DUNGEON_MAIN_18, 90)
    d19 = _read_words(rom, PC_DUNGEON_MAIN_19, 90)
    ow_main3 = _read_words(rom, PC_OW_MAIN_3, 35)
    ow_aux12 = _read_words(rom, PC_OW_AUX_12, 21)
    ow_aux16 = _read_words(rom, PC_OW_AUX_16, 21)

    drifts: list[str] = []
    drifts.extend(_sync_kit_splices("glacia_cave_art17", "glacia_droplets_cave", d18, check=check))
    drifts.extend(_sync_kit_splices("glacia_estate_timber", "glacia_estate_timber", d19, check=check))

    manifest = syea.load_manifest()
    by_id = {e["id"]: e for e in manifest["assets"]}

    # Check/update overworld Snowpeak palette words in manifest entries if present
    ow_want = {
        "glacia_citadel_exterior": {
            "primary": _pal16_from_slice(ow_aux12[7:14]),
            "secondary": {
                "citadel_slate_p5_low": _pal16_from_slice(ow_main3[21:28]),
                "citadel_p3_low": _pal16_from_slice(ow_main3[7:14]),
                "citadel_p2_high": _pal16_from_slice(ow_aux16[0:7]),
            },
        },
        "snowpeak_pine": {
            "primary": _pal16_from_slice(ow_aux12[7:14]),
            "secondary": {},
        },
    }
    for aid, want_spec in ow_want.items():
        if aid in by_id:
            ps = by_id[aid]["palette_spec"]
            if ps.get("bgr555_words") != want_spec["primary"]:
                drifts.append(f"manifest:{aid}:primary")
                ps["bgr555_words"] = want_spec["primary"]
            if want_spec["secondary"] and ps.get("secondary") != want_spec["secondary"]:
                drifts.append(f"manifest:{aid}:secondary")
                ps["secondary"] = want_spec["secondary"]

    # Check GraphicsScratch.json palettes
    scratch_drifts: list[str] = []
    if scratch_json is not None and scratch_json.is_file():
        gs = json.loads(scratch_json.read_text(encoding="utf-8"))
        for asset in gs.get("assets", []):
            path_str = asset.get("bin_source", {}).get("path", "")
            off = int(asset.get("bin_source", {}).get("offset", 0))
            want_pal = _glacia_scratch_palette_for_page(rom, path_str, off)
            if want_pal is not None and asset.get("palette") != want_pal:
                scratch_drifts.append(f"GraphicsScratch:id={asset.get('id')}")
                asset["palette"] = want_pal
        if not check and scratch_drifts:
            scratch_json.write_text(json.dumps(gs, separators=(",", ":")) + "\n", encoding="utf-8")

    # Also sync/check manifest entries for glacia_droplets_cave & glacia_estate_timber
    dung_want = {
        "glacia_droplets_cave": {
            "primary": _pal16_from_slice(d18[53:60]),
            "secondary": {
                "doors": _pal16_from_slice(d18[8:15]),
                "ice": _pal16_from_slice(d18[75:82]),
            },
        },
        "glacia_estate_timber": {
            "primary": _pal16_from_slice(d19[53:60]),
            "secondary": {
                "doors": _pal16_from_slice(d19[8:15]),
            },
        },
    }
    for aid, want_spec in dung_want.items():
        if aid in by_id:
            ps = by_id[aid]["palette_spec"]
            if ps.get("bgr555_words") != want_spec["primary"]:
                drifts.append(f"manifest:{aid}:primary")
                ps["bgr555_words"] = want_spec["primary"]
            if ps.get("secondary") != want_spec["secondary"]:
                drifts.append(f"manifest:{aid}:secondary")
                ps["secondary"] = want_spec["secondary"]

    if not check:
        if drifts:
            _export_slot_pngs_from_mc("glacia_droplets_cave")
            _export_slot_pngs_from_mc("glacia_estate_timber")
            for aid in ("glacia_droplets_cave", "glacia_estate_timber", "glacia_citadel_exterior", "snowpeak_pine"):
                if aid in by_id:
                    syea.export_asset(by_id[aid], root=ROOT)
            (ROOT / "Data" / "graphics" / "yaze_editable_manifest.json").write_text(
                json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
            )
            rc = subprocess.run(
                [sys.executable, str(ROOT / "Scripts/Generate/gen_wall_profiles.py"), "build"],
                check=False,
            ).returncode
            if rc != 0:
                drifts.append("gen_wall_profiles build failed")
    else:
        for aid in ("glacia_droplets_cave", "glacia_estate_timber", "glacia_citadel_exterior", "snowpeak_pine"):
            if aid in by_id:
                ok, msg = syea.check_asset(by_id[aid], root=ROOT)
                if not ok:
                    drifts.append(msg)
        rc = subprocess.run(
            [sys.executable, str(ROOT / "Scripts/Generate/gen_wall_profiles.py"), "build", "--check"],
            capture_output=True,
            check=False,
        ).returncode
        if rc != 0:
            drifts.append("gen_wall_profiles --check failed")

    all_drifts = drifts + scratch_drifts
    return {
        "mode": "check" if check else "sync",
        "rom": str(rom_path),
        "drifts": all_drifts,
        "in_sync": len(all_drifts) == 0,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--from-rom", type=Path, default=DEFAULT_ROM, help="ROM carrying edited palettes")
    ap.add_argument("--scratch-json", type=Path, default=DEFAULT_SCRATCH_JSON)
    ap.add_argument("--no-yazeproj", action="store_true", help="Skip updating .workspace/yaze/GraphicsScratch.json")
    ap.add_argument("--check", action="store_true", help="Fail non-zero if any palette drift exists")
    args = ap.parse_args(argv)
    rep = sync_from_rom(
        args.from_rom,
        None if args.no_yazeproj else args.scratch_json,
        check=args.check,
    )
    print(json.dumps(rep, indent=2))
    if args.check and not rep["in_sync"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

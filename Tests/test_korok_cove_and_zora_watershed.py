"""Tests for Korok Cove KC-1 kit, Sea Zora watershed fixes, edge_guard,
SW $A4 Early Gust Jar collectible, and reversible regional stager."""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
for _rel in ("Scripts/Build", "Scripts/Generate", "Scripts/Proposals", "Scripts/Tools"):
    _p = str(ROOT / _rel)
    if _p not in sys.path:
        sys.path.insert(0, _p)

import build_korok_cove_kit as bkk  # noqa: E402
import check_overworld_seams as cos  # noqa: E402
import check_tile16_pins as ctp  # noqa: E402
import sheet_codec  # noqa: E402
import stage_korok_cove_and_zora_watershed as stager  # noqa: E402

KIT_DIR = ROOT / "Data" / "graphics" / "korok_cove"
CATALOG_PATH = KIT_DIR / "korok_cove_kit_catalog.json"
BASE_ROM_CANDIDATES = (
    Path("/Users/scawful/src/hobby/oracle-of-secrets-scratch/sky-swarm-20261122/base_rom_9a46f300.sfc"),
    Path("/Users/scawful/src/hobby/oracle-of-secrets-scratch/sky-swarm-20261122/base_rom_b68_1.sfc"),
    ROOT / "Roms" / "oos168.sfc",
)


def _find_base_rom() -> Path | None:
    for p in BASE_ROM_CANDIDATES:
        if p.is_file():
            return p
    return None


def test_korok_kit_files_and_png_roundtrip() -> None:
    assert CATALOG_PATH.is_file()
    cat = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    assert cat["tile16_count"] == 42
    assert len(cat["tiles"]) == 42

    for sid, fname in (("0xE8", "gE8"), ("0xE9", "gE9")):
        txt_path = KIT_DIR / f"{fname}.txt"
        png_path = KIT_DIR / f"{fname}_editable.png"
        assert txt_path.is_file()
        assert png_path.is_file()
        # Bit-exact PNG <-> TXT round-trip
        assert bkk.png_to_txt(png_path) == txt_path.read_text(encoding="utf-8")
        raw = sheet_codec.grid_to_sheet(sheet_codec.text_to_grid(txt_path.read_text(encoding="utf-8")))
        assert hashlib.sha256(raw).hexdigest() == cat["sheets"][sid]["decoded_sha256"]

    # Zero HUD rows (0 or 1), zero forbidden Tile16 IDs, zero pin collisions
    pins_path = ROOT / "Data" / "tile16_pins.json"
    pinned = {int(k, 16) for k in json.loads(pins_path.read_text(encoding="utf-8")).get("tile16", {})} if pins_path.is_file() else set()
    forbidden = set(range(0x0D28, 0x0D37)) | set(range(0x0EB1, 0x0ED8))

    seen_ids: set[int] = set()
    for t in cat["tiles"]:
        tid = int(t["id"], 16)
        assert tid not in seen_ids, f"Duplicate Tile16 ID 0x{tid:03X}"
        seen_ids.add(tid)
        assert tid not in forbidden, f"Forbidden Tile16 ID 0x{tid:03X}"
        assert tid not in pinned, f"Tile16 0x{tid:03X} collides with Data/tile16_pins.json"
        for ws in t["global_words"]:
            w = int(ws, 16)
            pal_row = (w >> 10) & 7
            assert 2 <= pal_row <= 7, f"{t['name']} uses forbidden HUD palette row {pal_row}"


def test_korok_kit_collision_and_preserved_slot3() -> None:
    base_rom = _find_base_rom()
    if base_rom is None:
        pytest.skip("No editable base ROM available")
    rom = base_rom.read_bytes()
    cat = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))

    # Preserved Slot-3 ($3D + Overlay 0x97 0x3E) & Slot-5 ($45 Overlay 0x97 mist) locals bit-exact!
    preserved3 = bkk.load_preserved_slot3_from_rom(base_rom)
    g9_grid = sheet_codec.text_to_grid((KIT_DIR / "gE9.txt").read_text(encoding="utf-8"))
    for loc, orig_px in preserved3.items():
        cx, cy = (loc % 16) * 8, (loc // 16) * 8
        got = tuple(g9_grid[cy + y][cx + x] for y in range(8) for x in range(8))
        assert got == orig_px, f"Preserved Slot-3 local 0x{loc:02X} altered in gE9.txt"
    preserved5 = bkk.load_preserved_slot5_from_rom(base_rom)
    g8_grid = sheet_codec.text_to_grid((KIT_DIR / "gE8.txt").read_text(encoding="utf-8"))
    for loc, orig_px in preserved5.items():
        cx, cy = (loc % 16) * 8, (loc // 16) * 8
        got = tuple(g8_grid[cy + y][cx + x] for y in range(8) for x in range(8))
        assert got == orig_px, f"Preserved Slot-5 Overlay 0x97 mist local 0x{loc:02X} altered in gE8.txt"

    # Hardware OverworldTileTypes (PC 0x071459) alignment for all 42 tiles
    tt_base = 0x071459
    for t in cat["tiles"]:
        expect_walk = t["walkable"] == "walkable"
        for ws in t["global_words"]:
            ch = int(ws, 16) & 0x03FF
            tt = rom[tt_base + ch]
            if expect_walk:
                assert tt == 0x00, f"Walkable tile {t['name']} uses non-walkable char 0x{ch:03X} (tt=0x{tt:02X})"
            else:
                assert tt in (0x01, 0x02), f"Solid tile {t['name']} uses non-solid char 0x{ch:03X} (tt=0x{tt:02X})"


def test_source_sprite_sheets_world2_registration() -> None:
    spec = json.loads((ROOT / "Data" / "graphics" / "source_sprite_sheets.json").read_text(encoding="utf-8"))
    cat = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    sheets = spec["sheets"]

    for sid, fname in (("0xE8", "korok_cove/gE8.txt"), ("0xE9", "korok_cove/gE9.txt")):
        matches = [(i, e) for i, e in enumerate(sheets) if e.get("global_sheet") == sid]
        korok_hits = [(i, e) for i, e in matches if e.get("source") == fname]
        assert len(korok_hits) == 1, f"Missing {fname} entry for {sid}"
        k_idx, k_ent = korok_hits[0]
        assert k_ent["worlds"] == [2]
        assert k_ent["flag"] == "ENABLE_SKY_OVERWORLD_GRAPHICS"
        assert k_ent["decoded_sha256"] == cat["sheets"][sid]["decoded_sha256"]
        # Must precede sky_tower World-3 entries so z3ed and special_overworld_resources agree
        w3_indices = [i for i, e in matches if e.get("worlds") == [3]]
        assert all(k_idx < wi for wi in w3_indices), f"{sid} World-2 entry must precede World-3 entries"


def test_edge_guard_and_collectible_asm_contracts() -> None:
    eg_text = (ROOT / "Overworld" / "special_overworld" / "edge_guard.asm").read_text(encoding="utf-8")
    assert re.search(r"db\s+!EG_L\|!EG_D\s*;\s*\$82:", eg_text)
    assert re.search(r"db\s+!EG_D\s*;\s*\$83:", eg_text)
    assert re.search(r"db\s+!EG_R\|!EG_D\s*;\s*\$91:", eg_text)
    assert re.search(r"db\s+!EG_L\|!EG_U\s*;\s*\$92:", eg_text)

    col_text = (ROOT / "Sprites" / "Objects" / "collectible.asm").read_text(encoding="utf-8")
    assert "Collectible_IsGustJarArea:" in col_text
    assert "CMP.b #$A4 : BEQ .yes" in col_text
    assert "Sprite_GustJarPickup_Draw:" in col_text
    assert "dw GustJarPickup" in col_text
    assert "LDY.b #SwitchHookReceipt_Id" in col_text
    assert "LDA.l SwitchHookOwned" in col_text


@pytest.mark.parametrize(
    "bad_path",
    [
        "/Users/scawful/src/hobby/oracle-of-secrets/Roms/oos168.sfc",
        "/tmp/Oracle.yazeproj/rom.sfc",
        "/tmp/DevBuilds/test.sfc",
        "/tmp/base_rom_b68_1.sfc",
    ],
)
def test_stager_refuses_protected_targets(bad_path: str) -> None:
    res = subprocess.run(
        [sys.executable, str(ROOT / "Scripts/Proposals/stage_korok_cove_and_zora_watershed.py"), "--rom", bad_path, "--mode", "apply"],
        capture_output=True,
        text=True,
    )
    assert res.returncode == 3


def test_full_stage_invariants_seams_and_revert(tmp_path: Path) -> None:
    base_rom = _find_base_rom()
    if base_rom is None:
        pytest.skip("No editable base ROM available")
    z3ed = Path(stager.DEFAULT_Z3ED)
    if not z3ed.is_file():
        pytest.skip("z3ed binary not available")

    work_rom = tmp_path / "watershed_test.sfc"
    receipt = tmp_path / "watershed_receipt.json"
    shutil.copyfile(base_rom, work_rom)
    work_rom.chmod(0o644)
    orig_bytes = work_rom.read_bytes()
    orig_sha = hashlib.sha256(orig_bytes).hexdigest()
    ow_orig = cos.OverworldContext(orig_bytes)
    locked_90_before = ow_orig.screen_grid(0x90)
    locked_98_before = ow_orig.screen_grid(0x98)

    # Apply stage
    res = stager.apply_stage(work_rom, receipt_path=receipt, inject_bank23_preview=False, z3ed_bin=str(z3ed))
    assert res["locked_90_98_unchanged"] is True
    assert res["bank47_zero"] is True
    assert res["bank5d_preserved"] is True

    staged_bytes = work_rom.read_bytes()
    ow_after = cos.OverworldContext(staged_bytes)

    # 1. Locked $90/$98 map grids 100% untouched
    assert ow_after.screen_grid(0x90) == locked_90_before
    assert ow_after.screen_grid(0x98) == locked_98_before

    # 2. SW $90 ph2 Night Sea Zora parity
    assert set(ow_after.read_sprites(0x90, 2)) == {(16, 10, 0xB8), (15, 44, 0xB8)}

    # 3. Korok Cove: all 5 live Koroks preserved + 4 Deku Flowers (ph1 & ph2)
    for ph in (1, 2):
        spr81 = set(ow_after.read_sprites(0x81, ph))
        for kx, ky in stager.LIVE_KOROK_COORDS:
            assert (kx, ky, 0xF1) in spr81
        for fx, fy in stager.DEKU_FLOWER_COORDS:
            assert (fx, fy, 0x77) in spr81

    # 4. SW $99 Dockmaster, SW $A0/$A1 Coast Watcher, SW $A4 Early Gust Jar + Lily Pad (ph1 & ph2)
    for ph in (1, 2):
        assert (21, 18, 0xB8) in set(ow_after.read_sprites(0x99, ph))
        assert (49, 10, 0xB8) in set(ow_after.read_sprites(0xA0, ph))
        spr_a4 = set(ow_after.read_sprites(0xA4, ph))
        assert (9, 16, 0x52) in spr_a4
        assert (16, 16, 0xAD) in spr_a4

    # 5. SW $A4 pickup stands on walkable sand & Lily Pad floats on deep water;
    #    SW $82 (31,1) uses native waterfall-cliff mirror 0x2BD (never green tree 0x001)
    g_a4 = ow_after.screen_grid(0xA4)
    assert g_a4[16][9] == stager.T_SAND
    assert g_a4[16][16] == stager.T_DEEP
    g_82 = ow_after.screen_grid(0x82)
    assert g_82[0][31] == stager.T_CLIFF_WALL
    assert g_82[1][31] == 0x2BD

    # 5b. Polished KC-1 palette & Shrine row contracts (Row 2 HI Shrine, warm stone Main $0A & Anim $10)
    cat = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    shrine_tiles = [t for t in cat["tiles"] if t["name"].startswith("KOROK_SHRINE_")]
    assert len(shrine_tiles) == 16
    for t in shrine_tiles:
        for ws in t["global_words"]:
            assert ((int(ws, 16) >> 10) & 7) == 2, f"{t['name']} must use free Row 2 HI"
    assert len(cat["palettes"]["main_0A_korok"]["patch_words"]) >= 9
    assert cat["palettes"]["aux2_26_korok"]["values"][:7] == [
        "0x21AF", "0x19F3", "0x535B", "0x2656", "0x3253", "0x42D7", "0x1084"
    ]

    # 6. Zero seam errors across the entire Korok/Garrison/Sea Zora/Zora Coast/$A4 watershed!
    out_json = tmp_path / "seams.json"
    subprocess.run(
        [sys.executable, str(ROOT / "Scripts/Build/check_overworld_seams.py"), "--rom", str(work_rom), "--region", "all", "--out-json", str(out_json)],
        check=False,
        capture_output=True,
    )
    seams = json.loads(out_json.read_text(encoding="utf-8"))
    watershed = {0x81, 0x82, 0x83, 0x89, 0x8A, 0x8B, 0x90, 0x91, 0x92, 0x98, 0x99, 0x9A, 0xA0, 0xA1, 0xA4}
    reg_errs = [
        s for s in seams["seam_errors"]
        if int(s["map_a"], 16) in watershed or int(s["map_b"], 16) in watershed
    ]
    assert reg_errs == [], f"Unexpected regional seam errors: {reg_errs}"
    # Also verify $99<->$9A and $9A<->$A2 warnings are 0!
    for pair in (("0x99", "0x9A"), ("0x9A", "0xA2")):
        warns = [s for s in seams["seam_warnings"] if (s["map_a"], s["map_b"]) == pair]
        assert warns == [], f"Unexpected warnings on {pair}: {warns}"

    # 7. Exact compare-and-swap revert restores bit-identical SHA-256
    rev = stager.revert_stage(work_rom, receipt)
    assert rev["reverted_sha256"] == orig_sha
    assert hashlib.sha256(work_rom.read_bytes()).hexdigest() == orig_sha

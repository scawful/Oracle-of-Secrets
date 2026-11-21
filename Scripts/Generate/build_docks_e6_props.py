#!/usr/bin/env python3
"""OW $30 / SW $99 Harbor Prop Pack for Sheet $E6 (Rows 2..3, Tiles 40..47 & 56..63).

Preserves ALL existing Row 0-1 & left Rows 2-3 chars (`0..39, 48..55`) of
`Data/graphics/docks/docks_gE6_slot5.txt` bit-exact (especially Row 0 active
chars `[0, 3, 5, 6, 8, 9, 10, 11, 14]`), writes 4 shared 16x16 harbor props
into unused chars `40..47` / `56..63`:
  - `[40,41 / 56,57]` LttPDock Mooring Pilings & Bollard (`LttPDock.png`)
  - `[42,43 / 58,59]` Tikarel Small Cargo Crate (`Tikarel Buildings 2.png`)
  - `[44,45 / 60,61]` Tikarel Iron-Hooped Barrel (`Tikarel Buildings 2.png`)
  - `[46,47 / 62,63]` Minish Lake Dock Ladder (`Minish Village (Lake).png`)

Also synchronizes those exact 16 tiles into `Overworld/gfx/kalyxo_docks_bg.bin`
Slot 5 (`0x1000..0x17FF`, Do3To4High16Bit encoding: 0 -> 0, 1..7 -> 9..15) so
in-game `DocksProfile` VRAM `$3400` matches `gE6.bin` cleanly.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys

SCRIPT_DIR = Path(__file__).resolve().parent
ROOT = SCRIPT_DIR.parents[1]
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))
import sheet_codec  # noqa: E402

GE6_TXT = ROOT / "Data/graphics/docks/docks_gE6_slot5.txt"
KALYXO_BG = ROOT / "Overworld/gfx/kalyxo_docks_bg.bin"
SPECS = (
    ROOT / "Data/graphics/source_sprite_sheets.json",
    ROOT / "Data/graphics/d4_zora_sprite_sheets.json",
)
SLOT5_OFFSET = 4096
SHEET_WIDTH = 128
SHEET_HEIGHT = 32
PROP_TILE_COLS = range(8, 16)
PROP_TILE_ROWS = (2, 3)

# 16 rows x 64 pixels (8x8 cols 8..15, rows 2..3 -> chars 40..47 / 56..63)
BUILTIN_HARBOR_PROPS_ASCII: tuple[str, ...] = (
    "1441444401144441111111111111111100000004444440004410000000000331",
    "4114433441443344102444344444434100000244444444204410000000000331",
    "4114344341434434102424344444434100002444444444424410000000000331",
    "4114344341434434102444344444424100024444444444444410000000000221",
    "4114433441443344102444244444424100024433333333444424444444444442",
    "3113444401344443102444223333224100244444444444444424444444444442",
    "1111333301133331102444344444434100243333333333334444444444444444",
    "2112111111312212102444223433324100244444444444444411111111111111",
    "2112332211314413101444244444424100144344444444344424444444444442",
    "2112332211314313101444244444434100224444333344444224444444444442",
    "2112332311314413101444244444424100223334444443334244444444444444",
    "2112232311314412101333233333323100334232333323244211111111111111",
    "1111232311214412101333233333323100333324444442334224444444444442",
    "2112111111114411101333233333323100134222333322244224444444444442",
    "2112332211113312101333133333313100022441111114424244444444444444",
    "2112332201111111111111111111111100013324444442334211111111111111",
)


def encode_high_half_4bpp_tile(rows_8x8: list[list[int]]) -> bytes:
    """Encode an 8x8 3BPP tile (0..7) using Do3To4High16Bit (0->0, 1..7->9..15)."""
    out = bytearray(32)
    for y in range(8):
        bp0 = bp1 = bp2 = bp3 = 0
        for x in range(8):
            v = rows_8x8[y][x]
            if v:
                v4 = v + 8
                bit = 1 << (7 - x)
                if v4 & 1: bp0 |= bit
                if v4 & 2: bp1 |= bit
                if v4 & 4: bp2 |= bit
                if v4 & 8: bp3 |= bit
        out[y * 2] = bp0
        out[y * 2 + 1] = bp1
        out[16 + y * 2] = bp2
        out[16 + y * 2 + 1] = bp3
    return bytes(out)


def apply_props_to_ge6_grid(base_grid: list[list[int]]) -> list[list[int]]:
    """Stamp curated 16x64 prop rows onto cols 8..15 of Rows 2..3 (tiles 40..47, 56..63)."""
    assert len(base_grid) == SHEET_HEIGHT and all(len(r) == SHEET_WIDTH for r in base_grid)
    assert len(BUILTIN_HARBOR_PROPS_ASCII) == 16
    out = [list(r) for r in base_grid]
    for dy, line in enumerate(BUILTIN_HARBOR_PROPS_ASCII):
        assert len(line) == 64
        for dx, ch in enumerate(line):
            v = int(ch)
            assert 0 <= v <= 7
            out[16 + dy][64 + dx] = v
    return out


def sync_kalyxo_slot5(kalyxo_bytes: bytes, ge6_grid: list[list[int]]) -> bytes:
    """Sync Rows 2..3 tiles 40..47 & 56..63 into kalyxo_docks_bg.bin Slot 5 (0x1000..0x17FF)."""
    assert len(kalyxo_bytes) == 8192
    out = bytearray(kalyxo_bytes)
    for ty in PROP_TILE_ROWS:
        for tx in PROP_TILE_COLS:
            t_idx = ty * 16 + tx
            tile_rows = [ge6_grid[ty * 8 + py][tx * 8 : tx * 8 + 8] for py in range(8)]
            enc = encode_high_half_4bpp_tile(tile_rows)
            off = SLOT5_OFFSET + t_idx * 32
            out[off : off + 32] = enc
    return bytes(out)


def render_preview(ge6_grid: list[list[int]], kalyxo_bytes: bytes, out_path: Path) -> None:
    """Render side-by-side preview of gE6 text sheet and kalyxo_docks_bg Slot 5."""
    from PIL import Image, ImageDraw

    pal = [
        (32, 64, 112),
        (33, 33, 16),
        (99, 66, 49),
        (148, 99, 66),
        (173, 132, 99),
        (189, 181, 140),
        (214, 173, 123),
        (57, 99, 173),
    ]
    slot5 = kalyxo_bytes[SLOT5_OFFSET : SLOT5_OFFSET + 2048]
    grid4 = [[0] * 128 for _ in range(32)]
    for t in range(64):
        tb = slot5[t * 32 : (t + 1) * 32]
        tx, ty = (t % 16) * 8, (t // 16) * 8
        for y in range(8):
            bp0, bp1, bp2, bp3 = tb[y * 2], tb[y * 2 + 1], tb[16 + y * 2], tb[16 + y * 2 + 1]
            for x in range(8):
                b = 7 - x
                v4 = ((bp0 >> b) & 1) | (((bp1 >> b) & 1) << 1) | (((bp2 >> b) & 1) << 2) | (((bp3 >> b) & 1) << 3)
                grid4[ty + y][tx + x] = v4

    board = Image.new("RGB", (540, 310), (20, 38, 62))
    dr = ImageDraw.Draw(board)
    dr.text((12, 8), "gE6 (docks_gE6_slot5.txt, 3BPP) & kalyxo_docks_bg.bin Slot 5 ($3400)", fill=(235, 240, 246))
    for label, mat, ox, oy, is4 in [
        ("gE6 3BPP (Row 0 bit-exact + Rows 2..3 Props 40..47/56..63)", ge6_grid, 12, 30, False),
        ("kalyxo_docks_bg.bin Slot 5 (4BPP synced tiles 40..47/56..63)", grid4, 12, 174, True),
    ]:
        dr.text((ox, oy), label, fill=(210, 224, 240))
        for y in range(32):
            for x in range(128):
                v = mat[y][x]
                c = (255, 0, 255) if (is4 and v == 8) else (pal[0] if v == 0 else pal[(v - 8) if (is4 and v >= 9) else (v & 7)])
                for dy in range(3):
                    for dx in range(3):
                        board.putpixel((ox + x * 3 + dx, oy + 18 + y * 3 + dy), c)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    board.save(out_path)
    print(f"[ok] Saved preview: {out_path}")


def check_state() -> int:
    """Verify gE6 props, kalyxo_docks_bg Slot 5 sync, and spec decoded_sha256 parity."""
    cur_grid = sheet_codec.text_to_grid(GE6_TXT.read_text())
    expected_grid = apply_props_to_ge6_grid(cur_grid)
    if cur_grid != expected_grid:
        print("[!] docks_gE6_slot5.txt Rows 2..3 props mismatch", file=sys.stderr)
        return 1
    raw = sheet_codec.grid_to_sheet(cur_grid)
    digest = hashlib.sha256(raw).hexdigest()
    for sp in SPECS:
        data = json.loads(sp.read_text())
        entries = [e for e in data.get("sheets", []) if e.get("global_sheet", "").lower() == "0xe6"]
        if not entries or entries[0].get("decoded_sha256") != digest:
            print(f"[!] {sp.name} 0xE6 decoded_sha256 mismatch (expected {digest})", file=sys.stderr)
            return 1
    cur_bin = KALYXO_BG.read_bytes()
    expected_bin = sync_kalyxo_slot5(cur_bin, cur_grid)
    if cur_bin != expected_bin:
        print("[!] Overworld/gfx/kalyxo_docks_bg.bin Slot 5 props out of sync", file=sys.stderr)
        return 1
    print(f"[ok] Docks $E6 props & kalyxo_docks_bg.bin Slot 5 synced (sha256={digest[:12]}...)")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Build/check OW $30 Harbor Props in $E6 & kalyxo_docks_bg.bin.")
    ap.add_argument("--check", action="store_true", help="Verify parity without modifying files.")
    ap.add_argument("--export", action="store_true", help="Update docks_gE6_slot5.txt, specs, and kalyxo_docks_bg.bin.")
    ap.add_argument("--preview", type=Path, help="Render preview PNG to PATH.")
    args = ap.parse_args()

    cur_grid = sheet_codec.text_to_grid(GE6_TXT.read_text())
    new_grid = apply_props_to_ge6_grid(cur_grid)

    if args.export:
        GE6_TXT.write_text(sheet_codec.grid_to_text(new_grid) + "\n")
        raw = sheet_codec.grid_to_sheet(new_grid)
        digest = hashlib.sha256(raw).hexdigest()
        for sp in SPECS:
            data = json.loads(sp.read_text())
            for e in data.get("sheets", []):
                if e.get("global_sheet", "").lower() == "0xe6":
                    e["decoded_sha256"] = digest
            sp.write_text(json.dumps(data, indent=2) + "\n")
        KALYXO_BG.write_bytes(sync_kalyxo_slot5(KALYXO_BG.read_bytes(), new_grid))
        print(f"[ok] Updated $E6 props, specs (sha256={digest[:12]}...), and kalyxo_docks_bg.bin Slot 5")

    if args.preview:
        render_preview(new_grid if args.export else cur_grid, KALYXO_BG.read_bytes(), args.preview)
    if args.check or not (args.export or args.preview):
        return check_state()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

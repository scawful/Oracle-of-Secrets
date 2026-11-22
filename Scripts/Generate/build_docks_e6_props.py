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
SPECS = (
    ROOT / "Data/graphics/source_sprite_sheets.json",
    ROOT / "Data/graphics/d4_zora_sprite_sheets.json",
)
SHEET_WIDTH = 128
SHEET_HEIGHT = 32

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


def render_preview(ge6_grid: list[list[int]], out_path: Path) -> None:
    """Render preview of gE6 text sheet (Rows 0..3)."""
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
    board = Image.new("RGB", (540, 166), (20, 38, 62))
    dr = ImageDraw.Draw(board)
    dr.text((12, 8), "gE6 (docks_gE6_slot5.txt, 3BPP)", fill=(235, 240, 246))
    dr.text((12, 30), "gE6 3BPP (Row 0 bit-exact + Rows 2..3 Props 40..47/56..63)", fill=(210, 224, 240))
    for y in range(32):
        for x in range(128):
            v = ge6_grid[y][x]
            c = pal[v & 7]
            for dy in range(3):
                for dx in range(3):
                    board.putpixel((12 + x * 3 + dx, 48 + y * 3 + dy), c)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    board.save(out_path)
    print(f"[ok] Saved preview: {out_path}")


def check_state() -> int:
    """Verify gE6 props and spec decoded_sha256 parity."""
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
    print(f"[ok] Docks $E6 props synced (sha256={digest[:12]}...)")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Build/check OW $30 Harbor Props in $E6.")
    ap.add_argument("--check", action="store_true", help="Verify parity without modifying files.")
    ap.add_argument("--export", action="store_true", help="Update docks_gE6_slot5.txt and specs.")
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
        print(f"[ok] Updated $E6 props and specs (sha256={digest[:12]}...)")

    if args.preview:
        render_preview(new_grid if args.export else cur_grid, args.preview)
    if args.check or not (args.export or args.preview):
        return check_state()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

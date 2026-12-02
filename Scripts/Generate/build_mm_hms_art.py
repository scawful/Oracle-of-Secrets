#!/usr/bin/env python3
"""Deterministic Majora's Mask Happy Mask Salesman (+Pack) 4BPP & palette packer.

Sourced 1:1 from ReferenceLibrary `Graphics/MM.png` HMS + Giant Backpack with a
4-neighbor Deep Ink (#181020) outer outline and the approved Slide 5 `C1-A`
15-color Royal Violet BGR555 palette (`editable_palette: true` in
`Data/graphics/yaze_editable_manifest.json`).

Hardware / VBlank Contract (Indoor Real HMS in Room $011F / SprSubtype == 0):
  - Sheet geometry: 128x32 = 2,048 B linear 4BPP (`16` 16x16 blocks across 1 Yaze
    Scratch Pad page, directly compatible with `yaze_4bpp_kit.py`):
      * x=0..23,  y=0..31 : HMS Frame 0 (CHRs $40/$42 top, $60/$62 bottom)
      * x=32..55, y=0..31 : HMS Frame 1 idle chuckle (CHRs $44/$46 top, $64/$66 bot)
      * x=64..95, y=0..31 : Giant Backpack w/ Keaton & emerald masks ($48/$4A/$68/$6A)
      * x=96..127,y=0..31 : Spare artist blocks ($4C/$4E/$6C/$6E)
  - NMI VRAM budget: 8 VBlank stages x 256 B/frame = 2,048 B -> Slot 1 ($5400-$57FF).
  - Palette: 30 B BGR555 (`mm_hms_palette.bin`, C1..C15) dynamically loaded once
    per indoor room entry into conflict-free SP6 Row 14 (`$7EC4C2..$7EC4DF` /
    `$7EC6C2..$7EC6DF`, OAM attr `$2D`, NEVER Link's SP7 or Sword/Shield SP5!).

Usage:
  python3 Scripts/Generate/build_mm_hms_art.py [--check] [--preview OUT.png]
  python3 Scripts/Generate/build_mm_hms_art.py --export-editable [--from-builtin]
  python3 Scripts/Generate/build_mm_hms_art.py --from-png Data/graphics/npcs/mm_hms_editable.png
  python3 Scripts/Generate/build_mm_hms_art.py --from-yaze-4bpp Data/graphics/npcs/mm_hms_yaze_4bpp.bin
"""
from __future__ import annotations

import argparse
from pathlib import Path
import struct
import sys
from typing import Any, Sequence

from PIL import Image, ImageDraw

SCRIPT_DIR = Path(__file__).resolve().parent
ROOT = SCRIPT_DIR.parents[1]
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import yaze_4bpp_kit as kit  # noqa: E402

OUT_DIR = ROOT / "Data/graphics/npcs"
OUT_4BPP = OUT_DIR / "mm_hms.4bpp"
OUT_PAL_BIN = OUT_DIR / "mm_hms_palette.bin"
OUT_EDITABLE_PNG = OUT_DIR / "mm_hms_editable.png"
OUT_YAZE_4BPP = OUT_DIR / "mm_hms_yaze_4bpp.bin"
OUT_YAZE_PAL = OUT_DIR / "mm_hms_yaze_palette.pal"

SHEET_W = 128
SHEET_H = 32
COMPILED_BYTES = 2048
PAL_BIN_BYTES = 30
YAZE_PAL_BYTES = 32

# Approved Slide 5 OPT C1-A: Classic MM Royal Violet + Deep Ink (#181020)
BUILTIN_PALETTE_WORDS: tuple[int, ...] = (
    0x0000,  # C0 : transparent (tRNS=0)
    0x1043,  # C1 : #181020 Deep Ink outline / dark pack shadow / pupils
    0x0CF4,  # C2 : #A03818 Auburn hair shadow
    0x19BC,  # C3 : #E06830 Auburn hair highlight
    0x367C,  # C4 : #E09868 Skin shade
    0x5F7F,  # C5 : #F8D8B8 Skin light
    0x7FFF,  # C6 : #F8F8F8 White smile / shoe highlight
    0x3C68,  # C7 : #401878 Royal Violet coat dark
    0x64F0,  # C8 : #8038C8 Royal Violet coat mid
    0x7DD8,  # C9 : #C070F8 Royal Violet coat highlight
    0x0CCB,  # C10: #583018 Pack leather dark
    0x1573,  # C11: #985828 Pack leather mid
    0x2E9B,  # C12: #D8A058 Pack leather highlight
    0x1B5F,  # C13: #F8D030 Gold collar lapel / Keaton trim
    0x1CDC,  # C14: #E03038 Red shoe trim / mask accent
    0x3EE9,  # C15: #48B878 Emerald mask / jewel
)

# Literal MM.png HMS F0 (x=0..23), HMS F1 (x=32..55), Giant Pack (x=64..95);
# The lesson uses the first spare tile, at (96, 0).
_BUILTIN_ACTIVE_96X32: tuple[str, ...] = (
    "000000000011110000000000000000000000000000111100000000000000000000000000000000000000000000000000",  # y=00
    "000000001122221100000000000000000000000011222211000000000000000000000000000000000000000000000000",  # y=01
    "000000012233332210000000000000000000000122333322100000000000000000000000000000000000000000000000",  # y=02
    "000000123333333321000000000000000000001233333333210000000000000000000011111111111111111100000000",  # y=03
    "0000012433333233421000000000000000000124333332334210000000000000001111AAAAAAAAAAAAAAAAAA11110000",  # y=04
    "000012334444242433210000000000000000123344442424332100000000000001AAAAC55ABCCCCCCCCBA55CAAAA1000",  # y=05
    "000012333322444233210000000000000000123333224442332100000000000001ABAB55ABBCCCCCCCCBBA55BABA1000",  # y=06
    "00001A322244444423A100000000000000001A322244444423A100000000000001ABAB551BBBCCCCCCBBB155B1BA1000",  # y=07
    "0001A52444A44A44425A1000000000000001A52444A44A44425A100000000000011AAAAA1AAABBBBBBAAA155B1A11000",  # y=08
    "0001A5244A4444A4425A1000000000000001A5244A4444A4425A100000000000011ADDDDA1ABBBBBBBBAA1CCB1111000",  # y=09
    "000114445545545544411000000000000001144455455455444110000000000001ABBDDBBA111111111111CCA1111000",  # y=10
    "000011A5114554115A11000000000000000011A5114554115A110000000000001ACA1DD1AC1AAAAAAAAA1BCC11111000",  # y=11
    "00000115544554455110000000000000000001155445544551100000000000001AD11DD115111AAAA1111BBA11111000",  # y=12
    "000001144444444441100000000000000000011444444444411000000000000011CDDBBDDC1111111111AAA111FF1000",  # y=13
    "000000114A5665A41100000000000000000000114A6666A4110000000000000011CCB11BCC11111111111111A1F1F100",  # y=14
    "0000001A144AA441A1000000000000000000001A144AA441A100000000000000011BA11AB11111111111111AB1FFF100",  # y=15
    "0000001A41455414A1000000000000000000001A41455414A1000000000000000011CBBC1A1111AA1111AABBA1FF1100",  # y=16
    "0000017A4D1111D4A7100000000000000000017A4D1111D4A710000000000000001A1111A1B1ABBBBA1B111ABA1F1100",  # y=17
    "00000178D4D44D4D871000000000000000000178D454454D871000000000000001AAAAAAA1A111AA111A1BBBBAA11100",  # y=18
    "0000179974D44D4799710000000000000000179974D44D47997100000000000001AAABBBBBAABBBBBBAABBBBBBAA1000",  # y=19
    "00001799977AA779997100000000000000001799977AA779997100000000000001AABBBBBBBBBBBBBBBBBBBBBBBA1000",  # y=20
    "000017999D555AD99971000000000000000017999D555AD99971000000000000011ABBBBBBBBBBBBBBBBBBBBBBA11000",  # y=21
    "0000017944455A4497100000000000000000017944455A44971000000000000011B11AABAABBBBBBBBBBAABAA1111000",  # y=22
    "000001177A4AA4A77110000000000000000001177A4AA4A7711000000000000011BF11AAAAABBBAABBBAAAAA11111000",  # y=23
    "0000117779AAAA9777110000000000000000117779AAAA97771100000000000011F1F11AAAAAAAAAAAAAAAA111111000",  # y=24
    "000011777977779777110000000000000000117779777797771100000000000011FFBB11AAAAAAAAAAAAAA1111B11000",  # y=25
    "0000011789788798711000000000000000000117897887987110000000000000111BB1111AA11AAAA11AA111B1B11000",  # y=26
    "000000111787787111000000000000000000001117877871110000000000000001111111111111AA1111111BCBB11000",  # y=27
    "00000011A471174A110000000000000000000011A471174A11000000000000000001111111111111111111BCCC111000",  # y=28
    "00000116A411114A611000000000000000000116A411114A611000000000000000001111111111111111111111110000",  # y=29
    "000001166E1111E66110000000000000000001166E1111E6611000000000000000000001111111111111111111000000",  # y=30
    "000000111110011111000000000000000000001111100111110000000000000000000000000000000000000000000000",  # y=31
)


def builtin_grid() -> kit.Grid:
    grid: kit.Grid = []
    for row_str in _BUILTIN_ACTIVE_96X32:
        if len(row_str) != 96:
            raise ValueError(f"Expected 96-pixel row, got {len(row_str)}")
        row = [int(ch, 16) for ch in row_str]
        row.extend([0] * (SHEET_W - 96))
        grid.append(row)
    # A gold eighth note, with the same dark outline as the Salesman.
    note = ("00011000", "0001D100", "0001DD10", "0001D010",
            "0111D000", "1D66D000", "1DDD1000", "01110000")
    for y, pixels in enumerate(note):
        grid[y][96:104] = [int(pixel, 16) for pixel in pixels]
    return grid


def read_palette_file(path: Path) -> tuple[int, ...]:
    """Read a 32-byte `.pal` (16 words) or 30-byte `_palette.bin` (15 words C1..C15)."""
    raw = path.read_bytes()
    if len(raw) == YAZE_PAL_BYTES:
        words = list(struct.unpack("<16H", raw))
        return (0x0000, *[w & 0x7FFF for w in words[1:16]])
    if len(raw) == PAL_BIN_BYTES:
        words = list(struct.unpack("<15H", raw))
        return (0x0000, *[w & 0x7FFF for w in words])
    raise ValueError(f"Palette file {path} must be 32 B (.pal) or 30 B (.bin), got {len(raw)} B")


def encode_palette_bin(words: Sequence[int]) -> bytes:
    """Encode 30-byte CGRAM payload (C1..C15 uint16 BGR555 LE)."""
    if len(words) != 16:
        raise ValueError(f"Expected 16 palette words, got {len(words)}")
    return struct.pack("<15H", *[w & 0x7FFF for w in words[1:16]])


def strip_rgb_from_words(words: Sequence[int]) -> list[kit.Rgb]:
    return kit.make_unique_strip_palette(words, preferred_indices=range(1, 16))


def extract_palette_words_from_png(png_path: Path, fallback_words: Sequence[int]) -> tuple[int, ...]:
    """Extract editable 16-color BGR555 words from an indexed PNG or 8px swatch strip."""
    with Image.open(png_path) as im:
        if im.mode == "P":
            pal_bytes = im.getpalette() or []
            if len(pal_bytes) >= 48:
                out = [0x0000]
                for idx in range(1, 16):
                    r, g, b = pal_bytes[idx * 3 : idx * 3 + 3]
                    out.append(kit.rgb_to_bgr555(r, g, b))
                return tuple(out)
        if im.width >= SHEET_W and im.height >= SHEET_H + 8:
            rgb_im = im.convert("RGB")
            out = [0x0000]
            for idx in range(1, 16):
                r, g, b = rgb_im.getpixel((idx * 8 + 4, SHEET_H + 4))
                out.append(kit.rgb_to_bgr555(r, g, b))
            return tuple(out)
    return tuple(fallback_words[:16])


def resolve_existing_palette(out_dir: Path) -> tuple[int, ...]:
    ypal = out_dir / OUT_YAZE_PAL.name
    pbin = out_dir / OUT_PAL_BIN.name
    if ypal.is_file():
        return read_palette_file(ypal)
    if pbin.is_file():
        return read_palette_file(pbin)
    return BUILTIN_PALETTE_WORDS


def resolve_existing_grid(out_dir: Path, fallback_words: Sequence[int]) -> kit.Grid:
    c4 = out_dir / OUT_4BPP.name
    if c4.is_file():
        return kit.linear_4bpp_to_sheet(c4.read_bytes(), sheet_height=SHEET_H)
    epng = out_dir / OUT_EDITABLE_PNG.name
    if epng.is_file():
        return kit.decode_editable_png(
            epng, SHEET_H, fallback_palette_rgb=strip_rgb_from_words(fallback_words)
        )
    return builtin_grid()


def write_all_outputs(grid: kit.Grid, pal_words: Sequence[int], out_dir: Path) -> tuple[bytes, bytes]:
    raw_4bpp = kit.sheet_to_linear_4bpp(
        grid,
        compiled_bytes=COMPILED_BYTES,
        allowed_indices=range(16),
        strict_padding=True,
    )
    pal_bin = encode_palette_bin(pal_words)
    yaze_bin = kit.encode_yaze_4bpp_sheet(grid)
    yaze_pal = kit.encode_bgr555_pal(pal_words)
    strip_rgb = strip_rgb_from_words(pal_words)

    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / OUT_4BPP.name).write_bytes(raw_4bpp)
    (out_dir / OUT_PAL_BIN.name).write_bytes(pal_bin)
    (out_dir / OUT_YAZE_4BPP.name).write_bytes(yaze_bin)
    (out_dir / OUT_YAZE_PAL.name).write_bytes(yaze_pal)
    kit.save_editable_png(grid, out_dir / OUT_EDITABLE_PNG.name, strip_rgb, include_strip=True)
    return raw_4bpp, pal_bin


def render_preview_image(grid: kit.Grid, pal_words: Sequence[int], out_path: Path, scale: int = 4) -> None:
    """Render F0, F1, Pack, and assembled C1-A (+Pack) composite preview on wood floor."""
    pal_rgb = kit.palette_words_to_rgb(pal_words)
    w, h = 224, 56
    canvas = Image.new("RGBA", (w, h), (24, 28, 38, 255))
    # Left: raw 128x32 linear sheet
    for y in range(SHEET_H):
        for x in range(SHEET_W):
            ci = grid[y][x]
            if ci != 0:
                canvas.putpixel((4 + x, 12 + y), (*pal_rgb[ci], 255))
    # Right: assembled HMS F0 + Pack dx=+5 on Room $011F wood planks
    for y in range(12, 46):
        c = (112, 84, 56, 255) if (y - 12) % 8 == 0 else (144, 112, 80, 255)
        for x in range(148, 214):
            canvas.putpixel((x, y), c)
    for y in range(32):
        for x in range(32):
            ci = grid[y][64 + x]
            if ci != 0:
                canvas.putpixel((156 + 8 + x, 12 + y), (*pal_rgb[ci], 255))
    for y in range(32):
        for x in range(24):
            ci = grid[y][x]
            if ci != 0:
                canvas.putpixel((156 + x, 12 + y), (*pal_rgb[ci], 255))

    scaled = canvas.resize((w * scale, h * scale), Image.NEAREST)
    draw = ImageDraw.Draw(scaled)
    draw.text((8, 4), "mm_hms (128x32 SP6 C1-A): F0 ($40/$42/$60/$62) | F1 ($44/$46/$64/$66) | Pack ($48/$4A/$68/$6A) | Composite", fill=(235, 240, 255, 255))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    scaled.save(out_path)


# ---------------------------------------------------------------------------
# Unified `sync_yaze_editable_art.py` Custom Adapter (editable_palette: true)
# ---------------------------------------------------------------------------
def _out_dir_from_entry(entry: dict[str, Any], root: Path) -> Path:
    rel = Path(entry["compiled_4bpp"])
    return (rel if rel.is_absolute() else (root / rel)).parent


def sync_export(entry: dict[str, Any], *, root: Path = ROOT) -> list[Path]:
    out_dir = _out_dir_from_entry(entry, root)
    pal_words = resolve_existing_palette(out_dir)
    grid = resolve_existing_grid(out_dir, pal_words)
    strip_rgb = strip_rgb_from_words(pal_words)
    out_dir.mkdir(parents=True, exist_ok=True)

    png_path = out_dir / OUT_EDITABLE_PNG.name
    bin_path = out_dir / OUT_YAZE_4BPP.name
    pal_path = out_dir / OUT_YAZE_PAL.name
    kit.save_editable_png(grid, png_path, strip_rgb, include_strip=True)
    bin_path.write_bytes(kit.encode_yaze_4bpp_sheet(grid))
    pal_path.write_bytes(kit.encode_bgr555_pal(pal_words))
    return [png_path, bin_path, pal_path]


def sync_import(
    entry: dict[str, Any],
    *,
    from_png: Path | None = None,
    from_yaze_4bpp: Path | None = None,
    palette_override: Path | None = None,
    root: Path = ROOT,
) -> dict[str, Any]:
    out_dir = _out_dir_from_entry(entry, root)
    fallback_words = resolve_existing_palette(out_dir)

    if from_png is not None:
        pal_words = (
            read_palette_file(palette_override)
            if palette_override is not None
            else extract_palette_words_from_png(from_png, fallback_words)
        )
        grid = kit.decode_editable_png(
            from_png, SHEET_H, fallback_palette_rgb=strip_rgb_from_words(pal_words)
        )
    else:
        assert from_yaze_4bpp is not None
        pal_words = (
            read_palette_file(palette_override)
            if palette_override is not None
            else fallback_words
        )
        grid = kit.decode_yaze_4bpp_sheet(from_yaze_4bpp.read_bytes(), expected_height=SHEET_H)

    raw_4bpp, _ = write_all_outputs(grid, pal_words, out_dir)
    return {
        "id": entry["id"],
        "compiled_bytes": len(raw_4bpp),
        "detail": "1 Yaze page, editable SP6 C1-A palette (30 B) synced",
    }


def sync_check(entry: dict[str, Any], *, root: Path = ROOT) -> tuple[bool, str]:
    aid = entry["id"]
    out_dir = _out_dir_from_entry(entry, root)
    c4_path = out_dir / OUT_4BPP.name
    pbin_path = out_dir / OUT_PAL_BIN.name
    png_path = out_dir / OUT_EDITABLE_PNG.name
    bin_path = out_dir / OUT_YAZE_4BPP.name
    ypal_path = out_dir / OUT_YAZE_PAL.name

    missing = [p.name for p in (c4_path, pbin_path, png_path, bin_path, ypal_path) if not p.is_file()]
    if missing:
        return False, f"{aid}: missing file(s): {', '.join(missing)}"

    raw_4bpp = c4_path.read_bytes()
    if len(raw_4bpp) != COMPILED_BYTES:
        return False, f"{aid}: compiled size {len(raw_4bpp)} B != {COMPILED_BYTES} B"

    try:
        pal_bin_words = read_palette_file(pbin_path)
        ypal_words = read_palette_file(ypal_path)
    except Exception as exc:
        return False, f"{aid}: invalid palette file: {exc}"

    if ypal_path.read_bytes() != kit.encode_bgr555_pal(ypal_words) or pal_bin_words != ypal_words:
        return False, f"{aid}: {pbin_path.name} and {ypal_path.name} are out of sync"

    expected_grid = kit.linear_4bpp_to_sheet(raw_4bpp, sheet_height=SHEET_H)
    if bin_path.read_bytes() != raw_4bpp or kit.encode_yaze_4bpp_sheet(expected_grid) != raw_4bpp:
        return False, f"{aid}: {bin_path.name} is out of sync with {c4_path.name}"

    try:
        png_grid = kit.decode_editable_png(
            png_path, SHEET_H, fallback_palette_rgb=strip_rgb_from_words(ypal_words)
        )
        png_pal_words = extract_palette_words_from_png(png_path, ypal_words)
    except Exception as exc:
        return False, f"{aid}: PNG decode failed: {exc}"

    if png_grid != expected_grid or png_pal_words != ypal_words:
        return False, f"{aid}: {png_path.name} is out of sync with compiled .4bpp/.bin palette"

    return True, (
        f"{aid}: {len(raw_4bpp)} B 4BPP + {PAL_BIN_BYTES} B SP6 pal "
        f"<-> {len(bin_path.read_bytes())} B Yaze 4BPP + PNG + .pal bit-exact"
    )


def sync_preview(entry: dict[str, Any], out_path: Path, *, scale: int = 4, root: Path = ROOT) -> None:
    out_dir = _out_dir_from_entry(entry, root)
    pal_words = resolve_existing_palette(out_dir)
    grid = resolve_existing_grid(out_dir, pal_words)
    render_preview_image(grid, pal_words, out_path, scale=scale)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out-dir", type=Path, default=OUT_DIR, help="Output directory (default: Data/graphics/npcs)")
    ap.add_argument("--export-editable", action="store_true", help="Export PNG, Yaze 4BPP .bin, and .pal")
    ap.add_argument("--from-png", type=Path, default=None, help="Repack ROM + Yaze files from edited PNG")
    ap.add_argument("--from-yaze-4bpp", type=Path, default=None, help="Repack ROM + PNG from edited Yaze 4BPP .bin")
    ap.add_argument("--from-yaze", action="store_true", help="Repack from canonical editable Yaze files in --out-dir")
    ap.add_argument("--from-builtin", action="store_true", help="Reset pixel + palette artifacts to built-in MM.png C1-A")
    ap.add_argument("--palette", type=Path, default=None, help="Optional 32 B .pal or 30 B _palette.bin override")
    ap.add_argument("--check", action="store_true", help="Verify all 5 artifacts are 100%% in sync")
    ap.add_argument("--preview", type=Path, default=None, help="Write zoomed preview PNG")
    args = ap.parse_args(argv)

    if args.from_png is not None and args.from_yaze_4bpp is not None:
        print("ERROR: Specify at most one of --from-png or --from-yaze-4bpp.", file=sys.stderr)
        return 2

    out_dir = args.out_dir
    dummy_entry = {"id": "mm_hms", "compiled_4bpp": str(out_dir / OUT_4BPP.name)}

    if args.check:
        ok, msg = sync_check(dummy_entry, root=ROOT)
        if args.preview:
            sync_preview(dummy_entry, args.preview, root=ROOT)
        if not ok:
            print(f"ERROR: {msg}", file=sys.stderr)
            return 1
        print(f"[ok] {msg}")
        return 0

    if args.from_builtin:
        pal_words = read_palette_file(args.palette) if args.palette else BUILTIN_PALETTE_WORDS
        grid = builtin_grid()
        write_all_outputs(grid, pal_words, out_dir)
    elif args.from_png is not None:
        sync_import(dummy_entry, from_png=args.from_png, palette_override=args.palette, root=ROOT)
    elif args.from_yaze_4bpp is not None:
        sync_import(dummy_entry, from_yaze_4bpp=args.from_yaze_4bpp, palette_override=args.palette, root=ROOT)
    elif args.from_yaze:
        y4 = out_dir / OUT_YAZE_4BPP.name
        sync_import(dummy_entry, from_yaze_4bpp=y4, palette_override=args.palette, root=ROOT)
    elif args.export_editable:
        sync_export(dummy_entry, root=ROOT)
    else:
        pal_words = read_palette_file(args.palette) if args.palette else resolve_existing_palette(out_dir)
        grid = resolve_existing_grid(out_dir, pal_words)
        write_all_outputs(grid, pal_words, out_dir)

    if args.preview:
        sync_preview(dummy_entry, args.preview, root=ROOT)
    print(f"[ok] Synced MM HMS art in {out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

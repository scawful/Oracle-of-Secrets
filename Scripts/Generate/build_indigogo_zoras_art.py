#!/usr/bin/env python3
"""Yaze-editable 4BPP Indigo-Go Band (Lulu & Mikau, Slide 6 IZ-1) with Editable Palette.

Generates and verifies:
  - Data/graphics/npcs/indigogo_zoras.4bpp            (2,048 B linear 128x32)
  - Data/graphics/npcs/indigogo_zoras_palette.bin     (30 B BGR555 indices 1..15)
  - Data/graphics/npcs/indigogo_zoras_editable.png    (128x40 indexed PNG + swatch strip)
  - Data/graphics/npcs/indigogo_zoras_yaze_4bpp.bin   (2,048 B linear 128x32 Yaze page)
  - Data/graphics/npcs/indigogo_zoras_yaze_palette.pal (32 B 16-color BGR555 .pal)

Tile Map (16x4 = 64 tiles, 1 Yaze page, CHR $40-$7F):
  - x= 0..31, y=0..31 (CHRs $40/$42/$60/$62): Lulu (28x30 at x=2, y=2)
  - x=32..63, y=0..31 (CHRs $44/$46/$64/$66): Mikau (28x32 at x=34, y=0)
  - x=64..127, y=0..31 (CHRs $48..$4E/$68..$6E): spare transparent index-0 tiles
"""
from __future__ import annotations

import argparse
from pathlib import Path
import struct
import sys
from typing import Any, Sequence

from PIL import Image

SCRIPT_DIR = Path(__file__).resolve().parent
ROOT = SCRIPT_DIR.parents[1]
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))
import yaze_4bpp_kit as kit  # noqa: E402

OUT_DIR = ROOT / "Data/graphics/npcs"
OUT_4BPP = OUT_DIR / "indigogo_zoras.4bpp"
OUT_PAL_BIN = OUT_DIR / "indigogo_zoras_palette.bin"
OUT_EDITABLE_PNG = OUT_DIR / "indigogo_zoras_editable.png"
OUT_YAZE_4BPP = OUT_DIR / "indigogo_zoras_yaze_4bpp.bin"
OUT_YAZE_PAL = OUT_DIR / "indigogo_zoras_yaze_palette.pal"

SHEET_W = 128
SHEET_H = 32
COMPILED_BYTES = 2048
COMPILED_PAL_BYTES = 30
YAZE_PAL_BYTES = 32

# Exact 16-color Slide 6 IZ-1 SNES palette (BGR555; safe indoor SP4/SP6, never SP7)
IZ1_PALETTE_WORDS: tuple[int, ...] = (
    0x0000,  # C00: Transparent (tRNS=0)
    0x1862,  # C01: Deep Ink outline/eyes (#101831)
    0x7FFE,  # C02: Crisp White/Pearl (#F6FFFF)
    0x77D4,  # C03: Light Tropical Aqua (#A4F6EE)
    0x6749,  # C04: Mid Tropical Aqua (#4AD5CD)
    0x4E44,  # C05: Shadow Aqua (#20949C)
    0x4142,  # C06: Deep Reef Crest/Eyes (#105283)
    0x6FDF,  # C07: Ivory Bone Guitar Hi (#FFF6DE)
    0x4B1B,  # C08: Ivory Bone Guitar Mid (#DEC594)
    0x29F2,  # C09: Guitar Shadow (#947B52)
    0x5523,  # C10: Indigo Gown Deep (#184AAC)
    0x7608,  # C11: Indigo Gown Mid (#4183EE)
    0x7F0E,  # C12: Indigo Gown Hi (#73C5FF)
    0x2D7D,  # C13: Coral Sash/Strap (#EE5A5A)
    0x273F,  # C14: Warm Gold Fin/Trim (#FFCD4A)
    0x4B47,  # C15: Seafoam Jade spare slot (#39D594)
)

LEGEND = {ch: idx for idx, ch in enumerate(".123456789ABCDEF")}

BUILTIN_SHEET_ASCII: tuple[str, ...] = (
    ".............................................111111111..........................................................................",
    ".............................................553666355..........................................................................",
    ".........11111111111111111..................14433633441.........................................................................",
    "........1443344444444433441................1533466643351........................................................................",
    "......15263333344444333336251.............143333464333341.......................................................................",
    "......15663333334443333336651.............143333333333341.......................................................................",
    "........1533334334334333451...............133544333445331.......................................................................",
    ".........15335153335153351................133563444365331.......................................................................",
    "..........145121434121541.................143526434625341.......................................................................",
    "...........1326653566231..................143566535665341.......................................................................",
    "............15322522351...................188532252235881.......................................................................",
    "...........1B143222341B1...................1E143222341E1........................................................................",
    "...........1B.1533351.B1...................1EE1533351EE1........................................................................",
    "............1.1311131.1.....................1E1311131E1.........................................................................",
    "..........1155AB333BA5511...................5133333331511.......................................................................",
    "..........55313AB2BA31355.............11..113131323131355..11...................................................................",
    ".........14432AAAAAAA23441...........199.13D13222222233441.991..................................................................",
    ".......151435ABCCCCCBA534151..........1899D919923232231341981...................................................................",
    "......1514351ABBCCCBBA1534151.......11941D91989322231141341491..................................................................",
    ".....153143511ABBCBBA115341351.....199881915899933335445949991..................................................................",
    "....15314351.1ABCCCBA1.1534131....1988814359798929294949999191..................................................................",
    "...1533144511ABCCCCCDA11544131.....1999144589789999999999491....................................................................",
    "..15333E551.1ABCCCDBAA1.155E31......1949558899995959591.155.....................................................................",
    "..153EE111..1ABCDBBA23...111E1.....19494987897893532231..11.....................................................................",
    "..15E11....1ABDBBAA4341.....1......19999877789989134341.........................................................................",
    "..1E1......1ABBAA.14341............19888777789791.14341.........................................................................",
    "...1.......AAAA451543141............199888899889515431991.......................................................................",
    "..........1414451.1544141............199999819999115441891......................................................................",
    "...........14341...14341..............1111.14441...14441........................................................................",
    ".........154441.....144451...............154441.....144451......................................................................",
    "..........1511.......1151.................1511.......1151.......................................................................",
    "...........1...........1...................1...........1........................................................................",
)


def builtin_sheet_grid() -> kit.Grid:
    """Decode the locked Slide 6 IZ-1 ASCII reference into a 32x128 pixel grid."""
    assert len(BUILTIN_SHEET_ASCII) == SHEET_H
    grid: kit.Grid = []
    for row in BUILTIN_SHEET_ASCII:
        assert len(row) == SHEET_W
        grid.append([LEGEND[ch] for ch in row])
    return grid


def encode_compiled_palette(words16: Sequence[int]) -> bytes:
    """Encode opaque palette indices 1..15 into 30-byte little-endian BGR555."""
    if len(words16) != 16:
        raise ValueError(f"Expected 16 BGR555 words, got {len(words16)}")
    return b"".join(struct.pack("<H", int(w) & 0x7FFF) for w in words16[1:16])


def decode_compiled_palette(data: bytes) -> tuple[int, ...]:
    """Decode a 30-byte compiled palette into 16 BGR555 words (index 0 = $0000)."""
    if len(data) != COMPILED_PAL_BYTES:
        raise ValueError(
            f"Indigo-Go compiled palette must be {COMPILED_PAL_BYTES} bytes, got {len(data)} B"
        )
    words = struct.unpack("<15H", data)
    return (0x0000, *(w & 0x7FFF for w in words))


def load_palette_words(path: Path) -> tuple[int, ...]:
    """Load 16 SNES BGR555 words from a 32-byte `.pal` or 30-byte `_palette.bin`."""
    data = path.read_bytes()
    if len(data) == YAZE_PAL_BYTES:
        words = kit.decode_bgr555_pal(data)
        return (0x0000, *(w & 0x7FFF for w in words[1:16]))
    if len(data) == COMPILED_PAL_BYTES:
        return decode_compiled_palette(data)
    raise ValueError(
        f"Expected {YAZE_PAL_BYTES}-byte .pal or {COMPILED_PAL_BYTES}-byte _palette.bin, "
        f"got {len(data)} B: {path}"
    )


def make_strip_rgb(words16: Sequence[int], grid: kit.Grid | None = None) -> list[kit.Rgb]:
    """Build 16 unique PNG/strip RGB colors preferring indices actively drawn in `grid`."""
    preferred: set[int] = set(range(1, 15))
    if grid is not None:
        used = {px for row in grid for px in row if px != 0}
        if used:
            preferred = used
    return kit.make_unique_strip_palette(words16, preferred_indices=preferred)


def decode_png_with_palette(
    png_path: Path,
    fallback_words: Sequence[int],
) -> tuple[kit.Grid, tuple[int, ...]]:
    """Decode editable PNG pixels and preserve or import any palette strip edits."""
    fallback_strip = make_strip_rgb(fallback_words, None)
    grid = kit.decode_editable_png(png_path, SHEET_H, fallback_palette_rgb=fallback_strip)
    expected_strip = make_strip_rgb(fallback_words, grid)
    words = [int(w) & 0x7FFF for w in fallback_words]
    words[0] = 0x0000

    im = Image.open(png_path)
    w, h = im.size
    if im.mode == "P":
        raw_pal = im.getpalette() or []
        if len(raw_pal) >= 48:
            for k in range(1, 16):
                rgb = (int(raw_pal[k * 3]), int(raw_pal[k * 3 + 1]), int(raw_pal[k * 3 + 2]))
                if rgb != expected_strip[k]:
                    words[k] = kit.rgb_to_bgr555(*rgb)
    elif h == SHEET_H + kit.YAZE_STRIP_HEIGHT:
        rgba = im.convert("RGBA")
        px = rgba.tobytes()
        for k in range(1, 16):
            off = (SHEET_H * w + k * 8) * 4
            r, g, b, a = px[off], px[off + 1], px[off + 2], px[off + 3]
            if a == 255 and (r, g, b) != expected_strip[k]:
                words[k] = kit.rgb_to_bgr555(r, g, b)

    return grid, tuple(words)


def _resolve_repo_path(root: Path, rel: str) -> Path:
    p = Path(rel)
    return p if p.is_absolute() else (root / p)


def _entry_paths(entry: dict[str, Any] | None, root: Path) -> dict[str, Path]:
    if entry is None:
        base = OUT_DIR if root == ROOT else (root / "Data/graphics/npcs")
        return {
            "compiled_4bpp": base / OUT_4BPP.name,
            "compiled_pal": base / OUT_PAL_BIN.name,
            "editable_png": base / OUT_EDITABLE_PNG.name,
            "yaze_4bpp": base / OUT_YAZE_4BPP.name,
            "yaze_pal": base / OUT_YAZE_PAL.name,
        }
    extra = list(entry.get("compiled_extra", []))
    pal_rel = extra[0] if extra else "Data/graphics/npcs/indigogo_zoras_palette.bin"
    return {
        "compiled_4bpp": _resolve_repo_path(root, entry["compiled_4bpp"]),
        "compiled_pal": _resolve_repo_path(root, pal_rel),
        "editable_png": _resolve_repo_path(root, entry["editable_png"]),
        "yaze_4bpp": _resolve_repo_path(root, entry["yaze_4bpp_bin"]),
        "yaze_pal": _resolve_repo_path(root, entry["yaze_pal"]),
    }


def _current_palette_words(paths: dict[str, Path]) -> tuple[int, ...]:
    if paths["yaze_pal"].is_file():
        return load_palette_words(paths["yaze_pal"])
    if paths["compiled_pal"].is_file():
        return load_palette_words(paths["compiled_pal"])
    return IZ1_PALETTE_WORDS


def _write_bundle(paths: dict[str, Path], grid: kit.Grid, words16: Sequence[int]) -> bytes:
    """Validate linear 4BPP guardrails and write all 5 compiled + editable artifacts."""
    raw_4bpp = kit.sheet_to_linear_4bpp(
        grid,
        compiled_bytes=COMPILED_BYTES,
        allowed_indices=range(16),
        strict_padding=True,
    )
    pal_30 = encode_compiled_palette(words16)
    pal_32 = kit.encode_bgr555_pal((0x0000, *(int(w) & 0x7FFF for w in words16[1:16])))
    strip_rgb = make_strip_rgb(words16, grid)

    for key in ("compiled_4bpp", "compiled_pal", "editable_png", "yaze_4bpp", "yaze_pal"):
        paths[key].parent.mkdir(parents=True, exist_ok=True)

    paths["compiled_4bpp"].write_bytes(raw_4bpp)
    paths["compiled_pal"].write_bytes(pal_30)
    paths["yaze_4bpp"].write_bytes(raw_4bpp)
    paths["yaze_pal"].write_bytes(pal_32)
    kit.save_editable_png(grid, paths["editable_png"], strip_rgb, include_strip=True)
    return raw_4bpp


def sync_export(entry: dict[str, Any], *, root: Path = ROOT) -> list[Path]:
    """Export editable PNG, Yaze 4BPP .bin, and 32-byte .pal for `sync_yaze_editable_art`."""
    paths = _entry_paths(entry, root)
    words = _current_palette_words(paths)
    if paths["compiled_4bpp"].is_file():
        grid = kit.linear_4bpp_to_sheet(paths["compiled_4bpp"].read_bytes(), sheet_height=SHEET_H)
    elif paths["yaze_4bpp"].is_file():
        grid = kit.decode_yaze_4bpp_sheet(paths["yaze_4bpp"].read_bytes(), expected_height=SHEET_H)
    elif paths["editable_png"].is_file():
        grid, words = decode_png_with_palette(paths["editable_png"], words)
    else:
        grid = builtin_sheet_grid()

    strip_rgb = make_strip_rgb(words, grid)
    encoded_bin = kit.encode_yaze_4bpp_sheet(grid)
    pal_32 = kit.encode_bgr555_pal(words)

    paths["editable_png"].parent.mkdir(parents=True, exist_ok=True)
    paths["yaze_4bpp"].parent.mkdir(parents=True, exist_ok=True)
    paths["yaze_pal"].parent.mkdir(parents=True, exist_ok=True)
    kit.save_editable_png(grid, paths["editable_png"], strip_rgb, include_strip=True)
    paths["yaze_4bpp"].write_bytes(encoded_bin)
    paths["yaze_pal"].write_bytes(pal_32)
    return [paths["editable_png"], paths["yaze_4bpp"], paths["yaze_pal"]]


def sync_import(
    entry: dict[str, Any] | None = None,
    *,
    from_png: Path | None = None,
    from_yaze_4bpp: Path | None = None,
    palette_override: Path | None = None,
    from_builtin: bool = False,
    root: Path = ROOT,
) -> dict[str, Any]:
    """Import edited pixels and/or `.pal`, validate guardrails, and rebuild compiled outputs."""
    if from_png is not None and from_yaze_4bpp is not None:
        raise ValueError("Specify at most one of from_png or from_yaze_4bpp.")

    paths = _entry_paths(entry, root)
    if from_builtin:
        grid = builtin_sheet_grid()
        words = IZ1_PALETTE_WORDS
    else:
        words = _current_palette_words(paths)
        if palette_override is not None:
            words = load_palette_words(palette_override)

        if from_yaze_4bpp is not None:
            grid = kit.decode_yaze_4bpp_sheet(from_yaze_4bpp.read_bytes(), expected_height=SHEET_H)
        elif from_png is not None:
            grid, extracted_words = decode_png_with_palette(from_png, words)
            if palette_override is None:
                words = extracted_words
        elif paths["yaze_4bpp"].is_file():
            grid = kit.decode_yaze_4bpp_sheet(paths["yaze_4bpp"].read_bytes(), expected_height=SHEET_H)
        elif paths["editable_png"].is_file():
            grid, extracted_words = decode_png_with_palette(paths["editable_png"], words)
            if palette_override is None:
                words = extracted_words
        else:
            grid = builtin_sheet_grid()

    raw_4bpp = _write_bundle(paths, grid, words)
    return {
        "id": entry["id"] if entry is not None else "indigogo_zoras",
        "compiled_bytes": len(raw_4bpp),
        "detail": "1 Yaze page linear 4BPP + 30 B editable BGR555 palette synced",
    }


def sync_check(entry: dict[str, Any] | None = None, *, root: Path = ROOT) -> tuple[bool, str]:
    """Verify 100% bit-exact parity across compiled `.4bpp`, `_palette.bin`, PNG, `.bin`, and `.pal`."""
    aid = entry["id"] if entry is not None else "indigogo_zoras"
    paths = _entry_paths(entry, root)
    missing = [
        p.name
        for p in (
            paths["compiled_4bpp"],
            paths["compiled_pal"],
            paths["editable_png"],
            paths["yaze_4bpp"],
            paths["yaze_pal"],
        )
        if not p.is_file()
    ]
    if missing:
        return False, f"{aid}: missing file(s): {', '.join(missing)}"

    mismatches: list[str] = []
    raw_4bpp = paths["compiled_4bpp"].read_bytes()
    if len(raw_4bpp) != COMPILED_BYTES:
        return False, f"{aid}: compiled size {len(raw_4bpp)} B != expected {COMPILED_BYTES} B"

    try:
        words = load_palette_words(paths["yaze_pal"])
    except Exception as exc:
        return False, f"{aid}: {paths['yaze_pal'].name} decode error: {exc}"

    if paths["yaze_pal"].read_bytes() != kit.encode_bgr555_pal(words):
        mismatches.append(paths["yaze_pal"].name)
    if paths["compiled_pal"].read_bytes() != encode_compiled_palette(words):
        mismatches.append(paths["compiled_pal"].name)

    expected_grid = kit.linear_4bpp_to_sheet(raw_4bpp, sheet_height=SHEET_H)
    if paths["yaze_4bpp"].read_bytes() != kit.encode_yaze_4bpp_sheet(expected_grid):
        mismatches.append(paths["yaze_4bpp"].name)

    try:
        png_grid, png_words = decode_png_with_palette(paths["editable_png"], words)
    except Exception as exc:
        return False, f"{aid}: PNG decode error: {exc}"

    if png_grid != expected_grid or png_words != words:
        mismatches.append(paths["editable_png"].name)
    else:
        im = Image.open(paths["editable_png"])
        expected_strip = make_strip_rgb(words, expected_grid)
        raw_pal = im.getpalette() or []
        actual_strip = [
            (int(raw_pal[k * 3]), int(raw_pal[k * 3 + 1]), int(raw_pal[k * 3 + 2]))
            for k in range(16)
        ] if im.mode == "P" and len(raw_pal) >= 48 else []
        if im.mode != "P" or im.info.get("transparency") != 0 or actual_strip != expected_strip:
            mismatches.append(paths["editable_png"].name)

    if mismatches:
        return False, f"{aid}: stale/mismatched artifacts: {', '.join(mismatches)}"
    return True, (
        f"{aid}: {len(raw_4bpp)} B compiled 4BPP + {COMPILED_PAL_BYTES} B editable palette "
        f"<-> {len(raw_4bpp)} B Yaze 4BPP (1p) + PNG + .pal bit-exact"
    )


def sync_preview(
    entry: dict[str, Any] | None,
    out_path: Path,
    *,
    scale: int = 4,
    root: Path = ROOT,
) -> None:
    """Render a zoomed true-color preview using the active `.pal` colors."""
    paths = _entry_paths(entry, root)
    words = _current_palette_words(paths)
    grid = kit.linear_4bpp_to_sheet(paths["compiled_4bpp"].read_bytes(), sheet_height=SHEET_H)
    blocks = [
        kit.BlockSpec("Lulu ($40/$42/$60/$62)", 0, 0, 0, 32, 32, palette="primary"),
        kit.BlockSpec("Mikau ($44/$46/$64/$66)", 512, 32, 0, 32, 32, palette="primary"),
        kit.BlockSpec("Spare Artist Tiles ($48-$4E/$68-$6E)", 1024, 64, 0, 64, 32, palette="primary"),
    ]
    pals = {"primary": kit.palette_words_to_rgb(words)}
    im = kit.render_sheet_truecolor_preview(
        grid,
        blocks,
        pals,
        title=f"indigogo_zoras -- 128x32 IZ-1 ({scale}x live .pal preview)",
        scale=scale,
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    im.save(out_path)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--check", action="store_true", help="Verify bit-exact parity across all 5 Indigo-Go Zora files.")
    ap.add_argument("--export-editable", "--export", action="store_true", help="Export PNG, Yaze .bin, and .pal.")
    ap.add_argument("--from-builtin", action="store_true", help="Regenerate all 5 files from locked Slide 6 IZ-1 art.")
    ap.add_argument(
        "--from-png",
        nargs="?",
        const=str(OUT_EDITABLE_PNG),
        default=None,
        help="Import pixels (and strip/palette changes unless --palette set) from PNG.",
    )
    ap.add_argument(
        "--from-yaze",
        "--from-yaze-4bpp",
        dest="from_yaze",
        nargs="?",
        const=str(OUT_YAZE_4BPP),
        default=None,
        help="Import pixels from linear 2048 B Yaze 4BPP .bin + active .pal.",
    )
    ap.add_argument("--palette", type=Path, default=None, help="Optional 32 B .pal or 30 B _palette.bin override.")
    ap.add_argument("--preview", type=Path, default=None, help="Write zoomed true-color preview PNG.")
    ap.add_argument("--scale", type=int, default=4, help="Integer zoom factor for --preview.")
    args = ap.parse_args(argv)

    if args.check:
        ok, msg = sync_check(None, root=ROOT)
        print(f"[{'ok' if ok else 'FAIL'}] {msg}", file=sys.stdout if ok else sys.stderr)
        return 0 if ok else 1

    if args.from_builtin:
        res = sync_import(None, from_builtin=True, root=ROOT)
        print(f"[ok] Built Indigo-Go Zoras from Slide 6 IZ-1 ({res['compiled_bytes']} B, {res['detail']})")
    elif args.from_png is not None or args.from_yaze is not None or args.palette is not None:
        res = sync_import(
            None,
            from_png=Path(args.from_png) if args.from_png is not None else None,
            from_yaze_4bpp=Path(args.from_yaze) if args.from_yaze is not None else None,
            palette_override=args.palette,
            root=ROOT,
        )
        print(f"[ok] Imported Indigo-Go Zoras ({res['compiled_bytes']} B, {res['detail']})")
    elif args.export_editable:
        written = sync_export(
            {
                "id": "indigogo_zoras",
                "compiled_4bpp": "Data/graphics/npcs/indigogo_zoras.4bpp",
                "compiled_extra": ["Data/graphics/npcs/indigogo_zoras_palette.bin"],
                "editable_png": "Data/graphics/npcs/indigogo_zoras_editable.png",
                "yaze_4bpp_bin": "Data/graphics/npcs/indigogo_zoras_yaze_4bpp.bin",
                "yaze_pal": "Data/graphics/npcs/indigogo_zoras_yaze_palette.pal",
            },
            root=ROOT,
        )
        print(f"[ok] Exported: {', '.join(str(p.relative_to(ROOT)) for p in written)}")
    elif args.preview is None:
        res = sync_import(None, from_builtin=not OUT_EDITABLE_PNG.is_file(), root=ROOT)
        print(f"[ok] Synced Indigo-Go Zoras ({res['compiled_bytes']} B, {res['detail']})")

    if args.preview is not None:
        sync_preview(None, args.preview, scale=args.scale, root=ROOT)
        print(f"[ok] Wrote preview PNG: {args.preview}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

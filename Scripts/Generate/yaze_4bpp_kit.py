#!/usr/bin/env python3
"""Shared Yaze-compatible SNES 4BPP editable graphics toolkit.

Provides reusable, 100% bit-exact primitives shared across custom 4BPP sprite
pipelines and `sync_yaze_editable_art.py`:

- SNES 8x8 4BPP planar tile encode/decode (32 bytes per tile)
- Linear 128px-wide SNES 4BPP `.bin` encode/decode padded to exact 2048 B
  (`128 x 32` px = 64 tiles) Yaze `GraphicsScratchView` pages
- Indexed 16-color PNG encode/decode (`tRNS=0`) with Yaze `ImageImportPanel`
  compatible 8px bottom 16-swatch palette strip (supports both indexed `"P"`
  and RGB/RGBA+strip PNGs on import)
- 32-byte little-endian BGR555 `.pal` companion encode/decode
- Declarative bijective `block_map` conversion between `128 x H` Yaze-editable
  sheet layouts and arbitrary compiled `.4bpp` ROM binaries with fail-fast
  palette-index and transparent-gutter validation
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import struct
from typing import Iterable, Mapping, Sequence

from PIL import Image, ImageDraw

YAZE_SHEET_WIDTH = 128
YAZE_PAGE_HEIGHT = 32
YAZE_PAGE_BYTES = 2048
YAZE_STRIP_HEIGHT = 8
TILE_BYTES_4BPP = 32

Grid = list[list[int]]
Rgb = tuple[int, int, int]

# Authentic SNES ROM OAM palettes extracted from Roms/oos168.sfc (16 x uint16 BGR555 LE).
# Index 0 is always transparent ($0000).
BUILTIN_PALETTES_BGR555: dict[str, tuple[int, ...]] = {
    # ROM $1BD308 (PC 0x0DD308): Link SP-7 Green Mail
    "sp7_green_mail": (
        0x0000, 0x7FFF, 0x039C, 0x46DA, 0x5F9F, 0x14A5, 0x2ABB, 0x1078,
        0x7D46, 0x0D20, 0x178C, 0x0E06, 0x0300, 0x21F4, 0x1571, 0x7A18,
    ),
    # ROM $1BD218 (PC 0x0DD218): Universal OAM Palette 1 (SP1)
    "sp1_universal": (
        0x0000, 0x7FFF, 0x08D9, 0x1E07, 0x4ACA, 0x14A5, 0x133F, 0x19DF,
        0x0000, 0x7FFF, 0x1979, 0x14B6, 0x39DC, 0x14A5, 0x66F7, 0x45EF,
    ),
    # ROM $1BD272 (PC 0x0DD272): Universal Light World OAM Palette 4 (LW SP4)
    "lw_sp4_universal": (
        0x0000, 0x7FFF, 0x319B, 0x1596, 0x369E, 0x14A5, 0x7E56, 0x65CA,
        0x0000, 0x7FFF, 0x0CD9, 0x1A49, 0x3B53, 0x14A5, 0x1F5F, 0x1237,
    ),
    # ROM $1BD2EA (PC 0x0DD2EA): Universal Dark World OAM Palette 4 (DW SP4)
    "dw_sp4_universal": (
        0x0000, 0x7FFF, 0x319B, 0x0E85, 0x2F8B, 0x14A5, 0x6B8D, 0x4A88,
        0x0000, 0x7FFF, 0x0CD9, 0x1A49, 0x3B53, 0x14A5, 0x1F5F, 0x1237,
    ),
    # ROM $1BD50A (PC 0x0DD50A): aux3[$03] OBJ5 Great Fairy Emerald (colors 1..7)
    "aux3_03_obj5": (
        0x0000, 0x7FFF, 0x237E, 0x1175, 0x369E, 0x14A5, 0x1B71, 0x1E60,
        0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000,
    ),
    # ROM $1BD236 (PC 0x0DD236): Universal Light World OAM Palette 2 (LW SP2)
    "lw_sp2_universal": (
        0x0000, 0x7FFF, 0x6949, 0x62EC, 0x6FF4, 0x14A5, 0x7F51, 0x7E4F,
        0x0000, 0x7FFF, 0x5A1F, 0x55AA, 0x76B2, 0x14A5, 0x2ADF, 0x1597,
    ),
    # Tier 3 Midnight Indigo Guard SP5 Low (PALB_SPR5A+2..+15, C1..C7 only; C8..C15 untouched!)
    "hylian_guard_indigo_sp5": (
        0x0000, 0x7FFF, 0x32FB, 0x1D93, 0x369E, 0x14A5, 0x69AE, 0x40E7,
        0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000,
    ),
    # Authentic Mask Form SP-7 Palettes (from Masks/*.asm)
    "bunny_mask": (
        0x0000, 0x7FFF, 0x2F7D, 0x19B5, 0x275E, 0x14A5, 0x19FD, 0x14B6,
        0x0E58, 0x362A, 0x3F4E, 0x162B, 0x22D0, 0x2E5A, 0x1970, 0x7616,
    ),
    "deku_mask": (
        0x0000, 0x15C5, 0x150E, 0x26C9, 0x17AA, 0x21F4, 0x17DF, 0x42DB,
        0x14A5, 0x14BC, 0x14B2, 0x14A5, 0x7FFF, 0x7A18, 0x178C, 0x0000,
    ),
    "zora_mask": (
        0x0000, 0x7FFF, 0x2F7D, 0x19B5, 0x3A9C, 0x14A5, 0x4E48, 0x3582,
        0x55BB, 0x6EF7, 0x7BDE, 0x55C7, 0x6ECD, 0x2E5A, 0x1970, 0x7616,
    ),
    "wolf_mask": (
        0x0000, 0x7FFF, 0x2F7D, 0x19B5, 0x3A9C, 0x14A5, 0x1A3D, 0x14B6,
        0x4650, 0x362A, 0x3F4E, 0x162B, 0x318A, 0x39CC, 0x1CE7, 0x76D1,
    ),
    "garo_mask": (
        0x0000, 0x7FFF, 0x237E, 0x11B7, 0x369E, 0x14A5, 0x01FF, 0x1078,
        0x599D, 0x7D34, 0x7D3C, 0x0A4A, 0x12EF, 0x2A5C, 0x1571, 0x7A18,
    ),
    # Farore Playable Form SP-7 (Masks/farore_form.asm, Bank $55):
    # Slots 1..7 are bit-identical to live Follower aux3_03_obj5; 8..F add deep forest,
    # lime shine, warm boot tan/umber, Oracle cyan accents (C/D), and sword/shield steel (E/F).
    "farore_mask": (
        0x0000, 0x7FFF, 0x237E, 0x1175, 0x369E, 0x14A5, 0x1B71, 0x1E60,
        0x1180, 0x4FF5, 0x2E7B, 0x08D1, 0x7790, 0x5E45, 0x1571, 0x7A18,
    ),
    "gbc_link": (
        0x0000, 0x7FFF, 0x237E, 0x3711, 0x369E, 0x14A5, 0x01FF, 0x1078,
        0x46FF, 0x22A2, 0x3B68, 0x0A4A, 0x12EF, 0x2A5C, 0x1571, 0x7A18,
    ),
    "moosh_mask": (
        0x0000, 0x7FFF, 0x237E, 0x46FF, 0x369E, 0x14A5, 0x01FF, 0x1078,
        0x6E25, 0x7AEF, 0x6759, 0x0A4A, 0x12EF, 0x2A5C, 0x1571, 0x7A18,
    ),
    # MM Deku King + Classic Coral-Teal River Zora SP-6 (unified 15-color ramp:
    # C5/C13 carry River Zora sea-teal scales without touching Deku King's indices;
    # C8..C15 + C1..C7 synced cleanly through LoadDayNightPaletteEffect).
    "mm_deku_cast": (
        0x0000, 0x7FFF, 0x173F, 0x0619, 0x08D9, 0x4ACA, 0x6C7A, 0x348D,
        0x08C9, 0x0C43, 0x094E, 0x05C3, 0x0F26, 0x3A24, 0x2298, 0x19DF,
    ),
    # River Zora Alt Clan 1: Swamp Jade & Ruby SP-6 (Spring Jade scales + Ruby crest)
    "mm_deku_cast_zora_jade": (
        0x0000, 0x7FFF, 0x173F, 0x0619, 0x209A, 0x3B49, 0x6C7A, 0x348D,
        0x08C9, 0x0C43, 0x094E, 0x05C3, 0x0F26, 0x1A22, 0x2298, 0x2CFB,
    ),
    # River Zora Alt Clan 2: Deep Cobalt & Copper-Amber SP-6 (Cobalt scales + Salmon-Copper fins + Aqua eye glint)
    "mm_deku_cast_zora_cobalt": (
        0x0000, 0x7FFF, 0x7F0D, 0x0619, 0x1596, 0x65CA, 0x6C7A, 0x348D,
        0x08C9, 0x0C43, 0x094E, 0x05C3, 0x0F26, 0x4D26, 0x2298, 0x369E,
    ),
}


@dataclass(frozen=True)
class BlockSpec:
    """One rectangular tile block mapping compiled `.4bpp` bytes <-> `128xH` sheet."""

    name: str
    src_offset: int
    sheet_x: int
    sheet_y: int
    width: int
    height: int
    palette: str = "primary"
    allowed_indices: tuple[int, ...] | None = None

    @property
    def w_tiles(self) -> int:
        return self.width // 8

    @property
    def h_tiles(self) -> int:
        return self.height // 8

    @property
    def byte_size(self) -> int:
        return self.w_tiles * self.h_tiles * TILE_BYTES_4BPP


# ---------------------------------------------------------------------------
# SNES BGR555 & Palette Helpers
# ---------------------------------------------------------------------------
def rgb_to_bgr555(r: int, g: int, b: int) -> int:
    return ((b >> 3) << 10) | ((g >> 3) << 5) | (r >> 3)


def bgr555_to_rgb(word: int) -> Rgb:
    r5 = word & 0x1F
    g5 = (word >> 5) & 0x1F
    b5 = (word >> 10) & 0x1F
    return ((r5 * 255) // 31, (g5 * 255) // 31, (b5 * 255) // 31)


def palette_words_to_rgb(words: Sequence[int]) -> list[Rgb]:
    if len(words) != 16:
        raise ValueError(f"Expected 16 BGR555 words, got {len(words)}")
    return [bgr555_to_rgb(w) for w in words]


def encode_bgr555_pal(words: Sequence[int]) -> bytes:
    """Encode 16 SNES BGR555 words into a 32-byte `.pal` file."""
    if len(words) != 16:
        raise ValueError(f"Expected 16 BGR555 words, got {len(words)}")
    return b"".join(struct.pack("<H", w & 0x7FFF) for w in words)


def decode_bgr555_pal(data: bytes) -> list[int]:
    """Decode a 32-byte little-endian BGR555 `.pal` file into 16 words."""
    if len(data) != 32:
        raise ValueError(f"SNES 16-color .pal must be 32 bytes, got {len(data)}")
    return [struct.unpack_from("<H", data, i * 2)[0] & 0x7FFF for i in range(16)]


def make_unique_strip_palette(
    words: Sequence[int],
    *,
    preferred_indices: Iterable[int] | None = None,
) -> list[Rgb]:
    """Build 16 RGB colors for indexed PNG + Yaze 8px bottom swatch strip.

    - Index 0 is transparent (`tRNS=0`), stored as `(0, 0, 0)`.
    - Every index in `preferred_indices` (or all earlier indices) keeps its exact
      authentic SNES BGR555 RGB.
    - Any unused/duplicate opaque slot (`1..15`) that shares an exact RGB with an
      earlier opaque slot (e.g., SP1/SP4 unused slots 9 & 13 duplicating `#FFFFFF`
      and `#292929`, or unused slots `8..15` in `aux3[$03]`) is nudged minimally so
      all 15 opaque swatches are strictly unique, guaranteeing compatibility with
      both Yaze `ImportIndexed` and Yaze `ImportPaletteStrip` (RGB+strip mode).
    """
    raw = palette_words_to_rgb(words)
    preferred = set(preferred_indices) if preferred_indices is not None else set(range(1, 16))
    out: list[Rgb] = [(0, 0, 0)] * 16
    used_rgb: set[Rgb] = set()
    assigned: set[int] = set()

    # Pass 1: lock preferred/used indices first so they always get exact ROM RGBs.
    for idx in range(1, 16):
        if idx in preferred:
            rgb = raw[idx]
            if rgb not in used_rgb:
                out[idx] = rgb
                used_rgb.add(rgb)
                assigned.add(idx)

    # Pass 2: assign remaining indices, nudging only colliding opaque duplicates.
    for idx in range(1, 16):
        if idx in assigned:
            continue
        rgb = raw[idx]
        if rgb not in used_rgb and (words[idx] != 0 or idx in preferred):
            out[idx] = rgb
            used_rgb.add(rgb)
            assigned.add(idx)
            continue

        # Synthesize a deterministic, visually close unique RGB for duplicate/unused slot.
        if words[idx] == 0 and idx not in preferred:
            cand: Rgb = (18 + idx * 6, 22 + idx * 6, 30 + idx * 6)
        else:
            r, g, b = rgb
            delta = -5 if max(r, g, b) > 240 else 5
            cand = (
                max(0, min(255, r + delta)),
                max(0, min(255, g + delta)),
                max(0, min(255, b + delta)),
            )
        step = 1
        while cand in used_rgb:
            cand = (
                (cand[0] + 7 * step) % 256,
                (cand[1] + 11 * step) % 256,
                (cand[2] + 13 * step) % 256,
            )
            step += 1
        out[idx] = cand
        used_rgb.add(cand)
        assigned.add(idx)

    return out


# ---------------------------------------------------------------------------
# SNES 8x8 4BPP Planar Tile & Linear 128px Sheet Encode/Decode
# ---------------------------------------------------------------------------
def new_grid(width: int, height: int, fill: int = 0) -> Grid:
    return [[fill] * width for _ in range(height)]


def encode_tile_4bpp(grid: Grid, ox: int = 0, oy: int = 0) -> bytes:
    """Encode an 8x8 tile at `(ox, oy)` into 32-byte SNES 4BPP planar format."""
    out = bytearray(TILE_BYTES_4BPP)
    for y in range(8):
        p0 = p1 = p2 = p3 = 0
        row = grid[oy + y]
        for x in range(8):
            c = row[ox + x]
            if not (0 <= c <= 15):
                raise ValueError(f"4BPP pixel value out of range 0..15 at ({ox + x},{oy + y}): {c}")
            bit = 7 - x
            p0 |= ((c >> 0) & 1) << bit
            p1 |= ((c >> 1) & 1) << bit
            p2 |= ((c >> 2) & 1) << bit
            p3 |= ((c >> 3) & 1) << bit
        out[2 * y] = p0
        out[2 * y + 1] = p1
        out[16 + 2 * y] = p2
        out[16 + 2 * y + 1] = p3
    return bytes(out)


def decode_tile_4bpp(tile_bytes: bytes, offset: int = 0) -> Grid:
    """Decode one 32-byte SNES 4BPP 8x8 tile into an 8x8 pixel index grid."""
    if offset < 0 or offset + TILE_BYTES_4BPP > len(tile_bytes):
        raise ValueError(f"Tile slice [{offset}..{offset + TILE_BYTES_4BPP}) out of bounds ({len(tile_bytes)} B)")
    out = new_grid(8, 8, 0)
    for y in range(8):
        b0 = tile_bytes[offset + 2 * y]
        b1 = tile_bytes[offset + 2 * y + 1]
        b2 = tile_bytes[offset + 16 + 2 * y]
        b3 = tile_bytes[offset + 16 + 2 * y + 1]
        row = out[y]
        for x in range(8):
            bit = 7 - x
            row[x] = (
                ((b0 >> bit) & 1)
                | (((b1 >> bit) & 1) << 1)
                | (((b2 >> bit) & 1) << 2)
                | (((b3 >> bit) & 1) << 3)
            )
    return out


def encode_yaze_4bpp_sheet(grid: Grid) -> bytes:
    """Encode a `128 x H` (`H % 32 == 0`) grid into linear row-major SNES 4BPP bytes.

    Each 32px vertical band = 64 tiles = 2048 B = 1 Yaze `GraphicsScratchView` page.
    """
    h = len(grid)
    w = len(grid[0]) if h else 0
    if w != YAZE_SHEET_WIDTH or h == 0 or (h % YAZE_PAGE_HEIGHT) != 0:
        raise ValueError(
            f"Yaze 4BPP sheet must be {YAZE_SHEET_WIDTH}px wide with height a positive multiple of "
            f"{YAZE_PAGE_HEIGHT}px, got {w}x{h}"
        )
    out = bytearray()
    for ty in range(h // 8):
        for tx in range(w // 8):
            out.extend(encode_tile_4bpp(grid, tx * 8, ty * 8))
    expected = (h // YAZE_PAGE_HEIGHT) * YAZE_PAGE_BYTES
    assert len(out) == expected, f"Expected {expected} B, got {len(out)} B"
    return bytes(out)


def decode_yaze_4bpp_sheet(raw: bytes, expected_height: int | None = None) -> Grid:
    """Decode linear row-major `128 x H` SNES 4BPP bytes into a pixel index grid."""
    if len(raw) == 0 or (len(raw) % YAZE_PAGE_BYTES) != 0:
        raise ValueError(
            f"Yaze 4BPP .bin size must be a positive multiple of {YAZE_PAGE_BYTES} B "
            f"(128x32 page), got {len(raw)} B"
        )
    pages = len(raw) // YAZE_PAGE_BYTES
    h = pages * YAZE_PAGE_HEIGHT
    if expected_height is not None and h != expected_height:
        raise ValueError(
            f"Yaze 4BPP .bin height mismatch: expected {expected_height}px "
            f"({(expected_height // YAZE_PAGE_HEIGHT) * YAZE_PAGE_BYTES} B), got {h}px ({len(raw)} B)"
        )
    grid = new_grid(YAZE_SHEET_WIDTH, h, 0)
    tiles_per_row = YAZE_SHEET_WIDTH // 8
    for ty in range(h // 8):
        for tx in range(tiles_per_row):
            off = (ty * tiles_per_row + tx) * TILE_BYTES_4BPP
            tile = decode_tile_4bpp(raw, off)
            for y in range(8):
                dst_row = grid[ty * 8 + y]
                src_row = tile[y]
                dst_row[tx * 8 : tx * 8 + 8] = src_row
    return grid


# ---------------------------------------------------------------------------
# Indexed 16-Color PNG + Yaze 8px Bottom Swatch Strip Encode/Decode
# ---------------------------------------------------------------------------
def encode_editable_png_image(
    grid: Grid,
    palette_rgb: Sequence[Rgb],
    *,
    include_strip: bool = True,
) -> Image.Image:
    """Encode a `128 x H` index grid as an indexed 16-color PNG with `tRNS=0`.

    When `include_strip=True` (default), appends the Yaze `ImageImportPanel`
    8px-tall 16-swatch bottom palette strip (`128 x (H + 8)`).
    """
    if len(palette_rgb) != 16:
        raise ValueError(f"Expected 16 RGB entries, got {len(palette_rgb)}")
    h = len(grid)
    w = len(grid[0]) if h else 0
    if w != YAZE_SHEET_WIDTH or h == 0 or (h % 8) != 0:
        raise ValueError(f"Editable PNG grid must be {YAZE_SHEET_WIDTH}x(8*k), got {w}x{h}")

    total_h = h + (YAZE_STRIP_HEIGHT if include_strip else 0)
    buf = bytearray(w * total_h)
    for y in range(h):
        row = grid[y]
        base = y * w
        for x in range(w):
            v = row[x]
            if not (0 <= v <= 15):
                raise ValueError(f"Pixel index out of 0..15 at ({x},{y}): {v}")
            buf[base + x] = v

    if include_strip:
        for sy in range(YAZE_STRIP_HEIGHT):
            base = (h + sy) * w
            for k in range(16):
                x0 = k * 8
                for dx in range(8):
                    buf[base + x0 + dx] = k

    im = Image.frombytes("P", (w, total_h), bytes(buf))
    flat_pal: list[int] = []
    for r, g, b in palette_rgb:
        flat_pal.extend((r, g, b))
    flat_pal.extend([0] * (256 * 3 - len(flat_pal)))
    im.putpalette(flat_pal)
    im.info["transparency"] = 0
    return im


def save_editable_png(
    grid: Grid,
    out_path: Path,
    palette_rgb: Sequence[Rgb],
    *,
    include_strip: bool = True,
) -> None:
    im = encode_editable_png_image(grid, palette_rgb, include_strip=include_strip)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    im.save(out_path, format="PNG", transparency=0, optimize=False)


def _has_indexed_palette_strip(px: bytes, width: int, height: int) -> bool:
    strip_y = height - YAZE_STRIP_HEIGHT
    for k in range(16):
        x0 = k * 8
        for y in range(strip_y, height):
            base = y * width + x0
            for dx in range(8):
                if px[base + dx] != k:
                    return False
    return True


def decode_editable_png(
    png_path: Path,
    expected_height: int,
    fallback_palette_rgb: Sequence[Rgb] | None = None,
) -> Grid:
    """Decode a Yaze-editable PNG (`128 x H` or `128 x (H + 8)` with bottom swatch strip).

    Supports:
    - Indexed 4BPP PNG (`mode == "P"`, with or without bottom 8px 16-swatch strip)
    - RGB/RGBA PNG with bottom 8px 16-swatch strip (exact Yaze `ImportPaletteStrip` rules)
    - RGB/RGBA PNG without strip when `fallback_palette_rgb` is provided
    """
    im = Image.open(png_path)
    w, h = im.size
    valid_heights = (expected_height, expected_height + YAZE_STRIP_HEIGHT)
    if w != YAZE_SHEET_WIDTH or h not in valid_heights:
        raise ValueError(
            f"Editable PNG must be {YAZE_SHEET_WIDTH}x{expected_height} or "
            f"{YAZE_SHEET_WIDTH}x{expected_height + YAZE_STRIP_HEIGHT}, got {w}x{h}: {png_path}"
        )

    if im.mode == "P":
        px = im.tobytes()
        if h == expected_height + YAZE_STRIP_HEIGHT:
            if not _has_indexed_palette_strip(px, w, h):
                raise ValueError(
                    f"{w}x{h} indexed PNG is missing the bottom 8px 16-swatch palette strip (indices 0..15): {png_path}"
                )
        grid: Grid = []
        for y in range(expected_height):
            row = list(px[y * w : (y + 1) * w])
            for x, v in enumerate(row):
                if v > 15:
                    raise ValueError(f"Indexed PNG pixel at ({x},{y}) has index {v} > 15: {png_path}")
            grid.append(row)
        return grid

    # RGB / RGBA mode: exact match against 8px bottom strip or fallback palette.
    rgba = im.convert("RGBA")
    px_raw = rgba.tobytes()
    rgb_to_index: dict[Rgb, int] = {}

    if h == expected_height + YAZE_STRIP_HEIGHT:
        for k in range(16):
            off0 = (expected_height * w + k * 8) * 4
            first = (px_raw[off0], px_raw[off0 + 1], px_raw[off0 + 2], px_raw[off0 + 3])
            for y in range(expected_height, expected_height + YAZE_STRIP_HEIGHT):
                for dx in range(8):
                    off = (y * w + k * 8 + dx) * 4
                    cur = (px_raw[off], px_raw[off + 1], px_raw[off + 2], px_raw[off + 3])
                    if cur != first:
                        raise ValueError(
                            f"RGB PNG bottom palette strip swatch {k} (x={k * 8}..{k * 8 + 7}) "
                            f"is not uniform: {png_path}"
                        )
            r, g, b, a = first
            if a != 255 and not (k == 0 and a == 0):
                raise ValueError(
                    f"Palette strip swatch {k} has alpha={a}; strip swatches must be opaque "
                    f"(swatch 0 may be transparent): {png_path}"
                )
            if a == 255:
                if (r, g, b) in rgb_to_index:
                    raise ValueError(
                        f"Duplicate opaque RGB #{r:02X}{g:02X}{b:02X} in palette strip swatches "
                        f"{rgb_to_index[(r, g, b)]} and {k}: {png_path}"
                    )
                rgb_to_index[(r, g, b)] = k
    else:
        if fallback_palette_rgb is None or len(fallback_palette_rgb) != 16:
            raise ValueError(
                f"RGB PNG without bottom 8px palette strip requires a 16-color fallback palette: {png_path}"
            )
        for k in range(1, 16):
            rgb = fallback_palette_rgb[k]
            if rgb in rgb_to_index:
                raise ValueError(
                    f"Fallback palette has duplicate RGB #{rgb[0]:02X}{rgb[1]:02X}{rgb[2]:02X}; "
                    f"use an indexed PNG or include the bottom 8px palette strip: {png_path}"
                )
            rgb_to_index[rgb] = k

    grid = new_grid(YAZE_SHEET_WIDTH, expected_height, 0)
    for y in range(expected_height):
        row = grid[y]
        for x in range(YAZE_SHEET_WIDTH):
            off = (y * w + x) * 4
            r, g, b, a = px_raw[off], px_raw[off + 1], px_raw[off + 2], px_raw[off + 3]
            if a == 0:
                row[x] = 0
                continue
            if a != 255:
                raise ValueError(
                    f"Semi-transparent pixel at ({x},{y}) alpha={a}; SNES 4BPP requires alpha 0 or 255: {png_path}"
                )
            idx = rgb_to_index.get((r, g, b))
            if idx is None:
                raise ValueError(
                    f"Color #{r:02X}{g:02X}{b:02X} at ({x},{y}) is not in the palette strip "
                    f"(exact match required; no lossy remapping): {png_path}"
                )
            row[x] = idx
    return grid


# ---------------------------------------------------------------------------
# Declarative Block-Map Conversion (Compiled .4bpp <-> 128xH Yaze Sheet)
# ---------------------------------------------------------------------------
def validate_block_map(
    blocks: Sequence[BlockSpec],
    *,
    sheet_height: int,
    compiled_bytes: int,
) -> None:
    """Validate a declarative block_map is a 100% bijective cover with zero overlaps."""
    if sheet_height <= 0 or (sheet_height % YAZE_PAGE_HEIGHT) != 0:
        raise ValueError(
            f"Sheet height must be a positive multiple of {YAZE_PAGE_HEIGHT}px, got {sheet_height}"
        )
    if compiled_bytes <= 0 or (compiled_bytes % TILE_BYTES_4BPP) != 0:
        raise ValueError(
            f"Compiled size must be a positive multiple of {TILE_BYTES_4BPP} B, got {compiled_bytes}"
        )

    sheet_owner: dict[tuple[int, int], str] = {}
    src_owner: dict[int, str] = {}

    for blk in blocks:
        if blk.width <= 0 or blk.height <= 0 or (blk.width % 8) != 0 or (blk.height % 8) != 0:
            raise ValueError(f"Block '{blk.name}' size must be positive multiples of 8, got {blk.width}x{blk.height}")
        if (blk.sheet_x % 8) != 0 or (blk.sheet_y % 8) != 0:
            raise ValueError(f"Block '{blk.name}' origin must be 8px-aligned, got ({blk.sheet_x},{blk.sheet_y})")
        if blk.sheet_x < 0 or blk.sheet_y < 0 or blk.sheet_x + blk.width > YAZE_SHEET_WIDTH or blk.sheet_y + blk.height > sheet_height:
            raise ValueError(
                f"Block '{blk.name}' [{blk.sheet_x}..{blk.sheet_x + blk.width},{blk.sheet_y}..{blk.sheet_y + blk.height}] "
                f"exceeds sheet {YAZE_SHEET_WIDTH}x{sheet_height}"
            )
        if blk.src_offset < 0 or (blk.src_offset % TILE_BYTES_4BPP) != 0:
            raise ValueError(f"Block '{blk.name}' src_offset must be 32B-aligned, got {blk.src_offset}")
        if blk.src_offset + blk.byte_size > compiled_bytes:
            raise ValueError(
                f"Block '{blk.name}' byte range [{blk.src_offset}..{blk.src_offset + blk.byte_size}) "
                f"exceeds compiled size {compiled_bytes}"
            )

        t_cursor = blk.src_offset // TILE_BYTES_4BPP
        for ty in range(blk.h_tiles):
            for tx in range(blk.w_tiles):
                s_coord = (blk.sheet_x // 8 + tx, blk.sheet_y // 8 + ty)
                if s_coord in sheet_owner:
                    raise ValueError(
                        f"Sheet tile {s_coord} claimed by both '{sheet_owner[s_coord]}' and '{blk.name}'"
                    )
                sheet_owner[s_coord] = blk.name
                if t_cursor in src_owner:
                    raise ValueError(
                        f"Compiled tile {t_cursor} claimed by both '{src_owner[t_cursor]}' and '{blk.name}'"
                    )
                src_owner[t_cursor] = blk.name
                t_cursor += 1

    total_tiles = compiled_bytes // TILE_BYTES_4BPP
    if len(src_owner) != total_tiles:
        missing = sorted(set(range(total_tiles)) - set(src_owner.keys()))
        raise ValueError(
            f"Block map leaves {len(missing)} uncovered compiled tiles (first few: {missing[:8]})"
        )


def compiled_4bpp_to_sheet(
    raw_4bpp: bytes,
    blocks: Sequence[BlockSpec],
    *,
    sheet_height: int,
) -> Grid:
    """Unpack a compiled `.4bpp` binary into a `128 x sheet_height` Yaze-editable grid."""
    validate_block_map(blocks, sheet_height=sheet_height, compiled_bytes=len(raw_4bpp))
    grid = new_grid(YAZE_SHEET_WIDTH, sheet_height, 0)
    for blk in blocks:
        off = blk.src_offset
        for ty in range(blk.h_tiles):
            for tx in range(blk.w_tiles):
                tile = decode_tile_4bpp(raw_4bpp, off)
                off += TILE_BYTES_4BPP
                gx = blk.sheet_x + tx * 8
                gy = blk.sheet_y + ty * 8
                for y in range(8):
                    grid[gy + y][gx : gx + 8] = tile[y]
    return grid


def sheet_to_compiled_4bpp(
    grid: Grid,
    blocks: Sequence[BlockSpec],
    *,
    compiled_bytes: int,
    allowed_indices: Iterable[int] = range(16),
    strict_gutters: bool = True,
) -> bytes:
    """Validate and repack a `128 x H` Yaze-editable grid into its compiled `.4bpp` binary."""
    sheet_height = len(grid)
    sheet_width = len(grid[0]) if sheet_height else 0
    if sheet_width != YAZE_SHEET_WIDTH:
        raise ValueError(f"Expected sheet width {YAZE_SHEET_WIDTH}, got {sheet_width}")
    validate_block_map(blocks, sheet_height=sheet_height, compiled_bytes=compiled_bytes)

    global_allowed = set(allowed_indices)
    claimed = [[False] * YAZE_SHEET_WIDTH for _ in range(sheet_height)]
    out = bytearray(compiled_bytes)

    for blk in blocks:
        blk_allowed = set(blk.allowed_indices) if blk.allowed_indices is not None else global_allowed
        for y in range(blk.sheet_y, blk.sheet_y + blk.height):
            row = grid[y]
            for x in range(blk.sheet_x, blk.sheet_x + blk.width):
                claimed[y][x] = True
                v = row[x]
                if v not in blk_allowed:
                    raise ValueError(
                        f"Block '{blk.name}' pixel at ({x},{y}) uses forbidden palette index {v} "
                        f"(allowed: {sorted(blk_allowed)})"
                    )
        off = blk.src_offset
        for ty in range(blk.h_tiles):
            for tx in range(blk.w_tiles):
                tile_bytes = encode_tile_4bpp(grid, blk.sheet_x + tx * 8, blk.sheet_y + ty * 8)
                out[off : off + TILE_BYTES_4BPP] = tile_bytes
                off += TILE_BYTES_4BPP

    if strict_gutters:
        for y in range(sheet_height):
            row = grid[y]
            for x in range(YAZE_SHEET_WIDTH):
                if not claimed[y][x] and row[x] != 0:
                    raise ValueError(
                        f"Non-transparent pixel (index {row[x]}) in empty gutter/padding at ({x},{y}); "
                        f"paint only inside active sprite block regions."
                    )

    return bytes(out)


def load_col_palette_row(col_path: Path, row: int = 0) -> tuple[int, ...]:
    """Read 16 little-endian SNES BGR555 words from a `.col` palette bank (forcing index 0 = 0x0000)."""
    raw = col_path.read_bytes()
    off = row * 32
    if off < 0 or off + 32 > len(raw):
        raise ValueError(f"Palette row {row} out of range for {col_path} ({len(raw)} B)")
    words = list(struct.unpack("<16H", raw[off : off + 32]))
    words[0] = 0x0000
    return tuple(w & 0x7FFF for w in words)


def linear_4bpp_to_sheet(raw_4bpp: bytes, *, sheet_height: int) -> Grid:
    """Decode a raw linear 4BPP sheet (any multiple of 32 B) onto a `128 x sheet_height` grid."""
    if len(raw_4bpp) % TILE_BYTES_4BPP != 0:
        raise ValueError(f"Linear 4BPP size {len(raw_4bpp)} B is not a multiple of 32 B")
    if sheet_height <= 0 or sheet_height % YAZE_PAGE_HEIGHT != 0:
        raise ValueError(f"sheet_height {sheet_height} must be a positive multiple of {YAZE_PAGE_HEIGHT}")
    max_bytes = (sheet_height // YAZE_PAGE_HEIGHT) * YAZE_PAGE_BYTES
    if len(raw_4bpp) > max_bytes:
        raise ValueError(f"Linear 4BPP size {len(raw_4bpp)} B exceeds {max_bytes} B sheet capacity")
    padded = raw_4bpp + bytes(max_bytes - len(raw_4bpp))
    return decode_yaze_4bpp_sheet(padded, expected_height=sheet_height)


def sheet_to_linear_4bpp(
    grid: Grid,
    *,
    compiled_bytes: int,
    allowed_indices: Iterable[int] = range(16),
    strict_padding: bool = True,
) -> bytes:
    """Validate and repack a `128 x H` Yaze-editable grid into a linear `.4bpp` binary."""
    if compiled_bytes <= 0 or compiled_bytes % TILE_BYTES_4BPP != 0:
        raise ValueError(f"compiled_bytes {compiled_bytes} must be a positive multiple of 32 B")
    sheet_height = len(grid)
    sheet_width = len(grid[0]) if sheet_height else 0
    if sheet_width != YAZE_SHEET_WIDTH:
        raise ValueError(f"Expected sheet width {YAZE_SHEET_WIDTH}, got {sheet_width}")
    allowed = set(allowed_indices)
    tile_count = compiled_bytes // TILE_BYTES_4BPP
    for y, row in enumerate(grid):
        ty = y // 8
        for x, v in enumerate(row):
            tx = x // 8
            t_idx = ty * 16 + tx
            if t_idx < tile_count:
                if v not in allowed:
                    raise ValueError(
                        f"Linear tile #{t_idx} pixel ({x},{y}) uses forbidden index {v} "
                        f"(allowed: {sorted(allowed)})"
                    )
            elif strict_padding and v != 0:
                raise ValueError(
                    f"Non-transparent pixel (index {v}) in trailing pad tile #{t_idx} at ({x},{y})"
                )
    encoded = encode_yaze_4bpp_sheet(grid)
    return encoded[:compiled_bytes]


def render_sheet_truecolor_preview(
    grid: Grid,
    blocks: Sequence[BlockSpec],
    palettes_rgb: Mapping[str, Sequence[Rgb]],
    *,
    title: str,
    scale: int = 4,
) -> Image.Image:
    """Render a zoomed RGBA sheet preview using each block's true live SNES palette."""
    h = len(grid)
    w = len(grid[0])
    art = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    px = art.load()
    primary_pal = palettes_rgb["primary"]
    for blk in blocks:
        pal = palettes_rgb.get(blk.palette, primary_pal)
        for y in range(blk.sheet_y, blk.sheet_y + blk.height):
            for x in range(blk.sheet_x, blk.sheet_x + blk.width):
                v = grid[y][x]
                if v != 0:
                    r, g, b = pal[v]
                    px[x, y] = (r, g, b, 255)

    pad = 16
    header_h = 34
    out_w = w * scale + pad * 2
    out_h = header_h + h * scale + pad * 2
    canvas = Image.new("RGBA", (out_w, out_h), (20, 26, 36, 255))
    draw = ImageDraw.Draw(canvas)
    draw.text((pad, 10), title, fill=(242, 234, 192, 255))
    draw.rectangle(
        [pad - 1, header_h - 1, pad + w * scale, header_h + h * scale],
        fill=(32, 42, 58, 255),
        outline=(84, 102, 130, 255),
    )
    # Faint 32px Yaze Scratch Pad page dividers
    for py in range(YAZE_PAGE_HEIGHT, h, YAZE_PAGE_HEIGHT):
        ly = header_h + py * scale
        draw.line([(pad, ly), (pad + w * scale - 1, ly)], fill=(96, 118, 152, 180))
    big = art.resize((w * scale, h * scale), Image.Resampling.NEAREST)
    canvas.alpha_composite(big, (pad, header_h))
    return canvas

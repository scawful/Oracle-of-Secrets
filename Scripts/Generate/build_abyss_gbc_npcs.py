#!/usr/bin/env python3
"""Generate Yaze-editable sprite kits, 3bpp runtime sheets, and Bank $73/$74
LZ2 packs for Lane 9 (abyss-gbc-npcs).

Credits (preserved in exported manifests & ASM headers):
  - DragonDePlatino : zelda_gbc_npcs_dragondeplatino.png
  - Mister Mike     : oos_trading_npcs_props_mistermike.png (True Colors half),
                      Fairies.png (True Colors half), Princess Zelda.png (True Colors half),
                      Saria (Link's Awakening-Style).png (original rip)
  - Darth RPG       : Lynna City NPCs.png
  - MoonSuccubus    : Saria (Link's Awakening-Style).png (edits)
  - Thunder Wool    : Ravio's Shop (Zelda Game Boy-Style).png

Pipeline:
  default       : Extract 1:1 literal cells from locked PNGs, apply per-cell
                  border flood-fill (preserving interior sprite white while
                  removing exterior white & 1px red/blue box dividers), export
                  Yaze-editable PNG + 4bpp .bin + .pal + 3bpp .txt/.lz2 kits
                  plus Core/Generated/abyss_gbc_npcs_data.asm.
  --from-png    : Re-import from Yaze-editable PNGs (indexed 16-color with 8px
                  bottom palette strip) and regenerate .bin/.pal/.txt/.lz2/.asm.
  --check       : Verify bit-exact parity of generated kits, 3bpp runtime sheets,
                  Yaze round-trip, LZ2 decode parity, and palette constraints.
  --proof-boards: Render palette anatomy and side-by-side 1x/4x proof PNGs.
"""

from __future__ import annotations

import argparse
from collections import deque
import hashlib
import json
from pathlib import Path
import struct
import sys
from typing import Any

from PIL import Image, ImageDraw

REPO_ROOT = Path(__file__).resolve().parents[2]
GEN_DIR = REPO_ROOT / "Scripts" / "Generate"
if str(GEN_DIR) not in sys.path:
    sys.path.insert(0, str(GEN_DIR))

import lz2  # noqa: E402
import sheet_codec  # noqa: E402

OUT_ROOT = REPO_ROOT / "Data" / "graphics" / "editable" / "abyss_gbc_npcs"
DATA_ASM = REPO_ROOT / "Core" / "Generated" / "abyss_gbc_npcs_data.asm"

DEFAULT_SCRATCH = Path(
    "/Users/scawful/src/hobby/oracle-of-secrets-scratch/agy-recovery-20261122/lane9-abyss-npcs"
)
DEFAULT_GBC_DIR = Path("/Users/scawful/Documents/Zelda/Graphics/oracle/gbc")

# ---------------------------------------------------------------------------
# Lossless 7-color (+ transparent C0) Runtime 3bpp Palettes & Archive 15-color Palettes
# ---------------------------------------------------------------------------
RUNTIME_PALETTES_RGB: dict[str, list[tuple[int, int, int]]] = {
    # Exact 7 colors from DragonDePlatino PNG (zero quantization loss)
    "dragon7": [
        (0, 0, 0),          # 1: black ink
        (251, 227, 154),    # 2: cream / blonde hair
        (251, 211, 138),    # 3: warm peach / skin
        (203, 113, 32),     # 4: orange-brown
        (16, 170, 65),      # 5: GBC bright green
        (8, 73, 40),        # 6: GBC deep green
        (24, 130, 251),     # 7: GBC cobalt blue
    ],
    # Exact 7 True Colors for Mister Mike NPCs, Fairies, Syrup, Guru-Guru, Cucco, Cat, Zelda
    "mistermike7": [
        (0, 0, 0),          # 1: black ink
        (255, 255, 255),    # 2: pure white
        (255, 214, 140),    # 3: GBC warm peach
        (255, 8, 41),       # 4: GBC scarlet red
        (255, 123, 8),      # 5: GBC amber orange
        (16, 173, 66),      # 6: GBC leaf green
        (25, 132, 255),     # 7: GBC cobalt blue
    ],
    # Exact 7 colors for Mister Mike Windmill Sails + Earthy/Gold Trading Props
    "windmill7": [
        (0, 0, 0),          # 1: black ink
        (255, 255, 255),    # 2: pure sail white
        (156, 132, 99),     # 3: sail wood tan
        (156, 181, 0),      # 4: olive-yellow trim
        (49, 107, 16),      # 5: forest green trim
        (255, 214, 140),    # 6: warm highlight
        (255, 181, 49),     # 7: gold / amber
    ],
    # Exact 7 colors for Ravio, Saria, Majora's Mask, Bomb, Rupees
    "ravio7": [
        (0, 0, 0),          # 1: black ink
        (255, 255, 255),    # 2: pure white
        (248, 208, 136),    # 3: GBC peach
        (160, 8, 216),      # 4: Ravio violet hood / Saria violet hair
        (248, 8, 40),       # 5: Majora crimson red
        (16, 168, 64),      # 6: Saria emerald green / rupee green
        (24, 130, 255),     # 7: Ravio cobalt scarf/tunic/bomb
    ],
    # Exact 7 colors for Lynna Citizens / Scholar / Dog / Miner
    "lynna7": [
        (0, 0, 0),          # 1: black ink
        (255, 255, 255),    # 2: white
        (248, 208, 136),    # 3: GBC peach
        (248, 8, 40),       # 4: GBC crimson
        (248, 120, 8),      # 5: GBC orange / dog fur
        (128, 104, 56),     # 6: earthy brown
        (24, 130, 255),     # 7: GBC blue tunic/wizard
    ],
}

# Full 15-color archive palettes for 4bpp Yaze-editable pack sheets (zero color merging)
ARCHIVE_PALETTES_RGB: dict[str, list[tuple[int, int, int]]] = {
    **RUNTIME_PALETTES_RGB,
    "mm_windmill15": [
        (0, 0, 0), (255, 255, 255), (255, 214, 140), (255, 8, 41), (16, 173, 66),
        (156, 132, 99), (156, 181, 0), (49, 107, 16), (255, 123, 8),
    ],
    "mm_portals15": [
        (0, 0, 0), (255, 255, 255), (255, 214, 140), (255, 181, 49), (222, 0, 0),
        (255, 8, 41), (255, 123, 8), (16, 173, 66), (148, 165, 90), (82, 107, 58),
        (0, 0, 255), (115, 173, 255), (25, 132, 255),
    ],
    "ravio_saria15": [
        (0, 0, 0), (255, 255, 255), (248, 208, 136), (160, 8, 216), (99, 66, 115),
        (181, 156, 189), (255, 178, 49), (248, 8, 40), (248, 120, 8), (16, 168, 64),
        (0, 0, 248), (112, 168, 248), (24, 130, 255), (255, 255, 140),
    ],
    "lynna15": [
        (0, 0, 0), (255, 255, 255), (248, 208, 136), (248, 8, 40), (248, 120, 8),
        (248, 184, 8), (16, 168, 64), (8, 88, 32), (128, 104, 56), (72, 48, 24),
        (24, 130, 255), (112, 168, 248), (160, 152, 144),
    ],
}


def rgb_to_bgr555(rgb: tuple[int, int, int]) -> int:
    r, g, b = rgb
    return (r >> 3) | ((g >> 3) << 5) | ((b >> 3) << 10)


def bgr555_to_rgb(w: int) -> tuple[int, int, int]:
    r = (w & 0x1F) << 3
    g = ((w >> 5) & 0x1F) << 3
    b = ((w >> 10) & 0x1F) << 3
    return (r | (r >> 5), g | (g >> 5), b | (b >> 5))


def palette_16_rgb(pal_name: str) -> list[tuple[int, int, int]]:
    base = [(0, 0, 0)] + ARCHIVE_PALETTES_RGB[pal_name]
    while len(base) < 16:
        base.append((0, 0, 0))
    return base[:16]


def palette_16_bytes(pal_name: str) -> bytes:
    words = [0x0000] + [rgb_to_bgr555(c) for c in ARCHIVE_PALETTES_RGB[pal_name]]
    while len(words) < 16:
        words.append(0x0000)
    return b"".join(struct.pack("<H", w) for w in words[:16])


# ---------------------------------------------------------------------------
# Strict 1:1 literal extraction + per-cell border flood-fill
# ---------------------------------------------------------------------------
def extract_cell(
    im: Image.Image,
    rect: tuple[int, int, int, int],
    *,
    bg_colors: set[tuple[int, int, int]],
    white_flood: bool = False,
    flood_extra: set[tuple[int, int, int]] | None = None,
    strip_border_colors: set[tuple[int, int, int]] | None = None,
    pad_to: tuple[int, int] | None = None,
    align: str = "bottom",
    x_offset: int = 0,
    y_offset: int = 0,
) -> Image.Image:
    """Extract a 1:1 sprite frame from rect=(x, y, w, h).

    Uses per-cell border flood-fill when white_flood=True so exterior cell
    background (255,255,255) becomes transparent while enclosed interior white
    pixels (eyes, Cucco body, Guru-Guru beard, Windmill sails, Fairy cheeks)
    are preserved pixel-for-pixel.
    """
    x, y, w, h = rect
    sub = im.crop((x, y, x + w, y + h)).convert("RGBA")
    px = sub.load()
    strip = strip_border_colors or set()

    ext = [[False] * w for _ in range(h)]
    q: deque[tuple[int, int]] = deque()

    def is_hard_bg(c: tuple[int, int, int, int]) -> bool:
        return c[3] == 0 or c[:3] in bg_colors or c[:3] in strip

    flood_set = ({(255, 255, 255)} if white_flood else set()) | (flood_extra or set())

    for cy in range(h):
        for cx in range(w):
            c = px[cx, cy]
            if is_hard_bg(c):
                ext[cy][cx] = True
                q.append((cx, cy))
            elif (
                white_flood
                and (cx == 0 or cy == 0 or cx == w - 1 or cy == h - 1)
                and c[:3] in flood_set
            ):
                ext[cy][cx] = True
                q.append((cx, cy))

    while q:
        cx, cy = q.popleft()
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nx, ny = cx + dx, cy + dy
            if 0 <= nx < w and 0 <= ny < h and not ext[ny][nx]:
                nc = px[nx, ny]
                if is_hard_bg(nc) or (white_flood and nc[:3] in flood_set):
                    ext[ny][nx] = True
                    q.append((nx, ny))

    out = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    opx = out.load()
    for cy in range(h):
        for cx in range(w):
            if not ext[cy][cx]:
                opx[cx, cy] = (px[cx, cy][0], px[cx, cy][1], px[cx, cy][2], 255)

    bbox = out.getbbox()
    if bbox is None:
        return Image.new("RGBA", pad_to or (w, h), (0, 0, 0, 0))
    trimmed = out.crop(bbox)
    tw, th = pad_to or trimmed.size
    canvas = Image.new("RGBA", (tw, th), (0, 0, 0, 0))
    cw, ch = trimmed.size
    if align == "center":
        ox = max(0, (tw - cw) // 2) + x_offset
        oy = max(0, (th - ch) // 2) + y_offset
    elif align == "top":
        ox = max(0, (tw - cw) // 2) + x_offset
        oy = y_offset
    else:  # bottom
        ox = max(0, (tw - cw) // 2) + x_offset
        oy = max(0, th - ch) + y_offset
    canvas.alpha_composite(trimmed, (ox, oy))
    return canvas


def quantize_sprite_indices(
    im: Image.Image, pal_rgb: list[tuple[int, int, int]], max_idx: int = 15
) -> list[list[int]]:
    """Map an RGBA sprite cleanly to 0..max_idx palette indices.

    Never collapses vivid/chromatic pixels (saturation/channel max >= 48) onto
    neutral black (0,0,0), preventing pure blues like (0,0,255) or deep greens
    from mapping to outline ink.
    """
    px = im.convert("RGBA").load()
    w, h = im.size
    cache: dict[tuple[int, int, int], int] = {}
    grid = [[0] * w for _ in range(h)]
    limit = min(max_idx + 1, len(pal_rgb))

    for y in range(h):
        for x in range(w):
            r, g, b, a = px[x, y]
            if a < 128:
                grid[y][x] = 0
                continue
            key = (r, g, b)
            idx = cache.get(key)
            if idx is None:
                is_vivid = max(r, g, b) - min(r, g, b) >= 48 or max(r, g, b) >= 48
                best_i = 1
                best_d = 1 << 30
                for i in range(1, limit):
                    pr, pg, pb = pal_rgb[i]
                    if (r, g, b) == (pr, pg, pb):
                        best_i = i
                        best_d = 0
                        break
                    if is_vivid and pr == 0 and pg == 0 and pb == 0:
                        continue
                    dr, dg, db = r - pr, g - pg, b - pb
                    d = 3 * dr * dr + 4 * dg * dg + 2 * db * db
                    if d < best_d:
                        best_d = d
                        best_i = i
                idx = best_i
                cache[key] = idx
            grid[y][x] = idx
    return grid


# ---------------------------------------------------------------------------
# 4bpp SNES planar codec & Yaze PNG I/O
# ---------------------------------------------------------------------------
def encode_4bpp_sheet(grid: list[list[int]]) -> bytes:
    """Encode 128xH indexed grid (0..15) into SNES 4bpp 32-byte 8x8 tiles."""
    h = len(grid)
    w = len(grid[0]) if h else 0
    if w != 128 or h % 8 != 0:
        raise ValueError(f"Expected 128x(8k) sheet, got {w}x{h}")
    out = bytearray()
    for ty in range(0, h, 8):
        for tx in range(0, 128, 8):
            tile = bytearray(32)
            for r in range(8):
                bp0 = bp1 = bp2 = bp3 = 0
                row = grid[ty + r]
                for c in range(8):
                    v = row[tx + c] & 0x0F
                    bit = 0x80 >> c
                    if v & 1:
                        bp0 |= bit
                    if v & 2:
                        bp1 |= bit
                    if v & 4:
                        bp2 |= bit
                    if v & 8:
                        bp3 |= bit
                tile[2 * r] = bp0
                tile[2 * r + 1] = bp1
                tile[16 + 2 * r] = bp2
                tile[16 + 2 * r + 1] = bp3
            out.extend(tile)
    return bytes(out)


def write_yaze_editable_png(
    path: Path, grid: list[list[int]], pal16: list[tuple[int, int, int]]
) -> None:
    """Write 128x(H+8) indexed 16-color PNG with 8px palette swatch strip at bottom."""
    h = len(grid)
    out = Image.new("P", (128, h + 8), 0)
    flat_pal: list[int] = []
    for r, g, b in pal16[:16]:
        flat_pal.extend([r, g, b])
    while len(flat_pal) < 256 * 3:
        flat_pal.extend([0, 0, 0])
    out.putpalette(flat_pal)
    px = out.load()
    for y in range(h):
        row = grid[y]
        for x in range(128):
            px[x, y] = row[x]
    for idx in range(16):
        x0 = idx * 8
        for sy in range(h, h + 8):
            for sx in range(x0, x0 + 8):
                px[sx, sy] = idx
    path.parent.mkdir(parents=True, exist_ok=True)
    # Mark index 0 transparent in PNG viewer while keeping C0=(0,0,0) in PLTE/swatch
    out.save(path, format="PNG", transparency=0)


def read_yaze_editable_png(path: Path) -> tuple[list[list[int]], list[tuple[int, int, int]]]:
    """Read back Yaze-editable indexed PNG (128x(H+8)), returning (grid_H, pal16)."""
    im = Image.open(path)
    if im.mode != "P":
        raise ValueError(f"{path}: expected indexed 'P' PNG")
    w, total_h = im.size
    if w != 128 or total_h < 16 or (total_h - 8) % 8 != 0:
        raise ValueError(f"{path}: unexpected dimensions {w}x{total_h}")
    raw_pal = im.getpalette() or []
    pal16 = [
        (raw_pal[i * 3], raw_pal[i * 3 + 1], raw_pal[i * 3 + 2])
        if (i * 3 + 2) < len(raw_pal)
        else (0, 0, 0)
        for i in range(16)
    ]
    h = total_h - 8
    px = im.load()
    grid = [[int(px[x, y]) & 0x0F for x in range(128)] for y in range(h)]
    return grid, pal16


# ---------------------------------------------------------------------------
# Sheet Composition
# ---------------------------------------------------------------------------
def compose_sheet_grid(spec: dict[str, Any]) -> list[list[int]]:
    """Compose a 128xH indexed grid where each placement may specify its own OAM palette."""
    h = spec["height"]
    default_pal = spec["palette"]
    max_idx = 7 if spec.get("runtime_3bpp") else 15
    grid = [[0] * 128 for _ in range(h)]
    for item in spec["placements"]:
        if len(item) == 3:
            ox, oy, im = item
            pname = default_pal
        else:
            ox, oy, im, pname = item
        pal16 = palette_16_rgb(pname)
        sub = quantize_sprite_indices(im, pal16, max_idx=max_idx)
        sh = len(sub)
        sw = len(sub[0]) if sh else 0
        for sy in range(sh):
            dy = oy + sy
            if not (0 <= dy < h):
                continue
            for sx in range(sw):
                dx = ox + sx
                if not (0 <= dx < 128):
                    continue
                v = sub[sy][sx]
                if v:
                    grid[dy][dx] = v
    return grid


def load_sources(scratch_dir: Path, gbc_dir: Path) -> dict[str, Image.Image]:
    src_dragon = scratch_dir / "sources" / "zelda_gbc_npcs_dragondeplatino.png"
    src_mm = scratch_dir / "sources" / "oos_trading_npcs_props_mistermike.png"
    return {
        "dragon": Image.open(src_dragon).convert("RGBA"),
        "mm_tc": Image.open(src_mm).convert("RGBA").crop((333, 24, 666, 260)),
        "fairies": Image.open(
            gbc_dir
            / "Game Boy _ GBC - The Legend of Zelda_ Oracle of Seasons - Non-Playable Characters - Fairies.png"
        ).convert("RGBA"),
        "zelda": Image.open(
            gbc_dir
            / "Game Boy _ GBC - The Legend of Zelda_ Oracle of Ages - Non-Playable Characters - Princess Zelda.png"
        ).convert("RGBA"),
        "lynna": Image.open(
            gbc_dir
            / "Game Boy _ GBC - The Legend of Zelda_ Oracle of Ages - Non-Playable Characters - Lynna City NPCs.png"
        ).convert("RGBA"),
        "saria": Image.open(
            gbc_dir
            / "Custom _ Edited - The Legend of Zelda Customs - Saria - Saria (Link's Awakening-Style).png"
        ).convert("RGBA"),
        "ravio": Image.open(
            gbc_dir
            / "Custom _ Edited - The Legend of Zelda Customs - Backgrounds - Ravio's Shop (Zelda Game Boy-Style).png"
        ).convert("RGBA"),
    }


def extract_named_sprites(src: dict[str, Image.Image]) -> dict[str, Image.Image]:
    """Extract every literal character & prop frame cleanly."""
    s: dict[str, Image.Image] = {}
    d_bg = {(159, 136, 183)}
    m_bg = {(0, 128, 0), (0, 64, 0)}
    m_border = {(255, 0, 0), (0, 0, 255)}
    red_only = {(255, 0, 0)}

    dr = src["dragon"]
    for prefix, y, h in [
        ("dr_kokiri", 16, 16),
        ("dr_goron", 40, 16),
        ("dr_moblin", 64, 16),
        ("dr_skull", 88, 16),
        ("dr_guard", 112, 16),
        ("dr_hms", 160, 16),
    ]:
        for idx in range(16):
            s[f"{prefix}_{idx}"] = extract_cell(
                dr, (idx * 16, y, 16, h), bg_colors=d_bg, pad_to=(16, 16)
            )
    for idx in range(2):
        s[f"dr_kokiri_ex{idx}"] = extract_cell(
            dr, (256 + idx * 16, 16, 16, 16), bg_colors=d_bg, pad_to=(16, 16)
        )
    for idx in range(8):
        s[f"dr_picori_{idx}"] = extract_cell(
            dr, (idx * 16, 136, 16, 16), bg_colors=d_bg, pad_to=(16, 16)
        )
        s[f"dr_rito_{idx}"] = extract_cell(
            dr, (128 + idx * 16, 136, 16, 16), bg_colors=d_bg, pad_to=(16, 16)
        )
    for idx in range(8):
        s[f"dr_spear_{idx}"] = extract_cell(
            dr, (idx * 16, 188, 16, 28), bg_colors=d_bg, pad_to=(16, 32)
        )
        s[f"dr_peddler_{idx}"] = extract_cell(
            dr, (128 + idx * 16, 195, 16, 21), bg_colors=d_bg, pad_to=(16, 24)
        )
        s[f"dr_deku_{idx}"] = extract_cell(
            dr, (idx * 16, 229, 16, 27), bg_colors=d_bg, pad_to=(16, 32)
        )
        s[f"dr_anouki_{idx}"] = extract_cell(
            dr, (128 + idx * 16, 232, 16, 24), bg_colors=d_bg, pad_to=(16, 24)
        )
    s["dr_keaton_0"] = extract_cell(dr, (272, 178, 32, 30), bg_colors=d_bg, pad_to=(32, 32))
    s["dr_keaton_1"] = extract_cell(dr, (272, 220, 32, 28), bg_colors=d_bg, pad_to=(32, 32))

    mt = src["mm_tc"]
    s["mm_drleft_0"] = extract_cell(
        mt, (4, 1, 18, 32), bg_colors=m_bg, white_flood=True, strip_border_colors=m_border, pad_to=(16, 32)
    )
    s["mm_drleft_1"] = extract_cell(
        mt, (21, 1, 18, 32), bg_colors=m_bg, white_flood=True, strip_border_colors=m_border, pad_to=(16, 32)
    )
    for i, x in enumerate((41, 57, 74, 91, 108)):
        s[f"mm_cucco_{i}"] = extract_cell(
            mt, (x, 2, 17, 17), bg_colors=m_bg, white_flood=True, strip_border_colors=m_border, pad_to=(16, 16)
        )
    for i, x in enumerate((127, 144, 161, 178)):
        s[f"mm_mrsruul_{i}"] = extract_cell(
            mt, (x, 10, 18, 26), bg_colors=m_bg, white_flood=True, strip_border_colors=m_border, pad_to=(16, 24)
        )
    for i, x in enumerate((196, 213, 230, 247, 263, 281, 298, 314)):
        s[f"mm_ingo_{i}"] = extract_cell(
            mt, (x, 17, 17, 18), bg_colors=m_bg, white_flood=True, strip_border_colors=m_border, pad_to=(16, 16)
        )
    for i, x in enumerate((71, 88, 105)):
        s[f"mm_cat_{i}"] = extract_cell(
            mt, (x, 52, 18, 18), bg_colors=m_bg, white_flood=True, strip_border_colors=m_border, pad_to=(16, 16)
        )
    for i, x in enumerate((124, 141, 158, 175, 192, 209)):
        s[f"mm_guru_{i}"] = extract_cell(
            mt, (x, 51, 18, 19), bg_colors=m_bg, white_flood=True, strip_border_colors=m_border, pad_to=(16, 16)
        )
    s["mm_guru_tall"] = extract_cell(
        mt, (234, 37, 20, 33), bg_colors=m_bg, white_flood=True, strip_border_colors=m_border, pad_to=(16, 32)
    )
    for i, x in enumerate((254, 271, 288)):
        s[f"mm_syrup_{i}"] = extract_cell(
            mt, (x, 37, 18, 32), bg_colors=m_bg, white_flood=True, strip_border_colors=m_border, pad_to=(16, 32)
        )
    for i, x in enumerate((4, 21, 38)):
        s[f"mm_capman_{i}"] = extract_cell(
            mt, (x, 71, 18, 24), bg_colors=m_bg, white_flood=True, strip_border_colors=m_border, pad_to=(16, 24)
        )
    for i, x in enumerate((55, 88, 121)):
        s[f"mm_sail_{i}"] = extract_cell(
            mt, (x, 71, 34, 34), bg_colors=m_bg, white_flood=True, strip_border_colors=m_border, pad_to=(32, 32), align="center"
        )
    for i, x in enumerate((38, 55, 72, 89, 106, 123, 140, 157, 174)):
        s[f"mm_dekusprout_{i}"] = extract_cell(
            mt, (x, 106, 18, 32), bg_colors=m_bg, white_flood=True,
            flood_extra={(156, 132, 99)}, strip_border_colors=m_border, pad_to=(16, 32)
        )
    s["mm_portal_orange"] = extract_cell(
        mt, (210, 106, 50, 50), bg_colors=m_bg, white_flood=True, strip_border_colors=set(), pad_to=(48, 48), align="center"
    )
    s["mm_portal_blue"] = extract_cell(
        mt, (259, 106, 50, 50), bg_colors=m_bg, white_flood=True, strip_border_colors=set(), pad_to=(48, 48), align="center"
    )
    for i, nm in enumerate(["cuccodex", "lonlon_egg", "ghastly_doll", "iron_pot", "lava_soup", "goron_vase"]):
        s[f"mm_icon_{nm}"] = extract_cell(
            mt, (4 + i * 17, 157, 18, 18), bg_colors=m_bg, white_flood=True, strip_border_colors=m_border, pad_to=(16, 16), align="center"
        )
    for i, nm in enumerate(["fish", "megaphone", "mushroom", "wooden_bird", "engine_grease", "phonograph"]):
        s[f"mm_icon_{nm}"] = extract_cell(
            mt, (4 + i * 17, 174, 18, 18), bg_colors=m_bg, white_flood=True, strip_border_colors=m_border, pad_to=(16, 16), align="center"
        )

    fy = src["fairies"]
    for nm, x in (("red", 157), ("org", 191), ("blu", 225), ("grn", 259)):
        s[f"fy_{nm}_0"] = extract_cell(
            fy, (x, 28, 16, 16), bg_colors=m_bg, white_flood=True, strip_border_colors=red_only, pad_to=(16, 16), align="center"
        )
        s[f"fy_{nm}_1"] = extract_cell(
            fy, (x + 17, 29, 17, 16), bg_colors=m_bg, white_flood=True, strip_border_colors=red_only, pad_to=(16, 16), align="center"
        )
    s["gf_red_0"] = extract_cell(fy, (260, 51, 24, 28), bg_colors=m_bg, white_flood=True, strip_border_colors=red_only, pad_to=(24, 32))
    s["gf_red_1"] = extract_cell(fy, (285, 51, 24, 28), bg_colors=m_bg, white_flood=True, strip_border_colors=red_only, pad_to=(24, 32))
    s["gf_blu_0"] = extract_cell(fy, (165, 94, 26, 29), bg_colors=m_bg, white_flood=True, strip_border_colors=red_only, pad_to=(24, 32))
    s["gf_blu_1"] = extract_cell(fy, (190, 94, 25, 29), bg_colors=m_bg, white_flood=True, strip_border_colors=red_only, pad_to=(24, 32))
    for i, sx in enumerate((259, 266, 276, 285)):
        s[f"fy_sparkle_{i}"] = extract_cell(
            fy, (sx, 80, 10, 12), bg_colors=m_bg, white_flood=True, strip_border_colors=red_only, pad_to=(8, 8), align="center"
        )

    zd = src["zelda"]
    # Exact individual sprite cells in Zelda TC (note sleeping frame is 19px wide -> pad cleanly)
    zd_uncrown_boxes = [
        (0, 106, 18, 18, 16), (17, 106, 18, 18, 16), (35, 106, 16, 18, 16),
        (51, 106, 18, 18, 16), (68, 106, 18, 18, 16), (85, 106, 18, 18, 16),
        (102, 106, 18, 18, 16), (119, 106, 18, 18, 16), (136, 106, 18, 18, 16),
        (153, 106, 18, 18, 16), (170, 106, 18, 18, 16),
    ]
    zd_crown_boxes = [
        (0, 133, 18, 22, 16), (17, 133, 18, 22, 16), (35, 133, 16, 22, 16),
        (51, 133, 18, 22, 16), (68, 133, 18, 22, 16), (85, 133, 22, 22, 24),
        (109, 134, 17, 21, 16), (127, 134, 17, 21, 16), (144, 133, 18, 22, 16),
        (161, 133, 18, 22, 16), (179, 134, 16, 21, 16),
    ]
    for i, (zx, zy, zw, zh, pw) in enumerate(zd_uncrown_boxes):
        s[f"zl_uncrown_{i}"] = extract_cell(
            zd, (zx, zy, zw, zh), bg_colors=m_bg, white_flood=True, strip_border_colors=red_only, pad_to=(pw, 16)
        )
    for i, (zx, zy, zw, zh, pw) in enumerate(zd_crown_boxes):
        s[f"zl_crown_{i}"] = extract_cell(
            zd, (zx, zy, zw, zh), bg_colors=m_bg, white_flood=True, strip_border_colors=red_only, pad_to=(pw, 24)
        )

    ly = src["lynna"]
    s["ly_clerk_0"] = extract_cell(ly, (5, 22, 16, 18), bg_colors={(255, 255, 255)}, white_flood=True, pad_to=(16, 16))
    s["ly_clerk_1"] = extract_cell(ly, (20, 22, 16, 18), bg_colors={(255, 255, 255)}, white_flood=True, pad_to=(16, 16))
    s["ly_lady_0"] = extract_cell(ly, (45, 18, 18, 18), bg_colors={(255, 255, 255)}, white_flood=True, pad_to=(16, 16))
    s["ly_lady_1"] = extract_cell(ly, (62, 18, 18, 18), bg_colors={(255, 255, 255)}, white_flood=True, pad_to=(16, 16))
    s["ly_guard_0"] = extract_cell(ly, (95, 23, 18, 18), bg_colors={(255, 255, 255)}, white_flood=True, pad_to=(16, 16))
    s["ly_kid_0"] = extract_cell(ly, (140, 23, 15, 16), bg_colors={(255, 255, 255)}, white_flood=True, pad_to=(16, 16))
    s["ly_dog_0"] = extract_cell(ly, (179, 43, 18, 16), bg_colors={(255, 255, 255)}, white_flood=True, pad_to=(16, 16))
    s["ly_dog_1"] = extract_cell(ly, (197, 43, 16, 16), bg_colors={(255, 255, 255)}, white_flood=True, pad_to=(16, 16))
    s["ly_dog_2"] = extract_cell(ly, (214, 43, 17, 16), bg_colors={(255, 255, 255)}, white_flood=True, pad_to=(16, 16))
    s["ly_oldman_0"] = extract_cell(ly, (7, 111, 18, 18), bg_colors={(255, 255, 255)}, white_flood=True, pad_to=(16, 16))
    s["ly_oldman_1"] = extract_cell(ly, (25, 111, 18, 18), bg_colors={(255, 255, 255)}, white_flood=True, pad_to=(16, 16))
    s["ly_wizard_0"] = extract_cell(ly, (180, 103, 18, 29), bg_colors={(255, 255, 255)}, white_flood=True, pad_to=(16, 32))
    s["ly_wizard_1"] = extract_cell(ly, (197, 104, 18, 29), bg_colors={(255, 255, 255)}, white_flood=True, pad_to=(16, 32))
    s["ly_miner_0"] = extract_cell(ly, (9, 184, 17, 27), bg_colors={(255, 255, 255)}, white_flood=True, pad_to=(16, 32))

    sr = src["saria"]
    s_bg = {(0, 128, 0), (255, 0, 220)}
    for i, x in enumerate((1, 19, 35, 53)):
        s[f"sr_idle_{i}"] = extract_cell(sr, (x, 10, 16, 18), bg_colors=s_bg, pad_to=(16, 16))
    for i, x in enumerate((1, 18, 36, 53)):
        s[f"sr_walk_{i}"] = extract_cell(sr, (x, 41, 17, 18), bg_colors=s_bg, pad_to=(16, 16))
    s["sr_ocarina"] = extract_cell(sr, (480, 10, 16, 18), bg_colors=s_bg, pad_to=(16, 16))
    s["sr_sit"] = extract_cell(sr, (439, 72, 14, 18), bg_colors=s_bg, pad_to=(16, 16))

    rv = src["ravio"]
    s["rv_dn"] = extract_cell(rv, (108, 68, 16, 19), bg_colors=set(), pad_to=(16, 16))
    s["rv_up"] = extract_cell(rv, (126, 68, 15, 19), bg_colors=set(), pad_to=(16, 16))
    s["rv_lt"] = extract_cell(rv, (107, 86, 16, 20), bg_colors=set(), pad_to=(16, 16))
    s["rv_rt"] = extract_cell(rv, (126, 87, 15, 19), bg_colors=set(), pad_to=(16, 16))
    s["rv_sheerow"] = extract_cell(rv, (241, 66, 18, 16), bg_colors=set(), pad_to=(16, 16), align="center")
    # Majora's Mask is 18x16 at (241,18,19,16) - preserve exact 24x16 width in archive and crop centered 16x16 body for compact runtime slot
    s["rv_mask24"] = extract_cell(rv, (242, 17, 18, 17), bg_colors=set(), pad_to=(24, 16), align="center")
    s["rv_mask16"] = extract_cell(rv, (242, 18, 16, 16), bg_colors=set(), pad_to=(16, 16), align="center")
    s["rv_rupeebag"] = extract_cell(rv, (227, 18, 14, 16), bg_colors=set(), pad_to=(16, 16), align="center")
    s["rv_bigbag"] = extract_cell(rv, (218, 62, 21, 22), bg_colors=set(), pad_to=(24, 24), align="center")
    s["rv_bow"] = extract_cell(rv, (164, 1, 14, 16), bg_colors=set(), pad_to=(16, 16), align="center")
    s["rv_bomb"] = extract_cell(rv, (181, 3, 13, 15), bg_colors=set(), pad_to=(16, 16), align="center")
    s["rv_hammer"] = extract_cell(rv, (241, 4, 14, 15), bg_colors=set(), pad_to=(16, 16), align="center")
    s["rv_boomerang"] = extract_cell(rv, (224, 4, 12, 14), bg_colors=set(), pad_to=(16, 16), align="center")
    s["rv_firerod"] = extract_cell(rv, (165, 20, 13, 16), bg_colors=set(), pad_to=(16, 16), align="center")
    s["rv_icerod"] = extract_cell(rv, (181, 19, 13, 17), bg_colors=set(), pad_to=(16, 16), align="center")
    return s


def build_sheet_specs(sp: dict[str, Image.Image]) -> list[dict[str, Any]]:
    def split_v32(im16x32: Image.Image) -> tuple[Image.Image, Image.Image]:
        return im16x32.crop((0, 0, 16, 16)), im16x32.crop((0, 16, 16, 32))

    specs: list[dict[str, Any]] = []

    # ---- PACK 1: dragondeplatino_npcs (credit DragonDePlatino) ----
    specs.append({
        "pack": "dragondeplatino_npcs",
        "stem": "dragon_village_cast",
        "credit": "DragonDePlatino",
        "palette": "dragon7",
        "height": 64,
        "runtime_3bpp": False,
        "placements": [
            (0, 0, sp["dr_goron_4"]), (16, 0, sp["dr_goron_5"]),
            (32, 0, sp["dr_goron_0"]), (48, 0, sp["dr_goron_1"]),
            (64, 0, sp["dr_goron_8"]), (80, 0, sp["dr_goron_9"]),
            (96, 0, sp["dr_goron_10"]), (112, 0, sp["dr_goron_12"]),
            (0, 16, sp["dr_hms_0"]), (16, 16, sp["dr_hms_4"]),
            (32, 16, sp["dr_hms_5"]), (48, 16, sp["dr_hms_8"]),
            (64, 16, sp["dr_hms_10"]), (80, 16, sp["dr_hms_12"]),
            (96, 16, sp["dr_hms_14"]), (112, 16, sp["dr_hms_6"]),
            (0, 32, sp["dr_deku_0"]), (16, 32, sp["dr_deku_2"]),
            (32, 32, sp["dr_deku_4"]), (48, 32, sp["dr_deku_6"]),
            (64, 40, sp["dr_anouki_0"]), (80, 40, sp["dr_anouki_2"]),
            (96, 40, sp["dr_anouki_4"]), (112, 40, sp["dr_anouki_6"]),
        ],
    })
    specs.append({
        "pack": "dragondeplatino_npcs",
        "stem": "dragon_forest_guards",
        "credit": "DragonDePlatino",
        "palette": "dragon7",
        "height": 64,
        "runtime_3bpp": False,
        "placements": [
            (0, 0, sp["dr_kokiri_0"]), (16, 0, sp["dr_kokiri_4"]),
            (32, 0, sp["dr_kokiri_8"]), (48, 0, sp["dr_kokiri_10"]),
            (64, 0, sp["dr_kokiri_12"]), (80, 0, sp["dr_kokiri_14"]),
            (96, 0, sp["dr_kokiri_ex0"]), (112, 0, sp["dr_kokiri_ex1"]),
            (0, 16, sp["dr_skull_0"]), (16, 16, sp["dr_skull_4"]),
            (32, 16, sp["dr_skull_8"]), (48, 16, sp["dr_skull_12"]),
            (64, 16, sp["dr_guard_0"]), (80, 16, sp["dr_guard_4"]),
            (96, 16, sp["dr_guard_8"]), (112, 16, sp["dr_guard_12"]),
            (0, 32, sp["dr_spear_0"]), (16, 32, sp["dr_spear_2"]),
            (32, 32, sp["dr_spear_4"]), (48, 32, sp["dr_spear_6"]),
            (64, 40, sp["dr_peddler_0"]), (80, 40, sp["dr_peddler_2"]),
            (96, 40, sp["dr_peddler_4"]), (112, 40, sp["dr_peddler_6"]),
        ],
    })
    specs.append({
        "pack": "dragondeplatino_npcs",
        "stem": "dragon_sky_critters",
        "credit": "DragonDePlatino",
        "palette": "dragon7",
        "height": 64,
        "runtime_3bpp": False,
        "placements": [
            (0, 0, sp["dr_picori_0"]), (16, 0, sp["dr_picori_2"]),
            (32, 0, sp["dr_picori_4"]), (48, 0, sp["dr_picori_6"]),
            (64, 0, sp["dr_rito_0"]), (80, 0, sp["dr_rito_2"]),
            (96, 0, sp["dr_rito_4"]), (112, 0, sp["dr_rito_6"]),
            (0, 16, sp["dr_moblin_0"]), (16, 16, sp["dr_moblin_4"]),
            (32, 16, sp["dr_moblin_8"]), (48, 16, sp["dr_moblin_12"]),
            (64, 16, sp["dr_moblin_5"]), (80, 16, sp["dr_moblin_9"]),
            (96, 16, sp["dr_kokiri_6"]), (112, 16, sp["dr_kokiri_7"]),
            (0, 32, sp["dr_keaton_0"]), (32, 32, sp["dr_keaton_1"]),
            (64, 32, sp["dr_hms_7"]), (80, 32, sp["dr_hms_11"]),
            (96, 32, sp["dr_goron_2"]), (112, 32, sp["dr_goron_6"]),
        ],
    })

    # ---- PACK 2: mistermike_trading_props (credit Mister Mike) ----
    specs.append({
        "pack": "mistermike_trading_props",
        "stem": "mistermike_windmill_guru",
        "credit": "Mister Mike",
        "palette": "mm_windmill15",
        "height": 32,
        "runtime_3bpp": False,
        "placements": [
            (0, 0, sp["mm_sail_0"]),
            (32, 0, sp["mm_sail_1"]),
            (64, 0, sp["mm_sail_2"]),
            (96, 0, sp["mm_guru_0"]),
            (112, 0, sp["mm_guru_2"]),
            (96, 16, sp["mm_guru_4"]),
            (112, 16, sp["mm_guru_5"]),
        ],
    })
    specs.append({
        "pack": "mistermike_trading_props",
        "stem": "mistermike_village_cast",
        "credit": "Mister Mike",
        "palette": "mistermike7",
        "height": 64,
        "runtime_3bpp": False,
        "placements": [
            (0, 0, sp["mm_syrup_0"]), (16, 0, sp["mm_syrup_1"]), (32, 0, sp["mm_syrup_2"]),
            (48, 0, sp["mm_drleft_0"]), (64, 0, sp["mm_drleft_1"]),
            (80, 0, sp["mm_dekusprout_2"]), (96, 0, sp["mm_dekusprout_6"]), (112, 0, sp["mm_dekusprout_8"]),
            (0, 32, sp["mm_cucco_0"]), (16, 32, sp["mm_cucco_1"]), (32, 32, sp["mm_cucco_2"]),
            (48, 32, sp["mm_cucco_3"]), (64, 32, sp["mm_cucco_4"]),
            (80, 32, sp["mm_cat_0"]), (96, 32, sp["mm_cat_1"]), (112, 32, sp["mm_cat_2"]),
            (0, 48, sp["mm_ingo_0"]), (16, 48, sp["mm_ingo_1"]), (32, 48, sp["mm_ingo_2"]),
            (48, 48, sp["mm_ingo_4"]), (64, 48, sp["mm_ingo_6"]), (80, 48, sp["mm_ingo_7"]),
            (96, 48, sp["mm_guru_0"]), (112, 48, sp["mm_guru_1"]),
        ],
    })
    specs.append({
        "pack": "mistermike_trading_props",
        "stem": "mistermike_portals_trading",
        "credit": "Mister Mike",
        "palette": "mm_portals15",
        "height": 80,
        "runtime_3bpp": False,
        "placements": [
            (0, 0, sp["mm_portal_orange"]),
            (48, 0, sp["mm_portal_blue"]),
            (96, 0, sp["mm_mrsruul_0"]),
            (112, 0, sp["mm_mrsruul_2"]),
            (96, 24, sp["mm_capman_0"]),
            (112, 24, sp["mm_capman_2"]),
            (0, 48, sp["mm_icon_cuccodex"]), (16, 48, sp["mm_icon_lonlon_egg"]),
            (32, 48, sp["mm_icon_ghastly_doll"]), (48, 48, sp["mm_icon_iron_pot"]),
            (64, 48, sp["mm_icon_lava_soup"]), (80, 48, sp["mm_icon_goron_vase"]),
            (0, 64, sp["mm_icon_fish"]), (16, 64, sp["mm_icon_megaphone"]),
            (32, 64, sp["mm_icon_mushroom"]), (48, 64, sp["mm_icon_wooden_bird"]),
            (64, 64, sp["mm_icon_engine_grease"]), (80, 64, sp["mm_icon_phonograph"]),
            (96, 48, sp["mm_guru_tall"]),
        ],
    })

    # ---- PACK 3: gbc_lynna_fairies_saria_zelda ----
    specs.append({
        "pack": "gbc_lynna_fairies_saria_zelda",
        "stem": "gbc_fairies",
        "credit": "Mister Mike",
        "palette": "mistermike7",
        "height": 48,
        "runtime_3bpp": False,
        "placements": [
            (0, 0, sp["gf_red_0"]), (24, 0, sp["gf_red_1"]),
            (48, 0, sp["gf_blu_0"]), (72, 0, sp["gf_blu_1"]),
            (96, 0, sp["fy_red_0"]), (112, 0, sp["fy_red_1"]),
            (96, 16, sp["fy_blu_0"]), (112, 16, sp["fy_blu_1"]),
            (0, 32, sp["fy_org_0"]), (16, 32, sp["fy_org_1"]),
            (32, 32, sp["fy_grn_0"]), (48, 32, sp["fy_grn_1"]),
            (64, 36, sp["fy_sparkle_0"]), (72, 36, sp["fy_sparkle_1"]),
            (80, 36, sp["fy_sparkle_2"]), (88, 36, sp["fy_sparkle_3"]),
        ],
    })
    specs.append({
        "pack": "gbc_lynna_fairies_saria_zelda",
        "stem": "gbc_zelda",
        "credit": "Mister Mike",
        "palette": "mistermike7",
        "height": 40,
        "runtime_3bpp": False,
        "placements": [
            (0, 0, sp["zl_uncrown_0"]), (16, 0, sp["zl_uncrown_1"]),
            (32, 0, sp["zl_uncrown_2"]), (48, 0, sp["zl_uncrown_4"]),
            (64, 0, sp["zl_uncrown_6"]), (80, 0, sp["zl_uncrown_7"]),
            (96, 0, sp["zl_uncrown_8"]), (112, 0, sp["zl_uncrown_10"]),
            (0, 16, sp["zl_crown_0"]), (16, 16, sp["zl_crown_1"]),
            (32, 16, sp["zl_crown_2"]), (48, 16, sp["zl_crown_4"]),
            (64, 16, sp["zl_crown_6"]), (80, 16, sp["zl_crown_7"]),
            (96, 16, sp["zl_crown_8"]), (112, 16, sp["zl_crown_10"]),
        ],
    })
    specs.append({
        "pack": "gbc_lynna_fairies_saria_zelda",
        "stem": "gbc_lynna_citizens",
        "credit": "Darth RPG",
        "palette": "lynna15",
        "height": 48,
        "runtime_3bpp": False,
        "placements": [
            (0, 0, sp["ly_clerk_0"]), (16, 0, sp["ly_clerk_1"]),
            (32, 0, sp["ly_lady_0"]), (48, 0, sp["ly_lady_1"]),
            (64, 0, sp["ly_guard_0"]), (80, 0, sp["ly_kid_0"]),
            (96, 0, sp["ly_oldman_0"]), (112, 0, sp["ly_oldman_1"]),
            (0, 16, sp["ly_dog_0"]), (16, 16, sp["ly_dog_1"]), (32, 16, sp["ly_dog_2"]),
            (48, 16, sp["ly_wizard_0"]), (64, 16, sp["ly_wizard_1"]), (80, 16, sp["ly_miner_0"]),
        ],
    })
    specs.append({
        "pack": "gbc_lynna_fairies_saria_zelda",
        "stem": "gbc_saria_and_ravio",
        "credit": "Mister Mike, MoonSuccubus, Thunder Wool",
        "palette": "ravio_saria15",
        "height": 64,
        "runtime_3bpp": False,
        "placements": [
            (0, 0, sp["sr_idle_0"]), (16, 0, sp["sr_idle_1"]),
            (32, 0, sp["sr_idle_2"]), (48, 0, sp["sr_idle_3"]),
            (64, 0, sp["sr_walk_0"]), (80, 0, sp["sr_walk_2"]),
            (96, 0, sp["sr_ocarina"]), (112, 0, sp["sr_sit"]),
            (0, 16, sp["rv_dn"]), (16, 16, sp["rv_up"]),
            (32, 16, sp["rv_lt"]), (48, 16, sp["rv_rt"]),
            (64, 16, sp["rv_sheerow"]), (80, 16, sp["rv_rupeebag"]),
            (96, 16, sp["rv_mask24"]), (112, 32, sp["rv_bomb"]),
            (0, 32, sp["rv_bow"]), (16, 32, sp["rv_hammer"]),
            (32, 32, sp["rv_boomerang"]), (48, 32, sp["rv_firerod"]),
            (64, 32, sp["rv_icerod"]), (88, 40, sp["rv_bigbag"]),
        ],
    })

    # ---- RUNTIME 128x32 3bpp SLOT-3 PACKS ----
    # Pack 0: Windmill ($0C9) - Sails use SP6 (windmill7), Guru-Guru uses SP5 (mistermike7)!
    specs.append({
        "pack": "runtime",
        "stem": "rt_windmill_guru",
        "credit": "Mister Mike",
        "palette": "mistermike7",
        "pal5": "mistermike7",
        "pal6": "windmill7",
        "height": 32,
        "runtime_3bpp": True,
        "runtime_id": 0,
        "placements": [
            (0, 0, sp["mm_sail_0"], "windmill7"),
            (32, 0, sp["mm_sail_1"], "windmill7"),
            (64, 0, sp["mm_sail_2"], "windmill7"),
            (96, 0, sp["mm_guru_0"], "mistermike7"),
            (112, 0, sp["mm_guru_2"], "mistermike7"),
            (96, 16, sp["mm_guru_4"], "mistermike7"),
            (112, 16, sp["mm_guru_5"], "mistermike7"),
        ],
    })

    # Pack 1: Syrup Fortune Teller ($122)
    syr0_t, syr0_b = split_v32(sp["mm_syrup_0"])
    syr1_t, syr1_b = split_v32(sp["mm_syrup_1"])
    syr2_t, syr2_b = split_v32(sp["mm_syrup_2"])
    specs.append({
        "pack": "runtime",
        "stem": "rt_syrup_fortune",
        "credit": "Mister Mike",
        "palette": "mistermike7",
        "pal5": "mistermike7",
        "pal6": "windmill7",
        "height": 32,
        "runtime_3bpp": True,
        "runtime_id": 1,
        "placements": [
            (0, 0, syr0_t), (0, 16, syr0_b),
            (16, 0, syr1_t), (16, 16, syr1_b),
            (32, 0, syr2_t), (32, 16, syr2_b),
            (48, 0, sp["mm_icon_mushroom"]),
            (64, 0, sp["mm_icon_phonograph"]),
            (80, 0, sp["mm_icon_lava_soup"]),
            (96, 0, sp["mm_icon_ghastly_doll"]),
            (112, 0, sp["mm_icon_lonlon_egg"]),
            (48, 16, sp["mm_icon_cuccodex"]),
            (64, 16, sp["mm_icon_wooden_bird"]),
            (80, 16, sp["mm_icon_megaphone"]),
            (96, 16, sp["mm_icon_fish"]),
            (112, 16, sp["mm_icon_goron_vase"]),
        ],
    })

    # Pack 2: Abyss Fairy Fountain ($114, $115, $116, OW $50)
    specs.append({
        "pack": "runtime",
        "stem": "rt_fairy_fountain",
        "credit": "Mister Mike",
        "palette": "mistermike7",
        "pal5": "mistermike7",
        "pal6": "mistermike7",
        "height": 32,
        "runtime_3bpp": True,
        "runtime_id": 2,
        "placements": [
            (0, 0, sp["gf_red_0"]),
            (24, 0, sp["gf_red_1"]),
            (48, 0, sp["gf_blu_0"]),
            (72, 0, sp["gf_blu_1"]),
            (96, 0, sp["fy_red_0"]),
            (112, 0, sp["fy_red_1"]),
            (96, 16, sp["fy_blu_0"]),
            (112, 16, sp["fy_sparkle_0"]),
            (120, 16, sp["fy_sparkle_1"]),
            (112, 24, sp["fy_sparkle_2"]),
            (120, 24, sp["fy_sparkle_3"]),
        ],
    })

    # Pack 3: Argue Bros ($0F4, $0F5)
    drl0_t, drl0_b = split_v32(sp["mm_drleft_0"])
    drl1_t, drl1_b = split_v32(sp["mm_drleft_1"])
    specs.append({
        "pack": "runtime",
        "stem": "rt_argue_bros",
        "credit": "Mister Mike",
        "palette": "mistermike7",
        "pal5": "mistermike7",
        "pal6": "dragon7",
        "height": 32,
        "runtime_3bpp": True,
        "runtime_id": 3,
        "placements": [
            (0, 0, sp["mm_ingo_0"]),
            (16, 0, sp["mm_ingo_4"]),
            (32, 0, sp["mm_ingo_5"]),
            (48, 0, sp["mm_ingo_6"]),
            (64, 0, drl0_t), (64, 16, drl0_b),
            (80, 0, drl1_t), (80, 16, drl1_b),
            (96, 0, sp["mm_ingo_2"]),
            (112, 0, sp["mm_icon_megaphone"]),
            (0, 16, sp["mm_ingo_1"]),
            (16, 16, sp["mm_ingo_3"]),
            (32, 16, sp["mm_guru_0"]),
            (48, 16, sp["mm_guru_2"]),
            (96, 16, sp["mm_icon_phonograph"]),
            (112, 16, sp["mm_icon_engine_grease"]),
        ],
    })

    # Pack 4: OW & Cave DragonDePlatino Cast (Row 0-1 $C0..$DF safe alongside Darknut $E0..$FF)
    deku0_t, deku0_b = split_v32(sp["dr_deku_0"])
    deku4_t, deku4_b = split_v32(sp["dr_deku_4"])
    specs.append({
        "pack": "runtime",
        "stem": "rt_ow_dragon_cast",
        "credit": "DragonDePlatino",
        "palette": "dragon7",
        "pal5": "mistermike7",
        "pal6": "dragon7",
        "height": 32,
        "runtime_3bpp": True,
        "runtime_id": 4,
        "placements": [
            (0, 0, sp["dr_goron_0"]),
            (16, 0, sp["dr_goron_4"]),
            (32, 0, sp["dr_goron_8"]),
            (48, 0, sp["dr_goron_10"]),
            (64, 0, deku0_b),
            (80, 0, deku4_b),
            (96, 0, sp["dr_hms_4"]),
            (112, 0, sp["dr_hms_8"]),
            (0, 16, sp["dr_hms_0"]),
            (16, 16, deku0_t),
            (32, 16, sp["dr_anouki_0"].crop((0, 8, 16, 24))),
            (48, 16, sp["dr_anouki_4"].crop((0, 8, 16, 24))),
            (64, 16, sp["dr_kokiri_4"]),
            (80, 16, sp["dr_guard_4"]),
            (96, 16, sp["dr_picori_0"]),
            (112, 16, sp["dr_rito_2"]),
        ],
    })

    # Pack 5: OW Animals & Villagers (Row 0-1 $C0..$DF safe)
    specs.append({
        "pack": "runtime",
        "stem": "rt_ow_animals_cast",
        "credit": "Mister Mike, Darth RPG, DragonDePlatino",
        "palette": "mistermike7",
        "pal5": "mistermike7",
        "pal6": "lynna7",
        "height": 32,
        "runtime_3bpp": True,
        "runtime_id": 5,
        "placements": [
            (0, 0, sp["mm_cucco_0"], "mistermike7"),
            (16, 0, sp["mm_cucco_1"], "mistermike7"),
            (32, 0, sp["mm_cucco_4"], "mistermike7"),
            (48, 0, sp["ly_dog_0"], "lynna7"),
            (64, 0, sp["ly_dog_1"], "lynna7"),
            (80, 0, sp["mm_cat_0"], "mistermike7"),
            (96, 0, sp["ly_kid_0"], "lynna7"),
            (112, 0, sp["ly_clerk_0"], "lynna7"),
            (0, 16, sp["mm_cucco_2"], "mistermike7"),
            (16, 16, sp["mm_cucco_3"], "mistermike7"),
            (32, 16, sp["ly_dog_2"], "lynna7"),
            (48, 16, sp["mm_cat_1"], "mistermike7"),
            (64, 16, sp["mm_cat_2"], "mistermike7"),
            (80, 16, sp["dr_picori_4"], "mistermike7"),
            (96, 16, sp["dr_kokiri_4"], "mistermike7"),
            (112, 16, sp["dr_skull_4"], "mistermike7"),
        ],
    })

    # Pack 6: Indoor Town / Houses / Shops ($BB, $B5, $28, $1F, $D7, $E3)
    # SP5 = mistermike7 (Cat, DrLeft, OldMan, SmallFairy, LynnaClerk, Prop)
    # SP6 = ravio7      (Ravio Shopkeeper, Saria, Majora's Mask, Bomb, BombShopGuard)
    specs.append({
        "pack": "runtime",
        "stem": "rt_indoor_town",
        "credit": "Thunder Wool, Mister Mike, Darth RPG, DragonDePlatino",
        "palette": "mistermike7",
        "pal5": "mistermike7",
        "pal6": "ravio7",
        "height": 32,
        "runtime_3bpp": True,
        "runtime_id": 6,
        "placements": [
            (0, 0, sp["mm_cat_0"], "mistermike7"),          # $C0 Cat 0 [SP5]
            (16, 0, sp["mm_cat_1"], "mistermike7"),         # $C2 Cat 1 [SP5]
            (32, 0, drl0_t, "mistermike7"),                 # $C4 Dr.Left top [SP5]
            (32, 16, drl0_b, "mistermike7"),                # $E4 Dr.Left bottom [SP5]
            (48, 0, sp["sr_idle_0"], "ravio7"),             # $C6 Saria ($1F) [SP6]
            (64, 0, sp["ly_oldman_0"], "mistermike7"),      # $C8 OldMan/Scholar ($28) [SP5]
            (80, 0, sp["dr_hms_4"], "ravio7"),              # $CA Happy Mask Salesman ($E8 indoors, co-resident in $11F) [SP6]
            (96, 0, sp["mm_icon_goron_vase"], "mistermike7"), # $CC Prop [SP5]
            (112, 0, sp["dr_guard_4"], "ravio7"),           # $CE BombShopGuard [SP6]
            # High half ($E0..$FF, safe solo-upload in Room $123 where Puffstool uses $C0..$D4):
            (0, 16, sp["rv_dn"], "ravio7"),                 # $E0 Ravio Shopkeeper ($BB) [SP6]
            (16, 16, sp["rv_lt"], "ravio7"),                # $E2 Ravio Side [SP6]
            # (32, 16) = $E4 Dr.Left bottom
            (48, 16, sp["fy_red_0"], "mistermike7"),        # $E6 Small Fairy 0 ($E3) [SP5]
            (64, 16, sp["fy_red_1"], "mistermike7"),        # $E8 Small Fairy 1 ($E3) [SP5]
            (80, 16, sp["rv_mask16"], "ravio7"),            # $EA Majora's Mask prop [SP6]
            (96, 16, sp["ly_clerk_0"], "mistermike7"),      # $EC Lynna Clerk ($BB alt) [SP5]
            (112, 16, sp["rv_bomb"], "ravio7"),             # $EE Bomb Shop Prop [SP6]
        ],
    })

    # Pack 7: Showcase / Variant Cast (SP5 = mistermike7, SP6 = dragon7)
    specs.append({
        "pack": "runtime",
        "stem": "rt_showcase_variants",
        "credit": "DragonDePlatino, Mister Mike, MoonSuccubus, Thunder Wool",
        "palette": "dragon7",
        "pal5": "mistermike7",
        "pal6": "dragon7",
        "height": 32,
        "runtime_3bpp": True,
        "runtime_id": 7,
        "placements": [
            (0, 0, sp["zl_uncrown_0"], "mistermike7"),
            (16, 0, sp["sr_ocarina"], "mistermike7"),
            (32, 0, sp["mm_syrup_2"].crop((0, 8, 16, 24)), "mistermike7"),
            (48, 0, sp["rv_sheerow"], "mistermike7"),
            (64, 0, sp["dr_kokiri_4"], "dragon7"),
            (80, 0, sp["dr_skull_4"], "dragon7"),
            (96, 0, sp["dr_rito_2"], "dragon7"),
            (112, 0, sp["dr_moblin_4"], "dragon7"),
            (0, 16, sp["dr_guard_4"], "dragon7"),
            (16, 16, sp["dr_picori_0"], "dragon7"),
            (32, 16, sp["dr_anouki_0"].crop((0, 8, 16, 24)), "dragon7"),
            (48, 16, sp["dr_hms_4"], "dragon7"),
            (64, 16, sp["dr_keaton_0"].crop((0, 8, 32, 24)), "dragon7"),
            (96, 16, sp["mm_cat_0"], "mistermike7"),
            (112, 16, sp["mm_cucco_0"], "mistermike7"),
        ],
    })

    return specs


def emit_pack_files(spec: dict[str, Any], grid: list[list[int]]) -> dict[str, Any]:
    pack_dir = OUT_ROOT / spec["pack"]
    pack_dir.mkdir(parents=True, exist_ok=True)
    stem = spec["stem"]
    pal_name = spec["palette"]
    pal16 = palette_16_rgb(pal_name)
    pal_bytes = palette_16_bytes(pal_name)
    bin4_bytes = encode_4bpp_sheet(grid)

    png_p = pack_dir / f"{stem}_editable.png"
    bin_p = pack_dir / f"{stem}_yaze_4bpp.bin"
    pal_p = pack_dir / f"{stem}_yaze_palette.pal"
    write_yaze_editable_png(png_p, grid, pal16)
    bin_p.write_bytes(bin4_bytes)
    pal_p.write_bytes(pal_bytes)

    meta: dict[str, Any] = {
        "pack": spec["pack"],
        "stem": stem,
        "credit": spec["credit"],
        "palette": pal_name,
        "height": spec["height"],
        "editable_png": str(png_p.relative_to(REPO_ROOT)),
        "yaze_4bpp_bin": str(bin_p.relative_to(REPO_ROOT)),
        "yaze_palette_pal": str(pal_p.relative_to(REPO_ROOT)),
        "bin_sha256": hashlib.sha256(bin4_bytes).hexdigest(),
        "pal_sha256": hashlib.sha256(pal_bytes).hexdigest(),
    }

    if spec.get("runtime_3bpp"):
        txt_p = pack_dir / f"{stem}.txt"
        lz2_p = pack_dir / f"{stem}.lz2"
        txt_str = sheet_codec.grid_to_text([[min(7, v) for v in row] for row in grid])
        raw3 = sheet_codec.grid_to_sheet([[min(7, v) for v in row] for row in grid])
        comp = lz2.compress(raw3)
        dec, consumed = lz2.decompress(comp)
        if dec != raw3 or consumed != len(comp):
            raise RuntimeError(f"LZ2 self-check failed for {stem}")
        txt_p.write_text(txt_str, encoding="utf-8")
        lz2_p.write_bytes(comp)
        meta["runtime_id"] = spec["runtime_id"]
        meta["pal5"] = spec["pal5"]
        meta["pal6"] = spec["pal6"]
        meta["txt"] = str(txt_p.relative_to(REPO_ROOT))
        meta["lz2"] = str(lz2_p.relative_to(REPO_ROOT))
        meta["lz2_bytes"] = len(comp)
        meta["raw3_sha256"] = hashlib.sha256(raw3).hexdigest()
        meta["lz2_sha256"] = hashlib.sha256(comp).hexdigest()

    return meta


def generate_data_asm(manifest_items: list[dict[str, Any]]) -> None:
    """Emit Core/Generated/abyss_gbc_npcs_data.asm strictly placed in Bank $74."""
    rt_items = sorted(
        [m for m in manifest_items if m.get("runtime_3bpp") or "runtime_id" in m],
        key=lambda m: m["runtime_id"],
    )
    lines = [
        "; Auto-generated by Scripts/Generate/build_abyss_gbc_npcs.py -- DO NOT EDIT MANUALLY",
        "; Credits: DragonDePlatino, Mister Mike, Darth RPG, MoonSuccubus, Thunder Wool",
        "; Strictly confined to Bank $74 ($748000+).",
        "",
        "AbyssGbcNpc_PackPtrs:",
    ]
    for m in rt_items:
        lines.append(f"  dl AbyssGbcNpc_Pack_{m['runtime_id']}_{m['stem']} ; {m['lz2_bytes']} bytes")

    lines.append("")
    lines.append("AbyssGbcNpc_PackPal5Id:")
    pal_ids = {"dragon7": 0, "mistermike7": 1, "windmill7": 2, "ravio7": 3, "lynna7": 4}
    lines.append("  db " + ", ".join(f"${pal_ids[m['pal5']]:02X}" for m in rt_items))
    lines.append("AbyssGbcNpc_PackPal6Id:")
    lines.append("  db " + ", ".join(f"${pal_ids[m['pal6']]:02X}" for m in rt_items))

    lines.append("")
    lines.append("; 7-color BGR555 palette table (each entry = 7 words = 14 bytes, C1..C7)")
    lines.append("AbyssGbcNpc_Pal7Tables:")
    for pname in ("dragon7", "mistermike7", "windmill7", "ravio7", "lynna7"):
        words = [rgb_to_bgr555(c) for c in RUNTIME_PALETTES_RGB[pname]]
        lines.append(f"  ; {pname}\n  dw " + ", ".join(f"${w:04X}" for w in words))

    lines.append("")
    for m in rt_items:
        lines.append(f"AbyssGbcNpc_Pack_{m['runtime_id']}_{m['stem']}:")
        lines.append(f"  incbin \"{m['lz2']}\"")
    lines.append("")
    DATA_ASM.parent.mkdir(parents=True, exist_ok=True)
    DATA_ASM.write_text("\n".join(lines), encoding="utf-8")


def render_proof_boards(
    scratch_dir: Path, gbc_dir: Path, out_dir: Path, live_shot: Path | None = None
) -> tuple[Path, Path]:
    """Render abyss_gbc_npcs_palette_anatomy.png and abyss_gbc_npcs_proof_board.png."""
    src = load_sources(scratch_dir, gbc_dir)
    sp = extract_named_sprites(src)

    out_dir.mkdir(parents=True, exist_ok=True)
    pal_png = out_dir / "abyss_gbc_npcs_palette_anatomy.png"
    proof_png = out_dir / "abyss_gbc_npcs_proof_board.png"

    pal_w, pal_h = 980, 620
    im_pal = Image.new("RGBA", (pal_w, pal_h), (18, 20, 30, 255))
    dp = ImageDraw.Draw(im_pal)
    dp.text((16, 12), "Eon Abyss GBC NPCs - Palette Anatomy (SP5/SP6 Low 3bpp Slots, 1:1 Source RGB -> BGR555)", fill=(240, 244, 255, 255))
    dp.text((16, 30), "Invariants: C0=Transparent, C1..C7=3bpp NPC Slot, C9..C15 untouched (Sword/Shield/Gloves), DW_SP1..4 untouched.", fill=(165, 180, 210, 255))

    y_cur = 58
    for pname, cols in RUNTIME_PALETTES_RGB.items():
        dp.rectangle([14, y_cur, pal_w - 14, y_cur + 96], fill=(28, 32, 46, 255), outline=(65, 75, 105, 255))
        dp.text((24, y_cur + 8), f"Palette: {pname} (C1..C7 BGR555)", fill=(251, 191, 36, 255))
        for idx, rgb in enumerate(cols, start=1):
            w15 = rgb_to_bgr555(rgb)
            srgb = bgr555_to_rgb(w15)
            bx = 24 + (idx - 1) * 132
            by = y_cur + 30
            dp.rectangle([bx, by, bx + 42, by + 38], fill=(rgb[0], rgb[1], rgb[2], 255), outline=(220, 225, 240, 255))
            dp.rectangle([bx + 44, by, bx + 86, by + 38], fill=(srgb[0], srgb[1], srgb[2], 255), outline=(140, 220, 160, 255))
            dp.text((bx, by + 42), f"C{idx} ${w15:04X}", fill=(225, 232, 245, 255))
            dp.text((bx + 62, by + 42), f"{rgb}", fill=(140, 155, 185, 255))
        y_cur += 108
    im_pal.save(pal_png)

    showcase = [
        ("Guru-Guru (Mister Mike)", sp["mm_guru_0"], sp["mm_guru_2"], "mistermike7", "mistermike7", "rt_windmill_guru (SP5)"),
        ("Windmill Sail (Mister Mike)", sp["mm_sail_0"], sp["mm_sail_1"], "windmill7", "windmill7", "rt_windmill_guru (SP6)"),
        ("Syrup (Mister Mike)", sp["mm_syrup_0"].crop((0, 8, 16, 32)), sp["mm_syrup_1"].crop((0, 8, 16, 32)), "mistermike7", "mistermike7", "rt_syrup_fortune (SP5)"),
        ("Great Fairy (Mister Mike)", sp["gf_red_0"], sp["gf_blu_0"], "mistermike7", "mistermike7", "rt_fairy_fountain (SP5)"),
        ("Goron (DragonDePlatino)", sp["dr_goron_0"], sp["dr_goron_10"], "dragon7", "dragon7", "rt_ow_dragon_cast (SP6)"),
        ("Mask Salesman (Dragon)", sp["dr_hms_4"], sp["dr_hms_8"], "dragon7", "dragon7", "rt_ow_dragon_cast (SP6)"),
        ("Deku Scrub (Dragon)", sp["dr_deku_0"].crop((0, 8, 16, 32)), sp["dr_deku_4"].crop((0, 8, 16, 32)), "dragon7", "dragon7", "rt_ow_dragon_cast (SP6)"),
        ("Cucco & Dog (MM/Darth)", sp["mm_cucco_0"], sp["ly_dog_0"], "mistermike7", "lynna7", "rt_ow_animals_cast (SP5/6)"),
        ("Ingo & DrLeft (MM)", sp["mm_ingo_4"], sp["mm_drleft_0"].crop((0, 8, 16, 32)), "mistermike7", "mistermike7", "rt_argue_bros (SP5)"),
        ("Ravio & Saria (TW/MM)", sp["rv_dn"], sp["sr_idle_0"], "ravio7", "ravio7", "rt_indoor_town (SP6)"),
        ("Zelda & Keaton (MM/Dr)", sp["zl_crown_0"].crop((0, 8, 16, 24)), sp["dr_keaton_0"].crop((0, 8, 32, 24)), "mistermike7", "dragon7", "rt_showcase_variants (SP5/6)"),
        ("Anouki/Guard/Skull/Rito", sp["dr_anouki_0"].crop((0, 8, 16, 24)), sp["dr_guard_4"], "dragon7", "dragon7", "rt_showcase_variants (SP6)"),
    ]
    pw, ph = 1120, 96 + len(showcase) * 76 + (520 if live_shot else 0)
    im_pr = Image.new("RGBA", (pw, ph), (16, 18, 28, 255))
    drw = ImageDraw.Draw(im_pr)
    drw.text((16, 10), "Lane 9 Proof Board - 1x & 4x Literal Source vs Packed 3bpp Runtime Kits (Eon Abyss GBC NPCs)", fill=(245, 248, 255, 255))
    drw.text((16, 28), "Credits: DragonDePlatino | Mister Mike | Darth RPG | MoonSuccubus | Thunder Wool", fill=(160, 210, 255, 255))
    drw.text((20, 56), "Character / Credit", fill=(251, 191, 36, 255))
    drw.text((260, 56), "Source 1x", fill=(251, 191, 36, 255))
    drw.text((380, 56), "Source 4x", fill=(251, 191, 36, 255))
    drw.text((570, 56), "Packed 3bpp 4x (SNES BGR555)", fill=(251, 191, 36, 255))
    drw.text((790, 56), "Alt / Pose 2 4x", fill=(251, 191, 36, 255))

    def pack_preview(im_src: Image.Image, pname: str) -> Image.Image:
        pal_list = palette_16_rgb(pname)
        g = quantize_sprite_indices(im_src, pal_list, max_idx=7)
        res = Image.new("RGBA", im_src.size, (0, 0, 0, 0))
        rpx = res.load()
        for yy in range(im_src.height):
            for xx in range(im_src.width):
                idx = g[yy][xx]
                if idx:
                    rgb = bgr555_to_rgb(rgb_to_bgr555(pal_list[idx]))
                    rpx[xx, yy] = (rgb[0], rgb[1], rgb[2], 255)
        return res

    def paste_scaled(dst: Image.Image, src_im: Image.Image, x: int, y: int, scale: int, max_h: int = 64) -> None:
        w, h = src_im.size
        sw, sh = w * scale, h * scale
        if sh > max_h:
            factor = max_h / h
            sw, sh = max(1, int(w * factor)), max_h
        resized = src_im.resize((sw, sh), Image.NEAREST)
        for cy in range(0, sh, 8):
            for cx in range(0, sw, 8):
                c = (44, 50, 70, 255) if ((cx // 8 + cy // 8) % 2 == 0) else (30, 34, 50, 255)
                drw.rectangle([x + cx, y + cy, min(x + sw, x + cx + 8) - 1, min(y + sh, y + cy + 8) - 1], fill=c)
        dst.alpha_composite(resized, (x, y))

    for i, (label, f0, f1, p0name, p1name, rt_desc) in enumerate(showcase):
        ry = 80 + i * 76
        drw.rectangle([12, ry - 4, pw - 12, ry + 68], fill=(24, 27, 40, 255), outline=(48, 56, 82, 255))
        drw.text((20, ry + 20), label, fill=(235, 240, 252, 255))
        paste_scaled(im_pr, f0, 260, ry + 18, 1)
        paste_scaled(im_pr, f1, 304, ry + 18, 1)
        paste_scaled(im_pr, f0, 380, ry, 4)
        paste_scaled(im_pr, pack_preview(f0, p0name), 570, ry, 4)
        paste_scaled(im_pr, pack_preview(f1, p1name), 790, ry, 4)
        drw.text((925, ry + 14), rt_desc, fill=(150, 175, 210, 255))

    if live_shot and live_shot.is_file():
        ly = 88 + len(showcase) * 76
        drw.text((16, ly), "Live Headless Mesen2 Eon Abyss Composite (beside GBC Link):", fill=(74, 222, 128, 255))
        shot = Image.open(live_shot).convert("RGBA")
        # Scale up to fit neatly if 256x224 or already composited
        if shot.width <= 512:
            shot = shot.resize((shot.width * 2, shot.height * 2), Image.NEAREST)
        im_pr.alpha_composite(shot.crop((0, 0, min(pw - 32, shot.width), min(480, shot.height))), (16, ly + 22))

    im_pr.save(proof_png)
    return pal_png, proof_png


def run_build(scratch_dir: Path, gbc_dir: Path) -> list[dict[str, Any]]:
    src = load_sources(scratch_dir, gbc_dir)
    sp = extract_named_sprites(src)
    specs = build_sheet_specs(sp)
    manifest_items: list[dict[str, Any]] = []
    for spec in specs:
        grid = compose_sheet_grid(spec)
        manifest_items.append(emit_pack_files(spec, grid))
    manifest_path = OUT_ROOT / "manifest.json"
    manifest_path.write_text(json.dumps({"packs": manifest_items}, indent=2) + "\n", encoding="utf-8")
    generate_data_asm(manifest_items)
    return manifest_items


def run_from_png() -> list[dict[str, Any]]:
    manifest_path = OUT_ROOT / "manifest.json"
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    items = data["packs"]
    updated: list[dict[str, Any]] = []
    for m in items:
        png_p = REPO_ROOT / m["editable_png"]
        grid, pal16 = read_yaze_editable_png(png_p)
        bin_p = REPO_ROOT / m["yaze_4bpp_bin"]
        pal_p = REPO_ROOT / m["yaze_palette_pal"]
        bin4 = encode_4bpp_sheet(grid)
        pal_b = b"".join(struct.pack("<H", rgb_to_bgr555(c)) for c in pal16[:16])
        bin_p.write_bytes(bin4)
        pal_p.write_bytes(pal_b)
        m2 = dict(m)
        m2["bin_sha256"] = hashlib.sha256(bin4).hexdigest()
        m2["pal_sha256"] = hashlib.sha256(pal_b).hexdigest()
        if "txt" in m:
            txt_p = REPO_ROOT / m["txt"]
            lz2_p = REPO_ROOT / m["lz2"]
            grid3 = [[min(7, v) for v in row] for row in grid]
            txt_p.write_text(sheet_codec.grid_to_text(grid3), encoding="utf-8")
            raw3 = sheet_codec.grid_to_sheet(grid3)
            comp = lz2.compress(raw3)
            lz2_p.write_bytes(comp)
            m2["lz2_bytes"] = len(comp)
            m2["raw3_sha256"] = hashlib.sha256(raw3).hexdigest()
            m2["lz2_sha256"] = hashlib.sha256(comp).hexdigest()
        updated.append(m2)
    manifest_path.write_text(json.dumps({"packs": updated}, indent=2) + "\n", encoding="utf-8")
    generate_data_asm(updated)
    return updated


def run_check() -> None:
    manifest_path = OUT_ROOT / "manifest.json"
    if not manifest_path.is_file():
        raise AssertionError(f"Missing manifest: {manifest_path}")
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    packs = data["packs"]
    if len(packs) < 18:
        raise AssertionError(f"Expected >=18 sheets across 3+runtime packs, got {len(packs)}")
    for m in packs:
        png_p = REPO_ROOT / m["editable_png"]
        bin_p = REPO_ROOT / m["yaze_4bpp_bin"]
        pal_p = REPO_ROOT / m["yaze_palette_pal"]
        grid, _pal16 = read_yaze_editable_png(png_p)
        raw_im = Image.open(png_p)
        px = raw_im.load()
        h = len(grid)
        for i in range(16):
            if (int(px[i * 8, h]) & 0x0F) != i:
                raise AssertionError(f"{png_p}: swatch strip index {i} mismatch")
        if hashlib.sha256(encode_4bpp_sheet(grid)).hexdigest() != m["bin_sha256"]:
            raise AssertionError(f"{bin_p}: 4bpp hash mismatch vs editable PNG")
        if hashlib.sha256(bin_p.read_bytes()).hexdigest() != m["bin_sha256"]:
            raise AssertionError(f"{bin_p}: file hash mismatch")
        if len(pal_p.read_bytes()) != 32:
            raise AssertionError(f"{pal_p}: expected 32-byte palette")
        if "txt" in m:
            grid3 = sheet_codec.text_to_grid((REPO_ROOT / m["txt"]).read_text(encoding="utf-8"))
            if grid3 != [[min(7, v) for v in row] for row in grid]:
                raise AssertionError(f"{m['txt']}: 3bpp txt differs from PNG")
            comp = (REPO_ROOT / m["lz2"]).read_bytes()
            dec, consumed = lz2.decompress(comp)
            if consumed != len(comp) or dec != sheet_codec.grid_to_sheet(grid3):
                raise AssertionError(f"{m['lz2']}: LZ2 decode mismatch")
    if not DATA_ASM.is_file():
        raise AssertionError(f"Missing {DATA_ASM}")
    print(f"build_abyss_gbc_npcs.py --check: PASS ({len(packs)} sheets, runtime 3bpp LZ2 + Yaze 4bpp verified)")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scratch", type=Path, default=DEFAULT_SCRATCH)
    parser.add_argument("--gbc-dir", type=Path, default=DEFAULT_GBC_DIR)
    parser.add_argument("--from-png", action="store_true")
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--proof-boards", action="store_true")
    parser.add_argument("--proof-out", type=Path, default=DEFAULT_SCRATCH)
    parser.add_argument("--live-shot", type=Path, default=None)
    args = parser.parse_args()

    if args.check:
        run_check()
        return 0
    if args.from_png:
        items = run_from_png()
        print(f"Re-imported {len(items)} Yaze-editable sheets from PNG.")
        return 0
    if args.proof_boards:
        pal_p, proof_p = render_proof_boards(args.scratch, args.gbc_dir, args.proof_out, args.live_shot)
        print(f"Wrote proof boards: {pal_p}, {proof_p}")
        return 0

    items = run_build(args.scratch, args.gbc_dir)
    print(f"Exported {len(items)} sheets + runtime 3bpp LZ2 kits to {OUT_ROOT} and {DATA_ASM}.")
    run_check()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

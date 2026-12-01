#!/usr/bin/env python3
"""Add two animated bow waves to the existing three-frame molten BG sheet."""
from pathlib import Path

import lz2
import sheet_codec

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "Data/graphics/editable/mc_kits/shrine_power_earth_boulders/shrine_power_lava_anim.txt"
OUTPUT = ROOT / "Data/dungeons/d6_goron_mines/lava_wake.lz2"

# Six chars for a 24x16 crest, six for its transpose. The other four are the lava floor.
TILES = (0, 1, 2, 3, 4, 5, 10, 11, 12, 13, 14, 15)


def build():
    grid = sheet_codec.text_to_grid(SOURCE.read_text())
    for frame in range(3):
        row = frame * 8
        for y in range(16):
            for x in range(24):
                # Rounded, double-lipped bow with a dark trough and broken trailing foam.
                bow = 19 - ((y * 2 - 15) ** 2 // 16) + (1 if (y + frame) % 6 < 2 else 0)
                depth = bow - x
                source = grid[row + y % 8][(6 + (y // 8) * 2 + (x // 8) % 2) * 8 + x % 8]
                color = {0: 6, 1: 7, 2: 7, 3: 5, 4: 2, 5: 1}.get(depth, source)
                if 8 <= depth <= 9 and (y + frame * 2) % 9 < 6:
                    color = 6
                for dx, dy, width, offset in ((x, y, 3, 0), (y, x, 2, 6)):
                    tile = TILES[offset + (dy // 8) * width + dx // 8]
                    grid[row + dy % 8][tile * 8 + dx % 8] = color
    return lz2.compress(bytes(sheet_codec.grid_to_sheet(grid)))


if __name__ == "__main__":
    OUTPUT.write_bytes(build())

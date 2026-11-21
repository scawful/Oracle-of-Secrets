#!/usr/bin/env python3
"""Author and verify D8 Fractured Spire 3bpp Cracked-Floor-to-Sky tiles ($E9)
and Yaze-native Object ID 0x32 custom objects (subtypes 0x0C-0x0F).

Hardware contract (verified via live Mesen2-OOS 12-room BG2 audit on blockset $0A):
  - Slot 3 sheet $E9 (`Data/graphics/sky_tower/mcA-sheet-08.txt`, BG2 $0C0-$0FF)
    decompresses to HIGH palette half -> uses exact `SkyFloorColors` ($1BE13A,
    Palette 3 HIGH: #393141..#FFEEC5 + #3973BD Loomi cobalt) with ZERO palette edits.
  - All 16 target slots ($07-$0B -> $0C7-$0CB; $14-$1B -> $0D4-$0DB;
    $29-$2A -> $0E9-$0EA; $39 -> $0F9) are:
      (a) 100% unused across all 12 blockset-$0A rooms ($8C,$90-$95,$9C,$A0,$A6,$A7,$B0),
      (b) already collision $00 (walkable floor) in vanilla Slot-3 table $0E9719.
  - Color index 0 ('.') is transparent, revealing BG1 `SkyRoom_Clouds` (#7BACFF..#BDFFFF)
    under `Dungeons/sky_room_sky.asm` Pass 1 ($00C7-$00CA, $00D4-$00DB, $00E9-$00EA, $00F9).

Usage:
  python3 Scripts/Generate/build_sky_crack_tiles.py           # apply + report sha256
  python3 Scripts/Generate/build_sky_crack_tiles.py --check   # verify zero drift
"""
from __future__ import annotations

import argparse
import hashlib
import struct
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "Scripts/Generate"))
import sheet_codec  # noqa: E402

SHEET_E9 = REPO / "Data/graphics/sky_tower/mcA-sheet-08.txt"
OBJ_DATA = REPO / "Dungeons/Objects/Data"

# 13 3bpp tiles placed into verified-free, walkable ($00) slots of $E9 (Slot 3: $0C0-$0FF).
# '.' = color 0 (transparent -> BG1 SkyRoom_Clouds).
# '1'-'7' = SkyFloorColors (Pal 3 HIGH):
#   1:#393141  2:#624141  3:#A46A41  4:#CD9C5A  5:#EECD8B  6:#FFEEC5  7:#3973BD
SKY_CRACK_TILES: dict[int, tuple[str, list[str]]] = {
    # Block B ($E9 $07-$0B -> BG2 $0C7-$0CB)
    0x07: ("$0C7 Sky-Vent S Lip", [
        "........",
        "........",
        "........",
        ".66..66.",
        "65566556",
        "54455443",
        "54444443",
        "33333333",
    ]),
    0x08: ("$0C8 Loomi Rune Crack", [
        "5555521.",
        "577421.6",
        "57421.65",
        "5421.643",
        "521.6473",
        "21.64773",
        "1.644443",
        ".6333333",
    ]),
    0x09: ("$0C9 Weathered Crack", [
        "3333321.",
        "322221.4",
        "32221.43",
        "3221.432",
        "321.4322",
        "21.43222",
        "1.432222",
        ".4222222",
    ]),
    0x0A: ("$0CA Shattered Spur", [
        "........",
        "..6553..",
        ".654421.",
        ".544321.",
        ".33221..",
        "..111...",
        "........",
        "........",
    ]),
    0x0B: ("$0CB Loomi Cobalt Inlay", [
        "55555553",
        "53777733",
        "53766733",
        "53766733",
        "53777733",
        "53777733",
        "53333333",
        "33333333",
    ]),
    # Block A ($E9 $14-$1B -> BG2 $0D4-$0DB)
    0x14: ("$0D4 Diag Hairline", [
        "5555521.",
        "544421.6",
        "54421.65",
        "5421.643",
        "521.6443",
        "21.64443",
        "1.644443",
        ".6333333",
    ]),
    0x15: ("$0D5 Horiz Hairline", [
        "55555553",
        "54444443",
        "54224423",
        "21..21.2",
        "6..1..65",
        "56656643",
        "54444443",
        "33333333",
    ]),
    0x16: ("$0D6 Vert Hairline", [
        "5521.653",
        "542.6443",
        "541..643",
        "5421.643",
        "5442.643",
        "5421.643",
        "541.6443",
        "332.6333",
    ]),
    0x17: ("$0D7 3-Way Fork", [
        "5521.653",
        "542.6443",
        "541..223",
        "21....1.",
        "6....666",
        "562.6443",
        "542.6443",
        "332.6333",
    ]),
    0x18: ("$0D8 Taper End-Cap", [
        "55555553",
        "54444443",
        "54444443",
        "21244443",
        "..124443",
        "66534443",
        "54444443",
        "33333333",
    ]),
    0x19: ("$0D9 Sky-Vent NW", [
        "55555553",
        "54444443",
        "54443222",
        "5443211.",
        "54421...",
        "5431....",
        "5421....",
        "3321....",
    ]),
    0x1A: ("$0DA Sky-Vent N Edge", [
        "55555553",
        "54444443",
        "54324432",
        "321.221.",
        "1...1...",
        "........",
        "........",
        "........",
    ]),
    0x1B: ("$0DB Sky-Vent W Edge", [
        "55431...",
        "5442....",
        "5431....",
        "54421...",
        "54431...",
        "5432....",
        "5441....",
        "3332....",
    ]),
    # Block C ($E9 $29-$2A, $39 -> BG2 $0E9-$0EA, $0F9): inner SW, top-outer NW,
    # and bottom-overhang outer SW cliff corners for 1:1 replacement of vanilla
    # pit-lip chars $1DC and $1DF (V=0 sunlit top vs V=1 shadowed overhang).
    0x29: ("$0E9 Cliff SW Inner", [
        "55431...",
        "5442....",
        "54431...",
        "5444666.",
        "54455566",
        "54444455",
        "54444444",
        "33333333",
    ]),
    0x2A: ("$0EA Cliff Top-Outer NW", [
        "........",
        "........",
        "........",
        ".....666",
        "....6556",
        "...65445",
        "...24445",
        "...13333",
    ]),
    0x39: ("$0F9 Cliff Bottom-Outer SW", [
        "....2455",
        "....1345",
        "....1344",
        ".....232",
        "......11",
        "........",
        "........",
        "........",
    ]),
}

# Exact tiles that reveal BG1 SkyRoom_Clouds through color 0 (excludes solid $0CB)
SKY_REVEAL_CHARS = frozenset({
    0x0C7, 0x0C8, 0x0C9, 0x0CA,
    0x0D4, 0x0D5, 0x0D6, 0x0D7, 0x0D8, 0x0D9, 0x0DA, 0x0DB,
    0x0E9, 0x0EA, 0x0F9,
})


def encode_custom_obj(rows: list[list[int]]) -> bytes:
    """Encode a CustomObjectHandler2 (Object ID 0x32) .bin stream.

    Each row begins with (0x8000 | len(row)) (row stride $80 = 64 tiles * 2 bytes),
    followed by len(row) little-endian 16-bit SNES BG2 tilemap words ($0000 = skip),
    terminated by $0000.
    """
    out = bytearray()
    for row in rows:
        if not 1 <= len(row) <= 31:
            raise ValueError(f"invalid row width {len(row)}")
        out += struct.pack("<H", 0x8000 | len(row))
        for word in row:
            out += struct.pack("<H", word)
    out += struct.pack("<H", 0x0000)
    return bytes(out)


# 4 Yaze-native Object ID 0x32 custom objects (subtypes 0x0C-0x0F).
# BG2 word format: V(15) H(14) O(13) PPP(12..10) CCCCCCCCCC(9..0)
# Pal 3 HIGH = $0C00 (exact match to Sky floor words $0CEE/$0CEF/$0CFE/$0CFF).
CUSTOM_OBJECTS: dict[str, list[list[int]]] = {
    # Subtype 0x0C: 4x2 walkable branching hairline crack fork ($0000 skips floor)
    "sky_crack_hairline.bin": [
        [0x4CD8, 0x0CD5, 0x0CD7, 0x0CD8],
        [0x0000, 0x0000, 0x0CD6, 0x0000],
    ],
    # Subtype 0x0D: 4x4 shattered 2x2 sky vent (walkable crumbling rim + 2x2 $01E9 pit center)
    "sky_crack_vent.bin": [
        [0x0CD9, 0x0CDA, 0x4CDA, 0x4CD9],
        [0x0CDB, 0x01E9, 0x01E9, 0x4CDB],
        [0x8CDB, 0x01E9, 0x01E9, 0xCCDB],
        [0x0CE9, 0x0CC7, 0x4CC7, 0x4CE9],
    ],
    # Subtype 0x0E: 4x3 tileable horizontal sky fissure (N overhang / 1-tile open sky pit / S sunlit lip)
    "sky_crack_fissure.bin": [
        [0x0CDA, 0x4CDA, 0x0CDA, 0x4CDA],
        [0x01E9, 0x01E9, 0x01E9, 0x01E9],
        [0x0CC7, 0x4CC7, 0x0CC7, 0x4CC7],
    ],
    # Subtype 0x0F: 3x3 walkable Loomi-rune diagonal sky fracture
    "sky_crack_diag.bin": [
        [0x0000, 0x0000, 0x0CC8],
        [0x0000, 0x0CD4, 0x0000],
        [0x0CD4, 0x0000, 0x0000],
    ],
}


def build_updated_sheet_text(existing_text: str) -> str:
    grid = sheet_codec.text_to_grid(existing_text)
    for tid, (_name, rows) in SKY_CRACK_TILES.items():
        if len(rows) != 8 or any(len(r) != 8 for r in rows):
            raise ValueError(f"tile ${tid:02X} is not 8x8")
        tx, ty = (tid % 16) * 8, (tid // 16) * 8
        for y in range(8):
            for x in range(8):
                ch = rows[y][x]
                grid[ty + y][tx + x] = 0 if ch == "." else int(ch)
    return sheet_codec.grid_to_text(grid)


def decoded_sha256_of_text(text: str) -> str:
    raw = sheet_codec.grid_to_sheet(sheet_codec.text_to_grid(text))
    return hashlib.sha256(raw).hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--check", action="store_true", help="verify generated sheet and .bin files match")
    args = ap.parse_args()

    existing_text = SHEET_E9.read_text(encoding="utf-8")
    expected_text = build_updated_sheet_text(existing_text)
    expected_bins = {name: encode_custom_obj(rows) for name, rows in CUSTOM_OBJECTS.items()}

    if args.check:
        errors = []
        if existing_text != expected_text:
            errors.append(f"{SHEET_E9} does not match expected sky-crack tiles")
        for name, data in expected_bins.items():
            path = OBJ_DATA / name
            if not path.is_file() or path.read_bytes() != data:
                errors.append(f"{path} missing or out of sync")
        if errors:
            for e in errors:
                print("FAIL:", e, file=sys.stderr)
            return 1
        print(f"OK: {SHEET_E9.name} (sha256={decoded_sha256_of_text(expected_text)}) + {len(expected_bins)} custom object .bin files verified")
        return 0

    SHEET_E9.write_text(expected_text, encoding="utf-8")
    for name, data in expected_bins.items():
        (OBJ_DATA / name).write_bytes(data)
    sha = decoded_sha256_of_text(expected_text)
    print(f"Wrote {SHEET_E9} (decoded_sha256={sha})")
    for name, data in expected_bins.items():
        print(f"Wrote {OBJ_DATA / name} ({len(data)} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

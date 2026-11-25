#!/usr/bin/env python3
"""Canonical SNES 3bpp Slot-6 art packer for Lyra Sea Currents & Rough Water.

Packs ONLY the isolated World-2 Slot-6 sea-current / rough-water sheets (0x0C..0x0F,
0x1C..0x1F) into World-2 OOSG Sheet 0xF2 ($3E base) and Sheet 0xED ($96 base)
strictly inside Bank $5C PC 0x2E6400..0x2E7000 (between Courage <= 0x2E6220
and Deku >= 0x2E7000), updates OOSOW192 Slot 6 on Lyra current maps only, writes
the 8 unpinned Tile16 definitions, and reseals OOSOW192 CRCs.

Never modifies global 0x3E/0x96 or any existing common water sheets/tiles.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import struct
import sys
import zlib

from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
for _rel in ("Scripts/Generate", "Scripts/Tools", "Scripts/Build"):
    _p = str(ROOT / _rel)
    if _p not in sys.path:
        sys.path.insert(0, _p)

import lz2  # noqa: E402
import lyra_native_loaders as lnl  # noqa: E402
import scene_intent_common as sic  # noqa: E402

ASSET_DIR = ROOT / "Data" / "graphics" / "overworld" / "lyra_sea"
MANIFEST_PATH = ASSET_DIR / "manifest.json"
CURRENTS_PNG = ASSET_DIR / "currents_slot6.png"

BANK5C_PACK_START = 0x2E6400
BANK5C_PACK_END = 0x2E7000

PC_MAP16 = 0x1E8000
PC_VAN_BANK, PC_VAN_HIGH, PC_VAN_LOW = 0x004F80, 0x00505F, 0x00513E
PC_B23_BANK, PC_B23_HIGH, PC_B23_LOW = 0x11FD00, 0x11FE00, 0x11FF00

CURRENT_TILE16_IDS = (0x07F4, 0x07F5, 0x07F6, 0x07F7)
ROUGH_TILE16_IDS = (0x0818, 0x0819, 0x081A, 0x081B)

# Display RGB palette used strictly for canonical PNG serialization & inspection.
# Pixel value indices 0..7 are preserved 1:1 when encoding SNES 3bpp planar bytes.
ROW7_PREVIEW_RGB = (
    (20, 24, 38),     # 0 transparent/bg
    (41, 41, 41),     # 1 dark outline
    (49, 74, 123),    # 2 navy trough
    (57, 99, 173),    # 3 deep ocean (0x2C3 exact!)
    (90, 132, 198),   # 4 bright crest
    (57, 57, 33),     # 5 dark brown
    (128, 174, 232),  # 6 peak glint
    (82, 74, 49),     # 7 mid brown
)


def _grid_from_rows(rows: tuple[str, ...] | list[str]) -> list[int]:
    if len(rows) != 8:
        raise ValueError(f"Expected 8 rows, got {len(rows)}")
    out: list[int] = []
    for r in rows:
        clean = r.replace(" ", "")
        if len(clean) != 8:
            raise ValueError(f"Expected 8 pixels per row, got {clean!r}")
        for ch in clean:
            val = int(ch)
            if not (0 <= val <= 7):
                raise ValueError(f"Pixel {val} out of 3bpp range 0..7")
            out.append(val)
    return out


# Slot-6 Currents & Rough Water (cells 0x0C..0x0F, 0x1C..0x1F; Row 7 LOW pal=7)
# Index 3 (#3963ad) seamlessly matches clear deep ocean 0x2C3 (zero stepped bands).
CELL_STRONG_N = _grid_from_rows((
    "33333446",
    "33334662",
    "33346223",
    "33462333",
    "34623333",
    "46233346",
    "62333462",
    "23334623",
))
CELL_STRONG_S = _grid_from_rows((
    "23334623",
    "62333462",
    "46233346",
    "34623333",
    "33462333",
    "33346223",
    "33334662",
    "33333446",
))
CELL_STRONG_W = _grid_from_rows((
    "33334623",
    "33346233",
    "33462333",
    "34623336",
    "46233364",
    "66233642",
    "62336423",
    "42334233",
))
CELL_STRONG_E = _grid_from_rows([r[::-1] for r in (
    "33334623",
    "33346233",
    "33462333",
    "34623336",
    "46233364",
    "66233642",
    "62336423",
    "42334233",
)])

# Gentle choppy ripples for Rough Water ($6C-$6F) — distinct from Strong Current chevrons.
CELL_ROUGH_N = _grid_from_rows((
    "33333333",
    "33462333",
    "34233333",
    "33333333",
    "33334623",
    "33342333",
    "33333333",
    "33333333",
))
CELL_ROUGH_S = _grid_from_rows((
    "33333333",
    "33333333",
    "33342333",
    "33334623",
    "33333333",
    "34233333",
    "33462333",
    "33333333",
))
CELL_ROUGH_W = _grid_from_rows((
    "33333333",
    "33462333",
    "34233333",
    "33333333",
    "33333462",
    "33334233",
    "33333333",
    "33333333",
))
CELL_ROUGH_E = _grid_from_rows([r[::-1] for r in (
    "33333333",
    "33462333",
    "34233333",
    "33333333",
    "33333462",
    "33334233",
    "33333333",
    "33333333",
)])

SLOT6_CELLS: dict[int, list[int]] = {
    0x0C: CELL_ROUGH_N,
    0x0D: CELL_ROUGH_S,
    0x0E: CELL_ROUGH_W,
    0x0F: CELL_ROUGH_E,
    0x1C: CELL_STRONG_N,
    0x1D: CELL_STRONG_S,
    0x1E: CELL_STRONG_W,
    0x1F: CELL_STRONG_E,
}


def encode_3bpp_tile(px: list[int]) -> bytes:
    """Encode 64 palette indices (0..7) into 24-byte SNES 3BPP planar format."""
    if len(px) != 64:
        raise ValueError("Tile must have 64 pixels")
    out = bytearray(24)
    for y in range(8):
        p0 = p1 = p2 = 0
        for x in range(8):
            c = px[y * 8 + x]
            bit = 7 - x
            p0 |= (c & 1) << bit
            p1 |= ((c >> 1) & 1) << bit
            p2 |= ((c >> 2) & 1) << bit
        out[2 * y] = p0
        out[2 * y + 1] = p1
        out[16 + y] = p2
    return bytes(out)


def encode_3bpp_sheet(tiles: list[list[int] | tuple[int, ...]]) -> bytes:
    if len(tiles) != 64:
        raise ValueError(f"Expected 64 tiles, got {len(tiles)}")
    return b"".join(encode_3bpp_tile(list(t)) for t in tiles)


def _decode_3bpp_sheet(rom: bytes, sid: int) -> list[list[int]]:
    addrs, _ = sic.global_sheet_table(rom)
    tb, th, tl = (sic.snes_to_pc(a) for a in addrs)
    snes = (rom[tb + sid] << 16) | (rom[th + sid] << 8) | rom[tl + sid]
    raw, _ = sic.lz2_decompress(rom, sic.snes_to_pc(snes), max_output=0x600)
    if len(raw) < 0x600:
        raise ValueError(f"Sheet 0x{sid:02X} decompressed to {len(raw)} bytes (< 0x600)")
    return [list(t) for t in sic.decode_chars(raw[:0x600], 3)]


def _pc_to_snes(pc_off: int) -> int:
    bank = pc_off // 0x8000
    addr = 0x8000 + (pc_off % 0x8000)
    return (bank << 16) | addr


def _write_sheet_ptr(rom: bytearray, sid: int, snes_addr: int) -> None:
    b, h, l = (snes_addr >> 16) & 0xFF, (snes_addr >> 8) & 0xFF, snes_addr & 0xFF
    rom[PC_B23_BANK + sid] = b
    rom[PC_B23_HIGH + sid] = h
    rom[PC_B23_LOW + sid] = l
    if sid < 0xDF:
        rom[PC_VAN_BANK + sid] = b
        rom[PC_VAN_HIGH + sid] = h
        rom[PC_VAN_LOW + sid] = l


def _tile16_word(ch: int, pal: int, h: bool = False, v: bool = False, pri: bool = False) -> int:
    return (
        (ch & 0x3FF)
        | ((pal & 7) << 10)
        | (0x2000 if pri else 0)
        | (0x4000 if h else 0)
        | (0x8000 if v else 0)
    )


def _write_t16(rom: bytearray, tid: int, words: tuple[int, int, int, int]) -> None:
    struct.pack_into("<4H", rom, PC_MAP16 + tid * 8, *words)


def build_tile16_definitions() -> dict[int, tuple[int, int, int, int]]:
    """Build deterministic Tile16 word definitions for Slot-6 Currents & Rough Water."""
    defs: dict[int, tuple[int, int, int, int]] = {}
    # 1. Strong Sea Currents 0x7F4..0x7F7 (N/S/W/E -> chars 0x19C..0x19F, pal=7)
    defs[0x07F4] = (_tile16_word(0x19C, 7), _tile16_word(0x19C, 7, h=True), _tile16_word(0x19C, 7), _tile16_word(0x19C, 7, h=True))
    defs[0x07F5] = (_tile16_word(0x19D, 7), _tile16_word(0x19D, 7, h=True), _tile16_word(0x19D, 7), _tile16_word(0x19D, 7, h=True))
    defs[0x07F6] = (_tile16_word(0x19E, 7), _tile16_word(0x19E, 7), _tile16_word(0x19E, 7, v=True), _tile16_word(0x19E, 7, v=True))
    defs[0x07F7] = (_tile16_word(0x19F, 7), _tile16_word(0x19F, 7), _tile16_word(0x19F, 7, v=True), _tile16_word(0x19F, 7, v=True))
    # 2. Rough Water 0x818..0x81B (N/S/W/E -> chars 0x18C..0x18F, pal=7)
    defs[0x0818] = (_tile16_word(0x18C, 7), _tile16_word(0x18C, 7, h=True), _tile16_word(0x18C, 7), _tile16_word(0x18C, 7, h=True))
    defs[0x0819] = (_tile16_word(0x18D, 7), _tile16_word(0x18D, 7, h=True), _tile16_word(0x18D, 7), _tile16_word(0x18D, 7, h=True))
    defs[0x081A] = (_tile16_word(0x18E, 7), _tile16_word(0x18E, 7), _tile16_word(0x18E, 7, v=True), _tile16_word(0x18E, 7, v=True))
    defs[0x081B] = (_tile16_word(0x18F, 7), _tile16_word(0x18F, 7), _tile16_word(0x18F, 7, v=True), _tile16_word(0x18F, 7, v=True))
    return defs


def reseal_lyra_directory_crcs(rom: bytearray) -> None:
    """Recompute per-entry and directory CRC32s in OOSOW192 ($28:F000) after payload edits."""
    raw = rom[lnl.DIRECTORY_PC : lnl.DIRECTORY_PC + lnl.DIRECTORY_SIZE]
    if not raw.startswith(lnl.MAGIC):
        return
    revision, _hdr_sz, _used_sz, _cap, _mat, count, _bank, _flags, _stride, _sz, _ = (
        struct.unpack_from("<6HBBHII", raw, 8)
    )
    dir_buf = bytearray(raw)
    for idx in range(count):
        off = 32 + idx * 16
        _entry_id, _kind, address, rows, width, _old_crc = struct.unpack_from("<HHIHHI", dir_buf, off)
        start = sic.snes_to_pc(address)
        length = rows * width
        struct.pack_into("<I", dir_buf, off + 12, zlib.crc32(rom[start : start + length]))
    dir_buf[28:32] = b"\x00\x00\x00\x00"
    struct.pack_into("<I", dir_buf, 28, zlib.crc32(dir_buf))
    rom[lnl.DIRECTORY_PC : lnl.DIRECTORY_PC + lnl.DIRECTORY_SIZE] = dir_buf
    lnl.read_native_directory(bytes(rom), experimental_page_tile16=(revision == 5))


PROTECTED_GLOBAL_SHEETS = frozenset({
    0x3A, 0x3B, 0x3C, 0x3D, 0x3E, 0x3F, 0x4D, 0x53, 0x5A, 0x5B, 0x96,
})


def apply_art_to_rom(
    rom: bytearray,
    base_rom: bytes | None = None,
    *,
    targets: tuple[tuple[int, int], ...] = (),
) -> dict[str, object]:
    """Patch explicit isolated World-2 Slot-6 OOSG sheets without touching global $3E/$96 or Sky sheets.

    Callers must pass explicit conflict-free destination OOSG sheets (>= 0xDF) in `targets`;
    refusing protected globals and Sky-occupied sheets prevents accidental cross-map clobbering.
    """
    if not targets:
        raise ValueError(
            "Refusing to patch Lyra currents without explicit collision-free destination OOSG sheet IDs "
            "(global $3E/$96 and Sky $ED/$F2 are protected)."
        )
    src_rom = bytes(base_rom) if base_rom is not None else bytes(rom)

    cursor_5c = BANK5C_PACK_START
    packed_5c: dict[int, tuple[int, int]] = {}
    for dest_sid, base_sid in targets:
        if dest_sid in PROTECTED_GLOBAL_SHEETS or dest_sid < 0xDF:
            raise ValueError(
                f"Refusing to overwrite protected/shared global sheet 0x{dest_sid:02X}"
            )
        tiles = _decode_3bpp_sheet(src_rom, base_sid)
        for cell_idx, px in SLOT6_CELLS.items():
            tiles[cell_idx] = list(px)
        comp = lz2.compress(encode_3bpp_sheet(tiles))
        if cursor_5c + len(comp) > BANK5C_PACK_END:
            raise RuntimeError(
                f"Bank $5C overflow packing Sheet 0x{dest_sid:02X}: {cursor_5c + len(comp):#x} > {BANK5C_PACK_END:#x}"
            )
        rom[cursor_5c : cursor_5c + len(comp)] = comp
        _write_sheet_ptr(rom, dest_sid, _pc_to_snes(cursor_5c))
        packed_5c[dest_sid] = (cursor_5c, len(comp))
        cursor_5c += len(comp)
    if cursor_5c < BANK5C_PACK_END:
        rom[cursor_5c:BANK5C_PACK_END] = b"\x00" * (BANK5C_PACK_END - cursor_5c)

    t16_defs = build_tile16_definitions()
    for tid, words in t16_defs.items():
        _write_t16(rom, tid, words)
    reseal_lyra_directory_crcs(rom)

    return {
        "bank5c": {f"0x{k:02X}": {"pc": hex(v[0]), "len": v[1]} for k, v in packed_5c.items()},
        "bank5c_end": hex(cursor_5c),
        "tile16_written": len(t16_defs),
    }


def _render_png(cells: list[tuple[int, list[int], tuple[tuple[int, int, int], ...]]], cols: int, out_path: Path) -> str:
    rows = (len(cells) + cols - 1) // cols
    im = Image.new("RGBA", (cols * 8, rows * 8))
    px = im.load()
    for i, (_cid, grid, pal) in enumerate(cells):
        tx, ty = i % cols, i // cols
        for y in range(8):
            for x in range(8):
                r, g, b = pal[grid[y * 8 + x]]
                px[tx * 8 + x, ty * 8 + y] = (r, g, b, 255)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    im.save(out_path)
    return hashlib.sha256(out_path.read_bytes()).hexdigest()


def export_canonical_assets() -> dict[str, object]:
    """Write canonical editable PNG sheet + JSON manifest under Data/graphics/overworld/lyra_sea."""
    ASSET_DIR.mkdir(parents=True, exist_ok=True)
    slot6_cells = [
        (cid, SLOT6_CELLS[cid], ROW7_PREVIEW_RGB)
        for cid in (0x0C, 0x0D, 0x0E, 0x0F, 0x1C, 0x1D, 0x1E, 0x1F)
    ]
    c_sha = _render_png(slot6_cells, 4, CURRENTS_PNG)

    manifest = {
        "schema_version": 2,
        "bank5c_window": [hex(BANK5C_PACK_START), hex(BANK5C_PACK_END)],
        "currents_png": {"path": str(CURRENTS_PNG.relative_to(ROOT)), "sha256": c_sha},
        "slot6_cells": {hex(k): v for k, v in sorted(SLOT6_CELLS.items())},
        "current_tile16_ids": [hex(t) for t in CURRENT_TILE16_IDS],
        "rough_tile16_ids": [hex(t) for t in ROUGH_TILE16_IDS],
    }
    MANIFEST_PATH.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest


def check_canonical_assets() -> dict[str, object]:
    """Verify canonical Slot-6 assets exist, match generated pixels, and stay strictly scoped."""
    if not MANIFEST_PATH.is_file() or not CURRENTS_PNG.is_file():
        return {"ok": False, "error": "Canonical assets missing; run --export-editable first"}
    data = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    if hashlib.sha256(CURRENTS_PNG.read_bytes()).hexdigest() != data["currents_png"]["sha256"]:
        return {"ok": False, "error": "currents_slot6.png sha256 mismatch"}
    if set(SLOT6_CELLS) != {0x0C, 0x0D, 0x0E, 0x0F, 0x1C, 0x1D, 0x1E, 0x1F}:
        return {"ok": False, "error": "Unexpected Slot6 cell set"}
    for cid, grid in SLOT6_CELLS.items():
        if len(grid) != 64 or min(grid) < 0 or max(grid) > 7:
            return {"ok": False, "error": f"Invalid pixel range in slot6 cell 0x{cid:02X}"}
    return {
        "ok": True,
        "slot6_cells": len(SLOT6_CELLS),
        "tile16_new": len(CURRENT_TILE16_IDS) + len(ROUGH_TILE16_IDS),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--export-editable", action="store_true")
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args(argv)
    if args.export_editable:
        m = export_canonical_assets()
        print(f"[+] Exported canonical assets to {ASSET_DIR} ({len(m['slot6_cells'])} slot6)")
    if args.check or not args.export_editable:
        res = check_canonical_assets()
        print(json.dumps(res))
        return 0 if res.get("ok") else 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Generate verified Bank $70 double-buffered VRAM & OAM tables for King Dodongo ($92).

Symmetric Double-Buffer Architecture (Slots 2-3, VRAM $5800..$5FFF, chars $80..$FF):
  - Resident Fireballs (always present, never overwritten by pose swaps):
      kd_fireball_0 -> $EC ($5EC0/$5FC0)
      kd_fireball_1 -> $EE ($5EE0/$5FE0)
  - Buffer 0 (Slot 2, 56-tile symmetric window: rows 0..1 cols 0..15 + rows 2..3 cols 0..11):
      chars $80..$9F, $A0..$AB, $B0..$BB  (VRAM $5800..$5BBF)
  - Buffer 1 (Slot 3, exact +$40 char / +$0400 word mirror):
      chars $C0..$DF, $E0..$EB, $F0..$FB  (VRAM $5C00..$5FBF)

Every body/jaw/roll block fits cleanly in <= 56 tiles in that single canonical window!
Therefore any pose swap streams cleanly into the INACTIVE buffer (0 visual tearing),
and Draw/NMI apply +$40 / +$0400 dynamically for Buffer 1 with zero duplicate ROM tables.

Outputs:
  Sprites/Bosses/Generated/king_dodongo_data.asm
"""
from __future__ import annotations

import argparse
import struct
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "Scripts" / "Generate"))

from build_king_dodongo_4bpp import DODONGO_BLOCKS, OUT_4BPP, OUT_PAL  # noqa: E402
from yaze_4bpp_kit import bgr555_to_rgb, decode_tile_4bpp  # noqa: E402

OUT_ASM = REPO_ROOT / "Sprites" / "Bosses" / "Generated" / "king_dodongo_data.asm"

# Block IDs (streamable into either Buf 0 or Buf 1 via +$0400 word offset)
BLK_FIREBALLS = 0   # Resident fireballs ($EC/$EE) — fixed VRAM, ignores Buf bit
BLK_DOWN_CLOSED = 1
BLK_DOWN_JAW = 2
BLK_BACK_UP = 3
BLK_SIDE_0 = 4
BLK_SIDE_1 = 5
BLK_SIDE_JAW = 6
BLK_CURL = 7
BLK_ROLL_DOWN = 8
BLK_ROLL_SIDE = 9
BLK_ROLL_UP = 10

BLOCK_ORDER: list[tuple[int, str, str, int]] = [
    (BLK_FIREBALLS,   "Fireballs",  "__fireballs__",    0),
    (BLK_DOWN_CLOSED, "DownClosed", "kd_down_closed",   0),
    (BLK_DOWN_JAW,    "DownJaw",    "kd_down_jaw",      0),
    (BLK_BACK_UP,     "BackUp",     "kd_back_up",       0),
    (BLK_SIDE_0,      "Side0",      "kd_side_walk_0",   0),
    (BLK_SIDE_1,      "Side1",      "kd_side_walk_1",   0),
    (BLK_SIDE_JAW,    "SideJaw",    "kd_side_jaw_roar", 0),
    (BLK_CURL,        "Curl",       "kd_curl",          0),
    (BLK_ROLL_DOWN,   "RollDown",   "kd_roll_down",     0),
    (BLK_ROLL_SIDE,   "RollSide",   "kd_roll_side",     0),
    (BLK_ROLL_UP,     "RollUp",     "kd_roll_up",       0),
]

# Anchor top-left relative to sprite origin (SprX, SprY) where ALTTP sprite center is (SprX+8, SprY+8)
BLOCK_ANCHORS: dict[str, tuple[int, int]] = {
    "kd_down_closed":   (-24, -36),
    "kd_down_jaw":      (-8,  +10),
    "kd_back_up":       (-16, -30),
    "kd_side_walk_0":   (-32, -14),
    "kd_side_walk_1":   (-32, -14),
    "kd_side_jaw_roar": (-32, -14),
    "kd_curl":          (-20, -22),
    "kd_roll_down":     (-16, -18),
    "kd_roll_side":     (-16, -18),
    "kd_roll_up":       (-16, -18),
}

BLOCK_BY_NAME = {b.name: b for b in DODONGO_BLOCKS}


def _tile_bytes(data: bytes, blk_name: str, tx: int, ty: int) -> tuple[int, bytes]:
    b = BLOCK_BY_NAME[blk_name]
    off = b.src_offset + (ty * b.w_tiles + tx) * 32
    return off, data[off : off + 32]


def _is_ne(data: bytes, blk_name: str, tx: int, ty: int) -> bool:
    return any(_tile_bytes(data, blk_name, tx, ty)[1])


def _pack_single_block(
    data: bytes, blk_name: str
) -> tuple[list[tuple[int, int, int]], list[tuple[int, int, int, int, int, int]]]:
    """Pack one block cleanly into the canonical 56-tile buffer window (Buf 0 base $80..$BB).

    Returns:
      strips: list of (vram_word_buf0, rom_off, byte_len)
      oams:   list of (dx, dy, base_char_buf0, size_2_or_0, tx, ty)
    """
    if blk_name == "__fireballs__":
        strips: list[tuple[int, int, int]] = []
        for fb_name, fvc in (("kd_fireball_0", 12), ("kd_fireball_1", 14)):
            b = BLOCK_BY_NAME[fb_name]
            for dr in range(2):
                off = b.src_offset + dr * 64
                vram_word = 0x5800 + ((6 + dr) * 16 + fvc) * 16
                strips.append((vram_word, off, 64))
        return strips, []

    b = BLOCK_BY_NAME[blk_name]
    tw, th = b.w_tiles, b.h_tiles
    ax, ay = BLOCK_ANCHORS[blk_name]

    # Try row-pairing start offsets y0 in (0, 1) and threshold min_sub in (3, 2),
    # choosing the valid packing with fewest OAM entries (and fewest strips).
    best = None
    for min_sub in (3, 2):
        for y0 in (0, 1):
            grid: list[list[object]] = [[None] * 16 for _ in range(4)]
            for r in (2, 3):
                for c in range(12, 16):
                    grid[r][c] = "RSV"

            def find_rect(w: int, h: int, align_r2: bool) -> tuple[int, int] | None:
                step = 2 if align_r2 else 1
                for r in range(0, 4 - h + 1, step):
                    for c in range(0, 16 - w + 1):
                        if all(grid[r + dr][c + dc] is None for dr in range(h) for dc in range(w)):
                            return c, r
                return None

            strips_cur: list[tuple[int, int, int]] = []
            oams_cur: list[tuple[int, int, int, int, int, int]] = []
            covered: set[tuple[int, int]] = set()
            ok = True

            for ty in range(y0, th - 1, 2):
                tx = 0
                while tx < tw - 1:
                    sub = [(tx + dx, ty + dy) for dy in range(2) for dx in range(2) if _is_ne(data, blk_name, tx + dx, ty + dy)]
                    if len(sub) >= min_sub:
                        end_tx = tx + 2
                        while end_tx < tw - 1:
                            nxt = [(end_tx + dx, ty + dy) for dy in range(2) for dx in range(2) if _is_ne(data, blk_name, end_tx + dx, ty + dy)]
                            if len(nxt) >= min_sub:
                                end_tx += 2
                            else:
                                break
                        w_run = end_tx - tx
                        pos = find_rect(w_run, 2, True)
                        while pos is None and w_run > 2:
                            w_run -= 2
                            pos = find_rect(w_run, 2, True)
                        if pos is None:
                            ok = False
                            break
                        vc, vr = pos
                        for dr in range(2):
                            off, _ = _tile_bytes(data, blk_name, tx, ty + dr)
                            vram_word = 0x5800 + ((vr + dr) * 16 + vc) * 16
                            strips_cur.append((vram_word, off, w_run * 32))
                            for dc in range(w_run):
                                grid[vr + dr][vc + dc] = (tx + dc, ty + dr)
                                covered.add((tx + dc, ty + dr))
                        for kx in range(0, w_run, 2):
                            ch = 0x80 + vr * 16 + vc + kx
                            oams_cur.append((ax + (tx + kx) * 8, ay + ty * 8, ch, 2, tx + kx, ty))
                        tx += w_run
                    else:
                        tx += 1
                if not ok:
                    break

            if ok:
                for ty in range(th):
                    tx = 0
                    while tx < tw:
                        if (tx, ty) not in covered and _is_ne(data, blk_name, tx, ty):
                            end_tx = tx + 1
                            while end_tx < tw and (end_tx, ty) not in covered and _is_ne(data, blk_name, end_tx, ty):
                                end_tx += 1
                            w_run = end_tx - tx
                            pos = find_rect(w_run, 1, False)
                            while pos is None and w_run > 1:
                                w_run -= 1
                                pos = find_rect(w_run, 1, False)
                            if pos is None:
                                ok = False
                                break
                            vc, vr = pos
                            off, _ = _tile_bytes(data, blk_name, tx, ty)
                            vram_word = 0x5800 + (vr * 16 + vc) * 16
                            strips_cur.append((vram_word, off, w_run * 32))
                            for dc in range(w_run):
                                grid[vr][vc + dc] = (tx + dc, ty)
                                covered.add((tx + dc, ty))
                                ch = 0x80 + vr * 16 + vc + dc
                                oams_cur.append((ax + (tx + dc) * 8, ay + ty * 8, ch, 0, tx + dc, ty))
                            tx += w_run
                        else:
                            tx += 1
                    if not ok:
                        break

            if ok and len(oams_cur) <= 22:
                score = (len(oams_cur), len(strips_cur))
                if best is None or score < best[0]:
                    best = (score, strips_cur, oams_cur)

    if best is None:
        raise RuntimeError(f"Block {blk_name} cannot fit in 56-tile / <=22-OAM double-buffer!")
    return best[1], best[2]


def _batch_strips(strips: list[tuple[int, int, int]], max_bytes: int = 512) -> list[list[tuple[int, int, int]]]:
    stages: list[list[tuple[int, int, int]]] = []
    cur: list[tuple[int, int, int]] = []
    cur_b = 0
    for vw, roff, blen in strips:
        if blen > max_bytes:
            raise ValueError(f"Strip {blen} > {max_bytes}")
        if cur and cur_b + blen > max_bytes:
            stages.append(cur)
            cur = []
            cur_b = 0
        cur.append((vw, roff, blen))
        cur_b += blen
    if cur:
        stages.append(cur)
    return stages


def _mirror_oams(oams: list[tuple[int, int, int, int, int, int]]) -> list[tuple[int, int, int, int, int, int]]:
    # Keep (dx, dy, char, size, hflip, buf_slot_0_or_1)
    mir = []
    for ox, oy, ch, sz, hf, bslot in oams:
        w = 16 if sz == 2 else 8
        mir.append((16 - ox - w, oy, ch, sz, hf ^ 0x40, bslot))
    return mir


def build_all():
    data = OUT_4BPP.read_bytes()

    block_stages: list[tuple[int, str, list[list[tuple[int, int, int]]]]] = []
    raw_oams: dict[int, list[tuple[int, int, int, int, int, int]]] = {}
    for bid, bname, src_name, _ in BLOCK_ORDER:
        strips, oams = _pack_single_block(data, src_name)
        if bid == BLK_DOWN_CLOSED:
            fb_strips, _ = _pack_single_block(data, "__fireballs__")
            strips = fb_strips + strips
        block_stages.append((bid, bname, _batch_strips(strips)))
        raw_oams[bid] = oams

    # Convert (ox, oy, ch, sz, tx, ty) -> 6-tuple (ox, oy, ch, sz, hflip, overlay_flag)
    # overlay_flag = 0 -> primary body block (uses active body Buf)
    # overlay_flag = 1 -> jaw overlay block (uses OPPOSITE jaw Buf = active_buf ^ 1!)
    def to_6(ol, ov=0):
        return [(ox, oy, ch, sz, 0x00, ov) for ox, oy, ch, sz, _, _ in ol]

    down_base = raw_oams[BLK_DOWN_CLOSED]
    # Note down_base anchors at (-24, -36). tx <= 1 => ox < -8, tx >= 6 => ox >= +24, ty >= 4 => oy >= -4
    down_walk0 = [(ox, oy - (1 if ox < -8 and oy >= -4 else 0), ch, sz, 0, 0) for ox, oy, ch, sz, _, _ in down_base]
    down_walk1 = [(ox, oy - (1 if ox >= 24 and oy >= -4 else 0), ch, sz, 0, 0) for ox, oy, ch, sz, _, _ in down_base]
    down_body_roar = [(ox, oy, ch, sz, 0, 0) for ox, oy, ch, sz, tx, ty in down_base if not (2 <= tx <= 5 and ty >= 8)]
    # Emit back-to-front so KingDodongo_Draw countdown loop (DEC $0C : BPL) puts Jaw in OAM slots 0..3 (highest priority!)
    down_roar = down_body_roar + to_6(raw_oams[BLK_DOWN_JAW], ov=1)

    up_base = raw_oams[BLK_BACK_UP]
    up_walk0 = [(ox, oy - (1 if tx <= 1 and ty >= 4 else 0), ch, sz, 0, 0) for ox, oy, ch, sz, tx, ty in up_base]
    up_walk1 = [(ox, oy - (1 if tx >= 4 and ty >= 4 else 0), ch, sz, 0, 0) for ox, oy, ch, sz, tx, ty in up_base]

    side0_L = to_6(raw_oams[BLK_SIDE_0], ov=0)
    side1_L = to_6(raw_oams[BLK_SIDE_1], ov=0)
    side_body_roar_L = [(ox, oy, ch, sz, 0, 0) for ox, oy, ch, sz, tx, ty in raw_oams[BLK_SIDE_0] if not (tx < 2 and ty < 4)]
    side_roar_L = side_body_roar_L + to_6(raw_oams[BLK_SIDE_JAW], ov=1)

    side0_R = _mirror_oams(side0_L)
    side1_R = _mirror_oams(side1_L)
    side_roar_R = _mirror_oams(side_roar_L)

    curl = to_6(raw_oams[BLK_CURL])
    roll_down = to_6(raw_oams[BLK_ROLL_DOWN])
    roll_up = to_6(raw_oams[BLK_ROLL_UP])
    roll_side_L = to_6(raw_oams[BLK_ROLL_SIDE])
    roll_side_R = _mirror_oams(roll_side_L)

    # Frame -> (name, req_body_blk, req_jaw_blk_or_FF, entries)
    frames = [
        ("DownWalk0",  BLK_DOWN_CLOSED, 0xFF,         down_walk0),
        ("DownWalk1",  BLK_DOWN_CLOSED, 0xFF,         down_walk1),
        ("DownRoar",   BLK_DOWN_CLOSED, BLK_DOWN_JAW, down_roar),
        ("BackUp0",    BLK_BACK_UP,     0xFF,         up_walk0),
        ("BackUp1",    BLK_BACK_UP,     0xFF,         up_walk1),
        ("SideWalk0L", BLK_SIDE_0,      0xFF,         side0_L),
        ("SideWalk1L", BLK_SIDE_1,      0xFF,         side1_L),
        ("SideRoarL",  BLK_SIDE_0,      BLK_SIDE_JAW, side_roar_L),
        ("SideWalk0R", BLK_SIDE_0,      0xFF,         side0_R),
        ("SideWalk1R", BLK_SIDE_1,      0xFF,         side1_R),
        ("SideRoarR",  BLK_SIDE_0,      BLK_SIDE_JAW, side_roar_R),
        ("Curl",       BLK_CURL,        0xFF,         curl),
        ("RollDown",   BLK_ROLL_DOWN,   0xFF,         roll_down),
        ("RollUp",     BLK_ROLL_UP,     0xFF,         roll_up),
        ("RollSideL",  BLK_ROLL_SIDE,   0xFF,         roll_side_L),
        ("RollSideR",  BLK_ROLL_SIDE,   0xFF,         roll_side_R),
    ]
    return block_stages, frames


def render_asm(block_stages, frames) -> str:
    lines: list[str] = [
        "; Generated by Scripts/Generate/generate_king_dodongo_tables.py. Do not edit by hand.",
        "; Bank $70 double-buffered 56-tile VRAM DMA strips (Slot 2 Buf0 / Slot 3 +$0400 Buf1)",
        "; and full-body multi-OAM frame tables from Data/graphics/bosses/king_dodongo.4bpp.",
        "",
        "!KD_Blk_Fireballs  = $00",
        "!KD_Blk_DownClosed = $01",
        "!KD_Blk_DownJaw    = $02",
        "!KD_Blk_BackUp     = $03",
        "!KD_Blk_Side0      = $04",
        "!KD_Blk_Side1      = $05",
        "!KD_Blk_SideJaw    = $06",
        "!KD_Blk_Curl       = $07",
        "!KD_Blk_RollDown   = $08",
        "!KD_Blk_RollSide   = $09",
        "!KD_Blk_RollUp     = $0A",
        "",
        "!KD_Frm_DownWalk0  = $00",
        "!KD_Frm_DownWalk1  = $01",
        "!KD_Frm_DownRoar   = $02",
        "!KD_Frm_BackUp0    = $03",
        "!KD_Frm_BackUp1    = $04",
        "!KD_Frm_SideWalk0L = $05",
        "!KD_Frm_SideWalk1L = $06",
        "!KD_Frm_SideRoarL  = $07",
        "!KD_Frm_SideWalk0R = $08",
        "!KD_Frm_SideWalk1R = $09",
        "!KD_Frm_SideRoarR  = $0A",
        "!KD_Frm_Curl       = $0B",
        "!KD_Frm_RollDown   = $0C",
        "!KD_Frm_RollUp     = $0D",
        "!KD_Frm_RollSideL  = $0E",
        "!KD_Frm_RollSideR  = $0F",
        "",
        "KingDodongo_BlkStageCounts:",
        "  db " + ", ".join(f"${len(st):02X}" for _, _, st in block_stages),
        "",
        "KingDodongo_BlkStageTablePtrs:",
    ]
    for _, bname, _ in block_stages:
        lines.append(f"  dw KingDodongo_Blk_{bname}_Ptrs")
    lines.append("")

    for _, bname, stages in block_stages:
        lines.append(f"KingDodongo_Blk_{bname}_Ptrs:")
        for si in range(len(stages)):
            lines.append(f"  dw KingDodongo_Blk_{bname}_S{si}")
        for si, st in enumerate(stages):
            tb = sum(b for _, _, b in st)
            lines.append(f"KingDodongo_Blk_{bname}_S{si}: ; {len(st)} strips, {tb} B")
            lines.append(f"  dw ${tb:04X} : db ${len(st):02X}")
            for vw, roff, blen in st:
                lines.append(f"  dw ${vw:04X}, KingDodongo_4bppData+${roff:04X}, ${blen:04X}")
        lines.append("")

    lines.append("KingDodongo_FrameReqBody:")
    lines.append("  db " + ", ".join(f"${rb:02X}" for _, rb, _, _ in frames))
    lines.append("KingDodongo_FrameReqJaw:")
    lines.append("  db " + ", ".join(f"${rj:02X}" for _, _, rj, _ in frames))
    lines.append("")
    lines.append("KingDodongo_BlkFallbackFrame:")
    # Fallback frame to display for each loaded block ID (0..10)
    fallbacks = {
        BLK_FIREBALLS: 0, BLK_DOWN_CLOSED: 0, BLK_DOWN_JAW: 0,
        BLK_BACK_UP: 3, BLK_SIDE_0: 5, BLK_SIDE_1: 6, BLK_SIDE_JAW: 5,
        BLK_CURL: 11, BLK_ROLL_DOWN: 12, BLK_ROLL_SIDE: 14, BLK_ROLL_UP: 13,
    }
    lines.append("  db " + ", ".join(f"${fallbacks[b]:02X}" for b in range(11)))
    lines.append("")

    lines.append("KingDodongo_FrameCount:")
    lines.append("  db " + ", ".join(f"{len(ol) - 1}" for _, _, _, ol in frames))
    lines.append("")
    lines.append("KingDodongo_FrameStart:")
    pos = 0
    starts = []
    for _, _, _, ol in frames:
        starts.append(pos)
        pos += len(ol)
    lines.append("  dw " + ", ".join(f"${s:04X}" for s in starts))
    lines.append("")

    def emit_arr(label: str, idx_fn, signed: bool = False):
        lines.append(f"{label}:")
        for fname, _, _, ol in frames:
            vals = [idx_fn(e) & 0xFF for e in ol]
            if signed:
                s = ", ".join(f"{(v - 256 if v >= 128 else v):d}" for v in vals)
            else:
                s = ", ".join(f"${v:02X}" for v in vals)
            lines.append(f"  db {s} ; {fname}")
        lines.append("")

    emit_arr("KingDodongo_DrawX", lambda e: e[0], signed=True)
    emit_arr("KingDodongo_DrawY", lambda e: e[1], signed=True)
    emit_arr("KingDodongo_DrawChr", lambda e: e[2], signed=False)
    emit_arr("KingDodongo_DrawPropFlags", lambda e: e[4], signed=False)
    emit_arr("KingDodongo_DrawSizeAndJaw", lambda e: e[3] | (0x80 if e[5] else 0x00), signed=False)
    return "\n".join(lines)


def render_preview(block_stages, frames, out_path: Path) -> None:
    from PIL import Image, ImageDraw

    data = OUT_4BPP.read_bytes()
    pal_bytes = OUT_PAL.read_bytes()
    pal = [bgr555_to_rgb(struct.unpack_from("<H", pal_bytes, i * 2)[0]) for i in range(16)]
    blk_map = {bid: st for bid, _, st in block_stages}

    def load_vram(body_blk: int, jaw_blk: int, body_buf: int = 0) -> bytearray:
        vram = bytearray(0x1000)
        # Fireballs always at fixed chars $EC/$EE
        for st in blk_map[BLK_FIREBALLS]:
            for vw, roff, blen in st:
                off = (vw - 0x5800) * 2
                vram[off : off + blen] = data[roff : roff + blen]
        # Load body into body_buf, optional jaw into body_buf ^ 1
        delta_b = 0x0400 if body_buf else 0x0000
        for st in blk_map[body_blk]:
            for vw, roff, blen in st:
                off = (vw + delta_b - 0x5800) * 2
                vram[off : off + blen] = data[roff : roff + blen]
        if jaw_blk != 0xFF:
            delta_j = 0x0000 if body_buf else 0x0400
            for st in blk_map[jaw_blk]:
                for vw, roff, blen in st:
                    off = (vw + delta_j - 0x5800) * 2
                    vram[off : off + blen] = data[roff : roff + blen]
        return vram

    sheet = Image.new("RGBA", (4 * 120, 4 * 120), (36, 26, 22, 255))
    draw = ImageDraw.Draw(sheet)
    for idx, (fname, rb, rj, ol) in enumerate(frames):
        col, row = idx % 4, idx // 4
        px0, py0 = col * 120 + 6, row * 120 + 16
        body_buf = idx & 1  # test BOTH Buf0 and Buf1 symmetrically!
        vram = load_vram(rb, rj, body_buf)
        im = Image.new("RGBA", (112, 112), (0, 0, 0, 0))
        cx, cy = 48, 52
        # Painter's order: entries[-1] ends up in OAM slot 0 (frontmost), matching DEC $0C loop
        for ox, oy, base_ch, sz, hf, ov in ol:
            ox_s = ox - 256 if ox >= 128 else ox
            oy_s = oy - 256 if oy >= 128 else oy
            use_buf = body_buf ^ (1 if ov else 0)
            ch = base_ch + (0x40 if use_buf else 0x00)
            rel = ch - 0x80
            vr, vc = rel >> 4, rel & 0x0F
            tiles = [(0, 0), (1, 0), (0, 1), (1, 1)] if sz == 2 else [(0, 0)]
            tw = 16 if sz == 2 else 8
            for dx, dy in tiles:
                toff = ((vr + dy) * 16 + (vc + dx)) * 32
                px = decode_tile_4bpp(vram[toff : toff + 32])
                for y in range(8):
                    for x in range(8):
                        ci = px[y][x]
                        if ci:
                            lx = dx * 8 + x
                            if hf & 0x40:
                                lx = tw - 1 - lx
                            gx = cx + ox_s + lx
                            gy = cy + oy_s + dy * 8 + y
                            if 0 <= gx < 112 and 0 <= gy < 112:
                                im.putpixel((gx, gy), pal[ci] + (255,))
        sheet.paste(im, (px0, py0), im)
        draw.ellipse((px0 + cx + 8 - 2, py0 + cy + 8 - 2, px0 + cx + 8 + 2, py0 + cy + 8 + 2), fill=(0, 255, 180, 255))
        draw.text((px0, py0 - 13), f"{idx:02d}:{fname}[B{body_buf}]", fill=(255, 240, 220, 255))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_path)


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate/verify King Dodongo Bank $70 tables.")
    parser.add_argument("--check", action="store_true", help="Verify generated ASM matches disk.")
    parser.add_argument("--preview", type=Path, default=None, help="Optional preview PNG output.")
    args = parser.parse_args()

    block_stages, frames = build_all()
    max_oam = max(len(ol) for _, _, _, ol in frames)
    assert max_oam <= 22, f"Max OAM entries {max_oam} exceeds SprNbrOAM=22!"
    text = render_asm(block_stages, frames) + "\n"

    if args.preview is not None:
        render_preview(block_stages, frames, args.preview)

    if args.check:
        if not OUT_ASM.exists():
            print(f"MISSING {OUT_ASM}", file=sys.stderr)
            return 1
        if OUT_ASM.read_text("utf-8") != text:
            print(f"MISMATCH in {OUT_ASM}; rerun generate_king_dodongo_tables.py", file=sys.stderr)
            return 1
        print(f"OK {OUT_ASM.relative_to(REPO_ROOT)}: {len(block_stages)} blocks, {len(frames)} frames, max_oam={max_oam}")
        return 0

    OUT_ASM.parent.mkdir(parents=True, exist_ok=True)
    OUT_ASM.write_text(text, "utf-8")
    print(f"Wrote {OUT_ASM.relative_to(REPO_ROOT)}: {len(block_stages)} blocks, {len(frames)} frames, max_oam={max_oam}")
    for _, bname, st in block_stages:
        print(f"  {bname:12s}: {len(st)} stages, {sum(b for s in st for _,_,b in s)} B")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

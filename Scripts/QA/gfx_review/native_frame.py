#!/usr/bin/env python3
"""Capture what the game draws in one dungeon room quadrant, to check a review card.

z3ed renders can differ from the game (2026-12-06 triage: Glacia estate palette, Glacia cave
sheet overrides, Zora diagonals, Tail Palace doors, D1 0xFF4). This boots the compiled ROM in
headless LakeSnes, enters `--entrance`, warps (warp-pad fade, module $07/$15) into `--room` at
`--quadrant`, hides the HUD (BG3) and saves a 256x224 PNG. With `--site` and `--kit` it also
writes `<out>-pair.png`: the page's z3ed quadrant beside the native frame at 2x.

Read only: the ROM bytes are loaded into memory. Pass a compiled (playable) image, never the
editable ROM.

    python3 Scripts/QA/gfx_review/native_frame.py --rom <compiled.sfc> --room 0x09E \
        --quadrant 0 0 --out /tmp/n_09E.png --site <out>/site --kit glacia_cave_b2_red
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / 'Scripts/QA'))


def capture(rom: Path, room: int, qx: int, qy: int, entrance: int, out: Path) -> dict:
    import lakesnes_gauntlet as lg
    import scenarios as sc
    rt = lg.LakeSnesRuntime(rom.read_bytes())
    try:
        rt.boot_to_playable()
        rt.apply_writes(sc.DEFAULT_POST_INTRO_KALYXO)
        rt.enter_entrance(entrance)
        rt.step(30)
        bx, by = (room & 0x0F) << 9, (room & 0xF0) << 5
        cx, cy = bx + (qx << 8), by + (qy << 8)
        for addr, val in ((0x7E0022, cx + 0x78), (0x7E0020, cy + 0x90), (0x7E0600, cy), (0x7E0602, cy),
                          (0x7E0604, cy + 0x10), (0x7E0606, cy + 0x10), (0x7E0608, cx), (0x7E060A, cx),
                          (0x7E060C, cx), (0x7E060E, cx), (0x7E0618, 120), (0x7E061A, 122), (0x7E061C, 126),
                          (0x7E061E, 128), (0x7E00E0, cx), (0x7E00E2, cx), (0x7E00E6, cy), (0x7E00E8, cy)):
            rt.w16(addr, val)
        for addr, val in ((0x7E00A6, 0), (0x7E00A7, 0), (0x7E00A9, qx), (0x7E00AA, qy), (0x7E002F, 0),
                          (0x7E00A2, room & 0xFF), (0x7E00A0, room & 0xFF), (0x7E00A1, room >> 8),
                          (0x7E0011, 0x15), (0x7E00B0, 0)):
            rt.w8(addr, val)
        rt._until(lambda: rt.u8(0x7E0010) == 0x07 and rt.u8(0x7E0011) == 0 and rt.u16(0x7E00A0) == room, 900, 4)
        rt.step(40)
        for _ in range(4):
            rt.w8(0x7E001C, rt.u8(0x7E001C) & ~0x04)
            rt.step(1)
        lg.save_png(rt.screenshot_rgba(), out, scale=1)
        return {'room': f'0x{rt.u16(0x7E00A0):03X}', 'module': rt.u8(0x7E0010), 'sub': rt.u8(0x7E0011),
                'rom_sha256': rt.rom_sha256, 'out': str(out)}
    finally:
        rt.close()


def pair(site: Path, kit: str, room: int, qx: int, qy: int, native: Path, out: Path) -> None:
    from PIL import Image, ImageDraw
    data = json.loads((site / 'data.json').read_text())
    s = next(x for x in data['sets'] if x['kit'] == kit)
    r = next(x for x in s['rooms'] if int(x['id'], 16) == room)
    x0, y0 = r['ax'] + qx * 256, r['ay'] + qy * 256
    z = Image.open(site / s['atlas']).convert('RGB').crop((x0, y0, x0 + 256, y0 + 224))
    n = Image.open(native).convert('RGB')
    o = Image.new('RGB', (2 * 256 * 2 + 16, 224 * 2 + 20), (24, 24, 28))
    o.paste(z.resize((512, 448), Image.NEAREST), (0, 20))
    o.paste(n.resize((512, 448), Image.NEAREST), (528, 20))
    d = ImageDraw.Draw(o)
    d.text((4, 4), f'page (z3ed) ${room:03X} q{qx}{qy}', fill=(255, 220, 90))
    d.text((532, 4), 'game (LakeSnes, HUD off)', fill=(255, 220, 90))
    o.save(out)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--rom', type=Path, required=True, help='compiled (playable) ROM image')
    ap.add_argument('--room', type=lambda v: int(v, 16), required=True, help='hex room id, e.g. 0x09E')
    ap.add_argument('--quadrant', type=int, nargs=2, default=(0, 0), metavar=('QX', 'QY'))
    ap.add_argument('--entrance', type=lambda v: int(v, 16), default=0x2A,
                    help='any working dungeon entrance; the warp reloads the target room header (default 0x2A)')
    ap.add_argument('--out', type=Path, required=True)
    ap.add_argument('--site', type=Path, help='review site dir (with data.json) for the pair image')
    ap.add_argument('--kit', help='set kit name in data.json for the pair image')
    a = ap.parse_args()
    qx, qy = a.quadrant
    info = capture(a.rom, a.room, qx, qy, a.entrance, a.out)
    if a.site and a.kit:
        pair_out = a.out.with_name(a.out.stem + '-pair.png')
        pair(a.site, a.kit, a.room, qx, qy, a.out, pair_out)
        info['pair'] = str(pair_out)
    print(json.dumps(info))
    return 0 if info['module'] == 0x07 and info['sub'] == 0 else 1


if __name__ == '__main__':
    raise SystemExit(main())

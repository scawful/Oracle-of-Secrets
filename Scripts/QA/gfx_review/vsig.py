"""Palette-independent 8x8 shape signatures and the vanilla ALTTP dungeon tile library.

A signature relabels a cell's pixels by first appearance, so a recolor of a
vanilla tile has the same signature as the original. The library holds every
non-trivial signature (4 flips) of the BG sheets that `z3ed gfx-room-export`
lists for vanilla dungeon rooms $000-$127 of a vanilla US ROM.
"""
from __future__ import annotations

import json
from pathlib import Path

from PIL import Image

LIBRARY_VERSION = 1


def canon(vals):
    """Relabel values by first appearance -> partition signature (palette independent)."""
    m = {}
    out = []
    for v in vals:
        if v not in m:
            m[v] = len(m)
        out.append(m[v])
    return tuple(out)


def flips(block):
    """block: list of 64 values row-major; yield 4 flip variants."""
    rows = [block[i * 8:(i + 1) * 8] for i in range(8)]
    yield block
    yield [v for r in rows for v in r[::-1]]
    yield [v for r in rows[::-1] for v in r]
    yield [v for r in rows[::-1] for v in r[::-1]]


def nontrivial(sig):
    n = max(sig) + 1
    if n < 3:
        return False
    counts = [0] * n
    for v in sig:
        counts[v] += 1
    return max(counts) <= 54


def sheet_tiles(png, y0, rows=32):
    im = Image.open(png)
    px = im.load()
    out = []
    for ty in range(rows // 8):
        for tx in range(16):
            out.append([px[tx * 8 + x, y0 + ty * 8 + y] for y in range(8) for x in range(8)])
    return out


def build_library(export_dir: Path) -> dict:
    """export_dir holds <room>.json/<room>.png pairs from `z3ed gfx-room-export`."""
    sigs = {}  # sig -> (sheet, tile)
    seen = set()
    for f in sorted(Path(export_dir).glob('*.json')):
        d = json.loads(f.read_text())
        png = f.with_suffix('.png')
        for s in d['slots']:
            key = s['sheet']
            if key in seen:
                continue
            seen.add(key)
            for i, t in enumerate(sheet_tiles(png, s['png_y'])):
                for v in flips(t):
                    sg = canon(v)
                    if nontrivial(sg):
                        sigs.setdefault(sg, (key, i))
    return sigs


def _key(sig) -> str:
    return bytes(sig).hex()


def save_library(sigs: dict, path: Path, meta: dict) -> None:
    doc = {'version': LIBRARY_VERSION, 'meta': meta,
           'sigs': {_key(s): list(v) for s, v in sigs.items()}}
    tmp = Path(str(path) + '.tmp')
    tmp.write_text(json.dumps(doc, separators=(',', ':')))
    tmp.replace(path)


def load_library(path: Path):
    """Return the set of signatures (tuples) or None when the cache is absent or stale."""
    try:
        doc = json.loads(Path(path).read_text())
    except (OSError, ValueError):
        return None
    if doc.get('version') != LIBRARY_VERSION:
        return None
    return {tuple(bytes.fromhex(k)) for k in doc['sigs']}

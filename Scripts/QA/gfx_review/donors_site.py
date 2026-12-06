"""Copy donor reference images into the site and write <site>/donors.json keyed by set (kit) name."""
from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path

from PIL import Image


def build_donor_site(man: dict, set_kits, site_dir: Path, alias: dict) -> dict:
    site_dir = Path(site_dir)
    ddir = site_dir / 'donors'
    ddir.mkdir(parents=True, exist_ok=True)
    for old in ddir.glob('*.png'):
        old.unlink()
    mk = man.get('kits', {})

    out = {'kits': {}}
    copied = {}
    missing = []
    for kit in set_kits:
        srcs = [kit] + alias.get(kit, [])
        ent = None
        for k in srcs:
            if k in mk:
                ent = mk[k]
                break
        if ent is None:
            # fall back: strip variant suffixes (_p02, _072, _bs09, _0c0 ...)
            base = re.sub(r'_(p0[0-9a-f]|[0-9a-f]{3}|bs[0-9a-f]{2}|4f)$', '', kit)
            ent = mk.get(base)
        if ent is None:
            note = 'vanilla ALTTP blockset; this set was never restyled' if kit.startswith('vanilla_bs') else 'no traced donor'
            out['kits'][kit] = {'donors': [], 'notes': note}
            missing.append(kit)
            continue
        donors = []
        for d in ent.get('donors') or []:
            p = d.get('path')
            if not p or not os.path.exists(p):
                continue
            if p not in copied:
                h = hashlib.sha1(p.encode()).hexdigest()[:10]
                name = re.sub(r'[^A-Za-z0-9_.-]+', '_', os.path.splitext(os.path.basename(p))[0])[:40] + '_' + h + '.png'
                im = Image.open(p)
                if im.mode not in ('RGB', 'RGBA', 'P'):
                    im = im.convert('RGBA')
                off = (0, 0)
                allr = [r for r in (d.get('regions') or []) if r.get('w')]
                if max(im.size) > 1024 and allr:
                    x0 = max(0, min(r['x'] for r in allr) - 64)
                    y0 = max(0, min(r['y'] for r in allr) - 64)
                    x1 = min(im.width, max(r['x'] + r['w'] for r in allr) + 64)
                    y1 = min(im.height, max(r['y'] + r['h'] for r in allr) + 64)
                    im = im.crop((x0, y0, x1, y1))
                    off = (x0, y0)
                im.save(ddir / name, optimize=True)
                copied[p] = ('donors/' + name, off)
            f, off = copied[p]
            regs = [dict(r, x=r['x'] - off[0], y=r['y'] - off[1]) for r in (d.get('regions') or [])
                    if r.get('used', True) is not False and all(isinstance(r.get(k), (int, float)) for k in 'xywh')
                    and r['w'] > 0 and r['h'] > 0]
            donors.append({'file': f, 'path': p, 'label': os.path.basename(p), 'regions': regs})
        note = ent.get('notes', '') or ''
        if kit in alias:
            note = ('Shown: donor of ' + ', '.join(alias[kit]) + ' (this set shares its timber kit and palette). ' + note).strip()
        out['kits'][kit] = {'donors': donors, 'status': ent.get('status'), 'notes': note}

    (site_dir / 'donors.json').write_text(json.dumps(out, separators=(',', ':')))
    tot = sum((site_dir / f).stat().st_size for f, _ in copied.values())
    return {'sets': len(set_kits), 'with_donors': sum(1 for v in out['kits'].values() if v['donors']),
            'donor_files': len(copied), 'bytes': tot, 'no_manifest_entry': missing}

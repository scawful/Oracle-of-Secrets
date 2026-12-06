"""Build the review dataset: per-set atlases, object/door cards, vanilla-shape cell masks.

Input: per-room z3ed outputs (render.json, describe.json, trace.json, room.png).
Output: <site>/data.json and <site>/atlas/<kit>.png.

Method (unchanged from the 2026-12-06 audit prototype):
  * rooms are grouped into sets by render `wall_kit_profile.kit_name`
    (or `vanilla_bs<main_blockset>`);
  * each 8x8 cell of the room render is classified V (matches a vanilla
    signature), N (non-trivial, not vanilla), t (trivial) or . (black);
  * each visible cell is owned by the last-drawn object by trace position
    (BG1 > BG3 list > BG2); trace tile ids are not used;
  * per object id/layer: vanilla share; auto=vanilla at >=50% (>=4 cells),
    mixed at 25-50%. Doors use describe `bounds_px`.
"""
from __future__ import annotations

import base64
import collections
import json
import re
from pathlib import Path

from PIL import Image

import vsig

GROUPS = [
    ('D1 Mushroom Grotto', ['d1_']),
    ('D2 Tail Palace', ['d2_']),
    ('D3 Kalyxo Castle', ['d3_']),
    ('D4 Zora Temple', ['zora_']),
    ('D5 Glacia Estate', ['glacia_']),
    ('D6 Goron Mines', ['d6_', 'goron_']),
    ('D7 Dragon Ship', ['dragon_ship']),
    ('D8 Sky Tower', ['d8_']),
    ('Fortress of Secrets', ['vanilla_bs0x0E']),
    ('Shrines', ['s1_', 's3_', 'shrine_']),
    ('Caves', ['kalyxo_', 'frostpeak', 'graveyard']),
    ('Houses and interiors', ['lw_', 'hos_', 'triforce']),
    ('Unrestyled vanilla blocksets', ['vanilla_']),
]
GI = {g: i for i, (g, _) in enumerate(GROUPS)}
PREC = {0: 2, 2: 1, 1: 0}  # BG1 above BG3-list above BG2
COLS = 4


def group_of(k):
    for g, pre in GROUPS:
        if any(k.startswith(p) for p in pre):
            return g
    return 'Other'


def area(name):
    a = (name or '').split(' — ')[0].strip()
    return '' if re.match(r'^(Room|Unassigned)\b', a) else a


def load_rooms(room_dirs):
    """room_dirs: iterable of Path (one per room, named by hex id). Returns {id: info} for usable rooms."""
    rooms = {}
    for d in sorted(room_dirs, key=lambda p: p.name):
        r = d.name
        try:
            m = json.loads((d / 'render.json').read_text())
            ds = json.loads((d / 'describe.json').read_text())
            tr = json.loads((d / 'trace.json').read_text())
        except Exception:
            continue
        if not ds.get('objects') or not (d / 'room.png').exists():
            continue
        kit = (m.get('wall_kit_profile') or {}).get('kit_name') or ('vanilla_bs%s' % m.get('main_blockset'))
        rooms[r] = dict(m=m, ds=ds, tr=tr, kit=kit, dir=d)
    return rooms


def classify(png, sigs):
    im = Image.open(png).convert('RGB')
    px = im.load()
    grid = []
    for cy in range(64):
        row = []
        for cx in range(64):
            b = [px[cx * 8 + x, cy * 8 + y] for y in range(8) for x in range(8)]
            if len(set(b)) == 1 and b[0] == (0, 0, 0):
                row.append('.')
                continue
            sg = vsig.canon(b)
            row.append(('V' if sg in sigs else 'N') if vsig.nontrivial(sg) else 't')
        grid.append(row)
    return grid


def bitmask(grid, ch):
    bits = bytearray(512)
    for y in range(64):
        for x in range(64):
            if grid[y][x] == ch:
                i = y * 64 + x
                bits[i >> 3] |= 1 << (i & 7)
    return base64.b64encode(bytes(bits)).decode()


def _finish(e):
    vis = e['V'] + e['N']
    e['vshare'] = round(e['V'] / vis, 3) if vis else None

    # representative: prefer compact, well-visible instances
    def score(ins):
        w = ins['bb'][2] - ins['bb'][0] + 1
        h = ins['bb'][3] - ins['bb'][1] + 1
        big = max(w, h) > 20
        return (ins['vis'] > 0, not big, ins['vis'])
    inst = sorted(e['inst'], key=score, reverse=True)
    e['rep'] = inst[:3]
    del e['inst']
    return e


def build_site_data(room_dirs, site_dir: Path, sigs, source: dict, generated: str, log=print):
    """Write <site_dir>/data.json and atlases. Returns the data dict."""
    site_dir = Path(site_dir)
    atlas_dir = site_dir / 'atlas'
    atlas_dir.mkdir(parents=True, exist_ok=True)
    for old in atlas_dir.glob('*.png'):
        old.unlink()

    rooms = load_rooms(room_dirs)
    sets = collections.defaultdict(list)
    for r, v in rooms.items():
        sets[v['kit']].append(r)

    data = {'sets': [], 'generated': generated, 'source': source}
    for kit, rlist in sorted(sets.items(), key=lambda kv: (GI.get(group_of(kv[0]), 99), -len(kv[1]), kv[0])):
        rlist.sort()
        n = len(rlist)
        cols = min(COLS, n)
        atlas = Image.new('RGB', (cols * 512, ((n + cols - 1) // cols) * 512))
        set_rooms = []
        objs = collections.OrderedDict()
        doors = collections.OrderedDict()
        tot = collections.Counter()
        floor = collections.Counter()
        areas = collections.Counter()
        for i, r in enumerate(rlist):
            v = rooms[r]
            ax, ay = (i % cols) * 512, (i // cols) * 512
            atlas.paste(Image.open(v['dir'] / 'room.png').convert('RGB'), (ax, ay))
            grid = classify(v['dir'] / 'room.png', sigs)
            names = {o['stream_index'] if 'stream_index' in o else j: o for j, o in enumerate(v['ds']['objects'])}
            # visible owner per cell
            owner = {}
            cases = v['tr'].get('cases', [])
            for order, c in enumerate(cases):
                lay = c.get('object_layer', 0)
                for t in c['tiles']:
                    key = (t['x_tile'], t['y_tile'])
                    if not (0 <= key[0] < 64 and 0 <= key[1] < 64):
                        continue
                    rank = (PREC.get(t.get('layer', lay), 0), order)
                    if key not in owner or rank >= owner[key][0]:
                        owner[key] = (rank, order)
            owned = collections.defaultdict(collections.Counter)
            for key, (_, order) in owner.items():
                owned[order][grid[key[1]][key[0]]] += 1
            for y in range(64):
                for x in range(64):
                    if (x, y) not in owner and grid[y][x] in 'VN':
                        floor[grid[y][x]] += 1
            for order, c in enumerate(cases):
                if not c['tiles']:
                    continue
                xs = [t['x_tile'] for t in c['tiles']]
                ys = [t['y_tile'] for t in c['tiles']]
                bb = [max(0, min(xs)), max(0, min(ys)), min(63, max(xs)), min(63, max(ys))]
                oid = c['object_id']
                o = names.get(c.get('object_index'), {})
                k = '%s/%d' % (oid, c.get('object_layer', 0))
                e = objs.setdefault(k, dict(id=oid, layer=c.get('object_layer', 0), name=o.get('name', ''),
                                            n=0, rooms=[], V=0, N=0, inst=[]))
                e['n'] += 1
                if r not in e['rooms']:
                    e['rooms'].append(r)
                cnt = owned.get(order, collections.Counter())
                e['V'] += cnt['V']
                e['N'] += cnt['N']
                tot['V'] += cnt['V']
                tot['N'] += cnt['N']
                e['inst'].append(dict(room=r, ri=i, bb=bb, vis=cnt['V'] + cnt['N'], V=cnt['V'], size=c.get('size'),
                                      x=c.get('object_x'), y=c.get('object_y')))
            for dr in v['ds'].get('doors', []):
                b = dr.get('bounds_px') or {}
                if not b:
                    continue
                bb = [b['x'] // 8, b['y'] // 8, (b['x'] + b['width'] - 1) // 8, (b['y'] + b['height'] - 1) // 8]
                cnt = collections.Counter(grid[y][x] for y in range(bb[1], min(64, bb[3] + 1))
                                          for x in range(bb[0], min(64, bb[2] + 1)))
                k = '%s/%s' % (dr.get('type_id'), dr.get('direction'))
                e = doors.setdefault(k, dict(type=dr.get('type'), type_id=dr.get('type_id'), dir=dr.get('direction'),
                                             n=0, rooms=[], V=0, N=0, inst=[]))
                e['n'] += 1
                if r not in e['rooms']:
                    e['rooms'].append(r)
                e['V'] += cnt['V']
                e['N'] += cnt['N']
                e['inst'].append(dict(room=r, ri=i, bb=bb, vis=cnt['V'] + cnt['N'], V=cnt['V']))
            nm = v['ds'].get('room_name', '')
            areas[area(nm)] += 1
            set_rooms.append(dict(id=r, name=nm, ax=ax, ay=ay, v=bitmask(grid, 'V'),
                                  blockset=v['m'].get('main_blockset'),
                                  vshare=round(sum(row.count('V') for row in grid) /
                                               max(1, sum(row.count('V') + row.count('N') for row in grid)), 3)))
        atlas_name = 'atlas/%s.png' % kit
        atlas.save(site_dir / atlas_name, optimize=True)

        olist = [_finish(e) for e in objs.values()]
        dlist = [_finish(e) for e in doors.values()]
        vis = tot['V'] + tot['N']
        set_v = tot['V'] / vis if vis else 0
        for e in olist:
            e['auto'] = None
            visn = e['V'] + e['N']
            if visn >= 4 and e['vshare'] is not None:
                if e['vshare'] >= 0.5:
                    e['auto'] = 'vanilla'
                elif e['vshare'] >= 0.25:
                    e['auto'] = 'mixed'
        for e in dlist:
            e['auto'] = None
            visn = e['V'] + e['N']
            if visn >= 4 and e['vshare'] is not None and e['vshare'] >= 0.5:
                e['auto'] = 'vanilla'
        olist.sort(key=lambda e: (e['auto'] is None, -(e['vshare'] or 0) if e['auto'] else 0, e['id']))
        dlist.sort(key=lambda e: (e['auto'] is None, e['type_id'] or '', e['dir'] or ''))
        label = ' / '.join(a for a, _ in areas.most_common(2) if a)
        fl = floor['V'] / max(1, floor['V'] + floor['N'])
        data['sets'].append(dict(kit=kit, group=group_of(kit), label=label or kit, atlas=atlas_name,
                                 cols=cols, rooms=set_rooms, objects=olist, doors=dlist,
                                 vshare=round(set_v, 3), floor_vshare=round(fl, 3)))
        log(f"  {kit:30s} rooms={n:3d} objs={len(olist):3d} doors={len(dlist):2d} "
            f"vanilla={set_v:.0%} floor={fl:.0%} auto={sum(1 for e in olist if e['auto'])}")

    (site_dir / 'data.json').write_text(json.dumps(data, separators=(',', ':')))
    return data

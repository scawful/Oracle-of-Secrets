#!/usr/bin/env python3
"""Dungeon graphics object review: build the review site for any ROM, then serve it locally.

  build  render every requested room with z3ed, compare 8x8 cells with vanilla
         ALTTP shapes, cut object/door cards, attach Minish Cap donor crops,
         and write <out>/site (index.html, data.json, atlas/, donors/).
  serve  serve <out>/site on 127.0.0.1 with GET/PUT /api/flags backed by
         <out>/flags.json (the reviewer's verdicts; agents read that file).
  merge-flags  merge exported flag JSON files into <out>/flags.json.

z3ed is only used for read-only commands (dungeon-describe-room, dungeon-render,
dungeon-object-validate --trace-out, gfx-room-export). The tool never writes a
ROM: it hashes --rom and the project file before and after and fails if either
changed. See README.md in this folder.
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import datetime as dt
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
sys.path.insert(0, str(HERE))

DEFAULT_PROJECT = Path.home() / 'Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/project.yaze'
DEFAULT_VANILLA = Path.home() / 'src/hobby/roms/Legend of Zelda, The - A Link to the Past (USA).sfc'
VANILLA_SHA1 = '6d4f10a8b10e10dbe624cb23cf03b88bb8252973'  # canonical US ALTTP
DEFAULT_Z3ED = Path.home() / 'src/hobby/yaze/build/bin/z3ed'
DEFAULT_CACHE = Path(os.environ.get('XDG_CACHE_HOME', str(Path.home() / '.cache'))) / 'oos-gfx-review'
DEFAULT_PORT = 55275
ALL_ROOMS = list(range(0x000, 0x150))
VANILLA_ROOMS = list(range(0x000, 0x128))
CMD_TIMEOUT = 300


# ---------------------------------------------------------------- helpers
def log(msg: str) -> None:
    print(msg, flush=True)


def file_hash(path: Path, algo: str = 'sha256') -> str:
    h = hashlib.new(algo)
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def parse_rooms(tokens) -> list[int]:
    """Hex room ids: 029 0x29 $29, and ranges 000-14F."""
    out = set()
    for tok in tokens:
        for part in str(tok).replace(',', ' ').split():
            part = part.strip()
            if not part:
                continue
            if '-' in part:
                a, b = part.split('-', 1)
                lo, hi = _hex(a), _hex(b)
                if hi < lo:
                    raise SystemExit(f'bad room range {part}')
                out.update(range(lo, hi + 1))
            else:
                out.add(_hex(part))
    bad = [r for r in out if not 0 <= r <= 0x1FF]
    if bad:
        raise SystemExit(f'room ids out of range: {bad}')
    return sorted(out)


def _hex(s: str) -> int:
    s = s.strip().lower().lstrip('$')
    if s.startswith('0x'):
        s = s[2:]
    try:
        return int(s, 16)
    except ValueError:
        raise SystemExit(f'not a hex room id: {s!r}') from None


def room_name(r: int) -> str:
    return '%03X' % r


def read_project_files(project: Path) -> dict:
    """[files] key=value pairs of a project.yaze."""
    files, section = {}, None
    for line in project.read_text(encoding='utf-8', errors='replace').splitlines():
        line = line.strip()
        if not line or line.startswith(('#', ';')):
            continue
        if line.startswith('[') and line.endswith(']'):
            section = line[1:-1]
            continue
        if section == 'files' and '=' in line:
            k, v = line.split('=', 1)
            files[k.strip()] = v.strip()
    return files


def resolve_z3ed(arg) -> Path:
    cands = [arg, os.environ.get('Z3ED'), DEFAULT_Z3ED, shutil.which('z3ed')]
    for c in cands:
        if c and Path(c).expanduser().is_file() and os.access(Path(c).expanduser(), os.X_OK):
            return Path(c).expanduser().resolve()
    raise SystemExit('z3ed not found: pass --z3ed PATH or set Z3ED')


SCRATCH_SKIP_PREFIXES = ('rom', 'project.yaze', 'backups', '.workspace')


def make_scratch_project(project: Path, code_folder: Path, dest_root: Path) -> Path:
    """Scratch copy of a project dir whose code folder points at `code_folder`.

    `z3ed dungeon-render --kit-source-root` does not change the render; rendering
    binds the project's code_folder. So: symlink every entry of the real project
    dir except the code folder (-> code_folder), ROMs, backups and .workspace;
    copy project.yaze as text. Nothing is ever written through the symlinks by
    the read-only commands this tool runs.
    """
    src = project.parent
    files = read_project_files(project)
    cf_name = (files.get('code_folder') or 'compiler-source').strip('/')
    if '/' in cf_name:
        raise SystemExit(f'code_folder {cf_name!r} is nested; --code-folder supports a top-level folder only')
    dest = dest_root / src.name
    if dest.exists():
        for e in dest.iterdir():
            if e.is_symlink() or e.is_file():
                e.unlink()
            else:
                raise SystemExit(f'refusing to clear {dest}: {e} is a real directory')
        dest.rmdir()
    dest.mkdir(parents=True)
    os.symlink(code_folder, dest / cf_name)
    for e in sorted(src.iterdir()):
        if e.name == cf_name or e.name.startswith(SCRATCH_SKIP_PREFIXES) or e.name.endswith('.lock'):
            continue
        os.symlink(e, dest / e.name)
    (dest / project.name).write_text(project.read_text(encoding='utf-8'), encoding='utf-8')
    return dest / project.name


def run(cmd, out_path: Path, err_path: Path) -> int:
    with open(out_path, 'w') as fo, open(err_path, 'w') as fe:
        try:
            return subprocess.run([str(c) for c in cmd], stdout=fo, stderr=fe, timeout=CMD_TIMEOUT).returncode
        except subprocess.TimeoutExpired:
            fe.write(f'\n[gfx_review] timeout after {CMD_TIMEOUT}s\n')
            return 124


def render_room(z3ed: Path, rom: Path, project: Path, r: int, rooms_dir: Path) -> dict:
    """The four z3ed calls of the 2026-12-06 prototype (batch.sh), unchanged."""
    R = room_name(r)
    o = rooms_dir / R
    o.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    rc = {}
    rc['describe'] = run([z3ed, 'dungeon-describe-room', '--room', f'0x{R}', '--rom', rom, '--project-context', project,
                          '--include-objects', '--format', 'json'], o / 'describe.json', o / 'describe.err')
    rc['render'] = run([z3ed, 'dungeon-render', f'--rom={rom}', f'--room=0x{R}', f'--output={o / "room.png"}',
                        f'--project-context={project}'], o / 'render.json', o / 'render.err')
    rc['validate'] = run([z3ed, 'dungeon-object-validate', '--rom', rom, '--room', f'0x{R}', '--trace-out',
                          o / 'trace.json', '--format', 'json', '--project-context', project],
                         o / 'validate.json', o / 'validate.err')
    rc['sheets'] = run([z3ed, 'gfx-room-export', f'--rom={rom}', '--room', f'0x{R}', '--png', o / 'sheets.png',
                        '--json', o / 'sheets.json', f'--project-context={project}'], Path(os.devnull), o / 'sheets.err')
    return {'room': R, 'rc': rc, 'seconds': round(time.time() - t0, 2)}


def parallel(fn, items, jobs, label):
    results, done, n = [], 0, len(items)
    with cf.ThreadPoolExecutor(max_workers=jobs) as ex:
        futs = [ex.submit(fn, it) for it in items]
        for f in cf.as_completed(futs):
            results.append(f.result())
            done += 1
            if done % 25 == 0 or done == n:
                log(f'  {label}: {done}/{n}')
    return results


def vanilla_library(z3ed: Path, vanilla_rom: Path, cache_dir: Path, jobs: int):
    import vsig
    sha1 = file_hash(vanilla_rom, 'sha1')
    if sha1 != VANILLA_SHA1:
        log(f'  warning: vanilla ROM SHA-1 {sha1} is not the canonical US cart {VANILLA_SHA1}')
    cache = cache_dir / f'vanilla_sigs_{sha1}.json'
    sigs = vsig.load_library(cache)
    if sigs is not None:
        log(f'  vanilla library: {len(sigs)} signatures (cache {cache})')
        return sigs, sha1, cache
    cache_dir.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix='vanilla_export_', dir=str(cache_dir)))
    try:
        def export(r):
            R = room_name(r)
            return run([z3ed, 'gfx-room-export', f'--rom={vanilla_rom}', '--room', f'0x{R}', '--png', tmp / f'{R}.png',
                        '--json', tmp / f'{R}.json'], Path(os.devnull), tmp / f'{R}.err')
        rcs = parallel(export, VANILLA_ROOMS, jobs, 'vanilla sheet export')
        for p in tmp.glob('*.json'):  # drop failed/partial exports
            if not p.with_suffix('.png').exists():
                p.unlink()
        sigs = vsig.build_library(tmp)
        vsig.save_library(sigs, cache, {'vanilla_sha1': sha1, 'rooms': len(VANILLA_ROOMS),
                                        'failed_exports': sum(1 for rc in rcs if rc)})
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    log(f'  vanilla library: {len(sigs)} signatures (built, cached at {cache})')
    return set(sigs), sha1, cache


def git_head(path: Path) -> str | None:
    try:
        return subprocess.run(['git', '-C', str(path), 'rev-parse', 'HEAD'], capture_output=True, text=True,
                              timeout=10).stdout.strip() or None
    except Exception:
        return None


# ---------------------------------------------------------------- commands
def cmd_build(a) -> int:
    import analyze
    import donor_manifest
    import donors_site
    from flags_server import FlagStore

    out = a.out.expanduser().resolve()
    site = out / 'site'
    work = a.work_dir.expanduser().resolve() if a.work_dir else out / 'work'
    rooms_dir = work / 'rooms'
    for d in (work, site, rooms_dir):
        d.mkdir(parents=True, exist_ok=True)
    project = a.project.expanduser().resolve()
    if not project.is_file():
        raise SystemExit(f'project file not found: {project}')
    pfiles = read_project_files(project)
    rom = (a.rom.expanduser() if a.rom else project.parent / pfiles.get('rom_filename', 'rom')).resolve()
    if not rom.is_file():
        raise SystemExit(f'ROM not found: {rom}')
    z3ed = resolve_z3ed(a.z3ed)
    rooms = parse_rooms(a.rooms) if a.rooms else ALL_ROOMS
    if a.rooms_file:
        rooms = sorted(set(rooms if a.rooms else []) | set(parse_rooms(a.rooms_file.read_text().split())))
    jobs = max(1, a.jobs)

    render_project = project
    if a.code_folder:
        code_folder = a.code_folder.expanduser().resolve()
        if not code_folder.is_dir():
            raise SystemExit(f'--code-folder is not a directory: {code_folder}')
        render_project = make_scratch_project(project, code_folder, work / 'project')
        log(f'scratch project: {render_project.parent} (code folder -> {code_folder})')

    rom_sha = file_hash(rom)
    proj_sha = file_hash(project)
    t0 = time.time()
    log(f'ROM {rom} sha256 {rom_sha}\nproject {project}\nz3ed {z3ed}\nrooms {len(rooms)}  jobs {jobs}  out {out}')

    # 1. render
    render_log = []
    if a.skip_render:
        missing = [room_name(r) for r in rooms if not (rooms_dir / room_name(r) / 'render.json').exists()]
        if missing:
            raise SystemExit(f'--skip-render but {len(missing)} rooms have no render: {missing[:8]}...')
        log(f'render: skipped (reusing {rooms_dir})')
        meta = work / 'render_inputs.json'
        if meta.exists() and json.loads(meta.read_text()).get('rom_sha256') != rom_sha:
            raise SystemExit(f'--skip-render: {rooms_dir} was rendered from another ROM ({meta}); drop --skip-render')
        prev = work / 'render_log.json'
        if prev.exists():
            want = {room_name(r) for r in rooms}
            render_log = [x for x in json.loads(prev.read_text()) if x['room'] in want]
    else:
        log('render:')
        render_log = sorted(parallel(lambda r: render_room(z3ed, rom, render_project, r, rooms_dir), rooms, jobs,
                                     'rooms'), key=lambda x: x['room'])
        (work / 'render_log.json').write_text(json.dumps(render_log, indent=1))
        (work / 'render_inputs.json').write_text(json.dumps(
            {'rom_sha256': rom_sha, 'project': str(project), 'render_project': str(render_project)}, indent=1))

    # 2. vanilla shape library
    log('vanilla:')
    vrom = a.vanilla_rom.expanduser().resolve()
    if not vrom.is_file():
        raise SystemExit(f'vanilla ROM not found: {vrom} (pass --vanilla-rom)')
    sigs, vsha1, vcache = vanilla_library(z3ed, vrom, a.cache_dir.expanduser(), jobs)

    # 3. analysis -> data.json + atlases
    today = dt.date.today().isoformat()
    source = {
        'label': a.label or f'{project.parent.stem} ROM {rom_sha[:8]}',
        'rom_name': rom.name, 'rom_sha256': rom_sha,
        'project': str(project), 'code_folder': str(a.code_folder.expanduser().resolve()) if a.code_folder else None,
        'z3ed': str(z3ed), 'vanilla_sha1': vsha1, 'rooms_requested': len(rooms),
        'tool_commit': git_head(HERE),
    }
    log('analyze:')
    data = analyze.build_site_data([rooms_dir / room_name(r) for r in rooms], site, sigs, source, today, log=log)

    # 4. donors
    man = donor_manifest.build_manifest(a.code_folder.expanduser().resolve() if a.code_folder else REPO)
    dstat = donors_site.build_donor_site(man, [s['kit'] for s in data['sets']], site, donor_manifest.DONOR_ALIAS)
    log(f"donors: {dstat['with_donors']}/{dstat['sets']} sets, {dstat['donor_files']} files, "
        f"{dstat['bytes'] / 1e6:.1f} MB; missing donor files {len(man['missing_donor_files'])}")

    # 5. page
    (site / 'index.html').write_text((HERE / 'site' / 'index.html').read_text(encoding='utf-8'), encoding='utf-8')

    # 6. flags
    store = FlagStore(out / 'flags.json')
    if a.seed_flags:
        for p in a.seed_flags:
            res = store.merge(json.loads(p.expanduser().read_text(encoding='utf-8')))
            log(f'flags: merged {p}: {res}')
    elif not store.path.exists():
        store.replace_all([])
    nflags = len(store.read())

    # 7. guard + receipt
    rom_after, proj_after = file_hash(rom), file_hash(project)
    if rom_after != rom_sha or proj_after != proj_sha:
        raise SystemExit(f'INPUT CHANGED DURING BUILD: rom {rom_sha}->{rom_after} project {proj_sha}->{proj_after}')
    bad = [x for x in render_log if any(x['rc'].values())]
    rendered = {room['id'] for s in data['sets'] for room in s['rooms']}
    receipt = {
        'generated_at': dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds'),
        'seconds': round(time.time() - t0, 1),
        'source': source, 'project_sha256': proj_sha, 'render_project': str(render_project),
        'work_dir': str(work), 'vanilla_rom': str(vrom), 'vanilla_cache': str(vcache), 'vanilla_signatures': len(sigs),
        'rooms_requested': [room_name(r) for r in rooms], 'rooms_in_site': sorted(rendered),
        'rooms_with_nonzero_rc': [{'room': x['room'], 'rc': x['rc']} for x in bad],
        'sets': len(data['sets']), 'objects': sum(len(s['objects']) for s in data['sets']),
        'doors': sum(len(s['doors']) for s in data['sets']),
        'donors': dstat, 'flags': nflags, 'inputs_unchanged': True,
    }
    (out / 'build.json').write_text(json.dumps(receipt, indent=1))
    log(f"done in {receipt['seconds']}s: {len(rendered)}/{len(rooms)} rooms in {receipt['sets']} sets, "
        f"{receipt['objects']} object kinds, {receipt['doors']} door kinds, {nflags} flags; "
        f"{len(bad)} rooms had a nonzero z3ed exit\n  site {site}\n  flags {store.path}\n  receipt {out / 'build.json'}")
    return 0


def cmd_serve(a) -> int:
    from flags_server import serve
    out = a.out.expanduser().resolve()
    site = out / 'site'
    if not (site / 'index.html').exists():
        raise SystemExit(f'no site at {site}: run build first')
    flags = (a.flags.expanduser().resolve() if a.flags else out / 'flags.json')
    serve(site, flags, a.port if a.port is not None else DEFAULT_PORT, fallback=a.port is None)
    return 0


def cmd_merge_flags(a) -> int:
    from flags_server import FlagStore
    store = FlagStore(a.flags.expanduser() if a.flags else a.out.expanduser() / 'flags.json')
    for p in a.files:
        res = store.merge(json.loads(p.expanduser().read_text(encoding='utf-8')))
        log(f'{p}: {res}')
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)

    b = sub.add_parser('build', help='render rooms and (re)generate <out>/site')
    b.add_argument('--out', type=Path, required=True,
                   help='output dir: site/, work/, flags.json, build.json (keep it outside git)')
    b.add_argument('--project', type=Path, default=DEFAULT_PROJECT, help=f'project.yaze (default {DEFAULT_PROJECT})')
    b.add_argument('--rom', type=Path, help='image to inspect (default: the project file rom_filename); read only')
    b.add_argument('--rooms', nargs='*', help='hex room ids or ranges, e.g. 029 0x30 000-14F (default 000-14F)')
    b.add_argument('--rooms-file', type=Path, help='file of hex room ids (whitespace separated)')
    b.add_argument('--code-folder', type=Path,
                   help='render with this source tree (e.g. a worktree) as the project code_folder, via a scratch '
                        'project in <out>/work/project')
    b.add_argument('--vanilla-rom', type=Path, default=DEFAULT_VANILLA,
                   help=f'vanilla US ALTTP image, SHA-1 {VANILLA_SHA1} (default {DEFAULT_VANILLA})')
    b.add_argument('--jobs', type=int, default=min(8, os.cpu_count() or 4), help='parallel z3ed rooms (default 8)')
    b.add_argument('--z3ed', help=f'z3ed binary (default $Z3ED, {DEFAULT_Z3ED}, or PATH)')
    b.add_argument('--label', help='source label shown in the page header (default: project + ROM hash)')
    b.add_argument('--cache-dir', type=Path, default=DEFAULT_CACHE, help=f'vanilla signature cache (default {DEFAULT_CACHE})')
    b.add_argument('--seed-flags', type=Path, nargs='*',
                   help='merge these flag JSON files into <out>/flags.json (newer ts wins)')
    b.add_argument('--work-dir', type=Path,
                   help='raw z3ed output, about 120 MB for all rooms (default <out>/work; use scratch when --out is in AFS)')
    b.add_argument('--skip-render', action='store_true', help='reuse <work-dir>/rooms; only re-analyze')
    b.set_defaults(fn=cmd_build)

    s = sub.add_parser('serve', help='serve <out>/site with the /api/flags endpoint on 127.0.0.1')
    s.add_argument('--out', type=Path, required=True, help='output dir of a build')
    s.add_argument('--port', type=int, help=f'port (default {DEFAULT_PORT}, or a free port if that is busy; 0 = any free port)')
    s.add_argument('--flags', type=Path, help='flags file (default <out>/flags.json)')
    s.set_defaults(fn=cmd_serve)

    m = sub.add_parser('merge-flags', help='merge exported flag JSON into <out>/flags.json (newer ts wins)')
    m.add_argument('--out', type=Path, required=True)
    m.add_argument('--flags', type=Path, help='flags file (default <out>/flags.json)')
    m.add_argument('files', type=Path, nargs='+')
    m.set_defaults(fn=cmd_merge_flags)

    a = ap.parse_args(argv)
    return a.fn(a)


if __name__ == '__main__':
    sys.exit(main())

"""Publish a Wall Kit Studio edit to the exact sheet and palette sources used by Asar."""
from __future__ import annotations

from contextlib import contextmanager
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from PIL import Image

import sheet_codec
import yaze_4bpp_kit as gfx

KIT_DIR = Path("Dungeons/Data/kits")
ART_DIR = Path("Data/graphics/editable/mc_kits")
MANIFEST = Path("Data/graphics/yaze_editable_manifest.json")


def read_json(path):
    return json.loads(path.read_text())


def write_json(path, doc, indent):
    path.write_text(json.dumps(doc, indent=indent) + "\n")


def color_words(value):
    try:
        words = [int(v, 16) for v in value.split(",")]
    except ValueError as exc:
        raise ValueError("Expected 16 comma-separated BGR555 words") from exc
    if len(words) != 16 or any(w < 0 or w > 0x7fff for w in words):
        raise ValueError("Expected 16 comma-separated BGR555 words in 0000..7FFF")
    return words


def _sheet(desc, slot):
    item = next(s for s in desc["sheets"] if s["slot"] == slot)
    return KIT_DIR / item["source"], item


def verify_binding(entry, grid, root):
    binding = entry["wall_kit"]
    pages = binding["pages"]
    if len(pages) * 32 != len(grid):
        raise ValueError("Runtime sheet count differs from the Studio page count")
    for idx, dest in enumerate(pages):
        desc = read_json(root / KIT_DIR / (dest["owner"] + ".kit.json"))
        source_path, sheet = _sheet(desc, dest["slot"])
        source = sheet_codec.text_to_grid((root / source_path).read_text())
        if grid[idx * 32:idx * 32 + 32] != source:
            raise ValueError(f"Studio page {idx + 1} differs from {source_path}")
        if hashlib.sha256(bytes(sheet_codec.grid_to_sheet(source))).hexdigest() != dest["decoded_sha256"]:
            raise ValueError(f"Stale sheet identity on Studio page {idx + 1}")
    desc = read_json(root / KIT_DIR / (binding["palette_owner"] + ".kit.json"))
    rows = {s["first"]: s["words"] for s in (desc.get("palette") or desc["expanded_palette"])["splices"]}
    spec = entry["palette_spec"]
    for key, targets in binding["palette_splices"].items():
        words = spec["bgr555_words"] if key == "primary" else spec["secondary"][key]
        if any([int(w.lstrip("$"), 16) for w in rows[first]] != words[1:8] for first in targets):
            raise ValueError(f"{key} differs from the kit's palette splice")


@contextmanager
def kit_lock(root):
    # Every kit uses the same manifest and generated ASM. Keep the lock outside
    # the checkout and on a stable inode across atomic file replacements.
    key = hashlib.sha256(os.fsencode(root)).hexdigest()
    with (Path(tempfile.gettempdir()) / f"oracle-wall-kit-{key}.lock").open("a+b") as lock:
        if os.name == "nt":
            import msvcrt
            if lock.tell() == 0:
                lock.write(b"0")
                lock.flush()
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl
            fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def _apply_palette(staged, entry, key, before, after):
    spec = entry["palette_spec"]
    binding = entry["wall_kit"]
    if key not in spec["editable_keys"]:
        raise ValueError(f"Palette {key!r} has no writable kit splice")
    current = spec["bgr555_words"] if key == "primary" else spec["secondary"][key]
    if current != before:
        raise ValueError("Palette changed on disk; reopen the kit before saving")
    if before[0] != after[0] or before[8:] != after[8:]:
        raise ValueError("Only color indices 1 through 7 are used by this dungeon ramp")
    path = staged / KIT_DIR / (binding["palette_owner"] + ".kit.json")
    desc = read_json(path)
    splices = (desc.get("palette") or desc["expanded_palette"])["splices"]
    for first in binding["palette_splices"][key]:
        splice = next(s for s in splices if s["first"] == first)
        if [int(w.lstrip("$"), 16) for w in splice["words"]] != before[1:8]:
            raise ValueError("Runtime colors changed; reopen the kit before saving")
        splice["words"] = [f"${w:04X}" for w in after[1:8]]
    if current == after:
        return
    desc["studio_edited"] = True
    current[:] = after
    write_json(path, desc, 1)


def _apply_graphics(staged, entry, manifest, src):
    from sync_yaze_editable_art import export_asset

    edited = {}
    for idx, dest in enumerate(entry["wall_kit"]["pages"]):
        owner, slot = dest["owner"], dest["slot"]
        path = staged / KIT_DIR / (owner + ".kit.json")
        desc = read_json(path)
        source_path, sheet = _sheet(desc, slot)
        grid = src[idx * 32:idx * 32 + 32]
        raw = bytes(sheet_codec.grid_to_sheet(grid))
        digest = hashlib.sha256(raw).hexdigest()
        source = staged / source_path
        prior = sheet_codec.grid_to_sheet(sheet_codec.text_to_grid(source.read_text()))
        if hashlib.sha256(prior).hexdigest() != sheet["decoded_sha256"]:
            raise ValueError(f"{source.name} has pending source edits; reconcile them before saving")
        if digest == sheet["decoded_sha256"]:
            continue
        if sheet["decoded_sha256"] != dest["decoded_sha256"]:
            raise ValueError(f"{owner} slot {slot} changed on disk; reopen before saving")
        writable = set(dest["editable_tiles"])
        for tile in range(64):
            start = tile * 24
            if tile not in writable and raw[start:start+24] != prior[start:start+24]:
                raise ValueError(f"{owner} slot {slot} tile ${tile:02X} is a protected glyph")
        desc["studio_edited"] = True
        source.write_text(sheet_codec.grid_to_text(grid))
        edited[owner, slot] = (sheet["decoded_sha256"], digest, gfx.encode_yaze_4bpp_sheet(grid))
        sheet["decoded_sha256"] = digest
        write_json(path, desc, 1)

    # Each room palette can have its own studio view of a shared physical sheet.
    # Patch just the corresponding page in sibling views, preserving other edits.
    for other in manifest["assets"]:
        if "wall_kit" not in other:
            continue
        path = staged / other["compiled_4bpp"]
        data = bytearray(path.read_bytes())
        changed = False
        for idx, dest in enumerate(other["wall_kit"]["pages"]):
            result = edited.get((dest["owner"], dest["slot"]))
            if result is None:
                continue
            old, new, packed = result
            pos = idx * gfx.YAZE_PAGE_BYTES
            end = pos + gfx.YAZE_PAGE_BYTES
            if other is not entry:
                grid = gfx.decode_yaze_4bpp_sheet(data[pos:end], 32)
                src_hash = hashlib.sha256(bytes(sheet_codec.grid_to_sheet(grid))).hexdigest()
                if src_hash not in (old, new):
                    raise ValueError(f"{other['id']} has pending changes to the same shared page")
            data[pos:end] = packed
            dest["decoded_sha256"] = new
            changed = True
        if changed:
            path.write_bytes(data)
            export_asset(other, root=staged)
    (staged / entry["compiled_4bpp"]).write_bytes(gfx.encode_yaze_4bpp_sheet(src))


def _same_png(first, second):
    with Image.open(io.BytesIO(first)) as a, Image.open(io.BytesIO(second)) as b:
        return (a.size == b.size and a.mode == b.mode and a.tobytes() == b.tobytes()
                and a.convert("RGBA").tobytes() == b.convert("RGBA").tobytes())


def _guard_editable_files(staged, original, changes):
    """Reject replacing another pending Studio export, including a shared sheet view."""
    from sync_yaze_editable_art import export_asset
    canonical = staged / "before"
    manifest = json.loads(original[MANIFEST])
    for entry in manifest["assets"]:
        if "wall_kit" not in entry:
            continue
        outputs = {Path(p) for p in [entry["compiled_4bpp"], entry["editable_png"], entry["yaze_pal"],
                   entry["yaze_4bpp_bin"], *entry.get("companion_pals", {}).values()]}
        affected = outputs.intersection(changes)
        if not affected:
            continue
        source_pages = []
        for page in entry["wall_kit"]["pages"]:
            desc = json.loads(original[KIT_DIR / (page["owner"] + ".kit.json")])
            source, _ = _sheet(desc, page["slot"])
            grid = sheet_codec.text_to_grid(original[source].decode())
            source_pages.extend(grid)
        binary = canonical / entry["compiled_4bpp"]
        binary.parent.mkdir(parents=True, exist_ok=True)
        binary.write_bytes(gfx.encode_yaze_4bpp_sheet(source_pages))
        export_asset(entry, root=canonical)
        for out in affected:
            expected = (canonical / out).read_bytes()
            if out.suffix == ".png":
                if _same_png(original[out], changes[out]):
                    del changes[out]
                    continue
                if _same_png(original[out], expected):
                    continue
            if original[out] != expected:
                raise ValueError(f"{out.name} has pending edits; save or reconcile them before replacing it")


def _replace(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        tmp_path = Path(tmp.name)
    try:
        tmp_path.write_bytes(data)
        os.chmod(tmp_path, path.stat().st_mode)
        os.replace(tmp_path, path)
    finally:
        tmp_path.unlink(missing_ok=True)


def _generate(root, source_root, *, check=False):
    # Some room-scoped sheets live outside Dungeons (for example D1 giant props).
    for descriptor in (root / KIT_DIR).glob("*.kit.json"):
        kit = read_json(descriptor)
        for sheet in kit.get("sheets", []) + kit.get("room_sheets", []):
            original = (source_root / KIT_DIR / sheet["source"]).resolve()
            rel = original.relative_to(source_root)
            if not (root / rel).is_file():
                (root / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(original, root / rel)
    scripts = root / "Scripts/Generate"
    scripts.mkdir(parents=True)
    for name in ["gen_wall_profiles.py", "kit_hand_edits.py", "sync_yaze_editable_art.py", "yaze_4bpp_kit.py", "sheet_codec.py", "lz2.py"]:
        shutil.copyfile(Path(__file__).with_name(name), scripts / name)
    cmd = [sys.executable, scripts / "gen_wall_profiles.py", "build"]
    if check:
        cmd.append("--check")
    result = subprocess.run(cmd, cwd=root, capture_output=True, text=True)
    if result.returncode:
        detail = (result.stderr or result.stdout).strip()
        if check:
            raise ValueError(f"Pending changes to runtime build outputs; reconcile them before saving. {detail}")
        raise ValueError(detail)


def apply_edit(root, asset_id, *, png=None, binary=None, palette_key=None, colors=None, expected=None):
    from sync_yaze_editable_art import get_asset_entry, export_asset, _primary_strip_palette

    root = Path(root).resolve()
    with kit_lock(root), tempfile.TemporaryDirectory(prefix="oracle-kit-") as tmp:
        staged = Path(tmp)
        shutil.copytree(root / "Dungeons", staged / "Dungeons")
        shutil.copytree(root / ART_DIR, staged / ART_DIR)
        shutil.copyfile(root / MANIFEST, staged / MANIFEST)
        manifest = read_json(staged / MANIFEST)
        entry = get_asset_entry(asset_id, manifest)
        # Snapshot before editing. Check for external writes again before publish.
        paths = {MANIFEST, KIT_DIR / "kits.asm", Path("Dungeons/Data/wall_profiles/wall_profiles.asm")}
        for desc in (staged / KIT_DIR).glob("*.kit.json"):
            paths.add(desc.relative_to(staged))
            for sheet in read_json(desc).get("sheets") or []:
                paths.add(KIT_DIR / sheet["source"])
                paths.add(KIT_DIR / f"{desc.name.split('.')[0]}.slot{sheet['slot']}.lz2")
        for asset in manifest["assets"]:
            if "wall_kit" in asset:
                paths.update(Path(p) for p in [asset["compiled_4bpp"], asset["editable_png"],
                             asset["yaze_4bpp_bin"], asset["yaze_pal"], *asset.get("companion_pals", {}).values()])
        original = {p: (staged / p).read_bytes() for p in paths}
        if palette_key is not None:
            if png is not None or binary is not None or colors is None or expected is None:
                raise ValueError("Palette changes require a key, new words and expected words")
            _apply_palette(staged, entry, palette_key, color_words(expected), color_words(colors))
        else:
            if (binary is None) == (png is None) or colors is not None or expected is not None:
                raise ValueError("Choose one graphic source or one named palette")
            height = entry["tile_layout"]["sheet_height"]
            if binary is not None:
                src = gfx.decode_yaze_4bpp_sheet(Path(binary).read_bytes(), height)
            else:
                src = gfx.decode_editable_png(Path(png), height, _primary_strip_palette(entry, None, root=root))
            _apply_graphics(staged, entry, manifest, src)
        export_asset(entry, root=staged)
        write_json(staged / MANIFEST, manifest, 2)

        # Validate output sizes and the complete stream-bank allocation before
        # publishing. The generator derives its project root from its own path.
        _generate(staged, root)
        changes = {p: (staged / p).read_bytes() for p in paths if (staged / p).read_bytes() != original[p]}
        _guard_editable_files(staged, original, changes)
        if any(p.suffix in {".asm", ".lz2"} for p in changes):
            # A full generation can also replace unrelated hand-edited runtime
            # streams. Check the existing authored sources before publishing.
            baseline = staged / "baseline"
            shutil.copytree(root / "Dungeons", baseline / "Dungeons")
            shutil.copytree(root / ART_DIR, baseline / ART_DIR)
            shutil.copyfile(root / MANIFEST, baseline / MANIFEST)
            _generate(baseline, root, check=True)
        for p in paths:
            if (root / p).read_bytes() != original[p]:
                raise ValueError(f"{p} changed during the save; retry after reopening")
        published = []
        try:
            for p, data in changes.items():
                _replace(root / p, data)
                published.append(p)
        except BaseException:
            for p in reversed(published):
                _replace(root / p, original[p])
            raise
        return len(changes)

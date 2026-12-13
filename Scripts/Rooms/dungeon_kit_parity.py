#!/usr/bin/env python3
"""Parity checks for dungeon wall kits, legacy tile-pattern overrides, and renders.

Subcommands:
  overlay-ab          A/B render rooms on a disposable /tmp project copy with
                      vs without `dungeon_tile_patterns=` to detect legacy
                      house-wall overrides.
  extent-containment  Diff before/after 512x512 room renders against
                      `z3ed dungeon-object-extents` for selected object IDs to
                      prove zero stray pixel bleed outside owned bounds.
  bg-words            Compare a Mesen2 `$7E2000` tilemap `.bin` dump against a
                      `.words.json` wall profile for declared Tile8 contacts.

Exit codes:
  0  Check completed cleanly (and passed for gating checks).
  1  Parity finding (stray bleed, mismatched BG words, or `--fail-on-diff`).
  2  Invalid input, missing artifact, or `z3ed` execution failure.
"""
from __future__ import annotations

import argparse
from hashlib import sha1, sha256
import json
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory
from typing import Any

from PIL import Image, ImageChops, ImageDraw

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_WALL_PROFILES = REPO_ROOT / "Dungeons/Data/wall_profiles/wall_profiles.json"
ROOM_PX = 512
TILE8 = 8
GRID_TILES = 64
PLANE_WORDS = GRID_TILES * GRID_TILES  # 4096 words = 8192 bytes ($7E2000..$7E3FFF)

# Wall class -> (default_w, default_h, expected_words, layout_mode)
# Layout modes match ALTTP RoomDrawObjectData ($00:9B52) drawer indexing:
#   row_major_mod_h : words[(row % 2) * 4 + col]  (4x2 vertical walls, repeats vertically)
#   col_major_mod_w : words[(col % 2) * 4 + row]  (2x4 horizontal walls, repeats horizontally)
#   col_major       : words[col * height + row]   (4x4 corners, 4x3 / 3x4 wall features)
WALL_SHAPE_LAYOUTS: dict[str, tuple[int, int, int, str]] = {
    **{f"{obj:03X}": (2, 4, 8, "col_major_mod_w") for obj in (0x001, 0x002, 0x003, 0x004)},
    **{f"{obj:03X}": (4, 2, 8, "row_major_mod_h") for obj in (0x061, 0x062, 0x063, 0x064)},
    **{f"{obj:03X}": (4, 4, 16, "col_major") for obj in range(0x100, 0x110)},
    **{f"{obj:03X}": (4, 3, 12, "col_major") for obj in (0x03A, 0x03B)},
    **{f"{obj:03X}": (3, 4, 12, "col_major") for obj in (0x076, 0x077, 0x081, 0x082)},
}

TILE_PATTERNS_RE = re.compile(r"(?m)^[ \t]*dungeon_tile_patterns[ \t]*=[ \t]*(.*?)[ \t]*\r?$")
TILE_PATTERNS_STRIP_RE = re.compile(r"(?m)^[ \t]*dungeon_tile_patterns[ \t]*=.*\r?\n?")
ROM_FILENAME_RE = re.compile(r"(?m)^[ \t]*rom_filename[ \t]*=.*$")
EXPECTED_HASH_RE = re.compile(r"(?m)^[ \t]*expected_hash[ \t]*=.*$")
CODE_FOLDER_RE = re.compile(r"(?m)^([ \t]*code_folder[ \t]*=[ \t]*)(.*?)[ \t]*\r?$")

SKIP_BUNDLE_PREFIXES = ("rom", "backups", "project.yaze", "output", ".workspace")


class ParityError(ValueError):
    """Invalid input, missing dependency, or failed external CLI step."""


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Tools"))
import oracle_render


def default_z3ed(explicit: str | None = None) -> str:
    return str(oracle_render.resolve_tool(explicit or os.environ.get("Z3ED")))


def extract_json(text: str, source: str = "z3ed output") -> dict[str, Any]:
    """Parse the first JSON object emitted in CLI stdout."""
    idx = text.find("{")
    if idx < 0:
        raise ParityError(f"Expected JSON object in {source}, got: {text.strip()[:240]}")
    try:
        data = json.loads(text[idx:])
    except json.JSONDecodeError as exc:
        raise ParityError(f"Invalid JSON in {source}: {exc}") from exc
    if not isinstance(data, dict):
        raise ParityError(f"Expected JSON object root in {source}")
    return data


def run_z3ed(z3ed_bin: str, args: list[str]) -> dict[str, Any]:
    try:
        proc = subprocess.run([z3ed_bin, *args], capture_output=True, text=True)
    except OSError as exc:
        raise ParityError(f"Failed to launch {z3ed_bin!r}: {exc}") from exc
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout).strip()[:400]
        raise ParityError(f"{z3ed_bin} {' '.join(args)} failed (rc={proc.returncode}): {detail}")
    return extract_json(proc.stdout, source=f"{z3ed_bin} {args[0]}")


def parse_room_id(raw: str | int) -> int:
    """Parse a dungeon room ID (accepts int, 0x98, $98, or bare hex like 98 / 0DB)."""
    if isinstance(raw, bool):
        raise ParityError(f"Invalid room id: {raw!r}")
    if isinstance(raw, int):
        val = raw
    else:
        s = str(raw).strip()
        if not s:
            raise ParityError("Empty room id")
        try:
            if s.startswith("$"):
                val = int(s[1:], 16)
            elif s.lower().startswith("0x"):
                val = int(s[2:], 16)
            else:
                val = int(s, 16)
        except ValueError as exc:
            raise ParityError(f"Invalid room id {raw!r}: {exc}") from exc
    if not 0 <= val <= 0xFFFF:
        raise ParityError(f"Room id out of range: {raw!r}")
    return val


def parse_room_list(raw_items: list[str]) -> list[int]:
    rooms: list[int] = []
    seen: set[int] = set()
    for item in raw_items:
        for tok in str(item).split(","):
            tok = tok.strip()
            if not tok:
                continue
            rid = parse_room_id(tok)
            if rid not in seen:
                seen.add(rid)
                rooms.append(rid)
    if not rooms:
        raise ParityError("No room IDs provided")
    return rooms


def parse_object_id(raw: str | int) -> int:
    """Parse an object ID (supports int, $XX, 0xXX, hex letters, or decimal int)."""
    if isinstance(raw, bool):
        raise ParityError(f"Invalid object id: {raw!r}")
    if isinstance(raw, int):
        val = raw
    else:
        s = str(raw).strip()
        if not s:
            raise ParityError("Empty object id")
        try:
            if s.startswith("$"):
                val = int(s[1:], 16)
            elif s.lower().startswith("0x"):
                val = int(s[2:], 16)
            elif any(ch in "abcdefABCDEF" for ch in s):
                val = int(s, 16)
            else:
                val = int(s, 0)
        except ValueError as exc:
            raise ParityError(f"Invalid object id {raw!r}: {exc}") from exc
    if not 0 <= val <= 0xFFF:
        raise ParityError(f"Object id out of range (0..0xFFF): {raw!r}")
    return val


def parse_id_spec(raw: str) -> set[int]:
    """Parse comma-separated object IDs or inclusive a-b ranges."""
    ids: set[int] = set()
    for tok in str(raw).split(","):
        tok = tok.strip()
        if not tok:
            continue
        if "-" in tok:
            parts = tok.split("-", 1)
            lo, hi = parse_object_id(parts[0]), parse_object_id(parts[1])
            if hi < lo:
                raise ParityError(f"Inverted object ID range: {tok!r}")
            ids.update(range(lo, hi + 1))
        else:
            ids.add(parse_object_id(tok))
    if not ids:
        raise ParityError("No object IDs provided")
    return ids


def parse_word(raw: str | int) -> int:
    if isinstance(raw, bool):
        raise ParityError(f"Invalid tile word: {raw!r}")
    if isinstance(raw, int):
        val = raw
    else:
        s = str(raw).strip()
        if s.startswith("$"):
            val = int(s[1:], 16)
        elif s.lower().startswith("0x"):
            val = int(s[2:], 16)
        else:
            val = int(s, 16)
    if not 0 <= val <= 0xFFFF:
        raise ParityError(f"Tile word out of range: {raw!r}")
    return val


def normalize_shape(raw: str | int) -> str:
    if isinstance(raw, int) and not isinstance(raw, bool):
        return f"{raw:03X}"
    s = str(raw).strip()
    if s.startswith("$"):
        s = s[1:]
    elif s.lower().startswith("0x"):
        s = s[2:]
    try:
        return f"{int(s, 16):03X}"
    except ValueError as exc:
        raise ParityError(f"Invalid wall shape class {raw!r}: {exc}") from exc


def load_rgb_image(path: Path, *, require_512: bool = False) -> Image.Image:
    if not path.is_file():
        raise ParityError(f"Image not found: {path}")
    with Image.open(path) as im:
        rgb = im.convert("RGB")
    if require_512 and rgb.size != (ROOM_PX, ROOM_PX):
        raise ParityError(f"Expected 512x512 room image for {path}, got {rgb.size[0]}x{rgb.size[1]}")
    return rgb


def changed_binary_mask(before: Image.Image, after: Image.Image) -> Image.Image:
    """Return an 8-bit ('L') mask with 255 where any RGB channel differs, else 0."""
    if before.size != after.size:
        raise ParityError(f"Image dimension mismatch: {before.size} vs {after.size}")
    diff = ImageChops.difference(before, after)
    r, g, b = diff.split()
    return ImageChops.lighter(ImageChops.lighter(r, g), b).point(lambda i: 255 if i else 0)


def build_diff_overlay(
    base_rgb: Image.Image,
    primary_mask: Image.Image,
    *,
    secondary_mask: Image.Image | None = None,
) -> Image.Image:
    """Render a readable visual diff highlighting changed pixels over dimmed context."""
    dimmed = base_rgb.point(lambda c: int(c * 0.35))
    primary_tint = Image.new("RGB", base_rgb.size, (255, 48, 96))
    out = Image.composite(primary_tint, dimmed, primary_mask)
    if secondary_mask is not None:
        secondary_tint = Image.new("RGB", base_rgb.size, (0, 220, 255))
        out = Image.composite(secondary_tint, out, secondary_mask)
    return out


# ---------------------------------------------------------------------------
# Subcommand 1: overlay-ab
# ---------------------------------------------------------------------------

def resolve_project_bundle(project_path: Path, rom_override: Path | None) -> tuple[Path, Path, Path]:
    """Resolve (bundle_dir, project_yaze_path, rom_path) from a .yazeproj or .yaze."""
    if project_path.is_dir():
        bundle_dir = project_path
        yaze_file = bundle_dir / "project.yaze"
        if not yaze_file.is_file():
            candidates = sorted(bundle_dir.glob("*.yaze"))
            if len(candidates) != 1:
                raise ParityError(f"Could not find unique project.yaze in {bundle_dir}")
            yaze_file = candidates[0]
    elif project_path.is_file():
        yaze_file = project_path
        bundle_dir = project_path.parent
    else:
        raise ParityError(f"Project path not found: {project_path}")

    if rom_override is not None:
        rom_path = rom_override
    else:
        text = yaze_file.read_text(encoding="utf-8")
        m = re.search(r"(?m)^[ \t]*rom_filename[ \t]*=[ \t]*(.*?)[ \t]*\r?$", text)
        rel_rom = m.group(1).strip() if m and m.group(1).strip() else "rom"
        rom_path = Path(rel_rom) if Path(rel_rom).is_absolute() else (bundle_dir / rel_rom)
    if not rom_path.is_file():
        raise ParityError(f"Source ROM not found: {rom_path}")
    return bundle_dir, yaze_file, rom_path


def load_wall_profile_index(path: Path | None) -> dict[int, dict[str, Any]]:
    """Map room ID -> {group, profile, kit, world} from wall_profiles.json."""
    if path is None or not path.is_file():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    profiles = {p["name"]: p for p in data.get("profiles", [])}
    index: dict[int, dict[str, Any]] = {}
    for grp in data.get("groups", []):
        pname = grp.get("profile")
        pmeta = profiles.get(pname, {})
        for rtok in grp.get("rooms", []):
            rid = parse_room_id(rtok)
            index[rid] = {
                "group": grp.get("name"),
                "kind": grp.get("kind"),
                "world": grp.get("world", "light"),
                "profile": pname,
                "kit": pmeta.get("kit"),
            }
    return index


def stage_disposable_bundle(
    tmp_dir: Path,
    src_bundle: Path,
    src_yaze: Path,
    src_rom: Path,
) -> tuple[Path, Path, str, str | None, str]:
    """Create an isolated bundle copy in tmp_dir without modifying source inputs."""
    bundle = tmp_dir / "parity.yazeproj"
    bundle.mkdir(parents=True, exist_ok=True)
    dst_rom = bundle / "rom"
    shutil.copy2(src_rom, dst_rom)
    rom_bytes = dst_rom.read_bytes()
    rom_sha1 = sha1(rom_bytes).hexdigest()
    rom_sha256 = sha256(rom_bytes).hexdigest()

    for entry in src_bundle.iterdir():
        name = entry.name
        if any(name == p or name.startswith(p) for p in SKIP_BUNDLE_PREFIXES):
            continue
        if name.endswith(".lock"):
            continue
        (bundle / name).symlink_to(entry.resolve())

    raw_text = src_yaze.read_text(encoding="utf-8")
    pat_match = TILE_PATTERNS_RE.search(raw_text)
    legacy_pattern = pat_match.group(1).strip() if pat_match and pat_match.group(1).strip() else None

    if ROM_FILENAME_RE.search(raw_text):
        with_pat_text = ROM_FILENAME_RE.sub("rom_filename=rom", raw_text)
    else:
        with_pat_text = raw_text.rstrip("\n") + "\nrom_filename=rom\n"

    if EXPECTED_HASH_RE.search(with_pat_text):
        with_pat_text = EXPECTED_HASH_RE.sub(f"expected_hash={rom_sha1}", with_pat_text)
    else:
        with_pat_text = with_pat_text.rstrip("\n") + f"\nexpected_hash={rom_sha1}\n"

    def _resolve_code_folder(match: re.Match[str]) -> str:
        prefix, val = match.group(1), match.group(2).strip()
        if not val or val.startswith("/") or val.startswith("~"):
            return match.group(0)
        resolved = (src_bundle / val).resolve()
        return f"{prefix}{resolved}"

    with_pat_text = CODE_FOLDER_RE.sub(_resolve_code_folder, with_pat_text)
    without_pat_text = TILE_PATTERNS_STRIP_RE.sub("", with_pat_text)

    yaze_dst = bundle / "project.yaze"
    yaze_dst.write_text(with_pat_text, encoding="utf-8")
    return bundle, dst_rom, rom_sha256, legacy_pattern, without_pat_text


def _render_summary(receipt: dict[str, Any]) -> dict[str, Any]:
    keys = (
        "default_entrance_id",
        "default_entrance_source",
        "main_blockset",
        "default_main_blockset",
        "project_objects_without_data",
        "wall_profile_source",
        "legacy_tile_patterns_override_detected",
        "size_bytes",
    )
    return {k: receipt[k] for k in keys if k in receipt}


def _count_changed_tile8(mask: Image.Image) -> int:
    count = 0
    w_tiles = mask.width // TILE8
    h_tiles = mask.height // TILE8
    for ty in range(h_tiles):
        for tx in range(w_tiles):
            box = (tx * TILE8, ty * TILE8, (tx + 1) * TILE8, (ty + 1) * TILE8)
            if mask.crop(box).getbbox() is not None:
                count += 1
    return count


def run_overlay_ab(
    *,
    project_path: Path,
    rooms: list[int],
    rom_override: Path | None = None,
    wall_profiles_path: Path | None = DEFAULT_WALL_PROFILES,
    entrance: str | None = None,
    graphics_entrance: str | None = None,
    scale: float | None = None,
    diff_dir: Path | None = None,
    diff_png: Path | None = None,
    z3ed_bin: str | None = None,
) -> dict[str, Any]:
    if diff_png is not None and len(rooms) != 1:
        raise ParityError("--diff-png may only be used when checking a single room; use --diff-dir")

    src_bundle, src_yaze, src_rom = resolve_project_bundle(project_path, rom_override)
    wall_index = load_wall_profile_index(wall_profiles_path)
    z3ed = default_z3ed(z3ed_bin)
    if oracle_render.native_rom(src_rom):
        oracle_render.matched_project(src_rom, src_yaze)
        oracle_render.check_capabilities(z3ed, "dungeon-render")

    tmp_base = Path("/tmp") if Path("/tmp").is_dir() else None
    with TemporaryDirectory(prefix="oos_kit_overlay_ab_", dir=tmp_base) as td:
        tmp_dir = Path(td)
        bundle, dst_rom, rom_sha256, legacy_pattern, without_pat_text = stage_disposable_bundle(
            tmp_dir, src_bundle, src_yaze, src_rom
        )
        yaze_ctx = bundle / "project.yaze"
        with_pat_text = yaze_ctx.read_text(encoding="utf-8")

        arms: dict[str, dict[int, tuple[Path, dict[str, Any]]]] = {
            "with_patterns": {},
            "without_patterns": {},
        }
        arm_texts = [("with_patterns", with_pat_text), ("without_patterns", without_pat_text)]
        for arm_name, text in arm_texts:
            yaze_ctx.write_text(text, encoding="utf-8")
            for rid in rooms:
                png_out = tmp_dir / f"{rid:03X}-{arm_name}.png"
                cmd = [
                    "dungeon-render",
                    f"--room=0x{rid:02X}",
                    f"--rom={dst_rom}",
                    f"--project-context={yaze_ctx}",
                    f"--output={png_out}",
                    "--format=json",
                ]
                if entrance:
                    cmd.append(f"--entrance={entrance}")
                if graphics_entrance:
                    cmd.append(f"--graphics-entrance={graphics_entrance}")
                if scale is not None:
                    cmd.append(f"--scale={scale}")
                receipt = run_z3ed(z3ed, cmd)
                arms[arm_name][rid] = (png_out, receipt)

        if diff_dir is not None:
            diff_dir.mkdir(parents=True, exist_ok=True)

        room_results: list[dict[str, Any]] = []
        for rid in rooms:
            with_path, with_receipt = arms["with_patterns"][rid]
            without_path, without_receipt = arms["without_patterns"][rid]
            with_rgb = load_rgb_image(with_path)
            without_rgb = load_rgb_image(without_path)
            mask = changed_binary_mask(with_rgb, without_rgb)
            changed_pixels = mask.histogram()[255]
            bbox = list(mask.getbbox()) if mask.getbbox() else None
            total_pixels = with_rgb.width * with_rgb.height
            wall_meta = wall_index.get(rid)

            entry: dict[str, Any] = {
                "room_id": f"0x{rid:03X}",
                "wall_profile": wall_meta["profile"] if wall_meta else None,
                "wall_group": wall_meta["group"] if wall_meta else None,
                "wall_kit": wall_meta["kit"] if wall_meta else None,
                "wall_world": wall_meta["world"] if wall_meta else None,
                "changed_pixels": changed_pixels,
                "total_pixels": total_pixels,
                "changed_pct": round((changed_pixels / total_pixels) * 100.0, 4) if total_pixels else 0.0,
                "changed_tile8_cells": _count_changed_tile8(mask) if changed_pixels else 0,
                "bbox": bbox,
                "override_detected": changed_pixels > 0,
                "with_patterns_render": _render_summary(with_receipt),
                "without_patterns_render": _render_summary(without_receipt),
            }

            if diff_dir is not None:
                tag = f"{rid:03X}"
                with_copy = diff_dir / f"{tag}-with-patterns.png"
                without_copy = diff_dir / f"{tag}-without-patterns.png"
                diff_out = diff_dir / f"{tag}-diff.png"
                shutil.copy2(with_path, with_copy)
                shutil.copy2(without_path, without_copy)
                build_diff_overlay(without_rgb, mask).save(diff_out)
                entry["with_patterns_png"] = str(with_copy)
                entry["without_patterns_png"] = str(without_copy)
                entry["diff_png"] = str(diff_out)
            elif diff_png is not None:
                diff_png.parent.mkdir(parents=True, exist_ok=True)
                build_diff_overlay(without_rgb, mask).save(diff_png)
                entry["diff_png"] = str(diff_png)

            room_results.append(entry)

    rooms_with_diff = sum(1 for r in room_results if r["override_detected"])
    wall_rooms_with_diff = sum(1 for r in room_results if r["override_detected"] and r["wall_profile"])
    return {
        "subcommand": "overlay-ab",
        "project": str(src_yaze),
        "rom": str(src_rom),
        "rom_sha256": rom_sha256,
        "legacy_tile_patterns": legacy_pattern,
        "legacy_tile_patterns_present": legacy_pattern is not None,
        "wall_profiles_path": str(wall_profiles_path) if wall_profiles_path and wall_profiles_path.is_file() else None,
        "rooms_checked": len(room_results),
        "rooms_with_diff": rooms_with_diff,
        "wallsel_rooms_with_diff": wall_rooms_with_diff,
        "rooms": room_results,
    }


# ---------------------------------------------------------------------------
# Subcommand 2: extent-containment
# ---------------------------------------------------------------------------

def _extract_extents_list(data: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    root = data.get("Dungeon Object Extents", data)
    if not isinstance(root, dict) or not isinstance(root.get("objects"), list):
        raise ParityError("Extents JSON must contain 'Dungeon Object Extents.objects' or 'objects' array")
    units = root.get("units")
    if units is not None and units != "8px_tiles":
        raise ParityError(f"Unsupported extents units {units!r}; expected '8px_tiles'")
    return root, root["objects"]


def run_extent_containment(
    *,
    before_path: Path,
    after_path: Path,
    object_ids: set[int],
    extents_json: Path | None = None,
    room: int | None = None,
    rom_path: Path | None = None,
    pad_tiles: int = 0,
    diff_png: Path | None = None,
    z3ed_bin: str | None = None,
) -> dict[str, Any]:
    if pad_tiles < 0:
        raise ParityError("--pad-tiles must be >= 0")

    before_rgb = load_rgb_image(before_path, require_512=True)
    after_rgb = load_rgb_image(after_path, require_512=True)

    if extents_json is not None:
        if not extents_json.is_file():
            raise ParityError(f"Extents JSON not found: {extents_json}")
        raw_extents = json.loads(extents_json.read_text(encoding="utf-8"))
        extents_source = str(extents_json)
    elif room is not None and rom_path is not None:
        if not rom_path.is_file():
            raise ParityError(f"ROM not found: {rom_path}")
        z3ed = default_z3ed(z3ed_bin)
        raw_extents = run_z3ed(
            z3ed,
            ["dungeon-object-extents", f"--room=0x{room:02X}", f"--rom={rom_path}", "--format=json"],
        )
        extents_source = f"z3ed:{rom_path}:0x{room:03X}"
    else:
        raise ParityError("Provide either --extents-json or both --room and --rom")

    meta, objects = _extract_extents_list(raw_extents)
    mask = Image.new("L", (ROOM_PX, ROOM_PX), 0)
    pen = ImageDraw.Draw(mask)
    delta = changed_binary_mask(before_rgb, after_rgb)

    matched_objects: list[dict[str, Any]] = []
    for obj in objects:
        oid = parse_object_id(obj["id"] if "id" in obj else obj["id_hex"])
        if oid not in object_ids:
            continue
        tx, ty, tw, th = int(obj["x"]), int(obj["y"]), int(obj["w"]), int(obj["h"])
        x0 = max(0, (tx - pad_tiles) * TILE8)
        y0 = max(0, (ty - pad_tiles) * TILE8)
        x1 = min(ROOM_PX, (tx + tw + pad_tiles) * TILE8)
        y1 = min(ROOM_PX, (ty + th + pad_tiles) * TILE8)
        if x1 > x0 and y1 > y0:
            pen.rectangle((x0, y0, x1 - 1, y1 - 1), fill=255)
            inside_obj_px = delta.crop((x0, y0, x1, y1)).histogram()[255]
        else:
            inside_obj_px = 0
        matched_objects.append({
            "index": obj.get("index"),
            "id": oid,
            "id_hex": obj.get("id_hex", f"0x{oid:03X}"),
            "layer": obj.get("layer"),
            "x": tx,
            "y": ty,
            "w": tw,
            "h": th,
            "changed_pixels": inside_obj_px,
        })

    changed_pixels = delta.histogram()[255]
    outside = ImageChops.subtract(delta, mask)
    outside_pixels = outside.histogram()[255]
    inside_pixels = changed_pixels - outside_pixels
    unaccounted_bbox = list(outside.getbbox()) if outside.getbbox() else None
    contained = outside_pixels == 0

    if diff_png is not None:
        diff_png.parent.mkdir(parents=True, exist_ok=True)
        # Highlight changed pixels inside owned bounds in cyan and stray outside pixels in red.
        inside_only = ImageChops.multiply(delta, mask)
        build_diff_overlay(after_rgb, outside, secondary_mask=inside_only).save(diff_png)

    result: dict[str, Any] = {
        "subcommand": "extent-containment",
        "room_id": meta.get("room_id_hex") or (f"0x{room:03X}" if room is not None else None),
        "extents_source": extents_source,
        "selected_object_ids": [f"0x{oid:03X}" for oid in sorted(object_ids)],
        "pad_tiles": pad_tiles,
        "matched_object_count": len(matched_objects),
        "changed_pixels": changed_pixels,
        "inside_pixels": inside_pixels,
        "outside_pixels": outside_pixels,
        "unaccounted_bbox": unaccounted_bbox,
        "contained": contained,
        "matched_objects": matched_objects,
    }
    if diff_png is not None:
        result["diff_png"] = str(diff_png)
    return result


# ---------------------------------------------------------------------------
# Subcommand 3: bg-words
# ---------------------------------------------------------------------------

def _parse_kv_check(spec: str) -> dict[str, Any]:
    """Parse either `name:shape:x,y[:size]` or `shape=...,x=...,y=...` inline specs."""
    if "=" in spec:
        entry: dict[str, Any] = {}
        for part in spec.split(","):
            if "=" not in part:
                raise ParityError(f"Malformed key=value check token {part!r} in {spec!r}")
            k, v = part.split("=", 1)
            k = k.strip().lower()
            v = v.strip()
            if k in ("x", "y", "width", "height"):
                entry[k] = int(v, 0)
            else:
                entry[k] = v
        return entry

    parts = spec.split(":")
    if len(parts) not in (3, 4):
        raise ParityError(
            f"Check spec {spec!r} must be 'name:shape:x,y[:size]' or 'shape=...,x=...,y=...'"
        )
    name, shape, coords = parts[0].strip(), parts[1].strip(), parts[2].strip()
    if "," not in coords:
        raise ParityError(f"Expected x,y coordinates in check spec {spec!r}")
    xs, ys = coords.split(",", 1)
    entry = {
        "name": name,
        "shape": shape,
        "x": int(xs.strip(), 0),
        "y": int(ys.strip(), 0),
    }
    if len(parts) == 4 and parts[3].strip():
        dim_tok = parts[3].strip()
        if "x" in dim_tok.lower():
            ws, hs = dim_tok.lower().split("x", 1)
            entry["width"] = int(ws.strip(), 0)
            entry["height"] = int(hs.strip(), 0)
        else:
            norm = normalize_shape(shape)
            layout = WALL_SHAPE_LAYOUTS.get(norm)
            val = int(dim_tok, 0)
            if layout and layout[3] == "col_major_mod_w":
                entry["width"] = val
            else:
                entry["height"] = val
    return entry


def load_bg_word_checks(checks_json: Path | None, inline_checks: list[str]) -> list[dict[str, Any]]:
    checks: list[dict[str, Any]] = []
    if checks_json is not None:
        if not checks_json.is_file():
            raise ParityError(f"Checks JSON not found: {checks_json}")
        raw = json.loads(checks_json.read_text(encoding="utf-8"))
        if isinstance(raw, list):
            items = raw
        elif isinstance(raw, dict):
            items = raw.get("checks") or raw.get("contacts")
            if not isinstance(items, list):
                raise ParityError(f"Checks JSON {checks_json} must be a list or have 'checks'/'contacts'")
        else:
            raise ParityError(f"Unsupported checks JSON root in {checks_json}")
        checks.extend(items)
    for spec in inline_checks:
        checks.append(_parse_kv_check(spec))
    if not checks:
        raise ParityError("Provide at least one contact via --checks-json or --check")
    return checks


def expected_shape_words(shape: str, class_words_raw: list[str | int], width: int | None, height: int | None) -> tuple[int, int, list[int]]:
    if shape not in WALL_SHAPE_LAYOUTS:
        raise ParityError(
            f"Unsupported wall/corner shape {shape!r} (supported: {', '.join(sorted(WALL_SHAPE_LAYOUTS))})"
        )
    def_w, def_h, expected_len, mode = WALL_SHAPE_LAYOUTS[shape]
    if len(class_words_raw) != expected_len:
        raise ParityError(
            f"Shape {shape} expects {expected_len} words in profile, got {len(class_words_raw)}"
        )
    w = def_w if width is None else int(width)
    h = def_h if height is None else int(height)
    if w <= 0 or h <= 0:
        raise ParityError(f"Shape {shape} width/height must be positive, got {w}x{h}")
    words = [parse_word(tok) for tok in class_words_raw]

    if mode == "row_major_mod_h":
        if w != def_w:
            raise ParityError(f"Vertical wall shape {shape} has fixed width {def_w}, got {w}")
        expected = [words[(row % def_h) * def_w + col] for row in range(h) for col in range(w)]
    elif mode == "col_major_mod_w":
        if h != def_h:
            raise ParityError(f"Horizontal wall shape {shape} has fixed height {def_h}, got {h}")
        expected = [words[(col % def_w) * def_h + row] for row in range(h) for col in range(w)]
    else:
        if w != def_w or h != def_h:
            raise ParityError(f"Fixed shape {shape} requires {def_w}x{def_h}, got {w}x{h}")
        expected = [words[col * def_h + row] for row in range(h) for col in range(w)]
    return w, h, expected


def run_bg_words(
    *,
    tilemap_path: Path,
    words_path: Path,
    checks: list[dict[str, Any]],
    plane: str = "bg2",
) -> dict[str, Any]:
    if not tilemap_path.is_file():
        raise ParityError(f"Tilemap binary not found: {tilemap_path}")
    if not words_path.is_file():
        raise ParityError(f"Wall profile words JSON not found: {words_path}")

    raw_map = tilemap_path.read_bytes()
    if len(raw_map) == PLANE_WORDS * 2:
        if plane != "bg2":
            raise ParityError(f"8192-byte dump only contains BG2 ($7E2000), cannot select --plane={plane}")
        grid = struct.unpack("<4096H", raw_map)
    elif len(raw_map) == PLANE_WORDS * 4:
        offset = 0 if plane == "bg2" else PLANE_WORDS * 2
        grid = struct.unpack_from("<4096H", raw_map, offset)
    else:
        raise ParityError(
            f"Expected 8192-byte ($7E2000) or 16384-byte ($7E2000+$7E4000) tilemap dump, got {len(raw_map)} bytes"
        )

    profile_raw = words_path.read_bytes()
    profile_data = json.loads(profile_raw.decode("utf-8"))
    classes = profile_data.get("classes")
    if not isinstance(classes, dict):
        raise ParityError(f"Wall profile {words_path} missing 'classes' object")
    normalized_classes = {normalize_shape(k): v for k, v in classes.items()}

    results: list[dict[str, Any]] = []
    total_compared = 0
    total_mismatches = 0

    for idx, chk in enumerate(checks):
        if not isinstance(chk, dict):
            raise ParityError(f"Check #{idx} must be a JSON object")
        raw_shape = chk.get("shape") or chk.get("class")
        if raw_shape is None:
            raise ParityError(f"Check #{idx} missing 'shape' or 'class'")
        shape = normalize_shape(raw_shape)
        if shape not in normalized_classes:
            raise ParityError(f"Shape {shape} not defined in {words_path}")
        try:
            tx = int(chk["x"])
            ty = int(chk["y"])
        except (KeyError, TypeError, ValueError) as exc:
            raise ParityError(f"Check #{idx} invalid x/y coordinates: {exc}") from exc
        label = str(chk.get("name") or chk.get("check") or f"{shape}@{tx},{ty}")
        w, h, expected = expected_shape_words(
            shape,
            normalized_classes[shape],
            chk.get("width"),
            chk.get("height"),
        )
        if tx < 0 or ty < 0 or tx + w > GRID_TILES or ty + h > GRID_TILES:
            raise ParityError(
                f"Check {label!r} ({tx},{ty} {w}x{h}) exceeds 64x64 BG Tile8 bounds"
            )

        found = [grid[(ty + row) * GRID_TILES + tx + col] for row in range(h) for col in range(w)]
        if len(found) != len(expected):
            raise ValueError(
                f"Check {label!r} word count mismatch: found {len(found)} vs expected {len(expected)}"
            )
        differences = [
            {
                "tile8": [tx + i % w, ty + i // w],
                "actual": f"${actual:04X}",
                "expected": f"${want:04X}",
            }
            for i, (actual, want) in enumerate(zip(found, expected))
            if actual != want
        ]
        total_compared += len(expected)
        total_mismatches += len(differences)
        results.append({
            "check": label,
            "shape": shape,
            "x": tx,
            "y": ty,
            "width": w,
            "height": h,
            "compared_words": len(expected),
            "matched_words": len(expected) - len(differences),
            "differences": differences,
        })

    return {
        "subcommand": "bg-words",
        "profile": profile_data.get("profile"),
        "words_path": str(words_path),
        "words_sha256": sha256(profile_raw).hexdigest(),
        "tilemap_path": str(tilemap_path),
        "tilemap_sha256": sha256(raw_map).hexdigest(),
        "plane": plane,
        "checks_run": len(results),
        "total_compared_words": total_compared,
        "total_mismatches": total_mismatches,
        "passed": total_mismatches == 0,
        "checks": results,
    }


# ---------------------------------------------------------------------------
# CLI formatting & entrypoint
# ---------------------------------------------------------------------------

def format_text_report(report: dict[str, Any]) -> str:
    sub = report["subcommand"]
    lines: list[str] = []
    if sub == "overlay-ab":
        lines.append(
            f"overlay-ab: {report['rooms_checked']} rooms checked, "
            f"{report['rooms_with_diff']} with diff "
            f"(legacy_tile_patterns={report['legacy_tile_patterns']!r})"
        )
        for r in report["rooms"]:
            prof = f"{r['wall_group']}/{r['wall_profile']}" if r["wall_profile"] else "unmapped"
            lines.append(
                f"  {r['room_id']} [{prof}]: changed_pixels={r['changed_pixels']} "
                f"({r['changed_pct']:.2f}%), tile8={r['changed_tile8_cells']}, bbox={r['bbox']}"
            )
    elif sub == "extent-containment":
        status = "PASS" if report["contained"] else "FAIL"
        lines.append(
            f"extent-containment [{status}]: room={report['room_id']} "
            f"matched={report['matched_object_count']} changed={report['changed_pixels']} "
            f"inside={report['inside_pixels']} outside={report['outside_pixels']} "
            f"unaccounted_bbox={report['unaccounted_bbox']}"
        )
    elif sub == "bg-words":
        status = "PASS" if report["passed"] else "FAIL"
        lines.append(
            f"bg-words [{status}]: profile={report['profile']} plane={report['plane']} "
            f"compared={report['total_compared_words']} mismatches={report['total_mismatches']}"
        )
        for c in report["checks"]:
            lines.append(
                f"  {c['check']} ({c['shape']} @ {c['x']},{c['y']} {c['width']}x{c['height']}): "
                f"{c['matched_words']}/{c['compared_words']} matched"
            )
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="subcommand", required=True)

    p_ab = sub.add_parser(
        "overlay-ab",
        help="A/B render rooms with vs without dungeon_tile_patterns= on a disposable /tmp bundle copy",
    )
    p_ab.add_argument("--project", required=True, type=Path, help="Path to .yazeproj directory or project.yaze")
    p_ab.add_argument("--rooms", action="append", default=[], help="Room IDs (comma-separated hex, e.g. 0x98,0xB8,0xD8)")
    p_ab.add_argument("--room", action="append", default=[], dest="rooms", help="Single room ID (repeatable)")
    p_ab.add_argument("--rom", type=Path, default=None, help="Optional ROM override copied into disposable bundle")
    p_ab.add_argument(
        "--wall-profiles",
        type=Path,
        default=DEFAULT_WALL_PROFILES,
        help="Optional wall_profiles.json for annotating WallSel groups/profiles",
    )
    p_ab.add_argument("--entrance", default=None, help="Optional entrance ID forwarded to z3ed dungeon-render")
    p_ab.add_argument("--graphics-entrance", default=None, help="Optional graphics entrance ID forwarded to z3ed dungeon-render")
    p_ab.add_argument("--scale", type=float, default=None, help="Optional render scale passed to z3ed dungeon-render")
    p_ab.add_argument("--diff-dir", type=Path, default=None, help="Directory to save per-room with/without/diff PNGs")
    p_ab.add_argument("--diff-png", type=Path, default=None, help="Save diff PNG (only when checking 1 room)")
    p_ab.add_argument("--z3ed", default=None, help="Path to z3ed binary (default: $Z3ED or PATH)")
    p_ab.add_argument("--fail-on-diff", action="store_true", help="Exit 1 if any room has changed_pixels > 0")
    p_ab.add_argument("--out", type=Path, default=None, help="Optional JSON report output file")
    p_ab.add_argument("--format", choices=("json", "text"), default="json")

    p_ex = sub.add_parser(
        "extent-containment",
        help="Prove before/after 512x512 render diffs stay inside z3ed dungeon-object-extents bounds",
    )
    p_ex.add_argument("--before", required=True, type=Path, help="Before 512x512 room render PNG")
    p_ex.add_argument("--after", required=True, type=Path, help="After 512x512 room render PNG")
    p_ex.add_argument("--object-ids", required=True, help="Comma-separated IDs/ranges (e.g. 0x07,0x08,0x67,0x118-0x11B)")
    p_ex.add_argument("--extents-json", type=Path, default=None, help="Saved JSON from `z3ed dungeon-object-extents`")
    p_ex.add_argument("--room", default=None, help="Room ID (when querying z3ed dungeon-object-extents directly)")
    p_ex.add_argument("--rom", type=Path, default=None, help="ROM path (when querying z3ed dungeon-object-extents directly)")
    p_ex.add_argument("--pad-tiles", type=int, default=0, help="Optional Tile8 extent padding (default: 0)")
    p_ex.add_argument("--diff-png", type=Path, default=None, help="Optional visual containment diff PNG")
    p_ex.add_argument("--z3ed", default=None, help="Path to z3ed binary (default: $Z3ED or PATH)")
    p_ex.add_argument("--out", type=Path, default=None, help="Optional JSON report output file")
    p_ex.add_argument("--format", choices=("json", "text"), default="json")

    p_bg = sub.add_parser(
        "bg-words",
        help="Check dumped Mesen2 $7E2000 tilemap .bin against .words.json wall profile classes",
    )
    p_bg.add_argument("--tilemap", required=True, type=Path, help="Mesen2 $7E2000 tilemap dump (.bin)")
    p_bg.add_argument("--words", required=True, type=Path, help="Wall profile .words.json path")
    p_bg.add_argument("--checks-json", type=Path, default=None, help="JSON file of declared Tile8 contacts")
    p_bg.add_argument(
        "--check",
        action="append",
        default=[],
        help="Inline contact: 'name:shape:x,y[:len]' or 'shape=061,x=14,y=16,height=2'",
    )
    p_bg.add_argument("--plane", choices=("bg2", "bg1"), default="bg2", help="Tilemap plane (default: bg2)")
    p_bg.add_argument("--out", type=Path, default=None, help="Optional JSON report output file")
    p_bg.add_argument("--format", choices=("json", "text"), default="json")

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    exit_code = 0

    try:
        if args.subcommand == "overlay-ab":
            rooms = parse_room_list(args.rooms)
            report = run_overlay_ab(
                project_path=args.project,
                rooms=rooms,
                rom_override=args.rom,
                wall_profiles_path=args.wall_profiles,
                entrance=args.entrance,
                graphics_entrance=args.graphics_entrance,
                scale=args.scale,
                diff_dir=args.diff_dir,
                diff_png=args.diff_png,
                z3ed_bin=args.z3ed,
            )
            if args.fail_on_diff and report["rooms_with_diff"] > 0:
                exit_code = 1
        elif args.subcommand == "extent-containment":
            room_id = parse_room_id(args.room) if args.room is not None else None
            report = run_extent_containment(
                before_path=args.before,
                after_path=args.after,
                object_ids=parse_id_spec(args.object_ids),
                extents_json=args.extents_json,
                room=room_id,
                rom_path=args.rom,
                pad_tiles=args.pad_tiles,
                diff_png=args.diff_png,
                z3ed_bin=args.z3ed,
            )
            if not report["contained"]:
                exit_code = 1
        elif args.subcommand == "bg-words":
            checks = load_bg_word_checks(args.checks_json, args.check)
            report = run_bg_words(
                tilemap_path=args.tilemap,
                words_path=args.words,
                checks=checks,
                plane=args.plane,
            )
            if not report["passed"]:
                exit_code = 1
        else:
            raise ParityError(f"Unknown subcommand: {args.subcommand}")
    except ParityError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    if args.out is not None:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    if args.format == "json":
        print(json.dumps(report, indent=2))
    else:
        print(format_text_report(report))

    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())

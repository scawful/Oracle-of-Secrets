#!/usr/bin/env python3
"""Run a channel z3ed against a matched Oracle project, or print its binding."""
from __future__ import annotations

import argparse
import configparser
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

BUNDLE = Path.home() / "Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj"
CAPABILITIES = {"overworld-render": ("--source-root", "--graphics-preview", "--area-overlay"),
                "dungeon-render": ("--graphics-entrance", "--compiled-build-receipt")}


# Regular entrances used in the Oracle room graphics census. A room may also
# have additional direct entrances that select different graphics.
GROUP_GRAPHICS_ENTRANCES = {'d1': 0x26, 'd2_tail': 0x15, 'd3_kalyxo_castle': 0x04, 'd3_kalyxo_main': 0x28, 'd3_kalyxo_prison': 0x32,
        'd3_kalyxo_prison_4f': 0x32, 'd3_kalyxo_throne_059': 0x2b, 'd3_kalyxo_sewer': 0x28, 'd3_kalyxo_sewer_072': 0x28,
        'd6_goron_f1': 0x27, 'd6_goron_lower': 0x27, 'd8_aether_spire': 0x29, 'shrine_power': 0x03,
        'd1_shrine23_extra': 0x0c, 'wind_tribe_temple': 0x71}

def room_graphics_contexts(groups, entrances):
    """Choose a labeled primary view and retain all actual direct entrances."""
    direct = {}
    by_id = {}
    for row in entrances:
        if row["x"] or row["y"]:
            by_id[int(row["entrance"], 16)] = row
            direct.setdefault(int(row["room"], 16), []).append(row)
    group_entrances = dict(GROUP_GRAPHICS_ENTRANCES)
    groups_by_room = {}
    for group in groups:
        members = [int(room, 16) for room in group["rooms"]]
        for room in members:
            if group.get("world") != "abyss":
                groups_by_room.setdefault(room, group["name"])
        candidates = [row for room in members for row in direct.get(room, [])]
        if candidates and len({row["blockset"] for row in candidates}) == 1:
            group_entrances.setdefault(group["name"], int(candidates[0]["entrance"], 16))
    results = {}
    for room in direct.keys() | groups_by_room.keys():
        choices = sorted(direct.get(room, []), key=lambda e: int(e["entrance"], 16))
        preferred = group_entrances.get(groups_by_room.get(room))
        # Recorded route used for the Glacia CD room review.
        if room == 0xCD and 0x34 in by_id:
            preferred = 0x34
        selected = next((row for row in choices if int(row["entrance"], 16) == preferred), None)
        if selected is None and choices:
            selected = choices[0]
        mode = "direct" if selected else "group"
        if selected is None:
            selected = by_id.get(preferred)
        results[room] = {"entry": int(selected["entrance"], 16) if selected else None,
                         "mode": mode if selected else "default", "direct": choices}
    return results


def digest(path, algorithm="sha256"):
    return hashlib.new(algorithm, Path(path).read_bytes()).hexdigest()


def resolve_tool(explicit=None):
    requested = explicit or os.getenv("OOS_Z3ED_BIN")
    if requested:
        found = shutil.which(str(requested))
        if not found:
            raise ValueError(f"Requested z3ed is not executable: {requested}")
        return Path(found).resolve()
    channel = os.getenv("OOS_YAZE_CHANNEL", "daily")
    if channel not in ("dev", "daily", "release"):
        raise ValueError(f"Unknown Oracle tool channel {channel}")
    root = Path(os.getenv("OOS_YAZE_HOME", Path.home() / ".local/yaze")) / channel / "current"
    if not root.parent.parent.exists() and not os.getenv("OOS_YAZE_CHANNEL"):
        # CLI-only hosts install z3ed on PATH. Render capabilities are still checked.
        local = Path.home() / ".local/bin/z3ed"
        on_path = shutil.which("z3ed") or (local if os.access(local, os.X_OK) else None)
        if on_path:
            return Path(on_path).resolve()
        raise FileNotFoundError("z3ed executable not found on PATH or in ~/.local/bin")
    binary = (root / "z3ed").resolve(strict=True)
    info = dict(line.split("=", 1) for line in (binary.parent / "BUILD_INFO.txt").read_text().splitlines() if "=" in line)
    if (info.get("channel") != channel or info.get("dirty") != "false" or
            info.get("cli_sha256") != digest(binary)):
        raise ValueError(f"{binary} failed {channel} release receipt validation")
    return binary


def check_capabilities(binary, command):
    # Old qualified snapshots accept newer-looking flags and can still emit
    # incorrect pixels. Require a release that can identify its own build.
    banner = subprocess.check_output([str(binary), "--version"], text=True)
    fields = dict(line.strip().split(":", 1) for line in banner.splitlines() if ":" in line)
    if not fields.get("Commit", "").strip() or not fields.get("Channel", "").strip():
        raise ValueError(f"{binary} lacks the build identity required for Oracle renders")
    help_text = subprocess.check_output([str(binary), command, "--help"], text=True)
    missing = [flag for flag in CAPABILITIES.get(command, ()) if flag not in help_text]
    if missing:
        raise ValueError(f"{binary} lacks {command} capabilities: {', '.join(missing)}")


def matched_project(rom, project=None):
    rom = Path(rom).resolve(strict=True)
    if project is None and rom.name == "rom" and rom.parent.suffix == ".yazeproj":
        project = rom.with_name("project.yaze")
    if not project:
        raise ValueError(f"{rom} needs a matching --project-context")
    descriptor = Path(project).resolve(strict=True)
    cfg = configparser.ConfigParser(interpolation=None, strict=False, delimiters=("=",))
    cfg.read(descriptor, encoding="utf-8")
    expected = cfg.get("rom", "expected_hash", fallback="")
    if not expected or expected.lower() != digest(rom, "sha1"):
        raise ValueError(f"ROM SHA-1 does not match {descriptor} [rom] expected_hash={expected}")
    return descriptor, cfg


def check_overworld_binding(descriptor, cfg):
    source = descriptor.parent / cfg.get("files", "code_folder") / cfg.get("graphics_sheets", "source_spec")
    if digest(source, "sha1") != cfg.get("graphics_sheets", "source_spec_sha1"):
        raise ValueError(f"Graphics source spec differs from {descriptor}: {source}")
    preview = descriptor.parent / cfg.get("files", "overworld_graphics_preview")
    data = json.loads(preview.read_text())
    inputs = {str(source.resolve()): digest(source), str(preview.resolve()): digest(preview)}
    for sheet in json.loads(source.read_text())["sheets"]:
        path = (source.parent / sheet["source"]).resolve(strict=True)
        inputs[str(path)] = digest(path)
    resources = {r["path"]: r for r in data.get("resources", {}).values()}
    version = data.get("schema_version")
    if version == 1:
        transfers = [t for row in data["areas"] for t in row["transfers"]]
    elif version == 2:
        transfers = list(resources.values())
    else:
        raise ValueError(f"Unsupported graphics preview schema {version}")
    root = (descriptor.parent / cfg.get("files", "code_folder")).resolve()
    for relative in ("Config/module_flags.asm", "Config/feature_flags.asm", "Util/macros.asm",
                     "Data/graphics/d4_zora_sprite_sheets.json"):
        path = root / relative
        inputs[str(path)] = digest(path) if path.exists() else None
    for transfer in transfers:
        path = (preview.parent / transfer["path"]).resolve(strict=True)
        if str(path) not in inputs:
            inputs[str(path)] = digest(path)
        actual = inputs[str(path)]
        named_hash = path.name.split(".", 1)[0]
        expected = resources.get(transfer["path"], {}).get("sha256")
        if not expected and re.fullmatch(r"[0-9a-f]{64}", named_hash):
            expected = named_hash
        if path.stat().st_size != transfer["byte_count"] or (expected and actual != expected):
            raise ValueError(f"Preview transfer differs from manifest: {path}")
    for family in ("main_palette", "aux_palette", "anim_palette", "palette_set"):
        keys = [f"overworld_{family}_extension_{field}" for field in ("pc", "count", "abi")]
        # Historical projects bind the three palette tables and use legacy set selectors.
        # Once any set field is declared its complete ABI is required.
        if family == "palette_set" and not any(cfg.has_option("rom_addresses", k) for k in keys):
            continue
        pc, count, abi = (int(cfg.get("rom_addresses", k), 0) for k in keys)
        if pc <= 0 or count <= 0 or abi != 1:
            raise ValueError(f"Invalid project palette binding for {family}: PC, count and ABI 1 required")
        if family == "palette_set":
            # Yaze ABI 1 extends selectors $1F..$7F with four bytes per set in one LoROM bank.
            if count > 0x80 - 0x1F or not 0x200000 <= pc < 0x3F0000 or (pc & 0x7FFF) + 4 * count > 0x8000:
                raise ValueError("Invalid project palette-set extension bounds")

    return hashlib.sha256(json.dumps(inputs, sort_keys=True).encode()).hexdigest()

def dungeon_input_digest(descriptor, cfg):
    root = (descriptor.parent / cfg.get("files", "code_folder")).resolve()
    inputs = {root / "Data/graphics/dungeon_bg_sheets.json"}
    dirs = [root / folder for folder in ("Dungeons/Data/wall_profiles", "Dungeons/Data/kits",
            "Dungeons/Data/mc_kits", "Dungeons/Data/abyss_gbc", "Data/graphics/dungeon_bg",
            "Core/Generated/dungeon_bg_sheets/sheets")]
    for key in ("dungeon_tile_patterns", "hack_manifest_file", "palette_catalog_file"):
        location = cfg.get("files", key, fallback="")
        if location:
            path = (descriptor.parent / location).resolve(strict=True)
            inputs.add(path)
            if key == "hack_manifest_file":
                section = json.loads(path.read_text()).get("expanded_objects") or {}
                catalog = section.get("catalog_path")
                if catalog:
                    inputs.update({root / catalog, path.parent / catalog})
    objects = cfg.get("files", "custom_objects_folder", fallback="")
    if objects:
        dirs.append((descriptor.parent / objects).resolve())
    for folder in dirs:
        inputs.update(f for f in folder.rglob("*") if f.is_file() and
                      f.suffix in (".json", ".bin", ".lz2", ".pal", ".asm", ".txt", ".3bpp", ".4bpp"))
    hashes = {str(f): digest(f) if f.is_file() else None for f in inputs}
    hashes["room_policy"] = digest(__file__)
    return hashlib.sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest()


def native_rom(rom):
    with Path(rom).open("rb") as stream:
        stream.seek(0x147000)
        return stream.read(8) == b"OOSOW192"


def _parse_int_arg(raw):
    text = raw.strip()
    if text.startswith("$"):
        return int(text[1:], 16)
    return int(text, 0)


def _extract_flag_value(flags, name):
    prefix = f"--{name}="
    target = f"--{name}"
    found = None
    i = 0
    while i < len(flags):
        arg = flags[i]
        if arg.startswith(prefix):
            found = arg[len(prefix):]
        elif arg == target and i + 1 < len(flags):
            found = flags[i + 1]
            i += 1
        i += 1
    return found


def _ensure_build_import_path(graphics_root=None):
    candidates = []
    if graphics_root is not None:
        candidates.append(Path(graphics_root) / "Scripts/Build")
    candidates.append(Path(__file__).resolve().parents[1] / "Build")
    for folder in candidates:
        if folder.is_dir():
            text = str(folder)
            if text not in sys.path:
                sys.path.insert(0, text)


def resolve_rev5_parent_map(rom_path, screen_id, graphics_root=None):
    """Return the parent map ID for screen_id if rom_path is a rev5 OOSOW192 ROM."""
    rom_path = Path(rom_path)
    if not native_rom(rom_path):
        return None
    rom_bytes = rom_path.read_bytes()
    if len(rom_bytes) < 0x147010:
        return None
    revision = int.from_bytes(rom_bytes[0x147008:0x14700A], "little")
    if revision != 5:
        return None
    _ensure_build_import_path(graphics_root)
    import lyra_native_loaders as native
    installed = native.read_native_directory(rom_bytes, experimental_page_tile16=True)
    if installed is None:
        return None
    capacity, _, entries = installed
    if not (0 <= screen_id < capacity) or 7 not in entries:
        return None
    parent_addr, _ = entries[7]
    return rom_bytes[native.pc(parent_addr) + screen_id]


def discover_page_local_4bpp_packs(graphics_root):
    """Discover revision-5 page-local 4bpp building/prop packs under graphics_root."""
    if graphics_root is None:
        return {}
    directory = Path(graphics_root) / "Data/graphics/sea_zora_domain/buildings"
    if not directory.is_dir():
        return {}
    packs = {}
    for meta_path in sorted(directory.glob("*.json")):
        chr_path = meta_path.with_suffix(".4bpp")
        if not chr_path.is_file():
            continue
        try:
            data = json.loads(meta_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if (isinstance(data, dict)
                and {"parent", "sentinel_tile16", "tile16_patterns"} <= data.keys()
                and isinstance(data["parent"], int)
                and isinstance(data["sentinel_tile16"], int)
                and isinstance(data["tile16_patterns"], dict)):
            packs[int(data["parent"])] = {
                "name": meta_path.stem,
                "meta_path": meta_path,
                "chr_path": chr_path,
                "meta": data,
            }
    return packs


def _bgr555_to_rgb(word):
    r5 = word & 31
    g5 = (word >> 5) & 31
    b5 = (word >> 10) & 31
    return ((r5 << 3) | (r5 >> 2), (g5 << 3) | (g5 >> 2), (b5 << 3) | (b5 >> 2))


def _decode_4bpp_tile(raw_32):
    pixels = [0] * 64
    for y in range(8):
        p0 = raw_32[y * 2]
        p1 = raw_32[y * 2 + 1]
        p2 = raw_32[16 + y * 2]
        p3 = raw_32[16 + y * 2 + 1]
        row_off = y * 8
        for x in range(8):
            bit = 7 - x
            pixels[row_off + x] = (
                ((p0 >> bit) & 1)
                | (((p1 >> bit) & 1) << 1)
                | (((p2 >> bit) & 1) << 2)
                | (((p3 >> bit) & 1) << 3)
            )
    return pixels


def _load_rev5_terrain_plan(rom_path, descriptor, binary, graphics_root, plan_cache=None):
    rom_resolved = Path(rom_path).resolve(strict=True)
    desc_resolved = Path(descriptor).resolve(strict=True)
    root_resolved = Path(graphics_root).resolve(strict=True)
    cache_key = (str(rom_resolved), str(desc_resolved), str(root_resolved))
    if plan_cache is not None and cache_key in plan_cache:
        return plan_cache[cache_key]
    proc = subprocess.run(
        [str(binary), "overworld-export-native-source",
         "--rom", str(rom_resolved),
         "--project-context", str(desc_resolved),
         "--format", "json",
         "--experimental-page-tile16"],
        capture_output=True, text=True, timeout=120,
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"Native source export failed ({proc.returncode}): "
            + (proc.stderr + proc.stdout)[-2000:]
        )
    first = proc.stdout.find("{")
    if first < 0:
        raise RuntimeError("Native source export did not return JSON")
    exported = json.loads(proc.stdout[first:])
    _ensure_build_import_path(root_resolved)
    import special_overworld_resources as resources
    plan = resources.plan_saved_native_terrain(
        rom_resolved.read_bytes(),
        exported,
        graphics_root=root_resolved,
        experimental_page_tile16=True,
    )
    result = (exported, plan)
    if plan_cache is not None:
        plan_cache[cache_key] = result
    return result


def composite_page_local_4bpp_preview(
    image,
    *,
    parent_id,
    rom_path,
    descriptor,
    cfg,
    binary,
    graphics_root=None,
    plan_cache=None,
):
    """Composite rev5 page-local 4bpp pack tiles with compiled palettes onto an area image.

    Returns a metadata dict if a pack was applied, or None if no pack applies.
    """
    resolved_root = (
        Path(graphics_root).resolve(strict=True)
        if graphics_root is not None
        else (Path(descriptor).parent / cfg.get("files", "code_folder")).resolve(strict=True)
    )
    packs = discover_page_local_4bpp_packs(resolved_root)
    if parent_id not in packs:
        return None
    if resolve_rev5_parent_map(rom_path, parent_id, graphics_root=resolved_root) != parent_id:
        return None

    exported, plan = _load_rev5_terrain_plan(
        rom_path, descriptor, binary, resolved_root, plan_cache=plan_cache
    )
    area = next(
        (a for a in plan.get("areas", []) if a.get("parent_map_id") == parent_id),
        None,
    )
    if area is None or not area.get("terrain_plan_ready"):
        return None

    pack = packs[parent_id]
    pack_meta = pack["meta"]
    sentinel = int(pack_meta["sentinel_tile16"])
    tile_patterns = pack_meta["tile16_patterns"]
    if not any(e["tile16_id"] == sentinel for e in area.get("remaps", [])):
        return None

    from PIL import Image

    static_raw = bytes.fromhex(area["static_chr"]["payload_hex"])
    tiles_by_slot = {
        slot: static_raw[i * 32:(i + 1) * 32]
        for i, slot in enumerate(area["static_slots"])
    }
    palette_rgb = [_bgr555_to_rgb(w) for w in area["palette"]["words"]]
    remaps_by_map_tile = {}
    for entry in area.get("remaps", []):
        if str(entry["tile16_id"]) in tile_patterns:
            remaps_by_map_tile.setdefault(
                (entry["map_id"], entry["tile16_id"]), {}
            )[entry["quadrant"]] = entry["target_word"]
    if not remaps_by_map_tile:
        return None

    size_dims = {"small": (1, 1), "large": (2, 2), "wide": (2, 1), "tall": (1, 2)}
    cols, rows = size_dims[area["size"]]
    base_w, base_h = cols * 512, rows * 512
    sx = image.width / base_w
    sy = image.height / base_h
    scaled = image.size != (base_w, base_h)
    want_rgba = image.mode == "RGBA"

    decoded_chars = {}
    tile_cache = {}
    pages_by_id = {p["map_id"]: p for p in exported["native_source"]["pages"]}
    patched_cells = 0

    for map_id in area["maps"]:
        page = pages_by_id.get(map_id)
        if page is None:
            continue
        dx = map_id % 8 - parent_id % 8
        dy = map_id // 8 - parent_id // 8
        ox, oy = dx * 512, dy * 512
        for idx, tid in enumerate(page["tiles"]):
            quads = remaps_by_map_tile.get((map_id, tid))
            if not quads or len(quads) != 4:
                continue
            cache_key = (map_id, tid)
            tile_img = tile_cache.get(cache_key)
            if tile_img is None:
                tile_img = Image.new("RGBA" if want_rgba else "RGB", (16, 16))
                px_access = tile_img.load()
                for q, (qx, qy) in enumerate(((0, 0), (8, 0), (0, 8), (8, 8))):
                    tw = quads[q]
                    char = tw & 0x3FF
                    pal_row = (tw >> 10) & 7
                    hflip = bool(tw & 0x4000)
                    vflip = bool(tw & 0x8000)
                    indices = decoded_chars.get(char)
                    if indices is None:
                        indices = _decode_4bpp_tile(tiles_by_slot[char])
                        decoded_chars[char] = indices
                    row_base = pal_row * 16
                    for py in range(8):
                        src_y = 7 - py if vflip else py
                        src_off = src_y * 8
                        for px in range(8):
                            src_x = 7 - px if hflip else px
                            rgb = palette_rgb[row_base + indices[src_off + src_x]]
                            px_access[qx + px, qy + py] = (*rgb, 255) if want_rgba else rgb
                tile_cache[cache_key] = tile_img
            tx, ty = idx % 32, idx // 32
            bx, by = ox + tx * 16, oy + ty * 16
            if scaled:
                x0, y0 = int(round(bx * sx)), int(round(by * sy))
                x1, y1 = int(round((bx + 16) * sx)), int(round((by + 16) * sy))
                patch = tile_img.resize((max(1, x1 - x0), max(1, y1 - y0)), Image.Resampling.NEAREST)
                image.paste(patch, (x0, y0))
            else:
                image.paste(tile_img, (bx, by))
            patched_cells += 1

    return {
        "pack": pack["name"],
        "parent_map_id": parent_id,
        "patched_cells": patched_cells,
    }


def apply_page_local_4bpp_preview_to_png(
    png_path,
    *,
    parent_id,
    rom_path,
    descriptor,
    cfg,
    binary,
    graphics_root=None,
    plan_cache=None,
):
    from PIL import Image

    png_path = Path(png_path)
    with Image.open(png_path) as raw_img:
        working = raw_img.convert("RGBA" if raw_img.mode == "RGBA" else "RGB")
    info = composite_page_local_4bpp_preview(
        working,
        parent_id=parent_id,
        rom_path=rom_path,
        descriptor=descriptor,
        cfg=cfg,
        binary=binary,
        graphics_root=graphics_root,
        plan_cache=plan_cache,
    )
    if info is not None and info["patched_cells"] > 0:
        working.save(png_path)
        return info
    return None


def main():
    exporters = {"region-board": "Tools/overworld_region_board.py",
                 "room-review": "Rooms/render_review_sheet.py"}
    if len(sys.argv) > 1 and sys.argv[1] in exporters:
        name, *flags = sys.argv[1:]
        script = Path(__file__).resolve().parents[1] / exporters[name]
        if name == "region-board" and not any(arg == "--rom" or arg.startswith("--rom=") for arg in flags):
            flags.append(f"--rom={BUNDLE / 'rom'}")
        os.execv(sys.executable, [sys.executable, str(script), *flags])
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("command", choices=[*CAPABILITIES, *exporters, "sprite-render", "status", "check-index", "which"])
    parser.add_argument("--rom", type=Path, default=BUNDLE / "rom")
    parser.add_argument("--project-context", type=Path)
    parser.add_argument("--z3ed", type=Path)
    parser.add_argument("--index", type=Path, action="append", help="published board index to check")
    parser.add_argument("--compiled-build-receipt", type=Path)
    args, flags = parser.parse_known_args()
    if args.command == "check-index" and not args.index:
        parser.error("check-index needs --index <published index.json>")
    if args.index and args.command != "check-index":
        parser.error("--index is only valid with check-index")
    binary = resolve_tool(args.z3ed)
    if args.command == "which":
        print(binary)
        return
    if args.compiled_build_receipt:
        if args.command != "dungeon-render" or not args.project_context:
            parser.error("--compiled-build-receipt requires dungeon-render and --project-context")
        # Native verification checks the canonical project, base, output, build
        # artifacts and actual bytes of the selected ROM before drawing.
        descriptor = args.project_context.resolve(strict=True)
        flags.append(f"--compiled-build-receipt={args.compiled_build_receipt.resolve(strict=True)}")
    else:
        descriptor, cfg = matched_project(args.rom, args.project_context)
    if args.command in ("overworld-render", "status", "check-index"):
        resources_hash = check_overworld_binding(descriptor, cfg)
    for cmd in CAPABILITIES if args.command in ("status", "check-index") else [args.command]:
        check_capabilities(binary, cmd)
    if args.command in ("status", "check-index"):
        binding = {"z3ed": str(binary), "sha256": digest(binary),
                          "version": subprocess.check_output([str(binary), "--version"], text=True).split("Version ")[-1].splitlines()[0],
                          "rom": str(args.rom.resolve()), "rom_sha1": digest(args.rom, "sha1"),
                          "project": str(descriptor), "project_sha256": digest(descriptor),
                          "palette_set_extension_declared": cfg.has_option(
                              "rom_addresses", "overworld_palette_set_extension_pc"),
                          "render_inputs_sha256": resources_hash,
                          "dungeon_inputs_sha256": dungeon_input_digest(descriptor, cfg),
                          "code_folder": str((descriptor.parent / cfg.get("files", "code_folder")).resolve())}
        if args.command == "check-index":
            results = {}
            for path in args.index:
                indexed = json.loads(path.read_text()).get("render_binding") or {}
                results[str(path)] = [key for key, value in binding.items() if indexed.get(key) != value]
            print(json.dumps({"binding": binding, "drift": results}, indent=2))
            sys.exit(1 if any(results.values()) else 0)
        print(json.dumps(binding, indent=2))
        return
    if args.command == "overworld-render":
        screen_raw = _extract_flag_value(flags, "screen")
        out_raw = _extract_flag_value(flags, "out")
        preview_raw = _extract_flag_value(flags, "graphics-preview")
        source_root_raw = _extract_flag_value(flags, "source-root")
        if screen_raw and out_raw and (preview_raw or "").lower() != "off":
            graphics_root = (
                Path(source_root_raw).resolve(strict=True)
                if source_root_raw
                else (descriptor.parent / cfg.get("files", "code_folder")).resolve(strict=True)
            )
            packs = discover_page_local_4bpp_packs(graphics_root)
            if packs:
                try:
                    screen_id = _parse_int_arg(screen_raw)
                except ValueError:
                    screen_id = None
                parent_id = (
                    resolve_rev5_parent_map(args.rom, screen_id, graphics_root=graphics_root)
                    if screen_id is not None else None
                )
                if parent_id in packs:
                    proc = subprocess.run(
                        [str(binary), args.command, f"--rom={args.rom.resolve()}",
                         f"--project-context={descriptor}", *flags]
                    )
                    if proc.returncode != 0:
                        sys.exit(proc.returncode)
                    out_path = Path(out_raw)
                    if out_path.is_file():
                        apply_page_local_4bpp_preview_to_png(
                            out_path,
                            parent_id=parent_id,
                            rom_path=args.rom,
                            descriptor=descriptor,
                            cfg=cfg,
                            binary=binary,
                            graphics_root=graphics_root,
                        )
                    return
    os.execv(binary, [str(binary), args.command, f"--rom={args.rom.resolve()}",
                      f"--project-context={descriptor}", *flags])


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, configparser.Error, subprocess.CalledProcessError) as exc:
        sys.exit(f"Oracle render: {exc}")

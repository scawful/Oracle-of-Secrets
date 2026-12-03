#!/usr/bin/env python3
"""Run a channel z3ed against a matched Oracle project, or print its binding."""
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
    os.execv(binary, [str(binary), args.command, f"--rom={args.rom.resolve()}",
                      f"--project-context={descriptor}", *flags])


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, configparser.Error, subprocess.CalledProcessError) as exc:
        sys.exit(f"Oracle render: {exc}")

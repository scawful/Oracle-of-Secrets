#!/usr/bin/env python3
"""Stage Kydrog's Ship ($C3) Somaria weighing deck on a private authoring ROM."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
RECIPE = ROOT / "Data/dungeons/ship_c3_somaria_deck.json"


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def ensure_safe_stage_dir(stage_dir: Path | None) -> Path | None:
    if stage_dir is None:
        return None
    resolved = stage_dir.resolve()
    for part in resolved.parts:
        low = part.casefold()
        if low in ("roms", "devbuilds") or low.endswith(".yazeproj"):
            raise ValueError(
                f"refusing protected stage directory outside private workspace: {resolved}"
            )
    resolved.mkdir(parents=True, exist_ok=True)
    return resolved


def run_z3ed(z3ed: str, command: str, rom: Path, *options: str) -> dict:
    argv = [z3ed, command, f"--rom={rom}", "--format=json", *options]
    proc = subprocess.run(argv, capture_output=True, text=True)
    if proc.returncode != 0:
        raise ValueError(f"{command}: {proc.stderr.strip()} {proc.stdout.strip()}")
    return json.loads(proc.stdout)


def obj_key(row: dict) -> dict:
    return {
        "id": int(row["object_id"], 16)
        if isinstance(row.get("object_id"), str)
        else int(row["id"]),
        "x": int(row["x"]),
        "y": int(row["y"]),
        "size": int(row["size"]),
        "list": int(row.get("object_list", row.get("layer", 0))),
    }


def stage(args: argparse.Namespace, folder: Path) -> tuple[Path, dict]:
    recipe = json.loads(RECIPE.read_text(encoding="utf-8"))
    private = folder / "ship-c3-somaria-deck.sfc"
    shutil.copyfile(args.rom, private)
    manifest_arg = f"--manifest={args.manifest.resolve(strict=True)}"

    room_info = run_z3ed(
        args.z3ed,
        "dungeon-describe-room",
        private,
        "--room=0xC3",
        "--include-objects",
        "--include-relationships",
    )
    props = room_info["properties"]
    if props["tag1"] != 0 or props["tag2"] != 0:
        raise ValueError(
            f"$C3 tags must stay 0/0 (never tag $24 socket), found {props['tag1']}/{props['tag2']}"
        )
    if room_info.get("chests"):
        raise ValueError(f"expected $C3 to have 0 static chests, found {room_info['chests']}")

    doors = [
        {"tile_x": d["tile_x"], "tile_y": d["tile_y"], "type_id": d["type_id"]}
        for d in room_info["doors"]
    ]
    if doors != recipe["expected_doors"]:
        raise ValueError(f"$C3 doors differ from designed layout: {doors}")

    objects = [obj_key(row) for row in room_info["objects"]]
    edits = recipe["edits"]
    already_applied = all(objects[e["index"]] == e["object"] for e in edits)
    if not already_applied:
        for edit in edits:
            actual = objects[edit["index"]]
            if actual != edit["before"]:
                raise ValueError(
                    f"$C3 object[{edit['index']}] mismatch: got {actual}, expected {edit['before']}"
                )
        plan_payload = {
            "version": 1,
            "room": recipe["room_decimal"],
            "rom_sha256": sha256_bytes(private.read_bytes()),
            "edits": edits,
        }
        stream_sha = room_info.get("inspection", {}).get("object_stream_sha256")
        if stream_sha:
            plan_payload["object_stream_sha256"] = stream_sha
        plan_path = folder / "c3-selected-layout.plan.json"
        plan_path.write_text(json.dumps(plan_payload, indent=2) + "\n", encoding="utf-8")

        pre_hash = sha256_bytes(private.read_bytes())
        run_z3ed(
            args.z3ed,
            "dungeon-apply-object-plan",
            private,
            "--room=0xC3",
            manifest_arg,
            f"--object-plan={plan_path}",
            "--allow-lyra-layout-writes",
        )
        if sha256_bytes(private.read_bytes()) != pre_hash:
            raise ValueError("dungeon-apply-object-plan dry-run modified ROM")
        run_z3ed(
            args.z3ed,
            "dungeon-apply-object-plan",
            private,
            "--room=0xC3",
            manifest_arg,
            f"--object-plan={plan_path}",
            "--allow-lyra-layout-writes",
            "--write",
        )

    after_plan = run_z3ed(
        args.z3ed,
        "dungeon-describe-room",
        private,
        "--room=0xC3",
        "--include-objects",
        "--include-relationships",
    )
    after_objects = [obj_key(row) for row in after_plan["objects"]]
    for edit in edits:
        if after_objects[edit["index"]] != edit["object"]:
            raise ValueError(f"$C3 object[{edit['index']}] failed cold readback")

    # Remove the four NW tentacle hazards covering the cargo scale.
    nw_tentacles = [
        s
        for s in after_plan["sprites"]
        if s["sprite_id"] in ("0x4E", "0x4F") and s["x"] < 16 and s["y"] < 16
    ]
    if len(nw_tentacles) not in (0, 4):
        raise ValueError(f"unexpected NW tentacle sprite count in $C3: {len(nw_tentacles)}")
    for sprite in reversed(nw_tentacles):
        run_z3ed(
            args.z3ed,
            "dungeon-remove-sprite",
            private,
            "--room=0xC3",
            f"--x={sprite['x']}",
            f"--y={sprite['y']}",
            manifest_arg,
            "--allow-lyra-layout-writes",
            "--write",
        )

    # Repair four blank glyphs in Sheet $07 using native tiles from Sheet $09.
    sheet7_png = folder / "sheet-07.png"
    sheet9_png = folder / "sheet-09.png"
    run_z3ed(
        args.z3ed,
        "gfx-export",
        private,
        "--sheet=7",
        f"--png={sheet7_png}",
        "--palette=room-bg:0xC3:3",
    )
    run_z3ed(
        args.z3ed,
        "gfx-export",
        private,
        "--sheet=9",
        f"--png={sheet9_png}",
        "--palette=room-bg:0xC3:3",
    )
    img7 = Image.open(sheet7_png)
    img9 = Image.open(sheet9_png)
    repaired_tiles: list[str] = []
    for tile_idx in recipe["sheet07_repair_tiles"]:
        tx = (tile_idx % 16) * 8
        ty = (tile_idx // 16) * 8
        rect = (tx, ty, tx + 8, ty + 8)
        if img9.crop(rect).getbbox() is None:
            raise ValueError(f"donor Sheet $09 tile 0x{tile_idx:02X} is blank")
        if img7.crop(rect).getbbox() is None:
            img7.paste(img9.crop(rect), rect)
            repaired_tiles.append(f"0x{tile_idx:02X}")

    if repaired_tiles:
        repaired_png = folder / "sheet-07-plate.png"
        img7.save(repaired_png)
        yaze_ctx = folder / "graphics.yaze"
        yaze_ctx.write_text(
            "[project]\n"
            "name=Oracle D7 C3 deck stage\n\n"
            "[files]\n"
            f"hack_manifest_file={args.manifest.resolve(strict=True)}\n",
            encoding="utf-8",
        )
        gfx_args = (
            "--sheet=7",
            f"--png={repaired_png}",
            "--palette=room-bg:0xC3:3",
            f"--project-context={yaze_ctx}",
        )
        pre_hash = sha256_bytes(private.read_bytes())
        run_z3ed(args.z3ed, "gfx-import", private, *gfx_args, "--dry-run")
        if sha256_bytes(private.read_bytes()) != pre_hash:
            raise ValueError("gfx-import --dry-run modified ROM")
        gfx_out = folder / "ship-c3-somaria-deck.gfx.sfc"
        run_z3ed(
            args.z3ed,
            "gfx-import",
            private,
            *gfx_args,
            "--write",
            f"--out={gfx_out}",
        )
        shutil.move(str(gfx_out), str(private))

    # Cold readback of upper-layer plate + chest cells.
    grid_rows = run_z3ed(
        args.z3ed, "dungeon-tile-types", private, "--room=0xC3", "--layer=upper"
    )["layers"][0]["rows"]
    grid = [[int(cell, 16) for cell in row.split()] for row in grid_rows]
    px, py = recipe["plate_tile8"]
    plate_cells = [[f"0x{grid[py + dy][px + dx]:02X}" for dx in (0, 1)] for dy in (0, 1)]
    if plate_cells != [["0x24", "0x24"], ["0x24", "0x24"]]:
        raise ValueError(f"$C3 plate cells at ({px},{py}) expected $24: {plate_cells}")

    cx, cy = recipe["chest_tile8"]
    chest_cells = [[f"0x{grid[cy + dy][cx + dx]:02X}" for dx in (0, 1)] for dy in (0, 1)]
    if chest_cells != [["0x00", "0x00"], ["0x00", "0x00"]]:
        raise ValueError(f"$C3 chest site ({cx},{cy}) must preimage $00: {chest_cells}")

    for backup in folder.glob("*_backup_*"):
        backup.unlink()

    summary = {
        "room": "0xC3",
        "sha256": sha256_bytes(private.read_bytes()),
        "plate_tile8": [px, py],
        "plate_tiletypes_upper": plate_cells,
        "chest_tile8": [cx, cy],
        "chest_preimage_upper": chest_cells,
        "removed_tentacles": len(nw_tentacles),
        "sheet07_repaired_tiles": repaired_tiles,
        "sheet13_notes": recipe["sheet13_notes"],
    }
    return private, summary


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rom", type=Path, required=True, help="read-only authoring ROM")
    parser.add_argument("--manifest", type=Path, required=True, help="matching hack_manifest.json")
    parser.add_argument("--z3ed", default="z3ed")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--stage-dir", type=Path, help="destination for ship-c3-somaria-deck.sfc")
    args = parser.parse_args()
    try:
        out = ensure_safe_stage_dir(args.stage_dir)
        with tempfile.TemporaryDirectory(dir=out) as tmp:
            staged, summary = stage(args, Path(tmp))
            digest = summary["sha256"]
            if out is not None:
                target = out / staged.name
                if target.is_symlink() or target.resolve() == args.rom.resolve():
                    raise ValueError(f"invalid stage target: {target}")
                try:
                    os.link(staged, target)
                except FileExistsError:
                    if not target.is_file() or sha256_bytes(target.read_bytes()) != digest:
                        raise ValueError(f"stage target already contains different data: {target}")
                (out / "ship-c3-somaria-deck.summary.json").write_text(
                    json.dumps(summary, indent=2) + "\n", encoding="utf-8"
                )
            print(json.dumps(summary, indent=2))
    except (OSError, ValueError) as error:
        parser.exit(1, f"{parser.prog}: {error}\n")


if __name__ == "__main__":
    main()

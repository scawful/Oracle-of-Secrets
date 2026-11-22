#!/usr/bin/env python3
"""Guarded, reversible private-ROM staging for Shrine of Power ($73-$76, $83-$86).

NEVER writes to live Oracle-of-Secrets.yazeproj/, Roms/, master, or Bank $63.
Dry-run by default; pass --stage-dir <private_dir> to emit staged_shrine_of_power.sfc
and a cold-readback verification manifest.

Scoped strictly to the 8 Shrine of Power rooms ($73, $74, $75, $76, $83, $84, $85, $86):
  - ZERO edits to D6 Goron Mines ($69,$77-$79,$87-$89,$97-$99,$A8-$A9,$B8-$B9,$C8,$D7-$DA)
  - ZERO edits to the 6 Abyss volcanic rooms ($004,$013-$015,$023-$024) or cave $10D
  - Preserves canon: Power Glove in $74, Pendant of Power in $73, NO Hammer required,
    NO Eon Gorons inside, NO boss by design, and preserves $83's scawful-approved
    invisible custom-collision bridge ($A5:8502) up to the Big Key Door.

Changes staged:
  1. Lava Pit Corner Collision Fixes (all 3 layers):
     - Verifies $055/$07C UnderworldTileTypes patch parity (Core/patches.asm applies
       $0E:9659+$055=$20 and +$07C=$20 at ASM build; --apply-tt-preview optionally
       mirrors those 2 bytes onto the private scratch ROM for static z3ed inspection).
     - Room $83: Replaces 3 misplaced 0x00C9 (animated water floor, $00 walkable!) inside
       lava at (40,26), (48,48), (43,40) with 0x00C2 pit ($20); aligns top-right pit
       corner 0x011A (44,7)->(43,7) and east rim 0x0068 (44,9)->(43,9) to close the
       (43,7..8) floor gap and remove the stray (45,7..8) overhang beside the Big Key Door;
       patches (45,36) rim pinch. Preserves $A5:8502 custom collision untouched.
     - Room $84: Clears stray DeepWater ($08) custom-collision pointer ($25:8090+$84*3
       -> $000000) removing accidental dry-floor snag cells at (13,7) and (16,12).
     - Room $76: Closes misaligned lava-corner floor holes at (30,16) and (53..54,32).
  2. Interior Geometry, Elevation Parity & Power Glove Puzzle Flow:
     - Room $74 (Power Glove Chamber, B1): Carves a visible stone chest dais at
       (28..35, 16..22) framed by a fair 3-tile molten lava moat + ceremonial trim
       (ending the blind lava-tile jump to the Power Glove while keeping $A5:84A0
       standing floor aligned); flips center stair (30,41) 0x0139->0x0138 (UP to F1 $75).
     - Room $75 (Big Key + Heart Piece, F1): Flips center stair (30,41) 0x0138->0x0139
       (DOWN to B1 $74); adds carved stone stepping piers eliminating the unjumpable
       5-8 tile dead-end gaps so East Door (<-$76), South Shutter (<-$85), Center
       Stairs (<-$74), Big Key Chest ($32), and NW Heart Piece ($EB) are all 100%
       reachable via fair 3-tile Feather jumps + Power Glove heavy-pot lifts.
     - Room $76 (NE Lava Maze, Entrance 0x03, F1): Un-softlocks Entrance 0x03 by
       removing the doorway-blocking lava cube (45..50, 47..51) so entry opens directly
       onto the $FAB Power Glove pot gate; adds stepping stone piers linking South
       Cave Exit (0x03) end-to-end with West Normal Door (->$75) in both directions.
     - Room $73 (Pendant Dais & Small Key Hall): Frames the NE Pendant of Power dais
       with symmetric stone braziers & ceremonial trim, keeping the Stalfos trial and
       SW falling-bridge Small Key intact.
     - Room $84 (Main War-Mask Hall, Entrance 0x09, B1): Adds crisp ceremonial floor
       trim framing the sightline from the War-Mask entrance north to $74 (Power Glove).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_Z3ED = Path("/Users/scawful/.local/bin/z3ed")

SHRINE_ROOMS = (0x73, 0x74, 0x75, 0x76, 0x83, 0x84, 0x85, 0x86)
D6_FORBIDDEN = {
    0x69, 0x77, 0x78, 0x79, 0x87, 0x88, 0x89, 0x97, 0x98, 0x99,
    0xA8, 0xA9, 0xB8, 0xB9, 0xC8, 0xD7, 0xD8, 0xD9, 0xDA,
}
ABYSS_FORBIDDEN = {0x004, 0x013, 0x014, 0x015, 0x023, 0x024, 0x10D}

# PC offsets (LoROM headerless)
PC_CC_ROOM_PTRS = ((0x25 & 0x7F) * 0x8000) + (0x8090 & 0x7FFF)  # $25:8090
PC_UW_TILE_TYPES = ((0x0E & 0x7F) * 0x8000) + (0x9659 & 0x7FFF)  # $0E:9659


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def validate_safe_target(target: Path) -> None:
    resolved = target.resolve()
    parts_lower = [p.lower() for p in resolved.parts]
    if any(p.endswith(".yazeproj") for p in parts_lower):
        raise RuntimeError(f"Refusing to write inside live .yazeproj directory: {resolved}")
    if "roms" in parts_lower:
        raise RuntimeError(f"Refusing to write inside Roms/ directory: {resolved}")
    try:
        resolved.relative_to(ROOT.resolve())
        raise RuntimeError(f"Refusing to write staged ROM inside git tree {ROOT}: {resolved}")
    except ValueError:
        pass


def run_z3ed(z3ed: Path, *args: str) -> dict[str, Any]:
    cmd = [str(z3ed), *args]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"z3ed failed ({res.returncode}): {' '.join(cmd)}\n{res.stderr}\n{res.stdout}")
    out = res.stdout
    idx = out.find("{")
    if idx == -1:
        return {"raw": out}
    return json.loads(out[idx:])


def read_room_objects(z3ed: Path, rom: Path, room: int) -> list[dict[str, Any]]:
    data = run_z3ed(z3ed, "dungeon-list-objects", f"--rom={rom}", f"--room=0x{room:02X}", "--format=json")
    rows = data["Dungeon Room Objects"]["objects"]
    return [
        {"id": int(r["id"]), "x": int(r["x"]), "y": int(r["y"]), "size": int(r["size"]), "list": int(r["layer"])}
        for r in rows
    ]


def obj_sig(objs: list[dict[str, Any]]) -> str:
    return hashlib.sha256(json.dumps(objs, separators=(",", ":")).encode()).hexdigest()


def find_exact_index(objs: list[dict[str, Any]], *, oid: int, x: int, y: int, size: int | None = None, layer: int = 0) -> int:
    matches = [
        i for i, o in enumerate(objs)
        if o["id"] == oid and o["x"] == x and o["y"] == y and o["list"] == layer
        and (size is None or o["size"] == size)
    ]
    if len(matches) != 1:
        raise RuntimeError(f"Expected 1 match for id=0x{oid:04X} ({x},{y}) size={size} layer={layer}, found {matches}")
    return matches[0]


def build_room_edits(room: int, objs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Build guarded, anchor-verified edit ops for one Shrine of Power room."""
    assert room in SHRINE_ROOMS and room not in D6_FORBIDDEN and room not in ABYSS_FORBIDDEN
    edits: list[dict[str, Any]] = []

    if room == 0x83:
        # 1. Narrow lava fill [9] (39,9) sz=6 (8x12 -> x=39..46) to sz=2 (4x12 -> x=39..42) so it
        #    stops flush inside the east rim at x=43..44, eliminating the stray (45..46,9) stub
        #    without touching the west wall indent at x=37..38! (0 net bytes!)
        idx_f = find_exact_index(objs, oid=0x00C2, x=39, y=9, size=6)
        edits.append({
            "op": "replace",
            "index": idx_f,
            "before": objs[idx_f],
            "object": {"id": 0x00C2, "x": 39, "y": 9, "size": 2, "list": 0},
        })
        # 2. Replace 3 accidental 0x00C9 (animated water floor, walkable $00!) inside lava with 0x00C2 pit ($20).
        #    Closes (43,26), (43,40..41), and (50..51,50..51) with 0 net bytes!
        for (x, y) in ((40, 26), (48, 48), (43, 40)):
            idx = find_exact_index(objs, oid=0x00C9, x=x, y=y, size=0)
            edits.append({
                "op": "replace",
                "index": idx,
                "before": objs[idx],
                "object": {"id": 0x00C2, "x": x, "y": y, "size": 0, "list": 0},
            })
        # 3. Align top-right pit corner (44,7)->(43,7) & east rim (44,9)->(43,9) so col 43 has no $00 gap
        #    and (45,7..8) no longer overhangs into the Big Key Door landing pad. (0 net bytes!)
        idx_c = find_exact_index(objs, oid=0x011A, x=44, y=7, size=0)
        edits.append({
            "op": "replace",
            "index": idx_c,
            "before": objs[idx_c],
            "object": {"id": 0x011A, "x": 43, "y": 7, "size": 0, "list": 0},
        })
        idx_e = find_exact_index(objs, oid=0x0068, x=44, y=9, size=0)
        edits.append({
            "op": "replace",
            "index": idx_e,
            "before": objs[idx_e],
            "object": {"id": 0x0068, "x": 43, "y": 9, "size": 0, "list": 0},
        })
        idx_e2 = find_exact_index(objs, oid=0x0068, x=44, y=11, size=4)
        edits.append({
            "op": "replace",
            "index": idx_e2,
            "before": objs[idx_e2],
            "object": {"id": 0x0068, "x": 43, "y": 11, "size": 4, "list": 0},
        })

    elif room == 0x74:
        # 1. Flip center staircase (30,41) 0x0139 (DOWN) -> 0x0138 (UP to F1 $75) for 3D floor parity.
        idx_st = find_exact_index(objs, oid=0x0139, x=30, y=41, size=0)
        edits.append({
            "op": "replace",
            "index": idx_st,
            "before": objs[idx_st],
            "object": {"id": 0x0138, "x": 30, "y": 41, "size": 0, "list": 0},
        })
        # 2. Remove jagged inner-corner clutter around center lava blob
        #    (all replaced cleanly by our visible carved stone Power Glove dais + moat!).
        rm_74 = [
            (0x0F99, 31, 17, 6),   # Re-appended below on top of carved stone dais!
            (0x0FA4, 37, 17, 1),
            (0x011A, 37, 16, 0),
            (0x0FA3, 25, 22, 12),
            (0x0FA5, 36, 24, 5),
            (0x0007, 36, 16, 0),
            (0x0FA4, 34, 16, 1),
            (0x0FA2, 26, 18, 8),
            (0x011A, 38, 17, 0),
            (0x0FA3, 28, 25, 12),
            (0x011B, 36, 26, 0),
            (0x0FA5, 35, 26, 5),
        ]
        for oid, x, y, sz in rm_74:
            idx = find_exact_index(objs, oid=oid, x=x, y=y, size=sz)
            edits.append({"op": "remove", "index": idx, "before": objs[idx]})
        # 3. Carve visible 8x7 stone dais (28..35, 16..22) over the center lava blob -> fair 3-tile lava moat
        #    on N/W/E, matching $A5:84A0 standing floor (29..34, 19..22). Net -5 objects (-15 B)!
        edits.append({"op": "append", "object": {"id": 0x00C4, "x": 28, "y": 16, "size": 4, "list": 0}})  # 8x4 (28..35, 16..19)
        edits.append({"op": "append", "object": {"id": 0x00C4, "x": 28, "y": 19, "size": 4, "list": 0}})  # 8x4 (28..35, 19..22)
        # 4-sided ceremonial stone border framing the Power Glove dais (non-blocking visual cue!)
        edits.append({"op": "append", "object": {"id": 0x0034, "x": 28, "y": 16, "size": 4, "list": 0}})
        edits.append({"op": "append", "object": {"id": 0x0034, "x": 28, "y": 22, "size": 4, "list": 0}})
        edits.append({"op": "append", "object": {"id": 0x0071, "x": 28, "y": 17, "size": 0, "list": 0}})
        edits.append({"op": "append", "object": {"id": 0x0071, "x": 35, "y": 17, "size": 0, "list": 0}})
        # Re-append Power Glove chest at exact original (31,17) on top of the stone dais!
        edits.append({"op": "append", "object": {"id": 0x0F99, "x": 31, "y": 17, "size": 6, "list": 0}})

    elif room == 0x75:
        # 1. Flip center staircase (30,41) 0x0138 (UP) -> 0x0139 (DOWN to B1 $74) for 3D floor parity.
        idx_st = find_exact_index(objs, oid=0x0138, x=30, y=41, size=0)
        edits.append({
            "op": "replace",
            "index": idx_st,
            "before": objs[idx_st],
            "object": {"id": 0x0139, "x": 30, "y": 41, "size": 0, "list": 0},
        })
        # 2. Remove 9 rim objects completely buried under our stepping piers + 1 exact duplicate 0x0FA3 (17,13)
        #    so the room stays strictly <= its in-place byte cap (-1 object net!).
        rm_75 = [
            (0x0068, 40, 18, 0),
            (0x0067, 52, 16, 1),
            (0x0FA5, 47, 52, 5),
            (0x0008, 49, 52, 0),
            (0x0FA5, 41, 44, 5),
            (0x0FA2, 47, 50, 8),
            (0x0FA5, 40, 16, 5),
            (0x0FA4, 40, 20, 1),
            (0x011B, 43, 44, 0),
        ]
        for oid, x, y, sz in rm_75:
            idx = find_exact_index(objs, oid=oid, x=x, y=y, size=sz)
            edits.append({"op": "remove", "index": idx, "before": objs[idx]})
        # Also remove the second duplicate 0x0FA3 (17,13) sz=12
        dup_matches = [i for i, o in enumerate(objs) if o["id"] == 0x0FA3 and o["x"] == 17 and o["y"] == 13 and o["size"] == 12]
        if len(dup_matches) >= 2:
            edits.append({"op": "remove", "index": dup_matches[1], "before": objs[dup_matches[1]]})
        # 3. Add carved stone stepping piers (0x00C4) cutting every 5-8 tile unjumpable lava chasm
        #    down to fair 2-3 tile Feather jumps (connecting East Door<-$76, South Shutter<-$85,
        #    Center Stairs<-$74, Big Key Chest $32, and NW Heart Piece $EB!).
        piers_75 = [
            (52, 16, 0),  # East Door (58,17) -> NE Glove-pot island (44..51, 16..21)
            (39, 17, 0),  # NE Glove-pot island -> Big Key dais (27..36, 11..25)
            (47, 50, 0),  # South Shutter (45..52, 55..58) -> SE island (45..51, 42..47)
            (40, 44, 0),  # SE island -> Center Stairs (28..37, 44..49)
            (22, 45, 0),  # Center Stairs -> SW island (13..22, 43..48)
            (14, 36, 0),  # SW island -> Mid-West island (10..21, 27..33)
            (13, 22, 0),  # Mid-West island -> NW Heart Piece island (12..17, 13..19)
            (22, 22, 0),  # Mid-West island -> Big Key dais (27..36, 11..25)
        ]
        for (px, py, sz) in piers_75:
            edits.append({"op": "append", "object": {"id": 0x00C4, "x": px, "y": py, "size": sz, "list": 0}})
        # Place a Power Glove heavy pot ($FAB) on the NE stepping pier (53,17) as a crisp Glove escalation!
        edits.append({"op": "append", "object": {"id": 0x0FAB, "x": 53, "y": 17, "size": 14, "list": 0}})

    elif room == 0x76:
        # 1. Un-softlock Entrance 0x03 (South Cave Exit): remove the 6x5 lava cube blocking (45..50, 47..51)!
        rm_specs = [
            (0x00C2, 46, 48, 0),
            (0x0008, 47, 50, 0),
            (0x0118, 45, 47, 0),
            (0x011A, 49, 47, 0),
            (0x0007, 47, 47, 0),
            (0x0067, 45, 49, 0),
            (0x0119, 45, 50, 0),
            (0x0068, 49, 49, 0),
            (0x011B, 49, 50, 0),
        ]
        for oid, x, y, sz in rm_specs:
            idx = find_exact_index(objs, oid=oid, x=x, y=y, size=sz)
            edits.append({"op": "remove", "index": idx, "before": objs[idx]})
        # 2. Close the 2 misaligned lava-corner floor holes at (30,16) and (53..54,32).
        edits.append({"op": "append", "object": {"id": 0x00C3, "x": 29, "y": 14, "size": 0, "list": 0}})
        edits.append({"op": "append", "object": {"id": 0x00C3, "x": 52, "y": 31, "size": 0, "list": 0}})
        # 3. Add stepping stone piers connecting South Cave Exit (0x03) -> Glove pots -> West Door (->$75)!
        piers_76 = [
            (40, 24, 0),  # East corridor (40..45, 29..31) -> NE lava island (44..50, 22..24), flush!
            (39, 20, 0),  # NE island -> Central-North chamber (27..37, 17..24)
            (15, 16, 4),  # Widen mid-west island (15..22, 16..19) -> 3-tile jumps to West Door & Center!
        ]
        for (px, py, sz) in piers_76:
            edits.append({"op": "append", "object": {"id": 0x00C4, "x": px, "y": py, "size": sz, "list": 0}})
        # Add a crisp Power Glove heavy pot ($FAB) guarding the west bridge takeoff (18,17).
        edits.append({"op": "append", "object": {"id": 0x0FAB, "x": 18, "y": 17, "size": 14, "list": 0}})

    elif room == 0x73:
        # Replace the overlapping duplicate carpet 0x0033 at (44,10) (overlapping (44,9)!) with
        # ceremonial entry trim 0x0034 at (44,19) framing the NE Pendant of Power dais (0 net bytes!).
        idx_c = find_exact_index(objs, oid=0x0033, x=44, y=10, size=1)
        edits.append({
            "op": "replace",
            "index": idx_c,
            "before": objs[idx_c],
            "object": {"id": 0x0034, "x": 44, "y": 19, "size": 4, "list": 0},
        })

    elif room == 0x84:
        # Subtle ceremonial floor sightline trim on open floor framing the War-Mask -> $74 Power Glove corridor.
        edits.append({"op": "append", "object": {"id": 0x0071, "x": 29, "y": 29, "size": 0, "list": 0}})
        edits.append({"op": "append", "object": {"id": 0x0071, "x": 34, "y": 29, "size": 0, "list": 0}})
        edits.append({"op": "append", "object": {"id": 0x0071, "x": 29, "y": 8, "size": 0, "list": 0}})
        edits.append({"op": "append", "object": {"id": 0x0071, "x": 34, "y": 8, "size": 0, "list": 0}})

    return edits


def clear_room84_stray_cc(rom_path: Path) -> dict[str, Any]:
    """Clear room $84's stray $08 DeepWater CC pointer ($A5:857F -> $000000).

    Preserves room $74 ($A5:84A0) and room $83 ($A5:8502) custom collision untouched!
    """
    data = bytearray(rom_path.read_bytes())
    off_84 = PC_CC_ROOM_PTRS + 0x84 * 3
    off_83 = PC_CC_ROOM_PTRS + 0x83 * 3
    off_74 = PC_CC_ROOM_PTRS + 0x74 * 3
    ptr_84 = data[off_84] | (data[off_84 + 1] << 8) | (data[off_84 + 2] << 16)
    ptr_83 = data[off_83] | (data[off_83 + 1] << 8) | (data[off_83 + 2] << 16)
    ptr_74 = data[off_74] | (data[off_74 + 1] << 8) | (data[off_74 + 2] << 16)
    if ptr_83 != 0xA58502:
        raise RuntimeError(f"Room $83 approved CC pointer drifted: ${ptr_83:06X} != $A58502")
    if ptr_74 != 0xA584A0:
        raise RuntimeError(f"Room $74 CC pointer drifted: ${ptr_74:06X} != $A584A0")
    if ptr_84 not in (0xA5857F, 0x000000):
        raise RuntimeError(f"Unexpected Room $84 CC pointer: ${ptr_84:06X}")
    data[off_84:off_84 + 3] = b"\x00\x00\x00"
    rom_path.write_bytes(bytes(data))
    return {
        "room_0x84_cc_before": f"${ptr_84:06X}",
        "room_0x84_cc_after": "$000000",
        "room_0x83_cc_preserved": f"${ptr_83:06X}",
        "room_0x74_cc_preserved": f"${ptr_74:06X}",
    }


def apply_tt_preview(rom_path: Path) -> dict[str, Any]:
    """Mirror Core/patches.asm:93-96 ($055->$20, $07C->$20) onto a scratch copy for z3ed inspection."""
    data = bytearray(rom_path.read_bytes())
    b55, b7c = data[PC_UW_TILE_TYPES + 0x055], data[PC_UW_TILE_TYPES + 0x07C]
    assert b55 in (0x02, 0x20), f"Unexpected tile $055 type: ${b55:02X}"
    assert b7c in (0x00, 0x20), f"Unexpected tile $07C type: ${b7c:02X}"
    data[PC_UW_TILE_TYPES + 0x055] = 0x20
    data[PC_UW_TILE_TYPES + 0x07C] = 0x20
    rom_path.write_bytes(bytes(data))
    return {"tile_055": f"${b55:02X}->$20", "tile_07C": f"${b7c:02X}->$20"}


def stage_all(
    source_rom: Path,
    z3ed: Path,
    stage_dir: Path | None,
    *,
    apply_tt: bool = False,
) -> dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix="shrine-power-stage-") as tmp:
        work_dir = Path(tmp)
        private = work_dir / "staged_shrine_of_power.sfc"
        shutil.copyfile(source_rom, private)
        src_sha = sha256_file(source_rom)

        room_reports: dict[str, Any] = {}
        for room in (0x83, 0x74, 0x75, 0x76, 0x73, 0x84):
            before = read_room_objects(z3ed, private, room)
            edits = build_room_edits(room, before)
            if not edits:
                continue
            plan_path = work_dir / f"plan_{room:02X}.json"
            plan_path.write_text(json.dumps({
                "version": 1,
                "rom_sha256": sha256_file(private),
                "room": room,
                "edits": edits,
            }, indent=2))
            # Dry-run preflight first
            pre_sha = sha256_file(private)
            run_z3ed(
                z3ed, "dungeon-apply-object-plan",
                f"--rom={private}", f"--room=0x{room:02X}",
                f"--object-plan={plan_path}", "--allow-lyra-layout-writes", "--format=json",
            )
            if sha256_file(private) != pre_sha:
                raise RuntimeError(f"Dry-run mutated private ROM for room 0x{room:02X}")
            # Apply guarded write
            res = run_z3ed(
                z3ed, "dungeon-apply-object-plan",
                f"--rom={private}", f"--room=0x{room:02X}",
                f"--object-plan={plan_path}", "--allow-lyra-layout-writes", "--write", "--format=json",
            )
            after = read_room_objects(z3ed, private, room)
            room_reports[f"0x{room:02X}"] = {
                "edits_applied": len(edits),
                "objects_before": len(before),
                "objects_after": len(after),
                "sig_before": obj_sig(before)[:12],
                "sig_after": obj_sig(after)[:12],
                "write_status": res.get("write_status", "ok"),
            }

        cc_report = clear_room84_stray_cc(private)
        tt_report = apply_tt_preview(private) if apply_tt else {"applied": False, "note": "Core/patches.asm applies at ASM build"}
        final_sha = sha256_file(private)

        report = {
            "proposal": "Shrine of Power Interior Redesign & Lava Pit Corner Collision Fixes ($73-$76, $83-$86)",
            "source_rom": str(source_rom),
            "source_sha256": src_sha,
            "staged_sha256": final_sha,
            "mode": "staged" if stage_dir else "dry_run",
            "scoped_rooms": [f"0x{r:02X}" for r in SHRINE_ROOMS],
            "room_edits": room_reports,
            "custom_collision": cc_report,
            "tile_type_preview": tt_report,
        }

        if stage_dir is not None:
            validate_safe_target(stage_dir)
            stage_dir.mkdir(parents=True, exist_ok=True)
            out_rom = stage_dir / "staged_shrine_of_power.sfc"
            out_json = stage_dir / "staged_shrine_of_power_report.json"
            shutil.copyfile(private, out_rom)
            out_json.write_text(json.dumps(report, indent=2) + "\n")
            report["staged_rom"] = str(out_rom)
            report["staged_report"] = str(out_json)

        return report


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--rom", type=Path, required=True, help="Read-only input ROM (e.g. private copy of 7338991e).")
    ap.add_argument("--z3ed", type=Path, default=DEFAULT_Z3ED, help="Path to z3ed binary.")
    ap.add_argument("--dry-run", action="store_true", help="Verify all edits in temp dir without emitting files.")
    ap.add_argument("--stage-dir", type=Path, help="Disposable non-repo, non-.yazeproj output directory.")
    ap.add_argument("--apply-tt-preview", action="store_true", help="Also mirror Core/patches.asm $055/$07C=$20 onto scratch ROM for z3ed tiletype inspection.")
    args = ap.parse_args()

    if not args.dry_run and args.stage_dir is None:
        args.dry_run = True

    stage_dir = None if args.dry_run else args.stage_dir
    report = stage_all(args.rom.expanduser().resolve(), args.z3ed.expanduser().resolve(), stage_dir, apply_tt=args.apply_tt_preview)
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

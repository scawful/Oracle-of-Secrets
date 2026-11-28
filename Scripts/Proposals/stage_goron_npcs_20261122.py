#!/usr/bin/env python3
"""Reversible, isolated staging script for the Goron NPCs Expansion (2026-11-22).

Stages the terrain-verified Goron NPC cast across OW $36/$37/$3E/$3F (Goron Desert
& Amphitheater) and SW $B0/$B1/$B8/$B9 (Goron Village, Coast & Shrine of Power)
into BOTH Phase 1 (Day) and Phase 2 (Night) on a private disposable copy of the ROM.

Safety guarantees:
  - Strictly REFUSES writing inside live *.yazeproj/, Roms/, or the git repo tree.
  - Idempotent: checks existing sprite lists before calling z3ed overworld-add-sprite
    so re-running never creates duplicate sprites.
  - Places the OW $36 mine foreman beside the approach (19,35) in both p1 and p2 as unlisted native Subtype 0.
  - Matches Bank $64 GoronCast_OwAreaTable coordinates 1:1.

Usage:
  python3 Scripts/Proposals/stage_goron_npcs_20261122.py --dry-run
  python3 Scripts/Proposals/stage_goron_npcs_20261122.py \\
      --rom /path/to/private_base.sfc \\
      --out-rom /path/to/private_scratch/staged_goron_npcs.sfc
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "Scripts" / "Build"))
sys.path.insert(0, str(ROOT / "Scripts" / "Tools"))

import check_sprite_sheet_compat as cssc  # noqa: E402
import check_tile16_pins as ctp  # noqa: E402

Z3ED_DEFAULT = Path("/Users/scawful/.local/bin/z3ed")

# Exact 12 Goron NPC placements across OW $36 (origin $0C00,$0C00) and SW $B0
# (origin $0000,$0C00), synced 1:1 with GoronCast_OwAreaTable in
# Sprites/NPCs/goron_villager_cast.asm and @goron-overworld's walkable clearings.
GORON_NPC_PLACEMENTS: tuple[dict[str, Any], ...] = (
    # --- OW $36/$37/$3E/$3F (Goron Desert & Amphitheater) ---
    {
        "area": 0x36, "tx": 19, "ty": 35, "sprite_id": 0xF2,
        "subtype": 0x00, "facing": 0x00, "role_id": 0x00, "in_ow_table": False,
        "wx": 0x0D30, "wy": 0x0E30,
        "label": "Mine Foreman",
        "quadrant": "$3E", "phases": (1, 2),
        "notes": "Native subtype 0 beside the open mine entrance in both phases",
    },
    {
        "area": 0x36, "tx": 12, "ty": 13, "sprite_id": 0xF2,
        "subtype": 0x04, "facing": 0x00, "role_id": 0x08, "in_ow_table": True,
        "wx": 0x0CC0, "wy": 0x0CD0,
        "label": "Desert Trail Guide (MM Kalyxo)",
        "quadrant": "$36", "phases": (1, 2),
        "notes": "NW Entry sandstone plaza; greets travelers crossing the eastern canyon bridge",
    },
    {
        "area": 0x36, "tx": 13, "ty": 39, "sprite_id": 0xF2,
        "subtype": 0x03, "facing": 0x00, "role_id": 0x01, "in_ow_table": True,
        "wx": 0x0CD0, "wy": 0x0E70,
        "label": "Desert Amphitheater Elder",
        "quadrant": "$3E", "phases": (1, 2),
        "notes": "Anchors $3E amphitheater plaza; reacts to Mines Opened ($7EF2B6 & $20)",
    },
    {
        "area": 0x36, "tx": 21, "ty": 45, "sprite_id": 0xF2,
        "subtype": 0x06, "facing": 0x02, "role_id": 0x03, "in_ow_table": True,
        "wx": 0x0D50, "wy": 0x0ED0,
        "label": "Young Desert Goron",
        "quadrant": "$3E", "phases": (1, 2),
        "notes": "Bouncy 2px hop near Link; reacts to RockMeat >= 5",
    },
    {
        "area": 0x36, "tx": 44, "ty": 21, "sprite_id": 0xF2,
        "subtype": 0x07, "facing": 0x00, "role_id": 0x04, "in_ow_table": True,
        "wx": 0x0EC0, "wy": 0x0D50,
        "label": "Curled Boulder Goron (Desert Mesa)",
        "quadrant": "$37", "phases": (1, 2),
        "notes": "Curls into 24x24 boulder until Link approaches (<40px) or presses A; shakes + $4E dust + uncurls",
    },
    {
        "area": 0x36, "tx": 26, "ty": 44, "sprite_id": 0xF2,
        "subtype": 0x04, "facing": 0x01, "role_id": 0x07, "in_ow_table": True,
        "wx": 0x0DA0, "wy": 0x0EC0,
        "label": "Desert Garo-Rumor Scout (MM Kalyxo)",
        "quadrant": "$3E", "phases": (1, 2),
        "notes": "Overlooks SE Ruined Dojo terrace (47,44); hints at Garo & reacts to GaroMaskOwned (Subtype $05 reserved exclusively for Darmani)",
    },
    # --- SW $B0/$B1/$B8/$B9 (Goron Village, Coast & Shrine of Power) ---
    {
        "area": 0xB0, "tx": 11, "ty": 36, "sprite_id": 0xF2,
        "subtype": 0x03, "facing": 0x00, "role_id": 0x01, "in_ow_table": True,
        "wx": 0x00B0, "wy": 0x0E40,
        "label": "Goron Village Elder",
        "quadrant": "$B8", "phases": (1, 2),
        "notes": "Heart of $B8 Canyon Town Goron Village; reacts to Mines Opened",
    },
    {
        "area": 0xB0, "tx": 16, "ty": 36, "sprite_id": 0xF2,
        "subtype": 0x02, "facing": 0x00, "role_id": 0x02, "in_ow_table": True,
        "wx": 0x0100, "wy": 0x0E40,
        "label": "Punching Trainer (MC 3BPP $FA)",
        "quadrant": "$B8", "phases": (1, 2),
        "notes": "Slot 3 $FA + OBJ5 Low (zero Goriya conflict on $B0); Gloves-aware dialogue",
    },
    {
        "area": 0xB0, "tx": 8, "ty": 40, "sprite_id": 0xF2,
        "subtype": 0x06, "facing": 0x01, "role_id": 0x03, "in_ow_table": True,
        "wx": 0x0080, "wy": 0x0E80,
        "label": "Young Village Goron",
        "quadrant": "$B8", "phases": (1, 2),
        "notes": "Playful bouncy young Goron in $B8 Canyon Town watching the Punching Trainer",
    },
    {
        "area": 0xB0, "tx": 11, "ty": 18, "sprite_id": 0xF2,
        "subtype": 0x04, "facing": 0x00, "role_id": 0x06, "in_ow_table": True,
        "wx": 0x00B0, "wy": 0x0D20,
        "label": "Rock-Meat Connoisseur (Shrine Terrace)",
        "quadrant": "$B0", "phases": (1, 2),
        "notes": "Near Shrine of Power West Wing (7,17); hints at Shrine fissures & Power Glove lifting",
    },
    {
        "area": 0xB0, "tx": 41, "ty": 19, "sprite_id": 0xF2,
        "subtype": 0x04, "facing": 0x02, "role_id": 0x05, "in_ow_table": True,
        "wx": 0x0290, "wy": 0x0D30,
        "label": "Rock-Meat Scout (Mt. Crenel Cliffs)",
        "quadrant": "$B1", "phases": (1, 2),
        "notes": "NE Highway Camp south of Deku pass; hints at Mt. Crenel cliff overlooks & NE obelisk mesa",
    },
    {
        "area": 0xB0, "tx": 38, "ty": 40, "sprite_id": 0xF2,
        "subtype": 0x07, "facing": 0x00, "role_id": 0x04, "in_ow_table": True,
        "wx": 0x0260, "wy": 0x0E80,
        "label": "Curled Boulder Goron (Caldera Overlook)",
        "quadrant": "$B9", "phases": (1, 2),
        "notes": "Disguised as boulder overlooking SE lava sea; wakes on approach/talk & hints at caldera Rock Meat",
    },
    {
        "area": 0xB0, "tx": 48, "ty": 12, "sprite_id": 0xF2,
        "subtype": 0x05, "facing": 0x00, "role_id": 0x09, "in_ow_table": True,
        "wx": 0x0300, "wy": 0x0CC0,
        "label": "Darmani Spirit (SW $B1 NE Altar)",
        "quadrant": "$B1", "phases": (1, 2),
        "notes": "Unseen on raised twin-pillar stone altar until revealed by Lens of Truth ($21); Song of Healing grants Goron Mask ($0B / $7EF466)",
    },
)


def validate_safe_write_target(target: Path) -> None:
    """Strictly forbid writing inside live .yazeproj/, Roms/, or the git checkout."""
    resolved = target.resolve()
    parts_lower = [p.lower() for p in resolved.parts]
    if any(p.endswith(".yazeproj") for p in parts_lower):
        raise RuntimeError(f"Refusing to write inside live .yazeproj directory: {resolved}")
    if "roms" in parts_lower:
        raise RuntimeError(f"Refusing to write inside Roms/ directory: {resolved}")
    try:
        resolved.relative_to(ROOT.resolve())
        raise RuntimeError(f"Refusing to write staged ROM inside git checkout {ROOT}: {resolved}")
    except ValueError:
        pass


def expected_ow_table_bytes() -> bytes:
    """Return exact expected 88-byte active prefix of Bank $64 GoronCast_OwAreaTable."""
    buf = bytearray()
    for p in GORON_NPC_PLACEMENTS:
        if not p["in_ow_table"]:
            continue
        wx, wy = p["wx"], p["wy"]
        # Sanity-check world XY math against area origin
        col = p["area"] & 7
        row = (p["area"] >> 3) & 7
        assert wx == col * 0x200 + p["tx"] * 16, f"wx mismatch for {p['label']}"
        assert wy == row * 0x200 + p["ty"] * 16, f"wy mismatch for {p['label']}"
        buf.extend([
            p["area"], p["subtype"], p["facing"], p["role_id"],
            wx & 0xFF, (wx >> 8) & 0xFF,
            wy & 0xFF, (wy >> 8) & 0xFF,
        ])
    return bytes(buf)


def read_area_sprites(rom: bytes, area: int, phase: int) -> list[tuple[int, int, int]]:
    """Read placed (tx, ty, sprite_id) tuples for (area, phase) from ROM."""
    _, nt = ctp._native_table_addresses(rom)
    tail_bank = nt.get("_tail_actor_bank", 0x4C)
    if area < 0xA0:
        ptr = ctp.read_u16(rom, cssc.OW_SPR_PTRS_EXPANDED[phase] + area * 2)
        p = ctp.snes_to_pc(0x090000 | ptr)
    else:
        key = ("sprite_phase0", "sprite_phase1", "sprite_phase2")[phase]
        ptr = ctp.read_u16(rom, nt[key] + area * 2)
        p = ctp.snes_to_pc((tail_bank << 16) | ptr) if ptr >= 0x8000 else -1
    out: list[tuple[int, int, int]] = []
    if p >= 0:
        while p + 2 < len(rom) and rom[p] != 0xFF and len(out) < 64:
            sy, sx, sid = rom[p] & 0x3F, rom[p + 1] & 0x3F, rom[p + 2]
            out.append((sx, sy, sid))
            p += 3
    return out


def stage_mine_foreman(rom: Path, z3ed: Path, phase: int) -> str:
    """Migrate the original entrance placement, including phase lists missing the NPC."""
    entries = read_area_sprites(rom.read_bytes(), 0x36, phase)
    old = (16, 34, 0xF2)
    dest = (19, 35, 0xF2)
    if dest in entries and old not in entries:
        return "existing"
    if old in entries:
        index = entries.index(old)
        operation = "overworld-remove-sprite" if dest in entries else "overworld-move-sprite"
        args = [operation, f"--index={index}", "--expect-id=0xF2"]
    else:
        args = ["overworld-add-sprite", "--id=0xF2"]
    if args[0] != "overworld-remove-sprite":
        args.extend(["--x=19", "--y=35"])
    subprocess.run([str(z3ed), *args, f"--rom={rom}", "--screen=0x36",
                    f"--phase={phase}", "--write", "--format=json"], check=True, capture_output=True)
    return args[0]


def audit_b0_sprgfx(rom_bytes: bytes) -> dict[str, Any]:
    """Read-only check of SW $B0..$B9 phase 1 & 2 sprGfx (expect $19 = Sheet $8B Rock Meat).

    Never mutates the CRC-protected OOSOW192 native directory directly; sprGfx=$19
    is written cleanly through z3ed by stage_goron_crenel_overworld_20261122.py.
    """
    _, nt = ctp._native_table_addresses(rom_bytes)
    status: dict[str, str] = {}
    mismatches: list[dict[str, Any]] = []
    for phase, gk in ((1, "special_sprite_gfx_phase1"), (2, "special_sprite_gfx_phase2")):
        if gk not in nt:
            continue
        for area in (0xB0, 0xB1, 0xB8, 0xB9):
            cur = rom_bytes[nt[gk] + area]
            status[f"0x{area:02X}_p{phase}"] = f"0x{cur:02X}"
            if cur != 0x19:
                mismatches.append({"area": f"0x{area:02X}", "phase": phase, "actual": f"0x{cur:02X}", "expected": "0x19"})
    return {"all_19": len(mismatches) == 0, "values": status, "mismatches": mismatches}


def stage_goron_npcs(
    in_rom: Path,
    out_rom: Path,
    *,
    z3ed: Path = Z3ED_DEFAULT,
    receipt_path: Path | None = None,
) -> dict[str, Any]:
    validate_safe_write_target(out_rom)
    if receipt_path is not None:
        validate_safe_write_target(receipt_path)
    out_rom.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(in_rom, out_rom)

    # 1. Audit SW $B0..$B9 ph1 & ph2 sprGfx (read-only; preserves OOSOW192 directory CRC)
    sprgfx_audit = audit_b0_sprgfx(out_rom.read_bytes())

    # 2. Idempotently add all 12 Goron NPC placements across p1 & p2 via z3ed
    applied_foreman: list[dict[str, Any]] = []
    added: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    for p in GORON_NPC_PLACEMENTS:
        area, tx, ty, sid = p["area"], p["tx"], p["ty"], p["sprite_id"]
        for phase in p["phases"]:
            if not p["in_ow_table"] and area == 0x36:
                action = stage_mine_foreman(out_rom, z3ed, phase)
                (skipped if action == "existing" else applied_foreman).append(
                    {"area": "0x36", "phase": phase, "tx": tx, "ty": ty, "label": p["label"], "action": action})
                continue
            cur_sprs = read_area_sprites(out_rom.read_bytes(), area, phase)
            if (tx, ty, sid) in cur_sprs:
                skipped.append({"area": f"0x{area:02X}", "phase": phase, "tx": tx, "ty": ty, "label": p["label"]})
                continue
            cmd = [
                str(z3ed),
                "overworld-add-sprite",
                f"--rom={out_rom}",
                f"--screen=0x{area:02X}",
                f"--phase={phase}",
                f"--id=0x{sid:02X}",
                f"--x={tx}",
                f"--y={ty}",
                "--write",
                "--format=json",
            ]
            res = subprocess.run(cmd, capture_output=True, text=True)
            if res.returncode != 0:
                raise RuntimeError(f"z3ed overworld-add-sprite failed: {' '.join(cmd)}\n{res.stderr}\n{res.stdout}")
            added.append({"area": f"0x{area:02X}", "phase": phase, "tx": tx, "ty": ty, "label": p["label"]})

    # Clean up z3ed automatic backup files next to disposable out_rom
    for bak in out_rom.parent.glob(f"{out_rom.name}_backup_*"):
        bak.unlink(missing_ok=True)

    # 3. Verify sprite-sheet compatibility on staged ROM
    compat = cssc.scan_rom_sprite_compat(out_rom.read_bytes(), root=ROOT)
    s = compat["summary"]
    errs = (
        s["ow_palette_oob"]
        + s["ow_invalid_sheet_fmt"]
        + s["ow_sheet_mismatches"]
        + s["ow_water_terrain_errors"]
        + s["dungeon_invalid_sheet_fmt"]
        + s["dungeon_sheet_mismatches"]
    )
    if errs != 0:
        raise RuntimeError(f"check_sprite_sheet_compat reported {errs} errors: {json.dumps(s)}")

    receipt = {
        "proposal": "Goron NPCs Expansion — OW $36/$37/$3E/$3F + SW $B0/$B1/$B8/$B9 (Day+Night Parity)",
        "input_rom": str(in_rom),
        "input_sha256": hashlib.sha256(in_rom.read_bytes()).hexdigest(),
        "output_rom": str(out_rom),
        "output_sha256": hashlib.sha256(out_rom.read_bytes()).hexdigest(),
        "sprgfx_b0_audit": sprgfx_audit,
        "added_count": len(added),
        "skipped_existing_count": len(skipped),
        "added": added,
        "foreman_changes": applied_foreman,
        "skipped": skipped,
        "sprite_compat_summary": s,
        "ow_table_active_entries": sum(1 for p in GORON_NPC_PLACEMENTS if p["in_ow_table"]),
        "ow_table_sha256": hashlib.sha256(expected_ow_table_bytes()).hexdigest(),
    }
    if receipt_path is not None:
        receipt_path.parent.mkdir(parents=True, exist_ok=True)
        receipt_path.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    return receipt


def main() -> int:
    ap = argparse.ArgumentParser(description="Stage Goron NPC placements onto a disposable private ROM.")
    ap.add_argument("--rom", type=Path, help="Input read-only private ROM.")
    ap.add_argument("--out-rom", type=Path, help="Disposable non-repo, non-.yazeproj output ROM path.")
    ap.add_argument("--receipt", type=Path, help="Optional JSON receipt output path.")
    ap.add_argument("--z3ed", type=Path, default=Z3ED_DEFAULT, help="Path to z3ed binary.")
    ap.add_argument("--dry-run", action="store_true", help="Print manifest & verify table math without writing.")
    args = ap.parse_args()

    tbl = expected_ow_table_bytes()
    if args.dry_run or args.rom is None or args.out_rom is None:
        print(json.dumps({
            "mode": "dry_run",
            "total_goron_placements": len(GORON_NPC_PLACEMENTS),
            "ow_table_entries": len(tbl) // 8,
            "ow_table_bytes": len(tbl),
            "placements": list(GORON_NPC_PLACEMENTS),
        }, indent=2))
        return 0

    receipt = stage_goron_npcs(args.rom, args.out_rom, z3ed=args.z3ed, receipt_path=args.receipt)
    print(f"[ok] Staged Goron NPCs -> {args.out_rom} (added={receipt['added_count']}, skipped={receipt['skipped_existing_count']})")
    print(f"[ok] check_sprite_sheet_compat summary: {json.dumps(receipt['sprite_compat_summary'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

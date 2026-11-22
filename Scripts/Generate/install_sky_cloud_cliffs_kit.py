#!/usr/bin/env python3
"""Deterministic, idempotent installer for the Minish Cap Cloud Cliffs, Loomi
Homes & Wind Tribe Temple Sky Kit (OOSG World-2 sheets $DF, $E0, $E1, $E2).

Safety Guardrails:
  - Strictly refuses live `.yazeproj/rom` and shared `Roms/` output targets (exit 3).
  - Never touches Bank $47 (remains all-zero; owned by sheet_overrides.py).
  - Never touches Tile16 $D28-$D36 (used by LW $0F), $EB1-$EBC (graves/lava),
    or Data/tile16_pins.json.
  - Never alters Sky $8E/$8F bridge end art (decisions.org:5885).
  - Verifies 0 non-Sky users before applying the 5 in-place broken-corner fixes
    ($16E, $7FF, $8CE, $8DC, $8F4).

Modes:
  1. Default / --check / --dry-run:
     Installs Bank $45 extended palettes (Aux1 $17 R3/R4 HI, Main $07 R4 LO idx 7,
     Main $08/$09, Aux1 $20/$22, Aux2 $21/$23), PC_PAL_GROUP ($0D/$0E/$0F/$15),
     Sky map headers ($84-$87, $8C-$8F), 5 broken-corner Tile16 fixes, and 149
     new modular Tile16 definitions, then re-encodes OOSOW192 CRCs.
  2. --inject-bank23-preview (private scratch preview ROMs ONLY):
     Also LZ2-compresses gDF..gE2.txt + compiled Sky sheets gEB..gF5.txt into
     free Bank $62 ($62:A000+) and updates Bank $23 ($23:FD00/$FE00/$FF00)
     pointers inside the PRIVATE preview ROM copy so `z3ed overworld-render`
     renders the exact 3BPP sheets + Bank $45 palettes natively!

Usage:
  python3 Scripts/Generate/install_sky_cloud_cliffs_kit.py --rom /tmp/sky_test.sfc --dry-run
  python3 Scripts/Generate/install_sky_cloud_cliffs_kit.py --rom /tmp/sky_test.sfc
  python3 Scripts/Generate/install_sky_cloud_cliffs_kit.py --rom /tmp/sky_test.sfc --check
  python3 Scripts/Generate/install_sky_cloud_cliffs_kit.py --rom /tmp/sky_preview.sfc --inject-bank23-preview
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import struct
import sys
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
SCRIPT_DIR = Path(__file__).resolve().parent
DEFAULT_CATALOG = ROOT / "Data" / "graphics" / "sky_overworld" / "sky_cloud_cliffs_catalog.json"

sys.path.insert(0, str(SCRIPT_DIR))
sys.path.insert(0, str(ROOT / "Scripts" / "Build"))
import check_tile16_pins as ctp  # noqa: E402
import lyra_native_loaders as lnl  # noqa: E402
import lz2  # noqa: E402
import sheet_codec  # noqa: E402

PC_PAL_GROUP = 0x075504
PC_LEGACY_MAIN_PAL = 0x140160
PC_LEGACY_PAL_SET = 0x04C635
PC_LEGACY_GFX = 0x140480
BANK47_PC_START = 0x238000
BANK47_PC_END = 0x240000
BANK23_B_PC = 0x11FD00
BANK23_H_PC = 0x11FE00
BANK23_L_PC = 0x11FF00
PREVIEW_BANK62_SNES = 0x62A000  # PC 0x312000..0x317FFF (24 KiB free in Bank $62 for private previews!)
SKY_MAPS = {0x84, 0x85, 0x86, 0x87, 0x8C, 0x8D, 0x8E, 0x8F, 0x94}
FORBIDDEN_TILE16_IDS = set(range(0x0D28, 0x0D37)) | set(range(0x0EB1, 0x0ED8))


def _hex(val: str | int) -> int:
    return int(val, 0) if isinstance(val, str) else int(val)


def _snes_to_pc(snes: int) -> int:
    return ((snes & 0x7F0000) >> 1) | (snes & 0x7FFF)


def _assert_safe_target_rom(path: Path) -> None:
    resolved = path.resolve()
    text = str(resolved)
    if (
        ".yazeproj" in text
        or "/Roms/" in text
        or resolved.parent.name == "Roms"
        or "DevBuilds" in text
        or str(resolved).endswith("/base_rom.sfc")
    ):
        print(
            f"ERROR: Refusing to modify protected/live/shared ROM target: {resolved}\n"
            "Write only to a private scratch/tmp copy.",
            file=sys.stderr,
        )
        sys.exit(3)


def _compute_expected_palettes(rom: bytes, catalog: dict[str, Any]) -> list[tuple[str, int, bytes]]:
    writes: list[tuple[str, int, bytes]] = []
    # Keep intermediate state for chained clones (e.g. aux1_20 cloning aux1_17 before/after)
    buf = bytearray(rom)
    for name, spec in catalog["palettes"].items():
        pc = _hex(spec["pc"])
        nwords = int(spec["words"])
        if "values" in spec:
            words = [_hex(v) for v in spec["values"]]
            if len(words) != nwords:
                raise ValueError(f"Palette {name}: expected {nwords} words, got {len(words)}")
        else:
            src_pc = _hex(spec["clone_from_pc"])
            words = list(struct.unpack_from(f"<{nwords}H", buf, src_pc))
            if "patch_slice" in spec:
                sl = spec["patch_slice"]
                start = int(sl["start"])
                vals = [_hex(v) for v in sl["values"]]
                words[start : start + len(vals)] = vals
            for k, v in spec.get("patch_words", {}).items():
                words[int(k)] = _hex(v)
        for w in words:
            if not (0 <= w <= 0x7FFF):
                raise ValueError(f"Palette {name}: invalid BGR555 word 0x{w:04X}")
        packed = struct.pack(f"<{nwords}H", *words)
        buf[pc : pc + len(packed)] = packed
        writes.append((f"palette:{name}", pc, packed))
    return writes


def _compute_expected_pal_groups(
    catalog: dict[str, Any],
    *,
    beaten_87: bool = False,
) -> list[tuple[str, int, bytes]]:
    writes: list[tuple[str, int, bytes]] = []
    for pset_s, spec in catalog["palette_sets"].items():
        pset = _hex(pset_s)
        if pset == 0x07:
            raise ValueError("Refusing to modify shared palette_set $07")
        if pset >= 0x1F:
            raise ValueError(f"Refusing out-of-range palette_set 0x{pset:02X} (valid: 0x00..0x1E)")
        aux1 = _hex(spec["aux1"])
        aux2 = _hex(spec["aux2"])
        anim = _hex(spec["anim"])
        if beaten_87 and pset == 0x19:
            ds = catalog.get("dual_state_palettes", {}).get("0x87", {}).get("beaten_royal_gold", {})
            aux1 = _hex(ds.get("asm_override_aux1", "0x29"))
            aux2 = _hex(ds.get("asm_override_aux2", "0x2A"))
            anim = _hex(ds.get("anim", "0x0A"))
        data = bytes([aux1, aux2, anim, 0xFF])
        writes.append((f"pal_group:0x{pset:02X}", PC_PAL_GROUP + pset * 4, data))
    return writes


def _verify_tile16_safety(
    rom: bytes,
    new_ids: set[int],
    fix_ids: set[int],
    reclaim_allowed_maps: dict[int, set[int]] | None = None,
) -> None:
    reclaim_allowed_maps = reclaim_allowed_maps or {}
    overlap = (new_ids | fix_ids) & FORBIDDEN_TILE16_IDS
    if overlap:
        raise ValueError(f"Refusing to write forbidden Tile16 IDs: {[hex(x) for x in sorted(overlap)]}")

    capacity, native_tables = ctp._native_table_addresses(rom)
    map32 = ctp.decode_map32_table(rom)
    used_by: dict[int, set[int]] = {}
    for m in range(capacity):
        for row in ctp.decode_map16_grid(rom, m, map32, native_tables):
            for t in row:
                if t in new_ids or t in fix_ids:
                    used_by.setdefault(t, set()).add(m)

    new_conflicts = sorted(
        t for t in new_ids if (used_by.get(t, set()) - reclaim_allowed_maps.get(t, set()))
    )
    if new_conflicts:
        raise ValueError(
            "Target new/reclaimed Tile16 IDs are used on foreign live maps: "
            + ", ".join(f"0x{t:03X}" for t in new_conflicts[:15])
        )
    for t in sorted(fix_ids):
        non_sky = sorted(used_by.get(t, set()) - SKY_MAPS)
        if non_sky:
            raise ValueError(f"In-place corner fix 0x{t:03X} has non-Sky users: {[hex(m) for m in non_sky]}")

    pins_path = ROOT / "Data" / "tile16_pins.json"
    if pins_path.is_file():
        pins_data = json.loads(pins_path.read_text(encoding="utf-8"))
        pinned = {int(k, 16) for k in pins_data.get("tile16", {})}
        pin_conflicts = (new_ids | fix_ids) & pinned
        if pin_conflicts:
            raise ValueError(
                "Target Tile16 IDs conflict with Data/tile16_pins.json: "
                + ", ".join(f"0x{t:03X}" for t in sorted(pin_conflicts))
            )


def _inject_bank23_preview_sheets(out: bytearray, catalog: dict[str, Any]) -> list[str]:
    """Private scratch preview ONLY: LZ2-pack World-2 $DF-$E2/$EA/$FD/$FE + live Sky $EB-$F5
    into Bank $62 ($62:A000+) and repoint Bank $23 table so z3ed renders natively."""
    sky_dir = ROOT / "Data" / "graphics" / "sky_overworld"
    sheet_ids = [
        0xDF, 0xE0, 0xE1, 0xE2, 0xEA, 0xFD, 0xFE,
        0xEB, 0xEC, 0xED, 0xEE, 0xEF, 0xF0, 0xF1, 0xF2, 0xF5,
    ]
    snes_cursor = PREVIEW_BANK62_SNES
    injected: list[str] = []

    for sid in sheet_ids:
        txt_path = sky_dir / f"g{sid:02X}.txt"
        if not txt_path.is_file():
            raise FileNotFoundError(f"Missing Sky 3BPP sheet text file: {txt_path}")
        raw = sheet_codec.grid_to_sheet(sheet_codec.text_to_grid(txt_path.read_text(encoding="utf-8")))
        comp = lz2.compress(raw)
        dec = lz2.decompress(comp, 0, max_output=0x600)
        dec_bytes = dec[0] if isinstance(dec, tuple) else dec
        if bytes(dec_bytes) != raw:
            raise RuntimeError(f"LZ2 round-trip verification failed for sheet 0x{sid:02X}")
        if (snes_cursor & 0xFFFF) + len(comp) > 0x10000:
            raise RuntimeError(f"Preview Bank $62 overflow at sheet 0x{sid:02X}")
        pc_dst = _snes_to_pc(snes_cursor)
        out[pc_dst : pc_dst + len(comp)] = comp
        out[BANK23_B_PC + sid] = (snes_cursor >> 16) & 0xFF
        out[BANK23_H_PC + sid] = (snes_cursor >> 8) & 0xFF
        out[BANK23_L_PC + sid] = snes_cursor & 0xFF
        injected.append(f"0x{sid:02X}@${snes_cursor:06X}({len(comp)}B)")
        snes_cursor += len(comp)
    return injected


def apply_or_check(
    rom_bytes: bytes,
    catalog: dict[str, Any],
    *,
    check_only: bool = False,
    inject_bank23_preview: bool = False,
    beaten_87: bool = False,
) -> tuple[bytes, list[str], dict[str, Any]]:
    if len(rom_bytes) < 0x200000 or len(rom_bytes) % 0x8000 != 0:
        raise ValueError(f"Expected unheadered LoROM >= 2 MiB; got {len(rom_bytes)} bytes")
    if any(rom_bytes[BANK47_PC_START:BANK47_PC_END]):
        raise ValueError("Bank $47 (PC 0x238000..0x240000) is non-zero; refusing compiled/patched ROM")

    raw_dir = rom_bytes[lnl.DIRECTORY_PC : lnl.DIRECTORY_PC + lnl.DIRECTORY_SIZE]
    if not raw_dir.startswith(lnl.MAGIC):
        raise ValueError("Missing OOSOW192 directory at PC 0x147000")
    revision = struct.unpack_from("<H", raw_dir, 8)[0]
    if revision != 5:
        raise ValueError(f"Expected OOSOW192 rev 5, got {revision}")

    capacity, tail_actor_bank, entries_map = lnl.read_native_directory(
        rom_bytes, experimental_page_tile16=True
    )
    pc_main_pal = lnl.pc(entries_map[2][0])
    pc_gfx = lnl.pc(entries_map[6][0])
    pc_pal_set = lnl.pc(entries_map[31][0])
    pc_dict400 = lnl.pc(entries_map[400][0])

    out = bytearray(rom_bytes)
    mismatches: list[str] = []
    patches_applied = 0

    def patch(label: str, offset: int, expected: bytes) -> None:
        nonlocal patches_applied
        actual = bytes(out[offset : offset + len(expected)])
        if actual != expected:
            if check_only:
                mismatches.append(f"{label} @ PC 0x{offset:06X}: got {actual.hex()} expected {expected.hex()}")
            else:
                out[offset : offset + len(expected)] = expected
                patches_applied += 1

    # 1. Bank $45 Palettes
    for label, pc, data in _compute_expected_palettes(rom_bytes, catalog):
        patch(label, pc, data)

    # 2. Palette Group Table ($075504)
    for label, pc, data in _compute_expected_pal_groups(catalog, beaten_87=beaten_87):
        patch(label, pc, data)

    # 3. Sky Map Headers (native + legacy mirrors; zero map layout edits)
    for map_s, spec in catalog["map_bindings"].items():
        m = _hex(map_s)
        if "main_palette" in spec:
            mp = bytes([_hex(spec["main_palette"])])
            patch(f"native:main_pal[0x{m:02X}]", pc_main_pal + m, mp)
            if m < 160:
                patch(f"legacy:main_pal[0x{m:02X}]", PC_LEGACY_MAIN_PAL + m, mp)
        if "palette_set" in spec:
            ps = bytes([_hex(spec["palette_set"])])
            patch(f"native:pal_set[0x{m:02X}]", pc_pal_set + m, ps)
            if m < 160:
                patch(f"legacy:pal_set[0x{m:02X}]", PC_LEGACY_PAL_SET + m, ps)
        for slot_s, sheet_s in spec.get("gfx_slots", {}).items():
            slot = int(slot_s)
            sb = bytes([_hex(sheet_s)])
            patch(f"native:gfx[0x{m:02X}][{slot}]", pc_gfx + m * 8 + slot, sb)
            if m < 160:
                patch(f"legacy:gfx[0x{m:02X}][{slot}]", PC_LEGACY_GFX + m * 8 + slot, sb)

    # 4. In-Place Broken Corner Fixes + Modular & Reclaimed-$87 Tile16s
    fix_patches: list[tuple[int, bytes]] = []
    fix_ids: set[int] = set()
    for tid_s, spec in catalog.get("in_place_corner_fixes", {}).items():
        tid = _hex(tid_s)
        packed = struct.pack("<4H", *[_hex(w) for w in spec["global_words"]])
        fix_patches.append((tid, packed))
        if bytes(out[pc_dict400 + tid * 8 : pc_dict400 + tid * 8 + 8]) != packed:
            fix_ids.add(tid)

    new_patches: list[tuple[int, str, bytes]] = []
    new_ids: set[int] = set()
    reclaim_allowed: dict[int, set[int]] = {}
    for tile in catalog["tiles"]:
        tid = _hex(tile["id"])
        packed = struct.pack("<4H", *[_hex(w) for w in tile["global_words"]])
        new_patches.append((tid, tile["name"], packed))
        if "reclaimed_from_map" in tile:
            reclaim_allowed[tid] = {_hex(tile["reclaimed_from_map"])}
        if bytes(out[pc_dict400 + tid * 8 : pc_dict400 + tid * 8 + 8]) != packed:
            new_ids.add(tid)

    if not check_only and (new_ids or fix_ids):
        _verify_tile16_safety(rom_bytes, new_ids, fix_ids, reclaim_allowed)

    for tid, packed in fix_patches:
        patch(f"corner_fix:0x{tid:03X}", pc_dict400 + tid * 8, packed)
    for tid, name, packed in new_patches:
        patch(f"tile16:0x{tid:03X}({name})", pc_dict400 + tid * 8, packed)

    preview_sheets: list[str] = []
    if not check_only:
        if inject_bank23_preview:
            preview_sheets = _inject_bank23_preview_sheets(out, catalog)

        # Re-encode OOSOW192 directory CRCs
        dir_entries = [(eid, addr, rows) for eid, (addr, rows) in entries_map.items()]
        new_dir = lnl._encode_native_directory(
            bytes(out),
            dir_entries,
            tail_actor_bank=tail_actor_bank,
            capacity=capacity,
            revision=revision,
        )
        out[lnl.DIRECTORY_PC : lnl.DIRECTORY_PC + lnl.DIRECTORY_SIZE] = new_dir

        if any(out[BANK47_PC_START:BANK47_PC_END]):
            raise RuntimeError("Internal error: Bank $47 became non-zero!")
        lnl.read_native_directory(bytes(out), experimental_page_tile16=True)

    meta = {
        "patches_applied": patches_applied,
        "tile16_new": len(new_patches),
        "corner_fixes": len(fix_patches),
        "preview_sheets_injected": preview_sheets,
    }
    return bytes(out), mismatches, meta


def _atomic_write(path: Path, data: bytes) -> None:
    path = path.resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=f".{path.name}.", delete=False) as tmp:
        tmp_path = Path(tmp.name)
        tmp.write(data)
        tmp.flush()
        os.fsync(tmp.fileno())
    try:
        os.replace(tmp_path, path)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--rom", required=True, type=Path, help="Target private rev5 OOSOW192 ROM copy")
    ap.add_argument("--catalog", type=Path, default=DEFAULT_CATALOG)
    ap.add_argument("--check", action="store_true", help="Verify kit installation without modifying ROM")
    ap.add_argument("--dry-run", action="store_true", help="Validate preconditions without writing ROM")
    ap.add_argument(
        "--inject-bank23-preview",
        action="store_true",
        help="Private scratch preview ONLY: LZ2-inject $DF-$E2/$EA/$FD/$FE + $EB-$F5 into Bank $62 & Bank $23 for z3ed rendering",
    )
    ap.add_argument(
        "--beaten-87",
        action="store_true",
        help="Private scratch preview ONLY: point pset $19 to Beaten Royal Gold (Aux1=$29, Aux2=$2A) for z3ed Beaten $87 renders",
    )
    args = ap.parse_args(argv)

    if not args.check and not args.dry_run:
        _assert_safe_target_rom(args.rom)
    if not args.rom.is_file():
        print(f"ERROR: ROM not found: {args.rom}", file=sys.stderr)
        return 1
    if not args.catalog.is_file():
        print(f"ERROR: Catalog not found: {args.catalog}", file=sys.stderr)
        return 1

    catalog = json.loads(args.catalog.read_text(encoding="utf-8"))
    before = args.rom.read_bytes()
    before_sha = hashlib.sha256(before).hexdigest()

    try:
        after, mismatches, meta = apply_or_check(
            before,
            catalog,
            check_only=args.check,
            inject_bank23_preview=(args.inject_bank23_preview and not args.check),
            beaten_87=args.beaten_87,
        )
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    if args.check:
        if mismatches:
            print(f"[!] Kit NOT cleanly installed ({len(mismatches)} mismatches):", file=sys.stderr)
            for msg in mismatches[:20]:
                print(f"    - {msg}", file=sys.stderr)
            return 1
        print(f"[+] Sky Cloud Cliffs Kit verified cleanly on {args.rom} (sha256={before_sha[:16]}..., Bank $47=0)")
        return 0

    if args.dry_run:
        print(json.dumps({"mode": "dry-run", "rom": str(args.rom), "before_sha256": before_sha[:16], **meta}, indent=2))
        return 0

    _atomic_write(args.rom, after)
    _, post_mismatches, _ = apply_or_check(
        args.rom.read_bytes(), catalog, check_only=True, beaten_87=args.beaten_87
    )
    if post_mismatches:
        print(f"ERROR: Post-write check failed ({len(post_mismatches)} mismatches)", file=sys.stderr)
        return 1
    after_sha = hashlib.sha256(after).hexdigest()
    print(json.dumps({
        "mode": "applied",
        "rom": str(args.rom),
        "before_sha256": before_sha[:16],
        "after_sha256": after_sha[:16],
        **meta,
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

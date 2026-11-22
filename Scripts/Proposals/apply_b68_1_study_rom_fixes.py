#!/usr/bin/env python3
"""Guarded, idempotent proposal script for remaining v0.9.0-b68.1 ROM data deltas
relative to authoring ROM SHA-256 7338991eab87282ade989dbfa6eb64ed240fd41c2b175735c9fecb3a61061b58
(or post-abyss-sprite-cleanup live base c6bf6f7109aadb1c7b07c88b2311359f2bf21de8e344c44ce8167977bbd78e32).

NEVER modifies live .yazeproj/rom, main checkout, beta1-b68-integration-20261121,
Roms/, or DevBuilds/. Runs read-only in --dry-run mode unless --output points to
an isolated scratch/private copy.

Changes applied (preserving native OOSOW192 actor rows via z3ed):
  1. OW $2A ph1/ph2 spr_gfx: 0x0A / 0x0E -> 0x04 (Slot-0 head $BB for 0x41 BlueSoldier).
  2. OW $1B ph2: remove duplicate $A9@(19,22), keep solo mini-boss $A9@(15,18).
  3. OW $68 ph2: deduplicate exact duplicate 0x08@(0,32) and 0x08@(11,14) spawns.
  4. OW $76 ph1: deduplicate exact duplicate 0x08/0x0B/0x0D/0x00 stacked spawns.
  5. Sheets $50/$4B/$81: relocate from Bank $63 ($E3:8000/$E3:84A0/$E3:89D0) to Bank $5D
     ($DD:C000/$DD:C4A0/$DD:C9D0, PC 0x2EC000..0x2EDFFF) across both pointer tables
     ($00CF80/$D05F/$D13E and $23FD00/$FE00/$FF00), verifying 1536-B LZ2 round-trip,
     and zero stale 0x318000..0x318FFF in Bank $63.
  6. OW $16 & OW $17 (Option 1a): unify palettes to Royal Valley Gothic
     (CustomBG=$25A6, MainPal=5, AreaPal/palGroup=$0C) across both legacy tables and
     Rev 5 Bank $46 directory tables (preserving OW $16 aux_grp=$3F, OW $17 aux_grp=$29,
     and sprite palettes unchanged), and re-seal + verify OOSOW192 CRCs.
"""
from __future__ import annotations

import argparse
import hashlib
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
from typing import Any, NamedTuple

ROOT = Path(__file__).resolve().parents[2]
for _rel in ("Scripts/Build", "Scripts/Generate"):
    _p = str(ROOT / _rel)
    if _p not in sys.path:
        sys.path.insert(0, _p)
import check_sprite_sheet_compat as cssc  # noqa: E402
import check_tile16_pins as ctp  # noqa: E402
import lyra_native_loaders as lnl  # noqa: E402
import lz2  # noqa: E402
import scene_intent_common as sic  # noqa: E402
import sheet_table  # noqa: E402

DEFAULT_INPUT = Path("/Users/scawful/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/rom")
EXPECTED_BASE_SHA256 = "7338991eab87282ade989dbfa6eb64ed240fd41c2b175735c9fecb3a61061b58"
ACCEPTED_BASE_SHA256S = frozenset({
    EXPECTED_BASE_SHA256,
    # Live .yazeproj/rom updated at 04:52 after Abyss sprite cleanup (already includes OW $68/$76 dedup):
    "c6bf6f7109aadb1c7b07c88b2311359f2bf21de8e344c44ce8167977bbd78e32",
})

FORBIDDEN_ROOTS = (
    Path("/Users/scawful/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj"),
    Path("/Users/scawful/src/hobby/oracle-of-secrets"),
    Path("/Users/scawful/src/hobby/oracle-of-secrets-worktrees/beta1-b68-integration-20261121"),
)


class ByteHunk(NamedTuple):
    name: str
    offset: int
    before: bytes
    after: bytes


BYTE_HUNKS: tuple[ByteHunk, ...] = (
    ByteHunk(name="ow2a_ph1_spr_gfx", offset=0x007AAB, before=bytes((0x0A,)), after=bytes((0x04,))),
    ByteHunk(name="ow2a_ph2_spr_gfx", offset=0x007AEB, before=bytes((0x0E,)), after=bytes((0x04,))),
)

BANK63_STALE_START = 0x318000
BANK63_STALE_END = 0x319000
BANK5D_DST_START = 0x2EC000
BANK5D_DST_END = 0x2EE000
GRAVEYARD_SHEET_SPECS: tuple[tuple[int, int, int], ...] = (
    (0x50, 0xE38000, 0xDDC000),
    (0x4B, 0xE384A0, 0xDDC4A0),
    (0x81, 0xE389D0, 0xDDC9D0),
)

GOTHIC_TARGET_BG = 0x25A6
GOTHIC_TARGET_MAIN_PAL = 0x05
GOTHIC_TARGET_AREA_PAL = 0x0C
PC_AREA_PAL_NEW = 0x04C635

# (area_id, expected_before_bg, expected_before_main_pal, expected_before_area_pal)
GOTHIC_UNIFY_AREAS: tuple[tuple[int, int, int, int], ...] = (
    (0x16, 0x2669, 0x00, 0x01),
    (0x17, 0x2669, 0x00, 0x12),
)


def find_z3ed() -> str:
    env = os.environ.get("OOS_Z3ED_BIN", "").strip()
    if env and Path(env).is_file():
        return env
    res = subprocess.run(
        ["bash", "-c", f'source "{ROOT / "Scripts/Build/z3ed_locator.sh"}" && oos_find_z3ed "{ROOT}"'],
        capture_output=True, text=True, check=False,
    )
    cand = res.stdout.strip().splitlines()[-1].strip() if res.stdout.strip() else ""
    if cand and Path(cand).is_file():
        return cand
    for p in sorted(Path("/Users/scawful/.yaze/qualified").glob("*/z3ed")):
        return str(p)
    found = shutil.which("z3ed")
    if found:
        return found
    raise FileNotFoundError("z3ed binary not found (set OOS_Z3ED_BIN or install qualified z3ed)")


def validate_safe_output(target: Path) -> Path:
    resolved = target.expanduser().resolve()
    for root in FORBIDDEN_ROOTS:
        root_res = root.resolve()
        if resolved == root_res or root_res in resolved.parents:
            raise ValueError(f"Refusing to write inside protected location: {resolved}")
    if any(part in ("Roms", "DevBuilds") for part in resolved.parts):
        raise ValueError(f"Refusing to write into protected ROMs/DevBuilds folder: {resolved}")
    return resolved


def _read_ow_sprites(rom: bytes, screen: int, phase: int) -> list[tuple[int, int, int, int]]:
    """Return [(index, x, y, sprite_id), ...] for Bank $09 expanded sprite list."""
    ptr = ctp.read_u16(rom, cssc.OW_SPR_PTRS_EXPANDED[phase] + screen * 2)
    pc = ctp.snes_to_pc(0x090000 | ptr)
    out: list[tuple[int, int, int, int]] = []
    idx = 0
    while pc + 2 < len(rom) and rom[pc] != 0xFF:
        y = rom[pc] & 0x3F
        x = rom[pc + 1] & 0x3F
        sid = rom[pc + 2]
        out.append((idx, x, y, sid))
        pc += 3
        idx += 1
    return out


def plan_sprite_removals(rom: bytes) -> tuple[list[dict[str, Any]], list[str]]:
    ops: list[dict[str, Any]] = []
    notes: list[str] = []

    # 1. OW $1B ph2: keep first $A9 (15,18), remove extra $A9 spawns (e.g. (19,22)).
    spr_1b = _read_ow_sprites(rom, 0x1B, 2)
    wolfos_1b = [s for s in spr_1b if s[3] == 0xA9]
    if len(wolfos_1b) == 1:
        notes.append("ow1b_ph2_solo_wolfos:already_applied")
    elif len(wolfos_1b) >= 2:
        for idx, x, y, sid in reversed(wolfos_1b[1:]):
            ops.append({"action": "remove", "screen": 0x1B, "phase": 2, "index": idx, "sid": sid, "x": x, "y": y})
        notes.append(f"ow1b_ph2_solo_wolfos:remove_{len(wolfos_1b)-1}")
    else:
        raise ValueError("OW $1B ph2 has zero 0xA9 Wolfos entries")

    # 2. OW $68 ph2 & OW $76 ph1: remove exact duplicate (x, y, sid) entries.
    for tag, scr, ph in (("ow68_ph2_dedup_spawns", 0x68, 2), ("ow76_ph1_dedup_spawns", 0x76, 1)):
        seen: set[tuple[int, int, int]] = set()
        dups: list[tuple[int, int, int, int]] = []
        for idx, x, y, sid in _read_ow_sprites(rom, scr, ph):
            key = (x, y, sid)
            if key in seen:
                dups.append((idx, x, y, sid))
            else:
                seen.add(key)
        if not dups:
            notes.append(f"{tag}:already_applied")
        else:
            for idx, x, y, sid in reversed(dups):
                ops.append({"action": "remove", "screen": scr, "phase": ph, "index": idx, "sid": sid, "x": x, "y": y})
            notes.append(f"{tag}:remove_{len(dups)}")

    return ops, notes


def _read_ptr_pair(data: bytes, sid: int) -> tuple[int, int]:
    new = (
        (data[sheet_table.pc(sheet_table.NEW_BANK) + sid] << 16)
        | (data[sheet_table.pc(sheet_table.NEW_HIGH) + sid] << 8)
        | data[sheet_table.pc(sheet_table.NEW_LOW) + sid]
    )
    if sid >= sheet_table.N:
        return new, new
    leg = (
        (data[sheet_table.pc(sheet_table.TBL_BANK) + sid] << 16)
        | (data[sheet_table.pc(sheet_table.TBL_HIGH) + sid] << 8)
        | data[sheet_table.pc(sheet_table.TBL_LOW) + sid]
    )
    return leg, new


def _write_ptr_pair(data: bytearray, sid: int, snes: int) -> None:
    bank = (snes >> 16) & 0xFF
    hi = (snes >> 8) & 0xFF
    lo = snes & 0xFF
    tables = [(sheet_table.NEW_BANK, sheet_table.NEW_HIGH, sheet_table.NEW_LOW)]
    if sid < sheet_table.N:
        tables.append((sheet_table.TBL_BANK, sheet_table.TBL_HIGH, sheet_table.TBL_LOW))
    for tb, th, tl in tables:
        data[sheet_table.pc(tb) + sid] = bank
        data[sheet_table.pc(th) + sid] = hi
        data[sheet_table.pc(tl) + sid] = lo


def relocate_graveyard_sheets_to_bank5d(
    data: bytearray, *, require_exact_src: bool = True
) -> dict[str, Any]:
    """Move compressed sheets $50/$4B/$81 from Bank $63 ($E3) to Bank $5D ($DD)."""
    if len(data) < BANK63_STALE_END:
        raise ValueError(f"ROM too short for Bank $63 relocation check: {len(data):#x}")

    stale_zero = all(b == 0 for b in data[BANK63_STALE_START:BANK63_STALE_END])
    ptrs = {sid: _read_ptr_pair(data, sid) for sid, _, _ in GRAVEYARD_SHEET_SPECS}
    for sid, (leg, new) in ptrs.items():
        if leg != new:
            raise ValueError(
                f"Sheet 0x{sid:02X} pointer mismatch between legacy (${leg:06X}) and bank23 (${new:06X})"
            )

    if stale_zero and all(
        BANK5D_DST_START <= sheet_table.pc(ptrs[sid][0]) < BANK5D_DST_END
        for sid, _, _ in GRAVEYARD_SHEET_SPECS
    ):
        sheets_info = {}
        for sid, _, expected_dst in GRAVEYARD_SHEET_SPECS:
            p = ptrs[sid][0]
            if require_exact_src and p != expected_dst:
                raise ValueError(
                    f"Sheet 0x{sid:02X} already in Bank $5D at ${p:06X}, expected ${expected_dst:06X}"
                )
            dec, clen = sheet_table.decomp(data, p)
            if len(dec) != 0x600:
                raise ValueError(f"Sheet 0x{sid:02X} decompressed length {len(dec)} != 1536")
            sheets_info[f"0x{sid:02X}"] = {"snes": f"${p:06X}", "clen": clen}
        return {"status": "already_applied", "sheets": sheets_info}

    if any(b != 0 for b in data[BANK5D_DST_START:BANK5D_DST_END]):
        raise ValueError("Target Bank $5D slice [0x2EC000..0x2EDFFF] is not empty")

    cursor_pc = BANK5D_DST_START
    sheets_info: dict[str, Any] = {}
    for sid, expected_src, expected_dst in GRAVEYARD_SHEET_SPECS:
        src_snes = ptrs[sid][0]
        src_pc = sheet_table.pc(src_snes)
        if require_exact_src and src_snes != expected_src:
            raise ValueError(
                f"Sheet 0x{sid:02X} preimage pointer mismatch: got ${src_snes:06X}, expected ${expected_src:06X}"
            )
        if not (BANK63_STALE_START <= src_pc < 0x320000):
            raise ValueError(f"Sheet 0x{sid:02X} source ${src_snes:06X} is not in Bank $63")
        dec_orig, clen = lz2.decompress(data, src_pc)
        if len(dec_orig) != 0x600:
            raise ValueError(f"Sheet 0x{sid:02X} source decompressed length {len(dec_orig)} != 1536")
        if cursor_pc + clen > BANK5D_DST_END:
            raise ValueError(f"Sheet 0x{sid:02X} overflows Bank $5D allocation at 0x{cursor_pc:06X}")
        comp = bytes(data[src_pc : src_pc + clen])
        data[cursor_pc : cursor_pc + clen] = comp
        dec_check, clen_check = lz2.decompress(data, cursor_pc)
        if dec_check != dec_orig or clen_check != clen:
            raise ValueError(f"Sheet 0x{sid:02X} Bank $5D copy verification failed")
        dst_snes = ((0x80 | (cursor_pc // 0x8000)) << 16) | (0x8000 | (cursor_pc & 0x7FFF))
        if require_exact_src and dst_snes != expected_dst:
            raise ValueError(
                f"Sheet 0x{sid:02X} landed at ${dst_snes:06X}, expected ${expected_dst:06X}"
            )
        _write_ptr_pair(data, sid, dst_snes)
        back, _ = sheet_table.decomp(data, sheet_table.ptr(data, sid))
        if back != dec_orig:
            raise ValueError(f"Sheet 0x{sid:02X} pointer readback mismatch")
        sheets_info[f"0x{sid:02X}"] = {
            "from": f"${src_snes:06X}",
            "to": f"${dst_snes:06X}",
            "pc": f"0x{cursor_pc:06X}",
            "clen": clen,
        }
        cursor_pc += (clen + 15) & ~15

    data[BANK63_STALE_START:BANK63_STALE_END] = b"\x00" * (BANK63_STALE_END - BANK63_STALE_START)
    return {"status": "applied", "sheets": sheets_info}


def unify_graveyard_gothic_palettes(
    data: bytearray, *, require_native_dir: bool = True
) -> dict[str, Any]:
    """Unify OW $16 and OW $17 to OW $0E/$0F Royal Valley Gothic palette (Option 1a)."""
    has_dir = data[lnl.DIRECTORY_PC : lnl.DIRECTORY_PC + 8] == lnl.MAGIC
    if not has_dir and require_native_dir:
        raise ValueError("Expected OOSOW192 native directory on input ROM")

    dir_meta = None
    rev5_bg_pc = rev5_main_pal_pc = rev5_pal_set_pc = None
    if has_dir:
        capacity, tail_actor_bank, entries_map = lnl.read_native_directory(
            bytes(data), experimental_page_tile16=True
        )
        revision = struct.unpack_from("<H", data, lnl.DIRECTORY_PC + 8)[0]
        dir_meta = (capacity, tail_actor_bank, entries_map, revision)
        rev5_bg_pc = lnl.pc(entries_map[1][0])
        rev5_main_pal_pc = lnl.pc(entries_map[2][0])
        rev5_pal_set_pc = lnl.pc(entries_map[31][0])

    applied_areas: list[str] = []
    already_areas: list[str] = []
    for area, before_bg, before_mp, before_ap in GOTHIC_UNIFY_AREAS:
        bg_locs = [sic.PC_ZS_CUSTOM_BG_PAL + area * 2]
        mp_locs = [sic.PC_ZS_MAIN_PAL_ARR + area]
        ap_locs = [sic.PC_AREA_PAL + area, PC_AREA_PAL_NEW + area]
        if dir_meta is not None:
            bg_locs.append(rev5_bg_pc + area * 2)
            mp_locs.append(rev5_main_pal_pc + area)
            ap_locs.append(rev5_pal_set_pc + area)

        cur_bg = [int.from_bytes(data[p : p + 2], "little") for p in bg_locs]
        cur_mp = [data[p] for p in mp_locs]
        cur_ap = [data[p] for p in ap_locs]

        if (
            all(v == GOTHIC_TARGET_BG for v in cur_bg)
            and all(v == GOTHIC_TARGET_MAIN_PAL for v in cur_mp)
            and all(v == GOTHIC_TARGET_AREA_PAL for v in cur_ap)
        ):
            already_areas.append(f"0x{area:02X}")
            continue

        if not (
            all(v == before_bg for v in cur_bg)
            and all(v == before_mp for v in cur_mp)
            and all(v == before_ap for v in cur_ap)
        ):
            raise ValueError(
                f"Preimage mismatch on OW ${area:02X} palette fields: BG={[hex(x) for x in cur_bg]} "
                f"MainPal={cur_mp} AreaPal={[hex(x) for x in cur_ap]}"
            )

        for p in bg_locs:
            data[p : p + 2] = GOTHIC_TARGET_BG.to_bytes(2, "little")
        for p in mp_locs:
            data[p] = GOTHIC_TARGET_MAIN_PAL
        for p in ap_locs:
            data[p] = GOTHIC_TARGET_AREA_PAL
        applied_areas.append(f"0x{area:02X}")

    if dir_meta is not None and applied_areas:
        capacity, tail_actor_bank, entries_map, revision = dir_meta
        dir_entries = [(eid, addr, rows) for eid, (addr, rows) in entries_map.items()]
        new_dir = lnl._encode_native_directory(
            bytes(data),
            dir_entries,
            tail_actor_bank=tail_actor_bank,
            capacity=capacity,
            revision=revision,
        )
        data[lnl.DIRECTORY_PC : lnl.DIRECTORY_PC + lnl.DIRECTORY_SIZE] = new_dir
        lnl.read_native_directory(bytes(data), experimental_page_tile16=True)

    status = "applied" if applied_areas else "already_applied"
    return {
        "status": status,
        "applied": applied_areas,
        "already_applied": already_areas,
        "custom_bg": f"0x{GOTHIC_TARGET_BG:04X}",
        "main_pal": GOTHIC_TARGET_MAIN_PAL,
        "area_pal": f"0x{GOTHIC_TARGET_AREA_PAL:02X}",
    }


def audit_compiled_sheets(rom: bytes) -> dict[str, Any]:
    """Verify every non-empty compressed sheet $00..$FE decodes to 1536/2048 B and none sit in Bank $63."""
    errors: list[str] = []
    compressed_ok = 0
    empty = 0
    raw_count = 0
    for g in range(0xFF):
        ptr = sheet_table.ptr(rom, g)
        if (ptr & 0xFFFF) < 0x8000 or ((ptr >> 16) & 0x7F) >= 0x7E:
            errors.append(f"sheet 0x{g:02X}: unmapped pointer ${ptr:06X}")
            continue
        start_pc = sheet_table.pc(ptr)
        if 0x318000 <= start_pc < 0x320000:
            errors.append(f"sheet 0x{g:02X}: pointer ${ptr:06X} (PC 0x{start_pc:06X}) sits in Bank $63")
            continue
        if 0x73 <= g <= 0x7E:
            if start_pc + 0x600 > len(rom):
                errors.append(f"sheet 0x{g:02X}: raw sheet truncated at PC 0x{start_pc:06X}")
            else:
                raw_count += 1
            continue
        try:
            dec, clen = sheet_table.decomp(rom, ptr)
        except Exception as exc:
            errors.append(f"sheet 0x{g:02X}: LZ2 error at ${ptr:06X}: {exc}")
            continue
        if clen == 1 and len(dec) == 0:
            empty += 1
            continue
        if len(dec) not in (0x600, 0x800):
            errors.append(f"sheet 0x{g:02X}: decoded length {len(dec)} != 1536/2048 at ${ptr:06X}")
            continue
        compressed_ok += 1
    if errors:
        raise ValueError("Compiled sheet audit failed:\n  " + "\n  ".join(errors))
    return {"compressed_ok": compressed_ok, "raw": raw_count, "empty": empty}


def apply_byte_hunks(data: bytearray, *, require_base_sha256: bool = True) -> dict[str, Any]:
    in_sha = hashlib.sha256(data).hexdigest()
    applied: list[str] = []
    already: list[str] = []
    for h in BYTE_HUNKS:
        cur = bytes(data[h.offset:h.offset + len(h.before)])
        if cur == h.before:
            data[h.offset:h.offset + len(h.after)] = h.after
            applied.append(h.name)
        elif cur == h.after:
            already.append(h.name)
        else:
            raise ValueError(f"Preimage mismatch for {h.name} @ 0x{h.offset:06X}: got {cur.hex(' ')}")
    if require_base_sha256 and applied and not already and in_sha not in ACCEPTED_BASE_SHA256S:
        # Also allow input matching post-z3ed if already partially applied; fail on unknown bases.
        raise ValueError(f"Base ROM SHA-256 mismatch: got {in_sha}, expected one of {sorted(ACCEPTED_BASE_SHA256S)}")
    return {"input_sha256": in_sha, "applied": applied, "already_applied": already}


def run_z3ed_removals(rom_path: Path, ops: list[dict[str, Any]]) -> None:
    if not ops:
        return
    z3ed = find_z3ed()
    # Execute descending index per (screen, phase) so indices stay valid.
    ordered = sorted(ops, key=lambda o: (o["screen"], o["phase"], -o["index"]))
    for op in ordered:
        cmd = [
            z3ed, "overworld-remove-sprite", f"--rom={rom_path}",
            f"--screen=0x{op['screen']:02X}", f"--phase={op['phase']}",
            f"--index={op['index']}", f"--expect-id=0x{op['sid']:02X}",
            "--write", "--format=json",
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if res.returncode != 0:
            raise RuntimeError(f"z3ed {op} failed (rc={res.returncode}): {res.stderr or res.stdout}")
    for bak in rom_path.parent.glob(f"{rom_path.name}*.bak"):
        bak.unlink(missing_ok=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Apply b68.1 OW study ROM fixes to a private ROM copy.")
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT, help="Source ROM path (read-only)")
    parser.add_argument("--output", type=Path, default=None, help="Output ROM path (never a protected target)")
    parser.add_argument("--dry-run", action="store_true", help="Verify preimages and report planned edits only")
    parser.add_argument("--allow-any-sha", action="store_true", help="Skip base SHA-256 check for synthetic test ROMs")
    args = parser.parse_args(argv)

    src = args.input.expanduser().resolve()
    if not src.is_file():
        print(f"error: source ROM not found: {src}", file=sys.stderr)
        return 1

    out_path: Path | None = None
    if args.output is not None and not args.dry_run:
        try:
            out_path = validate_safe_output(args.output)
        except ValueError as err:
            print(f"error: {err}", file=sys.stderr)
            return 3

    buf = bytearray(src.read_bytes())
    in_sha = hashlib.sha256(buf).hexdigest()
    try:
        byte_summary = apply_byte_hunks(buf, require_base_sha256=False)
        sheet_summary = relocate_graveyard_sheets_to_bank5d(buf, require_exact_src=not args.allow_any_sha)
        pal_summary = unify_graveyard_gothic_palettes(buf, require_native_dir=not args.allow_any_sha)
        ops, sprite_notes = plan_sprite_removals(bytes(buf))
        any_applied = bool(
            byte_summary["applied"]
            or sheet_summary["status"] == "applied"
            or pal_summary["status"] == "applied"
            or ops
        )
        if not args.allow_any_sha and any_applied and in_sha not in ACCEPTED_BASE_SHA256S:
            raise ValueError(f"Base ROM SHA-256 mismatch: got {in_sha}, expected one of {sorted(ACCEPTED_BASE_SHA256S)}")
    except ValueError as err:
        print(f"error: {err}", file=sys.stderr)
        return 2

    if args.dry_run or out_path is None:
        print(
            f"[dry-run] input={byte_summary['input_sha256']} "
            f"bytes_applied={byte_summary['applied']} bytes_already={byte_summary['already_applied']} "
            f"sheets={sheet_summary['status']} gothic_pal={pal_summary['status']}({pal_summary['applied'] or pal_summary['already_applied']}) "
            f"sprites={sprite_notes} ops={len(ops)}"
        )
        return 0

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(bytes(buf))
    run_z3ed_removals(out_path, ops)
    final = out_path.read_bytes()
    if final[lnl.DIRECTORY_PC:lnl.DIRECTORY_PC + 8] == lnl.MAGIC:
        lnl.read_native_directory(final, experimental_page_tile16=True)
    out_sha = hashlib.sha256(final).hexdigest()
    print(
        f"[wrote] {out_path} ({len(final)} B) sha256={out_sha} "
        f"sheets={sheet_summary['status']} gothic_pal={pal_summary['status']} sprites={sprite_notes}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

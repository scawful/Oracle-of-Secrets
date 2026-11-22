#!/usr/bin/env python3
"""Stage graphics sheet reclaim proposals onto a disposable ROM copy.

Reads `--rom` strictly read-only in default `--dry-run` mode and refuses to write
inside live `.yazeproj` bundles, shared `Roms/`, `DevBuilds/`, or the main checkout.

Operations:
  1. Reclaim `$D6` (default on): verifies `$D4` and `$D6` both decode to 1536
     zero bytes and repoints every spriteset entry (`PC 0x005B57`, `$00..$8F`)
     from `$63` (`$D6 - $73`) to `$61` (`$D4 - $73`).
  2. Optional `--fold-f6`: verifies `OW $22` custom tile GFX slot 4 (`PC 0x140594`)
     holds `$F6`, verifies sheet `$64`'s slots `(4, 7, 16)` are blank, folds the
     3 `Data/graphics/pit22/gF6.txt` tiles in-place into sheet `$64` (only if
     compressed stream fits within `$64`'s existing allocation; fails closed if
     larger), updates `PC 0x140594` -> `$64`, and clears `OOSG` v1 LW slot `$F6`
     if an `OOSG` header is present.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "Scripts" / "Generate"))
import lz2  # noqa: E402
import sheet_codec  # noqa: E402
from sheet_table import decomp, pc, ptr, TBL_BANK, TBL_HIGH, TBL_LOW  # noqa: E402

MAIN_CHECKOUT_ROOT = Path("/Users/scawful/src/hobby/oracle-of-secrets").resolve()
SPRITESET_TABLE_PC = 0x005B57
SPRITESET_COUNT = 0x90
SPRITESET_SHEET_D4 = 0x61  # 0xD4 - 0x73
SPRITESET_SHEET_D6 = 0x63  # 0xD6 - 0x73

OW_CUSTOM_TILE_GFX_ARRAY_PC = 0x140480
OW22_AREA = 0x22
OW22_SLOT4_PC = OW_CUSTOM_TILE_GFX_ARRAY_PC + OW22_AREA * 8 + 4
OOSG_HEADER_PC = 0x07FED0
F6_TILE_INDICES = (4, 7, 16)


class StagingSafetyError(PermissionError):
    """Raised when a target path touches protected ROMs or projects."""


class StagingInvariantError(ValueError):
    """Raised when ROM invariants or compression-fit checks fail."""


@dataclass
class ReclaimReport:
    source_path: str
    source_sha256: str
    target_path: str | None
    target_sha256: str | None
    applied: bool
    repointed_spritesets: list[tuple[int, int]]
    fold_f6_requested: bool
    fold_f6_applied: bool
    sheet64_old_bytes: int | None
    sheet64_new_bytes: int | None


def check_protected_write_path(target: Path) -> None:
    """Refuse writes to live .yazeproj bundles, shared Roms/, DevBuilds/, or main checkout."""
    resolved = target.expanduser().resolve()
    parts_lower = [part.lower() for part in resolved.parts]
    if any(part.endswith(".yazeproj") for part in parts_lower):
        raise StagingSafetyError(f"Refusing write inside protected .yazeproj path: {resolved}")
    if "roms" in parts_lower or "devbuilds" in parts_lower:
        raise StagingSafetyError(f"Refusing write inside protected Roms/ or DevBuilds/ path: {resolved}")
    try:
        resolved.relative_to(MAIN_CHECKOUT_ROOT)
    except ValueError:
        pass
    else:
        raise StagingSafetyError(f"Refusing write inside main checkout: {resolved}")


def _diff_8x8_tiles(base_grid: list[list[int]], pat_grid: list[list[int]]) -> list[int]:
    diffs: list[int] = []
    for ty in range(4):
        for tx in range(16):
            t_base = [base_grid[ty * 8 + r][tx * 8:(tx + 1) * 8] for r in range(8)]
            t_pat = [pat_grid[ty * 8 + r][tx * 8:(tx + 1) * 8] for r in range(8)]
            if t_base != t_pat:
                diffs.append(ty * 16 + tx)
    return diffs


def _tile_is_blank(grid: list[list[int]], tile_idx: int) -> bool:
    ty, tx = divmod(tile_idx, 16)
    return all(grid[ty * 8 + r][tx * 8 + c] == 0 for r in range(8) for c in range(8))


def _find_bank23_free_span(rom_bytes: bytes, size: int) -> int:
    """Find an unused contiguous `size`-byte PC range inside manifest Bank $23 allocation regions."""
    occupied: list[tuple[int, int]] = []
    # Collect all live sheet streams across vanilla Bank $00 and Bank $23 ($00..$FE)
    for tbl_bank, tbl_hi, tbl_lo, count in (
        (0x004F80, 0x00505F, 0x00513E, 0xDF),
        (pc(TBL_BANK), pc(TBL_HIGH), pc(TBL_LOW), 0xFF),
    ):
        for sid in range(count):
            snes = (rom_bytes[tbl_bank + sid] << 16) | (rom_bytes[tbl_hi + sid] << 8) | rom_bytes[tbl_lo + sid]
            if snes in (0x000000, 0xFFFFFF) or (snes & 0xFFFF) < 0x8000 or ((snes >> 16) & 0x7F) >= 0x7E:
                continue
            start_pc = pc(snes)
            if 115 <= sid <= 126:
                end_pc = start_pc + 0x600
            else:
                try:
                    _, used = decomp(rom_bytes, snes)
                    end_pc = start_pc + used
                except Exception:
                    continue
            occupied.append((start_pc, end_pc))
    # Scan backwards/forwards inside [$23:8000,$23:C000) and [$23:D000,$23:FC00)
    # where ROM bytes are 0x00/0xFF and disjoint from all occupied streams.
    for reg_start, reg_end in ((0x118000, 0x11C000), (0x11D000, 0x11FC00)):
        cursor = reg_start
        while cursor + size <= reg_end:
            conflict = next((e for s, e in occupied if cursor < e and s < cursor + size), None)
            if conflict is not None:
                cursor = conflict
                continue
            window = rom_bytes[cursor:cursor + size]
            if set(window) <= {0x00} or set(window) <= {0xFF}:
                return cursor
            cursor += 1
    raise StagingInvariantError(f"No {size}-byte free span inside Bank $23 allocation regions")


def _write_sheet_ptr(rom_bytes: bytearray, sid: int, target_pc: int, *, fastrom: bool = True) -> None:
    bank = ((target_pc >> 15) & 0x7F) | (0x80 if fastrom else 0x00)
    addr = 0x8000 | (target_pc & 0x7FFF)
    hi = (addr >> 8) & 0xFF
    lo = addr & 0xFF
    if sid < 0xDF:
        rom_bytes[0x004F80 + sid] = bank
        rom_bytes[0x00505F + sid] = hi
        rom_bytes[0x00513E + sid] = lo
    if len(rom_bytes) >= 0x120000 and any(rom_bytes[pc(TBL_BANK):pc(TBL_BANK) + 0xDF]):
        rom_bytes[pc(TBL_BANK) + sid] = bank
        rom_bytes[pc(TBL_HIGH) + sid] = hi
        rom_bytes[pc(TBL_LOW) + sid] = lo


def apply_reclaim(
    rom_bytes: bytearray,
    *,
    fold_f6: bool = False,
    gf6_path: Path = REPO_ROOT / "Data" / "graphics" / "pit22" / "gF6.txt",
) -> tuple[list[tuple[int, int]], bool, int | None, int | None]:
    """Reclaim $D6 spriteset refs (-> $D4) and optionally fold OW $22 $F6 into $64."""
    if len(rom_bytes) < 0x150000:
        raise StagingInvariantError(f"ROM too small ({len(rom_bytes)} bytes)")
    d4_raw, _ = decomp(rom_bytes, ptr(rom_bytes, 0xD4))
    d6_raw, _ = decomp(rom_bytes, ptr(rom_bytes, 0xD6))
    if d4_raw != bytes(0x600) or d6_raw != bytes(0x600):
        raise StagingInvariantError("Sheets $D4 and $D6 must both decode to 1536 zero bytes before $D6 reclaim")

    repointed: list[tuple[int, int]] = []
    for ss in range(SPRITESET_COUNT):
        for slot in range(4):
            off = SPRITESET_TABLE_PC + ss * 4 + slot
            if rom_bytes[off] == SPRITESET_SHEET_D6:
                rom_bytes[off] = SPRITESET_SHEET_D4
                repointed.append((ss, slot))

    remaining = [
        (ss, slot)
        for ss in range(SPRITESET_COUNT)
        for slot in range(4)
        if rom_bytes[SPRITESET_TABLE_PC + ss * 4 + slot] == SPRITESET_SHEET_D6
    ]
    if remaining:
        raise StagingInvariantError(f"Unexpected $D6 spriteset references left: {remaining}")

    fold_applied = False
    old_len: int | None = None
    new_len: int | None = None
    if fold_f6:
        if rom_bytes[OW22_SLOT4_PC] != 0xF6:
            raise StagingInvariantError(
                f"Expected OW $22 slot 4 (0x{OW22_SLOT4_PC:06X}) == 0xF6, got 0x{rom_bytes[OW22_SLOT4_PC]:02X}"
            )
        s64_ptr = ptr(rom_bytes, 0x64)
        s64_pc = pc(s64_ptr)
        s64_raw, old_len = decomp(rom_bytes, s64_ptr)
        s64_grid = sheet_codec.sheet_to_grid(s64_raw)
        gf6_grid = sheet_codec.text_to_grid(gf6_path.read_text(encoding="utf-8"))
        diffs = _diff_8x8_tiles(s64_grid, gf6_grid)
        if tuple(diffs) != F6_TILE_INDICES:
            raise StagingInvariantError(f"Expected $64 vs gF6 tile diffs {F6_TILE_INDICES}, got {tuple(diffs)}")
        for tidx in F6_TILE_INDICES:
            if not _tile_is_blank(s64_grid, tidx):
                raise StagingInvariantError(f"Sheet $64 tile {tidx} is not blank; refusing overwrite")
        gf6_raw = sheet_codec.grid_to_sheet(gf6_grid)
        encoded = lz2.compress(gf6_raw)
        new_len = len(encoded)
        if new_len <= old_len:
            target_pc = s64_pc
        else:
            target_pc = _find_bank23_free_span(rom_bytes, new_len)
            _write_sheet_ptr(rom_bytes, 0x64, target_pc, fastrom=bool(s64_ptr & 0x800000))
        rom_bytes[target_pc:target_pc + new_len] = encoded
        rom_bytes[OW22_SLOT4_PC] = 0x64
        # Clear LW (world 0) $F6 row if an OOSG v1 header is present.
        if rom_bytes[OOSG_HEADER_PC:OOSG_HEADER_PC + 4] == b"OOSG":
            tables_snes = int.from_bytes(rom_bytes[OOSG_HEADER_PC + 12:OOSG_HEADER_PC + 16], "little")
            plane_stride = int.from_bytes(rom_bytes[OOSG_HEADER_PC + 10:OOSG_HEADER_PC + 12], "little")
            tables_pc = pc(tables_snes)
            f6_slot = 0xF6 - 0xDF
            for p_idx in range(3):
                rom_bytes[tables_pc + p_idx * plane_stride + f6_slot] = 0x00
        fold_applied = True

    return repointed, fold_applied, old_len, new_len


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--rom", type=Path, required=True, help="Source ROM (read-only unless --apply)")
    ap.add_argument("--output", type=Path, help="Disposable destination ROM path to write")
    ap.add_argument("--apply", action="store_true", help="Write changes (default: --dry-run)")
    ap.add_argument("--fold-f6", action="store_true", help="Also fold OW $22's 3 $F6 tiles into $64")
    args = ap.parse_args(argv)

    src_bytes = args.rom.read_bytes()
    src_sha = hashlib.sha256(src_bytes).hexdigest()
    work = bytearray(src_bytes)
    repointed, fold_applied, old_len, new_len = apply_reclaim(work, fold_f6=args.fold_f6)

    out_path: Path | None = None
    out_sha: str | None = None
    if args.apply or args.output is not None:
        target = args.output if args.output is not None else args.rom
        check_protected_write_path(target)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(work)
        out_path = target
        out_sha = hashlib.sha256(work).hexdigest()

    report = ReclaimReport(
        source_path=str(args.rom),
        source_sha256=src_sha,
        target_path=str(out_path) if out_path else None,
        target_sha256=out_sha,
        applied=out_path is not None,
        repointed_spritesets=repointed,
        fold_f6_requested=args.fold_f6,
        fold_f6_applied=fold_applied,
        sheet64_old_bytes=old_len,
        sheet64_new_bytes=new_len,
    )
    print(json.dumps({
        "source_path": report.source_path,
        "source_sha256": report.source_sha256,
        "target_path": report.target_path,
        "target_sha256": report.target_sha256,
        "applied": report.applied,
        "repointed_spritesets_count": len(report.repointed_spritesets),
        "repointed_spritesets": report.repointed_spritesets,
        "fold_f6_requested": report.fold_f6_requested,
        "fold_f6_applied": report.fold_f6_applied,
        "sheet64_old_bytes": report.sheet64_old_bytes,
        "sheet64_new_bytes": report.sheet64_new_bytes,
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

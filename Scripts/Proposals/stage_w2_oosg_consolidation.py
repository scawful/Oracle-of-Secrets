#!/usr/bin/env python3
"""Idempotent staging + 192-map 0-pixel-diff verifier for World-2 OOSG consolidation.

Consolidates World-2 Sky Overworld sheets without touching World-2 $EE (reserved
for Sky Synthesis Candidate 2 / Review #228):
  - Map $94 slot 3: $ED -> $DF (map $94 s3 had 0 refs to $ED)
  - Map $87 slot 1: $F2 -> $F5 (merged $F2's 4 unique locals $00/$07/$1A/$36 into gF5.txt)

Updates BOTH:
  - Legacy ZS OWGFXGroupTable (PC 0x140480 + area * 8 + slot)
  - OOSOW192 native directory `gfx` table (PC resolved from directory entry,
    resealing the directory CRC cleanly via `lyra_native_loaders`)

Supports dry-run by default (no writes unless `--out` is passed), strict
protected-path guards, idempotency, `z3ed overworld-validate --include-tail --check-tile16`,
and full 192-map Tile16/3BPP Tile8 pixel-parity comparison against a baseline ROM.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
LIVE_YAZEPROJ = Path("/Users/scawful/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj")

sys.path.insert(0, str(REPO_ROOT / "Scripts" / "Build"))
sys.path.insert(0, str(REPO_ROOT / "Scripts" / "Generate"))
import check_tile16_pins as ctp  # noqa: E402
import lz2  # noqa: E402
import lyra_native_loaders as lnl  # noqa: E402

PC_ZS_TILE_GFX_ARR = 0x140480
MAP_COUNT = 0xC0  # 192 maps ($00..$BF)

VANILLA_BANK_PC = 0x004F80   # $00:CF80
VANILLA_HIGH_PC = 0x00505F   # $00:D05F
VANILLA_LOW_PC = 0x00513E    # $00:D13E

EXPANDED_BANK_PC = 0x11FD00  # $23:FD00
EXPANDED_HIGH_PC = 0x11FE00  # $23:FE00
EXPANDED_LOW_PC = 0x11FF00   # $23:FF00

OOSG_WINDOW_BANK_PC = 0x2EFC00  # $5D:FC00 (4 worlds * 32 entries)
OOSG_WINDOW_HIGH_PC = 0x2EFC80  # $5D:FC80
OOSG_WINDOW_LOW_PC = 0x2EFD00   # $5D:FD00

# (area_id, slot_index, before_sheet, after_sheet, label)
CONSOLIDATION_PATCHES: tuple[tuple[int, int, int, int, str], ...] = (
    (0x94, 3, 0xED, 0xDF, "Map $94 Slot 3 ($ED -> $DF; $94 had 0 refs to $ED)"),
    (0x87, 1, 0xF2, 0xF5, "Map $87 Slot 1 ($F2 -> $F5; merged unique tiles $00/$07/$1A/$36)"),
)


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def validate_safe_output(out_path: Path, rom_path: Path) -> Path:
    resolved = out_path.resolve()
    rom_resolved = rom_path.resolve()
    if resolved == rom_resolved:
        raise SystemExit(f"ERROR: refusing in-place write onto --rom: {resolved}")
    forbidden_roots = (
        LIVE_YAZEPROJ.resolve(),
        (REPO_ROOT / "Roms").resolve(),
        (REPO_ROOT / "DevBuilds").resolve(),
        (Path.home() / ".yaze").resolve(),
        Path("/Applications").resolve(),
    )
    for root in forbidden_roots:
        if resolved == root or root in resolved.parents:
            raise SystemExit(f"ERROR: refusing to write into protected path {root}: {resolved}")
    try:
        resolved.relative_to(REPO_ROOT.resolve())
        raise SystemExit(f"ERROR: refusing to write generated ROM inside repo checkout: {resolved}")
    except ValueError:
        pass
    return resolved


def find_z3ed(explicit: str | None = None) -> str:
    if explicit:
        return explicit
    found = shutil.which("z3ed")
    if not found:
        raise FileNotFoundError("z3ed binary not found on PATH")
    return found


def _read_dir_if_present(raw: bytes) -> tuple[int, int, list[tuple[int, int, int]], dict[str, int]] | None:
    if raw[lnl.DIRECTORY_PC : lnl.DIRECTORY_PC + 8] != lnl.MAGIC:
        return None
    revision = struct.unpack_from("<H", raw, lnl.DIRECTORY_PC + 8)[0]
    capacity, tail_actor_bank, entries_map = lnl.read_native_directory(
        raw, experimental_page_tile16=(revision == 5)
    )
    dir_entries = [(eid, addr, sz) for eid, (addr, sz) in sorted(entries_map.items())]
    nt = ctp.table_family_addresses(entries_map)
    return revision, capacity, dir_entries, nt, tail_actor_bank


def _world_for_area(area_id: int) -> int:
    if area_id < 0x40:
        return 0
    if area_id < 0x80:
        return 1
    return 2


def _resolve_sheet_snes_addr(raw: bytes, world: int, sheet_id: int) -> int:
    if sheet_id == 0xFF:
        return 0
    if sheet_id >= 0xDF:
        idx = world * 0x20 + (sheet_id - 0xDF)
        wb = raw[OOSG_WINDOW_BANK_PC + idx]
        if wb not in (0x00, 0xFF):
            wh = raw[OOSG_WINDOW_HIGH_PC + idx]
            wl = raw[OOSG_WINDOW_LOW_PC + idx]
            return (wb << 16) | (wh << 8) | wl
    # Expanded Bank $23 table if assembled ($23:FC00 marker present), else vanilla $00:CF80
    if raw[0x11FC00] != 0x00 and raw[EXPANDED_BANK_PC + sheet_id] not in (0x00, 0xFF):
        b = raw[EXPANDED_BANK_PC + sheet_id]
        h = raw[EXPANDED_HIGH_PC + sheet_id]
        l = raw[EXPANDED_LOW_PC + sheet_id]
        return (b << 16) | (h << 8) | l
    if sheet_id < 0xDF:
        b = raw[VANILLA_BANK_PC + sheet_id]
        h = raw[VANILLA_HIGH_PC + sheet_id]
        l = raw[VANILLA_LOW_PC + sheet_id]
        return (b << 16) | (h << 8) | l
    return 0


def _decode_3bpp_sheet_tiles(raw: bytes, world: int, sheet_id: int, cache: dict[tuple[int, int], list[bytes]]) -> list[bytes]:
    key = (world, sheet_id)
    if key in cache:
        return cache[key]
    if sheet_id == 0xFF:
        tiles = [bytes(24)] * 64
        cache[key] = tiles
        return tiles
    addr = _resolve_sheet_snes_addr(raw, world, sheet_id)
    if addr == 0 or (addr & 0x8000) == 0:
        tiles = [bytes(24)] * 64
        cache[key] = tiles
        return tiles
    pc = lnl.pc(addr)
    # 3BPP uncompressed sheet is 1536 bytes (64 tiles * 24 bytes); LZ2 stream terminates at 0xFF.
    try:
        dec, _ = lz2.decompress(raw[pc : pc + 4096], max_output=2048)
    except ValueError:
        dec = raw[pc : pc + 1536]
    padded = dec.ljust(1536, b"\x00")[:1536]
    tiles = [padded[i * 24 : (i + 1) * 24] for i in range(64)]
    cache[key] = tiles
    return tiles


def verify_192_map_pixel_parity(
    before_rom: bytes,
    after_rom: bytes,
    *,
    before_sheet_overrides: dict[tuple[int, int], list[bytes]] | None = None,
) -> dict[str, Any]:
    """Prove 0 pixel diffs across all 192 OW maps ($00..$BF) and all 4 Tile16 quadrants."""
    before_nt = ctp.table_family_addresses(
        lnl.read_native_directory(before_rom, experimental_page_tile16=True)[2]
    )
    after_nt = ctp.table_family_addresses(
        lnl.read_native_directory(after_rom, experimental_page_tile16=True)[2]
    )
    b_map32 = ctp.decode_map32_table(before_rom)
    a_map32 = ctp.decode_map32_table(after_rom)
    b_t16_pc = ctp.tile16_table_pc(before_rom)
    a_t16_pc = ctp.tile16_table_pc(after_rom)

    b_cache: dict[tuple[int, int], list[bytes]] = dict(before_sheet_overrides or {})
    a_cache: dict[tuple[int, int], list[bytes]] = {}

    checked_maps = 0
    checked_quads = 0
    mismatches: list[dict[str, Any]] = []
    for mid in range(MAP_COUNT):
        world = _world_for_area(mid)
        bgfx = list(before_rom[before_nt["gfx"] + mid * 8 : before_nt["gfx"] + mid * 8 + 8])
        agfx = list(after_rom[after_nt["gfx"] + mid * 8 : after_nt["gfx"] + mid * 8 + 8])
        bgrid = ctp.decode_map16_grid(before_rom, mid, b_map32, before_nt)
        agrid = ctp.decode_map16_grid(after_rom, mid, a_map32, after_nt)
        checked_maps += 1
        for y in range(32):
            for x in range(32):
                btid = bgrid[y][x]
                atid = agrid[y][x]
                bquads = struct.unpack_from("<4H", before_rom, b_t16_pc + btid * 8)
                aquads = struct.unpack_from("<4H", after_rom, a_t16_pc + atid * 8)
                for q in range(4):
                    checked_quads += 1
                    bw, aw = bquads[q], aquads[q]
                    if (bw & 0xFC00) != (aw & 0xFC00):
                        if len(mismatches) < 16:
                            mismatches.append(dict(map=f"0x{mid:02X}", x=x, y=y, q=q, reason="attr_mismatch"))
                        continue
                    bc, ac = bw & 0x03FF, aw & 0x03FF
                    bslot, blocal = divmod(bc, 64)
                    aslot, alocal = divmod(ac, 64)
                    if bslot >= 8 or aslot >= 8:
                        if bc != ac and len(mismatches) < 16:
                            mismatches.append(dict(map=f"0x{mid:02X}", x=x, y=y, q=q, reason="ext_char_mismatch"))
                        continue
                    btiles = _decode_3bpp_sheet_tiles(before_rom, world, bgfx[bslot], b_cache)
                    atiles = _decode_3bpp_sheet_tiles(after_rom, world, agfx[aslot], a_cache)
                    if btiles[blocal] != atiles[alocal]:
                        if len(mismatches) < 16:
                            mismatches.append(dict(
                                map=f"0x{mid:02X}", x=x, y=y, q=q,
                                before_sheet=f"0x{bgfx[bslot]:02X}:0x{blocal:02X}",
                                after_sheet=f"0x{agfx[aslot]:02X}:0x{alocal:02X}",
                            ))

    return dict(
        maps_checked=checked_maps,
        quadrants_checked=checked_quads,
        pixel_diffs=len(mismatches),
        sample_mismatches=mismatches,
    )


def run_z3ed_validate(rom_path: Path, z3ed_bin: str) -> dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix="oos-w2-validate-") as td:
        proj = Path(td) / "validate.yaze"
        proj.write_text(
            f"[project]\nname=w2_validate\nrom_filename={rom_path.resolve()}\n"
            "[rom_addresses]\n"
            "overworld_main_palette_extension_pc=0x22F400\n"
            "overworld_main_palette_extension_count=16\n"
            "overworld_main_palette_extension_abi=1\n"
            "overworld_aux_palette_extension_pc=0x22F900\n"
            "overworld_aux_palette_extension_count=32\n"
            "overworld_aux_palette_extension_abi=1\n"
            "overworld_anim_palette_extension_pc=0x22FE40\n"
            "overworld_anim_palette_extension_count=16\n"
            "overworld_anim_palette_extension_abi=1\n",
            encoding="utf-8",
        )
        proc = subprocess.run(
            [
                z3ed_bin,
                "overworld-validate",
                "--rom",
                str(rom_path.resolve()),
                "--project-context",
                str(proj),
                "--include-tail",
                "--check-tile16",
                "--format",
                "json",
            ],
            capture_output=True,
            text=True,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"z3ed overworld-validate failed:\n{proc.stdout}\n{proc.stderr}")
        pos = proc.stdout.find("{")
        if pos < 0:
            raise RuntimeError(f"z3ed overworld-validate did not emit JSON:\n{proc.stdout}")
        return json.loads(proc.stdout[pos:])


def stage_consolidation(
    rom_path: Path,
    *,
    out_path: Path | None = None,
    before_rom_path: Path | None = None,
    run_validate: bool = False,
    z3ed_bin: str | None = None,
) -> dict[str, Any]:
    apply_now = out_path is not None
    safe_out = validate_safe_output(out_path, rom_path) if out_path is not None else None
    raw = rom_path.read_bytes()
    if len(raw) < 0x200000 or len(raw) % 0x8000 != 0:
        raise ValueError(f"Expected unheadered LoROM >= 2 MiB; got {len(raw)} B")

    buf = bytearray(raw)
    dir_info = _read_dir_if_present(raw)
    actions: list[dict[str, Any]] = []
    pending = 0

    for area_id, slot, before_sheet, after_sheet, label in CONSOLIDATION_PATCHES:
        targets = [("legacy_zs_gfx", PC_ZS_TILE_GFX_ARR + area_id * 8 + slot)]
        if dir_info is not None and "gfx" in dir_info[3]:
            targets.append(("oosow192_native_gfx", dir_info[3]["gfx"] + area_id * 8 + slot))

        for tbl_name, pc in targets:
            cur = raw[pc]
            if cur == after_sheet:
                status = "already_applied"
            elif cur == before_sheet:
                status = "pending" if not apply_now else "applied"
                pending += 1
                if apply_now:
                    buf[pc] = after_sheet
            else:
                raise RuntimeError(
                    f"{tbl_name}[0x{area_id:02X}][{slot}] ({label}) unexpected value "
                    f"0x{cur:02X}, expected 0x{before_sheet:02X} or 0x{after_sheet:02X}"
                )
            actions.append(dict(
                table=tbl_name,
                area=f"0x{area_id:02X}",
                slot=slot,
                pc=f"0x{pc:06X}",
                before=f"0x{before_sheet:02X}",
                after=f"0x{after_sheet:02X}",
                status=status,
            ))

    if apply_now and dir_info is not None:
        revision, capacity, dir_entries, _, tail_actor_bank = dir_info
        new_dir = lnl._encode_native_directory(
            bytes(buf),
            dir_entries,
            tail_actor_bank=tail_actor_bank,
            capacity=capacity,
            revision=revision,
        )
        buf[lnl.DIRECTORY_PC : lnl.DIRECTORY_PC + lnl.DIRECTORY_SIZE] = new_dir
        lnl.read_native_directory(bytes(buf), experimental_page_tile16=(revision == 5))

    result: dict[str, Any] = dict(
        tool="stage_w2_oosg_consolidation",
        rom=str(rom_path),
        before_sha256=_sha256(raw),
        mode="apply" if apply_now else "dry-run",
        pending_writes=pending,
        w2_ee_untouched=True,
        actions=actions,
    )

    if apply_now:
        assert safe_out is not None
        safe_out.parent.mkdir(parents=True, exist_ok=True)
        safe_out.write_bytes(bytes(buf))
        result["out"] = str(safe_out)
        result["after_sha256"] = _sha256(bytes(buf))

    target_bytes = bytes(buf) if apply_now else bytes(buf)
    if before_rom_path is not None:
        result["parity"] = verify_192_map_pixel_parity(before_rom_path.read_bytes(), target_bytes)
        if result["parity"]["pixel_diffs"] != 0:
            raise RuntimeError(f"192-map pixel parity failed: {result['parity']}")

    if run_validate:
        target_for_z3ed = safe_out if safe_out is not None else rom_path
        z3 = find_z3ed(z3ed_bin)
        result["z3ed_validate"] = run_z3ed_validate(target_for_z3ed, z3)

    return result


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--rom", required=True, type=Path, help="Input unheadered LoROM path (read-only)")
    ap.add_argument("--out", type=Path, default=None, help="Output scratch ROM path (omit for dry-run)")
    ap.add_argument("--before-rom", type=Path, default=None, help="Baseline ROM to prove 0 pixel diffs across 192 maps")
    ap.add_argument("--validate", action="store_true", help="Run z3ed overworld-validate --include-tail --check-tile16")
    ap.add_argument("--z3ed", default=None, help="Explicit path to z3ed binary")
    args = ap.parse_args(argv)
    report = stage_consolidation(
        args.rom,
        out_path=args.out,
        before_rom_path=args.before_rom,
        run_validate=args.validate,
        z3ed_bin=args.z3ed,
    )
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

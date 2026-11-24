#!/usr/bin/env python3
"""CI guardrail verifying every pair in SpecialOverworld_ShouldMosaic.ViewportSafePairs.

Parses `.ViewportSafePairs:` directly from `Overworld/special_overworld_transitions.asm`,
decodes the target ROM's overworld maps and true 3BPP GFX sheets (including OOSG expanded
sheets >= $DF), computes the exact SNES 256x224 (16x14 Tile16 + 1-tile scroll deadzone)
camera viewports across every walkable/swimmable border between each allowlisted parent
pair, and fails if any pair has:
  - malformed/unsorted/duplicate table entries or non-parent IDs,
  - no passable shared border,
  - explicit MosaicTable bit, Overlay mismatch, MainPalette/BG0 mismatch, or Animated mismatch,
  - >= 1 conflicting visible Tile16 pixel (GFX slots 0..6, Aux1, Aux2, or AnimPal).

Usage:
  python3 Scripts/Build/check_viewport_safe_mosaics.py --rom /path/to/rom.sfc
  python3 Scripts/Build/check_viewport_safe_mosaics.py --rom /path/to/rom.sfc --json
  python3 Scripts/Build/check_viewport_safe_mosaics.py --rom /path/to/rom.sfc --extra-pairs 00:11,12:1A
"""
from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_ASM = ROOT / "Overworld" / "special_overworld_transitions.asm"
DEFAULT_ROM = ROOT / "Roms" / "oos168.sfc"

sys.path.insert(0, str(ROOT / "Scripts" / "Tools"))
sys.path.insert(0, str(ROOT / "Scripts" / "Overworld"))
import check_ow_grammar as g  # noqa: E402
import scene_intent_common as sic  # noqa: E402


def parse_viewport_safe_pairs(asm_path: Path) -> list[tuple[int, int]]:
    """Extract sorted (min_parent, max_parent) byte pairs from `.ViewportSafePairs:`."""
    text = asm_path.read_text(encoding="utf-8")
    m = re.search(r"^\s*\.ViewportSafePairs:\s*$", text, re.MULTILINE)
    if not m:
        raise ValueError(f".ViewportSafePairs: label not found in {asm_path}")
    pairs: list[tuple[int, int]] = []
    terminated = False
    for raw_line in text[m.end():].splitlines():
        line = raw_line.split(";", 1)[0].strip()
        if not line:
            continue
        if line.startswith("}") or (line.endswith(":") and not line.startswith("db")):
            break
        if not line.lower().startswith("db"):
            raise ValueError(f"Unexpected directive inside .ViewportSafePairs: {raw_line!r}")
        nums = [int(tok.strip().lstrip("$"), 16) for tok in line[2:].split(",") if tok.strip()]
        if nums == [0xFF]:
            terminated = True
            break
        if len(nums) != 2:
            raise ValueError(f"Expected 2-byte pair in .ViewportSafePairs, got {raw_line!r}")
        pairs.append((nums[0], nums[1]))
    if not terminated:
        raise ValueError(".ViewportSafePairs missing $FF terminator")
    return pairs


def _world_defaults(rom: bytes, world_idx: int) -> list[int]:
    base = 0x140980 + world_idx * 8
    return list(rom[base : base + 8])


def _decode_sheets_with_oosg_3bpp(rom: bytes, sheet_ids: set[int]) -> dict[int, list[bytes]]:
    """Decode sheets, fixing OOSG expanded 3BPP sheets ($DF..$FE) that vanilla treats as 2BPP."""
    addrs_g, sheet_capacity = sic.global_sheet_table(rom)
    in_bounds = {sid for sid in sheet_ids if sid < sheet_capacity}
    sheets = sic.decode_sheet_chars(rom, in_bounds)
    tb_g, th_g, tl_g = (sic.snes_to_pc(a) for a in addrs_g)
    for sid in sorted(sheet_ids):
        if sid >= sheet_capacity:
            sheets[sid] = []
        elif sid >= 0xDF:
            snes_a = (rom[tb_g + sid] << 16) | (rom[th_g + sid] << 8) | rom[tl_g + sid]
            off = sic.snes_to_pc(snes_a)
            if 0 <= off < len(rom):
                raw_d, _ = sic.lz2_decompress(rom, off, big_endian=False, max_output=0x1000)
                sheets[sid] = sic.decode_chars(raw_d[:0x600], 3)
            else:
                sheets[sid] = []
    return sheets


def _parent_dims(ctx: g.GrammarContext, par: int) -> tuple[int, int]:
    _, sz = ctx.parent_and_size(par)
    if sz == 1:
        return (2, 2)
    if sz == 2:
        return (2, 1)
    if sz == 3:
        return (1, 2)
    return (1, 1)


def _check_crossing_edge(
    ctx: g.GrammarContext, grids: dict[int, list[list[int]]], a: int, b: int, axis: str
) -> tuple[list[int], list[int]]:
    ga, gb = grids[a], grids[b]
    dry: list[int] = []
    water: list[int] = []
    for i in range(32):
        if axis == "H":
            ca = ctx.tile16_quadrant_classes(a, ga[i][31])
            cb = ctx.tile16_quadrant_classes(b, gb[i][0])
            pairs = [(ca[1], cb[0]), (ca[3], cb[2])]
        else:
            ca = ctx.tile16_quadrant_classes(a, ga[31][i])
            cb = ctx.tile16_quadrant_classes(b, gb[0][i])
            pairs = [(ca[2], cb[0]), (ca[3], cb[1])]
        is_dry = False
        is_water = False
        for p1, p2 in pairs:
            if p1 != "solid" and p2 != "solid":
                if p1 == "deep_water" or p2 == "deep_water":
                    is_water = True
                else:
                    is_dry = True
        if is_dry:
            dry.append(i)
        elif is_water:
            water.append(i)
    return dry, water


def _viewport_cells_for_seam(
    ctx: g.GrammarContext,
    scr: int,
    axis: str,
    side: str,
    crossing_indices: list[int],
    deadzone_tiles: int = 1,
) -> set[tuple[int, int]]:
    par, _ = ctx.parent_and_size(scr)
    ws, hs = _parent_dims(ctx, par)
    pw, ph = ws * 32, hs * 32
    off_c = ((scr & 7) - (par & 7)) * 32
    off_r = ((scr >> 3) - (par >> 3)) * 32
    vis: set[tuple[int, int]] = set()
    for idx in crossing_indices:
        if axis == "H":
            x0, x1 = (off_c + 16, off_c + 31) if side == "A" else (off_c, off_c + 15)
            ly_px = (off_r + idx) * 16 + 8
            cam_y = max(0, min(ph * 16 - 224, ly_px - 112))
            y0 = max(0, (cam_y - deadzone_tiles * 16) // 16)
            y1 = min(ph - 1, (cam_y + 224 - 1 + deadzone_tiles * 16) // 16)
        else:
            y0, y1 = (off_r + 18, off_r + 31) if side == "A" else (off_r, off_r + 13)
            lx_px = (off_c + idx) * 16 + 8
            cam_x = max(0, min(pw * 16 - 256, lx_px - 128))
            x0 = max(0, (cam_x - deadzone_tiles * 16) // 16)
            x1 = min(pw - 1, (cam_x + 256 - 1 + deadzone_tiles * 16) // 16)
        for y in range(y0, y1 + 1):
            for x in range(x0, x1 + 1):
                vis.add((x, y))
    return vis


def verify_pairs(
    rom: bytes,
    pairs: list[tuple[int, int]],
    *,
    deadzone_tiles: int = 1,
    post_d4: bool = False,
) -> dict:
    """Verify every (pa, pb) pair against `rom` and return structured report."""
    ctx = g.GrammarContext(rom)
    errors: list[str] = []
    seen: set[tuple[int, int]] = set()

    for pa, pb in pairs:
        if not (0 <= pa < 0xC0 and 0 <= pb < 0xC0):
            errors.append(f"Out-of-range pair (${pa:02X}, ${pb:02X})")
            continue
        if pa >= pb:
            errors.append(f"Pair (${pa:02X}, ${pb:02X}) must be strictly sorted (min < max)")
        if (pa, pb) in seen:
            errors.append(f"Duplicate pair (${pa:02X}, ${pb:02X})")
        seen.add((pa, pb))
        if (pa >> 6) != (pb >> 6):
            errors.append(f"Cross-world pair (${pa:02X}, ${pb:02X}) cannot be viewport-safe")
        real_pa, _ = ctx.parent_and_size(pa)
        real_pb, _ = ctx.parent_and_size(pb)
        if real_pa != pa:
            errors.append(f"${pa:02X} is not a parent area (parent is ${real_pa:02X})")
        if real_pb != pb:
            errors.append(f"${pb:02X} is not a parent area (parent is ${real_pb:02X})")

    # Gather worlds referenced and preload screens/sheets
    worlds = sorted({pa >> 6 for pa, _ in pairs if pa < 0xC0})
    needed_sheets: set[int] = set()
    metas: dict[int, dict] = {}
    grids: dict[int, list[list[int]]] = {}
    for w in worlds:
        defs = _world_defaults(rom, w)
        needed_sheets.update(defs)
        for m in range(w * 0x40, (w + 1) * 0x40):
            grids[m] = ctx.screen_grid(m)
            par, _ = ctx.parent_and_size(m)
            if par not in metas:
                md = ctx.area_metadata(par)
                g8 = [defs[i] if v == 0xFF else v for i, v in enumerate(md["gfx8"])]
                needed_sheets.update(g8)
                an = md["anim_gfx"]
                if an in (0x00, 0xFF):
                    an = defs[7]
                needed_sheets.add(an)
                ps = md["pal_set"]
                a1 = rom[0x075504 + ps * 4]
                a2 = rom[0x075504 + ps * 4 + 1]
                anp = rom[0x075504 + ps * 4 + 2]
                bg0 = int.from_bytes(rom[0x140000 + par * 2 : 0x140000 + par * 2 + 2], "little")
                ov = md["overlay"]
                if post_d4 and par == 0x1E and ov == 0x009F:
                    ov = 0x00FF
                metas[par] = {
                    "par": par, "mp": md["main_pal"], "bg0": bg0, "pset": ps,
                    "a1": a1, "a2": a2, "anp": anp, "ov": ov, "mos": md["mosaic"],
                    "g8": g8, "anim": an,
                }

    _, sheet_capacity = sic.global_sheet_table(rom)
    sheets = _decode_sheets_with_oosg_3bpp(rom, needed_sheets)
    diff_cache: dict[tuple[int, int], set[int]] = {}

    def diff_t8(sa: int, sb: int) -> set[int]:
        if sa == sb:
            return set()
        key = (sa, sb)
        if key not in diff_cache:
            ca, cb = sheets.get(sa, []), sheets.get(sb, [])
            diff_cache[key] = {
                i
                for i in range(64)
                if i >= len(ca) or i >= len(cb) or ca[i] != cb[i]
            }
        return diff_cache[key]

    full_grids: dict[int, list[list[int]]] = {}

    def get_full_grid(par: int) -> list[list[int]]:
        if par not in full_grids:
            ws, hs = _parent_dims(ctx, par)
            fg = [[0] * (ws * 32) for _ in range(hs * 32)]
            for dr in range(hs):
                for dc in range(ws):
                    sc = par + dr * 8 + dc
                    gsc = grids[sc]
                    for y in range(32):
                        for x in range(32):
                            fg[dr * 32 + y][dc * 32 + x] = gsc[y][x]
            full_grids[par] = fg
        return full_grids[par]

    def audit_side(par: int, vis: set[tuple[int, int]], other: dict) -> dict:
        my = metas[par]
        fg = get_full_grid(par)
        diff_slots = {
            s: diff_t8(my["g8"][s], other["g8"][s])
            for s in range(7)
            if my["g8"][s] != other["g8"][s]
        }
        anim_diff = my["anim"] != other["anim"]
        a1_diff = my["a1"] != other["a1"]
        a2_diff = my["a2"] != other["a2"]
        anp_diff = my["anp"] != other["anp"]
        conflicts: set[tuple[int, int]] = set()
        reasons: Counter[str] = Counter()
        samples: list[dict] = []
        for x, y in sorted(vis):
            tid = fg[y][x]
            cell_reasons: set[str] = set()
            for w in ctx.tile16_words(par, tid):
                ch = w & 0x3FF
                slot, sub = ch // 64, ch % 64
                pr = (w >> 10) & 7
                hi = slot in sic.HIGH_PALETTE_SLOTS
                if slot in diff_slots and sub in diff_slots[slot]:
                    cell_reasons.add(f"GFX_s{slot}({my['g8'][slot]:02X}!={other['g8'][slot]:02X})")
                if slot == 7 and anim_diff:
                    cell_reasons.add(f"Anim({my['anim']:02X}!={other['anim']:02X})")
                if a1_diff and hi and pr in (2, 3, 4):
                    cell_reasons.add(f"Aux1({my['a1']:02X}!={other['a1']:02X})")
                if a2_diff and hi and pr in (5, 6, 7):
                    cell_reasons.add(f"Aux2({my['a2']:02X}!={other['a2']:02X})")
                if anp_diff and (not hi) and pr == 7:
                    cell_reasons.add(f"AnimPal({my['anp']:02X}!={other['anp']:02X})")
            if cell_reasons:
                conflicts.add((x, y))
                for r in cell_reasons:
                    reasons[r] += 1
                if len(samples) < 8:
                    samples.append({"x": x, "y": y, "tile16": f"0x{tid:03X}", "reasons": sorted(cell_reasons)})
        return {
            "vis_count": len(vis),
            "conflict_tiles": len(conflicts),
            "reasons": dict(reasons),
            "samples": samples,
        }

    pair_reports = []
    for pa, pb in pairs:
        if pa not in metas or pb not in metas:
            continue
        ma, mb = metas[pa], metas[pb]
        wbase = (pa >> 6) * 0x40
        borders = []
        for r in range(8):
            for c in range(8):
                a = wbase + r * 8 + c
                p1, _ = ctx.parent_and_size(a)
                for axis, b in (("H", a + 1 if c < 7 else None), ("V", a + 8 if r < 7 else None)):
                    if b is None:
                        continue
                    p2, _ = ctx.parent_and_size(b)
                    if {p1, p2} == {pa, pb}:
                        borders.append((a, b, axis, p1, p2))

        pair_errs: list[str] = []
        for area_id, meta in ((pa, ma), (pb, mb)):
            for sid in sorted(set(meta["g8"] + [meta["anim"]])):
                if sid >= sheet_capacity:
                    pair_errs.append(
                        f"Area ${area_id:02X} references expanded sheet ${sid:02X}, "
                        f"exceeding ROM sheet capacity {sheet_capacity} "
                        f"(missing OOSG table — run against patched ROM or .yazeproj/rom)"
                    )
        if not borders:
            pair_errs.append(f"No shared physical border between ${pa:02X} and ${pb:02X}")
        if ma["ov"] != mb["ov"]:
            pair_errs.append(f"Overlay mismatch: ${ma['ov']:04X} != ${mb['ov']:04X}")
        if ma["mp"] != mb["mp"]:
            pair_errs.append(f"MainPalette mismatch: ${ma['mp']:02X} != ${mb['mp']:02X}")
        if ma["bg0"] != mb["bg0"]:
            pair_errs.append(f"BG0 mismatch: ${ma['bg0']:04X} != ${mb['bg0']:04X}")
        if ma["anim"] != mb["anim"]:
            pair_errs.append(f"Animated sheet mismatch: ${ma['anim']:02X} != ${mb['anim']:02X}")

        border_reports = []
        passable_borders = 0
        for a, b, axis, p1, p2 in borders:
            dry, water = _check_crossing_edge(ctx, grids, a, b, axis)
            crossing = dry + water
            if not crossing:
                continue
            passable_borders += 1
            exp_a = 0x01 if axis == "H" else 0x04
            exp_b = 0x02 if axis == "H" else 0x08
            if (metas[p1]["mos"] & exp_a) or (metas[p2]["mos"] & exp_b):
                pair_errs.append(f"Explicit MosaicTable bit set on ${a:02X}<->${b:02X} ({axis})")
            vis_a = _viewport_cells_for_seam(ctx, a, axis, "A", crossing, deadzone_tiles=deadzone_tiles)
            vis_b = _viewport_cells_for_seam(ctx, b, axis, "B", crossing, deadzone_tiles=deadzone_tiles)
            ca = audit_side(p1, vis_a, metas[p2])
            cb = audit_side(p2, vis_b, metas[p1])
            tot = ca["conflict_tiles"] + cb["conflict_tiles"]
            if tot > 0:
                pair_errs.append(
                    f"${a:02X}<->${b:02X} ({axis}) has {tot} visible conflicting tile(s) "
                    f"(A={ca['conflict_tiles']} {ca['reasons']}, B={cb['conflict_tiles']} {cb['reasons']})"
                )
            border_reports.append({
                "a": f"0x{a:02X}", "b": f"0x{b:02X}", "axis": axis,
                "crossing_count": len(crossing),
                "side_a": ca, "side_b": cb, "total_conflicts": tot,
            })

        if borders and passable_borders == 0:
            pair_errs.append(f"All shared borders between ${pa:02X} and ${pb:02X} are walled/impassable")

        errors.extend(f"(${pa:02X}, ${pb:02X}): {e}" for e in pair_errs)
        pair_reports.append({
            "pair": [f"0x{pa:02X}", f"0x{pb:02X}"],
            "ok": len(pair_errs) == 0,
            "errors": pair_errs,
            "borders": border_reports,
        })

    return {
        "ok": len(errors) == 0,
        "pair_count": len(pairs),
        "sheet_capacity": sheet_capacity,
        "deadzone_tiles": deadzone_tiles,
        "post_d4": post_d4,
        "errors": errors,
        "pairs": pair_reports,
    }


def _parse_extra_pairs(raw: str) -> list[tuple[int, int]]:
    out: list[tuple[int, int]] = []
    if not raw.strip():
        return out
    for tok in raw.split(","):
        tok = tok.strip()
        if not tok:
            continue
        a_s, b_s = tok.split(":")
        a, b = int(a_s, 16), int(b_s, 16)
        out.append((min(a, b), max(a, b)))
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Verify SpecialOverworld_ShouldMosaic.ViewportSafePairs against a ROM.")
    ap.add_argument("--rom", type=Path, default=DEFAULT_ROM, help="Path to target SNES ROM (.sfc / .yazeproj/rom)")
    ap.add_argument("--asm", type=Path, default=DEFAULT_ASM, help="Path to special_overworld_transitions.asm")
    ap.add_argument("--extra-pairs", default="", help="Optional comma-separated extra hex pairs to test (e.g. 00:11,12:1A)")
    ap.add_argument("--deadzone", type=int, default=1, help="Scroll deadzone margin in Tile16s (default: 1)")
    ap.add_argument("--post-d4", action="store_true", help="Treat Zora Falls ($1E) $009F rain as hidden ($00FF)")
    ap.add_argument("--json", action="store_true", help="Emit JSON report")
    args = ap.parse_args(argv)

    if not args.rom.exists():
        print(f"ERROR: ROM not found: {args.rom}", file=sys.stderr)
        return 2
    pairs = parse_viewport_safe_pairs(args.asm)
    pairs.extend(_parse_extra_pairs(args.extra_pairs))
    report = verify_pairs(
        args.rom.read_bytes(),
        pairs,
        deadzone_tiles=args.deadzone,
        post_d4=args.post_d4,
    )
    report["rom"] = str(args.rom)
    report["asm"] = str(args.asm)

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        status = "PASS" if report["ok"] else "FAIL"
        print(f"Viewport-Safe Mosaic Check: {status} ({report['pair_count']} pairs, deadzone=±{args.deadzone}t)")
        for pr in report["pairs"]:
            pa, pb = pr["pair"]
            tag = "OK  " if pr["ok"] else "FAIL"
            bdesc = ", ".join(
                f"{b['a']}<->{b['b']}({b['axis']}: {b['side_a']['conflict_tiles']}+{b['side_b']['conflict_tiles']})"
                for b in pr["borders"]
            )
            print(f"  [{tag}] {pa} <-> {pb} | {bdesc}")
            for err in pr["errors"]:
                print(f"         ERROR: {err}")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

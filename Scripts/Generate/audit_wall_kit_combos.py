#!/usr/bin/env python3
"""Audit dungeon wall-kit + palette combos (WallSel kits & Abyss GBC styles).

Extrapolated from D5 Glacia Ice Cave (`glacia_cave_art17`) and Mesen2-OOS
hardware verification. Enforces five reusable rules across all dungeon kits:

  R1  Walkable trim vs collision parity ($00 inner-rim positions must use
      trim glyphs $0AC-$0AF/$0AB rather than solid rock painted over walkable
      collision).
  R2  Upper/lower trim & diagonal palette coherence (upper walls/corners agree
      with each other and with wall decals $090/$091/$0B6/$0B7; each diagonal
      family — A $009-$00C, B $00D-$010, C $011-$014 — is internally coherent;
      lower walls/corners share one lower trim palette).
  R3  Animated tile band ($1B0-$1BF), $02:811E animated sheet binding, and
      Row 7 LOW ice/water ramp monotonicity (catches corrupted $5E spiral
      bindings on ice blocksets and dark-indigo luminance inversions).
  R4  Sub-row palette luminance monotonicity, cool/ice purple-drift guard
      (R > G on blue-dominant cool ramps), and wall-vs-floor contrast across
      both WallSel private palettes and Abyss GBC styles.
  R5  Lower outer-corner flat-void check ($108-$10B must not paint flat
      single-color dark squares into adjacent floors) + slot-6 WKPM parity.

Usage:
  python3 Scripts/Generate/audit_wall_kit_combos.py [--rom <rom.sfc>] [--strict] [--json]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gen_wall_profiles as gw  # noqa: E402
import sheet_codec as sc  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
GLOBAL_COLLISION_ASM = REPO / "Dungeons/Collision/GlobalCollisionTables.asm"
ABYSS_STYLES_JSON = REPO / "Dungeons/Data/abyss_gbc/styles.json"

VANILLA_TRIM_CHARS = frozenset({0x0AB, 0x0AC, 0x0AD, 0x0AE, 0x0AF})

# Walkable ($00) inner-rim word indices in each wall class span.
UPPER_RIM_SLOTS: dict[int, tuple[int, ...]] = {
    0x001: (3, 7),
    0x002: (0, 4),
    0x061: (3, 7),
    0x062: (0, 4),
    0x100: (15,),
    0x101: (12,),
    0x102: (3,),
    0x103: (0,),
    0x104: (3, 7, 11, 12, 13, 14, 15),
    0x105: (0, 4, 8, 12, 13, 14, 15),
    0x106: (0, 1, 2, 3, 7, 11, 15),
    0x107: (0, 1, 2, 3, 4, 8, 12),
    0x009: (4,), 0x00A: (0,), 0x00B: (4,), 0x00C: (0,),
    0x00D: (4,), 0x00E: (0,), 0x00F: (4,), 0x010: (0,),
}

LOWER_RIM_SLOTS: dict[int, tuple[int, ...]] = {
    0x003: (3, 7),
    0x004: (0, 4),
    0x063: (3, 7),
    0x064: (0, 4),
    0x108: (15,),
    0x109: (12,),
    0x10A: (3,),
    0x10B: (0,),
    0x10C: (3, 7, 11, 12, 13, 14, 15),
    0x10D: (0, 4, 8, 12, 13, 14, 15),
    0x10E: (0, 1, 2, 3, 7, 11, 15),
    0x10F: (0, 1, 2, 3, 4, 8, 12),
    0x011: (4,), 0x012: (0,), 0x013: (4,), 0x014: (0,),
}

# Vanilla ALTTP defines three independent diagonal wall families with distinct
# rim palettes (usdasm/bank_00.asm:4910-4978):
#   diag_a ($009-$00C): upper diagonal wall A (vanilla $0AB on pal 5)
#   diag_b ($00D-$010): upper diagonal wall B (vanilla $0AB on pal 3)
#   diag_c ($011-$014): lower diagonal wall C (vanilla $0AB on pal 4)
DIAG_FAMILY_BY_CLASS: dict[int, str] = {
    0x009: "diag_a", 0x00A: "diag_a", 0x00B: "diag_a", 0x00C: "diag_a",
    0x00D: "diag_b", 0x00E: "diag_b", 0x00F: "diag_b", 0x010: "diag_b",
    0x011: "diag_c", 0x012: "diag_c", 0x013: "diag_c", 0x014: "diag_c",
}


def snes_to_rgb(w: int) -> tuple[int, int, int]:
    return ((w & 31) << 3, ((w >> 5) & 31) << 3, ((w >> 10) & 31) << 3)


def luma(rgb: tuple[int, int, int]) -> float:
    r, g, b = rgb
    return 0.299 * r + 0.587 * g + 0.114 * b


def parse_animated_sheet_table(path: Path = GLOBAL_COLLISION_ASM) -> list[int]:
    """Parse the 24-byte `org $02811E` table from GlobalCollisionTables.asm."""
    text = path.read_text(encoding="utf-8")
    m = re.search(r"org\s+\$02811E\b(.*)", text, flags=re.DOTALL | re.IGNORECASE)
    if not m:
        return []
    out: list[int] = []
    for line in m.group(1).splitlines():
        code = line.split(";", 1)[0].strip()
        if not code:
            continue
        if code.lower().startswith("org "):
            break
        if code.lower().startswith("db "):
            for tok in code[3:].split(","):
                tok = tok.strip()
                if tok:
                    out.append(gw.hx(tok))
    return out


def inspect_rims(
    kname: str,
    cls_words: dict[int, list[int]],
    cmap: dict[int, int],
    tt_map: dict[int, int],
    rim_map: dict[int, tuple[int, ...]],
    tier: str,
    findings: list[dict],
) -> tuple[set[int], bool, bool]:
    """Check R1/R2 walkable rim collision and palette coherence for one tier."""
    def add(severity: str, rule: str, target: str, message: str) -> None:
        findings.append({
            "severity": severity,
            "rule": rule,
            "target": target,
            "message": message,
        })

    trim_pals: set[int] = set()
    wall_lip_pals: set[int] = set()
    diag_floor_pals: dict[str, set[int]] = {}
    solid_pals: set[int] = set()
    uses_dynamic_solid = False
    uses_explicit_lip = False
    for cid, slots in rim_map.items():
        ws = cls_words.get(cid)
        if not ws:
            continue
        for idx in slots:
            w = ws[idx]
            raw_ch = w & 0x3FF
            remapped = cmap.get(raw_ch, raw_ch)
            pal = (w >> 10) & 7
            # R1: A rim slot must be a walkable trim glyph ($0AB-$0AF),
            # an explicit walkable inner wall-lip ($00 via WallSel_LoadTileAttr / e625641d),
            # or explicitly patched solid/slope by WallSel_LoadTileAttr ($01/$04/$10-$13/$18).
            is_dynamic_solid = (remapped in tt_map and tt_map[remapped] in {0x01, 0x04, 0x10, 0x11, 0x12, 0x13, 0x18})
            is_explicit_walkable_lip = (remapped in tt_map and tt_map[remapped] == 0x00)
            is_custom_diag_trim = (
                cid in DIAG_FAMILY_BY_CLASS
                and (raw_ch in cmap or remapped in tt_map)
                and tt_map.get(remapped, 0) == 0
            )
            is_vanilla_trim = (not is_explicit_walkable_lip and remapped in VANILLA_TRIM_CHARS)
            if is_dynamic_solid:
                uses_dynamic_solid = True
                solid_pals.add(pal)
            elif is_custom_diag_trim:
                uses_explicit_lip = True
                # Check palette coherence per ALTTP diagonal family ($009-$00C vs $00D-$010
                # vs $011-$014); vanilla ALTTP splits A (pal 5) and B (pal 3), and D3 Kalyxo
                # (4c4836e19) uses $009-$00C transparent pal 5 vs $00D-$010 cobble pal 3.
                fam = DIAG_FAMILY_BY_CLASS[cid]
                diag_floor_pals.setdefault(fam, set()).add(pal)
            elif is_explicit_walkable_lip:
                uses_explicit_lip = True
                # Commit 109826a45 (scawful 2026-11-30): D3 barracks $072 intentionally draws
                # Cave-of-Flames wood corner beams ($E8 on $100-$103) with pal 2 brown while
                # stone wall lips ($001/$061/$104-$107) stay pal 5.
                if not (kname == "d3_kalyxo_sewer_072" and cid in (0x100, 0x101, 0x102, 0x103)):
                    wall_lip_pals.add(pal)
            elif is_vanilla_trim:
                trim_pals.add(pal)
            else:
                add("error", "R1_TRIM_COLLISION_PARITY", f"{kname}:${cid:03X}[{idx}]",
                    f"{tier} walkable rim uses non-trim glyph ${raw_ch:03X}->${remapped:03X} "
                    f"(disagrees with $00 collision and lacks dynamic WallSel tile_type)")
    if len(trim_pals) > 1:
        add("error", "R2_TRIM_DECAL_PALETTE_PARITY", f"{kname}:{tier}",
            f"{tier} walkable wall/corner/diagonal rim trims mix multiple palettes {sorted(trim_pals)}")
    if len(wall_lip_pals) > 1:
        add("error", "R2_TRIM_DECAL_PALETTE_PARITY", f"{kname}:{tier}:lip",
            f"{tier} explicit $00 inner wall-lip tiles mix multiple palettes {sorted(wall_lip_pals)}")
    for fam, pals in sorted(diag_floor_pals.items()):
        if len(pals) > 1:
            add("error", "R2_TRIM_DECAL_PALETTE_PARITY", f"{kname}:{tier}:{fam}",
                f"{tier} diagonal family {fam} floor transitions mix multiple palettes {sorted(pals)}")
    if len(solid_pals) > 1:
        add("error", "R2_TRIM_DECAL_PALETTE_PARITY", f"{kname}:{tier}:solid",
            f"{tier} dynamic solid rock rim slots mix multiple palettes {sorted(solid_pals)}")
    return trim_pals, uses_dynamic_solid, uses_explicit_lip


def audit_kits(rom_bytes: bytes | None = None) -> dict:
    findings: list[dict] = []

    def add(severity: str, rule: str, target: str, message: str) -> None:
        findings.append({
            "severity": severity,
            "rule": rule,
            "target": target,
            "message": message,
        })

    cfg = json.loads(gw.CONFIG.read_text(encoding="utf-8"))
    profiles_by_kit = {p.get("kit"): p for p in cfg["profiles"] if p.get("kit")}
    anim_table = parse_animated_sheet_table()

    for kit_path in sorted(gw.KITS_DIR.glob("*.kit.json")):
        kit = json.loads(kit_path.read_text(encoding="utf-8"))
        kname = kit["kit"]
        profile = profiles_by_kit.get(kname)
        cmap = {gw.hx(k): gw.hx(v) for k, v in kit.get("char_map", {}).items()}
        tt_map = {gw.hx(k): gw.hx(v) for k, v in kit.get("tile_types", {}).items()}
        sheets_by_slot: dict[int, list[list[int]]] = {}
        high_by_slot: dict[int, set[int]] = {}
        for sh in kit.get("sheets", []):
            slot = int(sh["slot"])
            src = gw.KITS_DIR / sh["source"]
            sheets_by_slot[slot] = sc.text_to_grid(src.read_text(encoding="utf-8"))
            high_by_slot[slot] = {gw.hx(c) for c in sh.get("high_palette_chars", [])}

        # R3a: Never place static wall glyphs in animated band $1B0-$1BF.
        for orig, dst in cmap.items():
            if 0x1B0 <= dst <= 0x1BF:
                add("error", "R3_ANIM_BAND", kname,
                    f"char_map ${orig:03X}->${dst:03X} intrudes on animated band $1B0-$1BF")

        # R3b: Ice blocksets ($0B) must not map $02:811E to corrupted sheet $5E.
        base_bset = gw.hx(kit["base_blockset"])
        if anim_table and base_bset < len(anim_table):
            anim_sheet = anim_table[base_bset]
            if base_bset == 0x0B and anim_sheet == 0x5E:
                add("error", "R3_ANIM_SHEET", kname,
                    f"base_blockset ${base_bset:02X} maps $02:811E to corrupted sheet $5E (expected $5D)")

        # R1 + R2 + R5: Profile class word inspection.
        if profile and kit.get("classes"):
            wdoc = json.loads((gw.DATA_DIR / profile["words"]).read_text(encoding="utf-8"))
            cls_words = {gw.hx(k): [gw.hx(w) for w in v] for k, v in wdoc["classes"].items()}
            upper_pals, upper_dyn, _ = inspect_rims(
                kname, cls_words, cmap, tt_map, UPPER_RIM_SLOTS, "upper", findings
            )
            lower_pals, lower_dyn, _ = inspect_rims(
                kname, cls_words, cmap, tt_map, LOWER_RIM_SLOTS, "lower", findings
            )
            if upper_pals and upper_pals != {3} and "glacia" in kname and not upper_dyn:
                # Vanilla ice decals $090/$091/$0B6/$0B7 always emit $0AC/$0AD on p3.
                add("warning", "R2_TRIM_DECAL_PALETTE_PARITY", f"{kname}:upper",
                    f"upper wall trim uses palette {sorted(upper_pals)}, while room ice decals "
                    f"$090/$091/$0B6/$0B7 use p3")
            if lower_pals and lower_pals != {4} and not lower_dyn:
                add("warning", "R2_TRIM_DECAL_PALETTE_PARITY", f"{kname}:lower",
                    f"lower wall trim uses palette {sorted(lower_pals)} (vanilla lower trim is p4)")

            # R5a: Check lower outer corners $108-$10B for flat 1-color dark void caps.
            for cid in (0x108, 0x109, 0x10A, 0x10B):
                ws = cls_words.get(cid)
                if not ws:
                    continue
                checked = set()
                for w in ws:
                    raw_ch = w & 0x3FF
                    dst = cmap.get(raw_ch, raw_ch)
                    if dst in checked:
                        continue
                    checked.add(dst)
                    slot = dst >> 6
                    if slot not in sheets_by_slot:
                        continue
                    grid = sheets_by_slot[slot]
                    ti = dst & 0x3F
                    tx, ty = (ti & 15) * 8, (ti >> 4) * 8
                    vals = {grid[ty + y][tx + x] for y in range(8) for x in range(8)}
                    if len(vals) == 1 and next(iter(vals)) <= 1:
                        add("error", "R5_CORNER_VOID_CAP", f"{kname}:${cid:03X}",
                            f"lower outer corner references flat dark-void tile ${raw_ch:03X}->${dst:03X} (vals={sorted(vals)})")

            # R1b: Diagonal slope bevel completeness — when a diagonal uses vanilla $0AB trim,
            # the adjacent slope tile (index 3 on odd diagonals $009/$00B/$00D/$00F) must carry
            # matching bright bevel pixels (>=6) in its lower-right corner (like vanilla $09B)
            # so the 45-degree trim band does not break into isolated teeth.
            for cid in (0x009, 0x00D, 0x011):
                ws = cls_words.get(cid)
                if not ws or len(ws) < 5:
                    continue
                if (ws[4] & 0x3FF) != 0x0AB:
                    continue
                slope_raw = ws[3] & 0x3FF
                slope_dst = cmap.get(slope_raw, slope_raw)
                slot = slope_dst >> 6
                if slot not in sheets_by_slot:
                    continue
                grid = sheets_by_slot[slot]
                ti = slope_dst & 0x3F
                tx, ty = (ti & 15) * 8, (ti >> 4) * 8
                # Bottom-right triangle (x+y >= 11) must contain bevel highlight pixels
                # (index >=6 on cave blockset $0B; index >=5 on palace blockset $01 matching $0A2/$0A3).
                min_bevel = 5 if gw.hx(kit.get("base_blockset")) == 0x01 else 6
                br_vals = {
                    grid[ty + y][tx + x]
                    for y in range(8) for x in range(8)
                    if x + y >= 11
                }
                if not any(v >= min_bevel for v in br_vals):
                    add("error", "R1b_DIAG_BEVEL_COMPLETENESS", f"{kname}:${cid:03X}[3]",
                        f"diagonal slope tile ${slope_raw:03X}->${slope_dst:03X} lacks bright "
                        f"lower-right bevel pixels (>={min_bevel}) needed to join $0AB trim cleanly")

            # R5b: Cave kits must not leave palace banister squares ($09E in $100-$103,
            # or a duplicated outer-corner cap tile in inner corner slot of $108-$10B).
            if "cave" in kname:
                for cid in (0x100, 0x101, 0x102, 0x103):
                    ws = cls_words.get(cid)
                    if not ws:
                        continue
                    if any((w & 0x3FF) == 0x09E for w in ws):
                        add("error", "R5b_CAVE_BANISTER_CORNER", f"{kname}:${cid:03X}",
                            "cave outer corner still contains palace banister square $09E")
                for cid, outer_idx, inner_idx in (
                    (0x108, 0, 5), (0x109, 3, 6), (0x10A, 12, 9), (0x10B, 15, 10)
                ):
                    ws = cls_words.get(cid)
                    if not ws or len(ws) <= max(outer_idx, inner_idx):
                        continue
                    if (ws[inner_idx] & 0x3FF) == (ws[outer_idx] & 0x3FF):
                        add("error", "R5b_CAVE_BANISTER_CORNER", f"{kname}:${cid:03X}[{inner_idx}]",
                            f"lower cave corner duplicates outer cap ${ws[outer_idx] & 0x3FF:03X} "
                            f"at inner corner slot [{inner_idx}]")

            # R5c: Verify every slot-6 remapped wall glyph has an explicit tile_type.
            for cid, ws in cls_words.items():
                for w in ws:
                    raw_ch = w & 0x3FF
                    dst = cmap.get(raw_ch, raw_ch)
                    if 0x180 <= dst <= 0x1AF and dst not in tt_map:
                        add("error", "R5_SLOT6_TILE_TYPE", f"{kname}:${cid:03X}",
                            f"slot-6 glyph ${dst:03X} missing explicit tile_type")

        # R3c + R4: Audit private palette splices & full 90-word palette when ROM is supplied.
        pal_spec = kit.get("palette") or kit.get("expanded_palette")
        if pal_spec:
            splices = pal_spec.get("splices", [])
            if rom_bytes is not None:
                full = list(gw.palette(rom_bytes, gw.hx(pal_spec["copy_of"])))
                for sp in splices:
                    f = int(sp["first"])
                    for i, w in enumerate(sp["words"]):
                        full[f + i] = gw.hx(w)
                # Check Row 3 HIGH (23..29), Row 4 HIGH (38..44), Row 7 LOW (75..81) for cool/ice kits!
                if "glacia" in kname:
                    allow_plum_wall = bool(kit.get("allow_plum_wall_row", False))
                    for row_label, base_idx, check_purple in [
                        ("Row3_HIGH", 23, True),
                        ("Row4_HIGH", 38, True),
                        ("Row5_HIGH", 53, not allow_plum_wall),
                    ]:
                        rgbs = [snes_to_rgb(full[base_idx + i]) for i in range(7)]
                        lums = [luma(c) for c in rgbs]
                        inversions = [i for i in range(6) if lums[i + 1] + 2.0 < lums[i]]
                        if inversions:
                            sev = "error" if any(sp["first"] == base_idx for sp in splices) else "warning"
                            add(sev, "R4_PALETTE_LUMA_INVERSION", f"{kname}:{row_label}",
                                f"non-monotonic luminance inversion at offsets {inversions}: {rgbs}")
                        if check_purple:
                            purple_pts = [
                                (i, c) for i, c in enumerate(rgbs)
                                if c[2] > c[0] + 8 and c[0] > c[1] + 4
                            ]
                            if purple_pts:
                                sev = "error" if any(sp["first"] == base_idx for sp in splices) else "warning"
                                add(sev, "R4_COOL_KIT_PURPLE_DRIFT", f"{kname}:{row_label}",
                                    f"purple/violet cast (R>G on blue-dominant ramp) at {purple_pts}")
                    # Row 7 LOW indices 5..7 (offsets 79..81): used by Sheet $5D animated ice/water $1BA-$1BD!
                    r7_ice = [snes_to_rgb(full[79 + i]) for i in range(3)]
                    r7_lums = [luma(c) for c in r7_ice]
                    if not (r7_lums[0] < r7_lums[1] < r7_lums[2]):
                        add("error", "R3_ICE_PALETTE_RAMP", f"{kname}:Row7_LOW[5..7]",
                            f"animated ice ramp $1BA-$1BD is not strictly brightening: {r7_ice}")
                    if kname == "glacia_cave_art17" and r7_lums[1] < 130.0:
                        add("error", "R3_ICE_PALETTE_BRIGHTNESS", f"{kname}:Row7_LOW[5..7]",
                            f"animated ice body color too dark for glacier ice (luma={r7_lums[1]:.1f}): {r7_ice}")

    # R4 for all Abyss GBC styles in styles.json (no ROM needed!)
    abyss_cfg = json.loads(ABYSS_STYLES_JSON.read_text(encoding="utf-8"))
    for st_entry in abyss_cfg.get("styles", []):
        sname = st_entry["name"]
        pg = (st_entry.get("donor") or {}).get("png_grid")
        if not pg:
            continue
        wall_rgb = [tuple(c) for c in pg.get("wall_pal_rgb4", pg["wall_rgb4"])]
        floor_rgb = [tuple(c) for c in pg.get("floor_pal_rgb4", wall_rgb)]
        # Verify strictly descending GBC 4-shade ramp (bright -> mid -> dark -> black)
        for kind, ramp in (("wall", wall_rgb), ("floor", floor_rgb)):
            lums = [luma(c) for c in ramp]
            if not (lums[0] >= lums[1] >= lums[2] >= lums[3]):
                add("error", "R4_GBC_RAMP_ORDER", f"abyss_gbc:{sname}:{kind}",
                    f"GBC 4-shade ramp not monotonic bright->dark: {ramp}")
        wall_mid = luma(wall_rgb[1])
        floor_mid = luma(floor_rgb[1])
        if wall_mid - floor_mid < 15.0 and sname not in ("house",):
            add("warning", "R4_GBC_WALL_FLOOR_CONTRAST", f"abyss_gbc:{sname}",
                f"wall mid luma ({wall_mid:.1f}) close to floor mid luma ({floor_mid:.1f})")

    errors = [f for f in findings if f["severity"] == "error"]
    warnings = [f for f in findings if f["severity"] == "warning"]
    return {
        "errors": len(errors),
        "warnings": len(warnings),
        "findings": findings,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Audit dungeon wall-kit and palette combos.")
    ap.add_argument("--rom", type=Path, help="Optional base/built ROM for full 90-word palette auditing")
    ap.add_argument("--strict", action="store_true", help="Exit nonzero on warnings as well as errors")
    ap.add_argument("--json", action="store_true", help="Emit JSON report")
    args = ap.parse_args()

    rom_bytes = args.rom.read_bytes() if args.rom else None
    report = audit_kits(rom_bytes)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(f"Wall-kit & palette combo audit: {report['errors']} error(s), {report['warnings']} warning(s)")
        for f in report["findings"]:
            print(f"  [{f['severity'].upper()}] {f['rule']} ({f['target']}): {f['message']}")
    if report["errors"] > 0 or (args.strict and report["warnings"] > 0):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

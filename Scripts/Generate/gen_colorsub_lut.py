#!/usr/bin/env python3
"""Generate Overworld/colorsub_lut.asm: 9 x 64 KB BGR555 daytime-bypass tint LUTs.

Precomputes the exact hardware-identical results of Oracle_ColorSubEffect across
all 24 game hours (`0..23`) and all 32,768 BGR555 colors (`$0000..$7FFF`).

SNES LoROM hardware mapping:
  - Physical ROM Banks `$6D..$7D` (17 x 32 KB = 544 KB, all within canonical
    LoROM <= `$7D` / PC <= `0x3EFFFF`, avoiding the `$7E..$7F` WRAM window and
    `$FE..$FF` manifest rejection) hold Phases `0..7` (`$6D..$7C`) and Phase `8`
    Lo (`$7D`), addressed via FastROM `$ED..$FD` (`bank | $80`).
  - Phase `8` Hi (`$4000..$7FFF`, 32 KB) splits into two 16 KB slices in the
    spare upper halves of `$69C000..$69FFFF` (`$E9C000`, Q2 `$4000..$5FFF`) and
    `$6CC000..$6CFFFF` (`$ECC000`, Q3 `$6000..$7FFF`), well above MidframeGuards
    (`$698000..$6981BF`) and MinecartTrack (`$6C8000..$6C82A6`).
  - Daytime hours `08..16` (all zero subtraction deltas) bypass the LUT completely
    (`TimeState.SubColor & #$7FFF`), saving ROM and master cycles.
  - Each of the 9 unique non-zero hour tint states occupies two 32 KB LoROM
    banks (Lo bank: RGB15 `$0000..$3FFF`, Hi bank: RGB15 `$4000..$7FFF`).

Usage:
  python3 Scripts/Generate/gen_colorsub_lut.py          # write Overworld/colorsub_lut.asm
  python3 Scripts/Generate/gen_colorsub_lut.py --check  # verify existing file matches byte-for-byte
"""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

REPO_ROOT = Path(__file__).resolve().parents[2]
OUT_PATH = REPO_ROOT / "Overworld" / "colorsub_lut.asm"

SMALLEST_BLUE = 0x0400
SMALLEST_GREEN = 0x0020
SMALLEST_RED = 0x0001

# Exact 24-hour tables matching Overworld/time_system.asm lines 758-780
BLUE_SUB = (
    0x1000, 0x1000, 0x1000, 0x1000,
    0x1000, 0x1000, 0x1000, 0x0800,
    0x0000, 0x0000, 0x0000, 0x0000,
    0x0000, 0x0000, 0x0000, 0x0000,
    0x0000, 0x0400, 0x0800, 0x0800,
    0x0800, 0x1000, 0x1000, 0x1000,
)
GREEN_SUB = (
    0x0100, 0x0100, 0x0100, 0x0100,
    0x0100, 0x00C0, 0x0080, 0x0040,
    0x0000, 0x0000, 0x0000, 0x0000,
    0x0000, 0x0000, 0x0000, 0x0000,
    0x0000, 0x0020, 0x0040, 0x0080,
    0x00C0, 0x0100, 0x0100, 0x0100,
)
RED_SUB = (
    0x0008, 0x0008, 0x0008, 0x0008,
    0x0008, 0x0006, 0x0004, 0x0002,
    0x0000, 0x0000, 0x0000, 0x0000,
    0x0000, 0x0000, 0x0000, 0x0000,
    0x0000, 0x0000, 0x0000, 0x0002,
    0x0004, 0x0006, 0x0008, 0x0008,
)


def compute_vanilla_colorsub(color16: int, hour: int) -> int:
    """Reproduce Overworld/time_system.asm ColorSubEffect bit-for-bit."""
    b_sub = BLUE_SUB[hour]
    g_sub = GREEN_SUB[hour]
    r_sub = RED_SUB[hour]

    b_in = color16 & 0x7C00
    b_tmp = (b_in - b_sub) & 0xFFFF
    b_out = b_tmp if (b_tmp & 0x7C00) == b_tmp else SMALLEST_BLUE

    g_in = color16 & 0x03E0
    g_tmp = (g_in - g_sub) & 0xFFFF
    g_out = g_tmp if (g_tmp & 0x03E0) == g_tmp else SMALLEST_GREEN

    r_in = color16 & 0x001F
    r_tmp = (r_in - r_sub) & 0xFFFF
    r_out = r_tmp if (r_tmp & 0x001F) == r_tmp else SMALLEST_RED

    return b_out | g_out | r_out


def build_phase_table(b_sub: int, g_sub: int, r_sub: int) -> list[int]:
    """Compute all 32,768 tinted BGR555 words for one (B, G, R) subtraction tuple."""
    b_lut = [
        ((b - b_sub) & 0xFFFF) if (((b - b_sub) & 0xFFFF) & 0x7C00) == ((b - b_sub) & 0xFFFF) else SMALLEST_BLUE
        for b in range(0, 0x8000, 0x0400)
    ]
    g_lut = [
        ((g - g_sub) & 0xFFFF) if (((g - g_sub) & 0xFFFF) & 0x03E0) == ((g - g_sub) & 0xFFFF) else SMALLEST_GREEN
        for g in range(0, 0x0400, 0x0020)
    ]
    r_lut = [
        ((r - r_sub) & 0xFFFF) if (((r - r_sub) & 0xFFFF) & 0x001F) == ((r - r_sub) & 0xFFFF) else SMALLEST_RED
        for r in range(0, 0x0020)
    ]
    table = [0] * 0x8000
    for c in range(0x8000):
        table[c] = b_lut[(c >> 10) & 0x1F] | g_lut[(c >> 5) & 0x1F] | r_lut[c & 0x1F]
    return table


# 17 full canonical LoROM banks ($6D..$7D <= 0x3EFFFF) + 2 x 16 KB high-quarter
# slices ($69C000..$69FFFF, $6CC000..$6CFFFF) for Phase 8 Hi:
PHASE_BANKS: tuple[tuple[int, int | None], ...] = (
    (0x6D, 0x6E),
    (0x6F, 0x70),
    (0x71, 0x72),
    (0x73, 0x74),
    (0x75, 0x76),
    (0x77, 0x78),
    (0x79, 0x7A),
    (0x7B, 0x7C),
    (0x7D, None),
)
PHASE8_HI_SLICES: tuple[tuple[int, int, str], ...] = (
    (0x69, 0xC000, "Q2 ($4000..$5FFF)"),
    (0x6C, 0xC000, "Q3 ($6000..$7FFF)"),
)


def extract_phases() -> tuple[list[tuple[int, int, int]], list[int]]:
    """Return unique non-zero (B, G, R) tuples (max 9) and hour->phase map (-1=daytime)."""
    phases: list[tuple[int, int, int]] = []
    hour_to_phase: list[int] = []
    seen: dict[tuple[int, int, int], int] = {}
    for h in range(24):
        key = (BLUE_SUB[h], GREEN_SUB[h], RED_SUB[h])
        if key == (0, 0, 0):
            hour_to_phase.append(-1)
        else:
            if key not in seen:
                seen[key] = len(phases)
                phases.append(key)
            hour_to_phase.append(seen[key])
    assert len(phases) == 9, f"Expected 9 non-zero tint phases, found {len(phases)}"
    return phases, hour_to_phase


def render_asm() -> str:
    phases, hour_to_phase = extract_phases()
    lines: list[str] = [
        "; =========================================================",
        "; Generated by Scripts/Generate/gen_colorsub_lut.py — DO NOT HAND-EDIT.",
        "; Full 64 KB x 9 Phase BGR555 Tint LUT (`ColorSubEffect_Full64KLUT`).",
        ";",
        "; Physical ROM Banks $6D..$7D + $69C000/$6CC000 (576 KB, canonical LoROM)",
        "; accessed via FastROM mirror (`bank | $80`).",
        "; Bank $68 slice $68F000..$68FFFF hosts the dispatcher.",
        "; =========================================================",
        "!COLORSUB_LUT_DEFINED = 1",
        "",
        "pushpc",
        "",
        "; ---------------------------------------------------------",
        "; Fast Dispatcher in Bank $68 ($68F000..$68FFFF)",
        "; Preserves P (M/X width), Y, DBR, DP, and all TimeState scratch fields;",
        "; returns tinted BGR555 word in 16-bit A.",
        "; ---------------------------------------------------------",
        "org $68F000 ; @manifest-org-bank=$68",
        "if defined(\"NMI_ARBITER_CODE_END_DEFINED\")",
        "  assert NmiArbiter_Bank68End <= $68F000, \"NmiArbiter Bank $68 overlapped ColorSub LUT dispatcher ($68F000)\"",
        "endif",
        "",
        "ColorSubEffect_Full64KLUT:",
        "{",
        "  PHP",
        "  REP #$30",
        "  LDA.l TimeState.Hours : AND.w #$00FF",
        "  ASL : TAX",
        "  JMP (.hour_dispatch, X)",
        "",
        ".day:",
        "  LDA.l TimeState.SubColor : AND.w #$7FFF",
        "  PLP",
        "  RTL",
        "",
    ]

    for idx, (b_sub, g_sub, r_sub) in enumerate(phases):
        phys_even, phys_odd = PHASE_BANKS[idx]
        bank_even = phys_even | 0x80
        if phys_odd is not None:
            bank_odd = phys_odd | 0x80
            lines.extend([
                f"; Phase {idx}: sub=(B=${b_sub:04X}, G=${g_sub:04X}, R=${r_sub:04X}) -> ROM ${phys_even:02X}/${phys_odd:02X} (${bank_even:02X}/${bank_odd:02X}:8000)",
                f".phase{idx}:",
                "  LDA.l TimeState.SubColor",
                "  ASL",
                f"  BMI .phase{idx}_odd",
                "    AND.w #$7FFE : TAX",
                f"    LDA.l (${bank_even:02X}<<16)|$8000, X",
                "    PLP",
                "    RTL",
                f".phase{idx}_odd:",
                "  AND.w #$7FFE : TAX",
                f"  LDA.l (${bank_odd:02X}<<16)|$8000, X",
                "  PLP",
                "  RTL",
                "",
            ])
        else:
            q2_phys, q2_off, _ = PHASE8_HI_SLICES[0]
            q3_phys, q3_off, _ = PHASE8_HI_SLICES[1]
            q2_bank, q3_bank = q2_phys | 0x80, q3_phys | 0x80
            lines.extend([
                f"; Phase {idx}: sub=(B=${b_sub:04X}, G=${g_sub:04X}, R=${r_sub:04X}) -> ROM ${phys_even:02X}:8000 + ${q2_phys:02X}:${q2_off:04X}/${q3_phys:02X}:${q3_off:04X}",
                f".phase{idx}:",
                "  LDA.l TimeState.SubColor",
                "  ASL",
                f"  BMI .phase{idx}_odd",
                "    AND.w #$7FFE : TAX",
                f"    LDA.l (${bank_even:02X}<<16)|$8000, X",
                "    PLP",
                "    RTL",
                f".phase{idx}_odd:",
                "  BIT.w #$4000 : BNE .phase8_q3",
                "    AND.w #$3FFE : TAX",
                f"    LDA.l (${q2_bank:02X}<<16)|${q2_off:04X}, X",
                "    PLP",
                "    RTL",
                ".phase8_q3:",
                "  AND.w #$3FFE : TAX",
                f"  LDA.l (${q3_bank:02X}<<16)|${q3_off:04X}, X",
                "  PLP",
                "  RTL",
                "",
            ])

    lines.append(".hour_dispatch:")
    for h in range(256):
        if h < 24:
            p = hour_to_phase[h]
            target = ".day" if p < 0 else f".phase{p}"
        else:
            target = ".day"
        if h % 8 == 0:
            lines.append("  dw " + ", ".join(
                (".day" if (hh >= 24 or hour_to_phase[hh] < 0) else f".phase{hour_to_phase[hh]}")
                for hh in range(h, min(h + 8, 256))
            ) + f" ; ${h:02X}..${min(h+7,255):02X}")

    lines.extend([
        "}",
        "",
        "ColorSubLut_DispatcherEnd:",
        "assert pc() <= $690000, \"ColorSubEffect_Full64KLUT dispatcher exceeded $68F000-$68FFFF\"",
        "print \"Bank68 ColorSub Dispatcher End:   \", pc, \" (used \", dec(ColorSubLut_DispatcherEnd-ColorSubEffect_Full64KLUT), \" B)\"",
        "",
    ])

    for idx, (b_sub, g_sub, r_sub) in enumerate(phases):
        table = build_phase_table(b_sub, g_sub, r_sub)
        # Self-check first/sample entries against scalar vanilla implementation
        for sample in (0x0000, 0x0001, 0x0020, 0x03E0, 0x0400, 0x1CE7, 0x4673, 0x5294, 0x7C00, 0x7C1F, 0x7FFF):
            assert table[sample] == compute_vanilla_colorsub(sample, hour_to_phase.index(idx))
        phys_even, phys_odd = PHASE_BANKS[idx]
        slices: list[tuple[int, int, int, int, str, str]] = [
            (phys_even, 0x8000, 0x0000, 0x4000, "Lo ($0000..$3FFF)", f"ColorSubLut_Phase{idx}_Lo"),
        ]
        if phys_odd is not None:
            slices.append((phys_odd, 0x8000, 0x4000, 0x4000, "Hi ($4000..$7FFF)", f"ColorSubLut_Phase{idx}_Hi"))
        else:
            for q_idx, (q_phys, q_off, q_desc) in enumerate(PHASE8_HI_SLICES):
                slices.append((q_phys, q_off, 0x4000 + q_idx * 0x2000, 0x2000, f"Hi {q_desc}", f"ColorSubLut_Phase{idx}_Hi_Q{q_idx + 2}"))
        for phys_bank, base_off, start, word_count, half_name, lbl in slices:
            bank = phys_bank | 0x80
            lines.extend([
                f"org ${bank:02X}{base_off:04X} ; physical ROM bank ${phys_bank:02X}:${base_off:04X} — Phase {idx} {half_name}",
                f"{lbl}:",
            ])
            for row in range(start, start + word_count, 16):
                words = ",".join(f"${table[k]:04X}" for k in range(row, row + 16))
                lines.append(f"  dw {words}")
            lines.extend([
                f"assert pc()-{lbl} == ${word_count * 2:04X}, \"{lbl} must fill exact {word_count * 2} B slice\"",
                "",
            ])

    lines.extend([
        "pullpc",
        "",
    ])
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Verify Overworld/colorsub_lut.asm is up to date")
    args = parser.parse_args()

    rendered = render_asm()
    if args.check:
        if not OUT_PATH.is_file():
            print(f"MISSING: {OUT_PATH}", file=sys.stderr)
            return 1
        existing = OUT_PATH.read_text(encoding="utf-8")
        if existing != rendered:
            print(f"STALE: {OUT_PATH} differs from generator output", file=sys.stderr)
            return 1
        print(f"OK: {OUT_PATH} matches generator output ({len(rendered)} bytes)")
        return 0

    OUT_PATH.write_text(rendered, encoding="utf-8")
    print(f"Wrote {OUT_PATH} ({len(rendered)} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

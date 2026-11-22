#!/usr/bin/env python3
"""Generate Overworld/colorsub_lut.asm: Bit-exact Split-Channel (BG10 + R5) BGR555 Tint LUT.

Precomputes the exact hardware-identical results of Oracle_ColorSubEffect across
all 24 game hours (`0..23`) and all 32,768 BGR555 colors (`$0000..$7FFF`).

Mathematical channel separability (576 KB -> 19,008 B; reclaims 570,816 B / 557 KB):
  BGR555 subtraction `clamp_min(c - sub_phase, SMALLEST)` is strictly independent
  across the (Blue, Green) 10-bit pair and the Red 5-bit channel:
    - BG10 (B bits 10..14 + G bits 5..9, 10 bits): 1,024 words = 2,048 B (`$0800 B`)
      per phase, storing `(b_out | g_out)` with bits `4..0` and bit `15` always zero.
    - R5 (R bits 0..4, 5 bits): 32 words = 64 B (`$0040 B`) per phase, storing
      `r_out` with bits `15..5` always zero.
    - Recombined result: `BG10[(c >> 5) & 0x03FF] | R5[c & 0x001F]`.
    - All 9 non-zero tint phases combined: `9 * 2,112 B = 19,008 B` (`$4A40 B`).

SNES LoROM / FastROM hardware mapping:
  - Physical ROM Bank `$6D` (`$ED:8000..$ED:CA3F`, `assert pc() <= $EDCB00`) hosts
    ALL 9 split-channel phase tables contiguously in FastROM mirror `$ED`.
  - Bank `$68` slice `$68:F000..$68:FFFF` (`assert pc() <= $690000`) hosts the
    `ColorSubEffect_Full64KLUT` dispatcher (preserves P, Y, DBR, DP, and all
    TimeState fields; zero DP or WRAM scratch clobber).
  - Daytime hours `08..16` (and invalid `>= 24`) bypass the LUT (`SubColor & #$7FFF`).
  - Reclaimed free space: Banks `$6E..$7D` (512 KB), `$6D:CA40..$6D:FFFF` (~13.4 KB),
    `$69:C000..$69:FFFF` (16 KB), and `$6C:C000..$6C:FFFF` (16 KB).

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

LUT_PHYS_BANK = 0x6D
LUT_FAST_BANK = LUT_PHYS_BANK | 0x80
LUT_BASE_OFFSET = 0x8000
LUT_BASE_SNES = (LUT_FAST_BANK << 16) | LUT_BASE_OFFSET
LUT_LIMIT_SNES = (LUT_FAST_BANK << 16) | 0xCB00

BG10_WORDS = 1024
R5_WORDS = 32
BG10_BYTES = BG10_WORDS * 2  # 2,048 B ($0800)
R5_BYTES = R5_WORDS * 2      # 64 B ($0040)
PHASE_STRIDE_BYTES = BG10_BYTES + R5_BYTES  # 2,112 B ($0840)
PHASE_COUNT = 9
TOTAL_LUT_BYTES = PHASE_COUNT * PHASE_STRIDE_BYTES  # 19,008 B ($4A40)

# Exact 24-hour tables matching Overworld/time_system.asm ColorSubEffect.{blue,green,red}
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


def build_split_phase_tables(b_sub: int, g_sub: int, r_sub: int) -> tuple[list[int], list[int]]:
    """Compute (BG10[1024], R5[32]) split-channel words for one (B, G, R) subtraction tuple."""
    b_lut = [
        ((b - b_sub) & 0xFFFF) if (((b - b_sub) & 0xFFFF) & 0x7C00) == ((b - b_sub) & 0xFFFF) else SMALLEST_BLUE
        for b in range(0, 0x8000, 0x0400)
    ]
    g_lut = [
        ((g - g_sub) & 0xFFFF) if (((g - g_sub) & 0xFFFF) & 0x03E0) == ((g - g_sub) & 0xFFFF) else SMALLEST_GREEN
        for g in range(0, 0x0400, 0x0020)
    ]
    r5 = [
        ((r - r_sub) & 0xFFFF) if (((r - r_sub) & 0xFFFF) & 0x001F) == ((r - r_sub) & 0xFFFF) else SMALLEST_RED
        for r in range(R5_WORDS)
    ]
    bg10 = [
        b_lut[(idx >> 5) & 0x1F] | g_lut[idx & 0x1F]
        for idx in range(BG10_WORDS)
    ]
    return bg10, r5


def build_phase_table(b_sub: int, g_sub: int, r_sub: int) -> list[int]:
    """Compute all 32,768 tinted BGR555 words via the split-channel (BG10 | R5) formula."""
    bg10, r5 = build_split_phase_tables(b_sub, g_sub, r_sub)
    return [bg10[(c >> 5) & 0x03FF] | r5[c & 0x1F] for c in range(0x8000)]


def extract_phases() -> tuple[list[tuple[int, int, int]], list[int]]:
    """Return unique non-zero (B, G, R) tuples (exact 9) and hour->phase map (-1=daytime)."""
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
    assert len(phases) == PHASE_COUNT, f"Expected {PHASE_COUNT} non-zero tint phases, found {len(phases)}"
    return phases, hour_to_phase


def phase_table_pcs(phase_idx: int) -> tuple[int, int]:
    """Return (bg10_pc, r5_pc) unheadered ROM PC offsets for phase_idx in 0..8."""
    assert 0 <= phase_idx < PHASE_COUNT
    base_pc = (LUT_PHYS_BANK << 15) + phase_idx * PHASE_STRIDE_BYTES
    return base_pc, base_pc + BG10_BYTES


def render_asm() -> str:
    phases, hour_to_phase = extract_phases()
    lines: list[str] = [
        "; =========================================================",
        "; Generated by Scripts/Generate/gen_colorsub_lut.py — DO NOT HAND-EDIT.",
        "; Bit-Exact Split-Channel (BG10 + R5) x 9 Phase BGR555 Tint LUT.",
        ";",
        "; Physical ROM Bank $6D ($ED:8000..$ED:CA3F, 19,008 B total; assert <= $EDCB00)",
        "; accessed via FastROM mirror ($ED). Reclaims 570,816 B (~557 KB):",
        ";   - Banks $6E..$7D (524,288 B / 16 contiguous FastROM banks)",
        ";   - Bank $6D:$CA40..$6D:$FFFF (13,760 B tail; $CB00..$FFFF = 13,568 B)",
        ";   - Bank $69:$C000..$69:$FFFF (16,384 B)",
        ";   - Bank $6C:$C000..$6C:$FFFF (16,384 B)",
        "; Bank $68 slice $68F000..$68FFFF hosts the dispatcher.",
        "; =========================================================",
        "!COLORSUB_LUT_DEFINED = 1",
        "!COLORSUB_SPLIT_LUT_DEFINED = 1",
        "",
        "pushpc",
        "",
        "; ---------------------------------------------------------",
        "; Fast Dispatcher in Bank $68 ($68F000..$68FFFF)",
        "; Contract: preserves P (M/X width), Y, DBR, DP, and all TimeState fields;",
        "; clobbers X; zero DP/WRAM scratch clobber (uses 2B stack slot only);",
        "; returns bit-exact tinted BGR555 word in 16-bit A.",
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
        bg_off = LUT_BASE_OFFSET + idx * PHASE_STRIDE_BYTES
        r5_off = bg_off + BG10_BYTES
        lines.extend([
            f"; Phase {idx}: sub=(B=${b_sub:04X}, G=${g_sub:04X}, R=${r_sub:04X}) -> FastROM ${LUT_FAST_BANK:02X}:${bg_off:04X} (BG10) + ${LUT_FAST_BANK:02X}:${r5_off:04X} (R5)",
            f".phase{idx}:",
            "  LDA.l TimeState.SubColor",
            "  AND.w #$001F : ASL : TAX",
            f"  LDA.l ColorSubLut_Phase{idx}_R5, X",
            "  PHA",
            "  LDA.l TimeState.SubColor",
            "  LSR #4 : AND.w #$07FE : TAX",
            f"  LDA.l ColorSubLut_Phase{idx}_BG10, X",
            "  ORA 1, S",
            "  PLX",
            "  PLP",
            "  RTL",
            "",
        ])

    lines.append(".hour_dispatch:")
    for h in range(0, 256, 8):
        lines.append("  dw " + ", ".join(
            (".day" if (hh >= 24 or hour_to_phase[hh] < 0) else f".phase{hour_to_phase[hh]}")
            for hh in range(h, min(h + 8, 256))
        ) + f" ; ${h:02X}..${min(h + 7, 255):02X}")

    lines.extend([
        "}",
        "",
        "ColorSubLut_DispatcherEnd:",
        "assert pc() <= $690000, \"ColorSubEffect_Full64KLUT dispatcher exceeded $68F000-$68FFFF\"",
        "print \"Bank68 ColorSub Dispatcher End:   \", pc, \" (used \", dec(ColorSubLut_DispatcherEnd-ColorSubEffect_Full64KLUT), \" B)\"",
        "",
        "; ---------------------------------------------------------",
        "; Split-Channel (BG10 + R5) Tables in ONE FastROM Bank $6D ($ED:8000..$ED:CA3F)",
        "; 9 phases x (2,048 B BG10 + 64 B R5) = 19,008 B ($4A40 B).",
        "; ---------------------------------------------------------",
        f"org ${LUT_BASE_SNES:06X} ; @manifest-org-bank=${LUT_PHYS_BANK:02X}",
        "ColorSubLut_TablesStart:",
        "",
    ])

    for idx, (b_sub, g_sub, r_sub) in enumerate(phases):
        bg10, r5 = build_split_phase_tables(b_sub, g_sub, r_sub)
        # Exhaustive 32,768-input bit-exact verification for every phase during generation
        ref_hour = hour_to_phase.index(idx)
        for c in range(0x8000):
            got = bg10[(c >> 5) & 0x03FF] | r5[c & 0x1F]
            exp = compute_vanilla_colorsub(c, ref_hour)
            if got != exp:
                raise AssertionError(
                    f"Split LUT mismatch phase={idx} h={ref_hour} c=${c:04X}: got=${got:04X} != exp=${exp:04X}"
                )

        bg_lbl = f"ColorSubLut_Phase{idx}_BG10"
        r5_lbl = f"ColorSubLut_Phase{idx}_R5"
        lines.extend([
            f"; Phase {idx}: sub=(B=${b_sub:04X}, G=${g_sub:04X}, R=${r_sub:04X}) — BG10 (2,048 B) + R5 (64 B)",
            f"{bg_lbl}:",
        ])
        for row in range(0, BG10_WORDS, 16):
            words = ",".join(f"${bg10[k]:04X}" for k in range(row, row + 16))
            lines.append(f"  dw {words}")
        lines.extend([
            f"assert pc()-{bg_lbl} == ${BG10_BYTES:04X}, \"{bg_lbl} must fill exact {BG10_BYTES} B\"",
            f"{r5_lbl}:",
        ])
        for row in range(0, R5_WORDS, 16):
            words = ",".join(f"${r5[k]:04X}" for k in range(row, row + 16))
            lines.append(f"  dw {words}")
        lines.extend([
            f"assert pc()-{r5_lbl} == ${R5_BYTES:04X}, \"{r5_lbl} must fill exact {R5_BYTES} B\"",
            "",
        ])

    lines.extend([
        "ColorSubLut_TablesEnd:",
        f"assert pc()-ColorSubLut_TablesStart == ${TOTAL_LUT_BYTES:04X}, \"ColorSub Split LUT must be exact {TOTAL_LUT_BYTES} B\"",
        f"assert pc() <= ${LUT_LIMIT_SNES:06X}, \"ColorSub Split LUT exceeded $ED8000-$EDCAFF\"",
        "print \"Bank6D ColorSub Split LUT End:    \", pc, \" (used \", dec(ColorSubLut_TablesEnd-ColorSubLut_TablesStart), \" B)\"",
        "",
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
        print(f"OK: {OUT_PATH} matches generator output ({len(rendered)} bytes, {TOTAL_LUT_BYTES} B ROM LUT)")
        return 0

    OUT_PATH.write_text(rendered, encoding="utf-8")
    print(f"Wrote {OUT_PATH} ({len(rendered)} bytes, {TOTAL_LUT_BYTES} B ROM LUT)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

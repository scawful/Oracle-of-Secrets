#!/usr/bin/env python3
"""Deterministic Extra Masks (#7-#9) 4BPP sheet & SP-7 palette packer.

Reads Data/extra_mask_roster.json and packs 3 custom Transformation Masks into
free LoROM Banks $7B, $7C, and $7D (strictly disjoint from Wardrobe $75..$7A/$FE..$FF,
53c66521 $6E..$74, sibling col-21 $69:C000..$69:FFFF, and Bank $55):
  - Bank $7B: Stalfos Mask      (CurrentMask = $0B, BoundMask = $07)
  - Bank $7C: Frog Mask         (CurrentMask = $0C, BoundMask = $08)
  - Bank $7D: Fierce Deity Mask (CurrentMask = $0D, BoundMask = $09)

Per-bank layout ($XX:8000..$XX:FFFF):
  - $XX:8000..$XX:EFFF ($7000 B = 28,672 B): full 4BPP Link graphics sheet
  - $XX:F000..$XX:F01F ($0020 B = 32 B): SP-7 palette (word 0 = $0000 + 15 BGR555)
  - $XX:F020..$XX:FFFF ($0FE0 B = 4,064 B): zeroed tail

Outputs:
  - Core/Generated/extra_masks/<id:02d>_<slug>.4bpp   (3 x 28,672 B)
  - Core/Generated/extra_mask_sheets.asm              (Asar include with assertions)
"""
from __future__ import annotations

import argparse
import hashlib
import json
import struct
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_ROSTER = REPO_ROOT / "Data/extra_mask_roster.json"
DEFAULT_ASM_OUT = REPO_ROOT / "Core/Generated/extra_mask_sheets.asm"
DEFAULT_BIN_DIR = REPO_ROOT / "Core/Generated/extra_masks"

LINK_SHEET_BYTES = 0x7000  # 28,672 bytes
PAL_RAW_BYTES = 30         # 15 BGR555 words (indices 1..15)
PAL_PREFIXED_BYTES = 32    # word 0 = $0000 + 15 BGR555 words
TAIL_ZERO_BYTES = 0x8000 - LINK_SHEET_BYTES - PAL_PREFIXED_BYTES  # $0FE0
EXPECTED_MASK_COUNT = 3
EXPECTED_BANKS = (0x7B, 0x7C, 0x7D)
RESERVED_BANKS = frozenset({
    0x55,
    0x6C,
    0x6E, 0x6F, 0x70, 0x71, 0x72, 0x73, 0x74,
    0x75, 0x76, 0x77, 0x78, 0x79, 0x7A,
    0x7E, 0x7F,
    0xFE, 0xFF,
})


def _parse_int(val: Any) -> int:
    if isinstance(val, int):
        return val
    if isinstance(val, str):
        return int(val, 0)
    raise ValueError(f"Expected int or hex string, got {val!r}")


def parse_zspr_mask(data: bytes, source_label: str) -> tuple[bytes, list[int]]:
    """Parse an ALTTP v1 Link .zspr -> (28 KiB 4BPP sheet, 16-word SP-7 palette with word 0 = $0000)."""
    if len(data) < 29 or data[0:4] != b"ZSPR":
        raise ValueError(f"{source_label}: invalid ZSPR magic")
    version = data[4]
    if version != 1:
        raise ValueError(f"{source_label}: unsupported ZSPR version {version}")
    gfx_off, gfx_len, pal_off, pal_len, sprite_type = struct.unpack_from("<IHIHH", data, 9)
    if sprite_type != 1:
        raise ValueError(f"{source_label}: expected Link sprite type 1, got {sprite_type}")
    if gfx_len != LINK_SHEET_BYTES:
        raise ValueError(
            f"{source_label}: expected gfx_len=0x{LINK_SHEET_BYTES:X}, got 0x{gfx_len:X}"
        )
    if gfx_off + gfx_len > len(data):
        raise ValueError(f"{source_label}: truncated gfx payload")
    if pal_len < PAL_RAW_BYTES or pal_off + PAL_RAW_BYTES > len(data):
        raise ValueError(f"{source_label}: truncated palette payload (pal_len=0x{pal_len:X})")

    gfx = data[gfx_off : gfx_off + gfx_len]
    raw_pal = data[pal_off : pal_off + PAL_RAW_BYTES]
    words = [w & 0x7FFF for w in struct.unpack("<15H", raw_pal)]
    return gfx, [0x0000, *words]


def load_roster(roster_path: Path) -> dict[str, Any]:
    roster = json.loads(roster_path.read_text(encoding="utf-8"))
    masks = roster.get("masks", [])
    if len(masks) != EXPECTED_MASK_COUNT:
        raise ValueError(f"Expected {EXPECTED_MASK_COUNT} extra masks, found {len(masks)}")

    seen_slugs: set[str] = set()
    seen_banks: set[int] = set()
    for idx, entry in enumerate(masks):
        mid = entry["id"]
        if mid != idx + 1:
            raise ValueError(f"Mask id mismatch: expected {idx + 1}, got {mid}")
        slug = entry["slug"]
        if slug in seen_slugs or not slug.replace("_", "").isalnum():
            raise ValueError(f"Invalid or duplicate slug: {slug!r}")
        seen_slugs.add(slug)

        bank = _parse_int(entry["bank"])
        if bank in seen_banks:
            raise ValueError(f"Duplicate bank ${bank:02X}")
        seen_banks.add(bank)
        if bank in RESERVED_BANKS:
            raise ValueError(f"Mask {mid} touches reserved bank ${bank:02X}")
        if bank != EXPECTED_BANKS[idx]:
            raise ValueError(
                f"Mask {mid} expected bank ${EXPECTED_BANKS[idx]:02X}, got ${bank:02X}"
            )
    return roster


def extract_mask_payload(entry: dict[str, Any]) -> tuple[bytes, list[int]]:
    if entry.get("source_kind") != "zspr":
        raise ValueError(f"Unsupported source_kind {entry.get('source_kind')!r} for {entry['slug']}")
    src_path = Path(entry["source_path"])
    if not src_path.is_file():
        raise FileNotFoundError(f"Missing ZSPR source for {entry['slug']}: {src_path}")
    return parse_zspr_mask(src_path.read_bytes(), str(src_path))


def render_asm(roster: dict[str, Any], extracted: dict[int, tuple[bytes, list[int]]]) -> str:
    pal_off = _parse_int(roster["palette_offset_in_bank"])
    masks = roster["masks"]

    lines: list[str] = [
        "; ==============================================================================",
        "; Auto-generated by Scripts/Generate/pack_extra_mask_sheets.py",
        "; Source of truth: Data/extra_mask_roster.json",
        "; DO NOT EDIT BY HAND.",
        ";",
        "; Packs 3 Extra Transformation Masks (#7 Stalfos, #8 Frog, #9 Fierce Deity)",
        "; into dedicated Banks $7B, $7C, $7D:",
        ";   $XX:8000..$XX:EFFF ($7000 B) -> Full 28 KiB 4BPP Link graphics sheet",
        f";   $XX:{pal_off:04X}..$XX:{pal_off + 0x1F:04X} ($0020 B) -> SP-7 palette (word 0 = $0000 + 15 BGR555)",
        f";   $XX:{pal_off + 0x20:04X}..$XX:FFFF ($0FE0 B) -> Zeroed tail",
        "; Banks $6E..$74, $75..$7A, $FE..$FF, and $55 remain completely untouched.",
        "; ==============================================================================",
        "",
        "!EXTRA_MASK_SHEETS_DEFINED = 1",
        f"!EXTRA_MASK_PAL_OFFSET     = ${pal_off:04X}",
        "",
        "pushpc",
    ]

    for entry in masks:
        mid = entry["id"]
        slug = entry["slug"]
        name = entry["name"]
        bank = _parse_int(entry["bank"])
        pc_off = (bank & 0x7F) * 0x8000
        gfx, pal_words = extracted[mid]
        gfx_sha = hashlib.sha256(gfx).hexdigest()[:16]
        bin_rel = f"extra_masks/{mid:02d}_{slug}.4bpp"
        row0 = ", ".join(f"${w:04X}" for w in pal_words[:8])
        row1 = ", ".join(f"${w:04X}" for w in pal_words[8:])

        lines.extend(
            [
                "",
                f"; Extra Mask #{mid}: {name} (Bank ${bank:02X}, PC 0x{pc_off:06X}, gfx sha256:{gfx_sha})",
                f"org ${bank:02X}8000 ; @manifest-org-bank=${bank:02X}",
                f"ExtraMaskSheet_{mid:02d}_{slug}:",
                f'  incbin "{bin_rel}"',
                f'assert pc() == ${bank:02X}{0x8000 + LINK_SHEET_BYTES:04X}, "Extra Mask {mid:02d} sheet must be $7000 bytes"',
                f"ExtraMaskPal_{mid:02d}_{slug}:",
                f"  ; SP-7 palette (${bank:02X}:{pal_off:04X}, word 0 = $0000 prefix)",
                f"  dw {row0}",
                f"  dw {row1}",
                f'assert pc() == ${bank:02X}{pal_off + PAL_PREFIXED_BYTES:04X}, "Extra Mask {mid:02d} palette must be $0020 bytes"',
                f"ExtraMaskTail_{mid:02d}_{slug}:",
                f"  fillbyte $00 : fill ${TAIL_ZERO_BYTES:04X}",
            ]
        )

    lines.extend(["", "pullpc", ""])
    return "\n".join(lines)


def build_or_check(
    roster_path: Path,
    asm_out: Path,
    bin_dir: Path,
    check: bool,
) -> int:
    roster = load_roster(roster_path)
    masks = roster["masks"]

    extracted: dict[int, tuple[bytes, list[int]]] = {}
    expected_files: set[str] = set()
    for entry in masks:
        mid = entry["id"]
        extracted[mid] = extract_mask_payload(entry)
        expected_files.add(f"{mid:02d}_{entry['slug']}.4bpp")

    asm_text = render_asm(roster, extracted)

    if check:
        errors: list[str] = []
        if not asm_out.is_file():
            errors.append(f"Missing generated ASM: {asm_out}")
        elif asm_out.read_text(encoding="utf-8") != asm_text:
            errors.append(f"Stale generated ASM: {asm_out}")

        if bin_dir.is_dir():
            for existing in sorted(bin_dir.glob("*.4bpp")):
                if existing.name not in expected_files:
                    errors.append(f"Unexpected stale 4BPP sheet: {existing}")

        for entry in masks:
            mid = entry["id"]
            slug = entry["slug"]
            expected_gfx, _ = extracted[mid]
            bin_path = bin_dir / f"{mid:02d}_{slug}.4bpp"
            if not bin_path.is_file():
                errors.append(f"Missing generated 4BPP sheet: {bin_path}")
            else:
                actual = bin_path.read_bytes()
                if len(actual) != LINK_SHEET_BYTES:
                    errors.append(
                        f"Wrong size for {bin_path}: {len(actual)} != {LINK_SHEET_BYTES}"
                    )
                elif actual != expected_gfx:
                    errors.append(f"Byte mismatch for {bin_path}")

        if errors:
            for err in errors:
                print(f"[!] {err}", file=sys.stderr)
            return 1
        print(
            "[+] Extra Mask sheets & SP-7 palettes verified (3 banks $7B..$7D, deterministic)."
        )
        return 0

    bin_dir.mkdir(parents=True, exist_ok=True)
    for existing in sorted(bin_dir.glob("*.4bpp")):
        if existing.name not in expected_files:
            existing.unlink()

    for entry in masks:
        mid = entry["id"]
        slug = entry["slug"]
        gfx, _ = extracted[mid]
        (bin_dir / f"{mid:02d}_{slug}.4bpp").write_bytes(gfx)

    asm_out.parent.mkdir(parents=True, exist_ok=True)
    asm_out.write_text(asm_text, encoding="utf-8")
    print(
        f"[+] Packed {len(extracted)} Extra Mask sheets into {bin_dir} and {asm_out} "
        "(Banks $7B, $7C, $7D)."
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--roster", type=Path, default=DEFAULT_ROSTER)
    parser.add_argument("--asm-out", type=Path, default=DEFAULT_ASM_OUT)
    parser.add_argument("--bin-dir", type=Path, default=DEFAULT_BIN_DIR)
    parser.add_argument("--check", action="store_true", help="Verify generated outputs without writing")
    args = parser.parse_args(argv)
    return build_or_check(args.roster, args.asm_out, args.bin_dir, check=args.check)


if __name__ == "__main__":
    raise SystemExit(main())

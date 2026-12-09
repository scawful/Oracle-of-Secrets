#!/usr/bin/env python3
"""Deterministic Wardrobe 4BPP sheet & SP-7 palette packer.

Reads Data/wardrobe_roster.json and packs 5 custom Human Link outfits into
free LoROM/FastROM Banks $75, $77, $78, $7A and $FF (Banks $76, $79, $FE freed 2026-12-08):
  - $XX:8000..$XX:EFFF (28,672 B = $7000): full 4BPP Link graphics sheet
  - $XX:F000..$XX:F01F (32 B): Green Mail SP-7 palette (word 0 = $0000 + 15 BGR555)
  - $XX:F020..$XX:F03F (32 B): Blue Mail  SP-7 palette (word 0 = $0000 + 15 BGR555)
  - $XX:F040..$XX:F05F (32 B): Red Mail   SP-7 palette (word 0 = $0000 + 15 BGR555)

Slot 0 ("MINISH LINK", Bank $10) uses the default Minish Cap Link sheet and
vanilla SP-7 palettes (0 extra banks). Bank $6E, Banks $6F..$74, Banks $7B..$7D
(reserved for future Masks #7-#9), and Bank $55 remain untouched.

Outputs:
  - Core/Generated/wardrobe/<id:02d>_<slug>.4bpp   (5 x 28,672 B)
  - Core/Generated/wardrobe_sheets.asm             (Asar include with assertions)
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
DEFAULT_ROSTER = REPO_ROOT / "Data/wardrobe_roster.json"
DEFAULT_ASM_OUT = REPO_ROOT / "Core/Generated/wardrobe_sheets.asm"
DEFAULT_BIN_DIR = REPO_ROOT / "Core/Generated/wardrobe"

LINK_SHEET_BYTES = 0x7000  # 28,672 bytes (28x8 16x16 4BPP Link cells)
MAIL_PAL_RAW_BYTES = 30    # 15 BGR555 words per mail tier (indices 1..15)
MAIL_TIERS = ("Green", "Blue", "Red")
ALLOWED_MENU_CHARS = set("ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789 .:-")
EXPECTED_OUTFIT_COUNT = 6
EXPECTED_CUSTOM_BANKS = (0x75, 0x77, 0x78, 0x7A, 0xFF)
RESERVED_BANKS = frozenset({
    0x55,
    0x6E, 0x6F, 0x70, 0x71, 0x72, 0x73, 0x74,
    0x7B, 0x7C, 0x7D, 0x7E, 0x7F,
})


def _parse_int(val: Any) -> int:
    if isinstance(val, int):
        return val
    if isinstance(val, str):
        return int(val, 0)
    raise ValueError(f"Expected int or hex string, got {val!r}")


def parse_zspr(data: bytes, source_label: str) -> tuple[bytes, list[list[int]]]:
    """Parse an ALTTP .zspr file -> (28 KiB 4BPP sheet, [green16, blue16, red16])."""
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
    if pal_len < 3 * MAIL_PAL_RAW_BYTES or pal_off + 3 * MAIL_PAL_RAW_BYTES > len(data):
        raise ValueError(f"{source_label}: truncated palette payload (pal_len=0x{pal_len:X})")

    gfx = data[gfx_off : gfx_off + gfx_len]
    palettes: list[list[int]] = []
    for tier_idx in range(3):
        raw = data[
            pal_off + tier_idx * MAIL_PAL_RAW_BYTES : pal_off + (tier_idx + 1) * MAIL_PAL_RAW_BYTES
        ]
        words = [w & 0x7FFF for w in struct.unpack("<15H", raw)]
        palettes.append([0x0000, *words])
    return gfx, palettes


def parse_vanilla_rom(
    data: bytes, gfx_off: int, gfx_len: int, pal_off: int, source_label: str
) -> tuple[bytes, list[list[int]]]:
    """Extract vanilla Link 4BPP sheet & 3 Mail SP-7 palettes from unheadered zelda3.sfc."""
    if gfx_len != LINK_SHEET_BYTES:
        raise ValueError(f"{source_label}: expected gfx_len=0x{LINK_SHEET_BYTES:X}, got 0x{gfx_len:X}")
    if gfx_off + gfx_len > len(data):
        raise ValueError(f"{source_label}: truncated ROM gfx slice")
    if pal_off + 3 * MAIL_PAL_RAW_BYTES > len(data):
        raise ValueError(f"{source_label}: truncated ROM palette slice")

    gfx = data[gfx_off : gfx_off + gfx_len]
    palettes: list[list[int]] = []
    for tier_idx in range(3):
        raw = data[
            pal_off + tier_idx * MAIL_PAL_RAW_BYTES : pal_off + (tier_idx + 1) * MAIL_PAL_RAW_BYTES
        ]
        words = [w & 0x7FFF for w in struct.unpack("<15H", raw)]
        palettes.append([0x0000, *words])
    return gfx, palettes


def load_roster(roster_path: Path) -> dict[str, Any]:
    roster = json.loads(roster_path.read_text(encoding="utf-8"))
    outfits = roster.get("outfits", [])
    if len(outfits) != EXPECTED_OUTFIT_COUNT:
        raise ValueError(f"Expected {EXPECTED_OUTFIT_COUNT} Wardrobe outfits, found {len(outfits)}")

    seen_slugs: set[str] = set()
    seen_banks: set[int] = set()
    for idx, entry in enumerate(outfits):
        oid = entry["id"]
        if oid != idx:
            raise ValueError(f"Outfit index mismatch: expected {idx}, got {oid}")
        slug = entry["slug"]
        if slug in seen_slugs or not slug.replace("_", "").isalnum():
            raise ValueError(f"Invalid or duplicate slug: {slug!r}")
        seen_slugs.add(slug)

        name = entry["name"]
        if not (1 <= len(name) <= 16) or any(ch not in ALLOWED_MENU_CHARS for ch in name):
            raise ValueError(f"Outfit {oid} name {name!r} incompatible with BG3 menu font")

        bank = _parse_int(entry["bank"])
        if bank in seen_banks:
            raise ValueError(f"Duplicate bank ${bank:02X}")
        seen_banks.add(bank)
        if bank in RESERVED_BANKS:
            raise ValueError(f"Outfit {oid} touches reserved bank ${bank:02X}")

        if idx == 0:
            if entry["source_kind"] != "default" or bank != 0x10:
                raise ValueError("Slot 0 must be default Bank $10")
        else:
            expected_bank = EXPECTED_CUSTOM_BANKS[idx - 1]
            if bank != expected_bank:
                raise ValueError(
                    f"Slot {idx} expected bank ${expected_bank:02X}, got ${bank:02X}"
                )
    return roster


def extract_outfit_payload(entry: dict[str, Any]) -> tuple[bytes, list[list[int]]]:
    kind = entry["source_kind"]
    src_path = Path(entry["source_path"])
    if not src_path.is_file():
        raise FileNotFoundError(f"Missing outfit source for {entry['slug']}: {src_path}")
    raw = src_path.read_bytes()
    if kind == "zspr":
        return parse_zspr(raw, str(src_path))
    if kind == "vanilla_rom":
        return parse_vanilla_rom(
            raw,
            _parse_int(entry["gfx_pc_offset"]),
            _parse_int(entry["gfx_length"]),
            _parse_int(entry["palette_pc_offset"]),
            str(src_path),
        )
    raise ValueError(f"Unsupported source_kind {kind!r} for {entry['slug']}")


def render_asm(roster: dict[str, Any], extracted: dict[int, tuple[bytes, list[list[int]]]]) -> str:
    pal_off = _parse_int(roster["palette_offset_in_bank"])
    outfits = roster["outfits"]
    bank_list = ", ".join(f"${_parse_int(e['bank']):02X}" for e in outfits[1:])

    lines: list[str] = [
        "; ==============================================================================",
        "; Auto-generated by Scripts/Generate/pack_wardrobe_sheets.py",
        "; Source of truth: Data/wardrobe_roster.json",
        "; DO NOT EDIT BY HAND.",
        ";",
        f"; Packs {len(outfits) - 1} custom Human Link outfits into Banks {bank_list}:",
        ";   $XX:8000..$XX:EFFF ($7000 B) -> Full 28 KiB 4BPP Link graphics sheet",
        f";   $XX:{pal_off:04X}..$XX:{pal_off + 0x1F:04X} ($0020 B) -> Green Mail SP-7 palette (word 0 = $0000)",
        f";   $XX:{pal_off + 0x20:04X}..$XX:{pal_off + 0x3F:04X} ($0020 B) -> Blue Mail  SP-7 palette (word 0 = $0000)",
        f";   $XX:{pal_off + 0x40:04X}..$XX:{pal_off + 0x5F:04X} ($0020 B) -> Red Mail   SP-7 palette (word 0 = $0000)",
        "; Slot 0 (MINISH LINK) uses default Bank $10 (0 extra banks).",
        "; Banks $6E..$74, $7B..$7D (reserved Masks #7-#9), and Bank $55 remain untouched.",
        "; ==============================================================================",
        "",
        "!WARDROBE_SHEETS_DEFINED = 1",
        f"!WARDROBE_OUTFIT_COUNT   = {len(outfits)}",
        f"!WARDROBE_PAL_OFFSET     = ${pal_off:04X}",
        "",
        "pushpc",
    ]

    for entry in outfits:
        oid = entry["id"]
        if oid == 0:
            continue
        slug = entry["slug"]
        name = entry["name"]
        bank = _parse_int(entry["bank"])
        pc_off = (bank & 0x7F) * 0x8000
        gfx, pals = extracted[oid]
        gfx_sha = hashlib.sha256(gfx).hexdigest()[:16]
        bin_rel = f"wardrobe/{oid:02d}_{slug}.4bpp"

        lines.extend(
            [
                "",
                f"; Slot {oid:02d}: {name} (Bank ${bank:02X}, PC 0x{pc_off:06X}, gfx sha256:{gfx_sha})",
                f"org ${bank:02X}8000 ; @manifest-org-bank=${bank:02X}",
                f"WardrobeSheet_{oid:02d}_{slug}:",
                f'  incbin "{bin_rel}"',
                f'assert pc() == ${bank:02X}{0x8000 + LINK_SHEET_BYTES:04X}, "Wardrobe slot {oid:02d} sheet must be $7000 bytes"',
                f"WardrobePal_{oid:02d}_{slug}:",
            ]
        )
        for tier_idx, tier_name in enumerate(MAIL_TIERS):
            words = pals[tier_idx]
            row0 = ", ".join(f"${w:04X}" for w in words[:8])
            row1 = ", ".join(f"${w:04X}" for w in words[8:])
            lines.append(f"  ; {tier_name} Mail SP-7 (${bank:02X}:{pal_off + tier_idx * 0x20:04X})")
            lines.append(f"  dw {row0}")
            lines.append(f"  dw {row1}")
        lines.append(
            f'assert pc() == ${bank:02X}{pal_off + 0x60:04X}, "Wardrobe slot {oid:02d} palettes must be $0060 bytes"'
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
    outfits = roster["outfits"]

    extracted: dict[int, tuple[bytes, list[list[int]]]] = {}
    expected_files: set[str] = set()
    for entry in outfits:
        oid = entry["id"]
        if oid == 0:
            continue
        extracted[oid] = extract_outfit_payload(entry)
        expected_files.add(f"{oid:02d}_{entry['slug']}.4bpp")

    asm_text = render_asm(roster, extracted)
    bank_summary = "$75, $77, $78, $7A, $FF"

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

        for entry in outfits:
            oid = entry["id"]
            if oid == 0:
                continue
            slug = entry["slug"]
            expected_gfx, _ = extracted[oid]
            bin_path = bin_dir / f"{oid:02d}_{slug}.4bpp"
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
            f"[+] Wardrobe sheets & palettes verified ({len(extracted)} custom banks "
            f"{bank_summary}, deterministic)."
        )
        return 0

    bin_dir.mkdir(parents=True, exist_ok=True)
    for existing in sorted(bin_dir.glob("*.4bpp")):
        if existing.name not in expected_files:
            existing.unlink()

    for entry in outfits:
        oid = entry["id"]
        if oid == 0:
            continue
        slug = entry["slug"]
        gfx, _ = extracted[oid]
        (bin_dir / f"{oid:02d}_{slug}.4bpp").write_bytes(gfx)

    asm_out.parent.mkdir(parents=True, exist_ok=True)
    asm_out.write_text(asm_text, encoding="utf-8")
    print(
        f"[+] Packed {len(extracted)} Wardrobe outfits into {bin_dir} and {asm_out} "
        f"(Banks {bank_summary})."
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

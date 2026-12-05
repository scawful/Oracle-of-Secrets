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
  - For Fierce Deity ($7D):
      $7D:F020..$7D:F31F ($0300 B): Double Helix Sword 4BPP (24 tiles -> GFX_SWORD $7E9000)
      $7D:F320..$7D:F325 ($0006 B): Double Helix Sword SP-5 C9..C11 palette (3 words)
      $7D:F326..$7D:F33F ($001A B): alignment pad
      $7D:F340..$7D:F4BF ($0180 B): Double Helix Crescent Beam & Astral Tempest 4BPP VFX
      $7D:F4C0..$7D:FFFF ($0B40 B): zeroed tail
  - For Stalfos/Frog ($7B/$7C):
      $XX:F020..$XX:FFFF ($0FE0 B = 4,064 B): zeroed tail

Outputs:
  - Core/Generated/extra_masks/<id:02d>_<slug>.4bpp   (3 x 28,672 B)
  - Core/Generated/extra_masks/03_fierce_deity_sword.4bpp (768 B)
  - Core/Generated/extra_masks/03_fierce_deity_vfx.4bpp   (384 B)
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
GEN_DIR = Path(__file__).resolve().parent
if str(GEN_DIR) not in sys.path:
    sys.path.insert(0, str(GEN_DIR))

import build_goron_link_art as goron_art  # noqa: E402
import build_mc_fierce_deity as fd_art  # noqa: E402
import build_mc_masks_art as mc_masks_art  # noqa: E402

DEFAULT_ROSTER = REPO_ROOT / "Data/extra_mask_roster.json"
DEFAULT_ASM_OUT = REPO_ROOT / "Core/Generated/extra_mask_sheets.asm"
DEFAULT_BIN_DIR = REPO_ROOT / "Core/Generated/extra_masks"

LINK_SHEET_BYTES = 0x7000  # 28,672 bytes
PAL_RAW_BYTES = 30         # 15 BGR555 words (indices 1..15)
PAL_PREFIXED_BYTES = 32    # word 0 = $0000 + 15 BGR555 words
TAIL_ZERO_BYTES = 0x8000 - LINK_SHEET_BYTES - PAL_PREFIXED_BYTES  # $0FE0
FD_SWORD_BYTES = 0x0300    # 768 bytes (24 tiles)
FD_SWORD_PAL_BYTES = 6     # 3 BGR555 words (SP-5 C9..C11)
FD_PAD_BYTES = 0x1A        # aligns VFX to $7D:F340
FD_VFX_BYTES = 0x0180      # 384 bytes (12 tiles: CrescentR + TempestArc + Props)
FD_TAIL_ZERO_BYTES = (
    TAIL_ZERO_BYTES - FD_SWORD_BYTES - FD_SWORD_PAL_BYTES - FD_PAD_BYTES - FD_VFX_BYTES
)  # $0B40 = 2,880 B
assert FD_TAIL_ZERO_BYTES == 0x0B40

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


def _resolve_repo_path(raw_path: str) -> Path:
    p = Path(raw_path)
    return p if p.is_absolute() else (REPO_ROOT / p)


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


def _load_committed_pal_from_asm(asm_path: Path, slug_label: str) -> list[int]:
    """Read existing 16-word ExtraMaskPal_<id>_<slug> table from generated ASM."""
    import re

    text = asm_path.read_text(encoding="utf-8")
    m = re.search(
        rf"^{re.escape(slug_label)}:\n(?:  ;[^\n]*\n)?((?:  dw [^\n]+\n)+)",
        text,
        re.MULTILINE,
    )
    if not m:
        raise ValueError(f"Could not find {slug_label} in {asm_path}")
    words = [int(h, 16) for h in re.findall(r"\$([0-9A-Fa-f]{4})", m.group(1))]
    if len(words) != 16:
        raise ValueError(f"Expected 16 words in {slug_label}, got {len(words)}")
    return words


def extract_mask_payload(
    entry: dict[str, Any],
    *,
    preserve_missing_zspr: bool = False,
    bin_dir: Path = DEFAULT_BIN_DIR,
    asm_out: Path = DEFAULT_ASM_OUT,
) -> dict[str, Any]:
    kind = entry.get("source_kind")
    if kind == "zspr":
        src_path = _resolve_repo_path(entry["source_path"])
        if not src_path.is_file():
            if preserve_missing_zspr:
                mid = entry["id"]
                slug = entry["slug"]
                existing_bin = bin_dir / f"{mid:02d}_{slug}.4bpp"
                if existing_bin.is_file() and asm_out.is_file():
                    gfx = existing_bin.read_bytes()
                    if len(gfx) != LINK_SHEET_BYTES:
                        raise ValueError(f"Committed 4BPP size mismatch: {existing_bin}")
                    pal_words = _load_committed_pal_from_asm(
                        asm_out, f"ExtraMaskPal_{mid:02d}_{slug}"
                    )
                    return {
                        "gfx": gfx,
                        "pal": pal_words,
                        "sword_gfx": None,
                        "sword_pal": None,
                        "vfx_gfx": None,
                    }
            raise FileNotFoundError(f"Missing ZSPR source for {entry['slug']}: {src_path}")
        gfx, pal_words = parse_zspr_mask(src_path.read_bytes(), str(src_path))
        return {"gfx": gfx, "pal": pal_words, "sword_gfx": None, "sword_pal": None, "vfx_gfx": None}

    if kind == "mc_goron":
        src_path = _resolve_repo_path(entry["source_path"])
        if not src_path.is_file():
            raise FileNotFoundError(f"Missing MC Goron sheet: {src_path}")
        gfx = src_path.read_bytes()
        if len(gfx) != LINK_SHEET_BYTES:
            raise ValueError(f"MC Goron sheet size mismatch: {src_path}")
        return {
            "gfx": gfx,
            "pal": list(goron_art.GORON_SP7_WORDS),
            "sword_gfx": None,
            "sword_pal": None,
            "vfx_gfx": None,
            "omit_tail_fill": True,
        }

    if kind == "mc_frog":
        src_path = _resolve_repo_path(entry["source_path"])
        if not src_path.is_file():
            raise FileNotFoundError(f"Missing MC Frog sheet: {src_path}")
        gfx = src_path.read_bytes()
        if len(gfx) != LINK_SHEET_BYTES:
            raise ValueError(f"MC Frog sheet size mismatch: {src_path}")
        return {
            "gfx": gfx,
            "pal": list(mc_masks_art.FROG_SP7_PALETTE),
            "sword_gfx": None,
            "sword_pal": None,
            "vfx_gfx": None,
            "omit_tail_fill": True,
            "tail_owner": "Abyss GBC Jabu stream segment (Scripts/Generate/gen_abyss_gbc.py BANK7C_*)",
        }

    if kind == "mc_fierce_deity":
        src_path = _resolve_repo_path(entry["source_path"])
        sword_path = _resolve_repo_path(entry["sword_path"])
        vfx_path = _resolve_repo_path(entry["vfx_path"])
        for label, path, exp_len in (
            ("sheet", src_path, LINK_SHEET_BYTES),
            ("sword", sword_path, FD_SWORD_BYTES),
            ("vfx", vfx_path, FD_VFX_BYTES),
        ):
            if not path.is_file():
                raise FileNotFoundError(f"Missing MC Fierce Deity {label}: {path}")
            if len(path.read_bytes()) != exp_len:
                raise ValueError(f"MC Fierce Deity {label} size mismatch: {path}")
        return {
            "gfx": src_path.read_bytes(),
            "pal": list(fd_art.FD_SP7_PALETTE),
            "sword_gfx": sword_path.read_bytes(),
            "sword_pal": list(fd_art.FD_SWORD_SP5_WORDS),
            "vfx_gfx": vfx_path.read_bytes(),
            "omit_tail_fill": True,
            "tail_owner": "Abyss GBC Jabu stream segment (Scripts/Generate/gen_abyss_gbc.py BANK7D_*)",
        }

    raise ValueError(f"Unsupported source_kind {kind!r} for {entry['slug']}")


def render_asm(roster: dict[str, Any], extracted: dict[int, dict[str, Any]]) -> str:
    pal_off = _parse_int(roster["palette_offset_in_bank"])
    masks = roster["masks"]

    lines: list[str] = [
        "; ==============================================================================",
        "; Auto-generated by Scripts/Generate/pack_extra_mask_sheets.py",
        "; Source of truth: Data/extra_mask_roster.json",
        "; DO NOT EDIT BY HAND.",
        ";",
        "; Packs 3 Extra Transformation Masks (#7 Goron, #8 Frog, #9 MC Fierce Deity)",
        "; into dedicated Banks $7B, $7C, $7D:",
        ";   $XX:8000..$XX:EFFF ($7000 B) -> Full 28 KiB 4BPP Link graphics sheet",
        f";   $XX:{pal_off:04X}..$XX:{pal_off + 0x1F:04X} ($0020 B) -> SP-7 palette (word 0 = $0000 + 15 BGR555)",
        ";   Bank $7B tail ($7B:F020..$7B:FFFF) -> Reserved for Masks/goron_mask.asm",
        ";   Bank $7C tail ($7C:F020..$7C:FFFF) -> Abyss GBC Jabu stream segment (gen_abyss_gbc.py)",
        ";   Bank $7D tail ($7D:F020..$7D:F4BF) -> Double Helix Sword (24t) + SP-5 Pal + VFX (12t)",
        ";   Bank $7D tail ($7D:F4C0..$7D:FFFF) -> Abyss GBC Jabu stream segment (gen_abyss_gbc.py)",
        "; Banks $6E..$74, $75..$7A, $FE..$FF, and $55 remain completely untouched.",
        "; ==============================================================================",
        "",
        "!EXTRA_MASK_SHEETS_DEFINED = 1",
        f"!EXTRA_MASK_PAL_OFFSET     = ${pal_off:04X}",
        "!FIERCE_DEITY_SWORD_DEFINED = 1",
        "",
        "pushpc",
    ]

    for entry in masks:
        mid = entry["id"]
        slug = entry["slug"]
        name = entry["name"]
        bank = _parse_int(entry["bank"])
        pc_off = (bank & 0x7F) * 0x8000
        payload = extracted[mid]
        gfx = payload["gfx"]
        pal_words = payload["pal"]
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
            ]
        )

        if payload["sword_gfx"] is not None:
            sw_rel = f"extra_masks/{mid:02d}_{slug}_sword.4bpp"
            vfx_rel = f"extra_masks/{mid:02d}_{slug}_vfx.4bpp"
            sw_pal = ", ".join(f"${w:04X}" for w in payload["sword_pal"])
            lines.extend(
                [
                    "FierceDeity_SwordGfx:",
                    f'  incbin "{sw_rel}"',
                    f'assert pc() == ${bank:02X}F320, "Fierce Deity Double Helix Sword must be $0300 bytes"',
                    "FierceDeity_SwordPal:",
                    f"  dw {sw_pal} ; SP-5 C9..C11 (Lunar Cyan-Silver + Astral Violet, zero shield bleed)",
                    f'assert pc() == ${bank:02X}F326, "Fierce Deity Sword palette must be 6 bytes"',
                    f"  fillbyte $00 : fill ${FD_PAD_BYTES:02X}",
                    "FierceDeity_VfxGfx:",
                    "FierceDeity_VfxCrescentR:",
                    f'  incbin "{vfx_rel}"',
                    f'assert pc() == ${bank:02X}F4C0, "Fierce Deity VFX pack must be $0180 bytes"',
                    f"FierceDeity_VfxTempestArc = ${bank:02X}F3C0",
                    f"FierceDeity_VfxProps      = ${bank:02X}F440",
                    f"ExtraMaskTail_{mid:02d}_{slug}:",
                ]
            )
            if payload.get("omit_tail_fill"):
                lines.append(
                    f"  ; ${bank:02X}:F4C0..${bank:02X}:FFFF (${FD_TAIL_ZERO_BYTES:04X} B) owned by {payload['tail_owner']}"
                )
            else:
                lines.append(f"  fillbyte $00 : fill ${FD_TAIL_ZERO_BYTES:04X}")
        elif payload.get("omit_tail_fill"):
            lines.extend(
                [
                    f"ExtraMaskTail_{mid:02d}_{slug}:",
                    f"  ; ${bank:02X}:F020..${bank:02X}:FFFF owned by {payload.get('tail_owner', 'Masks/goron_mask.asm')}",
                ]
            )
        else:
            lines.extend(
                [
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
    preserve_missing_zspr: bool = False,
) -> int:
    roster = load_roster(roster_path)
    masks = roster["masks"]

    extracted: dict[int, dict[str, Any]] = {}
    expected_bins: dict[str, bytes] = {}
    for entry in masks:
        mid = entry["id"]
        slug = entry["slug"]
        payload = extract_mask_payload(
            entry,
            preserve_missing_zspr=preserve_missing_zspr,
            bin_dir=bin_dir,
            asm_out=asm_out,
        )
        extracted[mid] = payload
        expected_bins[f"{mid:02d}_{slug}.4bpp"] = payload["gfx"]
        if payload["sword_gfx"] is not None:
            expected_bins[f"{mid:02d}_{slug}_sword.4bpp"] = payload["sword_gfx"]
            expected_bins[f"{mid:02d}_{slug}_vfx.4bpp"] = payload["vfx_gfx"]

    asm_text = render_asm(roster, extracted)

    if check:
        errors: list[str] = []
        if not asm_out.is_file():
            errors.append(f"Missing generated ASM: {asm_out}")
        elif asm_out.read_text(encoding="utf-8") != asm_text:
            errors.append(f"Stale generated ASM: {asm_out}")

        if bin_dir.is_dir():
            for existing in sorted(bin_dir.glob("*.4bpp")):
                if existing.name not in expected_bins:
                    errors.append(f"Unexpected stale 4BPP sheet: {existing}")

        for fname, expected_data in sorted(expected_bins.items()):
            bin_path = bin_dir / fname
            if not bin_path.is_file():
                errors.append(f"Missing generated 4BPP asset: {bin_path}")
            else:
                actual = bin_path.read_bytes()
                if actual != expected_data:
                    errors.append(f"Byte mismatch for {bin_path}")

        if errors:
            for err in errors:
                print(f"[!] {err}", file=sys.stderr)
            return 1
        print(
            "[+] Extra Mask sheets, SP-7 palettes & Fierce Deity Sword/VFX verified (Banks $7B..$7D, deterministic)."
        )
        return 0

    bin_dir.mkdir(parents=True, exist_ok=True)
    for existing in sorted(bin_dir.glob("*.4bpp")):
        if existing.name not in expected_bins:
            existing.unlink()

    for fname, data in sorted(expected_bins.items()):
        (bin_dir / fname).write_bytes(data)

    asm_out.parent.mkdir(parents=True, exist_ok=True)
    asm_out.write_text(asm_text, encoding="utf-8")
    print(
        f"[+] Packed {len(extracted)} Extra Mask sheets + Fierce Deity Double Helix Sword/VFX into {bin_dir} and {asm_out} "
        "(Banks $7B, $7C, $7D)."
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--roster", type=Path, default=DEFAULT_ROSTER)
    parser.add_argument("--asm-out", type=Path, default=DEFAULT_ASM_OUT)
    parser.add_argument("--bin-dir", type=Path, default=DEFAULT_BIN_DIR)
    parser.add_argument("--check", action="store_true", help="Verify generated outputs without writing")
    parser.add_argument(
        "--preserve-missing-zspr",
        action="store_true",
        help="Reuse committed 4BPP/palette when an external legacy .zspr path is unavailable",
    )
    args = parser.parse_args(argv)
    return build_or_check(
        args.roster,
        args.asm_out,
        args.bin_dir,
        check=args.check,
        preserve_missing_zspr=args.preserve_missing_zspr,
    )


if __name__ == "__main__":
    raise SystemExit(main())

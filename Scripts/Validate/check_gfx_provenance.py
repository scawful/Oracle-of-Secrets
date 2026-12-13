#!/usr/bin/env python3
"""Graphics provenance manifest validator, unknown-count ratchet, and literal matcher.

Manages Data/graphics/provenance.json (schema oracle.gfx_provenance.v1), which tracks
per-sheet, per-Tile8-range provenance strictly from evidence:
  - donor: literal canonical tile match with file, sha256, rect, and palette_map
  - vanilla: verified vanilla ALTTP tile match with sheet and vanilla_rom_sha256
  - custom_approved: explicitly approved custom art with approval reference
  - unknown: unverified tiles (acceptable; guessing is forbidden)

Validation and ratchet modes are pure-stdlib and read-only. Literal-match population
(--populate) reuses tile8_canonical_key and Yaze palette-strip detection from
Scripts/Validate/check_art_preview_gate.py without duplicating canonicalization logic.

Matching floor rules (also recorded under manifest["matching_rules"] by --populate):
  - Same-sheet exact vanilla (vanilla, match_method="exact"): identical 64-pixel tile at
    the same (global_sheet, tile_index); no floor (preserves vanilla blank/solid slots).
  - Cross-sheet exact vanilla (vanilla, match_method="exact"): bit-for-bit identical
    64-pixel 3bpp indices on another vanilla sheet 0..222 with no flip and no palette
    remapping. Excludes blank and solid tiles (>=2 distinct values) and requires >=8
    non-zero pixels (MIN_VANILLA_EXACT_DISTINCT_COLORS=2, MIN_DONOR_NONZERO_PIXELS=8).
    Exact index identity has zero flip/bijection degrees of freedom, so 2-color non-solid
    bevel/dither tiles qualify while sparse <8 px specks do not.
  - Canonical bijection (donor, and cross-sheet vanilla with match_method="canonical_bijection"):
    flip and/or palette-bijection matches require >=3 distinct values and >=8 non-zero
    pixels (MIN_DONOR_DISTINCT_COLORS=3, MIN_DONOR_NONZERO_PIXELS=8).

Portable donor paths emitted by --populate and resolved by --check-donor-hashes:
  repo-relative, $OOS_REFERENCE_LIBRARY/, $ORACLES_DISASM/, $OOS_THIRD_PARTY/,
  $OOS_AFS_PROJECT/, and ~/ (both $VAR/ and ${VAR}/ forms are accepted on resolution).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import sys
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
SCHEMA_ID = "oracle.gfx_provenance.v1"
BASELINE_SCHEMA_ID = "oracle.gfx_provenance_baseline.v1"
VALID_CLASSES = ("donor", "vanilla", "custom_approved", "unknown")
VALID_CLASSES_SET = frozenset(VALID_CLASSES)
VANILLA_MATCH_METHODS = frozenset({"exact", "canonical_bijection"})
MIN_DONOR_DISTINCT_COLORS = 3
MIN_VANILLA_EXACT_DISTINCT_COLORS = 2
MIN_DONOR_NONZERO_PIXELS = 8
VALID_MATCH_STRENGTHS = frozenset({"high", "medium"})
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
DEFAULT_MANIFEST_REL = Path("Data/graphics/provenance.json")
SOURCE_MANIFESTS = (
    "Data/graphics/source_sprite_sheets.json",
    "Data/graphics/dungeon_bg_sheets.json",
    "Data/graphics/snowpeak_sheet.json",
)


def parse_hex_int(value: Any) -> int:
    """Parse hex ('0x0F', '$0F') or decimal integers; reject booleans."""
    if isinstance(value, bool):
        raise ValueError(f"Boolean is not a valid integer: {value!r}")
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        s = value.strip()
        if s.startswith("$"):
            return int(s[1:], 16)
        return int(s, 0)
    raise ValueError(f"Expected int or hex string, got {type(value).__name__}: {value!r}")


def fmt_hex_byte(n: int) -> str:
    return f"0x{n:02X}"


def tile8_info_metrics(tile: tuple[int, ...]) -> tuple[int, int]:
    """Return (distinct_values, nonzero_pixels) for an 8x8 tile."""
    return len(set(tile)), sum(1 for px in tile if px != 0)


def tile8_has_min_donor_info(
    tile: tuple[int, ...],
    *,
    min_colors: int = MIN_DONOR_DISTINCT_COLORS,
    min_nonzero_pixels: int = MIN_DONOR_NONZERO_PIXELS,
) -> bool:
    """Return True if an 8x8 tile carries enough information for safe canonical matching."""
    distinct_values, nonzero_pixels = tile8_info_metrics(tile)
    return distinct_values >= min_colors and nonzero_pixels >= min_nonzero_pixels


def tile8_has_min_vanilla_exact_info(
    tile: tuple[int, ...],
    *,
    min_colors: int = MIN_VANILLA_EXACT_DISTINCT_COLORS,
    min_nonzero_pixels: int = MIN_DONOR_NONZERO_PIXELS,
) -> bool:
    """Return True if an 8x8 tile qualifies for cross-sheet exact vanilla matching.

    Cross-sheet exact vanilla matches require bit-for-bit identical 64-pixel 3bpp
    indices with no flip and no palette bijection, so non-solid 2-color tiles
    (>=2 distinct values) qualify once they have >=min_nonzero_pixels (default 8)
    non-zero pixels. Canonical bijection matches require tile8_has_min_donor_info.
    """
    distinct_values, nonzero_pixels = tile8_info_metrics(tile)
    return distinct_values >= min_colors and nonzero_pixels >= min_nonzero_pixels


def build_matching_rules(
    *,
    min_donor_colors: int = MIN_DONOR_DISTINCT_COLORS,
    min_donor_nonzero_pixels: int = MIN_DONOR_NONZERO_PIXELS,
    min_vanilla_exact_colors: int = MIN_VANILLA_EXACT_DISTINCT_COLORS,
) -> dict[str, Any]:
    """Return machine-readable matching floor rules recorded in provenance.json."""
    return {
        "donor_canonical": {
            "min_distinct_colors": min_donor_colors,
            "min_nonzero_pixels": min_donor_nonzero_pixels,
            "allows_flips": True,
            "allows_palette_bijection": True,
        },
        "vanilla_same_sheet_exact": {
            "min_distinct_colors": 1,
            "min_nonzero_pixels": 0,
            "allows_flips": False,
            "allows_palette_bijection": False,
            "excludes_blank_and_solid": False,
        },
        "vanilla_cross_sheet_exact": {
            "min_distinct_colors": min_vanilla_exact_colors,
            "min_nonzero_pixels": min_donor_nonzero_pixels,
            "allows_flips": False,
            "allows_palette_bijection": False,
            "excludes_blank_and_solid": True,
        },
        "vanilla_cross_sheet_canonical": {
            "min_distinct_colors": min_donor_colors,
            "min_nonzero_pixels": min_donor_nonzero_pixels,
            "allows_flips": True,
            "allows_palette_bijection": True,
        },
    }


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def default_reflib() -> Path:
    return Path(
        os.environ.get("OOS_REFERENCE_LIBRARY", str(Path.home() / "Zelda/ReferenceLibrary"))
    ).expanduser()


def default_third_party() -> Path:
    return Path(
        os.environ.get("OOS_THIRD_PARTY", str(Path.home() / "src/third_party"))
    ).expanduser()


def default_oracles_disasm(third_party: Path | None = None) -> Path:
    if third_party is not None:
        return third_party / "oracles-disasm"
    env_val = os.environ.get("ORACLES_DISASM") or os.environ.get("OOS_ORACLES_DISASM")
    if env_val:
        return Path(env_val).expanduser()
    return default_third_party() / "oracles-disasm"


def default_afs_project() -> Path:
    return Path(
        os.environ.get(
            "OOS_AFS_PROJECT", str(Path.home() / ".context/projects/oracle-of-secrets")
        )
    ).expanduser()


def resolve_donor_path(
    raw: str,
    repo_root: Path,
    reflib: Path | None = None,
    *,
    oracles_disasm: Path | None = None,
    third_party: Path | None = None,
    afs_project: Path | None = None,
    home: Path | None = None,
) -> Path:
    """Resolve portable ($VAR/, ${VAR}/, ~/, repo-relative) or absolute donor file paths."""
    ref = reflib if reflib is not None else default_reflib()
    tp = third_party if third_party is not None else default_third_party()
    disasm = (
        oracles_disasm
        if oracles_disasm is not None
        else default_oracles_disasm(third_party=third_party)
    )
    afs = afs_project if afs_project is not None else default_afs_project()
    for var_name, base_path in (
        ("OOS_REFERENCE_LIBRARY", ref),
        ("ORACLES_DISASM", disasm),
        ("OOS_ORACLES_DISASM", disasm),
        ("OOS_THIRD_PARTY", tp),
        ("OOS_AFS_PROJECT", afs),
    ):
        for prefix in (f"${var_name}/", f"${{{var_name}}}/"):
            if raw.startswith(prefix):
                return base_path / raw[len(prefix):]
    if home is not None and (raw == "~" or raw.startswith("~/")):
        base_home = home.expanduser()
        return base_home if raw == "~" else base_home / raw[2:]
    p = Path(raw).expanduser()
    if p.is_absolute():
        return p
    return repo_root / p


def portable_donor_path(
    path: Path,
    repo_root: Path,
    reflib: Path | None = None,
    *,
    oracles_disasm: Path | None = None,
    third_party: Path | None = None,
    afs_project: Path | None = None,
    home: Path | None = None,
) -> str:
    """Format donor path portably (repo-relative, $VAR/..., or ~/... when possible)."""
    resolved = path.expanduser().resolve()
    repo_res = repo_root.expanduser().resolve()
    try:
        rel = resolved.relative_to(repo_res)
        if rel.parts:
            return rel.as_posix()
    except ValueError:
        pass
    ref = (reflib if reflib is not None else default_reflib()).expanduser().resolve()
    disasm = (
        oracles_disasm
        if oracles_disasm is not None
        else default_oracles_disasm(third_party=third_party)
    ).expanduser().resolve()
    tp = (third_party if third_party is not None else default_third_party()).expanduser().resolve()
    afs = (afs_project if afs_project is not None else default_afs_project()).expanduser().resolve()
    home_res = (home if home is not None else Path.home()).expanduser().resolve()
    for prefix, base in (
        ("$OOS_REFERENCE_LIBRARY/", ref),
        ("$ORACLES_DISASM/", disasm),
        ("$OOS_THIRD_PARTY/", tp),
        ("$OOS_AFS_PROJECT/", afs),
        ("~/", home_res),
    ):
        try:
            rel = resolved.relative_to(base)
            if rel.parts:
                return prefix + rel.as_posix()
        except ValueError:
            continue
    return str(resolved)


def _load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def load_expected_sheets(repo_root: Path) -> dict[str, dict[str, Any]]:
    """Build deterministic expected sheet metadata from existing repo graphics manifests."""
    expected: dict[str, dict[str, Any]] = {}

    src_sprites_path = repo_root / "Data/graphics/source_sprite_sheets.json"
    if src_sprites_path.is_file():
        spec = _load_json(src_sprites_path)
        for entry in spec.get("sheets", []):
            if "sprite_sheet" in entry:
                sid = parse_hex_int(entry["sprite_sheet"])
                gid = sid + 0x73
                sheet_id = f"spr:{fmt_hex_byte(sid)}"
                expected[sheet_id] = {
                    "id": sheet_id,
                    "sheet_kind": "sprite_override",
                    "global_sheet": fmt_hex_byte(gid),
                    "sprite_sheet": fmt_hex_byte(sid),
                    "worlds": None,
                    "flag": entry.get("flag"),
                    "source_manifest": "Data/graphics/source_sprite_sheets.json",
                    "source_file": f"Data/graphics/{entry['source']}",
                    "source_sha256": entry.get("base_sha256"),
                    "bpp": 3,
                    "tile_count": 64,
                }
            elif "global_sheet" in entry:
                gid = parse_hex_int(entry["global_sheet"])
                worlds = sorted(int(w) for w in entry.get("worlds", []))
                wtag = ",".join(str(w) for w in worlds)
                flag = entry.get("flag")
                sheet_id = f"oosg:{fmt_hex_byte(gid)}:w{wtag}" + (f":{flag}" if flag else "")
                expected[sheet_id] = {
                    "id": sheet_id,
                    "sheet_kind": "oosg_global",
                    "global_sheet": fmt_hex_byte(gid),
                    "sprite_sheet": None,
                    "worlds": worlds,
                    "flag": flag,
                    "source_manifest": "Data/graphics/source_sprite_sheets.json",
                    "source_file": f"Data/graphics/{entry['source']}",
                    "source_sha256": entry.get("decoded_sha256"),
                    "bpp": 3,
                    "tile_count": 64,
                }

    dungeon_bg_path = repo_root / "Data/graphics/dungeon_bg_sheets.json"
    if dungeon_bg_path.is_file():
        spec = _load_json(dungeon_bg_path)
        for entry in spec.get("sheets", []):
            gid = parse_hex_int(entry["global_sheet"])
            sheet_id = f"dungeon_bg:{fmt_hex_byte(gid)}"
            expected[sheet_id] = {
                "id": sheet_id,
                "sheet_kind": "dungeon_bg",
                "global_sheet": fmt_hex_byte(gid),
                "sprite_sheet": None,
                "worlds": None,
                "flag": None,
                "source_manifest": "Data/graphics/dungeon_bg_sheets.json",
                "source_file": None,
                "source_sha256": entry.get("base_sha256"),
                "bpp": 3,
                "tile_count": 64,
            }

    snowpeak_path = repo_root / "Data/graphics/snowpeak_sheet.json"
    if snowpeak_path.is_file():
        spec = _load_json(snowpeak_path)
        for entry in spec.get("sheets", []):
            gid = parse_hex_int(entry["global_sheet"])
            worlds = sorted(int(w) for w in entry.get("worlds", []))
            wtag = ",".join(str(w) for w in worlds)
            sheet_id = f"snowpeak:{fmt_hex_byte(gid)}:w{wtag}"
            expected[sheet_id] = {
                "id": sheet_id,
                "sheet_kind": "oosg_global",
                "global_sheet": fmt_hex_byte(gid),
                "sprite_sheet": None,
                "worlds": worlds,
                "flag": entry.get("flag"),
                "source_manifest": "Data/graphics/snowpeak_sheet.json",
                "source_file": f"Data/graphics/{entry['source']}",
                "source_sha256": entry.get("decoded_sha256"),
                "bpp": 3,
                "tile_count": 64,
            }

    return expected


def _validate_matching_rules(rules: Any, *, min_donor_colors: int) -> list[str]:
    """Validate optional top-level matching_rules metadata in provenance.json."""
    errors: list[str] = []
    if not isinstance(rules, dict):
        return ["'matching_rules' must be an object"]
    specs = (
        ("donor_canonical", min_donor_colors, 1, None, None, None),
        ("vanilla_same_sheet_exact", 1, 0, False, False, None),
        ("vanilla_cross_sheet_exact", MIN_VANILLA_EXACT_DISTINCT_COLORS, 1, False, False, True),
        ("vanilla_cross_sheet_canonical", min_donor_colors, 1, None, None, None),
    )
    for key, min_c, min_px, req_flips, req_bijection, req_excl_solid in specs:
        entry = rules.get(key)
        if not isinstance(entry, dict):
            errors.append(f"matching_rules.{key}: must be an object")
            continue
        c_val = entry.get("min_distinct_colors")
        if isinstance(c_val, bool) or not isinstance(c_val, int) or c_val < min_c:
            errors.append(
                f"matching_rules.{key}.min_distinct_colors: must be an integer >= {min_c}"
            )
        px_val = entry.get("min_nonzero_pixels")
        if isinstance(px_val, bool) or not isinstance(px_val, int) or px_val < min_px:
            errors.append(
                f"matching_rules.{key}.min_nonzero_pixels: must be an integer >= {min_px}"
            )
        flips = entry.get("allows_flips")
        if not isinstance(flips, bool) or (req_flips is not None and flips is not req_flips):
            errors.append(
                f"matching_rules.{key}.allows_flips: must be "
                + (repr(req_flips) if req_flips is not None else "boolean")
            )
        bijection = entry.get("allows_palette_bijection")
        if not isinstance(bijection, bool) or (
            req_bijection is not None and bijection is not req_bijection
        ):
            errors.append(
                f"matching_rules.{key}.allows_palette_bijection: must be "
                + (repr(req_bijection) if req_bijection is not None else "boolean")
            )
        if req_excl_solid is not None:
            excl = entry.get("excludes_blank_and_solid")
            if excl is not req_excl_solid:
                errors.append(
                    f"matching_rules.{key}.excludes_blank_and_solid: must be {req_excl_solid!r}"
                )
    return errors


def validate_manifest(
    manifest: Any,
    *,
    repo_root: Path | None = None,
    check_donor_hashes: bool = False,
    reflib: Path | None = None,
    oracles_disasm: Path | None = None,
    third_party: Path | None = None,
    afs_project: Path | None = None,
    home: Path | None = None,
    min_donor_colors: int = MIN_DONOR_DISTINCT_COLORS,
) -> list[str]:
    """Validate provenance.json structure, Tile8 coverage, and evidence contracts."""
    errors: list[str] = []
    if not isinstance(manifest, dict):
        return ["Manifest root must be a JSON object"]
    if manifest.get("schema") != SCHEMA_ID:
        errors.append(f"Expected schema {SCHEMA_ID!r}, got {manifest.get('schema')!r}")
    if manifest.get("schema_version") != 1:
        errors.append(f"Expected schema_version 1, got {manifest.get('schema_version')!r}")

    if "matching_rules" in manifest:
        errors.extend(
            _validate_matching_rules(
                manifest["matching_rules"], min_donor_colors=min_donor_colors
            )
        )
    sheets = manifest.get("sheets")
    if not isinstance(sheets, list):
        errors.append("'sheets' must be a list")
        return errors

    seen_ids: set[str] = set()
    donor_sha_cache: dict[Path, str] = {}

    for idx, sheet in enumerate(sheets):
        prefix = f"sheets[{idx}]"
        if not isinstance(sheet, dict):
            errors.append(f"{prefix}: entry must be an object")
            continue
        sid = sheet.get("id")
        if not isinstance(sid, str) or not sid.strip():
            errors.append(f"{prefix}: missing non-empty string 'id'")
            continue
        prefix = f"sheet {sid!r}"
        if sid in seen_ids:
            errors.append(f"{prefix}: duplicate sheet id")
        seen_ids.add(sid)

        tile_count = sheet.get("tile_count", 64)
        if isinstance(tile_count, bool) or not isinstance(tile_count, int) or tile_count <= 0:
            errors.append(f"{prefix}: invalid tile_count {tile_count!r}")
            continue

        bpp = sheet.get("bpp", 3)
        if bpp not in (2, 3, 4):
            errors.append(f"{prefix}: invalid bpp {bpp!r} (expected 2, 3, or 4)")

        src_sha = sheet.get("source_sha256")
        if src_sha is not None and (not isinstance(src_sha, str) or not SHA256_RE.match(src_sha)):
            errors.append(f"{prefix}: invalid source_sha256 {src_sha!r}")

        ranges = sheet.get("ranges")
        if not isinstance(ranges, list) or not ranges:
            errors.append(f"{prefix}: 'ranges' must be a non-empty list")
            continue

        covered: set[int] = set()
        for r_idx, rng in enumerate(ranges):
            r_prefix = f"{prefix} ranges[{r_idx}]"
            if not isinstance(rng, dict):
                errors.append(f"{r_prefix}: range must be an object")
                continue
            try:
                start = parse_hex_int(rng.get("start"))
                end = parse_hex_int(rng.get("end"))
            except ValueError as exc:
                errors.append(f"{r_prefix}: invalid start/end: {exc}")
                continue
            if start < 0 or end < start or end >= tile_count:
                errors.append(
                    f"{r_prefix}: out-of-bounds range {start}..{end} for tile_count={tile_count}"
                )
                continue

            overlap = [t for t in range(start, end + 1) if t in covered]
            if overlap:
                errors.append(
                    f"{r_prefix}: overlaps prior range at Tile8 "
                    + ",".join(fmt_hex_byte(t) for t in overlap[:8])
                )
            covered.update(range(start, end + 1))

            cls = rng.get("class")
            if cls not in VALID_CLASSES_SET:
                errors.append(
                    f"{r_prefix}: invalid class {cls!r}; expected one of {VALID_CLASSES}"
                )
                continue

            span_len = end - start + 1
            if cls == "donor":
                donor = rng.get("donor")
                if not isinstance(donor, dict):
                    errors.append(f"{r_prefix}: class 'donor' requires 'donor' evidence object")
                    continue
                d_file = donor.get("file")
                if not isinstance(d_file, str) or not d_file.strip():
                    errors.append(f"{r_prefix}: donor.file must be a non-empty string")
                d_sha = donor.get("sha256")
                if not isinstance(d_sha, str) or not SHA256_RE.match(d_sha):
                    errors.append(f"{r_prefix}: donor.sha256 must be a 64-char lowercase hex SHA-256")
                rect = donor.get("rect")
                if (
                    not isinstance(rect, list)
                    or len(rect) != 4
                    or any(isinstance(v, bool) or not isinstance(v, int) for v in rect)
                    or rect[0] < 0
                    or rect[1] < 0
                    or rect[2] <= 0
                    or rect[3] <= 0
                ):
                    errors.append(
                        f"{r_prefix}: donor.rect must be [x, y, w, h] with x,y>=0 and w,h>0"
                    )
                pal_map = donor.get("palette_map")
                if not isinstance(pal_map, dict) or not pal_map:
                    errors.append(f"{r_prefix}: donor.palette_map must be a non-empty object")
                elif len(pal_map) < min_donor_colors:
                    errors.append(
                        f"{r_prefix}: donor.palette_map has only {len(pal_map)} distinct entries "
                        f"(minimum {min_donor_colors} required to prevent low-information false donor matches)"
                    )
                strength = donor.get("match_strength")
                if strength is not None and strength not in VALID_MATCH_STRENGTHS:
                    errors.append(
                        f"{r_prefix}: donor.match_strength must be one of {sorted(VALID_MATCH_STRENGTHS)}"
                    )
                if check_donor_hashes and repo_root is not None and isinstance(d_file, str) and d_file.strip():
                    resolved = resolve_donor_path(
                        d_file,
                        repo_root,
                        reflib=reflib,
                        oracles_disasm=oracles_disasm,
                        third_party=third_party,
                        afs_project=afs_project,
                        home=home,
                    )
                    if not resolved.is_file():
                        errors.append(f"{r_prefix}: donor file not found: {resolved}")
                    else:
                        actual_sha = donor_sha_cache.get(resolved)
                        if actual_sha is None:
                            actual_sha = sha256_file(resolved)
                            donor_sha_cache[resolved] = actual_sha
                        if isinstance(d_sha, str) and actual_sha != d_sha:
                            errors.append(
                                f"{r_prefix}: donor SHA-256 mismatch for {d_file} "
                                f"(manifest={d_sha[:12]}, actual={actual_sha[:12]})"
                            )

            elif cls == "vanilla":
                van = rng.get("vanilla")
                if not isinstance(van, dict):
                    errors.append(f"{r_prefix}: class 'vanilla' requires 'vanilla' evidence object")
                    continue
                try:
                    v_sheet = parse_hex_int(van.get("sheet"))
                except ValueError as exc:
                    errors.append(f"{r_prefix}: invalid vanilla.sheet: {exc}")
                    v_sheet = -1
                if not (0 <= v_sheet < 223):
                    errors.append(f"{r_prefix}: vanilla.sheet must be in 0..222, got {van.get('sheet')!r}")
                v_sha = van.get("vanilla_rom_sha256")
                if not isinstance(v_sha, str) or not SHA256_RE.match(v_sha):
                    errors.append(
                        f"{r_prefix}: vanilla.vanilla_rom_sha256 must be a 64-char lowercase hex SHA-256"
                    )
                method = van.get("match_method")
                if method not in VANILLA_MATCH_METHODS:
                    errors.append(
                        f"{r_prefix}: vanilla.match_method must be one of {sorted(VANILLA_MATCH_METHODS)}"
                    )
                src_tiles = van.get("source_tiles")
                if src_tiles is not None:
                    if not isinstance(src_tiles, list) or len(src_tiles) != span_len:
                        errors.append(
                            f"{r_prefix}: vanilla.source_tiles length must match range span ({span_len})"
                        )

            elif cls == "custom_approved":
                appr = rng.get("approval")
                if not isinstance(appr, dict):
                    errors.append(
                        f"{r_prefix}: class 'custom_approved' requires 'approval' object"
                    )
                    continue
                ref = appr.get("ref")
                if not isinstance(ref, str) or not ref.strip():
                    errors.append(f"{r_prefix}: approval.ref must be a non-empty string")

            elif cls == "unknown":
                blank = rng.get("blank")
                if blank is not None and not isinstance(blank, bool):
                    errors.append(f"{r_prefix}: unknown 'blank' field must be boolean")

        missing_tiles = [t for t in range(tile_count) if t not in covered]
        if missing_tiles:
            errors.append(
                f"{prefix}: incomplete Tile8 coverage; missing {len(missing_tiles)} tiles "
                f"(first: {fmt_hex_byte(missing_tiles[0])})"
            )

    return errors


def check_manifest_sync(manifest: dict[str, Any], repo_root: Path) -> list[str]:
    """Ensure provenance.json stays synchronized with indexed repo graphics manifests."""
    errors: list[str] = []
    expected = load_expected_sheets(repo_root)
    sheets = manifest.get("sheets", [])
    by_id = {s["id"]: s for s in sheets if isinstance(s, dict) and isinstance(s.get("id"), str)}

    for sid, exp in sorted(expected.items()):
        cur = by_id.get(sid)
        if cur is None:
            errors.append(
                f"sync: missing sheet {sid!r} from {exp['source_manifest']}"
            )
            continue
        if cur.get("source_sha256") != exp.get("source_sha256"):
            errors.append(
                f"sync: stale source_sha256 for {sid!r} "
                f"(provenance={cur.get('source_sha256')!r}, manifest={exp.get('source_sha256')!r})"
            )
        if cur.get("source_file") != exp.get("source_file"):
            errors.append(
                f"sync: source_file mismatch for {sid!r} "
                f"(provenance={cur.get('source_file')!r}, manifest={exp.get('source_file')!r})"
            )

    indexed_set = set(SOURCE_MANIFESTS)
    for sid, cur in sorted(by_id.items()):
        if cur.get("source_manifest") in indexed_set and sid not in expected:
            errors.append(
                f"sync: stale sheet {sid!r} no longer present in {cur.get('source_manifest')}"
            )

    return errors


def compute_counts(manifest: dict[str, Any]) -> dict[str, Any]:
    """Compute per-sheet and overall Tile8 counts per provenance class."""
    totals = {
        "donor": 0,
        "vanilla": 0,
        "custom_approved": 0,
        "unknown": 0,
        "unknown_blank": 0,
        "unknown_nonblank": 0,
        "total_tiles": 0,
        "sheet_count": 0,
    }
    per_sheet: dict[str, dict[str, Any]] = {}

    for sheet in manifest.get("sheets", []):
        if not isinstance(sheet, dict) or not isinstance(sheet.get("id"), str):
            continue
        sid = sheet["id"]
        sc = {
            "donor": 0,
            "vanilla": 0,
            "custom_approved": 0,
            "unknown": 0,
            "unknown_blank": 0,
            "unknown_nonblank": 0,
            "total_tiles": 0,
            "global_sheet": sheet.get("global_sheet"),
            "source_file": sheet.get("source_file"),
        }
        for rng in sheet.get("ranges", []):
            if not isinstance(rng, dict):
                continue
            cls = rng.get("class")
            if cls not in VALID_CLASSES_SET:
                continue
            try:
                start = parse_hex_int(rng.get("start"))
                end = parse_hex_int(rng.get("end"))
            except ValueError:
                continue
            if start < 0 or end < start:
                continue
            span = end - start + 1
            sc[cls] += span
            sc["total_tiles"] += span
            if cls == "unknown":
                if rng.get("blank") is True:
                    sc["unknown_blank"] += span
                else:
                    sc["unknown_nonblank"] += span
        per_sheet[sid] = sc
        totals["sheet_count"] += 1
        for key in (
            "donor",
            "vanilla",
            "custom_approved",
            "unknown",
            "unknown_blank",
            "unknown_nonblank",
            "total_tiles",
        ):
            totals[key] += sc[key]

    return {"totals": totals, "per_sheet": per_sheet}


def build_baseline(counts: dict[str, Any]) -> dict[str, Any]:
    """Build a ratchet baseline JSON document from compute_counts() output."""
    per_sheet = counts["per_sheet"]
    totals = counts["totals"]
    return {
        "schema": BASELINE_SCHEMA_ID,
        "total_unknown": totals["unknown"],
        "total_unknown_nonblank": totals["unknown_nonblank"],
        "per_sheet_unknown": {sid: sc["unknown"] for sid, sc in sorted(per_sheet.items())},
        "per_sheet_unknown_nonblank": {
            sid: sc["unknown_nonblank"] for sid, sc in sorted(per_sheet.items())
        },
    }


def evaluate_ratchet(
    counts: dict[str, Any],
    baseline: dict[str, Any],
    *,
    exclude_blank: bool = False,
) -> dict[str, Any]:
    """Check that unknown Tile8 counts never regress globally or per sheet."""
    if not isinstance(baseline, dict) or baseline.get("schema") != BASELINE_SCHEMA_ID:
        return {
            "ok": False,
            "metric": "unknown_nonblank" if exclude_blank else "unknown",
            "baseline_total": None,
            "current_total": counts["totals"]["unknown_nonblank" if exclude_blank else "unknown"],
            "resolved_unknown": 0,
            "violations": [
                {
                    "code": "INVALID_BASELINE",
                    "message": f"Expected baseline schema {BASELINE_SCHEMA_ID!r}",
                }
            ],
            "improved_sheets": [],
        }

    metric = "unknown_nonblank" if exclude_blank else "unknown"
    total_key = "total_unknown_nonblank" if exclude_blank else "total_unknown"
    sheet_key = "per_sheet_unknown_nonblank" if exclude_blank else "per_sheet_unknown"

    if total_key not in baseline or not isinstance(baseline.get(sheet_key), dict):
        return {
            "ok": False,
            "metric": metric,
            "baseline_total": None,
            "current_total": counts["totals"][metric],
            "resolved_unknown": 0,
            "violations": [
                {
                    "code": "INVALID_BASELINE",
                    "message": f"Baseline missing required fields ({total_key!r}, {sheet_key!r})",
                }
            ],
            "improved_sheets": [],
        }

    base_total = int(baseline[total_key])
    base_per_sheet = {str(k): int(v) for k, v in baseline[sheet_key].items()}
    cur_total = int(counts["totals"][metric])

    violations: list[dict[str, Any]] = []
    improved_sheets: list[dict[str, Any]] = []

    for sid, sc in sorted(counts["per_sheet"].items()):
        cur = int(sc[metric])
        if sid not in base_per_sheet:
            if cur > 0:
                violations.append(
                    {
                        "code": "NEW_SHEET_UNKNOWN",
                        "sheet": sid,
                        "baseline": 0,
                        "current": cur,
                        "message": f"New sheet {sid} introduces {cur} {metric} tiles",
                    }
                )
        else:
            prev = base_per_sheet[sid]
            if cur > prev:
                violations.append(
                    {
                        "code": "SHEET_UNKNOWN_REGRESSION",
                        "sheet": sid,
                        "baseline": prev,
                        "current": cur,
                        "message": f"Sheet {sid} {metric} regressed: {prev} -> {cur} (+{cur - prev})",
                    }
                )
            elif cur < prev:
                improved_sheets.append(
                    {"sheet": sid, "baseline": prev, "current": cur, "resolved": prev - cur}
                )

    if cur_total > base_total:
        violations.append(
            {
                "code": "TOTAL_UNKNOWN_REGRESSION",
                "baseline": base_total,
                "current": cur_total,
                "message": f"Total {metric} regressed: {base_total} -> {cur_total} (+{cur_total - base_total})",
            }
        )

    return {
        "ok": len(violations) == 0,
        "metric": metric,
        "baseline_total": base_total,
        "current_total": cur_total,
        "resolved_unknown": max(0, base_total - cur_total),
        "violations": violations,
        "improved_sheets": improved_sheets,
    }


# ---------- Literal-match provenance population (--populate) ----------


def _ensure_repo_imports() -> None:
    for rel in ("Scripts/Validate", "Scripts/Generate", "Scripts/Tools", "Scripts/QA/gfx_review"):
        p = str(REPO_ROOT / rel)
        if p not in sys.path:
            sys.path.insert(0, p)


def _grid_to_tiles(grid: list[list[int]]) -> list[tuple[int, ...]]:
    tiles: list[tuple[int, ...]] = []
    for t in range(64):
        tx, ty = (t % 16) * 8, (t // 16) * 8
        tiles.append(tuple(grid[ty + y][tx + x] for y in range(8) for x in range(8)))
    return tiles


def _compute_bijection_and_flip(
    target_px: tuple[int, ...],
    donor_px: tuple[Any, ...],
) -> tuple[bool, bool, dict[str, Any]] | None:
    """Find (hflip, vflip, palette_map) mapping target_px -> flipped donor_px preserving 0."""
    _ensure_repo_imports()
    import scene_intent_common as sic  # noqa: E402

    for hf, vf in ((False, False), (True, False), (False, True), (True, True)):
        d_flipped = sic.flip_tile8(donor_px, hf, vf)
        fwd: dict[int, Any] = {}
        rev: dict[Any, int] = {}
        matched = True
        for tv, dv in zip(target_px, d_flipped):
            if (tv == 0) != (dv == 0):
                matched = False
                break
            if tv in fwd:
                if fwd[tv] != dv:
                    matched = False
                    break
            else:
                if dv in rev:
                    matched = False
                    break
                fwd[tv] = dv
                rev[dv] = tv
        if matched:
            pal_map: dict[str, Any] = {}
            for k in sorted(fwd):
                v = fwd[k]
                if isinstance(v, tuple) and len(v) == 3:
                    pal_map[str(k)] = f"#{v[0]:02X}{v[1]:02X}{v[2]:02X}"
                else:
                    pal_map[str(k)] = int(v)
            return hf, vf, pal_map
    return None


def collect_donor_pngs(
    repo_root: Path,
    *,
    extra_pngs: list[Path] | None = None,
    use_donor_manifest: bool = False,
    use_mcgfx_catalog: bool = False,
    reflib: Path | None = None,
    oracles_disasm: Path | None = None,
    third_party: Path | None = None,
    afs_project: Path | None = None,
    home: Path | None = None,
) -> tuple[list[Path], list[str]]:
    """Collect deduplicated existing donor PNG paths from CLI, donor_manifest, and mcgfx_catalog."""
    candidates: list[Path] = []
    if extra_pngs:
        candidates.extend(Path(p).expanduser() for p in extra_pngs)

    if use_donor_manifest:
        _ensure_repo_imports()
        import donor_manifest  # noqa: E402

        doc = donor_manifest.build_manifest(repo_root)
        for entry in doc.get("kits", {}).values():
            for d in entry.get("donors") or []:
                if d.get("path"):
                    candidates.append(Path(d["path"]).expanduser())

    if use_mcgfx_catalog:
        cat_dir = repo_root / "Data/graphics/mcgfx_catalog"
        if cat_dir.is_dir():
            for cat_file in sorted(cat_dir.glob("*.json")):
                data = _load_json(cat_file)
                _collect_png_strings(
                    data,
                    candidates,
                    repo_root,
                    reflib=reflib,
                    oracles_disasm=oracles_disasm,
                    third_party=third_party,
                    afs_project=afs_project,
                    home=home,
                )

    existing: list[Path] = []
    missing: list[str] = []
    seen: set[Path] = set()
    for cand in candidates:
        resolved = cand.resolve() if cand.is_file() else cand
        if resolved in seen:
            continue
        seen.add(resolved)
        if resolved.is_file():
            existing.append(resolved)
        else:
            missing.append(str(cand))
    return existing, missing


def _collect_png_strings(
    obj: Any,
    out: list[Path],
    repo_root: Path,
    *,
    reflib: Path | None = None,
    oracles_disasm: Path | None = None,
    third_party: Path | None = None,
    afs_project: Path | None = None,
    home: Path | None = None,
) -> None:
    if isinstance(obj, dict):
        for k, v in obj.items():
            if isinstance(v, str) and v.lower().endswith(".png") and k in (
                "path",
                "file",
                "source",
                "donor",
                "png",
                "source_png",
            ):
                out.append(
                    resolve_donor_path(
                        v,
                        repo_root,
                        reflib=reflib,
                        oracles_disasm=oracles_disasm,
                        third_party=third_party,
                        afs_project=afs_project,
                        home=home,
                    )
                )
            else:
                _collect_png_strings(
                    v,
                    out,
                    repo_root,
                    reflib=reflib,
                    oracles_disasm=oracles_disasm,
                    third_party=third_party,
                    afs_project=afs_project,
                    home=home,
                )
    elif isinstance(obj, list):
        for item in obj:
            _collect_png_strings(
                item,
                out,
                repo_root,
                reflib=reflib,
                oracles_disasm=oracles_disasm,
                third_party=third_party,
                afs_project=afs_project,
                home=home,
            )


def index_donor_pngs(
    donor_paths: list[Path],
    *,
    repo_root: Path,
    reflib: Path | None = None,
    oracles_disasm: Path | None = None,
    third_party: Path | None = None,
    afs_project: Path | None = None,
    home: Path | None = None,
    min_donor_colors: int = MIN_DONOR_DISTINCT_COLORS,
    min_donor_nonzero_pixels: int = MIN_DONOR_NONZERO_PIXELS,
) -> tuple[dict[tuple[int, ...], list[dict[str, Any]]], dict[str, Any]]:
    """Index non-flat, sufficiently informative 8x8 donor tiles by canonical key."""
    _ensure_repo_imports()
    from PIL import Image  # noqa: E402
    import check_art_preview_gate as gate  # noqa: E402

    solid_key = (1,) * 64
    index: dict[tuple[int, ...], list[dict[str, Any]]] = {}
    indexed_tiles = 0
    skipped_solid = 0
    skipped_low_info = 0
    files_indexed = 0

    for path in donor_paths:
        file_sha = sha256_file(path)
        rel_str = portable_donor_path(
            path,
            repo_root,
            reflib=reflib,
            oracles_disasm=oracles_disasm,
            third_party=third_party,
            afs_project=afs_project,
            home=home,
        )
        files_indexed += 1
        with Image.open(path) as im:
            w, h = im.size
            cols, rows = w // 8, h // 8
            if cols == 0 or rows == 0:
                continue

            if im.mode == "P":
                raw_px = gate._img_data(im)
                trans_idx = im.info.get("transparency")
                if isinstance(trans_idx, int) and trans_idx != 0:
                    raw_px = [
                        0 if p == trans_idx else (trans_idx if p == 0 else p)
                        for p in raw_px
                    ]
                if gate._is_yaze_palette_strip_row(raw_px, w, h):
                    rows -= 1
                for ty in range(rows):
                    for tx in range(cols):
                        tile = tuple(
                            raw_px[(ty * 8 + y) * w + (tx * 8 + x)]
                            for y in range(8)
                            for x in range(8)
                        )
                        k = gate.tile8_canonical_key(tile)
                        if k is None:
                            continue
                        if k == solid_key:
                            skipped_solid += 1
                            continue
                        if not tile8_has_min_donor_info(
                            tile,
                            min_colors=min_donor_colors,
                            min_nonzero_pixels=min_donor_nonzero_pixels,
                        ):
                            skipped_low_info += 1
                            continue
                        indexed_tiles += 1
                        index.setdefault(k, []).append(
                            {
                                "file": rel_str,
                                "sha256": file_sha,
                                "rect": [tx * 8, ty * 8, 8, 8],
                                "tile_px": tile,
                            }
                        )
            elif im.mode == "L":
                raw_px = gate._img_data(im)
                for ty in range(rows):
                    for tx in range(cols):
                        tile = tuple(
                            raw_px[(ty * 8 + y) * w + (tx * 8 + x)]
                            for y in range(8)
                            for x in range(8)
                        )
                        k = gate.tile8_canonical_key(tile)
                        if k is None:
                            continue
                        if k == solid_key:
                            skipped_solid += 1
                            continue
                        if not tile8_has_min_donor_info(
                            tile,
                            min_colors=min_donor_colors,
                            min_nonzero_pixels=min_donor_nonzero_pixels,
                        ):
                            skipped_low_info += 1
                            continue
                        indexed_tiles += 1
                        index.setdefault(k, []).append(
                            {
                                "file": rel_str,
                                "sha256": file_sha,
                                "rect": [tx * 8, ty * 8, 8, 8],
                                "tile_px": tile,
                            }
                        )
            else:
                rgba = im.convert("RGBA")
                raw_rgba = gate._img_data(rgba)
                trans_rgb = (
                    im.info.get("transparency")
                    if im.mode == "RGB" and isinstance(im.info.get("transparency"), tuple)
                    else None
                )
                for ty in range(rows):
                    for tx in range(cols):
                        color_map: dict[tuple[int, int, int], int] = {}
                        tile_vals: list[int] = []
                        tile_rgb: list[Any] = []
                        for y in range(8):
                            row_off = (ty * 8 + y) * w + tx * 8
                            for x in range(8):
                                r, g, b, a = raw_rgba[row_off + x]
                                if a < 128 or (trans_rgb is not None and (r, g, b) == trans_rgb):
                                    tile_vals.append(0)
                                    tile_rgb.append(0)
                                else:
                                    rgb = (r, g, b)
                                    if rgb not in color_map:
                                        color_map[rgb] = len(color_map) + 1
                                    tile_vals.append(color_map[rgb])
                                    tile_rgb.append(rgb)
                        tile_vals_tuple = tuple(tile_vals)
                        k = gate.tile8_canonical_key(tile_vals_tuple)
                        if k is None:
                            continue
                        if k == solid_key:
                            skipped_solid += 1
                            continue
                        if not tile8_has_min_donor_info(
                            tile_vals_tuple,
                            min_colors=min_donor_colors,
                            min_nonzero_pixels=min_donor_nonzero_pixels,
                        ):
                            skipped_low_info += 1
                            continue
                        indexed_tiles += 1
                        index.setdefault(k, []).append(
                            {
                                "file": rel_str,
                                "sha256": file_sha,
                                "rect": [tx * 8, ty * 8, 8, 8],
                                "tile_px": tuple(tile_rgb),
                            }
                        )

    stats = {
        "donor_files_indexed": files_indexed,
        "donor_tiles_indexed": indexed_tiles,
        "donor_unique_keys": len(index),
        "donor_solid_tiles_skipped": skipped_solid,
        "donor_low_info_tiles_skipped": skipped_low_info,
    }
    return index, stats


def build_vanilla_index(
    sheets: dict[int, list[tuple[int, ...]]],
    rom_sha256: str,
    *,
    min_donor_colors: int = MIN_DONOR_DISTINCT_COLORS,
    min_donor_nonzero_pixels: int = MIN_DONOR_NONZERO_PIXELS,
) -> dict[str, Any]:
    """Build cross-sheet exact and canonical lookup indexes from decoded vanilla sheets.

    Cross-sheet exact matches require identical 64-pixel indices (no flip/remapping)
    on non-blank, non-solid tiles meeting tile8_has_min_vanilla_exact_info (>=2
    distinct values, >=min_donor_nonzero_pixels). Cross-sheet canonical matches
    require tile8_has_min_donor_info (>=min_donor_colors, >=min_donor_nonzero_pixels).
    """
    _ensure_repo_imports()
    import check_art_preview_gate as gate  # noqa: E402

    solid_key = (1,) * 64
    exact_index: dict[tuple[int, ...], tuple[int, int]] = {}
    canonical_index: dict[tuple[int, ...], tuple[int, int]] = {}

    for sid, tiles in sorted(sheets.items()):
        for tidx, tile in enumerate(tiles):
            k = gate.tile8_canonical_key(tile)
            if k is None or k == solid_key:
                continue
            if tile8_has_min_vanilla_exact_info(
                tile, min_nonzero_pixels=min_donor_nonzero_pixels
            ):
                exact_index.setdefault(tile, (sid, tidx))
            if tile8_has_min_donor_info(
                tile,
                min_colors=min_donor_colors,
                min_nonzero_pixels=min_donor_nonzero_pixels,
            ):
                canonical_index.setdefault(k, (sid, tidx))

    return {
        "rom_sha256": rom_sha256,
        "by_sheet": sheets,
        "exact_index": exact_index,
        "canonical_index": canonical_index,
    }


def index_vanilla_rom(
    vanilla_rom_path: Path,
    *,
    min_donor_colors: int = MIN_DONOR_DISTINCT_COLORS,
    min_donor_nonzero_pixels: int = MIN_DONOR_NONZERO_PIXELS,
) -> dict[str, Any]:
    """Decode vanilla ALTTP sheets 0..222 read-only for exact/canonical provenance matching."""
    _ensure_repo_imports()
    import scene_intent_common as sic  # noqa: E402

    rom_bytes = sic.load_rom_bytes(vanilla_rom_path)
    rom_sha = sha256_file(vanilla_rom_path)
    sheets = sic.decode_sheet_chars(rom_bytes, range(sic.VANILLA_SHEET_COUNT))
    return build_vanilla_index(
        sheets,
        rom_sha,
        min_donor_colors=min_donor_colors,
        min_donor_nonzero_pixels=min_donor_nonzero_pixels,
    )


def _parse_text_grid_rows(rows: list[str]) -> list[list[int]]:
    return [[0 if c == "." else int(c, 16) for c in row] for row in rows]


def _load_dungeon_bg_patches(repo_root: Path) -> dict[int, list[dict[str, Any]]]:
    path = repo_root / "Data/graphics/dungeon_bg_sheets.json"
    if not path.is_file():
        return {}
    spec = _load_json(path)
    grouped: dict[int, list[dict[str, Any]]] = {}
    for patch in spec.get("patches", []):
        sid = parse_hex_int(patch["sheet"])
        grouped.setdefault(sid, []).append(patch)
    return grouped


def _apply_dungeon_bg_patches_to_tiles(
    tiles: list[tuple[int, ...]],
    patches: list[dict[str, Any]],
    repo_root: Path,
    base_rom_sheets: dict[int, list[tuple[int, ...]]],
) -> list[tuple[int, ...]]:
    out = list(tiles)
    for patch in patches:
        kind = patch.get("kind")
        if kind == "tile_8x8":
            tidx = parse_hex_int(patch["tile"])
            grid = _parse_text_grid_rows(patch["rows"])
            out[tidx] = tuple(v for row in grid for v in row)
        elif kind == "grid_16x16":
            src_path = repo_root / "Data/graphics" / patch["source"]
            raw_rows = [
                r.strip()
                for r in src_path.read_text(encoding="utf-8").splitlines()
                if r.strip() and not r.strip().startswith("#")
            ]
            grid = _parse_text_grid_rows(raw_rows)
            tile_ids = [parse_hex_int(t) for t in patch["tiles"]]
            quads = ((0, 0), (8, 0), (0, 8), (8, 8))
            for tidx, (qx, qy) in zip(tile_ids, quads):
                out[tidx] = tuple(
                    grid[qy + y][qx + x] for y in range(8) for x in range(8)
                )
        elif kind == "base_tile_copy":
            src_sheet = parse_hex_int(patch["source_sheet"])
            src_tiles = base_rom_sheets.get(src_sheet)
            if src_tiles is None:
                continue
            for src_t, dst_t in zip(patch["source_tiles"], patch["tiles"]):
                out[parse_hex_int(dst_t)] = src_tiles[parse_hex_int(src_t)]
    return out


def _load_sheet_tiles(
    sheet: dict[str, Any],
    repo_root: Path,
    *,
    base_rom_sheets: dict[int, list[tuple[int, ...]]] | None = None,
    dungeon_bg_patches: dict[int, list[dict[str, Any]]] | None = None,
) -> list[tuple[int, ...]] | None:
    _ensure_repo_imports()
    import check_art_preview_gate as gate  # noqa: E402
    import sheet_codec  # noqa: E402

    src = sheet.get("source_file")
    if isinstance(src, str) and src:
        path = repo_root / src
        if not path.is_file():
            return None
        suffix = path.suffix.lower()
        if suffix == ".txt":
            grid = sheet_codec.text_to_grid(path.read_text(encoding="utf-8"))
            return _grid_to_tiles(grid)
        if suffix == ".png":
            grid = sheet_codec.png_to_grid(path)
            return _grid_to_tiles(grid)
        if suffix == ".bin":
            return gate.decode_tiles_bin(path, int(sheet.get("bpp", 3)))
        return None

    if sheet.get("sheet_kind") == "dungeon_bg" and base_rom_sheets is not None:
        gid = parse_hex_int(sheet["global_sheet"])
        base_tiles = base_rom_sheets.get(gid)
        if base_tiles is None:
            return None
        patches = (dungeon_bg_patches or {}).get(gid, [])
        return _apply_dungeon_bg_patches_to_tiles(base_tiles, patches, repo_root, base_rom_sheets)

    return None


def _expand_existing_approved(sheet: dict[str, Any]) -> dict[int, dict[str, Any]]:
    """Extract per-Tile8 custom_approved entries from an existing sheet manifest."""
    approved: dict[int, dict[str, Any]] = {}
    for rng in sheet.get("ranges", []):
        if rng.get("class") != "custom_approved":
            continue
        start = parse_hex_int(rng["start"])
        end = parse_hex_int(rng["end"])
        for t in range(start, end + 1):
            approved[t] = {"class": "custom_approved", "approval": dict(rng["approval"])}
    return approved


def _can_merge_tile_records(prev: dict[str, Any], cur: dict[str, Any]) -> bool:
    if prev["class"] != cur["class"]:
        return False
    cls = prev["class"]
    if cls == "unknown":
        return prev.get("blank") == cur.get("blank") and prev.get("note") == cur.get("note")
    if cls == "custom_approved":
        return prev.get("approval") == cur.get("approval")
    if cls == "vanilla":
        pv, cv = prev["vanilla"], cur["vanilla"]
        return (
            pv["sheet"] == cv["sheet"]
            and pv["vanilla_rom_sha256"] == cv["vanilla_rom_sha256"]
            and pv["match_method"] == cv["match_method"]
        )
    if cls == "donor":
        pd, cd = prev["donor"], cur["donor"]
        if (
            pd["file"] != cd["file"]
            or pd["sha256"] != cd["sha256"]
            or pd["palette_map"] != cd["palette_map"]
            or pd.get("hflip", False)
            or pd.get("vflip", False)
            or cd.get("hflip", False)
            or cd.get("vflip", False)
        ):
            return False
        pr, cr = pd["rect"], cd["rect"]
        return pr[1] == cr[1] and pr[3] == 8 and cr[3] == 8 and (pr[0] + pr[2] == cr[0])
    return False


def coalesce_tile_records(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Coalesce contiguous per-Tile8 provenance records into compact ranges."""
    if not records:
        return []
    ranges: list[dict[str, Any]] = []
    cur_start = 0
    cur_end = 0
    cur_rec = _clone_range_payload(records[0])

    for tidx in range(1, len(records)):
        nxt = records[tidx]
        if _can_merge_tile_records(cur_rec, nxt):
            cur_end = tidx
            if cur_rec["class"] == "donor":
                cur_rec["donor"]["rect"][2] += nxt["donor"]["rect"][2]
            elif cur_rec["class"] == "vanilla":
                cur_rec["vanilla"]["source_tiles"].extend(nxt["vanilla"]["source_tiles"])
        else:
            ranges.append(_finalize_range(cur_start, cur_end, cur_rec))
            cur_start = tidx
            cur_end = tidx
            cur_rec = _clone_range_payload(nxt)
    ranges.append(_finalize_range(cur_start, cur_end, cur_rec))
    return ranges


def _clone_range_payload(rec: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {"class": rec["class"]}
    if rec["class"] == "donor":
        d = rec["donor"]
        out["donor"] = {
            "file": d["file"],
            "sha256": d["sha256"],
            "rect": list(d["rect"]),
            "palette_map": dict(d["palette_map"]),
            "hflip": bool(d.get("hflip", False)),
            "vflip": bool(d.get("vflip", False)),
        }
    elif rec["class"] == "vanilla":
        v = rec["vanilla"]
        out["vanilla"] = {
            "sheet": v["sheet"],
            "vanilla_rom_sha256": v["vanilla_rom_sha256"],
            "match_method": v["match_method"],
            "source_tiles": list(v["source_tiles"]),
        }
    elif rec["class"] == "custom_approved":
        out["approval"] = dict(rec["approval"])
    else:
        if rec.get("blank") is True:
            out["blank"] = True
        if rec.get("note"):
            out["note"] = rec["note"]
    return out


def _classify_donor_match_strength(donor: dict[str, Any]) -> str:
    """Classify donor match confidence from palette cardinality, span, and orientation."""
    rect = donor.get("rect") or [0, 0, 8, 8]
    pal_len = len(donor.get("palette_map") or {})
    hflip = bool(donor.get("hflip", False))
    vflip = bool(donor.get("vflip", False))
    if rect[2] > 8 or rect[3] > 8:
        return "high"
    if pal_len >= 4 and not (hflip and vflip):
        return "high"
    return "medium"


def _finalize_range(start: int, end: int, payload: dict[str, Any]) -> dict[str, Any]:
    if payload.get("class") == "donor" and isinstance(payload.get("donor"), dict):
        payload["donor"]["match_strength"] = _classify_donor_match_strength(payload["donor"])
    rng: dict[str, Any] = {"start": fmt_hex_byte(start), "end": fmt_hex_byte(end)}
    rng.update(payload)
    return rng


def populate_provenance(
    manifest: dict[str, Any],
    repo_root: Path,
    *,
    donor_pngs: list[Path] | None = None,
    vanilla_rom_path: Path | None = None,
    base_rom_path: Path | None = None,
    reflib: Path | None = None,
    oracles_disasm: Path | None = None,
    third_party: Path | None = None,
    afs_project: Path | None = None,
    home: Path | None = None,
    vanilla_index: dict[str, Any] | None = None,
    overwrite_approved: bool = False,
    min_donor_colors: int = MIN_DONOR_DISTINCT_COLORS,
    min_donor_nonzero_pixels: int = MIN_DONOR_NONZERO_PIXELS,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Populate Tile8 provenance strictly from literal donor and vanilla matches."""
    _ensure_repo_imports()
    import check_art_preview_gate as gate  # noqa: E402
    import scene_intent_common as sic  # noqa: E402

    donor_index, donor_stats = index_donor_pngs(
        donor_pngs or [],
        repo_root=repo_root,
        reflib=reflib,
        oracles_disasm=oracles_disasm,
        third_party=third_party,
        afs_project=afs_project,
        home=home,
        min_donor_colors=min_donor_colors,
        min_donor_nonzero_pixels=min_donor_nonzero_pixels,
    )
    if vanilla_index is not None:
        vanilla_idx = vanilla_index
    elif vanilla_rom_path is not None:
        vanilla_idx = index_vanilla_rom(
            vanilla_rom_path,
            min_donor_colors=min_donor_colors,
            min_donor_nonzero_pixels=min_donor_nonzero_pixels,
        )
    else:
        vanilla_idx = None
    base_rom_sheets: dict[int, list[tuple[int, ...]]] | None = None
    if base_rom_path is not None:
        base_rom_bytes = sic.load_rom_bytes(base_rom_path)
        base_rom_sheets = sic.decode_sheet_chars(base_rom_bytes)
    dungeon_bg_patches = _load_dungeon_bg_patches(repo_root)

    solid_key = (1,) * 64
    sheets_scanned = 0
    sheets_skipped = 0
    target_low_info_tiles_skipped = 0
    new_sheets: list[dict[str, Any]] = []

    for sheet in manifest.get("sheets", []):
        updated = dict(sheet)
        tiles = _load_sheet_tiles(
            sheet,
            repo_root,
            base_rom_sheets=base_rom_sheets,
            dungeon_bg_patches=dungeon_bg_patches,
        )
        if tiles is None:
            sheets_skipped += 1
            new_sheets.append(updated)
            continue

        sheets_scanned += 1
        preserved_approved = {} if overwrite_approved else _expand_existing_approved(sheet)
        gid = parse_hex_int(sheet["global_sheet"]) if sheet.get("global_sheet") else None
        is_vanilla_id = gid is not None and 0 <= gid < 223
        records: list[dict[str, Any]] = []

        for tidx, tile in enumerate(tiles):
            if tidx in preserved_approved:
                records.append(preserved_approved[tidx])
                continue

            k = gate.tile8_canonical_key(tile)
            # 1. Exact same-sheet vanilla match (handles preserved tiles including solid/blank)
            if vanilla_idx is not None and is_vanilla_id:
                v_sheet_tiles = vanilla_idx["by_sheet"].get(gid)
                if v_sheet_tiles is not None and tidx < len(v_sheet_tiles) and v_sheet_tiles[tidx] == tile:
                    records.append(
                        {
                            "class": "vanilla",
                            "vanilla": {
                                "sheet": fmt_hex_byte(gid),
                                "vanilla_rom_sha256": vanilla_idx["rom_sha256"],
                                "match_method": "exact",
                                "source_tiles": [fmt_hex_byte(tidx)],
                            },
                        }
                    )
                    continue

            # 2. Blank tile (all pixels 0)
            if k is None:
                records.append(
                    {
                        "class": "unknown",
                        "blank": True,
                        "note": "All-zero blank Tile8 slot.",
                    }
                )
                continue

            # 3. Solid non-zero tile: never guess donor attribution
            if k == solid_key:
                records.append(
                    {
                        "class": "unknown",
                        "note": "Solid single-color Tile8 (excluded from canonical donor matching to prevent false positives).",
                    }
                )
                continue

            distinct_colors, nonzero_pixels = tile8_info_metrics(tile)
            has_min_info = (
                distinct_colors >= min_donor_colors
                and nonzero_pixels >= min_donor_nonzero_pixels
            )
            has_min_vanilla_exact_info = (
                distinct_colors >= MIN_VANILLA_EXACT_DISTINCT_COLORS
                and nonzero_pixels >= min_donor_nonzero_pixels
            )

            # 4. Literal canonical donor match (file, sha256, rect, palette_map)
            if has_min_info:
                best_donor_match = None
                best_rank = (3, 2)
                for cand in donor_index.get(k, ()):
                    res = _compute_bijection_and_flip(tile, cand["tile_px"])
                    if res is not None:
                        hf, vf, pal_map = res
                        rank = (int(hf) + int(vf), int(vf))
                        if rank < best_rank:
                            best_rank = rank
                            best_donor_match = {
                                "class": "donor",
                                "donor": {
                                    "file": cand["file"],
                                    "sha256": cand["sha256"],
                                    "rect": list(cand["rect"]),
                                    "palette_map": pal_map,
                                    "hflip": hf,
                                    "vflip": vf,
                                },
                            }
                            if rank == (0, 0):
                                break
                if best_donor_match is not None:
                    records.append(best_donor_match)
                    continue

            # 5. Cross-sheet vanilla match:
            #    - exact: identical 64-pixel indices, no flip/remapping (>=2 distinct, >=8 px)
            #    - canonical_bijection: flip/palette-remapped match (>=3 distinct, >=8 px)
            if vanilla_idx is not None:
                if has_min_vanilla_exact_info:
                    exact_hit = vanilla_idx["exact_index"].get(tile)
                    if exact_hit is not None:
                        v_sid, v_tidx = exact_hit
                        records.append(
                            {
                                "class": "vanilla",
                                "vanilla": {
                                    "sheet": fmt_hex_byte(v_sid),
                                    "vanilla_rom_sha256": vanilla_idx["rom_sha256"],
                                    "match_method": "exact",
                                    "source_tiles": [fmt_hex_byte(v_tidx)],
                                },
                            }
                        )
                        continue
                if has_min_info:
                    canon_hit = vanilla_idx["canonical_index"].get(k)
                    if canon_hit is not None:
                        v_sid, v_tidx = canon_hit
                        records.append(
                            {
                                "class": "vanilla",
                                "vanilla": {
                                    "sheet": fmt_hex_byte(v_sid),
                                    "vanilla_rom_sha256": vanilla_idx["rom_sha256"],
                                    "match_method": "canonical_bijection",
                                    "source_tiles": [fmt_hex_byte(v_tidx)],
                                },
                            }
                        )
                        continue

            # 6. No literal match -> honest unknown
            if not has_min_info:
                target_low_info_tiles_skipped += 1
                records.append(
                    {
                        "class": "unknown",
                        "note": (
                            "Low-information Tile8 (excluded from canonical matching below floor: "
                            f"colors>={min_donor_colors}, nonzero_px>={min_donor_nonzero_pixels})."
                        ),
                    }
                )
            else:
                records.append(
                    {
                        "class": "unknown",
                        "note": "No literal match in indexed donor PNGs or vanilla ROM.",
                    }
                )

        updated["tile_count"] = len(tiles)
        updated["ranges"] = coalesce_tile_records(records)
        new_sheets.append(updated)

    matching_rules = build_matching_rules(
        min_donor_colors=min_donor_colors,
        min_donor_nonzero_pixels=min_donor_nonzero_pixels,
    )
    out_manifest: dict[str, Any] = {}
    for key, val in manifest.items():
        if key in ("matching_rules", "sheets"):
            continue
        out_manifest[key] = val
    out_manifest["matching_rules"] = matching_rules
    out_manifest["sheets"] = new_sheets
    stats = {
        "sheets_scanned": sheets_scanned,
        "sheets_skipped": sheets_skipped,
        **donor_stats,
        "target_low_info_tiles_skipped": target_low_info_tiles_skipped,
        "min_donor_colors": min_donor_colors,
        "min_vanilla_exact_colors": MIN_VANILLA_EXACT_DISTINCT_COLORS,
        "min_donor_nonzero_pixels": min_donor_nonzero_pixels,
        "vanilla_rom_indexed": vanilla_idx is not None,
    }
    return out_manifest, stats


# ---------- Reporting & CLI ----------


def format_text_summary(
    counts: dict[str, Any],
    errors: list[str],
    sync_errors: list[str],
    ratchet: dict[str, Any] | None,
) -> str:
    t = counts["totals"]
    lines = [
        f"Graphics provenance: {t['sheet_count']} sheets, {t['total_tiles']} Tile8s",
        (
            f"  donor={t['donor']}  vanilla={t['vanilla']}  "
            f"custom_approved={t['custom_approved']}  unknown={t['unknown']} "
            f"(blank={t['unknown_blank']}, nonblank={t['unknown_nonblank']})"
        ),
    ]
    if ratchet is not None:
        status = "PASS" if ratchet["ok"] else "FAIL"
        lines.append(
            f"  ratchet ({ratchet['metric']}): {status} "
            f"(baseline={ratchet['baseline_total']}, current={ratchet['current_total']}, "
            f"resolved={ratchet['resolved_unknown']})"
        )
        for v in ratchet["violations"][:20]:
            lines.append(f"  [RATCHET] {v['message']}")
    for err in errors[:20]:
        lines.append(f"  [SCHEMA] {err}")
    for err in sync_errors[:20]:
        lines.append(f"  [SYNC] {err}")
    return "\n".join(lines)


def format_markdown_report(
    counts: dict[str, Any],
    errors: list[str],
    sync_errors: list[str],
    ratchet: dict[str, Any] | None,
) -> str:
    t = counts["totals"]
    lines = [
        "# Graphics Provenance Report",
        "",
        f"- Sheets: `{t['sheet_count']}` (`{t['total_tiles']}` Tile8s)",
        f"- Totals: `donor={t['donor']}`, `vanilla={t['vanilla']}`, "
        f"`custom_approved={t['custom_approved']}`, `unknown={t['unknown']}` "
        f"(`blank={t['unknown_blank']}`, `nonblank={t['unknown_nonblank']}`)",
    ]
    if ratchet is not None:
        lines.append(
            f"- Ratchet (`{ratchet['metric']}`): **{'PASS' if ratchet['ok'] else 'FAIL'}** "
            f"(baseline `{ratchet['baseline_total']}` -> current `{ratchet['current_total']}`, "
            f"resolved `{ratchet['resolved_unknown']}`)"
        )
    if errors or sync_errors:
        lines.extend(["", "## Errors", ""])
        for e in errors:
            lines.append(f"- [SCHEMA] {e}")
        for e in sync_errors:
            lines.append(f"- [SYNC] {e}")
    if ratchet and ratchet["violations"]:
        lines.extend(["", "## Ratchet Violations", ""])
        for v in ratchet["violations"]:
            lines.append(f"- `{v['code']}`: {v['message']}")
    lines.extend(
        [
            "",
            "## Counts Per Sheet",
            "",
            "| Sheet ID | Global | Donor | Vanilla | Custom Approved | Unknown | Total |",
            "| --- | --- | ---: | ---: | ---: | ---: | ---: |",
        ]
    )
    for sid, sc in counts["per_sheet"].items():
        lines.append(
            f"| `{sid}` | `{sc.get('global_sheet') or '-'}` | {sc['donor']} | "
            f"{sc['vanilla']} | {sc['custom_approved']} | {sc['unknown']} | {sc['total_tiles']} |"
        )
    lines.append("")
    return "\n".join(lines)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument(
        "--manifest",
        type=Path,
        default=None,
        help="Path to provenance.json (default: <root>/Data/graphics/provenance.json)",
    )
    ap.add_argument("--root", type=Path, default=REPO_ROOT, help="Repository root directory")
    ap.add_argument("--baseline", type=Path, default=None, help="Ratchet baseline JSON to check against")
    ap.add_argument("--write-baseline", type=Path, default=None, help="Write current unknown counts as baseline JSON")
    ap.add_argument(
        "--exclude-blank",
        action="store_true",
        help="Ratchet on unknown_nonblank instead of all unknown tiles",
    )
    ap.add_argument(
        "--no-check-sync",
        action="store_true",
        help="Skip manifest sync check against source_sprite_sheets/dungeon_bg_sheets/snowpeak_sheet",
    )
    ap.add_argument(
        "--check-donor-hashes",
        action="store_true",
        help=(
            "Verify every referenced donor PNG exists and matches its recorded sha256 "
            "(resolves repo-relative, $OOS_REFERENCE_LIBRARY, $ORACLES_DISASM, $OOS_THIRD_PARTY, $OOS_AFS_PROJECT, and ~ paths)"
        ),
    )
    ap.add_argument(
        "--populate",
        action="store_true",
        help="Run literal donor/vanilla matching and emit updated manifest (requires --out-manifest)",
    )
    ap.add_argument("--out-manifest", type=Path, default=None, help="Output path for --populate manifest JSON")
    ap.add_argument(
        "--donor-png",
        action="append",
        default=[],
        type=Path,
        help="Donor PNG path for --populate (repeatable)",
    )
    ap.add_argument(
        "--use-donor-manifest",
        action="store_true",
        help="Include existing donor PNGs from Scripts/QA/gfx_review/donor_manifest.py",
    )
    ap.add_argument(
        "--use-mcgfx-catalog",
        action="store_true",
        help="Include existing donor PNGs referenced by Data/graphics/mcgfx_catalog/*.json",
    )
    ap.add_argument("--vanilla-rom", type=Path, default=None, help="Optional vanilla ALTTP ROM (read-only)")
    ap.add_argument("--base-rom", type=Path, default=None, help="Optional Oracle base ROM for dungeon_bg sheets (read-only)")
    ap.add_argument(
        "--overwrite-approved",
        action="store_true",
        help="Allow --populate to re-classify existing custom_approved ranges",
    )
    ap.add_argument(
        "--min-donor-colors",
        type=int,
        default=MIN_DONOR_DISTINCT_COLORS,
        help=(
            "Minimum distinct palette entries required for canonical donor/vanilla matching "
            "(default: 3; cross-sheet exact vanilla requires >= 2 non-solid colors)"
        ),
    )
    ap.add_argument(
        "--min-donor-nonzero-pixels",
        type=int,
        default=MIN_DONOR_NONZERO_PIXELS,
        help=(
            "Minimum non-zero pixels per 8x8 tile required for canonical and cross-sheet "
            "exact vanilla matching (default: 8)"
        ),
    )
    ap.add_argument("--json", action="store_true", help="Print JSON report to stdout")
    ap.add_argument("--out-json", type=Path, default=None, help="Write JSON report to file")
    ap.add_argument("--out-md", type=Path, default=None, help="Write Markdown table report to file")
    return ap.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if args.min_donor_colors < 2:
        print("ERROR: --min-donor-colors must be >= 2", file=sys.stderr)
        return 2
    if args.min_donor_nonzero_pixels < 1:
        print("ERROR: --min-donor-nonzero-pixels must be >= 1", file=sys.stderr)
        return 2
    repo_root = args.root.expanduser().resolve()
    manifest_path = args.manifest if args.manifest is not None else (repo_root / DEFAULT_MANIFEST_REL)

    if not manifest_path.is_file():
        print(f"ERROR: provenance manifest not found: {manifest_path}", file=sys.stderr)
        return 2

    try:
        manifest = _load_json(manifest_path)
    except (OSError, json.JSONDecodeError) as exc:
        print(f"ERROR: failed to load manifest {manifest_path}: {exc}", file=sys.stderr)
        return 2

    populate_stats: dict[str, Any] | None = None
    missing_donors: list[str] = []
    if args.populate:
        if args.out_manifest is None:
            print("ERROR: --populate requires --out-manifest <path>", file=sys.stderr)
            return 2
        donor_paths, missing_donors = collect_donor_pngs(
            repo_root,
            extra_pngs=args.donor_png,
            use_donor_manifest=args.use_donor_manifest,
            use_mcgfx_catalog=args.use_mcgfx_catalog,
        )
        manifest, populate_stats = populate_provenance(
            manifest,
            repo_root,
            donor_pngs=donor_paths,
            vanilla_rom_path=args.vanilla_rom,
            base_rom_path=args.base_rom,
            overwrite_approved=args.overwrite_approved,
            min_donor_colors=args.min_donor_colors,
            min_donor_nonzero_pixels=args.min_donor_nonzero_pixels,
        )
        populate_stats["missing_donor_files"] = len(missing_donors)
        args.out_manifest.parent.mkdir(parents=True, exist_ok=True)
        args.out_manifest.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

    schema_errors = validate_manifest(
        manifest,
        repo_root=repo_root,
        check_donor_hashes=args.check_donor_hashes,
        min_donor_colors=args.min_donor_colors,
    )
    sync_errors = [] if args.no_check_sync else check_manifest_sync(manifest, repo_root)
    counts = compute_counts(manifest) if isinstance(manifest, dict) else {"totals": {}, "per_sheet": {}}

    if args.write_baseline is not None:
        if schema_errors or sync_errors:
            print("ERROR: refusing to write baseline while manifest has schema/sync errors", file=sys.stderr)
            for e in schema_errors + sync_errors:
                print(f"  {e}", file=sys.stderr)
            return 1
        baseline_doc = build_baseline(counts)
        args.write_baseline.parent.mkdir(parents=True, exist_ok=True)
        args.write_baseline.write_text(json.dumps(baseline_doc, indent=2) + "\n", encoding="utf-8")

    ratchet: dict[str, Any] | None = None
    if args.baseline is not None:
        if not args.baseline.is_file():
            print(f"ERROR: baseline file not found: {args.baseline}", file=sys.stderr)
            return 2
        try:
            baseline_doc = _load_json(args.baseline)
        except (OSError, json.JSONDecodeError) as exc:
            print(f"ERROR: failed to load baseline {args.baseline}: {exc}", file=sys.stderr)
            return 2
        ratchet = evaluate_ratchet(counts, baseline_doc, exclude_blank=args.exclude_blank)

    ok = (not schema_errors) and (not sync_errors) and (ratchet is None or ratchet["ok"])
    report = {
        "ok": ok,
        "manifest": str(manifest_path),
        "schema_errors": schema_errors,
        "sync_errors": sync_errors,
        "counts": counts,
        "ratchet": ratchet,
    }
    if populate_stats is not None:
        report["populate"] = populate_stats

    if args.out_json is not None:
        args.out_json.parent.mkdir(parents=True, exist_ok=True)
        args.out_json.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    if args.out_md is not None:
        args.out_md.parent.mkdir(parents=True, exist_ok=True)
        args.out_md.write_text(
            format_markdown_report(counts, schema_errors, sync_errors, ratchet),
            encoding="utf-8",
        )

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(format_text_summary(counts, schema_errors, sync_errors, ratchet))

    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())

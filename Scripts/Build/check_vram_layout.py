#!/usr/bin/env python3
"""ROM-free static VRAM, 3BPP/4BPP index, kit, wall-profile, and OOSG layout gate.

Checks:
  1. Every subdirectory under Data/graphics/editable/mc_kits/ has a matching
     category="dungeon_kits" entry in Data/graphics/yaze_editable_manifest.json,
     and all registered manifest artifact paths exist on disk.
  2. Every asset in Data/graphics/yaze_editable_manifest.json decodes its SNES
     4BPP planar yaze_4bpp_bin tiles cleanly, obeys compiled_bytes / page size
     constraints, and keeps every pixel index inside guardrails.allowed_indices
     (plus per-block allowed_indices when present and strict <= 7 for 3BPP kits).
  3. All Dungeons/Data/kits/*.kit.json and Dungeons/Data/wall_profiles/wall_profiles.json
     entries obey gen_wall_profiles.py constants (PRIVATE_ROWS, PRIVATE_PALETTES,
     KIT_SHEETS, ROOM_COUNT, PAL_WORDS, VRAM $000-$1FF bounds) with no row,
     palette, sync_style, or distinct-content sheet collisions.
  4. All OOSG / per-world custom graphics specs (Data/graphics/source_sprite_sheets.json,
     Data/graphics/snowpeak_sheet.json, dungeon_bg_sheets.json, and kit oosg_remaps)
     have valid 32-slot ($DF-$FE) per-world allocations, matching decoded SHA-256s,
     and zero conflicting (world, sheet) collisions.

Usage:
  python3 Scripts/Build/check_vram_layout.py [--root <repo>] [--json]
"""
from __future__ import annotations

import argparse
import collections
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
GEN_DIR = REPO_ROOT / "Scripts" / "Generate"
if str(GEN_DIR) not in sys.path:
    sys.path.insert(0, str(GEN_DIR))

import gen_wall_profiles as gwp  # noqa: E402
import lz2  # noqa: E402
import sheet_codec  # noqa: E402

YAZE_SHEET_WIDTH = 128
YAZE_PAGE_HEIGHT = 32
YAZE_PAGE_BYTES = 2048
TILE_BYTES_4BPP = 32
TILES_PER_ROW = YAZE_SHEET_WIDTH // 8  # 16

UW_BG_CHAR_LIMIT = 0x200
SLOT6_ANIM_PROTECTED = frozenset(range(0x1B0, 0x1D0))
UW_MAIN_BLOCKSET_LIMIT = 0x25  # $00..$24 in vanilla MAIN_GROUPS
UW_AA2_ROW_LIMIT = 0x20        # $00..$1F UW room blockset rows in AA2_ROWS
UW_BG_PALETTE_LIMIT = 0x28     # $00..$26 even (PaletteIDtoOffset_UW = 20 entries)
UW_PALETTE_SET_LIMIT = 0x48    # PAL_SETS table entries

OOSG_WINDOW_BASE = 0xDF
OOSG_WINDOW_END = 0xFE
OOSG_WINDOW_CAPACITY = 0x20
OOSG_WORLD_COUNT = 5  # OOSG v2: LW, DW, Special, Dungeon, Minish
DUNGEON_WORLD_ID = 3
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
FLAG_RE = re.compile(r"^ENABLE_[A-Z0-9_]+$")

# Core shared Light/Dark/Common overworld BG sheets ($00..$DE) that must never
# be silently overwritten or repointed in base ROMs or graphics specs. Area-specific
# or seasonal variants belong on isolated per-world OOSG slots ($DF-$FE) or existing
# area-only sheets without clobbering common grass/water/terrain tiles.
PROTECTED_GLOBAL_SHEETS: dict[int, tuple[str | tuple[str, ...], str]] = {
    0x3A: ("83bf42e23c6093d44097c175674d0d68cc033b0f9079f9de772f1e3931e760dd", "Light World Main BG1 (trees/cliffs/houses)"),
    0x3B: ("59eb6ac6394bfc064630ca6239a9b94dd216c955e5150103deda6bf8aebf4f30", "Light World Main BG2 (shared paths/water/borders)"),
    0x3C: (
        (
            "35a4d1dee1be8d592b162a4d5b9173942d031a7f22847c8c89871cfa7d2b5898",
            "ea9737d092606c0410de5eeca51c7f6ede58ed2999a8576ef10a4009f039b5a6",
        ),
        "Light World Main BG3 (shared ground/props)",
    ),
    0x3D: (
        (
            "b1b172d1d9fe5b16873b8fb7e66585a935190aa818c732c241b360fd6de95e1b",
            "e19b9bbf241ed3af892e39e912c55deab53b241dcb67aa76a645be0a7b8f9758",
        ),
        "Light World Common Slot 3 (bridge/wood/caves)",
    ),
    0x3E: (
        (
            "f95d6252ca1d2c9b47fe831574f615692cc8593482edf986adb06202edd51032",
            "95ab46a61e61b99c243f10ba8bfdc6c07f5ddf5f37ba31309c91b422b5831d9f",
        ),
        "Light World Common Slot 6 (tall grass/bush/rock)",
    ),
    0x3F: ("e994afbe3a447e47134b62877a0c6ff2579b2a12d5984930241eec8012b2ef31", "Light World Common Slot 6 Alt"),
    0x4D: ("48c3ed8712bd0fa6bfdf8684423a8d3c2b6194569a98f180261d7ed61424f46b", "Kalyxo/Ranch shared Slot 5 (fences/signs)"),
    0x53: ("034330230e3125385c3196c3fc751394bb728a44b0f2b8164d9813884028636f", "Ranch/Kalyxo shared Slot 4 (barrels/roofs)"),
    0x5A: (
        (
            "292777e4c499de3fd02a4f4be59cc1e52f6f0429e9ff8dfca9528f7b8bbd7b6b",
            "6a78f4662a6e92f97f2183987e9b6c9b3acd05707a0ec4a564f2e13a3d618484",
            "6c332b0c5b2305591efedce899a6e19300069a51db3a4d2b81fef62bad2289ef",
        ),
        "Common Overworld Animated Water Frame 1 (Slot 7)",
    ),
    0x5B: (
        (
            "ad2c5201d0305b51399f59ca9e144737443efbdf04083691638a0fd266cadf8a",
            "393ab0b1ab12827a5658f8770fe2791aa82705552459b3a54d76d5893e60d4b4",
            "25aebf79fcba4d6db5387327213bde111d1b1fd30c57e15ecc5fee5017259629",
        ),
        "Common Overworld Animated Water Frame 2 (Slot 7)",
    ),
    0x96: ("357b603eb806db036d63b44c21301134dae4ee20f62aca19481bb78c2bfda2a5", "Dark World/Special Common Slot 6 (DW bush/rock)"),
}

PC_VAN_SHEET_PTRS = (0x004F80, 0x00505F, 0x00513E)
PC_B23_SHEET_PTRS = (0x11FD00, 0x11FE00, 0x11FF00)


def _add_violation(
    violations: list[dict[str, Any]],
    check: str,
    asset: str,
    message: str,
) -> None:
    violations.append({"check": check, "asset": asset, "message": message})


def _resolve_under(root: Path, rel: str) -> Path:
    p = Path(rel)
    return p if p.is_absolute() else (root / p)


def _is_within(path: Path, base: Path) -> bool:
    try:
        path.resolve().relative_to(base.resolve())
        return True
    except ValueError:
        return False


def _decode_4bpp_tile_bytes(raw: bytes, tile_idx: int) -> list[int]:
    """Decode one 32-byte SNES 4BPP planar tile into 64 pixel indices (0..15)."""
    off = tile_idx * TILE_BYTES_4BPP
    out: list[int] = []
    for y in range(8):
        b0 = raw[off + 2 * y]
        b1 = raw[off + 2 * y + 1]
        b2 = raw[off + 16 + 2 * y]
        b3 = raw[off + 16 + 2 * y + 1]
        for bit in range(7, -1, -1):
            out.append(
                ((b0 >> bit) & 1)
                | (((b1 >> bit) & 1) << 1)
                | (((b2 >> bit) & 1) << 2)
                | (((b3 >> bit) & 1) << 3)
            )
    return out


def _scan_4bpp_indices(
    raw: bytes,
    allowed: set[int],
) -> tuple[list[int], tuple[int, int, int, int] | None]:
    """Verify every pixel in a linear 4BPP buffer belongs to `allowed`.

    Returns (sorted_bad_indices, first_bad=(tile_idx, x, y, px) | None).
    """
    if not raw:
        return [], None
    tile_count = len(raw) // TILE_BYTES_4BPP
    # Fast-path check for 3BPP (allowed <= 0..7): bitplane 3 must be zero everywhere.
    fast_3bpp_only = allowed <= {0, 1, 2, 3, 4, 5, 6, 7}
    if fast_3bpp_only and allowed == {0, 1, 2, 3, 4, 5, 6, 7}:
        # Check whether bitplane 3 has any non-zero byte (bytes 17, 19, ..., 31 per tile)
        has_hi = False
        for t in range(tile_count):
            base = t * TILE_BYTES_4BPP + 17
            if any(raw[base + 2 * y] for y in range(8)):
                has_hi = True
                break
        if not has_hi:
            return [], None

    bad_set: set[int] = set()
    first_bad: tuple[int, int, int, int] | None = None
    for t in range(tile_count):
        off = t * TILE_BYTES_4BPP
        for y in range(8):
            b0 = raw[off + 2 * y]
            b1 = raw[off + 2 * y + 1]
            b2 = raw[off + 16 + 2 * y]
            b3 = raw[off + 16 + 2 * y + 1]
            for x in range(8):
                bit = 7 - x
                px = (
                    ((b0 >> bit) & 1)
                    | (((b1 >> bit) & 1) << 1)
                    | (((b2 >> bit) & 1) << 2)
                    | (((b3 >> bit) & 1) << 3)
                )
                if px not in allowed:
                    bad_set.add(px)
                    if first_bad is None:
                        first_bad = (t, x, y, px)
    return sorted(bad_set), first_bad


def _scan_block_indices(
    raw: bytes,
    sheet_x: int,
    sheet_y: int,
    width: int,
    height: int,
    allowed: set[int],
) -> tuple[list[int], tuple[int, int, int] | None]:
    """Check pixel indices for one rectangular block inside a 128px-wide Yaze 4BPP sheet."""
    bad_set: set[int] = set()
    first_bad: tuple[int, int, int] | None = None
    tx0, ty0 = sheet_x // 8, sheet_y // 8
    tw, th = width // 8, height // 8
    for dty in range(th):
        for dtx in range(tw):
            t_idx = (ty0 + dty) * TILES_PER_ROW + (tx0 + dtx)
            off = t_idx * TILE_BYTES_4BPP
            if off + TILE_BYTES_4BPP > len(raw):
                continue
            for y in range(8):
                b0 = raw[off + 2 * y]
                b1 = raw[off + 2 * y + 1]
                b2 = raw[off + 16 + 2 * y]
                b3 = raw[off + 16 + 2 * y + 1]
                for x in range(8):
                    bit = 7 - x
                    px = (
                        ((b0 >> bit) & 1)
                        | (((b1 >> bit) & 1) << 1)
                        | (((b2 >> bit) & 1) << 2)
                        | (((b3 >> bit) & 1) << 3)
                    )
                    if px not in allowed:
                        bad_set.add(px)
                        if first_bad is None:
                            first_bad = (sheet_x + dtx * 8 + x, sheet_y + dty * 8 + y, px)
    return sorted(bad_set), first_bad


def check_manifest_and_mc_kits(
    root: Path,
    violations: list[dict[str, Any]],
) -> dict[str, Any]:
    manifest_path = root / "Data/graphics/yaze_editable_manifest.json"
    if not manifest_path.is_file():
        _add_violation(
            violations,
            "manifest_files",
            "yaze_editable_manifest.json",
            f"Missing manifest: {manifest_path}",
        )
        return {"mc_kits_dirs": 0, "manifest_assets": 0}

    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        _add_violation(
            violations,
            "manifest_files",
            "yaze_editable_manifest.json",
            f"Malformed manifest JSON: {exc}",
        )
        return {"mc_kits_dirs": 0, "manifest_assets": 0}

    if manifest.get("schema_version") != 1 or not isinstance(manifest.get("assets"), list):
        _add_violation(
            violations,
            "manifest_files",
            "yaze_editable_manifest.json",
            "Unsupported manifest schema_version or missing assets list",
        )
        return {"mc_kits_dirs": 0, "manifest_assets": 0}

    mc_kits_root = root / "Data/graphics/editable/mc_kits"
    mc_kit_dirs: list[Path] = []
    if mc_kits_root.is_dir():
        mc_kit_dirs = sorted(
            p for p in mc_kits_root.iterdir() if p.is_dir() and not p.name.startswith(".")
        )

    registered_mc_dirs: set[str] = set()
    seen_ids: set[str] = set()
    assets = manifest["assets"]

    for entry in assets:
        if not isinstance(entry, dict) or not entry.get("id"):
            _add_violation(
                violations,
                "manifest_files",
                "<unknown>",
                f"Malformed manifest asset entry: {entry!r}",
            )
            continue

        aid = str(entry["id"])
        if aid in seen_ids:
            _add_violation(violations, "manifest_files", aid, f"Duplicate asset id '{aid}'")
        seen_ids.add(aid)

        cat = str(entry.get("category", ""))

        # Track mc_kits directory association and enforce category="dungeon_kits".
        mc_refs: set[str] = set()
        for key in ("yaze_4bpp_bin", "editable_png", "compiled_4bpp", "yaze_pal"):
            rel = entry.get(key)
            if not rel:
                continue
            p = _resolve_under(root, str(rel))
            if _is_within(p, mc_kits_root):
                rel_parts = p.resolve().relative_to(mc_kits_root.resolve()).parts
                if rel_parts:
                    mc_refs.add(rel_parts[0])
        if cat == "dungeon_kits" and (mc_kits_root / aid).is_dir():
            mc_refs.add(aid)

        if mc_refs and cat != "dungeon_kits":
            _add_violation(
                violations,
                "mc_kits_registration",
                aid,
                f"Asset under Data/graphics/editable/mc_kits/{sorted(mc_refs)[0]} "
                f"must have category='dungeon_kits' (got {cat!r})",
            )
        if cat == "dungeon_kits":
            registered_mc_dirs |= mc_refs

        # 1. File existence checks
        missing: list[str] = []
        for req_key in ("compiled_4bpp", "editable_png", "yaze_4bpp_bin", "yaze_pal"):
            rel = entry.get(req_key)
            if not rel:
                missing.append(f"{req_key}:<missing key>")
            elif not _resolve_under(root, str(rel)).is_file():
                missing.append(str(rel))
        for extra_rel in entry.get("compiled_extra") or []:
            if not _resolve_under(root, str(extra_rel)).is_file():
                missing.append(str(extra_rel))
        for _, pal_rel in (entry.get("companion_pals") or {}).items():
            if not _resolve_under(root, str(pal_rel)).is_file():
                missing.append(str(pal_rel))
        if missing:
            _add_violation(
                violations,
                "manifest_files",
                aid,
                f"Missing registered artifact(s): {', '.join(missing)}",
            )
            continue

        # 2. Byte-size and tile_layout validation
        tl = entry.get("tile_layout") or {}
        kind = str(tl.get("kind", ""))
        sheet_w = tl.get("sheet_width")
        sheet_h = tl.get("sheet_height")
        if sheet_w != YAZE_SHEET_WIDTH or not isinstance(sheet_h, int) or sheet_h <= 0 or sheet_h % YAZE_PAGE_HEIGHT != 0:
            _add_violation(
                violations,
                "4bpp_size",
                aid,
                f"Invalid tile_layout dimensions {sheet_w}x{sheet_h} "
                f"(expected {YAZE_SHEET_WIDTH}x(32*k))",
            )
            continue

        expected_yaze_bytes = (sheet_h // YAZE_PAGE_HEIGHT) * YAZE_PAGE_BYTES
        bin_path = _resolve_under(root, str(entry["yaze_4bpp_bin"]))
        comp_path = _resolve_under(root, str(entry["compiled_4bpp"]))
        bin_bytes = bin_path.read_bytes()
        comp_bytes = comp_path.read_bytes()

        if len(bin_bytes) == 0 or len(bin_bytes) % YAZE_PAGE_BYTES != 0 or len(bin_bytes) != expected_yaze_bytes:
            _add_violation(
                violations,
                "4bpp_size",
                aid,
                f"{entry['yaze_4bpp_bin']} size {len(bin_bytes)} B != expected "
                f"{expected_yaze_bytes} B ({sheet_h // YAZE_PAGE_HEIGHT} Yaze page(s))",
            )

        compiled_bytes_spec = tl.get("compiled_bytes")
        if compiled_bytes_spec is not None:
            if not isinstance(compiled_bytes_spec, int) or compiled_bytes_spec <= 0:
                _add_violation(
                    violations,
                    "4bpp_size",
                    aid,
                    f"Invalid tile_layout.compiled_bytes={compiled_bytes_spec!r}",
                )
            else:
                if len(comp_bytes) != compiled_bytes_spec:
                    _add_violation(
                        violations,
                        "4bpp_size",
                        aid,
                        f"{entry['compiled_4bpp']} size {len(comp_bytes)} B != "
                        f"tile_layout.compiled_bytes {compiled_bytes_spec} B",
                    )
                if cat == "dungeon_kits" and len(bin_bytes) != compiled_bytes_spec:
                    _add_violation(
                        violations,
                        "4bpp_size",
                        aid,
                        f"dungeon_kits yaze_4bpp_bin {entry['yaze_4bpp_bin']} size "
                        f"{len(bin_bytes)} B != tile_layout.compiled_bytes {compiled_bytes_spec} B",
                    )

        guardrails = entry.get("guardrails") or {}
        max_bytes = guardrails.get("max_bytes")
        if isinstance(max_bytes, int) and compiled_bytes_spec is not None and compiled_bytes_spec > max_bytes:
            _add_violation(
                violations,
                "4bpp_size",
                aid,
                f"compiled_bytes {compiled_bytes_spec} B exceeds guardrails.max_bytes {max_bytes} B",
            )

        # 3. Pixel-index validation (3BPP vs 4BPP)
        raw_allowed = guardrails.get("allowed_indices")
        if (
            not isinstance(raw_allowed, list)
            or not raw_allowed
            or any(not isinstance(v, int) or not (0 <= v <= 15) for v in raw_allowed)
        ):
            _add_violation(
                violations,
                "4bpp_indices",
                aid,
                f"Invalid guardrails.allowed_indices: {raw_allowed!r}",
            )
            continue

        allowed = set(raw_allowed)
        if cat == "dungeon_kits" and max(allowed) > 7:
            _add_violation(
                violations,
                "4bpp_indices",
                aid,
                f"dungeon_kits asset must enforce 3BPP indices 0..7; found {sorted(allowed)}",
            )

        if len(bin_bytes) % TILE_BYTES_4BPP == 0:
            bad, first_bad = _scan_4bpp_indices(bin_bytes, allowed)
            if bad:
                t_idx, x, y, px = first_bad  # type: ignore[misc]
                _add_violation(
                    violations,
                    "4bpp_indices",
                    aid,
                    f"{entry['yaze_4bpp_bin']} contains disallowed pixel indices {bad} "
                    f"(allowed {sorted(allowed)}); first at tile {t_idx} ({x},{y})={px}",
                )

        if kind == "linear_4bpp" and len(comp_bytes) % TILE_BYTES_4BPP == 0:
            bad_c, first_bad_c = _scan_4bpp_indices(comp_bytes, allowed)
            if bad_c:
                t_idx, x, y, px = first_bad_c  # type: ignore[misc]
                _add_violation(
                    violations,
                    "4bpp_indices",
                    aid,
                    f"{entry['compiled_4bpp']} contains disallowed pixel indices {bad_c} "
                    f"(allowed {sorted(allowed)}); first at tile {t_idx} ({x},{y})={px}",
                )

        if kind == "block_map" and len(bin_bytes) == expected_yaze_bytes:
            for blk in tl.get("blocks") or []:
                blk_allowed = blk.get("allowed_indices")
                if blk_allowed is None:
                    continue
                bset = set(blk_allowed)
                bad_b, first_bad_b = _scan_block_indices(
                    bin_bytes,
                    int(blk["sheet_x"]),
                    int(blk["sheet_y"]),
                    int(blk["width"]),
                    int(blk["height"]),
                    bset,
                )
                if bad_b:
                    px_x, px_y, px = first_bad_b  # type: ignore[misc]
                    _add_violation(
                        violations,
                        "4bpp_indices",
                        aid,
                        f"block '{blk.get('name', '?')}' contains disallowed pixel indices "
                        f"{bad_b} (allowed {sorted(bset)}) at ({px_x},{px_y})={px}",
                    )

    for d in mc_kit_dirs:
        if d.name not in registered_mc_dirs:
            _add_violation(
                violations,
                "mc_kits_registration",
                d.name,
                f"Unregistered mc_kits directory Data/graphics/editable/mc_kits/{d.name} "
                f"(missing category='dungeon_kits' entry in Data/graphics/yaze_editable_manifest.json)",
            )

    return {"mc_kits_dirs": len(mc_kit_dirs), "manifest_assets": len(assets)}


def _decode_3bpp_sha256(path: Path) -> str:
    grid = (
        sheet_codec.png_to_grid(path)
        if path.suffix.lower() == ".png"
        else sheet_codec.text_to_grid(path.read_text(encoding="utf-8"))
    )
    raw = bytes(sheet_codec.grid_to_sheet(grid))
    return hashlib.sha256(raw).hexdigest()


def check_kits_and_wall_profiles(
    root: Path,
    violations: list[dict[str, Any]],
) -> tuple[dict[str, Any], dict[tuple[int, int], list[dict[str, str]]]]:
    """Validate wall_profiles.json + kits/*.kit.json and return kit OOSG (world, sheet) claims."""
    kits_dir = root / "Dungeons/Data/kits"
    wp_dir = root / "Dungeons/Data/wall_profiles"
    wp_config = wp_dir / "wall_profiles.json"

    kit_oosg_claims: dict[tuple[int, int], list[dict[str, str]]] = collections.defaultdict(list)
    kits: list[dict[str, Any]] = []

    row_owners: dict[int, str] = {}
    pal_owners: dict[int, str] = {}
    sync_owners: dict[int, str] = {}
    sheet_claims: dict[tuple[int | None, int], tuple[str, str]] = {}

    if kits_dir.is_dir():
        for kf in sorted(kits_dir.glob("*.kit.json")):
            stem = kf.name[:-len(".kit.json")]
            try:
                k = json.loads(kf.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                _add_violation(violations, "kit_layout", stem, f"Malformed kit JSON: {exc}")
                continue

            if k.get("kit") != stem:
                _add_violation(
                    violations,
                    "kit_layout",
                    stem,
                    f"{kf.name}: kit field {k.get('kit')!r} != filename stem {stem!r}",
                )
            verdict = k.get("verdict")
            if verdict not in gwp.VERDICTS:
                _add_violation(
                    violations,
                    "kit_layout",
                    stem,
                    f"{kf.name}: invalid verdict {verdict!r} (expected one of {gwp.VERDICTS})",
                )

            try:
                row = gwp.hx(k.get("private_row"))
                sync_st = gwp.hx(k.get("sync_style"))
                base_bs = gwp.hx(k.get("base_blockset"))
                base_pal = gwp.hx(k.get("base_palette"))
                stream_bank = gwp.hx(k.get("stream_bank"))
            except (TypeError, ValueError) as exc:
                _add_violation(violations, "kit_layout", stem, f"{kf.name}: invalid hex field: {exc}")
                continue

            if base_bs is not None and (not (0 <= base_bs < UW_AA2_ROW_LIMIT) or base_bs in gwp.PRIVATE_ROWS):
                _add_violation(
                    violations,
                    "kit_layout",
                    stem,
                    f"{kf.name}: base_blockset ${base_bs:02X} invalid or uses a reserved private row",
                )
            if base_pal is not None and (not (0 <= base_pal < UW_PALETTE_SET_LIMIT) or base_pal in gwp.PRIVATE_PALETTES):
                _add_violation(
                    violations,
                    "kit_layout",
                    stem,
                    f"{kf.name}: base_palette ${base_pal:02X} out of UW bounds or uses private palette",
                )

            for r_raw in k.get("rooms") or []:
                try:
                    r_id = int(str(r_raw), 16)
                except ValueError:
                    _add_violation(violations, "kit_layout", stem, f"{kf.name}: invalid room id {r_raw!r}")
                    continue
                if not (0 <= r_id < gwp.ROOM_COUNT):
                    _add_violation(
                        violations,
                        "kit_layout",
                        stem,
                        f"{kf.name}: room ${r_id:03X} exceeds ALTTP UW room limit $000..${gwp.ROOM_COUNT - 1:03X}",
                    )

            for c_raw in k.get("classes") or []:
                try:
                    cid = int(str(c_raw), 16)
                except ValueError:
                    _add_violation(violations, "kit_layout", stem, f"{kf.name}: invalid class id {c_raw!r}")
                    continue
                if cid not in gwp.CLASSES:
                    _add_violation(
                        violations,
                        "kit_layout",
                        stem,
                        f"{kf.name}: object ${cid:03X} is not a WallSel selector class",
                    )

            pal = k.get("palette")
            epal = k.get("expanded_palette")
            sheets = k.get("sheets") or []
            oosg_remaps = k.get("oosg_remaps") or []
            cmap_raw = k.get("char_map") or {}
            types_raw = k.get("tile_types") or {}
            in_place_raw = k.get("in_place") or []

            has_direct_sheets = any(s.get("sheet") is not None for s in sheets)
            if row is None and (cmap_raw or has_direct_sheets or (sheets and sync_st is None)):
                _add_violation(
                    violations,
                    "kit_layout",
                    stem,
                    f"{kf.name}: sheets/char_map require private_row",
                )
            if types_raw and row is None and sync_st is None:
                _add_violation(
                    violations,
                    "kit_layout",
                    stem,
                    f"{kf.name}: tile_types require private_row or sync_style",
                )
            if oosg_remaps and sync_st is None:
                _add_violation(
                    violations,
                    "kit_layout",
                    stem,
                    f"{kf.name}: oosg_remaps require sync_style",
                )
            if (row is not None or pal or epal or oosg_remaps) and not k.get("profile"):
                _add_violation(
                    violations,
                    "kit_layout",
                    stem,
                    f"{kf.name}: routed kit missing profile binding",
                )
            if (row is not None or pal or epal or oosg_remaps) and verdict not in ("routed", "partial"):
                _add_violation(
                    violations,
                    "kit_layout",
                    stem,
                    f"{kf.name}: only routed/partial kits may claim private_row/palette/oosg_remaps",
                )

            if row is not None:
                if row not in gwp.PRIVATE_ROWS:
                    _add_violation(
                        violations,
                        "kit_layout",
                        stem,
                        f"{kf.name}: private_row ${row:02X} not in gen_wall_profiles.PRIVATE_ROWS "
                        f"({', '.join(f'${r:02X}' for r in sorted(gwp.PRIVATE_ROWS))})",
                    )
                elif row in row_owners:
                    _add_violation(
                        violations,
                        "kit_layout",
                        stem,
                        f"private_row ${row:02X} collision between '{row_owners[row]}' and '{stem}'",
                    )
                else:
                    row_owners[row] = stem

            if sync_st is not None:
                if not (0x80 <= sync_st <= 0xFF):
                    _add_violation(
                        violations,
                        "kit_layout",
                        stem,
                        f"{kf.name}: sync_style ${sync_st:02X} must be $80..$FF",
                    )
                elif sync_st in sync_owners:
                    _add_violation(
                        violations,
                        "kit_layout",
                        stem,
                        f"sync_style ${sync_st:02X} collision between '{sync_owners[sync_st]}' and '{stem}'",
                    )
                else:
                    sync_owners[sync_st] = stem

            if stream_bank is not None and stream_bank not in gwp.STREAM_BANK_RANGES:
                _add_violation(
                    violations,
                    "kit_layout",
                    stem,
                    f"{kf.name}: unsupported stream_bank ${stream_bank:02X}",
                )
            if stream_bank in gwp.SYNC_ONLY_STREAM_BANKS and sync_st is None:
                _add_violation(
                    violations,
                    "kit_layout",
                    stem,
                    f"{kf.name}: stream_bank ${stream_bank:02X} requires sync_style",
                )
            raw_slice = k.get("stream_slice")
            if raw_slice is not None:
                if isinstance(raw_slice, bool) or not isinstance(raw_slice, int):
                    _add_violation(
                        violations,
                        "kit_layout",
                        stem,
                        f"{kf.name}: stream_slice must be an integer",
                    )
                else:
                    eff_bank = stream_bank if stream_bank is not None else 0x45
                    if eff_bank in gwp.STREAM_BANK_RANGES:
                        slices = gwp.STREAM_BANK_RANGES[eff_bank]
                        if not 0 <= raw_slice < len(slices):
                            _add_violation(
                                violations,
                                "kit_layout",
                                stem,
                                f"{kf.name}: stream_slice {raw_slice} out of range for bank ${eff_bank:02X}",
                            )

            cmap = {int(c, 16): int(n, 16) for c, n in cmap_raw.items()}
            types = {int(c, 16): gwp.hx(t) for c, t in types_raw.items()}
            in_place = [int(str(c), 16) for c in in_place_raw]

            slots_seen: set[int] = set()
            for s in sheets:
                sid = gwp.hx(s.get("sheet"))
                rf = gwp.hx(s.get("remap_from"))
                slot = int(s["slot"])
                src_name = s.get("source")
                dec_sha = str(s.get("decoded_sha256") or "")

                if sid is not None:
                    if sid not in gwp.KIT_SHEETS:
                        _add_violation(
                            violations,
                            "kit_layout",
                            stem,
                            f"{kf.name}: sheet ${sid:02X} is reserved/unavailable (KIT_SHEETS="
                            f"{', '.join(f'${x:02X}' for x in sorted(gwp.KIT_SHEETS))}; "
                            f"$F5-$FC are non-kit owned)",
                        )
                    if not (3 <= slot <= 6) or slot in slots_seen:
                        _add_violation(
                            violations,
                            "kit_layout",
                            stem,
                            f"{kf.name}: sheet slot {slot} must be unique 3..6",
                        )
                else:
                    if rf is None:
                        _add_violation(
                            violations,
                            "kit_layout",
                            stem,
                            f"{kf.name}: slot {slot} needs either sheet or remap_from",
                        )
                    if slot not in (0, 1, 2, 3, 5, 6) or slot in slots_seen:
                        _add_violation(
                            violations,
                            "kit_layout",
                            stem,
                            f"{kf.name}: remap_from slot {slot} must be unique 0..3 or 5..6",
                        )
                slots_seen.add(slot)

                if not src_name:
                    _add_violation(violations, "kit_layout", stem, f"{kf.name}: slot {slot} missing source")
                else:
                    src_path = kits_dir / src_name
                    if not src_path.is_file():
                        _add_violation(
                            violations,
                            "kit_layout",
                            stem,
                            f"{kf.name}: missing sheet source Dungeons/Data/kits/{src_name}",
                        )
                    elif dec_sha:
                        actual_sha = _decode_3bpp_sha256(src_path)
                        if actual_sha != dec_sha:
                            _add_violation(
                                violations,
                                "kit_layout",
                                stem,
                                f"{kf.name}: {src_name} decoded sha {actual_sha[:12]} != declared {dec_sha[:12]}",
                            )

                if sid is not None:
                    world_key = DUNGEON_WORLD_ID if sid >= OOSG_WINDOW_BASE else None
                    claim_key = (world_key, sid)
                    if claim_key in sheet_claims:
                        prev_kit, prev_sha = sheet_claims[claim_key]
                        if prev_kit != stem and (not dec_sha or dec_sha != prev_sha):
                            _add_violation(
                                violations,
                                "kit_layout",
                                stem,
                                f"sheet ${sid:02X} collision between '{prev_kit}' (sha {prev_sha[:12]}) "
                                f"and '{stem}' (sha {dec_sha[:12]})",
                            )
                    else:
                        sheet_claims[claim_key] = (stem, dec_sha)
                    if sid >= OOSG_WINDOW_BASE:
                        kit_oosg_claims[(DUNGEON_WORLD_ID, sid)].append(
                            {"owner": f"kit:{stem}", "decoded_sha256": dec_sha, "source": f"Dungeons/Data/kits/{src_name}"}
                        )

                high = [gwp.hx(c) for c in s.get("high_palette_chars") or []]
                if high and (slot != 6 or any(c is None or c < 0x180 or c >= 0x1B0 for c in high)):
                    _add_violation(
                        violations,
                        "kit_layout",
                        stem,
                        f"{kf.name}: high_palette_chars only supports static slot-6 chars $180-$1AF",
                    )
                if len(set(high)) != len(high) or any(c not in cmap.values() or c not in types for c in high):
                    _add_violation(
                        violations,
                        "kit_layout",
                        stem,
                        f"{kf.name}: high_palette_chars must be unique mapped chars with tile_types",
                    )

            # char_map / in_place / tile_types ALTTP UW VRAM bounds
            for c, n in cmap.items():
                if not (0 <= c < UW_BG_CHAR_LIMIT) or not (0 <= n < UW_BG_CHAR_LIMIT):
                    _add_violation(
                        violations,
                        "kit_layout",
                        stem,
                        f"{kf.name}: char_map {c:03X}->{n:03X} outside ALTTP UW $000..$1FF VRAM",
                    )
                elif (n >> 6) not in slots_seen:
                    _add_violation(
                        violations,
                        "kit_layout",
                        stem,
                        f"{kf.name}: char {c:03X}->{n:03X} needs a kit sheet in slot {n >> 6}",
                    )
                if n in SLOT6_ANIM_PROTECTED:
                    _add_violation(
                        violations,
                        "kit_layout",
                        stem,
                        f"{kf.name}: char_map target ${n:03X} overwrites protected slot-6 animation $1B0-$1CF",
                    )
            if len(set(cmap.values())) != len(cmap):
                _add_violation(violations, "kit_layout", stem, f"{kf.name}: two chars map to one target")

            for c in in_place:
                if not (0 <= c < UW_BG_CHAR_LIMIT):
                    _add_violation(
                        violations,
                        "kit_layout",
                        stem,
                        f"{kf.name}: in_place char ${c:03X} outside ALTTP UW $000..$1FF VRAM",
                    )
                elif c in SLOT6_ANIM_PROTECTED:
                    _add_violation(
                        violations,
                        "kit_layout",
                        stem,
                        f"{kf.name}: in_place char ${c:03X} overwrites protected slot-6 animation $1B0-$1CF",
                    )

            for n, t in types.items():
                if not (0 <= n < UW_BG_CHAR_LIMIT) or t is None or not (0 <= t <= 0xFF):
                    _add_violation(
                        violations,
                        "kit_layout",
                        stem,
                        f"{kf.name}: bad tile_types entry {n:03X}={t}",
                    )

            # Palette & expanded_palette validation
            if pal and epal:
                _add_violation(
                    violations,
                    "kit_layout",
                    stem,
                    f"{kf.name}: cannot specify both palette and expanded_palette",
                )
            if pal:
                pid = gwp.hx(pal.get("id"))
                if pid not in gwp.PRIVATE_PALETTES:
                    _add_violation(
                        violations,
                        "kit_layout",
                        stem,
                        f"{kf.name}: palette ${pid:02X} not in PRIVATE_PALETTES "
                        f"({', '.join(f'${p:02X}' for p in sorted(gwp.PRIVATE_PALETTES))})",
                    )
                elif pid in pal_owners:
                    _add_violation(
                        violations,
                        "kit_layout",
                        stem,
                        f"private palette ${pid:02X} collision between '{pal_owners[pid]}' and '{stem}'",
                    )
                else:
                    pal_owners[pid] = stem
                copy_of = gwp.hx(pal.get("copy_of"))
                if copy_of is None or copy_of < 0 or copy_of >= UW_BG_PALETTE_LIMIT or copy_of % 2 != 0:
                    _add_violation(
                        violations,
                        "kit_layout",
                        stem,
                        f"{kf.name}: palette.copy_of {pal.get('copy_of')!r} outside UW palette offset table ($00..$26 even)",
                    )
                used: set[int] = set()
                for sp in pal.get("splices") or []:
                    rng = set(range(int(sp["first"]), int(sp["first"]) + len(sp["words"])))
                    if used & rng or (rng and (min(rng) < 0 or max(rng) >= gwp.PAL_WORDS)):
                        _add_violation(
                            violations,
                            "kit_layout",
                            stem,
                            f"{kf.name}: palette splices overlap or exceed {gwp.PAL_WORDS} words",
                        )
                    used |= rng

            if epal:
                if sync_st is None:
                    _add_violation(
                        violations,
                        "kit_layout",
                        stem,
                        f"{kf.name}: expanded_palette requires sync_style",
                    )
                copy_of = gwp.hx(epal.get("copy_of"))
                if copy_of is None or copy_of < 0 or copy_of >= UW_BG_PALETTE_LIMIT or copy_of % 2 != 0:
                    _add_violation(
                        violations,
                        "kit_layout",
                        stem,
                        f"{kf.name}: expanded_palette.copy_of {epal.get('copy_of')!r} outside UW palette offset table ($00..$26 even)",
                    )
                used = set()
                for sp in epal.get("splices") or []:
                    rng = set(range(int(sp["first"]), int(sp["first"]) + len(sp["words"])))
                    if used & rng or (rng and (min(rng) < 0 or max(rng) >= gwp.PAL_WORDS)):
                        _add_violation(
                            violations,
                            "kit_layout",
                            stem,
                            f"{kf.name}: expanded_palette splices overlap or exceed {gwp.PAL_WORDS} words",
                        )
                    used |= rng

            # oosg_remaps validation
            remap_keys_seen: set[tuple[int, int]] = set()
            for om in oosg_remaps:
                om_slot = int(om["slot"])
                om_rf = gwp.hx(om.get("remap_from"))
                om_sid = gwp.hx(om.get("oosg_sheet"))
                om_world = int(om.get("world", DUNGEON_WORLD_ID))
                om_src = str(om.get("source") or "")
                om_sha = str(om.get("decoded_sha256") or "")

                if om_slot not in range(8) or om_rf is None or om_sid is None:
                    _add_violation(violations, "kit_layout", stem, f"{kf.name}: malformed oosg_remaps {om!r}")
                    continue
                if not (OOSG_WINDOW_BASE <= om_sid <= OOSG_WINDOW_END) or not (0 <= om_world < OOSG_WORLD_COUNT):
                    _add_violation(
                        violations,
                        "kit_layout",
                        stem,
                        f"{kf.name}: oosg_remaps sheet ${om_sid:02X} world {om_world} outside $DF-$FE / 0..{OOSG_WORLD_COUNT - 1}",
                    )
                    continue
                if (om_slot, om_rf) in remap_keys_seen:
                    _add_violation(
                        violations,
                        "kit_layout",
                        stem,
                        f"{kf.name}: duplicate oosg_remaps (slot={om_slot}, remap_from=${om_rf:02X})",
                    )
                remap_keys_seen.add((om_slot, om_rf))

                if om_src:
                    src_p = _resolve_under(root, om_src)
                    if not src_p.is_file():
                        _add_violation(
                            violations,
                            "kit_layout",
                            stem,
                            f"{kf.name}: missing oosg_remaps source {om_src}",
                        )
                    elif om_sha:
                        actual_sha = _decode_3bpp_sha256(src_p)
                        if actual_sha != om_sha:
                            _add_violation(
                                violations,
                                "kit_layout",
                                stem,
                                f"{kf.name}: oosg_remaps {om_src} decoded sha {actual_sha[:12]} != {om_sha[:12]}",
                            )
                kit_oosg_claims[(om_world, om_sid)].append(
                    {"owner": f"kit:{stem}", "decoded_sha256": om_sha, "source": om_src}
                )

            k["_row"] = row
            kits.append(k)

    routed_rows = sorted(k["_row"] for k in kits if k.get("_row") is not None)
    expected_rows = list(range(gwp.KIT_ROW0, gwp.KIT_ROW0 + len(routed_rows)))
    if routed_rows != expected_rows:
        _add_violation(
            violations,
            "kit_layout",
            "kits",
            f"kit private_row values must be contiguous from ${gwp.KIT_ROW0:02X}, got "
            f"{[f'${r:02X}' for r in routed_rows]}",
        )

    # Validate wall_profiles.json and 1:1 kit bindings
    profiles_count = 0
    if not wp_config.is_file():
        _add_violation(violations, "wall_profiles", "wall_profiles.json", f"Missing {wp_config}")
    else:
        try:
            cfg = json.loads(wp_config.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            _add_violation(violations, "wall_profiles", "wall_profiles.json", f"Malformed JSON: {exc}")
            cfg = None

        if isinstance(cfg, dict):
            profiles = sorted(cfg.get("profiles") or [], key=lambda p: p["id"])
            profiles_count = len(profiles)
            ids = [p["id"] for p in profiles]
            if ids != list(range(1, len(ids) + 1)):
                _add_violation(
                    violations,
                    "wall_profiles",
                    "wall_profiles.json",
                    f"profile ids must be 1..N with no gaps, got {ids}",
                )
            by_name = {p["name"]: p for p in profiles}
            for p in profiles:
                wpath = wp_dir / p["words"]
                if not wpath.is_file():
                    _add_violation(
                        violations,
                        "wall_profiles",
                        p["name"],
                        f"Missing words file Dungeons/Data/wall_profiles/{p['words']}",
                    )
                    continue
                try:
                    wdoc = json.loads(wpath.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError) as exc:
                    _add_violation(violations, "wall_profiles", p["name"], f"Malformed {p['words']}: {exc}")
                    continue
                for o_hex, vals in (wdoc.get("classes") or {}).items():
                    o_id = int(o_hex, 16)
                    if o_id not in gwp.CLASSES:
                        _add_violation(
                            violations,
                            "wall_profiles",
                            p["name"],
                            f"{p['words']}: object {o_hex} is not a WallSel selector class",
                        )
                    elif len(vals) != gwp.span_words(o_id):
                        _add_violation(
                            violations,
                            "wall_profiles",
                            p["name"],
                            f"{p['words']}: object {o_hex} has {len(vals)} words, expected {gwp.span_words(o_id)}",
                        )

            room_owner: dict[tuple[int, str | None], str] = {}
            for g in cfg.get("groups") or []:
                pname = g.get("profile")
                if pname not in by_name:
                    _add_violation(
                        violations,
                        "wall_profiles",
                        g.get("name", "?"),
                        f"group {g.get('name')} references unknown profile {pname!r}",
                    )
                    continue
                world = g.get("world")
                if world not in (None, "abyss"):
                    _add_violation(
                        violations,
                        "wall_profiles",
                        g.get("name", "?"),
                        f"group {g.get('name')} has unsupported world {world!r}",
                    )
                if world == "abyss" and by_name[pname].get("kit"):
                    _add_violation(
                        violations,
                        "wall_profiles",
                        g.get("name", "?"),
                        f"group {g.get('name')}: world='abyss' must use a words-only profile",
                    )
                for r_hex in g.get("rooms") or []:
                    r_id = int(r_hex, 16)
                    if not (0 <= r_id < gwp.ROOM_COUNT):
                        _add_violation(
                            violations,
                            "wall_profiles",
                            g.get("name", "?"),
                            f"group {g.get('name')}: room ${r_id:03X} out of range",
                        )
                    # One Light World group plus one world='abyss' group per room (shared Kalyxo/Abyss rooms).
                    elif (r_id, world) in room_owner:
                        _add_violation(
                            violations,
                            "wall_profiles",
                            g.get("name", "?"),
                            f"room ${r_id:03X} appears in both '{room_owner[(r_id, world)]}' and '{g.get('name')}'",
                        )
                    else:
                        room_owner[(r_id, world)] = g.get("name", "?")

            by_kit = {k.get("kit"): k for k in kits}
            bound_kits: set[str] = set()
            for p in profiles:
                kname = p.get("kit")
                if not kname:
                    continue
                k = by_kit.get(kname)
                if k is None:
                    _add_violation(
                        violations,
                        "wall_profiles",
                        p["name"],
                        f"profile {p['name']} references unknown kit '{kname}'",
                    )
                    continue
                if k.get("profile") != p["name"]:
                    _add_violation(
                        violations,
                        "wall_profiles",
                        p["name"],
                        f"kit '{kname}' names profile {k.get('profile')!r}, not {p['name']!r}",
                    )
                if kname in bound_kits:
                    _add_violation(
                        violations,
                        "wall_profiles",
                        p["name"],
                        f"kit '{kname}' bound to multiple profiles",
                    )
                bound_kits.add(kname)

            for k in kits:
                kname = str(k.get("kit", "?"))
                if (k.get("_row") is not None or k.get("palette") or k.get("expanded_palette") or k.get("oosg_remaps")) and kname not in bound_kits:
                    _add_violation(
                        violations,
                        "wall_profiles",
                        kname,
                        f"routed kit '{kname}' has no profile binding it in wall_profiles.json",
                    )

    return {"kits": len(kits), "wall_profiles": profiles_count}, kit_oosg_claims


def check_oosg_specs(
    root: Path,
    kit_oosg_claims: dict[tuple[int, int], list[dict[str, str]]],
    violations: list[dict[str, Any]],
) -> dict[str, Any]:
    """Validate OOSG per-world custom sheet specs and cross-check against kit claims."""
    gfx_dir = root / "Data/graphics"
    spec_names = ("source_sprite_sheets.json", "snowpeak_sheet.json")

    # (world, sheet) -> list of claim dicts
    window_claims: dict[tuple[int, int], list[dict[str, str]]] = collections.defaultdict(list)
    legacy_claims: dict[tuple[int, str], str] = {}

    for name in spec_names:
        spec_path = gfx_dir / name
        if not spec_path.is_file():
            continue
        try:
            spec = json.loads(spec_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            _add_violation(violations, "oosg_layout", name, f"Malformed JSON: {exc}")
            continue

        if spec.get("schema_version") not in (1, 2) or not isinstance(spec.get("sheets"), list):
            _add_violation(violations, "oosg_layout", name, f"Invalid schema_version/sheets in {name}")
            continue

        for entry in spec["sheets"]:
            if not isinstance(entry, dict):
                _add_violation(violations, "oosg_layout", name, f"Invalid entry {entry!r}")
                continue
            src_rel = str(entry.get("source") or "")
            src_path = (spec_path.parent / src_rel).resolve() if src_rel else None
            if not src_rel or ".." in Path(src_rel).parts or Path(src_rel).is_absolute():
                _add_violation(violations, "oosg_layout", name, f"Invalid source path {src_rel!r}")
                continue
            if not _is_within(src_path, gfx_dir):
                _add_violation(violations, "oosg_layout", name, f"Source escapes Data/graphics/: {src_rel}")
                continue
            if not src_path.is_file():
                _add_violation(violations, "oosg_layout", name, f"Missing source file Data/graphics/{src_rel}")
                continue

            flag = str(entry.get("flag") or "")
            if flag and not FLAG_RE.fullmatch(flag):
                _add_violation(violations, "oosg_layout", name, f"Invalid flag name {flag!r}")

            if "global_sheet" in entry:
                gid = gwp.hx(entry["global_sheet"])
                if gid is None or not (OOSG_WINDOW_BASE <= gid <= OOSG_WINDOW_END):
                    _add_violation(
                        violations,
                        "oosg_layout",
                        name,
                        f"global_sheet {entry['global_sheet']!r} outside $DF-$FE",
                    )
                    continue
                worlds = entry.get("worlds")
                if (
                    not isinstance(worlds, list)
                    or not worlds
                    or any(not isinstance(w, int) or not (0 <= w < OOSG_WORLD_COUNT) for w in worlds)
                    or len(set(worlds)) != len(worlds)
                ):
                    _add_violation(
                        violations,
                        "oosg_layout",
                        name,
                        f"global_sheet ${gid:02X}: worlds must be unique ints in 0..3, got {worlds!r}",
                    )
                    continue

                dec_sha = str(entry.get("decoded_sha256") or "")
                if not SHA256_RE.fullmatch(dec_sha):
                    _add_violation(
                        violations,
                        "oosg_layout",
                        name,
                        f"global_sheet ${gid:02X}: invalid decoded_sha256 {dec_sha!r}",
                    )
                else:
                    actual_sha = _decode_3bpp_sha256(src_path)
                    if actual_sha != dec_sha:
                        _add_violation(
                            violations,
                            "oosg_layout",
                            name,
                            f"global_sheet ${gid:02X} ({src_rel}): decoded sha {actual_sha[:12]} != {dec_sha[:12]}",
                        )

                for w in worlds:
                    window_claims[(w, gid)].append(
                        {"owner": f"{name}:{src_rel}", "flag": flag, "decoded_sha256": dec_sha}
                    )
            elif "sprite_sheet" in entry:
                sid = gwp.hx(entry["sprite_sheet"])
                if sid is None or not (0x0C <= sid <= 0x66):
                    _add_violation(
                        violations,
                        "oosg_layout",
                        name,
                        f"sprite_sheet {entry['sprite_sheet']!r} outside $0C-$66",
                    )
                    continue
                gid = sid + 0x73
                if (gid, flag) in legacy_claims:
                    _add_violation(
                        violations,
                        "oosg_layout",
                        name,
                        f"duplicate legacy sprite sheet ${sid:02X} (global ${gid:02X}) flag={flag!r}",
                    )
                legacy_claims[(gid, flag)] = src_rel
            else:
                _add_violation(
                    violations,
                    "oosg_layout",
                    name,
                    f"sheet entry missing global_sheet/sprite_sheet: {entry!r}",
                )

    # Validate per-(world, sheet) uniqueness & capacity inside OOSG specs
    world_sheets: dict[int, set[int]] = {w: set() for w in range(OOSG_WORLD_COUNT)}
    for (w, gid), items in sorted(window_claims.items()):
        world_sheets[w].add(gid)
        by_flag: dict[str, list[dict[str, str]]] = collections.defaultdict(list)
        for item in items:
            by_flag[item["flag"]].append(item)
        for fl, fl_items in by_flag.items():
            if len(fl_items) > 1:
                owners = ", ".join(i["owner"] for i in fl_items)
                _add_violation(
                    violations,
                    "oosg_layout",
                    f"world{w}_sheet_{gid:02X}",
                    f"duplicate OOSG claim on (world={w}, sheet=${gid:02X}, flag={fl or 'none'}): {owners}",
                )
        flagged_variants = [fl for fl in by_flag if fl]
        if len(flagged_variants) > 1:
            _add_violation(
                violations,
                "oosg_layout",
                f"world{w}_sheet_{gid:02X}",
                f"multiple flagged variants on (world={w}, sheet=${gid:02X}): {flagged_variants}",
            )

    # Cross-check kit OOSG claims against source_sprite_sheets / snowpeak_sheet
    for (w, gid), k_items in sorted(kit_oosg_claims.items()):
        world_sheets[w].add(gid)
        # Distinct content check across kit claims themselves
        shas = {i["decoded_sha256"] for i in k_items if i["decoded_sha256"]}
        if len(shas) > 1 or (len(k_items) > 1 and not shas):
            _add_violation(
                violations,
                "oosg_layout",
                f"world{w}_sheet_{gid:02X}",
                f"conflicting kit OOSG content on (world={w}, sheet=${gid:02X}): "
                f"{[i['owner'] for i in k_items]}",
            )
        spec_items = window_claims.get((w, gid), [])
        for ki in k_items:
            for si in spec_items:
                if not ki["decoded_sha256"] or ki["decoded_sha256"] != si["decoded_sha256"]:
                    # A kit claiming an unflagged/flagged OOSG slot that also exists in source_sprite_sheets
                    # must match the exact decoded_sha256 (e.g. D8 $EC/$EE/$EF/$F0/$F1).
                    if not si["flag"] or si["decoded_sha256"] != ki["decoded_sha256"]:
                        _add_violation(
                            violations,
                            "oosg_layout",
                            f"world{w}_sheet_{gid:02X}",
                            f"OOSG (world={w}, sheet=${gid:02X}) content collision between "
                            f"{ki['owner']} ({ki['decoded_sha256'][:12]}) and {si['owner']} ({si['decoded_sha256'][:12]})",
                        )

    for w, sids in sorted(world_sheets.items()):
        if len(sids) > OOSG_WINDOW_CAPACITY:
            _add_violation(
                violations,
                "oosg_layout",
                f"world_{w}",
                f"world {w} claims {len(sids)} OOSG $DF-$FE sheets (capacity {OOSG_WINDOW_CAPACITY})",
            )

    # Validate dungeon_bg_sheets.json if present
    dbg_path = gfx_dir / "dungeon_bg_sheets.json"
    if dbg_path.is_file():
        try:
            dbg = json.loads(dbg_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            _add_violation(violations, "dungeon_bg_sheets", "dungeon_bg_sheets.json", f"Malformed JSON: {exc}")
        else:
            declared_sheets: set[int] = set()
            for s in dbg.get("sheets") or []:
                gid = gwp.hx(s.get("global_sheet"))
                if gid is None or not (0 <= gid < 0xFF):
                    _add_violation(
                        violations,
                        "dungeon_bg_sheets",
                        "dungeon_bg_sheets.json",
                        f"invalid global_sheet {s.get('global_sheet')!r}",
                    )
                elif gid in declared_sheets:
                    _add_violation(
                        violations,
                        "dungeon_bg_sheets",
                        "dungeon_bg_sheets.json",
                        f"duplicate global_sheet ${gid:02X}",
                    )
                else:
                    declared_sheets.add(gid)
                    if gid in PROTECTED_GLOBAL_SHEETS and not s.get("allow_shared_global"):
                        _, role = PROTECTED_GLOBAL_SHEETS[gid]
                        _add_violation(
                            violations,
                            "protected_global_sheet",
                            f"sheet_{gid:02X}",
                            f"dungeon_bg_sheets.json claims protected shared global sheet ${gid:02X} ({role}) without allow_shared_global=true",
                        )
            seen_tiles: set[tuple[int, int]] = set()
            for p in dbg.get("patches") or []:
                pname = str(p.get("name") or "?")
                sid = gwp.hx(p.get("sheet"))
                if sid is not None and sid in PROTECTED_GLOBAL_SHEETS and not p.get("allow_shared_global"):
                    _, role = PROTECTED_GLOBAL_SHEETS[sid]
                    _add_violation(
                        violations,
                        "protected_global_sheet",
                        pname,
                        f"patch {pname} targets protected shared global sheet ${sid:02X} ({role}); isolate to OOSG $DF-$FE instead",
                    )
                if sid not in declared_sheets:
                    _add_violation(
                        violations,
                        "dungeon_bg_sheets",
                        pname,
                        f"patch {pname} targets undeclared sheet {p.get('sheet')!r}",
                    )
                src_rel = p.get("source")
                if src_rel and not (gfx_dir / str(src_rel)).is_file():
                    _add_violation(
                        violations,
                        "dungeon_bg_sheets",
                        pname,
                        f"missing patch source Data/graphics/{src_rel}",
                    )
                tile_list = list(p.get("tiles") or [])
                if p.get("tile") is not None:
                    tile_list.append(p["tile"])
                for t_raw in tile_list:
                    tid = gwp.hx(t_raw)
                    if tid is None or not (0 <= tid < 64):
                        _add_violation(
                            violations,
                            "dungeon_bg_sheets",
                            pname,
                            f"patch {pname} tile {t_raw!r} outside 0..$3F",
                        )
                    elif sid is not None and (sid, tid) in seen_tiles:
                        _add_violation(
                            violations,
                            "dungeon_bg_sheets",
                            pname,
                            f"duplicate patch claim on sheet ${sid:02X} tile ${tid:02X}",
                        )
                    elif sid is not None:
                        seen_tiles.add((sid, tid))

    return {f"world_{w}_sheets": len(sids) for w, sids in sorted(world_sheets.items())}


def _read_global_sheet_snes(rom: bytes, ptrs: tuple[int, int, int], sid: int) -> int:
    return (rom[ptrs[0] + sid] << 16) | (rom[ptrs[1] + sid] << 8) | rom[ptrs[2] + sid]


def check_rom_protected_global_sheets(
    rom_path: Path,
    violations: list[dict[str, Any]],
) -> dict[str, Any]:
    """Verify core shared global BG sheets ($00..$DE) are uncorrupted in base ROM."""
    if not rom_path.is_file():
        _add_violation(
            violations,
            "protected_global_sheet",
            rom_path.name,
            f"ROM not found for global-sheet verification: {rom_path}",
        )
        return {"checked_sheets": 0}

    rom = rom_path.read_bytes()
    has_b23 = len(rom) >= 0x120000 and any(rom[0x11FD00 + i] for i in range(0xDF))
    checked = 0
    for sid, (expected_spec, role) in sorted(PROTECTED_GLOBAL_SHEETS.items()):
        expected_shas = (expected_spec,) if isinstance(expected_spec, str) else expected_spec
        tables: list[tuple[str, tuple[int, int, int]]] = [("VAN", PC_VAN_SHEET_PTRS)]
        if has_b23:
            tables.append(("B23", PC_B23_SHEET_PTRS))
        for tbl_name, ptrs in tables:
            snes = _read_global_sheet_snes(rom, ptrs, sid)
            pc = ((snes >> 16) & 0x7F) * 0x8000 + ((snes & 0xFFFF) - 0x8000)
            if (snes & 0xFFFF) < 0x8000 or pc < 0 or pc >= len(rom):
                _add_violation(
                    violations,
                    "protected_global_sheet",
                    f"sheet_{sid:02X}",
                    f"{tbl_name} pointer for protected shared global sheet ${sid:02X} ({role}) is invalid: ${snes:06X}",
                )
                continue
            try:
                raw, _ = lz2.decompress(rom[pc:], max_output=0x600)
            except Exception as exc:  # noqa: BLE001
                _add_violation(
                    violations,
                    "protected_global_sheet",
                    f"sheet_{sid:02X}",
                    f"{tbl_name} protected shared global sheet ${sid:02X} ({role}) at ${snes:06X} failed LZ2 decode: {exc}",
                )
                continue
            actual_sha = hashlib.sha256(raw[:0x600]).hexdigest()
            if len(raw) < 0x600 or actual_sha not in expected_shas:
                expected_label = " or ".join(s[:12] for s in expected_shas)
                _add_violation(
                    violations,
                    "protected_global_sheet",
                    f"sheet_{sid:02X}",
                    f"{tbl_name} protected shared global sheet ${sid:02X} ({role}) modified/clobbered at ${snes:06X} "
                    f"(sha256={actual_sha[:12]} != expected {expected_label}); "
                    "keep common water/grass/terrain sheets intact and isolate new art to OOSG $DF-$FE",
                )
        checked += 1
    return {"checked_sheets": checked}


def validate_repo(root: Path, *, rom_path: Path | None = None) -> dict[str, Any]:
    root = root.resolve()
    violations: list[dict[str, Any]] = []

    manifest_summary = check_manifest_and_mc_kits(root, violations)
    kit_summary, kit_oosg_claims = check_kits_and_wall_profiles(root, violations)
    oosg_summary = check_oosg_specs(root, kit_oosg_claims, violations)
    rom_summary = (
        check_rom_protected_global_sheets(rom_path.resolve(), violations)
        if rom_path is not None
        else {"checked_sheets": 0}
    )

    return {
        "ok": len(violations) == 0,
        "root": str(root),
        "summary": {
            **manifest_summary,
            **kit_summary,
            **rom_summary,
            "oosg_world_claims": oosg_summary,
        },
        "violations": violations,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", type=Path, default=REPO_ROOT, help="Repository root directory")
    parser.add_argument("--rom", type=Path, default=None, help="Optional base/project ROM to verify protected shared global sheets ($00..$DE)")
    parser.add_argument("--json", action="store_true", help="Emit structured JSON report")
    args = parser.parse_args(argv)

    report = validate_repo(args.root, rom_path=args.rom)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        s = report["summary"]
        if report["ok"]:
            print(
                f"[ok] VRAM/graphics layout clean: {s['mc_kits_dirs']} mc_kits dir(s), "
                f"{s['manifest_assets']} manifest asset(s), {s['kits']} kit(s), "
                f"{s['wall_profiles']} wall profile(s), OOSG worlds={s['oosg_world_claims']}"
            )
        else:
            print(
                f"[FAIL] {len(report['violations'])} VRAM/graphics layout violation(s):",
                file=sys.stderr,
            )
            for v in report["violations"]:
                print(
                    f"  - [{v['check']}] {v['asset']}: {v['message']}",
                    file=sys.stderr,
                )
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

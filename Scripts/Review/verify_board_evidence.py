#!/usr/bin/env python3
"""Read-only evidence & pixel-truth auditor for Oracle of Secrets Review Boards v2.

Verifies:
  (a) playtest.rom exists locally and matches playtest.rom_sha256 when declared;
  (b) sibling .build.json receipt base_rom.sha256 aligns with subject.candidate_sha256
      or board baseline_sha256 lineage (catching stale playtest builds);
  (c) with --landed-render / --candidate-render (+ optional --crop x,y,w,h), verifies
      landed vs candidate renders actually differ pixel-wise (pixel_diff_count > 0) and
      no board panel claiming CURRENT/BEFORE actually matches candidate instead of landed;
  (d) flags source_kind='concept' media labeled CURRENT/LIVE/PACKED or playable_rom
      boards with concept-only media.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import sys
from typing import Any

_REVIEW_DIR = Path(__file__).resolve().parent
if str(_REVIEW_DIR) not in sys.path:
    sys.path.insert(0, str(_REVIEW_DIR))

import factory_gate  # noqa: E402
import publish_board  # noqa: E402

SCHEMA_ID = "oos.board_evidence_audit.v1"
CURRENT_BEFORE_RE = re.compile(r"(?<![A-Za-z0-9])(?:CURRENT|BEFORE)(?![A-Za-z0-9])", re.IGNORECASE)
COMPARISON_PAIR_RE = re.compile(
    r"(?<![A-Za-z0-9])(?:AFTER|CANDIDATE|VS|COMPARISON)(?![A-Za-z0-9])",
    re.IGNORECASE,
)


def parse_crop(text: str) -> tuple[int, int, int, int]:
    """Parse `--crop x,y,w,h` into a 4-tuple of ints."""
    parts = [p.strip() for p in text.split(",")]
    if len(parts) != 4:
        raise ValueError(f"Invalid --crop '{text}': expected x,y,w,h")
    try:
        x, y, w, h = (int(p, 0) for p in parts)
    except ValueError as exc:
        raise ValueError(f"Invalid --crop '{text}': values must be integers") from exc
    if x < 0 or y < 0 or w <= 0 or h <= 0:
        raise ValueError(f"Invalid --crop '{text}': require x>=0, y>=0, w>0, h>0")
    return x, y, w, h


def resolve_board_path(board_arg: str, bundle_dir: Path | None = None) -> Path:
    """Resolve `--board <board.json|dir|id>` to a board.json path."""
    raw = Path(board_arg).expanduser()
    if raw.is_file():
        return raw.resolve()
    if raw.is_dir() and (raw / "board.json").is_file():
        return (raw / "board.json").resolve()

    if not publish_board.valid_board_id(board_arg):
        raise FileNotFoundError(f"Board path not found and invalid board id: {board_arg}")

    bdir = (bundle_dir or factory_gate.DEFAULT_BUNDLE).expanduser()
    if (bdir / "project.yaze").is_file():
        review_root = publish_board.resolve_default_dest(bdir)
    else:
        review_root = bdir / ".workspace" / "yaze" / "review_boards"
    candidate = review_root / board_arg / "board.json"
    if candidate.is_file():
        return candidate.resolve()
    raise FileNotFoundError(f"Could not resolve board '{board_arg}' (checked {candidate})")


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _load_rgb(path: Path, crop: tuple[int, int, int, int] | None = None):
    from PIL import Image

    with Image.open(path) as img:
        rgb = img.convert("RGB")
        if crop is not None:
            x, y, w, h = crop
            iw, ih = rgb.size
            if x + w > iw or y + h > ih:
                raise ValueError(
                    f"Crop ({x},{y},{w},{h}) exceeds image {path.name} size ({iw}x{ih})"
                )
            rgb = rgb.crop((x, y, x + w, y + h))
        return rgb.copy()


def count_pixel_diffs(img_a, img_b) -> tuple[int, int]:
    """Count RGB pixels that differ between two same-sized Pillow RGB images."""
    if img_a.size != img_b.size:
        raise ValueError(f"Image size mismatch: {img_a.size} vs {img_b.size}")
    raw_a = img_a.tobytes()
    raw_b = img_b.tobytes()
    w, h = img_a.size
    total = w * h
    if raw_a == raw_b:
        return 0, total
    # Fast byte-chunk comparison per RGB triple using ImageChops when available
    from PIL import ImageChops

    diff = ImageChops.difference(img_a, img_b).convert("L")
    hist = diff.histogram()
    identical = hist[0] if hist else 0
    return total - identical, total


def find_exact_subimage(haystack, needle, *, max_hits: int = 4) -> list[list[int]]:
    """Find exact (x, y) placements of RGB `needle` inside RGB `haystack`."""
    hw, hh = haystack.size
    nw, nh = needle.size
    if nw > hw or nh > hh or nw == 0 or nh == 0:
        return []
    h_bytes = haystack.tobytes()
    n_bytes = needle.tobytes()
    h_stride = hw * 3
    n_stride = nw * 3
    first_row = n_bytes[:n_stride]
    hits: list[list[int]] = []

    for y in range(hh - nh + 1):
        row_start = y * h_stride
        row_slice = h_bytes[row_start : row_start + h_stride]
        pos = 0
        while True:
            idx = row_slice.find(first_row, pos)
            if idx < 0:
                break
            if idx % 3 == 0:
                x = idx // 3
                if x + nw <= hw:
                    matched = True
                    for r in range(1, nh):
                        hs = (y + r) * h_stride + idx
                        ns = r * n_stride
                        if h_bytes[hs : hs + n_stride] != n_bytes[ns : ns + n_stride]:
                            matched = False
                            break
                    if matched:
                        hits.append([x, y])
                        if len(hits) >= max_hits:
                            return hits
            pos = idx + 3
    return hits


def _panel_claims_current_or_before(item: dict[str, Any]) -> tuple[bool, bool]:
    """Return (claims_current_or_before, is_comparison_pair)."""
    caption = str(item.get("caption") or "")
    rel_path = str(item.get("path") or "")
    stem = Path(rel_path).stem if rel_path else ""
    combined = f"{caption} {stem}"
    claims = bool(CURRENT_BEFORE_RE.search(combined))
    is_pair = (
        str(item.get("source_kind") or "") == "comparison"
        or bool(COMPARISON_PAIR_RE.search(combined))
    )
    return claims, is_pair


def run_pixel_checks(
    board: dict[str, Any],
    board_dir: Path,
    *,
    landed_render: Path | None,
    candidate_render: Path | None,
    crop: tuple[int, int, int, int] | None = None,
) -> tuple[list[str], list[str], dict[str, Any]]:
    """Run landed-vs-candidate pixel diff and panel CURRENT/BEFORE truth checks."""
    errors: list[str] = []
    warnings: list[str] = []
    info: dict[str, Any] = {
        "performed": False,
        "crop": list(crop) if crop is not None else None,
        "landed_render": str(landed_render) if landed_render is not None else None,
        "candidate_render": str(candidate_render) if candidate_render is not None else None,
        "pixel_diff_count": None,
        "total_pixels": None,
        "pixel_diff_ratio": None,
        "renders_differ": None,
        "panels": [],
        "mislabeled_panels": [],
    }
    if landed_render is None and candidate_render is None:
        return errors, warnings, info
    if landed_render is None or candidate_render is None:
        warnings.append(
            "Both --landed-render and --candidate-render are required for pixel comparison; skipped pixel checks"
        )
        return errors, warnings, info

    for label, rpath in (("landed_render", landed_render), ("candidate_render", candidate_render)):
        if not rpath.is_file():
            errors.append(f"{label} file not found: {rpath}")
    if errors:
        return errors, warnings, info

    try:
        landed_img = _load_rgb(landed_render, crop=crop)
        candidate_img = _load_rgb(candidate_render, crop=crop)
    except Exception as exc:
        errors.append(f"Failed to load render image(s): {exc}")
        return errors, warnings, info

    info["performed"] = True
    info["landed_size"] = list(landed_img.size)
    info["candidate_size"] = list(candidate_img.size)
    info["landed_pixels_sha256"] = _sha256_bytes(landed_img.tobytes())
    info["candidate_pixels_sha256"] = _sha256_bytes(candidate_img.tobytes())

    if landed_img.size != candidate_img.size:
        errors.append(
            f"Render dimension mismatch: landed {landed_img.size[0]}x{landed_img.size[1]} "
            f"!= candidate {candidate_img.size[0]}x{candidate_img.size[1]}"
        )
        return errors, warnings, info

    diff_count, total_pixels = count_pixel_diffs(landed_img, candidate_img)
    diff_ratio = round(diff_count / (total_pixels or 1), 6)
    info["pixel_diff_count"] = diff_count
    info["total_pixels"] = total_pixels
    info["pixel_diff_ratio"] = diff_ratio
    info["renders_differ"] = diff_count > 0

    if diff_count == 0:
        errors.append(
            "Landed and candidate renders are pixel-identical (pixel_diff_count == 0); "
            "no visible change in rendered target/crop"
        )

    media_items = [m for m in (board.get("media") or []) if isinstance(m, dict)]
    for idx, item in enumerate(media_items):
        rel = str(item.get("path") or "")
        if not rel or not rel.lower().endswith(".png"):
            continue
        panel_path = (board_dir / rel).resolve()
        claims_cur, is_pair = _panel_claims_current_or_before(item)
        panel_entry: dict[str, Any] = {
            "index": idx,
            "path": rel,
            "caption": str(item.get("caption") or ""),
            "source_kind": item.get("source_kind"),
            "claims_current_or_before": claims_cur,
            "is_comparison_pair": is_pair,
            "exists": panel_path.is_file(),
            "matched_candidate_instead_of_landed": False,
        }
        if not panel_path.is_file():
            warnings.append(f"Board media[{idx}] PNG missing on disk: {rel}")
            info["panels"].append(panel_entry)
            continue

        try:
            panel_img = _load_rgb(panel_path, crop=None)
        except Exception as exc:
            warnings.append(f"Could not decode board media[{idx}] ({rel}): {exc}")
            info["panels"].append(panel_entry)
            continue

        pw, ph = panel_img.size
        lw, lh = landed_img.size
        panel_entry["size"] = [pw, ph]

        if (pw, ph) == (lw, lh):
            diff_landed, ptotal = count_pixel_diffs(panel_img, landed_img)
            diff_cand, _ = count_pixel_diffs(panel_img, candidate_img)
            panel_entry["mode"] = "direct"
            panel_entry["diff_vs_landed"] = diff_landed
            panel_entry["diff_vs_candidate"] = diff_cand
            if (
                claims_cur
                and diff_count > 0
                and diff_cand < diff_landed
                and (diff_cand == 0 or diff_cand / (ptotal or 1) <= 0.01)
            ):
                panel_entry["matched_candidate_instead_of_landed"] = True
                info["mislabeled_panels"].append(rel)
                errors.append(
                    f"media[{idx}] ({rel}) claims CURRENT/BEFORE but matches candidate_render "
                    f"(diff_vs_candidate={diff_cand}, diff_vs_landed={diff_landed})"
                )
        elif pw <= lw and ph <= lh:
            landed_hits = find_exact_subimage(landed_img, panel_img)
            cand_hits = find_exact_subimage(candidate_img, panel_img)
            panel_entry["mode"] = "panel_in_render"
            panel_entry["landed_matches"] = landed_hits
            panel_entry["candidate_matches"] = cand_hits
            if claims_cur and diff_count > 0 and cand_hits and not landed_hits:
                panel_entry["matched_candidate_instead_of_landed"] = True
                info["mislabeled_panels"].append(rel)
                errors.append(
                    f"media[{idx}] ({rel}) claims CURRENT/BEFORE but matches candidate_render "
                    f"at {cand_hits[0]} (not found in landed_render)"
                )
        elif pw >= lw and ph >= lh:
            landed_hits = find_exact_subimage(panel_img, landed_img)
            cand_hits = find_exact_subimage(panel_img, candidate_img)
            panel_entry["mode"] = "render_in_panel"
            panel_entry["landed_matches"] = landed_hits
            panel_entry["candidate_matches"] = cand_hits
            if (
                claims_cur
                and not is_pair
                and diff_count > 0
                and cand_hits
                and not landed_hits
            ):
                panel_entry["matched_candidate_instead_of_landed"] = True
                info["mislabeled_panels"].append(rel)
                errors.append(
                    f"media[{idx}] ({rel}) claims CURRENT/BEFORE but embeds candidate_render "
                    f"at {cand_hits[0]} instead of landed_render"
                )
        else:
            panel_entry["mode"] = "incompatible_dimensions"

        info["panels"].append(panel_entry)

    return errors, warnings, info


def audit_board_evidence(
    board_path: Path,
    *,
    bundle_dir: Path | None = None,
    landed_render: Path | None = None,
    candidate_render: Path | None = None,
    crop: tuple[int, int, int, int] | None = None,
) -> dict[str, Any]:
    """Run all read-only evidence checks against a Review Board v2 packet."""
    board = json.loads(board_path.read_text(encoding="utf-8"))
    if not isinstance(board, dict):
        raise ValueError(f"{board_path} is not a JSON object")

    tier = factory_gate.infer_readiness_tier(board)
    errors: list[str] = []
    warnings: list[str] = []

    # (a) & (b): playtest.rom existence, rom_sha256, and sibling .build.json lineage
    pt_errors, pt_warnings, playtest_lineage = factory_gate.inspect_playtest_lineage(
        board, require_rom_exists=True, strict=False
    )
    errors.extend(pt_errors)
    warnings.extend(pt_warnings)

    if bundle_dir is not None:
        live_rom = bundle_dir.expanduser() / "rom"
        if live_rom.is_file():
            playtest_lineage["live_bundle_rom_sha256"] = factory_gate._sha256_file(live_rom)

    claim_errors, progression_claims = factory_gate.inspect_progression_claims(board, playtest_lineage)
    errors.extend(claim_errors)

    # (c): pixel-truth checks when landed & candidate renders are supplied
    px_errors, px_warnings, pixel_checks = run_pixel_checks(
        board,
        board_path.parent,
        landed_render=landed_render,
        candidate_render=candidate_render,
        crop=crop,
    )
    errors.extend(px_errors)
    warnings.extend(px_warnings)

    # (d): source_kind concept-mislabel and playable_rom concept-only flags
    sk_errors, sk_warnings, concept_flags = factory_gate.inspect_media_source_kinds(
        board, tier=tier, strict=True
    )
    errors.extend(sk_errors)
    warnings.extend(sk_warnings)

    return {
        "schema": SCHEMA_ID,
        "board_id": str(board.get("id") or board_path.parent.name),
        "board_path": str(board_path),
        "readiness_tier": tier,
        "ok": len(errors) == 0,
        "errors": errors,
        "warnings": warnings,
        "playtest_lineage": playtest_lineage,
        "progression_claims": progression_claims,
        "pixel_checks": pixel_checks,
        "concept_flags": concept_flags,
    }


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument(
        "--board",
        required=True,
        help="Path to board.json, board folder, or board ID inside --bundle.",
    )
    ap.add_argument(
        "--bundle",
        type=Path,
        default=None,
        help="Optional project bundle directory (.yazeproj) for board ID resolution.",
    )
    ap.add_argument(
        "--landed-render",
        type=Path,
        default=None,
        help="Optional landed ROM PNG render for pixel-truth checks.",
    )
    ap.add_argument(
        "--candidate-render",
        type=Path,
        default=None,
        help="Optional candidate ROM PNG render for pixel-truth checks.",
    )
    ap.add_argument(
        "--crop",
        default="",
        help="Optional crop x,y,w,h applied to landed and candidate renders.",
    )
    ap.add_argument(
        "--json",
        action="store_true",
        help="Emit structured oos.board_evidence_audit.v1 JSON to stdout.",
    )
    return ap


def main(argv: list[str] | None = None) -> int:
    ap = build_parser()
    args = ap.parse_args(argv)

    try:
        board_path = resolve_board_path(args.board, bundle_dir=args.bundle)
        crop = parse_crop(args.crop) if args.crop else None
        result = audit_board_evidence(
            board_path,
            bundle_dir=args.bundle,
            landed_render=args.landed_render.expanduser().resolve() if args.landed_render else None,
            candidate_render=args.candidate_render.expanduser().resolve() if args.candidate_render else None,
            crop=crop,
        )
    except (FileNotFoundError, ValueError, json.JSONDecodeError) as exc:
        err_payload = {
            "schema": SCHEMA_ID,
            "ok": False,
            "errors": [str(exc)],
            "warnings": [],
            "playtest_lineage": {},
            "pixel_checks": {"performed": False},
            "concept_flags": {},
        }
        if args.json:
            print(json.dumps(err_payload, indent=2))
        else:
            print(f"[BoardEvidence] ERROR: {exc}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(result, indent=2))
    else:
        status = "PASS" if result["ok"] else "FAIL"
        print(
            f"[BoardEvidence] {status} board={result['board_id']} "
            f"tier={result['readiness_tier']} errors={len(result['errors'])} "
            f"warnings={len(result['warnings'])}"
        )
        for err in result["errors"]:
            print(f"  ERROR: {err}", file=sys.stderr)
        for warn in result["warnings"]:
            print(f"  WARN: {warn}", file=sys.stderr)
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Factory Exit Gate for Oracle of Secrets Review Boards v2.

Prevents broken renders, black captures, stale baselines, and phone-unfriendly
megaboards without single-panel media from silently graduating to `current`.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import struct
import sys
from typing import Any

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
VALID_TIERS = ("design_pick", "art_audition", "playable_rom")
DEFAULT_BUNDLE = Path(
    "~/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj"
).expanduser()


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _parse_png_ihdr(path: Path) -> tuple[int, int]:
    data = path.read_bytes()
    if len(data) < 24 or data[:8] != PNG_SIGNATURE or data[12:16] != b"IHDR":
        raise ValueError(f"{path.name}: not a valid PNG")
    return struct.unpack(">II", data[16:24])


def _inspect_png_pixels(path: Path) -> dict[str, Any]:
    """Decode PNG via Pillow (when available) to catch black/glitch captures."""
    w, h = _parse_png_ihdr(path)
    info: dict[str, Any] = {
        "width": w,
        "height": h,
        "all_black": False,
        "uniform": False,
        "neon_ratio": 0.0,
    }
    try:
        from PIL import Image
    except ImportError:
        return info

    with Image.open(path) as img:
        rgb = img.convert("RGB")
        # Downsample very large sheets only if huge, preserving full fidelity up to 1024px.
        sample = rgb
        if max(w, h) > 1024:
            scale_div = max(1, max(w, h) // 1024)
            sample = rgb.resize((max(1, w // scale_div), max(1, h // scale_div)), Image.NEAREST)
        extrema = sample.getextrema()
        # extrema is [(rmin, rmax), (gmin, gmax), (bmin, bmax)]
        if all(lo == 0 and hi == 0 for lo, hi in extrema):
            info["all_black"] = True
            info["uniform"] = True
            return info
        if all(lo == hi for lo, hi in extrema):
            info["uniform"] = True

        # Neon/palette-collapse spike check on scene-sized captures (>= 128x128)
        if w >= 128 and h >= 128:
            pixels = list(sample.getdata())
            total = len(pixels) or 1
            neon_hits = 0
            for r, g, b in pixels:
                hi_cnt = (r >= 240) + (g >= 240) + (b >= 240)
                lo_cnt = (r <= 16) + (g <= 16) + (b <= 16)
                if hi_cnt >= 2 and lo_cnt >= 1:
                    neon_hits += 1
            info["neon_ratio"] = round(neon_hits / total, 4)

            # Edge glitch strip check on standard gameplay/room sizes (>= 224x160)
            if w >= 224 and h >= 160:
                sw, sh = sample.size
                raw = sample.tobytes()
                row_stride = sw * 3
                for x in (0, 1, 2, sw - 3, sw - 2, sw - 1):
                    if 0 <= x < sw:
                        col_colors = {
                            (raw[y * row_stride + x * 3], raw[y * row_stride + x * 3 + 1], raw[y * row_stride + x * 3 + 2])
                            for y in range(sh)
                        }
                        if len(col_colors) == 1:
                            c = next(iter(col_colors))
                            # Bright solid stripe spanning entire height (excluding black borders)
                            if max(c) >= 240 and min(c) >= 180:
                                info["edge_glitch_col"] = x
                                break
    return info


def infer_readiness_tier(board: dict[str, Any]) -> str:
    explicit = str(board.get("readiness_tier") or "").strip()
    if explicit:
        return explicit
    subject = board.get("subject") if isinstance(board.get("subject"), dict) else {}
    kind = str(subject.get("kind") or "").strip().lower()
    if kind in ("architecture", "partition", "plan", "design"):
        return "design_pick"
    if board.get("playtest") or subject.get("candidate_sha256") or subject.get("baseline_sha256") or board.get("baseline_sha256"):
        return "playable_rom"
    return "art_audition"


def evaluate_board(
    board: dict[str, Any],
    media_paths: list[Path],
    *,
    bundle_dir: Path | None = None,
    proposal_entry: dict[str, Any] | None = None,
    strict: bool = False,
) -> dict[str, Any]:
    """Validate visual/baseline readiness for a Review Board v2 packet."""
    errors: list[str] = []
    warnings: list[str] = []
    checks: dict[str, Any] = {}

    tier = infer_readiness_tier(board)
    if tier not in VALID_TIERS:
        errors.append(f"Invalid readiness_tier '{tier}' (expected one of {VALID_TIERS})")

    dims: list[tuple[Path, int, int]] = []
    png_count = 0
    small_png_count = 0
    for path in media_paths:
        if not path.is_file() or path.is_symlink():
            errors.append(f"Missing or symlinked media: {path}")
            continue
        if path.stat().st_size <= 0:
            errors.append(f"Empty media file: {path.name}")
            continue
        if path.suffix.lower() != ".png":
            continue
        png_count += 1
        try:
            px = _inspect_png_pixels(path)
        except Exception as exc:
            errors.append(f"Corrupt PNG {path.name}: {exc}")
            continue
        w, h = px["width"], px["height"]
        dims.append((path, w, h))
        if max(w, h) <= 1024:
            small_png_count += 1
        if px["all_black"]:
            errors.append(f"All-black capture detected in {path.name} ({w}x{h})")
        if px.get("neon_ratio", 0.0) >= 0.45:
            msg = f"High saturated neon-collapse ratio ({px['neon_ratio']:.0%}) in {path.name} — verify CGRAM/palette"
            (errors if strict else warnings).append(msg)
        if "edge_glitch_col" in px:
            msg = f"Full-height bright vertical artifact column at x={px['edge_glitch_col']} in {path.name}"
            (errors if strict else warnings).append(msg)

    oversized = [f"{path.name} ({w}x{h})" for path, w, h in dims if max(w, h) > 2048]
    if oversized and small_png_count == 0:
        warnings.append(
            "Phone readability: only oversized megaboard(s) >2048px supplied ("
            + ", ".join(oversized)
            + "); include per-panel <=1024px PNGs for mobile Compare"
        )

    # Baseline ROM hash check (when board or proposal declares baseline_sha256)
    subject = board.get("subject") if isinstance(board.get("subject"), dict) else {}
    declared_base = str(
        board.get("baseline_sha256")
        or subject.get("baseline_sha256")
        or (proposal_entry or {}).get("baseline_sha256")
        or ""
    ).strip().lower()
    checks["declared_baseline_sha256"] = declared_base

    if declared_base and tier != "design_pick":
        bdir = (bundle_dir or DEFAULT_BUNDLE).expanduser()
        live_rom = bdir / "rom"
        if live_rom.is_file():
            live_sha = _sha256_file(live_rom)
            checks["live_rom_sha256"] = live_sha
            if declared_base != live_sha:
                errors.append(
                    f"Stale baseline_sha256 {declared_base[:12]} != live bundle {live_sha[:12]}; rebase before publishing"
                )
        else:
            warnings.append(f"Live bundle ROM not found at {live_rom}; skipped live hash check")

    # Visual critic attestation (advisory unless --strict)
    critic = (board.get("factory_gate") or {}).get("visual_critic") if isinstance(board.get("factory_gate"), dict) else None
    if not critic:
        msg = "No factory_gate.visual_critic sign-off recorded (recommended 2nd-pass PNG inspection)"
        if strict and png_count > 0:
            errors.append(msg)
        else:
            warnings.append(msg)

    checks["png_count"] = png_count
    checks["small_png_count"] = small_png_count
    checks["oversized_count"] = len(oversized)

    return {
        "ok": len(errors) == 0,
        "readiness_tier": tier,
        "errors": errors,
        "warnings": warnings,
        "checks": checks,
    }


def _find_proposal(bundle_dir: Path, proposal_id: str) -> dict[str, Any] | None:
    qfile = bundle_dir / ".workspace" / "proposals" / "proposal-queue.json"
    if not qfile.is_file():
        return None
    data = json.loads(qfile.read_text(encoding="utf-8"))
    for entry in data.get("entries") or data.get("proposals") or []:
        if isinstance(entry, dict) and str(entry.get("id") or "") == proposal_id:
            return entry
    return None


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--board", type=Path, required=True, help="Path to board.json")
    ap.add_argument("--media", type=Path, nargs="*", default=[], help="Explicit media files (optional if listed inside board.json)")
    ap.add_argument("--proposal", default="", help="Optional linked proposal ID in proposal-queue.json")
    ap.add_argument("--bundle", type=Path, default=DEFAULT_BUNDLE, help="Project bundle directory containing live rom")
    ap.add_argument("--strict", action="store_true", help="Treat neon/glitch/critic warnings as hard errors")
    ap.add_argument("--json", action="store_true", help="Emit JSON result")
    args = ap.parse_args(argv)

    board_path = args.board.expanduser().resolve()
    board = json.loads(board_path.read_text(encoding="utf-8"))
    media_paths = [p.expanduser().resolve() for p in args.media]
    if not media_paths:
        for item in board.get("media") or []:
            rel = item.get("path") if isinstance(item, dict) else (item if isinstance(item, str) else "")
            if rel:
                media_paths.append((board_path.parent / rel).resolve())

    bundle = args.bundle.expanduser()
    prop = _find_proposal(bundle, args.proposal) if args.proposal else None
    result = evaluate_board(board, media_paths, bundle_dir=bundle, proposal_entry=prop, strict=args.strict)
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        status = "PASS" if result["ok"] else "FAIL"
        print(f"[FactoryGate] {status} (tier={result['readiness_tier']}, errors={len(result['errors'])}, warnings={len(result['warnings'])})")
        for e in result["errors"]:
            print(f"  ERROR: {e}", file=sys.stderr)
        for w in result["warnings"]:
            print(f"  WARN: {w}", file=sys.stderr)
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

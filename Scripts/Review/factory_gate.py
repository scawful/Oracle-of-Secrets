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
import re
import struct
import sys
from typing import Any

HEX_TOKEN_RE = re.compile(r"(?:\$[0-9A-Fa-f]{2,4}|0x[0-9A-Fa-f]{2,8})")
SHELL_SLASH_ARTIFACT_RE = re.compile(r"/{3,}")
SHELL_PAREN_ARTIFACT_RE = re.compile(r"\(\s+cell\b|\(\s*,")
COMMIT_HASH_RE = re.compile(r"\b[0-9a-f]{8,40}\b")
SCRATCH_PATH_RE = re.compile(r"(?:/Users/[^\s]+|oracle-of-secrets-scratch/)")

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
VALID_TIERS = ("design_pick", "art_audition", "playable_rom")
VALID_SOURCE_KINDS = (
    "rom_render",
    "mesen_capture",
    "donor_sheet",
    "concept",
    "comparison",
)
CONCEPT_MISLABEL_RE = re.compile(r"\b(?:CURRENT|LIVE|PACKED)\b", re.IGNORECASE)
DEFAULT_BUNDLE = Path(
    "~/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj"
).expanduser()


def find_sibling_build_receipt(rom_path: Path) -> Path | None:
    """Return sibling `.build.json` receipt beside a playtest ROM if present."""
    candidates = (
        Path(f"{rom_path}.build.json"),
        rom_path.with_suffix(".build.json"),
    )
    for cand in candidates:
        if cand.is_file() and not cand.is_symlink():
            return cand
    return None


def inspect_media_source_kinds(
    board: dict[str, Any],
    *,
    tier: str,
    strict: bool = False,
) -> tuple[list[str], list[str], dict[str, Any]]:
    """Audit optional `source_kind` tags on board media items."""
    errors: list[str] = []
    warnings: list[str] = []
    media_items = [m for m in (board.get("media") or []) if isinstance(m, dict)]
    total_media = len(media_items)
    concept_count = 0
    non_concept_count = 0
    invalid_source_kinds: list[dict[str, Any]] = []
    mislabeled_concepts: list[dict[str, Any]] = []

    for idx, item in enumerate(media_items):
        raw_sk = item.get("source_kind")
        if raw_sk is None or raw_sk == "":
            continue
        if not isinstance(raw_sk, str) or raw_sk not in VALID_SOURCE_KINDS:
            msg = (
                f"media[{idx}] invalid source_kind '{raw_sk}' "
                f"(expected one of {VALID_SOURCE_KINDS})"
            )
            errors.append(msg)
            invalid_source_kinds.append(
                {"index": idx, "path": item.get("path"), "source_kind": raw_sk}
            )
            continue
        if raw_sk == "concept":
            concept_count += 1
            caption = str(item.get("caption") or "")
            match = CONCEPT_MISLABEL_RE.search(caption)
            if match:
                token = match.group(0).upper()
                msg = (
                    f"media[{idx}] ({item.get('path') or '?'}) has source_kind='concept' "
                    f"but caption claims '{token}'"
                )
                (errors if strict else warnings).append(msg)
                mislabeled_concepts.append(
                    {
                        "index": idx,
                        "path": item.get("path"),
                        "token": token,
                        "caption": caption,
                    }
                )
        else:
            non_concept_count += 1

    all_concept = total_media > 0 and concept_count == total_media
    playable_concept_only = tier == "playable_rom" and all_concept
    if playable_concept_only:
        msg = (
            "playable_rom board has concept-only media (all media entries have "
            "source_kind='concept'; include rom_render, mesen_capture, or comparison proof)"
        )
        (errors if strict else warnings).append(msg)

    summary = {
        "total_media": total_media,
        "concept_count": concept_count,
        "non_concept_count": non_concept_count,
        "untyped_count": total_media - concept_count - non_concept_count - len(invalid_source_kinds),
        "all_concept": all_concept,
        "playable_rom_concept_only": playable_concept_only,
        "mislabeled_concepts": mislabeled_concepts,
        "invalid_source_kinds": invalid_source_kinds,
    }
    return errors, warnings, summary


def inspect_playtest_lineage(
    board: dict[str, Any],
    *,
    require_rom_exists: bool = False,
    strict: bool = False,
) -> tuple[list[str], list[str], dict[str, Any]]:
    """Verify `playtest.rom`, `playtest.rom_sha256`, and sibling `.build.json` lineage."""
    errors: list[str] = []
    warnings: list[str] = []
    playtest = board.get("playtest")
    if not isinstance(playtest, dict):
        return errors, warnings, {"configured": False}

    rom_raw = str(playtest.get("rom") or "").strip()
    if not rom_raw:
        return errors, warnings, {"configured": False}

    rom_path = Path(rom_raw).expanduser()
    declared_rom_sha = str(playtest.get("rom_sha256") or "").strip().lower()
    subject = board.get("subject") if isinstance(board.get("subject"), dict) else {}
    candidate_sha = str(
        subject.get("candidate_sha256")
        or board.get("candidate_sha256")
        or playtest.get("base_sha256")
        or ""
    ).strip().lower()
    baseline_sha = str(
        board.get("baseline_sha256")
        or subject.get("baseline_sha256")
        or ""
    ).strip().lower()

    expected_lineage = ""
    expected_source: str | None = None
    if candidate_sha and SHA256_RE.match(candidate_sha):
        expected_lineage = candidate_sha
        expected_source = "subject.candidate_sha256" if subject.get("candidate_sha256") else "candidate_sha256"
    elif baseline_sha and SHA256_RE.match(baseline_sha):
        expected_lineage = baseline_sha
        expected_source = "baseline_sha256"

    info: dict[str, Any] = {
        "configured": True,
        "rom_path": str(rom_path),
        "rom_exists": rom_path.is_file(),
        "declared_rom_sha256": declared_rom_sha or None,
        "actual_rom_sha256": None,
        "rom_sha256_match": None,
        "build_receipt_path": None,
        "receipt_base_rom_sha256": None,
        "receipt_output_rom_sha256": None,
        "expected_lineage_sha256": expected_lineage or None,
        "expected_lineage_source": expected_source,
        "lineage_match": None,
    }

    if not rom_path.is_file():
        msg = f"playtest.rom not found locally: {rom_path}"
        if require_rom_exists:
            errors.append(msg)
        else:
            warnings.append(f"{msg}; skipped local playtest hash/lineage check")
        return errors, warnings, info

    actual_sha = _sha256_file(rom_path)
    info["actual_rom_sha256"] = actual_sha

    if not declared_rom_sha:
        info["rom_sha256_match"] = None
        msg = f"playtest.rom exists locally ({rom_path.name}) but playtest.rom_sha256 is missing"
        if strict:
            errors.append(msg)
        else:
            warnings.append(msg)
    elif not SHA256_RE.match(declared_rom_sha):
        info["rom_sha256_match"] = False
        msg = "playtest.rom_sha256 is invalid (expected 64 lowercase hex characters)"
        (errors if (strict or require_rom_exists) else warnings).append(msg)
    elif declared_rom_sha != actual_sha:
        info["rom_sha256_match"] = False
        msg = (
            f"playtest.rom_sha256 mismatch for {rom_path.name}: "
            f"declared {declared_rom_sha[:12]} != actual {actual_sha[:12]}"
        )
        (errors if (strict or require_rom_exists) else warnings).append(msg)
    else:
        info["rom_sha256_match"] = True

    receipt_path = find_sibling_build_receipt(rom_path)
    if receipt_path is not None:
        info["build_receipt_path"] = str(receipt_path)
        try:
            receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
            if not isinstance(receipt, dict):
                raise ValueError("receipt root is not a JSON object")
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            msg = f"Unreadable sibling build receipt {receipt_path.name}: {exc}"
            (errors if (strict or require_rom_exists) else warnings).append(msg)
            info["lineage_match"] = False
            return errors, warnings, info

        base_obj = receipt.get("base_rom") if isinstance(receipt.get("base_rom"), dict) else {}
        receipt_base_sha = str(base_obj.get("sha256") or "").strip().lower()
        artifacts_obj = receipt.get("artifacts") if isinstance(receipt.get("artifacts"), dict) else {}
        out_obj = artifacts_obj.get("output_rom") if isinstance(artifacts_obj.get("output_rom"), dict) else {}
        receipt_out_sha = str(out_obj.get("sha256") or "").strip().lower()

        info["receipt_base_rom_sha256"] = receipt_base_sha or None
        info["receipt_output_rom_sha256"] = receipt_out_sha or None

        if receipt_out_sha and receipt_out_sha != actual_sha:
            msg = (
                f"Stale playtest build receipt {receipt_path.name}: "
                f"artifacts.output_rom.sha256 {receipt_out_sha[:12]} != playtest.rom {actual_sha[:12]}"
            )
            (errors if (strict or require_rom_exists) else warnings).append(msg)
            info["lineage_match"] = False

        if expected_lineage:
            if not receipt_base_sha:
                msg = (
                    f"Sibling build receipt {receipt_path.name} missing base_rom.sha256 "
                    f"(expected {expected_source} {expected_lineage[:12]})"
                )
                (errors if (strict or require_rom_exists) else warnings).append(msg)
                info["lineage_match"] = False
            elif receipt_base_sha != expected_lineage:
                msg = (
                    f"Stale playtest build lineage in {receipt_path.name}: "
                    f"base_rom.sha256 {receipt_base_sha[:12]} != {expected_source} {expected_lineage[:12]}"
                )
                (errors if (strict or require_rom_exists) else warnings).append(msg)
                info["lineage_match"] = False
            elif info["lineage_match"] is None:
                info["lineage_match"] = True

    return errors, warnings, info


def has_progression_claims(board: dict[str, Any]) -> bool:
    playtest = board.get("playtest")
    return isinstance(playtest, dict) and (
        "progression_claims" in playtest or "progression_contract" in playtest
    )


def inspect_progression_claims(
    board: dict[str, Any],
    lineage: dict[str, Any],
) -> tuple[list[str], list[dict[str, Any]]]:
    """Re-evaluate each declared check against the playable ROM and pinned replay bytes."""
    if not has_progression_claims(board):
        return [], []
    playtest = board["playtest"]
    claims = playtest.get("progression_claims")
    if not isinstance(claims, list) or not claims:
        return ["progression_claims unverified: expected a nonempty list of checks"], []
    if lineage.get("rom_sha256_match") is not True:
        return ["progression_claims unverified: playtest ROM bytes must match playtest.rom_sha256"], []

    subject = board.get("subject") or {}
    candidate = subject.get("candidate_sha256") if isinstance(subject, dict) else None
    if candidate and candidate != lineage["actual_rom_sha256"]:
        if (lineage.get("receipt_base_rom_sha256") != candidate
                or lineage.get("receipt_output_rom_sha256") != lineage["actual_rom_sha256"]):
            return ["progression_claims unverified: replay cartridge is not bound to the board candidate"], []

    # Import the gameplay verifier only for boards making a progression claim.
    qa_dir = str(Path(__file__).resolve().parents[1] / "QA")
    if qa_dir not in sys.path:
        sys.path.insert(0, qa_dir)
    from d4_route_regression import evaluate as evaluate_d4
    # The multi-contract progression_intent (CONTRACTS, load_intent) and
    # Scripts/QA/d7_route_regression.py are uncommitted D7 WIP in the main
    # checkout (MASTER_WIP_OWNERS_1214.md, "D7 leftovers"). Until they land,
    # keep D4 promotion working and leave other contracts unverified.
    try:
        from progression_intent import CONTRACTS, load_d4_intent, load_intent
    except ImportError:
        from progression_intent import CONTRACT, load_d4_intent

        CONTRACTS = {"d4_key_origin": {"path": str(CONTRACT)}}

        def load_intent(contract_id: str) -> dict:
            if contract_id == "d4_key_origin":
                return load_d4_intent()
            raise ValueError(f"progression contract {contract_id} is not on this branch")
    try:
        from d7_route_regression import evaluate as evaluate_d7
    except ImportError:
        def evaluate_d7(check_id: str, rom_sha256: str, receipt: dict) -> dict:
            raise ValueError("D7 route verifier (Scripts/QA/d7_route_regression.py) is not on this branch")

    contract_id = playtest.get("progression_contract")
    if isinstance(contract_id, str) and contract_id in CONTRACTS:
        try:
            contract_checks = set(load_intent(contract_id)["checks"])
        except (OSError, ValueError):
            contract_checks = set()
    else:
        contract_checks = set()
    try:
        d7_checks = set(load_intent("d7_galleon_clear")["checks"])
    except (OSError, ValueError):
        d7_checks = set()

    def evaluate_claim(check_id: str, rom_sha256: str, receipt: dict) -> dict:
        if isinstance(receipt, dict) and receipt.get("schema") == "oos.dungeon_proof.v1":
            from dungeon_proof import evaluate_dungeon_proof

            return evaluate_dungeon_proof(check_id, rom_sha256, receipt)
        if contract_id == "d7_galleon_clear" or check_id in d7_checks or (
            check_id in contract_checks and contract_id == "d7_galleon_clear"
        ):
            return evaluate_d7(check_id, rom_sha256, receipt)
        return evaluate_d4(check_id, rom_sha256, receipt)

    errors = []
    results = []
    for index, claim in enumerate(claims):
        check_id = claim.get("check_id") if isinstance(claim, dict) else None
        try:
            if not isinstance(check_id, str) or not check_id:
                raise ValueError("missing check_id")
            receipt_path = claim.get("receipt")
            if not isinstance(receipt_path, str) or not Path(receipt_path).is_absolute():
                raise ValueError("expected an absolute replay receipt path")
            receipt_bytes = Path(receipt_path).read_bytes()
            if hashlib.sha256(receipt_bytes).hexdigest() != claim.get("receipt_sha256"):
                raise ValueError("replay receipt bytes differ from receipt_sha256")
            receipt = json.loads(receipt_bytes)
            if not isinstance(receipt, dict):
                raise ValueError("expected a replay receipt object")
            verdict = evaluate_claim(check_id, lineage["actual_rom_sha256"], receipt)
        except (OSError, ValueError) as exc:
            verdict = {"status": "unverified", "reason": str(exc)}
        results.append({"check_id": check_id, **verdict})
        if verdict["status"] != "passed":
            errors.append(f"progression_claims[{index}] {check_id}: {verdict['status']}: {verdict['reason']}")
    if "progression_contract" in playtest:
        contract_id = playtest["progression_contract"]
        try:
            intent = load_intent(contract_id) if isinstance(contract_id, str) else load_d4_intent()
        except (OSError, ValueError) as exc:
            errors.append(f"progression_contract unverified: {exc}")
            return errors, results
        if playtest["progression_contract"] != intent["id"]:
            errors.append("progression_contract unverified: unknown progression contract")
        else:
            named = {r["check_id"] for r in results if isinstance(r["check_id"], str)}
            missing = sorted(intent["checks"].keys() - named)
            if missing:
                errors.append("progression_contract unverified: missing checks " + ", ".join(missing))
    return errors, results


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _png_pixel_digest(path: Path) -> str:
    """Return a pixel-normalized SHA-256 digest for PNGs (fallback: file hash)."""
    try:
        from PIL import Image
    except ImportError:
        return _sha256_file(path)

    with Image.open(path) as img:
        rgb = img.convert("RGB")
        w, h = rgb.size
        return hashlib.sha256(f"{w}x{h}:".encode("ascii") + rgb.tobytes()).hexdigest()


def inspect_duplicate_media(
    board: dict[str, Any],
    media_paths: list[Path],
    *,
    strict: bool = False,
) -> tuple[list[str], list[str], dict[str, Any]]:
    """Detect pixel-identical PNG panels across multi-panel board comparisons."""
    errors: list[str] = []
    warnings: list[str] = []
    fg = board.get("factory_gate") if isinstance(board.get("factory_gate"), dict) else {}
    allow_dup = bool(board.get("allow_duplicate_media") or fg.get("allow_duplicate_media"))

    caption_by_key: dict[str, str] = {}
    for item in board.get("media") or []:
        if not isinstance(item, dict):
            continue
        cap = str(item.get("caption") or "").strip()
        if not cap:
            continue
        for key_field in ("source_path", "path"):
            raw = str(item.get(key_field) or "").strip()
            if raw:
                caption_by_key.setdefault(raw, cap)
                caption_by_key.setdefault(Path(raw).name, cap)

    by_digest: dict[str, list[tuple[int, Path, str]]] = {}
    checked_pngs = 0
    for idx, path in enumerate(media_paths):
        if not path.is_file() or path.is_symlink() or path.stat().st_size <= 0:
            continue
        if path.suffix.lower() != ".png":
            continue
        checked_pngs += 1
        try:
            digest = _png_pixel_digest(path)
        except Exception:
            continue
        caption = caption_by_key.get(str(path)) or caption_by_key.get(path.name) or ""
        by_digest.setdefault(digest, []).append((idx, path, caption))

    duplicate_groups: list[dict[str, Any]] = []
    for digest, group in by_digest.items():
        if len(group) < 2:
            continue
        names = ", ".join(p.name for _, p, _ in group)
        captions = [cap for _, _, cap in group if cap]
        msg = (
            f"Identical PNG pixels detected across multiple board panels: {names} "
            f"(digest {digest[:12]}); before/after or multi-panel comparisons must show "
            f"distinct frames (or set allow_duplicate_media=true for declared unchanged controls)"
        )
        (errors if (strict and not allow_dup) else warnings).append(msg)
        duplicate_groups.append(
            {
                "digest": digest[:16],
                "files": [p.name for _, p, _ in group],
                "captions": captions,
            }
        )

    summary = {
        "checked_pngs": checked_pngs,
        "allowed": allow_dup,
        "duplicate_groups": duplicate_groups,
    }
    return errors, warnings, summary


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


def lint_prose_and_format(
    board: dict[str, Any],
    *,
    proposal_entry: dict[str, Any] | None = None,
    strict: bool = False,
) -> tuple[list[str], list[str], dict[str, Any]]:
    """Enforce clean, readable, phone-friendly proposal & board prose."""
    errors: list[str] = []
    warnings: list[str] = []

    title = str(board.get("title") or "").strip()
    tldr = str(board.get("tldr") or "").strip()
    ask = str(board.get("ask") or "").strip()
    why = str(board.get("why") or "").strip()
    changes = [str(c).strip() for c in (board.get("changes") or []) if str(c).strip()]
    questions = [q for q in (board.get("questions") or []) if isinstance(q, dict)]

    # Hard errors (broken shell substitution, raw local paths in headline fields, no-op ROM diffs)
    scan_fields: list[tuple[str, str]] = [
        ("title", title),
        ("tldr", tldr),
        ("ask", ask),
    ]
    for q in questions:
        qid = str(q.get("id") or "?")
        scan_fields.append((f"questions[{qid}].prompt", str(q.get("prompt") or "")))
    if isinstance(proposal_entry, dict) and proposal_entry.get("summary"):
        scan_fields.append(("proposal.summary", str(proposal_entry.get("summary") or "")))

    for fname, val in scan_fields:
        if SHELL_SLASH_ARTIFACT_RE.search(val) or SHELL_PAREN_ARTIFACT_RE.search(val):
            errors.append(
                f"{fname} contains shell-mangled empty variable artifact (e.g. //// or '( cell')"
            )

    for fname, val in (("tldr", tldr), ("ask", ask)):
        if val and SCRATCH_PATH_RE.search(val):
            errors.append(
                f"{fname} leaks local filesystem/scratch path; move paths to tech_notes or details"
            )

    if isinstance(proposal_entry, dict):
        p_base = str(proposal_entry.get("baseline_sha256") or "").strip().lower()
        p_cand = str(proposal_entry.get("candidate_sha256") or "").strip().lower()
        p_kind = str(proposal_entry.get("kind") or "").strip().lower()
        is_sketchpad = bool(proposal_entry.get("allow_blank_sketchpad"))
        if p_base and p_cand and p_base == p_cand and p_kind != "actor" and not is_sketchpad:
            errors.append(
                "Linked proposal has baseline_sha256 == candidate_sha256 (empty diff)"
            )

    # Estimate above-the-fold word count
    word_parts = [title, tldr, ask, why, *changes]
    missing_defaults = 0
    for q in questions:
        word_parts.append(str(q.get("prompt") or ""))
        opts = [o for o in (q.get("options") or []) if isinstance(o, dict)]
        has_rec = False
        for o in opts:
            word_parts.append(str(o.get("label") or ""))
            word_parts.append(str(o.get("detail") or ""))
            if o.get("recommended"):
                has_rec = True
        if str(q.get("kind") or "") == "single" and has_rec and q.get("default") is None:
            missing_defaults += 1

    above_fold_words = len(" ".join(p for p in word_parts if p).split())

    def _advise(msg: str) -> None:
        (errors if strict else warnings).append(msg)

    if len(title) > 68:
        _advise(f"title is {len(title)} chars (target <= 68 chars for phone/inbox clarity)")
    if COMMIT_HASH_RE.search(title):
        _advise("title should not contain commit hashes (move to tech_notes/details)")

    if not tldr:
        _advise("Missing 1-line plain-English tldr (<= 140 chars)")
    else:
        if len(tldr) > 140:
            _advise(f"tldr is {len(tldr)} chars (target <= 140 chars)")
        if len(HEX_TOKEN_RE.findall(tldr)) >= 3:
            _advise("tldr has >= 3 hex tokens; keep tldr player-facing and move hex IDs to tech_notes")

    if not changes:
        _advise("Missing concise changes[] bullet list (3-5 bullets, <= 100 chars each)")
    else:
        if len(changes) > 5:
            _advise(f"changes[] has {len(changes)} bullets (max 5)")
        long_bullets = [i for i, b in enumerate(changes) if len(b) > 100]
        if long_bullets:
            _advise(f"changes[] bullet(s) {long_bullets} exceed 100 chars")

    if len(ask) > 160:
        _advise(f"ask is {len(ask)} chars (target <= 160 chars; keep decision crisp)")
    if len(questions) > 3:
        _advise(f"Board has {len(questions)} questions (target <= 3 so review takes < 30s)")
    if missing_defaults > 0:
        _advise(f"{missing_defaults} single-choice question(s) have recommended=true without default set")
    if above_fold_words > 240:
        _advise(f"Above-the-fold copy is ~{above_fold_words} words (target <= 240 words)")

    metrics = {
        "title_len": len(title),
        "tldr_len": len(tldr),
        "changes_count": len(changes),
        "ask_len": len(ask),
        "question_count": len(questions),
        "missing_defaults": missing_defaults,
        "above_fold_words": above_fold_words,
    }
    return errors, warnings, metrics


def _normalize_id_set(values: Any) -> set[str]:
    """Normalize map/room identifiers ($8C, 0x8C, 140) into canonical uppercase tokens."""
    if not isinstance(values, (list, tuple, set)):
        return set()
    out: set[str] = set()
    for item in values:
        if isinstance(item, bool):
            continue
        if isinstance(item, int):
            out.add(f"${item:02X}" if item < 0x100 else f"${item:03X}")
            continue
        text = str(item).strip().upper()
        if not text:
            continue
        if text.startswith("0X"):
            text = "$" + text[2:]
        if text.startswith("$"):
            try:
                val = int(text[1:], 16)
                out.add(f"${val:02X}" if val < 0x100 else f"${val:03X}")
                continue
            except ValueError:
                pass
        out.add(text)
    return out


def evaluate_baseline_staleness(
    board: dict[str, Any],
    live_sha: str,
    declared_base: str,
) -> dict[str, Any]:
    """Distinguish scope-conflicting baseline drift from verified disjoint minor drift."""
    if declared_base == live_sha:
        return {"kind": "aligned", "ok": True, "warning": None, "error": None}

    subject = board.get("subject") if isinstance(board.get("subject"), dict) else {}
    scope_maps = _normalize_id_set(board.get("scope_maps") or subject.get("scope_maps"))
    scope_rooms = _normalize_id_set(board.get("scope_rooms") or subject.get("scope_rooms"))
    declared_scope = bool(scope_maps or scope_rooms)

    receipt = board.get("baseline_drift_receipt")
    if not isinstance(receipt, dict):
        subj_receipt = subject.get("baseline_drift_receipt")
        receipt = subj_receipt if isinstance(subj_receipt, dict) else {}

    disjoint_verified = bool(receipt.get("disjoint_verified")) if receipt else False
    live_maps = _normalize_id_set(receipt.get("live_changed_maps"))
    live_rooms = _normalize_id_set(receipt.get("live_changed_rooms"))
    overlap_tokens = sorted((scope_maps & live_maps) | (scope_rooms & live_rooms))

    if overlap_tokens:
        overlap_desc = ", ".join(overlap_tokens)
        return {
            "kind": "scope_conflict",
            "ok": False,
            "warning": None,
            "error": (
                f"Stale baseline_sha256 {declared_base[:12]} != live bundle {live_sha[:12]}; "
                f"scope conflict on {overlap_desc} — rebase before publishing"
            ),
        }

    if declared_scope and disjoint_verified:
        return {
            "kind": "minor_baseline_drift",
            "ok": True,
            "warning": (
                f"Minor baseline drift ({declared_base[:12]} vs live {live_sha[:12]}); "
                "declared scope is disjoint from live changes (rebasable at Integrator landing)"
            ),
            "error": None,
        }

    kind = "scope_conflict" if receipt else "undeclared_scope_stale"
    return {
        "kind": kind,
        "ok": False,
        "warning": None,
        "error": (
            f"Stale baseline_sha256 {declared_base[:12]} != live bundle {live_sha[:12]}; "
            "rebase before publishing"
        ),
    }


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

    # Baseline ROM hash check (playable_rom requires baseline_sha256 in strict mode)
    subject = board.get("subject") if isinstance(board.get("subject"), dict) else {}
    declared_base = str(
        board.get("baseline_sha256")
        or subject.get("baseline_sha256")
        or (proposal_entry or {}).get("baseline_sha256")
        or ""
    ).strip().lower()
    checks["declared_baseline_sha256"] = declared_base

    # COORD_ANSWERS fold guards: held-out soft SHAs cannot enter review_all / promote.
    candidate_for_fold = str(
        subject.get("candidate_sha256")
        or board.get("candidate_sha256")
        or (proposal_entry or {}).get("candidate_sha256")
        or ""
    ).strip().lower()
    if candidate_for_fold:
        try:
            agents_dir = Path(__file__).resolve().parents[1] / "Agents"
            if str(agents_dir) not in sys.path:
                sys.path.insert(0, str(agents_dir))
            import coord_answers as _coord_answers

            fold = _coord_answers.check_fold_sha(candidate_for_fold)
            checks["coord_answers_fold"] = fold
            if not fold.get("ok", True):
                errors.append(fold.get("reason") or "candidate SHA is COORD_ANSWERS held-out")
        except Exception as exc:  # noqa: BLE001 — advisory if store missing
            checks["coord_answers_fold"] = {"ok": True, "skipped": str(exc)}

    if tier == "playable_rom" and strict and (not declared_base or not SHA256_RE.match(declared_base)):
        errors.append("Missing or invalid baseline_sha256 on playable_rom board (required in strict mode)")
    elif declared_base and tier != "design_pick":
        if not SHA256_RE.match(declared_base):
            if strict:
                errors.append("Invalid baseline_sha256 format (expected 64 lowercase hex characters)")
            else:
                warnings.append("Invalid baseline_sha256 format (expected 64 lowercase hex characters)")
        else:
            bdir = (bundle_dir or DEFAULT_BUNDLE).expanduser()
            live_rom = bdir / "rom"
            if live_rom.is_file():
                live_sha = _sha256_file(live_rom)
                checks["live_rom_sha256"] = live_sha
                staleness = evaluate_baseline_staleness(board, live_sha, declared_base)
                checks["baseline_drift_kind"] = staleness["kind"]
                if staleness["error"]:
                    errors.append(staleness["error"])
                if staleness["warning"]:
                    warnings.append(staleness["warning"])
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

    # Media source_kind truthfulness and concept-only checks
    sk_errors, sk_warnings, sk_summary = inspect_media_source_kinds(
        board, tier=tier, strict=strict
    )
    errors.extend(sk_errors)
    warnings.extend(sk_warnings)
    checks["source_kinds"] = sk_summary

    # Identical PNG panel check across multi-panel boards (with explicit opt-out)
    dup_errors, dup_warnings, dup_summary = inspect_duplicate_media(
        board, media_paths, strict=strict
    )
    errors.extend(dup_errors)
    warnings.extend(dup_warnings)
    checks["duplicate_media"] = dup_summary

    # Playtest ROM hash & sibling .build.json lineage check (when playtest.rom exists locally)
    pt_errors, pt_warnings, pt_lineage = inspect_playtest_lineage(
        board, require_rom_exists=False, strict=strict
    )
    errors.extend(pt_errors)
    warnings.extend(pt_warnings)
    checks["playtest_lineage"] = pt_lineage

    if has_progression_claims(board):
        claim_errors, checks["progression_claims"] = inspect_progression_claims(board, pt_lineage)
        errors.extend(claim_errors)

    # Prose, formatting & readability gate
    prose_errors, prose_warnings, prose_metrics = lint_prose_and_format(
        board, proposal_entry=proposal_entry, strict=strict
    )
    errors.extend(prose_errors)
    warnings.extend(prose_warnings)
    checks["prose"] = prose_metrics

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

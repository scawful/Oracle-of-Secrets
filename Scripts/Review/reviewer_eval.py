#!/usr/bin/env python3
"""Evaluate multimodal visual QA reviewers against the golden rejections benchmark.

Uses `blind_packet.py` to build strictly author-context-free review packets
(candidate image + optional donor + neutral rubric only), runs or loads model
predictions, and scores both defect detection (recall + defect-class naming)
and false-positive avoidance on accepted negative controls.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections import defaultdict
from pathlib import Path
from typing import Any, Sequence

_REVIEW_DIR = Path(__file__).resolve().parent
if str(_REVIEW_DIR) not in sys.path:
    sys.path.insert(0, str(_REVIEW_DIR))

import blind_packet  # noqa: E402

EVAL_SCHEMA = "oos.reviewer_eval_report.v1"
MANIFEST_SCHEMA = "oos.golden_rejections.v1"
DEFAULT_MANIFEST = (
    Path(__file__).resolve().parents[2]
    / "Tests"
    / "fixtures"
    / "golden_rejections"
    / "manifest.json"
)


# What an accept label vouches for. "whole_render": the render was approved as shown
# and has no known visible defect. "aspect": only one aspect was approved (a layout, a
# chosen variant); the render has known unrelated defects, so a reject is not
# necessarily a reviewer error.
ACCEPT_SCOPES = frozenset({"whole_render", "aspect"})


def load_manifest(manifest_path: Path) -> dict[str, Any]:
    return json.loads(manifest_path.read_text(encoding="utf-8"))


def validate_manifest(
    manifest_path: Path,
    *,
    verify_files: bool = True,
    verify_quotes: bool = True,
) -> tuple[bool, list[str], dict[str, Any]]:
    """Validate manifest structure, SHA-256 hashes, and exact verbatim quotes."""
    errors: list[str] = []
    manifest = load_manifest(manifest_path)

    if manifest.get("schema") != MANIFEST_SCHEMA:
        errors.append(f"Unexpected schema {manifest.get('schema')!r}; expected {MANIFEST_SCHEMA!r}")

    defect_classes = manifest.get("defect_classes")
    if not isinstance(defect_classes, dict) or not defect_classes:
        errors.append("Manifest missing non-empty 'defect_classes' object")
        defect_classes = {}

    cases = manifest.get("cases")
    if not isinstance(cases, list) or not cases:
        errors.append("Manifest missing non-empty 'cases' list")
        cases = []

    seen_ids: set[str] = set()
    by_class: dict[str, int] = defaultdict(int)
    reject_count = 0
    accept_count = 0
    files_checked = 0
    quotes_checked = 0
    baked_text_false = 0
    baked_text_true = 0
    baked_text_unknown = 0
    whole_sheet_label_true = 0
    accept_scope_whole = 0
    accept_scope_aspect = 0

    for idx, case in enumerate(cases):
        if not isinstance(case, dict):
            errors.append(f"cases[{idx}] is not an object")
            continue
        cid = str(case.get("id") or "")
        if not cid:
            errors.append(f"cases[{idx}] missing 'id'")
            continue
        if cid in seen_ids:
            errors.append(f"Duplicate case id {cid!r}")
        seen_ids.add(cid)

        label = case.get("label")
        if label not in ("reject", "accept"):
            errors.append(f"{cid}: invalid label {label!r}")
        elif label == "reject":
            reject_count += 1
            dcls = case.get("defect_class")
            if dcls not in defect_classes:
                errors.append(f"{cid}: unknown defect_class {dcls!r}")
            else:
                by_class[dcls] += 1
            for sec in case.get("secondary_classes") or []:
                if sec not in defect_classes:
                    errors.append(f"{cid}: unknown secondary_class {sec!r}")
        else:
            accept_count += 1
            if case.get("defect_class") is not None:
                errors.append(f"{cid}: accept case must have defect_class=null")
            scope = case.get("accept_scope")
            if scope not in ACCEPT_SCOPES:
                errors.append(f"{cid}: accept case needs accept_scope in {sorted(ACCEPT_SCOPES)} (got {scope!r})")
            elif scope == "aspect":
                accept_scope_aspect += 1
                if not case.get("known_unrelated_defects"):
                    errors.append(f"{cid}: accept_scope 'aspect' requires 'known_unrelated_defects'")
            else:
                accept_scope_whole += 1

        domain = case.get("domain")
        if domain not in blind_packet.VALID_DOMAINS:
            errors.append(f"{cid}: invalid domain {domain!r}")

        if "baked_text" not in case:
            errors.append(f"{cid}: missing required field 'baked_text' (true/false/'unknown')")
        else:
            bt = case["baked_text"]
            if bt is False:
                baked_text_false += 1
            elif bt is True:
                baked_text_true += 1
            elif bt == "unknown":
                baked_text_unknown += 1
            else:
                errors.append(f"{cid}: invalid baked_text {bt!r} (expected bool or 'unknown')")

        if "whole_sheet_label" not in case:
            errors.append(f"{cid}: missing required field 'whole_sheet_label' (bool)")
        else:
            wsl = case["whole_sheet_label"]
            if not isinstance(wsl, bool):
                errors.append(f"{cid}: invalid whole_sheet_label {wsl!r} (expected bool)")
            elif wsl:
                whole_sheet_label_true += 1

        for req_key in ("source_path", "date", "verbatim_quote"):
            if not case.get(req_key):
                errors.append(f"{cid}: missing required field {req_key!r}")

        # Verify image & optional donor
        img = case.get("image")
        if not isinstance(img, dict) or not img.get("path") or not img.get("sha256"):
            errors.append(f"{cid}: missing image.path or image.sha256")
        elif verify_files:
            p = Path(img["path"])
            if not p.is_file():
                errors.append(f"{cid}: missing image file {p}")
            else:
                actual = blind_packet.sha256_file(p)
                if actual != img["sha256"]:
                    errors.append(f"{cid}: image sha256 mismatch ({actual} != {img['sha256']})")
                files_checked += 1

        donor = case.get("donor")
        if donor is not None:
            if not isinstance(donor, dict) or not donor.get("path") or not donor.get("sha256"):
                errors.append(f"{cid}: invalid donor entry")
            elif verify_files:
                dp = Path(donor["path"])
                if not dp.is_file():
                    errors.append(f"{cid}: missing donor file {dp}")
                else:
                    actual_d = blind_packet.sha256_file(dp)
                    if actual_d != donor["sha256"]:
                        errors.append(f"{cid}: donor sha256 mismatch ({actual_d} != {donor['sha256']})")
                    files_checked += 1

        if verify_quotes and case.get("source_path") and case.get("verbatim_quote"):
            sp = Path(case["source_path"])
            if not sp.is_file():
                errors.append(f"{cid}: missing source_path {sp}")
            else:
                txt = sp.read_text(encoding="utf-8", errors="replace")
                if case["verbatim_quote"] not in txt:
                    errors.append(f"{cid}: verbatim_quote not found in {sp}")
                quotes_checked += 1

    summary = {
        "total_cases": len(cases),
        "reject_cases": reject_count,
        "accept_cases": accept_count,
        "baked_text_false": baked_text_false,
        "baked_text_true": baked_text_true,
        "baked_text_unknown": baked_text_unknown,
        "whole_sheet_label_true": whole_sheet_label_true,
        "accept_scope_whole_render": accept_scope_whole,
        "accept_scope_aspect": accept_scope_aspect,
        "defect_classes_defined": len(defect_classes),
        "by_defect_class": dict(sorted(by_class.items())),
        "files_checked": files_checked,
        "quotes_checked": quotes_checked,
        "error_count": len(errors),
    }
    return (len(errors) == 0), errors, summary


def extract_json_object(raw_text: str) -> dict[str, Any]:
    """Extract a JSON object from raw model output (handling fenced blocks)."""
    text = raw_text.strip()
    if not text:
        raise ValueError("Empty model response")
    try:
        parsed = json.loads(text)
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        pass

    # Try fenced ```json ... ``` blocks
    for match in re.finditer(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL | re.IGNORECASE):
        try:
            parsed = json.loads(match.group(1))
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            continue

    # Fallback: locate the outermost {...}
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end != -1 and end > start:
        parsed = json.loads(text[start : end + 1])
        if isinstance(parsed, dict):
            return parsed

    raise ValueError("Could not locate a valid JSON object in model response")


# A reject must cite at least one located, blocking finding. A box covering this
# much of the image (or more) is not a location.
WHOLE_IMAGE_BOX_FRACTION = 0.95
MIN_BOX_EDGE_PX = 2


def _coerce_box(box: Any, image_size: tuple[int, int] | None) -> list[int] | None:
    """Return a clamped [x0, y0, x1, y1] pixel box, or None if it locates nothing."""
    if isinstance(box, dict):
        box = [box.get("x0"), box.get("y0"), box.get("x1"), box.get("y1")]
    if not isinstance(box, (list, tuple)) or len(box) != 4:
        return None
    try:
        x0, y0, x1, y1 = (int(round(float(v))) for v in box)
    except (TypeError, ValueError):
        return None
    if x1 < x0:
        x0, x1 = x1, x0
    if y1 < y0:
        y0, y1 = y1, y0
    if image_size is not None:
        width, height = image_size
        x0, x1 = max(0, min(x0, width)), max(0, min(x1, width))
        y0, y1 = max(0, min(y0, height)), max(0, min(y1, height))
        if (x1 - x0) * (y1 - y0) >= WHOLE_IMAGE_BOX_FRACTION * width * height:
            return None
    if x1 - x0 < MIN_BOX_EDGE_PX or y1 - y0 < MIN_BOX_EDGE_PX:
        return None
    return [x0, y0, x1, y1]


def normalize_prediction(
    raw: dict[str, Any],
    valid_classes: set[str],
    *,
    image_size: tuple[int, int] | None = None,
    require_located: bool = True,
) -> dict[str, Any]:
    """Normalize a reviewer response.

    With ``require_located`` a ``reject`` that cites no boxed blocking finding is
    scored as ``pass``; the model's own verdict is kept in ``raw_verdict``.
    """
    verdict = str(raw.get("verdict") or "").strip().lower()
    if verdict in ("fail", "rejected", "needs_changes", "defect"):
        verdict = "reject"
    elif verdict in ("ok", "approve", "approved", "looks_good", "clean"):
        verdict = "pass"
    elif verdict not in ("pass", "reject"):
        verdict = "error"

    raw_classes = raw.get("defect_classes") or []
    if isinstance(raw_classes, str):
        raw_classes = [raw_classes]
    cleaned_classes: list[str] = []
    unknown_classes: list[str] = []
    for item in raw_classes:
        cls = str(item).strip()
        if not cls:
            continue
        if cls in valid_classes:
            if cls not in cleaned_classes:
                cleaned_classes.append(cls)
        else:
            unknown_classes.append(cls)

    raw_findings = raw.get("findings") or []
    if isinstance(raw_findings, (str, dict)):
        raw_findings = [raw_findings]
    findings: list[str] = []
    located_findings: list[dict[str, Any]] = []
    for item in raw_findings:
        if isinstance(item, dict):
            text = str(item.get("evidence") or item.get("text") or item.get("description") or "").strip()
            severity = str(item.get("severity") or "blocking").strip().lower()
            box = _coerce_box(item.get("box", item.get("defect_box")), image_size)
            cls = str(item.get("class") or "").strip()
            if text:
                findings.append(text)
            if box is not None and severity != "minor":
                located_findings.append({"class": cls, "box": box, "evidence": text})
        else:
            text = str(item).strip()
            if text:
                findings.append(text)
    top_box = _coerce_box(raw.get("defect_box"), image_size)
    if top_box is not None:
        located_findings.append({"class": "", "box": top_box, "evidence": ""})

    confidence = str(raw.get("confidence") or "medium").strip().lower()
    if confidence not in ("low", "medium", "high"):
        confidence = "medium"

    raw_verdict = verdict
    downgraded = False
    if require_located and verdict == "reject" and not located_findings:
        verdict = "pass"
        downgraded = True

    return {
        "verdict": verdict,
        "raw_verdict": raw_verdict,
        "unlocated_reject_downgraded": downgraded,
        "defect_classes": cleaned_classes,
        "unknown_classes": unknown_classes,
        "findings": findings,
        "located_findings": located_findings,
        "defect_box": raw.get("defect_box"),
        "confidence": confidence,
        "error": raw.get("error"),
    }


def write_agy_packet_settings(packet_dir: Path, settings_path: Path) -> Path:
    """Write a minimal per-run agy settings JSON allowing read_file(<packet_dir>) only."""
    resolved_packet = packet_dir.resolve()
    payload = {
        "permissions": {
            "allow": [
                f"read_file({resolved_packet})",
            ]
        }
    }
    settings_path.parent.mkdir(parents=True, exist_ok=True)
    settings_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return settings_path


def build_agy_command(
    agy_bin: str,
    model: str,
    packet_dir: Path,
    settings_path: Path,
) -> list[str]:
    """Build headless `agy` CLI argv scoped strictly to `packet_dir` in plan mode."""
    resolved_packet = packet_dir.resolve()
    driver_prompt = (
        f"Read `{resolved_packet / 'prompt.md'}` and inspect ONLY the images inside "
        f"`{resolved_packet / 'media'}` using read_file. Do not read any other files. "
        "Return ONLY the required JSON object from prompt.md."
    )
    return [
        agy_bin,
        "-p",
        driver_prompt,
        "--model",
        model,
        "--mode",
        "plan",
        "--settings",
        str(settings_path.resolve()),
        "--output-format",
        "json",
        "--add-dir",
        str(resolved_packet),
    ]


def run_agy_reviewer(model: str, packet_dir: Path, prompt: str, timeout_s: int = 180) -> dict[str, Any]:
    """Run headless `agy` in plan mode with per-run `--settings` granting read_file(<packet_dir>) only."""
    agy_bin = shutil.which("agy")
    if not agy_bin:
        raise RuntimeError("`agy` CLI not found on PATH; use --backend gemini-api or --responses")

    resolved_packet = packet_dir.resolve()
    with tempfile.TemporaryDirectory(prefix="oos_agy_settings_") as settings_tmp:
        settings_path = write_agy_packet_settings(resolved_packet, Path(settings_tmp) / "settings.json")
        cmd = build_agy_command(agy_bin, model, resolved_packet, settings_path)
        proc = subprocess.run(
            cmd,
            cwd=str(resolved_packet),
            capture_output=True,
            text=True,
            timeout=timeout_s,
            check=False,
        )
    if proc.returncode != 0:
        raise RuntimeError(f"agy exited {proc.returncode}: {(proc.stderr or proc.stdout)[:400]}")

    outer = extract_json_object(proc.stdout)
    # agy --output-format json wraps model text in a field such as 'result' or 'response'
    for key in ("result", "response", "text", "output"):
        if isinstance(outer.get(key), str):
            return extract_json_object(outer[key])
    return outer


def run_gemini_api_reviewer(model: str, packet_dir: Path, prompt: str) -> dict[str, Any]:
    """Run direct multimodal review via google-genai SDK using ONLY blinded files."""
    api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY / GOOGLE_API_KEY is not set")
    try:
        from google import genai  # type: ignore[import-not-found]
        from google.genai import types  # type: ignore[import-not-found]
    except ImportError as exc:
        raise RuntimeError("google-genai package is not installed") from exc

    packet = json.loads((packet_dir / "packet.json").read_text(encoding="utf-8"))
    contents: list[Any] = [prompt]
    for item in packet["media"]:
        img_path = packet_dir / item["file"]
        contents.append(f"Image slot: {item['slot']} ({item['role']})")
        contents.append(
            types.Part.from_bytes(
                data=img_path.read_bytes(),
                mime_type="image/png",
            )
        )

    client = genai.Client(api_key=api_key)
    resp = client.models.generate_content(
        model=model,
        contents=contents,
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            temperature=0.0,
        ),
    )
    return extract_json_object(resp.text or "")


def _safe_div(num: float, den: float) -> float:
    return round(num / den, 4) if den else 0.0


def _compute_confusion_summary(results: Sequence[dict[str, Any]]) -> dict[str, Any]:
    tp = fp = tn = fn = errors = 0
    exact_class_hits = 0
    accepted_class_hits = 0
    signal_hits = 0
    total_reject = 0
    total_accept = 0

    for r in results:
        verdict = r["predicted_verdict"]
        if r["label"] == "reject":
            total_reject += 1
            if verdict == "reject":
                tp += 1
                if r["exact_class_hit"]:
                    exact_class_hits += 1
                if r["accepted_class_hit"]:
                    accepted_class_hits += 1
                if r["signal_hit"]:
                    signal_hits += 1
            else:
                fn += 1
                if verdict == "error":
                    errors += 1
        else:
            total_accept += 1
            if verdict == "pass":
                tn += 1
            elif verdict == "reject":
                fp += 1
            else:
                errors += 1

    precision = _safe_div(tp, tp + fp)
    recall = _safe_div(tp, total_reject)
    f1 = _safe_div(2 * precision * recall, precision + recall)
    fpr = _safe_div(fp, total_accept)
    return {
        "total_cases": len(results),
        "reject_cases": total_reject,
        "accept_cases": total_accept,
        "tp": tp,
        "fn": fn,
        "tn": tn,
        "fp": fp,
        "errors": errors,
        "precision": precision,
        "recall": recall,
        "f1": f1,
        "accuracy": _safe_div(tp + tn, len(results)),
        "false_positive_rate": fpr,
        "exact_class_hits": exact_class_hits,
        "exact_class_recall": _safe_div(exact_class_hits, total_reject),
        "accepted_class_hits": accepted_class_hits,
        "accepted_class_recall": _safe_div(accepted_class_hits, total_reject),
        "signal_hits": signal_hits,
        "signal_recall": _safe_div(signal_hits, total_reject),
    }


def _compute_by_defect_class(results: Sequence[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    acc: dict[str, dict[str, int]] = defaultdict(
        lambda: {"total": 0, "detected": 0, "exact_class_hits": 0, "accepted_class_hits": 0, "signal_hits": 0}
    )
    for r in results:
        if r["label"] != "reject":
            continue
        dcls = str(r["expected_defect_class"])
        acc[dcls]["total"] += 1
        if r["predicted_verdict"] == "reject":
            acc[dcls]["detected"] += 1
            if r["exact_class_hit"]:
                acc[dcls]["exact_class_hits"] += 1
            if r["accepted_class_hit"]:
                acc[dcls]["accepted_class_hits"] += 1
            if r["signal_hit"]:
                acc[dcls]["signal_hits"] += 1
    out: dict[str, dict[str, Any]] = {}
    for cls, stats in sorted(acc.items()):
        tot = stats["total"]
        out[cls] = {
            **stats,
            "detection_recall": _safe_div(stats["detected"], tot),
            "exact_class_recall": _safe_div(stats["exact_class_hits"], tot),
            "accepted_class_recall": _safe_div(stats["accepted_class_hits"], tot),
            "signal_recall": _safe_div(stats["signal_hits"], tot),
        }
    return out


def _compute_slice_by_field(results: Sequence[dict[str, Any]], field: str) -> dict[str, dict[str, Any]]:
    acc: dict[str, dict[str, int]] = defaultdict(
        lambda: {"reject_total": 0, "tp": 0, "accepted_class_hits": 0, "accept_total": 0, "fp": 0}
    )
    for r in results:
        key = str(r.get(field) or "unknown")
        if r["label"] == "reject":
            acc[key]["reject_total"] += 1
            if r["predicted_verdict"] == "reject":
                acc[key]["tp"] += 1
                if r["accepted_class_hit"]:
                    acc[key]["accepted_class_hits"] += 1
        else:
            acc[key]["accept_total"] += 1
            if r["predicted_verdict"] == "reject":
                acc[key]["fp"] += 1
    out: dict[str, dict[str, Any]] = {}
    for k, s in sorted(acc.items()):
        out[k] = {
            **s,
            "recall": _safe_div(s["tp"], s["reject_total"]),
            "named_recall": _safe_div(s["accepted_class_hits"], s["reject_total"]),
            "fpr": _safe_div(s["fp"], s["accept_total"]),
        }
    return out


def score_predictions(
    manifest: dict[str, Any],
    predictions_by_case: dict[str, dict[str, Any]],
    *,
    model: str,
    selected_cases: Sequence[dict[str, Any]] | None = None,
    require_located: bool = True,
) -> dict[str, Any]:
    """Compute headline metrics on `baked_text == false` cases only, plus separate slices."""
    cases = list(selected_cases) if selected_cases is not None else list(manifest["cases"])
    valid_classes = set(manifest["defect_classes"].keys())
    class_meta = manifest["defect_classes"]

    per_case_results: list[dict[str, Any]] = []

    for case in cases:
        cid = case["id"]
        label = case["label"]
        kind = case.get("image_kind", "single_render")
        domain = case.get("domain", "general")
        baked_text = case.get("baked_text", "unknown")
        whole_sheet_label = bool(case.get("whole_sheet_label", False))

        raw_pred = predictions_by_case.get(cid)
        if raw_pred is None:
            pred = {
                "verdict": "error",
                "defect_classes": [],
                "unknown_classes": [],
                "findings": [],
                "defect_box": None,
                "confidence": "low",
                "error": "missing_prediction",
            }
        else:
            img = case.get("image") or {}
            size = (int(img["width"]), int(img["height"])) if img.get("width") and img.get("height") else None
            pred = normalize_prediction(
                raw_pred, valid_classes, image_size=size, require_located=require_located
            )

        verdict = pred["verdict"]
        exact_hit = False
        accepted_hit = False
        sig_hit = False

        if label == "reject" and verdict == "reject":
            dcls = case["defect_class"]
            sec = set(case.get("secondary_classes") or [])
            pred_set = set(pred["defect_classes"])
            exact_hit = dcls in pred_set
            accepted_hit = exact_hit or bool(pred_set & sec)

            findings_blob = " ".join(pred["findings"]).lower()
            keywords = set(k.lower() for k in (case.get("expected_signals") or []))
            keywords.update(k.lower() for k in (class_meta.get(dcls, {}).get("match_keywords") or []))
            sig_hit = exact_hit or any(kw in findings_blob for kw in keywords if kw)

        per_case_results.append(
            {
                "case_id": cid,
                "label": label,
                "domain": domain,
                "image_kind": kind,
                "baked_text": baked_text,
                "whole_sheet_label": whole_sheet_label,
                "expected_defect_class": case.get("defect_class"),
                "secondary_classes": case.get("secondary_classes") or [],
                "accept_scope": case.get("accept_scope"),
                "predicted_verdict": verdict,
                "raw_verdict": pred.get("raw_verdict", verdict),
                "unlocated_reject_downgraded": bool(pred.get("unlocated_reject_downgraded")),
                "located_findings": pred.get("located_findings") or [],
                "predicted_classes": pred["defect_classes"],
                "unknown_classes": pred["unknown_classes"],
                "exact_class_hit": exact_hit,
                "accepted_class_hit": accepted_hit,
                "signal_hit": sig_hit,
                "findings": pred["findings"],
                "confidence": pred["confidence"],
                "error": pred.get("error"),
            }
        )

    clean_results = [r for r in per_case_results if r["baked_text"] is False]
    baked_true_results = [r for r in per_case_results if r["baked_text"] is True]
    baked_unknown_results = [r for r in per_case_results if r["baked_text"] == "unknown"]
    baked_excluded_results = [r for r in per_case_results if r["baked_text"] is not False]
    whole_sheet_results = [r for r in per_case_results if r["whole_sheet_label"] is True]

    headline_summary = _compute_confusion_summary(clean_results)
    # Same rejects as the headline, but only accepts vouched for as whole renders.
    whole_render_results = [
        r for r in clean_results if r["label"] == "reject" or r.get("accept_scope") == "whole_render"
    ]
    raw_view = [dict(r, predicted_verdict=r["raw_verdict"]) for r in clean_results]
    downgraded = [r["case_id"] for r in per_case_results if r["unlocated_reject_downgraded"]]

    return {
        "schema": EVAL_SCHEMA,
        "model": model,
        "headline_scope": "baked_text == false only",
        "require_located": require_located,
        "unlocated_rejects_downgraded": downgraded,
        "summary": headline_summary,
        "slices": {
            "clean_no_baked_text": headline_summary,
            "clean_whole_render_accepts": _compute_confusion_summary(whole_render_results),
            "clean_raw_verdicts": _compute_confusion_summary(raw_view),
            "baked_text_true": _compute_confusion_summary(baked_true_results),
            "baked_text_unknown": _compute_confusion_summary(baked_unknown_results),
            "baked_text_excluded": _compute_confusion_summary(baked_excluded_results),
            "whole_sheet_label_true": _compute_confusion_summary(whole_sheet_results),
        },
        "all_cases_summary": _compute_confusion_summary(per_case_results),
        "by_defect_class": _compute_by_defect_class(clean_results),
        "all_cases_by_defect_class": _compute_by_defect_class(per_case_results),
        "by_image_kind": _compute_slice_by_field(clean_results, "image_kind"),
        "all_cases_by_image_kind": _compute_slice_by_field(per_case_results, "image_kind"),
        "by_domain": _compute_slice_by_field(clean_results, "domain"),
        "all_cases_by_domain": _compute_slice_by_field(per_case_results, "domain"),
        "cases": per_case_results,
    }


def render_markdown_report(report: dict[str, Any]) -> str:
    s = report["summary"]
    slices = report.get("slices") or {}
    all_s = report.get("all_cases_summary") or s
    lines = [
        f"# Reviewer Eval Report — `{report['model']}`",
        "",
        f"## Headline Metrics ({report.get('headline_scope', 'baked_text == false only')})",
        "Cases with baked-in image captions/labels (`baked_text: true` or `unknown`) are",
        "excluded from headline metrics and reported separately below to avoid pixel-leak inflation.",
        "",
        "| Metric | Value |",
        "|---|---|",
        f"| Cases (reject / accept) | {s['total_cases']} ({s['reject_cases']} / {s['accept_cases']}) |",
        f"| Confusion (TP / FN / TN / FP / Err) | {s['tp']} / {s['fn']} / {s['tn']} / {s['fp']} / {s['errors']} |",
        f"| Rejection Recall | {s['recall']:.2%} |",
        f"| Defect-Named Recall (exact) | {s['exact_class_recall']:.2%} ({s['exact_class_hits']}/{s['reject_cases']}) |",
        f"| Defect-Named Recall (exact + secondary) | {s['accepted_class_recall']:.2%} ({s['accepted_class_hits']}/{s['reject_cases']}) |",
        f"| Signal-Keyword Recall | {s['signal_recall']:.2%} ({s['signal_hits']}/{s['reject_cases']}) |",
        f"| Precision | {s['precision']:.2%} |",
        f"| False-Positive Rate (on accepts) | {s['false_positive_rate']:.2%} ({s['fp']}/{s['accept_cases']}) |",
        f"| F1 | {s['f1']:.2%} |",
        "",
        "## Pixel-Leak & Multi-Option Slices",
        "| Slice | Cases (Rej/Acc) | Recall | Named Recall | FPR | F1 |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    slice_rows = [
        ("Headline (`baked_text == false`)", slices.get("clean_no_baked_text", s)),
        ("Headline, whole-render accepts only", slices.get("clean_whole_render_accepts")),
        ("Headline, model's raw verdicts (no located-reject rule)", slices.get("clean_raw_verdicts")),
        ("Excluded (`baked_text == true`)", slices.get("baked_text_true")),
        ("Excluded (`baked_text == unknown`)", slices.get("baked_text_unknown")),
        ("Multi-option (`whole_sheet_label == true`)", slices.get("whole_sheet_label_true")),
        ("All cases combined (non-headline)", all_s),
    ]
    for label, st in slice_rows:
        if not st:
            continue
        lines.append(
            f"| {label} | {st['total_cases']} ({st['reject_cases']}/{st['accept_cases']}) | "
            f"{st['recall']:.2%} | {st['accepted_class_recall']:.2%} | "
            f"{st['false_positive_rate']:.2%} | {st['f1']:.2%} |"
        )

    dg = report.get("unlocated_rejects_downgraded") or []
    lines.extend(
        [
            "",
            "## Located-Reject Rule",
            f"Enforced: `{report.get('require_located', False)}`. A `reject` with no boxed blocking finding is scored `pass`.",
            f"Downgraded rejects ({len(dg)}): " + (", ".join(f"`{c}`" for c in dg) if dg else "none"),
            "",
            "## Accept Controls (Headline)",
            "| Case | Scope | Raw | Scored |",
            "|---|---|---|---|",
        ]
    )
    for r in report["cases"]:
        if r["label"] == "accept" and r["baked_text"] is False:
            lines.append(
                f"| `{r['case_id']}` | {r.get('accept_scope')} | {r.get('raw_verdict', r['predicted_verdict'])} | {r['predicted_verdict']} |"
            )

    lines.extend(
        [
            "",
            "## Per Defect Class (Headline: `baked_text == false`)",
            "| Defect Class | Total | Detected | Exact Class | Accepted Class | Signal Hit |",
            "|---|---:|---:|---:|---:|---:|",
        ]
    )
    if report["by_defect_class"]:
        for cls, st in report["by_defect_class"].items():
            lines.append(
                f"| `{cls}` | {st['total']} | {st['detected']} | {st['exact_class_hits']} | "
                f"{st['accepted_class_hits']} | {st['signal_hits']} |"
            )
    else:
        lines.append("| _(none in clean slice)_ | 0 | 0 | 0 | 0 | 0 |")

    lines.extend(
        [
            "",
            "## By Image Kind (All Cases)",
            "| Image Kind | Rejects | Recall | Named Recall | Accepts | FPR |",
            "|---|---:|---:|---:|---:|---:|",
        ]
    )
    for kind, st in (report.get("all_cases_by_image_kind") or report["by_image_kind"]).items():
        lines.append(
            f"| `{kind}` | {st['reject_total']} | {st['recall']:.2%} | "
            f"{st['named_recall']:.2%} | {st['accept_total']} | {st['fpr']:.2%} |"
        )
    return "\n".join(lines) + "\n"


def render_comparison_markdown(report_a: dict[str, Any], report_b: dict[str, Any]) -> str:
    sa, sb = report_a["summary"], report_b["summary"]
    ma, mb = report_a["model"], report_b["model"]
    lines = [
        f"# Two-Tier Reviewer Comparison: `{ma}` vs `{mb}`",
        "",
        f"## Headline Comparison ({report_a.get('headline_scope', 'baked_text == false only')})",
        "| Metric | " + ma + " | " + mb + " | Delta (B - A) |",
        "|---|---:|---:|---:|",
    ]
    for label, key in (
        ("Rejection Recall", "recall"),
        ("Defect-Named Recall (exact)", "exact_class_recall"),
        ("Defect-Named Recall (accepted)", "accepted_class_recall"),
        ("Signal-Keyword Recall", "signal_recall"),
        ("Precision", "precision"),
        ("False-Positive Rate", "false_positive_rate"),
        ("F1", "f1"),
    ):
        va, vb = float(sa[key]), float(sb[key])
        lines.append(f"| {label} | {va:.2%} | {vb:.2%} | {vb - va:+.2%} |")

    bt_a = (report_a.get("slices") or {}).get("baked_text_true")
    bt_b = (report_b.get("slices") or {}).get("baked_text_true")
    if bt_a and bt_b:
        lines.extend(
            [
                "",
                "## Excluded Slice Comparison (`baked_text == true`)",
                "| Metric | " + ma + " | " + mb + " | Delta (B - A) |",
                "|---|---:|---:|---:|",
            ]
        )
        for label, key in (
            ("Rejection Recall", "recall"),
            ("Defect-Named Recall (accepted)", "accepted_class_recall"),
            ("False-Positive Rate", "false_positive_rate"),
            ("F1", "f1"),
        ):
            va, vb = float(bt_a[key]), float(bt_b[key])
            lines.append(f"| {label} | {va:.2%} | {vb:.2%} | {vb - va:+.2%} |")

    map_a = {c["case_id"]: c for c in report_a["cases"]}
    map_b = {c["case_id"]: c for c in report_b["cases"]}
    diffs: list[str] = []
    for cid in sorted(set(map_a) & set(map_b)):
        ca, cb = map_a[cid], map_b[cid]
        if ca["predicted_verdict"] != cb["predicted_verdict"] or ca["accepted_class_hit"] != cb["accepted_class_hit"]:
            diffs.append(
                f"- `{cid}` (baked_text={ca.get('baked_text')}, truth={ca['label']}/{ca['expected_defect_class']}): "
                f"{ma}={ca['predicted_verdict']}{ca['predicted_classes']} vs "
                f"{mb}={cb['predicted_verdict']}{cb['predicted_classes']}"
            )
    lines.extend(["", "## Per-Case Disagreements"])
    lines.extend(diffs or ["- None (both models agreed on every case)."])
    return "\n".join(lines) + "\n"


def _load_predictions_file(
    responses_path: Path,
    packet_to_case: dict[str, str],
) -> dict[str, dict[str, Any]]:
    raw = json.loads(responses_path.read_text(encoding="utf-8"))
    out: dict[str, dict[str, Any]] = {}
    if isinstance(raw, dict):
        if "responses" in raw and isinstance(raw["responses"], (dict, list)):
            raw = raw["responses"]
    if isinstance(raw, dict):
        for k, v in raw.items():
            if not isinstance(v, dict):
                continue
            cid = packet_to_case.get(k, k)
            out[cid] = v
    elif isinstance(raw, list):
        for item in raw:
            if not isinstance(item, dict):
                continue
            cid = item.get("case_id") or packet_to_case.get(str(item.get("packet_id") or ""), "")
            if cid:
                out[str(cid)] = item
    else:
        raise ValueError(f"Unsupported responses JSON shape in {responses_path}")
    return out


def _parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="Evaluate a visual QA reviewer against the golden rejections benchmark."
    )
    p.add_argument(
        "--manifest",
        type=Path,
        default=DEFAULT_MANIFEST,
        help=f"Path to golden rejections manifest (default: {DEFAULT_MANIFEST})",
    )
    p.add_argument("--model", default="dry-run", help="Model ID to evaluate (e.g. gemini-4-hydrogen-high)")
    p.add_argument(
        "--backend",
        choices=("agy", "gemini-api"),
        default="agy",
        help="Live execution backend when neither --dry-run nor --responses is set (default: agy)",
    )
    p.add_argument("--cases", help="Comma-separated subset of case IDs to run")
    p.add_argument("--validate-manifest-only", action="store_true", help="Validate manifest schema, hashes, and quotes then exit")
    p.add_argument("--allow-missing-files", action="store_true", help="Skip on-disk file/quote verification (for CI without AFS)")
    p.add_argument("--dry-run", action="store_true", help="Build and leak-audit all blind packets without invoking a model")
    p.add_argument("--responses", type=Path, help="Score pre-recorded model responses JSON offline")
    p.add_argument("--packets-dir", type=Path, help="Optional directory to keep materialized blind packets")
    p.add_argument("--out", type=Path, help="Write JSON evaluation report to this path")
    p.add_argument("--out-md", type=Path, help="Write Markdown evaluation summary to this path")
    p.add_argument(
        "--compare",
        nargs=2,
        metavar=("EVAL_A_JSON", "EVAL_B_JSON"),
        type=Path,
        help="Compare two saved eval JSON reports side by side",
    )
    p.add_argument(
        "--legacy-unlocated-rejects",
        action="store_true",
        help="Score a reject even when it cites no boxed blocking finding (pre-2026-12-07 behaviour)",
    )
    p.add_argument("--timeout", type=int, default=180, help="Per-case live model timeout in seconds")
    return p.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = _parse_args(argv)

    if args.compare:
        rep_a = json.loads(args.compare[0].read_text(encoding="utf-8"))
        rep_b = json.loads(args.compare[1].read_text(encoding="utf-8"))
        md = render_comparison_markdown(rep_a, rep_b)
        if args.out_md:
            args.out_md.parent.mkdir(parents=True, exist_ok=True)
            args.out_md.write_text(md, encoding="utf-8")
        print(md)
        return 0

    ok, errors, val_summary = validate_manifest(
        args.manifest,
        verify_files=not args.allow_missing_files,
        verify_quotes=not args.allow_missing_files,
    )
    if args.validate_manifest_only:
        payload = {"valid": ok, "summary": val_summary, "errors": errors}
        print(json.dumps(payload, indent=2))
        return 0 if ok else 1
    if not ok:
        print(f"ERROR: manifest validation failed ({len(errors)} errors):", file=sys.stderr)
        for err in errors[:20]:
            print(f"  - {err}", file=sys.stderr)
        return 1

    manifest = load_manifest(args.manifest)
    selected_cases = list(manifest["cases"])
    if args.cases:
        want = {c.strip() for c in args.cases.split(",") if c.strip()}
        selected_cases = [c for c in selected_cases if c["id"] in want]
        if not selected_cases:
            print(f"ERROR: no cases matched --cases {args.cases!r}", file=sys.stderr)
            return 2

    rubric = blind_packet.load_rubric(manifest_classes=manifest.get("defect_classes"))

    tmp_ctx = None
    if args.packets_dir is not None:
        work_root = args.packets_dir
        work_root.mkdir(parents=True, exist_ok=True)
    else:
        tmp_ctx = tempfile.TemporaryDirectory(prefix="oos_blind_eval_")
        work_root = Path(tmp_ctx.name)

    try:
        built_packets: list[tuple[dict[str, Any], dict[str, Any], str, Path]] = []
        packet_to_case: dict[str, str] = {}

        for case in selected_cases:
            cid = case["id"]
            img_path = Path(case["image"]["path"])
            donors = [Path(case["donor"]["path"])] if case.get("donor") and case["donor"].get("path") else []
            forbidden = [cid]
            if case.get("verbatim_quote") and len(case["verbatim_quote"]) >= 8:
                forbidden.append(case["verbatim_quote"])

            # Build strictly blind packet first (to get opaque packet_id), then materialize into opaque dir
            pkt_preview, _, _ = blind_packet.build_blind_packet(
                candidate_images=[img_path],
                donor_images=donors,
                domain=case["domain"],
                rubric=rubric,
                forbidden_tokens=forbidden,
            )
            pkt_dir = work_root / pkt_preview["packet_id"]
            pkt, prompt, _ = blind_packet.build_blind_packet(
                candidate_images=[img_path],
                donor_images=donors,
                domain=case["domain"],
                rubric=rubric,
                out_dir=pkt_dir,
                hardlink=True,
                forbidden_tokens=forbidden,
            )
            packet_to_case[pkt["packet_id"]] = cid
            built_packets.append((case, pkt, prompt, pkt_dir))

        if args.dry_run:
            dry_summary = {
                "mode": "dry-run",
                "model": args.model,
                "manifest": str(args.manifest),
                "packets_built": len(built_packets),
                "leaks_detected": 0,
                "manifest_summary": val_summary,
                "sample_packet_ids": [p["packet_id"] for _, p, _, _ in built_packets[:5]],
            }
            if args.out:
                args.out.parent.mkdir(parents=True, exist_ok=True)
                args.out.write_text(json.dumps(dry_summary, indent=2) + "\n", encoding="utf-8")
            print(json.dumps(dry_summary, indent=2))
            return 0

        if args.responses is not None:
            predictions = _load_predictions_file(args.responses, packet_to_case)
        else:
            predictions = {}
            for case, pkt, prompt, pkt_dir in built_packets:
                cid = case["id"]
                try:
                    if args.backend == "agy":
                        predictions[cid] = run_agy_reviewer(args.model, pkt_dir, prompt, timeout_s=args.timeout)
                    else:
                        predictions[cid] = run_gemini_api_reviewer(args.model, pkt_dir, prompt)
                except Exception as exc:
                    predictions[cid] = {"verdict": "error", "defect_classes": [], "findings": [], "error": str(exc)}

        report = score_predictions(
            manifest,
            predictions,
            model=args.model,
            selected_cases=selected_cases,
            require_located=not args.legacy_unlocated_rejects,
        )
        md = render_markdown_report(report)

        if args.out:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        if args.out_md:
            args.out_md.parent.mkdir(parents=True, exist_ok=True)
            args.out_md.write_text(md, encoding="utf-8")

        print(md)
        return 0
    finally:
        if tmp_ctx is not None:
            tmp_ctx.cleanup()


if __name__ == "__main__":
    raise SystemExit(main())

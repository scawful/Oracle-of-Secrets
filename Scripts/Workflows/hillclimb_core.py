#!/usr/bin/env python3
"""Core primitives for multi-round hill-climbing design & art workflows.

Provides:
- ``Candidate`` dataclass representing one round's mutated artifact.
- Deterministic Pareto-front + MAP-Elites diversity-preserving beam selector
  (``select_pareto_beam``).
- Plateau / target-achievement stopping rule (``should_stop``).
- Structured mutator and critic JSON schemas requiring 0..1 numeric subscores
  and concrete ``{severity, tile_x, tile_y, reason, fix_hint}`` defects.
- Token-compact top-K defect feedback formatter (``format_defect_feedback``).
- Pillow contact-sheet generator with score badges and candidate ID overlays
  (``build_contact_sheet``).
- Staging/disposable-path guards and sprite budget checks so workflows never
  mutate live ``.yazeproj/``, ``Roms/``, or ``DevBuilds/`` targets.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import tempfile
from typing import Any, Iterable, Sequence

try:
    from PIL import Image, ImageDraw, ImageFont
except ImportError:  # pragma: no cover - exercised via explicit missing-PIL test
    Image = None  # type: ignore[assignment]
    ImageDraw = None  # type: ignore[assignment]
    ImageFont = None  # type: ignore[assignment]


# ---------------------------------------------------------------------------
# Guardrails: Disposable Staging Enforcement
# ---------------------------------------------------------------------------

FORBIDDEN_LIVE_MARKERS: tuple[str, ...] = (
    ".yazeproj",
    "/Roms/",
    "/DevBuilds/",
)


def is_forbidden_live_path(path: str | Path, repo_root: Path | None = None) -> bool:
    """Return True if *path* targets a live project bundle, shared Roms, or DevBuilds."""
    raw = str(path)
    if not raw.strip():
        return False
    p = Path(raw).expanduser()
    try:
        resolved = str(p.resolve())
    except OSError:
        resolved = str(p)

    norm_candidates = (raw.replace("\\", "/"), resolved.replace("\\", "/"))
    for norm in norm_candidates:
        if ".yazeproj" in norm:
            return True
        for seg in ("/Roms/", "/DevBuilds/"):
            if seg in norm:
                return True
        if norm.endswith("/Roms") or norm.endswith("/DevBuilds"):
            return True
        if norm.startswith("Roms/") or norm.startswith("DevBuilds/"):
            return True

    if repo_root is not None:
        root_resolved = repo_root.resolve()
        for protected in (root_resolved / "Roms", root_resolved / "DevBuilds"):
            try:
                p.resolve().relative_to(protected)
                return True
            except (ValueError, OSError):
                pass
    return False


def validate_disposable_path(
    path: str | Path,
    *,
    purpose: str = "output",
    repo_root: Path | None = None,
) -> Path:
    """Ensure a write/staging path never targets live .yazeproj/, Roms/, or DevBuilds/."""
    if is_forbidden_live_path(path, repo_root=repo_root):
        raise ValueError(
            f"Refusing live {purpose} path {path!r}: workflows must write only to "
            "disposable staging directories, never live .yazeproj/, Roms/, or DevBuilds/."
        )
    return Path(path)


def ensure_staging_dir(
    requested: str | Path | None = None,
    *,
    prefix: str = "oos-hillclimb-",
    repo_root: Path | None = None,
) -> Path:
    """Return a verified writable disposable staging directory outside live paths."""
    if requested:
        target = validate_disposable_path(
            requested, purpose="staging_dir", repo_root=repo_root
        )
        target.mkdir(parents=True, exist_ok=True)
        return target
    return Path(tempfile.mkdtemp(prefix=prefix))


def copy_to_staging(
    src: str | Path,
    staging_dir: Path,
    *,
    dest_name: str | None = None,
) -> Path:
    """Copy a read-only source file (ROM, sheet, JSON) into disposable *staging_dir*."""
    src_path = Path(src).expanduser().resolve()
    if not src_path.is_file():
        raise FileNotFoundError(f"Source file does not exist: {src_path}")
    staging_dir.mkdir(parents=True, exist_ok=True)
    dst = validate_disposable_path(
        staging_dir / (dest_name or src_path.name), purpose="staged_copy"
    )
    if src_path != dst.resolve():
        shutil.copy2(src_path, dst)
    return dst


# ---------------------------------------------------------------------------
# Structured JSON Schemas
# ---------------------------------------------------------------------------

_SCORE_01: dict[str, Any] = {
    "type": "number",
    "minimum": 0.0,
    "maximum": 1.0,
}

DEFECT_SEVERITY_ORDER: dict[str, int] = {
    "critical": 0,
    "major": 1,
    "minor": 2,
}

DEFECT_ITEM_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "severity": {"type": "string", "enum": ["critical", "major", "minor"]},
        "tile_x": {"type": "integer", "minimum": 0},
        "tile_y": {"type": "integer", "minimum": 0},
        "reason": {"type": "string", "minLength": 5},
        "fix_hint": {"type": "string", "minLength": 5},
    },
    "required": ["severity", "tile_x", "tile_y", "reason", "fix_hint"],
    "additionalProperties": False,
}

MUTATOR_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "candidate_id": {"type": "string", "minLength": 1},
        "niche_key": {"type": "string", "minLength": 1},
        "branch": {"type": "string", "minLength": 1},
        "workspace_path": {"type": "string"},
        "patch_summary": {"type": "string", "minLength": 5},
        "hypothesis": {"type": "string", "minLength": 5},
        "staged_rom_path": {"type": "string"},
        "staged_artifacts": {"type": "array", "items": {"type": "string"}},
        "image_paths": {"type": "array", "items": {"type": "string"}},
        "changed_files": {"type": "array", "items": {"type": "string"}},
        "staging_only": {"type": "boolean"},
    },
    "required": [
        "candidate_id",
        "niche_key",
        "branch",
        "patch_summary",
        "staged_artifacts",
        "image_paths",
        "staging_only",
    ],
    "additionalProperties": False,
}


def _make_critic_schema(subscore_names: Sequence[str]) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            "candidate_id": {"type": "string", "minLength": 1},
            "overall_score": dict(_SCORE_01),
            "subscores": {
                "type": "object",
                "properties": {name: dict(_SCORE_01) for name in subscore_names},
                "required": list(subscore_names),
                "additionalProperties": False,
            },
            "defects": {
                "type": "array",
                "items": DEFECT_ITEM_SCHEMA,
            },
            "strengths": {
                "type": "array",
                "items": {"type": "string", "minLength": 3},
            },
        },
        "required": ["candidate_id", "overall_score", "subscores", "defects"],
        "additionalProperties": False,
    }


SPATIAL_CRITIC_SCHEMA: dict[str, Any] = _make_critic_schema(
    (
        "navigation_clarity",
        "collision_integrity",
        "landmark_hierarchy",
        "spatial_efficiency",
    )
)

VISUAL_CRITIC_SCHEMA: dict[str, Any] = _make_critic_schema(
    (
        "silhouette_readability",
        "palette_harmony",
        "tile_grammar_continuity",
        "detail_balance",
    )
)

CANON_CRITIC_SCHEMA: dict[str, Any] = _make_critic_schema(
    (
        "design_fidelity",
        "progression_pacing",
        "continuity_consistency",
        "regression_safety",
    )
)


# ---------------------------------------------------------------------------
# Candidate Model & Scoring Helpers
# ---------------------------------------------------------------------------

@dataclass
class Candidate:
    """Single design/art candidate evaluated during a hill-climb round."""

    id: str
    round_idx: int
    branch: str = ""
    patch_summary: str = ""
    metrics: dict[str, float] = field(default_factory=dict)
    critic_scores: dict[str, float] = field(default_factory=dict)
    defects: list[dict[str, Any]] = field(default_factory=list)
    image_paths: list[str] = field(default_factory=list)
    hard_gate_passed: bool = False
    niche_key: str = "default"
    pareto_rank: int = 0


def _clamp01(value: Any) -> float:
    try:
        num = float(value)
    except (TypeError, ValueError):
        return 0.0
    if num != num:  # NaN
        return 0.0
    return max(0.0, min(1.0, num))


def candidate_objective_value(candidate: Candidate, objective: str) -> float:
    """Read an objective score from critic_scores first, then metrics."""
    if objective in candidate.critic_scores:
        return _clamp01(candidate.critic_scores[objective])
    if objective in candidate.metrics:
        return _clamp01(candidate.metrics[objective])
    return 0.0


def candidate_aggregate_score(
    candidate: Candidate,
    objectives: Sequence[str] | None = None,
) -> float:
    """Mean score across *objectives* (or all critic_scores if unspecified)."""
    keys = list(objectives) if objectives else list(candidate.critic_scores.keys())
    if keys:
        return sum(candidate_objective_value(candidate, k) for k in keys) / len(keys)
    if candidate.metrics:
        vals = [_clamp01(v) for v in candidate.metrics.values()]
        return sum(vals) / len(vals)
    return 0.0


def normalize_defect(defect: dict[str, Any]) -> dict[str, Any]:
    """Normalize a defect dict into canonical schema-safe fields."""
    sev = str(defect.get("severity", "major")).strip().lower()
    if sev not in DEFECT_SEVERITY_ORDER:
        sev = "major"
    try:
        tx = max(0, int(defect.get("tile_x", 0)))
    except (TypeError, ValueError):
        tx = 0
    try:
        ty = max(0, int(defect.get("tile_y", 0)))
    except (TypeError, ValueError):
        ty = 0
    reason = " ".join(str(defect.get("reason", "unspecified defect")).split())
    fix_hint = " ".join(str(defect.get("fix_hint", "inspect cell and repair")).split())
    return {
        "severity": sev,
        "tile_x": tx,
        "tile_y": ty,
        "reason": reason,
        "fix_hint": fix_hint,
    }


def merge_critic_results(
    candidate: Candidate,
    critic_outputs: dict[str, dict[str, Any]],
) -> Candidate:
    """Populate *candidate.critic_scores*, *metrics*, and sorted *defects* from critic JSON."""
    subscore_totals: list[float] = []
    merged_defects: list[dict[str, Any]] = [
        normalize_defect(d) for d in candidate.defects
    ]

    for axis_key, payload in critic_outputs.items():
        if not isinstance(payload, dict):
            continue
        overall = payload.get("overall_score")
        subs = payload.get("subscores") or {}
        if isinstance(subs, dict) and subs:
            sub_vals = [_clamp01(v) for v in subs.values()]
            for sub_name, sub_val in subs.items():
                candidate.metrics[f"{axis_key}.{sub_name}"] = _clamp01(sub_val)
            sub_mean = sum(sub_vals) / len(sub_vals)
        else:
            sub_mean = 0.0
        axis_score = _clamp01(overall) if overall is not None else sub_mean
        candidate.critic_scores[axis_key] = axis_score
        subscore_totals.append(axis_score)

        for raw_defect in payload.get("defects") or []:
            if isinstance(raw_defect, dict):
                merged_defects.append(normalize_defect(raw_defect))

    if subscore_totals:
        candidate.metrics["overall"] = sum(subscore_totals) / len(subscore_totals)
    candidate.defects = sort_defects(merged_defects)
    return candidate


def sort_defects(defects: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """Deterministically sort defects by severity, then coordinates and reason."""
    normalized = [normalize_defect(d) for d in defects]
    normalized.sort(
        key=lambda d: (
            DEFECT_SEVERITY_ORDER.get(d["severity"], 99),
            d["tile_y"],
            d["tile_x"],
            d["reason"],
        )
    )
    return normalized


# ---------------------------------------------------------------------------
# Pareto Front + MAP-Elites Diversity-Preserving Beam Selection
# ---------------------------------------------------------------------------

def _dominates(
    a: Candidate,
    b: Candidate,
    objectives: Sequence[str],
) -> bool:
    """Return True iff *a* Pareto-dominates *b* across all *objectives* (maximization)."""
    a_vals = [candidate_objective_value(a, o) for o in objectives]
    b_vals = [candidate_objective_value(b, o) for o in objectives]
    return all(av >= bv for av, bv in zip(a_vals, b_vals)) and any(
        av > bv for av, bv in zip(a_vals, b_vals)
    )


def _assign_pareto_fronts(
    pool: list[Candidate],
    objectives: Sequence[str],
    start_rank: int = 1,
) -> list[list[Candidate]]:
    """Partition *pool* into non-dominated fronts and assign ``pareto_rank``."""
    if not pool:
        return []
    n = len(pool)
    dom_counts = [0] * n
    dominates_list: list[list[int]] = [[] for _ in range(n)]
    fronts_idx: list[list[int]] = []

    first_front: list[int] = []
    for i in range(n):
        for j in range(n):
            if i == j:
                continue
            if _dominates(pool[i], pool[j], objectives):
                dominates_list[i].append(j)
            elif _dominates(pool[j], pool[i], objectives):
                dom_counts[i] += 1
        if dom_counts[i] == 0:
            first_front.append(i)

    current = first_front
    rank = start_rank
    fronts: list[list[Candidate]] = []
    while current:
        front_cands: list[Candidate] = []
        next_front: list[int] = []
        for idx in current:
            cand = pool[idx]
            cand.pareto_rank = rank
            front_cands.append(cand)
            for dep in dominates_list[idx]:
                dom_counts[dep] -= 1
                if dom_counts[dep] == 0:
                    next_front.append(dep)
        fronts.append(front_cands)
        current = next_front
        rank += 1
    return fronts


def _crowding_distances(
    front: Sequence[Candidate],
    objectives: Sequence[str],
) -> dict[int, float]:
    """Compute NSGA-II crowding distance keyed by Python object identity."""
    if not front:
        return {}
    if len(front) <= 2:
        return {id(c): float("inf") for c in front}
    distances: dict[int, float] = {id(c): 0.0 for c in front}
    for obj in objectives:
        ordered = sorted(
            front, key=lambda c: (candidate_objective_value(c, obj), c.id)
        )
        lo = candidate_objective_value(ordered[0], obj)
        hi = candidate_objective_value(ordered[-1], obj)
        distances[id(ordered[0])] = float("inf")
        distances[id(ordered[-1])] = float("inf")
        span = hi - lo
        if span <= 0.0:
            continue
        for idx in range(1, len(ordered) - 1):
            prev_v = candidate_objective_value(ordered[idx - 1], obj)
            next_v = candidate_objective_value(ordered[idx + 1], obj)
            if distances[id(ordered[idx])] != float("inf"):
                distances[id(ordered[idx])] += (next_v - prev_v) / span
    return distances


def _rank_key(
    cand: Candidate,
    objectives: Sequence[str],
    crowding: dict[int, float],
) -> tuple[Any, ...]:
    vals = [candidate_objective_value(cand, o) for o in objectives]
    mean_score = sum(vals) / len(vals) if vals else 0.0
    min_score = min(vals) if vals else 0.0
    crowd = crowding.get(id(cand), 0.0)
    crowd_sort = -1e9 if crowd == float("inf") else -crowd
    return (
        cand.pareto_rank,
        -round(mean_score, 12),
        -round(min_score, 12),
        round(crowd_sort, 12),
        cand.id,
    )


def _select_from_tier(
    tier_pool: list[Candidate],
    objectives: Sequence[str],
    needed: int,
) -> list[Candidate]:
    """MAP-Elites diversity-first selection within a single hard-gate tier."""
    if not tier_pool or needed <= 0:
        return []

    crowding: dict[int, float] = {}
    by_rank: dict[int, list[Candidate]] = defaultdict(list)
    for c in tier_pool:
        by_rank[c.pareto_rank].append(c)
    for front in by_rank.values():
        crowding.update(_crowding_distances(front, objectives))

    by_niche: dict[str, list[Candidate]] = defaultdict(list)
    for c in tier_pool:
        niche = (c.niche_key or "").strip() or "default"
        by_niche[niche].append(c)

    # Phase 1: pick the single best elite per distinct niche (MAP-Elites).
    niche_elites: list[Candidate] = []
    for niche_cands in by_niche.values():
        niche_cands_sorted = sorted(
            niche_cands, key=lambda c: _rank_key(c, objectives, crowding)
        )
        niche_elites.append(niche_cands_sorted[0])

    niche_elites.sort(key=lambda c: _rank_key(c, objectives, crowding))
    selected: list[Candidate] = []
    selected_ids: set[int] = set()
    niche_counts: dict[str, int] = defaultdict(int)

    for elite in niche_elites:
        if len(selected) >= needed:
            break
        selected.append(elite)
        selected_ids.add(id(elite))
        niche_counts[(elite.niche_key or "").strip() or "default"] += 1

    # Phase 2: if beam_width exceeds distinct niches, fill from remaining candidates
    # preferring lower pareto_rank and least-represented niches.
    while len(selected) < needed:
        remaining = [c for c in tier_pool if id(c) not in selected_ids]
        if not remaining:
            break
        remaining.sort(
            key=lambda c: (
                c.pareto_rank,
                niche_counts[(c.niche_key or "").strip() or "default"],
                _rank_key(c, objectives, crowding),
            )
        )
        nxt = remaining[0]
        selected.append(nxt)
        selected_ids.add(id(nxt))
        niche_counts[(nxt.niche_key or "").strip() or "default"] += 1

    return selected


def select_pareto_beam(
    candidates: Sequence[Candidate],
    objectives: Sequence[str],
    beam_width: int = 2,
) -> list[Candidate]:
    """Select up to *beam_width* candidates using Pareto fronts + MAP-Elites diversity.

    Invariants:
    - Hard-gate passers always outrank hard-gate failures (lower ``pareto_rank``
      and strict tier priority).
    - Within each tier, non-dominated Pareto sorting assigns ``pareto_rank``
      (1 = non-dominated front).
    - Distinct ``niche_key`` elites are selected before taking duplicates from an
      already-represented niche, preventing homogeneous collapse.
    - Deterministic tie-breaking via mean objective score, min objective score,
      NSGA-II crowding distance, and ``candidate.id``.
    """
    if not candidates or beam_width <= 0:
        return []

    obj_list = list(objectives)
    if not obj_list:
        inferred = sorted(
            {k for c in candidates for k in c.critic_scores.keys()}
        )
        obj_list = inferred or ["overall"]

    passers = [c for c in candidates if c.hard_gate_passed]
    failures = [c for c in candidates if not c.hard_gate_passed]

    passer_fronts = _assign_pareto_fronts(passers, obj_list, start_rank=1)
    next_rank = (len(passer_fronts) + 1) if passer_fronts else 1
    _assign_pareto_fronts(failures, obj_list, start_rank=next_rank)

    selected = _select_from_tier(passers, obj_list, beam_width)
    if len(selected) < beam_width:
        selected.extend(
            _select_from_tier(failures, obj_list, beam_width - len(selected))
        )
    return selected


# ---------------------------------------------------------------------------
# Stopping Rule
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class StopDecision:
    """Structured result of ``should_stop`` supporting both bool checks and reason."""

    stop: bool
    reason: str
    best_score: float
    rounds_completed: int
    improvement: float | None = None

    def __bool__(self) -> bool:
        return self.stop


def _extract_round_summary(entry: Any) -> tuple[float, bool]:
    """Return ``(best_score, has_valid_candidate)`` for one round entry."""
    if isinstance(entry, (int, float)):
        return _clamp01(entry), True
    if isinstance(entry, dict):
        score = entry.get("best_score", entry.get("score", 0.0))
        valid = bool(entry.get("has_valid_candidate", True))
        return _clamp01(score), valid
    if isinstance(entry, Candidate):
        if not entry.hard_gate_passed:
            return 0.0, False
        return candidate_aggregate_score(entry), True
    if isinstance(entry, Sequence):
        cands = [c for c in entry if isinstance(c, Candidate)]
        if not cands:
            if entry:
                vals = [_extract_round_summary(x) for x in entry]
                return max(v[0] for v in vals), any(v[1] for v in vals)
            return 0.0, False
        passers = [c for c in cands if c.hard_gate_passed]
        if not passers:
            return 0.0, False
        return max(candidate_aggregate_score(c) for c in passers), True
    return 0.0, False


def _normalize_history_rounds(history: Sequence[Any]) -> list[tuple[float, bool]]:
    if not history:
        return []
    # Support a flat list of Candidate objects grouped by round_idx.
    if all(isinstance(item, Candidate) for item in history):
        grouped: dict[int, list[Candidate]] = defaultdict(list)
        for cand in history:
            grouped[cand.round_idx].append(cand)
        return [_extract_round_summary(grouped[r]) for r in sorted(grouped)]
    return [_extract_round_summary(item) for item in history]


def should_stop(
    history: Sequence[Any],
    max_rounds: int = 4,
    min_improvement: float = 0.03,
    target_score: float = 0.92,
) -> StopDecision:
    """Decide whether to halt hill-climbing on target achievement, plateau, or round cap.

    Supports ``history`` as a sequence of per-round ``list[Candidate]``, per-round
    numeric best scores, per-round dicts, or a flat ``list[Candidate]``.
    Returns a ``StopDecision`` (truthy when stopping) with ``reason`` in
    ``{"target_achieved", "plateau", "max_rounds", "continue"}``.
    """
    rounds = _normalize_history_rounds(history)
    if not rounds:
        return StopDecision(
            stop=False,
            reason="continue",
            best_score=0.0,
            rounds_completed=0,
            improvement=None,
        )

    scores = [s for s, _ in rounds]
    valid_flags = [v for _, v in rounds]
    latest_score, latest_valid = rounds[-1]
    best_overall = max(scores)
    rounds_completed = len(rounds)

    if latest_valid and latest_score >= target_score:
        return StopDecision(
            stop=True,
            reason="target_achieved",
            best_score=best_overall,
            rounds_completed=rounds_completed,
            improvement=(
                latest_score - max(scores[:-1]) if len(scores) >= 2 else None
            ),
        )

    if rounds_completed >= max_rounds:
        return StopDecision(
            stop=True,
            reason="max_rounds",
            best_score=best_overall,
            rounds_completed=rounds_completed,
            improvement=(
                latest_score - max(scores[:-1]) if len(scores) >= 2 else None
            ),
        )

    if len(scores) >= 2 and any(valid_flags[:-1]):
        prev_best = max(scores[:-1])
        improvement = latest_score - prev_best
        if improvement < min_improvement:
            return StopDecision(
                stop=True,
                reason="plateau",
                best_score=best_overall,
                rounds_completed=rounds_completed,
                improvement=improvement,
            )
        return StopDecision(
            stop=False,
            reason="continue",
            best_score=best_overall,
            rounds_completed=rounds_completed,
            improvement=improvement,
        )

    return StopDecision(
        stop=False,
        reason="continue",
        best_score=best_overall,
        rounds_completed=rounds_completed,
        improvement=None,
    )


# ---------------------------------------------------------------------------
# Prompt Compression: Top-K Defect Feedback
# ---------------------------------------------------------------------------

def format_defect_feedback(candidate: Candidate, max_defects: int = 3) -> str:
    """Compress a candidate's defects into at most *max_defects* concrete tile fixes."""
    if max_defects <= 0:
        return ""
    sorted_list = sort_defects(candidate.defects)
    top = sorted_list[:max_defects]
    score = candidate_aggregate_score(candidate)
    gate_tag = "PASS" if candidate.hard_gate_passed else "GATE_FAIL"
    header = (
        f"Parent {candidate.id} (r{candidate.round_idx}, niche={candidate.niche_key}, "
        f"score={score:.2f}, gate={gate_tag})"
    )
    if not top:
        return f"{header}: no concrete defects reported; refine polish and preserve invariants."
    lines = [f"{header} — fix top {len(top)} defect(s):"]
    for d in top:
        lines.append(
            f"- [{d['severity'].upper()}] ({d['tile_x']}, {d['tile_y']}): "
            f"{d['reason']} -> Fix: {d['fix_hint']}"
        )
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Pillow Contact Sheet Generator
# ---------------------------------------------------------------------------

def _load_font(size: int) -> Any:
    for font_path in (
        "/System/Library/Fonts/Menlo.ttc",
        "/System/Library/Fonts/Helvetica.ttc",
        "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
    ):
        if os.path.exists(font_path):
            try:
                return ImageFont.truetype(font_path, size)
            except OSError:
                continue
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def _text_size(draw: Any, text: str, font_obj: Any) -> tuple[int, int]:
    bbox = draw.textbbox((0, 0), text, font=font_obj)
    return max(1, bbox[2] - bbox[0]), max(1, bbox[3] - bbox[1])


def _coerce_panel(panel: Candidate | dict[str, Any]) -> dict[str, Any]:
    if isinstance(panel, Candidate):
        return {
            "candidate_id": panel.id,
            "image_path": panel.image_paths[0] if panel.image_paths else "",
            "score": candidate_aggregate_score(panel),
            "niche_key": panel.niche_key,
            "hard_gate_passed": panel.hard_gate_passed,
            "pareto_rank": panel.pareto_rank,
            "defect_count": len(panel.defects),
            "round_idx": panel.round_idx,
        }
    return {
        "candidate_id": str(panel.get("candidate_id") or panel.get("id") or "unknown"),
        "image_path": str(panel.get("image_path") or panel.get("path") or ""),
        "score": _clamp01(panel.get("score", 0.0)),
        "niche_key": str(panel.get("niche_key") or "default"),
        "hard_gate_passed": bool(panel.get("hard_gate_passed", True)),
        "pareto_rank": int(panel.get("pareto_rank", 0)),
        "defect_count": int(panel.get("defect_count", 0)),
        "round_idx": int(panel.get("round_idx", 0)),
    }


def _nearest_resample() -> int:
    if hasattr(Image, "Resampling"):
        return int(Image.Resampling.NEAREST)
    return int(Image.NEAREST)


def build_contact_sheet(
    panels: Sequence[Candidate | dict[str, Any]],
    out_path: str | Path,
    cols: int = 2,
    *,
    zoom: int = 1,
    title: str = "",
) -> Path:
    """Render a labeled multi-candidate comparison grid with score + ID overlays."""
    if Image is None or ImageDraw is None or ImageFont is None:
        raise RuntimeError(
            "Pillow (PIL) is required to generate contact sheets, but it is not "
            "installed. Install Pillow (`python3 -m pip install Pillow`) to use "
            "build_contact_sheet()."
        )
    if not panels:
        raise ValueError("panels must contain at least one candidate or panel dict")
    if cols < 1:
        raise ValueError("cols must be >= 1")
    if zoom < 1:
        raise ValueError("zoom must be >= 1")

    items = [_coerce_panel(p) for p in panels]
    loaded_images: list[Any] = []
    resample = _nearest_resample()

    for item in items:
        img_path = Path(item["image_path"]) if item["image_path"] else None
        if img_path and img_path.is_file():
            with Image.open(img_path) as raw:
                rgb = raw.convert("RGB")
                if zoom > 1:
                    rgb = rgb.resize(
                        (rgb.width * zoom, rgb.height * zoom),
                        resample=resample,
                    )
                loaded_images.append(rgb)
        else:
            loaded_images.append(None)

    valid_imgs = [im for im in loaded_images if im is not None]
    cell_img_w = max([256, *(im.width for im in valid_imgs)])
    cell_img_h = max([192, *(im.height for im in valid_imgs)])

    pad = 12
    header_h = 34
    footer_h = 26
    title_h = 36 if title else 0
    cell_w = cell_img_w
    cell_h = header_h + cell_img_h + footer_h

    rows = (len(items) + cols - 1) // cols
    sheet_w = pad + cols * (cell_w + pad)
    sheet_h = title_h + pad + rows * (cell_h + pad)

    canvas = Image.new("RGB", (sheet_w, sheet_h), (16, 20, 28))
    draw = ImageDraw.Draw(canvas)
    font_bold = _load_font(13)
    font_small = _load_font(11)

    if title:
        draw.rectangle((0, 0, sheet_w, title_h), fill=(22, 28, 38))
        draw.text((pad, 9), title, fill=(230, 237, 243), font=font_bold)

    for idx, (item, img) in enumerate(zip(items, loaded_images)):
        r = idx // cols
        c = idx % cols
        x0 = pad + c * (cell_w + pad)
        y0 = title_h + pad + r * (cell_h + pad)
        x1 = x0 + cell_w
        y1 = y0 + cell_h

        # Card surface + hairline
        draw.rectangle(
            (x0, y0, x1, y1),
            fill=(24, 32, 44),
            outline=(52, 64, 82),
            width=1,
        )

        # Header ID badge
        rank_tag = f" R{item['pareto_rank']}" if item["pareto_rank"] > 0 else ""
        id_text = f"{item['candidate_id']}{rank_tag}"
        id_w, id_h = _text_size(draw, id_text, font_bold)
        draw.rounded_rectangle(
            (x0 + 6, y0 + 5, x0 + 18 + id_w, y0 + 13 + id_h),
            radius=4,
            fill=(35, 46, 64),
            outline=(86, 108, 138),
        )
        draw.text((x0 + 12, y0 + 8), id_text, fill=(235, 242, 250), font=font_bold)

        # Score badge
        score_val = item["score"]
        passed = item["hard_gate_passed"]
        if not passed:
            badge_bg = (165, 42, 42)
            badge_text = f"{score_val:.2f} FAIL"
        elif score_val >= 0.85:
            badge_bg = (36, 128, 66)
            badge_text = f"{score_val:.2f} PASS"
        else:
            badge_bg = (176, 122, 24)
            badge_text = f"{score_val:.2f} PASS"

        bw, bh = _text_size(draw, badge_text, font_bold)
        bx1 = x1 - 6
        bx0 = bx1 - bw - 14
        draw.rounded_rectangle(
            (bx0, y0 + 5, bx1, y0 + 13 + bh),
            radius=4,
            fill=badge_bg,
        )
        draw.text((bx0 + 7, y0 + 8), badge_text, fill=(255, 255, 255), font=font_bold)

        # Image area
        img_box_y0 = y0 + header_h
        if img is not None:
            paste_x = x0 + (cell_img_w - img.width) // 2
            paste_y = img_box_y0 + (cell_img_h - img.height) // 2
            canvas.paste(img, (paste_x, paste_y))
        else:
            draw.rectangle(
                (x0 + 4, img_box_y0 + 4, x1 - 4, img_box_y0 + cell_img_h - 4),
                fill=(42, 22, 26),
                outline=(170, 60, 60),
            )
            missing_lbl = f"NO IMAGE: {Path(item['image_path']).name or 'unset'}"
            draw.text(
                (x0 + 12, img_box_y0 + cell_img_h // 2 - 6),
                missing_lbl,
                fill=(255, 190, 190),
                font=font_small,
            )

        # Footer metadata
        footer_y = img_box_y0 + cell_img_h + 6
        footer_text = (
            f"niche={item['niche_key']} | r{item['round_idx']} | "
            f"defects={item['defect_count']}"
        )
        draw.text((x0 + 8, footer_y), footer_text, fill=(168, 182, 202), font=font_small)

    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out, format="PNG")
    return out


# ---------------------------------------------------------------------------
# Deterministic CLI / Sprite Hard-Gate Helpers
# ---------------------------------------------------------------------------

def run_command_checked(
    cmd: Sequence[str],
    *,
    cwd: Path | None = None,
    timeout: int = 90,
) -> dict[str, Any]:
    """Run a deterministic CLI check and capture returncode, stdout, stderr, and JSON."""
    proc = subprocess.run(
        list(cmd),
        cwd=str(cwd) if cwd else None,
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    parsed_json: Any = None
    out = proc.stdout.strip()
    if "{" in out or "[" in out:
        for idx, ch in enumerate(out):
            if ch in "{[":
                try:
                    parsed_json = json.loads(out[idx:])
                    break
                except json.JSONDecodeError:
                    continue
    return {
        "cmd": shlex.join(str(x) for x in cmd),
        "returncode": proc.returncode,
        "stdout": proc.stdout,
        "stderr": proc.stderr,
        "json": parsed_json,
    }


def check_sprite_sheet_budget(
    image_path: str | Path,
    *,
    bpp: int = 4,
    max_tiles_per_frame: int = 12,
    max_bytes: int = 28672,
    palette_path: str | Path | None = None,
) -> dict[str, Any]:
    """Deterministic pixel-art / OAM byte-budget & palette hard gate.

    Checks:
    - Indexed mode (or <= 2**bpp distinct colors if RGBA/RGB).
    - Dimensions divisible by 8x8 SNES tiles.
    - Packed SNES bitplane byte size ``(w * h * bpp) // 8 <= max_bytes``.
    - Optional BGR555 ``.bin``/``.pal`` or ``.json`` palette size ``<= 2**bpp``.
    - Non-empty opaque pixels and frame tile-count sanity.
    """
    if Image is None:
        raise RuntimeError(
            "Pillow (PIL) is required for deterministic sprite sheet inspection."
        )
    if bpp not in (3, 4):
        raise ValueError(f"Unsupported SNES bit depth bpp={bpp}; expected 3 or 4")

    defects: list[dict[str, Any]] = []
    p = Path(image_path)
    if not p.is_file():
        return {
            "passed": False,
            "bytes": 0,
            "tiles": 0,
            "defects": [
                {
                    "severity": "critical",
                    "tile_x": 0,
                    "tile_y": 0,
                    "reason": f"Sprite sheet image missing: {p}",
                    "fix_hint": "Render or export indexed sheet PNG into staging before running gate.",
                }
            ],
        }

    with Image.open(p) as im:
        w, h = im.size
        mode = im.mode
        if mode == "P":
            raw_pixels = (
                list(im.get_flattened_data())
                if hasattr(im, "get_flattened_data")
                else list(im.getdata())
            )
            used_indices = sorted(set(raw_pixels))
            max_index = max(used_indices) if used_indices else 0
            opaque_count = sum(1 for px in raw_pixels if px != 0)
        else:
            rgba = im.convert("RGBA")
            raw_rgba = (
                list(rgba.get_flattened_data())
                if hasattr(rgba, "get_flattened_data")
                else list(rgba.getdata())
            )
            opaque_colors = {px[:3] for px in raw_rgba if px[3] >= 128}
            opaque_count = sum(1 for px in raw_rgba if px[3] >= 128)
            max_index = len(opaque_colors)
            # Reserve slot 0 for transparency when estimating indexed color footprint.
            used_indices = list(range(len(opaque_colors) + 1))

    if w % 8 != 0 or h % 8 != 0 or w == 0 or h == 0:
        defects.append(
            {
                "severity": "critical",
                "tile_x": 0,
                "tile_y": 0,
                "reason": f"Sheet dimensions {w}x{h} are not non-zero multiples of 8px SNES tiles.",
                "fix_hint": "Pad or crop canvas to exact multiples of 8px (e.g., 128xN).",
            }
        )

    tile_count = (w // 8) * (h // 8)
    packed_bytes = (w * h * bpp) // 8
    if packed_bytes > max_bytes:
        defects.append(
            {
                "severity": "critical",
                "tile_x": 0,
                "tile_y": 0,
                "reason": f"Packed {bpp}bpp byte size {packed_bytes}B exceeds budget {max_bytes}B.",
                "fix_hint": "Trim unused sheet rows or deduplicate identical 8x8 tiles.",
            }
        )

    max_colors = 2 ** bpp
    if mode == "P" and max_index >= max_colors:
        defects.append(
            {
                "severity": "critical",
                "tile_x": 0,
                "tile_y": 0,
                "reason": f"Indexed pixel value {max_index} exceeds {bpp}bpp limit (0..{max_colors - 1}).",
                "fix_hint": f"Remap pixels to indices 0..{max_colors - 1} with 0=transparent.",
            }
        )
    elif mode != "P" and len(used_indices) > max_colors:
        defects.append(
            {
                "severity": "major",
                "tile_x": 0,
                "tile_y": 0,
                "reason": f"Sheet has {len(used_indices)} colors (> {max_colors} for {bpp}bpp) and is not indexed mode P.",
                "fix_hint": "Quantize to Yaze-editable indexed PNG (mode P, index 0 transparent).",
            }
        )

    if opaque_count == 0:
        defects.append(
            {
                "severity": "critical",
                "tile_x": 0,
                "tile_y": 0,
                "reason": "Sprite sheet contains zero opaque pixels.",
                "fix_hint": "Extract base sprite pixels into staging sheet before criticizing.",
            }
        )

    # Check per-16x16/frame OAM tile occupancy cap on non-empty 8x8 tiles when sheet is single-pose or grid
    if max_tiles_per_frame > 0 and tile_count > 0 and mode == "P":
        nonempty_tiles = 0
        with Image.open(p) as im:
            for ty in range(h // 8):
                for tx in range(w // 8):
                    crop = im.crop((tx * 8, ty * 8, tx * 8 + 8, ty * 8 + 8))
                    vals = (
                        list(crop.get_flattened_data())
                        if hasattr(crop, "get_flattened_data")
                        else list(crop.getdata())
                    )
                    if any(v != 0 for v in vals):
                        nonempty_tiles += 1
        # Flag only if single-frame sheet (<= 64px wide & <= 64px tall) exceeds max_tiles_per_frame
        if w <= 64 and h <= 64 and nonempty_tiles > max_tiles_per_frame:
            defects.append(
                {
                    "severity": "critical",
                    "tile_x": 0,
                    "tile_y": 0,
                    "reason": (
                        f"Frame uses {nonempty_tiles} non-empty 8x8 tiles, exceeding "
                        f"OAM !NbrTiles budget ({max_tiles_per_frame})."
                    ),
                    "fix_hint": "Reduce OAM tile footprint or use 16x16 OAM pairs.",
                }
            )

    if palette_path:
        pal = Path(palette_path)
        if not pal.is_file():
            defects.append(
                {
                    "severity": "critical",
                    "tile_x": 0,
                    "tile_y": 0,
                    "reason": f"Palette file missing: {pal}",
                    "fix_hint": "Provide 32-byte .pal/.bin BGR555 or hex JSON palette companion.",
                }
            )
        elif pal.suffix.lower() in (".bin", ".pal"):
            raw_pal = pal.read_bytes()
            if len(raw_pal) % 2 != 0 or len(raw_pal) == 0 or (len(raw_pal) // 2) > 16:
                defects.append(
                    {
                        "severity": "critical",
                        "tile_x": 0,
                        "tile_y": 0,
                        "reason": f"Invalid SNES BGR555 palette byte length ({len(raw_pal)}B).",
                        "fix_hint": "Export 16-color (32B) or 8-color (16B) BGR555 palette.",
                    }
                )
        elif pal.suffix.lower() == ".json":
            try:
                pal_colors = json.loads(pal.read_text())
                if not isinstance(pal_colors, list) or not (1 <= len(pal_colors) <= max_colors):
                    defects.append(
                        {
                            "severity": "critical",
                            "tile_x": 0,
                            "tile_y": 0,
                            "reason": f"JSON palette length invalid for {bpp}bpp (max {max_colors}).",
                            "fix_hint": f"Provide 1..{max_colors} #RRGGBB entries with index 0 transparent.",
                        }
                    )
            except (json.JSONDecodeError, OSError) as exc:
                defects.append(
                    {
                        "severity": "critical",
                        "tile_x": 0,
                        "tile_y": 0,
                        "reason": f"Malformed JSON palette: {exc}",
                        "fix_hint": "Fix JSON palette syntax.",
                    }
                )

    return {
        "passed": not any(d["severity"] == "critical" for d in defects),
        "width": w,
        "height": h,
        "mode": mode,
        "bytes": packed_bytes,
        "tiles": tile_count,
        "defects": sort_defects(defects),
    }


def validate_mutant_staging(
    mutant: dict[str, Any],
    *,
    repo_root: Path | None = None,
) -> list[dict[str, Any]]:
    """Verify a mutator payload did not target live .yazeproj/, Roms/, or DevBuilds/."""
    defects: list[dict[str, Any]] = []
    if not mutant.get("staging_only", False):
        defects.append(
            {
                "severity": "critical",
                "tile_x": 0,
                "tile_y": 0,
                "reason": "Mutator did not confirm staging_only=True.",
                "fix_hint": "Write only inside disposable staging dirs or isolated branch workspaces.",
            }
        )

    paths_to_check: list[tuple[str, str]] = []
    if mutant.get("staged_rom_path"):
        paths_to_check.append(("staged_rom_path", str(mutant["staged_rom_path"])))
    for p in mutant.get("staged_artifacts") or []:
        paths_to_check.append(("staged_artifact", str(p)))
    for p in mutant.get("image_paths") or []:
        paths_to_check.append(("image_path", str(p)))

    for label, path_str in paths_to_check:
        if is_forbidden_live_path(path_str, repo_root=repo_root):
            defects.append(
                {
                    "severity": "critical",
                    "tile_x": 0,
                    "tile_y": 0,
                    "reason": f"Forbidden live write target in {label}: {path_str}",
                    "fix_hint": "Redirect output to disposable staging_dir outside .yazeproj/, Roms/, and DevBuilds/.",
                }
            )
    return sort_defects(defects)


def build_round_summary(
    round_idx: int,
    beam: Sequence[Candidate],
    decision: StopDecision,
    contact_sheet_path: Path | None,
    objectives: Sequence[str],
) -> dict[str, Any]:
    """Build a JSON-serializable summary record for one completed hill-climb round."""
    return {
        "round_idx": round_idx,
        "stop": decision.stop,
        "stop_reason": decision.reason,
        "best_score": round(decision.best_score, 4),
        "improvement": (
            round(decision.improvement, 4)
            if decision.improvement is not None
            else None
        ),
        "contact_sheet": str(contact_sheet_path) if contact_sheet_path else None,
        "beam": [
            {
                "id": c.id,
                "niche_key": c.niche_key,
                "pareto_rank": c.pareto_rank,
                "hard_gate_passed": c.hard_gate_passed,
                "aggregate_score": round(candidate_aggregate_score(c, objectives), 4),
                "critic_scores": {
                    k: round(candidate_objective_value(c, k), 4) for k in objectives
                },
                "defect_count": len(c.defects),
                "branch": c.branch,
                "image_paths": list(c.image_paths),
            }
            for c in beam
        ],
    }


def plan_round_specs(
    round_idx: int,
    prefix: str,
    niches: Sequence[str],
    active_beam: Sequence[Candidate],
) -> list[tuple[str, str, Candidate | None]]:
    """Plan ``(candidate_id, niche_key, parent)`` tuples for the next round."""
    niche_list = [str(n) for n in niches] or ["default"]
    specs: list[tuple[str, str, Candidate | None]] = []
    if not active_beam:
        for idx, niche in enumerate(niche_list, start=1):
            specs.append((f"{prefix}_r{round_idx}_n{idx}_{niche}", niche, None))
        return specs

    for p_idx, parent in enumerate(active_beam, start=1):
        niche = parent.niche_key or niche_list[(p_idx - 1) % len(niche_list)]
        specs.append((f"{prefix}_r{round_idx}_p{p_idx}_{niche}", niche, parent))

    covered = {parent.niche_key for parent in active_beam}
    for niche in niche_list:
        if niche not in covered:
            specs.append((f"{prefix}_r{round_idx}_explore_{niche}", niche, active_beam[0]))
            break
    return specs


def extract_gate_defects_from_json(
    payload: Any,
    source_name: str,
) -> tuple[int, list[dict[str, Any]]]:
    """Convert deterministic checker JSON findings/errors into defect dicts."""
    if not isinstance(payload, dict):
        return 0, []
    defects: list[dict[str, Any]] = []
    err_count = 0

    def _parse_xy(item: dict[str, Any]) -> tuple[int, int]:
        for kx, ky in (("tile_x", "tile_y"), ("tx", "ty"), ("x", "y")):
            if kx in item and ky in item:
                try:
                    return max(0, int(item[kx] or 0)), max(0, int(item[ky] or 0))
                except (TypeError, ValueError):
                    pass
        for pair_key in ("foot_tile", "tile"):
            pair = item.get(pair_key)
            if isinstance(pair, (list, tuple)) and len(pair) >= 2:
                try:
                    return max(0, int(pair[0])), max(0, int(pair[1]))
                except (TypeError, ValueError):
                    pass
        return 0, 0

    finding_keys = (
        "errors",
        "findings",
        "issues",
        "seams",
        "violations",
        "seam_errors",
        "exit_findings",
        "entrance_findings",
        "cached_landing_findings",
        "check_a_findings",
        "check_b_findings",
    )
    for key in finding_keys:
        entries = payload.get(key)
        if not isinstance(entries, list):
            continue
        for item in entries:
            if isinstance(item, str) and item.strip():
                err_count += 1
                defects.append(
                    {
                        "severity": "critical",
                        "tile_x": 0,
                        "tile_y": 0,
                        "reason": f"[{source_name}] {item.strip()}",
                        "fix_hint": f"Resolve {source_name} failure in staged copy before retrying.",
                    }
                )
                continue
            if not isinstance(item, dict):
                continue
            sev_raw = str(item.get("severity", "ERROR")).upper()
            if key in ("findings", "check_a_findings") and sev_raw not in ("ERROR", "CRITICAL"):
                continue
            if key == "seams" and item.get("ok", False):
                continue
            err_count += 1
            tx, ty = _parse_xy(item)
            if key == "seam_errors" and tx == 0 and ty == 0:
                spans = [sp for sp in (item.get("spans") or []) if isinstance(sp, dict)]
                if spans:
                    tx = max(0, int(spans[0].get("start_tile", 0) or 0))
                code = f"seam:{item.get('axis', 'edge')}"
                msg = (
                    f"{item.get('map_a', '?')} <-> {item.get('map_b', '?')} "
                    f"({item.get('error_tile_count', 0)} error tiles)"
                )
            else:
                code = item.get("rule_id") or item.get("code") or item.get("kind") or source_name
                msg = (
                    item.get("message")
                    or item.get("reason")
                    or f"{code} deterministic check failed"
                )
            defects.append(
                {
                    "severity": "critical",
                    "tile_x": tx,
                    "tile_y": ty,
                    "reason": f"[{source_name}:{code}] {msg}",
                    "fix_hint": str(
                        item.get("fix_hint")
                        or f"Repair {code} mismatch at tile ({tx}, {ty}) in staged copy."
                    ),
                }
            )

    # Extract tile-pinned topology findings from check_world_topology.py nested checks.
    checks = payload.get("checks")
    if isinstance(checks, dict):
        minish_check = checks.get("minish_portal_connectivity")
        if isinstance(minish_check, dict):
            for subkey, code in (
                ("blocked_65_tiles_woods", "blocked_65"),
                ("narrow_65_corridors_woods", "narrow_65"),
            ):
                for item in minish_check.get(subkey) or []:
                    if not isinstance(item, dict):
                        continue
                    tx, ty = _parse_xy(item)
                    err_count += 1
                    defects.append(
                        {
                            "severity": "critical",
                            "tile_x": tx,
                            "tile_y": ty,
                            "reason": (
                                f"[{source_name}:{code}] map {item.get('map_id', '?')} "
                                f"corridor/tile at ({tx}, {ty}) failed Minish connectivity"
                            ),
                            "fix_hint": f"Clear 3-probe Minish $65 corridor at ({tx}, {ty}) in staged copy.",
                        }
                    )
        exit_check = checks.get("isolated_exit_yards")
        if isinstance(exit_check, dict):
            for item in exit_check.get("hazards") or []:
                if not isinstance(item, dict):
                    continue
                tx, ty = _parse_xy(item)
                err_count += 1
                defects.append(
                    {
                        "severity": "critical",
                        "tile_x": tx,
                        "tile_y": ty,
                        "reason": (
                            f"[{source_name}:exit_hazard] exit {item.get('exit_hex', item.get('exit_id', '?'))} "
                            f"on map {item.get('map_id', '?')} ({item.get('classification', 'HAZARD')})"
                        ),
                        "fix_hint": f"Unblock or preserve form retention at landing tile ({tx}, {ty}).",
                    }
                )
    return err_count, sort_defects(defects)


def resolve_z3ed(
    repo_root: Path | None = None,
    explicit: str | Path | None = None,
) -> Path | None:
    """Locate the z3ed CLI mirroring Scripts/Build/z3ed_locator.sh."""
    candidates: list[Path] = []
    if explicit:
        candidates.append(Path(explicit).expanduser())
    if os.environ.get("OOS_Z3ED_BIN"):
        candidates.append(Path(os.environ["OOS_Z3ED_BIN"]).expanduser())
    if repo_root is not None:
        candidates.append(repo_root.parent / "yaze" / "scripts" / "z3ed")
    on_path = shutil.which("z3ed")
    if on_path:
        candidates.append(Path(on_path))
    nightly = Path(
        os.environ.get("OOS_YAZE_NIGHTLY_APP", "~/Applications/Yaze Nightly.app")
    ).expanduser()
    candidates.append(nightly / "Contents" / "MacOS" / "z3ed")
    if nightly.exists():
        try:
            candidates.append(nightly.resolve().parent / "z3ed")
        except OSError:
            pass
    yaze_home = Path(os.environ.get("OOS_YAZE_HOME", "~/.local/yaze")).expanduser()
    candidates.extend(
        [
            yaze_home / "nightly" / "current" / "z3ed",
            yaze_home / "bin" / "z3ed",
            yaze_home / "z3ed",
        ]
    )
    for cand in candidates:
        if cand.is_file() and os.access(cand, os.X_OK):
            return cand
    return None

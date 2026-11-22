#!/usr/bin/env python3
"""Antigravity `run_workflow` script: 3bpp/4bpp Sprite Sheet & Palette Hill-Climbing Loop.

Enforces Oracle pixel-art & sprite-forge contracts (``oos-pixel-art-workflow``
and ``oos-sprite-forge``) using:
- Parallel branch-isolated mutators across distinct ``niche_key`` approaches
- Zero-repo-write disposable staging copies (never mutating live ``.yazeproj/``,
  ``Roms/``, ``DevBuilds/``, ``Data/graphics/``, ``Sprites/``, or ``Masks/``)
- Deterministic bitplane byte-budget, palette size, OAM ``!NbrTiles``, pose
  recipe, and sprite-compat hard gate BEFORE any LLM critic executes
- Parallel Silhouette / Palette / Animation-Continuity critics returning 0..1
  subscores and concrete ``(tile_x, tile_y)`` defects
- Pareto-front + MAP-Elites diversity-preserving beam selection
- Top-3 defect feedback compression + 4x nearest-neighbor zoom contact sheets

Invoke via Antigravity ``run_workflow`` tool:
    run_workflow(
        ScriptPath="<repo>/Scripts/Workflows/sprite_art_hillclimb_workflow.py",
        Description="Hill-climb 4bpp/3bpp sprite sheet and palette candidates",
        Args={
            "target_sprite": "farore_walk",
            "source_sheet": "/abs/path/to/editable_sheet.png",
            "palette_path": "/abs/path/to/palette.pal",
            "bpp": 4,
            "max_tiles_per_frame": 8,
            "max_bytes": 4096,
            "max_rounds": 4,
            "beam_width": 2,
        },
    )
"""
from __future__ import annotations

import json
from pathlib import Path
import sys
from typing import Any

_WORKFLOW_DIR: Path | None = None
if "__file__" in globals():
    _WORKFLOW_DIR = Path(__file__).resolve().parent
else:
    for _root in [*globals().get("WORKSPACES", ()), str(Path.cwd())]:
        _cand = Path(_root) / "Scripts" / "Workflows"
        if (_cand / "hillclimb_core.py").is_file():
            _WORKFLOW_DIR = _cand
            break
if _WORKFLOW_DIR is not None and str(_WORKFLOW_DIR) not in sys.path:
    sys.path.insert(0, str(_WORKFLOW_DIR))

from hillclimb_core import (  # noqa: E402
    CANON_CRITIC_SCHEMA,
    MUTATOR_SCHEMA,
    SPATIAL_CRITIC_SCHEMA,
    VISUAL_CRITIC_SCHEMA,
    Candidate,
    build_contact_sheet,
    build_round_summary,
    check_sprite_sheet_budget,
    copy_to_staging,
    ensure_staging_dir,
    format_defect_feedback,
    merge_critic_results,
    plan_round_specs,
    run_command_checked,
    select_pareto_beam,
    should_stop,
    sort_defects,
    validate_disposable_path,
    validate_mutant_staging,
)


_ARGS: dict[str, Any] = dict(globals().get("args") or {})
_WORKSPACES: tuple[str, ...] = tuple(globals().get("WORKSPACES") or ())
REPO_ROOT: Path = Path(_WORKSPACES[0]).resolve() if _WORKSPACES else Path.cwd().resolve()

OBJECTIVES: tuple[str, ...] = ("silhouette", "palette", "continuity")
DEFAULT_NICHES: tuple[str, ...] = ("donor_faithful", "compact_oam", "expressive_pose")

PROTECTED_ART_PREFIXES: tuple[str, ...] = (
    "Data/graphics/",
    "Sprites/NPCs/Data/",
    "Masks/gfx/",
)

CRITIC_SPECS: tuple[tuple[str, str, dict[str, Any], str], ...] = (
    (
        "silhouette",
        "Silhouette Critic",
        SPATIAL_CRITIC_SCHEMA,
        (
            "Evaluate sprite silhouette and OAM framing (`oos-pixel-art-workflow` Gate 4 + "
            "`oos-sprite-forge`): check 1x native readability beside MC Link / ALTTP Zelda, "
            "limb/cloak separation, zero clipped 8x8 tile borders, grounded foot alignment, "
            "and compact !NbrTiles OAM footprint."
        ),
    ),
    (
        "palette",
        "Palette Critic",
        VISUAL_CRITIC_SCHEMA,
        (
            "Evaluate 3bpp/4bpp palette and shading craft: strict index 0 transparency "
            "(zero interior black holes), hue contrast over Kalyxo/Abyss/dungeon floors, "
            "CGRAM row discipline (3bpp low half 1..7 or 4bpp 1..15), clean outline ramp, "
            "and damage-flash readability without row bleed."
        ),
    ),
    (
        "continuity",
        "Animation-Continuity Critic",
        CANON_CRITIC_SCHEMA,
        (
            "Evaluate frame-to-frame animation continuity and character canon: preserved "
            "in-repo head/face/hair anchor pixels, smooth stride/bob timing with zero "
            "moonwalking, consistent facing proportions, and zero blind procedural ASCII artifacts."
        ),
    ),
)


def _run_sprite_hard_gate(
    mutant: dict[str, Any],
    *,
    round_idx: int,
    staging_dir: Path,
    bpp: int,
    max_tiles_per_frame: int,
    max_bytes: int,
    palette_path: Path | None,
) -> Candidate:
    """Execute deterministic byte-budget, palette, pose & compat checks BEFORE critics."""
    cand_id = str(mutant.get("candidate_id") or f"spr_r{round_idx}")
    niche_key = str(mutant.get("niche_key") or "default")
    cand_dir = validate_disposable_path(staging_dir / cand_id, purpose="candidate_dir")
    cand_dir.mkdir(parents=True, exist_ok=True)

    defects = validate_mutant_staging(mutant, repo_root=REPO_ROOT)
    for rel_changed in mutant.get("changed_files") or []:
        norm = str(rel_changed).replace("\\", "/").lstrip("./")
        if any(norm.startswith(prefix) for prefix in PROTECTED_ART_PREFIXES):
            defects.append(
                {
                    "severity": "critical",
                    "tile_x": 0,
                    "tile_y": 0,
                    "reason": (
                        f"Gate 3 violation: unapproved write to master art asset {rel_changed!r}."
                    ),
                    "fix_hint": "Keep unapproved sprite drafts strictly inside disposable staging_dir.",
                }
            )

    metrics: dict[str, float] = {}
    image_paths = [str(p) for p in (mutant.get("image_paths") or [])]
    staged_artifacts = [str(p) for p in (mutant.get("staged_artifacts") or [])]

    sheet_candidates = [
        p for p in image_paths + staged_artifacts if str(p).lower().endswith(".png")
    ]
    if not sheet_candidates:
        defects.append(
            {
                "severity": "critical",
                "tile_x": 0,
                "tile_y": 0,
                "reason": "Mutator emitted no PNG sprite sheet in image_paths/staged_artifacts.",
                "fix_hint": "Export Yaze-editable indexed PNG sheet inside staging_dir.",
            }
        )
    else:
        cand_pal = palette_path
        for art in staged_artifacts:
            if str(art).lower().endswith((".pal", ".bin", ".json")) and "recipe" not in str(art).lower():
                cand_pal = Path(art)
                break
        budget = check_sprite_sheet_budget(
            sheet_candidates[0],
            bpp=bpp,
            max_tiles_per_frame=max_tiles_per_frame,
            max_bytes=max_bytes,
            palette_path=cand_pal,
        )
        metrics["packed_bytes"] = float(budget.get("bytes", 0))
        metrics["tile_count"] = float(budget.get("tiles", 0))
        metrics["byte_utilization"] = round(
            float(budget.get("bytes", 0)) / max(1, max_bytes), 4
        )
        defects.extend(budget.get("defects") or [])

    # Optional pose recipe deterministic check via Scripts/Graphics/sprite_pose.js
    recipe_files = [
        Path(p) for p in staged_artifacts if str(p).lower().endswith(".recipe.json")
    ]
    if recipe_files and recipe_files[0].is_file():
        pose_out = cand_dir / "pose_preview"
        pose_res = run_command_checked(
            [
                "node",
                str(REPO_ROOT / "Scripts/Graphics/sprite_pose.js"),
                "--recipe",
                str(recipe_files[0]),
                "--out",
                str(pose_out),
            ],
            cwd=REPO_ROOT,
        )
        if pose_res["returncode"] != 0:
            defects.append(
                {
                    "severity": "critical",
                    "tile_x": 0,
                    "tile_y": 0,
                    "reason": f"sprite_pose.js validation failed rc={pose_res['returncode']}",
                    "fix_hint": "Ensure every opaque pixel has one segment owner and valid pixelSha256.",
                }
            )
        elif (pose_out / "contact.png").is_file():
            contact = str(pose_out / "contact.png")
            if contact not in image_paths:
                image_paths.append(contact)

    # Optional staged ROM sprite-sheet compatibility check
    staged_rom_raw = str(mutant.get("staged_rom_path") or "").strip()
    if staged_rom_raw and Path(staged_rom_raw).is_file():
        compat_res = run_command_checked(
            [
                sys.executable,
                str(REPO_ROOT / "Scripts/Build/check_sprite_sheet_compat.py"),
                "--rom",
                staged_rom_raw,
                "--strict",
            ],
            cwd=REPO_ROOT,
        )
        if compat_res["returncode"] != 0:
            defects.append(
                {
                    "severity": "critical",
                    "tile_x": 0,
                    "tile_y": 0,
                    "reason": f"check_sprite_sheet_compat failed rc={compat_res['returncode']}",
                    "fix_hint": "Verify OAM VRAM slot, sheet format (3bpp vs 2bpp), and sprite palette ID.",
                }
            )

    sorted_defects = sort_defects(defects)
    hard_gate_passed = not any(d["severity"] == "critical" for d in sorted_defects)
    return Candidate(
        id=cand_id,
        round_idx=round_idx,
        branch=str(mutant.get("branch") or ""),
        patch_summary=str(mutant.get("patch_summary") or ""),
        metrics=metrics,
        critic_scores={obj: 0.0 for obj in OBJECTIVES},
        defects=sorted_defects,
        image_paths=image_paths,
        hard_gate_passed=hard_gate_passed,
        niche_key=niche_key,
        pareto_rank=0,
    )


def _mutator_prompt(
    *,
    cand_id: str,
    niche_key: str,
    round_idx: int,
    staging_dir: Path,
    target_sprite: str,
    bpp: int,
    max_tiles_per_frame: int,
    max_bytes: int,
    goal: str,
    staged_source_sheet: Path | None,
    staged_palette: Path | None,
    parent: Candidate | None,
) -> str:
    cand_dir = staging_dir / cand_id
    parent_block = (
        format_defect_feedback(parent, max_defects=3)
        if parent is not None
        else "Round 1 cold start — extract base pixels/donor reference and build first indexed sheet."
    )
    return (
        f"Sprite Art Mutator {cand_id} (round {round_idx}, niche={niche_key})\n\n"
        f"Target sprite: {target_sprite} ({bpp}bpp, <= {max_tiles_per_frame} tiles/frame, <= {max_bytes}B)\n"
        f"Art goal: {goal}\n"
        f"Source sheet copy (read-only): {staged_source_sheet or 'none'}\n"
        f"Palette copy (read-only): {staged_palette or 'none'}\n\n"
        "STRICT GUARDRAILS:\n"
        "- Follow `oos-pixel-art-workflow` (Gates 1-4) and `oos-sprite-forge`.\n"
        "- NEVER write to `Data/graphics/`, `Sprites/NPCs/Data/`, `Masks/gfx/`, live `.yazeproj/`, `Roms/`, or `DevBuilds/`.\n"
        f"- Emit ONLY Yaze-editable indexed PNGs (mode P, index 0 transparent), `.4bpp`/`.3bpp` binaries, and `.pal` files inside `{cand_dir}/` (`staging_only=True`).\n"
        "- Preserve existing in-repo head/face/color identity; no blind procedural ASCII pixel art.\n\n"
        f"Compressed Parent Feedback (top-3 defects max):\n{parent_block}\n"
    )


def _critic_prompt(cand: Candidate, axis_key: str, rubric: str, target_sprite: str) -> str:
    return (
        f"{axis_key.title()} Critic for sprite `{target_sprite}` candidate `{cand.id}` "
        f"(round {cand.round_idx}, niche={cand.niche_key})\n\n"
        f"Patch summary: {cand.patch_summary}\n"
        f"Image path(s) to inspect via `read_file`: {cand.image_paths}\n"
        f"Byte/tile gate metrics: {json.dumps(cand.metrics)}\n\n"
        f"Rubric:\n{rubric}\n\n"
        "Return strict JSON matching the schema with numeric 0..1 subscores and concrete "
        "`{severity, tile_x, tile_y, reason, fix_hint}` defects (8x8 tile or pixel coords >= 0)."
    )


async def _evaluate_candidate_critics(cand: Candidate, target_sprite: str) -> Candidate:
    critic_results = await parallel(
        CRITIC_SPECS,
        lambda spec: agent(
            prompt=_critic_prompt(cand, spec[0], spec[3], target_sprite),
            schema=spec[2],
            role=f"{spec[1]} ({cand.id})",
            workspace="inherit",
        ),
    )
    mapped = {spec[0]: result for spec, result in zip(CRITIC_SPECS, critic_results)}
    return merge_critic_results(cand, mapped)


# ---------------------------------------------------------------------------
# Main Top-Level Run-Workflow Execution
# ---------------------------------------------------------------------------

phase("Setup & Baseline Staging")
_target_sprite = str(_ARGS.get("target_sprite") or "custom_sprite")
_goal = str(_ARGS.get("goal") or "Improve 1x silhouette, palette contrast, and frame continuity")
_niches = [str(n) for n in (_ARGS.get("niches") or DEFAULT_NICHES)]
_bpp = int(_ARGS.get("bpp", 4))
_max_tiles_per_frame = int(_ARGS.get("max_tiles_per_frame", 12))
_max_bytes = int(_ARGS.get("max_bytes", 28672))
_max_rounds = int(_ARGS.get("max_rounds", 4))
_beam_width = int(_ARGS.get("beam_width", 2))
_target_score = float(_ARGS.get("target_score", 0.92))
_min_improvement = float(_ARGS.get("min_improvement", 0.03))
_zoom = int(_ARGS.get("zoom", 4))

_staging_dir = ensure_staging_dir(
    _ARGS.get("staging_dir"),
    prefix=f"oos-spr-hillclimb-{globals().get('CONVERSATION_ID', 'run')}-",
    repo_root=REPO_ROOT,
)

_staged_source_sheet: Path | None = None
if _ARGS.get("source_sheet"):
    _staged_source_sheet = copy_to_staging(
        str(_ARGS["source_sheet"]),
        _staging_dir / "baseline",
    )

_staged_palette: Path | None = None
if _ARGS.get("palette_path"):
    _staged_palette = copy_to_staging(
        str(_ARGS["palette_path"]),
        _staging_dir / "baseline",
    )

log(f"Sprite hillclimb staging: {_staging_dir}, target={_target_sprite}, {_bpp}bpp, zoom={_zoom}x")

_active_beam: list[Candidate] = []
_round_history: list[list[Candidate]] = []
_archive: list[Candidate] = []
_round_summaries: list[dict[str, Any]] = []

for _round_idx in range(1, _max_rounds + 1):
    phase(f"Round {_round_idx}: Parallel Branch Mutators")
    _specs = plan_round_specs(_round_idx, "spr", _niches, _active_beam)
    _mutants = await parallel(
        _specs,
        lambda item: agent(
            prompt=_mutator_prompt(
                cand_id=item[0],
                niche_key=item[1],
                round_idx=_round_idx,
                staging_dir=_staging_dir,
                target_sprite=_target_sprite,
                bpp=_bpp,
                max_tiles_per_frame=_max_tiles_per_frame,
                max_bytes=_max_bytes,
                goal=_goal,
                staged_source_sheet=_staged_source_sheet,
                staged_palette=_staged_palette,
                parent=item[2],
            ),
            schema=MUTATOR_SCHEMA,
            role=f"Sprite Mutator {item[0]}",
            workspace="branch",
        ),
    )

    phase(f"Round {_round_idx}: Deterministic Byte-Budget & Palette Hard Gate")
    _round_candidates = [
        _run_sprite_hard_gate(
            _m,
            round_idx=_round_idx,
            staging_dir=_staging_dir,
            bpp=_bpp,
            max_tiles_per_frame=_max_tiles_per_frame,
            max_bytes=_max_bytes,
            palette_path=_staged_palette,
        )
        for _m in _mutants
    ]
    _passers = [c for c in _round_candidates if c.hard_gate_passed]
    log(f"Round {_round_idx} hard gate: {len(_passers)}/{len(_round_candidates)} passed")

    phase(f"Round {_round_idx}: Parallel Critics (Gate Passers Only)")
    if _passers:
        await parallel(_passers, lambda c: _evaluate_candidate_critics(c, _target_sprite))

    phase(f"Round {_round_idx}: Pareto Beam & {_zoom}x Contact Sheet")
    _round_history.append(_round_candidates)
    _archive.extend(_round_candidates)
    _active_beam = select_pareto_beam(
        _active_beam + _round_candidates,
        objectives=OBJECTIVES,
        beam_width=_beam_width,
    )
    _sheet_path = build_contact_sheet(
        _round_candidates,
        _staging_dir / f"round_{_round_idx}_{_zoom}x_contact_sheet.png",
        cols=2,
        zoom=_zoom,
        title=f"Sprite '{_target_sprite}' Round {_round_idx} ({_zoom}x Nearest)",
    )
    _decision = should_stop(
        _round_history,
        max_rounds=_max_rounds,
        min_improvement=_min_improvement,
        target_score=_target_score,
    )
    _summary = build_round_summary(_round_idx, _active_beam, _decision, _sheet_path, OBJECTIVES)
    _round_summaries.append(_summary)
    log(f"Round {_round_idx} stop={_decision.stop} ({_decision.reason}), best={_decision.best_score:.3f}")
    if _decision.stop:
        break

phase("Final Pareto Summary")
_final_panels = _active_beam or _archive
_final_sheet = (
    build_contact_sheet(
        _final_panels,
        _staging_dir / f"final_pareto_beam_{_zoom}x.png",
        cols=2,
        zoom=_zoom,
        title=f"Final Sprite '{_target_sprite}' Pareto Beam ({_zoom}x Nearest)",
    )
    if _final_panels
    else None
)
_final_report = {
    "workflow": "sprite_art_hillclimb",
    "target_sprite": _target_sprite,
    "staging_dir": str(_staging_dir),
    "final_contact_sheet": str(_final_sheet),
    "rounds": _round_summaries,
    "winning_beam": _round_summaries[-1]["beam"] if _round_summaries else [],
}
print(json.dumps(_final_report, indent=2))

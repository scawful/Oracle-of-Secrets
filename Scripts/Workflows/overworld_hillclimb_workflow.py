#!/usr/bin/env python3
"""Antigravity `run_workflow` script: Overworld Screen & Region Hill-Climbing Loop.

Enforces ALTTP + GBC overworld design invariants (``alttp-overworld-design`` and
``gbc-overworld-design``) using:
- Parallel branch-isolated mutators across distinct ``niche_key`` strategies
- Disposable staging copies (never mutating live ``.yazeproj/``, ``Roms/``, or ``DevBuilds/``)
- Deterministic seam + OW grammar + reveal-safety + topology hard gates BEFORE
  any LLM critic executes
- Parallel Spatial / Visual / Route critics returning 0..1 subscores and concrete
  ``(tile_x, tile_y)`` defects
- Pareto-front + MAP-Elites diversity-preserving beam selection
- Top-3 defect feedback compression + Pillow contact sheets per round

Invoke via Antigravity ``run_workflow`` tool:
    run_workflow(
        ScriptPath="<repo>/Scripts/Workflows/overworld_hillclimb_workflow.py",
        Description="Hill-climb Eon Abyss / Kalyxo overworld screen",
        Args={
            "target_areas": ["0x40"],
            "source_rom": "/abs/path/to/readonly_copy.sfc",
            "goal": "Tighten GBC sightlines, loop shortcut, and cliff band closure",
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

# Ensure hillclimb_core is importable regardless of run_workflow's Cwd/sys.path.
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
    copy_to_staging,
    ensure_staging_dir,
    extract_gate_defects_from_json,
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

OBJECTIVES: tuple[str, ...] = ("spatial", "visual", "route")
DEFAULT_NICHES: tuple[str, ...] = ("loop_shortcut", "landmark_focal", "terrain_flow")

CRITIC_SPECS: tuple[tuple[str, str, dict[str, Any], str], ...] = (
    (
        "spatial",
        "Spatial Critic",
        SPATIAL_CRITIC_SCHEMA,
        (
            "Evaluate GBC/ALTTP overworld spatial clarity using `alttp-overworld-design` "
            "and `gbc-overworld-design`: verify one-idea/one-landmark discipline per 16x16 "
            "quadrant, 2-tile edge openings, collision-quadrant parity (walk/shallow/deep/"
            "ledge/cliff), arrival clearance, and choke-free lane sizing."
        ),
    ),
    (
        "visual",
        "Visual Critic",
        VISUAL_CRITIC_SCHEMA,
        (
            "Evaluate overworld visual grammar: closed cliff/wall/ledge bands (no uncapped "
            "mid-screen ends), natural curved cliff/shore silhouettes instead of box stacks, "
            "single terrain family + 1 accent, clustered ground props vs isolated noise, "
            "and non-regression of approved Oracle art packs ($31/$32, $3C V2, $B0)."
        ),
    ),
    (
        "route",
        "Route Critic",
        CANON_CRITIC_SCHEMA,
        (
            "Evaluate route flow and GBC/ALTTP canon fidelity: sightline from entry to next "
            "goal inside one 16x14 viewport, return-loop shortcut after goal, visible tells "
            "on secrets, meaningful dead-end payoffs, and exact cross-seam path/shore parity."
        ),
    ),
)


def _run_overworld_hard_gate(
    mutant: dict[str, Any],
    *,
    round_idx: int,
    staging_dir: Path,
    target_areas: list[str],
    source_rom: Path | None,
    region_preset: str,
    waypoints: list[str],
    route_form: str,
) -> Candidate:
    """Execute deterministic overworld seam, grammar, reveal & topology checks BEFORE critics."""
    cand_id = str(mutant.get("candidate_id") or f"ow_r{round_idx}")
    niche_key = str(mutant.get("niche_key") or "default")
    cand_dir = validate_disposable_path(staging_dir / cand_id, purpose="candidate_dir")
    cand_dir.mkdir(parents=True, exist_ok=True)

    defects = validate_mutant_staging(mutant, repo_root=REPO_ROOT)
    metrics: dict[str, float] = {}

    staged_rom_raw = str(mutant.get("staged_rom_path") or "").strip()
    staged_rom = Path(staged_rom_raw) if staged_rom_raw else None
    if staged_rom is not None and not staged_rom.is_file():
        defects.append(
            {
                "severity": "critical",
                "tile_x": 0,
                "tile_y": 0,
                "reason": f"Mutator declared missing staged_rom_path: {staged_rom}",
                "fix_hint": "Write patched ROM only inside disposable staging_dir.",
            }
        )
        staged_rom = None
    elif staged_rom is None and source_rom is not None:
        defects.append(
            {
                "severity": "critical",
                "tile_x": 0,
                "tile_y": 0,
                "reason": "source_rom provided but mutator omitted staged_rom_path.",
                "fix_hint": "Copy source_rom to staging_dir and apply candidate edits there.",
            }
        )

    if staged_rom is not None and not defects:
        # 1. Seam & arrival auditor
        seams_out = cand_dir / "seams.json"
        seams_cmd = [
            sys.executable,
            str(REPO_ROOT / "Scripts/Build/check_overworld_seams.py"),
            "--rom",
            str(staged_rom),
            "--out-json",
            str(seams_out),
            "--strict",
        ]
        if region_preset in ("all", "special", "kalyxo", "abyss", "zora-coast", "goron-coast", "courage-lyra", "deku-swamp"):
            seams_cmd.extend(["--region", region_preset])
        seams_res = run_command_checked(seams_cmd, cwd=REPO_ROOT)
        seam_payload = json.loads(seams_out.read_text()) if seams_out.is_file() else seams_res["json"]
        seam_errs, seam_defects = extract_gate_defects_from_json(seam_payload, "seams")
        metrics["seam_errors"] = float(seam_errs)
        defects.extend(seam_defects)
        if seams_res["returncode"] != 0 and seam_errs == 0:
            defects.append(
                {
                    "severity": "critical",
                    "tile_x": 0,
                    "tile_y": 0,
                    "reason": f"check_overworld_seams failed rc={seams_res['returncode']}",
                    "fix_hint": "Inspect seam continuity and arrival clearance on edited maps.",
                }
            )

        # 2. Overworld design grammar checker
        maps_arg = ",".join(target_areas)
        gram_res = run_command_checked(
            [
                sys.executable,
                str(REPO_ROOT / "Scripts/Overworld/check_ow_grammar.py"),
                "--rom",
                str(staged_rom),
                "--maps",
                maps_arg,
                "--json",
            ],
            cwd=REPO_ROOT,
        )
        gram_errs, gram_defects = extract_gate_defects_from_json(gram_res["json"], "grammar")
        metrics["grammar_errors"] = float(gram_errs)
        defects.extend(gram_defects)

        # 3. Sheet reveal & slot-6 TileType safety
        rev_res = run_command_checked(
            [
                sys.executable,
                str(REPO_ROOT / "Scripts/Build/check_sheet_reveal_safety.py"),
                "--rom",
                str(staged_rom),
                "--json",
                "--strict",
            ],
            cwd=REPO_ROOT,
        )
        rev_errs, rev_defects = extract_gate_defects_from_json(rev_res["json"], "reveal")
        metrics["reveal_errors"] = float(rev_errs)
        defects.extend(rev_defects)

        # 4. World topology reachability graph (when present in repo)
        topo_script = REPO_ROOT / "Scripts/Build/check_world_topology.py"
        if topo_script.is_file():
            topo_res = run_command_checked(
                [sys.executable, str(topo_script), "--rom", str(staged_rom), "--json", "--strict"],
                cwd=REPO_ROOT,
            )
            topo_errs, topo_defects = extract_gate_defects_from_json(topo_res["json"], "topology")
            metrics["topology_errors"] = float(topo_errs)
            defects.extend(topo_defects)
            if topo_res["returncode"] != 0 and topo_errs == 0:
                defects.append(
                    {
                        "severity": "critical",
                        "tile_x": 0,
                        "tile_y": 0,
                        "reason": f"check_world_topology failed rc={topo_res['returncode']}",
                        "fix_hint": "Verify Part 0 containment, Minish portal connectivity, and exit components.",
                    }
                )

        # 5. Optional cardinal waypoint collision audit
        if len(waypoints) >= 2:
            route_cmd = [
                sys.executable,
                str(REPO_ROOT / "Scripts/Build/check_overworld_route.py"),
                "--rom",
                str(staged_rom),
                "--area",
                target_areas[0],
                "--form",
                route_form,
                "--lift-level",
                "0",
                "--no-hammer",
                "--no-flippers",
            ]
            for wp in waypoints:
                route_cmd.extend(["--waypoint", str(wp)])
            route_res = run_command_checked(route_cmd, cwd=REPO_ROOT)
            if route_res["returncode"] != 0:
                defects.append(
                    {
                        "severity": "critical",
                        "tile_x": 0,
                        "tile_y": 0,
                        "reason": f"check_overworld_route blocked along waypoints {waypoints}",
                        "fix_hint": "Clear 3-probe collision blockage along candidate waypoints.",
                    }
                )

        # 6. Render visual board deterministically if mutator didn't emit images
        if not (mutant.get("image_paths") or []):
            board_out = cand_dir / f"{cand_id}_region.png"
            render_cmd = [
                sys.executable,
                str(REPO_ROOT / "Scripts/Tools/overworld_region_board.py"),
                "--rom",
                str(staged_rom),
                "--out",
                str(board_out),
            ]
            if region_preset in ("zora-coast", "goron-coast", "courage-lyra", "deku-swamp"):
                render_cmd.extend(["--region", region_preset])
            else:
                grid_spec = ",".join(a.removeprefix("0x").removeprefix("$") for a in target_areas)
                render_cmd.extend(["--grid", grid_spec])
            render_res = run_command_checked(render_cmd, cwd=REPO_ROOT)
            if render_res["returncode"] == 0 and board_out.is_file():
                mutant["image_paths"] = [str(board_out)]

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
        image_paths=[str(p) for p in (mutant.get("image_paths") or [])],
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
    target_areas: list[str],
    goal: str,
    staged_baseline_rom: Path | None,
    parent: Candidate | None,
) -> str:
    cand_dir = staging_dir / cand_id
    parent_block = (
        format_defect_feedback(parent, max_defects=3)
        if parent is not None
        else "Round 1 cold start from baseline — construct an initial candidate implementing this niche."
    )
    rom_note = (
        f"Read-only baseline ROM copy: `{staged_baseline_rom}`. Copy it into `{cand_dir}/candidate.sfc` before mutating."
        if staged_baseline_rom is not None
        else f"No ROM file supplied; emit staged patch specs and preview PNGs inside `{cand_dir}/`."
    )
    return (
        f"Overworld Mutator {cand_id} (round {round_idx}, niche={niche_key})\n\n"
        f"Target map area(s): {', '.join(target_areas)}\n"
        f"Design goal: {goal}\n"
        f"Assigned MAP-Elites niche strategy (`{niche_key}`): pursue a genuinely distinct layout "
        "approach matching this niche rather than averaging prior candidates.\n\n"
        "STRICT GUARDRAILS:\n"
        "- Follow `alttp-overworld-design` and `gbc-overworld-design` skills.\n"
        "- NEVER write to live `.yazeproj/`, `Roms/`, or `DevBuilds/` (`staging_only=True`).\n"
        f"- Write all staged ROM copies, patch artifacts, and rendered PNGs ONLY inside `{cand_dir}/`.\n"
        f"- {rom_note}\n"
        "- Keep approved Oracle art packs intact; verify seam continuity and 4-quadrant Tile16 collision.\n\n"
        f"Compressed Parent Feedback (top-3 defects max):\n{parent_block}\n"
    )


def _critic_prompt(cand: Candidate, axis_key: str, rubric: str, target_areas: list[str]) -> str:
    return (
        f"{axis_key.title()} Critic for candidate `{cand.id}` (round {cand.round_idx}, niche={cand.niche_key})\n\n"
        f"Target map area(s): {', '.join(target_areas)}\n"
        f"Patch summary: {cand.patch_summary}\n"
        f"Rendered image path(s) to inspect via `read_file`: {cand.image_paths}\n"
        f"Deterministic gate metrics: {json.dumps(cand.metrics)}\n\n"
        f"Rubric:\n{rubric}\n\n"
        "Return strict JSON matching the schema with numeric 0..1 subscores and concrete "
        "`{severity, tile_x, tile_y, reason, fix_hint}` defects (never vague prose)."
    )


async def _evaluate_candidate_critics(
    cand: Candidate,
    target_areas: list[str],
) -> Candidate:
    critic_results = await parallel(
        CRITIC_SPECS,
        lambda spec: agent(
            prompt=_critic_prompt(cand, spec[0], spec[3], target_areas),
            schema=spec[2],
            role=f"{spec[1]} ({cand.id})",
            workspace="inherit",
        ),
    )
    mapped = {
        spec[0]: result
        for spec, result in zip(CRITIC_SPECS, critic_results)
    }
    return merge_critic_results(cand, mapped)


# ---------------------------------------------------------------------------
# Main Top-Level Run-Workflow Execution
# ---------------------------------------------------------------------------

phase("Setup & Baseline Staging")
_target_areas = [str(a) for a in (_ARGS.get("target_areas") or ["0x40"])]
_goal = str(_ARGS.get("goal") or "Improve overworld flow, sightlines, seam parity, and visual grammar")
_niches = [str(n) for n in (_ARGS.get("niches") or DEFAULT_NICHES)]
_max_rounds = int(_ARGS.get("max_rounds", 4))
_beam_width = int(_ARGS.get("beam_width", 2))
_target_score = float(_ARGS.get("target_score", 0.92))
_min_improvement = float(_ARGS.get("min_improvement", 0.03))
_region_preset = str(_ARGS.get("region_preset") or "")
_raw_waypoints = _ARGS.get("waypoints") or []
_waypoints = [str(w) for w in _raw_waypoints] if isinstance(_raw_waypoints, list) else []
_route_form = str(_ARGS.get("route_form") or "human")

_staging_dir = ensure_staging_dir(
    _ARGS.get("staging_dir"),
    prefix=f"oos-ow-hillclimb-{globals().get('CONVERSATION_ID', 'run')}-",
    repo_root=REPO_ROOT,
)

_staged_baseline_rom: Path | None = None
if _ARGS.get("source_rom"):
    _staged_baseline_rom = copy_to_staging(
        str(_ARGS["source_rom"]),
        _staging_dir / "baseline",
        dest_name="baseline_readonly.sfc",
    )

log(f"Overworld hillclimb staging: {_staging_dir}, areas={_target_areas}, niches={_niches}")

_active_beam: list[Candidate] = []
_round_history: list[list[Candidate]] = []
_archive: list[Candidate] = []
_round_summaries: list[dict[str, Any]] = []

for _round_idx in range(1, _max_rounds + 1):
    phase(f"Round {_round_idx}: Parallel Branch Mutators")
    _specs = plan_round_specs(_round_idx, "ow", _niches, _active_beam)

    _mutants = await parallel(
        _specs,
        lambda item: agent(
            prompt=_mutator_prompt(
                cand_id=item[0],
                niche_key=item[1],
                round_idx=_round_idx,
                staging_dir=_staging_dir,
                target_areas=_target_areas,
                goal=_goal,
                staged_baseline_rom=_staged_baseline_rom,
                parent=item[2],
            ),
            schema=MUTATOR_SCHEMA,
            role=f"OW Mutator {item[0]}",
            workspace="branch",
        ),
    )

    phase(f"Round {_round_idx}: Deterministic Hard Gate")
    _round_candidates = [
        _run_overworld_hard_gate(
            _m,
            round_idx=_round_idx,
            staging_dir=_staging_dir,
            target_areas=_target_areas,
            source_rom=_staged_baseline_rom,
            region_preset=_region_preset,
            waypoints=_waypoints,
            route_form=_route_form,
        )
        for _m in _mutants
    ]
    _passers = [c for c in _round_candidates if c.hard_gate_passed]
    log(f"Round {_round_idx} hard gate: {len(_passers)}/{len(_round_candidates)} passed")

    phase(f"Round {_round_idx}: Parallel Critics (Gate Passers Only)")
    if _passers:
        await parallel(_passers, lambda c: _evaluate_candidate_critics(c, _target_areas))

    phase(f"Round {_round_idx}: Pareto Beam & Contact Sheet")
    _round_history.append(_round_candidates)
    _archive.extend(_round_candidates)
    _active_beam = select_pareto_beam(
        _active_beam + _round_candidates,
        objectives=OBJECTIVES,
        beam_width=_beam_width,
    )
    _sheet_path = build_contact_sheet(
        _round_candidates,
        _staging_dir / f"round_{_round_idx}_contact_sheet.png",
        cols=2,
        title=f"Overworld Hillclimb Round {_round_idx} ({','.join(_target_areas)})",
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
        _staging_dir / "final_pareto_beam.png",
        cols=2,
        title=f"Final Overworld Pareto Beam ({','.join(_target_areas)})",
    )
    if _final_panels
    else None
)
_final_report = {
    "workflow": "overworld_hillclimb",
    "staging_dir": str(_staging_dir),
    "final_contact_sheet": str(_final_sheet),
    "rounds": _round_summaries,
    "winning_beam": _round_summaries[-1]["beam"] if _round_summaries else [],
}
print(json.dumps(_final_report, indent=2))

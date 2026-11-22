#!/usr/bin/env python3
"""Antigravity `run_workflow` script: Dungeon Room & Encounter Hill-Climbing Loop.

Enforces ALTTP dungeon & encounter design invariants (``alttp-dungeon-design`` and
``alttp-encounter-design``) using:
- Parallel branch-isolated mutators across distinct ``niche_key`` strategies
- Disposable staging ROM/object-plan copies (never mutating live ``.yazeproj/``,
  ``Roms/``, or ``DevBuilds/``)
- Deterministic ``z3ed`` room inspect + object-validate trace + render hard gate
  BEFORE any LLM critic executes
- Parallel Pacing / Visual / Sightline critics returning 0..1 subscores and
  concrete ``(tile_x, tile_y)`` defects
- Pareto-front + MAP-Elites diversity-preserving beam selection
- Top-3 defect feedback compression + Pillow contact sheets per round

Invoke via Antigravity ``run_workflow`` tool:
    run_workflow(
        ScriptPath="<repo>/Scripts/Workflows/dungeon_hillclimb_workflow.py",
        Description="Hill-climb dungeon room layout and encounter sightlines",
        Args={
            "room_id": "0x98",
            "entrance_id": "0x34",
            "source_rom": "/abs/path/to/readonly_copy.sfc",
            "goal": "Improve entry sightline, first-use item teach, and return loop",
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
    copy_to_staging,
    ensure_staging_dir,
    format_defect_feedback,
    merge_critic_results,
    plan_round_specs,
    resolve_z3ed,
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

OBJECTIVES: tuple[str, ...] = ("pacing", "visual", "sightline")
DEFAULT_NICHES: tuple[str, ...] = ("sightline_puzzle", "loop_encounter", "layered_route")

CRITIC_SPECS: tuple[tuple[str, str, dict[str, Any], str], ...] = (
    (
        "pacing",
        "Pacing Critic",
        CANON_CRITIC_SCHEMA,
        (
            "Evaluate dungeon progression and encounter pacing (`alttp-dungeon-design` + "
            "`alttp-encounter-design`): verify arrival -> readable cue -> item action -> "
            "visible result -> return trip, no repeated identical control walks, safe "
            "first-use retry footing, and zero Hookshot/ranged bypass or one-way traps."
        ),
    ),
    (
        "visual",
        "Visual Critic",
        VISUAL_CRITIC_SCHEMA,
        (
            "Evaluate room architecture and visual craft: complete wall-kit families "
            "(straights, diagonals, inner/outer corners, end caps, door/stair surrounds), "
            "explicit BG1/BG2 layering, readable pot/switch/chest affordances, and zero "
            "bulbous/Frankenstein joins or occluded landings."
        ),
    ),
    (
        "sightline",
        "Sightline Critic",
        SPATIAL_CRITIC_SCHEMA,
        (
            "Evaluate spatial sightlines and actor ground clearance: immediate target/switch "
            "visibility from entry door, open projectile/ancilla lanes, enemy spawn ground "
            "matching role (never inside walls/pits), knockback recovery space, and clean "
            "upper-walk vs lower-pass bridge clearance."
        ),
    ),
)


def _validate_trace_defects(trace_path: Path, room_id: str) -> tuple[dict[str, float], list[dict[str, Any]]]:
    """Deterministically inspect a z3ed dungeon-object-validate trace JSON."""
    defects: list[dict[str, Any]] = []
    metrics: dict[str, float] = {"trace_cases": 0.0, "oob_tiles": 0.0}
    try:
        data = json.loads(trace_path.read_text())
    except (OSError, json.JSONDecodeError) as exc:
        defects.append(
            {
                "severity": "critical",
                "tile_x": 0,
                "tile_y": 0,
                "reason": f"Malformed z3ed trace JSON for room {room_id}: {exc}",
                "fix_hint": "Re-run z3ed dungeon-object-validate on valid staged ROM.",
            }
        )
        return metrics, defects

    cases = data.get("cases") if isinstance(data, dict) else None
    if not isinstance(cases, list) or not cases:
        defects.append(
            {
                "severity": "critical",
                "tile_x": 0,
                "tile_y": 0,
                "reason": f"Room {room_id} object trace produced zero cases.",
                "fix_hint": "Ensure room object plan defines valid native ALTTP room objects.",
            }
        )
        return metrics, defects

    metrics["trace_cases"] = float(len(cases))
    oob_count = 0
    for obj in cases:
        if not isinstance(obj, dict):
            continue
        for t in obj.get("tiles") or []:
            if not isinstance(t, dict):
                continue
            xt = int(t.get("x_tile", 0))
            yt = int(t.get("y_tile", 0))
            if not (0 <= xt < 64 and 0 <= yt < 64):
                oob_count += 1
                if len(defects) < 8:
                    defects.append(
                        {
                            "severity": "critical",
                            "tile_x": max(0, min(63, xt)),
                            "tile_y": max(0, min(63, yt)),
                            "reason": (
                                f"Object {obj.get('object_id')} writes out-of-bounds "
                                f"tile ({xt}, {yt}) outside 64x64 room grid."
                            ),
                            "fix_hint": "Clamp object origin/size within 0..63 room bounds.",
                        }
                    )
    metrics["oob_tiles"] = float(oob_count)
    return metrics, defects


def _parse_hex_id(val: Any) -> int | None:
    if val is None:
        return None
    text = str(val).strip()
    if not text:
        return None
    try:
        return int(text, 16)
    except ValueError:
        return None


def _run_dungeon_hard_gate(
    mutant: dict[str, Any],
    *,
    round_idx: int,
    staging_dir: Path,
    room_id: str,
    entrance_id: str,
    z3ed_bin: Path | None,
    source_rom: Path | None,
    project_context: str,
    preflight_contract: str,
) -> Candidate:
    """Execute deterministic z3ed room inspect/validate/render BEFORE any LLM critic."""
    cand_id = str(mutant.get("candidate_id") or f"dgn_r{round_idx}")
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
                "reason": f"Missing staged_rom_path: {staged_rom}",
                "fix_hint": "Write patched candidate ROM inside staging_dir only.",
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
                "fix_hint": "Copy baseline ROM into staging_dir and apply candidate plan there.",
            }
        )

    if staged_rom is not None and not defects:
        if z3ed_bin is None:
            defects.append(
                {
                    "severity": "critical",
                    "tile_x": 0,
                    "tile_y": 0,
                    "reason": "z3ed CLI binary not found for deterministic dungeon inspect/render gate.",
                    "fix_hint": "Set OOS_Z3ED_BIN or pass z3ed_bin in workflow args.",
                }
            )
        else:
            # 1. Room description & structural integrity check
            desc_cmd = [
                str(z3ed_bin),
                "dungeon-describe-room",
                f"--room={room_id}",
                f"--rom={staged_rom}",
                "--include-objects",
                "--include-relationships",
                "--format=json",
            ]
            if project_context:
                desc_cmd.append(f"--project-context={project_context}")
            desc_res = run_command_checked(desc_cmd, cwd=REPO_ROOT)
            if desc_res["returncode"] != 0:
                defects.append(
                    {
                        "severity": "critical",
                        "tile_x": 0,
                        "tile_y": 0,
                        "reason": f"z3ed dungeon-describe-room failed rc={desc_res['returncode']}",
                        "fix_hint": "Inspect room header, object stream, and entrance relationships.",
                    }
                )
            elif isinstance(desc_res["json"], dict):
                missing_data = int(desc_res["json"].get("project_objects_without_data", 0) or 0)
                metrics["missing_obj_data"] = float(missing_data)
                if missing_data > 0:
                    defects.append(
                        {
                            "severity": "critical",
                            "tile_x": 0,
                            "tile_y": 0,
                            "reason": f"Room has {missing_data} project_objects_without_data.",
                            "fix_hint": "Pass valid --project-context and avoid orphaned custom object IDs.",
                        }
                    )

            # 2. Object trace validation
            trace_path = cand_dir / "trace.json"
            val_res = run_command_checked(
                [
                    str(z3ed_bin),
                    "dungeon-object-validate",
                    f"--rom={staged_rom}",
                    f"--room={room_id}",
                    f"--trace-out={trace_path}",
                    "--format=json",
                ],
                cwd=REPO_ROOT,
            )
            if val_res["returncode"] != 0:
                defects.append(
                    {
                        "severity": "critical",
                        "tile_x": 0,
                        "tile_y": 0,
                        "reason": f"z3ed dungeon-object-validate failed rc={val_res['returncode']}",
                        "fix_hint": "Verify object stream encoding and tile selection extents.",
                    }
                )
            if trace_path.is_file():
                trace_metrics, trace_defects = _validate_trace_defects(trace_path, room_id)
                metrics.update(trace_metrics)
                defects.extend(trace_defects)

            # 3. Optional wall/stair preflight contract
            if preflight_contract and trace_path.is_file():
                pre_res = run_command_checked(
                    [
                        sys.executable,
                        str(REPO_ROOT / "Scripts/Rooms/dungeon_layout_preflight.py"),
                        "--trace",
                        str(trace_path),
                        "--contract",
                        preflight_contract,
                    ],
                    cwd=REPO_ROOT,
                )
                if pre_res["returncode"] != 0:
                    defects.append(
                        {
                            "severity": "critical",
                            "tile_x": 0,
                            "tile_y": 0,
                            "reason": f"dungeon_layout_preflight failed rc={pre_res['returncode']}",
                            "fix_hint": "Fix wall-assembly or stair-mouth owner contract mismatch.",
                        }
                    )

            # 4. Deterministic z3ed render for critic inspection + contact sheet
            room_png = cand_dir / f"{cand_id}_room.png"
            render_cmd = [
                str(z3ed_bin),
                "dungeon-render",
                f"--rom={staged_rom}",
                f"--room={room_id}",
                f"--output={room_png}",
                "--format=json",
            ]
            if entrance_id:
                ent_flag = "--entrance"
                ent_res = run_command_checked(
                    [
                        str(z3ed_bin),
                        "dungeon-get-entrance",
                        f"--rom={staged_rom}",
                        f"--entrance={entrance_id}",
                        "--format=json",
                    ],
                    cwd=REPO_ROOT,
                )
                if isinstance(ent_res.get("json"), dict):
                    ent_room_num = _parse_hex_id(ent_res["json"].get("room_id"))
                    target_room_num = _parse_hex_id(room_id)
                    if (
                        ent_room_num is not None
                        and target_room_num is not None
                        and ent_room_num != target_room_num
                    ):
                        ent_flag = "--graphics-entrance"
                render_cmd.append(f"{ent_flag}={entrance_id}")
            if project_context:
                render_cmd.append(f"--project-context={project_context}")
            render_res = run_command_checked(render_cmd, cwd=REPO_ROOT)
            if render_res["returncode"] == 0 and room_png.is_file():
                existing = [str(p) for p in (mutant.get("image_paths") or [])]
                if str(room_png) not in existing:
                    mutant["image_paths"] = [str(room_png), *existing]
            elif render_res["returncode"] != 0:
                defects.append(
                    {
                        "severity": "critical",
                        "tile_x": 0,
                        "tile_y": 0,
                        "reason": f"z3ed dungeon-render failed rc={render_res['returncode']}",
                        "fix_hint": "Ensure valid blockset/palette and object stream before rendering.",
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
    room_id: str,
    entrance_id: str,
    goal: str,
    staged_baseline_rom: Path | None,
    parent: Candidate | None,
) -> str:
    cand_dir = staging_dir / cand_id
    parent_block = (
        format_defect_feedback(parent, max_defects=3)
        if parent is not None
        else "Round 1 cold start from baseline — construct a valid native-object/encounter plan."
    )
    rom_note = (
        f"Copy read-only `{staged_baseline_rom}` to `{cand_dir}/candidate.sfc` before running dry-run -> --write -> readback."
        if staged_baseline_rom is not None
        else f"No ROM file supplied; write staged object-plan JSON and preview PNGs inside `{cand_dir}/`."
    )
    return (
        f"Dungeon Mutator {cand_id} (round {round_idx}, niche={niche_key})\n\n"
        f"Target room: {room_id} (entrance={entrance_id or 'header-default'})\n"
        f"Design goal: {goal}\n"
        f"Assigned MAP-Elites niche (`{niche_key}`): commit to a distinct spatial/encounter architecture.\n\n"
        "STRICT GUARDRAILS:\n"
        "- Follow `alttp-dungeon-design` and `alttp-encounter-design`.\n"
        "- NEVER write to live `.yazeproj/`, `Roms/`, or `DevBuilds/` (`staging_only=True`).\n"
        f"- Write all staged ROMs, object-plan JSONs, traces, and PNGs ONLY inside `{cand_dir}/`.\n"
        f"- {rom_note}\n"
        "- Respect byte limits as caps; never delete real room features solely to save bytes.\n\n"
        f"Compressed Parent Feedback (top-3 defects max):\n{parent_block}\n"
    )


def _critic_prompt(cand: Candidate, axis_key: str, rubric: str, room_id: str) -> str:
    return (
        f"{axis_key.title()} Critic for room `{room_id}` candidate `{cand.id}` "
        f"(round {cand.round_idx}, niche={cand.niche_key})\n\n"
        f"Patch summary: {cand.patch_summary}\n"
        f"Rendered room PNG(s) to inspect via `read_file`: {cand.image_paths}\n"
        f"Deterministic gate metrics: {json.dumps(cand.metrics)}\n\n"
        f"Rubric:\n{rubric}\n\n"
        "Return strict JSON matching the schema with numeric 0..1 subscores and concrete "
        "`{severity, tile_x, tile_y, reason, fix_hint}` defects (0..63 room tile coords)."
    )


async def _evaluate_candidate_critics(cand: Candidate, room_id: str) -> Candidate:
    critic_results = await parallel(
        CRITIC_SPECS,
        lambda spec: agent(
            prompt=_critic_prompt(cand, spec[0], spec[3], room_id),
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
_room_id = str(_ARGS.get("room_id") or "0x98")
_entrance_id = str(_ARGS.get("entrance_id") or "")
_goal = str(_ARGS.get("goal") or "Improve puzzle readability, wall-kit continuity, and encounter sightlines")
_niches = [str(n) for n in (_ARGS.get("niches") or DEFAULT_NICHES)]
_max_rounds = int(_ARGS.get("max_rounds", 4))
_beam_width = int(_ARGS.get("beam_width", 2))
_target_score = float(_ARGS.get("target_score", 0.92))
_min_improvement = float(_ARGS.get("min_improvement", 0.03))
_project_context = str(_ARGS.get("project_context") or "")
_preflight_contract = str(_ARGS.get("preflight_contract") or "")
_z3ed_bin = resolve_z3ed(REPO_ROOT, _ARGS.get("z3ed_bin"))

_staging_dir = ensure_staging_dir(
    _ARGS.get("staging_dir"),
    prefix=f"oos-dgn-hillclimb-{globals().get('CONVERSATION_ID', 'run')}-",
    repo_root=REPO_ROOT,
)

_staged_baseline_rom: Path | None = None
if _ARGS.get("source_rom"):
    _staged_baseline_rom = copy_to_staging(
        str(_ARGS["source_rom"]),
        _staging_dir / "baseline",
        dest_name="baseline_readonly.sfc",
    )

log(f"Dungeon hillclimb staging: {_staging_dir}, room={_room_id}, z3ed={_z3ed_bin}")

_active_beam: list[Candidate] = []
_round_history: list[list[Candidate]] = []
_archive: list[Candidate] = []
_round_summaries: list[dict[str, Any]] = []

for _round_idx in range(1, _max_rounds + 1):
    phase(f"Round {_round_idx}: Parallel Branch Mutators")
    _specs = plan_round_specs(_round_idx, "dgn", _niches, _active_beam)
    _mutants = await parallel(
        _specs,
        lambda item: agent(
            prompt=_mutator_prompt(
                cand_id=item[0],
                niche_key=item[1],
                round_idx=_round_idx,
                staging_dir=_staging_dir,
                room_id=_room_id,
                entrance_id=_entrance_id,
                goal=_goal,
                staged_baseline_rom=_staged_baseline_rom,
                parent=item[2],
            ),
            schema=MUTATOR_SCHEMA,
            role=f"Dungeon Mutator {item[0]}",
            workspace="branch",
        ),
    )

    phase(f"Round {_round_idx}: Deterministic z3ed Hard Gate")
    _round_candidates = [
        _run_dungeon_hard_gate(
            _m,
            round_idx=_round_idx,
            staging_dir=_staging_dir,
            room_id=_room_id,
            entrance_id=_entrance_id,
            z3ed_bin=_z3ed_bin,
            source_rom=_staged_baseline_rom,
            project_context=_project_context,
            preflight_contract=_preflight_contract,
        )
        for _m in _mutants
    ]
    _passers = [c for c in _round_candidates if c.hard_gate_passed]
    log(f"Round {_round_idx} hard gate: {len(_passers)}/{len(_round_candidates)} passed")

    phase(f"Round {_round_idx}: Parallel Critics (Gate Passers Only)")
    if _passers:
        await parallel(_passers, lambda c: _evaluate_candidate_critics(c, _room_id))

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
        title=f"Dungeon Room {_room_id} Hillclimb Round {_round_idx}",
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
        title=f"Final Dungeon Room {_room_id} Pareto Beam",
    )
    if _final_panels
    else None
)
_final_report = {
    "workflow": "dungeon_hillclimb",
    "room_id": _room_id,
    "staging_dir": str(_staging_dir),
    "final_contact_sheet": str(_final_sheet),
    "rounds": _round_summaries,
    "winning_beam": _round_summaries[-1]["beam"] if _round_summaries else [],
}
print(json.dumps(_final_report, indent=2))

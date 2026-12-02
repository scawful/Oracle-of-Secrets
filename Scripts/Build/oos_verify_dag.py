#!/usr/bin/env python3
"""Tiered Verification StateGraph orchestrator for Oracle of Secrets.

Executes or plans an explicit T0 -> T1 -> T2 (-> T3) verification DAG driven by
Scripts/Build/impact_router.py, emitting per-node durations (ms), exit codes,
and pass/fail summaries, plus JSONL telemetry and an escape-ratchet log
(`record-escape` / `stats`).
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parents[1]
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import impact_router  # noqa: E402

DEFAULT_TELEMETRY_REL = Path(".cache/verify_dag_telemetry.jsonl")


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def resolve_telemetry_path(explicit: Path | None, repo_root: Path) -> Path:
    if explicit is not None:
        return explicit if explicit.is_absolute() else (repo_root / explicit)
    env_override = os.environ.get("OOS_VERIFY_TELEMETRY", "").strip()
    if env_override:
        p = Path(env_override)
        return p if p.is_absolute() else (repo_root / p)
    return repo_root / DEFAULT_TELEMETRY_REL


def _append_jsonl(path: Path, entry: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(entry, sort_keys=True) + "\n"
    with path.open("a", encoding="utf-8") as handle:
        handle.write(line)
        handle.flush()


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    records: list[dict[str, Any]] = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line:
            continue
        records.append(json.loads(line))
    return records


def _tail(text: str, max_lines: int = 12) -> str:
    lines = [line for line in text.splitlines() if line.strip()]
    return "\n".join(lines[-max_lines:])


def _gate_command(
    gate_rel: str,
    repo_root: Path,
    rom_path: Path | None,
    sym_path: Path | None,
    asm_log_path: Path | None,
    *,
    dry_run: bool = False,
) -> tuple[list[str] | None, str | None]:
    """Build exact CLI command for a T0 static gate, or return (None, skip_reason)."""
    script = str(repo_root / gate_rel)
    py = sys.executable
    dry_rom = rom_path if rom_path is not None else (repo_root / "Roms/oos168x.sfc" if dry_run else None)
    dry_sym = sym_path if sym_path is not None else (repo_root / "Roms/oos168x.sym" if dry_run else None)
    dry_log = asm_log_path if asm_log_path is not None else (repo_root / "Roms/oos168x.asm.log" if dry_run else None)

    if gate_rel == "Scripts/Build/verify_feature_flags.py":
        return [py, script, "--root", str(repo_root), "--strict"], None
    if gate_rel == "Scripts/Validate/validate_sprite_registry.py":
        return [py, script, "--strict"], None
    if gate_rel == "Scripts/Generate/validate_expanded_message_source.py":
        return [py, script, "--root", str(repo_root)], None
    if gate_rel == "Scripts/Generate/validate_custom_collision_source.py":
        cmd = [py, script, "--root", str(repo_root)]
        if rom_path is not None and rom_path.is_file():
            cmd.extend(["--rom", str(rom_path)])
        return cmd, None
    if gate_rel == "Scripts/QA/prewalk.py":
        # prewalk needs a route and a ROM; a bare invocation exits 2 (usage).
        if dry_rom is None or (not dry_run and not dry_rom.is_file()):
            return None, f"{gate_rel} requires --rom (route reachability needs a built ROM)"
        return [py, script, "--route", "all", "--rom", str(dry_rom)], None
    if gate_rel == "Scripts/Build/check_intro_containment.py":
        cmd = [py, script, "--root", str(repo_root), "--json"]
        if rom_path is not None and rom_path.is_file():
            cmd.extend(["--rom", str(rom_path)])
        return cmd, None
    if gate_rel == "Scripts/Build/check_progression_graph.py":
        cmd = [py, script, "--root", str(repo_root), "--json"]
        if rom_path is not None and rom_path.is_file():
            cmd.extend(["--rom", str(rom_path)])
        return cmd, None
    if gate_rel == "Scripts/Build/check_tile_family_graph.py":
        if dry_rom is None:
            return None, f"{gate_rel} requires --rom"
        return [py, script, "--rom", str(dry_rom), "--root", str(repo_root), "--check-cross-world", "--json"], None
    if gate_rel == "Scripts/Build/check_topology_extensions.py":
        if dry_rom is None:
            return None, f"{gate_rel} requires --rom"
        return [py, script, "--rom", str(dry_rom), "--root", str(repo_root), "--check", "all", "--json"], None

    if gate_rel in (
        "Scripts/Build/check_overworld_seams.py",
        "Scripts/Build/check_tile16_pins.py",
        "Scripts/Build/check_overlay_tile16.py",
        "Scripts/Build/check_sheet_reveal_safety.py",
        "Scripts/Build/check_sprite_sheet_compat.py",
        "Scripts/Build/check_world_topology.py",
    ):
        if dry_rom is None:
            return None, f"{gate_rel} requires --rom"
        if gate_rel == "Scripts/Build/check_overworld_seams.py":
            return [py, script, "--rom", str(dry_rom), "--region", "special", "--strict"], None
        if gate_rel == "Scripts/Build/check_tile16_pins.py":
            return [py, script, "--rom", str(dry_rom), "--check-exits", "--json"], None
        if gate_rel == "Scripts/Build/check_sheet_reveal_safety.py":
            return [py, script, "--rom", str(dry_rom), "--json"], None
        if gate_rel == "Scripts/Build/check_world_topology.py":
            return [py, script, "--rom", str(dry_rom), "--json", "--strict"], None
        return [py, script, "--rom", str(dry_rom)], None

    if gate_rel in (
        "Scripts/Build/check_zscream_overlap.py",
        "Scripts/Build/check_bank_overlap.py",
        "Scripts/Build/check_org_overlap.py",
    ):
        if dry_sym is None:
            return None, f"{gate_rel} requires --symbols (or sibling .sym of --rom)"
        return [py, script, "--symbols", str(dry_sym)], None

    if gate_rel == "Scripts/Validate/validate_minecart_starts.py":
        if dry_rom is None or dry_sym is None:
            return None, f"{gate_rel} requires --rom and --symbols"
        return [py, script, "--rom", str(dry_rom), "--symbols", str(dry_sym), "--json"], None

    if gate_rel == "Scripts/Build/bank_headroom.py":
        if dry_log is None or (not dry_run and not dry_log.is_file()):
            return None, f"{gate_rel} requires assembly .asm.log"
        return [py, script, "--log", str(dry_log)], None

    return [py, script], None


def _build_t1_test_commands(
    t1_tests: list[str],
    repo_root: Path,
    base_ref: str,
    *,
    explicit_paths: bool,
    shared_header_fanout: bool,
) -> tuple[list[list[str]], dict[str, Any]]:
    """Construct T1 test commands, preferring Tests/run_fast_tests.py when present."""
    fast_runner = repo_root / "Tests/run_fast_tests.py"
    root_tests = [t for t in t1_tests if t.startswith("Tests/") and "/" not in t[len("Tests/"):]]
    script_build_tests = [t for t in t1_tests if t.startswith("Scripts/Build/tests/")]
    other_tests = [
        t for t in t1_tests
        if t not in root_tests and t not in script_build_tests
    ]

    cmds: list[list[str]] = []
    meta: dict[str, Any] = {"fast_runner_used": False}
    py = sys.executable

    if root_tests:
        if fast_runner.is_file() and len(root_tests) == 1:
            cmds.append([
                py,
                str(fast_runner),
                "--jobs",
                "4",
                "--pattern",
                Path(root_tests[0]).name,
                "--json",
            ])
            meta["fast_runner_used"] = True
        elif fast_runner.is_file() and shared_header_fanout:
            cmds.append([
                py,
                str(fast_runner),
                "--jobs",
                "4",
                "--pattern",
                "test_*.py",
                "--json",
            ])
            meta["fast_runner_used"] = True
        elif fast_runner.is_file():
            cmds.append([
                py,
                str(fast_runner),
                "--jobs",
                "4",
                "--files",
                *root_tests,
                "--json",
            ])
            meta["fast_runner_used"] = True
        else:
            cmds.append([py, "-m", "unittest", *root_tests])

    if script_build_tests:
        for t in script_build_tests:
            cmds.append([
                py,
                "-m",
                "unittest",
                "discover",
                "-s",
                "Scripts/Build/tests",
                "-p",
                Path(t).name,
            ])

    if other_tests:
        cmds.append([py, "-m", "unittest", *other_tests])

    return cmds, meta


def _scene_batch_supported(repo_root: Path) -> bool:
    scene_py = repo_root / "Scripts/Agents/scene.py"
    if not scene_py.is_file():
        return False
    try:
        text = scene_py.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False
    return 'add_parser("batch"' in text or "add_parser('batch'" in text


def _build_t2_scene_commands(
    t2_scenes: list[str],
    repo_root: Path,
    rom_path: Path | None,
    *,
    checkpoints_dir: Path | None = None,
) -> tuple[list[list[str]], dict[str, Any]]:
    """Group suite scenarios into one suite_runner call and scenes into scene.py."""
    suite_scenarios: dict[str, list[str]] = {}
    scene_files: list[str] = []

    for ref in t2_scenes:
        if "#" in ref:
            suite_file, scenario_id = ref.split("#", 1)
            suite_scenarios.setdefault(suite_file, []).append(scenario_id)
        else:
            scene_files.append(ref)

    cmds: list[list[str]] = []
    py = sys.executable
    rom_arg = str(rom_path) if rom_path is not None else "Roms/oos168x.sfc"
    batch_supported = _scene_batch_supported(repo_root)

    for suite_file, ids in suite_scenarios.items():
        cmds.append([
            py,
            str(repo_root / "Tests/native/suite_runner.py"),
            "--suite",
            str(repo_root / suite_file),
            "--scenario",
            ",".join(ids),
            "--rom",
            rom_arg,
            "--format",
            "json",
        ])

    if scene_files:
        if batch_supported:
            batch_cmd = [
                py,
                str(repo_root / "Scripts/Agents/scene.py"),
                "batch",
                *[str(repo_root / sf) for sf in scene_files],
                "--rom",
                rom_arg,
                "--detectors",
                "--json",
            ]
            if checkpoints_dir is not None:
                batch_cmd.extend(["--checkpoints", str(checkpoints_dir)])
            cmds.append(batch_cmd)
        else:
            for sf in scene_files:
                cmds.append([
                    py,
                    str(repo_root / "Scripts/Agents/scene.py"),
                    "run",
                    str(repo_root / sf),
                    "--rom",
                    rom_arg,
                ])

    return cmds, {"scene_batch_used": bool(scene_files and batch_supported)}


def _run_commands(commands: list[list[str]], cwd: Path) -> tuple[int, float, str, str]:
    t0 = time.perf_counter()
    stdout_parts: list[str] = []
    stderr_parts: list[str] = []
    final_rc = 0
    for cmd in commands:
        proc = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, check=False)
        if proc.stdout:
            stdout_parts.append(proc.stdout)
        if proc.stderr:
            stderr_parts.append(proc.stderr)
        if proc.returncode != 0:
            final_rc = proc.returncode
            break
    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    return final_rc, elapsed_ms, _tail("\n".join(stdout_parts)), _tail("\n".join(stderr_parts))


def _make_node(
    node_id: str,
    tier: str,
    label: str,
    depends_on: list[str],
    commands: list[list[str]],
    *,
    metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "id": node_id,
        "tier": tier,
        "tier_num": impact_router.TIER_ORDER[tier],
        "label": label,
        "depends_on": depends_on,
        "commands": commands,
        "status": "pending",
        "exit_code": None,
        "duration_ms": 0.0,
        "skip_reason": None,
        "stdout_tail": "",
        "stderr_tail": "",
        "metadata": metadata or {},
    }


def run_verify_dag(
    *,
    repo_root: Path = REPO_ROOT,
    base: str = "HEAD~1",
    head: str = "HEAD",
    include_dirty: bool = False,
    explicit_paths: list[str] | None = None,
    max_tier: int = 2,
    rom_path: Path | None = None,
    symbols_path: Path | None = None,
    checkpoints_dir: Path | None = None,
    version: int = 168,
    build: bool = False,
    dry_run: bool = False,
    telemetry: bool = True,
    telemetry_path: Path | None = None,
) -> dict[str, Any]:
    """Build and optionally execute the T0 -> T1 -> T2 (-> T3) verification StateGraph."""
    repo_root = repo_root.resolve()
    resolved_rom = rom_path.resolve() if rom_path is not None else None
    resolved_sym = symbols_path.resolve() if symbols_path is not None else (
        resolved_rom.with_suffix(".sym") if resolved_rom is not None and resolved_rom.with_suffix(".sym").is_file() else None
    )
    resolved_log = (
        resolved_rom.with_suffix(".asm.log")
        if resolved_rom is not None and resolved_rom.with_suffix(".asm.log").is_file()
        else None
    )

    if explicit_paths is not None:
        changed = list(explicit_paths)
    else:
        changed = impact_router.collect_changed_paths(
            repo_root, base=base, head=head, include_dirty=include_dirty
        )
    plan = impact_router.route_paths(changed, repo_root=repo_root, base=base)
    rec_tier_num = impact_router.TIER_ORDER[plan["tier"]]

    # Construct explicit StateGraph nodes in strict T0 -> T1 -> T2 (-> T3) order.
    nodes: list[dict[str, Any]] = []

    # T0.1: Static gates (avoid duplicating check_world_topology.py when t0_world_topology owns it)
    topo_script = repo_root / "Scripts/Build/check_world_topology.py"
    topo_owns_world_check = topo_script.is_file() and (resolved_rom is not None or dry_run)
    t0_gate_cmds: list[list[str]] = []
    t0_skipped_gates: list[str] = []
    for gate in plan["t0_gates"]:
        if gate == "Scripts/Build/check_world_topology.py" and topo_owns_world_check:
            continue
        cmd, reason = _gate_command(
            gate, repo_root, resolved_rom, resolved_sym, resolved_log, dry_run=dry_run
        )
        if cmd is not None:
            t0_gate_cmds.append(cmd)
        elif dry_run:
            t0_gate_cmds.append([sys.executable, str(repo_root / gate)])
        elif reason:
            t0_skipped_gates.append(reason)
    nodes.append(_make_node(
        "t0_static_gates",
        "T0",
        "T0 Static Contracts & Guards",
        [],
        t0_gate_cmds,
        metadata={"skipped_gates": t0_skipped_gates},
    ))

    # T0.2: World Topology (prefer check_world_topology.py if merged, else check_intro_containment.py)
    topo_cmds: list[list[str]] = []
    topo_meta: dict[str, Any] = {"world_topology_merged": topo_script.is_file()}
    if topo_script.is_file():
        if resolved_rom is not None or dry_run:
            rom_arg = str(resolved_rom) if resolved_rom is not None else "Roms/oos168x.sfc"
            topo_cmds.append([sys.executable, str(topo_script), "--rom", rom_arg, "--json", "--strict"])
        else:
            topo_meta["fallback_reason"] = "check_world_topology.py requires --rom; running intro containment static check"
            topo_cmds.append([sys.executable, str(repo_root / "Scripts/Build/check_intro_containment.py"), "--root", str(repo_root), "--json"])
    else:
        cmd = [sys.executable, str(repo_root / "Scripts/Build/check_intro_containment.py"), "--root", str(repo_root), "--json"]
        if resolved_rom is not None and resolved_rom.is_file():
            cmd.extend(["--rom", str(resolved_rom)])
        topo_cmds.append(cmd)
        topo_meta["fallback_used"] = True
    nodes.append(_make_node(
        "t0_world_topology",
        "T0",
        "T0 World Topology & Containment",
        ["t0_static_gates"],
        topo_cmds,
        metadata=topo_meta,
    ))

    # T1.1: FastASM / ByteDiff
    build_cmd = ["bash", str(repo_root / "Scripts/Build/build_rom.sh"), str(version)]
    if plan["fast_asm_eligible"]:
        build_cmd.append("--fast-asm")
    t1_asm_cmds = [build_cmd] if (build or dry_run) and rec_tier_num >= 1 else []
    nodes.append(_make_node(
        "t1_fast_asm",
        "T1",
        "T1 FastASM & ByteDiff",
        ["t0_static_gates", "t0_world_topology"],
        t1_asm_cmds,
        metadata={"fast_asm": plan["fast_asm_eligible"], "build_requested": build},
    ))

    # T1.2: Cached LakeSnes / Unit Tests
    t1_test_cmds, t1_meta = _build_t1_test_commands(
        plan["t1_tests"],
        repo_root,
        base,
        explicit_paths=(explicit_paths is not None),
        shared_header_fanout=plan["shared_header_fanout"],
    )
    nodes.append(_make_node(
        "t1_lakesnes_tests",
        "T1",
        "T1 Cached LakeSnes & Unit Tests",
        ["t1_fast_asm"],
        t1_test_cmds if rec_tier_num >= 1 else [],
        metadata=t1_meta,
    ))

    # T2.1: Checkpoint Mesen Scenes
    resolved_checkpoints = checkpoints_dir.resolve() if checkpoints_dir is not None else (
        Path(os.environ["OOS_CHECKPOINTS_DIR"]).resolve()
        if os.environ.get("OOS_CHECKPOINTS_DIR", "").strip()
        else None
    )
    t2_cmds, t2_meta = _build_t2_scene_commands(
        plan["t2_scenes"],
        repo_root,
        resolved_rom,
        checkpoints_dir=resolved_checkpoints,
    )
    nodes.append(_make_node(
        "t2_mesen_scenes",
        "T2",
        "T2 Checkpoint Mesen Scenes",
        ["t1_fast_asm", "t1_lakesnes_tests"],
        t2_cmds if rec_tier_num >= 2 else [],
        metadata=t2_meta,
    ))

    # T3.1: Full Build + Gauntlet (only added when max_tier >= 3)
    if max_tier >= 3:
        t3_cmds = [
            ["bash", str(repo_root / "Scripts/Build/build_rom.sh"), str(version)],
            [sys.executable, str(repo_root / "Tests/native/beta1_gauntlet.py"), "--rom", str(resolved_rom or (repo_root / f"Roms/oos{version}x.sfc")), "--format", "json"],
        ] if rec_tier_num >= 3 else []
        nodes.append(_make_node(
            "t3_full_gauntlet",
            "T3",
            "T3 Full Build & Gauntlet",
            ["t2_mesen_scenes"],
            t3_cmds,
        ))

    # Execute or dry-run the DAG in topological order.
    upstream_failed_at: str | None = None
    stopped_early = False
    executed_tiers: list[str] = []
    skipped_tiers: list[str] = []

    for node in nodes:
        tier_num = node["tier_num"]
        tier_name = node["tier"]

        if tier_num > max_tier:
            node["status"] = "skipped"
            node["skip_reason"] = f"Stopped at --max-tier {max_tier}"
            stopped_early = True
            if tier_name not in skipped_tiers:
                skipped_tiers.append(tier_name)
            continue

        if upstream_failed_at is not None:
            node["status"] = "skipped"
            node["skip_reason"] = f"Upstream node {upstream_failed_at} failed"
            stopped_early = True
            if tier_name not in skipped_tiers:
                skipped_tiers.append(tier_name)
            continue

        if tier_num > rec_tier_num and tier_num > 0:
            node["status"] = "skipped"
            node["skip_reason"] = f"Not required for routed tier {plan['tier']}"
            if tier_name not in skipped_tiers:
                skipped_tiers.append(tier_name)
            continue

        if dry_run:
            if not node["commands"] and tier_num > 0:
                node["status"] = "skipped"
                node["skip_reason"] = f"No commands mapped for {node['id']}"
                if tier_name not in skipped_tiers:
                    skipped_tiers.append(tier_name)
            else:
                node["status"] = "planned"
                if tier_name not in executed_tiers:
                    executed_tiers.append(tier_name)
            continue

        # Live execution checks
        if node["id"] == "t1_fast_asm" and not build:
            node["status"] = "skipped"
            node["skip_reason"] = "ROM assembly skipped (pass --build to invoke build_rom.sh)"
            if tier_name not in skipped_tiers:
                skipped_tiers.append(tier_name)
            continue

        if node["id"] == "t2_mesen_scenes" and resolved_rom is None:
            node["status"] = "skipped"
            node["skip_reason"] = "Mesen scenes skipped (pass --rom to execute T2 scenes)"
            if tier_name not in skipped_tiers:
                skipped_tiers.append(tier_name)
            continue

        if not node["commands"]:
            node["status"] = "passed"
            node["exit_code"] = 0
            if tier_name not in executed_tiers:
                executed_tiers.append(tier_name)
            continue

        before_sha = (
            hashlib.sha256(resolved_rom.read_bytes()).hexdigest()
            if node["id"] == "t1_fast_asm" and resolved_rom is not None and resolved_rom.is_file()
            else None
        )
        rc, elapsed_ms, out_tail, err_tail = _run_commands(node["commands"], repo_root)
        node["duration_ms"] = elapsed_ms
        node["exit_code"] = rc
        node["stdout_tail"] = out_tail
        node["stderr_tail"] = err_tail

        if node["id"] == "t1_fast_asm" and before_sha is not None and resolved_rom is not None and resolved_rom.is_file():
            after_sha = hashlib.sha256(resolved_rom.read_bytes()).hexdigest()
            node["metadata"]["rom_sha256_before"] = before_sha
            node["metadata"]["rom_sha256_after"] = after_sha
            node["metadata"]["rom_bytes_changed"] = before_sha != after_sha

        if rc == 0:
            node["status"] = "passed"
            if tier_name not in executed_tiers:
                executed_tiers.append(tier_name)
        else:
            node["status"] = "failed"
            upstream_failed_at = node["id"]
            if tier_name not in executed_tiers:
                executed_tiers.append(tier_name)

    total_ms = round(sum(n["duration_ms"] for n in nodes), 2)
    failed_nodes = [n for n in nodes if n["status"] == "failed"]
    passed = len(failed_nodes) == 0
    overall_exit = failed_nodes[0]["exit_code"] if failed_nodes and failed_nodes[0]["exit_code"] else (0 if passed else 1)

    report: dict[str, Any] = {
        "schema_version": 1,
        "timestamp_utc": _utc_now(),
        "dry_run": dry_run,
        "base": base,
        "max_tier": max_tier,
        "recommended_tier": plan["tier"],
        "fast_asm_eligible": plan["fast_asm_eligible"],
        "changed_files": plan["changed_files"],
        "impact_plan": plan,
        "executed_tiers": executed_tiers,
        "skipped_tiers": skipped_tiers,
        "stopped_early": stopped_early,
        "nodes": nodes,
        "passed": passed,
        "exit_code": overall_exit,
        "summary": {
            "total_nodes": len(nodes),
            "passed": sum(1 for n in nodes if n["status"] == "passed"),
            "failed": len(failed_nodes),
            "skipped": sum(1 for n in nodes if n["status"] == "skipped"),
            "planned": sum(1 for n in nodes if n["status"] == "planned"),
            "total_duration_ms": total_ms,
        },
    }

    if telemetry and not dry_run:
        tpath = resolve_telemetry_path(telemetry_path, repo_root)
        _append_jsonl(
            tpath,
            {
                "event": "dag_run",
                "timestamp_utc": report["timestamp_utc"],
                "base": base,
                "recommended_tier": plan["tier"],
                "max_tier": max_tier,
                "changed_files": plan["changed_files"],
                "passed": passed,
                "exit_code": overall_exit,
                "total_duration_ms": total_ms,
                "nodes": [
                    {
                        "id": n["id"],
                        "tier": n["tier"],
                        "status": n["status"],
                        "duration_ms": n["duration_ms"],
                        "exit_code": n["exit_code"],
                    }
                    for n in nodes
                ],
            },
        )
        report["telemetry_path"] = str(tpath)

    return report


def compute_stats(telemetry_path: Path) -> dict[str, Any]:
    """Compute aggregated DAG run and escape-ratchet statistics from JSONL telemetry."""
    records = _read_jsonl(telemetry_path)
    runs = [r for r in records if r.get("event") == "dag_run"]
    escapes = [r for r in records if r.get("event") == "escape_ratchet"]

    node_totals: dict[str, list[float]] = {}
    for run in runs:
        for node in run.get("nodes", []):
            if isinstance(node, dict) and node.get("id") and node.get("status") in ("passed", "failed"):
                node_totals.setdefault(node["id"], []).append(float(node.get("duration_ms", 0.0)))

    per_node_avg_ms = {
        nid: round(sum(vals) / len(vals), 2)
        for nid, vals in sorted(node_totals.items())
        if vals
    }

    caught_counts = Counter(str(e.get("caught_tier", "unknown")) for e in escapes)
    target_counts = Counter(str(e.get("target_tier", "unknown")) for e in escapes)
    total_run_ms = sum(float(r.get("total_duration_ms", 0.0)) for r in runs)

    return {
        "schema_version": 1,
        "telemetry_path": str(telemetry_path),
        "total_records": len(records),
        "total_runs": len(runs),
        "passed_runs": sum(1 for r in runs if r.get("passed")),
        "failed_runs": sum(1 for r in runs if not r.get("passed")),
        "avg_duration_ms": round(total_run_ms / len(runs), 2) if runs else 0.0,
        "per_node_avg_ms": per_node_avg_ms,
        "total_escapes": len(escapes),
        "escapes_by_caught_tier": dict(sorted(caught_counts.items())),
        "escapes_by_target_tier": dict(sorted(target_counts.items())),
        "escapes": escapes,
    }


def record_escape(
    *,
    bug_id: str,
    files: list[str],
    caught_tier: str,
    target_tier: str,
    detector: str,
    note: str = "",
    telemetry_path: Path,
) -> dict[str, Any]:
    """Append an escape-ratchet entry to JSONL and return entry + updated stats."""
    expanded_files: list[str] = []
    for item in files:
        for token in item.split(","):
            cleaned = token.strip().replace("\\", "/")
            if cleaned:
                expanded_files.append(cleaned)

    entry = {
        "event": "escape_ratchet",
        "timestamp_utc": _utc_now(),
        "bug_id": bug_id,
        "files": expanded_files,
        "caught_tier": caught_tier,
        "target_tier": target_tier,
        "detector": detector,
        "note": note,
    }
    _append_jsonl(telemetry_path, entry)
    stats = compute_stats(telemetry_path)
    return {
        "recorded": entry,
        "stats": stats,
    }


def _format_dag_text(report: dict[str, Any]) -> str:
    lines = [
        f"Verify DAG: tier={report['recommended_tier']} max_tier=T{report['max_tier']} "
        f"dry_run={report['dry_run']} passed={report['passed']} "
        f"total={report['summary']['total_duration_ms']:.2f}ms",
        f"Changed files ({len(report['changed_files'])}): {', '.join(report['changed_files']) or 'none'}",
    ]
    for node in report["nodes"]:
        reason = f" ({node['skip_reason']})" if node.get("skip_reason") else ""
        rc = f" rc={node['exit_code']}" if node["exit_code"] is not None else ""
        lines.append(
            f"  [{node['tier']}] {node['id']:22s} status={node['status']:8s} "
            f"cmds={len(node['commands'])}{rc} {node['duration_ms']:.2f}ms{reason}"
        )
    return "\n".join(lines)


def _format_stats_text(stats: dict[str, Any]) -> str:
    lines = [
        f"Telemetry: {stats['telemetry_path']}",
        f"DAG runs: {stats['total_runs']} (passed={stats['passed_runs']}, failed={stats['failed_runs']}, avg={stats['avg_duration_ms']:.2f}ms)",
        f"Escapes recorded: {stats['total_escapes']} caught={stats['escapes_by_caught_tier']} target={stats['escapes_by_target_tier']}",
    ]
    for esc in stats["escapes"]:
        lines.append(
            f"  - {esc['bug_id']}: {esc['caught_tier']} -> {esc['target_tier']} "
            f"files={','.join(esc['files'])} detector={esc['detector']}"
        )
    return "\n".join(lines)


def _run_cli(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="oos_verify_dag.py",
        description=__doc__,
    )
    parser.add_argument("--base", default="HEAD~1", help="Git base ref (default: HEAD~1)")
    parser.add_argument("--head", default="HEAD", help="Git head ref (default: HEAD)")
    parser.add_argument("--include-dirty", action="store_true", help="Include uncommitted changes")
    parser.add_argument("--paths", nargs="*", help="Explicit changed paths (skips git diff)")
    parser.add_argument("--max-tier", type=int, choices=(0, 1, 2, 3), default=2, help="Highest tier to run (0..3)")
    parser.add_argument("--rom", type=Path, help="Optional ROM path for T0/T2 checks")
    parser.add_argument("--symbols", type=Path, help="Optional WLA .sym path")
    parser.add_argument("--checkpoints", type=Path, help="Optional CheckpointBank dir for T2 scene.py batch")
    parser.add_argument("--version", type=int, default=168, help="Numeric ROM version for build_rom.sh")
    parser.add_argument("--build", action="store_true", help="Execute build_rom.sh in T1 (requires explicit opt-in)")
    parser.add_argument("--dry-run", action="store_true", help="Plan DAG without running commands")
    parser.add_argument("--json", action="store_true", help="Emit JSON output")
    parser.add_argument("--telemetry", dest="telemetry", action="store_true", default=None, help="Write JSONL telemetry")
    parser.add_argument("--no-telemetry", dest="telemetry", action="store_false", help="Disable JSONL telemetry")
    parser.add_argument("--telemetry-path", type=Path, help="JSONL telemetry output path")
    parser.add_argument("--root", type=Path, default=REPO_ROOT, help="Repository root")
    args = parser.parse_args(argv)

    telemetry_enabled = (not args.dry_run) if args.telemetry is None else args.telemetry
    try:
        report = run_verify_dag(
            repo_root=args.root,
            base=args.base,
            head=args.head,
            include_dirty=args.include_dirty,
            explicit_paths=args.paths,
            max_tier=args.max_tier,
            rom_path=args.rom,
            symbols_path=args.symbols,
            checkpoints_dir=args.checkpoints,
            version=args.version,
            build=args.build,
            dry_run=args.dry_run,
            telemetry=telemetry_enabled,
            telemetry_path=args.telemetry_path,
        )
    except (OSError, RuntimeError, FileNotFoundError) as exc:
        print(f"oos_verify_dag: {exc}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(_format_dag_text(report))
    return int(report["exit_code"])


def _record_escape_cli(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="oos_verify_dag.py record-escape",
        description="Record an escape-ratchet entry and print updated telemetry stats.",
    )
    parser.add_argument("--bug-id", required=True, help="Bug identifier (e.g. B042)")
    parser.add_argument("--files", nargs="+", required=True, help="Affected file paths")
    parser.add_argument("--caught-tier", choices=("T0", "T1", "T2", "T3"), required=True)
    parser.add_argument("--target-tier", choices=("T0", "T1", "T2"), required=True)
    parser.add_argument("--detector", required=True, help="Command/detector to catch regression at target tier")
    parser.add_argument("--note", default="", help="Optional explanation")
    parser.add_argument("--telemetry-path", type=Path, help="JSONL telemetry file path")
    parser.add_argument("--root", type=Path, default=REPO_ROOT, help="Repository root")
    parser.add_argument("--json", action="store_true", help="Emit JSON output")
    args = parser.parse_args(argv)

    tpath = resolve_telemetry_path(args.telemetry_path, args.root.resolve())
    result = record_escape(
        bug_id=args.bug_id,
        files=args.files,
        caught_tier=args.caught_tier,
        target_tier=args.target_tier,
        detector=args.detector,
        note=args.note,
        telemetry_path=tpath,
    )
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print(f"Recorded escape {args.bug_id} ({args.caught_tier} -> {args.target_tier}) to {tpath}")
        print(_format_stats_text(result["stats"]))
    return 0


def _stats_cli(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="oos_verify_dag.py stats",
        description="Summarize DAG telemetry and escape-ratchet entries.",
    )
    parser.add_argument("--telemetry-path", type=Path, help="JSONL telemetry file path")
    parser.add_argument("--root", type=Path, default=REPO_ROOT, help="Repository root")
    parser.add_argument("--json", action="store_true", help="Emit JSON output")
    args = parser.parse_args(argv)

    tpath = resolve_telemetry_path(args.telemetry_path, args.root.resolve())
    stats = compute_stats(tpath)
    if args.json:
        print(json.dumps(stats, indent=2))
    else:
        print(_format_stats_text(stats))
    return 0


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if args and args[0] == "record-escape":
        return _record_escape_cli(args[1:])
    if args and args[0] == "stats":
        return _stats_cli(args[1:])
    if args and args[0] == "run":
        return _run_cli(args[1:])
    return _run_cli(args)


if __name__ == "__main__":
    raise SystemExit(main())

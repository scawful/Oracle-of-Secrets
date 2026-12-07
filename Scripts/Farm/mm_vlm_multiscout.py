#!/usr/bin/env python3
"""Parallel RTX 5090 VLM multi-scout launcher for Oracle of Secrets campaign playtests.

Opens (or reuses) an SSH loopback tunnel to Medical-Mechanica's multi-slot VLM
server (C:\\Users\\starw\\mm_vlm_multislot.ps1, default port 8086, qwen3-vl-8b-instruct),
runs N concurrent `Scripts/QA/campaign_play.py --perception vision` scouts against
a candidate ROM, optionally runs concurrent `Scripts/QA/campaign_judge.py --perception vision`
reviews, and writes `multiscout_summary.json`.

Usage:
  OOS_GAMEPLAY_SELECTION=<selection.json> python3 Scripts/Farm/mm_vlm_multiscout.py \
      --rom <candidate.sfc> --out <dir> \
      --scout intro::model: --scout showcase:<showcase.srm>:model: \
      --scout d2:<d2.srm>:model: --scout firsttime::first-time:"Exit house" \
      --decisions 12 --judge
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, asdict
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time
import urllib.request
from typing import Sequence

REPO_ROOT = Path(__file__).resolve().parents[2]
CAMPAIGN_PLAY = REPO_ROOT / "Scripts/QA/campaign_play.py"
CAMPAIGN_JUDGE = REPO_ROOT / "Scripts/QA/campaign_judge.py"


@dataclass
class ScoutSpec:
    name: str
    sram: str | None = None
    mode: str = "model"
    objective: str | None = None


def parse_scout_spec(raw: str) -> ScoutSpec:
    """Parse `name[:sram_path[:mode[:objective]]]` into a ScoutSpec."""
    parts = raw.split(":", 3)
    name = parts[0].strip()
    if not name:
        raise ValueError(f"Empty scout name in {raw!r}")
    sram = parts[1].strip() if len(parts) > 1 and parts[1].strip() else None
    mode = parts[2].strip() if len(parts) > 2 and parts[2].strip() else "model"
    if mode not in ("model", "first-time", "informed"):
        raise ValueError(f"Unsupported scout mode {mode!r} in {raw!r}")
    objective = parts[3].strip() if len(parts) > 3 and parts[3].strip() else None
    if mode == "model" and objective:
        raise ValueError(f"Scout {name!r}: --objective requires first-time or informed mode")
    return ScoutSpec(name=name, sram=sram, mode=mode, objective=objective)


def is_port_open(host: str, port: int, timeout: float = 0.5) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def wait_for_vlm(base_url: str, timeout: float = 15.0) -> dict:
    deadline = time.monotonic() + timeout
    last_err: Exception | None = None
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(f"{base_url}/v1/models", timeout=3) as resp:
                return json.loads(resp.read().decode())
        except Exception as exc:
            last_err = exc
            time.sleep(0.25)
    raise RuntimeError(f"VLM endpoint {base_url}/v1/models not ready: {last_err}")


def build_play_cmd(
    spec: ScoutSpec,
    *,
    rom: Path,
    out_dir: Path,
    owner: str,
    endpoint_v1: str,
    model: str,
    decisions: int,
    timeout: int,
    model_timeout: int,
    tripwires: bool = False,
) -> list[str]:
    cmd = [
        sys.executable,
        str(CAMPAIGN_PLAY),
        "--rom", str(rom),
        "--out", str(out_dir),
        "--owner", owner,
        "--label", f"vlm-{spec.name}",
        "--mode", spec.mode,
        "--perception", "vision",
        "--endpoint", endpoint_v1,
        "--model", model,
        "--decisions", str(decisions),
        "--timeout", str(timeout),
        "--model-timeout", str(model_timeout),
    ]
    if spec.objective:
        cmd += ["--objective", spec.objective]
    if spec.sram:
        cmd += ["--sram", str(Path(spec.sram).expanduser().resolve())]
    if tripwires:
        cmd.append("--tripwires")
    return cmd


def build_judge_cmd(
    run_json: Path,
    *,
    out_md: Path,
    endpoint_v1: str,
    model: str,
    timeout: int,
    from_step: int,
    through_step: int,
) -> list[str]:
    return [
        sys.executable,
        str(CAMPAIGN_JUDGE),
        "--perception", "vision",
        "--endpoint", endpoint_v1,
        "--model", model,
        "--timeout", str(timeout),
        "--from-step", str(from_step),
        "--through-step", str(through_step),
        "--out", str(out_md),
        str(run_json),
    ]


def run_multiscout(
    specs: Sequence[ScoutSpec],
    *,
    rom: Path,
    out_root: Path,
    host: str = "mm",
    remote_port: int = 8086,
    local_port: int = 8086,
    no_tunnel: bool = False,
    model: str = "qwen3-vl-8b-instruct",
    owner: str = "mm-vlm-multiscout",
    decisions: int = 12,
    timeout: int = 120,
    model_timeout: int = 30,
    max_workers: int = 8,
    tripwires: bool = False,
    judge: bool = False,
    judge_from: int = 1,
    judge_through: int = 4,
    judge_timeout: int = 45,
) -> dict:
    out_root.mkdir(parents=True, exist_ok=True)
    tunnel: subprocess.Popen | None = None
    if not no_tunnel and not is_port_open("127.0.0.1", local_port):
        tunnel = subprocess.Popen(
            [
                "ssh", "-o", "BatchMode=yes", "-o", "ExitOnForwardFailure=yes",
                "-N", "-L", f"{local_port}:127.0.0.1:{remote_port}", host,
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            text=True,
        )
    try:
        base_url = f"http://127.0.0.1:{local_port}"
        models_info = wait_for_vlm(base_url, timeout=15.0)
        endpoint_v1 = f"{base_url}/v1"

        def _one_scout(spec: ScoutSpec) -> dict:
            out_dir = out_root / spec.name
            cmd = build_play_cmd(
                spec,
                rom=rom,
                out_dir=out_dir,
                owner=owner,
                endpoint_v1=endpoint_v1,
                model=model,
                decisions=decisions,
                timeout=timeout,
                model_timeout=model_timeout,
                tripwires=tripwires,
            )
            t0 = time.perf_counter()
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout + 30)
            wall = round(time.perf_counter() - t0, 3)
            run_json = out_dir / "run.json"
            meta = {}
            if run_json.is_file():
                data = json.loads(run_json.read_text())
                steps = data.get("steps") or []
                meta = {
                    "status": data.get("status"),
                    "stop_reason": data.get("stop_reason"),
                    "steps": len(steps),
                    "distinct_pictures": data.get("distinct_pictures"),
                    "frames": steps[-1]["after"]["frame"] if steps else 0,
                    "run_json": str(run_json),
                }
            return {
                "spec": asdict(spec),
                "rc": proc.returncode,
                "wall_s": wall,
                "meta": meta,
                "stderr_tail": proc.stderr[-300:] if proc.returncode else "",
            }

        t_scouts = time.perf_counter()
        workers = max(1, min(max_workers, len(specs)))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            scout_results = list(pool.map(_one_scout, specs))
        scouts_wall = round(time.perf_counter() - t_scouts, 3)

        judge_results: list[dict] = []
        judge_wall = 0.0
        if judge:
            targets = [r for r in scout_results if r["rc"] == 0 and r["meta"].get("run_json")]

            def _one_judge(rec: dict) -> dict:
                name = rec["spec"]["name"]
                out_md = out_root / f"judge_{name}.md"
                cmd = build_judge_cmd(
                    Path(rec["meta"]["run_json"]),
                    out_md=out_md,
                    endpoint_v1=endpoint_v1,
                    model=model,
                    timeout=judge_timeout,
                    from_step=judge_from,
                    through_step=judge_through,
                )
                t0 = time.perf_counter()
                proc = subprocess.run(cmd, capture_output=True, text=True, timeout=judge_timeout + 30)
                wall = round(time.perf_counter() - t0, 3)
                return {
                    "name": name,
                    "rc": proc.returncode,
                    "wall_s": wall,
                    "out_md": str(out_md) if out_md.is_file() else None,
                    "stderr_tail": proc.stderr[-300:] if proc.returncode else "",
                }

            if targets:
                t_j = time.perf_counter()
                with ThreadPoolExecutor(max_workers=max(1, min(max_workers, len(targets)))) as pool:
                    judge_results = list(pool.map(_one_judge, targets))
                judge_wall = round(time.perf_counter() - t_j, 3)

        total_decisions = sum(r["meta"].get("steps", 0) for r in scout_results)
        ok_scouts = sum(1 for r in scout_results if r["rc"] == 0 and r["meta"].get("steps", 0) > 0)
        summary = {
            "endpoint": endpoint_v1,
            "model": model,
            "models_ready": [m.get("id") for m in (models_info.get("data") or [])],
            "rom": str(rom),
            "scouts_total": len(specs),
            "scouts_ok": ok_scouts,
            "total_decisions": total_decisions,
            "scouts_wall_s": scouts_wall,
            "decisions_per_sec": round(total_decisions / max(scouts_wall, 1e-6), 2),
            "scouts": scout_results,
            "judges_ok": sum(1 for r in judge_results if r["rc"] == 0),
            "judges_total": len(judge_results),
            "judges_wall_s": judge_wall,
            "judges": judge_results,
        }
        (out_root / "multiscout_summary.json").write_text(json.dumps(summary, indent=2) + "\n")
        return summary
    finally:
        if tunnel is not None:
            tunnel.terminate()
            try:
                tunnel.wait(timeout=5)
            except subprocess.TimeoutExpired:
                tunnel.kill()


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--rom", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--scout", action="append", default=[],
                    help="Scout spec `name[:sram[:mode[:objective]]]` (repeatable)")
    ap.add_argument("--host", default="mm")
    ap.add_argument("--remote-port", type=int, default=8086)
    ap.add_argument("--local-port", type=int, default=8086)
    ap.add_argument("--no-tunnel", action="store_true", help="Use already-open local port without SSH tunnel")
    ap.add_argument("--model", default="qwen3-vl-8b-instruct")
    ap.add_argument("--owner", default="mm-vlm-multiscout")
    ap.add_argument("--decisions", type=int, default=12)
    ap.add_argument("--timeout", type=int, default=120)
    ap.add_argument("--model-timeout", type=int, default=30)
    ap.add_argument("--max-workers", type=int, default=8)
    ap.add_argument("--tripwires", action="store_true")
    ap.add_argument("--judge", action="store_true", help="Also run parallel vision campaign_judge reviews")
    ap.add_argument("--judge-from", type=int, default=1)
    ap.add_argument("--judge-through", type=int, default=4)
    args = ap.parse_args(argv)

    specs = [parse_scout_spec(s) for s in args.scout] if args.scout else [ScoutSpec(name="intro")]
    summary = run_multiscout(
        specs,
        rom=args.rom.expanduser().resolve(),
        out_root=args.out.expanduser().resolve(),
        host=args.host,
        remote_port=args.remote_port,
        local_port=args.local_port,
        no_tunnel=args.no_tunnel,
        model=args.model,
        owner=args.owner,
        decisions=args.decisions,
        timeout=args.timeout,
        model_timeout=args.model_timeout,
        max_workers=args.max_workers,
        tripwires=args.tripwires,
        judge=args.judge,
        judge_from=args.judge_from,
        judge_through=args.judge_through,
    )
    print(
        f"mm_vlm_multiscout: {summary['scouts_ok']}/{summary['scouts_total']} scouts ok | "
        f"{summary['total_decisions']} decisions in {summary['scouts_wall_s']}s "
        f"({summary['decisions_per_sec']} dec/s)"
        + (f" | judge {summary['judges_ok']}/{summary['judges_total']} in {summary['judges_wall_s']}s"
           if summary["judges_total"] else "")
    )
    return 0 if summary["scouts_ok"] == summary["scouts_total"] else 1


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Beta 1 launch promo & combat capture CLI.

Offline commands (never touch Mesen or /tmp/oos-heavy.lock/):
  python3 -m Scripts.Promo.run_beta1_promo --list
  python3 -m Scripts.Promo.run_beta1_promo --check
  python3 -m Scripts.Promo.run_beta1_promo --plan all

Live capture command (run ONLY after v0.9.0-b68 is stamped, with an isolated ROM):
  python3 -m Scripts.Promo.run_beta1_promo --execute --rom <path.sfc> --out-dir <dir> --recipe all
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from Scripts.Promo.beta1_recipes import (  # noqa: E402
    BETA1_RECIPES,
    HELD_RECIPES,
    PROMO_AUDIT_NOTES,
    get_recipe,
    run_recipe,
)
from Scripts.Promo.engine import (  # noqa: E402
    NativeSessionRunner,
    PromoExecutionError,
    PromoGuardrailError,
)


def _select_recipes(target: str) -> list[str]:
    if target == "all":
        return list(BETA1_RECIPES.keys())
    get_recipe(target)  # raises PromoExecutionError cleanly for unknown / held recipes
    return [target]


def cmd_list() -> int:
    payload = {
        "beta1_launch_recipes": [
            {"name": r.name, "area": f"0x{r.area:02X}", "title": r.title, "status": r.status}
            for r in BETA1_RECIPES.values()
        ],
        "held_for_beta2": [
            {"name": r.name, "title": r.title, "status": r.status, "hold_reason": r.hold_reason}
            for r in HELD_RECIPES.values()
        ],
    }
    print(json.dumps(payload, indent=2))
    return 0


def cmd_check() -> int:
    """Validate recipe specs, audit notes, and Beta 2 hold guardrails offline."""
    errors: list[str] = []
    if len(BETA1_RECIPES) < 4:
        errors.append("Expected 4 Beta 1 launch recipes")
    for name, recipe in BETA1_RECIPES.items():
        if recipe.status != "beta1":
            errors.append(f"{name}: expected status='beta1', got {recipe.status!r}")
        if recipe.setup is None or recipe.runner is None:
            errors.append(f"{name}: missing setup or runner callable")
        if not recipe.invariants:
            errors.append(f"{name}: missing invariants")
    if "deku_flight" not in HELD_RECIPES or HELD_RECIPES["deku_flight"].status != "held_for_beta2":
        errors.append("deku_flight must be explicitly held in HELD_RECIPES for Beta 2")
    if not PROMO_AUDIT_NOTES:
        errors.append("Missing PROMO_AUDIT_NOTES")
    if errors:
        print(json.dumps({"ok": False, "errors": errors}, indent=2), file=sys.stderr)
        return 1
    print(
        json.dumps(
            {
                "ok": True,
                "beta1_recipes": list(BETA1_RECIPES.keys()),
                "held_for_beta2": list(HELD_RECIPES.keys()),
                "audit_entries": len(PROMO_AUDIT_NOTES),
                "heavy_lock_touched": False,
            },
            indent=2,
        )
    )
    return 0


def cmd_plan(target: str) -> int:
    names = _select_recipes(target)
    plan = {
        "recipes": [
            {
                "name": BETA1_RECIPES[n].name,
                "title": BETA1_RECIPES[n].title,
                "area": f"0x{BETA1_RECIPES[n].area:02X}",
                "summary": BETA1_RECIPES[n].summary,
                "invariants": list(BETA1_RECIPES[n].invariants),
            }
            for n in names
        ],
        "held_for_beta2": {k: v.hold_reason for k, v in HELD_RECIPES.items()},
        "audit_notes": PROMO_AUDIT_NOTES,
    }
    print(json.dumps(plan, indent=2))
    return 0


def cmd_execute(args: argparse.Namespace) -> int:
    if not args.rom:
        raise PromoExecutionError("--execute requires --rom <path.sfc>")
    if not args.out_dir:
        raise PromoExecutionError("--execute requires --out-dir <dir>")
    names = _select_recipes(args.recipe)
    runner = NativeSessionRunner(args.rom, args.out_dir, srm_source=args.srm)

    def _run(driver, out_dir: Path) -> list[dict]:
        results = []
        for name in names:
            clip_dir = out_dir / name
            results.append(run_recipe(name, driver, out_dir=clip_dir))
        manifest = out_dir / "beta1_promo_results.json"
        manifest.write_text(json.dumps({"results": results}, indent=2) + "\n")
        return results

    results = runner.run(_run, owner=args.owner)
    print(json.dumps({"executed": [r["name"] for r in results], "out_dir": str(args.out_dir)}, indent=2))
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--list", action="store_true", help="List Beta 1 recipes and Beta 2 holds")
    mode.add_argument("--check", action="store_true", help="Validate recipes & invariants offline")
    mode.add_argument("--plan", metavar="RECIPE|all", help="Print capture choreography JSON offline")
    mode.add_argument("--execute", action="store_true", help="Execute live headless capture (post-b68)")
    ap.add_argument("--recipe", default="all", help="Recipe name or 'all' (for --execute)")
    ap.add_argument("--rom", type=Path, help="Input ROM path (copied into isolated run_dir)")
    ap.add_argument("--srm", type=Path, help="Optional battery SRM seed path")
    ap.add_argument("--out-dir", type=Path, help="Output directory for clips and session artifacts")
    ap.add_argument("--owner", default="promo-director", help="Heavy-lock owner label")
    args = ap.parse_args(argv)

    try:
        if args.list:
            return cmd_list()
        if args.check:
            return cmd_check()
        if args.plan is not None:
            return cmd_plan(args.plan)
        if args.execute:
            return cmd_execute(args)
    except (PromoExecutionError, PromoGuardrailError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    return 2


if __name__ == "__main__":
    sys.exit(main())

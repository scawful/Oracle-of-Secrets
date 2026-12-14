#!/usr/bin/env python3
"""Report which room/map recipes are already written into a ROM.

Lists every ``stage_*.py`` / ``apply_*.py`` recipe in this folder and gives one
status per recipe for the ROM passed as ``--rom``:

  applied   the recipe ran and produced a byte-identical ROM
  pending   the recipe ran, changed bytes, and a second run on its own output
            changed nothing (so the change is real and the recipe is idempotent)
  conflict  the recipe refused the ROM (its own precondition check failed) and
            the recipe is known to recognise its already-applied state
  unknown   anything else; the detail column says why. Never a guess.

The ROM passed as ``--rom`` is only read. Each recipe runs on its own private
copy in a scratch folder (default under /tmp) that is deleted afterwards.
The recipes' dry-run modes are not used as evidence: most of them do not report
the resulting bytes, so each recipe is staged into the scratch folder instead
and its output is compared byte-for-byte with the input.

Usage:
  python3 Scripts/Proposals/recipe_status.py --rom PATH [--json] [--only NAME ...]
"""
from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

ROOT = Path(__file__).resolve().parents[2]
RECIPE_DIR = Path(__file__).resolve().parent
RECIPE_GLOBS = ("stage_*.py", "apply_*.py")
MANIFEST_GEN = ROOT / "Scripts" / "Generate" / "generate_hack_manifest.py"
COLLISION_REGISTRY = ROOT / "Data" / "dungeons" / "custom_collision.json"
STATUSES = ("applied", "pending", "conflict", "unknown")


@dataclass(frozen=True)
class Probe:
    """How to run one recipe so that it leaves its result ROM in the scratch folder.

    Placeholders in ``args`` and ``output``:
      {rom}      private copy of the ROM under test (named input.sfc)
      {stage}    empty scratch folder for the recipe's outputs
      {out}      {stage}/out.sfc
      {manifest} generated hack manifest      (needs "manifest")
      {registry} private copy of custom_collision.json (needs "registry")
      {z3ed}     z3ed binary                  (needs "z3ed")
    """

    args: tuple[str, ...] = ()
    output: str = "{out}"
    needs: tuple[str, ...] = ()
    # False: the recipe cannot recognise its own output, so a refusal means
    # "already applied or conflict" and is reported as unknown.
    applied_check: bool = True
    # True: exit 0 without an output file means the recipe found nothing to do.
    silent_when_clean: bool = False
    # Extra exception types this recipe raises for a failed ROM precondition
    # (on top of _PRECONDITION_EXCEPTIONS). Tool failures still win.
    refusal_exceptions: tuple[str, ...] = ()
    # Non-empty: do not run the recipe; report "unknown" with this reason.
    unknown_reason: str = ""


_STAGE = ("--rom", "{rom}", "--stage-dir", "{stage}")
_STAGE_NAMED = _STAGE + ("--output-name", "out.sfc")
_IN_OUT = ("--in-rom", "{rom}", "--out-rom", "{out}")
_MANIFEST = _STAGE + ("--manifest", "{manifest}", "--z3ed", "{z3ed}")

PROBES: dict[str, Probe] = {
    "apply_b68_1_study_rom_fixes": Probe(("--input", "{rom}", "--output", "{out}")),
    "apply_beta1_intro_doors_polish_20261121": Probe(
        _STAGE + ("--z3ed", "{z3ed}"), output="{stage}/rom", needs=("z3ed",)
    ),
    "apply_consumable_islands": Probe(("--rom", "{rom}", "--apply"), output="{rom}"),
    "apply_d4_d5_polish": Probe(
        ("--source", "{rom}", "--work-dir", "{stage}"), output="{stage}/polished.sfc"
    ),
    "apply_d8_fractured_spire": Probe(
        _IN_OUT + ("--mode", "apply"),
        applied_check=False,
        refusal_exceptions=("PlanError", "RuntimeError"),
    ),
    "apply_glacia_estate_house_polish_20261121": Probe(_STAGE, output="{stage}/input.sfc"),
    "apply_graveyard_k1_kalyxo_20261121": Probe(
        ("--rom", "{rom}"),
        output="{rom}",
        applied_check=False,
        refusal_exceptions=("RuntimeError",),
    ),
    "apply_lane_a_goron_biome_20261121": Probe(_STAGE, output="{stage}/staged_lane_a_biome.sfc"),
    "apply_lane_b_deku_swamp_20261121": Probe(
        ("--source", "{rom}", "--work-dir", "{stage}", "--mode", "apply"),
        output="{stage}/rom",
        applied_check=False,
        refusal_exceptions=("RuntimeError",),
    ),
    "apply_lane_c_wisdom_coast_20261121": Probe(
        _STAGE, output="{stage}/staged_lane_c_wisdom_coast.sfc"
    ),
    "apply_lyra_sea_quick_cleanup_20261121": Probe(_STAGE, output="{stage}/input.sfc"),
    "apply_post_b1_missing_items": Probe(_STAGE_NAMED),
    "apply_slingshot_bow_chests": Probe(_STAGE_NAMED),
    "apply_snowpeak_glacier": Probe(
        ("--source", "{rom}", "--work-dir", "{stage}"),
        output="{stage}/snowpeak-glacier-proposal.sfc",
        needs=("z3ed",),
        applied_check=False,
    ),
    "apply_special_ow_beta_fixes": Probe(
        ("--rom", "{rom}", "--apply"),
        output="{rom}",
        needs=("z3ed",),
        refusal_exceptions=("RuntimeError",),
    ),
    "stage_abyss_indoor_enemies_20261122": Probe(
        ("--rom", "{rom}", "--write", "--output", "{out}"),
        applied_check=False,
        refusal_exceptions=("RuntimeError",),
    ),
    "stage_abyss_layer1_rosters_20261122": Probe(
        ("--rom", "{rom}", "--write", "--z3ed", "{z3ed}"), output="{rom}", needs=("z3ed",)
    ),
    "stage_audit_p1_sprite_placements": Probe(_STAGE_NAMED),
    "stage_d8_aether_spire_complete": Probe(
        ("--rom", "{rom}", "--mode", "apply", "--z3ed", "{z3ed}"),
        output="{rom}",
        needs=("z3ed",),
        applied_check=False,
        refusal_exceptions=("RuntimeError",),
    ),
    "stage_deku_hover_spots_20261122": Probe(
        ("--rom", "{rom}", "--out", "{out}", "--mode", "live", "--apply", "--z3ed", "{z3ed}"),
        needs=("z3ed",),
        refusal_exceptions=("RuntimeError",),
    ),
    "stage_expanded_rooms_and_ent85": Probe(("--rom", "{rom}", "--output", "{out}", "--apply")),
    "stage_gfx_sheet_reclaim": Probe(("--rom", "{rom}", "--output", "{out}", "--apply")),
    "stage_glacia_ice_chutes": Probe(
        _MANIFEST, output="{stage}/glacia-ice-chutes.sfc", needs=("manifest", "z3ed")
    ),
    "stage_goron_crenel_overworld_20261122": Probe(
        _STAGE + ("--allow-any-rom", "--no-verify"),
        output="{stage}/staged_goron_crenel_v1.sfc",
        needs=("z3ed",),
        applied_check=False,
        refusal_exceptions=("RuntimeError",),
    ),
    "stage_goron_npcs_20261122": Probe(
        ("--rom", "{rom}", "--out-rom", "{out}", "--z3ed", "{z3ed}"),
        needs=("z3ed",),
        applied_check=False,
        refusal_exceptions=("RuntimeError",),
    ),
    "stage_intro_docks_fixes": Probe(_STAGE_NAMED),
    "stage_korok_cove_and_zora_watershed": Probe(
        ("--rom", "{rom}", "--mode", "apply", "--z3ed", "{z3ed}"),
        output="{rom}",
        needs=("z3ed",),
        applied_check=False,
        refusal_exceptions=("RuntimeError",),
    ),
    "stage_ow51_ordinary_crossing": Probe(_STAGE_NAMED, needs=("z3ed",), applied_check=False),
    "stage_post_b1_night_vram_and_pits": Probe(_STAGE_NAMED),
    "stage_ranch_npcs": Probe(
        ("--source-rom", "{rom}", "--stage-dir", "{stage}", "--apply", "--z3ed", "{z3ed}"),
        output="{stage}/staged_ranch_npcs.sfc",
        needs=("z3ed",),
        applied_check=False,
        refusal_exceptions=("RuntimeError",),
    ),
    "stage_ship_c3_somaria_deck": Probe(
        _MANIFEST, output="{stage}/ship-c3-somaria-deck.sfc", needs=("manifest", "z3ed")
    ),
    "stage_ship_c4_stepped_hold": Probe(
        _MANIFEST, output="{stage}/ship-c4-stepped-hold.sfc", needs=("manifest", "z3ed")
    ),
    "stage_shrine_of_power_20261122": Probe(
        _STAGE + ("--z3ed", "{z3ed}"),
        output="{stage}/staged_shrine_of_power.sfc",
        needs=("z3ed",),
        applied_check=False,
        refusal_exceptions=("RuntimeError",),
    ),
    "stage_shrine_origins": Probe(
        _STAGE, output="{stage}/shrine-origins-two-room.sfc", applied_check=False
    ),
    "stage_sky_islands_overworld": Probe(_IN_OUT + ("--mode", "apply"), applied_check=False),
    "stage_sky_npc_placements": Probe(
        _IN_OUT + ("--mode", "apply"), applied_check=False, refusal_exceptions=("RuntimeError",)
    ),
    "stage_wind_tribe_temple_room": Probe(
        ("--rom", "{rom}", "--mode", "apply", "--z3ed", "{z3ed}"),
        output="{rom}",
        needs=("z3ed",),
        applied_check=False,
        refusal_exceptions=("RuntimeError",),
    ),
}

_FROZEN_STAGER_REASON = "probe would execute a frozen stager"
_FROZEN = Probe(unknown_reason=_FROZEN_STAGER_REASON)
FROZEN_STAGER_PROBES: tuple[str, ...] = (
    "stage_courage_jungle_island_20261122",
    "stage_d1_grotto_hero_rooms_20261127",
    "stage_d2_door_surrounds_20261130",
    "stage_d2_rescue_princess_20261130",
    "stage_d3_prison_rooms",
    "stage_d5_fire_rod_proto",
    "stage_d7_dragon_ship_polish_20261124",
    "stage_d8_fractured_spire_polish",
    "stage_dng01_p0_softlocks",
    "stage_dungeon_overhaul_20261123",
    "stage_eon_jabu_quest",
    "stage_glacia_audit_fixes_20261123",
    "stage_glacia_citadel_exterior",
    "stage_glacia_wave5_proposals",
    "stage_intro_boat_boomerang",
    "stage_jabu_ooa_and_pearl_cave",
    "stage_lost_woods_squirrel_20261124",
    "stage_lw_twinrova_encounters",
    "stage_lyra_sea_currents_and_islands",
    "stage_manhandla_arena",
    "stage_ow01_fixes",
    "stage_sky_cloud_purge",
    "stage_sky_islands_synthesis_20261124",
    "stage_upcoming_dungeons_20261123",
    "stage_w2_oosg_consolidation",
)
PROBES.update(dict.fromkeys(FROZEN_STAGER_PROBES, _FROZEN))
PROBES["stage_glacia_oldman_volcanic"] = Probe(
    unknown_reason=(
        "no single default recipe: --portal-option defaults to audit-only 'none' "
        "and requires choosing among pad03, dw42_seam, or dw4b_canyon"
    ),
)


@dataclass
class Context:
    """Shared inputs for one check run. ``None`` means the input is unavailable."""

    work_root: Path
    timeout: float = 300.0
    z3ed: str | None = None
    manifest: Path | None = None
    registry: Path | None = None
    missing: dict[str, str] | None = None  # need -> why it is unavailable


@dataclass
class Run:
    kind: str  # "ok" | "refused" | "broken"
    data: bytes | None = None
    reason: str = ""
    returncode: int | None = None


# Exceptions the recipes raise for a failed precondition. Any other uncaught
# exception is a crash, not a statement about the ROM.
_PRECONDITION_EXCEPTIONS = frozenset({"ValueError", "AssertionError", "StagingInvariantError"})
# Recipe exit codes for "the path you gave me is protected"; a scratch-path
# problem, not a statement about the ROM.
_PATH_REFUSAL_RC = 3
# A failing tool or missing file. This always wins over a refusal: the recipe
# did not get far enough to say anything about the ROM.
_ENVIRONMENT_ERROR = re.compile(
    r"\[Errno \d+\]|No such file or directory|command not found|Permission denied"
    r"|returned non-zero exit status|ModuleNotFoundError|ImportError|PermissionError"
    r"|FileNotFoundError|z3ed binary not found|z3ed [\w-]+ failed"
    r"|Use --help for usage information",
)
_TRACEBACK = "Traceback (most recent call last):"
_Z3ED_USAGE_HINT = "Use --help"


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def count_changed(before: bytes, after: bytes) -> tuple[int, int | None]:
    """Return (number of differing bytes, first differing PC offset or None)."""
    if before == after:
        return 0, None
    shared = min(len(before), len(after))
    count = abs(len(before) - len(after))
    first: int | None = None if count == 0 else shared
    step = 1 << 16
    for start in range(0, shared, step):
        a = before[start : start + step]
        b = after[start : start + step]
        if a == b:
            continue
        for offset, (x, y) in enumerate(zip(a, b)):
            if x != y:
                count += 1
                if first is None or start + offset < first:
                    first = start + offset
    return count, first


def _last_line(*streams: str) -> str:
    """Last informative line of the first non-empty stream."""
    for text in streams:
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        lines = [line for line in lines if not line.startswith(_Z3ED_USAGE_HINT)] or lines
        if lines:
            return lines[-1][:240]
    return ""


def _exception_text(stderr: str) -> str:
    """The uncaught exception ("Type: message", maybe several lines), or ""."""
    _, found, tail = stderr.rpartition(_TRACEBACK)
    if not found:
        return ""
    lines = tail.splitlines()
    for index, line in enumerate(lines):
        if line.strip() and not line[0].isspace():
            return "\n".join(lines[index:]).strip()
    return ""


def classify_failure(returncode: int, stdout: str, stderr: str,
                     refusal_exceptions: Sequence[str] = ()) -> Run:
    """Sort a non-zero recipe exit into "refused" (precondition) or "broken"."""
    exception = _exception_text(stderr)
    if exception:
        message = exception.splitlines()[0].strip()[:240]
        evidence = exception
    else:
        message = _last_line(stderr, stdout) or f"exit {returncode} with no message"
        evidence = f"{stderr}\n{stdout}"
    if returncode == 2 and "usage:" in stderr:
        return Run("broken", reason=f"recipe rejected the arguments: {message}", returncode=returncode)
    if returncode == _PATH_REFUSAL_RC:
        return Run("broken", reason=f"recipe refused the scratch path: {message}", returncode=returncode)
    if _ENVIRONMENT_ERROR.search(evidence):
        return Run("broken", reason=f"tool or file error: {message}", returncode=returncode)
    if exception:
        exc_type = message.split(":", 1)[0].strip().rsplit(".", 1)[-1]
        if exc_type not in _PRECONDITION_EXCEPTIONS and exc_type not in refusal_exceptions:
            return Run("broken", reason=f"recipe crashed: {message}", returncode=returncode)
    return Run("refused", reason=message, returncode=returncode)


def run_once(script: Path, probe: Probe, rom_bytes: bytes, workdir: Path, ctx: Context) -> Run:
    """Run the recipe on a private copy of ``rom_bytes`` inside ``workdir``."""
    if probe.unknown_reason:
        return Run("broken", reason=probe.unknown_reason)
    stage = workdir / "stage"
    stage.mkdir(parents=True)
    rom = workdir / "input.sfc"
    rom.write_bytes(rom_bytes)
    values = {"rom": str(rom), "stage": str(stage), "out": str(stage / "out.sfc")}
    for need in probe.needs:
        if ctx.missing and need in ctx.missing:
            return Run("broken", reason=ctx.missing[need])
        if need == "registry":
            registry = workdir / "custom_collision.json"
            shutil.copyfile(ctx.registry, registry)
            values["registry"] = str(registry)
        else:
            values[need] = str(getattr(ctx, need))
    argv = [sys.executable, str(script)] + [arg.format(**values) for arg in probe.args]
    env = dict(os.environ)
    if ctx.z3ed:
        env["PATH"] = f"{Path(ctx.z3ed).parent}{os.pathsep}{env.get('PATH', '')}"
    try:
        proc = subprocess.run(
            argv, cwd=ROOT, env=env, capture_output=True, text=True, timeout=ctx.timeout
        )
    except subprocess.TimeoutExpired:
        return Run("broken", reason=f"recipe did not finish in {ctx.timeout:.0f}s")
    if proc.returncode != 0:
        return classify_failure(proc.returncode, proc.stdout, proc.stderr, probe.refusal_exceptions)
    output = Path(probe.output.format(**values))
    if not output.is_file():
        if probe.silent_when_clean:
            return Run("ok", data=rom_bytes, returncode=0)
        return Run("broken", reason=f"recipe exited 0 but wrote no ROM at {output.name}", returncode=0)
    return Run("ok", data=output.read_bytes(), returncode=0)


def check_recipe(script: Path, probe: Probe | None, rom_bytes: bytes, ctx: Context | None) -> dict:
    """Return the status row for one recipe against ``rom_bytes``."""
    name = script.stem
    row: dict = {
        "recipe": name,
        "status": "unknown",
        "changed_bytes": None,
        "first_changed_pc": None,
        "output_sha256": None,
        "detail": "",
    }
    started = time.monotonic()

    def done(status: str, detail: str = "") -> dict:
        row["status"] = status
        row["detail"] = detail
        row["seconds"] = round(time.monotonic() - started, 1)
        return row

    if probe is None:
        return done("unknown", "no entry in PROBES in Scripts/Proposals/recipe_status.py")
    if probe.unknown_reason:
        return done("unknown", probe.unknown_reason)
    if ctx is None:
        raise ValueError("executable probe requires a context")
    workdir = Path(tempfile.mkdtemp(prefix=f"{name[:24]}-", dir=ctx.work_root))
    first = run_once(script, probe, rom_bytes, workdir / "first", ctx)
    if first.kind == "broken":
        return done("unknown", first.reason)
    if first.kind == "refused":
        if probe.applied_check:
            return done("conflict", first.reason)
        return done(
            "unknown",
            "recipe has no already-applied check, so this refusal means either "
            f"applied or conflict: {first.reason}",
        )
    changed, first_pc = count_changed(rom_bytes, first.data)
    row["changed_bytes"] = changed
    row["first_changed_pc"] = None if first_pc is None else f"0x{first_pc:06X}"
    row["output_sha256"] = sha256(first.data)
    if changed == 0:
        return done("applied")
    # The recipe changed bytes. That only means "pending" if the recipe settles:
    # a recipe that keeps rewriting its own output looks pending on every ROM.
    second = run_once(script, probe, first.data, workdir / "second", ctx)
    if second.kind == "broken":
        return done("unknown", f"changes {changed} bytes, but the settle run failed: {second.reason}")
    if second.kind == "refused":
        return done("pending", f"recipe refuses its own output (no already-applied check): {second.reason}")
    again, _ = count_changed(first.data, second.data)
    if again:
        return done(
            "unknown",
            f"not idempotent: changes {changed} bytes, then {again} more on its own output, "
            "so applied and pending look the same",
        )
    return done("pending")


def discover_recipes(recipe_dir: Path = RECIPE_DIR) -> list[Path]:
    found: set[Path] = set()
    for pattern in RECIPE_GLOBS:
        found.update(recipe_dir.glob(pattern))
    return sorted(found)


def generate_manifest(rom: Path, dest: Path) -> str | None:
    """Write the hack manifest for ``rom``; return an error string on failure."""
    proc = subprocess.run(
        [
            sys.executable, str(MANIFEST_GEN), "--root", str(ROOT),
            "--dev-rom", str(rom), "--rom", str(rom),
            "--hook-source", "python-scan", "--experimental-page-tile16", "-o", str(dest),
        ],
        cwd=ROOT, capture_output=True, text=True,
    )  # fmt: skip
    if proc.returncode != 0 or not dest.is_file():
        return f"hack manifest generation failed: {_last_line(proc.stderr, proc.stdout)}"
    return None


def build_context(rom_bytes: bytes, work_root: Path, needs: set[str], z3ed: str | None,
                  manifest: Path | None, timeout: float) -> Context:
    ctx = Context(work_root=work_root, timeout=timeout, missing={})
    ctx.z3ed = z3ed or shutil.which("z3ed")
    if "z3ed" in needs and not ctx.z3ed:
        ctx.missing["z3ed"] = "z3ed not found (pass --z3ed)"
    if "registry" in needs:
        if COLLISION_REGISTRY.is_file():
            ctx.registry = COLLISION_REGISTRY
        else:
            ctx.missing["registry"] = f"missing {COLLISION_REGISTRY.relative_to(ROOT)}"
    if "manifest" in needs:
        if manifest is not None:
            if manifest.is_file():
                ctx.manifest = manifest
            else:
                ctx.missing["manifest"] = f"--manifest {manifest} does not exist"
        else:
            manifest_rom = work_root / "manifest-input.sfc"
            manifest_rom.write_bytes(rom_bytes)
            dest = work_root / "hack_manifest.json"
            error = generate_manifest(manifest_rom, dest)
            if error:
                ctx.missing["manifest"] = error
            else:
                ctx.manifest = dest
    return ctx


def run_check(rom: Path, *, only: Sequence[str] = (), z3ed: str | None = None,
              manifest: Path | None = None, work_root: Path | None = None,
              jobs: int = 4, timeout: float = 300.0, keep_work: bool = False,
              recipes: Sequence[Path] | None = None,
              probes: dict[str, Probe] | None = None) -> dict:
    """Check every recipe against ``rom`` and return the JSON-ready report."""
    probes = PROBES if probes is None else probes
    scripts = list(discover_recipes() if recipes is None else recipes)
    known = {script.stem for script in scripts}
    unmatched = sorted(set(only) - known)
    if unmatched:
        raise ValueError(f"no such recipe: {', '.join(unmatched)}")
    if only:
        scripts = [script for script in scripts if script.stem in set(only)]
    rom_bytes = rom.read_bytes()
    rom_sha = sha256(rom_bytes)
    runnable = [
        probe
        for script in scripts
        for probe in (probes.get(script.stem),)
        if probe is not None and not probe.unknown_reason
    ]
    base = None
    ctx = None
    try:
        if runnable:
            needs = {need for probe in runnable for need in probe.needs}
            base = Path(tempfile.mkdtemp(prefix="oos-recipe-status-", dir=work_root or "/tmp")).resolve()
            ctx = build_context(rom_bytes, base, needs, z3ed, manifest, timeout)
        with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, jobs)) as pool:
            rows = list(
                pool.map(lambda s: check_recipe(s, probes.get(s.stem), rom_bytes, ctx), scripts)
            )
    finally:
        if base is not None and not keep_work:
            shutil.rmtree(base, ignore_errors=True)
    if sha256(rom.read_bytes()) != rom_sha:
        raise RuntimeError(f"{rom} changed while the check ran; rerun on a private copy")
    return {
        "rom": str(rom),
        "rom_sha256": rom_sha,
        "rom_bytes": len(rom_bytes),
        "work_dir": str(base) if keep_work and base is not None else None,
        "summary": {status: sum(row["status"] == status for row in rows) for status in STATUSES},
        "stale_probes": sorted(set(probes) - known) if recipes is None else [],
        "recipes": rows,
    }


def format_table(report: dict) -> str:
    rows = report["recipes"]
    width = max([len("recipe")] + [len(row["recipe"]) for row in rows])
    lines = [
        f"ROM     {report['rom']}",
        f"sha256  {report['rom_sha256']}",
        "",
        f"{'recipe':<{width}}  {'status':<8}  {'bytes':>6}  detail",
        f"{'-' * width}  {'-' * 8}  {'-' * 6}  {'-' * 6}",
    ]
    for row in rows:
        changed = "" if row["changed_bytes"] is None else str(row["changed_bytes"])
        lines.append(f"{row['recipe']:<{width}}  {row['status']:<8}  {changed:>6}  {row['detail']}".rstrip())
    summary = report["summary"]
    lines += ["", "  ".join(f"{status}={summary[status]}" for status in STATUSES)]
    if report["stale_probes"]:
        lines.append(f"PROBES entries with no recipe file: {', '.join(report['stale_probes'])}")
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--rom", required=True, type=Path, help="ROM to check (only read)")
    parser.add_argument("--only", nargs="+", default=(), metavar="NAME", help="recipe names without .py")
    parser.add_argument("--json", action="store_true", help="print the report as JSON")
    parser.add_argument("--z3ed", default=None, help="z3ed binary (default: z3ed on PATH)")
    parser.add_argument("--manifest", type=Path, default=None, help="hack manifest (default: generated for --rom)")
    parser.add_argument("--work-root", type=Path, default=None, help="parent of the scratch folder (default /tmp)")
    parser.add_argument("--keep-work", action="store_true", help="keep the scratch folder and print its path")
    parser.add_argument("--jobs", type=int, default=4, help="recipes checked in parallel (default 4)")
    parser.add_argument("--timeout", type=float, default=300.0, help="seconds per recipe run (default 300)")
    args = parser.parse_args(argv)
    if not args.rom.is_file():
        parser.error(f"ROM not found: {args.rom}")
    try:
        report = run_check(
            args.rom, only=args.only, z3ed=args.z3ed, manifest=args.manifest,
            work_root=args.work_root, jobs=args.jobs, timeout=args.timeout, keep_work=args.keep_work,
        )  # fmt: skip
    except ValueError as exc:
        parser.error(str(exc))
    except RuntimeError as exc:
        print(f"recipe_status: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(report, indent=2) if args.json else format_table(report))
    if report["work_dir"] is not None and not args.json:
        print(f"scratch folder kept: {report['work_dir']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

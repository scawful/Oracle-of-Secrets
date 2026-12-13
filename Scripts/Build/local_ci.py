#!/usr/bin/env python3
"""Run GitHub workflow jobs from test-rom, manifest-tests, and sprite-pose-tests locally.

Mirrors each workflow job step in a registry; fails drift if YAML gains uncovered steps.
Uses a temp checkout copy so repo-owned paths (test.sfc, asar_output.txt, …) stay clean.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import ctypes
import errno
import json
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

REPO_ROOT = Path(__file__).resolve().parents[2]

MONITORED_WORKFLOWS = (
    "test-rom.yml",
    "manifest-tests.yml",
    "sprite-pose-tests.yml",
)

LocalMode = Literal["skip", "run_yaml", "run_local", "run_if_env"]


@dataclass(frozen=True)
class StepReg:
    workflow: str
    job: str
    step_name: str
    mode: LocalMode
    env_var: str | None = None
    local_run: str | None = None
    transforms: tuple[str, ...] = ()


STEP_REGISTRY: tuple[StepReg, ...] = (
    StepReg("test-rom.yml", "asm-check", "Checkout", "skip"),
    StepReg("test-rom.yml", "asm-check", "Build Asar", "skip"),
    StepReg(
        "test-rom.yml",
        "asm-check",
        "Check ASM Syntax",
        "run_yaml",
        transforms=("./asar/asar", '"$LOCAL_CI_ASAR"'),
    ),
    StepReg("test-rom.yml", "lua-check", "Checkout", "skip"),
    StepReg("test-rom.yml", "lua-check", "Build Lua compiler", "skip"),
    StepReg(
        "test-rom.yml",
        "lua-check",
        "Check Lua Syntax",
        "run_yaml",
        transforms=("luac5.4", '"$LOCAL_CI_LUAC"'),
    ),
    StepReg("test-rom.yml", "summary", "Check Results", "run_local", local_run=textwrap.dedent(
        """\
        set -e
        echo "## Test Results (local)"
        if [ "${LOCAL_CI_ASM_OK:-0}" != 1 ] || [ "${LOCAL_CI_LUA_OK:-0}" != 1 ]; then
          exit 1
        fi
        """
    )),
    StepReg("manifest-tests.yml", "test", "Checkout", "skip"),
    StepReg(
        "manifest-tests.yml",
        "test",
        "Check independent review of D4 progression expectations",
        "run_if_env",
        env_var="LOCAL_CI_PR_BASE_SHA",
        local_run='python3 Scripts/QA/progression_intent.py --check-change "$LOCAL_CI_PR_BASE_SHA"',
    ),
    StepReg("manifest-tests.yml", "test", "Set up Python", "skip"),
    StepReg("manifest-tests.yml", "test", "Install map preview test dependency", "run_local", local_run='python3.11 -c "import PIL" 2>/dev/null || { echo "local_ci: Pillow missing for python3.11; installs need scawful OK (AGENTS.md), so install it yourself" >&2; exit 1; }'),
    StepReg(
        "manifest-tests.yml",
        "test",
        "No new Python ROM/map/room writers (shrink-only allowlist)",
        "run_yaml",
    ),
    StepReg("manifest-tests.yml", "test", "Run manifest and source contract tests", "run_yaml"),
    StepReg(
        "manifest-tests.yml",
        "test",
        "Run build pipeline tests (mocked assembler and sockets)",
        "run_yaml",
    ),
    StepReg("manifest-tests.yml", "test", "Run validation tool tests", "run_yaml"),
    StepReg(
        "manifest-tests.yml",
        "test",
        "Run review-board publication and evidence tests",
        "run_yaml",
    ),
    StepReg("manifest-tests.yml", "test", "Run gfx review flag-server tests", "run_yaml"),
    StepReg(
        "manifest-tests.yml",
        "test",
        "Run offline fixture control tests (no emulator)",
        "run_yaml",
    ),
    StepReg("sprite-pose-tests.yml", "test", "Checkout", "skip"),
    StepReg("sprite-pose-tests.yml", "test", "Set up Node", "skip"),
    StepReg("sprite-pose-tests.yml", "test", "Run sprite pose tests", "run_yaml"),
    StepReg("sprite-pose-tests.yml", "python", "Checkout", "skip"),
    StepReg("sprite-pose-tests.yml", "python", "Set up Python", "skip"),
    StepReg("sprite-pose-tests.yml", "python", "Install Pillow", "run_local", local_run='python3.11 -c "import PIL" 2>/dev/null || { echo "local_ci: Pillow missing for python3.11; installs need scawful OK (AGENTS.md), so install it yourself" >&2; exit 1; }'),
    StepReg(
        "sprite-pose-tests.yml",
        "python",
        "Run normalize, tile type and tile placement tests",
        "run_yaml",
    ),
)


def _registry_index() -> dict[tuple[str, str, str], StepReg]:
    idx: dict[tuple[str, str, str], StepReg] = {}
    for reg in STEP_REGISTRY:
        key = (reg.workflow, reg.job, reg.step_name)
        if key in idx:
            raise RuntimeError(f"duplicate registry entry: {key}")
        idx[key] = reg
    return idx


def _yaml_python() -> list[str]:
    candidates = [sys.executable]
    for name in ("python3.11", "python3.12", "python3"):
        if name not in candidates and shutil.which(name):
            candidates.append(name)
    return candidates


def load_workflow_yaml(path: Path) -> dict[str, Any]:
    snippet = textwrap.dedent(
        """\
        import json, sys
        from pathlib import Path
        import yaml
        data = yaml.safe_load(Path(sys.argv[1]).read_text())
        json.dump(data, sys.stdout)
        """
    )
    last_err = ""
    for exe in _yaml_python():
        try:
            probe = subprocess.run(
                [exe, "-c", "import yaml"],
                capture_output=True,
                text=True,
            )
            if probe.returncode != 0:
                last_err = probe.stderr.strip() or "no PyYAML"
                continue
            proc = subprocess.run(
                [exe, "-c", snippet, str(path)],
                capture_output=True,
                text=True,
                timeout=60,
            )
            if proc.returncode != 0:
                last_err = proc.stderr.strip()
                continue
            return json.loads(proc.stdout)
        except (subprocess.TimeoutExpired, json.JSONDecodeError) as exc:
            last_err = str(exc)
    raise RuntimeError(
        "Cannot parse workflow YAML (need PyYAML on python3.11+). "
        f"Tried: {_yaml_python()}. Last error: {last_err}"
    )


def workflow_steps(data: dict[str, Any]) -> list[tuple[str, str, dict[str, Any]]]:
    jobs = data.get("jobs") or {}
    out: list[tuple[str, str, dict[str, Any]]] = []
    for job_id, job in jobs.items():
        if not isinstance(job, dict):
            continue
        for step in job.get("steps") or []:
            if isinstance(step, dict):
                name = step.get("name") or ""
                out.append((job_id, name, step))
    return out


def check_registry_drift(repo_root: Path) -> list[str]:
    errors: list[str] = []
    reg = _registry_index()
    seen: set[tuple[str, str, str]] = set()
    for wf in MONITORED_WORKFLOWS:
        path = repo_root / ".github" / "workflows" / wf
        if not path.is_file():
            errors.append(f"missing workflow file: {path}")
            continue
        data = load_workflow_yaml(path)
        for job_id, step_name, _step in workflow_steps(data):
            key = (wf, job_id, step_name)
            seen.add(key)
            if key not in reg:
                errors.append(f"uncovered step: {wf} job={job_id} step={step_name!r}")
    for key in reg:
        if key not in seen:
            wf, job, name = key
            errors.append(f"stale registry entry (not in YAML): {wf} job={job} step={name!r}")
    return errors


def get_step_run_script(
    repo_root: Path,
    workflow: str,
    job: str,
    step_name: str,
    reg: StepReg,
) -> str | None:
    path = repo_root / ".github" / "workflows" / workflow
    data = load_workflow_yaml(path)
    for job_id, name, step in workflow_steps(data):
        if job_id == job and name == step_name:
            run = step.get("run")
            if run is None:
                return reg.local_run
            script = run if isinstance(run, str) else str(run)
            t = reg.transforms
            for i in range(0, len(t) - 1, 2):
                script = script.replace(t[i], t[i + 1])
            if workflow in MONITORED_WORKFLOWS and workflow != "test-rom.yml":
                script = script.replace("python3 ", "python3.11 ")
                script = script.replace("python3\n", "python3.11\n")
            return script
    return None


def find_asar() -> Path:
    for var in ("LOCAL_CI_ASAR", "ASAR_BIN"):
        env = os.environ.get(var)
        if env:
            p = Path(env)
            if p.is_file():
                return p
            raise SystemExit(f"{var} is not a file: {env}")
    for cand in (
        shutil.which("asar"),
        "/usr/local/bin/asar",
        "/opt/homebrew/bin/asar",
        str(Path.home() / "src/third_party/asar-repo/build/asar/bin/asar"),
    ):
        if cand and Path(cand).is_file():
            return Path(cand)
    z3dk = Path.home() / "src/hobby/z3dk"
    if z3dk.is_dir():
        for path in z3dk.rglob("asar"):
            if path.is_file() and os.access(path, os.X_OK):
                return path
    raise SystemExit(
        "asar not found. Install asar (e.g. from z3dk) or set LOCAL_CI_ASAR / ASAR_BIN to the binary."
    )


def find_luac() -> Path:
    env = os.environ.get("LOCAL_CI_LUAC")
    if env:
        p = Path(env)
        if p.is_file():
            return p
        raise SystemExit(f"LOCAL_CI_LUAC is not a file: {env}")
    for cand in (shutil.which("luac5.4"), shutil.which("luac"), "/usr/local/bin/luac5.4"):
        if cand and Path(cand).is_file():
            return Path(cand)
    raise SystemExit(
        "luac not found (need luac5.4 or luac). Install Lua 5.4 or set LOCAL_CI_LUAC."
    )


def find_node() -> str:
    node = shutil.which("node")
    if not node:
        raise SystemExit("node not found (required for sprite pose tests).")
    return node


@dataclass
class JobSpec:
    job_key: str
    workflow: str
    job_id: str
    depends_on: tuple[str, ...] = ()


def all_jobs() -> tuple[JobSpec, ...]:
    return (
        JobSpec("test-rom:asm-check", "test-rom.yml", "asm-check"),
        JobSpec("test-rom:lua-check", "test-rom.yml", "lua-check"),
        JobSpec(
            "test-rom:summary",
            "test-rom.yml",
            "summary",
            ("test-rom:asm-check", "test-rom:lua-check"),
        ),
        JobSpec("manifest-tests:test", "manifest-tests.yml", "test"),
        JobSpec("sprite-pose-tests:test", "sprite-pose-tests.yml", "test"),
        JobSpec("sprite-pose-tests:python", "sprite-pose-tests.yml", "python"),
    )


def steps_for_job(workflow: str, job_id: str) -> list[StepReg]:
    return [r for r in STEP_REGISTRY if r.workflow == workflow and r.job == job_id]


@dataclass
class StepResult:
    step_name: str
    skipped: bool
    returncode: int
    first_error_line: str | None = None
    log_tail: str = ""


@dataclass
class JobResult:
    job_key: str
    success: bool
    steps: list[StepResult] = field(default_factory=list)
    duration_s: float = 0.0
    workspace: Path | None = None


def _first_error_line(log: str) -> str | None:
    for line in log.splitlines():
        s = line.strip()
        if not s:
            continue
        if " ... FAIL" in s or s.startswith("FAIL:") or s.startswith("ERROR:"):
            return s
        low = s.lower()
        if "traceback (most recent" in low:
            return s
        if "::error" in low:
            return s
        if "error:" in low or "fatal error" in low:
            return s
        if "assertionerror" in low or "unittest fail" in low:
            return s
    for line in log.splitlines():
        s = line.strip()
        if not s:
            continue
        low = s.lower()
        if "failed" in low and " ... ok" not in s:
            return s
    for line in log.splitlines():
        if line.strip():
            return line.strip()
    return None


def _run_shell(script: str, *, cwd: Path, env: dict[str, str]) -> tuple[int, str]:
    with tempfile.NamedTemporaryFile(
        mode="w",
        suffix=".sh",
        prefix="local-ci-",
        delete=False,
        encoding="utf-8",
    ) as tf:
        tf.write("#!/usr/bin/env bash\nset -euo pipefail\n")
        tf.write(script)
        if not script.endswith("\n"):
            tf.write("\n")
        script_path = tf.name
    os.chmod(script_path, 0o755)
    try:
        proc = subprocess.run(
            ["/bin/bash", script_path],
            cwd=str(cwd),
            env=env,
            capture_output=True,
            text=True,
        )
        log = (proc.stdout or "") + (proc.stderr or "")
        return proc.returncode, log
    finally:
        Path(script_path).unlink(missing_ok=True)


ALWAYS_IGNORE_NAMES = frozenset({
    ".git",
    ".context",
    ".claude",
    "__pycache__",
    ".DS_Store",
})
ROOT_IGNORE_NAMES = frozenset({
    ".cache",
    "Backups",
    "build",
})
REL_IGNORE_PATHS: dict[Path, frozenset[str]] = {
    Path("Dungeons") / "generated": frozenset({"d4_water"}),
}
ROMS_FALLBACK_IGNORE_SUFFIXES = frozenset({
    ".sfc",
    ".smc",
    ".bps",
    ".ips",
    ".ups",
    ".mss",
    ".srm",
    ".sav",
    ".state",
    ".cht",
    ".sym",
    ".mlb",
    ".wla",
    ".bsz",
    ".labels",
    ".watch",
    ".bak",
    ".log",
})


def _is_roms_artifact_name(name: str) -> bool:
    low = name.lower()
    if Path(low).suffix in ROMS_FALLBACK_IGNORE_SUFFIXES:
        return True
    return ".sfc_backup_" in low or ".sfc." in low


def _expand_allowed_roms(rels: set[Path]) -> set[Path]:
    allowed: set[Path] = set()
    for rel in rels:
        allowed.add(rel)
        for parent in rel.parents:
            if parent != Path("."):
                allowed.add(parent)
    return allowed


def _tracked_roms_paths(source: Path) -> set[Path] | None:
    """Return git-tracked paths under Roms/ relative to source, or None outside git."""
    if not (source / ".git").exists():
        return None
    try:
        proc = subprocess.run(
            ["git", "-C", str(source), "ls-files", "-z", "--", "Roms"],
            capture_output=True,
            check=False,
        )
    except OSError:
        return None
    if proc.returncode != 0:
        return None
    tracked: set[Path] = set()
    for raw in proc.stdout.split(b"\x00"):
        if not raw:
            continue
        rel = Path(os.fsdecode(raw))
        if os.path.lexists(source / rel):
            tracked.add(rel)
    return tracked


def _allowed_roms_entries(source: Path) -> set[Path]:
    """Return relative paths under Roms/ (files and ancestor dirs) to copy."""
    roms_dir = source / "Roms"
    if not roms_dir.exists():
        return set()

    tracked = _tracked_roms_paths(source)
    if tracked is not None:
        return _expand_allowed_roms(tracked)

    kept: set[Path] = set()
    if roms_dir.is_dir():
        for dirpath, dirnames, filenames in os.walk(roms_dir):
            dirnames[:] = [d for d in dirnames if d not in ALWAYS_IGNORE_NAMES]
            for name in filenames:
                if (
                    name in ALWAYS_IGNORE_NAMES
                    or name.endswith(".pyc")
                    or _is_roms_artifact_name(name)
                ):
                    continue
                kept.add((Path(dirpath) / name).relative_to(source))
    return _expand_allowed_roms(kept)


def materialize_workspace(source: Path) -> Path:
    source = Path(source)
    dest = Path(tempfile.mkdtemp(prefix="oos-local-ci-"))
    allowed_roms = _allowed_roms_entries(source)

    def ignore(dirpath: str, names: list[str]) -> set[str]:
        rel = Path(dirpath).relative_to(source)
        skipped = {
            name
            for name in names
            if name in ALWAYS_IGNORE_NAMES or name.endswith(".pyc")
        }
        if rel == Path("."):
            skipped.update(name for name in names if name in ROOT_IGNORE_NAMES)
            if "Roms" in names and Path("Roms") not in allowed_roms:
                skipped.add("Roms")
        elif rel.parts and rel.parts[0] == "Roms":
            skipped.update(
                name for name in names if (rel / name) not in allowed_roms
            )
        extra = REL_IGNORE_PATHS.get(rel)
        if extra:
            skipped.update(name for name in names if name in extra)
        return skipped

    # One traversal applies the same exclusions on macOS and other hosts.
    # A recursive cp -c used to bring .git and every ignored cache along.
    clone = None
    if sys.platform == "darwin":
        clone = getattr(ctypes.CDLL(None, use_errno=True), "clonefile", None)

    def copy_file(src: str, dst: str) -> str:
        if clone is not None:
            if clone(os.fsencode(src), os.fsencode(dst), 1) == 0:
                return dst
            code = ctypes.get_errno()
            if code not in (errno.EXDEV, errno.ENOTSUP, errno.ENOSYS):
                raise OSError(code, os.strerror(code), dst)
        return shutil.copy2(src, dst)

    try:
        shutil.copytree(source, dest, dirs_exist_ok=True, ignore=ignore,
                        symlinks=True, copy_function=copy_file)
    except Exception:
        # Only the temporary directory created above is owned by this job.
        shutil.rmtree(dest)
        raise
    return dest


SPECIAL_OVERWORLD_READER_CONSTANTS_STUB = textwrap.dedent(
    """\
    ; Generated by Scripts/Build/local_ci.py (test-rom:asm-check deterministic fixture).
    ; Mirrors Scripts/Build/lyra_native_loaders.py ordinary-160 output (no OOSOW192 saved ROM).
    !SPECIAL_OVERWORLD_NATIVE = 0
    !SPECIAL_OVERWORLD_NATIVE_COMPILED = 0
    !SPECIAL_OVERWORLD_SEMANTIC_ENABLED = 0
    """
)

SPECIAL_OVERWORLD_NATIVE_DATA_STUB = textwrap.dedent(
    """\
    ; Generated by Scripts/Build/local_ci.py (test-rom:asm-check fail-closed stub).
    ; Real compiled special-overworld payloads (.cache/binaries/resident-atlas.bin and
    ; directory tables) require a saved rev4/rev5 ROM + z3ed overworld-export-native-source
    ; via Scripts/Build/build_rom.sh and cannot be fabricated from a plain source export.
    assert !SPECIAL_OVERWORLD_NATIVE_COMPILED == 0, "local_ci asm-check stub cannot assemble compiled native special-overworld data; run build_rom.sh on a saved rev4/rev5 ROM"
    """
)

OOSOW192_FIXTURE_BANKS = 64  # 64 * 32 KiB = 0x200000 (smallest power-of-2 LoROM covering $28:F000)
OOSOW192_FIXTURE_BYTES = OOSOW192_FIXTURE_BANKS * 0x8000
OOSOW192_DIRECTORY_PC = 0x147000  # LoROM $28:F000 ("OOSOW192")
OOSOW192_REVISION_PC = 0x147008   # LoROM $28:F008 (LE16 revision 3/4/5)
OOSOW192_CRC_PC = 0x14701C        # LoROM $28:F01C (LE32 synthetic CRC)
OOSOW192_SYNTHETIC_CRC = 0x4F534349  # ASCII "ICSO" (LE32 $4F534349)
OOSOW192_PROBE_NAME = ".oosow192_native_gate_probe.asm"
OOSOW192_GATE_STEP_NAME = "Check OOSOW192 Native Reader Gate"


def build_native_reader_gate_probe(oracle_main_text: str) -> str:
    """Slice Oracle_main.asm's verbatim OOSOW192 .cache gate and compiled-data guard.

    The probe runs in the workspace root so Asar resolves
    `incsrc ".cache/..."` and `canreadfile1(".cache/...", 0)` identically to
    `Oracle_main.asm`.
    """
    lines = oracle_main_text.splitlines()
    try:
        head_start = next(
            i for i, line in enumerate(lines)
            if line.strip() == 'incsrc "Util/macros.asm"'
        )
        head_end = next(
            i for i in range(head_start + 1, len(lines))
            if lines[i].strip() == 'incsrc "Core/structs.asm"'
        )
    except StopIteration as exc:
        raise ValueError(
            "Oracle_main.asm is missing expected header anchors "
            '(incsrc "Util/macros.asm" .. incsrc "Core/structs.asm")'
        ) from exc

    header_block = "\n".join(lines[head_start:head_end])
    if "if read4($28F000)" not in header_block:
        raise ValueError("Oracle_main.asm header slice is missing OOSOW192 read4($28F000) gate")
    if ".cache/special_overworld_reader_constants.asm" not in header_block:
        raise ValueError(
            "Oracle_main.asm header slice is missing .cache/special_overworld_reader_constants.asm include"
        )

    try:
        native_block_start = next(
            i for i in range(head_end, len(lines))
            if lines[i].strip() == "if !SPECIAL_OVERWORLD_NATIVE == 1"
        )
        compiled_start = next(
            i for i in range(native_block_start + 1, len(lines))
            if lines[i].strip().startswith("if read2($28F008)")
        )
    except StopIteration as exc:
        raise ValueError(
            "Oracle_main.asm is missing expected compiled native-data gate anchors"
        ) from exc

    depth = 1
    native_block_end: int | None = None
    for i in range(native_block_start + 1, len(lines)):
        stripped = lines[i].split(";", 1)[0].strip()
        if stripped.startswith(("if ", "if(")):
            depth += 1
        elif stripped == "endif":
            depth -= 1
            if depth == 0:
                native_block_end = i
                break
    if native_block_end is None:
        raise ValueError("Oracle_main.asm has an unclosed `if !SPECIAL_OVERWORLD_NATIVE == 1` block")

    compiled_block = "\n".join(lines[compiled_start:native_block_end])
    if ".cache/special_overworld_native_data.asm" not in compiled_block:
        raise ValueError(
            "Oracle_main.asm compiled-data slice is missing .cache/special_overworld_native_data.asm include"
        )

    return (
        "; Auto-generated by Scripts/Build/local_ci.py to exercise Oracle_main.asm's\n"
        "; OOSOW192 .cache native-reader gates verbatim without copyrighted ROM bytes.\n"
        "lorom\n"
        f"{header_block}\n"
        "if !SPECIAL_OVERWORLD_NATIVE == 1\n"
        f"{compiled_block}\n"
        "endif\n"
        "org $008000\n"
        "db $00\n"
    )


def build_native_reader_gate_script() -> str:
    """Return a POSIX-safe bash script exercising Oracle_main.asm's OOSOW192 .cache gate.

    Generates a zero-filled 2 MiB (64 x 32 KiB) synthetic LoROM image in
    .cache/oosow192_fixture/ using dd + printf (zero copyrighted ROM bytes, zero
    Python ROM writers), stamps the 14 deterministic header bytes at PC 0x147000,
    0x147008, and 0x14701C, and runs Asar across 10 fail-closed / control cases
    covering revisions 3, 4, and 5 plus the Row 406 .cache/*.asm stubs.
    """
    crc_hex = f"${OOSOW192_SYNTHETIC_CRC:08X}"
    return textwrap.dedent(
        f"""\
        ASAR="${{LOCAL_CI_ASAR:-./asar/asar}}"
        FIXTURE_DIR=".cache/oosow192_fixture"
        PROBE_ASM="{OOSOW192_PROBE_NAME}"
        CONSTANTS_FILE=".cache/special_overworld_reader_constants.asm"
        CONSTANTS_BACKUP=""
        HAD_CONSTANTS=0

        cleanup() {{
          if [ "$HAD_CONSTANTS" -eq 1 ] && [ -f "$CONSTANTS_BACKUP" ]; then
            cp "$CONSTANTS_BACKUP" "$CONSTANTS_FILE"
          elif [ "$HAD_CONSTANTS" -eq 0 ]; then
            rm -f "$CONSTANTS_FILE"
          fi
          rm -rf "$FIXTURE_DIR" "$PROBE_ASM"
        }}
        trap cleanup EXIT

        rm -rf "$FIXTURE_DIR"
        mkdir -p "$FIXTURE_DIR"
        if [ -f "$CONSTANTS_FILE" ]; then
          HAD_CONSTANTS=1
          CONSTANTS_BACKUP="$FIXTURE_DIR/orig_constants.asm"
          cp "$CONSTANTS_FILE" "$CONSTANTS_BACKUP"
        fi

        BASE_IMG="$FIXTURE_DIR/base_zero.sfc"
        dd if=/dev/zero of="$BASE_IMG" bs=32768 count={OOSOW192_FIXTURE_BANKS} 2>/dev/null

        make_marker_image() {{
          local out="$1"
          local rev="$2"
          cp "$BASE_IMG" "$out"
          printf 'OOSOW192' | dd of="$out" bs=1 seek={OOSOW192_DIRECTORY_PC} conv=notrunc 2>/dev/null
          case "$rev" in
            3) printf '\\003\\000' | dd of="$out" bs=1 seek={OOSOW192_REVISION_PC} conv=notrunc 2>/dev/null ;;
            4) printf '\\004\\000' | dd of="$out" bs=1 seek={OOSOW192_REVISION_PC} conv=notrunc 2>/dev/null ;;
            5) printf '\\005\\000' | dd of="$out" bs=1 seek={OOSOW192_REVISION_PC} conv=notrunc 2>/dev/null ;;
            *) echo "FAIL: unsupported OOSOW192 fixture revision: $rev" >&2; return 1 ;;
          esac
          printf 'ICSO' | dd of="$out" bs=1 seek={OOSOW192_CRC_PC} conv=notrunc 2>/dev/null
        }}

        expect_pass() {{
          local label="$1"
          local img="$2"
          local log="$FIXTURE_DIR/${{label}}.log"
          local rc=0
          "$ASAR" --no-title-check "$PROBE_ASM" "$img" >"$log" 2>&1 || rc=$?
          if [ "$rc" -ne 0 ]; then
            echo "FAIL: [$label] expected Asar exit 0, got $rc" >&2
            cat "$log" >&2
            return 1
          fi
        }}

        expect_fail() {{
          local label="$1"
          local img="$2"
          local needle="$3"
          local forbid="${{4:-}}"
          local log="$FIXTURE_DIR/${{label}}.log"
          local rc=0
          "$ASAR" --no-title-check "$PROBE_ASM" "$img" >"$log" 2>&1 || rc=$?
          if [ "$rc" -eq 0 ]; then
            echo "FAIL: [$label] expected Asar failure ($needle), but Asar exited 0" >&2
            cat "$log" >&2
            return 1
          fi
          if [ -n "$needle" ] && ! grep -Fq -- "$needle" "$log"; then
            echo "FAIL: [$label] missing expected diagnostic: $needle" >&2
            cat "$log" >&2
            return 1
          fi
          if [ -n "$forbid" ] && grep -Fq -- "$forbid" "$log"; then
            echo "FAIL: [$label] unexpected diagnostic matched forbidden text: $forbid" >&2
            cat "$log" >&2
            return 1
          fi
        }}

        expect_fail_any() {{
          local label="$1"
          local img="$2"
          local needle_a="$3"
          local needle_b="$4"
          local log="$FIXTURE_DIR/${{label}}.log"
          local rc=0
          "$ASAR" --no-title-check "$PROBE_ASM" "$img" >"$log" 2>&1 || rc=$?
          if [ "$rc" -eq 0 ]; then
            echo "FAIL: [$label] expected Asar failure, but Asar exited 0" >&2
            cat "$log" >&2
            return 1
          fi
          if ! grep -Fq -- "$needle_a" "$log" && ! grep -Fq -- "$needle_b" "$log"; then
            echo "FAIL: [$label] missing expected diagnostic ($needle_a OR $needle_b)" >&2
            cat "$log" >&2
            return 1
          fi
        }}

        # 1. Ordinary-160 control (no OOSOW192 marker + Row 406 stubs): must pass.
        cp "$BASE_IMG" "$FIXTURE_DIR/case1_ordinary.sfc"
        expect_pass "ordinary_160_control" "$FIXTURE_DIR/case1_ordinary.sfc"

        # 2a. Rev 3 + untouched Row 406 constants stub: must open .cache and fail closed.
        make_marker_image "$FIXTURE_DIR/case2a_rev3_stub.sfc" 3
        expect_fail_any "rev3_row406_constants_stub" "$FIXTURE_DIR/case2a_rev3_stub.sfc" \\
          "Native reader constants do not match the selected ROM" \\
          "SPECIAL_OVERWORLD_DIRECTORY_CRC"

        # 2b. Rev 3 + mismatched NATIVE=0 with CRC defined: must trigger Oracle_main.asm:26.
        cat >"$CONSTANTS_FILE" <<'EOF'
        !SPECIAL_OVERWORLD_NATIVE = 0
        !SPECIAL_OVERWORLD_NATIVE_COMPILED = 0
        !SPECIAL_OVERWORLD_SEMANTIC_ENABLED = 0
        !SPECIAL_OVERWORLD_DIRECTORY_CRC = {crc_hex}
        EOF
        make_marker_image "$FIXTURE_DIR/case2b_rev3_native0.sfc" 3
        expect_fail "rev3_mismatched_native_flag" "$FIXTURE_DIR/case2b_rev3_native0.sfc" \\
          "Native reader constants do not match the selected ROM"

        # 3. Rev 3 + matching synthetic native constants (NATIVE=1, COMPILED=0): must pass.
        cat >"$CONSTANTS_FILE" <<'EOF'
        !SPECIAL_OVERWORLD_NATIVE = 1
        !SPECIAL_OVERWORLD_NATIVE_COMPILED = 0
        !SPECIAL_OVERWORLD_SEMANTIC_ENABLED = 0
        !SPECIAL_OVERWORLD_DIRECTORY_CRC = {crc_hex}
        EOF
        make_marker_image "$FIXTURE_DIR/case3_rev3_ok.sfc" 3
        expect_pass "rev3_matching_native_constants" "$FIXTURE_DIR/case3_rev3_ok.sfc"

        # 4. Rev 3 + stale CRC: must trigger Oracle_main.asm:27.
        cat >"$CONSTANTS_FILE" <<'EOF'
        !SPECIAL_OVERWORLD_NATIVE = 1
        !SPECIAL_OVERWORLD_NATIVE_COMPILED = 0
        !SPECIAL_OVERWORLD_SEMANTIC_ENABLED = 0
        !SPECIAL_OVERWORLD_DIRECTORY_CRC = $00000000
        EOF
        make_marker_image "$FIXTURE_DIR/case4_rev3_stale_crc.sfc" 3
        expect_fail "rev3_stale_directory_crc" "$FIXTURE_DIR/case4_rev3_stale_crc.sfc" \\
          "Native reader constants are stale; run build_rom.sh"

        # 5. Rev 4 + NATIVE_COMPILED=0: must fail at Oracle_main.asm:255 without opening native-data stub.
        cat >"$CONSTANTS_FILE" <<'EOF'
        !SPECIAL_OVERWORLD_NATIVE = 1
        !SPECIAL_OVERWORLD_NATIVE_COMPILED = 0
        !SPECIAL_OVERWORLD_SEMANTIC_ENABLED = 0
        !SPECIAL_OVERWORLD_DIRECTORY_CRC = {crc_hex}
        EOF
        make_marker_image "$FIXTURE_DIR/case5_rev4_uncompiled.sfc" 4
        expect_fail "rev4_uncompiled_rejected" "$FIXTURE_DIR/case5_rev4_uncompiled.sfc" \\
          "Assertion failed" \\
          "local_ci asm-check stub"

        # 6. Rev 4 + NATIVE_COMPILED=1 + untouched Row 406 native-data stub: must open .cache and fail closed.
        cat >"$CONSTANTS_FILE" <<'EOF'
        !SPECIAL_OVERWORLD_NATIVE = 1
        !SPECIAL_OVERWORLD_NATIVE_COMPILED = 1
        !SPECIAL_OVERWORLD_SEMANTIC_ENABLED = 0
        !SPECIAL_OVERWORLD_DIRECTORY_CRC = {crc_hex}
        EOF
        make_marker_image "$FIXTURE_DIR/case6_rev4_native_stub.sfc" 4
        expect_fail "rev4_row406_native_data_stub" "$FIXTURE_DIR/case6_rev4_native_stub.sfc" \\
          "local_ci asm-check stub cannot assemble compiled native special-overworld data"

        # 7a. Rev 5 + SEMANTIC_ENABLED=0: must fail at Oracle_main.asm:29.
        cat >"$CONSTANTS_FILE" <<'EOF'
        !SPECIAL_OVERWORLD_NATIVE = 1
        !SPECIAL_OVERWORLD_NATIVE_COMPILED = 1
        !SPECIAL_OVERWORLD_SEMANTIC_ENABLED = 0
        !SPECIAL_OVERWORLD_SEMANTIC_REVISION = 5
        !SPECIAL_OVERWORLD_DIRECTORY_CRC = {crc_hex}
        EOF
        make_marker_image "$FIXTURE_DIR/case7a_rev5_unadmitted.sfc" 5
        expect_fail "rev5_semantic_unadmitted" "$FIXTURE_DIR/case7a_rev5_unadmitted.sfc" \\
          "Revision5 requires explicit semantic Build admission"

        # 7b. Rev 5 + wrong SEMANTIC_REVISION=4: must fail at Oracle_main.asm:31.
        cat >"$CONSTANTS_FILE" <<'EOF'
        !SPECIAL_OVERWORLD_NATIVE = 1
        !SPECIAL_OVERWORLD_NATIVE_COMPILED = 1
        !SPECIAL_OVERWORLD_SEMANTIC_ENABLED = 1
        !SPECIAL_OVERWORLD_SEMANTIC_REVISION = 4
        !SPECIAL_OVERWORLD_DIRECTORY_CRC = {crc_hex}
        EOF
        make_marker_image "$FIXTURE_DIR/case7b_rev5_bad_semrev.sfc" 5
        expect_fail "rev5_wrong_semantic_revision" "$FIXTURE_DIR/case7b_rev5_bad_semrev.sfc" \\
          "Revision5 semantic bindings have the wrong format"

        # 7c. Rev 5 + admitted semantic bindings + untouched Row 406 native-data stub: must open .cache and fail closed.
        cat >"$CONSTANTS_FILE" <<'EOF'
        !SPECIAL_OVERWORLD_NATIVE = 1
        !SPECIAL_OVERWORLD_NATIVE_COMPILED = 1
        !SPECIAL_OVERWORLD_SEMANTIC_ENABLED = 1
        !SPECIAL_OVERWORLD_SEMANTIC_REVISION = 5
        !SPECIAL_OVERWORLD_DIRECTORY_CRC = {crc_hex}
        EOF
        make_marker_image "$FIXTURE_DIR/case7c_rev5_native_stub.sfc" 5
        expect_fail "rev5_row406_native_data_stub" "$FIXTURE_DIR/case7c_rev5_native_stub.sfc" \\
          "local_ci asm-check stub cannot assemble compiled native special-overworld data"

        echo "OOSOW192 native reader gate passed (10/10 cases)"
        """
    )


def prepare_asm_check_inputs(workspace: Path) -> list[str]:
    """Deterministically materialize plain-export generated ASM inputs in workspace.

    Leaves source_root untouched and writes zero ROM/binary files:
      - .cache/special_overworld_reader_constants.asm: ordinary-160 constants
      - .cache/special_overworld_native_data.asm: fail-closed stub
      - Dungeons/generated/room_state_table.asm: checked (not rewritten) against
        Data/room_state.json, so a stale tracked table fails here instead of hiding
      - Dungeons/generated/d4_water/: cleared so test-rom.yml's d4_hub_ci_fixture.py
        regenerates 25-{low,high}{,-collision}.bin + water_gate_runtime_tables.asm fresh
    """
    prepared: list[str] = []

    cache_dir = workspace / ".cache"
    if cache_dir.exists():
        shutil.rmtree(cache_dir)
    cache_dir.mkdir(parents=True, exist_ok=True)

    constants_path = cache_dir / "special_overworld_reader_constants.asm"
    constants_path.write_text(SPECIAL_OVERWORLD_READER_CONSTANTS_STUB, encoding="utf-8")
    prepared.append(".cache/special_overworld_reader_constants.asm")

    native_data_path = cache_dir / "special_overworld_native_data.asm"
    native_data_path.write_text(SPECIAL_OVERWORLD_NATIVE_DATA_STUB, encoding="utf-8")
    prepared.append(".cache/special_overworld_native_data.asm")

    d4_water_dir = workspace / "Dungeons" / "generated" / "d4_water"
    if d4_water_dir.exists():
        shutil.rmtree(d4_water_dir)

    room_state_gen = workspace / "Scripts" / "Generate" / "generate_room_state_table.py"
    room_state_json = workspace / "Data" / "room_state.json"
    if room_state_gen.is_file() and room_state_json.is_file():
        out_asm = workspace / "Dungeons" / "generated" / "room_state_table.asm"
        proc = subprocess.run(
            [
                sys.executable,
                str(room_state_gen),
                "--input",
                str(room_state_json),
                "--out-asm",
                str(out_asm),
                "--check",
            ],
            cwd=str(workspace),
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0:
            detail = (proc.stderr or proc.stdout or "").strip()
            raise RuntimeError(
                f"generate_room_state_table.py failed (exit {proc.returncode}): {detail}"
            )
        prepared.append("Dungeons/generated/room_state_table.asm")

    return prepared


def run_job(
    spec: JobSpec,
    *,
    workspace: Path,
    source_root: Path,
    env_base: dict[str, str],
    keep_going: bool,
) -> JobResult:
    t0 = time.monotonic()
    steps_out: list[StepResult] = []
    job_ok = True

    if spec.job_key == "test-rom:asm-check":
        try:
            prepared = prepare_asm_check_inputs(workspace)
        except Exception as exc:
            steps_out.append(
                StepResult(
                    "Prepare ASM Check Inputs",
                    skipped=False,
                    returncode=1,
                    first_error_line=str(exc),
                    log_tail=str(exc),
                )
            )
            job_ok = False
            if not keep_going:
                return JobResult(
                    job_key=spec.job_key,
                    success=False,
                    steps=steps_out,
                    duration_s=time.monotonic() - t0,
                )
        else:
            steps_out.append(
                StepResult(
                    "Prepare ASM Check Inputs",
                    skipped=False,
                    returncode=0,
                    log_tail="\n".join(prepared),
                )
            )

    for reg in steps_for_job(spec.workflow, spec.job_id):
        if reg.mode == "skip":
            steps_out.append(StepResult(reg.step_name, skipped=True, returncode=0))
            continue

        if reg.mode == "run_if_env":
            var = reg.env_var or ""
            if not env_base.get(var):
                steps_out.append(StepResult(reg.step_name, skipped=True, returncode=0))
                continue
            script = reg.local_run or ""
        elif reg.mode == "run_local":
            script = reg.local_run or ""
        else:
            script = get_step_run_script(source_root, spec.workflow, spec.job_id, reg.step_name, reg)
            if not script:
                steps_out.append(
                    StepResult(
                        reg.step_name,
                        skipped=False,
                        returncode=1,
                        first_error_line=f"no run block for step {reg.step_name!r}",
                    )
                )
                job_ok = False
                if not keep_going:
                    break
                continue

        rc, log = _run_shell(script, cwd=workspace, env=env_base)
        err_line = None if rc == 0 else _first_error_line(log)
        steps_out.append(
            StepResult(
                reg.step_name,
                skipped=False,
                returncode=rc,
                first_error_line=err_line,
                log_tail="\n".join(log.splitlines()[-30:]),
            )
        )
        if rc != 0:
            job_ok = False
            if not keep_going:
                break

    if spec.job_key == "test-rom:asm-check" and (job_ok or keep_going):
        oracle_main = workspace / "Oracle_main.asm"
        if oracle_main.is_file():
            probe_path = workspace / OOSOW192_PROBE_NAME
            try:
                probe_text = build_native_reader_gate_probe(
                    oracle_main.read_text(encoding="utf-8")
                )
                probe_path.write_text(probe_text, encoding="utf-8")
            except Exception as exc:
                steps_out.append(
                    StepResult(
                        OOSOW192_GATE_STEP_NAME,
                        skipped=False,
                        returncode=1,
                        first_error_line=str(exc),
                        log_tail=str(exc),
                    )
                )
                job_ok = False
            else:
                try:
                    rc, log = _run_shell(
                        build_native_reader_gate_script(),
                        cwd=workspace,
                        env=env_base,
                    )
                finally:
                    probe_path.unlink(missing_ok=True)
                err_line = None if rc == 0 else _first_error_line(log)
                steps_out.append(
                    StepResult(
                        OOSOW192_GATE_STEP_NAME,
                        skipped=False,
                        returncode=rc,
                        first_error_line=err_line,
                        log_tail="\n".join(log.splitlines()[-30:]),
                    )
                )
                if rc != 0:
                    job_ok = False

    return JobResult(
        job_key=spec.job_key,
        success=job_ok,
        steps=steps_out,
        duration_s=time.monotonic() - t0,
    )


def resolve_job_selection(selected: list[str] | None) -> list[JobSpec]:
    by_key = {j.job_key: j for j in all_jobs()}
    if not selected:
        return list(all_jobs())
    out: list[JobSpec] = []
    for name in selected:
        if name not in by_key:
            known = ", ".join(sorted(by_key))
            raise SystemExit(f"unknown job {name!r}; known: {known}")
        out.append(by_key[name])
    return out


def execute_jobs(
    jobs: list[JobSpec],
    *,
    workspace: Path,
    source_root: Path,
    env_base: dict[str, str],
    parallel: int,
    keep_going: bool,
    keep_workspace: bool = False,
) -> list[JobResult]:
    results: dict[str, JobResult] = {}
    pending = list(jobs)

    def deps_met(job: JobSpec) -> bool:
        return all(d in results for d in job.depends_on)

    while pending:
        ready = [j for j in pending if deps_met(j)]
        if not ready:
            raise RuntimeError(
                "unmet job dependencies: " + ", ".join(j.job_key for j in pending)
            )

        for j in ready:
            if j.job_key == "test-rom:summary":
                asm = results.get("test-rom:asm-check")
                lua = results.get("test-rom:lua-check")
                env_base["LOCAL_CI_ASM_OK"] = "1" if asm and asm.success else "0"
                env_base["LOCAL_CI_LUA_OK"] = "1" if lua and lua.success else "0"

        isolate_asm = len(jobs) > 1

        def _run_one(job: JobSpec) -> JobResult:
            if isolate_asm and job.job_key == "test-rom:asm-check":
                asm_ws = materialize_workspace(source_root)
                try:
                    jr = run_job(
                        job,
                        workspace=asm_ws,
                        source_root=source_root,
                        env_base=env_base,
                        keep_going=keep_going,
                    )
                    if keep_workspace:
                        jr.workspace = asm_ws
                    return jr
                finally:
                    if not keep_workspace:
                        shutil.rmtree(asm_ws, ignore_errors=True)
            return run_job(
                job,
                workspace=workspace,
                source_root=source_root,
                env_base=env_base,
                keep_going=keep_going,
            )

        if parallel > 1 and len(ready) > 1:
            with concurrent.futures.ThreadPoolExecutor(max_workers=parallel) as pool:
                futs = {pool.submit(_run_one, j): j for j in ready}
                for fut in concurrent.futures.as_completed(futs):
                    jr = fut.result()
                    results[jr.job_key] = jr
        else:
            for j in ready:
                results[j.job_key] = _run_one(j)

        pending = [j for j in pending if j.job_key not in results]

    return [results[j.job_key] for j in jobs]


def run_all(
    *,
    repo_root: Path,
    jobs: list[JobSpec],
    parallel: int,
    keep_going: bool,
    skip_drift: bool,
    keep_workspace: bool = False,
) -> tuple[list[JobResult], list[str], Path | None]:
    if not skip_drift:
        drift_errors = check_registry_drift(repo_root)
        if drift_errors:
            return [], drift_errors, None

    job_keys = {j.job_key for j in jobs}
    asar = find_asar() if "test-rom:asm-check" in job_keys else None
    luac = find_luac() if "test-rom:lua-check" in job_keys else None
    node = find_node() if "sprite-pose-tests:test" in job_keys else None

    workspace = materialize_workspace(repo_root)
    path_parts = [os.environ.get("PATH", "")]
    if node:
        path_parts.insert(0, str(Path(node).parent))
    if luac is not None:
        path_parts.insert(0, str(luac.parent))

    env_base = os.environ.copy()
    env_base["PATH"] = os.pathsep.join(path_parts)
    if asar is not None:
        env_base["LOCAL_CI_ASAR"] = str(asar)
    if luac is not None:
        env_base["LOCAL_CI_LUAC"] = str(luac)

    results = execute_jobs(
        jobs,
        workspace=workspace,
        source_root=repo_root,
        env_base=env_base,
        parallel=parallel,
        keep_going=keep_going,
        keep_workspace=keep_workspace,
    )
    return results, [], workspace


def print_human(results: list[JobResult]) -> None:
    for jr in results:
        mark = "PASS" if jr.success else "FAIL"
        print(f"{jr.job_key}: {mark} ({jr.duration_s:.1f}s)")
        for st in jr.steps:
            if st.skipped:
                print(f"  - {st.step_name}: skipped")
                continue
            sm = "ok" if st.returncode == 0 else f"exit {st.returncode}"
            print(f"  - {st.step_name}: {sm}")
            if st.returncode != 0 and st.first_error_line:
                print(f"      first error: {st.first_error_line}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Local parity runner for Oracle GitHub CI workflows."
    )
    parser.add_argument("--jobs", "--job", dest="jobs", nargs="+", metavar="JOB", help="Job keys (default: all)")
    parser.add_argument("--list", action="store_true", help="List job keys and exit")
    parser.add_argument("--json", action="store_true", help="Emit machine-readable results")
    parser.add_argument("--parallel", type=int, default=1, metavar="N")
    parser.add_argument("--keep-going", action="store_true")
    parser.add_argument("--skip-drift", action="store_true")
    parser.add_argument(
        "--keep-workspace",
        action="store_true",
        help="Keep the temp workspace clone for debugging (deleted by default)",
    )
    parser.add_argument("--root", type=Path, default=REPO_ROOT)
    args = parser.parse_args(argv)

    if args.list:
        for j in all_jobs():
            print(j.job_key)
        return 0

    jobs = resolve_job_selection(args.jobs)
    results, drift_errors, workspace = run_all(
        repo_root=args.root.resolve(),
        jobs=jobs,
        parallel=max(1, args.parallel),
        keep_going=args.keep_going,
        skip_drift=args.skip_drift,
        keep_workspace=args.keep_workspace,
    )

    if drift_errors:
        if args.json:
            print(json.dumps({"drift_errors": drift_errors}, indent=2))
        else:
            print("Registry drift:", file=sys.stderr)
            for err in drift_errors:
                print(f"  {err}", file=sys.stderr)
        return 1

    kept_job_workspaces = (
        {
            jr.job_key: str(jr.workspace)
            for jr in results
            if jr.workspace and jr.workspace != workspace
        }
        if args.keep_workspace
        else {}
    )
    payload = {
        "workspace": str(workspace) if args.keep_workspace else None,
        "results": [
            {
                "job": jr.job_key,
                "success": jr.success,
                "duration_s": round(jr.duration_s, 2),
                **(
                    {"workspace": str(jr.workspace)}
                    if args.keep_workspace and jr.workspace and jr.workspace != workspace
                    else {}
                ),
                "steps": [
                    {
                        "name": st.step_name,
                        "skipped": st.skipped,
                        "returncode": st.returncode,
                        "first_error_line": st.first_error_line,
                    }
                    for st in jr.steps
                ],
            }
            for jr in results
        ],
    }
    if kept_job_workspaces:
        payload["job_workspaces"] = kept_job_workspaces

    if args.json:
        print(json.dumps(payload, indent=2))
    else:
        print_human(results)
        if workspace and args.keep_workspace:
            print(f"temp workspace kept: {workspace}")
        for job_key, job_ws in kept_job_workspaces.items():
            print(f"temp workspace kept ({job_key}): {job_ws}")
    if workspace and not args.keep_workspace:
        shutil.rmtree(workspace, ignore_errors=True)

    return 0 if all(jr.success for jr in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())

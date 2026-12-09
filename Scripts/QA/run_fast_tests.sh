#!/usr/bin/env bash
# Fast (~5s), color-free, CI-friendly verification suite for Oracle of Secrets.
# Strictly read-only against ROMs and live .yazeproj files.
set -uo pipefail

usage() {
  cat <<'EOF'
Usage: run_fast_tests.sh [--rom <path>] [--release] [--verbose] [--help]

Runs fast static guardrails and LakeSNES/unit regression suites (~5-10s):
  1. Scripts/Build/check_asm_hygiene.py
  2. Scripts/Build/check_python_rom_writers.py
  3. Scripts/Build/check_allocation_ownership.py
  4. Scripts/Build/check_overworld_overlay_and_doors.py --rom <resolved_rom>
  5. Scripts/Build/check_sprite_vram_collisions.py --rom <resolved_rom>
  6. Fast unittest suites (guardrails, allocation ownership, Sprite-VRAM, LakeSNES)

Advisory checks (named, reported as PASS/WARN, never change the exit status):
  7. sprite_sheet_ratchet  check_sprite_sheet_compat.py --rom <resolved_rom>
                           --baseline Tests/baselines/sprite_sheet/baseline.json
  8. rule_ledger           Scripts/Agents/rule_ledger.py check --strict (+ its tests)
  9. savestate_guard       Scripts/QA/tests/test_savestate_guard*.py

Every step, including the unittest suites, reads the resolved ROM: the runner
exports OOS_TEST_ROM=<resolved_rom> (and OOS_LIVE_ROM for older tests).

--release (shipping candidate; requires --rom):
  - adds release_flags: Scripts/Build/check_release_flags.py on <rom> + <rom>.sym
  - OOS_TEST_ROM_REQUIRED=1: a test that cannot find the ROM fails, no fallback
  - unittest steps run through Scripts/QA/strict_unittest.py: any skip fails
  Advisory steps stay advisory (their status is still reported).

ROM resolution order (read-only):
  1. --rom <path>
  2. $OOS_LIVE_PROJECT_ROM (default: $HOME/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/rom)
  3. <repo>/Roms/oos168.sfc
EOF
}

script_dir="$(cd "$(dirname "$0")" && pwd -P)"
repo_root="$(cd "$script_dir/../.." && pwd -P)"

explicit_rom=""
verbose=0
release_mode=0

while [[ $# -gt 0 ]]; do
  case "$1" in
    -h|--help)
      usage
      exit 0
      ;;
    --rom)
      if [[ $# -lt 2 || -z "${2:-}" ]]; then
        echo "ERROR: --rom requires a file path" >&2
        exit 2
      fi
      explicit_rom="$2"
      shift 2
      ;;
    --rom=*)
      explicit_rom="${1#--rom=}"
      if [[ -z "$explicit_rom" ]]; then
        echo "ERROR: --rom requires a file path" >&2
        exit 2
      fi
      shift
      ;;
    -v|--verbose)
      verbose=1
      shift
      ;;
    --release)
      release_mode=1
      shift
      ;;
    *)
      echo "ERROR: unknown argument: $1" >&2
      usage >&2
      exit 2
      ;;
  esac
done

live_rom_default="${OOS_LIVE_PROJECT_ROM:-$HOME/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/rom}"
fallback_rom="$repo_root/Roms/oos168.sfc"

resolved_rom=""
if [[ -n "$explicit_rom" ]]; then
  if [[ ! -f "$explicit_rom" ]]; then
    echo "ERROR: ROM not found: $explicit_rom" >&2
    exit 2
  fi
  resolved_rom="$explicit_rom"
elif [[ -f "$live_rom_default" ]]; then
  resolved_rom="$live_rom_default"
elif [[ -f "$fallback_rom" ]]; then
  resolved_rom="$fallback_rom"
else
  echo "ERROR: No ROM found (checked $live_rom_default and $fallback_rom). Pass --rom <path>." >&2
  exit 2
fi

if [[ "$resolved_rom" != /* ]]; then
  resolved_rom="$(cd "$(dirname "$resolved_rom")" && pwd -P)/$(basename "$resolved_rom")"
fi

if [[ $release_mode -eq 1 && -z "$explicit_rom" ]]; then
  echo "ERROR: --release needs --rom <candidate.sfc>; it never falls back to a workstation ROM." >&2
  exit 2
fi
release_sym="${resolved_rom%.*}.sym"
if [[ $release_mode -eq 1 && ! -f "$release_sym" ]]; then
  echo "ERROR: --release needs the candidate's symbols beside it: $release_sym" >&2
  exit 2
fi

# One ROM for every step: unit tests read OOS_TEST_ROM before any fallback.
export OOS_TEST_ROM="$resolved_rom"
export OOS_LIVE_ROM="$resolved_rom"
if [[ $release_mode -eq 1 ]]; then
  export OOS_TEST_ROM_REQUIRED=1
fi

now_ms() {
  python3 -c 'import time; print(int(time.monotonic() * 1000))'
}

format_elapsed() {
  local elapsed_ms="$1"
  python3 - "$elapsed_ms" <<'PY'
import sys
ms = int(sys.argv[1])
print(f"{ms / 1000.0:.2f}s")
PY
}

step_names=()
step_statuses=()
step_elapsed=()
step_codes=()
passed_count=0
failed_count=0
warned_count=0

total_plan=$((9 + release_mode))
# step_required=0 marks an advisory step: a failure is reported as WARN and
# does not change the suite result. Promoting one to required is a gated call.
step_required=1
run_advisory_step() {
  step_required=0
  run_step "$@"
  step_required=1
}

run_step() {
  local name="$1"
  shift
  local start_ms end_ms elapsed_ms rc
  echo "==> [$((passed_count + failed_count + warned_count + 1))/$total_plan] $name"
  start_ms="$(now_ms)"
  (
    cd "$repo_root" && "$@"
  )
  rc=$?
  end_ms="$(now_ms)"
  elapsed_ms=$((end_ms - start_ms))
  step_names+=("$name")
  step_elapsed+=("$(format_elapsed "$elapsed_ms")")
  step_codes+=("$rc")
  if [[ $rc -eq 0 ]]; then
    step_statuses+=("PASS")
    passed_count=$((passed_count + 1))
  elif [[ $step_required -eq 0 ]]; then
    step_statuses+=("WARN")
    warned_count=$((warned_count + 1))
    echo "[WARN] $name exited with status $rc (advisory; not required)" >&2
  else
    step_statuses+=("FAIL")
    failed_count=$((failed_count + 1))
    echo "[FAIL] $name exited with status $rc" >&2
  fi
  echo ""
}

suite_start_ms="$(now_ms)"

echo "Oracle of Secrets Fast Verification"
echo "Repo: $repo_root"
echo "ROM:  $resolved_rom (read-only)"
if [[ $release_mode -eq 1 ]]; then
  echo "Mode: release (skips fail; no ROM fallback)"
fi
echo ""

if [[ $release_mode -eq 1 ]]; then
  run_step "release_flags" \
    python3 "$repo_root/Scripts/Build/check_release_flags.py" --rom "$resolved_rom" --sym "$release_sym"
fi

run_step "asm_hygiene" \
  python3 "$repo_root/Scripts/Build/check_asm_hygiene.py" --root "$repo_root"

run_step "python_rom_writers" \
  python3 "$repo_root/Scripts/Build/check_python_rom_writers.py"

run_step "allocation_ownership" \
  python3 "$repo_root/Scripts/Build/check_allocation_ownership.py" --root "$repo_root"

ow_args=(--root "$repo_root" --rom "$resolved_rom")
vram_args=(--root "$repo_root" --rom "$resolved_rom")
if [[ $release_mode -eq 1 ]]; then
  unittest_args=("$repo_root/Scripts/QA/strict_unittest.py")
else
  unittest_args=(-m unittest)
fi
if [[ $verbose -eq 1 ]]; then
  ow_args+=(--verbose)
  vram_args+=(--verbose)
  unittest_args+=(-v)
fi

run_step "overworld_overlay_and_doors" \
  python3 "$repo_root/Scripts/Build/check_overworld_overlay_and_doors.py" "${ow_args[@]}"

run_step "sprite_vram_collisions" \
  python3 "$repo_root/Scripts/Build/check_sprite_vram_collisions.py" "${vram_args[@]}"

run_step "fast_unit_tests" \
  python3 "${unittest_args[@]}" \
    Tests/test_build_guardrails.py \
    Tests/test_allocation_ownership.py \
    Tests/test_sprite_vram_collisions.py \
    Tests/test_time_system_vram_stability.py \
    Tests/test_town_sprite_thinning_guard.py \
    Tests/test_cats_cuccos_minecarts_4bpp.py \
    Tests/test_ranch_npcs_and_powder_malon.py \
    Scripts/Build/tests/test_special_overworld_graphics.py

# Advisory checks. The sprite-sheet baseline records the findings of one
# cartridge, so a ROM with other content can report new findings here.
run_advisory_step "sprite_sheet_ratchet" \
  python3 "$repo_root/Scripts/Build/check_sprite_sheet_compat.py" \
    --rom "$resolved_rom" \
    --baseline "$repo_root/Tests/baselines/sprite_sheet/baseline.json"

rule_ledger_check() {
  python3 "$repo_root/Scripts/Agents/rule_ledger.py" check --strict &&
    python3 "${unittest_args[@]}" Scripts/Agents/tests/test_rule_ledger.py
}
run_advisory_step "rule_ledger" rule_ledger_check

run_advisory_step "savestate_guard" \
  python3 "${unittest_args[@]}" \
    Scripts/QA/tests/test_savestate_guard.py \
    Scripts/QA/tests/test_savestate_guard_loaders.py

suite_end_ms="$(now_ms)"
suite_elapsed="$(format_elapsed $((suite_end_ms - suite_start_ms)))"

echo "Fast Verification Summary"
echo "------------------------------------------------------------------------"
idx=0
total_steps="${#step_names[@]}"
while [[ $idx -lt $total_steps ]]; do
  printf "[%-4s] %-32s (%s, exit %s)\n" \
    "${step_statuses[$idx]}" \
    "${step_names[$idx]}" \
    "${step_elapsed[$idx]}" \
    "${step_codes[$idx]}"
  idx=$((idx + 1))
done
echo "------------------------------------------------------------------------"
if [[ $failed_count -eq 0 ]]; then
  echo "RESULT: PASS ($passed_count/$total_steps passed, 0 failed, $warned_count advisory warning(s) in $suite_elapsed)"
  exit 0
else
  echo "RESULT: FAIL ($passed_count/$total_steps passed, $failed_count failed, $warned_count advisory warning(s) in $suite_elapsed)"
  exit 1
fi

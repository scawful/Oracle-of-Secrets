#!/usr/bin/env bash
# Create and verify an isolated yaze git worktree with initialized submodules
# and clang-format version check (RETRO Change F + Change G guard).
#
# Usage:
#   Scripts/Agents/yaze_worktree.sh <topic> [options]
#   Scripts/Agents/yaze_worktree.sh --check-only <existing-worktree-path>
#
# Options:
#   --branch <name>           Git branch name to create (default: <topic>)
#   --base <ref>              Base git ref to branch from (default: post-b1/yaze-unify-20261121)
#   --yaze-repo <path>        Primary yaze repo (default: ~/src/hobby/yaze)
#   --worktrees-root <path>   Parent worktrees dir (default: ~/src/hobby/yaze-worktrees)
#   --no-submodules           Skip submodule initialization
#   --strict-clang-format     Exit 1 if clang-format major version mismatches .clang-format-version
#   --dry-run                 Print planned commands without mutating anything
#   --check-only <path>       Audit an existing worktree (clean status, submodules, clang-format, mm-test)
#   -h, --help                Show this help

set -euo pipefail

YAZE_REPO="${YAZE_REPO:-$HOME/src/hobby/yaze}"
WORKTREES_ROOT="${YAZE_WORKTREES_ROOT:-$HOME/src/hobby/yaze-worktrees}"
BASE_REF="post-b1/yaze-unify-20261121"
BRANCH_NAME=""
TOPIC=""
CHECK_ONLY=""
INIT_SUBMODULES=1
STRICT_CLANG_FORMAT=0
DRY_RUN=0

usage() {
  sed -n '2,20p' "$0" | sed 's/^# \{0,1\}//'
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --branch)
      BRANCH_NAME="${2:?missing value for --branch}"
      shift 2
      ;;
    --base)
      BASE_REF="${2:?missing value for --base}"
      shift 2
      ;;
    --yaze-repo)
      YAZE_REPO="${2:?missing value for --yaze-repo}"
      shift 2
      ;;
    --worktrees-root)
      WORKTREES_ROOT="${2:?missing value for --worktrees-root}"
      shift 2
      ;;
    --no-submodules)
      INIT_SUBMODULES=0
      shift
      ;;
    --strict-clang-format)
      STRICT_CLANG_FORMAT=1
      shift
      ;;
    --dry-run)
      DRY_RUN=1
      shift
      ;;
    --check-only)
      CHECK_ONLY="${2:?missing path for --check-only}"
      shift 2
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    -*)
      echo "ERROR: unknown option: $1" >&2
      usage >&2
      exit 2
      ;;
    *)
      if [[ -z "$TOPIC" ]]; then
        TOPIC="$1"
        shift
      else
        echo "ERROR: unexpected positional argument: $1" >&2
        exit 2
      fi
      ;;
  esac
done

check_clang_format() {
  local wt="$1"
  local pin_file="$wt/.clang-format-version"
  if [[ ! -f "$pin_file" ]]; then
    echo "[i] clang-format: no .clang-format-version pin in $wt"
    return 0
  fi

  local pinned pinned_major candidate="" found_ver="" found_major=""
  pinned="$(tr -d '[:space:]' < "$pin_file")"
  pinned_major="${pinned%%.*}"

  if [[ -n "$pinned_major" ]] && command -v "clang-format-${pinned_major}" >/dev/null 2>&1; then
    candidate="$(command -v "clang-format-${pinned_major}")"
  elif command -v clang-format >/dev/null 2>&1; then
    candidate="$(command -v clang-format)"
  fi

  if [[ -z "$candidate" ]]; then
    echo "[!] clang-format: pinned ${pinned}, but no clang-format binary found on PATH" >&2
    if [[ "$STRICT_CLANG_FORMAT" == "1" ]]; then
      return 1
    fi
    return 0
  fi

  found_ver="$("$candidate" --version 2>/dev/null | grep -Eo '[0-9]+\.[0-9]+\.[0-9]+' | head -1 || true)"
  found_major="${found_ver%%.*}"
  if [[ "$found_major" == "$pinned_major" && -n "$pinned_major" ]]; then
    echo "[+] clang-format: $candidate ($found_ver) matches pinned major ${pinned_major} ($pinned)"
    return 0
  fi

  echo "[!] clang-format version drift (RETRO G): pinned $pinned (major $pinned_major), local $candidate is ${found_ver:-unknown}." >&2
  echo "    Avoid running unpinned clang-format in hooks/formatting passes; install clang-format-${pinned_major} or check format on MM." >&2
  if [[ "$STRICT_CLANG_FORMAT" == "1" ]]; then
    return 1
  fi
  return 0
}

verify_worktree() {
  local wt="$1"
  if [[ ! -d "$wt" ]]; then
    echo "ERROR: worktree directory does not exist: $wt" >&2
    return 1
  fi

  local dirty
  dirty="$(git -C "$wt" status --short)"
  if [[ -n "$dirty" ]]; then
    echo "ERROR: worktree is not clean: $wt" >&2
    printf '%s\n' "$dirty" >&2
    return 1
  fi
  echo "[+] git status clean: $wt ($(git -C "$wt" rev-parse --abbrev-ref HEAD) @ $(git -C "$wt" rev-parse --short HEAD))"

  if [[ -f "$wt/.gitmodules" && "$INIT_SUBMODULES" == "1" ]]; then
    local uninit
    uninit="$(git -C "$wt" submodule status --recursive | grep '^-' || true)"
    if [[ -n "$uninit" ]]; then
      echo "ERROR: uninitialized submodules detected in $wt:" >&2
      printf '%s\n' "$uninit" >&2
      return 1
    fi
    echo "[+] submodules initialized ($(git -C "$wt" submodule status --recursive | wc -l | tr -d ' ') entries)"
  fi

  if [[ -x "$wt/scripts/remote/mm-test.sh" ]]; then
    echo "[+] remote test harness present: $wt/scripts/remote/mm-test.sh"
  else
    echo "[!] scripts/remote/mm-test.sh not found in $wt (expected for Rule 10 MM testing)" >&2
  fi

  check_clang_format "$wt"
}

if [[ -n "$CHECK_ONLY" ]]; then
  verify_worktree "$CHECK_ONLY"
  exit $?
fi

if [[ -z "$TOPIC" ]]; then
  echo "ERROR: <topic> is required (or pass --check-only <path>)" >&2
  usage >&2
  exit 2
fi

if [[ "$TOPIC" == *"/"* || "$TOPIC" == *".."* ]]; then
  echo "ERROR: topic must be a single directory name (no '/' or '..'): $TOPIC" >&2
  exit 2
fi

if [[ -z "$BRANCH_NAME" ]]; then
  BRANCH_NAME="$TOPIC"
fi

TARGET_WT="${WORKTREES_ROOT}/${TOPIC}"

if [[ ! -d "$YAZE_REPO/.git" && ! -f "$YAZE_REPO/.git" ]]; then
  echo "ERROR: yaze repo not found at $YAZE_REPO" >&2
  exit 1
fi

if ! git -C "$YAZE_REPO" rev-parse --verify "${BASE_REF}^{commit}" >/dev/null 2>&1; then
  echo "ERROR: base ref does not resolve to a commit in $YAZE_REPO: $BASE_REF" >&2
  exit 1
fi

if [[ -e "$TARGET_WT" ]]; then
  echo "ERROR: target worktree path already exists: $TARGET_WT" >&2
  exit 1
fi

BASE_SHA="$(git -C "$YAZE_REPO" rev-parse --short "${BASE_REF}^{commit}")"

if [[ "$DRY_RUN" == "1" ]]; then
  echo "[dry-run] mkdir -p \"$WORKTREES_ROOT\""
  echo "[dry-run] git -C \"$YAZE_REPO\" worktree add -b \"$BRANCH_NAME\" \"$TARGET_WT\" \"$BASE_REF\"  # ($BASE_SHA)"
  if [[ "$INIT_SUBMODULES" == "1" ]]; then
    echo "[dry-run] git -C \"$TARGET_WT\" -c protocol.file.allow=always submodule update --init --recursive"
  fi
  echo "[dry-run] verify clean git status, submodules, mm-test.sh, and .clang-format-version"
  exit 0
fi

mkdir -p "$WORKTREES_ROOT"

if git -C "$YAZE_REPO" show-ref --verify --quiet "refs/heads/${BRANCH_NAME}"; then
  echo "ERROR: branch already exists: $BRANCH_NAME (pick a fresh branch name per RETRO Change A)" >&2
  exit 1
fi

echo "[*] Creating yaze worktree $TARGET_WT on branch $BRANCH_NAME off $BASE_REF ($BASE_SHA)..."
git -C "$YAZE_REPO" worktree add -b "$BRANCH_NAME" "$TARGET_WT" "$BASE_REF"

if [[ "$INIT_SUBMODULES" == "1" && -f "$TARGET_WT/.gitmodules" ]]; then
  echo "[*] Initializing submodules with protocol.file.allow=always (RETRO Change F)..."
  # Use local reference cache from primary repo when available to avoid redundant network clones.
  if ! git -C "$TARGET_WT" -c protocol.file.allow=always submodule update --init --recursive --reference "$YAZE_REPO" 2>/dev/null; then
    git -C "$TARGET_WT" -c protocol.file.allow=always submodule update --init --recursive
  fi
fi

verify_worktree "$TARGET_WT"
echo "[+] Ready: $TARGET_WT"

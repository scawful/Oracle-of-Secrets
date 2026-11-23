#!/usr/bin/env bash
# Install Oracle of Secrets shared pre-commit mechanical gate into git common hooks dir
# so main checkout and every git worktree share it automatically.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
HOOK_MARKER="# Oracle of Secrets shared pre-commit mechanical gate"

HOOKS_DIR=""
DRY_RUN=0

usage() {
  echo "Usage: $(basename "$0") [--hooks-dir <path>] [--dry-run]" >&2
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --hooks-dir)
      HOOKS_DIR="${2:-}"
      shift 2
      ;;
    --dry-run)
      DRY_RUN=1
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "ERROR: unknown option: $1" >&2
      usage
      exit 2
      ;;
  esac
done

if [[ -z "$HOOKS_DIR" ]]; then
  COMMON_DIR="$(git -C "$REPO_ROOT" rev-parse --git-common-dir)"
  if [[ "$COMMON_DIR" != /* ]]; then
    COMMON_DIR="$(cd "$REPO_ROOT" && cd "$COMMON_DIR" && pwd)"
  fi
  HOOKS_DIR="$COMMON_DIR/hooks"
fi

TARGET_HOOK="$HOOKS_DIR/pre-commit"

if [[ "$DRY_RUN" == "1" ]]; then
  echo "[dry-run] Would install shared pre-commit hook at: $TARGET_HOOK"
  exit 0
fi

mkdir -p "$HOOKS_DIR"

if [[ -e "$TARGET_HOOK" || -L "$TARGET_HOOK" ]]; then
  if [[ -f "$TARGET_HOOK" ]] && grep -qF "$HOOK_MARKER" "$TARGET_HOOK" 2>/dev/null; then
    :
  else
    STAMP="$(date +"%Y%m%d-%H%M%S")"
    BACKUP_HOOK="${TARGET_HOOK}.backup.${STAMP}"
    mv "$TARGET_HOOK" "$BACKUP_HOOK"
    echo "[*] Backed up existing non-Oracle pre-commit hook to: $BACKUP_HOOK"
  fi
fi

cat > "$TARGET_HOOK" <<'SHIM'
#!/usr/bin/env bash
# Oracle of Secrets shared pre-commit mechanical gate (managed by Scripts/Build/install_git_hooks.sh)
set -euo pipefail

REPO_ROOT="$(git rev-parse --show-toplevel 2>/dev/null || true)"
if [[ -z "$REPO_ROOT" ]]; then
  exit 0
fi

GATE_SCRIPT="$REPO_ROOT/Scripts/Build/pre_commit_gate.py"
if [[ ! -f "$GATE_SCRIPT" ]]; then
  # Older branch / worktree before Mechanical Gate Pack landed: skip graphics-heavy gates cleanly.
  exit 0
fi

exec python3 "$GATE_SCRIPT" --staged --root "$REPO_ROOT"
SHIM

chmod 0755 "$TARGET_HOOK"
echo "[ok] Installed shared pre-commit gate hook: $TARGET_HOOK"

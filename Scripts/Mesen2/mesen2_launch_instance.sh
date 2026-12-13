#!/usr/bin/env bash
set -euo pipefail

usage() {
  cat <<'EOF'
Launch an isolated Mesen2 OOS instance (safe for multi-agent work).

USAGE:
  Scripts/Mesen2/mesen2_launch_instance.sh [options]

OPTIONS:
  --instance NAME        Instance name (default: <source>-<owner>)
  --owner NAME           Owner label for registry (default: $USER; used in default instance name)
  --title TITLE          Window title suffix (default: instance name)
  --source NAME          Agent source tag (default: agent; used in default instance name)
  --rom PATH             Exact cartridge file (default: verified gameplay selection)
  --check-rom            Check selection and exit before creating a profile
  --load-state PATH      Load a .mss save-state once the socket becomes ready
  --seed-project-states  Seed F-key slots from Roms/SaveStates/<rom-base>/ into isolated SaveStates (opt-in).
  --no-seed-project-states
                         Do not seed project slot files into isolated SaveStates.
  --no-state-set         (default) Do not copy any save-state “slot pack” into the isolated profile.
                         Use `mesen2_client.py load <path>` instead.
  --reuse                If socket already exists, do not launch; just print env
  --socket-force         Remove existing socket file (unsafe)
  --instance-guid GUID   Override MESEN2_INSTANCE_GUID for single-instance isolation
  --lua PATH             Lua script to load on launch
  --play-telemetry       Opt-in: attach Scripts/Lua/play_telemetry.lua via socket (JSONL event log)
  --no-play-telemetry    Disable play telemetry even if OOS_PLAY_TELEMETRY=1 is set
  --telemetry-dir PATH   Play telemetry JSONL output dir (default: <home>/telemetry)
  --telemetry-session ID Explicit play telemetry session ID (default: <instance>-<utc-ts>)
  --home PATH            MESEN2_HOME override (default: platform-specific isolated dir)
  --socket PATH          Socket path override (default: /tmp/mesen2-<instance>.sock)
  --app PATH             Mesen2 OOS.app path override
  --headless             Run without UI while the private socket and profile exist.
  --no-save-settings     Launch with --doNotSaveSettings
  --copy-settings        Seed settings.json/Input.xml from default profile (default)
  --copy-settings-force  Overwrite settings.json with seeded copy (repairs corrupt configs)
  --no-copy-settings     Skip seeding settings/input from default profile
  --copy-from PATH       Copy settings/input from a specific profile dir
  --allow-default-profile Allow using the default Mesen2 profile/home (unsafe)
  --no-register          Skip mesen2_registry claim
  -h, --help             Show help

ENV OUTPUT:
  The script prints export lines for MESEN2_HOME / MESEN2_SOCKET_PATH / MESEN2_INSTANCE / MESEN2_INSTANCE_GUID.
EOF
}

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "${SCRIPT_DIR}/../.." && pwd)"

INSTANCE=""
INSTANCE_SET=0
OWNER="${USER:-agent}"
TITLE=""
TITLE_DEFAULT=0
SOURCE="agent"
ROM_PATH=""
CHECK_ROM=0
STATE_SET="oos168x_current"
STATE_MANIFEST=""
NO_STATE_SET=1
STATE_ALLOW_PARTIAL=0
STATE_ALLOW_STALE=0
STATE_FORCE=0
SOCKET_FORCE=0
REUSE=0
HOME_DIR=""
HOME_DIR_SET=0
SOCKET_PATH=""
SOCKET_PATH_SET=0
APP_PATH="/Applications/Mesen2 OOS.app"
APP_SET=0
HEADLESS=0
NO_SAVE_SETTINGS=0
ALLOW_DEFAULT_PROFILE=0
REGISTER=1
LUA_SCRIPT=""
COPY_SETTINGS=1
COPY_SETTINGS_FORCE=0
COPY_FROM=""
SETTINGS_STATUS=""
INSTANCE_GUID=""
INSTANCE_GUID_SET=0
SEED_PROJECT_STATES=0
LOAD_STATE=""
PLAY_TELEMETRY="${OOS_PLAY_TELEMETRY:-0}"
TELEMETRY_DIR="${OOS_PLAY_TELEMETRY_DIR:-}"
TELEMETRY_SESSION="${OOS_PLAY_TELEMETRY_SESSION_ID:-}"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --instance) INSTANCE="$2"; INSTANCE_SET=1; shift 2 ;;
    --owner) OWNER="$2"; shift 2 ;;
    --title) TITLE="$2"; shift 2 ;;
    --source) SOURCE="$2"; shift 2 ;;
    --check-rom) CHECK_ROM=1; shift ;;
    --rom) ROM_PATH="$2"; shift 2 ;;
    --load-state) LOAD_STATE="$2"; shift 2 ;;
    --seed-project-states) SEED_PROJECT_STATES=1; shift ;;
    --no-seed-project-states) SEED_PROJECT_STATES=0; shift ;;
    --no-state-set) NO_STATE_SET=1; shift ;;
    --state-set) echo "Error: --state-set is deprecated; use mesen2_client.py load <path> instead." >&2; exit 2 ;;
    --state-manifest) echo "Error: --state-manifest is deprecated; use mesen2_client.py load <path> instead." >&2; exit 2 ;;
    --state-allow-partial) echo "Error: --state-allow-partial is deprecated." >&2; exit 2 ;;
    --state-allow-stale) echo "Error: --state-allow-stale is deprecated." >&2; exit 2 ;;
    --state-force) echo "Error: --state-force is deprecated." >&2; exit 2 ;;
    --allow-stale) echo "Error: --allow-stale is deprecated." >&2; exit 2 ;;
    --force) echo "Error: --force is deprecated." >&2; exit 2 ;;
    --reuse) REUSE=1; shift ;;
    --socket-force) SOCKET_FORCE=1; shift ;;
    --lua) LUA_SCRIPT="$2"; shift 2 ;;
    --play-telemetry) PLAY_TELEMETRY=1; shift ;;
    --no-play-telemetry) PLAY_TELEMETRY=0; shift ;;
    --telemetry-dir) TELEMETRY_DIR="$2"; shift 2 ;;
    --telemetry-session) TELEMETRY_SESSION="$2"; shift 2 ;;
    --home) HOME_DIR="$2"; HOME_DIR_SET=1; shift 2 ;;
    --socket) SOCKET_PATH="$2"; SOCKET_PATH_SET=1; shift 2 ;;
    --instance-guid) INSTANCE_GUID="$2"; INSTANCE_GUID_SET=1; shift 2 ;;
    --app) APP_PATH="$2"; APP_SET=1; shift 2 ;;
    --headless) HEADLESS=1; shift ;;
    --no-save-settings) NO_SAVE_SETTINGS=1; shift ;;
    --copy-settings) COPY_SETTINGS=1; shift ;;
    --copy-settings-force) COPY_SETTINGS=1; COPY_SETTINGS_FORCE=1; shift ;;
    --no-copy-settings) COPY_SETTINGS=0; shift ;;
    --copy-from) COPY_FROM="$2"; shift 2 ;;
    --allow-default-profile) ALLOW_DEFAULT_PROFILE=1; shift ;;
    --no-register) REGISTER=0; shift ;;
    -h|--help) usage; exit 0 ;;
    *) echo "Unknown arg: $1" >&2; usage; exit 1 ;;
  esac
done

case "${PLAY_TELEMETRY}" in
  1|true|TRUE|yes|YES) PLAY_TELEMETRY=1 ;;
  *) PLAY_TELEMETRY=0 ;;
esac

sanitize_instance() {
  local input="$1"
  input="${input// /_}"
  input="$(printf '%s' "$input" | tr -cs 'A-Za-z0-9._-' '_')"
  input="${input#_}"
  input="${input%_}"
  printf '%s' "$input"
}

if [[ "${INSTANCE_SET}" -eq 0 ]]; then
  default_instance="$(sanitize_instance "${SOURCE}-${OWNER}")"
  if [[ -z "${default_instance}" ]]; then
    default_instance="agent-$(date +%Y%m%d_%H%M%S)"
  fi
  INSTANCE="${default_instance}"
fi

if [[ -z "${TITLE}" ]]; then
  TITLE="${INSTANCE}"
  TITLE_DEFAULT=1
fi

resolve_rom_path() {
  local input="$1"
  if [[ -z "${input}" ]]; then
    echo ""
    return
  fi
  if [[ "${input}" == "~/"* ]]; then
    input="${HOME}/${input#~/}"
  fi
  if [[ "${input}" != /* ]]; then
    if [[ -e "${input}" ]]; then
      input="$(cd "$(dirname "${input}")" && pwd -P)/$(basename "${input}")"
    elif [[ -e "${ROOT_DIR}/${input}" ]]; then
      input="$(cd "${ROOT_DIR}/$(dirname "${input}")" && pwd -P)/$(basename "${input}")"
    fi
  fi
  echo "${input}"
}

validate_settings_json() {
  local settings_path="$1"
  python3 - "$settings_path" <<'PY'
import json
import sys
from pathlib import Path

path = Path(sys.argv[1])
try:
    data = json.loads(path.read_text(encoding="utf-8-sig"))
except Exception as exc:
    print(f"settings.json invalid: {exc}", file=sys.stderr)
    sys.exit(1)

if not isinstance(data, dict) or "Input" not in data or "Preferences" not in data:
    print("settings.json missing required keys (Input/Preferences)", file=sys.stderr)
    sys.exit(2)

sys.exit(0)
PY
}

# A LakeSnes-lane native session owns no Mesen slot: native_session.py would
# refuse to register the instance only after it was already running, leaving an
# unowned, unlocked Mesen outside the session's process group. Refuse first.
if [[ "${OOS_NATIVE_SESSION_LANE:-}" == "lakesnes" ]]; then
  echo "Error: refusing to launch Mesen2 inside a --lane lakesnes native session." >&2
  echo "Use --lane mesen for Mesen drivers, or drive LakeSnes in-process." >&2
  exit 2
fi

if [[ -z "${ROM_PATH}" ]]; then
  ROM_PATH="$(python3 "${ROOT_DIR}/Scripts/Agents/rom_guard.py" current)"
fi
ROM_PATH="$(resolve_rom_path "${ROM_PATH}")"
if [[ ! -f "${ROM_PATH}" ]]; then
  echo "Error: ROM not found: ${ROM_PATH}" >&2
  exit 1
fi

ROM_BASE="$(basename "${ROM_PATH}" | sed 's/\.[^.]*$//')"
if [[ "${ROM_BASE}" == *test* || "${ROM_BASE}" == "oos91x" || "${ROM_BASE}" =~ ^oos[0-9]+$ ]]; then
  echo "Error: refusing to launch editing ROM in Mesen2: ${ROM_PATH}" >&2
  echo "Use the patched ROM (e.g., Roms/oos168x.sfc)." >&2
  exit 1
fi

python3 "${ROOT_DIR}/Scripts/Agents/rom_guard.py" check --rom "${ROM_PATH}"
if [[ "${CHECK_ROM}" -eq 1 ]]; then
  exit 0
fi

# Inside `native_session.py run` a profile without --home lives in the run folder,
# so it is kept with the receipt and teardown can trim its runtime libraries;
# otherwise each run left a folder in Mesen2-instances (427 by 2026-11-24).
default_home_dir() {
  if [[ -n "${OOS_NATIVE_SESSION_RUN_DIR:-}" ]]; then
    printf '%s' "${OOS_NATIVE_SESSION_RUN_DIR}/mesen-homes/${INSTANCE}"
  elif [[ "$(uname -s)" == "Darwin" ]]; then
    printf '%s' "${HOME}/Library/Application Support/Mesen2-instances/${INSTANCE}"
  else
    printf '%s' "${HOME}/.config/Mesen2-instances/${INSTANCE}"
  fi
}

if [[ -z "${HOME_DIR}" ]]; then
  HOME_DIR="$(default_home_dir)"
fi

if [[ -z "${SOCKET_PATH}" ]]; then
  SOCKET_PATH="/tmp/mesen2-${INSTANCE}.sock"
fi

if [[ -S "${SOCKET_PATH}" ]]; then
  if [[ "${REUSE}" -eq 1 ]]; then
    python3 "${ROOT_DIR}/Scripts/Build/run_build_smoke.py" --verify-only --socket "${SOCKET_PATH}" --rom "${ROM_PATH}"
    echo "Socket already exists: ${SOCKET_PATH}"
    echo "Reusing existing instance."
  elif [[ "${SOCKET_FORCE}" -eq 1 ]]; then
    echo "Removing existing socket (unsafe): ${SOCKET_PATH}" >&2
    rm -f "${SOCKET_PATH}"
  else
    suffix="$(date +%Y%m%d_%H%M%S)"
    old_instance="${INSTANCE}"
    INSTANCE="${INSTANCE}-${suffix}"
    if [[ "${TITLE_DEFAULT}" -eq 1 ]]; then
      TITLE="${INSTANCE}"
    fi
    if [[ "${HOME_DIR_SET}" -eq 0 ]]; then
      HOME_DIR="$(default_home_dir)"
    fi
    if [[ "${SOCKET_PATH_SET}" -eq 0 ]]; then
      SOCKET_PATH="/tmp/mesen2-${INSTANCE}.sock"
    fi
    echo "Socket already exists for ${old_instance}; using ${INSTANCE} instead." >&2
  fi
fi

if [[ "${ALLOW_DEFAULT_PROFILE}" -eq 0 ]]; then
  case "${HOME_DIR}" in
    ${HOME}/Documents/Mesen2|${HOME}/Documents/Mesen2/*|\
    ${HOME}/Library/Application\ Support/Mesen2|${HOME}/Library/Application\ Support/Mesen2/*|\
    ${HOME}/.config/Mesen2|${HOME}/.config/Mesen2/*|\
    ${HOME}/.config/mesen2|${HOME}/.config/mesen2/*)
      echo "Error: refusing to use default Mesen2 profile: ${HOME_DIR}" >&2
      echo "Pass --allow-default-profile to override (unsafe)." >&2
      exit 2
      ;;
  esac
fi

mkdir -p "${HOME_DIR}/SaveStates" "${HOME_DIR}/Saves"

seed_project_states() {
  if [[ "${SEED_PROJECT_STATES}" -eq 0 ]]; then
    return
  fi

  local src_dir="${ROOT_DIR}/Roms/SaveStates/${ROM_BASE}"
  if [[ ! -d "${src_dir}" ]]; then
    return
  fi

  local copied=0
  local slot
  for slot in {1..12}; do
    local src="${src_dir}/${ROM_BASE}_${slot}.mss"
    local dst="${HOME_DIR}/SaveStates/${ROM_BASE}_${slot}.mss"
    if [[ -f "${src}" && ! -f "${dst}" ]]; then
      cp "${src}" "${dst}"
      copied=$((copied + 1))
    fi

    local meta_src meta_dst
    for meta_src in \
      "${src}.label" \
      "${src}.state.json" \
      "${src_dir}/${ROM_BASE}_${slot}.label.txt"; do
      if [[ -f "${meta_src}" ]]; then
        meta_dst="${HOME_DIR}/SaveStates/$(basename "${meta_src}")"
        [[ -f "${meta_dst}" ]] || cp "${meta_src}" "${meta_dst}"
      fi
    done
  done

  if [[ "${copied}" -gt 0 ]]; then
    echo "Seeded ${copied} project save-state slot(s) from ${src_dir}"
  fi
}

seed_project_states

resolve_or_generate_instance_guid() {
  local guid_path="${HOME_DIR}/instance_guid.txt"

  if [[ "${INSTANCE_GUID_SET}" -eq 1 ]]; then
    printf '%s' "${INSTANCE_GUID}" > "${guid_path}"
    echo "${INSTANCE_GUID}"
    return
  fi

  if [[ -f "${guid_path}" ]]; then
    # Reuse stable GUID for this instance home.
    local existing
    existing="$(cat "${guid_path}" 2>/dev/null | tr -d '[:space:]' || true)"
    if [[ -n "${existing}" ]]; then
      INSTANCE_GUID="${existing}"
      echo "${INSTANCE_GUID}"
      return
    fi
  fi

  # Generate a new GUID for this instance (prevents SingleInstance pipe collisions).
  INSTANCE_GUID="$(
    python3 - <<'PY'
import uuid
print(str(uuid.uuid4()).upper())
PY
  )"
  printf '%s' "${INSTANCE_GUID}" > "${guid_path}"
  echo "${INSTANCE_GUID}"
}

INSTANCE_GUID="$(resolve_or_generate_instance_guid)"

if [[ "${COPY_SETTINGS}" -eq 0 && ! -f "${HOME_DIR}/settings.json" ]]; then
  # A fresh MESEN2_HOME without settings.json made Mesen fall back to the
  # default profile (~/Documents/Mesen2): agent saves, states, recent-game and
  # CDL files landed in scawful's own profile (2026-09-26). Seed a settings file
  # even with --no-copy-settings; the source profile is only read.
  for candidate in \
    "${HOME}/Documents/Mesen2" \
    "${HOME}/Library/Application Support/Mesen2" \
    "${HOME}/.config/Mesen2"; do
    if [[ -f "${candidate}/settings.json" ]]; then
      cp "${candidate}/settings.json" "${HOME_DIR}/settings.json"
      echo "Seeded settings.json from ${candidate} so Mesen stays in ${HOME_DIR} (--no-copy-settings)"
      break
    fi
  done
fi

if [[ "${COPY_SETTINGS}" -eq 1 ]]; then
  SETTINGS_NEEDS_SEED=1
  if [[ -f "${HOME_DIR}/settings.json" ]]; then
    if validate_settings_json "${HOME_DIR}/settings.json"; then
      SETTINGS_NEEDS_SEED=0
    else
      ts="$(date +%Y%m%d_%H%M%S)"
      mv "${HOME_DIR}/settings.json" "${HOME_DIR}/settings.json.invalid-${ts}"
      SETTINGS_NEEDS_SEED=1
    fi
  fi
  if [[ "${COPY_SETTINGS_FORCE}" -eq 1 ]]; then
    SETTINGS_NEEDS_SEED=1
  fi

  if [[ -z "${COPY_FROM}" ]]; then
    for candidate in \
      "${HOME}/Documents/Mesen2" \
      "${HOME}/Library/Application Support/Mesen2" \
      "${HOME}/.config/Mesen2"; do
      if [[ -f "${candidate}/settings.json" ]]; then
        COPY_FROM="${candidate}"
        break
      fi
    done
  fi

  if [[ -n "${COPY_FROM}" ]]; then
    if [[ "${SETTINGS_NEEDS_SEED}" -eq 1 && -f "${COPY_FROM}/settings.json" ]]; then
      cp "${COPY_FROM}/settings.json" "${HOME_DIR}/settings.json"
      echo "Seeded settings.json from ${COPY_FROM} (source profile untouched)"
      SETTINGS_STATUS="seeded from ${COPY_FROM}"
    elif [[ "${SETTINGS_NEEDS_SEED}" -eq 1 ]]; then
      echo "Warning: settings.json not found at ${COPY_FROM} (input prefs may reset)." >&2
      SETTINGS_STATUS="missing source (input prefs may reset)"
    else
      SETTINGS_STATUS="existing config (reused profile)"
    fi
    if [[ -f "${COPY_FROM}/Input.xml" && ! -f "${HOME_DIR}/Input.xml" ]]; then
      cp "${COPY_FROM}/Input.xml" "${HOME_DIR}/Input.xml"
      echo "Seeded Input.xml from ${COPY_FROM}"
    fi
  else
    if [[ "${SETTINGS_NEEDS_SEED}" -eq 0 ]]; then
      SETTINGS_STATUS="existing config (reused profile)"
    else
      echo "Warning: no default Mesen2 profile found to seed settings/input." >&2
      SETTINGS_STATUS="missing source (input prefs may reset)"
    fi
  fi
else
  SETTINGS_STATUS="copy disabled"
fi

if [[ "${NO_STATE_SET}" -eq 0 ]]; then
  echo "Error: state-set copying is deprecated. Use mesen2_client.py load <path> after launch." >&2
  exit 2
fi

# Headless agent runs use the pinned copy (Scripts/Mesen2/mesen2_agent_runtime.py)
# so a running test never blocks an app install and the receipt names the build.
# OOS_MESEN_AGENT_APP overrides; --app always wins; GUI launches keep /Applications.
RUNTIME_NOTE="installed app"
if [[ "${APP_SET}" -eq 1 ]]; then
  RUNTIME_NOTE="--app"
fi
if [[ "${APP_SET}" -eq 0 && "${HEADLESS}" -eq 1 ]]; then
  if [[ -n "${OOS_MESEN_AGENT_APP:-}" ]]; then
    APP_PATH="${OOS_MESEN_AGENT_APP}"
    RUNTIME_NOTE="OOS_MESEN_AGENT_APP"
  else
    runtimes="${OOS_MESEN_RUNTIMES:-${HOME}/.local/share/mesen2-oos/runtimes}"
    if [[ -L "${runtimes}/current" && -d "${runtimes}/current/Mesen2 OOS.app" ]]; then
      APP_PATH="${runtimes}/$(readlink "${runtimes}/current")/Mesen2 OOS.app"
      RUNTIME_NOTE="pinned $(readlink "${runtimes}/current")"
    fi
  fi
fi

MESEN_BIN=""
if [[ -d "${APP_PATH}" ]]; then
  for candidate in \
    "${APP_PATH}/Contents/MacOS/Mesen2" \
    "${APP_PATH}/Contents/MacOS/Mesen" \
    "${APP_PATH}/Contents/MacOS/Mesen2 OOS"; do
    if [[ -x "${candidate}" ]]; then
      MESEN_BIN="${candidate}"
      break
    fi
  done
fi

if [[ -z "${MESEN_BIN}" ]]; then
  fallback_app="${HOME}/src/hobby/mesen2-oos/bin/osx-arm64/Release/osx-arm64/publish/Mesen2 OOS.app"
  if [[ -d "${fallback_app}" ]]; then
    for candidate in \
      "${fallback_app}/Contents/MacOS/Mesen2" \
      "${fallback_app}/Contents/MacOS/Mesen" \
      "${fallback_app}/Contents/MacOS/Mesen2 OOS"; do
      if [[ -x "${candidate}" ]]; then
        MESEN_BIN="${candidate}"
        APP_PATH="${fallback_app}"
        break
      fi
    done
  fi
fi

if [[ -z "${MESEN_BIN}" ]]; then
  echo "Error: Mesen2 OOS binary not found. Use --app to point at Mesen2 OOS.app." >&2
  exit 1
fi

export MESEN2_HOME="${HOME_DIR}"
export MESEN2_SOCKET_PATH="${SOCKET_PATH}"
export MESEN2_INSTANCE="${INSTANCE}"
export MESEN2_INSTANCE_GUID="${INSTANCE_GUID}"
export MESEN2_AGENT_TITLE="${TITLE}"
export MESEN2_AGENT_SOURCE="${SOURCE}"
export MESEN2_AGENT_ACTIVE=1

if [[ "${PLAY_TELEMETRY}" -eq 1 ]]; then
  if [[ -z "${TELEMETRY_DIR}" ]]; then
    TELEMETRY_DIR="${HOME_DIR}/telemetry"
  fi
  if [[ -z "${TELEMETRY_SESSION}" ]]; then
    TELEMETRY_SESSION="${INSTANCE}-$(date -u +%Y%m%dT%H%M%SZ)"
  fi
  mkdir -p "${TELEMETRY_DIR}"
  export OOS_PLAY_TELEMETRY=1
  export OOS_PLAY_TELEMETRY_DIR="${TELEMETRY_DIR}"
  export OOS_PLAY_TELEMETRY_SESSION_ID="${TELEMETRY_SESSION}"
fi

echo "==================================="
echo " Mesen2 OOS Isolated Instance"
echo "==================================="
echo "Instance: ${INSTANCE}"
echo "Owner:    ${OWNER}"
echo "Title:    ${TITLE}"
echo "Source:   ${SOURCE}"
echo "ROM:      ${ROM_PATH}"
echo "Settings: ${SETTINGS_STATUS}"
echo "Home:     ${HOME_DIR}"
echo "Socket:   ${SOCKET_PATH}"
echo "Binary:   ${MESEN_BIN}"
echo "Runtime:  ${RUNTIME_NOTE}"
echo "GUID:     ${MESEN2_INSTANCE_GUID}"
if [[ "${PLAY_TELEMETRY}" -eq 1 ]]; then
  echo "Telemetry: ${TELEMETRY_DIR} (session: ${TELEMETRY_SESSION})"
fi
echo "==================================="

launch_args=()
# On macOS, launching the app bundle via `open -n` is the most reliable way to
# spawn a separate instance. Some Mesen builds do not accept the legacy
# `--multiinstance/--instanceName` CLI args and will exit immediately.
if [[ "$(uname -s)" == "Darwin" ]]; then
  launch_args+=("${ROM_PATH}")
else
  launch_args+=("${ROM_PATH}" "--instanceName=${INSTANCE}" "--multiinstance")
fi
if [[ -n "${LUA_SCRIPT}" ]]; then
  launch_args+=("${LUA_SCRIPT}")
fi
if [[ "${HEADLESS}" -eq 1 ]]; then
  launch_args+=("--headless")
fi
if [[ "${NO_SAVE_SETTINGS}" -eq 1 ]]; then
  launch_args+=("--doNotSaveSettings")
fi

if [[ "${REUSE}" -eq 0 ]]; then
  LAUNCH_SINCE="$(date +%s)"
  if [[ "${HEADLESS}" -eq 1 ]]; then
    MESEN_PID="$(python3 "${SCRIPT_DIR}/headless_lifetime.py" "/tmp/mesen2_${INSTANCE}.log" "${MESEN_BIN}" "${launch_args[@]}")"
    echo "Headless PID: ${MESEN_PID}"
  elif command -v nohup >/dev/null 2>&1; then
    if [[ "$(uname -s)" == "Darwin" ]]; then
      # Launch the app bundle; it inherits our exported env (socket path, home).
      nohup open -n -a "${APP_PATH}" --args "${launch_args[@]}" >/tmp/mesen2_"${INSTANCE}".log 2>&1 &
    else
      nohup "${MESEN_BIN}" "${launch_args[@]}" >/tmp/mesen2_"${INSTANCE}".log 2>&1 &
    fi
  else
    if [[ "$(uname -s)" == "Darwin" ]]; then
      open -n -a "${APP_PATH}" --args "${launch_args[@]}" >/tmp/mesen2_"${INSTANCE}".log 2>&1 &
    else
      "${MESEN_BIN}" "${launch_args[@]}" >/tmp/mesen2_"${INSTANCE}".log 2>&1 &
    fi
  fi
  # Prevent SIGHUP from killing the background process when the shell exits.
  if [[ "${HEADLESS}" -eq 0 && -n "${BASH_VERSION:-}" ]]; then
    disown || true
  fi
  # Inside `Scripts/Agents/native_session.py run`, record this Mesen as owned
  # so the session stops it on exit, cancel or deadline.
  if [[ -n "${OOS_NATIVE_SESSION_REGISTRY:-}" ]]; then
    if ! python3 "${ROOT_DIR}/Scripts/Agents/native_session.py" register \
        --registry "${OOS_NATIVE_SESSION_REGISTRY}" --socket "${SOCKET_PATH}" \
        --since "${LAUNCH_SINCE}" --timeout 30; then
      echo "Native session: could not identify the launched Mesen yet; its socket is" \
        "recorded as pending and session teardown checks it again." >&2
      exit 1
    fi
  fi
fi

if [[ "${REGISTER}" -eq 1 ]]; then
  registry="${ROOT_DIR}/Scripts/Mesen2/mesen2_registry.py"
  if [[ -f "${registry}" ]]; then
    # wait briefly for socket
    for _ in {1..40}; do
      if [[ -S "${SOCKET_PATH}" ]]; then
        break
      fi
      sleep 0.25
    done
    python3 "${registry}" claim \
      --instance "${INSTANCE}" \
      --owner "${OWNER}" \
      --socket "${SOCKET_PATH}" \
      --rom "${ROM_PATH}" \
      --app-name "Mesen2 OOS" \
      --app-path "${APP_PATH}" \
      --active \
      --source "${SOURCE}" || true
  fi
fi

if [[ -n "${LOAD_STATE}" ]]; then
  if [[ ! -f "${LOAD_STATE}" ]]; then
    echo "Error: --load-state file not found: ${LOAD_STATE}" >&2
    exit 1
  fi
  for _ in {1..40}; do
    if [[ -S "${SOCKET_PATH}" ]]; then
      break
    fi
    sleep 0.25
  done
  if [[ -S "${SOCKET_PATH}" ]]; then
    python3 "${ROOT_DIR}/Scripts/Mesen2/mesen2_client.py" --socket "${SOCKET_PATH}" load "${LOAD_STATE}" || true
  else
    echo "Warning: socket ${SOCKET_PATH} did not appear; skipped --load-state ${LOAD_STATE}" >&2
  fi
fi

if [[ "${PLAY_TELEMETRY}" -eq 1 ]]; then
  for _ in {1..40}; do
    if [[ -S "${SOCKET_PATH}" ]]; then
      break
    fi
    sleep 0.25
  done
  if [[ -S "${SOCKET_PATH}" ]]; then
    python3 "${ROOT_DIR}/Scripts/QA/play_telemetry.py" attach \
      --socket "${SOCKET_PATH}" \
      --out-dir "${TELEMETRY_DIR}" \
      --session-id "${TELEMETRY_SESSION}" \
      --instance "${INSTANCE}" \
      --rom "${ROM_PATH}" \
      --source "${SOURCE}" || \
      echo "Warning: failed to attach play telemetry on ${SOCKET_PATH}" >&2
  else
    echo "Warning: socket ${SOCKET_PATH} did not appear; skipped --play-telemetry" >&2
  fi
fi

echo ""
echo "Exports:"
printf 'export MESEN2_HOME=%q\n' "${MESEN2_HOME}"
printf 'export MESEN2_SOCKET_PATH=%q\n' "${MESEN2_SOCKET_PATH}"
printf 'export MESEN2_INSTANCE=%q\n' "${MESEN2_INSTANCE}"
printf 'export MESEN2_INSTANCE_GUID=%q\n' "${MESEN2_INSTANCE_GUID}"
if [[ "${PLAY_TELEMETRY}" -eq 1 ]]; then
  printf 'export OOS_PLAY_TELEMETRY_DIR=%q\n' "${TELEMETRY_DIR}"
  printf 'export OOS_PLAY_TELEMETRY_SESSION_ID=%q\n' "${TELEMETRY_SESSION}"
fi
echo ""
echo "Verify:"
echo "  python3 ${ROOT_DIR}/Scripts/Mesen2/mesen2_client.py --socket \"${MESEN2_SOCKET_PATH}\" health"

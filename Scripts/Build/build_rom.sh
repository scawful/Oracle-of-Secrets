#!/bin/bash
set -euo pipefail

usage() {
  echo "Usage: $(basename "$0") <version> [asar_binary] [--reload] [--no-symbols] [--mesen-sync] [--skip-tests] [--fast-asm] [--asar=<path>] [--enable <csv>] [--disable <csv>] [--profile <defaults|release|all-on|all-off>] [--persist-flags] [--experimental-page-tile16] [--help]" >&2
  echo "Base ROM: OOS_BASE_ROM, then YAZE_PROJECT_ROM, then Roms/oos<version>.sfc." >&2
  echo "  An explicit base must match the active Yaze project ROM when both are set." >&2
  echo "  Backward compat: Roms/oos<version>_test2.sfc is used only when the standard base is absent." >&2
  echo "" >&2
  echo "Options:" >&2
  echo "  --fast-asm        Skip slow post-assembly generators (hooks_generation, hack_manifest, export_symbols) for local iteration; stamps build_mode=fast_asm in receipt." >&2
  echo "  --private-rom <in> --out <out>  Assemble isolated private copy without touching Roms/." >&2
  echo "" >&2
  echo "Feature flag overrides:" >&2
  echo "  --enable  <csv>   Comma-separated feature names to enable (e.g. water_gate_hooks, ENABLE_WATER_GATE_HOOKS)." >&2
  echo "  --disable <csv>   Comma-separated feature names to disable." >&2
  echo "  --profile <name>  Preset profile (defaults|release|all-on|all-off) applied before enable/disable lists." >&2
  echo "                    release = shipping build: defaults with beta1_temp_unlocks/debug_tools/rng_pin off." >&2
  echo "  --persist-flags   Keep the generated Config/feature_flags.asm (otherwise it is restored after build)." >&2
  echo "  --experimental-page-tile16  Explicit revision5 semantic Build; requires the selected Yaze project and managed export." >&2
  echo "Verification: OOS_REQUIRE_CHECKS=analysis,smoke,... requires named checks even when skipped/unavailable." >&2
  echo "  Names: flags,menu,overlap,bank_overlap,hooks,sprites,vram_layout,analysis,smoke,annotations." >&2
  echo "  OOS_ANALYZER=<path> selects an analyzer; OOS_TEST_SOCKET=<owned socket> enables exact-ROM current-state smoke." >&2
  echo "  Receipt: Roms/oos<version>x.build.json (override OOS_BUILD_RECEIPT)." >&2
  echo "  OOS_MANIFEST_OUTPUT selects only Roms/oos<version>x.manifest.json; default Roms/hack_manifest.json." >&2
  exit "${1:-1}"
}

if [[ "${1:-}" == "-h" || "${1:-}" == "--help" ]]; then
  usage 0
fi

if [[ $# -lt 1 ]]; then
  usage
fi

version="$1"
shift
if ! [[ "$version" =~ ^[0-9]+$ ]]; then
  echo "ERROR: version must be numeric" >&2
  exit 1
fi

reload=0
emit_symbols=1
mesen_sync=0
skip_tests=0
fast_asm=0
asar_bin="${ASAR_BIN:-asar}"
feat_enable=""
feat_disable=""
feat_profile="defaults"
persist_flags=0
experimental_page_tile16=0
private_rom_in=""
private_rom_out=""

while [[ $# -gt 0 ]]; do
  case $1 in
    -h|--help)
      usage 0
      ;;
    --private-rom)
      private_rom_in="${2:-}"
      shift 2
      ;;
    --out)
      private_rom_out="${2:-}"
      shift 2
      ;;
    --experimental-page-tile16)
      experimental_page_tile16=1
      shift
      ;;
    --reload)
      reload=1
      shift
      ;;
    --no-symbols)
      emit_symbols=0
      shift
      ;;
    --mesen-sync)
      mesen_sync=1
      shift
      ;;
    --skip-tests)
      skip_tests=1
      shift
      ;;
    --fast-asm)
      fast_asm=1
      shift
      ;;
    --enable)
      feat_enable="${2:-}"
      shift 2
      ;;
    --disable)
      feat_disable="${2:-}"
      shift 2
      ;;
    --profile)
      feat_profile="${2:-defaults}"
      shift 2
      ;;
    --persist-flags)
      persist_flags=1
      shift
      ;;
    --asar=*)
      asar_bin="${1#--asar=}"
      shift
      ;;
    *)
      asar_bin="$1"
      shift
      ;;
  esac
done

repo_root="$(cd "$(dirname "$0")/../.." && pwd)"
rom_dir="$repo_root/Roms"
artifact_dir="$rom_dir"
private_mode=0
if [[ -n "$private_rom_in" || -n "$private_rom_out" ]]; then
  if [[ -z "$private_rom_in" || -z "$private_rom_out" ]]; then
    echo "ERROR: --private-rom and --out must be supplied together" >&2
    exit 2
  fi
  case "$private_rom_out" in
    *".yazeproj"*|*"/Roms/"*|"$repo_root/Roms/"*)
      echo "ERROR: refusing to write --out into protected .yazeproj or Roms/: $private_rom_out" >&2
      exit 2
      ;;
  esac
  private_mode=1
fi
feature_flags_path="$repo_root/Config/feature_flags.asm"
if [[ "$private_mode" != "1" ]]; then
  mkdir -p "$rom_dir"
fi

# Optional: temporarily generate Config/feature_flags.asm for this build, then restore.
flags_modified=0
flags_backup=""
restore_flags() {
  if [[ "$flags_modified" != "1" ]]; then
    return 0
  fi
  if [[ "$persist_flags" == "1" ]]; then
    echo "[*] Persisting feature flags: $feature_flags_path"
    return 0
  fi
  if [[ -n "$flags_backup" && -f "$flags_backup" ]]; then
    cp -f "$flags_backup" "$feature_flags_path" || return $?
    rm -f "$flags_backup" || true
    echo "[*] Restored feature flags: $feature_flags_path"
  else
    rm -f "$feature_flags_path" || return $?
    echo "[*] Removed temporary feature flags: $feature_flags_path"
  fi
}


if [[ "$asar_bin" == "z3asm" ]]; then
  local_z3asm="$repo_root/../z3dk/build/src/z3asm/bin/z3asm"
  if [[ -x "$local_z3asm" ]]; then
    asar_bin="$local_z3asm"
  fi
fi

# ROM naming convention:
#   base_rom    = oos${version}.sfc    (unpatched base, the edit target)
#   patched_rom = oos${version}x.sfc   (Asar-patched output, test in emulator)
#
# Backward compat: oos${version}_test2.sfc is accepted when present (transitional
# name used during the ZSCustomOverworld v3 port). Standard is oos${version}.sfc.
default_base="$rom_dir/oos${version}.sfc"
legacy_base="$rom_dir/oos${version}_test2.sfc"
base_override="${OOS_BASE_ROM:-${YAZE_PROJECT_ROM:-}}"
if [[ "$private_mode" == "1" ]]; then
  base_rom="$private_rom_in"
  if [[ "$private_rom_out" != /* ]]; then
    private_rom_out="$(pwd -P)/$private_rom_out"
  fi
  mkdir -p "$(dirname "$private_rom_out")"
  patched_rom="$private_rom_out"
  artifact_dir="$(dirname "$patched_rom")"
  out_stem="${patched_rom%.sfc}"
  symbols_rel="${out_stem}.sym"
  symbols_path="${out_stem}.sym"
  mlb_rel="${out_stem}.mlb"
  mlb_path="${out_stem}.mlb"
  manifest_output="${OOS_MANIFEST_OUTPUT:-${out_stem}.manifest.json}"
  OOS_BUILD_RECEIPT="${OOS_BUILD_RECEIPT:-${patched_rom}.build.json}"
  export OOS_BUILD_RECEIPT
elif [[ -z "$base_override" ]]; then
  if [[ -f "$default_base" ]]; then
    base_rom="$default_base"
  elif [[ -f "$legacy_base" ]]; then
    base_rom="$legacy_base"
    echo "NOTE: Using legacy base ROM name $(basename "$legacy_base"). Rename to $(basename "$default_base") to adopt standard naming." >&2
  else
    base_rom="$default_base"
  fi
else
  base_rom="$base_override"
fi
if [[ "$private_mode" != "1" ]]; then
  patched_rom="$rom_dir/oos${version}x.sfc"
  symbols_rel="Roms/oos${version}x.sym"
  symbols_path="$rom_dir/oos${version}x.sym"
  mlb_rel="Roms/oos${version}x.mlb"
  mlb_path="$rom_dir/oos${version}x.mlb"
  manifest_output="$rom_dir/hack_manifest.json"
fi
hooks_json="${artifact_dir}/hooks.json"
sourcemap_path="${artifact_dir}/sourcemap.json"
if [[ -n "${OOS_MANIFEST_OUTPUT:-}" && "$private_mode" != "1" ]]; then
  # Check before receipt creation or source generation. The per-output artifact
  # must not overwrite policy, saved inputs, or another managed output.
  manifest_output="$(python3 - "$OOS_MANIFEST_OUTPUT" \
    "$rom_dir/oos${version}x.manifest.json" "$base_rom" "$patched_rom" \
    "$symbols_path" "$mlb_path" "$rom_dir/hack_manifest.json" \
    "$rom_dir/hooks.json" "$rom_dir/sourcemap.json" \
    "${OOS_BUILD_RECEIPT:-$rom_dir/oos${version}x.build.json}" \
    "${YAZE_PROJECT_FILE:-}" "${YAZE_NATIVE_SAVE_RECEIPT:-}" \
    "${YAZE_NATIVE_SAVE_CONTEXT:-}" <<'PY'
from pathlib import Path
import sys
try:
    requested, expected = map(Path, sys.argv[1:3])
    if expected.is_symlink() or requested.is_symlink() or requested.resolve() != expected.resolve():
        raise ValueError('OOS_MANIFEST_OUTPUT must be the per-output Roms/oos<version>x.manifest.json')
    if requested.exists() and (not requested.is_file() or requested.stat().st_nlink != 1):
        raise ValueError('OOS_MANIFEST_OUTPUT must be an unaliased regular file')
    if any(requested.resolve() == Path(value).resolve() for value in sys.argv[3:] if value):
        raise ValueError('OOS_MANIFEST_OUTPUT aliases an input or managed artifact')
    print(expected.resolve())
except (OSError, ValueError) as error:
    print(f'ERROR: {error}', file=sys.stderr)
    sys.exit(1)
PY
  )"
fi

source "$repo_root/Scripts/Build/build_checks.sh"
source "$repo_root/Scripts/Build/z3ed_locator.sh"
init_build_receipt
if [[ "$fast_asm" == "1" ]]; then
  echo "[*] Fast ASM mode (--fast-asm): skipping slow post-assembly generators."
  python3 - "$receipt_path" <<'PY'
import json
import os
import sys
import tempfile
from pathlib import Path

receipt_file = Path(sys.argv[1])
data = json.loads(receipt_file.read_text(encoding="utf-8"))
data["build_mode"] = "fast_asm"
tmp_path = None
try:
    with tempfile.NamedTemporaryFile(
        mode="w",
        encoding="utf-8",
        dir=receipt_file.parent,
        prefix=f".{receipt_file.name}.",
        delete=False,
    ) as handle:
        tmp_path = Path(handle.name)
        json.dump(data, handle, indent=2, sort_keys=True)
        handle.write("\n")
    os.replace(tmp_path, receipt_file)
finally:
    if tmp_path is not None:
        tmp_path.unlink(missing_ok=True)
PY
fi
current_stage="base_rom"

if [[ ! -f "$base_rom" ]]; then
  echo "ERROR: Base ROM not found: $base_rom" >&2
  exit 1
fi
if [[ "$base_rom" != /* ]]; then
  base_rom="$(cd "$(dirname "$base_rom")" && pwd -P)/$(basename "$base_rom")"
fi
if [[ -n "${OOS_BASE_ROM:-}" && -n "${YAZE_PROJECT_ROM:-}" &&
      ! "$base_rom" -ef "$YAZE_PROJECT_ROM" ]]; then
  echo "ERROR: OOS_BASE_ROM does not match the active Yaze project ROM; refusing to build a different source." >&2
  exit 1
fi

if [[ -f "$legacy_base" && "$base_rom" != "$legacy_base" ]]; then
  echo "NOTE: Ignoring legacy base ROM $legacy_base; using $base_rom" >&2
fi
if [[ "$base_rom" -ef "$patched_rom" ]]; then
  echo "ERROR: Base ROM and patched output refer to the same file; refusing to patch the edit target." >&2
  exit 1
fi
echo "Using base ROM: $base_rom"

if [[ "$feat_profile" == "release" && ( "$emit_symbols" != "1" || "$fast_asm" == "1" ) ]]; then
  echo "ERROR: --profile release is a shipping build; it cannot use --no-symbols or --fast-asm." >&2
  exit 1
fi

if [[ -n "$feat_enable" || -n "$feat_disable" || "$feat_profile" != "defaults" ]]; then
  if [[ -f "$feature_flags_path" ]]; then
    flags_backup="$(mktemp "$artifact_dir/.feature_flags_backup.XXXXXX")"
    cp -f "$feature_flags_path" "$flags_backup"
  fi
  flags_modified=1
  current_stage="feature_generation"
  python3 "$repo_root/Scripts/Build/set_feature_flags.py" \
    --macros "$repo_root/Util/macros.asm" \
    --output "$feature_flags_path" \
    --profile "$feat_profile" \
    --enable "$feat_enable" \
    --disable "$feat_disable"
fi


# Source sheets must match the selected editable base and tracked generated
# streams. Refuse a changed base sheet before replacing any prior build output.
check_source_sprite_sheets() {
  if [[ "${private_mode:-0}" != "1" && -n "${YAZE_PROJECT_FILE:-}" ]]; then
    python3 "$repo_root/Scripts/Build/authoring_bundle_build.py" \
      --project "$YAZE_PROJECT_FILE" --prepare-source-graphics --base-rom "$base_rom" || return $?
  fi
  python3 "$repo_root/Scripts/Generate/sheet_overrides.py" \
    --root "$repo_root" --base-rom "$base_rom" --rom-role editable_base --check --respect-flags
}
run_check source_sprite_sheets 1 check_source_sprite_sheets

# Prototype HUD icons preserve every unallocated tile in the editable base.
check_menu_icon_sheets() {
  local menu_args=(--root "$repo_root" --base-rom "$base_rom")
  if [[ -n "${YAZE_PROJECT_FILE:-}" && "${YAZE_PROJECT_CODE_FOLDER:-}" -ef "$repo_root" &&
        "${YAZE_PROJECT_ROM:-}" -ef "$base_rom" ]]; then
    # Build the saved pixels into the three derived HUD sheets of this project.
    python3 "$repo_root/Scripts/Generate/menu_icon_overrides.py" "${menu_args[@]}" || return $?
  fi
  python3 "$repo_root/Scripts/Generate/menu_icon_overrides.py" "${menu_args[@]}" --check
}
run_check menu_icon_sheets 1 check_menu_icon_sheets

# MC kit sheets: yaze page edits, hand-edit pins (kit_hand_edits.py) and the
# kit streams kits.asm includes must agree, so no generator output overrides a
# hand edit in the ROM.
check_wall_kit_sources() {
  if [[ -n "${YAZE_PROJECT_FILE:-}" && "${YAZE_PROJECT_CODE_FOLDER:-}" -ef "$repo_root" ]]; then
    # Pack yaze kit page saves whose sync did not run.
    python3 "$repo_root/Scripts/Generate/gen_wall_profiles.py" build >/dev/null || return $?
  fi
  python3 "$repo_root/Scripts/Generate/gen_wall_profiles.py" build --check
}
run_check wall_kit_sources 1 check_wall_kit_sources

# Audited dungeon BG overrides preserve every unallocated tile in the editable base.
run_check dungeon_bg_sheets 1 python3 "$repo_root/Scripts/Generate/dungeon_bg_overrides.py" \
  --root "$repo_root" --base-rom "$base_rom" --check

# Custom collision is editor-authored but source-owned. Fail before generating
# build inputs when the selected base ROM does not reproduce the tracked JSON.
echo "[*] Validating custom collision source contract..."
run_check collision_source 1 python3 "$repo_root/Scripts/Generate/validate_custom_collision_source.py" \
  --root "$repo_root" \
  --rom "$base_rom"

# Expanded messages are source-owned. Fail before generating any build inputs
# when the canonical bundle and tracked Asar include have drifted.
echo "[*] Validating expanded message source contract..."
run_check message_source 1 python3 "$repo_root/Scripts/Generate/validate_expanded_message_source.py" \
  --root "$repo_root"

# Reject 8-bit relative branch instructions with 4-6 hex digit literal targets
# (Asar silently truncates e.g. `BNE $06ED9F` into signed 8-bit `D0 9F`).
echo "[*] Validating ASM hygiene..."
run_check asm_hygiene 1 python3 "$repo_root/Scripts/Build/check_asm_hygiene.py" \
  --root "$repo_root"

# Overlays and engine/ASM consumers draw or match Tile16 IDs by number.
echo "[*] Validating overlay and engine Tile16 pins..."
run_check overlay_tile16 "$(check_required overlay_tile16 1)" python3 "$repo_root/Scripts/Build/check_overlay_tile16.py" \
  --rom "$base_rom"
run_check tile16_pins "$(check_required tile16_pins 1)" python3 "$repo_root/Scripts/Build/check_tile16_pins.py" \
  --rom "$base_rom"

# Subscreen/weather overlay Tile8 slot invariance (0x9F Rain Slot 7 0x5B, etc.)
# and OW building entrance dy=0 hood priority (P!=0000).
echo "[*] Validating overworld overlays and entrance door hoods..."
run_check overworld_overlay_and_doors 1 python3 "$repo_root/Scripts/Build/check_overworld_overlay_and_doors.py" \
  --root "$repo_root" --rom "$base_rom"

# Validate ROM-free graphics manifest, 3BPP/4BPP indices, wall-kit slots, OOSG layouts, and protected shared global sheets.
echo "[*] Validating VRAM and graphics layout..."
run_check vram_layout "$(check_required vram_layout 1)" python3 "$repo_root/Scripts/Build/check_vram_layout.py" \
  --root "$repo_root" --rom "$base_rom"

# Static Sprite-VRAM collision audit (indoor rooms + OW areas vs 4BPP NMI uploaders).
echo "[*] Validating Sprite-VRAM allocations..."
run_check sprite_vram_collisions 1 python3 "$repo_root/Scripts/Build/check_sprite_vram_collisions.py" \
  --root "$repo_root" --rom "$base_rom"

# Night p2 sprite-set snapshot must match the selected base ROM's Bank $09 pointers
# before assembly (prevents 10 opaque Asar assert failures on mismatched bases like oos168.sfc).
echo "[*] Validating night p2 sprite-set snapshot..."
run_check night_sprite_sets 1 python3 "$repo_root/Scripts/Generate/sync_sprite_sets_night_p2_vram.py" \
  --root "$repo_root" --rom "$base_rom" --check

current_stage="output_snapshot"
snapshot_build_outputs

# Native special-overworld data belongs to the editable ROM. The generated
# include contains constants only; initial data import is a separate operation.
native_build_args=(--build-cache "$repo_root/.cache")
if [[ "$experimental_page_tile16" == "1" ]]; then
  native_build_args+=(--experimental-page-tile16)
fi
if [[ -n "${YAZE_PROJECT_FILE:-}" ]]; then
  native_build_args+=(--project-context "$YAZE_PROJECT_FILE")
fi
# Without a located z3ed the stage fails with the checked locations above.
if native_z3ed="$(oos_find_z3ed "$repo_root")"; then
  native_build_args+=(--z3ed "$native_z3ed")
fi
run_check native_overworld_constants 1 python3 "$repo_root/Scripts/Build/lyra_native_loaders.py" \
  --rom "$base_rom" --constants "$repo_root/.cache/special_overworld_reader_constants.asm" \
  "${native_build_args[@]}"

# Keep water-gate runtime tables synced with the validated editor-authored base
# ROM. The tracked custom-collision source contract guarantees that marker
# tiles ($F5) are present there, so never implicitly reuse stale patched output.
# OOS_WATER_TABLE_ROM remains an explicit diagnostic override.
if [[ "${OOS_SKIP_WATER_TABLE_GEN:-0}" != "1" || "${OOS_SKIP_WATER_FILL_TABLE_GEN:-0}" != "1" ]]; then
  water_table_rom="${OOS_WATER_TABLE_ROM:-$base_rom}"
  if [[ "$water_table_rom" != /* ]]; then
    water_table_rom="$repo_root/$water_table_rom"
  fi
  if [[ ! -f "$water_table_rom" ]]; then
    echo "ERROR: Water-table source ROM not found: $water_table_rom" >&2
    exit 1
  fi
  receipt artifact --name water_source_rom --path "$water_table_rom"
  water_table_rom_arg="$water_table_rom"
  if [[ "$water_table_rom_arg" == "$repo_root/"* ]]; then
    water_table_rom_arg="${water_table_rom_arg#$repo_root/}"
  fi
fi

if [[ "${OOS_SKIP_WATER_TABLE_GEN:-0}" != "1" ]]; then
  echo "[*] Generating water-gate runtime tables from: $water_table_rom_arg"
  generate_water_gate_tables() {
    (
      cd "$repo_root"
      # Project Build and source-only Build share one saved-base producer. It
      # validates all typed Room25 contacts and stages states/runtime include
      # together; no manual export or stale source-state incbin is consumed.
      python3 "$repo_root/Scripts/Rooms/d4_water_rooms.py" --derive-saved \
        --root "$repo_root" --source "$water_table_rom_arg" \
        --output "$repo_root/Dungeons/generated" --z3ed "$native_z3ed"
    )
  }
  run_check water_tables 1 generate_water_gate_tables
else
  omit_check water_tables skipped 0 "OOS_SKIP_WATER_TABLE_GEN=1; tracked generated input retained"
fi

if [[ "${OOS_SKIP_WATER_FILL_TABLE_GEN:-0}" != "1" ]]; then
  echo "[*] Generating water-fill table from custom collision markers: $water_table_rom_arg"
  generate_water_fill_tables() {
    # Match effective !ENABLE_WATER_FILL_16BIT_COUNT in Config/feature_flags.asm (or Util/macros.asm fallback).
    local count_width="8"
    local flag_source="$feature_flags_path"
    if [[ ! -f "$flag_source" ]]; then
      flag_source="$repo_root/Util/macros.asm"
    fi
    if grep -Eq '^[[:space:]]*!ENABLE_WATER_FILL_16BIT_COUNT[[:space:]]*=[[:space:]]*1\b' "$flag_source" 2>/dev/null; then
      count_width="16"
    fi
    if [[ "${OOS_WATER_FILL_COUNT_WIDTH:-}" == "8" || "${OOS_WATER_FILL_COUNT_WIDTH:-}" == "16" ]]; then
      count_width="$OOS_WATER_FILL_COUNT_WIDTH"
    fi
    local water_fill_dest="$repo_root/Dungeons/generated/water_fill_table.asm"
    local water_fill_tmp=""
    water_fill_tmp="$(mktemp "${TMPDIR:-/tmp}/oos-water-fill.XXXXXX")" || return $?
    local gen_rc=0
    (
      cd "$repo_root"
      python3 "$repo_root/Scripts/Generate/generate_water_fill_table.py" \
        --rom "$water_table_rom_arg" \
        --count-width "$count_width" \
        --out-asm "$water_fill_tmp"
    ) || gen_rc=$?
    if [[ $gen_rc -ne 0 ]]; then
      rm -f "$water_fill_tmp"
      return "$gen_rc"
    fi
    if [[ ! -f "$water_fill_dest" ]] || ! cmp -s "$water_fill_tmp" "$water_fill_dest"; then
      mkdir -p "$(dirname "$water_fill_dest")"
      cp "$water_fill_tmp" "$water_fill_dest"
    fi
    rm -f "$water_fill_tmp"
  }
  run_check water_fill 1 generate_water_fill_tables
else
  omit_check water_fill skipped 0 "OOS_SKIP_WATER_FILL_TABLE_GEN=1; tracked generated input retained"
fi

run_check generated_contract 1 check_rom_derived_contract

echo "[*] Generating room-state table from Data/room_state.json"
generate_room_state_table() {
  python3 "$repo_root/Scripts/Generate/generate_room_state_table.py" \
    --input "$repo_root/Data/room_state.json" \
    --out-asm "$repo_root/Dungeons/generated/room_state_table.asm"
}
run_check room_state 1 generate_room_state_table

# Profile consistency is required by default; diagnostic opt-outs remain visible.
run_check flags "$(check_required flags "${OOS_FLAGS_FATAL:-1}")" \
  python3 "$repo_root/Scripts/Build/verify_feature_flags.py" --root "$repo_root" --strict

menu_required="$(check_required menu "${OOS_MENU_VALIDATE_FATAL:-1}")"
if [[ "${OOS_SKIP_MENU_VALIDATE:-0}" == "1" ]]; then
  # An explicit diagnostic skip may disable the default, never an explicit requirement.
  omit_check menu skipped "$(check_required menu "${OOS_MENU_VALIDATE_FATAL:-0}")" "OOS_SKIP_MENU_VALIDATE=1"
else
  z3ed_cli="$(oos_find_z3ed "$repo_root" 2>/dev/null || true)"
  if [[ -n "$z3ed_cli" ]] && command -v "$z3ed_cli" >/dev/null 2>&1; then
    receipt tool --name z3ed --path "$(command -v "$z3ed_cli")"
    menu_validate_args=(oracle-menu-validate --project "$repo_root")
    if [[ "${OOS_MENU_VALIDATE_STRICT:-0}" == "1" ]]; then menu_validate_args+=(--strict); fi
    run_check menu "$menu_required" "$z3ed_cli" "${menu_validate_args[@]}"
  else
    omit_check menu unavailable "$menu_required" "z3ed CLI not found"
  fi
fi

backup_root_default="$HOME/Documents/OracleOfSecrets/Roms"
backup_root="${OOS_BACKUP_ROOT:-$backup_root_default}"
if ! mkdir -p "$backup_root" 2>/dev/null; then
  # Some environments (including sandboxed agents) cannot write to $HOME/Documents.
  # Fall back to a repo-local archive directory so builds remain usable.
  backup_root="$rom_dir/_archives"
  mkdir -p "$backup_root"
  echo "WARNING: backup root not writable; using: $backup_root" >&2
else
  # Some environments can create the directory but disallow file writes.
  if ! tmpfile="$(mktemp "$backup_root/.writetest.XXXXXX" 2>/dev/null)"; then
    backup_root="$rom_dir/_archives"
    mkdir -p "$backup_root"
    echo "WARNING: backup root not writable; using: $backup_root" >&2
  else
    rm -f "$tmpfile" || true
  fi
fi

if [[ "$private_mode" != "1" && -f "$patched_rom" ]]; then
  timestamp="$(date +"%Y%m%d-%H%M%S")"
  backup_path="$backup_root/oos${version}x_${timestamp}.sfc"
  cp -p "$patched_rom" "$backup_path"
  echo "Archived: $backup_path"
fi

# GM-005: Sanity check — verify the custom collision region in the base ROM
# and the previously built patched ROM are still in sync.
#
# Correct workflow: edits are always made to oos<version>.sfc (the
# unpatched base ROM).  oos<version>x.sfc is build output only and is never
# edited directly.  This check catches the rare case where a tool (e.g. a
# mistargeted z3ed --write invocation) wrote to the patched ROM instead.
#
# Set OOS_ALLOW_EDIT_OVERWRITE=1 to bypass (use with caution).
current_stage="collision_overwrite_guard"
if [[ -f "$patched_rom" && -f "$base_rom" ]]; then
  if ! python3 - "$base_rom" "$patched_rom" << 'PY_GUARD'
import sys
COLLISION_START = 0x128090
COLLISION_END   = 0x12E000
base    = open(sys.argv[1], 'rb').read()
patched = open(sys.argv[2], 'rb').read()
if COLLISION_START >= min(len(base), len(patched)):
    sys.exit(0)  # region not present in at least one ROM — nothing to check
chunk_base    = base[COLLISION_START:min(COLLISION_END, len(base))]
chunk_patched = patched[COLLISION_START:min(COLLISION_END, len(patched))]
# Pad shorter chunk to equal length for byte-level comparison
maxlen = max(len(chunk_base), len(chunk_patched))
chunk_base    = chunk_base.ljust(maxlen, b'\x00')
chunk_patched = chunk_patched.ljust(maxlen, b'\x00')
sys.exit(0 if chunk_base == chunk_patched else 1)
PY_GUARD
  then
    echo "" >&2
    echo "WARNING (GM-005): Custom collision data in '$(basename "$patched_rom")' unexpectedly" >&2
    echo "  differs from '$(basename "$base_rom")'." >&2
    echo "  Edits should always target the base ROM ($(basename "$base_rom")); the patched" >&2
    echo "  ROM is build output only and should not be edited directly." >&2
    echo "  Something may have written to '$(basename "$patched_rom")' outside the build pipeline" >&2
    echo "  (e.g. a z3ed --write command pointed at the wrong ROM)." >&2
    echo "  Proceeding will discard whatever is in '$(basename "$patched_rom")' and rebuild from base." >&2
    echo "" >&2
    if [[ "${OOS_ALLOW_EDIT_OVERWRITE:-0}" != "1" ]]; then
      echo "ERROR: Aborting.  Investigate the divergence, then set OOS_ALLOW_EDIT_OVERWRITE=1 to override." >&2
      exit 1
    fi
    echo "WARNING: OOS_ALLOW_EDIT_OVERWRITE=1 — proceeding." >&2
  fi
fi

current_stage="assembler_available"
if ! resolved_asar_bin="$(command -v "$asar_bin")"; then
  echo "ERROR: assembler not found: $asar_bin" >&2
  exit 1
fi
if [[ "$resolved_asar_bin" != /* ]]; then
  resolved_asar_bin="$(cd "$(dirname "$resolved_asar_bin")" && pwd -P)/$(basename "$resolved_asar_bin")"
fi
asar_bin="$resolved_asar_bin"

receipt tool --name assembler --path "$(command -v "$asar_bin")"
receipt tool --name python --path "$(command -v python3)"

current_stage="prepare_output"
cp -f "$base_rom" "$patched_rom"

# Stamp Config/version.json into the in-game version line (message $C7) before
# assembly. z3asm records the final output ROM hash in hooks.json, so post-build
# stamping would invalidate the exact-span provenance used by the manifest.
if [[ "${OOS_SKIP_VERSION_STAMP:-0}" != "1" ]]; then
  run_check version_stamp 1 python3 "$repo_root/Scripts/Build/version_stamp.py" --rom "$patched_rom"
else
  omit_check version_stamp skipped 0 "OOS_SKIP_VERSION_STAMP=1"
fi

current_stage="source_snapshot"
receipt snapshot --phase pre_assembly

# z3asm writes hooks.json from the bytes it assembles (see z3dk docs/Z3DK_HOOKS.md).
hooks_json="${hooks_json:-$artifact_dir/hooks.json}"
sourcemap_path="${sourcemap_path:-$artifact_dir/sourcemap.json}"
assembler_emits=()
# Never accept symbols or hook metadata left by a prior build at these paths.
rm -f "$hooks_json" "$symbols_path" "$mlb_path" "$sourcemap_path"
current_stage="assembly"
if [[ "$asar_bin" == *"z3asm"* ]]; then
  assembler_emits+=("--emit=sourcemap:$sourcemap_path" "--emit=hooks:$hooks_json")
fi

# Assembler stdout is kept for the bank headroom check (pipefail keeps asar's exit).
assembly_log="$artifact_dir/oos${version}x.asm.log"
if [[ "$private_mode" == "1" ]]; then
  assembly_log="${patched_rom}.asm.log"
fi
rm -f "$assembly_log"
assemble_rom() {
  if [[ $emit_symbols -eq 1 ]]; then
    (
      cd "$repo_root"
      "$asar_bin" --symbols=wla --symbols-path="$symbols_path" ${assembler_emits[@]+"${assembler_emits[@]}"} Oracle_main.asm "$patched_rom"
    ) | tee "$assembly_log"
  else
    (
      cd "$repo_root"
      "$asar_bin" ${assembler_emits[@]+"${assembler_emits[@]}"} Oracle_main.asm "$patched_rom"
    ) | tee "$assembly_log"
  fi
}
run_check assembly 1 assemble_rom

# The saved source stays authoritative. Only a regenerated reader body may
# need new directory CRCs. Emit those as assembly input and reassemble the
# original source so the assembler owns the final checksum and hook identity.
if [[ -f "$repo_root/.cache/special_overworld_native_source.json" ]]; then
  run_check native_overworld_readers 1 python3 "$repo_root/Scripts/Build/lyra_native_loaders.py" \
    --rom "$base_rom" --seal-compiled "$patched_rom" \
    --symbols "$symbols_path" "${native_build_args[@]}"
  if [[ -f "$repo_root/.cache/binaries/special-overworld-directory.bin" ]]; then
    reassemble_native_rom() {
      cp -f "$base_rom" "$patched_rom"
      if [[ "${OOS_SKIP_VERSION_STAMP:-0}" != "1" ]]; then
        python3 "$repo_root/Scripts/Build/version_stamp.py" --rom "$patched_rom" || return $?
      fi
      assemble_rom
    }
    run_check native_overworld_reassembly 1 reassemble_native_rom
  fi
fi

# Catch old table/sidecar emission before publishing artifacts or a manifest.
# The existing output transaction restores the previous candidate on failure.
run_check native_overworld_preservation 1 python3 "$repo_root/Scripts/Build/lyra_native_loaders.py" \
  --rom "$base_rom" --compiled "$patched_rom" \
  --symbols "$symbols_path" "${native_build_args[@]}"

# Assembly installs the OOSV loader streams; the editable map check above cannot
# catch stale relocated Map32 references introduced by those assembled tables.
run_check compiled_overworld_overlay_and_doors 1 python3 "$repo_root/Scripts/Build/check_overworld_overlay_and_doors.py" \
  --root "$repo_root" --rom "$patched_rom"

# Source patches can change palette-set consumers after kits.asm's input-ROM
# assertions. Verify the final ROM before publishing its artifacts/manifest.
run_check wall_kit_palette_ownership 1 python3 "$repo_root/Scripts/Generate/gen_wall_profiles.py" \
  verify-rom --rom "$patched_rom"

# OOSG window rows are per world: a json row must not reach a map outside its
# claim in Data/graphics/window_sheet_claims.json (review 2026-12-02 F1).
run_check window_sheet_claims "$(check_required window_sheet_claims 1)" python3 \
  "$repo_root/Scripts/Validate/check_window_sheet_claims.py" --rom "$patched_rom"

# Sprite code banks $30-$32: warn below 512 B free, fail below 64 B.
# The summary line goes to the console and into the receipt check detail.
check_bank_headroom() {
  local summary code=0
  summary="$(python3 "$repo_root/Scripts/Build/bank_headroom.py" --log "$assembly_log")" || code=$?
  echo "[i] $summary"
  record_check bank_headroom "$([[ $code -eq 0 ]] && echo passed || echo failed)" 1 "$summary" "$code"
  if [[ $code -ne 0 ]]; then
    echo "[-] bank_headroom failed (exit $code; required=1)." >&2
    return "$code"
  fi
}
current_stage="bank_headroom"
check_bank_headroom

receipt artifact --name output_rom --path "$patched_rom"
if [[ "$emit_symbols" == "1" ]]; then
  receipt artifact --name symbols --path "$symbols_path"
fi

# Shipping builds: prove from the compiled ROM + .sym (not the flags file) that
# beta unlocks, debug tools and the RNG pin are not compiled in.
if [[ "$feat_profile" == "release" ]]; then
  current_stage="release_flags"
  run_check release_flags 1 python3 "$repo_root/Scripts/Build/check_release_flags.py" \
    --rom "$patched_rom" --sym "$symbols_path"
fi
# Asar metadata is rebuilt from the active include graph on every build.
if [[ "$fast_asm" == "1" ]]; then
  omit_check hooks_generation skipped "$(check_required hooks 0)" "fast_asm mode: skipped slow hooks_generation"
  if [[ -f "$hooks_json" ]]; then
    run_check hooks 1 python3 "$repo_root/Scripts/Validate/verify_hooks_json.py" \
      --root "$repo_root" --rom "$patched_rom" --hooks "$hooks_json" --identity-only
    receipt artifact --name hooks --path "$hooks_json"
  else
    omit_check hooks skipped "$(check_required hooks 0)" "fast_asm mode: hooks.json skipped with hooks_generation"
  fi
else
  if [[ "$asar_bin" != *"z3asm"* ]]; then
    run_check hooks_generation 1 python3 "$repo_root/Scripts/Generate/generate_hooks_json.py" \
      --root "$repo_root" --output "$hooks_json" --rom "$patched_rom"
  fi
  run_check hooks 1 python3 "$repo_root/Scripts/Validate/verify_hooks_json.py" \
    --root "$repo_root" --rom "$patched_rom" --hooks "$hooks_json" --identity-only
  receipt artifact --name hooks --path "$hooks_json"
fi
echo "Assembled patched ROM: $patched_rom"

# Refresh the ignored Yaze integration manifest from the exact source and ROM
# that produced this build. Fail closed so source-sync never opens against a
# missing or stale allocation contract.
if [[ "$fast_asm" == "1" ]]; then
  omit_check manifest skipped 0 "fast_asm mode: skipped slow generate_hack_manifest.py"
else
  echo "[*] Generating Yaze hack manifest..."
  manifest_args=(
    --root "$repo_root"
    --output "$manifest_output"
    --dev-rom "$base_rom"
    --rom "$patched_rom"
  )
  if [[ "$experimental_page_tile16" == "1" ]]; then
    manifest_args+=(--experimental-page-tile16)
  fi
  if [[ -n "${OOS_MANIFEST_ROOT:-}" ]]; then
    manifest_root="$OOS_MANIFEST_ROOT"
    if [[ "$manifest_root" != /* ]]; then
      manifest_root="$(cd "$manifest_root" && pwd -P)"
    fi
    manifest_args+=(--manifest-root "$manifest_root")
  fi
  # z3asm: exact spans from the hooks.json this build just emitted; the
  # generator rejects it unless its recorded ROM hash matches $patched_rom.
  # asar: explicit source-scan fallback with estimated sizes.
  # Legacy SHA-1-only z3asm metadata passes the identity gate above, but the
  # exact-span manifest contract requires SHA-256. Its fallback remains explicitly
  # estimated. Missing or mismatched digests have already failed closed.
  if [[ "$asar_bin" == *"z3asm"* ]] &&
    python3 -c 'import json,re,sys; value=json.load(open(sys.argv[1])).get("rom",{}).get("sha256"); sys.exit(0 if isinstance(value,str) and re.fullmatch(r"[0-9a-f]{64}",value) else 1)' "$hooks_json"
  then
    manifest_hook_args=(--hooks "$hooks_json")
  else
    if [[ "$asar_bin" == *"z3asm"* ]]; then
      echo "[-] z3asm hooks.json has validated legacy SHA-1 but no SHA-256; using estimated source-scan manifest fallback." >&2
    fi
    manifest_hook_args=(--hook-source python-scan)
  fi
  run_check manifest 1 python3 "$repo_root/Scripts/Generate/generate_hack_manifest.py" \
    "${manifest_args[@]}" \
    "${manifest_hook_args[@]}"

  receipt artifact --name manifest --path "$manifest_output"
fi

# Export symbols for yaze + Mesen2.
if [[ "$fast_asm" == "1" ]]; then
  omit_check symbol_export skipped 0 "fast_asm mode: skipped slow export_symbols.py"
elif [[ $emit_symbols -eq 1 && -f "$symbols_path" ]]; then
  export_args=("$symbols_path" "-o" "$mlb_path" "--rom-name" "oos${version}x" "--filter" "oracle")
  if [[ $mesen_sync -eq 1 ]]; then
    export_args+=("--sync")
  fi
  run_check symbol_export 1 python3 "$repo_root/Scripts/Generate/export_symbols.py" "${export_args[@]}"
  receipt artifact --name mlb --path "$mlb_path"
fi

# Run ZScream overlap check
if [[ $emit_symbols -eq 1 ]]; then
  run_check overlap 1 python3 "$repo_root/Scripts/Build/check_zscream_overlap.py" --symbols "$symbols_path"
  run_check bank_overlap 1 python3 "$repo_root/Scripts/Build/check_bank_overlap.py" --symbols "$symbols_path"
  run_check org_overlap 1 python3 "$repo_root/Scripts/Build/check_org_overlap.py" --symbols "$symbols_path"
  run_check rom_pack_overlap 1 python3 "$repo_root/Scripts/Build/check_rom_pack_overlap.py" \
    --rom "$patched_rom" --base-rom "$base_rom" --symbols "$symbols_path" --root "$repo_root"
else
  omit_check overlap skipped "$(check_required overlap 0)" "--no-symbols requested; no fresh emission map"
  omit_check bank_overlap skipped "$(check_required bank_overlap 0)" "--no-symbols requested; no fresh emission map"
  omit_check org_overlap skipped "$(check_required org_overlap 0)" "--no-symbols requested; no fresh emission map"
  omit_check rom_pack_overlap skipped "$(check_required rom_pack_overlap 0)" "--no-symbols requested; no fresh emission map"
fi

# Verify built-vs-base diffs inside yaze-owned tables stay on the explicit allowlist
# and live Map16 boat tiles match Data/overworld/kalyxo_boat_placements.asm.
if [[ "$fast_asm" == "1" ]]; then
  omit_check yaze_owned_writes skipped "$(check_required yaze_owned_writes 0)" "fast_asm mode: skipped manifest-backed yaze_owned_writes check"
else
  yaze_write_args=(
    --base-rom "$base_rom"
    --rom "$patched_rom"
    --manifest "$manifest_output"
    --root "$repo_root"
  )
  if [[ $emit_symbols -eq 1 && -f "$symbols_path" ]]; then
    yaze_write_args+=(--symbols "$symbols_path")
  fi
  run_check yaze_owned_writes 1 python3 "$repo_root/Scripts/Build/check_yaze_owned_writes.py" \
    "${yaze_write_args[@]}"
fi

# Generate annotations.json if requested (ASM @watch/@assert tags)
if [[ "${OOS_GENERATE_ANNOTATIONS:-0}" == "1" || "$(check_required annotations 0)" == "1" ]]; then
  annotations_out="$repo_root/.cache/annotations.json"
  run_check annotations 1 python3 "$repo_root/Scripts/Generate/generate_annotations.py" --root "$repo_root" --out "$annotations_out"
  receipt artifact --name annotations --path "$annotations_out"
fi

# Room headers, shared spritesets and runtime uploaders all affect the final art.
# Surface existing content conflicts on ordinary builds. Release lanes can gate
# the same findings with OOS_REQUIRE_CHECKS=dungeon_sprite_art.
run_check dungeon_sprite_art "$(check_required dungeon_sprite_art 0)" python3 \
  "$repo_root/Scripts/Build/check_sprite_sheet_compat.py" --rom "$patched_rom" --check-dungeon-art

# Named, non-required checks (L347). Each one reports on every build and only
# gates when a lane opts in, e.g. OOS_REQUIRE_CHECKS=sprite_sheet_ratchet.
sprite_sheet_baseline="$repo_root/Tests/baselines/sprite_sheet/baseline.json"
if [[ -f "$sprite_sheet_baseline" ]]; then
  run_check sprite_sheet_ratchet "$(check_required sprite_sheet_ratchet 0)" python3 \
    "$repo_root/Scripts/Build/check_sprite_sheet_compat.py" --rom "$patched_rom" \
    --baseline "$sprite_sheet_baseline"
fi
if [[ -f "$repo_root/Scripts/Agents/rule_ledger.py" ]]; then
  run_check rule_ledger "$(check_required rule_ledger 0)" python3 \
    "$repo_root/Scripts/Agents/rule_ledger.py" check --strict
fi
if [[ -f "$repo_root/Scripts/QA/tests/test_savestate_guard.py" ]]; then
  run_savestate_guard_suites() {
    (cd "$repo_root" && python3 -m unittest \
      Scripts/QA/tests/test_savestate_guard.py \
      Scripts/QA/tests/test_savestate_guard_loaders.py)
  }
  run_check savestate_guard "$(check_required savestate_guard 0)" run_savestate_guard_suites
fi

validate_on_build="${OOS_VALIDATE_ON_BUILD:-0}"
if [[ "$asar_bin" != *"z3asm"* && ( "${OOS_VALIDATE_HOOKS:-0}" == "1" || "$validate_on_build" == "1" ) ]]; then
  run_check hooks_source 1 python3 "$repo_root/Scripts/Validate/verify_hooks_json.py" \
    --root "$repo_root" --rom "$patched_rom" --hooks "$hooks_json"
fi
if [[ "${OOS_VALIDATE_SPRITES:-0}" == "1" || "$validate_on_build" == "1" || "$(check_required sprites 0)" == "1" ]]; then
  sprite_validate_args=("$repo_root/Scripts/Validate/validate_sprite_registry.py")
  if [[ "${OOS_VALIDATE_SPRITES_STRICT:-0}" == "1" ]]; then sprite_validate_args+=(--strict); fi
  run_check sprites 1 python3 "${sprite_validate_args[@]}"
fi

analysis_required="$(check_required analysis "${OOS_ANALYSIS_FATAL:-0}")"
analyzer_script="${OOS_ANALYZER:-}"
if [[ -z "$analyzer_script" ]]; then
  for candidate in "$repo_root/../z3dk/scripts/oracle_analyzer.py" "$repo_root/../z3dk/scripts/static_analyzer.py"; do
    if [[ -f "$candidate" ]]; then analyzer_script="$candidate"; break; fi
  done
fi
if [[ "${SKIP_ANALYSIS:-0}" == "1" ]]; then
  omit_check analysis skipped "$analysis_required" "SKIP_ANALYSIS=1"
elif [[ -z "$analyzer_script" || ! -f "$analyzer_script" ]]; then
  omit_check analysis unavailable "$analysis_required" "Analyzer missing; set OOS_ANALYZER explicitly in isolated copies"
elif [[ "$emit_symbols" != "1" || ! -f "$symbols_path" ]]; then
  omit_check analysis unavailable "$analysis_required" "Fresh symbols required; --no-symbols cannot use another build's symbols"
else
  receipt tool --name analyzer --path "$analyzer_script"
  if [[ "$analyzer_script" != /* ]]; then
    analyzer_script="$(cd "$(dirname "$analyzer_script")" && pwd -P)/$(basename "$analyzer_script")"
  fi
  lint_args=("$patched_rom" --hooks "$hooks_json")
  if [[ "$analyzer_script" == *"oracle_analyzer"* ]]; then
    lint_args+=(--sym "$symbols_path" --check-hooks --find-mx --find-width-imbalance --check-abi --check-sprite-tables --check-phb-plb --check-jsl-targets --check-rtl-rts)
    analyzer_help="$(python3 "$analyzer_script" --help 2>&1 || true)"
    if [[ -f "$sourcemap_path" ]] && printf '%s\n' "$analyzer_help" | grep -q -- '--sourcemap'; then
      lint_args+=(--sourcemap "$sourcemap_path")
    fi
    analysis_baseline="${OOS_ANALYSIS_BASELINE:-}"
    if [[ -z "$analysis_baseline" && -f "$repo_root/Config/analysis_baseline.json" ]]; then
      analysis_baseline="$repo_root/Config/analysis_baseline.json"
    fi
    if [[ -n "$analysis_baseline" && -f "$analysis_baseline" ]] && printf '%s\n' "$analyzer_help" | grep -q -- '--write-baseline'; then
      lint_args+=(--baseline "$analysis_baseline")
    fi
    if [[ "${OOS_LINT_STRICT:-0}" == "1" ]]; then lint_args+=(--strict); fi
  fi
  run_analyzer() {
    (
      cd "$repo_root"
      python3 "$analyzer_script" "${lint_args[@]}"
    )
  }
  run_check analysis "$analysis_required" run_analyzer
fi

# Runtime checks only use an explicitly selected endpoint and the exact ROM.
smoke_required="$(check_required smoke "${OOS_TEST_REQUIRE_EMULATOR:-0}")"
if [[ "$skip_tests" == "1" || "${SKIP_TESTS:-0}" == "1" ]]; then
  omit_check smoke skipped "$smoke_required" "skip-tests requested"
elif [[ -z "${OOS_TEST_SOCKET:-}" ]]; then
  omit_check smoke unavailable "$smoke_required" "No OOS_TEST_SOCKET; no emulator autodiscovery attempted"
else
  current_stage="smoke"
  smoke_report="${artifact_dir}/oos${version}x.smoke.json"
  if [[ "$private_mode" == "1" ]]; then smoke_report="${patched_rom}.smoke.json"; fi
  if python3 "$repo_root/Scripts/Build/run_build_smoke.py" --rom "$patched_rom" --socket "$OOS_TEST_SOCKET" > "$smoke_report"; then
    receipt artifact --name smoke_report --path "$smoke_report"
    cat "$smoke_report"
    record_check smoke passed "$smoke_required" "Exact ROM identity verified before and after current-state smoke"
  else
    smoke_exit=$?
    receipt artifact --name smoke_report --path "$smoke_report"
    cat "$smoke_report"
    if [[ "$smoke_exit" == "2" ]]; then
      omit_check smoke unavailable "$smoke_required" "Explicit smoke endpoint/backend unavailable"
    else
      record_check smoke failed 1 "Smoke failed or exact ROM identity could not be established" "$smoke_exit"
      exit "$smoke_exit"
    fi
  fi
fi

if [[ $reload -eq 1 ]]; then
  # Legacy --reload means reset, not loading a different ROM. Require the same
  # explicit, non-protected endpoint and current artifact before any command.
  if [[ -z "${OOS_TEST_SOCKET:-}" ]]; then
    omit_check reload unavailable 1 "--reload requires OOS_TEST_SOCKET; no autodiscovery attempted"
  fi
  reload_report="${artifact_dir}/oos${version}x.reload-identity.json"
  if [[ "$private_mode" == "1" ]]; then reload_report="${patched_rom}.reload-identity.json"; fi
  current_stage="reload_identity"
  if python3 "$repo_root/Scripts/Build/run_build_smoke.py" --rom "$patched_rom" --socket "$OOS_TEST_SOCKET" --verify-only > "$reload_report"; then
    receipt artifact --name reload_identity --path "$reload_report"
    record_check reload_identity passed 1 "Explicit endpoint already runs the exact artifact"
  else
    reload_exit=$?
    receipt artifact --name reload_identity --path "$reload_report"
    cat "$reload_report"
    record_check reload_identity failed 1 "Reset refused: exact endpoint identity not established" "$reload_exit"
    exit "$reload_exit"
  fi
  run_check reload 1 env MESEN_AUTO_FOCUS=0 MESEN_AUTO_UNSTASH=0 MESEN_AUTO_STASH=0 MESEN_STASH_ON_FAIL=0 \
    python3 "$repo_root/Scripts/Mesen2/mesen2_client.py" --socket "$OOS_TEST_SOCKET" reset
fi

current_stage="complete"

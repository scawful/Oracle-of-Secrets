# Build-stage policy shared by build_rom.sh and its subprocess fixtures.
# Sourced after paths and restore_flags have been defined; does not run checks.

receipt_tool="$repo_root/Scripts/Build/build_receipt.py"
receipt_path="${OOS_BUILD_RECEIPT:-$rom_dir/oos${version}x.build.json}"
required_checks="${OOS_REQUIRE_CHECKS:-}"
current_stage="preflight"
receipt_started=0
build_output_backup=""
build_output_transaction=0
build_output_paths=()
build_output_existed=()

receipt() {
  python3 "$receipt_tool" "$1" --receipt "$receipt_path" "${@:2}"
}

check_required() {
  case ",$required_checks," in
    *,"$1",*) printf '1' ;;
    *) printf '%s' "$2" ;;
  esac
}

record_check() {
  receipt check --name "$1" --status "$2" --required "$3" --detail "$4" --exit-code "${5:-0}"
}

run_check() {
  local name="$1" required="$2" code=0
  shift 2
  current_stage="$name"
  if "$@"; then
    record_check "$name" passed "$required" "Command completed successfully"
  else
    code=$?
    record_check "$name" failed "$required" "Command returned $code" "$code"
    echo "[-] $name failed (exit $code; required=$required)." >&2
    if [[ "$required" == "1" ]]; then return "$code"; fi
  fi
}

omit_check() {
  local name="$1" status="$2" required="$3" detail="$4"
  current_stage="$name"
  record_check "$name" "$status" "$required" "$detail"
  echo "[-] $name: $status ($detail; required=$required)." >&2
  if [[ "$required" == "1" ]]; then return 1; fi
}

snapshot_build_outputs() {
  # Only derived files belong to this transaction. Keep the base ROM, authored
  # source, receipt and diagnostic reports outside it.
  build_output_paths=(
    "$patched_rom" "$symbols_path" "$mlb_path"
    "${hooks_json:-$rom_dir/hooks.json}" "${manifest_output:-$rom_dir/hack_manifest.json}" "${sourcemap_path:-$rom_dir/sourcemap.json}"
    "$repo_root/.cache/annotations.json"
    "$repo_root/.cache/special_overworld_reader_constants.asm"
    "$repo_root/.cache/special_overworld_native_source.json"
    "$repo_root/.cache/special_overworld_native_data.asm"
    "$repo_root/.cache/binaries/resident-atlas.bin"
    "$repo_root/.cache/binaries/special-overworld-directory.bin"
    "$repo_root/Dungeons/generated/water_gate_runtime_tables.asm"
    "$repo_root/Dungeons/generated/water_fill_table.asm"
    "$repo_root/Dungeons/generated/d4_water/25-low.bin"
    "$repo_root/Dungeons/generated/d4_water/25-high.bin"
    "$repo_root/Dungeons/generated/d4_water/25-low-collision.bin"
    "$repo_root/Dungeons/generated/d4_water/25-high-collision.bin"
  )
  local path index
  for path in "${build_output_paths[@]}"; do
    if [[ -L "$path" || ( -e "$path" && ! -f "$path" ) ]]; then
      echo "ERROR: Managed build output must be a regular file: $path" >&2
      return 1
    fi
  done
  build_output_backup="$(mktemp -d "${artifact_dir:-$rom_dir}/.build-outputs.XXXXXX")" || return $?
  for index in "${!build_output_paths[@]}"; do
    path="${build_output_paths[$index]}"
    if [[ -f "$path" ]]; then
      cp -p "$path" "$build_output_backup/$index" || return $?
      build_output_existed+=(1)
    else
      build_output_existed+=(0)
    fi
  done
  build_output_transaction=1
}

restore_build_outputs() {
  local path index temporary code=0
  for index in "${!build_output_paths[@]}"; do
    path="${build_output_paths[$index]}"
    if [[ "${build_output_existed[$index]}" == "1" ]]; then
      if [[ -d "$path" && ! -L "$path" ]]; then
        echo "ERROR: Cannot restore a file over an output directory: $path" >&2
        code=1
        continue
      fi
      if [[ -L "$path" ]]; then
        rm -f "$path" || { code=1; continue; }
      fi
      # Replace the file only after its complete prior contents are available.
      # In particular, do not follow a link created at an output path mid-build.
      temporary="$(mktemp "${path}.restore.XXXXXX")" || { code=1; continue; }
      if ! cp -p "$build_output_backup/$index" "$temporary" ||
         ! mv -f "$temporary" "$path"; then
        rm -f "$temporary"
        code=1
      fi
    elif ! rm -f "$path"; then
      code=1
    fi
  done
  return "$code"
}

# Tracked includes the build regenerates from the base ROM. Their room rows
# follow the ROM (scawful edits it live), so a successful build restores the
# tracked copy and the checkout stays clean. Only a content-contract change
# (Scripts/Build/generated_contract.py) fails the build; set
# OOS_ACCEPT_GENERATED_CONTRACT=1 to keep the regenerated file for a commit.
rom_derived_includes=()
rom_derived_loaded=0
rom_derived_kept=0

_load_rom_derived_includes() {
  local contract_tool="$repo_root/Scripts/Build/generated_contract.py"
  local listed rel
  if [[ "$rom_derived_loaded" == "1" ]]; then
    return 0
  fi
  if [[ ! -f "$contract_tool" ]]; then
    echo "ERROR: missing ROM-derived contract tool: $contract_tool" >&2
    return 1
  fi
  listed="$(python3 "$contract_tool" list)" || return $?
  rom_derived_includes=()
  while IFS= read -r rel; do
    [[ -n "$rel" ]] || continue
    rom_derived_includes+=("$repo_root/$rel")
  done <<< "$listed"
  rom_derived_loaded=1
  return 0
}

_build_output_index() {
  local index
  for index in "${!build_output_paths[@]}"; do
    if [[ "${build_output_paths[$index]}" == "$1" ]]; then printf '%s' "$index"; return 0; fi
  done
  return 1
}

check_rom_derived_contract() {
  local path index code=0
  _load_rom_derived_includes || return $?
  [[ "${#rom_derived_includes[@]}" -gt 0 ]] || return 0
  for path in "${rom_derived_includes[@]}"; do
    index="$(_build_output_index "$path")" || continue
    [[ "${build_output_existed[$index]}" == "1" && -f "$path" ]] || continue
    receipt artifact --name "assembled_$(basename "$path" .asm)" --path "$path" || code=1
    if ! python3 "$repo_root/Scripts/Build/generated_contract.py" check \
         "$build_output_backup/$index" "$path"; then
      code=1
    fi
  done
  if [[ "$code" != "0" ]]; then
    if [[ "${OOS_ACCEPT_GENERATED_CONTRACT:-0}" == "1" ]]; then
      rom_derived_kept=1
      echo "[*] OOS_ACCEPT_GENERATED_CONTRACT=1: keeping regenerated includes for commit." >&2
      return 0
    fi
    echo "ERROR: a ROM-derived include changed its content contract. Review the diff above," \
         "then rebuild with OOS_ACCEPT_GENERATED_CONTRACT=1 and commit the regenerated file." >&2
  fi
  return "$code"
}

restore_rom_derived_includes() {
  local path index temporary code=0
  [[ "$rom_derived_kept" == "1" ]] && return 0
  _load_rom_derived_includes || return $?
  [[ "${#rom_derived_includes[@]}" -gt 0 ]] || return 0
  for path in "${rom_derived_includes[@]}"; do
    index="$(_build_output_index "$path")" || continue
    [[ "${build_output_existed[$index]}" == "1" && -f "$path" && ! -L "$path" ]] || continue
    cmp -s "$build_output_backup/$index" "$path" && continue
    temporary="$(mktemp "${path}.restore.XXXXXX")" || { code=1; continue; }
    if cp -p "$build_output_backup/$index" "$temporary" && mv -f "$temporary" "$path"; then
      echo "[*] Restored tracked $(basename "$path"); the assembled copy's hash is in the receipt." >&2
    else
      rm -f "$temporary"
      code=1
    fi
  done
  return "$code"
}

finish_build() {
  local code=$? finish_code=0 restore_code=0 rollback_code=0
  trap - EXIT
  set +e
  restore_flags
  restore_code=$?
  if [[ "$receipt_started" == "1" ]]; then
    if [[ "$restore_code" != "0" ]]; then
      record_check flags_restore failed 1 "Unable to restore feature flags" "$restore_code"
      code="$restore_code"
    fi
    if [[ "$code" != "0" ]]; then
      record_check "$current_stage" failed 1 "Build stopped at this stage" "$code"
    fi
    receipt finish --exit-code "$code" --stage "$current_stage"
    finish_code=$?
    if [[ "$finish_code" != "0" ]]; then code="$finish_code"; fi
  fi
  # Finalize against the attempted build before restoring its files. This also
  # catches failures found only by final source/artifact identity verification.
  if [[ "$code" != "0" && "$build_output_transaction" == "1" ]]; then
    restore_build_outputs
    rollback_code=$?
    if [[ "$rollback_code" == "0" ]]; then
      record_check output_rollback passed 1 \
        "Failed build outputs restored to their pre-build state; files absent before remain absent. Artifact hashes describe the failed attempt, not the restored paths."
      echo "[*] Restored pre-build outputs and generated water states/includes after failure." >&2
    else
      record_check output_rollback failed 1 \
        "Output restoration incomplete; recover prior files from $build_output_backup. Artifact hashes describe the failed attempt." "$rollback_code"
      echo "ERROR: Output restoration incomplete; backups retained at $build_output_backup" >&2
    fi
  fi
  if [[ "$code" == "0" && "$build_output_transaction" == "1" ]]; then
    # After the receipt finalizes against the assembled sources.
    if ! restore_rom_derived_includes; then
      echo "ERROR: Could not restore tracked ROM-derived includes; backups retained at $build_output_backup" >&2
      rollback_code=1
    fi
  fi
  if [[ -n "$build_output_backup" && "$rollback_code" == "0" ]]; then
    rm -rf "$build_output_backup"
  fi
  if [[ "$receipt_started" == "1" ]]; then echo "Build receipt: $receipt_path"; fi
  exit "$code"
}

init_build_receipt() {
  receipt init --root "$repo_root" --base-rom "$base_rom" --version "$version" \
    --requested-profile "$feat_profile;enable=$feat_enable;disable=$feat_disable;persist=$persist_flags" \
    --assembler "$asar_bin"
  receipt_started=1
  trap finish_build EXIT
  local name
  local old_ifs="$IFS"
  IFS=,
  for name in $required_checks; do
    case "$name" in
      flags|menu|overlap|bank_overlap|org_overlap|rom_pack_overlap|overlay_tile16|tile16_pins|window_sheet_claims|yaze_owned_writes|hooks|sprites|vram_layout|analysis|smoke|annotations|sprite_sheet_ratchet|rule_ledger|savestate_guard) ;;
      *) echo "ERROR: unknown OOS_REQUIRE_CHECKS entry: $name" >&2; IFS="$old_ifs"; return 1 ;;
    esac
  done
  IFS="$old_ifs"
}

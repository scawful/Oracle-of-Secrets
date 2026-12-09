# Scripts Index

This repo has accumulated scripts over time. The goal is to keep a small “golden path” and treat everything else as optional/internal.

## Golden Path
- Quick build + reload: `Scripts/Build/oos-quick.sh`
- Quick build + reload + validate: `Scripts/Build/oos-verify.sh`
- Named debug sessions: `Scripts/Build/oos-session.sh`
- Metadata popup control panel: `Scripts/Debug/oos_state_popup.py`
- Build loop: `Scripts/Build/dev_loop.sh`
- Build ROM directly: `Scripts/Build/build_rom.sh`
- Overlap check after ASM: `python3 Scripts/Build/check_zscream_overlap.py`
- Debug client (socket API): `Scripts/Mesen2/mesen2_client.py` (shim; the client lives in `../mesen2-oos/tools/oos_client`, override with `MESEN2_OOS_ROOT`)
- Launch isolated Mesen2 instance: `Scripts/Mesen2/mesen2_launch_instance.sh`
- Run manifest-based tests: `Scripts/Validate/run_regression_tests.sh regression`
- Test runner (socket backend): `Scripts/Validate/test_runner.py`
- Package a verified beta `.bps` + showcase `.srm` bundle: `Scripts/Build/beta_patch.sh` / `Scripts/Build/package_beta_bps.py --profile beta`
- Package a 1.0 candidate (temp unlocks, debug tools, RNG pin off; no showcase; keeps `.sym`): `package_beta_bps.py --profile release` (build: `build_rom.sh 168 --profile release`)
- Verify a candidate's compiled flags: `Scripts/Build/check_release_flags.py --rom <rc.sfc>`; full fast suite on it, skips fail: `Scripts/QA/run_fast_tests.sh --release --rom <rc.sfc>` (needs `<rc>.sym` beside it)
- Generate the 3-slot beta showcase `.srm`: `Scripts/Build/generate_showcase_srm.py`
- 192-map overworld seam & arrival auditor: `Scripts/Build/check_overworld_seams.py`
- Stitched overworld diagnostic region board (with optional Yaze `--diff-rom`): `Scripts/Tools/overworld_region_board.py`
- Handheld (RG353P) testing: moved to the sibling repo `~/src/hobby/oos-rg353p`.

Older docs may still reference `./build.sh` or flat `scripts/…` paths. Prefer the Golden Path commands above.

## Common Debug Helpers
- Blackout capture bundle: `Scripts/Debug/capture_blackout.py`
- Transition repro helper: `Scripts/Debug/repro_blackout_transition.py`
- Module/feature flag editing:
  - `Scripts/Build/set_module_flags.py`
  - `Scripts/Build/set_feature_flags.py`

## Generation / Validation
- Hook metadata: `Scripts/Generate/generate_hooks_json.py`, `Scripts/Validate/verify_hooks_json.py`
- Hack manifest: `Scripts/Generate/generate_hack_manifest.py`
- Yaze project registry outputs: `Scripts/Generate/extract_resource_labels.py`, `Scripts/Generate/extract_overworld_registry.py`
- Room connectivity evidence report: `Scripts/Generate/extract_room_connectivity.py` (extracts grid adjacency candidates and raw header destinations; schema_version=2 evidence report, does not claim confirmed traversal or usable routes). Registry parsing and its report digest use the same captured bytes; file output uses an exclusively created temporary file and atomic replacement.
- Dungeon route audit: `Scripts/Rooms/dungeon_route_audit.py` maps both collision planes, walking areas and interaction approaches from z3ed room data. An optional room intent file checks for missing walks or unexpected walking access. Reports are read-only with respect to the ROM.
- Yaze story events export: `Scripts/Generate/extract_story_events.py`
- Symbol export: `Scripts/Generate/export_symbols.py`
- Portable iOS/Mac project bundle: `Scripts/Generate/export_yazeproj_bundle.py --out-icloud`

```bash
python3 Scripts/Rooms/dungeon_route_audit.py --rom /path/to/candidate.sfc --room 77 \
  --intent Scripts/Rooms/data/goron_77_route_checks.json --html /tmp/room77.html \
  --json /tmp/room77.json --fail-on-findings
```

Intent endpoints are room-local Link pixel coordinates on the named collision plane. Set
`expect_walk` true for an intended walk or false when a gate should prevent walking access.
The model checks 16×16 Link clearance on an 8-pixel grid and reads the candidate's
underworld tile dispatch. It shows interaction locations and nearby areas. Cart motion
and changes caused by switches, pots, pegs, doors or stairs need separate evidence.
Use `--attributes` to replace the preview with a captured 8192-byte room snapshot
(COLMAPA followed by COLMAPB) and retain that snapshot's room and state provenance.
Use `--project-context` to bind the room metadata to a Yaze project descriptor.

For a drop, capture the open upper pit and the arrival plane on the same ROM.
Export both with `dungeon_route_audit.py --json`, then check the paired footprints.

```bash
python3 Scripts/Rooms/dungeon_drop_audit.py --source /tmp/room88.json \
  --destination /tmp/roomB8.json --contract /tmp/drop.json > /tmp/drop-audit.json
```

The contract describes **Link's sampled room-local origin**, including the Y offset
from the foot probe to his origin. The following coordinates are illustrative.

```json
{
  "schema_version": 1,
  "source_room": "0x088",
  "source_layer": "upper",
  "destination_room": "0x0B8",
  "destination_layer": "upper",
  "fall_origins_px": [368, 96, 16, 32],
  "arrival_offset_px": [0, 0],
  "return_stance_px": [368, 64]
}
```

The audit samples the Tile8-aligned rectangle, checks the source foot tile,
projects the stated offset, and checks full landing clearance and a walk to the
return stance. Exit 1 flags a failed sample. Verify the actual destination,
coordinate translation, plane, and stair or door with controller input on the
candidate. Use an open-hole capture when the drop depends on a floor change.

## Scope
Keep scripts here focused on building, generating, validating, packaging, or debugging the game.
Device deployment and external tooling live in their own repositories.

If a doc references a script that does not exist (example: `mesen_cli.sh`), prefer the socket client (`Scripts/Mesen2/mesen2_client.py`) instead.

## Save-State Safety Defaults
- `mesen2_launch_instance.sh` does **not** seed project slot states by default (`SEED_PROJECT_STATES=0`).
- Opt-in legacy seeding only with `--seed-project-states`.
- `oos-session.sh` loads task seeds from `Data/debug/trusted_state_seeds.json` and requires `canon + human-captured` states.
- Use `Scripts/set_trusted_state_seed.py <task> <state_id>` to map trusted library states to session tasks.
- Use `Scripts/Debug/oos_state_popup.py --instance <name> [--font-size 18] [--theme dark] [--layout compact]` for integrated metadata capture, macros, shortcuts, and custom test actions.
- Macro buttons/shortcuts are loaded from `Data/debug/oos_ui_macros.json` so workflows can be edited without Python changes.

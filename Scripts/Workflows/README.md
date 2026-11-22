# Oracle of Secrets Hill-Climbing `run_workflow` Loops

Multi-round Pareto + MAP-Elites design and pixel-art refinement workflows built on Antigravity's `run_workflow` Python runtime (`phase`, `parallel`, `agent(workspace="branch", schema=...)`, top-level `await`, `args`, `WORKSPACES`).

## Files

- [`hillclimb_core.py`](hillclimb_core.py) — `Candidate` dataclass, `select_pareto_beam` (non-dominated Pareto fronts + MAP-Elites niche preservation), `should_stop` (plateau vs target achievement vs round cap), `MUTATOR_SCHEMA` / `SPATIAL_CRITIC_SCHEMA` / `VISUAL_CRITIC_SCHEMA` / `CANON_CRITIC_SCHEMA`, `format_defect_feedback` (top-3 concrete `(tile_x, tile_y)` prompt compression), `build_contact_sheet` (Pillow comparison grid with ID + score badges), and disposable staging/sprite-budget guards.
- [`overworld_hillclimb_workflow.py`](overworld_hillclimb_workflow.py) — Overworld screens & regions (`alttp-overworld-design`, `gbc-overworld-design`).
- [`dungeon_hillclimb_workflow.py`](dungeon_hillclimb_workflow.py) — Dungeon rooms & encounters (`alttp-dungeon-design`, `alttp-encounter-design`, `z3ed`).
- [`sprite_art_hillclimb_workflow.py`](sprite_art_hillclimb_workflow.py) — 3bpp/4bpp sprite sheets & palettes (`oos-pixel-art-workflow`, `oos-sprite-forge`, 4x nearest-neighbor zoom contact sheets).

## Loop Graph

```
[Round r: Parallel Branch Mutators]  (agent(..., workspace="branch", schema=MUTATOR_SCHEMA))
               |
               v
[Staging & Live-Path Invariance Check]  (rejects .yazeproj/, Roms/, DevBuilds/, master art dirs)
               |
               v
[Deterministic Domain Hard Gate]  (runs BEFORE any LLM critic)
   |-- FAIL --> hard_gate_passed=False, score=0.0, top-3 gate defects recorded
   |-- PASS -->
               v
[Parallel 3-Axis Critics]  (SPATIAL / VISUAL / CANON schemas, numeric 0..1 + tile_x/tile_y defects)
               |
               v
[Pareto Front + MAP-Elites Beam Selection]  (select_pareto_beam(..., beam_width=2))
               |
               v
[Pillow Contact Sheet]  (build_contact_sheet(..., cols=2 [, zoom=4]))
               |
               v
[Stopping Rule: should_stop]
   |-- target_achieved (>= 0.92) | plateau (< 0.03 gain) | max_rounds (4) --> Final Report JSON
   |-- continue --> format_defect_feedback(parent, max_defects=3) --> Round r+1
```

## Invoking via `run_workflow`

Pass `ScriptPath` (absolute path to one of the `*_workflow.py` files) and `Args`:

### 1. Overworld Hillclimb
```json
{
  "ScriptPath": "/path/to/oracle-of-secrets/Scripts/Workflows/overworld_hillclimb_workflow.py",
  "Description": "Refine Eon Abyss / Kalyxo overworld screen",
  "Args": {
    "target_areas": ["0x40"],
    "source_rom": "/abs/path/to/readonly_copy.sfc",
    "region_preset": "",
    "goal": "Improve GBC sightlines, return-loop shortcut, and cliff band closure",
    "niches": ["loop_shortcut", "landmark_focal", "terrain_flow"],
    "max_rounds": 4,
    "beam_width": 2,
    "target_score": 0.92,
    "min_improvement": 0.03
  }
}
```
Hard gate checks run before critics:
1. `Scripts/Build/check_overworld_seams.py --rom <staged_rom> --out-json ...`
2. `Scripts/Overworld/check_ow_grammar.py --rom <staged_rom> --maps <areas> --json`
3. `Scripts/Build/check_sheet_reveal_safety.py --rom <staged_rom> --json --strict`
4. `Scripts/Build/check_world_topology.py --rom <staged_rom> --json --strict` (when present)
5. `Scripts/Build/check_overworld_route.py` (when `waypoints` arg is supplied)
6. Optional `Scripts/Tools/overworld_region_board.py` board render when `region_preset` is set

Parallel critics: **Spatial** (`SPATIAL_CRITIC_SCHEMA`), **Visual** (`VISUAL_CRITIC_SCHEMA`), **Route** (`CANON_CRITIC_SCHEMA`).

### 2. Dungeon Hillclimb
```json
{
  "ScriptPath": "/path/to/oracle-of-secrets/Scripts/Workflows/dungeon_hillclimb_workflow.py",
  "Description": "Refine dungeon room layout, sightlines, and pacing",
  "Args": {
    "room_id": "0x98",
    "entrance_id": "0x34",
    "source_rom": "/abs/path/to/readonly_copy.sfc",
    "project_context": "/abs/path/to/project.yaze",
    "goal": "Tighten entry sightline, first-use item teach, and return trip",
    "niches": ["sightline_puzzle", "loop_encounter", "layered_route"],
    "max_rounds": 4,
    "beam_width": 2
  }
}
```
Hard gate checks run before critics:
1. `z3ed dungeon-describe-room` (`project_objects_without_data == 0`)
2. `z3ed dungeon-object-validate` + trace bounds validation (`0 <= x_tile, y_tile < 64`)
3. Optional `Scripts/Rooms/dungeon_layout_preflight.py` (when `preflight_contract` is supplied)
4. `z3ed dungeon-get-entrance` + `z3ed dungeon-render` into disposable staging PNG

Parallel critics: **Pacing** (`CANON_CRITIC_SCHEMA`), **Visual** (`VISUAL_CRITIC_SCHEMA`), **Sightline** (`SPATIAL_CRITIC_SCHEMA`).

### 3. Sprite Art Hillclimb
```json
{
  "ScriptPath": "/path/to/oracle-of-secrets/Scripts/Workflows/sprite_art_hillclimb_workflow.py",
  "Description": "Refine 4bpp/3bpp sprite sheet silhouette, palette, and animation continuity",
  "Args": {
    "target_sprite": "farore_walk",
    "source_sheet": "/abs/path/to/editable_sheet.png",
    "palette_path": "/abs/path/to/palette.pal",
    "bpp": 4,
    "max_tiles_per_frame": 8,
    "max_bytes": 4096,
    "zoom": 4,
    "niches": ["donor_faithful", "compact_oam", "expressive_pose"]
  }
}
```
Hard gate checks run before critics:
1. Master art protection (`Data/graphics/`, `Sprites/NPCs/Data/`, `Masks/gfx/` writes rejected)
2. `hillclimb_core.check_sprite_sheet_budget` (8x8 tile alignment, `(w*h*bpp)//8 <= max_bytes`, `0..2**bpp-1` index bounds, non-empty pixels, OAM tile cap, BGR555/JSON palette length)
3. Optional `node Scripts/Graphics/sprite_pose.js` (when staged `.recipe.json` exists)
4. Optional `Scripts/Build/check_sprite_sheet_compat.py --strict` (when staged ROM exists)

Parallel critics: **Silhouette** (`SPATIAL_CRITIC_SCHEMA`), **Palette** (`VISUAL_CRITIC_SCHEMA`), **Animation-Continuity** (`CANON_CRITIC_SCHEMA`), rendered to a **4x nearest-neighbor contact sheet**.

## Schemas & Defect Contract

- `MUTATOR_SCHEMA` requires `candidate_id`, `niche_key`, `branch`, `patch_summary`, `staged_artifacts`, `image_paths`, and `staging_only: true`.
- `SPATIAL_CRITIC_SCHEMA`, `VISUAL_CRITIC_SCHEMA`, and `CANON_CRITIC_SCHEMA` each require:
  - `overall_score` (`0.0..1.0`)
  - 4 domain `subscores` (`0.0..1.0`)
  - Concrete `defects` list with required fields `{severity, tile_x, tile_y, reason, fix_hint}` where `severity` is `"critical" | "major" | "minor"` and `tile_x, tile_y >= 0`.
- `format_defect_feedback(candidate, max_defects=3)` sorts defects deterministically (`critical` -> `major` -> `minor`, then `(tile_y, tile_x)`) and emits at most 3 tile-pinned fixes for the next mutator round.

## Hard-Gate & Staging Invariants

1. **No live writes**: `validate_disposable_path` and `validate_mutant_staging` reject any write path under `.yazeproj/`, `Roms/`, or `DevBuilds/`. Sprite art additionally rejects writes to `Data/graphics/`, `Sprites/NPCs/Data/`, and `Masks/gfx/`.
2. **Deterministic gates precede LLM critics**: Every mutant runs through deterministic ROM/trace/byte checks before any critic `agent()` is spawned; failed candidates receive `hard_gate_passed=False` and consume zero critic calls.
3. **Hard-gate preference + MAP-Elites diversity**: `select_pareto_beam` ranks hard-gate passers in non-dominated Pareto fronts ahead of failures and preserves distinct `niche_key` elites before admitting same-niche variants.

## Verification

Run unit & workflow AST validation tests from the repo root:

```bash
python3 -m unittest Tests/test_hillclimb_workflows.py
```

# Declarative Mesen2-OOS Runtime Test Suites (`Tests/suites/`)

All new overworld, NPC, entrance, and mechanic runtime tests use the canonical
declarative suite schema executed by `Tests/native/suite_runner.py` (which
automatically manages `Scripts/Agents/native_session.py` + `heavy_lock.py` and
emits a `DiagnosticReport` JSON matching `z3ed oracle-doctor`).

## Canonical Paths

- **Permanent smoke suite:** `Tests/suites/beta_smoke.json`
- **Starter templates for feature lanes:** `Tests/suites/overworld_mechanic_templates.json`
- **Feature-lane suites:** `Tests/suites/<feature>.json` (e.g., `deku_flower_hover.json`,
  `garo_mask_sequence.json`, `goron_overworld_crenel.json`)
- **Checkpoints table:** `Data/debug/checkpoints.json`

## Standard CLI Workflow

1. **Schema & checkpoint dry-run (no emulator needed):**
   ```bash
   python3 Tests/native/suite_runner.py \
     --suite Tests/suites/<your_suite>.json \
     --dry-run --strict
   ```
2. **Run one scenario against a private built ROM (+ optional `.sym` for symbol assertions):**
   ```bash
   python3 Tests/native/suite_runner.py \
     --suite Tests/suites/<your_suite>.json \
     --scenario <scenario_id> \
     --rom /path/to/private/oos168x.sfc \
     --symbols /path/to/private/oos168x.sym \
     --report /tmp/<scenario_id>.report.json
   ```
3. **Run an entire suite with baseline ratchet:**
   ```bash
   python3 Tests/native/suite_runner.py \
     --suite Tests/suites/<your_suite>.json \
     --rom /path/to/private/oos168x.sfc \
     --baseline Tests/suites/<your_suite>.baseline.json
   ```

## Supported Scenario Kinds (`suite_runner.KINDS`)

| Kind | Purpose | Key Fields |
|---|---|---|
| `entrance_roundtrip` | Enter dungeon/cave entrance, exit back to overworld, verify module/area + black scanlines | `checkpoint`, `entrance`, `room`, `parent_map`, `max_black_scanlines`, `jump_target` |
| `state_contract` | Land on OW (`via_room`+`area`) or room (`entrance`+`room`), apply `after_land` writes, run `taps` / `buttons`+`frames`, assert `expect_mem` (`addr` or `symbol`, with `value`/`le16`/`min`/`max`/`mask`) | `land`, `checkpoint` (opt), `after_land`, `taps`, `buttons`, `frames`, `expect_mem`, `jump_target` |
| `vblank_budget` | Exercise mechanic (`deku`, `epona`, `korl`, `zora`, `gust`, `chomp`, `garo`, `goron`) for N frames and assert `max_overruns` + `max_black_scanlines` | `mechanic`, `area`+`via_room` (or `entrance`+`room`), `frames`, `max_overruns`, `max_black_scanlines`, `buttons`, `after_land`, `jump_target` |
| `dialogue_trigger` | Open a specific message ID (natural or armed), verify non-blank render and clean close | `checkpoint`, `message_id`, `entrance`+`room` (or `spawn`), `natural`/`dismiss_followups`, `jump_target` |
| `warp_landing` | Verify whirlpool / bird / portal transport landing | `transport`, `source_map`, `dest_map`, `via_room`, `submodule`, `jump_target` |
| `save_quit_matrix` | Verify File Select form, SavedWorld, and Continue branch behavior | `checkpoint`, `spawn`, `preserve`, `expect`, `jump_target` |

## Symbol Assertions (`state_contract.expect_mem`)

Instead of hardcoding volatile RAM addresses, pass `--symbols <rom>.sym` and
assert directly on WLA symbol names:

```json
{
  "symbol": "GaroMaskOwned",
  "offset": 0,
  "value": 1,
  "name": "garo_mask_owned"
}
```

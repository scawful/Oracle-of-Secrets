# Local campaign playtesting

Use the campaign player to watch what a first-time player can discover in Oracle of Secrets. It runs a private copy of the input ROM in LakeSnes. The player gets native screenshots, controller history, and a description of visible pixel changes. A separate observer records the game location and player coordinates for later verification.

## Gameplay cartridge selection

For agent play, start with blank SRAM, register a new file at file select, enter Link’s house and walk through its south door. Reach later areas by ordinary walking, doors, holes, stairs and earned travel. A continuation cold-boots the same cartridge and replays the full controller history, checking each episode’s last native picture, pose and frame. Supplied SRAM, snapshots, fixture placements and runtime memory edits cannot seed a fresh campaign. Archived receipts remain available for inspection.

To walk the village cliff route, run `campaign_series.py --rom "$OOS_CAMPAIGN_ROM" --mode informed --until village-hole --episodes 4 --decisions 180 --max-frames 8000 --timeout 245 --episode-timeout 70 --out "$FRESH_SERIES_DIR"` through `native_session.py run --local --lane lakesnes`. Link leaves room `0x104` for screen `0x33`, crosses Wayward Village and drops into room `0x0FE`. Inspect `steps[].after.state` for each settled crossing and `steps[].evidence` for blocked movement. On ordinary outdoor screens (`0x00..0x7F`), the planner reads Tile16 quadrant collision, checks Link’s body and leading edge on an 8-pixel A* grid, then compares commanded and observed movement. A blocked waypoint triggers replanning. Bounded lateral attempts take place in the live game. Dynamic actors and the special overworld need observed movement. Informed runs capture passive evidence for each new episode and bind it to the completed receipt. Use `--no-capture-overworld-edges` for a throughput control, or `--capture-overworld-edges` in scripted play. The receipt records coverage and observer time even when no crossing occurs. Sampling checks its 16 MiB episode limit every 128 frames and stops after 32,768 observed frames.

An informed `--route` JSON sequence can include `{"kind":"fly","origin":"royal-garrison","destination":"sky-spire"}` after reaching Royal Garrison. The leg checks the earned Ocarina, learned Song of Soaring, unlocked Sky Spire pin and selected song on Y. It presses Y, observes the bird carrying Link, waits for the Lyra Sea picker, selects pin 8, presses A and waits for a bright, settled outdoor `0x8C` after release. A missing prerequisite stops the leg. The controller contract has synthetic tests. An earned native flight needs its own fresh-file receipt.

Run `python3 Scripts/Agents/rom_guard.py current` in the shared Oracle checkout to resolve the verified editor Run. Use `python3 Scripts/Agents/rom_guard.py check --rom "$rom"` before an agent test, including drivers in old worktrees. Stop on a nonzero exit. Native LakeSnes checks the actual bytes before creating the emulator. The Mesen launcher accepts `--check-rom` for a preflight with no emulator. Compare each battery or checkpoint with the route owner's provenance.

The AFS file `scratchpad/operations/gameplay_cartridge.json` binds the descriptor's editable and Run paths to their verified SHA-256s, and retains prior shared records under `history[]`. After an approved live `.yazeproj/rom` save, use `python3 Scripts/Agents/promote_live_rom.py preflight` beforehand and `promote_live_rom.py reconcile --rebuild --apply` afterward to atomically refresh this record (archiving the previous `current` into `history[]`) and log the promotion to `oos_coord.py`. Read-only reviews and playtests pinned to a recorded `current` or `history[]` playable digest may pass `--pinned-sha <sha256>` (or `OOS_PINNED_PLAYABLE_SHA256`) to `rom_guard.py` so mid-flight editable promotions do not abort them; unrecorded ROM bytes still fail closed. Each private entry under `lanes` has an editable path and SHA-256, playable path and SHA-256, evidence, and `based_on` equal to the current shared playable SHA-256. Owners qualify private changes against the current source and saved edit delta before recording a candidate. An explicit private cartridge is recognized by its full digest. Set `OOS_GAMEPLAY_LANE` to its name to resolve it as the default for that process. Copies, renamed files and historical release archives retain their original identity. Release custody and staging remain with the release owner.

Register or refresh a private lane with FREEZE sync:

```sh
python3 Scripts/Agents/oos_coord.py register-lane --name <lane> \
  --project <project.yaze> --editable <work.sfc> --playable <playable.sfc> \
  --handoff-dir ~/.context/projects/oracle-of-secrets/scratchpad/handoffs/<lane>/ \
  --owner coord
python3 Scripts/Agents/oos_coord.py lane-status --name <lane>
```

## Private-pass proof quality loop

Hard contract: **Private OK ≠ climb/door proven ≠ live OK**. Black / fade / file-select frames fail. Held-out soft ROMs stay held-out until `COORD_ANSWERS.json` says `fold_allowed:true`.

1. Static pack: `python3 Scripts/Agents/static_room_preflight.py --rom … --rooms … --full-pack`
2. Freeze SHA via `register-lane` (above)
3. Proof: `python3 Scripts/QA/dungeon_proof.py build-receipt|validate` (`oos.dungeon_proof.v1`; settle via `Scripts/QA/settle_oracle.py`). Reject force-sub0 for climb/door proven bits. Prefer `native_session.py run --lane mesen --farm-rom`.
4. Stair claims: `python3 Scripts/Rooms/stair_door_semantic_audit.py --rom … --rooms …`
5. Visual asks: `python3 Scripts/Rooms/make_visual_ask.py --out … --rooms … --donors … --panel …`
6. Compiled door writes: `z3ed dungeon-write-compiled-room-doors --room … --room-doors-json … --manifest … [--write]`

Schema: `Data/schemas/dungeon_proof.schema.json`. Fold guards: `Scripts/Agents/coord_answers.py` + AFS `scratchpad/operations/COORD_ANSWERS.json`.

## Section review and tool improvement loop

Use this loop when taking over prior agent work, after a meaningful dungeon correction, or before qualifying a combined beta. Continue through the section's next unproved player action. Reuse unchanged evidence; a new receipt alone is not a reason to replay the entire campaign. This is an ongoing work practice, not a scheduled job or permission to redesign accepted rooms.

1. **Recover the intended action and owner.** Read the current AFS owner index, the latest applicable user ruling and the original task's accepted/rejected decisions. Identify the editable source, compiled cartridge, first-visit kit, save ancestry and protected objects/art. A superseded handoff or a checked completion box cannot override a later ruling or the recorded play.
2. **Check the measuring tool before changing the game.** Run `oracle-render status`, probe the selected `z3ed --list-commands` and its relevant `--help`, then bind compiled renders to their authoring project and build receipt. Keep source implementation, test executable, installed Daily/Dev and GUI qualification separate. Reproduce a suspected parser/render defect on an unchanged control; unsupported water states or failed object loads remain explicit gaps. For OOSO expanded streams, follow `z3ed-dungeon-edit-audit`: declared catalog failures must refuse edits, and readback must preserve raw record boundaries and door terminators.
3. **Review one complete interaction.** With the recorded kit, observe arrival/camera, visible cue, player action, response, wrong try, reward and return/reload. Include affected `±0x10, ±1` neighbors and the next campaign join in the scope; test both directions of a supposed one-way route. Record damage, keys, form/world and persistent state. Inspect actual foot tiles/actors before calling a stalled approach a geometry defect. Declare fixture setup and clone/lookahead assistance; an informed solve does not establish first-visit discoverability.
4. **Keep evidence and conclusions distinct.** Compare the original failure, corrected action and an unaffected control on named cartridges. Validate `oos.dungeon_proof.v1` with `python3 Scripts/QA/dungeon_proof.py validate --receipt PATH --json`; consumers must also bind its `rom_sha` to the target and require the claimed door/climb condition. Inspect the complete timeline and final raw room/module/submodule/brightness, plus actual ≥2x/3x frames. Preserve failed actions, deaths and ordinary Continue. Static door links, a settled label, build totals and boss fixtures establish only their recorded scope.
5. **Repair the reusable cause.** For a repeatable reader, writer, fixture or proof-consumer defect, add the smallest reproducer and an unaffected control to the existing native tool/test suite, or record the missing operation in `scratchpad/operations/z3ed_missing_ops.jsonl` with its owner and exact input. No Python ROM/art stagers. Use the current build-host policy; resume an interrupted remote job before starting a replacement. After qualification, verify through the owner's ordinary command and update the existing canonical skill/example with rollback and a diff. Preserve approved source while requalifying stale evidence.
6. **Close and choose the next section.** Update the existing owner handoff/board and planning entry with what changed, exact proof level, first unproved action and next executable check. Re-review sections affected by shared sheets, catalogs, world selection, key accounting or transitions. Prioritize false success/data corruption, stranded players, reward/return failures and missing campaign joins before new decoration. A local pass closes that finding; full-route and release claims require their own connected proof and existing approval.

December 10 controls worth retaining: D3 five-byte crest/delete/catalog corruption; D4 four-arm decoder and unsupported water state; D5 web subtype identity and reverse shortcut; D6 compiled-reader parity plus crew→machine payoff; D7 rejected flattened entry hall; D8 fixture world and partial sprite overlay; FoS unsolved-color denial→Rod→hub return. Courage swimming is allowed by the later user ruling. Use these as regression subjects, not as permission to copy old ROM bytes or impose an overturned design.

## Run or continue the campaign

On this Mac use **Barista Dock → Oracle of Secrets → More → Campaign Playtester**. Its dedicated binding selects the verified gameplay cartridge and validates its SHA-256. The player starts a private headless LakeSnes instance and can use a cached local vision model. It continues the latest compatible unfinished campaign in AFS. A second click while that campaign is running leaves the existing run in charge. Terminal prints the path to the coverage report and the review.

The equivalent developer invocation from the Oracle checkout is

```sh
BARISTA_ORACLE_BINDING="$HOME/.config/barista/oracle-campaign.json" \
python3 Scripts/QA/campaign_series.py --pinned-rom --mode informed \
  --until credits --continue-latest --local-model auto --review \
  --timeout 480 --episode-timeout 90 --episodes 10 --decisions 140
```

Use `--check` to inspect the bound cartridge and limits. `--resume-series /path/to/series.json` takes the last completed controller receipt from that series and reproduces it from power-on.

**Informed play** uses the compiled map, observed game state, controller movement, and the local vision planner where a route is unknown. It can seek a named stop with `--until stop:D1` through `stop:D8`, `stop:S0` through `stop:S3`, or `stop:FORTRESS`. A stop records entering its settled room and matching entrance. A prize bit, a story event, and the final credits each use separate conditions. Other targets include `impa`, `village-hole`, `village-exit`, `docks-exit`, `boat-landing`, `farore`, `abyss`, `room:0x104`, `area:0x33`, `crystal:0x02`, and `item:hookshot`.

The western passage from the village hole leads to Kalyxo Docks. On the revised ship, the square opening drops Link into the hold. The east rail lines up with the upper cabin exit for a continuous Right press. The older b72 layout uses a door into the hold and a narrower rail opening. The boat milestone checks the jump and landing. The Farore milestone requires her greeting in the forest. The Abyss milestone requires a settled outdoor arrival with the encounter flag set and Impa gone. After the Eon Owl gives directions, `--until stop:S0` follows the pyramid stairs and the westward route to the Shrine of Origins. Each earned checkpoint belongs to its exact ROM.

On the integrated harbor ROM, `--until item:moon_pearl` uses the two pots and the narrow passage to the chest in room `$005`. Use `--until origins-exit` to continue through the item message and return outdoors with the Pearl. `--until forest-of-dreams` crosses the Minish bridge and checks the Forest of Dreams arrival. `--until forest-owl` continues west to the Hollow of Echoes and checks that the second Owl conversation has finished. `--until kalyxo-return` collects the sword and shield in the forest and waits for the automatic return. It checks the gear, the world, and Link's landing position in Kalyxo.

**First-time play** receives the visible picture, its previous controls, a short list of previously attempted landmarks, and any objective supplied in player language. The separate observer checks stop conditions and writes evidence. To compare discovery with a guided route, start both attempts at the same earned checkpoint, provide the same objective and budget, and use `--fresh-memory`.

```sh
python3 Scripts/QA/campaign_series.py --pinned-rom --mode first-time \
  --resume-series "$earned_series" --fresh-memory --local-model auto \
  --objective "Find and enter the nearby house." --until room:0x104 --review
```

The `average`, `careful`, and `sloppy` profiles control response timing. Careful play samples movement in bursts of at most six frames. Sloppy play adds three frames to every sixth walking burst and releases the direction for ten extra frames. Menu commands and continuous ledge holds keep their required timing. These profiles have no human difficulty calibration yet.

## First playable inputs

Start with a blank cartridge. On the native Oracle menus the player can open the highlighted file with Start, enter one letter with A, finish the name with Start, and open the new file. A screen-based helper performs those menu inputs and records its decisions as `menu_helper`. The model chooses exploration inputs. It releases the buttons during completely black frames. The receipt records a menu choice in `controller_intent` alongside the button actually pressed.

Check one dialogue advance and one directional move. For movement, replay the same starting frame with the buttons released for the same duration and compare Link's final position. This lets an opening cutscene move the camera or characters without earning credit for a walk.

## Play consecutive episodes

For an already running local endpoint, use the explicit model selection in [the local setup guide](CAMPAIGN_LOCAL_MODEL.md). From the Oracle checkout, set `OOS_CAMPAIGN_ROM="$(python3 Scripts/Agents/rom_guard.py current)"`. This example creates a fresh AFS directory and plays two short episodes. The second begins at the exact frame where the first ended.

```sh
campaign_runs="$HOME/.context/projects/oracle-of-secrets/scratchpad/campaign_play_runs"
campaign_output="$campaign_runs/$(date -u +%Y%m%dT%H%M%SZ)"
mkdir -p "$campaign_runs"
python3 Scripts/QA/campaign_series.py --rom "$OOS_CAMPAIGN_ROM" \
  --out "$campaign_output" --episodes 2 --decisions 8 --warmup-frames 1500 \
  --max-frames 1700 --timeout 180 --episode-timeout 75 \
  --endpoint "$OOS_CAMPAIGN_ENDPOINT" --model "$OOS_CAMPAIGN_MODEL"
```

Open `coverage.md` in the output directory to see visited locations, unvisited stops, the input the player chose, its prediction, and the corresponding frame pair. A directory named `episode-001` contains the first receipt. The area and dungeon rows report captured visits. A dungeon clear, a quest outcome, and a cleared file loaded after the credits each need their own evidence.

Use `--resume-from /path/to/episode/run.json` for a controller-replayed continuation. A standalone `campaign_play.py` episode also supports scripted controls, OCR or a local vision model. Supply LakeSnes through `--lakesnes` or `OOS_LAKESNES`.

### Make several decisions in a single replay

For short moves that depend on the previous picture, the current tester can keep
one episode open. Use the usual guarded cartridge and a fresh output directory.
Add `--mode scripted --live-controls --tripwires --expected-rom-sha256 "$SHA"`
to the standalone runner with enough decisions, frames and wall time for the trip.
The runner replays the same-ROM parent once. Without a parent, register a new
file from blank SRAM. An optional `--script` runs before the first pause.

For long walks, use `--decisions 1536` with live controls or a local informed
`--route` or `--until` run. Supply the expected ROM SHA and enable tripwires.
The longer run keeps all input records and the existing frame and time limits.
Model calls, checkpoint exports and initial scripts retain the 512 limit.

In a second terminal, inspect the reported PNG under `$OUT` and use the exact
`timeline_frame` as `$FRAME`. These example inputs hold Right for 20 frames,
then press A for four frames and release for eight.

```sh
python3 Scripts/QA/campaign_controls.py "$OUT" status
python3 Scripts/QA/campaign_controls.py "$OUT" send "$FRAME" right:20 a:4:8
python3 Scripts/QA/campaign_controls.py "$OUT" status
```

Wait for the next ready picture and read its new frame before each send.
Live status includes `current_form`, `small_keys` and `big_key_bits` for that
picture. A missing observation is null. In D1, check that Link has returned
from Minish (5) to normal (0) before lifting the key pot above the Lamp chest.
For a pull switch, face it and hold A while moving away. For example,
`a:6:0 a+down:20:4` keeps A held into the Down input, then releases both for
four frames. The scripted runner, live controls and replay accept `a+up`,
`a+down`, `a+left` and `a+right`. Check the resulting pose and shutter before
continuing. Each combined hold is a single recorded input.
Each batch accepts up to 32 buttons with optional hold and release times in
frames. A bare button uses the normal scripted timing. To end, run
`python3 Scripts/QA/campaign_controls.py "$OUT" finish "$FRAME"` at the latest
ready frame. Five minutes idle or the episode budget also ends input.
Check the final `run.json` for completion, tripwires, inputs, pictures,
`control_batches` and, for continuations, `replay_seconds`. Only a completed
receipt can serve as the next replay parent.

## Review a moment

Ask one question about up to eight completed inputs. The judge receives the first and last keyframes and the actual controller inputs. The report prints the measured game-state changes separately and links the evidence the model cited.

```sh
python3 Scripts/QA/campaign_judge.py "$campaign_output/episode-001/run.json" \
  --from-step 1 --through-step 4 --model "$OOS_CAMPAIGN_MODEL" \
  --endpoint "$OOS_CAMPAIGN_ENDPOINT" --out "$campaign_output/feedback.md"
```

Before using a model to assess pacing, run the historical blind ride comparison. Exit code 2 means the model completed the exercise with one or more wrong answers. The receipt retains its reply and each scored check. Supply that receipt to the judge with `--calibration PATH` so readers can see how it performed.

```sh
campaign_design="$HOME/.context/projects/oracle-of-secrets/scratchpad/handoffs/ai_playtester_design_2026-11-24"
python3 Scripts/QA/campaign_calibrate.py "$campaign_design/BLIND_RIDE_REVIEW.md" \
  --model "$OOS_CAMPAIGN_MODEL" --endpoint "$OOS_CAMPAIGN_ENDPOINT" \
  --out "$campaign_output/calibration.json"
```

## Check one route or the whole game

1. **Reproduce a run.** Run `python3 Scripts/QA/campaign_replay.py "$episode/run.json" --rom "$OOS_CAMPAIGN_ROM"`. It replays the recorded button timings, compares Link's state and each rendered picture, and identifies the first divergence. Each comparison uses the fresh emulator’s rendered picture.
2. **Inspect broad coverage.** Read recorded surveys as historical diagnostics. For new campaign evidence, use a named destination and publish its observed crossing.
3. **Compare two players.** Run `python3 Scripts/QA/campaign_report.py --compare "$first/run.json" "$second/run.json" --out "$new_report"`. The report groups compatible starts and surfaces observed health changes, Game Over, stationary directional inputs and revisited cells. Separate starts stay identifiable.
4. **Review a moment automatically.** Add `--review` to a series. The local judge inspects up to three windows with measurable changes or stalled inputs. It must cite the two endpoints for a verified movement or scene claim. For other interpretations the report preserves the model's text for inspection.

Earlier per-stop surveys used placed SRAM fixtures. Their receipts remain diagnostic evidence. To reproduce an archived fixture intentionally, follow the diagnostic-only `--fixture-diagnostic` help in `campaign_survey.py` or `campaign_survey_pair.py`.

## Test a boss fight

`campaign_encounter.py` handles small enemies. `combat_lab.py` covers bosses. It starts from a LakeSnes seed parked outside the arena door and walks in. Each decision is tried in a second emulator and the best one is played. The run reports how the fight ended and the phases in the order they appeared. It lists any required phase that never happened, along with damage by phase, hits landed, parts killed, projectiles spawned and frames with sprite overflow. A profile in `Scripts/QA/combat_profiles/` describes a boss: its room, sprite, body, part and projectile subtypes, action names, vulnerable actions, required phases and reward. Seeds and their provenance are stored in AFS at `scratchpad/combat_lab/seeds/`.

```sh
python3 Scripts/QA/combat_lab.py fight --profile d1_manhandla --rom "$ROM" \
  --out "$scratch/manhandla-fight" --video
python3 Scripts/QA/combat_lab.py batch --profile d1_manhandla --rom "$ROM" \
  --out "$scratch/manhandla-batch" --hearts 3,5 --delays 0,17 --jobs 2
```

`fight` writes `result.json`, `trace.json`, one frame for each new phase, `contact.png` and, with `--video`, a silent 3× `fight.mp4`. `batch` runs every combination of hearts and entry delay and writes `batch.md`. It exits nonzero when a run fails to clear or skips a required phase. The bot plays greedily, which makes it a floor for difficulty, not a stand-in for a player.

## Recover from a stall

The motor records blocked directions by scene and cell, replans around failed waypoints, and samples a bounded live detour. If those attempts run out, retain the last settled screen, intended destination, blocked directions and first unresolved action from the receipt. A named local advisor can suggest an input from observed history.

For OOSR v2, the normal-entrance atlas reads the cartridge data directly. When the installed `z3ed` cannot describe interior door geometry, the player records the diagnostic and can use vision. A compatible existing executable can be supplied through `OOS_Z3ED_BIN`.

## Storage and resumption

### Shared headless sessions

Open **Oracle dashboard → Emulator Sessions → Headless runs** to follow a running
agent or find a named checkpoint. The AFS registry is
`~/.context/projects/oracle-of-secrets/scratchpad/native_sessions/`. Campaign Play,
Campaign Series and fixture surveys publish into the same registry as headless
Mesen. Give each run an owner. For a series, `--label "Reach Mushroom Grotto"`
names the objective. Each episode also records its observed location.

The session card shows the latest sampled picture. LakeSnes points to existing
controller screenshots during play and at the final checkpoint. Mesen takes one
passive state reading every ten seconds. On a held paused frame it rechecks the
picture and cartridge once a minute. Identical paused pictures share one archive
slot. Resuming, loading a different frame, or changing the paused picture at a
refresh produces a new sample. The card identifies the sampled cartridge by
its ROM hash. The runtime pin in the log identifies the emulator executable.
Mesen keeps the first 120 samples and continues
refreshing the latest picture and telemetry for the rest of a long run. An
explicit Mesen bookmark preserves the paused native state and that exact picture.

A campaign bookmark links to the native state, its matching screenshot, the
cartridge and runtime hashes, and the full input receipt. Each episode records
controller timing, position, rooms, dialogue, health, inventory, quest flags and
resource balances. Its compact bookmark lists the intervals where those values
changed. The initial and final pictures bound each interval. The full receipt
retains the intervening controls. Cartridge SRAM is also exported when available.

The provenance follows the source of the state. A walk from a verified blank save
is `natural`. An emulator placement is `fixture`. A debug jump is `warp`.
Supplied SRAM with an unverified history is `unknown`. An episode resumed from
a fixture keeps its fixture provenance as the player walks. Campaign Play checks
the ROM and runtime before it resumes. Mesen uses its own native save-state format.

Find a bookmark by place with
`python3 Scripts/QA/campaign_sessions.py --find "Ranch"`.
Add `--provenance natural` or `--rom-hash fc242b82` to narrow the results. The
newest available matches include session owner, engine, control mode, cartridge digest, starting receipt, last observed change between settled rooms or maps, and first unresolved objective when recorded. Older bookmarks remain searchable. The session owner identifies who registered the bookmark. The release board identifies the current journey steward.

Record the next action at handoff with a single named checkpoint. Set `RUN` to the completed episode’s `run.json` and `INDEX` to a fresh AFS folder.

```sh
python3 Scripts/QA/campaign_sessions.py --owner "$OWNER" --out "$INDEX" \
  --bookmark "D1 ChuChu arrival" "$RUN" --first-unproven "Defeat ChuChu and collect the Boss Key."
python3 Scripts/QA/campaign_sessions.py --find ChuChu --rom-hash "$ROM_HASH" --json
```

The recorder follows checked SRAM and LakeSnes checkpoint links. Record any external lookahead controller or cross-build seed explicitly in the beta row. Reaching the same room on a boss fixture and on an earned segment leaves the intervening fight open.

For a custom LakeSnes driver, the usual `native_session.py run --lane lakesnes` records the ROM bytes accepted by each console, the initial SRAM or state it loads, its first subsequent load, its first driver WRAM write and its first write touching Link’s current HP. The session log names the `*.inputs.jsonl` receipt. To check a report, supply the cartridge it names.

```sh
python3 Scripts/Agents/native_session.py check-inputs "$INPUT_LOG" --rom "$REPORTED_ROM" --no-wram-writes
```

A ROM mismatch, observed WRAM write or missing completed receipt returns nonzero. Omit `--no-wram-writes` when inspecting a deliberately prepared or assisted run. Initial saves and subsequent loads are listed with their hashes and local frame numbers. A prepared SRAM can pass the no-write check. Its items still have the ancestry of that SRAM. The check covers calls through the recording LakeSnes Python wrapper across the consoles in this command. Use the main console’s evidence when a driver also runs lookahead consoles. Custom drivers that use an older checkout or call the C shim directly can leave inputs unobserved.

New campaign receipts and bookmarks keep the main console’s inputs under `runtime_inputs`. Bookmark search shows driver writes for the episode. A driver WRAM write on a natural route changes its bookmark to fixture and follows its verified descendants. Older bookmarks retain their existing provenance and show driver writes as unrecorded.

For a new agent run, pass a completed fresh-file `run.json` to `campaign_series.py --resume-from`. Explore historical bookmark metadata through `campaign_sessions.py --find`.

To add a bookmark to an existing campaign receipt, run
`python3 Scripts/QA/campaign_sessions.py --owner "$AGENT_NAME" --out "$FRESH_AFS_DIR" --bookmark "Forest Owl before the sword" "$EPISODE/run.json"`.
This indexes the existing state and screenshot without copying them.

Each play session owns its temporary ROM and process group. Episode inputs and observations append to a recovery journal. On completion the runner writes one final receipt and removes the journal. Repeated identical pictures reuse an image within an episode. Decision, frame and wall-time limits bound each run. The 128 MiB default storage threshold stops the series before it starts another episode. `retained_bytes` gives the measured size of its output. A managed local model uses links to cached weights and the runner releases its instance on exit.

`series.json` distinguishes an observed objective, exhausted budget, a blocked policy, and a worker error. `resume_receipt` points to the last completed checkpoint. A navigation block is evidence about this player at this save. Inspect `coverage.md`, `review.md`, and the controller replay before recording a design issue.


## Check a scene

Use `Scripts/QA/scene_check.py` for each screenshot sent as proof. It reads the picture, VRAM, CGRAM, OAM and WRAM from the same paused frame. It writes uncropped nearest-neighbour `_1x`, `_2x` and `_3x` PNGs. The label strip gives the cart SHA, frame, room or area and Link's position. It also writes `_sheet.png` (768 px wide, at most four panels, boxed by severity) and `.findings.json`. Send the sheet and give the findings counts. It never writes a ROM. During capture the console receives only controller input.

Capture from a pilot or walk state, or from a battery and tape, under the usual session wrapper:

```sh
python3 Scripts/Agents/rom_guard.py check --rom "$CART"
python3 Scripts/Agents/native_session.py run --lane lakesnes --owner "$AGENT_NAME" --purpose "scene check" \
  --run-dir "$RUN" -- python3 Scripts/QA/scene_check.py capture --rom "$CART" --state "$STATE" \
  --tape "$TAPE" --at 1,120 --out "$OUT" --label "D4 \$12B Main Drain" --provenance fixture
```

`--state` takes a LakeSnes state (pilot `.bin`, walk `.state`). `--sram SAVE --boot` cold-boots a battery by controller instead. `--tape` takes a pilot tape (`{"actions": [[n, "BTN+BTN"], ...]}`) or a route tape v2. `--at` counts frames after the start, and frame 1 is the first rendered frame. For Mesen proofs, `Tests/native/kydrog_farore_proof.py --scene-check DIR` writes a `.scene.gz` for every snap. Check saved dumps with `scene_check.py analyze DUMP... --rom CART`.

| Severity | Kind | Meaning |
|---|---|---|
| error | `wrong_sheet` | A live sprite draws from slot X, its rule needs sheet S, and VRAM holds Y (the runtime "needs slot X, loaded Y"). |
| error | `half_loaded`, `unloaded_tile` | A drawn tile differs from its loaded sheet in some rows, or its VRAM is blank. |
| error | `palette_row_black` | Every colour a drawn tile uses is black in its CGRAM row. |
| error | `subject_outside_visible`, `subject_missing` | Link or the `--subject` sprite leaves x 0..255 / y 24..216. |
| warn | `oam_outside_visible`, `under_hud` | A drawn OAM entry crosses the rule-4 frame or sits in the HUD band. |
| warn | `not_drawn` | A live slot on screen draws no OAM. Declare a deliberate trigger with `--invisible F2:4@1312,3264`. |
| warn | `subject_outside_safe`, `cut_off`, `foreign_tile` | Subject outside the 16 px inset, a sprite cut by the edge, or a tile from another sheet. |
| info | `custom_slot`, `slot_override`, `placed_not_loaded`, `palette_row_mismatch` | Streamed art (not judged against ROM sheets), a runtime sheet swap, a placed z3ed sprite with no slot, or OAM palette ≠ `$0F50`. |

The header line `OBJ pixels vs VRAM` reports how many opaque sprite pixels in the picture match VRAM and CGRAM decoded for that frame. A value near 100% shows the picture comes from that frame. Colour math on OBJ palettes 4-7 (for example the Zora dive) is excluded. Followers such as Farore are drawn but have no sprite slot, so frame them by eye or with a named `--subject`. `python3 Scripts/QA/scene_check.py selftest` runs `Tests/test_scene_check.py`.

## Inspect a reported obstruction

Use the player’s room, travel direction, inventory and room-local **8-pixel** foot tile. Room IDs are hexadecimal and coordinates are decimal. Set `ROM` to the cartridge or authoring copy under review and `PROJECT` to its matching Yaze descriptor.

```sh
python3 Scripts/QA/prewalk.py --rom "$ROM" --project-context "$PROJECT" --z3ed ~/.local/bin/z3ed \
  --inspect 3B 6 24 --approach north --inventory "0 small keys" --format json
python3 Scripts/QA/prewalk.py --rom "$ROM" --project-context "$PROJECT" --z3ed ~/.local/bin/z3ed \
  --inspect 7F 30 29 --approach north --inventory "Treasure Key"
```

On the December 2 authoring snapshot, the first tile intersects the `$F98` key block and the room chest list is empty. It accepts a small key from above or below. The second intersects several object bounds including the `$FB1` big chest. Its reward ID is `$21` (Oracle’s Roc’s Feather). The `$01EC19` big-chest check uses the dungeon Compass bit, set by the Treasure Key in `$4E`. The Big Key in `$8F` serves the boss door.

Read the layer, blockset, tags, catalog label source and collision replay state together. For changed art, compare entrance-bound `dungeon-render --graphics-entrance` kit and donor at player scale. Bring the matching successful and failed approaches to the room owner. Only a recording can establish Link’s equipment, shutter state and the outcome on that attempt.

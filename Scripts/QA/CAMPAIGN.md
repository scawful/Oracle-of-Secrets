# Local campaign playtesting

Use the campaign player to watch what a first-time player can discover in Oracle of Secrets. It runs a private copy of the input ROM in LakeSnes. The player gets native screenshots, controller history, and a description of visible pixel changes. A separate observer records the game location and player coordinates for later verification.

## First playable inputs

Start with a blank cartridge. On the native Oracle menus the player can open the highlighted file with Start, enter one letter with A, finish the name with Start, and open the new file. A screen-based helper performs those menu inputs and records its decisions as `menu_helper`. The model chooses exploration inputs. It releases the buttons during completely black frames. The receipt records a menu choice in `controller_intent` alongside the button actually pressed.

Check one dialogue advance and one directional move. For movement, replay the same starting frame with the buttons released for the same duration and compare Link's final position. This lets an opening cutscene move the camera or characters without earning credit for a walk.

## Play consecutive episodes

Start the cached vision model using [the local setup and cleanup instructions](CAMPAIGN_LOCAL_MODEL.md). From the Oracle checkout, set `OOS_CAMPAIGN_ROM` to an existing private ROM. This example creates a fresh AFS directory and plays two short episodes. The second begins at the exact frame where the first ended.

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

Use `--sram /path/to/private.srm` for a cartridge-save starting point, or `--resume-from /path/to/episode/run.json` for an exact exported checkpoint. Supplied SRAM has its own provenance. A walk that begins with equipment or crystals already saved cannot establish how the player earned them. A checkpoint ties the ROM digest, runtime fingerprint, emulator state and final keyframe to the next episode.

For a single episode, use `campaign_play.py` with `--mode model --perception vision --export-checkpoint`. It also accepts `--fresh-memory` when resuming for a new first-time experiment, or `--mode scripted --script down,down,a` for a reproducible control. OCR perception uses local Tesseract English data and transcribes text only. LakeSnes can be supplied with `--lakesnes` or `OOS_LAKESNES`.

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

## Cost and interpretation

Only one episode runs at a time. The series has an overall deadline, each episode has frame and decision limits, and individual model calls have timeouts. Each step retains a small PNG and a JSON input record. Checkpoint export retains one emulator state per episode. The temporary ROM copy is released on exit. After review, use the model cleanup command in the setup guide.

The player can make a poor choice, including repeatedly pressing a button at a wall. When the same direction was tried twice and the last before/after screenshots are pixel-identical, the vision player chooses among the other controls for one turn. A stalled agent is a reason to inspect its inputs and compare a scripted run. The model's design comments are hypotheses. Use the linked frames and measurements to decide which findings deserve a replay.

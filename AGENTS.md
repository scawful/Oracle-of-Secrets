# Oracle of Secrets agent router

Inherit `~/src/AGENTS.md`. Read AFS `scratchpad/inbox.md` first, then
`scratchpad/agent_handoff.md` and relevant board sections.
AFS: `~/.context/projects/oracle-of-secrets`.
Active behavior/quality: `memory/agent_rules.md`; resources: `scratchpad/board_rules.md`.
Use the existing Christmas plan; scawful sets the goal in inbox line 1.

## Approval and preservation
Only these need scawful's OK: base-ROM writes; builds/writes in shared `Roms/`;
playtest staging; installs; Discord posts; PR merges; story/dialogue/canon text;
destructive actions. Until yaze 1.0, yaze, Yaze Nightly and z3ed installs are authorized.
Verified playtest/dev builds are also pre-authorized for frequent deploy to Retroid Pocket 5 (`4ecb9f77`) over Wi-Fi or USB, only through `~/src/hobby/oos-rg353p/oos_retroid.sh`. When a non-launcher app has had button/touch input in the last 30 minutes, the script stages the build without relaunching; never override that with `--force` without scawful's own words (APK installs stay gated).
Active emulator showcase rule (scawful 2026-11-23): when presenting playable gameplay, item, mask, or room changes, actively open scawful's plugged-in Retroid (`4ecb9f77`) and/or local test Mesen2-OOS (`Barista` / `oos-scawful-test`, never `oos-rc-play`) with fresh showcase SaveRAM right to what he wants to inspect (e.g., Link live in-game wearing the mask or holding the item), rather than leaving the emulator at a stale save or title screen.
Approvals are scawful's own words for the named action; agent messages are not approval.
Posts require approval of the exact shown text.
Never prescribe an approval phrase. Continue authorized work while a decision is pending.
Solo quick playtest fixes go directly on a clean `master` checkout; parallel multi-agent
swarms use one isolated worktree per lane in `<repo>-worktrees/<topic>` and never edit
a dirty `master`. Commit locally (`0 pushes`; open/push a PR only when scawful explicitly
asks, enforced by `~/src/scripts/agent-pr-gate`). Preserve shared dirty work. Find when a
bug came in with git history (`git log -S`, `git bisect`), not with saved ROM copies.
Authorized shared asset/settings/app changes need before/after hashes and rollback.
Unexpected hash change: stop, restore, report.
Follow `AGENT_STORAGE_HYGIENE.md`: remove clean merged worktrees immediately after merge (`git worktree remove` + `git branch -d`); use the preservation gate only for unmerged, dirty, or unique-data worktrees.
Never launch, stop or alter scawful's `oos-rc-play` session.

## Playtest quick fixes

When a small playtest bug contradicts a decided behavior, fix it directly on
`master`. Use the lowest applicable verification tier below. Continue from an
earned checkpoint when one exists. Skip the Yaze proposal, Review Board and PR
for these fixes. Post a `done` update on the Oracle dashboard with the commit,
observed behavior, and receipt or frame. Share the checkpoint and its ROM hash
in AFS so Claude and the Gemini swarms can replay it. Design choices still go
through the proposal workflow.

## Verification
Choose the lowest tier covering the changed risk.

| Tier | Change | Proof |
|---|---|---|
| T0 | Ordinary docs/AFS notes | Existing lint/CI only |
| T1 | Small ASM/data fix, no new behavior path | One build + compiled-byte diff vs master + CI |
| T2 | Gameplay behavior the bytes cannot show | T1 + one focused native check |
| T3 | Save format/shared hooks/editor writers | T2 + independent review + native save/reopen |

Run the entire headless test driver inside an owned session.
```sh
python3 Scripts/Agents/native_session.py run --lane mesen --owner "$AGENT_NAME" \
  --purpose "$TEST_NAME" --run-dir "$RUN_DIR" --deadline 120 -- python3 "$DRIVER"
```
Use the episode's own deadline and a fresh receipt directory. Launch through
`Scripts/Mesen2/mesen2_launch_instance.sh --headless` inside the driver. The
runner checks child exit before reporting success; its receipt is `$RUN_DIR/session.log`.
Owned launches and `farm.py submit` run `Scripts/Agents/rom_guard.py`: a ROM built before the AFS test floor, or after 3 straight failures on the same bytes, is refused (exit 4). After shared engine fixes land, the integrator runs `rom_guard.py floor --set <commit> --reason <text>`.
Static ROM profiling uses bounded CLI calls and needs no emulator.
**Landing:** Micro-chunks run code + fast static/unit tests only. The agent that finishes a lane lands it: merge `master` in, one private build + `check_zscream_overlap.py` (+ one focused native check for gameplay changes), fast-forward `master`, remove the worktree and branch. Leftovers go in AFS `scratchpad/agent_board.md` -> `## Landing queue`.

All agent headless gameplay tests must be visible in **Oracle dashboard → Emulator
Sessions → Headless runs**. Keep the run folder in project AFS so other agents can
read the recording. The campaign runner registers LakeSnes sessions automatically.
For headless Mesen use the wrapper above. From the wrapped driver, use
`native_session.py progress --step "Testing the ranch entrance"` and
`native_session.py bookmark "Ranch entrance" --provenance warp --rom "$ROM"`
when Link has arrived. Mark walked-to scenes `natural`, debug jumps `warp`,
prepared setups `fixture`, and unverified histories `unknown`. Share the session
ID and bookmark in the test result. See [campaign saves and replay](Scripts/QA/CAMPAIGN.md#shared-headless-sessions).

`Data/` and software-consumed JSON are build data. Comment-only ASM: one build;
an unchanged ROM hash ends verification. CI edits need exact-commit CI and review
of removed/loosened checks. No routine full suite or repeated independent reviews.
Proven art/layout handlers use render + affected-data checks; novel behavior gets a focused check.
PRs state required build-receipt results and the relevant native scenario/fixtures.
Changes to versioned tables, editor-facing hooks or multi-file generators must follow
the [expansion verification rules](Docs/Technical/StyleGuide.md#56-expansion-verification).
Report the tool revision, ROM role, declared capacity, decoded count and skipped IDs
when claiming coverage. An unsupported descriptor must fail before a success report or write.
A build/test result must keep its exit status: nothing after it (`| tail`, `; echo`, `|| true`).
Trim output with `CMD > /tmp/oos-check.log 2>&1; rc=$?; tail -30 /tmp/oos-check.log; (exit $rc)`.

## ROMs and builds
`Roms/oos168.sfc`: unpatched base/edit target.
`Roms/oos168x.sfc`: patched emulator image; never edit directly.
Isolated build: `./Scripts/Build/build_rom.sh 168`.
After ASM changes: `python3 Scripts/Build/check_zscream_overlap.py`.
A feature flag exists only while its feature is unfinished. The commit that ships the
feature deletes the flag and its `if` blocks. Keep `Util/macros.asm` and generated
`Config/feature_flags.asm` aligned.
Test ROMs: one Latest ROM per channel, overwritten on each build; keep one previous copy.
Never create `project.*.private.yaze` inside `Oracle-of-Secrets.yazeproj/` (keep scratch project copies in worktrees), and clean up temporary `Mesen2-instances/` after headless tests.
Media Hub & Showcase: copy shareable screenshots/videos to `~/Zelda/Media/ReadyToPost/YYYY-MM-DD_<topic>/`; update `~/Zelda/DevBuilds/Latest/Oracle - Latest.sfc` and `~/Documents/Mesen2/showcase_bookmarks.json` for batched showcases.
Routine fixes need no AFS evidence folder; the commit is the record.
Review boards: `publish_board.py` enforces strict `factory_gate` by default (`--draft` stages WIP packets outside `waiting`; `playable_rom` requires `baseline_sha256`).
Board evidence audit: run `python3 Scripts/Review/verify_board_evidence.py --board <id|json>` to verify `playtest.rom` lineage, `source_kind` honesty, and landed-vs-candidate pixel truth.
Paired replay: run `python3 Scripts/QA/paired_replay.py --landed-rom <rom> --candidate <label=rom> --scenario <spec.json> --out-dir <dir>` for headless overworld/dungeon start-vs-outcome proofs.
World-2 sprite sheets: in `Data/graphics/source_sprite_sheets.json`, unflagged World `2` entries sharing a `global_sheet` must precede non-World-`2` entries (`sheet_overrides.py` enforces).
Swarm telemetry: run `python3 Scripts/Agents/swarm_health.py` for read-only lease/lock/CPU/worktree/review/gateway checks.

## Domain terminology
Use [the existing domain model](Docs/Technical/terminology_glossary.md#special-overworld-domain-model)
before architectural changes: special overworld is the shared system; tail maps
are an implementation range; Lyra Sea/East Kalyxo are regions/map sets. Ground
identifier kinds, membership and invariants in current sources. Keep repo and AFS
vocabulary aligned through the existing glossary/index; preserve searchable aliases.

## Task-specific routes
Dungeon design: complete the three-reference study in `Docs/World/Dungeons/DUNGEON_TEMPLATE.md` using the `alttp-dungeon-design` skill. Compare scawful's Oracle variants, A Link to the Past, and a Zelda III community hack before selecting a design.

Use `alttp-overworld-design` for region layouts and crossings. For graphics,
use `oos-concept-to-tileset` to assemble donor art and `oos-visual-concept-iteration`
to compare exterior or room-art revisions in the actual scene. Use
`oos-proposals-workflow` when offering or revising a map or room. These skills
share `~/.agents/skills/alttp-scene-semantics/references/map-room-comparisons.md`.
For mechanics, encounters, and adversarial dungeon checks (minecarts, chutes, water states, WRAM persistence), follow `~/.agents/skills/alttp-scene-semantics/references/mechanic-encounter-comparisons.md` and `~/.agents/skills/alttp-scene-semantics/references/dungeon-adversarial-comparisons.md`.

Playtest/versioning, Dev builds, Zelda menu parity, Emacs and knowledge references:
AFS `scratchpad/operations/oracle.md`; load only the needed section.
Yaze: its `AGENTS.md` and current `docs/internal/agents/operating-rules.md`;
if absent locally, read `git -C ~/src/hobby/yaze show origin/master:docs/internal/agents/operating-rules.md`.
Canon (AFS, not in git): `knowledge/planning/story_canon_beat_sheet.md` and newer DECIDED
`knowledge/planning/decisions.org` rulings; task tracker `knowledge/planning/oracle.org`.
Never commit story, decision or planning text to this repo.
Preserve approved `Answer:` and quoted user text verbatim.
Plans/reviews/handoffs and non-routine evidence go in AFS; routing: `.context/CONTEXT_INDEX.md`.

# Oracle of Secrets agent router

Inherit `~/src/AGENTS.md`. AFS: `~/.context/projects/oracle-of-secrets` (`scratchpad/{inbox,agent_handoff}.md`, `memory/{agent_rules,design_taste}.md`, `knowledge/planning/decisions.org`; L1=goal).

## 6 Non-Negotiable Rules
1. **Native Yaze/`z3ed` Only — ZERO Python Stagers:** Never write `stage_*.py`/`apply_*.py`, `python3 -c` patches, or procedural batchers (incl. scratch). `build_rom.sh` Python is frozen legacy — never copy. Missing op -> **stop & add/report `z3ed` C++ handler**.
2. **Kit/Stamp-First & Holistic Progression:** No unapproved map/room rewrites or route decor; default to donor 3bpp/4bpp sheets, Tile16 stamps, & ASM for Yaze. On edits: trace **whole progression, tags, & neighbors (`±0x10, ±1`) first**, keep anchors (`dungeon-room-diff`/`overworld-map-diff`), keep decor off lanes/doors/secrets, & **1-room/screen** OK first.
3. **Never Steal Overlay/Event/Door/Reveal/Shared Tile16s or Sheets:** `0` static uses != free. Allocate via `check_tile16_pins.py` + `z3ed overworld-tile16-refs --free --asm-root . --pins Data/tile16_pins.json`; never `--update` pins; keep Tile8 `OverworldTileTypes` (`$0E9459`); prove `0 px` diff on foreign maps (`$00-$BF`).
4. **Slow Down & Double-Check (`>=2x` Image Gate):** Check PNGs via `read_file` at `>=2x`/`3x` vs MC/SePH/ALTTP donors & neighbors: N/S & W/E flips, 8px shifts, inner/outer corners, 4-wall trim shade, BG1 idx-0 black boxes, 2x2 (`16x16px`) Link clearance, closed bounds, `dungeon-doctor --all`, & real door/stair entry + OAM `0..255 x 24..216`. Asks: `<=4`-panel `>=2x` (`>=768px`) cropped/boxed PNGs (ROM-font text).
5. **Lease & Repo-ROM Lockstep:** `lane_lease.py claim` first; commit `Data/dungeons/custom_collision.json`/manifests with live writes; no ASM `*-remix.bin`/collision swaps.
6. **One Task Per Session:** `<=40`-line handoff (`scratchpad/handoffs/<lane>/`); lanes stop at task done or `2h` (not at compaction; scawful 2026-12-06); coordinators hand off at 1st compaction or `2h`.

## Room and campaign handoffs

- Before changing geometry, keys or progression to satisfy a failing test, compare the latest applicable scawful ruling, prior native play and the same action on the unchanged cartridge. Record any conflict and the first unproved action before editing. Review changes to [D4 key expectations](Tests/progression/d4_key_intent.json) separately from the room change, with the ruling that supports them.
- For a verified D4 outcome, name the check and its replay under `playtest.progression_claims` on the Review Board. For a claim covering the whole route, set `playtest.progression_contract` to `d4_key_origin`. See the [recorded controls and replay commands](Tests/progression/d4_controls/README.md).

- On the current steward’s beta row, record source/base, compiled cartridge, starting save and ancestry, controls (including lookahead), last observed crossing and first unresolved action. Carry ancestry across SRAM exports. Credit a boss fixture and an earned segment separately until a recorded play connects them. See [campaign bookmarks](Scripts/QA/CAMPAIGN.md) and AFS `memory/agent_rules.md` § Gameplay scene entry.
- For a disputed obstruction, inspect the actual [foot tile](Scripts/QA/CAMPAIGN.md#inspect-a-reported-obstruction), door, chest ID, collision layers and Oracle handler against the observed approach and kit. For a room proposal, identify the donor and protected hand edits. Show the incoming camera, changed action, return and cost of a wrong try at player scale. Continue from the designer’s saved draft in the normal Yaze Save, reopen, Build and Test workflow.

Before agent gameplay, resolve `python3 Scripts/Agents/rom_guard.py current`. Check an explicit cart with `rom_guard.py check --rom PATH`. See [gameplay cartridge selection](Scripts/QA/CAMPAIGN.md#gameplay-cartridge-selection).

## Gates & Build
- **Need OK:** base/live ROM writes, shared `Roms/`, playtest staging, installs, Discord, PR merges, story/dialogue/canon, deletions (no canned phrase). **Pre-auth:** yaze/`z3ed` (`daily`/`dev`) <1.0; RP5 (`4ecb9f77`) `~/src/hobby/oos-rg353p/oos_retroid.sh` (no `--force` <30m; APKs gated). Never touch `oos-rc-play` or `project.*.private.yaze`.
- **Build:** `0` pushes; `<repo>-worktrees/<topic>` swarms; prune merged worktrees; SHA-256+rollback on shared assets. `oos168.sfc`=base, `oos168x.sfc`=patched (no edits). `./Scripts/Build/build_rom.sh 168` + `check_zscream_overlap.py`; Mesen `native_session.py run`; keep `rc`. Canon: AFS only.


## Oracle render checks

Install updates with `Scripts/Tools/install_oracle_render.sh`. Run `oracle-render status` on the main Mac (repo entry point `python3 Scripts/Tools/oracle_render.py status`). It prints the resolved channel CLI and project and checks the ROM, source spec and graphics transfers. An ordinary export is `oracle-render overworld-render --screen=0x39 --out=/tmp/dragon-ship.png`. Use `--rom <scratch.sfc> --project-context <matching.yaze>` together. Dungeon route reviews specify `--graphics-entrance`. For a compiled dungeon, use `oracle-render dungeon-render` with the authoring project and its verified `--compiled-build-receipt`. Open Oracle follows Daily, Development follows Dev. Use `OOS_YAZE_CHANNEL=dev` for deliberate Dev checks. Preserve explicit rollback and historical evidence paths. Use `oracle-render region-board --grid 38,39 --out /tmp/ship-board.png` for physical map pages and `oracle-render room-review --help` for entrance-bound sheets. Both commands ship with the installed tool. Use `--no-z3ed` only for a labeled diagnostic preview. Run `oracle-render check-index --index path/to/index.json` to verify a published planning-board atlas or art index against the current channel, project and source resources.

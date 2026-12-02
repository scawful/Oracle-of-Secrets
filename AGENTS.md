# Oracle of Secrets agent router

Inherit `~/src/AGENTS.md`. AFS: `~/.context/projects/oracle-of-secrets`. Read these when your task needs them: `scratchpad/inbox.md` (line 1 = scawful's goal), `scratchpad/agent_handoff.md`, `memory/agent_rules.md` (full rules, checks, tiers), `memory/design_taste.md`, `knowledge/planning/decisions.org`.

## Gates
- **Need scawful's OK:** base/live ROM writes; shared `Roms/` builds; playtest staging; installs; Discord posts (exact text); PR merges; story/dialogue/canon text; destructive actions. Ask with a readable image. Never prescribe an approval phrase.
- **Pre-authorized:** yaze / z3ed installs until yaze 1.0; Retroid Pocket 5 (`4ecb9f77`) deploys via `~/src/hobby/oos-rg353p/oos_retroid.sh` (no `--force` within 30 min of input; APK installs gated).
- Never launch, stop, or alter `oos-rc-play`.
- Commit locally, 0 pushes. Parallel work uses `<repo>-worktrees/<topic>`; never edit dirty `master`. Preserve dirty work. Remove clean merged worktrees.
- Shared asset/settings changes: before/after SHA-256 + rollback.

## Build & verify
- `Roms/oos168.sfc` = edit target; `Roms/oos168x.sfc` = patched image (never edit). Build `./Scripts/Build/build_rom.sh 168`, then `python3 Scripts/Build/check_zscream_overlap.py`.
- Tiers T0–T3 and landing steps: `memory/agent_rules.md`. Headless Mesen only through `Scripts/Agents/native_session.py run`.
- Keep exit status: `CMD > /tmp/oos-check.log 2>&1; rc=$?; tail -30 /tmp/oos-check.log; (exit $rc)`.
- Never create `project.*.private.yaze` inside `Oracle-of-Secrets.yazeproj/`.

## Routes
Domain skills (`alttp-*`, `oos-*`) and `Docs/` cover design and terminology. Canon lives in AFS only, never commit it; preserve quoted user text verbatim.

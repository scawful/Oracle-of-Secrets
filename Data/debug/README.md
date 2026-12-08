# Data/debug: shared debug data for Mesen2-OOS desktop, Android and tools

Test data read by the Mesen2-OOS desktop tools pane, the Android handheld build
(copied into the APK by Gradle `syncOracleData`) and `tools/oos_client`
(`checkpoint`, `warp-entrance`, `warp-area`). Not built into the ROM.
Conventions: mesen2-oos `docs/oracle_shared_conventions.md`.

| File | Schema | What | Source of truth |
|------|--------|------|-----------------|
| `warps.json` | `oracle-debug-warps/1` | 80 named entrances (dungeon, shrine, town, cave) and 36 overworld areas | Generated from the ROM and `Overworld/entrances.asm` |
| `checkpoints.json` | `oracle-debug-checkpoints/1` | 41 checkpoints (26 story/boss, 15 jumps) plus TODO rows | Hand-written; every write cites a file:line or beat row |
| `presets.json` | `oracle-debug-presets/1` | FULL in-place kit, 9 milestone kits, and the `all_items_no_progress`, `soaring_debug`, `zora_temple_debug` loadouts used by `oos_ui_macros.json` | Hand-written; moved from mesen2-oos Android assets 2026-12-07 |
| `save_fields.json` | `oracle-debug-save-fields/1` | 279 editable save fields (items, songs, dungeons, story flags) with companion writes (`also`) | Hand-written; every `symbol` must resolve to `addr` in `Core/sram.asm` (+ `Items/magic_rings.asm`, `Masks/korl_mount.asm`) |
| `save_state_library.json` | `version: 1` | Curated `.mss` states under `Roms/SaveStates/library` | Hand-curated |

## Validate

```bash
python3 Scripts/Validate/check_debug_data.py          # errors fail, known gaps warn
python3 -m pytest -q Tests/test_debug_data.py
```

Rules it enforces: each `checkpoints.json` / `presets.json` write has exactly one
of `value`, `set_bits`, `clear_bits`; `after`, `base_checkpoint` and locations
resolve; `save_fields.json` keys are unique snake_case and symbols match the ASM.
It also warns about `Menu/menu_debug.asm` warp presets missing from `warps.json`.

## Use

```bash
C="python3 Scripts/Mesen2/mesen2_client.py --socket /tmp/mesen2-<instance>.sock"
$C checkpoint --list
$C checkpoint d4-entrance          # writes WRAM + active SRAM slot, then warps
$C warp-entrance d1                # id (0x26, 26) or name ("village shop")
$C warp-entrance --list shrine
$C warp-area 0x40                  # area id or name
```

In Mesen2-OOS: Oracle tools pane (Cmd/Ctrl+Shift+O) → Warp (search box),
Checkpoints (Jump asks for confirmation), Items, Flags.

## Checkpoint rules

- `after` chains checkpoints: a checkpoint applies every write of its
  ancestors first, oldest first. `intro-bed` resets the story bytes, so every
  chain is deterministic for the bytes it touches. Bytes no checkpoint names
  (bombs, rupees, bottles, keys) keep their current values.
- Write ops: `value` (store), `set_bits` (OR), `clear_bits` (AND out).
- `inferred: true` marks a guess; its `why` says what it rests on (mostly
  heart counts and the Meadow Blade sword level).
- Save-slot safety: the writes go to WRAM `$7EF000-$7EF4FF`, then that block is
  copied to the **active** SRAM slot (main + mirror, new checksum). Other slots
  are untouched. The panel asks before it writes.
- Crystal bits follow the 2026-09-26 fix: D1 = `$02`, D6 = `$01`
  (`AFS scratchpad/archive/repo-slim-2026-10-06/repo/Docs/Debugging/Issues/world_map_icons_2026-09-26.md` section 5.0).
- The storm bit (`OOSPROG2` `$80`) stays set in the Abyss and is cleared at
  `kalyxo-return`, as in the current `Overworld/storm.asm`. On b17 and older
  builds the Abyss checkpoints therefore show rain.
- `abyss-owl` uses `EonOwlFlags` (`$7EF3A7`, read only with
  `!ENABLE_EON_OWL_ONE_SHOT = 1`). The arrival Owl is a `todo` row until it is
  placed in the ROM.

## Warp mechanisms (verified on `oos-v0.9.0-b17`, headless Mesen2)

| Target | Path | Leaving again |
|--------|------|---------------|
| Entrance, from overworld play | Vanilla door entry: `$010E` = entrance, `$10` = `$0F`, `$010C` = `$06` | Houses return to where Link stood |
| Entrance, from indoors | Death-continue reload: `$010E`, `$010A` = 1, `$1B` = 1, `$10` = `$05` | Dungeons/caves use the exit table |
| House entrance (rooms `$0100-$017F`), from indoors | Area warp to the door's area first, then the door entry | Back to that area |
| Overworld area | Dungeon-exit load: `$A0` = an `UnderworldExitData` room, `$10` = `$08` | n/a |

Checkpoints at an area reload through an entrance first, so the HUD hearts and
follower graphics (Impa) are rebuilt.

## Limits

- Areas without a dungeon/cave exit room are not warpable (for example `$2A`,
  the western forest where Farore stands). `warp-area --list` shows the 36
  that are.
- Special areas `$80+` are excluded from `warp-area`. The exit-table load
  skips their setup. `village-impa` and `kalyxo-return` therefore land in the
  village and outside the Hall of Secrets. `Util/item_cheat.asm` can load
  `$80-$BF` through the cached-exit record when `ENABLE_DEBUG_TOOLS` is 1
  (X and Y both 0 pick the camera-bounds interior). The b67 image keeps that
  flag at 0, so `$3CB400` is empty. `fly` writes the older `$7E074C` mailbox
  and times out. Garrison `$83+$8B`, Sea Zora `$90+$98`, Deku `$A8+$A9`, and
  Goron Desert `$B0/$B1/$B8/$B9` stay in `todo`.
- Warps need normal play (module `$07/$09/$0B`, submodule 0): close text boxes
  first. Follower `$02` makes the game load the spawn point; the warp refuses.
- Mesen2 builds without the SPC state-load fix (`Spc::AfterStateLoad`) hang in
  the song upload on the first warp that changes song bank after loading a
  save state. Boot the ROM fresh, or use a build with the fix.
- `entrances.asm` area comments disagree with the ROM door table for 15
  entrances (for example Link's House: comment `OW 32`, ROM area `$33`). Each
  such entry has a `note`; the ROM value is used.

## Regenerate `warps.json`

After entrance or exit edits, from the mesen2-oos checkout:

```bash
python3 tools/oracle_cheats/gen_warps.py --oracle ~/src/hobby/oracle-of-secrets \
  --rom Roms/Playtest/oos-v0.9.0-b17.sfc
```

Headless check (copied ROM + copied .srm; every checkpoint rewrites the active
slot):

```bash
python3 tools/oracle_cheats/test_cheats_headless.py --socket /tmp/mesen2-<instance>.sock --boot
```

## Moosh debug macro

`experimental_playtest_macros.json` includes `moosh_soaring_here`: **grant all six
songs and select Song of Soaring**. It writes Ocarina progression `$7EF34C=07`,
saved song `$7EF3AB=03`, and current song `$7E030F=03`. This is an intentional
debug grant, not a song-acquisition check; it does not change position, world,
health or mask form, and adds no `sync_sram` step.

Use it outdoors in the Dark World, equip the Ocarina in the normal menu, then
press Y to transform into Moosh. Moosh's A flight requires the Pegasus Boots;
this macro does not grant them. Playing Soaring indoors or in the Light World does not
prove the Dark World transformation.

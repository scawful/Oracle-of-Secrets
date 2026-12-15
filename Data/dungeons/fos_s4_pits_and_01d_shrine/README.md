# Fortress of Secrets (Stage S4) — `$02D -> $03D` Pit Fix + `$01D` P5 Shrine Entry

Target live editable ROM SHA-256:
`5fb5617ddd0ed7d6be3886092b2e8d952271faed7714ebaf835cf9588f46be4b`
(`~/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/rom`)

> **Rule-5 Lockstep Sequencing:** `Data/dungeons/custom_collision.json` (room `0x2D` 4 curb cells) and `Tests/test_fos_holewarp_landings.py` (strict PASS, `@unittest.expectedFailure` removed) on branch `agy/fos-pits-01d-shrine-1214` MUST land in lockstep with Justin's approved live ROM writes below + `promote_live_rom.py reconcile --rebuild --apply`. Never write the live ROM without Justin's approval and `promote_live_rom.py preflight`.

## Part 1 — FoS (c): Fix all 7/152 bad `$02D -> $03D` pit landings

- **`$02D` (Pit Connector):** Set the 4 NE stair-flank pocket cells `(45,13),(45,14),(50,13),(50,14)` to solid curb `0x01` (`0px` visual art diff; isolates the 4 landings that previously hit `$03D`'s stair rails `02/22`; fall-edge cells drop `152 -> 148`).
- **`$03D` (Silver Arrows Sanctuary):** Shift both north `0x05E` fire-shrine blocks `+2` south symmetrically (`idx 44: (22,32)->(22,34)`, `idx 45: (38,32)->(38,34)`) and shift `idx 5: 0x0C5` purple basalt floor `(24,34)->(24,32)` so all 4 corners fill cleanly with zero tan-carpet notch. Clears all 3 west-island landings `(22..24, 33)` -> **`0/148` bad landings**.

### Guarded Live Commands (FoS (c))
```zsh
LIVE_ROM="$HOME/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/rom"
PLAN_DIR="Data/dungeons/fos_s4_pits_and_01d_shrine"

# 0. Preflight (mandatory)
python3 Scripts/Agents/promote_live_rom.py preflight

# 1. Dry-run both plans against live 5fb5617d
z3ed dungeon-apply-object-plan --rom="$LIVE_ROM" --plan="$PLAN_DIR/plan_3d_move_blocks_live_5fb5617d.json" --dry-run
z3ed dungeon-set-collision-tile --rom="$LIVE_ROM" --room=0x2D --tiles="45,13,0x01;45,14,0x01;50,13,0x01;50,14,0x01" --dry-run

# 2. Apply after Justin approves (live ROM only; backup created automatically by z3ed)
z3ed dungeon-apply-object-plan --rom="$LIVE_ROM" --plan="$PLAN_DIR/plan_3d_move_blocks_live_5fb5617d.json" --write
z3ed dungeon-set-collision-tile --rom="$LIVE_ROM" --room=0x2D --tiles="45,13,0x01;45,14,0x01;50,13,0x01;50,14,0x01" --write
```

## Part 2 — FoS (b): `$01D` P5 South Shrine Real Playable Entry (Justin Taste Option)

Honors Justin's 2026-10-18 intent (*"P5 is optional: the shrine holds a reward, and the path to Dark Link does not need it"*), contrasting against the held shortcut `fos-followup apply_b.sh` (which leaves the P5 shrine sealed and drops a `10 Arrows` chest directly in the upper hall at `(36,23)`).

- **Option A (Recommended — Playable P5 Shrine):**
  - Native `layout=4` split-wall doorway pair: `South pos=1 (30,26)` + `North pos=7 (30,36)` (`0x00` Open Rites Archway shown on review board, OR `--type 0x28` Bombable Secret Wall if Justin prefers a secret). Verified in `usdasm` `bank_02.asm` (`RoomQuadrantLayoutValues` layout 4 = two wide horizontal halves) and `bank_07.asm` (`TileBehavior_Door` `0x80` vertical quadrant transition across `y=27..38`).
  - `plan_1d_shrine_altar_live_5fb5617d.json` (5 object shifts): shifts Agahnim's Altar `idx 21 (25,39)->(25,41)`, floor `idx 22 (30,40)->(30,42)`, Chest `idx 42 (31,40)->(31,42)`, and aligns south small torches `idx 40/41 (25,56)/(37,56)->(21,56)/(41,56)` vertically beneath the tall torches. Opens a 2-tile north foyer (`y=39..40`) + 4-tile south plaza (`y=56..59`) so 2x2 Link reaches both the Chest south face `(31,44)` and Boss Door `(15,7)` bidirectionally.
  - Optional chest item choice: live `$01D` chest currently holds a vanilla Small Key (`0x24`); Justin can pick `10 Arrows` or another optional reward (e.g., Red Mail / Magic Refill / Piece of Heart).
- **Option B (Held Shortcut):** `fos-followup apply_b.sh` (do NOT apply `$01D` plan below; update `Tests/test_fos_holewarp_landings.py` to remove the `$01D` south-shrine reachability assertion if Option B is chosen).

### Guarded Live Commands (FoS (b) Option A)
> Note: `plan_1d_shrine_altar_live_5fb5617d.json` pins `rom_sha256` to `5fb5617d` for standalone dry-run. When chaining immediately after Part 1 writes, update `rom_sha256` in a scratch copy to the post-Part-1 `shasum -a 256 "$LIVE_ROM"` before `--write`.

```zsh
DOOR_TYPE=0x00   # or 0x28 for Bombable Secret Wall (Justin's choice)
z3ed dungeon-apply-object-plan --rom="$LIVE_ROM" --plan="$PLAN_DIR/plan_1d_shrine_altar_live_5fb5617d.json" --dry-run
z3ed dungeon-place-door --rom="$LIVE_ROM" --room=0x1D --dir=south --pos=1 --type="$DOOR_TYPE" --dry-run
z3ed dungeon-place-door --rom="$LIVE_ROM" --room=0x1D --dir=north --pos=7 --type="$DOOR_TYPE" --dry-run

# After Justin approves (and rom_sha256 updated if Part 1 already wrote):
z3ed dungeon-apply-object-plan --rom="$LIVE_ROM" --plan="<sha-matched-plan-1d.json>" --write
z3ed dungeon-place-door --rom="$LIVE_ROM" --room=0x1D --dir=south --pos=1 --type="$DOOR_TYPE" --write
z3ed dungeon-place-door --rom="$LIVE_ROM" --room=0x1D --dir=north --pos=7 --type="$DOOR_TYPE" --write

# 3. Rule-5 lockstep export & reconcile
z3ed dungeon-export-custom-collision-json --rom="$LIVE_ROM" --all --out="Data/dungeons/custom_collision.json"
python3 Scripts/Agents/promote_live_rom.py reconcile --rebuild --apply
```

## Verification Summary (Compiled Candidate `cand_fos_s4.sfc`)
- **Compiled Candidate SHA-256:** `21ff3070073e86ccd7b4de687b3771b535d13a7577dfede5ca25b842e42eba0d`
- **Tests (`Tests/test_fos_holewarp_landings.py`):**
  - Candidate (`cand_fos_s4.sfc`): **6/6 PASS** (`0/148` bad `$02D -> $03D` landings, 4 `$02D` flank cells == `0x01`, `$01D` 2x2 BFS from NE stair `(46,9)` reaches both Boss Door `(15,7)` and P5 Shrine Chest south face `(31,44)`).
  - Negative control (live `oos168x.sfc` `b892719e`): **3 FAIL / 3 PASS** (fails strictly on 7 bad landings, 4 flank pits `32 != 1`, and unreachable `$01D` chest `(31,44)`).
- **Room Diff / Doctor:** `dungeon-room-diff --all` touches ONLY `0x1D` (`objects+doors`), `0x2D` (`collision`), `0x3D` (`objects`); `dungeon-doctor` reports `0` new findings vs live baseline `5fb5617d`.
- **Evidence Scope:** CPU collision-map proof + compiled static gates + 2x/3x Eon Abyss GBC renders (`--graphics-entrance=0x37 --abyss-gbc`). Earned blank-SRAM Mesen2 playthrough remains owed by the sole beta operator (`140ebd6d`) after live-ROM approval.

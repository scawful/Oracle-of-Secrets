# Kalyxo Castle - Dungeon Map

**Dungeon ID:** D3 (`0x10`)
**Entrance IDs:** `0x28` (`0x56`), `0x2B` (`0x59`), `0x2A` (`0x58`), `0x32` (`0x55`)
**OW Screen:** `0x0B` (Kalyxo Castle)
**Boss:** Mothula (Room `0x29`, 7 sprites, `tag1=37`, `tag2=21`)
**Dungeon Items:** Meadow Blade (`Sword` confiscated on `$56` arrest -> reclaimed in `$54`), Big Key (`0x32` in `$80`), Master Sword Big Chest (`0x01` in `$56`), Compass (`$66`), Small Key (`$48`), Piece of Heart (`$77`), Mad Batter 1/2 Magic (`$E3`)
**Entrance Rooms:** `0x59` (West Hall), `0x56` (Central / Arrest), `0x58` (East Hall), `0x55` (Prison Escape Exit)

*Third dungeon: multi-entrance castle (`blockset=2, palette=12`) paired with an isolated stone Minish Prison Wing (`$65 -> $64 -> $54 -> $55`, `blockset=79`/`1, palette=1`).*

---

## Required design references

| Source | Build, room, and evidence | Design choice and its effect here |
| --- | --- | --- |
| **Oracle of Secrets** (author's builds & accepted proposals) | **Historical `Roms/100s/oos110.sfc`** (`$54/$64/$65` empty `0 obj`; `$55` `64 obj` w/o west doors; `$56` `101 obj`, Big Chest `0x01 Master Sword` behind TL Big Key Door; `$80` `116 obj`, Big Key `0x32`); **`Roms/150s/oos155.sfc`** (`$54` `58 obj` / 5 doors; `$55` `54 obj` + West doors `(2,15)` & `(5,47)`; `$64` `6 obj` + 2× `BlueSoldier`; `$65` `0 obj`, 1 West door `(2,47)`); **Live `base_8dd76650.sfc`** (`8dd76650`, same `$54/$55/$64` geometry, `$65` has `0 obj` + 3 stray sprites `2× $43`, `1× $1D`; `$71` `105 obj`); **Wave 5 `post-b1/w5-dungeon-d3-castle-20261122` (`b8bf54da`)** (`0x59_entry_sightline.json`, `0x56_west_hall.json`, `0x55_prison_escape.json`, `0x71_basement_br.json`, `0x48_tr_bridge.json`, `0x39_preboss_throne.json`); **V20 Pick B** (`d3_prison_art_2026-10-19/FINAL_PICK.md`, `PLAN.md`, `prison-r4.sfc` SHA-256 `ea4d0ef5`) | Keeps Kalyxo Castle's multi-entrance West/South/East wing structure (`$56/$59`, `blk=2, pal=12`), `$56` BL->TL Big Key Door gating `Master Sword` (`0x01`), `$80` basement `Big Key` (`0x32`), `$E3` Mad Batter (`0x3A`), and Wave 5's lit-brazier sightlines (`$087`) and clear `$55` escape loop. Layers V20's L-shaped inhabited `$65` cell (`layout=7`, 0 static sprites, `$11C` giant pot shrink trigger, `$F98` key block, `$F97` plinth, Minish wall holes) into `$64` guard patrol hall (`6× $005` stone door surrounds + `2× (0x6E,0)` wood tables) into `$54` armory SW grow-back pad (`$F93` + `2×2` `$64` collision) into `$55` exit (`(14,58)`). |
| **Nintendo** (`A Link to the Past`) | `/Users/scawful/src/hobby/yaze/roms/vanilla.sfc` — Hyrule Castle Keep/Sewer/Prison: **`$61`** Main Entrance (`103 obj`, `blk=0`, 3-way West/East/Lower doors + West Upper door); **`$51`** Throne (`88 obj`, `2× BlueSoldier`, `Mantle`, North swap); **`$71`** Boomerang Guard Room (`78 obj`, `tag1=8`, `Small Key Door` + `2× Double Shutter`, `Boomerang` chest `0x0C`, `GreenSoldier` + `BlueSoldier`); **`$80`** Jail Cell (`49 obj`, `Zelda` + `GreenSoldier` + `MorningStar`, `Lamp` chest `0x12`, `layout=4`, `blk=1, pal=1`); **`$81`** (`97 obj`, `blk=1`, one-sided North door, 2× `GreenSoldier` guards); **`$82`** Basement Chasm (`104 obj`, `blk=1`, 3× `BlueSoldier`) | Establishes the visual/structural grammar for transitioning from grand upper castle foyer (`blk=0`/`2` in `$61/$51`) into the damp stone basement/prison (`blk=1, pal=1` in `$71/$80-$82`), clear sightlines across guarded cell blocks (`$80-$81`), and one-way/gated prison checkpoints that force a distinct return loop rather than exiting back through the cell's locked entrance. Directly motivates keeping `$56/$59` as the grand castle wing (`blk=2, pal=12`) while scoping V20's cool stone surrounds/wood tables to `$64/$65` only and forcing escape via `$65 -> $64 -> $54 -> $55` instead of letting Link unlock `$65`'s West door directly. |
| **Zelda III Hacking Community** (`Legend of Hyrule`) | `/Users/scawful/src/hobby/yaze/roms/hyrule_magic/LOH-17b.SMC` (stripped 512B SMC header for `z3ed`): **Castle & Prison `$61/$71/$80`** preserve vanilla keep/prison checkpoint roles; **`$55`** (`93 obj`, `blk=16, pal=1`, `Priest/Uncle + 2× Knight`, `Lamp` chest, North lower + South exit); **Skull Woods Multi-Wing `$56-$59, $67-$68`** (`blk=9, pal=13`, 4 separate `Fancy Dungeon Exit` wing checkpoints in `$56/$57/$58/$59`, `Small Key` + `Big Key` + `Big Chest` across decoupled wings); **Agahnim's Tower `$E0`** (`31 obj`, `blk=2, pal=38`, `2× MorningStar + 2× Warrior`, `Small Key` chest + `Small Key Stairs (Up)` + `Top-Sided Shutter` + `Fancy Dungeon Exit`) | Demonstrates two concrete community patterns relevant to Kalyxo Castle: (1) multi-entrance castle wings (`$E0` using castle `blk=2` with front-loaded guard hazards and key-stair/shutter pacing; `$56-$59` pairing exterior `Fancy Dungeon Exit` portals with `Big Key` / `Small Key` cross-wing locks), and (2) ensuring an isolated checkpoint/escape room (`$55`) keeps unambiguous outward-exit framing (`South Exit`) separate from internal wing doorways. Motivates Wave 5's clear `$56` BL->BR/TR patrol framing (preserving arrest zone and `Big Key` gate) and keeping `$55` `(14,58)` as the sole `D3Prison_Escape` completion exit. |

---

## Floor Layout

### 1F Main Wing (`$29, $39, $47-$49, $56-$59`)

```
                       NORTH (0x0B Overworld Exit at $56/$58/$59 South)
                         ↑
                    ┌─────────┐
                    │   0x29  │  Mothula Boss (blk=2, pal=12)
                    │  17 obj │  7 spr
                    └────┬────┘
                         │ Big Key Door (0x1E) @ (46,4)
                         │ [+ Lightning Barrier before Prison Escape]
┌─────────┐   ┌─────────┐┴──┬─────────┐
│  0x47   │───│  0x48   │───│  0x49   │  [North Wing]
│  97 obj │   │ 113 obj │   │  77 obj │  $48: Stepped Z-bridge, Small Key
│[St→104] │   │  5 spr  │   │  9 spr  │  $39: Gate to $29, Lever/Switch
└────┬────┘   └────┬────┘   └────┬────┘
     │St→0x68       │warp→0x59    │door→0x39
     │             │             │
┌────┴────┐   ┌────┴────┐   ┌────┴────┐   ┌─────────┐
│  0x56   │───│  0x57   │───│  0x58   │───│  0x59   │
│ 101 obj │   │  68 obj │   │  73 obj │   │ 111 obj │
│Ent 0x28 │   │  7 spr  │   │Ent 0x2A │   │Ent 0x2B │
│Big Chest│   │         │   │St→66/72 │   │St→0x67  │
│[Ambush] │   └─────────┘   └─────────┘   └─────────┘
└────┬────┘                      │              │
     │ Fancy Exit (0x0A)         │ Fancy Exit   │ Fancy Exit
     ▼                           ▼              ▼
  OW 0x0B                     OW 0x0B        OW 0x0B
```

**Wave 5 Upper Wing Flow Updates (`base 46e5bed6 -> staged 1dc8c498`):**
- **`0x59` (West Hall / Ent `0x2B`):** Lit torch/brazier sightline markers (`$087` braziers) and red carpet framing leading toward West/North routes; bottom-left `South(0x0A)` exit preserved.
- **`0x56` (SW Guard Hall / Ent `0x28`):** Sightline and patrol framing across the SW/BL hall while preserving the BL->TL `Big Key Door` (`(14,36)`), `Master Sword` Big Chest, `Fancy Exit` (`(14,58)`), and the arrest trigger zone (`X $0C20..$0CE0, Y $0B20..$0BE0`).
- **`0x71` (Lower Hall / Basement Connector):** Torch/lever flow leading toward basement stair (`Stair1 -> $81`, `Stair2 -> $70`).
- **`0x48` (NE Courtyard):** Stepped Z-bridge walkway connecting West key/shutter path toward East wing (`$49`) and warp back to `$59`.
- **`0x39` (Pre-Boss Hall):** Electric/Lightning Barrier (`D3Prison_BossGate`) visually and physically blocks the North `Big Key Door` `(46,4)` into `$29` until `D3Prison_Escaped` is set (and blocks Stone Mask sneaking past).

---

### B1 Basement (`$66-$68, $70-$72, $80-$82`)

```
┌─────────┐   ┌─────────┐   ┌─────────┐
│  0x66   │───│  0x67   │───│  0x68   │
│  85 obj │   │  98 obj │   │  80 obj │
│Compass  │   │St→0x59  │   │St→0x47  │
│St→0x58  │   └─────────┘   └─────────┘
└─────────┘
┌─────────┐   ┌─────────┐   ┌─────────┐
│  0x70   │◄──│  0x71   │   │  0x72   │
│  91 obj │   │ 105 obj │   │  80 obj │
│SmallKeyD│   │St→81/70 │   │St→58/82 │
└────┬────┘   └────┬────┘   └────┬────┘
     │             │St→0x81      │St→0x82
     ▼             ▼             ▼
┌─────────┐   ┌─────────┐   ┌─────────┐
│  0x80   │   │  0x81   │───│  0x82   │
│ 115 obj │   │  90 obj │   │  83 obj │
│BIG KEY  │   │Dash/Key │   │Chasm    │
│Warp→0x55│   └─────────┘   └─────────┘
└─────────┘
```

---

### Prison Wing (`$54, $55, $64, $65`)

```
┌─────────┐   East (0x00)   ┌─────────┐
│  0x54   │────────────────►│  0x55   │  Ent 0x32 (South Exit @ 14,58)
│ Armory  │◄────────────────│ Escape  │  Warp tile (44,8) <-> 0x80 Big Key room
│ 59 obj  │    West (0x00)  │ 66 obj  │  South Exit completes D3Prison_Escape
│Sword+$F93│                └────┬────┘
└────┬────┘                      │ (one-sided South door -> 0x65 drop)
     │ South / North (0x00)      ▼
┌────┴────┐   East / West   ┌─────────┐
│  0x64   │◄───────────────►│  0x65   │  [Arrest Cell Destination]
│ Patrol  │                 │ V20 Cell│  blk=79 ($4F), pal=1, lay=7
│ 14 obj  │  0x6E Wood      │ 162 obj │  0 static sprites; $C4 Thief runtime
│6× $005  │  Tables (x2)    │$11C Pot │  Minish Wall Crack -> west/north out
└─────────┘                 └─────────┘
```

**Special / Ancillary Rooms Indexed in D3 Group:**
- **`0x30`** (26 obj, 1 spr): Auxiliary keep/maiden-style room.
- **`0x51`** (89 obj, 1 spr): Auxiliary castle layout (`lay=7`).
- **`0x76`** (`Swamp Palace Water Drain` slot, 360 obj), **`0x77`** (138 obj, `Piece of Heart` chest, stair `-> 0xA8`), **`0x78`** (51 obj, `Big Key` chest), **`0xE3`** (73 obj, `Cave (1/2 Magic)`, Mad Batter `0x3A`, `Cave Exit` `(14,58)`).

---

## Progression Path & Capture / Escape Loop

```
[Normal Wing]  Ent $2B ($59) / Ent $28 ($56)
                  │
                  ├──→ SW Hall Ambush in $56 (X $0C20..$0CE0, Y $0B20..$0BE0)
                  │       └─ Sword >= 2 && !$01 Escaped -> Msg $1CC + Arrest!
                  │          Saves Sword tier ($7EF306 bits $70), sets Sword=0,
                  │          Sets Captured ($01), warps into $65 Cell!
                  │
[Prison Loop]  Room $65 (V20 L-Cell)
                  │   ├─ Key Block ($F98) on West door stays locked by Thief/cell gate
                  │   ├─ Talk to Thief ($C4 @ $0B60,$0CE0) -> Msg $1CF wall-crack hint
                  │   ├─ Giant Pot ($11C) shrinks Link -> Minish Form
                  │   └─ Slip through V20 Minish Wall Crack (0x6E,1) into $64
                  │
               Room $64 (Patrol Gallery)
                  │   ├─ Dodge 2x BlueSoldier patrols ((15,6), (8,22); sightlines)
                  │   ├─ Pass underneath 2x V20 Wood Tables (0x6E,0) in Minish form
                  │   └─ Exit North into $54 Armory
                  │
               Room $54 (Armory)
                  │   ├─ Step on SW Grow Pad ($F93 + 2x2 $64 collision) -> Human form
                  │   ├─ Reclaim Meadow Blade from plinth ($129) -> restores Sword tier, clears Captured, sets BladeReclaimed ($08)
                  │   └─ Walk East into $55
                  │
               Room $55 (Prison Escape)
                  │   ├─ Exit South door (14,58) to Overworld $0B
                  │   ├─ Sets Escaped ($02) + clears AmbushPending ($04) + Msg $1D1
                  │   └─ Unlocks $39 Lightning Gate permanently!
                  │
[Boss Wing]    Return to $39 North Big Key Door -> $29 Mothula Boss
```

### Guard Capture Checkpointing (`Overworld/goron_checkpoint.asm` + `d3_prison_checkpoint.asm`)
- **`CastleAmbushFlags` (`$7EF306`):** `$01` = Captured, `$02` = Escaped, `$04` = AmbushPending, `$08` = BladeReclaimed, `$70` = SavedSwordTier.
- Saving/reloading while `AmbushPending` (`$04`) is set resumes in **`$56` Ent `0x28`** (`D3Prison_ShouldResumeHall`).
- Saving/reloading while `Captured` (`$01`) is active (`!Escaped && !BladeReclaimed`) restores the **`$65` Cell Profile** (`D3Prison_ApplyCellProfile`: `X=$0AD0, Y=$0D18`, unarmed, Thief `$C4` active, `$7EF3C8 = Prison`).

---

## ASM Architecture & Technical Constraints (`ENABLE_D3_PRISON_SEQUENCE`)

### Bank `$73` Tail Allocation (`$73E000..$73FFFF`)
- Because **Bank `$2C` has `182 B` free** and **Bank `$55` (`0x2A8000..0x2B0000`) is reserved by rev5 `SPILL3` (`native_special_resident_page_tile16_spill3`)** under `--experimental-page-tile16`, all D3 prison code resides in Bank `$73` tail (`Dungeons/d3_prison.asm`: `org $73E000`, `assert pc() <= $740000`), leaving `0 B` emitted in Bank `$55` and `0 B` delta in Bank `$2C` (`Sprites/NPCs/abyss_gbc_npcs.asm` is guarded by `assert pc() <= $73E000`).
- Assembled candidate span (`ENABLE_D3_PRISON_SEQUENCE=1`): **`$73E000..$73F0B8`** (`4,281 B` used, `3,911 B` free before `$740000`), spanning 11 modules: `d3_prison_state`, `checkpoint`, `blade`, `dialogue`, `hall`, `pending_exit`, `wing`, `boss_gate`, `patrol`, `thief`, and `objects`.
- Because Bank `$73` does not mirror LowRAM (`$0000..$1FFF`), Bank `$73` routines bind **`DB=$00`** around direct WRAM table/sprite accesses (`PHB : LDA #$00 : PHA : PLB ... PLB`).

### Type-1 Custom Object `0x6E` & W3 `OOSG` Scoped Art
- `Object 0x32` has all 16 subtypes (`0..15`) occupied (`furnace.bin..sky_crack_diag.bin`). New prison custom objects (`0` = `prison_table.bin`, `1` = `minish_wall_hole.bin`) use **Type-1 Object `0x6E` (`ExpandedObject3`)**, patched into orphaned `RoomDraw_WeirdUglyPot` at `$01B30B..$01B30F` (avoiding `$01B558..$01B55F`, which `door_surrounds.asm` owns).
- Note for editor tooling: pinned `z3ed` (`d7606b1e`) maps `0x6E -> kNothing` in `draw_routine_registry.cc`, so `z3ed dungeon-render` skips drawing `0x6E` directly while live SNES Mesen2 renders both tables and Minish cracks via `CustomObjectHandler3`.
- Custom V20 compressed sheets (`0x6F` / `0x70`) were relocated into **World-3 `OOSG` (`$1B != 0`) slots `0xF5` / `0xF6`** inside Aux `$4F` (keeping global `$6F/$70` and shared door-cap Sheet `$10` byte-identical). `WallSel_LoadTileAttr` guards `$0AA2 == #$4F -> #$01` so `CollisionTablesExpanded.asm` (`group_offsets` `$00..$17`) does not read out of bounds.

### Bank `$1D` `GreatFairy_Long` Shared Hook (`$06:BFF4`) & Collision Window
- **Root cause fixed (`Sprites/NPCs/great_fairy.asm:61`):** Vanilla `$06:BFF4` is shared by all Bank `$1D` sprites (`$BD..$DF`), not only `BigFairy` (`$C8`). `GreatFairy_Long` previously intercepted any Bank-$1D sprite with `SprSubtype != 0`, hijacking the `$65` cell **`Thief` (`$C4`, `SprSubtype=$D3`)** and corrupting `OBJ5` palette before `$1DC8D8` ran. Checking `LDA.l $7E0E20, X : CMP.b #$C8 : BEQ .is_fairy` passes non-`$C8` sprites cleanly to vanilla `$1DC21A`.
- **Custom Collision Safety (`PC 0x12CE00..0x12DFFF`):** Bank `$25` holds GFX Sheet `0x29` at `PC 0x12C800..0x12CD31` (`$A5:C800`) and `WaterFill` at `0x12E000..0x12FFFF`. `$65` Minish walls and `$54` `2x2` `$64` grow pad are packed as compact rectangles + singles strictly inside `PC 0x12CE00..0x12DFFF`, never overlapping `0x12C800`.

---

## Room Statistics

*(Verified against staged D3 ROM `1dc8c498` via `z3ed dungeon-describe-room`)*

| Room | Obj | Door | Spr | Blk/Pal | Role / Notes |
|------|-----|------|-----|---------|--------------|
| `0x29` | 17 | 1 | 7 | 2 / 12 | **BOSS** (Mothula, `tag1=37, tag2=21`) |
| `0x30` | 26 | 2 | 1 | 2 / 12 | Auxiliary Keep / Maiden chamber |
| `0x39` | 60 | 4 | 3 | 2 / 12 | Pre-Boss Throne & Electric Barrier (`tag1=3`) |
| `0x47` | 97 | 3 | 1 | 2 / 12 | NW Corridor (`tag1=22`, Stair `-> 0x68`) |
| `0x48` | 113 | 6 | 5 | 2 / 12 | NE Courtyard / Stepped Z-Bridge, `Small Key` chest (`tag1=3`) |
| `0x49` | 77 | 4 | 9 | 2 / 12 | NE Guard Room (West `-> 0x48`, North `-> 0x39`) |
| `0x51` | 89 | 0 | 1 | 2 / 12 | Auxiliary Hall (`lay=7`) |
| `0x54` | 59 | 5 | 6 | 1 / 1 | **Armory / Blade Reclaim** (SW `$F93` Grow Pad + `$129` Plinth) |
| `0x55` | 66 | 5 | 3 | 1 / 1 | **Prison Escape** (Ent `0x32`, South Exit `(14,58)`, `-> 0x80` warp) |
| `0x56` | 101 | 5 | 4 | 2 / 12 | **Ent `0x28` / SW Arrest Hall** & **`Master Sword` BIG CHEST** (`tag1=0`) |
| `0x57` | 68 | 4 | 7 | 2 / 12 | Central Hallway (`$56 <-> $58`) |
| `0x58` | 73 | 8 | 7 | 2 / 12 | **Ent `0x2A` East Hub** (`tag1=23`, Stairs `-> 0x66, 0x72`) |
| `0x59` | 111 | 5 | 5 | 2 / 12 | **Ent `0x2B` West Hall** (Wave 5 Braziers, Stair `-> 0x67`) |
| `0x64` | 14 | 4 | 2 | 79 / 1 | **Prison Patrol Gallery** (`6× $005`, `2× (0x6E,0)`, `2× BlueSoldier`) |
| `0x65` | 162 | 1 | 0 | 79 / 1 | **V20 Prison Cell** (`$11C` Pot, `$F98`, `0x6E,1` cracks, runtime `$C4` Thief) |
| `0x66` | 85 | 5 | 4 | 2 / 12 | B1 Compass Room (`Compass` chest, Stair `-> 0x58`, `tag1=4`) |
| `0x67` | 98 | 4 | 5 | 2 / 12 | B1 Guard Room (`Small Key Door`, Stair `-> 0x59`) |
| `0x68` | 80 | 6 | 3 | 2 / 12 | B1 Connector (`tag1=3`, Stair `-> 0x47`) |
| `0x70` | 91 | 3 | 7 | 1 / 1 | Basement Key Gate (`tag1=23`, `Small Key Door` `-> 0x80`) |
| `0x71` | 105 | 2 | 7 | 3 / 14 | Lower Hall / Wave 5 Lever (`tag1=39, tag2=4`, Stairs `-> 0x81, 0x70`) |
| `0x72` | 80 | 2 | 6 | 3 / 2 | Basement Junction (Stairs `-> 0x58, 0x82`) |
| `0x76` | 360 | 2 | 5 | 13 / 24 | Swamp Drain Room Slot |
| `0x77` | 138 | 1 | 10 | 4 / 7 | Piece of Heart Room (Stair `-> 0xA8`) |
| `0x78` | 51 | 1 | 5 | 4 / 7 | `Big Key` Variant Room (`tag1=50`) |
| `0x80` | 115 | 2 | 6 | 1 / 1 | **Protected Big Key Vault** (`Big Key` `0x32`, `tag1=23`, Warp `-> 0x55`) |
| `0x81` | 90 | 3 | 7 | 3 / 14 | Basement Dash/Key Wing (`tag1=8`, Stair `-> 0x71`) |
| `0x82` | 83 | 3 | 7 | 3 / 14 | Basement Chasm (`Dash Wall`, North doors) |
| `0xE3` | 73 | 3 | 1 | 6 / 32 | **Protected Mad Batter Shrine** (`1/2 Magic`, `Cave Exit (14,58)`) |

---

## Protected Vanilla & Feature Anchors

- **`$80`:** `Big Key` (`0x32`), `MorningStar` (`0x6A`), `tag1=23`, `Small Key Door` + `Bottom-Sided Shutter` — preserved intact.
- **`$E3`:** Mad Batter (`0x3A`), entrance `0x11`, `Cave Exit (14,58)` — preserved intact.
- **`$56`:** `Master Sword` (`0x01`) Big Chest behind North BL->TL `Big Key Door (14,36)` and `Fancy Dungeon Exit (14,58)` — preserved intact alongside the arrest corridor.
- **Sheet `$10`:** Shared brown dungeon door-cap sheet — byte-identical.

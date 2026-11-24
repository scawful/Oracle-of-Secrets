# D8 — Fractured Spire (Sky Tower)

**Dungeon ID:** `0x04` (Entrance `$29` -> Room `$0090`; Exit `$42` -> OW `$87` Aeranima Spire)
**Essence Reward:** 8th Essence (`Crystals` bit 7, `!Crystal_D8_Sky = $80`)
**Dungeon Big Chest (`1F $0092`):** Mirror Shield (`$06`)
**Boss (`B3 $0096`):** `Sprite_D8Boss` (`$C3`) — Somaria-socket qualified 3-stage encounter
**Pause Map Slot:** Slot 2 (Bank `$0A`, 4 floors inverted: `B3, B2, B1, 1F`)

---

## 1. Architecture & Floor Flow (Top-Down Inverted Spire)

Link enters the **1F Enclosed Stone Crown** from OW `$87` and descends through open-sky tiers (`B1 -> B2 -> B3`) where the outer wall shell has fractured away into cloud space:

| Floor | Rooms | Layer / Sky Mode | Key Progression & Mechanics |
|---|---|---|---|
| **1F** (`$00`) | `$0090`, `$0091`, `$0092` | Enclosed (`SkyRoom_Enclosed`, `bg2=0`) | Entrance `$29` -> `$90` (`$24` Small Key #1 chest). `$91` (`tag1=$24` Somaria/Farore Hold plates + Beamos) -> East shutter -> `$92` (`W8` Small Key Door -> **Mirror Shield** Big Chest, SE `0x139 (50,36)` spiral stairs DOWN -> `$93`). |
| **B1** (`$FF`) | `$0093`, `$0094`, `$0095` | Open Sky (`SkyRoom_List`, `bg2=1->6`, pit damage) | `$93` (`0x138 (50,36)` UP -> `$92`, `0x32` sky cracks, Peg Switches) <-> `$94` (Map chest, Stalfos/Wizzrobe/EyeLaser, `W8` bombable shortcut) <-> `$95` (`$24` Small Key #2 chest, twin DOWN stairs: `(22,4)` -> `$A7`, `(8,4)` -> `$A0`). |
| **B2** (`$FE`) | `$00A0`, `$00B0`, `$00A7` | Open Sky (`SkyRoom_List`, `bg2=1->6`, pit damage) | `$A0` (`tag1=$24` Hold/Somaria plates, Pipe Skyway, `(8,4)` UP -> `$95`, `W8`/`E8` -> `$B0`, `(46,4)` DOWN -> `$A6`). `$B0` (solo Big Key vault, `W8` Small Key Door, `$32` Big Key chest). `$A7` (Fairy alcove, `(22,4)` UP -> `$95`). |
| **B3** (`$FD`) | `$00A6`, `$0096` | Open Sky (`SkyRoom_List`, `bg2=1->6`, pit damage) | `$A6` (Fairy Antechamber, `(46,4)` UP -> `$A0`, Farore waits at NW `(56,64)`, `N0` Big Key Door -> `$96`). `$96` (open-sky floating dais `x=6..25, y=40..57`, `0xFD0 (7,54)` Somaria socket, Boss `$C3`). |

---

## 2. Graphics & Sky Coexistence

- **Wall Kit (`WSR2`):** `d8_spire_marble` (`wall_profiles.json` profile `14`, bound to all 11 D8 rooms).
- **Graphics & Palettes (`Dungeons/sky_tower_graphics.asm`):** `MainGroup08`, `SecondaryGroup0A`, `PaletteSet08`, `SkyGlobalPalette14`.
- **Open-Sky BG1 Reveal & Pit Damage (`Dungeons/sky_room_sky.asm`, `Dungeons/sky_pit_damage.asm`):**
  - `SkyRoom_LoadRoom` promotes listed open rooms from `bg2=1` to `6`, remaps vanilla pit-lip chars `$1DA..$1DF` to sunlit `$E9` sandstone edges, paints BG1 `32x32` clouds (`$EB`, slot 4) beneath `$01E9` pits, remapped cliff rims, `0x32:0x0C..0x0F` sky cracks, and slot-6 golden pipe mouths (`$ED`).
  - `RoomsWithPitDamage_Ext` (`$33:F860`) applies 1-heart pit damage and safe in-room respawn across all 8 open-sky D8 rooms (`$93..$95, $A0, $B0, $A7, $A6, $96`).

---

## 3. Farore Companion & L-Swap (`!ENABLE_D8_FARORE_GRAPHICS = 1`)

- **Presence (`Sprites/NPCs/farore_d8_companion.asm`, `$3A:9800..$3A:9FFF`):**
  - Joins behind Link in `$90..$95, $A0, $A7`, waits at `($0C38, $1440)` in `$A6`, absent in solo `$B0` and boss room `$96`, and disabled once `!Crystal_D8_Sky` (`$80`) is collected.
- **Follow, Hold & Recovery (`Sprites/NPCs/farore_d8_follow.asm`, Bank `$6A:$D000..$6A:$DFFF`):**
  - Hysteresis band (`32..40px`), 4-dir walk animation from `farore_d8_low.4bpp`, diagonal + catch-up stepping, and 45-frame stuck/layer recovery rejoin.
  - **Hold-on-Plate:** Standing Farore on a switch tile (`$23/$24/$25/$3B`) latches `D8Farore_HoldActive` (`$7F5F93`), drives `$0642 = 1` + `RoomTag_SomariaSocketDoor` (`tag1=$24` in `$91`/`$A0`), and releases on touch after grace frames.
- **Playable Farore L-Swap (`Masks/farore_form.asm`):**
  - Swaps between Link and Playable Farore (`!CurrentMask = $0A`, Bank `$61`) across `X/Y/SprFloor` in active partner rooms (`$90..$95, $A0, $A7, $A6`), automatically engaging Hold-on-Plate when swapping back to Link while Farore stands on a switch.

---

## 4. 8th Essence Ring Ceremony (`Dungeons/sky_d8_award.asm` + `Dungeons/sky_d8_eighth_essence.asm`)

- Restricted strictly to room `$0096` (`Module07_18`, `Sprite_AB_CrystalMaiden` gateways):
  1. Boss defeat spawns falling prize (`Ancilla29`) -> rising crystal (`Ancilla3E`) -> `SkyD8_CrystalCollector` commits `!Crystal_D8_Sky` (`$80`) via `$08CC48`.
  2. `SkyD8_EssenceSpawn` loads sheet `$55` (`Farore`) + injects literal LOW-4bpp Sheet `$5C` Crystal (`$CE/$CF/$DE/$DF`) & hollow 8th socket (`$EE/$EF/$FE/$FF`) into blank `$7F1800` blocks, loads aux palette `$03` (zeroing `$0AA8`/`$0AA9`) + 8 jewel-toned Essence palettes into `SP-1/SP-2/SP-4/SP-6`, without writing follower SRAM `$7EF3CC` or `MapIcon` `$7EF3C7`.
  3. `SkyD8_EssenceDraw` runs the 4-phase OAM ring sequence: 7 jewel-toned essences + hollow 8th socket orbit Link -> Celestial White 8th essence descends into the open slot -> ring locks with single `COLDATA` white flash -> Farore stands beside Link and delivers the existing Fortress barrier placeholder line (`!SkyD8_EssenceHintMsg = $013B`, pending final text) before exiting through `$0090` to OW `$87`.

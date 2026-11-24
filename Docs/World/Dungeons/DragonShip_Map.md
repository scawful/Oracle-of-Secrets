# Dragon Ship (Dread Galleon) — Dungeon Map

**Dungeon ID:** D7 (`$18`, Crystal Index `$03`)
**Entrance ID:** `0x35` (`0x0D6` Cabin Entrance)
**Overworld Screen:** `0x30` (Kydrog's Dread Galleon, South Sea)
**Dungeon Item / Tool:** Cane of Somaria (`0x0B3`)
**Boss Key:** Ship `$C3` Somaria Weighing Deck (`0x0C3` chest via `$24` Somaria socket)
**Map / Compass:** Map (`0x0B7`), Compass (`0x0A2`)
**Boss:** Kydrog, Dread Galleon Pirate Form (`0x0A4` — `Sprites/Bosses/kydrog_boss.asm`)
**Post-Boss Ceremony:** Farore Rescue & Warp (`Dungeons/d7_farore_rescue.asm`)
**Palette & Blockset Architecture:**
- **Lower Ship Hold (`0xA1, 0xA2, 0xB1, 0xB2, 0xC1, 0xC2`):** `blockset=3`, `palette=0x1F` (timber ship walls with restored purple enemy palette).
- **Main & Upper Timber Decks (`0xA3, 0xA4, 0xA5, 0xB3, 0xB4, 0xB5, 0xB6, 0xB7, 0xC3, 0xC4, 0xC5, 0xC6, 0xC7, 0xD5, 0xD6`):** `blockset=3` on converted/built rooms (`0xD5, 0xD6, 0xA3, 0xA4, 0xA5, 0xB3, 0xB4, 0xB5, 0xB6, 0xC3, 0xC4, 0xC5`), `palette=5`.
- **Deep Hatch (`0xD4`):** `blockset=20`, `palette=0x13`, `spriteset=0x01`.

---

## Three-Reference Study (D7 Dragon Ship Room Grammar & Pit Hazards)

| Feature / Pattern | Oracle of Secrets (Baseline / Repaired) | Nintendo A Link to the Past | Allhallows Eve v1.03 (`Zelda3_Allhallows_Eve_v1-03.bps`) | Selected Design |
|---|---|---|---|---|
| **Pit & Dark Maze Grammar (`$0B5`, `$0C6`, `$0C7`)** | `$0B5` dark room (`is_dark=1`, `tag1=0x17`), 9× `0x0C2` pit voids, push blocks; `$0C6`/`$0C7` 9× `0x0C2` island pit loops (`$0C7` dark torch puzzle `tag1=0x33`) | TR `$0B5` dark Somaria pit maze (`is_dark=1`, `tag1=0x17`); TH `$0C6` sunken pit bumper loop | Preserves dense dark/pit island obstacle spacing (`$0B5`, `$0C6`), using pit edges and bumpers as primary spatial risk | Preserve `$0B5` darkness + 9 pits and `$0C6`/`$0C7` 9-pit island layouts bit-exact; fix only unloaded sprite sheets with pit-safe flying Keese (`0x6F`) |
| **Crew Berth / Tavern Props (`$0C5`, `$0A3`, `$0B3`)** | `$0C5` lower berth (`8× 0x128` white crew beds), `0x13E` bar counter w/ bottles, `0x124` plate dresser, dining table, stoves | Kakariko Inn (`$103`/`$104`) pairs `0x128` bunk rows along side aisles with central `0xFDD` tables, `0x127` stools, `0x13E` pub bar, `0x121` barrel clusters | Haunted Manor (`$103`/`$104`, strip Halloween sprites) uses clean bar counters, dining halls, and wall-flush bookcases/barrels without fake internal wall blocks | Preserve `$0C5` crew beds/bar/dresser & `$0A3`/`$0B3` ship interiors intact; fix only `$0C5` `(10,40)` orange-peg deadlock (`size 9 -> 4`) |
| **Church-to-Ship Conversions (`$0A1, $0A2, $0B1, $0B2, $0C1, $0C2, $0D5, $0D6`)** | Converted Sanctuary pews (`0x13E`), Triforce Organs (`0x13C`), BatAltars (`0x13F`), FairyStatues (`0x124`), blue stained glass (`0x083`/`0x084`) under timber `blockset=3` | Sanctuary (`$012`) central podium (`0x0DC`), organ wall (`0x13C`), and perimeter windows (`0x083`/`0x084`) | Interior quarters group crates/barrels (`0xFDE`/`0x121`) strictly inside solid floor corners, bookcases (`0xFDC`) flush to north walls, zero fake `0x100..0x107`/`0x0C0` room-corner stubs | Strip Sanctuary organs/pews/altars/statues/windows across the 8 converted rooms, keep original inner walls & `0x0DC`/`0x0C4` floor pads intact, seal `$0D5` north wall (`0x001@38,33 s3`), and furnish exclusively in clear wall bays |

---

## Key Upgrades & Encounter Polish (2026-11-24)

1. **Five-Room Live ROM Pit Repair & Preservation:** Restored pre-Option1-Stage4 object pointers (`$01E`, `$075`, `$0B5`, `$0C6`, `$0C7`), keeping `$0B5` dark (`is_dark=1`, `tag1=0x17`, `9× 0x0C2` pits) and `$0C6`/`$0C7` (`9× 0x0C2` pits each) intact.
2. **Clean Church-to-Ship Conversions (`$A1, $A2, $B1, $B2, $C1, $C2, $D5, $D6`):** Removed all Sanctuary organs (`0x13C`), pews (`0x13E`), altars (`0x13F`), statues (`0x124`), broken fireplaces (`0x129`), and blue stained-glass side windows (`0x083`/`0x084`) from the 8 converted rooms; sealed the `$0D5` north wall gap (`0x001@38,33 s3`); preserved original inner walls, `$0D6` entrance podium (`0x0DC@26,40`), `$0C1`/`$0C2`/`$0D5` floor pads (`0x0C4`), and `$0C5`'s 8× `0x0128` crew bunks + bar/dresser (`0x093@10,40` shortened `size 9 -> 4`).
3. **Zero Sprite-Sheet Mismatches (`0` mismatches, `0` VRAM collisions):** Replaced incompatible `0xA4` PolsVoice, off-sheet `0x9B` Wizzrobes, and `0x41/0x42/0x43` Castle Soldiers with valid undead/construct ship crew (`0xA7` Stalfos, `0x85` YellowStalfos, `0x91` StalfosKnight, `0x8B` Gibdo, `0x8F` Blob, `0x4E` Popo, `0x6F` Keese, `0x83/0x84` Eyegores) while preserving all 7 key drops (`0xFD`/`0xFE`) in-place on their exact carrier slots.
4. **`$0A5` Wizzrobe Coven Gate:** Cleared unused SpikeBlock/PegSwitch/soldier noise, preserved the 4× `0x9B` Wizzrobe coven (with `(26,5)` Small Key drop `0xFE`) + 2× `0x97` EyeLaser guards, and wired `tag2=0x0A` (`RoomTag_RoomTrigger`) so clearing the 4 Wizzrobes reliably opens shutter `0x36` at `(14,36)`.
5. **`$0C3` & `$0C4` Somaria Puzzle Decks + Kydrog / Farore Ceremony:** `$0C3` installs the `(15,16)` Somaria pressure plate (`0xFD0`) revealing the Boss Key chest; `$0C4` pairs Pot #5 and stepped peg switch rails; `$0A4` stages the 3-phase Kydrog fight (`Sprites/Bosses/kydrog_boss.asm`) and framed `$0138` Farore rescue cutscene (`Dungeons/d7_farore_rescue.asm`).

---

## Room Inventory (22 Rooms)

| Room | Role / Deck Area | Blk | Pal | SprSet | Tag1 / Tag2 | Key Drops / Chests & Mechanics |
|------|------------------|-----|-----|--------|-------------|--------------------------------|
| `0x0A1` | Hold — North Port Gauntlet | 3 | `0x1F` | `0x13` | `0 / 0` | SK drop (`0x84` RedRocklops `@(7,22)`); inner walls kept, corner crates/barrels |
| `0x0A2` | Hold — Bridge & Compass Vault | 3 | `0x1F` | `0x26` | `41 / 0` | **Compass** chest; BK-flag drop `0xFD` (`0x91` `@(24,6)`); church chapel converted |
| `0x0A3` | Cabin Hallway & Tavern | 3 | `0x05` | `0x1D` | `0 / 0` | Untouched ship tavern, plate dresser & study; Wizzrobes + Tentacles |
| `0x0A4` | Helm / Boss Arena (**Kydrog**) | 3 | `0x05` | `0x18` | `37 / 0` | Boss: `0xCB` Kydrog -> Farore Rescue (`$0138` framed box) & Essence |
| `0x0A5` | Upper Aft — Wizzrobe Coven | 3 | `0x05` | `0x24` | `0 / 10` | 4× Wizzrobe (`(26,5)` SK drop) + 2× EyeLaser; `tag2=0x0A` opens `(14,36)` shutter `0x36` |
| `0x0B1` | Hold — Hourglass & Chest Alcove | 3 | `0x1F` | `0x24` | `0 / 0` | SK drop (`0xA7` `@(24,18)`); SW cabin converted w/ bookcase & cargo |
| `0x0B2` | Hold — Chomp & Roller Deck | 3 | `0x1F` | `0x1E` | `0 / 22` | SK drop (`0x91` StalfosKnight `@(10,24)`); East corridor altar cleared |
| `0x0B3` | Main Deck — Spike Chest Quarters | 3 | `0x05` | `0x1D` | `0 / 0` | **Cane of Somaria** chest; crew cabin & corridor untouched (sprite sheet fixed) |
| `0x0B4` | Ante-Chamber to Boss Helm | 3 | `0x05` | `0x25` | `0 / 0` | Safe breather before `0x0A4` |
| `0x0B5` | Dark Pit Maze (Torchless) | 3 | `0x05` | `0x25` | `23 / 0` | Dark room (`is_dark=1`, `tag1=0x17`, 9× `0x0C2` pits); Stalfos + Flying Keese (`0x6F`) |
| `0x0B6` | Midship — Chain Chomp / Blobs | 3 | `0x05` | `0x1E` | `22 / 0` | SK drop (`0xC7` FuzzyStack `@(12,5)`) |
| `0x0B7` | Map Room & Ballast Hold | 9 | `0x05` | `0x1E` | `22 / 0` | **Map** chest; layout & headers preserved untouched |
| `0x0C1` | Hold — Eyegore & Chest Gallery | 3 | `0x1F` | `0x13` | `1 / 2` | Eyegores (`0x83/0x84`) + Stalfos + Blob; organ/pews/altars cleared, `0x0C4` pads preserved |
| `0x0C2` | Hold — Big Hub | 3 | `0x1F` | `0x1D` | `10 / 0` | PegSwitch hub; church pews/fireplaces/altars cleared, `0x0C4` pads preserved |
| `0x0C3` | Captain's Quarters & Weighing Deck | 3 | `0x05` | `0x1D` | `0 / 0` | `(15,16)` Somaria `$24` plate reveals **Boss Key** chest at `(20,17)` |
| `0x0C4` | Stepped Hold & Rail Circuit | 3 | `0x05` | `0x24` | `0 / 0` | Stepped peg switch circuit, Pot #5 paired switch, custom rail collision |
| `0x0C5` | Cargo Lift & Crew Berth / Galley | 3 | `0x05` | `0x24` | `22 / 0` | 8× `0x0128` bunks, `0x13E` bar & `0x124` dresser preserved; `(10,40)` peg fixed (`s4`); SK drop (`0x85` `@(9,8)`) |
| `0x0C6` | Mid-Ship Deck Loop | 9 | `0x05` | `0x1E` | `0 / 0` | 9× `0x0C2` pits preserved; StalfosKnight + Keese (sprite sheet fixed) |
| `0x0C7` | Dark Torch Puzzle Deck | 9 | `0x05` | `0x1E` | `51 / 0` | 9× `0x0C2` pits + `is_dark=1` preserved; Stalfos + Keese (sprite sheet fixed) |
| `0x0D4` | Deep Bilge Connector | 20 | `0x13` | `0x01` | `0 / 0` | Keese + guards + EyeLasers |
| `0x0D5` | Gunwale Entry Corridor | 3 | `0x05` | `0x24` | `0 / 0` | Organ/pews/statues/windows removed; north wall sealed (`0x001@38,33 s3`), `0x0C4` rug kept |
| `0x0D6` | Gangplank / Main Entrance | 3 | `0x05` | `0x24` | `0 / 0` | Entrance `0x35` spawn deck; pews & `0x083` windows removed, `0x0DC@26,40` podium kept |

## Regeneration

```sh
python3 Scripts/Proposals/stage_d7_dragon_ship_polish_20261124.py \
  --rom <base_rom.sfc> \
  --stage-dir <scratch_out_dir>
```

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
- **Lower Ship Hold (`0xA1, 0xA2, 0xB1, 0xB2, 0xC1, 0xC2`):** `blockset=3`, `palette=0x1F` (timber walls with restored purple enemy palette per 2026-11-10 lookdev decision).
- **Main & Upper Timber Decks (`0xA3, 0xA4, 0xA5, 0xB3, 0xB4, 0xB5, 0xB6, 0xB7, 0xC3, 0xC4, 0xC5, 0xC6, 0xC7, 0xD5, 0xD6`):** `blockset=3`, `palette=5` (upper decks / quarters / boss cabin).
- **Deep Hatch (`0xD4`):** `blockset=20`, `palette=0x13`, `spriteset=0x01`.

---

## Key Upgrades & Encounter Polish (2026-11-24)

1. **Zero Church Clutter:** Removed all remaining Sanctuary/Church objects (`0x13C` SancWall, `0x13E` Pew, `0x13F` BatAltar, `0x124` FairyStatue, `0x129` Fireplace) across all 22 D7 rooms (`hold_fuller_pass` + `rest_fuller_pass` unified pass).
2. **Zero Sprite-Sheet Mismatches (`0` mismatches, `0` VRAM collisions):** Replaced incompatible `0xA4` PolsVoice, off-sheet `0x9B` Wizzrobes, and `0x41/0x42/0x43` Castle Soldiers with valid undead/construct ship crew (`0xA7` Stalfos, `0x85` YellowStalfos, `0x91` StalfosKnight, `0x8B` Gibdo, `0x8F` Blob, `0x4E` Popo, `0x6F` Keese, `0x83/0x84` Eyegores) while preserving all 7 key drops (`0xFD`/`0xFE`) in-place on their exact carrier slots.
3. **`$0A5` Wizzrobe Coven Gate:** Cleared unused SpikeBlock/PegSwitch/soldier noise, preserved the 4× `0x9B` Wizzrobe coven (with `(26,5)` Small Key drop `0xFE`) + 2× `0x97` EyeLaser guards, and wired `tag2=0x0A` (`RoomTag_RoomTrigger`) so clearing the 4 Wizzrobes reliably opens shutter `0x36` at `(14,36)`.
4. **`$0B5` Freight Nexus & Farore's Light:** Cleared vanilla Turtle Rock dark-room flag (`hdr[0]` bit `0x01 -> 0`) and dead `tag1=23 -> 0`, kept the clean East-to-SE catwalk and 2 horizontal `0x0050` shuttles (removing glitchy vertical `0x007C` strips), and placed 4 Farore's Light corner lanterns (`0x120`, layer 2).
5. **`$0B7`, `$0C3`, `$0C4`, `$0C5` Mechanics:** `$0B7` clears `$A5` drop-landing traps and outfits NE/SE ballast hold; `$0C3` installs the `(15,16)` Somaria pressure plate (`0xFD0`) revealing the Boss Key chest; `$0C4` pairs Pot #5 and adds the stepped hold rail circuit; `$0C5` resolves the `(10,40)` orange-peg deadlock and removes the bottom `0x0128` bunk/pew rows and torn vertical strip.

---

## Room Inventory (22 Rooms)

| Room | Role / Deck Area | Blk | Pal | SprSet | Tag1 / Tag2 | Objs | Key Drops / Chests & Mechanics |
|------|------------------|-----|-----|--------|-------------|------|--------------------------------|
| `0x0A1` | Hold — North Port Gauntlet | 3 | `0x1F` | `0x13` | `0 / 0` | 87 | SK drop (`0x84` RedRocklops `@(7,22)`) |
| `0x0A2` | Hold — Bridge & Compass Vault | 3 | `0x1F` | `0x26` | `41 / 0` | 97 | **Compass** chest; BK-flag drop `0xFD` (`0x91` `@(24,6)`) |
| `0x0A3` | Cabin Hallway | 3 | `0x05` | `0x1D` | `0 / 0` | 77 | Statues removed; Wizzrobes + Tentacles |
| `0x0A4` | Helm / Boss Arena (**Kydrog**) | 3 | `0x05` | `0x18` | `37 / 0` | 28 | Boss: `0xCB` Kydrog -> Farore Rescue (`$0138`) & Essence |
| `0x0A5` | Upper Aft — Wizzrobe Coven | 3 | `0x05` | `0x24` | `0 / 10` | 83 | 4× Wizzrobe (`(26,5)` SK drop) + 2× EyeLaser; `tag2=0x0A` opens `(14,36)` shutter `0x36` |
| `0x0B1` | Hold — Hourglass & Chest Alcove | 3 | `0x1F` | `0x24` | `0 / 0` | 87 | SK drop (`0xA7` `@(24,18)`) |
| `0x0B2` | Hold — Chomp & Roller Deck | 3 | `0x1F` | `0x1E` | `0 / 22` | 79 | SK drop (`0x91` StalfosKnight `@(10,24)`) |
| `0x0B3` | Main Deck — Spike Chest Room | 3 | `0x05` | `0x1D` | `0 / 0` | 74 | **Cane of Somaria** chest |
| `0x0B4` | Ante-Chamber to Boss Helm | 3 | `0x05` | `0x25` | `0 / 0` | 60 | Safe breather before `0x0A4` |
| `0x0B5` | Freight Nexus (Somaria Hub) | 3 | `0x05` | `0x25` | `0 / 0` | 128 | 2× horiz `0x0050` shuttles, East->SE catwalk, 4× `0x120` Farore's Light, lit (`is_dark=0`) |
| `0x0B6` | Midship — Chain Chomp / Blobs | 3 | `0x05` | `0x1E` | `22 / 0` | 67 | SK drop (`0xC7` FuzzyStack `@(12,5)`) |
| `0x0B7` | Map Room & Ballast Hold | 3 | `0x05` | `0x1E` | `22 / 0` | 47 | **Map** chest; safe `$A5` drop-landing zone & NE crates/torches |
| `0x0C1` | Hold — Eyegore & Chest Gallery | 3 | `0x1F` | `0x13` | `1 / 2` | 77 | Eyegores (`0x83/0x84`) + Stalfos + Blob |
| `0x0C2` | Hold — Big Hub | 3 | `0x1F` | `0x1D` | `10 / 0` | 80 | PegSwitch hub; church pews/fireplaces replaced |
| `0x0C3` | Captain's Quarters & Weighing Deck | 3 | `0x05` | `0x1D` | `0 / 0` | 72 | `(15,16)` Somaria `$24` plate reveals **Boss Key** chest at `(20,17)` |
| `0x0C4` | Stepped Hold & Rail Circuit | 3 | `0x05` | `0x24` | `0 / 0` | 113 | Stepped peg switch circuit, Pot #5 paired switch, custom rail collision |
| `0x0C5` | Cargo Lift & Galley Deck | 3 | `0x05` | `0x24` | `22 / 0` | 67 | Peg deadlock cleared, bottom pew/bed rows purged; SK drop (`0x85` `@(9,8)`) |
| `0x0C6` | Mid-Ship Deck Loop | 3 | `0x05` | `0x1E` | `0 / 0` | 138 | StalfosKnight + Keese; 8-door connector |
| `0x0C7` | Torch Puzzle Deck | 3 | `0x05` | `0x1E` | `51 / 0` | 103 | Lighting puzzle; Stalfos + Keese |
| `0x0D4` | Deep Bilge Connector | 20 | `0x13` | `0x01` | `0 / 0` | 43 | Keese + guards + EyeLasers |
| `0x0D5` | Gunwale Entry Corridor | 3 | `0x05` | `0x24` | `0 / 0` | 82 | Barrel/crate cover; YellowStalfos + Stalfos + Wizzrobes |
| `0x0D6` | Gangplank / Main Entrance | 3 | `0x05` | `0x24` | `0 / 0` | 93 | Entrance `0x35` spawn deck; church pews replaced with barrels/lamps |

## Regeneration

```sh
python3 Scripts/Proposals/stage_d7_dragon_ship_polish_20261124.py \
  --rom <base_rom.sfc> \
  --stage-dir <scratch_out_dir>
```

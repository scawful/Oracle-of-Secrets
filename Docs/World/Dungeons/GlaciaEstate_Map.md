# Glacia Estate (D5) - Dungeon Map & Floor Layout

**Dungeon ID:** D5 (`slot 9`, `DID $12`)  
**Entrance IDs:** `0x34 -> 0x00DB` (Overworld `0x06`, Snowpeak Courtyard)  
**Boss:** Twinrova (`0x00AC` on `B1` via `0x00AD` bombable floor drop; shifts to Eon Abyss style during boss phase)  
**Dungeon Item:** Fire Rod (`0x07`) in `0x00CC` Big Chest (`Compass / Big Chest Key 0x25` in `0x009E` baseline / `0x00BE` in audit stager; `Secret Scroll 0x33` in `0x009E` audit stager)  
**Big Key:** `0x32` in `0x00CE` (gates `0x00BB` NW Blind Maiden wing `0x1E`)  
**Pause Map Patch:** `Data/rom_patches/d5_glacia_map_2026-11-23.json` (`mean IoU 0.489 -> 0.876`, `0` false stair markers)

*Fifth dungeon: two-tier frozen haunted manor (`1F` Frozen Timber `$82`) above Minish Cap crystal-ice caverns (`B1` Blue Ice `$81`, `B2` Deep Red Ice `$89`).*

---

## Floor Layout (`5x5` Pause Map Grid, Slot 9)

### `1F` — Upper Frozen Manor (`glacia_estate_timber`, style `$82`, pal `$26`)
| Row \ Col | `0` | `1` | `2` | `3` | `4` |
|---|---|---|---|---|---|
| `0` | - | - | - | `0xAD` Boss Antechamber (`SE`, `0xFC7` drop -> `0xAC`) | - |
| `1` | - | `0xBB` West Foyer / Maiden (`BK 0x1E`) | `0xBC` Upper Corridor | `0xBD` Library (Heart Piece `0x17`) | - |
| `2` | - | `0xCB` Great Hall (`tag2=0x33` Torches) | `0xCC` Fire Rod Big Chest (`NW stair <-> 0xDC`) | - | - |
| `3` | - | `0xDB` Entrance (`Ent $34`) | - | - | - |

### `B1` — Subterranean Ice Cavern (`glacia_cave_art17`, style `$81`, pal `$24`)
| Row \ Col | `0` | `1` | `2` | `3` | `4` |
|---|---|---|---|---|---|
| `0` | - | - | - | `0xAC` Boss: Twinrova (`SE`, directly under `0xAD`) | - |
| `1` | - | - | - | `0xBE` Spike & Block Wing (`SK 0x24` / Compass `0x25`) | `0xBF` East L-Chute (`0xD5`) |
| `2` | - | - | `0xCD` Center Hub (`NW stair <-> 0xAE`) | `0xCE` Big Key (`0x32`) (`NE stair <-> 0xAF`) | `0xCF` Ice Block Puzzle (`0xD5` protected `LDLULD`) |
| `3` | - | `0xDC` Stair Foyer (`NW stair <-> 0xCC`, `SK 0x24`) | `0xDD` Peg & Ice Chute (`0xD5`) | - | - |

### `B2` — Deep Ice Cavern (`glacia_cave_b2_red`, style `$89`, expanded pal)
| Row \ Col | `0` | `1` | `2` | `3` | `4` |
|---|---|---|---|---|---|
| `1` | - | - | `0x9E` B2 NW Vault (`Compass 0x25` / Secret Scroll `0x33`) | `0x9F` NE Connector | - |
| `2` | - | - | `0xAE` SW Ice Chute Hub (`NW stair <-> 0xCD`, `SK 0x24`) | `0xAF` SE Ice Bridge Chute (`NE stair <-> 0xCE`) | - |

---

## Inter-Floor Connections & Chutes

- `0xDB` Entrance (`Ent $34`, `1F`) <-> `0xCB` (`N(46,4)` torch gate -> `0xBB SE`; `E(58,15) 0x2E` bombable -> `0xCC`).
- `0xCC` (`NW` spiral `(9,6)`) <-> `0xDC` (`NW` spiral `(9,6)`): `1F <-> B1`.
- `0xCD` (`NW` spiral `(8,4)`) <-> `0xAE` (`NW` spiral `(8,4)`): `B1 <-> B2`.
- `0xCE` (`NE` straight `(54,22)`) <-> `0xAF` (`NE` straight `(54,22)`): `B1 <-> B2`.
- `0xBD` (`N 0xFF4`) -> `0xAD` (`SE 0xFC7` bomb floor drop) -> `0xAC` Twinrova Boss Arena (`1F -> B1`).
- **Recoverable `0xD5` Ice Block Chute Rooms:** `0xAE`, `0xAF`, `0xBF`, `0xCF`, `0xDD` (`Scripts/Proposals/stage_glacia_ice_chutes.py` + `Sprites/Objects/ice_block.asm`).

---

## Room Summary

| Room | Floor | Kit / Style | Key Contents & Role |
|---|---|---|---|
| `0xDB` | `1F` | `glacia_frozen_timber` (`$82`) | Sole Entrance (`Ent $34`), `8x $EF` Poltergeists |
| `0xCB` | `1F` | `glacia_frozen_timber` (`$82`) | Great Hall, `tag2=0x33` Torches (`0x0120`), `E 0x2E -> 0xCC` |
| `0xCC` | `1F` | `glacia_frozen_timber` (`$82`) | **Fire Rod (`0x07`) Big Chest**, NW stair `-> 0xDC` |
| `0xBB` | `1F` | `glacia_frozen_timber` (`$82`) | West Foyer, BK Door `0x1E ->` Blind Maiden (`$B7`), `2x $A1` Freezors |
| `0xBC` | `1F` | `glacia_frozen_timber` (`$82`) | Upper 4-quadrant gauntlet (`tag1=0x09`) |
| `0xBD` | `1F` | `glacia_frozen_timber` (`$82`) | Library safe/NPC (`Heart Piece 0x17`, `Mantle $EE`) |
| `0xAD` | `1F` | `glacia_frozen_timber` (`$82`) | Boss Antechamber (`SE` quad, `0xFC7` floor drop `-> 0xAC`) |
| `0xAC` | `B1` | `$82` (LW) / Abyss (Boss) | **Twinrova (`0xCE`)**, `Crystal #5` |
| `0xDC` | `B1` | `glacia_cave_art17` (`$81`) | B1 Stair Foyer, `Small Key 0x24` chest + `0x88` pot |
| `0xDD` | `B1` | `glacia_cave_art17` (`$81`) | Peg & `0xD5` Ice Block Chute |
| `0xCD` | `B1` | `glacia_cave_art17` (`$81`) | B1 Conveyor Hub (`tag2=0x08 -> E 0x44`), NW stair `-> 0xAE` |
| `0xCE` | `B1` | `glacia_cave_art17` (`$81`) | **Big Key (`0x32`)** chest, NE stair `-> 0xAF` |
| `0xCF` | `B1` | `glacia_cave_art17` (`$81`) | Protected 6-push `LDLULD` (`0xD5`) Ice Block puzzle + `0x1C` Statue |
| `0xBE` | `B1` | `glacia_cave_art17` (`$81`) | Spike/Peg Wing (`Small Key 0x24` / Compass `0x25` chest, `0x0C` corner pot) |
| `0xBF` | `B1` | `glacia_cave_art17` (`$81`) | East L-Chute (`0xD5`), West door `0x18 -> 0x00` retreat |
| `0xAE` | `B2` | `glacia_cave_b2_red` (`$89`) | B2 SW Chute Hub (`Small Key 0x24` chest + `0x88` pot), NW stair `-> 0xCD` |
| `0xAF` | `B2` | `glacia_cave_b2_red` (`$89`) | B2 SE 5-slide Ice Bridge Chute (`0xD5`), NE stair `-> 0xCE` |
| `0x9E` | `B2` | `glacia_cave_b2_red` (`$89`) | B2 NW Vault (`Compass 0x25` / Secret Scroll `0x33`), inner `N(46,36)` unlocked (`0x1C->0x00`) |
| `0x9F` | `B2` | `glacia_cave_b2_red` (`$89`) | B2 NE Crystal Peg Connector |

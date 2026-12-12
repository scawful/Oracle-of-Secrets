# Dungeons & Indoor Areas

Reference for dungeon systems, room tags, collision layers, and verified live-ROM major chest placements (reconciled 2026-11-23 against live patched ROM `Oracle-of-Secrets.yazeproj/rom` + `Core/patches.asm`).

## Dungeon Overview

**Current route (8 main dungeons + 3 pendant shrines + Fortress finale):**
`D1` -> `D2` -> `D3` -> `Shrine of Wisdom` -> `D4` -> `D5` / `Shrine of Power` -> `D6` -> `D7 Dread Galleon` -> `Shrine of Courage` -> `Master Sword` -> `D8 The Aether Spire` -> `Maku Seed` -> `Fortress of Secrets` -> `Volcano Finale`.

| # | Dungeon | Entrance | OW | Major Live Patched ROM Chests (Physical Verified) | Notes |
|---|---|---|---|---|---|
| D1 | **Mushroom Grotto** | `0x26` (`Rm 0x04A`) | `0x10`/`0x1A` | `0x02A` (BIG): **Blue Boomerang** (`0x0C`); `0x00B` (sm): **Mushroom** (`0x29`) | Slingshot (`$4E`) implemented in ASM, not yet in live chest |
| D2 | **Tail Palace** | `0x15` (`Rm 0x05F`) | `0x2F` | `0x07F` (BIG): **Roc's Feather** (`0x21`) | Overhaul script `stage_dungeon_overhaul_20261123.py` landed on `master`, not yet staged to live ROM |
| D3 | **Kalyxo Castle** | `0x28`/`0x2B` (`Rm 0x056`) | `0x0B` | `0x056` (BIG): **Meadow Blade** (`0x01`, MasterSword slot) | Bow Lv1 (`0x0B`) currently Beta 1 temp-unlock; unapplied proposal targets `0x066` |
| D4 | **Zora Temple** | `0x25`/`0x4E` (`Rm 0x028`) | `0x1E` | `0x036` (BIG): **Hookshot** (`0x0A`); **Zora Mask** via River Protector @ `$046` (`d4_pressure_warden.asm`); **Blue Mail** in Main Drain `$12B` | Falls cave `0x10B` = rupees (Layout A); Rotunda `$12A` |
| D5 | **Glacia Estate** | `0x34` (`Rm 0x0DB`) | `0x06` | `0x0CC` (BIG): **Fire Rod** (`0x07`) | Ice Rod (`0x08`) lives in Wolfos Cave `0x120` |
| D6 | **Goron Mines** | `0x27` (`Rm 0x098`) | `0x36` | `0x088` (BIG): **Hammer** (`0x09`); `0x097` (sm): **Bombchu** (`0x4C`) | Goron Storage `0x10D` (Ent `0x5F`) holds **Fire Shield** (`0x05`); Mitt/Red Boomerang not yet in live chests |
| D7 | **Dread Galleon** *(Dragon Ship)* | `0x35` (`Rm 0x0D6`) | `0x30`/`0x38` | `0x0B3` (BIG): **Cane of Somaria** (`0x15`); Big Key dropped by Stalfos Knight in `0x0A2` | Farore rescue & reveal (`Dungeons/d7_farore_rescue.asm`) |
| D8 | **The Aether Spire** *(Sky tower & islands)* | `Rm 0x0B8` | `0x87` | `0x092` (BIG): **Red Mail** (`0x23`, *duplicate of Fortress `0x05C`*); `0x096`: D8 Sky Boss (`Sprite_D8SkyBoss`) | Signature D8 dungeon item not yet assigned (`0x092` BIG chest available once deduplicated) |
| — | **Fortress of Secrets** | `0x37` | `0x5E` *(planned `$4B`)* | `0x05C` (BIG): **Red Mail** (`0x23`); `0x03D` (BIG): **Silver Bow** (`0x3B`) | Post-Maku-Seed finale wing; Mirror Shield currently Beta 1 temp-unlock |

### Shrine Dungeons (Live Patched ROM Chests via `Core/patches.asm`)

| # | Shrine | Live Patched Chests (Physical Verified) | Notes |
|---|---|---|---|
| S0 | **Shrine of Origins** | `0x005` (sm, Ent `0x76` on `OW 0x40`): **Moon Pearl** (`0x1F`) | Early Abyss Minish tutorial *(Sky Elder fallback in `Rm 0x0F7` via `Sprites/NPCs/shrine_caretaker.asm`)* |
| S1 | **Shrine of Wisdom** | `0x07A` (BIG): **Pendant of Wisdom** (`0x38`); `0x09A` (BIG): **Piece of Heart** (`0x17`, patched in `Core/patches.asm:62`) | Live Ent `0x81` (`OW 0x91` -> `Rm 0x0CA`); Sea Zora keeper in `Rm 0x09A` grants **Flippers** (`0x1E`, `Sprites/NPCs/zora.asm`); **KORL** unlocks later at Farore's post-D7 Lyra Ship meeting (`Dungeons/d7_cove_ship.asm`) |
| S2 | **Shrine of Power** | `0x073` (BIG): **Pendant of Power** (`0x39`) + Small Key; `0x074` (sm): **Power Glove** (`0x1B`) | Live Ent `0x09` (`OW 0xB0` -> `Rm 0x084`); precedes D6, no Hammer required |
| S3 | **Shrine of Courage** | `0x007` (BIG): **Pendant of Courage** (`0x37`); `0x053` (BIG, Ent `0x0C` on `OW 0xA6`): **Lamp** (`0x12`) | Post-D7 (requires Somaria); `0x053` historically held **Mirror Shield (`0x06`)** before a D1/S3 room-list mixup put Lamp here — leaving D1/early game without Lamp and Mirror Shield without a chest |

### Notable Overworld Caves & Unstaged Wings (Live ROM Audit)

- **Live physical single-chest caves** *(note: extra table rows in `$01:E96E` beyond the 1 physical chest object are unreachable)*:
  - **Below Graveyard (`0x113`, Ent `0x5B`, 1 sm chest):** **Magic Mirror** (`0x1A`) *(table row `idx 141` Cape is unreachable)*.
  - **Spike Cave (`0x117`, Ent `0x41` on `OW 0x76`, 1 sm chest):** **Cane of Byrna** (`0x18` -> `ByrnaOwned` `$7EF3AC` via `Items/byrna.asm:74`) *(row `idx 142` unreachable; **Fishing Rod** `$7EF351 = 1` currently has no live chest/NPC receipt)*.
  - **Wolfos Cave (`0x120`, Ent `0x56`/`0x84`, 1 sm chest):** **Ice Rod** (`0x08`) *(rows `idx 153`/`159` unreachable)*.
  - **Room `0x0EC` (1 sm chest):** **Bottle #1** (`0x16`).
  - **Link's House (`0x104`, Ent `0x00`/`0x01`, 1 sm chest):** 20 Rupees (`0x36`).
- **Staged scripts on `master` NOT YET applied to live `.yazeproj/rom`:**
  - `Scripts/Proposals/apply_post_b1_missing_items.py` (Bow `0x066`, Mitt `0x099`, Mirror Shield `0x07C`, Red Boomerang `0x0D8`, Bottles `#2–#4`).
  - `Scripts/Proposals/stage_dungeon_overhaul_20261123.py` (D2/Shrines enemy & pacing overhaul).
  - `Scripts/Proposals/stage_upcoming_dungeons_20261123.py` (4 optional wings with placeholder Red Rupee `0x36` chests: Intro Docks Coastal Grotto `0x13C–0x13E`, Inside Lord Jabu-Jabu `0x130–0x134`, Hall of Secrets Root Nexus `0x135–0x13A`, Abyss Volcanic).

**Template:** [DUNGEON_TEMPLATE.md](DUNGEON_TEMPLATE.md) - Use this template when documenting new dungeons.

---

## 1. Overview

The code in `Dungeons/` is organized into three main areas:
1. **Custom Room Tags:** Scriptable room behaviors assigned via room headers.
2. **Enhanced Mechanics & Objects:** Minecart tracks, water gates, key blocks, spike subtypes, and enemy damage tables.
3. **Advanced Collision & Object Rendering:** Global (`$0E`), tileset-specific, and per-room (`$258090`) collision overrides plus custom multi-tile object rendering (`Dungeons/Objects/object_handler.asm`).

## 2. Custom Room Tags

- **Floor Puzzle (`floor_puzzle.asm`):** Replaces Tag `0x21` (`Holes0`, `$01CC00`). Lights `$0DED` -> `$0DEE` tiles; all lit opens shutters (`$0468`).
- **Crumble Floor (`crumblefloor_tag.asm`):** Replaces Tag `0x34` (`Holes3`, `$01CC08`). Crumbles `$0C62`/`$0C63` tiles into pits.
- **Positional Warp (`together_warp_tag.asm`):** Replaces Tag `0x3A` (`Holes8`). Sets warp target by quadrant.
- **Minish Shutter Door (`custom_tag.asm`):** Replaces Tag `0x36` (`Holes5`, `$01CC10`). Opens when `!CurrentMask == $05`.
- **Intro Cutscene (`custom_tag.asm`):** Replaces Tag `0x39` (`Holes7`). Runs Link's House opening telepathy sequence.

## 3. Dungeon Mechanics & Objects

- **Key Blocks (`keyblock.asm`):** Hooks `$01EB8C` to consume a small key (`$7EF36F`) on lock blocks.
- **Spike Block Subtypes (`spike_subtype.asm`):** Hooks `$0691D7` for subtype-indexed horizontal/vertical spike speeds.
- **Custom Object Handler (`Dungeons/Objects/object_handler.asm`):** Renders multi-tile custom objects (`$31`, `$32`, `$54`, minecart tracks, `KydreeokBody`, `IceFurnace`) from `Dungeons/Objects/Data/*.bin`.
- **Collision Layers:** `GlobalCollisionTables.asm` (Bank `$0E`) -> `CollisionTablesExpanded.asm` (`$0E942A`) -> `custom_collision.asm` (`$01B95B` / `$258090`).
- **Enemy Damage (`enemy_damage.asm`):** Overrides vanilla enemy bump-damage tables.

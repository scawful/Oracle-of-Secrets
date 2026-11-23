# Custom Items System

Reference for custom and modified items implemented on `master` (`Items/`, `Masks/extra_masks.asm`), reconciled against the live patched ROM (`Core/patches.asm`, `Core/beta1_temp_unlocks.asm`) on 2026-11-23.

## 1. Overview

The inventory uses a 6×4 main item grid (`Menu/menu.asm`, including Col 21 slots `$1F`–`$22`) plus four Bottle slots, a 3×3 Equipment Masks grid, a 3×3 Magic Rings grid, and the Magic Bag. Items are tracked in `Core/sram.asm` and dispatched via hooks in `Items/item_bindings.asm`, `Items/col21_items.asm`, and `Masks/extra_masks.asm`.

## 2. Modified Vanilla Items

### Hookshot / Goldstar (`Items/goldstar.asm`)
- **Hookshot** (`$7EF342`): obtained in **D4 Zora Temple (`Rm 0x036` BIG chest)**. Uses red handle palette in the menu.
- **Goldstar** (`GoldstarOwned`, `$7EF3A9`): morning-star melee upgrade sharing the Hookshot slot (L/R swap when owned; receipt ID `$13` via Old Man Mountain escort / `Sprites/NPCs/followers.asm`).

### Bow & Slingshot (`Items/slingshot.asm`)
- **Slingshot** (`$4E` receipt, `SlingshotBowFlags`): early ranged pebble launcher sharing the Bow slot; implemented in ASM, **not yet placed in a live ROM chest**.
- **Bow Lv1** (`$0B`): **not yet in a live ROM chest** (currently auto-granted in Beta 1 via `Core/beta1_temp_unlocks.asm` rule 4; staged proposal script `Scripts/Proposals/apply_post_b1_missing_items.py` targets D3 `Rm 0x066`).
- **Silver Bow** (`$3B`): **Fortress of Secrets (`Rm 0x03D` BIG chest)**.

### Ice Rod (`Items/ice_rod.asm`)
- Freezes water tiles into temporary 16×16 ice platforms.
- **Live placement:** **Wolfos Cave (`Rm 0x120`, 1 physical small chest)** *(table rows `idx 153`/`159` are unreachable extra rows)*.

### Roc's Feather (`Items/jump_feather.asm`, replaces Bug-Catching Net)
- Hop/jump action (`$21`).
- **Live placement:** **D2 Tail Palace (`Rm 0x07F` BIG chest)**.

### Bottles (`Items/bottle_net.asm`)
- Empty bottles perform the net-catching swing directly (no separate Bug-Catching Net).
- **Live placements:** `Rm 0x0EC` small chest (`idx 80`), **Catfish** drop (`Core/patches.asm:251`, `$1DE184 -> $16`), and Bottle Vendor. Bottles `#2–#4` are currently filled in Beta 1 by `Core/beta1_temp_unlocks.asm` rule 9 (unapplied proposal script targets `0x0E8`/`0x11E`/`0x11C`).

### Book of Secrets (`Items/book_of_secrets.asm`, replaces Book of Mudora)
- Translates Hylian text and reveals secrets (`BG2` peek). Library dash pickup.

### Cane of Byrna (`ByrnaOwned`, `$7EF3AC`) & Portal / Fishing Rod (`$7EF351`)
- **Cane of Byrna (`ByrnaOwned`, `$7EF3AC`)**: `Items/byrna.asm:74` (`org $098518 : dw ByrnaOwned&$FFFF`) decouples chest item `$18` from `CustomRods` (`$7EF351`), so **Spike Cave (`Rm 0x117`, `Ent 0x41`, 1 physical small chest)** directly grants **Cane of Byrna** in the live patched ROM. (`Core/beta1_temp_unlocks.asm` rule 2 remains only as a legacy-save fallback for pre-decoupling saves.)
- **Fishing Rod (`CustomRods` `$7EF351 = 1`) -> Portal Rod (`$7EF351 = 2`, `PortalRodOwned` `$7EF3A6`)**: **Fishing Rod currently has no live chest or NPC receipt writing `$7EF351 = 1`** after Item `$18` moved to `ByrnaOwned`. Once owned, **Maple** (`Sprites/NPCs/maple.asm:67`) upgrades `CustomRods` `1 -> 2` for **Portal Rod**.

## 3. Active Custom Items

### Ocarina (`Items/ocarina.asm`)
- Multi-song instrument (`$7EF34C`, `SongBits` `$7EF3B1`, `SkySoaringLearned` `$7EF3B2`). Cycle songs with L/R, play with Y.
- **Six songs:** Song of Healing (Mask Salesman), Song of Storms (Windmill), Song of Soaring (Eon Owl), Song of Time, Song of Secrets, plus Sky Soaring. *(Song of Time / Secrets / Sky Soaring currently have a Beta 1 temp unlock in `Core/beta1_temp_unlocks.asm` rule 3.)*
- **Live Ocarina grant:** **Ranch Girl** (`Sprites/NPCs/ranch_girl.asm`) after permanent Magic Powder cure.

### Bombchu (`Items/bombchu.asm`, `Items/bombchu_receipt.asm`)
- Wall-crawling explosive mouse (`$4C` receipt, `BombchuOwned`/`BombchuAmmo`).
- **Live placement:** **D6 Goron Mines (`Rm 0x097` small chest, `idx 158`)**.

### Gust Jar (`Items/gust_jar.asm`, menu slot `$1D`)
- Vacuum/gust tool (`GustJarOwned` = `$7EF3AE`, receipt ID `$4D`).
- **Live placement:** **Lyra Sea Twin Sandbars (`SW $A4`)** standing pickup (`Sprite_Collectible` `$52` in `Sprites/Objects/collectible.asm`).

### Heavy Sword / Goronblade (`Items/heavy_sword.asm`)
- Separately owned, selectable heavy blade (`HeavySword`, forged by Swordsmiths; currently has a Beta 1 temp grant in `Rm 0x121` via `Core/beta1_temp_unlocks.asm` rule 6).

### R1 Tumble Roll (`Items/tap_roll.asm`)
- Native ZSPR tumble-flip roll bound to `R` tap (always available).

### Col 21 Main Items (`$1F`–`$22`, `Items/col21_items.asm`)
Implemented in Bank `$69` (`$69C000..$69D9B9`) with SRAM `$7EF45A..$7EF45D`. **All four are currently unplaced in the live ROM** (pending item placement):

| Slot | Item | SRAM | Mechanics | Placement Status |
|---|---|---|---|---|
| `$1F` | **Clockwork Beetle** | `ClockworkBeetleOwned` (`$7EF45A`) | Remote-steered flying scout with shadow (`$38`) & smooth camera return; hits switches/enemies and grabs pickups | **Unplaced** |
| `$20` | **Switch Hook** | `SwitchHookCol21Owned` (`$7EF45B`) | Dedicated blue Oracle of Ages 16×16 pincer claw (`OAM Pal 2`, open -> clamp); swaps positions with blocks/enemies without replacing red Hookshot | **Unplaced** *(legacy `$7EF342=2` hook still sits in `Sprites/NPCs/hook_swap_brothers.asm`)* |
| `$21` | **Lens of Truth** | `LensOfTruthOwned` (`$7EF45C`) | SNES HDMA Ch5 Window 2 (`$2128/$2129`) circular truth-reveal lens (coexists with vanilla Ch7) | **Unplaced** |
| `$22` | **Tempest Harp** | `TempestHarpOwned` (`$7EF45D`) | 2-phase storm cast: twilight tint + raised glowing harp + rising sparkles -> forked sky-to-ground lightning pillars + thunder shake + peg-toggle (`$11=$16`) safe | **Unplaced** |

## 4. Passive Items — Magic Rings (`Items/magic_rings.asm`, `Masks/extra_masks.asm`)

Only `RingSlot1` (`$7EF3A3`) is worn at a time. Found rings (`FOUNDRINGS` `$7EF3A1` / `FOUNDRINGS_EX` `$7EF469`) are appraised by **Vasu** (`Sprites/NPCs/vasu.asm`) into owned rings (`MAGICRINGS` `$7EF3A2` / `MAGICRINGS_EX` `$7EF46A`).

| # | Ring | Bit / Byte | Effect | Live Placement Status |
|---|---|---|---|---|
| 1 | **Power Ring** | `$20` (`FOUNDRINGS`) | Sword damage classes 1–3 deal `+$10` | **Archery Minigame (`Rm 0x111`)**, 5-hit streak |
| 2 | **Armor Ring** | `$10` (`FOUNDRINGS`) | Halves incoming damage | `MagicRing_GrantUnfound` pool (Eon Zora `$1AE`, Error `$121`) |
| 3 | **Heart Ring** | `$08` (`FOUNDRINGS`) | Slow HP regeneration | `MagicRing_GrantUnfound` pool |
| 4 | **Light Ring** | `$04` (`FOUNDRINGS`) | Sword beams down to -2 hearts | `MagicRing_GrantUnfound` pool |
| 5 | **Blast Ring** | `$02` (`FOUNDRINGS`) | Increases bomb damage | `MagicRing_GrantUnfound` pool |
| 6 | **Steadfast Ring** | `$01` (`FOUNDRINGS`) | Reduces/prevents hit knockback | `MagicRing_GrantUnfound` pool |
| 7 | **Mana Ring** | `$01` (`FOUNDRINGS_EX`) | Passive MP regeneration | **No dedicated spot yet** (fallback in `ExtraRings_GrantUnfoundEx` once `#1–#6` exhausted) |
| 8 | **Charge Ring** | `$02` (`FOUNDRINGS_EX`) | Faster spin-attack charge | **No dedicated spot yet** (fallback in `ExtraRings_GrantUnfoundEx`) |
| 9 | **Whisp Ring** | `$04` (`FOUNDRINGS_EX`) | Blocks bubble/whisp status curses | **No dedicated spot yet** (fallback in `ExtraRings_GrantUnfoundEx`) |

## 5. Temporary Beta 1 Unlocks (`Core/beta1_temp_unlocks.asm`)

When `!ENABLE_BETA1_TEMP_UNLOCKS = 1`, the following unplaced/WIP items auto-unlock on progression triggers and must receive real permanent placements before 1.0: **Bow Lv1**, **Titan's Mitt**, **Mirror Shield**, **Red Boomerang**, **Bottles `#2–#4`**, **HeavySword (Goronblade)**, **Song of Time / Secrets / Sky Soaring**, and **KORL** mooring on `OW $30` *(plus a legacy-save fallback for `ByrnaOwned` if `$7EF351 != 0`; Fishing Rod `$7EF351 = 1` itself also needs a permanent pickup)*.

## 6. Consumable Items (Magic Bag, `Items/all_items.asm`)

- **Banana / Honeycombs:** restore `$10` HP.
- **Pineapple:** refills magic to `$80`.
- **Rock Meat:** counted in `RockMeatCount` (`$7EF38F`) for opening D6 Goron Mines.
- **Seashells, Deku Sticks:** placeholder entries (`CLC : RTS`).

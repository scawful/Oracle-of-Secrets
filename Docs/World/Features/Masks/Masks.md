# Mask & Form System

Reference for Link's transformation masks, forms, and Wardrobe outfits on `master` (`Masks/`, `Menu/menu_wardrobe.asm`), reconciled against live ASM on 2026-11-23.

## 1. System Architecture

- **`!CurrentMask` (`$02B2`):** Active form ID (`$00` = normal Human Link).
- **`!LinkGraphics` (`$BC`):** Active player sprite sheet bank (`$10` default, `$75`/`$77`/`$78`/`$7A`/`$FF` Wardrobe outfits, `$7B–$7D` Extra Masks).
- **3×3 Equipment Masks Grid (`Menu/menu.asm`, `Masks/extra_masks.asm`):** Displays all **9 equippable masks** (`BoundMask` slots `1..9`). Non-bound forms (`Minish`, `GBC`, `Moosh`, `Epona`, `Farore`) are triggered contextually rather than from the 3×3 grid.
- **Core Routines (`Masks/mask_routines.asm`):** `Link_TransformMask`, `Palette_ArmorAndGloves`, `LinkItem_CheckForSwordSwing_Masks`, `ResetToLinkGraphics`, and `ForceResetMask_GameOver` / `ForceResetMask_SaveAndQuit`.

## 2. Form & Mask ID Table (`!CurrentMask` `$02B2`)

| ID | Form / Mask | Grid Slot | SRAM Flag | Sword? | Live Acquisition Status |
|---|---|---|---|---|---|
| `$00` | **Human Link** | — | Always | Yes | Default (6 selectable outfits via Link's House Wardrobe) |
| `$01` | **Deku Mask** | Slot 1 | `DekuMask` (`$7EF349`) | No (spin/bubble/hover) | **Placed:** Tail Pond withered Deku Scrub + Song of Healing (`Sprites/NPCs/deku_scrub.asm`) |
| `$02` | **Zora Mask** | Slot 2 | `ZoraMask` (`$7EF347`) | Yes (swim + dive) | **Placed:** Zora Princess post-D4 + Song of Healing (`Sprites/NPCs/zora_princess.asm`) |
| `$03` | **Wolf Mask** | Slot 3 | `WolfMask` (`$7EF358`) | No (dig) | **Placed:** Quest Wolfos (`OW $1B`) + Song of Healing (`Sprites/Bosses/wolfos.asm`) |
| `$04` | **Bunny Hood** | Slot 4 | `BunnyHood` (`$7EF348`) | Yes (speed boost) | **Placed:** Happy Mask Salesman (`Rm 0x11F`, `Sprites/NPCs/mask_salesman.asm`) |
| `$05` | **Minish Form** | Portal | Context (`Tile 64/65`) | No | **Placed:** Minish portals from Shrine of Origins onward (`Masks/minish_form.asm`) |
| `$06` | **GBC Form** | Auto | `WORLDFLAG == $40` | Yes | **Automatic** in Eon Abyss (requires Moon Pearl; pre-Pearl shows 8-bit NES Link curse) |
| `$07` | **Moosh Form** | Context | Context | No (hover dash) | Contextual mount (`Masks/moosh.asm`) |
| `$08` | **Garo Mask** | Slot 6 | `GaroMaskOwned` (`$7EF3AF`) | Yes (+ 6f cape glide) | **Placed:** Desert Garo duel (`OW $36`) + Song of Healing (`Sprites/NPCs/garo.asm`) |
| `$09` | **Epona Mount** | Mount | `SideQuestProg2` `$01` | Mounted | **Placed:** Unlocked on permanent Ranch Girl Magic Powder cure (`Sprites/NPCs/ranch_girl.asm`) |
| `$0A` | **Playable Farore** | Story | Context | Yes | Story / partnership form (`Masks/farore_form.asm`) |
| `$0B` | **Goron Mask** | Slot 7 | `GoronMaskOwned` (`$7EF466`) | No (32×32 Punch + Spiked Roll) | **Unplaced** (`Masks/goron_mask.asm`, Bank `$7B`, ochre HUD `$28xx`) |
| `$0C` | **Frog Mask** | Slot 8 | `FrogMaskOwned` (`$7EF467`) | Yes (+ Tongue Lash) | **Unplaced** (`Masks/extra_masks.asm`, Bank `$7C`, mouth-anchored elastic tongue) |
| `$0D` | **Fierce Deity Mask** | Slot 9 | `FierceDeityMaskOwned` (`$7EF468`) | Yes (+ 8 MP Helix Spin) | **Unplaced** (`Masks/extra_masks.asm`, Bank `$7D`, 360° Helix Tempest Spin + 4 radial beams) |

*(Grid **Slot 5** is the **Stone Mask / Magic Cape** [`$7EF350`, `$19`], granted by the Happy Mask Salesman in `Rm 0x11F`. **King of Red Lions** sailing mount is tracked separately via `KORL_Unlocked` `$7EF439` bit 0, granted at Farore's post-D7 Lyra Ship meeting in `Dungeons/d7_cove_ship.asm` via `KORL_GrantUnlock` in `Items/korl_unlock.asm`.)*

## 3. Equippable Mask Abilities

- **Deku Mask (`Masks/deku_mask.asm`):** Spin attack, Magic Bubble projectile, Deku Flower launch & hover, bomb drop while hovering.
- **Zora Mask (`Masks/zora_mask.asm`):** Faster surface swim, `Y` dive (overworld invulnerable ripple, dungeon lower-layer `$EE=0` swim), sword usable.
- **Wolf Mask (`Masks/wolf_mask.asm`):** `Y` digs like vanilla Shovel; fast quadruped movement.
- **Bunny Hood (`Masks/bunny_hood.asm`):** Speed boost across walk/carry states (`BunnySpeedTable`).
- **Stone Mask / Magic Cape (`$19`):** Stealth invisibility (MP drain).
- **Garo Mask (`Masks/garo_mask.asm`):** 6-frame SP-7 cape glide + ninja agility.
- **Goron Mask (`Masks/goron_mask.asm`, Bank `$7B`):** Full `32×32` Minish-style Goron Link with alternating Punch combo (`B`), Goron Roll -> MP Spiked Roll + wall bonk (`Y`), sink-in-water, and pitfall frames.
- **Frog Mask (`Masks/extra_masks.asm`, Bank `$7C`):** 4-direction mouth-anchored rose-pink Elastic Tongue Lash (`Y`) + water-step behavior.
- **Fierce Deity Mask (`Masks/extra_masks.asm`, Bank `$7D`):** 8 MP Helix Tempest Spin (`Y`) firing 4 radial Helix Beams + boosted sword damage.

## 4. Wardrobe Outfits (`Menu/menu_wardrobe.asm`)

Located in Link's House back room (`WardrobeOutfitID` `$7EF459`, code in Bank `$6C:C000..$6CC707`). Switches between **6 outfits** (Minish Link, ALTTP Link, Awakening, NES Link, Classic Zelda, Tingle) stored in Banks `$10`, `$75`, `$77`, `$78`, `$7A` and FastROM `$FF` without consuming a mask slot. Parallel Worlds, TP Zelda and Tetra were cut on 2026-12-08 to free Banks `$76`, `$79` and `$7E` (`$FE`); they remain on `reserve_bench` in `Data/wardrobe_roster.json`.

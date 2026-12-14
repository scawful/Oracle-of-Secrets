# Shrines

Reconciled against live patched ROM (`Oracle-of-Secrets.yazeproj/rom` + `Core/patches.asm`) on 2026-11-23.

**Current active shrines:** Retain the three required Pendant Shrines in the Lyra Sea / East Kalyxo region alongside the early Abyss **Shrine of Origins**:
- **Shrine of Origins** (Abyss tutorial): Minish passage + **Moon Pearl** (`Rm 0x005`).
- **Shrine of Wisdom** (Sea Zora dry approach): **Pendant of Wisdom** -> Sea Zora trust gift (**Flippers**; **KORL** unlocks later at Farore's post-D7 Lyra Ship meeting) -> **D4 Zora Temple**.
- **Shrine of Power** (Mt. Crenel / east of desert, before D6): **Power Glove** + **Pendant of Power** (no Hammer required).
- **Shrine of Courage** (Courage Jungle Island, post-D7, requires Somaria Rod): **Pendant of Courage** -> **Master Sword** pedestal -> **D8 The Aether Spire**.

Each pendant dream returns Link to Maple's Abyss hut.

---

## Verified Live Patched ROM Shrine Overview

| Shrine | Live ROM Entrance(s) | Live Patched Chests (`Core/patches.asm`) | Boss | Notes |
|---|---|---|---|---|
| [Shrine of Origins](ShrineofOrigins.md) | `0x76` (`OW 0x40` -> `Rm 0x005`) | `0x005` (sm): **Moon Pearl** (`0x1F`) | None | Early Abyss Minish tutorial *(Sky Elder fallback in `Rm 0x0F7`, `Ent 0x71`, via `Sprites/NPCs/shrine_caretaker.asm`)* |
| [Shrine of Wisdom](ShrineofWisdom.md) | `0x81` (`OW 0x91` -> `Rm 0x0CA`) *(historical `0x33` / `OW 0x63`)* | `0x07A` (BIG): **Pendant of Wisdom** (`0x38`); `0x09A` (BIG): **Piece of Heart** (`0x17`, patched in `Core/patches.asm:62`) | None | Sea Zora keeper in `Rm 0x09A` grants **Flippers** (`0x1E`, `Sprites/NPCs/zora.asm`); **KORL** unlocks later at Farore's post-D7 Lyra Ship meeting (`Dungeons/d7_cove_ship.asm`) |
| [Shrine of Power](ShrineofPower.md) | `0x09` (`OW 0xB0` -> `Rm 0x084`) *(historical `0x03/0x05/0x09/0x0B` / `OW 0x4B`)* | `0x073` (BIG): **Pendant of Power** (`0x39`) + Small Key; `0x074` (sm): **Power Glove** (`0x1B`) | None (by design) | Separate internal Power Glove + Pendant chests (`Core/patches.asm:51-55`) |
| [Shrine of Courage](ShrineofCourage.md) | `0x0C` (`OW 0xA6` -> `Rm 0x053`) *(historical `OW 0x50`)* | `0x007` (BIG): **Pendant of Courage** (`0x37`); `0x053` (BIG): **Lamp** (`0x12`) | Planned (not implemented) | Post-D7 (requires Somaria); `0x053` historically held **Mirror Shield (`0x06`)** before Lamp was placed here by mistake |

---

## Historical Shrine Categories (Not Extra Essence Shrines)

- **Shrine of Sky** (`ShrineofSky.md`): Sky's required eighth essence belongs to main dungeon **D8 The Aether Spire** (`OW $87`).
- **Shrine of Sea** (`ShrineofSea.md`): Underwater Abyss area has its own separately scoped design; not an extra required essence shrine.

## See Also

- [LocationRegistry.md](../LocationRegistry.md) — Master location index
- [SHRINE_TEMPLATE.md](SHRINE_TEMPLATE.md) — Documentation template
- [Dungeons.md](../Dungeons/Dungeons.md) — Verified dungeon & chest overview

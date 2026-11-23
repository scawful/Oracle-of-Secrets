# Shrine of Wisdom

**Type:** Shrine
**Entrance ID(s):** `0x81` (`OW 0x91` -> `Rm 0x0CA`, scrollquad `$20` via `Core/patches.asm:77-80`; historical 2026-02 `0x33`)
**Overworld Location:** `OW 0x91` (Sea Zora island / Lyra Sea; historical 2026-02 snapshot `OW 0x63`)
**Reward:** Pendant of Wisdom (`0x38` in `Rm 0x07A` BIG chest)
**Boss:** None
**Dungeon Item:** **Zora Flippers (`0x1E`)** via Sea Zora shrine keeper NPC in dry room `0x9A` (`Sprites/NPCs/zora.asm`); `0x9A` BIG chest patched to **Piece of Heart (`0x17`)** in `Core/patches.asm:57-64`

---

## Overview

Pendant of Wisdom chest is in room `0x7A` (item `0x38`, `Core/patches.asm:66-70`). Active ROM entrance `0x81` on `OW 0x91` enters room `0x0CA`. Per `Core/patches.asm:57-64`, the Sea Zora shrine keeper in dry room `0x9A` grants **Zora Flippers** (`Sprites/NPCs/zora.asm`), letting Link swim north to `0x7A` for the Pendant, while the `0x9A` big chest is patched at build time to a **Piece of Heart (`0x17`)**. Room names below retain vanilla Swamp Palace labels where Oracle names are not yet assigned.

| Room | Name | Grid (row, col) | Notes |
|------|------|-----------------|-------|
| 0x7A | Pendant | 7, 10 | Pendant of Wisdom BIG chest (`0x38`) |
| 0x8A | Penultimate | 8, 10 | |
| 0x9A | Keeper Room | 9, 10 | Sea Zora keeper grants **Flippers (`0x1E`)**; BIG chest patched to **Piece of Heart (`0x17`)** (`Core/patches.asm:62`) |
| 0xAA | Map Chest | 10, 10 | |
| 0xBA | Dark Antifairy / Key Pot | 11, 10 | |
| 0xC9 | Lower Entrance | 12, 9 | Historical `0x33` snapshot |
| 0xCA | Main Entrance | 12, 10 | Active ROM entrance `0x81` (`OW 0x91`) |


---

## Room Layout

```
Column 10, rows 7-12: 0x7A -> 0x8A -> 0x9A -> 0xAA -> 0xBA -> 0xCA (doors run south).
Room 0xC9 at row 12, col 9; door 0xC9 -> 0xCA (east).
```


---

## Generation Notes

**Generated with:** `location_mapper.py --location shrine_of_wisdom`

**Date:** 2026-02-04

# Shrine of Power

**Type:** Shrine
**Entrance ID(s):** `0x09` (`OW 0xB0` -> `Rm 0x084`; historical 2026-02 `0x03`, `0x05`, `0x09`, `0x0B` from `OW 0x4B`)
**Overworld Location:** `OW 0xB0` (Lyra Sea volcanic shelf near Goron Mines; historical snapshot `OW 0x4B`)
**Reward:** Pendant of Power (`0x39` in `Rm 0x073` BIG chest, `Core/patches.asm:51-55`)
**Boss:** None (intentional shrine design)
**Dungeon Item:** Power Glove (`0x1B` in `Rm 0x074` small chest)

---

## Overview

Volcanic-themed shrine on the volcanic shelf (`OW 0xB0`). Awards **Power Glove (`0x1B`)** in `0x74` and **Pendant of Power (`0x39`)** in `0x73` (one of three pendants needed to forge the Master Sword).

**Status:** Beta — rooms exist and connectivity is good; `Rm 0x73` BIG chest holds Pendant of Power (`0x39`, enforced by `Core/patches.asm:51-55`) plus a Small Key, and `Rm 0x74` small chest holds **Power Glove (`0x1B`)**.

## Rooms (8 per all sources)

| Room | Name | Blockset | Palette | Notes |
|------|------|----------|---------|-------|
| 0x73 | Big Chest | 13 | 24 | |
| 0x74 | Map Chest | 13 | 24 | tag1=62 |
| 0x75 | Big Key Chest | 13 | 24 | tag1=23 (dark room) |
| 0x76 | Water Drain | 13 | 24 | Also listed under D4 Zora Temple in some sources |
| 0x83 | West Entrance | 13 | 24 | tag1=23 (dark room) |
| 0x84 | Main Entrance | 13 | 24 | Entrance 0x09 leads here |
| 0x85 | East Entrance | 13 | 24 | tag1=3 |
| 0x86 | Another Entrance | 13 | 24 | Entrance 0x05 leads here; tag1=23 (dark room) |

All rooms share blockset 13 / palette 24 (volcanic). Grid layout: 2x4 block at rows 7-8, cols 3-6.

## Known Issues (rechecked 2026-10-12)

1. **Lava pit corner tile collision** — known collision issue per Release Roadmap.
2. **Room 0x76 ownership** — also listed as "Zora Temple (Water Drain)" in some data sources. Needs clarification.

---

## Room Layout

```
     Col 3    Col 4    Col 5    Col 6
Row 7: 0x73    0x74    0x75    0x76
Row 8: 0x83    0x84    0x85    0x86
```

Entrances at south row (0x83-0x86), chest/key rooms at north row (0x73-0x76).

---

## Generation Notes

**Generated with:** `location_mapper.py --location shrine_of_power`
**Date:** 2026-02-04
**Updated:** 2026-02-13 (room assessment, ownership resolution, pendant issue, no-boss decision)

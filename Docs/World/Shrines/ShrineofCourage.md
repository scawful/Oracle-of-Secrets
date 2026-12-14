# Shrine of Courage

**Type:** Shrine
**Entrance ID(s):** `0x0C` (`OW 0xA6` -> `Rm 0x053`, dungeon ID `0x00` since 2026-09-27, was `0x09`; not shared with Fortress of Secrets `0x37` -> `Rm 0x0C`)
**Overworld Location:** `OW 0xA6` (Lyra Sea Jungle Island; historical 2026-02 snapshot `OW 0x50`)
**Reward:** Pendant of Courage (`0x37` in `Rm 0x007` BIG chest)
**Boss:** Vaati (designed as Vitreous reskin — NOT IMPLEMENTED)
**Dungeon Item:** **Red Mail (`0x23`)** in `Rm 0x053` BIG chest (live editable 3001f8e3, 2026-12-14; decisions.org 2026-12-09 "S3 $053 keeps Red Mail"). Earlier: Lamp `0x12`, Mirror Shield `0x06`.

---

## Overview

Shadow/temporal themed shrine in the Eon Abyss. Awards the Pendant of Courage, one of three pendants needed to forge the Master Sword.

**Status:** Stub — 7 rooms in dungeons.json (2026-09-26), no boss code, odd dungeon ID 0x09 (see Known Issues 1).

## Rooms (7, ROM connectivity 2026-09-26)

Room ownership from ROM connectivity (mutual doors, stair objects, warp tiles), room census 2026-09-26.
All seven rooms use blockset 7, palette 15 (same as D1). Rooms 0x16/0x26 are Zora Temple (D4);
0x23 is the Master Sword Cave (entrance 0x18).

| Room | Links (ROM) | Chest (z3ed) | Notes |
|------|-------------|--------------|-------|
| 0x07 | door S to 0x17; 4 warp tiles -> 0x63 | big chest, item 0x37 | pendant room |
| 0x17 | door N to 0x07; stair to 0x43 | item 0x25 | Opening it sets `$7EF364` (compass bits) = `$0008`; text "Big Chest Key" |
| 0x32 | stair to 0x33 | item 0x32 (big key) | tag1 0x32 |
| 0x33 | stairs to 0x32 and 0x43 | none | Lanmolas (vanilla leftover boss) |
| 0x43 | stairs to 0x17 and 0x33; door S to 0x53 | none | |
| 0x53 | door N to 0x43; exit door | big chest, live ROM item `0x12` (Lamp; historically `0x06` Mirror Shield) | entrance room (entrance `0x0C` on `OW 0xA6`); big-key door |
| 0x63 | only in: 0x07 warp tiles (holewarp 0x63) | small key | tag1 0x32 (chest hidden until the tag fires); no door or stair object |

## Known Issues (2026-02-13)

1. **FIXED: dungeon ID 0x09 was odd.** Entrance `0x0C` uses its own ID `0x00` since `Data/rom_patches/s3_dungeon_id_2026-09-27.json` (scawful 2026-10-19: "Yes, give S3 its own dungeon ID $00 so keys and maps stop leaking."). Small keys `$7EF37C`, compass/big key/map bit `$8000`, pause-map slot 0 (`shrines_pause_maps_2026-11-20.json`; slot 0 lists `0x07 0x17 0x32 0x33 0x43 0x53 0x63`, no other slot does). 2026-12-14 (`claude/courage-id-1214`): OOSD key load/save drop the vanilla `$02 -> $00` alias so no other ID can touch `$7EF37C`; guarded by `Tests/test_courage_dungeon_id.py`. Original finding, runtime check on b28 (2026-09-26, headless Mesen2):
   - Small keys: slot = ID/2 = 4 (`$7EF380`), the same slot as dungeon ID 0x08 (entrance 0x24, Final Boss Route, room 0x15). Two keys taken in S3 showed as 2 keys in the Final Boss Route; one spent there left 1 key in S3.
   - Compass / big key / map bits: `DungeonMask` is read at byte offset 9, giving `$0008`, which is Dragon Ship's bit (ID 0x18). The 0x17 chest set `$7EF364 = $0008`. A D7 big key therefore opens S3 big-key doors (0x53, 0x17) and the reverse.
   - The pause-map room grids have no slot for an odd ID; rooms 0x33/0x43/0x53/0x63 sit in the Shrine of Power (0x06) grid.
   Needs a dungeon ID decision (not assigned here). The old note "entrance 0x0C shared with Fortress of Secrets" was a room/entrance mix-up: room 0x0C is the Fortress entrance room, entered by entrance 0x37.
2. **No Vaati boss implementation** — design docs describe Vitreous reskin but no ASM exists.
3. **Lanmolas in room 0x33 is a vanilla leftover** — not the intended S3 boss.
4. **Vaati reward path not implemented** — S3 Courage reward should come from Vaati boss clear, not a chest; Courage (item 0x37, receipt sets $7EF374 bit $04) is currently an ordinary big chest in room 0x07; room 0x7A (S1) correctly holds 0x38 = Pendant of Wisdom (Core/patches.asm:13).
5. **dungeons.json SOC entry** — lists 0x07/0x17/0x32/0x33/0x43/0x53/0x63 with regenerated stairs/doors (2026-09-26).
6. **Room labels still carry vanilla names** — rooms 0x07, 0x17, 0x32 need Oracle-appropriate names.

---

## Room Layout

```
[To be mapped — 0x33/0x43/0x53/0x63 form a column in grid col 3, rows 3-6;
 0x32 is west of 0x33 (stairs); 0x07/0x17 are col 7, rows 0-1 (0x17 stairs to 0x43)]
```

---

## Generation Notes

**Generated with:** `location_mapper.py --location shrine_of_courage`
**Date:** 2026-02-04
**Updated:** 2026-02-13 (room assessment, ownership split from SOP, partial SOC entry); 2026-09-26 (entrance, room list and dungeon ID checked against the ROM and b28 runtime)

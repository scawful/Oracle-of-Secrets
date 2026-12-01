# Mushroom Grotto - Dungeon Map

**Dungeon ID:** D1
**Entrance IDs:** 0x26
**OW Screen:** 0x10
**Boss:** Manhandla (`Sprites/Bosses/manhandla_grotto.asm` via `manhandla.asm`, sprite `$88`, room 0x5A)
**Miniboss:** Giant Helmet ChuChu (`Sprites/Enemies/giant_helmet_chuchu.asm`, room 0x3B); Vampire Bat moves to Shallow Root Nexus 0x22
**Dungeon Item:** Conn's Slingshot (`$4E`), Big Chest in room 0x2A (`Items/slingshot.asm`)
**Entrance Room:** 0x4A

*First dungeon, forest themed (blockset=7, palette=15; boss room palette=16)*

D1 has exactly 15 rooms. Rooms 0x07, 0x17, 0x32, 0x33, 0x43, 0x53 and 0x63
belong to the Shrine of Courage (`shrines.shrine_courage` in
`Data/location_registry.json`), not to D1.

---

## Floor Layout

All 15 rooms are on F1 (16-column room grid, rows 0x00..0x60):

```
        col 9    col A    col B
row 0   0x09     0x0A     0x0B
row 1   0x19     0x1A     0x1B
row 2            0x2A     0x2B
row 3            0x3A     0x3B
row 4            0x4A     0x4B
row 5            0x5A     0x5B
row 6            0x6A
```

---

## Room Statistics

| Room | Obj | Tracks | Role |
|------|-----|--------|------|
| 0x09 | 103 | - | Warp / key room (Small Key pot + Small Key chest) |
| 0x0A | 84 | - | NW key-block corridor (two `$F98` key blocks) |
| 0x0B | 96 | - | Mushroom room (Mushroom `0x29`) |
| 0x19 | 110 | - | Dark maze (Map `0x33`, Small Key pot) |
| 0x1A | 131 | 2 | Upper stair room |
| 0x1B | 84 | 2 | Big Key room (Big Key `0x32`, pot-switch chest reveal) |
| 0x2A | 100 | 2 | Big Chest hub (Conn's Slingshot `$4E`) |
| 0x2B | 78 | - | Minish loop |
| 0x3A | 190 | - | Center hub |
| 0x3B | 77 | 2 | Vampire Bat wing (miniboss, SE shutter) |
| 0x4A | 135 | 4 | Entrance (Small Key chest) |
| 0x4B | 120 | 4 | East wing (38-star room, Lamp `0x12`, Small Key pot) |
| 0x5A | 10 | - | Boss arena (Manhandla / Big Chuchu) |
| 0x5B | 57 | - | Crystal wing (Big Chest Key `0x25`, Small Key pot) |
| 0x6A | 76 | 4 | Room 0x6A |

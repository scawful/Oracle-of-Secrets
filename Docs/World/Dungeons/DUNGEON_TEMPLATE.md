# [Dungeon Name] - Dungeon Map

**Dungeon ID:** [0x##]
**Boss:** [Boss Name] ([Sprite ID or notes])
**Dungeon Item:** [Item(s) obtained]
**Big Chest:** Room [0x##] ([location description])
**Miniboss:** [Name] in Room [0x##]

---

## Required design references

Complete all three rows in each design brief before choosing the layout.
Record the exact build, room ID or archive link, observable design choice,
and what that choice contributes to the Oracle room. Reuse a relevant
completed comparison for small passes. Include selected-art renders and
protected routes for major redesigns.

| Source | Build, room, and evidence | Design choice and its effect here |
| --- | --- | --- |
| Oracle of Secrets | Current room and scawful's older layouts or private proposals | |
| Nintendo | A Link to the Past | |
| Zelda III hacking community | Start with Allhallows Eve, or use another verified hack with a relevant room | |

## Floor Layout

### Floor [N] (Main Level) - [Grid size]

```
                    NORTH
                      ↑
┌─────────┐   ┌─────────┐   ┌─────────┐
│   0x##  │───│   0x##  │───│   0x##  │
│  [name] │   │  [name] │   │  [name] │
│ ### obj │   │ ### obj │   │ ### obj │
│  # door │   │  # door │   │  # door │
└────┬────┘   └────┬────┘   └────┬────┘
     │             │             │
     │[conn type]  │[conn type]  │[conn type]
     │             │             │
```

**Floor N Connections:**

| From | To | Type | Notes |
|------|----|------|-------|
| 0x## | 0x## | stair/hole | Description |

---

### Basement [N]

```
[ASCII layout]
```

**Basement N Connections:**

| From | To | Type |
|------|----|------|
| 0x## | 0x## | stair up |

---

## Progression Path

```
ENTRANCE (0x##)
     │
     ├──→ [First milestone/area]
     │        │
     │        └──→ [Sub-area or key item]
     │
     ├──→ [Second milestone/area]
     │
     └──→ [Boss area]
              │
              └──→ BOSS DEFEATED → Exit
```

---

## Room Statistics

| Room | Obj | Door | Tracks | Role |
|------|-----|------|--------|------|
| 0x## | ### | # | ### | ENTRANCE |
| 0x## | ### | # | ### | MINIBOSS |
| 0x## | ### | # | ### | BIG CHEST |
| 0x## | ### | # | ### | **BOSS** |

**Notes:**
- Track-heavy rooms: [list rooms with significant tracks]
- Key doors: [list rooms with key requirements]

---

## Special Features

### [Feature Name] (if applicable)

- Description of unique mechanics in this dungeon
- Puzzle types used
- Custom collision requirements

---

## See Also

- [[Dungeon]_Tracks.md]([Dungeon]_Tracks.md) - Detailed track layouts (if applicable)
- [Related documentation links]

---

## Generation Notes

**Generated with:** `z3ed dungeon-*` commands
**ROM:** [ROM filename]
**Date:** [YYYY-MM-DD]

### z3ed Commands Used

```bash
# List all objects in a room
z3ed dungeon-list-objects --rom=<path> --room=0x##

# Get room graph/connections
z3ed dungeon-graph --rom=<path> --room=0x##

# Get dungeon group info
z3ed dungeon-group --rom=<path> --dungeon=0x##

# Get ASCII map (if applicable)
z3ed dungeon-map --rom=<path> --room=0x##
```

### Reusing or retiring dungeon graphics

Run the catalog on the actual cartridge when a room change needs new background
art. To inspect a character, keep the full room corpus and use the target room
as the viewing context. For a PNG import, the dry run supplies the equivalent
`dungeon_usage_argv` for its changed cells.

```sh
z3ed dungeon-tile8-catalog --rom "Goron Mines - Rockfall.sfc" --room=099 --character=142 --format=text
z3ed dungeon-tile8-catalog --rom "Goron Mines - Rockfall.sfc" --budget=discretionary_retirement_review --format=text
```

Record which objects and rooms use the art, which physical sheet would change,
and what any unresolved references leave open. Prefer art that is already
loaded with the right palette. Use an existing private kit for a local
replacement, or retire a shared decoration when the replacement improves its
other rooms too. Review the expanded sheet budget before adding another copy.
In Goron Mines, both punch stages belong to the same placed rock. Its private
art occupies four cells, while shared character `$1EC` supplies the lamp mask.

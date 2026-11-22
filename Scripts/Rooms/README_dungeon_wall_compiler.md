# Compile and verify native lower wall loops

Start with the walkable lower floor in full-room Tile8 coordinates. Use the
[three-reference design study](../../Docs/World/Dungeons/DUNGEON_TEMPLATE.md)
to choose the footprint. Keep a separate footprint for a real pit or shaft.
The compiler turns the union of floor rectangles into one closed clockwise
boundary, places the native four-tile-deep lower wall faces and eight native
corner variants, and binds declared south-facing stair mouths.

## Compile against the actual layout

```sh
python3 Scripts/Rooms/dungeon_wall_compiler.py probe-layout \
  --rom scratch.sfc --room 0x88 --out layout-tiles.json
python3 Scripts/Rooms/dungeon_wall_compiler.py compile \
  --spec lower-room.json --layout-tiles layout-tiles.json --out lower-loop.json
```

Use the authoring ROM for the probe. It strips the selected room's authored
objects on a disposable copy, preserves the room header and native door records,
and reads the resulting tile attributes. On an experimental project, also
pass its supported `--manifest` and `--experimental-page-tile16` arguments.
The receipt binds the room, layout ID, and source ROM SHA-256. Bind the same
hash in your guarded write plan.

```json
{
  "room_id": "0x88",
  "layout_id": 7,
  "floor_rects_tile8": [[28,24,40,40],[40,34,52,44]],
  "south_stairs_tile8": [[28,40],[46,44]],
  "clear_wall_rects_tile8": [[0,26,22,28],[20,28,22,54],[20,54,52,56]],
  "review_room": true
}
```

- All rectangles are half-open. The full 64×64 room is the coordinate domain,
  including cells outside the current camera view or across a quadrant line.
  A footprint beyond the room boundary fails. Author actual adjacent-room
  seams with the existing doors, room graph and native passage checks.
- The native shape needs one connected rectilinear floor, no holes, corner
  pinches or overlapping returns, and two-tile increments on straight runs.
  The compiler splits spans longer than 32 tiles and reserves full corner
  footprints. A stair port must fit inside a south wall run, away from returns.
- Floor that crosses a structural layout wall fails. For a deliberate wall
  overlap, put the confirmed contact in `layout_join_rects_tile8`. The compiler
  retains the actual overlapping cells in the receipt. For a wall supplied by
  the layout, `inherit_wall_rects_tile8` must cover whole compiled pieces and
  the probe must show a blocking face on the lower plane. A different silhouette
  may need a different layout and a separate door and landing review.
- Use `clear_wall_rects_tile8` to reserve a rail or passage strip outside the
  wall footprint. Check the rail's visual material, route and tile collision
  separately. BG2 wall paint can coexist with a rail on BG1, which may still
  look like the rail crosses the wall in the composite.

## Check the saved composition

Add the compiler's `objects` to a guarded room object plan. Keep the BG2 floor
before the walls and each stair after the wall it cuts. Remove superseded
pieces. Read back the room and capture its ordered writes with
`z3ed dungeon-object-validate --room=0x88 --rom=candidate.sfc --trace-out=trace.json`.

```sh
python3 Scripts/Rooms/dungeon_wall_compiler.py check \
  --loop lower-loop.json --trace trace.json --out wall-check.json
```

The check requires one exact native instance for each piece, its full BG2 tile
extent, and the expected final painter at every wall or stair cell. With
`review_room`, it also flags lower-wall and deep-rim pieces left outside the
planned loop. If the room has a separate shaft or other lower-wall assembly,
list its exact records in `other_wall_objects` in the compiled loop document
and run its own closure audit. A pit rim can be compiled and audited with
`dungeon_pit_compiler.py` and `dungeon_route_audit.py`.

Review the actual composite and inspect both landings in the selected art.
Use loaded collision snapshots and `terrain_regions` for the lower floor and
real hazard. Replay affected stair ports, usable door approaches, and cart
connections. The compiler covers native axis-aligned lower walls and south
auto-stairs. Diagonals, other stair families and pixel priority need their
own measured construction and proof.

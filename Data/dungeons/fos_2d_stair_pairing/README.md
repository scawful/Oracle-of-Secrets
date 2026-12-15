# Fortress of Secrets $02D stair pairing (agy-fos-2d-stairs-1214)

Room `$02D` sends its two spiral stairs to the wrong floors. This plan swaps
the two header stair bytes. No object, door, sprite or other room changes.

## The defect on live `17067644`

| Room | Stair object | Header slot | Goes to | Lands at | Stair there? |
|---|---|---|---|---|---|
| `$03D` | `0x138` up (14,4) | stair1 | `$02D` | (14,4) | yes, `0x139` down |
| `$02D` | `0x138` up (46,4) | stair1 = `$3D` | `$03D` | (46,4) | **no**: inside the Silver Arrows big-chest pocket, at the chest |
| `$02D` | `0x139` down (14,4) | stair2 = `$1D` | `$01D` | (14,4) | **no**: in the Big Key door frame to `$00D` |
| `$01D` | `0x139` down (46,4) | stair1 | `$02D` | (46,4) | yes, `0x138` up |

The vanilla engine keeps Link's X/Y through a spiral stair
(`SpiralStairs_FindLandingSpot`, `$07:F391`, starts from `$22/$20`), so each
pair must sit at the same tile on both floors. `$02D`'s holewarp is `$3D`, so
`$03D` is the floor below. Its down stair must therefore go to `$03D` and its up
stair to `$01D`. Right now a player who climbs from `$03D` and steps back onto
the stair skips `$02D` and lands at the Big Key door. The NE up stair drops
Link into the walled `$03D` chest pocket (past its spike gate).

The private FoS improve ROM `b991aa40` (Cursor redesign, not live) also routes
`$02D`'s up stair to `$1D`. That is an independent sign of the same intent.

## Change

`stair1 0x3D -> 0x1D`, `stair2 0x1D -> 0x3D` at header PC `0x1104F6` (bytes
`0x110500/0x110501`). The holewarp stays `$3D`. See
[fos_2d_stair_pairing_1214.json](fos_2d_stair_pairing_1214.json) for the
commands, readback, result hash and rollback.

## Checks on the private scratch copy

- `dungeon-room-diff --all` against live: only `0x2D`, category `header`.
- `dungeon-design-audit --rooms 0x1D,0x2D,0x3D`: 4 stair pairing warnings
  become 0. Errors stay at 5: the pre-existing "no 0x001 host wall" lint on
  the GT layout stairs.
- `dungeon-doctor --all`: 307 valid / 19 warning / 10 error rooms, 39 findings,
  the same as live.
- Every `$01D`/`$02D`/`$03D` stair now lands on a matching stair.

No live write. Writing to the live ROM needs scawful's OK. Nobody has played
this yet: earned play through `$03D -> $02D -> $01D` and back is still owed by
the sole operator.

  ; This is which room each track should start in if it hasn't already
  ; been given a track.
  ;
  ; Core track assignments preserve the placed carts (2026-09-14).
  ; Planned tracks remain from goron_mines_minecart_design.md:
  ;  0: 0x98 Entrance (F1)       — ACTIVE   8: 0xB9 B1 SE          — stop (12,50) $B9
  ;  1: 0x97 SW Hall (F1)        — ACTIVE   9: 0x78 Miniboss (F1)  — stop (18,46) $B9
  ;  2: 0x87 West Hall (F1)      — ACTIVE  10: 0x89 East Hall (F1) — ACTIVE
  ;  3: 0x88 Big Chest (F1)      — ACTIVE  11: 0xDA B2 East        — planned HIGH
  ;  4: 0x77 NW Hall (F1)        — planned HIGH  12: 0xD9 B2 Mid   — stop (12,16) $B9
  ;  5: 0xA8 B1 NW               — planned HIGH  13: D8→D7 lower shuttle — private active
  ;  6: 0xB8 B1 SW               — planned HIGH  14: 0x79 NE  — stop (14,14) $B7
  ;  7: 0xB8 B1 SW #2            — stop (14,50) $B8  15: retired (overlord bit-7)
  ;                                               16: 0xD8 Pre-Boss — planned HIGH
  ;                                               17: retired; $99 (42,48) is the far dock of track 10
  ;                                               18: 0xD7 South Chasm — stop (32,54) $BA
  ;
  ; Coordinates and authoring dependencies:
  ;   - Tracks 0-3: Core starts; T1/T2 match placed sprites (2026-09-14).
  ;     T2 also requires the route-repair stop at room $87 tile (46,48).
  ;   - Tracks 4-18: Aligned to stop tiles in Wave 6/7 D6 plans
  ;   - Track 7: 0xB8 arrival stop (14,50) $B8 (no cart sprite in room)
  ;   - Tracks 9,14: Aligned to custom collision stops in 0x78 (18,46) and 0x79 (14,14)
  ;
  ; Planned tracks 4-31 are part of the shipped 32-word table.
  ;
  .TrackStartingRooms
  dw $0098, $0000, $0000, $0088  ; Tracks 0-3  (0: $98<->$97, 1/2 retired, 3: $88/$87/$77/$97N)
  dw $0000, $00A8, $0000, $0000  ; Tracks 4-7  (4/6/7 retired: no $A3 sprite placed; 5: B1 NW $A8->$B8)
  dw $00B9, $0078, $0089, $00DA  ; Tracks 8-11 (planned: B1 SE, Miniboss, E Hall, B2 E)
  dw $00D9, $00D8, $0079, $0000  ; Tracks 12-15(B2 Mid, B2 West, NE Hall, 15 retired)
  dw $00D8, $0000, $00D7, $0099  ; Tracks 16-19(D8 Pre-Boss, 17 retired, 0xD7 South Chasm, 19 ore wagon)
  dw $0000, $0000, $0000, $0000  ; Tracks 20-23 reserved
  dw $0000, $0000, $0000, $0000  ; Tracks 24-27 reserved
  dw $0000, $0000, $0000, $0000  ; Tracks 28-31 reserved

  ; Starting X/Y coordinates for each track's initial spawn position.
  ;
  ; Coordinate formula: WRAM = room_base + (tile_pos * 8)
  ;   room_base_X = (roomID % 16) * $200
  ;   room_base_Y = (roomID / 16) * $200
  ;
  ; Core tracks (0-3): Match placed sprites and the route-repair stops.
  ; Planned tracks (4-16): Aligned to stop tiles found in ROM collision
  ;   data at bank $A5 (audited 2026-02-13). Place sprites at these exact
  ;   coordinates in yaze sprite editor.
  ;
  ;   Track  Room  Stop tile       Tile(X,Y)  Stop type
  ;   ─────  ────  ──────────────  ─────────  ─────────
  ;     0    0x98  (44,48)         (44, 48)   BA STOP_W   ✓ verified ($98<->$97 Scawful-097)
  ;     1    retired             —          —          merged into Track 0
  ;     2    retired             —          —          merged into Track 3
  ;     3    0x88  (44,26)         (44, 26)   BA STOP_W   ✓ verified ($88/$87/$77/$97N)
  ;     4    0x77  (16,21)         (16, 21)   B7 STOP_S
  ;     5    0xA8  (14,44)         (14, 44)   B7 STOP_S
  ;     6    0xB8  (14, 2)         (14,  2)   B7 STOP_S
  ;     7    0xB8  (14,50)         (14, 50)   B8 STOP_N   (arrival stop; no cart in room)
  ;     8    0xB9  (12,50)         (12, 50)   B9 STOP_E   (D0 (28,22) -> NE (46,22) BA / NW (16,22) B9)
  ;     9    0x78  (18,46)         (18, 46)   B9 STOP_E
  ;    10    0x89  (14,34)         (14, 34)   B8 STOP_N; far dock $99 (42,48) $B9
  ;    11    0xDA  (52,10)         (52, 10)   B7 STOP_S
  ;    12    0xD9  (12,16)         (12, 16)   B9 STOP_E
  ;    13    0xD8  (56,54)         (56, 54)   BA STOP_W; paired D7(42,40)
  ;    14    0x79  (14,14)         (14, 14)   B7 STOP_S
  ;    15    retired             —          —          merged into Track 0
  ;    16    0xD8  (14,14)         (14, 14)   B9 STOP_E
  ;    17    retired             —          —          merged into Track 10
  ;    18    0xD7  (32,54)         (32, 54)   BA STOP_W   (south chasm; west stop (12,54) B9)
  ;    19    0x99  (36,48)         (36, 48)   BA STOP_W   (Goron ore wagon)
  ;
  .TrackStartingRoomsEnd
  assert .TrackStartingRoomsEnd-.TrackStartingRooms == $20*2, "Minecart Rooms table must contain 32 words"

  .TrackStartingX
  dw $1160, $0000, $0000, $1160  ; Tracks 0-3  (T0: 0x98 t44, T1/T2 retired -> $0000)
  dw $0000, $1070, $0000, $0000  ; Tracks 4-7  (T4/T6/T7 retired -> $0000; T5: 0xA8 t14)
  dw $1260, $1090, $1270, $15A0  ; Tracks 8-11 (0xB9 t12, 0x78 t18, 0x89 t14, 0xDA t52)
  dw $1260, $11C0, $1270, $0000  ; Tracks 12-15(0xD9 t12, D8 SE t56, 0x79 t14, T15 retired)
  dw $1070, $0000, $0F00, $1320  ; Tracks 16-19(0xD8 t14, 17 retired, 0xD7 t32, 19 ore wagon)
  dw $0000, $0000, $0000, $0000  ; Tracks 20-23 reserved
  dw $0000, $0000, $0000, $0000  ; Tracks 24-27 reserved
  dw $0000, $0000, $0000, $0000  ; Tracks 28-31 reserved

  .TrackStartingXEnd
  assert .TrackStartingXEnd-.TrackStartingX == $20*2, "Minecart X table must contain 32 words"

  .TrackStartingY
  dw $1380, $0000, $0000, $10D0  ; Tracks 0-3  (T1/T2 retired -> $0000)
  dw $0000, $1560, $0000, $0000  ; Tracks 4-7  (T4/T6/T7 retired -> $0000; T5: 0xA8 t44)
  dw $1790, $0F70, $1110, $1A50  ; Tracks 8-11 (0xB9 t50, 0x78 t46, 0x89 t34, 0xDA t10)
  dw $1A80, $1BB0, $0E70, $0000  ; Tracks 12-15(0xD9 t16, D8 SE t54, 0x79 t14, T15 retired)
  dw $1A70, $0000, $1BB0, $1380  ; Tracks 16-19(0xD8 t14, 17 retired, 0xD7 t54, 19 ore wagon)
  dw $0000, $0000, $0000, $0000  ; Tracks 20-23 reserved
  dw $0000, $0000, $0000, $0000  ; Tracks 24-27 reserved
  dw $0000, $0000, $0000, $0000  ; Tracks 28-31 reserved

  .TrackStartingYEnd
  assert .TrackStartingYEnd-.TrackStartingY == $20*2, "Minecart Y table must contain 32 words"

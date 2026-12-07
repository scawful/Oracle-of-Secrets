; Overworld areas ($8A) that contain a Minish stump: a Tile16 with a $64
; quadrant. MinishHop_ProbePreCollision searches for a stump ahead of Link
; only where this table is nonzero, and only while a listed stump cell is in
; reach; elsewhere it costs up to nine tile reads per frame (area $33 beach
; with a Zora and its fireball lagged every other frame, 2026-12-05).
;
; A NEW OR MOVED STUMP MUST BE LISTED HERE, or walking into it from the side
; stops shrinking Link. Tests/test_minish_stump_areas.py fails when a $64
; Tile16 (z3ed overworld-find-tile) is not in MinishStumpCells under its
; parent area, or when its map_id/parent_area byte is zero.
; Built from z3ed overworld-find-tile on editable d7c9ffce (= 0530a29e for
; these tiles): Tile16 $78D (Light World), $142 (Eon Abyss), $E79/$E7B ($AD;
; the probe still skips $AD, Kydrog ship).
;
; Byte = 1 + offset of the area's list in MinishStumpCells. A child map of a
; large area points at its parent's list ($8A holds the parent).
; Each cell: db global_x, global_y (Tile16 units in the world grid, = pixel/16;
; the same for both worlds). A list ends with $FF (no stump uses column 255).

!s03 = MinishStumpCells_a03-MinishStumpCells+1
!s04 = MinishStumpCells_a04-MinishStumpCells+1
!s0A = MinishStumpCells_a0A-MinishStumpCells+1
!s0B = MinishStumpCells_a0B-MinishStumpCells+1
!s0E = MinishStumpCells_a0E-MinishStumpCells+1
!s15 = MinishStumpCells_a15-MinishStumpCells+1
!s16 = MinishStumpCells_a16-MinishStumpCells+1
!s17 = MinishStumpCells_a17-MinishStumpCells+1
!s18 = MinishStumpCells_a18-MinishStumpCells+1
!s22 = MinishStumpCells_a22-MinishStumpCells+1
!s23 = MinishStumpCells_a23-MinishStumpCells+1
!s25 = MinishStumpCells_a25-MinishStumpCells+1
!s28 = MinishStumpCells_a28-MinishStumpCells+1
!s29 = MinishStumpCells_a29-MinishStumpCells+1
!s33 = MinishStumpCells_a33-MinishStumpCells+1
!s50 = MinishStumpCells_a50-MinishStumpCells+1
!s51 = MinishStumpCells_a51-MinishStumpCells+1
!s52 = MinishStumpCells_a52-MinishStumpCells+1
!s58 = MinishStumpCells_a58-MinishStumpCells+1
!s5E = MinishStumpCells_a5E-MinishStumpCells+1
!s68 = MinishStumpCells_a68-MinishStumpCells+1
!s69 = MinishStumpCells_a69-MinishStumpCells+1
!s6A = MinishStumpCells_a6A-MinishStumpCells+1
!s6E = MinishStumpCells_a6E-MinishStumpCells+1
!s6F = MinishStumpCells_a6F-MinishStumpCells+1
!sAD = MinishStumpCells_aAD-MinishStumpCells+1
!sB3 = MinishStumpCells_aB3-MinishStumpCells+1

MinishStumpAreas:
  db $00, $00, $00, !s03, !s04, $00, $00, $00, $00, $00, !s0A, !s0B, !s0B, $00, !s0E, $00 ; $00-$0F
  db $00, $00, $00, $00, $00, !s15, !s16, !s17, !s18, !s18, $00, $00, $00, $00, $00, $00 ; $10-$1F
  db !s18, !s18, !s22, !s23, $00, !s25, $00, $00, !s28, !s29, $00, $00, !s23, $00, $00, $00 ; $20-$2F
  db $00, $00, $00, !s33, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00 ; $30-$3F
  db $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00 ; $40-$4F
  db !s50, !s51, !s52, $00, $00, $00, $00, $00, !s58, !s58, $00, $00, $00, $00, !s5E, !s5E ; $50-$5F
  db !s58, !s58, $00, $00, $00, $00, $00, $00, !s68, !s69, !s6A, $00, $00, $00, !s6E, !s6F ; $60-$6F
  db $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00 ; $70-$7F
  db $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00 ; $80-$8F
  db $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00 ; $90-$9F
  db $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, !sAD, $00, $00 ; $A0-$AF
  db $00, $00, $00, !sB3, !sB3, $00, $00, $00, $00, $00, $00, !sB3, !sB3, $00, $00, $00 ; $B0-$BF
  db $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00 ; $C0-$CF
  db $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00 ; $D0-$DF
  db $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00 ; $E0-$EF
  db $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00 ; $F0-$FF
assert pc() == MinishStumpAreas+256, "MinishStumpAreas must cover all 256 area IDs"

MinishStumpCells:
.a03: db 101, 12, 113, 21, $FF
.a04: db 132, 12, 140, 4, $FF
.a0A: db 92, 45, $FF
.a0B: db 137, 45, $FF                                   ; map $0C
.a0E: db 199, 55, $FF
.a15: db 183, 67, $FF
.a16: db 194, 75, 218, 86, $FF
.a17: db 239, 88, $FF
.a18: db 8, 125, 21, 100, 27, 126, 47, 111, 7, 140, 35, 146, 57, 140, $FF ; maps $18 $19 $20 $21
.a22: db 76, 150, $FF
.a23: db 129, 171, $FF                                  ; map $2C
.a25: db 182, 144, $FF
.a28: db 19, 164, 21, 169, $FF
.a29: db 39, 180, 43, 163, $FF
.a33: db 109, 214, 123, 196, $FF
.a50: db 6, 79, 25, 79, $FF
.a51: db 35, 77, 60, 90, $FF
.a52: db 73, 74, 74, 78, 86, 78, $FF
.a58: db 21, 111, 34, 126, 46, 119, 5, 140, 51, 152, $FF ; maps $58 $59 $60 $61
.a5E: db 236, 120, 241, 101, $FF                        ; map $5F
.a68: db 9, 181, $FF
.a69: db 55, 173, $FF
.a6A: db 80, 175, $FF
.a6E: db 200, 166, $FF
.a6F: db 240, 184, $FF
.aAD: db $FF                     ; $AD (171,180) and (180,180): never probed
.aB3: db 115, 231, $FF           ; $B3/$B4/$BB/$BC Crescent Island Minish stump (19,39)
MinishStumpCells_End:
assert MinishStumpCells_End-MinishStumpCells < 255, "MinishStumpCells offsets must fit the area byte"

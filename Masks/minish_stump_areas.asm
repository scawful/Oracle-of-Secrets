; Overworld areas ($8A) that contain a Minish stump: a Tile16 with a $64
; quadrant. MinishHop_ProbePreCollision searches for a stump ahead of Link
; only where this table holds $01; elsewhere it costs up to nine tile reads
; per frame.
;
; A NEW STUMP MAP MUST BE ADDED HERE (set its byte to $01), or walking into
; its stump from the side stops shrinking Link.
; Tests/test_minish_stump_areas.py fails when a map with a $64 Tile16 is
; missing. Built from z3ed overworld-find-tile on editable 0530a29e,
; using both map_id and parent_area:
;   Tile16 $78D (Light World): $03 $04 $0A $0B $0C $0E $15-$19 $20-$23 $25 $28 $29 $2C $33
;   Tile16 $142 (Eon Abyss):   $50-$52 $58 $59 $5E-$61 $68-$6A $6E $6F
;   Tile16 $E79/$E7B:          $AD (the probe still skips $AD, Kydrog ship)

MinishStumpAreas:
  db $00, $00, $00, $01, $01, $00, $00, $00, $00, $00, $01, $01, $01, $00, $01, $00 ; $00-$0F
  db $00, $00, $00, $00, $00, $01, $01, $01, $01, $01, $00, $00, $00, $00, $00, $00 ; $10-$1F
  db $01, $01, $01, $01, $00, $01, $00, $00, $01, $01, $00, $00, $01, $00, $00, $00 ; $20-$2F
  db $00, $00, $00, $01, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00 ; $30-$3F
  db $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00 ; $40-$4F
  db $01, $01, $01, $00, $00, $00, $00, $00, $01, $01, $00, $00, $00, $00, $01, $01 ; $50-$5F
  db $01, $01, $00, $00, $00, $00, $00, $00, $01, $01, $01, $00, $00, $00, $01, $01 ; $60-$6F
  db $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00 ; $70-$7F
  db $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00 ; $80-$8F
  db $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00 ; $90-$9F
  db $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $01, $00, $00 ; $A0-$AF
  db $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00 ; $B0-$BF
  db $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00 ; $C0-$CF
  db $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00 ; $D0-$DF
  db $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00 ; $E0-$EF
  db $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00 ; $F0-$FF
assert pc() == MinishStumpAreas+256, "MinishStumpAreas must cover all 256 area IDs"

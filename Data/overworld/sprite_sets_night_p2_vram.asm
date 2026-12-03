; SPR-07 Night Phase (p2) sprite roster + Map $2F p0 spr_pal parity (P1-2 / P1-3).
; Source: Data/overworld/sprite_sets_night_p2_vram.json (apply via hylian_guard.asm incsrc).
; org addresses are SNES LoROM (Asar), not unheadered PC offsets.

pushpc
if read2($2896EC) == $CF06
  ; Profile: yazeproj_rev5 (Map $1A p2 anchor $CF06)
  ; Map $1A p2 ($09:CF06 / PC $04CF06)
  assert read2($2896EC) == $CF06, "Map $1A p2 Bank $09 pointer drifted; regenerate sprite_sets_night_p2_vram.asm"
  assert read1($09CF15) == $FF, "Map $1A p2 list terminator drifted; regenerate sprite_sets_night_p2_vram.asm"
  org $09CF06
    db $12, $2F, $A9
    db $11, $06, $CD
    db $14, $11, $CC
    db $07, $16, $A9
    db $0E, $0A, $CC
    db $FF

  ; Map $1B p2 ($09:CF16 / PC $04CF16)
  assert read2($2896EE) == $CF16, "Map $1B p2 Bank $09 pointer drifted; regenerate sprite_sets_night_p2_vram.asm"
  assert read1($09CF1C) == $FF, "Map $1B p2 list terminator drifted; regenerate sprite_sets_night_p2_vram.asm"
  org $09CF16
    db $19, $1A, $CC
    db $12, $0F, $A9
    db $FF

  ; Map $1C p2 ($09:CF1D / PC $04CF1D)
  assert read2($2896F0) == $CF1D, "Map $1C p2 Bank $09 pointer drifted; regenerate sprite_sets_night_p2_vram.asm"
  assert read1($09CF2C) == $FF, "Map $1C p2 list terminator drifted; regenerate sprite_sets_night_p2_vram.asm"
  org $09CF1D
    db $13, $0F, $CC
    db $0F, $08, $A9
    db $1C, $19, $CD
    db $19, $16, $A9
    db $13, $16, $CC
    db $FF

  ; Map $32 p2 ($09:CFDD / PC $04CFDD)
  assert read2($28971C) == $CFDD, "Map $32 p2 Bank $09 pointer drifted; regenerate sprite_sets_night_p2_vram.asm"
  assert read1($09CFEF) == $FF, "Map $32 p2 list terminator drifted; regenerate sprite_sets_night_p2_vram.asm"
  org $09CFDD
    db $0D, $13, $41
    db $04, $10, $41
    db $19, $06, $55
    db $19, $1B, $55
    db $16, $12, $58
    db $04, $16, $CC
    db $FF

  ; Map $35 p2 ($09:D009 / PC $04D009)
  assert read2($289722) == $D009, "Map $35 p2 Bank $09 pointer drifted; regenerate sprite_sets_night_p2_vram.asm"
  assert read1($09D018) == $FF, "Map $35 p2 list terminator drifted; regenerate sprite_sets_night_p2_vram.asm"
  org $09D009
    db $05, $12, $BA
    db $0E, $0A, $41
    db $18, $15, $58
    db $0D, $13, $58
    db $0D, $04, $CD
    db $FF

  ; Map $2F p0 spr_pal parity ($01->$13) @ PC $007B70 / SNES $00FB70
  org $00FB70
    db $13
elseif read2($2896EC) == $CF0D
  ; Profile: yazeproj_rev5 + Sea Zora region sprites (+7 B shift) (Map $1A p2 anchor $CF0D)
  ; Map $1A p2 ($09:CF0D / PC $04CF0D)
  assert read2($2896EC) == $CF0D, "Map $1A p2 Bank $09 pointer drifted; regenerate sprite_sets_night_p2_vram.asm"
  assert read1($09CF1C) == $FF, "Map $1A p2 list terminator drifted; regenerate sprite_sets_night_p2_vram.asm"
  org $09CF0D
    db $12, $2F, $A9
    db $11, $06, $CD
    db $14, $11, $CC
    db $07, $16, $A9
    db $0E, $0A, $CC
    db $FF

  ; Map $1B p2 ($09:CF1D / PC $04CF1D)
  assert read2($2896EE) == $CF1D, "Map $1B p2 Bank $09 pointer drifted; regenerate sprite_sets_night_p2_vram.asm"
  assert read1($09CF23) == $FF, "Map $1B p2 list terminator drifted; regenerate sprite_sets_night_p2_vram.asm"
  org $09CF1D
    db $19, $1A, $CC
    db $12, $0F, $A9
    db $FF

  ; Map $1C p2 ($09:CF24 / PC $04CF24)
  assert read2($2896F0) == $CF24, "Map $1C p2 Bank $09 pointer drifted; regenerate sprite_sets_night_p2_vram.asm"
  assert read1($09CF33) == $FF, "Map $1C p2 list terminator drifted; regenerate sprite_sets_night_p2_vram.asm"
  org $09CF24
    db $13, $0F, $CC
    db $0F, $08, $A9
    db $1C, $19, $CD
    db $19, $16, $A9
    db $13, $16, $CC
    db $FF

  ; Syrup's two native Yaze removals share the $1A anchor with the Sea Zora
  ; layout. The $32 and $35 lists are three bytes later on the hut input.
  if read2($28971C) == $CFE4
    assert read2($289722) == $D010, "Map $35 p2 Sea Zora roster drifted"
  else
    assert read2($28971C) == $CFE7, "Map $32 p2 Syrup roster drifted"
    assert read2($289722) == $D013, "Map $35 p2 Syrup roster drifted"
  endif
  assert read1($090012+read2($28971C)) == $FF, "Map $32 p2 list terminator drifted"
  if read2($28971C) == $CFE4
    org $09CFE4
  else
    org $09CFE7
  endif
    db $0D, $13, $41
    db $04, $10, $41
    db $19, $06, $55
    db $19, $1B, $55
    db $16, $12, $58
    db $04, $16, $CC
    db $FF

  assert read1($09000F+read2($289722)) == $FF, "Map $35 p2 list terminator drifted"
  if read2($289722) == $D010
    org $09D010
  else
    org $09D013
  endif
    db $05, $12, $BA
    db $0E, $0A, $41
    db $18, $15, $58
    db $0D, $13, $58
    db $0D, $04, $CD
    db $FF

  ; Map $2F p0 spr_pal parity ($01->$13) @ PC $007B70 / SNES $00FB70
  org $00FB70
    db $13
elseif read2($2896EC) == $CF09
  ; Profile: yazeproj_rev5 + $50 P0 Owl (+3 B shift, Map $1A p2 anchor $CF09)
  ; Map $1A p2 ($09:CF09 / PC $04CF09)
  assert read2($2896EC) == $CF09, "Map $1A p2 Bank $09 pointer drifted; regenerate sprite_sets_night_p2_vram.asm"
  assert read1($09CF18) == $FF, "Map $1A p2 list terminator drifted; regenerate sprite_sets_night_p2_vram.asm"
  org $09CF09
    db $12, $2F, $A9
    db $11, $06, $CD
    db $14, $11, $CC
    db $07, $16, $A9
    db $0E, $0A, $CC
    db $FF

  ; Map $1B p2 ($09:CF19 / PC $04CF19)
  assert read2($2896EE) == $CF19, "Map $1B p2 Bank $09 pointer drifted; regenerate sprite_sets_night_p2_vram.asm"
  assert read1($09CF1F) == $FF, "Map $1B p2 list terminator drifted; regenerate sprite_sets_night_p2_vram.asm"
  org $09CF19
    db $19, $1A, $CC
    db $12, $0F, $A9
    db $FF

  ; Map $1C p2 ($09:CF20 / PC $04CF20)
  assert read2($2896F0) == $CF20, "Map $1C p2 Bank $09 pointer drifted; regenerate sprite_sets_night_p2_vram.asm"
  assert read1($09CF2F) == $FF, "Map $1C p2 list terminator drifted; regenerate sprite_sets_night_p2_vram.asm"
  org $09CF20
    db $13, $0F, $CC
    db $0F, $08, $A9
    db $1C, $19, $CD
    db $19, $16, $A9
    db $13, $16, $CC
    db $FF

  ; Map $32 p2 ($09:CFE0 / PC $04CFE0)
  assert read2($28971C) == $CFE0, "Map $32 p2 Bank $09 pointer drifted; regenerate sprite_sets_night_p2_vram.asm"
  assert read1($09CFF2) == $FF, "Map $32 p2 list terminator drifted; regenerate sprite_sets_night_p2_vram.asm"
  org $09CFE0
    db $0D, $13, $41
    db $04, $10, $41
    db $19, $06, $55
    db $19, $1B, $55
    db $16, $12, $58
    db $04, $16, $CC
    db $FF

  ; Map $35 p2 ($09:D00C / PC $04D00C)
  assert read2($289722) == $D00C, "Map $35 p2 Bank $09 pointer drifted; regenerate sprite_sets_night_p2_vram.asm"
  assert read1($09D01B) == $FF, "Map $35 p2 list terminator drifted; regenerate sprite_sets_night_p2_vram.asm"
  org $09D00C
    db $05, $12, $BA
    db $0E, $0A, $41
    db $18, $15, $58
    db $0D, $13, $58
    db $0D, $04, $CD
    db $FF

  ; Map $2F p0 spr_pal parity ($01->$13) @ PC $007B70 / SNES $00FB70
  org $00FB70
    db $13
elseif read2($2896EC) == $CFC0
  ; Profile: base_oos168 (Map $1A p2 anchor $CFC0)
  ; Map $1A p2 ($09:CFC0 / PC $04CFC0)
  assert read2($2896EC) == $CFC0, "Map $1A p2 Bank $09 pointer drifted; regenerate sprite_sets_night_p2_vram.asm"
  assert read1($09CFCF) == $FF, "Map $1A p2 list terminator drifted; regenerate sprite_sets_night_p2_vram.asm"
  org $09CFC0
    db $12, $2F, $A9
    db $0E, $0A, $CC
    db $11, $06, $CC
    db $14, $11, $CD
    db $08, $06, $EB
    db $FF

  ; Map $1B p2 ($09:CFD0 / PC $04CFD0)
  assert read2($2896EE) == $CFD0, "Map $1B p2 Bank $09 pointer drifted; regenerate sprite_sets_night_p2_vram.asm"
  assert read1($09CFD6) == $FF, "Map $1B p2 list terminator drifted; regenerate sprite_sets_night_p2_vram.asm"
  org $09CFD0
    db $19, $1A, $CC
    db $12, $0F, $A9
    db $FF

  ; Map $1C p2 ($09:CFD7 / PC $04CFD7)
  assert read2($2896F0) == $CFD7, "Map $1C p2 Bank $09 pointer drifted; regenerate sprite_sets_night_p2_vram.asm"
  assert read1($09CFE0) == $FF, "Map $1C p2 list terminator drifted; regenerate sprite_sets_night_p2_vram.asm"
  org $09CFD7
    db $13, $0F, $CC
    db $0F, $08, $CC
    db $1C, $19, $CC
    db $FF

  ; Map $32 p2 ($09:D08E / PC $04D08E)
  assert read2($28971C) == $D08E, "Map $32 p2 Bank $09 pointer drifted; regenerate sprite_sets_night_p2_vram.asm"
  assert read1($09D09D) == $FF, "Map $32 p2 list terminator drifted; regenerate sprite_sets_night_p2_vram.asm"
  org $09D08E
    db $0D, $13, $41
    db $04, $10, $41
    db $19, $06, $55
    db $19, $1B, $55
    db $16, $12, $58
    db $FF

  ; Map $35 p2 ($09:D0C0 / PC $04D0C0)
  assert read2($289722) == $D0C0, "Map $35 p2 Bank $09 pointer drifted; regenerate sprite_sets_night_p2_vram.asm"
  assert read1($09D0C9) == $FF, "Map $35 p2 list terminator drifted; regenerate sprite_sets_night_p2_vram.asm"
  org $09D0C0
    db $05, $12, $BA
    db $0E, $0A, $41
    db $18, $15, $CC
    db $FF

  ; Map $2F p0 spr_pal parity ($01->$13) @ PC $007B70 / SNES $00FB70
  org $00FB70
    db $13
elseif read2($2896EC) == $CF13
  ; Profile: yazeproj_rev5 + night Heart Pieces $0A/$18/$25/$42 (+13 B shift, Map $1A p2 anchor $CF13)
  ; Map $1A p2 ($09:CF13 / PC $04CF13)
  assert read2($2896EC) == $CF13, "Map $1A p2 Bank $09 pointer drifted; regenerate sprite_sets_night_p2_vram.asm"
  assert read1($09CF22) == $FF, "Map $1A p2 list terminator drifted; regenerate sprite_sets_night_p2_vram.asm"
  org $09CF13
    db $12, $2F, $A9
    db $11, $06, $CD
    db $14, $11, $CC
    db $07, $16, $A9
    db $0E, $0A, $CC
    db $FF

  ; Map $1B p2 ($09:CF23 / PC $04CF23)
  assert read2($2896EE) == $CF23, "Map $1B p2 Bank $09 pointer drifted; regenerate sprite_sets_night_p2_vram.asm"
  assert read1($09CF29) == $FF, "Map $1B p2 list terminator drifted; regenerate sprite_sets_night_p2_vram.asm"
  org $09CF23
    db $19, $1A, $CC
    db $12, $0F, $A9
    db $FF

  ; Map $1C p2 ($09:CF2A / PC $04CF2A)
  assert read2($2896F0) == $CF2A, "Map $1C p2 Bank $09 pointer drifted; regenerate sprite_sets_night_p2_vram.asm"
  assert read1($09CF39) == $FF, "Map $1C p2 list terminator drifted; regenerate sprite_sets_night_p2_vram.asm"
  org $09CF2A
    db $13, $0F, $CC
    db $0F, $08, $A9
    db $1C, $19, $CD
    db $19, $16, $A9
    db $13, $16, $CC
    db $FF

  ; Map $32 p2 ($09:CFED / PC $04CFED)
  assert read2($28971C) == $CFED, "Map $32 p2 Bank $09 pointer drifted; regenerate sprite_sets_night_p2_vram.asm"
  assert read1($09CFFF) == $FF, "Map $32 p2 list terminator drifted; regenerate sprite_sets_night_p2_vram.asm"
  org $09CFED
    db $0D, $13, $41
    db $04, $10, $41
    db $19, $06, $55
    db $19, $1B, $55
    db $16, $12, $58
    db $04, $16, $CC
    db $FF

  ; Map $35 p2 ($09:D019 / PC $04D019)
  assert read2($289722) == $D019, "Map $35 p2 Bank $09 pointer drifted; regenerate sprite_sets_night_p2_vram.asm"
  assert read1($09D028) == $FF, "Map $35 p2 list terminator drifted; regenerate sprite_sets_night_p2_vram.asm"
  org $09D019
    db $05, $12, $BA
    db $0E, $0A, $41
    db $18, $15, $58
    db $0D, $13, $58
    db $0D, $04, $CD
    db $FF

  ; Map $2F p0 spr_pal parity ($01->$13) @ PC $007B70 / SNES $00FB70
  org $00FB70
    db $13
else
  error "Unknown Map $1A p2 Bank $09 pointer; regenerate sprite_sets_night_p2_vram.asm"
endif
pullpc

; Generated for this isolated project build.
pushpc
  ; Map $1A p2 ($09:CF30 / PC $04CF30)
  assert read2($2896EC) == $CF30, "Map $1A p2 Bank $09 pointer drifted; regenerate sprite_sets_night_p2_vram.asm"
  assert read1($09CF3C) == $FF, "Map $1A p2 list terminator drifted; regenerate sprite_sets_night_p2_vram.asm"
  org $09CF30
    db $11, $06, $CD
    db $14, $11, $CC
    db $07, $16, $A9
    db $0E, $0A, $CC
    db $FF

  ; Map $1B p2 ($09:CF3D / PC $04CF3D)
  assert read2($2896EE) == $CF3D, "Map $1B p2 Bank $09 pointer drifted; regenerate sprite_sets_night_p2_vram.asm"
  assert read1($09CF43) == $FF, "Map $1B p2 list terminator drifted; regenerate sprite_sets_night_p2_vram.asm"
  org $09CF3D
    db $19, $1A, $CC
    db $12, $0F, $A9
    db $FF

  ; Map $1C p2 ($09:CF44 / PC $04CF44)
  assert read2($2896F0) == $CF44, "Map $1C p2 Bank $09 pointer drifted; regenerate sprite_sets_night_p2_vram.asm"
  assert read1($09CF53) == $FF, "Map $1C p2 list terminator drifted; regenerate sprite_sets_night_p2_vram.asm"
  org $09CF44
    db $13, $0F, $CC
    db $0F, $08, $A9
    db $1C, $19, $CD
    db $19, $16, $A9
    db $13, $16, $CC
    db $FF

  ; Map $32 p2 ($09:D00D / PC $04D00D)
  assert read2($28971C) == $D00D, "Map $32 p2 Bank $09 pointer drifted; regenerate sprite_sets_night_p2_vram.asm"
  assert read1($09D01F) == $FF, "Map $32 p2 list terminator drifted; regenerate sprite_sets_night_p2_vram.asm"
  org $09D00D
    db $0D, $13, $41
    db $04, $10, $41
    db $19, $06, $55
    db $19, $1B, $55
    db $16, $12, $58
    db $04, $16, $CC
    db $FF

  ; Map $35 p2 ($09:D039 / PC $04D039)
  assert read2($289722) == $D039, "Map $35 p2 Bank $09 pointer drifted; regenerate sprite_sets_night_p2_vram.asm"
  assert read1($09D048) == $FF, "Map $35 p2 list terminator drifted; regenerate sprite_sets_night_p2_vram.asm"
  org $09D039
    db $05, $12, $BA
    db $0E, $0A, $41
    db $18, $15, $58
    db $0D, $13, $58
    db $0D, $04, $CD
    db $FF

  ; Map $2F p0 spr_pal parity ($01->$13) @ PC $007B70 / SNES $00FB70
  org $00FB70
    db $13
pullpc

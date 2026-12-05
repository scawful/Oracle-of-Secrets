; Generated for this isolated project build.
pushpc
  ; Map $1A p2 ($09:CF34 / PC $04CF34)
  assert read2($2896EC) == $CF34, "Map $1A p2 Bank $09 pointer drifted; regenerate sprite_sets_night_p2_vram.asm"
  assert read1($09CF43) == $FF, "Map $1A p2 list terminator drifted; regenerate sprite_sets_night_p2_vram.asm"
  org $09CF34
    db $12, $2F, $A9
    db $11, $06, $CD
    db $14, $11, $CC
    db $07, $16, $A9
    db $0E, $0A, $CC
    db $FF

  ; Map $1B p2 ($09:CF44 / PC $04CF44)
  assert read2($2896EE) == $CF44, "Map $1B p2 Bank $09 pointer drifted; regenerate sprite_sets_night_p2_vram.asm"
  assert read1($09CF4A) == $FF, "Map $1B p2 list terminator drifted; regenerate sprite_sets_night_p2_vram.asm"
  org $09CF44
    db $19, $1A, $CC
    db $12, $0F, $A9
    db $FF

  ; Map $1C p2 ($09:CF4B / PC $04CF4B)
  assert read2($2896F0) == $CF4B, "Map $1C p2 Bank $09 pointer drifted; regenerate sprite_sets_night_p2_vram.asm"
  assert read1($09CF5A) == $FF, "Map $1C p2 list terminator drifted; regenerate sprite_sets_night_p2_vram.asm"
  org $09CF4B
    db $13, $0F, $CC
    db $0F, $08, $A9
    db $1C, $19, $CD
    db $19, $16, $A9
    db $13, $16, $CC
    db $FF

  ; Map $32 p2 ($09:D011 / PC $04D011)
  assert read2($28971C) == $D011, "Map $32 p2 Bank $09 pointer drifted; regenerate sprite_sets_night_p2_vram.asm"
  assert read1($09D023) == $FF, "Map $32 p2 list terminator drifted; regenerate sprite_sets_night_p2_vram.asm"
  org $09D011
    db $0D, $13, $41
    db $04, $10, $41
    db $19, $06, $55
    db $19, $1B, $55
    db $16, $12, $58
    db $04, $16, $CC
    db $FF

  ; Map $35 p2 ($09:D03D / PC $04D03D)
  assert read2($289722) == $D03D, "Map $35 p2 Bank $09 pointer drifted; regenerate sprite_sets_night_p2_vram.asm"
  assert read1($09D04C) == $FF, "Map $35 p2 list terminator drifted; regenerate sprite_sets_night_p2_vram.asm"
  org $09D03D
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

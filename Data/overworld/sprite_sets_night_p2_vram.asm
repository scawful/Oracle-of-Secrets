; Generated for this isolated project build.
pushpc
  ; Map $1A p2 ($09:CF31 / PC $04CF31)
  assert read2($2896EC) == $CF31, "Map $1A p2 Bank $09 pointer drifted; regenerate sprite_sets_night_p2_vram.asm"
  assert read1($09CF3D) == $FF, "Map $1A p2 list terminator drifted; regenerate sprite_sets_night_p2_vram.asm"
  org $09CF31
    db $11, $06, $CD
    db $14, $11, $CC
    db $07, $16, $A9
    db $0E, $0A, $CC
    db $FF

  ; Map $1B p2 ($09:CF3E / PC $04CF3E)
  assert read2($2896EE) == $CF3E, "Map $1B p2 Bank $09 pointer drifted; regenerate sprite_sets_night_p2_vram.asm"
  assert read1($09CF44) == $FF, "Map $1B p2 list terminator drifted; regenerate sprite_sets_night_p2_vram.asm"
  org $09CF3E
    db $19, $1A, $CC
    db $12, $0F, $A9
    db $FF

  ; Map $1C p2 ($09:CF45 / PC $04CF45)
  assert read2($2896F0) == $CF45, "Map $1C p2 Bank $09 pointer drifted; regenerate sprite_sets_night_p2_vram.asm"
  assert read1($09CF54) == $FF, "Map $1C p2 list terminator drifted; regenerate sprite_sets_night_p2_vram.asm"
  org $09CF45
    db $13, $0F, $CC
    db $0F, $08, $A9
    db $1C, $19, $CD
    db $19, $16, $A9
    db $13, $16, $CC
    db $FF

  ; Map $32 p2 ($09:D00B / PC $04D00B)
  assert read2($28971C) == $D00B, "Map $32 p2 Bank $09 pointer drifted; regenerate sprite_sets_night_p2_vram.asm"
  assert read1($09D01D) == $FF, "Map $32 p2 list terminator drifted; regenerate sprite_sets_night_p2_vram.asm"
  org $09D00B
    db $0D, $13, $41
    db $04, $10, $41
    db $19, $06, $55
    db $19, $1B, $55
    db $16, $12, $58
    db $04, $16, $CC
    db $FF

  ; Map $35 p2 ($09:D037 / PC $04D037)
  assert read2($289722) == $D037, "Map $35 p2 Bank $09 pointer drifted; regenerate sprite_sets_night_p2_vram.asm"
  assert read1($09D046) == $FF, "Map $35 p2 list terminator drifted; regenerate sprite_sets_night_p2_vram.asm"
  org $09D037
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

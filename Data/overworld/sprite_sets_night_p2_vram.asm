; Generated for this isolated project build.
pushpc
  ; Map $1A p2 ($09:CF31 / PC $04CF31)
  assert read2($2896EC) == $CF31, "Map $1A p2 Bank $09 pointer drifted; regenerate sprite_sets_night_p2_vram.asm"
  assert read1($09CF40) == $FF, "Map $1A p2 list terminator drifted; regenerate sprite_sets_night_p2_vram.asm"
  org $09CF31
    db $12, $2F, $A9
    db $11, $06, $CD
    db $14, $11, $CC
    db $07, $16, $A9
    db $0E, $0A, $CC
    db $FF

  ; Map $1B p2 ($09:CF41 / PC $04CF41)
  assert read2($2896EE) == $CF41, "Map $1B p2 Bank $09 pointer drifted; regenerate sprite_sets_night_p2_vram.asm"
  assert read1($09CF47) == $FF, "Map $1B p2 list terminator drifted; regenerate sprite_sets_night_p2_vram.asm"
  org $09CF41
    db $19, $1A, $CC
    db $12, $0F, $A9
    db $FF

  ; Map $1C p2 ($09:CF48 / PC $04CF48)
  assert read2($2896F0) == $CF48, "Map $1C p2 Bank $09 pointer drifted; regenerate sprite_sets_night_p2_vram.asm"
  assert read1($09CF57) == $FF, "Map $1C p2 list terminator drifted; regenerate sprite_sets_night_p2_vram.asm"
  org $09CF48
    db $13, $0F, $CC
    db $0F, $08, $A9
    db $1C, $19, $CD
    db $19, $16, $A9
    db $13, $16, $CC
    db $FF

  ; Map $32 p2 ($09:D00E / PC $04D00E)
  assert read2($28971C) == $D00E, "Map $32 p2 Bank $09 pointer drifted; regenerate sprite_sets_night_p2_vram.asm"
  assert read1($09D020) == $FF, "Map $32 p2 list terminator drifted; regenerate sprite_sets_night_p2_vram.asm"
  org $09D00E
    db $0D, $13, $41
    db $04, $10, $41
    db $19, $06, $55
    db $19, $1B, $55
    db $16, $12, $58
    db $04, $16, $CC
    db $FF

  ; Map $35 p2 ($09:D03A / PC $04D03A)
  assert read2($289722) == $D03A, "Map $35 p2 Bank $09 pointer drifted; regenerate sprite_sets_night_p2_vram.asm"
  assert read1($09D049) == $FF, "Map $35 p2 list terminator drifted; regenerate sprite_sets_night_p2_vram.asm"
  org $09D03A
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

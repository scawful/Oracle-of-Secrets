; SPR-07 Night Phase (p2) sprite roster + Map $2F p0 spr_pal parity (P1-2 / P1-3).
; Source: Data/overworld/sprite_sets_night_p2_vram.json (apply via hylian_guard.asm incsrc).
; org addresses are SNES LoROM (Asar), not unheadered PC offsets.

pushpc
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

pullpc

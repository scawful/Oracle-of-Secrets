; =============================================================================
; King Dodongo ($92, Room $00C8) Vanilla Hook Dispatcher & Table Overrides
;
; All Bank $70 full-body 4BPP rendering, VRAM streaming, and Room $00C8 boss AI
; reside in Sprites/Bosses/king_dodongo_4bpp.asm ($70B400..$70FFFF).
; Every hook below gates 100% on KingDodongo_IsRoomC8 ($1B != 0 && $A0/$A1 == $00C8),
; leaving vanilla Helmasaur King ($92) outside Room $00C8 completely intact.
; Zero bytes consumed in Bank $31/$32.
; =============================================================================

pushpc

; -----------------------------------------------------------------------------
; Sprite $92 Table Properties (Bank $0D)
; -----------------------------------------------------------------------------
; Allocate 22 OAM slots + 1 = 23 entries (92 B) in Region A cleanly via
; Sprite_TimersAndOAM so KingDodongo_Draw never collides with Region A neighbors.
assert read1($0DB080+$92) == $00 || read1($0DB080+$92) == $16, "Unexpected King Dodongo OAM slot byte"
org $0DB080+$92 ; @hook module=Sprites name=KingDodongo_OamSlots kind=data protected_size=1
  db $16

; HP reduced to $28 (40) for Oracle balance (3-4 swallowed bombs or mixed combos).
assert read1($0DB173+$92) == $28 || read1($0DB173+$92) == $60, "Unexpected King Dodongo health"
org $0DB173+$92 ; @hook module=Sprites kind=data
  db $28

; -----------------------------------------------------------------------------
; Bank $1E Hooks: Sprite $92 Prep & Main Dispatch (Room $00C8 isolated)
; -----------------------------------------------------------------------------
; Vanilla $1E:8000..$1E:8009: LDA #$30 : STA $0B2F : LDA #$80 : STA $0B2D
assert read4($1E8000) == $2F8D30A9 && read4($1E8004) == $8D80A90B && read2($1E8008) == $0B2D, "Unexpected $1E:8000 HelmasaurKing_Initialize prologue"
org $1E8000 ; @hook module=Sprites name=KingDodongo_PrepHook kind=jsl target=KingDodongo_PrepHook expected_m=8 expected_x=8 expected_exit_m=8 expected_exit_x=8 protected_size=10
  JSL KingDodongo_PrepHook|$800000
  BCC +
    RTL
  +
  NOP #3
assert pc() == $1E800A

; Vanilla $1E:8039..$1E:803D: LDA $0DB0,X : BPL HelmasaurKing_Main ($1E:8082)
assert read4($1E8039) == $100DB0BD && read1($1E803D) == $44, "Unexpected $1E:8039 Sprite_92_HelmasaurKing prologue"
org $1E8039 ; @hook module=Sprites name=KingDodongo_MainHook kind=jml target=KingDodongo_MainEntry expected_m=8 expected_x=8 expected_exit_m=8 expected_exit_x=8 protected_size=5
  JML KingDodongo_MainEntry|$800000
  RTS ; $1E:803D shared RTS exit for Room $00C8
assert pc() == $1E803E

; -----------------------------------------------------------------------------
; Bank $1D Hook: Sprite $70 Fireball OAM Char & SP-5 Palette in Room $00C8
; -----------------------------------------------------------------------------
; Vanilla $1D:EE18..$1D:EE28: PHX : LDA $0DC0,X : TAX : LDA $EDDE,X : PLX : INY : STA ($90),Y : LDA $05 : INY : STA ($90),Y
assert read4($1DEE18) == $0DC0BDDA && read4($1DEE1C) == $EDDEBDAA && read2($1DEE27) == $9091, "Unexpected $1D:EE18 Sprite_70 fireball OAM write"
org $1DEE18 ; @hook module=Sprites name=KingDodongo_FireballOamHook kind=jsl target=KingDodongo_FireballOamHook expected_m=8 expected_x=8 expected_exit_m=8 expected_exit_x=8 protected_size=17
  JSL KingDodongo_FireballOamHook|$800000
  NOP #13
assert pc() == $1DEE29

pullpc

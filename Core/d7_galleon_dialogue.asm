; =========================================================
; D7 Dread Galleon approach dialogue ($02F0)
;
; Hosted in Bank $31 (included from Sprites/all_sprites.asm free tail).
; Installed into $7F71C0 via MinishTutorialPointers, after MessageOverflow_InstallPointers.
; The Farore Meadow Blade mid-fight line ($02CA) was cut (scawful 2026-12-14).
; =========================================================

!D7Msg_FerryRefuse     = $02F0   ; Docks foreshadow: no ferry to the galleon

; Entry: M=16, X=16 (MinishTutorialPointers). Preserves A/X/Y/P/DBR.
D7Galleon_InstallMessagePointers:
{
  PHP : PHB : REP #$30 : PHA : PHX : PHY
  SEP #$20
  LDA.b #$7F : PHA : PLB
  REP #$20
  LDA.w #D7GalleonMsg_FerryRefuse_2F0
  STA.w $71C0+(!D7Msg_FerryRefuse*3)
  SEP #$20
  LDA.b #(D7GalleonMsg_FerryRefuse_2F0>>16)
  STA.w $71C2+(!D7Msg_FerryRefuse*3)
  REP #$30 : PLY : PLX : PLA : PLB : PLP
  RTL
}

; That ship out there?[2]No ferry goes near it.[3]Soar aboard instead.[E]
; [2]/[3] = $75/$76 = lines 2/3. A message starts on line 1; $74 ([1]) would redraw line 1.
; No [S:02][P:01][W:02] header: [W:02] is the borderless window (no box frame on the cart),
; and the ferryman's other lines ($0257-$025A) use the default framed box.
; Label ends in the ID: Tests/test_message_overflow.py matches hand-written owners by suffix.
D7GalleonMsg_FerryRefuse_2F0:
  db $13, $21, $1A, $2D, $59, $2C, $21, $22, $29, $59, $28, $2E, $2D, $59, $2D, $21
  db $1E, $2B, $1E, $3F, $75
  db $0D, $28, $59, $1F, $1E, $2B, $2B, $32, $59, $20, $28, $1E, $2C, $59, $27, $1E
  db $1A, $2B, $59, $22, $2D, $41, $76
  db $12, $28, $1A, $2B, $59, $1A, $1B, $28, $1A, $2B, $1D, $59, $22, $27, $2C, $2D
  db $1E, $1A, $1D, $41, $7F

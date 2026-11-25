; Eon Zora Elder. The underwater village actor is identified by its map and
; spawn position. Other placements keep their existing animation states.
;
; Dialogue / state dispatch:
;   - EON_JABU_QUEST: EonJabu_ElderTalk owns solicited talk; SprAction syncs
;     Idle / Surprised / WithRod from EonJabuQuest (was animation-only).
;   - No Jabu build: shrine-location guide via existing messages $01AB /
;     $01AC / $01BD / $01AF (Power / Wisdom / Courage / all 3). No new text.

if not(defined("Pendant_Wisdom"))
  !Pendant_Wisdom = $01
endif
if not(defined("Pendant_Power"))
  !Pendant_Power = $02
endif
if not(defined("Pendant_Courage"))
  !Pendant_Courage = $04
endif

Sprite_EonZoraElder_Main:
{
  JSR EonZoraElder_Dispatch
  LDA.w SprAction, X
  JSL JumpTableLocal

  dw EonZoraElder_Idle
  dw EonZoraElder_Surprised
  dw EonZoraElder_WithRod

  EonZoraElder_Idle:
    %PlayAnimation(0,1,10)
    RTS
  EonZoraElder_Surprised:
    %PlayAnimation(2,2,10)
    RTS
  EonZoraElder_WithRod:
    %PlayAnimation(3,3,10)
    RTS
}

; Carry set iff X is the underwater village Elder (OW $7D at $0B40,$0E80).
EonZoraElder_IsVillagePlacement:
{
  LDA.b $1B : BNE .no
  LDA.b $8A : CMP.b #$7D : BNE .no
  LDA.w SprSubtype, X : CMP.b #$02 : BCS .no
  LDA.w SprXH, X : CMP.b #$0B : BNE .no
  LDA.w SprX, X : AND.b #$F0 : CMP.b #$40 : BNE .no
  LDA.w SprYH, X : CMP.b #$0E : BNE .no
  LDA.w SprY, X : AND.b #$F0 : CMP.b #$80 : BNE .no
  SEC : RTS
  .no
  CLC : RTS
}

EonZoraElder_Dispatch:
{
  JSR EonZoraElder_IsVillagePlacement : BCC .done
  if defined("EON_JABU_QUEST")
    JSR EonZoraElder_SyncActionFromQuest
    JSL EonJabu_ElderTalk
  else
    STZ.w SprAction, X
    JSR EonZoraElder_ShrineGuide
  endif
  .done
  RTS
}

if defined("EON_JABU_QUEST")
; Map Jabu quest stage -> Idle($00) / Surprised($01) / WithRod($02).
EonZoraElder_SyncActionFromQuest:
{
  LDA.l EonJabuQuest
  CMP.b #!JabuErrand : BEQ .rod
  CMP.b #!JabuPearl : BEQ .rod
  CMP.b #!JabuMawOpen : BEQ .surprised
  CMP.b #!JabuHeard : BEQ .surprised
    LDA.b #$00 : STA.w SprAction, X
    RTS
  .rod
    LDA.b #$02 : STA.w SprAction, X
    RTS
  .surprised
    LDA.b #$01 : STA.w SprAction, X
    RTS
}
else
; Solicit shrine hints from missing pendants (no-Jabu builds only).
; Reuses shipped message IDs — dialogue rewrite remains gated.
EonZoraElder_ShrineGuide:
{
  LDA.l Pendants : AND.b #!Pendant_Power : BNE .have_power
    %ShowSolicitedMessage($01AB)
    RTS
  .have_power
  LDA.l Pendants : AND.b #!Pendant_Wisdom : BNE .have_wisdom
    %ShowSolicitedMessage($01AC)
    RTS
  .have_wisdom
  LDA.l Pendants : AND.b #!Pendant_Courage : BNE .have_courage
    %ShowSolicitedMessage($01BD)
    RTS
  .have_courage
  %ShowSolicitedMessage($01AF)
  RTS
}
endif

; 0-1: Idle
;   2: Surprised
;   3: With Rod

Sprite_EonZoraElder_Draw:
{
  JSL Sprite_PrepOamCoord : BCC .on_screen
    RTS
  .on_screen
  JSL Sprite_OAM_AllocateDeferToPlayer

  LDA.w SprFrame, X : TAY ;Animation Frame
  LDA .start_index, Y : STA $06

  PHX
  LDX .nbr_of_tiles, Y ;amount of tiles -1
  LDY.b #$00
  .nextTile

  PHX ; Save current Tile Index?
  TXA : CLC : ADC $06 ; Add Animation Index Offset

  PHA ; Keep the value with animation index offset?

  ASL A : TAX

  REP #$20

  LDA $00 : CLC : ADC .x_offsets, X : STA ($90), Y
  AND.w #$0100 : STA $0E
  INY
  LDA $02 : CLC : ADC .y_offsets, X : STA ($90), Y
  CLC : ADC #$0010 : CMP.w #$0100
  SEP #$20
  BCC .on_screen_y

  LDA.b #$F0 : STA ($90), Y ;Put the sprite out of the way
  STA $0E
  .on_screen_y

  PLX ; Pullback Animation Index Offset (without the *2 not 16bit anymore)
  INY
  LDA .chr, X : STA ($90), Y
  INY
  LDA .properties, X : STA ($90), Y

  PHY
  TYA : LSR #2 : TAY
  LDA .sizes, X : ORA $0F : STA ($92), Y ; store size in oam buffer
  PLY : INY
  PLX : DEX : BPL .nextTile

  PLX

  RTS


  .start_index
  db $00, $02, $04, $06
  .nbr_of_tiles
  db 1, 1, 1, 2
  .x_offsets
  dw 0, 8
  dw 0, 8
  dw 0, 8
  dw 0, 8, -4
  .y_offsets
  dw 0, 0
  dw 0, 0
  dw 0, 0
  dw 0, 0, 0
  .chr
  db $46, $47
  db $49, $4A
  db $66, $67
  db $69, $6A, $6C
  .properties
  db $39, $39
  db $39, $39
  db $39, $39
  db $39, $39, $39
  .sizes
  db $02, $02
  db $02, $02
  db $02, $02
  db $02, $02, $02
}

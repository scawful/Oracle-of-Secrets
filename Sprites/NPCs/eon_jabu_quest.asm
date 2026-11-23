; Jabu and the Sacred Pearl, private village quest. DB mirrors low WRAM.
; Actions advance on accepted interaction. Re-entry and repeat talks are safe.
incsrc "Data/graphics/npcs/eon_jabu_data.asm"

; $B8 on the outdoor roster has no subtype. Match the original Elder at
; $7D (20,8) and the talk point below Jabu's mouth at $7A (19,9).
; The grotto sparkle uses indoor $B8 subtype 6 in $11E, entrance $3D only.
; C=1 consumes the sprite frame. C=0 continues the normal Zora dispatcher.
EonJabu_Route:
{
  LDA.b $1B : BNE .indoors
  LDA.b $8A : CMP.b #$7D : BEQ .elder
  CMP.b #$7A : BEQ .maw_actor
  CLC : RTL
  .maw_actor
  LDA.w SprSubtype, X : BEQ .maw_position
  CLC : RTL
  .maw_position
  JSR EonJabu_IsMawPosition : BCC .ordinary
  JSL Sprite_CheckActive : BCC .handled
  JSR EonJabu_LoadColors
  JSR EonJabu_Maw
  BRA .handled
  .elder
  JSR EonJabu_IsElder : BCC .ordinary
  LDA.b #$01 : STA.w SprSubtype, X
  LDA.w SprNbrOAM, X : AND.b #$E0 : ORA.b #$02 : STA.w SprNbrOAM, X
  BRA .ordinary
  .indoors
  LDA.w SprSubtype, X : CMP.b #$06 : BNE .ordinary
  REP #$20
  LDA.b $A0 : CMP.w #$0117 : BEQ .check_117_ent
  CMP.w #$011E : SEP #$20 : BNE .ordinary
  LDA.w $010E : CMP.b #$3D : BNE .handled
  BRA .check_done
  .check_117_ent
  SEP #$20
  LDA.w $010E : CMP.b #$41 : BNE .handled
  .check_done
  JSL Sprite_CheckActive : BCC .handled
  LDA.l EonJabuQuest : CMP.b #!JabuErrand : BNE .handled
  JSL Sprite_SpawnSparkleGarnish
  %ShowSolicitedMessage($0239) : BCC .handled
    LDA.b #!JabuPearl : STA.l EonJabuQuest
  .handled
  SEC : RTL
  .ordinary
  CLC : RTL
}

EonJabu_IsMawPosition:
{
  LDA.w SprXH, X : CMP.b #$05 : BNE .no
  LDA.w SprX, X : AND.b #$F0 : CMP.b #$30 : BNE .no
  LDA.w SprYH, X : CMP.b #$0E : BNE .no
  LDA.w SprY, X : AND.b #$F0 : CMP.b #$90 : BNE .no
  SEC : RTS
  .no
  CLC : RTS
}

EonJabu_IsElder:
{
  LDA.w SprSubtype, X : CMP.b #$02 : BCS .no
  LDA.w SprXH, X : CMP.b #$0B : BNE .no
  LDA.w SprX, X : AND.b #$F0 : CMP.b #$40 : BNE .no
  LDA.w SprYH, X : CMP.b #$0E : BNE .no
  LDA.w SprY, X : AND.b #$F0 : CMP.b #$80 : BNE .no
  SEC : RTS
  .no
  CLC : RTS
}

EonJabu_ElderTalk:
{
  LDA.b $1B : BNE .done
  LDA.b $8A : CMP.b #$7D : BNE .done
  JSR EonJabu_IsElder : BCC .done
  JSR EonJabu_ClearNorthPassage
  JSL Sprite_PlayerCantPassThrough
  LDA.l EonJabuQuest
  CMP.b #!JabuHeard : BEQ .request
  CMP.b #!JabuErrand : BEQ .remind
  CMP.b #!JabuPearl : BEQ .return_pearl
  CMP.b #!JabuMawOpen : BEQ .open
  %ShowSolicitedMessage($0235)
  RTL
  .request
  %ShowSolicitedMessage($0236) : BCC .done
  LDA.b #!JabuErrand : STA.l EonJabuQuest
  LDA.b #$02 : STA.w SprAction, X
  RTL
  .remind
  %ShowSolicitedMessage($0236)
  RTL
  .return_pearl
  %ShowSolicitedMessage($0237)
  RTL
  .open
  %ShowSolicitedMessage($0238)
  .done
  RTL
}

EonJabu_Maw:
{
  LDA.l EonJabuQuest
  CMP.b #!JabuMawOpen : BEQ .enter
  CMP.b #!JabuPearl : BEQ .offer
  CMP.b #!JabuErrand : BEQ .waiting
  %ShowSolicitedMessage($0234) : BCC .done
  LDA.b #!JabuHeard : STA.l EonJabuQuest
  RTS
  .waiting
  %ShowSolicitedMessage($0234)
  RTS
  .offer
  %ShowSolicitedMessage($023A) : BCC .done
  LDA.b #!JabuMawOpen : STA.l EonJabuQuest
  RTS
  .enter
  JSR EonJabu_OpenMaw
  LDA.w SprMiscD, X : CMP.b #!JabuMawChanges : BCC .done
  LDA.b $10 : CMP.b #$09 : BNE .done
  LDA.b $11 : BNE .done
  LDA.b $F0 : AND.b #$08 : BEQ .done
  LDA.b $2F : BNE .done
  JSL Sprite_CheckDamageToPlayerSameLayer : BCC .done
  ; Same transition as Overworld/entrances.asm FindEntrance. Module 0F
  ; caches this overworld position for the south exit in room $130.
  LDA.b #!JabuEntrance : STA.w $010E : STZ.w $010F
  STZ.b $4D : STZ.b $46
  LDA.b #$0F : STA.b $10
  LDA.b #$06 : STA.w $010C
  STZ.b $11 : STZ.b $B0
  .done
  RTS
}

; Load the original seafloor over the sixteen reef cells after the Elder
; accepts the errand. At most one native Map16/VRAM packet per active frame.
; Entering the area again creates a fresh actor and restores the opening.
EonJabu_ClearNorthPassage:
{
  LDA.l EonJabuQuest : CMP.b #!JabuErrand : BCC .done
  CMP.b #!JabuMawOpen+1 : BCS .done
  LDA.w SprMiscD, X : CMP.b #16 : BCS .done
  INC.w SprMiscD, X
  PHX : REP #$30
  AND.w #$00FF : ASL : TAX
  LDA.l .offsets, X : TAY
  LDA.l .seafloor, X : TYX
  JSL Overworld_DrawMap16_Persist
  SEP #$30 : PLX
  LDA.b #$01 : STA.b $14
  .done
  RTS
  .offsets
  dw $0018,$001A,$001C,$001E,$0020,$0022,$0024,$0026
  dw $0098,$009A,$009C,$009E,$00A0,$00A2,$00A4,$00A6
  .seafloor
  dw $0E0C,$0E0C,$0E14,$0E14,$0E14,$0E14,$0E14,$0E14
  dw $0E14,$0E0C,$0E14,$0E14,$0E14,$0E14,$0E14,$0E14
}

; Remap the sanctuary BG loader. Sheets $66 and $33 on other maps and all
; sprite-sheet reads keep their original pointers. Entry M=8, X=16.
EonJabu_OrIndoorBg:
{
  LDA.l $7E001B : BEQ .outside
  JML AbyssGbc_RemapBg
  .outside
  LDA.l $7E008A : CMP.b #$7A : BNE .done
  CPX.w #$0033 : BEQ .sheet5
  CPX.w #$0066 : BNE .done
  LDA.b #EonJabu_Sheet : STA.b $C8
  LDA.b #EonJabu_Sheet>>8 : STA.b $C9
  LDA.b #EonJabu_Sheet>>16 : STA.b $CA
  RTL
  .sheet5
  LDA.b #EonJabu_Sheet5 : STA.b $C8
  LDA.b #EonJabu_Sheet5>>8 : STA.b $C9
  LDA.b #EonJabu_Sheet5>>16 : STA.b $CA
  .done
  RTL
}

EonJabu_LoadColors:
{
  LDA.w SprMiscE, X : BNE .done
  INC.w SprMiscE, X
  PHX : REP #$30 : LDX.w #!JabuLastColorOffset
  .copy
  PHX
  LDA.l EonJabu_Colors, X : PHA
  LDA.l EonJabu_ColorOffsets, X : TAX
  PLA : STA.l $7EC300, X : STA.l $7EC500, X
  PLX
  DEX #2 : BPL .copy
  SEP #$30 : PLX
  INC.b $15
  .done
  RTS
}

EonJabu_OpenMaw:
{
  LDA.w SprMiscD, X : CMP.b #!JabuMawChanges : BCS .done
  INC.w SprMiscD, X
  PHX : REP #$30
  AND.w #$00FF : ASL : TAX
  LDA.l EonJabu_MawOffsets, X : TAY
  LDA.l EonJabu_MawTiles, X : TYX
  JSL Overworld_DrawMap16_Persist
  SEP #$30 : PLX
  LDA.b #$01 : STA.b $14
  .done
  RTS
}

; Mark only the two added spawn points during preparation. Ordinary Eon
; residents can roam between Map16 cells, and other phase-one Zoras on
; these same maps must keep their original dialogue and ring behavior.
EonJabu_PrepareVillageActor:
{
  PHB : PHK : PLB
  LDA.b $1B : BNE .indoors
  LDA.w SprSubtype, X : BEQ +
    BRL .done
  +
  LDA.b $8A : CMP.b #$7D : BEQ .elder
  CMP.b #$7A : BEQ .maw
  LDA.w SprYH, X : CMP.b #$0C : BNE .done
  LDA.b $8A : CMP.b #$70 : BEQ .west
  CMP.b #$73 : BNE .done
  LDA.w SprXH, X : CMP.b #$07 : BNE .done
  LDA.w SprX, X : CMP.b #$70 : BNE .done
  LDA.w SprY, X : CMP.b #$F0 : BNE .done
  BRA .mark
  .west
  LDA.w SprXH, X : CMP.b #$01 : BNE .done
  LDA.w SprX, X : BNE .done
  LDA.w SprY, X : CMP.b #$D0 : BNE .done
  .mark
  LDA.b $8A : STA.w SprMiscC, X
  BRA .quest_actor
  .elder
  JSR EonJabu_IsElder : BRA .return
  .maw
  JSR EonJabu_IsMawPosition : BRA .return
  .indoors
  LDA.w SprSubtype, X : CMP.b #$06 : BNE .done
  REP #$20
  LDA.b $A0 : CMP.w #$0117 : BEQ .draw_117_ent
  CMP.w #$011E : SEP #$20 : BNE .done
  LDA.w $010E : CMP.b #$3D : BNE .done
  BRA .quest_actor
  .draw_117_ent
  SEP #$20
  LDA.w $010E : CMP.b #$41 : BNE .done
  .quest_actor
  SEC : BRA .return
  .done
  CLC
  .return
  PLB : RTL
}

EonJabu_ResidentTalk:
{
  LDA.w SprMiscC, X : CMP.b #$70 : BEQ .village
  CMP.b #$73 : BNE .ordinary
  .village
  LDA.l EonJabuQuest : CMP.b #!JabuMawOpen : BEQ .open
  CMP.b #!JabuPearl : BEQ .carry
  LDA.w SprMiscC, X : CMP.b #$73 : BEQ .courtyard
  %ShowSolicitedMessage($0234)
  SEC : RTL
  .courtyard
  %ShowSolicitedMessage($0235)
  SEC : RTL
  .carry
  %ShowSolicitedMessage($0237)
  SEC : RTL
  .open
  %ShowSolicitedMessage($0238)
  SEC : RTL
  .ordinary
  CLC : RTL
}

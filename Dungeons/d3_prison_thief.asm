; The approved cellmate uses the vanilla thief art, standing beside the recessed bench.
; Only this staged C4 actor speaks the hint; ordinary thieves keep their AI.
; Bank $73 does not mirror LowRAM, so Dispatch and Main bind DB=$00 explicitly.
if !ENABLE_D3_PRISON_SEQUENCE == 1 && !DISABLE_SPRITES == 0

!D3Prison_ThiefMarker = $D3
!D3Prison_ThiefMarker2 = $65
!D3Prison_ThiefX = $0B60 ; private room65 bench recess, tile44,28
!D3Prison_ThiefY = $0CE0

D3Prison_ThiefStage:
{
  PHP
  REP #$30
  PHA : PHX : PHY
  PHB
  SEP #$30
  LDA.b #$00 : PHA : PLB
  JSL D3Prison_ThiefStageEligible : BCS .stage
  JMP .done
  .stage
  LDX.b #$0F
  .duplicate
    LDA.w SprState, X : BEQ .next
    LDA.w SprType, X : CMP.b #$C4 : BNE .next
    LDA.w SprSubtype, X : CMP.b #!D3Prison_ThiefMarker : BNE .next
    LDA.w SprMiscA, X : CMP.b #!D3Prison_ThiefMarker2 : BNE .next
    JMP .done
    .next
    DEX : BPL .duplicate
  LDX.b #$0F
  .find_slot
    LDA.w SprState, X : BEQ .spawn
    DEX : BPL .find_slot
    JMP .done
  .spawn
  LDA.b #$C4 : STA.w SprType, X
  JSL $0DB818 ; SpritePrep_LoadProperties; do not run hostile thief Prep/AI
  LDA.b #$09 : STA.w SprState, X
  LDA.b #!D3Prison_ThiefMarker : STA.w SprSubtype, X
  LDA.b #!D3Prison_ThiefMarker2 : STA.w SprMiscA, X
  LDA.b #!D3Prison_ThiefX&$FF : STA.w SprX, X
  LDA.b #!D3Prison_ThiefX>>8 : STA.w SprXH, X
  LDA.b #!D3Prison_ThiefY&$FF : STA.w SprY, X
  LDA.b #!D3Prison_ThiefY>>8 : STA.w SprYH, X
  STZ.w SprFloor, X
  LDA.b #$40 : STA.w SprHitbox, X ; exclude from kill-all room tags
  LDA.b #$01 : STA.w SprBulletproof, X
  LDA.b #$FF : STA.w $0BC0, X     ; no room-list sprite-death bit
  STZ.w SprDrop, X
  LDA.b #$82 : STA.w $0E40, X    ; Harmless (bit 7) + 2 OAM slots
  STZ.w $0CD2, X                 ; zero contact damage / bump knockback
  LDA.w $0E60, X : ORA.b #$40 : STA.w $0E60, X ; ignore projectile/recoil interaction
  LDA.b #$80 : STA.w $0CAA, X    ; friendly NPC deflection flags (matches $76)
  LDA.b #$0F : STA.w $0F50, X    ; native friendly thief palette7/page1
  LDA.b #$02 : STA.w SprGfx, X   ; native standing body
  LDA.b #$02
  STA.w SprMiscE, X             ; face down toward the shared cell
  STA.w SprMiscC, X
  STZ.w SprXSpeed, X : STZ.w SprYSpeed, X
  .done
  PLB
  REP #$30
  PLY : PLX : PLA
  PLP
  RTL
}

D3Prison_ThiefStageEligible:
{
  PHP
  LDA.l $7E001B : CMP.b #$01 : BNE .no
  LDA.l $7E040C : CMP.b #$10 : BNE .no
  LDA.l $7E048F : BNE .no
  LDA.l $7E048E : CMP.b #$65 : BNE .no
  JSL D3Prison_ThiefEscapeEligible : BCC .no
  PLP : SEC : RTL
  .no
  PLP : CLC : RTL
}

D3Prison_ThiefEligible:
{
  PHP
  LDA.l $7E001B : CMP.b #$01 : BNE .no
  LDA.l $7E040C : CMP.b #$10 : BNE .no
  LDA.l $7E00A1 : BNE .no
  LDA.l $7E00A0 : CMP.b #$65 : BNE .no
  JSL D3Prison_ThiefEscapeEligible : BCC .no
  PLP : SEC : RTL
  .no
  PLP : CLC : RTL
}

D3Prison_ThiefEscapeEligible:
{
  PHP
  LDA.l Sword : BNE .no
  LDA.l CastleAmbushFlags : AND.b #!CastleAmbush_BladeReclaimed
  BNE .no
  JSL D3Prison_ShouldResumeCell : BCC .no
  PLP : SEC : RTL
  .no
  PLP : CLC : RTL
}

; Native C4 entry originally JSLs its draw. Bank1D's sprite dispatcher has
; an RTS return beneath us. Restore its state before either return path.
D3Prison_ThiefDispatch:
{
  PHP : PHX : PHY : PHB
  LDA.b #$00 : PHA : PLB
  LDA.w SprSubtype, X : CMP.b #!D3Prison_ThiefMarker : BNE .native
  LDA.w SprMiscA, X : CMP.b #!D3Prison_ThiefMarker2 : BNE .native
  JSL D3Prison_ThiefMain
  PLB : PLY : PLX : PLP
  JML $1DC8CB ; native RTS, returns to SpriteModule_Active_Bank1D
  .native
  PLB : PLY : PLX : PLP
  JSL $1DCC9E ; original SpriteDraw_Thief
  JML $1DC8DC
}

D3Prison_ThiefMain:
{
  PHB : LDA.b #$00 : PHA : PLB
  JSL D3Prison_ThiefEligible : BCS .active
  STZ.w SprState, X
  BRA .done
  .active
  JSL $06F864 ; native player-deferred OAM allocator
  JSL $1DCC9E ; SpriteDraw_Thief: two pieces, native clipping and shadow
  JSL Sprite_CheckActive : BCC .done
  JSL $1EF4F3 ; Sprite_PlayerCantPassThrough / Sprite_BehaveAsBarrier (zero recoil w/ $0E40 bit 7)
  JSL D3Prison_ThiefCanTalk : BCC .done
  STZ.b $5D   ; clear unarmed grab/pull stance set by Link_Main on [A]
  LDA.b $F6 : AND.b #$7F : STA.b $F6
  LDY.b #!Msg_CellmateHint1>>8
  LDA.b #!Msg_CellmateHint1&$FF
  JSL Sprite_ShowMessageUnconditional
  .done
  PLB
  RTL
}

D3Prison_ThiefCanTalk:
{
  PHP : PHB
  SEP #$30
  PHX
  LDA.b #$00 : PHA : PLB
  JSL D3Prison_ThiefEligible : BCC .early_no
  LDA.b $10 : CMP.b #$07 : BNE .early_no
  LDA.b $11 : BNE .early_no
  LDA.w $02E4 : ORA.w $0FFC : ORA.w $0FC1 : BNE .early_no
  LDA.b $F6 : AND.b #$80 : BEQ .early_no
  LDA.b $EE : BNE .early_no
  LDA.b $5D : BEQ .action_ok
  CMP.b #$11 : BNE .early_no ; Link_Main sets $5D=$11 (grab) when pressing A unarmed
  .action_ok
  JSL $07F4D0 : BCS .early_no ; native CheckIfLinkIsBusy, preserves X
  LDA.b $2F
  BIT.b #$01 : BNE .early_no
  CMP.b #$08 : BCS .early_no
  ASL #2 : TAX
  REP #$20
  LDA.b $22
  CMP.l .dir_boxes+0, X : BCC .no
  CMP.l .dir_boxes+2, X : BCS .no
  LDA.b $20
  CMP.l .dir_boxes+4, X : BCC .no
  CMP.l .dir_boxes+6, X : BCS .no
  SEP #$20
  PLX : PLB : PLP : SEC : RTL
  .no
  SEP #$20
  .early_no
  PLX : PLB : PLP : CLC : RTL

  ; Per-facing talk bounds [x_min, x_max+1, y_min, y_max+1] around ($0B60, $0CE0).
  ; Accepts human, Minish ($02B2=$05), and masked forms from all 4 approaches.
  .dir_boxes
  dw $0B4E, $0B73, $0CE4, $0D05 ; Up    ($00): Link south of thief
  dw $0B4E, $0B73, $0CC0, $0CE1 ; Down  ($02): Link north of thief
  dw $0B64, $0B85, $0CCC, $0CF7 ; Left  ($04): Link east of thief
  dw $0B3C, $0B5D, $0CCC, $0CF7 ; Right ($06): Link west of thief
}

pushpc
org $1DC8D8 ; @hook module=Dungeons name=D3Prison_ThiefDispatch kind=jml target=D3Prison_ThiefDispatch expected_m=8 expected_x=8
  JML D3Prison_ThiefDispatch
assert pc() == $1DC8DC
pullpc
endif

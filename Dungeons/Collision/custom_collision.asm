;Custom dungeon collision code
;mostly written by kan
;put together by Jared_Brian_
;meant to be used with the ZScream collision editor
;12-18-2021

; Format:
; dw <offset> : db width, height
; dw <tile data>, ...
;
; if <offset> == $F0F0, start doing single tiles
; format:
; dw <offset> : db <data>
;
; if <offset> == $FFFF, stop

RoomPointer = $258090
!OOSR2_CUSTOM_COL_BASE = $0140
!OOSR2_CUSTOM_COL_END  = $0150
!WATER_FILL_MARKER_TILE = $F5

org $01B95B ; @hook module=Dungeons name=CustomRoomCollision kind=jsl target=CustomRoomCollision expected_m=16 expected_x=16 expected_exit_m=16 expected_exit_x=16
  JSL CustomRoomCollision
  NOP #6

; Runtime routine lives in reserved high bank-$2C patch space.
; Keep it below JumpTableLocal_Guard at $2C:FF00.
org $2CFE00
CustomRoomCollision_easyout:
{
  RTL
}

CustomRoomCollision:
{
  LDA $B4 : CMP.w #$2000 : BNE .notEndOfTable
    INC $0200
  .notEndOfTable

  ; This hook runs during room load. Preserve P (including M/X width)
  ; so we don't leak 16-bit width back into vanilla transition code.
  PHP
  ; Do not assume Direct Page is $0000. This routine uses DP mirrors ($A0) and
  ; DP scratch ($00-$0F); preserve D and set D=$0000 while we run.
  PHD
  REP #$20
  LDA.w #$0000
  TCD

  REP #$30
  LDA.b $A0 : CMP.w #!OOSR2_CUSTOM_COL_END : BCS .plp_rtl
  CMP.w #!OOSR2_CUSTOM_COL_BASE : BCS .oosr2_ptr
  ASL : ADC.b $A0 : TAX
  LDA.l RoomPointer, X : BEQ .no_custom_col

  STA.b $08

  LDA.l RoomPointer+1, X : STA.b $09
  BRA .apply_col

  .oosr2_ptr
  SEC : SBC.w #!OOSR2_CUSTOM_COL_BASE
  STA.b $00
  ASL : CLC : ADC.b $00 : TAX
  LDA.l OOSR2_CustomCollisionPtrs, X : BEQ .no_custom_col
  STA.b $08
  LDA.l OOSR2_CustomCollisionPtrs+1, X : STA.b $09

  .apply_col
  PHB

  PEA.w $7F7F
  PLB
  PLB

  LDY.w #$0000

  .read_next
  LDA.b [$08],Y
  INY
  INY
  CMP.w #$F0F0
  BCC .new_rectangle

  .single_tiles
  CMP.w #$F0F0
  BEQ .single_tiles_load_next
  CMP.w #$FFFF
  BEQ .done

  TAX

  SEP #$20
  LDA.b [$08],Y
  CMP.b #!WATER_FILL_MARKER_TILE : BEQ .skip_single_store
  STA.w $2000,X
.skip_single_store
  REP #$20
  INY
  .single_tiles_load_next
  LDA.b [$08],Y
  INY
  INY
  BRA .single_tiles

  .done
  ; Water gate persistence restore (room-entry collision reapply).
  ;
  ; This runs at the end of the collision map streaming pass (when $B4 reaches
  ; $2000). Doing it here avoids the old global torch-loop hook at $0188DF,
  ; which was implicated in deterministic dungeon transition corruption.
  PLB

  .no_custom_col
  LDA $B4 : CMP.w #$2000 : BNE .plp_rtl
    JSL WaterGate_CheckRoomEntry
if !DISABLE_MASKS == 0
    JSL D6HotFloor_OnRoomLoad
endif

  .plp_rtl
  LDA.b $B4 : CMP.w #$2000 : BNE +
    JSL LooseRubble_CaptureAttrs
  +
  PLD
  PLP
  RTL

  .new_rectangle
  STA.b $02 ; beginning of row

  LDA.b [$08],Y ; number of rows and columns
  STA.b $06

  INY
  INY

  .next_row
  REP #$21
  LDA.b $02
  TAX
  ADC.w #64
  STA.b $02

  SEP #$20
  LDA.b $06 : STA $0C; save number of columns

  .next_column
  LDA.b [$08],Y
  CMP.b #!WATER_FILL_MARKER_TILE : BEQ .skip_rect_store
  STA.w $2000,X
.skip_rect_store
  INY
  INX
  DEC.b $0C
  BNE .next_column

  DEC.b $07
  BNE .next_row

  REP #$21
  JMP .read_next
}
assert pc() <= $2CFF00 ; do not overlap JumpTableLocal_Guard

; 16-entry (48 B) 24-bit pointer table for OOSR v2 rooms ($0140..$014F).
; Initialized to $000000 (no custom collision until authored per room).
; Lives in Bank $62 low half tail ($62BFC0..$62BFEF), strictly above
; Masks/all_masks.asm ($628000..$62BFC0) and below ship_c3_somaria_chest ($62C000).
pushpc
org $62BFC0 ; @manifest-org-bank=$62
OOSR2_CustomCollisionPtrs:
  dl $000000 ; Room $0140
  dl $000000 ; Room $0141
  dl $000000 ; Room $0142
  dl $000000 ; Room $0143
  dl $000000 ; Room $0144
  dl $000000 ; Room $0145
  dl $000000 ; Room $0146
  dl $000000 ; Room $0147
  dl $000000 ; Room $0148
  dl $000000 ; Room $0149
  dl $000000 ; Room $014A
  dl $000000 ; Room $014B (Yesterwind Mill shell)
  dl $000000 ; Room $014C (Girl Maku Moon Pearl room; 0xF7 PatternGrid stamps $64/$65/$27/$01)
  dl $000000 ; Room $014D (Forest of Dreams Minish house; 0xF7 PatternGrid stamps $64/$65/$27/$01)
  dl $000000 ; Room $014E
  dl $000000 ; Room $014F
assert pc() == $62BFF0
pullpc

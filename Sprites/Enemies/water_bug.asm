; ==============================================================================
; Sprites/Enemies/water_bug.asm — Fast Bank $6A WaterBug ($81 Hover)
; ==============================================================================
; Replaces vanilla Sprite_81_Hover ($1ECC02) cleanly using Bank $6A ($6AC000+)
; so crowded dungeon water rooms (e.g. Rm $007A w/ 7 instances) avoid:
;   - Bank $1E <-> Bank $06 JSL/JSR trampolines (SpriteDraw_SingleLarge_long,
;     Sprite_CheckTileCollision_Bank1E, CheckDamageToAndFromLink_Bank1E, etc.)
;   - Unconditional dual-layer Sprite_CheckTileCollision when stationary (Idle)
;   - Non-recoiling Sprite_CheckIfRecoiling_Bank1E trampoline overhead
;   - Indirect OAM pointer churn during SpriteDraw_SingleLarge
;
; Memory & Bank contract:
;   - Lives strictly in Bank $6A ($6AC000..$6AFFFF). Zero bytes in Banks $2B/$30-$32.
;   - Establishes DBR = $00 via PHB : PEA $0000 : PLB : PLB so $0000-$1FFF
;     maps directly to Low WRAM (never PHK : PLB in Bank $40-$7D/$E0-$FF!).
;   - Preserves vanilla $81 property bytes ($0DB080+$81..$0DB725+$81) and Prep.
;   - Bit-exact OAM, physics, collision, recoil, and RNG parity vs $1ECC02.
; ==============================================================================

!SPR_WATER_BUG = $81

pushpc

; Route vanilla $81 main pointer through NewMainSprFunction -> NewSprRoutinesLong.
org $069283+(!SPR_WATER_BUG*2)
  dw NewMainSprFunction

org NewSprRoutinesLong+(!SPR_WATER_BUG*3) : assert ((NewSprRoutinesLong+(!SPR_WATER_BUG*3))>>16) == $30, "WaterBug main pointer left bank $30" ; @manifest-org-bank=$30
  dl Sprite_WaterBug_Long

org $6AC000
WaterBug_CodeStart:

Sprite_WaterBug_Long:
{
  PHB : PEA $0000 : PLB : PLB

  ; Keep priority 3 bits set in SprFlash ($0B89, X), matching $1ECC02.
  LDA.w $0B89, X : ORA.b #$30 : STA.w $0B89, X

  ; Inline single 16x16 OAM emit (replaces JSL SpriteDraw_SingleLarge_long).
  JSL Sprite_PrepOamCoord : BCS .after_draw
    ; Compute high-table byte ($02 normal, $03 if X8 bit set) and lookup tile CHR.
    LDA.b $01 : CMP.b #$01 : LDA.b #$01 : ROL A : STA.b $06
    LDA.w $0DC0, X
    CMP.b #$03 : BCC .gfx_ok
      LDA.b #$00
    .gfx_ok
    PHX
    TAX
    LDA.l WaterBug_Tiles, X : STA.b $04 ; ($05:$04) = (prop << 8) | chr ($05 set by PrepOamCoord)
    PLX

    REP #$30
    LDA.b $02 : CLC : ADC.w #$0010 : CMP.w #$0100 : BCS .y_offscreen
      LDY.b $92
      SEP #$20
      LDA.b $06 : STA.w $0000, Y
      LDA.b $02 : XBA : LDA.b $00
      REP #$20
      LDY.b $90
      STA.w $0000, Y                    ; OAM X, Y
      LDA.b $04
      STA.w $0002, Y                    ; OAM CHR, PROP ($05)
      BRA .draw_done

    .y_offscreen
      SEP #$20
      LDY.b $92
      LDA.b $06 : STA.w $0000, Y
      LDY.b $90
      LDA.b $00 : STA.w $0000, Y
      LDA.b #$F0 : STA.w $0001, Y

    .draw_done
    SEP #$30
  .after_draw

  ; Inline active check (exact match to Sprite_CheckIfActive_Bank1E $1EFE78).
  LDA.w SprState, X : CMP.b #$09 : BNE .inactive
  LDA.w $0FC1 : BNE .inactive
  LDA.b $11 : BNE .inactive
  LDA.w SprDefl, X : BMI .active
  LDA.w $0F00, X : BEQ .active
  .inactive
    PLB
    RTL

  .active
  ; Skip recoil subroutine entirely on the 99% non-recoiling frames.
  LDA.w $0EA0, X : BEQ .not_recoiling
    STZ.w $0D80, X
    JSR WaterBug_HandleRecoil
    BCS .inactive
  .not_recoiling

  JSL Sprite_CheckDamageFromPlayer
  JSL Sprite_CheckDamageToPlayer

  ; Stationary WaterBugs (Idle with zero speed and no active collision flag)
  ; skip dual-layer BG1/BG2 tile collision checks and XY velocity integration.
  LDA.w SprXSpeed, X : ORA.w SprYSpeed, X : ORA.w $0E70, X : BEQ .skip_move_col
    LDA.w $0E70, X : BNE .tile_collision
      JSR WaterBug_MoveXY
    .tile_collision
    JSL Sprite_CheckTileCollision_long
  .skip_move_col

  INC.w $0E80, X
  LDA.w $0E80, X : LSR #3 : AND.b #$02 : STA.w $0DC0, X

  LDA.w $0D80, X : BEQ WaterBug_Idle
  JMP WaterBug_Move
}

WaterBug_Idle:
{
  LDA.w $0DF0, X : BNE .exit
    INC.w $0D80, X

    ; Inline Sprite_IsRightOfLink ($06EAD1) + Sprite_IsBelowLink ($06EAE8)
    ; with DBR=$00 and 16-bit coordinate math.
    STZ.b $0C
    LDA.w $0D30, X : XBA : LDA.w $0D10, X
    REP #$20
    STA.b $0A
    LDA.b $22 : SEC : SBC.b $0A
    BPL .not_right
      INC.b $0C
    .not_right
    SEP #$20
    STA.b $0F

    LDA.w $0D20, X : XBA : LDA.w $0D00, X
    REP #$20
    STA.b $0A
    LDA.w $0F70, X : AND.w #$00FF
    CLC : ADC.w #$0008 : CLC : ADC.b $20
    SEC : SBC.b $0A
    BPL .not_below
      SEP #$20
      LDA.b $0C : ORA.b #$02 : STA.b $0C
      BRA .dir_done
    .not_below
    SEP #$20
    .dir_done
    STA.b $0E

    LDA.b $0C : STA.w $0DE0, X
    AND.b #$01 : EOR.b #$01 : ASL #6 : STA.b $04
    LDA.w $0F50, X : AND.b #$BF : ORA.b $04 : STA.w $0F50, X

    JSL GetRandomInt : AND.b #$0F : CLC : ADC.b #$0C : STA.w $0DF0, X

    STZ.w $0D50, X
    STZ.w $0D40, X
  .exit
  PLB
  RTL
}

WaterBug_Move:
{
  LDA.w $0DF0, X : BEQ .decelerate
    PHX
    LDA.w $0DE0, X : TAX
    LDA.l WaterBug_AccelX, X : STA.b $04
    LDA.l WaterBug_AccelY, X : STA.b $05
    PLX
    LDA.w $0D50, X : CLC : ADC.b $04 : STA.w $0D50, X
    LDA.w $0D40, X : CLC : ADC.b $05 : STA.w $0D40, X
    LDA.w $0E80, X : LSR #3 : AND.b #$01 : STA.w $0DC0, X
    PLB
    RTL

  .decelerate
  PHX
  LDA.w $0DE0, X : TAX
  LDA.l WaterBug_DecelX, X : STA.b $04
  LDA.l WaterBug_DecelY, X : STA.b $05
  PLX
  LDA.w $0D50, X : CLC : ADC.b $04 : STA.w $0D50, X
  LDA.w $0D40, X : CLC : ADC.b $05 : STA.w $0D40, X
  BNE .exit
    STZ.w $0D80, X
    LDA.b #$40 : STA.w $0DF0, X
  .exit
  PLB
  RTL
}

; Direct X/Y velocity integrator (exact match to Sprite_Move_XY_Bank1E $1EFF21).
WaterBug_MoveXY:
{
  LDA.w SprXSpeed, X : BEQ .check_y
    ASL #4 : CLC : ADC.w SprXRound, X : STA.w SprXRound, X
    LDY.b #$00
    LDA.w SprXSpeed, X
    PHP : LSR #4 : PLP : BPL .pos_x
      ORA.b #$F0
      DEY
    .pos_x
    ADC.w SprX, X : STA.w SprX, X
    TYA : ADC.w SprXH, X : STA.w SprXH, X
  .check_y
  LDA.w SprYSpeed, X : BEQ .done
    ASL #4 : CLC : ADC.w SprYRound, X : STA.w SprYRound, X
    LDY.b #$00
    LDA.w SprYSpeed, X
    PHP : LSR #4 : PLP : BPL .pos_y
      ORA.b #$F0
      DEY
    .pos_y
    ADC.w SprY, X : STA.w SprY, X
    TYA : ADC.w SprYH, X : STA.w SprYH, X
  .done
  RTS
}

; Exact match to Sprite_CheckIfRecoiling_Bank1E ($1EFE9B) for non-7A sprites.
; Out: Carry set = still recoiling (caller returns early), Carry clear = done.
WaterBug_HandleRecoil:
{
  AND.b #$7F : BEQ .recoil_over
    LDA.w $0D40, X : PHA
    LDA.w $0D50, X : PHA

    DEC.w $0EA0, X : BNE .still_recoiling
      LDA.w $0F40, X : CLC : ADC.b #$20 : CMP.b #$40 : BCS .no_adjust
      LDA.w $0F30, X : CLC : ADC.b #$20 : CMP.b #$40 : BCC .still_recoiling
      .no_adjust
      LDA.b #$90 : STA.w $0EA0, X

    .still_recoiling
    LDA.w $0EA0, X : BMI .no_movement
      LSR #2
      PHX : TAX
      LDA.l WaterBug_RecoilMasks, X
      PLX
      AND.b $1A : BNE .no_movement
        LDA.w $0F30, X : STA.w $0D40, X
        LDA.w $0F40, X : STA.w $0D50, X
        LDA.w $0CD2, X : BMI .handle_movement
          JSL Sprite_CheckTileCollision_long
          AND.b #$0F : BEQ .handle_movement
          CMP.b #$04 : BCS .stop_vertical
            STZ.w $0F40, X
            STZ.w $0D50, X
            BRA .no_movement
          .stop_vertical
            STZ.w $0F30, X
            STZ.w $0D40, X
            BRA .no_movement
        .handle_movement
        JSR WaterBug_MoveXY

    .no_movement
    PLA : STA.w $0D50, X
    PLA : STA.w $0D40, X
    SEC
    RTS

  .recoil_over
  STZ.w $0EA0, X
  CLC
  RTS
}

WaterBug_Tiles:
  db $84, $82, $80

WaterBug_AccelX:
  db  1, -1,  1, -1
WaterBug_AccelY:
  db  1,  1, -1, -1
WaterBug_DecelX:
  db -1,  1, -1,  1
WaterBug_DecelY:
  db -1, -1,  1,  1

WaterBug_RecoilMasks:
  db $03, $01, $00, $00, $0C, $03

WaterBug_CodeEnd:
assert pc() <= $6B0000, "Bank $6A WaterBug exceeded $6AC000-$6AFFFF"
pullpc

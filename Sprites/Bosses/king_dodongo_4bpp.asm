; =============================================================================
; King Dodongo ($92, Room $00C8) 4BPP Double-Buffered Graphics, OAM & Boss AI
;
; ROM Partition: Bank $70 ($70B400..$70FFFF, after AbyssGbcEnm_Bank70End $70B333)
; Hardware Rule: Bank $70 does NOT mirror LowRAM ($0000-$1FFF) or IO ($21xx/$42xx/$43xx).
;   - DMA/Palette helpers push DBR=$70 and strictly use `.l` for RAM/IO.
;   - AI & Draw keep caller's LowRAM-mirrored DBR ($00/$1E/$30) and use `.l`
;     for Bank $70 tables and $7F WRAM.
;
; Strictly isolated to Room $00C8 ($1B != 0 && $A0 == #$C8 && $A1 == #$00).
; Non-C8 Sprite $92 and Eon Abyss GBC King Dodongo ($BE sub $01) are untouched.
; =============================================================================

!KING_DODONGO_NMI_UPLOAD = 1

if not(defined("KING_DODONGO_WRAM_DEFINED"))
  !KING_DODONGO_WRAM_DEFINED = 1
  KingDodongo_VramState  = $7F5AF0 ; 1B: 0=idle, $80..$8F=NMI stage, $01=live
  KingDodongo_LastRoomLo = $7F5AF1 ; 1B: cached $A0
  KingDodongo_LastRoomHi = $7F5AF2 ; 1B: cached $A1
  KingDodongo_PalApplied = $7F5AF3 ; 1B: 0=default/restored, 1=Volcanic SP-5 active
  KingDodongo_DmaCtrl    = $7F5AF4 ; 1B: bit6=target buf, bit5=sync pending, bits0..3=blk ID
endif

!KD_Act_Walk     = $00
!KD_Act_Roar     = $01
!KD_Act_Swallow  = $02
!KD_Act_Stunned  = $03
!KD_Act_CurlTuck = $04
!KD_Act_Roll     = $05

!KD_Dir_Down  = $00
!KD_Dir_Up    = $01
!KD_Dir_Left  = $02
!KD_Dir_Right = $03

; Clockwise patrol, in pixels from the large room origin. The four lanes
; clear the lava lip and leave room for Link to overtake on either side.
!KD_RingNear = $0070
!KD_RingFar  = $0190
!KD_RingDir  = SprSubtype

!KD_Blk_Fireballs  = $00
!KD_Blk_DownClosed = $01
!KD_Blk_DownJaw    = $02
!KD_Blk_BackUp     = $03
!KD_Blk_Side0      = $04
!KD_Blk_Side1      = $05
!KD_Blk_SideJaw    = $06
!KD_Blk_Curl       = $07
!KD_Blk_RollDown   = $08
!KD_Blk_RollSide   = $09
!KD_Blk_RollUp     = $0A

!KD_Frm_DownWalk0  = $00
!KD_Frm_DownWalk1  = $01
!KD_Frm_DownRoar   = $02
!KD_Frm_BackUp0    = $03
!KD_Frm_BackUp1    = $04
!KD_Frm_SideWalk0L = $05
!KD_Frm_SideWalk1L = $06
!KD_Frm_SideRoarL  = $07
!KD_Frm_SideWalk0R = $08
!KD_Frm_SideWalk1R = $09
!KD_Frm_SideRoarR  = $0A
!KD_Frm_Curl       = $0B
!KD_Frm_RollDown   = $0C
!KD_Frm_RollUp     = $0D
!KD_Frm_RollSideL  = $0E
!KD_Frm_RollSideR  = $0F

pushpc

org $70B400 ; @manifest-org-bank=$70
KingDodongo_Bank70Start:

; -----------------------------------------------------------------------------
; Returns C=1 if indoors in Room $00C8, else C=0. Preserves X, Y. Leaves M=8.
; -----------------------------------------------------------------------------
KingDodongo_IsRoomC8:
{
  SEP #$20
  LDA.b $1B : BEQ .no
  LDA.b $A0 : CMP.b #$C8 : BNE .no
  LDA.b $A1 : BNE .no
    SEC
    RTS
  .no
  CLC
  RTS
}

; -----------------------------------------------------------------------------
; Ensures Room $00C8 VRAM queue and SP-5 Volcanic palette are armed.
; Preserves A, X, Y, P, DBR.
; -----------------------------------------------------------------------------
KingDodongo_EnsureLoaded:
{
  PHP : PHB : PHK : PLB
  REP #$30 : PHA : PHX : PHY
  SEP #$30

  JSR KingDodongo_IsRoomC8 : BCS .in_c8
    LDA.l KingDodongo_VramState : BNE + : BRL .exit : +
      LDA.b #$00
      STA.l KingDodongo_VramState
      STA.l KingDodongo_PalApplied
      STA.l KingDodongo_DmaCtrl
      BRL .exit

  .in_c8
  LDA.l KingDodongo_VramState : BEQ .arm
  LDA.b $A0 : CMP.l KingDodongo_LastRoomLo : BNE .arm
  LDA.b $A1 : CMP.l KingDodongo_LastRoomHi : BEQ .sync_pal

  .arm
  LDA.b $A0 : STA.l KingDodongo_LastRoomLo
  LDA.b $A1 : STA.l KingDodongo_LastRoomHi
  LDA.b #$00 : STA.l KingDodongo_PalApplied
  ; Only start DMA streaming once transition submodule ($11) == 0 so
  ; LoadTransGfx cannot clobber Slots 2-3 mid-scroll.
  LDA.b $11 : BNE .defer_vram
    LDA.b #!KD_Blk_DownClosed : STA.l KingDodongo_DmaCtrl
    LDA.b #$80 : STA.l KingDodongo_VramState
    BRA .sync_pal
  .defer_vram
    LDA.b #$00
    STA.l KingDodongo_VramState
    STA.l KingDodongo_DmaCtrl

  .sync_pal
  REP #$30
  LDX.w #$001C
  .pal_backup_loop
    LDA.l KingDodongo_PalData+2, X
    STA.l $7EC4A2, X
    DEX : DEX : BPL .pal_backup_loop
  SEP #$30

  LDA.b $10 : CMP.b #$07 : BNE .exit
  LDA.b $11 : BNE .exit
  LDA.l KingDodongo_PalApplied : BNE .exit
    REP #$30
    LDX.w #$001C
    .pal_live_loop
      LDA.l KingDodongo_PalData+2, X
      STA.l $7EC6A2, X
      DEX : DEX : BPL .pal_live_loop
    SEP #$30
    LDA.b #$01 : STA.l KingDodongo_PalApplied
    INC.b $15

  .exit
  REP #$30 : PLY : PLX : PLA
  PLB : PLP
  RTL
}

; -----------------------------------------------------------------------------
; Restores vanilla SP-5 (C1..C7 via Palette_SpriteAux3 + zeroes C8..C15) when
; leaving Room $00C8 or ending the fight. Preserves A, X, Y, P, DBR.
; -----------------------------------------------------------------------------
KingDodongo_RestorePalette:
{
  PHP : PHB : PHK : PLB
  REP #$30 : PHA : PHX : PHY
  SEP #$30

  LDA.b #$00
  STA.l KingDodongo_VramState
  STA.l KingDodongo_DmaCtrl
  LDA.l KingDodongo_PalApplied : BEQ .done
  LDA.b #$00 : STA.l KingDodongo_PalApplied

  LDA.b $00 : PHA
  LDA.b $01 : PHA
  LDA.b $02 : PHA
  JSL Palette_SpriteAux3
  SEP #$30
  PLA : STA.b $02
  PLA : STA.b $01
  PLA : STA.b $00

  REP #$30
  LDX.w #$000E
  LDA.w #$0000
  .clear_upper
    STA.l $7EC4B0, X
    STA.l $7EC6B0, X
    DEX : DEX : BPL .clear_upper

  LDX.w #$000C
  .copy_lower
    LDA.l $7EC4A2, X
    STA.l $7EC6A2, X
    DEX : DEX : BPL .copy_lower
  SEP #$30
  INC.b $15

  .done
  REP #$30 : PLY : PLX : PLA
  PLB : PLP
  RTL
}

; -----------------------------------------------------------------------------
; Called from MidframeGuards_NmiDispatch ($008B25) when KingDodongo_VramState < 0.
; Streams 1 VBlank stage (<= 512 B total) of strips for KingDodongo_DmaCtrl
; block into Slot 2 (Buf 0: $5800..) or Slot 3 (Buf 1: +$0400, preserving
; resident fireballs >= $5C00 at $EC/$EE). Uses zero DP scratch.
; Returns SEC if DMA executed this frame, CLC if declined/yielded/idle.
; -----------------------------------------------------------------------------
KingDodongo_NmiUpload:
{
  PHP : PHB : PHK : PLB
  SEP #$30

  LDA.l KingDodongo_VramState : BMI .check_room
    .yield
    PLB : PLP
    CLC
    RTL

  .check_room
  JSR KingDodongo_IsRoomC8 : BCS .room_ok
    LDA.b #$00
    STA.l KingDodongo_VramState
    STA.l KingDodongo_PalApplied
    STA.l KingDodongo_DmaCtrl
    BRA .yield

  .room_ok
  PHX : PHY
  REP #$30
  LDA.l KingDodongo_DmaCtrl : AND.w #$000F
  CMP.w #$000B : BCS .invalid_abort
  TAX
  LDA.w KingDodongo_BlkStageCounts, X : AND.w #$00FF
  PHA ; 1,S = stage_cnt
  LDA.l KingDodongo_VramState : AND.w #$000F
  CMP 1, S : BCC .stage_ok
    PLA
  .invalid_abort
    SEP #$20
    LDA.b #$01 : STA.l KingDodongo_VramState
    SEP #$30
    PLY : PLX : PLB : PLP
    CLC
    RTL

  .stage_ok
  ASL A : TAY
  TXA : ASL A : TAX
  TYA : CLC : ADC.w KingDodongo_BlkStageTablePtrs, X : TAY
  LDA.w $0000, Y : TAX ; X = Ptr to stage [u16 total_bytes][u8 strip_cnt][strips...]

  LDA.w $0000, X ; total_bytes for this VBlank stage
  if defined("NMI_ARBITER_DEFINED")
    JSL NmiArbiter_TrySpend|$800000
    BCC .granted
      PLA ; pop stage_cnt
      SEP #$30
      PLY : PLX : PLB : PLP
      CLC
      RTL
    .granted
  endif

  REP #$20
  LDA.w $0002, X : AND.w #$00FF : TAY ; Y = 16-bit zero-extended strip_cnt
  LDA.w #$1801 : STA.l $4300
  INX #3
  SEP #$20
  LDA.b #$80 : STA.l $2115
  LDA.b #KingDodongo_4bppData>>16 : STA.l $4304
  REP #$20

  .strip_loop
    LDA.w $0000, X
    CMP.w #$5C00 : BCS .vram_ready
    PHA
    LDA.l KingDodongo_DmaCtrl : AND.w #$0040 : BEQ .buf0_vram
      LDA 1, S : CLC : ADC.w #$0400 : STA 1, S
    .buf0_vram
    PLA
    .vram_ready
    STA.l $2116
    LDA.w $0002, X : STA.l $4302
    LDA.w $0004, X : STA.l $4305
    SEP #$20
    LDA.b #$01 : STA.l $420B
    REP #$20
    TXA : CLC : ADC.w #$0006 : TAX
    DEY : BNE .strip_loop

  ; Restore vanilla DMA0 defaults ($7E:0ADC) expected by ALTTP NMI handlers.
  SEP #$20
  LDA.b #$7E : STA.l $4304
  REP #$20
  LDA.w #$0ADC : STA.l $4302

  SEP #$20
  LDA.l KingDodongo_VramState : AND.b #$0F : INC A
  CMP 1, S : BCS .blk_done
    ORA.b #$80 : STA.l KingDodongo_VramState
    BRA .done_pop
  .blk_done
    LDA.b #$01 : STA.l KingDodongo_VramState
    LDA.l KingDodongo_DmaCtrl : ORA.b #$20 : STA.l KingDodongo_DmaCtrl
  .done_pop
  REP #$20 : PLA : SEP #$30
  PLY : PLX : PLB : PLP
  SEC
  RTL
}

; -----------------------------------------------------------------------------
; Full-Body Multi-OAM Draw for King Dodongo ($92) in Room $00C8.
; In: M=8, X=8, DBR=$1E (LowRAM mirror), X = sprite slot 0..15.
; Preserves X and DBR.
; -----------------------------------------------------------------------------
KingDodongo_Draw:
{
  JSL Sprite_PrepOamCoord ; $00/$01 = Screen X, $02/$03 = Screen Y, preserves X

  BCC + : RTS : +             ; far side of the ring is outside OAM range

  LDA.w SprAction,X : CMP.b #10 : BNE + : JSL KD_ImpactPose : +
  ; Belly tremble is strictly visual, including at a 256px screen seam.
  LDA.w SprAction,X : CMP.b #2 : BNE +
  REP #$20 : LDA.b $00 : INC : STA.b $00 : SEP #$20
  LDA.w SprTimerA,X : BIT.b #2 : BEQ +
  REP #$20 : DEC.b $00 : DEC.b $00 : SEP #$20
  +
  ; His head lifts twice before the vulnerable jaw closes. This shifts only
  ; the drawn pose; the movement and mouth hitboxes stay put through the tell.
  LDA.w SprAction,X : CMP.b #!KD_Act_Stunned : BNE .no_head_lift
  LDA.w SprTimerA,X : CMP.b #17 : BCS .no_head_lift : BIT.b #4 : BEQ .no_head_lift
  REP #$20 : DEC.b $02 : DEC.b $02 : SEP #$20
.no_head_lift
  ; Verify required VRAM block(s) are resident; fall back cleanly to valid buffer
  ; so zero partial-load or stale-tile frames can ever appear on screen.
  LDA.w SprFrame, X : STA.b $04
  PHX : TAX : LDA.l KingDodongo_FrameReqBody, X : PLX
  CMP.w SprMiscC, X : BNE .check_buf1_body
    LDA.b #$00 : STA.b $09
    BRA .check_jaw
  .check_buf1_body
  CMP.w SprMiscD, X : BNE .fallback_body
    LDA.b #$01 : STA.b $09
    BRA .check_jaw

  .fallback_body
  LDA.w SprMiscE, X : AND.b #$01 : STA.b $09
  BNE .try_fallback_1
    LDA.w SprMiscC, X : CMP.b #$FF : BNE .use_fallback_blk
    LDA.w SprMiscD, X : CMP.b #$FF : BEQ .nothing_loaded
    LDY.b #$01 : STY.b $09
    BRA .use_fallback_blk
  .try_fallback_1
    LDA.w SprMiscD, X : CMP.b #$FF : BNE .use_fallback_blk
    LDA.w SprMiscC, X : CMP.b #$FF : BEQ .nothing_loaded
    STZ.b $09
  .use_fallback_blk
  CMP.b #$0B : BCS .nothing_loaded
  PHX : TAX : LDA.l KingDodongo_BlkFallbackFrame, X : PLX
  STA.b $04
  BRA .setup_bias

  .nothing_loaded
  RTS

  .check_jaw
  PHX : LDX.b $04 : LDA.l KingDodongo_FrameReqJaw, X : PLX
  CMP.b #$FF : BEQ .setup_bias
  ; Jaw must sit in opposite buffer ($09 ^ 1)
  LDY.b $09 : BNE .jaw_in_buf0
    CMP.w SprMiscD, X : BEQ .setup_bias
    BRA .fallback_to_closed
  .jaw_in_buf0
    CMP.w SprMiscC, X : BEQ .setup_bias
  .fallback_to_closed
    PHX
    LDX.b $04 : LDA.l KingDodongo_FrameReqBody, X
    TAX : LDA.l KingDodongo_BlkFallbackFrame, X
    PLX
    STA.b $04

  .setup_bias
  LDA.b $09 : BEQ .bias_buf0
    LDA.b #$40 : STA.b $0A ; body in Buf 1 (+$40)
    STZ.b $0B              ; jaw in Buf 0 (+$00)
    BRA .calc_flash
  .bias_buf0
    STZ.b $0A              ; body in Buf 0 (+$00)
    LDA.b #$40 : STA.b $0B ; jaw in Buf 1 (+$40)

  .calc_flash
  LDA.w SprFlash, X : AND.b #$0E : BEQ .normal_pal
    ORA.b #$31 : STA.b $08 ; Name=1, Prio=3, flashing hit palette 1..7
    BRA .draw_oams
  .normal_pal
    LDA.b #$3B : STA.b $08 ; Name=1, Prio=3, SP-5 ($0A|$01 = $0B) -> $3B

  .draw_oams
  LDA.b #$FF : STA.b $05
  LDA.w SprAction,X : CMP.b #7 : BEQ .waterline
  LDA.w SprState,X : CMP.b #6 : BNE .clip_ready
.waterline
  LDA.w SprMiscF,X : BEQ .clip_ready
  ASL #3 : STA.b $05
  LDA.b #24 : SEC : SBC.b $05 : EOR.b #$80 : STA.b $05
.clip_ready
  PHX
  LDA.b $04
  REP #$30
  AND.w #$00FF : TAX
  LDA.l KingDodongo_FrameCount, X : AND.w #$00FF : STA.b $0C ; entries - 1
  TXA : ASL A : TAX
  LDA.l KingDodongo_FrameStart, X : STA.b $06
  LDY.w #$0000

  .oam_loop
    REP #$20
    LDA.b $06 : CLC : ADC.b $0C : TAX
    LDA.l KingDodongo_DrawX, X : AND.w #$00FF : CMP.w #$0080 : BCC +
      ORA.w #$FF00
    +
    CLC : ADC.b $00 : STA.b ($90), Y
    AND.w #$0100 : STA.b $0E ; $0E=0, $0F=X bit 8 (0 or 1)
    INY

    LDA.l KingDodongo_DrawY, X : SEP #$20 : EOR.b #$80 : CMP.b $05 : REP #$20 : BCS .clip_y
    LDA.l KingDodongo_DrawY, X : AND.w #$00FF : CMP.w #$0080 : BCC +
      ORA.w #$FF00
    +
    CLC : ADC.b $02 : STA.b ($90), Y
    CLC : ADC.w #$0010 : CMP.w #$0100
    SEP #$20
    BCC .y_ok
    .clip_y
      SEP #$20 : LDA.b #$F0 : STA.b ($90), Y
    .y_ok
    INY

    LDA.l KingDodongo_DrawSizeAndJaw, X
    PHA
    BPL .use_body_tile_bias
      LDA.b $0B : BRA .add_tile
    .use_body_tile_bias
      LDA.b $0A
    .add_tile
    CLC : ADC.l KingDodongo_DrawChr, X : STA.b ($90), Y
    INY

    LDA.l KingDodongo_DrawPropFlags, X : ORA.b $08 : STA.b ($90), Y

    PLA : AND.b #$03 : ORA.b $0F
    PHY
    PHA : REP #$20 : TYA : LSR #2 : TAY : SEP #$20 : PLA
    STA.b ($92), Y
    PLY : INY

    DEC.b $0C : BMI + : BRL .oam_loop : +

  SEP #$30
  PLX
  RTS
}

; -----------------------------------------------------------------------------
; Sprite $70 Fireball OAM Hook ($1DEE18, Bank $1D).
; Room $00C8: renders kd_fireball_0/1 ($EC/$EE) with Volcanic SP-5 ($3B/$7B).
; Elsewhere: executes exact displaced vanilla Helmasaur fireball OAM write.
; In: M=8, X=8, DBR=$1D, X=fireball slot, Y=1 in ($90),Y, $05=vanilla prop.
; -----------------------------------------------------------------------------
KingDodongo_FireballOamHook:
{
  JSR KingDodongo_IsRoomC8 : BCC .vanilla
    LDA.w SprDelay, X : LSR #2 : AND.b #$01 : BEQ .fb0
      LDA.b #$EE : BRA .store_chr
    .fb0
      LDA.b #$EC
    .store_chr
    INY : STA.b ($90), Y
    LDA.b $05 : AND.b #$C0 : ORA.b #$3B
    INY : STA.b ($90), Y
    RTL

  .vanilla
  PHX
  LDA.w SprGfx, X
  TAX
  LDA.l $1DEDDE, X
  PLX
  INY : STA.b ($90), Y
  LDA.b $05
  INY : STA.b ($90), Y
  RTL
}

; =============================================================================
; Room $00C8 Boss Init, Combat State Machine & Death Flow (Bank $70, DBR=$1E)
; =============================================================================

; Hooked at $1E8000 (HelmasaurKing_Initialize). Returns C=1 if Room $00C8 handled,
; else executes displaced $1E8000..$1E8009 and returns C=0 for vanilla init.
KingDodongo_PrepHook:
{
  JSR KingDodongo_IsRoomC8 : BCS .in_c8
    LDA.b #$30 : STA.w $0B2F
    LDA.b #$80 : STA.w $0B2D
    CLC
    RTL

  .in_c8
  JSL KD_InitScene
  ; Defeated boss remnant guard ($0403 bit7 OR SRAM $7EF191 bit3)
  LDA.w $0403 : BMI .already_defeated
  LDA.l $7EF191 : AND.b #$08 : BEQ .init_alive
    ; Re-entered after the skid but before collecting the heart.
    LDA.l Crystals : AND.b #!Crystal_D6_GoronMines : BNE .already_defeated
    JSL KD_PlaceHeart
    LDA.b #$04 : STA.w SprState,X
    LDA.b #$21 : STA.w SprTimerA,X
    SEC : RTL
  .already_defeated
    LDA.b #!BossDefeatedRemnant : STA.w SprAction, X
    LDA.w SprHitbox, X : ORA.b #$40 : STA.w SprHitbox, X
    SEC
    RTL

  .init_alive
  LDA.b #$28 : STA.w SprHealth, X    ; 40 HP
  LDA.b #$16 : STA.w SprNbrOAM, X    ; 22 OAM slots + 1
  LDA.b #$2D : STA.w SprHitbox, X    ; Persist + $0D 48x48 center-aligned hitbox
  LDA.b #$0A : STA.w SprTileDie, X   ; Boss death class
  LDA.b #$84 : STA.w SprDefl, X      ; Ignore stale death + initial armor
  LDA.b #$4B : STA.w SprGfxProps, X  ; Impervious armor + SP-5
  LDA.b #$83 : STA.w SprBump, X      ; Bump dmg class 3 + survive boss spawn

  STZ.w SprAction, X
  STZ.w SprFrame, X
  STZ.w SprMiscA, X                  ; Facing Down
  STZ.w SprMiscB, X                  ; Armored
  STZ.w !KD_RingDir, X               ; Spawn on east lane heading south
  LDA.b #$FF
  STA.w SprMiscC, X                  ; Buf 0 empty
  STA.w SprMiscD, X                  ; Buf 1 empty
  STZ.w SprMiscE, X                  ; ActiveBuf = 0
  STZ.w SprMiscF, X
  STZ.w SprMiscG, X
  STZ.w SprXSpeed, X
  STZ.w SprYSpeed, X
  STZ.w SprDelay, X
  LDA.b #$3C : STA.w SprTimerA, X    ; 60f initial walk

  ; Force fresh Room $00C8 VRAM & palette load
  LDA.b #$00
  STA.l KingDodongo_LastRoomLo
  STA.l KingDodongo_LastRoomHi
  STA.l KingDodongo_VramState
  STA.l KingDodongo_PalApplied
  STA.l KingDodongo_DmaCtrl
  JSL KingDodongo_EnsureLoaded|$800000
  SEC
  RTL
}

; Hooked via JML at $1E8039 (Sprite_92_HelmasaurKing, M=8, X=8, DBR=$1E).
KingDodongo_MainEntry:
{
  JSR KingDodongo_IsRoomC8 : BCS .in_c8
    LDA.w SprMiscB, X
    BPL .vanilla_main
      JML $1E803E ; HelmasaurKing_MaskDebris
    .vanilla_main
      JML $1E8082 ; HelmasaurKing_Main

  .in_c8
  LDA.b #$20 : STA.b $9A       ; reveal the lava through transparent pit pixels only
  LDA.w SprAction, X : CMP.b #!BossDefeatedRemnant : BNE .live
    JSL BossDefeated_Remnant
    JML $1E803D ; RTS in Bank $1E
  .live
  JSR KingDodongo_C8Main
  SEP #$30
  JML $1E803D ; RTS in Bank $1E
}

; Syncs completed NMI block transfer into Buf0 (SprMiscC) / Buf1 (SprMiscD).
KingDodongo_SyncDma:
{
  LDA.l KingDodongo_VramState : CMP.b #$01 : BNE .done
  LDA.l KingDodongo_DmaCtrl : BIT.b #$20 : BEQ .done
    AND.b #$DF : STA.l KingDodongo_DmaCtrl ; clear completion pending bit
    BIT.b #$40 : BNE .is_buf1
      AND.b #$0F : STA.w SprMiscC, X
      RTS
    .is_buf1
      AND.b #$0F : STA.w SprMiscD, X
  .done
  RTS
}

; Ensures block A is loaded or queued in double-buffered Slots 2-3.
; In: A = target block (0..10), Y = 0 (use any buf / promote if found) | 1 (must sit in ActiveBuf^1).
; Out: C=1 if already resident in target buf (sets ActiveBuf when Y=0), else C=0 (DMA queued/busy).
KingDodongo_QueueBlock:
{
  STA.b $00
  TYA : BNE .need_opposite

  ; Y == 0: primary body block can live in Buf 0 or Buf 1
  LDA.b $00
  CMP.w SprMiscC, X : BNE .chk_b1
    LDA.w SprMiscE, X : AND.b #$FE : STA.w SprMiscE, X ; ActiveBuf = 0
    SEC
    RTS
  .chk_b1
  CMP.w SprMiscD, X : BNE .queue_inactive
    LDA.w SprMiscE, X : ORA.b #$01 : STA.w SprMiscE, X ; ActiveBuf = 1
    SEC
    RTS

  .need_opposite
  LDA.w SprMiscE, X : AND.b #$01 : EOR.b #$01 : TAY ; opposite buf in Y
  BEQ .opp_is_0
    LDA.w SprMiscD, X : CMP.b $00 : BNE .queue_inactive
      SEC
      RTS
  .opp_is_0
    LDA.w SprMiscC, X : CMP.b $00 : BNE .queue_inactive
      SEC
      RTS

  .queue_inactive
  LDA.l KingDodongo_VramState : BMI .busy
    LDA.w SprMiscE, X : AND.b #$01 : EOR.b #$01 ; dest = ActiveBuf ^ 1
    BNE .dest_is_1
      LDA.b #$FF : STA.w SprMiscC, X ; invalidate Buf 0 before overwrite
      LDA.b $00
      BRA .arm_dma
    .dest_is_1
      LDA.b #$FF : STA.w SprMiscD, X ; invalidate Buf 1 before overwrite
      LDA.b $00 : ORA.b #$40
    .arm_dma
    STA.l KingDodongo_DmaCtrl
    LDA.b #$80 : STA.l KingDodongo_VramState
  .busy
  CLC
  RTS
}

KingDodongo_C8Main:
{
  JSL KingDodongo_EnsureLoaded|$800000
  JSR KingDodongo_SyncDma

  ; Boss death countdown -> vanilla Boss Explode ($04) + Heart Container / Crystal ($EA)
  LDA.w SprState, X : CMP.b #$06 : BNE .not_dying
    LDA.w SprAction,X : CMP.b #6 : BEQ + : JSL KD_BeginFinish : +
    JSL KD_FinishFrame
    BCS .underwater
    LDA.b #!KD_Blk_RollSide : LDY.b #0 : JSR KingDodongo_QueueBlock : BCC .draw_skid
    LDA.b #!KD_Frm_RollSideL : STA.w SprFrame,X
    .draw_skid
    JSL KD_WakeFrame
    JMP KingDodongo_Draw
    .underwater
    JSL KD_WakeFrame
    LDA.w SprTimerA,X : BNE .wait
    LDA.l $7EF191 : ORA.b #$08 : STA.l $7EF191
    JSL KingDodongo_RestorePalette|$800000
    JSL KD_PlaceHeart
    LDA.b #$04 : STA.w SprState,X
    STZ.w SprFrame,X
    LDA.b #$21 : STA.w SprTimerA,X
    .wait
    RTS

  .not_dying
  JSL Sprite_CheckActive : BCS .active
    JMP KingDodongo_Draw

  .active
  JSL KD_IntroShot : BCC .fight
    LDA.b #!KD_Blk_DownClosed : LDY.b #0 : JSR KingDodongo_QueueBlock
    JSL KD_WakeFrame
    JMP KingDodongo_Draw
  .fight
  JSL KD_ReadRunner
  ; Dodongo handles his own movement, so the vanilla recoil handler never ticks this timer.
  LDA.w SprRecoil, X : BEQ + : DEC.w SprRecoil, X : +
  INC.w SprDelay, X

  LDA.w SprAction, X : CMP.b #11 : BCC +
    STZ.w SprAction, X
    LDA.b #$00
  +
  ASL A : TAY
  PEA .after_action-1
  ; Jump via table in Bank $70 (keep DBR=$1E via PEA + table read `.l`)
  PHX : TYX
  REP #$20
  LDA.l .action_table, X
  PLX
  PHA
  SEP #$20
  RTS ; dispatches to .action_table[Y] in Bank $70!
  .after_action
  LDA.w SprState,X : CMP.b #9 : BEQ + : JMP KingDodongo_Draw : +

  ; Native weapon damage is available after Goron Link breaks the charge.
  LDA.w SprMiscB, X : CMP.b #$03 : BCC +
  JSL Sprite_CheckDamageFromPlayer
  +

  ; Skip contact damage during Bomb Swallow ($02) and Stunned ($03) reward window
  LDA.w SprAction, X
  CMP.b #7 : BCS .skip_contact
  CMP.b #!KD_Act_CurlTuck : BEQ .skip_contact ; armor is stationary during both warning beats
  CMP.b #!KD_Act_Swallow : BEQ .skip_contact
  CMP.b #!KD_Act_Stunned : BEQ .skip_contact
    JSL Sprite_CheckDamageToPlayerSameLayer
  .skip_contact
  JSL KD_WakeFrame
  JMP KingDodongo_Draw

  .action_table
    dw KingDodongo_ActWalk-1     ; 0
    dw KingDodongo_ActRoar-1     ; 1
    dw KingDodongo_ActSwallow-1  ; 2
    dw KingDodongo_ActStunned-1  ; 3
    dw KingDodongo_ActCurlTuck-1 ; 4
    dw KingDodongo_ActRoll-1     ; 5
    dw KingDodongo_ActWalk-1     ; 6 belongs to the death handler
    dw KingDodongo_Dive-1        ; 7
    dw KingDodongo_Breach-1      ; 8
    dw KingDodongo_DiveTell-1    ; 9
    dw KingDodongo_WallImpact-1  ; 10
}

; -----------------------------------------------------------------------------
; Trigger boss death ($0DD0 = #$06) identically to vanilla $92 ($06EFE8).
; -----------------------------------------------------------------------------
KingDodongo_WallImpact:
  JSL KD_ImpactTick
  RTS

KingDodongo_GoronDefeat:
  JSR KingDodongo_TriggerBossDeath
  RTL

KingDodongo_TriggerBossDeath:
{
  STZ.w SprHealth, X
  LDA.b #$06 : STA.w SprState, X
  JSL KD_BeginFinish
  STZ.w SprXSpeed, X
  STZ.w SprYSpeed, X
  JSL Sprite_KillFriends
  LDA.b #$01 : STA.w $0FFC
  LDA.b #$22 : JSL Sound_SetSfx3PanLong
  RTS
}

KingDodongo_SetArmored:
{
  STZ.w SprMiscB, X
  LDA.b #$84 : STA.w SprDefl, X
  LDA.b #$4B : STA.w SprGfxProps, X
  RTS
}

KingDodongo_SetVulnerable:
{
  LDA.b #$03 : STA.w SprMiscB, X
  LDA.b #$80 : STA.w SprDefl, X
  LDA.b #$0B : STA.w SprGfxProps, X
  RTS
}

; Picks facing direction (0=D,1=U,2=L,3=R) toward Link and stores in SprMiscA, X.
KingDodongo_UpdateFacingTowardLink:
{
  LDA.w SprX, X : STA.b $00
  LDA.w SprXH, X : STA.b $01
  LDA.w SprY, X : STA.b $02
  LDA.w SprYH, X : STA.b $03

  REP #$20
  LDA.b $22 : SEC : SBC.b $00 : STA.b $04 ; dx
  BPL + : EOR.w #$FFFF : INC A : +
  STA.b $06 ; |dx|

  LDA.b $20 : SEC : SBC.b $02 : STA.b $08 ; dy
  BPL + : EOR.w #$FFFF : INC A : +
  CMP.b $06 : BCS .vertical
    ; Horizontal
    LDA.b $04 : BMI .face_left
      SEP #$20
      LDA.b #!KD_Dir_Right : STA.w SprMiscA, X
      RTS
    .face_left
      SEP #$20
      LDA.b #!KD_Dir_Left : STA.w SprMiscA, X
      RTS
  .vertical
    LDA.b $08 : BMI .face_up
      SEP #$20
      LDA.b #!KD_Dir_Down : STA.w SprMiscA, X
      RTS
    .face_up
      SEP #$20
      LDA.b #!KD_Dir_Up : STA.w SprMiscA, X
      RTS
}

; Keep the persistent travel direction independent of the firing direction.
; Use the room-local ninth coordinate bit when crossing the screen seam.
KingDodongo_TurnAtCorner:
{
  LDA.w !KD_RingDir, X : CMP.b #!KD_Dir_Left : BCS .horizontal
    LDA.w SprYH, X : AND.b #$01 : XBA : LDA.w SprY, X : BRA .position
.horizontal
  LDA.w SprXH, X : AND.b #$01 : XBA : LDA.w SprX, X
.position
  LDY.w !KD_RingDir, X
  CPY.b #!KD_Dir_Up : BEQ .decreasing
  CPY.b #!KD_Dir_Left : BEQ .decreasing
    REP #$20 : CMP.w #!KD_RingFar : SEP #$20 : BCC .done
    BRA .turn
.decreasing
  CPY.b #!KD_Dir_Left : BNE +
  REP #$20 : CMP.w #129 : SEP #$20 : BCS .done : BRA .turn
  +
  REP #$20 : CMP.w #!KD_RingNear+1 : SEP #$20 : BCS .done
.turn
  PHX : TYX : LDA.l .next_dir, X : PLX
  STA.w !KD_RingDir, X : STA.w SprMiscA, X
.done
  RTS
.next_dir
  db !KD_Dir_Left, !KD_Dir_Right, !KD_Dir_Up, !KD_Dir_Down
}

; -----------------------------------------------------------------------------
; Action 0: Walk / Stalk toward Link
; -----------------------------------------------------------------------------
KingDodongo_ActWalk:
{
  JSR KingDodongo_SetArmored

  LDA.w SprTimerA, X : BNE .keep_walking
    ; Teach the mouth and charge once. After that, punish a runner ahead
    ; in this lane with a roll; stop and take aim when Link cuts across.
    LDA.w SprMiscG,X : CMP.b #2 : BCS .read_lane
    INC.w SprMiscG,X : CMP.b #1 : BEQ .start_curl : BRA .aim
    .read_lane
    LDA.w SprMiscG,X : CMP.b #3 : BEQ .start_curl ; close distance after a missed breath
    JSR KingDodongo_UpdateFacingTowardLink
    LDA.w SprMiscA,X : CMP.w !KD_RingDir,X : BNE .aim
    JSL KD_ClearChargeLane : BCS .start_curl
    .aim
      LDA.w SprMiscG,X : CMP.b #2 : BCC + : INC.w SprMiscG,X : +
      JSR KingDodongo_UpdateFacingTowardLink
      LDA.b #!KD_Act_Roar : STA.w SprAction, X
      LDA.b #$58 : STA.w SprTimerA, X
      STZ.w SprMiscF, X
      STZ.w SprXSpeed, X
      STZ.w SprYSpeed, X
      RTS
    .start_curl
      LDA.b #2 : STA.w SprMiscG,X
      LDA.b #!KD_Act_CurlTuck : STA.w SprAction, X
      LDA.b #36 : STA.w SprTimerA, X
      STZ.w SprMiscF, X
      STZ.w SprXSpeed, X
      STZ.w SprYSpeed, X
      RTS

  .keep_walking
  LDA.w !KD_RingDir, X : STA.w SprMiscA, X
  PHX
  LDA.w SprMiscA, X : CMP.b #$04 : BCC + : LDA.b #$00 : +
  TAX : LDA.l .dir_blk, X
  PLX
  LDY.b #$00
  JSR KingDodongo_QueueBlock
  BCS .pose_ready
    ; Hold still cleanly while turning into new VRAM block (3-4 VBlanks)
    STZ.w SprXSpeed, X
    STZ.w SprYSpeed, X
    RTS

  .pose_ready
  ; Select animated frame (8-frame stride parity)
  LDA.w SprDelay, X : LSR #3 : AND.b #$01 : STA.b $0D
  LDA.w SprMiscA, X
  CMP.b #!KD_Dir_Left : BCC .down_or_up
    ; Side walk: ensure Side1 is also resident in opposite buf so stride animates cleanly
    LDA.b #!KD_Blk_Side1
    LDY.b #$01
    JSR KingDodongo_QueueBlock
    BCC .use_side0
      LDA.w SprMiscA, X : CMP.b #!KD_Dir_Right : BEQ .side_r_anim
        LDA.b #!KD_Frm_SideWalk0L : CLC : ADC.b $0D : BRA .set_walk_frm
      .side_r_anim
        LDA.b #!KD_Frm_SideWalk0R : CLC : ADC.b $0D : BRA .set_walk_frm
    .use_side0
      LDA.w SprMiscA, X : CMP.b #!KD_Dir_Right : BEQ +
        LDA.b #!KD_Frm_SideWalk0L : BRA .set_walk_frm
      +
        LDA.b #!KD_Frm_SideWalk0R : BRA .set_walk_frm

  .down_or_up
  CMP.b #!KD_Dir_Up : BEQ .walk_up
    LDA.b #!KD_Frm_DownWalk0 : CLC : ADC.b $0D : BRA .set_walk_frm
  .walk_up
    LDA.b #!KD_Frm_BackUp0 : CLC : ADC.b $0D

  .set_walk_frm
  STA.w SprFrame, X

  ; Advance along facing direction
  PHX
  LDA.w SprMiscA, X : CMP.b #$04 : BCC + : LDA.b #$00 : +
  TAX
  LDA.l .walk_vx, X : STA.b $00
  LDA.l .walk_vy, X : STA.b $01
  PLX
  LDA.b $00 : STA.w SprXSpeed, X
  LDA.b $01 : STA.w SprYSpeed, X
  JSL Sprite_MoveLong
  JSR KingDodongo_TurnAtCorner
  RTS

  .dir_blk
    db !KD_Blk_DownClosed, !KD_Blk_BackUp, !KD_Blk_Side0, !KD_Blk_Side0
  .walk_vx
    db   0,   0, -12,  12
  .walk_vy
    db  12, -12,   0,   0
}

; -----------------------------------------------------------------------------
; Action 1: Open-Maw Roar & Volcanic Fireball / Bomb Swallow
; -----------------------------------------------------------------------------
KingDodongo_ActRoar:
{
  STZ.w SprXSpeed, X
  STZ.w SprYSpeed, X

  ; Plant the feet, hold the aim, then open the jaw before firing.
  LDA.w SprTimerA,X : CMP.b #68 : BCC .inhale
  JSR KingDodongo_Brace : RTS
.inhale
  LDA.w SprMiscF,X : BNE +
    INC.w SprMiscF,X
    LDA.b #$26 : JSL Sound_SetSfx2PanLong
    LDA.w SprMiscG,X : CMP.b #1 : BNE +
    JSL KD_CallSouthBeetle
  +
  LDA.w SprMiscA,X : CMP.b #!KD_Dir_Up : BNE .open
  ; The donor has a rear view without a jaw overlay. Raise the shoulders.
  JSR KingDodongo_Brace
  LDA.b #!KD_Frm_BackUp1 : STA.w SprFrame,X : BRA .release
.open
  JSR KingDodongo_QueueOpenJaw : BCC .done
.release
  LDA.w SprMiscF,X : CMP.b #2 : BCS .chk_end
  LDA.w SprTimerA,X : CMP.b #40 : BCS .chk_end
    INC.w SprMiscF,X
    JSR KingDodongo_SpitFireball

  .chk_end
  LDA.w SprTimerA, X : BNE .done
    JSR KingDodongo_SetArmored
    LDA.b #!KD_Act_Walk : STA.w SprAction, X
    LDA.b #$38 : STA.w SprTimerA, X
  .done
  RTS
}

; Spawns Sprite $70 volcanic fireball from open maw aimed in facing direction.
KingDodongo_SpitFireball:
{
  LDA.b #$2A : JSL Sound_SetSfx3PanLong
  LDA.b #$70 : JSL Sprite_SpawnDynamically : BMI .no_slot

  ; Set fireball origin near Dodongo's open jaw
  PHX
  LDA.w SprMiscA, X : TAX
  LDA.l KingDodongo_MouthDx, X : STA.b $00
  LDA.l KingDodongo_MouthDy, X : STA.b $01
  LDA.l KingDodongo_FbVx, X    : STA.w SprXSpeed, Y
  LDA.l KingDodongo_FbVy, X    : STA.w SprYSpeed, Y
  PLX

  ; Child X = SprX + mouth_dx (signed)
  STZ.b $02
  LDA.b $00 : BPL + : DEC.b $02 : +
  CLC : ADC.w SprX, X : STA.w SprX, Y
  LDA.w SprXH, X : ADC.b $02 : STA.w SprXH, Y

  ; Child Y = SprY + mouth_dy (signed)
  STZ.b $02
  LDA.b $01 : BPL + : DEC.b $02 : +
  CLC : ADC.w SprY, X : STA.w SprY, Y
  LDA.w SprYH, X : ADC.b $02 : STA.w SprYH, Y

  LDA.w SprFloor, X : STA.w SprFloor, Y
  LDA.b #$04 : STA.w SprAction, Y     ; HelmasaurFireball_Move (uses XSpeed/YSpeed!)
  LDA.b #$02 : STA.w SprHitbox, Y     ; standard 16x16 hitbox, no Persist
  LDA.b #$0B : STA.w SprGfxProps, Y   ; SP-5
  LDA.b #$01 : STA.w SprBulletproof, Y
  LDA.b #$05 : STA.w SprBump, Y       ; 2 hearts on green (vanilla $70); the ROM table has class 6 = 4 hearts

  .no_slot
  RTS
}

; Keep the planted pose in the actual attack direction while the player can dodge.
KingDodongo_Brace:
  PHX : LDY.w SprMiscA,X : TYX : LDA.l .blocks,X : PLX
  LDY.b #0 : JSR KingDodongo_QueueBlock : BCC .done
  PHX : LDY.w SprMiscA,X : TYX : LDA.l .frames,X : PLX : STA.w SprFrame,X
.done
  RTS
.blocks
  db !KD_Blk_DownClosed,!KD_Blk_BackUp,!KD_Blk_Side0,!KD_Blk_Side0
.frames
  db !KD_Frm_DownWalk0,!KD_Frm_BackUp0,!KD_Frm_SideWalk0L,!KD_Frm_SideWalk0R

KingDodongo_MouthDx:
  db   0,   0, -24,  24
KingDodongo_MouthDy:
  db  22, -16,   4,   4
KingDodongo_FbVx:
  db   0,   0, -60,  60
KingDodongo_FbVy:
  db  34, -34,   8,   8

; Scans Ancilla 0..9 for live unexploded Bombs ($0C4A == $07, $0C5E == 0) near mouth.
KingDodongo_CheckBombSwallow:
{
  ; Compute 16-bit mouth center in $00/$01 (X) and $02/$03 (Y)
  PHX
  LDA.w SprMiscA, X : TAX
  LDA.l KingDodongo_MouthDx, X : STA.b $04
  LDA.l KingDodongo_MouthDy, X : STA.b $05
  PLX

  STZ.b $06
  LDA.b $04 : BPL + : DEC.b $06 : +
  CLC : ADC.w SprX, X : STA.b $00
  LDA.w SprXH, X : ADC.b $06 : STA.b $01

  STZ.b $06
  LDA.b $05 : BPL + : DEC.b $06 : +
  CLC : ADC.w SprY, X : STA.b $02
  LDA.w SprYH, X : ADC.b $06 : STA.b $03

  LDY.b #$09
  .loop
    LDA.w $0C4A, Y : CMP.b #$07 : BNE .next
    LDA.w $0C5E, Y : BNE .next ; skip bombs already exploding

    ; 16-bit X distance |bomb_x - mouth_x| <= 26
    LDA.w $0C04, Y : STA.b $08
    LDA.w $0C18, Y : STA.b $09
    REP #$20
    LDA.b $08 : SEC : SBC.b $00 : CLC : ADC.w #26
    CMP.w #52
    SEP #$20
    BCS .next

    ; 16-bit Y distance |(bomb_y - bomb_z) - mouth_y| <= 26
    LDA.w $0BFA, Y : SEC : SBC.w $029E, Y : STA.b $0A
    LDA.w $0C0E, Y : SBC.b #$00 : STA.b $0B
    REP #$20
    LDA.b $0A : SEC : SBC.b $02 : CLC : ADC.w #26
    CMP.w #52
    SEP #$20
    BCS .next

    ; Bomb is right inside Dodongo's open maw — SWALLOW!
    LDA.b #$00
    STA.w $0C4A, Y
    STA.w $0C5E, Y
    STA.w $039F, Y
    TYA : INC A : CMP.w $02EC : BNE +
      STZ.w $02EC
      LDA.w $0308 : AND.b #$80 : STA.w $0308
    +
    LDA.b #$1B : JSL Sound_SetSfx2PanLong
    LDA.b #!KD_Act_Swallow : STA.w SprAction, X
    LDA.b #$1E : STA.w SprTimerA, X ; 30f belly bulge before blast
    STZ.w SprXSpeed, X
    STZ.w SprYSpeed, X
    RTS

  .next
    DEY : BMI + : BRL .loop : +
  RTS
}

; -----------------------------------------------------------------------------
; Action 2: Swallowed Bomb Belly Bulge -> Internal Blast
; -----------------------------------------------------------------------------
KingDodongo_ActSwallow:
{
  STZ.w SprXSpeed, X
  STZ.w SprYSpeed, X
  JSR KingDodongo_SetVulnerable

  ; Close jaw visually to gulp
  PHX
  LDA.w SprMiscA, X : CMP.b #$04 : BCC + : LDA.b #$00 : +
  TAX : LDA.l .gulp_frm, X
  PLX
  STA.w SprFrame, X

  ; Tremble subtly before exploding inside
  LDA.w SprTimerA, X : BEQ .boom
    RTS

  .boom
  LDA.b #$0C : JSL Sound_SetSfx2PanLong
  LDA.b #$0C : STA.w $011C ; screen shake Y
  LDA.b #$1F : STA.w SprDeath, X ; hit flash

  LDA.w SprHealth, X : SEC : SBC.b #$0C ; heavy 12 HP blast damage
  BEQ .fatal
  BCC .fatal
    STA.w SprHealth, X
    LDA.b #!KD_Act_Stunned : STA.w SprAction, X
    LDA.b #$78 : STA.w SprTimerA, X ; 2 seconds stunned!
    RTS

  .fatal
  JMP KingDodongo_TriggerBossDeath

  .gulp_frm
    db !KD_Frm_DownWalk0, !KD_Frm_BackUp0, !KD_Frm_SideWalk0L, !KD_Frm_SideWalk0R
}

; -----------------------------------------------------------------------------
; Action 3: Exposed & Stunned Window
; -----------------------------------------------------------------------------
KingDodongo_ActStunned:
{
  STZ.w SprXSpeed, X
  STZ.w SprYSpeed, X
  JSR KingDodongo_SetVulnerable

  LDA.w SprTimerA, X : BNE .stay_stunned
    LDA.l KD_Race : CMP.b #1 : BNE +
    LDA.b #2 : STA.l KD_Race
    LDA.b #9 : STA.w SprAction,X
    LDA.b #24 : STA.w SprTimerA,X
    STZ.w SprMiscF,X : JSR KingDodongo_SetArmored
    LDA.b #$0C : JSL Sound_SetSfx2PanLong : RTS
    +
    JSR KingDodongo_SetArmored
    LDA.b #!KD_Act_CurlTuck : STA.w SprAction, X
    LDA.b #36 : STA.w SprTimerA, X
    STZ.w SprMiscF, X
    RTS
  .stay_stunned
  LDA.w SprTimerA,X : CMP.b #16 : BNE + : LDA.b #$21 : JSL Sound_SetSfx2PanLong : +
  LDA.w SprTimerA,X : CMP.b #$6C : BCC .jaw
  CMP.b #$71 : BCS .jaw
  LDA.b #!KD_Blk_Curl : LDY.b #0 : JSR KingDodongo_QueueBlock : BCC .wait
  LDA.b #!KD_Frm_Curl : STA.w SprFrame,X : RTS
.jaw
  LDA.l KD_JawDir : STA.w SprMiscA,X
  JSR KingDodongo_QueueOpenJaw
  BCC .wait
  JSR KingDodongo_CheckBombSwallow
.wait
  RTS
}

KingDodongo_QueueOpenJaw:
{
  LDA.w SprMiscA,X : CMP.b #2 : BCS .side
  LDA.b #!KD_Blk_DownClosed : LDY.b #0 : JSR KingDodongo_QueueBlock : BCC .wait
  LDA.b #!KD_Blk_DownJaw : LDY.b #1 : JSR KingDodongo_QueueBlock : BCC .wait
  LDA.b #!KD_Frm_DownRoar : BRA .show
.side
  LDA.b #!KD_Blk_Side0 : LDY.b #0 : JSR KingDodongo_QueueBlock : BCC .wait
  LDA.b #!KD_Blk_SideJaw : LDY.b #1 : JSR KingDodongo_QueueBlock : BCC .wait
  LDA.w SprMiscA,X : CMP.b #2 : BEQ + : LDA.b #!KD_Frm_SideRoarR : BRA .show
+ LDA.b #!KD_Frm_SideRoarL
.show
  STA.w SprFrame,X : SEC
.wait
  RTS
}

KingDodongo_DiveTell:
{
  ; An extra anticipation beat after the full stun. The shell tucks and
  ; the boss commits to the runner's side of the opposite bank at takeoff.
  LDA.b #!KD_Blk_Curl : LDY.b #0 : JSR KingDodongo_QueueBlock : BCC .wait
  LDA.b #!KD_Frm_Curl : STA.w SprFrame,X
  LDA.w SprTimerA,X : CMP.b #12 : BNE + : LDA.b #$21 : JSL Sound_SetSfx2PanLong : +
  LDA.w SprTimerA,X : BNE .wait
  JSL KD_PickIntercept
  JSL KD_CallWestBeetle
  LDA.b #7 : STA.w SprAction,X
  LDA.b #184 : STA.w SprTimerA,X
.wait
  RTS
}

KingDodongo_Dive:
{
  JSL KD_SwimAcross
  LDA.w SprAction,X : CMP.b #7 : BNE .done
  ; Expose the crown of the actual back sprite above the moving wake.
  LDA.b #!KD_Blk_BackUp : LDY.b #0 : JSR KingDodongo_QueueBlock : BCC .done
  LDA.w SprDelay,X : LSR #3 : AND.b #1 : CLC : ADC.b #!KD_Frm_BackUp0 : STA.w SprFrame,X
.done
  RTS
}

KingDodongo_Breach:
{
  JSR KingDodongo_SetArmored
  LDA.w !KD_RingDir,X : CMP.b #2 : BCS + : LDA.b #0 : +
  STA.w SprMiscA,X : JSR KingDodongo_QueueOpenJaw : BCC .done
  JSR KingDodongo_CheckBombSwallow
  LDA.w SprAction,X : CMP.b #8 : BNE .done
  LDA.w SprTimerA,X : BNE .done
  LDA.b #4 : STA.w SprAction,X : LDA.b #36 : STA.w SprTimerA,X : STZ.w SprMiscF,X
.done
  RTS
}

; -----------------------------------------------------------------------------
; Action 4: Volcanic Curl Tuck & Roll Preload
; -----------------------------------------------------------------------------
KingDodongo_ActCurlTuck:
{
  JSR KingDodongo_SetArmored
  STZ.w SprXSpeed, X
  STZ.w SprYSpeed, X

  ; Telegraph the travel lane before the charge.
  LDA.w SprMiscF, X : BNE .sub_active
    LDA.w !KD_RingDir, X : STA.w SprMiscA, X
    LDA.b #$01 : STA.w SprMiscF, X
  .sub_active
  LDA.w SprTimerA,X : CMP.b #24 : BCC .curl
  BNE + : LDA.b #$21 : JSL Sound_SetSfx2PanLong : +
  JSR KingDodongo_Brace : RTS
.curl
  CMP.b #8 : BNE + : LDA.b #$21 : JSL Sound_SetSfx2PanLong : +

  ; Wait for Curl block -> then show Curl while simultaneously preloading Roll block
  LDA.w SprMiscF, X : CMP.b #$02 : BEQ .preload_roll
    LDA.b #!KD_Blk_Curl : LDY.b #$00 : JSR KingDodongo_QueueBlock
    BCC .done
    LDA.b #!KD_Frm_Curl : STA.w SprFrame, X
    LDA.b #$02 : STA.w SprMiscF, X

  .preload_roll
  LDA.b #!KD_Frm_Curl : STA.w SprFrame, X
  PHX
  LDA.w SprMiscA, X : CMP.b #$04 : BCC + : LDA.b #$00 : +
  TAX : LDA.l KingDodongo_RollBlkForDir, X
  PLX
  LDY.b #$01 ; stream into opposite buf so Curl stays intact on screen!
  JSR KingDodongo_QueueBlock
  BCC .done

  LDA.w SprTimerA, X : BNE .done
    ; Launch Volcanic Roll!
    PHX
    LDA.w SprMiscA, X : CMP.b #$04 : BCC + : LDA.b #$00 : +
    TAX : LDA.l KingDodongo_RollBlkForDir, X
    PLX
    LDY.b #$00 : JSR KingDodongo_QueueBlock ; promotes preloaded roll buf immediately (0 frames!)
    PHX
    LDA.w SprMiscA, X : CMP.b #$04 : BCC + : LDA.b #$00 : +
    TAX : LDA.l KingDodongo_RollFrmForDir, X
    PLX
    STA.w SprFrame, X
    LDA.b #$2A : JSL Sound_SetSfx3PanLong
    LDA.b #!KD_Act_Roll : STA.w SprAction, X
    LDA.w SprHealth,X : CMP.b #21 : LDA.b #$C0 : BCS + : LDA.b #$80 : +
    STA.w SprTimerA, X
  .done
  RTS
}

KingDodongo_RollBlkForDir:
  db !KD_Blk_RollDown, !KD_Blk_RollUp, !KD_Blk_RollSide, !KD_Blk_RollSide
KingDodongo_RollFrmForDir:
  db !KD_Frm_RollDown, !KD_Frm_RollUp, !KD_Frm_RollSideL, !KD_Frm_RollSideR

; -----------------------------------------------------------------------------
; Action 5: Volcanic Armored Roll Charge + Arena Wall Bounce
; -----------------------------------------------------------------------------
KingDodongo_ActRoll:
{
  JSR KingDodongo_SetArmored

  PHX
  LDA.w SprMiscA, X : CMP.b #$04 : BCC + : LDA.b #$00 : +
  TAX : LDA.l KingDodongo_RollBlkForDir, X
  PLX
  LDY.b #$00
  JSR KingDodongo_QueueBlock
  BCS .roll_ready
    STZ.w SprXSpeed, X
    STZ.w SprYSpeed, X
    RTS

  .roll_ready
  PHX
  LDA.w SprMiscA, X : CMP.b #$04 : BCC + : LDA.b #$00 : +
  TAX
  LDA.l KingDodongo_RollFrmForDir, X : STA.b $00
  LDA.l .roll_vx, X : STA.b $01
  LDA.l .roll_vy, X : STA.b $02
  PLX
  LDA.b $00 : STA.w SprFrame, X
  LDA.b $01 : STA.w SprXSpeed, X
  LDA.b $02 : STA.w SprYSpeed, X
  JSL Sprite_MoveLong

  JSL KD_Stampede : BCS .stay_rolling
  JSL KD_FurnaceImpact
  JSR KingDodongo_TurnAtCorner
  LDA.w SprTimerA, X : BNE .stay_rolling
    STZ.w SprXSpeed, X
    STZ.w SprYSpeed, X
    JSR KingDodongo_UpdateFacingTowardLink
    LDA.b #!KD_Act_Walk : STA.w SprAction, X
    LDA.b #$38 : STA.w SprTimerA, X
  .stay_rolling
  RTS

  .roll_vx
    db   0,   0, -60,  60
  .roll_vy
    db  60, -60,   0,   0
}

; Generated DMA strip & multi-OAM frame tables
incsrc "Generated/king_dodongo_data.asm"

KingDodongo_4bppData:
  incbin "../../Data/graphics/bosses/king_dodongo.4bpp"
KingDodongo_4bppDataEnd:
assert KingDodongo_4bppDataEnd == KingDodongo_4bppData+14048, "Expected 14048 B compiled Dodongo art"

KingDodongo_PalData:
  incbin "../../Data/graphics/bosses/king_dodongo.pal"
KingDodongo_PalDataEnd:
assert KingDodongo_PalDataEnd == KingDodongo_PalData+32, "Expected 32 B Volcanic Dodongo palette"

KingDodongo_Bank70End:
assert pc() <= $710000, "KingDodongo Bank $70 overflowed into Bank $71 ($710000)"

pullpc

incsrc "king_dodongo_chamber.asm"

incsrc "king_dodongo_rockfall.asm"

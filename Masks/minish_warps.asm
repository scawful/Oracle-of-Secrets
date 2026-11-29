; =============================================================================
; Minish Door / Crevice Warp Table & Return Stack (Bank $62, Option C Phase 1)
; =============================================================================
; Lives in Bank $62 low half ($628000..$62BFBF), strictly below
; OOSR2_CustomCollisionPtrs ($62BFC0..$62BFEF) and ship_c3_somaria_chest ($62C000).
;
; WRAM Return Context (`MinishReturn_Ctx`, 54 B at $7ED200..$7ED235 in symbols.asm):
;   +0  MinishReturn_Valid         (1B: 0 = empty, 1 = active caller snapshot)
;   +1  MinishReturn_Mode          (1B: saved $10 MODE)
;   +2  MinishReturn_Indoors       (1B: saved $1B INDOORS)
;   +3  MinishReturn_Facing        (1B: saved $2F facing direction)
;   +4  MinishReturn_AreaOrRoom    (2B: $8A&$FF on OW, $A0 on UW)
;   +6  MinishReturn_X             (2B: saved $22)
;   +8  MinishReturn_Y             (2B: saved $20)
;   +10 MinishReturn_ScrollX       (2B: saved $E2)
;   +12 MinishReturn_ScrollY       (2B: saved $E8)
;   +14 MinishReturn_Layer         (1B: saved $EE)
;   +15 MinishReturn_SavedWorld    (1B: saved $7EF3CA)
;   +16 MinishReturn_OwTilemapIdx  (2B: saved $1C -> $7EC142)
;   +18 MinishReturn_OwOffset      (2B: saved $84 -> $7EC14E)
;   +20 MinishReturn_OwBoundsX0    (2B: saved $0618 -> $7EC150)
;   +22 MinishReturn_OwBoundsX1    (2B: saved $061C -> $7EC152)
;   +24 MinishReturn_OwBounds0     (8B: saved $0600..$0606 -> $7EC154..$7EC15A)
;   +32 MinishReturn_OwBounds1     (8B: saved $0610..$0616 -> $7EC15C..$7EC162)
;   +40 MinishReturn_OwBounds2     (8B: saved $0624..$062A -> $7EC16A..$7EC170)
;   +48 MinishReturn_OwMainGfx     (4B: saved $0AA0..$0AA3 -> $7EC164..$7EC167)
;   +52 MinishReturn_ExitHold      (1B: $01 suppresses immediate re-trigger until leaving bbox)
;   +53 MinishReturn_PendingFacing (1B: $FF = none; $00/$02/$04/$06 restored on first OW $09)
;
; MinishDoor_WarpTable format (16 B per entry, $FFFF-terminated):
;   +0  src_mode_flags   (1B: $01=OW, $02=UW, $04=reserved OOSM)
;   +1  src_area_or_room (2B: OW area $0000..$00BF or UW room $0000..$014F)
;   +3  bbox_x_min       (1B: area/room-local Tile8 X min, 0..127)
;   +4  bbox_x_max       (1B: area/room-local Tile8 X max, 0..127, inclusive)
;   +5  bbox_y_min       (1B: area/room-local Tile8 Y min, 0..127)
;   +6  bbox_y_max       (1B: area/room-local Tile8 Y max, 0..127, inclusive)
;   +7  req_dir          (1B: $00=U, $02=D, $04=L, $06=R, $FF=any direction)
;   +8  dest_kind        (1B: 0=OOSR room MODE=$07, 1=pop MinishReturn_Ctx, 2=reserved OOSM MODE=$1C)
;   +9  dest_id          (2B: destination room/area id)
;   +11 dest_x           (2B: dest Link X; $FFFF on dest_kind=1 keeps saved MinishReturn_X)
;   +13 dest_y           (2B: dest Link Y; $FFFF on dest_kind=1 keeps saved MinishReturn_Y)
;   +15 dest_dir         (1B: dest facing; $FF keeps current/saved direction)
; =============================================================================

if not(defined("MINISH_WARPS_DEFINED"))
  !MINISH_WARPS_DEFINED  = 1
endif
!MINISH_WARP_END         = $FFFF
!MINISH_WARP_ENTRY_SIZE  = 16
!MINISH_WARP_SRC_OW      = $01
!MINISH_WARP_SRC_UW      = $02
!MINISH_WARP_SRC_OOSM    = $04
!MINISH_WARP_NORMAL_DOOR = $08  ; fits both normal and Minish Link
!MINISH_WARP_ANY_DIR     = $FF
!MINISH_WARP_DST_OOSR    = $00
!MINISH_WARP_DST_RETURN  = $01
!MINISH_WARP_DST_OOSM    = $02
!MINISH_WARP_USE_SAVED   = $FFFF

pushpc
; Placed strictly at $62A800..$62BFBF, leaving $628000..$62A7FF clear for
; MinishPortal/Shrine of Origins ($62:9704) and stage_shrine_origins ($62:A000+).
org $62A800 ; @manifest-org-bank=$62
MinishWarps_Bank62Start:

macro MinishWarpEntry(src_flags, src_id, tx_min, tx_max, ty_min, ty_max, req_dir, dst_kind, dst_id, dst_x, dst_y, dst_dir)
  db <src_flags> : dw <src_id> : db <tx_min>, <tx_max>, <ty_min>, <ty_max>, <req_dir>, <dst_kind> : dw <dst_id>, <dst_x>, <dst_y> : db <dst_dir>
endmacro

; -----------------------------------------------------------------------------
; MinishWarp_Tick (called once per frame from LinkMain_FrameHook)
; A restored Dream-Root visitor can still use the return passage.
; Entry: M=8, X/Y/DBR preserved.
; -----------------------------------------------------------------------------
MinishWarp_Tick:
{
  PHP
  SEP #$20
  LDA.l $7E0011 : BNE .done
  LDA.l $7E02E4 : BNE .done
  LDA.l $7E005D : BEQ .controlled
  CMP.b #$17 : BNE .done
.controlled
  LDA.l $7E0010 : CMP.b #$07 : BEQ .table_chk
  CMP.b #$09 : BNE .done
  LDA.l MinishReturn_ExitHold : BEQ .check_small
  LDA.l MinishReturn_PendingFacing : BMI .check_small
    STA.l $7E002F
    LDA.b #$FF : STA.l MinishReturn_PendingFacing
.check_small
  LDA.l $7E02B2 : CMP.b #$05 : BEQ .table_chk
  LDA.l $7E008A : CMP.b #$5A : BNE .done
.table_chk
  REP #$20
  LDA.l MinishDoor_WarpTable : CMP.w #!MINISH_WARP_END : BEQ .empty_done
  JSL MinishWarp_CheckAndTrigger
.done
  PLP
  RTL
.empty_done
  SEP #$20
  LDA.b #$00 : STA.l MinishReturn_ExitHold
  BRA .done
}

; -----------------------------------------------------------------------------
; MinishWarp_PushReturnCtx
; Snapshots active Overworld/Underworld location + camera into MinishReturn_Ctx.
; Entry: any M/X, any DBR/DP. Exit: A/X/Y/DBR/P preserved, C=1.
; -----------------------------------------------------------------------------
MinishWarp_PushReturnCtx:
{
  PHP
  PHB : PEA.w $0000 : PLB : PLB
  REP #$30
  PHA : PHX : PHY : PHD
  LDA.w #$0000 : TCD
  SEP #$20
  LDA.b $10 : STA.l MinishReturn_Mode
  LDA.b $1B : STA.l MinishReturn_Indoors
  LDA.b $2F : STA.l MinishReturn_Facing
  LDA.b $EE : STA.l MinishReturn_Layer
  LDA.l $7EF3CA : STA.l MinishReturn_SavedWorld
  REP #$20
  LDA.b $1B : AND.w #$00FF : BEQ + : BRL .uw_src : +
    LDA.b $1C : STA.l MinishReturn_OwTilemapIdx
    LDA.b $84 : STA.l MinishReturn_OwOffset
    LDA.w $0618 : STA.l MinishReturn_OwBoundsX0
    LDA.w $061C : STA.l MinishReturn_OwBoundsX1
    LDA.w $0600 : STA.l MinishReturn_OwBounds0+0
    LDA.w $0602 : STA.l MinishReturn_OwBounds0+2
    LDA.w $0604 : STA.l MinishReturn_OwBounds0+4
    LDA.w $0606 : STA.l MinishReturn_OwBounds0+6
    LDA.w $0610 : STA.l MinishReturn_OwBounds1+0
    LDA.w $0612 : STA.l MinishReturn_OwBounds1+2
    LDA.w $0614 : STA.l MinishReturn_OwBounds1+4
    LDA.w $0616 : STA.l MinishReturn_OwBounds1+6
    LDA.w $0624 : STA.l MinishReturn_OwBounds2+0
    LDA.w $0626 : STA.l MinishReturn_OwBounds2+2
    LDA.w $0628 : STA.l MinishReturn_OwBounds2+4
    LDA.w $062A : STA.l MinishReturn_OwBounds2+6
    LDA.w $0AA0 : STA.l MinishReturn_OwMainGfx+0
    LDA.w $0AA2 : STA.l MinishReturn_OwMainGfx+2
    LDA.b $8A : AND.w #$00FF
    BRA .store_src
.uw_src
  LDA.b $A0
.store_src
  STA.l MinishReturn_AreaOrRoom
  LDA.b $22 : STA.l MinishReturn_X
  LDA.b $20 : STA.l MinishReturn_Y
  LDA.b $E2 : STA.l MinishReturn_ScrollX
  LDA.b $E8 : STA.l MinishReturn_ScrollY
  SEP #$20
  LDA.b #$01 : STA.l MinishReturn_Valid : STA.l MinishReturn_ExitHold
  LDA.b #$FF : STA.l MinishReturn_PendingFacing
  REP #$30
  PLD : PLY : PLX : PLA
  PLB
  PLP
  SEC
  RTL
}

; -----------------------------------------------------------------------------
; MinishWarp_RestoreReturnCtx
; Pops MinishReturn_Ctx and primes either Module08_OverworldLoad ($10=$08)
; or Module07_15_WarpPad ($10=$07, $11=$15) back to the saved caller location.
; Entry: any M/X, any DBR/DP.
; Exit:  A/X/Y/DBR/P preserved; C=1 if valid & popped, C=0 if Valid==0.
; -----------------------------------------------------------------------------
MinishWarp_RestoreReturnCtx:
{
  PHP
  PHB : PEA.w $0000 : PLB : PLB
  REP #$30
  PHA : PHX : PHY : PHD
  LDA.w #$0000 : TCD

  SEP #$20
  LDA.l MinishReturn_Valid : BNE .valid
    REP #$30
    PLD : PLY : PLX : PLA
    PLB
    PLP
    CLC
    RTL

.valid
  LDA.b #$00 : STA.l MinishReturn_Valid
  LDA.b #$01 : STA.l MinishReturn_ExitHold
  LDA.l MinishReturn_SavedWorld : STA.l $7EF3CA
  LDA.l MinishReturn_Facing : STA.b $2F
  LDA.l MinishReturn_Layer : STA.b $EE
  LDA.l MinishReturn_Indoors : STA.b $1B
  REP #$20
  LDA.l MinishReturn_X : STA.b $22
  LDA.l MinishReturn_Y : STA.b $20
  LDA.l MinishReturn_ScrollX : STA.b $E2 : STA.b $E0
  LDA.l MinishReturn_ScrollY : STA.b $E8 : STA.b $E6
  LDA.l MinishReturn_Indoors : AND.w #$00FF : BEQ + : BRL .restore_uw : +

  ; Overworld return: populate full $7EC140-$7EC170 exit cache & $8A/$040A,
  ; set $A0 = #$0151 OW sentinel (ExpandedRooms_CheckSkipExitY skips -$0010),
  ; zero 16-bit $0696/$0698, queue PendingFacing, and trigger Module $08.
  LDA.w #$0151 : STA.b $A0
  LDA.l MinishReturn_AreaOrRoom : AND.w #$00FF
  STA.w $040A
  STA.l $7EC140
  STA.l $7EC14C
  LDA.l MinishReturn_OwTilemapIdx : STA.b $1C : STA.l $7EC142
  LDA.b $E8 : STA.l $7EC144
  LDA.b $E2 : STA.l $7EC146
  LDA.b $20 : STA.l $7EC148
  LDA.b $22 : STA.l $7EC14A
  LDA.l MinishReturn_OwOffset : STA.b $84 : STA.l $7EC14E
  LDA.l MinishReturn_OwBoundsX0 : STA.w $0618 : STA.l $7EC150
  LDA.l MinishReturn_OwBoundsX1 : STA.w $061C : STA.l $7EC152
  LDA.l MinishReturn_OwBounds0+0 : STA.w $0600 : STA.l $7EC154
  LDA.l MinishReturn_OwBounds0+2 : STA.w $0602 : STA.l $7EC156
  LDA.l MinishReturn_OwBounds0+4 : STA.w $0604 : STA.l $7EC158
  LDA.l MinishReturn_OwBounds0+6 : STA.w $0606 : STA.l $7EC15A
  LDA.l MinishReturn_OwBounds1+0 : STA.w $0610 : STA.l $7EC15C
  LDA.l MinishReturn_OwBounds1+2 : STA.w $0612 : STA.l $7EC15E
  LDA.l MinishReturn_OwBounds1+4 : STA.w $0614 : STA.l $7EC160
  LDA.l MinishReturn_OwBounds1+6 : STA.w $0616 : STA.l $7EC162
  LDA.l MinishReturn_OwBounds2+0 : STA.w $0624 : STA.l $7EC16A
  LDA.l MinishReturn_OwBounds2+2 : STA.w $0626 : STA.l $7EC16C
  LDA.l MinishReturn_OwBounds2+4 : STA.w $0628 : STA.l $7EC16E
  LDA.l MinishReturn_OwBounds2+6 : STA.w $062A : STA.l $7EC170
  LDA.l MinishReturn_OwMainGfx+0 : STA.w $0AA0 : STA.l $7EC164
  LDA.l MinishReturn_OwMainGfx+2 : STA.w $0AA2 : STA.l $7EC166
  STZ.w $0696 : STZ.w $0698
  SEP #$20
  LDA.w $040A : STA.b $8A
  STZ.b $8B
  LDA.l MinishReturn_Facing : STA.b $2F : STA.l MinishReturn_PendingFacing
  STZ.w $010A : STZ.w $010B : STZ.w $04AA : STZ.w $04AB
  STZ.b $9B : STZ.b $5D : STZ.b $46 : STZ.b $4D : STZ.b $50 : STZ.b $5E
  STZ.w $02E0 : STZ.b $56
  LDA.b #$08 : STA.b $10
  STZ.b $11 : STZ.b $B0
  BRA .done_ok

.restore_uw
  LDA.l MinishReturn_AreaOrRoom
  STA.b $A0 : STA.b $A2
  LDA.w #$0000
  STA.w $0610 : STA.w $0612 : STA.w $0614 : STA.w $0616
  SEP #$20
  LDA.b #$FF : STA.l MinishReturn_PendingFacing
  STZ.b $5D : STZ.b $46 : STZ.b $4D : STZ.b $50 : STZ.b $5E
  STZ.w $02E0 : STZ.b $56
  LDA.b #$07 : STA.b $10 : STA.w $010C
  LDA.b #$15 : STA.b $11
  STZ.b $B0

.done_ok
  REP #$30
  PLD : PLY : PLX : PLA
  PLB
  PLP
  SEC
  RTL
}

; -----------------------------------------------------------------------------
; MinishWarp_CheckAndTrigger
; Scans MinishDoor_WarpTable when Link is in Minish form (!CurrentMask == #$05).
; Computes area/room-local Tile8 bounds from standing center ($22+8, $20+16).
; Dispatches dest_kind:
;   0 = OOSR room MODE=$07 (pushes MinishReturn_Ctx first)
;   1 = pop MinishReturn_Ctx (with optional $FFFF/$FF override fields)
;   2 = reserved future OOSM MODE=$1C (no-op in Phase 1)
; Entry: any M/X, any DBR/DP.
; Exit:  A/X/Y/DBR/P preserved; C=1 if a warp triggered, C=0 otherwise.
; -----------------------------------------------------------------------------
MinishWarp_CheckAndTrigger:
{
  PHP
  REP #$20
  PHA
  SEP #$20
  LDA.l $7E02B2 : CMP.b #$05 : BEQ .eligible
  ; Normal GBC Link can use the stairs before shrinking or after taking the Pearl.
  CMP.b #$06 : BNE .ineligible
  LDA.l $7E001B : BNE .inside
  LDA.l $7E008A : CMP.b #$5A : BEQ .eligible
  BRA .ineligible
.inside
  LDA.l MinishReturn_Valid : BEQ .ineligible
  REP #$20
  LDA.l $7E00A0 : CMP.w #$014C : BEQ .eligible
.ineligible
    REP #$20
    PLA
    PLP
    CLC
    RTL
.eligible
  REP #$20
  LDA.l MinishDoor_WarpTable : CMP.w #!MINISH_WARP_END : BNE .has_entries
    SEP #$20
    LDA.b #$00 : STA.l MinishReturn_ExitHold
    REP #$20
    PLA
    PLP
    CLC
    RTL
.has_entries
  PHB : PEA.w $0000 : PLB : PLB
  REP #$30
  PHX : PHY : PHD
  LDA.w #$0000 : TCD
  LDA.b $00 : PHA : LDA.b $02 : PHA : LDA.b $04 : PHA : LDA.b $06 : PHA

  LDA.b $1B : AND.w #$00FF : BNE .src_uw
    LDA.w #!MINISH_WARP_SRC_OW : STA.b $00
    LDA.b $8A : AND.w #$00FF : STA.b $02
    LDA.b $22 : CLC : ADC.w #$0008 : LSR #3
    SEC : SBC.w $070C : STA.b $04
    CMP.w #$0080 : BCC +
      JMP .not_found
    +
    LDA.b $20 : CLC : ADC.w #$0010
    SEC : SBC.w $0708
    CMP.w #$0400 : BCC +
      JMP .not_found
    +
    LSR #3 : STA.b $06
    BRA .start_scan

.src_uw
  LDA.w #!MINISH_WARP_SRC_UW : STA.b $00
  LDA.b $A0 : STA.b $02
  AND.w #$000F : ASL #6 : STA.b $04
  LDA.b $22 : CLC : ADC.w #$0008 : LSR #3
  SEC : SBC.b $04 : STA.b $04
  CMP.w #$0040 : BCC +
    JMP .not_found
  +
  LDA.b $A0 : AND.w #$0FF0 : ASL #2 : STA.b $06
  LDA.b $20 : CLC : ADC.w #$0010 : LSR #3
  SEC : SBC.b $06 : STA.b $06
  CMP.w #$0040 : BCC +
    JMP .not_found
  +

.start_scan
  LDX.w #$0000
.scan_loop
  REP #$20
  LDA.l MinishDoor_WarpTable, X : CMP.w #!MINISH_WARP_END : BNE +
    JMP .not_found
  +
  AND.w #$00FF : BIT.b $00 : BEQ .next_entry
  LDA.l MinishDoor_WarpTable+1, X : CMP.b $02 : BNE .next_entry
  SEP #$20
  LDA.w !CurrentMask : CMP.b #$05 : BEQ .check_bounds
  LDA.l MinishDoor_WarpTable, X : BIT.b #!MINISH_WARP_NORMAL_DOOR : BEQ .next_entry
.check_bounds
  LDA.b $04 : CMP.l MinishDoor_WarpTable+3, X : BCC .next_entry
  LDA.l MinishDoor_WarpTable+4, X : CMP.b $04 : BCC .next_entry
  LDA.b $06 : CMP.l MinishDoor_WarpTable+5, X : BCC .next_entry
  LDA.l MinishDoor_WarpTable+6, X : CMP.b $06 : BCC .next_entry

  LDA.l MinishDoor_WarpTable+8, X
  CMP.b #!MINISH_WARP_DST_OOSR : BEQ .active_entry
  CMP.b #!MINISH_WARP_DST_RETURN : BNE .next_entry
    LDA.l MinishReturn_Valid : BEQ .next_entry
.active_entry
  LDA.l MinishReturn_ExitHold : BNE .suppressed_far

  LDA.l MinishDoor_WarpTable+7, X
  CMP.b #!MINISH_WARP_ANY_DIR : BEQ .dir_ok
  CMP.b $2F : BNE .next_entry
.dir_ok
  LDA.l MinishDoor_WarpTable+8, X
  CMP.b #!MINISH_WARP_DST_RETURN : BEQ .trigger_return
  BRA .trigger_oosr

.next_entry
  REP #$20
  TXA : CLC : ADC.w #!MINISH_WARP_ENTRY_SIZE : TAX
  BRA .scan_loop

.suppressed_far
  JMP .suppressed

.trigger_oosr
  JSL MinishWarp_PushReturnCtx
  SEP #$20
  LDA.l MinishDoor_WarpTable+15, X
  CMP.b #!MINISH_WARP_ANY_DIR : BEQ .keep_dir_oosr
    STA.b $2F
.keep_dir_oosr
  LDA.b #$01 : STA.b $1B
  STZ.b $EE
  STZ.b $5D : STZ.b $46 : STZ.b $4D : STZ.b $50 : STZ.b $5E
  STZ.w $02E0 : STZ.b $56
  LDA.b #$07 : STA.b $10 : STA.w $010C
  LDA.b #$15 : STA.b $11
  STZ.b $B0
  REP #$20
  LDA.l MinishDoor_WarpTable+9, X : STA.b $A0 : STA.b $A2
  LDA.l MinishDoor_WarpTable+11, X : STA.b $22
  LDA.l MinishDoor_WarpTable+13, X : STA.b $20
  LDA.w #$0000
  STA.w $0610 : STA.w $0612 : STA.w $0614 : STA.w $0616
  BRA .found

.trigger_return
  JSL MinishWarp_RestoreReturnCtx : BCC .next_entry
  REP #$20
  LDA.l MinishDoor_WarpTable+11, X : CMP.w #!MINISH_WARP_USE_SAVED : BEQ .keep_ret_x
    STA.b $22
    LDA.b $1B : AND.w #$00FF : BNE .keep_ret_x
      LDA.b $22 : STA.l $7EC14A
.keep_ret_x
  LDA.l MinishDoor_WarpTable+13, X : CMP.w #!MINISH_WARP_USE_SAVED : BEQ .keep_ret_y
    STA.b $20
    LDA.b $1B : AND.w #$00FF : BNE .keep_ret_y
      LDA.b $20 : STA.l $7EC148
.keep_ret_y
  SEP #$20
  LDA.l MinishDoor_WarpTable+15, X : CMP.b #!MINISH_WARP_ANY_DIR : BEQ .found
    STA.b $2F
    LDA.b $1B : AND.b #$FF : BNE .found
      LDA.b $2F : STA.l MinishReturn_PendingFacing

.found
  REP #$30
  PLA : STA.b $06 : PLA : STA.b $04 : PLA : STA.b $02 : PLA : STA.b $00
  PLD : PLY : PLX
  PLB
  PLA
  PLP
  SEC
  RTL

.not_found
  SEP #$20
  LDA.b #$00 : STA.l MinishReturn_ExitHold

.suppressed
  REP #$30
  PLA : STA.b $06 : PLA : STA.b $04 : PLA : STA.b $02 : PLA : STA.b $00
  PLD : PLY : PLX
  PLB
  PLA
  PLP
  CLC
  RTL
}

; -----------------------------------------------------------------------------
; MinishWarp_PreserveMaskOnLoad (hook at $028324 replacing JSL Link_CheckIfBunny)
; Strictly gated on !CurrentMask == #$05 ($7E02B2):
;   - When != #$05: passes straight through to vanilla Link_CheckIfBunny ($0FFD22).
;   - When == #$05: clears bunny latches ($02E0/$56), keeps $02B2 == #$05 and
;     $BC == #$39 alive across room transitions, and re-syncs Minish palette.
; Entry: M=8, X=8 (also safe for wider direct test calls).
; -----------------------------------------------------------------------------
MinishWarp_PreserveMaskOnLoad:
{
  PHP
  REP #$20
  PHA
  SEP #$20
  LDA.l $7E02B2 : CMP.b #$05 : BEQ .preserve
    REP #$30
    PHX : PHY : PHB
    PEA.w $0000 : PLB : PLB
    SEP #$30
    JSL $0FFD22 ; Link_CheckIfBunny
    BRA .restore_done
.preserve
  REP #$30
  PHX : PHY : PHB
  PEA.w $0000 : PLB : PLB
  SEP #$30
  LDA.b #$00 : STA.l $7E02E0 : STA.l $7E0056
  LDA.b #$05 : STA.l $7E02B2
  LDA.b #$39 : STA.l $7E00BC
  JSL Palette_ArmorAndGloves
.restore_done
  PLB
  REP #$30
  PLY : PLX
  PLA
  PLP
  RTL
}

; -----------------------------------------------------------------------------
; MinishWarp_PreserveMaskOnLoad_DW (hook at $028515 in Module08_OverworldLoad)
; Replaces LDA.l $7EF357 (Moon Pearl check before DW overworld bunny force).
; When !CurrentMask == #$05: skips bunny force, keeps $02B2=#$05 & $BC=#$39,
; and returns A=$01 (Z=0) so $028519 BNE .dont_become_bunny skips bunny transform.
; -----------------------------------------------------------------------------
MinishWarp_PreserveMaskOnLoad_DW:
{
  PHP
  SEP #$20
  LDA.l $7E02B2 : CMP.b #$05 : BEQ .keep_minish
    PLP
    LDA.l $7EF357
    RTL
.keep_minish
  LDA.b #$00 : STA.l $7E02E0 : STA.l $7E0056
  LDA.b #$05 : STA.l $7E02B2
  LDA.b #$39 : STA.l $7E00BC
  PLP
  LDA.b #$01
  RTL
}

; Bounds use the standing center in local Tile8 units. Up=$00, Down=$02.
; Placed after code so future/test entries expand cleanly toward $62BFC0 without overwriting routines.
MinishDoor_WarpTable:
  ; West foundation of the Yesterwind mill; return on its paved apron.
  %MinishWarpEntry(!MINISH_WARP_SRC_OW,$0063,94,95,14,15,$00,!MINISH_WARP_DST_OOSR,$014B,$16E8,$29A0,$00)
  %MinishWarpEntry(!MINISH_WARP_SRC_UW,$014B,28,31,55,57,$02,!MINISH_WARP_DST_RETURN,0,$FFFF,$FFFF,$02)
  ; Foot of the right-hand stairs. The size-restricted root passage is indoors.
  %MinishWarpEntry(!MINISH_WARP_SRC_OW|!MINISH_WARP_NORMAL_DOOR,$005A,34,35,10,11,$00,!MINISH_WARP_DST_OOSR,$014C,$18E8,$29A0,$00)
  %MinishWarpEntry(!MINISH_WARP_SRC_UW|!MINISH_WARP_NORMAL_DOOR,$014C,28,31,55,57,$02,!MINISH_WARP_DST_RETURN,0,$FFFF,$FFFF,$02)
  ; Forest of Dreams ($58) Option A Canopy Tree-House small door -> Minish house ($014D), Minish-only.
  %MinishWarpEntry(!MINISH_WARP_SRC_OW,$0058,50,51,30,31,$00,!MINISH_WARP_DST_OOSR,$014D,$1A78,$2998,$00)
  %MinishWarpEntry(!MINISH_WARP_SRC_UW,$014D,14,17,54,55,$02,!MINISH_WARP_DST_RETURN,0,$FFFF,$FFFF,$02)
  dw !MINISH_WARP_END

MinishWarps_Bank62End:
assert pc() <= $62BFC0, "Minish warps exceeded Bank $62 range ($62A800-$62BFBF) before OOSR2_CustomCollisionPtrs ($62BFC0)"

; Module06_UnderworldLoad ($028324): replaces JSL Link_CheckIfBunny ($0FFD22).
assert read4($028324) == $0FFD2222 || read1($028324) == $22, "Unexpected Link_CheckIfBunny hook at $028324"
org $028324 ; @hook module=Masks name=MinishWarp_PreserveMaskOnLoad kind=jsl target=MinishWarp_PreserveMaskOnLoad expected_m=8 expected_x=8 protected_size=4
  JSL MinishWarp_PreserveMaskOnLoad
assert pc() == $028328

; Module08_00_LoadProperties ($028515): replaces LDA.l $7EF357 before bunny force.
assert read4($028515) == $7EF357AF || read1($028515) == $22, "Unexpected Pearl check at $028515"
org $028515 ; @hook module=Masks name=MinishWarp_PreserveMaskOnLoad_DW kind=jsl target=MinishWarp_PreserveMaskOnLoad_DW expected_m=8 expected_x=8 protected_size=4
  JSL MinishWarp_PreserveMaskOnLoad_DW
assert pc() == $028519

pullpc

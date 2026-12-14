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
;   +0  src_mode_flags   (1B: $01=OW, $02=UW, $04=reserved OOSM, $08=normal+Minish, $10=req MoonPearl)
;   +1  src_area_or_room (2B: OW area $0000..$00BF or UW room $0000..$014F)
;   +3  bbox_x_min       (1B: area/room-local Tile8 X min, 0..127)
;   +4  bbox_x_max       (1B: area/room-local Tile8 X max, 0..127, inclusive)
;   +5  bbox_y_min       (1B: area/room-local Tile8 Y min, 0..127)
;   +6  bbox_y_max       (1B: area/room-local Tile8 Y max, 0..127, inclusive)
;   +7  req_dir          (1B: $00=U, $02=D, $04=L, $06=R, $FF=any direction)
;   +8  dest_kind        (1B: 0=OOSR MODE=$07, 1=pop MinishReturn_Ctx, 2=reserved OOSM, 3=direct OW MODE=$08)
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
!MINISH_WARP_REQ_PEARL   = $10  ; requires MoonPearl ($7EF357) != 0
!MINISH_WARP_ANY_DIR     = $FF
!MINISH_WARP_DST_OOSR    = $00
!MINISH_WARP_DST_RETURN  = $01
!MINISH_WARP_DST_OOSM    = $02
!MINISH_WARP_DST_OW      = $03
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
  JSL MinishTinyRoom_Tick|$800000
  LDA.l $7E0011 : BNE .done_near
  LDA.l $7E02E4 : BNE .done_near
  LDA.l $7E005D : BEQ .controlled
  CMP.b #$17 : BNE .done_near
.controlled
  LDA.l $7E0010 : CMP.b #$07 : BNE .chk_ow
    LDA.l MinishTinyRoom_Active : BNE .table_chk
    LDA.l $7E02B2 : CMP.b #$05 : BEQ .table_chk
    CMP.b #$06 : BEQ .table_chk
.done_near
    PLP
    RTL
.chk_ow
  CMP.b #$09 : BNE .done
  LDA.l MinishReturn_ExitHold : BEQ .check_small
  LDA.l MinishReturn_PendingFacing : BMI .check_small
    STA.l $7E002F
    LDA.b #$FF : STA.l MinishReturn_PendingFacing
.check_small
  LDA.l $7E02B2 : CMP.b #$05 : BNE .check_gbc
  LDA.l $7E008A : CMP.b #$B3 : BNE .table_chk
  JSL CrescentThieves_CheckBoatStash
  BRA .table_chk
.check_gbc
  CMP.b #$06 : BNE .done
  LDA.l $7E008A : CMP.b #$5A : BEQ .table_chk
  CMP.b #$58 : BNE .done
  LDA.l $7EF357 : BEQ .done
.table_chk
  REP #$20
  LDA.l MinishDoor_WarpTable : CMP.w #!MINISH_WARP_END : BEQ .empty_done
  JSL MinishWarp_CheckAndTrigger|$800000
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
  LDA.b #$80 : STA.b $13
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
  ; Grown by a Minish tiny room: full-size Link still uses that room's Minish holes.
  LDA.l MinishTinyRoom_Active : BNE .eligible
  LDA.l $7E02B2 : CMP.b #$05 : BEQ .eligible
  ; Normal GBC Link ($06) can enter Girl Maku ($5A), use the Pearl-opened Forest
  ; tree-mouth ($58 with MoonPearl != 0), and use Girl Maku's interior exits ($014C).
  CMP.b #$06 : BNE .ineligible
  LDA.l $7E001B : BNE .inside
  LDA.l $7E008A : CMP.b #$5A : BEQ .eligible
  CMP.b #$58 : BNE .ineligible
  LDA.l $7EF357 : BNE .eligible
  BRA .ineligible
.inside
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
  AND.w #$00FF : BIT.b $00 : BNE +
    JMP .next_entry
  +
  LDA.l MinishDoor_WarpTable+1, X : CMP.b $02 : BEQ +
    JMP .next_entry
  +
  SEP #$20
  LDA.l MinishDoor_WarpTable, X
  BIT.b #!MINISH_WARP_REQ_PEARL : BEQ .pearl_ok
    LDA.l $7EF357 : BNE .pearl_ok
      JMP .next_entry
.pearl_ok
  LDA.w !CurrentMask : CMP.b #$05 : BEQ .check_bounds
  LDA.l MinishTinyRoom_Active : BNE .check_bounds ; grown in a Minish tiny room
  LDA.l MinishDoor_WarpTable, X : BIT.b #!MINISH_WARP_NORMAL_DOOR : BNE .check_bounds
    JMP .next_entry
.check_bounds
  ; Outside the box: show the proximity glint (Act 1), then try the next entry.
  LDA.b $04 : CMP.l MinishDoor_WarpTable+3, X : BCC .miss_bbox
  LDA.l MinishDoor_WarpTable+4, X : CMP.b $04 : BCC .miss_bbox
  LDA.b $06 : CMP.l MinishDoor_WarpTable+5, X : BCC .miss_bbox
  LDA.l MinishDoor_WarpTable+6, X : CMP.b $06 : BCC .miss_bbox
  BRA .inside_bbox

.miss_bbox
  JSR MinishWarp_CheckProximityGlint
  BRA .next_entry

.inside_bbox
  LDA.l MinishDoor_WarpTable+8, X
  CMP.b #!MINISH_WARP_DST_OOSR : BEQ .active_entry
  CMP.b #!MINISH_WARP_DST_OW : BEQ .active_entry
  CMP.b #!MINISH_WARP_DST_RETURN : BNE .next_entry
    LDA.l MinishReturn_Valid : BEQ .next_entry
.active_entry
  LDA.l MinishReturn_ExitHold : BNE .suppressed_far

  LDA.l MinishDoor_WarpTable+7, X
  CMP.b #!MINISH_WARP_ANY_DIR : BEQ .dir_ok
  CMP.b $2F : BNE .next_entry
.dir_ok
  LDA.l MinishDoor_WarpTable+8, X
  CMP.b #!MINISH_WARP_DST_RETURN : BNE +
    JMP .trigger_return
  +
  CMP.b #!MINISH_WARP_DST_OW : BNE +
    JMP .trigger_ow
  +
  BRA .trigger_oosr

.next_entry
  REP #$20
  TXA : CLC : ADC.w #!MINISH_WARP_ENTRY_SIZE : TAX
  BRL .scan_loop

.suppressed_far
  JMP .suppressed

.trigger_oosr
  JSL MinishWarp_PushReturnCtx
  SEP #$20
  LDA.b #$2B : STA.l $7E012F ; SFX3.$2B crisp Minish transporting warp chime
  LDA.l MinishDoor_WarpTable+15, X
  CMP.b #!MINISH_WARP_ANY_DIR : BEQ .keep_dir_oosr
    STA.b $2F
.keep_dir_oosr
  LDA.b $1B : BNE .oosr_from_uw
  ; Overworld -> OOSR room: route through Module06_UnderworldLoad ($10=$06) with
  ; forced blank ($13=$80) so PPU/VRAM/tilesets/palettes/sprites initialize cleanly.
  ; MinishWarp_ApplyOosrEntrance ($028264) consumes MinishOosr_Pending before room draw.
  LDA.b $2F : STA.l MinishOosr_Dir
  LDA.b #$01 : STA.l MinishOosr_Pending
  STA.b $1B : STA.w $010A        ; indoors=1, skip OW exit recache (ReturnCtx saved)
  STA.w $010E                    ; clean house EntranceData[$01] defaults
  STZ.w $010F
  STZ.w $04AA : STZ.w $04AB      ; select EntranceData, not SpawnPointData
  STZ.b $EE : STZ.b $9B
  STZ.b $5D : STZ.b $46 : STZ.b $4D : STZ.b $50 : STZ.b $5E
  STZ.w $03F0 : STZ.b $3A
  STZ.w $0300 : STZ.w $0301 : STZ.w $037A : STZ.w $03EF
  STZ.w $02E0 : STZ.b $56
  LDA.b #$80 : STA.b $13
  LDA.b #$06 : STA.b $10
  STZ.b $11 : STZ.b $B0
  REP #$20
  LDA.l MinishDoor_WarpTable+9, X  : STA.l MinishOosr_Room : STA.b $A0 : STA.b $A2
  LDA.l MinishDoor_WarpTable+11, X : STA.l MinishOosr_X    : STA.b $22
  LDA.l MinishDoor_WarpTable+13, X : STA.l MinishOosr_Y    : STA.b $20
  BRL .found

.oosr_from_uw
  ; The $4B passages reload the same room. Save its live flags just as an
  ; ordinary warp pad does, so a collected pot key stays collected.
  ; $5B (pot key at (10,37)) has no door or stair: its passage to $3B is
  ; the only way out, so it saves the same way.
  REP #$20
  LDA.b $A0 : CMP.w #$005B : BEQ .save_uw_flags
  CMP.w #$004B : BNE .uw_flags_ready
  CMP.l MinishDoor_WarpTable+9, X : BNE .uw_flags_ready
  .save_uw_flags
    PHX                            ; preserve the 16-bit warp-table offset
    SEP #$30
    JSL $02B929                    ; Underworld_FlagRoomData_Quadrants
    REP #$10 : PLX
.uw_flags_ready
  SEP #$20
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
  ; Sync quadrant ($A9/$AA), camera bounds ($0600..$060F), and initial scroll
  ; ($E0/$E2/$E6/$E8 + $011E..$0124) for Module07_15 so UW->UW warps into
  ; another quadrant or room (e.g. $4B NW<->NE<->SE, $3B NE<->$5B) frame the
  ; destination instead of staying locked on the caller's quadrant.
  LDA.b $A0 : AND.w #$000F : ASL A
  SEP #$20
  STA.b $00                         ; BX = (room & $0F) << 1
  REP #$20
  LDA.b $A0 : AND.w #$0FF0 : LSR #3
  SEP #$20
  STA.b $01                         ; BY = (room & $FF0) >> 3
  LDA.b $23 : AND.b #$01 : STA.b $A9 : STA.b $02
  LDA.b $21 : AND.b #$01 : STA.b $03 : ASL A : STA.b $AA
  STZ.w $0600 : STZ.w $0602
  LDA.b #$10 : STA.w $0604 : STA.w $0606
  STZ.w $0608 : STZ.w $060A : STZ.w $060C : STZ.w $060E
  LDA.b $01 : STA.w $0603
  CLC : ADC.b #$01 : STA.w $0607
  LDA.b $01 : CLC : ADC.b $03 : STA.w $0601 : STA.w $0605
  LDA.b $00 : STA.w $060B
  CLC : ADC.b #$01 : STA.w $060F
  LDA.b $00 : CLC : ADC.b $02 : STA.w $0609 : STA.w $060D
  STZ.b $A6 : STZ.b $A7
  REP #$20
  LDA.w $0608 : STA.b $E2 : STA.b $E0 : STA.w $011E : STA.w $0120
  AND.w #$01FF : CLC : ADC.w #$007F : STA.w $061C
  INC A : INC A : STA.w $061E
  LDA.b $20 : SEC : SBC.w #$0068 : BCC .uw_sy_lo
  CMP.w $0600 : BCC .uw_sy_lo
  CMP.w $0604 : BCC .uw_sy_ok
  LDA.w $0604 : BRA .uw_sy_ok
.uw_sy_lo
  LDA.w $0600
.uw_sy_ok
  STA.b $E8 : STA.b $E6 : STA.w $0122 : STA.w $0124
  AND.w #$01FF : CLC : ADC.w #$0077 : STA.w $0618
  INC A : INC A : STA.w $061A
  LDA.w #$0000
  STA.w $0610 : STA.w $0612 : STA.w $0614 : STA.w $0616
  BRA .found

.trigger_return
  JSL MinishWarp_RestoreReturnCtx : BCS +
    JMP .next_entry
  +
  SEP #$20
  LDA.b #$2B : STA.l $7E012F ; SFX3.$2B crisp Minish return warp chime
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

; Direct UW -> OW area warp (!MINISH_WARP_DST_OW).
; Synthesizes full $32-byte $7EC140-$7EC171 exit cache via NewOverworld_SetCameraBounds
; with $A0 = #$0151 OW sentinel, clears MinishReturn_Valid, sets ExitHold & PendingFacing,
; and launches Module $08 with SFX3.$2B.
.trigger_ow
  REP #$30
  LDA.l MinishDoor_WarpTable+9, X : AND.w #$00FF : STA.b $8A : STA.w $040A
  LDA.l MinishDoor_WarpTable+11, X : STA.b $22 : STA.b $04
  LDA.l MinishDoor_WarpTable+13, X : STA.b $20 : STA.b $02
  LDA.l MinishDoor_WarpTable+15, X : AND.w #$00FF : STA.b $06
  SEP #$10
  JSL NewOverworld_SetCameraBounds ; M=16, X=8 -> populates $0600..$0607, $0610..$0617
  REP #$30
  LDA.w #$0151 : STA.b $A0
  LDA.b $8A : AND.w #$00FF
  STA.l $7EC140 : STA.l $7EC14C
  LDA.w #$0016 : STA.b $1C : STA.l $7EC142
  LDA.b $02 : STA.l $7EC148
  LDA.b $04 : STA.l $7EC14A
  LDA.b $02 : CLC : ADC.w #$001F : STA.w $0618 : STA.l $7EC150
  LDA.b $04 : CLC : ADC.w #$0007 : STA.w $061C : STA.l $7EC152
  ; ScrollY = clamp(LinkY - $0050, $0600, $0602) -> $E8/$E6/$7EC144/$00
  LDA.b $02 : SEC : SBC.w #$0050 : BCC .ow_sy_lo
  CMP.w $0600 : BCC .ow_sy_lo
  CMP.w $0602 : BCC .ow_sy_ok
  LDA.w $0602 : BRA .ow_sy_ok
.ow_sy_lo
  LDA.w $0600
.ow_sy_ok
  STA.b $E8 : STA.b $E6 : STA.l $7EC144 : STA.b $00
  ; ScrollX = clamp(LinkX - $0078, $0604, $0606) -> $E2/$E0/$7EC146/$02
  LDA.b $04 : SEC : SBC.w #$0078 : BCC .ow_sx_lo
  CMP.w $0604 : BCC .ow_sx_lo
  CMP.w $0606 : BCC .ow_sx_ok
  LDA.w $0606 : BRA .ow_sx_ok
.ow_sx_lo
  LDA.w $0604
.ow_sx_ok
  STA.b $E2 : STA.b $E0 : STA.l $7EC146 : STA.b $02
  ; TilemapOrigin ($84/$7EC14E) = (((ScrollY - $0600) & $FFF0) << 3) | (((ScrollX - $0604) & $FFF0) >> 3)
  LDA.b $00 : SEC : SBC.w $0600 : AND.w #$FFF0 : ASL #3 : STA.b $00
  LDA.b $02 : SEC : SBC.w $0604 : AND.w #$FFF0 : LSR #3 : ORA.b $00
  STA.b $84 : STA.l $7EC14E
  ; Copy camera bounds $0600..$0606 & $0610..$0616 into $7EC154..$7EC162
  LDA.w $0600 : STA.l $7EC154
  LDA.w $0602 : STA.l $7EC156
  LDA.w $0604 : STA.l $7EC158
  LDA.w $0606 : STA.l $7EC15A
  LDA.w $0610 : STA.l $7EC15C
  LDA.w $0612 : STA.l $7EC15E
  LDA.w $0614 : STA.l $7EC160
  LDA.w $0616 : STA.l $7EC162
  ; SavedWorld ($7EF3CA) & GFX cache ($0AA0..$0AA3 / $7EC164..$7EC167)
  SEP #$20
  LDA.b $8A : CMP.b #$40 : BCC .ow_lw
  CMP.b #$80 : BCS .ow_lw
    LDA.b #$40 : STA.l $7EF3CA
    REP #$20 : LDA.w #$2100 : BRA .ow_gfx
.ow_lw
  LDA.b #$00 : STA.l $7EF3CA
  REP #$20 : LDA.w #$2000
.ow_gfx
  STA.w $0AA0 : STA.l $7EC164
  LDA.w #$0000 : STA.w $0AA2 : STA.l $7EC166
  STA.l $7EC168
  STA.w $0624 : STA.l $7EC16A
  STA.w $0626 : STA.l $7EC16C
  STA.w $0628 : STA.l $7EC16E
  STA.w $062A : STA.l $7EC170
  STZ.w $0696 : STZ.w $0698
  SEP #$20
  LDA.b #$00 : STA.l MinishReturn_Valid
  LDA.b #$01 : STA.l MinishReturn_ExitHold
  LDA.b $06 : CMP.b #!MINISH_WARP_ANY_DIR : BEQ .ow_keep_dir
    STA.b $2F
.ow_keep_dir
  LDA.b $2F : STA.l MinishReturn_PendingFacing
  STZ.b $1B : STZ.b $EE
  STZ.w $010A : STZ.w $010B : STZ.w $04AA : STZ.w $04AB
  STZ.b $9B : STZ.b $5D : STZ.b $46 : STZ.b $4D : STZ.b $50 : STZ.b $5E
  STZ.w $02E0 : STZ.b $56
  LDA.b #$2B : STA.l $7E012F ; SFX3.$2B crisp transporting warp chime
  LDA.b #$80 : STA.b $13
  LDA.b #$08 : STA.b $10
  STZ.b $11 : STZ.b $B0
  JMP .found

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

; Transporting doorway visual cue (called from MinishWarp_CheckAndTrigger with
; M=8, X=16, DBR=$00, DP=$0000, X = warp table offset).
; Emits a subtle periodic sparkle glint (every 32 frames) when Minish Link is
; within <= 4 Tile8s (32 px) of an active doorway so recessed transporting
; walls read distinctly from $65 same-room pass-through seams.
MinishWarp_CheckProximityGlint:
{
  LDA.b $1A : AND.b #$1F : BNE .done
  LDA.l MinishDoor_WarpTable+8, X
  CMP.b #!MINISH_WARP_DST_OOSR : BEQ .near_dist
  CMP.b #!MINISH_WARP_DST_RETURN : BNE .done
    LDA.l MinishReturn_Valid : BEQ .done
.near_dist
  LDA.l MinishDoor_WarpTable+3, X : SEC : SBC.b #$04 : BCS + : LDA.b #$00 : +
  CMP.b $04 : BEQ + : BCS .done : +
  LDA.l MinishDoor_WarpTable+4, X : CLC : ADC.b #$04 : BCC + : LDA.b #$FF : +
  CMP.b $04 : BCC .done
  LDA.l MinishDoor_WarpTable+5, X : SEC : SBC.b #$04 : BCS + : LDA.b #$00 : +
  CMP.b $06 : BEQ + : BCS .done : +
  LDA.l MinishDoor_WarpTable+6, X : CLC : ADC.b #$04 : BCC + : LDA.b #$FF : +
  CMP.b $06 : BCC .done
  ; AncillaAdd_SwordSwingSparkle takes A = ancilla ID, Y = last slot, and
  ; overwrites $00-$03 (the scan's source mask and area). Without the LDA the
  ; stale bbox byte became the ancilla type ($72 on $58 -> wild JMP, freeze).
  PHX : PHY
  REP #$20
  LDA.b $00 : PHA
  LDA.b $02 : PHA
  SEP #$30
  LDY.b #$04 : LDA.b #$26
  JSL $0993C2 ; Minish doorway proximity sparkle glint
  REP #$30
  PLA : STA.b $02
  PLA : STA.b $00
  SEP #$20
  PLY : PLX
.done
  RTS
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

; -----------------------------------------------------------------------------
; MinishWarp_ApplyOosrEntrance (hook at $028264 in Module06_UnderworldLoad)
; Replaces `STZ.w $045A : STZ.w $0458` (6 bytes: 9C 5A 04 9C 58 04) immediately
; before Underworld_LoadAndDrawRoom ($02826A).
; When MinishOosr_Pending == 0: replays STZ $045A / STZ $0458 and returns.
; When MinishOosr_Pending != 0: clears MinishOosr_Pending and overrides room ID,
; Link coords/facing, quadrant ($A9/$AA), camera bounds ($0600..$060F), scroll
; controllers ($A6/$A7), initial camera scroll ($E2/$E0/$011E/$0120,
; $E8/$E6/$0122/$0124), camera triggers ($0618..$061E), room main GFX ($0AA1),
; and cave/house defaults ($040C=$FF, $A4=$00, $6C=$00, $EE=$00, $0132=$FF).
; Entry/Exit: M=8, X=8, DBR/DP/A/X/Y preserved (safe for wide test calls).
; -----------------------------------------------------------------------------
MinishWarp_ApplyOosrEntrance:
{
  PHP
  SEP #$20
  LDA.l MinishOosr_Pending : BNE .apply
    STZ.w $045A : STZ.w $0458
    PLP
    RTL
.apply
  LDA.b #$00 : STA.l MinishOosr_Pending
  PHB : PEA.w $0000 : PLB : PLB
  REP #$30
  PHA : PHX : PHY : PHD
  LDA.w #$0000 : TCD
  LDA.b $00 : PHA : LDA.b $02 : PHA : LDA.b $04 : PHA : LDA.b $06 : PHA

  ; 1) Room ID, Link XY, and house/cave word defaults
  LDA.l MinishOosr_Room : STA.b $A0 : STA.b $A2 : STA.w $048E
  LDA.l MinishOosr_X    : STA.b $22
  LDA.l MinishOosr_Y    : STA.b $20
  LDA.w #$01F8 : STA.b $EC
  STZ.w $0696 : STZ.w $0698
  LDA.w #$0000 : STA.w $0610 : STA.w $0614
  LDA.w #$0110 : STA.w $0612
  LDA.w #$0100 : STA.w $0616

  ; 2) BX = (room & $0F) << 1 ($00), BY = (room & $FF0) >> 3 ($01)
  LDA.b $A0 : AND.w #$000F : ASL A
  SEP #$20
  STA.b $00
  REP #$20
  LDA.b $A0 : AND.w #$0FF0 : LSR #3
  SEP #$20
  STA.b $01

  ; 3) Quadrant: qx = ($23 & 1) -> $A9/$02, qy = ($21 & 1) -> $03, $AA = qy << 1
  LDA.b $23 : AND.b #$01 : STA.b $A9 : STA.b $02
  LDA.b $21 : AND.b #$01 : STA.b $03 : ASL A : STA.b $AA

  ; 4) Camera scroll boundaries $0600..$060F (exact EntranceData layout)
  STZ.w $0600 : STZ.w $0602
  LDA.b #$10 : STA.w $0604 : STA.w $0606
  STZ.w $0608 : STZ.w $060A : STZ.w $060C : STZ.w $060E
  LDA.b $01 : STA.w $0603
  CLC : ADC.b #$01 : STA.w $0607
  LDA.b $01 : CLC : ADC.b $03
  STA.w $0601 : STA.w $0605
  LDA.b $00 : STA.w $060B
  CLC : ADC.b #$01 : STA.w $060F
  LDA.b $00 : CLC : ADC.b $02
  STA.w $0609 : STA.w $060D

  ; 5) Cave/house byte defaults, facing, default main GFX ($03), scroll controllers
  LDA.l MinishOosr_Dir : STA.b $2F
  LDA.b #$FF : STA.w $040C : STA.w $0132
  STZ.b $A4 : STZ.b $6C : STZ.b $EE : STZ.w $0476
  STZ.b $A6 : STZ.b $A7
  LDA.b #$03 : STA.w $0AA1

  ; 6) For OOSR v2 rooms ($0140..$014F), load room header blockset -> $0AA1
  ;    and check object stream layout byte for horizontal wide scroll ($A6=$02)
  REP #$20
  LDA.b $A0 : CMP.w #$0140 : BCC .check_center_x
  CMP.w #$0150 : BCS .check_center_x
    SEC : SBC.w #$0140
    STA.b $04
    ASL A : TAX
    LDA.l ExpandedRooms_ExtHeaderPtrs, X
    CMP.w #$8000 : BCC .check_obj_layout
      TAX
      SEP #$20
      LDA.l $220002, X : STA.w $0AA1
      REP #$20
.check_obj_layout
    LDA.b $04 : ASL A : CLC : ADC.b $04 : TAX
    LDA.l ExpandedRooms_ExtObjPtrs, X   : STA.b $04
    LDA.l ExpandedRooms_ExtObjPtrs+1, X : STA.b $05
    SEP #$20
    LDA.b $06 : BPL .check_center_x
    LDY.w #$0001
    LDA.b [$04], Y
    AND.b #$1C : ORA.b $AA : ORA.b $A9
    REP #$20 : AND.w #$00FF : TAX : SEP #$20
    LDA.b $A9 : BEQ .hmask_l
      LDA.b #$02 : BRA .hmask_chk
.hmask_l
    LDA.b #$01
.hmask_chk
    AND.l $02B5AC, X
    BNE .check_center_x
      LDA.b #$02 : STA.b $A6

.check_center_x
  ; Center-straddling spawns (local X in [$00A0, $015F]) enable wide X scroll
  REP #$20
  LDA.b $22 : AND.w #$01FF
  CMP.w #$00A0 : BCC .compute_scroll
  CMP.w #$0160 : BCS .compute_scroll
    SEP #$20
    LDA.b #$02 : STA.b $A6
    REP #$20

.compute_scroll
  ; 7) Initial scroll Y = clamp(LinkY - $0068, $0600, $0604)
  LDA.b $20 : SEC : SBC.w #$0068 : BCC .sy_lo
  CMP.w $0600 : BCC .sy_lo
  CMP.w $0604 : BCC .sy_ok
  LDA.w $0604 : BRA .sy_ok
.sy_lo
  LDA.w $0600
.sy_ok
  STA.b $E8 : STA.b $E6 : STA.w $0122 : STA.w $0124
  AND.w #$01FF : CLC : ADC.w #$0077 : STA.w $0618
  INC A : INC A : STA.w $061A

  ; 8) Initial scroll X: $0608 if single-quad ($A6==0), else clamp(LinkX - $0078, $060A, $060E)
  LDA.b $A6 : AND.w #$00FF : BNE .sx_wide
    LDA.w $0608 : BRA .sx_ok
.sx_wide
  LDA.b $22 : SEC : SBC.w #$0078 : BCC .sx_lo
  CMP.w $060A : BCC .sx_lo
  CMP.w $060E : BCC .sx_ok
  LDA.w $060E : BRA .sx_ok
.sx_lo
  LDA.w $060A
.sx_ok
  STA.b $E2 : STA.b $E0 : STA.w $011E : STA.w $0120
  AND.w #$01FF : CLC : ADC.w #$007F : STA.w $061C
  INC A : INC A : STA.w $061E

  ; Replay replaced STZ.w $045A : STZ.w $0458
  SEP #$20
  STZ.w $045A : STZ.w $0458

  REP #$30
  PLA : STA.b $06 : PLA : STA.b $04 : PLA : STA.b $02 : PLA : STA.b $00
  PLD : PLY : PLX : PLA
  PLB
  PLP
  RTL
}

; Bounds use the standing center in local Tile8 units. Up=$00, Down=$02.
; Placed after code so future/test entries expand cleanly toward $62BFC0 without overwriting routines.
MinishDoor_WarpTable:
  ; West foundation of the Yesterwind mill; return on its paved apron.
  %MinishWarpEntry(!MINISH_WARP_SRC_OW,$0063,94,95,14,15,$00,!MINISH_WARP_DST_OOSR,$014B,$16E8,$29A0,$00)
  %MinishWarpEntry(!MINISH_WARP_SRC_UW,$014B,28,31,55,57,$02,!MINISH_WARP_DST_RETURN,0,$FFFF,$FFFF,$02)
  ; Girl Maku ($5A) right-hand stair <-> Girl Maku interior ($014C) south C4 arch.
  ; South C4 arch always returns to $5A stair foot ($0510, $0640) via DST_OW even if entered from north Forest mouth.
  %MinishWarpEntry(!MINISH_WARP_SRC_OW|!MINISH_WARP_NORMAL_DOOR,$005A,34,35,10,11,$00,!MINISH_WARP_DST_OOSR,$014C,$18E8,$29A0,$00)
  %MinishWarpEntry(!MINISH_WARP_SRC_UW|!MINISH_WARP_NORMAL_DOOR,$014C,28,31,55,57,$02,!MINISH_WARP_DST_OW,$005A,$0510,$0640,$02)
  ; Girl Maku ($014C) Moon-Pearl-opened north tree-mouth <-> Forest of Dreams ($58/$60) tree-mouth (24,54).
  %MinishWarpEntry(!MINISH_WARP_SRC_UW|!MINISH_WARP_NORMAL_DOOR|!MINISH_WARP_REQ_PEARL,$014C,29,30,39,41,$00,!MINISH_WARP_DST_OW,$0058,$0180,$0960,$02)
  %MinishWarpEntry(!MINISH_WARP_SRC_OW|!MINISH_WARP_NORMAL_DOOR|!MINISH_WARP_REQ_PEARL,$0058,48,49,109,110,$00,!MINISH_WARP_DST_OOSR,$014C,$18E8,$2940,$02)
  ; Forest of Dreams ($58) Option A Canopy Tree-House small door -> Minish house ($014D), Minish-only.
  %MinishWarpEntry(!MINISH_WARP_SRC_OW,$0058,50,51,30,31,$00,!MINISH_WARP_DST_OOSR,$014D,$1A78,$2998,$00)
  %MinishWarpEntry(!MINISH_WARP_SRC_UW,$014D,14,17,54,55,$02,!MINISH_WARP_DST_RETURN,0,$FFFF,$FFFF,$02)
  ; Toadstool Woods ($21 / parent $18) SE lakeside golden-tree root crevice (54,143) <-> Minish Village Lake ($95) <-> Minish house ($014D).
  ; Gated until $95 is staged in the editable ROM (otherwise the root warps into the vanilla overlay screen).
  if !ENABLE_MINISH_WORLD_CONTENT == 1
  %MinishWarpEntry(!MINISH_WARP_SRC_OW,$0018,108,109,94,95,$00,!MINISH_WARP_DST_OW,$0095,$0A98,$0420,$02)
  %MinishWarpEntry(!MINISH_WARP_SRC_OW,$0095,18,21,0,1,$00,!MINISH_WARP_DST_OW,$0018,$0360,$0908,$02)
  %MinishWarpEntry(!MINISH_WARP_SRC_OW,$0095,40,43,19,20,$00,!MINISH_WARP_DST_OOSR,$014D,$1A78,$2998,$00)
  endif
  ; Mushroom Grotto (D1) v4 Minish wall arches (OOSO $013/$014, drawn from expanded_object_placements.asm).
  ; Link lands on plain floor 2+ tiles clear of each hole (decisions.org 2026-11-30, v4).
  ; $4B Lamp room (NW) east-wall arch (x25-26, rows 17-18) <-> NE west-wall arch (x38-39, rows 17-18).
  %MinishWarpEntry(!MINISH_WARP_SRC_UW,$004B,25,26,17,18,$06,!MINISH_WARP_DST_OOSR,$004B,$1740,$0880,$06)
  ; NE -> NW lands at x=184 (cols 23-24, east of the shrink pot); x=168 put Minish Link inside the pot (cols 19-22) = stuck.
  %MinishWarpEntry(!MINISH_WARP_SRC_UW,$004B,38,39,17,18,$04,!MINISH_WARP_DST_OOSR,$004B,$16B8,$0880,$04)
  ; $4B NE -> SE Magic Mushroom chamber, and back (Link is full size in the chamber, so the way back fits both).
  %MinishWarpEntry(!MINISH_WARP_SRC_UW,$004B,46,49,25,26,$02,!MINISH_WARP_DST_OOSR,$004B,$1770,$0938,$02)
  ; Lands at y=184 (feet in the open row 24 below the NE centre block; y=176 put the feet in solid row 23 = softlock).
  %MinishWarpEntry(!MINISH_WARP_SRC_UW|!MINISH_WARP_NORMAL_DOOR,$004B,46,49,39,40,$00,!MINISH_WARP_DST_OOSR,$004B,$1770,$08B8,$00)
  ; $3B NE roots -> Giant Helmet ChuChu arena in its own room $5B (east hall, lands at x47 y52 facing up).
  ; The UW->UW warp blacks out and loads $5B, so the arena can load its own props sheet. Walking down
  ; into the arena's bottom wall (x46-49, rows 56-58; full-size feet stop at ty=56 against row 57 arch)
  ; returns to $3B NE above the roots.
  %MinishWarpEntry(!MINISH_WARP_SRC_UW,$003B,46,49,25,26,$02,!MINISH_WARP_DST_OOSR,$005B,$1770,$0B90,$00)
  %MinishWarpEntry(!MINISH_WARP_SRC_UW|!MINISH_WARP_NORMAL_DOOR,$005B,46,49,56,58,$02,!MINISH_WARP_DST_OOSR,$003B,$1770,$06B0,$00)
  dw !MINISH_WARP_END

incsrc "Masks/minish_tiny_room.asm"

MinishWarps_Bank62End:
assert pc() <= $62BFC0, "Minish warps exceeded Bank $62 range ($62A800-$62BFBF) before OOSR2_CustomCollisionPtrs ($62BFC0)"

; Module06_UnderworldLoad ($028264): replaces STZ.w $045A : STZ.w $0458 (6 bytes).
assert read4($028264) == $9C045A9C || read1($028264) == $22, "Unexpected Module06 hook site at $028264"
assert read2($028268) == $0458 || read1($028264) == $22, "Unexpected Module06 hook tail at $028268"
org $028264 ; @hook module=Masks name=MinishWarp_ApplyOosrEntrance kind=jsl target=MinishWarp_ApplyOosrEntrance expected_m=8 expected_x=8 protected_size=6
  JSL MinishWarp_ApplyOosrEntrance
  NOP #2
assert pc() == $02826A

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

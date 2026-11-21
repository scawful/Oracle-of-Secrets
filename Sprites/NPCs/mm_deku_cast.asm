; ==============================================================================
; Majora's Mask Deku Royal Cast ($A0 Subtypes $03-$05) — Bank $65 Resident Module
; ==============================================================================
; Provides 15-color 4BPP Slot-1 ($5400-$57FF, CHR $40-$7F) NPCs without altering
; vanilla Deku Sheet 0x33 ($A6/$BE/$B0) used by Subtypes $00-$02 (Withering
; Scrub, Tail Palace Butler, Tail Palace Princess, and OW $2E/$2F peacetime):
;
;   Subtype $03 (!Sub_DekuScrub_King)          — MM Deku King (24x32, 2 frames)
;   Subtype $04 (!Sub_DekuScrub_PalaceGuard)   — MM Deku Palace Guard (16x24)
;   Subtype $05 (!Sub_DekuScrub_SwampExplorer) — MM Swamp Explorer Scrub (16x24)
;
; HARDWARE & BANK $65 INVARIANTS:
;   - Banks $64-$67 DO NOT mirror low WRAM ($0000-$1FFF) or $21xx/$42xx/$43xx!
;   - NEVER execute PHK : PLB in Bank $65! Every long entrypoint pushes caller
;     DBR, loads DBR = $00 via PEA.w $0000 : PLB : PLB, and exits with PLB.
;   - ALL Bank $65 ROM table/palette reads MUST use 24-bit .l addressing!
;   - Slot-1 NMI DMA streams strictly to OBJ Page 1 Slot 1 ($5400-$57FF, CHR
;     $40-$7F) in 8 stages of 256 B/f, restoring $4304=#$7E and $4302=$0ADC.
;     Zero conflict with $5800+ Deku Flower ($77) & Deku Baba ($86).
; ==============================================================================

!MM_DEKU_CAST_DEFINED    = 1
!MM_DEKU_CAST_NMI_UPLOAD = 1

if not(defined("MM_DEKU_WRAM_DEFINED"))
  !MM_DEKU_WRAM_DEFINED = 1
  MmDeku_VramState      = $7F57B7
  MmDeku_LastArea       = $7F57B8
  MmDeku_LastInd        = $7F57B9
  MmDeku_PalSynced      = $7F57BA
  MmDeku_PalInd         = $7F57BB
  MmDeku_PalHour        = $7F57BC
endif

; Placeholder dialogue message IDs (0 story text committed in git; cleanly swappable).
!MMDekuMsg_King         = $01B9
!MMDekuMsg_Guard        = $01BA
!MMDekuMsg_Explorer     = $00AD

pushpc
org $658000 ; @manifest-org-bank=$65

MmDekuCast_BankStart:

; ------------------------------------------------------------------------------
; 1. Slot-1 NMI Uploader Tail (chained after WaywardNpc_NmiUpload -> GoronCast)
; ------------------------------------------------------------------------------
; Entry ABI: registers & flags unpushed; preserves A, X, Y, P, DBR cleanly.
; Streams 1 of 8 x 256 B stages into VRAM $5400-$57FF during gameplay NMI
; ($10 in {$07, $09, $0B}) when MmDeku_VramState is in $80..$87.
; ------------------------------------------------------------------------------
MmDeku_NmiUpload:
{
  PHP
  REP #$30
  PHA : PHX : PHY
  SEP #$20
  LDA.l MmDeku_VramState : BPL .fast_exit

  LDA.b $10
  CMP.b #$07 : BEQ .mod_ok
  CMP.b #$09 : BEQ .mod_ok
  CMP.b #$0B : BEQ .mod_ok
.fast_exit
  REP #$30
  PLY : PLX : PLA
  PLP
  RTL

.mod_ok
if defined("HYLIAN_GUARD_WRAM_DEFINED")
  LDA.b #$00 : STA.l HylianGuard_VramState
endif
if defined("WAYWARD_WRAM_DEFINED")
  LDA.b #$00 : STA.l WaywardNpc_VramState
endif
if defined("GORON_CAST_WRAM_DEFINED")
  LDA.b #$00 : STA.l GoronCast_VramState
endif

  PHB : PEA.w $0000 : PLB : PLB ; Bank $65 invariant: force DBR = $00 for I/O + $0ADC!

  LDA.b #$80 : STA.w $2115 ; VMAIN word inc on high write
  LDA.b #$01 : STA.w $4300 ; DMA0 mode: word to $2118/$2119
  LDA.b #$18 : STA.w $4301
  LDA.b #MmDeku_GfxStart>>16 : STA.w $4304

  ; s = MmDeku_VramState & $07 (0..7)
  LDA.l MmDeku_VramState : AND.b #$07 : ASL A
  REP #$20
  AND.w #$000E : TAX
  LDA.l .stage_vram, X : PHA ; [SP+1..2] = VRAM word base ($5400/$5440/.../$56C0)

  ; Y = (MmDeku_GfxStart & $FFFF) + (s << 8)
  TXA : ASL #7
  CLC : ADC.w #MmDeku_GfxStart&$FFFF
  TAY
  PLX ; X = VRAM word base
  SEP #$20

  ; 4 x 64-byte DMA rows = 256 B/f (exact 2 x 16x16 blocks)
  JSR .dma_row ; (X + $0000, Y + $0000)
  REP #$20
  TXA : CLC : ADC.w #$0100 : TAX
  TYA : CLC : ADC.w #$0040 : TAY
  SEP #$20
  JSR .dma_row ; (X + $0100, Y + $0040)
  REP #$20
  TXA : SEC : SBC.w #$00E0 : TAX ; base + $0020
  TYA : CLC : ADC.w #$0040 : TAY
  SEP #$20
  JSR .dma_row ; (X + $0020, Y + $0080)
  REP #$20
  TXA : CLC : ADC.w #$0100 : TAX ; base + $0120
  TYA : CLC : ADC.w #$0040 : TAY
  SEP #$20
  JSR .dma_row ; (X + $0120, Y + $00C0)

  ; Advance stage: $80..$86 -> +1, $87 -> $01 (complete!)
  LDA.l MmDeku_VramState : INC A
  CMP.b #$88 : BCC .store_state
    LDA.b #$01
.store_state
  STA.l MmDeku_VramState

  ; Restore DMA0 registers cleanly
  LDA.b #$7E : STA.w $4304
  REP #$20
  LDA.w $0ADC : STA.w $4302
  SEP #$20

  PLB
  REP #$30
  PLY : PLX : PLA
  PLP
  RTL

.dma_row
  STX.w $2116
  STY.w $4302
  REP #$20
  LDA.w #$0040 : STA.w $4305
  SEP #$20
  LDA.b #$01 : STA.w $420B
  RTS

.stage_vram
  dw $5400, $5440, $5480, $54C0, $5600, $5640, $5680, $56C0
}

; ------------------------------------------------------------------------------
; 2. Overworld Subtype Selector (called from Sprite_DekuScrub_Prep)
; ------------------------------------------------------------------------------
; Leaves indoor spawns, non-zero explicit subtypes, and OW $2D/$2E/$2F vanilla
; Withering/Butler/Princess coords untouched. Only maps specific Area + (tx, ty)
; entries in MMDeku_OwSubtypeTable from $00 -> $03/$04/$05.
; Preserves X, Y, DBR.
; ------------------------------------------------------------------------------
MMDekuCast_ResolveOwSubtype_Long:
{
  PHB : PEA.w $0000 : PLB : PLB
  PHP
  SEP #$30
  PHY

  LDA.b $1B : BNE .done            ; indoors -> keep native subtype
  LDA.w SprSubtype, X : BNE .done  ; explicit nonzero subtype -> keep it

  ; Compute local 16x16 tile coords ($00 = local_tx, $01 = local_ty)
  LDA.w SprXH, X : XBA : LDA.w SprX, X
  REP #$20
  PHA
  SEP #$20
  LDA.b AreaIndex : CMP.b #$A8 : BEQ .wide_x
    REP #$20
    PLA : AND.w #$01FF
    BRA .shift_x
.wide_x
  REP #$20
  PLA : AND.w #$03FF
.shift_x
  LSR #4
  SEP #$20
  STA.b $00

  LDA.w SprYH, X : XBA : LDA.w SprY, X
  REP #$20
  AND.w #$01FF : LSR #4
  SEP #$20
  STA.b $01

  PHX
  LDX.b #$00
.scan
  LDA.l MMDeku_OwSubtypeTable, X
  CMP.b #$FF : BEQ .not_found
  CMP.b AreaIndex : BNE .next
  LDA.l MMDeku_OwSubtypeTable+1, X : CMP.b $00 : BNE .next
  LDA.l MMDeku_OwSubtypeTable+2, X : CMP.b $01 : BNE .next
    LDA.l MMDeku_OwSubtypeTable+3, X
    PLX
    STA.w SprSubtype, X
    BRA .done
.next
  INX #4
  BRA .scan
.not_found
  PLX

.done
  PLY
  PLP
  PLB
  RTL
}

; ------------------------------------------------------------------------------
; 3. Prep Entrypoint (SprSubtype $03-$05)
; ------------------------------------------------------------------------------
MMDekuCast_Prep_Long:
{
  PHB : PEA.w $0000 : PLB : PLB
  SEP #$30

  ; Clamp any unexpected >$05 subtype safely onto Swamp Explorer ($05)
  LDA.w SprSubtype, X
  CMP.b #$06 : BCC .sub_ok
    LDA.b #$05 : STA.w SprSubtype, X
.sub_ok

  LDA.b #$80 : STA.w SprDefl, X
  LDA.b #$CD : STA.w SprGfxProps, X ; no extra death anim + impervious + Page 1 + SP-6
  STZ.w SprAction, X
  STZ.w SprFrame, X
  STZ.w SprMiscA, X
  STZ.w SprMiscB, X
  STZ.w SprXSpeed, X
  STZ.w SprYSpeed, X

  LDA.w SprSubtype, X
  CMP.b #$03 : BEQ .prep_king
  CMP.b #$04 : BEQ .prep_guard

  ; Subtype $05: Swamp Explorer (16x24)
  LDA.b #$84 : STA.w SprNbrOAM, X
  LDA.b #$02 : STA.w SprMiscC, X  ; start facing Down
  LDA.b #$24 : STA.w SprTimerA, X
  BRA .prep_done

.prep_king
  ; Subtype $03: MM Deku King (24x32 -> 6 tiles + 1 shadow = 7 OAM slots)
  LDA.b #$87 : STA.w SprNbrOAM, X
  LDA.b #$02 : STA.w SprMiscC, X  ; face Down regally
  LDA.b #$30 : STA.w SprTimerA, X
  BRA .prep_done

.prep_guard
  ; Subtype $04: Palace Guard (16x24 -> 3 tiles + 1 shadow = 4 OAM slots)
  LDA.b #$84 : STA.w SprNbrOAM, X
  LDA.b #$02 : STA.w SprMiscC, X  ; start facing Down
  LDA.b #$28 : STA.w SprTimerA, X

.prep_done
  PLB
  RTL
}

; ------------------------------------------------------------------------------
; 4. Main / Draw Entrypoint (SprSubtype $03-$05)
; ------------------------------------------------------------------------------
MMDekuCast_Long:
{
  PHB : PEA.w $0000 : PLB : PLB
  SEP #$30

  JSR MMDeku_EnsureCastSynced
  JSR MMDeku_Draw

  JSL Sprite_CheckActive : BCC .not_active
    JSR MMDeku_Main
.not_active

  PLB
  RTL
}

; ------------------------------------------------------------------------------
; 5. Slot-1 Streaming Trigger & SP-6 15-Color Day/Night Sync
; ------------------------------------------------------------------------------
; Returns A = area_key, Y = ind ($00 OW / $80|(RoomHi&1) UW) in MMDeku_GetAreaKey.
MMDeku_GetAreaKey:
{
  LDA.b $1B : BEQ .ow
    LDA.b $A0
    PHX
    LDA.b $A1 : AND.b #$01 : ORA.b #$80 : TAY
    PLX
    LDA.b $A0
    RTS
.ow
  LDY.b #$00
  LDA.b AreaIndex
  RTS
}

MMDeku_EnsureCastSynced:
{
  PHP : SEP #$30 : PHA : PHY

  ; 1. Slot-1 VRAM cache check (kick $80 if idle or area changed; do not disturb $80..$87!)
  JSR MMDeku_GetAreaKey
  STA.b $00
  STY.b $01

  LDA.l MmDeku_VramState : BEQ .kick_vram
  LDA.b $00 : CMP.l MmDeku_LastArea : BNE .kick_vram
  LDA.b $01 : CMP.l MmDeku_LastInd : BEQ .check_pal

.kick_vram
  LDA.b $00 : STA.l MmDeku_LastArea
  LDA.b $01 : STA.l MmDeku_LastInd
  LDA.b #$80 : STA.l MmDeku_VramState

.check_pal
  LDA.b $00 : CMP.l MmDeku_PalSynced : BNE .sync_pal
  LDA.b $01 : CMP.l MmDeku_PalInd : BNE .sync_pal
  LDA.l TimeState.Hours : CMP.l MmDeku_PalHour : BEQ .sync_done

.sync_pal
  LDA.b $00 : STA.l MmDeku_PalSynced
  LDA.b $01 : STA.l MmDeku_PalInd
  LDA.l TimeState.Hours : STA.l MmDeku_PalHour

  PHX
  REP #$30
  LDY.w #$0000
.pal_loop
  TYX
  LDA.l MMDeku_PalData, X : PHA
  TYA : CLC : ADC.w #$01C2 : TAX ; CGRAM word offset $01C2..$01DE (SP-6 C1..C15)
  PLA
  JSL LoadDayNightPaletteEffect
  TYX
  STA.l PAL_SPR6A+2, X           ; mirror into fade/restore buffer $7EC6C2..$7EC6DE
  INY #2
  CPY.w #30 : BNE .pal_loop
  SEP #$30
  PLX
  INC.b $15                      ; NMICGRAM: flush CGRAM on next VBlank

.sync_done
  PLY : PLA : PLP
  RTS
}

; ------------------------------------------------------------------------------
; 6. Subtype AI & Player Interaction
; ------------------------------------------------------------------------------
MMDeku_Main:
{
  LDA.w SprSubtype, X
  CMP.b #$03 : BEQ .do_king
  CMP.b #$04 : BEQ .do_guard
  JMP MMDeku_ExplorerMain
.do_king
  JMP MMDeku_KingMain
.do_guard
  JMP MMDeku_GuardMain
}

; --- King ($03): Royal dais stance, gentle scepter anim & talk ---
MMDeku_KingMain:
{
  JSL Sprite_PlayerCantPassThrough

  ; Idle royal cadence: toggle SprFrame 0 <-> 1 every 32 frames (16 frames if conversing!)
  LDA.w SprTimerA, X : BEQ .idle_cadence
    DEC A : STA.w SprTimerA, X
    LDA.b $1A : LSR #4 : AND.b #$01 : STA.w SprFrame, X
    BRA .check_proximity
.idle_cadence
  LDA.b $1A : LSR #5 : AND.b #$01 : STA.w SprFrame, X

.check_proximity
  JSL Sprite_DirectionToFacePlayer
  ; Store face direction into SprMiscC,X (King faces Down if Link is vertically below,
  ; or turns R/L when Link stands beside him). Keep 2=Down/3=Up front-facing ($2D), 0=R ($6D).
  TYA : STA.w SprMiscC, X

  LDY.b #$00
  JSR MMDeku_ShowMessageIdx : BCC .done
    LDA.b #$40 : STA.w SprTimerA, X ; lively scepter wave after talking
.done
  RTS
}

; --- Palace Guard ($04): Watchful patrol + proximity pause + talk ---
MMDeku_GuardMain:
{
  JSL Sprite_PlayerCantPassThrough

  ; Check proximity to Link (within 36 px -> halt & face Link attentively)
  JSR MMDeku_IsPlayerClose : BCC .patrol
    STZ.w SprXSpeed, X
    STZ.w SprYSpeed, X
    STZ.w SprFrame, X
    JSL Sprite_DirectionToFacePlayer
    TYA : STA.w SprMiscC, X
    JMP .check_talk

.patrol
  LDA.w SprTimerA, X : BEQ .next_phase
    DEC A : STA.w SprTimerA, X
    BRA .run_phase
.next_phase
  LDA.w SprAction, X : EOR.b #$01 : STA.w SprAction, X
  BEQ .enter_watch
    ; Begin 32-frame patrol step left/right
    LDA.w SprMiscB, X : EOR.b #$01 : STA.w SprMiscB, X
    AND.b #$01
    STA.w SprMiscC, X ; 0=Right or 1=Left
    LDA.b #$20 : STA.w SprTimerA, X
    BRA .run_phase
.enter_watch
  ; Pause at watch post for 48 frames facing Down
  STZ.w SprXSpeed, X
  STZ.w SprYSpeed, X
  STZ.w SprFrame, X
  LDA.b #$02 : STA.w SprMiscC, X
  LDA.b #$30 : STA.w SprTimerA, X
  JMP .check_talk

.run_phase
  LDA.w SprAction, X : BEQ .check_talk
  ; Patrol velocity +/- 8 along X
  STZ.w SprYSpeed, X
  LDA.w SprMiscC, X : AND.b #$01 : BEQ .move_right
    LDA.b #$F8 : STA.w SprXSpeed, X ; -8 (Left)
    BRA .do_move
.move_right
  LDA.b #$08 : STA.w SprXSpeed, X   ; +8 (Right)
.do_move
  JSL Sprite_MoveLong
  JSL Sprite_CheckTileCollision
  LDA.w SprCollision, X : BEQ .anim_walk
    ; Wall/water hit -> stop & turn cleanly back to idle watch
    STZ.w SprAction, X
    STZ.w SprXSpeed, X
    STZ.w SprFrame, X
    LDA.b #$20 : STA.w SprTimerA, X
    BRA .check_talk
.anim_walk
  LDA.b $1A : LSR #3 : AND.b #$01 : STA.w SprFrame, X

.check_talk
  LDY.b #$02
  JSR MMDeku_ShowMessageIdx : BCC .done
    STZ.w SprAction, X
    STZ.w SprXSpeed, X
    LDA.b #$30 : STA.w SprTimerA, X
.done
  RTS
}

; --- Swamp Explorer ($05): Curious 4-dir wander & survey + talk ---
MMDeku_ExplorerMain:
{
  JSL Sprite_PlayerCantPassThrough

  JSR MMDeku_IsPlayerClose : BCC .wander
    STZ.w SprXSpeed, X
    STZ.w SprYSpeed, X
    STZ.w SprFrame, X
    JSL Sprite_DirectionToFacePlayer
    TYA : STA.w SprMiscC, X
    JMP .check_talk

.wander
  LDA.w SprTimerA, X : BEQ .next_step
    DEC A : STA.w SprTimerA, X
    BRA .exec_step
.next_step
  LDA.w SprAction, X : EOR.b #$01 : STA.w SprAction, X
  BEQ .pause_survey
    ; Cycle 4 directions safely via SprMiscB (0=R, 2=D, 1=L, 3=U)
    LDA.w SprMiscB, X : INC A : AND.b #$03 : STA.w SprMiscB, X
    PHX : TAX
    LDA.l .dir_cycle, X
    PLX
    STA.w SprMiscC, X
    LDA.b #$1C : STA.w SprTimerA, X
    BRA .exec_step
.pause_survey
  STZ.w SprXSpeed, X
  STZ.w SprYSpeed, X
  STZ.w SprFrame, X
  LDA.b #$2C : STA.w SprTimerA, X
  JMP .check_talk

.exec_step
  LDA.w SprAction, X : BEQ .check_talk
  LDA.w SprMiscC, X : AND.b #$03
  PHX : TAX
  LDA.l .spd_x, X : STA.b $00
  LDA.l .spd_y, X : STA.b $01
  PLX
  LDA.b $00 : STA.w SprXSpeed, X
  LDA.b $01 : STA.w SprYSpeed, X
  JSL Sprite_MoveLong
  JSL Sprite_CheckTileCollision
  LDA.w SprCollision, X : BEQ .walk_anim
    STZ.w SprAction, X
    STZ.w SprXSpeed, X
    STZ.w SprYSpeed, X
    STZ.w SprFrame, X
    LDA.b #$24 : STA.w SprTimerA, X
    BRA .check_talk
.walk_anim
  LDA.b $1A : LSR #3 : AND.b #$01 : STA.w SprFrame, X

.check_talk
  LDY.b #$04
  JSR MMDeku_ShowMessageIdx : BCC .done
    STZ.w SprAction, X
    STZ.w SprXSpeed, X
    STZ.w SprYSpeed, X
    LDA.b #$28 : STA.w SprTimerA, X
.done
  RTS

.dir_cycle : db $00, $02, $01, $03 ; R -> D -> L -> U
.spd_x     : db $08, $F8, $00, $00 ; +8 R, -8 L
.spd_y     : db $00, $00, $08, $F8 ; +8 D, -8 U
}

; Carry = 1 if |SprX - $22| < 36 and |SprY - $20| < 36.
MMDeku_IsPlayerClose:
{
  LDA.w SprXH, X : XBA : LDA.w SprX, X
  REP #$20
  SEC : SBC.b $22
  BPL + : EOR.w #$FFFF : INC A : +
  CMP.w #36
  SEP #$20
  BCS .far

  LDA.w SprYH, X : XBA : LDA.w SprY, X
  REP #$20
  SEC : SBC.b $20
  BPL + : EOR.w #$FFFF : INC A : +
  CMP.w #36
  SEP #$20
  BCS .far

  SEC
  RTS
.far
  CLC
  RTS
}

; Y = byte offset into MMDeku_MsgTable (0=King, 2=Guard, 4=Explorer).
MMDeku_ShowMessageIdx:
{
  PHX : TYX
  LDA.l MMDeku_MsgTable, X
  PHA
  LDA.l MMDeku_MsgTable+1, X : TAY
  PLA : PLX
  JSL Sprite_ShowSolicitedMessageIfPlayerFacing
  RTS
}

; ------------------------------------------------------------------------------
; 7. OAM Drawing (Bank $65, DBR = $00, gated on MmDeku_VramState == $01)
; ------------------------------------------------------------------------------
MMDeku_CalcScreenXY:
{
  LDA.w SprX, X  : STA.b $00
  LDA.w SprXH, X : STA.b $01
  LDA.w SprY, X  : STA.b $02
  LDA.w SprYH, X : STA.b $03
  REP #$20
  LDA.b $00 : SEC : SBC.b $E2 : STA.b $00
  LDA.b $02 : SEC : SBC.b $E8 : STA.b $02
  SEP #$20
  RTS
}

; True 9-bit signed SNES OAM emitter (supports 16x16 $0C=$02 and 8x8 $0C=$00).
; Preserves X. Advances Y += 4.
MMDeku_EmitOam:
{
  LDA.b $09 : BEQ .x_pos
  CMP.b #$FF : BNE .hide_tile
  LDA.b $0C : BNE .clip16
    LDA.b $08 : CMP.b #$F9 : BCC .hide_tile
    BRA .x_neg_ok
.clip16
  LDA.b $08 : CMP.b #$F1 : BCC .hide_tile
.x_neg_ok
  STA.b ($90), Y
  LDA.b $0C : ORA.b #$01 : STA.b $0F
  BRA .check_y
.x_pos
  LDA.b $08 : STA.b ($90), Y
  LDA.b $0C : STA.b $0F
.check_y
  INY
  LDA.b $0B : BNE .hide_y
  LDA.b $0A : CMP.b #$E0 : BCS .hide_y
  STA.b ($90), Y
  BRA .write_chr
.hide_tile
  LDA.b #$00 : STA.b ($90), Y
  INY
.hide_y
  LDA.b #$F0 : STA.b ($90), Y
  STZ.b $0F
.write_chr
  INY
  LDA.b $0E : STA.b ($90), Y
  INY
  LDA.b $0D : STA.b ($90), Y
  PHY
  TYA : LSR #2 : TAY
  LDA.b $0F : STA.b ($92), Y
  PLY
  INY
  RTS
}

MMDeku_Draw:
{
  LDA.l MmDeku_VramState : CMP.b #$01 : BNE .skip
  LDA.w SprSubtype, X : CMP.b #$03 : BNE +
    JMP .draw_king
  +

  ; Palace Guard ($04) or Swamp Explorer ($05): 16x24 (3 tiles + 1 shadow = 4 slots)
  JSL Sprite_PrepOamCoord : BCC .on_screen_16x24
.skip
  RTS

.on_screen_16x24
  JSL Sprite_OAM_AllocateDeferToPlayer
  JSR MMDeku_CalcScreenXY

  ; Set up indices from SprSubtype ($04 vs $05), SprMiscC (dir 0..3), SprFrame (0..1)
  LDA.w SprFrame, X : AND.b #$01 : STA.b $11
  LDA.w SprMiscC, X : AND.b #$03 : STA.b $10 ; dir: 0=R, 1=L, 2=D, 3=U
  LDA.w SprSubtype, X : CMP.b #$04 : BEQ .is_guard
    LDA.b #$04 : BRA .got_base
.is_guard
  LDA.b #$00
.got_base
  CLC : ADC.b $10
  PHX : TAX                                  ; X = subtype_base(0|4) + dir(0..3)

  LDA.l .top_chr_tbl, X  : STA.b $04
  LDA.l .top_prop_tbl, X : STA.b $07
  LDA.b $10 : CMP.b #$02 : BCS .du_bot

  ; Left (1) or Right (0): use F0 ($66/$67 or $6A/$6B) vs F1 ($76/$77 or $7A/$7B)
  LDA.b $11 : BEQ .lr_f0
    LDA.l .bot_l_f1_tbl, X : STA.b $05
    LDA.l .bot_r_f1_tbl, X : STA.b $06
    BRA .bot_prop_ready
.lr_f0
  LDA.l .bot_l_f0_tbl, X : STA.b $05
  LDA.l .bot_r_f0_tbl, X : STA.b $06
.bot_prop_ready
  PLX
  LDA.b $07 : STA.b $10                      ; $10 = bot OAM prop (same H-flip as top)
  BRA .emit_16x24

.du_bot
  ; Down (2) or Up (3): F0 = normal $2D prop, F1 = H-flip $6D on bottom legs for step!
  LDA.l .bot_l_f0_tbl, X : STA.b $05
  LDA.l .bot_r_f0_tbl, X : STA.b $06
  PLX
  LDA.b $11 : BEQ .du_f0
    LDA.b #$6D : STA.b $10                   ; H-flipped bottom legs!
    BRA .emit_16x24
.du_f0
  LDA.b #$2D : STA.b $10

.emit_16x24
  LDY.b #$00

  ; Tile 0: 16x16 Top Head + Torso at (x, y - 8)
  REP #$20
  LDA.b $00 : STA.b $08
  LDA.b $02 : SEC : SBC.w #$0008 : STA.b $0A
  SEP #$20
  LDA.b #$02 : STA.b $0C
  LDA.b $07  : STA.b $0D
  LDA.b $04  : STA.b $0E
  JSR MMDeku_EmitOam

  ; Tile 1: 8x8 Bottom-Left (swaps X +0 / +8 on bot H-flip $10&$40) at (x + dx1, y + 8)
  LDA.b $10 : AND.b #$40 : BEQ .b1_norm
    REP #$20
    LDA.b $00 : CLC : ADC.w #$0008 : STA.b $08
    BRA .b1_y
.b1_norm
  REP #$20
  LDA.b $00 : STA.b $08
.b1_y
  LDA.b $02 : CLC : ADC.w #$0008 : STA.b $0A
  SEP #$20
  STZ.b $0C
  LDA.b $10 : STA.b $0D
  LDA.b $05 : STA.b $0E
  JSR MMDeku_EmitOam

  ; Tile 2: 8x8 Bottom-Right (swaps X +8 / +0 on bot H-flip $10&$40) at (x + dx2, y + 8)
  LDA.b $10 : AND.b #$40 : BNE .b2_flip
    REP #$20
    LDA.b $00 : CLC : ADC.w #$0008 : STA.b $08
    BRA .b2_y
.b2_flip
  REP #$20
  LDA.b $00 : STA.b $08
.b2_y
  LDA.b $02 : CLC : ADC.w #$0008 : STA.b $0A
  SEP #$20
  STZ.b $0C
  LDA.b $10 : STA.b $0D
  LDA.b $06 : STA.b $0E
  JSR MMDeku_EmitOam

  ; Tile 3: 16x16 Ground Shadow (CHR $6C, Page 0 SP4 prop $28) at (x, y + 10)
  REP #$20
  LDA.b $00 : STA.b $08
  LDA.b $02 : CLC : ADC.w #$000A : STA.b $0A
  SEP #$20
  LDA.b #$02 : STA.b $0C
  LDA.b #$28 : STA.b $0D
  LDA.b #$6C : STA.b $0E
  JSR MMDeku_EmitOam
  RTS

; --- MM Deku King ($03): 24x32 (2x 16x16 + 4x 8x8 + 1x 16x16 shadow = 7 slots) ---
.draw_king
  JSL Sprite_PrepOamCoord : BCC .king_on_screen
  RTS
.king_on_screen
  JSL Sprite_OAM_AllocateDeferToPlayer
  JSR MMDeku_CalcScreenXY

  ; King frame F0 vs F1
  LDA.w SprFrame, X : AND.b #$01 : BEQ .k_f0
    LDA.b #$6C : STA.b $04 ; King TL F1
    LDA.b #$6E : STA.b $05 ; King BL F1
    LDA.b #$01 : STA.b $06 ; +1 column offset for right 8x32 scepter
    BRA .k_dir
.k_f0
  LDA.b #$40 : STA.b $04   ; King TL F0
  LDA.b #$60 : STA.b $05   ; King BL F0
  STZ.b $06

.k_dir
  ; H-flip ONLY when facing Right (SprMiscC == 0); else $2D normal
  LDA.w SprMiscC, X : BEQ .k_flip
    LDA.b #$2D : STA.b $07
    ; Body top-left at (x - 4, y - 16), scepter 8x32 column at (x + 12, y - 16)
    REP #$20
    LDA.b $00 : SEC : SBC.w #$0004 : STA.b $10 ; body X = x - 4
    LDA.b $00 : CLC : ADC.w #$000C : STA.b $12 ; staff X = x + 12
    SEP #$20
    BRA .k_emit
.k_flip
  LDA.b #$6D : STA.b $07
  REP #$20
  LDA.b $00 : CLC : ADC.w #$0004 : STA.b $10   ; body X = x + 4
  LDA.b $00 : SEC : SBC.w #$0004 : STA.b $12   ; staff X = x - 4
  SEP #$20

.k_emit
  LDY.b #$00

  ; Tile 0: 16x16 Body Top (body_x, y - 16)
  REP #$20
  LDA.b $10 : STA.b $08
  LDA.b $02 : SEC : SBC.w #$0010 : STA.b $0A
  SEP #$20
  LDA.b #$02 : STA.b $0C
  LDA.b $07  : STA.b $0D
  LDA.b $04  : STA.b $0E
  JSR MMDeku_EmitOam

  ; Tile 1: 16x16 Body Bot (body_x, y)
  REP #$20
  LDA.b $10 : STA.b $08
  LDA.b $02 : STA.b $0A
  SEP #$20
  LDA.b #$02 : STA.b $0C
  LDA.b $07  : STA.b $0D
  LDA.b $05  : STA.b $0E
  JSR MMDeku_EmitOam

  ; Tile 2: 8x8 Scepter Row 0 ($42/$43) at (staff_x, y - 16)
  REP #$20
  LDA.b $12 : STA.b $08
  LDA.b $02 : SEC : SBC.w #$0010 : STA.b $0A
  SEP #$20
  STZ.b $0C
  LDA.b $07  : STA.b $0D
  LDA.b #$42 : CLC : ADC.b $06 : STA.b $0E
  JSR MMDeku_EmitOam

  ; Tile 3: 8x8 Scepter Row 1 ($52/$53) at (staff_x, y - 8)
  REP #$20
  LDA.b $12 : STA.b $08
  LDA.b $02 : SEC : SBC.w #$0008 : STA.b $0A
  SEP #$20
  STZ.b $0C
  LDA.b $07  : STA.b $0D
  LDA.b #$52 : CLC : ADC.b $06 : STA.b $0E
  JSR MMDeku_EmitOam

  ; Tile 4: 8x8 Scepter Row 2 ($62/$63) at (staff_x, y)
  REP #$20
  LDA.b $12 : STA.b $08
  LDA.b $02 : STA.b $0A
  SEP #$20
  STZ.b $0C
  LDA.b $07  : STA.b $0D
  LDA.b #$62 : CLC : ADC.b $06 : STA.b $0E
  JSR MMDeku_EmitOam

  ; Tile 5: 8x8 Scepter Row 3 ($72/$73) at (staff_x, y + 8)
  REP #$20
  LDA.b $12 : STA.b $08
  LDA.b $02 : CLC : ADC.w #$0008 : STA.b $0A
  SEP #$20
  STZ.b $0C
  LDA.b $07  : STA.b $0D
  LDA.b #$72 : CLC : ADC.b $06 : STA.b $0E
  JSR MMDeku_EmitOam

  ; Tile 6: 16x16 Ground Shadow (CHR $6C, Page 0 SP4 prop $28) at (x, y + 10)
  REP #$20
  LDA.b $00 : STA.b $08
  LDA.b $02 : CLC : ADC.w #$000A : STA.b $0A
  SEP #$20
  LDA.b #$02 : STA.b $0C
  LDA.b #$28 : STA.b $0D
  LDA.b #$6C : STA.b $0E
  JSR MMDeku_EmitOam
  RTS

; Indexed by [0..3 Guard R,L,D,U | 4..7 Explorer R,L,D,U]
.top_chr_tbl
  db $48, $48, $44, $46,  $4E, $4E, $4A, $4C
.top_prop_tbl
  db $6D, $2D, $2D, $2D,  $6D, $2D, $2D, $2D
.bot_l_f0_tbl
  db $66, $66, $64, $74,  $6A, $6A, $68, $78
.bot_r_f0_tbl
  db $67, $67, $65, $75,  $6B, $6B, $69, $79
.bot_l_f1_tbl
  db $76, $76, $64, $74,  $7A, $7A, $68, $78
.bot_r_f1_tbl
  db $77, $77, $65, $75,  $7B, $7B, $69, $79
}

; ------------------------------------------------------------------------------
; 8. Bank $65 Read-Only Tables & Compiled 2,048-Byte 4BPP Sheet
; ------------------------------------------------------------------------------
; SP-6 15-color palette (BGR555 C1..C15; matches yaze_4bpp_kit mm_deku_cast):
MMDeku_PalData:
  dw $7FFF, $173F, $0619, $0C7B, $14A5, $6C7A, $348D
  dw $08C9, $0C43, $094E, $05C3, $0F26, $0DDA, $2298, $0E5F

MMDeku_MsgTable:
  dw !MMDekuMsg_King     ; +0
  dw !MMDekuMsg_Guard    ; +2
  dw !MMDekuMsg_Explorer ; +4

; Auto-remap explicit live & staged OW Deku Swamp court coordinates (AreaIndex, tx, ty, subtype):
MMDeku_OwSubtypeTable:
  db $A8, 15, 15, $03 ; Live SW $A8 court northern dais -> Deku King
  db $A8,  6, 25, $04 ; Live SW $A8 southwest gate -> Palace Guard
  db $A8, 18, 21, $05 ; Live SW $A8 eastern approach -> Swamp Explorer
  db $A8, 41, 17, $03 ; Staged SW $A9 royal shrine court -> Deku King
  db $A8, 28, 17, $04 ; Staged SW $A8 guard post -> Palace Guard
  db $A8, 16, 17, $05 ; Staged SW $A8 explorer camp -> Swamp Explorer
  db $2F, 19, 10, $04 ; Staged OW $2F swamp sentinel -> Palace Guard
  db $FF

MmDeku_GfxStart:
  incbin "Data/graphics/npcs/mm_deku_cast.4bpp"
MmDeku_GfxEnd:

assert MmDeku_GfxEnd-MmDeku_GfxStart == $0800, "MM Deku Cast 4BPP sheet must be exactly 2048 bytes"
assert (MmDeku_GfxStart>>16) == $65, "MmDeku_GfxStart must reside strictly inside Bank $65"
assert ((MmDeku_GfxEnd-1)>>16) == $65, "MmDeku_GfxEnd must reside strictly inside Bank $65"

MmDekuCast_BankEnd:
assert pc() <= $660000, "MM Deku Cast exceeded Bank $65 ($658000-$65FFFF)"
print "Bank65 MM Deku Cast End:          ", pc, " (", dec($660000-pc()), " B free in bank, used ", dec(MmDekuCast_BankEnd-MmDekuCast_BankStart), " B)"

pullpc

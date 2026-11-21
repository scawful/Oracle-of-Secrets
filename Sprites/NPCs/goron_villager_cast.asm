; ==============================================================================
; Goron Villager Cast (Bank $64, Slot 1 NMI 4BPP Streamer, $F2 Subtypes 3-6)
;
; Implements Approved Option 1 15-color MC Goron villagers as $F2 subtypes 3..6
; while preserving Kalyxo ($F2 RockMeat guard), Eon (WORLDFLAG!=0), D6/D7 Bombchu,
; and Punching Goron (SprSubtype==2, 3BPP $FA) 100% untouched:
;   - $03 = Goron Elder      (18x24 Front / 15x25 Side)  [Placeholder Msg $01B0]
;   - $04 = Goron Merchant   (18x23 Front / 14x25 Side)  [Placeholder Msg $01B1]
;   - $05 = Goron Guard      (18x24 Front / 14x25 Side)  [Placeholder Msg $01A7]
;   - $06 = Goron Child      (18x20 Front / 14x21 Side)  [Placeholder Msg $01A8]
;
; Hardware & Bank Rules:
;   - Entire module lives in LoROM Bank $64 ($648000-$64FFFF) via pushpc/pullpc;
;     zero bytes emitted into Banks $2B, $30, $31, or $32.
;   - LoROM banks $40-$6F mirror ROM at $0000-$7FFF (NEVER execute PHK : PLB).
;     Hooks force DBR = $00 (PHB : PEA.w $0000 : PLB : PLB ... PLB) and read
;     all Bank $64 ROM tables via 24-bit LDA.l.
;   - VRAM: 2,048 B linear 128x32 sheet streamed into Slot 1 ($5400-$57FF,
;     CHR $40-$7F) in 8 NMI stages x 256 B/f, mutually excluding HylianGuard,
;     WaywardNpc, and MmDeku on Slot 1.
;   - Palette: 15 lossless BGR555 colors synced into SP-6 (PALB_SPR6A+2 /
;     PAL_SPR6A+2, OAM attr $2D / $6D H-flip) via LoadDayNightPaletteEffect.
; ==============================================================================

!GORON_CAST_NMI_UPLOAD = 1

!Sub_Goron_Elder    = $03
!Sub_Goron_Merchant = $04
!Sub_Goron_Guard    = $05
!Sub_Goron_Child    = $06

!GoronCast_PropRight = $2D ; prio=2 ($20) | SP-6 ($0C) | OBJ page 1 ($01)
!GoronCast_PropLeft  = $6D ; H-flip ($40) | $2D

pushpc
org $648000 ; @manifest-org-bank=$64
GoronCast_Bank64Start:

; ------------------------------------------------------------------------------
; Compute area/room key for VRAM & SP-6 palette tracking.
; Out: A = $8A (OW) or $A0 (UW); Y = $00 (OW) or ($80 | ($A1 & 1)) (UW).
; Preserves X, caller DBR (requires DBR=$00).
; ------------------------------------------------------------------------------
GoronCast_GetAreaKey:
{
  LDA.b $1B : BNE .indoors
    LDA.b $8A
    LDY.b #$00
    RTS
.indoors
  LDA.b $A1 : AND.b #$01 : ORA.b #$80 : TAY
  LDA.b $A0
  RTS
}

; ------------------------------------------------------------------------------
; Arm 8-stage Slot 1 NMI DMA upload for current room/area.
; Preserves X, requires DBR=$00.
; ------------------------------------------------------------------------------
GoronCast_EnsureVram:
{
  LDA.l GoronCast_VramState : BEQ .need
  JSR GoronCast_GetAreaKey
  CMP.l GoronCast_LastArea : BNE .need
  TYA : CMP.l GoronCast_LastInd : BNE .need
  RTS

.need
  JSR GoronCast_GetAreaKey
  STA.l GoronCast_LastArea
  TYA : STA.l GoronCast_LastInd
  LDA.b #$80 : STA.l GoronCast_VramState
  ; Force SP-6 palette re-sync on new room/area ($FF is impossible for PalInd).
  LDA.b #$FF : STA.l GoronCast_PalSynced : STA.l GoronCast_PalInd : STA.l GoronCast_PalHour
  RTS
}

; ------------------------------------------------------------------------------
; Sync 15-color MC Goron SP-6 palette (PALB_SPR6A+2 / PAL_SPR6A+2) through
; LoadDayNightPaletteEffect once per room/area/hour. Preserves X, Y.
; Requires DBR=$00.
; ------------------------------------------------------------------------------
GoronCast_SyncPalette:
{
  PHY
  JSR GoronCast_GetAreaKey
  CMP.l GoronCast_PalSynced : BNE .do_sync
  TYA : CMP.l GoronCast_PalInd : BNE .do_sync
  LDA.b $1B : BNE .already_synced
  LDA.l TimeState.Hours : CMP.l GoronCast_PalHour : BEQ .already_synced

.do_sync
  JSR GoronCast_GetAreaKey
  STA.l GoronCast_PalSynced
  TYA : STA.l GoronCast_PalInd
  LDA.l TimeState.Hours : STA.l GoronCast_PalHour

  PHX
  REP #$30
  LDY.w #$0000
.pal_loop
  TYX
  LDA.l GoronCast_PaletteTable, X : PHA
  TYA : CLC : ADC.w #$01C2 : TAX ; $7EC300 + $01C2 = PALB_SPR6A+2 (SP-6 C1)
  PLA
  JSL LoadDayNightPaletteEffect
  TYX
  STA.l PAL_SPR6A+2, X
  INY #2
  CPY.w #30 : BNE .pal_loop
  SEP #$30
  PLX
  INC.b $15 ; Request CGRAM DMA on next NMI

.already_synced
  PLY
  RTS
}

; 15 exact lossless BGR555 words for SP-6 C1..C15 (C0 transparent untouched)
GoronCast_PaletteTable:
  dw $16BC, $0A38, $11B7, $1571, $14A5 ; C1-C5: gold skin + near-black detail
  dw $2DF4, $2591, $1D2C, $14E9        ; C6-C9: brown rock shell ramp
  dw $6318, $56B5, $3DEF               ; C10-C12: gray rock hair / beard ramp
  dw $7CC6, $7680, $6527               ; C13-C15: blue eye highlights

; ------------------------------------------------------------------------------
; Overworld Subtype Selector (Area $8A + World X/Y -> Subtype 3..6).
; OW sprite tables encode (Y, X, ID) without a subtype byte, so staged OW cast
; placements register here. Unlisted OW $F2 actors (like Kalyxo RockMeat Guard)
; return Carry Clear and keep vanilla behavior untouched.
; Entry: X = sprite slot, DBR = $00, M=8, X=8.
; Out  : C = 1 if resolved & SprSubtype/SprMiscA written; C = 0 otherwise.
; ------------------------------------------------------------------------------
GoronCast_ResolveOwSubtype:
{
  LDA.b $1B : BNE .none
  PHX
  LDY.b #$00
.scan
  TYX
  LDA.l GoronCast_OwAreaTable, X
  CMP.b #$FF : BEQ .not_found
  CMP.b $8A : BNE .next

  ; Compare |SprWorldX - entry_wx| < 16
  PLX : PHX
  LDA.w SprX, X : STA.b $00
  LDA.w SprXH, X : STA.b $01
  TYX
  REP #$20
  LDA.l GoronCast_OwAreaTable+3, X
  SEC : SBC.b $00
  BPL + : EOR.w #$FFFF : INC A : +
  CMP.w #16
  SEP #$20
  BCS .next

  ; Compare |SprWorldY - entry_wy| < 16
  PLX : PHX
  LDA.w SprY, X : STA.b $00
  LDA.w SprYH, X : STA.b $01
  TYX
  REP #$20
  LDA.l GoronCast_OwAreaTable+5, X
  SEC : SBC.b $00
  BPL + : EOR.w #$FFFF : INC A : +
  CMP.w #16
  SEP #$20
  BCS .next

  ; Match found: apply subtype & default facing (clamped to 3..6)
  LDA.l GoronCast_OwAreaTable+1, X : STA.b $00
  LDA.l GoronCast_OwAreaTable+2, X : STA.b $01
  PLX
  LDA.b $00
  CMP.b #!Sub_Goron_Elder : BCC .none
  CMP.b #!Sub_Goron_Child+1 : BCS .none
  STA.w SprSubtype, X
  LDA.b $01 : STA.w SprMiscA, X
  SEC
  RTS

.next
  TYA : CLC : ADC.b #$07 : TAY
  BRA .scan

.not_found
  PLX
.none
  CLC
  RTS
}

; ------------------------------------------------------------------------------
; Hook called from Sprite_Goron_Prep (after D6Chu and Subtype 2 checks).
; Out: Carry Set = handled as Subtypes 3-6 (caller returns PLB : RTL);
;      Carry Clear = not Subtype 3-6 (caller runs normal WORLDFLAG prep).
; ------------------------------------------------------------------------------
GoronCast_PrepHook:
{
  PHB : PEA.w $0000 : PLB : PLB
  SEP #$30

  LDA.w SprSubtype, X
  CMP.b #!Sub_Goron_Elder : BCC .try_ow
  CMP.b #!Sub_Goron_Child+1 : BCS .not_cast
    STZ.w SprMiscA, X
    BRA .handle

.try_ow
  CMP.b #$00 : BNE .not_cast
  JSR GoronCast_ResolveOwSubtype : BCC .not_cast

.handle
  ; Reserve 8 OAM slots (up to 7 body tiles for Elder Front + 1 shadow)
  LDA.w SprNbrOAM, X : AND.b #$E0 : ORA.b #$08 : STA.w SprNbrOAM, X
  STZ.w SprAction, X
  STZ.w SprFrame, X
  STZ.w SprMiscB, X
  STZ.w SprMiscC, X
  STZ.w SprMiscD, X
  STZ.w SprTimerA, X
  JSR GoronCast_EnsureVram
  JSR GoronCast_SyncPalette
  PLB
  SEC
  RTL

.not_cast
  PLB
  CLC
  RTL
}

; ------------------------------------------------------------------------------
; Hook called from Sprite_Goron_Long when SprSubtype >= 3.
; Handles VRAM/palette sync, OAM draw + shadow, and villager AI/dialogue.
; Preserves X, caller DBR.
; ------------------------------------------------------------------------------
GoronCast_LongHook:
{
  PHB : PEA.w $0000 : PLB : PLB
  SEP #$30

  LDA.w SprSubtype, X
  CMP.b #!Sub_Goron_Elder : BCC .exit
  CMP.b #!Sub_Goron_Child+1 : BCS .exit

  JSR GoronCast_EnsureVram
  JSR GoronCast_SyncPalette

  JSR GoronCast_Draw : BCC .skip_shadow
    JSL Sprite_DrawShadow
.skip_shadow

  JSL Sprite_CheckActive : BCC .exit
    JSR GoronCast_Main

.exit
  PLB
  RTL
}

; ------------------------------------------------------------------------------
; Villager AI & Solicited Placeholder Dialogue ($01B0/$01B1/$01A7/$01A8).
; Faces nearby player cleanly (0=Front, 1=Right, 2=Left) and adds 1px slow
; idle breathe rhythm in SprFrame, X. Requires DBR=$00, M=8, X=8.
; ------------------------------------------------------------------------------
GoronCast_Main:
{
  JSL Sprite_PlayerCantPassThrough

  ; Subtle idle breathing bob (~32 frames per toggle)
  LDA.b $1A : LSR #5 : AND.b #$01 : STA.w SprFrame, X

  ; Face Link gently when nearby (|dx| < 48 && |dy| < 48)
  LDA.w SprXH, X : XBA : LDA.w SprX, X
  REP #$20
  SEC : SBC.b $22
  STA.b $00
  BPL + : EOR.w #$FFFF : INC A : +
  STA.b $02
  CMP.w #48
  SEP #$20
  BCS .idle_done

  LDA.w SprYH, X : XBA : LDA.w SprY, X
  REP #$20
  SEC : SBC.b $20
  STA.b $04
  BPL + : EOR.w #$FFFF : INC A : +
  CMP.w #48
  SEP #$20
  BCS .idle_done

  ; If Link is mostly below/above (|dy| >= |dx|/2) or below sprite, face Front (0);
  ; otherwise turn Left/Right toward Link ($00 = SprX - LinkX: <0 => Link right => facing 1).
  REP #$20
  LDA.b $02 : LSR A : CMP.b $04 : BCC .face_front
  LDA.b $00 : BPL .face_left
    SEP #$20
    LDA.b #$01 : STA.w SprMiscA, X
    BRA .idle_done
.face_left
  SEP #$20
  LDA.b #$02 : STA.w SprMiscA, X
  BRA .idle_done
.face_front
  SEP #$20
  STZ.w SprMiscA, X

.idle_done
  LDA.w SprSubtype, X
  CMP.b #!Sub_Goron_Elder    : BEQ .msg_elder
  CMP.b #!Sub_Goron_Merchant : BEQ .msg_merchant
  CMP.b #!Sub_Goron_Guard    : BEQ .msg_guard
  %ShowSolicitedMessage($01A8) ; Sub 6 Child
  RTS
.msg_elder
  %ShowSolicitedMessage($01B0)
  RTS
.msg_merchant
  %ShowSolicitedMessage($01B1)
  RTS
.msg_guard
  %ShowSolicitedMessage($01A7)
  RTS
}

; ------------------------------------------------------------------------------
; OAM Emitter (same screen-space clipping convention as WaywardNpc_EmitOam).
; In : $08/9 = signed screen X, $0A/B = signed screen Y,
;      $0C   = OAM size ($02=16x16, $00=8x8), $0D = prop, $0E = CHR.
; Out: Y incremented by 4. Preserves X. Requires DBR=$00.
; ------------------------------------------------------------------------------
GoronCast_EmitOam:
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

; ------------------------------------------------------------------------------
; Draw active villager (Subtypes 3..6) when Slot 1 VRAM is live ($01).
; Preserves DP $00-$05 (Sprite_PrepOamCoord outputs) so Sprite_DrawShadow aligns.
; Out: Carry Set if drawn (caller draws shadow), Carry Clear if hidden/streaming.
; ------------------------------------------------------------------------------
GoronCast_Draw:
{
  LDA.l GoronCast_VramState : CMP.b #$01 : BNE .skip
  JSL Sprite_PrepOamCoord : BCC .on_screen
.skip
  CLC
  RTS

.on_screen
  JSL Sprite_OAM_AllocateDeferToPlayer

  ; Preserve Sprite_PrepOamCoord $04/$05 across local scratch use
  LDA.b $04 : PHA
  LDA.b $05 : PHA

  ; Compute screen XY in $00/$01 (X0) and $02/$03 (Y0) = SprWorld - Cam ($E2/$E8)
  LDA.w SprX, X : STA.b $00 : LDA.w SprXH, X : STA.b $01
  LDA.w SprY, X : STA.b $02 : LDA.w SprYH, X : STA.b $03
  REP #$20
  LDA.b $00 : SEC : SBC.b $E2 : STA.b $00
  LDA.b $02 : SEC : SBC.b $E8 : STA.b $02
  ; $06/7 = Y_top = Y0 - 8 - (SprFrame & 1) (keeps grounded $02 intact for shadow)
  SEP #$20
  LDA.w SprFrame, X : AND.b #$01
  REP #$20
  AND.w #$0001 : EOR.w #$FFFF : INC A ; 0 or -1
  CLC : ADC.b $02 : SEC : SBC.w #$0008
  STA.b $06
  SEP #$20

  ; Determine pose_slot = (SprSubtype - 3) * 2 + is_side (0..7)
  ; $04 = chr_off (pose_slot * 2), $05 = prop ($2D or $6D)
  LDA.w SprSubtype, X : SEC : SBC.b #!Sub_Goron_Elder : ASL A
  STA.b $04

  LDA.w SprMiscA, X : AND.b #$03 : BEQ .front
    INC.b $04 ; side slot
    CMP.b #$02 : BNE .side_right
      LDA.b #!GoronCast_PropLeft : BRA .prop_ready
.side_right
    LDA.b #!GoronCast_PropRight : BRA .prop_ready
.front
  LDA.b #!GoronCast_PropRight
.prop_ready
  STA.b $05
  ASL.b $04 ; $04 = pose_slot * 2 (0,2,4,6,8,10,12,14)

  LDY.b #$00

  ; Tile 0: Top 16x16 body at (X0, Y_top)
  REP #$20
  LDA.b $00 : STA.b $08
  LDA.b $06 : STA.b $0A
  SEP #$20
  LDA.b #$02 : STA.b $0C
  LDA.b $05  : STA.b $0D
  LDA.b $04  : CLC : ADC.b #$40 : STA.b $0E
  JSR GoronCast_EmitOam

  ; Tile 1: Bottom-left 8x8 at (X0 + (8 if flip), Y_top + 16)
  LDA.b $05 : AND.b #$40 : BEQ .bot1_norm
    REP #$20 : LDA.b $00 : CLC : ADC.w #$0008 : STA.b $08 : BRA .bot1_y
.bot1_norm
  REP #$20 : LDA.b $00 : STA.b $08
.bot1_y
  LDA.b $06 : CLC : ADC.w #$0010 : STA.b $0A
  SEP #$20
  STZ.b $0C
  LDA.b $05 : STA.b $0D
  LDA.b $04 : CLC : ADC.b #$60 : STA.b $0E
  JSR GoronCast_EmitOam

  ; Tile 2: Bottom-right 8x8 at (X0 + (0 if flip else 8), Y_top + 16)
  LDA.b $05 : AND.b #$40 : BNE .bot2_flip
    REP #$20 : LDA.b $00 : CLC : ADC.w #$0008 : STA.b $08 : BRA .bot2_y
.bot2_flip
  REP #$20 : LDA.b $00 : STA.b $08
.bot2_y
  LDA.b $06 : CLC : ADC.w #$0010 : STA.b $0A
  SEP #$20
  STZ.b $0C
  LDA.b $05 : STA.b $0D
  LDA.b $04 : CLC : ADC.b #$61 : STA.b $0E
  JSR GoronCast_EmitOam

  ; Pose-specific extra 8x8 wings & top crests (CHR $70-$74)
  STZ.b $0C
  LDA.b $04 : LSR A ; 0..7 pose_slot
  BEQ .pose0_elder_f
  CMP.b #$01 : BEQ .pose1_elder_s
  CMP.b #$02 : BEQ .pose2_merch_f
  CMP.b #$03 : BEQ .pose3_merch_s
  CMP.b #$04 : BEQ .pose4_guard_f
  CMP.b #$05 : BEQ .pose5_guard_s
  CMP.b #$06 : BEQ .pose6_child_f
  BRA .pad_slots ; pose 7 (Child Side) needs 0 extra tiles

.pose0_elder_f
  LDA.b #$70 : STA.b $0E
  REP #$20 : LDA.b $06 : CLC : ADC.w #13 : STA.b $0A : SEP #$20
  JSR .emit_wing_pair
  LDA.b #$71 : STA.b $0E
  REP #$20 : LDA.b $06 : CLC : ADC.w #4  : STA.b $0A : SEP #$20
  JSR .emit_wing_pair
  BRA .pad_slots

.pose2_merch_f
.pose4_guard_f
  LDA.b #$70 : STA.b $0E
  REP #$20 : LDA.b $06 : CLC : ADC.w #13 : STA.b $0A : SEP #$20
  JSR .emit_wing_pair
  BRA .pad_slots

.pose6_child_f
  LDA.b #$71 : STA.b $0E
  REP #$20 : LDA.b $06 : CLC : ADC.w #8  : STA.b $0A : SEP #$20
  JSR .emit_wing_pair
  BRA .pad_slots

.pose1_elder_s
  LDA.b #$72 : STA.b $0E
  LDA.b #$00
  JSR .emit_side_crest
  BRA .pad_slots

.pose3_merch_s
  LDA.b #$73 : STA.b $0E
  LDA.b #$08
  JSR .emit_side_crest
  BRA .pad_slots

.pose5_guard_s
  LDA.b #$74 : STA.b $0E
  LDA.b #$00
  JSR .emit_side_crest

.pad_slots
  ; Hide any trailing unused slots (0..6 -> Y < 28) cleanly, leaving slot 7 for Sprite_DrawShadow
  CPY.b #28 : BCS .draw_done
    REP #$20 : STZ.b $08 : LDA.w #$00F0 : STA.b $0A : SEP #$20
    STZ.b $0C
    LDA.b #!GoronCast_PropRight : STA.b $0D
    LDA.b #$7F : STA.b $0E
    JSR GoronCast_EmitOam
    BRA .pad_slots

.draw_done
  PLA : STA.b $05
  PLA : STA.b $04
  SEC
  RTS

; Emit symmetric L/R 8x8 wing pair at current $0A (Y) and $0E (CHR).
.emit_wing_pair
  REP #$20 : LDA.b $00 : SEC : SBC.w #$0008 : STA.b $08 : SEP #$20
  LDA.b #!GoronCast_PropRight : STA.b $0D
  JSR GoronCast_EmitOam
  REP #$20 : LDA.b $00 : CLC : ADC.w #$0010 : STA.b $08 : SEP #$20
  LDA.b #!GoronCast_PropLeft  : STA.b $0D
  JMP GoronCast_EmitOam

; Emit single 8x8 side crest tip at Y_top - 8. In: A = right-facing dx (0 or 8), $0E = CHR, $05 = prop.
.emit_side_crest
  PHA
  LDA.b $05 : AND.b #$40 : BEQ .crest_norm
    PLA : EOR.b #$08 : BRA .crest_x
.crest_norm
  PLA
.crest_x
  REP #$20
  AND.w #$00FF : CLC : ADC.b $00 : STA.b $08
  LDA.b $06 : SEC : SBC.w #$0008 : STA.b $0A
  SEP #$20
  LDA.b $05 : STA.b $0D
  JMP GoronCast_EmitOam
}

; ==============================================================================
; 8-Stage NMI Slot 1 Linear 4BPP Uploader (Chained after WaywardNpc_NmiUpload)
; Streams 2,048 B (128x32 linear CHR $40-$7F) in 8 stages x 256 B/f:
;   $80..$87 -> VRAM word ($5400 + stage * $80) -> $01 (complete!).
; Entry: called via JML from WaywardNpc_NmiUpload; preserves A, X, Y, P, DBR.
;        Restores DMA0 ($4304=$7E, $4302=$0ADC).
; ==============================================================================
GoronCast_NmiUpload:
{
  PHP : SEP #$20 : PHA
  LDA.l GoronCast_VramState : BPL .fast_exit

  LDA.b $10 : CMP.b #$07 : BEQ .mod_ok
  CMP.b #$09 : BEQ .mod_ok
  CMP.b #$0B : BEQ .mod_ok
.fast_exit
  PLA : PLP
  if defined("MM_DEKU_CAST_NMI_UPLOAD")
    JML MmDeku_NmiUpload
  else
    RTL
  endif

.mod_ok
  PHB : PEA.w $0000 : PLB : PLB ; Bank $64 requires DBR=$00 for WRAM & MMIO DMA!
if defined("WAYWARD_WRAM_DEFINED")
  LDA.b #$00 : STA.l WaywardNpc_VramState
endif
if defined("HYLIAN_GUARD_WRAM_DEFINED")
  LDA.b #$00 : STA.l HylianGuard_VramState
endif
if defined("MM_DEKU_WRAM_DEFINED")
  LDA.b #$00 : STA.l MmDeku_VramState
endif

  REP #$30
  PHA : PHX : PHY
  SEP #$20

  ; Stage index s = GoronCast_VramState & #$07 (0..7)
  LDA.l GoronCast_VramState : AND.b #$07
  PHA ; save stage s (8-bit)
  REP #$20
  AND.w #$0007
  PHA
  ; Source offset = s << 8
  XBA : CLC : ADC.w #GoronCast_GfxStart : TAY
  ; VRAM word address = $5400 + (s << 7)
  PLA : ASL #7 : CLC : ADC.w #$5400 : TAX
  SEP #$20

  LDA.b #GoronCast_GfxStart>>16 : STA.w $4304
  STX.w $2116
  STY.w $4302
  REP #$20
  LDA.w #$0100 : STA.w $4305 ; 256 bytes linear burst
  SEP #$20
  LDA.b #$01 : STA.w $420B

  ; Advance stage: $80..$86 -> +1, $87 (stage 7) -> $01 (live!)
  PLA
  CMP.b #$07 : BEQ .mark_live
    ORA.b #$80 : INC A : STA.l GoronCast_VramState
    BRA .restore
.mark_live
  LDA.b #$01 : STA.l GoronCast_VramState

.restore
  LDA.b #$7E : STA.w $4304
  REP #$20
  LDA.w $0ADC : STA.w $4302
  REP #$30
  PLY : PLX : PLA
  SEP #$20
  PLB
  PLA : PLP
  RTL
}

GoronCast_GfxStart:
  incbin "Data/graphics/npcs/goron_villager_cast.4bpp"
GoronCast_GfxEnd:

assert GoronCast_GfxEnd-GoronCast_GfxStart == $0800, "GoronCast GFX must be 2048 bytes (128x32 linear)"
assert (GoronCast_GfxStart>>16) == ((GoronCast_GfxEnd-1)>>16), "GoronCast DMA source crossed bank"

; Reserved OW Subtype Selector table (9 x 7-byte entries + $FF terminator = 64 B,
; $FF-filled so unlisted OW actors like Kalyxo RockMeat Guard remain unaffected).
; Entry format: db area_id, subtype, facing : dw world_x, world_y
GoronCast_OwAreaTable:
  fillbyte $FF : fill 64
GoronCast_OwAreaTableEnd:
assert GoronCast_OwAreaTableEnd-GoronCast_OwAreaTable == 64

GoronCast_Bank64End:
print "GoronCast Bank $64 end PC: ", pc, " (", dec(GoronCast_Bank64End-GoronCast_Bank64Start), " bytes)"
assert pc() <= $650000, "GoronCast exceeded reserved Bank $64 ($648000-$64FFFF)"

pullpc

; ==============================================================================
; Goron Villager Cast (Bank $64, Slot 1 NMI 4BPP Streamer, $F2 Subtypes 3-6)
;
; Implements Set B MM Snowhead Gorons + Additional MM Kalyxo Goron as $F2
; subtypes 3..6 while preserving Set A ($85 Kalyxo RockMeat guard, $8B Eon
; Goron, D6/D7 Bombchu, and SprSubtype==2 Punching Goron 3BPP $FA) untouched:
;   - $03 = Goron Elder      (24x31, padded 24x32)       [Placeholder Msg $01B0]
;   - $04 = MM Kalyxo Goron  (24x32, additional!)        [Placeholder Msg $01B1]
;   - $05 = Darmani III      (22x34, sprite staged)      [Placeholder Msg $01A7]
;   - $06 = Elder's Son      (16x22)                     [Placeholder Msg $01A8]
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
;   - Palette: Dedicated 15 lossless MM2.png BGR555 colors synced into SP-6
;     (PALB_SPR6A+2 / PAL_SPR6A+2, OAM attr $2D / $6D H-flip) via
;     LoadDayNightPaletteEffect (zero color compromise vs LW SP3/SP4).
; ==============================================================================

!GORON_CAST_NMI_UPLOAD  = 1
!GORON_CAST_NMI_DEFINED = 1

!Sub_Goron_Elder    = $03
!Sub_Goron_MmKalyxo = $04
!Sub_Goron_Darmani  = $05
!Sub_Goron_Son      = $06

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
if defined("NMI_ARBITER_DEFINED")
  LDA.l Slot1_ActiveOwner : CMP.b #!Slot1Owner_GoronCast : BNE .need
endif
  JSR GoronCast_GetAreaKey
  CMP.l GoronCast_LastArea : BNE .need
  TYA : CMP.l GoronCast_LastInd : BNE .need
  RTS

.need
  JSR GoronCast_GetAreaKey
  STA.l GoronCast_LastArea
  TYA : STA.l GoronCast_LastInd
if defined("NMI_ARBITER_DEFINED")
  PHP : REP #$30 : PHX : PHY
  LDA.l GoronCast_LastInd : XBA : AND.w #$FF00
  PHA
  LDA.l GoronCast_LastArea : AND.w #$00FF
  ORA 1, S : TAX
  PLA
  LDY.w #$0000
  SEP #$20
  LDA.b #!Slot1Owner_GoronCast
  JSL Slot1_Acquire
  REP #$30 : PLY : PLX : PLP
else
  LDA.b #$80 : STA.l GoronCast_VramState
endif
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

; Dedicated 15 exact lossless BGR555 words from MM2.png union for SP-6 C1..C15
GoronCast_PaletteTable:
  dw $14A5, $150E, $21F4, $42DB, $5F9F ; C1-C5: dark outline + warm ochre/sandstone skin ramp
  dw $7FFF, $31DB, $529F               ; C6-C8: crisp white beard/crest + Elder coral/rose mouth
  dw $1D09, $254B, $35CF, $39CE, $4E95 ; C9-C13: Darmani III charcoal -> light silver stone ramp
  dw $675B, $294A                      ; C14-C15: Darmani pale highlight + spare deep charcoal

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
  CMP.b #!Sub_Goron_Son+1 : BCS .none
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

; Per-subtype OAM slot reservations (body pieces + 1 shadow slot)
GoronCast_SubOamCount:
  db $07, $07, $09, $04 ; Sub 3 Elder, Sub 4 MM Kalyxo, Sub 5 Darmani, Sub 6 Elder Son

GoronCast_SubPieceOffset:
  db $00, $1F, $3E, $67 ; Byte offsets into GoronCast_PieceTable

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
  CMP.b #!Sub_Goron_Son+1 : BCS .not_cast
    STZ.w SprMiscA, X
    BRA .handle

.try_ow
  CMP.b #$00 : BNE .not_cast
  JSR GoronCast_ResolveOwSubtype : BCC .not_cast

.handle
  LDA.w SprSubtype, X : SEC : SBC.b #!Sub_Goron_Elder
  PHX : TAX : LDA.l GoronCast_SubOamCount, X : PLX
  STA.b $00
  LDA.w SprNbrOAM, X : AND.b #$E0 : ORA.b $00 : STA.w SprNbrOAM, X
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
  CMP.b #!Sub_Goron_Son+1 : BCS .exit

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
  CMP.b #!Sub_Goron_MmKalyxo : BEQ .msg_kalyxo
  CMP.b #!Sub_Goron_Darmani  : BEQ .msg_darmani
  %ShowSolicitedMessage($01A8) ; Sub 6 Elder's Son
  RTS
.msg_elder
  %ShowSolicitedMessage($01B0)
  RTS
.msg_kalyxo
  %ShowSolicitedMessage($01B1)
  RTS
.msg_darmani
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

  ; Compute grounded screen XY in $00/$01 (X0) and $02/$03 (Y0) for shadow & draw
  LDA.w SprX, X : STA.b $00 : LDA.w SprXH, X : STA.b $01
  LDA.w SprY, X : STA.b $02 : LDA.w SprYH, X : STA.b $03
  REP #$20
  LDA.b $00 : SEC : SBC.b $E2 : STA.b $00
  LDA.b $02 : SEC : SBC.b $E8 : STA.b $02
  ; $06/7 = Y_base = Y0 - (SprFrame & 1) (keeps grounded $02 intact for shadow)
  SEP #$20
  LDA.w SprFrame, X : AND.b #$01
  REP #$20
  AND.w #$0001 : EOR.w #$FFFF : INC A ; 0 or -1
  CLC : ADC.b $02
  STA.b $06
  SEP #$20

  ; Facing 2 (Link to left) sets H-flip ($40) / attr $6D; facing 0/1 uses normal $2D
  LDA.w SprMiscA, X : AND.b #$03 : CMP.b #$02 : BNE .normal_facing
    LDA.b #$40              : STA.b $04
    LDA.b #!GoronCast_PropLeft : BRA .prop_ready
.normal_facing
  STZ.b $04
  LDA.b #!GoronCast_PropRight
.prop_ready
  STA.b $05

  ; Select piece table offset for subtype 3..6 and switch X to ROM piece offset
  LDA.w SprSubtype, X : SEC : SBC.b #!Sub_Goron_Elder
  PHX : TAX : LDA.l GoronCast_SubPieceOffset, X : TAX
  LDY.b #$00

.piece_loop
  LDA.l GoronCast_PieceTable, X : CMP.b #$80 : BEQ .pieces_done
  LDA.b $04 : BNE .use_dx_flip
    LDA.l GoronCast_PieceTable+0, X : BRA .dx_ready
.use_dx_flip
  LDA.l GoronCast_PieceTable+1, X
.dx_ready
  REP #$20
  AND.w #$00FF
  BIT.w #$0080 : BEQ .dx_pos
    ORA.w #$FF00
.dx_pos
  CLC : ADC.b $00 : STA.b $08
  SEP #$20

  LDA.l GoronCast_PieceTable+2, X
  REP #$20
  AND.w #$00FF
  BIT.w #$0080 : BEQ .dy_pos
    ORA.w #$FF00
.dy_pos
  CLC : ADC.b $06 : STA.b $0A
  SEP #$20

  LDA.l GoronCast_PieceTable+4, X : STA.b $0C
  LDA.b $05                       : STA.b $0D
  LDA.l GoronCast_PieceTable+3, X : STA.b $0E
  JSR GoronCast_EmitOam

  INX #5
  BRA .piece_loop

.pieces_done
  PLX
  PLA : STA.b $05
  PLA : STA.b $04
  SEC
  RTS
}

; Table-driven OAM pieces: db dx_norm, dx_flip, dy_off, chr, size ($02=16x16, $00=8x8)
; Terminated per subtype by $80. Offsets verified at assemble time.
GoronCast_PieceTable:
GoronCast_PieceElder: ; 6 pieces = 30 B + $80 -> next offset $1F (31)
  db (-4)&$FF, 4,         (-16)&$FF, $40, $02
  db (-4)&$FF, 4,         0,         $60, $02
  db 12,       (-4)&$FF,  (-16)&$FF, $42, $00
  db 12,       (-4)&$FF,  (-8)&$FF,  $52, $00
  db 12,       (-4)&$FF,  0,         $62, $00
  db 12,       (-4)&$FF,  8,         $72, $00
  db $80

GoronCast_PieceMmKalyxo: ; 6 pieces = 30 B + $80 -> next offset $3E (62)
  db (-4)&$FF, 4,         (-16)&$FF, $43, $02
  db (-4)&$FF, 4,         0,         $63, $02
  db 12,       (-4)&$FF,  (-16)&$FF, $45, $00
  db 12,       (-4)&$FF,  (-8)&$FF,  $55, $00
  db 12,       (-4)&$FF,  0,         $65, $00
  db 12,       (-4)&$FF,  8,         $75, $00
  db $80

GoronCast_PieceDarmani: ; 8 pieces = 40 B + $80 -> next offset $67 (103)
  db (-4)&$FF, 4,         (-18)&$FF, $46, $02
  db (-4)&$FF, 4,         (-2)&$FF,  $66, $02
  db 12,       (-4)&$FF,  (-18)&$FF, $48, $00
  db 12,       (-4)&$FF,  (-10)&$FF, $58, $00
  db 12,       (-4)&$FF,  (-2)&$FF,  $68, $00
  db 12,       (-4)&$FF,  6,         $78, $00
  db 4,        4,         14,        $7E, $00
  db 12,       (-4)&$FF,  14,        $7F, $00
  db $80

GoronCast_PieceSon: ; 3 pieces = 15 B + $80 -> total 119 B
  db 0,        0,         (-6)&$FF,  $49, $02
  db 0,        8,         10,        $69, $00
  db 8,        0,         10,        $6A, $00
  db $80

assert GoronCast_PieceMmKalyxo-GoronCast_PieceTable == $1F
assert GoronCast_PieceDarmani-GoronCast_PieceTable  == $3E
assert GoronCast_PieceSon-GoronCast_PieceTable      == $67

; ==============================================================================
; 8-Stage NMI Slot 1 Linear 4BPP Uploader (Chained after WaywardNpc_NmiUpload)
; Streams 2,048 B (128x32 linear CHR $40-$7F) in 8 stages x 256 B/f:
;   $80..$87 -> VRAM word ($5400 + stage * $80) -> $01 (complete!).
; Entry: called via JML from WaywardNpc_NmiUpload; preserves A, X, Y, P, DBR.
;        Restores DMA0 ($4304=$7E, $4302=$0ADC).
; ==============================================================================
GoronCast_NmiUpload:
if defined("NMI_ARBITER_DEFINED")
  JML NmiArbiter_RunSlot1

; Arbiter-invoked 1-stage (256 B) VRAM uploader.
; Entry: M=8, X=16, DBR=$00. Returns updated GoronCast_VramState in A (M=8, X=16, DBR=$00).
GoronCast_ArbiterStage:
endif
{
if defined("NMI_ARBITER_DEFINED")
  REP #$30
  PHX : PHY
  SEP #$20
else
  PHP : SEP #$20 : PHA
  LDA.l GoronCast_VramState : BPL .fast_exit

  LDA.b $10 : CMP.b #$07 : BEQ .mod_ok
  CMP.b #$09 : BEQ .mod_ok
  CMP.b #$0B : BEQ .mod_ok
.fast_exit
  PLA : PLP
  if defined("MM_DEKU_CAST_NMI_UPLOAD")
    JML MmDeku_NmiUpload
  elseif defined("SEA_ZORA_CAST_NMI_UPLOAD")
    JML SeaZoraCast_NmiUpload
  elseif defined("MM_HMS_NMI_UPLOAD")
    JML MmHms_NmiUpload
  elseif defined("KOROK_NMI_DEFINED")
    JML Korok_NmiUpload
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
if defined("SEA_ZORA_CAST_WRAM_DEFINED")
  LDA.b #$00 : STA.l SeaZoraCast_VramState
endif
if defined("MM_HMS_WRAM_DEFINED")
  LDA.b #$00 : STA.l MmHms_VramState
endif

  REP #$30
  PHA : PHX : PHY
  SEP #$20
endif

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

  LDA.b #$80 : STA.w $2115
  LDA.b #GoronCast_GfxStart>>16 : STA.w $4304
  STX.w $2116
  STY.w $4302
  REP #$20
  LDA.w #$1801 : STA.w $4300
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
if defined("NMI_CUSTOM_DMA_WRAM_DEFINED")
  LDA.b #$01 : STA.l Nmi_CustomDmaUsed
endif
  LDA.b #$7E : STA.w $4304
  REP #$20
  LDA.w $0ADC : STA.w $4302
if defined("NMI_ARBITER_DEFINED")
  REP #$30
  PLY : PLX
  SEP #$20
  LDA.l GoronCast_VramState
  RTL
else
  REP #$30
  PLY : PLX : PLA
  SEP #$20
  PLB
  PLA : PLP
  RTL
endif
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

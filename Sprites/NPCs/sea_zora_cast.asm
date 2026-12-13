; ==============================================================================
; Sea Zora + Shipyard Docker Cast (Bank $67, Slot 1 NMI 4BPP Streamer, $B8 Sub $08-$0C)
;
; Implements re-paletted Majora's Mask Sea Zora cast + Minish Cap Shipyard Docker
; as Sprite $B8 (Zora) subtypes $08..$0C while leaving existing D4 Zoras, Room
; $0105 Zora Princess, Room $009A Flippers Keeper, SW $90 LyraTempleZora ($E7),
; and vanilla LW $1E / unlisted OW $B8 actors 100% untouched:
;   - $0C = Tall Zora Elder     (Front/Side, 20x21)        [Placeholder Msg $01A4]
;   - $08 = Indigo-Go Guitarist (Animated Strum F0/F1)     [Placeholder Msg $01A5]
;   - $09 = Sea Zora Citizen    (Front/Side, 16x20)        [Placeholder Msg $01A6]
;   - $0A = Deep-Sea Sentinel   (Patrol Front / Swimmer)   [Placeholder Msg $01A4]
;   - $0B = MC Shipyard Docker  (Front 28x32 / Side 16x32) [Placeholder Msg $01A5]
;
; Hardware & Bank Rules:
;   - Entire module lives in LoROM Bank $67 ($678000-$67FFFF) via pushpc/pullpc;
;     zero bytes emitted into Banks $2B, $30, $31, $32, $64, $65, or $66.
;   - LoROM banks $40-$6F mirror ROM at $0000-$7FFF (NEVER execute PHK : PLB).
;     Hooks force DBR = $00 (PHB : PEA.w $0000 : PLB : PLB ... PLB) and read
;     all Bank $67 ROM tables via 24-bit LDA.l.
;   - VRAM: 2,048 B linear 128x32 sheet streamed into Slot 1 ($5400-$57FF,
;     CHR $40-$7F) in 8 NMI stages x 256 B/f, mutually excluding WaywardNpc,
;     HylianGuard, GoronCast, and MmDeku on Slot 1.
;   - Palette: Uses Oracle's universal LW SP2 (OAM Pal 2: attr $25 / $65 H-flip),
;     keeping zero CGRAM conflicts with live ROM Sea Zoras or Day/Night tinting.
; ==============================================================================

!SEA_ZORA_CAST_NMI_UPLOAD  = 1
!SEA_ZORA_CAST_NMI_DEFINED = 1

; Elder is $0C, not $07: in a dungeon sprite list, subtype low bits %111
; (byte 1 bits 5-7) mark an overlord, so a $07 room sprite spawned an
; out-of-range overlord and crashed the Sea Zora hall (BRK in Overlord_Main).
!Sub_SeaZora_Guitarist = $08
!Sub_SeaZora_Citizen   = $09
!Sub_SeaZora_Sentinel  = $0A
!Sub_SeaZora_Docker    = $0B
!Sub_SeaZora_Elder     = $0C
!Sub_SeaZora_First     = $08
!Sub_SeaZora_Last      = $0C
assert (!Sub_SeaZora_Elder&$07) != $07 && (!Sub_SeaZora_Guitarist&$07) != $07, "Hall cast subtypes must not use overlord bits %111"

!SeaZoraCast_PropRight = $25 ; prio=2 ($20) | SP2 ($04) | OBJ page 1 ($01)
!SeaZoraCast_PropLeft  = $65 ; H-flip ($40) | $25

pushpc
org $678000 ; @manifest-org-bank=$67
SeaZoraCast_Bank67Start:

; ------------------------------------------------------------------------------
; Compute area/room key for Slot 1 VRAM cache tracking.
; Out: A = $8A (OW) or $A0 (UW); Y = $00 (OW) or ($80 | ($A1 & 1)) (UW).
; Preserves X; requires DBR = $00.
; ------------------------------------------------------------------------------
SeaZoraCast_GetAreaKey:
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
; Preserves X; requires DBR = $00.
; ------------------------------------------------------------------------------
SeaZoraCast_EnsureVram:
{
  LDA.l SeaZoraCast_VramState : BEQ .need
if defined("NMI_ARBITER_DEFINED")
  LDA.l Slot1_ActiveOwner : CMP.b #!Slot1Owner_SeaZoraCast : BNE .need
endif
  JSR SeaZoraCast_GetAreaKey
  CMP.l SeaZoraCast_LastArea : BNE .need
  TYA : CMP.l SeaZoraCast_LastInd : BNE .need
  RTS

.need
  JSR SeaZoraCast_GetAreaKey
  STA.l SeaZoraCast_LastArea
  TYA : STA.l SeaZoraCast_LastInd
if defined("NMI_ARBITER_DEFINED")
  PHP : REP #$30 : PHX : PHY
  LDA.l SeaZoraCast_LastInd : XBA : AND.w #$FF00
  PHA
  LDA.l SeaZoraCast_LastArea : AND.w #$00FF
  ORA 1, S : TAX
  PLA
  LDY.w #$0000
  SEP #$20
  LDA.b #!Slot1Owner_SeaZoraCast
  JSL Slot1_Acquire
  REP #$30 : PLY : PLX : PLP
else
  LDA.b #$80 : STA.l SeaZoraCast_VramState
endif
  LDA.b #$FF : STA.l SeaZoraCast_PalSynced : STA.l SeaZoraCast_PalInd : STA.l SeaZoraCast_PalHour
  RTS
}

; ------------------------------------------------------------------------------
; Overworld Subtype Selector (Area $8A + World X/Y -> Subtype $08..$0C).
; Entry: X = sprite slot, DBR = $00, M=8, X=8.
; Table row (7 B): db area_id, subtype, facing_and_flags : dw world_x, world_y
;   facing_and_flags: bits 0..1 = default facing (0=F, 1=R, 2=L), bit 7 = Swimmer
; Out  : C = 1 if resolved & SprSubtype/SprMiscA/SprMiscB written; C = 0 else.
; ------------------------------------------------------------------------------
SeaZoraCast_ResolveOwSubtype:
{
  LDA.b $1B : BEQ +
    JMP .none
  +
  PHX
  LDY.b #$00
.scan
  TYX
  LDA.l SeaZoraCast_OwAreaTable, X
  CMP.b #$FF : BNE +
    JMP .not_found
  +
  CMP.b $8A : BNE .next

  ; Compare |SprWorldX - entry_wx| < 16
  PLX : PHX
  LDA.w SprX, X : STA.b $00
  LDA.w SprXH, X : STA.b $01
  TYX
  REP #$20
  LDA.l SeaZoraCast_OwAreaTable+3, X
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
  LDA.l SeaZoraCast_OwAreaTable+5, X
  SEC : SBC.b $00
  BPL + : EOR.w #$FFFF : INC A : +
  CMP.w #16
  SEP #$20
  BCS .next

  ; Match found: clamp subtype cleanly to $08..$0C
  LDA.l SeaZoraCast_OwAreaTable+1, X : STA.b $00
  LDA.l SeaZoraCast_OwAreaTable+2, X : STA.b $01
  PLX
  LDA.b $00
  CMP.b #!Sub_SeaZora_First : BCC .none
  CMP.b #!Sub_SeaZora_Last+1 : BCS .none
  STA.w SprSubtype, X
  LDA.b $01 : AND.b #$03 : STA.w SprMiscA, X
  LDA.b $01 : AND.b #$80 : LSR #7 : STA.w SprMiscB, X
  SEC
  RTS

.next
  TYA : CLC : ADC.b #$07 : TAY
  JMP .scan

.not_found
  PLX
.none
  CLC
  RTS
}

; Per-subtype OAM slot reservations (max body pieces + 1 shadow slot)
SeaZoraCast_SubOamCount:
  db $08, $04, $04, $0A, $06 ; $08 Guitar, $09 Citizen, $0A Sentinel, $0B Docker, $0C Elder

; Byte offsets into SeaZoraCast_PieceTable for poses 0..9
SeaZoraCast_PoseOffsets:
  db $00, $1A, $2A, $44, $68, $78, $88, $98, $A3, $D1

; ------------------------------------------------------------------------------
; Hook called from Sprite_ZoraPrincess_Prep / Sprite_Zora_Prep (Bank $2C) via JML/JSL.
; Handles Subtypes $08..$0C (and OW table hits) directly; returns C=1 when
; claimed so Sprite_ZoraPrincess_Prep skips Room $0105/$7EF302 checks, else C=0.
; ------------------------------------------------------------------------------
SeaZoraCast_PrepHook:
{
  PHB : PEA.w $0000 : PLB : PLB
  SEP #$30

  LDA.w SprSubtype, X
  CMP.b #!Sub_SeaZora_First : BCC .try_ow
  CMP.b #!Sub_SeaZora_Last+1 : BCS .not_cast
    STZ.w SprMiscA, X
    STZ.w SprMiscB, X
    BRA .handle

.try_ow
  CMP.b #$00 : BNE .not_cast
  JSR SeaZoraCast_ResolveOwSubtype : BCC .not_cast

.handle
  LDA.w SprSubtype, X : SEC : SBC.b #!Sub_SeaZora_First
  PHX : TAX : LDA.l SeaZoraCast_SubOamCount, X : PLX
  STA.b $00
  LDA.w SprNbrOAM, X : AND.b #$E0 : ORA.b $00 : STA.w SprNbrOAM, X
  STZ.w SprDefl, X
  STZ.w SprTileDie, X
  STZ.w SprMiscE, X
  STZ.w SprAction, X
  STZ.w SprFrame, X
  STZ.w SprMiscC, X
  STZ.w SprMiscD, X
  STZ.w SprTimerA, X
  JSR SeaZoraCast_EnsureVram
  PLB
  SEC
  RTL

.not_cast
  PLB
  CLC
  RTL
}

; ------------------------------------------------------------------------------
; Hook called from Sprite_Zora_Long when SprSubtype is in $08..$0C.
; Streams Slot 1 VRAM, emits OAM + shadow, runs NPC animation/facing & dialogue.
; ------------------------------------------------------------------------------
SeaZoraCast_LongHook:
{
  PHB : PEA.w $0000 : PLB : PLB
  SEP #$30

  LDA.w SprSubtype, X
  CMP.b #!Sub_SeaZora_First : BCC .exit
  CMP.b #!Sub_SeaZora_Last+1 : BCS .exit

  JSR SeaZoraCast_EnsureVram
  JSR SeaZoraCast_Draw : BCC .skip_shadow
    JSL Sprite_DrawShadow
.skip_shadow

  JSL Sprite_CheckActive : BCC .exit
    JSR SeaZoraCast_Main

.exit
  PLB
  RTL
}

; ------------------------------------------------------------------------------
; NPC AI, Strumming/Bobbing Frame Update & Solicited Dialogue ($01A4-$01A6).
; Faces nearby player cleanly (0=Front, 1=Right, 2=Left). Requires DBR=$00, M=8, X=8.
; ------------------------------------------------------------------------------
SeaZoraCast_Main:
{
  JSL Sprite_PlayerCantPassThrough

  ; Guitarist ($08) & Swimmer ($0A/MiscB!=0) animate at ~16-frame cadence;
  ; standing cast gently breathes at ~32-frame cadence.
  LDA.w SprSubtype, X : CMP.b #!Sub_SeaZora_Guitarist : BEQ .fast_cadence
  CMP.b #!Sub_SeaZora_Sentinel : BNE .slow_cadence
  LDA.w SprMiscB, X : BNE .fast_cadence
.slow_cadence
  LDA.b $1A : LSR #5 : AND.b #$01 : STA.w SprFrame, X
  BRA .check_near
.fast_cadence
  LDA.b $1A : LSR #4 : AND.b #$01 : STA.w SprFrame, X

.check_near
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

  ; If Swimmer ($0A & MiscB!=0), turn left/right horizontally toward Link (never front).
  LDA.w SprSubtype, X : CMP.b #!Sub_SeaZora_Sentinel : BNE .not_swim_turn
  LDA.w SprMiscB, X : BEQ .not_swim_turn
  REP #$20
  LDA.b $00 : BPL .face_left
  BRA .face_right

.not_swim_turn
  REP #$20
  LDA.b $02 : LSR A : CMP.b $04 : BCC .face_front
  LDA.b $00 : BPL .face_left
.face_right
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
if defined("LYRA_SEA_QUESTS_DEFINED")
  ; $A2 Sea Zora Citizen owns the KoRL Regatta quest hook (LyraQ4_TrySeaZoraTalk).
  CMP.b #!Sub_SeaZora_Citizen : BNE .not_a2_regatta
  LDY.b $1B : BNE .not_a2_regatta
  LDY.b $8A : CPY.b #$A2 : BNE .not_a2_regatta
    JSL LyraQ4_TrySeaZoraTalk|$800000
    RTS
.not_a2_regatta
endif
  ; Post-D4 (Crystals bit 5): all Sea Zora cast acknowledge D4 completion ($01A6).
  ; Pre-D4: Guitarist ($08), non-$A2 Citizen ($09, e.g. Fishing Village $A0/$A1),
  ; and Docker ($0B, $99 Quay) give the Flippers hint ($01A5) only while Link
  ; lacks Flippers; otherwise show pre-D4 plea ($01A4) instead of spoiling $01A6.
  TAY
  LDA.l Crystals : AND.b #!Crystal_D4_ZoraTemple : BNE .msg_1a6
  CPY.b #!Sub_SeaZora_Elder    : BEQ .msg_1a4
  CPY.b #!Sub_SeaZora_Sentinel : BEQ .msg_1a4
  LDA.l Flippers : BEQ .msg_1a5
.msg_1a4
  LDA.b #$A4 : BRA .show_msg
.msg_1a5
  LDA.b #$A5 : BRA .show_msg
.msg_1a6
  LDA.b #$A6
.show_msg
  LDY.b #$01
  JSL Sprite_ShowSolicitedMessageIfPlayerFacing
if defined("CUTSCENE_DIRECTOR_DEFINED")
  JSL SeaZora_TalkFx|$800000
endif
  RTS
}

; ------------------------------------------------------------------------------
; OAM Emitter (screen-space clipping matching WaywardNpc_EmitOam / GoronCast_EmitOam).
; In : $08/9 = signed screen X, $0A/B = signed screen Y,
;      $0C   = OAM size ($02=16x16, $00=8x8), $0D = prop, $0E = CHR.
; Out: Y incremented by 4. Preserves X. Requires DBR=$00.
; ------------------------------------------------------------------------------
SeaZoraCast_EmitOam:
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
; Select pose index (0..9) and H-flip mask ($00 or $40) for Subtype/Facing/Frame.
; In : X = sprite slot, DBR=$00, M=8, X=8.
; Out: A = pose index (0..9), $04 = H-flip mask ($00 or $40). Clobbers Y.
; ------------------------------------------------------------------------------
SeaZoraCast_SelectPoseAndFlip:
{
  LDA.w SprSubtype, X
  CMP.b #!Sub_SeaZora_Elder     : BEQ .elder
  CMP.b #!Sub_SeaZora_Guitarist : BEQ .guitar
  CMP.b #!Sub_SeaZora_Citizen   : BEQ .citizen
  CMP.b #!Sub_SeaZora_Sentinel  : BEQ .sentinel

  ; $0B Docker: Front=8 (facing 0), Side=9 (facing 1/2; raw $4E faces LEFT so Right=1 flips!)
  LDA.w SprMiscA, X : AND.b #$03 : BEQ .docker_front
  CMP.b #$01 : BEQ .docker_flip_right
    STZ.b $04
    LDA.b #$09
    RTS
.docker_flip_right
  LDA.b #$40 : STA.b $04
  LDA.b #$09
  RTS
.docker_front
  STZ.b $04
  LDA.b #$08
  RTS

.elder ; $0C: Front=0, Side=1 (raw $42 faces RIGHT so Left=2 flips!)
  LDY.b #$00 : BRA .right_facing_pair
.citizen ; $09: Front=4, Side=5 (raw $48 faces RIGHT so Left=2 flips!)
  LDY.b #$04
.right_facing_pair
  STZ.b $04
  LDA.w SprMiscA, X : AND.b #$03 : BEQ .rfp_done
  INY
  CMP.b #$02 : BNE .rfp_done
    LDA.b #$40 : STA.b $04
.rfp_done
  TYA
  RTS

.guitar ; $08: F0=2 / F1=3 (facing 2=Left H-flips)
  LDA.w SprMiscA, X : AND.b #$03 : CMP.b #$02 : BEQ .guitar_flip
    STZ.b $04
    BRA .guitar_frame
.guitar_flip
  LDA.b #$40 : STA.b $04
.guitar_frame
  LDA.w SprFrame, X : AND.b #$01 : CLC : ADC.b #$02
  RTS

.sentinel ; $0A: MiscB==0 => Patrol=6 (symmetric); MiscB!=0 => Swimmer=7 (raw $4C faces LEFT so Right=1 flips!)
  LDA.w SprMiscB, X : BNE .swimmer
    STZ.b $04
    LDA.b #$06
    RTS
.swimmer
  LDA.w SprMiscA, X : AND.b #$03 : CMP.b #$01 : BEQ .swim_flip
    STZ.b $04
    LDA.b #$07
    RTS
.swim_flip
  LDA.b #$40 : STA.b $04
  LDA.b #$07
  RTS
}

; ------------------------------------------------------------------------------
; Draw active Sea Zora / Docker sprite when Slot 1 VRAM is live ($01).
; Preserves DP $00-$05 (Sprite_PrepOamCoord outputs) so Sprite_DrawShadow aligns.
; Out: Carry Set if drawn (caller draws shadow), Carry Clear if hidden/streaming.
; ------------------------------------------------------------------------------
SeaZoraCast_Draw:
{
  LDA.l SeaZoraCast_VramState : CMP.b #$01 : BNE .skip
  JSL Sprite_PrepOamCoord : BCC .on_screen
.skip
  CLC
  RTS

.on_screen
  JSL Sprite_OAM_AllocateDeferToPlayer

  LDA.b $04 : PHA
  LDA.b $05 : PHA

  ; Compute grounded screen XY in $00/$01 (X0) and $02/$03 (Y0)
  LDA.w SprX, X : STA.b $00 : LDA.w SprXH, X : STA.b $01
  LDA.w SprY, X : STA.b $02 : LDA.w SprYH, X : STA.b $03
  REP #$20
  LDA.b $00 : SEC : SBC.b $E2 : STA.b $00
  LDA.b $02 : SEC : SBC.b $E8 : STA.b $02
  SEP #$20

  ; Guitarist keeps grounded $02 without vertical bob; others bob 1px upward on frame 1
  LDA.w SprSubtype, X : CMP.b #!Sub_SeaZora_Guitarist : BEQ .no_bob
    LDA.w SprFrame, X : AND.b #$01
    BRA .apply_bob
.no_bob
  LDA.b #$00
.apply_bob
  REP #$20
  AND.w #$0001 : EOR.w #$FFFF : INC A ; 0 or -1
  CLC : ADC.b $02
  STA.b $06
  SEP #$20

  JSR SeaZoraCast_SelectPoseAndFlip
  ; $05 = base property ($25 | $04) before per-piece $40 XOR
  PHA
  LDA.b #!SeaZoraCast_PropRight : ORA.b $04 : STA.b $05
  PLA

  PHX
  TAX : LDA.l SeaZoraCast_PoseOffsets, X : TAX
  LDY.b #$00

.piece_loop
  LDA.l SeaZoraCast_PieceTable, X : CMP.b #$80 : BEQ .pieces_done
  LDA.b $04 : BNE .use_dx_flip
    LDA.l SeaZoraCast_PieceTable+0, X : BRA .dx_ready
.use_dx_flip
  LDA.l SeaZoraCast_PieceTable+1, X
.dx_ready
  REP #$20
  AND.w #$00FF
  BIT.w #$0080 : BEQ .dx_pos
    ORA.w #$FF00
.dx_pos
  CLC : ADC.b $00 : STA.b $08
  SEP #$20

  LDA.l SeaZoraCast_PieceTable+2, X
  REP #$20
  AND.w #$00FF
  BIT.w #$0080 : BEQ .dy_pos
    ORA.w #$FF00
.dy_pos
  CLC : ADC.b $06 : STA.b $0A
  SEP #$20

  LDA.l SeaZoraCast_PieceTable+4, X
  PHA
  AND.b #$03 : STA.b $0C ; OAM size ($02=16x16, $00=8x8)
  PLA
  AND.b #$40 : EOR.b $05 : STA.b $0D ; property XOR per-piece mirror bit
  LDA.l SeaZoraCast_PieceTable+3, X : STA.b $0E
  JSR SeaZoraCast_EmitOam

  INX #5
  BRA .piece_loop

.pieces_done
  PLX
  PLA : STA.b $05
  PLA : STA.b $04
  SEC
  RTS
}

; Table-driven OAM pieces: db dx_norm, dx_flip, dy_off, chr, flags (size | $40 mirror)
; Terminated per pose by $80. Offsets verified at assemble time.
SeaZoraCast_PieceTable:
SeaZoraCast_PoseElderF: ; Pose 0 (5 pcs = 25 B + $80 -> $1A)
  db 0,        0,        (-5)&$FF,  $40, $02
  db 0,        8,        11,        $60, $00
  db 8,        0,        11,        $61, $00
  db (-8)&$FF, 16,       7,         $70, $00
  db 16,       (-8)&$FF, 7,         $70, $40
  db $80

SeaZoraCast_PoseElderS: ; Pose 1 (3 pcs = 15 B + $80 -> $2A)
  db 0,        0,        (-5)&$FF,  $42, $02
  db 0,        8,        11,        $62, $00
  db 8,        0,        11,        $63, $00
  db $80

SeaZoraCast_PoseGuitarF0: ; Pose 2 (5 pcs = 25 B + $80 -> $44)
  db (-8)&$FF, 16,       0,         $71, $00
  db (-8)&$FF, 16,       8,         $72, $00
  db 0,        0,        (-6)&$FF,  $44, $02
  db 0,        8,        10,        $64, $00
  db 8,        0,        10,        $65, $00
  db $80

SeaZoraCast_PoseGuitarF1: ; Pose 3 (7 pcs = 35 B + $80 -> $68; $73/$74 drawn ahead of $44!)
  db (-8)&$FF, 16,       0,         $71, $00
  db (-8)&$FF, 16,       8,         $72, $00
  db 0,        8,        6,         $73, $00
  db 8,        0,        6,         $74, $00
  db 0,        0,        (-6)&$FF,  $44, $02
  db 0,        8,        10,        $64, $00
  db 8,        0,        10,        $65, $00
  db $80

SeaZoraCast_PoseCitizenF: ; Pose 4 (3 pcs = 15 B + $80 -> $78)
  db 0,        0,        (-4)&$FF,  $46, $02
  db 0,        8,        12,        $66, $00
  db 8,        0,        12,        $67, $00
  db $80

SeaZoraCast_PoseCitizenS: ; Pose 5 (3 pcs = 15 B + $80 -> $88)
  db 0,        0,        (-4)&$FF,  $48, $02
  db 0,        8,        12,        $68, $00
  db 8,        0,        12,        $69, $00
  db $80

SeaZoraCast_PoseSentinel: ; Pose 6 (3 pcs = 15 B + $80 -> $98)
  db 0,        0,        (-8)&$FF,  $4A, $02
  db 0,        8,        8,         $6A, $00
  db 8,        0,        8,         $6B, $00
  db $80

SeaZoraCast_PoseSwimmer: ; Pose 7 (2 pcs = 10 B + $80 -> $A3)
  db 0,        0,        (-2)&$FF,  $4C, $02
  db 16,       (-8)&$FF, 0,         $75, $00
  db $80

SeaZoraCast_PoseDockerF: ; Pose 8 (9 pcs = 45 B + $80 -> $D1)
  db 0,        8,        (-16)&$FF, $76, $00
  db 8,        0,        (-16)&$FF, $77, $00
  db 0,        0,        (-8)&$FF,  $6C, $02
  db (-8)&$FF, 16,       (-7)&$FF,  $78, $00
  db (-8)&$FF, 16,       1,         $79, $00
  db 16,       (-8)&$FF, (-7)&$FF,  $78, $40
  db 16,       (-8)&$FF, 1,         $79, $40
  db 0,        8,        8,         $7A, $00
  db 8,        0,        8,         $7B, $00
  db $80

SeaZoraCast_PoseDockerS: ; Pose 9 (2 pcs = 10 B + $80 -> total 220 B)
  db 0,        0,        (-16)&$FF, $4E, $02
  db 0,        0,        0,         $6E, $02
  db $80

assert SeaZoraCast_PoseElderS-SeaZoraCast_PieceTable   == $1A
assert SeaZoraCast_PoseGuitarF0-SeaZoraCast_PieceTable == $2A
assert SeaZoraCast_PoseGuitarF1-SeaZoraCast_PieceTable == $44
assert SeaZoraCast_PoseCitizenF-SeaZoraCast_PieceTable == $68
assert SeaZoraCast_PoseCitizenS-SeaZoraCast_PieceTable == $78
assert SeaZoraCast_PoseSentinel-SeaZoraCast_PieceTable == $88
assert SeaZoraCast_PoseSwimmer-SeaZoraCast_PieceTable  == $98
assert SeaZoraCast_PoseDockerF-SeaZoraCast_PieceTable  == $A3
assert SeaZoraCast_PoseDockerS-SeaZoraCast_PieceTable  == $D1

; ==============================================================================
; 8-Stage NMI Slot 1 Linear 4BPP Uploader (Chained via WaywardNpc_NmiUpload)
; Streams 2,048 B (128x32 linear CHR $40-$7F) in 8 stages x 256 B/f:
;   $80..$87 -> VRAM word ($5400 + stage * $80) -> $01 (complete!).
; Entry: called via JML; preserves A, X, Y, P, DBR. Restores DMA0 ($4304=$7E, $4302=$0ADC).
; ==============================================================================
SeaZoraCast_NmiUpload:
if defined("NMI_ARBITER_DEFINED")
  JML NmiArbiter_RunSlot1

; Arbiter-invoked 1-stage (256 B) VRAM uploader.
; Entry: M=8, X=16, DBR=$00. Returns updated SeaZoraCast_VramState in A (M=8, X=16, DBR=$00).
SeaZoraCast_ArbiterStage:
endif
{
if defined("NMI_ARBITER_DEFINED")
  REP #$30
  PHX : PHY
  SEP #$20
else
  PHP : SEP #$20 : PHA
  LDA.l SeaZoraCast_VramState : BPL .fast_exit

  LDA.b $10 : CMP.b #$07 : BEQ .mod_ok
  CMP.b #$09 : BEQ .mod_ok
  CMP.b #$0B : BEQ .mod_ok
.fast_exit
  PLA : PLP
if defined("MM_HMS_NMI_UPLOAD")
  JML MmHms_NmiUpload
elseif defined("KOROK_NMI_DEFINED")
  JML Korok_NmiUpload
else
  RTL
endif

.mod_ok
  PHB : PEA.w $0000 : PLB : PLB ; Bank $67 requires DBR=$00 for WRAM & MMIO DMA!
if defined("WAYWARD_WRAM_DEFINED")
  LDA.b #$00 : STA.l WaywardNpc_VramState
endif
if defined("HYLIAN_GUARD_WRAM_DEFINED")
  LDA.b #$00 : STA.l HylianGuard_VramState
endif
if defined("GORON_CAST_WRAM_DEFINED")
  LDA.b #$00 : STA.l GoronCast_VramState
endif
if defined("MM_DEKU_WRAM_DEFINED")
  LDA.b #$00 : STA.l MmDeku_VramState
endif
if defined("MM_HMS_WRAM_DEFINED")
  LDA.b #$00 : STA.l MmHms_VramState
endif

  REP #$30
  PHA : PHX : PHY
  SEP #$20
endif

  ; Stage index s = SeaZoraCast_VramState & #$07 (0..7)
  LDA.l SeaZoraCast_VramState : AND.b #$07
  PHA
  REP #$20
  AND.w #$0007
  PHA
  XBA : CLC : ADC.w #SeaZoraCast_GfxStart : TAY
  PLA : ASL #7 : CLC : ADC.w #$5400 : TAX
  SEP #$20

  LDA.b #$80 : STA.w $2115
  LDA.b #SeaZoraCast_GfxStart>>16 : STA.w $4304
  STX.w $2116
  STY.w $4302
  REP #$20
  LDA.w #$1801 : STA.w $4300
  LDA.w #$0100 : STA.w $4305 ; 256 bytes linear burst
  SEP #$20
  LDA.b #$01 : STA.w $420B

  PLA
  CMP.b #$07 : BEQ .mark_live
    ORA.b #$80 : INC A : STA.l SeaZoraCast_VramState
    BRA .restore
.mark_live
  LDA.b #$01 : STA.l SeaZoraCast_VramState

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
  LDA.l SeaZoraCast_VramState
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

SeaZoraCast_GfxStart:
  incbin "Data/graphics/npcs/sea_zora_cast.4bpp"
SeaZoraCast_GfxEnd:

assert SeaZoraCast_GfxEnd-SeaZoraCast_GfxStart == $0800, "SeaZoraCast GFX must be 2048 bytes (128x32 linear)"
assert (SeaZoraCast_GfxStart>>16) == ((SeaZoraCast_GfxEnd-1)>>16), "SeaZoraCast DMA source crossed bank"

; OW Subtype Selector table (9 x 7-byte entries + $FF terminator = 64 B,
; $FF-filled so unlisted OW $B8 actors like LW $1E / SW $90 retain vanilla visuals).
; Entry format: db area_id, subtype, facing_and_flags : dw world_x, world_y
; @table name=SeaZoraCast_OwAreaTable stride=7 terminator=$FF fields=area_id:u8,subtype:u8,facing_and_flags:u8,world_x:u16,world_y:u16 note="OW $B8 Sea Zora cast subtype selector (max 9 entries + $FF pad = 64B)"
SeaZoraCast_OwAreaTable:
  db $A6, !Sub_SeaZora_Sentinel, $00 : dw $0E70, $0B70 ; SW $A6 (39,55) South Wreck Cove Sentinel
  ; Sea Zora region cast (Q3 A). Position = existing/added $B8 list entry (tile*16 + map origin).
  db $90, !Sub_SeaZora_Sentinel, $00 : dw $0100, $04A0 ; $90 plaza (16,10): repurposes the existing $B8
  db $98, !Sub_SeaZora_Sentinel, $00 : dw $0100, $04A0 ; same actor if $8A latches the tall map's lower half
  db $99, !Sub_SeaZora_Docker,   $00 : dw $0310, $0760 ; $99 quay south spur (17,22): new $B8 list entry
  db $A2, !Sub_SeaZora_Citizen,  $00 : dw $04E0, $0970 ; $A2 south shore (14,23): repurposes the existing $B8
  db $A0, !Sub_SeaZora_Citizen,  $00 : dw $02D0, $0930 ; fishing village (45,19): Zora trader among the villagers
  db $A1, !Sub_SeaZora_Citizen,  $00 : dw $02D0, $0930 ; same actor if $8A latches the wide map's east half
  fillbyte $FF : fill 15
SeaZoraCast_OwAreaTableEnd:
assert SeaZoraCast_OwAreaTableEnd-SeaZoraCast_OwAreaTable == 64

; Locked Slide 6 IZ-1 Indigo-Go Band (Lulu & Mikau) Yaze-editable assets (Bank $67)
IndigoGoZoras_GfxStart:
  incbin "Data/graphics/npcs/indigogo_zoras.4bpp"
IndigoGoZoras_GfxEnd:
assert IndigoGoZoras_GfxEnd-IndigoGoZoras_GfxStart == $0800, "IndigoGoZoras GFX must be 2048 bytes (128x32 linear)"
assert (IndigoGoZoras_GfxStart>>16) == ((IndigoGoZoras_GfxEnd-1)>>16), "IndigoGoZoras GFX DMA source crossed bank"

IndigoGoZoras_PaletteStart:
  incbin "Data/graphics/npcs/indigogo_zoras_palette.bin"
IndigoGoZoras_PaletteEnd:
assert IndigoGoZoras_PaletteEnd-IndigoGoZoras_PaletteStart == 30, "IndigoGoZoras palette must be 30 bytes (15 x BGR555)"

SeaZoraCast_Bank67End:
print "SeaZoraCast Bank $67 end PC: ", pc, " (", dec(SeaZoraCast_Bank67End-SeaZoraCast_Bank67Start), " bytes)"
assert pc() <= $679610, "SeaZoraCast overlapped WindTribe Bank $67 slice ($679610)"

pullpc

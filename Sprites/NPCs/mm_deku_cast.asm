; ==============================================================================
; MM Deku King ($A0 Sub $03) & Animated River Zora NPC ($34 Sub $00-$05)
; Bank $65 Resident Module
; ==============================================================================
; Provides 15-color 4BPP Slot-1 ($5400-$57FF, CHR $40-$7F) NPCs without altering
; vanilla Deku Sheet 0x33 ($A6/$BE/$B0) used by $A0 Subtypes $00-$02 (Withering
; Scrub, Tail Palace Butler, Tail Palace Princess, and OW $2E/$2F peacetime) or
; touching Oracle's Sea/Lyra/D4 Zora dispatcher ($B8, Sprites/NPCs/zora.asm):
;
;   $A0 Sub $03 (!Sub_DekuScrub_King)         — MM Deku King (24x32, F0/F1 scepter)
;   $34 Sub $00 (!Sub_RiverZora_Walk)         — River Zora Walker (Coral-Teal SP-6)
;   $34 Sub $01 (!Sub_RiverZora_Swim)         — River Zora Swimmer (Coral-Teal SP-6)
;   $34 Sub $02 (!Sub_RiverZora_JadeWalk)     — River Zora Walker (Swamp Jade SP-6)
;   $34 Sub $03 (!Sub_RiverZora_JadeSwim)     — River Zora Swimmer (Swamp Jade SP-6)
;   $34 Sub $04 (!Sub_RiverZora_CobaltWalk)   — River Zora Walker (Cobalt River SP-6)
;   $34 Sub $05 (!Sub_RiverZora_CobaltSwim)   — River Zora Swimmer (Cobalt River SP-6)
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
!MM_DEKU_NMI_DEFINED     = 1

if not(defined("MM_DEKU_WRAM_DEFINED"))
  !MM_DEKU_WRAM_DEFINED = 1
  MmDeku_VramState      = $7F57B7
  MmDeku_LastArea       = $7F57B8
  MmDeku_LastInd        = $7F57B9
  MmDeku_PalSynced      = $7F57BA
  MmDeku_PalInd         = $7F57BB
  MmDeku_PalHour        = $7F57BC
  MmDeku_PalPreset      = $7F57BD
endif

; Placeholder dialogue message IDs (0 story text committed in git; cleanly swappable).
!MMDekuMsg_King         = $01B9
!RiverZoraMsg_Walk      = $01A4
!RiverZoraMsg_Swim      = $01A5
!RiverZoraMsg_Clan      = $01A6

pushpc
org $658000 ; @manifest-org-bank=$65

; Standalone River Zora NPC ($34 — verified 0 OW / 0 UW vanilla usage).
; Uses %Set_Sprite_Properties which pushes/pulls back into Bank $65 cleanly
; and occupies 0 additional bytes in Bank $30.
!SPRID              = Sprite_RiverZora
!NbrTiles           = 04  ; Up to 4 OAM slots (Walk: top + 2 bot + shadow; Swim: head + 2 ripples)
!Harmless           = 01  ; Friendly harmless NPC
!HVelocity          = 00
!Health             = 00
!Damage             = 00
!DeathAnimation     = 01  ; No death burst
!ImperviousAll      = 01  ; Invincible friendly NPC
!SmallShadow        = 00
!Shadow             = 00
!Palette            = 06  ; SP-6 ($2D / $6D H-flip)
!Hitbox             = 03
!Persist            = 00
!Statis             = 00
!CollisionLayer     = 00
!CanFall            = 01  ; Immune to pit fall
!DeflectArrow       = 01
!WaterSprite        = 00
!Blockable          = 00
!Prize              = 00
!Sound              = 00
!Interaction        = 00
!Statue             = 00
!DeflectProjectiles = 01
!ImperviousArrow    = 01
!ImpervSwordHammer  = 01
!Boss               = 00
%Set_Sprite_Properties(RiverZora_Prep_Long, RiverZora_Long)

MmDekuCast_BankStart:

; ------------------------------------------------------------------------------
; 1. Slot-1 NMI Uploader Tail (chained after WaywardNpc_NmiUpload -> GoronCast)
; ------------------------------------------------------------------------------
; Entry ABI: registers & flags unpushed; preserves A, X, Y, P, DBR cleanly.
; Streams 1 of 8 x 256 B stages into VRAM $5400-$57FF during gameplay NMI
; ($10 in {$07, $09, $0B}) when MmDeku_VramState is in $80..$87.
; ------------------------------------------------------------------------------
MmDeku_NmiUpload:
if defined("NMI_ARBITER_DEFINED")
  JML NmiArbiter_RunSlot1

; Arbiter-invoked 1-stage (256 B) VRAM uploader.
; Entry: M=8, X=16, DBR=$00. Returns updated MmDeku_VramState in A (M=8, X=16, DBR=$00).
MmDeku_ArbiterStage:
endif
{
if defined("NMI_ARBITER_DEFINED")
  REP #$30
  PHX : PHY
  SEP #$20
else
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
if defined("SEA_ZORA_CAST_NMI_UPLOAD")
  JML SeaZoraCast_NmiUpload
elseif defined("MM_HMS_NMI_UPLOAD")
  JML MmHms_NmiUpload
elseif defined("KOROK_NMI_DEFINED")
  JML Korok_NmiUpload
else
  RTL
endif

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
if defined("SEA_ZORA_CAST_WRAM_DEFINED")
  LDA.b #$00 : STA.l SeaZoraCast_VramState
endif
if defined("MM_HMS_WRAM_DEFINED")
  LDA.b #$00 : STA.l MmHms_VramState
endif

  PHB : PEA.w $0000 : PLB : PLB ; Bank $65 invariant: force DBR = $00 for I/O + $0ADC!
endif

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
if defined("NMI_CUSTOM_DMA_WRAM_DEFINED")
  LDA.b #$01 : STA.l Nmi_CustomDmaUsed
endif

if defined("NMI_ARBITER_DEFINED")
  REP #$30
  PLY : PLX
  SEP #$20
  LDA.l MmDeku_VramState
  RTL
else
  PLB
  REP #$30
  PLY : PLX : PLA
  PLP
  RTL
endif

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
; 2. Overworld Subtype Selector (shared table scanner for $A0 & $34)
; ------------------------------------------------------------------------------
; Leaves indoor spawns, non-zero explicit subtypes, and OW $2D/$2E/$2F vanilla
; Withering/Butler/Princess coords untouched. Maps registered Area + (tx, ty)
; entries in MMDeku_OwSubtypeTable / MMDeku_ZoraOwTable when SprSubtype == 0.
; Preserves X, Y, DBR.
; ------------------------------------------------------------------------------
MMDekuCast_ResolveOwSubtype_Long:
{
  PHB : PEA.w $0000 : PLB : PLB
  PHP
  SEP #$30
  PHY
  LDY.b #$00
  JSR MMDeku_ScanOwTable
  PLY
  PLP
  PLB
  RTL
}

; Expects DBR = $00, M/X = 8-bit, Y = starting byte offset in MMDeku_OwSubtypeTable.
MMDeku_ScanOwTable:
{
  LDA.b $1B : BNE .done            ; indoors -> keep native subtype
  LDA.w SprSubtype, X : BNE .done  ; explicit nonzero subtype -> keep it

  ; Compute local 16x16 tile coords ($00 = local_tx, $01 = local_ty)
  PHY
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

  PLY
  PHX
  TYX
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
  RTS
}

; ------------------------------------------------------------------------------
; 3. Prep Entrypoints: MM Deku King ($A0 Sub $03) & River Zora ($34 Sub $00-$05)
; ------------------------------------------------------------------------------
MMDekuCast_Prep_Long:
{
  PHB : PEA.w $0000 : PLB : PLB
  SEP #$30

  ; Clamp any $A0 sub >= $03 cleanly onto MM Deku King ($03).
  LDA.b #$03 : STA.w SprSubtype, X
  LDA.b #$80 : STA.w SprDefl, X
  LDA.b #$CD : STA.w SprGfxProps, X ; impervious + Page 1 + SP-6
  STZ.w SprAction, X
  STZ.w SprFrame, X
  STZ.w SprMiscA, X
  STZ.w SprMiscB, X
  STZ.w SprXSpeed, X
  STZ.w SprYSpeed, X

  ; MM Deku King (24x32 -> 6 tiles + 1 shadow = 7 OAM slots)
  LDA.b #$87 : STA.w SprNbrOAM, X
  LDA.b #$02 : STA.w SprMiscC, X  ; face Down regally
  LDA.b #$30 : STA.w SprTimerA, X

  PLB
  RTL
}

RiverZora_Prep_Long:
{
  PHB : PEA.w $0000 : PLB : PLB
  SEP #$30

  LDY.b #MMDeku_ZoraOwTable-MMDeku_OwSubtypeTable
  JSR MMDeku_ScanOwTable

  ; Clamp unexpected subtypes >$05 cleanly to $00 (Coral-Teal Walker)
  LDA.w SprSubtype, X
  CMP.b #$06 : BCC .sub_ok
    LDA.b #$00 : STA.w SprSubtype, X
.sub_ok

  LDA.b #$80 : STA.w SprDefl, X
  LDA.b #$CD : STA.w SprGfxProps, X ; impervious + Page 1 + SP-6
  STZ.w SprAction, X
  STZ.w SprFrame, X
  STZ.w SprMiscA, X
  STZ.w SprMiscB, X
  STZ.w SprMiscE, X ; mouth-open talk timer = 0
  STZ.w SprXSpeed, X
  STZ.w SprYSpeed, X

  ; SprMiscD = (SprSubtype & $01): 0 = Walk/Talk (4 OAM), 1 = Swim (3 OAM)
  LDA.w SprSubtype, X : AND.b #$01 : STA.w SprMiscD, X
  BNE .prep_swim
    LDA.b #$84 : STA.w SprNbrOAM, X ; Top 16x16 + 2x Bot 8x8 + 16x16 Shadow
    BRA .prep_common
.prep_swim
  LDA.b #$83 : STA.w SprNbrOAM, X   ; Head 16x16 + 2x Water Ripple 8x8

.prep_common
  LDA.b #$02 : STA.w SprMiscC, X    ; start facing Down
  LDA.b #$20 : STA.w SprTimerA, X
  PLB
  RTL
}

; ------------------------------------------------------------------------------
; 4. Main / Draw Entrypoints (Deku King $A0 sub $03 & River Zora $34 sub $00-$05)
; ------------------------------------------------------------------------------
MMDekuCast_Long:
{
  PHB : PEA.w $0000 : PLB : PLB
  SEP #$30

  LDA.b #$00 ; Preset 0 = Unified Coral-Teal / MM Deku King SP-6
  JSR MMDeku_EnsureCastSynced
  JSR MMDeku_DrawKing

  JSL Sprite_CheckActive : BCC .not_active
    JSR MMDeku_KingMain
.not_active

  PLB
  RTL
}

RiverZora_Long:
{
  PHB : PEA.w $0000 : PLB : PLB
  SEP #$30

  ; Preset = clamp(SprSubtype >> 1, 0..2): 0=Coral-Teal, 1=Swamp Jade, 2=Cobalt
  LDA.w SprSubtype, X : LSR A
  CMP.b #$03 : BCC +
    LDA.b #$00
  +
  JSR MMDeku_EnsureCastSynced
  JSR RiverZora_Draw

  JSL Sprite_CheckActive : BCC .not_active
    JSR RiverZora_Main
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

; Entry: A = desired SP-6 palette preset (0=Coral-Teal/King, 1=Jade, 2=Cobalt).
MMDeku_EnsureCastSynced:
{
  PHP : SEP #$30 : PHA : PHY
  STA.b $02 ; requested preset (0..2)

  ; 1. Slot-1 VRAM cache check (kick $80 if idle or area changed; do not disturb $80..$87!)
  JSR MMDeku_GetAreaKey
  STA.b $00
  STY.b $01

  LDA.l MmDeku_VramState : BEQ .kick_vram
if defined("NMI_ARBITER_DEFINED")
  LDA.l Slot1_ActiveOwner : CMP.b #!Slot1Owner_MmDeku : BNE .kick_vram
endif
  LDA.b $00 : CMP.l MmDeku_LastArea : BNE .kick_vram
  LDA.b $01 : CMP.l MmDeku_LastInd : BEQ .check_pal

.kick_vram
  LDA.b $00 : STA.l MmDeku_LastArea
  LDA.b $01 : STA.l MmDeku_LastInd
if defined("NMI_ARBITER_DEFINED")
  REP #$30 : PHX : PHY
  LDA.b $01 : XBA : AND.w #$FF00
  PHA
  LDA.b $00 : AND.w #$00FF
  ORA 1, S : TAX
  PLA
  LDY.w #$0000
  SEP #$20
  LDA.b #!Slot1Owner_MmDeku
  JSL Slot1_Acquire
  REP #$30 : PLY : PLX : SEP #$30
else
  LDA.b #$80 : STA.l MmDeku_VramState
endif

.check_pal
  LDA.b $00 : CMP.l MmDeku_PalSynced : BNE .sync_pal
  LDA.b $01 : CMP.l MmDeku_PalInd : BNE .sync_pal
  LDA.l TimeState.Hours : CMP.l MmDeku_PalHour : BNE .sync_pal

  ; Allow explicit alt River Zora preset (1/2) to promote over default preset 0
  ; without ping-ponging when Deku King ($A0 sub 3) shares the map.
  LDA.b $02 : BEQ .sync_done
  CMP.l MmDeku_PalPreset : BEQ .sync_done

.sync_pal
  LDA.b $00 : STA.l MmDeku_PalSynced
  LDA.b $01 : STA.l MmDeku_PalInd
  LDA.l TimeState.Hours : STA.l MmDeku_PalHour
  LDA.b $02 : STA.l MmDeku_PalPreset

  PHX
  AND.b #$03 : ASL A : TAX
  LDA.l .preset_offsets, X : STA.b $04
  STZ.b $05

  REP #$30
  LDY.w #$0000
.pal_loop
  TYA : CLC : ADC.b $04 : TAX
  LDA.l MMDeku_PalPresets, X : PHA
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

.preset_offsets
  dw 0, 30, 60, 0
}

; ------------------------------------------------------------------------------
; 6. Subtype AI & Player Interaction
; ------------------------------------------------------------------------------
; --- MM Deku King ($A0 Sub $03): Royal dais stance, gentle scepter anim & talk ---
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
  ; King faces Down when Link is vertically below, or turns R/L when Link stands beside.
  TYA : STA.w SprMiscC, X

  LDY.b #$00
  JSR MMDeku_ShowMessageIdx : BCC .done
    LDA.b #$40 : STA.w SprTimerA, X ; lively scepter wave after talking
.done
  RTS
}

; --- Animated River Zora NPC ($34 Sub $00-$05) ---
RiverZora_Main:
{
  JSL Sprite_PlayerCantPassThrough

  ; Count down active Mouth-Open Talk animation burst
  LDA.w SprMiscE, X : BEQ .dispatch_mode
    DEC A : STA.w SprMiscE, X
    STZ.w SprXSpeed, X
    STZ.w SprYSpeed, X
    STZ.w SprFrame, X
    LDA.b #$02 : STA.w SprMiscC, X ; face Front so chattering jaws stay visible
    BRA .check_talk

.dispatch_mode
  LDA.w SprMiscD, X : BNE .swim_mode
    JSR RiverZora_WalkBehavior
    BRA .check_talk
.swim_mode
  JSR RiverZora_SwimBehavior

.check_talk
  ; Pick message index: Clan alt preset >=2 -> offset 6; Swim -> 4; Walk -> 2
  LDA.w SprSubtype, X : CMP.b #$02 : BCS .alt_msg
  LDA.w SprMiscD, X : BNE .swim_msg
    LDY.b #$02 : BRA .call_msg
.swim_msg
  LDY.b #$04 : BRA .call_msg
.alt_msg
  LDY.b #$06
.call_msg
  JSR MMDeku_ShowMessageIdx : BCC .done
    ; Trigger lively Mouth-Open Talk burst (90 frames ~ 1.5s)
    LDA.b #$5A : STA.w SprMiscE, X
    STZ.w SprAction, X
    STZ.w SprXSpeed, X
    STZ.w SprYSpeed, X
    LDA.b #$02 : STA.w SprMiscC, X
    LDA.b #$28 : STA.w SprTimerA, X
.done
  RTS
}

; Land River Zora: 4-way swamp patrol (Front / Back / Side L / Side R) + proximity pause.
RiverZora_WalkBehavior:
{
  JSR MMDeku_IsPlayerClose : BCC .patrol
    STZ.w SprXSpeed, X
    STZ.w SprYSpeed, X
    STZ.w SprFrame, X
    JSL Sprite_DirectionToFacePlayer
    TYA : STA.w SprMiscC, X
    RTS

.patrol
  LDA.w SprTimerA, X : BEQ .next_step
    DEC A : STA.w SprTimerA, X
    BRA .exec_step
.next_step
  LDA.w SprAction, X : EOR.b #$01 : STA.w SprAction, X
  BEQ .pause_look
    ; Cycle 4 directions cleanly (0=R, 2=D, 1=L, 3=U)
    LDA.w SprMiscB, X : INC A : AND.b #$03 : STA.w SprMiscB, X
    PHX : TAX
    LDA.l .dir_cycle, X
    PLX
    STA.w SprMiscC, X
    LDA.b #$1C : STA.w SprTimerA, X
    BRA .exec_step
.pause_look
  STZ.w SprXSpeed, X
  STZ.w SprYSpeed, X
  STZ.w SprFrame, X
  LDA.b #$28 : STA.w SprTimerA, X
  RTS

.exec_step
  LDA.w SprAction, X : BEQ .idle_ret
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
.idle_ret
  RTS
.walk_anim
  LDA.b $1A : LSR #3 : AND.b #$01 : STA.w SprFrame, X
  RTS

.dir_cycle : db $00, $02, $01, $03 ; R -> D -> L -> U
.spd_x     : db $08, $F8, $00, $00 ; +8 R, -8 L
.spd_y     : db $00, $00, $08, $F8 ; +8 D, -8 U
}

; Water River Zora: buoyant bob + gentle water patrol + shore-safe reversal.
RiverZora_SwimBehavior:
{
  LDA.b #$02 : STA.w SprMiscC, X
  ; Animate 2-frame water ripple ring continuously (toggle every 12..16 frames)
  LDA.b $1A : LSR #4 : AND.b #$01 : STA.w SprFrame, X

  JSR MMDeku_IsPlayerClose : BCC .cruise
    STZ.w SprXSpeed, X
    STZ.w SprYSpeed, X
    RTS

.cruise
  LDA.w SprTimerA, X : BEQ .next_swim
    DEC A : STA.w SprTimerA, X
    BRA .move_swim
.next_swim
  LDA.w SprAction, X : EOR.b #$01 : STA.w SprAction, X
  BEQ .idle_bob
    LDA.w SprMiscB, X : EOR.b #$01 : STA.w SprMiscB, X
    LDA.b #$24 : STA.w SprTimerA, X
    BRA .move_swim
.idle_bob
  STZ.w SprXSpeed, X
  STZ.w SprYSpeed, X
  LDA.b #$2C : STA.w SprTimerA, X
  RTS

.move_swim
  LDA.w SprAction, X : BEQ .swim_done
  STZ.w SprYSpeed, X
  LDA.w SprMiscB, X : AND.b #$01 : BEQ .swim_right
    LDA.b #$FC : STA.w SprXSpeed, X ; gentle -4 Left drift
    BRA .do_swim_move
.swim_right
  LDA.b #$04 : STA.w SprXSpeed, X   ; gentle +4 Right drift
.do_swim_move
  JSL Sprite_MoveLong
  JSL Sprite_CheckTileCollision
  LDA.w SprCollision, X : BEQ .swim_done
    ; Shoreline reached -> halt & toggle patrol direction for next burst
    STZ.w SprAction, X
    STZ.w SprXSpeed, X
    LDA.b #$28 : STA.w SprTimerA, X
.swim_done
  RTS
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

; Y = byte offset into MMDeku_MsgTable (0=King, 2=ZoraWalk, 4=ZoraSwim, 6=ZoraClan).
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

; --- MM Deku King ($A0 Sub $03): 24x32 (2x 16x16 + 4x 8x8 + 1x 16x16 shadow = 7 slots) ---
MMDeku_DrawKing:
{
  LDA.l MmDeku_VramState : CMP.b #$01 : BNE .skip
  JSL Sprite_PrepOamCoord : BCC .king_on_screen
.skip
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
}

; --- Animated River Zora NPC ($34 Sub $00-$05) ---
RiverZora_Draw:
{
  LDA.l MmDeku_VramState : CMP.b #$01 : BNE .skip
  JSL Sprite_PrepOamCoord : BCC .on_screen
.skip
  RTS

.on_screen
  JSL Sprite_OAM_AllocateDeferToPlayer
  JSR MMDeku_CalcScreenXY

  ; Branch between Swim ($01/$03/$05) and Walk/Talk ($00/$02/$04)
  LDA.w SprMiscD, X : BEQ .walk_or_talk
    JMP .draw_swim

.walk_or_talk
  ; Check Mouth-Open Talk burst (SprMiscE > 0 -> chatter cadence on $46 vs $44)
  LDA.w SprMiscE, X : BEQ .normal_walk
  LDA.b $1A : AND.b #$0C : BEQ .normal_walk
    LDA.b #$46 : STA.b $04 ; Zora Mouth-Open Talk Top
    LDA.b #$64 : STA.b $05 ; Front Bot L F0
    LDA.b #$65 : STA.b $06 ; Front Bot R F0
    LDA.b #$2D : STA.b $07 ; Top prop SP-6
    LDA.b #$2D : STA.b $10 ; Bot prop SP-6
    JMP .emit_16x24

.normal_walk
  LDA.w SprFrame, X : AND.b #$01 : STA.b $11 ; 0 or 1
  LDA.w SprMiscC, X : AND.b #$03 : STA.b $10 ; 0=R, 1=L, 2=D, 3=U
  PHX : TAX
  LDA.l .zora_top_chr, X  : STA.b $04
  LDA.l .zora_top_prop, X : STA.b $07
  LDA.b $10 : CMP.b #$02 : BCS .du_bot

  ; Side Left (1) or Side Right (0): select F0 ($68/$69) vs F1 ($78/$79)
  LDA.b $11 : BEQ .side_f0
    LDA.b #$78 : STA.b $05
    LDA.b #$79 : STA.b $06
    BRA .side_ready
.side_f0
  LDA.b #$68 : STA.b $05
  LDA.b #$69 : STA.b $06
.side_ready
  PLX
  LDA.b $07 : STA.b $10
  BRA .emit_16x24

.du_bot
  ; Front (2 -> $64/$65) or Back (3 -> $66/$67): H-flip $6D bottom legs on F1 stride!
  LDA.l .zora_bot_l, X : STA.b $05
  LDA.l .zora_bot_r, X : STA.b $06
  PLX
  LDA.b $11 : BEQ .du_f0
    LDA.b #$6D : STA.b $10
    BRA .emit_16x24
.du_f0
  LDA.b #$2D : STA.b $10

.emit_16x24
  LDY.b #$00

  ; Tile 0: 16x16 Head/Torso at (x, y - 8)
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

; --- Swim Pose ($01/$03/$05): Head ($4C closed / $4E talk) + 2-frame Ripple ($6A/$7A) ---
.draw_swim
  ; Choose $4E Mouth-Open if chatting (SprMiscE > 0) or brief periodic water splash!
  LDA.w SprMiscE, X : BEQ .check_idle_splash
    LDA.b $1A : AND.b #$0C : BEQ .swim_closed
    BRA .swim_open
.check_idle_splash
  LDA.b $1A : AND.b #$7F : CMP.b #$70 : BCC .swim_closed
.swim_open
  LDA.b #$4E : STA.b $04 ; Swim Mouth-Open Talk
  BRA .swim_ripple
.swim_closed
  LDA.b #$4C : STA.b $04 ; Swim Closed Emerging

.swim_ripple
  ; Ripple frame 0 ($6A/$6B) vs 1 ($7A/$7B) from SprFrame, plus subtle 1px vertical bob
  LDA.w SprFrame, X : AND.b #$01 : BEQ .rip_f0
    LDA.b #$7A : STA.b $05
    LDA.b #$7B : STA.b $06
    LDA.b #$01 : STA.b $07 ; head dy bob = -1 px (using $FF signed in $07)
    BRA .emit_swim
.rip_f0
  LDA.b #$6A : STA.b $05
  LDA.b #$6B : STA.b $06
  STZ.b $07

.emit_swim
  LDY.b #$00

  ; Tile 0: 16x16 Emerging Swim Head emitted FIRST (higher OAM priority over ripple!)
  REP #$20
  LDA.b $00 : STA.b $08
  LDA.b $02 : SEC : SBC.w #$0005
  PHA
  SEP #$20
  LDA.b $07 : BEQ .no_bob
    REP #$20
    PLA : DEC A
    BRA .y_ready
.no_bob
  REP #$20
  PLA
.y_ready
  STA.b $0A
  SEP #$20
  LDA.b #$02 : STA.b $0C
  LDA.b #$2D : STA.b $0D
  LDA.b $04  : STA.b $0E
  JSR MMDeku_EmitOam

  ; Tile 1: 8x8 Water Ripple Left ($6A/$7A) at (x, y + 6)
  REP #$20
  LDA.b $00 : STA.b $08
  LDA.b $02 : CLC : ADC.w #$0006 : STA.b $0A
  SEP #$20
  STZ.b $0C
  LDA.b #$2D : STA.b $0D
  LDA.b $05  : STA.b $0E
  JSR MMDeku_EmitOam

  ; Tile 2: 8x8 Water Ripple Right ($6B/$7B) at (x + 8, y + 6)
  REP #$20
  LDA.b $00 : CLC : ADC.w #$0008 : STA.b $08
  LDA.b $02 : CLC : ADC.w #$0006 : STA.b $0A
  SEP #$20
  STZ.b $0C
  LDA.b #$2D : STA.b $0D
  LDA.b $06  : STA.b $0E
  JSR MMDeku_EmitOam
  RTS

; Indexed by SprMiscC (0=Right, 1=Left, 2=Down, 3=Up)
.zora_top_chr  : db $4A, $4A, $44, $48
.zora_top_prop : db $6D, $2D, $2D, $2D
.zora_bot_l    : db $68, $68, $64, $66
.zora_bot_r    : db $69, $69, $65, $67
}

; ------------------------------------------------------------------------------
; 8. Bank $65 Read-Only Tables & Compiled 2,048-Byte 4BPP Sheet
; ------------------------------------------------------------------------------
; SP-6 15-color presets (BGR555 C1..C15; matches yaze_4bpp_kit mm_deku_cast*):
MMDeku_PalPresets:
MMDeku_PalData:
  ; Preset 0 (30 B): Unified Coral-Teal River Zora + MM Deku King (`mm_deku_cast`)
  dw $7FFF, $173F, $0619, $08D9, $4ACA, $6C7A, $348D
  dw $08C9, $0C43, $094E, $05C3, $0F26, $3A24, $2298, $19DF
  ; Preset 1 (30 B): Swamp Jade & Ruby River Zora (`mm_deku_cast_zora_jade`)
  dw $7FFF, $173F, $0619, $209A, $3B49, $6C7A, $348D
  dw $08C9, $0C43, $094E, $05C3, $0F26, $1A22, $2298, $2CFB
  ; Preset 2 (30 B): Deep Cobalt & Copper-Amber River Zora (`mm_deku_cast_zora_cobalt`)
  dw $7FFF, $7F0D, $0619, $1596, $65CA, $6C7A, $348D
  dw $08C9, $0C43, $094E, $05C3, $0F26, $4D26, $2298, $369E

MMDeku_MsgTable:
  dw !MMDekuMsg_King     ; +0
  dw !RiverZoraMsg_Walk  ; +2
  dw !RiverZoraMsg_Swim  ; +4
  dw !RiverZoraMsg_Clan  ; +6

; Auto-remap explicit live & staged OW Deku King court coordinates (AreaIndex, tx, ty, subtype):
MMDeku_OwSubtypeTable:
  db $A8, 15, 15, $03 ; Live SW $A8 court northern dais -> MM Deku King
  db $A8, 41, 17, $03 ; Staged SW $A9 royal shrine court -> MM Deku King
  db $FF

; Auto-remap staged Special OW Deku Village ($A8/$A9) River Zora ($34) coords:
MMDeku_ZoraOwTable:
  db $A8, 28, 17, $00 ; Staged SW $A8 court plaza -> River Zora Coral-Teal Walker (Unified SP-6)
  db $A8, 26, 12, $01 ; Staged SW $A8 north lagoon -> River Zora Coral-Teal Swimmer (Unified SP-6)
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

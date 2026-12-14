; ==============================================================================
; MM Deku Royal Cast ($A0 Sub $03-$08) & Animated River Zora NPC ($34 Sub $00-$05)
; Bank $65 Resident Module
; ==============================================================================
; Provides 15-color 4BPP Slot-1 ($5400-$57FF, CHR $40-$7F) + form-aware Deku
; Village NPCs across Slot 0 ($A6), Slot 1 (mm_deku_cast), and Slot 2 ($B8)
; without altering vanilla OW $2D/$2E/$2F $A0 Subtypes $00-$02 or touching
; Oracle's Sea/Lyra/D4 Zora dispatcher ($B8, Sprites/NPCs/zora.asm):
;
;   $A0 Sub $03 (!Sub_DekuScrub_King)            — MM Deku King (24x32, Slot 1 SP-6)
;   $A0 Sub $04 (!Sub_DekuScrub_VillageButler)   — Village Deku Butler (Slot 0 $A6 SP-5, Glide Trial host)
;   $A0 Sub $05 (!Sub_DekuScrub_VillagePrincess) — Village Deku Princess/Noble (Slot 0 $A6 SP-5)
;   $A0 Sub $06 (!Sub_DekuScrub_Citizen)         — Deku Citizen (Slot 2 $B8 SP-5 emerald; shy burrow vs Human)
;   $A0 Sub $07 (!Sub_DekuScrub_Merchant)        — Deku Merchant (Slot 2 $B8 SP-1 golden; kin supply gift)
;   $A0 Sub $08 (!Sub_DekuScrub_Scout)           — Deku Scout / Canopy Trial Goal (Slot 2 $B8 SP-3 crimson)
;   $34 Sub $00 (!Sub_RiverZora_Walk)            — River Zora Walker (Coral-Teal SP-6)
;   $34 Sub $01 (!Sub_RiverZora_Swim)            — River Zora Swimmer (Coral-Teal SP-6)
;   $34 Sub $02 (!Sub_RiverZora_JadeWalk)        — River Zora Walker (Swamp Jade SP-6)
;   $34 Sub $03 (!Sub_RiverZora_JadeSwim)        — River Zora Swimmer (Swamp Jade SP-6)
;   $34 Sub $04 (!Sub_RiverZora_CobaltWalk)      — River Zora Walker (Cobalt River SP-6)
;   $34 Sub $05 (!Sub_RiverZora_CobaltSwim)      — River Zora Swimmer (Cobalt River SP-6)
;
; MASK-FORM AWARENESS ($02B2 == #$01 Deku Mask):
;   - Deku Link: Village scrubs pop up cheerfully & share lore/tips; Merchant grants
;     a one-time Deku-kin supply gift (+20 Rupees + HP/MP refill); Butler opens the
;     Canopy Glide Trial; Canopy Perch Scout latches TrialWon; Deku King grants the
;     Royal Deku Blessing (+50 Rupees + full HP/MP restore) once TrialWon is set.
;   - Human Link: Citizens burrow shyly into leaf bushes when Link walks within 44 px;
;     Merchants/Scouts crouch-peek cautiously; Royal Court gives cautious outsider lines.
;
; HARDWARE & BANK $65 INVARIANTS:
;   - Banks $64-$67 DO NOT mirror low WRAM ($0000-$1FFF) or $21xx/$42xx/$43xx!
;   - NEVER execute PHK : PLB in Bank $65! Every long entrypoint pushes caller
;     DBR, loads DBR = $00 via PEA.w $0000 : PLB : PLB, and exits with PLB.
;   - ALL Bank $65 ROM table/palette reads MUST use 24-bit .l addressing!
;   - Slot-1 NMI DMA streams strictly to OBJ Page 1 Slot 1 ($5400-$57FF, CHR
;     $40-$7F) in 8 stages of 256 B/f, restoring $4304=#$7E and $4302=$0ADC.
;     Zero conflict with $5800-$583F Deku Flower ($77), $5840-$5BFF Business/Village
;     Scrubs ($B8), or $5000-$53FF Deku Butler/Princess ($A6).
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

if not(defined("DEKU_VILLAGE_SRAM_DEFINED"))
  !DEKU_VILLAGE_SRAM_DEFINED  = 1
  DekuVillageQuestFlags       = $7EF456
  !DekuVillage_MetKingDeku    = $01
  !DekuVillage_TrialActive    = $02
  !DekuVillage_TrialWon       = $04
  !DekuVillage_KingBlessed    = $08
  !DekuVillage_MerchantGift   = $10
endif

!MMDeku_CurrentMask = $02B2
!MMDeku_Rupees      = $7EF360
!MMDeku_MaxHP       = $7EF36C
!MMDeku_CurHP       = $7EF36D
!MMDeku_CurMP       = $7EF36E
!MMDeku_SfxChime    = $1B ; SFX3.$1B solved/quest chime ($012F)
!MMDeku_SfxFanfare  = $29 ; SFX3.$29 reward fanfare ($012F)

; Placeholder dialogue message IDs (0 unapproved story text committed in git;
; cleanly swappable 1:1 with AFS [PROVISIONAL DRAFT] lines once approved).
!MMDekuMsg_King          = $01B9 ; King -> Human Link (also preserves legacy test_mm_deku_cast)
!RiverZoraMsg_Walk       = $01A4
!RiverZoraMsg_Swim       = $01A5
!RiverZoraMsg_Clan       = $01A6
!MMDekuMsg_KingDeku      = $01BA ; King -> Deku Link (honored Deku guest)
!MMDekuMsg_KingBlessing  = $0141 ; King -> Deku Link after Canopy Glide Trial won
!MMDekuMsg_ButlerHuman   = $0080 ; Butler -> Human Link (guarded court greeting)
!MMDekuMsg_ButlerTrial   = $0140 ; Butler -> Deku Link (Canopy Glide Trial invitation)
!MMDekuMsg_ButlerWon     = $01B9 ; Butler -> Deku Link after Trial won (directs to King)
!MMDekuMsg_PrincessHuman = $00C3 ; Princess -> Human Link
!MMDekuMsg_PrincessDeku  = $01BA ; Princess -> Deku Link (warm welcome)
!MMDekuMsg_CitizenHuman  = $012D ; Citizen -> Human Link (shy muffled bush voice)
!MMDekuMsg_CitizenDeku   = $00C3 ; Citizen -> Deku Link (friendly village lore & hover hint)
!MMDekuMsg_MerchantHuman = $012D ; Merchant -> Human Link (cautious peek)
!MMDekuMsg_MerchantDeku  = $0141 ; Merchant -> Deku Link (excited spin + kin supply gift)
!MMDekuMsg_ScoutHuman    = $0080 ; Scout -> Human Link (lookout border warning)
!MMDekuMsg_ScoutDeku     = $0140 ; Scout -> Deku Link (proud hop salute + hover tips)
!MMDekuMsg_GoalSteward   = $0141 ; Canopy Perch Goal Steward -> Deku Link (Trial complete!)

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
if defined("TAIL_POND_SCENE_ENABLED")
  SEP #$20
  LDA.l Slot1_SubState : CMP.b #$E6
  REP #$20 : BNE .deku_tiles
  LDA.l .stage_vram+8,X : PHA      ; witch tile $60/$62, then $64/$66
  TXA : ASL #7 : CLC : ADC.w #TailPond_WitchGfx&$FFFF
  BRA .source_ready
.deku_tiles
endif
  LDA.l .stage_vram, X : PHA ; [SP+1..2] = VRAM word base ($5400/$5440/.../$56C0)

  ; Y = (MmDeku_GfxStart & $FFFF) + (s << 8)
  TXA : ASL #7
  CLC : ADC.w #MmDeku_GfxStart&$FFFF
 .source_ready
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
if defined("TAIL_POND_SCENE_ENABLED")
  LDA.l Slot1_SubState : CMP.b #$E6 : BNE .normal_stage
  LDA.l MmDeku_VramState : CMP.b #$81 : BNE .normal_stage
  LDA.b #$01 : BRA .store_state  ; two 256-byte stages, preserve the native remainder
.normal_stage
endif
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
; 3. Prep Entrypoints: Deku Royal/Village Cast ($A0 Sub $03-$08) & River Zora ($34)
; ------------------------------------------------------------------------------
MMDekuCast_Prep_Long:
{
  PHB : PEA.w $0000 : PLB : PLB
  SEP #$30

  ; Clamp unexpected $A0 subtypes >= $09 cleanly onto MM Deku King ($03).
  LDA.w SprSubtype, X
  CMP.b #$09 : BCC .sub_ok
    LDA.b #$03 : STA.w SprSubtype, X
.sub_ok
  LDA.b #$80 : STA.w SprDefl, X
  STZ.w SprAction, X
  STZ.w SprFrame, X
  STZ.w SprMiscA, X
  STZ.w SprMiscB, X
  STZ.w SprMiscD, X
  STZ.w SprMiscE, X
  STZ.w SprXSpeed, X
  STZ.w SprYSpeed, X
  LDA.b #$02 : STA.w SprMiscC, X ; face Down initially

  LDA.w SprSubtype, X
  CMP.b #$03 : BNE .not_king
    ; Sub $03: MM Deku King (24x32 -> 6 tiles + 1 shadow = 7 OAM slots, Slot 1 SP-6)
    LDA.b #$CD : STA.w SprGfxProps, X ; impervious + Page 1 + SP-6
    LDA.b #$87 : STA.w SprNbrOAM, X
    LDA.b #$30 : STA.w SprTimerA, X
    BRL .prep_done
.not_king
  CMP.b #$06 : BCS .village_scrub
    ; Sub $04 (Village Butler) & $05 (Village Princess): Slot 0 Sheet $A6 SP-5 (5 OAM)
    LDA.b #$CB : STA.w SprGfxProps, X ; impervious + Page 1 + SP-5
    LDA.b #$85 : STA.w SprNbrOAM, X   ; 4x 16x16 body/head + 1x 16x16 shadow
    STZ.w SprTimerA, X
    BRA .prep_done
.village_scrub
  ; Sub $06 Citizen (SP-5 $2B), $07 Merchant (SP-1 $23), $08 Scout (SP-3 $27)
  ; All draw from Slot 2 Sheet $B8 ($84-$BF) — zero clash w/ Deku Flower ($80-$83/$A0-$A3)
  LDA.b #$84 : STA.w SprNbrOAM, X     ; up to 3 body/feet tiles + 1 shadow = 4 OAM slots
  STZ.w SprTimerA, X
  LDA.w SprSubtype, X
  CMP.b #$06 : BEQ .prep_citizen
  CMP.b #$07 : BEQ .prep_merchant
    ; Sub $08: Deku Scout (crimson blossom SP-3 $27)
    LDA.b #$C7 : STA.w SprGfxProps, X
    LDA.b #$27 : STA.w SprMiscE, X
    ; The trial ends at the steward on the northwest glide islet ($A8 at 18,8).
    LDA.b $1B : BNE .prep_done
    LDA.b AreaIndex : CMP.b #$A8 : BNE .prep_done
      LDA.w SprXH, X : XBA : LDA.w SprX, X
      REP #$20
      AND.w #$03FF : LSR #4
      CMP.w #18
      SEP #$20
      BNE .prep_done
      LDA.w SprYH, X : XBA : LDA.w SprY, X
      REP #$20
      AND.w #$01FF : LSR #4
      CMP.w #8
      SEP #$20
      BNE .prep_done
        LDA.b #$01 : STA.w SprMiscD, X ; Canopy Glide Trial Goal Steward!
    BRA .prep_done
.prep_citizen
  LDA.b #$CB : STA.w SprGfxProps, X
  LDA.b #$2B : STA.w SprMiscE, X       ; emerald SP-5
  BRA .prep_done
.prep_merchant
  LDA.b #$C3 : STA.w SprGfxProps, X
  LDA.b #$23 : STA.w SprMiscE, X       ; golden-bloom universal SP-1

.prep_done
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
; 4. Main / Draw Entrypoints: Deku Cast ($A0 Sub $03-$08) & River Zora ($34)
; ------------------------------------------------------------------------------
MMDekuCast_Long:
{
  PHB : PEA.w $0000 : PLB : PLB
  SEP #$30

  LDA.w SprSubtype, X
  CMP.b #$03 : BEQ .run_king
  CMP.b #$04 : BEQ .run_butler
  CMP.b #$05 : BEQ .run_princess
  CMP.b #$09 : BCC .run_scrub
.run_king
  LDA.b #$00 ; Preset 0 = Unified Coral-Teal / MM Deku King SP-6
  JSR MMDeku_EnsureCastSynced
  JSR MMDeku_DrawKing
  JSL Sprite_CheckActive : BCC .done
    JSR MMDeku_KingMain
  BRA .done

.run_butler
  JSR MMDeku_DrawRoyalButler
  JSL Sprite_CheckActive : BCC .done
    JSR MMDeku_VillageButlerMain
  BRA .done

.run_princess
  JSR MMDeku_DrawRoyalPrincess
  JSL Sprite_CheckActive : BCC .done
    JSR MMDeku_VillagePrincessMain
  BRA .done

.run_scrub
  JSR MMDeku_DrawVillageScrub
  JSL Sprite_CheckActive : BCC .done
    JSR MMDeku_VillageScrubMain
.done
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
; 6. Subtype AI & Mask-Form-Aware Player Interaction
; ------------------------------------------------------------------------------
; Grants A rupees (clamped to 999), restores Health to MaxHealth & Magic to $80,
; and queues celebratory SFX3 ($012F) in Y. Preserves X, DBR ($00).
MMDeku_GrantReward:
{
  PHY
  REP #$20
  AND.w #$00FF
  CLC : ADC.l !MMDeku_Rupees
  CMP.w #999 : BCC .rupees_ok
    LDA.w #999
.rupees_ok
  STA.l !MMDeku_Rupees
  SEP #$20

  LDA.l !MMDeku_MaxHP : BEQ .skip_hp
    STA.l !MMDeku_CurHP
.skip_hp
  LDA.b #$80 : STA.l !MMDeku_CurMP
  PLY
  TYA : STA.w $012F
  RTS
}

; --- MM Deku King ($A0 Sub $03): Form-Aware Royal Dais + Royal Blessing ---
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
  ; Update facing at 15 Hz ($1A & 3 == 0) to avoid redundant SlowROM facing math every frame.
  LDA.b $1A : AND.b #$03 : BNE .face_done
    JSL Sprite_DirectionToFacePlayer
    ; King faces Down when Link is vertically below, or turns R/L when Link stands beside.
    TYA : STA.w SprMiscC, X
.face_done

  ; Form-aware dialogue:
  ;   Human Link ($02B2 != 1) -> Y=$00 (!MMDekuMsg_King / Human)
  ;   Deku Link  ($02B2 == 1) -> if TrialWon -> Y=$0A (!MMDekuMsg_KingBlessing)
  ;                              else        -> Y=$08 (!MMDekuMsg_KingDeku)
  LDA.w !MMDeku_CurrentMask : CMP.b #$01 : BNE .human_talk
    LDA.l DekuVillageQuestFlags : AND.b #!DekuVillage_TrialWon : BEQ .deku_guest
      LDY.b #$0A
      JSR MMDeku_ShowMessageIdx : BCC .done
        LDA.b #$60 : STA.w SprTimerA, X
        LDA.l DekuVillageQuestFlags : ORA.b #!DekuVillage_MetKingDeku : STA.l DekuVillageQuestFlags
        AND.b #!DekuVillage_KingBlessed : BNE .done
          LDA.l DekuVillageQuestFlags : ORA.b #!DekuVillage_KingBlessed : STA.l DekuVillageQuestFlags
          LDA.b #50 : LDY.b #!MMDeku_SfxFanfare
          JSR MMDeku_GrantReward
      RTS
.deku_guest
    LDY.b #$08
    JSR MMDeku_ShowMessageIdx : BCC .done
      LDA.b #$60 : STA.w SprTimerA, X
      LDA.l DekuVillageQuestFlags : ORA.b #!DekuVillage_MetKingDeku : STA.l DekuVillageQuestFlags
    RTS
.human_talk
  LDY.b #$00
  JSR MMDeku_ShowMessageIdx : BCC .done
    LDA.b #$40 : STA.w SprTimerA, X ; royal scepter wave after talking
.done
  RTS
}

; --- Village Deku Butler ($A0 Sub $04): Form-Aware Canopy Glide Trial Host ---
MMDeku_VillageButlerMain:
{
  JSL Sprite_PlayerCantPassThrough
  ; 64-frame gentle blink/nod; livelier 32-frame welcoming nod when Deku Link stands close
  LDA.w !MMDeku_CurrentMask : CMP.b #$01 : BNE .slow_blink
  JSR MMDeku_IsPlayerClose : BCC .slow_blink
    LDA.b $1A : AND.b #$1F : CMP.b #$14
    BRA .set_frame
.slow_blink
  LDA.b $1A : AND.b #$3F : CMP.b #$30
.set_frame
  LDA.b #$00 : BCC + : LDA.b #$01 : +
  STA.w SprFrame, X

  LDA.w !MMDeku_CurrentMask : CMP.b #$01 : BNE .human_msg
    LDA.l DekuVillageQuestFlags : AND.b #!DekuVillage_TrialWon : BNE .trial_won
      LDY.b #$0E ; !MMDekuMsg_ButlerTrial
      JSR MMDeku_ShowMessageIdx : BCC .done
        LDA.l DekuVillageQuestFlags : ORA.b #!DekuVillage_TrialActive : STA.l DekuVillageQuestFlags
      RTS
.trial_won
    LDY.b #$10 ; !MMDekuMsg_ButlerWon
    JSR MMDeku_ShowMessageIdx
    RTS
.human_msg
  LDY.b #$0C ; !MMDekuMsg_ButlerHuman
  JSR MMDeku_ShowMessageIdx
.done
  RTS
}

; --- Village Deku Princess / Noble ($A0 Sub $05): Form-Aware Royal Welcome ---
MMDeku_VillagePrincessMain:
{
  JSL Sprite_PlayerCantPassThrough
  ; Half-cycle phase offset ($20) so Princess blinks naturally out of phase with Butler
  LDA.w !MMDeku_CurrentMask : CMP.b #$01 : BNE .slow_blink
  JSR MMDeku_IsPlayerClose : BCC .slow_blink
    LDA.b $1A : CLC : ADC.b #$10 : AND.b #$1F : CMP.b #$14
    BRA .set_frame
.slow_blink
  LDA.b $1A : CLC : ADC.b #$20 : AND.b #$3F : CMP.b #$30
.set_frame
  LDA.b #$00 : BCC + : LDA.b #$01 : +
  STA.w SprFrame, X

  LDA.w !MMDeku_CurrentMask : CMP.b #$01 : BNE .human_msg
    LDY.b #$14 ; !MMDekuMsg_PrincessDeku
    JSR MMDeku_ShowMessageIdx
    RTS
.human_msg
  LDY.b #$12 ; !MMDekuMsg_PrincessHuman
  JSR MMDeku_ShowMessageIdx
  RTS
}

; --- Village Scrub Citizen ($06), Merchant ($07), Scout/Goal Steward ($08) ---
; Form-aware behavior:
;   - Human Link close (< 44 px): Citizen burrows into bush (F4), Merchant/Scout crouch-peek (F3).
;   - Deku Link: stays popped up cheerfully, turns toward Link, hops/chatters on talk,
;     and triggers Merchant Deku-kin supply gift or Canopy Glide Trial Goal completion!
MMDeku_VillageScrubMain:
{
  JSL Sprite_PlayerCantPassThrough

  ; Track player L/R facing at 15 Hz ($1A & 3 == 0; SprMiscC: 0=Right -> H-flip, else normal)
  LDA.b $1A : AND.b #$03 : BNE .face_done
    JSL Sprite_DirectionToFacePlayer
    TYA : STA.w SprMiscC, X
.face_done

  ; Count down active celebratory hop/chatter timer
  LDA.w SprTimerA, X : BEQ .select_pose
    DEC A : STA.w SprTimerA, X
    LDA.w SprSubtype, X : CMP.b #$06 : BEQ .burst_citizen
      ; Merchant ($07) & Scout ($08): joyful hop salute (F5 <-> F2)
      LDA.b $1A : AND.b #$08 : BEQ .burst_chirp
        LDA.b #$05 : STA.w SprFrame, X
        BRA .check_talk
.burst_citizen
    ; Citizen ($06): happy chatter bob (F1 <-> F2)
    LDA.b $1A : AND.b #$08 : BEQ .burst_chirp
      LDA.b #$01 : STA.w SprFrame, X
      BRA .check_talk
.burst_chirp
    LDA.b #$02 : STA.w SprFrame, X
    BRA .check_talk

.select_pose
  LDA.w !MMDeku_CurrentMask : CMP.b #$01 : BEQ .deku_pose
    ; Human Link: shy burrow / cautious peek when Link approaches within 44 px
    JSR MMDeku_IsPlayerWithin44 : BCC .calm_stand
      LDA.w SprSubtype, X : CMP.b #$06 : BNE .cautious_peek
        LDA.b #$04 : STA.w SprFrame, X ; Citizen shy burrow-down in bush!
        BRA .check_talk
.cautious_peek
      LDA.b #$03 : STA.w SprFrame, X   ; Merchant/Scout cautious crouch-peek!
      BRA .check_talk

.deku_pose
  ; Deku Link: pops up warmly & chatters excitedly when close!
  JSR MMDeku_IsPlayerWithin44 : BCC .calm_stand
    LDA.b $1A : AND.b #$10 : BEQ .calm_stand
      LDA.b #$01 : STA.w SprFrame, X
      BRA .check_talk

.calm_stand
  STZ.w SprFrame, X ; F0 upright friendly stand

.check_talk
  LDA.w !MMDeku_CurrentMask : CMP.b #$01 : BEQ .talk_deku
    ; Human Link dialogue
    LDA.w SprSubtype, X
    CMP.b #$06 : BEQ .msg_cit_h
    CMP.b #$07 : BEQ .msg_mer_h
      LDY.b #$1E : BRA .do_talk_human ; !MMDekuMsg_ScoutHuman
.msg_cit_h
    LDY.b #$16 : BRA .do_talk_human   ; !MMDekuMsg_CitizenHuman
.msg_mer_h
    LDY.b #$1A                        ; !MMDekuMsg_MerchantHuman
.do_talk_human
    JSR MMDeku_ShowMessageIdx
    RTS

.talk_deku
  LDA.w SprSubtype, X
  CMP.b #$06 : BEQ .talk_cit_d
  CMP.b #$07 : BEQ .talk_mer_d
    ; Scout ($08): check if Canopy Perch Goal Steward (SprMiscD == 1)
    LDA.w SprMiscD, X : BNE .talk_goal_steward
      LDY.b #$20 ; !MMDekuMsg_ScoutDeku
      JSR MMDeku_ShowMessageIdx : BCC .talk_done
        LDA.b #$3C : STA.w SprTimerA, X
      RTS
.talk_goal_steward
    LDY.b #$22 ; !MMDekuMsg_GoalSteward
    JSR MMDeku_ShowMessageIdx : BCC .talk_done
      LDA.b #$48 : STA.w SprTimerA, X
      LDA.l DekuVillageQuestFlags : AND.b #!DekuVillage_TrialWon : BNE .talk_done
        LDA.l DekuVillageQuestFlags
        ORA.b #(!DekuVillage_TrialActive|!DekuVillage_TrialWon)
        STA.l DekuVillageQuestFlags
        LDA.b #!MMDeku_SfxChime : STA.w $012F
    RTS

.talk_cit_d
  LDY.b #$18 ; !MMDekuMsg_CitizenDeku
  JSR MMDeku_ShowMessageIdx : BCC .talk_done
    LDA.b #$38 : STA.w SprTimerA, X
  RTS

.talk_mer_d
  LDY.b #$1C ; !MMDekuMsg_MerchantDeku
  JSR MMDeku_ShowMessageIdx : BCC .talk_done
    LDA.b #$40 : STA.w SprTimerA, X
    LDA.l DekuVillageQuestFlags : AND.b #!DekuVillage_MerchantGift : BNE .talk_done
      LDA.l DekuVillageQuestFlags : ORA.b #!DekuVillage_MerchantGift : STA.l DekuVillageQuestFlags
      LDA.b #20 : LDY.b #!MMDeku_SfxChime
      JSR MMDeku_GrantReward
.talk_done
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
  LDA.b #36 : BRA MMDeku_IsPlayerWithinRad
}

; Carry = 1 if |SprX - $22| < 44 and |SprY - $20| < 44.
MMDeku_IsPlayerWithin44:
{
  LDA.b #44
}
MMDeku_IsPlayerWithinRad:
{
  STA.b $0C : STZ.b $0D
  LDA.w SprXH, X : XBA : LDA.w SprX, X
  REP #$20
  SEC : SBC.b $22
  BPL + : EOR.w #$FFFF : INC A : +
  CMP.b $0C
  SEP #$20
  BCS .far

  LDA.w SprYH, X : XBA : LDA.w SprY, X
  REP #$20
  SEC : SBC.b $20
  BPL + : EOR.w #$FFFF : INC A : +
  CMP.b $0C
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
; Computes 16-bit screen coords ($00/$01 = SprX - $E2, $02/$03 = SprY - $E8).
MMDeku_CalcScreenXY:
{
  LDA.w SprXH, X : XBA : LDA.w SprX, X
  REP #$20
  SEC : SBC.b $E2 : STA.b $00
  SEP #$20
  LDA.w SprYH, X : XBA : LDA.w SprY, X
  REP #$20
  SEC : SBC.b $E8 : STA.b $02
  SEP #$20
  RTS
}

; Returns Carry SET if ($00/$01, $02/$03) lies strictly inside [16..220] x [20..200],
; where all MMDekuCast tiles (dx in [-4..+12], dy in [-16..+10]) are guaranteed on-screen
; with x_msb = 0 and y < $E0. Strictly uses DP $00..$03 (never touches $10..$13).
MMDeku_IsInteriorScreen:
{
  LDA.b $01 : ORA.b $03 : BNE .no
  LDA.b $00 : SEC : SBC.b #$10 : CMP.b #$CD : BCS .no
  LDA.b $02 : SEC : SBC.b #$14 : CMP.b #$B5 : BCS .no
  SEC
  RTS
.no
  CLC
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
  ; H-flip ONLY when facing Right (SprMiscC == 0); else $2D normal.
  ; NOTE: Keep strictly within ALTTP scratch DP ($00..$0F) — NEVER touch $10+ (GAMEMODE/SUBMODULE)!
  LDA.w SprMiscC, X : BEQ .k_flip
    LDA.b #$2D : STA.b $07
    BRA .k_emit
.k_flip
  LDA.b #$6D : STA.b $07

.k_emit
  JSR MMDeku_IsInteriorScreen : BCS + : BRL .k_emit_clip : +
    ; Fast 16-bit interior OAM write (DB=$00 mirrors low WRAM, $01=$03=0).
    LDA.b $07 : BIT.b #$40 : BNE .k_fast_flip
      LDA.b $00 : SEC : SBC.b #$04 : STA.b $08 : STA.b $0A ; body_x = x - 4
      LDA.b $00 : CLC : ADC.b #$0C : STA.b $0C             ; staff_x = x + 12
      BRA .k_fast_go
.k_fast_flip
    LDA.b $00 : CLC : ADC.b #$04 : STA.b $08 : STA.b $0A   ; body_x = x + 4
    LDA.b $00 : SEC : SBC.b #$04 : STA.b $0C               ; staff_x = x - 4
.k_fast_go
    LDA.b $02 : STA.b $0B                                  ; Tile 1 Y = y
    SEC : SBC.b #$10 : STA.b $09 : STA.b $0D               ; Tile 0/2 Y = y - 16
    LDA.b #$42 : CLC : ADC.b $06 : STA.b $06               ; Tile 2 CHR ($42/$43), $07=PROP
    LDA.b $07 : XBA : LDA.b $04                            ; A16 = (prop<<8)|body_top_chr
    PHX
    REP #$30
    LDY.b $90
    STA.w $0002, Y                                         ; Tile 0 CHR+PROP
    LDA.b $08 : STA.w $0000, Y                             ; Tile 0 X,Y
    LDA.b $0A : STA.w $0004, Y                             ; Tile 1 X,Y
    LDA.b $0C : STA.w $0008, Y                             ; Tile 2 X,Y (y-16)
    CLC : ADC.w #$0800 : STA.w $000C, Y                    ; Tile 3 X,Y (y-8)
    CLC : ADC.w #$0800 : STA.w $0010, Y                    ; Tile 4 X,Y (y)
    CLC : ADC.w #$0800 : STA.w $0014, Y                    ; Tile 5 X,Y (y+8)
    LDA.b $06 : STA.w $000A, Y                             ; Tile 2 CHR+PROP
    CLC : ADC.w #$0010 : STA.w $000E, Y                    ; Tile 3 CHR+PROP
    CLC : ADC.w #$0010 : STA.w $0012, Y                    ; Tile 4 CHR+PROP
    CLC : ADC.w #$0010 : STA.w $0016, Y                    ; Tile 5 CHR+PROP
    LDA.b $02 : XBA : ORA.b $00 : CLC : ADC.w #$0A00 : STA.w $0018, Y ; Tile 6 Shadow X,Y
    LDA.w #$286C : STA.w $001A, Y                          ; Tile 6 Shadow CHR+PROP
    SEP #$20
    LDA.b $07 : XBA : LDA.b $05                            ; Tile 1 CHR+PROP
    REP #$20
    STA.w $0006, Y
    LDY.b $92
    LDA.w #$0202 : STA.w $0000, Y
    LDA.w #$0000 : STA.w $0002, Y : STA.w $0004, Y
    SEP #$20
    LDA.b #$02 : STA.w $0006, Y
    SEP #$10
    PLX
    RTS

.k_emit_clip
  LDY.b #$00

  ; Tile 0: 16x16 Body Top (body_x, y - 16)
  JSR .load_body_x
  REP #$20
  LDA.b $02 : SEC : SBC.w #$0010 : STA.b $0A
  SEP #$20
  LDA.b #$02 : STA.b $0C
  LDA.b $07  : STA.b $0D
  LDA.b $04  : STA.b $0E
  JSR MMDeku_EmitOam

  ; Tile 1: 16x16 Body Bot (body_x, y)
  JSR .load_body_x
  REP #$20
  LDA.b $02 : STA.b $0A
  SEP #$20
  LDA.b #$02 : STA.b $0C
  LDA.b $07  : STA.b $0D
  LDA.b $05  : STA.b $0E
  JSR MMDeku_EmitOam

  ; Tile 2: 8x8 Scepter Row 0 ($42/$43) at (staff_x, y - 16)
  JSR .load_staff_x
  REP #$20
  LDA.b $02 : SEC : SBC.w #$0010 : STA.b $0A
  SEP #$20
  STZ.b $0C
  LDA.b $07  : STA.b $0D
  LDA.b #$42 : CLC : ADC.b $06 : STA.b $0E
  JSR MMDeku_EmitOam

  ; Tile 3: 8x8 Scepter Row 1 ($52/$53) at (staff_x, y - 8)
  JSR .load_staff_x
  REP #$20
  LDA.b $02 : SEC : SBC.w #$0008 : STA.b $0A
  SEP #$20
  STZ.b $0C
  LDA.b $07  : STA.b $0D
  LDA.b #$52 : CLC : ADC.b $06 : STA.b $0E
  JSR MMDeku_EmitOam

  ; Tile 4: 8x8 Scepter Row 2 ($62/$63) at (staff_x, y)
  JSR .load_staff_x
  REP #$20
  LDA.b $02 : STA.b $0A
  SEP #$20
  STZ.b $0C
  LDA.b $07  : STA.b $0D
  LDA.b #$62 : CLC : ADC.b $06 : STA.b $0E
  JSR MMDeku_EmitOam

  ; Tile 5: 8x8 Scepter Row 3 ($72/$73) at (staff_x, y + 8)
  JSR .load_staff_x
  REP #$20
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

.load_body_x
  LDA.b $07 : BIT.b #$40 : BNE .bx_flip
    REP #$20 : LDA.b $00 : SEC : SBC.w #$0004 : STA.b $08 : SEP #$20 : RTS
.bx_flip
  REP #$20 : LDA.b $00 : CLC : ADC.w #$0004 : STA.b $08 : SEP #$20 : RTS

.load_staff_x
  LDA.b $07 : BIT.b #$40 : BNE .sx_flip
    REP #$20 : LDA.b $00 : CLC : ADC.w #$000C : STA.b $08 : SEP #$20 : RTS
.sx_flip
  REP #$20 : LDA.b $00 : SEC : SBC.w #$0004 : STA.b $08 : SEP #$20 : RTS
}

; --- Village Deku Butler ($A0 Sub $04): Slot 0 Sheet $A6 SP-5 ($3B/$7B), 5 OAM ---
MMDeku_DrawRoyalButler:
{
  JSL Sprite_PrepOamCoord : BCC .on_screen
    RTS
.on_screen
  JSL Sprite_OAM_AllocateDeferToPlayer
  JSR MMDeku_CalcScreenXY
  LDY.b #$00

  ; Select head row: F0 ($04/$05 at dy=-12, $3B/$3B) vs F1 blink ($09/$09 at dy=-11, $3B/$7B)
  LDA.w SprFrame, X : AND.b #$01 : BNE .f1
    LDA.b #$04 : STA.b $04
    LDA.b #$05 : STA.b $05
    LDA.b #$3B : STA.b $06
    LDA.b #$F4 : STA.b $07 ; -12
    BRA .emit
.f1
  LDA.b #$09 : STA.b $04
  LDA.b #$09 : STA.b $05
  LDA.b #$7B : STA.b $06
  LDA.b #$F5 : STA.b $07   ; -11

.emit
  JSR MMDeku_IsInteriorScreen : BCS + : BRL .emit_clip : +
    ; Fast 16-bit interior OAM write (DB=$00 mirrors low WRAM, $01=$03=0).
    LDA.b $00 : SEC : SBC.b #$04 : STA.b $08 : STA.b $0C ; x - 4
    LDA.b $00 : CLC : ADC.b #$04 : STA.b $0A : STA.b $0E ; x + 4
    LDA.b $02 : CLC : ADC.b $07  : STA.b $09 : STA.b $0B ; head_y
    LDA.b $02 : CLC : ADC.b #$04 : STA.b $0D : STA.b $0F ; body_y
    LDA.b #$3B : XBA : LDA.b $04                         ; Tile 0 CHR+PROP
    PHX
    REP #$30
    LDY.b $90
    STA.w $0002, Y
    LDA.b $08 : STA.w $0000, Y                           ; Tile 0 X,Y
    LDA.b $0A : STA.w $0004, Y                           ; Tile 1 X,Y
    LDA.b $05 : STA.w $0006, Y                           ; Tile 1 CHR($05)+PROP($06)
    LDA.b $0C : STA.w $0008, Y                           ; Tile 2 X,Y
    LDA.w #$3B24 : STA.w $000A, Y                        ; Tile 2 CHR+PROP
    LDA.b $0E : STA.w $000C, Y                           ; Tile 3 X,Y
    LDA.w #$3B25 : STA.w $000E, Y                        ; Tile 3 CHR+PROP
    LDA.b $02 : XBA : ORA.b $00 : CLC : ADC.w #$0A00 : STA.w $0010, Y ; Shadow X,Y
    LDA.w #$286C : STA.w $0012, Y                        ; Shadow CHR+PROP
    LDY.b $92
    LDA.w #$0202 : STA.w $0000, Y : STA.w $0002, Y
    SEP #$20 : STA.w $0004, Y
    SEP #$10
    PLX
    RTS

.emit_clip
  ; Tile 0: Head Left 16x16 at (x - 4, y + signext($07)) — strictly inside DP $00..$0F!
  REP #$20
  LDA.b $00 : SEC : SBC.w #$0004 : STA.b $08
  LDA.b $07 : ORA.w #$FF00 : CLC : ADC.b $02 : STA.b $0A
  SEP #$20
  LDA.b #$02 : STA.b $0C
  LDA.b #$3B : STA.b $0D
  LDA.b $04  : STA.b $0E
  JSR MMDeku_EmitOam

  ; Tile 1: Head Right 16x16 at (x + 4, y + signext($07))
  REP #$20
  LDA.b $00 : CLC : ADC.w #$0004 : STA.b $08
  LDA.b $07 : ORA.w #$FF00 : CLC : ADC.b $02 : STA.b $0A
  SEP #$20
  LDA.b #$02 : STA.b $0C
  LDA.b $06  : STA.b $0D
  LDA.b $05  : STA.b $0E
  JSR MMDeku_EmitOam

  ; Tile 2: Body Left 16x16 ($24) at (x - 4, y + 4)
  REP #$20
  LDA.b $00 : SEC : SBC.w #$0004 : STA.b $08
  LDA.b $02 : CLC : ADC.w #$0004 : STA.b $0A
  SEP #$20
  LDA.b #$02 : STA.b $0C
  LDA.b #$3B : STA.b $0D
  LDA.b #$24 : STA.b $0E
  JSR MMDeku_EmitOam

  ; Tile 3: Body Right 16x16 ($25) at (x + 4, y + 4)
  REP #$20
  LDA.b $00 : CLC : ADC.w #$0004 : STA.b $08
  LDA.b $02 : CLC : ADC.w #$0004 : STA.b $0A
  SEP #$20
  LDA.b #$02 : STA.b $0C
  LDA.b #$3B : STA.b $0D
  LDA.b #$25 : STA.b $0E
  JSR MMDeku_EmitOam

  ; Tile 4: 16x16 Ground Shadow ($6C, Page 0 SP4) at (x, y + 10)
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

; --- Village Deku Princess ($A0 Sub $05): Slot 0 Sheet $A6 SP-5 ($3B/$7B), 5 OAM ---
MMDeku_DrawRoyalPrincess:
{
  JSL Sprite_PrepOamCoord : BCC .on_screen
    RTS
.on_screen
  JSL Sprite_OAM_AllocateDeferToPlayer
  JSR MMDeku_CalcScreenXY
  LDY.b #$00

  ; F0: crown $07 at dy=-12 + dress/face $27 at dy=+4
  ; F1: crown $07 at dy=-11 + blink dress/face $29 at dy=+4
  LDA.w SprFrame, X : AND.b #$01 : BNE .f1
    LDA.b #$27 : STA.b $04
    LDA.b #$F4 : STA.b $07 ; -12
    BRA .emit
.f1
  LDA.b #$29 : STA.b $04
  LDA.b #$F5 : STA.b $07   ; -11

.emit
  JSR MMDeku_IsInteriorScreen : BCS + : BRL .p_emit_clip : +
    ; Fast 16-bit interior OAM write (DB=$00 mirrors low WRAM, $01=$03=0).
    LDA.b $00 : SEC : SBC.b #$04 : STA.b $08 : STA.b $0C ; x - 4
    LDA.b $00 : CLC : ADC.b #$04 : STA.b $0A : STA.b $0E ; x + 4
    LDA.b $02 : CLC : ADC.b $07  : STA.b $09 : STA.b $0B ; crown_y
    LDA.b $02 : CLC : ADC.b #$04 : STA.b $0D : STA.b $0F ; dress_y
    LDA.b #$3B : STA.b $05                               ; $04/$05 = ($3B<<8)|dress_chr
    PHX
    REP #$30
    LDY.b $90
    LDA.b $08 : STA.w $0000, Y                           ; Tile 0 X,Y
    LDA.w #$3B07 : STA.w $0002, Y                        ; Tile 0 Crown L
    LDA.b $0A : STA.w $0004, Y                           ; Tile 1 X,Y
    LDA.w #$7B07 : STA.w $0006, Y                        ; Tile 1 Crown R
    LDA.b $0C : STA.w $0008, Y                           ; Tile 2 X,Y
    LDA.b $04 : STA.w $000A, Y                           ; Tile 2 Dress L ($3B)
    ORA.w #$4000 : STA.w $000E, Y                        ; Tile 3 Dress R ($7B)
    LDA.b $0E : STA.w $000C, Y                           ; Tile 3 X,Y
    LDA.b $02 : XBA : ORA.b $00 : CLC : ADC.w #$0A00 : STA.w $0010, Y ; Shadow X,Y
    LDA.w #$286C : STA.w $0012, Y                        ; Shadow CHR+PROP
    LDY.b $92
    LDA.w #$0202 : STA.w $0000, Y : STA.w $0002, Y
    SEP #$20 : STA.w $0004, Y
    SEP #$10
    PLX
    RTS

.p_emit_clip
  ; Compute 16-bit crown Y = $02 + signext($07) in DP $05..$06 (strictly inside $00..$0F!)
  REP #$20
  LDA.b $07 : ORA.w #$FF00 : CLC : ADC.b $02 : STA.b $05
  SEP #$20

  ; Tile 0: Crown Left ($07, $3B) at (x - 4, crown_y)
  REP #$20
  LDA.b $00 : SEC : SBC.w #$0004 : STA.b $08
  LDA.b $05 : STA.b $0A
  SEP #$20
  LDA.b #$02 : STA.b $0C
  LDA.b #$3B : STA.b $0D
  LDA.b #$07 : STA.b $0E
  JSR MMDeku_EmitOam

  ; Tile 1: Crown Right ($07, $7B) at (x + 4, crown_y)
  REP #$20
  LDA.b $00 : CLC : ADC.w #$0004 : STA.b $08
  LDA.b $05 : STA.b $0A
  SEP #$20
  LDA.b #$02 : STA.b $0C
  LDA.b #$7B : STA.b $0D
  LDA.b #$07 : STA.b $0E
  JSR MMDeku_EmitOam

  ; Tile 2: Face/Dress Left ($27/$29, $3B) at (x - 4, y + 4)
  REP #$20
  LDA.b $00 : SEC : SBC.w #$0004 : STA.b $08
  LDA.b $02 : CLC : ADC.w #$0004 : STA.b $0A
  SEP #$20
  LDA.b #$02 : STA.b $0C
  LDA.b #$3B : STA.b $0D
  LDA.b $04  : STA.b $0E
  JSR MMDeku_EmitOam

  ; Tile 3: Face/Dress Right ($27/$29, $7B) at (x + 4, y + 4)
  REP #$20
  LDA.b $00 : CLC : ADC.w #$0004 : STA.b $08
  LDA.b $02 : CLC : ADC.w #$0004 : STA.b $0A
  SEP #$20
  LDA.b #$02 : STA.b $0C
  LDA.b #$7B : STA.b $0D
  LDA.b $04  : STA.b $0E
  JSR MMDeku_EmitOam

  ; Tile 4: 16x16 Ground Shadow ($6C, Page 0 SP4) at (x, y + 10)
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

; --- Village Scrub Citizen ($06 SP-5), Merchant ($07 SP-1), Scout ($08 SP-3) ---
; Draws from Slot 2 Sheet $B8 ($84-$BF); zero overlap with Deku Flower ($80-$83/$A0-$A3).
; Poses in SprFrame: 0=Stand, 1=Talk, 2=Chirp, 3=Peek, 4=ShyBurrow, 5=HopSalute.
MMDeku_DrawVillageScrub:
{
  JSL Sprite_PrepOamCoord : BCC .on_screen
    RTS
.on_screen
  JSL Sprite_OAM_AllocateDeferToPlayer
  JSR MMDeku_CalcScreenXY

  ; Compute attr ($07) = base palette in SprMiscE | H-flip ($40) when facing Right (SprMiscC==0)
  LDA.w SprMiscE, X : BNE .pal_ok
    LDA.b #$2B
.pal_ok
  STA.b $07
  LDA.w SprMiscC, X : BNE .no_flip
    LDA.b $07 : ORA.b #$40 : STA.b $07
.no_flip

  LDA.w SprFrame, X : BEQ .stand_pose
  CMP.b #$06 : BCS .stand_pose
    BRL .two_part_pose
.stand_pose
  JSR MMDeku_IsInteriorScreen : BCS + : BRL .stand_clip : +
    ; Fast 16-bit interior OAM write (DB=$00 mirrors low WRAM, $01=$03=0).
    LDA.b $00 : STA.b $08 : STA.b $0A              ; tile0_x & foot_l_x (norm)
    CLC : ADC.b #$08 : STA.b $0C                   ; foot_r_x (norm)
    LDA.b $07 : BIT.b #$40 : BEQ .sf_noflip
      LDA.b $0C : PHA : LDA.b $0A : STA.b $0C : PLA : STA.b $0A
.sf_noflip
    LDA.b $02 : SEC : SBC.b #$08 : STA.b $09       ; top_y = y - 8
    LDA.b $02 : CLC : ADC.b #$08 : STA.b $0B : STA.b $0D ; foot_y = y + 8
    LDA.b #$84 : STA.b $06                         ; $06/$07 = ($07<<8)|$84
    PHX
    REP #$30
    LDY.b $90
    LDA.b $08 : STA.w $0000, Y                     ; Tile 0 X,Y
    LDA.b $0A : STA.w $0004, Y                     ; Tile 1 Foot L X,Y
    LDA.b $0C : STA.w $0008, Y                     ; Tile 2 Foot R X,Y
    LDA.b $06 : STA.w $0002, Y                     ; Tile 0 CHR=$84 + PROP
    CLC : ADC.w #$0030 : STA.w $0006, Y            ; Tile 1 CHR=$B4 + PROP
    INC A : STA.w $000A, Y                         ; Tile 2 CHR=$B5 + PROP
    LDA.b $02 : XBA : ORA.b $00 : CLC : ADC.w #$0A00 : STA.w $000C, Y ; Shadow X,Y
    LDA.w #$286C : STA.w $000E, Y                  ; Shadow CHR+PROP
    LDY.b $92
    LDA.w #$0002 : STA.w $0000, Y                  ; [0]=16x16, [1]=8x8
    LDA.w #$0200 : STA.w $0002, Y                  ; [2]=8x8, [3]=16x16
    SEP #$30
    PLX
    RTS

.stand_clip
  ; --- Pose 0 (Stand): Top 16x16 ($84) + 2x 8x8 feet ($B4/$B5) + Shadow ($6C) = 4 slots ---
  LDY.b #$00

  ; Tile 0: Top 16x16 ($84) at (x, y - 8)
  REP #$20
  LDA.b $00 : STA.b $08
  LDA.b $02 : SEC : SBC.w #$0008 : STA.b $0A
  SEP #$20
  LDA.b #$02 : STA.b $0C
  LDA.b $07  : STA.b $0D
  LDA.b #$84 : STA.b $0E
  JSR MMDeku_EmitOam

  ; Tile 1: 8x8 Foot L ($B4) at (x + 0/8, y + 8)
  LDA.b $07 : AND.b #$40 : BEQ .f1_norm
    REP #$20
    LDA.b $00 : CLC : ADC.w #$0008 : STA.b $08
    BRA .f1_y
.f1_norm
  REP #$20
  LDA.b $00 : STA.b $08
.f1_y
  LDA.b $02 : CLC : ADC.w #$0008 : STA.b $0A
  SEP #$20
  STZ.b $0C
  LDA.b $07  : STA.b $0D
  LDA.b #$B4 : STA.b $0E
  JSR MMDeku_EmitOam

  ; Tile 2: 8x8 Foot R ($B5) at (x + 8/0, y + 8)
  LDA.b $07 : AND.b #$40 : BNE .f2_flip
    REP #$20
    LDA.b $00 : CLC : ADC.w #$0008 : STA.b $08
    BRA .f2_y
.f2_flip
  REP #$20
  LDA.b $00 : STA.b $08
.f2_y
  LDA.b $02 : CLC : ADC.w #$0008 : STA.b $0A
  SEP #$20
  STZ.b $0C
  LDA.b $07  : STA.b $0D
  LDA.b #$B5 : STA.b $0E
  JSR MMDeku_EmitOam

  ; Tile 3: 16x16 Ground Shadow ($6C, Page 0 SP4) at (x, y + 10)
  REP #$20
  LDA.b $00 : STA.b $08
  LDA.b $02 : CLC : ADC.w #$000A : STA.b $0A
  SEP #$20
  LDA.b #$02 : STA.b $0C
  LDA.b #$28 : STA.b $0D
  LDA.b #$6C : STA.b $0E
  JSR MMDeku_EmitOam
  RTS

.two_part_pose
  ; Poses 1..5 -> index 0..4 in 4-byte pose table (top_chr, bot_chr, top_dy, bot_dy)
  ; Keep strictly inside ALTTP scratch DP ($00..$0F) — stack bot_dy!
  DEC A : ASL #2
  PHX : TAX
  LDA.l .pose_tbl, X   : STA.b $04 ; top_chr (emitted FIRST -> in front!)
  LDA.l .pose_tbl+1, X : STA.b $05 ; bot_chr
  LDA.l .pose_tbl+2, X : STA.b $06 ; signed top_dy
  LDA.l .pose_tbl+3, X             ; signed bot_dy -> stack
  PLX
  PHA

  JSR MMDeku_IsInteriorScreen : BCS + : BRL .two_part_clip : +
    ; Fast 16-bit interior OAM write for Poses 1..5 (dy in [-14..+10], dx=0; DB=$00 mirrors low WRAM).
    PLA : CLC : ADC.b $02 : STA.b $0B       ; Tile 1 Bot Y = y + bot_dy
    LDA.b $02 : CLC : ADC.b $06 : STA.b $09 ; Tile 0 Top Y = y + top_dy
    LDA.b $00 : STA.b $08 : STA.b $0A : STA.b $0C ; Tile 0/1/2 X = x
    LDA.b $02 : CLC : ADC.b #$0A : STA.b $0D ; Tile 2 Shadow Y = y + 10
    LDA.b $07 : XBA : LDA.b $04             ; A16 = (attr<<8)|top_chr
    PHX
    REP #$30
    LDY.b $90
    STA.w $0002, Y                          ; Tile 0 CHR+PROP
    LDA.b $08 : STA.w $0000, Y              ; Tile 0 X,Y
    LDA.b $0A : STA.w $0004, Y              ; Tile 1 X,Y
    LDA.b $0C : STA.w $0008, Y              ; Tile 2 Shadow X,Y
    LDA.w #$286C : STA.w $000A, Y           ; Tile 2 Shadow CHR+PROP
    LDA.w #$F000 : STA.w $000C, Y           ; Tile 3 Hidden X=0, Y=$F0
    LDA.w #$286C : STA.w $000E, Y           ; Tile 3 Hidden CHR+PROP
    SEP #$20
    LDA.b $07 : XBA : LDA.b $05             ; Tile 1 CHR+PROP
    REP #$20
    STA.w $0006, Y
    LDY.b $92
    LDA.w #$0202 : STA.w $0000, Y : STA.w $0002, Y
    SEP #$30
    PLX
    RTS

.two_part_clip
  LDY.b #$00

  ; Tile 0: Top 16x16 at (x, y + sext($06))
  LDA.b $06 : BPL .tdy_pos : LDA.b #$FF : BRA .tdy_hi
.tdy_pos : LDA.b #$00
.tdy_hi : XBA : LDA.b $06
  REP #$20
  CLC : ADC.b $02 : STA.b $0A
  LDA.b $00 : STA.b $08
  SEP #$20
  LDA.b #$02 : STA.b $0C
  LDA.b $07  : STA.b $0D
  LDA.b $04  : STA.b $0E
  JSR MMDeku_EmitOam

  ; Tile 1: Bottom 16x16 at (x, y + sext(bot_dy))
  PLA : STA.b $06
  BPL .bdy_pos : LDA.b #$FF : BRA .bdy_hi
.bdy_pos : LDA.b #$00
.bdy_hi : XBA : LDA.b $06
  REP #$20
  CLC : ADC.b $02 : STA.b $0A
  LDA.b $00 : STA.b $08
  SEP #$20
  LDA.b #$02 : STA.b $0C
  LDA.b $07  : STA.b $0D
  LDA.b $05  : STA.b $0E
  JSR MMDeku_EmitOam

  ; Tile 2: 16x16 Ground Shadow ($6C, Page 0 SP4) at (x, y + 10)
  REP #$20
  LDA.b $00 : STA.b $08
  LDA.b $02 : CLC : ADC.w #$000A : STA.b $0A
  SEP #$20
  LDA.b #$02 : STA.b $0C
  LDA.b #$28 : STA.b $0D
  LDA.b #$6C : STA.b $0E
  JSR MMDeku_EmitOam

  ; Tile 3: Hide unused 4th OAM slot cleanly off-screen
  LDA.b #$00 : STA.b ($90), Y : INY
  LDA.b #$F0 : STA.b ($90), Y : INY
  LDA.b #$6C : STA.b ($90), Y : INY
  LDA.b #$28 : STA.b ($90), Y
  PHY : TYA : LSR #2 : TAY : LDA.b #$02 : STA.b ($92), Y : PLY
  RTS

; (top_chr, bot_chr, top_dy, bot_dy) for Poses 1..5
.pose_tbl
  db $84, $94, $F8, $00 ; Pose 1: Talk/Pop-Up Chatter (dy=-8, 0)
  db $84, $A6, $F8, $00 ; Pose 2: Cheerful Chirp      (dy=-8, 0)
  db $9E, $AE, $F8, $00 ; Pose 3: Cautious Peek       (dy=-8, 0)
  db $84, $94, $FC, $00 ; Pose 4: Shy Burrow-Down     (dy=-4, 0)
  db $88, $A8, $F2, $FE ; Pose 5: Joyful Hop Salute   (dy=-14, -2)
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
  ; Keep strictly inside ALTTP scratch DP ($00..$0F); pass bot_prop on stack!
  LDA.w SprMiscE, X : BEQ .normal_walk
  LDA.b $1A : AND.b #$0C : BEQ .normal_walk
    LDA.b #$46 : STA.b $04 ; Zora Mouth-Open Talk Top
    LDA.b #$64 : STA.b $05 ; Front Bot L F0
    LDA.b #$65 : STA.b $06 ; Front Bot R F0
    LDA.b #$2D : STA.b $07 ; Top prop SP-6
    PHA                    ; Bot prop SP-6 ($2D) on stack
    JMP .emit_16x24

.normal_walk
  LDA.w SprFrame, X : AND.b #$01 : STA.b $08 ; 0 or 1 (pre-EmitOam scratch)
  LDA.w SprMiscC, X : AND.b #$03 : STA.b $09 ; 0=R, 1=L, 2=D, 3=U
  PHX : TAX
  LDA.l .zora_top_chr, X  : STA.b $04
  LDA.l .zora_top_prop, X : STA.b $07
  LDA.b $09 : CMP.b #$02 : BCS .du_bot

  ; Side Left (1) or Side Right (0): select F0 ($68/$69) vs F1 ($78/$79)
  LDA.b $08 : BEQ .side_f0
    LDA.b #$78 : STA.b $05
    LDA.b #$79 : STA.b $06
    BRA .side_ready
.side_f0
  LDA.b #$68 : STA.b $05
  LDA.b #$69 : STA.b $06
.side_ready
  PLX
  LDA.b $07 : PHA
  BRA .emit_16x24

.du_bot
  ; Front (2 -> $64/$65) or Back (3 -> $66/$67): H-flip $6D bottom legs on F1 stride!
  LDA.l .zora_bot_l, X : STA.b $05
  LDA.l .zora_bot_r, X : STA.b $06
  PLX
  LDA.b $08 : BEQ .du_f0
    LDA.b #$6D : PHA
    BRA .emit_16x24
.du_f0
  LDA.b #$2D : PHA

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

  ; Pull bot_prop into $04 (top_chr no longer needed)
  PLA : STA.b $04

  ; Tile 1: 8x8 Bottom-Left (swaps X +0 / +8 on bot H-flip $04&$40) at (x + dx1, y + 8)
  LDA.b $04 : AND.b #$40 : BEQ .b1_norm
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
  LDA.b $04 : STA.b $0D
  LDA.b $05 : STA.b $0E
  JSR MMDeku_EmitOam

  ; Tile 2: 8x8 Bottom-Right (swaps X +8 / +0 on bot H-flip $04&$40) at (x + dx2, y + 8)
  LDA.b $04 : AND.b #$40 : BNE .b2_flip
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
  LDA.b $04 : STA.b $0D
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
  dw !MMDekuMsg_King          ; +$00 King -> Human Link
  dw !RiverZoraMsg_Walk       ; +$02 River Zora Walker
  dw !RiverZoraMsg_Swim       ; +$04 River Zora Swimmer
  dw !RiverZoraMsg_Clan       ; +$06 River Zora Alt Clan
  dw !MMDekuMsg_KingDeku      ; +$08 King -> Deku Link (honored guest)
  dw !MMDekuMsg_KingBlessing  ; +$0A King -> Deku Link (Canopy Trial Royal Blessing)
  dw !MMDekuMsg_ButlerHuman   ; +$0C Village Butler -> Human Link
  dw !MMDekuMsg_ButlerTrial   ; +$0E Village Butler -> Deku Link (Trial invite)
  dw !MMDekuMsg_ButlerWon     ; +$10 Village Butler -> Deku Link (Trial won)
  dw !MMDekuMsg_PrincessHuman ; +$12 Village Princess -> Human Link
  dw !MMDekuMsg_PrincessDeku  ; +$14 Village Princess -> Deku Link
  dw !MMDekuMsg_CitizenHuman  ; +$16 Citizen Scrub -> Human Link (shy muffled)
  dw !MMDekuMsg_CitizenDeku   ; +$18 Citizen Scrub -> Deku Link (friendly lore)
  dw !MMDekuMsg_MerchantHuman ; +$1A Merchant Scrub -> Human Link (cautious peek)
  dw !MMDekuMsg_MerchantDeku  ; +$1C Merchant Scrub -> Deku Link (kin gift)
  dw !MMDekuMsg_ScoutHuman    ; +$1E Scout Scrub -> Human Link (lookout)
  dw !MMDekuMsg_ScoutDeku     ; +$20 Scout Scrub -> Deku Link (hover tips)
  dw !MMDekuMsg_GoalSteward   ; +$22 Canopy Perch Goal Steward -> Deku Link (Trial won!)

; Auto-remap explicit live & staged OW Deku Village ($A8/$A9) coordinates (AreaIndex, tx, ty, subtype):
MMDeku_OwSubtypeTable:
  ; Legacy court coordinates preserved for existing unit tests / baseline ROM compat:
  db $A8, 15, 15, $03 ; Live SW $A8 court northern dais -> MM Deku King
  db $A8, 41, 17, $03 ; Lane B v1 SW $A9 royal shrine court -> MM Deku King
  ; Deku Village v2 Royal Court & Districts ($A8/$A9 Wide 64x32 coords):
  db $A8, 44, 17, $03 ; Royal Deku Pavilion Throne Dais -> MM Deku King
  db $A8, 39, 18, $04 ; Royal Forecourt West -> Village Deku Butler (Glide Trial Host)
  db $A8, 46, 19, $05 ; Royal Forecourt East -> Village Deku Princess / Noble
  db $A8, 20, 18, $06 ; Market Hummock SE -> Deku Citizen #1 (emerald)
  db $A8,  8, 25, $06 ; SW Lily Meadow -> Deku Citizen #2 (emerald)
  db $A8, 45, 27, $06 ; South Goron-Pass Promenade -> Deku Citizen #3 (emerald)
  db $A8, 16, 16, $07 ; Market Hummock Stall -> Friendly Deku Merchant Scrub (golden)
  db $A8,  7, 14, $08 ; West Gate Welcome Plaza -> Deku Village Scout (crimson)
  db $A8, 18,  8, $08 ; Northwest Canopy Islet -> Canopy Glide Trial Goal Steward (crimson)
  db $FF

; Legacy River Zora ($34) coords kept strictly for test_mm_deku_cast compatibility;
; Deku Village ($A8/$A9) no longer spawns River Zora per Scawful 2026-11-22 ruling:
MMDeku_ZoraOwTable:
  db $A8, 28, 17, $00 ; Legacy SW $A8 court plaza -> River Zora Coral-Teal Walker
  db $A8, 26, 12, $01 ; Legacy SW $A8 north lagoon -> River Zora Coral-Teal Swimmer
  db $FF

MmDeku_GfxStart:
  incbin "Data/graphics/npcs/mm_deku_cast.4bpp"
MmDeku_GfxEnd:

assert MmDeku_GfxEnd-MmDeku_GfxStart == $0800, "MM Deku Cast 4BPP sheet must be exactly 2048 bytes"
assert (MmDeku_GfxStart>>16) == $65, "MmDeku_GfxStart must reside strictly inside Bank $65"
assert ((MmDeku_GfxEnd-1)>>16) == $65, "MmDeku_GfxEnd must reside strictly inside Bank $65"

if defined("TAIL_POND_SCENE_ENABLED")
  incsrc "Sprites/NPCs/tail_pond_witches.asm"
endif
MmDekuCast_BankEnd:
assert pc() <= $660000, "MM Deku Cast exceeded Bank $65 ($658000-$65FFFF)"
print "Bank65 MM Deku Cast End:          ", pc, " (", dec($660000-pc()), " B free in bank, used ", dec(MmDekuCast_BankEnd-MmDekuCast_BankStart), " B)"

pullpc

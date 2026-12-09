; =============================================================================
; Sky Quest Progression, Ceremony, & OW $87 Tempest Harp Gate Engine
; =============================================================================
; Bank $78 wardrobe tail ($78F060..$78FFFF; master put King Dodongo 4bpp at
; $70B400..$70FFFF) — 0 B Bank $2B/$2C delta!
;
; Implements:
;   1. Shared Sky progression stage helper (`SkyQuest_GetStage`) reading:
;        - SkyQuestFlags ($7EF484):
;            !SkyQuest_Rescued4F       = $01  (4F $013F Loomi rescue)
;            !SkyQuest_HarpGifted      = $02  ($0129 Tempest Harp ceremony)
;            !SkyQuest_D8GateOpen      = $04  (OW $87 Ent 0x29 Tempest unseal)
;            !SkyQuest_BossBlowoutDone = $08  (D8 $0096 intro blowout)
;        - TempestHarpOwned ($7EF45D)
;        - Crystals ($7EF37A) & !Crystal_D8_Sky ($80)
;   2. Deliverable 3 NPC helpers called from Bank $32 (`sky_loomi.asm` /
;      `sky_wind_tribe.asm`) with zero invented story dialogue in ROM
;      (uses harmless existing placeholder message IDs pending scawful approval):
;        - `SkyLoomi_ResolveIndoorPrep`: $013F rescue visibility & $0129 Elder
;          Gentari ($07) + rescued Emissary ($00) roster assignment
;        - `SkyLoomi_Interact`: [A]-talk state reactions, 4F $013F rescue
;          trigger + chime/sparkle + departure + return wind-vent unlock, and
;          $0129 Loomi Temple Tempest Harp gift ceremony ($7EF45D = $01 + SFX3.0F)
;        - `SkyWindTribe_Interact`: [A]-talk progression dialogue across
;          $013F, $0129, $00F7, OW $84, OW $85, OW $86
;   3. Deliverable 4 OW $87 Tempest Harp Entrance Sequence:
;        - `SkyD8Gate_RenderOam`: OAM Wind-Bell / Triforce Aether Seal over
;          Ent 0x29 ($0EF8, $0090) while sealed, shatter shard burst on unseal,
;          and 4F rescue / Harp celebration sparkle halo (`SkyD8Gate_CeremonyTmr`)
;        - `SkyD8Gate_OnTempestStrike`: hooked from Col21_TickTempest Act 3
;          release; near Ent 0x29 on OW $87, plays chime + gale + tremor,
;          latches !SkyQuest_D8GateOpen, and queues Farore reaction beat
;        - `SkyD8Gate_FrameTick`: shatter/tremor + ceremony halo countdowns
;        - `SkyD8Gate_FaroreMain`: OW $87 Farore idle facing, automatic
;          post-unseal reaction beat (`SkyD8Gate_BeatPending`), and [A] talk
;
; Memory / Bank contract:
;   - Bank $70 >= $40 does NOT mirror low WRAM or PPU hardware regs.
;   - Every JSL entry saves caller DBR, establishes DBR=$00 (mirroring low
;     WRAM $0000-$1FFF cleanly for .w accesses and vanilla $05E1A7/$05E219),
;     reads all SRAM/high-WRAM/Bank-$70 tables with .l, and restores DBR/P.
; =============================================================================

!SKY_D8_GATE_DEFINED = 1

; Loomi Temple room $0129 is built once its OOSR v1 header pointer ($22:8250 + 2)
; is non-zero in the base ROM (a Yaze/z3ed room write). Until then the Elder on
; OW $86 (NW cottage) holds the Harp ceremony; once $0129 exists the Elder moves
; into the temple and the $86 copy is hidden (Sprites/NPCs/sky_loomi.asm).
if read2($228252) != $0000
  !SKY_LOOMI_TEMPLE_LIVE = 1
else
  !SKY_LOOMI_TEMPLE_LIVE = 0
endif

if not(defined("SKY_QUEST_SRAM_DEFINED"))
  !SKY_QUEST_SRAM_DEFINED   = 1
  SkyQuestFlags             = $7EF484
  !SkyQuest_Rescued4F       = $01
  !SkyQuest_HarpGifted      = $02
  !SkyQuest_D8GateOpen      = $04
  !SkyQuest_BossBlowoutDone = $08
endif

if not(defined("Crystal_D8_Sky"))
  !Crystal_D8_Sky           = $80
endif

if not(defined("SKY_D8_GATE_WRAM_DEFINED"))
  !SKY_D8_GATE_WRAM_DEFINED = 1
  TempestHarpOwned          = $7EF45D
  Tempest_State             = $7F5FD1
  SkyD8Gate_WramStart       = $7ECFEE
  SkyD8Gate_ShatterTmr      = $7ECFEE
  SkyD8Gate_BeatPending     = $7ECFEF
  SkyD8Gate_CeremonyTmr     = $7ECFF0
  SkyD8Gate_WramEnd         = $7ECFF1
endif

; OW $87 Ent 0x29 geometry & interaction constants (audit #13)
!Sky87_ScreenId       = $87
!Sky87_GateCenterX    = $0EF8   ; Ent 0x29 (15,9) arch center world X
!Sky87_GateCenterY    = $0090   ; Ent 0x29 (15,9) arch center world Y
!Sky87_TriggerRadX    = $0060   ; 96px Tempest strike reach X
!Sky87_TriggerRadY    = $0060   ; 96px Tempest strike reach Y

!SkyGate_OamAllocC    = $0DBA88 ; vanilla OAM_AllocateFromRegionC
!SkyGate_ShatterLen   = 40      ; 40 frames shatter shard + tremor FX
!SkyGate_CeremonyLen  = 48      ; 48 frames rescue sparkle / Harp celebration halo

; Audio cues (Core/sfx.asm)
!SkySfx_StormWind     = $09     ; SFX1.09 -> $012D storm gale
!SkySfx_Medallion     = $2C     ; SFX2.2C -> $012E medallion chime
!SkySfx_LockedBuzz    = $3C     ; SFX2.3C -> $012E locked/sealed chime
!SkySfx_GateRumble    = $02     ; SFX3.02 -> $012F Turtle Rock / gate tremor
!SkySfx_ItemFanfare   = $0F     ; SFX3.0F -> $012F item fanfare
!SkySfx_SolvedChime   = $1B     ; SFX3.1B -> $012F puzzle/rescue solved chime

; Approved Sky 3b core slots ($0281-$0285, decisions.org 2026-12-01).
; Optional unapproved hub/reaction slots keep harmless placeholder $013B.
!SkyMsg_Placeholder       = $013B
!SkyMsg_Rescue4F          = $0281
; 1.0 (decisions.org 2026-12-09): the 4F rescue is no longer a prerequisite,
; so stage 0 also runs the Harp ceremony; after it the Elder repeats $0282.
!SkyMsg_ElderBeforeRescue = !SkyMsg_HarpCeremony
!SkyMsg_HarpCeremony      = $0282
!SkyMsg_HarpItemGet       = $0283
!SkyMsg_ElderPostHarp     = !SkyMsg_HarpCeremony
!SkyMsg_ElderGateOpen     = !SkyMsg_HarpCeremony
!SkyMsg_ElderPostD8       = !SkyMsg_HarpCeremony
!SkyMsg_LoomiDefault      = !SkyMsg_Placeholder
!SkyMsg_LoomiPostHarp     = !SkyMsg_Placeholder
!SkyMsg_LoomiGateOpen     = !SkyMsg_Placeholder
!SkyMsg_LoomiPostD8       = !SkyMsg_Placeholder
!SkyMsg_WindTribeOw0      = !SkyMsg_Placeholder
!SkyMsg_WindTribeOw1      = !SkyMsg_Placeholder
!SkyMsg_WindTribeOw2      = !SkyMsg_Placeholder
!SkyMsg_WindTribeOw3      = !SkyMsg_Placeholder
!SkyMsg_WindTribeOw4      = !SkyMsg_Placeholder
!SkyMsg_WindTribeF7_0     = !SkyMsg_Placeholder
!SkyMsg_WindTribeF7_1     = !SkyMsg_Placeholder
!SkyMsg_WindTribeF7_2     = !SkyMsg_Placeholder
!SkyMsg_WindTribeF7_3     = !SkyMsg_Placeholder
!SkyMsg_WindTribeF7_4     = !SkyMsg_Placeholder
!SkyMsg_WindTribeSanct0  = !SkyMsg_Placeholder
!SkyMsg_WindTribeSanct1  = !SkyMsg_Placeholder
!SkyMsg_WindTribeSanct2  = !SkyMsg_Placeholder
!SkyMsg_WindTribeSanct3  = !SkyMsg_Placeholder
!SkyMsg_WindTribeSanct4  = !SkyMsg_Placeholder
!SkyMsg_FaroreSealed      = $0284
!SkyMsg_FaroreUnsealBeat  = $0285
!SkyMsg_FaroreOpen        = $0285

pushpc
org $78F060 ; @manifest-org-bank=$78

SkyD8Gate_Bank70Start:

; -----------------------------------------------------------------------------
; SkyQuest_GetStage
; Entry: M8 (any X), any DBR.
; Exit:  M8, A = progression stage 0..4, N/Z valid for A. Preserves X, Y, DBR.
;   0 = Initial (4F Emissary unrescued)
;   1 = 4F $013F Loomi rescued (!SkyQuest_Rescued4F)
;   2 = Tempest Harp gifted ($7EF45D != 0 or !SkyQuest_HarpGifted)
;   3 = OW $87 Ent 0x29 gate unsealed (!SkyQuest_D8GateOpen)
;   4 = D8 Sky Essence cleared (Crystals & !Crystal_D8_Sky)
; -----------------------------------------------------------------------------
SkyQuest_GetStage:
{
  LDA.l Crystals : AND.b #!Crystal_D8_Sky : BEQ .chk_gate
    LDA.b #$04 : RTL
.chk_gate
  LDA.l SkyQuestFlags : BIT.b #!SkyQuest_D8GateOpen : BEQ .chk_harp
    LDA.b #$03 : RTL
.chk_harp
  BIT.b #!SkyQuest_HarpGifted : BNE .stage2
  LDA.l TempestHarpOwned : BEQ .chk_rescue
.stage2
    LDA.b #$02 : RTL
.chk_rescue
  LDA.l SkyQuestFlags : BIT.b #!SkyQuest_Rescued4F : BEQ .stage0
    LDA.b #$01 : RTL
.stage0
  LDA.b #$00 : RTL
}

; -----------------------------------------------------------------------------
; SkyLoomi_ResolveIndoorPrep
; Entry: M8/X8, any DBR, $00 = local_x (0..31), $01 = local_y (0..31),
;        $A0/$A1 = room word, X = sprite slot.
; Exit:  M8/X8, preserves X, DBR restored.
;        A = $FF to despawn sprite cleanly; else A = resolved subtype ($00..$08).
; -----------------------------------------------------------------------------
SkyLoomi_ResolveIndoorPrep:
{
  REP #$20
  LDA.b $A0
  CMP.w #$013F : BNE .chk_129
    SEP #$20
    LDA.l SkyQuestFlags : BIT.b #!SkyQuest_Rescued4F : BEQ .ret_emissary
      LDA.b #$FF : RTL            ; already rescued on 4F -> moved to $0129!

.chk_129
  CMP.w #$0129 : BNE .default_sub
    SEP #$20
    ; Loomi Temple ($0129): Elder Gentari is placed at Tile16 (15, 6) with raw sub 0.
    LDA.b $00 : CMP.b #15 : BNE .temple_acolyte
    LDA.b $01 : CMP.b #6  : BNE .temple_acolyte
      LDA.b #$07 : RTL            ; !Sub_Loomi_Elder
.temple_acolyte
    ; Rescued Loomi Emissary in $0129 appears ONLY after 4F rescue!
    LDA.l SkyQuestFlags : BIT.b #!SkyQuest_Rescued4F : BNE .ret_emissary
      LDA.b #$FF : RTL

.default_sub
  SEP #$20
.ret_emissary
  LDA.b #$00 : RTL
}

; -----------------------------------------------------------------------------
; SkyLoomi_Interact
; Entry: M8/X8, DBR < $40 (Bank $32), X = sprite slot.
; Handles:
;   - 4F $013F rescue [A]-talk -> SkyQuestFlags |= !SkyQuest_Rescued4F, chime +
;     sparkle halo, 1-way return vent unlock, clean post-dialog departure.
;   - $0129 Elder Gentari ($07) progression + Tempest Harp ceremony
;     (TempestHarpOwned = $01, SkyQuestFlags |= !SkyQuest_HarpGifted, SFX3.0F).
;   - Stage-aware placeholder [A]-talk for all other Loomi across $0129/$00F7/$84-$86.
; -----------------------------------------------------------------------------
SkyLoomi_Interact:
{
  PHB : PEA $0000 : PLB : PLB
if defined("CUTSCENE_DIRECTOR_DEFINED")
  JSL SkyLoomi_AmbientTick|$800000
endif

  ; If 4F $013F rescue already happened this room visit, wait for dialog/sparkle end then despawn.
  LDA.w SprMiscD, X : CMP.b #$01 : BNE .check_talk
    LDA.b $10 : CMP.b #$0E : BNE + : BRL .done : +
    LDA.l SkyD8Gate_CeremonyTmr : BEQ + : BRL .done : +
      STZ.w SprState, X
      PLB : RTL

.check_talk
  ; Elder Gentari ($07): in Loomi Temple $0129 once built, else on OW $86.
  LDA.w SprSubtype, X : CMP.b #$07 : BEQ .elder
  LDA.b INDOORS : BNE + : BRL .villager : +
  REP #$20
  LDA.b $A0
  CMP.w #$013F : BNE + : JMP .is_4f_rescue : +
  BRL .villager16

.elder
  ; Elder Gentari ($07) progression table (stages 0..4)
  JSL SkyQuest_GetStage
  CMP.b #$02 : BCC .elder_ceremony
    ; Harp owned: grant Roc's Cape Lv2 once the ceremony is over.
    PHA
    JSL SkyElder_TryGrantCape
    PLA
    BCC .elder_ceremony
      PLB : RTL
.elder_ceremony
if defined("CUTSCENE_DIRECTOR_DEFINED")
  CMP.b #$02 : BCS .elder_normal
    ; Stage 0/1 Tempest Harp Ceremony (4F rescue no longer required): launch choreographed Cutscene Director sequence on [A] near Gentari
    LDA.l CsDir_Active : BNE .elder_busy
    LDA.b $F6 : BPL .elder_busy
    LDA.b $22 : SEC : SBC.w SprX, X : BPL + : EOR.b #$FF : INC A : +
    CMP.b #$22 : BCS .elder_busy
    LDA.b $20 : SEC : SBC.w SprY, X : BPL + : EOR.b #$FF : INC A : +
    CMP.b #$22 : BCS .elder_busy
      LDA.b #(CsScript_Sky129_TempestHarp&$FF)      : STA.b $00
      LDA.b #((CsScript_Sky129_TempestHarp>>8)&$FF) : STA.b $01
      LDA.b #(CsScript_Sky129_TempestHarp>>16)      : STA.b $02
      JSL CsDir_StartScript|$800000
      LDA.b #!SkyGate_CeremonyLen : STA.l SkyD8Gate_CeremonyTmr
  .elder_busy
    PLB : RTL
.elder_normal
endif
  PHA
  PHX : TAX
  LDA.l SkyLoomi_ElderMsgHi, X : TAY
  LDA.l SkyLoomi_ElderMsgLo, X
  PLX
  JSL Sprite_ShowSolicitedMessageIfPlayerFacing
  BCS .elder_spoke
    PLA : PLB : RTL
.elder_spoke
  PLA
  CMP.b #$02 : BCC + : JMP .done : +
    ; Fallback ceremony when Cutscene Director is disabled
    LDA.b #$01 : STA.l TempestHarpOwned
    LDA.l SkyQuestFlags : ORA.b #!SkyQuest_HarpGifted : STA.l SkyQuestFlags
    LDA.b #!SkySfx_ItemFanfare : STA.w $012F
    LDA.b #!SkySfx_Medallion   : STA.w $012E
    LDA.b #!SkyGate_CeremonyLen : STA.l SkyD8Gate_CeremonyTmr
    PLB : RTL

.is_4f_rescue
  SEP #$20
  LDA.l SkyQuestFlags : BIT.b #!SkyQuest_Rescued4F : BNE .villager
if defined("CUTSCENE_DIRECTOR_DEFINED")
  LDA.l CsDir_Active : BNE .done
  LDA.b $F6 : BPL .done
  LDA.b $22 : SEC : SBC.w SprX, X : BPL + : EOR.b #$FF : INC A : +
  CMP.b #$22 : BCS .done
  LDA.b $20 : SEC : SBC.w SprY, X : BPL + : EOR.b #$FF : INC A : +
  CMP.b #$22 : BCS .done
    LDA.b #(CsScript_Sky4F_LoomiRescue&$FF)      : STA.b $00
    LDA.b #((CsScript_Sky4F_LoomiRescue>>8)&$FF) : STA.b $01
    LDA.b #(CsScript_Sky4F_LoomiRescue>>16)      : STA.b $02
    JSL CsDir_StartScript|$800000
    LDA.b #!SkyGate_CeremonyLen : STA.l SkyD8Gate_CeremonyTmr
    PLB : RTL
else
  LDY.b #(!SkyMsg_Rescue4F>>8)
  LDA.b #(!SkyMsg_Rescue4F&$FF)
  JSL Sprite_ShowSolicitedMessageIfPlayerFacing : BCC .done
    LDA.l SkyQuestFlags : ORA.b #!SkyQuest_Rescued4F : STA.l SkyQuestFlags
    LDA.b #!SkySfx_SolvedChime : STA.w $012F
    LDA.b #!SkySfx_Medallion   : STA.w $012E
    LDA.b #!SkyGate_CeremonyLen : STA.l SkyD8Gate_CeremonyTmr
    LDA.b #$01 : STA.w SprMiscD, X
    PLB : RTL
endif

.villager16
  SEP #$20
.villager
  JSL SkyQuest_GetStage
  PHX : TAX
  LDA.l SkyLoomi_VillagerMsgHi, X : TAY
  LDA.l SkyLoomi_VillagerMsgLo, X
  PLX
  JSL Sprite_ShowSolicitedMessageIfPlayerFacing

.done
  PLB : RTL
}

; -----------------------------------------------------------------------------
; SkyWindTribe_Interact
; Entry: M8/X8, DBR < $40 (Bank $32), X = sprite slot.
; Location-bucket x progression-stage [A]-talk across OW $84-$86, $00F7, $0129/$013F.
; -----------------------------------------------------------------------------
SkyWindTribe_Interact:
{
  PHB : PEA $0000 : PLB : PLB
if defined("CUTSCENE_DIRECTOR_DEFINED")
  JSL WindTribe_AmbientTick|$800000
endif

  ; Compute location bucket * 5:
  ;   0 = OW ($84/$85/$86) -> offset 0
  ;   1 = Room $00F7         -> offset 5
  ;   2 = Temple $0129/$013F -> offset 10
  LDA.b INDOORS : BNE .chk_uw
    LDA.b #$00 : BRA .add_stage
.chk_uw
  REP #$20
  LDA.b $A0 : CMP.w #$00F7 : BNE .temple
    SEP #$20
    LDA.b #$05 : BRA .add_stage
.temple
  SEP #$20
  LDA.b #$0A

.add_stage
  PHA
  JSL SkyQuest_GetStage
  CLC : ADC 1, S
  STA 1, S
  PLA
  PHX : TAX
  LDA.l SkyWindTribe_MsgHi, X : TAY
  LDA.l SkyWindTribe_MsgLo, X
  PLX
  JSL Sprite_ShowSolicitedMessageIfPlayerFacing

  PLB : RTL
}

; -----------------------------------------------------------------------------
; SkyD8Gate_FrameTick
; Entry: any M/X, any DBR. Called once per playable frame from Col21Items_FrameTick.
; Ticks SkyD8Gate_ShatterTmr (horizontal tremor) and SkyD8Gate_CeremonyTmr.
; -----------------------------------------------------------------------------
SkyD8Gate_FrameTick:
{
  PHB : PHP : SEP #$30 : PEA $0000 : PLB : PLB

  LDA.l SkyD8Gate_ShatterTmr : BEQ .chk_ceremony
    DEC : STA.l SkyD8Gate_ShatterTmr
    BNE .apply_tremor
      LDA.l Tempest_State : BNE .chk_ceremony
        STZ.w $011A : STZ.w $011B
        BRA .chk_ceremony
  .apply_tremor
    LDA.l Tempest_State : BNE .chk_ceremony
      LDA.b $1A : AND.b #$02 : BEQ .neg_t
        LDA.b #$02 : STA.w $011A : STZ.w $011B
        BRA .chk_ceremony
  .neg_t
      LDA.b #$FE : STA.w $011A
      LDA.b #$FF : STA.w $011B

.chk_ceremony
  LDA.l SkyD8Gate_CeremonyTmr : BEQ .done
    LDA.b $11 : BNE .done
    LDA.b $10 : CMP.b #$07 : BEQ .dec_cer
    CMP.b #$09 : BNE .done
  .dec_cer
    LDA.l SkyD8Gate_CeremonyTmr : DEC : STA.l SkyD8Gate_CeremonyTmr

.done
  PLP : PLB : RTL
}

; -----------------------------------------------------------------------------
; SkyD8Gate_OnTempestStrike
; Entry: M8/X8, any DBR. Called from Col21_TickTempest `.to_strike` (Act 3 release).
; When outdoors on OW $87 within radius of Ent 0x29 ($0EF8, $0090) and still
; sealed, plays chime + gale + tremor, starts shatter FX, sets
; !SkyQuest_D8GateOpen in SkyQuestFlags, and queues Farore's reaction beat.
; -----------------------------------------------------------------------------
SkyD8Gate_OnTempestStrike:
{
  PHB : PHP : SEP #$30 : PEA $0000 : PLB : PLB

  LDA.b $1B : BNE .done
  LDA.b $8A : CMP.b #!Sky87_ScreenId : BNE .done
  LDA.l SkyQuestFlags : BIT.b #!SkyQuest_D8GateOpen : BNE .done

  REP #$20
  LDA.b $22 : CLC : ADC.w #$0008 : SEC : SBC.w #!Sky87_GateCenterX
  BPL + : EOR.w #$FFFF : INC A : +
  CMP.w #(!Sky87_TriggerRadX+1) : BCS .done16

  LDA.b $20 : CLC : ADC.w #$0008 : SEC : SBC.w #!Sky87_GateCenterY
  BPL + : EOR.w #$FFFF : INC A : +
  CMP.w #(!Sky87_TriggerRadY+1) : BCS .done16
  SEP #$20

  LDA.l SkyQuestFlags : ORA.b #!SkyQuest_D8GateOpen : STA.l SkyQuestFlags
  LDA.b #!SkyGate_ShatterLen : STA.l SkyD8Gate_ShatterTmr
  LDA.b #$01 : STA.l SkyD8Gate_BeatPending

  LDA.b #!SkySfx_StormWind  : STA.w $012D ; gale
  LDA.b #!SkySfx_Medallion  : STA.w $012E ; chime
  LDA.b #!SkySfx_GateRumble : STA.w $012F ; gate opening tremor
  LDA.b #$02 : STA.w $011A : STZ.w $011B
  BRA .done

.done16
  SEP #$20
.done
  PLP : PLB : RTL
}

; -----------------------------------------------------------------------------
; SkyD8Gate_FaroreMain
; Entry: M8/X8, DBR < $40 (Bank $32/$06), X = sprite slot.
; Runs on OW $87 for Farore ($73) instead of vanilla intro cutscene:
;   - Solid talkable NPC facing toward Link
;   - Automatically fires post-unseal reaction beat once shatter/Tempest ends
;   - [A]-talk state lines before/after !SkyQuest_D8GateOpen
; -----------------------------------------------------------------------------
SkyD8Gate_FaroreMain:
{
  JSL Sprite_PlayerCantPassThrough
  JSL Sprite_DirectionToFacePlayer ; Y = 0:R, 1:L, 2:D, 3:U

  STZ.w $0D90, X
  PHX : PHY
  TYA : TAX
  LDA.l SkyGate_FaroreDirFrame, X
  PLY : PLX
  STA.w SprFrame, X

  PHB : PEA $0000 : PLB : PLB

  LDA.l SkyD8Gate_BeatPending : BEQ .talk_check
  LDA.l SkyD8Gate_ShatterTmr  : BNE .talk_check
  LDA.l Tempest_State         : BNE .talk_check
  LDA.b $10 : CMP.b #$09      : BNE .talk_check
  LDA.b $11 : BNE .talk_check
    LDA.b #$00 : STA.l SkyD8Gate_BeatPending
if defined("CUTSCENE_DIRECTOR_DEFINED")
    LDA.b #(CsScript_Sky87_FaroreUnseal&$FF)      : STA.b $00
    LDA.b #((CsScript_Sky87_FaroreUnseal>>8)&$FF) : STA.b $01
    LDA.b #(CsScript_Sky87_FaroreUnseal>>16)      : STA.b $02
    JSL CsDir_StartScript|$800000
else
    LDY.b #(!SkyMsg_FaroreUnsealBeat>>8)
    LDA.b #(!SkyMsg_FaroreUnsealBeat&$FF)
    JSL Sprite_ShowMessageUnconditional
endif
    PLB : RTL

.talk_check
  LDA.l SkyQuestFlags : BIT.b #!SkyQuest_D8GateOpen : BNE .is_open
    LDY.b #(!SkyMsg_FaroreSealed>>8)
    LDA.b #(!SkyMsg_FaroreSealed&$FF)
    BRA .show_talk
.is_open
  LDY.b #(!SkyMsg_FaroreOpen>>8)
  LDA.b #(!SkyMsg_FaroreOpen&$FF)
.show_talk
  JSL Sprite_ShowSolicitedMessageIfPlayerFacing
  PLB : RTL
}

; -----------------------------------------------------------------------------
; SkyD8Gate_RenderOam
; Entry: M8/X8, DBR=$0D (called post-Ancilla from GustJar_LinkPoseOamHook).
; Exit:  Preserves $00..$0F, DBR, M8/X8.
; Renders:
;   1. OW $87 Ent 0x29 OAM Wind-Bell / Triforce Aether Seal while sealed
;   2. OW $87 Shatter shard burst while SkyD8Gate_ShatterTmr > 0
;   3. Rescue / Tempest Harp celebration golden halo while SkyD8Gate_CeremonyTmr > 0
; -----------------------------------------------------------------------------
SkyD8Gate_RenderOam:
{
  ; Fast-exit (~14 cycles) when idle / outside OW $87
  LDA.l SkyD8Gate_CeremonyTmr : BNE .need_draw
  LDA.b $1B : BNE .fast_exit
  LDA.b $8A : CMP.b #!Sky87_ScreenId : BNE .fast_exit
  LDA.l SkyD8Gate_ShatterTmr : BNE .need_draw
  LDA.l SkyQuestFlags : BIT.b #!SkyQuest_D8GateOpen : BEQ .need_draw
.fast_exit
  RTL

.need_draw
  PHB
  REP #$20
  LDA.b $00 : PHA : LDA.b $02 : PHA : LDA.b $04 : PHA : LDA.b $06 : PHA
  LDA.b $08 : PHA : LDA.b $0A : PHA : LDA.b $0C : PHA : LDA.b $0E : PHA
  SEP #$30
  PEA $0000 : PLB : PLB

  LDA.b $11 : BNE .exit
  LDA.b $10 : CMP.b #$09 : BEQ .mod_ok
  CMP.b #$07 : BNE .exit
.mod_ok

  ; Dispatch active visual FX priority: shatter -> sealed gate -> ceremony halo
  LDA.b $1B : BNE .chk_ceremony_only
  LDA.b $8A : CMP.b #!Sky87_ScreenId : BNE .chk_ceremony_only
  LDA.l SkyD8Gate_ShatterTmr : BEQ .chk_sealed_gate
    JSR SkyGate_DrawShatterOam
    BRA .exit
.chk_sealed_gate
  LDA.l SkyQuestFlags : BIT.b #!SkyQuest_D8GateOpen : BNE .chk_ceremony_only
    JSR SkyGate_DrawSealOam
    BRA .exit

.chk_ceremony_only
  LDA.l SkyD8Gate_CeremonyTmr : BEQ .exit
    JSR SkyGate_DrawCeremonyOam

.exit
  REP #$20
  PLA : STA.b $0E : PLA : STA.b $0C : PLA : STA.b $0A : PLA : STA.b $08
  PLA : STA.b $06 : PLA : STA.b $04 : PLA : STA.b $02 : PLA : STA.b $00
  SEP #$20
  PLB
  RTL
}

; --- Seal OAM: 8 sprites forming Wind-Bell / Triforce Aether Seal over Ent 0x29 ---
; Mode M8/X8, DBR=$00. Allocates $20 (8 slots) from Region C ($0DBA88).
SkyGate_DrawSealOam:
{
  LDA.b #$20
  JSL !SkyGate_OamAllocC
  LDX.b #$00 : LDY.b #$00

  ; Anchor center world coords ($08, $0A) = (!Sky87_GateCenterX, !Sky87_GateCenterY)
  REP #$20
  LDA.w #!Sky87_GateCenterX : STA.b $08
  LDA.w #!Sky87_GateCenterY : STA.b $0A
  SEP #$20

  ; 0..2: 3 Triforce Wind-Bell vertices (top crest + BL + BR chimes) pulsing vertically
  LDA.b $1A : LSR #3 : AND.b #$03 : STA.b $0C
  LDA.b #$00 : STA.b $0D        ; loop idx 0..7
.loop
  LDA.b $0D : CMP.b #$03 : BCS .orbit_motes
    ; Triforce triangle offsets
    PHX
    LDX.b $0D
    LDA.l SkyGate_TriDx, X : JSR SkyGate_SignExt16
    CLC : ADC.b $08 : STA.b $00
    SEP #$20
    LDA.l SkyGate_TriDy, X : JSR SkyGate_SignExt16
    CLC : ADC.b $0A : STA.b $02
    SEP #$20
    PLX
    ; Slight vertical bell shimmer (0/+1) on odd $0C
    LDA.b $0C : AND.b #$01 : BEQ +
      REP #$20 : INC.b $02 : SEP #$20
    +
    LDA.b #$34 : STA.b $06      ; Pal 2 gold Wind-Bell crest
    LDA.b #$8D                  ; sparkle/crest glyph
    JSR SkyGate_EmitWorld8
    BRA .next_slot

.orbit_motes
  ; 3..7: 5 rotating Aether gale motes around circle radius 13
  LDA.b $1A : LSR #2
  CLC : ADC.b $0D : ADC.b $0D : ADC.b $0D
  AND.b #$07
  PHX : TAX
  LDA.l SkyGate_OrbitDx, X : JSR SkyGate_SignExt16
  CLC : ADC.b $08 : STA.b $00
  SEP #$20
  LDA.l SkyGate_OrbitDy, X : JSR SkyGate_SignExt16
  CLC : ADC.b $0A : STA.b $02
  SEP #$20
  PLX
  LDA.b $0D : EOR.b $1A : AND.b #$01 : BEQ .mote_pal1
    LDA.b #$34 : STA.b $06
    LDA.b #$8D
    BRA .emit_mote
.mote_pal1
  LDA.b #$32 : STA.b $06
  LDA.b #$B7
.emit_mote
  JSR SkyGate_EmitWorld8

.next_slot
  INC.b $0D
  LDA.b $0D : CMP.b #$08 : BCS + : BRL .loop : +
  RTS
}

; --- Shatter OAM: 8 outward bursting wind-bell shards around Ent 0x29 ---
SkyGate_DrawShatterOam:
{
  LDA.b #$20
  JSL !SkyGate_OamAllocC
  LDX.b #$00 : LDY.b #$00

  LDA.b #!SkyGate_ShatterLen : SEC : SBC.l SkyD8Gate_ShatterTmr ; elapsed 0..39
  LSR A : INC A                 ; scale step 1..20 (multiplies unit vectors * 2)
  STA.b $0E

  LDA.b #$00 : STA.b $0D
.loop
  PHX
  LDX.b $0D
  ; dx = SkyGate_ShardVecX[idx] * scale
  LDA.l SkyGate_ShardVecX, X
  JSR SkyGate_MulVec8
  CLC : ADC.w #!Sky87_GateCenterX : STA.b $00
  SEP #$20
  LDA.l SkyGate_ShardVecY, X
  JSR SkyGate_MulVec8
  CLC : ADC.w #!Sky87_GateCenterY : STA.b $02
  SEP #$20
  PLX

  LDA.b $0D : EOR.b $1A : AND.b #$01 : BEQ .pal1
    LDA.b #$34 : STA.b $06
    LDA.b #$8D
    BRA .emit
.pal1
  LDA.b #$32 : STA.b $06
  LDA.b #$B7
.emit
  JSR SkyGate_EmitWorld8

  INC.b $0D
  LDA.b $0D : CMP.b #$08 : BCC .loop
  RTS
}

; --- Ceremony OAM: 4 orbiting golden celebration sparkles around Link ---
SkyGate_DrawCeremonyOam:
{
  LDA.b #$10                    ; 4 sprites (16 bytes)
  JSL !SkyGate_OamAllocC
  LDX.b #$00 : LDY.b #$00

  REP #$20
  LDA.b $22 : CLC : ADC.w #$0008 : STA.b $08
  LDA.b $20 : CLC : ADC.w #$0004 : STA.b $0A
  SEP #$20

  LDA.b #$00 : STA.b $0D
.loop
  LDA.b $1A : LSR #2
  CLC : ADC.b $0D : ADC.b $0D
  AND.b #$07
  PHX : TAX
  LDA.l SkyGate_OrbitDx, X : JSR SkyGate_SignExt16
  CLC : ADC.b $08 : STA.b $00
  SEP #$20
  LDA.l SkyGate_OrbitDy, X : JSR SkyGate_SignExt16
  CLC : ADC.b $0A : STA.b $02
  SEP #$20
  PLX

  LDA.b $0D : AND.b #$01 : BEQ .p1
    LDA.b #$34 : STA.b $06 : LDA.b #$8D : BRA .emit
.p1
  LDA.b #$32 : STA.b $06 : LDA.b #$B7
.emit
  JSR SkyGate_EmitWorld8

  INC.b $0D
  LDA.b $0D : CMP.b #$04 : BCC .loop
  RTS
}

; Signed 8-bit A -> 16-bit signed A (returns with M=16!)
SkyGate_SignExt16:
{
  REP #$20
  AND.w #$00FF
  BIT.w #$0080 : BEQ + : ORA.w #$FF00 : +
  RTS
}

; Multiply signed unit delta A (-2..+2) by positive scalar $0E (1..20) * 2.
; In: M8, A=vec (-2..+2), $0E=scale. Out: M16 A = signed offset. Preserves X, Y, $08..$0F.
SkyGate_MulVec8:
{
  CMP.b #$00 : BEQ .zero
  BMI .neg
    PHA
    LDA.b #$00 : BRA .mag
.neg
  EOR.b #$FF : INC A : PHA
  LDA.b #$01
.mag
  STA.b $07                     ; $07 = sign (0=pos, 1=neg)
  REP #$20
  LDA.b $0E : AND.w #$00FF : ASL A ; scalar * 2
  STA.b $04
  SEP #$20
  PLA                           ; A = |vec| (1 or 2)
  CMP.b #$02 : BNE .val_ok
    REP #$20
    LDA.b $04 : ASL A : STA.b $04
    SEP #$20
.val_ok
  REP #$20
  LDA.b $07 : AND.w #$00FF : BEQ .pos
    LDA.b $04 : EOR.w #$FFFF : INC A
    RTS
.pos
  LDA.b $04
  RTS
.zero
  REP #$20 : LDA.w #$0000 : RTS
}

; Emit one 8x8 world sprite ($00=worldX16, $02=worldY16, A=tile, $06=attr).
; Always consumes 1 OAM slot (X, Y) — emits Y=$F0 if offscreen so allocated slots
; are cleanly initialized. Entry: M8/X8, DBR=$00. Advances X+=1, Y+=4.
SkyGate_EmitWorld8:
{
  PHA                           ; save tile
  REP #$20
  LDA.b $00 : SEC : SBC.b $E2 : CMP.w #$00F8 : BCS .off16
  STA.b $04
  LDA.b $02 : SEC : SBC.b $E8 : CMP.w #$00E0 : BCS .off16
  SEP #$20
  STA.b $05
  LDA.b $04 : STA.b ($90), Y : INY
  LDA.b $05 : STA.b ($90), Y : INY
  PLA       : STA.b ($90), Y : INY
  LDA.b $06 : STA.b ($90), Y
  PHX : TXY : LDA.b #$00 : STA.b ($92), Y
  TYA : INC A : ASL #2 : TAY : PLX
  INX
  RTS
.off16
  SEP #$20
  PLA                           ; discard tile
  LDA.b #$00 : STA.b ($90), Y : INY
  LDA.b #$F0 : STA.b ($90), Y : INY
  LDA.b #$8D : STA.b ($90), Y : INY
  LDA.b #$00 : STA.b ($90), Y
  PHX : TXY : LDA.b #$00 : STA.b ($92), Y
  TYA : INC A : ASL #2 : TAY : PLX
  INX
  RTS
}

; -----------------------------------------------------------------------------
; Data Tables (Bank $70)
; -----------------------------------------------------------------------------
SkyLoomi_ElderMsgLo:
  db (!SkyMsg_ElderBeforeRescue&$FF)
  db (!SkyMsg_HarpCeremony&$FF)
  db (!SkyMsg_ElderPostHarp&$FF)
  db (!SkyMsg_ElderGateOpen&$FF)
  db (!SkyMsg_ElderPostD8&$FF)
SkyLoomi_ElderMsgHi:
  db (!SkyMsg_ElderBeforeRescue>>8)
  db (!SkyMsg_HarpCeremony>>8)
  db (!SkyMsg_ElderPostHarp>>8)
  db (!SkyMsg_ElderGateOpen>>8)
  db (!SkyMsg_ElderPostD8>>8)

SkyLoomi_VillagerMsgLo:
  db (!SkyMsg_LoomiDefault&$FF)
  db (!SkyMsg_LoomiDefault&$FF)
  db (!SkyMsg_LoomiPostHarp&$FF)
  db (!SkyMsg_LoomiGateOpen&$FF)
  db (!SkyMsg_LoomiPostD8&$FF)
SkyLoomi_VillagerMsgHi:
  db (!SkyMsg_LoomiDefault>>8)
  db (!SkyMsg_LoomiDefault>>8)
  db (!SkyMsg_LoomiPostHarp>>8)
  db (!SkyMsg_LoomiGateOpen>>8)
  db (!SkyMsg_LoomiPostD8>>8)

SkyWindTribe_MsgLo:
  ; Bucket 0: Overworld ($84, $85, $86) stages 0..4
  db (!SkyMsg_WindTribeOw0&$FF), (!SkyMsg_WindTribeOw1&$FF), (!SkyMsg_WindTribeOw2&$FF), (!SkyMsg_WindTribeOw3&$FF), (!SkyMsg_WindTribeOw4&$FF)
  ; Bucket 1: Temple 1F ($00F7) stages 0..4
  db (!SkyMsg_WindTribeF7_0&$FF), (!SkyMsg_WindTribeF7_1&$FF), (!SkyMsg_WindTribeF7_2&$FF), (!SkyMsg_WindTribeF7_3&$FF), (!SkyMsg_WindTribeF7_4&$FF)
  ; Bucket 2: Sanctuary ($0129, $013F) stages 0..4
  db (!SkyMsg_WindTribeSanct0&$FF), (!SkyMsg_WindTribeSanct1&$FF), (!SkyMsg_WindTribeSanct2&$FF), (!SkyMsg_WindTribeSanct3&$FF), (!SkyMsg_WindTribeSanct4&$FF)
SkyWindTribe_MsgHi:
  db (!SkyMsg_WindTribeOw0>>8), (!SkyMsg_WindTribeOw1>>8), (!SkyMsg_WindTribeOw2>>8), (!SkyMsg_WindTribeOw3>>8), (!SkyMsg_WindTribeOw4>>8)
  db (!SkyMsg_WindTribeF7_0>>8), (!SkyMsg_WindTribeF7_1>>8), (!SkyMsg_WindTribeF7_2>>8), (!SkyMsg_WindTribeF7_3>>8), (!SkyMsg_WindTribeF7_4>>8)
  db (!SkyMsg_WindTribeSanct0>>8), (!SkyMsg_WindTribeSanct1>>8), (!SkyMsg_WindTribeSanct2>>8), (!SkyMsg_WindTribeSanct3>>8), (!SkyMsg_WindTribeSanct4>>8)

; Sprite_DirectionToFacePlayer Y (0:R, 1:L, 2:D, 3:U) -> Farore SprFrame (6=right, 7=left, 0=front, 5=back)
SkyGate_FaroreDirFrame:
  db $06, $07, $00, $05

SkyGate_TriDx:
  db $00, $F5, $0B              ; 0, -11, +11
SkyGate_TriDy:
  db $F4, $06, $06              ; -12, +6, +6

SkyGate_OrbitDx:
  db 13, 9, 0, -9, -13, -9, 0, 9
SkyGate_OrbitDy:
  db 0, 9, 13, 9, 0, -9, -13, -9

SkyGate_ShardVecX:
  db 2, 1, 0, -1, -2, -1, 0, 1
SkyGate_ShardVecY:
  db 0, 1, 2, 1, 0, -1, -2, -1

SkyD8Gate_Bank70End:
assert pc() <= $78F700, "Dungeons/sky_d8_gate.asm exceeded $78F060..$78F6FF (before Core/Cutscene/director.asm at $78F700)"
pullpc

if defined("CUTSCENE_DIRECTOR_DEFINED")
; Dedicated Cutscene Director Script Slice in Bank $66 tail ($66FB00..$66FFFF, 1,280 B free after PortalRod $66FA60)
pushpc
org $66FB00 ; @manifest-org-bank=$66
CsScripts_SkyStart:

; Sky 4F ($013F) Loomi Rescue Sequence (Actor 0 = Loomi Emissary, Actor 1 = Link)
CsScript_Sky4F_LoomiRescue:
{
  %cs_face(!CsAct_Primary, !CsDir_ToLink)
  %cs_emote(!CsAct_Primary, !CsEmote_Exclaim, 28)
  %cs_sfx(2, $1B)                       ; solved chime
  %cs_hop(!CsAct_Primary, 1)            ; 14px joyful relief hop!
  %cs_wait(8)
  %cs_lock(0)                         ; joypad on: $0083F8 zeroes input while InCutScene
  %cs_text($0281)                       ; approved 4F Loomi rescue text
  %cs_lock(1)
  %cs_set_sram($F484, $01)              ; SkyQuestFlags |= !SkyQuest_Rescued4F
  %cs_sfx(1, $2C)                       ; medallion sparkle chime
  %cs_emote(!CsAct_Primary, !CsEmote_Note, 36)
  %cs_hop(!CsAct_Primary, 0)            ; happy chirp hop
  %cs_hop(!CsAct_Primary, 2)            ; rising departure lift toward $0129
  %cs_despawn(!CsAct_Primary)
  %cs_end()
}

; Sky Loomi Temple ($0129) Elder Gentari Tempest Harp Ceremony
CsScript_Sky129_TempestHarp:
{
  %cs_face(!CsAct_Primary, !CsDir_ToLink)
  %cs_face(!CsAct_Link, !CsDir_Up)
  %cs_emote(!CsAct_Primary, !CsEmote_Note, 32)
  %cs_hop(!CsAct_Primary, 0)            ; Elder Gentari excited greeting hop
  %cs_lock(0)                         ; joypad on: $0083F8 zeroes input while InCutScene
  %cs_text($0282)                       ; approved Harp ceremony speech
  %cs_lock(1)
  %cs_sfx(2, $0F)                       ; item fanfare
  %cs_sfx(1, $2C)                       ; medallion shimmer
  %cs_flash(14, $7F)                    ; warm gold COLDATA blessing pulse
  %cs_pose(!CsAct_Link, 1, 56)          ; Link one-hand item-raise pose!
  %cs_emote(!CsAct_Link, !CsEmote_Sparkle, 48)
  %cs_set_sram($F45D, $01)              ; TempestHarpOwned = $01
  %cs_set_sram($F484, $02)              ; SkyQuestFlags |= !SkyQuest_HarpGifted
  %cs_wait(36)
  %cs_lock(0)                         ; joypad on: $0083F8 zeroes input while InCutScene
  %cs_text($0283)                       ; approved Harp item-get message
  %cs_lock(1)
  %cs_emote(!CsAct_Primary, !CsEmote_Note, 28)
  %cs_end()
}

; OW $87 Tempest Harp Unseal -> Farore Step-Forward Reaction
CsScript_Sky87_FaroreUnseal:
{
  %cs_face(!CsAct_Primary, !CsDir_ToLink)
  %cs_emote(!CsAct_Primary, !CsEmote_Exclaim, 28)
  %cs_hop(!CsAct_Primary, 0)
  %cs_wait(8)
  %cs_lock(0)                         ; joypad on: $0083F8 zeroes input while InCutScene
  %cs_text($0285)                       ; approved Farore unseal reaction
  %cs_lock(1)
  %cs_emote(!CsAct_Primary, !CsEmote_Sparkle, 32)
  %cs_end()
}

; Act III Beat 25: Master Sword Pedestal — Farore reclaims her power from Meadow Blade
; Actor 0 = Farore, Actor 1 = Link
CsScript_Beat25_Pedestal:
{
  %cs_face(!CsAct_Primary, !CsDir_ToLink)
  %cs_face(!CsAct_Link, !CsDir_Up)
  %cs_emote(!CsAct_Primary, !CsEmote_Sparkle, 48)
  %cs_sfx(1, $2C)                       ; medallion resonance chime
  %cs_flash(16, $5F)                    ; emerald Farore power-reclaim pulse
  %cs_shake(14)
  %cs_pose(!CsAct_Link, 1, 44)          ; Link raises Meadow Blade as power returns
  %cs_emote(!CsAct_Link, !CsEmote_Sparkle, 44)
  %cs_wait(40)
  %cs_sfx(2, $1B)                       ; centered blessing chime
  %cs_flash(12, $7F)                    ; warm gold Master Sword readiness pulse
  %cs_wait(16)
  %cs_end()
}

; Act I: Ranch Girl Ocarina / Epona's Song Celebration
; Actor 0 = Ranch Girl, Actor 1 = Link
CsScript_Act1_RanchCelebrate:
{
  %cs_emote(!CsAct_Primary, !CsEmote_Note, 36)
  %cs_hop(!CsAct_Primary, 0)
  %cs_sfx(1, $2C)
  %cs_flash(10, $7F)                    ; warm gold ranch blessing pulse
  %cs_emote(!CsAct_Link, !CsEmote_Note, 36)
  %cs_wait(20)
  %cs_end()
}

; Wind Tribe Option C Ambient Awareness (Bank $66; caller DBR=$32 mirrors low WRAM, M=8, X=8)
WindTribe_AmbientTick:
{
  LDA.l CsDir_Active : BNE .done
  LDA.w SprMiscE, X : BMI .done
  TXA : EOR.b $1A : AND.b #$07 : BNE .done
    LDA.b $22 : SEC : SBC.w SprX, X
    BPL + : EOR.b #$FF : INC A : +
    CMP.b #$2C : BCS .done
    LDA.b $20 : SEC : SBC.w SprY, X
    BPL + : EOR.b #$FF : INC A : +
    CMP.b #$2C : BCS .done
      LDA.b #$80 : STA.w SprMiscE, X
      LDA.w $02B2 : CMP.b #$0A : BEQ .emote_magic
      LDA.w SprSubtype, X : CMP.b #$02 : BNE .emote_greet
    .emote_magic
      LDA.b #!CsEmote_Sparkle : LDY.b #$24
      JSL CsDir_SpawnEmote|$800000
      RTL
    .emote_greet
      LDA.b #!CsEmote_Exclaim : LDY.b #$16
      JSL CsDir_SpawnEmote|$800000
.done
  RTL
}

; Act I Ranch Girl FX helpers (Bank $66; saves Bank $32 bytes for twinrova_heart_drop)
RanchGirl_OcarinaFx:
{
  PHX : PHY
  LDA.b #!CsEmote_Sparkle : LDY.b #$24
  JSL CsDir_SpawnEmote|$800000
  PLY : PLX
  RTL
}

RanchGirl_EponaFx:
{
  PHX : PHY
  LDA.b #$00 : LDX.b #$0E : LDY.b #$7F ; warm gold Epona's Song blessing pulse
  JSL CsDir_TriggerFx|$800000
  LDA.b #!CsEmote_Note : LDY.b #$28 : LDX.b #!CsSlot_Link
  JSL CsDir_SpawnEmote|$800000
  PLY : PLX
  RTL
}

; Act II Darmani & Sea Zora FX helpers (Bank $66; saves Bank $64/$67 bytes)
Darmani_RevealFx:
{
  PHX : PHY
  LDA.b #$08 : LDX.b #$0E : LDY.b #$9F ; cyan Lens-of-Truth reveal pulse
  JSL CsDir_TriggerFx|$800000
  PLY : PLX
  PHX : PHY
  LDA.b #!CsEmote_Exclaim : LDY.b #$1C
  JSL CsDir_SpawnEmote|$800000
  PLY : PLX
  RTL
}

Darmani_HealFx:
{
  LDA.b #$21 : STA.w $012E              ; mystical spirit-departure SFX
  LDA.b #$2D : STA.w $012F              ; milestone mask-earned jingle
  PHX : PHY
  LDA.b #$10 : LDX.b #$14 : LDY.b #$7F ; 16f tremor + 20f warm gold Goron Mask pulse
  JSL CsDir_TriggerFx|$800000
  LDA.b #!CsEmote_Sparkle : LDY.b #$30 : LDX.b #!CsSlot_Link
  JSL CsDir_SpawnEmote|$800000
  PLY : PLX
  RTL
}

SeaZora_ElderFx:
{
  BCC .done
  PHX : PHY
  LDA.b #!CsEmote_Sparkle : LDY.b #$1C
  JSL CsDir_SpawnEmote|$800000
  PLY : PLX
.done
  RTL
}

SeaZora_GuitarFx:
{
  BCC .done
  PHX : PHY
  LDA.b #!CsEmote_Note : LDY.b #$20
  JSL CsDir_SpawnEmote|$800000
  PLY : PLX
.done
  RTL
}

SeaZora_TalkFx:
{
  BCC .done
  LDA.w SprSubtype, X
  CMP.b #$0C : BEQ SeaZora_ElderFx   ; !Sub_SeaZora_Elder
  CMP.b #$0A : BEQ SeaZora_ElderFx   ; !Sub_SeaZora_Sentinel
  CMP.b #$08 : BEQ SeaZora_GuitarFx  ; !Sub_SeaZora_Guitarist
  CMP.b #$0B : BEQ SeaZora_GuitarFx  ; !Sub_SeaZora_Docker
.done
  RTL
}

Kydreeok_HealFx:
{
  LDA.b #$00 : STA.l BossKit_Quake
  REP #$20
  STZ.w $011A : STZ.w $011C
  SEP #$20
  PHX : PHY
  LDA.b #$00 : LDX.b #$10 : LDY.b #$9F ; cyan-white Song of Healing wash
  JSL CsDir_TriggerFx|$800000
  LDA.b #!CsEmote_Sparkle : LDY.b #$30 : LDX.b #!CsSlot_Link
  JSL CsDir_SpawnEmote|$800000
  PLY : PLX
  RTL
}

Kydreeok_FarewellFx:
{
  REP #$20
  STZ.w $0422
  STZ.w $0424
  SEP #$20
  PHX : PHY
  LDA.b #$0C : LDX.b #$14 : LDY.b #$7F ; warm gold farewell pulse + subtle tremor
  JSL CsDir_TriggerFx|$800000
  LDA.b #!CsEmote_Note : LDY.b #$28 : LDX.b #!CsSlot_Link
  JSL CsDir_SpawnEmote|$800000
  PLY : PLX
  RTL
}

CsScripts_SkyEnd:
print "Sky Cutscene Scripts Bank $66 end PC: ", pc, " (", dec(CsScripts_SkyEnd-CsScripts_SkyStart), " B, ", dec($670000-CsScripts_SkyEnd), " B free)"
assert pc() <= $670000, "Sky Cutscene Director scripts exceeded Bank $66 tail ($66FB00..$66FFFF)"
pullpc
endif

; Sky 1.0 helpers (Elder Cape grant, placeholder-talker hide) in the Bank $66 tail
; after the Sky cutscene scripts. Bank $66 >= $40: callers keep DBR=$00 or use .l.
if defined("CUTSCENE_DIRECTOR_DEFINED")
  assert CsScripts_SkyEnd <= $66FE00, "Sky cutscene scripts overran the Sky 1.0 helpers at $66FE00"
endif
pushpc
org $66FE00 ; @manifest-org-bank=$66
SkyD8Gate_Bank66HelpersStart:
; -----------------------------------------------------------------------------
; SkyElder_TryGrantCape
; Entry: M8/X8, DBR=$00, X = Elder sprite slot. Called while the Harp is owned.
; Once no cutscene, message or receipt is running and Link stands on the ground
; within the ceremony radius, gives the item $21 receipt. RocsCape_ItemReceiptUpgrade
; ($09:863E) writes $7EF34D = $02 because Link owns the Feather (set to $01 first
; when he does not, so one receipt always lands on Lv2). Exit: C=1 when granted.
; -----------------------------------------------------------------------------
SkyElder_TryGrantCape:
{
  LDA.l $7EF34D : CMP.b #$02 : BCS .no
if defined("CUTSCENE_DIRECTOR_DEFINED")
  LDA.l CsDir_Active : BNE .no
endif
  LDA.b $10 : CMP.b #$07 : BEQ + : CMP.b #$09 : BNE .no : +
  LDA.b $11 : BNE .no
  LDA.b $5D : BNE .no
  LDA.b $4D : BNE .no
  LDA.w $02DA : BNE .no            ; already holding an item up
  LDA.l SkyD8Gate_CeremonyTmr : BNE .no
  LDA.b $22 : SEC : SBC.w SprX, X : BPL + : EOR.b #$FF : INC A : +
  CMP.b #$22 : BCS .no
  LDA.b $20 : SEC : SBC.w SprY, X : BPL + : EOR.b #$FF : INC A : +
  CMP.b #$22 : BCS .no
    LDA.l $7EF34D : BNE +
      LDA.b #$01 : STA.l $7EF34D
    +
    PHX
    LDY.b #$21 : STZ.w $02E9
    JSL Link_ReceiveItem
    PLX
    SEC : RTL
.no
  CLC : RTL
}

; -----------------------------------------------------------------------------
; SkyTalker_ShouldHide
; Entry: M8/X8, any DBR, X = sprite slot (Loomi $2F or Wind Tribe $3E), SprSubtype set.
; Exit:  C=1 -> despawn. Preserves X, Y.
; 1.0 ships no placeholder ($013B) talk: with !ENABLE_SKY_TALKERS == 0 every Sky
; Wind Tribe member and every Loomi except Elder Gentari ($07) and the 4F $013F
; emissary (approved $0281) is hidden. The OW $86 Elder is hidden once the
; Loomi Temple $0129 is built, so only one Elder exists.
; -----------------------------------------------------------------------------
SkyTalker_ShouldHide:
{
  LDA.l $7E0E20, X : CMP.b #$3E : BEQ .talker   ; Sprite_WindTribe
  LDA.l $7E0E30, X : CMP.b #$07 : BNE .loomi_villager
if !SKY_LOOMI_TEMPLE_LIVE == 1
    LDA.b INDOORS : BEQ .hide                 ; OW $86 Elder copy
endif
    CLC : RTL
.loomi_villager
  LDA.b INDOORS : BEQ .talker
  REP #$20
  LDA.b $A0 : CMP.w #$013F
  SEP #$20
  BEQ .show
.talker
if !ENABLE_SKY_TALKERS == 0
.hide
  SEC : RTL
endif
.show
  CLC : RTL
if !ENABLE_SKY_TALKERS != 0
.hide
  SEC : RTL
endif
}

SkyD8Gate_Bank66HelpersEnd:
print "Sky 1.0 helpers Bank $66 end PC: ", pc, " (", dec($670000-SkyD8Gate_Bank66HelpersEnd), " B free)"
assert pc() <= $670000, "Sky 1.0 helpers exceeded Bank $66 tail ($66FB00..$66FFFF)"
pullpc

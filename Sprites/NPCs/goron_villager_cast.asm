; ==============================================================================
; Goron Villager Cast (Bank $64, Slot 1 NMI 4BPP Streamer, $F2 Subtypes 3-7)
;
; Implements Set B MM Snowhead Gorons + MM Kalyxo Goron + Capcom MC Curled
; Boulder Goron as $F2 subtypes 3..7 (plus OW Subtype 2 Punching Trainer
; selector) while preserving Set A ($85 Kalyxo RockMeat guard, $8B Eon Goron,
; D6/D7 Bombchu, and explicit Subtype 2 Punching Goron 3BPP $FA) untouched:
;   - $02 = MC Punching Trainer (indoor explicit Subtype 2 -> Slot 3 $FA + OBJ5 Low)
;   - $03 = Goron Elder         (24x31, padded 24x32)       [Default $01B0]
;   - $04 = MM Kalyxo Goron     (24x32, villager/scouts/OW PunchTrainer!) [Default $01B1]
;   - $05 = Weathered Veteran   (22x34, Darmani silhouette) [Default $01A7]
;   - $06 = Young Goron         (16x22, Elder's Son)        [Default $01A8]
;   - $07 = Curled Boulder      (24x24 MC scutes + $4E dust -> uncurls to $04!)
;
; Hardware & Bank Rules:
;   - Entire module lives in LoROM Bank $64 ($648000-$64FFFF) via pushpc/pullpc;
;     zero bytes emitted into Banks $2B, $30, $31, or $32.
;   - LoROM banks $40-$6F mirror ROM at $0000-$7FFF (NEVER execute PHK : PLB).
;     Hooks force DBR = $00 (PHB : PEA.w $0000 : PLB : PLB ... PLB) and read
;     all Bank $64 ROM tables via 24-bit LDA.l.
;   - VRAM: 2,048 B linear 128x32 sheet streamed into Slot 1 ($5400-$57FF,
;     CHR $40-$7F) in 8 NMI stages x 256 B/f, mutually excluding HylianGuard,
;     WaywardNpc, MmDeku, SeaZoraCast, and MmHms on Slot 1 via Core/nmi_arbiter.
;   - Palette: Dedicated 15 lossless MM2.png BGR555 colors synced into SP-6
;     (PALB_SPR6A+2 / PAL_SPR6A+2, OAM attr $2D / $6D H-flip) via
;     LoadDayNightPaletteEffect (zero color compromise vs LW SP3/SP4).
; ==============================================================================

!GORON_CAST_NMI_UPLOAD  = 1
!GORON_CAST_NMI_DEFINED = 1

!Sub_Goron_Punching = $02
!Sub_Goron_Elder    = $03
!Sub_Goron_MmKalyxo = $04
!Sub_Goron_Darmani  = $05
!Sub_Goron_Son      = $06
!Sub_Goron_Boulder  = $07

; Per-instance behavior/dialogue roles stored in SprMiscB, X (set by OW table).
; Role 0 preserves direct-subtype defaults for indoor/test spawns.
!GoronRole_Default      = $00
!GoronRole_VillageElder = $01 ; Reacts to OW $36 Mines Opened ($7EF2B6 & $20)
!GoronRole_PunchTrainer = $02 ; Sub 4 (Slot 1) on SW $B0; reacts to Goron Mask & Gloves ($7EF354)
!GoronRole_YoungGoron   = $03 ; Bouncy hop near Link; reacts to RockMeat >= 5
!GoronRole_BoulderNap   = $04 ; Sub 7 curled boulder; shakes/dusts/uncurls near Link
!GoronRole_ScoutCliffs  = $05 ; Mt. Crenel cliff overlooks Rock Meat scout
!GoronRole_ScoutShrine  = $06 ; Shrine of Power / caldera Rock Meat connoisseur
!GoronRole_GaroRumor     = $07 ; Desert Garo phantom rumor; reacts to GaroMaskOwned
!GoronRole_DesertGuide   = $08 ; NW Goron Desert trail guide; reacts to Mines Opened
!GoronRole_DarmaniSpirit = $09 ; SW $B1 NE altar unseen spirit -> Lens reveal -> Song of Healing -> GoronMaskOwned
!GoronRole_Biggoron      = $0A ; SW $B2 summit: invisible voice under Biggoron's mouth (face is BG art) -> Summit Ore
!GoronRole_ContractPlaque = $0B ; SW $BA court: invisible solid read point on the Garrison plaque (BG art) -> RedRock bit $20

; Message IDs. Each speaker's default line is its own approved line $02B8..$02C3
; (scawful 2026-12-08, OPTIONS.md Option 1; text in Data/dialogue/expanded_messages.json, placed by the message overflow slots).
; Progression variants ("fallback") keep their earlier shared IDs until scawful
; approves lines for them. The Amphitheater Elder keeps $01E0..$01E4.
!GoronMsg_ElderPreMines   = $01E0
!GoronMsg_ElderPostMines  = $01E4
!GoronMsg_CampElder       = $02BA ; $B8 Outpost Camp Elder, pre-mines default
!GoronMsg_TrainerNoGlove  = $02BE
!GoronMsg_TrainerHasGlove = $02BF
!GoronMsg_YoungDefault    = $02BB
!GoronMsg_YoungImpressed  = $01E1 ; fallback (>= 5 Rock Meat)
!GoronMsg_BoulderGreet    = $02BC
!GoronMsg_ScoutCliffs     = $02C0
!GoronMsg_ScoutShrine     = $01B2 ; fits the Shrine Scout already (kept)
!GoronMsg_ScoutAllFound   = $01E1 ; fallback (>= 5 Rock Meat)
!GoronMsg_GaroRumor       = $02BD
!GoronMsg_GaroPeace       = $01E4 ; fallback
!GoronMsg_DesertGuidePre  = $02B9
!GoronMsg_DesertGuidePost = $01E2 ; fallback
!GoronMsg_DarmaniSpirit   = $02C1

; D6 Goron Mines ("Restart the Mine Line") crew + surrounding Red Rock
; progress-aware reactions. Defaults are the approved lines; variants are fallback.
!D6Msg_ForemanEntry          = $02C2
!D6Msg_ForemanHasHammer      = $01E1 ; fallback
!D6Msg_ForemanGoronMask      = $01E2 ; fallback
!D6Msg_ForemanCleared        = $01E4 ; fallback
!D6Msg_CrewRescued           = $02C3 ; trapped crewman: "You came for us!" (rescue)
; Not yet approved (text pack ASK, scawful): returned-crew hub lines and the
; Foreman's 1/3, 2/3, all-3 progress lines. Returned crew stay silent.
!GoronMsg_OutsideMinesOpen      = $02B8
!GoronMsg_OutsideMinesHammer    = $01E1 ; fallback
!GoronMsg_OutsideMinesGoronMask = $01B2 ; fallback
!GoronMsg_OutsideMinesCleared   = $01E4 ; fallback
!GoronMsg_ElderHasHammer        = $01E1
!GoronMsg_ElderGoronMask        = $01E2
!GoronMsg_ElderD6Cleared        = $01E4
!GoronMsg_TrainerGoronMask      = $01E1 ; fallback
!GoronMsg_DesertGuideHasHammer = $01E1 ; fallback (shares the Elder's .elder_hammer tail)
!GoronMsg_DesertGuideD6Cleared = $01E4 ; fallback (shares the Elder's .elder_d6_cleared tail)

!GoronCast_PropRight = $2D ; prio=2 ($20) | SP-6 ($0C) | OBJ page 1 ($01)
!GoronCast_PropLeft  = $6D ; H-flip ($40) | $2D

!GoronCast_BoulderWakeDist  = 40 ; px radius to wake curled boulder
!GoronCast_BoulderSleepDist = 84 ; px radius to recurl after Link leaves
!GoronCast_BoulderShakeLen  = 18 ; frames of rattle + rising dust before pop
!GoronCast_BoulderPopLen    = 10 ; frames of pop-up settle bounce after uncurl
!GoronCast_BoulderCurlLen   = 12 ; frames of recurl tuck rattle + dust

!GoronCast_OwEntrySize = 8
!GoronCast_OwTableBytes = 128 ; 15 x 8-byte entries + $FF terminator + 7B pad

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
GoronCast_SyncStablePalette:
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
  JSR GoronCast_LoadTintedColor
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

; Write one tinted SP6 target word and return it in A. Y is the byte
; offset in the cast row. Preserve Y, enter and return M/X=16.
GoronCast_LoadTintedColor:
  TYX : LDA.l GoronCast_PaletteTable,X : PHA
  TYA : CLC : ADC.w #$01C2 : TAX : PLA
  JSL LoadDayNightPaletteEffect
  RTS

; Dedicated 15 exact lossless BGR555 words from MM2.png union for SP-6 C1..C15
GoronCast_PaletteTable:
  dw $14A5, $150E, $21F4, $42DB, $5F9F ; C1-C5: dark outline + warm ochre/sandstone skin ramp
  dw $7FFF, $31DB, $529F               ; C6-C8: crisp white beard/crest + Elder coral/rose mouth
  dw $1D09, $254B, $35CF, $39CE, $4E95 ; C9-C13: Darmani/Veteran charcoal -> light silver stone ramp
  dw $675B, $294A                      ; C14-C15: pale stone highlight + spare deep charcoal

; ------------------------------------------------------------------------------
; Overworld Subtype & Role Selector (Area $8A + World X/Y -> Subtype $02..$07).
; OW sprite tables encode (Y, X, ID) without a subtype byte, so staged OW cast
; placements register here. Unlisted OW $F2 actors (like Kalyxo RockMeat Guard
; at $36 (16,34) or Lupo $5E Eon Gorons) return Carry Clear untouched.
; Entry format (8 B): db area_id, subtype, facing, role_id : dw world_x, world_y
; Entry: X = sprite slot, DBR = $00, M=8, X=8.
; Out  : C = 1 if resolved as Bank $64 cast ($03..$07) & SprSubtype/MiscA/MiscB set;
;        C = 0 otherwise (if matched Sub $02 Punching Trainer, SprSubtype=$02 and
;        SprMiscB=role_id are written so caller runs PunchGoron prep cleanly!).
; ------------------------------------------------------------------------------
GoronCast_ResolveOwSubtype:
{
  LDA.b $1B : BEQ +
    JMP .none
  +
  PHX
  LDY.b #$00
.scan
  TYX
  LDA.l GoronCast_OwAreaTable, X
  CMP.b #$FF : BNE +
    JMP .not_found
  +
  CMP.b $8A : BEQ +
    JMP .next
  +

  ; Compare |SprWorldX - entry_wx| < 16
  PLX : PHX
  LDA.w SprX, X : STA.b $00
  LDA.w SprXH, X : STA.b $01
  TYX
  REP #$20
  LDA.l GoronCast_OwAreaTable+4, X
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
  LDA.l GoronCast_OwAreaTable+6, X
  SEC : SBC.b $00
  BPL + : EOR.w #$FFFF : INC A : +
  CMP.w #16
  SEP #$20
  BCS .next

  ; Match found: read subtype, default facing, role_id
  LDA.l GoronCast_OwAreaTable+1, X : STA.b $00
  LDA.l GoronCast_OwAreaTable+2, X : STA.b $01
  LDA.l GoronCast_OwAreaTable+3, X : STA.b $02
  PLX

  LDA.b $00
  CMP.b #!Sub_Goron_Punching : BNE .check_cast
    ; OW Punching Trainer ($02): write subtype/facing/role and return C=0 so
    ; Sprite_Goron_Prep dispatches straight to PunchGoron_EnsureVram (Slot 3).
    STA.w SprSubtype, X
    LDA.b $01 : STA.w SprMiscA, X
    LDA.b $02 : STA.w SprMiscB, X
    CLC
    RTS

.check_cast
  CMP.b #!Sub_Goron_Elder : BCC .none
  CMP.b #!Sub_Goron_Boulder+1 : BCS .none
  STA.w SprSubtype, X
  LDA.b $01 : STA.w SprMiscA, X
  LDA.b $02 : STA.w SprMiscB, X
  SEC
  RTS

.next
  TYA : CLC : ADC.b #!GoronCast_OwEntrySize : TAY
  CMP.b #!GoronCast_OwTableBytes : BCS .not_found
  JMP .scan

.not_found
  PLX
.none
  CLC
  RTS
}

; Per-subtype OAM slot reservations (body pieces + optional dust + 1 shadow slot)
GoronCast_SubOamCount:
  db $07, $07, $09, $04, $08 ; Sub 3 Elder, Sub 4 MM Kalyxo, Sub 5 Veteran, Sub 6 Son, Sub 7 Boulder

GoronCast_SubPieceOffset:
  db $00, $1F, $3E, $67, $77 ; Byte offsets into GoronCast_PieceTable

; ------------------------------------------------------------------------------
; Hook called from Sprite_Goron_Prep (after D6Chu and explicit Subtype 2 checks).
; Out: Carry Set = handled as Subtypes 3-7 (caller returns PLB : RTL);
;      Carry Clear = not Subtype 3-7 (caller checks Subtype 2 / WORLDFLAG prep).
; ------------------------------------------------------------------------------
GoronCast_PrepHook:
{
  PHB : PEA.w $0000 : PLB : PLB
  SEP #$30

  LDA.w SprSubtype, X
  CMP.b #!Sub_Goron_Elder : BCC .try_ow
  CMP.b #!Sub_Goron_Boulder+1 : BCS .not_cast
    STZ.w SprMiscA, X
    STZ.w SprMiscB, X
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
  ; Preserve SprMiscA (facing) and SprMiscB (role_id) resolved from OW table!
  STZ.w SprMiscC, X
  STZ.w SprMiscD, X
  STZ.w SprTimerA, X
  ; Hide SW $B1 Darmani Spirit permanently once Goron Mask ($7EF466) is owned.
  LDA.w SprMiscB, X : CMP.b #!GoronRole_DarmaniSpirit : BNE .prep_vram
  LDA.l GoronMaskOwned : CMP.b #$01 : BNE .prep_vram
    STZ.w SprState, X
    PLB
    SEC
    RTL
.prep_vram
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
; Hook called from Sprite_Goron_Long when SprSubtype in $03..$07.
; Handles VRAM/palette sync, OAM draw + shadow, and villager/boulder AI.
; Preserves X, caller DBR.
; ------------------------------------------------------------------------------
GoronCast_LongHook:
{
  PHB : PEA.w $0000 : PLB : PLB
  SEP #$30

  LDA.w SprSubtype, X
  CMP.b #!Sub_Goron_Elder : BCC .exit
  CMP.b #!Sub_Goron_Boulder+1 : BCS .exit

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
; Hook called from KalyxoGoron_Punching (Sprites/NPCs/goron.asm) for Subtype 2
; solicited dialogue. Uses Gloves-aware messages when spawned as OW PunchTrainer
; (SprMiscB == !GoronRole_PunchTrainer); otherwise keeps vanilla $01B1.
; ------------------------------------------------------------------------------
GoronCast_PunchTalkHook:
{
  PHB : PEA.w $0000 : PLB : PLB
  SEP #$30

  LDA.w SprMiscB, X : CMP.b #!GoronRole_PunchTrainer : BNE .default_punch
    JSR GoronCast_ShowPunchTrainerMsg
    PLB : RTL

.default_punch
  %ShowSolicitedMessage($01B1)
  PLB
  RTL
}

; Shared Gloves/Goron-Mask-aware dialogue for !GoronRole_PunchTrainer
; (called via JSR from GoronCast_PunchTalkHook and tail-JMP from ShowRoleMessage).
; Requires DBR=$00, M=8, X=8, X=sprite slot.
GoronCast_ShowPunchTrainerMsg:
{
  LDA.l $7E02B2 : CMP.b #$0B : BEQ .goron_mask
  LDA.l Gloves : BEQ .no_glove
    %ShowSolicitedMessage(!GoronMsg_TrainerHasGlove)
    RTS
.goron_mask
  %ShowSolicitedMessage(!GoronMsg_TrainerGoronMask)
  RTS
.no_glove
  %ShowSolicitedMessage(!GoronMsg_TrainerNoGlove)
  RTS
}

; ------------------------------------------------------------------------------
; D6 crew room predicates: $98 Entry Hall (Foreman + returned crew) and the
; trapped-crew rooms $87 / $B8 ($D7/$D9 come from D6ChuActor_IsRoom). Keeps
; Slot 1 clean for Minecart ($A3) so the crew renders natively via Slot 2 ($85).
; Entry/exit: M=8, X=8, preserves caller P/X/Y/DBR, returns Carry Set iff $0098.
; ------------------------------------------------------------------------------
GoronCast_IsD6CrewRoom:
{
  PHP
  SEP #$20
  LDA.b $1B : BEQ .no
  LDA.b $A1 : BNE .no
  LDA.b $A0 : CMP.b #$98 : BEQ .yes
  CMP.b #$87 : BEQ .yes ; F1 Quarry Brakeman (trapped)
  CMP.b #$B8 : BNE .no  ; B1 Lift Engineer (trapped)
.yes
  PLP
  SEC
  RTL
.no
  PLP
  CLC
  RTL
}

GoronCast_IsD6CrewLoadedRoom:
{
  PHP
  SEP #$20
  LDA.b $1B : BEQ .no
  LDA.l $7E048F : BNE .no
  LDA.l $7E048E : CMP.b #$98 : BEQ .yes
  CMP.b #$87 : BEQ .yes
  CMP.b #$B8 : BNE .no
.yes
  PLP
  SEC
  RTL
.no
  PLP
  CLC
  RTL
}

; D6 crew Main / visibility hooks live in Sprites/NPCs/goron_d6_crew.asm (Bank $79).

; ------------------------------------------------------------------------------
; OW $36 foreman beside the entrance. React to current equipment and D6 progress.
; ------------------------------------------------------------------------------
GoronCast_OutsideMinesTalk:
{
  PHB : PEA.w $0000 : PLB : PLB
  SEP #$30

  LDA.l Crystals : AND.b #!Crystal_D6_GoronMines : BNE .cleared
  LDA.l $7E02B2 : CMP.b #$0B : BEQ .goron_mask
  LDA.l Hammer : BNE .hammer
    %ShowSolicitedMessage(!GoronMsg_OutsideMinesOpen)
    PLB : RTL
.goron_mask
  %ShowSolicitedMessage(!GoronMsg_OutsideMinesGoronMask)
  PLB : RTL
.hammer
  %ShowSolicitedMessage(!GoronMsg_OutsideMinesHammer)
  PLB : RTL
.cleared
  %ShowSolicitedMessage(!GoronMsg_OutsideMinesCleared)
  PLB : RTL
}

; ------------------------------------------------------------------------------
; Compute signed dx ($00/1 = SprX - LinkX), abs(dx) ($02/3), and abs(dy) ($04/5).
; Preserves X, requires DBR=$00, M=8, X=8.
; ------------------------------------------------------------------------------
GoronCast_CalcPlayerDeltas:
{
  LDA.w SprXH, X : XBA : LDA.w SprX, X
  REP #$20
  SEC : SBC.b $22
  STA.b $00
  BPL + : EOR.w #$FFFF : INC A : +
  STA.b $02
  SEP #$20

  LDA.w SprYH, X : XBA : LDA.w SprY, X
  REP #$20
  SEC : SBC.b $20
  BPL + : EOR.w #$FFFF : INC A : +
  STA.b $04
  SEP #$20
  RTS
}

; ------------------------------------------------------------------------------
; Update SprMiscA facing (0=Front, 1=Right, 2=Left) when Link within 48 px.
; Expects $00/1=dx, $02/3=abs(dx), $04/5=abs(dy) from GoronCast_CalcPlayerDeltas.
; Returns C=1 if Link within 48 px, C=0 otherwise. Preserves X.
; ------------------------------------------------------------------------------
GoronCast_FaceNearbyPlayer:
{
  REP #$20
  LDA.b $02 : CMP.w #48 : BCS .far
  LDA.b $04 : CMP.w #48 : BCS .far

  ; If Link is mostly below/above (|dx|/2 < |dy|), face Front (0);
  ; else turn Right (1, dx < 0) or Left (2, dx >= 0).
  LDA.b $02 : LSR A : CMP.b $04 : BCC .face_front
  LDA.b $00 : BPL .face_left
    SEP #$20
    LDA.b #$01 : STA.w SprMiscA, X
    SEC
    RTS
.face_left
  SEP #$20
  LDA.b #$02 : STA.w SprMiscA, X
  SEC
  RTS
.face_front
  SEP #$20
  STZ.w SprMiscA, X
  SEC
  RTS

.far
  SEP #$20
  CLC
  RTS
}

; ------------------------------------------------------------------------------
; Progress-aware Role Dialogue Dispatch (SprMiscB, X -> Message ID).
; Role 0 preserves exact Subtype 3..6 defaults ($01B0/$01B1/$01A7/$01A8).
; Preserves X, requires DBR=$00, M=8, X=8.
; ------------------------------------------------------------------------------
GoronCast_ShowRoleMessage:
{
  LDA.w SprMiscB, X
  BEQ .role_default
  CMP.b #!GoronRole_VillageElder : BNE + : JMP .role_elder : +
  CMP.b #!GoronRole_PunchTrainer : BNE + : JMP GoronCast_ShowPunchTrainerMsg : +
  CMP.b #!GoronRole_YoungGoron   : BNE + : JMP .role_young : +
  CMP.b #!GoronRole_BoulderNap   : BNE + : JMP .role_boulder : +
  CMP.b #!GoronRole_ScoutCliffs  : BNE + : JMP .role_scout_cliffs : +
  CMP.b #!GoronRole_ScoutShrine  : BNE + : JMP .role_scout_shrine : +
  CMP.b #!GoronRole_GaroRumor    : BNE + : JMP .role_garo_rumor : +
  CMP.b #!GoronRole_DesertGuide  : BNE + : JMP .role_desert_guide : +

.role_default
  LDA.w SprSubtype, X
  CMP.b #!Sub_Goron_Elder    : BEQ .def_elder
  CMP.b #!Sub_Goron_MmKalyxo : BEQ .def_kalyxo
  CMP.b #!Sub_Goron_Darmani  : BEQ .def_darmani
  CMP.b #!Sub_Goron_Boulder  : BEQ .def_kalyxo
  %ShowSolicitedMessage($01A8) ; Sub 6 Elder's Son
  RTS
.def_elder
  %ShowSolicitedMessage($01B0)
  RTS
.def_kalyxo
  %ShowSolicitedMessage($01B1)
  RTS
.def_darmani
  %ShowSolicitedMessage($01A7)
  RTS

.role_elder
  LDA.l Crystals : AND.b #!Crystal_D6_GoronMines : BNE .elder_d6_cleared
  LDA.l $7E02B2 : CMP.b #$0B : BEQ .elder_goron_mask
  LDA.l Hammer : BNE .elder_hammer
  LDA.l $7EF280+$36 : AND.b #$20 : BNE .elder_post
  ; Two Elders share the role. In the default state the $B8 Outpost Camp
  ; Elder (SW, $8A >= $80) says his own line; the $3E Amphitheater Elder
  ; keeps $01E0. Their progression variants above stay shared.
  LDA.b $8A : CMP.b #$80 : BCS .elder_camp
    %ShowSolicitedMessage(!GoronMsg_ElderPreMines)
    RTS
.elder_camp
  %ShowSolicitedMessage(!GoronMsg_CampElder)
  RTS
.elder_goron_mask
  %ShowSolicitedMessage(!GoronMsg_ElderGoronMask)
  RTS
.elder_post
  %ShowSolicitedMessage(!GoronMsg_ElderPostMines)
  RTS
.elder_hammer
  %ShowSolicitedMessage(!GoronMsg_ElderHasHammer)
  RTS
.elder_d6_cleared
  %ShowSolicitedMessage(!GoronMsg_ElderD6Cleared)
  RTS

.role_young
  LDA.l RockMeat : CMP.b #$05 : BCS .young_impressed
    %ShowSolicitedMessage(!GoronMsg_YoungDefault)
    RTS
.young_impressed
  %ShowSolicitedMessage(!GoronMsg_YoungImpressed)
  RTS

.role_boulder
  LDA.l RockMeat : CMP.b #$05 : BCS .scout_all
    %ShowSolicitedMessage(!GoronMsg_BoulderGreet)
    RTS

.role_scout_cliffs
  LDA.l RockMeat : CMP.b #$05 : BCS .scout_all
    %ShowSolicitedMessage(!GoronMsg_ScoutCliffs)
    RTS

.role_scout_shrine
  LDA.l RockMeat : CMP.b #$05 : BCS .scout_all
    %ShowSolicitedMessage(!GoronMsg_ScoutShrine)
    RTS
.scout_all
  %ShowSolicitedMessage(!GoronMsg_ScoutAllFound)
  RTS

.role_garo_rumor
  LDA.l GaroMaskOwned : BNE .garo_peace
    %ShowSolicitedMessage(!GoronMsg_GaroRumor)
    RTS
.garo_peace
  %ShowSolicitedMessage(!GoronMsg_GaroPeace)
  RTS

.role_desert_guide
  ; Hammer and D6-cleared variants show the same IDs as the Elder's, so the
  ; guide reuses those tails (Bank $64 has no room for duplicates).
  assert !GoronMsg_DesertGuideHasHammer == !GoronMsg_ElderHasHammer
  assert !GoronMsg_DesertGuideD6Cleared == !GoronMsg_ElderD6Cleared
  LDA.l Crystals : AND.b #!Crystal_D6_GoronMines : BNE .guide_d6_cleared
  LDA.l Hammer : BNE .guide_hammer
  LDA.l $7EF280+$36 : AND.b #$20 : BNE .guide_post
    %ShowSolicitedMessage(!GoronMsg_DesertGuidePre)
    RTS
.guide_post
  %ShowSolicitedMessage(!GoronMsg_DesertGuidePost)
  RTS
.guide_hammer
  JMP .elder_hammer
.guide_d6_cleared
  JMP .elder_d6_cleared
}

; ------------------------------------------------------------------------------
; Curled / Rolling Boulder Goron AI ($F2 Subtype 7):
;   Action 0 = Curled boulder (wakes when Link < 40px OR presses A nearby)
;   Action 1 = Shaking + rising rock dust puff (18f) -> pops into Action 2
;   Action 2 = Uncurled friendly MM Kalyxo Goron (settle hop + faces Link + talks)
;              -> if Link walks >= 84px away, transitions to Action 3
;   Action 3 = Recurling rattle + dust puff (12f) -> returns to Action 0
; Requires DBR=$00, M=8, X=8.
; ------------------------------------------------------------------------------
GoronCast_BoulderMain:
{
  JSR GoronCast_CalcPlayerDeltas
  LDA.w SprAction, X
  BEQ .act_curled
  CMP.b #$01 : BNE + : JMP .act_shaking : +
  CMP.b #$02 : BNE + : JMP .act_awake : +
  JMP .act_recurl

.act_curled
  STZ.w SprFrame, X
  STZ.w SprMiscC, X
  ; Wake if Link walks within 40px on both axes
  REP #$20
  LDA.b $02 : CMP.w #!GoronCast_BoulderWakeDist : BCS .check_curled_talk
  LDA.b $04 : CMP.w #!GoronCast_BoulderWakeDist : BCS .check_curled_talk
  SEP #$20
  BRA .start_shake

.check_curled_talk
  SEP #$20
  ; Also wake if Link presses A ($F6 bit 7) within 56px
  LDA.b $F6 : BPL .curled_stay
  REP #$20
  LDA.b $02 : CMP.w #56 : BCS .curled_stay_16
  LDA.b $04 : CMP.w #56 : BCS .curled_stay_16
  SEP #$20
  BRA .start_shake
.curled_stay_16
  SEP #$20
.curled_stay
  RTS

.start_shake
  LDA.b #$01 : STA.w SprAction, X
  LDA.b #!GoronCast_BoulderShakeLen : STA.w SprMiscD, X
  LDA.b #$21 : STA.w $012E ; rock rumble / wake thud SFX
  RTS

.act_shaking
  LDA.w SprMiscD, X : BEQ .pop_open
    DEC A : STA.w SprMiscD, X
    RTS
.pop_open
  LDA.b #$02 : STA.w SprAction, X
  LDA.b #!GoronCast_BoulderPopLen : STA.w SprMiscD, X
  LDA.b #$20 : STA.w $012F ; cheerful uncurl pop SFX (SFX3.$20)
  JSR GoronCast_FaceNearbyPlayer
  RTS

.act_awake
  LDA.w SprMiscD, X : BEQ .awake_settled
    DEC A : STA.w SprMiscD, X
.awake_settled
  ; Gentle breathing bob once settled
  LDA.b $1A : LSR #5 : AND.b #$01 : STA.w SprFrame, X
  JSR GoronCast_FaceNearbyPlayer
  JSR GoronCast_ShowRoleMessage

  ; Recurl back into a boulder when Link wanders far away (>= 84px) outside dialogue
  LDA.w SprMiscD, X : BNE .awake_stay
  LDA.b $10 : CMP.b #$09 : BNE .awake_stay
  REP #$20
  LDA.b $02 : CMP.w #!GoronCast_BoulderSleepDist : BCS .start_recurl
  LDA.b $04 : CMP.w #!GoronCast_BoulderSleepDist : BCS .start_recurl
  SEP #$20
.awake_stay
  RTS

.start_recurl
  SEP #$20
  LDA.b #$03 : STA.w SprAction, X
  LDA.b #!GoronCast_BoulderCurlLen : STA.w SprMiscD, X
  LDA.b #$21 : STA.w $012E
  RTS

.act_recurl
  LDA.w SprMiscD, X : BEQ .back_to_curled
    DEC A : STA.w SprMiscD, X
    RTS
.back_to_curled
  STZ.w SprAction, X
  STZ.w SprMiscA, X
  STZ.w SprFrame, X
  RTS
}

; ------------------------------------------------------------------------------
; Song of Healing cast check for SW $B1 Darmani Spirit ($01).
; Expects $02/3 = abs(dx), $04/5 = abs(dy) from GoronCast_CalcPlayerDeltas.
; Preserves X, requires DBR=$00, M=8, X=8. Out: C=1 iff fresh cast <= 55 px.
; ------------------------------------------------------------------------------
GoronCast_CheckHealingSong:
{
  LDA.b $10
  CMP.b #$09 : BEQ .mode_ok             ; Overworld (and normalized Special OW)
  CMP.b #$0B : BNE .no                  ; Un-normalized Special OW fallback
.mode_ok
  LDA.w SprFloor, X : CMP.b $EE : BNE .no
  LDA.w $02B2 : CMP.b #$03 : BEQ .no    ; Wolf cannot perform Song of Healing
if !DISABLE_ITEMS == 0
  JSL ItemBindings_EffectiveItem        ; item driving this cast on X or Y
else
  LDA.w $0202
endif
  CMP.b #$0D : BNE .no
  LDA.w $0304 : CMP.b #$08 : BNE .no    ; active flute action
  LDA.w CurrentSong : CMP.b #$01 : BNE .no ; Song 01 = Song of Healing
  LDA.b SongFlag : CMP.b #$01 : BNE .no
  LDA.b $3A : AND.b #$40 : BEQ .no      ; active flute pose
  LDA.w $03F0 : CMP.b #$80 : BNE .no    ; fresh cast frame

  REP #$20
  LDA.b $02 : CMP.w #56 : BCS .no_16
  LDA.b $04 : CMP.w #56 : BCS .no_16
  SEP #$20
  SEC
  RTS
.no_16
  SEP #$20
.no
  CLC
  RTS
}

; ------------------------------------------------------------------------------
; Darmani Spirit AI (SW $B1 NE raised twin-pillar altar, Role $09):
;   Action 0 = Unseen spirit (non-solid, no dialogue, immune to Ocarina).
;              When Lens of Truth reveals him, latches Action 1 + reveal chime
;              so opening Pause Menu to swap to Ocarina preserves his presence.
;   Action 1 = Manifested spirit -> solid, idle breathe, faces Link, talks
;              ($01A7 placeholder), heals on Song of Healing -> GoronMaskOwned.
; Requires DBR=$00, M=8, X=8.
; ------------------------------------------------------------------------------
GoronCast_DarmaniMain:
{
  LDA.l GoronMaskOwned : CMP.b #$01 : BNE .live
    STZ.w SprState, X
    RTS

.live
  LDA.w SprAction, X : BNE .manifested

  ; Action 0: Unseen spirit — wait for active Lens of Truth within 44 px circle
if defined("LENS_TRUESIGHT_API")
  JSL Lens_IsSpriteRevealed
  BCC .unseen_done
endif
    LDA.b #$01 : STA.w SprAction, X
    LDA.b #$1B : STA.w $012F            ; mystical Lens reveal chime (SFX3.$1B Puzzle jingle)
if defined("CUTSCENE_DIRECTOR_DEFINED")
    JSL Darmani_RevealFx|$800000
endif
    PHX
    JSL Sprite_SpawnPoofGarnish
    PLX
.unseen_done
  RTS

.manifested
  JSL Sprite_PlayerCantPassThrough
  LDA.b $1A : LSR #5 : AND.b #$01 : STA.w SprFrame, X
  STZ.w SprMiscC, X

  JSR GoronCast_CalcPlayerDeltas
  JSR GoronCast_FaceNearbyPlayer
  JSR GoronCast_CheckHealingSong : BCS .heal_darmani
    %ShowSolicitedMessage(!GoronMsg_DarmaniSpirit)
    RTS

.heal_darmani
  LDA.b #$01 : STA.l GoronMaskOwned
  STZ.b SongFlag
if !ENABLE_OCARINA_SONG_TINT == 1
  PHX : LDA.b #!SongTint_Healing : JSL SongTint_Start : PLX
endif
  PHX
  JSL Sprite_SpawnPoofGarnish
  PLX
if defined("CUTSCENE_DIRECTOR_DEFINED")
  JSL Darmani_HealFx|$800000
else
  LDA.b #$21 : STA.w $012E              ; mystical spirit-departure SFX
  LDA.b #$2D : STA.w $012F              ; milestone mask-earned jingle
endif
  STZ.w SprState, X
  RTS
}

; Biggoron voice (SW $B2 summit, Role $0A): invisible, solid talk point under
; his mouth. Logic lives in Bank $6A (Items/heavy_sword.asm HeavySword_BiggoronTalk).
GoronCast_BiggoronMain:
  ; Also the Garrison contract plaque (Role $0B, SW $BA court): the Bank $6A
  ; entry dispatches it to RedRock_ContractPlaqueTalk (Bank $64 has no room).
  JSL HeavySword_BiggoronTalk
  RTS

; ------------------------------------------------------------------------------
; Villager AI & Role-Aware Solicited Dialogue.
; Faces nearby player cleanly (0=Front, 1=Right, 2=Left), adds 1px slow idle
; breathe rhythm (and 2px cheerful hop for Young Goron role when Link is near),
; and dispatches Subtype 7 Curled Boulder & Role 9 Darmani state machines.
; Requires DBR=$00.
; ------------------------------------------------------------------------------
GoronCast_Main:
{
  LDA.w SprSubtype, X : CMP.b #!Sub_Goron_Boulder : BNE .not_boulder
    JSL Sprite_PlayerCantPassThrough
    JMP GoronCast_BoulderMain
.not_boulder

  LDA.w SprMiscB, X : CMP.b #!GoronRole_DarmaniSpirit : BNE .not_darmani
    JMP GoronCast_DarmaniMain
.not_darmani
  CMP.b #!GoronRole_Biggoron : BCC .not_biggoron ; $0A Biggoron, $0B plaque
    JMP GoronCast_BiggoronMain
.not_biggoron

  JSL Sprite_PlayerCantPassThrough

  ; Subtle idle breathing bob (~32 frames per toggle)
  LDA.b $1A : LSR #5 : AND.b #$01 : STA.w SprFrame, X
  STZ.w SprMiscC, X

  JSR GoronCast_CalcPlayerDeltas
  JSR GoronCast_FaceNearbyPlayer : BCC .idle_done

  ; Young Goron role gets a playful 2px bounce (16f toggle) when Link stands near!
  LDA.w SprMiscB, X : CMP.b #!GoronRole_YoungGoron : BNE .idle_done
    LDA.b $1A : LSR #4 : AND.b #$01 : ASL A : STA.w SprMiscC, X

.idle_done
  JSR GoronCast_ShowRoleMessage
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
; Draw active villager (Subtypes 3..7) when Slot 1 VRAM is live ($01).
; Preserves DP $00-$05 (Sprite_PrepOamCoord outputs) so Sprite_DrawShadow aligns.
; Out: Carry Set if drawn (caller draws shadow), Carry Clear if hidden/streaming.
; ------------------------------------------------------------------------------
GoronCast_Draw:
{
  LDA.w SprMiscB, X : CMP.b #!GoronRole_Biggoron : BCS .skip ; $0A face / $0B plaque are BG art
  CMP.b #!GoronRole_DarmaniSpirit : BNE .check_vram
    LDA.l GoronMaskOwned : CMP.b #$01 : BEQ .skip
    LDA.w SprAction, X : BEQ .skip
.check_vram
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
  SEP #$20

  ; Compute vertical lift (0..3 px upward) in A:
  ;   - Sub 7 Boulder: Act 0/1/3 = 0 lift; Act 2 pop bounce = (SprMiscD > 0) ? (SprMiscD >> 2) + 1 : (SprFrame & 1)
  ;   - Sub 3..6: SprMiscC != 0 (Young Goron bounce) ? SprMiscC : (SprFrame & 1)
  LDA.w SprSubtype, X : CMP.b #!Sub_Goron_Boulder : BNE .lift_villager
    LDA.w SprAction, X : CMP.b #$02 : BNE .lift_zero
    LDA.w SprMiscD, X : BEQ .lift_breathe
      LSR #2 : INC A ; 1..3 px settle bounce
      BRA .apply_lift
.lift_zero
    LDA.b #$00
    BRA .apply_lift

.lift_villager
  LDA.w SprMiscC, X : BNE .apply_lift
.lift_breathe
  LDA.w SprFrame, X : AND.b #$01

.apply_lift
  REP #$20
  AND.w #$00FF : EOR.w #$FFFF : INC A ; -lift
  CLC : ADC.b $02
  STA.b $06 ; $06/7 = Y_base (keeps grounded $02/$03 intact for shadow!)
  SEP #$20

  ; Check boulder horizontal shake offset during Action 1 (Shaking) or Action 3 (Recurling):
  ; Temporarily apply +-1 px to $00/$01? No — save grounded $00/$01 on stack if shaking!
  LDA.b $00 : PHA : LDA.b $01 : PHA
  LDA.w SprSubtype, X : CMP.b #!Sub_Goron_Boulder : BNE .no_shake_x
    LDA.w SprAction, X
    CMP.b #$01 : BEQ .do_shake_x
    CMP.b #$03 : BNE .no_shake_x
.do_shake_x
    LDA.w SprMiscD, X : AND.b #$02 : BEQ .shake_left
      REP #$20 : INC.b $00 : SEP #$20
      BRA .no_shake_x
.shake_left
    REP #$20 : DEC.b $00 : SEP #$20
.no_shake_x

  ; Facing 2 (Link to left) sets H-flip ($40) / attr $6D; facing 0/1 uses normal $2D
  ; (Curled boulder Action 0/1/3 always uses unflipped $2D for crisp rock lighting.)
  LDA.w SprSubtype, X : CMP.b #!Sub_Goron_Boulder : BNE .check_face
    LDA.w SprAction, X : CMP.b #$02 : BNE .normal_facing
.check_face
  LDA.w SprMiscA, X : AND.b #$03 : CMP.b #$02 : BNE .normal_facing
    LDA.b #$40                 : STA.b $04
    LDA.b #!GoronCast_PropLeft : BRA .prop_ready
.normal_facing
  STZ.b $04
  LDA.b #!GoronCast_PropRight
.prop_ready
  STA.b $05

  ; Select piece table offset:
  ;   - Sub 7 Boulder Action 2 (Awake) draws MM Kalyxo ($1F)
  ;   - Sub 7 Boulder Action 0/1/3 draws Curled Boulder ($77)
  ;   - Sub 3..6 use GoronCast_SubPieceOffset[sub - 3]
  LDA.w SprSubtype, X : CMP.b #!Sub_Goron_Boulder : BNE .std_piece
    LDA.w SprAction, X : CMP.b #$02 : BNE .use_boulder_piece
      LDA.b #$1F ; GoronCast_PieceMmKalyxo
      BRA .piece_idx_ready
.use_boulder_piece
    LDA.b #$77 ; GoronCast_PieceBoulder
    BRA .piece_idx_ready
.std_piece
  SEC : SBC.b #!Sub_Goron_Elder
  PHX : TAX : LDA.l GoronCast_SubPieceOffset|$800000, X : PLX
.piece_idx_ready
  PHX : TAX ; X = ROM piece table byte offset; 1,S = sprite slot
  LDY.b #$00

.piece_loop
  LDA.l GoronCast_PieceTable|$800000, X : CMP.b #$80 : BEQ .pieces_done
  LDA.b $04 : BNE .use_dx_flip
    LDA.l (GoronCast_PieceTable+0)|$800000, X : BRA .dx_ready
.use_dx_flip
  LDA.l (GoronCast_PieceTable+1)|$800000, X
.dx_ready
  REP #$20
  AND.w #$00FF
  BIT.w #$0080 : BEQ .dx_pos
    ORA.w #$FF00
.dx_pos
  CLC : ADC.b $00 : STA.b $08
  SEP #$20

  LDA.l (GoronCast_PieceTable+2)|$800000, X
  REP #$20
  AND.w #$00FF
  BIT.w #$0080 : BEQ .dy_pos
    ORA.w #$FF00
.dy_pos
  CLC : ADC.b $06 : STA.b $0A
  SEP #$20

  LDA.l (GoronCast_PieceTable+4)|$800000, X : STA.b $0C
  LDA.b $05                                 : STA.b $0D
  LDA.l (GoronCast_PieceTable+3)|$800000, X : STA.b $0E
  JSR GoronCast_EmitOam

  INX #5
  BRA .piece_loop

.pieces_done
  PLX ; restore sprite slot

  ; Emit 16x16 Rock Dust Puff (CHR $4E) for Sub 7 during Shaking (Act 1),
  ; Recurling (Act 3), or early pop-up (Act 2 while SprMiscD >= 4)!
  LDA.w SprSubtype, X : CMP.b #!Sub_Goron_Boulder : BNE .dust_done
    LDA.w SprAction, X
    CMP.b #$01 : BEQ .emit_dust
    CMP.b #$03 : BEQ .emit_dust
    CMP.b #$02 : BNE .dust_done
    LDA.w SprMiscD, X : CMP.b #$04 : BCC .dust_done
.emit_dust
    ; Rise smoothly upward as SprMiscD counts down
    LDA.w SprMiscD, X : LSR #2 : STA.b $0C ; temp 0..4
    REP #$20
    LDA.b $00 : CLC : ADC.w #$000A : STA.b $08
    LDA.b $0C : AND.w #$00FF
    CLC : ADC.b $02 : SEC : SBC.w #$0018 : STA.b $0A
    SEP #$20
    LDA.b #$02 : STA.b $0C ; 16x16
    LDA.b #!GoronCast_PropRight : STA.b $0D
    LDA.b #$4E : STA.b $0E ; Rock Dust Puff CHR $4E
    JSR GoronCast_EmitOam
.dust_done

  ; Restore grounded $00/$01 (X0) and saved $04/$05 for Sprite_DrawShadow
  PLA : STA.b $01
  PLA : STA.b $00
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

GoronCast_PieceSon: ; 3 pieces = 15 B + $80 -> next offset $77 (119)
  db 0,        0,         (-6)&$FF,  $49, $02
  db 0,        8,         10,        $69, $00
  db 8,        0,         10,        $6A, $00
  db $80

GoronCast_PieceBoulder: ; 6 pieces = 30 B + $80 -> total 150 B
  db (-4)&$FF, 4,         (-8)&$FF,  $4B, $02
  db 12,       (-4)&$FF,  (-8)&$FF,  $4D, $00
  db 12,       (-4)&$FF,  0,         $5D, $00
  db (-4)&$FF, 12,        8,         $6B, $00
  db 4,        4,         8,         $6C, $00
  db 12,       (-4)&$FF,  8,         $6D, $00
  db $80

assert GoronCast_PieceMmKalyxo-GoronCast_PieceTable == $1F
assert GoronCast_PieceDarmani-GoronCast_PieceTable  == $3E
assert GoronCast_PieceSon-GoronCast_PieceTable      == $67
assert GoronCast_PieceBoulder-GoronCast_PieceTable  == $77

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

; ==============================================================================
; Overworld Subtype & Role Selector Table (128 B = up to 15 x 8-byte entries).
; Format: db area_id, subtype, facing, role_id : dw world_x, world_y
; Coordinates synced 1:1 with redesigned OW $36/$37/$3E/$3F (origin $0C00,$0C00)
; and SW $B0/$B1/$B8/$B9 (origin $0000,$0C00) walkable clearings.
; NOTE: The OW $36 mine foreman is deliberately unlisted to use native subtype 0.
; ==============================================================================
GoronCast_OwAreaTable:
  ; --- OW $36/$37/$3E/$3F: Goron Desert & Amphitheater (5 cast NPCs) ---
  db $36, !Sub_Goron_MmKalyxo, $00, !GoronRole_DesertGuide  : dw $0CC0, $0CD0 ; (12,13) $36 NW Entry Trail Guide
  db $36, !Sub_Goron_Elder,    $00, !GoronRole_VillageElder : dw $0CD0, $0E70 ; (13,39) $3E Amphitheater Elder
  db $36, !Sub_Goron_Son,      $02, !GoronRole_YoungGoron   : dw $0CE0, $0F40 ; (14,52) $3E Mines Shed Yard Young Goron
  db $36, !Sub_Goron_Boulder,  $00, !GoronRole_BoulderNap   : dw $0EC0, $0D50 ; (44,21) $37 Curled Boulder Mesa
  db $36, !Sub_Goron_MmKalyxo, $01, !GoronRole_GaroRumor    : dw $0DA0, $0EC0 ; (26,44) $3E Garo-Rumor Scout

  ; --- SW $B0/$B1/$B8/$B9: Goron Village, Coast & Shrine of Power (7 cast NPCs) ---
  db $B0, !Sub_Goron_Elder,    $00, !GoronRole_VillageElder : dw $00B0, $0EC0 ; (11,44) $B8 Outpost Camp Elder
  db $B0, !Sub_Goron_MmKalyxo, $00, !GoronRole_PunchTrainer : dw $00E0, $0F10 ; (14,49) $B8 Outpost Sparring Trainer (Slot 1, frees Slot 3)
  db $B0, !Sub_Goron_Son,      $01, !GoronRole_YoungGoron   : dw $0060, $0F10 ; ( 6,49) $B8 SW Terrace Young Goron
  db $B0, !Sub_Goron_MmKalyxo, $00, !GoronRole_ScoutShrine  : dw $00A0, $0D40 ; (10,20) $B0 Shrine Trail Overlook Scout
  db $B0, !Sub_Goron_MmKalyxo, $02, !GoronRole_ScoutCliffs  : dw $02C0, $0D50 ; (44,21) $B1 Caldera Terrace Cliff Scout
  db $B0, !Sub_Goron_Boulder,  $00, !GoronRole_BoulderNap   : dw $0260, $0EF0 ; (38,47) $B9 Caldera Trail Curled Boulder
  db $B0, !Sub_Goron_Darmani,  $00, !GoronRole_DarmaniSpirit : dw $0300, $0CC0 ; (48,12) $B1 NE Twin-Pillar Altar Darmani Spirit

  ; --- SW $B2/$BA tall parent: Biggoron summit (1 voice point) ---
  ; Shelf under the mouth at parent-local (288,200); parent origin $0400,$0C00.
  db $B2, !Sub_Goron_MmKalyxo, $00, !GoronRole_Biggoron     : dw $0520, $0CC8 ; (18,12) $B2 Biggoron voice

  ; --- SW $BA court (lower page of $B2): Garrison contract plaque (1 read point) ---
  ; Left plaque of the upper court pair, art at parent-local (288,800) = tile (18,50).
  ; The $F2 read point stands on the walkable sand row just below it, (18,51):
  ; on the 4/4-solid plaque tile Link was held 32 px off and never touched it.
  ; Y $0F28 sits between rows 50 and 51 (same +8 pattern as Biggoron above).
  db $B2, !Sub_Goron_MmKalyxo, $00, !GoronRole_ContractPlaque : dw $0520, $0F28 ; (18,51) $BA contract plaque

  ; Terminator + 1 reserved expansion slot (total exactly 128 B = 112 B + 16 B)
  fillbyte $FF : fill 16
GoronCast_OwAreaTableEnd:
assert GoronCast_OwAreaTableEnd-GoronCast_OwAreaTable == !GoronCast_OwTableBytes

; Sprite_Main follows the OW submodule ($02:A47B, $02:A4B1). During mosaic
; scrolls the destination aux load therefore runs *before* our sprite tick.
; Let the 32-step filter start from black with the tinted cast target. $FE
; in PalInd marks that one-time setup until normal player control resumes.
GoronCast_SyncPalette:
{
  LDA.b $10 : CMP.b #$09 : BNE .stable
  LDA.b $1B : BNE .stable
  LDA.b $11
  CMP.b #$08 : BEQ .arrival
  CMP.b #$0D : BCC .stable
  CMP.b #$16 : BCC .defer
  BEQ .fade
  CMP.b #$24 : BCC .stable
  CMP.b #$29 : BCC .defer
  BEQ .fade
.stable
  JMP GoronCast_SyncStablePalette
.arrival
  LDA.l GoronCast_PalInd : CMP.b #$FE : BNE .stable
  RTS
.defer
  LDA.b #$FF : STA.l GoronCast_PalInd
  RTS
.fade
  LDA.b $B0 : CMP.b #$01 : BNE .done
  LDA.l GoronCast_PalInd : CMP.b #$FE : BEQ .done
  ; A late spawn must not restart a partially lightened row.
  LDA.l $7EC007 : CMP.b #$1F : BNE .defer
  LDA.b #$FE : STA.l GoronCast_PalInd
  PHX : PHY
  REP #$30
  LDY.w #$001C
.target
  JSR GoronCast_LoadTintedColor
  TYX : LDA.w #$0000 : STA.l PAL_SPR6A+2,X
  DEY #2 : BPL .target
  SEP #$30
  PLY : PLX
.done
  RTS
}

GoronCast_Bank64End:
print "GoronCast Bank $64 end PC: ", pc, " (", dec(GoronCast_Bank64End-GoronCast_Bank64Start), " bytes)"
assert pc() <= $649300, "GoronCast overlapped the kit streams at $649300 (gen_wall_profiles STREAM_BANK_RANGES)"

pullpc

; ==============================================================================
; Sprites/NPCs/wayward_villager.asm — Wayward Village <-> Loom Ranch Waves 1 & 2
; ==============================================================================
; Sprite_WaywardVillager ($30 — verified 0 OW / 0 UW unused vanilla slot)
; + $3C Ranch Girl V2 MC Malon upgrade + $07 Sub $01 Wise Staff Elder upgrade
; + WaywardTravel_Tick day/night schedule engine + corridor road-enemy thinning
; + 4 playable mechanical NPC quest loops + Granny warmth heal!
;
; All code, schedule/message tables, and both 2,048 B 4BPP packs live in
; Bank $34 ($34BC00-$34DFFF) — 0 bytes in Bank $2B, 0 bytes added to Bank $32
; code body (beyond existing 4-byte hooks in ranch_girl & punching_goron_gfx).
;
; Wave 1 Subtypes (Pack 0 — Data/graphics/npcs/wayward_wave1.4bpp, 2,048 B):
;   $00 (!Sub_Wayward_MilkCart)    : Horse & Lon Lon Milk Cart (48x32, 2f, L/R)
;   $01 (!Sub_Wayward_MalonMarket) : Traveling Malon (16x24, 4 poses; sells milk
;                                    via RanchGirl_SellMilk_Long & accepts parcel)
;
; Wave 2 Subtypes (Pack 1 — Data/graphics/npcs/wayward_wave2.4bpp, 2,048 B):
;   $02 (!Sub_Wayward_PackPeddler) : Pack Peddler (32x32, Goron/Shrine hint +
;                                    30r Bombs+Arrows trail supply pack)
;   $03 (!Sub_Wayward_Postman)     : Postman (16x24 2f jog; Ranch<->Village
;                                    parcel delivery to Malon -> +50r)
;   $04 (!Sub_Wayward_Carpenter)   : Master Carpenter (16x24 2f hammer; Magic
;                                    Hammer $7EF34B bridge inspection -> +50r)
;   $06 (!Sub_Wayward_Anju)        : Anju Cucco Keeper (16x24 stand/wave; bring
;                                    3 unique $0B Cuccos within 48px -> +50r)
;   $0B (!Sub_Wayward_SweetGranny) : Sweet Granny (16x24; once-per-visit +2 heart
;                                    warmth top-off if Link is damaged)
;   $0F (!Sub_Wayward_WiseElder)   : Wise Staff Elder (16x24 2f oak staff; also
;                                    upgrades $07 Sub $01 Village Elder in $119)
;
; Palette: Universal LW SP4 (ROM $1BD272, OAM attr $29 normal / $69 H-flip) —
;   ZERO CGRAM writes, automatic TimeState day/night tinting everywhere.
;
; VRAM: Dynamic multi-pack Slot 1 streamer (OBJ Page 1 $5400-$57FF, CHR $40-$7F,
;   8 VBlank stages <= 256 B/frame). Never overlaps Epona ($5000-$51FF / SP3),
;   Dog ($9E), Running Man ($C2), Bottle Vendor ($BD), Deku/Bean ($80-$AC),
;   Cuccos ($EA/$EC), Richard Lady ($C0-$E2), or NightPoe ($EC/$EE).
; ==============================================================================

!WAYWARD_NPC_NMI_UPLOAD = 1
!WAYWARD_NPC_DRAW_MALON = 1
; !WAYWARD_NPC_DRAW_ELDER = 1 ; Paused on $07 Sub $01 (literal MC Staff Elder lives in Wave 2 $6C/$6E/$7E)
!WAYWARD_TRAVEL_DEFINED = 1
!WAYWARD_QUEST_HOOKS    = 1

!WaywardPack_Wave1      = $00
!WaywardPack_Wave2      = $01
!WaywardPack_McCast     = $02
!WaywardPack_RanchMc    = $03
!WaywardPack_Church     = $04
!WaywardPack_MalonDriver = $05 ; Malon driving the milk cart (OW $11 road, GFX Bank $58 tail)
!Wayward_DekuMaskId     = $01 ; Deku Mask (!CurrentMask == $01 in Masks/all_masks.asm)
!Wayward_WolfMaskId     = $03 ; Wolf Mask (!CurrentMask == $03 in Masks/all_masks.asm)
!Wayward_BunnyMaskId    = $04 ; Bunny Hood (!CurrentMask == $04 in Masks/all_masks.asm)
!Wayward_HorseMaskId    = $09 ; Mounted Epona (!CurrentMask == $09 in Masks/horse_form.asm)

if not(defined("WAYWARD_TRADING_HOOKS"))
  !WAYWARD_TRADING_HOOKS = 0
endif

; Fallback equates for standalone compiled test harnesses
if not(defined("WAYWARD_WRAM_DEFINED"))
  WaywardQuest_AnjuCount  = $7F57AC
  WaywardQuest_AnjuMaskLo = $7F57AD
  WaywardQuest_AnjuMaskHi = $7F57AE
  WaywardQuest_GrannyFed  = $7F57AF
  WaywardQuest_VisitArea  = $7F57B0
  WaywardNpc_VramState    = $7F57EA
  WaywardNpc_LastArea     = $7F57EB
  WaywardNpc_LastInd      = $7F57EC
  WaywardTravel_LastArea  = $7F57ED
  WaywardTravel_LastInd   = $7F57EE
  WaywardTravel_LastHour  = $7F57EF
  WaywardTravel_LastFlags = $7F57F0
  WaywardNpc_VramPack     = $7F57F1
endif

; Allocated WRAM ($7F5F52..$7F5F61, Wave 3 sprite-perf-scrubs): 1-byte live $30 cache
WaywardTravel_AnyLive     = $7F5F52
assert WaywardTravel_AnyLive >= $7F5F52 && WaywardTravel_AnyLive <= $7F5F61, "WaywardTravel_AnyLive outside Wave 3 WRAM slice"

if not(defined("WaywardQuest_AnjuDone"))
  WaywardQuestFlags       = $7EF43B
  !WaywardQuest_AnjuDone   = $01
  !WaywardQuest_PostStart  = $02
  !WaywardQuest_PostDeliv  = $04
  !WaywardQuest_PostDone   = $08
  !WaywardQuest_CarpDone   = $10
  !WaywardQuest_PeddlerMet = $20
endif

if not(defined("Sub_Wayward_MilkCart"))
  !Sub_Wayward_MilkCart    = $00
endif
if not(defined("Sub_Wayward_MalonMarket"))
  !Sub_Wayward_MalonMarket = $01
endif
if not(defined("Sub_Wayward_PackPeddler"))
  !Sub_Wayward_PackPeddler = $02
endif
if not(defined("Sub_Wayward_Postman"))
  !Sub_Wayward_Postman     = $03
endif
if not(defined("Sub_Wayward_Carpenter"))
  !Sub_Wayward_Carpenter   = $04
endif
if not(defined("Sub_Wayward_Anju"))
  !Sub_Wayward_Anju        = $06
endif
if not(defined("Sub_Wayward_SweetGranny"))
  !Sub_Wayward_SweetGranny = $0B
endif
if not(defined("Sub_Wayward_WiseElder"))
  !Sub_Wayward_WiseElder   = $0F
endif
incsrc "Core/Generated/npc_roster_tables.asm"

; Message ID indices into WaywardQuest_MsgTable (existing harmless placeholder
; message IDs only — zero unauthorized story prose! Swap IDs in the table once
; scawful writes custom dialogue).
!WMsg_MilkOffer       = 0  ; $0187 Toto Ranch milk offer
!WMsg_PeddlerHint     = 1  ; $01B0 Goron/Shrine mountain trail hint placeholder
!WMsg_PeddlerOffer    = 2  ; $0187 30r Bombs+Arrows trail supply Buy/Decline
!WMsg_PeddlerThanks   = 3  ; $0188 Supply purchase thank you
!WMsg_PeddlerPoor     = 4  ; $0189 Not enough rupees
!WMsg_PeddlerDecline  = 5  ; $018B Come back again
!WMsg_PostStart       = 6  ; $00AD Postman parcel ask placeholder
!WMsg_PostRemind      = 7  ; $001B Postman in-transit reminder placeholder
!WMsg_PostReward      = 8  ; $0188 Postman +50r reward placeholder
!WMsg_PostDone        = 9  ; $0019 Postman complete greeting placeholder
!WMsg_CarpNeedHammer  = 10 ; $00AD Carpenter needs Magic Hammer placeholder
!WMsg_CarpReward      = 11 ; $0188 Carpenter +50r repair reward placeholder
!WMsg_CarpDone        = 12 ; $0019 Carpenter complete greeting placeholder
!WMsg_AnjuAsk         = 13 ; $00AD Anju Cucco Roundup ask placeholder
!WMsg_AnjuReward      = 14 ; $0188 Anju +50r roundup reward placeholder
!WMsg_AnjuDone        = 15 ; $0019 Anju complete greeting placeholder
!WMsg_GrannyHeal      = 16 ; $0188 Granny +2 heart warmth heal placeholder
!WMsg_GrannyChat      = 17 ; $0019 Granny warm greeting placeholder
!WMsg_ElderChat       = 18 ; $0019 Wise Staff Elder greeting placeholder

!SPRID              = Sprite_WaywardVillager
!NbrTiles           = 07  ; 8 OAM slots (6 x 16x16 Milk Cart; 4 Peddler; 3 villagers)
!Harmless           = 01
!HVelocity          = 00
!Health             = 00
!Damage             = 00
!DeathAnimation     = 01
!ImperviousAll      = 01
!SmallShadow        = 00
!Shadow             = 00
!Palette            = 04  ; Universal LW SP4
!Hitbox             = 03
!Persist            = 01  ; Stay resident on 64x64 OW maps ($00/$23)
!Statis             = 00
!CollisionLayer     = 00
!CanFall            = 00
!DeflectArrow       = 00
!WaterSprite        = 00
!Blockable          = 00
!Prize              = 00
!Sound              = 00
!Interaction        = 00
!Statue             = 00
!DeflectProjectiles = 00
!ImpervSwordHammer  = 01
!ImperviousArrow    = 01
!Boss               = 00

%Set_Sprite_Properties(Sprite_WaywardVillager_Prep, Sprite_WaywardVillager_Long)

pushpc

; Bump $3D ChickenLady/RanchGirl OAM slot budget $82 (3 slots) -> $84 (5 slots: 3 Malon + headroom).
; Magic Powder on Ranch Cucco ($0B) transforms it into SprType=$3D Subtype=$01!
assert read1($0DB080+$3D) == $82, "Vanilla Sprite $3D OAM count moved"
org $0DB080+$3D ; @hook module=Sprites name=RanchGirl_MalonOamSlots kind=data protected_size=1
  db $85

org $34BC00 ; @manifest-org-bank=$34
; Overworld/overworld.asm sets this define beside Overworld_Bank34CodeEnd;
; asar defined() does not see labels, so test the define, not the label.
if defined("OVERWORLD_BANK34_END_DEFINED")
  assert Overworld_Bank34CodeEnd <= $34BC00, "Overworld Bank $34 code overlapped Wayward Villager ($34BC00)"
endif

WaywardVillager_CodeStart:

; ------------------------------------------------------------------------------
; Quest message tables, helpers & Bank $6B handlers live in $6BC000+ slice.
; WaywardQuest_OnTalkMalon stays in Bank $34 for external $3C hook parity.
; ------------------------------------------------------------------------------

; Called when Link talks to Malon ($3C Ranch Girl or $30 Sub $01 Malon Market).
; Completes Postman's delivery leg if parcel was accepted and not yet delivered.
; Preserves A, X, Y, P, DBR.
WaywardQuest_OnTalkMalon:
{
  PHP : PHA
  SEP #$20
  LDA.l WaywardQuestFlags
  AND.b #!WaywardQuest_PostStart : BEQ .done
  LDA.l WaywardQuestFlags
  AND.b #!WaywardQuest_PostDeliv : BNE .done
    LDA.l WaywardQuestFlags
    ORA.b #!WaywardQuest_PostDeliv
    STA.l WaywardQuestFlags
    LDA.b #$1B : STA.w $012F ; SFX3.$1B delivery chime!
.done
  PLA : PLP
  RTL
}

; ------------------------------------------------------------------------------
; Shared Bank $34 area-key & multi-pack VRAM helpers.
; Out: A = area ($8A) outdoors or room low ($A0) indoors;
;      Y = $00 outdoors or ($80 | ($A1 & $01)) indoors. Preserves X.
; ------------------------------------------------------------------------------
WaywardNpc_GetAreaKey:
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

; Return required VRAM pack for SprSubtype in A from data-driven PackLut
; (0 = Wave 1, 1 = Wave 2, 2 = Wayward McCast Bank $6B, 3 = Ranch McCast Bank $6B).
; Context-aware: Talon uses Pack 3 on OW $00 / indoors (coexisting with Malon &
; Ranch Dairy Hand!) and Pack 2 on OW $23; indoor Malon uses Pack 3. Preserves X, Y.
WaywardNpc_PackForSubtype:
{
  CMP.b #!Sub_Wayward_Talon : BNE .chk_malon
    LDA.b $1B : BNE .use_ranch_p3
    LDA.b $8A : BEQ .use_ranch_p3
    LDA.b #!WaywardPack_McCast
    RTS
.chk_malon
  CMP.b #!Sub_Wayward_MalonMarket : BNE .lut
    LDA.b $1B : BNE .use_ranch_p3
    LDA.b #!WaywardPack_Wave1
    RTS
.use_ranch_p3
  LDA.b #!WaywardPack_RanchMc
  RTS
.lut
  PHX
  CMP.b #WaywardRoster_MaxSubtype : BCS .fallback
    TAX
    LDA.l WaywardRoster_PackLut, X
    PLX
    ORA.b #$00
    RTS
.fallback
  PLX
  LDA.b #!WaywardPack_Wave2
  RTS
}

; Arm Slot 1 Pack 0 (Wave 1) upload — Wave 1 compatible long entrypoint.
WaywardNpc_EnsureVram:
{
  PHP : PHB : PHK : PLB
  SEP #$30
  LDA.b #!WaywardPack_Wave1
  JSR WaywardNpc_EnsurePackLocal
  PLB : PLP
  RTL
}

; Arm Slot 1 Pack A (0=Wave 1, 1=Wave 2) upload — long entrypoint.
WaywardNpc_EnsurePack:
{
  PHP : PHB : PHK : PLB
  SEP #$30
  JSR WaywardNpc_EnsurePackLocal
  PLB : PLP
  RTL
}

; In: A = pack_id (0=Wave 1, 1=Wave 2). Preserves A, X, Y, P and ALL DP bytes.
WaywardNpc_EnsurePackLocal:
{
  PHP : SEP #$30 : PHA : PHY
  ; Stack: $01,S = Y, $02,S = pack_id (A), $03,S = caller P
  CMP.l WaywardNpc_VramPack : BNE .need
  LDA.l WaywardNpc_VramState : BEQ .need
if defined("NMI_ARBITER_DEFINED")
  LDA.l Slot1_ActiveOwner : CMP.b #!Slot1Owner_WaywardNpc : BNE .need
endif
  JSR WaywardNpc_GetAreaKey
  CMP.l WaywardNpc_LastArea : BNE .need
  TYA : CMP.l WaywardNpc_LastInd : BNE .need
  BRA .done

.need
  LDA $02, S
  STA.l WaywardNpc_VramPack
  JSR WaywardNpc_GetAreaKey
  STA.l WaywardNpc_LastArea
  TYA : STA.l WaywardNpc_LastInd
if defined("NMI_ARBITER_DEFINED")
  PHX                                   ; save 8-bit X (X=8 active since SEP #$30 above)
  REP #$30
  LDA.l WaywardNpc_LastInd : XBA : AND.w #$FF00
  PHA
  LDA.l WaywardNpc_LastArea : AND.w #$00FF
  ORA 1, S : TAX                        ; X = (ind << 8) | area
  PLA
  LDA.l WaywardNpc_VramPack : AND.w #$00FF : TAY ; Y = pack_id (0=Wave1, 1=Wave2)
  SEP #$20
  LDA.b #!Slot1Owner_WaywardNpc
  JSL Slot1_Acquire
  SEP #$30
  PLX
else
  LDA.b #$80 : STA.l WaywardNpc_VramState
endif

.done
  PLY : PLA : PLP
  RTS
}

; ------------------------------------------------------------------------------
; Bank $34 true 9-bit signed SNES OAM emitter (supports 16x16 and 8x8 tiles).
; In:  Y     = OAM buffer byte offset (0, 4, 8, ...); advanced +4 on exit
;      $08/9 = 16-bit signed screen X
;      $0A/B = 16-bit signed screen Y
;      $0C   = OAM high-table size bit ($02 = 16x16, $00 = 8x8)
;      $0D   = OAM property byte (VHOOPPPN)
;      $0E   = OAM tile CHR byte
; Preserves X.
; ------------------------------------------------------------------------------
WaywardNpc_EmitOam:
{
  LDA.b $09 : BEQ .x_pos
  CMP.b #$FF : BNE .hide_tile
  ; Negative X clip: >= -15 ($F1) for 16x16, >= -7 ($F9) for 8x8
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

; Long wrappers for Bank $6B drawers (preserve X; entry/exit M=8 or caller width).
WaywardNpc_EmitOam_Long:
{
  JSR WaywardNpc_EmitOam
  RTL
}

WaywardNpc_CalcScreenXY_Long:
{
  JSR WaywardNpc_CalcScreenXY
  RTL
}

; Compute screen base ($00/$01 = X, $02/$03 = Y) = SprWorld - Camera ($E2/$E8).
WaywardNpc_CalcScreenXY:
{
  LDA.w SprX, X : STA.b $00
  LDA.w SprXH, X : STA.b $01
  LDA.w SprY, X : STA.b $02
  LDA.w SprYH, X : STA.b $03
  REP #$20
  LDA.b $00 : SEC : SBC.b $E2 : STA.b $00
  LDA.b $02 : SEC : SBC.b $E8 : STA.b $02
  SEP #$20
  RTS
}

; ==============================================================================
; Direct Visual Upgrades ($3D Sub $01 Powdered-Cucco Malon & $07 Sub $01 Elder)
; ==============================================================================
WaywardNpc_EnsureAndDrawMalon:
{
  JML .fast_entry|$800000
.fast_entry
  PHB : PHK : PLB
  SEP #$30
  ; Pack coherence: if Pack 3 (ranch_mc_cast) is already active/streaming
  ; (e.g. OW $00 midday with Talon/RanchHand or Room $101), keep Pack 3 so
  ; $3D Sub $01 Powdered Malon never thrashes Slot 1 VRAM!
  LDA.l WaywardNpc_VramPack : CMP.b #!WaywardPack_RanchMc : BNE .want_p0
  LDA.l WaywardNpc_VramState : BEQ .want_p0
    LDA.b #!WaywardPack_RanchMc
    BRA .ensure
.want_p0
  LDA.b #!WaywardPack_Wave1
.ensure
  JSR WaywardNpc_EnsurePackLocal
  ; Compute directional facing toward nearby Link (never reads stale SprMiscA,X!):
  ; Out: A = OAM prop ($29 or $69), Y = pose index (0..3).
  JSL WaywardNpc_MalonFacingPose_Long
  JSR WaywardNpc_DrawMalonPoseLocal
  PLB
  RTL
}

WaywardNpc_EnsureAndDrawElder:
{
  JML .fast_entry|$800000
.fast_entry
  PHB : PHK : PLB
  SEP #$30
  LDA.b #!WaywardPack_Wave2
  JSR WaywardNpc_EnsurePackLocal
  ; $07 Sub $01 Village Elder toggles SprFrame 2<->3 via PlayAnimation(2,3,16)
  LDA.w SprFrame, X : AND.b #$01 : BEQ .e_f0
    LDA.b #$7E : STA.b $05
    LDA.b #$7F : STA.b $06
    BRA .e_draw
.e_f0
  LDA.b #$6E : STA.b $05
  LDA.b #$6F : STA.b $06
.e_draw
  LDA.b #$6C : STA.b $04 ; Elder Top 16x16
  LDA.b #$29 : STA.b $07 ; Front-facing Universal LW SP4
  JSR WaywardNpc_Draw16x24Live
  PLB
  RTL
}

; ------------------------------------------------------------------------------
; Shared 16x24 OAM drawer (1x 16x16 top at y-8 + 2x 8x8 bottom at y+8, H-flip safe).
; In: $04 = top 16x16 CHR, $05 = bot-left 8x8 CHR, $06 = bot-right 8x8 CHR,
;     $07 = OAM prop ($29 normal / $69 H-flip).
; ------------------------------------------------------------------------------
WaywardNpc_Draw16x24Core:
{
  ; Preserve $04..$07 across vanilla Sprite_PrepOamCoord ($06:E416) and
  ; Sprite_OAM_AllocateDeferToPlayer, which clobber scratch DP $00..$07!
  LDA.b $04 : PHA
  LDA.b $05 : PHA
  LDA.b $06 : PHA
  LDA.b $07 : PHA
  JSL Sprite_PrepOamCoord : BCC .on_screen
    PLA : PLA : PLA : PLA
    RTS
.on_screen
  JSL Sprite_OAM_AllocateDeferToPlayer
  JSR WaywardNpc_CalcScreenXY
  PLA : STA.b $07
  PLA : STA.b $06
  PLA : STA.b $05
  PLA : STA.b $04

  ; Interior bounding-box fast path: 0 <= SX <= 247 && 8 <= SY <= 213
  ; guarantees top (x,y-8), split bottoms (x+0/8,y+8), and shadow (x,y+10)
  ; lie strictly inside [0..255]x[0..223] (zero clipping, zero JSRs).
  REP #$20
  LDA.b $00 : CMP.w #$00F8 : BCS .to_slow
  LDA.b $02 : SEC : SBC.w #$0008 : CMP.w #$00CE : BCC .fast_interior
.to_slow
  SEP #$20
  JMP .slow_path

.fast_interior
  ; Use DBR = $00 so STA.w $0000, Y targets Low WRAM ($0800/$0A20) in 16-bit.
  PHB : PEA $0000 : PLB : PLB
  REP #$30
  LDA.b $06 : AND.w #$FF00 : STA.b $08 ; $08 = (prop << 8)
  LDA.b $02 : CLC : ADC.w #$0008 : XBA : ORA.b $00 : STA.b $0A ; (SY+8)<<8 | SX
  LDY.b $90

  ; Tile 0: 16x16 Head + Torso at (SX, SY - 8)
  LDA.b $02 : SEC : SBC.w #$0008 : XBA : ORA.b $00 : STA.w $0000, Y
  LDA.b $04 : AND.w #$00FF : ORA.b $08 : STA.w $0002, Y

  ; Tile 1 & Tile 2: 8x8 bottom split at (SX + 0/+8, SY + 8), H-flip swaps X
  LDA.b $08 : BIT.w #$4000 : BNE .fast_flip
    LDA.b $0A : STA.w $0004, Y
    CLC : ADC.w #$0008 : STA.w $0008, Y
    BRA .fast_bot_chr
.fast_flip
  LDA.b $0A : STA.w $0008, Y
  CLC : ADC.w #$0008 : STA.w $0004, Y
.fast_bot_chr
  LDA.b $05 : AND.w #$00FF : ORA.b $08 : STA.w $0006, Y
  LDA.b $06 : AND.w #$00FF : ORA.b $08 : STA.w $000A, Y

  ; Tile 3 & Tile 4: 2x 8x8 Ground Shadows ($6C/$6D, prop $28) at (SX + 0/+8, SY + 10)
  LDA.b $0A : CLC : ADC.w #$0200 : STA.w $000C, Y
  LDA.w #$286C : STA.w $000E, Y
  LDA.b $0A : CLC : ADC.w #$0208 : STA.w $0010, Y
  LDA.w #$286D : STA.w $0012, Y

  ; High OAM table: Tile 0 = $02, Tiles 1..4 = $00
  LDY.b $92
  LDA.w #$0002 : STA.w $0000, Y
  LDA.w #$0000 : STA.w $0002, Y
  SEP #$20
  STA.w $0004, Y

  PLB
  SEP #$30
  RTS

.slow_path
  LDY.b #$00

  ; Tile 0: 16x16 Head + Torso at (x, y - 8)
  REP #$20
  LDA.b $00 : STA.b $08
  LDA.b $02 : SEC : SBC.w #$0008 : STA.b $0A
  SEP #$20
  LDA.b #$02 : STA.b $0C
  LDA.b $07  : STA.b $0D
  LDA.b $04  : STA.b $0E
  JSR WaywardNpc_EmitOam

  ; Tile 1: 8x8 Bottom-Left (swaps X +0 / +8 on H-flip) at (x + dx1, y + 8)
  LDA.b $07 : AND.b #$40 : BEQ .bot1_norm
    REP #$20
    LDA.b $00 : CLC : ADC.w #$0008 : STA.b $08
    BRA .bot1_y
.bot1_norm
  REP #$20
  LDA.b $00 : STA.b $08
.bot1_y
  LDA.b $02 : CLC : ADC.w #$0008 : STA.b $0A
  SEP #$20
  STZ.b $0C
  LDA.b $07 : STA.b $0D
  LDA.b $05 : STA.b $0E
  JSR WaywardNpc_EmitOam

  ; Tile 2: 8x8 Bottom-Right (swaps X +8 / +0 on H-flip) at (x + dx2, y + 8)
  LDA.b $07 : AND.b #$40 : BNE .bot2_flip
    REP #$20
    LDA.b $00 : CLC : ADC.w #$0008 : STA.b $08
    BRA .bot2_y
.bot2_flip
  REP #$20
  LDA.b $00 : STA.b $08
.bot2_y
  LDA.b $02 : CLC : ADC.w #$0008 : STA.b $0A
  SEP #$20
  STZ.b $0C
  LDA.b $07 : STA.b $0D
  LDA.b $06 : STA.b $0E
  JSR WaywardNpc_EmitOam

  ; Tile 3 & Tile 4: 2x 8x8 Ground Shadows (CHR $6C/$6D, Page 0 SP4 prop $28) at (x + 0/+8, y + 10)
  REP #$20
  LDA.b $00 : STA.b $08
  LDA.b $02 : CLC : ADC.w #$000A : STA.b $0A
  SEP #$20
  STZ.b $0C
  LDA.b #$28 : STA.b $0D
  LDA.b #$6C : STA.b $0E
  JSR WaywardNpc_EmitOam
  REP #$20
  LDA.b $00 : CLC : ADC.w #$0008 : STA.b $08
  SEP #$20
  LDA.b #$6D : STA.b $0E
  JSR WaywardNpc_EmitOam
.skip
  RTS
}

; Gate on the pack just armed by EnsurePackLocal being uploaded, for callers
; outside Sprite_WaywardVillager_Long ($07 Sub $01 Elder). EnsurePackLocal
; always leaves VramPack == the requested pack, so only VramState is checked.
WaywardNpc_Draw16x24Live:
{
  LDA.l WaywardNpc_VramState : CMP.b #$01 : BNE .skip
    JMP WaywardNpc_Draw16x24Core
.skip
  RTS
}

; Bank $6B 16x24 drawers (MC Elder, Ranch Dairy Hand); pack checked by caller.
WaywardNpc_Draw16x24Core_Long:
{
  JSR WaywardNpc_Draw16x24Core
  RTL
}

; Draw Literal 1:1 Minish Cap Malon (Pack 0 Wave1 OR Pack 3 RanchMc; poses 0..3; prop in A).
WaywardNpc_DrawMalonLocal:
{
  SEP #$30
  PHA
  LDA.w $0DC0, X : AND.b #$03 : TAY
  PLA
WaywardNpc_DrawMalonPoseLocal:
  ; Shared with $3D Sub $01 (EnsureAndDrawMalon): both callers arm Pack 0 or 3
  ; first, so only the upload state is checked.
  SEP #$30
  STA.b $07
  LDA.l WaywardNpc_VramState : CMP.b #$01 : BNE .skip
  LDA.w .top_chr, Y   : STA.b $04
  LDA.w .bot_l_chr, Y : STA.b $05
  LDA.w .bot_r_chr, Y : STA.b $06
  JMP WaywardNpc_Draw16x24Core
.skip
  RTS

.top_chr   : db $48, $4A, $4C, $4E ; Stand, Cheer, Side1, Side2
.bot_l_chr : db $6C, $7C, $6E, $7E
.bot_r_chr : db $6D, $7D, $6F, $7F
}

; ------------------------------------------------------------------------------
; Draw V2 Horse & Lon Lon Milk Cart (Pack 0, 48x32 = 6 x 16x16 OAM, LW SP4).
; ------------------------------------------------------------------------------
WaywardNpc_DrawMilkCartLocal:
{
  ; Pack 0 is live: checked once in Sprite_WaywardVillager_Long.
  SEP #$30
  JSL Sprite_PrepOamCoord : BCC .on_screen
.skip
  RTS

.on_screen
  JSL Sprite_OAM_AllocateDeferToPlayer
  JSR WaywardNpc_CalcScreenXY

  ; Interior bounding-box fast path: 16 <= SX <= 233 && 16 <= SY <= 213
  ; guarantees all 6 cart tiles [-16..+16, -16..0] and 4x 8x8 shadows [-14..+22, +10]
  ; lie strictly inside [0..255]x[0..223] (zero clipping, zero X wrap).
  REP #$20
  LDA.b $00 : SEC : SBC.w #$0010 : CMP.w #$00DA : BCS .to_slow
  LDA.b $02 : SEC : SBC.w #$0010 : CMP.w #$00C6 : BCC .fast_interior
.to_slow
  JMP .slow_path
.fast_interior

  ; Pre-baked 16-bit DBR=$00 fast path: all 8 OAM slots emitted with direct
  ; STA.w $00xx, Y stores and zero ORA/LDY/indirect overhead.
  PHB : PEA $0000 : PLB : PLB
  LDA.b $02 : XBA : ORA.b $00 : STA.b $04 ; (SY<<8)|SX
  CLC : ADC.w #$F000 : STA.b $06          ; ((SY-16)<<8)|SX
  SEP #$20
  LDA.w SprFrame, X : AND.b #$01 : STA.b $0E
  LDA.w SprMiscA, X : AND.b #$01 : BEQ .fast_left
    JMP .fast_right
  .fast_left

  ; --- Facing Left (prop=$29, dx0=-16, dx2=+16) ---
  REP #$30
  LDY.b $90
  LDA.b $0E : AND.w #$0001 : BNE .fast_l1
    LDA.b $06 : SEC : SBC.w #$0010 : STA.w $0000, Y
    LDA.w #$2940 : STA.w $0002, Y
    LDA.b $04 : SEC : SBC.w #$0010 : STA.w $000C, Y
    LDA.w #$2960 : STA.w $000E, Y
    LDA.w #$2962 : STA.w $0012, Y
    LDA.w #$2964 : STA.w $0016, Y
    BRA .fast_lr_common
  .fast_l1
    LDA.b $06 : SEC : SBC.w #$0010 : STA.w $0000, Y
    LDA.w #$2946 : STA.w $0002, Y
    LDA.b $04 : SEC : SBC.w #$0010 : STA.w $000C, Y
    LDA.w #$2966 : STA.w $000E, Y
    LDA.w #$2968 : STA.w $0012, Y
    LDA.w #$296A : STA.w $0016, Y
  .fast_lr_common
    LDA.b $06 : STA.w $0004, Y
    LDA.w #$2942 : STA.w $0006, Y
    LDA.b $06 : CLC : ADC.w #$0010 : STA.w $0008, Y
    LDA.w #$2944 : STA.w $000A, Y
    LDA.b $04 : STA.w $0010, Y
    LDA.b $04 : CLC : ADC.w #$0010 : STA.w $0014, Y
    LDA.b $04 : CLC : ADC.w #$0A0E : STA.w $0018, Y ; Cart wheel shadow L (SX+14, SY+10)
    LDA.w #$286C : STA.w $001A, Y
    LDA.b $04 : CLC : ADC.w #$0A16 : STA.w $001C, Y ; Cart wheel shadow R (SX+22, SY+10)
    LDA.w #$286D : STA.w $001E, Y
    LDA.b $04 : CLC : ADC.w #$0A03 : STA.w $0020, Y ; Horse shadow L (SX+3, SY+10)
    LDA.w #$286C : STA.w $0022, Y
    LDA.b $04 : CLC : ADC.w #$0A0B : STA.w $0024, Y ; Horse shadow R (SX+11, SY+10)
    LDA.w #$286D : STA.w $0026, Y
    JMP .fast_high_oam

  .fast_right
  ; --- Facing Right (prop=$69, dx0=+16, dx2=-16) ---
  REP #$30
  LDY.b $90
  LDA.b $0E : AND.w #$0001 : BNE .fast_r1
    LDA.b $06 : CLC : ADC.w #$0010 : STA.w $0000, Y
    LDA.w #$6940 : STA.w $0002, Y
    LDA.b $04 : CLC : ADC.w #$0010 : STA.w $000C, Y
    LDA.w #$6960 : STA.w $000E, Y
    LDA.w #$6962 : STA.w $0012, Y
    LDA.w #$6964 : STA.w $0016, Y
    BRA .fast_rr_common
  .fast_r1
    LDA.b $06 : CLC : ADC.w #$0010 : STA.w $0000, Y
    LDA.w #$6946 : STA.w $0002, Y
    LDA.b $04 : CLC : ADC.w #$0010 : STA.w $000C, Y
    LDA.w #$6966 : STA.w $000E, Y
    LDA.w #$6968 : STA.w $0012, Y
    LDA.w #$696A : STA.w $0016, Y
  .fast_rr_common
    LDA.b $06 : STA.w $0004, Y
    LDA.w #$6942 : STA.w $0006, Y
    LDA.b $06 : SEC : SBC.w #$0010 : STA.w $0008, Y
    LDA.w #$6944 : STA.w $000A, Y
    LDA.b $04 : STA.w $0010, Y
    LDA.b $04 : SEC : SBC.w #$0010 : STA.w $0014, Y
    LDA.b $04 : CLC : ADC.w #$09F2 : STA.w $0018, Y ; Cart wheel shadow L (SX-14, SY+10)
    LDA.w #$286C : STA.w $001A, Y
    LDA.b $04 : CLC : ADC.w #$09FA : STA.w $001C, Y ; Cart wheel shadow R (SX-6, SY+10)
    LDA.w #$286D : STA.w $001E, Y
    LDA.b $04 : CLC : ADC.w #$09FD : STA.w $0020, Y ; Horse shadow L (SX-3, SY+10)
    LDA.w #$286C : STA.w $0022, Y
    LDA.b $04 : CLC : ADC.w #$0A05 : STA.w $0024, Y ; Horse shadow R (SX+5, SY+10)
    LDA.w #$286D : STA.w $0026, Y

  .fast_high_oam
  LDY.b $92
  LDA.w #$0202
  STA.w $0000, Y
  STA.w $0002, Y
  STA.w $0004, Y
  LDA.w #$0000
  STA.w $0006, Y
  STA.w $0008, Y
  PLB
  SEP #$30
  RTS

.slow_path
  SEP #$20
  LDA.w SprFrame, X : AND.b #$01 : BEQ .f0
    LDA.b #$06 : BRA .chr_ok
.f0
  LDA.b #$00
.chr_ok
  STA.b $06

  LDA.b #$29 : STA.b $07
  STZ.b $05
  LDA.w SprMiscA, X : AND.b #$01 : BEQ .dir_ok
    LDA.b #$69 : STA.b $07
    LDA.b #20 : STA.b $05             ; Right H-flip row of .dx_tbl
.dir_ok

  ; 6 x 16x16 body tiles, then 4 x 8x8 ground shadows (CHR $6C/$6D, page 0 SP4
  ; prop $28): wheel L/R then horse L/R, the same order as the fast path.
  LDY.b #$00
  PHX
  LDX.b #$00
.tile_loop
  PHX
  TXA : ASL A : STA.b $04
  CLC : ADC.b $05 : TAX
  REP #$20
  LDA.b $00 : CLC : ADC.w .dx_tbl, X : STA.b $08
  LDX.b $04
  LDA.b $02 : CLC : ADC.w .dy_tbl, X : STA.b $0A
  SEP #$20
  PLX : PHX
  CPX.b #$06 : BCC .body
    TXA : AND.b #$01 : ORA.b #$6C : STA.b $0E
    LDA.b #$28 : STA.b $0D
    STZ.b $0C
    BRA .emit
.body
    TXA : ADC.b $06 : TAX             ; C=0 from CPX
    LDA.w .chr_tbl, X : STA.b $0E
    LDA.b $07 : STA.b $0D
    LDA.b #$02 : STA.b $0C
.emit
  PLX
  JSR WaywardNpc_EmitOam
  INX : CPX.b #$0A : BNE .tile_loop
  PLX
  RTS

.dx_tbl
  dw -16, 0, 16, -16, 0, 16, 14, 22, 3, 11  ; Left: body, wheel shadows, horse shadows
  dw 16, 0, -16, 16, 0, -16, -14, -6, -3, 5 ; Right H-flip
.dy_tbl
  dw -16, -16, -16, 0, 0, 0, 10, 10, 10, 10
.chr_tbl
  db $40, $42, $44, $60, $62, $64 ; F0 Idle
  db $46, $42, $44, $66, $68, $6A ; F1 Nod/Hoof/Wheel
}

; ------------------------------------------------------------------------------
; Draw Pack Peddler (Pack 1, 32x32 = 4 x 16x16 OAM, $40/$42/$60/$62, H-flip L/R).
; Gentle 1px backpack-heft bob on SprFrame bit 0.
; ------------------------------------------------------------------------------
WaywardNpc_DrawPeddlerLocal:
{
  ; Pack 1 is live: checked once in Sprite_WaywardVillager_Long.
  SEP #$30
  JSL Sprite_PrepOamCoord : BCC .on_screen
  RTS

.on_screen
  JSL Sprite_OAM_AllocateDeferToPlayer
  JSR WaywardNpc_CalcScreenXY

  ; Gentle 1px bob up on Frame 1
  LDA.w SprFrame, X : AND.b #$01 : BEQ .no_bob
    REP #$20
    DEC.b $02
    SEP #$20
.no_bob

  ; Interior bounding-box fast path: 8 <= SX <= 239 && 16 <= SY <= 213
  ; (after bob) guarantees all 4 body tiles [-8..+8, -16..0] and 2 shadows
  ; [-6..+6, +10] lie strictly inside [0..255]x[0..223].
  REP #$20
  LDA.b $00 : SEC : SBC.w #$0008 : CMP.w #$00E0 : BCS .ped_slow
  LDA.b $02 : SEC : SBC.w #$0010 : CMP.w #$00C6 : BCS .ped_slow
    JMP .ped_fast
.ped_slow
  SEP #$20

  LDA.b #$29 : STA.b $0D
  STZ.b $05
  LDA.w SprMiscA, X : AND.b #$01 : BEQ .dir_ok
    LDA.b #$69 : STA.b $0D
    LDA.b #$08 : STA.b $05
.dir_ok
  LDA.b #$02 : STA.b $0C ; 16x16

  LDY.b #$00
  PHX
  LDX.b #$00
.loop
  PHX
  TXA : ASL A : STA.b $04
  CLC : ADC.b $05 : TAX
  REP #$20
  LDA.b $00 : CLC : ADC.w .dx_tbl, X : STA.b $08
  SEP #$20
  LDX.b $04
  REP #$20
  LDA.b $02 : CLC : ADC.w .dy_tbl, X : STA.b $0A
  SEP #$20
  PLX
  LDA.w .chr_tbl, X : STA.b $0E
  JSR WaywardNpc_EmitOam
  INX : CPX.b #$04 : BNE .loop
  PLX

  ; Emit 2x 16x16 Ground Shadows (CHR $6C, Page 0 SP4 prop $28) across 32px boots & pack
  LDA.b #$02 : STA.b $0C
  LDA.b #$28 : STA.b $0D
  LDA.b #$6C : STA.b $0E
  REP #$20
  LDA.b $02 : CLC : ADC.w #$000A : STA.b $0A
  LDA.b $00 : SEC : SBC.w #$0006 : STA.b $08
  SEP #$20
  JSR WaywardNpc_EmitOam
  REP #$20
  LDA.b $00 : CLC : ADC.w #$0006 : STA.b $08
  SEP #$20
  JSR WaywardNpc_EmitOam
  RTS

.ped_fast
  PHB : PEA $0000 : PLB : PLB
  ; Pack base (SY<<8)|SX into $04 and top ((SY-16)<<8)|SX into $06.
  LDA.b $02 : XBA : ORA.b $00 : STA.b $04
  CLC : ADC.w #$F000 : STA.b $06
  SEP #$20
  LDA.w SprMiscA, X : AND.b #$01 : BNE .ped_fast_right
    REP #$30
    LDY.b $90
    LDA.b $06 : SEC : SBC.w #$0008 : STA.w $0000, Y
    LDA.w #$2940 : STA.w $0002, Y
    LDA.b $06 : CLC : ADC.w #$0008 : STA.w $0004, Y
    LDA.w #$2942 : STA.w $0006, Y
    LDA.b $04 : SEC : SBC.w #$0008 : STA.w $0008, Y
    LDA.w #$2960 : STA.w $000A, Y
    LDA.b $04 : CLC : ADC.w #$0008 : STA.w $000C, Y
    LDA.w #$2962 : STA.w $000E, Y
    BRA .ped_fast_sh
  .ped_fast_right
  REP #$30
  LDY.b $90
  LDA.b $06 : CLC : ADC.w #$0008 : STA.w $0000, Y
  LDA.w #$6940 : STA.w $0002, Y
  LDA.b $06 : SEC : SBC.w #$0008 : STA.w $0004, Y
  LDA.w #$6942 : STA.w $0006, Y
  LDA.b $04 : CLC : ADC.w #$0008 : STA.w $0008, Y
  LDA.w #$6960 : STA.w $000A, Y
  LDA.b $04 : SEC : SBC.w #$0008 : STA.w $000C, Y
  LDA.w #$6962 : STA.w $000E, Y
  .ped_fast_sh
  LDA.b $04 : CLC : ADC.w #$09FA : STA.w $0010, Y ; (SY+10)<<8 | (SX-6)
  LDA.w #$286C : STA.w $0012, Y
  LDA.b $04 : CLC : ADC.w #$0A06 : STA.w $0014, Y ; (SY+10)<<8 | (SX+6)
  LDA.w #$286C : STA.w $0016, Y
  LDY.b $92
  LDA.w #$0202
  STA.w $0000, Y
  STA.w $0002, Y
  STA.w $0004, Y
  PLB
  SEP #$30
  RTS

.dx_tbl
  dw -8, 8, -8, 8  ; Facing Left ($29)
  dw 8, -8, 8, -8  ; Facing Right H-flip ($69)
.dy_tbl
  dw -16, -16, 0, 0
.chr_tbl
  db $40, $42, $60, $62
}

; Draw any Wave 2 16x24 subtype ($03 Postman, $04 Carpenter, $06 Anju, $0B Granny, $0F Elder).
WaywardNpc_DrawWave2Villager:
{
  SEP #$30
  ; Compute OAM prop ($29 normal / $69 H-flip) from SprMiscA bit 0
  LDA.b #$29 : STA.b $07
  LDA.w SprMiscA, X : AND.b #$01 : BEQ .prop_ok
    LDA.b #$69 : STA.b $07
.prop_ok

  ; Compute 0/1 anim frame in $06
  LDA.w SprFrame, X : AND.b #$01 : STA.b $06

  LDA.w SprSubtype, X
  CMP.b #!Sub_Wayward_Postman   : BEQ .postman
  CMP.b #!Sub_Wayward_Carpenter : BEQ .carpenter
  CMP.b #!Sub_Wayward_Anju      : BEQ .anju
  CMP.b #!Sub_Wayward_SweetGranny : BEQ .granny

  ; Default / !Sub_Wayward_WiseElder ($0F)
  LDA.b #$6C : STA.b $04
  LDA.b $06 : BNE .eld1
    LDA.b #$6E : STA.b $05 : LDA.b #$6F : STA.b $06 : BRA .go_p1
.eld1
  LDA.b #$7E : STA.b $05 : LDA.b #$7F : STA.b $06 : BRA .go_p1

.postman
  LDA.b $06 : BNE .post1
    LDA.b #$44 : STA.b $04 : LDA.b #$64 : STA.b $05 : LDA.b #$65 : STA.b $06 : BRA .go_p1
.post1
  LDA.b #$46 : STA.b $04 : LDA.b #$74 : STA.b $05 : LDA.b #$75 : STA.b $06 : BRA .go_p1

.carpenter
  LDA.b $06 : BNE .carp1
    LDA.b #$48 : STA.b $04 : LDA.b #$66 : STA.b $05 : LDA.b #$67 : STA.b $06 : BRA .go_p1
.carp1
  LDA.b #$4A : STA.b $04 : LDA.b #$76 : STA.b $05 : LDA.b #$77 : STA.b $06 : BRA .go_p1

.anju
  LDA.b #$68 : STA.b $05 : LDA.b #$69 : STA.b $06
  LDA.w $0DC0, X : AND.b #$01 : BNE .anju1
    LDA.b #$4C : STA.b $04 : BRA .go_p2
.anju1
  LDA.b #$4E : STA.b $04 : BRA .go_p2

.granny
  LDA.b #$6A : STA.b $04 : LDA.b #$78 : STA.b $05 : LDA.b #$79 : STA.b $06

.go_p2
.go_p1
  ; Pack 1 (Postman/Carpenter/Elder) or 2 (Anju/Granny) is live: checked by caller.
  JMP WaywardNpc_Draw16x24Core
}

; ==============================================================================
; Sprite_WaywardVillager ($30) Prep & Main Entrypoints
; ==============================================================================
; Set efficient per-subtype OAM slot count in $0E40,Y (preserving top 3 flags $E0)
; from data-driven WaywardRoster_OamCountLut (MilkCart=10, Talon/Peddler=8,
; 16x24 villagers=5). In: A = SprSubtype, Y = sprite slot index. Preserves X, Y.
WaywardNpc_SetSubtypeOamY:
{
  PHX
  CMP.b #WaywardRoster_MaxSubtype : BCS .default_oam
    TAX
    LDA.l WaywardRoster_OamCountLut, X
    BRA .apply
.default_oam
  LDA.b #$05
.apply
  PLX
  STA.b $00
  LDA.w $0E40, Y : AND.b #$E0 : ORA.b $00 : STA.w $0E40, Y
  RTS
}

Sprite_WaywardVillager_Prep:
{
  PHB : PHK : PLB
  SEP #$30
  STZ.w SprAction, X
  STZ.w SprFrame, X
  STZ.w $0DC0, X
  STZ.w SprMiscD, X
  STZ.w SprTimerA, X
  LDA.b $1B : BEQ .prep_keep
    JSL RanchIndoor_FilterPrep_Long
    BCS .prep_despawn
.prep_keep
  TXY
  LDA.w SprSubtype, X
  JSR WaywardNpc_SetSubtypeOamY
  LDA.w SprSubtype, X
  JSR WaywardNpc_PackForSubtype
  JSR WaywardNpc_EnsurePackLocal
.prep_despawn
  PLB
  RTL
}

Sprite_WaywardVillager_Long:
{
  ; Execute Bank $34 Wayward NPC dispatch/drawers via FastROM mirror ($B4: 6 mc vs 8 mc).
  JML .fast_entry|$800000
.fast_entry
  PHB : PHK : PLB
  SEP #$30
  LDA.w SprSubtype, X
  JSR WaywardNpc_PackForSubtype
  JSR WaywardNpc_EnsurePackLocal

  ; EnsurePackLocal leaves VramPack == this subtype's pack, so the $30 drawers
  ; below only need the one "pack uploaded" check, made here once.
  LDA.l WaywardNpc_VramState : CMP.b #$01 : BNE .draw_done

  ; Draw dispatch by SprSubtype, X
  LDA.w SprSubtype, X
  CMP.b #!Sub_Wayward_MilkCart     : BEQ .draw_cart
  CMP.b #!Sub_Wayward_MalonMarket  : BEQ .draw_malon
  CMP.b #!Sub_Wayward_PackPeddler  : BEQ .draw_peddler
  CMP.b #!Sub_Wayward_Talon        : BEQ .draw_talon
  CMP.b #!Sub_Wayward_McElder      : BEQ .draw_mc_elder
  CMP.b #!Sub_Wayward_RanchHand    : BEQ .draw_ranch_hand
  CMP.b #!Sub_Wayward_MalonDriver  : BEQ .draw_driver
    JSR WaywardNpc_DrawWave2Villager
    BRA .draw_done

.draw_cart
  JSR WaywardNpc_DrawMilkCartLocal
  BRA .draw_done

.draw_driver
  JSL WaywardNpc_DrawMalonDriverLocal_Long
  BRA .draw_done

.draw_malon
  LDA.w SprMiscA, X : AND.b #$01 : BNE .m_flip
    LDA.b #$29 : BRA .m_ok
.m_flip
  LDA.b #$69
.m_ok
  JSR WaywardNpc_DrawMalonLocal
  BRA .draw_done

.draw_peddler
  JSR WaywardNpc_DrawPeddlerLocal
  BRA .draw_done

.draw_talon
  JSL WaywardNpc_DrawTalonLocal_Long
  BRA .draw_done

.draw_mc_elder
  JSL WaywardNpc_DrawMcElderLocal_Long
  BRA .draw_done

.draw_ranch_hand
  JSL WaywardNpc_DrawRanchHandLocal_Long

.draw_done
  JSL Sprite_CheckActive : BCC .inactive
    JSL Sprite_WaywardVillager_Main_Long
.inactive
  PLB
  RTL
}

; Cold subtype AI/quest handlers live in Bank $6B ($6BC000+); Bank $34 keeps
; hot OAM drawers, Slot 1 NMI streamer, and WaywardTravel_Tick.



; ==============================================================================
; WaywardTravel_Tick — Day/Night Traveling Schedule Engine + Road Enemy Thinning
; Called from HUD_ClockDisplay (Overworld/time_system.asm) with M=8, X=8.
; Preserves caller P, DBR, X, Y. Fast-path exits immediately when unchanged.
; Enforces single-pack VRAM coherence so clock ticks never overwrite active tiles!
; ==============================================================================
WaywardTravel_Tick:
{
  PHP
  SEP #$20
  PHA

  ; Suppress OW spawning/thinning during non-gameplay, transitions, DW/Special OW,
  ; Part 0 Intro (GameState < 2), Part 0 storm, active follower, input lock, or HorseGame.
  ; Active indoors ($10 == $07, $11 == $00, $1B != $00): preserve in-flight Slot-1 NMI
  ; uploads (needed by $3D Sub $01 Powdered Malon in Room $108 & Room $101 Ranch cast!)
  ; and run deduplicated RanchIndoor_Tick_Long.
  LDA.b $10
  CMP.b #$0E : BNE +
    PLA : PLP : RTL
  +
  CMP.b #$07 : BEQ .indoor_active_check
  CMP.b #$09 : BNE .mark_indoors_light
  LDA.b $11 : BNE .mark_indoors_light
  LDA.b $1B : BNE .mark_indoors_light
  LDA.b $8A : CMP.b #$40 : BCS .mark_indoors_light
  LDA.l $7E0FFF : BNE .mark_indoors_light
  LDA.w $02E4 : BNE .mark_indoors_light
  LDA.l GameState : CMP.b #$02 : BCC .mark_indoors_light
  LDA.l $7EF3C6 : AND.b #$80 : BNE .mark_indoors_light
  LDA.l $7EF3CC : BNE .mark_indoors_light
  LDA.l $7F5410 : BNE .mark_indoors_light ; HorseGame_State (Masks/horse_minigame.asm)
  BRA .lw_active

.indoor_active_check
  LDA.b $11 : BNE .mark_indoors_light
  LDA.b $1B : BEQ .mark_indoors_light
  LDA.w $02E4 : BNE .mark_indoors_light
  LDA.l GameState : CMP.b #$02 : BCC .mark_indoors_light
  LDA.l $7EF3C6 : AND.b #$80 : BNE .mark_indoors_light
  LDA.l WaywardTravel_AnyLive : BEQ +
    LDA.b #$00 : STA.l WaywardTravel_AnyLive
  +
  LDA.l WaywardTravel_LastInd : CMP.b #$01 : BEQ +
    LDA.b #$01 : STA.l WaywardTravel_LastInd
  +
  JSL RanchIndoor_Tick_Long
  BRA .exit_light

.mark_indoors_light
  LDA.l WaywardNpc_VramState : BPL +
    LDA.b #$00 : STA.l WaywardNpc_VramState
  +
  LDA.l WaywardTravel_AnyLive : BEQ +
    LDA.b #$00 : STA.l WaywardTravel_AnyLive
  +
  LDA.l WaywardTravel_LastInd : CMP.b #$01 : BEQ .exit_light
    LDA.b #$01 : STA.l WaywardTravel_LastInd
.exit_light
  PLA
  PLP
  RTL

.lw_active
  PHB : PHX : PHY
  PHP
  SEP #$10
  PHK : PLB

  ; Early-out non-Wayward areas (<5% of LW maps use Wayward schedules/thinning).
  ; Marks LastInd=$01 so returning to any scheduled area always resyncs.
  LDX.b $8A
  LDA.w WaywardTravel_AreaLut, X : BEQ .mark_indoors

  ; Fast-path cache check: (LastInd==$80, Area, Hour, RanchGirlCured).
  ; Sentinel $80 guarantees cold zero WRAM ($00) ALWAYS resyncs even on Area $00 at 00:00!
  LDA.l SideQuestProg2 : AND.b #!SideQuest2_RanchGirl : STA.b $0E
  LDA.l TimeState.Hours : STA.b $0F

  LDA.l WaywardTravel_LastInd : CMP.b #$80 : BNE .resync
  LDA.b $8A : CMP.l WaywardTravel_LastArea : BNE .resync
  LDA.b $0F : CMP.l WaywardTravel_LastHour : BNE .resync
  LDA.b $0E : CMP.l WaywardTravel_LastFlags : BNE .resync
    ; Steady state: every 16 frames rescan the schedule. The sprite engine culls a
    ; villager more than $40 px off-camera in X, and the hour tick alone would never
    ; bring it back; the rescan spawns missing villagers whose spot is on camera
    ; (and those that waited for Link to step off their spot), then thins as before.
    LDA.b $1A : AND.b #$0F : BEQ .rescan
.exit_early
    PLP
    PLY : PLX : PLB
    PLA
    PLP
    RTL

.mark_indoors
  PLP
  PLY : PLX : PLB
  JMP .mark_indoors_light

.resync
  LDA.b $8A : STA.l WaywardTravel_LastArea
  LDA.b #$80 : STA.l WaywardTravel_LastInd
  LDA.b $0F : STA.l WaywardTravel_LastHour
  LDA.b $0E : STA.l WaywardTravel_LastFlags
  STZ.b $0D                    ; resync: spawn every scheduled villager, as before
  BRA .scan_start
.rescan
  LDA.b #$01 : STA.b $0D       ; rescan: only missing villagers whose spot is on camera
.scan_start

  ; Scan WaywardTravel_ScheduleTable (10-byte records, $FF terminator).
  ; DP usage (safe across Sprite_SpawnDynamically which clobbers $00-$08):
  ;   $09 = current table byte offset
  ;   $0E = RanchGirlCured flag ($00 or $01)
  ;   $0F = TimeState.Hours (0..23)
  STZ.b $09

.scan_loop
  LDX.b $09
  LDA.w WaywardTravel_ScheduleTable+0, X : CMP.b #$FF : BNE +
    JMP .scan_done
  +

  ; Match Area ($8A)
  LDA.w WaywardTravel_ScheduleTable+1, X : CMP.b $8A : BNE .skip_entry

  ; Match progression flag gate: $00=always, $01=requires cured, $81=requires NOT cured
  LDA.w WaywardTravel_ScheduleTable+4, X : BEQ .flag_ok
  BMI .need_uncured
    LDA.b $0E : BEQ .skip_entry
    BRA .flag_ok
.need_uncured
  LDA.b $0E : BNE .skip_entry
.flag_ok

  ; Match hour window [start_hr .. end_hr] (supports midnight wrap start > end)
  LDA.w WaywardTravel_ScheduleTable+2, X : STA.b $00
  LDA.w WaywardTravel_ScheduleTable+3, X : STA.b $01
  LDA.b $00 : CMP.b $01 : BEQ .hr_normal : BCC .hr_normal
    ; Wrap-around window (e.g. 20..5): match if hr >= start || hr <= end
    LDA.b $0F : CMP.b $00 : BCS .hr_ok
    CMP.b $01 : BEQ .hr_ok : BCC .hr_ok
.skip_entry
    JMP .next_entry
.hr_normal
  LDA.b $0F : CMP.b $00 : BCC .skip_entry
  CMP.b $01 : BEQ .hr_ok : BCS .skip_entry
.hr_ok

  ; Pack Coherence Guard: if another pack's $30 sprite is already live on screen,
  ; never spawn a conflicting pack mid-visit (prevents Slot 1 VRAM clash!).
  LDA.w WaywardTravel_ScheduleTable+0, X
  JSR WaywardNpc_PackForSubtype : STA.b $01 ; desired pack (0 or 1)
  JSR WaywardTravel_GetLivePack : BMI .pack_ok ; $FF = none live
  CMP.b $01 : BNE .skip_entry
.pack_ok

  ; Deduplicate: skip spawn if Sprite_WaywardVillager ($30) with this subtype is live
  LDA.w WaywardTravel_ScheduleTable+0, X : STA.b $00
  JSR WaywardTravel_HasSubtype : BCS .skip_spawn

  ; Rescan: spawn only where the sprite engine keeps it. Sprite_PrepOAMCoord
  ; ($06E41E) culls SprX - $E2 outside [-$40, $130) (Y never: !Persist); spawning
  ; inside [-$30, $120) brings a villager in as its spot scrolls on camera and is
  ; never culled on the spot.
  LDA.b $0D : BEQ .on_camera
  LDA.w WaywardTravel_ScheduleTable+7, X : XBA : LDA.w WaywardTravel_ScheduleTable+6, X
  REP #$20
  SEC : SBC.b $E2 : CLC : ADC.w #$0030 : CMP.w #$0150 : BCS .skip_spawn16
  SEP #$20
.on_camera

  ; Never spawn on Link: while he would stand in the new villager's body
  ; (|dx| < 12 + body half-width, LinkY - SprY in [-24, 7]) it waits; the
  ; rescan retries. Standing beside a spawn point (Malon's stand) still spawns.
  PHX
  LDA.w WaywardTravel_ScheduleTable+0, X : TAX
  LDA.l WaywardRoster_BodyHalfLut, X
  PLX
  CLC : ADC.b #12 : STA.b $02 : STZ.b $03
  LDA.w WaywardTravel_ScheduleTable+7, X : XBA : LDA.w WaywardTravel_ScheduleTable+6, X
  REP #$20
  SEC : SBC.b $22
  BPL + : EOR.w #$FFFF : INC A : +
  CMP.b $02 : BCS .clear_of_link
  SEP #$20
  LDA.w WaywardTravel_ScheduleTable+9, X : XBA : LDA.w WaywardTravel_ScheduleTable+8, X
  REP #$20
  SEC : SBC.b $20 : CLC : ADC.w #7    ; LinkY - SprY in [-24, 7] (barrier rows + cart top)
  CMP.w #32 : BCS .clear_of_link
.skip_spawn16
  SEP #$20
.skip_spawn
  JMP .next_entry
.clear_of_link
  SEP #$20

  ; Spawn traveler dynamically (note: Sprite_SpawnDynamically clobbers $00-$08!)
  LDA.b #Sprite_WaywardVillager
  JSL Sprite_SpawnDynamically : BMI .next_entry

  ; Populate spawned slot Y from table entry X ($09)
  LDX.b $09
  LDA.w WaywardTravel_ScheduleTable+0, X : STA.w SprSubtype, Y
  JSR WaywardNpc_SetSubtypeOamY
  LDA.w WaywardTravel_ScheduleTable+5, X : STA.w SprMiscA, Y ; facing (0=L, 1=R)
  LDA.w WaywardTravel_ScheduleTable+6, X : STA.w SprX, Y
  LDA.w WaywardTravel_ScheduleTable+7, X : STA.w SprXH, Y
  LDA.w WaywardTravel_ScheduleTable+8, X : STA.w SprY, Y
  LDA.w WaywardTravel_ScheduleTable+9, X : STA.w SprYH, Y
  LDA.b #$00
  STA.w SprFloor, Y
  STA.w SprFrame, Y
  STA.w $0DC0, Y
  STA.w SprMiscD, Y
  STA.w SprTimerA, Y
  LDA.w WaywardTravel_ScheduleTable+0, X
  JSR WaywardNpc_PackForSubtype
  JSR WaywardNpc_EnsurePackLocal

.next_entry
  LDA.b $09 : CLC : ADC.b #10 : STA.b $09
  JMP .scan_loop

.scan_done
  JSR WaywardTravel_ThinRoadEnemies

.exit
  PLP
  PLY : PLX : PLB
  PLA
  PLP
  RTL
}

; Out: A = active pack (0 or 1) of any live $30 sprite, or $FF if none live. Preserves X.
WaywardTravel_GetLivePack:
{
  LDY.b #$0F
.loop
  LDA.w SprState, Y : BEQ .skip
  LDA.w SprType, Y : CMP.b #Sprite_WaywardVillager : BNE .skip
    LDA.w SprSubtype, Y
    JMP WaywardNpc_PackForSubtype
.skip
  DEY : BPL .loop
  LDA.b #$FF
  RTS
}

; In: $00 = target SprSubtype. Out: Carry set if live $30 sprite with subtype exists.
WaywardTravel_HasSubtype:
{
  LDY.b #$0F
.loop
  LDA.w SprState, Y : BEQ .skip
  LDA.w SprType, Y : CMP.b #Sprite_WaywardVillager : BNE .skip
  LDA.w SprSubtype, Y : CMP.b $00 : BNE .skip
    SEC
    RTS
.skip
  DEY : BPL .loop
  CLC
  RTS
}

; ------------------------------------------------------------------------------
; Thin Slot-1 soldiers, harmful enemies & non-quest ambient filler near EVERY
; active $30 traveler across ANY active Wayward map:
;   - Slot-1 $BC soldiers ($41-$45, $48, $4B) cleared map-wide (Slot 1 safety).
;   - Clearable enemies ($00) within 160 px (|dx|<$A0 && |dy|<$A0) of live $30.
;   - Ambient Cuccos ($0B, ThinClass $04) within 160 px cleared UNLESS Anju ($06)
;     is live in any slot. Strictly preserves bosses ($0B6B&$02), pickups/NPCs
;     ($0E40 < 0), Epona ($2D), Village Dog ($25), and protected quest IDs ($02).
; ------------------------------------------------------------------------------
WaywardTravel_ThinRoadEnemies:
{
  ; Quick pre-scan: skip immediately and clear AnyLive if no $30 traveler is active.
  LDY.b #$0F
.find_trav
  LDA.w SprState, Y : BEQ .find_next
  LDA.w SprType, Y : CMP.b #Sprite_WaywardVillager : BEQ .has_trav
.find_next
  DEY : BPL .find_trav
  LDA.b #$00 : STA.l WaywardTravel_AnyLive
  RTS

.has_trav
  LDA.b #$01 : STA.l WaywardTravel_AnyLive
  STZ.b $02 : STZ.b $03 ; Cucco mask
  STZ.b $06             ; Anju ($06) live flag
  STZ.b $08 : STZ.b $09 ; Slot-1 soldier mask
  STZ.b $0A : STZ.b $0B ; Enemy/ambient candidate mask
  STZ.b $0C : STZ.b $0D ; Live $30 traveler mask
  STZ.b $0E             ; Live $30 count

  ; Build bitmasks purely in 8-bit A via shared DP-indexed bit setter (no loop bloat).
  LDY.b #$0F
.scan_slots
  LDA.w SprState, Y : BEQ .scan_next
  LDA.w SprType, Y : TAX
  LDA.w WaywardTravel_ThinClassLut, X
  BEQ .maybe_cand
  BMI .is_trav
  CMP.b #$01 : BEQ .is_soldier
  CMP.b #$04 : BNE .scan_next
    LDA.b #$02 ; Cucco mask ($02/$03)
    BRA .set_mask_bit
.is_soldier
  LDA.b #$08   ; Slot-1 soldier mask ($08/$09)
  BRA .set_mask_bit
.is_trav
  STY.b $0F
  INC.b $0E
  LDA.w SprSubtype, Y : CMP.b #!Sub_Wayward_Anju : BNE +
    INC.b $06  ; Note: Anju live -> keep $0B Cuccos
  +
  LDA.b #$0C   ; Live $30 traveler mask ($0C/$0D)
  BRA .set_mask_bit
.maybe_cand
  LDA.w $0E40, Y : BMI .scan_next
  LDA.w $0B6B, Y : AND.b #$02 : BNE .scan_next
  LDA.b #$0A   ; Clearable enemy candidate mask ($0A/$0B)
.set_mask_bit
  CPY.b #$08 : BCC +
    INC A
  +
  STA.b $00
  TYA : AND.b #$07 : TAX
  LDA.w .bit8, X
  LDX.b $00
  ORA.b $00, X : STA.b $00, X
.scan_next
  DEY : BPL .scan_slots

  ; Merge Cuccos ($0B) into thinning candidates unless on Loom/Toto Ranch ($8A == $00) or Anju ($06) is live.
  LDA.b $8A : BEQ .skip_cucco_merge
  LDA.b $06 : BNE .skip_cucco_merge
    LDA.b $02 : ORA.b $0A : STA.b $0A
    LDA.b $03 : ORA.b $0B : STA.b $0B
  .skip_cucco_merge

  LDA.b $08 : ORA.b $09 : BEQ .soldiers_done
  LDY.b #$00
.soldier_loop
  LSR.b $09 : ROR.b $08 : BCC .soldier_next
    LDA.b #$00 : STA.w SprState, Y
.soldier_next
  LDA.b $08 : ORA.b $09 : BEQ .soldiers_done
  INY
  CPY.b #$10 : BCC .soldier_loop
.soldiers_done

  LDA.b $0A : ORA.b $0B : BEQ .thin_done

  LDA.b $0E : CMP.b #$01 : BNE .multi_trav_setup
    LDX.b $0F
    LDA.w SprX, X  : STA.b $02
    LDA.w SprXH, X : STA.b $03
    LDA.w SprY, X  : STA.b $04
    LDA.w SprYH, X : STA.b $05
    LDY.b #$00
  .single_cand_loop
    LSR.b $0B : ROR.b $0A : BCC .single_cand_next
      LDA.w SprXH, Y : XBA : LDA.w SprX, Y
      REP #$20
      SEC : SBC.b $02
      BPL + : EOR.w #$FFFF : INC A : +
      CMP.w #$00A0
      SEP #$20
      BCS .single_cand_next
      LDA.w SprYH, Y : XBA : LDA.w SprY, Y
      REP #$20
      SEC : SBC.b $04
      BPL + : EOR.w #$FFFF : INC A : +
      CMP.w #$00A0
      SEP #$20
      BCS .single_cand_next
        LDA.b #$00 : STA.w SprState, Y
  .single_cand_next
    LDA.b $0A : ORA.b $0B : BEQ .thin_done
    INY
    CPY.b #$10 : BCC .single_cand_loop
.thin_done
  RTS

.bit8
  db $01, $02, $04, $08, $10, $20, $40, $80

.multi_trav_setup
  LDY.b #$00
.multi_cand_loop
  LSR.b $0B : ROR.b $0A : BCC .multi_cand_next
    LDA.w SprX, Y  : STA.b $02
    LDA.w SprXH, Y : STA.b $03
    LDA.w SprY, Y  : STA.b $04
    LDA.w SprYH, Y : STA.b $05
    LDA.b $0C : STA.b $06
    LDA.b $0D : STA.b $07
    LDX.b #$00
  .multi_trav_loop
    LSR.b $07 : ROR.b $06 : BCC .multi_trav_next
      LDA.w SprXH, X : XBA : LDA.w SprX, X
      REP #$20
      SEC : SBC.b $02
      BPL + : EOR.w #$FFFF : INC A : +
      CMP.w #$00A0
      SEP #$20
      BCS .multi_trav_next
      LDA.w SprYH, X : XBA : LDA.w SprY, X
      REP #$20
      SEC : SBC.b $04
      BPL + : EOR.w #$FFFF : INC A : +
      CMP.w #$00A0
      SEP #$20
      BCS .multi_trav_next
        LDA.b #$00 : STA.w SprState, Y
        BRA .multi_cand_next
  .multi_trav_next
    LDA.b $06 : ORA.b $07 : BEQ .multi_cand_next
    INX
    CPX.b #$10 : BCC .multi_trav_loop
.multi_cand_next
  LDA.b $0A : ORA.b $0B : BEQ .multi_done
  INY
  CPY.b #$10 : BCC .multi_cand_loop
.multi_done
  RTS
}

; Light World area mask ($00..$3F):
;   $00 = non-Wayward area (Tick skips immediately)
;   $01 = Wayward town/ranch ($00, $23)
;   $02 = Corridor road ($0A, $11, $12, $1A, $2A)
WaywardTravel_AreaLut:
  db $01, $00, $00, $00, $00, $00, $00, $00 ; $00-$07 ($00 Ranch)
  db $00, $00, $02, $00, $00, $00, $00, $00 ; $08-$0F ($0A Crossroads N)
  db $00, $02, $02, $00, $00, $00, $00, $00 ; $10-$17 ($11 Ranch Path, $12 Crossroads)
  db $00, $00, $02, $00, $00, $00, $00, $00 ; $18-$1F ($1A South Rd)
  db $00, $00, $00, $01, $00, $00, $00, $00 ; $20-$27 ($23 Wayward Village)
  db $00, $00, $02, $00, $00, $00, $00, $00 ; $28-$2F ($2A Village Rd)
  db $00, $00, $00, $00, $00, $00, $00, $00 ; $30-$37
  db $00, $00, $00, $00, $00, $00, $00, $00 ; $38-$3F
WaywardTravel_AreaLut_End:
assert WaywardTravel_AreaLut_End-WaywardTravel_AreaLut == 64

; 256-byte SprType LUT for WaywardTravel_ThinRoadEnemies:
;   $00 = clearable road enemy, $01 = Slot-1 $BC guard, $02 = protected ID,
;   $04 = conditional Cucco (unused; $0B Cuccos are now $02 protected village wildlife), $80 = $30 traveler
WaywardTravel_ThinClassLut:
  db $00, $00, $00, $00, $00, $00, $00, $02, $00, $00, $00, $02, $00, $00, $00, $00 ; $00-$0F ($07,$0B)
  db $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00 ; $10-$1F
  db $00, $00, $00, $00, $00, $02, $00, $00, $00, $00, $00, $00, $00, $02, $00, $02 ; $20-$2F ($25,$2D,$2F)
  db $80, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $02, $02, $00, $00 ; $30-$3F ($30,$3C,$3D)
  db $00, $01, $01, $01, $01, $01, $00, $00, $01, $00, $00, $01, $00, $00, $00, $00 ; $40-$4F ($41-$45,$48,$4B)
  db $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00 ; $50-$5F
  db $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00 ; $60-$6F
  db $00, $00, $00, $02, $02, $02, $02, $00, $00, $00, $00, $00, $00, $00, $00, $00 ; $70-$7F ($73-$76)
  db $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00 ; $80-$8F
  db $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $02, $00, $00, $00 ; $90-$9F ($9C PigMoblin siege)
  db $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $02, $00, $00, $00 ; $A0-$AF ($AC)
  db $00, $00, $00, $00, $02, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00 ; $B0-$BF ($B4)
  db $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00 ; $C0-$CF
  db $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00 ; $D0-$DF
  db $00, $00, $00, $02, $00, $00, $00, $00, $00, $00, $00, $02, $00, $00, $00, $00 ; $E0-$EF ($E3,$EB)
  db $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00 ; $F0-$FF
WaywardTravel_ThinClassLut_End:
assert WaywardTravel_ThinClassLut_End-WaywardTravel_ThinClassLut == 256

; ==============================================================================
; Compact ROM Traveling Schedule Table (10 bytes/entry, $FF terminated)
; Format: db subtype, area_id, start_hr, end_hr, flags_req, facing
;         dw world_x, world_y
;   flags_req: $00=always, $01=requires cured Ranch Girl, $81=requires NOT cured
;   facing:    $00=Left/Normal ($29), $01=Right/H-flip ($69)
;
; ALL coordinates dual-ROM bounding-box verified on BOTH Roms/oos168.sfc AND
; live Oracle-of-Secrets.yazeproj/rom (zero overlap with crops, statues, fences,
; trees, or Epona gallop lanes):
;   Pack 0 (Wave 1): $00 Ranch courtyard ($01 (5,25)), $23 Plaza (15/18,19), $11 Road (28,19)/(29,21)
;   Pack 1 (Wave 2): $23 AM/Dusk/Night (17..09), $11 (10..14), $12, $0A (17,22), $1A, $2A
; ==============================================================================
WaywardTravel_ScheduleTable:
; === BEGIN GENERATED WAYWARD SCHEDULE (Data/npcs/npc_roster.json) ===
  ; --- Horse & Lon Lon Milk Cart ($00, Pack 0, active=true) ---
  db !Sub_Wayward_MilkCart,    $00,  0, 23, $81, $01 : dw $0220, $01E8
  db !Sub_Wayward_MilkCart,    $00,  6,  9, $01, $01 : dw $0220, $01E8
  db !Sub_Wayward_MilkCart,    $00, 20,  5, $01, $01 : dw $0220, $01E8
  db !Sub_Wayward_MilkCart,    $23, 10, 13, $01, $01 : dw $0910, $0AC0
  ; --- Malon (Wayward Milk Stand) ($01, Pack 0, active=true) ---
  db !Sub_Wayward_MalonMarket, $00,  6,  9, $01, $00 : dw $0248, $01E8
  db !Sub_Wayward_MalonMarket, $23, 10, 13, $01, $00 : dw $0940, $0AC0
  ; --- Pack Peddler ($02, Pack 1, active=true) ---
  db !Sub_Wayward_PackPeddler, $23, 10, 13, $81, $01 : dw $0750, $09F0
  db !Sub_Wayward_PackPeddler, $23, 14, 17, $00, $01 : dw $0750, $09F0
  ; --- Postman ($03, Pack 1, active=true) ---
  db !Sub_Wayward_Postman,     $23, 10, 13, $81, $00 : dw $06F0, $09C0
  db !Sub_Wayward_Postman,     $23, 14, 17, $00, $00 : dw $06F0, $09C0
  db !Sub_Wayward_Postman,     $1A, 18, 23, $00, $00 : dw $04E0, $0710
  ; --- Master Carpenter ($04, Pack 1, active=true) ---
  db !Sub_Wayward_Carpenter,   $23, 10, 13, $81, $00 : dw $08A0, $09B0
  db !Sub_Wayward_Carpenter,   $23, 14, 17, $00, $00 : dw $08A0, $09B0
  db !Sub_Wayward_Carpenter,   $2A, 18, 23, $00, $00 : dw $0520, $0B00
  ; --- Anju (Cucco Keeper) ($06, Pack 2, active=true) ---
  db !Sub_Wayward_Anju,        $23, 18,  9, $00, $00 : dw $08A0, $09C0
  ; --- Sweet Granny ($0B, Pack 2, active=true) ---
  db !Sub_Wayward_SweetGranny, $23,  6,  9, $00, $00 : dw $0950, $0AC0
  db !Sub_Wayward_SweetGranny, $23, 18,  5, $00, $00 : dw $0730, $0B00
  ; --- Wise Staff Elder ($0F, Pack 1, active=true) ---
  db !Sub_Wayward_WiseElder,   $23, 14, 17, $00, $00 : dw $0770, $0910
  ; --- Talon (Lon Lon Ranch Owner) ($10, Pack 2, active=true) ---
  db !Sub_Wayward_Talon,       $23, 18,  9, $00, $00 : dw $0900, $0AC0
  db !Sub_Wayward_Talon,       $00, 10, 19, $01, $00 : dw $0220, $01E8
  ; --- MC Elder (Village Elder) ($11, Pack 2, active=true) ---
  db !Sub_Wayward_McElder,     $23, 18,  9, $00, $00 : dw $0790, $09F0
  ; --- Ranch Dairy Hand (Toto Ranch) ($12, Pack 3, active=true) ---
  db !Sub_Wayward_RanchHand,   $00, 10, 19, $01, $00 : dw $0248, $01E8
  ; --- Malon Driving the Milk Cart (OW $11 road) ($13, Pack 5, active=true) ---
  db !Sub_Wayward_MalonDriver, $11, 17, 19, $01, $00 : dw $0380, $0568
; === END GENERATED WAYWARD SCHEDULE (Data/npcs/npc_roster.json) ===

  db $FF ; End of schedule table

; ==============================================================================
; Compact Multi-Pack 8-Frame Staged NMI VRAM Streamer (<= 256 B/frame).
; Streams active 2,048 B pack (Pack 0=Wave 1, Pack 1=Wave 2) -> Slot 1 ($5400-$57FF).
; Entry: M=8, X=16 (or X=8), DBR=$00; DMA0=$1801, VMAIN=$80.
; Exit : A, X, Y, P, DBR preserved; $4304=$7E, $4302=$0ADC restored cleanly.
; ==============================================================================
WaywardNpc_NmiUpload:
if defined("NMI_ARBITER_DEFINED")
  JML NmiArbiter_RunSlot1

; Arbiter-invoked 1-stage (256 B) VRAM uploader.
; Entry: M=8, X=16, DBR=$00. Returns updated WaywardNpc_VramState in A (M=8, X=16, DBR=$00).
WaywardNpc_ArbiterStage:
endif
{
if defined("NMI_ARBITER_DEFINED")
  REP #$10
  PHX : PHY : PHB
else
  PHP : PHA
  SEP #$20
  LDA.l WaywardNpc_VramState : BPL .fast_exit

  LDA.b $10 : CMP.b #$07 : BEQ .mod_ok
  CMP.b #$09 : BEQ .mod_ok
  CMP.b #$0B : BEQ .mod_ok
.fast_exit
  PLA : PLP
if defined("GORON_CAST_NMI_UPLOAD")
  JML GoronCast_NmiUpload
elseif defined("MM_DEKU_CAST_NMI_UPLOAD")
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
if defined("HYLIAN_GUARD_WRAM_DEFINED")
  ; Slot 1 mutual exclusion: invalidate any stale HylianGuard cache before streaming.
  LDA.b #$00 : STA.l HylianGuard_VramState
endif
if defined("GORON_CAST_WRAM_DEFINED")
  LDA.b #$00 : STA.l GoronCast_VramState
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
  REP #$10
  PHX : PHY : PHB
endif
  PHK : PLB ; DBR = $34 (low WRAM & I/O $21xx/$42xx/$43xx still mirror cleanly!)

  ; Stage index s = WaywardNpc_VramState & #$07 (0..7)
  ; Compute 16-bit source base Y = pack_base + (s << 8), VRAM word base X = stage_vram[s]
  LDA.l WaywardNpc_VramState : AND.b #$07 : ASL A
  REP #$20
  AND.w #$000E : TAX
  LDA.w .stage_vram, X : PHA ; [SP+1..2] = vram_base

  ; Select pack (0=Wave 1 Bank $34, 1=Wave 2 Bank $34, 2=Wayward McCast Bank $6B, 3=Ranch McCast Bank $6B)
  SEP #$20
  LDA.l WaywardNpc_VramPack
  CMP.b #!WaywardPack_MalonDriver+1 : BCC + : LDA.b #$00 : +
  REP #$20
  AND.w #$00FF : TAY
  SEP #$20
  LDA.w .pack_bank, Y : STA.w $4304
  REP #$20
  TYA : ASL A : TAY
  LDA.w .pack_base, Y
  ; Add (stage << 8) = ((X >> 1) << 8) = (X << 7)
  PHA
  TXA : ASL #7
  CLC : ADC $01, S
  TAY ; Y = source ROM addr (stage offset +$0000)
  PLA ; pop pack_base temp
  PLX ; X = VRAM word base ($5400/$5440/.../$56C0)
  SEP #$20

  ; 4 x 64-byte DMA rows = 256 B/frame (exact 2 x 16x16 blocks)
  JSR .dma_row ; (X + $0000, Y + $0000)
  REP #$20
  TXA : CLC : ADC.w #$0100 : TAX
  TYA : CLC : ADC.w #$0040 : TAY
  SEP #$20
  JSR .dma_row ; (X + $0100, Y + $0040)
  REP #$20
  TXA : SEC : SBC.w #$00E0 : TAX ; back to base + $0020
  TYA : CLC : ADC.w #$0040 : TAY
  SEP #$20
  JSR .dma_row ; (X + $0020, Y + $0080)
  REP #$20
  TXA : CLC : ADC.w #$0100 : TAX ; base + $0120
  TYA : CLC : ADC.w #$0040 : TAY
  SEP #$20
  JSR .dma_row ; (X + $0120, Y + $00C0)

  ; Advance stage: $80..$86 -> +1, $87 -> $01 (complete!)
  LDA.l WaywardNpc_VramState : INC A
  CMP.b #$88 : BCC .store_state
    LDA.b #$01
.store_state
  STA.l WaywardNpc_VramState
if defined("NMI_CUSTOM_DMA_WRAM_DEFINED")
  LDA.b #$01 : STA.l Nmi_CustomDmaUsed
endif

  ; Restore DMA0 registers cleanly
  LDA.b #$7E : STA.w $4304
  REP #$20
  LDA.w $0ADC : STA.w $4302
  SEP #$20
if defined("NMI_ARBITER_DEFINED")
  PLB : PLY : PLX
  LDA.l WaywardNpc_VramState
  RTL
else
  PLB : PLY : PLX : PLA : PLP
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
.pack_bank
  db WaywardWave1_GfxStart>>16
  db WaywardWave2_GfxStart>>16
  db WaywardMcCast_GfxStart>>16
  db RanchMcCast_GfxStart>>16
  db ChurchCast_Gfx>>16
  db WaywardMalonDriver_GfxStart>>16
.pack_base
  dw WaywardWave1_GfxStart&$FFFF
  dw WaywardWave2_GfxStart&$FFFF
  dw WaywardMcCast_GfxStart&$FFFF
  dw RanchMcCast_GfxStart&$FFFF
  dw ChurchCast_Gfx&$FFFF
  dw WaywardMalonDriver_GfxStart&$FFFF
}

; Pack 0: Wave 1 (2,048 B = 16 x 16x16 blocks — Horse & Milk Cart + Malon 4 poses)
WaywardWave1_GfxStart:
  incbin "Data/graphics/npcs/wayward_wave1.4bpp"
WaywardWave1_GfxEnd:

; Pack 1: Wave 2 (2,048 B = 16 x 16x16 blocks — Peddler, Postman, Carpenter, Anju, Granny, Elder)
WaywardWave2_GfxStart:
  incbin "Data/graphics/npcs/wayward_wave2.4bpp"
WaywardWave2_GfxEnd:

assert WaywardWave1_GfxEnd-WaywardWave1_GfxStart == $0800, "Wayward Wave 1 GFX must be 2048 bytes"
assert WaywardWave2_GfxEnd-WaywardWave2_GfxStart == $0800, "Wayward Wave 2 GFX must be 2048 bytes"
assert (WaywardWave1_GfxStart>>16) == ((WaywardWave2_GfxEnd-1)>>16), "Wayward Wave 1/2 DMA source crossed bank"

WaywardVillager_CodeEnd:
; The native tabulated drawer requires a caller DBR with low-WRAM mirrors.
ChurchCast_Draw:
{
  LDA.b INDOORS : BEQ .elder
  LDA.b ROOMH : CMP.b #$01 : BNE .elder
  LDA.b ROOM : CMP.b #$1A : BNE .elder
  LDA.b #!WaywardPack_Church : JSL WaywardNpc_EnsurePack
  LDA.l WaywardNpc_VramState : CMP.b #$01 : BNE .done
  PHB : PHK : PLB
  LDA.w SprNbrOAM,X : AND.b #$E0 : ORA.b #$07 : STA.w SprNbrOAM,X
  LDA.b #$09 : STA.w SprProps,X ; OBJ page 1, universal palette 4
  LDA.b #$08 : STA.b $06
  STZ.b $07
  REP #$20
  LDA.w #.figures : STA.b $08
  SEP #$20
  JSL $05DF75
  PLB
.done
  JML $05F259 ; RTS from the original SpriteDraw_Elder.
.elder
  LDA.b #$02 : STA.b $06
  JML $05F23E

.figures
  ; Both figures stand behind the altar. Link talks to the priest on the left.
  dw -8, -12 : db $40, $00, $00, $02
  dw  8, -12 : db $42, $00, $00, $02
  dw -8,   4 : db $44, $00, $00, $02
  dw  8,   4 : db $46, $00, $00, $02
  dw 24, -12 : db $48, $00, $00, $02
  dw 40, -12 : db $4A, $00, $00, $02
  dw 24,   4 : db $4C, $00, $00, $02
  dw 40,   4 : db $4E, $00, $00, $02
}

assert pc() <= $34E000, "Wayward Villager exceeded Bank $34 slice ($34BC00-$34DFFF)"
print "Bank34 Wayward Villager End:      ", pc, " (", dec($34E000-pc()), " B free in slice, used ", dec(WaywardVillager_CodeEnd-WaywardVillager_CodeStart), " B)"

pullpc

; ==============================================================================
; Bank $6B Slice ($6BC000..$6BFFFF): Literal 1:1 Minish Cap Cast Pack 2 GFX,
; Generated NPC Roster Tables, Talon/MC Elder Drawers, Cold AI & Trading Loops
; ==============================================================================
pushpc
org $6BC000 ; @manifest-org-bank=$6B
; The $6BC000 slice boundary is asserted at Bank6B_FreeSpaceStart (Oracle_main.asm).
WaywardMcCast_Bank6BStart:

; Pack 2: Wayward MC Cast (2,048 B = 16 x 16x16 blocks — Talon, MC Elder, Anju, SweetGranny)
WaywardMcCast_GfxStart:
  incbin "Data/graphics/npcs/wayward_mc_cast.4bpp"
WaywardMcCast_GfxEnd:
assert WaywardMcCast_GfxEnd-WaywardMcCast_GfxStart == $0800, "Wayward McCast GFX must be 2048 bytes"
assert (WaywardMcCast_GfxStart>>16) == ((WaywardMcCast_GfxEnd-1)>>16), "Wayward McCast DMA source crossed bank"

; Pack 3: Toto / Lon Lon Ranch MC Cast (2,048 B = 16 x 16x16 blocks — Talon, Literal MC Malon, Ranch Dairy Hand)
RanchMcCast_GfxStart:
  incbin "Data/graphics/npcs/ranch_mc_cast.4bpp"
RanchMcCast_GfxEnd:
assert RanchMcCast_GfxEnd-RanchMcCast_GfxStart == $0800, "Ranch McCast GFX must be 2048 bytes"
assert (RanchMcCast_GfxStart>>16) == ((RanchMcCast_GfxEnd-1)>>16), "Ranch McCast DMA source crossed bank"

%WaywardRoster_EmitBank6BTables()

; ------------------------------------------------------------------------------
; Extensible Quest Message Table (16-bit message IDs; zero unauthorized prose).
; ------------------------------------------------------------------------------
WaywardQuest_MsgTable:
  dw $0187 ; [00] !WMsg_MilkOffer       - Malon milk sale offer
  dw $01B0 ; [01] !WMsg_PeddlerHint     - Peddler Goron/Shrine mountain hint
  dw $0187 ; [02] !WMsg_PeddlerOffer    - Peddler 30r Bombs+Arrows trail supply
  dw $0188 ; [03] !WMsg_PeddlerThanks   - Peddler purchase thank you
  dw $0189 ; [04] !WMsg_PeddlerPoor     - Peddler not enough rupees
  dw $018B ; [05] !WMsg_PeddlerDecline  - Peddler declined
  dw $00AD ; [06] !WMsg_PostStart       - Postman parcel quest start
  dw $001B ; [07] !WMsg_PostRemind      - Postman parcel in transit
  dw $0188 ; [08] !WMsg_PostReward      - Postman delivery reward (+50r)
  dw $0019 ; [09] !WMsg_PostDone        - Postman quest complete
  dw $00AD ; [10] !WMsg_CarpNeedHammer  - Carpenter needs Magic Hammer
  dw $0188 ; [11] !WMsg_CarpReward      - Carpenter Hammer inspection (+50r)
  dw $0019 ; [12] !WMsg_CarpDone        - Carpenter quest complete
  dw $00AD ; [13] !WMsg_AnjuAsk         - Anju Cucco Roundup ask
  dw $0188 ; [14] !WMsg_AnjuReward      - Anju Cucco Roundup reward (+50r)
  dw $0019 ; [15] !WMsg_AnjuDone        - Anju quest complete
  dw $0188 ; [16] !WMsg_GrannyHeal      - Sweet Granny +2 heart warmth
  dw $0019 ; [17] !WMsg_GrannyChat      - Sweet Granny warm chat
  dw $0019 ; [18] !WMsg_ElderChat       - Wise Staff Elder greeting

; Talk gate for both solicited helpers: C=0 (no talk) unless A was newly pressed
; and Link is not riding Epona. Vanilla $05E1A7 cannot open a message without the
; press, so this only skips the per-frame Act III / table lookups.
WaywardNpc_TalkGate:
{
  LDA.b $F6 : BPL .no
  LDA.w $02B2 : CMP.b #!Wayward_HorseMaskId : BEQ .no
    SEC
    RTS
.no
  CLC
  RTS
}

; Show solicited message by WaywardQuest_MsgTable index in A (preserves X).
; Overrides OW $23 townsfolk/elder with Act III Siege ($02A3/$02A4) or Peacetime ($02AD)
; and returns C=0 on override so unrelated quest/rupee side effects never fire.
WaywardQuest_ShowSolicitedIdx:
{
  STA.b $00
  JSR WaywardNpc_TalkGate : BCC .no_talk
if defined("ACT3_DIALOGUE_PACK_INCLUDED")
  LDA.b $00
  JSL Act3Dialogue_CheckWaywardQuestIdx : BCC .normal
    JSL Sprite_ShowSolicitedMessageIfPlayerFacing
    CLC
.no_talk
    RTS
.normal
endif
  PHX
  LDA.b $00 : ASL A : TAX
  LDA.l WaywardQuest_MsgTable, X
  PHA
  LDA.l WaywardQuest_MsgTable+1, X : TAY
  PLA
  PLX
  JSL Sprite_ShowSolicitedMessageIfPlayerFacing
if not(defined("ACT3_DIALOGUE_PACK_INCLUDED"))
.no_talk
endif
  RTS
}

; Show unconditional message by WaywardQuest_MsgTable index in A (preserves X).
WaywardQuest_ShowUncondIdx:
{
  PHX
  ASL A : TAX
  LDA.l WaywardQuest_MsgTable, X
  PHA
  LDA.l WaywardQuest_MsgTable+1, X : TAY
  PLA
  PLX
  JSL Sprite_ShowMessageUnconditional
  RTS
}

; Load 16-bit msg ID from WaywardRoster_TradeMsgTable[(SprSubtype,X)*8 + A] into (A=lo, Y=hi).
; Entry: M=8, X=8, DBR=$00. Exit: M=8, X=8, X preserved cleanly.
WaywardRoster_LoadMsgArgs:
{
  STA.b $00
  LDA.w SprSubtype, X
  REP #$30
  AND.w #$00FF : ASL #3 : STA.b $02
  LDA.b $00 : AND.w #$00FF : ORA.b $02
  PHX
  TAX
  LDA.l WaywardRoster_TradeMsgTable, X
  PLX
  SEP #$30
  PHA
  XBA
  TAY
  PLA
  RTS
}

WaywardRoster_ShowSolicitedMsg:
{
  STA.b $00
  JSR WaywardNpc_TalkGate : BCC .no_talk
  LDA.b $00
if defined("ACT3_DIALOGUE_PACK_INCLUDED")
  ; Keep active trading-quest offers (offset $02, e.g. mc_elder $11) reachable
  ; during Siege and Peacetime; override only idle pre ($00) / post ($06) chatter.
  CMP.b #$02 : BEQ .normal
  JSL Act3Dialogue_CheckWaywardOverride : BCC .normal
    JSL Sprite_ShowSolicitedMessageIfPlayerFacing
    CLC
    RTS
.normal
endif
  LDA.b $00
  JSR WaywardRoster_LoadMsgArgs
  JSL Sprite_ShowSolicitedMessageIfPlayerFacing
.no_talk
  RTS
}

WaywardRoster_ShowUncondMsg:
{
  JSR WaywardRoster_LoadMsgArgs
  JSL Sprite_ShowMessageUnconditional
  RTS
}

; Award +50 Rupees ($0032), saturating cleanly at 999 ($03E7). Preserves X, Y.
WaywardQuest_Add50Rupees:
{
  REP #$20
  LDA.l $7EF360 : CLC : ADC.w #$0032
  CMP.w #$03E7 : BCC +
    LDA.w #$03E7
  +
  STA.l $7EF360
  SEP #$20
  RTS
}

; Reset per-visit Anju/Granny latches whenever $8A changes. Preserves X, Y.
WaywardQuest_SyncVisit:
{
  LDA.b $8A : CMP.l WaywardQuest_VisitArea : BEQ .ok
    STA.l WaywardQuest_VisitArea
    LDA.b #$00
    STA.l WaywardQuest_AnjuCount
    STA.l WaywardQuest_AnjuMaskLo
    STA.l WaywardQuest_AnjuMaskHi
    STA.l WaywardQuest_GrannyFed
.ok
  RTS
}

; Sign-extend 8-bit A -> 16-bit signed word ($00..$7F -> +; $80..$FF -> $FFxx)
WaywardMc_SextA:
{
  REP #$20
  AND.w #$00FF
  BIT.w #$0080 : BEQ .pos
    ORA.w #$FF00
.pos
  RTS
}

; Draw literal 1:1 MC Talon (Pack 2 Wayward OR Pack 3 Ranch, 24x32 = 8 OAM slots).
; Entry: M=8, X=8, X = sprite slot. Preserves X and caller DBR.
WaywardNpc_DrawTalonLocal_Long:
{
  PHB
  PEA.w $0000 : PLB : PLB
  SEP #$30
  ; Pack 2 or 3 is live: checked once in Sprite_WaywardVillager_Long.
  JSL Sprite_PrepOamCoord : BCC .on_screen
  PLB
  RTL

.on_screen
  JSL Sprite_OAM_AllocateDeferToPlayer
  JSL WaywardNpc_CalcScreenXY_Long

  PHX ; save sprite slot X cleanly!
  ; Pose index: 0=Front, 1=Side Left, 2=Side Right (H-flip)
  LDA.w $0DC0, X : AND.b #$01 : BEQ .t_front
    LDA.w SprMiscA, X : AND.b #$01 : BEQ .t_sidel
      LDA.b #$02 : BRA .t_pose
.t_sidel
    LDA.b #$01 : BRA .t_pose
.t_front
    LDA.b #$00
.t_pose
  ASL #3 : TAX ; X = pose * 8 (M=8, X=8)
  LDA.l .cfg+0, X : STA.b $04 ; big_dx (signed 8-bit)
  LDA.l .cfg+1, X : STA.b $05 ; strip_dx (signed 8-bit)
  LDA.l .cfg+2, X : STA.b $0D ; OAM prop
  LDA.l .cfg+3, X : STA.b $0E ; big_top CHR
  LDA.l .cfg+4, X : STA.b $07 ; big_bot CHR
  LDA.l .cfg+5, X : STA.b $06 ; strip_off (0 or 4)

  LDY.b #$00

  ; Tile 0: big_top (16x16 at SX + big_dx, SY - 16)
  LDA.b $04 : JSR WaywardMc_SextA : CLC : ADC.b $00 : STA.b $08
  LDA.b $02 : SEC : SBC.w #$0010 : STA.b $0A
  SEP #$20
  LDA.b #$02 : STA.b $0C
  JSL WaywardNpc_EmitOam_Long

  ; Tile 1: big_bot (16x16 at SX + big_dx, SY + 0)
  REP #$20
  LDA.b $02 : STA.b $0A
  SEP #$20
  LDA.b $07 : STA.b $0E
  JSL WaywardNpc_EmitOam_Long

  ; Tiles 2..5: 4x 8x8 strip at SX + strip_dx, SY + (-16, -8, 0, +8)
  LDA.b $05 : JSR WaywardMc_SextA : CLC : ADC.b $00 : STA.b $08
  SEP #$20
  STZ.b $0C
  LDX.b #$00
.strip_loop
  PHX
  TXA : CLC : ADC.b $06 : TAX
  LDA.l .strip_chr, X : STA.b $0E
  PLX : PHX
  TXA : ASL A : TAX
  REP #$20
  LDA.l .strip_dy, X : CLC : ADC.b $02 : STA.b $0A
  SEP #$20
  PLX
  JSL WaywardNpc_EmitOam_Long
  INX : CPX.b #$04 : BNE .strip_loop

  ; Tiles 6..7: 2x 8x8 Ground Shadows ($6C/$6D, prop $28) at (SX + 0/+8, SY + 10)
  STZ.b $0C
  LDA.b #$28 : STA.b $0D
  REP #$20
  LDA.b $00 : STA.b $08
  LDA.b $02 : CLC : ADC.w #$000A : STA.b $0A
  SEP #$20
  LDA.b #$6C : STA.b $0E
  JSL WaywardNpc_EmitOam_Long
  REP #$20
  LDA.b $00 : CLC : ADC.w #$0008 : STA.b $08
  SEP #$20
  LDA.b #$6D : STA.b $0E
  JSL WaywardNpc_EmitOam_Long

  PLX
  PLB
  RTL

; 8-byte aligned pose cfg: big_dx, strip_dx, prop, big_top, big_bot, strip_off, pad, pad
.cfg
  db $FC, $0C, $29, $40, $60, $00, $00, $00 ; 0 Front
  db $04, $FC, $29, $44, $64, $04, $00, $00 ; 1 Side Left
  db $FC, $0C, $69, $44, $64, $04, $00, $00 ; 2 Side Right H-flip
.strip_chr
  db $42, $52, $62, $72 ; Front strip
  db $43, $53, $63, $73 ; Side strip
.strip_dy
  dw -16, -8, 0, 8
}

; Draw literal 1:1 MC Elder (Pack 2, 16x24 F0/F1/Side = 5 OAM slots).
; Entry: M=8, X=8, X = sprite slot. Preserves X and caller DBR.
WaywardNpc_DrawMcElderLocal_Long:
{
  PHB
  PEA.w $0000 : PLB : PLB
  SEP #$30
  LDA.b #$29 : STA.b $07
  LDA.w SprMiscA, X : AND.b #$01 : BEQ .prop_ok
    LDA.b #$69 : STA.b $07
.prop_ok
  LDA.w $0DC0, X : AND.b #$01 : BEQ .front
    LDA.b #$4A : STA.b $04
    LDA.b #$6E : STA.b $05
    LDA.b #$6F : STA.b $06
    BRA .draw
.front
  LDA.w SprFrame, X : AND.b #$01 : BNE .f1
    LDA.b #$46 : STA.b $04
    LDA.b #$66 : STA.b $05
    LDA.b #$67 : STA.b $06
    BRA .draw
.f1
  LDA.b #$48 : STA.b $04
  LDA.b #$76 : STA.b $05
  LDA.b #$77 : STA.b $06
.draw
  JSL WaywardNpc_Draw16x24Core_Long
  PLB
  RTL
}

; Draw literal 1:1 MC Ranch Dairy Hand (Pack 3, 16x24 Front F0/F1 + Side L/R = 5 OAM slots).
; Entry: M=8, X=8, X = sprite slot. Preserves X and caller DBR.
WaywardNpc_DrawRanchHandLocal_Long:
{
  PHB
  PEA.w $0000 : PLB : PLB
  SEP #$30
  LDA.b #$29 : STA.b $07
  LDA.w SprMiscA, X : AND.b #$01 : BEQ .prop_ok
    LDA.b #$69 : STA.b $07
.prop_ok
  LDA.w $0DC0, X : AND.b #$01 : BEQ .front
    LDA.b #$66 : STA.b $04
    LDA.b #$6A : STA.b $05
    LDA.b #$6B : STA.b $06
    BRA .draw
.front
  LDA.b #$46 : STA.b $04
  LDA.w SprFrame, X : AND.b #$01 : BNE .f1
    LDA.b #$68 : STA.b $05
    LDA.b #$69 : STA.b $06
    BRA .draw
.f1
  LDA.b #$78 : STA.b $05
  LDA.b #$79 : STA.b $06
.draw
  JSL WaywardNpc_Draw16x24Core_Long
  PLB
  RTL
}

; Draw Malon driving the milk cart (Pack 5, 48x32 = 6 x 16x16, LW SP4, H-flip L/R)
; plus 1 x 16x16 vanilla ground shadow (page 0 $6C, as SpriteDraw_Shadow) under
; the hooves = 7 OAM slots. A wheel shadow would sit wholly behind the wheel (its
; ellipse ends above the wheel's bottom row), so it is not drawn. SprFrame 0..2 = trot frames A/B/C
; (wayward_malon_driver blocks; A and C share BR, B and C share TL); A doubles as
; the parked pose. Entry: M=8, X=8, X = sprite slot. Preserves X and caller DBR.
WaywardNpc_DrawMalonDriverLocal_Long:
{
  PHB
  PEA.w $0000 : PLB : PLB
  SEP #$30
  ; Pack 5 is live: checked once in Sprite_WaywardVillager_Long.
  JSL Sprite_PrepOamCoord : BCC .on_screen
  PLB
  RTL

.on_screen
  JSL Sprite_OAM_AllocateDeferToPlayer
  JSL WaywardNpc_CalcScreenXY_Long

  ; $06 = frame * 6 (clamped to frames 0..2)
  LDA.w SprFrame, X : CMP.b #$03 : BCC .frame_ok
    LDA.b #$00
.frame_ok
  STA.b $06 : ASL A : CLC : ADC.b $06 : ASL A : STA.b $06

  ; $07 = body prop, $05 = dx row (0 = facing left, 7 = facing right H-flip)
  LDA.b #$29 : STA.b $07
  STZ.b $05
  LDA.w SprMiscA, X : AND.b #$01 : BEQ .dir_ok
    LDA.b #$69 : STA.b $07
    LDA.b #$07 : STA.b $05
.dir_ok

  PHX
  LDA.b #$02 : STA.b $0C
  LDY.b #$00
  LDX.b #$00
.tile_loop
  PHX
  CPX.b #$06 : BCC .body
    LDA.b #$28 : STA.b $0D
    LDA.b #$6C : BRA .chr_ok
.body
    LDA.b $07 : STA.b $0D
    TXA : CLC : ADC.b $06 : TAX
    LDA.l .chr_tbl, X
.chr_ok
  STA.b $0E
  PLX : PHX
  LDA.l .dy_tbl, X : JSR WaywardMc_SextA : CLC : ADC.b $02 : STA.b $0A
  SEP #$20
  TXA : CLC : ADC.b $05 : TAX
  LDA.l .dx_tbl, X : JSR WaywardMc_SextA : CLC : ADC.b $00 : STA.b $08
  SEP #$20
  PLX
  JSL WaywardNpc_EmitOam_Long
  INX : CPX.b #$07 : BNE .tile_loop
  PLX
  PLB
  RTL

; Entry 6 = the shadow, centred under the hooves (strip x 7..23).
.dx_tbl
  db -16, 0, 16, -16, 0, 16, -8   ; facing left
  db 16, 0, -16, 16, 0, -16, 8    ; facing right (H-flip mirror)
.dy_tbl
  db -16, -16, -16, 0, 0, 0, 10
.chr_tbl
  db $40, $42, $44, $60, $62, $64 ; A: donor frame 0 (legs gathered; parked)
  db $46, $48, $4A, $66, $68, $6A ; B: donor frame 1 (stride)
  db $46, $4C, $4E, $6C, $6E, $64 ; C: donor frame 3 (other stride)
}

; Compute directional OAM prop (A=$29/$69) and pose index (Y=0..3) for $3D Sub $01
; Powdered-Cucco Malon without reading/clobbering SprMiscA,X. Preserves X, caller DBR.
WaywardNpc_MalonFacingPose_Long:
{
  PHB
  PEA.w $0000 : PLB : PLB
  SEP #$30
  LDA.w SprXH, X : XBA : LDA.w SprX, X
  REP #$20
  STA.b $00
  LDA.b $22 : SEC : SBC.b $00 : STA.b $00 ; signed dx = LinkX - SprX
  BPL + : EOR.w #$FFFF : INC A : +
  STA.b $02                               ; |dx|
  CMP.w #48
  SEP #$20
  BCS .front

  LDA.w SprYH, X : XBA : LDA.w SprY, X
  REP #$20
  STA.b $04
  LDA.b $20 : SEC : SBC.b $04
  BPL + : EOR.w #$FFFF : INC A : +
  CMP.w #48 : BCS .front_16
  CMP.b $02 : BCS .front_16
    ; |dx| > |dy| within 48 px -> face Side Left/Right toward Link!
    SEP #$20
    LDA.b $1A : LSR #4 : AND.b #$01 : ORA.b #$02 : TAY
    LDA.b $01 : BPL .side_right
      LDA.b #$29
      PLB
      RTL
.side_right
    LDA.b #$69
    PLB
    RTL

.front_16
  SEP #$20
.front
  LDA.w $0DC0, X : AND.b #$03 : TAY
  LDA.b #$29
  PLB
  RTL
}

; Play a brief playful SFX2 reaction chime when Link talks to a Ranch NPC wearing
; Bunny Hood ($04), Wolf Mask ($03), or Deku Mask ($01). DBR=$00, preserves X.
WaywardNpc_MaskReactionChime:
{
  LDA.w $02B2
  CMP.b #!Wayward_BunnyMaskId : BEQ .chime_bunny
  CMP.b #!Wayward_WolfMaskId  : BEQ .chime_wolf
  CMP.b #!Wayward_DekuMaskId  : BEQ .chime_deku
  RTS
.chime_bunny
  LDA.b #$20 : STA.w $012F ; bright upbeat chime (SFX3.$20)
  RTS
.chime_wolf
  LDA.b #$30 : STA.w $012E ; startled cluck/bark reaction
  RTS
.chime_deku
  LDA.b #$2A : STA.w $012E ; cheerful wooden chirp
  RTS
}

; Post-reveal solicited talk & mask reaction for $3D Sub $01 Powdered-Cucco Malon
; (called from RanchGirl_TeachSong once SprTimerA == 0 & Ocarina already owned).
; Preserves X and caller DBR.
WaywardNpc_PowderMalonPostReveal_Long:
{
  PHB
  PEA.w $0000 : PLB : PLB
  SEP #$30
  LDA.w SprTimerA, X : BNE .done
  LDA.w SprMiscD, X  : BNE .done
  LDA.b $10 : CMP.b #$0E : BEQ .done
  LDA.l $7EF34C : CMP.b #$01 : BCC .done ; wait until initial Ocarina gift finishes
  LDA.w $02B2 : CMP.b #!Wayward_HorseMaskId : BEQ .done

  LDA.l $7EF37A : AND.b #!Crystal_D5_GlaciaEstate : BNE .post_d5
    ; Pre-D5: curse reminder ($010E)
    LDY.b #$01 : LDA.b #$0E
    JSL Sprite_ShowSolicitedMessageIfPlayerFacing : BCC .done
      JSL WaywardQuest_OnTalkMalon
      JSR WaywardNpc_MaskReactionChime
      BRA .done

.post_d5
  ; Post-D5: Toto Ranch fresh milk sale offer ($0187 -> SprMiscD = 2)
  LDY.b #$01 : LDA.b #$87
  JSL Sprite_ShowSolicitedMessageIfPlayerFacing : BCC .done
    JSL WaywardQuest_OnTalkMalon
    JSR WaywardNpc_MaskReactionChime
    LDA.b #$02 : STA.w SprMiscD, X
.done
  PLB
  RTL
}

; Helper (DBR=$00, M=8, X=8): Carry set if 10 <= TimeState.Hours <= 19 (midday shift).
RanchIndoor_IsMidday:
{
  LDA.l TimeState.Hours
  CMP.b #10 : BCC .no
  CMP.b #20 : BCS .no
    SEC : RTS
.no
  CLC : RTS
}

; Helper (DBR=$00, M=8, X=8): Carry set if Night (20:00..05:59).
RanchIndoor_IsNight:
{
  LDA.l TimeState.Hours
  CMP.b #20 : BCS .yes
  CMP.b #6  : BCC .yes
    CLC : RTS
.yes
  SEC : RTS
}

; Helper (DBR=$00, M=8, X=8): Carry set if a live Powdered Malon ($3D Sub != $00; $01=normal Cucco, $02=pot Cucco) is in the room.
RanchIndoor_HasPowderedMalon:
{
  LDY.b #$0F
.loop
  LDA.w SprState, Y : BEQ .next
  LDA.w SprType, Y : CMP.b #$3D : BNE .next
  LDA.w SprSubtype, Y : BEQ .next
    SEC : RTS
.next
  DEY : BPL .loop
  CLC : RTS
}

; Filter indoor Room $0101 (Farmhouse) & Room $0108 (Chicken House) placements on room entry so:
;   - Malon ($01) never spoils her Cucco curse (despawns if uncured) and ONLY appears indoors
;     in Room $0101 Farmhouse at Night (20..05) — daytime she is outside (OW $00 06..09, $23 10..16, $11 17..19)!
;   - Talon ($10 in $0101) & RanchHand ($12 in $0108) yield indoors during their 10..19 cured OW $00 shift.
; Out: Carry set if despawned (SprState,X cleared), Carry clear to keep. Preserves X, caller DBR.
RanchIndoor_FilterPrep_Long:
{
  PHB
  PEA.w $0000 : PLB : PLB
  SEP #$30
  REP #$20
  LDA.b $A0
  CMP.w #$0101 : BEQ .ranch_room
  CMP.w #$0108 : BEQ .ranch_room
  SEP #$20
  BRA .keep

.ranch_room
  SEP #$20
  LDA.w SprSubtype, X
  CMP.b #!Sub_Wayward_MalonMarket : BEQ .chk_malon
  CMP.b #!Sub_Wayward_Talon       : BEQ .chk_outdoor_shift
  CMP.b #!Sub_Wayward_RanchHand   : BEQ .chk_outdoor_shift
  BRA .keep

.chk_malon
  LDA.l SideQuestProg2 : AND.b #!SideQuest2_RanchGirl : BEQ .despawn
  JSR RanchIndoor_IsNight : BCC .despawn
  JSR RanchIndoor_HasPowderedMalon : BCS .despawn
  BRA .keep

.chk_outdoor_shift
  LDA.l SideQuestProg2 : AND.b #!SideQuest2_RanchGirl : BEQ .keep
  JSR RanchIndoor_IsMidday : BCS .despawn

.keep
  PLB
  CLC
  RTL

.despawn
  STZ.w SprState, X
  PLB
  SEC
  RTL
}

; Deduplicated Room $0101 (Farmhouse) & Room $0108 (Chicken House) indoor fallback spawner ($10 == $07).
; Honors Yaze / staged ROM placements (zero duplicates via subtype check) while keeping
; Ranch interiors lively even on unpatched base ROMs. Preserves A, X, Y, P, DBR.
;   - Room $0101 South-Right Farmhouse Quad ($3F: X >= $0300 && Y >= $2100):
;       Talon ($10) @(25,22) when uncured or off-midday (20..09);
;       Malon ($01) @(22,22) ONLY when cured AND Night (20..05) AND no live $3D.$01.
;     (Leaves Left Milk Shed $3E uncluttered & never touches North Back Room Y < $2100 where
;      the cursed Cucco pot (23,4) lives!)
;   - Room $0108 Main Chicken House Quad (X < $1100):
;       Ranch Dairy Hand ($12) @(5,24) = ($1050,$2180) facing right when uncured or off-midday (20..09).
RanchIndoor_Tick_Long:
{
  PHP : PHB : REP #$30 : PHA : PHX : PHY
  REP #$20
  LDA.b $A0
  CMP.w #$0101 : BEQ .room_101
  CMP.w #$0108 : BEQ .room_108
  SEP #$30
  JMP .exit

.room_108
  SEP #$30
  PEA.w $0000 : PLB : PLB
  ; Main Chicken House quad only (X < $1100; skip east bombable vault X >= $1100)
  LDA.b $23 : CMP.b #$11 : BCC +
    JMP .exit
  +
  LDA.l SideQuestProg2 : AND.b #!SideQuest2_RanchGirl : BEQ .do_r108_hand
  JSR RanchIndoor_IsMidday : BCC .do_r108_hand
    JMP .exit
.do_r108_hand
  LDA.b #!Sub_Wayward_RanchHand : STA.b $09
  LDA.b #$50 : STA.b $0A : LDA.b #$10 : STA.b $0B
  LDA.b #$80 : STA.b $0C : LDA.b #$21 : STA.b $0D
  LDA.b #$01 : STA.b $0E ; face right toward dining table & Cuccos
  JSR RanchIndoor_EnsureSubtype
  JMP .exit

.room_101
  SEP #$30
  PEA.w $0000 : PLB : PLB
  ; Only South-Right Farmhouse Quad ($3F): LinkX >= $0300 AND LinkY >= $2100.
  ; Leaves Left Wing Milk Shed ($3E, X < $0300) open & Back Room (Y < $2100) for cursed Cucco!
  LDA.b $23 : CMP.b #$03 : BCC .exit
  LDA.b $21 : CMP.b #$21 : BCC .exit

  ; Talon ($10) at tile (25,22) = ($0390, $2160) when uncured or non-midday
  LDA.l SideQuestProg2 : AND.b #!SideQuest2_RanchGirl : BEQ .do_talon
  JSR RanchIndoor_IsMidday : BCS .exit
.do_talon
  LDA.b #!Sub_Wayward_Talon : STA.b $09
  LDA.b #$90 : STA.b $0A : LDA.b #$03 : STA.b $0B
  LDA.b #$60 : STA.b $0C : LDA.b #$21 : STA.b $0D
  STZ.b $0E
  JSR RanchIndoor_EnsureSubtype

  ; Malon ($01) at tile (22,22) = ($0360, $2160) ONLY when cured AND Night (20..05) AND no live $3D.$01
  LDA.l SideQuestProg2 : AND.b #!SideQuest2_RanchGirl : BEQ .exit
  JSR RanchIndoor_IsNight : BCC .exit
  JSR RanchIndoor_HasPowderedMalon : BCS .exit
  LDA.b #!Sub_Wayward_MalonMarket : STA.b $09
  LDA.b #$60 : STA.b $0A : LDA.b #$03 : STA.b $0B
  LDA.b #$60 : STA.b $0C : LDA.b #$21 : STA.b $0D
  STZ.b $0E
  JSR RanchIndoor_EnsureSubtype

.exit
  REP #$30
  PLY : PLX : PLA : PLB : PLP
  RTL
}

; In (DBR=$00, M=8, X=8): $09 = subtype, $0A/$0B = X, $0C/$0D = Y, $0E = initial facing (SprMiscA).
; Spawns Sprite_WaywardVillager if subtype is not already live in any slot.
RanchIndoor_EnsureSubtype:
{
  LDY.b #$0F
.find
  LDA.w SprState, Y : BEQ .next
  LDA.w SprType, Y : CMP.b #Sprite_WaywardVillager : BNE .next
  LDA.w SprSubtype, Y : CMP.b $09 : BEQ .already
.next
  DEY : BPL .find

  LDA.b #Sprite_WaywardVillager
  JSL Sprite_SpawnDynamically : BMI .already
  LDA.b $09 : STA.w SprSubtype, Y
  TAX
  LDA.l WaywardRoster_OamCountLut, X : STA.b $00
  LDA.w $0E40, Y : AND.b #$E0 : ORA.b $00 : STA.w $0E40, Y
  LDA.b $0A : STA.w SprX, Y
  LDA.b $0B : STA.w SprXH, Y
  LDA.b $0C : STA.w SprY, Y
  LDA.b $0D : STA.w SprYH, Y
  LDA.b $0E : STA.w SprMiscA, Y
  LDA.b #$00
  STA.w SprFloor, Y
  STA.w SprFrame, Y
  STA.w $0DC0, Y
  STA.w SprMiscD, Y
  STA.w SprTimerA, Y
  LDA.b #!WaywardPack_RanchMc
  JSL WaywardNpc_EnsurePack
.already
  RTS
}

; Generic data-driven Trading Quest NPC handler (WaywardRoster_TradeReqLut/TradeMsgTable).
; Preserves X. Out: Carry set if subtype has trade_step >= 0.
WaywardQuest_HandleTradeNpcLocal:
{
  LDA.w SprSubtype, X
  CMP.b #WaywardRoster_MaxSubtype : BCS .no_trade
    PHX : TAX
    LDA.l WaywardRoster_TradeReqLut, X
    PLX
    CMP.b #WaywardRoster_TradeNone : BNE .has_req
.no_trade
  CLC
  RTS

.has_req
  STA.b $04
  LDA.w SprMiscD, X : CMP.b #$02 : BNE .not_pending
  LDA.b $10 : CMP.b #$0E : BEQ .handled
    STZ.w SprMiscD, X
if !WAYWARD_TRADING_HOOKS == 1
    LDA.b $04
    JSL TradingQuest_TryTrade_Long
    BCC .handled
      LDA.b #$29 : STA.w $012F ; SFX3.$29 trade fanfare!
      LDA.b #$04 ; thanks_msg (+4)
      JSR WaywardRoster_ShowUncondMsg
endif
    BRA .handled

.not_pending
  JSR WaywardNpc_TalkGate : BCC .handled ; no A press or riding Epona
if !WAYWARD_TRADING_HOOKS == 1
  LDA.b $04
  JSL TradingQuest_CheckNpcStage_Long
  BEQ .show_pre
  CMP.b #$01 : BEQ .show_offer
    LDA.b #$06 ; post_msg (+6)
    JSR WaywardRoster_ShowSolicitedMsg
    BRA .handled
.show_offer
  LDA.b #$02 ; offer_msg (+2)
  JSR WaywardRoster_ShowSolicitedMsg
  BCC .handled
    LDA.b #$02 : STA.w SprMiscD, X
    BRA .handled
endif
.show_pre
  LDA.b #$00 ; pre_msg (+0)
  JSR WaywardRoster_ShowSolicitedMsg
.handled
  SEC
  RTS
}

; Subtle MC NPC pose updater: faces Side L/R or Front toward nearby Link (< 56 px).
WaywardNpc_FaceLinkIfNear:
{
  ; Read LinkX - SprX in 16-bit -> $00 (signed), |dx| -> $02
  LDA.w SprXH, X : XBA : LDA.w SprX, X
  REP #$20
  STA.b $00
  LDA.b $22 : SEC : SBC.b $00 : STA.b $00
  BPL + : EOR.w #$FFFF : INC A : +
  STA.b $02
  CMP.w #56
  SEP #$20
  BCS .far

  LDA.w SprYH, X : XBA : LDA.w SprY, X
  REP #$20
  STA.b $04
  LDA.b $20 : SEC : SBC.b $04
  BPL + : EOR.w #$FFFF : INC A : +
  CMP.w #56
  BCS .far_16
  CMP.b $02 : BCS .face_front_16
    ; |dx| > |dy| -> face Side toward Link
    SEP #$20
    LDA.b #$01 : STA.w $0DC0, X
    LDA.b $01 : BPL .face_right
      STZ.w SprMiscA, X
      RTS
.face_right
    LDA.b #$01 : STA.w SprMiscA, X
    RTS

.face_front_16
.far_16
  SEP #$20
.far
  STZ.w $0DC0, X
  STZ.w SprMiscA, X
  RTS
}

; Long main dispatch (DBR = $00 so Low WRAM .w accesses work identically to Bank $34).
; Solid body, then the subtype's AI/talk. Villagers wider than 16 px (roster
; size_px -> WaywardRoster_BodyHalfLut) block and talk from the body point
; nearest Link: the anchor moves there for this frame only and is put back after.
Sprite_WaywardVillager_Main_Long:
{
  ; Execute Bank $6B Wayward AI/talk logic via FastROM mirror ($EB: 6 mc vs 8 mc; DBR=$00).
  JML .fast_entry|$800000
.fast_entry
  PHB
  PEA.w $0000 : PLB : PLB

  ; Malon's cart moves first, so the body below is where she is this frame.
  LDA.w SprSubtype, X : CMP.b #!Sub_Wayward_MalonDriver : BNE +
    JSR WaywardSub_MalonDriver_Drive
  +
  JSR WaywardNpc_BodyHalf : BEQ .narrow
    TAY
    LDA.w SprX, X  : PHA
    LDA.w SprXH, X : PHA
    LDA.w SprY, X  : PHA
    LDA.w SprYH, X : PHA
    TYA
    JSR WaywardNpc_NearestBodyPoint
    JSL Sprite_Get_16_bit_Coords      ; hitbox 00 (barrier) reads $0FD8/$0FDA
    JSR WaywardNpc_Solid
    JSR WaywardNpc_RunSubtype
    PLA : STA.w SprYH, X
    PLA : STA.w SprY, X
    PLA : STA.w SprXH, X
    PLA : STA.w SprX, X
    JSL Sprite_Get_16_bit_Coords
    PLB
    RTL
.narrow
  JSR WaywardNpc_Solid
  JSR WaywardNpc_RunSubtype
  PLB
  RTL
}

; Out: A = body half-width beyond 16 px from WaywardRoster_BodyHalfLut, Z set
; when the villager is 16 px wide. Preserves X, Y.
WaywardNpc_BodyHalf:
{
  LDA.w SprSubtype, X : CMP.b #WaywardRoster_MaxSubtype : BCS .narrow
  PHX : TAX
  LDA.l WaywardRoster_BodyHalfLut, X
  PLX
  CMP.b #$00
  RTS
.narrow
  LDA.b #$00
  RTS
}

; In: A = body half-width W (1..16). Moves the anchor to the body point nearest
; Link: SprX = clamp(LinkX, SprX - W, SprX + W). The 48 px carts (W = 16) also
; rise 8 px above the wheels: SprY = clamp(LinkY, SprY - 8, SprY).
; World coordinates are < $8000, so unsigned compares order them. Uses $04-$07.
WaywardNpc_NearestBodyPoint:
{
  STA.b $04 : STZ.b $05
  LDA.w SprXH, X : XBA : LDA.w SprX, X
  REP #$21                            ; M=16, C=0
  ADC.b $04 : STA.b $06               ; right end
  SBC.b $04 : SBC.b $04 : INC A       ; left end (C=0 after the ADC: SBC takes 1 more)
  CMP.b $22 : BCS +                   ; left end >= LinkX -> left end
    LDA.b $22 : CMP.b $06 : BCC +     ; LinkX < right end -> LinkX
      LDA.b $06
  +
  SEP #$20
  STA.w SprX, X : XBA : STA.w SprXH, X

  LDA.b $04 : CMP.b #$10 : BCC .done
  LDA.w SprYH, X : XBA : LDA.w SprY, X
  REP #$20
  CMP.b $20 : BCC .y_done             ; Link level with or below the wheels: keep
  SBC.w #$0008 : CMP.b $20 : BCS +    ; top of the cart box >= LinkY -> top
    LDA.b $20
  +
  SEP #$20
  STA.w SprY, X : XBA : STA.w SprYH, X
.y_done
  SEP #$20
.done
  RTS
}

; Solid body. No barrier while Link rides Epona. If Link already stood inside the
; 16x16 barrier box when this frame began (the villager spawned on him at an hour
; change, or he dismounted on it), he is let through: the vanilla barrier puts him
; back at $0FC2/$0FC4 on overlap, which would pin him there every frame.
WaywardNpc_Solid:
{
  LDA.w $02B2 : CMP.b #!Wayward_HorseMaskId : BEQ .done
  ; Hitbox 0 window used by $1EF4F3 (SprHeight = 0): dx in [-11, 11], dy in [-16, 7]
  LDA.w SprXH, X : XBA : LDA.w SprX, X
  REP #$20
  STA.b $00
  LDA.w $0FC2 : SEC : SBC.b $00 : CLC : ADC.w #$000B : CMP.w #$0017 : BCS .block
  SEP #$20
  LDA.w SprYH, X : XBA : LDA.w SprY, X
  REP #$20
  STA.b $00
  LDA.w $0FC4 : SEC : SBC.b $00 : CLC : ADC.w #$0010 : CMP.w #$0018 : BCC .inside
.block
  SEP #$20
  JSL Sprite_PlayerCantPassThrough
  RTS
.inside
  SEP #$20
.done
  RTS
}

; Subtype AI/talk jump table (subtypes past the table, and unassigned ones, run the Wise Elder).
WaywardNpc_RunSubtype:
{
  LDA.w SprSubtype, X : CMP.b #WaywardRoster_MaxSubtype : BCC +
    LDA.b #!Sub_Wayward_WiseElder
  +
  PHX
  ASL A : TAX
  REP #$20
  LDA.l .handlers, X : STA.b $00
  SEP #$20
  PLX
  JMP ($0000)

.handlers
  dw WaywardSub_MilkCart_Main    ; $00
  dw WaywardSub_MalonMarket_Main ; $01
  dw WaywardSub_Peddler_Main     ; $02
  dw WaywardSub_Postman_Main     ; $03
  dw WaywardSub_Carpenter_Main   ; $04
  dw WaywardSub_Elder_Main       ; $05
  dw WaywardSub_Anju_Main        ; $06
  dw WaywardSub_Elder_Main       ; $07
  dw WaywardSub_Elder_Main       ; $08
  dw WaywardSub_Elder_Main       ; $09
  dw WaywardSub_Elder_Main       ; $0A
  dw WaywardSub_Granny_Main      ; $0B
  dw WaywardSub_Elder_Main       ; $0C
  dw WaywardSub_Elder_Main       ; $0D
  dw WaywardSub_Elder_Main       ; $0E
  dw WaywardSub_Elder_Main       ; $0F
  dw WaywardSub_Talon_Main       ; $10
  dw WaywardSub_McElder_Main     ; $11
  dw WaywardSub_RanchHand_Main   ; $12
  dw WaywardSub_MalonMarket_Main ; $13 driver: drove above, talks as Malon
.handlers_end
  assert .handlers_end-.handlers == WaywardRoster_MaxSubtype*2, "Wayward subtype jump table out of step with the roster"
}

WaywardSub_Talon_Main:
{
  JSR WaywardNpc_FaceLinkIfNear
  JSR WaywardQuest_HandleTradeNpcLocal
  RTS
}

WaywardSub_RanchHand_Main:
{
  ; Gentle work step during Day (06:00-17:59), quiet watch at Night (18:00-05:59)
  LDA.l TimeState.Hours
  CMP.b #$12 : BCS .night_pose
  CMP.b #$06 : BCC .night_pose
    LDA.b $1A : LSR #5 : AND.b #$01 : STA.w SprFrame, X
    BRA .face
.night_pose
  STZ.w SprFrame, X
.face
  JSR WaywardNpc_FaceLinkIfNear
  LDA.w $02B2 : CMP.b #!Wayward_HorseMaskId : BEQ .done
  ; Cucco Roundup -> Bunny Hood (Sprites/NPCs/ranch_cucco_roundup.asm)
  JSL CuccoRoundup_RanchHandTalk : BCS .done
  ; Ranch hint, day and night (msg $025B, scawful 2026-12-01 pick A)
  LDY.b #$02 : LDA.b #$5B
  JSL Sprite_ShowSolicitedMessageIfPlayerFacing : BCC .done
    JSR WaywardNpc_MaskReactionChime
.done
  RTS
}

WaywardSub_McElder_Main:
{
  LDA.b $1A : LSR #5 : AND.b #$01 : STA.w SprFrame, X
  JSR WaywardNpc_FaceLinkIfNear
  JSR WaywardQuest_HandleTradeNpcLocal
  RTS
}

WaywardSub_MilkCart_Main:
{
  LDA.b $8A : CMP.b #$11 : BEQ .road_tempo
    LDA.b $1A : LSR #5 : AND.b #$01 : STA.w SprFrame, X
    BRA .anim_done
.road_tempo
  LDA.b $1A : LSR #4 : AND.b #$01 : STA.w SprFrame, X
.anim_done

  LDA.w SprTimerA, X : BEQ .check_pet
    DEC A : STA.w SprTimerA, X
    RTS

.check_pet
  JSR WaywardNpc_TalkGate : BCC .done ; A newly pressed, not riding Epona
  LDA.w $02E4 : ORA.b $5D : BNE .done

  LDA.w SprXH, X : XBA : LDA.w SprX, X
  REP #$20
  SEC : SBC.b $22
  BPL + : EOR.w #$FFFF : INC A : +
  CMP.w #18                 ; SprX is the body point nearest Link (+-16): 34 px from centre
  SEP #$20
  BCS .done

  LDA.w SprYH, X : XBA : LDA.w SprY, X
  REP #$20
  SEC : SBC.b $20
  BPL + : EOR.w #$FFFF : INC A : +
  CMP.w #26
  SEP #$20
  BCS .done

  ; Only when Link faces the cart (vanilla solicited-message rule, $05E1C8), so
  ; a press meant for Malon beside it is not eaten by the pet.
  JSL Sprite_DirectionToFacePlayer
  PHX : TYX
  LDA.l .link_faces, X                ; Link facing ($2F) that looks at the cart
  PLX
  CMP.b $2F : BNE .done

  LDA.b #$80 : TRB.b $F6
  LDA.b #$20 : STA.w $012F ; SFX3.$20 soft chime
  JSR WaywardNpc_MaskReactionChime
  LDA.w SprFrame, X : EOR.b #$01 : STA.w SprFrame, X
  LDA.b #$1E : STA.w SprTimerA, X
.done
  RTS

.link_faces                           ; = Sprite_ShowSolicitedMessage .direction ($05E1A3)
  db $04, $06, $00, $02
}

; Malon driving the milk cart (OW $11 road leg). She drives back and forth on the
; straight road east of the bridge (cart footprint SX-16..SX+31 stays on road
; tiles x $370..$3D7), H-flips at each end and rests there: long at the west
; rest point by the bridge, short at the east turn (SprTimerB). She parks
; (frame A, horse standing) while resting or while Link is within 64 x 48 px,
; so she never drives into him and her talk always meets a parked cart.
; Trot cycle A,B,A,C only while moving (8 frames per step; computed without a
; table because DBR = $00 here). Movement only: Sprite_WaywardVillager_Main_Long
; runs this before the solid body, then her talk is the standing Malon's (milk sale +
; Postman parcel delivery) through the subtype table.
!MalonDriver_WestX = $0380 ; rest point: cart tail just clears the bridge (x >= $0370)
!MalonDriver_EastX = $03B8 ; turn before the road bends north (cart front <= $03D8)
!MalonDriver_Speed = $06   ; 6/16 px per frame (Sprite_MoveHoriz)
WaywardSub_MalonDriver_Drive:
{
  ; Link near? |SprX - $22| < 64 && |SprY - $20| < 48 -> park.
  LDA.w SprXH, X : XBA : LDA.w SprX, X
  REP #$20
  SEC : SBC.b $22
  BPL + : EOR.w #$FFFF : INC A : +
  CMP.w #$0040
  SEP #$20
  BCS .drive_check
  LDA.w SprYH, X : XBA : LDA.w SprY, X
  REP #$20
  SEC : SBC.b $20
  BPL + : EOR.w #$FFFF : INC A : +
  CMP.w #$0030
  SEP #$20
  BCC .park
.drive_check
  LDA.w SprTimerB, X : BNE .park

  ; Drive one step toward the facing (SprMiscA bit 0: 0 = west, 1 = east).
  LDA.w SprMiscA, X : LSR A
  LDA.b #!MalonDriver_Speed : BCS +
    EOR.b #$FF : INC A
  +
  STA.w SprXSpeed, X
  JSL Sprite_MoveHoriz

  LDA.w SprXH, X : XBA : LDA.w SprX, X
  REP #$20
  CMP.w #!MalonDriver_WestX : BCC .at_west
  CMP.w #!MalonDriver_EastX+1 : BCS .at_east
  SEP #$20

  LDA.b $1A : LSR #3 : AND.b #$03
  LSR A : BCC .gathered       ; A = step >> 1, C = step & 1
    INC A                     ; step 1 -> B (1), step 3 -> C (2)
    BRA .set_frame
.gathered
  LDA.b #$00                  ; steps 0, 2 -> A (0)
.set_frame
  STA.w SprFrame, X
  RTS

  ; Reached an end (A = 16-bit X): clamp, H-flip to face back down the road, rest.
.at_west
  LDA.w #!MalonDriver_WestX : LDY.b #$01 : BRA .turn
.at_east
  LDA.w #!MalonDriver_EastX : LDY.b #$00
.turn
  SEP #$20
  STA.w SprX, X : XBA : STA.w SprXH, X
  TYA : STA.w SprMiscA, X
  LDA.b #$50 : CPY.b #$01 : BNE + : LDA.b #$FF : +
  STA.w SprTimerB, X
.park
  STZ.w SprFrame, X
  RTS
}

WaywardSub_MalonMarket_Main:
{
  LDA.w SprMiscD, X : CMP.b #$02 : BNE .not_selling
  LDA.b $10 : CMP.b #$0E : BEQ .animate
    STZ.w SprMiscD, X
    JSL RanchGirl_SellMilk_Long
    BRA .animate

.not_selling
  LDA.b #!WMsg_MilkOffer : JSR WaywardQuest_ShowSolicitedIdx : BCC .animate
    JSL WaywardQuest_OnTalkMalon
    JSR WaywardNpc_MaskReactionChime
    LDA.b #$02 : STA.w SprMiscD, X

.animate
  ; Indoors (Room $101 Farmhouse): turn smoothly to face nearby Link on L/R;
  ; Outdoors (OW $23/$11): keep existing front wave rhythm cleanly!
  LDA.b $1B : BEQ .outdoor_anim
    JSR WaywardNpc_FaceLinkIfNear
    LDA.w $0DC0, X : BEQ .outdoor_anim
      LDA.b $1A : LSR #4 : AND.b #$01 : ORA.b #$02 : STA.w $0DC0, X
      RTS
.outdoor_anim
  LDA.w SprXH, X : XBA : LDA.w SprX, X
  REP #$20
  SEC : SBC.b $22
  BPL + : EOR.w #$FFFF : INC A : +
  CMP.w #48
  SEP #$20
  BCS .idle_rhythm
    LDA.b $1A : LSR #4 : AND.b #$01 : STA.w $0DC0, X
    RTS
.idle_rhythm
  LDA.b $1A : LSR #5 : AND.b #$01 : STA.w $0DC0, X
  RTS
}

WaywardSub_Peddler_Main:
{
  LDA.b $1A : LSR #5 : AND.b #$01 : STA.w SprFrame, X
  LDA.w SprMiscD, X : CMP.b #$02 : BNE .not_buying
  LDA.b $10 : CMP.b #$0E : BNE .resolve_buy
    RTS
.resolve_buy
    STZ.w SprMiscD, X
    LDA.w $1CE8 : BNE .declined
    REP #$20
    LDA.l $7EF360 : CMP.w #$001E
    SEP #$20
    BCC .too_poor
      REP #$20
      LDA.l $7EF360 : SEC : SBC.w #$001E : STA.l $7EF360
      SEP #$20
      LDA.l BombRefill  : CLC : ADC.b #$05 : STA.l BombRefill
      LDA.l ArrowRefill : CLC : ADC.b #$0A : STA.l ArrowRefill
      LDA.b #$1B : STA.w $012F
      LDA.b #!WMsg_PeddlerThanks : JMP WaywardQuest_ShowUncondIdx
.too_poor
    LDA.b #!WMsg_PeddlerPoor : JMP WaywardQuest_ShowUncondIdx
.declined
    LDA.b #!WMsg_PeddlerDecline : JMP WaywardQuest_ShowUncondIdx

.not_buying
  LDA.l WaywardQuestFlags : AND.b #!WaywardQuest_PeddlerMet : BNE .offer_pack
  LDA.l Crystals : AND.b #!Crystal_D6_GoronMines : BNE .offer_pack
  LDA.b $8A
  CMP.b #$0A : BEQ .do_hint
  CMP.b #$12 : BNE .offer_pack
.do_hint
  LDA.b #!WMsg_PeddlerHint : JSR WaywardQuest_ShowSolicitedIdx : BCC .done
    LDA.l WaywardQuestFlags : ORA.b #!WaywardQuest_PeddlerMet : STA.l WaywardQuestFlags
    LDA.b #$20 : STA.w $012F
    RTS

.offer_pack
  LDA.b #!WMsg_PeddlerOffer : JSR WaywardQuest_ShowSolicitedIdx : BCC .done
    LDA.l WaywardQuestFlags : ORA.b #!WaywardQuest_PeddlerMet : STA.l WaywardQuestFlags
    LDA.b #$02 : STA.w SprMiscD, X
.done
  RTS
}

WaywardSub_Postman_Main:
{
  LDA.b $8A
  CMP.b #$11 : BEQ .fast_jog
  CMP.b #$1A : BEQ .fast_jog
    LDA.b $1A : LSR #4 : AND.b #$01 : STA.w SprFrame, X
    BRA .check_talk
.fast_jog
  LDA.b $1A : LSR #3 : AND.b #$01 : STA.w SprFrame, X

.check_talk
  LDA.l WaywardQuestFlags
  AND.b #!WaywardQuest_PostDone : BNE .state_done
  LDA.l WaywardQuestFlags
  AND.b #!WaywardQuest_PostDeliv : BNE .state_reward
  LDA.l WaywardQuestFlags
  AND.b #!WaywardQuest_PostStart : BNE .state_remind

  LDA.b #!WMsg_PostStart : JSR WaywardQuest_ShowSolicitedIdx : BCC .done
    LDA.l WaywardQuestFlags : ORA.b #!WaywardQuest_PostStart : STA.l WaywardQuestFlags
    LDA.b #$20 : STA.w $012F
    RTS

.state_remind
  LDA.b #!WMsg_PostRemind : JMP WaywardQuest_ShowSolicitedIdx

.state_reward
  LDA.b #!WMsg_PostReward : JSR WaywardQuest_ShowSolicitedIdx : BCC .done
    LDA.l WaywardQuestFlags : ORA.b #!WaywardQuest_PostDone : STA.l WaywardQuestFlags
    JSR WaywardQuest_Add50Rupees
    LDA.b #$1B : STA.w $012F
    RTS

.state_done
  LDA.b #!WMsg_PostDone : JSR WaywardQuest_ShowSolicitedIdx
.done
  RTS
}

WaywardSub_Carpenter_Main:
{
  LDA.w SprTimerA, X : BEQ .norm_anim
    DEC A : STA.w SprTimerA, X
    LDA.b $1A : LSR #3 : AND.b #$01 : STA.w SprFrame, X
    BRA .check_talk
.norm_anim
  LDA.b $1A : LSR #4 : AND.b #$01 : STA.w SprFrame, X

.check_talk
  LDA.l WaywardQuestFlags : AND.b #!WaywardQuest_CarpDone : BNE .state_done

  LDA.l Hammer : BEQ .need_hammer
    LDA.b #!WMsg_CarpReward : JSR WaywardQuest_ShowSolicitedIdx : BCC .done
      LDA.l WaywardQuestFlags : ORA.b #!WaywardQuest_CarpDone : STA.l WaywardQuestFlags
      JSR WaywardQuest_Add50Rupees
      LDA.b #$1B : STA.w $012F
      LDA.b #$3C : STA.w SprTimerA, X
      RTS

.need_hammer
  LDA.b #!WMsg_CarpNeedHammer : JSR WaywardQuest_ShowSolicitedIdx
  RTS

.state_done
  LDA.b #!WMsg_CarpDone : JSR WaywardQuest_ShowSolicitedIdx
.done
  RTS
}

WaywardSub_Anju_Main:
{
  JSR WaywardQuest_SyncVisit

  LDA.w SprTimerA, X : BEQ .scan_cuccos
    DEC A : STA.w SprTimerA, X

.scan_cuccos
  LDA.l WaywardQuestFlags : AND.b #!WaywardQuest_AnjuDone : BEQ .do_scan
    JMP .anim_and_talk
.do_scan
  LDY.b #$0F
.cucco_loop
  LDA.w SprState, Y
  CMP.b #$09 : BEQ .state_ok
  CMP.b #$0A : BNE .skip_cucco
.state_ok
  LDA.w SprType, Y : CMP.b #$0B : BNE .skip_cucco

  TYA : AND.b #$07 : PHX : TAX
  LDA.l .bit_tbl, X : STA.b $00
  PLX
  CPY.b #$08 : BCS .chk_hi
    LDA.l WaywardQuest_AnjuMaskLo : AND.b $00 : BNE .skip_cucco
    BRA .chk_dist
.chk_hi
  LDA.l WaywardQuest_AnjuMaskHi : AND.b $00 : BEQ .chk_dist
.skip_cucco
  JMP .next_cucco

.chk_dist
  LDA.w SprXH, Y : XBA : LDA.w SprX, Y
  STA.b $02 : XBA : STA.b $03
  LDA.w SprXH, X : XBA : LDA.w SprX, X
  REP #$20
  SEC : SBC.b $02
  BPL + : EOR.w #$FFFF : INC A : +
  CMP.w #48
  SEP #$20
  BCS .next_cucco

  LDA.w SprYH, Y : XBA : LDA.w SprY, Y
  STA.b $02 : XBA : STA.b $03
  LDA.w SprYH, X : XBA : LDA.w SprY, X
  REP #$20
  SEC : SBC.b $02
  BPL + : EOR.w #$FFFF : INC A : +
  CMP.w #48
  SEP #$20
  BCS .next_cucco

  CPY.b #$08 : BCS .set_hi
    LDA.l WaywardQuest_AnjuMaskLo : ORA.b $00 : STA.l WaywardQuest_AnjuMaskLo
    BRA .inc_cnt
.set_hi
  LDA.l WaywardQuest_AnjuMaskHi : ORA.b $00 : STA.l WaywardQuest_AnjuMaskHi
.inc_cnt
  LDA.b #$3C : STA.w SprTimerA, X
  LDA.l WaywardQuest_AnjuCount : INC A : STA.l WaywardQuest_AnjuCount
  CMP.b #$03 : BCS .roundup_done
    LDA.b #$1B : STA.w $012F
    BRA .next_cucco

.roundup_done
  LDA.l WaywardQuestFlags : ORA.b #!WaywardQuest_AnjuDone : STA.l WaywardQuestFlags
  JSR WaywardQuest_Add50Rupees
  LDA.b #$29 : STA.w $012F
  LDA.b #!WMsg_AnjuReward : JSR WaywardQuest_ShowUncondIdx
  BRA .anim_and_talk

.next_cucco
  DEY : BMI .anim_and_talk
  JMP .cucco_loop

.anim_and_talk
  LDA.w SprTimerA, X : BNE .wave_fast
  LDA.l WaywardQuestFlags : AND.b #!WaywardQuest_AnjuDone : BNE .wave_gentle
    STZ.w $0DC0, X
    BRA .check_talk
.wave_fast
  LDA.b $1A : LSR #3 : AND.b #$01 : STA.w $0DC0, X
  BRA .check_talk
.wave_gentle
  LDA.b $1A : LSR #5 : AND.b #$01 : STA.w $0DC0, X

.check_talk
  LDA.l WaywardQuestFlags : AND.b #!WaywardQuest_AnjuDone : BNE .talk_done
    LDA.b #!WMsg_AnjuAsk : JSR WaywardQuest_ShowSolicitedIdx : BCC .done
      LDA.b #$20 : STA.w SprTimerA, X
      RTS
.talk_done
  LDA.b #!WMsg_AnjuDone : JSR WaywardQuest_ShowSolicitedIdx
.done
  RTS

.bit_tbl
  db $01, $02, $04, $08, $10, $20, $40, $80
}

WaywardSub_Granny_Main:
{
  JSR WaywardQuest_SyncVisit
  STZ.w SprFrame, X

  JSR WaywardNpc_TalkGate : BCC .done   ; no A press or riding Epona: nothing to do
  LDA.l WaywardQuest_GrannyFed : BNE .chat
  LDA.l CurrentHealth : CMP.l MaxHealth : BCS .chat
    LDA.b #!WMsg_GrannyHeal : JSR WaywardQuest_ShowSolicitedIdx : BCC .done
      LDA.b #$01 : STA.l WaywardQuest_GrannyFed
      LDA.l HeartRefill : CLC : ADC.b #$10 : STA.l HeartRefill
      LDA.b #$29 : STA.w $012F
      RTS
.chat
  ; Deku-cursed Link (Tail Pond): hint 1 of the cursed townsfolk chain.
  LDA.l DekuVillageQuestFlags : AND.b #!DekuVillage_Cursed : BEQ .warm_chat
    LDY.b #$02 : LDA.b #$4B
    JSL Sprite_ShowSolicitedMessageIfPlayerFacing
    RTS
.warm_chat
  LDA.b #!WMsg_GrannyChat : JSR WaywardQuest_ShowSolicitedIdx
.done
  RTS
}

WaywardSub_Elder_Main:
{
  LDA.b $1A : LSR #4 : AND.b #$01 : STA.w SprFrame, X
  LDA.b #!WMsg_ElderChat : JMP WaywardQuest_ShowSolicitedIdx
}

incsrc "Sprites/NPCs/ranch_cucco_roundup.asm"

WaywardMcCast_Bank6BEnd:
assert pc() <= $6BE400, "Wayward MC Cast Bank $6B slice exceeded $6BE3FF (Puffstool at $6BE400)"
print "Bank6B Wayward MC Cast End:       ", pc, " (", dec($6BE400-pc()), " B free in slice, used ", dec(WaywardMcCast_Bank6BEnd-WaywardMcCast_Bank6BStart), " B)"
pullpc

; ==============================================================================
; Bank $58 Tail ($58F800..$58FFFF): Pack 5 GFX
; Attract royal scenes own $58F000 and end near $58F7AE; the bank_overlap gate
; reports any growth into this slice.
; ==============================================================================
pushpc
org $58F800 ; @manifest-org-bank=$58
; Pack 5: Malon driving the milk cart (2,048 B = 16 x 16x16 blocks — trot frames A/B/C, 48x32)
WaywardMalonDriver_GfxStart:
  incbin "Data/graphics/npcs/wayward_malon_driver.4bpp"
WaywardMalonDriver_GfxEnd:
assert WaywardMalonDriver_GfxEnd-WaywardMalonDriver_GfxStart == $0800, "Malon driver GFX must be 2048 bytes"
assert (WaywardMalonDriver_GfxStart>>16) == ((WaywardMalonDriver_GfxEnd-1)>>16), "Malon driver DMA source crossed bank"
assert pc() == $590000, "Malon driver GFX must fill exactly $58F800-$58FFFF"
pullpc

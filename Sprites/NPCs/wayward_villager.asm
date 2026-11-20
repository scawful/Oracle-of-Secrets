; ==============================================================================
; Sprites/NPCs/wayward_villager.asm — Wayward Village <-> Loom Ranch Wave 1
; ==============================================================================
; Sprite_WaywardVillager ($30 — verified 0 OW / 0 UW unused vanilla slot)
; + $3C Ranch Girl MC Malon visual upgrade + WaywardTravel_Tick day/night
; traveling schedule engine + road-enemy thinning.
;
; All code, schedule tables, and 4BPP art (Data/graphics/npcs/wayward_wave1.4bpp,
; 2,048 bytes = 16 x 16x16 blocks) live in Bank $34 ($34B800-$34DFFF) —
; 0 bytes in Bank $2B, 0 bytes in Bank $30/$31, and only a 4-byte JML tail
; inside PunchGoron_NmiUpload (Bank $32).
;
; Wave 1 Subtypes (SprSubtype, X -> !Sub_Wayward_* in Sprites/registry.csv):
;   $00 (!Sub_Wayward_MilkCart)    : Horse & Lon Lon Milk Cart (48x32 = 6 x 16x16
;                                    OAM, 2 animated frames, H-flippable L/R).
;   $01 (!Sub_Wayward_MalonMarket) : Traveling Malon (16x24 = 1x 16x16 + 2x 8x8
;                                    OAM, 4 poses, H-flippable L/R); reuses
;                                    RanchGirl_SellMilk_Long (30r milk) with
;                                    zero unauthorized canon text.
;   (Waves 2 & 3 plug directly into the subtype dispatch tables below!)
;
; Direct Visual Upgrade (0 new sprite IDs):
;   $3C Ranch Girl (Sprites/NPCs/ranch_girl.asm): calls WaywardNpc_EnsureAndDrawMalon
;   instead of vanilla SpriteDraw_RaceGameLady, preserving 100% of her curse,
;   Ocarina, Epona's Song, and milk-sale state machine.
;
; Palette: Universal LW SP4 (ROM $1BD272, OAM attr $29 normal / $69 H-flip) —
;   ZERO CGRAM writes, automatic TimeState day/night tinting everywhere.
;
; VRAM: OBJ Page 1 Slot 1 ($5400-$57FF, CHR $40-$7F, 2,048 B) streamed in
;   8 VBlank stages (<= 256 B/frame) via WaywardNpc_NmiUpload.
;   Leaves Epona ($2D: Slot 0 $5000-$51FF & SP3[9..15]), Village Dog ($25: $9E),
;   Running Man ($74: $C2), Bottle Vendor/Sweeping Lady ($BD), Magic Bean ($A4-$A8),
;   Deku Flower ($80/$82/$A0/$A2), Deku Baba ($84-$8E/$AA/$AC), Cuccos ($EA/$EC),
;   Richard Lady ($C0/$C2/$E0/$E2), and NightPoe ($EC/$EE) 100% untouched!
; ==============================================================================

!WAYWARD_NPC_NMI_UPLOAD = 1
!WAYWARD_NPC_DRAW_MALON = 1
!WAYWARD_TRAVEL_DEFINED = 1

; Fallback equates for standalone compiled test harnesses
if not(defined("WAYWARD_WRAM_DEFINED"))
  WaywardNpc_VramState    = $7F57EA
  WaywardNpc_LastArea     = $7F57EB
  WaywardNpc_LastInd      = $7F57EC
  WaywardTravel_LastArea  = $7F57ED
  WaywardTravel_LastInd   = $7F57EE
  WaywardTravel_LastHour  = $7F57EF
  WaywardTravel_LastFlags = $7F57F0
endif

if not(defined("Sub_Wayward_MilkCart"))
  !Sub_Wayward_MilkCart    = $00
endif
if not(defined("Sub_Wayward_MalonMarket"))
  !Sub_Wayward_MalonMarket = $01
endif

!Wayward_HorseMaskId = $09 ; Mounted Epona (!CurrentMask == $09 in Masks/horse_form.asm)

!SPRID              = Sprite_WaywardVillager
!NbrTiles           = 07  ; 8 OAM slots (6 x 16x16 Milk Cart + headroom; 3+1 Malon)
!Harmless           = 01
!HVelocity          = 00
!Health             = 00
!Damage             = 00
!DeathAnimation     = 01
!ImperviousAll      = 01
!SmallShadow        = 00
!Shadow             = 00  ; Handled per subtype (Milk Cart skips off-center shadow)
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

; Bump $3C Ranch Girl OAM slot budget $82 (3 slots) -> $84 (5 slots: 3 Malon + shadow + headroom)
assert read1($0DB080+$3C) == $82, "Vanilla Sprite $3C OAM count moved"
org $0DB080+$3C ; @hook module=Sprites name=RanchGirl_MalonOamSlots kind=data protected_size=1
  db $84

org $34B800 ; @manifest-org-bank=$34
if defined("Overworld_Bank34CodeEnd")
  assert Overworld_Bank34CodeEnd <= $34B800, "Overworld Bank $34 code overlapped Wayward Villager ($34B800)"
endif

WaywardVillager_CodeStart:

; ------------------------------------------------------------------------------
; Shared Bank $34 area-key helper.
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

; ------------------------------------------------------------------------------
; Ensure Wave 1 4BPP VRAM upload is armed for the current area/room.
; Preserves A, X, Y, P, DBR.
; ------------------------------------------------------------------------------
WaywardNpc_EnsureVram:
{
  PHP : PHB : PHK : PLB
  JSR WaywardNpc_EnsureVramLocal
  PLB : PLP
  RTL
}

WaywardNpc_EnsureVramLocal:
{
  PHP : PHA : PHY
  SEP #$30

  LDA.l WaywardNpc_VramState : BEQ .need
  JSR WaywardNpc_GetAreaKey
  CMP.l WaywardNpc_LastArea : BNE .need
  TYA : CMP.l WaywardNpc_LastInd : BNE .need
  BRA .done

.need
  JSR WaywardNpc_GetAreaKey
  STA.l WaywardNpc_LastArea
  TYA : STA.l WaywardNpc_LastInd
  LDA.b #$80 : STA.l WaywardNpc_VramState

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

; ==============================================================================
; Direct $3C Ranch Girl Visual Upgrade Entrypoint (called from ranch_girl.asm)
; Ensures Wave 1 VRAM is streamed and draws V2 MC Malon in Universal LW SP4.
; ==============================================================================
WaywardNpc_EnsureAndDrawMalon:
{
  PHB : PHK : PLB
  JSR WaywardNpc_EnsureVramLocal
  LDA.b #$29 ; $3C Ranch Girl always draws front-facing (never reads SprMiscA,X)
  JSR WaywardNpc_DrawMalonLocal
  PLB
  RTL
}

; ------------------------------------------------------------------------------
; Draw V2 Minish Cap Malon (16x24 = 1x 16x16 top + 2x 8x8 bottom, LW SP4 $29/$69).
; In: A = OAM property byte ($29 normal, $69 H-flip).
; Reads pose from $0DC0, X (0=Stand, 1=Wave, 2=Side1, 3=Side2).
; ------------------------------------------------------------------------------
WaywardNpc_DrawMalonLocal:
{
  SEP #$30
  STA.b $07
  LDA.l WaywardNpc_VramState : CMP.b #$01 : BNE .skip
  JSL Sprite_PrepOamCoord : BCC .on_screen
.skip
  RTS

.on_screen
  JSL Sprite_OAM_AllocateDeferToPlayer

  ; Screen base ($00/$01 = X, $02/$03 = Y) = SprWorld - Camera ($E2/$E8)
  LDA.w SprX, X : STA.b $00
  LDA.w SprXH, X : STA.b $01
  LDA.w SprY, X : STA.b $02
  LDA.w SprYH, X : STA.b $03
  REP #$20
  LDA.b $00 : SEC : SBC.b $E2 : STA.b $00
  LDA.b $02 : SEC : SBC.b $E8 : STA.b $02
  SEP #$20

  ; Pose index in $06 (0..3), OAM prop already in $07 ($29 normal / $69 H-flip)
  LDA.w $0DC0, X : AND.b #$03 : STA.b $06

  LDY.b #$00

  ; Tile 0: 16x16 Head + Torso at (x, y - 8)
  REP #$20
  LDA.b $00 : STA.b $08
  LDA.b $02 : SEC : SBC.w #$0008 : STA.b $0A
  SEP #$20
  LDA.b #$02 : STA.b $0C
  LDA.b $07  : STA.b $0D
  PHX
  LDX.b $06
  LDA.w .top_chr, X : STA.b $0E
  PLX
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
  PHX
  LDX.b $06
  LDA.w .bot_l_chr, X : STA.b $0E
  PLX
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
  PHX
  LDX.b $06
  LDA.w .bot_r_chr, X : STA.b $0E
  PLX
  JSR WaywardNpc_EmitOam
  RTS

.top_chr
  db $48, $4A, $4C, $4E ; Stand, Wave, Side1, Side2
.bot_l_chr
  db $6C, $7C, $6E, $7E
.bot_r_chr
  db $6D, $7D, $6F, $7F
}

; ------------------------------------------------------------------------------
; Draw V2 Horse & Lon Lon Milk Cart (48x32 = 6 x 16x16 OAM, Universal LW SP4).
; SprFrame, X bit 0 = animation frame (0=Idle, 1=Head nod + hoof + rotated wheel)
; SprMiscA, X bit 0 = facing (0=Left normal $29, 1=Right H-flip $69)
; ------------------------------------------------------------------------------
WaywardNpc_DrawMilkCartLocal:
{
  SEP #$30
  LDA.l WaywardNpc_VramState : CMP.b #$01 : BNE .skip
  JSL Sprite_PrepOamCoord : BCC .on_screen
.skip
  RTS

.on_screen
  JSL Sprite_OAM_AllocateDeferToPlayer

  LDA.w SprX, X : STA.b $00
  LDA.w SprXH, X : STA.b $01
  LDA.w SprY, X : STA.b $02
  LDA.w SprYH, X : STA.b $03
  REP #$20
  LDA.b $00 : SEC : SBC.b $E2 : STA.b $00
  LDA.b $02 : SEC : SBC.b $E8 : STA.b $02
  SEP #$20

  ; $06 = CHR table offset (0 for F0, 6 for F1)
  LDA.w SprFrame, X : AND.b #$01 : BEQ .f0
    LDA.b #$06 : BRA .chr_ok
.f0
  LDA.b #$00
.chr_ok
  STA.b $06

  ; $07 = OAM prop ($29 Left / $69 Right), $05 = DX table offset (0 Left, 12 Right)
  LDA.b #$29 : STA.b $07
  STZ.b $05
  LDA.w SprMiscA, X : AND.b #$01 : BEQ .dir_ok
    LDA.b #$69 : STA.b $07
    LDA.b #$0C : STA.b $05
.dir_ok

  LDA.b #$02 : STA.b $0C ; All 6 pieces are 16x16
  LDA.b $07  : STA.b $0D

  LDY.b #$00
  PHX
  LDX.b #$00
.tile_loop
  PHX
  TXA : ASL A : STA.b $04 ; word index (0, 2, 4, 6, 8, 10)
  CLC : ADC.b $05 : TAX
  REP #$20
  LDA.b $00 : CLC : ADC.w .dx_tbl, X : STA.b $08
  SEP #$20
  LDX.b $04
  REP #$20
  LDA.b $02 : CLC : ADC.w .dy_tbl, X : STA.b $0A
  SEP #$20
  PLA : PHA ; tile index 0..5
  CLC : ADC.b $06 : TAX
  LDA.w .chr_tbl, X : STA.b $0E
  PLX
  JSR WaywardNpc_EmitOam
  INX : CPX.b #$06 : BNE .tile_loop
  PLX
  RTS

.dx_tbl
  ; Facing Left (0..11): TL=-16, TM=0, TR=+16, BL=-16, BM=0, BR=+16
  dw -16, 0, 16, -16, 0, 16
  ; Facing Right (12..23, H-flip mirrors X): TL=+16, TM=0, TR=-16, BL=+16, BM=0, BR=-16
  dw 16, 0, -16, 16, 0, -16
.dy_tbl
  dw -16, -16, -16, 0, 0, 0
.chr_tbl
  db $40, $42, $44, $60, $62, $64 ; Frame 0 (Idle)
  db $46, $42, $44, $66, $68, $6A ; Frame 1 (Head nod + hoof + wheel rotate; shares $42/$44)
}

; ==============================================================================
; Sprite_WaywardVillager ($30) Prep & Main Entrypoints
; ==============================================================================
Sprite_WaywardVillager_Prep:
{
  PHB : PHK : PLB
  STZ.w SprAction, X
  STZ.w SprFrame, X
  STZ.w $0DC0, X
  STZ.w SprMiscD, X
  STZ.w SprTimerA, X
  JSR WaywardNpc_EnsureVramLocal
  PLB
  RTL
}

Sprite_WaywardVillager_Long:
{
  PHB : PHK : PLB
  JSR WaywardNpc_EnsureVramLocal

  ; Draw dispatch by SprSubtype, X (extensible for Waves 2 & 3!)
  LDA.w SprSubtype, X
  CMP.b #!Sub_Wayward_MalonMarket : BEQ .draw_malon
    ; Default / Sub $00 = Horse & Lon Lon Milk Cart
    JSR WaywardNpc_DrawMilkCartLocal
    BRA .draw_done
.draw_malon
  LDA.b #$29
  LDY.w SprMiscA, X : TYA : AND.b #$01 : BEQ .malon_prop_ok
    LDA.b #$69
.malon_prop_ok
  JSR WaywardNpc_DrawMalonLocal

.draw_done
  JSL Sprite_CheckActive : BCC .inactive
    JSR Sprite_WaywardVillager_Main
.inactive
  PLB
  RTL
}

Sprite_WaywardVillager_Main:
{
  ; Epona Coexistence: yield solid collision cleanly while Link rides Epona
  ; ($02B2 == #$09) so galloping past on roads/plazas never snags or softlocks!
  LDA.w $02B2 : CMP.b #!Wayward_HorseMaskId : BEQ .skip_solid
    JSL Sprite_PlayerCantPassThrough
.skip_solid

  LDA.w SprSubtype, X
  CMP.b #!Sub_Wayward_MalonMarket : BEQ .sub_malon
    JMP WaywardSub_MilkCart_Main
.sub_malon
  JMP WaywardSub_MalonMarket_Main
}

; ------------------------------------------------------------------------------
; Subtype $00 (!Sub_Wayward_MilkCart): Horse & Lon Lon Milk Cart
; Gentle 2-frame idle animation (ear/head nod + hoof + wheel glint) and a soft
; horse/cart chime when interacted with on foot (no unauthorized dialogue text).
; ------------------------------------------------------------------------------
WaywardSub_MilkCart_Main:
{
  ; Gentle 2-frame animation every 32 frames (16 frames when traveling on $11!)
  LDA.b $8A : CMP.b #$11 : BEQ .road_tempo
    LDA.b $1A : LSR #5 : AND.b #$01 : STA.w SprFrame, X
    BRA .anim_done
.road_tempo
  LDA.b $1A : LSR #4 : AND.b #$01 : STA.w SprFrame, X
.anim_done

  ; Decay gentle interaction cooldown timer
  LDA.w SprTimerA, X : BEQ .check_pet
    DEC A : STA.w SprTimerA, X
    RTS

.check_pet
  ; Ignore interaction while riding Epona or in menu/busy states
  LDA.w $02B2 : CMP.b #!Wayward_HorseMaskId : BEQ .done
  LDA.b $5D : BNE .done
  LDA.b $F6 : BPL .done ; wait for new A press

  ; Check comfortable proximity |dx| < 34 && |dy| < 26
  LDA.w SprXH, X : XBA : LDA.w SprX, X
  REP #$20
  SEC : SBC.b $22
  BPL + : EOR.w #$FFFF : INC A : +
  CMP.w #34
  SEP #$20
  BCS .done

  LDA.w SprYH, X : XBA : LDA.w SprY, X
  REP #$20
  SEC : SBC.b $20
  BPL + : EOR.w #$FFFF : INC A : +
  CMP.w #26
  SEP #$20
  BCS .done

  ; Gentle horse nicker/chime + immediate frame toggle + 30f cooldown
  LDA.b #$80 : TRB.b $F6
  LDA.b #$20 : STA.w $012E ; SFX2.$20 soft chime
  LDA.w SprFrame, X : EOR.b #$01 : STA.w SprFrame, X
  LDA.b #$1E : STA.w SprTimerA, X
.done
  RTS
}

; ------------------------------------------------------------------------------
; Subtype $01 (!Sub_Wayward_MalonMarket): Traveling Malon (Wayward Plaza / Road)
; Waves happily when Link approaches and reuses existing Toto Ranch Milk offer
; ($0187) + RanchGirl_SellMilk_Long (30r milk) — zero unauthorized story text!
; ------------------------------------------------------------------------------
WaywardSub_MalonMarket_Main:
{
  ; Finish pending milk sale once message box ($10 == #$0E) closes
  LDA.w SprMiscD, X : CMP.b #$02 : BNE .not_selling
  LDA.b $10 : CMP.b #$0E : BEQ .animate
    STZ.w SprMiscD, X
    JSL RanchGirl_SellMilk_Long
    BRA .animate

.not_selling
  ; Only offer solicited talk when on foot (not while mounted on Epona)
  LDA.w $02B2 : CMP.b #!Wayward_HorseMaskId : BEQ .animate
  %ShowSolicitedMessage($0187) : BCC .animate
    LDA.b #$02 : STA.w SprMiscD, X

.animate
  ; Cheerful Stand/Wave rhythm (faster wave when Link is within 48 px!)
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

; ==============================================================================
; WaywardTravel_Tick — Day/Night Traveling Schedule Engine + Road Enemy Thinning
; Called from HUD_ClockDisplay (Overworld/time_system.asm) with M=8, X=8.
; Preserves caller P, DBR, X, Y. Fast-path exits immediately when unchanged.
; ==============================================================================
WaywardTravel_Tick:
{
  PHP : PHB : PHX : PHY
  SEP #$30
  PHK : PLB

  ; Only run in active Light World Overworld gameplay ($10=$09, $11=$00, $1B=$00, WORLDFLAG=$00).
  ; Pause/dialogue ($10=$0E) exits quietly without invalidating cache; all other
  ; modules/transitions/indoors/DW set LastInd=$01 so re-entry always resyncs.
  LDA.b $10
  CMP.b #$0E : BEQ .exit_early
  CMP.b #$09 : BNE .mark_indoors
  LDA.b $11 : BNE .mark_indoors
  LDA.b $1B : BNE .mark_indoors
  LDA.l $7E0FFF : BNE .mark_indoors

  ; Fast-path cache check: (LastInd==$80, Area, Hour, RanchGirlCured).
  ; Sentinel $80 guarantees cold zero WRAM ($00) ALWAYS resyncs even on Area $00 at 00:00!
  LDA.l SideQuestProg2 : AND.b #!SideQuest2_RanchGirl : STA.b $0E
  LDA.l TimeState.Hours : STA.b $0F

  LDA.l WaywardTravel_LastInd : CMP.b #$80 : BNE .resync
  LDA.b $8A : CMP.l WaywardTravel_LastArea : BNE .resync
  LDA.b $0F : CMP.l WaywardTravel_LastHour : BNE .resync
  LDA.b $0E : CMP.l WaywardTravel_LastFlags : BNE .resync
.exit_early
    PLY : PLX : PLB : PLP
    RTL

.mark_indoors
  LDA.b #$01 : STA.l WaywardTravel_LastInd
  BRA .exit_early

.resync
  LDA.b $8A : STA.l WaywardTravel_LastArea
  LDA.b #$80 : STA.l WaywardTravel_LastInd
  LDA.b $0F : STA.l WaywardTravel_LastHour
  LDA.b $0E : STA.l WaywardTravel_LastFlags

  ; Scan WaywardTravel_ScheduleTable (10-byte records, $FF terminator)
  ; DP usage (safe across Sprite_SpawnDynamically which clobbers $00-$08):
  ;   $09 = current table byte offset
  ;   $0A/$0B = last active traveler X (for road enemy thinning)
  ;   $0C/$0D = last active traveler Y (for road enemy thinning)
  ;   $0E = RanchGirlCured flag ($00 or $01)
  ;   $0F = TimeState.Hours (0..23)
  STZ.b $09
  STZ.b $0A : STZ.b $0B : STZ.b $0C : STZ.b $0D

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
  LDA.w WaywardTravel_ScheduleTable+2, X : STA.b $00 ; start
  LDA.w WaywardTravel_ScheduleTable+3, X : STA.b $01 ; end
  LDA.b $00 : CMP.b $01 : BEQ .hr_normal : BCC .hr_normal
    ; Wrap-around window (e.g. 20..5): match if hr >= start || hr <= end
    LDA.b $0F : CMP.b $00 : BCS .hr_ok
    CMP.b $01 : BEQ .hr_ok : BCC .hr_ok
.skip_entry
    JMP .next_entry
.hr_normal
  ; Normal window (start <= end): match if start <= hr <= end
  LDA.b $0F : CMP.b $00 : BCC .skip_entry
  CMP.b $01 : BEQ .hr_ok : BCS .skip_entry
.hr_ok

  ; Record matched traveler coords for road-enemy thinning even if already present
  LDA.w WaywardTravel_ScheduleTable+6, X : STA.b $0A
  LDA.w WaywardTravel_ScheduleTable+7, X : STA.b $0B
  LDA.w WaywardTravel_ScheduleTable+8, X : STA.b $0C
  LDA.w WaywardTravel_ScheduleTable+9, X : STA.b $0D

  ; Deduplicate: skip spawn if Sprite_WaywardVillager ($30) with this subtype is live
  LDA.w WaywardTravel_ScheduleTable+0, X : STA.b $00
  JSR WaywardTravel_HasSubtype : BCS .next_entry

  ; Spawn traveler dynamically (note: Sprite_SpawnDynamically clobbers $00-$08!)
  LDA.b #Sprite_WaywardVillager
  JSL Sprite_SpawnDynamically : BMI .next_entry

  ; Populate spawned slot Y from table entry X ($09)
  LDX.b $09
  LDA.w WaywardTravel_ScheduleTable+0, X : STA.w SprSubtype, Y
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
  JSR WaywardNpc_EnsureVramLocal

.next_entry
  LDA.b $09 : CLC : ADC.b #10 : STA.b $09
  JMP .scan_loop

.scan_done
  ; If a traveler matched on a corridor road map ($11/$12/$1A/$2A), thin hostile enemies!
  LDA.b $0A : ORA.b $0B : ORA.b $0C : ORA.b $0D : BEQ .exit
  LDA.b $8A
  CMP.b #$11 : BEQ .do_thin
  CMP.b #$12 : BEQ .do_thin
  CMP.b #$1A : BEQ .do_thin
  CMP.b #$2A : BNE .exit
.do_thin
  JSR WaywardTravel_ThinRoadEnemies

.exit
  PLY : PLX : PLB : PLP
  RTL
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
; Thin hostile road enemies when a traveling villager is active on a corridor map.
; Clears Slot-1 $BC soldiers ($41-$45/$4B — protects Slot 1 VRAM & safe market road)
; and any harmful non-boss enemy within 128 px of the active traveler ($0A/$0B, $0C/$0D),
; while strictly preserving all harmless NPCs, pickups, Epona, Dog, Cuccos, & bosses.
; ------------------------------------------------------------------------------
WaywardTravel_ThinRoadEnemies:
{
  LDY.b #$0F
.slot_loop
  LDA.w SprState, Y : BEQ .next
  LDA.w SprType, Y : CMP.b #Sprite_WaywardVillager : BEQ .next

  ; Preserve harmless sprites ($0E40 bit 7) and bosses ($0B6B bit 1)
  LDA.w $0E40, Y : BMI .next
  LDA.w $0B6B, Y : AND.b #$02 : BNE .next

  ; Explicitly protect pickups, animals, quest NPCs, and NightPoe
  LDA.w SprType, Y : STA.b $00
  LDX.b #$00
.prot_loop
  LDA.w .protected_ids, X : CMP.b #$FF : BEQ .prot_done
  CMP.b $00 : BEQ .next
  INX : BRA .prot_loop
.prot_done

  ; Always clear Slot-1 $BC guards ($41-$45, $4B) on an active traveler corridor road
  LDA.b $00
  CMP.b #$4B : BEQ .clear_enemy
  CMP.b #$41 : BCC .check_dist
  CMP.b #$46 : BCC .clear_enemy

.check_dist
  ; Clear other hostile road enemies within 128 px (|dx| < $80 && |dy| < $80) of traveler
  LDA.w SprXH, Y : XBA : LDA.w SprX, Y
  REP #$20
  SEC : SBC.b $0A
  BPL + : EOR.w #$FFFF : INC A : +
  CMP.w #$0080
  SEP #$20
  BCS .next

  LDA.w SprYH, Y : XBA : LDA.w SprY, Y
  REP #$20
  SEC : SBC.b $0C
  BPL + : EOR.w #$FFFF : INC A : +
  CMP.w #$0080
  SEP #$20
  BCS .next

.clear_enemy
  LDA.b #$00 : STA.w SprState, Y

.next
  DEY : BPL .slot_loop
  RTS

.protected_ids
  ; Bean/Elder, Cucco, Dog, Epona, RanchGirl, RichardLady, RunMan, Bottle, Apple, Poe, Fairy, Heart
  db $07, $0B, $25, $2D, $3C, $3D, $74, $75, $AC, $B4, $E3, $EB, $FF
}

; ==============================================================================
; Compact ROM Traveling Schedule Table (10 bytes/entry, $FF terminated)
; Format: db subtype, area_id, start_hr, end_hr, flags_req, facing
;         dw world_x, world_y
;   flags_req: $00=always, $01=requires cured Ranch Girl, $81=requires NOT cured
;   facing:    $00=Left/Normal ($29), $01=Right/H-flip ($69)
;
; Coordinates verified on live Oracle-of-Secrets.yazeproj/rom grids with full
; Epona gallop clearance:
;   - $00 Loom Ranch ($01A0, $0190): tile (26,25), 64px W of $3C Malon, 260px N of Epona
;   - $23 Wayward Sq ($06F0/$0720, $0920): local (15/18, 18), clear of Triforce gallop lanes
;   - $11 Ranch Path ($0390/$03C0, $0540): local (25/28, 20), clear of bridge deck & road lane
; ==============================================================================
WaywardTravel_ScheduleTable:
  ; Pre-cure ($81): Milk Cart parked beside Loom Ranch barn all day (00..23)
  db !Sub_Wayward_MilkCart,    $00,  0, 23, $81, $01 : dw $01A0, $0190

  ; Post-cure ($01) Morning (06..09): Milk Cart loading at Loom Ranch barn
  db !Sub_Wayward_MilkCart,    $00,  6,  9, $01, $01 : dw $01A0, $0190

  ; Post-cure ($01) Night (20..05): Milk Cart parked home at Loom Ranch barn
  db !Sub_Wayward_MilkCart,    $00, 20,  5, $01, $01 : dw $01A0, $0190

  ; Post-cure ($01) Midday Market (10..16): Malon + Milk Cart at Wayward Village Plaza ($23)
  db !Sub_Wayward_MilkCart,    $23, 10, 16, $01, $01 : dw $06F0, $0920
  db !Sub_Wayward_MalonMarket, $23, 10, 16, $01, $00 : dw $0720, $0920

  ; Post-cure ($01) Dusk Return (17..19): Malon + Milk Cart heading home on Ranch Path ($11)
  db !Sub_Wayward_MilkCart,    $11, 17, 19, $01, $00 : dw $0390, $0540
  db !Sub_Wayward_MalonMarket, $11, 17, 19, $01, $00 : dw $03C0, $0540

  db $FF ; End of schedule table

; ==============================================================================
; 8-Frame Staged NMI VRAM Streamer (tail of Bank $32 NMI chain; <= 256 B/frame).
; Streams 2,048 B -> OBJ Page 1 Slot 1 ($5400-$57FF, CHR $40-$7F).
; Entry: M=8, X=16 (or X=8), DBR=$00; DMA0=$1801, VMAIN=$80.
; Exit : A, X, Y, P, DBR preserved; $4304=$7E, $4302=$0ADC restored cleanly.
; ==============================================================================
WaywardNpc_NmiUpload:
{
  PHP : PHA
  SEP #$20
  LDA.l WaywardNpc_VramState : BPL .fast_exit

  LDA.b $10 : CMP.b #$07 : BEQ .mod_ok
  CMP.b #$09 : BEQ .mod_ok
  CMP.b #$0B : BEQ .mod_ok
.fast_exit
  PLA : PLP
  RTL

.mod_ok
  REP #$10
  PHX : PHY
  LDA.b #WaywardWave1_GfxStart>>16 : STA.w $4304

  LDA.l WaywardNpc_VramState
  CMP.b #$81 : BEQ .stage2
  CMP.b #$82 : BNE + : JMP .stage3 : +
  CMP.b #$83 : BNE + : JMP .stage4 : +
  CMP.b #$84 : BNE + : JMP .stage5 : +
  CMP.b #$85 : BNE + : JMP .stage6 : +
  CMP.b #$86 : BNE + : JMP .stage7 : +
  CMP.b #$87 : BNE + : JMP .stage8 : +

  ; Stage 1 ($80 -> $81): $40 Cart TL F0 + $42 Churns L
  LDX.w #$5400 : LDY.w #WaywardWave1_GfxStart+$0000 : JSR .dma_row
  LDX.w #$5500 : LDY.w #WaywardWave1_GfxStart+$0040 : JSR .dma_row
  LDX.w #$5420 : LDY.w #WaywardWave1_GfxStart+$0080 : JSR .dma_row
  LDX.w #$5520 : LDY.w #WaywardWave1_GfxStart+$00C0 : JSR .dma_row
  LDA.b #$81 : STA.l WaywardNpc_VramState
  JMP .restore

.stage2
  ; Stage 2 ($81 -> $82): $44 Churns R + $46 Cart TL F1
  LDX.w #$5440 : LDY.w #WaywardWave1_GfxStart+$0100 : JSR .dma_row
  LDX.w #$5540 : LDY.w #WaywardWave1_GfxStart+$0140 : JSR .dma_row
  LDX.w #$5460 : LDY.w #WaywardWave1_GfxStart+$0180 : JSR .dma_row
  LDX.w #$5560 : LDY.w #WaywardWave1_GfxStart+$01C0 : JSR .dma_row
  LDA.b #$82 : STA.l WaywardNpc_VramState
  JMP .restore

.stage3
  ; Stage 3 ($82 -> $83): $48 Malon Stand T + $4A Malon Wave T
  LDX.w #$5480 : LDY.w #WaywardWave1_GfxStart+$0200 : JSR .dma_row
  LDX.w #$5580 : LDY.w #WaywardWave1_GfxStart+$0240 : JSR .dma_row
  LDX.w #$54A0 : LDY.w #WaywardWave1_GfxStart+$0280 : JSR .dma_row
  LDX.w #$55A0 : LDY.w #WaywardWave1_GfxStart+$02C0 : JSR .dma_row
  LDA.b #$83 : STA.l WaywardNpc_VramState
  JMP .restore

.stage4
  ; Stage 4 ($83 -> $84): $4C Malon Side1 T + $4E Malon Side2 T
  LDX.w #$54C0 : LDY.w #WaywardWave1_GfxStart+$0300 : JSR .dma_row
  LDX.w #$55C0 : LDY.w #WaywardWave1_GfxStart+$0340 : JSR .dma_row
  LDX.w #$54E0 : LDY.w #WaywardWave1_GfxStart+$0380 : JSR .dma_row
  LDX.w #$55E0 : LDY.w #WaywardWave1_GfxStart+$03C0 : JSR .dma_row
  LDA.b #$84 : STA.l WaywardNpc_VramState
  JMP .restore

.stage5
  ; Stage 5 ($84 -> $85): $60 Cart BL F0 + $62 Cart BM F0
  LDX.w #$5600 : LDY.w #WaywardWave1_GfxStart+$0400 : JSR .dma_row
  LDX.w #$5700 : LDY.w #WaywardWave1_GfxStart+$0440 : JSR .dma_row
  LDX.w #$5620 : LDY.w #WaywardWave1_GfxStart+$0480 : JSR .dma_row
  LDX.w #$5720 : LDY.w #WaywardWave1_GfxStart+$04C0 : JSR .dma_row
  LDA.b #$85 : STA.l WaywardNpc_VramState
  JMP .restore

.stage6
  ; Stage 6 ($85 -> $86): $64 Cart BR F0 + $66 Cart BL F1
  LDX.w #$5640 : LDY.w #WaywardWave1_GfxStart+$0500 : JSR .dma_row
  LDX.w #$5740 : LDY.w #WaywardWave1_GfxStart+$0540 : JSR .dma_row
  LDX.w #$5660 : LDY.w #WaywardWave1_GfxStart+$0580 : JSR .dma_row
  LDX.w #$5760 : LDY.w #WaywardWave1_GfxStart+$05C0 : JSR .dma_row
  LDA.b #$86 : STA.l WaywardNpc_VramState
  BRA .restore

.stage7
  ; Stage 7 ($86 -> $87): $68 Cart BM F1 + $6A Cart BR F1
  LDX.w #$5680 : LDY.w #WaywardWave1_GfxStart+$0600 : JSR .dma_row
  LDX.w #$5780 : LDY.w #WaywardWave1_GfxStart+$0640 : JSR .dma_row
  LDX.w #$56A0 : LDY.w #WaywardWave1_GfxStart+$0680 : JSR .dma_row
  LDX.w #$57A0 : LDY.w #WaywardWave1_GfxStart+$06C0 : JSR .dma_row
  LDA.b #$87 : STA.l WaywardNpc_VramState
  BRA .restore

.stage8
  ; Stage 8 ($87 -> $01): $6C/$7C Malon St/Wv Bot + $6E/$7E Malon S1/S2 Bot
  LDX.w #$56C0 : LDY.w #WaywardWave1_GfxStart+$0700 : JSR .dma_row
  LDX.w #$57C0 : LDY.w #WaywardWave1_GfxStart+$0740 : JSR .dma_row
  LDX.w #$56E0 : LDY.w #WaywardWave1_GfxStart+$0780 : JSR .dma_row
  LDX.w #$57E0 : LDY.w #WaywardWave1_GfxStart+$07C0 : JSR .dma_row
  LDA.b #$01 : STA.l WaywardNpc_VramState

.restore
  LDA.b #$7E : STA.w $4304
  REP #$20
  LDA.w $0ADC : STA.w $4302
  SEP #$20
  PLY : PLX : PLA : PLP
  RTL

.dma_row
  STX.w $2116
  STY.w $4302
  REP #$20
  LDA.w #$0040 : STA.w $4305
  SEP #$20
  LDA.b #$01 : STA.w $420B
  RTS
}

; 2,048 bytes = 16 x 16x16 blocks (Horse & Milk Cart F0/F1 + Malon 4 poses).
; Generated & verified by Scripts/Generate/build_wayward_npcs_art.py.
WaywardWave1_GfxStart:
  incbin "Data/graphics/npcs/wayward_wave1.4bpp"
WaywardWave1_GfxEnd:

assert WaywardWave1_GfxEnd-WaywardWave1_GfxStart == $0800, "Wayward Wave 1 GFX must be 2048 bytes (16 x 16x16)"
assert (WaywardWave1_GfxStart>>16) == ((WaywardWave1_GfxEnd-1)>>16), "Wayward Wave 1 DMA source crossed bank"

WaywardVillager_CodeEnd:
assert pc() <= $34E000, "Wayward Villager exceeded Bank $34 slice ($34B800-$34DFFF)"
print "Bank34 Wayward Villager End:      ", pc, " (", dec($34E000-pc()), " B free in slice, used ", dec(WaywardVillager_CodeEnd-WaywardVillager_CodeStart), " B)"

pullpc

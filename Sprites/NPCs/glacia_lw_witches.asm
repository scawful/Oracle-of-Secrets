; ==============================================================================
; Light World Twinrova — Koume & Kotake Non-Repeating Encounters ($2E)
;
; Renders BOTH witches from a single $2E controller sprite so Encounter 1 (OW $06
; Glacia Estate Courtyard) and Encounter 2 (OW $07 Snow Mountain SE Plaza) each
; consume only 1 Overworld sprite table entry and stay strictly disjoint from:
;   - codex/tail-pond-curse-20261123 (OW/UW $E6 Tail Pond Deku scene)
;   - Sprite_Loomi ($2F)
;   - Sprites/Bosses/twinrova.asm ($CE Eon Abyss GBC boss)
;
; Architecture:
;   - SPRITE ID: Sprite_GlaciaWitches ($2E — replaces unused vanilla FluteKid).
;   - ROM BANK:  Bank $6D ($6DCB00..$6DFFFF, after ColorSub LUT $6DCA40); 0 B in
;                Banks $2B, $30, $31, $32, $65, and $6B.
;   - VRAM:      Streams 512 B (2 frames x 256 B/f -> $5A00/$5B00, CHR $A0-$A7 /
;                $B0-$B7 in Slot 2) via GlaciaWitches_NmiUpload in MidframeGuards,
;                respecting NmiArbiter_TrySpend (3,072 B VBlank ceiling). Zero
;                overlap with OW $06 ($43 Slot 1, $D0 Slot 3) or OW $07 ($05/$CC/
;                $CD Slot 0, $C9 Slot 3).
;   - PALETTES:  Universal LW SP3 ($27 Koume crimson/gold) and LW SP4 ($29 Kotake
;                sapphire/coral) with automatic Day/Night ColorSubEffect tinting.
;   - SRAM:      GlaciaWitchesFlags ($7EF483): bit 0 = CourtyardDone, bit 1 =
;                MountainDone. Suppresses completely once D5 Crystal $04 cleared.
;   - DIALOGUE:  Uses safe existing placeholder message IDs pending scawful's
;                exact-text approval in LW_TWINROVA_SCENES_SPEC.md.
; ==============================================================================

!SPRID              = Sprite_GlaciaWitches
!NbrTiles           = 12  ; 10 active OAM slots (4 Koume + 4 Kotake + 2 shadows) + margin
!Harmless           = 01
!HVelocity          = 00
!Health             = 00
!Damage             = 00
!DeathAnimation     = 00
!ImperviousAll      = 01
!SmallShadow        = 00
!Shadow             = 00  ; Ground shadows drawn explicitly under both hovering witches
!Palette            = 00
!Hitbox             = 00
!Persist            = 01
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
!DeflectProjectiles = 01
!ImperviousArrow    = 01
!ImpervSwordHammer  = 01
!Boss               = 00

%Set_Sprite_Properties(Sprite_GlaciaWitches_Prep, Sprite_GlaciaWitches_Long)

pushpc
org $6DCB00 ; @manifest-org-bank=$6D

!GLACIA_WITCHES_NMI_UPLOAD = 1
GlaciaWitches_Bank6DStart:

!GW_AREA_COURTYARD = $06
!GW_AREA_MOUNTAIN  = $07

!GW_SUB_COURTYARD  = $00
!GW_SUB_MOUNTAIN   = $01

!GW_ACT_WAIT       = $00
!GW_ACT_DESCEND    = $01
!GW_ACT_PAUSE_TALK = $02
!GW_ACT_VANISH     = $03

!GW_PAL_KOUME      = $27 ; Pri 2 | SP3 | Page 1 ($5000)
!GW_PAL_KOTAKE     = $29 ; Pri 2 | SP4 | Page 1 ($5000)
!GW_PAL_FLASH_FIRE = $23 ; Pri 2 | SP1 | Page 1 (universal LW fire orange/red)
!GW_PAL_FLASH_ICE  = $25 ; Pri 2 | SP2 | Page 1 (universal LW ice cyan/blue)
!GW_PAL_SHADOW     = $28 ; Pri 2 | SP4 | Page 0 ($4000, tile $6C)

!GW_CHR_TOP_L      = $A0
!GW_CHR_TOP_R      = $A2
!GW_CHR_BOT_L      = $A4
!GW_CHR_BOT_R      = $A6
!GW_CHR_SHADOW     = $6C

; Safe existing message placeholders until scawful approves new dialogue text:
;   $0123 = Twinrova ("Hohoho! Foolish boy! You've stumbled right into my trap!")
;   $00C4 = Glacia Estate Hint ("The power of fire lies hidden within in the icy catacombs...")
!GlaciaWitches_MsgPlaceholder_Courtyard = $0123
!GlaciaWitches_MsgPlaceholder_Mountain  = $0123

; ------------------------------------------------------------------------------
; GlaciaWitches_CheckContext: Verify LW outdoor, GameState >= 2, D5 undefeated,
; authorized area ($06 or $07), and encounter bit not yet completed.
; Entry: M=8, X=8, DBR=$00, X=sprite slot.
; Exit : Carry SET + A = scene subtype ($00=OW$06, $01=OW$07) if eligible;
;        Carry CLEAR if suppressed / invalid context. Preserves X.
; ------------------------------------------------------------------------------
GlaciaWitches_CheckContext:
{
  LDA.b INDOORS : BNE .nope
  LDA.l SavedWorld : BNE .nope
  LDA.l $7EF3C5 : CMP.b #$02 : BCC .nope ; GameState >= 2 only
  LDA.l Crystals : BIT.b #!Crystal_D5_GlaciaEstate : BNE .nope

  LDA.b OWSCR
  CMP.b #!GW_AREA_COURTYARD : BEQ .courtyard
  CMP.b #!GW_AREA_MOUNTAIN  : BEQ .mountain
.nope
  CLC
  RTS

.courtyard
  LDA.l GlaciaWitchesFlags : BIT.b #!GlaciaWitches_CourtyardDone : BNE .nope
  LDA.b #!GW_SUB_COURTYARD
  SEC
  RTS

.mountain
  LDA.l GlaciaWitchesFlags : BIT.b #!GlaciaWitches_MountainDone : BNE .nope
  LDA.b #!GW_SUB_MOUNTAIN
  SEC
  RTS
}

; ------------------------------------------------------------------------------
; GlaciaWitches_CheckMountainHook: Encounter 2 (OW $07) waits until Link has
; met/guided the Mountain Old Man (FollowerId==4), received Goldstar, or
; already encountered the twins at Glacia Courtyard (OW $06).
; Exit : Carry SET if Mountain ambush is story-ready. Preserves X.
; ------------------------------------------------------------------------------
GlaciaWitches_CheckMountainHook:
{
  LDA.l SideQuestProgress : BIT.b #!SideQuest_OldManMountain : BNE .ready
  LDA.l GoldstarOwned : BNE .ready
  LDA.l $7EF3CC : CMP.b #$04 : BEQ .ready
  LDA.l GlaciaWitchesFlags : BIT.b #!GlaciaWitches_CourtyardDone : BNE .ready
  CLC
  RTS
.ready
  SEC
  RTS
}

; ------------------------------------------------------------------------------
; GlaciaWitches_EnsureVramLoaded: Arm 2-stage NMI Slot-2 upload ($5A00/$5B00).
; Preserves A, X, Y, P, DBR.
; ------------------------------------------------------------------------------
GlaciaWitches_EnsureVramLoaded:
{
  PHP : PHB : PHA
  LDA.b #$00 : PHA : PLB
  SEP #$30
  LDA.b INDOORS : BNE .done
  LDA.l GlaciaWitches_VramState : BEQ .arm
  LDA.b OWSCR : CMP.l GlaciaWitches_LastArea : BNE .arm
  LDA.l GlaciaWitches_LastInd : BEQ .done
.arm
  LDA.b OWSCR : STA.l GlaciaWitches_LastArea
  LDA.b #$00 : STA.l GlaciaWitches_LastInd
  LDA.b #$80 : STA.l GlaciaWitches_VramState
.done
  PLA : PLB : PLP
  RTL
}

; ------------------------------------------------------------------------------
; GlaciaWitches_NmiUpload: 2-frame 256 B/f Slot-2 NMI uploader ($5A00/$5B00).
; Called from MidframeGuards_NmiDispatch ($008B25) when GlaciaWitches_VramState
; has bit 7 set ($80 or $81) and $10 is $07/$09/$0B.
; Entry: M=8, X=16, DBR=$00, VMAIN=$80, DMA0=$1801.
; Exit : M=8, X=16, DBR=$00; Carry SET if DMA ran, Carry CLEAR if skipped/aborted.
; ------------------------------------------------------------------------------
GlaciaWitches_NmiUpload:
{
  SEP #$20
  REP #$10
  LDA.b INDOORS : BEQ +
    JMP .abort
  +
  LDA.b OWSCR : CMP.l GlaciaWitches_LastArea : BEQ +
    JMP .abort
  +

  LDA.l GlaciaWitches_VramState
  BMI +
    JMP .idle
  +
  CMP.b #$82 : BCC +
    JMP .abort
  +

  if defined("NMI_ARBITER_DEFINED")
    REP #$20
    LDA.w #256
    JSL NmiArbiter_TrySpend|$800000
    SEP #$20
    BCC +
      JMP .yield ; Frame VBlank budget full: retry cleanly next VBlank
    +
  endif

  PHX : PHY
  LDA.b #GlaciaWitches_GfxStart>>16 : STA.w $4304
  LDA.l GlaciaWitches_VramState : CMP.b #$81 : BEQ .stage2

  ; Stage 1 ($80 -> $81): top row tiles $A0..$A7 -> VRAM word $5A00 (256 B)
  REP #$20
  LDA.w #$1801 : STA.w $4300
  LDA.w #$5A00 : STA.w $2116
  LDA.w #GlaciaWitches_GfxStart : STA.w $4302
  LDA.w #$0100 : STA.w $4305
  SEP #$20
  LDA.b #$01 : STA.w $420B
  LDA.b #$81 : STA.l GlaciaWitches_VramState
  BRA .restore

.stage2
  ; Stage 2 ($81 -> $01): bottom row tiles $B0..$B7 -> VRAM word $5B00 (256 B)
  REP #$20
  LDA.w #$1801 : STA.w $4300
  LDA.w #$5B00 : STA.w $2116
  LDA.w #GlaciaWitches_GfxStart+$0100 : STA.w $4302
  LDA.w #$0100 : STA.w $4305
  SEP #$20
  LDA.b #$01 : STA.w $420B
  LDA.b #$01 : STA.l GlaciaWitches_VramState

.restore
  REP #$20
  LDA.w $0ADC : STA.w $4302
  SEP #$20
  PLY : PLX
  SEC
  RTL

.abort
  LDA.b #$00 : STA.l GlaciaWitches_VramState
.yield
.idle
  CLC
  RTL
}

; ------------------------------------------------------------------------------
; GlaciaWitches_ReleaseLocks: Release player locks ONLY if owned by this actor.
; Entry: M=8, X=8, DBR=$00, X=sprite slot.
; ------------------------------------------------------------------------------
GlaciaWitches_ReleaseLocks:
{
  LDA.w SprMiscG, X : BEQ .done
    STZ.w $02E4
    STZ.w $037B
    STZ.w $0FFC
    STZ.w SprMiscG, X
.done
  RTS
}

; ------------------------------------------------------------------------------
; Sprite_GlaciaWitches_Prep: Initial spawn & gatekeeper.
; ------------------------------------------------------------------------------
Sprite_GlaciaWitches_Prep:
{
  PHP : PHB
  LDA.b #$00 : PHA : PLB
  SEP #$30

  STZ.w SprAction, X
  STZ.w SprTimerA, X
  STZ.w SprMiscA, X
  STZ.w SprMiscC, X
  STZ.w SprMiscG, X
  LDA.b #!GW_PAL_KOUME  : STA.w SprMiscB, X
  LDA.b #!GW_PAL_KOTAKE : STA.w SprMiscD, X
  LDA.b #$00 : STA.l GlaciaWitches_FlashStep

  JSR GlaciaWitches_CheckContext : BCS .eligible
    STZ.w SprState, X
    BRA .exit

.eligible
  STA.w SprSubtype, X
  CMP.b #!GW_SUB_COURTYARD : BNE .check_mountain
    JSL GlaciaWitches_EnsureVramLoaded
    BRA .exit

.check_mountain
  JSR GlaciaWitches_CheckMountainHook : BCC .exit
    JSL GlaciaWitches_EnsureVramLoaded

.exit
  PLB : PLP
  RTL
}

; ------------------------------------------------------------------------------
; Sprite_GlaciaWitches_Long: Main actor entry ($06 Sprite Engine).
; ------------------------------------------------------------------------------
Sprite_GlaciaWitches_Long:
{
  PHP : PHB
  LDA.b #$00 : PHA : PLB
  SEP #$30

  ; Re-verify permanent suppression (area, world, D5 crystal, SRAM latch)
  JSR GlaciaWitches_CheckContext : BCS .context_ok
    JSR GlaciaWitches_ReleaseLocks
    STZ.w SprState, X
    JMP .exit

.context_ok
  CMP.w SprSubtype, X : BEQ .sub_ok
    JSR GlaciaWitches_ReleaseLocks
    STZ.w SprState, X
    JMP .exit

.sub_ok
  ; Screen/module interruption guard: allow OW normal ($09/$00) OR active
  ; message modal ($0E/$02) once dialogue is already open.
  LDA.b $10 : CMP.b #$09 : BNE .check_msg_mod
    LDA.b $11 : BEQ .mode_safe
    BRA .interrupted
.check_msg_mod
  CMP.b #$0E : BNE .interrupted
  LDA.b $11 : CMP.b #$02 : BNE .interrupted
  LDA.w SprAction, X : CMP.b #!GW_ACT_PAUSE_TALK : BCS .mode_safe

.interrupted
  JSR GlaciaWitches_ReleaseLocks
  STZ.w SprAction, X
  STZ.w SprTimerA, X
  STZ.w SprMiscA, X
  JMP .exit

.mode_safe
  ; Draw whenever scene is active (Actions 1..3), including while textbox is up
  LDA.w SprAction, X : BEQ .skip_draw
    JSR GlaciaWitches_Draw
.skip_draw

  ; Run state machine only during active gameplay ($10 == $09, $11 == $00)
  LDA.b $10 : CMP.b #$09 : BNE .exit
  LDA.b $11 : BNE .exit

  JSR GlaciaWitches_UpdateMain

.exit
  PLB : PLP
  RTL
}

; ------------------------------------------------------------------------------
; GlaciaWitches_UpdateMain: Trigger box & non-repeating cutscene state machine.
; Entry: M=8, X=8, DBR=$00, X=sprite slot.
; ------------------------------------------------------------------------------
GlaciaWitches_UpdateMain:
{
  INC.w SprMiscC, X

  LDA.w SprAction, X
  BEQ .act_wait
  CMP.b #!GW_ACT_DESCEND    : BNE + : BRL .act_descend : +
  CMP.b #!GW_ACT_PAUSE_TALK : BNE + : BRL .act_pause_talk : +
  CMP.b #!GW_ACT_VANISH     : BNE + : BRL .act_vanish : +
  STZ.w SprAction, X
  RTS

.act_wait
  ; Mountain ambush additionally defers until Goldstar / OldMan / Courtyard hook
  LDA.w SprSubtype, X : CMP.b #!GW_SUB_MOUNTAIN : BNE .story_ready
    JSR GlaciaWitches_CheckMountainHook : BCS .story_ready
      RTS

.story_ready
  ; Keep Link safe & unobstructed: no overlap with existing locks/recoil/carry
  LDA.w $02E4 : ORA.w $037B : ORA.w $0FFC : ORA.b $5D : ORA.b $4D : ORA.b $6C
  BEQ .player_clear
    RTS
.player_clear
  ; Check Link within trigger zone BEFORE or alongside arming Slot-2 VRAM
  JSR GlaciaWitches_IsPlayerInTriggerBox : BCS .in_box
    RTS
.in_box
  JSL GlaciaWitches_EnsureVramLoaded
  LDA.l GlaciaWitches_VramState : CMP.b #$01 : BEQ .vram_ready
    RTS

.vram_ready
  ; Latch cutscene ownership cleanly and begin descent from sky
  LDA.b #$01
  STA.w $02E4                            ; freeze Link cleanly
  STA.w $037B                            ; invulnerable (protects against night Lynel)
  STA.w $0FFC                            ; inhibit pause menu during brief scene
  STA.w SprMiscG, X                      ; record this actor owns the lock
  STZ.b $2F                              ; face Link north toward witches / estate

  LDA.b #$28 : JSL Sound_SetSfx3PanLong  ; dramatic reveal warp SFX
  LDA.b #$30 : STA.w SprMiscA, X         ; initial altitude = 48 px above anchors
  LDA.b #36  : STA.w SprTimerA, X
  LDA.b #!GW_PAL_KOUME  : STA.w SprMiscB, X
  LDA.b #!GW_PAL_KOTAKE : STA.w SprMiscD, X
  LDA.b #!GW_ACT_DESCEND : STA.w SprAction, X
  RTS

.act_descend
  ; Emit alternating sparkles every 4 frames while descending
  JSR GlaciaWitches_SpawnDualSparkles
  LDA.w SprTimerA, X : BEQ .landed
    DEC A : STA.w SprTimerA, X
    ; Altitude Z = 4 + timer + (timer >> 2) => 49..4 px smooth glide
    STA.b $00
    LSR #2 : CLC : ADC.b $00 : CLC : ADC.b #$04
    STA.w SprMiscA, X
    RTS

.landed
  LDA.b #$04 : STA.w SprMiscA, X
  LDA.b #12  : STA.w SprTimerA, X
  LDA.b #!GW_ACT_PAUSE_TALK : STA.w SprAction, X
  RTS

.act_pause_talk
  LDA.w SprTimerA, X : BEQ .fire_dialogue
    DEC A : STA.w SprTimerA, X
    RTS

.fire_dialogue
  LDA.b #$36 : JSL Sound_SetSfx3PanLong  ; Twinrova magic cast cue
  PHX
  LDA.w SprSubtype, X : CMP.b #!GW_SUB_MOUNTAIN : BEQ .msg_mtn
    LDA.b #!GlaciaWitches_MsgPlaceholder_Courtyard&$FF
    LDY.b #!GlaciaWitches_MsgPlaceholder_Courtyard>>8
    BRA .show_msg
.msg_mtn
    LDA.b #!GlaciaWitches_MsgPlaceholder_Mountain&$FF
    LDY.b #!GlaciaWitches_MsgPlaceholder_Mountain>>8
.show_msg
  JSL Sprite_ShowMessageUnconditional
  PLX
  LDA.b #$00 : STA.l GlaciaWitches_FlashStep
  LDA.b #24  : STA.w SprTimerA, X
  LDA.b #!GW_ACT_VANISH : STA.w SprAction, X
  RTS

.act_vanish
  LDA.w SprTimerA, X : CMP.b #24 : BNE .vanish_tick
    LDA.b #$28 : JSL Sound_SetSfx3PanLong
.vanish_tick
  JSR GlaciaWitches_SpawnDualSparkles
  LDA.w SprTimerA, X : BEQ .finish_scene
    DEC A : STA.w SprTimerA, X
    ; Rapidly alternate fire/ice flash palettes & gently rise
    LDA.l GlaciaWitches_FlashStep : INC A : STA.l GlaciaWitches_FlashStep
    AND.b #$02 : BNE .flash_alt
      LDA.b #!GW_PAL_KOUME  : STA.w SprMiscB, X
      LDA.b #!GW_PAL_KOTAKE : STA.w SprMiscD, X
      BRA .rise
  .flash_alt
      LDA.b #!GW_PAL_FLASH_FIRE : STA.w SprMiscB, X
      LDA.b #!GW_PAL_FLASH_ICE  : STA.w SprMiscD, X
  .rise
    LDA.w SprMiscA, X : CLC : ADC.b #$01 : STA.w SprMiscA, X
    RTS

.finish_scene
  JSR GlaciaWitches_SpawnDualPoofs
  ; Commit non-repeating SRAM bit ONLY on clean completion
  LDA.w SprSubtype, X : CMP.b #!GW_SUB_MOUNTAIN : BEQ .set_mtn
    LDA.l GlaciaWitchesFlags : ORA.b #!GlaciaWitches_CourtyardDone : STA.l GlaciaWitchesFlags
    BRA .unlock_despawn
.set_mtn
  LDA.l GlaciaWitchesFlags : ORA.b #!GlaciaWitches_MountainDone : STA.l GlaciaWitchesFlags
.unlock_despawn
  JSR GlaciaWitches_ReleaseLocks
  STZ.w SprState, X
  RTS
}

; ------------------------------------------------------------------------------
; GlaciaWitches_IsPlayerInTriggerBox: Full 16-bit screen-safe courtyard/plaza
; trigger bounds (far clear of all 4 screen scroll seams).
; Entry: M=8, X=8, DBR=$00, X=sprite slot. Out: C=1 inside, C=0 outside.
; ------------------------------------------------------------------------------
GlaciaWitches_IsPlayerInTriggerBox:
{
  LDA.w SprSubtype, X : CMP.b #!GW_SUB_MOUNTAIN : BEQ .mtn_box

  ; OW $06 Glacia Estate Courtyard: LinkX in [$0C68..$0CE8], LinkY in [$00EE..$0126]
  REP #$20
  LDA.b $22 : CMP.w #$0C68 : BCC .no16
              CMP.w #$0CE9 : BCS .no16
  LDA.b $20 : CMP.w #$00EE : BCC .no16
              CMP.w #$0127 : BCS .no16
  SEP #$20
  SEC
  RTS

.mtn_box
  ; OW $07 SE Snow Plaza: LinkX in [$0F48..$0FB8], LinkY in [$012C..$0170]
  REP #$20
  LDA.b $22 : CMP.w #$0F48 : BCC .no16
              CMP.w #$0FB9 : BCS .no16
  LDA.b $20 : CMP.w #$012C : BCC .no16
              CMP.w #$0171 : BCS .no16
  SEP #$20
  SEC
  RTS

.no16
  SEP #$20
  CLC
  RTS
}

; ------------------------------------------------------------------------------
; Garnish FX helpers: temporarily offset controller SprX/SprY to Koume & Kotake
; screen-space world coordinates around vanilla garnish emitters, then restore.
; Preserves X.
; ------------------------------------------------------------------------------
GlaciaWitches_GetWitchOffsets:
; Out: $00-$01 = Koume dx, $02-$03 = Kotake dx, $04 = ground dy (signed 8-bit)
{
  LDA.w SprSubtype, X : CMP.b #!GW_SUB_MOUNTAIN : BEQ .mtn
    ; OW $06: center (10,17) -> Koume (8,18) dx=-24 (-$18), Kotake (13,18) dx=+56 (+$38), dy=+16 (+$10)
    REP #$20
    LDA.w #$FFE8 : STA.b $00             ; -$18 (tile 8 center = 128+8 = 136 vs 160)
    LDA.w #$0038 : STA.b $02             ; +$38 (tile 13 center = 208+8 = 216 vs 160)
    SEP #$20
    LDA.b #$10 : STA.b $04
    RTS
.mtn
    ; OW $07: center (24,21) -> Koume (22,21) dx=-24 (-$18), Kotake (26,21) dx=+40 (+$28), dy=0
    REP #$20
    LDA.w #$FFE8 : STA.b $00             ; -$18 (tile 22 center = 352+8 = 360 vs 384)
    LDA.w #$0028 : STA.b $02             ; +$28 (tile 26 center = 416+8 = 424 vs 384)
    SEP #$20
    LDA.b #$00 : STA.b $04
    RTS
}

GlaciaWitches_SpawnDualSparkles:
{
  ; Align with vanilla Sprite_SpawnSparkleGarnish ($1A & 3 == 0) check so each call emits
  LDA.b $1A : AND.b #$03 : BEQ .emit
    RTS
.emit
  JSR GlaciaWitches_GetWitchOffsets
  LDA.w SprX, X  : PHA
  LDA.w SprXH, X : PHA
  LDA.w SprY, X  : PHA
  LDA.w SprYH, X : PHA

  LDA.b $1A : AND.b #$04 : BNE .use_kotake
    LDA.b $00 : LDY.b $01
    BRA .apply_xy
.use_kotake
    LDA.b $02 : LDY.b $03
.apply_xy
  CLC : ADC.w SprX, X : STA.w SprX, X
  TYA : ADC.w SprXH, X : STA.w SprXH, X
  LDA.b $04 : SEC : SBC.w SprMiscA, X : STA.b $05
  LDA.b #$00 : BIT.b $05 : BPL + : LDA.b #$FF : +
  TAY
  LDA.b $05 : CLC : ADC.w SprY, X : STA.w SprY, X
  TYA : ADC.w SprYH, X : STA.w SprYH, X

  JSL Sprite_SpawnSparkleGarnish

  PLA : STA.w SprYH, X
  PLA : STA.w SprY, X
  PLA : STA.w SprXH, X
  PLA : STA.w SprX, X
  RTS
}

GlaciaWitches_SpawnDualPoofs:
{
  JSR GlaciaWitches_GetWitchOffsets
  LDA.w SprX, X  : PHA
  LDA.w SprXH, X : PHA
  LDA.w SprY, X  : PHA
  LDA.w SprYH, X : PHA

  ; Poof 1: Koume
  LDA.b $00 : CLC : ADC.w SprX, X : STA.w SprX, X
  LDA.b $01 : ADC.w SprXH, X : STA.w SprXH, X
  LDA.b $04 : SEC : SBC.w SprMiscA, X : STA.b $05
  LDA.b #$00 : BIT.b $05 : BPL + : LDA.b #$FF : +
  TAY
  LDA.b $05 : CLC : ADC.w SprY, X : STA.w SprY, X
  TYA : ADC.w SprYH, X : STA.w SprYH, X
  JSL Sprite_SpawnPoofGarnish

  ; Restore original Y before Kotake offset
  LDA.b 2, S : STA.w SprY, X
  LDA.b 1, S : STA.w SprYH, X
  LDA.b 4, S : CLC : ADC.b $02 : STA.w SprX, X
  LDA.b 3, S : ADC.b $03 : STA.w SprXH, X
  LDA.b $04 : SEC : SBC.w SprMiscA, X : STA.b $05
  LDA.b #$00 : BIT.b $05 : BPL + : LDA.b #$FF : +
  TAY
  LDA.b $05 : CLC : ADC.w SprY, X : STA.w SprY, X
  TYA : ADC.w SprYH, X : STA.w SprYH, X
  JSL Sprite_SpawnPoofGarnish

  PLA : STA.w SprYH, X
  PLA : STA.w SprY, X
  PLA : STA.w SprXH, X
  PLA : STA.w SprX, X
  RTS
}

; ------------------------------------------------------------------------------
; GlaciaWitches_Draw: Draws Koume (SP3) + Kotake (SP4) + twin shadows (10 OAM).
; Checks Sprite_PrepOamCoord & GlaciaWitches_VramState == 1 before writing OAM.
; Preserves X.
; ------------------------------------------------------------------------------
GlaciaWitches_Draw:
{
  LDA.l GlaciaWitches_VramState : CMP.b #$01 : BEQ .vram_ok
    RTS
.vram_ok
  JSL Sprite_PrepOamCoord : BCC .on_screen
    RTS
.on_screen
  ; Save 16-bit base screen coords ($06-$09) across Sprite_OAM_AllocateDeferToPlayer
  LDA.b $00 : STA.b $06
  LDA.b $01 : STA.b $07
  LDA.b $02 : STA.b $08
  LDA.b $03 : STA.b $09

  JSL Sprite_OAM_AllocateDeferToPlayer

  ; Load subtype anchor deltas into $00-$04 (Koume dx, Kotake dx, ground dy)
  JSR GlaciaWitches_GetWitchOffsets

  ; Compute gentle hover bob (+/-2 px): $0A = Koume bob, $0B = Kotake bob (phase+2)
  PHX
  LDA.w SprMiscC, X : LSR #3 : AND.b #$07 : TAX
  LDA.l GlaciaWitches_HoverSine, X : STA.b $0A
  TXA : EOR.b #$02 : TAX
  LDA.l GlaciaWitches_HoverSine, X : STA.b $0B
  PLX

  ; Vanish horizontal shimmer (+/-1 px on alternating flash steps)
  STZ.b $0C
  LDA.w SprAction, X : CMP.b #!GW_ACT_VANISH : BNE .no_shimmer
    LDA.l GlaciaWitches_FlashStep : AND.b #$01 : BEQ +
      LDA.b #$FF : STA.b $0C : BRA .no_shimmer
    +
    LDA.b #$01 : STA.b $0C
.no_shimmer

  LDY.b #$00

  ; === KOUME (West anchor, LW SP3) ===
  ; Screen X = $06/$07 + $00/$01 + shimmer ($0C signed)
  REP #$20
  LDA.b $0C : AND.w #$00FF : BIT.w #$0080 : BEQ + : ORA.w #$FF00 : +
  CLC : ADC.b $00 : CLC : ADC.b $06 : STA.b $00  ; reuse $00-$01 = Koume screen X
  ; Ground Y = $08/$09 + signext($04) -> $02-$03 (for shadow)
  LDA.b $04 : AND.w #$00FF : BIT.w #$0080 : BEQ + : ORA.w #$FF00 : +
  CLC : ADC.b $08 : STA.b $02
  SEP #$20

  ; Ground shadow first? No, body before shadow or shadow after? In ALTTP OAM slot 0 is frontmost!
  ; Draw Koume 4 pieces first, then Kotake 4 pieces, then BOTH ground shadows last (behind!)
  LDA.w SprMiscB, X : STA.b $0D                    ; Koume palette attr
  LDA.w SprMiscA, X : SEC : SBC.b $0A : STA.b $0E  ; Koume height = Z - bob
  JSR GlaciaWitches_DrawBodyQuad

  ; Save Koume ground X/Y in $00/$02? We'll draw Koume shadow right before Kotake moves $00/$02,
  ; OR emit shadow right after bodies if we save shadow coords; wait: shadows only collide
  ; with bodies if overlapping vertically -> drawing Koume shadow AFTER Kotake body is cleaner,
  ; OR just storing Koume shadow coords in $04/$05 / stack? Push 4 bytes!
  LDA.b $00 : PHA : LDA.b $01 : PHA
  LDA.b $02 : PHA : LDA.b $03 : PHA

  ; === KOTAKE (East anchor, LW SP4) ===
  ; Reload anchor offsets into $00-$04 briefly (need base $06-$09 untouched!)
  JSR GlaciaWitches_GetWitchOffsets
  REP #$20
  LDA.b $0C : AND.w #$00FF : BIT.w #$0080 : BEQ + : ORA.w #$FF00 : +
  EOR.w #$FFFF : INC A                           ; opposite shimmer for mirror symmetry
  CLC : ADC.b $02 : CLC : ADC.b $06 : STA.b $00  ; Kotake screen X
  LDA.b $04 : AND.w #$00FF : BIT.w #$0080 : BEQ + : ORA.w #$FF00 : +
  CLC : ADC.b $08 : STA.b $02                    ; Kotake ground Y
  SEP #$20

  LDA.w SprMiscD, X : STA.b $0D                    ; Kotake palette attr
  LDA.w SprMiscA, X : SEC : SBC.b $0B : STA.b $0E  ; Kotake height = Z - bob2
  JSR GlaciaWitches_DrawBodyQuad

  ; Draw Kotake ground shadow ($00/$01 = X, $02/$03 = GroundY)
  JSR GlaciaWitches_DrawGroundShadow

  ; Pop Koume ground coords & draw Koume ground shadow last (10 OAM pieces total)
  PLA : STA.b $03 : PLA : STA.b $02
  PLA : STA.b $01 : PLA : STA.b $00
  JSR GlaciaWitches_DrawGroundShadow

  RTS
}

; ------------------------------------------------------------------------------
; GlaciaWitches_DrawBodyQuad: Emit 4 16x16 OAM tiles for one witch.
; In: $00-$01 = witch screen X center, $02-$03 = ground screen Y,
;     $0D = OAM attr ($27/$29/flash), $0E = altitude Z (unsigned 0..80), Y = OAM idx.
; Out: Y advanced by 16 ($10). Preserves $00-$03, X.
; ------------------------------------------------------------------------------
GlaciaWitches_DrawBodyQuad:
{
  ; Body Y center = GroundY - altitude ($0E) -> $04-$05 (16-bit)
  REP #$20
  LDA.b $0E : AND.w #$00FF : STA.b $04
  LDA.b $02 : SEC : SBC.b $04 : STA.b $04
  SEP #$20

  ; 1. Top-Left: (X - 16, BodyY - 19), CHR $A0
  LDA.b #!GW_CHR_TOP_L : STA.b $0F
  REP #$20
  LDA.b $00 : SEC : SBC.w #$0010 : PHA
  LDA.b $04 : SEC : SBC.w #$0013 : PHA
  SEP #$20
  JSR GlaciaWitches_EmitOam16x16

  ; 2. Top-Right: (X + 0, BodyY - 19), CHR $A2
  LDA.b #!GW_CHR_TOP_R : STA.b $0F
  REP #$20
  LDA.b $00 : PHA
  LDA.b $04 : SEC : SBC.w #$0013 : PHA
  SEP #$20
  JSR GlaciaWitches_EmitOam16x16

  ; 3. Bot-Left: (X - 16, BodyY - 3), CHR $A4
  LDA.b #!GW_CHR_BOT_L : STA.b $0F
  REP #$20
  LDA.b $00 : SEC : SBC.w #$0010 : PHA
  LDA.b $04 : SEC : SBC.w #$0003 : PHA
  SEP #$20
  JSR GlaciaWitches_EmitOam16x16

  ; 4. Bot-Right: (X + 0, BodyY - 3), CHR $A6
  LDA.b #!GW_CHR_BOT_R : STA.b $0F
  REP #$20
  LDA.b $00 : PHA
  LDA.b $04 : SEC : SBC.w #$0003 : PHA
  SEP #$20
  JSR GlaciaWitches_EmitOam16x16
  RTS
}

; ------------------------------------------------------------------------------
; GlaciaWitches_DrawGroundShadow: Emit one 16x16 shadow tile ($6C Page 0) under witch.
; In: $00-$01 = X center, $02-$03 = Ground Y, Y = OAM byte idx.
; Out: Y += 4. Preserves $00-$03, X.
; ------------------------------------------------------------------------------
GlaciaWitches_DrawGroundShadow:
{
  LDA.b $0D : PHA
  LDA.b #!GW_PAL_SHADOW : STA.b $0D
  LDA.b #!GW_CHR_SHADOW : STA.b $0F
  REP #$20
  LDA.b $00 : SEC : SBC.w #$0008 : PHA
  LDA.b $02 : CLC : ADC.w #$0002 : PHA
  SEP #$20
  JSR GlaciaWitches_EmitOam16x16
  PLA : STA.b $0D
  RTS
}

; ------------------------------------------------------------------------------
; GlaciaWitches_EmitOam16x16: Clip and emit one 16x16 OAM slot cleanly.
; Stack at entry (top -> deeper): RTS_lo, RTS_hi, py_lo, py_hi, px_lo, px_hi
; Uses $0F = CHR, $0D = attr, Y = OAM byte index; returns Y += 4, pops px & py!
; Preserves X, $00-$0E.
; ------------------------------------------------------------------------------
GlaciaWitches_EmitOam16x16:
{
  ; Stack layout (1-based from SP):
  ;   1,S..2,S = return addr
  ;   3,S..4,S = py (16-bit signed screen Y)
  ;   5,S..6,S = px (16-bit signed screen X)
  REP #$20
  LDA.b 5, S                             ; px
  CLC : ADC.w #$0010 : CMP.w #$0110 : BCS .hide
  LDA.b 3, S                             ; py
  CLC : ADC.w #$0010 : CMP.w #$0100 : BCS .hide

  ; Visible: write X low, Y low, CHR, Attr, ext byte = ((px>>8)&1) | $02 (16x16)
  LDA.b 5, S
  SEP #$20
  STA.b ($90), Y : INY
  LDA.b 3, S
  STA.b ($90), Y : INY
  LDA.b $0F
  STA.b ($90), Y : INY
  LDA.b $0D
  STA.b ($90), Y

  PHY
  LDA.b 6, S : AND.b #$01 : ORA.b #$02 : STA.b $0F  ; borrow $0F for ext flags
  TYA : LSR #2 : TAY
  LDA.b $0F : STA.b ($92), Y
  PLY : INY
  BRA .pop_args

.hide
  SEP #$20
  LDA.b #$00 : STA.b ($90), Y : INY
  LDA.b #$F0 : STA.b ($90), Y : INY
  LDA.b #$00 : STA.b ($90), Y : INY
  STA.b ($90), Y
  PHY
  TYA : LSR #2 : TAY
  LDA.b #$02 : STA.b ($92), Y
  PLY : INY

.pop_args
  ; Pull return address into $0F/$04? Wait: preserve $04/$0E! Swap via registers!
  ; Since X must be preserved, use REP #$20 + stack move:
  ; Move 1,S..2,S down over 5,S..6,S cleanly using A (16-bit)
  REP #$20
  LDA.b 1, S : STA.b 5, S
  PLA : PLA                              ; drop 4 bytes -> SP points right at relocated return addr!
  SEP #$20
  RTS
}

GlaciaWitches_HoverSine:
  db $00, $01, $02, $01, $00, $FF, $FE, $FF

; 512 bytes: 8 top tiles $A0..$A7 (256 B) + 8 bottom tiles $B0..$B7 (256 B)
GlaciaWitches_GfxStart:
  incbin "Sprites/NPCs/Data/glacia_lw_witches.4bpp"
GlaciaWitches_GfxEnd:
assert GlaciaWitches_GfxEnd-GlaciaWitches_GfxStart == $0200
assert (GlaciaWitches_GfxStart>>16) == ((GlaciaWitches_GfxEnd-1)>>16)

GlaciaWitches_Bank6DEnd:
print "GlaciaWitches Bank $6D end PC: ", pc, " (", dec(GlaciaWitches_Bank6DEnd-GlaciaWitches_Bank6DStart), " bytes)"
assert pc() <= $6E0000, "GlaciaWitches exceeded Bank $6D ($6DCB00-$6DFFFF)"
pullpc

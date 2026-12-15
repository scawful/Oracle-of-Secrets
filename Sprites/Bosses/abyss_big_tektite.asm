; =========================================================
; Eon Abyss GBC Mini-Boss Dispatcher ($BE) & Big Tektite
;
; Resides strictly in ROM Bank $71 ($718000..) with 4BPP/LZ2 assets
; in Bank $72 ($728000..$72FFFF). Zero bytes in Bank $2B/$2C/$30-$32.
;
; Literal Sprite Art Credit:
;   DragonDePlatino (big_tektite_boss_dragondeplatino.png)
;
; Sprite ID: $BE (Sprite_BigTektite)
;   - $7EF3CA == #$40 (Eon Abyss):
;       Subtype $00 -> Big Tektite (this file)
;       Subtype $01 -> GBC Dodongo (Sprites/Bosses/abyss_gbc_minibosses.asm)
;       Subtype $02 -> GBC Kholdstare (Sprites/Bosses/abyss_gbc_minibosses.asm)
;       Subtype $03 -> GBC Gleeok (Sprites/Bosses/abyss_gbc_minibosses.asm)
;   - $7EF3CA != #$40 (Light World / Room $0007 Vitreous):
;       Cleanly delegates $BE to vanilla VitreousEye ($068F1C / $1DC21A).
;
; IMPORTANT 65816 / LoROM Contract (Bank $71):
;   Banks $40-$7D do NOT mirror LowRAM ($0000-$1FFF) or PPU/DMA IO.
;   NewSprTable/NewSprPrepTable call in with DBR=$30 (LowRAM mirrored).
;   NEVER execute `PHK : PLB` in Bank $71; keep caller's LowRAM DBR for
;   `.w $0xxx` sprite RAM & hardware IO, and read Bank $71/72 ROM tables
;   strictly with 24-bit `.l` long addressing.
; =========================================================

!SPRID              = Sprite_BigTektite ; $BE (Sprites/sprite_registry_ids.asm)
!NbrTiles           = 20  ; Reserves 21 OAM entries (19 max stomp + shadow + shock)
!Harmless           = 00
!HVelocity          = 00
!Health             = 24
!Damage             = 04  ; 1 full heart
!DeathAnimation     = 01  ; Handled explicitly via Boss Defeat Burst -> SprState 4
!ImperviousAll      = 00
!SmallShadow        = 00
!Shadow             = 00  ; Drawn dynamically with jump height scaling
!Palette            = 06  ; SP-6 ($7EC6C0/$7EC4C0)
!Hitbox             = 13  ; Large boss hitbox (32x32)
!Persist            = 01  ; Stay active across full boss arena
!Statis             = 00
!CollisionLayer     = 00
!CanFall            = 01  ; Boss does not fall into room pits during leap
!DeflectArrow       = 01
!WaterSprite        = 00
!Blockable          = 00
!Prize              = 00
!Sound              = 00
!Interaction        = 00
!Statue             = 00
!DeflectProjectiles = 00
!ImperviousArrow    = 00
!ImpervSwordHammer  = 00  ; Dynamic at runtime via SprDefl ($0CAA) bit 2
!Boss               = 01

%Set_Sprite_Properties(Sprite_AbyssBoss_Prep, Sprite_AbyssBoss_Long)

; Big Tektite pose IDs matching Generated/abyss_miniboss_data.asm
!BT_Pose_Crouch      = 0
!BT_Pose_WideIdle    = 1
!BT_Pose_EyeR        = 2
!BT_Pose_EyeDL       = 3
!BT_Pose_EyeDR       = 4
!BT_Pose_EyeBlink    = 5
!BT_Pose_Leap        = 6
!BT_Pose_StompLeft   = 7
!BT_Pose_StompRight  = 8

; Big Tektite action states (SprAction,X)
!BT_Act_Idle         = 0
!BT_Act_Telegraph    = 1
!BT_Act_Leap         = 2
!BT_Act_LandShock    = 3
!BT_Act_Vulnerable   = 4
!BT_Act_Dying        = 5

; VRAM kind IDs (AbyssBoss_LoadedKind)
!AbyssKind_None      = 0
!AbyssKind_Tektite   = 1
!AbyssKind_Dodongo   = 2
!AbyssKind_Khold     = 3
!AbyssKind_Gleeok    = 4
!AbyssKind_Manhandla = 5

; =========================================================
; Shared $BE Prep & Main Long Dispatch (Bank $71)
; Entry: M=8, X=8, DBR=$30 (LowRAM mirrored), X = sprite slot
; =========================================================

Sprite_AbyssBoss_Prep:
{
  LDA.l $7EF3CA : CMP.b #$40 : BEQ .abyss_ok
    JMP AbyssBoss_DelegateVitreousPrep
  .abyss_ok

  %BossPrep_DefeatedRemnant()

  LDA.b #$00 : STA.w SprHeight, X : STA.w SprHeightS, X
  STA.w SprMiscA, X : STA.w SprMiscB, X : STA.w SprMiscC, X
  STA.w SprMiscD, X : STA.w SprMiscE, X : STA.w SprMiscF, X
  STA.w SprFrame, X : STA.w SprAction, X : STA.w SprDeath, X

  ; Dispatch subtype prep
  LDA.w SprSubtype, X
  BEQ .prep_tektite
  CMP.b #$01 : BEQ .prep_dodongo
  CMP.b #$02 : BEQ .prep_khold
  CMP.b #$03 : BEQ .prep_gleeok
    ; Unknown subtype: default to Big Tektite safely
    STZ.w SprSubtype, X
  .prep_tektite
    JMP BigTektite_Prep
  .prep_dodongo
    JMP GbcDodongo_Prep
  .prep_khold
    JMP GbcKholdstare_Prep
  .prep_gleeok
    JMP GbcGleeok_Prep
}

; Restore vanilla $BE VitreousEye RAM properties and run VitEyePrep logic ($068F1C)
AbyssBoss_DelegateVitreousPrep:
{
  LDA.b #$00 : STA.w SprNbrOAM, X : STA.w SprHitbox, X : STA.w SprPause, X
  LDA.b #$30 : STA.w SprHealth, X
  LDA.b #$17 : STA.w SprBump, X
  LDA.b #$0B : STA.w SprGfxProps, X
  LDA.b #$01 : STA.w SprDefl, X
  STZ.w $0B6B, X : STZ.w $0BE0, X
  LDA.w $0403 : BPL .alive
    STZ.w SprState, X
  .alive
  RTL
}

Sprite_AbyssBoss_Long:
{
  LDA.l $7EF3CA : CMP.b #$40 : BEQ .abyss_ok
    JML $1DC21A ; Vanilla $BE VitreousEye main routine
  .abyss_ok

  %BossLong_DefeatedRemnant()

  ; Keep SP-6 palette alive across room transitions/pause/fairy revivals
  JSR AbyssBoss_SyncPaletteSentinel

  ; Dispatch subtype
  LDA.w SprSubtype, X
  BEQ .main_tektite
  CMP.b #$01 : BEQ .main_dodongo
  CMP.b #$02 : BEQ .main_khold
  CMP.b #$03 : BEQ .main_gleeok
  .main_tektite
    JMP BigTektite_Long
  .main_dodongo
    JMP GbcDodongo_Long
  .main_khold
    JMP GbcKholdstare_Long
  .main_gleeok
    JMP GbcGleeok_Long
}

; =========================================================
; Shared VRAM Uploader & NMI Fallback (Strictly $7EF3CA == #$40)
; Uploads 4BPP sprite graphics to VRAM $5800..$5FFF (Slots 2 & 3)
; without colliding with Core/nmi_arbiter.asm Slot 1 ($5400-$56FF).
; =========================================================

; In: A = !AbyssKind_* (1..4). Preserves X.
AbyssBoss_EnsureVram:
{
  STA.b $0E
  LDA.l $7EF3CA : CMP.b #$40 : BEQ +
    RTS
  +
  ; Check if already uploaded (or actively NMI-streaming) for this room & kind
  LDA.l AbyssBoss_LoadedKind : CMP.b $0E : BNE .upload
  REP #$20
  LDA.b $A0 : CMP.l AbyssBoss_LastRoom
  SEP #$20
  BNE .upload
  LDA.l AbyssBoss_NmiState
  BEQ .upload ; 0 = needs upload; 1 = done; <0 ($80+) = NMI stream in progress
    RTS

  .upload
  LDA.b $0E
  JSR AbyssBoss_ApplyPaletteForKind

  ; Stamp room & kind
  LDA.b $0E : STA.l AbyssBoss_LoadedKind
  REP #$20
  LDA.b $A0 : STA.l AbyssBoss_LastRoom
  SEP #$20

  ; Fast-path DMA ONLY if INIDISPQ ($13) is already in forced blank (bit 7 set)
  LDA.b $13 : BPL .arm_nmi
    PHX
    REP #$20
    LDA.b $0E : AND.w #$00FF : DEC A : ASL A : TAX
    LDA.w #$5800 : STA.w $2116
    LDA.w #$1801 : STA.w $4300
    LDA.l AbyssBoss_VramSrcLo, X : STA.w $4302
    LDA.l AbyssBoss_VramSizeBytes, X : STA.w $4305
    SEP #$20
    LDA.b #$80 : STA.w $2115
    LDA.l AbyssBoss_VramSrcBank, X : STA.w $4304
    LDA.b #$01 : STA.w $420B
    LDA.b #$01 : STA.l AbyssBoss_NmiState
    PLX
    RTS

  .arm_nmi
  ; Active display: stage 256 B/frame NMI stream in MidframeGuards_NmiDispatch
  LDA.b #$80 : STA.l AbyssBoss_NmiState
  RTS
}

; Long hook called from MidframeGuards_NmiDispatch (Bank $69) when AbyssBoss_NmiState < 0.
; Entry: M=8, X=16, DBR=$00, VMAIN=$80, DMA0=$1801.
; Exit : Carry set if DMA ran (sets Nmi_CustomDmaUsed = 1), Carry clear otherwise.
AbyssBoss_NmiUpload:
{
  LDA.l $7EF3CA : CMP.b #$40 : BEQ .abyss_ok
    LDA.b #$00 : STA.l AbyssBoss_NmiState
    CLC
    RTL
  .abyss_ok
  LDA.l AbyssBoss_NmiState : BMI + : BRL .none : +
  AND.b #$7F
  PHA ; stage (0..15)
  LDA.l AbyssBoss_LoadedKind : BEQ .abort
  CMP.b #$06 : BCS .abort
  DEC A
  REP #$20
  AND.w #$00FF : ASL A : TAX
  LDA.l AbyssBoss_VramStageMax, X : STA.b $00
  SEP #$20
  PLA : PHA ; reload stage (0..31)
  CMP.b $00 : BCS .finish_stream

  if defined("NMI_ARBITER_DEFINED")
    REP #$20 : LDA.w #$0100 : JSL NmiArbiter_TrySpend|$800000 : SEP #$20
    BCC +
      PLA : CLC : RTL
    +
    PLA : PHA ; restore stage in A after TrySpend
  endif

  ; Compute VRAM dest = VramDestWord[kind] + stage * $0080 (words)
  ; Compute ROM src  = VramSrcLo[kind] + stage * $0100 (bytes)
  REP #$20
  AND.w #$00FF : XBA : STA.b $02 ; stage * $0100
  LSR A : CLC : ADC.l AbyssBoss_VramDestWord, X : STA.w $2116
  LDA.l AbyssBoss_VramSrcLo, X : CLC : ADC.b $02 : STA.w $4302
  LDA.w #$0100 : STA.w $4305
  SEP #$20
  LDA.l AbyssBoss_VramSrcBank, X : STA.w $4304
  LDA.b #$01 : STA.w $420B

  PLA : INC A
  CMP.b $00 : BCS .done_all
    ORA.b #$80 : STA.l AbyssBoss_NmiState
    SEC
    RTL
  .done_all
    LDA.b #$01 : STA.l AbyssBoss_NmiState
    SEC
    RTL

  .finish_stream
  PLA
  LDA.b #$01 : STA.l AbyssBoss_NmiState
  CLC
  RTL

  .abort
  PLA
  .none
  LDA.b #$00 : STA.l AbyssBoss_NmiState
  CLC
  RTL
}

; Indexed by (AbyssKind - 1) * 2 = 0 (Tektite), 2 (Dodongo), 4 (Khold), 6 (Gleeok), 8 (Manhandla)
AbyssBoss_VramSrcLo:
  dw BigTektite_Vram4bpp, GbcDodongo_Vram4bpp, GbcKholdstare_Vram4bpp, GbcGleeok_Vram4bpp, GbcManhandla_Vram4bpp
AbyssBoss_VramSrcBank:
  dw BigTektite_Vram4bpp>>16, GbcDodongo_Vram4bpp>>16, GbcKholdstare_Vram4bpp>>16, GbcGleeok_Vram4bpp>>16, GbcManhandla_Vram4bpp>>16
AbyssBoss_VramSizeBytes:
  dw $1000, $0800, $1000, $0800, $1000
AbyssBoss_VramStageMax:
  dw $0010, $0008, $0010, $0008, $0010
AbyssBoss_VramDestWord:
  dw $5800, $5800, $5800, $5800, $5800

; =========================================================
; Shared SP-6 Palette Loader ($7EC6C2..DE & $7EC4C2..DE)
; =========================================================

; In: A = palette kind (1=Tektite, 2=Dodongo, 3=Khold, 4=Gleeok, 5=Manhandla, $81=TektiteAngry)
; Preserves X.
AbyssBoss_ApplyPaletteForKind:
{
  STA.l AbyssBoss_PalKind
  PHX
  CMP.b #$81 : BEQ .angry_bt
  CMP.b #$01 : BEQ .pal_bt
  CMP.b #$02 : BEQ .pal_dod
  CMP.b #$03 : BEQ .pal_khold
  CMP.b #$04 : BEQ .pal_gleeok
  CMP.b #$05 : BEQ .pal_manh
  BRA .out

  .angry_bt
    REP #$20
    LDA.w #BigTektite_AngryPalette : BRA .copy
  .pal_bt
    REP #$20
    LDA.w #BigTektite_Palette : BRA .copy
  .pal_dod
    REP #$20
    LDA.w #GbcDodongo_Palette : BRA .copy
  .pal_khold
    REP #$20
    LDA.w #GbcKholdstare_Palette : BRA .copy
  .pal_gleeok
    REP #$20
    LDA.w #GbcGleeok_Palette : BRA .copy
  .pal_manh
    REP #$20
    LDA.w #GbcManhandla_Palette

  .copy
  ; Source addr in Bank $71 -> $00/$01/$02
  STA.b $00
  SEP #$20
  LDA.b #BigTektite_Palette>>16 : STA.b $02
  REP #$20
  LDY.b #$1C
  .loop
    LDA.b [$00], Y
    PHY
    TYX
    STA.l $7EC4C2, X
    STA.l $7EC6C2, X
    PLY
    DEY #2
  BPL .loop
  SEP #$20
  INC.b $15
  .out
  PLX
  RTS
}

AbyssBoss_SyncPaletteSentinel:
{
  LDA.l AbyssBoss_PalKind : BEQ .done
  PHX ; Preserve sprite slot index X across table lookup!
  ; Verify color 1 ($0000 black outline) or color 2 still matches SP-6
  REP #$20
  LDA.l $7EC6C2 : BNE .resync
  LDA.l AbyssBoss_PalKind : AND.w #$00FF
  CMP.w #$0081 : BNE .check_norm
    LDA.l BigTektite_AngryPalette+2 : CMP.l $7EC6C4 : BNE .resync
    BRA .ok
  .check_norm
  DEC A : ASL A : TAX
  LDA.l .color2_tbl, X : CMP.l $7EC6C4 : BNE .resync
  .ok
  SEP #$20
  PLX
  .done
  RTS

  .resync
  PLX
  SEP #$20
  LDA.l AbyssBoss_PalKind
  JMP AbyssBoss_ApplyPaletteForKind

  .color2_tbl
  dw $7E03 ; Tektite blue (pal word 2 -> Wait! BigTektite_Palette+2 is index 2!)
  dw $7FFF ; Dodongo white
  dw $7FFF ; Kholdstare white
  dw $7FFF ; Gleeok white
  dw $7FFF ; Manhandla white
}

; Shared quake ticker (safe without touching BossKit_FrameEnd line counter)
AbyssBoss_TickQuake:
{
  LDA.l AbyssBoss_ShockTimer : BEQ +
    DEC A : STA.l AbyssBoss_ShockTimer
  +
  LDA.l AbyssBoss_QuakeTimer : BEQ .done
    DEC A : STA.l AbyssBoss_QuakeTimer : BNE .shake
      REP #$20
      STZ.w $011A : STZ.w $011C
      SEP #$20
      RTS
    .shake
    PHX
    REP #$20
    LDA.b $1A : AND.w #$0001 : ASL A : TAX
    LDA.l $01C961, X : STA.w $011A
    LDA.l $01C965, X : STA.w $011C
    SEP #$20
    PLX
  .done
  RTS
}

; =========================================================
; BIG TEKTITE MINI-BOSS ($BE Subtype $00)
; =========================================================

BigTektite_Prep:
{
  TXA : STA.l AbyssBoss_ActiveSlot
  LDA.b #!AbyssKind_Tektite : JSR AbyssBoss_EnsureVram
  LDA.b #!BT_Act_Idle : STA.w SprAction, X
  LDA.b #!BT_Pose_WideIdle : STA.w SprFrame, X
  LDA.b #$38 : STA.w SprTimerA, X
  LDA.b #$18 : STA.w SprHealth, X
  LDA.b #$00 : STA.w SprHeight, X : STA.w SprMiscD, X : STA.w SprMiscE, X
  ; Armored on spawn ($0CAA bit 2 = sword/hammer tink!)
  LDA.w SprDefl, X : ORA.b #$04 : STA.w SprDefl, X
  RTL
}

BigTektite_Long:
{
  TXA : STA.l AbyssBoss_ActiveSlot
  LDA.b #!AbyssKind_Tektite : JSR AbyssBoss_EnsureVram
  JSR BigTektite_Draw
  JSL Sprite_CheckActive : BCC .inactive
    JSR BigTektite_Main
    JSR AbyssBoss_TickQuake
  .inactive
  RTL
}

BigTektite_Main:
{
  ; Contact damage when alive & low/mid height (skip when way up high airborne >= 26)
  LDA.w SprAction, X : CMP.b #!BT_Act_Dying : BEQ .skip_contact
    LDA.w SprHeight, X : CMP.b #$1A : BCS .skip_contact
      JSL Sprite_CheckDamageToPlayer
  .skip_contact

  ; Sword / Weapon interaction (armored bounce vs open-eye damage)
  LDA.w SprAction, X : CMP.b #!BT_Act_Dying : BEQ .skip_dmg
    LDA.w SprHealth, X : PHA ; 2,S = prev_hp (Sprite_CheckDamageFromPlayer clobbers $0D)
    LDA.w SprDefl, X : PHA   ; 1,S = prev_defl
    JSL Sprite_CheckDamageFromPlayer
    PLA : AND.b #$04 : BNE .armored_check
      ; Vulnerable Eye-Open phase: check if HP dropped!
      LDA.w SprHealth, X : BEQ .trigger_death : BMI .trigger_death
      CMP.b 1, S : BEQ .pop_skip_dmg
        ; Credited hit! Flash + recoil + pain SFX + cut vulnerable window short on 2nd hit
        LDA.b #$18 : STA.w SprDeath, X
        LDA.b #$21 : JSL SpriteSFX_QueueSFX2WithPan
      .pop_skip_dmg
      PLA
      BRA .skip_dmg

    .armored_check
    ; Ensure HP cannot drop during armored phase even if hit
    PLA : STA.w SprHealth, X
    BRA .skip_dmg

  .trigger_death
    PLA
    STZ.w SprHealth, X
    LDA.b #!BT_Act_Dying : STA.w SprAction, X
    LDA.b #$28 : STA.w SprTimerA, X
    STZ.w SprXSpeed, X : STZ.w SprYSpeed, X
    LDA.b #$01 : JSR AbyssBoss_ApplyPaletteForKind
    RTS
  .skip_dmg

  ; Dispatch current action state
  LDA.w SprAction, X
  ASL A
  PHX
  TAX
  REP #$20
  LDA.l .states, X : STA.b $06
  SEP #$20
  PLX
  JMP ($0006)

  .states
  dw BigTektite_StateIdle
  dw BigTektite_StateTelegraph
  dw BigTektite_StateLeap
  dw BigTektite_StateLandShock
  dw BigTektite_StateVulnerable
  dw BigTektite_StateDying
}

; State 0: Idle / Scurry + Eye pupil tracking Link (armored)
BigTektite_StateIdle:
{
  LDA.w SprDefl, X : ORA.b #$04 : STA.w SprDefl, X
  LDA.l AbyssBoss_PalKind : CMP.b #$01 : BEQ +
    LDA.b #$01 : JSR AbyssBoss_ApplyPaletteForKind
  +
  ; Scurry bursts toward Link every 16 frames
  LDA.w SprTimerA, X : AND.b #$0F : BNE .move
    LDA.b #$10 : JSL Sprite_ProjectSpeedTowardsPlayer
    LDA.b $01 : STA.w SprXSpeed, X
    LDA.b $00 : STA.w SprYSpeed, X
  .move
  JSL Sprite_CheckTileCollision : BEQ .no_wall
    ; Bounce cleanly off dungeon walls
    LDA.w SprCollision, X : AND.b #$03 : BEQ +
      LDA.w SprXSpeed, X : EOR.b #$FF : INC A : STA.w SprXSpeed, X
    +
    LDA.w SprCollision, X : AND.b #$0C : BEQ .no_wall
      LDA.w SprYSpeed, X : EOR.b #$FF : INC A : STA.w SprYSpeed, X
  .no_wall
  JSL Sprite_MoveLong

  ; Animate stance wide_idle <-> crouch + pupil tracking Link
  LDA.w SprTimerA, X : AND.b #$08 : BEQ .crouch_pose
    JSR BigTektite_PickEyePoseTowardLink
    BRA .check_done
  .crouch_pose
    LDA.b #!BT_Pose_Crouch : STA.w SprFrame, X
  .check_done
  LDA.w SprTimerA, X : BNE .wait
    LDA.b #!BT_Act_Telegraph : STA.w SprAction, X
    LDA.b #$24 : STA.w SprTimerA, X
    STZ.w SprXSpeed, X : STZ.w SprYSpeed, X
    LDA.b #!BT_Pose_Crouch : STA.w SprFrame, X
  .wait
  RTS
}

; Pick eye tracking pose (WideIdle / EyeR / EyeDL / EyeDR) toward Link
BigTektite_PickEyePoseTowardLink:
{
  JSL Sprite_DirectionToFacePlayer ; Y = 0(R), 1(L), 2(D), 3(U)
  TYA
  BEQ .right
  CMP.b #$01 : BEQ .left
  CMP.b #$02 : BEQ .down
    LDA.b #!BT_Pose_WideIdle : STA.w SprFrame, X
    RTS
  .right
    LDA.b #!BT_Pose_EyeR : STA.w SprFrame, X
    RTS
  .left
    LDA.b #!BT_Pose_EyeDL : STA.w SprFrame, X
    RTS
  .down
    LDA.b #!BT_Pose_EyeDR : STA.w SprFrame, X
    RTS
}

; State 1: Telegraph Crouch windup (tremors before launch)
BigTektite_StateTelegraph:
{
  LDA.b #!BT_Pose_Crouch : STA.w SprFrame, X
  ; Subtle 1px windup quiver via SprX nudge
  LDA.w SprTimerA, X : BNE .hold
    ; Launch high arc leap toward Link!
    LDA.b #$18 : JSL Sprite_ProjectSpeedTowardsPlayer
    LDA.b $01 : STA.w SprXSpeed, X
    LDA.b $00 : STA.w SprYSpeed, X
    LDA.b #$00 : STA.w SprHeight, X : STA.w SprMiscE, X
    LDA.b #$38 : STA.w SprMiscD, X ; Z velocity (+3.5 px/f scaled /16)
    LDA.b #!BT_Pose_Leap : STA.w SprFrame, X
    LDA.b #!BT_Act_Leap : STA.w SprAction, X
    LDA.b #$20 : JSL SpriteSFX_QueueSFX2WithPan
  .hold
  RTS
}

; State 2: High Arc Leap (SprHeight parabolic curve + 80x48 wide stomp frame!)
BigTektite_StateLeap:
{
  JSL Sprite_CheckTileCollision : BEQ +
    LDA.w SprCollision, X : AND.b #$03 : BEQ ++
      STZ.w SprXSpeed, X
    ++
    LDA.w SprCollision, X : AND.b #$0C : BEQ +
      STZ.w SprYSpeed, X
  +
  JSL Sprite_MoveLong

  ; Integrate 16-bit fixed-point Z: SprMiscD = signed Z vel (/16), SprHeight = integer height
  LDA.w SprMiscD, X
  REP #$20
  AND.w #$00FF : CMP.w #$0080 : BCC +
    ORA.w #$FF00
  +
  ASL #4 : STA.b $00 ; vel * 16 in 8.8 subpixels
  SEP #$20
  LDA.w SprMiscE, X : STA.b $02
  LDA.w SprHeight, X : STA.b $03
  REP #$20
  LDA.b $02 : CLC : ADC.b $00
  BMI .landed
  STA.b $02
  SEP #$20
  LDA.b $02 : STA.w SprMiscE, X
  LDA.b $03 : STA.w SprHeight, X

  ; Gravity -= 2 per frame
  LDA.w SprMiscD, X : SEC : SBC.b #$02 : STA.w SprMiscD, X

  ; Choose Leap (< 20px height) vs Wide Stomp (>= 20px height, facing Link!)
  LDA.w SprHeight, X : CMP.b #$14 : BCC .low_leap
    JSL Sprite_IsToRightOfPlayer ; Y = 0 if boss right of Link (face left), 1 if face right
    TYA : BNE .face_right
      LDA.b #!BT_Pose_StompLeft : STA.w SprFrame, X
      RTS
    .face_right
      LDA.b #!BT_Pose_StompRight : STA.w SprFrame, X
      RTS
  .low_leap
    LDA.b #!BT_Pose_Leap : STA.w SprFrame, X
    RTS

  .landed
  SEP #$20
  STZ.w SprHeight, X : STZ.w SprMiscE, X : STZ.w SprMiscD, X
  STZ.w SprXSpeed, X : STZ.w SprYSpeed, X
  LDA.b #!BT_Act_LandShock : STA.w SprAction, X
  LDA.b #$10 : STA.w SprTimerA, X
  LDA.b #$12 : STA.l AbyssBoss_QuakeTimer
  LDA.b #$16 : STA.l AbyssBoss_ShockTimer
  LDA.w SprX, X : STA.l AbyssBoss_ShockX
  LDA.w SprXH, X : STA.l AbyssBoss_ShockX+1
  LDA.w SprY, X : STA.l AbyssBoss_ShockY
  LDA.w SprYH, X : STA.l AbyssBoss_ShockY+1
  LDA.b #!BT_Pose_Crouch : STA.w SprFrame, X
  LDA.b #$22 : JSL SpriteSFX_QueueSFX3WithPan
  RTS
}

; State 3: Heavy Land Shockwave (screen quake + shockwave crush box)
BigTektite_StateLandShock:
{
  LDA.b #!BT_Pose_Crouch : STA.w SprFrame, X
  LDA.w SprTimerA, X : BNE .stay
    ; Transition into Eye-Open Vulnerable phase!
    LDA.b #!BT_Act_Vulnerable : STA.w SprAction, X
    LDA.b #$64 : STA.w SprTimerA, X ; 100 frames punish window
    LDA.w SprDefl, X : AND.b #$FB : STA.w SprDefl, X ; Clear bit 2 -> sword deals damage!
    LDA.b #$81 : JSR AbyssBoss_ApplyPaletteForKind  ; Crimson angry eye-open palette
  .stay
  RTS
}

; State 4: Eye-Open Vulnerable Phase (eye blinks & tracks, takes real sword damage!)
BigTektite_StateVulnerable:
{
  ; Cycle eye-open tracking <-> blink every 16 frames
  LDA.w SprTimerA, X : AND.b #$10 : BNE .blink
    JSR BigTektite_PickEyePoseTowardLink
    BRA .check_end
  .blink
    LDA.b #!BT_Pose_EyeBlink : STA.w SprFrame, X
  .check_end
  LDA.w SprTimerA, X : BNE .wait
    ; Close armor & resume scurry cycle
    LDA.w SprDefl, X : ORA.b #$04 : STA.w SprDefl, X
    LDA.b #$01 : JSR AbyssBoss_ApplyPaletteForKind
    LDA.b #!BT_Act_Idle : STA.w SprAction, X
    LDA.b #$3C : STA.w SprTimerA, X
  .wait
  RTS
}

; State 5: Boss Defeat Burst (flashing death shudder -> SpriteState 4 multi-explosion)
BigTektite_StateDying:
{
  LDA.w SprTimerA, X : BEQ .explode
    AND.b #$06 : STA.w SprDeath, X
    LDA.b #!BT_Pose_EyeBlink : STA.w SprFrame, X
    RTS
  .explode
  LDA.b #$04 : STA.w SprState, X
  STZ.w SprFrame, X
  STZ.w SprDeath, X
  LDA.b #$FF : STA.w SprTimerA, X : STA.w SprDeath, X
  STZ.w $012F
  %SetBossDefeated()
  LDA.b #$22 : JSL SpriteSFX_QueueSFX3WithPan
  RTS
}

; =========================================================
; Big Tektite Multi-Tile OAM Metasprite Draw + Shadow + Shockwave
; =========================================================

BigTektite_Draw:
{
  JSL Sprite_PrepOamCoord
  JSL Sprite_OAM_AllocateDeferToPlayer

  ; Windup shudder offset during Telegraph crouch
  LDA.w SprAction, X : CMP.b #!BT_Act_Telegraph : BNE .no_quiver
    LDA.w SprTimerA, X : AND.b #$02 : BEQ .no_quiver
      REP #$20
      LDA.b $00 : INC A : STA.b $00
      SEP #$20
  .no_quiver

  ; Hit flash XOR palette mask ($02) when SprDeath ($0EF0,X) is active
  LDA.b #$00 : STA.b $08
  LDA.w SprDeath, X : BEQ +
    AND.b #$02 : BEQ +
      LDA.b #$02 : STA.b $08 ; flips pal 6 ($0C) <-> pal 7 ($0E) cleanly
  +

  LDA.w SprFrame, X
  PHX
  REP #$30
  AND.w #$00FF : TAX
  LDA.l BigTektite_PoseCount, X : AND.w #$00FF : STA.b $0A ; count - 1
  TXA : ASL A : TAX
  LDA.l BigTektite_PoseStart, X : STA.b $06
  LDY.w #$0000

  .nextTile
    REP #$20
    LDA.b $0A : CLC : ADC.b $06 : TAX
    LDA.l BigTektite_OamDx, X : AND.w #$00FF : CMP.w #$0080 : BCC +
      ORA.w #$FF00
    +
    CLC : ADC.b $00 : STA.b ($90), Y
    AND.w #$0100 : STA.b $0E
    INY
    LDA.l BigTektite_OamDy, X : AND.w #$00FF : CMP.w #$0080 : BCC +
      ORA.w #$FF00
    +
    CLC : ADC.b $02 : STA.b ($90), Y
    CLC : ADC.w #$0010 : CMP.w #$0100
    SEP #$20
    BCC .on_screen_y
      LDA.b #$F0 : STA.b ($90), Y
    .on_screen_y
    INY
    LDA.l BigTektite_OamChr, X : STA.b ($90), Y
    INY
    LDA.l BigTektite_OamProp, X : EOR.b $08 : STA.b ($90), Y
    PHY
    REP #$20
    TYA : LSR #2 : TAY
    SEP #$20
    LDA.l BigTektite_OamSize, X : ORA.b $0F : STA.b ($92), Y
    PLY : INY
    DEC.b $0A
  BPL .nextTile

  ; Restore M=8, X=8 before pulling 8-bit sprite slot X!
  SEP #$30
  PLX
  LDA.w SprHeight, X : BEQ .hide_extra
    ; Ground Y = $02 + SprHeight - 4 (note Sprite_PrepOamCoord subtracted SprHeight from $02!)
    REP #$20
    AND.w #$00FF : CLC : ADC.b $02 : CLC : ADC.w #$0002 : STA.b $0C
    LDA.b $00 : SEC : SBC.w #$0008 : STA.b ($90), Y
    AND.w #$0100 : STA.b $0E
    INY
    LDA.b $0C : STA.b ($90), Y
    CLC : ADC.w #$0010 : CMP.w #$0100
    SEP #$20
    BCC .shadow_y_ok
      LDA.b #$F0 : STA.b ($90), Y
    .shadow_y_ok
    INY
    LDA.b #$6C : STA.b ($90), Y ; Vanilla big-shadow char on nametable 0
    INY
    LDA.b #$24 : STA.b ($90), Y ; Prio 2, pal 2, nametable 0
    PHY
    TYA : LSR #2 : TAY
    LDA.b #$02 : ORA.b $0F : STA.b ($92), Y
    PLY : INY
    BRA .shock_ring

  .hide_extra
  LDA.b #$F0 : INY : STA.b ($90), Y : DEY : INY #4

  .shock_ring
  LDA.l AbyssBoss_ShockTimer : BEQ .hide_shock
    ; Small shockwave puff spark beside landing site
    LDA.b $1A : AND.b #$02 : BEQ .hide_shock
      REP #$20
      LDA.b $00 : SEC : SBC.w #$0014 : STA.b ($90), Y
      AND.w #$0100 : STA.b $0E
      INY
      LDA.b $02 : CLC : ADC.w #$0006 : STA.b ($90), Y
      CLC : ADC.w #$0010 : CMP.w #$0100
      SEP #$20
      BCC +
        LDA.b #$F0 : STA.b ($90), Y
      +
      INY
      LDA.b #$46 : STA.b ($90), Y
      INY
      LDA.b #$24 : STA.b ($90), Y
      PHY
      TYA : LSR #2 : TAY
      LDA.b #$00 : ORA.b $0F : STA.b ($92), Y
      PLY
      RTS
  .hide_shock
  INY : LDA.b #$F0 : STA.b ($90), Y
  RTS
}

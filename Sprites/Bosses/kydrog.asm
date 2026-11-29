; =========================================================
; Kydrog NPC (Intro Cutscene)
;
; NARRATIVE ROLE: The Pirate King who kidnaps Farore and banishes Link
;   to the Eon Abyss. This is the NPC/cutscene version - not the boss.
;   Kydrog was a Hylian garrison knight, Farore's chosen guardian of the
;   Abyss prison; the prison corrupted him decades ago. He spares Impa as a
;   messenger to Zelda in $21. Canon: Docs/Planning/Status/decisions.org
;   ("Villain chain").
;
; TERMINOLOGY: "Kydrog" = KydrogNPC (NPC form)
;   - "Pirate King" - his self-styled title
;   - "Fallen Knight" - his true origin (revealed in Dream 1, after the
;     Shrine of Wisdom)
;   - See kydrog_boss.asm for D7 boss fight
;   - See kydreeok.asm for his Abyss form (the prison's corruption of him,
;     fought in D8); Ganon is the final fight after it
;
; TRIGGER: Spawns at Maku Tree area (LW 0x2A) during intro
;   - Despawns permanently after encounter ($7EF300 = 1)
;
; STATES:
;   0: StartCutscene - Auto-walk Link north, play music
;   1: AttractPlayer - Timer countdown, show message 0x21
;   2: SpawnOffspring - Update Farore's story flag ($B6)
;   3: WarpPlayerAway - Banish to Eon Abyss (DW 0x20)
;
; MESSAGES:
;   0x21 - Intro confrontation ("Well, well, what a surprise!")
;
; FLAGS WRITTEN:
;   $7EF300 = 1 - KydrogFaroreRemoved (prevents respawn)
;   $7EF303 = 0 - InCutScene cleared
;   $7EF3C6 |= 0x04 - OOSPROG2 bit 2 (Kydrog encounter done)
;   $7EF3CA ^= 0x40 - Toggle Dark World flag
;   $7EF3CC = 0 - Remove Impa follower
;
; FLAGS READ:
;   $7EF300 - If set, sprite is killed in Prep
;
; RELATED:
;   - farore.asm (captured by Kydrog, uses $B6 story state)
;   - impa.asm (follower removed during warp)
;   - maku_tree.asm (same area, appears after Kydrog gone)
;   - Docs/Planning/Status/decisions.org (story rulings)
;
; LORE HOOK: Message 0x21 contains "cast away to the Eon Abyss,
;   just as I was" - hints at his fallen hero origin.
;
; TODO: Implement "Fallen Knight" transition logic where his palette 
;       changes as his armor breaks (visual storytelling).
; =========================================================
; Cutscene Kydrog Sprite Properties
; =========================================================

!SPRID              = Sprite_KydrogNPC
!NbrTiles           = 14  ; 15 OAM slots max (Kydrog 0x43 WalkNorth B frame uses 15 tiles)
!Harmless           = 01  ; 00 = Sprite is Harmful,  01 = Sprite is Harmless
!HVelocity          = 00  ; Is your sprite going super fast? put 01 if it is
!Health             = 0   ; Number of Health the sprite have
!Damage             = 0   ; (08 is a whole heart), 04 is half heart
!DeathAnimation     = 00  ; 00 = normal death, 01 = no death animation
!ImperviousAll      = 00  ; 00 = Can be attack, 01 = attack will clink on it
!SmallShadow        = 00  ; 01 = small shadow, 00 = no shadow
!Shadow             = 00  ; 00 = don't draw shadow, 01 = draw a shadow
!Palette            = 0   ; Unused in this template (can be 0 to 7)
!Hitbox             = 0   ; 00 to 31, can be viewed in sprite draw tool
!Persist            = 01  ; 01 = Kydrog stays active while staged off-screen south
!Statis             = 00  ; 00 = is sprite is alive?, (kill all enemies room)
!CollisionLayer     = 00  ; 01 = will check both layer for collision
!CanFall            = 00  ; 01 sprite can fall in hole, 01 = can't fall
!DeflectArrow       = 00  ; 01 = deflect arrows
!WaterSprite        = 00  ; 01 = can only walk shallow water
!Blockable          = 00  ; 01 = can be blocked by link's shield?
!Prize              = 0   ; 00-15 = the prize pack the sprite will drop from
!Sound              = 00  ; 01 = Play different sound when taking damage
!Interaction        = 00  ; ?? No documentation
!Statue             = 00  ; 01 = Sprite is statue
!DeflectProjectiles = 00  ; 01 = Sprite will deflect ALL projectiles
!ImperviousArrow    = 00  ; 01 = Impervious to arrows
!ImpervSwordHammer  = 00  ; 01 = Impervious to sword and hammer attacks
!Boss               = 00  ; 00 = normal sprite, 01 = sprite is a boss

%Set_Sprite_Properties(Sprite_Kydrog_Prep, Sprite_Kydrog_Long)

Sprite_Kydrog_Long:
{
  PHB : PHK : PLB
  if !ENABLE_GLADE_AMBUSH == 1
    LDA.w SprSubtype, X : BEQ .kydrog
      JSR KydrogStal_Draw
      JSL Sprite_CheckActive : BCC .SpriteIsNotActive
        LDA.w SprSubtype, X : CMP.b #$02 : BEQ .patrol
        JSR KydrogStal_Main
        BRA .SpriteIsNotActive
      .patrol
        JSR KydrogPatrol_Main
        BRA .SpriteIsNotActive
    .kydrog
    LDA.w SprMiscC, X : BEQ .skip_4bpp
      CMP.b #$01 : BEQ .slot1_4bpp
        LDA.b #$00 : BRA .do_ensure_4bpp
      .slot1_4bpp
        LDA.b #$01
      .do_ensure_4bpp
      JSL Kydrog4bpp_EnsureNpcLoaded|$800000
    .skip_4bpp
  else
    LDA.b #$00 : JSL Kydrog4bpp_EnsureNpcLoaded|$800000
  endif
  JSR Sprite_Kydrog_Draw
  JSL Sprite_CheckActive : BCC .SpriteIsNotActive
    JSR Sprite_Kydrog_Main
  .SpriteIsNotActive
  PLB
  RTL
}

Sprite_Kydrog_Prep:
{
  PHB : PHK : PLB
  LDA.l $7EF300 : BEQ .PlayIntro
    JSL Kydrog4bpp_RestorePalette|$800000
    STZ.w SprState, X ; Kill the sprite
    PLB
    RTL
  .PlayIntro
  if !ENABLE_GLADE_AMBUSH == 0
    LDA.b #$00 : JSL Kydrog4bpp_EnsureNpcLoaded|$800000
  endif
  if !ENABLE_GLADE_AMBUSH == 1
    LDA.b #$00 : STA.l GladeCameraTargetY
    STZ.w SprMiscA, X
    STZ.w SprMiscB, X
    STZ.w SprMiscC, X ; 0 = hidden off-screen south during peaceful beat
    STZ.w SprMiscD, X
    STZ.w SprMiscE, X ; 0 = peaceful beat active, 1 = Farore triggered ambush
    LDA.b $8A : CMP.b #$80 : BNE .not_glade
      ; Keep Kydrog alive off-screen south ($0080, $0218) during SW $80 peace
      LDA.w SprDefl, X : ORA.b #$80 : STA.w SprDefl, X
      LDA.w $0F60, X : ORA.b #$20 : STA.w $0F60, X ; !Persist bit 5
      LDA.b #$80 : STA.w SprX, X : STZ.w SprXH, X
      LDA.b #$18 : STA.w SprY, X : LDA.b #$02 : STA.w SprYH, X
      JSR KydrogPeace_SuppressMakuAndFreezeCritters
      BRA .prep_done
    .not_glade
      LDA.b #$02 : STA.w SprMiscC, X ; legacy Slot 3 standing Kydrog outside SW $80
    .prep_done
  endif
  PLB
  RTL
}

Sprite_Kydrog_Main:
{
  LDA.w SprAction, X
  JSL JumpTableLocal

  dw Kydrog_StartCutscene
  dw Kydrog_AttractPlayer
  dw Kydrog_SpawnOffspring
  dw Kydrog_WarpPlayerAway
  if !ENABLE_GLADE_AMBUSH == 1
    dw Kydrog_MarchNorth
    dw Kydrog_ConfrontAndTalk
    dw Kydrog_EncircleAndCharge
    dw Kydrog_AmbushMosaic
    dw Kydrog_ArrivalHold
    dw Kydrog_AmbushLightningSwap
    dw Kydrog_PanDownToSouth
    dw Kydrog_ArrivalReveal
    dw Kydrog_ArrivalLook
    dw Kydrog_ArrivalPan
  endif

  Kydrog_StartCutscene:
  {
    if !ENABLE_GLADE_AMBUSH == 1
      LDA.b $8A : CMP.b #$80 : BNE .legacy_cutscene
        ; SW $80 Peaceful Beat: animate glade birds & squirrels while waiting
        ; for Farore's signal (SprMiscE == 1 when Link talks to Farore).
        JSR KydrogPeace_UpdateCritters
        LDA.w SprMiscE, X : BEQ .stay_peaceful
          LDA.b #$01 : STA.w $02E4 : STA.w $0FFC : STA.l $7EF303
          STZ.b $49
          LDA.b #$03 : STA.w $012C ; Kydrog ominous theme
          LDA.b #$2E : STA.w $012E ; thunder boom
          LDA.b #$01 : STA.w $012F ; thunderbolt crash
          JSR KydrogAmbush_StartleAnimals
          LDA.b #36 : STA.w SprTimerA, X ; 36f critter scatter + quake
          %GotoAction(8)
        .stay_peaceful
        RTS
      .legacy_cutscene
    endif
    LDA #$03 : STA $012C ; Play music
    LDA.b #WALKSPEED : NOP : STA.b $57 ; Preserve the original instruction span
    LDA.b #$08 : STA.b $49 ; Auto-movement north

    LDA.b $20 ; Link's Y Position
    CMP.b #72 ; Y = 6C
    BCC .linkistoofar
      LDA.b #$80 : STA.w SprTimerA, X
      %GotoAction(1)
    .linkistoofar

    RTS
  }

  Kydrog_AttractPlayer:
  {
    LDA.w SprTimerA, X : BNE +
      LDA.b #$28 : STA.w $012F ; SFX3.$28 dramatic reveal
      LDA #$00 : STA $7EF303
      %ShowUnconditionalMessage($21)
      %GotoAction(2)
    +
    RTS
  }

  Kydrog_SpawnOffspring:
  {
    LDA.b #$02 : STA.b $B6 ; Update story flag for Farore
    STZ.b $49 ; Stop Link from moving
    %GotoAction(3)
    RTS
  }

  if !ENABLE_GLADE_AMBUSH == 1
  ; Action 4: Kydrog storms in from the SOUTH (Y $01EC -> $0110) marching
  ; north with WalkBackward frames 9-11 on 0x43, flanked by Stalfos pirates,
  ; and stops south of Link, Farore & Impa below the Maku Tree still facing north.
  Kydrog_MarchNorth:
  {
    LDA.b #$01 : STA.w $02E4 : STA.w $0FFC : STA.l $7EF303
    STZ.b $49
    REP #$20

    ; Step north ~1.5 px/frame (-2 on even frames, -1 on odd), 16-bit safe
    LDA.w SprYH, X : AND.w #$00FF : XBA : STA.b $00
    LDA.w SprY, X : AND.w #$00FF : ORA.b $00
    CMP.w #$0111 : BCC .arrived_north
      STA.b $00
      LDA.b $1A : LSR : LDA.b $00 ; LDA preserves Carry from LSR
      BCS +
        DEC A
      +
      DEC A
      PHA                         ; save updated 16-bit Y
      SEP #$20
      STA.w SprY, X : XBA : STA.w SprYH, X
      REP #$20
      PLA                         ; A = updated 16-bit Y
      SEC : SBC.w #$0080
      CMP.w #$0120 : BCC +
        LDA.w #$0120              ; hold at south entrance ($0120) while Stalfos file out
      +
      CMP.w #$0070 : BCS +
        LDA.w #$0070              ; clamp at Maku Tree hero framing ($0070)
      +
      LSR A
      SEP #$20
      STA.l GladeCameraTargetY
      ; Cycle WalkNorth frames 1 -> 2 -> 3 -> 2 (boss 9 -> 10 -> 11 -> 10)
      LDA.b $1A : LSR #3 : AND.b #$03 : TAY
      LDA.w .north_cycle, Y : STA.w SprFrame, X
      LDA.b $1A : AND.b #$0F : BNE +
        LDA.b #$1F : STA.w $012E ; boot thud
      +
      RTS

    .arrived_north
    SEP #$20
    STZ.w $011C : STZ.w $011D
    LDA.b #$10 : STA.w SprY, X : LDA.b #$01 : STA.w SprYH, X ; Y = $0110 (272)
    LDA.b #$38 : STA.l GladeCameraTargetY ; glide camera to $0070 Maku Tree framing
    ; Stop SOUTH of Link, Farore & Impa (Y=$00E8), still facing NORTH toward them
    ; (WalkBackward frame 9 on 0x43), blocking the southern path.
    LDA.b #$01 : STA.w SprFrame, X
    LDA.b #60 : STA.w SprTimerA, X
    %GotoAction(5)
    RTS

    .north_cycle db 1, 2, 3, 2
  }

  ; Action 5: Kydrog faces north toward Link, Farore & Impa and delivers msg $21.
  Kydrog_ConfrontAndTalk:
  {
    LDA.b #$01 : STA.w SprFrame, X ; WalkBackward frame 9 (facing north at Link)
    LDA.w SprTimerA, X : BNE .wait
      LDA.b #$00 : STA.l GladeCameraTargetY
      LDA.b #$28 : STA.w $012F ; SFX3.$28 dramatic reveal
      ; The $0083F8 input clamp zeroes $F0-$FA while InCutScene != 0, so the
      ; text box could never close. $02E4/$0FFC keep Link frozen; action 6
      ; sets InCutScene again once the text closes.
      LDA.b #$00 : STA.l $7EF303
      %ShowUnconditionalMessage($21)
      LDA.b #32 : STA.w SprTimerA, X
      LDA.b #$02 : STA.b $B6
      %GotoAction(6)
    .wait
    RTS
  }

  ; Action 6: Stalfos raise blades / encircle Link & Farore before mosaic banish.
  Kydrog_EncircleAndCharge:
  {
    LDA.b $10 : CMP.b #$0E : BEQ .wait ; wait until dialogue closes
    LDA.b #$01 : STA.w SprFrame, X
    LDA.w SprTimerA, X : BNE .wait
      LDA.b #$01 : STA.w $02E4 : STA.w $0FFC : STA.l $7EF303
      STZ.w SprMiscB, X ; mosaic size 0..15
      STZ.w SprTimerA, X
      %GotoAction(7)
    .wait
    RTS
  }

  ; Action 7: Mosaic grows on BG1/BG2 every 2 frames, then the module $15 banish.
  Kydrog_AmbushMosaic:
  {
    LDA.w SprTimerA, X : BNE .wait
      LDA.b $1A : AND.b #$01 : BNE .wait
      LDA.w SprMiscB, X : CMP.b #$0F : BCS .warp
        INC A : STA.w SprMiscB, X
        ASL #4 : ORA.b #$03 : STA.b $95
        RTS
      .warp
      STZ.b $95
      %GotoAction(3)
    .wait
    RTS
  }

  ; Action 8: Thunder + camera quake while startled birds & squirrels flee off-screen.
  Kydrog_ArrivalHold:
  {
    LDA.w SprTimerA, X : BEQ .to_lightning
      ; Screen quake +/-2px during critter scatter
      LDA.b #$02
      LDY.b $1A : TYA : AND.b #$02 : BEQ +
        LDA.b #$FE
      +
      STA.w $011C
      BPL + : LDA.b #$FF : BRA ++ : + : LDA.b #$00 : ++
      STA.w $011D
      JSR KydrogAmbush_DriveFleeingAnimals
      RTS
    .to_lightning
    STZ.w $011C : STZ.w $011D
    LDA.b #10 : STA.w SprTimerA, X
    STZ.w SprMiscA, X
    STZ.w SprMiscD, X ; lightning phase 0
    %GotoAction(9)
    RTS
  }

  ; Action 9: Brief lightning flash swaps Slot 0 ($48) & Slot 3 ($0D Stalfos),
  ; leaving Slot 1 ($43 Kydrog) and Slot 2 ($55 Farore) untouched, then spawns
  ; Kydrog + flanking Stalfos at the southern glade entrance.
  Kydrog_AmbushLightningSwap:
  {
    LDA.w SprMiscD, X
    BNE .phase_nonzero
      ; Phase 0: enter brief blackout flash
      LDA.b #$00 : STA.b $13
      INC.w SprMiscD, X
      RTS
    .phase_nonzero
    CMP.b #$01 : BNE .phase_wait_lit
      ; Phase 1: swap Slot 0/3 sheets under blackout and stage Kydrog + Stalfos south
      INC.w SprMiscD, X
      LDA.b #$26 : STA.w $012F ; lightning crack
      JSR KydrogAmbush_ClearAnimals
      JSR KydrogAmbush_ScrubAnimalSpawns
      JSR KydrogAmbush_LoadStalfosArt
      JSR KydrogAmbush_BoneStalfos
      LDA.b #$01 : STA.w SprMiscC, X ; Kydrog switches to Slot 1 ($43) art
      LDA.b #$7C : STA.w SprX, X : STZ.w SprXH, X
      LDA.b #$EC : STA.w SprY, X : LDA.b #$01 : STA.w SprYH, X ; Y=$01EC south arch
      LDA.b #$01 : STA.w SprFrame, X ; WalkNorth frame 0 (boss 9)
      STZ.w SprMiscA, X
      .spawn_loop
        JSR KydrogAmbush_SpawnStalfos
        INC.w SprMiscA, X
        LDA.w SprMiscA, X : CMP.b #$02 : BCC .spawn_loop
      LDA.b #$04 : STA.w SprTimerA, X
      RTS
    .phase_wait_lit
    LDA.w SprTimerA, X : BNE .wait
      LDA.b #$0F : STA.b $13 ; flash ends, glade illuminated
      STZ.w SprMiscD, X
      LDA.b #$90 : STA.l GladeCameraTargetY ; smoothly pan camera south to Y_cam=$0120
      LDA.b #110 : STA.w SprTimerA, X       ; pan safety timeout
      %GotoAction(10)
    .wait
    RTS
  }

  ; Action 10: Hold at south entrance while real camera smoothly pans down to
  ; $0120 so player sees Kydrog + single-file Stalfos enter through the trees.
  Kydrog_PanDownToSouth:
  {
    LDA.b #$01 : STA.w $02E4 : STA.w $0FFC : STA.l $7EF303
    STZ.b $49
    LDA.b #$90 : STA.l GladeCameraTargetY
    JSR KydrogAmbush_ClearAnimals
    REP #$20
    LDA.b $E8 : CMP.w #$011E
    SEP #$20
    BCS .reached_south
    LDA.w SprTimerA, X : BEQ .reached_south
      RTS
  .reached_south
    %GotoAction(4)
    RTS
  }

  ; Legacy pan actions 11-13 preserved cleanly for ABI/test compatibility.
  Kydrog_ArrivalReveal:
  Kydrog_ArrivalLook:
  Kydrog_ArrivalPan:
  {
    LDA.w SprMiscD, X : BEQ .done
      DEC A : STA.w SprMiscD, X
      CMP.b #$30 : BCS +
        STZ.b $4B
      +
      REP #$20
      LDA.w #$0001
      JSR KydrogArrival_ShiftCamera
      SEP #$20
      RTS
    .done
    STZ.b $4B
    STZ.w $02E4
    STZ.w $0FFC
    STZ.w $011C : STZ.w $011D
    %GotoAction(0)
    RTS
  }
  endif

  !AbyssLanding_Reload = $04 ; AbyssLanding state: reload OW $40 via module $08
  Kydrog_WarpPlayerAway:
  {
    ; TODO: Trigger "Abyss" background effect here (BG3 mosaic or HDMA scanlines)
    ;       to emphasize the banishment sequence.
    
    if !ENABLE_GLADE_AMBUSH == 1
      LDA.b #$00 : STA.l GladeCameraTargetY
      ; Action 6 locked InCutScene; module $15 shows Impa's telepathy text,
      ; which the $0083F8 input clamp would make impossible to close.
      LDA.b #$00 : STA.l $7EF303
      STZ.w $0FFC
      ; Clear SW $80's canopy subscreen overlay, mosaic, and quake registers
      ; cleanly before Module $15 builds the Dark World warp.
      STZ.b $1D : STZ.b $9A : STZ.b $95
      STZ.w $011C : STZ.w $011D
      LDA.b #$00 : STA.l AbyssLanding
    endif

    ; Put us in the Dark World.
    LDA $7EF3CA : EOR.b #$40 : STA $7EF3CA

    JSL Sprite_LoadGfxProperties

    STZ $037B : STZ $3C : STZ $3A : STZ $03EF

    ; Link can't move
    LDA.b #$01 : STA $02E4

    ; The module to return to is #$08 (preoverworld)
    LDA.b #$08 : STA $010C

    ; Set the map I want
    LDA.b #$20 : STA $A0 : STZ $A1

    ; Set us to the warp state
    LDA.b #$15 : STA $10

    ; Clear submodules
    STZ $11 : STZ $B0

    ; Remove Impa follower
    LDA.b #$00 : STA $7EF3CC

    ; Set the flag to remove Farore and Kydrog from Maku area
    LDA #$01 : STA.l $7EF300

    ; Set the progress flag for Impa (Zelda) in the sanctuary
    LDA $7EF3C6 : ORA.b #$04 : STA $7EF3C6

    RTS
  }
}

Sprite_Kydrog_Draw:
{
  if !ENABLE_GLADE_AMBUSH == 1
    ; SprMiscC: 0 = hidden off-screen during peaceful beat,
    ; 1 = Slot 1 (0x43 -$40 shifted) WalkSouth(0) / WalkNorth(1..3),
    ; 2 = legacy Slot 3 (0x42) standing pose outside SW $80.
    LDA.w SprMiscC, X : BEQ .hidden
    CMP.b #$02 : BEQ .legacy_42
      JMP KydrogBossSheet43_Draw
    .hidden
      RTS
    .legacy_42
  endif

  JSL Sprite_PrepOamCoord
  JSL Sprite_OAM_AllocateDeferToPlayer

  LDA $0DC0, X : CLC : ADC $0D90, X : TAY;Animation Frame
  LDA .start_index, Y : STA $06

  PHX
  LDX .nbr_of_tiles, Y ;amount of tiles -1
  LDY.b #$00
  .nextTile

  PHX ; Save current Tile Index?
  TXA : CLC : ADC $06 ; Add Animation Index Offset
  PHA ; Keep the value with animation index offset?
  ASL A : TAX

  REP #$20

  LDA $00 : CLC : ADC .x_offsets, X : STA ($90), Y
  AND.w #$0100 : STA $0E
  INY
  LDA $02 : CLC : ADC .y_offsets, X : STA ($90), Y
  CLC : ADC #$0010 : CMP.w #$0100
  SEP #$20
  BCC .on_screen_y

  LDA.b #$F0 : STA ($90), Y ;Put the sprite out of the way
  STA $0E
  .on_screen_y

  PLX ; Pullback Animation Index Offset (without the *2 not 16bit anymore)
  INY
  LDA .chr, X : STA ($90), Y
  INY
  LDA .properties, X : STA ($90), Y

  PHY
  TYA : LSR #2 : TAY
  LDA.b #$02 : ORA $0F : STA ($92), Y ; store size in oam buffer
  PLY : INY
  PLX : DEX : BPL .nextTile

  PLX

  RTS

  .start_index
    db $00
  .nbr_of_tiles
    db 5
  .x_offsets
    dw -8, 8, 8, -8, -8, 8
  .y_offsets
    dw -12, -12, 4, 4, 20, 20
  .chr
    db $CC, $CE, $EE, $EC, $E8, $EA
  .properties
    db $39, $39, $39, $39, $39, $39
}

if !ENABLE_GLADE_AMBUSH == 1
; Draws Kydrog from SW $80 Slot 1 (sheet 0x43, D7 $80..$B3 shifted -$40 -> $40..$73).
; SprFrame: 0 = WalkForward/South face (boss frame 0),
;           1..3 = WalkBackward/North (boss frames 9, 10, 11).
KydrogBossSheet43_Draw:
{
  JSL Sprite_PrepOamCoord
  PHX
  LDA.w SprFrame, X : AND.b #$03 : TAX
  LDA.l .start, X : TAX
  LDA.l .data, X : STA.b $06 ; tile count
  INX
  LDY.b #$00
  .next
    LDA.l .data, X : STA.b $08 : STZ.b $09 : BPL +
      DEC.b $09
    +
    LDA.l .data+1, X : STA.b $0A : STZ.b $0B : BPL +
      DEC.b $0B
    +
    REP #$20
    LDA.b $00 : CLC : ADC.b $08 : STA ($90), Y
    AND.w #$0100 : STA.b $0E
    INY
    LDA.b $02 : CLC : ADC.b $0A : STA ($90), Y
    CLC : ADC.w #$0010 : CMP.w #$0100
    SEP #$20
    BCC .on_y
      LDA.b #$F0 : STA ($90), Y
    .on_y
    INY
    LDA.l .data+2, X : STA ($90), Y
    INY
    LDA.l .data+3, X : STA ($90), Y
    PHY
    TYA : LSR #2 : TAY
    LDA.l .data+4, X : ORA.b $0F : STA ($92), Y
    PLY : INY
    TXA : CLC : ADC.b #$05 : TAX
    DEC.b $06 : BNE .next
  PLX
  RTS

  .start
  db .south0-.data, .north9-.data, .north10-.data, .north11-.data

  ; Piece tuple: dx, dy, chr ($40..$73 on 0x43 Slot 1), prop, size
  .data
  .south0 ; boss frame 0 (WalkForward, 11 tiles)
  db 11
  db -8,-23,$47,$39,$02,  8,-23,$47,$79,$02,  8,-7,$67,$79,$02,  0,  1,$40,$39,$00
  db  8,  1,$41,$39,$00,  0,  9,$64,$39,$02, -8, 1,$53,$39,$00, -8,  9,$63,$39,$00
  db 16,  1,$56,$39,$00, 16,  9,$66,$39,$00, -8,-7,$67,$39,$02

  .north9 ; boss frame 9 (WalkBackward A, 11 tiles)
  db 11
  db  0,-16,$49,$39,$02,  8,-16,$49,$79,$00,  8,-8,$59,$79,$00,  0,  4,$4E,$39,$02
  db  0,  0,$69,$39,$00,  8,  0,$69,$79,$00, -8,-4,$42,$79,$00, -8,  4,$52,$79,$00
  db -8, 12,$62,$79,$00, 16,  4,$73,$79,$00, 16,-4,$43,$79,$00

  .north10 ; boss frame 10 (WalkBackward B, 15 tiles)
  db 15
  db  0,-16,$49,$39,$02,  8,-16,$49,$79,$00,  8,-8,$59,$79,$00,  0,  0,$69,$39,$00
  db  8,  0,$69,$79,$00,  0,  4,$4D,$39,$00,  0,12,$5D,$39,$00,  8,  4,$4D,$79,$00
  db  8, 12,$5D,$79,$00, -8,  4,$4C,$39,$00, -8,12,$5C,$39,$00, -8, -4,$43,$39,$00
  db 16,  4,$61,$79,$00, 16, 12,$71,$79,$00, 16,-4,$42,$39,$00

  .north11 ; boss frame 11 (WalkBackward C, 11 tiles)
  db 11
  db  0,-16,$49,$39,$02,  8,-16,$49,$79,$00,  8,-8,$59,$79,$00,  0,  4,$4E,$79,$02
  db  0,  0,$69,$39,$00,  8,  0,$69,$79,$00, 16,-4,$43,$79,$00, 16,  4,$53,$79,$00
  db 16, 12,$63,$79,$00, -8,  4,$72,$79,$00, -8,-4,$43,$39,$00
}
endif

if !ENABLE_GLADE_AMBUSH == 1
; =========================================================
; Forest Glade ambush (!ENABLE_GLADE_AMBUSH)
; Pirate Stalfos art and poses come from the mirror experiment scene
; (Core/Cutscene/experiment.asm Exp_Poses, Exp_LoadSheets, Exp_BoneStalfos).
; There the Stalfos sheet sits in slot 1; here it sits in slot 3, so every
; Stalfos body char moves up by $80. Equipment chars ($00-$3F) stay in slot 0.
; =========================================================

KydrogAmbush_LoadSprGfx = $00E583 ; RTS; Y = sheet, X = buffer page, $02 = buffer bank
KydrogAmbush_Bank00_RTL = $00E33A ; RTL in bank $00

; Forced blank now and in any lag NMI, then decompress and upload two sheets
; with the vanilla InitializeTilesets loader. The caller restores $13.
KydrogAmbush_LoadStalfosArt:
{
  PHX
  LDA.b #$80 : STA.b $13 : STA.w $2100
  PHB
  LDA.b #$00 : PHA : PLB ; sheet pointer tables are DB-relative
  LDA.b #$80 : STA.w $2115
  LDX.b #$00
  .next
    PHX
    STZ.w $2116
    LDA.l .vram_hi, X : STA.w $2117
    LDA.l .sheets, X : TAY
    LDA.b #$7E : STA.b $02
    LDX.b #$78 ; buffer $7E7800
    PHK : PEA.w .return-1
    PEA.w KydrogAmbush_Bank00_RTL-1
    JML KydrogAmbush_LoadSprGfx
    .return
    SEP #$30
    PLX
    INX : CPX.b #$02 : BCC .next
  PLB
  PLX
  RTS

  .sheets
  db $48, $0D ; pirate equipment, pirate Stalfos
  .vram_hi
  db $50, $5C ; slot 0 ($5000), slot 3 ($5C00) — leaves Slot 1 ($43 Kydrog) & Slot 2 ($55 Farore) intact
}

; Sprite palette 6 (CGRAM row 14): gold to bone greys, same rule as
; Exp_BoneStalfos. Squirrels also use row 14; they are gone by now.
KydrogAmbush_BoneStalfos:
{
  PHX
  REP #$30
  LDX.w #$001E
  .loop
    LDA.l $7EC6C0, X : AND.w #$001F : STA.b $00         ; R
    LDA.l $7EC6C0, X : LSR #5 : AND.w #$001F : STA.b $02 ; G
    LDA.l $7EC6C0, X : XBA : LSR #2 : AND.w #$001F       ; B
    CLC : ADC.w #$0004 : STA.b $04
    LDA.b $00 : CMP.b $04 : BCC .next
    LDA.b $02 : CMP.b $04 : BCC .next
    LDA.b $00 : CLC : ADC.b $02 : LSR A : INC A
    CMP.w #$0020 : BCC .lum
      LDA.w #$001F
    .lum
    STA.b $06
    DEC A : DEC A : XBA : ASL #2 : STA.b $04            ; (L-2) << 10
    LDA.b $06 : ASL #5 : ORA.b $06 : ORA.b $04
    STA.l $7EC6C0, X
    .next
    DEX : DEX : BPL .loop
  SEP #$30
  INC.b $15 ; upload CGRAM
  PLX
  RTS
}

; Suppress Maku Tree trigger ($9E) during SW $80 peaceful beat and clear initial
; vanilla bolt velocity on Birds ($59) and Squirrels ($5A).
KydrogPeace_SuppressMakuAndFreezeCritters:
{
  PHX
  LDX.b #$0F
  .loop
    LDA.w SprState, X : CMP.b #$09 : BNE .next
    LDA.w SprType, X
    CMP.b #$9E : BEQ .hide_maku
    CMP.b #$59 : BEQ .calm
    CMP.b #$5A : BNE .next
    .calm
      STZ.w SprXSpeed, X
      STZ.w SprYSpeed, X
      STZ.w SprTimerB, X
      BRA .next
    .hide_maku
      LDA.b #$0F : STA.w SprXH, X
    .next
    DEX : BPL .loop
  PLX
  RTS
}

; Peaceful Beat per-frame glade critter behavior (keeps Maku Tree suppressed and
; gives $5A squirrels playful hops/chirps & $59 birds gentle sunlit flutters).
KydrogPeace_UpdateCritters:
{
  PHX
  LDX.b #$0F
  .loop
    LDA.w SprState, X : CMP.b #$09 : BEQ +
      BRL .next
    +
    LDA.w SprType, X
    CMP.b #$9E : BNE +
      LDA.b #$0F : STA.w SprXH, X
      BRL .next
    +
    CMP.b #$5A : BEQ .squirrel
    CMP.b #$59 : BEQ .bird
    BRL .next

  .squirrel
    STZ.w SprTimerB, X
    ; Keep grounded squirrels calm with periodic hop+chirp cadence inside [64..184, 344..440]
    LDA.w SprHeight, X : BNE .sq_airborne
      STZ.w SprXSpeed, X : STZ.w SprYSpeed, X
      TXA : ASL #3 : CLC : ADC.b $1A : AND.b #$3F : BEQ +
        BRL .next
      +
        LDA.b #$16 : STA.w SprTimerF, X ; 6px hop z-velocity ($0F80)
        LDA.b #$0A
        LDY.w SprX, X : CPY.b #$80 : BCC +
          LDA.b #$F6 ; hop inward toward glade center
        +
        STA.w SprXSpeed, X
        LDA.b #$04
        LDY.w SprY, X : CPY.b #$80 : BCC +
          LDA.b #$FC
        +
        STA.w SprYSpeed, X
        LDA.w $012F : BEQ +
          BRL .next
        +
          LDA.b #$17 : STA.w $012F ; crisp squirrel chirp (SFX3.17)
        BRL .next
    .sq_airborne
    BRA .clamp_x

  .bird
    STZ.w SprTimerB, X
    LDA.w SprHeight, X : CMP.b #$14 : BCS +
      LDA.b #$10 : STA.w SprTimerF, X ; keep birds fluttering gently ($0F80)
    +
    LDA.w SprXSpeed, X : BNE +
      LDA.b #$08 : STA.w SprXSpeed, X
    +
    LDA.w SprYSpeed, X : BNE +
      LDA.b #$04 : STA.w SprYSpeed, X
    +
    ; Reverse softly at glade Y limits ($0108..$0170 -> SprY $08..$70)
    LDA.w SprY, X : CMP.b #$0C : BCS +
      LDA.b #$04 : STA.w SprYSpeed, X
    +
    CMP.b #$6C : BCC +
      LDA.b #$FC : STA.w SprYSpeed, X
    +
  .clamp_x
    LDA.w SprX, X : CMP.b #$40 : BCS +
      LDA.b #$0A : STA.w SprXSpeed, X
    +
    CMP.b #$B8 : BCC .next
      LDA.b #$F6 : STA.w SprXSpeed, X

  .next
    DEX : BMI .done_loop
      BRL .loop
  .done_loop
  PLX
  RTS
}

; Startle glade critters when thunder + quake strike: scatter outward & upward.
KydrogAmbush_StartleAnimals:
{
  PHX
  LDX.b #$0F
  .loop
    LDA.w SprState, X : BEQ .next
    LDA.w SprType, X : CMP.b #$59 : BEQ .flee
    CMP.b #$5A : BNE .next
    .flee
    STZ.w SprTimerB, X
    LDA.w $0F60, X : AND.b #$DF : STA.w $0F60, X ; clear !Persist so critters leave freely
    LDA.b #$24 : STA.w SprTimerF, X
    LDA.b #$E4 : STA.w SprYSpeed, X
    LDA.b #$D0 ; flee west (-3 px/f)
    LDY.w SprX, X : CPY.b #$80 : BCC +
      LDA.b #$30 ; flee east (+3 px/f)
    +
    STA.w SprXSpeed, X
    .next
    DEX : BPL .loop
  PLX
  RTS
}

; Keep startled animals bolting swiftly off-screen before the lightning swap.
KydrogAmbush_DriveFleeingAnimals:
{
  PHX
  LDX.b #$0F
  .loop
    LDA.w SprState, X : BEQ .next
    LDA.w SprType, X : CMP.b #$59 : BEQ .step
    CMP.b #$5A : BNE .next
    .step
    STZ.w SprTimerB, X
    LDA.w SprXSpeed, X : BMI .go_left
      LDA.w SprX, X : CLC : ADC.b #$03 : STA.w SprX, X
      BRA .go_up
    .go_left
      LDA.w SprX, X : SEC : SBC.b #$03 : STA.w SprX, X
    .go_up
    LDA.w SprY, X : SEC : SBC.b #$02 : STA.w SprY, X
    BCS .next
      DEC.w SprYH, X
    .next
    DEX : BPL .loop
  PLX
  RTS
}

; Birds ($59) and squirrels ($5A) used slot 3; remove them with the art and keep Maku ($9E) suppressed.
KydrogAmbush_ClearAnimals:
{
  PHX
  LDX.b #$0F
  .loop
    LDA.w SprState, X : BEQ .next
    LDA.w SprType, X
    CMP.b #$9E : BNE +
      LDA.b #$0F : STA.w SprXH, X
      BRA .next
    +
    CMP.b #$59 : BEQ .clear
    CMP.b #$5A : BNE .next
    .clear
    STZ.w SprState, X
    .next
    DEX : BPL .loop
  PLX
  RTS
}

; Clear SW $80 bird ($59 -> $5A) and squirrel ($5A -> $5B) entries from the overworld
; proximity spawn table ($7FDF80..$7FEF7F) so panning south/north never re-spawns them.
KydrogAmbush_ScrubAnimalSpawns:
{
  PHX
  REP #$10
  LDX.w #$0FFF
  .loop
    LDA.l $7FDF80, X
    CMP.b #$5A : BEQ .zero
    CMP.b #$5B : BNE .next
    .zero
      LDA.b #$00 : STA.l $7FDF80, X
    .next
    DEX : BPL .loop
  SEP #$10
  PLX
  RTS
}

; Spawn flanking Stalfos number SprMiscA (0..1) at the south gateway, marching
; north behind/beside Kydrog to encircle Link & Farore.
KydrogAmbush_SpawnStalfos:
{
  LDA.b #Sprite_KydrogNPC
  JSL Sprite_SpawnDynamically : BMI .no_slot
    LDA.b #$01 : STA.w SprSubtype, Y
    LDA.b #$85 : STA.w $0E40, Y ; 6 OAM slots + harmless per Stalfos
    LDA.w SprDefl, Y : ORA.b #$80 : STA.w SprDefl, Y
    LDA.w $0F60, Y : ORA.b #$20 : STA.w $0F60, Y ; !Persist bit 5 so offscreen south Stalfos stay active
    TXA : STA.w SprMiscB, Y ; parent Kydrog slot
    LDA.b #$05 : STA.w SprFrame, Y ; start marching north
    LDA.b $EE : STA.w SprFloor, Y
    PHX
    LDA.w SprMiscA, X : TAX
    LDA.b #$00 : STA.w SprAction, Y ; 0 = marching to post, 1 = encircling guard
    LDA.l .pose, X : STA.w SprMiscC, Y
    LDA.l .start_x, X : STA.w SprX, Y
    LDA.b #$00 : STA.w SprXH, Y
    LDA.l .start_y_lo, X : STA.w SprY, Y
    LDA.l .start_y_hi, X : STA.w SprYH, Y
    LDA.l .goal_x, X : STA.w SprMiscD, Y
    LDA.l .goal_y, X : STA.w SprMiscE, Y
    PLX
    LDA.b #$22 : STA.w $012E ; rattle
  .no_slot
  RTS

  ; 0=NW flank, 1=NE flank (single file X=$78 through south tree gap)
  .start_x    db $78, $78
  .start_y_lo db $00, $1C ; $0200=512, $021C=540
  .start_y_hi db $02, $02
  .goal_x     db  88, 152
  .goal_y     db $14, $14 ; $0114=276 (symmetric flanks beside Kydrog at 124,272)
  .pose       db   4,   3 ; final inward poses: east, west
}

; A (16-bit, signed) is added to every vertical camera register, the same
; set D4Zora_ClampRoomCamera moves. Link and sprites keep their positions.
; Overworld module 09/0B pushes $E8/$E6 before Sprite_Main and pops them
; after ($02A48B/$02A4BE), so sprite writes to $E8 are lost. The shown BG
; scroll and the sprite camera are $E8 + $011C (the quake offset), so the
; cut and pan move $011C. Link's own scroll and triggers stay untouched.
KydrogArrival_ShiftCamera:
{
  CLC : ADC.w $011C : STA.w $011C
  RTS
}

; Abyss landing. Kydrog_WarpPlayerAway arms !AbyssLanding_Reload; on the first
; module $09 frame this reloads OW $40 through module $08 (the cave-exit load
; with room $20 exit data) because module $15 from SW $80 leaves the tilemap
; garbled. States 1-3 are stale pan state from legacy b68 saves: disarm them.
KydrogLanding_Tick:
{
  PHP
  SEP #$30
  LDA.l AbyssLanding : BEQ .idle
  LDA.b $10 : CMP.b #$09 : BNE .idle
  LDA.l AbyssLanding : CMP.b #!AbyssLanding_Reload : BNE .legacy
    LDA.b $11 : BNE .idle
    LDA.b #$00 : STA.l AbyssLanding
    LDA.b #$20 : STA.b $A0 : STZ.b $A1 ; exit data of room $20 -> OW $40
    STZ.b $13                          ; dark, like a cave exit; module $10 fades in
    STZ.b $11 : STZ.b $B0
    LDA.b #$08 : STA.b $10
    BRA .idle
  .legacy
  CMP.b #$02 : BCC .disarm
    STZ.b $4B
    STZ.b $95
    STZ.w $02E4
    STZ.w $0FFC
    STZ.w $011C : STZ.w $011D
  .disarm
  LDA.b #$00 : STA.l AbyssLanding
  .idle
  PLP
  RTL
}

; Spawn patrol A (0-1). X = Kydrog. Patrols are subtype 2 and keep Kydrog's
; slot in SprMiscB.
KydrogPatrol_Spawn:
{
  PHA
  LDA.b #Sprite_KydrogNPC
  JSL Sprite_SpawnDynamically
  PLA : STA.b $0F
  TYA : BMI .no_slot
    LDA.b #$02 : STA.w SprSubtype, Y
    TXA : STA.w SprMiscB, Y
    LDA.b $EE : STA.w SprFloor, Y
    PHX
    LDX.b $0F
    LDA.l .x, X : STA.w SprX, Y
    LDA.l .y, X : STA.w SprY, Y
    LDA.b #$01 : STA.w SprYH, Y
    LDA.b #$00 : STA.w SprXH, Y : STA.w SprAction, Y
    LDA.l .dir, X : STA.w SprMiscD, Y
    LDA.l .pose, X : STA.w SprFrame, Y
    PLX
  .no_slot
  RTS

  ; y is $100 + value: $154 = 340, $180 = 384
  .x    db 72, 184
  .y    db $54, $80
  .dir  db 0, 1 ; 0 east, 1 west
  .pose db 4, 3
}

; Patrol: walk the clearing x 72-184 while Kydrog holds the camera (actions
; 10-12), otherwise stand at the tree line (x 64 or 192) facing the path.
KydrogPatrol_Main:
{
  LDY.w SprMiscB, X
  LDA.w SprAction, Y : CMP.b #10 : BCC .retreat
  CMP.b #13 : BCS .retreat
  LDA.b $1A : LSR #3 : AND.b #$01 : STA.w SprHeight, X ; step bob
  LDA.b $1A : AND.b #$01 : BNE .done
  LDA.w SprMiscD, X : BNE .west
    INC.w SprX, X
    LDA.w SprX, X : CMP.b #184 : BCC .face
      INC.w SprMiscD, X
    BRA .face
  .west
    DEC.w SprX, X
    LDA.w SprX, X : CMP.b #73 : BCS .face
      STZ.w SprMiscD, X
  .face
  LDY.w SprMiscD, X
  LDA.w .walk_pose, Y : STA.w SprFrame, X
  .done
  RTS

  .retreat
  STZ.w SprHeight, X
  LDA.w SprX, X : CMP.b #128 : BCS .east_side
    CMP.b #64 : BEQ .west_post
    BCC .step_east
    DEC.w SprX, X
    LDA.b #$03 : STA.w SprFrame, X ; walking west
    RTS
  .step_east
    INC.w SprX, X
    RTS
  .west_post
    LDA.b #$04 : STA.w SprFrame, X ; face east, toward the path
    RTS
  .east_side
    CMP.b #192 : BEQ .east_post
    BCS .step_west
    INC.w SprX, X
    LDA.b #$04 : STA.w SprFrame, X ; walking east
    RTS
  .step_west
    DEC.w SprX, X
    RTS
  .east_post
    LDA.b #$03 : STA.w SprFrame, X ; face west, toward the path
    RTS

  .walk_pose db 4, 3
}

; Stalfos child: wait at south mouth while parent runs Action 10 pan-down,
; then march north single-file to encirclement post (goal_x in SprMiscD,
; goal_y_lo in SprMiscE with YH=$01), then hold pose SprMiscC.
KydrogStal_Main:
{
  LDY.w SprMiscB, X
  LDA.w SprAction, Y : CMP.b #10 : BNE +
    RTS ; wait at south entrance while camera pans down
  +
  ; Step Y north at 1.5 px/f (-2 even $1A, -1 odd $1A) toward $0100 | SprMiscE
  LDA.w SprYH, X : XBA : LDA.w SprY, X
  REP #$20
  STA.b $00
  LDA.w SprMiscE, X : AND.w #$00FF : ORA.w #$0100
  STA.b $02
  CMP.b $00 : BCS .y_arrived
    LDA.b $1A : LSR : LDA.b $00 ; LDA preserves Carry from LSR
    BCS +
      DEC A
    +
    DEC A
    CMP.b $02 : BCS +
      LDA.b $02 ; clamp cleanly at goal_y
    +
    SEP #$20
    STA.w SprY, X : XBA : STA.w SprYH, X
    ; Stay strictly single-file (X=$78) until completely past southern trees (Y < $01A8)
    LDA.w SprYH, X : CMP.b #$01 : BNE .march_pose
    LDA.w SprY, X : CMP.b #$A8 : BCS .march_pose
      LDA.w SprX, X : CMP.w SprMiscD, X : BEQ .march_pose
      BCC .step_right
        DEC.w SprX, X : BRA .march_pose
      .step_right
        INC.w SprX, X
    .march_pose
    LDA.b $1A : LSR #3 : AND.b #$01 : STA.w SprHeight, X ; march bob
    LDA.b #$05 : STA.w SprFrame, X ; marching north
    RTS

  .y_arrived
  SEP #$20
  LDA.w SprX, X : CMP.w SprMiscD, X : BEQ .at_post
  BCC .post_right
    DEC.w SprX, X
    LDA.b $1A : LSR #3 : AND.b #$01 : STA.w SprHeight, X
    LDA.b #$03 : STA.w SprFrame, X ; walking west
    RTS
  .post_right
    INC.w SprX, X
    LDA.b $1A : LSR #3 : AND.b #$01 : STA.w SprHeight, X
    LDA.b #$04 : STA.w SprFrame, X ; walking east
    RTS

  .at_post
  STZ.w SprHeight, X
  ; On Action 6 (EncircleAndCharge) raise blades inward/front!
  LDY.w SprMiscB, X
  LDA.w SprAction, Y : CMP.b #$06 : BNE .guard_pose
    LDA.b #$02 : STA.w SprFrame, X ; raised blade / taunt
    RTS
  .guard_pose
  LDA.w SprMiscC, X : STA.w SprFrame, X
  RTS
}

; Pose ids: 0 low, 1 mid, 2 front, 3 west, 4 east, 5 north.
; Piece: dx, dy, char, prop, size (Exp_Poses order: Slot 0 $00-$3F gear, Slot 3 $C0-$FF body).
KydrogStal_Draw:
{
  JSL Sprite_PrepOamCoord
  PHX
  LDA.w SprFrame, X : TAX
  LDA.l .start, X : TAX
  LDA.l .data, X : STA.b $06
  INX
  LDY.b #$00
  .next
    LDA.l .data, X : STA.b $08 : STZ.b $09 : BPL +
      DEC.b $09
    +
    LDA.l .data+1, X : STA.b $0A : STZ.b $0B : BPL +
      DEC.b $0B
    +
    REP #$20
    LDA.b $00 : CLC : ADC.b $08 : STA ($90), Y
    AND.w #$0100 : STA.b $0E
    INY
    LDA.b $02 : CLC : ADC.b $0A : STA ($90), Y
    CLC : ADC.w #$0010 : CMP.w #$0100
    SEP #$20
    BCC .on_screen_y
      LDA.b #$F0 : STA ($90), Y
    .on_screen_y
    INY
    LDA.l .data+2, X : STA ($90), Y
    INY
    LDA.l .data+3, X : STA ($90), Y
    PHY
    TYA : LSR #2 : TAY
    LDA.l .data+4, X : ORA.b $0F : STA ($92), Y
    PLY : INY
    TXA : CLC : ADC.b #$05 : TAX
    DEC.b $06 : BNE .next
  PLX
  RTS

  .start
  db .low-.data, .mid-.data, .front-.data, .west-.data, .east-.data, .north-.data

  .data
  .low
  db 1 : db 0,2,$C0,$3D,$02
  .mid
  db 3 : db -6,2,$00,$39,$02, 0,-4,$C0,$3D,$02, 4,6,$C6,$7D,$02
  .front
  db 5 : db 2,12,$29,$39,$00, -6,12,$28,$39,$00, -6,-4,$00,$39,$02, 0,-10,$C0,$3D,$02, 4,0,$C6,$7D,$02
  .west
  db 5 : db -7,5,$3A,$39,$00, -7,-3,$2A,$39,$00, -7,-11,$39,$39,$00, 0,-9,$C2,$3D,$02, 0,0,$CE,$3D,$02
  .east
  db 5 : db 15,5,$3A,$79,$00, 15,-3,$2A,$79,$00, 15,-11,$39,$79,$00, 0,-9,$C2,$7D,$02, 0,0,$CE,$7D,$02
  .north
  db 5 : db 0,-9,$C4,$3D,$02, 4,0,$E4,$7D,$02, -4,0,$E4,$3D,$02, 14,5,$38,$79,$00, 6,-11,$26,$39,$02
}
endif

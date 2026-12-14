; =========================================================
; Sprite Properties
; =========================================================

!SPRID              = Sprite_DekuLeaf
!NbrTiles           = 03  ; OAM slots - 1: 4 tiles (16 bytes)
!Harmless           = 01  ; 00 = Sprite is Harmful,  01 = Sprite is Harmless
!HVelocity          = 00  ; Is your sprite going super fast? put 01 if it is
!Health             = 00  ; Number of Health the sprite have
!Damage             = 00  ; Bump damage class 0-9 ($06F427; harmless sprite)
!DeathAnimation     = 00  ; 00 = normal death, 01 = no death animation
!ImperviousAll      = 00  ; 00 = Can be attack, 01 = attack will clink on it
!SmallShadow        = 00  ; 01 = small shadow, 00 = no shadow
!Shadow             = 00  ; 00 = don't draw shadow, 01 = draw a shadow
!Palette            = 00  ; Unused in this template (can be 0 to 7)
!Hitbox             = $0D ; 00 to 31, can be viewed in sprite draw tool
!Persist            = 01  ; 01 = your sprite continue to live offscreen
!Statis             = 00  ; 00 = is sprite is alive?, (kill all enemies room)
!CollisionLayer     = 00  ; 01 = will check both layer for collision
!CanFall            = 00  ; 01 sprite can fall in hole, 01 = can't fall
!DeflectArrow       = 00  ; 01 = deflect arrows
!WaterSprite        = 00  ; 01 = can only walk shallow water
!Blockable          = 00  ; 01 = can be blocked by link's shield?
!Prize              = 00  ; 00-15 = the prize pack the sprite will drop from
!Sound              = 00  ; 01 = Play different sound when taking damage
!Interaction        = 00  ; ?? No documentation
!Statue             = 00  ; 01 = Sprite is statue
!DeflectProjectiles = 00  ; 01 = Sprite will deflect ALL projectiles
!ImperviousArrow    = 00  ; 01 = Impervious to arrows
!ImpervSwordHammer  = 00  ; 01 = Impervious to sword and hammer attacks
!Boss               = 00  ; 00 = normal sprite, 01 = sprite is a boss

%Set_Sprite_Properties(Sprite_DekuLeaf_Prep, Sprite_DekuLeaf_Long)

Sprite_DekuLeaf_Long:
{
  ; Subtypes 1+ are Root Nexus devices (Sprites/Objects/root_nexus_devices.asm).
  LDA.w SprSubtype, X : BEQ +
    JML RootNexus_Device_Long
  +
  ; Execute Bank $31 Deku Flower/Whirlpool logic via FastROM mirror ($B1: 6 mc vs 8 mc).
  JML .fast_entry|$800000
.fast_entry
  PHB : PHK : PLB
  LDA.b $1B : BNE .deku_flower
  LDA.b $8A : CMP.b #$3D : BEQ .whirlpool
  .deku_flower
    JSR Sprite_DekuLeaf_Draw
    BRA .run_main
  .whirlpool
    JSR Sprite_Whirlpool_Draw
  .run_main
  JSL Sprite_CheckActive : BCC .SpriteIsNotActive
    JSR Sprite_DekuLeaf_Main
  .SpriteIsNotActive
  PLB
  RTL
}

Sprite_DekuLeaf_Prep:
{
  LDA.w SprSubtype, X : BEQ +
    JML RootNexus_Device_Prep
  +
  PHB : PHK : PLB
  LDA.b $1B : BNE .not_whirlpool
  LDA.b $8A : CMP.b #$3D : BNE .not_whirlpool
    LDA.b #$01 : STA.w SprAction, X
    BRA .done
  .not_whirlpool
    ; Indoors ($1B != 0), keep Deku Flowers alive across horizontal room quadrants
    ; (Sprite_PrepOamCoord X-offscreen calls Sprite_KillSelf unless SprDefl bit 7 is set).
    LDA.b $1B : BEQ +
      LDA.w SprDefl, X : ORA.b #$80 : STA.w SprDefl, X
    +
    STZ.w SprMiscE, X
    JSL DekuLeaf_EnsureVramLoaded
  .done
  PLB
  RTL
}

Sprite_DekuLeaf_Main:
{
  LDA.w SprAction, X : BEQ WaitForPlayer
    JMP Whirlpool_Main

  WaitForPlayer:
  {
    STZ.w SprFrame, X

    ; Tick launch recoil & leaf-flutter burst countdown (24 -> 0 frames).
    LDA.w SprMiscD, X : BEQ +
      DEC A : STA.w SprMiscD, X
    +

    ; Re-arm per-launch burst once Link exits hover state $0A.
    LDA.b $5D : CMP.b #$0A : BEQ +
      STZ.w SprMiscB, X
    +

    ; 16-bit proximity check (40 px) while in Deku form -> approach breathing pulse.
    ; If Deku Link is >= 40 px away on either axis, CheckIfPlayerIsOn (+-9x+-18) is
    ; guaranteed false, so fast-skip directly to .not_on_flower.
    STZ.w SprMiscC, X
    LDA.w $02B2 : CMP.b #$01 : BNE .proximity_done
      REP #$20
      LDA.b $22 : SEC : SBC.w SprCachedX
      BPL + : EOR.w #$FFFF : INC A : +
      CMP.w #$0028 : BCS .prox_far
      LDA.b $20 : SEC : SBC.w SprCachedY
      BPL + : EOR.w #$FFFF : INC A : +
      CMP.w #$0028 : BCS .prox_far
      SEP #$20
      LDA.b #$01 : STA.w SprMiscC, X
      BRA .proximity_done
      .prox_far
      SEP #$20
      JMP .not_on_flower
    .proximity_done

    JSR CheckIfPlayerIsOn : BCS + : JMP .not_on_flower : +
      LDA.b #$01 : STA.b $71
      LDA.w $02B2 : CMP.b #$01 : BEQ +
        if !DISABLE_ITEMS == 0
          JSL RocsCape_TryDekuFlowerUpdraft
        endif
        JMP .mark_on_only
      +
        ; Launching out of OR gliding over a flower ($5D == $0A):
        ; unhide Link immediately & handle launch burst or chained flower updraft boost.
        LDA.b $5D : CMP.b #$0A : BNE .not_launching_on
          JSR DekuLeaf_ClearBurrowHide
          LDA.b #$01 : STA.w SprMiscA, X
          LDA.w SprMiscB, X : BNE .done_on
            ; Gliding ($70 == $01) over a fresh second flower (FallTimer < $E0):
            ; Chained Updraft Boost refreshes FallTimer=$FF, lifts LinkZ=$16, plays SFX2.$21.
            LDA.b $70 : CMP.b #$01 : BNE .do_launch_burst
            LDA.b $5C : CMP.b #!DekuFlight_ChainGate : BCS .done_on
              LDA.b #!DekuFlight_HoverTime : STA.b $5C
              LDA.b #!DekuFlight_HoverZ : STA.b $24
              STZ.b $25
              STZ.b $2C
              PHX
              LDA.b #$21 : JSL SpriteSFX_QueueSFX2WithPan
              PLX
            .do_launch_burst
            JSR DekuLeaf_TriggerLaunchBurst
          RTS

        .not_launching_on
        ; Non-burrowable states (recoil, transforming, airborne descent, etc.): unhide Link & keep open.
        JSR DekuLeaf_CanBurrow : BCS .burrowable
          JSR DekuLeaf_ClearBurrowHide
          LDA.b #$01 : STA.w SprMiscA, X
          RTS

        .burrowable
        LDA.b #$01 : STA.w SprMiscA, X
        ; Already burrowed inside this flower? Check manual unburrow (B or A) first.
        LDA.w SprMiscE, X : BEQ .standing_open
          LDA.b $F4 : BMI .manual_unburrow
          LDA.b $F6 : BPL .stay_burrowed
          .manual_unburrow
          JSR DekuLeaf_ClearBurrowHide
          JSR DekuLeaf_CancelGrabRace
          PHX
          LDA.b #$21 : JSL SpriteSFX_QueueSFX2WithPan
          PLX
          RTS

          .stay_burrowed
          LDA.b $4B : CMP.b #$0C : BEQ .idle_burrow_rustle
            LDA.b #$0C : STA.b $4B
          .idle_burrow_rustle
          ; Subtle periodic sparkle cue every 32 frames while burrowed inside the flower.
          LDA.b FrameCounter : AND.b #$1F : BNE .done_on
            JSL Sprite_SpawnSparkleGarnish
          .done_on
          RTS

        .standing_open
        ; Walking onto the flower keeps Link visible on the open pad (Y can still launch).
        ; Pressing A ($F6 bit 7) burrows inside and closes the coiled bud.
        LDA.b $F6 : BPL .done_on
          LDA.b $4B : CMP.b #$0C : BEQ .done_on
            JSR DekuLeaf_CancelGrabRace
            LDA.b #$0C : STA.b $4B
            LDA.b #$01 : STA.w SprMiscE, X
            REP #$20
            LDA.w SprCachedX : STA.b $22
            LDA.w SprCachedY : STA.b $20
            SEP #$20
            PHX
            LDA.b #$21 : JSL SpriteSFX_QueueSFX2WithPan
            PLX
            JSL Sprite_SpawnSparkleGarnish
        RTS

      .mark_on_only
      JSR DekuLeaf_ClearBurrowHide
      LDA.b #$01 : STA.w SprMiscA, X
      RTS

    .not_on_flower
    JSR DekuLeaf_ClearBurrowHide
    ; Only clear $71 when leaving THIS flower so multiple flowers never clobber $71.
    LDA.w SprMiscA, X : BEQ .exit_wait
      STZ.w SprMiscA, X
      STZ.b $71
      ; Catch same-frame takeoff if Deku Link blasted out of the hitbox immediately.
      LDA.w $02B2 : CMP.b #$01 : BNE .exit_wait
      LDA.b $5D : CMP.b #$0A : BNE .exit_wait
      LDA.w SprMiscB, X : BNE .exit_wait
        JSR DekuLeaf_TriggerLaunchBurst
    .exit_wait
    RTS
  }

  DekuLeaf_TriggerLaunchBurst:
  {
    LDA.b #$01 : STA.w SprMiscB, X
    LDA.b #$18 : STA.w SprMiscD, X
    JSL Sprite_SpawnPoofGarnish
    JSL Sprite_SpawnSparkleGarnish
    RTS
  }

  Whirlpool_Main:
  {
    %PlayAnimation(0, 2, 10)
    JSR CheckIfPlayerIsOn : BCC .not_on

    LDA.w $0AAB : BEQ .not_on

      STZ.b $55    ; Reset cape flag
      STZ.w $0AAB  ; Reset underwater flag
      STZ.w $0351  ; Reset ripple flag
      STZ.w $037B  ; Reset invincibility flag
      ; Reset the mask with its sprite bank and palette. STZ $02B2 alone left
      ; the Zora Mask palette on Link's sprite (Discord 2025-01-01).
      LDA.w $02B2 : BEQ +
        PHX ; palette loaders clobber X (sprite slot)
        JSL ResetToLinkGraphics
        PLX
      +

      LDA.b $10 : CMP.b #$0B : BEQ .exit
        if !DISABLE_OVERWORLD == 0
          ; Same origin capture as Mirror_TryToWarp (A4): sets $7B, saves Link's
          ; coords to $1ABF/$1ACF/$1ADF/$1AEF in BOTH directions and arms
          ; VortexWorld ($40 Kalyxo->Abyss, $01 Abyss->Kalyxo, $00 on $80+), so
          ; the arrival screen spawns the $6C return vortex on the landing.
          ; The old inline copy skipped Kalyxo origins, so Loom Beach $3D ->
          ; $7D never got a way back (beta3_jabu_route_2026-12-03).
          JSL AbyssVortex_CaptureOrigin
        else
          LDA.b $8A : AND.b #$40 : STA.b $7B : BEQ .no_mirror_portal
            LDA.b $20 : STA.w $1ADF
            LDA.b $21 : STA.w $1AEF
            LDA.b $22 : STA.w $1ABF
            LDA.b $23 : STA.w $1ACF
          .no_mirror_portal
        endif
        LDA.b #$23

        #SetGameModeLikeMirror:
        STA.b $11
        STZ.w $03F8
        LDA.b #$01 : STA.w $02DB
        STZ.b $B0
        STZ.b $27 : STZ.b $28
        LDA.b #$14 : STA.b $5D

    .not_on
    .exit
    RTS
  }
}

; Returns Carry SET when Link is calm & grounded (eligible to burrow inside Coiled Bud):
;   $4D == 0 (no recoil/hop/pit), $0C4E == 0 (no mask transform),
;   $5D == 0 (with $0376 == 0, or same-frame wall-grab $0376 != 0 on fresh A-press $F6 bit 7),
;   or $5D == $11 same-frame Pegasus Dash race on fresh A-press $F6 bit 7,
;   and grounded ($24 == 0 or $24 >= $F0 [$FF ground sentinel]).
DekuLeaf_CanBurrow:
{
  LDA.b $4D : ORA.w $0C4E : BNE .no
  LDA.b $5D : BEQ .chk_wall_grab
  CMP.b #$11 : BNE .no
    LDA.b $F6 : BPL .no
    BRA .check_ground
  .chk_wall_grab
  LDA.w $0376 : BEQ .check_ground
    LDA.b $F6 : BPL .no
  .check_ground
  LDA.b $24 : BEQ .yes
  CMP.b #$F0 : BCS .yes
  .no
  CLC
  RTS
  .yes
  SEC
  RTS
}

; Belt-and-suspenders fallback cancelling same-frame Player_Main Dash ($5D=$11) or
; wall/bush Grab ($0376 != 0) if Link stepped onto the flower & pressed A on the exact
; same frame (before $71 was set for TapRoll_OnAPressHook's preemptive guard).
DekuLeaf_CancelGrabRace:
{
  LDA.b $5D : CMP.b #$11 : BNE .chk_grab
    STZ.b $5D
    STZ.b $5E
    STZ.w $0372
    STZ.w $0374
    STZ.w $02F1
    STZ.w $036C
    STZ.w $0306
    LDA.b #$01 : TRB.b $50
    LDA.b #$80 : TRB.b $3B
  .chk_grab
  LDA.w $0376 : BEQ .done
    STZ.w $0376
    STZ.w $036C
    STZ.w $0306
    STZ.w $030A
    STZ.w $030B
    STZ.w $030D
    LDA.b #$01 : TRB.b $50
    LDA.b #$80 : TRB.b $3B
  .done
  RTS
}

; Clears Link invisibility ($4B == #$0C -> $00) ONLY if this flower latched SprMiscE.
; Prevents far-away flowers or unrelated cutscenes from clobbering $4B.
DekuLeaf_ClearBurrowHide:
{
  LDA.w SprMiscE, X : BEQ .done
    STZ.w SprMiscE, X
    LDA.b $4B : CMP.b #$0C : BNE .done
      STZ.b $4B
  .done
  RTS
}

Sprite_DekuLeaf_Draw:
{
  ; Fast-skip JSL DekuLeaf_EnsureVramLoaded when already settled in current OW area.
  LDA.b $1B : BNE .check_vram_slow
  LDA.l DekuLeaf_VramState : CMP.b #$01 : BNE .check_vram_slow
  LDA.b $8A : CMP.l DekuLeaf_LastArea : BNE .check_vram_slow
  LDA.l DekuLeaf_LastInd : BEQ .vram_ready
.check_vram_slow
  JSL DekuLeaf_EnsureVramLoaded
  LDA.l DekuLeaf_VramState : CMP.b #$01 : BEQ .vram_ready : RTS
.vram_ready

  ; Compute subtle breathing/bobbing/recoil offset ($08/$09) and frame (0=open pad, 4=coiled bud).
  STZ.b $08 : STZ.b $09
  LDA.w SprMiscD, X : BEQ .not_launching
    ; Launch recoil: age = $18 - timer (0..23); flower springs OPEN immediately on blastoff.
    LDA.b #$18 : SEC : SBC.w SprMiscD, X
    CMP.b #$04 : BCS .recoil_rebound
      LDA.b #$02 : STA.b $08 ; compress +2px on blastoff while springing open
      BRA .draw_normal
    .recoil_rebound
    CMP.b #$09 : BCS .draw_normal
      LDA.b #$FF : STA.b $08 : STA.b $09 ; pop rebound -1px
      BRA .draw_normal

  .not_launching
  ; Coiled Bud (Frame 4) draws ONLY while Deku Link is manually burrowed (SprMiscE) & hidden inside.
  LDA.w SprMiscE, X : BEQ .check_approach
  LDA.w $02B2 : CMP.b #$01 : BNE .check_approach
  JSR DekuLeaf_CanBurrow : BCC .check_approach
    LDA.b FrameCounter : AND.b #$08 : BEQ .burrow_steady
      LDA.b #$01 : STA.b $08
    .burrow_steady
    LDA.b #$04 : BRA .draw_leaf

  .check_approach
  ; Deku Link approaching within 40 px: lively welcoming open-pad breathing bob.
  LDA.w SprMiscC, X : BEQ .resting_breeze
    LDA.b FrameCounter : LSR #3 : AND.b #$03
    PHX : TAX
    LDA.w .approach_dy, X : STA.b $08
    BPL + : LDA.b #$FF : BRA ++ : + : LDA.b #$00 : ++
    STA.b $09
    LDA.w .approach_frame, X
    PLX
    BRA .draw_leaf

  .resting_breeze
  ; Serene idle swamp breeze: 1px upward lift for 16 of every 64 frames.
  LDA.b FrameCounter : AND.b #$30 : CMP.b #$20 : BNE .draw_normal
    LDA.b #$FF : STA.b $08 : STA.b $09

  .draw_normal
  LDA.b #$00
  .draw_leaf
  JSR DekuLeaf_DrawFrame : BCC .done
  LDA.w SprMiscD, X : BEQ .done
    JSR DekuLeaf_DrawLaunchBurst
  .done
  RTS

  .approach_dy
    db 0, -1, 0, 1
  .approach_frame
    db 0, 0, 0, 0
}

; 4 fluttering Page-0 green leaves ($72/$62, Pal 1 $32) bursting outward on launch.
; Uses Region C dynamically only while SprMiscD, X > 0 (24 frames); zero OAM leak.
DekuLeaf_DrawLaunchBurst:
{
  PHX
  ; age ($04) = $18 - SprMiscD, X (0..23)
  LDA.b #$18 : SEC : SBC.w SprMiscD, X : STA.b $04
  ; Allocate 4 x 8x8 OAM slots (16 bytes) above the flower.
  LDA.b #$10 : JSL OAM_AllocateFromRegionC

  STZ.b $05 ; particle index 0..3 (NW, NE, SW, SE)
  LDY.b #$00
  .next_leaf
    LDA.b $05 : CMP.b #$02 : BCS .lower_pair
      ; Upper pair (0=NW, 1=NE): fast outward & upward flutter
      LDA.b $04 : CLC : ADC.b #$04 : STA.b $06 ; |dx| = 4 + age
      LDA.b $04 : LSR A : CLC : ADC.b $04 : ADC.b #$02
      EOR.b #$FF : INC A : STA.b $07 ; dy = -(2 + 1.5*age)
      ; Gentle alternating horizontal/vertical flutter sway (+/-2 px)
      LDA.b $04 : LSR #2 : CLC : ADC.b $05 : AND.b #$01
      BEQ + : INC.b $07 : INC.b $07 : BRA .apply_x_sign : +
      DEC.b $07 : DEC.b $07
      BRA .apply_x_sign

    .lower_pair
      ; Lower pair (2=SW, 3=SE): wider base arc rising gently
      LDA.b $04 : LSR A : STA.b $06
      LDA.b $04 : LSR #2 : CLC : ADC.b $06 : ADC.b #$06 : STA.b $06 ; |dx| = 6 + 0.75*age
      LDA.b #$04 : SEC : SBC.b $04 : STA.b $07 ; dy = 4 - age

    .apply_x_sign
    ; Even index (0,2) -> left (-dx); odd index (1,3) -> right (+dx)
    LDA.b $05 : AND.b #$01 : BNE .x_pos_dir
      LDA.b $06 : EOR.b #$FF : INC A : STA.b $06
    .x_pos_dir

    ; Compute 16-bit screen X ($0A) = $00 + 4 + sext($06)
    LDA.b $06 : BPL + : LDA.b #$FF : BRA ++ : + : LDA.b #$00 : ++
    STA.b $0D : LDA.b $06 : STA.b $0C
    REP #$20
    LDA.b $00 : CLC : ADC.w #$0004 : CLC : ADC.b $0C : STA.b $0A
    SEP #$20

    ; Compute 16-bit screen Y ($0E) = $02 + 4 + sext($07)
    LDA.b $07 : BPL + : LDA.b #$FF : BRA ++ : + : LDA.b #$00 : ++
    STA.b $0D : LDA.b $07 : STA.b $0C
    REP #$20
    LDA.b $02 : CLC : ADC.w #$0004 : CLC : ADC.b $0C : STA.b $0E
    ; Clip cleanly to viewport [0..247] x [0..223]
    LDA.b $0A : CMP.w #$00F8 : BCS .hide_leaf
    LDA.b $0E : CMP.w #$00E0 : BCS .hide_leaf
    SEP #$20
    LDA.b $0A : STA.b ($90), Y : INY
    LDA.b $0E : STA.b ($90), Y : INY
    BRA .write_tile

    .hide_leaf
    SEP #$20
    LDA.b #$00 : STA.b ($90), Y : INY
    LDA.b #$F0 : STA.b ($90), Y : INY

    .write_tile
    ; Alternate resident Page-0 emerald bush-leaf tiles $E4 / $E5 (GID $CE at $C0-$FF)
    LDA.b $04 : LSR #2 : CLC : ADC.b $05 : AND.b #$01
    BEQ + : LDA.b #$E5 : BRA ++ : + : LDA.b #$E4 : ++
    STA.b ($90), Y : INY
    ; Tumbling H/V flip + prio 3 + Pal 1 emerald green + NT 0 ($32)
    LDA.b $04 : LSR #2 : CLC : ADC.b $05 : AND.b #$03
    CLC : ROR A : ROR A : ROR A : AND.b #$C0
    ORA.b #$32 : STA.b ($90), Y : INY

    ; High OAM slot = 8x8, X-msb=0
    PHY
    LDY.b $05
    LDA.b #$00 : STA.b ($92), Y
    PLY

    INC.b $05
    LDA.b $05 : CMP.b #$04 : BCS + : BRL .next_leaf : +

  PLX
  RTS
}

Sprite_Whirlpool_Draw:
{
  STZ.b $08 : STZ.b $09 ; Whirlpool never bobs vertically
  LDA.w SprFrame, X : CMP.b #$03 : BCC +
    LDA.b #$00
  +
  INC A
}

; Shared 4-tile Region B draw for Deku Leaf (frame 0 normal / frame 4 crouch)
; and Whirlpool (frames 1-3). Keeps flat water/surface sprites below Link and
; avoids !NbrTiles=0 OAM overflow by explicitly requesting $10 bytes (4 slots).
; Returns Carry set if drawn on-screen, Carry clear if clipped off-screen.
DekuLeaf_DrawFrame:
{
  PHA
  JSL Sprite_PrepOamCoord : BCC .check_viewport
    PLA
    CLC
    RTS
  .check_viewport
  REP #$20
  LDA.b $00 : CLC : ADC.w #$0017 : CMP.w #$011F : BCS .clipped
  LDA.b $02 : CLC : ADC.w #$0017 : CMP.w #$00FF : BCC .draw_on_screen
  .clipped
    SEP #$20
    PLA
    CLC
    RTS
  .draw_on_screen
  LDA.b $02 : CLC : ADC.b $08 : STA.b $02
  SEP #$20
  LDA.b #$10
  JSL OAM_AllocateFromRegionB

  PLY
  LDA.w .start_index, Y : STA.b $06

  PHX
  ; Fast 16-bit interior path when $00 in [$08..$E7] and $02 in [$08..$D7]:
  ; every tile has dx/dy in {-8, +8} -> strictly inside [0..239] x [0..223],
  ; x_msb=0, 16x16 ($02). Writes 4 tiles via DB=$B1 (mirrors low WRAM $0800+).
  LDA.b $01 : ORA.b $03 : BNE .to_clip_path
  LDA.b $00 : SEC : SBC.b #$08 : CMP.b #$E0 : BCS .to_clip_path
  LDA.b $02 : SEC : SBC.b #$08 : CMP.b #$D0 : BCC .interior_fast
.to_clip_path
  JMP .clip_path
.interior_fast

  ; Unrolled 16-bit fast interior path for Deku Flower Open Pad (Y=0) & Coiled Bud (Y=4).
  ; Preserves $00..$03 (read by DekuLeaf_DrawLaunchBurst) and emits exact .clip_path OAM order.
  TYA : BEQ .flower_open_fast
  CMP.b #$04 : BNE .whirlpool_fast
    LDA.b #$A0 : BRA .flower_unrolled
.flower_open_fast
  LDA.b #$80
.flower_unrolled
  STA.b $04
  LDA.b #$23 : STA.b $05 ; $04/$05 = $2380 (open) or $23A0 (coiled bud)
  LDA.b $00 : SEC : SBC.b #$08 : STA.b $08 : STA.b $0E ; x_l
  CLC : ADC.b #$10 : STA.b $0A : STA.b $0C             ; x_r
  LDA.b $02 : SEC : SBC.b #$08 : STA.b $09 : STA.b $0B ; y_t
  CLC : ADC.b #$10 : STA.b $0D : STA.b $0F             ; y_b
  REP #$30
  LDY.b $90
  LDA.b $08 : STA.w $0000, Y           ; Slot 0: (x_l, y_t)
  LDA.b $0A : STA.w $0004, Y           ; Slot 1: (x_r, y_t)
  LDA.b $0C : STA.w $0008, Y           ; Slot 2: (x_r, y_b)
  LDA.b $0E : STA.w $000C, Y           ; Slot 3: (x_l, y_b)
  LDA.b $04 : STA.w $0002, Y           ; Slot 0: $2380 / $23A0
  ORA.w #$4000 : STA.w $0006, Y        ; Slot 1: $6380 / $63A0
  CLC : ADC.w #$0002 : STA.w $000A, Y  ; Slot 2: $6382 / $63A2
  AND.w #$BFFF : STA.w $000E, Y        ; Slot 3: $2382 / $23A2
  LDY.b $92
  LDA.w #$0202 : STA.w $0000, Y : STA.w $0002, Y
  SEP #$30
  PLX
  SEC
  RTS

.whirlpool_fast
  ; Fast interior: 4 tiles in reverse index order (start+3 down to start), exact match to .nextTile.
  LDA.b $06 : CLC : ADC.b #$03 : STA.b $07 ; current tile index
  LDX.b #$00                               ; byte offset into OAM (0, 4, 8, 12)
.fast_tile
  PHX
  LDX.b $07
  LDA.w .chr, X : STA.b $0C
  LDA.w .properties, X : STA.b $0D
  TXA : ASL A : TAX
  LDA.b $00 : CLC : ADC.w .x_offsets, X : STA.b $0A
  LDA.b $02 : CLC : ADC.w .y_offsets, X : STA.b $0B
  PLX
  REP #$30
  TXA : AND.w #$00FF : CLC : ADC.b $90 : TAY
  LDA.b $0A : STA.w $0000, Y
  LDA.b $0C : STA.w $0002, Y
  SEP #$30
  DEC.b $07
  TXA : CLC : ADC.b #$04 : TAX
  CPX.b #$10 : BCC .fast_tile
  REP #$30
  LDY.b $92
  LDA.w #$0202 : STA.w $0000, Y : STA.w $0002, Y
  SEP #$30
  PLX
  SEC
  RTS

.clip_path
  LDX.w .nbr_of_tiles, Y ; amount of tiles - 1
  LDY.b #$00
  .nextTile
    PHX
    TXA : CLC : ADC.b $06
    PHA
    ASL A : TAX

    REP #$20
    LDA.b $00 : CLC : ADC.w .x_offsets, X : STA ($90), Y
    AND.w #$0100 : STA.b $0E
    INY
    LDA.b $02 : CLC : ADC.w .y_offsets, X : STA ($90), Y
    CLC : ADC.w #$0010 : CMP.w #$0100
    SEP #$20
    BCC .on_screen_y
      LDA.b #$F0 : STA ($90), Y ; Put the sprite out of the way
      STA.b $0E
    .on_screen_y

    PLX
    INY
    LDA.w .chr, X : STA ($90), Y
    INY
    LDA.w .properties, X : STA ($90), Y

    PHY
    TYA : LSR #2 : TAY
    LDA.b #$02 : ORA.b $0F : STA ($92), Y ; store size in oam buffer
    PLY : INY

    PLX : DEX : BPL .nextTile
  PLX
  SEC
  RTS

  ; Frame 0: MM Deku Flower Open Pad ($80/$82 H-flipped); Frames 1-3: Whirlpool;
  ; Frame 4: MM Deku Flower Burrowed Coiled Bud ($A0/$A2 H-flipped).
  .start_index
    db $00, $04, $08, $0C, $10
  .nbr_of_tiles
    db 3, 3, 3, 3, 3
  .x_offsets
    dw -8,  8,  8, -8
    dw -8,  8, -8,  8
    dw  8, -8,  8, -8
    dw -8,  8, -8,  8
    dw -8,  8,  8, -8
  .y_offsets
    dw  8,  8, -8, -8
    dw -8, -8,  8,  8
    ; Frame 2: full 180 with H+V props — swap both axes vs frame 1.
    dw  8,  8, -8, -8
    ; Frame 3: plain again (same layout as frame 1) so the loop is
    ; 0 -> 180 -> 0 instead of H/V mirrors that reverse the spiral.
    dw -8, -8,  8,  8
    dw  8,  8, -8, -8
  .chr
    db $82, $82, $80, $80
    db $C4, $C6, $E4, $E6
    db $C4, $C6, $E4, $E6
    db $C4, $C6, $E4, $E6
    db $A2, $A2, $A0, $A0
  .properties
    db $23, $63, $63, $23
    db $29, $29, $29, $29
    db $E9, $E9, $E9, $E9
    db $29, $29, $29, $29
    db $23, $63, $63, $23
}

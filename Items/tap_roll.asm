; =========================================================
; Minish Cap Tap-to-Roll + Modest Pegasus Boots Hold Tuning
;
; All code, tables, and 21-frame 2-OAM-tile 4BPP art ($1500 bytes,
; Data/graphics/link/tap_roll.4bpp) live in Bank $5E ($5E9000-$5EDFFF)
; — 0 bytes in Bank $2B and 0 bytes in Bank $5F!
;
; Behavior:
;   - 16-bit Human Minish Cap Link (!CurrentMask == $00, $BC == $10, $02E0 == $00,
;     not KORL mounted) tapping & releasing A in open space (no lift/grab/sign/
;     chest/statue/rupee/carry/NPC dialogue) within 1..11 frames performs a
;     snappy Minish Cap Forward Roll:
;       * 18 active frames at $24 subvel (2.25 px/f = 1.50x normal walk; $1B in
;         shallow water/tall grass) across 6 authentic MC roll poses (3f/pose).
;       * 6 landing kneel recovery frames at $0C subvel (0.75 px/f) on pose 6.
;       * Soft agile whoosh cue (SFX2.$21) on launch.
;       * Effective continuous spam speed (~1.73 px/f) stays below Bunny Hood
;         (2.00 px/f), Epona, KORL, and full Pegasus Boots dash (4.00 px/f).
;       * Full 1:1 Minish Cap Link scale using TWO 16x16 OAM tiles:
;           Tile 0 = CHR $00 (Link Head slot $0800,Y / VRAM $4000/$4100)
;           Tile 1 = CHR $02 (Link Body slot $0804,Y / VRAM $4020/$4120)
;         streamed in TWO contiguous 128 B NMI bursts (256 B total), preserving
;         vanilla LinkOAM_DrawShadow & grass/water ripples, hiding Shield, and
;         auto-restoring native Link Head+Body via vanilla NMI ($008A0C) on end.
;       * Native collision inside LinkState_Default ($5D == $00) preserves all
;         walls, ledges, pits, water, doors, knockback, and cutscenes.
;       * Wall/Tree Bonk Mini-Recoil (State = 4): 2 consecutive blocked frames
;         during active roll trigger vanilla Prepare_ApplyRumbleToSprites ($0680FA)
;         to shake apples/bees/fairies out of Overworld trees, a gentle 5-frame
;         micro screen-shake via AncillaAdd_DashTremor ($0993F3), classic bonk
;         thud SFX3.$03, and a compact 8-frame (~7 px) backward mini-recoil
;         with a subtle 2->1->0 px bump-hop while staying facing the obstacle
;         (and cleanly aborting if a rear wall blocks recoil!).
;   - Holding A >= 12 frames (with Pegasus Boots $7EF379 & #$04):
;       * Quiet 11-frame tap-detect window before run-in-place begins.
;       * Frame 12 enters vanilla Link_PerformDash ($07B281) with tuned charge
;         timer $0374 = #$22 (34 frames) -> 46 frames total before dash launch
;         (+14f over vanilla's 32f), keeping bonking/dash puzzles intact while
;         giving Bunny Hood and Epona clearer overworld travel identity.
;   - GBC Link ($02B2=$06 / $BC=$3B), all Masks ($01-$09), KORL, Epona, Swimming,
;     Stairs, Ice, Carrying, Lifting, Grabbing, Signs, Chests, NPCs, and Cutscenes
;     bypass Tap-to-Roll cleanly with zero conflict.
;   - Protected OAM dropable VRAM ($0B/$1B, $0E/$0F, $20-$2F, $07) is NEVER touched.
; =========================================================

!TAP_ROLL_DEFINED        = 1
!TAP_ROLL_MAGIC          = $524C  ; 'RL' cold-init sentinel
!TAP_ROLL_WINDOW         = 11     ; hold <= 11f and release -> roll; hold >= 12f -> Boots charge
!TAP_ROLL_BOOTS_CHARGE   = $22    ; 34f charge after 11f window = 46f total (+14f vs vanilla 32f)
!TAP_ROLL_ACTIVE_FRAMES  = 18     ; 6 authentic roll poses x 3 frames
!TAP_ROLL_RECOVER_FRAMES = 6      ; 1 landing kneel pose x 6 frames
!TAP_ROLL_BONK_FRAMES    = 8      ; gentle wall/tree bonk mini-recoil duration (~7 px total)
!TAP_ROLL_BONK_SHAKE     = 5      ; trimmed micro screen-shake frames (vs vanilla Boots 16f)
!TAP_ROLL_SPEED          = $24    ; 2.25 px/f (1.50x normal walk $18)
!TAP_ROLL_RECOVER_SPEED  = $0C    ; 0.75 px/f brief landing kneel settle
!TAP_ROLL_BONK_SPEED_HI  = $10    ; 1.00 px/f first 4f of bonk mini-recoil (4.0 px)
!TAP_ROLL_BONK_SPEED_LO  = $0C    ; 0.75 px/f last  4f of bonk mini-recoil (3.0 px -> 7.0 px total)
!TAP_ROLL_SLOSH_SPEED    = $1B    ; 1.69 px/f in shallow water / tall grass ($0351)
!TAP_ROLL_SLOSH_RECOVER  = $0A    ; 0.625 px/f kneel settle in shallow water / grass
!TAP_ROLL_BONK_SLOSH_HI  = $0E    ; 0.875 px/f bonk mini-recoil in shallow water/grass
!TAP_ROLL_BONK_SLOSH_LO  = $0A    ; 0.625 px/f bonk mini-recoil settle in shallow water/grass
!TAP_ROLL_SFX            = $21    ; SFX2.$21 agile hop/tumble whoosh
!TAP_ROLL_BONK_SFX       = $03    ; SFX3.$03 classic ALTTP wall/tree bonk thud
!TAP_ROLL_APPLY_RUMBLE   = $0680FA ; vanilla Prepare_ApplyRumbleToSprites (shakes OW tree apples/bees/fairies)
!TAP_ROLL_ADD_TREMOR     = $0993F3 ; vanilla AncillaAdd_DashTremor (ANCILLA 1D micro screen-shake)
!TAP_ROLL_ADD_DASH_DUST  = $098FBA ; vanilla AncillaAdd_DashDust (ANCILLA 1E cloud dash puff)
!TAP_ROLL_FRAME_COUNT    = 21     ; 3 dirs (Down 0..6, Side 7..13, Up 14..20) x 7 poses
!FlipRoll_UploadedTag    = $7FF3BB ; shared 1-byte dedup cache: $FF=vanilla, $00-$0E=Flip, $80-$94=Roll

; Fallback transient WRAM equates for standalone assembly fixtures
if not(defined("TAP_ROLL_WRAM_DEFINED"))
  TapRoll_Marker     = $7FF3B0
  TapRoll_State      = $7FF3B2
  TapRoll_Timer      = $7FF3B3
  TapRoll_Dir        = $7FF3B4
  TapRoll_Frame      = $7FF3B5
  TapRoll_Active     = $7FF3B6
  TapRoll_LastFrame  = $7FF3B7
  TapRoll_PrevX      = $7FF3B8
  TapRoll_PrevY      = $7FF3B9
  TapRoll_StallCount = $7FF3BA
endif

!TAP_ROLL_KORL_MOUNTED = $7FF3D4
!TAP_ROLL_KORL_MARKER  = $7FF3E2
if defined("KORL_MOUNT_DEFINED")
  assert KORL_Mounted == !TAP_ROLL_KORL_MOUNTED, "KORL_Mounted address drifted from TapRoll guard"
  assert KORL_Marker  == !TAP_ROLL_KORL_MARKER,  "KORL_Marker address drifted from TapRoll guard"
endif

!TAP_ROLL_GUST_STATE   = $0273
!TAP_ROLL_HEAVY_DIZZY  = $7FF3D2
!TAP_ROLL_DEKU_STICK   = $7E046D
!TAP_ROLL_FD_OWNED     = $7EF468
if defined("TAP_ROLL_WRAM_DEFINED")
  assert HeavySword_DizzyTimer == !TAP_ROLL_HEAVY_DIZZY, "HeavySword_DizzyTimer drifted from TapRoll guard"
  assert DekuStick_State       == !TAP_ROLL_DEKU_STICK,  "DekuStick_State drifted from TapRoll guard"
endif
if defined("EQUIP_EXTRA_SRAM_DEFINED")
  assert FierceDeityMaskOwned  == !TAP_ROLL_FD_OWNED,    "FierceDeityMaskOwned drifted from TapRoll guard"
endif

; =========================================================
; Vanilla Hook (Bank $07 Link_HandleAPress @ $079C36)
; Runs right after Masks/minish_form.asm's CheckForMinishLift ($079C32).
; Displaces BEQ .no_a_press ($079C4C) : STX.w $036C (5 bytes: F0 14 8E 6C 03).
; =========================================================
pushpc

org $079C36 ; @hook module=Items name=TapRoll_OnAPressHook kind=jsl target=TapRoll_OnAPressHook expected_m=8 expected_x=8 protected_size=5
  assert read4($079C36) == $6C8E14F0 && read1($079C3A) == $03, "Expected Link_HandleAPress BEQ .no_a_press : STX $036C at $079C36"
  assert read1($078020) == $6B, "Expected Bank $07 RTL trampoline at $078020"
  assert read4(!TAP_ROLL_APPLY_RUMBLE) == $A5AB4B8B, "Expected Prepare_ApplyRumbleToSprites at $0680FA"
  assert read4(!TAP_ROLL_ADD_TREMOR)   == $20AB4B8B, "Expected AncillaAdd_DashTremor at $0993F3"
  assert read4(!TAP_ROLL_ADD_DASH_DUST) == $A2AB4B8B, "Expected AncillaAdd_DashDust at $098FBA"
  assert read2($008A5C) == $7EA9 && read3($008A5E) == $43048D, "Expected vanilla Link DMA continuation (LDA #$7E : STA $4304) at $008A5C"
  JSL TapRoll_OnAPressHook
  NOP
assert pc() == $079C3B

; =========================================================
; Bank $5E Slice ($5E9000-$5EDFFF) — 0 bytes in Bank $2B / Bank $5F!
; Past Overworld/entrances.asm ($5E8000-$5E82FF) and Dungeons/door_surrounds.asm
; ($5E8400-$5E8BFF), strictly before Masks/horse_mounted_helpers.asm ($5EF000).
; =========================================================
org $5E9000 ; @manifest-org-bank=$5E
TapRoll_Bank5EStart:

; Clears volatile roll state and initializes magic sentinel $524C.
; Entry/Exit: M=8, X=8; preserves X, Y, DBR.
TapRoll_Clear:
{
  LDA.b #(!TAP_ROLL_MAGIC&$FF) : STA.l TapRoll_Marker
  LDA.b #(!TAP_ROLL_MAGIC>>8)  : STA.l TapRoll_Marker+1
  LDA.b #$00
  STA.l TapRoll_State
  STA.l TapRoll_Timer
  STA.l TapRoll_Active
  STA.l TapRoll_StallCount
  LDA.b #$FF : STA.l !FlipRoll_UploadedTag
  RTS
}

; Core grounded 16-bit MC Human Link eligibility check (shared by CanArm & Active).
; Entry/Exit: M=8, X=any (never touches X/Y); preserves X, Y, DBR; clobbers A.
; Out: C=1 eligible (without module check), C=0 ineligible.
TapRoll_BodyEligible:
{
  ; Human Link check (default Minish Cap $10 OR custom Wardrobe outfits $75..$7A, $FE..$FF)
  ; PLUS Fierce Deity Mask (!CurrentMask == $0D, owned, $BC == $7D -> Wardrobe-style R1 tumble-flip):
  ;   !CurrentMask ($7E02B2) == $00 or ($0D when FierceDeityMaskOwned == 1 and $BC == $7D)
  ;   $7E02E0                == $00 (excludes vanilla bunny/pearlless state)
  LDA.l $7E02B2 : BEQ .chk_human_bank
  CMP.b #$0D : BNE .no_early
  LDA.l !TAP_ROLL_FD_OWNED : CMP.b #$01 : BNE .no_early
  LDA.b $BC : CMP.b #$7D : BEQ .gfx_ok
  BRA .no_early
  .chk_human_bank
  LDA.b $BC : CMP.b #$10 : BEQ .gfx_ok
  if defined("WARDROBE_DEFINED")
    JSL Wardrobe_IsCustomBank|$800000 : BCS .gfx_ok
    BRA .no_early
  else
    CMP.b #$FE : BCS .gfx_ok
    CMP.b #$75 : BCC .no_early
    CMP.b #$7B : BCS .no_early
  endif
  .gfx_ok
  LDA.l $7E02E0 : BNE .no_early

  ; Exclude mounted King of Red Lions
  LDA.l !TAP_ROLL_KORL_MARKER   : CMP.b #$4C : BNE .korl_ok
  LDA.l !TAP_ROLL_KORL_MARKER+1 : CMP.b #$4B : BNE .korl_ok
  LDA.l !TAP_ROLL_KORL_MOUNTED  : BNE .no_early
  .korl_ok

  ; Normal grounded LinkState_Default ($5D == 0) only (excludes swim $04, recoil/jump $02,
  ; dash $11/$12, pits $01, ice $05, spin $03/$1E, ledge hop $0B-$0E, hookshot $13, itemget $15, etc.)
  LDA.b $5D : BNE .no_early
  LDA.b $4D : BNE .no_early           ; bonk / damage recoil / jump substate
  LDA.b $46 : BNE .no_early           ; recoil / jump countdown
  LDA.b $5B : BNE .no_early           ; slipping / falling into pit
  LDA.b $6C : BNE .no_early           ; standing in doorway
  LDA.b $57 : BNE .no_early           ; climbing stairs / ladder
  LDA.b $3C : BNE .no_early           ; active sword swing or primed sword charge
  BRA .chk_wram
  .no_early
  CLC : RTS

  .chk_wram
  ; Exclude deep water, ice floor, carrying, grabbing, pulling, dashing, Y-items,
  ; Somaria platform, poof/transform, brandish, cutscene, moving floor / liftable sprite
  LDA.l $7E0345 : BNE .no             ; deep water
  LDA.l $7E034A : BNE .no             ; ice floor
  LDA.l $7E0308 : BNE .no             ; carrying / lifting object
  LDA.l $7E0376 : BNE .no             ; grabbing / pulling object
  LDA.l $7E0377 : BNE .no             ; forced pull animation
  LDA.l $7E0372 : BNE .no             ; Pegasus Boots dash active
  LDA.l $7E0301 : BNE .no             ; using Y-item (primary)
  LDA.l $7E037A : BNE .no             ; using Y-item (secondary)
  LDA.l $7E02F5 : BNE .no             ; Somaria moving platform
  LDA.l $7E02E1 : BNE .no             ; CapePoof / transformation freeze
  LDA.l $7E02DA : BNE .no             ; brandishing item
  LDA.l $7E02E4 : BNE .no             ; Link cutscene lock
  LDA.l InCutScene : BNE .no          ; OOS cutscene flag
  LDA.l $7E02EC : BNE .no             ; moving floor / platform lock
  LDA.l $7E0314 : BNE .no             ; liftable sprite latched
  LDA.l $7E0000+!TAP_ROLL_GUST_STATE : BNE .no ; Gust Jar active
  LDA.l !TAP_ROLL_HEAVY_DIZZY : BNE .no        ; Hurricane Spin dizzy recovery
  LDA.l !TAP_ROLL_DEKU_STICK  : BNE .no        ; holding Deku Stick
  SEC : RTS
  .no
  CLC : RTS
}

; Eligibility for arming/launching a Tap-to-Roll (live gameplay modules only, $11 == 0).
; Entry/Exit: M=8, X=any; preserves X, Y, DBR. Out: C=1 ok, C=0 no.
TapRoll_CanArm:
{
  JSR TapRoll_BodyEligible : BCC .no
  LDA.b $11 : BNE .no
  LDA.b $10
  CMP.b #$07 : BEQ .yes               ; Underworld
  CMP.b #$09 : BEQ .yes               ; Overworld
  CMP.b #$0B : BEQ .yes               ; Special Overworld
  .no
  CLC : RTS
  .yes
  SEC : RTS
}

; Eligibility for rendering/maintaining an already-active roll (also allows safe $0E pause).
; Entry/Exit: M=8, X=any; preserves X, Y, DBR. Out: C=1 ok, C=0 no.
TapRoll_ActiveEligible:
{
  JSR TapRoll_BodyEligible : BCC .no
  LDA.b $10
  CMP.b #$07 : BEQ .chk_sub0
  CMP.b #$09 : BEQ .chk_sub0
  CMP.b #$0B : BEQ .chk_sub0
  CMP.b #$0E : BNE .no
    LDA.b $11
    CMP.b #$01 : BEQ .yes
    CMP.b #$02 : BEQ .yes
    CMP.b #$0B : BEQ .yes
    CMP.b #$04 : BEQ .yes
    CMP.b #$08 : BEQ .yes
    CMP.b #$09 : BEQ .yes
    CMP.b #$07 : BEQ .chk_fade
    CMP.b #$0A : BNE .no
    .chk_fade
    LDA.l $7E0200 : BNE .no
    BRA .yes
  .chk_sub0
  LDA.b $11 : BNE .no
  .yes
  SEC : RTS
  .no
  CLC : RTS
}

; =========================================================
; Link_HandleAPress Hook ($079C36)
; Entry: M=8, X=8, DBR=$07;
;   X = resolved A-button action (0=prayer, 1=lift, 2=open space/dash,
;       3=grab/pull, 4=read sign, 5=open chest, 6=statue drag, 7=rupee pull)
;   A = Link_AbilityChecks[X] & AbilityFlags (from CheckForMinishLift @ $079C32)
;
; For X != 2: 100% vanilla passthrough (zero delay on lift/grab/sign/chest/etc.).
; For X == 2: if 16-bit MC Human Link is eligible, arms State=1 (tap-detect window)
;             and defers Pegasus Boots without touching $F6 (so NPC talk in
;             Sprite_Main still fires on Frame 0!). Ineligible forms fall through
;             to 100% vanilla behavior (preserving Moosh hover, GBC, masks, etc.).
; =========================================================
TapRoll_OnAPressHook:
{
  ; Deku Link ($02B2 == $01) standing on a Deku Flower ($71 != 0):
  ; Preemptively suppress Pegasus Dash (X=2 -> $5D=$11) and wall/bush Grab
  ; (X=3 -> $0376=1) BEFORE Player_Main dirties $5D/$02F1/$036C/$0306/$0376/$50.
  ; Leaves $F6 bit 7 intact so Sprite_DekuLeaf_Main handles A-burrow/unburrow
  ; (and Sprite_Main NPC talk) cleanly with zero 1-frame grab/dash race.
  ; Signs (X=4), Chests (X=5), Lift (X=1), Prayer (X=0), Statue (X=6), Rupee (X=7) pass through.
  CPX.b #$02 : BEQ .chk_x2_or_deku
  CPX.b #$03 : BNE .vanilla
  PHA                                 ; preserve vanilla ability-check result A
  LDA.l $7E02B2 : CMP.b #$01 : BNE .restore_vanilla
  LDA.b $71 : BEQ .restore_vanilla
  PLA
  PLA : PLA : PLA
  JML $079C4C

  .chk_x2_or_deku
  PHA                                 ; preserve vanilla ability-check result A
  LDA.l $7E02B2 : CMP.b #$01 : BNE .chk_taproll
  LDA.b $71 : BEQ .chk_taproll
    PLA
    PLA : PLA : PLA
    JML $079C4C

  .chk_taproll
  ; Only arm when idle (or uninitialized cold-boot WRAM)
  LDA.l TapRoll_Marker   : CMP.b #(!TAP_ROLL_MAGIC&$FF) : BNE .can_try_arm
  LDA.l TapRoll_Marker+1 : CMP.b #(!TAP_ROLL_MAGIC>>8)  : BNE .can_try_arm
  LDA.l TapRoll_State : BNE .restore_vanilla

  .can_try_arm
  JSR TapRoll_CanArm : BCC .restore_vanilla

  ; Arm 1..11 frame tap-detect window!
  PLA                                 ; discard ability result (roll works even before Boots!)
  LDA.b #(!TAP_ROLL_MAGIC&$FF) : STA.l TapRoll_Marker
  LDA.b #(!TAP_ROLL_MAGIC>>8)  : STA.l TapRoll_Marker+1
  LDA.b #$01 : STA.l TapRoll_State
  STA.l TapRoll_Timer
  LDA.b $1A : STA.l TapRoll_LastFrame
  LDA.b #$00
  STA.l TapRoll_Active
  STA.l TapRoll_StallCount
  ; Drop 3-byte JSL return and jump to Link_HandleAPress.no_a_press ($079C4C: STZ $3B : RTS).
  ; Note: $F6 bit 7 stays intact so Sprite_Main NPC talking still succeeds this exact frame!
  PLA : PLA : PLA
  JML $079C4C

  .restore_vanilla
  PLA
  .vanilla
  CMP.b #$00 : BEQ .vanilla_no_a
  STX.w $036C
  RTL

  .vanilla_no_a
  PLA : PLA : PLA
  JML $079C4C
}

; =========================================================
; Computes TapRoll_Frame (0..20) from (TapRoll_Dir, TapRoll_State, TapRoll_Timer).
; Entry/Exit: M=8, X=8; preserves X, Y, DBR.
; =========================================================
TapRoll_ComputeFrame:
{
  PHX
  LDA.l TapRoll_State : CMP.b #$03 : BCC .active_phase
    LDA.b #$06 : PHA                  ; State 3 (recover) & State 4 (bonk recoil) = pose 6 (kneel)
    BRA .add_dir
  .active_phase
  ; elapsed = !TAP_ROLL_ACTIVE_FRAMES - Timer (clamped 0..17 -> pose 0..5)
  LDA.b #!TAP_ROLL_ACTIVE_FRAMES : SEC : SBC.l TapRoll_Timer
  CMP.b #!TAP_ROLL_ACTIVE_FRAMES : BCC +
    LDA.b #(!TAP_ROLL_ACTIVE_FRAMES-1)
  +
  TAX
  LDA.l TapRoll_Timeline, X : PHA     ; subframe 0..5

  .add_dir
  LDA.l TapRoll_Dir : AND.b #$06 : LSR A : TAX
  LDA.l TapRoll_DirBase, X            ; 0=Down, 7=Side, 14=Up
  CLC : ADC $01, S
  STA.l TapRoll_Frame
  PLA
  PLX
  RTS
}

; =========================================================
; Single source of truth: C=1 iff roll visual+velocity are strictly active this frame.
; Callable from ANY M/X mode (M16/X16 Shield check, M8/X8 OAM/Vel, M8/X16 NMI).
; Preserves A, X, Y (including 16-bit X/Y high bytes!), DBR, and all P flags except Carry.
; =========================================================
TapRoll_IsActive:
{
  PHP : REP #$20 : PHA : SEP #$20
  LDA.l TapRoll_Marker   : CMP.b #(!TAP_ROLL_MAGIC&$FF) : BNE .inactive
  LDA.l TapRoll_Marker+1 : CMP.b #(!TAP_ROLL_MAGIC>>8)  : BNE .inactive
  LDA.l TapRoll_Active : BEQ .inactive
  LDA.l TapRoll_Timer  : BEQ .inactive
  LDA.l TapRoll_State
  CMP.b #$02 : BEQ .chk_ctx
  CMP.b #$03 : BEQ .chk_ctx
  CMP.b #$04 : BNE .inactive
  .chk_ctx
  JSR TapRoll_ActiveEligible : BCC .inactive
  REP #$20 : PLA : PLP : SEC : RTL
  .inactive
  REP #$20 : PLA : PLP : CLC : RTL
}

; =========================================================
; Per-frame state machine called from LinkMain_FrameHook (M=8, X=8, DBR any).
; Preserves A, X, Y, P, DBR.
; =========================================================
TapRoll_FrameTick:
{
  PHP : REP #$20 : PHA
  ; Fast idle exit before PHX/PHY when initialized & neither rolling nor arming.
  LDA.l TapRoll_Marker : CMP.w #!TAP_ROLL_MAGIC : BNE .full
  SEP #$20
  LDA.l TapRoll_State : ORA.l TapRoll_Active : BNE .full8
  REP #$20 : PLA : PLP
  RTL
.full
  SEP #$20
.full8
  REP #$10 : PHX : PHY : SEP #$30

  ; Cold-boot garbage guard
  LDA.l TapRoll_Marker   : CMP.b #(!TAP_ROLL_MAGIC&$FF) : BNE .clear_and_exit
  LDA.l TapRoll_Marker+1 : CMP.b #(!TAP_ROLL_MAGIC>>8)  : BNE .clear_and_exit

  LDA.l TapRoll_State : BEQ .idle
  CMP.b #$01 : BEQ .state_arming
  CMP.b #$02 : BNE + : BRL .state_active : +
  CMP.b #$03 : BNE + : BRL .state_recover : +
  CMP.b #$04 : BNE .clear_and_exit
  BRL .state_bonk

  .idle
  LDA.l TapRoll_Active : BEQ .done_jmp
  .clear_and_exit
  JSR TapRoll_Clear
  .done_jmp
  BRL .done

  ; --- STATE 1: A-tap-detect window (frames 1..11) ---
  .state_arming
  ; Continuity check: if an NPC textbox ($0E), menu, or room scroll interrupted since
  ; the initial A press, $1A advanced by >= 2 frames -> cancel immediately so closing
  ; dialogue can NEVER trigger a spurious roll!
  LDA.b $1A : SEC : SBC.l TapRoll_LastFrame
  CMP.b #$02 : BCS .clear_and_exit
  JSR TapRoll_CanArm : BCC .clear_and_exit
  LDA.b $1A : STA.l TapRoll_LastFrame

  ; Check whether A ($F2 bit 7) was released within the tap window!
  LDA.b $F2 : BPL .launch_roll

  ; Still holding A: advance hold counter up to !TAP_ROLL_WINDOW (11)
  LDA.l TapRoll_Timer : INC A : STA.l TapRoll_Timer
  CMP.b #(!TAP_ROLL_WINDOW+1) : BCC .done_jmp

  ; Hold threshold reached (frame 12): disarm tap window & enter tuned Pegasus Boots charge!
  JSR TapRoll_Clear
  LDA.l $7EF379 : AND.b #$04 : BEQ .done_jmp ; no Pegasus Boots owned -> quiet exit
  LDA.b #$02 : STA.w $036C                   ; AINDEX = 2 (Dash)
  ; Invoke vanilla Link_PerformDash ($07B281) via Bank $07 RTL trampoline ($078020)
  PHB : LDA.b #$07 : PHA : PLB
  PHK : PER .after_boots_dash-1
  PEA.w $8020-1
  JML $07B281
  .after_boots_dash
  PLB
  ; Apply modest Pegasus Boots charge tuning ($22 = 34f -> 46f total hold, +14f vs vanilla 32f)
  LDA.b $5D : CMP.b #$11 : BNE .done_jmp
    LDA.b #!TAP_ROLL_BOOTS_CHARGE : STA.w $0374
  BRL .done

  .launch_roll
  ; Tap-and-release detected! Launch 18-frame Minish Cap Forward Roll!
  LDA.b #$02 : STA.l TapRoll_State
  LDA.b #!TAP_ROLL_ACTIVE_FRAMES : STA.l TapRoll_Timer
  LDA.b $2F : AND.b #$06 : STA.l TapRoll_Dir
  LDA.b $22 : STA.l TapRoll_PrevX
  LDA.b $20 : STA.l TapRoll_PrevY
  LDA.b #$00 : STA.l TapRoll_StallCount
  JSR TapRoll_ComputeFrame
  LDA.b #$FF : STA.l !FlipRoll_UploadedTag
  LDA.b #$01 : STA.l TapRoll_Active
  LDA.b #!TAP_ROLL_SFX : STA.w $012E  ; crisp agile tumble whoosh SFX
  BRL .apply_roll_controls

  ; --- STATE 2: Active Minish Cap Forward Roll (18 frames) ---
  .state_active
  LDA.b $10 : CMP.b #$0E : BNE .active_live
    JSR TapRoll_ActiveEligible : BCS + : BRL .clear_and_exit : +
    BRL .done                         ; frozen cleanly during safe pause overlay
  .active_live
  JSR TapRoll_ActiveEligible : BCS + : BRL .clear_and_exit : +

  ; Solid wall/tree collision detector: if vanilla collision held Link at identical (X,Y)
  ; for 2 consecutive active-roll frames, trigger gentle wall/tree bonk mini-recoil + apple shake!
  LDA.b $22 : CMP.l TapRoll_PrevX : BNE .moved
  LDA.b $20 : CMP.l TapRoll_PrevY : BNE .moved
    LDA.l TapRoll_StallCount : INC A : STA.l TapRoll_StallCount
    CMP.b #$02 : BCS .enter_bonk
    BRA .tick_active_timer
  .moved
  LDA.b $22 : STA.l TapRoll_PrevX
  LDA.b $20 : STA.l TapRoll_PrevY
  LDA.b #$00 : STA.l TapRoll_StallCount

  .tick_active_timer
  LDA.l TapRoll_Timer : DEC A : STA.l TapRoll_Timer : BEQ .enter_recover
  JSR TapRoll_ComputeFrame
  LDA.b #$01 : STA.l TapRoll_Active
  BRL .apply_roll_controls

  .enter_recover
  LDA.b #$03 : STA.l TapRoll_State
  LDA.b #!TAP_ROLL_RECOVER_FRAMES : STA.l TapRoll_Timer
  JSR TapRoll_ComputeFrame            ; pose 6 = one-knee landing settle
  LDA.b #$01 : STA.l TapRoll_Active
  ; Dry ground only ($0351 == 0): puff one dash dust cloud on entering landing recovery.
  LDA.l $7E0351 : BNE .recover_no_dust
    LDY.b #$00 : LDA.b #$1E
    JSL !TAP_ROLL_ADD_DASH_DUST
    SEP #$30
  .recover_no_dust
  BRL .apply_roll_controls

  .enter_bonk
  ; Transition cleanly into State 4 (8-frame ~7 px gentle backward mini-recoil)
  LDA.b #$04 : STA.l TapRoll_State
  LDA.b #!TAP_ROLL_BONK_FRAMES : STA.l TapRoll_Timer
  LDA.b $22 : STA.l TapRoll_PrevX
  LDA.b $20 : STA.l TapRoll_PrevY
  LDA.b #$00 : STA.l TapRoll_StallCount
  LDA.l TapRoll_Dir : AND.b #$06 : STA.b $2F
  JSR TapRoll_ComputeFrame            ; pose 6 = braced recoil kneel facing obstacle
  LDA.b #$01 : STA.l TapRoll_Active

  ; 1. Trigger vanilla Overworld tree/bonk sprite shake (apples, bees, fairies, bonk items)
  JSL !TAP_ROLL_APPLY_RUMBLE

  ; 2. Trigger gentle 5-frame micro screen-shake via vanilla Ancilla1D_ScreenShake
  LDY.b #$01 : LDA.b #$1D
  JSL !TAP_ROLL_ADD_TREMOR : BCS .bonk_sfx
    LDA.b #!TAP_ROLL_BONK_SHAKE : STA.l $7E0C5E, X

  .bonk_sfx
  ; 3. Queue classic ALTTP bonk thud SFX3.$03 (preserving secret chime $1B / $32 like RepelDash)
  LDA.l $7E012F : AND.b #$3F
  CMP.b #$1B : BEQ .bonk_controls_jmp
  CMP.b #$32 : BEQ .bonk_controls_jmp
    LDA.b #!TAP_ROLL_BONK_SFX : STA.l $7E012F
  .bonk_controls_jmp
  BRL .apply_bonk_controls

  .clear_jmp
  BRL .clear_and_exit

  ; --- STATE 3: Landing Kneel Recovery (6 frames) ---
  .state_recover
  LDA.b $10 : CMP.b #$0E : BNE .recover_live
    JSR TapRoll_ActiveEligible : BCC .clear_jmp
    BRL .done
  .recover_live
  JSR TapRoll_ActiveEligible : BCC .clear_jmp

  LDA.l TapRoll_Timer : DEC A : STA.l TapRoll_Timer : BEQ .clear_jmp
  JSR TapRoll_ComputeFrame            ; keep pose 6 (kneel)
  LDA.b #$01 : STA.l TapRoll_Active
  BRA .apply_roll_controls

  ; --- STATE 4: Wall/Tree Bonk Gentle Mini-Recoil (8 frames, ~7 px backward) ---
  .state_bonk
  LDA.b $10 : CMP.b #$0E : BNE .bonk_live
    JSR TapRoll_ActiveEligible : BCC .clear_jmp
    BRL .done
  .bonk_live
  JSR TapRoll_ActiveEligible : BCC .clear_jmp

  ; Rear-wall collision safety: if Link is blocked behind him for 2 consecutive recoil frames,
  ; stop recoil cleanly facing the obstacle (never clip into rear walls!)
  LDA.b $22 : CMP.l TapRoll_PrevX : BNE .bonk_moved
  LDA.b $20 : CMP.l TapRoll_PrevY : BNE .bonk_moved
    LDA.l TapRoll_StallCount : INC A : STA.l TapRoll_StallCount
    CMP.b #$02 : BCS .bonk_finish
    BRA .tick_bonk_timer
  .bonk_moved
  LDA.b $22 : STA.l TapRoll_PrevX
  LDA.b $20 : STA.l TapRoll_PrevY
  LDA.b #$00 : STA.l TapRoll_StallCount

  .tick_bonk_timer
  LDA.l TapRoll_Timer : DEC A : STA.l TapRoll_Timer : BEQ .bonk_finish
  JSR TapRoll_ComputeFrame            ; keep pose 6 (kneel)
  LDA.b #$01 : STA.l TapRoll_Active

  ; Feed OPPOSITE D-pad vector into native collision while preserving visual facing ($2F = TapRoll_Dir)
  .apply_bonk_controls
  LDA.l TapRoll_Dir : AND.b #$06 : STA.b $2F
  LSR A : TAX
  LDA.l TapRoll_OppositeBit, X : STA.b $00
  BRA .write_roll_inputs

  .bonk_finish
  ; Restore Link's original obstacle-facing direction on clean recoil end
  LDA.l TapRoll_Dir : AND.b #$06 : STA.b $2F
  BRL .clear_and_exit

  ; Lock facing + forward D-pad vector into vanilla LinkState_Default movement & collision,
  ; and mask B/Y/A/X/L/R while keeping Start/Select ($30) responsive for pausing.
  .apply_roll_controls
  LDA.l TapRoll_Dir : AND.b #$06 : STA.b $2F
  LSR A : TAX
  LDA.l TapRoll_FacingBit, X : STA.b $00

  .write_roll_inputs
  LDA.b $F0 : AND.b #$30 : ORA.b $00 : STA.b $F0
  LDA.b $F4 : AND.b #$30 : STA.b $F4
  LDA.b $F2 : AND.b #$0F : STA.b $F2
  LDA.b $F6 : AND.b #$0F : STA.b $F6

  .done
  REP #$30 : PLY : PLX : PLA : PLP
  RTL
}

; =========================================================
; Sub-Velocity Override (tail-called from Masks/bunny_hood.asm LinkState_BunnyHoodRun)
; Entry: M=8, X=8; X = SubVelocityValues index (0=ground, $0C=shallow water/grass, etc.).
; Out:   A = sub-velocity byte, C=0 (CLC : RTL). Preserves X, Y, DBR.
; =========================================================
TapRoll_GetSubVel:
{
  JSL TapRoll_IsActive : BCC .vanilla
  CPX.b #$00 : BEQ .ground
  CPX.b #$0C : BNE .vanilla
    ; Shallow water / tall grass ($0351)
    LDA.l TapRoll_State
    CMP.b #$04 : BEQ .slosh_bonk
    CMP.b #$03 : BEQ .slosh_recover
      LDA.b #!TAP_ROLL_SLOSH_SPEED : CLC : RTL
    .slosh_recover
    LDA.b #!TAP_ROLL_SLOSH_RECOVER : CLC : RTL
    .slosh_bonk
    LDA.l TapRoll_Timer : CMP.b #$05 : BCC .slosh_bonk_lo
      LDA.b #!TAP_ROLL_BONK_SLOSH_HI : CLC : RTL
    .slosh_bonk_lo
    LDA.b #!TAP_ROLL_BONK_SLOSH_LO : CLC : RTL

  .ground
  LDA.l TapRoll_State
  CMP.b #$04 : BEQ .ground_bonk
  CMP.b #$03 : BEQ .ground_recover
    LDA.b #!TAP_ROLL_SPEED : CLC : RTL
  .ground_recover
  LDA.b #!TAP_ROLL_RECOVER_SPEED : CLC : RTL
  .ground_bonk
  LDA.l TapRoll_Timer : CMP.b #$05 : BCC .ground_bonk_lo
    LDA.b #!TAP_ROLL_BONK_SPEED_HI : CLC : RTL
  .ground_bonk_lo
  LDA.b #!TAP_ROLL_BONK_SPEED_LO : CLC : RTL

  .vanilla
  LDA.l $87E227, X                    ; vanilla SubVelocityValues, X
  CLC
  RTL
}

; =========================================================
; Full 1:1 Scale 2-Tile OAM Renderer (chained from FeatherFlip_DrawPoseHook @ $0DA94B)
; Entry: M=8, X=8, DBR=$0D; 3-byte JSL return to $0DA94F is still on stack.
; Draws TWO 16x16 OAM tiles in Link's Head ($0800,Y = CHR $00) and Body ($0804,Y = CHR $02)
; slots above vanilla LinkOAM_DrawShadow & foot ripples, then jumps to $0DAA18
; (LinkOAM_RunFinalAdjustments). Preserves $72, $04, $0352, DBR=$0D.
; =========================================================
TapRoll_DrawPose:
{
  ; Resolve Link's Head OAM byte offset into X (preserving $72 and $04 for $0DAA18!)
  REP #$30
  LDX.b $72
  LDA.l $0DA114, X                    ; LinkOAM_ElfBufferOffsetPointers
  STA.b $74
  LDA.b $04 : AND.w #$00FF : TAY
  LDA.b ($74), Y                      ; reads SetA/SetB from DBR=$0D
  AND.w #$00FF
  CLC : ADC.w $0352
  TAX                                 ; X = Link Head OAM slot offset ($0800,X; Body = $0804,X)

  SEP #$20
  ; Invisible Link ($4B == $0C): hide BOTH Head and Body slots cleanly
  LDA.b $4B : CMP.b #$0C : BNE .visible
    LDA.b #$F0
    STA.w $0801, X
    STA.w $0805, X
    REP #$20
    TXA : LSR #2 : TAX
    SEP #$20
    LDA.b #$01
    STA.w $0A20, X
    STA.w $0A21, X
    BRL .finish_oam
  .visible
  TXY                                 ; preserve Link Head OAM slot offset in Y

  ; Grounded base 16-bit screen origin: preserve genuine negative/onscreen 16-bit delta
  ; ([-32..255] so offscreen -20 clips), while falling back to LinkOAM low-byte delta
  ; when the camera high byte is mismatched (e.g. D8 boss arena):
  REP #$20
  LDA.b $22 : SEC : SBC.b $E2
  CMP.w #$FFE0 : BCS .sx_ok
  CMP.w #$0100 : BCC .sx_ok
    AND.w #$00FF
    CMP.w #$00F8 : BCC .sx_ok : ORA.w #$FF00
.sx_ok
  STA.b $0A
  LDA.b $20 : SEC : SBC.b $E8
  CMP.w #$FFE0 : BCS .sy_ok
  CMP.w #$0100 : BCC .sy_ok
    AND.w #$00FF
    CMP.w #$00F0 : BCC .sy_ok : ORA.w #$FF00
.sy_ok
  STA.b $06
  SEP #$20

  LDA.l TapRoll_State : CMP.b #$04 : BNE .no_bonk_hop
    LDA.l TapRoll_Timer : CMP.b #(!TAP_ROLL_BONK_FRAMES+1) : BCC +
      LDA.b #!TAP_ROLL_BONK_FRAMES
    +
    REP #$20 : AND.w #$00FF : TAX
    LDA.l TapRoll_BonkHopY, X : AND.w #$00FF : STA.b $0E
    LDA.b $06 : SEC : SBC.b $0E : STA.b $06
    SEP #$20
  .no_bonk_hop

  ; Human MC Link ($BC == $10) AND MC Fierce Deity Link ($BC == $7D) both use the full
  ; 21-frame authentic Minish Cap ground-roll OAM path; custom non-MC Wardrobe outfits
  ; ($BC in $75..$7A, $FE..$FF) use the R1 Native ZSPR Tumble-Flip path below.
  LDA.b $BC : CMP.b #$10 : BEQ .mc_roll_oam
              CMP.b #$7D : BNE .alt_zspr_roll
  .mc_roll_oam

  ; Attribute byte ($0C) = BG priority ($65) | SP-7 ($0347) | H-flip ($40 if Right $06)
  LDA.b $65 : ORA.w $0347
  PHA
  LDA.l TapRoll_Dir : CMP.b #$06 : BNE .no_hflip
    PLA : ORA.b #$40 : BRA .store_attr
  .no_hflip
  PLA
  .store_attr
  STA.b $0C

  ; Validated frame index (0..20) -> X (16-bit, hi=0); OAM byte offset remains in Y!
  LDA.l TapRoll_Frame : CMP.b #!TAP_ROLL_FRAME_COUNT : BCC +
    LDA.b #$00
  +
  REP #$20 : AND.w #$00FF : TAX : SEP #$20

  ; --- Emit Tile 0 (Head slot $0800,Y, CHR $00, front layer) ---
  LDA.b #$00 : STA.b $0D
  LDA.l TapRoll_Tile0X, X : STA.b $08
  LDA.l TapRoll_Tile0Y, X : STA.b $09
  JSR TapRoll_EmitOamSlot

  ; --- Emit Tile 1 (Body slot $0804,Y, CHR $02, back layer) ---
  INY #4
  LDA.b #$02 : STA.b $0D
  LDA.l TapRoll_Tile1X, X : STA.b $08
  LDA.l TapRoll_Tile1Y, X : STA.b $09
  JSR TapRoll_EmitOamSlot
  BRA .finish_oam

  .alt_zspr_roll
  ; Native .zspr side poses face RIGHT, so H-flip ($40) when rolling LEFT ($04).
  LDA.b $65 : ORA.w $0347
  PHA
  LDA.l TapRoll_Dir : CMP.b #$04 : BNE .alt_no_hflip
    PLA : ORA.b #$40 : BRA .alt_attr_base
  .alt_no_hflip
  PLA
  .alt_attr_base
  STA.b $0C

  ; Mid-roll tumble window: State 2, elapsed frames 3..11 (Timer 15..7) -> OAM V-flip ($80)
  LDA.l TapRoll_State : CMP.b #$02 : BNE .alt_upright
  LDA.b #!TAP_ROLL_ACTIVE_FRAMES : SEC : SBC.l TapRoll_Timer
  CMP.b #$03 : BCC .alt_upright
  CMP.b #$0C : BCS .alt_upright
    LDA.b $0C : ORA.b #$80 : STA.b $0C
    ; Inverted tumble ball: Head ($00) tucked low (dy=+7), Body ($02) tucked high (dy=+1)
    STZ.b $08
    LDA.b #$00 : STA.b $0D
    LDA.b #$07 : STA.b $09
    JSR TapRoll_EmitOamSlot
    INY #4
    STZ.b $08
    LDA.b #$02 : STA.b $0D
    LDA.b #$01 : STA.b $09
    JSR TapRoll_EmitOamSlot
    BRA .finish_oam

  .alt_upright
  ; Upright launch (0..2), unroll (12..17), kneel recovery (State 3), and bonk (State 4):
  ; Head ($00) tucked crouch (dy=+3), Body ($02) native ground (dy=+8).
  STZ.b $08
  LDA.b #$00 : STA.b $0D
  LDA.b #$03 : STA.b $09
  JSR TapRoll_EmitOamSlot
  INY #4
  STZ.b $08
  LDA.b #$02 : STA.b $0D
  LDA.b #$08 : STA.b $09
  JSR TapRoll_EmitOamSlot

  .finish_oam
  SEP #$30
  PLA : PLA : PLA                     ; drop 3-byte JSL return inside LinkOAM_DrawPose
  JML $0DAA18                         ; LinkOAM_RunFinalAdjustments
}

; Writes one 16x16 OAM slot at $0800,Y + hi-table $0A20,(Y>>2).
; Mirroring dx across Link centerline x=+8 maps [dx, dx+16) -> [-dx, -dx+16).
TapRoll_EmitOamSlot:
{
  PHX
  LDA.b $08
  BIT.b $0C : BVC .dx_ready
    EOR.b #$FF : INC A
  .dx_ready
  REP #$20
  AND.w #$00FF
  BIT.w #$0080 : BEQ + : ORA.w #$FF00 : +
  CLC : ADC.b $0A : STA.b $0E

  SEP #$20
  LDA.b $09
  REP #$20
  AND.w #$00FF
  BIT.w #$0080 : BEQ + : ORA.w #$FF00 : +
  CLC : ADC.b $06 : STA.b $74

  ; Clean 16-bit screen bounds check (zero edge wraparound!)
  CLC : ADC.w #$000F : CMP.w #$00EF : BCS .offscreen
  LDA.b $0E : CLC : ADC.w #$000F : CMP.w #$010F : BCS .offscreen

  SEP #$20
  LDA.b $0E : STA.w $0800, Y
  LDA.b $74 : STA.w $0801, Y
  LDA.b $0D : STA.w $0802, Y
  LDA.b $0C : STA.w $0803, Y
  LDA.b $0F : AND.b #$01 : ORA.b #$02 : PHA
  REP #$20
  TYA : LSR #2 : TAX
  SEP #$20
  PLA : STA.w $0A20, X
  PLX
  RTS

  .offscreen
  SEP #$20
  LDA.b #$F0 : STA.w $0801, Y
  REP #$20
  TYA : LSR #2 : TAX
  SEP #$20
  LDA.b #$01 : STA.w $0A20, X
  PLX
  RTS
}

; =========================================================
; In-Place NMI Head+Body DMA Prefix (chained from FeatherFlip_LinkDmaPrefix @ $008A0C)
; Entry: M=8, X=16, DBR=$00; DMA0..4=$1801, VMAIN=$80, $4304=$4314=$4324=$10.
; Replaces vanilla $008A0C..$008A5B (320 B Head+Body+Aux) IN PLACE:
;   - Held roll/bonk frame (cache hit): 0 B DMA (saves 320 B vs vanilla, 576 B vs tail-DMA!)
;   - Pose-change roll/bonk frame: 256 B (2 x 128 B into $4000/$4100; saves 64 B vs vanilla!)
;   - Exits via JML $008A5C with exact invariants VMADDR=$4050, X=$0040, M=8, X=16, DBR=$00.
;   - Inactive: disarms State=1 on $10==$0E (NPC dialogue double-seal), invalidates cache
;     ($FF -> !FlipRoll_UploadedTag), and replays vanilla LDY #$4100 : STY $2116 : JML $008A12.
; =========================================================
TapRoll_LinkDmaPrefix:
{
  LDA.l TapRoll_Active : BNE .chk_valid
    ; Double-seal against NPC textbox opened on Frame 0: disarm State=1 on $10==$0E VBlank!
    LDA.b $10 : CMP.b #$0E : BNE .native
      LDA.l TapRoll_Marker   : CMP.b #(!TAP_ROLL_MAGIC&$FF) : BNE .native
      LDA.l TapRoll_Marker+1 : CMP.b #(!TAP_ROLL_MAGIC>>8)  : BNE .native
      LDA.l TapRoll_State : CMP.b #$01 : BNE .native
        LDA.b #$00 : STA.l TapRoll_State : STA.l TapRoll_Timer
  .native
if defined("MERMAID_FORM_DEFINED")
  JML Mermaid_LinkDmaPrefix
else
  LDA.b #$FF : STA.l !FlipRoll_UploadedTag
  LDY.w #$4100 : STY.w $2116
  JML $008A12
endif

  .chk_valid
  JSL TapRoll_IsActive : BCC .native
  ; Human MC Link ($BC == $10) -> TapRoll_Gfx (tag $80..$94)
  ; MC Fierce Deity ($BC == $7D) -> TapRoll_FdGfx (tag $A0..$B4, remapped gunmetal boots/white eyes/warpaint)
  ; Custom Wardrobe outfits ($75..$7A, $FE..$FF) -> vanilla $008A12 native .zspr DMA!
  LDA.b $BC : CMP.b #$10 : BEQ .mc_human_tag
              CMP.b #$7D : BNE .native
    LDA.b #$A0 : BRA .mc_build_tag
  .mc_human_tag
    LDA.b #$80
  .mc_build_tag
  PHA                                   ; 1,S = tag base ($80 human, $A0 FD)
  LDA.l TapRoll_Frame : CMP.b #!TAP_ROLL_FRAME_COUNT : BCC +
    LDA.b #$00
  +
  ORA 1, S
  CMP.l !FlipRoll_UploadedTag : BEQ .cache_hit_pop
    STA.l !FlipRoll_UploadedTag
    AND.b #$1F                          ; frame index 0..20
    XBA                                 ; B (high byte) = frame index
    PLA : CMP.b #$A0 : BNE .use_human_base
      LDA.b #$00 : REP #$20 : CLC : ADC.w #TapRoll_FdGfx : TAY : BRA .do_dma
    .use_human_base
      LDA.b #$00 : REP #$20 : CLC : ADC.w #TapRoll_Gfx : TAY
    .do_dma
    SEP #$20
    LDA.b #TapRoll_Gfx>>16 : STA.w $4304

    ; Burst 1 — Top rows of Tile 0 + Tile 1 (128 B) -> VRAM $4000..$403F (CHR $00..$03)
    LDX.w #$4000 : STX.w $2116
    STY.w $4302
    LDX.w #$0080 : STX.w $4305
    LDA.b #$01 : STA.w $420B

    ; Burst 2 — Bottom rows of Tile 0 + Tile 1 (128 B) -> VRAM $4100..$413F (CHR $10..$13)
    LDX.w #$4100 : STX.w $2116
    REP #$20
    TYA : CLC : ADC.w #$0080 : STA.w $4302
    SEP #$20
    LDX.w #$0080 : STX.w $4305
    LDA.b #$01 : STA.w $420B
    BRA .cache_hit

  .cache_hit_pop
  PLA
  .cache_hit
  ; Exact $008A5C entry invariants: VMADDR=$4050, X=$0040, M=8, X=16, DBR=$00
  LDY.w #$4050 : STY.w $2116
  LDX.w #$0040
  JML $008A5C                           ; LDA #$7E : STA $4304..$4344 -> Sword/Shield/Rupee/etc. DMA
}

; =========================================================
; Animation Tables, Per-Frame 2-Tile Offsets & Full-Scale 4BPP Art ($1500 B)
; =========================================================

; 18-frame active ground-roll timeline (elapsed 0..17 -> authentic MC poses 0..5, 3f/pose):
;   0..2   (3f): 0 = Forward Dive
;   3..5   (3f): 1 = Shoulder Tuck
;   6..8   (3f): 2 = 90 deg Roll Ball
;   9..11  (3f): 3 = 180 deg Inverted Roll
;  12..14  (3f): 4 = 270 deg Spin-Out
;  15..17  (3f): 5 = Low Unroll
; (Followed by 6-frame State 3 landing recovery on pose 6 = Kneel!)
TapRoll_Timeline:
  db 0, 0, 0
  db 1, 1, 1
  db 2, 2, 2
  db 3, 3, 3
  db 4, 4, 4
  db 5, 5, 5
assert pc()-TapRoll_Timeline == !TAP_ROLL_ACTIVE_FRAMES, "TapRoll_Timeline length mismatch"

; Base frame offset by (TapRoll_Dir >> 1): 0=Up(14), 1=Down(0), 2=Left(7), 3=Right(7)
TapRoll_DirBase:
  db 14, 0, 7, 7

; D-pad bit ($F0 low nibble) by (TapRoll_Dir >> 1): 0=Up($08), 1=Down($04), 2=Left($02), 3=Right($01)
TapRoll_FacingBit:
  db $08, $04, $02, $01

; Opposite D-pad bit for State 4 bonk mini-recoil: 0=Up->Down($04), 1=Down->Up($08), 2=Left->Right($01), 3=Right->Left($02)
TapRoll_OppositeBit:
  db $04, $08, $01, $02

; Subtle 2->1->0 px vertical bump-hop visual lift by State 4 TapRoll_Timer (0..8)
TapRoll_BonkHopY:
  db 0, 0, 0, 0, 0, 1, 1, 2, 2
assert pc()-TapRoll_BonkHopY == !TAP_ROLL_BONK_FRAMES+1, "TapRoll_BonkHopY length mismatch"

; Per-frame signed 8-bit OAM offsets relative to (LinkSX, LinkSY).
; Must match RollFrameSpec.oam_offsets in Scripts/Generate/build_roll_art.py!
;                  Down 0..6                     Side 7..13                    Up 14..20
TapRoll_Tile0X:
  db -1, -1, -1,  0, -1,  0,  0,    0, -2, -1,  0, -1, -1,  0,   -1,  0, -1, -1, -1, -1,  0
TapRoll_Tile0Y:
  db  3,  4,  1,  3,  3,  3,  2,    4,  6,  3,  2,  5,  5,  4,    2,  3,  3,  2,  4,  5,  2
TapRoll_Tile1X:
  db  1,  1,  1,  0,  1,  1,  0,    1,  2,  2,  0,  1,  1,  1,    1,  0,  1,  1,  1,  1,  0
TapRoll_Tile1Y:
  db  6,  6,  5,  5,  5,  6,  6,    6,  6,  5,  5,  5,  6,  6,    6,  6,  5,  5,  5,  6,  6
assert pc()-TapRoll_Tile0X == !TAP_ROLL_FRAME_COUNT*4, "TapRoll OAM offset table size mismatch"

; 21 x 256 B full-scale 2-tile 4BPP frames (5,376 bytes = $1500),
; generated by Scripts/Generate/build_roll_art.py
TapRoll_Gfx:
  incbin "Data/graphics/link/tap_roll.4bpp"
TapRoll_GfxEnd:
assert TapRoll_GfxEnd-TapRoll_Gfx == $1500, "tap_roll.4bpp must be 21 x 256 B 2-tile frames (5376B)"

; 21 x 256 B Fierce Deity remapped MC roll frames (5,376 bytes = $1500: gunmetal boots,
; blank glowing white eyes, cheek warpaint), generated by Scripts/Generate/build_mc_fierce_deity.py
TapRoll_FdGfx:
  incbin "Data/graphics/link/tap_roll_fd.4bpp"
TapRoll_FdGfxEnd:
assert TapRoll_FdGfxEnd-TapRoll_FdGfx == $1500, "tap_roll_fd.4bpp must be 21 x 256 B 2-tile frames (5376B)"
assert (TapRoll_Gfx>>16) == ((TapRoll_FdGfxEnd-1)>>16), "TapRoll_Gfx/TapRoll_FdGfx crossed Bank $5E boundary"

TapRoll_Bank5EEnd:
assert pc() <= $5EC400, "TapRoll exceeded Bank $5E slice ($5E9000-$5EC3FF; $5EC400-$5ECBFF abyss_gbc_bank5e_tail, $5ECC00-$5ED0FF Deku Stick OAM renderer, $5ED100-$5EDFFF FeatherFlip_FdGfx)"
print "Bank5E TapRoll End:               ", pc, " (", dec($5EC400-pc()), " B free before $5EC400, used ", dec(TapRoll_Bank5EEnd-TapRoll_Bank5EStart), " B)"

pullpc

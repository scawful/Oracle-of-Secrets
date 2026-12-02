; =========================================================
; Zarby Feather + Minish Cap 16-bit Link Full-Scale Somersault Flip (V2)
;
; All code and 15-frame 2-OAM-tile 4BPP art ($0F00 bytes,
; Data/graphics/link/feather_flip.4bpp) live in Bank $5F tail ($5FE800-$5FFFFF)
; — 0 bytes in Bank $2B!
;
; Behavior:
;   - 16-bit Human Minish Cap Link (!CurrentMask == $00, $BC == $10, $02E0 == $00,
;     not KORL mounted) performs a full 1:1 scale 29-frame Minish Cap somersault
;     flip on Roc's Feather jump across all 4 directions (Down, Side [H-flipped
;     around Link's centerline for Right], Up), using TWO 16x16 OAM tiles:
;       Tile 0 = CHR $00 (Link Head slot $0800,X / VRAM $4000/$4100)
;       Tile 1 = CHR $02 (Link Body slot $0804,X / VRAM $4020/$4120)
;     streamed in TWO contiguous 128 B NMI bursts (256 B total) strictly into
;     Link's own Head+Body VRAM while preserving vanilla LinkOAM_DrawShadow and
;     hiding Shield. Landing automatically restores native Link Head+Body via
;     vanilla NMI ($008A0C) with zero restore DMA.
;   - GBC Link form (!CurrentMask == $06 / $BC == $3B) and all Masks / Mounts /
;     Swimming bypass the somersault flip completely and retain native jump frames.
;   - Protected OAM dropable VRAM ($0B/$1B Rupee, $0E/$0F Receipt/Bird, $20-$25
;     Follower/P2, $26 Boomerang, $28-$29 Shadow/Heart, $2A-$2D Arrows, $2E-$2F
;     Bombchu, $07 Shield/DekuWings/GustJar) is NEVER touched.
; =========================================================

!FEATHER_FLIP_DEFINED      = 1
!FEATHER_FLIP_MAGIC        = $464C  ; 'FL' cold-init sentinel
!FEATHER_FLIP_DURATION     = 29     ; $1D active somersault frames (fits $46=$20 arc)
!FEATHER_FLIP_FRAME_COUNT  = 15     ; 3 dirs (Down 0..4, Side 5..9, Up 10..14) x 5 frames
!FeatherJumpSpeed          = $17    ; Normal jump (~54 px / 3.4 tiles: clears 3-tile pits, blocks 4-tile pits)
!FeatherDashJumpSpeed      = $1E    ; Pegasus Boots dash jump (~69 px / 4.3 tiles: clears 4-tile pits, blocks 5-tile pits)
!FlipRoll_UploadedTag      = $7FF3BB ; shared 1-byte dedup cache: $FF=vanilla, $00-$0E=Flip, $20-$2E=FD Flip, $80-$94=Roll, $A0-$B4=FD Roll

; Fallback transient WRAM equates for standalone assembly fixtures
if not(defined("FEATHER_FLIP_WRAM_DEFINED"))
  FeatherFlip_Marker = $7FF3F4
  FeatherFlip_Timer  = $7FF3F6
  FeatherFlip_Frame  = $7FF3F7
  FeatherFlip_Dir    = $7FF3F8
  FeatherFlip_Active = $7FF3F9
endif
if not(defined("MINISH_HOP_WRAM_DEFINED"))
  MinishHop_FlipActive = $7ECFC9
endif

!FEATHER_KORL_MOUNTED = $7FF3D4
!FEATHER_KORL_MARKER  = $7FF3E2
!FEATHER_FD_OWNED     = $7EF468
!FEATHER_BIND_ACTION  = $7E02B5
!FEATHER_BIND_BUTTON  = $7E02B6
!FEATHER_BIND_VER     = $7EF3B9
!FEATHER_BIND_Y       = $7EF3BA
!FEATHER_BIND_X       = $7EF3BB
if defined("KORL_MOUNT_DEFINED")
  assert KORL_Mounted == !FEATHER_KORL_MOUNTED, "KORL_Mounted address drifted from FeatherFlip guard"
  assert KORL_Marker  == !FEATHER_KORL_MARKER,  "KORL_Marker address drifted from FeatherFlip guard"
endif
if defined("EQUIP_EXTRA_SRAM_DEFINED")
  assert FierceDeityMaskOwned == !FEATHER_FD_OWNED, "FierceDeityMaskOwned drifted from FeatherFlip guard"
endif

; =========================================================
; Vanilla Hooks (Bank $07 + Bank $0D)

org $07AFF8 ; LinkItem_BugCatchingNet
LinkItem_JumpFeather_NetHook:
{
  BIT $3A : BVS .return ;if Y or B are already pressed
    LDA $6C : BNE .return ; if we are standing in a dooray or not
      ; Link_CheckNewY_ButtonPress
      JSR $B073 : BCC .return ; Check if we just pressed Y Button
        JSL LinkItem_JumpFeather
  .return
  RTS
}

; Prevent Link from taking damage while jumping spikes
; TileDetect_MainHandler_no_moon_pearl
org $07D242 ; @hook module=Items
  JSL CheckIfJumpingForSpikeDamage
  NOP #2
assert pc() <= $07D248

; LinkOAM_DrawPose ($0DA94B): 4-byte surgical hook replacing REP #$30 : LDX.b $72.
; Runs AFTER LinkOAM_DrawShadow ($0DA857) so vanilla airborne shadow stays intact;
; inactive path replays REP #$30 : LDX.b $72 : RTL with zero impact on GBC/Masks/Mounts.
org $0DA94B ; @hook module=Items name=FeatherFlip_DrawPoseHook kind=jsl target=FeatherFlip_DrawPoseHook expected_m=8 expected_x=8
  assert read4($0DA94B) == $72A630C2, "Expected LinkOAM_DrawPose entry (REP #$30 : LDX $72) at $0DA94B"
  assert read2($008A5C) == $7EA9 && read3($008A5E) == $43048D, "Expected vanilla Link DMA continuation (LDA #$7E : STA $4304) at $008A5C"
  JSL FeatherFlip_DrawPoseHook
assert pc() == $0DA94F

; =========================================================
; Bank $5F Tail ($5FE800-$5FFFFF) — 0 bytes in Bank $2B!
; (Note: Items/ocarina.asm pushed Bank $2B before this file, and
; Items/book_of_secrets.asm pops it after, so Bank $2B stays untouched.)

; Guard against SpecialSoaring tail ($5FDB00..SpecialSoaring_CodeEnd) overrunning
; our Bank $5F slot at $5FE800. Use !SPECIAL_SOARING_END_DEFINED / !SpecialSoaring_Count
; (Asar defined() only checks !defines, not labels) and verify pc() directly at slot entry.
if defined("SPECIAL_SOARING_END_DEFINED") || defined("SpecialSoaring_Count")
  assert SpecialSoaring_CodeEnd <= $5FE800, "SpecialSoaring_CodeEnd overruns FeatherFlip Bank $5F slot ($5FE800)"
endif
org $5FE800 ; @manifest-org-bank=$5F
assert pc() == $5FE800, "FeatherFlip Bank $5F slot did not originate at $5FE800"
FeatherFlip_Bank5FStart:

LinkItem_JumpFeather:
{
  JSL Link_ResetSwimmingState
  LDA $46 : BEQ + : RTL : +
    if defined("ROCS_CAPE_DEFINED")
      JSL RocsCape_OnTakeoff
    endif
    ; Detect active Pegasus Boots sprint ($0372 != 0 or $5D == $11, charge timer $0374 == 0)
    ; BEFORE overwriting $5D = #$02. Preserves normal jump when charging in place ($0374 > 0).
    LDA.l $7E0374 : BNE .normal_takeoff
    LDA.l $7E0372 : BNE .dash_takeoff
    LDA.b $5D : CMP.b #$11 : BNE .normal_takeoff
    .dash_takeoff
      ; Clear Pegasus Boots dash latches cleanly so Link enters clean airborne recoil.
      LDA.b #$00
      STA.l $7E0372 : STA.l $7E036C : STA.l $7E0306
      STA.l $7E030A : STA.l $7E030B : STA.l $7E030D : STA.l $7E02F1
      STZ.b $5E
      LDA.b $3B : AND.b #$7F : STA.b $3B
      LDA.b $50 : AND.b #$FE : STA.b $50
      LDA.b $3A : AND.b #$7F : STA.b $3A
      ; Use held D-pad if present, else default to Link's dash facing ($2F) so A + Y/X
      ; launches forward cleanly even when D-pad is released during a Boots sprint.
      LDA.b $F0 : AND.b #$0F : BNE .dash_have_dir
        PHX
        LDA.b $2F : AND.b #$06 : LSR A : TAX
        LDA.l Feather_FacingToDpad, X
        PLX
      .dash_have_dir
      PHA                              ; 1,S = dir_mask
      LDA.b #!FeatherDashJumpSpeed     ; A = +dash speed
      BRA .launch_body
    .normal_takeoff
      ; Read held directions ($F0), not only new presses ($F4). With $F4,
      ; holding a direction and then pressing Y gave a hop in place.
      LDA.b $F0 : AND.b #$0F : PHA     ; 1,S = dir_mask
      LDA.b #!FeatherJumpSpeed         ; A = +normal speed
    .launch_body
      PHA                              ; 1,S = +spd, 2,S = dir_mask
      EOR.b #$FF : INC A : PHA         ; 1,S = -spd, 2,S = +spd, 3,S = dir_mask

      LDA #$02 : STA $5D ; set link state recoil
      LDA #$02 : STA $4D ; set jumping state (ledge hop)
      LDA #$20 : STA $46 ; length of the jump
      LDA #$24 ; Height of the jump

      ; Set vertical resistance
      STA $29
      STA $02C7

      ; Set Links direction to right(?)
      LDA #$08 : STA $0340 : STA $67

      ; Reset Link movement offsets and leftover recoil speed
      STZ $31 : STZ $30
      STZ $27 : STZ $28

      LDA 3, S : AND.b #$08 : BEQ .no_up
        LDA 1, S : STA.b $27 ; Vertical recoil (Up)
      .no_up
      LDA 3, S : AND.b #$04 : BEQ .no_down
        LDA 2, S : STA.b $27 ; Vertical recoil (Down)
      .no_down
      LDA 3, S : AND.b #$02 : BEQ .no_left
        LDA 1, S : STA.b $28 ; Horizontal recoil (Left)
      .no_left
      LDA 3, S : AND.b #$01 : BEQ .no_right
        LDA 2, S : STA.b $28 ; Horizontal recoil (Right)
      .no_right
      PLA : PLA : PLA

      ; Arm Minish Cap somersault flip (16-bit MC Link only; GBC/Masks/Mounts bypass!)
      JSR FeatherFlip_Start
if defined("MINECART_WAVE2_BANK6C")
      LDA.b $35 : BEQ .no_cart_dismount
        JSL Minecart_OnPlayerFeatherJump
      .no_cart_dismount
endif
  .cant_use_it
  RTL
}

; Maps ($2F >> 1) facing index (0=Up, 1=Down, 2=Left, 3=Right) to $F0 D-pad mask.
Feather_FacingToDpad:
  db $08, $04, $02, $01

; Allows Roc's Feather / Roc's Cape launch directly out of an active Pegasus Boots sprint
; ($5D == $11, $0372 != 0, $0374 == 0), since vanilla LinkState_Dashing skips Y-item dispatch.
; Entry: M=8, X=any (does not rely on X width), DBR=any. Preserves X, Y, DBR; clobbers A.
Feather_TryBootsDashJump:
{
  LDA.b $10
  CMP.b #$07 : BEQ .mod_ok
  CMP.b #$09 : BEQ .mod_ok
  CMP.b #$0B : BEQ .mod_ok
.ret_early
  RTS
.mod_ok
  LDA.b $11 : ORA.b $6C : ORA.b $46 : BNE .ret_early
  LDA.l $7E02E4 : ORA.l $7E0FFC : ORA.l $7E02E0 : ORA.l InCutScene : BNE .ret_early
  ; Require active sprint (not stationary Boots charge while $0374 > 0).
  LDA.l $7E0372 : BEQ .ret_early
  LDA.l $7E0374 : BNE .ret_early
  ; Require Feather/Cape owned and eligible form (Human $00, GBC $06, Farore $0A, FD $0D).
  LDA.l $7EF34D : BEQ .ret_early
  LDA.l $7E02B2
  BEQ .form_ok
  CMP.b #$06 : BEQ .form_ok
  CMP.b #$0A : BEQ .form_ok
  CMP.b #$0D : BNE .ret_early
.form_ok
  LDA.l !FEATHER_KORL_MARKER   : CMP.b #$4C : BNE .korl_ok
  LDA.l !FEATHER_KORL_MARKER+1 : CMP.b #$4B : BNE .korl_ok
  LDA.l !FEATHER_KORL_MOUNTED  : BNE .ret_early
.korl_ok
  ; Check fresh Y press ($F4 & $40) when Feather ($11) is on Y ($0202 or SavedY).
  LDA.b $F4 : AND.b #$40 : BEQ .chk_x
    LDA.l $7E0202 : CMP.b #$11 : BEQ .do_y
    LDA.l !FEATHER_BIND_VER : CMP.b #$01 : BNE .chk_x
    LDA.l !FEATHER_BIND_Y : CMP.b #$11 : BNE .chk_x
  .do_y
    LDA.b #$11 : STA.l !FEATHER_BIND_ACTION
    LDA.b #$00 : STA.l !FEATHER_BIND_BUTTON
    BRA .launch
.chk_x
  ; Check fresh X press ($F6 & $40) when Feather ($11) is bound to X (SavedX).
  LDA.b $F6 : AND.b #$40 : BEQ .ret
    LDA.l !FEATHER_BIND_VER : CMP.b #$01 : BNE .ret
    LDA.l !FEATHER_BIND_X : CMP.b #$11 : BNE .ret
    LDA.b #$11 : STA.l !FEATHER_BIND_ACTION
    LDA.b #$01 : STA.l !FEATHER_BIND_BUTTON
.launch
  PHP : REP #$30 : PHX : PHY : SEP #$30
  JSL LinkItem_JumpFeather
  REP #$30 : PLY : PLX : PLP
.ret
  RTS
}

; =========================================================
; Y contains our armor value
; Currently requires a very close jump and will still
; damage the player midair if you jump from too far away.

CheckIfJumpingForSpikeDamage:
{
  PHB : PHK : PLB
  ; Check Z pos of Link (or Whisp Ring $0A spike-floor immunity)
  LDA $5D : CMP.b #$02 : BEQ .airborne
if defined("EXTRA_MASKS_DEFINED")
  LDA.l RingSlot1 : CMP.b #!RingID_Whisp : BEQ .airborne
endif
    ; Bank $5F has no $0000-$1FFF WRAM mirror in LoROM; use 24-bit $7E0373.
    LDA.w .spike_floor_damage, Y : STA.l $7E0373
  .airborne
  PLB
  RTL

  .spike_floor_damage
    db $08 ; green
    db $08 ; blue
    db $04 ; red
}

; =========================================================
; Minish Cap Somersault Flip Runtime (Bank $5F)
; =========================================================

; Clears volatile flip state and initializes magic marker $464C.
; Entry/Exit: M=8, X=8; preserves X, Y, DBR.
FeatherFlip_Clear:
{
  LDA.b #(!FEATHER_FLIP_MAGIC&$FF) : STA.l FeatherFlip_Marker
  LDA.b #(!FEATHER_FLIP_MAGIC>>8)  : STA.l FeatherFlip_Marker+1
  LDA.b #$00
  STA.l FeatherFlip_Timer
  STA.l FeatherFlip_Active
  STA.l MinishHop_FlipActive
  LDA.b #$FF : STA.l !FlipRoll_UploadedTag
  RTS
}

; Checks whether 16-bit Minish Cap Human Link & active jump context allow flipping.
; Entry/Exit: M=8, X=any (never touches X/Y); preserves X, Y, DBR; clobbers A. Out: C=1 eligible, C=0 no.
FeatherFlip_ContextEligible:
{
  ; 16-bit MC Link check:
  ;   - Human MC Link: !CurrentMask ($7E02B2) == $00 AND !LinkGraphics ($BC) == $10
  ;   - MC Fierce Deity: !CurrentMask == $0D, owned ($7EF468 == 1), AND $BC == $7D
  ;   - $7E02E0 == $00 (excludes vanilla bunny/pearlless state)
  LDA.l $7E02B2 : BEQ .chk_human_bank
    CMP.b #$0D : BNE .no_early
    LDA.l !FEATHER_FD_OWNED : CMP.b #$01 : BNE .no_early
    LDA.b $BC : CMP.b #$7D : BEQ .gfx_ok
    BRA .no_early
  .chk_human_bank
  LDA.b $BC : CMP.b #$10 : BNE .no_early
  .gfx_ok
  LDA.l $7E02E0 : BNE .no_early

  ; Never flip while mounted on King of Red Lions
  LDA.l !FEATHER_KORL_MARKER   : CMP.b #$4C : BNE .korl_ok
  LDA.l !FEATHER_KORL_MARKER+1 : CMP.b #$4B : BNE .korl_ok
  LDA.l !FEATHER_KORL_MOUNTED  : BNE .no_early
  .korl_ok

  ; Active Roc's Feather jump state only (not swimming, not pit, not damage recoil, not bouncing)
  LDA.b $5D : CMP.b #$02 : BNE .no_early ; LinkState_Recoil
  LDA.b $4D : CMP.b #$02 : BNE .no_early ; ledge-hop / feather jump substate
  LDA.l MinishHop_FlipActive : BNE .skip_02c6
    LDA.l $7E02C6 : BNE .no_early        ; touchdown bounce started -> flip done
  .skip_02c6
  LDA.b $5B : BNE .no_early              ; falling into pit
  LDA.l $7E0345 : BNE .no_early          ; deep water flag
  LDA.l InCutScene : BNE .no_early       ; cutscene active
  BRA .chk_module
  .no_early
  CLC : RTS

  .chk_module
  ; Gameplay modules ($07 UW, $09 OW, $0B Special OW) with $11==0,
  ; or safe $0E pause/dialogue overlay ($01/$02/$04/$08/$09/$0B or $07/$0A fade-out $0200==0).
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

; Starts the 29-frame somersault flip on Roc's Feather takeoff (M=8, X=8).
; Preserves X, Y, DBR.
FeatherFlip_Start:
{
  JSR FeatherFlip_ContextEligible : BCC .ineligible
  ; Do not start inside $0E overlay
  LDA.b $10 : CMP.b #$0E : BEQ .ineligible

  LDA.b #(!FEATHER_FLIP_MAGIC&$FF) : STA.l FeatherFlip_Marker
  LDA.b #(!FEATHER_FLIP_MAGIC>>8)  : STA.l FeatherFlip_Marker+1
  LDA.b $2F : AND.b #$06 : STA.l FeatherFlip_Dir
  LDA.b #!FEATHER_FLIP_DURATION : STA.l FeatherFlip_Timer
  JSR FeatherFlip_ComputeFrame
  LDA.b #$FF : STA.l !FlipRoll_UploadedTag
  LDA.b #$01 : STA.l FeatherFlip_Active
  RTS

  .ineligible
  JMP FeatherFlip_Clear
}

; External JSL entry for Minish Portal somersault flip (M=8, X=8; preserves X, Y, DBR).
FeatherFlip_StartExternal:
{
  LDA.b #$01 : STA.l MinishHop_FlipActive
  JSR FeatherFlip_Start
  RTL
}

; External JSL entry for Stretch-Mushroom launches (hand pull and Gust Jar pull).
; Same flip as a Roc's Feather takeoff; does not set MinishHop_FlipActive, so the
; flip ends at the touchdown bounce like a feather jump. M=8, X=8; preserves X, Y, DBR.
FeatherFlip_StartLaunch:
{
  JSR FeatherFlip_Start
  RTL
}

; External JSL entry to disarm somersault flip cleanly (M=8, X=8; preserves X, Y, DBR).
FeatherFlip_ClearExternal:
{
  JSR FeatherFlip_Clear
  RTL
}

; Maps (FeatherFlip_Dir, FeatherFlip_Timer) -> FeatherFlip_Frame (0..14).
; Entry/Exit: M=8, X=8; preserves X, Y, DBR.
FeatherFlip_ComputeFrame:
{
  PHX
  ; elapsed = !FEATHER_FLIP_DURATION - Timer (clamped 0..28)
  LDA.b #!FEATHER_FLIP_DURATION : SEC : SBC.l FeatherFlip_Timer
  CMP.b #!FEATHER_FLIP_DURATION : BCC +
    LDA.b #(!FEATHER_FLIP_DURATION-1)
  +
  TAX
  LDA.l FeatherFlip_Timeline, X : PHA  ; subframe 0..4

  LDA.l FeatherFlip_Dir : AND.b #$06 : LSR A : TAX
  LDA.l FeatherFlip_DirBase, X         ; 0=Down, 5=Side, 10=Up
  CLC : ADC $01, S
  STA.l FeatherFlip_Frame
  PLA
  PLX
  RTS
}

; Single source of truth: C=1 iff somersault flip is armed AND strictly valid this frame.
; Callable from ANY M/X mode (e.g. M16/X16 LinkOAM_CheckForDrawShield, M8/X8 OAM, M8/X16 NMI).
; Preserves A, X, Y (including 16-bit X/Y high bytes!), DBR, and all P flags except Carry.
FeatherFlip_IsActive:
{
  PHP : REP #$20 : PHA : SEP #$20
  LDA.l FeatherFlip_Marker   : CMP.b #(!FEATHER_FLIP_MAGIC&$FF) : BNE .inactive
  LDA.l FeatherFlip_Marker+1 : CMP.b #(!FEATHER_FLIP_MAGIC>>8)  : BNE .inactive
  LDA.l FeatherFlip_Active : BEQ .inactive
  LDA.l FeatherFlip_Timer  : BEQ .inactive
  JSR FeatherFlip_ContextEligible : BCC .inactive
  REP #$20 : PLA : PLP : SEC : RTL
  .inactive
  REP #$20 : PLA : PLP : CLC : RTL
}

; Per-frame tick called from LinkMain_FrameHook (M=8, X=8, DBR any).
; Preserves A, X, Y, P, DBR.
FeatherFlip_FrameTick:
{
  PHP : REP #$20 : PHA
  ; Allow Roc's Feather / Cape takeoff directly out of a Pegasus Boots sprint ($5D == $11).
  SEP #$20
  LDA.b $5D : CMP.b #$11 : BNE .not_dash_jump
    JSR Feather_TryBootsDashJump
.not_dash_jump
  ; Fast idle exit before saving X/Y when initialized & inactive; tail-call RocsCape cleanly.
  REP #$20
  LDA.l FeatherFlip_Marker : CMP.w #!FEATHER_FLIP_MAGIC : BNE .full
  SEP #$20
  LDA.l FeatherFlip_Timer : ORA.l FeatherFlip_Active : BNE .full
  REP #$20 : PLA : PLP
if defined("ROCS_CAPE_DEFINED")
  JML RocsCape_FrameTick|$800000
else
  RTL
endif
.full
  REP #$30 : PHX : PHY : SEP #$30
  ; Cold-init marker safely if uninitialized
  LDA.l FeatherFlip_Marker   : CMP.b #(!FEATHER_FLIP_MAGIC&$FF) : BNE .clear_and_exit
  LDA.l FeatherFlip_Marker+1 : CMP.b #(!FEATHER_FLIP_MAGIC>>8)  : BNE .clear_and_exit

  LDA.l FeatherFlip_Timer : BEQ .idle
  ; Hold frozen during $0E menu overlay
  LDA.b $10 : CMP.b #$0E : BEQ .done
  JSR FeatherFlip_ContextEligible : BCC .clear_and_exit

  ; Advance countdown; restore normal Link cleanly once timer reaches 0
  LDA.l FeatherFlip_Timer : DEC A : STA.l FeatherFlip_Timer : BEQ .clear_and_exit
  JSR FeatherFlip_ComputeFrame
  LDA.b #$01 : STA.l FeatherFlip_Active
  BRA .done

  .idle
  LDA.l FeatherFlip_Active : BEQ .done
  .clear_and_exit
  JSR FeatherFlip_Clear

  .done
if defined("ROCS_CAPE_DEFINED")
  JSL RocsCape_FrameTick|$800000
endif
  REP #$30 : PLY : PLX : PLA : PLP
  RTL
}

; =========================================================
; LinkOAM_DrawPose Hook ($0DA94B) — Full 1:1 Scale 2-Tile Renderer
; Entry: M=8, X=8, DBR=$0D (displaces REP #$30 : LDX.b $72).
; Active flip: draws TWO 16x16 OAM tiles in Link's own Head ($0800,X = CHR $00)
; and Body ($0804,X = CHR $02) slots using exact per-frame signed offsets
; (mirrored via negated dx + H-flip $40 when facing Right $2F==$06) above
; vanilla LinkOAM_DrawShadow, then continues at LinkOAM_RunFinalAdjustments ($0DAA18).
; Inactive: replays REP #$30 : LDX.b $72 : RTL with zero overhead/drift!
; =========================================================
FeatherFlip_DrawPoseHook:
{
  JSL FeatherFlip_IsActive : BCS .draw_flip

  ; If Link just landed / hit water / switched form between FrameTick and LinkOAM_Main,
  ; disarm immediately so NMI restores vanilla Link Head+Body on this exact frame!
  LDA.l FeatherFlip_Marker   : CMP.b #(!FEATHER_FLIP_MAGIC&$FF) : BNE .chk_roll
  LDA.l FeatherFlip_Marker+1 : CMP.b #(!FEATHER_FLIP_MAGIC>>8)  : BNE .chk_roll
  LDA.l FeatherFlip_Active : BEQ .chk_roll
    JSR FeatherFlip_Clear
  .chk_roll
if defined("ROCS_CAPE_DEFINED")
  JSL RocsCape_IsActive : BCC +
    JML RocsCape_DrawPose
  +
endif
if defined("TAP_ROLL_DEFINED")
  JSL TapRoll_IsActive : BCC .chk_roll_disarm
    JML TapRoll_DrawPose
  .chk_roll_disarm
  LDA.l TapRoll_Marker   : CMP.b #(!TAP_ROLL_MAGIC&$FF) : BNE .chk_goron_pose
  LDA.l TapRoll_Marker+1 : CMP.b #(!TAP_ROLL_MAGIC>>8)  : BNE .chk_goron_pose
  LDA.l TapRoll_Active : BEQ .chk_goron_pose
    LDA.b #$00 : STA.l TapRoll_State : STA.l TapRoll_Timer : STA.l TapRoll_Active
endif
.chk_goron_pose
if defined("GORON_MASK_DEFINED")
  LDA.w !CurrentMask : CMP.b #$0B : BNE .vanilla
    JML Goron_DrawPose
endif
  .vanilla
  REP #$30
  LDX.b $72
  RTL

  .draw_flip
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

  ; AirZ ($0E/$0F little-endian) matching vanilla $0DA97C..$0DA98C
  LDA.b $25 : BMI .z_neg
    LDA.b $24 : BRA .have_z
  .z_neg
  LDA.b $24 : CMP.b #$F0 : BCC .have_z
    LDA.b #$00
  .have_z
  STA.b $0E : STZ.b $0F               ; 16-bit little-endian AirZ in $0E/$0F

  ; Base 16-bit screen origin: preserve genuine negative/onscreen 16-bit delta
  ; ([-32..255] so offscreen -20 clips cleanly), while falling back to LinkOAM
  ; low-byte delta when the camera high byte is mismatched (e.g. D8 boss arena).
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
  SEC : SBC.b $0E : STA.b $06
  SEP #$20

  ; Attribute byte ($0C) = BG priority ($65) | SP-7 ($0347) | H-flip ($40 if Right $06)
  LDA.b $65 : ORA.w $0347
  PHA
  LDA.l FeatherFlip_Dir : CMP.b #$06 : BNE .no_hflip
    PLA : ORA.b #$40 : BRA .store_attr
  .no_hflip
  PLA
  .store_attr
  STA.b $0C

  ; Validated frame index (0..14) -> X (16-bit, hi=0); keep OAM slot byte offset in Y!
  TXY                                 ; Y = Link Head OAM slot offset ($0800,Y; Body = $0804,Y)
  LDA.l FeatherFlip_Frame : CMP.b #!FEATHER_FLIP_FRAME_COUNT : BCC +
    LDA.b #$00
  +
  REP #$20 : AND.w #$00FF : TAX : SEP #$20

  ; --- Emit Tile 0 (Head slot $0800,Y, CHR $00, front layer) ---
  LDA.b #$00 : STA.b $0D              ; CHR $00
  LDA.l FeatherFlip_Tile0X, X : STA.b $08
  LDA.l FeatherFlip_Tile0Y, X : STA.b $09
  JSR FeatherFlip_EmitOamSlot

  ; --- Emit Tile 1 (Body slot $0804,Y, CHR $02, back layer) ---
  INY #4
  LDA.b #$02 : STA.b $0D              ; CHR $02
  LDA.l FeatherFlip_Tile1X, X : STA.b $08
  LDA.l FeatherFlip_Tile1Y, X : STA.b $09
  JSR FeatherFlip_EmitOamSlot

  .finish_oam
  SEP #$30
  PLA : PLA : PLA                     ; drop our 3-byte JSL return inside LinkOAM_DrawPose
  JML $0DAA18                         ; LinkOAM_RunFinalAdjustments (doors/blink/invis/RTL)
}

; Writes one 16x16 OAM slot at $0800,Y + hi-table $0A20,(Y>>2).
; In:  M=8, X=16, DBR=$0D;
;      $0A/$0B = BaseSX16, $06/$07 = BaseSY16, $08 = signed dx, $09 = signed dy,
;      $0C = OAM attr (bit 6 = Right H-flip -> negates dx around Link centerline x=+8!),
;      $0D = CHR tile ($00 or $02), Y = OAM byte offset, X = frame index.
; Out: M=8, X=16; preserves X, Y, $06/$07, $0A/$0B, $0C, $04, $72. Clobbers $0E/$0F, $74/$75.
FeatherFlip_EmitOamSlot:
{
  PHX
  ; Mirror dx across Link's horizontal centerline (x=+8) when Right H-flip ($40) is set:
  ;   original [dx, dx+16) -> mirrored [-dx, -dx+16), so dx' = -dx!
  LDA.b $08
  BIT.b $0C : BVC .dx_ready
    EOR.b #$FF : INC A
  .dx_ready
  ; Sign-extend dx -> 16-bit + BaseSX16 -> $0E/$0F
  REP #$20
  AND.w #$00FF
  BIT.w #$0080 : BEQ + : ORA.w #$FF00 : +
  CLC : ADC.b $0A : STA.b $0E

  ; Sign-extend dy ($09) -> 16-bit + BaseSY16 -> $74/$75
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
  LDA.b $0E : STA.w $0800, Y          ; X low
  LDA.b $74 : STA.w $0801, Y          ; Y low
  LDA.b $0D : STA.w $0802, Y          ; CHR ($00 or $02)
  LDA.b $0C : STA.w $0803, Y          ; Attr (priority | SP-7 | optional H-flip)
  LDA.b $0F : AND.b #$01 : ORA.b #$02 : PHA ; 16x16 size ($02) | X MSB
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
; In-Place NMI Head+Body DMA Prefix (chained from KORL_LinkDmaPrefix @ $008A0C)
; Entry: M=8, X=16, DBR=$00; DMA0..4=$1801, VMAIN=$80, $4304=$4314=$4324=$10.
; Replaces vanilla $008A0C..$008A5B (320 B Head+Body+Aux) IN PLACE:
;   - Held flip frame (cache hit): 0 B DMA (saves 320 B vs vanilla, 576 B vs tail-DMA!)
;   - Pose-change flip frame: 256 B (2 x 128 B into $4000/$4100; saves 64 B vs vanilla!)
;   - Exits via JML $008A5C with exact invariants VMADDR=$4050, X=$0040, M=8, X=16, DBR=$00.
;   - Inactive: chains to TapRoll_LinkDmaPrefix (or resets cache $FF & jumps to $008A12).
; =========================================================
FeatherFlip_LinkDmaPrefix:
{
  LDA.l FeatherFlip_Active : BNE + : BRL .chain_or_native : +
  JSL FeatherFlip_IsActive : BCS + : BRL .chain_or_native : +

  ; Active somersault flip:
  ;   Human MC Link ($BC == $10) -> tag $00..$0E, FeatherFlip_Gfx (Bank $5F)
  ;   MC Fierce Deity ($BC == $7D) -> tag $20..$2E, FeatherFlip_FdGfx (Bank $5E)
  LDA.b $BC : CMP.b #$7D : BEQ .fd_flip_tag
    LDA.b #$00 : BRA .build_flip_tag
  .fd_flip_tag
    LDA.b #$20
  .build_flip_tag
  PHA
  LDA.l FeatherFlip_Frame : CMP.b #!FEATHER_FLIP_FRAME_COUNT : BCC +
    LDA.b #$00
  +
  ORA 1, S
  CMP.l !FlipRoll_UploadedTag : BEQ .cache_hit_pop
    STA.l !FlipRoll_UploadedTag
    AND.b #$1F
    XBA                                 ; B (high byte) = frame index (0..14)
    PLA : CMP.b #$20 : BNE .use_human_flip
      LDA.b #$00 : REP #$20 : CLC : ADC.w #FeatherFlip_FdGfx : TAY
      SEP #$20
      LDA.b #FeatherFlip_FdGfx>>16 : STA.w $4304
      BRA .do_flip_dma
    .use_human_flip
      LDA.b #$00 : REP #$20 : CLC : ADC.w #FeatherFlip_Gfx : TAY
      SEP #$20
      LDA.b #FeatherFlip_Gfx>>16 : STA.w $4304
    .do_flip_dma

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

  .chain_or_native
if defined("ROCS_CAPE_DEFINED")
  JML RocsCape_LinkDmaPrefix
elseif defined("TAP_ROLL_DEFINED")
  JML TapRoll_LinkDmaPrefix
else
  LDA.b #$FF : STA.l !FlipRoll_UploadedTag
  LDY.w #$4100 : STY.w $2116
  JML $008A12
endif
}

; Legacy tail-call target from GustJar_NmiUpload: 0-DMA no-op since Head+Body
; streaming now runs in-place at $008A0C via FeatherFlip_LinkDmaPrefix!
FeatherFlip_NmiUpload:
  RTL

; =========================================================
; Animation Tables, Per-Frame 2-Tile Offsets & Full-Scale 4BPP Art ($0F00 B)
; =========================================================

; 29-frame Minish Cap somersault timeline (elapsed 0..28 -> subframe 0..4):
;   0..2   (3f): 0 = Launch Tuck
;   3..7   (5f): 1 = Forward Pitch
;   8..12  (5f): 2 = 90 deg Dive Ball
;  13..18  (6f): 3 = 180 deg Inverted Apex
;  19..23  (5f): 4 = 270 deg Boots-Up Unroll
;  24..28  (5f): 0 = Landing Tuck
FeatherFlip_Timeline:
  db 0, 0, 0
  db 1, 1, 1, 1, 1
  db 2, 2, 2, 2, 2
  db 3, 3, 3, 3, 3, 3
  db 4, 4, 4, 4, 4
  db 0, 0, 0, 0, 0
assert pc()-FeatherFlip_Timeline == !FEATHER_FLIP_DURATION, "FeatherFlip_Timeline length mismatch"

; Base frame offset by (FeatherFlip_Dir >> 1): 0=Up(10), 1=Down(0), 2=Left(5), 3=Right(5)
FeatherFlip_DirBase:
  db 10, 0, 5, 5

; Per-frame signed 8-bit OAM offsets relative to (LinkSX, LinkSY - AirZ).
; Must match FlipFrameSpec.oam_offsets in Scripts/Generate/build_feather_flip_art.py!
;                  Down 0..4             Side 5..9             Up 10..14
FeatherFlip_Tile0X:
  db  0, -1, -1, -1,  0,    -1, -1, -2, -2,  0,    -1, -1,  0, -1, -1
FeatherFlip_Tile0Y:
  db  0,  2,  2,  1,  2,     1,  2,  2,  2,  2,     2,  1,  2,  2,  2
FeatherFlip_Tile1X:
  db  0,  1,  1,  1,  0,     1,  0,  2,  1,  0,     1,  1,  0,  1,  1
FeatherFlip_Tile1Y:
  db  6,  5,  4,  5,  5,     6,  4,  3,  4,  5,     6,  5,  5,  4,  5
assert pc()-FeatherFlip_Tile0X == !FEATHER_FLIP_FRAME_COUNT*4, "FeatherFlip OAM offset table size mismatch"

; 15 x 256 B full-scale 2-tile 4BPP frames (3,840 bytes = $0F00),
; generated by Scripts/Generate/build_feather_flip_art.py
FeatherFlip_Gfx:
  incbin "Data/graphics/link/feather_flip.4bpp"
FeatherFlip_GfxEnd:
assert FeatherFlip_GfxEnd-FeatherFlip_Gfx == $0F00, "feather_flip.4bpp must be 15 x 256 B 2-tile frames (3840B)"
assert (FeatherFlip_Gfx>>16) == ((FeatherFlip_GfxEnd-1)>>16), "FeatherFlip_Gfx crossed Bank $5F boundary"

FeatherFlip_Bank5FEnd:
assert pc() <= $600000, "FeatherFlip exceeded Bank $5F ($5FE800-$5FFFFF)"
print "Bank5F FeatherFlip End:           ", pc, " (", dec($600000-pc()), " B free, used ", dec(FeatherFlip_Bank5FEnd-FeatherFlip_Bank5FStart), " B)"

; 15 x 256 B Fierce Deity remapped MC somersault flip frames ($0F00 B = 3,840 B),
; placed cleanly in Bank $5E tail ($5ED100..$5EDFFF, strictly after TapRoll <= $5ED100
; and before Horse helpers $5EF000).
pushpc
org $5ED100 ; @manifest-org-bank=$5E
FeatherFlip_FdGfx:
  incbin "Data/graphics/link/feather_flip_fd.4bpp"
FeatherFlip_FdGfxEnd:
assert FeatherFlip_FdGfxEnd-FeatherFlip_FdGfx == $0F00, "feather_flip_fd.4bpp must be 15 x 256 B 2-tile frames (3840B)"
assert pc() == $5EE000, "FeatherFlip_FdGfx Bank $5E tail misaligned"
pullpc
%log_end("Items/jump_feather.asm", !LOG_ITEMS)

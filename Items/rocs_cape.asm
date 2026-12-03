; ==============================================================================
; Roc's Cape ($7EF34D == 2) + Light World Switch Hook 4BPP Art (Bank $65)
; ==============================================================================
; Upgrades Roc's Feather ($7EF34D == 1 -> 2) in-place with zero items cut:
;   - Tap Y/X (release before apex): preserves existing 29-frame FeatherFlip
;     Minish Cap somersault.
;   - Hold Y/X past jump apex: engages Minish Cap-style medium Roc's Cape glide
;     (34f base, extending to 52f from Pegasus Dash takeoffs or Deku Flower /
;     updraft gusts). Early button release tapers velocity and drops cleanly
;     without mid-air re-glide.
;   - Supports Human Link ($00 / Green, Blue, Red Mail), Fierce Deity ($0D/$7D),
;     and Eon Abyss GBC Link ($06/$3B) with 3 x 15-frame 2-tile 4BPP sheets
;     streamed in-place into Link's SP-7 slots ($4000/$4100 + $4020/$4120 = 256B).
; - Also owns Light World 16-bit Switch Hook claw 4BPP art (SwitchHookClawLwGfx,
;   512 B) and Roc's Cape Level 2 HUD/Pause Menu 2BPP icon (VRAM $7200..$721F).
;
; Bank $65 ($65B000..$65FFFF) is high LoROM (>= $40) and does NOT mirror low WRAM
; or PPU/DMA regs into $0000..$7FFF. Never PHK : PLB; every WRAM/SRAM/PPU/DMA/
; table access outside DP ($00..$FF) uses 24-bit .l addressing (except inside
; RocsCape_DrawPose which preserves caller DBR=$0D for ($74),Y and $0800,Y OAM).
; ==============================================================================

!ROCS_CAPE_DEFINED = 1
!SWITCH_HOOK_LW_GFX_DEFINED = 1
!ROCS_CAPE_FRAME_COUNT = 15
!ROCS_CAPE_BASE_FRAMES = 34
!ROCS_CAPE_BOOST_FRAMES = 52
if not(defined("ROCS_CAPE_MANTLE_TAG_DEFINED"))
  !ROCS_CAPE_MANTLE_TAG_DEFINED = 1
  RocsCape_MantleUploadedTag = $7ECFCA
endif

pushpc
org $65B000 ; @manifest-org-bank=$65
if !DISABLE_SPRITES == 0
  assert MmDekuCast_BankEnd <= $65B000, "Sprites/NPCs/mm_deku_cast.asm overran Roc's Cape Bank $65 slice ($65B000)"
endif
RocsCape_Bank65Start:

; Per-frame OAM offsets (15 frames: 0..4 Side Left, 5..9 Down Front, 10..14 Up Back)
; Matching Scripts/Generate/build_rocs_cape_art.py frame specs verbatim:
;   Side 0..1 (F07 24x16): Tile0=(-4,+2), Tile1=(+4,+2)
;   Side 2..4 (F08/F09 21x15): Tile0=(-3,+2), Tile1=(+2,+2)
;   Down 5..6 (F02 18x19): Tile0=(-1,+1), Tile1=( 0,+4)
;   Down 7..9 (F03/F04 18x18): Tile0=(-1,+1), Tile1=(+1,+3)
;   Up 10..12 (F12/F13 16x20): Tile0=( 0, 0), Tile1=( 0,+4)
;   Up 13..14 (F14 16x19): Tile0=( 0, 0), Tile1=( 0,+3)
RocsCape_Tile0X:
  db $FC, $FC, $FD, $FD, $FD ; 0..4 Side (-4,-4,-3,-3,-3)
  db $FF, $FF, $FF, $FF, $FF ; 5..9 Down (-1)
  db $00, $00, $00, $00, $00 ; 10..14 Up (0)
RocsCape_Tile0Y:
  db $02, $02, $02, $02, $02 ; 0..4 Side (+2)
  db $01, $01, $01, $01, $01 ; 5..9 Down (+1)
  db $00, $00, $00, $00, $00 ; 10..14 Up (0)
RocsCape_Tile1X:
  db $04, $04, $02, $02, $02 ; 0..4 Side (+4,+4,+2,+2,+2)
  db $00, $00, $01, $01, $01 ; 5..9 Down (0,0,+1,+1,+1)
  db $00, $00, $00, $00, $00 ; 10..14 Up (0)
RocsCape_Tile1Y:
  db $02, $02, $02, $02, $02 ; 0..4 Side (+2)
  db $04, $04, $03, $03, $03 ; 5..9 Down (+4,+4,+3,+3,+3)
  db $04, $04, $04, $03, $03 ; 10..14 Up (+4,+4,+4,+3,+3)

; Frame base offset indexed by (RocsCape_Dir >> 1): 0=Up(10), 2=Down(5), 4=Left(0), 6=Right(0)
RocsCape_DirBaseFrame:
  db 10, 5, 0, 0

; Smooth cruise flutter animation offsets: tick -> +1, +2, +3 repeating
RocsCape_FlutterSteps:
  db 1, 2, 3

; Axis speed tables indexed by (RocsCape_Dir >> 1): U, D, L, R
RocsCape_DpadFwdMask:   db $08, $04, $02, $01
RocsCape_DpadBackMask:  db $04, $08, $01, $02

; ------------------------------------------------------------------------------
; RocsCape_Clear (JSL/RTL) — zero all volatile glide WRAM bytes.
; Preserves A, X, Y, P, DBR.
; ------------------------------------------------------------------------------
RocsCape_Clear:
{
  PHP : SEP #$20 : PHA
  LDA.b #$00
  STA.l RocsCape_Timer
  STA.l RocsCape_Tick
  STA.l RocsCape_State
  STA.l RocsCape_Dir
  STA.l RocsCape_Frame
  STA.l RocsCape_UpdraftTmr
  STA.l RocsCape_MantleUploadedTag
  PLA : PLP
  RTL
}

; ------------------------------------------------------------------------------
; RocsCape_IsActive (JSL/RTL) — C=1 iff gliding is currently active.
; Preserves full 16-bit A, X, Y, DBR and M/X width bits (safe from M=16 callers).
; ------------------------------------------------------------------------------
RocsCape_IsActive:
{
  PHP : REP #$20 : PHA : SEP #$20
  LDA.l RocsCape_State : BIT.b #$02 : BEQ .inactive
  LDA.l RocsCape_Timer : BEQ .inactive
  REP #$20 : PLA : PLP : SEC : RTL
.inactive
  REP #$20 : PLA : PLP : CLC : RTL
}

; Long entry for Dungeons/sky_elevation.asm (Bank $58).
RocsCape_ContextEligible_Long:
  JSR RocsCape_ContextEligible_Near
  RTL

; ------------------------------------------------------------------------------
; RocsCape_ContextEligible_Near (M=8, any DBR) — C=1 if Roc's Cape Lv2 allowed.
; Clobbers A.
; ------------------------------------------------------------------------------
RocsCape_ContextEligible_Near:
{
  LDA.l $7EF34D : CMP.b #$02 : BCC .no
  LDA.l $7E02E0 : BNE .no ; never Bunny state
  if defined("KORL_MOUNT_DEFINED")
    LDA.l KORL_Mounted : BNE .no
  endif
  LDA.l $7E02B2
  BEQ .ok                 ; $00 Human
  CMP.b #$06 : BEQ .ok    ; $06 Eon Abyss GBC Link
  CMP.b #$0D : BEQ .ok    ; $0D Fierce Deity
  CMP.b #$0A : BNE .no    ; $0A Farore (if not disguised by Stone Mask)
    LDA.b $55 : BNE .no
.ok
  SEC : RTS
.no
  CLC : RTS
}

; ------------------------------------------------------------------------------
; RocsCape_OnTakeoff (JSL/RTL) — armed from LinkItem_JumpFeather before $5D=2.
; Preserves A, X, Y, P, DBR.
; ------------------------------------------------------------------------------
RocsCape_OnTakeoff:
{
  PHP : SEP #$30 : PHA
  JSL RocsCape_Clear
  JSR RocsCape_ContextEligible_Near : BCC .done

  LDA.b #$01 ; bit 0 = armed for this jump
  ; Check Pegasus Dash takeoff ($0372 != 0 or LinkState $5D == $11) -> boost bit 3 ($08)
  PHA
  LDA.l $7E0372 : BNE .is_dash
  LDA.b $5D : CMP.b #$11 : BNE .not_dash
.is_dash
  PLA : ORA.b #$08 : BRA .chk_btn
.not_dash
  PLA
.chk_btn
  ; Check whether Feather launched from X ($F2 & $40 held / ItemBindingButton != 0) or Y ($F0 & $40)
  PHA
  LDA.l ItemBindingAction : CMP.b #$11 : BNE .chk_raw_x
  LDA.l ItemBindingButton : BNE .is_x
.chk_raw_x
  LDA.b $F2 : AND.b #$40 : BEQ .is_y
  LDA.b $F0 : AND.b #$40 : BNE .is_y
.is_x
  PLA : ORA.b #$10 : BRA .store
.is_y
  PLA
.store
  STA.l RocsCape_State
  LDA.b $2F : STA.l RocsCape_Dir

.done
  PLA : PLP
  RTL
}

; ------------------------------------------------------------------------------
; RocsCape_CheckHeldButton_Near (M=8) — Z=0 if active takeoff button still held.
; Checks X ($F2&$40) or Y ($F0&$40), also accepting either if dual-bound $11.
; ------------------------------------------------------------------------------
RocsCape_CheckHeldButton_Near:
{
  LDA.l RocsCape_State : BIT.b #$10 : BNE .chk_x
  LDA.l ItemBindingAction : CMP.b #$11 : BNE .y_only
    LDA.b $F0 : ORA.b $F2 : AND.b #$40
    RTS
.y_only
  LDA.b $F0 : AND.b #$40
  RTS
.chk_x
  LDA.b $F2 : AND.b #$40
  RTS
}

; ------------------------------------------------------------------------------
; RocsCape_ApplyUpdraftBoost (JSL/RTL) — extend active glide to 52f & lift Link Z.
; Preserves A, X, Y, P, DBR.
; ------------------------------------------------------------------------------
RocsCape_ApplyUpdraftBoost:
{
  PHP : SEP #$20 : PHA
  LDA.l RocsCape_State : BIT.b #$02 : BEQ .done
  LDA.l RocsCape_Timer : BEQ .done
  LDA.l RocsCape_UpdraftTmr : BNE .done
    LDA.b #!ROCS_CAPE_BOOST_FRAMES : STA.l RocsCape_Timer
    LDA.b #$18 : STA.l RocsCape_UpdraftTmr
    LDA.l RocsCape_State : ORA.b #$08 : STA.l RocsCape_State
    LDA.b #$04 : STA.b $29
    LDA.b #$21 : STA.l $7E012E ; SFX2.$21 updraft catch
.done
  PLA : PLP
  RTL
}

; ------------------------------------------------------------------------------
; RocsCape_TryDekuFlowerUpdraft (JSL/RTL) — called from deku_leaf.asm for non-Deku.
; Preserves A, X, Y, P, DBR.
; ------------------------------------------------------------------------------
RocsCape_TryDekuFlowerUpdraft:
{
  PHP : SEP #$20 : PHA
  LDA.l $7EF34D : CMP.b #$02 : BCC .done
  LDA.l RocsCape_State : BIT.b #$02 : BEQ .done
    JSL RocsCape_ApplyUpdraftBoost
.done
  PLA : PLP
  RTL
}

; ------------------------------------------------------------------------------
; RocsCape_FrameTick (JSL/RTL) — chained from FeatherFlip_FrameTick (M8/X8).
; Preserves A, X, Y, P, DBR.
; ------------------------------------------------------------------------------
RocsCape_FrameTick:
{
  PHP : REP #$20 : PHA
  ; Fast idle exit before X/Y saves when all 7 volatile Roc's Cape bytes are already 0.
  LDA.l RocsCape_Timer : ORA.l RocsCape_State : ORA.l RocsCape_Frame : BNE .active_entry
  SEP #$20
  LDA.l RocsCape_MantleUploadedTag : BNE .active_entry8
  if defined("SKY_ELEV_DEFINED")
    JSL SkyElev_FrameTick
  endif
  REP #$20 : PLA : PLP
  RTL
.active_entry
  SEP #$20
.active_entry8
  SEP #$10 : PHX : PHY
  ; Frozen during $0E menu overlay
  LDA.b $10 : CMP.b #$0E : BNE + : BRL .done : +

  ; Gameplay modules only ($07, $09, $0B) and clean airborne state ($5D=2, $4D=2)
  CMP.b #$07 : BEQ .mod_ok
  CMP.b #$09 : BEQ .mod_ok
  CMP.b #$0B : BNE .clear_and_done
.mod_ok
  LDA.b $11 : ORA.b $6C : BNE .clear_and_done
  LDA.l $7E0FFC : ORA.l $7E02E4 : BNE .clear_and_done
  LDA.b $5D : CMP.b #$02 : BNE .clear_and_done
  LDA.b $4D : CMP.b #$02 : BNE .clear_and_done
  JSR RocsCape_ContextEligible_Near : BCS .eligible
.clear_and_done
  JSL RocsCape_Clear|$800000
  BRL .done

.eligible
  LDA.l RocsCape_State : BNE + : BRL .done : +
  BIT.b #$04 : BEQ + : BRL .done : +    ; used/released this jump: no re-glide

  BIT.b #$02 : BNE .tick_glide

  ; --- Armed phase: wait for apex ($24 >= 6 && signed $29 <= 2) while held ---
  JSR RocsCape_CheckHeldButton_Near : BNE .still_held
    ; Released before apex -> keep pure 29f FeatherFlip somersault!
    LDA.b #$04 : STA.l RocsCape_State
    BRL .done
.still_held
  LDA.b $24 : BMI .wait_apex
  CMP.b #$06 : BCC .wait_apex
  LDA.b $29 : BMI .engage_glide
  CMP.b #$03 : BCC .engage_glide
.wait_apex
  BRL .done

.engage_glide
  ; Cancel FeatherFlip so Roc's Cape owns Link OAM/NMI seamlessly
  if defined("FEATHER_FLIP_WRAM_DEFINED")
    LDA.b #$00
    STA.l FeatherFlip_Active
    STA.l FeatherFlip_Timer
  endif
  LDA.l RocsCape_State
  AND.b #$18
  ORA.b #$02
  STA.l RocsCape_State
  BIT.b #$08 : BEQ .normal_dur
    LDA.b #!ROCS_CAPE_BOOST_FRAMES : BRA .set_dur
.normal_dur
  LDA.b #!ROCS_CAPE_BASE_FRAMES
.set_dur
  STA.l RocsCape_Timer
  LDA.b #$00 : STA.l RocsCape_Tick
  STA.l RocsCape_UpdraftTmr
  LDA.b #$03 : STA.l $7E02C6
  LDA.b #$07 : STA.l $7E012E ; crisp cape unfurl whoosh
  BRA .apply_glide

.tick_glide
  if defined("SKY_ELEV_WRAM_DEFINED")
    LDA.l Elev_UpdraftZ : BNE .skip_btn_chk
  endif
  JSR RocsCape_CheckHeldButton_Near : BEQ .cancel_glide
.skip_btn_chk
  LDA.b $24 : BMI .cancel_glide
  CMP.b #$02 : BCC .cancel_glide
  LDA.l RocsCape_Timer : BEQ .cancel_glide
  DEC A : STA.l RocsCape_Timer : BEQ .cancel_glide
  BRA .apply_glide

.cancel_glide
  LDA.b #$04 : STA.l RocsCape_State
  LDA.b #$00 : STA.l RocsCape_Timer : STA.l RocsCape_Tick : STA.l RocsCape_UpdraftTmr
  LDA.b #$02 : STA.b $46
  LDA.b $29 : BMI .chk_taper
    LDA.b #$FC : STA.b $29
    BRL .done
.chk_taper
  CMP.b #$FD : BCC .taper_done
    LDA.b #$FC : STA.b $29
.taper_done
  BRL .done

.apply_glide
  LDA.l RocsCape_UpdraftTmr : BEQ + : DEC A : STA.l RocsCape_UpdraftTmr : +
  LDA.l RocsCape_Tick : INC A : BNE + : DEC A : + : STA.l RocsCape_Tick

  ; Keep vanilla LinkState_Recoil live & prevent early landing / corner bounce
  LDA.b #$08 : STA.b $46
  LDA.b #$03 : STA.l $7E02C6
  STZ.b $6B

  ; Z-velocity curve ($29; Link_HandleChangeInZVelocity subtracts 2/f when $46>0)
  if defined("SKY_ELEV_WRAM_DEFINED")
    LDA.l Elev_UpdraftZ : BEQ .chk_updraft_tmr
      LDA.b $24 : CMP.b #$26 : BCS .hold_ceiling
        LDA.b #$18 : STA.b $29 : BRA .z_done
    .hold_ceiling
      LDA.b #$00 : STA.b $29 : BRA .z_done
  .chk_updraft_tmr
  endif
  LDA.l RocsCape_UpdraftTmr : CMP.b #$14 : BCC .no_updraft_lift
    LDA.b #$02 : STA.b $29 : BRA .z_done
.no_updraft_lift
  LDA.l RocsCape_Tick
  CMP.b #$01 : BNE .not_t1
    LDA.b #$02 : STA.b $29 : BRA .z_done
.not_t1
  CMP.b #$04 : BCS .not_settle
    LDA.b #$00 : STA.b $29 : BRA .z_done
.not_settle
  LDA.l RocsCape_Timer : CMP.b #$05 : BCS .cruise_z
    LDA.b #$FB : STA.b $29 : BRA .z_done
.cruise_z
  LDA.l RocsCape_Tick : AND.b #$04 : BEQ .z_hi
    LDA.b #$FE : STA.b $29 : BRA .z_done
.z_hi
  LDA.b #$FF : STA.b $29
.z_done

  ; Compute horizontal velocities ($27=Y, $28=X) from RocsCape_Dir & D-pad $F0
  LDA.l RocsCape_State : BIT.b #$08 : BNE .spd_boost
    LDA.b #$16 : BRA .have_base_spd     ; 1.375 px/f normal cape glide
.spd_boost
    LDA.b #$1C                          ; 1.750 px/f dash / updraft cape glide
.have_base_spd
  PHA                                   ; 1,S = unsigned base speed
  LDA.l RocsCape_Dir : LSR A : AND.b #$03 : TAX
  LDA.b $F0 : AND.l RocsCape_DpadFwdMask, X : BEQ .no_fwd
    LDA 1, S : CLC : ADC.b #$04 : STA 1, S
    BRA .chk_neg
.no_fwd
  LDA.b $F0 : AND.l RocsCape_DpadBackMask, X : BEQ .chk_neg
    LDA 1, S : SEC : SBC.b #$0C : STA 1, S
.chk_neg
  PLA
  ; Vertical ($27) vs Horizontal ($28) axis depending on Dir (0=U, 1=D, 2=L, 3=R)
  CPX.b #$02 : BCS .dir_lr
  ; --- Facing Up (0) or Down (1): longitudinal is Y ($27), perp is X ($28) ---
  CPX.b #$00 : BNE .down_y
    EOR.b #$FF : INC A
.down_y
  STA.b $27
  STZ.b $28
  LDA.b $F0 : AND.b #$02 : BEQ + : LDA.b #$F4 : STA.b $28 : +
  LDA.b $F0 : AND.b #$01 : BEQ + : LDA.b #$0C : STA.b $28 : +
  BRA .compute_frame

.dir_lr
  ; --- Facing Left (2) or Right (3): longitudinal is X ($28), perp is Y ($27) ---
  CPX.b #$02 : BNE .right_x
    EOR.b #$FF : INC A
.right_x
  STA.b $28
  STZ.b $27
  LDA.b $F0 : AND.b #$08 : BEQ + : LDA.b #$F4 : STA.b $27 : +
  LDA.b $F0 : AND.b #$04 : BEQ + : LDA.b #$0C : STA.b $27 : +

.compute_frame
  ; Compute RocsCape_Frame (0..14)
  LDA.l RocsCape_Dir : LSR A : AND.b #$03 : TAX
  LDA.l RocsCape_DirBaseFrame, X
  PHA                                   ; 1,S = dir base frame (0, 5, 10)
  LDA.l RocsCape_Tick : CMP.b #$03 : BCS .chk_end_pose
    LDA.b #$00 : BRA .store_frame       ; Unfurl catch frame
.chk_end_pose
  LDA.l RocsCape_Timer : CMP.b #$05 : BCS .flutter_pose
    LDA.b #$04 : BRA .store_frame       ; Taper landing frame
.flutter_pose
  LDA.l RocsCape_Tick : LSR #2
  .mod3
  CMP.b #$03 : BCC +
    SEC : SBC.b #$03 : BRA .mod3
  +
  TAX
  LDA.l RocsCape_FlutterSteps, X
.store_frame
  CLC : ADC 1, S
  STA.l RocsCape_Frame
  PLA

.done
  if defined("SKY_ELEV_DEFINED")
    JSL SkyElev_FrameTick
  endif
  PLY : PLX
  REP #$20 : PLA
  PLP
  RTL
}

; ------------------------------------------------------------------------------
; RocsCape_DrawPose (JML target from FeatherFlip_DrawPoseHook)
; Entry: M=8, X=8, DBR=$0D (never alter DBR!). Emits 2 unified 16x16 OAM slots
; ($0800,Y CHR $00 + $0804,Y CHR $02) and jumps cleanly to $0DAA18.
; ------------------------------------------------------------------------------
; ------------------------------------------------------------------------------
; RocsCape_ClassifySheet_Near
; Returns verified 2-tile glide sheet tag base in A (M=8, preserves X/Y/DBR; Z=1 if none):
;   $40 = Human MC Link ($02B2 == $00 && $BC == $10)
;   $50 = Fierce Deity ($02B2 == $0D || $BC == $7D)
;   $60 = Eon Abyss GBC Link ($02B2 == $06 || $BC == $3B)
;   $00 = Native .zspr fallback (Playable Farore $0A, custom Wardrobe $75..$7A/$FE..$FF, etc.)
; ------------------------------------------------------------------------------
RocsCape_ClassifySheet_Near:
{
  LDA.l $7E02B2 : CMP.b #$0D : BEQ .fd
  CMP.b #$06 : BEQ .gbc
  LDA.b $BC : CMP.b #$7D : BEQ .fd
  CMP.b #$3B : BEQ .gbc
  CMP.b #$10 : BNE .none
  LDA.l $7E02B2 : BNE .none
    LDA.b #$40 : RTS
.fd
  LDA.b #$50 : RTS
.gbc
  LDA.b #$60 : RTS
.none
  LDA.b #$00 : RTS
}

; ------------------------------------------------------------------------------
; RocsCape_DrawPose (M=8 on entry from FeatherFlip_DrawPoseHook / $0DA94B)
; Draws 16x16 Link Head + 16x16 Link Body (CHR $00 + CHR $02) + 16x16 Cape Mantle
; (CHR $07 for MC & FD) on verified sheet forms only; falls back to native .zspr OAM
; for Playable Farore ($0A) and custom Wardrobe outfits ($BC != $10/$7D/$3B).
; ------------------------------------------------------------------------------
RocsCape_DrawPose:
{
  ; Wait until NMI has uploaded matching form sheet tag ($40/$50/$60) before 2-tile swap;
  ; unverified forms (Farore $0A, custom Wardrobe $BC) fall back immediately to native LinkOAM.
  JSR RocsCape_ClassifySheet_Near : BEQ .native_pose
  PHA
  LDA.l !FlipRoll_UploadedTag : AND.b #$F0
  CMP 1, S : BEQ .vram_ready_pop
    PLA
.native_pose
    REP #$30
    LDX.b $72
    RTL
.vram_ready_pop
  PLA
.vram_ready
  REP #$30
  LDX.b $72
  LDA.l $0DA114, X                      ; LinkOAM_ElfBufferOffsetPointers
  STA.b $74
  LDA.b $04 : AND.w #$00FF : TAY
  LDA.b ($74), Y                        ; DBR=$0D -> reads SetA/SetB OAM offset
  AND.w #$00FF
  CLC : ADC.w $0352
  TAX

  SEP #$20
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
  LDA.b $25 : BMI .z_neg
    LDA.b $24 : BRA .have_z
.z_neg
  LDA.b $24 : CMP.b #$F0 : BCC .have_z
    LDA.b #$00
.have_z
  STA.b $0E : STZ.b $0F

  ; Screen origin from the low byte of $22-$E2 / $20-$E8, as vanilla LinkOAM_Main
  ; (see FeatherFlip_DrawPoseHook): right in rooms whose camera high byte is off.
  REP #$20
  LDA.b $22 : SEC : SBC.b $E2 : AND.w #$00FF
  CMP.w #$00F8 : BCC + : ORA.w #$FF00 : +
  STA.b $0A
  LDA.b $20 : SEC : SBC.b $E8 : AND.w #$00FF
  CMP.w #$00F0 : BCC + : ORA.w #$FF00 : +
  SEC : SBC.b $0E : STA.b $06
  SEP #$20

  LDA.b $65 : ORA.w $0347
  PHA
  LDA.l RocsCape_Dir : CMP.b #$06 : BNE .no_hflip
    PLA : ORA.b #$40 : BRA .store_attr
.no_hflip
  PLA
.store_attr
  STA.b $0C

  TXY
  LDA.l RocsCape_Frame : CMP.b #!ROCS_CAPE_FRAME_COUNT : BCC +
    LDA.b #$00
  +
  REP #$20 : AND.w #$00FF : TAX : SEP #$20

  ; Tile 0 (Head slot CHR $00)
  LDA.b #$00 : STA.b $0D
  LDA.l RocsCape_Tile0X, X : STA.b $08
  LDA.l RocsCape_Tile0Y, X : STA.b $09
  JSR RocsCape_EmitOamSlot_Near

  ; Tile 1 (Body slot CHR $02)
  INY #4
  LDA.b #$02 : STA.b $0D
  LDA.l RocsCape_Tile1X, X : STA.b $08
  LDA.l RocsCape_Tile1Y, X : STA.b $09
  JSR RocsCape_EmitOamSlot_Near

  ; Region B billowing Minish Cap White/Blue & Gold mantle (MC Link & Fierce Deity; skip GBC form)
  JSR RocsCape_DrawMantleOam_Near

.finish_oam
  SEP #$30
  PLA : PLA : PLA
  JML $0DAA18
}

; Wave index 0..2 from (RocsCape_Tick >> 2) % 3 (M=8, any X/DBR; preserves X/Y/DBR)
RocsCape_ComputeMantleWave_Near:
{
  LDA.l RocsCape_Tick : LSR #2
.mod3
  CMP.b #$03 : BCC .ok
    SEC : SBC.b #$03 : BRA .mod3
.ok
  RTS
}

RocsCape_MantleBobTbl:
  db $00, $FF, $01

; Draws 16x16 SP-2 high-half White/Blue & Gold Roc's Cape mantle (CHR $07):
;   - Down ($02): Region B ($0DBA84) behind Link, falling back to free $F0 behind-Link
;     slots ($09C0..$09FF) when Region B is full (e.g. D8 boss $96) — never wraps or clobbers carrier.
;   - Up ($00) & Side ($04/$06): bounded Region C ($0DBA88) in front of Link (isolated from Boss Region A).
; Skipped on GBC ($06/$3B).
; Entry: M=8, X=16, DBR=$0D; $0A/$0B = BaseSX16, $06/$07 = BaseSY16.
; Preserves X, Y, M/X, DBR, DP $00..$0E.
RocsCape_DrawMantleOam_Near:
{
  LDA.b $55 : BNE .ret_fast
  JSR RocsCape_ClassifySheet_Near
  CMP.b #$40 : BEQ .do_draw
  CMP.b #$50 : BEQ .do_draw
.ret_fast
  RTS

.do_draw
  PHP : REP #$30 : PHX : PHY
  LDA.b $00 : PHA : LDA.b $02 : PHA : LDA.b $04 : PHA : LDA.b $06 : PHA
  LDA.b $08 : PHA : LDA.b $0A : PHA : LDA.b $0C : PHA : LDA.b $0E : PHA
  ; $0A/$0B -> $00/$01 (BaseSX16), $06/$07 -> $02/$03 (BaseSY16)
  LDA.b $0A : STA.b $00
  LDA.b $06 : STA.b $02
  SEP #$30

  LDA.b $0C : AND.b #$30 : ORA.b #$04 : STA.b $04 ; Match Link BG prio | SP-2 (LW/DW/Mail invariant high-half)
  JSR RocsCape_ComputeMantleWave_Near : TAX
  LDA.l RocsCape_MantleBobTbl, X : STA.b $06
  LDA.l RocsCape_Dir : AND.b #$06 : STA.b $08

  CMP.b #$04 : BCS .side
  BRL .up_down

.side
  LDA.b #$04 : JSR RocsCape_AllocFrontOam_Near : BCS + : BRL .exit : +
  LDY.b #$00 : LDX.b #$00
  LDA.b $08 : CMP.b #$04 : BNE .side_right
    ; Facing Left: cape wraps snugly over crimson heel, feather rises behind cap (+11, +2, normal)
    LDA.b #$0B : STA.b $0A
    LDA.b #$02 : STA.b $0B
    LDA.b #$07 : STA.b $0C
    LDA.b $04  : STA.b $0D
    LDA.b #$02 : STA.b $0E
    JSR .emit_slot
    BRL .exit
.side_right
    ; Facing Right: cape wraps snugly over crimson heel, feather rises behind cap (-11, +2, H-flipped)
    LDA.b #-11 : STA.b $0A
    LDA.b #$02 : STA.b $0B
    LDA.b #$07 : STA.b $0C
    LDA.b $04  : ORA.b #$40 : STA.b $0D
    LDA.b #$02 : STA.b $0E
    JSR .emit_slot
    BRL .exit

.up_down
  LDA.b $08 : BNE .down
    ; Facing Up ($00): bounded Region C ($0DBA88) strictly in front of Link's back/torso at fixed +7
    LDA.b #$08 : JSR RocsCape_AllocFrontOam_Near : BCS + : BRL .exit : +
    LDA.b #$07 : STA.b $09
    BRA .emit_wings
.down
    ; Facing Down ($02): guarded Region B ($0DBA84) behind Link at +5 + bob (D8 carrier-safe)
    LDA.b #$08 : JSR RocsCape_AllocBehindOam_Near : BCS + : BRL .exit : +
    LDA.b #$05 : CLC : ADC.b $06 : STA.b $09
.emit_wings
  LDY.b #$00 : LDX.b #$00

  ; Left wing (-8, base_y, normal)
  LDA.b #-8  : STA.b $0A
  LDA.b $09  : STA.b $0B
  LDA.b #$07 : STA.b $0C
  LDA.b $04  : STA.b $0D
  LDA.b #$02 : STA.b $0E
  JSR .emit_slot

  ; Right wing (+8, base_y, H-flipped)
  LDA.b #$08 : STA.b $0A
  LDA.b $09  : STA.b $0B
  LDA.b $04  : ORA.b #$40 : STA.b $0D
  JSR .emit_slot

.exit
  REP #$30
  PLA : STA.b $0E : PLA : STA.b $0C : PLA : STA.b $0A : PLA : STA.b $08
  PLA : STA.b $06 : PLA : STA.b $04 : PLA : STA.b $02 : PLA : STA.b $00
  PLY : PLX : PLP
  RTS

.emit_slot
  LDA.b $0B
  REP #$20
  AND.w #$00FF
  BIT.w #$0080 : BEQ + : ORA.w #$FF00 : +
  CLC : ADC.b $02
  PHA
  CLC : ADC.w #$000F : CMP.w #$00EF : BCS .off_pop1
  SEP #$20
  LDA.b $0A
  REP #$20
  AND.w #$00FF
  BIT.w #$0080 : BEQ + : ORA.w #$FF00 : +
  CLC : ADC.b $00
  PHA
  CLC : ADC.w #$000F : CMP.w #$010F : BCS .off_pop2
  SEP #$20
  PLA : STA.b ($90), Y : INY
  PLA : AND.b #$01 : ORA.b $0E : STA.b $0F
  PLA : STA.b ($90), Y : INY
  PLA
  LDA.b $0C : STA.b ($90), Y : INY
  LDA.b $0D : STA.b ($90), Y : INY
  PHY : TXA : TAY
  LDA.b $0F : STA.b ($92), Y
  PLY : INX
  RTS

.off_pop2
  PLA
.off_pop1
  PLA
  SEP #$20
  LDA.b #$00 : STA.b ($90), Y : INY
  LDA.b #$F0 : STA.b ($90), Y : INY
  LDA.b #$00 : STA.b ($90), Y : INY
  LDA.b #$00 : STA.b ($90), Y : INY
  PHY : TXA : TAY
  LDA.b #$01 : STA.b ($92), Y
  PLY : INX
  RTS
}

; Bounded Region C ($0DBA88) / Region B ($0DBA84) allocators for Roc's Cape mantle.
; Never overflow Region C into Boss Region A, never wrap Region B onto D8 carriers
; or past $09FF/$0A9F into $0AA0/$0AA1. Entry/Exit: M=8, X=8, DBR=$0D; preserves $00..$0B.
RocsCape_AllocFrontOam_Near:
{
  STA.b $0C : STZ.b $0D
  REP #$20
  LDA.w $0FE4 : CLC : ADC.b $0C : CMP.w #$0031
  SEP #$20
  BCS .scan_c
    LDA.b $0C : JSL $0DBA88
    SEC : RTS
.scan_c
  REP #$30
  LDA.w #$0030 : SEC : SBC.b $0C : STA.b $0E
  LDX.w #$0000
  BRA RocsCape_ScanFreeOam_Near
}

RocsCape_AllocBehindOam_Near:
{
  STA.b $0C : STZ.b $0D
  REP #$20
  LDA.w $0FE2 : CLC : ADC.b $0C : CMP.w #$0201
  SEP #$20
  BCS .scan_b
    LDA.b $0C : JSL $0DBA84
    SEC : RTS
.scan_b
  REP #$30
  LDA.w #$0200 : SEC : SBC.b $0C : STA.b $0E
  LDX.w #$01D0                  ; vanilla Region B = $01D0-$01FF ($01C0-$01CF is Region F)
  ; fall through into RocsCape_ScanFreeOam_Near
}

RocsCape_ScanFreeOam_Near:
{
.outer
  TXA : CMP.b $0E : BEQ .try_here : BCS .fail
.try_here
  LDY.w #$0000
  PHX
.inner
  SEP #$20
  LDA.w $0801, X : CMP.b #$F0 : BNE .not_free
  REP #$20
  INX #4 : INY #4
  CPY.b $0C : BCC .inner
  PLX
  TXA : CLC : ADC.w #$0800 : STA.b $90
  TXA : LSR #2 : CLC : ADC.w #$0A20 : STA.b $92
  ; I1: advance the region offset past the claimed run (C: X<$30 -> $0FE4, else B -> $0FE2)
  TXA : CLC : ADC.b $0C
  CPX.w #$0030 : BCS .scan_adv_b
    CMP.w $0FE4 : BCC .scan_adv_done : STA.w $0FE4 : BRA .scan_adv_done
.scan_adv_b
  CMP.w $0FE2 : BCC .scan_adv_done : STA.w $0FE2
.scan_adv_done
  SEP #$30
  SEC : RTS
.not_free
  REP #$20
  PLX
  INX #4
  BRA .outer
.fail
  SEP #$30
  CLC : RTS
}

RocsCape_EmitOamSlot_Near:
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

; ------------------------------------------------------------------------------
; RocsCape_LinkDmaPrefix (JML target chained from FeatherFlip_LinkDmaPrefix)
; Entry: M=8, X=16, DBR=$00; DMA0=$1801, VMAIN=$80.
; Streams 256 B (2 x 128 B into $4000/$4100) using !FlipRoll_UploadedTag:
;   $40..$4E = MC Link, $50..$5E = Fierce Deity, $60..$6E = Eon Abyss GBC Link.
; Inactive: chains to TapRoll_LinkDmaPrefix (which handles >= $40 restore!).
; ------------------------------------------------------------------------------
RocsCape_LinkDmaPrefix:
{
  LDA.l RocsCape_State
  JSL RocsCape_IsActive : BCS .active
  ; Unconditional: Oracle_main.asm includes this file before Items/all_items.asm,
  ; so !TAP_ROLL_DEFINED does not exist yet here and a defined() guard is always
  ; false. That guard dropped Tap-Roll (and Mermaid) Link DMA from the chain.
  JML TapRoll_LinkDmaPrefix
.native_fallback
  LDA.b #$FF : STA.l !FlipRoll_UploadedTag
  LDY.w #$4100 : STY.w $2116
  JML $008A12

.active
  ; Verified sheet dispatch: MC ($00 && $BC=$10) -> $40; FD ($0D/$7D) -> $50; GBC ($06/$3B) -> $60.
  ; Playable Farore ($0A) and custom Wardrobe ($BC in $75..$7A/$FE..$FF) preserve native .zspr DMA.
  JSR RocsCape_ClassifySheet_Near : BEQ .native_fallback
.have_tag_base
  PHA                                   ; 1,S = tag base ($40 / $50 / $60)
  LDA.l RocsCape_Frame : CMP.b #!ROCS_CAPE_FRAME_COUNT : BCC +
    LDA.b #$00
  +
  ORA 1, S
  CMP.l !FlipRoll_UploadedTag : BNE + : JMP .cache_hit_pop : +
    STA.l !FlipRoll_UploadedTag
    AND.b #$0F
    XBA                                 ; B = frame index (A lo=0 => frame*256 in 16-bit)
    PLA : CMP.b #$50 : BEQ .src_fd
    CMP.b #$60 : BEQ .src_gbc
      LDA.b #$00 : REP #$20 : CLC : ADC.w #RocsCape_McGfx : TAY
      SEP #$20
      LDA.b #RocsCape_McGfx>>16 : STA.w $4304
      BRA .do_dma
.src_fd
      LDA.b #$00 : REP #$20 : CLC : ADC.w #RocsCape_FdGfx : TAY
      SEP #$20
      LDA.b #RocsCape_FdGfx>>16 : STA.w $4304
      BRA .do_dma
.src_gbc
      LDA.b #$00 : REP #$20 : CLC : ADC.w #RocsCape_GbcGfx : TAY
      SEP #$20
      LDA.b #RocsCape_GbcGfx>>16 : STA.w $4304
.do_dma
    LDX.w #$4000 : STX.w $2116
    STY.w $4302
    LDX.w #$0080 : STX.w $4305
    LDA.b #$01 : STA.w $420B

    LDX.w #$4100 : STX.w $2116
    REP #$20
    TYA : CLC : ADC.w #$0080 : STA.w $4302
    SEP #$20
    LDX.w #$0080 : STX.w $4305
    LDA.b #$01 : STA.w $420B
if defined("NMI_ARBITER_DEFINED")
    REP #$20
    LDA.w #$0100 : JSL NmiArbiter_ForceSpend|$800000
    SEP #$20
endif
if defined("NMI_CUSTOM_DMA_WRAM_DEFINED")
    LDA.b #$01 : STA.l Nmi_CustomDmaUsed
endif
    BRA .cache_hit

.cache_hit_pop
  PLA
.cache_hit
if defined("NMI_ARBITER_DEFINED")
  JSL NmiArbiter_CreditLinkSavings|$800000
endif
  LDY.w #$4050 : STY.w $2116
  LDX.w #$0040
  JML $008A5C
}

; ------------------------------------------------------------------------------
; RocsCape_MantleNmiUpload (JSL/RTL chained from GustJar_NmiUpload)
; Streams 128 B billowing crimson mantle (64B->$4070 + 64B->$4170 = CHR $07)
; for MC Link & Fierce Deity glides; skips GBC ($06/$3B) & inactive glides.
; Runs after vanilla $008A5C/$008AA2 (which overwrite $4070/$4170 every frame
; with Shield/aux tiles), so active glides must re-upload every frame (mirroring
; GaroGlide_NmiUpload); records $80|wave_frame in RocsCape_MantleUploadedTag.
; Entry: M=8, X=16, DBR=$00; DMA0=$1801, VMAIN=$80.
; Exit:  preserves A, X, Y, P, DBR; restores $4304=#$7E & $4302=$0ADC cleanly.
; ------------------------------------------------------------------------------
RocsCape_MantleNmiUpload:
{
  PHP : SEP #$20 : PHA
  JSL RocsCape_IsActive : BCC .exit_invalidate
  JSR RocsCape_ClassifySheet_Near
  CMP.b #$40 : BEQ .sheet_ok
  CMP.b #$50 : BNE .exit_invalidate
.sheet_ok
  LDA.b $11 : BNE .exit_invalidate
  LDA.b $10
  CMP.b #$07 : BEQ .upload
  CMP.b #$09 : BEQ .upload
  CMP.b #$0B : BEQ .upload
.exit_invalidate
  LDA.l RocsCape_MantleUploadedTag : BEQ .exit_fast
    LDA.b #$00 : STA.l RocsCape_MantleUploadedTag
.exit_fast
  PLA : PLP
  RTL

.upload
  JSR RocsCape_ComputeMantleWave_Near
  PHA
  LDA.l RocsCape_Dir : AND.b #$06
  BEQ .up_frame
  CMP.b #$02 : BEQ .down_frame
    PLA : BRA .have_frame
.down_frame
  PLA : CLC : ADC.b #$03 : BRA .have_frame
.up_frame
  PLA : CLC : ADC.b #$06
.have_frame
  PHA
  ORA.b #$80
  STA.l RocsCape_MantleUploadedTag
  PLA
  SEP #$20 : REP #$10
  PHX : PHY
  REP #$20
  AND.w #$00FF : ASL #7
  CLC : ADC.w #RocsCape_MantleGfx : TAY
  SEP #$20

  LDA.b #RocsCape_MantleGfx>>16 : STA.l $004304

  ; Top row (64 B: TL + TR) -> VRAM $4070 (OAM tile $07 top)
  REP #$20
  LDA.w #$4070 : STA.l $002116
  TYA : STA.l $004302
  LDA.w #$0040 : STA.l $004305
  SEP #$20
  LDA.b #$01 : STA.l $00420B

  ; Bottom row (64 B: BL + BR) -> VRAM $4170 (OAM tile $07 bottom)
  REP #$20
  LDA.w #$4170 : STA.l $002116
  TYA : CLC : ADC.w #$0040 : STA.l $004302
  LDA.w #$0040 : STA.l $004305
  SEP #$20
  LDA.b #$01 : STA.l $00420B

if defined("NMI_ARBITER_DEFINED")
  REP #$20
  LDA.w #128 : JSL NmiArbiter_ForceSpend|$800000
  SEP #$20
endif
if defined("NMI_CUSTOM_DMA_WRAM_DEFINED")
  LDA.b #$01 : STA.l Nmi_CustomDmaUsed
endif

  LDA.b #$7E : STA.l $004304
  REP #$20
  LDA.l $000ADC : STA.l $004302
  SEP #$20

  PLY : PLX : PLA : PLP
  RTL
}

; ------------------------------------------------------------------------------
; RocsCape_HudIconNmiUpload (JSL/RTL from Overworld/time_system.asm HUD_NMIUpload
; and Items/trading_quest.asm TradingQuest_NmiMenuChr_Long)
; Keeps BG3 tiles $040-$043 (VRAM $7200..$721F) synced with $7EF34D:
;   - $7EF34D >= 2: uploads 64 B RocsCape_Icon2bpp and sets HudChrCache bit 3 ($08).
;   - $7EF34D < 2:  if bit 3 is set, restores 64 B RocsCape_FeatherL1Chr & clears bit 3.
; Entry: M=8, any X width, DBR=$00. Exit: preserves A/X/Y/DBR/P; $4304=#$7E.
; ------------------------------------------------------------------------------
RocsCape_HudIconNmiUpload:
{
  PHP : REP #$30 : PHA : PHX : PHY : SEP #$20
  LDA.l $7EF34D : CMP.b #$02 : BCS .want_cape
  LDA.l HudChrCache : BIT.b #$08 : BEQ .done
    AND.b #$F7 : STA.l HudChrCache
    LDX.w #RocsCape_FeatherL1Chr&$FFFF
    BRA .do_dma
.want_cape
  LDA.l HudChrCache : BIT.b #$08 : BNE .done
    ORA.b #$08 : STA.l HudChrCache
    LDX.w #RocsCape_Icon2bpp&$FFFF
.do_dma
    LDA.b #$80 : STA.l $002115
    LDA.b #RocsCape_Icon2bpp>>16 : STA.l $004304
    REP #$20
    LDA.w #$1801 : STA.l $004300
    LDA.w #$7200 : STA.l $002116
    TXA : STA.l $004302
    LDA.w #$0040 : STA.l $004305
    SEP #$20
    LDA.b #$01 : STA.l $00420B
    if defined("NMI_ARBITER_DEFINED")
      REP #$20 : LDA.w #64 : JSL NmiArbiter_ForceSpend|$800000 : SEP #$20
    endif
    LDA.b #$7E : STA.l $004304
.done
  REP #$30 : PLY : PLX : PLA : PLP
  RTL
}

if !DISABLE_SPRITES == 0
; ------------------------------------------------------------------------------
; BigChuchu_BeatPunish_Long (JSL/RTL from Sprites/Bosses/manhandla.asm Bank $30)
; Entry/Exit: M=8, X=8, DBR=$30 (<$40 mirror for .w Spr*/WRAM). Never PHK:PLB.
; ------------------------------------------------------------------------------
BigChuchu_BeatPunish_Long:
{
  %PlayAnimation(0,2,18)
  STZ.w SprXSpeed, X : STZ.w SprYSpeed, X
  LDA.w SprTimerD, X : BNE .done
    STZ.w SprMiscE, X
    LDA.b #$4C
    LDY.w SprHealth, X : CPY.b #$21 : BCS +
      LDA.b #$36
    +
    STA.w SprTimerD, X
  .done
  RTL
}

; ------------------------------------------------------------------------------
; BigChuchu_CheckGustInhale_Long (JSL/RTL from manhandla.asm Bank $30)
; Sustained Gust Jar inhale ($0273 == #$01) facing Big ChuChu within its nozzle
; cone (fwd 0..76 px, |perp| <= 32 px) tugs via SprMiscG,X ($0ED0,X) and topples
; directly into BigChuchu_BeatPunish (SprMiscE=3, SprTimerD=$50, SFX2.$21).
; Entry/Exit: M=8, X=8, DBR=$30. Returns C=1 iff toppled this frame. Never PHK:PLB.
; ------------------------------------------------------------------------------
BigChuchu_CheckGustInhale_Long:
{
  LDA.w $0273 : CMP.b #$01 : BEQ .inhaling
    BRL .decay
.inhaling
  LDA.w SprXH, X : XBA : LDA.w SprX, X
  REP #$20
  SEC : SBC.b $22 : STA.b $00           ; $00 = signed dx = ChuchuX - LinkX
  SEP #$20
  LDA.w SprYH, X : XBA : LDA.w SprY, X
  REP #$20
  SEC : SBC.b $20 : STA.b $02           ; $02 = signed dy = ChuchuY - LinkY

  LDA.w $0277 : AND.w #$0006            ; !GustJarDir ($0277): 0=U, 2=D, 4=L, 6=R
  BEQ .dir_up
  CMP.w #$0002 : BEQ .dir_down
  CMP.w #$0004 : BEQ .dir_left
  ; .dir_right: fwd = +dx ($00), perp = dy ($02)
    LDA.b $00 : STA.b $04
    LDA.b $02
    BRA .chk_cone
.dir_up
  ; fwd = -dy ($02), perp = dx ($00)
    LDA.b $02 : EOR.w #$FFFF : INC A : STA.b $04
    LDA.b $00
    BRA .chk_cone
.dir_down
  ; fwd = +dy ($02), perp = dx ($00)
    LDA.b $02 : STA.b $04
    LDA.b $00
    BRA .chk_cone
.dir_left
  ; fwd = -dx ($00), perp = dy ($02)
    LDA.b $00 : EOR.w #$FFFF : INC A : STA.b $04
    LDA.b $02
.chk_cone
  ; A = signed perp, $04 = signed fwd (still M=16)
  BPL + : EOR.w #$FFFF : INC A : +
  CMP.w #$0021 : BCC + : BRL .out_m16 : + ; |perp| <= 32 px
  LDA.b $04 : BPL + : BRL .out_m16 : +
  CMP.w #$004D : BCC + : BRL .out_m16 : + ; 0 <= fwd <= 76 px
  SEP #$20

  ; Inside inhale cone! Tug 1 px toward Link every 2nd frame & zero attack velocity.
  STZ.w SprXSpeed, X
  STZ.w SprYSpeed, X
  LDA.b $1A : AND.b #$01 : BNE .no_tug
    LDA.w $0277 : AND.b #$06
    BEQ .tug_down
    CMP.b #$02 : BEQ .tug_up
    CMP.b #$04 : BEQ .tug_right
    ; Facing Right ($06): Chuchu is to the right -> pull Left (-1 X)
      LDA.w SprX, X : BNE + : DEC.w SprXH, X : + : DEC.w SprX, X
      BRA .no_tug
.tug_down
    ; Facing Up ($00): Chuchu is above -> pull Down (+1 Y)
      INC.w SprY, X : BNE + : INC.w SprYH, X : +
      BRA .no_tug
.tug_up
    ; Facing Down ($02): Chuchu is below -> pull Up (-1 Y)
      LDA.w SprY, X : BNE + : DEC.w SprYH, X : + : DEC.w SprY, X
      BRA .no_tug
.tug_right
    ; Facing Left ($04): Chuchu is to the left -> pull Right (+1 X)
      INC.w SprX, X : BNE + : INC.w SprXH, X : +
.no_tug

  LDA.w SprMiscG, X : INC A : STA.w SprMiscG, X
  LDY.b #18
  LDA.w $0276 : CMP.b #$02 : BCC +
    LDY.b #10
  +
  STY.b $00
  LDA.w SprMiscG, X : CMP.b $00 : BCC .not_toppled
    STZ.w SprMiscG, X
    STZ.w SprXSpeed, X
    STZ.w SprYSpeed, X
    LDA.b #$03 : STA.w SprMiscE, X      ; BigChuchu_BeatPunish
    LDA.b #$50 : STA.w SprTimerD, X     ; Vulnerable toppled duration
    LDA.b #$21 : JSL Sound_SetSfx2PanLong
    SEC
    RTL
.not_toppled
  CLC
  RTL

.out_m16
  SEP #$20
.decay
  LDA.w SprMiscG, X : BEQ +
    LDA.b $1A : AND.b #$03 : BNE +
      DEC.w SprMiscG, X
  +
  CLC
  RTL
}
endif

; ------------------------------------------------------------------------------
; Bank $65 Static 4BPP & 2BPP Art Blobs
; ------------------------------------------------------------------------------
RocsCape_McGfx:
  incbin "Data/graphics/link/cape_glide_mc.4bpp"
RocsCape_McGfxEnd:
assert RocsCape_McGfxEnd-RocsCape_McGfx == $0F00, "cape_glide_mc.4bpp must be 15 x 256B (3840B)"
assert (RocsCape_McGfx>>16) == ((RocsCape_McGfxEnd-1)>>16), "RocsCape_McGfx crossed Bank $65"

RocsCape_FdGfx:
  incbin "Data/graphics/link/cape_glide_fd.4bpp"
RocsCape_FdGfxEnd:
assert RocsCape_FdGfxEnd-RocsCape_FdGfx == $0F00, "cape_glide_fd.4bpp must be 15 x 256B (3840B)"
assert (RocsCape_FdGfx>>16) == ((RocsCape_FdGfxEnd-1)>>16), "RocsCape_FdGfx crossed Bank $65"

RocsCape_GbcGfx:
  incbin "Data/graphics/link/cape_glide_gbc.4bpp"
RocsCape_GbcGfxEnd:
assert RocsCape_GbcGfxEnd-RocsCape_GbcGfx == $0F00, "cape_glide_gbc.4bpp must be 15 x 256B (3840B)"
assert (RocsCape_GbcGfx>>16) == ((RocsCape_GbcGfxEnd-1)>>16), "RocsCape_GbcGfx crossed Bank $65"

RocsCape_MantleGfx:
  incbin "Data/graphics/link/cape_mantle.4bpp"
RocsCape_MantleGfxEnd:
assert RocsCape_MantleGfxEnd-RocsCape_MantleGfx == $0480, "cape_mantle.4bpp must be 9 x 128B (1152B)"
assert (RocsCape_MantleGfx>>16) == ((RocsCape_MantleGfxEnd-1)>>16), "RocsCape_MantleGfx crossed Bank $65"

RocsCape_Icon2bpp:
  incbin "Data/graphics/items/rocs_cape.2bpp"
RocsCape_Icon2bppEnd:
assert RocsCape_Icon2bppEnd-RocsCape_Icon2bpp == $0040, "rocs_cape.2bpp must be 64B (4 tiles)"

; Vanilla ALTTP/Oracle spr6A $040-$043 bytes for clean Level 1 downgrade restore
RocsCape_FeatherL1Chr:
  db $FF,$FF,$FF,$FF,$FF,$FF,$FF,$FE,$FE,$FF,$FC,$FF,$FD,$FE,$F9,$FE
  db $FF,$FF,$FF,$DF,$FF,$1F,$FF,$1F,$FF,$1F,$FF,$1F,$3F,$FF,$3F,$FF
  db $FA,$FD,$FA,$FD,$FA,$FD,$FA,$FD,$FF,$F9,$FF,$FD,$FF,$FD,$FF,$FD
  db $3F,$FF,$3F,$FF,$7F,$FF,$FF,$FF,$FF,$FF,$FF,$FF,$FF,$FF,$FF,$FF
assert pc()-RocsCape_FeatherL1Chr == $0040, "RocsCape_FeatherL1Chr must be 64B"

SwitchHookClawLwGfx:
  incbin "Data/graphics/items/switch_hook_claw_lw.4bpp"
SwitchHookClawLwGfxEnd:
assert SwitchHookClawLwGfxEnd-SwitchHookClawLwGfx == $0200, "switch_hook_claw_lw.4bpp must be 512B (4x 16x16)"
assert (SwitchHookClawLwGfx>>16) == ((SwitchHookClawLwGfxEnd-1)>>16), "SwitchHookClawLwGfx crossed Bank $65"

RocsCape_Bank65End:
print "Bank65 Roc's Cape + LW SH End:   ", pc, " (", dec($660000-pc()), " B free in bank)"
assert pc() <= $660000, "Items/rocs_cape.asm exceeded Bank $65 ($65FFFF)"
pullpc

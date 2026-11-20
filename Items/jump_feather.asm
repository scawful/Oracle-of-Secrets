; =========================================================
; Zarby Feather + Minish Cap 16-bit Link Somersault Flip
;
; All code and 15-frame 4BPP art ($0780 bytes, Data/graphics/link/feather_flip.4bpp)
; live in Bank $5F tail ($5FE800-$5FFFFF) — 0 bytes in Bank $2B!
;
; Behavior:
;   - 16-bit Human Minish Cap Link (!CurrentMask == $00, $BC == $10, $02E0 == $00,
;     not KORL mounted) performs a 29-frame Minish Cap somersault flip on Roc's
;     Feather jump across all 4 directions (Down, Side [H-flipped for Right], Up),
;     streaming 128 B/NMI strictly into Link's own Head VRAM cell ($4000/$4100,
;     CHR $00) while preserving vanilla LinkOAM_DrawShadow and hiding Shield.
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
!FeatherJumpSpeed          = $10

; Fallback transient WRAM equates for standalone assembly fixtures
if not(defined("FEATHER_FLIP_WRAM_DEFINED"))
  FeatherFlip_Marker = $7FF3F4
  FeatherFlip_Timer  = $7FF3F6
  FeatherFlip_Frame  = $7FF3F7
  FeatherFlip_Dir    = $7FF3F8
  FeatherFlip_Active = $7FF3F9
endif

!FEATHER_KORL_MOUNTED = $7FF3D4
!FEATHER_KORL_MARKER  = $7FF3E2
if defined("KORL_MOUNT_DEFINED")
  assert KORL_Mounted == !FEATHER_KORL_MOUNTED, "KORL_Mounted address drifted from FeatherFlip guard"
  assert KORL_Marker  == !FEATHER_KORL_MARKER,  "KORL_Marker address drifted from FeatherFlip guard"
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
  JSL FeatherFlip_DrawPoseHook
assert pc() == $0DA94F

; =========================================================
; Bank $5F Tail ($5FE800-$5FFFFF) — 0 bytes in Bank $2B!
; (Note: Items/ocarina.asm pushed Bank $2B before this file, and
; Items/book_of_secrets.asm pops it after, so Bank $2B stays untouched.)

if defined("SpecialSoaring_CodeEnd")
  assert SpecialSoaring_CodeEnd <= $5FE800, "SpecialSoaring_CodeEnd overruns FeatherFlip Bank $5F slot ($5FE800)"
endif
org $5FE800 ; @manifest-org-bank=$5F
FeatherFlip_Bank5FStart:

LinkItem_JumpFeather:
{
  JSL Link_ResetSwimmingState
  LDA $46 : BNE .cant_use_it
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

    ; Read held directions ($F0), not only new presses ($F4). With $F4,
    ; holding a direction and then pressing Y gave a hop in place.
    LDA $F0 : AND #$08 : BEQ .no_up
      LDA.b #-!FeatherJumpSpeed
      STA $27 ; Vertical recoil
    .no_up
    LDA $F0 : AND #$04 : BEQ .no_down
      LDA.b #!FeatherJumpSpeed
      STA $27
    .no_down
    LDA $F0 : AND #$02 : BEQ .no_left
      LDA.b #-!FeatherJumpSpeed
      STA $28 ; Horizontal recoil
    .no_left
    LDA $F0 : AND #$01 : BEQ .no_right
      LDA.b #!FeatherJumpSpeed
      STA $28
    .no_right

    ; Arm Minish Cap somersault flip (16-bit MC Link only; GBC/Masks/Mounts bypass!)
    JSR FeatherFlip_Start
  .cant_use_it
  RTL
}

; =========================================================
; Y contains our armor value
; Currently requires a very close jump and will still
; damage the player midair if you jump from too far away.

CheckIfJumpingForSpikeDamage:
{
  PHB : PHK : PLB
  ; Check Z pos of Link
  LDA $5D : CMP.b #$02 : BEQ .airborne
    LDA.w .spike_floor_damage, Y : STA.w $0373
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
  RTS
}

; Checks whether 16-bit Minish Cap Human Link & active jump context allow flipping.
; Entry/Exit: M=8, X=any (never touches X/Y); preserves X, Y, DBR; clobbers A. Out: C=1 eligible, C=0 no.
FeatherFlip_ContextEligible:
{
  ; Strict 16-bit MC Human Link check:
  ;   !CurrentMask ($7E02B2) == $00 (excludes GBC $06 and all masks $01-$09)
  ;   !LinkGraphics ($BC)    == $10 (double-guards against GBC $3B / mask sheets)
  ;   $7E02E0                == $00 (excludes vanilla bunny/pearlless state)
  LDA.l $7E02B2 : BNE .no_early
  LDA.b $BC : CMP.b #$10 : BNE .no_early
  LDA.l $7E02E0 : BNE .no_early

  ; Never flip while mounted on King of Red Lions
  LDA.l !FEATHER_KORL_MARKER   : CMP.b #$4C : BNE .korl_ok
  LDA.l !FEATHER_KORL_MARKER+1 : CMP.b #$4B : BNE .korl_ok
  LDA.l !FEATHER_KORL_MOUNTED  : BNE .no_early
  .korl_ok

  ; Active Roc's Feather jump state only (not swimming, not pit, not damage recoil, not bouncing)
  LDA.b $5D : CMP.b #$02 : BNE .no_early ; LinkState_Recoil
  LDA.b $4D : CMP.b #$02 : BNE .no_early ; ledge-hop / feather jump substate
  LDA.l $7E02C6 : BNE .no_early          ; touchdown bounce started -> flip done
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
  LDA.b #$01 : STA.l FeatherFlip_Active
  RTS

  .ineligible
  JMP FeatherFlip_Clear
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
; Preserves A, X, Y, DBR, and all P flags except Carry.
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
  PHP : REP #$30 : PHA : PHX : PHY : SEP #$30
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
  REP #$30 : PLY : PLX : PLA : PLP
  RTL
}

; =========================================================
; LinkOAM_DrawPose Hook ($0DA94B)
; Entry: M=8, X=8, DBR=$0D (displaces REP #$30 : LDX.b $72).
; Active flip: draws ONE crisp 16x16 somersault sprite (CHR $00, SP-7,
; H-flip when Right $2F==$06) centered above vanilla LinkOAM_DrawShadow,
; hides Body slot ($0804,X), and continues at LinkOAM_RunFinalAdjustments ($0DAA18).
; Inactive: replays REP #$30 : LDX.b $72 : RTL with zero overhead/drift!
; =========================================================
FeatherFlip_DrawPoseHook:
{
  JSL FeatherFlip_IsActive : BCS .draw_flip

  ; If Link just landed / hit water / switched form between FrameTick and LinkOAM_Main,
  ; disarm immediately so NMI restores vanilla Link Head on this exact frame!
  LDA.l FeatherFlip_Marker   : CMP.b #(!FEATHER_FLIP_MAGIC&$FF) : BNE .vanilla
  LDA.l FeatherFlip_Marker+1 : CMP.b #(!FEATHER_FLIP_MAGIC>>8)  : BNE .vanilla
  LDA.l FeatherFlip_Active : BEQ .vanilla
    JSR FeatherFlip_Clear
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
  TAX                                 ; X = Link Head OAM slot offset

  ; Always hide Body slot ($0804,X) during single-16x16 somersault
  SEP #$20
  LDA.b #$F0 : STA.w $0805, X
  PHX
  REP #$20
  TXA : LSR #2 : TAX
  SEP #$20
  LDA.b #$01 : STA.w $0A21, X
  PLX

  ; Invisible Link ($4B == $0C): leave Head hidden too, run final adjustments
  LDA.b $4B : CMP.b #$0C : BNE .visible
    BRL .finish_oam
  .visible

  ; AirZ ($0F) matching vanilla $0DA97C..$0DA98C
  LDA.b $25 : BMI .z_neg
    LDA.b $24 : BRA .have_z
  .z_neg
  LDA.b $24 : CMP.b #$F0 : BCC .have_z
    LDA.b #$00
  .have_z
  STA.b $0E : STZ.b $0F               ; 16-bit little-endian AirZ in $0E/$0F

  ; Compute 16-bit screen coordinates:
  ;   SX16 ($0A) = $22 - $E2
  ;   SY16 ($06) = ($20 - $E8) + 4 - AirZ (centered in Link's 16x24 envelope)
  REP #$20
  LDA.b $22 : SEC : SBC.b $E2 : STA.b $0A
  LDA.b $20 : SEC : SBC.b $E8
  CLC : ADC.w #$0004
  SEC : SBC.b $0E : STA.b $06

  ; Clean 16-bit screen bounds check (zero edge wraparound!)
  CLC : ADC.w #$000F : CMP.w #$00EF : BCS .head_offscreen
  LDA.b $0A : CLC : ADC.w #$000F : CMP.w #$010F : BCS .head_offscreen

  ; Write 16x16 somersault OAM entry into Head slot ($0800..$0803, X)
  SEP #$20
  LDA.b $0A : STA.w $0800, X          ; X low
  LDA.b $06 : STA.w $0801, X          ; Y low
  LDA.b #$00 : STA.w $0802, X         ; CHR $00 -> VRAM $4000/$4100 (16x16 flip frame)
  LDA.b $65 : ORA.w $0347             ; BG priority + SP-7 ($0E normal / $00 color-math)
  PHA
  LDA.l FeatherFlip_Dir : CMP.b #$06 : BNE .no_hflip
    PLA : ORA.b #$40 : BRA .store_attr ; Right facing -> H-flip Side frame!
  .no_hflip
  PLA
  .store_attr
  STA.w $0803, X

  ; Hi-table ($0A20, X>>2): 16x16 size ($02) | X MSB ($0B & $01)
  LDA.b $0B : AND.b #$01 : ORA.b #$02 : PHA
  REP #$20
  TXA : LSR #2 : TAX
  SEP #$20
  PLA : STA.w $0A20, X
  BRA .finish_oam

  .head_offscreen
  SEP #$20
  LDA.b #$F0 : STA.w $0801, X
  REP #$20
  TXA : LSR #2 : TAX
  SEP #$20
  LDA.b #$01 : STA.w $0A20, X

  .finish_oam
  SEP #$30
  PLA : PLA : PLA                     ; drop our 3-byte JSL return inside LinkOAM_DrawPose
  JML $0DAA18                         ; LinkOAM_RunFinalAdjustments (doors/blink/invis/RTL)
}

; =========================================================
; NMI VRAM Streamer (tail-called from GustJar_NmiUpload)
; Entry: M=8, X=16, DBR=$00; DMA0=$1801, VMAIN=$80.
; Uploads 128 B (2 x 64 B bursts) strictly into Link Head VRAM $4000/$4100
; ONLY while FeatherFlip is active; fast-exits in ~12 cycles when idle.
; Restores A, X, Y, P, DBR=$00, $4304=#$7E, $4302=$0ADC cleanly.
; =========================================================
FeatherFlip_NmiUpload:
{
  PHP : PHA
  SEP #$20
  LDA.l FeatherFlip_Active : BNE .chk_valid
    PLA : PLP : RTL
  .chk_valid
  JSL FeatherFlip_IsActive : BCS .upload
    PLA : PLP : RTL

  .upload
  REP #$10
  PHX : PHY

  LDA.l FeatherFlip_Frame : CMP.b #!FEATHER_FLIP_FRAME_COUNT : BCC +
    LDA.b #$00
  +
  REP #$20
  AND.w #$00FF : ASL #7               ; frame * 128 B
  CLC : ADC.w #FeatherFlip_Gfx : TAY  ; Y = source offset in Bank $5F
  SEP #$20
  LDA.b #FeatherFlip_Gfx>>16 : STA.w $4304

  ; Top row (64 B: TL + TR) -> VRAM word $4000 (CHR $00/$01)
  LDX.w #$4000 : STX.w $2116
  STY.w $4302
  LDX.w #$0040 : STX.w $4305
  LDA.b #$01 : STA.w $420B

  ; Bottom row (64 B: BL + BR) -> VRAM word $4100 (CHR $10/$11)
  LDX.w #$4100 : STX.w $2116
  REP #$20
  TYA : CLC : ADC.w #$0040 : STA.w $4302
  SEP #$20
  LDX.w #$0040 : STX.w $4305
  LDA.b #$01 : STA.w $420B

  ; Restore native DMA0 bank ($7E) and animated BG tile source ($0ADC)
  LDA.b #$7E : STA.w $4304
  REP #$20
  LDA.w $0ADC : STA.w $4302
  SEP #$20

  PLY : PLX
  PLA : PLP
  RTL
}

; =========================================================
; Animation Tables & 15-Frame 4BPP Somersault Art ($0780 B)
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

; 15 x 16x16 4BPP frames (1,920 bytes = $0780), generated by build_feather_flip_art.py
FeatherFlip_Gfx:
  incbin "Data/graphics/link/feather_flip.4bpp"
FeatherFlip_GfxEnd:
assert FeatherFlip_GfxEnd-FeatherFlip_Gfx == $0780, "feather_flip.4bpp must be 15 x 16x16 frames (1920B)"
assert (FeatherFlip_Gfx>>16) == ((FeatherFlip_GfxEnd-1)>>16), "FeatherFlip_Gfx crossed Bank $5F boundary"

FeatherFlip_Bank5FEnd:
assert pc() <= $600000, "FeatherFlip exceeded Bank $5F ($5FE800-$5FFFFF)"
print "Bank5F FeatherFlip End:           ", pc, " (", dec($600000-pc()), " B free, used ", dec(FeatherFlip_Bank5FEnd-FeatherFlip_Bank5FStart), " B)"
%log_end("Items/jump_feather.asm", !LOG_ITEMS)

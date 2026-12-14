; =========================================================
; Deku Mask
; Press R to transform into Deku Link
; Press Y to perform a spin and jump, allowing you to hover
; for a short period of time, as well as drop bombs while
; hovering with the Y button, and cancelling the hover with
; the B button.
; =========================================================

UpdateDekuPalette:
{
  PHP : REP #$10 : SEP #$20
  LDX.w #deku_palette&$FFFF
  LDA.b #deku_palette>>16
  JSL Mask_LoadSp7PaletteTimed
  PLP
  RTL
}

deku_palette:
  dw $6739, $15C5, $150E, $26C9, $17AA, $21F4, $17DF, $42DB
  dw $14A5, $14BC, $14B2, $14A5, $7FFF, $7A18, $178C, $0000

; =========================================================
; Majora's Mask Overhead Deku Flower-Leaf Propellers (Bank $35 code + Bank $38 GFX)
; Active while Deku Link (!CurrentMask == #$01) launches or hovers
; ($5D == #$0A, DekuFloating != 0: $02 = launch rise, $01 = hover glide).
; Streams active 16x16 frame (128 B) into Shield VRAM slot
; $4070/$4170 (OAM tile $07) — Deku Link hides Shield and Gust Jar
; cannot run during hover, so zero VRAM conflict.
;
; 12-Frame Directional & 2-Phase Animation (driven by LinkFaceDir $2F, FallTimer $5C, $1A):
;   Front / Back ($2F = $00 Up / $02 Down -> frames 0..5, 2 OAM slots):
;     Phase 1 (FallTimer >= #$50): Steady levitating spin (frames 0..3)
;     Phase 2a ($20..$4F):         End-of-hover flapping (frames 4<->5 every 4f)
;     Phase 2b (< #$20):           Frantic panic flapping (frames 4<->5 every 2f)
;   Side Profile ($2F = $04 Left / $06 Right -> frames 6..11, 1 centered OAM slot):
;     Phase 1 (FallTimer >= #$50): Lively fluttering centered flower (frames 6..9)
;     Phase 2a/2b (< #$50):        Centered side-profile fall-flapping (frames 10<->11)
; =========================================================

; Place 12-frame GFX ($0600 = 1,536 B) in Bank $38 tail ($38F800..$38FDFF).
; Wolf Mask ends ~$38F0CD (~1.8 KiB free before $38F800, 512 B free after $38FE00;
; 0 ZScream overlap), keeping Bank $35 Deku code well below Booki/Pols Voice ($35F800).
pushpc
org $38F800
DekuFlowerWingsGfx:
  incbin "Data/graphics/items/deku_flower_wings.4bpp"
DekuFlowerWingsGfxEnd:
assert DekuFlowerWingsGfxEnd-DekuFlowerWingsGfx == $0600, "Deku flower wings GFX must be 12 x 16x16 frames (1536B)"
assert (DekuFlowerWingsGfx>>16) == ((DekuFlowerWingsGfxEnd-1)>>16), "Deku flower wings DMA source crosses bank"
assert pc() <= $390000, "Deku flower wings GFX crossed bank $38"
pullpc

; Chained at the tail of Horse_NmiUpload ($008B5C).
; Entry: M=8, X=16, DBR=$00; DMA0=$1801, VMAIN=$80.
; Saves native VRAM $4070/$4170 into UNUSED_7F5975/$7F59F5 on first hover frame,
; caches DekuWings_LastFrame for 0-DMA steady frames, yields cleanly on crowded VBlanks,
; and restores the saved 128 B on touchdown/idle without triggering $0AAA GFXSTEAL.
; Exit: X, Y, P, DBR preserved; $4304=#$7E & $4302=$0ADC restored.
!DEKU_WINGS_NMI_DEFINED = 1
DekuWings_SaveTopDma = $7F5975 ; $0042 B: 2B prefetch + 64B saved VRAM $4070-$408F
DekuWings_SaveTopBuf = $7F5977
DekuWings_LastFrame  = $7F59B7 ; cached petal frame (0..11), $FF = none
DekuWings_SavedFlag  = $7F59B8 ; 1 = native $4070/$4170 saved, 0 = clean
DekuWings_SaveBotDma = $7F59F5 ; $0042 B: 2B prefetch + 64B saved VRAM $4170-$418F
DekuWings_SaveBotBuf = $7F59F7

DekuWings_NmiUpload:
{
  LDA.b $10 : CMP.b #$07 : BEQ .mod_ok
  CMP.b #$09 : BEQ .mod_ok
  CMP.b #$0B : BEQ .mod_ok
  .clear_state
    LDA.b #$00 : STA.l DekuWings_SavedFlag
    LDA.b #$FF : STA.l DekuWings_LastFrame
    RTL
  .mod_ok
  LDA.b $11 : BNE .clear_state

  LDA.b DekuFloating : BEQ .maybe_restore
  CMP.b #$03 : BCS .maybe_restore
  LDA.w !CurrentMask : CMP.b #$01 : BNE .maybe_restore
  LDA.b $5D : CMP.b #$0A : BNE .maybe_restore
  BRL .active

  .maybe_restore
  LDA.l DekuWings_SavedFlag : BNE .do_restore
  .ret
    RTL

  .do_restore
  LDA.b $14 : ORA.b $15 : ORA.b $16 : ORA.b $17 : ORA.b $18 : ORA.b $19
  if defined("NMI_ARBITER_DEFINED")
    ORA.l Nmi_CustomDmaUsed
  endif
  BNE .ret
  if defined("NMI_ARBITER_DEFINED")
    REP #$20 : LDA.w #128 : JSL NmiArbiter_TrySpend|$800000 : SEP #$20
    BCS .ret
    LDA.b #$01 : STA.l Nmi_CustomDmaUsed
  endif
  PHP : SEP #$20 : REP #$10
  PHX : PHY
  LDA.b #DekuWings_SaveTopBuf>>16 : STA.w $4304
  LDX.w #DekuWings_SaveTopBuf : STX.w $4302
  LDX.w #$4070 : STX.w $2116
  LDX.w #$0040 : STX.w $4305
  LDA.b #$01 : STA.w $420B
  LDX.w #DekuWings_SaveBotBuf : STX.w $4302
  LDX.w #$4170 : STX.w $2116
  LDX.w #$0040 : STX.w $4305
  LDA.b #$01 : STA.w $420B
  LDA.b #$00 : STA.l DekuWings_SavedFlag
  LDA.b #$FF : STA.l DekuWings_LastFrame
  LDA.b #$7E : STA.w $4304
  REP #$20 : LDA.w $0ADC : STA.w $4302 : SEP #$20
  PLY : PLX
  PLP
  RTL

  .active
  ; 2-phase frame selection (0..5), strictly mirrored in DekuWings_DrawHoverOam:
  ;   DekuFloating == $02 (launch rise) or FallTimer >= $50 -> spin frames 0..3: ($1A >> 1) & 3
  ;   FallTimer $20..$4F -> flap frames 4..5: 4 + (($1A >> 2) & 1)
  ;   FallTimer <  $20 -> panic flap frames 4..5: 4 + (($1A >> 1) & 1)
  LDA.b DekuFloating : CMP.b #$02 : BEQ .spin_phase
  LDA.b FallTimer : CMP.b #$50 : BCS .spin_phase
    CMP.b #$20 : BCC .flap_fast
      LDA.b $1A : LSR #2 : BRA .flap_done
    .flap_fast
    LDA.b $1A : LSR A
    .flap_done
    AND.b #$01 : ORA.b #$04 : BRA .chk_side
  .spin_phase
  LDA.b $1A : LSR A : AND.b #$03

  .chk_side
  ; Select Side Profile frame bank (+6 -> frames 6..11) when facing Left ($04) or Right ($06).
  PHA
  LDA.b LinkFaceDir : AND.b #$04 : BEQ .front_back
    PLA : CLC : ADC.b #$06 : BRA .have_frame
  .front_back
  PLA

  .have_frame
  PHA                                   ; 1,S = desired wing frame index (0..11)
  LDA.l DekuWings_SavedFlag : BEQ .need_dma
  LDA 1, S : CMP.l DekuWings_LastFrame : BNE .need_dma
    PLA                                 ; cached same petal frame: 0 B DMA
    RTL

  .need_dma
  LDA.b $14 : ORA.b $15 : ORA.b $16 : ORA.b $17 : ORA.b $18 : ORA.b $19
  if defined("NMI_ARBITER_DEFINED")
    ORA.l Nmi_CustomDmaUsed
  endif
  BEQ .gate_ok
    PLA : RTL
  .gate_ok
  if defined("NMI_ARBITER_DEFINED")
    LDA.l DekuWings_SavedFlag : BEQ .budget_save_and_up
      REP #$20 : LDA.w #128 : BRA .try_spend
    .budget_save_and_up
      REP #$20 : LDA.w #260
    .try_spend
    JSL NmiArbiter_TrySpend|$800000
    SEP #$20
    BCC .budget_ok
      PLA : RTL
    .budget_ok
    LDA.b #$01 : STA.l Nmi_CustomDmaUsed
  endif

  PLA                                   ; A = desired wing frame index (0..11)
  PHP
  SEP #$20 : REP #$10
  PHX : PHY
  PHA                                   ; save frame_idx while saving native VRAM

  LDA.l DekuWings_SavedFlag : BNE .already_saved
    LDA.b #$81 : STA.w $4300
    LDA.b #$39 : STA.w $4301
    LDA.b #DekuWings_SaveTopDma>>16 : STA.w $4304
    LDX.w #DekuWings_SaveTopDma : STX.w $4302
    LDX.w #$0042 : STX.w $4305
    LDX.w #$4070 : STX.w $2116
    LDA.b #$01 : STA.w $420B
    LDX.w #DekuWings_SaveBotDma : STX.w $4302
    LDX.w #$0042 : STX.w $4305
    LDX.w #$4170 : STX.w $2116
    LDA.b #$01 : STA.w $420B
    LDA.b #$01 : STA.w $4300
    LDA.b #$18 : STA.w $4301
    LDA.b #$01 : STA.l DekuWings_SavedFlag
  .already_saved

  LDA.b #DekuFlowerWingsGfx>>16 : STA.w $4304
  PLA                                   ; A = desired wing frame index (0..11)
  STA.l DekuWings_LastFrame
  REP #$20
  AND.w #$00FF : ASL #7
  CLC : ADC.w #DekuFlowerWingsGfx : TAY

  ; Top row (64 B: TL + TR) -> VRAM word $4070 (OAM tile $07 top)
  LDX.w #$4070 : STX.w $2116
  STY.w $4302
  LDA.w #$0040 : STA.w $4305
  SEP #$20
  LDA.b #$01 : STA.w $420B

  ; Bottom row (64 B: BL + BR) -> VRAM word $4170 (OAM tile $07 bottom)
  REP #$20
  LDX.w #$4170 : STX.w $2116
  TYA : CLC : ADC.w #$0040 : STA.w $4302
  LDA.w #$0040 : STA.w $4305
  SEP #$20
  LDA.b #$01 : STA.w $420B

  ; Cleanly restore DMA0 bank ($7E) and animated BG tile source ($0ADC)
  LDA.b #$7E : STA.w $4304
  REP #$20
  LDA.w $0ADC : STA.w $4302
  SEP #$20

  PLY : PLX
  PLP
  RTL
}

; Post-Ancilla OAM renderer called from DekuLink_SpinOrRecoil (PlayerOam_Main).
; Draws overhead 16x16 Deku Flower-Leaves in Region C across all 4 facings
; using SP-7 (Deku palette, tile $07):
;   - Up/Down:    2 OAM slots (8 B) — symmetric twin flower-leaves anchored by
;                 Deku Link's hands (Slot 0 left normal at dx=-13, Slot 1 right
;                 H-flipped at dx=+13, dy=-7 Up / -6 Down).
;   - Left/Right: 1 OAM slot (4 B) — ONE single centered fluttering flower right
;                 down the middle (dx=0, dy=-9) anchored at raised hand height
;                 (Left normal, Right H-flip).
; Entry/Exit: M=8, X=8; preserves DBR, X, Y, and zero-page $00..$0F.
DekuWings_DrawHoverOam:
{
  PHB : PHK : PLB
  PHX : PHY
  REP #$20
  LDA.b $00 : PHA : LDA.b $02 : PHA : LDA.b $04 : PHA : LDA.b $06 : PHA
  LDA.b $08 : PHA : LDA.b $0A : PHA : LDA.b $0C : PHA : LDA.b $0E : PHA
  SEP #$20

  ; Gameplay modules only, no submodule transition, Link visible.
  LDA.b $11 : BNE .exit_near
  LDA.b $10 : CMP.b #$07 : BEQ .mod_ok
  CMP.b #$09 : BEQ .mod_ok
  CMP.b #$0B : BNE .exit_near
  .mod_ok
  LDA.b $4B : CMP.b #$0C : BEQ .exit_near
  LDA.b $55 : BEQ .visible
  .exit_near
  BRL .exit

  .visible
  ; AirZ ($06/$07): $24 when airborne (clamped to 0 if negative sentinel $FFxx >= $F0)
  LDA.b $25 : BMI .neg_z
    LDA.b $24 : BRA .have_z
  .neg_z
  LDA.b $24 : CMP.b #$F0 : BCC .have_z
    LDA.b #$00
  .have_z
  STA.b $06 : STZ.b $07

  ; Facing direction index ($0D = (LinkFaceDir >> 1) & 3: 0=Up, 1=Down, 2=Left, 3=Right)
  LDA.b LinkFaceDir : LSR A : AND.b #$03 : STA.b $0D

  ; Synchronized MM phase motion + 0D Carrying leg-kick Y tracking ($0E = carry_dy: +0/+1):
  ;   Launch rise ($02): steady s0 (carry_dy=0, bob_y=0, shudder=0)
  ;   Phase 1 (FallTimer >= $50): steady spin (bob_y=0, carry_dy = ($1A>>3)&1, shudder=0)
  ;   Phase 2a ($20..$4F): wilting Flap-Up (-1px Y) <-> Flap-Down (+1px Y) at 4f cadence
  ;   Phase 2b (<  $20): rapid panic flap (2f), fast leg kick, and +-1px X shudder
  STZ.b $08 : STZ.b $09
  LDA.b DekuFloating : CMP.b #$02 : BEQ .phase_launch
  LDA.b FallTimer : CMP.b #$50 : BCS .phase_levitate
    CMP.b #$20 : BCC .flap_fast
      LDA.b $1A : LSR #3 : AND.b #$01 : STA.b $0E
      LDA.b $1A : LSR #2 : BRA .flap_parity
    .flap_fast
    LDA.b $1A : LSR #2 : AND.b #$01 : STA.b $0E
    LDA.b $1A : AND.b #$01 : BNE .shudder_pos
      LDA.b #$FF : STA.b $08 : STA.b $09
      BRA .shudder_done
    .shudder_pos
    LDA.b #$01 : STA.b $08
    .shudder_done
    LDA.b $1A : LSR A
    .flap_parity
    AND.b #$01 : BNE .flap_down
      LDA.b #$FF ; -1 px on Flap-Up (F4 / S4)
      BRA .have_bob
    .flap_down
    LDA.b #$01 ; +1 px on Flap-Down (F5 / S5)
    BRA .have_bob

  .phase_launch
  STZ.b $0E
  LDA.b #$00
  BRA .have_bob

  .phase_levitate
  LDA.b $1A : LSR #3 : AND.b #$01 : STA.b $0E
  LDA.b #$00

  .have_bob
  CLC : ADC.b $0E
  STA.b $0F ; signed 8-bit carry_dy + bob_y (-1..+2)

  ; Screen base: $00/$01 = LinkSX16, $02/$03 = BaseSY16 = (LinkY - CamY) - AirZ
  REP #$20
  LDA.b $22 : SEC : SBC.b $E2 : STA.b $00
  LDA.b $20 : SEC : SBC.b $E8
  SEC : SBC.b $06
  STA.b $02
  SEP #$20

  ; Match Link's finalized BG priority ($65 & $30), fallback to layer $EE table when $65==0.
  LDA.b $65 : AND.b #$30 : BNE .prio_ok
    LDA.b $EE : AND.b #$03 : TAX
    LDA.w .prio_tbl, X
  .prio_ok
  ORA.b #$0E : STA.b $04

  ; Overhead Y16 ($02/$03) = BaseSY16 + signext(.dir_dy[dir] + carry_dy + bob_y)
  ; Precomputed BEFORE OAM_AllocateFromRegionC, because vanilla $0DBB0A clobbers $0C..$0F.
  LDX.b $0D
  LDA.b $0F : CLC : ADC.w .dir_dy, X : STA.b $0A
  BPL .dy_pos
    LDA.b #$FF : BRA .dy_hi
  .dy_pos
  LDA.b #$00
  .dy_hi
  STA.b $0B

  REP #$20
  LDA.b $00 : CLC : ADC.b $08 : STA.b $00 ; apply Phase 2b panic shudder_x
  LDA.b $02 : CLC : ADC.b $0A : STA.b $02 ; $02/$03 = Y0 (shared by both slots on Up/Down)
  SEP #$20

  ; Side profile (Left=2, Right=3): strictly ONE centered 16x16 flower at dx=0!
  CPX.b #$02 : BCC .front_back_pair
    LDA.b $04 : ORA.w .dir_flip0, X : STA.b $04
    ; Allocate 1 OAM slot (4 B) from Region C (leaves Y non-zero, clobbers $0C..$0F).
    LDA.b #$04 : JSL OAM_AllocateFromRegionC
    REP #$20
    LDA.b $00 : STA.b $0A ; X0 = LinkSX16 + shudder_x (dx = 0)
    LDA.b $02 : STA.b $0C ; Y0
    SEP #$20
    LDY.b #$00 : LDX.b #$00
    LDA.b $04
    JSR .emit_wing
    BRA .exit

  .front_back_pair
  ; Front/Back (Up=0, Down=1): Twin symmetric overhead flowers (Slot 0 left normal, Slot 1 right H-flipped).
  ; Precompute X0 ($00/$01), X1 ($06/$07), attr1 ($05) BEFORE OAM_AllocateFromRegionC.
  LDA.b $04 : ORA.b #$40 : STA.b $05 ; Slot 1 attr (H-flipped)

  LDA.b #-13 : STA.b $0A
  LDA.b #13  : STA.b $06
  LDA.b #$FF : STA.b $0B
  STZ.b $07

  REP #$20
  LDA.b $00 : CLC : ADC.b $06 : STA.b $06 ; $06/$07 = X1 (Right flower)
  LDA.b $00 : CLC : ADC.b $0A : STA.b $00 ; $00/$01 = X0 (Left flower)
  SEP #$20

  ; Allocate 2 OAM slots (8 B) from Region C (above Link & ground sprites, post-Ancilla safe).
  LDA.b #$08 : JSL OAM_AllocateFromRegionC

  ; Slot 0 (Left flower, normal)
  REP #$20
  LDA.b $00 : STA.b $0A
  LDA.b $02 : STA.b $0C
  SEP #$20
  LDY.b #$00 : LDX.b #$00
  LDA.b $04
  JSR .emit_wing

  ; Slot 1 (Right flower, H-flipped, shares Y0 in $02/$03)
  REP #$20
  LDA.b $06 : STA.b $0A
  LDA.b $02 : STA.b $0C
  SEP #$20
  LDY.b #$04 : LDX.b #$01
  LDA.b $05
  JSR .emit_wing

  .exit
  REP #$20
  PLA : STA.b $0E : PLA : STA.b $0C : PLA : STA.b $0A : PLA : STA.b $08
  PLA : STA.b $06 : PLA : STA.b $04 : PLA : STA.b $02 : PLA : STA.b $00
  SEP #$20
  PLY : PLX
  PLB
  RTL

  ; Emit one 16x16 flower OAM slot with smooth [-15..255] X and [-15..223] Y clipping.
  ; In: A=attr, Y=low OAM offset (0/4), X=high OAM slot (0/1), $0A=X16, $0C=Y16.
  ; Uses $0E=attr, $0F=hi_oam ($02/$03); preserves $00..$09.
  .emit_wing
  STA.b $0E ; attr
  REP #$20
  ; Check Y in [-15..223]: (Y16 + 15) < 239
  LDA.b $0C : CLC : ADC.w #$000F : CMP.w #$00EF : BCS .clip
  ; Check X in [-15..255]
  LDA.b $0A : BPL .x_pos
    CMP.w #$FFF1 : BCC .clip
    SEP #$20
    LDA.b #$03 : STA.b $0F ; 16x16 + X-msb=1
    BRA .write
  .x_pos
  CMP.w #$0100 : BCS .clip
  SEP #$20
  LDA.b #$02 : STA.b $0F ; 16x16, X-msb=0
  BRA .write

  .clip
  SEP #$20
  LDA.b #$00 : STA.b ($90), Y : INY
  LDA.b #$F0 : STA.b ($90), Y : INY
  LDA.b #$07 : STA.b ($90), Y : INY
  LDA.b $0E  : STA.b ($90), Y
  TXA : TAY
  LDA.b #$02 : STA.b ($92), Y
  RTS

  .write
  LDA.b $0A : STA.b ($90), Y : INY
  LDA.b $0C : STA.b ($90), Y : INY
  LDA.b #$07 : STA.b ($90), Y : INY
  LDA.b $0E : STA.b ($90), Y
  TXA : TAY
  LDA.b $0F : STA.b ($92), Y
  RTS

  ; Per-facing hand-anchored Deku Flower-Leaf tables indexed by (LinkFaceDir >> 1) & 3:
  ;   0=Up, 1=Down, 2=Left, 3=Right
  ; Front/Back (-5): stem bottom rows 14..15 meet 0D Carrying gloves at BaseSY16+9..10.
  ; Side (-8): canopy rides cleanly above Deku Link's green cap while stem tucks down behind cap.
  .dir_dy
    db -5, -5, -8, -8
  .dir_flip0
    db $00, $00, $00, $40
  .prio_tbl
    db $20, $10, $30, $20
}

; Called via JSL from LinkItem_DekuMask (on takeoff) and LinkState_UsingQuake.
; When Deku Link (!CurrentMask == #$01) is in launch/hover state ($5D == #$0A):
;   1. Immediately unhides Link from the Deku Flower burrow ($4B == #$0C -> $00)
;      so Deku Link visibly springs out on frame 0 with zero stuck-invisible frames.
;   2. Promotes DekuFloating ($70) from $00 -> $02 ("launch rise holding petals")
;      and primes FallTimer = $FF so DekuLink_SpinOrRecoil draws the raised-arms
;      pose and spinning overhead flower petals throughout the entire launch arc,
;      while LinkState_UsingQuake .special waits for step $0B (DekuFloating = $01).
; Leaves non-Deku forms (e.g. Moosh $07) and non-launch states untouched.
; Entry/Exit: M=8, X=8; preserves X, Y, DBR.
DekuLaunch_EnsureLaunchWings:
{
  LDA.w !CurrentMask : CMP.b #$01 : BNE .done
  LDA.b $5D : CMP.b #$0A : BNE .done
    LDA.b $4B : CMP.b #$0C : BNE .vis_ok
      STZ.b $4B
    .vis_ok
    LDA.b DekuFloating : BNE .done
      LDA.b #$02 : STA.b DekuFloating
      LDA.b #$FF : STA.b FallTimer
      ; Snappy MM-style flower spring takeoff for Deku Link only:
      ; skip vanilla Quake's 54-frame idle spin windup when starting fresh
      ; ($031D == 0) and launch on a crisp 18-frame apex parabola ($24).
      LDA.w $031D : BNE .done
        LDA.b #$09 : STA.w $031D
        LDA.b #$04 : STA.b $3D
        LDA.b #!DekuFlight_LaunchVel : STA.w $0362 : STA.w $0363
  .done
  RTL
}

; Returns Carry SET when LinkState_UsingQuake step X should play swish SFX3.$23:
;   - Step $04 for Moosh / non-Deku forms (vanilla cadence)
;   - Step $0A for Deku Link (!CurrentMask == #$01) snappy launch ascent
; Preserves X and Y (M=8, X=8).
DekuLaunch_CheckSwishSfx:
{
  CPX.b #$04 : BEQ .yes
  CPX.b #$0A : BNE .no
  LDA.w !CurrentMask : CMP.b #$01 : BEQ .yes
.no
  CLC
  RTL
.yes
  SEC
  RTL
}

; Shared step-$0B hover start (frees space inside Bank $07 LinkState_UsingQuake).
DekuLaunch_StartHover:
{
  LDA.b #$01 : STA.w $0324 : STA.b DekuFloating
  LDA.b #!DekuFlight_HoverZ : STA.b $24
  STZ.b $25
  STZ.b $2C
  LDA.b #!DekuFlight_HoverTime : STA.b FallTimer
  RTL
}

; Called via JSL from LinkState_UsingQuake Step $0A when LinkZ >= 0 and LinkRecoilZ < 0 (apex).
; For Deku Link (!CurrentMask == #$01), seamlessly enters hover right at the parabola apex
; (Z=$16, DekuFloating=$01, FallTimer=$FF, $4D=0) instead of dropping back to Z=0 and popping up.
; Returns Carry SET when Deku hover began (caller exits), Carry CLEAR for Moosh/other forms.
DekuLaunch_TryApexHover:
{
  LDA.w !CurrentMask : CMP.b #$01 : BNE .not_deku
    LDA.b #$0B : STA.w $031D
    LDA.b #$01 : STA.w $0324
    STA.b DekuFloating
    LDA.b #!DekuFlight_HoverTime : STA.b FallTimer
    LDA.b #!DekuFlight_HoverZ : STA.b $24
    STZ.b $25
    STZ.b $2C
    STZ.b $4D
    STZ.b $29
    STZ.w $0362
    STZ.w $0363
    STZ.w $0364
    STZ.w $031C
    LDA.b #$13 : STA.b $3D
    SEC
    RTL
  .not_deku
  CLC
  RTL
}

; TileBehavior_DeepWater ($07DCB6) hook — M=16, X=16, DBR=$07.
; While hovering ($5D == #$0A and DekuFloating != 0), suppress Deep Water flag ($0341)
; so Deku Link glides smoothly over deep water (OW, SW, and Dungeons) without mid-air
; splash/drown/forced-swim. Resumes normal water behavior immediately on landing.
DekuHover_TileBehavior_DeepWater:
{
  LDA.b $5D : AND.w #$00FF : CMP.w #$000A : BNE .chk_water_hop
  LDA.b DekuFloating : AND.w #$00FF : BNE .skip
  .chk_water_hop
if defined("FORM_ABILITIES_DEFINED")
  JSR DekuWater_AtSwimStair : BCS .vanilla
  JSL DekuWater_CheckHopSuppress|$800000 : BCS .skip
endif
  .vanilla
  LDA.b $0A
  TSB.w $0341
  .skip
  RTL
}

; Native swim stairs use a short upper-plane $08 strip before the floor
; resumes. Preserve the water-entry hop there: a Deku skip would carry the
; walker past the strip on the wrong plane. $BD is the actual tile offset
; from indoor TileDetect_Execute. A lower $0A ladder is within two rows
; of the first and second strip rows. Ordinary water keeps its five skips.
; Room $038 only. M16/X16 on entry and exit. C=1 for the swim-stair strip.
DekuWater_AtSwimStair:
{
  LDA.b $A0 : CMP.w #$0038 : BNE .ordinary
  SEP #$20
  LDA.w !CurrentMask : CMP.b #$01 : BNE .ordinary
  LDA.b $1B : BEQ .ordinary
  LDA.b $EE : BNE .ordinary
  PHX
  LDX.b $BD
  LDA.l $7F3000,X : CMP.b #$08 : BNE .not_stair
  CPX.w #$0040 : BCC .south
  LDA.l $7F2FC0,X : CMP.b #$0A : BEQ .stair
  CPX.w #$0080 : BCC .south
  LDA.l $7F2F80,X : CMP.b #$0A : BEQ .stair
.south
  CPX.w #$0FC0 : BCS .not_stair
  LDA.l $7F3040,X : CMP.b #$0A : BEQ .stair
  CPX.w #$0F80 : BCS .not_stair
  LDA.l $7F3080,X : CMP.b #$0A : BEQ .stair
.not_stair
  PLX
.ordinary
  REP #$20 : CLC : RTS
.stair
  PLX
  REP #$20 : SEC : RTS
}

; TileBehavior_SpikeFloor ($07DDCF) hook — M=16, X=16, DBR=$07.
; While hovering ($5D == #$0A and DekuFloating != 0), return $0080 so BNE .no_damage
; is taken and hovering Link flies safely above ground spikes without taking floor damage.
DekuHover_TileBehavior_SpikeFloor:
{
  LDA.b $5D : AND.w #$00FF : CMP.w #$000A : BNE .vanilla
  LDA.b DekuFloating : AND.w #$00FF : BNE .skip
  .vanilla
  LDA.w $0403 : AND.w #$0080
  RTL
  .skip
  LDA.w #$0080
  RTL
}

; Called via JML from Link_LookupTileType_Fast ($07DC2A -> Bank $68) when TileType is $02, $1A, or $1B.
; Entry: M=8, X=8, A=TileType, DP $06/$07 = raw Map16 Tile8 word (preserved by Fast lookup).
; Exit:  M=8, X=8, A=$00 (passable air) when hovering ($5D == #$0A and DekuFloating != 0) over:
;          - Overworld water-bank shoreline Tile8s ($01C6..$01D5, TileType $02)
;          - Overworld top water-bank lip Tile8 ($01CE, TileType $1A/$1B on 0x31D)
;          - Deku Village ($A8/$A9) twilight bog shoreline Tile8 ($0142, TileType $02)
;        Else A unchanged (preserving original TileType).
DekuHover_FilterWaterEdge:
{
  CMP.b #$02 : BEQ .chk_02
  CMP.b #$1A : BEQ .chk_1a
  CMP.b #$1B : BNE .done
.chk_1a
  PHA
  LDA.b $5D : CMP.b #$0A : BNE .restore_a
  LDA.b DekuFloating : BEQ .restore_a
    LDA.b $07 : AND.b #$01 : BEQ .restore_a
    LDA.b $06 : CMP.b #$CE : BNE .restore_a
      PLA
      LDA.b #$00
      RTL
.chk_02
  LDA.b $5D : CMP.b #$0A : BNE .ret_02
  LDA.b DekuFloating : BEQ .ret_02
    LDA.b $07 : AND.b #$01 : BEQ .ret_02
    LDA.b $06 : CMP.b #$C6 : BCC .chk_dv_shore
                CMP.b #$D6 : BCS .chk_dv_shore
      LDA.b #$00
      RTL
  .chk_dv_shore
    CMP.b #$42 : BNE .ret_02
    LDA.b $1B : BNE .ret_02
    LDA.b $8A : AND.b #$FE : CMP.b #$A8 : BNE .ret_02
      LDA.b #$00
      RTL
.restore_a
  PLA
.done
  RTL
.ret_02
  LDA.b #$02
  RTL
}

; Sprite_5D..60 Roller ($058DF6) hook — M=8, X=8, DBR=$05.
; Replaces JSR Sprite_CheckDamageToAndFromLink_Bank05 : LDA.w SprTimerA, X (6 B).
; Skips ground-level Roller contact damage when Deku Link is hovering high
; ($5D == #$0A, DekuFloating != 0, Z >= #$0C) or burrowed inside a Deku Flower
; (!CurrentMask == #$01, $4B == #$0C), preserving full ground damage & clink.
DekuHover_RollerCheckDamage:
{
  LDA.b $5D : CMP.b #$0A : BNE .chk_burrow
  LDA.b DekuFloating : BEQ .chk_burrow
  LDA.b $24 : CMP.b #$0C : BCS .skip_damage
.chk_burrow
  LDA.w !CurrentMask : CMP.b #$01 : BNE .do_damage
  LDA.b $4B : CMP.b #$0C : BEQ .skip_damage
.do_damage
  JSL $06F2AA ; Sprite_CheckDamageFromLink_long
  JSL $06F121 ; Sprite_CheckDamageToLink_long
.skip_damage
  LDA.w SprTimerA, X
  RTL
}

print "End of Masks/deku_mask.asm        ", pc
assert pc() >= $358000 && pc() <= $35F800, "Deku mask reached the Booki/Pols Voice sprite slot in bank $35"

; =========================================================

org $07A64B           ; formerly Quake
LinkItem_DekuMask:
{
  ; Don't use magic unless deku form
  LDA.w $02B2 : CMP.b #$01 : BNE .continue
    ; Don't shoot while transform is active
    LDA.w $0C4E : BNE .continue
      JSR Link_CheckNewY_ButtonPress : BCC .continue
        LDA $3A : AND.b #$BF : STA $3A
        ; Launching from a Deku Flower ($71 != 0) is FREE (0 MP, prevents far-side
        ; island softlocks & matches Majora's Mask). Bubble shots off-flower still cost MP.
        LDA.b $71 : BNE .do_deku_action
          LDX.b #$02
          JSR LinkItem_EvaluateMagicCost : BCC .return
        .do_deku_action
        JSL DekuLink_ShootBubbleOrStartHover
        JSL DekuLaunch_EnsureLaunchWings
        RTS

  .continue
  ; Don't transform while shooting
  LDA.w $0C52 : CMP.b #$0E : BEQ .return
    LDA.b #$01
    JSL Link_TransformMask
  .return
  RTS
}

assert pc() <= $07A6BE

; =========================================================

Link_HandleChangeInZVelocity = $078926
Link_HandleChangeInZVelocity_preset =  $078932

PlaySFX_Set2 = $078028
PlaySFX_Set3 = $07802F

org $07A6BE ; @hook module=Masks
LinkState_UsingQuake:
{
  .anim_step
    db $00, $01, $02, $03
    db $00, $01, $02, $03
    db $10, $10, $00, $00 ; 16

  .anim_timer
    db   5,   5,   5,   5
    db   5,   5,   5,   5
    db   5,   5,   5,  19

  ; The Link state vector at $078055 still points at the vanilla entry.
  assert pc() == $07A6D6, "LinkState_UsingQuake entry moved off $07A6D6"
  JSR $F514 ; CacheCameraPropertiesIfOutdoors

if defined("FORM_ABILITIES_DEFINED")
  LDA.w !CurrentMask : CMP.b #$07 : BNE .deku_quake
    JSL Moosh_AirStateTick|$800000
    RTS
  .deku_quake
endif

  STZ.b $27 : STZ.b $28 ; Reset recoil X and Y
  JSL DekuLaunch_EnsureLaunchWings

  ; SPIN STEP CHECK
  LDA.w LinkSpinStep : CMP.b #$0A : BNE .not_ascending
    LDA.w $0362 : STA.b $29
    LDA.w $0363 : STA.w $02C7
    LDA.w $0364 : STA.b $24

    LDA.b #$02 : STA.b $00 : STA.b $4D

    JSR Link_HandleChangeInZVelocity_preset
    JSL LinkHop_FindArbitraryLandingSpot

    ; Link recoil Z value, hop Z value
    LDA.b LinkRecoilZ : STA.w $0362
    LDA.w $02C7 : STA.w $0363

    ; Z Position of Link
    LDA.b $24 : STA.w $0364 : BMI .still_ascending

      ; End of ASCEND -------------------------------------
      LDA.b LinkRecoilZ : BPL .done_ascending
        JSL DekuLaunch_TryApexHover : BCS .exit

      .done_ascending
        STZ.w $031C : BRA .exit
      ; ---------------------------------------------------

  .not_ascending
    DEC.b $3D : BPL .special

    .still_ascending
    INC.w LinkSpinStep
    LDX.w LinkSpinStep
    JSL DekuLaunch_CheckSwishSfx : BCC .skip_swish_sfx
      PHX : LDA.b #$23 : JSR PlaySFX_Set3 : PLX
    .skip_swish_sfx
    CPX.b #$0C : BNE .dont_reset_step
      LDA.b #$0B : STA.w LinkSpinStep
      TAX
    .dont_reset_step
    LDA.w .anim_timer,X : STA.b $3D
    LDA.w .anim_step,X : STA.w $031C

    LDA.w $0324 : BNE .special ; Prevent repeat spellcast check
    CPX.b #$0B : BNE .special ; Animation step check
      JSL DekuLaunch_StartHover

  .exit
  RTS

  .special
  LDA.b DekuFloating : BEQ +
  CMP.b #$02 : BEQ +
    JSL DekuLink_HoverBasedOnInput
  +
  RTS
}

assert pc() <= $07A779

; LinkHop_FindArbitraryLandingSpot
; Allow LinkState 0x0A to use velocity
; Previously would skip velocity for LinkState 0x0A
org $07E38B
  LDA.b $5D : CMP.b #$09

; Hover bypass over Deep Water (OW/SW/Dungeons) and Spike Floors
org $07DCB6 ; @hook module=Masks name=DekuHover_TileBehavior_DeepWater kind=jsl target=DekuHover_TileBehavior_DeepWater expected_m=16 expected_x=16 protected_size=6
  assert read4($07DCB6) == $410C0AA5 && read2($07DCBA) == $6003, "Expected TileBehavior_DeepWater at $07DCB6"
  JSL DekuHover_TileBehavior_DeepWater
  NOP
  RTS
assert pc() == $07DCBC

org $07DDCF ; @hook module=Masks name=DekuHover_TileBehavior_SpikeFloor kind=jsl target=DekuHover_TileBehavior_SpikeFloor expected_m=16 expected_x=16 protected_size=6
  assert read4($07DDCF) == $290403AD && read2($07DDD3) == $0080, "Expected TileBehavior_SpikeFloor $0403 mask at $07DDCF"
  JSL DekuHover_TileBehavior_SpikeFloor
  NOP #2
assert pc() == $07DDD5

org $058DF6 ; @hook module=Masks name=DekuHover_RollerCheckDamage kind=jsl target=DekuHover_RollerCheckDamage expected_m=8 expected_x=8 protected_size=6
  assert read4($058DF6) == $BDAB9320 && read2($058DFA) == $0DF0, "Expected Roller damage+timer at $058DF6"
  JSL DekuHover_RollerCheckDamage
  NOP #2
assert pc() == $058DFC

; ==============================================================================
; Lost Woods Warning Squirrel (Sprite $5A on Light World OW $29)
;
; Narrative & Progression Scope:
;   - Lens of Truth is found at B08 (post-D2), whereas Lost Woods ($29) is
;     visited before D1. Instead of a Lens wisp on $29, a stationary woodland
;     Squirrel perched at the $29 <-> $2A entrance clearing warns Link in a
;     Link's Awakening Mysterious Woods tone that the shifting mist loops back
;     unless he pays close attention to landmarks / path discipline.
;   - Strictly scoped to Outdoors ($1B == 0) in Area $29; every other screen
;     runs the exact vanilla Sprite $5A prep and main instructions untouched.
;
; Architecture:
;   - HOOKS:    $068ED2 (Prep) and $059468 (Main), JML + NOP (5 bytes each).
;   - GFX:      Sheet $42 (3bpp Squirrel, gfx $B5) loaded into Sprite Slot 0
;               ($7F0000 -> VRAM $5000, OAM Page 1) via vanilla $00E772 /
;               $00DFB8 / $00DEFF, strictly capped at UPINCSTEP == 4 -> $10 so
;               Slots 1..3 ($BC/$7F/$84) are never touched.
;   - PALETTE:  OBJ Pal 0 low half ($0102..$010E / $7EC602..$7EC60E, free on
;               OW $29) synced with warm chestnut/gold squirrel colors through
;               LoadDayNightPaletteEffect for outdoor day/night tinting.
;   - DIALOGUE: Expanded message $0299 (approved 2026-12-07, Option A).
; ==============================================================================

!LwSq_MsgId        = $0299 ; Lost Woods Warning Squirrel (approved 2026-12-07, Option A)
!LwSq_Area         = $29
!LwSq_SpriteSheet  = $42   ; Squirrel 3bpp sprite sheet ($B5 in Yaze numbering)
!LwSq_Bank00RTL    = $00E33A ; Vanilla RTL in Bank $00 for RTS->RTL trampolines
!LwSq_ChirpSfx     = $17   ; SFX3.17 (crisp woodland rodent squeak/chirp)

pushpc
org $068ED2 ; @hook module=Sprites name=SpritePrep_LostWoodsSquirrel kind=jml target=LostWoodsSquirrel_Prep
  assert read4($068ED2) == $A9EAD120 && read1($068ED6) == $10, "Vanilla Squirrel prep hook moved"
  JML LostWoodsSquirrel_Prep : NOP

org $059468 ; @hook module=Sprites name=Sprite_5A_LostWoodsSquirrel kind=jml target=LostWoodsSquirrel_Main
  assert read4($059468) == $D00E00BD && read1($05946C) == $41, "Vanilla Squirrel main hook moved"
  JML LostWoodsSquirrel_Main : NOP

assert GlaciaWitches_Bank6DEnd <= $6DF800, "GlaciaWitches overlapped LostWoodsSquirrel ($6DF800)"
org $6DF800 ; @manifest-org-bank=$6D
LostWoodsSquirrel_Bank6DStart:

; Entry from $068ED2: M=8, X=8, DBR=$06, X=sprite slot.
LostWoodsSquirrel_Prep:
{
  LDA.b INDOORS : BNE .vanilla
  LDA.b OWSCR : CMP.b #!LwSq_Area : BEQ .lw_prep
.vanilla:
  JSL Sprite_IsToRightOfPlayer
  LDA.b #$10
  JML $068ED7

.lw_prep:
  PHB : LDA.b #$00 : PHA : PLB
  ; Harmless + 2 OAM slots (tile 0 = squirrel, tile 1 = grounded shadow)
  LDA.b #$81 : STA.w $0E40, X
  ; Impervious to all weapons, manual shadow via Sprite_DrawShadow
  LDA.b #$40 : STA.w $0E60, X
  LDA.w $0CAA, X : ORA.b #$56 : STA.w $0CAA, X
  ; Centered talk hitbox $0A (offset -8,-8; 32x40) so Link can talk from any
  ; adjacent tile even during the Squirrel's 6px hop arc.
  LDA.w $0F60, X : AND.b #$E0 : ORA.b #$0A : STA.w $0F60, X

  STZ.w $0D50, X             ; Stationary horizontal velocity
  STZ.w $0D40, X             ; Stationary vertical velocity
  STZ.w SprHeight, X
  STZ.w SprMiscA, X          ; Hop curve cursor (0 = grounded)
  STZ.w SprMiscC, X          ; Queued extra hops
  STZ.w SprMiscD, X          ; Bit 0 = greeted on first approach
  LDA.b #$40 : STA.w SprTimerA, X ; Idle hop cadence

  JSL Sprite_IsToRightOfPlayer
  ; Raw tile faces left: set H-flip ($40) when Link is to the right (Y == 0).
  LDA.b #$21
  CPY.b #$00 : BNE +
    ORA.b #$40
  +
  STA.w $0F50, X
  PLB
  JML $068EEF
}

; Entry from $059468: M=8, X=8, DBR=$05, X=sprite slot.
LostWoodsSquirrel_Main:
{
  LDA.b INDOORS : BNE .vanilla
  LDA.b OWSCR : CMP.b #!LwSq_Area : BEQ .lw_main
.vanilla:
  LDA.w $0E00, X : BNE .v_rts
  JML $05946D
.v_rts:
  JML $0594AE

.lw_main:
  PHB : LDA.b #$00 : PHA : PLB
  JSR LwSquirrel_EnsureSlot0Gfx
  JSR LwSquirrel_SyncPal

  JSL Sprite_CheckActive : BCC .render_only
    JSR LwSquirrel_FacePlayer
    JSR LwSquirrel_UpdateHop
    JSR LwSquirrel_CheckApproach
    ; Solid 12x14 body barrier ($00) while preserving $0F60=$0A talk hitbox so
    ; walking into the Squirrel from any side stops Link inside the talk band.
    JSL Sprite_PlayerCantPassThrough

    ; Point expanded msg $0299 at Bank $6D text (preserves Bank $2F headroom).
    REP #$20
    LDA.w #LwSquirrel_Msg299 : STA.l $7F71C0+(!LwSq_MsgId*3)
    SEP #$20
    LDA.b #LwSquirrel_Msg299>>16 : STA.l $7F71C2+(!LwSq_MsgId*3)

    LDY.b #!LwSq_MsgId>>8
    LDA.b #!LwSq_MsgId&$FF
    JSL Sprite_ShowSolicitedMessageIfPlayerFacing : BCC .render_only
      LDA.b #$01 : STA.w SprMiscA, X : STA.w SprMiscC, X
      LDA.b #!LwSq_ChirpSfx : JSL Sound_SetSfx3PanLong

.render_only:
  JSR LwSquirrel_Draw
  PLB
  JML $0594AE
}

; Keep OAM facing Link cleanly without sliding off its perch.
LwSquirrel_FacePlayer:
{
  JSL Sprite_IsToRightOfPlayer
  LDA.w $0F50, X : AND.b #$BF
  CPY.b #$00 : BNE +
    ORA.b #$40
  +
  STA.w $0F50, X
  RTS
}

; Parabolic Z-hop arc (0 -> 6 px -> 0) for idle fidgets and approach chirps.
LwSquirrel_UpdateHop:
{
  LDA.w SprMiscA, X : BEQ .idle_wait
    DEC A
    PHX
    TAX
    LDA.l LwSquirrel_HopCurve, X
    PLX
    STA.w SprHeight, X
    LDA.w SprMiscA, X : INC A
    CMP.b #$0D : BCC .store_cursor
      STZ.w SprHeight, X
      STZ.w SprMiscA, X
      LDA.w SprMiscC, X : BEQ .idle_reset
        DEC A : STA.w SprMiscC, X
        LDA.b #$01 : STA.w SprMiscA, X
        LDA.b #!LwSq_ChirpSfx : JSL Sound_SetSfx3PanLong
        RTS
    .idle_reset:
      LDA.b #$68 : STA.w SprTimerA, X
      RTS
  .store_cursor:
    STA.w SprMiscA, X
    RTS

.idle_wait:
  STZ.w SprHeight, X
  LDA.w SprTimerA, X : BNE .done
    LDA.b #$01 : STA.w SprMiscA, X
.done:
  RTS
}

; First-approach welcome: double-hop + chirp once when Link enters ~48 px.
LwSquirrel_CheckApproach:
{
  LDA.w SprMiscD, X : BNE .done
  SEC : LDA.b $22 : SBC.w $0D10, X : STA.b $00
  LDA.b $23 : SBC.w $0D30, X
  BEQ .dx_pos
  CMP.b #$FF : BNE .done
  LDA.b $00 : CMP.b #$D0 : BCC .done
  BRA .check_dy
.dx_pos:
  LDA.b $00 : CMP.b #$30 : BCS .done

.check_dy:
  SEC : LDA.b $20 : SBC.w $0D00, X : STA.b $00
  LDA.b $21 : SBC.w $0D20, X
  BEQ .dy_pos
  CMP.b #$FF : BNE .done
  LDA.b $00 : CMP.b #$D0 : BCC .done
  BRA .trigger
.dy_pos:
  LDA.b $00 : CMP.b #$30 : BCS .done

.trigger:
  LDA.b #$01 : STA.w SprMiscD, X
  STA.w SprMiscA, X
  STA.w SprMiscC, X
  LDA.b #!LwSq_ChirpSfx : JSL Sound_SetSfx3PanLong
.done:
  RTS
}

; Stream 3bpp sheet $42 (gfx $B5) into Sprite Slot 0 ($7F0000 -> VRAM $5000).
; Stops UPINCSTEP at 4 -> $10 immediately so Slots 1..3 ($04..$0F) stay untouched.
LwSquirrel_EnsureSlot0Gfx:
{
  LDA.l LASTSPRSET0 : CMP.b #!LwSq_SpriteSheet : BEQ .check_step
  ; Wait until steady gameplay and any in-flight NMI DMA / room upload complete.
  LDA.b $11 : BNE .done
  LDA.b $19 : ORA.b $16 : ORA.b $14 : BNE .done
  ; Allow upload start both from fresh OW load (UPINCSTEP == 0) and after
  ; an earlier incremental upload completed (UPINCSTEP >= $10).
  LDA.w UPINCSTEP : BEQ .start_upload
  CMP.b #$10 : BCC .done
.start_upload:

  PHB : PHX : PHY
  LDA.b #$00 : PHA : PLB
  LDA.b #!LwSq_SpriteSheet : STA.l LASTSPRSET0
  STZ.w UPINCSTEP

  ; 1. Decompress 3bpp sprite sheet $42 -> $7E7800 (set $00..$02 dest ptr!)
  STZ.b $00
  LDA.b #$78 : STA.b $01
  LDA.b #$7E : STA.b $02
  PHK : PER .ret_e772-1
  PEA.w !LwSq_Bank00RTL-1
  LDY.b #!LwSq_SpriteSheet
  JML $00E772
.ret_e772:
  SEP #$30

  ; 2. Expand 64 tiles (1,536 B) from $7E7800 -> $7F0000 (plane 3 = 0)
  LDA.b #$7E : STA.b $02 : STA.b $05
  REP #$30
  PHK : PER .ret_dfb8-1
  PEA.w !LwSq_Bank00RTL-1
  LDA.w #$7800
  LDX.w #$0000
  LDY.w #$0040
  JML $00DFB8
.ret_dfb8:
  SEP #$30
  PLY : PLX : PLB

.check_step:
  LDA.w UPINCSTEP : CMP.b #$04 : BEQ .clamp_done
  BCS .done
  LDA.b $19 : ORA.b $16 : ORA.b $14 : BNE .done
  PHX : JSL $00DEFF : PLX
  LDA.w UPINCSTEP : CMP.b #$04 : BNE .done
.clamp_done:
  LDA.b #$10 : STA.w UPINCSTEP
.done:
  RTS
}

; Populate OBJ Pal 0 low half ($0102..$010E) with warm Squirrel tones
; routed through LoadDayNightPaletteEffect, skipping GBC Link Mask mode ($06).
LwSquirrel_SyncPal:
{
  LDA.w $02B2 : CMP.b #$06 : BEQ .done
  LDA.b $10 : CMP.b #$09 : BNE .done
  LDA.l $7EC005 : ORA.l $7EC007 : BNE .done

  LDA.b OWSCR : CMP.l LwSquirrel_PalArea : BNE .sync
  LDA.l TimeState.Hours : CMP.l LwSquirrel_PalHour : BNE .sync
  LDA.l $7F5F47 : BNE .chk_buf
  REP #$20
  LDA.l PAL_SPRA+$0E : CMP.l LwSquirrel_PalC7
  SEP #$20
  BNE .sync
  BRA .done
.chk_buf:
  REP #$20
  LDA.l $7EC40E : CMP.l LwSquirrel_PalC7 ; PALB_SPRA+$0E (base ToD color under active Rain/Canopy dim)
  SEP #$20
  BNE .sync
.done:
  RTS

.sync:
  PHP : PHB : PHX : PHY
  SEP #$30
  LDA.b #$00 : PHA : PLB
  REP #$30
  LDY.w #$000C
.pal_loop:
  PHY
  TYX
  LDA.l LwSquirrel_Palette, X
  PHA
  TXA : CLC : ADC.w #$0102 : TAX
  PLA
  JSL LoadDayNightPaletteEffect
  REP #$30
  PLX
  STA.l PAL_SPRA+2, X
  TXY
  DEY : DEY : BPL .pal_loop

  LDA.l PAL_SPRA+$0E : STA.l LwSquirrel_PalC7
  SEP #$30
  LDA.b OWSCR : STA.l LwSquirrel_PalArea
  LDA.l TimeState.Hours : STA.l LwSquirrel_PalHour
  INC.b UpdPalFlag
  PLY : PLX : PLB : PLP
  RTS
}

LwSquirrel_Draw:
{
  LDA.l LASTSPRSET0 : CMP.b #!LwSq_SpriteSheet : BNE .done
  LDA.w UPINCSTEP : CMP.b #$04 : BCC .done
  LDA.b $19 : BEQ .check_screen
.done:
  RTS
.check_screen:
  JSL Sprite_PrepOamCoord : BCC .on_screen
  RTS
.on_screen:
  LDA.b #$08 : JSL Sprite_OAM_AllocateDeferToPlayer

  ; Compute screen X/Y for slot 0 without clobbering $02/$03 (ground shadow Y).
  REP #$20
  LDA.w SprHeight, X : AND.w #$00FF : STA.b $0C
  LDA.b $02 : SEC : SBC.b $0C
  STA.b $0E
  CLC : ADC.w #$0010 : CMP.w #$0100
  SEP #$20
  BCC .y_ok
    LDA.b #$F0 : STA.b $0E
  .y_ok:
  LDY.b #$00
  LDA.b $00 : STA ($90), Y     ; X
  INY
  LDA.b $0E : STA ($90), Y     ; Y - SprHeight
  LDA.w SprHeight, X : CMP.b #$04
  LDA.b #$05                   ; Idle sitting Squirrel
  BCC +
    LDA.b #$21                 ; Hopping Squirrel
  +
  INY
  STA ($90), Y                 ; CHR ($05 or $21)
  INY
  LDA.w $0F50, X : AND.b #$40 : ORA.b #$21
  STA ($90), Y                 ; Attr: Pri 2, OBJ Pal 0, Page 1 ($5000)

  ; 16x16 OAM extended size bit ($02) + X high bit ($01)
  LDY.b #$00
  LDA.b $01 : AND.b #$01 : ORA.b #$02
  STA ($92), Y

  ; Grounded shadow in slot 1 ($0E40 & $1F == 1) at Priority 2 ($20).
  LDA.b $05 : PHA
  AND.b #$CF : ORA.b #$20 : STA.b $05
  JSL Sprite_DrawShadow
  PLA : STA.b $05
  RTS
}

LwSquirrel_HopCurve:
  db $00, $02, $04, $05, $06, $06, $05, $04, $03, $02, $01, $00

; Warm chestnut/amber Squirrel palette for OBJ Pal 0 colors 1..7 ($0102..$010E)
LwSquirrel_Palette:
  dw $7FFF ; 1: Eye white (#ffffff)
  dw $363E ; 2: Nose / inner ear highlight (#f68b6a)
  dw $1636 ; 3: Tan belly shadow (#b48b29)
  dw $3B1D ; 4: Cream belly highlight (#eec573)
  dw $14A5 ; 5: Dark charcoal outline (#292929)
  dw $02BF ; 6: Golden amber fur highlight (#ffac00)
  dw $1199 ; 7: Rich chestnut squirrel fur (#cd6220)

; Approved Option A Lost Woods Squirrel dialogue ($0299, scawful 2026-12-07; mirrors Core/messages.org ** 299):
; [S:02]Chitter! Careful, stranger![2]These woods twist on anyone[3]who wanders blindly in mist.[K][V]One wrong turn loops you[V]back! Listen close and mind[V]the signs along the path.
LwSquirrel_Msg299:
  db $7A, $02, $02, $21, $22, $2D, $2D, $1E, $2B, $3E, $59, $02, $1A, $2B, $1E, $1F
  db $2E, $25, $42, $59, $2C, $2D, $2B, $1A, $27, $20, $1E, $2B, $3E, $75, $13, $21
  db $1E, $2C, $1E, $59, $30, $28, $28, $1D, $2C, $59, $2D, $30, $22, $2C, $2D, $59
  db $28, $27, $59, $1A, $27, $32, $28, $27, $1E, $76, $30, $21, $28, $59, $30, $1A
  db $27, $1D, $1E, $2B, $2C, $59, $1B, $25, $22, $27, $1D, $25, $32, $59, $22, $27
  db $59, $26, $22, $2C, $2D, $41, $7E, $73, $0E, $27, $1E, $59, $30, $2B, $28, $27
  db $20, $59, $2D, $2E, $2B, $27, $59, $25, $28, $28, $29, $2C, $59, $32, $28, $2E
  db $73, $1B, $1A, $1C, $24, $3E, $59, $0B, $22, $2C, $2D, $1E, $27, $59, $1C, $25
  db $28, $2C, $1E, $59, $1A, $27, $1D, $59, $26, $22, $27, $1D, $73, $2D, $21, $1E
  db $59, $2C, $22, $20, $27, $2C, $59, $1A, $25, $28, $27, $20, $59, $2D, $21, $1E
  db $59, $29, $1A, $2D, $21, $41, $7F

LostWoodsSquirrel_Bank6DEnd:
assert pc() <= $6DFC00, "Lost Woods squirrel overlapped Blade Brothers lessons"
pullpc

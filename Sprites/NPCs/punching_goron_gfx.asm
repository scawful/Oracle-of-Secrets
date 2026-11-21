; ==============================================================================
; Sprites/NPCs/punching_goron_gfx.asm — Minish Cap Punching Goron ($F2 Subtype 2)
; ==============================================================================
; Bank-neutral helper, OAM renderer, 7-stage NMI VRAM streamer, and 4BPP art
; (Data/graphics/npcs/punching_goron.4bpp, 1,792 bytes = 14 x 16x16 blocks).
; Included in Bank $32 before gbc_tingle_gfx.asm so !PUNCH_GORON_NMI_UPLOAD is
; defined for the zero-Bank-$2B NMI tail-call chain.
;
; Dispatched from Sprites/NPCs/goron.asm ($F2) ONLY when SprSubtype,X == #$02
; (leaving existing OW $36 Rock Meat guard, D6 Room $0D7 Bombchu Goron, and
; all Eon Abyss $55/$57/$5E Gorons 100% untouched).
;
; Animation cycle (58 frames):
;   00..19 (20f): Frame 0 = Ready stance ($C0/$C2/$C4/$C6 — workspace match)
;   20..33 (14f): Frame 1 = Wide wind-up ($C8/$CA/$CC/$CE)
;   34..45 (12f): Frame 2 = Mega smash + golden sparks & boulders ($E0/$E2/$E4/$E6)
;   46..57 (12f): Frame 3 = Follow-through + floating rock dust ($E8 -> $EA)
;
; VRAM: Page 1 Slot 3 ($5C00-$5EBF / $5D00-$5FBF, CHR $C0-$CE, $E0-$EA),
; leaving NightPoe ($EC/$EE) and Kalyxo Goron Slot 2 ($85) 100% untouched.
; Palette: Universal LW SP4 (OAM attr $29 — zero CGRAM writes needed).
; ==============================================================================

!PUNCH_GORON_NMI_UPLOAD = 1

PunchGoron_CodeStart:

; ------------------------------------------------------------------------------
; Shared Bank $32 area-key helper (used by PunchGoron, GbcTingle, GreatFairy).
; Out: A = area ($8A) outdoors or room low ($A0) indoors;
;      Y = $00 outdoors or ($80 | ($A1 & $01)) indoors. Preserves X.
; ------------------------------------------------------------------------------
WorkspaceNpc_GetAreaKey:
{
  LDA.b $1B : BNE .indoors
    LDA.b $8A
    LDY.b #$00
    RTS
.indoors
  LDA.b $A1 : AND.b #$01 : ORA.b #$80 : TAY
  LDA.b $A0
  RTS
}

; ------------------------------------------------------------------------------
; Shared Bank $32 true 9-bit SNES OAM emitter (supports 16x16 and 8x8 tiles).
; In:  Y     = OAM buffer byte offset (0, 4, 8, ...); preserved/advanced +4 by caller
;      $08/9 = 16-bit signed screen X
;      $0A/B = 16-bit signed screen Y
;      $0C   = OAM high-table size bit ($02 = 16x16, $00 = 8x8)
;      $0D   = OAM property byte (VHOOPPPN)
;      $0E   = OAM tile CHR byte
; Out: Y advanced by 4; preserves X.
; ------------------------------------------------------------------------------
WorkspaceNpc_EmitOam:
{
  LDA.b $09 : BEQ .x_pos
  CMP.b #$FF : BNE .hide_tile
  ; Negative X clip: >= -15 ($F1) for 16x16, >= -7 ($F9) for 8x8
  LDA.b $0C : BNE .clip16
    LDA.b $08 : CMP.b #$F9 : BCC .hide_tile
    BRA .x_neg_ok
.clip16
  LDA.b $08 : CMP.b #$F1 : BCC .hide_tile
.x_neg_ok
  STA.b ($90), Y
  LDA.b $0C : ORA.b #$01 : STA.b $0F
  BRA .check_y
.x_pos
  LDA.b $08 : STA.b ($90), Y
  LDA.b $0C : STA.b $0F
.check_y
  INY
  LDA.b $0B : BNE .hide_y
  LDA.b $0A : CMP.b #$E0 : BCS .hide_y
  STA.b ($90), Y
  BRA .write_chr
.hide_tile
  LDA.b #$00 : STA.b ($90), Y
  INY
.hide_y
  LDA.b #$F0 : STA.b ($90), Y
  STZ.b $0F
.write_chr
  INY
  LDA.b $0E : STA.b ($90), Y
  INY
  LDA.b $0D : STA.b ($90), Y
  PHY
  TYA : LSR #2 : TAY
  LDA.b $0F : STA.b ($92), Y
  PLY
  INY
  RTS
}

; ------------------------------------------------------------------------------
; Ensure PunchGoron 4BPP VRAM upload is armed for the current area/room.
; Preserves A, X, Y, P, DBR.
; ------------------------------------------------------------------------------
PunchGoron_EnsureVram:
{
  PHP : PHA : PHY
  PHB : PHK : PLB
  SEP #$30

  LDA.l PunchGoron_VramState : BEQ .need
  JSR WorkspaceNpc_GetAreaKey
  CMP.l PunchGoron_LastArea : BNE .need
  TYA : CMP.l PunchGoron_LastInd : BNE .need
  BRA .done

.need
  JSR WorkspaceNpc_GetAreaKey
  STA.l PunchGoron_LastArea
  TYA : STA.l PunchGoron_LastInd
  LDA.b #$80 : STA.l PunchGoron_VramState

.done
  PLB : PLY : PLA : PLP
  RTL
}

; ------------------------------------------------------------------------------
; Step 58-frame punch rhythm in SprMiscA,X and derive visual frame SprFrame,X.
;   0..19 -> 0 (Ready), 20..33 -> 1 (Wind-Up), 34..45 -> 2 (Smash), 46..57 -> 3 (Dust)
; ------------------------------------------------------------------------------
PunchGoron_TickAnim:
{
  PHB : PHK : PLB
  LDA.w SprMiscA, X : INC A
  CMP.b #58 : BCC .no_wrap
    LDA.b #$00
.no_wrap
  STA.w SprMiscA, X

  CMP.b #20 : BCC .f0
  CMP.b #34 : BCC .f1
  CMP.b #46 : BCC .f2
    LDA.b #$03 : STA.w SprFrame, X
    PLB : RTL
.f0
  STZ.w SprFrame, X
  PLB : RTL
.f1
  LDA.b #$01 : STA.w SprFrame, X
  PLB : RTL
.f2
  LDA.b #$02 : STA.w SprFrame, X
  PLB : RTL
}

; ------------------------------------------------------------------------------
; Draw Minish Cap Punching Goron (2x2 16x16 body + optional floating rock dust).
; Universal LW SP4 ($29 = Prio 2 | Pal 4 | Page 1).
; ------------------------------------------------------------------------------
PunchGoron_Draw:
{
  PHB : PHK : PLB

  ; Gate until 7-stage NMI upload finishes (never flash uninitialized tiles).
  LDA.l PunchGoron_VramState : CMP.b #$01 : BNE .skip
  JSL Sprite_PrepOamCoord : BCC .on_screen
.skip
  PLB : RTL

.on_screen
  JSL Sprite_OAM_AllocateDeferToPlayer

  ; Screen base ($00/$01 = X, $02/$03 = Y) = SprWorld - Camera ($E2/$E8)
  LDA.w SprX, X : STA.b $00
  LDA.w SprXH, X : STA.b $01
  LDA.w SprY, X : STA.b $02
  LDA.w SprYH, X : STA.b $03
  REP #$20
  LDA.b $00 : SEC : SBC.b $E2 : STA.b $00
  LDA.b $02 : SEC : SBC.b $E8 : STA.b $02
  SEP #$20

  ; Select 4-tile base index: Frame 0->0, 1->4, 2->8, 3->0 (Ready + Dust overlay)
  LDA.w SprFrame, X : AND.b #$03 : TAY
  LDA.w .frame_base, Y : STA.b $06

  LDA.b #$02 : STA.b $0C ; 16x16 OAM size
  LDA.b #$29 : STA.b $0D ; Prio 2 | Universal LW SP4 ($08) | Page 1 ($01)

  PHX
  LDY.b #$00
  LDX.b #$00
.quad_loop
  PHX
  ; Compute X = $00 + quad_dx[X], Y = $02 + quad_dy[X]
  TXA : ASL A : TAX
  REP #$20
  LDA.b $00 : CLC : ADC.w .quad_dx, X : STA.b $08
  LDA.b $02 : CLC : ADC.w .quad_dy, X : STA.b $0A
  SEP #$20
  PLX
  PHX
  TXA : CLC : ADC.b $06 : TAX
  LDA.w .quad_chr, X : STA.b $0E
  PLX
  JSR WorkspaceNpc_EmitOam
  INX : CPX.b #$04 : BNE .quad_loop
  PLX

  ; Frame 3: emit rising rock-dust overlay ($E8 first 6f, $EA last 6f)
  LDA.w SprFrame, X : CMP.b #$03 : BNE .done
    LDA.w SprMiscA, X : CMP.b #52 : BCS .dust_b
      ; Dust A ($E8) at (x + 14, y - 14)
      REP #$20
      LDA.b $00 : CLC : ADC.w #$000E : STA.b $08
      LDA.b $02 : CLC : ADC.w #$FFF2 : STA.b $0A
      SEP #$20
      LDA.b #$E8 : STA.b $0E
      JSR WorkspaceNpc_EmitOam
      BRA .done
.dust_b
    ; Dust B ($EA) drifting up-right at (x + 18, y - 18)
    REP #$20
    LDA.b $00 : CLC : ADC.w #$0012 : STA.b $08
    LDA.b $02 : CLC : ADC.w #$FFEE : STA.b $0A
    SEP #$20
    LDA.b #$EA : STA.b $0E
    JSR WorkspaceNpc_EmitOam

.done
  PLB : RTL

.frame_base
  db 0, 4, 8, 0
.quad_dx
  dw -8, 8, -8, 8
.quad_dy
  dw -16, -16, 0, 0
.quad_chr
  db $C0, $C2, $C4, $C6 ; Frame 0 / 3: Ready
  db $C8, $CA, $CC, $CE ; Frame 1: Wide Wind-Up
  db $E0, $E2, $E4, $E6 ; Frame 2: Mega Smash + Sparks
}

; ------------------------------------------------------------------------------
; 7-Frame Staged NMI VRAM Streamer (tail of Bank $32 NMI chain; <= 256 B/frame).
; Entry: M=8, X=16, DBR=$00; DMA0=$1801, VMAIN=$80.
; Exit : A, X, Y, P, DBR preserved; $4304=$7E, $4302=$0ADC restored cleanly.
; ------------------------------------------------------------------------------
PunchGoron_NmiUpload:
{
  PHP : PHA
  LDA.l PunchGoron_VramState : BPL .fast_exit

  LDA.b $10 : CMP.b #$07 : BEQ .mod_ok
  CMP.b #$09 : BEQ .mod_ok
  CMP.b #$0B : BEQ .mod_ok
.fast_exit
  PLA : PLP
if defined("HYLIAN_GUARD_NMI_UPLOAD")
  JML HylianGuard_NmiUpload
elseif defined("WAYWARD_NPC_NMI_UPLOAD")
  JML WaywardNpc_NmiUpload
else
  RTL
endif

.mod_ok
  PHX : PHY
  LDA.b #PunchGoron_GfxStart>>16 : STA.w $4304

  LDA.l PunchGoron_VramState
  CMP.b #$81 : BEQ .stage2
  CMP.b #$82 : BEQ .stage3
  CMP.b #$83 : BNE + : JMP .stage4 : +
  CMP.b #$84 : BNE + : JMP .stage5 : +
  CMP.b #$85 : BNE + : JMP .stage6 : +
  CMP.b #$86 : BNE + : JMP .stage7 : +

  ; Stage 1 ($80 -> $81): Ready TL ($C0) + TR ($C2)
  LDX.w #$5C00 : LDY.w #PunchGoron_GfxStart+$0000 : JSR .dma_row
  LDX.w #$5D00 : LDY.w #PunchGoron_GfxStart+$0040 : JSR .dma_row
  LDX.w #$5C20 : LDY.w #PunchGoron_GfxStart+$0080 : JSR .dma_row
  LDX.w #$5D20 : LDY.w #PunchGoron_GfxStart+$00C0 : JSR .dma_row
  LDA.b #$81 : STA.l PunchGoron_VramState
  JMP .restore

.stage2
  ; Stage 2 ($81 -> $82): Ready BL ($C4) + BR ($C6)
  LDX.w #$5C40 : LDY.w #PunchGoron_GfxStart+$0100 : JSR .dma_row
  LDX.w #$5D40 : LDY.w #PunchGoron_GfxStart+$0140 : JSR .dma_row
  LDX.w #$5C60 : LDY.w #PunchGoron_GfxStart+$0180 : JSR .dma_row
  LDX.w #$5D60 : LDY.w #PunchGoron_GfxStart+$01C0 : JSR .dma_row
  LDA.b #$82 : STA.l PunchGoron_VramState
  JMP .restore

.stage3
  ; Stage 3 ($82 -> $83): Windup TL ($C8) + TR ($CA)
  LDX.w #$5C80 : LDY.w #PunchGoron_GfxStart+$0200 : JSR .dma_row
  LDX.w #$5D80 : LDY.w #PunchGoron_GfxStart+$0240 : JSR .dma_row
  LDX.w #$5CA0 : LDY.w #PunchGoron_GfxStart+$0280 : JSR .dma_row
  LDX.w #$5DA0 : LDY.w #PunchGoron_GfxStart+$02C0 : JSR .dma_row
  LDA.b #$83 : STA.l PunchGoron_VramState
  JMP .restore

.stage4
  ; Stage 4 ($83 -> $84): Windup BL ($CC) + BR ($CE)
  LDX.w #$5CC0 : LDY.w #PunchGoron_GfxStart+$0300 : JSR .dma_row
  LDX.w #$5DC0 : LDY.w #PunchGoron_GfxStart+$0340 : JSR .dma_row
  LDX.w #$5CE0 : LDY.w #PunchGoron_GfxStart+$0380 : JSR .dma_row
  LDX.w #$5DE0 : LDY.w #PunchGoron_GfxStart+$03C0 : JSR .dma_row
  LDA.b #$84 : STA.l PunchGoron_VramState
  JMP .restore

.stage5
  ; Stage 5 ($84 -> $85): Smash TL ($E0) + TR ($E2)
  LDX.w #$5E00 : LDY.w #PunchGoron_GfxStart+$0400 : JSR .dma_row
  LDX.w #$5F00 : LDY.w #PunchGoron_GfxStart+$0440 : JSR .dma_row
  LDX.w #$5E20 : LDY.w #PunchGoron_GfxStart+$0480 : JSR .dma_row
  LDX.w #$5F20 : LDY.w #PunchGoron_GfxStart+$04C0 : JSR .dma_row
  LDA.b #$85 : STA.l PunchGoron_VramState
  BRA .restore

.stage6
  ; Stage 6 ($85 -> $86): Smash BL ($E4) + BR ($E6)
  LDX.w #$5E40 : LDY.w #PunchGoron_GfxStart+$0500 : JSR .dma_row
  LDX.w #$5F40 : LDY.w #PunchGoron_GfxStart+$0540 : JSR .dma_row
  LDX.w #$5E60 : LDY.w #PunchGoron_GfxStart+$0580 : JSR .dma_row
  LDX.w #$5F60 : LDY.w #PunchGoron_GfxStart+$05C0 : JSR .dma_row
  LDA.b #$86 : STA.l PunchGoron_VramState
  BRA .restore

.stage7
  ; Stage 7 ($86 -> $01): Rock Dust A ($E8) + Dust B ($EA)
  LDX.w #$5E80 : LDY.w #PunchGoron_GfxStart+$0600 : JSR .dma_row
  LDX.w #$5F80 : LDY.w #PunchGoron_GfxStart+$0640 : JSR .dma_row
  LDX.w #$5EA0 : LDY.w #PunchGoron_GfxStart+$0680 : JSR .dma_row
  LDX.w #$5FA0 : LDY.w #PunchGoron_GfxStart+$06C0 : JSR .dma_row
  LDA.b #$01 : STA.l PunchGoron_VramState

.restore
  LDA.b #$7E : STA.w $4304
  REP #$20
  LDA.w $0ADC : STA.w $4302
  SEP #$20
  PLY : PLX : PLA : PLP
  RTL

.dma_row
  STX.w $2116
  STY.w $4302
  REP #$20
  LDA.w #$0040 : STA.w $4305
  SEP #$20
  LDA.b #$01 : STA.w $420B
  RTS
}

; 1,792 bytes = 14 x 16x16 blocks (Ready, Wind-Up, Smash+Sparks, Rock Dust A/B).
; Generated & verified by Scripts/Generate/build_punching_goron_art.py.
PunchGoron_GfxStart:
  incbin "Data/graphics/npcs/punching_goron.4bpp"
PunchGoron_GfxEnd:

assert PunchGoron_GfxEnd-PunchGoron_GfxStart == $0700, "PunchGoron GFX must be 1792 bytes (14 x 16x16)"
assert (PunchGoron_GfxStart>>16) == ((PunchGoron_GfxEnd-1)>>16), "PunchGoron DMA source crossed bank"

PunchGoron_CodeEnd:
print "Punching Goron bytes: ", dec(PunchGoron_CodeEnd-PunchGoron_CodeStart)

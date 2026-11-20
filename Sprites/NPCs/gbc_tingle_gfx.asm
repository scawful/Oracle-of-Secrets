; ==============================================================================
; Sprites/NPCs/gbc_tingle_gfx.asm — GBC World Tingle ($22, WORLDFLAG != 0)
; ==============================================================================
; Bank-neutral OAM renderer, 4-stage NMI VRAM streamer, and 4BPP art
; (Data/graphics/npcs/gbc_tingle.4bpp, 1,024 bytes = 8 x 16x16 blocks).
; Included in Bank $32 after punching_goron_gfx.asm and before great_fairy.asm
; so !GBC_TINGLE_NMI_UPLOAD is defined for the zero-Bank-$2B NMI tail-call chain.
;
; Dispatched from Sprites/NPCs/tingle.asm ($22) ONLY when WORLDFLAG != 0
; (Eon Abyss / GBC World), leaving Light World Tingle ($C9) 100% untouched.
;
; Visual features:
;   - Complete 5-pose GBC Oracle Tingle (Idle, Cheer, Side Walk 1/2, H-flip Right)
;     with full uncropped pointy hats (16x8 top pair + 16x16 body) in universal
;     DW SP4 ($29 normal / $69 H-flip).
;   - Floating Red Heart Balloon (16x16, CHR $E0) in universal SP1 ($23) with
;     smooth 16-step sinusoidal vertical bob above Tingle's head.
;   - Animated 4-frame pop sparkles ($E6/$E7/$F6/$F7, 8x8, DW SP4) when cheering
;     or talking (SprAction >= 3 or idle cheer beat).
;
; VRAM: Page 1 Slot 3 ($5C80-$5CFF/$5D80-$5DFF & $5E00-$5E7F/$5F00-$5F7F,
; CHR $C8-$CE, $E0-$E6), leaving NightPoe ($EC/$EE), Eon Goron ($80-$BF),
; and Eon River Zora ($40-$7F) 100% untouched.
; ==============================================================================

!GBC_TINGLE_NMI_UPLOAD = 1

GbcTingle_CodeStart:

; ------------------------------------------------------------------------------
; Ensure GBC Tingle 4BPP VRAM upload is armed for the current area/room.
; Preserves A, X, Y, P, DBR.
; ------------------------------------------------------------------------------
GbcTingle_EnsureVram:
{
  PHP : PHA : PHY
  PHB : PHK : PLB
  SEP #$30

  LDA.l GbcTingle_VramState : BEQ .need
  JSR WorkspaceNpc_GetAreaKey
  CMP.l GbcTingle_LastArea : BNE .need
  TYA : CMP.l GbcTingle_LastInd : BNE .need
  BRA .done

.need
  JSR WorkspaceNpc_GetAreaKey
  STA.l GbcTingle_LastArea
  TYA : STA.l GbcTingle_LastInd
  LDA.b #$80 : STA.l GbcTingle_VramState

.done
  PLB : PLY : PLA : PLP
  RTL
}

; ------------------------------------------------------------------------------
; Draw GBC World Tingle: Red Heart Balloon (SP1) + Body (DW SP4) + Hat (2x 8x8)
; + Pop Sparkle (8x8 during cheer/dialogue).
; ------------------------------------------------------------------------------
GbcTingle_Draw:
{
  PHB : PHK : PLB

  ; Wait until 4-stage NMI upload finishes (never flash garbage tiles).
  LDA.l GbcTingle_VramState : CMP.b #$01 : BNE .skip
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

  ; Choose pose index in $06 (0=Idle, 1=Cheer, 2=Side1, 3=Side2) and prop in $07 ($29 or $69).
  ;   SprAction == 0 (Forward): Cheer for 16f out of every 64f, else Idle
  ;   SprAction == 1 (Right)  : H-flipped ($69) Side1/Side2 alternating every 16f
  ;   SprAction == 2 (Left)   : Normal ($29) Side1/Side2 alternating every 16f
  ;   SprAction >= 3 (Talking): Joyful Cheer ($01) with orbiting sparkles!
  LDA.b #$29 : STA.b $07 ; Default DW SP4 normal (Prio 2 | Pal 4 | Page 1)
  LDA.w SprAction, X
  BEQ .act_forward
  CMP.b #$01 : BEQ .act_right
  CMP.b #$02 : BEQ .act_left
    ; Talking / Map Prompt / Sales / SaidNo -> Cheer!
    LDA.b #$01 : STA.b $06
    BRA .pose_ready

.act_forward
  LDA.b $1A : AND.b #$30 : CMP.b #$30 : BNE .idle_pose
    LDA.b #$01 : STA.b $06
    BRA .pose_ready
.idle_pose
  STZ.b $06
  BRA .pose_ready

.act_right
  LDA.b #$69 : STA.b $07 ; H-flip DW SP4 for facing right
.act_left
  LDA.b $1A : AND.b #$10 : BEQ .side1
    LDA.b #$03 : STA.b $06
    BRA .pose_ready
.side1
  LDA.b #$02 : STA.b $06

.pose_ready
  ; --- Slot 0: Floating Red Heart Balloon (16x16, CHR $E0, Universal SP1 $23) ---
  ; Sinusoidal bob from $1A >> 2 (16-step smooth wave -2..+1 px), floating at (x+2, y-26+bob).
  LDA.b $1A : LSR #2 : AND.b #$0F : TAY
  LDA.w .balloon_bob, Y
  STA.b $04 : STZ.b $05
  BPL .bob_pos
    DEC.b $05
.bob_pos
  LDY.b #$00
  REP #$20
  LDA.b $00 : CLC : ADC.w #$0002 : STA.b $08
  LDA.b $02 : CLC : ADC.w #$FFE6 : CLC : ADC.b $04 : STA.b $0A ; y - 26 + bob
  SEP #$20
  LDA.b #$02 : STA.b $0C ; 16x16
  LDA.b #$23 : STA.b $0D ; Universal SP1 (Prio 2 | Pal 1 | Page 1)
  LDA.b #$E0 : STA.b $0E ; Red Heart Balloon
  JSR WorkspaceNpc_EmitOam

  ; --- Slot 1: Tingle Body Lower (16x16, DW SP4 $29/$69) at (x, y) ---
  REP #$20
  LDA.b $00 : STA.b $08
  LDA.b $02 : STA.b $0A
  SEP #$20
  LDA.b #$02 : STA.b $0C ; 16x16
  LDA.b $07 : STA.b $0D  ; DW SP4 normal or H-flip
  PHX : LDX.b $06
  LDA.w .body_chr, X : STA.b $0E
  PLX
  JSR WorkspaceNpc_EmitOam

  ; --- Slots 2 & 3: Tingle Hat Top (2 x 8x8 tiles at y-8, honoring H-flip!) ---
  LDA.b #$00 : STA.b $0C ; 8x8
  LDA.b $07 : STA.b $0D
  BIT.b #$40 : BNE .hat_flipped

  ; Normal (left half at x+0, right half at x+8)
  REP #$20
  LDA.b $00 : STA.b $08
  LDA.b $02 : CLC : ADC.w #$FFF8 : STA.b $0A ; y - 8
  SEP #$20
  PHX : LDX.b $06 : LDA.w .hat_l_chr, X : STA.b $0E : PLX
  JSR WorkspaceNpc_EmitOam

  REP #$20
  LDA.b $00 : CLC : ADC.w #$0008 : STA.b $08
  LDA.b $02 : CLC : ADC.w #$FFF8 : STA.b $0A
  SEP #$20
  PHX : LDX.b $06 : LDA.w .hat_r_chr, X : STA.b $0E : PLX
  JSR WorkspaceNpc_EmitOam
  BRA .check_sparkle

.hat_flipped
  ; H-flipped (right tile goes at x+0, left tile goes at x+8)
  REP #$20
  LDA.b $00 : STA.b $08
  LDA.b $02 : CLC : ADC.w #$FFF8 : STA.b $0A
  SEP #$20
  PHX : LDX.b $06 : LDA.w .hat_r_chr, X : STA.b $0E : PLX
  JSR WorkspaceNpc_EmitOam

  REP #$20
  LDA.b $00 : CLC : ADC.w #$0008 : STA.b $08
  LDA.b $02 : CLC : ADC.w #$FFF8 : STA.b $0A
  SEP #$20
  PHX : LDX.b $06 : LDA.w .hat_l_chr, X : STA.b $0E : PLX
  JSR WorkspaceNpc_EmitOam

.check_sparkle
  ; --- Slot 4: Animated Pop Sparkle (8x8, $E6/$E7/$F6/$F7) during Cheer! ---
  LDA.b $06 : CMP.b #$01 : BNE .done
    LDA.b $1A : LSR #2 : AND.b #$03 : PHX : TAX
    LDA.w .sparkle_chr, X : STA.b $0E
    LDA.w .sparkle_dx, X : STA.b $04
    LDA.w .sparkle_dy, X : STA.b $05
    PLX
    ; Sign-extend dx ($04 -> $08/$09) and dy ($05 -> $0A/$0B)
    LDA.b $04 : STZ.b $09 : BPL .sdx_pos : DEC.b $09 : .sdx_pos : STA.b $08
    LDA.b $05 : STZ.b $0B : BPL .sdy_pos : DEC.b $0B : .sdy_pos : STA.b $0A
    REP #$20
    LDA.b $00 : CLC : ADC.b $08 : STA.b $08
    LDA.b $02 : CLC : ADC.b $0A : STA.b $0A
    SEP #$20
    LDA.b #$00 : STA.b $0C ; 8x8
    LDA.b #$29 : STA.b $0D ; DW SP4 normal
    JSR WorkspaceNpc_EmitOam

.done
  PLB : RTL

.balloon_bob
  db 0, 0, $FF, $FF, $FE, $FE, $FE, $FF, $FF, 0, 0, 1, 1, 1, 0, 0
.body_chr
  db $C8, $CA, $CC, $CE
.hat_l_chr
  db $E2, $F2, $E4, $F4
.hat_r_chr
  db $E3, $F3, $E5, $F5
.sparkle_chr
  db $E6, $E7, $F6, $F7
.sparkle_dx
  db $FA, $12, $F8, $14 ; -6, +18, -8, +20
.sparkle_dy
  db $F6, $F2, $FE, $FA ; -10, -14, -2, -6
}

; ------------------------------------------------------------------------------
; 4-Frame Staged NMI VRAM Streamer — tail-called from GreatFairy_NmiUpload.
; Entry: M=8, X=16, DBR=$00; DMA0=$1801, VMAIN=$80. Peak DMA <= 256 B/frame.
; Exit : A, X, Y, P, DBR preserved; $4304=$7E, $4302=$0ADC restored cleanly.
; ------------------------------------------------------------------------------
GbcTingle_NmiUpload:
{
  PHP : PHA
  LDA.l GbcTingle_VramState : BPL .fast_exit

  LDA.b $10 : CMP.b #$07 : BEQ .mod_ok
  CMP.b #$09 : BEQ .mod_ok
  CMP.b #$0B : BEQ .mod_ok
.fast_exit
  PLA : PLP
  if defined("PUNCH_GORON_NMI_UPLOAD")
    JML PunchGoron_NmiUpload
  else
    RTL
  endif

.mod_ok
  PHX : PHY
  LDA.b #GbcTingle_GfxStart>>16 : STA.w $4304

  LDA.l GbcTingle_VramState
  CMP.b #$81 : BEQ .stage2
  CMP.b #$82 : BEQ .stage3
  CMP.b #$83 : BNE + : JMP .stage4 : +

  ; Stage 1 ($80 -> $81): Idle ($C8) + Cheer ($CA)
  LDX.w #$5C80 : LDY.w #GbcTingle_GfxStart+$0000 : JSR .dma_row
  LDX.w #$5D80 : LDY.w #GbcTingle_GfxStart+$0040 : JSR .dma_row
  LDX.w #$5CA0 : LDY.w #GbcTingle_GfxStart+$0080 : JSR .dma_row
  LDX.w #$5DA0 : LDY.w #GbcTingle_GfxStart+$00C0 : JSR .dma_row
  LDA.b #$81 : STA.l GbcTingle_VramState
  JMP .restore

.stage2
  ; Stage 2 ($81 -> $82): Side1 ($CC) + Side2 ($CE)
  LDX.w #$5CC0 : LDY.w #GbcTingle_GfxStart+$0100 : JSR .dma_row
  LDX.w #$5DC0 : LDY.w #GbcTingle_GfxStart+$0140 : JSR .dma_row
  LDX.w #$5CE0 : LDY.w #GbcTingle_GfxStart+$0180 : JSR .dma_row
  LDX.w #$5DE0 : LDY.w #GbcTingle_GfxStart+$01C0 : JSR .dma_row
  LDA.b #$82 : STA.l GbcTingle_VramState
  BRA .restore

.stage3
  ; Stage 3 ($82 -> $83): Red Heart Balloon ($E0) + Hats Idle/Cheer ($E2/$F2)
  LDX.w #$5E00 : LDY.w #GbcTingle_GfxStart+$0200 : JSR .dma_row
  LDX.w #$5F00 : LDY.w #GbcTingle_GfxStart+$0240 : JSR .dma_row
  LDX.w #$5E20 : LDY.w #GbcTingle_GfxStart+$0280 : JSR .dma_row
  LDX.w #$5F20 : LDY.w #GbcTingle_GfxStart+$02C0 : JSR .dma_row
  LDA.b #$83 : STA.l GbcTingle_VramState
  BRA .restore

.stage4
  ; Stage 4 ($83 -> $01): Hats Side1/Side2 ($E4/$F4) + 4x Pop Sparkles ($E6/$F6)
  LDX.w #$5E40 : LDY.w #GbcTingle_GfxStart+$0300 : JSR .dma_row
  LDX.w #$5F40 : LDY.w #GbcTingle_GfxStart+$0340 : JSR .dma_row
  LDX.w #$5E60 : LDY.w #GbcTingle_GfxStart+$0380 : JSR .dma_row
  LDX.w #$5F60 : LDY.w #GbcTingle_GfxStart+$03C0 : JSR .dma_row
  LDA.b #$01 : STA.l GbcTingle_VramState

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

; 1,024 bytes = 8 x 16x16 blocks (Idle, Cheer, Side1/2, Red Balloon, Hats, Sparkles).
; Generated & verified by Scripts/Generate/build_gbc_tingle_art.py.
GbcTingle_GfxStart:
  incbin "Data/graphics/npcs/gbc_tingle.4bpp"
GbcTingle_GfxEnd:

assert GbcTingle_GfxEnd-GbcTingle_GfxStart == $0400, "GbcTingle GFX must be 1024 bytes (8 x 16x16)"
assert (GbcTingle_GfxStart>>16) == ((GbcTingle_GfxEnd-1)>>16), "GbcTingle DMA source crossed bank"

GbcTingle_CodeEnd:
print "GBC Tingle bytes: ", dec(GbcTingle_CodeEnd-GbcTingle_CodeStart)

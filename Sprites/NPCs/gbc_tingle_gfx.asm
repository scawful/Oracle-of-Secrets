; ==============================================================================
; Sprites/NPCs/gbc_tingle_gfx.asm — GBC World Tingle ($22, WORLDFLAG != 0)
; ==============================================================================
; Bank-neutral OAM renderer backed by NATIVE 3BPP Global Sheet $FB (spr $88,
; Data/graphics/sprites/gFB_gbc_tingle.txt -> LZ2 compressed in Bank $47/$62
; via source_sprite_sheets.json). ZERO custom NMI streamer, ZERO raw 4BPP art!
;
; Dispatched from Sprites/NPCs/tingle.asm ($22) ONLY when WORLDFLAG != 0
; (Eon Abyss / GBC World), leaving Light World Tingle ($C9) 100% untouched.
;
; Visual features:
;   - Complete 5-pose GBC Oracle Tingle (Idle, Cheer, Side Walk 1/2, H-flip Right)
;     with full uncropped pointy hats (16x8 top pair + 16x16 body) in OBJ5 Low
;     aux3[$03] ($2B normal / $6B H-flip; leaves PALB_SPR5B Mirror Shield untouched).
;   - Floating Red Heart Balloon (16x16, CHR $E0) in universal DW SP1 ($23) with
;     smooth 16-step sinusoidal vertical bob above Tingle's head.
;   - Animated 4-frame pop sparkles ($E6/$E7/$F6/$F7, 8x8, OBJ5) when cheering
;     or talking (SprAction >= 3 or idle cheer beat).
;
; VRAM: Loaded into OBJ Page 1 Slot 3 ($5C00-$5FFF) via shared native 3BPP
; loader WorkspaceNpc_Ensure3bppSlot3 ($00E772 + $00DFB8 + $00DEFF).
; Leaves NightPoe ($EC/$EE) tiles blank in gFB.
; ==============================================================================

GbcTingle_CodeStart:

; ------------------------------------------------------------------------------
; Ensure GBC Tingle native 3BPP Sheet $FB (spr $88) + OBJ5 aux3[$03] are live.
; Preserves A, X, Y, P, DBR.
; ------------------------------------------------------------------------------
GbcTingle_EnsureVram:
{
  PHP : PHA : PHY
  PHB : PHK : PLB
  SEP #$30

  LDA.b #!WorkspaceNpc_PalEmerald : JSR WorkspaceNpc_SyncObj5Pal
  LDA.b #!GbcTingle_SprSheet      : JSR WorkspaceNpc_Ensure3bppSlot3

  PLB : PLY : PLA : PLP
  RTL
}

; ------------------------------------------------------------------------------
; Draw GBC World Tingle: Red Heart Balloon (SP1) + Body (OBJ5 $2B/$6B) +
; Hat (2x 8x8) + Pop Sparkle (8x8 during cheer/dialogue).
; ------------------------------------------------------------------------------
GbcTingle_Draw:
{
  PHB : PHK : PLB

  ; Wait until native 3BPP Slot-3 upload finishes (never flash garbage tiles).
  LDA.l LASTSPRSET3 : CMP.b #!GbcTingle_SprSheet : BNE .skip
  LDA.w $0412 : CMP.b #$10 : BCC .skip
  LDA.b $19 : BNE .skip
  JSL Sprite_PrepOamCoord : BCC .on_screen
.skip
  SEC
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

  ; Choose pose index in $06 (0=Idle, 1=Cheer, 2=Side1, 3=Side2) and prop in $07 ($2B or $6B).
  ;   SprAction == 0 (Forward): Cheer for 16f out of every 64f, else Idle
  ;   SprAction == 1 (Right)  : H-flipped ($6B) Side1/Side2 alternating every 16f
  ;   SprAction == 2 (Left)   : Normal ($2B) Side1/Side2 alternating every 16f
  ;   SprAction >= 3 (Talking): Joyful Cheer ($01) with orbiting sparkles!
  LDA.b #$2B : STA.b $07 ; Default OBJ5 Low normal (Prio 2 | Pal 5 | Page 1)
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
  LDA.b #$6B : STA.b $07 ; H-flip OBJ5 for facing right
.act_left
  LDA.b $1A : AND.b #$10 : BEQ .side1
    LDA.b #$03 : STA.b $06
    BRA .pose_ready
.side1
  LDA.b #$02 : STA.b $06

.pose_ready
  ; --- Slot 0: Floating Red Heart Balloon (16x16, CHR $E0, Universal DW SP1 $23) ---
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
  LDA.b #$23 : STA.b $0D ; Universal DW SP1 (Prio 2 | Pal 1 | Page 1)
  LDA.b #$E0 : STA.b $0E ; Red Heart Balloon
  JSR WorkspaceNpc_EmitOam

  ; --- Slot 1: Tingle Body Lower (16x16, OBJ5 $2B/$6B) at (x, y) ---
  REP #$20
  LDA.b $00 : STA.b $08
  LDA.b $02 : STA.b $0A
  SEP #$20
  LDA.b #$02 : STA.b $0C ; 16x16
  LDA.b $07 : STA.b $0D  ; OBJ5 normal or H-flip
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
    LDA.b #$2B : STA.b $0D ; OBJ5 Low normal
    JSR WorkspaceNpc_EmitOam

.done
  CLC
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

GbcTingle_CodeEnd:
print "GBC Tingle bytes: ", dec(GbcTingle_CodeEnd-GbcTingle_CodeStart)

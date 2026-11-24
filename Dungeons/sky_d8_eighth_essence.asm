; ==============================================================================
; Sky (D8 Fractured Spire) 8th Essence Ring Ceremony & Farore Award Finale
; ==============================================================================
; Option 2 (scawful-approved architecture):
;   1. SkyD8_EssenceSpawn  (from SkyD8_MaidenFollowerGfx, $1ECD8B, room $0096):
;        - Decompress Farore sheet $55 into Low4bpp VRAM buffer ($7F1800, slot 3).
;        - Load Farore Aux1 palette $03 into OBJ5 target buffer ($1BECC5).
;        - Schedule incremental VRAM upload ($0412 = $0C, LASTSPRSET3 = $55).
;        - Zero $7EF3CC writes (never sets or overwrites Follower).
;   2. SkyD8_EssenceDraw   (from SkyD8_MaidenDraw, $1ECE1B, room $0096):
;        - Upload chunks $0C..$0F via $00DEFF while $0412 < $10.
;        - Once vanilla crystal growth finishes (stage >= 3):
;            Phase 0 (90f): 7 held essences orbit Link (r=40px, tile $24, props $32)
;            Phase 1 (60f): 8th essence (tile $24, props $30) drops into open 8th slot
;            Phase 2 (40f): all 8 essences locked + COLDATA white flash ramp & restore
;            Phase 3: Farore stands beside Link (sheet $55 tiles $E8/$EA, props $3B)
;        - Holds Stage 4 until PaletteFilter_SP5F finishes ($7EC007 == 0) AND
;          SkyD8_RingPhase == 3 so all ring phases + flash complete before speech.
;   3. SkyD8_EssenceSpeech (from SkyD8_MaidenSpeech, $1ECECE, room $0096):
;        - Failsafe restore COLDATA if saved; show 1 existing placeholder line
;          (!SkyD8_EssenceHintMsg = $013B, existing Fortress barrier message
;          pending final Farore text); jump to Stage 8
;          (CrystalMaiden_KickOutOfDungeon) without touching MapIcon/$7EF3CC.
;
; Memory & Bank contract:
;   - Lives strictly in reclaimed Bank $6A ($6AE000..$6AEFFF).
;   - Every entry establishes DBR=$00 via PHB : PEA $0000 : PLB : PLB, uses
;     long addressing (LDA.l) for Bank $6A tables, and restores PLB before exit.
; ==============================================================================

!SkyD8_FaroreSheet   = $55   ; Farore sprite sheet (dream scenes)
!SkyD8_FaroreAux1    = $03   ; Farore Aux1 OBJ5 palette
!SkyD8_EssenceHintMsg = $013B ; Existing Fortress barrier line pending final text
SkyD8_Bank00RTL      = $00E33A

assert read1($00E33A) == $6B, "SkyD8 Bank $00 RTL trampoline moved"
assert read1($00E772) == $B9 || read1($00E772) == $5C || read1($00E772) == $22, "SkyD8 Decompress_sprite_arbitrary moved"
assert read2($00DFB8) == $0C84, "SkyD8 Do3To4Low16Bit moved"
assert read1($00DEFF) == $AE, "SkyD8 Graphics_IncrementalVRAMUpload moved"
assert read2($1BECC5) == $31C2, "SkyD8 Palettes_Load_SpriteAux1 moved"
assert read1($0DBA80) == $A0, "SkyD8 SpriteDraw_AllocateOAMFromRegionA moved"
assert read1($05E219) == $8D, "SkyD8 Sprite_ShowMessageUnconditional moved"

pushpc
org $6AE000

SkyD8_EssenceStart:

; Entry from SkyD8_MaidenFollowerGfx ($1ECD8B) for room $0096.
; M=8, X=8, Y = maiden sprite slot. Exits via JML $1ECDAD with X, Y preserved.
SkyD8_EssenceSpawn:
{
  PHX : PHY
  PHB : PEA $0000 : PLB : PLB

  ; Decompress_sprite_arbitrary ($00E772, RTS): sheet $55 -> $7E7800.
  STZ.b $00
  LDA.b #$78 : STA.b $01
  LDA.b #$7E : STA.b $02
  LDY.b #!SkyD8_FaroreSheet
  PHK : PEA.w .decoded-1
  PEA.w SkyD8_Bank00RTL-1
  JML $00E772
  .decoded

  ; Do3To4Low16Bit ($00DFB8, RTS): 64 tiles, plane 3 = 0 -> $7F1800 (slot 3).
  LDA.b #$7E : STA.b $02 : STA.b $05
  REP #$31
  LDA.w #$7800 : LDX.w #$1800 : LDY.w #$0040
  PHK : PEA.w .converted-1
  PEA.w SkyD8_Bank00RTL-1
  JML $00DFB8
  .converted
  SEP #$30

  ; Palettes_Load_SpriteAux1 ($1BECC5): load Farore colors into OBJ5 target ($7EC4A2).
  ; Ancilla29_FallingPrize leaves $0AA9=$02 ($0AA8=$0200, live CGRAM offset), which
  ; otherwise writes aux[03] into live $7EC6A2 and causes PaletteFilter_SP5F to double-add it.
  LDA.w $0AAD : PHA
  LDA.w $0AA8 : PHA
  LDA.w $0AA9 : PHA
  LDA.b #!SkyD8_FaroreAux1 : STA.w $0AAD
  STZ.w $0AA8
  STZ.w $0AA9
  JSL $1BECC5
  PLA : STA.w $0AA9
  PLA : STA.w $0AA8
  PLA : STA.w $0AAD

  ; Initialize Farore VRAM queue and 8th-essence ring ceremony WRAM slice.
  LDA.b #$0C : STA.w $0412
  LDA.b #!SkyD8_FaroreSheet : STA.l LASTSPRSET3

  LDA.b #$00
  STA.l SkyD8_RingPhase
  STA.l SkyD8_RingTimer
  STA.l SkyD8_RingAngle
  STA.l SkyD8_FlashSaved

  PLB
  PLY : PLX
  ; Configure maiden slot properties ($0F50=OBJ5 page1, $0E40=9 -> 10 OAM slots).
  LDA.b #$0B : STA.w $0F50, Y
  LDA.b #$09 : STA.w $0E40, Y
  JML $1ECDAD
}

; Entry from SkyD8_MaidenDraw ($1ECE1B) for room $0096.
; M=8, X=8, X = maiden sprite slot. Exits via JML $1ECE26 (normal stage tick)
; or JML $1ECE38 (hold Stage 4 until ring phases 0..2 complete).
SkyD8_EssenceDraw:
{
  PHB : PEA $0000 : PLB : PLB

  ; Upload sheet $55 chunks $0C..$0F (4 frames, 1 chunk/frame) while HUD/DMAs idle.
  LDA.w $0412 : CMP.b #$10 : BCS .vram_done
  LDA.b $16 : ORA.b $14 : BNE .vram_done
    PHX
    JSL $00DEFF ; Graphics_IncrementalVRAMUpload
    PLX
  .vram_done

  ; Wait until vanilla CrystalMaiden_WaitForCrystalGrowth reaches stage 3+.
  LDA.w $0D80, X : CMP.b #$03 : BCS .ceremony_active
    PLB
    JML $1ECE26

  .ceremony_active
  ; Allocate 10 OAM entries ($28 bytes) from Region A ($0DBA80) and hide initially.
  PHX
  LDA.b #$28 : JSL $0DBA80
  SEP #$30
  LDY.b #$25
  LDA.b #$F0
  .clear_y
    STA.b ($90), Y
    DEY : DEY : DEY : DEY
    BPL .clear_y

  ; Compute Link screen center: ($00,$01)=centerX, ($02,$03)=centerY.
  REP #$20
  LDA.b $22 : SEC : SBC.b $E2 : STA.b $00
  LDA.b $20 : SEC : SBC.b $E8 : STA.b $02
  SEP #$20

  LDA.l SkyD8_RingPhase
  BEQ .phase0
  CMP.b #$01 : BEQ .phase1_jmp
  CMP.b #$02 : BEQ .phase2_jmp
  JMP .phase3

.phase1_jmp
  JMP .phase1
.phase2_jmp
  JMP .phase2

  ; --- Phase 0: 7 held essences orbiting Link (90 frames, $5A) ---
  .phase0
  LDA.l SkyD8_RingAngle : CLC : ADC.b #$02 : STA.l SkyD8_RingAngle
  JSR SkyD8_DrawHeldSeven
  LDA.l SkyD8_RingTimer : INC : STA.l SkyD8_RingTimer
  CMP.b #$5A : BCC .draw_end_0
    LDA.b #$01 : STA.l SkyD8_RingPhase
    LDA.b #$00 : STA.l SkyD8_RingTimer
    LDA.b #$2B : STA.w $012F
  .draw_end_0
  JMP .stage_gate

  ; --- Phase 1: 7 held orbiting + 8th essence dropping from above into slot 7 (60 frames, $3C) ---
  .phase1
  LDA.l SkyD8_RingAngle : CLC : ADC.b #$02 : STA.l SkyD8_RingAngle
  JSR SkyD8_DrawHeldSeven

  ; Compute slot 7 base X/Y at angle + $E0 (224), Y elevated by (60 - timer).
  LDA.l SkyD8_RingAngle : CLC : ADC.b #$E0
  LSR : AND.b #$7E : TAX
  REP #$20
  LDA.b $00 : CLC : ADC.l SkyD8_Cos40, X : STA.b $04
  SEP #$20
  LDA.b #$3C : SEC : SBC.l SkyD8_RingTimer
  REP #$20
  AND.w #$00FF : STA.b $06
  LDA.b $02 : CLC : ADC.l SkyD8_Sin40, X : SEC : SBC.b $06 : STA.b $06
  SEP #$20
  LDY.b #$07
  LDA.b #$30                            ; bright OBJ0 props for descending 8th essence
  JSR SkyD8_WriteOamSlot

  LDA.l SkyD8_RingTimer : INC : STA.l SkyD8_RingTimer
  CMP.b #$3C : BCC .draw_end_1
    ; Snapshot PPU color math mirrors $99/$9A/$9C/$9D/$9E before white flash.
    LDA.b $99 : STA.l SkyD8_Saved99
    LDA.b $9A : STA.l SkyD8_Saved9A
    LDA.b $9C : STA.l SkyD8_Saved9C
    LDA.b $9D : STA.l SkyD8_Saved9D
    LDA.b $9E : STA.l SkyD8_Saved9E
    LDA.b #$01 : STA.l SkyD8_FlashSaved
    LDA.b #$02 : STA.l SkyD8_RingPhase
    LDA.b #$00 : STA.l SkyD8_RingTimer
    LDA.b #$2D : STA.w $012F
  .draw_end_1
  JMP .stage_gate

  ; --- Phase 2: All 8 locked in ring + COLDATA white flash ramp & restore (40 frames, $28) ---
  .phase2
  LDA.l SkyD8_RingAngle : INC : STA.l SkyD8_RingAngle
  JSR SkyD8_DrawHeldSeven

  LDA.l SkyD8_RingAngle : CLC : ADC.b #$E0
  LSR : AND.b #$7E : TAX
  REP #$20
  LDA.b $00 : CLC : ADC.l SkyD8_Cos40, X : STA.b $04
  LDA.b $02 : CLC : ADC.l SkyD8_Sin40, X : STA.b $06
  SEP #$20
  LDY.b #$07
  LDA.b #$30
  JSR SkyD8_WriteOamSlot

  ; White flash curve: ramp 0..15 -> 0..30, ramp 16..39 -> 31..0.
  LDA.l SkyD8_RingTimer
  CMP.b #$10 : BCS .fade_down
    ASL : BRA .apply_flash
  .fade_down
  CMP.b #$28 : BCS .flash_zero
    LDA.b #$27
    SEC : SBC.l SkyD8_RingTimer         ; 23 down to 0
    CLC : ADC.b #$08
    CMP.b #$20 : BCC .apply_flash
      LDA.b #$1F
      BRA .apply_flash
  .flash_zero
  LDA.b #$00
  .apply_flash
  PHA
  LDA.l SkyD8_Saved99 : AND.b #$FD : STA.b $99 ; enable fixed-color color math
  LDA.b #$3F : STA.b $9A                       ; add fixed color to BG1-4+OBJ+backdrop
  PLA
  PHA : ORA.b #$20 : STA.b $9C
  PLA
  PHA : ORA.b #$40 : STA.b $9D
  PLA : ORA.b #$80 : STA.b $9E

  LDA.l SkyD8_RingTimer : INC : STA.l SkyD8_RingTimer
  CMP.b #$28 : BCC .draw_end_2
    JSR SkyD8_RestoreColorMath
    LDA.b #$03 : STA.l SkyD8_RingPhase
    LDA.b #$00 : STA.l SkyD8_RingTimer
  .draw_end_2
  JMP .stage_gate

  ; --- Phase 3: Farore stands beside Link (sheet $55 tiles $E8/$EA, props $3B) ---
  .phase3
  REP #$20
  LDA.b $00
  CMP.w #$00DC : BCC .farore_right
    SEC : SBC.w #$0014 : BRA .farore_x_set
  .farore_right
  CLC : ADC.w #$0014
  .farore_x_set
  STA.b $04
  LDA.b $02 : SEC : SBC.w #$0008 : STA.b $06
  SEP #$20
  LDY.b #$00
  LDA.b #$E8 : STA.b $08
  LDA.b #$3B
  JSR SkyD8_WriteCustomTileSlot

  REP #$20
  LDA.b $02 : CLC : ADC.w #$0004 : STA.b $06
  SEP #$20
  LDY.b #$01
  LDA.b #$EA : STA.b $08
  LDA.b #$3B
  JSR SkyD8_WriteCustomTileSlot

  LDA.l SkyD8_RingTimer : CMP.b #$FF : BEQ +
    INC : STA.l SkyD8_RingTimer
  +

  .stage_gate
  PLX                                   ; restore maiden sprite slot X
  LDA.w $0D80, X : CMP.b #$05 : BNE .normal_cutscene
  LDA.l SkyD8_RingPhase : CMP.b #$03 : BCC .hold_cutscene
  BNE .normal_cutscene
  LDA.l SkyD8_RingTimer : CMP.b #$30 : BCS .normal_cutscene
  .hold_cutscene
    LDA.b #$01 : STA.w $012A : STA.w $1F00
    PLB
    JML $1ECE38

  .normal_cutscene
  PLB
  JML $1ECE26
}

; Restores saved PPU color math mirrors ($99/$9A/$9C/$9D/$9E) once after flash.
SkyD8_RestoreColorMath:
{
  LDA.l SkyD8_FlashSaved : BEQ .done
    LDA.l SkyD8_Saved99 : STA.b $99
    LDA.l SkyD8_Saved9A : STA.b $9A
    LDA.l SkyD8_Saved9C : STA.b $9C
    LDA.l SkyD8_Saved9D : STA.b $9D
    LDA.l SkyD8_Saved9E : STA.b $9E
    LDA.b #$00 : STA.l SkyD8_FlashSaved
  .done
  RTS
}

; Draws 7 held essences (slots 0..6 at angle + i*32, tile $24, props $32).
; Preserves $00..$03 (center X/Y). M/X=8, DBR=$00.
SkyD8_DrawHeldSeven:
{
  LDY.b #$00
  .loop
    PHY
    TYA : ASL #5                        ; i * 32
    CLC : ADC.l SkyD8_RingAngle
    LSR : AND.b #$7E : TAX
    REP #$20
    LDA.b $00 : CLC : ADC.l SkyD8_Cos40, X : STA.b $04
    LDA.b $02 : CLC : ADC.l SkyD8_Sin40, X : STA.b $06
    SEP #$20
    PLY
    PHY
    LDA.b #$32                          ; OBJ1 props (non-black during ceremony)
    JSR SkyD8_WriteOamSlot
    PLY
    INY : CPY.b #$07 : BCC .loop
  RTS
}

; Writes OAM slot Y (0..9) using tile $24 and A=props, ($04,$05)=screen X, ($06,$07)=screen Y.
SkyD8_WriteOamSlot:
{
  PHA
  LDA.b #$24 : STA.b $08
  PLA
; Fall through to SkyD8_WriteCustomTileSlot ($08 = tile CHR).
SkyD8_WriteCustomTileSlot:
  PHA                                   ; save props
  REP #$20
  LDA.b $06 : CLC : ADC.w #$0010 : CMP.w #$0100 : BCS .clip
  LDA.b $04
  CMP.w #$0100 : BCC .x_pos
  CMP.w #$FFF1 : BCC .clip
    ; Partial left clip (-15..-1): ext size byte = $03
    LDA.w #$0003 : BRA .x_done
  .x_pos
    LDA.w #$0002
  .x_done
  SEP #$20
  STA.b $09                             ; ext byte ($02 or $03)
  LDA.b $09 : STA.b ($92), Y
  TYA : ASL #2 : TAY                    ; Y = slot * 4
  LDA.b $04 : STA.b ($90), Y : INY
  LDA.b $06 : STA.b ($90), Y : INY
  LDA.b $08 : STA.b ($90), Y : INY
  PLA : STA.b ($90), Y
  RTS
.clip
  SEP #$20
  PLA
  RTS
}

; Entry from SkyD8_MaidenSpeech ($1ECECE) for room $0096.
; M=8, X=8, X = maiden sprite slot. Exits via JML $1ECF17 (RTS tail).
SkyD8_EssenceSpeech:
{
  PHB : PEA $0000 : PLB : PLB
  JSR SkyD8_RestoreColorMath
  PLB
  LDA.b #(!SkyD8_EssenceHintMsg&$FF)
  LDY.b #(!SkyD8_EssenceHintMsg>>8)
  JSL $05E219                           ; Sprite_ShowMessageUnconditional
  LDA.b #$08 : STA.w $0D80, X           ; CrystalMaiden_KickOutOfDungeon (1 box only)
  JML $1ECF17
}

; Precomputed radius-40 circle offsets for 64 angles (16-bit signed words).
SkyD8_Cos40:
  dw  40,  40,  39,  38,  37,  35,  33,  31
  dw  28,  25,  22,  19,  15,  12,   8,   4
  dw   0,  -4,  -8, -12, -15, -19, -22, -25
  dw -28, -31, -33, -35, -37, -38, -39, -40
  dw -40, -40, -39, -38, -37, -35, -33, -31
  dw -28, -25, -22, -19, -15, -12,  -8,  -4
  dw   0,   4,   8,  12,  15,  19,  22,  25
  dw  28,  31,  33,  35,  37,  38,  39,  40

SkyD8_Sin40:
  dw   0,   4,   8,  12,  15,  19,  22,  25
  dw  28,  31,  33,  35,  37,  38,  39,  40
  dw  40,  40,  39,  38,  37,  35,  33,  31
  dw  28,  25,  22,  19,  15,  12,   8,   4
  dw   0,  -4,  -8, -12, -15, -19, -22, -25
  dw -28, -31, -33, -35, -37, -38, -39, -40
  dw -40, -40, -39, -38, -37, -35, -33, -31
  dw -28, -25, -22, -19, -15, -12,  -8,  -4

SkyD8_EssenceEnd:
assert pc() <= $6AF000, "Bank $6A SkyD8 8th Essence exceeded $6AE000-$6AEFFF"
pullpc

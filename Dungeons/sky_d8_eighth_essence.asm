; ==============================================================================
; Sky (D8 Fractured Spire) 8th Essence Ring Ceremony & Farore Award Finale
; ==============================================================================
; Option 2 (scawful-approved architecture):
;   1. SkyD8_EssenceSpawn  (from SkyD8_MaidenFollowerGfx, $1ECD8B, room $0096):
;        - Decompress Farore sheet $55 into Low4bpp VRAM buffer ($7F1800, slot 3).
;        - Inject literal Sheet $5C Crystal ($CE/$CF/$DE/$DF) and 1px hollow 8th
;          socket ($EE/$EF/$FE/$FF) into blank 2x2 blocks of $7F1800.
;        - Load Farore Aux1 palette $03 into OBJ5 target buffer ($1BECC5) and
;          load 8 jewel-toned Essence palettes into SP-1/SP-2/SP-4/SP-6 LOW+HIGH.
;        - Schedule incremental VRAM upload ($0412 = $0C, LASTSPRSET3 = $55).
;        - Zero $7EF3CC writes (never sets or overwrites Follower).
;   2. SkyD8_EssenceDraw   (from SkyD8_MaidenDraw, $1ECE1B, room $0096):
;        - Upload chunks $0C..$0F via $00DEFF while $0412 < $10.
;        - Once vanilla crystal growth finishes (stage >= 3):
;            Phase 0 (90f): 7 held essences + hollow 8th socket orbit Link (r=40px)
;            Phase 1 (60f): 7 held + socket orbiting, Celestial White 8th essence
;                           descends into open slot 7
;            Phase 2 (40f): all 8 essences locked + COLDATA white flash & restore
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
!SkyD8_PlungePhase   = $04   ; SkyD8_RingPhase after the speech: cloud breaks, Link falls
!SkyD8_PlungeFrames  = 96    ; plunge length; stage 8 (exit to Lyra Sea $A4) follows
!SkyD8_CloudPieces   = 12    ; 16x16 pieces in SkyD8_Cloud* tables (Region B holds 12: at the cap)
SkyD8_Bank00RTL      = $00E33A
if not(defined("SKYD8_LYRA_DROP_DEFINED"))
  !SKYD8_LYRA_DROP_DEFINED = 1
  SkyD8_LyraDropPending = $7F5F36
endif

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

  ; Inject LOW-4bpp Crystal ($CE/$CF/$DE/$DF) & hollow 8th socket ($EE/$EF/$FE/$FF)
  ; into blank 2x2 blocks of Sheet $55 staging buffer ($7F1800..$7F1FFF).
  REP #$30
  LDX.w #$003E
  .copy_crystal_gfx
    LDA.l SkyD8_CrystalLowTop, X : STA.l $7F19C0, X
    LDA.l SkyD8_CrystalLowBot, X : STA.l $7F1BC0, X
    LDA.l SkyD8_SocketLowTop, X  : STA.l $7F1DC0, X
    LDA.l SkyD8_SocketLowBot, X  : STA.l $7F1FC0, X
    DEX : DEX : BPL .copy_crystal_gfx
  ; Pack sculpted 64x48 Sanctuary Cloud ($C0..$CD top / $D0..$DD bottom; $CE/$DE crystal untouched)
  LDX.w #$01BE
  .copy_sanct_cloud_gfx
    LDA.l SkyD8_SanctCloudTop, X : STA.l $7F1800, X
    LDA.l SkyD8_SanctCloudBot, X : STA.l $7F1A00, X
    DEX : DEX : BPL .copy_sanct_cloud_gfx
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

  ; Load 8 dedicated jewel-toned Essence palettes into SP-1/SP-2/SP-4/SP-6
  ; LOW + HIGH (both target $7EC4xx and live $7EC6xx), leaving SP-0/SP-3/SP-5/SP-7
  ; untouched for Link, Sword/Shield, Farore aux[03], and translucency swap.
  REP #$30
  LDX.w #$003E
  .copy_pal_12
    LDA.l SkyD8_EssPal12, X
    STA.l $7EC420, X
    STA.l $7EC620, X
    DEX : DEX : BPL .copy_pal_12
  LDX.w #$001E
  .copy_pal_46
    LDA.l SkyD8_EssPal4, X
    STA.l $7EC480, X
    STA.l $7EC680, X
    LDA.l SkyD8_EssPal6, X
    STA.l $7EC4C0, X
    STA.l $7EC6C0, X
    LDA.l SkyD8_SanctCloudPal, X
    STA.l $7EC460, X
    STA.l $7EC660, X
    DEX : DEX : BPL .copy_pal_46
  SEP #$30
  INC.b $15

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
  ; Configure maiden slot properties ($0F50=OBJ5 page1, $0E40=17 -> 18 OAM slots:
  ; 10 for 7+1 essences & Farore + 8 for 64x32 Sanctuary Cloud).
  LDA.b #$0B : STA.w $0F50, Y
  LDA.b #$11 : STA.w $0E40, Y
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
    ; Crystal growth (stages 0..2): the boss sprite is gone, so keep the
    ; Sanctuary Cloud under Link once its tiles are uploaded ($0412 >= $10).
    LDA.w $0412 : CMP.b #$10 : BCC .growth_done
      PHX
      REP #$30
      LDA.l SkyD8_SanctCloudPal+2 : CMP.l $7EC462 : BEQ .pal_ok
        LDX.w #$001E
        .growth_pal
          LDA.l SkyD8_SanctCloudPal, X
          STA.l $7EC460, X : STA.l $7EC660, X
          DEX #2 : BPL .growth_pal
        INC.b $15                         ; CGRAM upload
      .pal_ok
      SEP #$30
      LDA.b #$30 : JSL $0DBA84          ; SpriteDraw_AllocateOAMFromRegionB
      REP #$20
      LDA.b $22 : SEC : SBC.b $E2 : STA.b $00
      LDA.b $20 : SEC : SBC.b $E8 : STA.b $02
      SEP #$20
      JSR SkyD8_DrawSanctuaryCloud
      PLX
    .growth_done
    PLB
    JML $1ECE26

  .ceremony_active
  ; Allocate 10 OAM entries ($28 bytes) from Region A ($0DBA80) and hide initially.
  ; (The Sanctuary Cloud takes Region B so it sorts behind Link.)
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
  CMP.b #!SkyD8_PlungePhase : BNE .phase3_jmp
  JMP .phase4
.phase3_jmp
  JMP .phase3

.phase1_jmp
  JMP .phase1
.phase2_jmp
  JMP .phase2

  ; --- Phase 0: 7 held essences + hollow 8th socket orbiting Link (90 frames, $5A) ---
  .phase0
  LDA.l SkyD8_RingAngle : CLC : ADC.b #$02 : STA.l SkyD8_RingAngle
  JSR SkyD8_DrawHeldSeven
  LDA.l SkyD8_RingAngle : CLC : ADC.b #$E0
  LSR : AND.b #$7E : TAX
  REP #$20
  LDA.b $00 : CLC : ADC.l SkyD8_Cos40, X : STA.b $04
  LDA.b $02 : CLC : ADC.l SkyD8_Sin40, X : STA.b $06
  SEP #$20
  LDY.b #$07
  LDA.b #$EE : STA.b $08                 ; hollow dim 8th-slot socket
  LDA.b #$3D                            ; SP-6 LOW (page 1)
  JSR SkyD8_WriteCustomTileSlot
  LDA.l SkyD8_RingTimer : INC : STA.l SkyD8_RingTimer
  CMP.b #$5A : BCC .draw_end_0
    LDA.b #$01 : STA.l SkyD8_RingPhase
    LDA.b #$00 : STA.l SkyD8_RingTimer
    LDA.b #$2B : STA.w $012F
  .draw_end_0
  JMP .stage_gate

  ; --- Phase 1: 7 held + socket orbiting + Celestial White 8th essence dropping (60 frames, $3C) ---
  .phase1
  LDA.l SkyD8_RingAngle : CLC : ADC.b #$02 : STA.l SkyD8_RingAngle
  JSR SkyD8_DrawHeldSeven

  ; Compute slot 7 base X/Y at angle + $E0 (224); draw hollow socket in slot 7.
  LDA.l SkyD8_RingAngle : CLC : ADC.b #$E0
  LSR : AND.b #$7E : TAX
  REP #$20
  LDA.b $00 : CLC : ADC.l SkyD8_Cos40, X : STA.b $04
  LDA.b $02 : CLC : ADC.l SkyD8_Sin40, X : STA.b $06
  SEP #$20
  LDY.b #$07
  LDA.b #$EE : STA.b $08                 ; hollow dim 8th-slot socket
  LDA.b #$3D
  JSR SkyD8_WriteCustomTileSlot

  ; Draw descending Celestial White 8th essence in slot 8 at Y - (60 - timer).
  LDA.b #$3C : SEC : SBC.l SkyD8_RingTimer
  REP #$20
  AND.w #$00FF : STA.b $08               ; temporary delta Y
  LDA.b $06 : SEC : SBC.b $08 : STA.b $06
  SEP #$20
  LDY.b #$08
  LDA.b #$CE : STA.b $08                 ; literal Sheet $5C Crystal (LOW 4bpp)
  LDA.b #$3D                            ; SP-6 LOW Celestial Diamond White/Sky
  JSR SkyD8_WriteCustomTileSlot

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
  LDA.b #$CE : STA.b $08                 ; locked Celestial White 8th essence
  LDA.b #$3D
  JSR SkyD8_WriteCustomTileSlot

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

  ; --- Phase 3: Link claims 8th Essence solo atop Sky Cloud Platform ---
  ; (Farore joins Link later via Loomi descent in OW $A4 once caught by KORL!)
  .phase3
  LDA.l SkyD8_RingTimer : BNE .p3_pal_ok
    REP #$30
    LDX.w #$001E
    .p3_pal
      LDA.l SkyD8_SanctCloudPal, X
      STA.l $7EC460, X
      STA.l $7EC660, X
      DEX #2
      BPL .p3_pal
    SEP #$30
    INC.b $15
    LDA.b #$00
  .p3_pal_ok
  CMP.b #$FF : BEQ +
    INC : STA.l SkyD8_RingTimer
  +

  JMP .stage_gate

  ; --- Phase 4: the Sanctuary Cloud breaks; Link tumbles toward the Lyra Sea ---
  ; Runs only in the dungeon module (frozen while the speech box is open).
  .phase4
  LDA.b $10 : CMP.b #$07 : BNE .p4_draw
  LDA.b $11 : BNE .p4_draw
  LDA.l SkyD8_RingTimer : BNE .p4_tick
    if !DISABLE_SPRITES == 0
    JSL SkyD8_PlungeInit                ; d8_boss_ground.asm (bank $6B)
    endif
  .p4_tick
  LDA.l SkyD8_RingTimer : CMP.b #!SkyD8_PlungeFrames : BCS .p4_draw
    INC : STA.l SkyD8_RingTimer
    if !DISABLE_SPRITES == 0
    JSL SkyD8_PlungeStep                ; d8_boss_ground.asm (bank $6B)
    endif
  .p4_draw
  ; The cloud stays where Link stood (Manta_IslandX/Y), not under the falling Link.
  REP #$20
  LDA.l Manta_IslandX : SEC : SBC.b $E2 : STA.b $00
  LDA.l Manta_IslandY : SEC : SBC.b $E8 : STA.b $02
  SEP #$20

  .stage_gate
  ; Region B ($01D0+) is after Link's OAM: lower index draws in front.
  LDA.b #$30 : JSL $0DBA84             ; SpriteDraw_AllocateOAMFromRegionB
  JSR SkyD8_DrawSanctuaryCloud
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

; Draws 7 held essences (slots 0..6 at angle + i*32) with per-essence Crystal art
; and jewel palettes, or hollow dim socket if the bit is unowned in Crystals.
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
    TYX
    LDA.l Crystals : AND.l SkyD8_SlotBit, X : BEQ .unowned_slot
      LDA.l SkyD8_SlotTile, X : STA.b $08
      LDA.l SkyD8_SlotProps, X
      BRA .draw_slot
    .unowned_slot
      LDA.b #$EE : STA.b $08
      LDA.b #$3D
    .draw_slot
    JSR SkyD8_WriteCustomTileSlot
    PLY
    INY : CPY.b #$07 : BCC .loop
  RTS
}

; Writes OAM slot Y (0..9) using $08=tile CHR and A=props, ($04,$05)=screen X, ($06,$07)=screen Y.
; Preserves $00..$07.
SkyD8_WriteCustomTileSlot:
{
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
  LDA.l SkyD8_RingPhase : CMP.b #!SkyD8_PlungePhase : BEQ .plunging
  JSR SkyD8_RestoreColorMath
  PLB
  LDA.b #(!SkyD8_EssenceHintMsg&$FF)
  LDY.b #(!SkyD8_EssenceHintMsg>>8)
  JSL $05E219                           ; Sprite_ShowMessageUnconditional
  ; Stay in stage 5: phase 4 (SkyD8_EssenceDraw) plays the plunge, then the
  ; .plunging branch below starts stage 8.
  LDA.b #!SkyD8_PlungePhase : STA.l SkyD8_RingPhase
  LDA.b #$00 : STA.l SkyD8_RingTimer : STA.l SkyD8_RingAngle
  JML $1ECF17

  .plunging
  LDA.l SkyD8_RingTimer : CMP.b #!SkyD8_PlungeFrames : BCC .falling
    JSR SkyD8_RestoreColorMath          ; screen is at brightness 1 here
    STZ.b $4B                           ; Link visible again for the next area
    PLB
    LDA.b #$08 : STA.w $0D80, X         ; CrystalMaiden_KickOutOfDungeon
    JML $1ECF17
  .falling
  PLB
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

; Clockwise D1..D7 slot tables matching Menu/menu_quest.asm Crystal bit order.
SkyD8_SlotBit:
  db $02, $10, $40, $20, $04, $01, $08
SkyD8_SlotTile:
  db $24, $CE, $24, $CE, $24, $CE, $24
SkyD8_SlotProps:
  db $32, $33, $3C, $35, $34, $39, $38

; Literal Sheet $5C tiles 5, 6, 21, 22 converted to LOW-4bpp (plane 3 = 0).
SkyD8_CrystalLowTop:
  ; Tile $CE (top-left)
  db $00, $00, $01, $01, $03, $03, $03, $03, $07, $07, $0F, $0F, $0F, $0F, $1F, $1F
  db $00, $00, $01, $00, $03, $00, $03, $00, $07, $00, $0F, $00, $0F, $00, $1F, $00
  ; Tile $CF (top-right)
  db $00, $00, $00, $80, $00, $C0, $00, $C0, $00, $E0, $00, $F0, $00, $F0, $00, $F8
  db $00, $00, $80, $00, $C0, $00, $C0, $00, $E0, $00, $F0, $00, $F0, $00, $F8, $00
SkyD8_CrystalLowBot:
  ; Tile $DE (bottom-left)
  db $1F, $1F, $0F, $0F, $0F, $0F, $07, $07, $03, $03, $03, $03, $01, $01, $00, $00
  db $0F, $00, $03, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00
  ; Tile $DF (bottom-right)
  db $00, $F0, $00, $C0, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00
  db $F8, $00, $F0, $00, $F0, $00, $E0, $00, $C0, $00, $C0, $00, $80, $00, $00, $00

; 1px hollow 8th-slot socket derived from Sheet $5C Crystal silhouette (colors 1..2).
SkyD8_SocketLowTop:
  ; Tile $EE (top-left)
  db $00, $00, $00, $01, $02, $00, $02, $00, $04, $00, $08, $00, $08, $00, $10, $00
  db $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00
  ; Tile $EF (top-right)
  db $00, $00, $00, $80, $00, $40, $00, $40, $00, $20, $00, $10, $00, $10, $08, $00
  db $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00
SkyD8_SocketLowBot:
  ; Tile $FE (bottom-left)
  db $10, $00, $08, $00, $08, $00, $04, $00, $02, $00, $02, $00, $01, $00, $00, $00
  db $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00
  ; Tile $FF (bottom-right)
  db $08, $00, $10, $00, $10, $00, $20, $00, $40, $00, $40, $00, $80, $00, $00, $00
  db $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00

; Dedicated jewel-toned Essence palettes loaded into SP-1/SP-2/SP-4/SP-6 LOW+HIGH.
SkyD8_EssPal12:
  ; SP-1 LOW ($7EC620): D2 Amber (tile $CE, props $33)
  dw $0000, $0000, $0000, $04F4, $0DDC, $0000, $67DF, $22BF
  ; SP-1 HIGH ($7EC630): D1 Emerald (tile $24, props $32)
  dw $0000, $0000, $0000, $19C3, $26E5, $0000, $73FB, $43AD
  ; SP-2 LOW ($7EC640): D4 Aqua (tile $CE, props $35)
  dw $0000, $0000, $0000, $41A1, $66A3, $0000, $7FFB, $7FAA
  ; SP-2 HIGH ($7EC650): D5 Amethyst (tile $24, props $34)
  dw $0000, $0000, $0000, $508C, $6D33, $0000, $7F9E, $7E3A
SkyD8_EssPal4:
  ; SP-4 LOW ($7EC680): D6 Ruby (tile $CE, props $39)
  dw $0000, $0000, $0000, $1052, $1CBB, $0000, $739F, $39BF
  ; SP-4 HIGH ($7EC690): D7 Gold (tile $24, props $38)
  dw $0000, $0000, $0000, $01B4, $0ABC, $0000, $6BFF, $279F
SkyD8_EssPal6:
  ; SP-6 LOW ($7EC6C0): D8 Sky White (tile $CE) + Hollow Socket rim colors 1..2 (tile $EE)
  dw $0000, $418A, $6ED2, $766B, $7F73, $0000, $7FFF, $7FDC
  ; SP-6 HIGH ($7EC6D0): D3 Sapphire - literal PaletteData_environment_04 (tile $24, props $3C)
  dw $0000, $7FFF, $0000, $5907, $6E0E, $0000, $7FBB, $7672

; Draws 64x48 H-mirrored Sanctuary Cloud (CHR $C0/$C2, $CA/$CC, $C4/$C6; SP-3 priority 2)
; in Region B OAM slots 0..7 beneath Link's boots (($00,$01), ($02,$03)). M/X=8, DBR=$00.
SkyD8_DrawSanctuaryCloud:
{
  ; Phase 4: pieces drift outward by $0A px and flicker out past 12 px.
  REP #$20 : STZ.b $0A : SEP #$20
  LDA.l SkyD8_RingPhase : CMP.b #!SkyD8_PlungePhase : BNE .spread_ok
    LDA.l SkyD8_RingTimer : SEC : SBC.b #$08 : BCC .spread_ok
    LSR : STA.b $0A
    CMP.b #$28 : BCC .spread_ok
      RTS                               ; fully dissolved
  .spread_ok
  LDY.b #$00
  .loop
    LDA.b $0A : CMP.b #$0C : BCC .draw_piece
      TYA : EOR.b $1A : LSR : BCS .next ; dissolve flicker
    .draw_piece
    PHY
    REP #$20
    TYX
    LDA.l SkyD8_CloudDX, X : AND.w #$00FF : CMP.w #$0080 : BCC .dx_right
      ORA.w #$FF00 : SEC : SBC.b $0A : BRA .dx_add
    .dx_right
      CLC : ADC.b $0A
    .dx_add
    CLC : ADC.b $00 : STA.b $04
    LDA.l SkyD8_CloudDY, X : AND.w #$00FF : CMP.w #$0080 : BCC + : ORA.w #$FF00 : +
    CLC : ADC.b $02 : STA.b $06
    LDA.b $0A : LSR : CLC : ADC.b $06 : STA.b $06
    SEP #$20
    LDA.l SkyD8_CloudChr, X : STA.b $08
    LDA.l SkyD8_CloudProps, X
    JSR SkyD8_WriteCustomTileSlot
    PLY
    .next
    INY : CPY.b #!SkyD8_CloudPieces : BCC .loop
  RTS
}

SkyD8_CloudDX:
  db -24,  -8,   8,  24
  db -24,  -8,   8,  24
  db -24,  -8,   8,  24
SkyD8_CloudDY:
  db   4,   4,   4,   4
  db  20,  20,  20,  20
  db  36,  36,  36,  36
SkyD8_CloudChr:
  db $C0, $C2, $C2, $C0
  db $CA, $CC, $CC, $CA
  db $C4, $C6, $C6, $C4
SkyD8_CloudProps:
  db $27, $27, $67, $67
  db $27, $27, $67, $67
  db $27, $27, $67, $67

; Entry from SkyD8_BossExit ($00F959) for Sky Room $0096 (M=8, X=8).
; Seeds the native Module08 exit cache ($7EC140-$7EC171) for Lyra Sea OW $A4
; tile (14,25) = world ($08E0,$0990), arms SkyD8_LyraDropPending for
; KORL_FrameTick to catch Link aboard King of Red Lions, sets unused exit room
; $017F (>= $0124 so LoadCachedEntranceProperties runs cleanly), and continues
; into vanilla Crystal exit fade (Module $16 -> Module $08) via $00F96A.
SkyD8_LyraSeaDropExit:
{
  PHP : PHB
  SEP #$30
  LDA.b #$A4 : STA.l SkyD8_LyraDropPending
  REP #$30
  LDX.w #$0030
  .copy_cache
    LDA.l SkyD8_LyraDrop_Cache, X : STA.l $7EC140, X
    DEX #2 : BPL .copy_cache
  LDA.w #$0000
  STA.w $0696
  STA.w $0698
  SEP #$30
  LDA.b #$7F : STA.b $A0
  LDA.b #$01 : STA.b $A1
  PLB : PLP
  LDX.b #$04
  LDA.b #$7F
  JML $00F96A
}

; Native $32-byte exit cache consumed by LoadCachedEntranceProperties ($02E5D4)
; for Lyra Sea OW $A4 Small 32x32, tile (14,25) -> world ($08E0,$0990).
SkyD8_LyraDrop_Cache:
  dw $00A4, $0016               ; Area $A4, main/subscreen
  dw $0918, $0868               ; Clamped Scroll Y ($0918), Scroll X ($0868)
  dw $0990, $08E0               ; Link Y ($0990 = 2448), X ($08E0 = 2272)
  dw $00A4, $08CC               ; Area $A4, tilemap origin
  dw $09AF, $08E7               ; Camera triggers Y/X
  dw $0800, $091E, $0800, $0900 ; Small 32x32 camera bounds $0600-$0606
  dw $0800, $0AE0, $0800, $0B00 ; Small 32x32 trans targets $0610-$0616
  dw $2000, $0000               ; Graphics bytes $0AA0-$0AA3 (reloaded by Pool)
  dw $0000                      ; Unused cache word
  dw $0000, $0000, $0000, $0000 ; Fresh scroll modifiers
assert pc()-SkyD8_LyraDrop_Cache == $32

; ------------------------------------------------------------------------------
; OW $A4 Post-D8 Victory Finale: Cloud-Rider Loomi Flies Farore Down to KORL
; ------------------------------------------------------------------------------

; JSL from KORL_FrameTick right when KORL_Mount catches Link on Lyra Sea OW $A4.
; Entry: M=8, X=8. Exits: M=8, X=8.
SkyD8_LyraLoomiDropInit:
{
  PHB : PHX : PHY
  PEA $0000 : PLB : PLB

  ; Decompress Farore sheet $55 -> $7E7800, convert -> $7F1800 (OBJ Slot 3: tiles $C0..$FF)
  STZ.b $00
  LDA.b #$78 : STA.b $01
  LDA.b #$7E : STA.b $02
  LDY.b #!SkyD8_FaroreSheet
  PHK : PEA.w .decoded-1
  PEA.w SkyD8_Bank00RTL-1
  JML $00E772
  .decoded

  LDA.b #$7E : STA.b $02 : STA.b $05
  REP #$31
  LDA.w #$7800 : LDX.w #$1800 : LDY.w #$0040
  PHK : PEA.w .converted-1
  PEA.w SkyD8_Bank00RTL-1
  JML $00DFB8
  .converted

  ; Overlay Cloud-Rider Loomi ($C0/$D0) & White Cloud ($C2/$D2) into Slot 3 ($7F1800)
  REP #$30
  LDX.w #$007E
  .copy_gfx
    LDA.l SkyD8_LoomiDrop4bpp, X     : STA.l $7F1800, X
    LDA.l SkyD8_LoomiDrop4bpp+$80, X : STA.l $7F1A00, X
    DEX : DEX : BPL .copy_gfx
  SEP #$30

  ; Load Farore Aux1 palette $03 -> OBJ SP-5 ($7EC4A2/$7EC6A2) cleanly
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

  ; Load authentic Loomi emerald (SP-6: $7EC4C0/$7EC6C0) & cloud (SP-4: $7EC480/$7EC680)
  REP #$30
  LDX.w #$001E
  .copy_pal
    LDA.l SkyD8_LoomiSp5Pal, X
    STA.l $7EC4C0, X
    STA.l $7EC6C0, X
    LDA.l SkyD8_LoomiCloudPal, X
    STA.l $7EC480, X
    STA.l $7EC680, X
    DEX : DEX : BPL .copy_pal
  SEP #$30
  INC.b $15

  LDA.b #$0C : STA.w $0412
  LDA.b #!SkyD8_FaroreSheet : STA.l LASTSPRSET3
  LDA.b #$78 : STA.l SkyD8_LoomiDropTmr ; 120-frame descent & departure arc

  PLY : PLX : PLB
  RTL
}

; JSL from KORL_FrameTick while SkyD8_LoomiDropTmr != 0 on OW $A4.
; Entry/Exit: M=8, X=8. Ticks incremental $5800 VRAM upload ($0412) & countdown.
SkyD8_LyraLoomiDropTick:
{
  LDA.w $0412 : CMP.b #$0C : BCC .no_vram
  CMP.b #$10 : BCS .no_vram
  LDA.b $16 : ORA.b $14 : BNE .no_vram
    PHX
    JSL $00DEFF
    PLX
  .no_vram
  LDA.l SkyD8_LoomiDropTmr : BEQ .done
    CMP.b #46 : BNE +
      LDA.b #$2B : STA.w $012E          ; Cheerful arrival sparkle when Farore sets down
    +
    DEC : STA.l SkyD8_LoomiDropTmr
  .done
  RTL
}

; JSL from KORL_DrawPlayerOam_Long right before .clear_unused.
; Entry/Exit: M=8, X=16, DBR=$00, Y = $0800 OAM cursor, DP $00/$02 = Link screen X/Y.
SkyD8_DrawLyraLoomiDrop:
{
  LDA.w $0412 : CMP.b #$10 : BCS + : RTL : +
  LDA.l SkyD8_LoomiDropTmr : BNE + : RTL : +

  PHY
  ; Phase B (119..45): Loomi & Farore descend together to (LinkX+20, LinkY-4)
  ; Phase C (44..1):  Farore rests beside Link on the waves; Loomi soars back up!
  PHA                                   ; push raw timer
  CMP.b #45 : BCC .departing
    SEC : SBC.b #45                     ; 0..74 above KORL
    REP #$20
    AND.w #$00FF : ASL A                ; 0..148 px above landing
    STA.b $0A                           ; Farore Y offset above landing
    STA.b $0C                           ; Loomi Y offset above landing
    BRA .offsets_ready

  .departing
  LDA.b #45 : SEC : SBC 1,S             ; 1..44 departure
  REP #$20
  AND.w #$00FF
  STA.b $0A : ASL A : CLC : ADC.b $0A   ; 3*(45-tmr) soar speed
  STA.b $0C                           ; Loomi rises upward
  LDA.w #$0000 : STA.b $0A              ; Farore stays landed beside KORL!

  .offsets_ready
  ; Common landing anchor: X_base = LinkScreenX + 20, Y_base = LinkScreenY
  LDA.b $00 : CLC : ADC.w #20 : STA.b $0E
  SEP #$20
  PLA                                   ; discard timer
  LDY.w #$01FC

  ; Emit back-to-front (DEY #4 -> lower OAM slot draws IN FRONT):
  ; 1. Cumulus Cloud Left Puff ($C2, SP-4 $39) under Farore
  REP #$20
  LDA.b $0E : INC : STA.b $04
  LDA.b $02 : SEC : SBC.w #$0002 : SEC : SBC.b $0C : STA.b $06
  SEP #$20
  LDA.b #$C2 : STA.b $08
  LDA.b #$39 : STA.b $09
  JSR .emit16

  ; 2. Cumulus Cloud Right Puff ($C2, SP-4 H-flip $79) under Loomi
  REP #$20
  LDA.b $0E : CLC : ADC.w #13 : STA.b $04
  LDA.b $02 : SEC : SBC.w #$0002 : SEC : SBC.b $0C : STA.b $06
  SEP #$20
  LDA.b #$C2 : STA.b $08
  LDA.b #$79 : STA.b $09
  JSR .emit16

  ; 3. Farore Lower ($EA, SP-5 $3B) at (X_base, LinkY - 1 - FaroreUp)
  REP #$20
  LDA.b $0E : STA.b $04
  LDA.b $02 : DEC : SEC : SBC.b $0A : STA.b $06
  SEP #$20
  LDA.b #$EA : STA.b $08
  LDA.b #$3B : STA.b $09
  JSR .emit16

  ; 4. Farore Upper ($E8, SP-5 $3B) at (X_base, LinkY - 13 - FaroreUp)
  REP #$20
  LDA.b $0E : STA.b $04
  LDA.b $02 : SEC : SBC.w #13 : SEC : SBC.b $0A : STA.b $06
  SEP #$20
  LDA.b #$E8 : STA.b $08
  LDA.b #$3B : STA.b $09
  JSR .emit16

  ; 5. Cloud-Rider Loomi ($C0, SP-6 $3D) LAST (frontmost slot, unobstructed face)
  REP #$20
  LDA.b $0E : CLC : ADC.w #15 : STA.b $04
  LDA.b $02 : SEC : SBC.w #16 : SEC : SBC.b $0C : STA.b $06
  SEP #$20
  LDA.b #$C0 : STA.b $08
  LDA.b #$3D : STA.b $09
  JSR .emit16
  PLY
  RTL

  ; Emits one 16x16 OAM entry by scanning downward from Y ($01FC..$0100) for an unused
  ; $F0 slot so all 4 sprites render without colliding with KORL's 9 OAM slots. Returns M=8, X=16.
  .emit16
  .find_slot
  CPY.w #$0100 : BCC .skip_slot
  LDA.w $0801, Y : CMP.b #$F0 : BEQ .slot_ok
    DEY #4
    BRA .find_slot
  .slot_ok
  REP #$20
  LDA.b $06 : CLC : ADC.w #$0010 : CMP.w #$0100 : BCS .skip_slot
  LDA.b $04 : CMP.w #$0100 : BCC .x_ok
  CMP.w #$FFF1 : BCC .skip_slot
    LDA.w #$0003 : BRA .do_write
  .x_ok
    LDA.w #$0002
  .do_write
  PHA                                   ; push 16-bit ext byte ($02 or $03)
  SEP #$20
  LDA.b $04 : STA.w $0800, Y
  LDA.b $06 : STA.w $0801, Y
  LDA.b $08 : STA.w $0802, Y
  LDA.b $09 : STA.w $0803, Y
  REP #$20
  TYA : LSR #2 : TAX
  SEP #$20
  PLA : STA.w $0A20, X : PLA            ; low byte stored, pull high byte cleanly!
  DEY #4
  RTS
  .skip_slot
  SEP #$20
  RTS
}

SkyD8_LoomiDrop4bpp:
  incbin "Data/graphics/sprites/sky_d8_loomi_drop.4bpp"
SkyD8_LoomiSp5Pal:
  incbin "Data/graphics/sprites/gF7_loomi_sp5_green.pal"
SkyD8_LoomiCloudPal:
  incbin "Data/graphics/sprites/gF7_loomi_sp2_cloud.pal"

SkyD8_SanctCloudTop:
  db $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $01, $00, $03, $01
  db $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $01, $00
  db $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $F0, $00, $A8, $A0, $57, $50
  db $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $A0, $50, $50, $A8
  db $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $0F, $00, $1A, $0A, $F5, $15
  db $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $0A, $05, $15, $0A
  db $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $03, $00, $86, $02, $7D, $05
  db $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $02, $01, $05, $82
  db $48, $37, $64, $1A, $30, $00, $09, $01, $0F, $07, $05, $01, $04, $03, $08, $07
  db $3F, $00, $3F, $00, $0F, $00, $05, $02, $07, $00, $01, $02, $03, $00, $07, $00
  db $55, $7F, $EB, $7F, $F7, $FF, $55, $55, $FF, $FF, $DD, $DD, $00, $FF, $A8, $FF
  db $FF, $00, $FF, $00, $FF, $00, $55, $AA, $FF, $00, $DD, $22, $FF, $00, $FF, $00
  db $D6, $FE, $55, $55, $FF, $FF, $55, $55, $FF, $FF, $DD, $DD, $00, $FF, $A8, $FF
  db $FE, $01, $55, $AA, $FF, $00, $55, $AA, $FF, $00, $DD, $22, $FF, $00, $FF, $00
  db $F5, $FF, $FA, $FF, $57, $FF, $FD, $FD, $57, $FF, $AD, $FD, $00, $FF, $8A, $FF
  db $FF, $00, $FF, $00, $FF, $00, $FD, $02, $FF, $00, $FD, $02, $FF, $00, $FF, $00
  db $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00
  db $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00
  db $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00
  db $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00
  db $6E, $11, $5D, $22, $7F, $00, $7F, $00, $51, $00, $62, $00, $40, $00, $40, $00
  db $3F, $00, $3F, $00, $3F, $00, $3F, $00, $3F, $00, $3F, $00, $3F, $00, $3F, $00
  db $F6, $02, $DD, $24, $FF, $00, $FF, $00, $11, $00, $22, $00, $04, $04, $00, $04
  db $FD, $00, $FB, $00, $FF, $00, $FF, $00, $FF, $00, $FF, $00, $FB, $00, $FB, $00
  db $6F, $10, $DD, $22, $FF, $00, $FF, $00, $11, $00, $22, $00, $00, $00, $00, $00
  db $FF, $00, $FF, $00, $FF, $00, $FF, $00, $FF, $00, $FF, $00, $FF, $00, $FF, $00
  db $E6, $81, $FD, $02, $FF, $00, $FF, $00, $11, $00, $22, $00, $40, $40, $00, $40
  db $7F, $00, $FF, $00, $FF, $00, $FF, $00, $FF, $00, $FF, $00, $BF, $00, $BF, $00

SkyD8_SanctCloudBot:
  db $03, $01, $05, $03, $07, $01, $0D, $07, $37, $0F, $7B, $3F, $55, $3F, $6A, $3F
  db $01, $00, $03, $00, $03, $00, $07, $00, $0F, $00, $3F, $00, $3F, $00, $3F, $00
  db $FE, $FE, $F8, $FE, $DA, $FE, $FD, $F9, $DE, $7E, $FF, $BF, $5D, $FF, $FF, $7F
  db $FE, $01, $FE, $01, $FE, $01, $FD, $02, $FE, $01, $FF, $00, $FF, $00, $FF, $00
  db $BF, $BF, $1F, $7F, $BD, $BF, $7F, $7F, $77, $FE, $FF, $FE, $54, $FE, $6D, $7D
  db $BF, $40, $7F, $80, $BF, $40, $7F, $80, $FF, $00, $FF, $00, $FE, $01, $7D, $82
  db $EF, $EF, $87, $FF, $AD, $E7, $D7, $9F, $AF, $2F, $5F, $5F, $B5, $BF, $7F, $7F
  db $EF, $10, $FF, $00, $EF, $10, $DF, $20, $AF, $50, $5F, $A0, $BF, $40, $7F, $80
  db $38, $07, $40, $3F, $7A, $05, $71, $0E, $56, $01, $45, $02, $3F, $18, $27, $10
  db $0F, $00, $3F, $00, $3F, $00, $3F, $00, $3F, $00, $3F, $00, $07, $00, $1F, $00
  db $00, $FF, $00, $FF, $22, $DD, $11, $EE, $EC, $11, $55, $A8, $FF, $02, $FD, $00
  db $FF, $00, $FF, $00, $FF, $00, $FF, $00, $FF, $00, $FF, $00, $FD, $00, $FF, $00
  db $00, $FF, $00, $FF, $22, $DD, $11, $EE, $EE, $11, $55, $AA, $FF, $00, $FF, $00
  db $FF, $00, $FF, $00, $FF, $00, $FF, $00, $FF, $00, $FF, $00, $FF, $00, $FF, $00
  db $80, $7F, $00, $FF, $22, $DD, $11, $EE, $8E, $11, $15, $8A, $BF, $20, $9F, $00
  db $FF, $00, $FF, $00, $FF, $00, $FF, $00, $FF, $00, $FF, $00, $DF, $00, $FF, $00
  db $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00
  db $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00
  db $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00
  db $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00
  db $6E, $2E, $55, $35, $3F, $1F, $2F, $1F, $19, $07, $07, $00, $00, $00, $00, $00
  db $11, $00, $0A, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00
  db $EA, $EE, $51, $57, $F9, $FF, $F6, $F9, $59, $E0, $E0, $00, $00, $00, $00, $00
  db $11, $00, $A8, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00
  db $EE, $EE, $55, $55, $FF, $FF, $FF, $FF, $95, $7E, $7E, $00, $00, $00, $00, $00
  db $11, $00, $AA, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00
  db $AE, $EE, $15, $75, $9F, $FF, $6F, $9F, $99, $07, $07, $00, $00, $00, $00, $00
  db $11, $00, $8A, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00

SkyD8_SanctCloudPal:
  dw $0000, $2CA5, $4948, $620C, $72B0, $7B35, $7F99, $7FDD, $7FFF, $6BDF, $4F5E, $36BB, $2A17, $7B51, $7FD8, $7FFF

SkyD8_EssenceEnd:
print "Bank6A SkyD8 8th Essence End:    ", pc, " (used ", dec(SkyD8_EssenceEnd-SkyD8_EssenceStart), " B / 4096 B)"
assert pc() <= $6AF000, "Bank $6A SkyD8 8th Essence exceeded $6AE000-$6AEFFF"
pullpc

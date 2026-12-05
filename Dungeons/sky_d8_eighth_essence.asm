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
!SkyD8_PlungeFrames  = 64    ; crisp plunge length; stage 8 (exit to Lyra Sea $A4) follows
!SkyD8_CloudPieces   = 12    ; 16x16 pieces in SkyD8_Cloud* tables (Region B holds 12: at the cap)
SkyD8_Bank00RTL      = $00E33A
if not(defined("SKYD8_LYRA_DROP_DEFINED"))
  !SKYD8_LYRA_DROP_DEFINED = 1
  SkyD8_LyraDropPending = $7F5F36
  SkyD8_ArriveArea      = $7F5F37
endif

; D7 Kydrog escape (scawful 2026-12-05, option 1 + cove A): after Farore's
; crystal scene in room $00A4, Link lands in the $B7 Cresc Sand horseshoe bay,
; tile (20,15), with Farore beside him; the King of Red Lions sails in through
; the bay's west mouth and moors at the water's edge; Farore rises north,
; toward Courage. No cove text until scawful OKs the draft lines.
!D7Cove_Area      = $B7
!D7Cove_BoatStopX = $FFE8 ; moored hull 24 px west of Link (bay water, x 296 on $B7)
!D7Cove_HoldFrames = 40   ; beat with the moored boat before Farore rises
; First meeting with the King of Red Lions at the cove: its own bit (not
; KORL_Unlocked $7EF439, which Flippers already set). Byte $7EF4E1 is the first
; byte of FreeBlock_DreamsTail (Core/sram.asm); the assert fails the build if
; that block is reallocated, so register it in Core/sram.asm when that file is free.
D7Cove_Flags      = $7EF4E1
!D7Cove_MetKoRL   = $01
assert D7Cove_Flags == FreeBlock_DreamsTail, "D7Cove_Flags must be registered in Core/sram.asm"

assert read1($00E33A) == $6B, "SkyD8 Bank $00 RTL trampoline moved"
assert read1($00E772) == $B9 || read1($00E772) == $5C || read1($00E772) == $22, "SkyD8 Decompress_sprite_arbitrary moved"
assert read2($00DFB8) == $0C84, "SkyD8 Do3To4Low16Bit moved"
assert read1($00DEFF) == $AE, "SkyD8 Graphics_IncrementalVRAMUpload moved"
assert read2($1BECC5) == $31C2, "SkyD8 Palettes_Load_SpriteAux1 moved"
assert read1($0DBA80) == $A0, "SkyD8 SpriteDraw_AllocateOAMFromRegionA moved"
assert read1($05E219) == $8D, "SkyD8 Sprite_ShowMessageUnconditional moved"

; Module10_00_OpenIris ($029AE6): JSL IrisSpotlight_open ($00F295).
; Intercepts D8 sky plunge arrival into OW $A4 to skip iris + water-walk and launch choreography.
if read4($029AE6) != $00000000
  assert read4($029AE6) == $00F29522, "Module10_00_OpenIris JSL IrisSpotlight_open moved"
endif
pushpc
org $029AE6 ; @hook module=Dungeons name=SkyD8_Module10OpenGate kind=jsl target=SkyD8_Module10OpenGate expected_m=8 expected_x=8 expected_exit_m=8 expected_exit_x=8 protected_size=4
  JSL SkyD8_Module10OpenGate
assert pc() == $029AEA
pullpc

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

  ; Inject LOW-4bpp Crystal ($CE/$CF/$DE/$DF), hollow 8th socket ($EE/$EF/$FE/$FF),
  ; and dissolving cloud wisp ($E0/$E1/$F0/$F1) into unused 2x2 blocks of Sheet $55 ($7F1800..$7F1FFF).
  REP #$30
  LDX.w #$003E
  .copy_crystal_gfx
    LDA.l SkyD8_CrystalLowTop, X : STA.l $7F19C0, X
    LDA.l SkyD8_CrystalLowBot, X : STA.l $7F1BC0, X
    LDA.l SkyD8_SocketLowTop, X  : STA.l $7F1DC0, X
    LDA.l SkyD8_SocketLowBot, X  : STA.l $7F1FC0, X
    LDA.l SkyD8_WispTop, X       : STA.l $7F1C00, X
    LDA.l SkyD8_WispBot, X       : STA.l $7F1E00, X
    DEX : DEX : BPL .copy_crystal_gfx
  ; Pack Minish-Cap 64x48 Sanctuary Cloud + full cumulus puff ($C8/$D8) into $C0..$CD / $D0..$DD ($CE/$DE untouched).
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

  ; Wait until vanilla CrystalMaiden_WaitForCrystalGrowth reaches stage 3+ AND sheet $55 finishes ($0412 >= $10).
  ; Tiles $C0..$DD are already resident in VRAM from D8Boss_LoadGfx, so stages 0..2 render the
  ; Sanctuary Cloud every frame without blinking during the 4f $0412=$0C..$0F upload.
  LDA.w $0D80, X : CMP.b #$03 : BCC .growth_draw
  LDA.w $0412 : CMP.b #$0C : BCC .ceremony_active
  CMP.b #$10 : BCS .ceremony_active
  .growth_draw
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
    JSR SkyD8_PlungeInit_6A
  .p4_tick
  LDA.l SkyD8_RingTimer : CMP.b #!SkyD8_PlungeFrames : BCS .p4_draw
    INC : STA.l SkyD8_RingTimer
    JSR SkyD8_PlungeStep_6A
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
; in Region B OAM slots 0..11 beneath Link's boots (($00,$01), ($02,$03)). M/X=8, DBR=$00.
; Phase 4 plunge choreography:
;   t  0      speech open: 100% solid static cloud
;   t  1..7   rumble beat: 100% solid intact cloud with subtle +/-1px whole-cloud shudder
;             (ZERO premature split or empty seam under stationary Link!)
;   t  8..27  synchronized with Link dropping at t=8: puffs outward radially into 12 staggered
;             Minish-Cap cumulus puffs ($C8), shrinking smoothly to soft wisps ($E0) and
;             evaporating cleanly by t=28 (ZERO rigid vertical columns, ZERO parity strobe).
SkyD8_DrawSanctuaryCloud:
{
  LDA.l SkyD8_RingPhase : CMP.b #!SkyD8_PlungePhase : BNE .draw_intact_static
    LDA.l SkyD8_RingTimer
    BEQ .draw_intact_static             ; t=0 (speech open): solid, zero shudder
    CMP.b #8 : BCS .draw_burst          ; t>=8: synchronized cloudburst + drop
      ; t=1..7: keep all 12 pieces locked solid with whole-cloud +/-1px rumble shudder.
      TAX
      REP #$20
      LDA.b $00 : PHA                   ; preserve caller base screen X
      SEP #$20
      LDA.l SkyD8_CloudShudder, X
      REP #$20
      AND.w #$00FF : BIT.w #$0080 : BEQ + : ORA.w #$FF00 : +
      CLC : ADC.b $00 : STA.b $00
      SEP #$20
      JSR .draw_intact_pieces
      REP #$20
      PLA : STA.b $00
      SEP #$20
      RTS

  .draw_intact_static
  JMP .draw_intact_pieces

  .draw_intact_pieces
  LDY.b #$00
  .intact_loop
    PHY
    TYX
    REP #$20
    LDA.l SkyD8_CloudDX, X : AND.w #$00FF : BIT.w #$0080 : BEQ + : ORA.w #$FF00 : +
    CLC : ADC.b $00 : STA.b $04
    LDA.l SkyD8_CloudDY, X : AND.w #$00FF : BIT.w #$0080 : BEQ + : ORA.w #$FF00 : +
    CLC : ADC.b $02 : STA.b $06
    SEP #$20
    LDA.l SkyD8_CloudChr, X : STA.b $08
    LDA.l SkyD8_CloudProps, X
    JSR SkyD8_WriteCustomTileSlot
    PLY
    INY : CPY.b #!SkyD8_CloudPieces : BCC .intact_loop
  RTS

  .draw_burst
  SEC : SBC.b #8                        ; dt = t - 8
  CMP.b #20 : BCC .burst_go
    RTS                                 ; all 12 wisps cleanly dissolved by t=28 (dt=20)
  .burst_go
  STA.b $0A                             ; $0A = dt (0..19)
  LDY.b #$00
  .burst_loop
    TYX
    LDA.b $0A : CMP.l SkyD8_CloudLife, X : BCS .burst_next
      PHY
      ; Screen X = baseX + CloudBurstDX[i] + sign(VelX) * ((|VelX| * dt) >> 2)
      LDA.l SkyD8_CloudVelX, X
      JSR .scale_vel                    ; returns M=16, X=8, A = signed ddx
      STA.b $04
      TYX
      LDA.l SkyD8_CloudBurstDX, X : AND.w #$00FF : BIT.w #$0080 : BEQ + : ORA.w #$FF00 : +
      CLC : ADC.b $04 : CLC : ADC.b $00 : STA.b $04

      ; Screen Y = baseY + CloudBurstDY[i] + sign(VelY) * ((|VelY| * dt) >> 2)
      SEP #$20
      LDA.l SkyD8_CloudVelY, X
      JSR .scale_vel                    ; returns M=16, X=8, A = signed ddy
      STA.b $06
      TYX
      LDA.l SkyD8_CloudBurstDY, X : AND.w #$00FF : BIT.w #$0080 : BEQ + : ORA.w #$FF00 : +
      CLC : ADC.b $06 : CLC : ADC.b $02 : STA.b $06

      SEP #$20
      ; Morph full cumulus puff ($C8) -> soft dissolving wisp ($E0) once dt >= CloudShrink[i]
      LDA.b $0A : CMP.l SkyD8_CloudShrink, X : BCS .use_wisp
        LDA.b #$C8 : BRA .chr_ok
      .use_wisp
        LDA.b #$E0
      .chr_ok
      STA.b $08
      LDA.l SkyD8_CloudProps, X
      JSR SkyD8_WriteCustomTileSlot
      PLY
    .burst_next
    INY : CPY.b #!SkyD8_CloudPieces : BCC .burst_loop
  RTS

  ; Computes signed 16-bit displacement = sign(vel) * ((|vel| * dt) >> 2).
  ; Entry: M=8, X=8, A = signed vel (-12..+12), $0A = dt (0..19). Preserves Y.
  ; Exit:  M=16, X=8, A = signed 16-bit disp. Clobbers X, $0B, $0C, $0D.
  .scale_vel
    STA.b $0C                           ; save sign in bit 7
    BPL +
      EOR.b #$FF : INC A                ; A = |vel| (0..12)
    +
    STA.b $0D                           ; multiplier
    LDA.b $0A : STA.b $0B               ; shifted multiplicand (max 19*8=152 <= 255)
    LDA.b #$00                          ; 8-bit product (max 9*19=171 <= 255)
    .sv_bit
      LSR.b $0D : BCC .sv_no_add
        CLC : ADC.b $0B
      .sv_no_add
      ASL.b $0B
      LDX.b $0D : BNE .sv_bit
    LSR #2                              ; unsigned magnitude (0..42)
    BIT.b $0C : BPL .sv_pos
      REP #$20
      AND.w #$00FF : EOR.w #$FFFF : INC A
      RTS
    .sv_pos
    REP #$20
    AND.w #$00FF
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
SkyD8_CloudShudder:
  db  0,  1,  1, -1, -1,  1, -1,  0     ; t=0..7 subtle whole-cloud rumble
SkyD8_CloudBurstDX:
  db -24,  -6,   6,  24                 ; staggered organic start offsets (full footprint at dt=0)
  db -25,  -6,   6,  25
  db -24,  -6,   6,  24
SkyD8_CloudBurstDY:
  db   5,   3,   5,   3
  db  18,  22,  19,  22
  db  34,  37,  35,  34
SkyD8_CloudVelX:
  db  -7,  -4,   4,   7                 ; quarter-px/f radial outward billowing velocities
  db  -9,  -5,   5,   9
  db  -7,  -4,   4,   7
SkyD8_CloudVelY:
  db  -4,  -3,  -3,  -4
  db  -1,   1,  -1,   1
  db   3,   4,   4,   3
SkyD8_CloudShrink:
  db  11,   6,   6,  10                 ; dt when cumulus puff ($C8) shrinks to wisp ($E0)
  db  13,   5,   5,  12
  db  10,   7,   7,  11
SkyD8_CloudLife:
  db  18,  11,  12,  17                 ; dt when wisp cleanly evaporates (inner first, all <=20)
  db  20,  10,  11,  19
  db  16,  12,  13,  17

; ------------------------------------------------------------------------------
; Bank $6A Room $0096 Plunge Sequence (64 frames, hides BG1 crystal, $13: 15->0)
; ------------------------------------------------------------------------------

; JSR from SkyD8_EssenceDraw .phase4 on frame 0. Entry/Exit: M=8, X=8, DBR=$00.
SkyD8_PlungeInit_6A:
{
  LDA.b $99 : STA.l SkyD8_Saved99
  LDA.b $9A : STA.l SkyD8_Saved9A
  LDA.b $9C : STA.l SkyD8_Saved9C
  LDA.b $9D : STA.l SkyD8_Saved9D
  LDA.b $9E : STA.l SkyD8_Saved9E
  LDA.b #$01 : STA.l SkyD8_FlashSaved
  STA.w $02E4                           ; freeze player input through the plunge
  ; Hide BG1 crystal layer (both main $1C and subscreen $1D) so no crystal ghost lingers during the fall.
  LDA.b $1C : AND.b #$FE : STA.b $1C
  STZ.b $1D
  ; Floor Link's 4 collision columns in $7F2000/$7F3000 so Link never hits a room wall falling.
  REP #$30
  LDA.b $22 : CLC : ADC.w #$0008 : AND.w #$01FF
  LSR #3 : DEC #2 : AND.w #$003F : TAX
  LDY.w #$0040
  .row
    LDA.w #$0000
    STA.l $7F2000, X : STA.l $7F2002, X
    STA.l $7F3000, X : STA.l $7F3002, X
    TXA : CLC : ADC.w #$0040 : TAX
    DEY : BNE .row
  SEP #$30
  RTS
}

; JSR from SkyD8_EssenceDraw .phase4 on timer 1..64. Entry/Exit: M=8, X=8, DBR=$00.
;   t  1..7   Intact Sanctuary Cloud rumbles (SFX2.2D at t=1); Link stands solidly on top
;   t  8..27  Link leaps (SFX2.20) and tumbles immediately (DOWN->LEFT->UP->RIGHT) in sync
;             with the cloud billowing outward into cumulus wisps, hiding above bottom HUD (Y>=186)
;   t 20..51  Black backdrop deepens into Lyra Sea ocean blue
;   t 48..63  Smooth brightness ramp $13: 15 -> 0 (reaches true black before Stage 8 exit)
SkyD8_PlungeStep_6A:
{
  LDA.l SkyD8_RingTimer
  CMP.b #1 : BNE .chk_fall
    LDA.b #$2D : STA.w $012E            ; SFX2.2D low wind rumble during anticipation beat
    BRA .color
  .chk_fall
  CMP.b #8 : BCC .color
  BNE .fall
    LDA.b #$20 : STA.w $012E            ; SFX2.20 leap right as cloud gives way
  .fall
  LDA.l SkyD8_RingTimer : SEC : SBC.b #6 : LSR #2 : INC
  CMP.b #$06 : BCC + : LDA.b #$06 : +
  REP #$20
  AND.w #$00FF : CLC : ADC.b $20 : STA.b $20
  SEC : SBC.b $E8 : CMP.w #186
  SEP #$20
  BCC .tumble
    LDA.b #$0C : STA.b $4B              ; hide Link cleanly above bottom status bar
  .tumble
  LDA.l SkyD8_RingTimer : SEC : SBC.b #8 : LSR #2 : AND.b #$03 : TAX
  LDA.l SkyD8_TumbleDir_6A, X : STA.b $2F

  .color
  LDA.l SkyD8_RingTimer : SEC : SBC.b #20 : BCC .bright
  CMP.b #$1F : BCC + : LDA.b #$1F : +
  PHA
  LDA.l SkyD8_Saved99 : AND.b #$FD : STA.b $99
  LDA.b #$20 : STA.b $9A                ; add fixed color to backdrop only
  LDA.b #$20 : STA.b $9C                ; red = 0
  PLA
  PHA : LSR #2 : ORA.b #$40 : STA.b $9D ; green = k/4
  PLA : ORA.b #$80 : STA.b $9E          ; blue = k

  .bright
  LDA.l SkyD8_RingTimer : CMP.b #48 : BCC .done
  LDA.b #63 : SEC : SBC.l SkyD8_RingTimer
  BCS + : LDA.b #$00 : +
  CMP.b #$10 : BCC + : LDA.b #$0F : +
  STA.b $13
  .done
  RTS
}

SkyD8_TumbleDir_6A:
  db $02, $04, $00, $06                 ; down, left, up, right

; Entry from SkyD8_BossExit ($00F959) for Sky Room $0096 (M=8, X=8).
; Seeds the native Module08 exit cache ($7EC140-$7EC171) for Lyra Sea OW $A4
; tile (14,25) = world ($08E0,$0990), arms SkyD8_LyraDropPending = $A4,
; performs instant full heart/magic refill, and enters Module $16 sub $04
; ($13=$01 -> 1-frame native teardown via Module16_04_FadeAndEnd -> Module $08),
; eliminating the 115-frame dark spin wait of Module $16 sub $00..$03.
SkyD8_LyraSeaDropExit:
{
  PHP : PHB
  SEP #$30
  PEA $0000 : PLB : PLB
  LDA.b #$A4 : STA.l SkyD8_LyraDropPending
  REP #$30
  LDX.w #$0030
  .copy_cache
    LDA.l SkyD8_LyraDrop_Cache, X : STA.l $7EC140, X
    DEX #2 : BPL .copy_cache
  ; D7_LyraCoveExit joins here (M=16 X=16, PHP/PHB pushed, DBR=$00).
  .tail
  LDA.w #$0000
  STA.w $0696
  STA.w $0698
  SEP #$30
  LDA.b #$7F : STA.b $A0
  LDA.b #$01 : STA.b $A1
  ; Instant full heart & magic refill (replaces slow Module16_01/02 refill ticks).
  LDA.l $7EF36C : STA.l $7EF36D
  LDA.b #$80    : STA.l $7EF36E
  ; Clear pending refill counters + ITEMGET HUD-lock ($0200/$020A) so Module08's
  ; RefillLogic_long refreshes full hearts/magic and clears dungeon keys ($7EF36F=$FF).
  LDA.b #$00 : STA.l $7EF372 : STA.l $7EF373
  STZ.w $0200 : STZ.w $020A
  ; Shut down Sprite_AB_CrystalMaiden's 3D Polyhedral IRQ thread before Module $08
  ; ($012A cleared BEFORE $4200 so any intervening NMI takes NMI_NoIRQThread).
  STZ.w $012A : STZ.w $1F0C : STZ.w $1F00
  LDA.b #$81 : STA.w $4200 : LDA.w $4211
  STZ.b $3A : STZ.b $3C : STZ.w $0372 : STZ.w $03EF
  LDA.b #$F1 : STA.w $012C : STA.w $0130 ; smooth dungeon music fade
  ; Enter Module $16 sub $04 ($13=1): next frame runs Module16_04_FadeAndEnd
  ; (Palette_RevertTranslucencySwap + EnableForceBlank + Module $08) in 1 frame!
  LDA.b #$16 : STA.b $10
  LDA.b #$08 : STA.w $010C
  LDA.b #$04 : STA.b $11
  STZ.b $B0
  LDA.b #$01 : STA.b $13
  PLB : PLP
  RTL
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

; Entry from SkyD8_BossExit ($00F959) for D7 room $00A4 (M=8, X=8), after
; Farore's crystal scene (stage 8, CrystalMaiden_KickOutOfDungeon). Seeds the
; exit cache for the OW $B7 cove, arms SkyD8_LyraDropPending = $B7 (picked up
; by SkyD8_Module10OpenGate) and joins the D8 exit tail: refill, maiden IRQ
; teardown, music fade, Module $16 sub $04 -> Module $08.
D7_LyraCoveExit:
{
  PHP : PHB
  SEP #$30
  PEA $0000 : PLB : PLB
  LDA.b #!D7Cove_Area : STA.l SkyD8_LyraDropPending
  REP #$30
  LDX.w #$0030
  .copy_cache
    LDA.l D7Cove_Cache, X : STA.l $7EC140, X
    DEX #2 : BPL .copy_cache
  JMP SkyD8_LyraSeaDropExit_tail
}

; $32-byte exit cache for Lyra Sea OW $B7 (Small 32x32, origin X $0E00 Y $0C00),
; tile (20,15) -> Link ($0F40,$0CF0) on the inner shore of the horseshoe bay.
; The tail sets $A0/$A1 = $017F (>= $0124), so LoadCachedEntranceProperties
; does not lift Link by $10. Scroll = Link - $78; triggers = Link +$1F/+7;
; $84 = (scrollY & $1F0) << 3 | (scrollX & $1F0) >> 3 (same rule as the Goron
; checkpoint and bar caches). Bounds are recomputed from the Pool tables.
D7Cove_Cache:
  dw $00B7, $0016               ; Area $B7, main/subscreen
  dw $0C78, $0EC8               ; Scroll Y, Scroll X
  dw $0CF0, $0F40               ; Link Y, Link X
  dw $00B7, $0398               ; Area $B7, tilemap origin
  dw $0D0F, $0F47               ; Camera triggers Y/X
  dw $0C00, $0D1E, $0E00, $0F00 ; Small 32x32 camera bounds $0600-$0606
  dw $0B20, $0E00, $0D00, $1000 ; Transition bounds $0610-$0616
  dw $2000, $0000               ; Graphics bytes $0AA0-$0AA3 (reloaded by Pool)
  dw $0000                      ; Unused cache word
  dw $0000, $0000, $0000, $0000 ; Fresh scroll modifiers
assert pc()-D7Cove_Cache == $32

; Minish-Cap 64x48 Sanctuary Cloud ($C0/$C2 top, $CA/$CC mid, $C4/$C6 bottom — synced
; with Sprites/Bosses/d8_gyorg_obj.4bpp for zero boss->ceremony pop) + full 16x16
; cumulus puff in slot $C8/$D8 (replaces unused blast slot during ceremony).
SkyD8_SanctCloudTop:
  db $0F, $00, $3F, $00, $7F, $20, $7F, $00, $FF, $40, $FF, $00, $DB, $1B, $DF, $1E
  db $0F, $00, $30, $00, $40, $00, $40, $00, $80, $00, $80, $00, $E4, $00, $E0, $00
  db $87, $00, $EF, $00, $FF, $00, $EF, $00, $FF, $00, $FF, $00, $FF, $00, $FF, $00
  db $87, $00, $68, $00, $10, $00, $10, $00, $00, $00, $00, $00, $00, $00, $00, $00
  db $87, $00, $CF, $04, $FF, $00, $DF, $00, $FF, $00, $FF, $00, $FF, $00, $FF, $00
  db $87, $00, $48, $00, $30, $00, $20, $00, $00, $00, $00, $00, $00, $00, $00, $00
  db $E1, $00, $F3, $20, $FF, $00, $FB, $00, $FF, $00, $FF, $00, $FF, $00, $FF, $00
  db $E1, $00, $12, $00, $0C, $00, $04, $00, $00, $00, $00, $00, $00, $00, $00, $00
  db $6F, $00, $2F, $00, $0F, $08, $0F, $08, $07, $04, $27, $06, $78, $00, $73, $02
  db $70, $00, $30, $00, $10, $00, $10, $00, $18, $00, $38, $00, $7F, $00, $7C, $00
  db $FF, $00, $FF, $00, $FF, $00, $FF, $00, $FF, $18, $FF, $3F, $1F, $07, $FF, $31
  db $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $E0, $00, $00, $00
  db $FF, $00, $FF, $00, $FF, $00, $FF, $60, $FF, $F8, $FF, $FF, $FF, $FE, $FF, $FC
  db $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00
  db $FF, $00, $FF, $00, $FF, $00, $FF, $06, $FF, $1F, $FF, $FF, $FF, $7F, $FF, $3F
  db $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00
  db $0E, $00, $1F, $00, $3F, $00, $7F, $20, $7F, $00, $FF, $40, $FF, $00, $FF, $00
  db $0E, $00, $11, $00, $20, $00, $40, $00, $40, $00, $80, $00, $80, $00, $80, $00
  db $00, $00, $E0, $00, $F0, $00, $F8, $00, $FC, $08, $FE, $00, $FF, $02, $FF, $00
  db $00, $00, $E0, $00, $10, $00, $08, $00, $04, $00, $02, $00, $01, $00, $01, $00
  db $6F, $00, $6F, $00, $6F, $00, $6F, $00, $2F, $00, $0F, $08, $0F, $08, $07, $04
  db $70, $00, $70, $00, $70, $00, $70, $00, $30, $00, $10, $00, $10, $00, $18, $00
  db $FF, $00, $FF, $00, $FF, $00, $FF, $00, $FF, $00, $FF, $00, $FF, $00, $FF, $00
  db $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00
  db $FF, $00, $FF, $00, $FF, $00, $FF, $00, $FF, $00, $FF, $00, $FF, $00, $FF, $00
  db $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00
  db $FF, $00, $FF, $00, $FF, $00, $FF, $00, $FF, $00, $FF, $00, $FF, $00, $FF, $00
  db $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00

SkyD8_SanctCloudBot:
  db $DF, $1C, $7F, $18, $7F, $18, $3F, $18, $3F, $18, $6F, $00, $6F, $00, $6F, $00
  db $E0, $00, $60, $00, $60, $00, $20, $00, $20, $00, $70, $00, $70, $00, $70, $00
  db $FF, $00, $FF, $00, $FF, $00, $FF, $00, $FF, $00, $FF, $00, $FF, $00, $FF, $00
  db $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00
  db $FF, $00, $FF, $00, $FF, $00, $FF, $00, $FF, $00, $FF, $00, $FF, $00, $FF, $00
  db $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00
  db $FF, $00, $FF, $00, $FF, $00, $FF, $00, $FF, $00, $FF, $00, $FF, $00, $FF, $00
  db $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00
  db $37, $04, $3F, $08, $7C, $38, $FD, $39, $BC, $00, $42, $DC, $00, $67, $00, $01
  db $38, $00, $30, $00, $47, $00, $C6, $00, $FF, $00, $BF, $00, $67, $00, $01, $00
  db $FF, $18, $F8, $08, $E0, $E0, $F3, $F0, $F7, $F0, $08, $07, $70, $8F, $00, $F8
  db $00, $00, $07, $00, $1F, $00, $0F, $00, $0F, $00, $FF, $00, $FF, $00, $F8, $00
  db $FE, $70, $78, $00, $E0, $00, $80, $00, $C0, $00, $30, $C0, $07, $78, $00, $0F
  db $01, $00, $87, $00, $FF, $00, $FF, $00, $FF, $00, $FF, $00, $7F, $00, $0F, $00
  db $7F, $0E, $1E, $00, $07, $00, $01, $00, $03, $00, $0C, $03, $E0, $1E, $00, $F0
  db $80, $00, $E1, $00, $FF, $00, $FF, $00, $FF, $00, $FF, $00, $FE, $00, $F0, $00
  db $FF, $40, $BF, $20, $5F, $18, $67, $07, $10, $20, $0E, $10, $01, $0E, $00, $00
  db $80, $00, $C0, $00, $60, $00, $78, $00, $3F, $00, $1F, $00, $0F, $00, $00, $00
  db $FF, $02, $FD, $04, $FA, $18, $E6, $E0, $08, $04, $70, $08, $80, $70, $00, $00
  db $01, $00, $03, $00, $06, $00, $1E, $00, $FC, $00, $F8, $00, $F0, $00, $00, $00
  db $27, $06, $63, $03, $61, $01, $61, $01, $63, $03, $67, $06, $27, $04, $2F, $08
  db $38, $00, $7C, $00, $7E, $00, $7E, $00, $7C, $00, $78, $00, $38, $00, $30, $00
  db $FF, $00, $FF, $00, $FF, $00, $FF, $00, $FF, $00, $FF, $00, $FF, $00, $FF, $00
  db $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00
  db $FF, $00, $FF, $00, $FF, $00, $FF, $00, $FF, $00, $FF, $00, $FF, $00, $FF, $00
  db $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00
  db $FF, $00, $FF, $00, $FF, $00, $FF, $00, $FF, $00, $FF, $00, $FF, $00, $FF, $00
  db $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00

; Soft 10x9 dissolving cloud wisp injected at $E0/$E1 ($F0/$F1) for late cloudburst fade.
SkyD8_WispTop:
  db $00, $00, $00, $00, $00, $00, $03, $00, $0F, $00, $1F, $08, $1F, $00, $1F, $08
  db $00, $00, $00, $00, $00, $00, $03, $00, $0C, $00, $10, $00, $10, $00, $10, $00
  db $00, $00, $00, $00, $00, $00, $80, $00, $E0, $00, $F0, $20, $F0, $00, $F0, $20
  db $00, $00, $00, $00, $00, $00, $80, $00, $60, $00, $10, $00, $10, $00, $10, $00

SkyD8_WispBot:
  db $0B, $03, $04, $00, $01, $02, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00
  db $0C, $00, $07, $00, $03, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00
  db $A0, $80, $40, $00, $00, $80, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00
  db $60, $00, $C0, $00, $80, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00

; Matches D8Boss_GalePal (Sprites/Bosses/d8_gyorg_obj_gale_sp3.pal) for seamless handoff.
SkyD8_SanctCloudPal:
  dw $0000, $7FFF, $1863, $7FB5, $7F6B, $7A85, $6DC3, $4D02, $6B5B, $62D7, $45D0, $14BB, $4BF8, $13A9, $0EA4, $15A3

SkyD8_EssenceEnd:
print "Bank6A SkyD8 8th Essence End:    ", pc, " (used ", dec(SkyD8_EssenceEnd-SkyD8_EssenceStart), " B / 4096 B)"
assert pc() <= $6AF000, "Bank $6A SkyD8 8th Essence exceeded $6AE000-$6AEFFF"

; ------------------------------------------------------------------------------
; OW $A4 Post-D8 Victory Finale: Link Sky-Drop -> KoRL Left Sail-In -> Solo Farore
; Lives strictly in Bank $6A tail ($6AF800..$6AFFFF, 2048 B, past OOST $6AF000..$6AF7FF).
; ------------------------------------------------------------------------------
org $6AF800 ; @manifest-org-bank=$6A
SkyD8_LyraArriveStart:

; Hook at Module10_00_OpenIris ($029AE6, replaces JSL IrisSpotlight_open).
; Entry: M=8, X=8. Passthrough to $00F295 unless arriving from D8 sky plunge on OW $A4.
; When intercepted: skips 36f iris + 16f walk-on-water, starts Lyra Sea ambiance & music,
; clears hostile OW $A4 sprites, enters Module $09 sub $00 ($11=$FF -> INC $11 = $00),
; and starts Stage 1 of the OW $A4 arrival choreography at brightness 0.
; Pending $B7 (D7 Kydrog escape, D7_LyraCoveExit) is intercepted the same way
; on OW $B7; only Link's pose and the choreography init differ (D7Cove_ArriveInit).
SkyD8_Module10OpenGate:
{
  LDA.l SkyD8_LyraDropPending : BEQ .vanilla
  CMP.b $8A : BNE .vanilla              ; pending names the arrival area
  LDA.b $1B : BNE .vanilla
  LDA.b $8A : CMP.b #$A4 : BEQ .intercept
  CMP.b #!D7Cove_Area : BEQ .intercept
.vanilla
  JML $00F295

.intercept
  PHB : PHX : PHY
  PEA $0000 : PLB : PLB
  LDA.b #$00 : STA.l SkyD8_LyraDropPending
  LDA.b $8A : STA.l SkyD8_ArriveArea
  ; Neutral COLDATA & clear iris HDMA/windows (preserve $99/$9A Lyra Sea water color math).
  LDA.b #$20 : STA.b $9C
  LDA.b #$40 : STA.b $9D
  LDA.b #$80 : STA.b $9E
  STZ.b $96 : STZ.b $97 : STZ.b $98
  STZ.b $1E : STZ.b $1F : STZ.b $9B
  STZ.w $420C : STZ.w $03EF : STZ.w $069A
  ; Clear trailing Polyhedral IRQ thread state ($1F00=1 written at $1ECE35 after
  ; CrystalMaiden_KickOutOfDungeon returns) and ensure HUD/RefillLogic is unlocked.
  STZ.w $012A : STZ.w $1F0C : STZ.w $1F00
  STZ.w $0200 : STZ.w $020A
  LDA.b #$81 : STA.w $4200 : LDA.w $4211
  ; Start Lyra Sea OW $A4 ambiance & queued music (matches Overworld/music_cache.asm $00F401).
  LDX.b $8A
  if defined("OverworldMusicCache")
    LDA.l !OverworldMusicCache, X
  else
    LDA.l $7EC900, X
  endif
  LSR #4 : STA.w $012D
  LDA.w $0132 : CMP.b #$FF : BEQ .no_song
    STA.w $012C
.no_song
  ; Clear all 16 OW sprite slots so no hostile enemy spawns onto the ending.
  LDX.b #$0F
.clr_spr
    STZ.w $0DD0, X
    DEX : BPL .clr_spr
  STZ.b $13                             ; dark frame 0 -> Stage 1 fades in cleanly 0..15
  LDA.b #$01 : STA.w $02E4 : STA.l InCutScene
  LDA.b $8A : CMP.b #$A4 : BEQ .d8_pose
    JSL D7Cove_ArriveInit               ; Link standing on the $B7 sand, Farore beside him
    BRA .enter_module
  .d8_pose
  ; Hide Link above top of screen in full-body pose ($5D=0, $24=116) ready to plunge.
  LDA.b #$03 : STA.b $30
  LDA.b #$0C : STA.b $4B
  STZ.b $5D : STZ.w $0345
  LDA.b #$02 : STA.b $2F
  LDA.b #116 : STA.b $24
  STZ.b $25
  JSL SkyD8_LyraArriveInit
  .enter_module
  ; Enter Module $09 sub $00 directly AFTER Sheet $55 decompress ($029AEA runs INC $11 -> $00).
  LDA.b #$09 : STA.b $10
  LDA.b #$FF : STA.b $11
  STZ.b $B0
  PLY : PLX : PLB
  RTL
}

; Shared helper: loads unmodified Farore Sheet $55 into Slot 3 staging ($7F1800) and
; loads Farore Aux1 palette $03 into OBJ SP-5 target+live ($7EC4A0/$7EC6A0).
; NEVER touches SP-4 (native water splashes) or SP-6 or Slot 3 tiles $C0..$DF (KoRL hull).
; Entry/Exit: M=8, X=8, DBR=$00.
SkyD8_LoadFaroreSheet55:
{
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

  ; Load Farore Aux1 palette $03 -> OBJ SP-5 target ($7EC4A2) and copy live ($7EC6A0..$7EC6BF).
  SEP #$30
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

  REP #$30
  LDX.w #$001E
  .copy_sp5_live
    LDA.l $7EC4A0, X : STA.l $7EC6A0, X
    DEX #2 : BPL .copy_sp5_live
  SEP #$30
  INC.b $15

  LDA.b #$0C : STA.w $0412
  LDA.b #!SkyD8_FaroreSheet : STA.l LASTSPRSET3
  RTS
}

; Initializes full 4-stage OW $A4 arrival choreography (called from SkyD8_Module10OpenGate).
; Entry/Exit: M=8, X=8.
SkyD8_LyraArriveInit:
{
  PHB : PHX : PHY
  PEA $0000 : PLB : PLB
  JSR SkyD8_LoadFaroreSheet55
  LDA.b #$01 : STA.l SkyD8_ArriveStage
  LDA.b #$00 : STA.l SkyD8_ArriveTmr : STA.l SkyD8_FaroreSway
  LDA.b #116 : STA.l SkyD8_LinkDropY
  REP #$20
  LDA.w #$FF60 : STA.l SkyD8_BoatOffX   ; -160 px (fully off-screen LEFT)
  SEP #$20
  LDA.b #160 : STA.l SkyD8_FaroreOffY   ; 160 px above landing (off-screen TOP)
  LDA.b #$FF : STA.l SkyD8_LoomiDropTmr ; compat busy flag for QA drivers
  PLY : PLX : PLB
  RTL
}

; Legacy compat entry (if KORL_FrameTick caught SkyD8_LyraDropPending directly without Module10):
; launches clean Stage 3 solo-Farore descent onto already-mounted KoRL with ZERO SP-4 clobber.
; Entry/Exit: M=8, X=8.
SkyD8_LyraLoomiDropInit:
{
  PHB : PHX : PHY
  PEA $0000 : PLB : PLB
  JSR SkyD8_LoadFaroreSheet55
  LDA.b #$A4 : STA.l SkyD8_ArriveArea
  LDA.b #$03 : STA.l SkyD8_ArriveStage
  LDA.b #$00 : STA.l SkyD8_ArriveTmr : STA.l SkyD8_LinkDropY : STA.l SkyD8_FaroreSway
  LDA.b #148 : STA.l SkyD8_FaroreOffY
  LDA.b #$FF : STA.l SkyD8_LoomiDropTmr
  PLY : PLX : PLB
  RTL
}

; Per-frame OW $A4 arrival choreography driver (called from KORL_FrameTick).
; Entry: M=8, X=8, DBR=$00.
; Exit:  M=8, X=8, DBR=$00; A = KORL action code:
;   0 = no KORL action
;   1 = pre-arm approaching empty KoRL hull at LinkX + BoatOffX (Stage 1, once $0412 >= $10)
;   2 = update approaching empty KoRL hull anchor X = LinkX + BoatOffX (Stage 2)
;   3 = boat reached Link -> unlock, clear anchor, face right, call KORL_Mount (Stage 2->3)
SkyD8_LyraArriveTick:
SkyD8_LyraLoomiDropTick:
{
  ; Finish Sheet $55 incremental VRAM upload ($0412 = $0C..$0F -> $5C00..$5FFF).
  LDA.w $0412 : CMP.b #$0C : BCC .no_vram
  CMP.b #$10 : BCS .no_vram
  LDA.b $16 : ORA.b $14 : BNE .no_vram
    PHX
    JSL $00DEFF
    PLX
  .no_vram

  LDA.b $8A : CMP.b #!D7Cove_Area : BNE .d8_area
    JMP D7Cove_Tick
  .d8_area
  LDA.l SkyD8_ArriveStage
  BEQ .idle_ret
  CMP.b #$01 : BEQ .stage1
  CMP.b #$02 : BEQ .stage2_jmp
  CMP.b #$03 : BEQ .stage3_jmp
  JMP .stage4
.stage2_jmp
  JMP .stage2
.stage3_jmp
  JMP .stage3
.idle_ret
  LDA.b #$00
  RTL

  ; --- Stage 1 (56f): Fade-in 0..15 + Link sky drop 116->0 + Splash! + Water bob ---
  .stage1
  LDA.l SkyD8_ArriveTmr
  CMP.b #$0F : BCC + : LDA.b #$0F : +
  STA.b $13

  ; Wait until t=14 so Lyra Sea fades in cleanly before Link enters from top of viewport.
  LDA.l SkyD8_ArriveTmr : CMP.b #14 : BCC .s1_pre_drop
  BNE .s1_falling
    STZ.b $4B                           ; show full-body Link at top edge (Y = 4)
  .s1_falling
  LDA.l SkyD8_LinkDropY : BEQ .s1_after_drop
    ; Gravity acceleration: vy = min(2 + ((t - 14) >> 2), 7)
    LDA.l SkyD8_ArriveTmr : SEC : SBC.b #14 : LSR #2 : CLC : ADC.b #$02
    CMP.b #$07 : BCC + : LDA.b #$07 : +
    STA.b $00
    LDA.l SkyD8_LinkDropY : SEC : SBC.b $00
    BCC .s1_splash : BEQ .s1_splash
      STA.l SkyD8_LinkDropY
      STA.b $24 : STZ.b $25
      LDA.l SkyD8_ArriveTmr : LSR #2 : AND.b #$03 : TAX
      LDA.l SkyD8_TumbleDir_6A, X : STA.b $2F
      BRA .s1_step_tmr

    .s1_splash
    LDA.b #$00 : STA.l SkyD8_LinkDropY
    STZ.b $24 : STZ.b $25
    LDA.b #$04 : STA.b $5D              ; submerge into deep water!
    LDA.b #$01 : STA.w $0345
    LDA.b #$02 : STA.b $2F              ; face camera/down
    PHX : PHY
    LDA.b #$15 : LDY.b #$00 : JSL $0998FC ; native Ancilla #$15 splash + SFX2.24
    SEP #$30 : PLY : PLX
    LDA.b #$02 : STA.w $011C : STZ.w $011D ; crisp 2px splash impact bump
    BRA .s1_step_tmr

  .s1_pre_drop
  LDA.b #$0C : STA.b $4B
  LDA.b #116 : STA.b $24 : STZ.b $25
  BRA .s1_step_tmr

  .s1_after_drop
  ; Decay splash micro-quake cleanly over 3 frames (t=40..42), then hold 0.
  LDA.l SkyD8_ArriveTmr
  CMP.b #40 : BNE .s1_chk41
    LDA.b #$FE : STA.w $011C : LDA.b #$FF : STA.w $011D
    BRA .s1_step_tmr
  .s1_chk41
  CMP.b #41 : BNE .s1_clr_q
    LDA.b #$01 : STA.w $011C : STZ.w $011D
    BRA .s1_step_tmr
  .s1_clr_q
    STZ.w $011A : STZ.w $011B : STZ.w $011C : STZ.w $011D

  .s1_step_tmr
  LDA.l SkyD8_ArriveTmr : INC : STA.l SkyD8_ArriveTmr
  CMP.b #56 : BCS .s1_to_s2
    ; Return cmd=1 once $0412 >= $10 (t=8..20) so KORL pre-arms empty hull VRAM in Stage 1.
    CMP.b #8 : BCC .s1_cmd0
    CMP.b #21 : BCS .s1_cmd0
      LDA.b #$01 : RTL
    .s1_cmd0
    LDA.b #$00 : RTL

  .s1_to_s2
  LDA.b #$02 : STA.l SkyD8_ArriveStage
  LDA.b #$00 : STA.l SkyD8_ArriveTmr : STA.l SkyD8_FaroreSway
  REP #$20
  LDA.w #$FF60 : STA.l SkyD8_BoatOffX   ; -160 px
  SEP #$20
  LDA.b #160 : STA.l SkyD8_FaroreOffY
  LDA.b #$02 : RTL

  ; --- Stage 2 (~70f): KoRL sails in from off-screen LEFT; Farore starts from TOP at t=22 ---
  .stage2
  LDA.b #$0F : STA.b $13
  STZ.w $011A : STZ.w $011B : STZ.w $011C : STZ.w $011D

  ; Ease KoRL X offset (-160 -> 0): +3 (<-52), +2 (-52..-17), +1 (-16..-1).
  REP #$20
  LDA.l SkyD8_BoatOffX
  CMP.w #$FFCC : BCC .s2_spd3
  CMP.w #$FFF0 : BCC .s2_spd2
    CLC : ADC.w #$0001 : BRA .s2_chk_zero
  .s2_spd2
    CLC : ADC.w #$0002 : BRA .s2_chk_zero
  .s2_spd3
    CLC : ADC.w #$0003
  .s2_chk_zero
  BPL .s2_at_zero
    STA.l SkyD8_BoatOffX
    BRA .s2_boat_done
  .s2_at_zero
    LDA.w #$0000 : STA.l SkyD8_BoatOffX
  .s2_boat_done
  SEP #$20

  ; Bow-wake splashes at t=18, 34, 50 right at KoRL's prow (natural left->center pan!).
  LDA.l SkyD8_ArriveTmr
  CMP.b #18 : BEQ .s2_wake
  CMP.b #34 : BEQ .s2_wake
  CMP.b #50 : BNE .s2_after_wake
  .s2_wake
    REP #$20
    LDA.b $22 : PHA
    CLC : ADC.l SkyD8_BoatOffX : CLC : ADC.w #20 : STA.b $22
    SEP #$20
    PHX : PHY
    LDA.b #$15 : LDY.b #$00 : JSL $0998FC
    SEP #$30 : PLY : PLX
    REP #$20
    PLA : STA.b $22
    SEP #$20
  .s2_after_wake

  ; At t >= 22, solo Farore glides into upper sky (160 -> 68) while KoRL closes in!
  LDA.l SkyD8_ArriveTmr : CMP.b #22 : BCC .s2_step_tmr
    LDA.l SkyD8_FaroreSway : CLC : ADC.b #$02 : STA.l SkyD8_FaroreSway
    LDA.l SkyD8_FaroreOffY : CMP.b #70 : BCC .s2_step_tmr
      SEC : SBC.b #$02 : STA.l SkyD8_FaroreOffY

  .s2_step_tmr
  LDA.l SkyD8_ArriveTmr : INC : STA.l SkyD8_ArriveTmr

  ; Check whether KoRL has reached Link (BoatOffX == 0).
  REP #$20
  LDA.l SkyD8_BoatOffX
  SEP #$20
  ORA.l SkyD8_BoatOffX+1 : BNE .s2_keep_sailing
    LDA.b #$03 : STA.l SkyD8_ArriveStage
    LDA.b #$00 : STA.l SkyD8_ArriveTmr
    LDA.b #$03 : RTL                    ; cmd=3: mount KoRL facing RIGHT now!
  .s2_keep_sailing
  LDA.b #$02 : RTL                      ; cmd=2: update KORL_AnchorX

  ; --- Stage 3 (~46f): Mounted on KoRL, solo Farore glides gently down & lands beside boat ---
  .stage3
  LDA.b #$0F : STA.b $13
  LDA.b #$06 : STA.b $2F                ; Link + KoRL facing RIGHT
  LDA.l SkyD8_FaroreOffY : BEQ .s3_landed
  CMP.b #25 : BCC .s3_slow
    SEC : SBC.b #$02 : STA.l SkyD8_FaroreOffY
    LDA.l SkyD8_FaroreSway : CLC : ADC.b #$02 : STA.l SkyD8_FaroreSway
    BRA .s3_inc
  .s3_slow
    DEC : STA.l SkyD8_FaroreOffY
    LDA.l SkyD8_FaroreSway : INC : STA.l SkyD8_FaroreSway
    LDA.l SkyD8_FaroreOffY : BEQ .s3_landed
  .s3_inc
  LDA.l SkyD8_ArriveTmr : INC : STA.l SkyD8_ArriveTmr
  LDA.b #$00 : RTL

  .s3_landed
  LDA.b #$2B : STA.w $012F              ; bright fairy arrival chime
  LDA.b #$04 : STA.l SkyD8_ArriveStage
  LDA.b #$00 : STA.l SkyD8_ArriveTmr
  LDA.b #$00 : RTL

  ; --- Stage 4 (46f): Framed hero beat (0..33) + smooth sparkle-merge (34..45) -> release ---
  .stage4
  LDA.b #$0F : STA.b $13
  LDA.b #$06 : STA.b $2F
  LDA.l SkyD8_ArriveTmr
  CMP.b #34 : BNE +
    PHA
    LDA.b #$2B : STA.w $012F            ; soft sparkle-merge chime
    PLA
  +
  INC : STA.l SkyD8_ArriveTmr
  CMP.b #46 : BCC .s4_hold
    ; Release cleanly into full player sailing control!
    LDA.b #$00
    STA.l SkyD8_ArriveStage
    STA.l SkyD8_ArriveTmr
    STA.l SkyD8_LoomiDropTmr
    STA.l InCutScene
    STZ.w $02E4
    STZ.w $011A : STZ.w $011B : STZ.w $011C : STZ.w $011D
  .s4_hold
  LDA.b #$00 : RTL
}

; Renders Solo Farore ($E8/$EA, SP-5 $3B, Page 1) + Page 0 8x8 sparkle trail ($8D/$B7, SP-5 $3A)
; across Stages 2, 3, and 4 (called from KORL_FrameEndDockedOam in Stage 2 AND
; KORL_DrawPlayerOam_Long in Stages 3-4).
; Entry/Exit: M=8, X=16, DBR=$00, Y preserved, DP $00/$02 = Link screen X/Y (16-bit).
SkyD8_DrawLyraArrive:
SkyD8_DrawLyraLoomiDrop:
{
  LDA.w $0412 : CMP.b #$10 : BCS + : RTL : +
  LDA.l SkyD8_ArriveStage : CMP.b #$02 : BCS + : RTL : +
  ; Keep Farore hidden off-screen top during early Stage 2 before t=22.
  CMP.b #$02 : BNE .visible
  LDA.l SkyD8_FaroreOffY : CMP.b #156 : BCC .visible
    RTL
  .visible
  PHY

  ; Compute Farore base screen X ($0E) = LinkScreenX + 30 + sway (clean separation beside KoRL prow).
  REP #$20
  LDA.b $00 : CLC : ADC.w #30 : STA.b $0E
  SEP #$20
  LDA.l SkyD8_ArriveStage : CMP.b #$04 : BEQ .x_stage4
    ; Damped sinusoidal sway while descending (full >=28, half 12..27, 0 <12).
    LDA.l SkyD8_FaroreOffY : CMP.b #12 : BCC .x_ready
    LDA.l SkyD8_FaroreSway : LSR #2
    REP #$20
    AND.w #$000F : TAX
    LDA.l SkyD8_SwaySin, X : AND.w #$00FF
    BIT.w #$0080 : BEQ + : ORA.w #$FF00 : +
    SEP #$20
    PHA
    LDA.l SkyD8_FaroreOffY : CMP.b #28 : BCS .sway_full
      ; Arithmetic shift right by 1 for gentle damping near landing
      PLA : CMP.b #$80 : ROR A : BRA .sway_add
    .sway_full
    PLA
    .sway_add
    REP #$20
    AND.w #$00FF : BIT.w #$0080 : BEQ + : ORA.w #$FF00 : +
    CLC : ADC.b $0E : STA.b $0E
    SEP #$20
    BRA .x_ready

  .x_stage4
  LDA.l SkyD8_ArriveTmr : CMP.b #34 : BCC .x_ready
    SEC : SBC.b #34 : ASL A             ; 0..22 px inward glide toward KoRL
    REP #$20
    AND.w #$00FF : STA.b $0A
    LDA.b $0E : SEC : SBC.b $0A : STA.b $0E
    SEP #$20

  .x_ready
  ; Compute Farore base screen Y ($0A) = LinkScreenY - 4 - FaroreOffY (+ gentle Stage 4 bob).
  REP #$20
  LDA.l SkyD8_FaroreOffY : AND.w #$00FF : STA.b $0A
  LDA.b $02 : SEC : SBC.w #$0004 : SEC : SBC.b $0A : STA.b $0A
  SEP #$20
  LDA.l SkyD8_ArriveStage : CMP.b #$04 : BNE .y_ready
  LDA.l SkyD8_ArriveTmr : CMP.b #34 : BCS .y_ready
  AND.b #$10 : BEQ .y_ready
    REP #$20 : INC.b $0A : SEP #$20
  .y_ready

  LDY.w #$01FC

  ; 1) 8x8 emerald-gold Page 0 sparkles ($8D/$B7, SP-5 $3A):
  ;    - Descending (FaroreOffY > 0): 2 gentle trailing sparkles above Farore.
  ;    - Stage 4 merge (t >= 34): 2 expanding sparkle bursts around Farore.
  LDA.l SkyD8_FaroreOffY : BEQ .chk_s4_sparkle
    JMP .emit_trail
  .chk_s4_sparkle
  LDA.l SkyD8_ArriveStage : CMP.b #$04 : BEQ .chk_s4_merge
    JMP .emit_body
  .chk_s4_merge
  LDA.l SkyD8_ArriveTmr : CMP.b #34 : BCS .do_s4_merge
    JMP .emit_body
  .do_s4_merge
    ; Merge sparkle burst: delta = 6 + ((t - 34) >> 1)
    SEC : SBC.b #34 : LSR A : CLC : ADC.b #$06
    REP #$20
    AND.w #$00FF : STA.b $06            ; save spread in $06 temporarily -> move to stack
    PHA
    LDA.b $0E : CLC : ADC.w #$0004 : SEC : SBC 1,S : STA.b $04
    LDA.b $0A : SEC : SBC.w #$0006 : SEC : SBC 1,S : STA.b $06
    SEP #$20
    LDA.b #$8D : STA.b $08 : LDA.b #$3A : STA.b $09 : STZ.b $0C
    JSR .emit_oam
    REP #$20
    LDA.b $0E : CLC : ADC.w #$0004 : CLC : ADC 1,S : STA.b $04
    LDA.b $0A : SEC : SBC.w #$0006 : CLC : ADC 1,S : STA.b $06
    PLA
    SEP #$20
    LDA.b #$B7 : STA.b $08 : LDA.b #$3A : STA.b $09 : STZ.b $0C
    JSR .emit_oam
    BRA .emit_body

  .emit_trail
  LDA.b $1A : AND.b #$07 : SEC : SBC.b #$04
  REP #$20
  AND.w #$00FF : BIT.w #$0080 : BEQ + : ORA.w #$FF00 : +
  PHA                                   ; signed jitter -4..+3
  LDA.b $0E : CLC : ADC.w #$0002 : CLC : ADC 1,S : STA.b $04
  LDA.b $0A : SEC : SBC.w #18 : STA.b $06
  SEP #$20
  LDA.b #$8D : STA.b $08 : LDA.b #$3A : STA.b $09 : STZ.b $0C
  JSR .emit_oam
  REP #$20
  LDA.b $0E : CLC : ADC.w #10 : SEC : SBC 1,S : STA.b $04
  LDA.b $0A : SEC : SBC.w #26 : STA.b $06
  PLA
  SEP #$20
  LDA.b #$B7 : STA.b $08 : LDA.b #$3A : STA.b $09 : STZ.b $0C
  JSR .emit_oam

  .emit_body
  ; During Stage 4 merge (t >= 34), shimmer out gracefully on odd frames.
  LDA.l SkyD8_ArriveStage : CMP.b #$04 : BNE .draw_farore
  LDA.l SkyD8_ArriveTmr : CMP.b #34 : BCC .draw_farore
  LSR A : BCS .done_draw

  .draw_farore
  ; 2) Solo Farore Lower ($EA, SP-5 $3B, 16x16) at (FaroreX, FaroreY - 1)
  REP #$20
  LDA.b $0E : STA.b $04
  LDA.b $0A : DEC : STA.b $06
  SEP #$20
  LDA.b #$EA : STA.b $08 : LDA.b #$3B : STA.b $09 : LDA.b #$02 : STA.b $0C
  JSR .emit_oam

  ; 3) Solo Farore Upper ($E8, SP-5 $3B, 16x16) at (FaroreX, FaroreY - 13)
  REP #$20
  LDA.b $0E : STA.b $04
  LDA.b $0A : SEC : SBC.w #13 : STA.b $06
  SEP #$20
  LDA.b #$E8 : STA.b $08 : LDA.b #$3B : STA.b $09 : LDA.b #$02 : STA.b $0C
  JSR .emit_oam

  .done_draw
  PLY
  RTL

  ; Emits one OAM entry ($0C=0 for 8x8, $0C=2 for 16x16) scanning downward from Y ($01FC..$0100)
  ; for a free $F0 slot. Clips Y cleanly to [-15..239] so top-edge glide-in never wraps.
  ; Entry: M=8, X=16, DBR=$00. Exit: M=8, X=16.
  .emit_oam
  .find_slot
  CPY.w #$0100 : BCC .skip_slot
  LDA.w $0801, Y : CMP.b #$F0 : BEQ .slot_ok
    DEY #4
    BRA .find_slot
  .slot_ok
  REP #$20
  LDA.b $06 : CLC : ADC.w #$000F : CMP.w #$00FF : BCS .skip_slot
  LDA.b $04 : CMP.w #$0100 : BCC .x_pos
  CMP.w #$FFF1 : BCC .skip_slot
    SEP #$20 : LDA.b $0C : ORA.b #$01 : BRA .do_write
  .x_pos
    SEP #$20 : LDA.b $0C
  .do_write
  PHA                                   ; 8-bit ext byte ($00/$01/$02/$03)
  LDA.b $04 : STA.w $0800, Y
  LDA.b $06 : STA.w $0801, Y
  LDA.b $08 : STA.w $0802, Y
  LDA.b $09 : STA.w $0803, Y
  REP #$20
  TYA : LSR #2 : TAX
  SEP #$20
  PLA : STA.w $0A20, X
  DEY #4
  RTS
  .skip_slot
  SEP #$20
  RTS
}

SkyD8_SwaySin:
  db  0,  2,  4,  5,  6,  5,  4,  2,  0, -2, -4, -5, -6, -5, -4, -2

; ------------------------------------------------------------------------------
; D7 Kydrog escape: OW $B7 cove arrival (pending $B7 from D7_LyraCoveExit).
; Runs as ArriveStage 2 throughout, so KORL's docked-hull path draws Farore
; (SkyD8_DrawLyraArrive) beside Link while the empty hull sails in; Link never
; mounts here. D7Cove_Phase reuses SkyD8_LinkDropY (unused outside D8 stage 1):
;   0 wake   32 f fade-in, Link standing on the sand, Farore beside him
;   1 sail   KoRL glides in from the west (-160 -> -24 px) and moors
;   2 hold   !D7Cove_HoldFrames beat
;   3 rise   Farore rises north (toward Courage) in a sparkle trail
;   4 free   KoRL unlocked + D7Cove_MetKoRL; control returns; the boat stays
;            moored beside Link (board with A/R as at any dock)
; ------------------------------------------------------------------------------
D7Cove_Phase = SkyD8_LinkDropY

; JSL from SkyD8_Module10OpenGate (OW $B7). Entry/Exit: M=8, X=8, DBR=$00.
D7Cove_ArriveInit:
{
  PHX : PHY
  STZ.b $4B : STZ.b $5D : STZ.w $0345   ; visible, standing, not swimming
  LDA.b #$04 : STA.b $2F                ; face the bay mouth (west)
  STZ.b $24 : STZ.b $25
  JSR SkyD8_LoadFaroreSheet55
  LDA.b #$02 : STA.l SkyD8_ArriveStage
  LDA.b #$00
  STA.l SkyD8_ArriveTmr : STA.l SkyD8_FaroreSway
  STA.l SkyD8_FaroreOffY : STA.l D7Cove_Phase
  REP #$20
  LDA.w #$FF60 : STA.l SkyD8_BoatOffX   ; -160 px, off-screen west
  SEP #$20
  LDA.b #$FF : STA.l SkyD8_LoomiDropTmr ; busy flag for QA drivers
  PLY : PLX
  RTL
}

; JMP from SkyD8_LyraArriveTick when $8A == $B7. Entry M=8, X=8, DBR=$00.
; Exit RTL with A = KORL command (0 none, 1 pre-arm hull, 2 update hull X).
D7Cove_Tick:
{
  LDA.l SkyD8_ArriveStage : BNE .active
    RTL                                 ; A = 0
  .active
  LDA.l D7Cove_Phase : BEQ .wake
  CMP.b #$01 : BEQ .sail
  CMP.b #$02 : BEQ .hold
  CMP.b #$03 : BEQ .rise
  JMP .free

  .wake
  LDA.l SkyD8_ArriveTmr
  CMP.b #$0F : BCC + : LDA.b #$0F : +
  STA.b $13
  LDA.l SkyD8_ArriveTmr : INC : STA.l SkyD8_ArriveTmr
  CMP.b #32 : BCC .cmd1
    JSR .next_phase
  .cmd1
  LDA.b #$01 : RTL

  .sail
  LDA.b #$0F : STA.b $13
  ; Ease X offset like D8 stage 2: +3 below -52, then +2, stop at -24.
  REP #$20
  LDA.l SkyD8_BoatOffX
  CMP.w #$FFCC : BCS .spd2
    INC                                 ; far out: +3
  .spd2
  INC : INC
  CMP.w #!D7Cove_BoatStopX : BCC .moving
    LDA.w #!D7Cove_BoatStopX : STA.l SkyD8_BoatOffX
    SEP #$20
    LDA.b #$2B : STA.w $012F            ; fairy chime as the boat moors
    JSR .next_phase
    LDA.b #$02 : RTL
  .moving
  STA.l SkyD8_BoatOffX
  SEP #$20
  LDA.b #$02 : RTL

  .hold
  LDA.l SkyD8_ArriveTmr : INC : STA.l SkyD8_ArriveTmr
  CMP.b #!D7Cove_HoldFrames : BCC .cmd0
    JSR .next_phase
  .cmd0
  LDA.b #$00 : RTL

  .rise
  LDA.l SkyD8_FaroreSway : CLC : ADC.b #$02 : STA.l SkyD8_FaroreSway
  LDA.l SkyD8_FaroreOffY : CLC : ADC.b #$02 : STA.l SkyD8_FaroreOffY
  CMP.b #156 : BCC .cmd0
    JSR .next_phase
    BRA .cmd0

  .free
  LDA.l KORL_Unlocked : ORA.b #$01 : STA.l KORL_Unlocked
  LDA.l D7Cove_Flags : ORA.b #!D7Cove_MetKoRL : STA.l D7Cove_Flags
  LDA.b #$00
  STA.l SkyD8_ArriveStage : STA.l SkyD8_ArriveTmr
  STA.l SkyD8_LoomiDropTmr : STA.l SkyD8_ArriveArea
  STA.l D7Cove_Phase : STA.l InCutScene
  STZ.w $02E4
  RTL                                   ; A = 0

  .next_phase
  LDA.l D7Cove_Phase : INC : STA.l D7Cove_Phase
  LDA.b #$00 : STA.l SkyD8_ArriveTmr
  RTS
}

SkyD8_LyraArriveEnd:
print "Bank6A SkyD8 Lyra Arrive End:    ", pc, " (used ", dec(SkyD8_LyraArriveEnd-SkyD8_LyraArriveStart), " B / 2048 B)"
assert pc() <= $6B0000, "Bank $6A SkyD8 Lyra Arrive exceeded $6AF800-$6AFFFF"
pullpc

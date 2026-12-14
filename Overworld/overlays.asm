; =========================================================
; Overlays $04C6
; 01 - Zora Temple (OW 1E)
; 02 - Castle Bridge (OW 1B)
; 03 - Tail Palace (OW 2F)
; 04 - Goron Mines Entrance (OW 36)
; 05 - Fortress of Secrets (OW 4B)
; 06 - Maku Tree Mouth-Open (SW 80)

; Trigger Zora Temple from Tablet. Legacy fallback for sprite-less builds only:
; Sprites/Objects/pedestal.asm owns $1EE05F-$1EE062 (JSL CheckForBook) and
; handles Zora Temple ($1E) itself whenever the Sprites module is assembled.
if !DISABLE_SPRITES != 0
org $1EE061 : CMP.b #$1E ; Zora Temple Map
endif

; InitiateDesertCutscene
org $07866D
  REP #$20
  LDA.w #$0001 : STA.b $3C
  SEP #$20
  LDA.b #$1B : STA.b $5D
  RTL

; Overworld_AnimateEntrance ($1BCAC4..$1BCAD3):
; Route $04C6 == #$06 to MakuTree_MouthOpenAnimation while preserving 1..5 via $1BCAD0.
assert read4($1BCAC4) == $8D02E48D || read1($1BCAC4) == $5C, "Overworld_AnimateEntrance preimage moved"
org $1BCAC4 ; @hook module=Overworld name=Overworld_AnimateEntrance_Dispatch kind=jml target=Overworld_AnimateEntrance_Dispatch expected_m=8 expected_x=8 protected_size=12
  JML Overworld_AnimateEntrance_Dispatch
  NOP #8
assert pc() == $1BCAD0

org $1BCADE ; @hook module=Overworld
JSL ZoraTemple_EntranceAnimation
RTS

org $1BCBA6 ; @hook module=Overworld
JSL Castle_EntranceAnimation
RTS

org $1BCCD4 ; @hook module=Overworld
JSL TailPalace_EntranceAnimation
RTS

org $1BCE28 ; @hook module=Overworld
JSL Goron_EntranceAnimation
RTS

org $1BCFD9 ; @hook module=Overworld
JSL Fortress_EntranceAnimation
RTS

; AncillaAdd_GTCutscene: replace the vanilla 7-crystal and $7EF2C3 checks
; with the Maku Seed gate. Waterfall sprite $37 on OW $4B calls this.
org $099B8F ; @hook module=Overworld
JSL Fortress_CheckSeedGate
db $D0, $099B81-$099B95 ; BNE EXIT_099B81 (PLB : RTL)
db $80, $099BA1-$099B97 ; BRA $099BA1: spawn the cutscene ancilla
NOP #10

pullpc

ShakeScreen:
{
  REP #$20
  LDA.b $1A : AND.w #$0001 : ASL A : TAX
  LDA.l $01C961, X : STA.w $011A
  LDA.l $01C965, X : STA.w $011C
  SEP #$20
  RTS
}

; =========================================================
; Zora Temple Hidden Waterfall

ZoraTemple_EntranceAnimation:
{
  ; If $B0 is 8, then we move the camera back to the origin
  LDA.b $B0 : CMP.b #$08 : BCS .lastframe
  REP #$20
  LDA $0618 : CMP.w #$0630 : BCC +
    DEC.b $E8 ; Increment camera vertical
    DEC.w $0618 : DEC.w $0618
    DEC.w $061A : DEC.w $061A
  +
  SEP #$20
  JMP .do_anim
  .lastframe
  REP #$20
  LDA #$06F3 : STA.w $0618
  LDA #$06F1 : STA.w $061A
  LDA.w #$0692 : STA.b $E8
  SEP #$20

  .do_anim
  ; Get animation state
  LDA.b $B0 : ASL A : TAX ; x2
  JSR.w (.AnimationFrames, X)

  RTL

  .AnimationFrames
  dw Frame0
  dw Frame1
  dw Frame2
  dw Frame3
  dw Frame4
  dw Frame5
  dw Frame6
  dw Frame7
  dw Frame8

  Frame0:
  {
    LDA.b $C8 : BEQ .doInit ; Load the timer
    JMP .notfirstframe
    .doInit
    ; Init code for the frame here
    REP #$30 ; 16 bit mode
    LDA.w #$0965
    LDX.w #$0490
    JSL Overworld_DrawMap16_Persist
    LDA.w #$0175
    LDX.w #$0492
    JSL Overworld_DrawMap16_Persist
    LDA.w #$0965
    LDX.w #$049C
    JSL Overworld_DrawMap16_Persist
    LDA.w #$0175
    LDX.w #$049E
    JSL Overworld_DrawMap16_Persist
    LDA.w #$02D5
    LDX.w #$0510
    JSL Overworld_DrawMap16_Persist
    LDA.w #$0730
    LDX.w #$0512
    JSL Overworld_DrawMap16_Persist
    LDA.w #$02D5
    LDX.w #$051C
    JSL Overworld_DrawMap16_Persist
    LDA.w #$0730
    LDX.w #$051E
    JSL Overworld_DrawMap16_Persist
    LDA.w #$00CE
    LDX.w #$0410
    JSL Overworld_DrawMap16_Persist
    LDA.w #$00D5
    LDX.w #$0412
    JSL Overworld_DrawMap16_Persist
    LDA.w #$00CE
    LDX.w #$041C
    JSL Overworld_DrawMap16_Persist
    LDA.w #$00D5
    LDX.w #$041E
    JSL Overworld_DrawMap16_Persist
    SEP #$30 ; 8 bit mode
    INC.b $14 ; Do tiles transfer
    .notfirstframe
    INC.b $C8 : LDA.b $C8 : CMP.b #$1E ; Load and compare timer
    BNE .wait
    INC.b $B0 ; increase frame
    STZ.b $C8 ; reset timer for next frame
    .wait
    RTS
  }

  Frame1:
  {
    LDA.b $C8 : BEQ .doInit ; Load the timer
    JMP .notfirstframe
    .doInit
    ; Init code for the frame here
    REP #$30 ; 16 bit mode
    LDA.w #$0965
    LDX.w #$0510
    JSL Overworld_DrawMap16_Persist
    LDA.w #$0183
    LDX.w #$0512
    JSL Overworld_DrawMap16_Persist
    LDA.w #$02D5
    LDX.w #$0590
    JSL Overworld_DrawMap16_Persist
    LDA.w #$0730
    LDX.w #$0592
    JSL Overworld_DrawMap16_Persist
    LDA.w #$0965
    LDX.w #$051C
    JSL Overworld_DrawMap16_Persist
    LDA.w #$0183
    LDX.w #$051E
    JSL Overworld_DrawMap16_Persist
    LDA.w #$02D5
    LDX.w #$059C
    JSL Overworld_DrawMap16_Persist
    LDA.w #$0730
    LDX.w #$059E
    JSL Overworld_DrawMap16_Persist
    LDA.w #$00CE
    LDX.w #$0490
    JSL Overworld_DrawMap16_Persist
    LDA.w #$00D5
    LDX.w #$0492
    JSL Overworld_DrawMap16_Persist
    LDA.w #$00CE
    LDX.w #$049C
    JSL Overworld_DrawMap16_Persist
    LDA.w #$00D5
    LDX.w #$049E
    JSL Overworld_DrawMap16_Persist
    SEP #$30 ; 8 bit mode
    INC.b $14 ; Do tiles transfer
    .notfirstframe
    JSR ShakeScreen ; make the screen shake
    INC.b $C8 : LDA.b $C8 : CMP.b #$1E ; Load and compare timer
    BNE .wait
    INC.b $B0 ; increase frame
    STZ.b $C8 ; reset timer for next frame
    .wait
    RTS
  }

  Frame2:
  {
    LDA.b $C8 : BEQ .doInit ; Load the timer
    JMP .notfirstframe
    .doInit
    ; Init code for the frame here
    REP #$30 ; 16 bit mode
    LDA.w #$00CE
    LDX.w #$0510
    JSL Overworld_DrawMap16_Persist
    LDA.w #$00D5
    LDX.w #$0512
    JSL Overworld_DrawMap16_Persist
    LDA.w #$00CE
    LDX.w #$051C
    JSL Overworld_DrawMap16_Persist
    LDA.w #$00D5
    LDX.w #$051E
    JSL Overworld_DrawMap16_Persist
    LDA.w #$0965
    LDX.w #$0590
    JSL Overworld_DrawMap16_Persist
    LDA.w #$0183
    LDX.w #$0592
    JSL Overworld_DrawMap16_Persist
    LDA.w #$02D5
    LDX.w #$0610
    JSL Overworld_DrawMap16_Persist
    LDA.w #$0730
    LDX.w #$0612
    JSL Overworld_DrawMap16_Persist
    LDA.w #$0965
    LDX.w #$059C
    JSL Overworld_DrawMap16_Persist
    LDA.w #$0183
    LDX.w #$059E
    JSL Overworld_DrawMap16_Persist
    LDA.w #$02D5
    LDX.w #$061C
    JSL Overworld_DrawMap16_Persist
    LDA.w #$0730
    LDX.w #$061E
    JSL Overworld_DrawMap16_Persist
    SEP #$30 ; 8 bit mode
    INC.b $14 ; Do tiles transfer
    .notfirstframe
    INC.b $C8 : LDA.b $C8 : CMP.b #$1E ; Load and compare timer
    BNE .wait
    INC.b $B0 ; increase frame
    STZ.b $C8 ; reset timer for next frame
    .wait
    RTS
  }

  Frame3:
  {
    LDA.b $C8 : BEQ .doInit ; Load the timer
    JMP .notfirstframe
    .doInit
    ; Init code for the frame here
    REP #$30 ; 16 bit mode
    LDA.w #$0530
    LDX.w #$0616
    JSL Overworld_DrawMap16_Persist
    LDA.w #$02E4
    LDX.w #$0618
    JSL Overworld_DrawMap16_Persist
    LDA.w #$05A1
    LDX.w #$0594
    JSL Overworld_DrawMap16_Persist
    LDA.w #$05A1
    LDX.w #$059A
    JSL Overworld_DrawMap16_Persist
    LDA.w #$0530
    LDX.w #$0596
    JSL Overworld_DrawMap16_Persist
    LDA.w #$02E4
    LDX.w #$0598
    JSL Overworld_DrawMap16_Persist
    LDA.w #$0599
    LDX.w #$0614
    JSL Overworld_DrawMap16_Persist
    LDA.w #$0599
    LDX.w #$061A
    JSL Overworld_DrawMap16_Persist
    LDA.w #$0094
    LDX.w #$0494
    JSL Overworld_DrawMap16_Persist
    LDA.w #$0094
    LDX.w #$049A
    JSL Overworld_DrawMap16_Persist
    LDA.w #$05A1
    LDX.w #$0514
    JSL Overworld_DrawMap16_Persist
    LDA.w #$05A1
    LDX.w #$051A
    JSL Overworld_DrawMap16_Persist
    LDA.w #$0530
    LDX.w #$0516
    JSL Overworld_DrawMap16_Persist
    LDA.w #$02E4
    LDX.w #$0518
    JSL Overworld_DrawMap16_Persist
    SEP #$30 ; 8 bit mode
    INC.b $14 ; Do tiles transfer
    .notfirstframe
    INC.b $C8 : LDA.b $C8 : CMP.b #$1E ; Load and compare timer
    BNE .wait
    INC.b $B0 ; increase frame
    STZ.b $C8 ; reset timer for next frame
    .wait
    RTS
  }

  Frame4:
  {
    LDA.b $C8 : BEQ .doInit ; Load the timer
    JMP .notfirstframe
    .doInit
    ; Init code for the frame here
    REP #$30 ; 16 bit mode
    LDA.w #$056D
    LDX.w #$0396
    JSL Overworld_DrawMap16_Persist
    LDA.w #$056D
    LDX.w #$0398
    JSL Overworld_DrawMap16_Persist
    LDA.w #$056D
    LDX.w #$0416
    JSL Overworld_DrawMap16_Persist
    LDA.w #$056D
    LDX.w #$0418
    JSL Overworld_DrawMap16_Persist
    LDA.w #$056D
    LDX.w #$0496
    JSL Overworld_DrawMap16_Persist
    LDA.w #$056D
    LDX.w #$0498
    JSL Overworld_DrawMap16_Persist
    LDA.w #$056D
    LDX.w #$0414
    JSL Overworld_DrawMap16_Persist
    LDA.w #$056D
    LDX.w #$041A
    JSL Overworld_DrawMap16_Persist
    LDA.w #$0A37
    LDX.w #$0394
    JSL Overworld_DrawMap16_Persist
    LDA.w #$0A37
    LDX.w #$039A
    JSL Overworld_DrawMap16_Persist
    SEP #$30 ; 8 bit mode
    INC.b $14 ; Do tiles transfer
    .notfirstframe
    JSR ShakeScreen ; make the screen shake
    INC.b $C8 : LDA.b $C8 : CMP.b #$1E ; Load and compare timer
    BNE .wait
    INC.b $B0 ; increase frame
    STZ.b $C8 ; reset timer for next frame
    .wait
    RTS
  }

  Frame5:
  {
    LDA.b $C8 : BEQ .doInit ; Load the timer
    JMP .notfirstframe
    .doInit
    ; Init code for the frame here
    REP #$30 ; 16 bit mode
    LDA.w #$02C0
    LDX.w #$0292
    JSL Overworld_DrawMap16_Persist
    LDA.w #$02BD
    LDX.w #$029C
    JSL Overworld_DrawMap16_Persist
    LDA.w #$00D5
    LDX.w #$031C
    JSL Overworld_DrawMap16_Persist
    LDA.w #$00CE
    LDX.w #$0392
    JSL Overworld_DrawMap16_Persist
    LDA.w #$00D5
    LDX.w #$039C
    JSL Overworld_DrawMap16_Persist
    LDA.w #$00CE
    LDX.w #$0412
    JSL Overworld_DrawMap16_Persist
    LDA.w #$00D5
    LDX.w #$041C
    JSL Overworld_DrawMap16_Persist
    LDA.w #$0965
    LDX.w #$0492
    JSL Overworld_DrawMap16_Persist
    LDA.w #$0175
    LDX.w #$049C
    JSL Overworld_DrawMap16_Persist
    LDA.w #$00C7
    LDX.w #$0512
    JSL Overworld_DrawMap16_Persist
    LDA.w #$00C8
    LDX.w #$051C
    JSL Overworld_DrawMap16_Persist
    LDA.w #$057D
    LDX.w #$0592
    JSL Overworld_DrawMap16_Persist
    LDA.w #$057D
    LDX.w #$059C
    JSL Overworld_DrawMap16_Persist
    LDA.w #$0156
    LDX.w #$0612
    JSL Overworld_DrawMap16_Persist
    LDA.w #$0156
    LDX.w #$061C
    JSL Overworld_DrawMap16_Persist
    LDA.w #$00CE
    LDX.w #$0312
    JSL Overworld_DrawMap16_Persist
    SEP #$30 ; 8 bit mode
    INC.b $14 ; Do tiles transfer
    LDA.b #$07 :  STA.w $012D
    .notfirstframe
    JSR ShakeScreen ; make the screen shake
    INC.b $C8 : LDA.b $C8 : CMP.b #$1E ; Load and compare timer
    BNE .wait
    INC.b $B0 ; increase frame
    STZ.b $C8 ; reset timer for next frame
    .wait
    RTS
  }

  Frame6:
  {
    LDA.b $C8 : BEQ .doInit ; Load the timer
    JMP .notfirstframe
    .doInit
    ; Init code for the frame here
    REP #$30 ; 16 bit mode
    LDA.w #$02BF
    LDX.w #$0192
    JSL Overworld_DrawMap16_Persist
    LDA.w #$0312
    LDX.w #$019C
    JSL Overworld_DrawMap16_Persist
    LDA.w #$02B9
    LDX.w #$0212
    JSL Overworld_DrawMap16_Persist
    LDA.w #$02B6
    LDX.w #$021C
    JSL Overworld_DrawMap16_Persist
    LDA.w #$0A39
    LDX.w #$0214
    JSL Overworld_DrawMap16_Persist
    LDA.w #$0A3B
    LDX.w #$0216
    JSL Overworld_DrawMap16_Persist
    LDA.w #$0A6D
    LDX.w #$0218
    JSL Overworld_DrawMap16_Persist
    LDA.w #$0A7E
    LDX.w #$021A
    JSL Overworld_DrawMap16_Persist
    LDA.w #$0A7F
    LDX.w #$0294
    JSL Overworld_DrawMap16_Persist
    LDA.w #$00DF
    LDX.w #$0296
    JSL Overworld_DrawMap16_Persist
    LDA.w #$00E0
    LDX.w #$0298
    JSL Overworld_DrawMap16_Persist
    LDA.w #$0ABE
    LDX.w #$029A
    JSL Overworld_DrawMap16_Persist
    LDA.w #$02D5
    LDX.w #$0314
    JSL Overworld_DrawMap16_Persist
    LDA.w #$0223
    LDX.w #$0316
    JSL Overworld_DrawMap16_Persist
    LDA.w #$0205
    LDX.w #$0318
    JSL Overworld_DrawMap16_Persist
    LDA.w #$0730
    LDX.w #$031A
    JSL Overworld_DrawMap16_Persist
    SEP #$30 ; 8 bit mode
    INC.b $14 ; Do tiles transfer
    .notfirstframe
    JSR ShakeScreen ; make the screen shake
    INC.b $C8 : LDA.b $C8 : CMP.b #$1E ; Load and compare timer
    BNE .wait
    INC.b $B0 ; increase frame
    STZ.b $C8 ; reset timer for next frame
    .wait
    RTS
  }

  Frame7:
  {
    LDA.b $C8 : BEQ .doInit ; Load the timer
    JMP .notfirstframe
    .doInit
    ; Init code for the frame here
    REP #$30 ; 16 bit mode
    LDA.w #$00C7
    LDX.w #$0014
    JSL Overworld_DrawMap16_Persist
    LDA.w #$0158
    LDX.w #$0016
    JSL Overworld_DrawMap16_Persist
    LDA.w #$0158
    LDX.w #$0018
    JSL Overworld_DrawMap16_Persist
    LDA.w #$00C8
    LDX.w #$001A
    JSL Overworld_DrawMap16_Persist
    LDA.w #$00C7
    LDX.w #$0094
    JSL Overworld_DrawMap16_Persist
    LDA.w #$0158
    LDX.w #$0096
    JSL Overworld_DrawMap16_Persist
    LDA.w #$0158
    LDX.w #$0098
    JSL Overworld_DrawMap16_Persist
    LDA.w #$00C8
    LDX.w #$009A
    JSL Overworld_DrawMap16_Persist
    LDA.w #$00C7
    LDX.w #$0114
    JSL Overworld_DrawMap16_Persist
    LDA.w #$0158
    LDX.w #$0116
    JSL Overworld_DrawMap16_Persist
    LDA.w #$0158
    LDX.w #$0118
    JSL Overworld_DrawMap16_Persist
    LDA.w #$00C8
    LDX.w #$011A
    JSL Overworld_DrawMap16_Persist
    LDA.w #$00C7
    LDX.w #$0194
    JSL Overworld_DrawMap16_Persist
    LDA.w #$0158
    LDX.w #$0196
    JSL Overworld_DrawMap16_Persist
    LDA.w #$0158
    LDX.w #$0198
    JSL Overworld_DrawMap16_Persist
    LDA.w #$00C8
    LDX.w #$019A
    JSL Overworld_DrawMap16_Persist
    SEP #$30 ; 8 bit mode
    INC.b $14 ; Do tiles transfer
    LDA.b #$0D :  STA.w $012D
    .notfirstframe
    JSR ShakeScreen ; make the screen shake
    INC.b $C8 : LDA.b $C8 : CMP.b #$1E ; Load and compare timer
    BNE .wait
    INC.b $B0 ; increase frame
    STZ.b $C8 ; reset timer for next frame
    .wait
    RTS
  }

  Frame8:
  {
    JSR ShakeScreen ; make the screen shake
    INC.b $C8 : LDA.b $C8 : CMP.b #$1E ; Load and compare timer
    BNE .wait
    STZ.w $04C6
    STZ.b $B0
    STZ.w $0710
    STZ.w $02E4
    STZ.w SprFreeze
    STZ.w $011A
    STZ.w $011B
    STZ.w $011C
    STZ.w $011D
    ; set the overlay
    LDX.b $8A
    if !SPECIAL_OVERWORLD_NATIVE == 1
    JSL Lyra_TailEvent_Load
    else
    LDA.l $7EF280,X
    endif
    ORA.b #$20
    if !SPECIAL_OVERWORLD_NATIVE == 1
    JSL Lyra_TailEvent_Store
    else
    STA.l $7EF280,X
    endif
    .wait
    RTS
  }

}

; =========================================================
; Castle Drawbridge

Castle_EntranceAnimation:
{
  LDA.b $B0 : CMP.b #$04 : BEQ .last_frame
    REP #$20
    LDA $0618 : CMP.w #$0630 : BCC +
      DEC.b $E8 ; Increment camera vertical
      DEC.w $0618 : DEC.w $0618
      DEC.w $061A : DEC.w $061A
    +
    SEP #$20
  .last_frame
  ; Get animation state
  LDA.b $B0 : ASL A : TAX ; x2
  JSR.w (.AnimationFrames, X)
  RTL

  .AnimationFrames
  dw Castle_Frame0
  dw Castle_Frame3
  dw Castle_Frame1
  dw Castle_Frame2
  dw Castle_RestoreCamera

  Castle_EndAnimation:
  {
    INC.b $B0 ; increase frame
    STZ.b $C8 ; reset timer for next frame
    STZ.w $04C6
    STZ.b $B0
    STZ.w $0710
    STZ.w $02E4
    LDA.b #$20 : TRB.w LinkAnim ; Release the Book's reading pose.
    STZ.w SprFreeze
    STZ.w $011A
    STZ.w $011B
    STZ.w $011C
    STZ.w $011D
    LDA.b #$1B ; SFX3.1B
    STA.w $012F
    ; set the overlay
    LDX.b $8A
    if !SPECIAL_OVERWORLD_NATIVE == 1
    JSL Lyra_TailEvent_Load
    else
    LDA.l $7EF280,X
    endif
    ORA.b #$20
    if !SPECIAL_OVERWORLD_NATIVE == 1
    JSL Lyra_TailEvent_Store
    else
    STA.l $7EF280,X
    endif
    RTS
  }

  Castle_RestoreCamera:
  {
    REP #$20
    ; The overworld camera also updates these trigger coordinates each frame.
    ; Equality after a two-pixel step can miss an odd or already-reached target.
    ; Keep the normal two-pixel trigger / one-pixel scroll cadence, then clamp
    ; the final trigger pair to the cached outdoor boundary before unlocking.
    LDA.w $0618 : CMP.w CameraCache : BCS .reached
    INC.w $061A : INC.w $061A
    INC.w $0618 : INC.w $0618
    INC.b $E8
    LDA.w $0618 : CMP.w CameraCache : BCC .waiting
  .reached
    LDA.w CameraCache : STA.w $0618
    DEC A : DEC A : STA.w $061A
    SEP #$20
    JSR Castle_EndAnimation
    RTS
  .waiting
    SEP #$20
    RTS
  }

  Castle_Frame0:
  {
    #_1BD017: LDA.b #$02 ; SFX3.07
    #_1BD019: STA.w $012F
    LDA.b $C8 : BEQ .doInit ; Load the timer
    JMP .notfirstframe
    .doInit
    ; Init code for the frame here
    REP #$30 ; 16 bit mode
    LDA.w #$0611
    LDX.w #$031C
    JSL Overworld_DrawMap16_Persist
    LDA.w #$0613
    LDX.w #$031E
    JSL Overworld_DrawMap16_Persist
    LDA.w #$0613
    LDX.w #$0320
    JSL Overworld_DrawMap16_Persist
    LDA.w #$0612
    LDX.w #$0322
    JSL Overworld_DrawMap16_Persist
    LDA.w #$0614
    LDX.w #$039C
    JSL Overworld_DrawMap16_Persist
    LDA.w #$0613
    LDX.w #$039E
    JSL Overworld_DrawMap16_Persist
    LDA.w #$0613
    LDX.w #$03A0
    JSL Overworld_DrawMap16_Persist
    LDA.w #$0615
    LDX.w #$03A2
    JSL Overworld_DrawMap16_Persist
    LDA.w #$0480
    LDX.w #$029C
    JSL Overworld_DrawMap16_Persist
    LDA.w #$0479
    LDX.w #$029E
    JSL Overworld_DrawMap16_Persist
    LDA.w #$0479
    LDX.w #$02A0
    JSL Overworld_DrawMap16_Persist
    LDA.w #$0481
    LDX.w #$02A2
    JSL Overworld_DrawMap16_Persist
    SEP #$30 ; 8 bit mode
    INC.b $14 ; Do tiles transfer
    .notfirstframe
    JSR ShakeScreen ; make the screen shake
    INC.b $C8 : LDA.b $C8 : CMP.b #$2E ; Load and compare timer
    BNE .wait
    INC.b $B0 ; increase frame
    STZ.b $C8 ; reset timer for next frame
    .wait
    RTS
  }

  Castle_Frame1:
  {
    LDA.b #$16 ; SFX3.16
    STA.w $012F
    LDA.b $C8 : BEQ .doInit ; Load the timer
      JMP .notfirstframe
    .doInit
    ; Init code for the frame here
    REP #$30 ; 16 bit mode
    LDA.w #$08EB
    LDX.w #$039C
    JSL Overworld_DrawMap16_Persist
    LDA.w #$08DF
    LDX.w #$039E
    JSL Overworld_DrawMap16_Persist
    LDA.w #$08FD
    LDX.w #$03A0
    JSL Overworld_DrawMap16_Persist
    LDA.w #$09C3
    LDX.w #$03A2
    JSL Overworld_DrawMap16_Persist
    LDA.w #$09CF
    LDX.w #$041C
    JSL Overworld_DrawMap16_Persist
    LDA.w #$08DB
    LDX.w #$041E
    JSL Overworld_DrawMap16_Persist
    LDA.w #$08DD
    LDX.w #$0420
    JSL Overworld_DrawMap16_Persist
    LDA.w #$08DE
    LDX.w #$0422
    JSL Overworld_DrawMap16_Persist
    LDA.w #$08EC
    LDX.w #$049C
    JSL Overworld_DrawMap16_Persist
    LDA.w #$0952
    LDX.w #$049E
    JSL Overworld_DrawMap16_Persist
    LDA.w #$0952
    LDX.w #$04A0
    JSL Overworld_DrawMap16_Persist
    LDA.w #$09E1
    LDX.w #$04A2
    JSL Overworld_DrawMap16_Persist
    LDA.w #$09E2
    LDX.w #$051C
    JSL Overworld_DrawMap16_Persist
    LDA.w #$0952
    LDX.w #$051E
    JSL Overworld_DrawMap16_Persist
    LDA.w #$0952
    LDX.w #$0520
    JSL Overworld_DrawMap16_Persist
    LDA.w #$08C1
    LDX.w #$0522
    JSL Overworld_DrawMap16_Persist
    LDA.w #$08CD
    LDX.w #$059C
    JSL Overworld_DrawMap16_Persist
    LDA.w #$08AD
    LDX.w #$059E
    JSL Overworld_DrawMap16_Persist
    LDA.w #$08B9
    LDX.w #$05A0
    JSL Overworld_DrawMap16_Persist
    LDA.w #$08C3
    LDX.w #$05A2
    JSL Overworld_DrawMap16_Persist
    SEP #$30 ; 8 bit mode
    INC.b $14 ; Do tiles transfer
    .notfirstframe
    JSR ShakeScreen ; make the screen shake
    INC.b $C8 : LDA.b $C8 : CMP.b #$1E ; Load and compare timer
    BNE .wait
    INC.b $B0 ; increase frame
    STZ.b $C8 ; reset timer for next frame
    .wait
    RTS
  }

  Castle_Frame2:
  {
    LDA.b $C8 : BEQ .doInit ; Load the timer
    JMP .notfirstframe
    .doInit
    ; Init code for the frame here
    REP #$30 ; 16 bit mode
    LDA.w #$0108
    LDX.w #$061C
    JSL Overworld_DrawMap16_Persist
    LDA.w #$010A
    LDX.w #$0622
    JSL Overworld_DrawMap16_Persist
    LDA.w #$04E2
    LDX.w #$0620
    JSL Overworld_DrawMap16_Persist
    LDA.w #$04E2
    LDX.w #$061E
    JSL Overworld_DrawMap16_Persist
    SEP #$30 ; 8 bit mode
    INC.b $14 ; Do tiles transfer
    .notfirstframe
    JSR ShakeScreen ; make the screen shake
    INC.b $C8 : LDA.b $C8 : CMP.b #$1E ; Load and compare timer
    BNE .wait
    INC.b $B0 ; increase frame
    STZ.b $C8 ; reset timer for next frame
    .wait
    RTS
  }

  Castle_Frame3:
  {
    LDA.b $C8 : BEQ .doInit ; Load the timer
    JMP .notfirstframe
    .doInit
    ; Init code for the frame here
    REP #$30 ; 16 bit mode
    LDA.w #$0611
    LDX.w #$039C
    JSL Overworld_DrawMap16_Persist
    LDA.w #$0612
    LDX.w #$03A2
    JSL Overworld_DrawMap16_Persist
    LDA.w #$0613
    LDX.w #$039E
    JSL Overworld_DrawMap16_Persist
    LDA.w #$0613
    LDX.w #$03A0
    JSL Overworld_DrawMap16_Persist
    LDA.w #$08D1
    LDX.w #$031C
    JSL Overworld_DrawMap16_Persist
    LDA.w #$08CF
    LDX.w #$031E
    JSL Overworld_DrawMap16_Persist
    LDA.w #$0A17
    LDX.w #$0320
    JSL Overworld_DrawMap16_Persist
    LDA.w #$09FD
    LDX.w #$0322
    JSL Overworld_DrawMap16_Persist
    SEP #$30 ; 8 bit mode
    INC.b $14 ; Do tiles transfer
    .notfirstframe
    JSR ShakeScreen ; make the screen shake
    INC.b $C8 : LDA.b $C8 : CMP.b #$1E ; Load and compare timer
    BNE .wait
    INC.b $B0 ; increase frame
    STZ.b $C8 ; reset timer for next frame
    .wait
    RTS
  }
}


; =========================================================

TailPalace_EntranceAnimation:
{
  LDA.b $B0 : ASL A : TAX ; x2
  JSR.w (.AnimationFrames, X)
  RTL

  .AnimationFrames
    dw TailPalace_Frame0
    dw TailPalace_Frame1
    dw TailPalace_Frame2

  TailPalace_Frame0:
  {
    LDA.b $C8 : BEQ .doInit ; Load the timer
    JMP .notfirstframe
    .doInit
    ; Init code for the frame here
    REP #$30 ; 16 bit mode
    LDA.w #$0A8C
    LDX.w #$02A2
    JSL Overworld_DrawMap16_Persist
    SEP #$30 ; 8 bit mode
    INC.b $14 ; Do tiles transfer
    .notfirstframe
    INC.b $C8 : LDA.b $C8 : CMP.b #$1E ; Load and compare timer
    BNE .wait
    INC.b $B0 ; increase frame
    STZ.b $C8 ; reset timer for next frame
    .wait
    RTS
  }

  TailPalace_Frame1:
  {
    LDA.b $C8 : BEQ .doInit ; Load the timer
    JMP .notfirstframe
    .doInit
    ; Init code for the frame here
    REP #$30 ; 16 bit mode
    LDA.w #$0AF3
    LDX.w #$0328
    JSL Overworld_DrawMap16_Persist
    SEP #$30 ; 8 bit mode
    INC.b $14 ; Do tiles transfer
    .notfirstframe
    INC.b $C8 : LDA.b $C8 : CMP.b #$1E ; Load and compare timer
    BNE .wait
    INC.b $B0 ; increase frame
    STZ.b $C8 ; reset timer for next frame
    .wait
    RTS
  }

  TailPalace_Frame2:
  {
    LDA.b $C8 : BEQ .doInit ; Load the timer
    JMP .notfirstframe
    .doInit
    ; Init code for the frame here
    REP #$30 ; 16 bit mode
    LDA.w #$0AF1
    LDX.w #$0328
    JSL Overworld_DrawMap16_Persist
    LDA.w #$0AF3
    LDX.w #$03A8
    JSL Overworld_DrawMap16_Persist
    SEP #$30 ; 8 bit mode
    INC.b $14 ; Do tiles transfer
    .notfirstframe
    JSR ShakeScreen ; make the screen shake
    INC.b $C8 : LDA.b $C8 : CMP.b #$1E ; Load and compare timer
    BNE .wait
    INC.b $B0 ; increase frame
    STZ.b $C8 ; reset timer for next frame
    STZ.w $04C6
    STZ.b $B0
    STZ.w $0710
    STZ.w $02E4
    STZ.w SprFreeze
    STZ.w $011A
    STZ.w $011B
    STZ.w $011C
    STZ.w $011D
    ; set the overlay
    LDX.b $8A
    if !SPECIAL_OVERWORLD_NATIVE == 1
    JSL Lyra_TailEvent_Load
    else
    LDA.l $7EF280,X
    endif
    ORA.b #$20
    if !SPECIAL_OVERWORLD_NATIVE == 1
    JSL Lyra_TailEvent_Store
    else
    STA.l $7EF280,X
    endif
    .wait
    RTS
  }
}


; =========================================================

Goron_EntranceAnimation:
{
  LDA.b $B0 : ASL A : TAX ; x2
  JSR.w (.AnimationFrames, X)
  RTL

  .AnimationFrames
  dw Goron_Frame0
  dw Goron_Frame1
  dw Goron_Frame2
  dw Goron_Frame3
  dw Goron_Frame4

  Goron_Frame0:
  LDA.b $C8 : BEQ .doInit ; Load the timer
  JMP .notfirstframe
  .doInit
  ; Init code for the frame here
  REP #$30 ; 16 bit mode
  LDA.w #$0789
  LDX.w #$10A2
  JSL Overworld_DrawMap16_Persist
  SEP #$30 ; 8 bit mode
  INC.b $14 ; Do tiles transfer
  LDA.b #$16 :  STA.w $012F
  .notfirstframe
  JSR ShakeScreen ; make the screen shake
  INC.b $C8 : LDA.b $C8 : CMP.b #$1E ; Load and compare timer
  BNE .wait
  INC.b $B0 ; increase frame
  STZ.b $C8 ; reset timer for next frame
  .wait
  RTS
  Goron_Frame1:
  LDA.b $C8 : BEQ .doInit ; Load the timer
  JMP .notfirstframe
  .doInit
  ; Init code for the frame here
  REP #$30 ; 16 bit mode
  LDA.w #$09C1
  LDX.w #$109C
  JSL Overworld_DrawMap16_Persist
  SEP #$30 ; 8 bit mode
  INC.b $14 ; Do tiles transfer
  .notfirstframe
  JSR ShakeScreen ; make the screen shake
  INC.b $C8 : LDA.b $C8 : CMP.b #$1E ; Load and compare timer
  BNE .wait
  INC.b $B0 ; increase frame
  STZ.b $C8 ; reset timer for next frame
  .wait
  RTS
  Goron_Frame2:
  LDA.b $C8 : BEQ .doInit ; Load the timer
  JMP .notfirstframe
  .doInit
  ; Init code for the frame here
  REP #$30 ; 16 bit mode
  LDA.w #$09C1
  LDX.w #$1024
  JSL Overworld_DrawMap16_Persist
  LDA.w #$078A
  LDX.w #$101E
  JSL Overworld_DrawMap16_Persist
  SEP #$30 ; 8 bit mode
  INC.b $14 ; Do tiles transfer
  LDA.b #$16 :  STA.w $012F
  .notfirstframe
  JSR ShakeScreen ; make the screen shake
  INC.b $C8 : LDA.b $C8 : CMP.b #$1E ; Load and compare timer
  BNE .wait
  INC.b $B0 ; increase frame
  STZ.b $C8 ; reset timer for next frame
  .wait
  RTS
  Goron_Frame3:
  LDA.b $C8 : BEQ .doInit ; Load the timer
  JMP .notfirstframe
  .doInit
  ; Init code for the frame here
  REP #$30 ; 16 bit mode
  LDA.w #$0791
  LDX.w #$0FA2
  JSL Overworld_DrawMap16_Persist
  LDA.w #$0797
  LDX.w #$0F9E
  JSL Overworld_DrawMap16_Persist
  SEP #$30 ; 8 bit mode
  INC.b $14 ; Do tiles transfer
  .notfirstframe
  INC.b $C8 : LDA.b $C8 : CMP.b #$1E ; Load and compare timer
  BNE .wait
  INC.b $B0 ; increase frame
  STZ.b $C8 ; reset timer for next frame
  .wait
  RTS
  Goron_Frame4:
  LDA.b $C8 : BEQ .doInit ; Load the timer
  JMP .notfirstframe
  .doInit
  ; Init code for the frame here
  REP #$30 ; 16 bit mode
  LDA.w #$0787
  LDX.w #$0FA0
  JSL Overworld_DrawMap16_Persist
  SEP #$30 ; 8 bit mode
  INC.b $14 ; Do tiles transfer
  LDA.b #$1B :  STA.w $012F
  .notfirstframe
  JSR ShakeScreen ; make the screen shake
  INC.b $C8 : LDA.b $C8 : CMP.b #$1E ; Load and compare timer
  BNE .wait
  INC.b $B0 ; increase frame
  STZ.b $C8 ; reset timer for next frame
  STZ.w $04C6
  STZ.b $B0
  STZ.w $0710
  STZ.w $02E4
  STZ.w SprFreeze
  STZ.w $011A
  STZ.w $011B
  STZ.w $011C
  STZ.w $011D
  LDX.b $8A
  if !SPECIAL_OVERWORLD_NATIVE == 1
  JSL Lyra_TailEvent_Load
  else
  LDA.l $7EF280,X
  endif
  ORA.b #$20
  if !SPECIAL_OVERWORLD_NATIVE == 1
  JSL Lyra_TailEvent_Store
  else
  STA.l $7EF280,X
  endif
  .wait
  RTS
}

; =========================================================

; Returns A = 0 (and Z set) when Link holds the Maku Seed and the
; Fortress entrance in the current area is not open yet. X preserved.
Fortress_CheckSeedGate:
{
  LDA.l MakuTreeQuest : AND.b #!MakuTree_HasSeed : BEQ .deny
  JSL GanondorfKeep_IsWon : BCC .deny ; LW Ganondorf (Keep) comes before D9
  PHX
  LDX.b $8A
  if !SPECIAL_OVERWORLD_NATIVE == 1
  JSL Lyra_TailEvent_Load
  else
  LDA.l $7EF280,X
  endif
  PLX
  AND.b #$20 : BNE .deny
  LDA.b #$00
  RTL
  .deny
  LDA.b #$01
  RTL
}

Fortress_EntranceAnimation:
{
  LDA.b $B0 : ASL A : TAX ; x2
  JSR.w (.AnimationFrames, X)
  RTL

  .AnimationFrames
  dw Fortress_SwordRaise
  dw Fortress_Frame0
  dw Fortress_Frame1
  dw Fortress_Frame2
  dw Fortress_Frame3
  dw Fortress_Frame4

  Fortress_SFX:
  {
    LDA.b #$05 ; SFX1.05
    STA.w $012D

    LDA.b #$0C ; SFX2.0C
    STA.w $012E

    LDA.b #$07 ; SFX3.07
    STA.w $012F
    RTS
  }

  ; Master Sword + Maku Seed ceremony beat before the Fortress stairs reveal.
  ; Raises Link's sword (SWORDUP $03EF), plays chime + tremor buildup, then
  ; clears $03EF and advances into Fortress_Frame0..Fortress_Frame4.
  Fortress_SwordRaise:
  {
    LDA.b $C8 : BNE .hold
      LDA.b #$01 : STA.w $02E4 ; lock Link movement during ceremony
      LDA.b #$02 : STA.b $2F   ; face Link forward toward camera
      LDA.b #$01 : STA.w $03EF ; SWORDUP: raise Master Sword aloft
      LDA.b #$16 : STA.w $012F ; SFX3.16 magical opening chime
    .hold
    LDA.b $C8 : CMP.b #$20 : BCC .no_shake
      JSR ShakeScreen
    .no_shake
    INC.b $C8 : LDA.b $C8 : CMP.b #$30 : BNE .wait
      STZ.w $03EF ; lower Master Sword before stair reveal
      INC.b $B0
      STZ.b $C8
      JSR Fortress_SFX
    .wait
    RTS
  }

  Fortress_Frame0:
  {
    LDA.b $C8 : BEQ .doInit ; Load the timer
    JMP .notfirstframe
    .doInit
    ; Init code for the frame here
    REP #$30 ; 16 bit mode
    LDA.w #$0196
    LDX.w #$0754
    JSL Overworld_DrawMap16_Persist
    LDA.w #$0196
    LDX.w #$0756
    JSL Overworld_DrawMap16_Persist
    LDA.w #$0196
    LDX.w #$06D4
    JSL Overworld_DrawMap16_Persist
    LDA.w #$0196
    LDX.w #$06D6
    JSL Overworld_DrawMap16_Persist
    LDA.w #$09A2
    LDX.w #$0752
    JSL Overworld_DrawMap16_Persist
    LDA.w #$09A2
    LDX.w #$06D2
    JSL Overworld_DrawMap16_Persist
    LDA.w #$09A3
    LDX.w #$0758
    JSL Overworld_DrawMap16_Persist
    LDA.w #$09A3
    LDX.w #$06D8
    JSL Overworld_DrawMap16_Persist
    SEP #$30 ; 8 bit mode
    INC.b $14 ; Do tiles transfer
    .notfirstframe
    JSR ShakeScreen ; make the screen shake
    INC.b $C8 : LDA.b $C8 : CMP.b #$1E ; Load and compare timer
    BNE .wait
    INC.b $B0 ; increase frame
    STZ.b $C8 ; reset timer for next frame
    JSR Fortress_SFX
    .wait
    RTS
  }
  Fortress_Frame1:
  {
    LDA.b $C8 : BEQ .doInit ; Load the timer
    JMP .notfirstframe
    .doInit
    ; Init code for the frame here
    REP #$30 ; 16 bit mode
    LDA.w #$09A3
    LDX.w #$0658
    JSL Overworld_DrawMap16_Persist
    LDA.w #$09A3
    LDX.w #$05D8
    JSL Overworld_DrawMap16_Persist
    LDA.w #$09A2
    LDX.w #$0652
    JSL Overworld_DrawMap16_Persist
    LDA.w #$09A2
    LDX.w #$05D2
    JSL Overworld_DrawMap16_Persist
    LDA.w #$0196
    LDX.w #$0654
    JSL Overworld_DrawMap16_Persist
    LDA.w #$0196
    LDX.w #$0656
    JSL Overworld_DrawMap16_Persist
    LDA.w #$0196
    LDX.w #$05D6
    JSL Overworld_DrawMap16_Persist
    LDA.w #$0196
    LDX.w #$05D4
    JSL Overworld_DrawMap16_Persist
    SEP #$30 ; 8 bit mode
    INC.b $14 ; Do tiles transfer
    .notfirstframe
    JSR ShakeScreen ; make the screen shake
    INC.b $C8 : LDA.b $C8 : CMP.b #$1E ; Load and compare timer
    BNE .wait
    INC.b $B0 ; increase frame
    STZ.b $C8 ; reset timer for next frame
    JSR Fortress_SFX
    .wait
    RTS
  }
  Fortress_Frame2:
  {
    LDA.b $C8 : BEQ .doInit ; Load the timer
    JMP .notfirstframe
    .doInit
    ; Init code for the frame here
    REP #$30 ; 16 bit mode
    LDA.w #$09A3
    LDX.w #$04D8
    JSL Overworld_DrawMap16_Persist
    LDA.w #$09A3
    LDX.w #$0558
    JSL Overworld_DrawMap16_Persist
    LDA.w #$09A2
    LDX.w #$04D2
    JSL Overworld_DrawMap16_Persist
    LDA.w #$09A2
    LDX.w #$0552
    JSL Overworld_DrawMap16_Persist
    LDA.w #$0196
    LDX.w #$04D6
    JSL Overworld_DrawMap16_Persist
    LDA.w #$0196
    LDX.w #$0556
    JSL Overworld_DrawMap16_Persist
    LDA.w #$0196
    LDX.w #$04D4
    JSL Overworld_DrawMap16_Persist
    LDA.w #$0196
    LDX.w #$0554
    JSL Overworld_DrawMap16_Persist
    SEP #$30 ; 8 bit mode
    INC.b $14 ; Do tiles transfer
    .notfirstframe
    JSR ShakeScreen ; make the screen shake
    INC.b $C8 : LDA.b $C8 : CMP.b #$1E ; Load and compare timer
    BNE .wait
    INC.b $B0 ; increase frame
    STZ.b $C8 ; reset timer for next frame
    JSR Fortress_SFX
    .wait
    RTS
  }
  Fortress_Frame3:
  {
    LDA.b $C8 : BEQ .doInit ; Load the timer
    JMP .notfirstframe
    .doInit
    ; Init code for the frame here
    REP #$30 ; 16 bit mode
    LDA.w #$0196
    LDX.w #$0454
    JSL Overworld_DrawMap16_Persist
    LDA.w #$0196
    LDX.w #$0456
    JSL Overworld_DrawMap16_Persist
    LDA.w #$0196
    LDX.w #$03D6
    JSL Overworld_DrawMap16_Persist
    LDA.w #$0196
    LDX.w #$03D4
    JSL Overworld_DrawMap16_Persist
    LDA.w #$09A2
    LDX.w #$03D2
    JSL Overworld_DrawMap16_Persist
    LDA.w #$09A2
    LDX.w #$0452
    JSL Overworld_DrawMap16_Persist
    LDA.w #$09A3
    LDX.w #$03D8
    JSL Overworld_DrawMap16_Persist
    LDA.w #$09A3
    LDX.w #$0458
    JSL Overworld_DrawMap16_Persist
    SEP #$30 ; 8 bit mode
    INC.b $14 ; Do tiles transfer
    .notfirstframe
    INC.b $C8 : LDA.b $C8 : CMP.b #$1E ; Load and compare timer
    BNE .wait
    INC.b $B0 ; increase frame
    STZ.b $C8 ; reset timer for next frame
    JSR Fortress_SFX
    .wait
    RTS
  }
  Fortress_Frame4:
  {
    LDA.b $C8 : BEQ .doInit ; Load the timer
    JMP .notfirstframe
    .doInit
    ; Init code for the frame here
    REP #$30 ; 16 bit mode
    LDA.w #$099C
    LDX.w #$0354
    JSL Overworld_DrawMap16_Persist
    LDA.w #$099C
    LDX.w #$0356
    JSL Overworld_DrawMap16_Persist
    SEP #$30 ; 8 bit mode
    INC.b $14 ; Do tiles transfer
    .notfirstframe
    INC.b $C8 : LDA.b $C8 : CMP.b #$1E ; Load and compare timer
    BNE .wait
    INC.b $B0 ; increase frame
    STZ.b $C8 ; reset timer for next frame
    STZ.w $04C6
    STZ.b $B0
    STZ.w $0710
    STZ.w $02E4
    STZ.w $03EF ; ensure SWORDUP is cleared on ceremony exit
    STZ.w $0FC1
    STZ.w $011A
    STZ.w $011B
    STZ.w $011C
    STZ.w $011D
    ; set the overlay
    LDX.b $8A
    if !SPECIAL_OVERWORLD_NATIVE == 1
    JSL Lyra_TailEvent_Load
    else
    LDA.l $7EF280,X
    endif
    ORA.b #$20
    if !SPECIAL_OVERWORLD_NATIVE == 1
    JSL Lyra_TailEvent_Store
    else
    STA.l $7EF280,X
    endif
    ; OverworldEntrance_PlayJingle
    #_1BCF40: LDA.b #$1B ; SFX3.1B

    #_1BCF42: STA.w $012F

    #_1BCF45: STZ.w $04C6
    #_1BCF48: STZ.b $B0
    #_1BCF4A: STZ.w $0710

    #_1BCF4D: STZ.w $02E4

    #_1BCF50: STZ.w $0FC1

    #_1BCF53: STZ.w $011A
    #_1BCF56: STZ.w $011B
    #_1BCF59: STZ.w $011C
    #_1BCF5C: STZ.w $011D

    #_1BD1CD: LDA.b #$09
    #_1BD1CF: STA.w $012C

    #_1BD1D2: LDA.b #$09 ; SFX1.09
    #_1BD1D4: STA.w $012D
    .wait
    RTS
  }
}


; =========================================================
; Extended $04C6 Overlay Dispatcher (1..5 vanilla, 6 = Maku Mouth-Open)
; Placed in Bank $34 free tail ($34EE00-$34EFFF, after Gust Jar $34ECE1 and
; strictly below Mirror Shield $34F000) so Overworld <$34BC00 stays untouched
; while keeping JSR ShakeScreen same-bank and low WRAM mirrored.
pushpc
org $34EE00 ; @manifest-org-bank=$34
MakuMouth_Bank34Start:

Overworld_AnimateEntrance_Dispatch:
{
  STA.w $02E4
  STA.w $0FC1
  STA.w $0710
  CMP.b #$06 : BEQ .maku_mouth
  DEC A : ASL A : TAX
  JML $1BCAD0 ; bank $1B: JSR (.vectors, X) : RTL
.maku_mouth
  PHB : PHK : PLB
  JSR MakuTree_MouthOpenAnimation
  PLB
  RTL
}

; =========================================================
; Maku Tree Mouth-Open (SW $80 -> Room $0012 Hall of Secrets)
;
; Triggered with $04C6 = #$06 right after first briefing $20 closes.
; Sealed mouth tiles on SW $80:
;   (7,11) $058E = $0C02 -> $0CCC, (8,11) $0590 = $0C00 -> $0CCD
;   (7,12) $060E = $0C03 -> $0CCE, (8,12) $0610 = $0C07 -> $0CD5
; Mirrors Castle_EntranceAnimation ($B0 state, $C8 timer, Overworld_DrawMap16_Persist,
; ShakeScreen, SFX3, and Lyra_TailEvent_Store bit $20 on SW $80).

MakuTree_MouthOpenAnimation:
{
  LDA.b $B0 : ASL A : TAX
  JSR.w (.AnimationFrames, X)
  RTS

  .AnimationFrames
  dw MakuMouth_Frame0
  dw MakuMouth_Frame1
  dw MakuMouth_Frame2
  dw MakuMouth_Finish

  ; Frame 0: Tremor buildup before the bark splits open
  MakuMouth_Frame0:
  {
    LDA.b $C8 : BNE .hold
      LDA.b #$07 : STA.w $012F ; SFX3.07 low rumble
    .hold
    JSR ShakeScreen
    INC.b $C8 : LDA.b $C8 : CMP.b #$18 : BNE .wait
      INC.b $B0
      STZ.b $C8
    .wait
    RTS
  }

  ; Frame 1: Upper mouth arch cracks open (7,11)=$0CCC, (8,11)=$0CCD
  MakuMouth_Frame1:
  {
    LDA.b $C8 : BNE .hold
      REP #$30
      LDA.w #$0CCC : LDX.w #$058E : JSL Overworld_DrawMap16_Persist
      LDA.w #$0CCD : LDX.w #$0590 : JSL Overworld_DrawMap16_Persist
      SEP #$30
      INC.b $14
      LDA.b #$16 : STA.w $012F ; SFX3.16 stone/wood parting
    .hold
    JSR ShakeScreen
    INC.b $C8 : LDA.b $C8 : CMP.b #$1A : BNE .wait
      INC.b $B0
      STZ.b $C8
    .wait
    RTS
  }

  ; Frame 2: Lower doorway swings open (7,12)=$0CCE, (8,12)=$0CD5 + secret chime
  MakuMouth_Frame2:
  {
    LDA.b $C8 : BNE .hold
      REP #$30
      LDA.w #$0CCE : LDX.w #$060E : JSL Overworld_DrawMap16_Persist
      LDA.w #$0CD5 : LDX.w #$0610 : JSL Overworld_DrawMap16_Persist
      SEP #$30
      INC.b $14
      LDA.b #$1B : STA.w $012F ; SFX3.1B secret/opening chime
    .hold
    JSR ShakeScreen
    INC.b $C8 : LDA.b $C8 : CMP.b #$1A : BNE .wait
      INC.b $B0
      STZ.b $C8
    .wait
    RTS
  }

  ; Frame 3: Stop shake, brief settle, persist SW $80 bit $20, release overlay
  MakuMouth_Finish:
  {
    LDA.b $C8 : BNE .hold
      STZ.w $011A
      STZ.w $011B
      STZ.w $011C
      STZ.w $011D
    .hold
    INC.b $C8 : LDA.b $C8 : CMP.b #$0C : BNE .wait
      STZ.b $C8
      STZ.w $04C6
      STZ.b $B0
      STZ.w $0710
      STZ.w $02E4
      STZ.w SprFreeze
      STZ.w $0FC1
      STZ.w $011A
      STZ.w $011B
      STZ.w $011C
      STZ.w $011D
      LDX.b $8A
      if !SPECIAL_OVERWORLD_NATIVE == 1
        JSL Lyra_TailEvent_Load
      else
        LDA.l $7EF280, X
      endif
      ORA.b #$20
      if !SPECIAL_OVERWORLD_NATIVE == 1
        JSL Lyra_TailEvent_Store
      else
        STA.l $7EF280, X
      endif
    .wait
    RTS
  }
}

MakuMouth_Bank34End:

; =========================================================
; Mount Snowpeak ($03-$07) Frigid Water Hazard
; Hooked at $079657 (LinkState_Swimming .not_diving, replaces STZ $3A : STZ $3C).
; Entry/Exit: M=8, X=8, DBR=$07, D=$0000. Preserves X, Y, DBR, M/X.
; Even with Flippers, swimming unfrozen Snowpeak water deals periodic cold
; damage (gated by $031F blink timer) and recoils Link backward so Ice Rod
; water freezing ($00B7) is required to cross safely.
Snowpeak_FrigidWaterCheck:
{
  STZ.b $3A
  STZ.b $3C
  LDA.b $1B : BNE .done               ; outdoors only
  LDA.b $10 : CMP.b #$09 : BNE .done  ; Overworld module only
  LDA.b $11 : BNE .done               ; normal play only (not scrolling/transition)
  LDA.b $8A : CMP.b #$03 : BCC .done
  CMP.b #$08 : BCS .done              ; Snowpeak areas $03-$07 only
  LDA.l $7EF356 : BEQ .done           ; without Flippers, vanilla drowning handles it
  LDA.w $031F : BNE .done             ; respect hurt/blink invincibility (~58f cadence)
  LDA.w $037B : BNE .done             ; respect invincibility
  LDA.w $0373 : BNE .done             ; don't overwrite already-queued damage

  ; Cold damage: 1 full heart ($08) in Green Mail, half heart ($04) in Blue/Red Mail.
  LDA.l $7EF35B : BNE .armored
    LDA.b #$08
    BRA .set_dmg
  .armored
    LDA.b #$04
  .set_dmg
  STA.w $0373

  ; Clear Zora diving if active, then recoil backward opposite Link's facing ($2F).
  STZ.w $0AAB                         ; !ZoraDiving = 0
  LDA.b #$01 : STA.b $4D              ; LinkState_Swimming -> LinkState_Recoil
  LDA.b #$0A : STA.b $46              ; 10-frame pushback timer
  LDA.b #$04 : STA.b $24              ; small hop so Z-arc lands cleanly ($24=$FF,$29=$FF)
  STZ.b $25
  LDA.b #$10 : STA.b $29
  PHX
  LDA.b $2F : LSR A : AND.b #$03 : TAX
  LDA.l .recoil_y, X : STA.b $27
  LDA.l .recoil_x, X : STA.b $28
  PLX
.done
  RTL

.recoil_y db $14, $EC, $00, $00       ; facing U->push D, D->U, L->0, R->0
.recoil_x db $00, $00, $14, $EC       ; facing U->0, D->0, L->R, R->L
}
Snowpeak_FrigidWaterBank34End:
assert pc() <= $34F000, "MakuTree_MouthOpenAnimation/Snowpeak_FrigidWater exceeded Bank $34 tail ($34EE00-$34EFFF)"
pullpc

pushpc
assert read4($079657) == $3C643A64, "LinkState_Swimming .not_diving STZ $3A : STZ $3C at $079657 moved"
org $079657 ; @hook module=Overworld name=Snowpeak_FrigidWaterCheck kind=jsl target=Snowpeak_FrigidWaterCheck expected_m=8 expected_x=8 protected_size=4
  JSL Snowpeak_FrigidWaterCheck
assert pc() == $07965B
pullpc

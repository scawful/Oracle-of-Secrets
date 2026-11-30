; =============================================================================
; Running Man ($74, OW $00) - MC 4BPP Sprite Sheet + Slot 3 NMI Streamer
; =============================================================================
; Replaces vanilla Sprite_74_RunningBoy drawing on Light World OW $00 ($8A=$00,
; INDOORS=$00, WORLD=$00) with the approved Minish Cap 4BPP linear sprite sheet
; (Data/graphics/npcs/mc_running_man_4bpp.4bpp, 2,048 B, 8 frames at 256 B/f).
;
; Architecture:
;   - 0 bytes in Bank $2B / Bank $32 (Bank $67 + two tiny Bank $05 hooks only).
;   - Preserves ALL Epona anti-loop/anti-cheese hooks in running_man_epona.asm.
;   - Streams 2,048 B over 8 frames (256 B/frame) into VRAM Slot 3 ($5C00..$5FFF,
;     OAM tiles $C0..$FF) via MidframeGuards NMI + NmiArbiter_TrySpend.
;   - Uses Universal Light World SP4 palette ($08 -> OAM attr $29 / $69 H-flip),
;     costing 0 CGRAM DMA bytes.
;   - Non-OW-$00 callers fall back cleanly to vanilla SpriteDraw_RunningBoy ($05EA53).
; =============================================================================

!RUNNING_MAN_NMI_UPLOAD = 1

if not(defined("RUNNING_MAN_WRAM_DEFINED"))
  !RUNNING_MAN_WRAM_DEFINED = 1
  RunningMan_VramState = $7F5ADB
  RunningMan_LastArea  = $7F5ADC
  RunningMan_LastInd   = $7F5ADD
endif

; -----------------------------------------------------------------------------
; Bank $05 Hooks (Sprite_74_RunningBoy prep & draw; Epona hooks untouched)
; -----------------------------------------------------------------------------
pushpc

; SpritePrep_RunningBoy.main ($05E896..$05E8A1 = 11 B + RTS)
; Vanilla: A9 02 9D B0 0E 9D E0 0D FE A0 0B 60
org $05E896
  assert read4($05E896) == $B09D02A9 && read4($05E89A) == $0DE09D0E
  JSL RunningMan_PrepHook|$800000
  NOP #7

; SpriteDraw_RunningBoy ($05EA4D..$05EA70)
; Vanilla: A9 02 85 06 64 07 BD E0 0D ...
org $05EA4D
  assert read4($05EA4D) == $068502A9 && read2($05EA51) == $0764
  JML RunningMan_DrawHook|$800000
  NOP #2

; -----------------------------------------------------------------------------
; Bank $67 Slice ($67AC00..$67B7FF after SkyLoomi, before CourageIslandGate)
; -----------------------------------------------------------------------------
org $67AC00 ; @manifest-org-bank=$67
if defined("SkyLoomi_Bank67End")
  assert SkyLoomi_Bank67End <= $67AC00, "SkyLoomi overlapped RunningMan Bank $67 slice ($67AC00)"
endif

RunningMan_Bank67Start:

; Returns Carry SET iff Light World OW $00 (INDOORS==0, OWSCR==0, WORLD==0).
; Entry: M=8. Preserves X, Y.
RunningMan_IsActiveContext:
{
  LDA.l $7E001B : BNE .no         ; INDOORS == $00
  LDA.l $7E008A : BNE .no         ; OWSCR == $00
  LDA.l $7EF3CA : BNE .no         ; WORLD == $00 (Light World)
    SEC : RTS
.no
  CLC : RTS
}

; Displaced SpritePrep_RunningBoy.main ($05E896..$05E8A0) + initial VRAM arm.
; Entry: M=8, X=8, DBR=$05, X = sprite slot index.
RunningMan_PrepHook:
{
  LDA.b #$02
  STA.l $7E0EB0, X                ; SprMiscE,X = $02 (Left)
  STA.l $7E0DE0, X                ; SprMiscC,X = $02
  INC.w $0BA0, X
  JSL RunningMan_EnsureVramLoaded|$800000
  RTL
}

; Arms the 8-stage 4BPP Slot-3 DMA on Light World OW $00 entry or invalidation.
; Preserves full 16-bit A, X, Y, caller P, and DBR. Pure Long WRAM accesses.
RunningMan_EnsureVramLoaded:
{
  PHP
  REP #$30
  PHA : PHX : PHY
  SEP #$30

  JSR RunningMan_IsActiveContext
  BCC .done

  ; Defer/re-arm while vanilla Graphics_IncrementalVRAMUpload ($19 / $0412) streams
  ; so Slot-3 4BPP tiles always overwrite any vanilla Slot-3 upload cleanly.
  LDA.l $7E0019 : BNE .arm
  LDA.l $7E0412 : BEQ +
  CMP.b #$10 : BCC .arm
+
  LDA.l RunningMan_VramState : BEQ .arm
  LDA.l $7E008A : CMP.l RunningMan_LastArea : BNE .arm
  LDA.l $7E001B : CMP.l RunningMan_LastInd : BNE .arm
.done
  REP #$30
  PLY : PLX : PLA
  PLP
  RTL

.arm
  LDA.l $7E008A : STA.l RunningMan_LastArea
  LDA.l $7E001B : STA.l RunningMan_LastInd
  LDA.b #$80 : STA.l RunningMan_VramState
  BRA .done
}

; Called from MidframeGuards_NmiDispatch ($008B25) when RunningMan_VramState < 0.
; Entry: M=8, X=16, DBR=$00, VMAIN=$80, DMA0=$1801.
; Exit : M=8, X=16, DBR=$00, $4304=#$7E, $4302=$0ADC; Carry SET if DMA ran.
RunningMan_NmiUpload:
{
  SEP #$20
  REP #$10

  JSR RunningMan_IsActiveContext : BCC .abort_near
  LDA.l $7E008A : CMP.l RunningMan_LastArea : BNE .abort_near
  LDA.l $7E001B : CMP.l RunningMan_LastInd : BNE .abort_near

  LDA.l RunningMan_VramState
  BPL .idle_near
  CMP.b #$88 : BCS .abort_near
  LDA.b $19 : BNE .yield_near
  LDA.w $0412 : BEQ +
  CMP.b #$10 : BCC .yield_near
+
  BRA .check_budget
.abort_near
  JMP .abort
.idle_near
  JMP .idle
.yield_near
  JMP .yield
.check_budget

  if defined("NMI_ARBITER_DEFINED")
    REP #$20
    LDA.w #256
    JSL NmiArbiter_TrySpend|$800000
    SEP #$20
    BCC +
      JMP .yield
    +
  endif

  PHX : PHY
  LDA.b #$80 : STA.w $2115
  LDA.b #RunningMan_GfxStart>>16 : STA.w $4304

  ; Stage s = RunningMan_VramState & #$07 (0..7)
  ; DMA source = RunningMan_GfxStart + (s * 256), VRAM word = $5C00 + (s * 128)
  REP #$20
  LDA.w #$1801 : STA.w $4300
  LDA.l RunningMan_VramState : AND.w #$0007
  XBA                                      ; s << 8 ($0000..$0700)
  PHA
  CLC : ADC.w #RunningMan_GfxStart&$FFFF : STA.w $4302
  PLA
  LSR A                                    ; s << 7 ($0000..$0380)
  CLC : ADC.w #$5C00 : STA.w $2116
  LDA.w #$0100 : STA.w $4305               ; 256 B linear burst
  SEP #$20
  LDA.b #$01 : STA.w $420B

  LDA.l RunningMan_VramState : INC A
  CMP.b #$88 : BCC +
    LDA.b #$01                             ; Stage 7 complete -> live!
  +
  STA.l RunningMan_VramState

  ; Restore animated BG DMA defaults for $008B5C
  LDA.b #$7E : STA.w $4304
  REP #$20
  LDA.w $0ADC : STA.w $4302
  SEP #$20
  PLY : PLX
  SEC
  RTL

.abort
  LDA.b #$00 : STA.l RunningMan_VramState
.yield
.idle
  CLC
  RTL
}

; Entered via JML from $05EA4D (M=8, X=8, DBR=$05, X = sprite slot).
; Exits via JML $05EA70 (RTS) or JML $05EA53 (vanilla fallback).
RunningMan_DrawHook:
{
  JSR RunningMan_IsActiveContext
  BCS .active
    LDA.b #$02 : STA.b $06
    STZ.b $07
    JML $05EA53

.active
  JSL RunningMan_EnsureVramLoaded|$800000

  ; Avoid partial/stale Slot-3 tiles until all 8 NMI stages have uploaded.
  LDA.l RunningMan_VramState
  CMP.b #$01
  BEQ .vram_ready
    JML $05EA70

.vram_ready
  JSL Sprite_PrepOamCoord|$800000
  BCC .on_screen
    JML $05EA70

.on_screen
  JSL Sprite_OAM_AllocateDeferToPlayer|$800000

  ; Direction = SprMiscE,X & #$03 (0=Up, 1=Down, 2=Left, 3=Right).
  ; Idle (Action 0) and Caught (Action 3) hold standing pose (phase 0).
  ; RunLeft/RunRight (Action 1/2) jog slowly while SprTimerA != 0, sprint when 0.
  LDA.w SprMiscE, X : AND.b #$03
  ASL #2
  STA.b $06

  LDA.w SprAction, X
  BEQ .stationary
  CMP.b #$03 : BEQ .stationary
    LDA.w SprTimerA, X : BNE .slow_jog
      LDA.b $1A : LSR #2 : BRA .have_phase
    .slow_jog
      LDA.b $1A : LSR #3
    .have_phase
      AND.b #$03 : ORA.b $06
      BRA .lookup_pose
  .stationary
    LDA.b $06

.lookup_pose
  PHX
  TAX
  LDA.l .pose_top_chr, X : STA.b $06
  LDA.l .pose_bot_chr, X : STA.b $07
  LDA.l .pose_attr, X    : STA.b $08
  PLX

  ; Emit Top 16x16 piece (y_off = -16, slot 0) and Bottom 16x16 piece (y_off = 0, slot 1)
  ; without clobbering DP $00..$05 so Sprite_DrawShadow uses exact sprite coordinates.
  LDY.b #$00
  REP #$20
  LDA.b $00 : STA.b ($90), Y
  AND.w #$0100 : STA.b $0E        ; $0F = bit 8 of screen X
  INY
  LDA.b $02 : CLC : ADC.w #$FFF0
  STA.b ($90), Y
  CLC : ADC.w #$0010 : CMP.w #$0100
  SEP #$20
  BCC .top_on_screen
    LDA.b #$F0 : STA.b ($90), Y
.top_on_screen
  INY
  LDA.b $06 : STA.b ($90), Y
  INY
  LDA.b $08 : STA.b ($90), Y

  LDY.b #$00
  LDA.b $0F : ORA.b #$02 : STA.b ($92), Y

  LDY.b #$04
  REP #$20
  LDA.b $00 : STA.b ($90), Y
  INY
  LDA.b $02 : STA.b ($90), Y
  CLC : ADC.w #$0010 : CMP.w #$0100
  SEP #$20
  BCC .bot_on_screen
    LDA.b #$F0 : STA.b ($90), Y
.bot_on_screen
  INY
  LDA.b $07 : STA.b ($90), Y
  INY
  LDA.b $08 : STA.b ($90), Y

  LDY.b #$01
  LDA.b $0F : ORA.b #$02 : STA.b ($92), Y

  JSL Sprite_DrawShadow|$800000
  JML $05EA70

  ; Pose LUT indexed by (dir << 2) | phase (0..15):
  ;   dir 0 (Up)   : Up0 ($C6/$E6), Up1 ($C8/$E8), attr $29
  ;   dir 1 (Down) : Down0 ($C0/$E0), Down1 ($C2/$E2), Down2 ($C4/$E4), Down1 ($C2/$E2), attr $29
  ;   dir 2 (Left) : Side0..2 ping-pong ($CA/$CC/$CE/$CC), attr $69 (H-flipped!)
  ;   dir 3 (Right): Side0..2 ping-pong ($CA/$CC/$CE/$CC), attr $29 (unflipped)
  .pose_top_chr
  db $C6, $C8, $C6, $C8           ; dir 0: Up
  db $C0, $C2, $C4, $C2           ; dir 1: Down
  db $CA, $CC, $CE, $CC           ; dir 2: Left (H-flipped Side)
  db $CA, $CC, $CE, $CC           ; dir 3: Right (unflipped Side)

  .pose_bot_chr
  db $E6, $E8, $E6, $E8           ; dir 0: Up
  db $E0, $E2, $E4, $E2           ; dir 1: Down
  db $EA, $EC, $EE, $EC           ; dir 2: Left
  db $EA, $EC, $EE, $EC           ; dir 3: Right

  .pose_attr
  db $29, $29, $29, $29           ; dir 0: Up
  db $29, $29, $29, $29           ; dir 1: Down
  db $69, $69, $69, $69           ; dir 2: Left (H-flip bit $40)
  db $29, $29, $29, $29           ; dir 3: Right
}

; 2,048 bytes: 128x32 linear 4BPP sheet -> Slot 3 CHR $C0..$FF ($5C00..$5FFF)
RunningMan_GfxStart:
  incbin "Data/graphics/npcs/mc_running_man_4bpp.4bpp"
RunningMan_GfxEnd:

assert RunningMan_GfxEnd-RunningMan_GfxStart == $0800, "RunningMan 4BPP GFX must be 2048 bytes (128x32 linear)"
assert (RunningMan_GfxStart>>16) == ((RunningMan_GfxEnd-1)>>16), "RunningMan GFX DMA source crossed bank"

RunningMan_Bank67End:
print "RunningMan Bank $67 end PC: ", pc, " (", dec(RunningMan_Bank67End-RunningMan_Bank67Start), " bytes)"
assert pc() <= $67B800, "RunningMan exceeded Bank $67 slice ($67AC00..$67B7FF before CourageIslandGate)"
pullpc

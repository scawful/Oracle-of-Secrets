; ==============================================================================
; Unified Multi-Directional Minish Portal Engine (Bank $62 low half)
; ==============================================================================
; Replaces Masks/minish_shrine_pots.asm while keeping ABI & symbol compatibility
; for Masks/shrine_origins.asm and Masks/mask_routines.asm:
;   - Shrine of Origins ($05 <-> $F7) 3 pots + Pearl chamber ($5D=#$17 pre-Pearl)
;   - All Underworld 0x011C pots & custom $64 pads (COLMAPA $7F2000 / COLMAPB $7F3000)
;   - All Overworld stumps (0x78C/0x78D Light World, 0x141..0x144 Dark World)
;   - N/S/E/W approach -> Jump + FeatherFlip / Pose $1B flip -> 24f center
;     clockwise spin-charge sparkle wind-up -> PlayerTransform poof -> settle.
;
; Bank $62 LoROM ($628000..$62BFFF) does NOT mirror LowRAM ($0000..$1FFF), so
; every entry point switches DBR=$00 (PHB : PEA.w $0000 : PLB : PLB) and every
; Bank $62 table read / $7ECFxx WRAM access uses .l 24-bit addressing.
; ==============================================================================

!MinishHop_SparkleAncilla = $0993C2

; Legacy Room $05 centers kept solely for direct $40/$42/$44 MinishPot_AdvanceHop
; test/fixture callers that bypass MinishPot_Contact.
MinishPot_LegacyCenterX:
  dw 2936, 2632, 2728
MinishPot_LegacyCenterY:
  dw 116, 156, 156

; Search order around $BD (dr, dc as signed words): center first, then +/-1.
MinishPot_SeedOffsets:
  dw  0,  0
  dw  0,  1
  dw  0, -1
  dw -1,  0
  dw  1,  0
  dw -1,  1
  dw -1, -1
  dw  1,  1
  dw  1, -1
MinishPot_SeedOffsetsEnd:

; 24-frame clockwise facing rotation ($2F: 0=Up -> 6=Right -> 2=Down -> 4=Left).
; Frames 0..11 rotate every 4f; frames 12..23 accelerate to every 2f.
MinishHop_SpinDirLut:
  db $00, $00, $00, $00
  db $06, $06, $06, $06
  db $02, $02, $02, $02
  db $04, $04, $00, $00
  db $06, $06, $02, $02
  db $04, $04, $00, $00

; ==============================================================================
; 1. Underworld $27 / $64 Universal Cluster Detection
; ==============================================================================

; Entry: M=16, X=16 (from Bank $07 $07D826 or $07D8A0 handlers).
; Out: C=1 makes matched pot $27 rim passable (hop queued/active/latched $80);
;      C=0 falls back to vanilla solid collision ($DDE1 / unrelated $27 blocks).
MinishPot_Contact:
{
  JML MinishPot_Contact_Fast|$800000
}
MinishPot_Contact_need_cluster:
{
  REP #$30
  PHB : PEA.w $0000 : PLB : PLB
  PHX : PHY
  LDA.b $00 : PHA : LDA.b $02 : PHA : LDA.b $04 : PHA
  LDA.b $06 : PHA : LDA.b $08 : PHA : LDA.b $0A : PHA

  LDA.b $BD
  JSR MinishPot_FindClusterFromCell
  BCS +
    JMP .solid
  +

  SEP #$30
  ; MinishPot_Contact_Fast already rejected cooldown (1..$3F), idle ($F0&$0F==0),
  ; and ineligible masks (!CurrentMask not in {0,5,6}), so any nonzero timer here
  ; is latched (>=$40) and passes straight through.
  LDA.l MinishHop_State : ORA.w MinishPortalTimer : BNE .passable
  JSL MinishPortal_CanAct_Long : BCS .queue
    JMP .solid

  .queue
  REP #$20
  LDA.b $06 : STA.l MinishHop_TargetX
  LDA.b $08 : STA.l MinishHop_TargetY
  LDA.b RoomIndex : ORA.w #$8000 : STA.l MinishHop_AreaStamp
  SEP #$20
  LDA.b #$01 : STA.l MinishHop_Kind
  LDA.b $2F  : STA.l MinishHop_OrigDir
  LDA.b #$00 : STA.l MinishHop_SpinPhase : STA.l MinishHop_FlipActive : STA.l MinishHop_Timer
  LDA.b #$01 : STA.l MinishHop_State
  LDA.b #$40 : STA.w MinishPortalTimer

  .passable
  REP #$30
  PLA : STA.b $0A : PLA : STA.b $08 : PLA : STA.b $06
  PLA : STA.b $04 : PLA : STA.b $02 : PLA : STA.b $00
  PLY : PLX : PLB : PLP
  SEC : RTL

  .solid
  REP #$30
  PLA : STA.b $0A : PLA : STA.b $08 : PLA : STA.b $06
  PLA : STA.b $04 : PLA : STA.b $02 : PLA : STA.b $00
  PLY : PLX : PLB : PLP
  CLC : RTL
}

; FastROM ($E6) pre-check + unrolled 9-cell interior $7F2000 reject in Bank $66
; unowned gap ($668D00..$668DFF, after TradingQuest $668C5F, before Puffstool $668E00).
pushpc
org $668D00 ; @manifest-org-bank=$66
MinishPot_Contact_Fast:
{
  PHP
  SEP #$20
  LDA.l MinishHop_State : BNE .go_scan
  LDA.l MinishPortalTimer : BEQ .chk_idle
  CMP.b #$40 : BCS .go_scan
    PLP : CLC : RTL
  .chk_idle
  LDA.b $F0 : AND.b #$0F : BEQ .solid
  LDA.l $7E0000+!CurrentMask : BEQ .go_scan
  CMP.b #$05 : BEQ .go_scan
  CMP.b #$06 : BEQ .go_scan
  .solid
  PLP : CLC : RTL
  .go_scan
  ; Run 9-cell interior $64 reject BEFORE pushing $00..$0A / switching DBR.
  REP #$30
  PHX
  LDA.b $BD
  JSL MinishPot_FastInteriorScan|$800000 : BCS .hit
    PLX : PLP : CLC : RTL
  .hit
  PLX
  JML MinishPot_Contact_need_cluster|$800000
}

; Input: M=16, X=16, A = cell ($0000..$1FFF).
; Output: C=0 means guaranteed no $64 in 3x3 interior neighborhood (fast reject);
;         C=1 means $64 present or edge row/col (run exact MinishPot_SeedOffsets expansion), A = cell.
MinishPot_FastInteriorScan:
{
  TAX
  AND.w #$003F : DEC A : CMP.w #$003E : BCS .slow
  TXA : AND.w #$0FC0 : SEC : SBC.w #$0040 : CMP.w #$0F80 : BCS .slow
  SEP #$20
  LDA.l $7F2000, X    : CMP.b #$64 : BEQ .hit
  LDA.l $7F2000+1, X  : CMP.b #$64 : BEQ .hit
  LDA.l $7F2000-1, X  : CMP.b #$64 : BEQ .hit
  LDA.l $7F2000-64, X : CMP.b #$64 : BEQ .hit
  LDA.l $7F2000+64, X : CMP.b #$64 : BEQ .hit
  LDA.l $7F2000-63, X : CMP.b #$64 : BEQ .hit
  LDA.l $7F2000-65, X : CMP.b #$64 : BEQ .hit
  LDA.l $7F2000+65, X : CMP.b #$64 : BEQ .hit
  LDA.l $7F2000+63, X : CMP.b #$64 : BEQ .hit
  REP #$20
  CLC : RTL
  .hit
  REP #$20
  .slow
  TXA
  SEC : RTL
}
assert pc() <= $668E00, "MinishPot_Contact_Fast exceeded Bank $66 slice ($668D00..$668DFF)"
pullpc

; Input: M=16, X=16, DBR=$00, A = cell ($0000..$1FFF as in $BD).
; Clobbers: A, X, Y, DP $00..$0B.
; Output: C=1 if a contiguous $64 cluster exists around A; $06=TargetX, $08=TargetY.
MinishPot_FindClusterFromCell:
{
  JSL MinishPot_FastInteriorScan|$800000 : BCS .slow_seed
    RTS
  .slow_seed
  STA.b $0A
  AND.w #$1000 : STA.b $00           ; $00 = layer_base ($0000 COLMAPA / $1000 COLMAPB)
  LDA.b $0A : AND.w #$003F : STA.b $04 ; $04 = c0
  LDA.b $0A : AND.w #$0FC0 : LSR #6 : STA.b $02 ; $02 = r0

  LDX.w #$0000
  .find_seed
    LDA.b $02 : CLC : ADC.l MinishPot_SeedOffsets, X
    CMP.w #$0040 : BCS .next_seed
    STA.b $06                        ; cand_r
    LDA.b $04 : CLC : ADC.l MinishPot_SeedOffsets+2, X
    CMP.w #$0040 : BCS .next_seed
    STA.b $08                        ; cand_c

    PHX
    LDA.b $06 : ASL #6 : ORA.b $08 : ORA.b $00 : TAX
    LDA.l $7F2000, X : AND.w #$00FF
    PLX
    CMP.w #$0064 : BEQ .found_seed
  .next_seed
    INX #4
    CPX.w #(MinishPot_SeedOffsetsEnd-MinishPot_SeedOffsets) : BNE .find_seed
  CLC : RTS

  .found_seed
  ; $02 = sr, $04 = sc
  LDA.b $06 : STA.b $02
  LDA.b $08 : STA.b $04

  ; Expand horizontally along sr (max 3 steps each direction, clamped 0..63)
  LDA.b $04 : STA.b $06              ; $06 = min_c
  LDY.w #$0003
  .scan_left
    LDA.b $06 : BEQ .done_left
    DEC A : STA.b $0A
    LDA.b $02 : ASL #6 : ORA.b $0A : ORA.b $00 : TAX
    LDA.l $7F2000, X : AND.w #$00FF
    CMP.w #$0064 : BNE .done_left
      LDA.b $0A : STA.b $06
      DEY : BNE .scan_left
  .done_left

  LDA.b $04 : STA.b $08              ; $08 = max_c
  LDY.w #$0003
  .scan_right
    LDA.b $08 : CMP.w #$003F : BCS .done_right
    INC A : STA.b $0A
    LDA.b $02 : ASL #6 : ORA.b $0A : ORA.b $00 : TAX
    LDA.l $7F2000, X : AND.w #$00FF
    CMP.w #$0064 : BNE .done_right
      LDA.b $0A : STA.b $08
      DEY : BNE .scan_right
  .done_right

  ; Expand vertically along sc (max 3 steps each direction, clamped 0..63)
  LDA.b $02 : STA.b $0A              ; $0A = min_r
  LDY.w #$0003
  .scan_up
    LDA.b $0A : BEQ .done_up
    DEC A
    ASL #6 : ORA.b $04 : ORA.b $00 : TAX
    LDA.l $7F2000, X : AND.w #$00FF
    CMP.w #$0064 : BNE .done_up
      DEC.b $0A
      DEY : BNE .scan_up
  .done_up

  ; $02 no longer needed as sr once max_r starts: reuse $02 = max_r
  LDY.w #$0003
  .scan_down
    LDA.b $02 : CMP.w #$003F : BCS .done_down
    INC A
    ASL #6 : ORA.b $04 : ORA.b $00 : TAX
    LDA.l $7F2000, X : AND.w #$00FF
    CMP.w #$0064 : BNE .done_down
      INC.b $02
      DEY : BNE .scan_down
  .done_down

  ; TargetX = ((RoomIndex & #$000F) << 9) + ((min_c + max_c + 1) * 4) - 8
  LDA.b $06 : CLC : ADC.b $08 : INC A : ASL #2 : SEC : SBC.w #$0008
  STA.b $06
  LDA.b RoomIndex : AND.w #$000F : ASL #9
  CLC : ADC.b $06 : STA.b $06

  ; TargetY = ((RoomIndex & #$FFF0) << 5) + ((min_r + max_r + 1) * 4) - 16
  LDA.b $0A : CLC : ADC.b $02 : INC A : ASL #2 : SEC : SBC.w #$0010
  STA.b $08
  LDA.b RoomIndex : AND.w #$FFF0 : ASL #5
  CLC : ADC.b $08 : STA.b $08

  SEC : RTS
}

; ==============================================================================
; 2. State Machine Maintain & Legacy $40/$42/$44 Entry
; ==============================================================================

; Preserved entry when MinishPortalTimer & #$E0 == #$40 with MinishHop_State == 0.
MinishPot_AdvanceHop:
{
  PHB : PEA.w $0000 : PLB : PLB
  PHP : SEP #$30 : PHX : PHY

  LDA.l MinishHop_State : BNE .dispatch

  ; Legacy $40/$42/$44 Room $05 direct queue compatibility
  LDA.b $1B : BEQ .legacy_cancel
  LDA.b RoomIndex : CMP.b #$05 : BNE .legacy_cancel
  LDA.b RoomIndex+1 : BNE .legacy_cancel
  LDA.w MinishPortalTimer : AND.b #$10 : BNE .legacy_cancel
  LDA.w MinishPortalTimer : AND.b #$0F
  CMP.b #$05 : BCS .legacy_cancel
  TAX
  REP #$20
  LDA.l MinishPot_LegacyCenterX, X : STA.l MinishHop_TargetX
  LDA.l MinishPot_LegacyCenterY, X : STA.l MinishHop_TargetY
  LDA.b RoomIndex : ORA.w #$8000 : STA.l MinishHop_AreaStamp
  SEP #$20
  LDA.b #$01 : STA.l MinishHop_Kind
  LDA.b $2F  : STA.l MinishHop_OrigDir
  LDA.b #$00 : STA.l MinishHop_SpinPhase : STA.l MinishHop_FlipActive : STA.l MinishHop_Timer
  LDA.b #$01 : STA.l MinishHop_State
  LDA.b #$40 : STA.w MinishPortalTimer
  BRA .dispatch

  .legacy_cancel
  STZ.w MinishPortalTimer
  PLY : PLX : PLP : PLB
  RTL

  .dispatch
  BRA MinishHop_DispatchBody
}

; Per-frame MinishHop state machine entry called from MinishPortal_Maintain.
; Entry/Exit: M=8, X=8, preserves X, Y, P, DBR.
MinishHop_Maintain:
{
  PHB : PEA.w $0000 : PLB : PLB
  PHP : SEP #$30 : PHX : PHY

  MinishHop_DispatchBody:
  JSR MinishHop_CheckContextValid : BCS .ctx_ok
    BRL .cancel
  .ctx_ok

  LDA.l MinishHop_State
  CMP.b #$01 : BEQ .state_queued
  CMP.b #$02 : BEQ .state_airborne
  CMP.b #$03 : BNE + : BRL .state_windup : +
  CMP.b #$04 : BNE + : BRL .state_settle : +
  BRL .done

  ; --- State 1: Launch hop + FeatherFlip (Human) / Pose $1B (Minish/GBC) ---
  .state_queued
  JSL MinishPortal_CanAct_Long : BCS .can_launch
    BRL .cancel
  .can_launch
  LDA.b $2F : STA.l MinishHop_OrigDir
  JSR MinishHop_Launch
  LDA.b #$01 : STA.w $012E            ; jump SFX
  LDA.b #$40 : STA.w MinishPortalTimer
  LDA.b #$20 : STA.l MinishHop_Timer  ; 32f safety timeout
  LDA.b #$00 : STA.l MinishHop_SpinPhase
  LDA.b #$02 : STA.l MinishHop_State

  ; Human ($00) -> external FeatherFlip; Minish ($05) / GBC ($06) -> Pose $1B tumble
  LDA.w !CurrentMask : BNE .arm_form_tumble
if !DISABLE_ITEMS == 0
    JSL FeatherFlip_StartExternal
endif
    BRA .launch_steer
  .arm_form_tumble
  LDA.b #$00 : STA.l MinishHop_FlipActive : STA.l FormAnim_Frame
  LDA.b #$1B : STA.l FormAnim_Pose
  LDA.b #$02 : STA.l FormAnim_Timer

  .launch_steer
  JSR MinishHop_SteerToTarget
  BRL .done

  ; --- State 2: Airborne flip & smooth center steer ---
  .state_airborne
  ; Abort safely if knocked into pit or deep water mid-hop
  LDA.b $5B : BNE .cancel_near
  LDA.b $5D : CMP.b #$04 : BEQ .cancel_near

  LDA.b #$40 : STA.w MinishPortalTimer
  LDA.b $4D : CMP.b #$02 : BNE .landed

  JSR MinishHop_SteerToTarget

  ; Drive Pose $1B tumble frames (0..5) when in Minish ($05) / GBC ($06)
  LDA.w !CurrentMask : BEQ .air_tick_tmr
    LDA.b #$1B : STA.l FormAnim_Pose
    LDA.b #$02 : STA.l FormAnim_Timer
    LDA.l MinishHop_SpinPhase : INC A : STA.l MinishHop_SpinPhase
    .mod18
      CMP.b #18 : BCC +
      SBC.b #18
      BRA .mod18
    +
    LDX.b #$FF
    .div3
      INX
      SEC : SBC.b #$03
      BCS .div3
    TXA : STA.l FormAnim_Frame

  .air_tick_tmr
  LDA.l MinishHop_Timer : BEQ .landed
  DEC A : STA.l MinishHop_Timer : BEQ .landed
  BRL .done

  .cancel_near
  BRL .cancel

  .landed
  REP #$20
  LDA.l MinishHop_TargetX : STA.b $22
  LDA.l MinishHop_TargetY : STA.b $20
  SEP #$20

  LDA.b #$00 : STA.l MinishHop_FlipActive
if !DISABLE_ITEMS == 0
  JSL FeatherFlip_ClearExternal
endif
  LDA.b #$FF : STA.l FormAnim_Pose
  LDA.b #$00 : STA.l FormAnim_Frame : STA.l FormAnim_Timer

  JSL MinishPortal_StopMotion_Long
  STZ.b $4D : STZ.b $46 : STZ.b $29
  LDA.b $5D : CMP.b #$02 : BNE + : STZ.b $5D : +
  LDA.b #$FF : STA.b $24 : STA.b $25

  LDA.b #$03 : STA.l MinishHop_State
  LDA.b #$18 : STA.l MinishHop_Timer  ; 24f clockwise spin-charge windup
  LDA.b #$00 : STA.l MinishHop_SpinPhase
  LDA.b #$40 : STA.w MinishPortalTimer
  LDA.b #$2B : STA.w $012F            ; windup chime SFX
  BRL .done

  ; --- State 3: Center spin-charge sparkle wind-up (24f) ---
  .state_windup
  LDA.b #$40 : STA.w MinishPortalTimer
  ; Keep Link centered & freeze walk/action input cleanly while preserving Start/Select
  REP #$20
  LDA.l MinishHop_TargetX : STA.b $22
  LDA.l MinishHop_TargetY : STA.b $20
  SEP #$20
  JSL MinishPortal_StopMotion_Long
  LDA.b #$CF : TRB.b $F0 : TRB.b $F4
  LDA.b #$C0 : TRB.b $F2 : TRB.b $F6

  ; elapsed = 24 - Timer (0..23)
  LDA.b #24 : SEC : SBC.l MinishHop_Timer
  CMP.b #24 : BCC + : LDA.b #23 : +
  TAX
  LDA.l MinishHop_SpinDirLut, X : STA.b $2F

  ; Bob $24 gently ($00 / $02) during spin
  TXA : AND.b #$04 : LSR A : STA.b $24 : STZ.b $25

  ; Spawn Form sparkle ancilla ($0993C2) every 4 frames (elapsed 0,4,8,12,16,20)
  TXA : AND.b #$03 : BNE .spin_dec
    LDA.b $00 : PHA : LDA.b $01 : PHA : LDA.b $02 : PHA : LDA.b $03 : PHA
    PHX : PHY
    LDY.b #$04 : LDA.b #$26
    JSL !MinishHop_SparkleAncilla
    SEP #$30
    PLY : PLX
    PLA : STA.b $03 : PLA : STA.b $02 : PLA : STA.b $01 : PLA : STA.b $00

  .spin_dec
  LDA.l MinishHop_Timer : DEC A : STA.l MinishHop_Timer
  BEQ .do_transform
  BRL .done

  .do_transform
  ; Save target/stamp/kind/origdir on stack across MinishPortal_Toggle_Long because
  ; Minish->Link calls ResetToLinkGraphics -> FormAbilities_ClearAll, zeroing MinishHop_*.
  LDA.l MinishHop_OrigDir   : PHA
  LDA.l MinishHop_Kind      : PHA
  REP #$20
  LDA.l MinishHop_AreaStamp : PHA
  LDA.l MinishHop_TargetY   : PHA
  LDA.l MinishHop_TargetX   : PHA
  SEP #$20

  JSL MinishPortal_Toggle_Long
  SEP #$30

  REP #$20
  PLA : STA.l MinishHop_TargetX : STA.b $22
  PLA : STA.l MinishHop_TargetY : STA.b $20
  PLA : STA.l MinishHop_AreaStamp
  SEP #$20
  PLA : STA.l MinishHop_Kind
  PLA : STA.l MinishHop_OrigDir : STA.b $2F

  LDA.b #$FF : STA.b $24 : STA.b $25
  LDA.b #$80 : STA.w MinishPortalTimer
  LDA.b #$04 : STA.l MinishHop_State
  LDA.b #$06 : STA.l MinishHop_Timer
  BRA .done

  ; --- State 4: Post-transform settle (6f), then walk off in any direction ---
  .state_settle
  LDA.b #$80 : STA.w MinishPortalTimer
  JSL MinishPortal_StopMotion_Long
  LDA.l MinishHop_Timer : DEC A : STA.l MinishHop_Timer : BNE .done
    LDA.b #$00 : STA.l MinishHop_State
    BRA .done

  .cancel
  if !DISABLE_ITEMS == 0
    JSL FeatherFlip_ClearExternal
  endif
  LDA.b #$FF : STA.l FormAnim_Pose
  LDA.b #$00 : STA.l FormAnim_Frame : STA.l FormAnim_Timer
  LDX.b #(MinishHop_WramEnd-MinishHop_WramStart-1)
  -
    STA.l MinishHop_WramStart, X
    DEX
    BPL -
  LDA.w MinishPortalTimer : AND.b #$E0 : CMP.b #$40 : BNE +
    STZ.w MinishPortalTimer
  +

  .done
  PLY : PLX : PLP : PLB
  RTL
}

; Check whether gameplay module and area/room stamp still match the active hop.
; Entry: M=8, X=8, DBR=$00. Out: C=1 valid, C=0 mismatch/abort.
MinishHop_CheckContextValid:
{
  LDA.l GameState : BEQ .invalid
  LDA.b $11 : BNE .invalid
  LDA.b $10
  CMP.b #$07 : BEQ .mod_ok
  CMP.b #$09 : BEQ .mod_ok
  CMP.b #$0B : BNE .invalid
  .mod_ok
  LDA.l MinishHop_Kind : BNE .chk_uw
    ; OW: expect $1B == 0 and AreaStamp == $0000|$8A
    LDA.b $1B : BNE .invalid
    REP #$20
    LDA.b $8A : AND.w #$00FF
    CMP.l MinishHop_AreaStamp
    SEP #$20
    BNE .invalid
    SEC : RTS

  .chk_uw
  LDA.b $1B : BEQ .invalid
  REP #$20
  LDA.b RoomIndex : ORA.w #$8000
  CMP.l MinishHop_AreaStamp
  SEP #$20
  BNE .invalid
  SEC : RTS

  .invalid
  CLC : RTS
}

; Start the native recoil arc before Link_ControlHandler runs.
; Entry: M=8, X=8, DBR=$00. Preserves X (required by Origins_PlatformFrame).
MinishHop_Launch:
{
  LDA.b #$02 : STA.b $5D : STA.b $4D
  LDA.b #$18 : STA.b $46
  LDA.b #$1C : STA.b $29 : STA.w $02C7
  LDA.b #$03 : STA.w $02C6
  STZ.b $24 : STZ.b $25
  STZ.b $30 : STZ.b $31 : STZ.b $6B
  RTS
}

; Steer smoothly toward (MinishHop_TargetX, MinishHop_TargetY) capped at 3 px/f.
MinishHop_SteerToTarget:
{
  PHP : REP #$20
  LDA.l MinishHop_TargetY : SEC : SBC.b $20
  JSR MinishPot_Speed
  STA.b $27
  REP #$20
  LDA.l MinishHop_TargetX : SEC : SBC.b $22
  JSR MinishPot_Speed
  STA.b $28
  PLP
  RTS
}

; Convert signed pixel distance to native velocity, capped at 3 px/frame.
; Entry: M=16, A = signed delta. Exit: M=8, A = velocity byte. Preserves X.
MinishPot_Speed:
{
  CMP.w #$0003 : BCC .scale
  CMP.w #$8000 : BCS .negative
    LDA.w #$0030 : BRA .ready
  .negative
  CMP.w #$FFFD : BCS .scale
    LDA.w #$FFD0 : BRA .ready
  .scale
  ASL #4
  .ready
  SEP #$20
  RTS
}

; ==============================================================================
; 3. Pre-Collision Directional Probes (OW Stumps + UW Pots) & Direct OW Tick
; ==============================================================================

; Called from MinishPortal_Maintain when MinishHop_State == 0 && Timer == 0.
; Entry/Exit: M=8, X=8, preserves X, Y, P, DBR.
MinishHop_ProbePreCollision:
{
  PHP : SEP #$20
  LDA.b $F0 : AND.b #$0F : BEQ .exit_none
  LDA.l MinishHop_State : BNE .exit_none
  LDA.l MinishPortalTimer : BNE .exit_none
  LDA.l $7E02B2 : BEQ .form_chk
  CMP.b #$05 : BEQ .form_chk
  CMP.b #$06 : BEQ .form_chk
.exit_none
  PLP
  RTL
.form_chk
  PHB : PEA.w $0000 : PLB : PLB
  SEP #$30 : PHX : PHY
  JSL MinishPortal_CanAct_Long|$800000 : BCC .exit_fast
  BRA .form_ok
  .exit_fast
  PLY : PLX : PLB : PLP
  RTL

  .form_ok
  LDA.b $1B : BNE .uw_probe
    ; Critical false-positive guard: $90 Zora arch & $AD Kydrog ship reuse Tile8 0x01D.
    LDA.b $8A
    CMP.b #$90 : BEQ .exit_fast
    CMP.b #$AD : BEQ .exit_fast
    ; Only areas with a stump (Masks/minish_stump_areas.asm). X/Y are 8-bit.
    TAX : LDA.l MinishStumpAreas|$800000, X : BEQ .exit_fast
    ; Only while a listed stump cell is within reach of the probes below.
    JSR MinishHop_StumpInReach : BCC .exit_fast

    REP #$30
    LDA.b $00 : PHA : LDA.b $02 : PHA : LDA.b $04 : PHA
    LDA.b $06 : PHA : LDA.b $08 : PHA : LDA.b $0A : PHA
    JSR MinishHop_ProbeOW
    REP #$30
    PLA : STA.b $0A : PLA : STA.b $08 : PLA : STA.b $06
    PLA : STA.b $04 : PLA : STA.b $02 : PLA : STA.b $00
    SEP #$30
    PLY : PLX : PLB : PLP
    RTL

  .uw_probe
  REP #$30
  LDA.b $00 : PHA : LDA.b $02 : PHA : LDA.b $04 : PHA
  LDA.b $06 : PHA : LDA.b $08 : PHA : LDA.b $0A : PHA
  JSR MinishHop_ProbeUW
  REP #$30
  PLA : STA.b $0A : PLA : STA.b $08 : PLA : STA.b $06
  PLA : STA.b $04 : PLA : STA.b $02 : PLA : STA.b $00
  SEP #$30
  PLY : PLX : PLB : PLP
  RTL
}

; Carry set when a stump cell of this area (Masks/minish_stump_areas.asm)
; overlaps the box MinishHop_ProbeOW can read: X-17..X+32 by Y-9..Y+40, so a
; cell origin within X-32..X+32 and Y-24..Y+40. Checked with margin as
; X-40..X+40 and Y-32..Y+48, modulo the area's map16 wrap ($070A/$070E) like
; the tile lookup. Carry clear means every probe read would miss $64.
; Entry: X = area ($8A, table byte nonzero), M=8, X=8, DBR=$00, DP=$0000.
; Exit: M=8, X=8. Clobbers A/X/Y; keeps $00-$0F.
MinishHop_StumpInReach:
{
  REP #$30
  LDA.w $070E : ASL #3 : ORA.w #$000F : PHA                 ; X wrap mask (px)
  LDA.w $070A : ORA.w #$000F : PHA                          ; Y wrap mask (px)
  LDA.l MinishStumpAreas|$800000, X : AND.w #$00FF : DEC A : TAX
  .next
    LDA.l MinishStumpCells|$800000, X : AND.w #$00FF
    CMP.w #$00FF : BEQ .none
    ASL #4 : SEC : SBC.b $22 : CLC : ADC.w #$0028
    AND 3, S : CMP.w #$0051 : BCS .skip                     ; |dx| <= 40
    LDA.l MinishStumpCells+1|$800000, X : AND.w #$00FF
    ASL #4 : SEC : SBC.b $20 : CLC : ADC.w #$0020
    AND 1, S : CMP.w #$0051 : BCC .found                    ; dy -32..+48
  .skip
    INX #2
    BRA .next
  .none
  PLA : PLA
  SEP #$30
  CLC : RTS
  .found
  PLA : PLA
  SEP #$30
  SEC : RTS
}

; Direct OW $64 collision entry from MinishPortal_Tick ($07DAF2 outside $90/$AD).
; Entry/Exit: M=8, X=8, preserves DP $00..$0F, X, Y, P, DBR.
MinishHop_QueueOWFromTick:
{
  PHB : PEA.w $0000 : PLB : PLB
  PHP : SEP #$30 : PHX : PHY
  LDA.b $1B : BNE .reject_area
  LDA.b $8A
  CMP.b #$90 : BEQ .reject_area
  CMP.b #$AD : BEQ .reject_area
  LDA.l MinishHop_State : BNE .reject_area
  LDA.w MinishPortalTimer : BEQ .sample
  .reject_area
  BRL .done_fast
  .sample

  REP #$30
  LDA.b $00 : PHA : LDA.b $02 : PHA : LDA.b $04 : PHA
  LDA.b $06 : PHA : LDA.b $08 : PHA : LDA.b $0A : PHA

if defined("SPECIAL_OVERWORLD_SHRINE_BEACH")
  ; Outdoor $00 is pixel Y and $02 is Tile8 X. Recheck the one contact
  ; pixel because item-action callers also use the tile dispatcher.
  LDA.b $8A : AND.w #$00FF : CMP.w #$0091 : BNE .scan_body
  LDA.b $02 : ASL #3 : STA.b $08
  LDA.b $00 : STA.b $0A
  JSR MinishHop_ReadOWPixel : CMP.w #$0064 : BNE .pop_done
  BRA .found
  .scan_body
endif
  ; Check body center first, then 4 corners of feet box [X..X+15, Y+8..Y+23]
  LDX.w #$0000
  .scan
    LDA.b $22 : CLC : ADC.l .body_dx, X : STA.b $08
    LDA.b $20 : CLC : ADC.l .body_dy, X : STA.b $0A
    JSR MinishHop_ReadOWPixel
    CMP.w #$0064 : BEQ .found
    INX #2
    CPX.w #$000A : BNE .scan
  BRA .pop_done

  .found
  LDA.b $08 : AND.w #$FFF8 : STA.b $08
  LDA.b $0A : AND.w #$FFF8 : STA.b $0A
  JSR MinishHop_QueueOWAtQXY

  .pop_done
  REP #$30
  PLA : STA.b $0A : PLA : STA.b $08 : PLA : STA.b $06
  PLA : STA.b $04 : PLA : STA.b $02 : PLA : STA.b $00
  SEP #$30

  .done_fast
  PLY : PLX : PLP : PLB
  RTL

  .body_dx: dw 8, 2, 13, 2, 13
  .body_dy: dw 16, 9, 9, 22, 22
}

; Read OW TileType at pixel ($08=X, $0A=Y). Entry: M=16, X=16, DBR=$00.
; Exit: M=16, X=16, A=TileType (0..$FF). Preserves $04, $06, $08, $0A, X, Y.
MinishHop_ReadOWPixel:
{
  PHX : PHY
  LDA.b $06 : PHA
  LDA.b $0A : AND.w #$FFF8 : STA.b $00
  LDA.b $08 : LSR #3 : STA.b $02
if !SPECIAL_OVERWORLD_SEMANTIC_ENABLED == 1
  JSL Overworld_MinishProbeTileType|$800000
else
  JSL MinishPortal_GetTileType
endif
  REP #$30
  AND.w #$00FF
  STA.b $00
  PLA : STA.b $06
  LDA.b $00
  PLY : PLX
  RTS
}

; Probe ahead along held D-pad on OW. M=16, X=16, DBR=$00.
; When both horizontal and vertical directions are held simultaneously (diagonal),
; alternate axes per frame via $1A bit 0 so diagonal probes match cardinal cost.
MinishHop_ProbeOW:
{
  LDA.b $F0
  BIT.w #$0003 : BEQ .vert_only
  BIT.w #$000C : BEQ .horiz_only
  LDA.b $1A : LSR A : BCS .vert_only
  .horiz_only
  LDA.b $F0 : AND.w #$0001 : BEQ + : JSR .try_right : BCS .ok : +
  LDA.b $F0 : AND.w #$0002 : BEQ .ok : JSR .try_left
  .ok
  RTS
  .vert_only
  LDA.b $F0 : AND.w #$0004 : BEQ + : JSR .try_down  : BCS .ok : +
  LDA.b $F0 : AND.w #$0008 : BEQ .ok : JSR .try_up
  RTS

  .try_right
  LDA.b $22 : CLC : ADC.w #$0010 : STA.b $04 ; near_x = X + 16
  LDA.w #$0008 : STA.b $06                   ; step_x = +8
  BRA .horiz_common

  .try_left
  LDA.b $22 : DEC A : STA.b $04              ; near_x = X - 1
  LDA.w #$FFF8 : STA.b $06                   ; step_x = -8

  .horiz_common
  ; Near strip: (near_x, Y+16 / Y+9 / Y+22)
  LDX.w #$0000
  LDY.w #$0000                               ; Y != 0 remembers hitting solid $01/$02
  .h_near
    LDA.b $04 : STA.b $08
    LDA.b $20 : CLC : ADC.l .h_dy, X : STA.b $0A
    JSR MinishHop_ReadOWPixel
    CMP.w #$0064 : BEQ .h_found
    CMP.w #$0001 : BEQ .h_mark_solid
    CMP.w #$0002 : BNE .h_next
    .h_mark_solid
      INY
    .h_next
    INX #2
    CPX.w #$0006 : BNE .h_near

  TYA : BEQ .h_fail
  ; Solid rim touched: check +step_x and +2*step_x across (Y+16, Y+8, Y+24)
  LDX.w #$0000
  .h_far
    LDA.b $04 : CLC : ADC.b $06 : STA.b $08
    LDA.b $20 : CLC : ADC.l .h_far_dy, X : STA.b $0A
    JSR MinishHop_ReadOWPixel
    CMP.w #$0064 : BEQ .h_found
    LDA.b $04 : CLC : ADC.b $06 : CLC : ADC.b $06 : STA.b $08
    JSR MinishHop_ReadOWPixel
    CMP.w #$0064 : BEQ .h_found
    INX #2
    CPX.w #$0006 : BNE .h_far
  .h_fail
  CLC : RTS

  .h_found
  LDA.b $08 : AND.w #$FFF8 : STA.b $08
  LDA.b $0A : AND.w #$FFF8 : STA.b $0A
  JSR MinishHop_QueueOWAtQXY
  SEC : RTS

  .h_dy:     dw 16, 9, 22
  .h_far_dy: dw 16, 8, 24

  .try_down
  LDA.b $20 : CLC : ADC.w #$0018 : STA.b $04 ; near_y = Y + 24
  LDA.w #$0008 : STA.b $06                   ; step_y = +8
  BRA .vert_common

  .try_up
  LDA.b $20 : CLC : ADC.w #$0007 : STA.b $04 ; near_y = Y + 7
  LDA.w #$FFF8 : STA.b $06                   ; step_y = -8

  .vert_common
  LDX.w #$0000
  LDY.w #$0000
  .v_near
    LDA.b $22 : CLC : ADC.l .v_dx, X : STA.b $08
    LDA.b $04 : STA.b $0A
    JSR MinishHop_ReadOWPixel
    CMP.w #$0064 : BEQ .v_found
    CMP.w #$0001 : BEQ .v_mark_solid
    CMP.w #$0002 : BNE .v_next
    .v_mark_solid
      INY
    .v_next
    INX #2
    CPX.w #$0006 : BNE .v_near

  TYA : BEQ .v_fail
  ; Solid rim touched: probe +step_y and +2*step_y (and same row +/-16px for 0x78C corner)
  LDX.w #$0000
  .v_far
    LDA.b $22 : CLC : ADC.l .v_far_dx, X : STA.b $08
    LDA.b $04 : STA.b $0A
    JSR MinishHop_ReadOWPixel
    CMP.w #$0064 : BEQ .v_found
    LDA.b $04 : CLC : ADC.b $06 : STA.b $0A
    JSR MinishHop_ReadOWPixel
    CMP.w #$0064 : BEQ .v_found
    LDA.b $04 : CLC : ADC.b $06 : CLC : ADC.b $06 : STA.b $0A
    JSR MinishHop_ReadOWPixel
    CMP.w #$0064 : BEQ .v_found
    INX #2
    CPX.w #$000A : BNE .v_far
  .v_fail
  CLC : RTS

  .v_found
  LDA.b $08 : AND.w #$FFF8 : STA.b $08
  LDA.b $0A : AND.w #$FFF8 : STA.b $0A
  JSR MinishHop_QueueOWAtQXY
  SEC : RTS

  .v_dx:     dw 8, 2, 13
  .v_far_dx: dw 8, 0, 16, -8, 24
}

; Input: M=16, DBR=$00, $08=qx, $0A=qy. Queues OW MinishHop State 1.
MinishHop_QueueOWAtQXY:
{
  LDA.b $08 : SEC : SBC.w #$0004 : STA.l MinishHop_TargetX
  LDA.b $0A : SEC : SBC.w #$0008 : STA.l MinishHop_TargetY
  LDA.b $8A : AND.w #$00FF : STA.l MinishHop_AreaStamp
  SEP #$20
  LDA.b #$00 : STA.l MinishHop_Kind
  STA.l MinishHop_SpinPhase : STA.l MinishHop_FlipActive : STA.l MinishHop_Timer
  LDA.b $2F  : STA.l MinishHop_OrigDir
  LDA.b #$01 : STA.l MinishHop_State
  LDA.b #$40 : STA.w MinishPortalTimer
  REP #$20
  RTS
}

; Probe ahead along held D-pad in Underworld COLMAPA/COLMAPB ($7F2000/$7F3000).
; M=16, X=16, DBR=$00.
MinishHop_ProbeUW:
{
  ; Hoist RoomIndex origin ($00=x0, $02=y0) and layer base ($06=$0000/$1000) ONCE.
  LDA.b RoomIndex : AND.w #$000F : ASL #9 : STA.b $00
  LDA.b RoomIndex : AND.w #$FFF0 : ASL #5 : STA.b $02
  LDA.w #$0000
  LDX.b $EE : TXA : AND.w #$0001 : BEQ + : LDA.w #$1000 : +
  STA.b $06

  LDA.b $F0 : AND.w #$0001 : BEQ + : JSR .try_right : BCS .ok : +
  LDA.b $F0 : AND.w #$0002 : BEQ + : JSR .try_left  : BCS .ok : +
  LDA.b $F0 : AND.w #$0004 : BEQ + : JSR .try_down  : BCS .ok : +
  LDA.b $F0 : AND.w #$0008 : BEQ + : JSR .try_up    : BCS .ok : +
  .ok
  RTS

  .try_right
  LDA.b $22 : CLC : ADC.w #$0010 : STA.b $08
  LDX.w #$0000
  -
    LDA.b $20 : CLC : ADC.l .h_dy, X : STA.b $0A
    JSR .probe_point : BCS .hit
    INX #2 : CPX.w #$0006 : BNE -
  CLC : RTS

  .try_left
  LDA.b $22 : DEC A : STA.b $08
  LDX.w #$0000
  -
    LDA.b $20 : CLC : ADC.l .h_dy, X : STA.b $0A
    JSR .probe_point : BCS .hit
    INX #2 : CPX.w #$0006 : BNE -
  CLC : RTS

  .try_down
  LDA.b $20 : CLC : ADC.w #$0018 : STA.b $0A
  LDX.w #$0000
  -
    LDA.b $22 : CLC : ADC.l .v_dx, X : STA.b $08
    JSR .probe_point : BCS .hit
    INX #2 : CPX.w #$0006 : BNE -
  CLC : RTS

  .try_up
  LDA.b $20 : CLC : ADC.w #$0007 : STA.b $0A
  LDX.w #$0000
  -
    LDA.b $22 : CLC : ADC.l .v_dx, X : STA.b $08
    JSR .probe_point : BCS .hit
    INX #2 : CPX.w #$0006 : BNE -
  CLC : RTS

  .hit
  SEC : RTS

  .h_dy: dw 16, 9, 22
  .v_dx: dw 8, 2, 13

  .p_no_near
  PLX : CLC : RTS

  ; Probe COLMAP at ($08=px_x, $0A=px_y) using hoisted ($00=x0, $02=y0, $06=layer).
  .probe_point
  PHX
  LDA.b $08 : SEC : SBC.b $00
  CMP.w #$0200 : BCS .p_no_near
  LSR #3 : STA.b $04                 ; local c (0..63)

  LDA.b $0A : SEC : SBC.b $02
  CMP.w #$0200 : BCS .p_no_near
  AND.w #$01F8 : ASL #3              ; (local r) << 6
  ORA.b $04 : ORA.b $06 : TAX

  SEP #$20
  LDA.l $7F2000, X
  CMP.b #$64 : BEQ .p_cluster_sep
  CMP.b #$27 : BEQ .p_cluster_sep
  REP #$20
  PLX : CLC : RTS

  .p_cluster_sep
  REP #$20
  LDA.b $00 : PHA : LDA.b $02 : PHA : LDA.b $06 : PHA
  LDA.b $08 : PHA : LDA.b $0A : PHA
  TXA
  JSR MinishPot_FindClusterFromCell
  BCC .p_restore_no
  PLY : PLY : PLY : PLY : PLY        ; discard saved $0A,$08,$06,$02,$00 on hit
  LDA.b $06 : STA.l MinishHop_TargetX
  LDA.b $08 : STA.l MinishHop_TargetY
  LDA.b RoomIndex : ORA.w #$8000 : STA.l MinishHop_AreaStamp
  SEP #$20
  LDA.b #$01 : STA.l MinishHop_Kind
  LDA.b $2F  : STA.l MinishHop_OrigDir
  LDA.b #$00 : STA.l MinishHop_SpinPhase : STA.l MinishHop_FlipActive : STA.l MinishHop_Timer
  LDA.b #$01 : STA.l MinishHop_State
  LDA.b #$40 : STA.w MinishPortalTimer
  REP #$20
  PLX : SEC : RTS

  .p_restore_no
  PLA : STA.b $0A : PLA : STA.b $08
  PLA : STA.b $06 : PLA : STA.b $02 : PLA : STA.b $00
  .p_no
  PLX : CLC : RTS
}

; ==============================================================================
; 4. Dismount Reach & Rearming Helpers (MinishPot_StillOnPot & OW Reach Latch)
; ==============================================================================

; Carry set when |LinkX - TargetX| < 22 AND |LinkY - TargetY| < 24.
; Entry: M=8, X=8, DBR=$00. Out: C=1 near, C=0 off (or cleared).
MinishHop_CheckNearTargetLocal:
{
  PHP : REP #$20
  LDA.l MinishHop_TargetX : ORA.l MinishHop_TargetY : BEQ .no
  LDA.b $22 : SEC : SBC.l MinishHop_TargetX
  CLC : ADC.w #21 : CMP.w #43 : BCS .no
  LDA.b $20 : SEC : SBC.l MinishHop_TargetY
  CLC : ADC.w #23 : CMP.w #47 : BCS .no
  PLP : SEC : RTS
  .no
  PLP : CLC : RTS
}

; Long JSL wrapper for OW distance-latch in MinishPortal_Maintain.
; Entry: M=8, X=8. Preserves DBR, X, Y, M/X.
MinishHop_StillNearTarget:
{
  PHB : PEA.w $0000 : PLB : PLB
  PHP : SEP #$20
  JSR MinishHop_CheckNearTargetLocal : BCS .yes
  PLP : PLB : CLC : RTL
  .yes
  PLP : PLB : SEC : RTL
}

; Clears cached target when $80 latch finishes rearming to 0.
MinishHop_ClearLatchTarget:
{
  PHP : REP #$20
  LDA.w #$0000
  STA.l MinishHop_TargetX
  STA.l MinishHop_TargetY
  STA.l MinishHop_AreaStamp
  PLP : RTL
}

; Carry set if Link is still within reach of the latched UW pot or standing on $64.
; Entry/Exit: M=8, X=8. Preserves DBR, X, Y, M/X.
MinishPot_StillOnPot:
{
  PHB : PEA.w $0000 : PLB : PLB
  PHP : SEP #$30
  LDA.b $1B : BNE + : JMP .no : +

  JSR MinishHop_CheckNearTargetLocal : BCC + : JMP .yes : +

  ; Fallback: also keep latched if Link's body overlaps any $64 cell in COLMAP
  PHX
  REP #$30
  LDA.b $00 : PHA : LDA.b $02 : PHA : LDA.b $04 : PHA
  LDA.b $EE : AND.w #$0001 : BEQ + : LDA.w #$1000 : BRA ++ : + : LDA.w #$0000 : ++
  STA.b $00
  LDX.w #$0000
  .chk_body
    LDA.b RoomIndex : AND.w #$000F : ASL #9 : STA.b $02
    LDA.b $22 : CLC : ADC.l .uw_dx, X : SEC : SBC.b $02
    CMP.w #$0200 : BCS .nxt
    LSR #3 : STA.b $04

    LDA.b RoomIndex : AND.w #$FFF0 : ASL #5 : STA.b $02
    LDA.b $20 : CLC : ADC.l .uw_dy, X : SEC : SBC.b $02
    CMP.w #$0200 : BCS .nxt
    AND.w #$01F8 : ASL #3
    PHX
    ORA.b $04 : ORA.b $00 : TAX
    LDA.l $7F2000, X : AND.w #$00FF
    PLX
    CMP.w #$0064 : BEQ .yes_pop_dp
    .nxt
    INX #2
    CPX.w #$000A : BNE .chk_body
  PLA : STA.b $04 : PLA : STA.b $02 : PLA : STA.b $00
  SEP #$30
  PLX

  .no
  PLP : PLB
  CLC : RTL

  .yes_pop_dp
  PLA : STA.b $04 : PLA : STA.b $02 : PLA : STA.b $00
  SEP #$30
  PLX
  .yes
  PLP : PLB
  SEC : RTL

  .uw_dx: dw 8, 2, 13, 2, 13
  .uw_dy: dw 16, 9, 9, 22, 22
}

; =============================================================================
; Core/beta1_temp_unlocks.asm — Temporary Beta 1 In-Game Activation & Grant Rules
; [BETA1_TEMP_REMOVE_FOR_1_0]
;
; Purpose:
;   Self-contained Beta 1 progression/feature activation hooks so playtesters can
;   exercise gameplay mechanics whose full story/quest gates are still WIP.
;
; Clean Removal for 1.0:
;   1. Flip `!ENABLE_BETA1_TEMP_UNLOCKS = 0` in Util/macros.asm (and run
;      `python3 Scripts/Build/set_feature_flags.py --profile defaults`), OR
;   2. Delete this file and every line tagged `; [BETA1_TEMP_REMOVE_FOR_1_0]`.
;   Zero bytes are emitted into Bank $2B; this module lives in Bank $60 free
;   space ($60C000-$60FFFF) and wires via one guarded JSL in LinkMain_FrameHook.
;
; Rules Implemented (Phase 1):
;   1. King of Red Lions (KORL_Unlocked $7EF439, Masks/korl_mount.asm):
;      - On OW $30 (Kalyxo Docks), when KORL_HasAnchor == 0 and KORL_Mounted == 0,
;        automatically seed the boat visibly moored beside the West Pier
;        (tx=14, ty=20; X=$00E4, Y=$0D40; facing Down $02) on verified deep
;        water (Tile16 $2CD, tt=$08) adjacent (<= 20 px) to walkable pier edge
;        tx=13 ($00D0, Tile16 $FC7, tt=$00), call KORL_InitDockedMoored, and
;        set KORL_Unlocked |= #$01.
;      - Unlock KORL_Unlocked ($7EF439 |= #$01) whenever:
;          * $7EF356 != 0 (Flippers owned), OR
;          * $8A >= #$80 (Lyra Sea / Special Overworld, < $C0), OR
;          * $8A == #$33 (Loom Beach), OR
;          * $8A == #$30 (Kalyxo Docks).
;   2. Extensible Beta1_UnlockRules table for Phase 2 item/mask/song rules.
; =============================================================================

; Verified Kalyxo Docks (OW $30) West Pier deep-water mooring coordinates
; (Oracle-of-Secrets.yazeproj/rom: Page $30 tile tx=14, ty=20 -> Tile16 $2CD tt=$08;
; walkable pier tx=13, ty=20 -> Tile16 $FC7 tt=$00 at $00D0..$00DF, distance <= 20 px).
!BETA1_KORL_DOCKS_AREA = $30 ; [BETA1_TEMP_REMOVE_FOR_1_0]
!BETA1_KORL_DOCKS_X    = $00E4 ; [BETA1_TEMP_REMOVE_FOR_1_0]
!BETA1_KORL_DOCKS_Y    = $0D40 ; [BETA1_TEMP_REMOVE_FOR_1_0]
!BETA1_KORL_DOCKS_DIR  = $02   ; [BETA1_TEMP_REMOVE_FOR_1_0] Facing Down toward open harbor

; Table rule condition kinds
!B1RULE_END            = $FF ; [BETA1_TEMP_REMOVE_FOR_1_0] Terminator
!B1RULE_AREA_EQ        = $00 ; [BETA1_TEMP_REMOVE_FOR_1_0] $8A == cond_arg
!B1RULE_AREA_GE        = $01 ; [BETA1_TEMP_REMOVE_FOR_1_0] $8A >= cond_arg && $8A < $C0
!B1RULE_SRAM_NZ        = $02 ; [BETA1_TEMP_REMOVE_FOR_1_0] ($7E0000 + cond_sram16) != 0
!B1RULE_ALWAYS         = $03 ; [BETA1_TEMP_REMOVE_FOR_1_0] Always true in outdoor gameplay

; Table grant modes
!B1MODE_ORA_BITS       = $00 ; [BETA1_TEMP_REMOVE_FOR_1_0] target |= grant_val
!B1MODE_SET_MIN        = $01 ; [BETA1_TEMP_REMOVE_FOR_1_0] target = max(target, grant_val)

macro Beta1_Rule(cond_kind, cond_arg, cond_sram, target_sram, grant_mode, grant_val) ; [BETA1_TEMP_REMOVE_FOR_1_0]
  if <cond_sram> != 0
    assert (<cond_sram>&$FF0000) == $7E0000, "Beta1_Rule cond_sram must live in bank $7E"
  endif
  assert (<target_sram>&$FF0000) == $7E0000, "Beta1_Rule target_sram must live in bank $7E"
  db <cond_kind>, <cond_arg>
  dw <cond_sram>&$FFFF, <target_sram>&$FFFF
  db <grant_mode>, <grant_val>
endmacro

; -----------------------------------------------------------------------------
; Per-Frame Hook from LinkMain_FrameHook (M=8, X=inherited, DP=$0000)
; Preserves X/Y, DBR, DP, and P (A is caller-saved by LinkMain_FrameHook).
; -----------------------------------------------------------------------------
Beta1_TempUnlocks_Tick: ; [BETA1_TEMP_REMOVE_FOR_1_0]
{
  PHP
  SEP #$20
  ; Fast early-out: skip indoors ($1B != 0), non-OW modules ($10 != $09/$0B),
  ; or mid-transition/scroll ($11 != 0).
  LDA.b $1B : BNE .fast_exit
  LDA.b $10 : CMP.b #$09 : BEQ .mod_ok
  CMP.b #$0B : BEQ .mod_ok
  .fast_exit
  PLP
  RTL

  .mod_ok
  LDA.b $11 : BNE .fast_exit

  REP #$10
  PHX : PHY : PHB
  SEP #$30

if defined("KORL_MOUNT_DEFINED")
  JSL KORL_EnsureInit
  JSR Beta1_CheckKorlDocksMooring
endif

  JSR Beta1_EvalUnlockRules

  PLB
  REP #$10
  PLY : PLX
  PLP
  RTL
}

if defined("KORL_MOUNT_DEFINED")
; -----------------------------------------------------------------------------
; Auto-moor King of Red Lions at Kalyxo Docks (OW $30) when unanchored/unmounted.
; Entry: M=8, X=8, DP=$0000. Preserves nothing except stack/DP.
; -----------------------------------------------------------------------------
Beta1_CheckKorlDocksMooring: ; [BETA1_TEMP_REMOVE_FOR_1_0]
{
  LDA.b $8A : CMP.b #!BETA1_KORL_DOCKS_AREA : BNE .done
  LDA.l KORL_HasAnchor : ORA.l KORL_Mounted : BNE .done
    LDA.b #$01 : STA.l KORL_HasAnchor
    LDA.b #!BETA1_KORL_DOCKS_AREA : STA.l KORL_AnchorArea
    LDA.b #!BETA1_KORL_DOCKS_DIR : STA.l KORL_AnchorDir
    REP #$20
    LDA.w #!BETA1_KORL_DOCKS_X : STA.l KORL_AnchorX
    LDA.w #!BETA1_KORL_DOCKS_Y : STA.l KORL_AnchorY
    SEP #$30
    LDA.b #$00 : PHA : PLB            ; KORL_InitDockedMoored requires DBR=$00
    JSR KORL_InitDockedMoored
    LDA.l KORL_Unlocked : BIT.b #!KORL_Flag_Unlocked : BNE .done
      ORA.b #!KORL_Flag_Unlocked : STA.l KORL_Unlocked
  .done
  RTS
}
endif

; -----------------------------------------------------------------------------
; Data-driven Beta 1 unlock rule table evaluator.
; Entry: M=8, X=8, DP=$0000. Zero DP scratch clobbered.
; -----------------------------------------------------------------------------
Beta1_EvalUnlockRules: ; [BETA1_TEMP_REMOVE_FOR_1_0]
{
  PHK : PLB                             ; DBR = Bank $60 for table reads
  SEP #$20
  REP #$10                              ; M=8, X=16, Y=16
  LDY.w #$0000

  .loop
  LDA.w Beta1_UnlockRules+0, Y
  CMP.b #!B1RULE_END : BEQ .done
  CMP.b #!B1RULE_AREA_EQ : BEQ .chk_area_eq
  CMP.b #!B1RULE_AREA_GE : BEQ .chk_area_ge
  CMP.b #!B1RULE_SRAM_NZ : BEQ .chk_sram_nz
  CMP.b #!B1RULE_ALWAYS  : BEQ .apply
    BRA .next

  .chk_area_eq
  LDA.b $8A
  CMP.w Beta1_UnlockRules+1, Y
  BEQ .apply
  BRA .next

  .chk_area_ge
  LDA.b $8A
  CMP.w Beta1_UnlockRules+1, Y
  BCC .next
  CMP.b #$C0
  BCS .next
  BRA .apply

  .chk_sram_nz
  REP #$20
  LDA.w Beta1_UnlockRules+2, Y : TAX    ; cond_sram16 in bank $7E
  SEP #$20
  LDA.l $7E0000, X
  BEQ .next

  .apply
  REP #$20
  LDA.w Beta1_UnlockRules+4, Y : TAX    ; target_sram16 in bank $7E
  SEP #$20
  LDA.w Beta1_UnlockRules+6, Y          ; grant_mode
  BNE .mode_min
    ; !B1MODE_ORA_BITS: set bits if not already set (avoids redundant SRAM writes)
    LDA.l $7E0000, X
    AND.w Beta1_UnlockRules+7, Y
    CMP.w Beta1_UnlockRules+7, Y
    BEQ .next
    LDA.l $7E0000, X
    ORA.w Beta1_UnlockRules+7, Y
    STA.l $7E0000, X
    BRA .next

  .mode_min
  ; !B1MODE_SET_MIN: raise target byte to at least grant_val
  LDA.l $7E0000, X
  CMP.w Beta1_UnlockRules+7, Y
  BCS .next
    LDA.w Beta1_UnlockRules+7, Y
    STA.l $7E0000, X

  .next
  REP #$20
  TYA : CLC : ADC.w #$0008 : TAY
  SEP #$20
  BRL .loop

  .done
  SEP #$30
  RTS
}

; -----------------------------------------------------------------------------
; Extensible Beta 1 Activation & Grant Rules Table (8 bytes per entry)
; Add rows here for any Beta 1 unobtainable/WIP-gated items, masks, or songs.
; -----------------------------------------------------------------------------
Beta1_UnlockRules: ; [BETA1_TEMP_REMOVE_FOR_1_0]
if defined("KORL_MOUNT_DEFINED")
  ; Flippers owned ($7EF356 != 0) -> unlock King of Red Lions summon ($7EF439 |= $01)
  %Beta1_Rule(!B1RULE_SRAM_NZ, $00, $7EF356, KORL_Unlocked, !B1MODE_ORA_BITS, !KORL_Flag_Unlocked)
  ; Lyra Sea / Special Overworld ($8A >= $80) -> unlock King of Red Lions
  %Beta1_Rule(!B1RULE_AREA_GE, $80, $000000, KORL_Unlocked, !B1MODE_ORA_BITS, !KORL_Flag_Unlocked)
  ; Loom Beach ($8A == $33) -> unlock King of Red Lions
  %Beta1_Rule(!B1RULE_AREA_EQ, $33, $000000, KORL_Unlocked, !B1MODE_ORA_BITS, !KORL_Flag_Unlocked)
  ; Kalyxo Docks ($8A == $30) -> unlock King of Red Lions
  %Beta1_Rule(!B1RULE_AREA_EQ, $30, $000000, KORL_Unlocked, !B1MODE_ORA_BITS, !KORL_Flag_Unlocked)
endif
  ; Terminator
  db !B1RULE_END, $00
  dw $0000, $0000
  db $00, $00
Beta1_UnlockRules_End:

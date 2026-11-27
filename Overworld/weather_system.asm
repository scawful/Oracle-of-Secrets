; =============================================================================
; Weather System — Phase 1 Intro Weather Arc (Bank $6D, $6DD800-$6DD87F)
;
; Boat-room rain: during the Part 0 storm before Link exits the boat
; (!Story2_Part0Storm set, GameState < 2, !Part00_BoatExited clear), the boat
; rooms $00AB (two-deck hold) and $00E9 (cabin) play muffled indoor rain
; (SFX1 = $03). Two writers share Weather_IsBoatRain:
;   - Weather_UnderworldRainSFX ($02838C UnderworldAdjustRainSFX hook): room
;     loads. Outside the boat rooms it returns without touching SFX1 ($012D),
;     like the master patch (vanilla write always skipped), so post-intro
;     ambience such as Song of Storms rain is never changed by interior loads.
;   - Weather_FloorIndicatorSFX1 (Menu/menu_hud.asm FloorIndicator, 1F while
;     GameState < 2): $03 in the boat rooms, otherwise the existing $05 stop,
;     so spiral-stair entry into $00E9 keeps the rain.
;
; Kept out of Bank $34 (<64 B headroom), $6CA000-$6CA7FF (SkyArc) and the
; reserved $6DE000-$6DFFFF (Data/resource_claims.json, Lane B).
; =============================================================================

; Carry set when the boat-room rain applies. Entry/exit M=8; X/Y, DBR and
; the caller's X width are untouched (A clobbered). D must be 0.
Weather_IsBoatRain:
{
  LDA.l GameState : CMP.b #$02 : BCS .no
  LDA.l StoryProgress2 : BPL .no ; bit 7 = !Story2_Part0Storm
  LDA.l Part00Flags : AND.b #!Part00_BoatExited : BNE .no

  PHP
  REP #$20
  LDA.b $A0
  CMP.w #$00AB : BEQ .yes
  CMP.w #$00E9 : BEQ .yes
  PLP
.no
  CLC
  RTS
.yes
  PLP
  SEC
  RTS
}

; Entry: M=8, X=8/16, DBR any, reached from $02:9BCF via JML at $02:838C.
; Exit:  M=8, X/Y/DBR preserved, RTL.
Weather_UnderworldRainSFX:
{
  JSR Weather_IsBoatRain : BCC .done
    LDA.b #$03 : STA.l $7E012D ; SFX1.03 muffled indoor rain
  .done
  RTL
}

; Called from FloorIndicator ($0AFD0C) in place of LDA #$05 : STA $012D.
; Entry: M=8, X=16, DBR=$0A. Exit: M=8, X/Y/DBR preserved, RTL.
Weather_FloorIndicatorSFX1:
{
  JSR Weather_IsBoatRain
  LDA.b #$05 ; SFX1.05 stop ambient (existing behavior)
  BCC .store
    LDA.b #$03 ; SFX1.03 muffled indoor rain in the boat rooms
  .store
  STA.l $7E012D
  RTL
}

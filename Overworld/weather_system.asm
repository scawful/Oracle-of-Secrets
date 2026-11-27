; =============================================================================
; Weather System — Phase 1 Intro Weather Arc (Bank $6D, $6DF000-$6DF7FF)
;
; Implements:
;   1. Weather_UnderworldRainSFX ($02838C UnderworldAdjustRainSFX hook):
;      During the Part 0 storm before Link exits the boat (!Story2_Part0Storm
;      set, GameState < 2, and !Part00_BoatExited clear), indoor boat rooms
;      $00AB (two-deck hold) and $00E9 (boat cabin) play muffled indoor rain SFX
;      (SFX1 = $03). All other interiors (houses, caves, dungeons, and post-boat
;      or post-Part0 revisits) stay silent (SFX1 = $05).
;   2. Weather_Current ($7ECFCB) byte tracking for Phase 1 & Phase 2 readiness:
;      0 = Clear, 1 = Overcast, 2 = Rain, 3 = Storm.
;
; Kept separate from Bank $34 (<64 B headroom) and $6CA000-$6CA7FF (SkyArc).
; =============================================================================

!Weather_BoatExitedBit = $20 ; Bit 5 of Part00Flags ($7EF30F)
Weather_Current        = $7ECFCB ; Free WRAM after RocsCape_MantleUploadedTag ($7ECFCA < $7ED000)

; Entry: M=8, X=8/16, DBR any, called from $02:9BCF via JML at $02:838C.
; Exit:  M=8, X/Y/DBR preserved, RTL.
Weather_UnderworldRainSFX:
{
  LDA.l GameState : CMP.b #$02 : BCS .silent
  LDA.l StoryProgress2 : AND.b #!Story2_Part0Storm : BEQ .silent
  LDA.l Part00Flags : AND.b #!Weather_BoatExitedBit : BNE .silent

  ; Keep muffled indoor rain exclusively inside boat rooms $00AB and $00E9.
  PHP
  REP #$20
  LDA.b $A0
  CMP.w #$00AB : BEQ .boat_rain
  CMP.w #$00E9 : BEQ .boat_rain
  PLP

.silent:
  LDA.b #$00 : STA.l Weather_Current
  LDA.b #$05 : STA.w $012D ; SFX1.05 explicit silence
  SEP #$20
  RTL

.boat_rain:
  PLP
  LDA.b #$03 : STA.l Weather_Current
  LDA.b #$03 : STA.w $012D ; SFX1.03 muffled indoor rain SFX
  SEP #$20
  RTL
}

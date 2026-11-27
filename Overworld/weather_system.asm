; =============================================================================
; Weather System — Phase 1 Intro Weather Arc (Bank $6D, $6DD800-$6DD87F)
;
; Weather_UnderworldRainSFX ($02838C UnderworldAdjustRainSFX hook):
;   During the Part 0 storm before Link exits the boat (!Story2_Part0Storm set,
;   GameState < 2, and !Part00_BoatExited clear), the boat rooms $00AB
;   (two-deck hold) and $00E9 (cabin) play muffled indoor rain (SFX1 = $03).
;   Every other case returns without touching SFX1 ($012D), exactly like the
;   master patch (CMP #$00 -> vanilla write always skipped), so post-intro
;   ambience such as Song of Storms rain is never changed by interior loads.
;
; Kept out of Bank $34 (<64 B headroom), $6CA000-$6CA7FF (SkyArc) and the
; reserved $6DE000-$6DFFFF (Data/resource_claims.json, Lane B).
; =============================================================================

; Entry: M=8, X=8/16, DBR any, called from $02:9BCF via JML at $02:838C.
; Exit:  M=8, X/Y/DBR preserved, RTL.
Weather_UnderworldRainSFX:
{
  LDA.l GameState : CMP.b #$02 : BCS .done
  LDA.l StoryProgress2 : BPL .done ; bit 7 = !Story2_Part0Storm
  LDA.l Part00Flags : AND.b #!Part00_BoatExited : BNE .done

  PHP
  REP #$20
  LDA.b $A0
  CMP.w #$00AB : BEQ .boat_rain
  CMP.w #$00E9 : BEQ .boat_rain
  PLP
  RTL

.boat_rain
  PLP
  LDA.b #$03 : STA.w $012D ; SFX1.03 muffled indoor rain
.done
  RTL
}

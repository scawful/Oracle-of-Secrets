; =========================================================
; D7 Dread Galleon first landing (wide OW $38/$39)
;
; The first time Song of Soaring lands Link on the Galleon deck, the camera
; pans east along the hull for 1 s and back, with Link's input locked, then
; ends exactly on the stock stop-5 view. Runs once per save (D7GalleonFlags
; TourDone). Included from Sprites/all_sprites.asm (Bank $31 tail).
;
; Song of Soaring stop 5 keeps the stock landing (Link X $0200, ScrollX $017A):
; it is on the deck component with entrance $35 (Overworld/travel_destinations.asm).
; The Dec 9 WIP's move to X $0180 put the feet on a 1-cell island; not used.
; The Dec 9 boarding box, $95/$96 writes, boat_obj VRAM restore and far-end
; $00BF cue are not carried (low-byte box, no restore of $95/$96, $8A is the
; parent $38 on a wide area, and $00BF is the D5 crow's-nest line).
; =========================================================

!D7_OW_PARENT          = $38     ; wide area: $8A holds the parent on $38 and $39
!D7_TOUR_FRAMES        = $78     ; 60 frames east, 59 west, last frame snaps home
!D7_TOUR_HOME_X        = $017A   ; stock stop-5 ScrollX
!D7_TOUR_EAST_MAX      = $0280

; Called from the custom_gfx boat-area load. M/X any; preserves P.
D7Galleon_OnBoatLoad:
{
  PHP
  SEP #$30
  LDA.l D7GalleonFlags : AND.b #!D7Gal_TourDone : BNE .no_tour
    LDA.b #!D7_TOUR_FRAMES : STA.l GalleonTour_Timer
  .no_tour
  PLP
  RTL
}

; Chained from LinkMain_FrameHook. M/X any; preserves P.
D7Galleon_OverworldTick:
{
  PHP
  SEP #$30
  LDA.b $1B : BNE .exit                 ; outdoors only
  LDA.b $10 : CMP.b #$09 : BNE .exit    ; overworld module
  LDA.b $11 : BNE .exit                 ; no submodule (transitions, menus)
  LDA.b $8A : CMP.b #!D7_OW_PARENT : BNE .exit
  LDA.l GalleonTour_Timer : BEQ .exit
    DEC A : STA.l GalleonTour_Timer
    BNE .tour_step
      ; Last frame: mark done, land exactly on the stock view, give control back.
      LDA.l D7GalleonFlags : ORA.b #!D7Gal_TourDone : STA.l D7GalleonFlags
      LDA.b #$00 : STA.l CUTSCENE       ; $7E02E4 (DBR unknown here: long store)
      REP #$20
      LDA.w #!D7_TOUR_HOME_X : STA.b $E2 : STA.b $E0
      BRA .exit
    .tour_step
    PHA
    LDA.b #$01 : STA.l CUTSCENE         ; $7E02E4: no player control during the pan
    PLA
    CMP.b #$3C : BCC .tour_west
      REP #$20
      LDA.b $E2 : CMP.w #!D7_TOUR_EAST_MAX : BCS .exit
        CLC : ADC.w #$0002 : STA.b $E2 : STA.b $E0
      BRA .exit
    .tour_west
      REP #$20
      LDA.b $E2 : CMP.w #!D7_TOUR_HOME_X+1 : BCC .exit
        SEC : SBC.w #$0002 : STA.b $E2 : STA.b $E0
  .exit
  PLP
  RTL
}

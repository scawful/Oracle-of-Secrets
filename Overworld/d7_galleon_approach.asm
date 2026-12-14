; =========================================================
; D7 Dread Galleon exterior approach (wide $38/$39)
;
; Sheet-safe: boat_obj owns OBJ $5000-$5FFF. No permanent OW sprites.
; Included from Sprites/all_sprites.asm (Bank $31 free tail).
; =========================================================

!D7_OW_PARENT          = $38
!D7_OW_CHILD           = $39
!D7_APPROACH_MSG       = $00BF
!D7_BOARD_SFX          = $26
!D7_TOUR_FRAMES        = $78
!GALLEON_BOARD_NMI_DEFINED = 1  ; Core/nmi_arbiter.asm slot-1 chain calls GalleonBoard_NmiUpload

; Song of Soaring stop 5 keeps the stock landing (Link X $0200, ScrollX $017A):
; it is on the deck component with entrance $35 (Overworld/travel_destinations.asm).
; The Dec 9 move to X $0180 put the feet on a 1-cell island, so it is not used.
!D7_TOUR_HOME_X        = $017A   ; stock stop-5 ScrollX; the pan returns here

D7Galleon_OnBoatLoad:
{
  PHP
  SEP #$30
  LDA.b #$00 : STA.l GalleonBoard_VramState
  LDA.l D7GalleonFlags : AND.b #!D7Gal_TourDone : BNE .no_tour
    LDA.b #!D7_TOUR_FRAMES : STA.l GalleonTour_Timer
  .no_tour
  PLP
  RTL
}

; Chained from LinkMain_FrameHook. Early exits use JMP (range >127).
D7Galleon_OverworldTick:
{
  PHP
  SEP #$30
  LDA.b $1B : BEQ +
    JMP .exit
  +
  LDA.b $10 : CMP.b #$09 : BEQ +
    JMP .exit
  +
  LDA.b $11 : BEQ +
    JMP .exit
  +
  LDA.b $8A : CMP.b #!D7_OW_PARENT : BEQ .on_ship
              CMP.b #!D7_OW_CHILD  : BEQ .on_ship
  JMP .exit
  .on_ship

  LDA.l GalleonTour_Timer : BEQ .check_far
    DEC A : STA.l GalleonTour_Timer
    BNE .tour_step
      LDA.l D7GalleonFlags : ORA.b #!D7Gal_TourDone : STA.l D7GalleonFlags
      REP #$20                          ; end exactly on the stock stop-5 camera
      LDA.w #!D7_TOUR_HOME_X : STA.b $E2 : STA.b $E0
      SEP #$20
      BRA .check_far
    .tour_step
    CMP.b #$3C : BCC .tour_west
      REP #$20
      LDA.b $E2 : CMP.w #$0280 : BCS .tour_done16
        CLC : ADC.w #$0002 : STA.b $E2 : STA.b $E0
      BRA .tour_done16
    .tour_west
      REP #$20
      LDA.b $E2 : CMP.w #!D7_TOUR_HOME_X+1 : BCC .tour_done16
        SEC : SBC.w #$0002 : STA.b $E2 : STA.b $E0
    .tour_done16
    SEP #$20
    JMP .exit

  .check_far
  LDA.b $8A : CMP.b #!D7_OW_CHILD : BNE .check_board
  LDA.l D7GalleonFlags : AND.b #!D7Gal_FarEndSeen : BNE .check_board
  LDA.b $F6 : AND.b #$80 : BEQ .check_board
  LDA.b $22 : CMP.b #$C0 : BCC .check_board
  LDA.l D7GalleonFlags : ORA.b #!D7Gal_FarEndSeen : STA.l D7GalleonFlags
  LDA.b #!D7_APPROACH_MSG : LDY.b #!D7_APPROACH_MSG>>8
  JSL $05E219
  JMP .exit

  .check_board
  LDA.b $8A : CMP.b #!D7_OW_PARENT : BNE .exit
  LDA.l D7GalleonFlags : AND.b #!D7Gal_Boarded : BNE .exit
  LDA.b $22 : CMP.b #$70 : BCC .exit
  LDA.b $22 : CMP.b #$B0 : BCS .exit
  LDA.b $20 : CMP.b #$70 : BCC .exit
  LDA.b $20 : CMP.b #$B0 : BCS .exit
  LDA.l D7GalleonFlags : ORA.b #!D7Gal_Boarded : STA.l D7GalleonFlags
  LDA.b #!D7_BOARD_SFX : STA.w $012E
  LDA.b #$10 : STA.b $95
  LDA.b #$0F : STA.b $96
  LDA.b #$80 : STA.l GalleonBoard_VramState
  .exit
  PLP
  RTL
}

GalleonBoard_NmiUpload:
{
  PHP
  SEP #$30
  LDA.l GalleonBoard_VramState
  BPL .idle
  CMP.b #$A0 : BCC .run
    LDA.b #$00 : STA.l GalleonBoard_VramState
    BRA .idle
  .run
  LDA.l Nmi_CustomDmaUsed : BNE .idle
  PHB : LDA.b #$00 : PHA : PLB
  LDA.l GalleonBoard_VramState : SEC : SBC.b #$80
  TAX
  LDA.b #$80 : STA.w $2115
  REP #$20
  TXA : AND.w #$00FF
  XBA
  PHA
  LSR : CLC : ADC.w #$5000 : STA.w $2116
  PLA : CLC : ADC.w #AdditionalBitmap : STA.w $4302
  LDA.w #$1801 : STA.w $4300
  LDA.w #$0100 : STA.w $4305
  SEP #$20
  LDA.b #AdditionalBitmap>>16 : STA.w $4304
  LDA.b #$01 : STA.w $420B
  STA.l Nmi_CustomDmaUsed
  LDA.b #$7E : STA.w $4304
  REP #$20
  LDA.w #$0ADC : STA.w $4302
  SEP #$20
  PLB
  LDA.l GalleonBoard_VramState : INC A : STA.l GalleonBoard_VramState
  .idle
  PLP
  RTL
}

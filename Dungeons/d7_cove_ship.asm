; =========================================================
; D7 Kydrog escape, part 2: $B7 cove -> Lyra Ship ($AD/$B5)
; =========================================================
; Rulings (decisions.org 2026-12-05):
;   "D7 escape lands at the $B7 cove, then the Lyra Ship" (scawful "1 yes")
;   "D7 cove-to-ship: swim with Flippers; Farore goes ahead" ("yeah swim is fine")
;
; Cove ($B7, entered from D7_LyraCoveExit / SkyD8_Module10OpenGate):
;   Link wakes on the sand with Farore beside him; after a beat Farore rises
;   north in a sparkle trail and goes ahead to the Lyra Ship. No boat here.
;   Sets D7Cove_FaroreAtShip; control returns.
; Crossing: no map writes. Link swims with Flippers ($B7 bay -> $B6 tip, then
;   pier -> starboard shallows).
; Ship ($AD/$B5, tall parent $AD): Farore waits on deck inside the starboard
;   rail gap (her own draw driver below; sheet $55 loads on entry). When Link
;   wades into the starboard notch she calls, the King of Red Lions sails in
;   from the open sea and moors beside Link (first meeting: KORL_Unlocked and
;   D7Cove_MetKoRL). Board with A/R as at any dock.
; Text (Act II story batch v2, scawful 2026-12-06, decisions.org): cove FCOVE
;   before she rises; ship FSH1, FSH2, then FSH3 with the call chime; after the
;   boat moors FSH4 and FSH4B. The scene waits while each box is open
;   (KORL_FrameTick runs only in Module $09).
;
; Runtime state reuses the Sky D8 arrival block (SkyD8_ArriveStage = 2 while
; a D7 scene runs, SkyD8_ArriveArea = its area), so KORL_FrameTick drives the
; scene and moves the approaching hull exactly as in the D8 ending.
;
; Bank $66 slice $66CC00-$66CFFF (Config/allocation_ownership.json
; "d7_cove_ship_bank66"). Every routine runs with DBR=$00, so .w addresses
; reach low WRAM.
; =========================================================

!D7Cove_FaroreAtShip = $02        ; D7Cove_Flags bit 1: Farore waits at the Lyra Ship
!D7Ship_Parent       = $AD        ; Lyra Ship tall area ($AD top, $B5 bottom)
!D7Ship_Lower        = $B5

; Farore on deck, just inside the starboard rail gap (tall-map px (312, 512)).
!D7Ship_FaroreX      = $0B38      ; world X of her 16 px body
!D7Ship_FaroreY      = $0C01      ; world Y of her lower half (upper half 12 px above)
; Starboard notch: shallow water between the rail gap and the open sea.
!D7Ship_NotchX0      = $0B48
!D7Ship_NotchX1      = $0BA0
!D7Ship_NotchY0      = $0BE0
!D7Ship_NotchY1      = $0C40
!D7Ship_BoatStartX   = $00A0      ; +160 px: hull starts off-screen east (open sea)
!D7Ship_BoatStopX    = $0028      ; +40 px: moors beside Link (hull clear of him), facing the ship (west)
!D7Ship_CallFrames   = 48
!D7Ship_HoldFrames   = 40

; Farore's lines (Act II story batch v2)
!D7Msg_Cove          = $027B     ; FCOVE $B7 cove arrival
!D7Msg_ShipDeck      = $027C     ; FSH1 Lyra Ship deck
!D7Msg_ShipCourage   = $027D     ; FSH2 pointing to Courage
!D7Msg_ShipCall      = $027E     ; FSH3 at the rail (King of Red Lions call)
!D7Msg_ShipAfter     = $027F     ; FSH4 after the King arrives
!D7Msg_ShipKing      = $0280     ; FSH4B the King line

; D7Cove_Phase values
!D7P_Wake    = $00
!D7P_Hold    = $01
!D7P_Rise    = $02
!D7P_CoveEnd = $03
!D7P_Call    = $04
!D7P_Sail    = $05
!D7P_Moored  = $06
!D7P_ShipEnd = $07

D7Cove_Phase = SkyD8_LinkDropY    ; unused outside D8 stage 1

pushpc
org $66CC00 ; @manifest-org-bank=$66
D7CoveShip_Start:

; ---------------------------------------------------------
; JSL from SkyD8_Module10OpenGate (OW $B7). Entry/Exit: M=8, X=8, DBR=$00.
; ---------------------------------------------------------
D7Cove_ArriveInit:
{
  PHX : PHY
  STZ.b $4B : STZ.b $5D : STZ.w $0345   ; visible, standing, not swimming
  LDA.b #$04 : STA.b $2F                ; face the bay mouth (west)
  STZ.b $24 : STZ.b $25
  JSL SkyD8_LoadFaroreSheet55_Long
  LDA.b #$02 : STA.l SkyD8_ArriveStage
  LDA.b #$00
  STA.l SkyD8_ArriveTmr : STA.l SkyD8_FaroreSway
  STA.l SkyD8_FaroreOffY : STA.l D7Cove_Phase
  STA.l SkyD8_BoatOffX : STA.l SkyD8_BoatOffX+1
  LDA.b #$FF : STA.l SkyD8_LoomiDropTmr ; busy flag for QA drivers
  PLY : PLX
  RTL
}

; ---------------------------------------------------------
; JML from SkyD8_LyraArriveTick when SkyD8_ArriveArea != $A4 (KORL_FrameTick).
; Entry M=8, X=8, DBR=$00. Exit RTL with A = KORL command
; (0 none, 1 pre-arm approaching hull, 2 update hull X = Link X + BoatOffX).
; ---------------------------------------------------------
D7Cove_Tick:
{
  LDA.l SkyD8_ArriveStage : BNE .active
    RTL                                 ; A = 0
  .active
  LDA.l D7Cove_Phase : CMP.b #!D7P_ShipEnd+1 : BCC .known
    JMP .ship_end
  .known
  ASL : TAX
  JMP (.phases, X)

  .phases
  dw .wake, .hold, .rise, .cove_end, .call, .sail, .moored, .ship_end

  ; --- Cove ($B7) -------------------------------------------
  .wake
  LDA.l SkyD8_ArriveTmr
  CMP.b #$0F : BCC + : LDA.b #$0F : +
  STA.b $13
  LDA.l SkyD8_ArriveTmr : INC : STA.l SkyD8_ArriveTmr
  CMP.b #32 : BCC .cmd0
    JSR .next_phase
  .cmd0
  LDA.b #$00 : RTL

  .hold
  LDA.b #$0F : STA.b $13
  LDA.l SkyD8_ArriveTmr : INC : STA.l SkyD8_ArriveTmr
  CMP.b #!D7Cove_HoldFrames : BCC .cmd0
  BNE .lift
    LDA.b #!D7Msg_Cove&$FF : LDY.b #!D7Msg_Cove>>8
    JSR D7Cove_Say                      ; FCOVE, then she lifts off
    BRA .cmd0
  .lift
    LDA.b #$2B : STA.w $012F            ; chime as Farore lifts off
    JSR .next_phase
    BRA .cmd0

  .rise
  LDA.l SkyD8_FaroreSway : CLC : ADC.b #$02 : STA.l SkyD8_FaroreSway
  LDA.l SkyD8_FaroreOffY : CLC : ADC.b #$02 : STA.l SkyD8_FaroreOffY
  CMP.b #156 : BCC .cmd0
    JSR .next_phase
    BRA .cmd0

  .cove_end
  LDA.l D7Cove_Flags : ORA.b #!D7Cove_FaroreAtShip : STA.l D7Cove_Flags
  BRA .release

  ; --- Ship ($AD/$B5) ---------------------------------------
  .call
  LDA.l SkyD8_ArriveTmr : INC : STA.l SkyD8_ArriveTmr
  CMP.b #$01 : BNE +
    LDA.b #!D7Msg_ShipDeck&$FF : LDY.b #!D7Msg_ShipDeck>>8
    JSR D7Cove_Say                      ; FSH1
    BRA .cmd0
  + CMP.b #$02 : BNE +
    LDA.b #!D7Msg_ShipCourage&$FF : LDY.b #!D7Msg_ShipCourage>>8
    JSR D7Cove_Say                      ; FSH2
    BRA .cmd0
  + CMP.b #$03 : BNE +
    LDA.b #$2B : STA.w $012F            ; Farore's call
    LDA.b #!D7Msg_ShipCall&$FF : LDY.b #!D7Msg_ShipCall>>8
    JSR D7Cove_Say                      ; FSH3
    BRA .cmd0
  +
  CMP.b #!D7Ship_CallFrames : BCC .cmd0
    REP #$20
    LDA.w #!D7Ship_BoatStartX : STA.l SkyD8_BoatOffX
    SEP #$20
    JSR .next_phase
    BRA .cmd0

  .sail
  LDA.l KORL_HasAnchor : BNE .sail_move
    LDA.b #$01 : RTL                    ; pre-arm the hull (KORL_FrameTick)
  .sail_move
  ; Ease toward the ship like the D8 sail-in: -3 px/f far out, then -2.
  REP #$20
  LDA.l SkyD8_BoatOffX
  CMP.w #$0035 : BCC .slow
    DEC
  .slow
  DEC : DEC
  BMI .moor
  CMP.w #!D7Ship_BoatStopX+1 : BCS .moving
  .moor
    LDA.w #!D7Ship_BoatStopX : STA.l SkyD8_BoatOffX
    SEP #$20
    LDA.b #$2B : STA.w $012F            ; chime as the boat moors
    JSR .next_phase
    LDA.b #$02 : RTL
  .moving
  STA.l SkyD8_BoatOffX
  SEP #$20
  LDA.b #$02 : RTL

  .moored
  LDA.l SkyD8_ArriveTmr : INC : STA.l SkyD8_ArriveTmr
  CMP.b #!D7Ship_HoldFrames : BCC .ship_cmd0
  BNE +
    LDA.b #!D7Msg_ShipAfter&$FF : LDY.b #!D7Msg_ShipAfter>>8
    JSR D7Cove_Say                      ; FSH4
    BRA .ship_cmd0
  + CMP.b #!D7Ship_HoldFrames+1 : BNE +
    LDA.b #!D7Msg_ShipKing&$FF : LDY.b #!D7Msg_ShipKing>>8
    JSR D7Cove_Say                      ; FSH4B
    BRA .ship_cmd0
  +
    JSR .next_phase
  .ship_cmd0
  LDA.b #$00 : RTL

  .ship_end
  LDA.l KORL_Unlocked : ORA.b #$01 : STA.l KORL_Unlocked
  LDA.l D7Cove_Flags : ORA.b #!D7Cove_MetKoRL : STA.l D7Cove_Flags
  ; fall through

  .release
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

; Show one of Farore's lines. A = message low, Y = high. M=8, X=8, DBR=$00.
; The box opens next frame (Module $0E); D7Cove_Tick resumes after it closes.
D7Cove_Say:
{
  PHX
  JSL Sprite_ShowMessageUnconditional
  SEP #$30
  PLX
  RTS
}

; ---------------------------------------------------------
; Farore's draw driver for the D7 escape (cove and ship), plus the ship-side
; sheet load and the starboard-notch trigger. Called every frame from
; Horse_FrameEndScan right after KORL_FrameEndDockedOam (OAM buffer final).
; Entry: any widths, DBR=$00. Preserves registers, widths, DBR and DP $00-$0F.
; ---------------------------------------------------------
D7Farore_FrameEnd:
{
  PHP : SEP #$20 : PHA
  ; Fast exit: nothing to do unless Farore waits at the ship or the cove runs.
  LDA.l D7Cove_Flags : AND.b #!D7Cove_FaroreAtShip : BNE .full
  LDA.l SkyD8_ArriveStage : BEQ .quick_out
  LDA.l SkyD8_ArriveArea : CMP.b #!D7Cove_Area : BEQ .full
  .quick_out
  PLA : PLP
  RTL

  .full
  PLA : PLP
  PHP : PHB
  REP #$30 : PHA : PHX : PHY
  LDA.b $00 : PHA : LDA.b $02 : PHA : LDA.b $04 : PHA : LDA.b $06 : PHA
  LDA.b $08 : PHA : LDA.b $0A : PHA : LDA.b $0C : PHA : LDA.b $0E : PHA
  SEP #$30
  LDA.b #$00 : PHA : PLB

  LDA.b $10 : CMP.b #$09 : BNE .exit
  LDA.b $11 : ORA.b $1B : BNE .exit

  ; Cove: Farore beside Link, then rising (SkyD8_DrawLyraArrive, stage 2).
  LDA.l SkyD8_ArriveStage : BEQ .ship
  LDA.l SkyD8_ArriveArea : CMP.b #!D7Cove_Area : BNE .ship
  CMP.b $8A : BNE .exit
    REP #$30
    LDA.b $22 : SEC : SBC.b $E2 : STA.b $00
    LDA.b $20 : SEC : SBC.b $E8 : STA.b $02
    SEP #$20
    JSL SkyD8_DrawLyraArrive
    BRA .exit

  .ship
  LDA.l D7Cove_Flags : AND.b #!D7Cove_FaroreAtShip : BEQ .exit
  LDA.b $8A : CMP.b #!D7Ship_Parent : BEQ .on_ship
  CMP.b #!D7Ship_Lower : BNE .exit
  .on_ship
  JSR D7Ship_Update

  .exit
  REP #$30
  PLA : STA.b $0E : PLA : STA.b $0C : PLA : STA.b $0A : PLA : STA.b $08
  PLA : STA.b $06 : PLA : STA.b $04 : PLA : STA.b $02 : PLA : STA.b $00
  PLY : PLX : PLA
  PLB : PLP
  RTL
}

; Ship side. Entry/Exit: M=8, X=8, DBR=$00 (DP $00-$0F free).
D7Ship_Update:
{
  ; Sheet $55 into sprite slot 3 once per visit ($AD/$B5 place no sprites).
  LDA.l LASTSPRSET3 : CMP.b #!SkyD8_FaroreSheet : BEQ .sheet_set
    LDA.w $0412 : CMP.b #$0C : BCC + : CMP.b #$10 : BCC .done : +
    JSL SkyD8_LoadFaroreSheet55_Long
    .done
    RTS
  .sheet_set
  ; Finish the incremental upload ($0412 = $0C..$0F) unless an arrival
  ; scene runs (SkyD8_LyraArriveTick pumps it then).
  LDA.w $0412 : CMP.b #$0C : BCC .ready
  CMP.b #$10 : BCS .ready
    LDA.l SkyD8_ArriveStage : BNE .done
    LDA.b $16 : ORA.b $14 : BNE .done
    JSL $00DEFF                         ; Graphics_IncrementalVRAMUpload
    RTS
  .ready

  JSR D7Ship_DrawFarore

  ; Starboard-notch trigger: Farore calls the King of Red Lions.
  LDA.l D7Cove_Flags : AND.b #!D7Cove_MetKoRL : BNE .done
  LDA.l SkyD8_ArriveStage : BNE .done
  ; Wading or swimming: the notch water is swimmable on the native map.
  REP #$20
  LDA.b $22 : CMP.w #!D7Ship_NotchX0 : BCC .out16
  CMP.w #!D7Ship_NotchX1 : BCS .out16
  LDA.b $20 : CMP.w #!D7Ship_NotchY0 : BCC .out16
  CMP.w #!D7Ship_NotchY1 : BCS .out16
  LDA.w #$0000 : STA.l SkyD8_BoatOffX
  SEP #$20
  LDA.b $8A : STA.l SkyD8_ArriveArea
  LDA.b #!D7P_Call : STA.l D7Cove_Phase
  LDA.b #$00 : STA.l SkyD8_ArriveTmr : STA.l SkyD8_FaroreSway
  LDA.b #156 : STA.l SkyD8_FaroreOffY   ; keeps the D8 hull-path Farore hidden
  LDA.b #$FF : STA.l SkyD8_LoomiDropTmr
  LDA.b #$01 : STA.w $02E4 : STA.l InCutScene
  LDA.b #$04 : STA.b $2F                ; face Farore (west)
  STZ.b $67
  LDA.w $0412 : CMP.b #$10 : BCS +
    LDA.b #$10 : STA.w $0412            ; hull pre-arm waits for $0412 >= $10
  +
  LDA.b #$02 : STA.l SkyD8_ArriveStage  ; .call shows FSH1-FSH3 (chime with FSH3)
  RTS
  .out16
  SEP #$20
  RTS
}

; Farore standing on deck (16x16 upper $E8 + lower $EA, SP-5, page 1), with
; a sparkle above her while she calls. Entry M=8, X=8, DBR=$00.
D7Ship_DrawFarore:
{
  REP #$30
  LDA.w #!D7Ship_FaroreX : SEC : SBC.b $E2 : STA.b $04
  CLC : ADC.w #$0010 : CMP.w #$0110 : BCS .off
  LDA.w #!D7Ship_FaroreY : SEC : SBC.b $E8 : STA.b $06
  CLC : ADC.w #$0020 : CMP.w #$0100 : BCS .off
  LDY.w #$01FC
  SEP #$20
  LDA.b #$EA : STA.b $08 : LDA.b #$3B : STA.b $09 : LDA.b #$02 : STA.b $0C
  JSR D7Farore_EmitOam                  ; lower half
  REP #$20 : LDA.b $06 : SEC : SBC.w #12 : STA.b $06 : SEP #$20
  LDA.b #$E8 : STA.b $08
  JSR D7Farore_EmitOam                  ; upper half
  ; Sparkle while she calls and the boat comes in.
  LDA.l SkyD8_ArriveStage : BEQ .off
  LDA.l D7Cove_Phase : CMP.b #!D7P_Call : BCC .off
  CMP.b #!D7P_Moored : BCS .off
  LDA.b $1A : AND.b #$08 : BEQ +
    LDA.b #$B7 : BRA ++
  + LDA.b #$8D
  ++ STA.b $08
  LDA.b #$3A : STA.b $09 : STZ.b $0C
  REP #$20
  LDA.b $04 : CLC : ADC.w #$0004 : STA.b $04
  LDA.b $06 : SEC : SBC.w #$000A : STA.b $06
  SEP #$20
  JSR D7Farore_EmitOam
  .off
  SEP #$30
  RTS
}

; One OAM entry at screen ($04,$06) 16-bit, chr $08, attr $09, size $0C
; (0 = 8x8, 2 = 16x16) into the first hidden slot at or below Y ($01FC..$0100).
; Entry/Exit: M=8, X=16.
D7Farore_EmitOam:
{
  .find
  CPY.w #$0100 : BCC .skip
  LDA.w $0801, Y : CMP.b #$F0 : BEQ .slot
    DEY #4
    BRA .find
  .slot
  REP #$20
  LDA.b $06 : CLC : ADC.w #$000F : CMP.w #$00FF : BCS .skip16
  LDA.b $04 : CMP.w #$0100 : BCC .x_pos
  CMP.w #$FFF1 : BCC .skip16
    SEP #$20 : LDA.b $0C : ORA.b #$01 : BRA .write
  .x_pos
    SEP #$20 : LDA.b $0C
  .write
  PHA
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
  .skip16
  SEP #$20
  .skip
  RTS
}

D7CoveShip_End:
print "Bank66 D7 cove/ship End:         ", pc, " (used ", dec(D7CoveShip_End-D7CoveShip_Start), " B / 1024 B)"
assert pc() <= $66D000, "Bank $66 D7 cove/ship exceeded $66CC00-$66CFFF"
pullpc

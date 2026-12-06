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
; Ship ($AD/$B5, tall parent $AD): Farore waits on the wooden deck inside the
;   starboard rail gap (her own draw driver below; sheet $55 loads on entry).
;   The scene does NOT fire while Link is swimming/wading in water; it waits
;   until Link climbs onto the dry wooden ship deck ($5D/$0345/$0351 == 0 and
;   inside deck bounds). Then she calls, the King of Red Lions sails in from
;   the open sea and moors in the starboard shallow-water notch beside the gap
;   (first meeting: KORL_Unlocked via KORL_GrantUnlock and D7Cove_MetKoRL).
;   Board with A/R from the rail gap or shallow water.
; Text (Act II story batch v2, scawful 2026-12-06, decisions.org): cove FCOVE
;   before she rises; ship FSH1, FSH2, FSH3 after the call chime; FSH4 and
;   FSH4B once the boat moors. The scene waits while each box is open
;   (KORL_FrameTick runs only in Module $09).
;
; Runtime state reuses the Sky D8 arrival block (SkyD8_ArriveStage = 2 while
; a D7 scene runs, SkyD8_ArriveArea = its area), so KORL_FrameTick drives the
; scene and moves the approaching hull exactly as in the D8 ending.
;
; Bank $66 slice $66CB80-$66CFFF (Config/allocation_ownership.json
; "d7_cove_ship_bank66"). Every routine runs with DBR=$00, so .w addresses
; reach low WRAM.
; =========================================================

!D7Cove_FaroreAtShip = $02        ; D7Cove_Flags bit 1: Farore waits at the Lyra Ship
!D7Ship_Parent       = $AD        ; Lyra Ship tall area ($AD top, $B5 bottom)
!D7Ship_Lower        = $B5

; Farore on deck, on the wooden planks NW of the starboard rail gap.
; Positioned clear of the boarding threshold ($0B40) so Link walks 1-2 tiles
; onto the deck before triggering, with Farore, Link, and KoRL all framed
; cleanly above the forced-bottom text box (screen Y 143..208).
!D7Ship_FaroreX      = $0B14      ; world X of her 16 px body
!D7Ship_FaroreY      = $0BE0      ; world Y of her lower half (upper half 12 px above)
; Dry wooden deck trigger bounds (1-2 tiles inside the starboard rail gap $0B40).
!D7Ship_DeckX0       = $0AC0
!D7Ship_DeckX1       = $0B2E
!D7Ship_DeckY0       = $0BC0
!D7Ship_DeckY1       = $0C20
; Fixed mooring spot in pure deep water ($02C3, $09) just north of the
; starboard shallow-water notch (y=28 $0BC0..$0BCF, x=23..24 $0B70..$0B8F).
; Keeps KoRL in deep water so A/R re-board stays mounted ($5D=$04, no shallow
; auto-dismount) AND cleanly framed above the bottom text box during FSH4/4B.
!D7Ship_MoorX        = $0B78
!D7Ship_MoorY        = $0BC0
!D7Ship_BoatStartX   = $0090      ; +144 px east of MoorX: hull starts off-screen east (open sea)
!D7Ship_BoatStopX    = $0000      ; moors at exact MoorX ($0B60), facing the ship (west)
!D7Ship_CallFrames   = 48
!D7Ship_HoldFrames   = 40

; Farore's lines (Act II story batch v2), contiguous $027B-$0280:
; $7B FCOVE cove, $7C FSH1 deck, $7D FSH2 Courage, $7E FSH3 King call,
; $7F FSH4 after the King, $80 FSH4B the King line.
!D7Msg_Hi            = $02
!D7Msg_Cove          = $7B
!D7Msg_ShipFirst     = $7C       ; .call ticks 1-3 -> $7C-$7E
!D7Msg_ShipAfter     = $7F       ; .moored HoldFrames, +1 -> $7F, $80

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
org $66CB80 ; @manifest-org-bank=$66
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
  LDA.b #$01 : STA.l InCutScene       ; re-arm after a Farore line (D7Cove_Say clears it)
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
    LDA.b #!D7Msg_Cove : JMP D7Cove_Say ; FCOVE, then she lifts off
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

  ; --- Ship ($AD/$B5) ---------------------------------------
  .call
  LDA.l SkyD8_ArriveTmr : INC : STA.l SkyD8_ArriveTmr
  CMP.b #$04 : BCS +
    ADC.b #!D7Msg_ShipFirst-1 : JMP D7Cove_Say ; FSH1, FSH2, FSH3
  +
  CMP.b #!D7Ship_CallFrames : BCC .ship_cmd0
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
  CMP.b #!D7Ship_HoldFrames+2 : BCS +
    ADC.b #!D7Msg_ShipAfter-!D7Ship_HoldFrames : JMP D7Cove_Say ; FSH4, FSH4B
  +
    JSR .next_phase
  .ship_cmd0
  LDA.b #$00 : RTL

  .cove_end
  LDA.l D7Cove_Flags : ORA.b #!D7Cove_FaroreAtShip : STA.l D7Cove_Flags
  BRA .release

  .ship_end
  JSL KORL_GrantUnlock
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

; Show Farore's line $02xx (A = low byte; JMP from D7Cove_Tick, M=8, X=8,
; DBR=$00). The box opens next frame (Module $0E) and D7Cove_Tick resumes
; after it closes and re-arms InCutScene. Exit RTL with A = 0 (no KORL command).
D7Cove_Say:
  PHA
  LDA.b #$00 : STA.l InCutScene       ; the box needs A: InCutScene clamps the joypad ($0083F8)
  PLA
  LDY.b #!D7Msg_Hi
  JSL Sprite_ShowMessageUnconditional
  LDA.b #$00
  RTL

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

  ; Outdoor play ($09/$00) or a text box ($0E/$02: Sprite_Main and Link still
  ; draw, so she must too while she talks).
  LDA.b $10 : CMP.b #$0E : BNE .play
    LDA.b $11 : EOR.b #$02 : BRA .text
  .play
  CMP.b #$09 : BNE .exit
  LDA.b $11
  .text
  ORA.b $1B : BNE .exit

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

  ; On-deck trigger: wait until Link has climbed out of the water and walked
  ; 1-2 tiles onto the dry wooden Lyra Ship deck before Farore speaks.
  LDA.l D7Cove_Flags : AND.b #!D7Cove_MetKoRL : BNE .done
  LDA.l SkyD8_ArriveStage : BNE .done
  ; Crossing west from $B6 (1x1) at $0CAA leaves $0618 ~$9C below $E8, which
  ; pins Link at screen Y ~144 (behind the bottom text box border). Cap $0618
  ; to $E8+$86 while approaching the ship so vanilla Overworld_Camera frames
  ; Link (~114..132), Farore (~74..102), and KoRL (~46..70) above y=143.
  REP #$20
  LDA.b $E8 : CLC : ADC.w #$0086
  CMP.w $0618 : BCS .cam_ok
    STA.w $0618
    DEC #2 : STA.w $061A
  .cam_ok
  SEP #$20
  ; Never trigger while swimming ($5D=$04), in water ($0345!=0), or wading ($0351!=0).
  LDA.b $5D : ORA.w $0345 : ORA.w $0351 : BNE .done
  REP #$20
  LDA.b $22 : CMP.w #!D7Ship_DeckX0 : BCC .out16
  CMP.w #!D7Ship_DeckX1 : BCS .out16
  LDA.b $20 : CMP.w #!D7Ship_DeckY0 : BCC .out16
  CMP.w #!D7Ship_DeckY1 : BCS .out16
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
  LDA.b #$2B : STA.w $012F              ; Farore's call
  LDA.b #$02 : STA.l SkyD8_ArriveStage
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

; Hook at $0ED293 (RenderText_SetDefaultWindowPosition), M=16, X=16, DBR=$0E.
; Forces the bottom text box ($6244, screen Y 144..208) during the Lyra Ship
; deck cutscene so Farore and Link stay cleanly framed above the box border.
D7Ship_TextWindowPos:
{
  SEP #$20
  LDA.l SkyD8_ArriveStage : CMP.b #$02 : BNE .vanilla
  LDA.l SkyD8_ArriveArea
  CMP.b #!D7Ship_Parent : BEQ .bottom
  CMP.b #!D7Ship_Lower : BNE .vanilla
  .bottom
  LDX.w #$0002                          ; RenderText_TextPosition[1] = $6244 (bottom)
  .vanilla
  REP #$20
  LDA.w $D391, X                        ; DBR=$0E -> RenderText_TextPosition, X
  STA.w $1CD2
  JML $0ED299
}

D7CoveShip_End:
print "Bank66 D7 cove/ship End:         ", pc, " (used ", dec(D7CoveShip_End-D7CoveShip_Start), " B / 1152 B)"
assert pc() <= $66D000, "Bank $66 D7 cove/ship exceeded $66CB80-$66CFFF"

; RenderText_SetDefaultWindowPosition ($0ED293): LDA.w $D391, X : STA.w $1CD2 (6 bytes)
assert read3($0ED293) == $D391BD, "RenderText_SetDefaultWindowPosition moved"
org $0ED293
  JML D7Ship_TextWindowPos ; @hook module=Dungeons name=D7Ship_TextWindowPos kind=jml target=D7Ship_TextWindowPos expected_m=16 expected_x=16 expected_exit_m=16 expected_exit_x=16 protected_size=6
  NOP : NOP
pullpc

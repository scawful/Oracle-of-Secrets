; Shrine of Power ($074). The 22 explicit $00 collision overrides in the room
; work with the Lens off. Only VRAM changes here. The undisturbed BG2 buffer
; retains exactly the cover drawn by the current room, including its lava mask.

; M8/X8, C set only for the full indoor room ID. Preserves X/Y and DP.
Lens_InGloveRoom:
{
  LDA.b $1B : BEQ .other
  REP #$20 : LDA.b $A0 : CMP.w #$0074 : SEP #$20
  BNE .other
  SEC : RTS
.other
  CLC : RTS
}

; Expose the entire foothold when the 44px Lens first touches it. Testing the
; closest pixel lets a player see the intended landing from the takeoff bank.
; The last row is inset one Tile8 at both ends.
macro PowerFloorNearest(axis, dest, lo, hi)
  LDA.b <axis> : CLC : ADC.w #8
  CMP.w #<lo> : BCS + : LDA.w #<lo> : +
  CMP.w #<hi> : BCC + : LDA.w #<hi> : +
  STA.b <dest>
endmacro

Lens_SyncPowerFloor:
{
  JSR Lens_InGloveRoom : BCS .in_room
  ; The next room owns the tilemap. Its incoming draw removes the old stripe.
  LDA.b #$00 : STA.l Lens_PowerFloorShown : RTS
.in_room
  LDA.l Lens_Active : BNE + : BRL .want : +
  ; TickLens turns the item off on a transition. Restore immediately while
  ; the outgoing room still owns BG2. Never start a reveal during its scroll.
  LDA.b $11 : BEQ + : RTS : +
  LDA.b $10 : CMP.b #$07 : BEQ + : RTS : +
  REP #$20
  %PowerFloorNearest($22, $00, $0800+(29*8), $0800+(35*8)-1)
  %PowerFloorNearest($20, $02, $0E00+(19*8), $0E00+(22*8)-1)
  SEP #$20
  JSR Lens_PowerPointInCircle : BCS .visible
  REP #$20
  %PowerFloorNearest($22, $00, $0800+(30*8), $0800+(34*8)-1)
  %PowerFloorNearest($20, $02, $0E00+(22*8), $0E00+(23*8)-1)
  SEP #$20
  JSR Lens_PowerPointInCircle : BCC .hidden
.visible
  LDA.b #$01 : BRA .want
.hidden
  LDA.b #$00
.want
  CMP.l Lens_PowerFloorShown : BEQ .done
  STA.b $04
  LDA.b $14 : CMP.b #$02 : BCS .done  ; another NMI uploader owns this frame
  ; RoomTag_TorchPuzzleChest ($01:C8AE) counts bit 15 in 16 object words.
  ; On torch four it resets $1000 after the Link tick. Give it the queue,
  ; leaving Shown and the discovery cue untouched so the next tick retries.
  LDA.b $AE : CMP.b #$3E : BEQ .check_torches
  LDA.b $AF : CMP.b #$3E : BNE .queue
.check_torches
  ; Outside normal play, during room scrolls, or with tags skipped ($04C7),
  ; the chest cannot replace this transfer. Keep the ordinary Lens cleanup.
  LDA.b $10 : CMP.b #$07 : BNE .queue
  LDA.b $11 : ORA.w $04C7 : BNE .queue
  LDX.b #$1E : LDY.b #4
.torch
  LDA.w $0541,X : BPL .next_torch
  DEY : BEQ .done
.next_torch
  DEX #2 : BPL .torch
.queue
  JSR Lens_QueuePowerFloor
.done
  RTS
}

; The shared predicate also requests a discovery chime. For a stationary
; platform, request that chime once, when its reveal stripe is accepted.
Lens_PowerPointInCircle:
{
  LDA.l Lens_RevealHit : PHA
  JSR Lens_IsPointRevealed_Local
  PLA : STA.l Lens_RevealHit
  RTS                          ; carry still holds the range test
}

; Eight native horizontal stripes. A 64-wide room changes VRAM page at x=32.
; Each descriptor holds a big-endian VRAM address, stripe length field, room
; buffer byte offset and starting index into the 2x2 Shrine floor pattern.
macro PowerFloorRun(x, y, count)
  !pfaddr #= (<x>/32)*$0400+(<y>*32)+(<x>%32)
  dw ((!pfaddr&$FF)<<8)|(!pfaddr>>8), (<count>*2-1)<<8
  dw (<y>*64+<x>)*2, ((1-(<y>&1))*4)+((<x>&1)*2)
endmacro
Lens_PowerFloorRuns:
  %PowerFloorRun(29, 19, 3)
  %PowerFloorRun(32, 19, 3)
  %PowerFloorRun(29, 20, 3)
  %PowerFloorRun(32, 20, 3)
  %PowerFloorRun(29, 21, 3)
  %PowerFloorRun(32, 21, 3)
  %PowerFloorRun(30, 22, 2)
  %PowerFloorRun(32, 22, 2)
Lens_PowerFloorRunsEnd:
Lens_PowerFloorWords:
  dw $0CEE, $0CEF, $0CFE, $0CFF ; same rough floor as the room's takeoff bank

Lens_QueuePowerFloor:
{
  REP #$30
  LDY.w $1000 : CPY.w #$00B0 : BCS .busy ; leave space for 76 bytes + terminator
  LDX.w #0
.run
  LDA.l Lens_PowerFloorRuns,X : STA.w $1002,Y
  LDA.l Lens_PowerFloorRuns+2,X : STA.w $1004,Y
  XBA : INC A : STA.b $06   ; data bytes
  LDA.l Lens_PowerFloorRuns+4,X : STA.b $08
  LDA.l Lens_PowerFloorRuns+6,X : STA.b $0A
  INY #4 : PHX
.word
  LDA.b $04 : AND.w #$00FF : BEQ .restore
  LDX.b $0A : LDA.l Lens_PowerFloorWords,X : BRA .emit
.restore
  LDX.b $08 : LDA.l $7E2000,X
.emit
  STA.w $1002,Y : INY #2
  INC.b $08 : INC.b $08
  LDA.b $0A : EOR.w #2 : STA.b $0A
  DEC.b $06 : DEC.b $06 : BNE .word
  PLX : TXA : CLC : ADC.w #8 : TAX
  CPX.w #(Lens_PowerFloorRunsEnd-Lens_PowerFloorRuns) : BCC .run
  STY.w $1000
  SEP #$20 : LDA.b #$FF : STA.w $1002,Y
  SEP #$10 : LDA.b #1 : STA.b $14
  LDA.b $04 : STA.l Lens_PowerFloorShown
  BEQ + : STA.l Lens_RevealHit : +
  RTS
.busy
  SEP #$30 : RTS
}

; Menu state 0 uses $1000 for its raw tilemap. Give the Shrine cover one NMI
; before that draw, and retry state 0 if another uploader delayed the cover.
; Menu caller uses M8. Returns carry set to wait, preserves X/Y and DBR.
Lens_PrepareMenuOpen:
{
  JSL Col21Items_OnMenuOpen|$800000
  JSR Lens_InGloveRoom : BCC .done
  LDA.l Lens_PowerFloorShown : BNE .wait
  LDA.b $14 : CMP.b #$01 : BEQ .wait
  CLC
.done
  RTL
.wait
  SEC : RTL
}

; Same 16 native interactive slots as pots and hammer pegs. The distinct
; state tag keeps their hammer, lift and item-drop paths separate.
LooseRubble_Register:
{
  PHB : LDA.w #$0000 : PHA : PLB : PLB
  LDX.w $042C : CPX.w #$0020 : BCS .skip
  LDA.b $A0 : CMP.w #LooseRubble_VisitBytes/2 : BCS .skip
  LDA.b $BA : STA.w $0520,X
  TYA : STA.w $0540,X
  LDA.b $BF : CMP.w #$4000 : BNE +
  TYA : ORA.w #$2000 : STA.w $0540,X
+
  INC.w $042C : INC.w $042C
  PHX
  LDA.l LooseRubble_Bits,X : PHA
  LDA.b $A0 : ASL : TAX
  PLA : PHA : AND.l LooseRubble_VisitMask,X : BNE .cleared
  PLA : AND.l LooseRubble_CrackedMask,X : PLX
  CMP.w #$0000 : BEQ .intact
  LDA.w #$5050 : BRA .underlay
.intact
  LDA.w #$5051
.underlay
  STA.w $0500,X
  LDA.b [$BF],Y : STA.w $0560,X
  LDA.b [$CB],Y : STA.w $0580,X
  LDA.b [$C2],Y : STA.w $05A0,X
  LDA.b [$CE],Y : STA.w $05C0,X
  LDA.w $0500,X : AND.w #$0001 : EOR.w #$0003 ; intact -> 2, cracked -> 3
  PLB : SEC : RTL
.cleared
  PLA : PLX
  ; Retain its index so other barriers keep their visit bits. $30 bypasses
  ; the native interactive collision stamp during room load.
  LDA.w #$3030 : STA.w $0500,X
.skip
  PLB : CLC : RTL
}

; The native movement hitbox is x+0..15, y+8..23. Aim into the center
; of the contacted face. Sprite combat keeps its own visual fist offsets.
LooseRubble_ContactX: dw $0008,$0008,$FFFC,$0013
LooseRubble_ContactY: dw $0003,$001C,$0010,$0010

LooseRubble_Bits:
  dw $0001,$0002,$0004,$0008,$0010,$0020,$0040,$0080
  dw $0100,$0200,$0400,$0800,$1000,$2000,$4000,$8000

; Entry M/X=8. The active fist's world point is in $00/$02. Preserve it for
; the sprite damage scan, including when a transient debris slot is available.
LooseRubble_Punch:
{
  LDA.b $1B : BNE + : RTL : +
  LDA.l Goron_PunchTimer : CMP.b #$07 : BEQ + : RTL : +
  PHP : PHB : PHX : PHY
  LDA.b #$00 : PHA : PLB
  REP #$30
  LDA.b $00 : PHA : LDA.b $02 : PHA
  LDA.b $0E : PHA
  LDA.l Goron_PunchDir : AND.w #$0006 : TAX
  LDA.b $22 : CLC : ADC.l LooseRubble_ContactX,X : AND.w #$01F8 : LSR #3 : STA.b $00
  LDA.b $20 : CLC : ADC.l LooseRubble_ContactY,X : AND.w #$01F8 : ASL #3 : ORA.b $00 : TAX
  LDA.b $EE : AND.w #$00FF : BEQ +
  TXA : ORA.w #$1000 : TAX
+
  LDA.l $7F2000,X : AND.w #$00FF
  CMP.w #$0070 : BCC .miss
  CMP.w #$0080 : BCC .contact
.miss
  BRL .done
.contact
  AND.w #$000F : ASL : TAY
  LDA.b $A0 : CMP.w #LooseRubble_VisitBytes/2 : BCS .miss
  LDA.w $0500,Y : CMP.w #$5051 : BNE .check_loose
  DEC : STA.w $0500,Y
  LDA.b $A0 : ASL : TAX
  PHX : TYX : LDA.l LooseRubble_Bits,X : PLX
  ORA.l LooseRubble_CrackedMask,X : STA.l LooseRubble_CrackedMask,X
  PHY : JSR LooseRubble_DrawCrack : PLY
  BRA .debris
.check_loose
  CMP.w #$5050 : BNE .done
  LDA.b $A0 : ASL : TAX
  PHY : PHX : TYX : LDA.l LooseRubble_Bits,X : PLX
  ORA.l LooseRubble_VisitMask,X : STA.l LooseRubble_VisitMask,X
  LDA.w #$3030 : STA.w $0500,Y
  ; Bank $01 RTS -> RTL trampoline used by the ship chest reveal, too.
  PHK : PEA.w .erased-1 : PEA.w $88E3-1 : JML $01D828
.erased
  PLY
  JSR LooseRubble_RestoreAttrs
.debris
  LDA.w $0540,Y : AND.w #$007E : ASL #2 : STA.b $00
  LDA.b $22 : AND.w #$FE00 : TSB.b $00
  LDA.w $0540,Y : AND.w #$1F80 : LSR #4 : STA.b $02
  LDA.b $20 : AND.w #$FE00 : TSB.b $02
  SEP #$30
  LDA.b #$1F : STA.w $012E
  LDA.w $0B9C : PHA : LDA.b #$FF : STA.w $0B9C ; debris has no lift secret
  LDA.b #$01 : JSL $06812D
  PLA : STA.w $0B9C
  REP #$30
.done
  PLA : STA.b $0E : PLA : STA.b $02 : PLA : STA.b $00
  SEP #$30 : PLY : PLX : PLB : PLP : RTL
}

; Draw the four words of the cracked object into both the room buffer and
; the vanilla interactive-object DMA queue. Keep its $70..$7F collision tag
; and original floor words intact until the following swing.
LooseRubble_DrawCrack:
{
  LDX.w $1000
  LDA.l CustomObjectHandler3_CrackedRubble+2  : STA.w $1006,X
  LDA.l CustomObjectHandler3_CrackedRubble+8  : STA.w $100C,X
  LDA.l CustomObjectHandler3_CrackedRubble+4  : STA.w $1012,X
  LDA.l CustomObjectHandler3_CrackedRubble+10 : STA.w $1018,X
  LDA.w $0540,Y : AND.w #$3FFF : TAX
  LDA.l CustomObjectHandler3_CrackedRubble+2  : STA.l $7E2000,X
  LDA.l CustomObjectHandler3_CrackedRubble+8  : STA.l $7E2080,X
  LDA.l CustomObjectHandler3_CrackedRubble+4  : STA.l $7E2002,X
  LDA.l CustomObjectHandler3_CrackedRubble+10 : STA.l $7E2082,X
  TXA : LSR : TAX : LDA.l $7F2000,X
  PHK : PEA.w .uploaded-1 : PEA.w $88E3-1 : JML $01D87F
.uploaded
  RTS
}

; Called before the moving cart takes its next step. Probe the leading
; edge on the cart's own plane. Only our two interactive tags stop it.
LooseRubble_CartAhead:
{
  LDA.b $1B : BEQ .inactive
  LDA.w SprAction,X : SEC : SBC.b #$02 : CMP.b #$04 : BCC .moving
.inactive
  CLC : RTL
.moving
  PHX : ASL : TAX
  REP #$20
  LDA.w SprCachedX : AND.w #$01FF : CLC : ADC.l .dx,X : CMP.w #$0200 : BCS .outside
  AND.w #$01F8 : LSR #3 : STA.b $00
  LDA.w SprCachedY : AND.w #$01FF : CLC : ADC.l .dy,X : CMP.w #$0200 : BCS .outside
  AND.w #$01F8 : ASL #3 : ORA.b $00 : STA.b $00
  PLX : PHX
  LDA.w SprAction,X : AND.w #$0001 : STA.b $02
  LDA.w SprFloor,X : AND.w #$00FF : BEQ +
    LDA.b $00 : ORA.w #$1000 : STA.b $00
  +
  REP #$10 : LDX.b $00
  JSR .blocked : BCS .stop
  ; Check both wheels across the 16px lane, including half-covered rails.
  LDA.b $02 : BNE .horizontal
  LDA.b $00 : AND.w #$003F : CMP.w #$003F : BEQ .outside
  LDA.b $00 : INC : BRA .other_wheel
.horizontal
  LDA.b $00 : AND.w #$0FC0 : CMP.w #$0FC0 : BEQ .outside
  LDA.b $00 : CLC : ADC.w #$0040
.other_wheel
  TAX : JSR .blocked : BCC .outside
.stop
  SEP #$30 : PLX : SEC : RTL
.outside
  SEP #$30 : PLX
.clear
  CLC : RTL
.blocked
  LDA.l $7F2000,X : AND.w #$00FF
  CMP.w #$0070 : BCC .free : CMP.w #$0080 : BCS .free
  AND.w #$000F : ASL : TAX
  LDA.w $0500,X : AND.w #$FFFE : CMP.w #$5050 : BEQ +
.free
  CLC : RTS
+
  SEC : RTS
.dx
  dw $0004,$0010,$0004,$FFFC
.dy
  dw $FFFC,$0004,$0010,$0004
}

; Clear burned webs and both rubble damage masks upon entering the overworld
; or initializing Link. In bank $73 to preserve sprite bank headroom.
; Entry: any M/X/DBR; preserves A, X, Y, DBR, P.
DungeonWeb_ClearAll:
{
  PHP
  REP #$30
  PHA : PHX
  LDA.w #$0000
  LDX.w #$027E
.clear_loop
  STA.l DungeonWeb_BurnedMask, X
  DEX : DEX : BPL .clear_loop
  LDX.w #LooseRubble_VisitBytes-2
.rubble
  STA.l LooseRubble_VisitMask,X
  STA.l LooseRubble_CrackedMask,X
  DEX : DEX : BPL .rubble
  PLX : PLA
  PLP
  RTL
}


; The native eraser assumes one attribute for all four tiles. Reconstruct the
; underlay before track and authored collision are applied, then snapshot the
; resulting two rows before vanilla stamps the interactive slot number.
; M/X=16, DBR=$7E or a low mirror. Preserve registers and borrowed DP scratch.
LooseRubble_PrimeCollision:
{
  PHA : PHX : PHY : LDA.b $0E : PHA
  LDY.w $0478 : BEQ .done
.next
  DEY #2
  LDA.w $0500,Y : AND.w #$FFFE : CMP.w #$5050 : BNE .skip
  LDA.w $0540,Y : AND.w #$3FFF : LSR : TAX
  LDA.w $0560,Y : JSR LooseRubble_TileAttr : SEP #$20 : STA.l $7F2000,X : REP #$20
  LDA.w $0580,Y : JSR LooseRubble_TileAttr : SEP #$20 : STA.l $7F2040,X : REP #$20
  LDA.w $05A0,Y : JSR LooseRubble_TileAttr : SEP #$20 : STA.l $7F2001,X : REP #$20
  LDA.w $05C0,Y : JSR LooseRubble_TileAttr : SEP #$20 : STA.l $7F2041,X : REP #$20
.skip
  CPY.w #$0000 : BNE .next
.done
  PLA : STA.b $0E : PLY : PLX : PLA : RTL
}

; As in the native collision pass, slopes $10..$1B inherit H/V flip bits.
LooseRubble_TileAttr:
{
  PHX : PHA : AND.w #$03FF : TAX
  LDA.l $7EFE00,X : AND.w #$00FF : STA.b $0E
  CMP.w #$0010 : BCC .plain : CMP.w #$001C : BCS .plain
  PLA : XBA : LSR #6 : AND.w #$0003 : ORA.b $0E : PLX : RTS
.plain
  PLA : LDA.b $0E : PLX : RTS
}

LooseRubble_CaptureAttrs:
{
  PHA : PHX : PHY
  LDY.w $0478 : BEQ .done
.next
  DEY #2
  LDA.w $0500,Y : AND.w #$FFFE : CMP.w #$5050 : BNE .skip
  LDA.w $0540,Y : AND.w #$3FFF : LSR : TAX
  LDA.l $7F2040,X : PHA : LDA.l $7F2000,X
  TYX : STA.l LooseRubble_RoomAttrs,X
  PLA : STA.l LooseRubble_RoomAttrs+$20,X
.skip
  CPY.w #$0000 : BNE .next
.done
  PLY : PLX : PLA : RTL
}

LooseRubble_RestoreAttrs:
{
  TYX : LDA.l LooseRubble_RoomAttrs+$20,X : PHA
  LDA.l LooseRubble_RoomAttrs,X : PHA
  LDA.w $0540,Y : AND.w #$3FFF : LSR : TAX
  PLA : STA.l $7F2000,X : PLA : STA.l $7F2040,X
  RTS
}

; StopCart already rounded and recorded the cart's world position. Remember
; its heading and floor for an ordinary route interrupted between platforms.
; M/X=8, X=sprite. The roll-launched ore wagon owns its separate berth rule.
Minecart_RememberRubbleStop:
{
  LDA.w SprSubtype,X : CMP.b #$13 : BEQ .done
  PHX : ASL : TAY
  LDA.w SprFloor,X : XBA : LDA.w SprMiscB,X : ORA.b #$80
  REP #$20 : TYX : STA.l Minecart_RubbleParking,X : SEP #$20 : PLX
.done
  RTL
}

; M/X=8, X=sprite. Return the saved heading with bit 7 set, or zero.
Minecart_RubbleHeading:
{
  PHX : LDA.w SprSubtype,X : ASL : TAX
  LDA.l Minecart_RubbleParking,X : PLX : CMP.b #$00
  RTL
}

; M16/X8. A placed same-route sprite in the saved room can stand in for
; the passenger cart stopped anywhere along that room's rail. The normal
; occupancy check suppresses further placements after the first restores it.
Minecart_RestoreRubblePosition:
{
  PHX : TYX : LDA.l Minecart_RubbleParking,X : PLX
  BIT.w #$0080 : BEQ .done
  SEP #$20 : XBA : STA.w SprFloor,X
  LDA.w MinecartTrackX,Y   : STA.w SprCachedX   : STA.w SprX,X
  LDA.w MinecartTrackX+1,Y : STA.w SprCachedX+1 : STA.w SprXH,X
  LDA.w MinecartTrackY,Y   : STA.w SprCachedY   : STA.w SprY,X
  LDA.w MinecartTrackY+1,Y : STA.w SprCachedY+1 : STA.w SprYH,X
  REP #$20
.done
  RTL
}

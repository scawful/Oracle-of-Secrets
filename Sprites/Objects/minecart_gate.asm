; A placed minecart gate shares the $B7 barrier properties. Its two leaves
; retract across the track. No BG writes: the cart always samples the rail.
; $05 = east/west rail, $06 = north/south rail. Door art: spr0f slot 1.
; The 8px bolt and timber from CaveOfFlames1.png at (2,195) and (16,192)
; occupy formerly blank $0D/$0E. $0F/$1D contain their quarter-turns.
; Place at the center of a straight in a one-cell choke, on the cart's floor.
MinecartGate_PrepOrWeb:
{
  ; Same DBR and properties as the original $36 web prep, including the
  ; off-camera keepalive. The rail gate has no per-visit burned-sprite bit.
  PHB : LDA.b #Sprite_DungeonWeb_Prep>>16 : PHA : PLB
  LDA.w SprDefl,X : AND.b #$BF : STA.w SprDefl,X
  LDA.b #$01 : STA.w SprBulletproof,X
  LDA.b $1B : BEQ .legacy
  LDA.w SprSubtype,X : CMP.b #!Sub_MinecartGateEW : BEQ .gate
  CMP.b #!Sub_MinecartGateNS : BNE .legacy
.gate
  STZ.w SprMiscG,X : PLB : RTL
.legacy
  JML Sprite_DungeonWeb_Prep_web_prep
}

MinecartGate_Dispatch:
{
  LDA.b $1B : BEQ .legacy
  LDA.b $A1 : BNE .test
  LDA.b $A0 : CMP.b #$BB : BEQ .legacy  ; Blind Maiden owns this room.
.test
  LDA.w SprSubtype,X : CMP.b #!Sub_MinecartGateEW : BEQ .gate
  CMP.b #!Sub_MinecartGateNS : BEQ .gate
.legacy
if !DISABLE_MASKS == 0
  JML Sprite_DungeonBarrier_Long
else
  JML Sprite_DungeonWeb_Long
endif
.gate
  PHB : LDA.b #$00 : PHA : PLB
  JSL Sprite_CheckActive : BCC .draw
  JSL Sprite_Get_16_bit_Coords
  JSR MinecartGate_WantsOpen : BCC .close
  LDA.w SprMiscG,X : BNE .opening
  LDA.b #$1B : STA.w $012F
.opening
  LDA.w SprMiscG,X : CMP.b #$08 : BCS .draw
  INC.w SprMiscG,X
  BRA .draw
.close
  LDA.w SprMiscG,X : BEQ .solid
  ; Hold the leaves if Link hops off inside the opening.
  LDA.w SprFloor,X : CMP.b $EE : BNE .retract
  REP #$20
  LDA.b $22 : SEC : SBC.w SprCachedX : CLC : ADC.w #$0014 : CMP.w #$0029 : BCS +
  LDA.b $20 : SEC : SBC.w SprCachedY : CLC : ADC.w #$0018 : CMP.w #$0031
  + : SEP #$20
  BCC .draw
.retract
  DEC.w SprMiscG,X : BNE .draw
  LDA.b #$21 : STA.w $012F
.solid
  LDA.w SprFloor,X : CMP.b $EE : BNE .draw
  JSL Sprite_PlayerCantPassThrough
.draw
  JSR MinecartGate_Draw
  PLB : RTL
}

; Require the occupied, moving cart on this floor and axis. The eight-pixel
; lane and 48-pixel approach follow the Minish Cap minecartDoor proximity box.
MinecartGate_WantsOpen:
{
  LDA.b $35 : BNE + : CLC : RTS : +
  LDA.w SprFloor,X : CMP.b $EE : BEQ + : CLC : RTS : +
  LDY.w !MinecartCurrent : CPY.b #$10 : BCS .no
  LDA.w SprState,Y : CMP.b #$09 : BNE .no
  LDA.w SprType,Y : CMP.b #Sprite_Minecart : BNE .no
  LDA.w SprFloor,Y : CMP.b $EE : BNE .no
  LDA.w SprAction,Y : SEC : SBC.b #$02 : CMP.b #$04 : BCS .no
  AND.b #$01 : STA.b $04
  LDA.w SprSubtype,X : AND.b #$01 : CMP.b $04 : BNE .no
  LDA.w SprXH,Y : XBA : LDA.w SprX,Y
  REP #$20 : SEC : SBC.w SprCachedX : STA.b $00 : SEP #$20
  LDA.w SprYH,Y : XBA : LDA.w SprY,Y
  REP #$20 : SEC : SBC.w SprCachedY : STA.b $02
  LDA.b $04 : AND.w #$0001 : BEQ .vertical
  LDA.b $02 : CLC : ADC.w #$0008 : CMP.w #$0011 : BCS .wide_no
  LDA.b $00 : BRA .distance
.vertical
  LDA.b $00 : CLC : ADC.w #$0008 : CMP.w #$0011 : BCS .wide_no
  LDA.b $02
.distance
  CLC : ADC.w #$0030 : CMP.w #$0061
  SEP #$20 : BCS .no
  SEC : RTS
.wide_no
  SEP #$20
.no
  CLC : RTS
}

; Eight pixels of leaf travel in eight frames. Each leaf disappears behind
; its fixed bolted post when fully open. No new VRAM transfer or palette.
MinecartGate_Draw:
{
  JSL Sprite_PrepOamCoord : BCC + : RTS : +
  JSL Sprite_OAM_AllocateDeferToPlayer
  LDA.w SprMiscG,X : STA.b $08 : STZ.b $09
  LDA.w SprSubtype,X : AND.b #$01 : STA.b $0A
  PHX : LDX.b #$00 : LDY.b #$00
.loop
  TXA : ASL : PHX : TAX
  REP #$20
  LDA.l .offsets,X : CPX.b #$02 : BNE +
    SEC : SBC.b $08
  +
  CPX.b #$04 : BNE +
    CLC : ADC.b $08
  +
  STA.b $06
  LDA.b $0A : AND.w #$0001 : BNE .ew
  LDA.b $00 : CLC : ADC.b $06 : STA.b $04
  LDA.b $02 : CLC : ADC.w #$0004 : BRA .emit
.ew
  LDA.b $00 : CLC : ADC.w #$0004 : STA.b $04
  LDA.b $02 : CLC : ADC.b $06
.emit
  STA.b $06 : SEP #$20 : PLX
  LDA.b $04 : STA ($90),Y : INY
  REP #$20 : LDA.b $06 : CLC : ADC.w #$0010 : CMP.w #$0100 : SEP #$20
  LDA.b $06 : BCC + : LDA.b #$F0 : +
  STA ($90),Y : INY
  LDA.b $0A : BEQ .horizontal_bar
  LDA.l .vertical_chars,X : BRA .chr
.horizontal_bar
  LDA.l .horizontal_chars,X
.chr
  STA ($90),Y : INY
  LDA.b #$3D : STA ($90),Y
  PHY : TYA : LSR #2 : TAY : LDA.b $05 : AND.b #$01 : STA ($92),Y : PLY : INY
  INX : CPX.b #$04 : BCS .end
  LDA.b $08 : CMP.b #$08 : BNE .again
  ; Fully retracted. Draw only the two bolted posts.
  CPX.b #$01 : BNE .again
  LDX.b #$03
.again
  BRL .loop
.end
  PLX : RTS
.offsets
  dw $FFF8,$0000,$0008,$0010
.horizontal_chars
  db $4D,$4E,$4E,$4D
.vertical_chars
  db $4F,$5D,$5D,$4F
}

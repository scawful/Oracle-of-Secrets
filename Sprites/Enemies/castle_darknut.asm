;
; Reads the room as a WORD. Slot 3 must actually be raw $52 (global $C5).
; A scratch, retain P except C = applicable. Called after native sheet setup.
CastleDarknut_IsRoom:
{
  PHP : SEP #$20
  LDA.l $7E001B : BEQ .no
  LDA.l $7EF3CA : CMP.b #$40 : BEQ .no
  LDA.l $7EC2FF : CMP.b #$52 : BNE .no
  REP #$20
  LDA.l $7E00A0 : CMP.w #$0070 : BEQ .west
  CMP.w #$0071 : BNE .no
  SEP #$20
  LDA.l $7E0AA3 : CMP.b #$61 : BNE .no
  BRA .yes
.west
  SEP #$20
  LDA.l $7E0AA3 : CMP.b #$41 : BNE .no
.yes
  PLP : SEC : RTL
.no
  PLP : CLC : RTL
}

; Private Castle layout. $70 slots 0/1, $71 slots 1/2 have distinct parity.
; Two live records, one spare. Bits 6..3 = pose, 2 = flip, 1..0 = window.
; Bit 7 means uninitialized. NMI publishes only after stage four.
CastleLive    = $7F5A89
CastleSpare   = $7F5A8B
CastlePending = $7F5A8C
CastleStage   = $7F5A8D
CastleActor   = $7F5A8E
CastleSeen    = $7F5A8F
assert MapleEvent_WramEnd <= CastleLive && CastleSeen < $7F5A90

!CastleUploadRequest = $FE ; outside Wind Tribe's $80..$87 stage range

CastleFull_Reset:
{
  PHP : REP #$20 : PHA : SEP #$20
  LDA.b #$00 : STA.l CastleStage
  LDA.b #$80 : STA.l CastleLive : INC : STA.l CastleLive+1
  LDA.b #$02 : STA.l CastleSpare
  REP #$20 : PLA : PLP : RTL
}

; Multiplex the existing NMI dispatch between mutually exclusive indoor scenes.
; The original callback and its idle timing are unchanged in other rooms.
; M=8, X=16, DB=0. Carry set on transfer so the arbiter yields other optional DMA.
CastleFull_OrWindTribe_Nmi:
{
  CMP.b #!CastleUploadRequest : BEQ .castle
  JML WindTribe_NmiUpload|$800000
.castle
  LDA.b $10 : CMP.b #$07 : BNE .release
  LDA.b $11 : BNE .release
  JSL CastleDarknut_IsRoom : BCC .release
  LDA.b $1A : CMP.l CastleSeen : BEQ .drawn
.release
  ; The palette mirror still contains the room's exact original colors.
  ; A pending native CGRAM update also restores this row in this VBlank.
  LDA.b $15 : BNE .clear_request
  REP #$20 : LDA.w #30
  JSL NmiArbiter_TrySpend|$800000 : SEP #$20 : BCS .defer
  LDA.b #$81 : STA.w $2121
  REP #$20
  LDA.w #$2200 : STA.w $4310
  LDA.w #$C602 : STA.w $4312
  LDA.w #30 : STA.w $4315
  SEP #$20
  LDA.b #$7E : STA.w $4314
  LDA.b #$02 : STA.w $420B
  LDA.b #$00 : STA.l WindTribe_VramState
  SEC : RTL
.clear_request
  LDA.b #$00 : STA.l WindTribe_VramState
.defer
  CLC : RTL
.drawn
  JML CastleFull_Nmi|$800000
}

; Upload at most one stage to the hidden window per eligible VBlank.
CastleFull_Nmi:
{
  LDA.l Nmi_CustomDmaUsed : BNE .skip
  LDA.l CastleStage : BEQ .pal_only
  REP #$20 : LDA.w #288 : BRA .budget
.pal_only
  REP #$20 : LDA.w #30
.budget
  JSL NmiArbiter_TrySpend|$800000 : SEP #$20 : BCS .skip
  ; OBJ 0 indices 1..15. Keep channel 0 configured for later native VRAM DMA.
  LDA.b #$81 : STA.w $2121
  REP #$20
  LDA.w #$2200 : STA.w $4310
  LDA.w #((CastleFull_Colors+2)&$FFFF) : STA.w $4312
  LDA.w #30 : STA.w $4315
  SEP #$20
  LDA.b #$F9 : STA.w $4314
  LDA.b #$02 : STA.w $420B
  LDA.l CastleStage : DEC : CMP.b #$04 : BCC .stream
  SEC : RTL
.skip
  CLC : RTL
.stream
  ; Pose data is stored as two 14-tile rows. Each row is split 8+6.
  ; Split again at the rat or switch hole without changing source order.
  PHX
  REP #$20
  LDA.l CastlePending : AND.w #$0078 : LSR #2 : TAX
  LDA.l CastleFull_Source,X : PHA
  LDA.l CastlePending : AND.w #$0003 : ASL #2
  CLC : ADC.l CastleStage : AND.w #$00FF : DEC : ASL : TAX
  PLA : CLC : ADC.l CastleFull_Offset,X : STA.w $4302
  LDA.w #$1801 : STA.w $4300
  LDA.l CastleFull_Dst,X : STA.w $2116
  LDA.l CastleFull_Len,X : STA.w $4305
  SEP #$20
  LDA.b #$F9 : STA.w $4304
  LDA.b #$01 : STA.w $420B
  REP #$20
  LDA.l CastleFull_Len2,X : BEQ .done
  STA.w $4305
  LDA.l CastleFull_Dst2,X : STA.w $2116
  SEP #$20
  LDA.b #$01 : STA.w $420B
.done
  SEP #$20
  LDA.b #$01 : STA.l Nmi_CustomDmaUsed
  LDA.l CastleStage : INC : CMP.b #$05 : BCC .save
  REP #$20
  LDA.l CastleActor : AND.w #$0001 : TAX
  SEP #$20
  LDA.l CastleLive,X : AND.b #$03 : STA.l CastleSpare
  LDA.l CastlePending : STA.l CastleLive,X
  LDA.b #$00
.save
  STA.l CastleStage
  PLX : SEC : RTL
}

CastleDarknut_TryDraw:
{
  JSL CastleDarknut_IsRoom : BCS .castle
  RTL
.castle
  ; Leave native particles and the last shadow entry alone while dying.
  LDA.w SprState,X : CMP.b #$06 : BNE .alive
  SEC : RTL
.alive
  PHX
  LDA.l WindTribe_VramState : CMP.b #!CastleUploadRequest : BNE .reset
  LDA.b $1A : SEC : SBC.l CastleSeen : CMP.b #$02 : BCC .prepared
.reset
  JSL CastleFull_Reset
  LDA.b #!CastleUploadRequest : STA.l WindTribe_VramState
.prepared
  LDA.b $1A : STA.l CastleSeen
  LDA.w SprMiscA,X : AND.b #$03 : ASL #3 : STA.b $04
  LDA.w SprDeath,X : BEQ .phase
  LDA.b #$20 : STA.b $04
.phase
  TXA : AND.b #$01 : STA.b $05
  TYA : ORA.b $04 : TAX
  LDA.l .poses,X : ASL #3 : STA.b $06
  TYA : CMP.b #$06 : BCC +
    LDA.b $06 : ORA.b #$04 : STA.b $06
  +
  LDX.b $05
  LDA.l CastleLive,X : AND.b #$FC : CMP.b $06 : BEQ .draw
  LDA.l CastleStage : BNE .draw
  TXA : STA.l CastleActor
  LDA.l CastleSpare : ORA.b $06 : STA.l CastlePending
  LDA.b #$01 : STA.l CastleStage
.draw
  LDA.l CastleLive,X : BPL .ready
  PLX : SEC : RTL
.ready
  STA.b $04 : AND.b #$03 : STA.b $05
  LDA.b $04 : AND.b #$04 : ASL #4 : EOR.b $08 : ORA.b #$31 : STA.b $08
  LDA.b $04 : AND.b #$78 : LSR #3 : TAX
  LDA.l CastleFull_Count,X : STA.b $07
  TXA : ASL #3 : TAX
  LDY.b #$00
.next
  PHX : TXA : ASL : TAX
  LDA.b $04 : AND.b #$04 : BEQ .left
  REP #$20 : LDA.l CastleFull_FlipDX,X : BRA .add
.left
  REP #$20 : LDA.l CastleFull_DX,X
.add
  CLC : ADC.b $00 : STA ($90),Y
  AND.w #$0100 : STA.b $0E
  INY
  LDA.l CastleFull_DY,X : CLC : ADC.b $02 : STA ($90),Y
  CLC : ADC.w #$0010 : CMP.w #$0100
  SEP #$20 : BCC +
    LDA.b #$F0 : STA ($90),Y
  +
  PLX : INY
  LDA.b $05 : BEQ .first
  DEC : BEQ .second
  LDA.l CastleFull_Chr2,X : BRA .chr
.second
  LDA.l CastleFull_Chr1,X : BRA .chr
.first
  LDA.l CastleFull_Chr0,X
.chr
  STA ($90),Y : INY
  LDA.b $08 : STA ($90),Y
  PHY : TYA : LSR #2 : TAY
  LDA.l CastleFull_Size,X : ORA.b $0F : STA ($92),Y
  PLY : INY : INX
  CPY.b $07 : BCC .next
  PLX : SEC : RTL
.poses
  db 2,5,0,3,1,4,1,4      ; patrol
  db 2,5,7,7,8,8,8,8      ; wind-up
  db 2,5,6,6,9,9,9,9      ; lunge
  db 11,11,13,13,12,12,12,12
  db 10,10,10,10,10,10,10,10
}

incsrc "Sprites/Enemies/castle_darknut_data.asm"

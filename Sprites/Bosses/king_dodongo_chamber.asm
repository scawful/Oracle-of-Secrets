; C8's BG1 contains the molten floor. BG2 owns the walkable ring, lip and
; collision. Publish a small tilemap delta and one complete HDMA table per frame.
; No camera or PPU effect is used as a source of reward coordinates.
KD_CameraX    = $7EDE00
KD_CameraY    = $7EDE02
KD_Intro      = $7EDE04 ; $FF waiting for room transition, 96..1 shot, 0 gameplay
KD_Stamp      = $7EDE05 ; previous BG1 WRAM byte offset, $FFFF = empty
KD_StampDir   = $7EDE07
KD_QueueBytes = $7EDE08 ; publish last, clear after VBlank consumes the list
KD_Hdma       = $7EDE09 ; $00 off, $40/$80 published table in bank $7E page $DE
KD_HdmaOwned  = $7EDE0A
KD_SavedDma   = $7EDE0B ; five channel-6 registers
KD_ShotX      = $7EDE10
KD_ShotY      = $7EDE12
KD_Shot       = $7EDE14 ; 1=framing, 2=last home frame
KD_Visibility = $7EDE15 ; player visibility on entry to the shot
KD_Race       = $7EDE16 ; 0 before clash, 1 on first opening, 2 after crossing
KD_JawDir     = $7EDE17
KD_Intercept  = $7EDE18 ; room-local coordinate along the chosen landing bank (word)
KD_Queue      = $7EDF00 ; at most twelve (VRAM word address, tile word) pairs
assert MinishReturn_WramEnd <= KD_CameraX && KD_Queue+48 <= $7EE000

pushpc
org $73D000 ; @manifest-org-bank=$73
assert read4($73D000) == 0 && read4($73DFFC) == 0
; Room origin is (column*512,row*512). Both prizes have independent dry anchors.
!KD_HeartX = $00E0
!KD_PrizeX = $0118
!KD_PrizeY = $01B0

KD_InitScene:
  LDA.b #$FF : STA.l KD_Intro : STA.l KD_Stamp : STA.l KD_Stamp+1
  LDA.b #0 : STA.l KD_QueueBytes : STA.l KD_Hdma : STA.l KD_Shot
  STA.l KD_Race : STA.l KD_JawDir : STA.l KD_ImpactCooldown
  RTL

KD_SaveCamera:
  REP #$20
  LDA.b $E2 : STA.l KD_CameraX : STA.l KD_ShotX
  LDA.b $E8 : STA.l KD_CameraY : STA.l KD_ShotY
  SEP #$20
  LDA.b $4B : STA.l KD_Visibility
  LDA.b #1 : STA.l KD_Shot : STA.w $02E4
  RTS

; Ease a room-local shot toward the actor, or home to the saved camera.
; D=$0000, M/X=8, DBR mirrors low RAM. All offsets are full 16-bit.
KD_Camera:
{
  REP #$20
  BCS .home
  SEP #$20
  LDA.w SprXH,X : XBA : LDA.w SprX,X
  REP #$20
  JSR .horizontal_target : STA.b $00
  SEP #$20
  LDA.w SprYH,X : XBA : LDA.w SprY,X
  REP #$20
  PHA : AND.w #$FE00 : STA.b $04 : PLA
  AND.w #$01FF : SEC : SBC.w #112 : BPL + : LDA.w #0 : +
  CMP.w #289 : BCC + : LDA.w #288 : +
  ORA.b $04 : STA.b $02
  BRA .ease
.home
  LDA.l KD_CameraX : STA.b $00
  LDA.l KD_CameraY : STA.b $02
.ease
  LDA.b $00 : SEC : SBC.l KD_ShotX : JSR .limit : CLC : ADC.l KD_ShotX : STA.l KD_ShotX
  LDA.b $02 : SEC : SBC.l KD_ShotY : JSR .limit : CLC : ADC.l KD_ShotY : STA.l KD_ShotY
  SEP #$20 : RTS
.horizontal_target
  PHA : AND.w #$FE00 : STA.b $04 : PLA
  AND.w #$01FF : SEC : SBC.w #128 : BPL + : LDA.w #0 : +
  CMP.w #257 : BCC + : LDA.w #256 : +
  ORA.b $04 : RTS
.limit
  BMI .negative
  CMP.w #5 : BCC + : LDA.w #4 : + : RTS
.negative
  CMP.w #$FFFC : BCS + : LDA.w #$FFFC : + : RTS
}

KD_IntroShot:
{
  LDA.l KD_Intro : BEQ .no_shot
  CMP.b #$FF : BNE .tick
  JSR KD_SaveCamera
  LDA.b #96
.tick
  DEC : STA.l KD_Intro
  CMP.b #48 : BCS .out
  SEC : BRA .camera
.out
  CLC
.camera
  JSR KD_Camera
  LDA.b #60 : STA.w SprTimerA,X
  LDA.l KD_Intro : BNE .occupied
  JSR KD_EndShot
.occupied
  SEC : RTL
.no_shot
  CLC : RTL
}

KD_BeginFinish:
  JSL KD_RemoveRubble
  JSR KD_SaveCamera
  LDA.b #$06 : STA.w SprAction,X
  LDA.b #$A0 : STA.w SprTimerA,X
  STZ.w SprMiscF,X ; count of 8px body strips submerged
  RTL

KD_FinishFrame:
{
  JSR KD_LakePulse
  LDA.w SprTimerA,X : CMP.b #56 : BCC .return_camera
  CLC : JSR KD_Camera
  LDA.w SprTimerA,X : CMP.b #96 : BCC .sink
  ; Skid inward on both axes with diminishing momentum; even corner kills
  ; cross onto liquid before the first row of the shell disappears.
  LDY.b #$14
  CMP.b #128 : BCC + : LDY.b #$22 : +
  CMP.b #144 : BCC + : LDY.b #$30 : +
  STY.b $04
  LDA.w SprXH,X : XBA : LDA.w SprX,X : JSR .inward : STA.w SprXSpeed,X
  LDA.w SprYH,X : XBA : LDA.w SprY,X : JSR .inward : STA.w SprYSpeed,X
  ; Carry the shell along its old lane for the first quarter-second.
  LDA.w SprTimerA,X : CMP.b #144 : BCC +
    LDY.w !KD_RingDir,X
    PHX : TYX
    LDA.l .slide_x,X : STA.b $00
    LDA.l .slide_y,X : PLX
    CLC : ADC.w SprYSpeed,X : STA.w SprYSpeed,X
    LDA.b $00 : CLC : ADC.w SprXSpeed,X : STA.w SprXSpeed,X
  +
  JSL Sprite_MoveLong
  BRA .rolling
.sink
  LDA.b #96 : SEC : SBC.w SprTimerA,X : LSR #3 : INC A : STA.w SprMiscF,X
  LDA.w SprTimerA,X : CMP.b #95 : BNE +
    LDA.b #$0C : JSL Sound_SetSfx2PanLong
  +
.rolling
  CLC : RTL
.return_camera
  SEC : JSR KD_Camera
  ; The outward shot is at most 4 px/frame for 104 frames. Finish at the exact
  ; saved scroll even if the room camera started at its opposite clamp.
  LDA.w SprTimerA,X : BNE .hidden
  JSR KD_EndShot
  ; Return the native shutter to its open animation once the shot releases Link.
  REP #$20 : LDA.w $0468 : BEQ .open
  STZ.w $0468 : STZ.w $068E : STZ.w $0690
  SEP #$20 : LDA.b #5 : STA.b $11
.open
  SEP #$20
.hidden
  SEC : RTL
.inward
  REP #$20 : AND.w #$01FF : CMP.w #240 : SEP #$20 : BCC .positive
  REP #$20 : CMP.w #272 : SEP #$20 : BCC .stop
  LDA.b #0 : SEC : SBC.b $04 : RTS
.positive
  LDA.b $04 : RTS
.stop
  LDA.b #0 : RTS
.slide_x
  db 0,0,-20,20
.slide_y
  db 20,-20,0,0
}

KD_EndShot:
  REP #$20
  LDA.l KD_CameraX : STA.l KD_ShotX
  LDA.l KD_CameraY : STA.l KD_ShotY
  SEP #$20 : LDA.b #2 : STA.l KD_Shot : STZ.w $02E4
  RTS

; The dungeon pushes and restores all four scroll words around Sprite_Main.
; Commit the shot *before* that push so terrain, Link and Dodongo share a camera.
KD_CameraGateway:
  JSL $00F567 ; OrientLampLightCone
KD_ApplyShot:
  PHP : SEP #$20
  LDA.l KD_Shot : BEQ .done : CMP.b #3 : BCS .done
  LDA.b $1B : BEQ .done
  LDA.b $10 : CMP.b #7 : BNE .done
  REP #$20 : LDA.b $A0 : CMP.w #$00C8 : BNE .done
  LDA.l KD_ShotX : STA.b $E2 : STA.b $E0
  LDA.l KD_ShotY : STA.b $E8 : STA.b $E6
  SEP #$20 : LDA.l KD_Shot : CMP.b #2 : BEQ .release
  ; Link's ordinary camera never leaves him behind. Hide him while the
  ; cinematic camera crosses a screen edge, before OAM can wrap his X or Y.
  REP #$20 : LDA.b $22 : SEC : SBC.b $E2 : CMP.w #256 : BCS .outside
  LDA.b $20 : SEC : SBC.b $E8 : CMP.w #232 : BCS .outside
  BRA .visible
.outside
  SEP #$20 : LDA.b #$0C : STA.b $4B : BRA .done
.release
  LDA.b #0 : STA.l KD_Shot
.visible
  SEP #$20 : LDA.l KD_Visibility : STA.b $4B
.done
  PLP : RTL

KD_PlaceHeart:
  LDA.b $23 : AND.b #$FE : STA.w SprXH,X
  LDA.b #!KD_HeartX : STA.w SprX,X
  LDA.b $21 : ORA.b #1 : STA.w SprYH,X
  LDA.b #(!KD_PrizeY&$FF)-3 : STA.w SprY,X ; native heart spawn adds 3 px
  RTL

; Entry during falling-prize initialization after allocation, X=ancilla, Y=prize.
; All other prizes resume the native Hera check with its original flags.
KD_PrizeLanding:
  CPY.b #6 : BNE .legacy
  REP #$20 : LDA.b $A0 : CMP.w #$00C8 : SEP #$20 : BNE .legacy
  LDA.b $1B : BEQ .legacy
  REP #$20
  LDA.b $20 : AND.w #$FE00 : ORA.w #!KD_PrizeY : STA.b $00
  LDA.b $22 : AND.w #$FE00 : ORA.w #!KD_PrizeX : STA.b $02
  SEP #$20 : JML $0980C3
.legacy
  LDA.w $040C : CMP.b #$14 : JML $098C26

KD_WakeSheet:
  incbin "Data/dungeons/d6_goron_mines/lava_wake.lz2"

; Called once per sprite tick, after movement but before the engine draws.
KD_WakeFrame:
{
  PHP : PHX : PHY
  LDA.b $11 : BEQ + : BRL .idle : +
  LDA.w SprState,X : CMP.b #6 : BEQ .death
  LDA.l KD_Intro : BNE .live
  LDA.w SprAction,X : CMP.b #7 : BEQ .swimming : CMP.b #4 : BEQ .live : CMP.b #5 : BEQ .live
.idle
  LDA.b #0 : STA.l KD_Hdma
  REP #$20 : LDA.w #$FFFF : STA.b $08
  SEP #$20 : BRL .queue
.swimming
  LDA.w !KD_RingDir,X : TAY : PHX : TYX : LDA.l KD_CrossHeading,X : PLX
  STA.b $0A
  LDA.w SprXH,X : XBA : LDA.w SprX,X
  REP #$20 : AND.w #$01FF : STA.b $00 : SEP #$20
  LDA.w SprYH,X : XBA : LDA.w SprY,X
  REP #$20 : AND.w #$01FF : STA.b $02 : SEP #$20 : BRA .placed
.death
  LDA.w SprTimerA,X : CMP.b #16 : BCC .idle
.live
  LDA.w !KD_RingDir,X : AND.b #3 : STA.b $0A
  LDA.w SprState,X : CMP.b #6 : BNE .lead
  ; The finisher's wave starts at the actual splash and travels across the pool.
  LDA.w SprXH,X : XBA : LDA.w SprX,X
  REP #$20 : AND.w #$01FF : STA.b $00 : SEP #$20
  LDA.w SprYH,X : XBA : LDA.w SprY,X
  REP #$20 : AND.w #$01FF : STA.b $02
  SEP #$20 : LDA.w SprTimerA,X : CMP.b #60 : BCS .placed
  STA.b $04 : LDA.b #60 : SEC : SBC.b $04
  REP #$20 : AND.w #$00FF : ASL #2 : CLC : ADC.b $02 : STA.b $02
  SEP #$20 : BRA .placed
.lead
  JSR KD_LeadingEdge
.placed
  REP #$20
  ; Store a tilemap byte offset for the leading edge inside the stone lip.
  LDA.b $02 : AND.w #$01F8 : ASL #4 : STA.b $08
  LDA.b $00 : LSR #3 : ASL : ORA.b $08 : STA.b $08
  LDA.b $20 : AND.w #$FE00 : ORA.b $02 : SEC : SBC.b $E8 : STA.b $04
  SEP #$20 : JSR KD_BuildWave
.queue
  LDA.l KD_QueueBytes : BNE .done ; a lagged upload will be retried next tick
  REP #$20
  LDA.b $08 : CMP.l KD_Stamp : BNE .changed
  CMP.w #$FFFF : BEQ .done
  SEP #$20 : LDA.b $0A : CMP.l KD_StampDir : BEQ .done
.changed
  REP #$30 : LDX.w #0
  LDA.l KD_Stamp : CMP.w #$FFFF : BEQ .new
  STA.b $00
  LDA.l KD_StampDir : AND.w #3 : CLC : JSR KD_StampWords
.new
  LDA.b $08 : STA.l KD_Stamp : CMP.w #$FFFF : BEQ .publish
  STA.b $00
  LDA.b $0A : AND.w #3 : SEP #$20 : STA.l KD_StampDir
  REP #$20 : SEC : JSR KD_StampWords
.publish
  TXA : SEP #$20 : STA.l KD_QueueBytes
.done
  SEP #$30 : PLY : PLX : PLP : RTL
}
; The wake runs 72 px ahead on the clockwise course. Project the next lane
; around the bend before the boss reaches it; chamfer both axes at the corner.
KD_LeadingEdge:
{
  LDA.b $0A : CMP.b #2 : BCS .x
  LDA.w SprYH,X : XBA : LDA.w SprY,X : BRA .axis
.x
  LDA.w SprXH,X : XBA : LDA.w SprX,X
.axis
  REP #$20 : AND.w #$01FF : SEC : SBC.w #!KD_RingNear : BPL + : LDA.w #0 : +
  CMP.w #289 : BCC + : LDA.w #288 : +
  LDY.b $0A : CPY.b #1 : BEQ .reverse : CPY.b #2 : BNE .forward
.reverse
  EOR.w #$FFFF : INC : CLC : ADC.w #288
.forward
  CLC : ADC.w #72 : CMP.w #288 : BCC .inner
  SBC.w #288 : PHA : PHX : TYX : SEP #$20
  LDA.l .next,X : STA.b $0A : PLX : REP #$20 : PLA
.inner
  STA.b $04 : LSR #3 : STA.b $06 : LDA.b $04 : LSR : CLC : ADC.b $06 ; 0..180
  STA.b $04 : CMP.w #40 : BCC .near_corner
  CMP.w #140 : BCC .straight
  SEC : SBC.w #140 : LSR : STA.b $06
  LDA.b $04 : SEC : SBC.b $06 : BRA .point
.near_corner
  EOR.w #$FFFF : INC : CLC : ADC.w #40 : LSR : STA.b $06
  CLC : ADC.b $04 : BRA .point
.straight
  STZ.b $06 : LDA.b $04
.point
  CLC : ADC.w #152 : STA.b $00
  LDA.b $06 : CLC : ADC.w #152 : STA.b $02
  LDY.b $0A : CPY.b #3 : BEQ .done
  CPY.b #2 : BEQ .mirror_both
  LDA.b $00 : PHA : LDA.b $02 : STA.b $00 : PLA : STA.b $02
  CPY.b #1 : BEQ .mirror_y
  BRA .mirror_x
.mirror_both
  LDA.w #488 : SEC : SBC.b $02 : STA.b $02
.mirror_x
  LDA.w #488 : SEC : SBC.b $00 : STA.b $00 : BRA .done
.mirror_y
  LDA.w #488 : SEC : SBC.b $02 : STA.b $02
.done
  SEP #$20 : RTS
.next
  db 2,3,1,0
}

; Fixed six-cell stamp, in BG1's native 64x64 layout. Use the actual floor
; word behind each previous cell; six old and six new words fit one VBlank.
; A=heading, carry=draw/erase, X=queue byte cursor. M/X=16.
KD_StampWords:
{
  PHP
  ASL : STA.b $04 : ASL : CLC : ADC.b $04 : ASL : TAY
  LDA.w #6 : STA.b $06
.next
  PHX : TYX : LDA.l KD_CellOffsets,X : PLX
  CLC : ADC.b $00 : STA.b $02
  ; Convert linear WRAM byte offset to SNES 32x32 screen-block word address.
  AND.w #$003E : LSR : ORA.w #$1000 : STA.b $04
  LDA.b $02 : AND.w #$0F80 : LSR #2 : ORA.b $04 : STA.b $04
  LDA.b $02 : AND.w #$0040 : ASL #4 : ORA.b $04 : STA.b $04
  LDA.b $02 : AND.w #$1000 : LSR : ORA.b $04 : STA.l KD_Queue,X
  PLP : PHP : BCC .erase
  PHX : TYX : LDA.l KD_Chars,X : PLX
  BRA .store
.erase
  PHX : LDX.b $02 : LDA.l $7E4000,X : PLX
.store
  STA.l KD_Queue+2,X
  INX #4 : INY #2 : DEC.b $06 : BNE .next
  PLP : RTS
}
KD_CellOffsets:
  dw 0,2,$80,$82,$100,$102 ; down
  dw 0,2,$80,$82,$100,$102 ; up
  dw 0,2,4,$80,$82,$84 ; left
  dw 0,2,4,$80,$82,$84 ; right
KD_Chars:
  dw $1DBA,$1DBB,$1DBC,$1DBD,$1DBE,$1DBF
  dw $9DBE,$9DBF,$9DBC,$9DBD,$9DBA,$9DBB
  dw $5DB2,$5DB1,$5DB0,$5DB5,$5DB4,$5DB3
  dw $1DB0,$1DB1,$1DB2,$1DB3,$1DB4,$1DB5

; Double-buffer a direct mode-2 HDMA list. Only the lava layer scrolls.
; Position of the crest determines the screen band; it stays legible when the
; shell is across a screen seam. One unchanged scroll word covers each end.
KD_BuildWave:
{
  LDA.w SprState,X : CMP.b #6 : BNE .normal
  LDA.w SprTimerA,X : CMP.b #61 : BCS .normal
  JMP KD_BuildImpactWave
.normal
  PHX : PHY
  LDA.l KD_Hdma : CMP.b #$40 : BEQ + : LDA.b #$40 : BRA .base
+ LDA.b #$80
.base
  PHA : TAX
  REP #$20 : LDA.b $04 : BPL + : LDA.w #1 : +
  CMP.w #201 : BCC + : LDA.w #200 : +
  CMP.w #1 : BCS + : INC : +
  SEP #$20
  CMP.b #$7F : BCC .one
  SEC : SBC.b #$7E : PHA
  LDA.b #$7E : JSR .flat : PLA
.one
  JSR .flat
  LDA.b $1A : LSR #2 : AND.b #3 : TAY
  LDA.b #8 : STA.b $06
.wave
  LDA.b #3 : STA.l $7EDE00,X
  PHY : PHX : TYX
  REP #$20 : TXA : AND.w #7 : ASL : TAX
  LDA.l .offsets,X : CLC : ADC.b $E0
  PLX : STA.l $7EDE01,X : SEP #$20 : PLY
  INX #3 : INY : DEC.b $06 : BNE .wave
  LDA.b #$7F : JSR .flat : LDA.b #$7F : JSR .flat
  LDA.b #0 : STA.l $7EDE00,X
  PLA : STA.l KD_Hdma
  PLY : PLX : RTS
.flat
  STA.l $7EDE00,X
  REP #$20 : LDA.b $E0 : STA.l $7EDE01,X : SEP #$20
  INX #3 : RTS
.offsets
  dw 0,2,5,3,0,-2,-4,-2
}

; Sixteen 14-line bands fit in one 64-byte table. A single crest expands in
; both directions from the impact, with opposite refraction on the far side.
KD_BuildImpactWave:
{
  PHX : PHY
  LDA.w SprTimerA,X : STA.b $06
  LDA.b #60 : SEC : SBC.b $06
  REP #$20 : AND.w #$00FF : ASL #2 : STA.b $06
  SEP #$20 : LDA.w SprYH,X : XBA : LDA.w SprY,X
  REP #$20 : SEC : SBC.b $E8 : STA.b $04
  LDA.w #7 : STA.b $0C
  SEP #$20
  LDA.l KD_Hdma : CMP.b #$40 : BEQ + : LDA.b #$40 : BRA .start
+ LDA.b #$80
.start
  PHA : TAX : LDY.b #16
.band
  LDA.b #14 : STA.l $7EDE00,X
  REP #$20 : LDA.b $0C : SEC : SBC.b $04 : PHP
  BPL + : EOR.w #$FFFF : INC : +
  SEC : SBC.b $06 : CLC : ADC.w #16
  CMP.w #32 : BCC .crest
  LDA.w #0 : BRA .store
.crest
  LSR #2 : ASL : PHX : TAX : LDA.l .offsets,X : PLX
.store
  PLP : BPL + : EOR.w #$FFFF : INC : +
  CLC : ADC.b $E0 : STA.l $7EDE01,X
  LDA.b $0C : CLC : ADC.w #14 : STA.b $0C
  SEP #$20 : INX #3 : DEY : BNE .band
  LDA.b #0 : STA.l $7EDE00,X
  PLA : STA.l KD_Hdma : PLY : PLX : RTS
.offsets
  dw 0,-3,-6,-3,5,9,5,1
}

; Only the seven molten-floor colors change. Stage through the current CGRAM
; mirror so a flash cannot spill into the stone, HUD or OBJ palette.
KD_LakePulse:
{
  LDA.w SprTimerA,X
  CMP.b #77 : BEQ .dark
  CMP.b #60 : BEQ .impact
  CMP.b #54 : BEQ .gold
  CMP.b #44 : BNE .done
  LDA.b #42 : BRA .load
.dark
  LDA.b #0 : BRA .load
.impact
  LDA.b #14 : BRA .load
.gold
  LDA.b #28
.load
  PHX : PHY : TAX : LDY.b #0
.copy
  REP #$20 : LDA.l .colors,X
  PHX : TYX : STA.l $7EC5E2,X : PLX
  SEP #$20 : INX #2 : INY #2 : CPY.b #14 : BCC .copy
  INC.b $15
  PLY : PLX
.done
  RTS
.colors
  dw $0404,$0407,$040A,$040E,$0813,$0C58,$14FC
  dw $14DF,$1D5F,$25FF,$2E7F,$3EFF,$5B9F,$77FF
  dw $088C,$0CD1,$0CF8,$115D,$19FF,$32DF,$63BF
  incbin "Data/graphics/editable/mc_kits/shrine_power_earth_boulders/lava_row7.pal":2-0E
  dw $5F9F
}

; Entry from the existing custom DMA dispatcher, M=8 X=16 DBR=$00.
KD_FlushWake:
{
  LDA.b $1B : BEQ .discard
  REP #$20 : LDA.b $A0 : CMP.w #$00C8 : SEP #$20 : BNE .discard
  LDA.b $10 : CMP.b #7 : BNE .discard
  LDA.l KD_QueueBytes : BEQ .discard : CMP.b #49 : BCS .discard
  PHX : LDX.w #0
  REP #$20
.copy
  LDA.l KD_Queue,X : STA.w $2116
  LDA.l KD_Queue+2,X : STA.w $2118
  INX #4 : TXA : SEP #$20 : CMP.l KD_QueueBytes : REP #$20 : BCC .copy
  SEP #$20 : PLX
.discard
  LDA.b #0 : STA.l KD_QueueBytes : RTL
}

; Both NMI exits have finished vanilla DMA. Leave the software HDMA mask
; alone, and yield channel 6 to any native effect that requests it.
KD_SetHdma:
{
  LDA.b $9B : BIT.b #$40 : BEQ + : BRL .yield_ch : +
  LDA.b $10 : CMP.b #7 : BNE .restore
  LDA.b $11 : BNE .restore
  LDA.b $1B : BEQ .restore
  LDA.b $A0 : CMP.b #$C8 : BNE .restore
  LDA.b $A1 : BNE .restore
  LDA.l KD_Hdma : CMP.b #$40 : BEQ + : CMP.b #$80 : BNE .restore : +
  LDA.l KD_HdmaOwned : CMP.b #$A5 : BEQ .program
  LDA.w $4360 : STA.l KD_SavedDma
  LDA.w $4361 : STA.l KD_SavedDma+1
  LDA.w $4362 : STA.l KD_SavedDma+2
  LDA.w $4363 : STA.l KD_SavedDma+3
  LDA.w $4364 : STA.l KD_SavedDma+4
  LDA.b #$A5 : STA.l KD_HdmaOwned
.program
  LDA.b #2 : STA.w $4360
  LDA.b #$0D : STA.w $4361
  LDA.l KD_Hdma : STA.w $4362
  LDA.b #KD_CameraX>>8&$FF : STA.w $4363
  LDA.b #$7E : STA.w $4364
  LDA.b $9B : ORA.b #$40 : STA.w $420C : RTL
.restore
  LDA.l KD_HdmaOwned : CMP.b #$A5 : BNE .native
  LDA.l KD_SavedDma : STA.w $4360
  LDA.l KD_SavedDma+1 : STA.w $4361
  LDA.l KD_SavedDma+2 : STA.w $4362
  LDA.l KD_SavedDma+3 : STA.w $4363
  LDA.l KD_SavedDma+4 : STA.w $4364
.yield_ch
  LDA.b #0 : STA.l KD_HdmaOwned
.native
  LDA.b $9B : STA.w $420C : RTL
}

; Swim along the lake normal, recentering toward the middle of the opposite
; bank. The active camera remains Link's throughout the crossing and breach.
KD_SwimAcross:
{
  PHX : LDA.w !KD_RingDir,X : ASL : TAX
  REP #$20 : LDA.l .goal_x,X : STA.b $00 : LDA.l .goal_y,X : STA.b $02
  SEP #$20 : PLX
  ; Hold the crest just inside the opposite lava lip. Climb the last few
  ; body lengths only after the rumble, so the wake can be seen from the lane.
  LDA.w SprTimerA,X : CMP.b #28 : BCC .target_runner
  PHX : LDA.w !KD_RingDir,X : ASL : TAX
  REP #$20 : LDA.l .lip_x,X : STA.b $00 : LDA.l .lip_y,X : STA.b $02
  SEP #$20 : PLX
.target_runner
  LDA.w !KD_RingDir,X : CMP.b #2 : REP #$20 : LDA.l KD_Intercept
  BCS .horizontal_bank
  STA.b $02 : BRA .move
.horizontal_bank
  STA.b $00
.move
  SEP #$20
  LDA.w SprXH,X : XBA : LDA.w SprX,X : REP #$20
  JSR .approach : SEP #$20 : STA.w SprX,X : XBA : STA.w SprXH,X
  REP #$20 : LDA.b $02 : STA.b $00 : SEP #$20
  LDA.w SprYH,X : XBA : LDA.w SprY,X : REP #$20
  JSR .approach : SEP #$20 : STA.w SprY,X : XBA : STA.w SprYH,X
  ; Clip by distance inside the actual central lake, in both directions.
  ; A full shell stands on stone and a crown breaks the surface at the lip.
  LDA.w !KD_RingDir,X : CMP.b #2 : BCS .along_y
  LDA.w SprXH,X : XBA : LDA.w SprX,X : BRA .shore_distance
.along_y
  LDA.w SprYH,X : XBA : LDA.w SprY,X
.shore_distance
  REP #$20 : AND.w #$01FF : CMP.w #256 : BCC +
  EOR.w #$01FF
+ SEC : SBC.w #144 : BCS .wet
  LDA.w #0 : BRA .depth
.wet
  LSR #3 : INC : CMP.w #4 : BCC .depth : LDA.w #4
.depth
  SEP #$20
  STA.w SprMiscF,X
  LDA.w SprTimerA,X : CMP.b #40 : BNE + : LDA.b #$0C : JSL Sound_SetSfx2PanLong : +
  LDA.w SprTimerA,X : BNE .done
  LDA.w !KD_RingDir,X : EOR.b #1 : STA.w !KD_RingDir,X
  STZ.w SprMiscF,X
  LDA.b #8 : STA.w SprAction,X : LDA.b #54 : STA.w SprTimerA,X
  LDA.b #$22 : JSL Sound_SetSfx3PanLong
.done
  RTL
.approach
  PHA : AND.w #$FE00 : STA.b $04 : PLA : AND.w #$01FF : STA.b $06
  LDA.b $00 : SEC : SBC.b $06 : BMI .negative
  CMP.w #2 : BCC .add : LDA.w #2 : BRA .add
.negative
  CMP.w #$FFFE : BCS .add : LDA.w #$FFFE
.add
  CLC : ADC.b $06 : ORA.b $04 : RTS
.lip_x
  dw 160,352,256,256
.lip_y
  dw 256,256,160,352
.goal_x
  dw 128,!KD_RingFar,256,256
.goal_y
  dw 256,256,!KD_RingNear,!KD_RingFar
}
KD_CrossHeading:
  db 2,3,1,0

; As his shell clips the east furnace lip, a single recoverable magic drop
; bounces onto its dry west foot. Replenish on another lap after collection.
KD_FurnaceImpact:
{
  LDA.w !KD_RingDir,X : BNE .done
  LDA.w SprYH,X : AND.b #1 : BEQ .done
  LDA.w SprY,X : CMP.b #16 : BCC .done : CMP.b #20 : BCS .done
  LDY.b #15
.scan
  LDA.w SprState,Y : BEQ + : LDA.w SprType,Y : CMP.b #$DF : BEQ .done : +
  DEY : BPL .scan
  LDA.b #$DF : JSL Sprite_SpawnDynamically : BMI .done
  LDA.b #$92 : STA.w SprX,Y : LDA.b #$10 : STA.w SprY,Y
  LDA.w SprXH,X : ORA.b #1 : STA.w SprXH,Y
  LDA.w SprYH,X : STA.w SprYH,Y
  LDA.w SprFloor,X : STA.w SprFloor,Y
  LDA.b #12 : STA.w SprHeight,Y
  LDA.b #$21 : JSL Sound_SetSfx2PanLong
.done
  RTL
}

; UpdateFacingTowardLink supplies signed dx/dy in $04/$08. Require the
; cross-track displacement to fit within the boss's combined charge hitboxes.
KD_ClearChargeLane:
  LDA.w !KD_RingDir,X : CMP.b #2 : REP #$20 : LDA.b $04 : BCC +
  LDA.b $08
+ CLC : ADC.w #32 : CMP.w #65 : SEP #$20 : BCS .miss
  SEC : RTL
.miss
  CLC : RTL

KD_PickIntercept:
  LDA.w !KD_RingDir,X : CMP.b #2 : REP #$20 : LDA.b $20 : BCC +
  LDA.b $22
+ BIT.w #$0100 : BEQ .low_half
  LDA.w #288 : BRA .lock
.low_half
  LDA.w #224
.lock
  STA.l KD_Intercept : SEP #$20 : RTL

; Native hardhat beetles use sheet $92 in slot 0. Dodongo's two streamed
; buffers occupy slots 2 and 3. Release each on its own dry shoulder.
KD_CallSouthBeetle:
  LDY.b #0 : BRA KD_SpawnBeetle
KD_CallWestBeetle:
  LDY.b #2
KD_SpawnBeetle:
  PHX : PHY : JSL KD_BeetleRoom : BCC .full
  LDA.b #$26 : JSL Sprite_SpawnDynamically : BPL .place
.full
  PLY : PLX : RTL
.place
  LDA.w SprFloor,X : STA.w SprFloor,Y
  LDA.w SprXH,X : AND.b #$FE : STA.w SprXH,Y
  LDA.w SprYH,X : AND.b #$FE : STA.w SprYH,Y
  PLX ; position-table byte offset; the parent slot remains on the stack
  LDA.l .x,X : STA.w SprX,Y
  LDA.l .y,X : STA.w SprY,Y
  LDA.w SprYH,Y : ORA.l .y+1,X : STA.w SprYH,Y
  LDA.w SprHitbox,Y : ORA.b #$20 : STA.w SprHitbox,Y
  PLX : RTL
.x
  dw 212,122
.y
  dw 386,250

assert pc() <= $73E000, "Dodongo chamber crossed into D3 prison"
org $0287E1 ; @hook module=Sprites name=DodongoChamberCamera kind=jsl target=KD_CameraGateway protected_size=4
assert read4($0287E1) == $00F56722
  JSL KD_CameraGateway
org $008220 ; @hook module=Sprites name=DodongoWakeHdma kind=jsl target=KD_SetHdma protected_size=5 expected_m=8
assert read4($008220) == $0C8D9BA5 && read1($008224) == $42
  JSL KD_SetHdma : NOP
org $0082C2 ; @hook module=Sprites name=DodongoWakeHdmaLag kind=jsl target=KD_SetHdma protected_size=5 expected_m=8
assert read4($0082C2) == $0C8D9BA5 && read1($0082C6) == $42
  JSL KD_SetHdma : NOP
org $098C21 ; @hook module=Sprites name=DodongoPrizeLanding kind=jml target=KD_PrizeLanding protected_size=5 expected_m=8 expected_x=8
assert read4($098C21) == $C9040CAD && read1($098C25) == $14
  JML KD_PrizeLanding : NOP
pullpc

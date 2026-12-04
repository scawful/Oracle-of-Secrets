; Four Swords Tail in the D2 gallery. The placed $91 outside $005E is vanilla.
; Entry from a bank-$1E JSR, M/X=8, DB=$1E. Return through its original RTS.
pushpc
!tailRoomRoster = $090000|read2(($090000|read2($09C298))+($5E*2))
!tailRoomHeader = (read1($01B5E7)<<16)|read2(read3($01B5DD)+($5E*2))
; Older editables still have two knights and an ungated chest. Only install
; these room-specific hooks once the single actor and chest tag are present.
if read3(!tailRoomRoster+1) == $91120A && read1(!tailRoomRoster+4) == $FF && read1(!tailRoomHeader+5) == $32
org $1EAAA7 ; @hook module=Sprites name=TailGalleryDispatch kind=jml target=TailGallery
  assert read3($1EAAA7) == $0D80BD && read2($1EAAAA) == $06D0
  JML TailGallery
  NOP
assert pc() == $1EAAAC

; LinkOAM reaches this comparison only for a nonzero $4D other than 1.
org $0DA319 ; @hook module=Sprites name=TailGalleryJumpOrder kind=jml target=TailGallery_JumpOrder expected_m=8 expected_x=8
  assert read4($0DA319) == $44D004C9, "Expected CMP #4 / BNE $A361"
  JML TailGallery_JumpOrder
assert pc() == $0DA31D
endif

org $FFF060 ; @manifest-org-bank=$FF
TailGallery:
  LDA.b $1B : BEQ .vanilla
  REP #$20 : LDA.b $A0 : CMP.w #$005E : SEP #$20 : BEQ .gallery
.vanilla
  LDA.w SprAction,X : BNE .dropped
  JML $1EAAAC
.dropped
  JML $1EAAB2
.gallery
  LDA.w $0403 : AND.b #$01 : BEQ .present
  STZ.w SprState,X : BRA .done
.present
  LDA.b $11 : ORA.w $0FC1 : BNE .visual
  LDA.b $10 : CMP.b #$07 : BNE .visual
  LDA.w SprMiscF,X : BNE .started
  JSR TailInit
.started
  LDA.w $0412 : CMP.b #$0C : BCC .ready
  CMP.b #$10 : BCS .ready
  LDA.b $16 : ORA.b $14 : BNE .done
  PHX : JSL $00DEFF : PLX
  BRA .done
.ready
  JSR TailThink
.visual
  LDA.w SprState,X : BEQ .done
  LDA.w SprMiscF,X : BEQ .done
  JSR TailDraw
.done
  JML $1EAB26

; SprAction, SprTimerA, SprMiscC/E/G and SprHealth belong to the original
; Moldorm movement routine. SprMiscF is the gallery lifecycle.
TailInit:
  LDA.b #1 : STA.w SprMiscF,X : STA.w SprBump,X
  LDA.b #3 : STA.w SprMiscA,X : STA.w SprHealth,X
  STZ.w SprAction,X : STZ.w SprMiscG,X : STZ.w SprDelay,X
  LDA.b #8 : STA.w SprMiscC,X            ; west
  LDA.b #24 : STA.w SprTimerA,X
  LDA.b #$AF : STA.w SprY,X
  STZ.w $0F70,X
  LDA.b #$0F : STA.w SprNbrOAM,X       ; Moldorm tile collision flags
  STZ.w $0F60,X
  JSL $1DD6D1                         ; SpritePrep_Moldorm, seed position history
  ; The west-facing worm is already extended when the room fades in.
  LDA.w SprXH,X : XBA : LDA.w SprX,X : REP #$20 : STA.b $04 : SEP #$20
  PHX : LDX.b #0
.seed
  LDA.b #8 : STA.l $7FFC40,X
  TXA : EOR.b #$FF : INC : AND.b #63 : STA.b $00 : STZ.b $01
  REP #$20 : LDA.b $00 : LSR : CLC : ADC.b $00 : CLC : ADC.b $04
  SEP #$20 : STA.l $7FFC00,X : XBA : STA.l $7FFC80,X
  INX : CPX.b #64 : BNE .seed
  REP #$30 : LDX.w #$07FE
.copy
  LDA.l TailTiles,X : STA.l $7F1800,X : DEX : DEX : BPL .copy
  SEP #$30 : PLX
  JSR TailNormalColors
  LDA.b #$FF : STA.l LASTSPRSET3
  LDA.b #$0C : STA.w $0412
  RTS

TailThink:
  LDA.w SprMiscF,X : CMP.b #3 : BEQ .flash
  CMP.b #4 : BNE + : JMP .death : +
  CMP.b #1 : BNE .move
  REP #$20 : LDA.b $22 : AND.w #$01FF : CMP.w #190 : SEP #$20 : BCS +
  RTS
+
  INC.w SprMiscF,X
.move
  LDA.b #7 : LDY.w SprHealth,X : CPY.b #3 : BCS +
  LDA.b #3
+ AND.b $1A : BNE +
  LDA.b #$31 : JSL Sound_SetSfx3PanLong ; original Moldorm shuffle
+ ; Save the heading that produces this step. The native routine selects
  ; the next heading after it has moved and tested the room's real tiles.
  LDA.w SprMiscC,X : PHA
  JSR TailMoldormStep
  INC.w SprDelay,X
  LDA.w SprX,X : STA.b $04 : LDA.w SprXH,X : STA.b $05
  LDA.w SprY,X : STA.b $06 : LDA.w SprYH,X : STA.b $07
  PLA : STA.b $08
  PHX : LDA.w SprDelay,X : AND.b #63 : TAX
  LDA.b $04 : STA.l $7FFC00,X : LDA.b $05 : STA.l $7FFC80,X
  LDA.b $06 : STA.l $7FFD00,X : LDA.b $07 : STA.l $7FFD80,X
  LDA.b $08 : STA.l $7FFC40,X : PLX
  JSR TailContact
  JMP TailSword
.flash
  LDA.w SprTimerB,X : BNE .done
  JSR TailNormalColors
  LDA.w SprMiscA,X : BEQ .startDeath
  ; Carry the existing heading out of the hit, then let Moldorm steer
  ; its own return. A shorter worm gives Link less time before it turns.
  LDY.b #16 : CMP.b #2 : BCS +
  LDY.b #8
+ TYA : STA.w SprTimerA,X
  STZ.w SprAction,X
  LDA.b #2 : STA.w SprMiscG,X            ; next vanilla Move selects Charge
  STA.w SprMiscF,X
.done
  RTS
.startDeath
  LDA.b #4 : STA.w SprMiscF,X
  LDA.b #27 : STA.w SprTimerB,X
  LDA.b #$21 : STA.w $012E
  LDA.b #2 : BRA .poof
.death
  LDA.w SprTimerB,X : BEQ .clear
  CMP.b #18 : BEQ .link
  CMP.b #9 : BNE .done
  LDA.b #0 : BRA .poof
.link
  LDA.b #1
.poof
  JSR TailSample
  LDA.w SprX,X : PHA : LDA.w SprXH,X : PHA
  LDA.w SprY,X : PHA : LDA.w SprYH,X : PHA
  LDA.b $04 : STA.w SprX,X : LDA.b $05 : STA.w SprXH,X
  LDA.b $06 : STA.w SprY,X : LDA.b $07 : STA.w SprYH,X
  JSL Sprite_SpawnPoofGarnish
  PLA : STA.w SprYH,X : PLA : STA.w SprY,X
  PLA : STA.w SprXH,X : PLA : STA.w SprX,X
  RTS
.clear
  STZ.w SprState,X
  RTS

; Enter vanilla Sprite_09_Moldorm immediately before speed selection. Its
; Move/Turn/Charge and tile rebound return with RTS in bank $1D. Return
; through the existing RTL at the end of SpritePrep_Moldorm.
assert read1($1DD6F5) == $6B && read3($1DD7BF) == $0DE0BC
assert read3($1DD7DA) == $E94B20 && read3($1DD7F1) == $0D80BD
TailMoldormStep:
  PHB : LDA.b #$1D : PHA : PLB
  PHK : PEA.w .return-1 : PEA.w $D6F4 : JML $1DD7BF
.return
  PLB : RTS

; A = part number, 0=head. Return its world centre in $04..07 and its
; eight-way pose index (word offset) in A. The high half of the X-low ring
; holds headings. This single-worm room uses 64 of the vanilla 128 samples.
TailSample:
  PHX : TAY
  LDA.w SprHealth,X : CMP.b #3 : BCS +
  TYA : CLC : ADC.b #5 : TAY
+ LDA.w SprDelay,X : TYX : SEC : SBC.l .lag,X : AND.b #63 : TAX
  LDA.l $7FFC00,X : STA.b $04 : LDA.l $7FFC80,X : STA.b $05
  LDA.l $7FFD00,X : STA.b $06 : LDA.l $7FFD80,X : STA.b $07
  ; Vanilla's head spans -8..23 around the sprite origin. Centre the
  ; smaller donor pose and its sword/contact checks on that same point.
  REP #$20 : LDA.b $04 : CLC : ADC.w #8 : STA.b $04
  LDA.b $06 : CLC : ADC.w #8 : STA.b $06 : SEP #$20
  LDA.l $7FFC40,X : INC : AND.b #$0E : PLX : RTS
.lag
  db 0,7,14,21,28, 0,5,10,15,20

TailContact:
  LDA.b $46 : ORA.w $037B : BNE .done
  LDA.b $24 : BEQ + : CMP.b #$F0 : BCC .done
+ STZ.w SprMiscD,X
.part
  LDA.w SprMiscD,X : JSR TailSample
  REP #$20 : LDA.b $22 : SEC : SBC.b $04 : CLC : ADC.w #13 : CMP.w #20 : BCS .miss
  LDA.b $20 : SEC : SBC.b $06 : CLC : ADC.w #12 : CMP.w #18
.miss
  SEP #$20 : BCC .hit
  INC.w SprMiscD,X : LDA.w SprMiscA,X : CMP.w SprMiscD,X : BCS .part
.done
  RTS
.hit
  JSL Sprite_AttemptDamageToPlayerPlusRecoil
  RTS

TailSword:
  LDA.w SprTimerC,X : BNE .done
  LDA.b $3C : BEQ .done : CMP.b #9 : BCS .done
  LDA.b $24 : BEQ + : CMP.b #$F0 : BCC .done
+ JSL $06F57E
  LDA.b $08 : CMP.b #$80 : BEQ .done
  LDA.w SprMiscA,X : INC : JSR TailSample
  REP #$20 : LDA.b $04 : SEC : SBC.w #7 : STA.b $04
  LDA.b $06 : SEC : SBC.w #7 : STA.b $06 : SEP #$20
  LDA.b $05 : STA.b $0A : LDA.b $07 : STA.b $0B
  LDA.b $06 : STA.b $05 : LDA.b #14 : STA.b $06 : STA.b $07
  JSL CheckIfHitBoxesOverlap : BCC .done
  LDA.b #8 : STA.w $012E
  DEC.w SprMiscA,X
  LDA.w SprMiscA,X : CMP.b #1 : BNE +
  LDA.b #2 : STA.w SprHealth,X          ; vanilla frenzy velocity table
+ LDA.b #3 : STA.w SprMiscF,X
  LDA.b #10 : STA.w SprTimerB,X
  LDA.b #26 : STA.w SprTimerC,X
  JMP TailFlashColors
.done
  RTS
TailFlashColors:
  REP #$20 : LDA.w #TailFlashPalette : BRA TailSetColors
TailNormalColors:
  REP #$20 : LDA.w #TailPalette+2
TailSetColors:
  STA.b $00 : SEP #$20
  LDA.b #bank(TailPalette) : STA.b $02
  PHX : REP #$30 : LDY.w #28 : TYX
.color
  LDA.b [$00],Y : STA.l $7EC6C2,X
  DEY : DEY : DEX : DEX : BPL .color
  SEP #$30 : PLX : INC.b $15
  RTS
TailFlashPalette:
  ; Warm ivory highlight with a dark plum outline to keep the head readable.
  dw $28C8,$49CF,$5635,$5A77,$421F,$6B1A,$4A7F,$537F
  dw $5ADF,$737D,$639F,$631F,$739F,$73DF,$7FFF

TailDraw:
  LDA.b #96 ; 24 small OBJ tiles at full length
  JSL OAM_AllocateFromRegionA
  STZ.b $0F                           ; byte index into the allocated OAM
  LDA.w SprMiscA,X : BNE + : LDA.b #1
+ INC : STA.w SprMiscD,X              ; farthest part is the gold crescent
  LDA.w SprMiscF,X : CMP.b #4 : BNE .head
  LDA.w SprTimerB,X : CMP.b #10 : BCC .done
  CMP.b #19 : LDA.b #0 : ADC.b #0 : STA.w SprMiscD,X
.head
  LDA.b #0 : JSR TailSample
  PHX : TAX : REP #$20 : LDA.l TailHeadPoses,X : PLX : JSR TailPart
  LDA.w SprMiscD,X : BEQ .done
  LDA.w SprMiscF,X : CMP.b #4 : BEQ .links
  LDA.w SprMiscD,X : JSR TailSample
  PHX : TAX : REP #$20 : LDA.l TailGoldPoses,X : PLX : JSR TailPart
  DEC.w SprMiscD,X
.links
  LDA.w SprMiscD,X : JSR TailSample
  PHX : TAX : REP #$20 : LDA.l TailLinkPoses,X : PLX : JSR TailPart
  DEC.w SprMiscD,X : BNE .links
.done
  RTS

; A16 points to a direction pose; X8 remains the actor slot. Use 8x8 OBJ
; tiles so the complete set of unscaled donor views fits in one VRAM slot.
TailPart:
  STA.b $0A : LDA.b $04 : SEC : SBC.b $E2 : STA.b $00
  LDA.b $06 : SEC : SBC.b $E8 : STA.b $02 : SEP #$20
  LDA.b #bank(TailHeadPoses) : STA.b $0C
  LDY.b #0 : LDA.b [$0A],Y : STA.b $09
.tile
  INY : LDA.b [$0A],Y : JSR TailSigned : CLC : ADC.b $00 : STA.b $04
  SEP #$20 : INY : LDA.b [$0A],Y : JSR TailSigned : CLC : ADC.b $02 : STA.b $06
  SEP #$20 : INY : LDA.b [$0A],Y : STA.b $08
  INY : LDA.b [$0A],Y : PHY : PHA : LDY.b $0F
  LDA.b $04 : STA.b ($90),Y : INY
  LDA.b $07 : BEQ + : LDA.b #$F0 : BRA .y
+ LDA.b $06
.y
  STA.b ($90),Y : INY : LDA.b $08 : STA.b ($90),Y : INY : PLA : STA.b ($90),Y
  INY : STY.b $0F : DEY : TYA : LSR #2 : TAY
  LDA.b $05 : AND.b #1 : STA.b ($92),Y
  PLY : DEC.b $09 : BNE .tile
  RTS
TailSigned:
  REP #$20 : AND.w #$00FF : CMP.w #$0080 : BCC + : ORA.w #$FF00
+ RTS

incsrc "Data/graphics/tail/poses.asm"
TailTiles: incbin "Data/graphics/tail/tail.4bpp"
TailPalette: incbin "Data/graphics/tail/tail.pal"

; M/X=8, DBR=$0D. Preserve LinkOAM's selected pose (Y). For the live
; gallery worm, finish drawing the native pose, shadow and visibility first,
; then move only Link's two body tiles ahead of the worm's 24 OBJ entries.
TailGallery_JumpOrder:
  CMP.b #4 : BNE + : JML $0DA31D      ; vanilla swimming pose
+ CMP.b #2 : BNE .normal              ; Feather/ledge-hop substate
  LDA.b $11 : BNE .normal             ; stairs use a different stack layout
  LDA.b $1B : BEQ .normal
  REP #$20 : LDA.b $A0 : CMP.w #$005E : SEP #$20 : BNE .normal
  LDA.b $24 : BEQ .normal : CMP.b #$F0 : BCS .normal
  PHX : LDX.b #15
.find
  LDA.w SprType,X : CMP.b #$91 : BNE .next
  LDA.w SprState,X : CMP.b #9 : BEQ .jump
.next
  DEX : BPL .find
  PLX
.normal
  JML $0DA361
.jump
  PLX : JSL .draw_pose
  ; Leave an already-full foreground region to the actors that reserved it.
  REP #$20 : LDA.w $0FE4 : CMP.w #$0029 : SEP #$20 : BCS .done
  LDA.b #8 : JSL OAM_AllocateFromRegionC
  REP #$30 : LDX.b $72
  LDA.w $A114,X : STA.b $74           ; ElfBufferOffsets for this layout
  LDA.b $04 : AND.w #$00FF : TAY
  LDA.b ($74),Y : AND.w #$00FF : CLC : ADC.w $0352 : TAX
  LDY.w #0
.copy
  LDA.w $0800,X : STA.b ($90),Y : INY #2
  LDA.w $0802,X : STA.b ($90),Y : INY #2
  SEP #$20 : LDA.b #$F0 : STA.w $0801,X : REP #$20
  INX #4 : CPY.w #8 : BCC .copy
  TXA : SEC : SBC.w #8 : LSR #2 : TAX
  LDY.w #0 : LDA.w $0A20,X : STA.b ($92),Y ; both size and high-X entries
  SEP #$30
.done
  PLB : RTL                           ; finish LinkOAM_Main
.draw_pose
  PHB : JML $0DA361                   ; native PLB/RTL returns to .jump with DBR=$0D
assert pc() <= $FFFFFF
pullpc

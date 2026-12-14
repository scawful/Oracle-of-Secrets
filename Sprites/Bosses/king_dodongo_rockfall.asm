; C8 encounter hazards. Every entry keeps the parent's low-WRAM-mirrored DBR.
KD_ImpactCooldown = $7EDE1A
KD_ImpactBank = $7EDE1B ; 0 south, 2 west (word table offset)
KD_Stomp = $7EDE1C      ; 0 glancing wall strike, 1 deliberate ground pound
!KD_MaxBeetles = 2

pushpc
org $74A800 ; @manifest-org-bank=$74
assert AbyssGbcNpc_DataEnd <= $74A800
assert read4($74A800) == 0 && read4($74AFFC) == 0

; Count dying beetles until their OAM poof expires. Leave three empty sprite
; slots after a summon for rockfall, the fireball and native prize handling.
KD_BeetleRoom:
  STZ.b $00 : STZ.b $01 : LDY.b #15
.scan
  LDA.w SprState,Y : BNE .occupied
  INC.b $01 : BRA .next
.occupied
  LDA.w SprType,Y : CMP.b #$26 : BNE .next
  INC.b $00
.next
  DEY : BPL .scan
  LDA.b $00 : CMP.b #!KD_MaxBeetles : BCS .full
  LDA.b $01 : CMP.b #4 : RTL
.full
  CLC : RTL

; Half the slots per tick. Signed world differences include the screen seam.
KD_Stampede:
  LDA.w SprXH,X : XBA : LDA.w SprX,X : REP #$20 : STA.b $00 : SEP #$20
  LDA.w SprYH,X : XBA : LDA.w SprY,X : REP #$20 : STA.b $02 : SEP #$20
  LDA.b $1A : AND.b #1 : ORA.b #14 : TAY
.scan
  LDA.w SprState,Y : CMP.b #9 : BNE .next
  LDA.w SprType,Y : CMP.b #$26 : BNE .next
  LDA.w SprFloor,Y : CMP.w SprFloor,X : BNE .next
  LDA.w SprXH,Y : XBA : LDA.w SprX,Y
  REP #$20 : SEC : SBC.b $00 : CLC : ADC.w #27 : CMP.w #55 : SEP #$20 : BCS .next
  LDA.w SprYH,Y : XBA : LDA.w SprY,Y
  REP #$20 : SEC : SBC.b $02 : CLC : ADC.w #20 : CMP.w #41 : SEP #$20 : BCS .next
  ; Same small smoke dispatch as Sprite_KillFriends, only for a contacted beetle.
  LDA.b #6 : STA.w SprState,Y
  LDA.b #9 : STA.w SprTimerA,Y
  LDA.b #3 : STA.w SprNbrOAM,Y
  LDA.b #0 : STA.w SprGfxProps,Y : STA.w SprPrize,Y
  LDA.b #$1F : STA.w $012E
.next
  DEY : DEY : BPL .scan
  LDA.l KD_ImpactCooldown : BNE .miss
  ; His shell reaches the inner face of the buttress as he passes its nose.
  LDA.w !KD_RingDir,X : CMP.b #2 : BEQ .south : CMP.b #1 : BNE .miss
  REP #$20 : LDA.b $00 : AND.w #$01FF : CMP.w #145 : SEP #$20 : BCS .miss
  REP #$20 : LDA.b $02 : AND.w #$01FF : SEC : SBC.w #254 : CMP.w #10 : SEP #$20 : BCS .miss
  LDY.b #2 : BRA .impact
.south
  REP #$20 : LDA.b $02 : AND.w #$01FF : CMP.w #386 : SEP #$20 : BCC .miss
  REP #$20 : LDA.b $00 : AND.w #$01FF : SEC : SBC.w #164 : CMP.w #10 : SEP #$20 : BCS .miss
  LDY.b #0
.impact
  LDA.b #0 : JSR KD_BeginImpact : SEC : RTL
.miss
  CLC : RTL

; After the introductory attacks, react during the walk. A runner directly
; ahead can provoke an early charge. Hiding by a buttress after the dive
; invites a stomp aimed at that shoulder. Both attacks retain their full tell.
KD_ReadRunner:
  JSR KD_HammerRubble
  LDA.l KD_ImpactCooldown : BEQ + : DEC : STA.l KD_ImpactCooldown : +
  LDA.w SprAction,X : BEQ + : RTL : +
  LDA.w SprMiscG,X : CMP.b #2 : BCS + : RTL : +
  LDA.w SprDelay,X : AND.b #7 : BEQ + : RTL : +
  LDA.l KD_Race : CMP.b #2 : BCC .check_charge
  LDA.l KD_ImpactCooldown : BNE .check_charge
  JSR KD_FindRubble : BCS .check_charge
  REP #$20 : LDA.b $22 : AND.w #$01FF : STA.b $04
  LDA.b $20 : AND.w #$01FF : STA.b $06
  SEC : SBC.w #372 : CMP.w #43 : BCS .west
  LDA.b $04 : SEC : SBC.w #112 : CMP.w #92 : BCS .west
  SEP #$20 : LDY.b #0 : BRA .stomp
.west
  LDA.b $04 : SEC : SBC.w #91 : CMP.w #55 : BCS .not_here
  LDA.b $06 : SEC : SBC.w #200 : CMP.w #98 : BCS .not_here
  SEP #$20 : LDY.b #2
.stomp
  LDA.b #1 : JSR KD_BeginImpact : RTL
.not_here
  SEP #$20
.check_charge
  LDA.w SprTimerA,X : CMP.b #12 : BCC .done
  LDA.w SprXH,X : XBA : LDA.w SprX,X : REP #$20
  STA.b $00 : LDA.b $22 : SEC : SBC.b $00 : STA.b $04
  SEP #$20 : LDA.w SprYH,X : XBA : LDA.w SprY,X : REP #$20
  STA.b $02 : LDA.b $20 : SEC : SBC.b $02 : STA.b $08
  SEP #$20 : JSL KD_ClearChargeLane : BCC .done
  LDY.w !KD_RingDir,X : CPY.b #2 : REP #$20 : LDA.b $08 : BCC +
  LDA.b $04
+ CPY.b #1 : BEQ .reverse : CPY.b #2 : BNE .ahead
.reverse
  EOR.w #$FFFF : INC
.ahead
  DEC : CMP.w #96 : SEP #$20 : BCS .done
  LDA.b #1 : STA.w SprTimerA,X
.done
  RTL

KD_BeginImpact:
  STA.l KD_Stomp : TYA : STA.l KD_ImpactBank
  LDA.b #10 : STA.w SprAction,X
  LDA.b #38 : STA.w SprTimerA,X
  LDA.b #$C0 : STA.l KD_ImpactCooldown
  STZ.w SprXSpeed,X : STZ.w SprYSpeed,X
  LDA.b #$21 : JSL Sound_SetSfx2PanLong
  LDA.l KD_Stomp : BEQ .done
  JSR KD_DropRubble ; mark the targeted shoulder as he starts the hop
.done
  RTS

; Only OAM moves during the lean or hop. The patrol stays on dry ground.
KD_ImpactPose:
  LDA.w SprTimerA,X : SEC : SBC.b #20 : BCC .done
  LSR : TAY : LDA.l KD_Stomp : BNE .hop
  TYA : EOR.b #$FF : CLC : ADC.b #10 : REP #$20 : AND.w #$00FF : STA.b $0C
  SEP #$20 : LDA.l KD_ImpactBank : BEQ .south
  REP #$20 : LDA.b $00 : SEC : SBC.b $0C : STA.b $00 : BRA .finish
.south
  REP #$20 : LDA.b $02 : CLC : ADC.b $0C : STA.b $02 : BRA .finish
.hop
  PHX : TYX : LDA.l .rise,X : PLX : REP #$20 : AND.w #$FF : STA.b $0C
  LDA.b $02 : SEC : SBC.b $0C : STA.b $02
.finish
  SEP #$20
.done
  RTL
.rise
  db 0,4,8,11,12,12,11,8,4,0

KD_ImpactTick:
  LDA.w SprTimerA,X : CMP.b #20 : BNE .quake
  LDA.b #$0C : JSL Sound_SetSfx2PanLong
  JSR KD_DropRubble
  LDA.l KD_ImpactBank : BEQ .west_help
  JSL KD_CallSouthBeetle : BRA .quake
.west_help
  JSL KD_CallWestBeetle
.quake
  LDA.w SprTimerA,X : CMP.b #21 : BCS .done
  CMP.b #7 : BCC .recover : BEQ .settle
  PHX : REP #$20 : AND.w #1 : ASL : TAX
  LDA.l $01C965,X : STA.w $011C : SEP #$20 : PLX : RTL
.settle
  STZ.w $011C : STZ.w $011D
.recover
  LDA.w SprTimerA,X : BNE .done
  LDA.l KD_Stomp : BNE .walk
  ; A missed charge gives a short opening; a normal head-on clash is longer.
  LDA.w !KD_RingDir,X : STA.l KD_JawDir
  LDA.b #3 : STA.w SprAction,X : STA.w SprMiscB,X
  LDA.b #56 : STA.w SprTimerA,X : RTL
.walk
  STZ.w SprAction,X : LDA.b #40 : STA.w SprTimerA,X
.done
  RTL

KD_FindRubble:
  LDY.b #15
.scan
  LDA.w SprState,Y : BEQ .next
  LDA.w SprType,Y : CMP.b #$B7 : BNE .next
  LDA.w SprSubtype,Y : CMP.b #!KD_ARENA_RUBBLE : BEQ .found
.next
  DEY : BPL .scan : CLC : RTS
.found
  SEC : RTS

KD_RemoveRubble:
  JSR KD_FindRubble : BCC .done
  LDA.b #0 : STA.w SprState,Y
.done
  RTL

KD_DropRubble:
  JSR KD_FindRubble : BCS .done
  LDA.b #$B7 : JSL Sprite_SpawnDynamically : BMI .done
  LDA.w SprFloor,X : STA.w SprFloor,Y
  LDA.w SprXH,X : AND.b #$FE : STA.w SprXH,Y
  LDA.w SprYH,X : AND.b #$FE : STA.w SprYH,Y
  PHX : LDA.l KD_ImpactBank : TAX
  LDA.l .x,X : STA.w SprX,Y
  LDA.l .y,X : STA.w SprY,Y
  LDA.w SprYH,Y : ORA.l .y+1,X : STA.w SprYH,Y : PLX
  LDA.b #!KD_ARENA_RUBBLE : STA.w SprSubtype,Y
  LDA.b #56 : STA.w SprHeight,Y
  LDA.l KD_Stomp : BEQ .wall_timer
  LDA.b #50 : BRA .set_timer ; extra warning during the deliberate windup
.wall_timer
  LDA.b #32
.set_timer
  STA.w SprTimerA,Y ; fall during the final sixteen frames
  LDA.w SprDefl,Y : AND.b #$BF : STA.w SprDefl,Y
  LDA.b #$62 : STA.w SprHitbox,Y ; persist, 16x16 barrier
  LDA.b #$83 : STA.w SprNbrOAM,Y  ; two stones, a chip and the landing shadow
.done
  RTS
.x
  dw 124,121
.y
  dw 391,211

KD_RubbleEntry:
  LDA.b $1B : BEQ .ordinary : REP #$20 : LDA.b $A0 : CMP.w #$00C8 : SEP #$20 : BEQ .chamber
.ordinary
  JML Sprite_DungeonWeb_Long_normal
.chamber
  PHB : LDA.b #0 : PHA : PLB
  JSL Sprite_CheckActive : BCC .draw
  LDA.w SprHeight,X : BEQ .landed
  LDA.w SprTimerA,X : CMP.b #16 : BCS .draw
  LDA.w SprHeight,X : SEC : SBC.b #4 : STA.w SprHeight,X : BNE .draw
  LDA.b #$21 : JSL Sound_SetSfx2PanLong
.landed
  LDA.w SprFloor,X : CMP.b $EE : BNE .draw
  JSL Sprite_PlayerCantPassThrough
.draw
  JSL Sprite_PrepOamCoord : BCC + : PLB : RTL : +
  ; SprNbrOAM reserves four objects. The fourth is the grounding shadow.
  JSL Sprite_OAM_AllocateDeferToPlayer
  LDA.w SprHeight,X : BEQ .pile
  PHY : LDY.b #12
  LDA.b $00 : STA ($90),Y : INY
  LDA.w SprHeight,X : REP #$20 : AND.w #$00FF : CLC : ADC.b $02
  CLC : ADC.w #7 : CMP.w #224 : SEP #$20 : BCC + : LDA.b #$F0 : +
  STA ($90),Y : INY
  LDA.b #$6C : STA ($90),Y : INY : LDA.b #$20 : STA ($90),Y
  LDY.b #3 : LDA.b $01 : AND.b #1 : STA ($92),Y : PLY
.pile
  PHX : LDX.b #0
.one
  TXA : ASL : TAY
  REP #$20 : LDA.b $00 : CLC : ADC.l .dx,X : STA.b $04 : SEP #$20
  LDA.b $04 : STA ($90),Y : INY
  REP #$20 : LDA.b $02 : CLC : ADC.l .dy,X : STA.b $06 : CLC : ADC.w #16 : CMP.w #256 : SEP #$20
  LDA.b $06 : BCC + : LDA.b #$F0 : +
  STA ($90),Y : INY
  LDA.b #$4E : STA ($90),Y : INY : LDA.b #$30 : STA ($90),Y
  LDA.b $05 : AND.b #1 : ORA.l .size,X : PHA : TXA : LSR : TAY : PLA : STA ($92),Y
  INX : INX : CPX.b #6 : BCC .one
  PLX
.exit
  PLB : RTL
.dx
  dw -4,4,10
.dy
  dw 3,-2,8
.size
  dw 2,2,0

KD_StrikeRubble:
  LDA.b $1B : BEQ .other
  REP #$20 : LDA.b $A0 : CMP.w #$00C8 : SEP #$20 : BNE .other
  LDA.w SprSubtype,Y : CMP.b #!KD_ARENA_RUBBLE : BNE .other
  LDA.w SprHeight,Y : BNE .handled
if !DISABLE_MASKS == 0
  LDA.l Goron_RollState : CMP.b #3 : BEQ .break
  CMP.b #0 : BNE .handled
  LDA.l Goron_PunchTimer : CMP.b #4 : BCC .handled : CMP.b #8 : BCS .handled
.break
  JSR KD_BreakPile
endif
.handled
  SEC : RTL
.other
  CLC : RTL

; Native thrown-stone breakup at pile slot Y, no encounter persistence.
KD_BreakPile:
  LDA.b #$EC : STA.w SprType,Y
  LDA.b #1 : STA.w SprMiscB,Y
  LDA.b #$0C : STA.w $0F50,Y
  LDA.b #$1F : STA.w SprTimerA,Y : STA.w $012E
  LDA.b #6 : STA.w SprState,Y
  RTS

; The Hammer is the Goron's equal on a landed pile. Same swing test as the
; vanilla Helmasaur mask check ($1E:8385): $0301 & $0A while Link's action box
; overlaps the pile. X = boss slot is preserved, Y and flags are scratch.
KD_HammerRubble:
  LDA.w $0301 : AND.b #$0A : BEQ .done
  LDA.b $44 : CMP.b #$80 : BEQ .done
  JSR KD_FindRubble : BCC .done
  LDA.w SprHeight,Y : BNE .done
  LDA.w SprFloor,Y : CMP.b $EE : BNE .done
  PHX : PHY : TYX
  JSL $06F57E ; SetupActionHitbox_long (Link's hammer box)
  JSL Sprite_SetupHitBoxLong
  JSL CheckIfHitBoxesOverlap
  PLY : PLX
  BCC .done
  JSR KD_BreakPile
.done
  RTS

assert pc() <= $74B000, "Dodongo rockfall overlaps Maple event"
pullpc

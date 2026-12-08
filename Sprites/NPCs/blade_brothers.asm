!SPRID              = Sprite_BladeBrother
!NbrTiles           = 07  ; four columns by two rows
!Harmless           = 01
!HVelocity          = 00
!Health             = 00
!Damage             = 00
!DeathAnimation     = 01
!ImperviousAll      = 01
!SmallShadow        = 00
!Shadow             = 00
!Palette            = 04  ; Universal LW SP4
!Hitbox             = 03
!Persist            = 01  ; offscreen on large village maps
!Statis             = 00
!CollisionLayer     = 00
!CanFall            = 00
!DeflectArrow       = 00
!WaterSprite        = 00
!Blockable          = 00
!Prize              = 00
!Sound              = 00
!Interaction        = 00
!Statue             = 00
!DeflectProjectiles = 00
!ImpervSwordHammer  = 01
!ImperviousArrow    = 01
!Boss               = 00

%Set_Sprite_Properties(Blade_Prep, Blade_Main)

!BLADE_BROTHERS_NMI = 1
; Three bytes between the Puffstool cache and Slot1_LaneIndCache.
Blade_Pending = $7F5ABD ; requested pose + 1, or zero
Blade_Resident = $7F5ABE ; acknowledged pose + 1
Blade_Cursor = $7F5ABF ; next character offset within a partially uploaded pose
assert Puffstool_LastInd < Blade_Pending && Blade_Cursor < $7F5AC0

pushpc
org $6BF200 ; @manifest-org-bank=$6B
Blade_WaveChr: incbin "Data/graphics/npcs/blade_brothers/waveblade.4bpp"
; Publish the four outer tile numbers to this frame's OAM before its native DMA.
; X=16, M=8. The middle cells identify an entry emitted by Blade_Draw.
Blade_SyncRim:
{
  LDX.w #15
.find
  LDA.w SprState,X : BEQ .next
  LDA.w SprType,X : CMP.b #!SPRID : BEQ .found
.next
  DEX : BPL .find : RTL
.found
  LDA.w SprMiscC,X : REP #$20 : AND.w #$007F : ASL #2 : TAX : SEP #$20
  LDA.w $0806,X : CMP.b #$86 : BNE .done
  LDA.w $080A,X : CMP.b #$8A : BNE .done
  LDA.l Blade_Pending : CMP.b #10 : BEQ .wide : CMP.b #20 : BEQ .wide
  LDA.b #$84 : STA.w $0802,X : LDA.b #$8E : STA.w $080E,X
  LDA.b #$A4 : STA.w $0812,X : LDA.b #$AE : STA.w $081E,X : RTL
.wide
  LDA.b #$80 : STA.w $0802,X : LDA.b #$82 : STA.w $080E,X
  LDA.b #$A0 : STA.w $0812,X : LDA.b #$A8 : STA.w $081E,X
.done
  RTL
}
Blade_RimIds:
  incbin "Data/graphics/npcs/blade_brothers/swiftblade.rim"
  incbin "Data/graphics/npcs/blade_brothers/waveblade.rim"
assert pc() <= $6C0000
org $6DE300 ; @manifest-org-bank=$6D
Blade_SwiftChr: incbin "Data/graphics/npcs/blade_brothers/swiftblade.4bpp"
Blade_Poses:
  incbin "Data/graphics/npcs/blade_brothers/swiftblade.poses"
  incbin "Data/graphics/npcs/blade_brothers/waveblade.poses"

; A new placement is the normal overworld $87 entry. Each village selects
; its own donor row. A controller press can start another demonstration.
Blade_Prep:
{
  LDA.b $1B : BNE .remove
  LDA.b $8A : CMP.b #$23 : BEQ .swift
  CMP.b #$A0 : BNE .remove
  LDA.b #!Sub_Blade_Wave : BRA .setup
.swift
  LDA.b #!Sub_Blade_Swift
.setup
  STA.w SprSubtype,X
  STZ.w SprAction,X : STZ.w SprFrame,X : STZ.w SprMiscB,X
  STZ.w SprMiscG,X  ; has seen this trainer during this visit
  LDA.b #$00 : STA.l Blade_Pending : STA.l Blade_Resident : STA.l Blade_Cursor
  RTL
.remove
  STZ.w SprState,X : RTL
}

Blade_Main:
{
  PHB : PEA.w $0000 : PLB : PLB
  JSL Sprite_PrepOamCoord : BCC +
    PLB : RTL
  +
  JSL WaywardNpc_CalcScreenXY_Long
  REP #$20
  LDA.b $00 : CLC : ADC.w #32 : CMP.w #320 : BCC +
    SEP #$20 : PLB : RTL
  +
  LDA.b $02 : CLC : ADC.w #24 : CMP.w #272 : BCC +
    SEP #$20 : PLB : RTL
  +
  SEP #$20
  JSL Sprite_CheckActive : BCS + : BRL .draw : +
  JSL Sprite_BehaveAsBarrier
  LDA.w SprAction,X : CMP.b #2 : BEQ .demo
  DEC A : BEQ .watch
  LDA.b $1A : LSR #5 : AND.b #$01 : STA.w SprFrame,X
  JSR Blade_Talk : BRL .draw
.watch
  ; The greeting has closed and active overworld gameplay has resumed.
  LDA.b $10 : CMP.b #$09 : BEQ + : BRL .draw : +
  LDA.b $11 : BEQ + : BRL .draw : +
  JSR Blade_StartWatch
.demo
  LDA.w SprTimerD,X : BEQ .abort
  ; Enter each step from an acknowledged pose, even across a congested VBlank.
  LDA.w SprFrame,X : INC A : LDY.w SprSubtype,X : BEQ + : CLC : ADC.b #10 : +
  CMP.l Blade_Resident : BNE .draw
  LDA.w SprTimerA,X : BNE .draw
  LDY.w SprMiscB,X
  TYA : CMP.b #$08 : BCC .pose
  LDA.w SprSubtype,X : BEQ .finish
  TYA : CMP.b #$10 : BCS .finish
.pose
  LDA.b #$FF : STA.w SprTimerD,X        ; refresh demo watchdog per pose
  TYA : AND.b #$07 : CLC : ADC.b #$02 : STA.w SprFrame,X
  TYA : AND.b #$07 : BNE .spin_step
    LDA.b #$37 : STA.w $012E            ; spin charged SFX2
    LDA.b #$0A : BRA .set_pose_timer    ; brief wind-up hold
  .spin_step
  CMP.b #$02 : BNE .mid_step
    LDA.b #$23 : STA.w $012F            ; spin attack swoosh SFX3
  .mid_step
  CMP.b #$07 : BNE .fast_step
    LDA.b #$0A : BRA .set_pose_timer    ; hold follow-through stance
  .fast_step
    LDA.b #$05
  .set_pose_timer
  STA.w SprTimerA,X
  INC.w SprMiscB,X
  BRA .draw
.finish
  JSR Blade_Unlock
  JSR Blade_EndLesson
  BRA .idle
.abort
  JSR Blade_Unlock
.idle
  STZ.w SprAction,X : STZ.w SprFrame,X : STZ.w SprMiscB,X
.draw
  JSR Blade_Draw
.return
  PLB : RTL
}

Blade_Draw:
{
  ; The overworld loader can refresh OBJ sheets without recreating this slot.
  LDA.b $19 : BNE .reloading
  LDA.w $0412 : BEQ .request
  CMP.b #$10 : BCS .request
.reloading
  LDA.b #$00 : STA.l Blade_Pending : STA.l Blade_Resident : STA.l Blade_Cursor : RTS
.request
  LDA.w SprFrame,X : INC A
  LDY.w SprSubtype,X : BEQ +
    CLC : ADC.b #10
  +
  ; Once the first tile has landed, finish this pose before comparing the next.
  PHA : LDA.l Blade_Cursor : BNE .in_progress : PLA
  CMP.l Blade_Resident : BNE .queue
  LDA.b #$00 : STA.l Blade_Pending : BRA .ready
.in_progress
  PLA : BRA .check_resident
.queue
  STA.l Blade_Pending
.check_resident
  LDA.l Blade_Resident : BNE .ready : RTS
.ready
  JSL Sprite_OAM_AllocateDeferToPlayer
  REP #$20 : LDA.b $90 : LSR #2 : SEP #$20 : STA.w SprMiscC,X
  JSL WaywardNpc_CalcScreenXY_Long
  ; Waveblade circles east during his second sweep and steps back to his mark.
  LDA.w SprMiscB,X : CMP.b #9 : BCC .stationary
  SEC : SBC.b #9 : PHX : TAX : LDA.l .travel,X : PLX
  REP #$20 : AND.w #$00FF : CLC : ADC.b $00 : STA.b $00 : SEP #$20
.stationary
  LDA.w SprSubtype,X : STA.b $05
  STZ.b $04
  LDA.l Blade_Resident : CMP.b #10 : BEQ + : CMP.b #20 : BNE ++
  + LDA.b #16 : STA.b $04
  ++ LDA.b #$02 : STA.b $0C
  PHX : LDX.b #0 : LDY.b #0
.loop
  REP #$20
  LDA.b $00 : CLC : ADC.l .x,X : STA.b $08
  LDA.b $02 : CLC : ADC.l .y,X : STA.b $0A
  SEP #$20
  LDA.b $05 : BEQ .swift_row
  LDA.l .wave_palette,X : BRA .set_row
.swift_row
  LDA.l .palette,X
.set_row
  STA.b $0D
  PHX : TXA : CLC : ADC.b $04 : TAX : LDA.l .chr,X : PLX : STA.b $0E
  JSL WaywardNpc_EmitOam_Long
  INX #2 : CPX.b #16 : BCC .loop
  PLX
.done
  RTS
.x
  dw -24,-8,8,24,-24,-8,8,24
.y
  dw -19,-19,-19,-19,-3,-3,-3,-3
.chr
  dw $84,$86,$8A,$8E,$A4,$A6,$AA,$AE
  dw $80,$86,$8A,$82,$A0,$A6,$AA,$A8
.palette
  dw $23,$29,$29,$23,$23,$29,$29,$23
.wave_palette
  dw $2D,$2D,$2D,$2D,$2B,$2B,$2B,$2B
.travel
  db 3,6,9,12,12,9,6,3
}

; Update the actor's eight 16x16 OBJ cells, skipping every 8x8 character
; shared with the resident pose. The interrupted direct-page scratch is restored.
Blade_NmiUpload:
{
  LDA.b $1B : BNE .cancel
  LDA.b $10 : CMP.b #$09 : BNE .cancel
  LDA.b $11 : BNE .cancel
  LDA.b $19 : BNE .invalidate
  LDA.w $0412 : BEQ + : CMP.b #$10 : BCC .invalidate : +
  LDA.l Blade_Pending : DEC A : CMP.b #20 : BCS .cancel
  CMP.b #10 : BCS .wave
  LDA.b $8A : CMP.b #$23 : BNE .cancel
  REP #$20 : LDA.w #Blade_SwiftChr&$FFFF : BRA .source
.wave
  LDA.b $8A : CMP.b #$A0 : BNE .cancel
  REP #$20 : LDA.w #Blade_WaveChr&$FFFF
.source
  PHX : TAX : LDA.b $04 : PHA : LDA.b $06 : PHA : LDA.b $08 : PHA : STX.b $04 : SEP #$20
  BRA .upload
.cancel
  LDA.l Blade_Cursor : BEQ .clear_pending
.invalidate
  LDA.b #$00 : STA.l Blade_Resident
.clear_pending
  LDA.b #$00 : STA.l Blade_Pending : STA.l Blade_Cursor
  CLC : RTL
.upload
  PHY
  LDA.l Blade_Pending : CMP.b #11 : BCS +
    LDA.b #Blade_SwiftChr>>16 : BRA ++
  + LDA.b #Blade_WaveChr>>16
  ++ STA.w $4304
  LDA.b #$80 : STA.w $2115
  REP #$20
  LDA.w #$1801 : STA.w $4300
  LDA.l Blade_Pending : AND.w #$00FF : DEC A : ASL #5 : TAX
  LDA.l Blade_Resident : AND.w #$00FF : BEQ .unknown
  DEC A : ASL #5 : TAY : BRA .begin
.unknown
  LDY.w #640  ; sentinel row is outside both pose tables
.begin
  LDA.l Blade_Cursor : AND.w #$00FF : ASL : STA.b $06
  LSR : PHA : TXA : CLC : ADC 1,S : TAX
  TYA : CLC : ADC 1,S : TAY : PLA
  STZ.b $08
.loop
  LDA.b $06 : CMP.w #64 : BCC .ordinary
  SEC : SBC.w #64 : LSR : PHX : TAX : SEP #$20
  LDA.l Blade_Pending : CMP.b #11 : BCC + : REP #$20 : TXA : CLC : ADC.w #16 : TAX : SEP #$20 : +
  LDA.l Blade_RimIds,X : PLX : STA.b $08 : BRA .write
.ordinary
  SEP #$20
  LDA.l Blade_Poses,X : STA.b $08
  CPY.w #640 : BCS .write
  PHX : TYX : CMP.l Blade_Poses,X : BNE +
    PLX : BRA .next
  + PLX
.write
  REP #$20
  ; Reserve each changed tile individually (32 B DMA + loop/setup margin) for both
  ; initial load and pose transitions so 16-22 tile spin frames never overrun VBlank.
  LDA.w #80 : JSL NmiArbiter_TrySpend|$800000 : BCS .partial
  LDA.b $08 : AND.w #$00FF : ASL #5 : CLC : ADC.b $04 : STA.w $4302
  PHX : LDX.b $06 : LDA.l .dest,X : PLX : STA.w $2116
  LDA.w #32 : STA.w $4305
  SEP #$20 : LDA.b #$01 : STA.w $420B : STA.b $09
.next
  INX : INY
  REP #$20 : INC.b $06 : INC.b $06 : LDA.b $06 : CMP.w #64 : BCS +
  BRL .loop
  + LDA.l Blade_Resident : AND.w #$00FF : BNE .complete
  LDA.b $06 : CMP.w #96 : BCS .complete : BRL .loop
.complete
  SEP #$20
  JSL Blade_SyncRim|$800000
  LDA.l Blade_Pending : STA.l Blade_Resident
  LDA.b #0 : STA.l Blade_Pending : STA.l Blade_Cursor
  BRA .restore
.partial
  LDA.b $06 : LSR : SEP #$20 : STA.l Blade_Cursor
.restore
  LDA.b #$7E : STA.w $4304
  REP #$20 : LDA.w $0ADC : STA.w $4302
  SEP #$20 : PLY
  LDA.b $09 : LSR ; carry = this NMI transferred at least one tile
  REP #$20 : PLA : STA.b $08 : PLA : STA.b $06 : PLA : STA.b $04 : PLX
  SEP #$20 : RTL
.dest
  dw $5840,$5850,$5860,$5870,$58A0,$58B0,$58E0,$58F0
  dw $5940,$5950,$5960,$5970,$59A0,$59B0,$59E0,$59F0
  dw $5A40,$5A50,$5A60,$5A70,$5AA0,$5AB0,$5AE0,$5AF0
  dw $5B40,$5B50,$5B60,$5B70,$5BA0,$5BB0,$5BE0,$5BF0
  dw $5800,$5810,$5820,$5830,$5900,$5910,$5920,$5930
  dw $5A00,$5A10,$5A80,$5A90,$5B00,$5B10,$5B80,$5B90
}
assert pc() <= $6DF800, "Blade Brothers overlapped Lost Woods squirrel"

; The upper end of the Lost Woods squirrel allocation is guarded at its source.
org $6DFC00 ; @manifest-org-bank=$6D
Blade_Talk:
{
  LDA.b $F6 : BPL .done
  LDA.w $02E4 : ORA.w $0FFC : ORA.w $037B : ORA.b $5D : ORA.b $4D : ORA.b $6C : BNE .done
  ; Leave a tile of grass between Link and the demonstrated sword.
  JSL WaywardNpc_CalcScreenXY_Long
  REP #$20
  LDA.b $22 : SEC : SBC.b $E2 : SEC : SBC.b $00 : CLC : ADC.w #28 : CMP.w #57 : BCS .far
  LDA.b $20 : SEC : SBC.b $E8 : SEC : SBC.b $02 : CLC : ADC.w #32 : CMP.w #69 : BCS .far
  SEP #$20
  ; Allow facing Up when standing anywhere in front of the trainer, or exact facing from sides/back.
  LDA.b $2F : BEQ .facing_ok
  JSL Sprite_DirectionToFacePlayer
  PHX : TYX : LDA.l .player_facing,X : PLX
  CMP.b $2F : BNE .done
.facing_ok
  LDA.b #$6C : LDY.w SprSubtype,X : BEQ +
  LDA.b #$6F
  +
  LDY.w SprMiscG,X : BEQ .show
  CLC : ADC.b #2
.show
  LDY.b #$02 : JSL Sprite_ShowMessageUnconditional
  INC.w SprAction,X
.done
  RTS
.far
  SEP #$20 : RTS
.player_facing
  db 4,6,0,2
}
Blade_StartWatch:
{
  ; The trainer owns these locks only between the greeting and the last pose.
  LDA.b #1 : STA.w $02E4 : STA.w $0FFC : STA.w $037B
  LDA.b #$FF : STA.w SprTimerD,X ; release even if pose transfers stall
  INC.w SprAction,X : RTS
}
Blade_Unlock:
{
  STZ.w $02E4 : STZ.w $0FFC : STZ.w $037B : RTS
}
Blade_EndLesson:
{
  LDA.w SprMiscG,X : BNE .done
  INC.w SprMiscG,X
  LDA.b #$6D : LDY.w SprSubtype,X : BEQ .show
  LDA.b #$70
.show
  LDY.b #$02 : JSL Sprite_ShowMessageUnconditional
.done
  RTS
}
assert pc() <= $6E0000
pullpc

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
!Blade_NmiMaxBatch   = 3    ; hard cap per VBlank -> ~9.6k mc on spin 1<->10, <= 12.2k worst-case
!Blade_NmiTileBudget = 160  ; accurate arbiter units/tile (3*160=480 <= 736; 1*160=160 < 256)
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
; Budget compute helper for Blade_NmiUpload (Bank $6B tail, FastROM $EB).
; In: M=16, X=16, DBR=$00. Out: M=16, X=16, C=0 -> $08=max_tiles (1..4); C=1 -> denied.
Blade_NmiUpload_Budget:
{
  LDA.w #!Blade_NmiMaxBatch : STA.b $08
  SEP #$20
  LDA.l Slot1_ArbiterActive : BEQ .ok
  LDA.l Nmi_CustomDmaUsed : BEQ .fit
    LSR.b $08                             ; 3 -> 1 (1 * 160 = 160 < 256)
.fit
  REP #$20
  LDA.l VBlank_BudgetRem : BMI .deny
  LDX.w #0
.loop
  SEC : SBC.w #!Blade_NmiTileBudget : BMI .done
  INX : CPX.b $08 : BCC .loop
.done
  TXA : BEQ .deny : STA.b $08
.ok
  REP #$20 : CLC : RTL
.deny
  LDA.w #!Blade_NmiTileBudget
  JML NmiArbiter_TrySpend|$800000
}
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
; shared with the resident pose. Bounded to <= !Blade_NmiMaxBatch (4) tiles per
; VBlank with one hoisted NmiArbiter_TrySpend call (120 units/tile) and a FastROM
; DBR=$ED diff scan so spin poses (3..10, 11..20) and Waveblade loads never overrun
; VBlank. The interrupted direct-page scratch ($04..$09), X, Y, and DBR are restored.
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
  PHX : PHY
  TAX
  LDA.b $04 : PHA : LDA.b $06 : PHA : LDA.b $08 : PHA
  STX.b $04
  BRA .upload
.cancel
  LDA.l Blade_Cursor : BEQ .clear_pending
.invalidate
  LDA.b #$00 : STA.l Blade_Resident
.clear_pending
  LDA.b #$00 : STA.l Blade_Pending : STA.l Blade_Cursor
  CLC : RTL

.upload
  ; M=16, X=16, DBR=$00, $04 = chr_base.
  ; Step 1: Compute max_tiles (1..4) that fits VBlank_BudgetRem & Nmi_CustomDmaUsed.
  JSL Blade_NmiUpload_Budget|$800000 : BCC .dispatch_mode
  BRL .restore_none
.dispatch_mode
  LDA.l Blade_Resident : AND.w #$00FF : BEQ + : BRL Blade_NmiUpload_DiffBody : +

  ; ---- First load (Blade_Resident == 0): stream up to $08 sequential tiles (0..47) ----
  LDA.l Blade_Cursor : AND.w #$00FF : STA.b $06
  LDA.w #48 : SEC : SBC.b $06 : BEQ + : BPL ++ : + BRL .complete_zero : ++
  CMP.b $08 : BCS +
    STA.b $08
  +
  ; Hoisted single TrySpend for exact batch ($08 * 120).
  LDA.b $08 : ASL : TAX
  LDA.l .cost_tbl|$800000,X : JSL NmiArbiter_TrySpend|$800000 : BCC +
    BRL .restore_none
  +
  ; Setup DMA channel 0 once for the batch.
  JSR .init_dma
  ; $08 = end_word ((cursor + count) * 2), Y = cur_word (cursor * 2), $06 = pose_base.
  LDA.b $06 : CLC : ADC.b $08 : ASL : STA.b $08
  LDA.b $06 : ASL : TAY
  LDA.l Blade_Pending : AND.w #$00FF : DEC A : ASL #5 : STA.b $06
.first_loop
  TYX
  LDA.l .dest|$800000,X : STA.w $2116
  CPY.w #64 : BCS .first_rim
  TYA : LSR : CLC : ADC.b $06 : TAX
  LDA.l Blade_Poses|$800000,X : BRA .first_dma
.first_rim
  TYA : SEC : SBC.w #64 : LSR : TAX
  LDA.l Blade_Pending : AND.w #$00FF : CMP.w #11 : BCC +
    TXA : CLC : ADC.w #16 : TAX
  +
  LDA.l Blade_RimIds|$800000,X
.first_dma
  AND.w #$00FF : ASL #5
  JSR .fire_dma : REP #$20
  INY #2
  CPY.b $08 : BCC .first_loop
  TYA : LSR : CMP.w #48 : BCS .complete_xfer
  SEP #$20 : STA.l Blade_Cursor
  BRA .restore_xfer

.diff_setup
  TXA : SEC : SBC.b $06 : CLC : ADC.w #32 ; A = next_cursor (1..32)
  SEP #$20 : STA.b $08                    ; 8-bit store -> preserves $09 (hits)!
  BRA .init_dma

.diff_after_dma
  LDA.b $08 : CMP.b #32 : BCS .complete_xfer
  STA.l Blade_Cursor
  BRA .restore_xfer

.fire_dma
  CLC : ADC.b $04 : STA.w $4302
  LDA.w #32 : STA.w $4305
  SEP #$20 : LDA.b #$01 : STA.w $420B
  RTS

.init_dma
  SEP #$20
  LDA.l Blade_Pending : CMP.b #11 : BCS +
    LDA.b #Blade_SwiftChr>>16 : BRA ++
  + LDA.b #Blade_WaveChr>>16
  ++ STA.w $4304
  LDA.b #$80 : STA.w $2115
  REP #$20
  LDA.w #$1801 : STA.w $4300
  RTS

.complete_xfer
  JSR .finish_pose
.restore_xfer
  LDA.b #$7E : STA.w $4304
  REP #$20 : LDA.w $0ADC : STA.w $4302
  SEC : BRA .epilogue

.complete_zero
  JSR .finish_pose
  REP #$20
.restore_none
  CLC
.epilogue
  PLA : STA.b $08 : PLA : STA.b $06 : PLA : STA.b $04
  PLY : PLX
  SEP #$20 : RTL

.finish_pose
  SEP #$20
  JSL Blade_SyncRim|$800000
  LDA.l Blade_Pending : STA.l Blade_Resident
  LDA.b #0 : STA.l Blade_Pending : STA.l Blade_Cursor
  RTS

.cost_tbl
  dw 0, 160, 320, 480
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

!Blade_FirstLoadBatch = 4
!Blade_IdleBatch      = 6
!Blade_TileBudget     = 80

; Swiftblade ($23) bounded NMI uploader:
; - Idle 1 <-> 2 transitions transfer only the 6 changed tiles (.deltaIdx / .deltaDest)
;   with one hoisted NmiArbiter_TrySpend call, completing atomically in 1 VBlank.
; - First load (Blade_Resident == 0, 48 tiles) streams up to !Blade_FirstLoadBatch (4)
;   tiles per VBlank with one hoisted NmiArbiter_TrySpend call so every frame stays
;   inside Wayward's remaining VBlank headroom.
; - Spin poses (3..10), Waveblade ($A0), cancellation, and invalidation fall back
;   unchanged to stock Blade_NmiUpload.
Blade_SwiftTimingUpload:
{
  LDA.b $1B : ORA.b $19 : BNE .fallback
  LDA.b $10 : CMP.b #$10 : BNE .gameplay
  ; Spotlight open after an exit (MidframeGuards_NmiDispatch): first load only.
  ; The ~35-frame iris gives the 12 batches time to land before control returns.
  LDA.l Blade_Resident : BNE .fallback
  BRA .sheets
.gameplay
  CMP.b #$09 : BNE .fallback
  LDA.b $11 : BNE .fallback
.sheets
  LDA.w $0412 : BEQ + : CMP.b #$10 : BCC .fallback : +
  LDA.b $8A : CMP.b #$23 : BNE .fallback
  LDA.l Blade_Pending : DEC A : CMP.b #2 : BCS .fallback
  LDA.l Blade_Resident : CMP.b #3 : BCS .fallback
  CMP.l Blade_Pending : BNE .enter
.fallback
  JML Blade_NmiUpload|$800000
.enter
  REP #$20
  PHX : PHY
  LDA.b $04 : PHA
  LDA.b $06 : PHA
  LDA.b $08 : PHA

  ; $06 = cursor (0..total), $04 = target batch count (1..max_batch).
  LDA.l Blade_Cursor : AND.w #$00FF : STA.b $06
  LDA.l Blade_Resident : AND.w #$00FF : BEQ .cap_first
  LDA.w #6 : SEC : SBC.b $06 : BEQ .complete_none : BMI .complete_none
  CMP.w #!Blade_IdleBatch+1 : BCC .have_count
  LDA.w #!Blade_IdleBatch : BRA .have_count
.complete_none
  BRL .complete_zero
.cap_first
  LDA.w #48 : SEC : SBC.b $06 : BEQ .complete_none : BMI .complete_none
  CMP.w #!Blade_FirstLoadBatch+1 : BCC .have_count
  LDA.w #!Blade_FirstLoadBatch
.have_count
  STA.b $04

  ; Hoist NmiArbiter_TrySpend to one call per VBlank batch while keeping exact
  ; 80-unit/tile accounting and VBlank_BudgetRem / Nmi_CustomDmaUsed / $15 gating.
  LDA.l Slot1_ArbiterActive : AND.w #$00FF : BEQ .dma_setup
  LDA.l Nmi_CustomDmaUsed : AND.w #$00FF : BEQ .check_budget
    LDA.b $04 : CMP.w #4 : BCC .check_budget
    LDA.w #3 : STA.b $04 ; keep single request < 256 B when CustomDmaUsed != 0
.check_budget
  ; Fast path: full target batch fits in VBlank_BudgetRem (normal 736-unit frames).
  LDA.b $04 : ASL : TAX
  LDA.l VBlank_BudgetRem : BMI .try_deny
  SEC : SBC.l .cost_tbl,X : BPL .do_spend
  ; Slow path: partial budget (< target * 80) -> find floor(VBlank_BudgetRem / 80).
  LDA.l VBlank_BudgetRem
  LDX.w #0
.fit_budget
  SEC : SBC.w #!Blade_TileBudget : BMI .fit_done
  INX
  CPX.b $04 : BCC .fit_budget
.fit_done
  TXA : BEQ .try_deny
  STA.b $04
  ASL : TAX
.do_spend
  LDA.l .cost_tbl,X
  JSL NmiArbiter_TrySpend|$800000 : BCC .dma_setup
  BRL .restore_none
.try_deny
  ; Preserve exact arbiter deny path when <80 units remain.
  LDA.w #!Blade_TileBudget : JSL NmiArbiter_TrySpend|$800000 : BCC .single_granted
  BRL .restore_none
.single_granted
  LDA.w #1 : STA.b $04

.dma_setup
  SEP #$20
  LDA.b #Blade_SwiftChr>>16 : STA.w $4304
  LDA.b #$80 : STA.w $2115
  REP #$20
  LDA.w #$1801 : STA.w $4300

  LDA.l Blade_Resident : AND.w #$00FF : BNE +
    BRL .first_enter
  +
.idle_enter
  ; $08 = new cursor (cursor + count), $04 = end word offset, Y = start word offset.
  ; Pose 1 uses slice 0..10 (words 0..5); pose 2 uses slice 12..22 (words 6..11).
  LDA.b $06 : CLC : ADC.b $04 : STA.b $08
  ASL : STA.b $04
  LDA.b $06 : ASL : TAY
  LDA.l Blade_Pending : AND.w #$00FF : CMP.w #2 : BNE .idle_loop
    LDA.b $04 : CLC : ADC.w #12 : STA.b $04
    TYA : CLC : ADC.w #12 : TAY
.idle_loop
  TYX
  LDA.l .deltaDest,X : STA.w $2116
  LDA.l .deltaIdx,X : TAX
  LDA.l Blade_Poses,X
  AND.w #$00FF : ASL #5 : CLC : ADC.w #Blade_SwiftChr&$FFFF : STA.w $4302
  LDA.w #32 : STA.w $4305
  SEP #$20 : LDA.b #$01 : STA.w $420B : REP #$20
  INY #2
  CPY.b $04 : BCC .idle_loop
  LDA.b $08 : CMP.w #6 : BCC +
    BRL .complete_idle
  +
  SEP #$20 : STA.l Blade_Cursor
  BRL .restore_xfer

.first_enter
  ; $08 = pose base offset (0 for pose 1, 32 for pose 2).
  ; Y = cursor * 2, $04 = (cursor + count) * 2.
  LDA.l Blade_Pending : AND.w #$00FF : DEC A : ASL #5 : STA.b $08
  LDA.b $06 : CLC : ADC.b $04 : ASL : STA.b $04
  LDA.b $06 : ASL : TAY
.first_loop
  TYX
  LDA.l Blade_NmiUpload_dest,X : STA.w $2116
  CPY.w #64 : BCS .first_rim
  TYA : LSR : CLC : ADC.b $08 : TAX
  LDA.l Blade_Poses,X
  BRA .first_dma
.first_rim
  TYA : SEC : SBC.w #64 : LSR : TAX
  LDA.l Blade_RimIds,X
.first_dma
  AND.w #$00FF : ASL #5 : CLC : ADC.w #Blade_SwiftChr&$FFFF : STA.w $4302
  LDA.w #32 : STA.w $4305
  SEP #$20 : LDA.b #$01 : STA.w $420B : REP #$20
  INY #2
  CPY.b $04 : BCC .first_loop
  TYA : LSR : CMP.w #48 : BCS .complete_first
  SEP #$20 : STA.l Blade_Cursor
  BRA .restore_xfer

.complete_first
  SEP #$20
  JSL Blade_SyncRim|$800000
  BRA .finish_state
.complete_idle
  ; Idle 1 <-> 2 never enters or leaves wide pose 10; Blade_Draw already emitted $84/$8E/$A4/$AE.
  SEP #$20
.finish_state
  LDA.l Blade_Pending : STA.l Blade_Resident
  LDA.b #0 : STA.l Blade_Pending : STA.l Blade_Cursor
.restore_xfer
  LDA.b #$7E : STA.w $4304
  REP #$20 : LDA.w $0ADC : STA.w $4302
  PLA : STA.b $08
  PLA : STA.b $06
  PLA : STA.b $04
  PLY : PLX
  SEP #$20 : SEC : RTL

.complete_zero
  SEP #$20
  JSL Blade_SyncRim|$800000
  LDA.l Blade_Pending : STA.l Blade_Resident
  LDA.b #0 : STA.l Blade_Pending : STA.l Blade_Cursor
  REP #$20
.restore_none
  PLA : STA.b $08
  PLA : STA.b $06
  PLA : STA.b $04
  PLY : PLX
  SEP #$20 : CLC : RTL

.cost_tbl
  dw 0, 80, 160, 240, 320, 400, 480
.deltaIdx
  dw 3, 4, 11, 12, 19, 20
  dw 35, 36, 43, 44, 51, 52
.deltaDest
  dw $5870, $58A0, $5970, $59A0, $5A70, $5AA0
  dw $5870, $58A0, $5970, $59A0, $5A70, $5AA0
}

; Pose-transition diff body for Blade_NmiUpload (same Bank $6D, FastROM $ED).
; Entry: M=16, X=16, DBR=$00, $04 = chr_base, $08 = max_tiles (1..4).
; Exits via BRL into Blade_NmiUpload epilogues.
Blade_NmiUpload_DiffBody:
{
  LDA.l Blade_Cursor : AND.w #$00FF : CMP.w #32 : BCC + : BRL Blade_NmiUpload_complete_zero : +
  STA.b $06
  LDA.l Blade_Pending : AND.w #$00FF : DEC A : ASL #5
  PHA : CLC : ADC.b $06 : TAX
  PLA : CLC : ADC.w #32 : PHA             ; temp end_x = pending_base + 32
  LDA.l Blade_Resident : AND.w #$00FF : DEC A : ASL #5
  CLC : ADC.b $06 : TAY
  PLA : STA.b $06                         ; $06 = end_x (pending_base + 32)
  SEP #$20
  STZ.b $09                               ; hits = 0
  ; Switch DBR to current program bank ($ED FastROM / $6D) for tight 132 mc/tile scan.
  PHK : PLB
.scan
  LDA.w Blade_Poses&$FFFF,X
  CMP.w Blade_Poses&$FFFF,Y
  BEQ .skip
    XBA                                   ; B = new tile_id
    TXA : AND.b #$1F : ASL                ; A = slot_idx * 2 (0..62)
    REP #$20 : PHA : SEP #$20             ; push (tile_id << 8) | (slot_idx * 2)
    INC.b $09
    INX : INY
    LDA.b $09 : CMP.b $08 : BCS .scan_done
    CPX.b $06 : BCC .scan
    BRA .scan_done
.skip
  INX : INY
  CPX.b $06 : BCC .scan
.scan_done
  LDA.b #$00 : PHA : PLB                  ; restore DBR=$00 without popping hit words
  LDA.b $09 : BNE + : BRL Blade_NmiUpload_complete_zero : +
  ; Hoisted single TrySpend for exact hits ($09 * 120).
  REP #$20
  PHX                                     ; preserve scan end X across TrySpend/DMA
  LDA.b $09 : AND.w #$00FF : ASL : TAX
  LDA.l Blade_NmiUpload_cost_tbl|$800000,X : JSL NmiArbiter_TrySpend|$800000 : BCC .dma_setup
  ; Arbiter denied (e.g. $15=1): X still holds hits*2; unwind pushed words + saved X cleanly.
  STX.b $08 : PLX
  TSC : CLC : ADC.b $08 : TCS
  BRL Blade_NmiUpload_restore_none
.dma_setup
  PLX
  JSR Blade_NmiUpload_diff_setup
.dma_loop
  PLA                                     ; lo = slot_idx*2, hi = tile_id
  TAY
  AND.w #$00FF : TAX
  LDA.l Blade_NmiUpload_dest|$800000,X : STA.w $2116
  TYA : AND.w #$FF00 : LSR #3
  JSR Blade_NmiUpload_fire_dma
  DEC.b $09 : BNE + : BRL Blade_NmiUpload_diff_after_dma : +
  REP #$20 : BRA .dma_loop
}
Blade_SwiftTimingEnd:
assert pc() <= $6E0000
pullpc

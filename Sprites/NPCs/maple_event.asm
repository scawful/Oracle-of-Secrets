; ==============================================================================
; World-Aware Overworld Maple Event Sprite ($EA) -- Bank $74 ($74B000)
;
; Credits:
;   - Silverbolt (Minish Cap Maple sprite sheet -> maple_event_lw)
;   - Mister Mike (Oracle of Seasons GBC Maple True Colors -> maple_event_abyss_gbc)
;
; Architecture:
;   - Completely separate from Room $000F Dream Hut Maple ($F0 Subtype 1 in mermaid.asm).
;   - Lives in expanded Bank $74 ($74B000-$74FFFF) with 0 B impact on Banks $30-$34.
;   - Streams 2,048 B (63/64 8x8 tiles) into Slot 1 ($5400-$57FF, CHR $40-$7E)
;     via NmiArbiter Slot-1 Lane 7 (`!Slot1Owner_MapleEvent = $07`, 256 B/f x 8).
;   - Uses SP-6 ($7EC4C0/$7EC6C0, attr $2D / $6D H-flip) with full snapshot/restore
;     and outdoor Light World Day/Night tinting via LoadDayNightPaletteEffect, or
;     unmodified GBC True Colors in Eon Abyss ($7EF3CA == #$40).
;   - Tracks outdoor enemy kills (`MapleKillCount`, threshold 30) and completed
;     meetings (`MapleMeetings`, >=3 unlocks GBC Blue UFO + Tractor Beam in Abyss).
; ==============================================================================

!SPRID              = $EA
!NbrTiles           = 14  ; Up to 14 OAM pieces (0..13) + slot 14 reserved for Sprite_DrawShadow
!Harmless           = 01  ; Handled via gentle harmless knockback on swoop collision (0 damage)
!HVelocity          = 00
!Health             = 00
!Damage             = 00
!DeathAnimation     = 00
!ImperviousAll      = 01
!SmallShadow        = 00
!Shadow             = 01
!Palette            = 06  ; SP-6 ($2D / $6D)
!Hitbox             = 03
!Persist            = 01  ; Continue executing while soaring in near camera edge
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
!DeflectProjectiles = 01
!ImperviousArrow    = 01
!ImpervSwordHammer  = 01
!Boss               = 00

%Set_Sprite_Properties(Sprite_MapleEvent_Prep, Sprite_MapleEvent_Long)

pushpc
org $74B000 ; @manifest-org-bank=$74

!MAPLE_EVENT_NMI_DEFINED = 1
MapleEvent_Bank74Start:

!Maple_KillsPerEvent = 30
!MapleEvent_PropNorm = $2D ; prio=2 ($20) | SP-6 ($0C) | OBJ page 1 ($01)
!MapleEvent_MaxOamPc = 14
!MapleEvent_SpriteId = $EA

; Pose IDs matching Data/graphics/npcs/maple_event_tables.asm
!MapleLw_DownStand   = 0
!MapleLw_DownWalkL   = 1
!MapleLw_DownWalkR   = 2
!MapleLw_DownBroom   = 3
!MapleLw_UpStand     = 4
!MapleLw_UpWalkL     = 5
!MapleLw_UpWalkR     = 6
!MapleLw_UpBroom     = 7
!MapleLw_SideStand   = 8
!MapleLw_SideWalk    = 9
!MapleLw_SideBroom   = 10
!MapleLw_Crash       = 11
!MapleLw_BroomOnly   = 12

!MapleGbc_DownStand    = 0
!MapleGbc_UpStand      = 1
!MapleGbc_SideStand0   = 2
!MapleGbc_SideStand1   = 3
!MapleGbc_DownBroom    = 4
!MapleGbc_UpBroom      = 5
!MapleGbc_SideBroom    = 6
!MapleGbc_CrashLand    = 7
!MapleGbc_ScrambleDown = 8
!MapleGbc_ScrambleSide = 9
!MapleGbc_BroomOnly    = 10
!MapleGbc_UfoDown      = 11
!MapleGbc_UfoUp        = 12
!MapleGbc_UfoSide      = 13
!MapleGbc_UfoCrash     = 14
!MapleGbc_Beam0        = 15
!MapleGbc_Beam1        = 16
!MapleGbc_Beam2        = 17

; ==============================================================================
; Hook: SpriteModule_Die end-of-death at $06:F923 (5 bytes: JSL + NOP)
; Increments MapleKillCount ($7EF457) for non-harmless, non-boss outdoor enemies
; in Light World ($00) or Eon Abyss ($40) once GameState >= 2.
; Entry/Exit: M=8, X=8, DBR=$06. Returns exact LDA $0E20,X : CMP #$BE state.
; ==============================================================================
pushpc
org $06F923
assert read4($06F923) == $C90E20BD || read4($06F923) == ((MapleEvent_OnSpriteDeath<<8)|$22), "MapleEvent hook $06F923: unexpected bytes"
  JSL MapleEvent_OnSpriteDeath
  NOP
pullpc

MapleEvent_OnSpriteDeath:
{
  LDA.b $1B : BNE .ret                   ; Must be outdoors
  LDA.b $8A : CMP.b #$80 : BCS .ret      ; Exclude Special Overworld ($80-$BF)
  LDA.l SavedWorld : BEQ .world_ok
  CMP.b #$40 : BNE .ret                  ; Strictly LW ($00) or Eon Abyss ($40)
.world_ok
  LDA.l $7EF3C5 : CMP.b #$02 : BCC .ret  ; GameState >= 2 only
  LDA.w $0E20, X : CMP.b #!MapleEvent_SpriteId : BEQ .ret
  LDA.w $0E40, X : BMI .ret              ; Harmless bit 7 -> skip NPCs/items
  LDA.w $0B6B, X : AND.b #$02 : BNE .ret ; Boss bit 1 -> skip bosses

  LDA.l MapleKillCount : CMP.b #$FF : BEQ +
    INC A : STA.l MapleKillCount
  +
  LDA.l MapleEvent_KillHookSeen : CMP.b #$FF : BEQ .ret
    INC A : STA.l MapleEvent_KillHookSeen
.ret
  LDA.w $0E20, X
  CMP.b #$BE
  RTL
}

; ==============================================================================
; NMI Arbiter Slot-1 Stage Uploader (256 B/f x 8 stages -> VRAM $5400-$57FF)
; Entry: M=8, X=16, DBR=$00 (called from NmiArbiter_RunSlot1).
; Exit : A = updated MapleEvent_VramState (M=8, X=16, DBR=$00), DMA0 restored.
; ==============================================================================
MapleEvent_ArbiterStage:
{
  REP #$30
  PHX : PHY
  SEP #$20

  LDA.l MapleEvent_LastWorld : CMP.b #$40 : BEQ .use_abyss
    REP #$20
    LDA.w #MapleEvent_LwGfxStart
    BRA .have_base
.use_abyss
  REP #$20
  LDA.w #MapleEvent_AbyssGfxStart
.have_base
  STA.b $00                              ; $00-$01 = base ROM offset in Bank $6F

  SEP #$20
  LDA.l MapleEvent_VramState : AND.b #$07
  PHA
  REP #$20
  AND.w #$0007
  PHA
  XBA : CLC : ADC.b $00 : TAY            ; Y = ROM source address = base + stage*256
  PLA : ASL #7 : CLC : ADC.w #$5400 : TAX ; X = VRAM dest word = $5400 + stage*$80
  SEP #$20

  LDA.b #$80 : STA.w $2115
  LDA.b #MapleEvent_LwGfxStart>>16 : STA.w $4304
  STX.w $2116
  STY.w $4302
  REP #$20
  LDA.w #$1801 : STA.w $4300
  LDA.w #$0100 : STA.w $4305
  SEP #$20
  LDA.b #$01 : STA.w $420B

  PLA
  CMP.b #$07 : BEQ .mark_live
    ORA.b #$80 : INC A : STA.l MapleEvent_VramState
    BRA .restore
.mark_live
  LDA.b #$01 : STA.l MapleEvent_VramState

.restore
  LDA.b #$01 : STA.l Nmi_CustomDmaUsed
  LDA.b #$7E : STA.w $4304
  REP #$20
  LDA.w $0ADC : STA.w $4302
  REP #$30
  PLY : PLX
  SEP #$20
  LDA.l MapleEvent_VramState
  RTL
}

; ==============================================================================
; SP-6 Palette Backup, World-Aware Sync, and Clean Restore
; All internal helpers expect DBR=$00 and M=8, X=8 unless noted; preserve X/Y.
; ==============================================================================
MapleEvent_SnapshotSp6:
{
  PHP : REP #$30 : PHX
  SEP #$20
  LDA.l MapleEvent_PalSaved : BNE .done
    REP #$20
    LDX.w #$0000
  .copy_loop
    LDA.l PALB_SPR6A+2, X
    STA.l MapleEvent_SavedPalBuf, X
    INX #2
    CPX.w #30 : BCC .copy_loop
    SEP #$20
    LDA.b #$01 : STA.l MapleEvent_PalSaved
.done
  REP #$30 : PLX : PLP
  RTS
}

MapleEvent_RestoreSp6:
{
  PHP : REP #$30 : PHX
  SEP #$20
  LDA.l MapleEvent_PalSaved : BEQ .clear_flags
    REP #$20
    LDX.w #$0000
  .restore_loop
    LDA.l MapleEvent_SavedPalBuf, X
    STA.l PALB_SPR6A+2, X
    STA.l PAL_SPR6A+2, X
    INX #2
    CPX.w #30 : BCC .restore_loop
    SEP #$20
    INC.w UpdPalFlag
    LDA.b #$00 : STA.l MapleEvent_PalSaved
.clear_flags
  LDA.b #$00 : STA.l MapleEvent_PalSynced
  REP #$30 : PLX : PLP
  RTS
}

MapleEvent_SyncPalette:
{
  PHP : REP #$30 : PHX : PHY
  SEP #$20
  LDA.l MapleEvent_LastWorld : CMP.b #$40 : BEQ .sync_abyss

  ; Light World: route Silverbolt 15-color MC palette through Day/Night LUT
  LDY.w #$0000
.lw_loop
  REP #$20
  TYX
  LDA.l MapleEvent_LwPalette, X : PHA
  TYA : CLC : ADC.w #$01C2 : TAX
  PLA
  JSL LoadDayNightPaletteEffect
  TYX
  STA.l PAL_SPR6A+2, X
  INY #2
  CPY.w #30 : BCC .lw_loop
  SEP #$20
  LDA.l TimeState.Hours : STA.l MapleEvent_PalHour
  BRA .finish

.sync_abyss
  ; Eon Abyss: copy Mister Mike GBC True Colors directly without day/night shift
  REP #$20
  LDY.w #$0000
.abyss_loop
  TYX
  LDA.l MapleEvent_GbcPalette, X
  STA.l PALB_SPR6A+2, X
  STA.l PAL_SPR6A+2, X
  INY #2
  CPY.w #30 : BCC .abyss_loop
  SEP #$20
  LDA.b #$FF : STA.l MapleEvent_PalHour

.finish
  LDA.b #$01 : STA.l MapleEvent_PalSynced
  INC.w UpdPalFlag
  REP #$30 : PLY : PLX : PLP
  RTS
}

MapleEvent_SyncIfNeeded:
{
  LDA.l MapleEvent_PalSynced : BEQ .do_sync
  LDA.l MapleEvent_LastWorld : CMP.b #$40 : BEQ .done
    LDA.l TimeState.Hours : CMP.l MapleEvent_PalHour : BEQ .done
.do_sync
  JSR MapleEvent_SyncPalette
.done
  RTS
}

; Release Slot 1 and restore SP-6 CGRAM if Maple Event held them.
MapleEvent_CleanupSlot1AndPalette:
{
  ; The ambush marker lives only for its own spawn (see MapleEvent_TryAmbushTrigger).
  LDA.l DreamMemoryFlags : AND.b #($FF-!DreamMemory_AmbushActive) : STA.l DreamMemoryFlags
  JSR MapleEvent_RestoreSp6
  LDA.b #$00 : STA.l MapleEvent_VramState
  LDA.b #$FF : STA.l MapleEvent_ActiveSlot
  PHX
  LDX.b #4
.clr_drops
  STA.l MapleEvent_DropSlots, X
  DEX : BPL .clr_drops
  PLX

  LDA.l Slot1_ActiveOwner : CMP.b #!Slot1Owner_MapleEvent : BNE .done
    LDA.b #$00
    JSL Slot1_InvalidateAll
.done
  RTS
}

; ==============================================================================
; LinkMain_FrameHook Entry (`MapleEvent_FrameTick`)
; Entry: M=8, X=8, DBR preserved via stack.
; ==============================================================================
MapleEvent_FrameTick:
{
  PHP : SEP #$20
  LDA.l MapleEvent_VramState : ORA.l MapleEvent_PalSaved : BNE .need_full
  LDA.l MapleEvent_ActiveSlot : CMP.b #$10 : BCC .need_full
  LDA.l MapleEvent_Cooldown : BNE .need_full
  LDA.l MapleEvent_DebugTrigger : BNE .need_full
  LDA.l MapleKillCount : CMP.b #!Maple_KillsPerEvent : BCS .need_full
  ; Unseen Act I ambush: keep polling the box (MapleEvent_TryAmbushTrigger).
  LDA.l DreamMemoryFlags : AND.b #!DreamMemory_AmbushSeen : BEQ .need_full
  PLP
  RTL
.need_full
  SEP #$30 : PHB : PEA.w $0000 : PLB : PLB

  ; Check whether an event or Slot-1/SP-6 lease is currently active
  LDA.l MapleEvent_VramState : BNE .check_active
  LDA.l MapleEvent_PalSaved : BNE .check_active
  LDA.l MapleEvent_ActiveSlot : CMP.b #$10 : BCS .idle

.check_active
  ; Clean abort on area transition, indoor entry, module leave, or world mismatch
  LDA.b $10 : CMP.b #$09 : BNE .abort_active
  LDA.b $1B : BNE .abort_active
  LDA.b $8A : CMP.l MapleEvent_LastArea : BNE .abort_active
  LDA.l SavedWorld : CMP.l MapleEvent_LastWorld : BNE .abort_active

  LDA.l MapleEvent_ActiveSlot : CMP.b #$10 : BCS .abort_active
  TAY
  LDA.w SprType, Y : CMP.b #!MapleEvent_SpriteId : BNE .abort_active
  LDA.w SprState, Y : BEQ .abort_active
  BRL .ret

.abort_active
  JSR MapleEvent_CleanupSlot1AndPalette
  BRL .ret

.idle
  LDA.l MapleEvent_Cooldown : BEQ +
    DEC A : STA.l MapleEvent_Cooldown
    BRL .ret
  +

  JSR MapleEvent_TryAmbushTrigger          ; Act I broom ambush box (DebugTrigger = 2)
  LDA.l MapleEvent_DebugTrigger : BNE .check_gates
  LDA.l MapleKillCount : CMP.b #!Maple_KillsPerEvent : BCS .check_gates
  BRL .ret

.check_gates
  ; Must be steady outdoor Overworld gameplay, GameState >= 2, LW or Eon Abyss (< $80)
  LDA.b $10 : CMP.b #$09 : BNE .j_ret
  LDA.b $11 : BNE .j_ret
  LDA.b $1B : BNE .j_ret
  LDA.b $8A : CMP.b #$80 : BCS .j_ret
  LDA.l $7EF3C5 : CMP.b #$02 : BCC .j_ret
  LDA.l $7EF303 : BNE .j_ret               ; InCutScene
  LDA.w $02E4 : BNE .j_ret                 ; Cutscene freeze

  LDA.l SavedWorld : BEQ .world_valid
  CMP.b #$40 : BNE .j_ret
.world_valid
  ; Mutual exclusion with all Slot-1 owners and Korok NMI DMA
  LDA.l Slot1_ActiveOwner : BNE .j_ret
if defined("KOROK_NMI_DEFINED")
  LDA.l Korok_VramState : BNE .j_ret
endif

  ; Reject if any competing Slot-1 sprite or existing MapleEvent is alive; also find free slot
  LDA.b #$FF : STA.b $0E
  LDY.b #15
.scan_slots
  LDA.w SprState, Y : BNE .slot_busy
    LDA.b $0E : BPL .next_slot
    TYA : STA.b $0E
    BRA .next_slot
.slot_busy
    LDA.w SprType, Y
    CMP.b #!MapleEvent_SpriteId : BEQ .j_ret
    CMP.b #$30 : BEQ .j_ret                ; WaywardVillager
    CMP.b #$34 : BEQ .j_ret                ; RiverZora
    CMP.b #$3D : BEQ .j_ret                ; Soldier/Patrol
    CMP.b #$3E : BEQ .j_ret
    CMP.b #$A0 : BEQ .j_ret                ; DekuScrub / DekuKing
    CMP.b #$B8 : BEQ .j_ret                ; SeaZora
    CMP.b #$E8 : BEQ .j_ret                ; MaskSalesman
    CMP.b #$F2 : BEQ .j_ret                ; Goron
.next_slot
  DEY : BPL .scan_slots

  LDA.b $0E : BPL .have_free_slot
.j_ret
  BRL .ret

.have_free_slot
  ; Consume debug trigger now that all gates succeeded. The ambush trigger
  ; (value 2) marks the spawn: once spawned it is seen for good, and its
  ; crash and drive-off lines play (0x250 / 0x251).
  LDA.l MapleEvent_DebugTrigger : CMP.b #$02 : BNE .not_ambush
    LDA.l DreamMemoryFlags : ORA.b #(!DreamMemory_AmbushSeen|!DreamMemory_AmbushActive)
    STA.l DreamMemoryFlags
  .not_ambush
  LDA.b #$00 : STA.l MapleEvent_DebugTrigger

  ; Acquire SP-6 snapshot + palette + Slot 1 NMI lane + init free slot directly
  LDA.l SavedWorld : STA.l MapleEvent_LastWorld
  LDA.b $8A : STA.l MapleEvent_LastArea
  JSR MapleEvent_SnapshotSp6
  JSR MapleEvent_SyncPalette

  REP #$10
  LDY.w #$0000
  LDA.l MapleEvent_LastWorld : CMP.b #$40 : BNE +
    LDY.w #$0001
  +
  LDA.b #$00 : XBA : LDA.b $8A : TAX       ; X = (0 << 8) | AreaIndex
  LDA.b #!Slot1Owner_MapleEvent
  JSL Slot1_Acquire
  SEP #$10
  LDA.l MapleEvent_VramState : BNE +
    LDA.b #$80 : STA.l MapleEvent_VramState
  +

  ; Allocate and initialize free slot Y safely (no $0BC0 side effects from Sprite_SpawnDynamically)
  LDY.b $0E
  JSR MapleEvent_InitFreeSlot
  TYX
  JSL $0DB818                              ; SpritePrep_LoadProperties for $EA

  ; Place Maple high at upper left or upper right edge opposite Link's camera half
  REP #$20
  LDA.b $22 : SEC : SBC.b $E2 : CMP.w #$0080 : BCS .spawn_left
    LDA.b $E2 : CLC : ADC.w #$00DC : BRA .set_x
.spawn_left
  LDA.b $E2 : CLC : ADC.w #$001C
.set_x
  SEP #$20
  STA.w SprX, Y : XBA : STA.w SprXH, Y

  REP #$20
  LDA.b $E8 : CLC : ADC.w #$002E
  SEP #$20
  STA.w SprY, Y : XBA : STA.w SprYH, Y

  LDA.b #$1C : STA.w SprHeight, Y
  LDA.b #$00 : STA.w SprAction, Y
  LDA.b #$F0 : STA.w SprTimerA, Y
  LDA.b #$00 : STA.w SprMiscA, Y
  STA.w SprMiscB, Y
  LDA.l MapleEvent_LastWorld : CMP.b #$40 : BNE +
    LDA.l MapleMeetings : CMP.b #$03 : BCC +
      LDA.b #$01 : STA.w SprMiscB, Y     ; Abyss UFO upgrade on 4th+ meeting!
  +
  LDA.w SprDefl, Y : ORA.b #$80 : STA.w SprDefl, Y
  TYA : STA.l MapleEvent_ActiveSlot

  LDX.b #4
  LDA.b #$FF
- STA.l MapleEvent_DropSlots, X
  DEX : BPL -

  LDA.b #$23 : STA.w $012E               ; Playful broom whoosh cue

.ret
  PLB : PLP
  RTL
}

MapleEvent_InitFreeSlot:
{
  LDA.b #!MapleEvent_SpriteId : STA.w SprType, Y
  LDA.b #$09 : STA.w SprState, Y
  LDA.b #$00
  STA.w SprAction, Y : STA.w SprFrame, Y
  STA.w SprMiscA, Y : STA.w SprMiscB, Y : STA.w SprMiscC, Y : STA.w SprMiscD, Y
  STA.w SprTimerA, Y : STA.w SprTimerB, Y : STA.w SprTimerE, Y
  STA.w SprXSpeed, Y : STA.w SprYSpeed, Y : STA.w SprTimerF, Y
  STA.w SprHeight, Y : STA.w SprSubtype, Y
  STA.w $0CBA, Y : STA.w $0EA0, Y : STA.w SprDeath, Y
  RTS
}

; ==============================================================================
; Vanilla $EA Heart Container Delegation (Indoors: $1B != 0)
; Dungeon boss deaths ($09EE4A) dynamically spawn Sprite $EA as a Heart
; Container, whereas MapleEvent only spawns outdoors ($1B == 0). Restore
; vanilla $EA RAM properties once and delegate to $05EF01 / $05EF3F.
; ==============================================================================
MapleEvent_EnsureHeartContainerProps:
{
  LDA.w SprDefl, X : CMP.b #$82 : BEQ .done
    LDA.b #$A1 : STA.w SprNbrOAM, X
    LDA.b #$00 : STA.w SprHealth, X
    STA.w SprBump, X
    STA.w $0B6B, X
    STA.w $0BE0, X
    LDA.b #$D2 : STA.w SprGfxProps, X
    LDA.b #$C3 : STA.w SprHitbox, X
    LDA.b #$82 : STA.w SprDefl, X
.done
  RTS
}

; ==============================================================================
; Sprite Prep ($EA)
; Entry: X = sprite slot, M=8, X=8, DBR=$06.
; ==============================================================================
Sprite_MapleEvent_Prep:
{
  PHB : PEA.w $0000 : PLB : PLB
  LDA.b $1B : BEQ .overworld
    JSR MapleEvent_EnsureHeartContainerProps
    PLB
    JML $05EF01
.overworld
  LDA.w SprDefl, X : ORA.b #$80 : STA.w SprDefl, X
  LDA.w SprAction, X : BNE .done
  LDA.w SprTimerA, X : BNE .done
    LDA.b #$F0 : STA.w SprTimerA, X
    LDA.b #$1C : STA.w SprHeight, X
.done
  TXA : STA.l MapleEvent_ActiveSlot
  PLB
  RTL
}

; ==============================================================================
; Sprite Main Long ($EA)
; Entry: X = sprite slot, M=8, X=8.
; ==============================================================================
Sprite_MapleEvent_Long:
{
  PHB : PEA.w $0000 : PLB : PLB
  LDA.b $1B : BEQ .overworld
    JSR MapleEvent_EnsureHeartContainerProps
    PLB
    JML $05EF3F
.overworld

  LDA.w SprState, X : CMP.b #$09 : BNE .ret
  JSR MapleEvent_SyncIfNeeded
  JSR MapleEvent_Draw

  JSL Sprite_CheckActive : BCC .ret
    JSR MapleEvent_Main
.ret
  PLB
  RTL
}

; ==============================================================================
; State Machine: 0=FlyIn/Swoop, 1=Crash, 2=Scramble, 3=RecoverBroom, 4=Escape
; ==============================================================================
MapleEvent_Main:
{
  LDA.w SprAction, X
  JSL JumpTableLocal
  dw MapleEvent_StateFlyIn
  dw MapleEvent_StateCrash
  dw MapleEvent_StateScramble
  dw MapleEvent_StateRecoverBroom
  dw MapleEvent_StateEscape
}

MapleEvent_UpdateFacingFromSpeed:
{
  ; Determine dominant axis -> SprMiscA (0=Down, 1=Up, 2=Left, 3=Right)
  LDA.w SprXSpeed, X : BPL +
    EOR.b #$FF : INC A
  +
  STA.b $00
  LDA.w SprYSpeed, X : BPL +
    EOR.b #$FF : INC A
  +
  CMP.b $00 : BCC .horiz
    LDA.w SprYSpeed, X : BMI .up
      LDA.b #$00 : STA.w SprMiscA, X : RTS
  .up
    LDA.b #$01 : STA.w SprMiscA, X : RTS
.horiz
  LDA.w SprXSpeed, X : BMI .left
    LDA.b #$03 : STA.w SprMiscA, X : RTS
.left
  LDA.b #$02 : STA.w SprMiscA, X : RTS
}

MapleEvent_MoveToTarget16:
{
  ; $00-$01 = target X, $02-$03 = target Y, $04 = scalar speed
  LDA.w SprX, X : STA.b $06 : LDA.w SprXH, X : STA.b $07
  LDA.w SprY, X : STA.b $08 : LDA.w SprYH, X : STA.b $09
  REP #$20
  LDA.b $00 : SEC : SBC.b $06 : STA.b $0A ; dx
  LDA.b $02 : SEC : SBC.b $08 : STA.b $0C ; dy
  SEP #$20

  ; Simple normalized 8-way/cardinal steering at speed $04
  LDA.b $0B : BMI .dx_neg
    ORA.b $0A : BEQ .dx_zero
    LDA.b $04 : BRA .set_xs
.dx_zero
  LDA.b #$00 : BRA .set_xs
.dx_neg
  LDA.b $04 : EOR.b #$FF : INC A
.set_xs
  STA.w SprXSpeed, X

  LDA.b $0D : BMI .dy_neg
    ORA.b $0C : BEQ .dy_zero
    LDA.b $04 : BRA .set_ys
.dy_zero
  LDA.b #$00 : BRA .set_ys
.dy_neg
  LDA.b $04 : EOR.b #$FF : INC A
.set_ys
  STA.w SprYSpeed, X

  JSR MapleEvent_UpdateFacingFromSpeed
  JSL Sprite_MoveLong
  RTS
}

MapleEvent_StateFlyIn:
{
  ; Descend smoothly toward hover altitude #$08
  LDA.w SprHeight, X : CMP.b #$09 : BCC .hover_ok
    LDA.b FrameCounter : AND.b #$01 : BNE .hover_ok
      DEC.w SprHeight, X
.hover_ok
  INC.w SprFrame, X

  ; Steer toward Link (wait until VRAM is live before fast swoop)
  LDA.l MapleEvent_VramState : CMP.b #$01 : BNE .wait_vram
    LDA.b #$1C
    JSL Sprite_ProjectSpeedTowardsPlayer
    LDA.b $00 : STA.w SprYSpeed, X
    LDA.b $01 : STA.w SprXSpeed, X
    JSR MapleEvent_UpdateFacingFromSpeed
    JSL Sprite_MoveLong
    BRA .check_bump
.wait_vram
  ; Gently drift inward while 8-stage DMA completes (~8 frames)
  LDA.b #$0A
  JSL Sprite_ProjectSpeedTowardsPlayer
  LDA.b $00 : STA.w SprYSpeed, X
  LDA.b $01 : STA.w SprXSpeed, X
  JSR MapleEvent_UpdateFacingFromSpeed
  JSL Sprite_MoveLong
  RTS

.check_bump
  LDA.w SprTimerA, X : BEQ .do_crash_no_hit
    DEC.w SprTimerA, X

  ; Check proximity collision with Link (|MapleX - LinkX| < 18 && |MapleY - LinkY| < 18)
  LDA.w SprHeight, X : CMP.b #$14 : BCS .ret
  LDA.w SprX, X : STA.b $00 : LDA.w SprXH, X : STA.b $01
  LDA.w SprY, X : STA.b $02 : LDA.w SprYH, X : STA.b $03
  REP #$20
  LDA.b $00 : SEC : SBC.b $22 : BPL + : EOR.w #$FFFF : INC A : +
  CMP.w #$0012 : BCS .sep_ret
  LDA.b $02 : SEC : SBC.b $20 : BPL + : EOR.w #$FFFF : INC A : +
  CMP.w #$0012 : BCS .sep_ret
  SEP #$20

  ; Harmless collision bump: nudge Link away gently with zero damage
  REP #$20
  LDA.b $22 : SEC : SBC.b $00 : BPL .push_r
    SEP #$20 : LDA.b #$E8 : BRA .set_knbx
.push_r
  SEP #$20 : LDA.b #$18
.set_knbx
  STA.b $28 ; KNBX

  REP #$20
  LDA.b $20 : SEC : SBC.b $02 : BPL .push_d
    SEP #$20 : LDA.b #$E8 : BRA .set_knby
.push_d
  SEP #$20 : LDA.b #$18
.set_knby
  STA.b $27 ; KNBY
  LDA.b #$08 : STA.b $29 ; KNBZ
  LDA.b #$01 : STA.b $4D ; JUMPING = harmless recoil bonk (zero damage)

  ; Recoil decrements INPAIN before checking for landing.
  LDA.b INPAIN&$FF : BNE .play_bump_sound
  INC.b INPAIN&$FF

.play_bump_sound
  LDA.b #$05 : STA.w $012E ; Clink/bonk SFX

.do_crash_no_hit
  JSR MapleEvent_TriggerCrash
  RTS

.sep_ret
  SEP #$20
.ret
  RTS
}

MapleEvent_TriggerCrash:
{
  ; Latch detached broom offset just beside crash spot (onscreen)
  LDA.w SprX, X : STA.b $00 : LDA.w SprXH, X : STA.b $01
  LDA.w SprY, X : STA.b $02 : LDA.w SprYH, X : STA.b $03
  REP #$20
  LDA.b $00 : CLC : ADC.w #$0010
  SEP #$20
  STA.l MapleEvent_BroomXLo : XBA : STA.l MapleEvent_BroomXHi
  REP #$20
  LDA.b $02 : CLC : ADC.w #$0004
  SEP #$20
  STA.l MapleEvent_BroomYLo : XBA : STA.l MapleEvent_BroomYHi

  ; Spawn 4 (or 5 at >=2 meetings) tiered collectible drops scattering outward
  JSR MapleEvent_SpawnDrops

  LDA.b #$01 : STA.w SprAction, X
  LDA.b #$38 : STA.w SprTimerA, X
  LDA.b #$10 : STA.w SprTimerF, X

  ; Ambush only: Maple's crash line (0x250). Crash is the first beat of the ambush.
  LDA.l DreamMemoryFlags : BIT.b #!DreamMemory_AmbushActive : BEQ .no_crash_line
    PHX
    %ShowUnconditionalMessage($0250)
    PLX
  .no_crash_line
  RTS
}

; -----------------------------------------------------------------------------
; MapleEvent_TryAmbushTrigger (Act I segment E, Tail Pond return road)
; Sets DebugTrigger = 2 while Link stands in the box and every gate holds, so
; the normal spawn path runs next frame (its gates still apply). Once only:
; DreamMemoryFlags !DreamMemory_AmbushSeen is set at spawn and stops the box.
;   Box: OW screen $2D (Tail Pond), absolute X 2752..2783, Y 2712..2743.
;        That is local (192..223, 152..183) on the grass road east of the
;        Tail Pond cave mouth (entrance 46 at 2672,2704), before the bridge.
;   Gates: Flute >= 1 (ocarina owned), Song of Healing learned (song 1),
;          !DekuVillage_Cursed clear in DekuVillageQuestFlags (curse lifted),
;          !DreamMemory_AmbushSeen clear.
; Entry/exit: M=8, X=slot. Preserves X, Y.
; -----------------------------------------------------------------------------
MapleEvent_TryAmbushTrigger:
{
  LDA.l DreamMemoryFlags : AND.b #!DreamMemory_AmbushSeen : BNE .done
  LDA.b $8A : CMP.b #$2D : BNE .done
  LDA.l Flute : BEQ .done
  LDA.b #$01 : JSL Ocarina_SongLearned_Bank6A : BCC .done
  LDA.l DekuVillageQuestFlags : AND.b #!DekuVillage_Cursed : BNE .done
  REP #$20
  LDA.b $22 : SEC : SBC.w #2752 : CMP.w #32 : BCS .out_sep
  LDA.b $20 : SEC : SBC.w #2712 : CMP.w #32 : BCS .out_sep
  SEP #$20
  LDA.b #$02 : STA.l MapleEvent_DebugTrigger
  RTS
.out_sep
  SEP #$20
.done
  RTS
}

; Tiered drop tables (vanilla collectible sprite IDs $D8..$DF)
MapleEvent_DropTier0: db $D8, $D9, $D9, $DA, $DF ; Heart, 2x Green Rupee, Blue Rupee, Small Magic
MapleEvent_DropTier1: db $D8, $DA, $DB, $DF, $DC ; Heart, Blue Rupee, Red Rupee, Magic, Bomb
MapleEvent_DropVX:    db $EC, $14, $EC, $14, $00
MapleEvent_DropVY:    db $EC, $EC, $14, $14, $18

MapleEvent_SpawnDrops:
{
  ; Safe across Sprite_SpawnDynamically (which clobbers $00-$08) by using $0E/$0F and X/Y cleanly
  LDA.l MapleMeetings : CMP.b #$02 : BCC .four
    LDA.b #$05 : BRA .have_cnt
.four
  LDA.b #$04
.have_cnt
  STA.b $0E ; drop count (4 or 5)
  LDA.b #$00 : STA.b $0F ; loop index
.loop
  LDA.b $0F : CMP.b $0E : BCS .done
  PHX
  TAX
  LDA.l MapleMeetings : BNE .tier1
    LDA.l MapleEvent_DropTier0, X : BRA .spawn
.tier1
  LDA.l MapleEvent_DropTier1, X
.spawn
  PLX
  PHX
  JSL Sprite_SpawnDynamically
  BMI .slot_full

  PLX
  LDA.w SprX, X : STA.w SprX, Y : LDA.w SprXH, X : STA.w SprXH, Y
  LDA.w SprY, X : STA.w SprY, Y : LDA.w SprYH, X : STA.w SprYH, Y
  LDA.b #$08 : STA.w SprHeight, Y
  LDA.b #$18 : STA.w SprTimerF, Y
  LDA.b #$14 : STA.w SprTimerE, Y       ; Brief pickup grace timer
  LDA.b #$FF : STA.w $0B58, Y            ; Standard collectible persist timer
  LDA.w SprDefl, Y : ORA.b #$80 : STA.w SprDefl, Y

  PHX
  LDA.b $0F : TAX
  LDA.l MapleEvent_DropVX, X : STA.w SprXSpeed, Y
  LDA.l MapleEvent_DropVY, X : STA.w SprYSpeed, Y
  TYA
  STA.l MapleEvent_DropSlots, X
  PLX
  BRA .next

.slot_full
  PLX
  PHX
  LDA.b $0F : TAX
  LDA.b #$FF : STA.l MapleEvent_DropSlots, X
  PLX
.next
  INC.b $0F
  BRA .loop
.done
  RTS
}

MapleEvent_StateCrash:
{
  ; Simple bounce to ground
  LDA.w SprHeight, X : CLC : ADC.w SprTimerF, X
  BPL .pos_z
    LDA.b #$00 : STA.w SprHeight, X : STA.w SprTimerF, X
    BRA .tick_timer
.pos_z
  STA.w SprHeight, X
  LDA.w SprTimerF, X : SEC : SBC.b #$02 : STA.w SprTimerF, X

.tick_timer
  INC.w SprFrame, X
  LDA.w SprTimerA, X : BEQ .to_scramble
    DEC.w SprTimerA, X
    RTS
.to_scramble
  LDA.b #$00 : STA.w SprHeight, X : STA.w SprTimerF, X
  LDA.b #$02 : STA.w SprAction, X
  LDA.b #$E0 : STA.w SprTimerA, X
  RTS
}

MapleEvent_StateScramble:
{
  INC.w SprFrame, X
  LDA.w SprTimerA, X : BNE + : BRL .to_recover : +
    DEC.w SprTimerA, X

  ; Find first live spawned collectible drop owned by Maple (X holds slot index 4..0)
  PHX
  LDX.b #4
.find_drop
  LDA.l MapleEvent_DropSlots, X : CMP.b #$10 : BCC + : BRL .next_drop : +
  TAY
  LDA.w SprState, Y : CMP.b #$09 : BNE .drop_gone
  LDA.w SprType, Y : CMP.b #$D8 : BCC .drop_gone
  CMP.b #$E3 : BCS .drop_gone
    ; Live drop in Y, table index in X! Save drop_idx into $0E and restore Maple slot to X.
    STX.b $0E
    PLX                                  ; X = Maple slot, Y = drop slot

    LDA.w SprX, Y : STA.b $00 : LDA.w SprXH, Y : STA.b $01
    LDA.w SprY, Y : STA.b $02 : LDA.w SprYH, Y : STA.b $03
    LDA.w SprX, X : STA.b $06 : LDA.w SprXH, X : STA.b $07
    LDA.w SprY, X : STA.b $08 : LDA.w SprYH, X : STA.b $09
    REP #$20
    LDA.b $00 : SEC : SBC.b $06 : BPL + : EOR.w #$FFFF : INC A : +
    CMP.w #$000C : BCS .chase_it
    LDA.b $02 : SEC : SBC.b $08 : BPL + : EOR.w #$FFFF : INC A : +
    CMP.w #$000C : BCS .chase_it
      SEP #$20
      ; Maple scooped this drop before Link!
      LDA.b #$00 : STA.w SprState, Y
      LDA.b #$1B : STA.w $012F
      PHX
      LDX.b $0E
      LDA.b #$FF : STA.l MapleEvent_DropSlots, X
      PLX
      RTS

.chase_it
    SEP #$20
    LDA.b #$16 : STA.b $04
    JSR MapleEvent_MoveToTarget16
    RTS

.drop_gone
  LDA.b #$FF : STA.l MapleEvent_DropSlots, X
.next_drop
  DEX : BMI + : BRL .find_drop : +
  PLX

.to_recover
  LDA.b #$03 : STA.w SprAction, X
  LDA.b #$5A : STA.w SprTimerA, X
  RTS
}

MapleEvent_StateRecoverBroom:
{
  INC.w SprFrame, X
  LDA.w SprTimerA, X : BEQ .mount_broom
    DEC.w SprTimerA, X

  ; UFO tier skips walking to broom and lifts straight back up
  LDA.w SprMiscB, X : BNE .mount_broom

  LDA.l MapleEvent_BroomXLo : STA.b $00 : LDA.l MapleEvent_BroomXHi : STA.b $01
  LDA.l MapleEvent_BroomYLo : STA.b $02 : LDA.l MapleEvent_BroomYHi : STA.b $03
  LDA.w SprX, X : STA.b $06 : LDA.w SprXH, X : STA.b $07
  LDA.w SprY, X : STA.b $08 : LDA.w SprYH, X : STA.b $09
  REP #$20
  LDA.b $00 : SEC : SBC.b $06 : BPL + : EOR.w #$FFFF : INC A : +
  CMP.w #$000A : BCS .walk_to_broom
  LDA.b $02 : SEC : SBC.b $08 : BPL + : EOR.w #$FFFF : INC A : +
  CMP.w #$000A : BCC .mount_broom_sep

.walk_to_broom
  SEP #$20
  LDA.b #$18 : STA.b $04
  JSR MapleEvent_MoveToTarget16
  RTS

.mount_broom_sep
  SEP #$20
.mount_broom
  ; Complete encounter accounting: MapleMeetings++, MapleKillCount = 0
  LDA.l MapleMeetings : CMP.b #$FF : BEQ +
    INC A : STA.l MapleMeetings
  +
  LDA.b #$00 : STA.l MapleKillCount

  ; Ambush only: Maple's drive-off line (0x251) after the scramble, then fly off.
  LDA.l DreamMemoryFlags : BIT.b #!DreamMemory_AmbushActive : BEQ .no_flyoff_line
    PHX
    %ShowUnconditionalMessage($0251)
    PLX
  .no_flyoff_line

  LDA.b #$04 : STA.w SprAction, X
  LDA.b #$78 : STA.w SprTimerA, X
  LDA.b #$23 : STA.w $012E
  RTS
}

MapleEvent_StateEscape:
{
  INC.w SprFrame, X
  LDA.w SprHeight, X : CMP.b #$40 : BCS +
    INC.w SprHeight, X
  +
  LDA.b #$18 : STA.w SprXSpeed, X
  LDA.b #$EA : STA.w SprYSpeed, X
  LDA.b #$03 : STA.w SprMiscA, X
  JSL Sprite_MoveLong

  LDA.w SprTimerA, X : BEQ .despawn
    DEC.w SprTimerA, X
    ; Also despawn early once well off the right/top edge of viewport
    LDA.w SprX, X : STA.b $00 : LDA.w SprXH, X : STA.b $01
    REP #$20
    LDA.b $00 : SEC : SBC.b $E2 : CMP.w #$0118 : BCS .despawn_sep
    SEP #$20
    RTS

.despawn_sep
  SEP #$20
.despawn
  LDA.b #$00 : STA.w SprState, X
  LDA.b #$3C : STA.l MapleEvent_Cooldown
  JSR MapleEvent_CleanupSlot1AndPalette
  RTS
}

; ==============================================================================
; World-Aware Metasprite OAM Renderer
; Expects DBR=$00, M=8, X=8, X = sprite slot.
; ==============================================================================
MapleEvent_Draw:
{
  LDA.l MapleEvent_VramState : CMP.b #$01 : BEQ +
    RTS
  +
  JSL Sprite_PrepOamCoord : BCC .on_screen
    RTS
.on_screen
  JSL Sprite_OAM_AllocateDeferToPlayer

  ; Save $00-$05 around body+detached drawing so Sprite_DrawShadow aligns cleanly
  LDA.b $00 : PHA : LDA.b $01 : PHA
  LDA.b $02 : PHA : LDA.b $03 : PHA
  LDA.b $04 : PHA : LDA.b $05 : PHA

  ; Base screen XY of Maple ($00-$01 = X, $06-$07 = Y with gentle hover bob)
  LDA.w SprX, X : STA.b $00 : LDA.w SprXH, X : STA.b $01
  LDA.w SprY, X : STA.b $02 : LDA.w SprYH, X : STA.b $03
  LDA.w SprHeight, X : STA.b $04 : STZ.b $05
  REP #$20
  LDA.b $00 : SEC : SBC.b $E2 : STA.b $00
  LDA.b $02 : SEC : SBC.b $E8 : SEC : SBC.b $04 : STA.b $06
  SEP #$20

  ; Subtle +/-1px broom/UFO hover bob during FlyIn & Escape
  LDA.w SprAction, X : BEQ .apply_bob
  CMP.b #$04 : BNE .no_bob
.apply_bob
  LDA.b FrameCounter : AND.b #$10 : BEQ .no_bob
    REP #$20 : DEC.b $06 : SEP #$20
.no_bob

  LDY.b #$00 ; OAM buffer byte offset
  STZ.b $0F  ; piece counter guard (max !MapleEvent_MaxOamPc)

  LDA.l MapleEvent_LastWorld : CMP.b #$40 : BEQ .draw_abyss

  ; --- Light World: Silverbolt MC Maple ---
  JSR MapleEvent_SelectLwPose ; A = pose (0..12), $04 = $00 or $40
  JSR MapleEvent_DrawLwPose

  ; During Crash(1), Scramble(2), RecoverBroom(3), draw detached MC broomstick
  LDA.w SprAction, X : BEQ .lw_done
  CMP.b #$04 : BEQ .lw_done
    JSR MapleEvent_SetBroomBaseXY
    STZ.b $04
    LDA.b #!MapleLw_BroomOnly
    JSR MapleEvent_DrawLwPose
.lw_done
  BRA .draw_shadow

.draw_abyss
  ; --- Eon Abyss: Mister Mike GBC Maple (Core + UFO Tier) ---
  JSR MapleEvent_SelectGbcPose ; A = pose (0..17), $04 = $00 or $40
  JSR MapleEvent_DrawGbcPose

  ; In UFO Flight/Escape, overlay animated Orange Tractor Beam beneath saucer
  LDA.w SprMiscB, X : BEQ .abyss_check_broom
  LDA.w SprAction, X : BEQ .draw_beam
  CMP.b #$04 : BNE .abyss_done
.draw_beam
  STZ.b $04
  LDA.b FrameCounter : LSR #2 : AND.b #$03
  CMP.b #$03 : BNE + : LDA.b #$01 : +
  CLC : ADC.b #!MapleGbc_Beam0
  JSR MapleEvent_DrawGbcPose
  BRA .abyss_done

.abyss_check_broom
  LDA.w SprAction, X : BEQ .abyss_done
  CMP.b #$04 : BEQ .abyss_done
    JSR MapleEvent_SetBroomBaseXY
    STZ.b $04
    LDA.b #!MapleGbc_BroomOnly
    JSR MapleEvent_DrawGbcPose

.abyss_done
.draw_shadow
  PLA : STA.b $05 : PLA : STA.b $04
  PLA : STA.b $03 : PLA : STA.b $02
  PLA : STA.b $01 : PLA : STA.b $00
  JSL Sprite_DrawShadow
  RTS
}

MapleEvent_SetBroomBaseXY:
{
  LDA.l MapleEvent_BroomXLo : STA.b $00 : LDA.l MapleEvent_BroomXHi : STA.b $01
  LDA.l MapleEvent_BroomYLo : STA.b $06 : LDA.l MapleEvent_BroomYHi : STA.b $07
  REP #$20
  LDA.b $00 : SEC : SBC.b $E2 : STA.b $00
  LDA.b $06 : SEC : SBC.b $E8 : STA.b $06
  SEP #$20
  RTS
}

; Out: A = LW pose ID, $04 = flip mask ($00 or $40)
MapleEvent_SelectLwPose:
{
  STZ.b $04
  LDA.w SprAction, X
  BEQ .fly
  CMP.b #$04 : BEQ .fly
  CMP.b #$01 : BEQ .crash

  ; Walk / Scramble / Recover: 4-phase D/U, 2-phase Side + H-flip Right
  LDA.w SprMiscA, X : BEQ .walk_down
  CMP.b #$01 : BEQ .walk_up
  CMP.b #$03 : BNE +
    LDA.b #$40 : STA.b $04
  +
  LDA.w SprFrame, X : AND.b #$08 : BEQ +
    LDA.b #!MapleLw_SideWalk : RTS
  +
  LDA.b #!MapleLw_SideStand : RTS

.walk_down
  LDA.w SprFrame, X : LSR #2 : AND.b #$03
  CMP.b #$01 : BEQ .wd_l
  CMP.b #$03 : BEQ .wd_r
    LDA.b #!MapleLw_DownStand : RTS
.wd_l
  LDA.b #!MapleLw_DownWalkL : RTS
.wd_r
  LDA.b #!MapleLw_DownWalkR : RTS

.walk_up
  LDA.w SprFrame, X : LSR #2 : AND.b #$03
  CMP.b #$01 : BEQ .wu_l
  CMP.b #$03 : BEQ .wu_r
    LDA.b #!MapleLw_UpStand : RTS
.wu_l
  LDA.b #!MapleLw_UpWalkL : RTS
.wu_r
  LDA.b #!MapleLw_UpWalkR : RTS

.fly
  LDA.w SprMiscA, X : BEQ .fly_d
  CMP.b #$01 : BEQ .fly_u
  CMP.b #$03 : BNE +
    LDA.b #$40 : STA.b $04
  +
  LDA.b #!MapleLw_SideBroom : RTS
.fly_d
  LDA.b #!MapleLw_DownBroom : RTS
.fly_u
  LDA.b #!MapleLw_UpBroom : RTS

.crash
  LDA.w SprFrame, X : AND.b #$10 : BEQ +
    LDA.b #$40 : STA.b $04
  +
  LDA.b #!MapleLw_Crash : RTS
}

; Out: A = GBC pose ID, $04 = flip mask ($00 or $40)
MapleEvent_SelectGbcPose:
{
  STZ.b $04
  LDA.w SprAction, X
  BEQ .fly
  CMP.b #$04 : BEQ .fly
  CMP.b #$01 : BEQ .crash
  CMP.b #$02 : BEQ .scramble

  ; Recover: Stand cycle
  LDA.w SprMiscA, X : BEQ .st_d
  CMP.b #$01 : BEQ .st_u
  CMP.b #$03 : BNE +
    LDA.b #$40 : STA.b $04
  +
  LDA.w SprFrame, X : AND.b #$08 : BEQ +
    LDA.b #!MapleGbc_SideStand1 : RTS
  +
  LDA.b #!MapleGbc_SideStand0 : RTS
.st_d
  LDA.b #!MapleGbc_DownStand : RTS
.st_u
  LDA.b #!MapleGbc_UpStand : RTS

.fly
  LDA.w SprMiscB, X : BNE .fly_ufo
  LDA.w SprMiscA, X : BEQ .fb_d
  CMP.b #$01 : BEQ .fb_u
  CMP.b #$03 : BNE +
    LDA.b #$40 : STA.b $04
  +
  LDA.b #!MapleGbc_SideBroom : RTS
.fb_d
  LDA.b #!MapleGbc_DownBroom : RTS
.fb_u
  LDA.b #!MapleGbc_UpBroom : RTS

.fly_ufo
  LDA.w SprMiscA, X : BEQ .ufo_d
  CMP.b #$01 : BEQ .ufo_u
  CMP.b #$03 : BNE +
    LDA.b #$40 : STA.b $04
  +
  LDA.b #!MapleGbc_UfoSide : RTS
.ufo_d
  LDA.b #!MapleGbc_UfoDown : RTS
.ufo_u
  LDA.b #!MapleGbc_UfoUp : RTS

.crash
  LDA.w SprMiscB, X : BEQ +
    LDA.b #!MapleGbc_UfoCrash : RTS
  +
  LDA.b #!MapleGbc_CrashLand : RTS

.scramble
  LDA.w SprMiscA, X : CMP.b #$02 : BCC .scr_d
  CMP.b #$03 : BNE +
    LDA.b #$40 : STA.b $04
  +
  LDA.b #!MapleGbc_ScrambleSide : RTS
.scr_d
  LDA.b #!MapleGbc_ScrambleDown : RTS
}

; Draw pose A from MapleEvent_Lw_PoseOffsets into OAM ($90/$92) advancing Y.
; Entry/Exit: M=8, X=8, DBR=$00, Y = OAM byte offset (preserved/updated).
MapleEvent_DrawLwPose:
{
  PHX
  REP #$30
  AND.w #$00FF : ASL A : TAX
  LDA.l MapleEvent_Lw_PoseOffsets, X : STA.b $02
  SEP #$20
  LDA.b #!MapleEvent_PropNorm : ORA.b $04 : STA.b $05

.piece_loop
  REP #$10
  LDX.b $02
  LDA.l MapleEvent_Lw_PieceTable, X : CMP.b #$80 : BEQ .done
  LDA.b $0F : CMP.b #!MapleEvent_MaxOamPc : BCS .done
  INC.b $0F

  LDA.b $04 : BNE .use_flip
    LDA.l MapleEvent_Lw_PieceTable+0, X : BRA .dx_ready
.use_flip
  LDA.l MapleEvent_Lw_PieceTable+1, X
.dx_ready
  REP #$20
  AND.w #$00FF : BIT.w #$0080 : BEQ + : ORA.w #$FF00 : +
  CLC : ADC.b $00 : STA.b $08
  LDA.l MapleEvent_Lw_PieceTable+2, X
  AND.w #$00FF : BIT.w #$0080 : BEQ + : ORA.w #$FF00 : +
  CLC : ADC.b $06 : STA.b $0A
  SEP #$20

  STZ.b $0C ; always 8x8 tiles
  LDA.l MapleEvent_Lw_PieceTable+4, X : AND.b #$40 : EOR.b $05 : STA.b $0D
  LDA.l MapleEvent_Lw_PieceTable+3, X : STA.b $0E
  INX #5 : STX.b $02
  SEP #$10
  JSR MapleEvent_EmitOam
  BRA .piece_loop
.done
  SEP #$30
  PLX
  RTS
}

; Draw pose A from MapleEvent_Gbc_PoseOffsets into OAM ($90/$92) advancing Y.
; Entry/Exit: M=8, X=8, DBR=$00, Y = OAM byte offset (preserved/updated).
MapleEvent_DrawGbcPose:
{
  PHX
  REP #$30
  AND.w #$00FF : ASL A : TAX
  LDA.l MapleEvent_Gbc_PoseOffsets, X : STA.b $02
  SEP #$20
  LDA.b #!MapleEvent_PropNorm : ORA.b $04 : STA.b $05

.piece_loop
  REP #$10
  LDX.b $02
  LDA.l MapleEvent_Gbc_PieceTable, X : CMP.b #$80 : BEQ .done
  LDA.b $0F : CMP.b #!MapleEvent_MaxOamPc : BCS .done
  INC.b $0F

  LDA.b $04 : BNE .use_flip
    LDA.l MapleEvent_Gbc_PieceTable+0, X : BRA .dx_ready
.use_flip
  LDA.l MapleEvent_Gbc_PieceTable+1, X
.dx_ready
  REP #$20
  AND.w #$00FF : BIT.w #$0080 : BEQ + : ORA.w #$FF00 : +
  CLC : ADC.b $00 : STA.b $08
  LDA.l MapleEvent_Gbc_PieceTable+2, X
  AND.w #$00FF : BIT.w #$0080 : BEQ + : ORA.w #$FF00 : +
  CLC : ADC.b $06 : STA.b $0A
  SEP #$20

  STZ.b $0C
  LDA.l MapleEvent_Gbc_PieceTable+4, X : AND.b #$40 : EOR.b $05 : STA.b $0D
  LDA.l MapleEvent_Gbc_PieceTable+3, X : STA.b $0E
  INX #5 : STX.b $02
  SEP #$10
  JSR MapleEvent_EmitOam
  BRA .piece_loop
.done
  SEP #$30
  PLX
  RTS
}

; Emit one 8x8 OAM entry at ($90), Y / ($92), Y with screen culling.
; Uses $08-$09 (X), $0A-$0B (Y), $0C (size=0), $0D (attr), $0E (chr), $0F preserved!
MapleEvent_EmitOam:
{
  LDA.b $0F : PHA
  LDA.b $09 : BEQ .x_pos
  CMP.b #$FF : BNE .hide_tile
    LDA.b $08 : CMP.b #$F9 : BCC .hide_tile
    STA.b ($90), Y
    LDA.b #$01 : STA.b $0F
    BRA .check_y
.x_pos
  LDA.b $08 : STA.b ($90), Y
  STZ.b $0F
.check_y
  INY
  LDA.b $0B : BNE .hide_y
  LDA.b $0A : CMP.b #$E0 : BCS .hide_y
  STA.b ($90), Y
  BRA .write_chr
.hide_tile
  LDA.b #$00 : STA.b ($90), Y
  INY
.hide_y
  LDA.b #$F0 : STA.b ($90), Y
  STZ.b $0F
.write_chr
  INY
  LDA.b $0E : STA.b ($90), Y
  INY
  LDA.b $0D : STA.b ($90), Y
  PHY
  TYA : LSR #2 : TAY
  LDA.b $0F : STA.b ($92), Y
  PLY
  INY
  PLA : STA.b $0F
  RTS
}

; ==============================================================================
; Compiled 4BPP Sheets & Auto-Generated Metasprite Tables (Bank $74)
; ==============================================================================
incsrc "Data/graphics/npcs/maple_event_tables.asm"

MapleEvent_LwGfxStart:
  incbin "Data/graphics/npcs/maple_event_lw.4bpp"
MapleEvent_LwGfxEnd:
assert MapleEvent_LwGfxEnd-MapleEvent_LwGfxStart == $0800
assert (MapleEvent_LwGfxStart>>16) == ((MapleEvent_LwGfxEnd-1)>>16)

MapleEvent_AbyssGfxStart:
  incbin "Data/graphics/npcs/maple_event_abyss_gbc.4bpp"
MapleEvent_AbyssGfxEnd:
assert MapleEvent_AbyssGfxEnd-MapleEvent_AbyssGfxStart == $0800
assert (MapleEvent_AbyssGfxStart>>16) == ((MapleEvent_AbyssGfxEnd-1)>>16)

MapleEvent_Bank74End:
print "MapleEvent Bank $74 end PC: ", pc, " (", dec(MapleEvent_Bank74End-MapleEvent_Bank74Start), " bytes)"
assert pc() <= $750000, "MapleEvent exceeded Bank $74 ($74B000-$74FFFF)"

pullpc

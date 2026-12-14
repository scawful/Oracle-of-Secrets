; Full-size Manhandla, Mushroom Grotto room $005A.
; The body, four heads and spores use sprite $88. Each head owns its hitbox
; and keeps its parent's slot in SprMiscA. No BG scroll registers are used.
!ManhandlaIntro = 0
!ManhandlaPatrol = 1
!ManhandlaHeadTell = 2
!ManhandlaBloom = 3
!ManhandlaGuard = 4
!ManhandlaRushTell = 5
!ManhandlaRush = 6
!ManhandlaOpen = 7
!ManhandlaSpore = $0A
!ManhandlaNeckStretch = $12
!ManhandlaNeckNearWall = $08
; Warning to release is 36 frames (was 24). CPU harness Tests/d1_manhandla_fairness_check.py:
; a Link on a flank spawn point had only 8 (west) / 14 (east) frames after the cue to start
; walking away; at 36 he has 20 / 26.
!ManhandlaBloomWarn = $66
!ManhandlaBloomRelease = $42
!ManhandlaGuardPieces = 11
!ManhandlaBloomPieces = 18
!ManhandlaBloomUpload = $A0
!ManhandlaBloomReady = $02
!ManhandlaOpenDamage = $04
!ManhandlaGuardGrace = $30 ; guard starts at $40; contact resumes below this

pushpc
!GrottoManhandlaGuard = 0
while !GrottoManhandlaGuard < $2000
  assert read4($3CE000+!GrottoManhandlaGuard) == $00000000, "Grotto Manhandla ROM range is occupied"
  !GrottoManhandlaGuard #= !GrottoManhandlaGuard+4
endwhile
org $3CE000 ; @manifest-org-bank=$3C
GrottoManhandla_CodeStart:

; M/X=8. C=1 only in the exact dungeon room. DBR is a low-WRAM mirror.
GrottoManhandla_IsRoom:
{
  LDA.b $1B : BEQ .other
  LDA.b $A1 : BNE .other
  LDA.b $A0 : CMP.b #$5A : BEQ .yes
  .other
    CLC : RTS
  .yes
    SEC : RTS
}

GrottoManhandla_TryPrep:
{
  JSR GrottoManhandla_IsRoom : BCC .other
  LDA.b #$00 : STA.l GrottoManhandla_VramState
  STZ.w SprAction, X
  STZ.w SprMiscD, X
  STZ.w SprMiscG, X
  LDA.b #!ManhandlaGuardPieces-1 : STA.w SprNbrOAM, X
  LDA.b #$01 : STA.w SprFrame, X
  LDA.b #$2D : STA.w SprHitbox, X     ; persistent core hitbox
  LDA.b #$01 : STA.w SprBump, X
  LDA.b #$80 : STA.w SprDefl, X
  LDA.b #$C0 : STA.w SprGfxProps, X  ; boss death, immune while hidden
  LDA.b #$08 : STA.w SprHealth, X
  SEC
  .other
  RTL
}

; Called before the legacy Manhandla dispatcher. C=1 means this room handled it.
GrottoManhandla_TryRun:
{
  JSR GrottoManhandla_IsRoom : BCC .other
  PHB : PHK : PLB
  LDA.l GrottoManhandla_VramState : BNE .loaded
    LDA.b $11 : BNE .done
    JSR GrottoManhandla_LoadPalette
    LDA.b #$80 : STA.l GrottoManhandla_VramState
    BRA .done

  .loaded
    AND.b #$E0 : CMP.b #$80 : BEQ .done
    LDA.w SprState, X : CMP.b #$06 : BEQ .done ; native head poof owns these frames
    JSR GrottoManhandla_Draw
    JSL Sprite_CheckActive : BCC .done
    LDA.w SprSubtype, X : BEQ .body
    CMP.b #!ManhandlaSpore : BEQ .spore
      JSR GrottoManhandla_Head
      BRA .done
    .spore
      JSR GrottoManhandla_UpdateSpore
      BRA .done
    .body
      JSR GrottoManhandla_Body
  .done
  PLB
  SEC
  .other
  RTL
}

GrottoManhandla_Body:
{
  LDA.w SprAction, X
  JSL JumpTableLocal
  dw GrottoManhandla_Intro
  dw GrottoManhandla_Patrol
  dw GrottoManhandla_HeadTell
  dw GrottoManhandla_Bloom
  dw GrottoManhandla_Guard
  dw GrottoManhandla_RushTell
  dw GrottoManhandla_Rush
  dw GrottoManhandla_Open
}

; SprMiscB: firing slot, SprMiscC: alive head count, SprMiscD: spawn progress.
; SprMiscE: consecutive frames of inhale, SprMiscF: pending bloom spread axis.
; SprMiscG: next glade waypoint.
; SprTimerD: beat timer. Body and head SprFrame are offsets into the OBJ atlas.
GrottoManhandla_Intro:
{
  LDA.w SprMiscD, X : CMP.b #$04 : BCS .delay
    LDA.b #Sprite_Manhandla
    JSL Sprite_SpawnDynamically : BMI .delay
    TXA : STA.w SprMiscA, Y
    LDA.b #$00 : STA.w SprMiscF, Y
    LDA.w SprMiscD, X : INC A : STA.w SprMiscD, X : STA.w SprSubtype, Y
    LDA.b #$08 : STA.w SprNbrOAM, Y     ; three jaw and up to six vine pieces
    LDA.b #$20 : STA.w SprHitbox, Y
    LDA.b #$01 : STA.w SprBump, Y
    STA.w SprPrize, Y                   ; Pack 1 (hearts/rupees) on severed jaws
    LDA.b #$02 : STA.w SprHealth, Y
    LDA.b #$00 : STA.w SprGfxProps, Y ; use the native poof
    LDA.b #$90 : STA.w SprTileDie, Y
    LDA.b #$80 : STA.w SprDefl, Y
    TXA : PHX : TYX : TAY
    JSR GrottoManhandla_PlaceHead
    PLX
    LDA.b #$28 : STA.w SprTimerD, X
    LDA.w SprMiscD, X : CMP.b #$04 : BNE .spawning
      LDA.b #$09 : STA.w $012C ; UW $09 Spire Gale (GBC boss theme; SprGfxProps #$C0 hides body from CheckIfScreenIsClear)
    .spawning
    RTS
  .delay
  ; Let Link get out of the south entrance and see the plant before it wakes.
  REP #$20
  LDA.b $20 : CMP.w #$0B88
  SEP #$20
  BCS .done
  LDA.w SprTimerD, X : BNE .done
    LDA.b #$68 : STA.w SprTimerD, X
    LDA.b #$01 : STA.w SprFrame, X
    LDA.b #!ManhandlaPatrol : STA.w SprAction, X
    LDA.b #$2A : JSL Sound_SetSfx3PanLong
  .done
  RTS
}

GrottoManhandla_Patrol:
{
  JSR GrottoManhandla_CountHeads
  LDA.w SprMiscC, X : BEQ GrottoManhandla_StartBloom
  TAY : LDA.w .speeds-1, Y : JSR GrottoManhandla_FollowRoute
  JSL Sprite_CheckDamageToPlayerSameLayer
  LDA.w SprTimerD, X : BNE .done
    JSR GrottoManhandla_PickHead : BCC .done
    LDA.b #!ManhandlaHeadTell : STA.w SprAction, X
    LDA.b #$26 : STA.w SprTimerD, X
    LDA.b #$2A : JSL Sound_SetSfx3PanLong
  .done
  RTS
  .speeds
  db $1C, $19, $16, $14
}

GrottoManhandla_HeadTell:
{
  JSR GrottoManhandla_CountHeads
  LDA.w SprMiscC, X : BEQ GrottoManhandla_StartBloom
  JSL Sprite_CheckDamageToPlayerSameLayer
  LDY.w SprMiscB, X
  JSR GrottoManhandla_IsLiveHead : BCC .reset
  JSR GrottoManhandla_BoomerangHitsHead : BCC .fire
    LDA.b #$20 : STA.w SprTimerC, Y
    LDA.b #$05 : JSL Sound_SetSfx2PanLong
    BRA .reset
  .fire
  LDA.w SprTimerD, X : BNE .done
  JSR GrottoManhandla_IsVisible : BCC .reset
    PHX : TYX
    JSR GrottoManhandla_SpawnSpore
    PLX
  .reset
  LDA.b #!ManhandlaPatrol : STA.w SprAction, X
  LDY.w SprMiscC, X : LDA.w .intervals-1, Y : STA.w SprTimerD, X
  .done
  RTS
  .intervals
  db $45, $53, $62, $70
}

GrottoManhandla_StartBloom:
{
  LDA.b #!ManhandlaBloom : STA.w SprAction, X
  LDA.b #$38 : STA.w SprTimerD, X
  LDA.b #!ManhandlaBloomUpload : STA.l GrottoManhandla_VramState
  LDA.b #$35 : JSL Sound_SetSfx2PanLong
  RTS
}

GrottoManhandla_Bloom:
{
  LDA.w SprTimerD, X : CMP.b #$1C : BCS .done
  LDA.l GrottoManhandla_VramState : CMP.b #!ManhandlaBloomReady : BNE .done
  JSR GrottoManhandla_ShowBloom
  LDA.w SprTimerD, X : BNE .done
    JSR GrottoManhandla_Expose
  .done
  RTS
}

GrottoManhandla_Guard:
{
  JSR GrottoManhandla_CheckWind : BCS GrottoManhandla_Expose
  LDA.b #$18 : JSR GrottoManhandla_FollowRoute
  ; The petals close around a Link who was striking the core. Give him
  ; the first 16 guard frames to step out before contact hurts again.
  LDA.w SprTimerD, X : CMP.b #!ManhandlaGuardGrace : BCS +
    JSL Sprite_CheckDamageToPlayerSameLayer
  +
  LDA.w SprTimerD, X : BNE .done
    ; Wait for Link to see the tell. Keep moving into view in a scrolling arena.
    TXY
    JSR GrottoManhandla_IsVisible : BCC .done
    LDA.b #!ManhandlaRushTell : STA.w SprAction, X
    LDA.b #$29 : STA.w SprTimerD, X
    LDA.b #$21 : JSL Sound_SetSfx2PanLong
  .done
  RTS
}

GrottoManhandla_RushTell:
{
  JSR GrottoManhandla_CheckWind : BCS GrottoManhandla_Expose
  LDA.w SprTimerD, X : BNE .done
    LDA.b #$24 : JSL Sprite_ApplySpeedTowardsPlayer
    JSR GrottoManhandla_PickBloomAxis
    LDA.b #!ManhandlaRush : STA.w SprAction, X
    LDA.b #$30 : STA.w SprTimerD, X
    LDA.b #$26 : JSL Sound_SetSfx3PanLong
  .done
  RTS
}

GrottoManhandla_Rush:
{
  JSL Sprite_Move
  JSL Sprite_CheckTileCollision : BNE GrottoManhandla_Expose
  JSL Sprite_CheckDamageToPlayerSameLayer
  LDA.w SprTimerD, X : BNE .done
    JSR GrottoManhandla_Expose
  .done
  RTS
}

GrottoManhandla_Expose:
{
  LDA.w SprAction, X : CMP.b #!ManhandlaRush : BEQ +
    STZ.w SprMiscF, X
  +
  LDA.b #!ManhandlaOpen : STA.w SprAction, X
  JSR GrottoManhandla_ShowBloom
  ; Each opening absorbs at most half the core's health, so every clear
  ; passes through at least one charge and spore spread.
  LDA.w SprHealth, X : SEC : SBC.b #!ManhandlaOpenDamage : BCS +
    LDA.b #$00
  +
  STA.w SprMiscA, X
  STZ.w SprMiscE, X
  LDA.b #$68 : STA.w SprTimerD, X
  LDA.b #$80 : STA.w SprGfxProps, X
  LDA.b #$30 : JSL Sound_SetSfx3PanLong
  RTS
}

GrottoManhandla_ShowBloom:
{
  STZ.w SprFrame, X
  LDA.b #!ManhandlaBloomPieces-1 : STA.w SprNbrOAM, X
  RTS
}

GrottoManhandla_Open:
{
  JSL Sprite_DamageFlash_Long
  JSL Sprite_CheckDamageFromPlayer
  ; Vanilla boss explosion and heart-container prize. Use the same body slot;
  ; the room tag consumes the normal prize and unlocks the existing shutters.
  LDA.w SprHealth, X : BEQ .dead
  LDA.w SprState, X : CMP.b #$09 : BNE .dead
  ; SprMiscA is the health floor for this opening. Reaching it shuts the
  ; petals shortly after the hit and drops any spread still pending.
  LDA.w SprHealth, X : CMP.w SprMiscA, X : BEQ .shut
  BCS .spread
  .shut
    STZ.w SprMiscF, X
    LDA.w SprTimerD, X : CMP.b #$10 : BCC .spread
    LDA.b #$10 : STA.w SprTimerD, X
  .spread
  JSR GrottoManhandla_BloomSpread
  LDA.w SprTimerD, X : BNE .done
    LDA.b #$C0 : STA.w SprGfxProps, X
    LDA.b #$01 : STA.w SprFrame, X
    LDA.b #!ManhandlaGuardPieces-1 : STA.w SprNbrOAM, X
    LDA.b #$40 : STA.w SprTimerD, X
    LDA.b #!ManhandlaGuard : STA.w SprAction, X
    ; Return through the central clearing. A charge can end deep in a
    ; glade, and the patrol itself has no tile collision.
    LDA.w SprMiscG, X : ORA.b #$01 : STA.w SprMiscG, X
  .done
  RTS

  .dead
  JSL Sprite_KillFriends
  LDA.b #$50 : STA.w SprTimerA, X
  LDA.b #$13 : STA.w $012C
  LDA.b #$FF : STA.w $0BC0, X
  LDA.b #$04 : STA.w SprState, X
  RTS
}

GrottoManhandla_IsLiveHead:
{
  LDA.w SprState, Y : CMP.b #$09 : BNE .no
  LDA.w SprType, Y : CMP.b #Sprite_Manhandla : BNE .no
  LDA.w SprSubtype, Y : BEQ .no
  CMP.b #$05 : BCS .no
  TXA : CMP.w SprMiscA, Y : BNE .no
  SEC : RTS
  .no
  CLC : RTS
}

GrottoManhandla_CountHeads:
{
  STZ.w SprMiscC, X
  LDY.b #$0F
  .loop
    JSR GrottoManhandla_IsLiveHead : BCC .next
    INC.w SprMiscC, X
  .next
    DEY : BPL .loop
  RTS
}

; Rotate through occupied head slots. Only a visible head can begin a tell.
GrottoManhandla_PickHead:
{
  LDY.w SprMiscB, X
  LDA.b #$10 : STA.b $0D
  .loop
    TYA : DEC A : AND.b #$0F : TAY
    JSR GrottoManhandla_IsLiveHead : BCC .next
    JSR GrottoManhandla_IsVisible : BCS .found
  .next
    DEC.b $0D : BNE .loop
  CLC : RTS
  .found
    TYA : STA.w SprMiscB, X
    SEC : RTS
}

; Test the emitter's actual position against the current camera, with a margin
; for its tell artwork and the HUD. Keeps attacks fair across scroll seams.
GrottoManhandla_IsVisible:
{
  LDA.w SprXH, Y : XBA : LDA.w SprX, Y
  REP #$20
  SEC : SBC.b $E2 : SEC : SBC.w #$0010
  CMP.w #$00E0 : BCS .out
  SEP #$20
  LDA.w SprYH, Y : XBA : LDA.w SprY, Y
  REP #$20
  SEC : SBC.b $E8 : SEC : SBC.w #$0020
  CMP.w #$0098 : BCS .out
  SEP #$20
  SEC : RTS
  .out
  SEP #$20
  CLC : RTS
}

; Check world-space coordinates of boomerang ancilla against the firing bud.
; Preserve Y (the chosen head) and X (the parent) for HeadTell.
GrottoManhandla_BoomerangHitsHead:
{
  LDA.w SprXH, Y : XBA : LDA.w SprX, Y : STA.b $04 : XBA : STA.b $05
  LDA.w SprYH, Y : XBA : LDA.w SprY, Y : STA.b $06 : XBA : STA.b $07
  PHY
  LDY.b #$04
  .scan
    LDA.w AnciType, Y : CMP.b #$05 : BNE .next
    LDA.w AnciXH, Y : XBA : LDA.w AnciX, Y
    REP #$20
    SEC : SBC.b $04 : JSR GrottoManhandla_Abs
    CMP.w #$0012
    SEP #$20
    BCS .next
    LDA.w AnciYH, Y : XBA : LDA.w AnciY, Y
    REP #$20
    SEC : SBC.b $06 : JSR GrottoManhandla_Abs
    CMP.w #$0012
    SEP #$20
    BCC .hit
  .next
    DEY : BPL .scan
    PLY : CLC : RTS
  .hit
    PLY : SEC : RTS
}

; Follow the parent on both sides of each 256px coordinate seam. Only the
; charged head extends. The jaw center is also its damage/contact position.
GrottoManhandla_Head:
{
  LDY.w SprMiscA, X
  LDA.w SprState, Y : CMP.b #$09 : BNE .orphan
  LDA.w SprType, Y : CMP.b #Sprite_Manhandla : BNE .orphan
  LDA.w SprSubtype, Y : BNE .orphan
  JSR GrottoManhandla_PlaceHead
  LDA.w SprAction, Y : BEQ .done
  JSL Sprite_DamageFlash_Long
  JSL Sprite_CheckDamageFromPlayer
  LDA.w SprDeath, X : BMI .done
  LDA.w SprTimerC, X : BNE .done
  JSL Sprite_CheckDamageToPlayerSameLayer
  .done
  RTS
  .orphan
  STZ.w SprState, X
  RTS
}

; In X=head, Y=parent. SprMiscF is the jaw's added reach in pixels.
GrottoManhandla_PlaceHead:
{
  STZ.w SprFrame, X
  STZ.b $0A
  LDA.w SprTimerC, X : BNE .move
  LDA.w SprSubtype, X : ASL #3 : CLC : ADC.b $1A : AND.b #$18 : BNE +
    INC.w SprFrame, X
  +
  LDA.w SprAction, Y : CMP.b #!ManhandlaHeadTell : BNE .move
  TXA : CMP.w SprMiscB, Y : BNE .move
    JSR GrottoManhandla_NeckReach
    STA.b $0A
    LDA.w SprMiscF, X : CMP.b #$08 : BCC .close
      LDA.b #$01 : STA.w SprFrame, X
      BRA .move
  .close
    STZ.w SprFrame, X
  .move
  LDA.w SprMiscF, X : CMP.b $0A : BEQ .position
    BCC .extend
    DEC A : DEC A : BRA .store
  .extend
    INC A : INC A
  .store
    STA.w SprMiscF, X

  .position
  LDA.w SprXH, Y : XBA : LDA.w SprX, Y : STA.b $04 : XBA : STA.b $05
  LDA.w SprYH, Y : XBA : LDA.w SprY, Y : STA.b $06 : XBA : STA.b $07
  LDA.w SprSubtype, X : DEC A : ASL A : TAY
  LDA.w SprMiscF, X : STA.b $0C : STZ.b $0D
  CPY.b #$02 : BEQ .axis
  CPY.b #$04 : BEQ .axis
    REP #$20
    LDA.b $0C : EOR.w #$FFFF : INC A : STA.b $0C
    SEP #$20
  .axis
  TYA : AND.b #$02 : BEQ .vertical
  REP #$20
  LDA.b $04 : CLC : ADC.b $0C : STA.b $04
  BRA .offset
  .vertical
  REP #$20
  LDA.b $06 : CLC : ADC.b $0C : STA.b $06
  .offset
  LDA.b $04 : CLC : ADC.w .x, Y
  SEP #$20
  STA.w SprX, X : XBA : STA.w SprXH, X
  REP #$20
  LDA.b $06 : CLC : ADC.w .y, Y
  SEP #$20
  STA.w SprY, X : XBA : STA.w SprYH, X
  LDY.w SprMiscA, X
  RTS
  .x
  dw 0, 46, 0, -46
  .y
  dw -40, 0, 42, 0
}

; Shorten side attacks in the narrow north glade and at the outer ends
; of the east/west patrol. The other two jaws have clearance on the route.
GrottoManhandla_NeckReach:
{
  LDA.w SprSubtype, X : AND.b #$01 : BNE .full
  LDA.w SprYH, Y : XBA : LDA.w SprY, Y
  REP #$20
  CMP.w #$0AC0
  SEP #$20
  BCC .short
  LDA.w SprXH, Y : XBA : LDA.w SprX, Y
  REP #$20
  CMP.w #$1490 : BCC .edge
  CMP.w #$1568 : BCS .edge
  SEP #$20
  .full
    LDA.b #!ManhandlaNeckStretch : RTS
  .edge
    SEP #$20
  .short
    LDA.b #!ManhandlaNeckNearWall : RTS
}

GrottoManhandla_UpdateSpore:
{
  LDA.w SprTimerD, X : BEQ .gone
  JSR GrottoManhandla_WindHits : BCC .move
    LDA.b #$05 : JSL Sound_SetSfx3PanLong
    BRA .gone
  .move
  JSL Sprite_Move
  JSL Sprite_CheckTileCollision : BNE .gone
  JSL Sprite_CheckDamageToPlayerSameLayer : BCC .done
  .gone
    STZ.w SprState, X
  .done
  RTS
}

GrottoManhandla_CheckWind:
{
  JSR GrottoManhandla_WindHits : BCC .release
  LDA.w $0273 : CMP.b #$02 : BEQ .open
  INC.w SprMiscE, X
  LDA.w SprMiscE, X : CMP.b #$0C
  RTS
  .release
    STZ.w SprMiscE, X
    CLC : RTS
  .open
    SEC : RTS
}

; Signed 16-bit world-space collision. Inhale follows the facing cone; release
; follows the actual travelling blast position, including across 256px seams.
GrottoManhandla_WindHits:
{
  LDA.w SprFloor, X : CMP.b $EE : BEQ + : CLC : RTS : +
  LDA.w $0273 : BNE + : CLC : RTS : +
  LDA.w SprXH, X : XBA : LDA.w SprX, X : STA.b $00 : XBA : STA.b $01
  LDA.w SprYH, X : XBA : LDA.w SprY, X : STA.b $02 : XBA : STA.b $03
  LDA.w $0273 : CMP.b #$02 : BEQ .wave
  REP #$20
  LDA.b $00 : SEC : SBC.b $22 : STA.b $00
  LDA.b $02 : SEC : SBC.b $20 : STA.b $02
  LDA.w $0277 : AND.w #$0006 : TAY
  LDA.b $00 : CPY.b #$04 : BCS .horizontal
    LDA.b $02
  .horizontal
  CPY.b #$00 : BEQ .negative
  CPY.b #$04 : BNE .forward
  .negative
    EOR.w #$FFFF : INC A
  .forward
  CMP.w #$004C : BCS .miss16
  LDA.b $02 : CPY.b #$04 : BCS .perpendicular
    LDA.b $00
  .perpendicular
  JSR GrottoManhandla_Abs
  CMP.w #$001C : BRA .result
  .wave
  REP #$20
  LDA.b $00 : SEC : SBC.w $027B : JSR GrottoManhandla_Abs
  CMP.w #$0018 : BCS .miss16
  LDA.b $02 : SEC : SBC.w $027D : JSR GrottoManhandla_Abs
  CMP.w #$0018
  .result
  BCS .miss16
  SEP #$20
  SEC : RTS
  .miss16
  SEP #$20
  CLC : RTS
}

GrottoManhandla_Abs:
{
  BPL +
    EOR.w #$FFFF : INC A
  +
  RTS
}

; Draw each pose with its actual OBJ count and clip individual pieces
; at the camera edges. Jaws and vine joints keep their own reservations.
GrottoManhandla_Draw:
{
  REP #$20
  LDA.w SprCachedX : SEC : SBC.b $E2 : STA.b $00
  LDA.w SprCachedY : SEC : SBC.b $E8 : STA.b $02
  SEP #$20
  LDA.b $00 : STA.w $0FA8
  LDA.b $02 : STA.w $0FA9

  LDA.b #$37 : STA.b $0B
  LDA.w SprDeath, X : AND.b #$7F : BEQ .pose
  LDA.b $1A : AND.b #$02 : BEQ .pose
    LDA.b #$33 : STA.b $0B
  .pose
  LDA.w SprSubtype, X : BEQ .body
  CMP.b #!ManhandlaSpore : BEQ .spore
    DEC A : ASL A : STA.b $06
    LDA.w SprFrame, X : AND.b #$01 : ORA.b $06 : TAY
    LDA.w .mouth_table, Y : STA.b $06
    LDA.w SprSubtype, X : AND.b #$01 : EOR.b #$01
    CLC : ADC.b #$02
    BRA .draw
  .body
    LDA.w SprAction, X : CMP.b #!ManhandlaRushTell : BEQ .quiver
    LDA.w SprMiscE, X : BNE .quiver
    LDA.w SprAction, X : CMP.b #!ManhandlaOpen : BNE .body_pose
    LDA.w SprMiscF, X : BEQ .body_pose
    LDA.w SprTimerD, X : CMP.b #!ManhandlaBloomWarn+1 : BCS .body_pose
  .quiver
    LDA.b $1A : AND.b #$02 : BEQ .body_pose
      REP #$20
      DEC.b $02
      SEP #$20
  .body_pose
    LDA.w SprFrame, X : BEQ .open
    LDA.b #(.closed_pose-.poses) : STA.b $06
    LDA.b #!ManhandlaGuardPieces : BRA .draw
  .open
    STZ.b $06
    LDA.b #!ManhandlaBloomPieces : BRA .draw
  .spore
    LDA.b #(.spore_0-.poses) : STA.b $06
    LDA.b $1A : AND.b #$04 : BEQ +
      LDA.b #(.spore_1-.poses) : STA.b $06
    +
    LDA.b #$01
  .draw
  STA.b $07
  PHX
  LDX.b $06
  LDY.b #$00
  .piece
    LDA.w .poses, X : PHA
    LDA.w .poses+1, X : STA.b $04
    STZ.b $05
    CMP.b #$80 : BCC +
      DEC.b $05
    +
    PLA : STA.b $08
    STZ.b $09
    CMP.b #$80 : BCC +
      DEC.b $09
    +
    REP #$20
    LDA.b $00 : CLC : ADC.b $08 : STA.b $08
    LDA.b $02 : CLC : ADC.b $04 : STA.b $04
    CLC : ADC.w #$0010 : CMP.w #$00F0
    SEP #$20
    BCS .hide
    REP #$20
    LDA.b $08 : CLC : ADC.w #$0010 : CMP.w #$0110
    SEP #$20
    BCS .hide
      LDA.b $08 : STA.b ($90), Y : INY
      LDA.b $04 : STA.b ($90), Y
      BRA .chr
    .hide
      INY : LDA.b #$F0 : STA.b ($90), Y
    .chr
    INY : LDA.w .poses+2, X : STA.b ($90), Y
    INY : LDA.w .poses+3, X : EOR.b $0B : STA.b ($90), Y
    PHY
    TYA : LSR A : LSR A : TAY
    LDA.b $09 : AND.b #$01 : ORA.b #$02 : STA.b ($92), Y
    PLY : INY
    INX : INX : INX : INX
    DEC.b $07 : BNE .piece
  PLX
  LDA.w SprSubtype, X : BEQ .done
  CMP.b #!ManhandlaSpore : BEQ .done
  JMP GrottoManhandla_DrawNeck
  .done
  RTS

  ; Piece record: signed x, signed y, 16x16 CHR, XOR into priority 3, page 1, OBJ palette 3.
  ; $80-$FF address the dedicated two sheets in sprite Slots 2 and 3.
  .poses
  db -25,-24,$E0,$00,    -9,-24,$E2,$00,      7,-24,$E4,$00,    23,-24,$E6,$00
  db -25, -8,$E8,$00,    -9, -8,$EA,$00,      7, -8,$EC,$00,    23, -8,$EE,$00
  db   39, -8,$C0,$00,  -25,  8,$C2,$00,    -9,  8,$C4,$00,      7,  8,$C6,$00
  db   23,  8,$C8,$00,    39,  8,$CA,$00,  -25, 24,$CC,$00,    -9, 24,$CE,$00
  db     7, 24,$AC,$00,    23, 24,$AE,$00
  .closed_pose
  db -17,-23,$80,$00,   -1,-23,$82,$00,   15,-23,$84,$00,   31,-23,$86,$00
  db -17, -7,$88,$00,   -1, -7,$8A,$00,   15, -7,$8C,$00,   31, -7,$8E,$00
  db -17,  9,$A0,$00,   -1,  9,$A2,$00,   15,  9,$A4,$00
  .spore_0
  db   0,  0,$A8,$00
  .spore_1
  db   0,  0,$AA,$00
  .north_open
  db   0, -8,$C2,$80,   0,  8,$C0,$80
  .north_closed
  db   0, -8,$C6,$80,   0,  8,$C4,$80
  .east_open
  db  -3, -1,$C8,$00,   0,  5,$CA,$00,   3, -5,$CC,$00
  .east_closed
  db  -4, -2,$CE,$00,  -2,  1,$AC,$00,   4, -1,$AE,$00
  .south_open
  db   0, -8,$C0,$00,   0,  8,$C2,$00
  .south_closed
  db   0, -8,$C4,$00,   0,  8,$C6,$00
  .west_open
  db   3, -1,$C8,$40,   0,  5,$CA,$40,  -3, -5,$CC,$40
  .west_closed
  db   4, -2,$CE,$40,   2,  1,$AC,$40,  -4, -1,$AE,$40
  .mouth_table
  db .north_closed-.poses, .north_open-.poses
  db .east_closed-.poses, .east_open-.poses
  db .south_closed-.poses, .south_open-.poses
  db .west_closed-.poses, .west_open-.poses
  assert (.closed_pose-.poses)/4 == !ManhandlaBloomPieces
  assert (.spore_0-.closed_pose)/4 == !ManhandlaGuardPieces
  assert .mouth_table-.poses < 256
}

; Draw the vine back to its attachment point with up to six small OBJ pieces.
; In X=head, Y=next OAM byte. $00/$02 still hold the jaw's screen position.
GrottoManhandla_DrawNeck:
{
  STY.b $0E
  LDA.w SprMiscF, X : STA.b $0F
  LDA.w SprSubtype, X : DEC A : ASL A : TAY
  REP #$20
  LDA.b $00 : CLC : ADC.w .start_x, Y : STA.b $04
  LDA.b $02 : CLC : ADC.w .start_y, Y : STA.b $06
  LDA.w .direction_x, Y : STA.b $08
  LDA.w .direction_y, Y : STA.b $0C
  SEP #$20
  TYA : LSR A : TAY
  LDA.w .length, Y : CLC : ADC.b $0F : STA.b $0F
  LDA.w .tile, Y : STA.b $0A
  LDA.w .flip, Y : EOR.b #$10 : EOR.b $0B : STA.b $0B
  PHX
  LDA.w .bend_start, Y : TAX
  LDY.b $0E

  .joint
    REP #$20
    LDA.b $04 : CLC : ADC.w .bend_x, X : STA.b $00
    LDA.b $06 : CLC : ADC.w .bend_y, X : STA.b $02
    CLC : ADC.w #$0008 : CMP.w #$00E8
    SEP #$20
    BCS .hide
    REP #$20
    LDA.b $00 : CLC : ADC.w #$0008 : CMP.w #$0108
    SEP #$20
    BCS .hide
      LDA.b $00 : STA.b ($90), Y : INY
      LDA.b $02 : STA.b ($90), Y
      BRA .art
    .hide
      INY : LDA.b #$F0 : STA.b ($90), Y
    .art
    INY : LDA.b $0A : STA.b ($90), Y
    INY : LDA.b $0B : STA.b ($90), Y
    PHY
    TYA : LSR A : LSR A : TAY
    LDA.b $01 : AND.b #$01 : STA.b ($92), Y
    PLY : INY

    LDA.b $0F : BEQ .done
    CMP.b #$08 : BCC .short_step
      SBC.b #$08 : STA.b $0F
      LDA.b #$08
      BRA .distance
    .short_step
      STZ.b $0F
    .distance
    ; The last step may be short. The root stays attached at every reach.
    STA.b $00 : STZ.b $01
    REP #$20
    LDA.b $08 : BEQ .y_step : BMI .left
      LDA.b $04 : CLC : ADC.b $00 : STA.b $04 : BRA .next
    .left
      LDA.b $04 : SEC : SBC.b $00 : STA.b $04 : BRA .next
    .y_step
    LDA.b $0C : BMI .up
      LDA.b $06 : CLC : ADC.b $00 : STA.b $06 : BRA .next
    .up
      LDA.b $06 : SEC : SBC.b $00 : STA.b $06
    .next
    SEP #$20
    INX : INX
    BRL .joint
  .done
  PLX
  RTS

  .start_x
  dw 4, -6, 4, 13
  .start_y
  dw 14, 3, -6, 3
  .direction_x
  dw 0, -1, 0, 1
  .direction_y
  dw 1, 0, -1, 0
  .length
  db 11, 16, 16, 16
  .tile
  db $A7, $A6, $A7, $A6
  .flip
  db $80, $00, $00, $40
  .bend_start
  db 0, 12, 24, 36
  .bend_x
  dw 0, -2, -3, -2, 0, 0
  dw 0,  0,  0,  0, 0, 0
  dw 0,  2,  3,  2, 0, 0
  dw 0,  0,  0,  0, 0, 0
  .bend_y
  dw 0,  0,  0,  0, 0, 0
  dw 0, -2, -3, -2, 0, 0
  dw 0,  0,  0,  0, 0, 0
  dw 0,  2,  3,  2, 0, 0
}

GrottoManhandla_LoadPalette:
{
  PHX
  REP #$20
  LDX.b #$1C
  .copy
    LDA.l GrottoManhandla_Palette+2, X
    STA.l PALB_SPR3A+2, X
    STA.l PAL_SPR3A+2, X
    DEX : DEX : BPL .copy
  SEP #$20
  PLX
  INC.b $15
  RTS
}

; M=8, X=16 from MidframeGuards_NmiDispatch.
; One transfer of up to 256 B per VBlank. Never exceed the shared byte budget or
; write PPU registers from active display. Abort on exit, including a reset
; into a non-dungeon module before a subsequent room load.
GrottoManhandla_NmiUpload:
{
  PHP
  JSR GrottoManhandla_IsRoom : BCS .indoors
    LDA.b #$00 : STA.l GrottoManhandla_VramState
  .yield
    PLP : CLC : RTL
  .indoors
  LDA.b $10 : CMP.b #$07 : BNE .yield
  LDA.b $11 : BNE .yield
  REP #$20
  LDA.w #$0100 : JSL NmiArbiter_TrySpend|$800000
  BCS .yield
  LDA.l GrottoManhandla_VramState
  BIT.w #$0020 : BNE .bloom
  AND.w #$000F : XBA : PHA
  LSR A : CLC : ADC.w #$5800 : STA.l $2116
  PLA : CLC : ADC.w #GrottoManhandla_Graphics : STA.l $4302
  LDA.w #$0100
  BRA .transfer

  .bloom
  ; Replace the ten jaw cells. Eight bloom cells and the guard stay resident.
  AND.w #$000F : ASL A
  PHX : TAX
  LDA.l .bloom_vram, X : STA.l $2116
  LDA.l .bloom_source, X : STA.l $4302
  LDA.w #$0100
  CPX.w #$0008 : BCC +
    LSR A
  +
  PLX

  .transfer
  STA.l $4305
  LDA.w #$1801 : STA.l $4300
  SEP #$20
  LDA.b #GrottoManhandla_Graphics>>16 : STA.l $4304
  LDA.b #$01 : STA.l $420B
  LDA.b #$7E : STA.l $4304
  REP #$20
  LDA.w #$0ADC : STA.l $4302
  SEP #$20
  LDA.l GrottoManhandla_VramState : INC A
  CMP.b #$90 : BNE +
    LDA.b #$01
  +
  CMP.b #!ManhandlaBloomUpload+6 : BNE +
    LDA.b #!ManhandlaBloomReady
  +
  STA.l GrottoManhandla_VramState
  PLP : SEC : RTL
  .bloom_vram
  ; Slot 3's first row of 16x16 cells, then both halves of slot 2 cells 14–15.
  dw $5C00, $5C80, $5D00, $5D80, $5AC0, $5BC0
  .bloom_source
  dw GrottoManhandla_BloomTiles+$000, GrottoManhandla_BloomTiles+$100
  dw GrottoManhandla_BloomTiles+$200, GrottoManhandla_BloomTiles+$300
  dw GrottoManhandla_BloomTiles+$400, GrottoManhandla_BloomTiles+$480
}

GrottoManhandla_Palette:
  incbin "../../Data/graphics/editable/manhandla_grotto/manhandla_grotto_yaze_palette.pal"
GrottoManhandla_CodeEnd:
GrottoManhandla_BloomTiles:
  incbin "../../Data/graphics/editable/manhandla_grotto/manhandla_grotto_bloom.4bpp"
assert pc()-GrottoManhandla_BloomTiles == $0500, "Manhandla bloom overlay size changed"
assert pc() <= $3CF000, "Grotto Manhandla code and bloom overlay exceed $3CE000-$3CEFFF"

org $3CF000 ; @manifest-org-bank=$3C
GrottoManhandla_Graphics:
  incbin "../../Data/graphics/editable/manhandla_grotto/manhandla_grotto.4bpp"
GrottoManhandla_GraphicsEnd:
assert pc() == $3D0000, "Grotto Manhandla must occupy exactly two 4BPP slots"
; Between the debug hotkey entry and the loader at $3CB000. The former
; asserts its end at $3CAC00 even when debug tools are enabled.
!GrottoManhandlaPatrolGuard = 0
while !GrottoManhandlaPatrolGuard < $0400
  assert read4($3CAC00+!GrottoManhandlaPatrolGuard) == $00000000, "Grotto Manhandla patrol range is occupied"
  !GrottoManhandlaPatrolGuard #= !GrottoManhandlaPatrolGuard+4
endwhile
org $3CAC00 ; @manifest-org-bank=$3C
GrottoManhandla_PatrolCodeStart:

GrottoManhandla_FollowRoute:
{
  STA.b $0B
  TXY
  JSR GrottoManhandla_IsVisible : BCS +
    LDA.b #$28 : STA.b $0B ; hurry through legs outside the camera
    JSR GrottoManhandla_CutHiddenLeg
  +
  LDA.w SprMiscG, X : ASL A : TAY
  LDA.w SprXH, X : XBA : LDA.w SprX, X
  REP #$20
  STA.b $00
  LDA.w .x, Y : SEC : SBC.b $00
  JSR GrottoManhandla_WaypointSpeed
  STA.w SprXSpeed, X

  LDA.w SprYH, X : XBA : LDA.w SprY, X
  REP #$20
  STA.b $00
  LDA.w .y, Y : SEC : SBC.b $00
  JSR GrottoManhandla_WaypointSpeed
  STA.w SprYSpeed, X
  ORA.w SprXSpeed, X : BNE .move

  LDA.w SprMiscG, X : INC A : AND.b #$07 : STA.w SprMiscG, X
  STZ.w SprXRound, X : STZ.w SprYRound, X
  RTS

  .move
  JSL Sprite_Move
  RTS

  ; West, center, north, center, east, center, south, center.
  ; The return legs keep the body and buds clear of the concave corners.
  .x
  dw $149C, $1500, $1500, $1500, $1564, $1500, $1540, $1500
  .y
  dw $0B00, $0B00, $0AB4, $0B00, $0B00, $0B00, $0B60, $0B00
}

; If already beyond the camera, cut an outward leg on the far side of
; the room. All routes still use the central clearing between glades.
GrottoManhandla_CutHiddenLeg:
{
  LDA.w SprMiscG, X : LSR A : BCS .done ; odd waypoints already lead inward
  TAY : AND.b #$01 : BNE .vertical
  REP #$20
  LDA.b $22 : CMP.w #$1500
  BRA .side
  .vertical
  REP #$20
  LDA.b $20 : CMP.w #$0B00
  .side
  SEP #$20
  BCC .west_or_north
    CPY.b #$02 : BCS .done
    BRA .cut
  .west_or_north
    CPY.b #$02 : BCC .done
  .cut
  INC.w SprMiscG, X
  .done
  RTS
}

; A16 is the signed distance to the waypoint. Return an A8 velocity.
GrottoManhandla_WaypointSpeed:
{
  CLC : ADC.w #$0003 : CMP.w #$0007 : BCC .arrived
  BPL .forward
    SEP #$20
    LDA.b $0B : EOR.b #$FF : INC A : RTS
  .forward
    SEP #$20
    LDA.b $0B : RTS
  .arrived
    SEP #$20
    LDA.b #$00 : RTS
}

GrottoManhandla_PrepareSpore:
{
  LDA.b #Sprite_Manhandla
  JSL Sprite_SpawnDynamically : BMI .none
    LDA.w SprX, X : STA.w SprX, Y
    LDA.w SprXH, X : STA.w SprXH, Y
    LDA.w SprY, X : STA.w SprY, Y
    LDA.w SprYH, X : STA.w SprYH, Y
    LDA.w SprFloor, X : STA.w SprFloor, Y
    LDA.b #!ManhandlaSpore : STA.w SprSubtype, Y
    LDA.b #$00 : STA.w SprNbrOAM, Y : STA.w SprTileDie, Y
    LDA.b #$40 : STA.w SprGfxProps, Y
    LDA.b #$FF : STA.w SprBulletproof, Y
    LDA.b #$24 : STA.w SprHitbox, Y
    LDA.b #$01 : STA.w SprBump, Y
    LDA.b #$58 : STA.w SprTimerD, Y
    SEC : RTS
  .none
  CLC : RTS
}

GrottoManhandla_SpawnSpore:
{
  JSR GrottoManhandla_PrepareSpore : BCC .done
  PHX : TYX
  LDA.b #$1A : JSL Sprite_ApplySpeedTowardsPlayer
  PLX
  LDA.b #$36 : JSL Sound_SetSfx3PanLong
  .done
  RTS
}

; Record the perpendicular axis before a wall collision can clear the rush
; velocity. SprMiscF is 1 for an X spread and 2 for a Y spread.
GrottoManhandla_PickBloomAxis:
{
  LDA.w SprXSpeed, X : BPL +
    EOR.b #$FF : INC A
  +
  STA.b $00
  LDA.w SprYSpeed, X : BPL +
    EOR.b #$FF : INC A
  +
  CMP.b $00
  LDA.b #$01 : BCS +
    INC A
  +
  STA.w SprMiscF, X
  RTS
}

; The first bloom and wind-opened blooms are clear. Only finishing a rush
; primes a spread, with a short warning before the pair leaves the petals.
GrottoManhandla_BloomSpread:
{
  LDA.w SprMiscF, X : BEQ .done
  LDA.w SprTimerD, X : CMP.b #!ManhandlaBloomWarn : BNE .check_release
    LDA.b #$2A : JSL Sound_SetSfx3PanLong
    RTS
  .check_release
  CMP.b #!ManhandlaBloomRelease : BNE .done
  TXY
  JSR GrottoManhandla_IsVisible : BCC .clear
    LDA.b #$00 : JSR GrottoManhandla_SpawnFlank
    LDA.b #$02 : JSR GrottoManhandla_SpawnFlank
    LDA.b #$36 : JSL Sound_SetSfx3PanLong
  .clear
  STZ.w SprMiscF, X
  .done
  RTS
}

; A=0 or 2 picks the sign. The pair crosses the rush line at a fixed
; heading, keeping the original path to the core open for a sword strike.
GrottoManhandla_SpawnFlank:
{
  PHA
  JSR GrottoManhandla_PrepareSpore
  PLA : BCC .done
  CLC : ADC.w SprMiscF, X : DEC A
  PHX : TAX
  LDA.w .dx, X : STA.w SprXSpeed, Y
  LDA.w .dy, X : STA.w SprYSpeed, Y
  LDA.b #$42 : STA.w SprTimerD, Y
  TXA : ASL A : TAX
  LDA.w SprXH, Y : XBA : LDA.w SprX, Y
  REP #$20
  CLC : ADC.w .x, X
  SEP #$20
  STA.w SprX, Y : XBA : STA.w SprXH, Y
  LDA.w SprYH, Y : XBA : LDA.w SprY, Y
  REP #$20
  CLC : ADC.w .y, X
  SEP #$20
  STA.w SprY, Y : XBA : STA.w SprYH, Y
  PLX
  .done
  RTS

  .dx
  db $12, $00, $EE, $00
  .dy
  db $00, $12, $00, $EE
  .x
  dw 32, 0, -26, 0
  .y
  dw 0, 32, 0, -26
}

GrottoManhandla_PatrolCodeEnd:
assert pc() <= $3CB000, "Grotto Manhandla patrol code exceeds $3CAC00-$3CAFFF"

pullpc

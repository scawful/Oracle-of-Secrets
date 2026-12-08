; =============================================================================
; Royal Garrison Wind-Bell Gate (Playable Farore + Gust Jar Puzzle)
; =============================================================================
; Approved Q8 Option A (handoffs/lyra_sea_act23_2026-12-03/ROUTE.md:26-34):
;   - Link and Farore stand on opposite sides of wooden louvers inside the
;     Royal Garrison bell gallery (!GarrisonBell_Room, easily swappable).
;   - Pressing L swaps to Playable Farore in her narrow gallery; stepping onto
;     the floor treadle swings the wooden louvers open (held open indefinitely
;     while she remains on the treadle; stepping off knocks them shut).
;   - Leaving Farore on the treadle and swapping back to Link keeps her seated
;     on the treadle with the louvers open.
;   - Firing a charged, East-directed Gust Jar blast (Tier >= 2) through the
;     open louvers rings the brass bell, latches it on its stay (persisting
;     even after Farore steps off), writes the vanilla room-flag persistence
;     bit (0 new SRAM bytes), and unlocks the shutter/gate.
;   - Weak (Tier 1), off-axis, or closed-louver blasts flutter the near-grille
;     ribbon without latching, leaving both characters in place for another try.
;   - Room exit / reset leaves both characters on accessible ground and
;     preserves the rung bell room-flag across exits and save/reopen.
;
; Bank budget: Bank $2A tail $2AFB00-$2AFFFF (1,280 B, disjoint from Bank $2A
;              Fortress D9 mechanics $2AF820-$2AFAFF and DreamMemory $2AF000-$2AF81F).
; Exclusive WRAM: $7ECFFC-$7ECFFF (4 B; disjoint from $7ECFF7 and $7ECFF8-$7ECFFB).
; =============================================================================

; Easily swappable OOSR v2 room & ExtendedRoomFlags_140 persistence (0 new SRAM):
; Reassigned off $00AD (D5 Glacia Estate Boss Drop Antechamber) & $00C0 (D7 Dragon Ship)
; into dedicated OOSR v2 pair $0147 (Wind-Bell Gallery) + $0148 (Armory Vault).
!GarrisonBell_Room          = $0147
!GarrisonBell_VaultRoom     = $0148
!GarrisonBell_RoomFlagLive  = $20                                             ; $0403 bit 5 (SetRoomFlag)
!GarrisonBell_RoomFlagSram  = $02                                             ; high byte bit 1 ($0403>>4)
!GarrisonBell_RoomSramHi    = $7EF321+((!GarrisonBell_Room-$0140)*2)          ; ExtendedRoomFlags_140[$0147]+1 = $7EF32F

; Exclusive WRAM ($7ECFFC-$7ECFFF, 4 B; Bank $7E offsets $CFFC-$CFFF)
GarrisonBell_State          = $7ECFFC ; bit0=init, bit1=louvers_open, bit2=bell_latched,
                                      ; bit3=ribbon_flutter, bit4=gate_open
GarrisonBell_RoomLo         = $7ECFFD ; last active room low byte ($A0)
GarrisonBell_AnimTimer      = $7ECFFE ; transient flutter / bell-ring feedback countdown
GarrisonBell_Flags          = $7ECFFF ; bit0=on_treadle, bit1=rej_closed, bit2=rej_weak,
                                      ; bit3=rej_offaxis, bit4=bell_hit, bit7=reset_done
assert GarrisonBell_Flags <= $7ECFFF, "GarrisonBell WRAM escaped $7ECFFC-$7ECFFF"

; Bank $7E absolute offsets for compact DBR=$7E access:
!GBellW_State               = $CFFC
!GBellW_RoomLo              = $CFFD
!GBellW_AnimTimer           = $CFFE
!GBellW_Flags               = $CFFF

; State bitmasks (GarrisonBell_State)
!GBellState_Init            = $01
!GBellState_LouversOpen     = $02
!GBellState_BellLatched     = $04
!GBellState_Flutter         = $08
!GBellState_GateOpen        = $10

; Diagnostic / status bitmasks (GarrisonBell_Flags)
!GBellFlag_OnTreadle        = $01
!GBellFlag_RejClosed        = $02
!GBellFlag_RejWeak          = $04
!GBellFlag_RejOffAxis       = $08
!GBellFlag_BellHit          = $10
!GBellFlag_ResetDone        = $80

; Room-local (0..511) accessible ground & puzzle geometry constants (NW quad):
; West/Center solid balcony x=4..18 connects South Exit (14..17,26) <-> Firing Line <-> North Shutter (14..17,4).
; Wall-to-wall Wind-Shaft Chasm x=19..22, y=6..25 separates East Farore balcony x=24..25 (rails x=18,23; wall x=26).
!GBell_LinkSafeLocalX       = $0078 ; Link West/Center firing line (tile_x=15, y=16)
!GBell_LinkSafeLocalY       = $0080
!GBell_FaroreStartLocalX    = $00C0 ; Farore East balcony start (tile_x=24, y=19 — 0px wall clip)
!GBell_FaroreStartLocalY    = $0098

; Floor treadle hitbox (0x0F93 at tile (24,15) = $C0..$CF x $78..$87; Farore feet X+8, Y+14):
!GBell_TreadleMinX          = $00B8
!GBell_TreadleMaxX          = $00D8
!GBell_TreadleMinY          = $0070
!GBell_TreadleMaxY          = $0090

; Wooden louvers (x=19, y=14..17) & hanging brass bell (x=24..26, y=12..14) alignment:
!GBell_RequiredDir          = $06   ; East (!GustJarDir: 0=U, 2=D, 4=L, 6=R)
!GBell_MinBlastTier         = $02   ; Tier 1 = weak flutter; Tier 2/3 = full ring + latch
!GBell_ApertureMinY         = $0060 ; covers hanging bell (y=12..14) & louver aperture (y=14..17)
!GBell_ApertureMaxY         = $0094
!GBell_LouverLocalX         = $0098 ; louver grille X plane (tile_x=19)
!GBell_BellMinX             = $00B0 ; brass bell hit zone beyond open louvers (x=22..29)
!GBell_BellMaxX             = $00E8

; Read-only Gust Jar volatile WRAM (owned by Items/gust_jar.asm, $0273-$027F):
!GBell_GustState            = $0273 ; 0=idle, 1=inhale, 2=blast wave
!GBell_GustTier             = $0276 ; 1, 2, or 3
!GBell_GustDir              = $0277 ; 0=U, 2=D, 4=L, 6=R
!GBell_GustWaveTmr          = $027A ; blast wave countdown frames
!GBell_GustWaveXL           = $027B ; blast wave world X (16-bit)
!GBell_GustWaveYL           = $027D ; blast wave world Y (16-bit)

; Read-only Farore L-swap WRAM (owned by Masks/farore_form.asm):
!GBell_CurrentMask          = $02B2
!GBell_LinkGraphics         = $BC
!GBell_FaroreMaskId         = $0A
!GBell_SwapActive           = $7F5F6F
!GBell_SwapSavedMask        = $7F5F72
!GBell_SwapSavedGfx         = $7F5F73
!GBell_SwapAnchorX          = $7F5F74
!GBell_SwapAnchorY          = $7F5F76

; Audio cues:
!GBell_SfxLouverOpen        = $2B   ; $012F wooden louvers swing open
!GBell_SfxLouverShut        = $2C   ; $012F wooden louvers knock shut
!GBell_SfxRibbonFlutter     = $09   ; $012E ribbon flutter (weak/closed/off-axis)
!GBell_SfxBellRing          = $1B   ; $012F brass bell chime & stay latch

GarrisonBell_CodeStart:

; -----------------------------------------------------------------------------
; GarrisonBell_IsRoom
; Out: C=1 iff indoors ($1B != 0), not D8 ($040C != $04), and 16-bit room
;      $A0/$A1 == !GarrisonBell_Room.
; Preserves 16-bit A (B+A), X, Y, DBR, DP, and all P bits except C.
; -----------------------------------------------------------------------------
GarrisonBell_IsRoom:
{
  PHP : REP #$20 : PHA
  SEP #$20
  LDA.l $7E001B : BEQ .no
  LDA.l $7E040C : CMP.b #$04 : BEQ .no
  REP #$20
  LDA.l $7E00A0 : CMP.w #!GarrisonBell_Room : BNE .no
    PLA : PLP : SEC : RTL
.no
  REP #$20 : PLA : PLP : CLC : RTL
}

; -----------------------------------------------------------------------------
; GarrisonBell_IsBellLatched
; Out: C=1 iff bell is latched on its stay (live state or persistent room flag).
; Preserves 16-bit A, X, Y, DBR, and all P bits except C.
; -----------------------------------------------------------------------------
GarrisonBell_IsBellLatched:
{
  PHP : REP #$20 : PHA
  SEP #$20
  LDA.l GarrisonBell_State : BIT.b #!GBellState_BellLatched : BNE .yes
  LDA.l $7E0403 : BIT.b #!GarrisonBell_RoomFlagLive : BNE .yes
  LDA.l !GarrisonBell_RoomSramHi : BIT.b #!GarrisonBell_RoomFlagSram : BNE .yes
    REP #$20 : PLA : PLP : CLC : RTL
.yes
  REP #$20 : PLA : PLP : SEC : RTL
}

; -----------------------------------------------------------------------------
; GarrisonBell_AreLouversOpen
; Out: C=1 iff wooden louvers are currently open.
; Preserves 16-bit A, X, Y, DBR, and all P bits except C.
; -----------------------------------------------------------------------------
GarrisonBell_AreLouversOpen:
{
  PHP : REP #$20 : PHA
  SEP #$20
  LDA.l GarrisonBell_State : BIT.b #!GBellState_LouversOpen : BNE .yes
    REP #$20 : PLA : PLP : CLC : RTL
.yes
  REP #$20 : PLA : PLP : SEC : RTL
}

; -----------------------------------------------------------------------------
; Shared local helpers (DBR=$7E, M/X=8 unless noted)
; -----------------------------------------------------------------------------
GarrisonBell_PointInTreadle: ; M=16, X=8, $00=localX, $02=localY -> C=1 inside
{
  LDA.b $00
  CMP.w #!GBell_TreadleMinX : BCC .out
  CMP.w #!GBell_TreadleMaxX+1 : BCS .out
  LDA.b $02
  CMP.w #!GBell_TreadleMinY : BCC .out
  CMP.w #!GBell_TreadleMaxY+1 : BCS .out
    SEC : RTS
.out
  CLC : RTS
}

GarrisonBell_PersistFlagLocal: ; M/X=8, DBR=$7E -> sets live $0403 & SRAM flag
{
  LDA.w $0403 : ORA.b #!GarrisonBell_RoomFlagLive : STA.w $0403
  LDA.l !GarrisonBell_RoomSramHi : ORA.b #!GarrisonBell_RoomFlagSram : STA.l !GarrisonBell_RoomSramHi
  RTS
}

GarrisonBell_PlaceFaroreStartLocal: ; M/X=8, DBR=$7E, X=slot, clobbers $00..$03
{
  REP #$20
  LDA.b $22 : AND.w #$FE00 : ORA.w #!GBell_FaroreStartLocalX : STA.b $00
  LDA.b $20 : AND.w #$FE00 : ORA.w #!GBell_FaroreStartLocalY : STA.b $02
  SEP #$20
  LDA.b $00 : STA.w SprX,X
  LDA.b $01 : STA.w SprXH,X
  LDA.b $02 : STA.w SprY,X
  LDA.b $03 : STA.w SprYH,X
  STZ.w SprFloor,X
  STZ.w SprHeight,X
  STZ.w SprMiscA,X
  LDA.b #$01 : STA.w SprMiscB,X
  LDA.b #$02 : STA.l D8Farore_LastDir : STA.w SprMiscC,X
  LDA.b #$06 : STA.w SprGfx,X ; Left Idle facing louvers
  RTS
}

; -----------------------------------------------------------------------------
; GarrisonBell_IsSpriteOnTreadle
; In:  X = sprite slot (0..$0F).
; Out: C=1 iff sprite X feet center (SprX+8, SprY+14) is inside treadle box.
; Preserves A, X, Y, DBR, DP $00..$03, and all P bits except C.
; -----------------------------------------------------------------------------
GarrisonBell_IsSpriteOnTreadle:
{
  PHP : PHB : PEA $7E7E : PLB : PLB
  REP #$20 : PHA
  LDA.b $00 : PHA : LDA.b $02 : PHA
  SEP #$30
  LDA.w SprState,X : BEQ .no
  LDA.w SprMiscB,X : BEQ .no
  REP #$20
  LDA.w SprX,X  : AND.w #$00FF : STA.b $00
  LDA.w SprXH,X : AND.w #$00FF : XBA : ORA.b $00
  CLC : ADC.w #$0008 : AND.w #$01FF : STA.b $00
  LDA.w SprY,X  : AND.w #$00FF : STA.b $02
  LDA.w SprYH,X : AND.w #$00FF : XBA : ORA.b $02
  CLC : ADC.w #$000E : AND.w #$01FF : STA.b $02
  JSR GarrisonBell_PointInTreadle : BCS .yes
.no
  REP #$20 : PLA : STA.b $02 : PLA : STA.b $00 : PLA
  PLB : PLP : CLC : RTL
.yes
  REP #$20 : PLA : STA.b $02 : PLA : STA.b $00 : PLA
  PLB : PLP : SEC : RTL
}

; -----------------------------------------------------------------------------
; GarrisonBell_OnSwapBackLatch / GarrisonBell_OnSwapBackRelease
; Called by D8Farore_CheckPlateAutoLatch when swapping from Farore back to Link.
; No-op outside !GarrisonBell_Room. Preserves X, Y, DBR, P (clobbers A).
; -----------------------------------------------------------------------------
GarrisonBell_OnSwapBackLatch:
{
  PHP : PHB : PEA $7E7E : PLB : PLB
  SEP #$30
  JSL GarrisonBell_IsRoom : BCC .done
  LDA.w !GBellW_State : ORA.b #(!GBellState_Init|!GBellState_LouversOpen) : STA.w !GBellW_State
  LDA.b $A0 : STA.w !GBellW_RoomLo
  LDA.w !GBellW_Flags : ORA.b #!GBellFlag_OnTreadle : STA.w !GBellW_Flags
.done
  PLB : PLP : RTL
}

GarrisonBell_OnSwapBackRelease:
{
  PHP : PHB : PEA $7E7E : PLB : PLB
  SEP #$30
  JSL GarrisonBell_IsRoom : BCC .done
  LDA.w !GBellW_Flags : AND.b #($FF^!GBellFlag_OnTreadle) : STA.w !GBellW_Flags
  LDA.w !GBellW_State : BIT.b #!GBellState_LouversOpen : BEQ .done
    AND.b #($FF^!GBellState_LouversOpen) : STA.w !GBellW_State
    LDA.b #!GBell_SfxLouverShut : STA.w $012F
.done
  PLB : PLP : RTL
}

; -----------------------------------------------------------------------------
; GarrisonBell_InitRoomLocal (DBR=$7E, M/X=8, X = Farore companion slot)
; -----------------------------------------------------------------------------
GarrisonBell_InitRoomLocal:
{
  LDA.b $A0 : STA.w !GBellW_RoomLo
  LDA.b #!GBellState_Init : STA.w !GBellW_State
  STZ.w !GBellW_AnimTimer
  STZ.w !GBellW_Flags

  ; Restore persistent rung bell across room exits and save/reopen.
  LDA.w $0403 : BIT.b #!GarrisonBell_RoomFlagLive : BNE .restore_latched
  LDA.l !GarrisonBell_RoomSramHi : BIT.b #!GarrisonBell_RoomFlagSram : BEQ .check_place
.restore_latched
  JSR GarrisonBell_PersistFlagLocal
  LDA.b #(!GBellState_Init|!GBellState_BellLatched|!GBellState_GateOpen)
  STA.w !GBellW_State
  LDA.w $0468 : ORA.w $068E : ORA.w $0690 : BEQ .shutters_already_open
    STZ.w $0468 : STZ.w $068E : STZ.w $0690
    LDA.b #$05 : STA.b $11 ; reopen trap shutters cleanly on re-entry
.shutters_already_open
  LDA.b #$01 : STA.w $0466

.check_place
  ; If re-entering while still swapped into Farore, reset both actors cleanly.
  LDA.l !GBell_SwapActive : BEQ .check_unplaced
    JSL GarrisonBell_ResetToAccessibleGround
    RTS
.check_unplaced
  CPX.b #$10 : BCS .done
  LDA.w SprState,X : BEQ .done
  LDA.w SprMiscB,X : BNE .done
    JSR GarrisonBell_PlaceFaroreStartLocal
.done
  RTS
}

; -----------------------------------------------------------------------------
; GarrisonBell_Tick
; Main per-frame Wind-Bell Gate state machine.
; In: X = companion Farore sprite slot (0..$0F).
; Preserves X, Y, DBR, P, and DP $00..$03.
; -----------------------------------------------------------------------------
GarrisonBell_Tick:
{
  PHP : PHB : PEA $7E7E : PLB : PLB
  REP #$20 : LDA.b $00 : PHA : LDA.b $02 : PHA
  SEP #$30
  PHX : PHY

  JSL GarrisonBell_IsRoom : BCS .in_room
    BRL .exit
.in_room

  ; Auto-initialize on first entry or room change.
  LDA.w !GBellW_State : BIT.b #!GBellState_Init : BEQ .do_init
  LDA.w !GBellW_RoomLo : CMP.b $A0 : BEQ .init_done
.do_init
  JSR GarrisonBell_InitRoomLocal
.init_done

  ; Tick transient visual/flutter timer.
  LDA.w !GBellW_AnimTimer : BEQ .timer_done
    DEC A : STA.w !GBellW_AnimTimer
    BNE .timer_done
      LDA.w !GBellW_State : AND.b #($FF^!GBellState_Flutter) : STA.w !GBellW_State
.timer_done

  ; --- Step 1: Farore treadle occupancy & wooden louvers ---
  LDA.l !GBell_SwapActive : BEQ .check_companion_treadle
  LDA.w !GBell_CurrentMask : CMP.b #!GBell_FaroreMaskId : BNE .check_companion_treadle
    REP #$20
    LDA.b $22 : CLC : ADC.w #$0008 : AND.w #$01FF : STA.b $00
    LDA.b $20 : CLC : ADC.w #$000E : AND.w #$01FF : STA.b $02
    JSR GarrisonBell_PointInTreadle
    SEP #$20
    BRA .apply_treadle

.check_companion_treadle
  JSL GarrisonBell_IsSpriteOnTreadle : BCS .apply_treadle
  LDA.l D8Farore_HoldActive : BEQ .treadle_off
  LDA.l D8Farore_HoldRoomLo : CMP.b $A0 : BNE .treadle_off
    SEC : BRA .apply_treadle
.treadle_off
  CLC

.apply_treadle
  BCC .not_on_treadle
    LDA.w !GBellW_Flags : ORA.b #!GBellFlag_OnTreadle : STA.w !GBellW_Flags
    LDA.w !GBellW_State : BIT.b #!GBellState_LouversOpen : BNE .louvers_done
      ORA.b #!GBellState_LouversOpen : STA.w !GBellW_State
      LDA.b #!GBell_SfxLouverOpen : STA.w $012F
if defined("CUTSCENE_DIRECTOR_DEFINED")
      PHX : PHY
      LDA.b #!CsEmote_Note : LDY.b #$18 : LDX.b #!CsSlot_Link
      JSL CsDir_SpawnEmote|$800000
      PLY : PLX
endif
      BRA .louvers_done

.not_on_treadle
    LDA.w !GBellW_Flags : AND.b #($FF^!GBellFlag_OnTreadle) : STA.w !GBellW_Flags
    LDA.w !GBellW_State : BIT.b #!GBellState_LouversOpen : BEQ .louvers_done
      AND.b #($FF^!GBellState_LouversOpen) : STA.w !GBellW_State
      LDA.b #!GBell_SfxLouverShut : STA.w $012F
.louvers_done

  ; --- Step 2: Evaluate Link's Gust Jar blast through louvers toward brass bell ---
  LDA.l !GBell_SwapActive : BNE .skip_blast
  LDA.w !GBellW_State : BIT.b #!GBellState_BellLatched : BNE .skip_blast
  LDA.w !GBell_GustState : CMP.b #$02 : BNE .skip_blast
  LDA.w !GBell_GustWaveTmr : BNE .eval_blast
.skip_blast
  BRL .exit
.eval_blast

  LDA.w !GBellW_Flags
  AND.b #($FF^(!GBellFlag_RejClosed|!GBellFlag_RejWeak|!GBellFlag_RejOffAxis|!GBellFlag_BellHit))
  STA.w !GBellW_Flags

  REP #$20
  LDA.w !GBell_GustWaveXL : AND.w #$01FF : STA.b $00
  LDA.w !GBell_GustWaveYL : AND.w #$01FF : STA.b $02
  SEP #$20

  ; 2a. Direction & vertical aperture alignment check.
  LDA.w !GBell_GustDir : CMP.b #!GBell_RequiredDir : BEQ + : JMP .rej_offaxis : +
  REP #$20
  LDA.b $02
  CMP.w #!GBell_ApertureMinY : BCC .rej_offaxis16
  CMP.w #!GBell_ApertureMaxY+1 : BCS .rej_offaxis16

  ; 2b. Check if wave reached the wooden louver plane yet.
  LDA.b $00
  CMP.w #!GBell_LouverLocalX : BCC .still_approaching
  CMP.w #!GBell_BellMaxX+1 : BCS .still_approaching
  SEP #$20

  ; 2c. Louvers must be open.
  LDA.w !GBellW_State : BIT.b #!GBellState_LouversOpen : BEQ .rej_closed

  ; 2d. Blast must be charged (Tier >= 2); Tier 1 flutters ribbon only.
  LDA.w !GBell_GustTier : CMP.b #!GBell_MinBlastTier : BCC .rej_weak

  ; 2e. Wait until wave crosses open louvers into the brass bell strike zone.
  REP #$20
  LDA.b $00 : CMP.w #!GBell_BellMinX : BCC .still_approaching
  SEP #$20

  ; --- BELL RINGS & LATCHES ON ITS STAY! ---
  LDA.w !GBellW_Flags : ORA.b #!GBellFlag_BellHit : STA.w !GBellW_Flags
  LDA.w !GBellW_State
  AND.b #($FF^!GBellState_Flutter)
  ORA.b #(!GBellState_BellLatched|!GBellState_GateOpen)
  STA.w !GBellW_State
  LDA.b #$3C : STA.w !GBellW_AnimTimer
  LDA.b #!GBell_SfxBellRing : STA.w $012F
if defined("CUTSCENE_DIRECTOR_DEFINED")
  PHX : PHY
  LDA.b #$14 : LDX.b #$0C : LDY.b #$7F ; 20f tremor + 12f warm gold COLDATA chime pulse
  JSL CsDir_TriggerFx|$800000
  LDA.b #!CsEmote_Sparkle : LDY.b #$2C : LDX.b #!CsSlot_Link
  JSL CsDir_SpawnEmote|$800000
  PLY : PLX
endif
  JSR GarrisonBell_PersistFlagLocal
  STZ.w $0468 : STZ.w $068E : STZ.w $0690
  LDA.b #$05 : STA.b $11
  LDA.b #$01 : STA.w $0466
.exit_near
  BRA .exit

.still_approaching
  SEP #$20
  BRA .exit

.rej_offaxis16
  SEP #$20
.rej_offaxis
  LDA.b #!GBellFlag_RejOffAxis : BRA .rej_common
.rej_closed
  LDA.b #!GBellFlag_RejClosed : BRA .rej_common
.rej_weak
  LDA.b #!GBellFlag_RejWeak
.rej_common
  ORA.w !GBellW_Flags : STA.w !GBellW_Flags
  LDA.w !GBellW_State : BIT.b #!GBellState_Flutter : BNE .keep_flutter
    ORA.b #!GBellState_Flutter : STA.w !GBellW_State
    LDA.b #!GBell_SfxRibbonFlutter : STA.w $012E
.keep_flutter
  LDA.b #$12 : STA.w !GBellW_AnimTimer

.exit
  PLY : PLX
  REP #$20 : PLA : STA.b $02 : PLA : STA.b $00
  PLB : PLP : RTL
}

; -----------------------------------------------------------------------------
; GarrisonBell_OnTransitionWait
; Called from D8Farore_OnTransitionWait during room transitions / exits.
; Clears transient Garrison WRAM while preserving persistent room-flag bits.
; -----------------------------------------------------------------------------
GarrisonBell_OnTransitionWait:
{
  PHP : PHB : PEA $7E7E : PLB : PLB
  SEP #$30
  JSL GarrisonBell_IsRoom : BCS .in_garrison
    LDA.w !GBellW_State : BEQ .done
    LDA.w !GBellW_RoomLo : CMP.b #(!GarrisonBell_Room&$FF) : BNE .done
      STZ.w !GBellW_State
      STZ.w !GBellW_AnimTimer
      STZ.w !GBellW_Flags
      LDA.b #$FF : STA.w !GBellW_RoomLo
      BRA .done
.in_garrison
  LDA.b $11 : BEQ .done
  CMP.b #$05 : BEQ .done ; shutter-open animation triggered by bell latch
  ; Module07_14_RecoverFromFall ONLY: restore both actors onto accessible ground
  ; without ever touching Link's coords during doorway wipes ($0F) or stairs ($06/$08).
  CMP.b #$14 : BNE .clear_transient
    JSL GarrisonBell_ResetToAccessibleGround
    BRA .done
.clear_transient
    LDA.w !GBellW_State
    AND.b #(!GBellState_BellLatched|!GBellState_GateOpen)
    STA.w !GBellW_State
    STZ.w !GBellW_AnimTimer
.done
  PLB : PLP : RTL
}

; -----------------------------------------------------------------------------
; GarrisonBell_ResetToAccessibleGround
; Restores Link (West threshold) & Farore (East gallery) to accessible ground,
; exits Playable Farore swap cleanly if active, clears transient louver/hold
; state, and preserves any persistent rung-bell room flag.
; In: X = companion Farore sprite slot (0..$0F, or >= $10 if none).
; -----------------------------------------------------------------------------
GarrisonBell_ResetToAccessibleGround:
{
  PHP : PHB : PEA $7E7E : PLB : PLB
  REP #$20 : LDA.b $00 : PHA : LDA.b $02 : PHA
  SEP #$30
  PHX : PHY

  REP #$20
  LDA.b $22 : AND.w #$FE00 : ORA.w #!GBell_LinkSafeLocalX : STA.b $22
  LDA.b $20 : AND.w #$FE00 : ORA.w #!GBell_LinkSafeLocalY : STA.b $20
  SEP #$20
  STZ.b $EE
  LDA.b #$06 : STA.b $2F ; face East toward louvers & bell

  LDA.l !GBell_SwapActive : BEQ .swap_clean
    LDA.b #$00 : STA.l !GBell_SwapActive
    LDA.l !GBell_SwapSavedMask : STA.w !GBell_CurrentMask
    LDA.l !GBell_SwapSavedGfx : STA.b !GBell_LinkGraphics
    ; Restore Farore SP-6, Link OBJ Page 0 VRAM, and Link SP-7 (same ABI as FaroreSwap_RestoreLink).
    ; Preserve X/Y because vanilla ResetToLinkGraphics/Palette_ArmorAndGloves clobber X/Y.
    PHB : PHX : PHY : PEA $0000 : PLB : PLB
    JSL FaroreSwap_RestoreFaroreAuxPalette
    JSL ResetToLinkGraphics
    JSL Palette_ArmorAndGloves
    SEP #$30 : PLY : PLX : PLB
.swap_clean
  LDA.b $22 : STA.l !GBell_SwapAnchorX
  LDA.b $23 : STA.l !GBell_SwapAnchorX+1
  LDA.b $20 : STA.l !GBell_SwapAnchorY
  LDA.b $21 : STA.l !GBell_SwapAnchorY+1

  CPX.b #$10 : BCS .after_farore
  LDA.w SprState,X : BEQ .after_farore
    JSR GarrisonBell_PlaceFaroreStartLocal
.after_farore

  LDA.b #$00
  STA.l D8Farore_HoldActive
  STA.l D8Farore_HoldTouchGrace
  STA.l D8Farore_StuckTimer
  STZ.w !GBellW_AnimTimer
  LDA.b #!GBellFlag_ResetDone : STA.w !GBellW_Flags

  JSL GarrisonBell_IsBellLatched : BCC .reset_unlatched
    JSR GarrisonBell_PersistFlagLocal
    LDA.b #(!GBellState_Init|!GBellState_BellLatched|!GBellState_GateOpen)
    STA.w !GBellW_State
    BRA .reset_done
.reset_unlatched
  LDA.b #!GBellState_Init : STA.w !GBellW_State
.reset_done
  LDA.b $A0 : STA.w !GBellW_RoomLo

  PLY : PLX
  REP #$20 : PLA : STA.b $02 : PLA : STA.b $00
  PLB : PLP : RTL
}

GarrisonBell_CodeEnd:

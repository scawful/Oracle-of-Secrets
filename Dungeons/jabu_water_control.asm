; =============================================================================
; Inside Lord Jabu-Jabu ($0130..$0134 / $0140..$0144) — OOA 3-Level Water Control,
; 0x131 Valve Pads, Dynamic COLMAPA/B Basins, 0x141 Current Channel & Zora/SwitchHook
; Helpers. Resides strictly in Bank $6C ($6C:B000..$6C:BFFF); 0 bytes in $2B/$2C.
; =============================================================================

!JABU_WATER_DEFINED = 1

pushpc
org $6CB000 ; @manifest-org-bank=$6C

;------------------------------------------------------------------------------
; JabuWater_IsJabuRoom
; Out: C=1 iff indoors ($1B != 0) and $A0 in [$0130..$0134] or [$0140..$0144].
; Preserves A (full 16-bit C), X, Y, DBR, and caller M/X width flags.
;------------------------------------------------------------------------------
JabuWater_IsJabuRoom:
{
  PHP
  REP #$20
  PHA
  SEP #$20
  LDA.b $1B : BEQ .no
  REP #$20
  LDA.b $A0
  CMP.w #$0130 : BCC .no
  CMP.w #$0135 : BCC .yes
  CMP.w #$0140 : BCC .no
  CMP.w #$0145 : BCC .yes
.no
  REP #$20
  PLA
  PLP
  CLC
  RTL
.yes
  REP #$20
  PLA
  PLP
  SEC
  RTL
}

;------------------------------------------------------------------------------
; JabuWater_CheckItemSwitchHook (local M8/X8 helper)
; In:  A = logical item ID ($20 col21 Switch Hook).
; Out: C=1 iff A is an owned Switch Hook, C=0 otherwise. Preserves X, Y, DBR.
;------------------------------------------------------------------------------
JabuWater_CheckItemSwitchHook:
{
if defined("COL21_ITEMS_SRAM_DEFINED")
  CMP.b #$20 : BNE .no
    LDA.l SwitchHookCol21Owned : CMP.b #$01 : BNE .no
    SEC : RTS
endif
.no
  CLC : RTS
}

;------------------------------------------------------------------------------
; JabuWater_IsSwitchHookSelected
; Out: C=1 iff Switch Hook is bound to Y ($0202) or X (ItemBindingSavedX) and owned.
; Preserves X, Y, DBR, caller M/X flags.
;------------------------------------------------------------------------------
JabuWater_IsSwitchHookSelected:
{
  PHP
  REP #$20
  PHA
  SEP #$20
  LDA.l $7E0202
  JSR JabuWater_CheckItemSwitchHook : BCS .yes
  LDA.l ItemBindingSavedX
  JSR JabuWater_CheckItemSwitchHook : BCS .yes
  REP #$20
  PLA
  PLP
  CLC
  RTL
.yes
  REP #$20
  PLA
  PLP
  SEC
  RTL
}

;------------------------------------------------------------------------------
; JabuWater_TrySurfaceSwitchHook_Near (DBR=$07 or Bank$6C, M=8, X=8)
;------------------------------------------------------------------------------
JabuWater_TrySurfaceSwitchHook_Near:
{
  ; 1. Check Y button new press ($F4 bit 6, matching Link_CheckNewY_ButtonPress)
  BIT.b $3A : BVS .chk_x
  LDA.b $F4 : AND.b #$40 : BEQ .chk_x
    LDA.l $7E0202
    JSR JabuWater_CheckItemSwitchHook : BCC .chk_x
    LDA.b #$40 : TSB.b $3A
    LDA.b #$00 : STA.l ItemBindingButton
    BRA .launch

.chk_x
  ; 2. Check X button new press ($F6 bit 6) when Switch Hook is bound to X
  LDA.b $F6 : AND.b #$40 : BEQ .no
    LDA.l ItemBindingSavedX
    JSR JabuWater_CheckItemSwitchHook : BCC .no
    LDA.b #$02 : STA.l ItemBindingButton
    LDA.l ItemBindingSavedX : STA.l ItemBindingLogical
    LDA.b #$0E : STA.l ItemBindingAction

.launch
  LDA.b #$0E : STA.l $7E0303
  STA.l $7E0304
  LDA.b #$00 : STA.l $7E0345
  JSL BeginGoldstarOrHookshot
  SEC
  RTS

.no
  CLC
  RTS
}

;------------------------------------------------------------------------------
; JabuWater_CheckDungeonDive
; Compact Bank-$6C dispatcher called from Masks/zora_mask.asm .dungeon (M=8,X=8,DBR=$07).
; Out: C=1 trigger dungeon dive, C=0 stay on surface (Switch Hook launched or idle).
;------------------------------------------------------------------------------
JabuWater_CheckDungeonDive:
{
  JSL JabuWater_IsJabuRoom : BCC .vanilla_y
    JSR JabuWater_TrySurfaceSwitchHook_Near : BCS .no
    ; On 1F-only builds ($22:FE00 < $8000), 1F Jabu ($0130..$013F) has static
    ; 0x0C9 water with no B1 dive basin — keep A as a clean swim stroke instead
    ; of a 1-frame dive + immediate eject bounce.
    LDA.b $A0 : CMP.b #$40 : BCS .allow_jabu_dive
    REP #$20
    LDA.l ExpandedRooms_ExtHeaderPtrs
    CMP.w #$8000
    SEP #$20
    BCC .no
  .allow_jabu_dive
    LDA.b $F6 : BMI .yes        ; A button new press ($80) dives in Jabu
    BIT.b $3A : BVS .no
    LDA.b $46 : BNE .no
    LDA.b $F4 : AND.b #$40 : BEQ .no
    .yes
    SEC
    RTL

.vanilla_y
  BIT.b $3A : BVS .no
  LDA.b $46 : BNE .no
  JSL ItemBindings_UsePress : BEQ .no
  SEC
  RTL

.no
  CLC
  RTL
}

;------------------------------------------------------------------------------
; JabuWater_CheckDungeonResurface
; Compact Bank-$6C dispatcher called from Masks/zora_mask.asm .dungeon_resurface (M=8,X=8,DBR=$07).
; Out: C=1 resurface, C=0 stay diving. (Jabu uses A so Y/X stay free for Switch Hook.)
;------------------------------------------------------------------------------
JabuWater_CheckDungeonResurface:
{
  JSL JabuWater_IsJabuRoom : BCC .vanilla_y
    LDA.b $F6 : BPL .no
    SEC
    RTL

.vanilla_y
  BIT.b $3A : BVS .no
  LDA.b $46 : BNE .no
  JSL ItemBindings_UsePress : BEQ .no
  LDA.b $3A : AND.b #$BF : STA.b $3A
  SEC
  RTL

.no
  CLC
  RTL
}

;------------------------------------------------------------------------------
; JabuWater_ApplyResurface
; Sets $0345 = 1 and selects $EE = 0 (single-layer Jabu) or 1 (dual-layer DiveGate/D4).
; Entry/Exit: M=8, X=8, DBR=$07.
;------------------------------------------------------------------------------
JabuWater_ApplyResurface:
{
  LDA.b #$01 : STA.w $0345
  JSL JabuWater_IsJabuRoom : BCC .non_jabu
    STZ.b $EE
    RTL
.non_jabu
  LDA.b #$01 : STA.b $EE
  RTL
}

;------------------------------------------------------------------------------
; Basin rectangle table for dynamic 3-level Jabu water ($7F2000 COLMAPA / $7F3000 COLMAPB)
; Format (6 bytes): db room_lo, min_level, x0, y0, width, height
; Rooms $0132, $0133 require JabuWaterLevel >= 2; $0140..$0143 require >= 1.
; Coordinates (0..63 tiles = 8px cells) strictly keep outer walls (0..7 / 56..63),
; door thresholds, chests, and islands dry #$00.
;------------------------------------------------------------------------------
JabuWater_BasinTable:
  ; Rm $0132 (1F Switch Hook Vault): surrounds dry center island x=26..37, y=28..37
  db $32, $02, 10, 20, 44,  8  ; North strip: x=10..53, y=20..27
  db $32, $02, 10, 38, 44, 12  ; South strip: x=10..53, y=38..49
  db $32, $02, 10, 28, 16, 10  ; West strip:  x=10..25, y=28..37
  db $32, $02, 38, 28, 16, 10  ; East strip:  x=38..53, y=28..37
  ; Rm $0133 (1F Pre-Boss Arena)
  db $33, $02, 10, 22, 44, 30  ; x=10..53, y=22..51
  ; Rm $0140 (B1 West Sump): leaves north walkways & south chest platform y=46..55 dry
  db $40, $01, 10, 22, 44, 24  ; x=10..53, y=22..45
  ; Rm $0141 (B1 Current Channel)
  db $41, $01, 10, 22, 44, 30  ; x=10..53, y=22..51
  ; Rm $0142 (B1 Switch-Hook Basin): leaves outer ring & walled east chest alcove (x=38..55) dry
  db $42, $01, 10, 22, 28, 30  ; x=10..37, y=22..51
  ; Rm $0143 (B1 Sunken Conduit)
  db $43, $01, 10, 22, 44, 30  ; x=10..53, y=22..51
  db $FF

;------------------------------------------------------------------------------
; JabuWater_SyncBasins
; Immediately synchronizes $7F2000 (COLMAPA) & $7F3000 (COLMAPB) for the current
; Jabu water-basin room, using a sentinel compare on the first rectangle.
; Called both from JabuWater_Tick and synchronously on Zora dive/resurface.
; Preserves A, X, Y, DBR, D, and M/X flags.
;------------------------------------------------------------------------------
JabuWater_SyncBasins:
{
  PHP
  REP #$30
  PHA : PHX : PHY : PHB : PHD
  LDA.w #$0000 : TCD
  PEA.w $7E7E : PLB : PLB
  REP #$10
  SEP #$20

  LDA.b $1B : BNE +
    BRL .done
  +
  LDA.b $A1 : CMP.b #$01 : BEQ +
    BRL .done
  +
  ; Only run dynamic 3-level B1/1F basin overrides on 1F ($0130..$013F) when
  ; OOSR v2 B1 ($0140) is actually staged ($22:FE00 >= $8000). On 1F-only
  ; builds where $0130..$0134 author static 0x0C9 deep-water moats directly,
  ; leave authored COLMAPA/B intact so JabuWaterLevel==0 does not dry them out.
  LDA.b $A0 : CMP.b #$40 : BCS .allow_basin_sync
  REP #$20
  LDA.l ExpandedRooms_ExtHeaderPtrs
  CMP.w #$8000
  SEP #$20
  BCS .allow_basin_sync
    BRL .done
.allow_basin_sync

  ; Preserve caller's DP $00..$09 before using them as local scratch
  REP #$20
  LDA.b $00 : PHA
  LDA.b $02 : PHA
  LDA.b $04 : PHA
  LDA.b $06 : PHA
  LDA.b $08 : PHA
  SEP #$20

  ; Scan table for first matching room_lo == $A0
  LDX.w #$0000
.find_room
  LDA.l JabuWater_BasinTable,X : CMP.b #$FF : BNE +
    BRL .pop_dp_done
  +
  CMP.b $A0 : BEQ .found_room
  REP #$21
  TXA : ADC.w #$0006 : TAX
  SEP #$20
  BRA .find_room

.found_room
  ; Determine targetA ($00) and targetB ($01) based on JabuWaterLevel & $0AAB diving state
  LDA.l JabuWater_BasinTable+1,X
  CMP.l JabuWaterLevel : BCC .is_flooded : BEQ .is_flooded
    STZ.b $00
    STZ.b $01
    BRA .check_sentinel
.is_flooded
  LDA.b #$08 : STA.b $01        ; COLMAPB = $08 (surface swim / DiveGate_CanSurface)
  LDA.w $0AAB : BEQ .surface_a
    STZ.b $00                   ; COLMAPA = $00 while diving (walkable sea floor)
    BRA .check_sentinel
.surface_a
  LDA.b #$08 : STA.b $00        ; COLMAPA = $08 while on surface

.check_sentinel
  ; Save matched starting table index in $06 (16-bit)
  STX.b $06
  ; Sentinel offset = (y0 << 6) | x0
  REP #$20
  LDA.l JabuWater_BasinTable+3,X : AND.w #$00FF : ASL #6
  STA.b $04
  LDA.l JabuWater_BasinTable+2,X : AND.w #$00FF
  CLC : ADC.b $04
  TAX
  SEP #$20
  LDA.l $7F2000,X : CMP.b $00 : BNE .apply_loop
  LDA.l $7F3000,X : CMP.b $01 : BEQ .pop_dp_done

.apply_loop
  LDX.b $06
.rect_loop
  LDA.l JabuWater_BasinTable,X : CMP.b #$FF : BEQ .pop_dp_done
  CMP.b $A0 : BNE .pop_dp_done
  STX.b $06

  ; Load width -> $02 (16-bit), height -> $08 (8-bit), start offset -> $04 (16-bit)
  LDA.l JabuWater_BasinTable+4,X : STA.b $02 : STZ.b $03
  LDA.l JabuWater_BasinTable+5,X : STA.b $08
  REP #$20
  LDA.l JabuWater_BasinTable+3,X : AND.w #$00FF : ASL #6
  STA.b $04
  LDA.l JabuWater_BasinTable+2,X : AND.w #$00FF
  CLC : ADC.b $04 : STA.b $04
  SEP #$20

  PEA.w $7F7F : PLB : PLB
.row_loop
  LDY.b $04
  LDX.b $02
.col_loop
  LDA.b $00 : STA.w $2000,Y     ; COLMAPA
  LDA.b $01 : STA.w $3000,Y     ; COLMAPB
  INY
  DEX : BNE .col_loop
  REP #$21
  LDA.b $04 : ADC.w #$0040 : STA.b $04
  SEP #$20
  DEC.b $08 : BNE .row_loop

  PEA.w $7E7E : PLB : PLB
  REP #$21
  LDA.b $06 : ADC.w #$0006 : TAX
  SEP #$20
  BRA .rect_loop

.pop_dp_done
  REP #$20
  PLA : STA.b $08
  PLA : STA.b $06
  PLA : STA.b $04
  PLA : STA.b $02
  PLA : STA.b $00
  SEP #$20

.done
  REP #$30
  PLD : PLB : PLY : PLX : PLA : PLP
  RTL
}

;------------------------------------------------------------------------------
; JabuWater_Tick
; Called every frame from D4Water_PlayerControl.
; Handles:
;   1. Room $0131 3-pad Water Valve (Drain=0 / B1=1 / 1F&B1=2)
;   2. Dynamic COLMAPA/B basin updates via JabuWater_SyncBasins
;   3. Cleanup of stale !ZoraDiving when Switch-Hooking onto dry ledges
;   4. Room $0141 Strong Westward Current ($0AB9 = #$83) when flooded
; Preserves all registers and processor state.
;------------------------------------------------------------------------------
JabuWater_Tick:
{
  PHP
  REP #$30
  PHA : PHX : PHY : PHB : PHD
  LDA.w #$0000 : TCD
  PEA.w $7E7E : PLB : PLB
  SEP #$30

  LDA.b $10 : CMP.b #$07 : BEQ +
    BRL .exit
  +
  LDA.b $11 : BEQ +
    BRL .exit
  +
  JSL JabuWater_IsJabuRoom : BCS +
    BRL .exit
  +

  ; --- 1. Room $0131 3-Pad Water Valve Hub -----------------------------------
  ; Only active when OOSR v2 B1 ($0140) is staged ($22:FE00 >= $8000); on
  ; 1F-only builds ($0130..$0134 static water), keep the three north daises
  ; silent so walking across them does not fire phantom chime/water-rush SFX.
  REP #$20
  LDA.b $A0 : CMP.w #$0131 : BNE .after_valves
  LDA.l ExpandedRooms_ExtHeaderPtrs
  CMP.w #$8000 : BCC .after_valves
  SEP #$20
  LDA.b $EE : ORA.b $46 : ORA.b $5D : BNE .after_valves
  REP #$20
  LDA.b $20 : AND.w #$01FF
  CMP.w #$0060 : BCC .after_valves
  CMP.w #$0090 : BCS .after_valves
  LDA.b $22 : AND.w #$01FF
  CMP.w #$0070 : BCC .after_valves
  CMP.w #$00A0 : BCC .pad_drain
  CMP.w #$00E8 : BCC .after_valves
  CMP.w #$0118 : BCC .pad_b1
  CMP.w #$0160 : BCC .after_valves
  CMP.w #$0190 : BCS .after_valves
    SEP #$20 : LDA.b #$02 : BRA .apply_valve
  .pad_drain
    SEP #$20 : LDA.b #$00 : BRA .apply_valve
  .pad_b1
    SEP #$20 : LDA.b #$01

.apply_valve
  CMP.l JabuWaterLevel : BEQ .after_valves
  STA.l JabuWaterLevel
  LDA.b #$25 : STA.w $012F
  LDA.b #$38 : STA.w $012E      ; Water rush SFX matching D4Water_ToggleAndReload

.after_valves
  SEP #$30

  ; --- 2. Synchronize COLMAPA/B flood basins ---------------------------------
  JSL JabuWater_SyncBasins

  ; --- 3. Dry-ledge landing cleanup if diving after Switch Hook swap ---------
  LDA.w $0AAB : BEQ .after_dry_check
  LDA.b $5D : BNE .after_dry_check
  REP #$30
  LDA.b $00 : PHA
  LDA.b $22 : CLC : ADC.w #$0008 : AND.w #$01FF : LSR #3 : STA.b $00
  LDA.b $20 : CLC : ADC.w #$000C : AND.w #$01F8 : ASL #3 : CLC : ADC.b $00 : TAX
  PLA : STA.b $00
  SEP #$20
  LDA.l $7F3000,X : CMP.b #$08 : BEQ .after_dry_check
    STZ.w $0AAB
    STZ.b $5E
    STZ.w $0345
    STZ.w $0351
    LDA.b #$62 : STA.b $9A

.after_dry_check
  SEP #$30

  ; --- 3b. Restore Zora surface swimming after Switch Hook lands in deep water
  LDA.w $0AAB : ORA.b $5D : ORA.w $0345 : ORA.b $46 : ORA.b $6C : ORA.w $0301 : ORA.w $037A : BNE .after_swim_restore
  LDA.w $02B2 : CMP.b #$02 : BNE .after_swim_restore
  REP #$30
  LDA.b $00 : PHA
  LDA.b $22 : CLC : ADC.w #$0008 : AND.w #$01FF : LSR #3 : STA.b $00
  LDA.b $20 : CLC : ADC.w #$000C : AND.w #$01F8 : ASL #3 : CLC : ADC.b $00 : TAX
  PLA : STA.b $00
  SEP #$20
  LDA.l $7F2000,X : CMP.b #$08 : BNE .after_swim_restore
    LDA.b #$04 : STA.b $5D
    LDA.b #$01 : STA.w $0345

.after_swim_restore
  SEP #$30

  ; --- 4. Room $0141 Westward Current Channel ($0AB9 = #$83 when flooded) ----
  REP #$20
  LDA.b $A0 : CMP.w #$0141 : BNE .clear_current
  SEP #$20
  LDA.l JabuWaterLevel : BEQ .clear_current
  LDA.b $5D : CMP.b #$04 : BNE .clear_current
    LDA.b #$83 : STA.w $0AB9
    BRA .exit

.clear_current
  SEP #$20
  LDA.w $0AB9 : BPL .exit       ; only clear bit-7 Jabu/emitter latches inside Jabu
    STZ.w $0AB9

.exit
  REP #$30
  PLD : PLB : PLY : PLX : PLA : PLP
  RTL
}

JabuWater_Bank6C_End:
print "JabuWater Bank6C Free Space ($6CC000): ", dec($6CC000-JabuWater_Bank6C_End), " bytes"
assert pc() <= $6CC000, "JabuWater exceeded $6C:B000..$6C:BFFF slice"

pullpc

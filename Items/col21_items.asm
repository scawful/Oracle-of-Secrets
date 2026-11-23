; =============================================================================
; Col 21 Main Items — Functional Prototypes & Menu/HUD/Ownership Helpers
; =============================================================================
; Logical Item IDs ($1F..$22) occupying col 21 of the 6x4 + Bottles Items Menu:
;   $1F  Clockwork Beetle  (row 11, col 21) — ClockworkBeetleOwned ($7EF45A)
;   $20  Thunder Rod       (row 14, col 21) — ThunderRodOwned      ($7EF45B)
;   $21  Lens of Truth     (row 17, col 21) — LensOfTruthOwned     ($7EF45C)
;   $22  Farore's Wind     (row 20, col 21) — FaroresWindOwned     ($7EF45D)
;                                           + FaroresWindAnchor    ($7EF45E..$7EF465)
;
; Resides in ColorSub-reclaimed Bank $69:C000..$69:FFFF (16 KiB, FastROM $E9).
; Bank $69 (>= $40) does NOT mirror low WRAM ($0000-$1FFF):
;   - Every entry saves caller DBR, switches DBR=$7E when using .w low-WRAM,
;     reads all Bank $69 ROM tables & high WRAM/SRAM via 24-bit .l, and restores
;     exact caller DBR/M/X before RTL.
;   - Zero new bytes added to Bank $2B; minimal hook/table entries in $2D/$2E/$54.
; =============================================================================

pushpc
org $69C000 ; @manifest-org-bank=$69

Col21Items_Bank69Start:

!Col21_MagicWord        = $3231 ; "21" WRAM cold-init sentinel
!Col21_OamAllocC        = $0DBA88 ; vanilla OAM_AllocateFromRegionC (top priority)
!Col21_BeetleMpCost     = $02
!Col21_BeetleFlightMax  = $B4   ; 180 frames (~3s)
!Col21_ThunderMpCost    = $04
!Col21_ThunderFlightMax = $24   ; 36 frames @ 4 px/frame (~144 px)
!Col21_ThunderArcFrames = $0C   ; 12 frames visual chain-lightning flash
!Col21_ThunderArcNorm   = $0030 ; 48 px normal chain-lightning arc radius
!Col21_ThunderArcWet    = $0048 ; 72 px shallow-water / rain chain-lightning arc radius
!Col21_LensDrainPeriod  = $10   ; 16 frames per 1 MP drain
!Col21_FaroreSetMpCost  = $08
!Col21_FaroreWarpMpCost = $04

; =============================================================================
; 1. SHARED 2BPP ICON TILEMAP WORDS & FOOTER LABELS (SINGLE SOURCE OF TRUTH)
; =============================================================================
; Audited 10 dead vanilla 2bpp tiles via Data/graphics/menu_icons.json:
;   $1F Clockwork Beetle (2t H-flip, Pal 5 top / Pal 3 bot): $052, $053
;   $20 Thunder Rod      (4t, Pal 5 TL/TR/BR, Pal 3 BL):     $054, $058, $059, $05B
;   $21 Lens of Truth    (2t H-flip, Pal 3):                 $05C, $05D
;   $22 Farore's Wind    (2t 180-deg HV-flip, Pal 7):        $0A7, $0A9
Col21_IconWords:
  dw $3452, $7452, $2C53, $6C53 ; $1F Clockwork Beetle
  dw $3454, $3458, $2C59, $345B ; $20 Thunder Rod
  dw $2C5C, $6C5C, $2C5D, $6C5D ; $21 Lens of Truth
  dw $3CA7, $3CA9, $FCA9, $FCA7 ; $22 Farore's Wind

; DrawMenuItem tilemap offsets into $7E1108 for col 21 (DrawMenuItem col 17):
;   rows [11, 14, 17, 20] -> DrawMenuItem rows [7, 10, 13, 16]
Col21_MenuOffsets:
  dw (7*64)+(17*2)              ; $1F Clockwork Beetle (row 11, col 21)
  dw (10*64)+(17*2)             ; $20 Thunder Rod      (row 14, col 21)
  dw (13*64)+(17*2)             ; $21 Lens of Truth    (row 17, col 21)
  dw (16*64)+(17*2)             ; $22 Farore's Wind    (row 20, col 21)

pushtable
  'A' = $2550
  'B' = $2551
  'C' = $2552
  'D' = $2553
  'E' = $2554
  'F' = $2555
  'G' = $2556
  'H' = $2557
  'I' = $2558
  'J' = $2559
  'K' = $255A
  'L' = $255B
  'M' = $255C
  'N' = $255D
  'O' = $255E
  'P' = $255F
  'Q' = $2560
  'R' = $2561
  'S' = $2562
  'T' = $2563
  'U' = $2564
  'V' = $2565
  'W' = $2566
  'X' = $2567
  'Y' = $2568
  'Z' = $2569
  '.' = $256A
  ':' = $256B
  '_' = $20F5

; 14-tile (28-byte) centered item footer names for $7E1692..$7E16AD
Col21_ItemNames:
  dw "_CLOCK_BEETLE_"           ; $1F
  dw "_THUNDER_ROD__"           ; $20
  dw "LENS_OF_TRUTH_"           ; $21
  dw "_FARORES_WIND_"           ; $22
pulltable

; =============================================================================
; 2. OWNERSHIP & MENU / HUD DRAWING HELPERS (CALLED FROM $2B/$2D/$2E/$54)
; =============================================================================

; Read raw SRAM ownership/level byte for logical ID A ($01..$22).
; In:  M8/X8, A = logical ID.
; Out: M8/X8, A = raw SRAM byte (0 if out of range). Preserves Y, DBR.
Col21_ReadItemSram_Long:
{
  PHX
  CMP.b #$01 : BCC .zero
  CMP.b #$23 : BCS .zero
  CMP.b #$1F : BCS .sram_f4
    TAX : DEX
    LDA.l Menu_AddressLong, X : TAX
    LDA.l $7EF300, X
    PLX : RTL
  .sram_f4
    SEC : SBC.b #$1F : TAX
    LDA.l ClockworkBeetleOwned, X
    PLX : RTL
  .zero
  LDA.b #$00
  PLX : RTL
}

; Check if ANY logical ID A ($01..$22, including masks) is owned.
; In:  M8/X8, A = logical ID.
; Out: M8/X8, C=1 owned, C=0 unowned. Preserves A, X, Y, DBR.
Col21_AnyItemOwned_Long:
{
  PHA : PHX
  CMP.b #$01 : BCC .no
  CMP.b #$23 : BCS .no
  CMP.b #$1F : BCS .col21
  CMP.b #$1B : BCS .exact1_f3
    TAX : DEX
    LDA.l Menu_AddressLong, X : TAX
    LDA.l $7EF300, X : BEQ .no
    BRA .yes
  .exact1_f3
    TAX : DEX
    LDA.l Menu_AddressLong, X : TAX
    LDA.l $7EF300, X : CMP.b #$01 : BNE .no
    BRA .yes
  .col21
    SEC : SBC.b #$1F : TAX
    LDA.l ClockworkBeetleOwned, X : CMP.b #$01 : BNE .no
  .yes
  PLX : PLA : SEC : RTL
  .no
  PLX : PLA : CLC : RTL
}

; Check if logical ID A is a valid Items-grid item (excludes Equipment masks
; $13..$17 and Garo $1E) AND currently owned.
; In:  M8/X8, A = logical ID.
; Out: M8/X8, C=1 owned grid item, C=0 otherwise. Preserves A, X, Y, DBR.
Col21_GridItemOwned_Long:
{
  CMP.b #$01 : BCC .no
  CMP.b #$23 : BCS .no
  CMP.b #$1E : BEQ .no
  CMP.b #$13 : BCC .chk
  CMP.b #$18 : BCC .no
.chk
  JML Col21_AnyItemOwned_Long|$800000
.no
  CLC : RTL
}

; Draw all 4 col 21 Items-menu icons (or NothingGFX $20F5 when unowned) into
; BG3 menu tilemap buffer $7E1108 + offset.
; In:  M16/X16, any DBR.
; Out: M16/X16, preserves DBR.
Col21_DrawMenuIcons_Long:
{
  PHB : PHP
  SEP #$20
  LDA.b #$7E : PHA : PLB        ; DBR=$7E so STA.w $1108, Y writes $7E1108+Y
  REP #$30
  LDY.w #$0000                  ; item index 0..3
.loop
  TYX
  LDA.l ClockworkBeetleOwned, X : AND.w #$00FF
  CMP.w #$0001 : BNE .blank
  TYA : ASL : TAX
  PHY                           ; save loop index
  LDA.l Col21_MenuOffsets, X : TAY ; Y = tilemap offset
  LDA 1,S : ASL #3 : TAX        ; X = icon table byte offset (0,8,16,24)
  LDA.l Col21_IconWords+0, X : STA.w $1108, Y
  LDA.l Col21_IconWords+2, X : STA.w $110A, Y
  LDA.l Col21_IconWords+4, X : STA.w $1148, Y
  LDA.l Col21_IconWords+6, X : STA.w $114A, Y
  PLY
  BRA .next
.blank
  TYA : ASL : TAX
  PHY
  LDA.l Col21_MenuOffsets, X : TAY
  LDA.w #$20F5
  STA.w $1108, Y : STA.w $110A, Y
  STA.w $1148, Y : STA.w $114A, Y
  PLY
.next
  INY : CPY.w #$0004 : BCC .loop
  PLP : PLB
  RTL
}

; Draw 14-tile footer name for logical ID A ($1F..$22) into $7E1692..$7E16AD
; when owned (exact == 1).
; In:  M8/X8, A = $0202 (>= $1F).
; Out: M8/X8, preserves DBR.
Col21_DrawItemName_Long:
{
  CMP.b #$23 : BCS .done
  SEC : SBC.b #$1F : TAX
  LDA.l ClockworkBeetleOwned, X : CMP.b #$01 : BNE .done
  PHB
  LDA.b #$7E : PHA : PLB        ; DBR=$7E so STA.w $1692, Y writes $7E1692+Y
  ; Offset = idx * 28 = idx*32 - idx*4
  REP #$30
  TXA : AND.w #$00FF
  ASL #2 : STA.b $00            ; $00 = idx * 4
  ASL #3 : SEC : SBC.b $00      ; A = idx * 28
  TAX
  LDY.w #$0000
.copy
  LDA.l Col21_ItemNames, X : STA.w $1692, Y
  INX #2 : INY #2 : CPY.w #$001C : BCC .copy
  SEP #$30
  PLB
.done
  RTL
}

; Draw col 21 item icon into Y-HUD box ($7EC776/$7EC778/$7EC7B6/$7EC7B8).
; In:  M16/X16, X = logical ID ($001F..$0022).
; Out: M16/X16, preserves Y, DBR.
Col21_HudDrawY_Long:
{
  TXA : SEC : SBC.w #$001F : ASL #3 : TAX
  LDA.l Col21_IconWords+0, X : STA.l $7EC776
  LDA.l Col21_IconWords+2, X : STA.l $7EC778
  LDA.l Col21_IconWords+4, X : STA.l $7EC7B6
  LDA.l Col21_IconWords+6, X : STA.l $7EC7B8
  RTL
}

; Draw col 21 item icon into X-HUD box ($7EC770/$7EC772/$7EC7B0/$7EC7B2).
; In:  M16/X16, Y = logical ID ($001F..$0022).
; Out: M16/X16, preserves Y, DBR.
Col21_HudDrawX_Long:
{
  TYA : SEC : SBC.w #$001F : ASL #3 : TAX
  LDA.l Col21_IconWords+0, X : STA.l $7EC770
  LDA.l Col21_IconWords+2, X : STA.l $7EC772
  LDA.l Col21_IconWords+4, X : STA.l $7EC7B0
  LDA.l Col21_IconWords+6, X : STA.l $7EC7B2
  RTL
}

; =============================================================================
; 3. SHARED WRAM INIT, LIFECYCLE HOOKS & RUNTIME UTILITIES
; =============================================================================

; Ensure volatile WRAM block ($7F5FC2..$7F5FE9) is cleanly initialized once.
; In/Out: M8/X8, preserves X, Y, DBR.
Col21_EnsureWramInit:
{
  LDA.l Col21_Magic   : CMP.b #(!Col21_MagicWord&$FF) : BNE .clear
  LDA.l Col21_Magic+1 : CMP.b #(!Col21_MagicWord>>8)  : BNE .clear
    RTS
.clear
  PHX
  LDX.b #(Col21_WramEnd-Col21_WramStart-1)
  LDA.b #$00
.loop
  STA.l Col21_WramStart, X
  DEX : BPL .loop
  LDA.b #(!Col21_MagicWord&$FF) : STA.l Col21_Magic
  LDA.b #(!Col21_MagicWord>>8)  : STA.l Col21_Magic+1
  PLX
  RTS
}

; Called on file load / Save & Quit (Module $05 in SearchForEquippedItem_Override).
; Any widths/DBR; preserves all registers & P.
Col21Items_OnFileLoad:
{
  PHP : PHB : REP #$30 : PHA : PHX : PHY
  SEP #$30
  LDA.b #$7E : PHA : PLB
  ; Restore any saved Lens PPU state if warm-reloading after Save & Quit.
  LDA.l Col21_Magic   : CMP.b #(!Col21_MagicWord&$FF) : BNE .reset_all
  LDA.l Col21_Magic+1 : CMP.b #(!Col21_MagicWord>>8)  : BNE .reset_all
    JSR Col21_DeactivateLens
    JSR Col21_CancelBeetle
.reset_all
  LDX.b #(Col21_WramEnd-Col21_WramStart-1)
  LDA.b #$00
.zero
  STA.l Col21_WramStart, X
  DEX : BPL .zero
  LDA.b #(!Col21_MagicWord&$FF) : STA.l Col21_Magic
  LDA.b #(!Col21_MagicWord>>8)  : STA.l Col21_Magic+1
  REP #$30 : PLY : PLX : PLA : PLB : PLP
  RTL
}

; Called when Pause Menu opens (Menu_InitGraphics). Cancels airborne Beetle
; and restores exact Lens of Truth PPU state before the menu draws.
; Any widths/DBR; preserves all registers & P.
Col21Items_OnMenuOpen:
{
  PHP : PHB : REP #$30 : PHA : PHX : PHY
  SEP #$30
  LDA.b #$7E : PHA : PLB
  JSR Col21_EnsureWramInit
  LDA.l Beetle_Active : BEQ +
    JSR Col21_CancelBeetle
  +
  LDA.l Lens_Active : BEQ +
    JSR Col21_DeactivateLens
  +
  REP #$30 : PLY : PLX : PLA : PLB : PLP
  RTL
}

; Helper: compute current room/area 2-byte stamp into ($00 = lo, $01 = hi).
; Indoors: $00=$A0, $01=1 | (($A1&1)<<1). Outdoors: $00=$8A, $01=0.
; M8/X8, DBR=$7E. Preserves X, Y.
Col21_GetRoomStamp:
{
  LDA.b $1B : BEQ .ow
    LDA.b $A0 : STA.b $00
    LDA.b $A1 : AND.b #$01 : ASL A : ORA.b #$01 : STA.b $01
    RTS
.ow
  LDA.b $8A : STA.b $00
  STZ.b $01
  RTS
}

; Helper: 16-bit absolute value of A. M16.
Col21_Abs16:
{
  BPL + : EOR.w #$FFFF : INC A : +
  RTS
}

; Helper: C=1 if playable gameplay module ($07 dungeon, $09 OW, $0B special OW). M8.
Col21_IsPlayableModule:
{
  LDA.b $10
  CMP.b #$07 : BEQ .ok
  CMP.b #$09 : BEQ .ok
  CMP.b #$0B : BEQ .ok
  CLC : RTS
.ok
  SEC : RTS
}

; Helper: C=1 if sprite Y is a live, damageable enemy (skips harmless/NPCs,
; impervious/bulletproof flags, stationary objects, zero HP, drops/pickups,
; portals, statues, crystal switches, bees).
; In:  M8/X8, DBR=$7E, Y = sprite slot 0..15.
; Out: C=1 damageable enemy, C=0 skip. Preserves X, Y.
Col21_IsDamageableEnemy:
{
  LDA.w SprState, Y
  CMP.b #$09 : BEQ .alive
  CMP.b #$0B : BNE .no
.alive
  LDA.w SprFloor, Y : CMP.b $EE : BNE .no
  LDA.w SprType, Y
  CMP.b #$03 : BEQ .no          ; Portal Rod node
  CMP.b #$1C : BEQ .no          ; Movable statue
  CMP.b #$1E : BEQ .no          ; Crystal switch
  CMP.b #$79 : BEQ .no          ; Wild bee
  CMP.b #$B2 : BEQ .no          ; Friendly bee / Windmill guy
  CMP.b #$D5 : BCS .no          ; Ice block, drops/pickups ($D8..$E5), scenery
  LDA.w SprNbrOAM, Y  : BMI .no             ; bit 7 = harmless / NPC
  LDA.w SprGfxProps, Y : BIT.b #$40 : BNE .no ; bit 6 = impervious / clink
  LDA.w SprProps, Y   : BIT.b #$40 : BNE .no ; bit 6 = impervious to all attacks
  LDA.w SprHitbox, Y  : BIT.b #$40 : BNE .no ; bit 6 = stasis / not alive
  LDA.w SprHealth, Y  : BEQ .no
  SEC : RTS
.no
  CLC : RTS
}

; Helper: apply A points of shock/beetle damage to sprite Y (M8/X8, DBR=$7E).
; Kills cleanly (SprState = #$06) if HP reaches 0, else stuns with recoil.
; In:  A = damage amount, $0E = stun duration ($0B58), Y = sprite slot.
; Out: preserves X, Y.
Col21_DamageAndStunSpriteY:
{
  STA.b $0F
  LDA.w SprHealth, Y : SEC : SBC.b $0F
  BEQ .kill : BCC .kill
    STA.w SprHealth, Y
    LDA.b #$0B : STA.w SprState, Y
    LDA.b $0E  : STA.w SprStunTimer, Y
    LDA.b #$40 : STA.w SprTimerA, Y
    LDA.b #$0C : STA.w SprRecoil, Y
    RTS
.kill
  LDA.b #$00 : STA.w SprHealth, Y
  LDA.b #$06 : STA.w SprState, Y
  RTS
}

; =============================================================================
; 4. MAIN Y / X DISPATCH ENTRY (CALLED FROM $07AF3E WHEN %SelectedItem >= $1F)
; =============================================================================
; In:  M8/X8, A = %SelectedItem() ($1F..$22), DBR=$07 (from Link_HandleYItem).
; Out: M8/X8, DBR restored.
Col21Items_Dispatch:
{
  PHB : PHA
  LDA.b #$7E : PHA : PLB
  JSR Col21_EnsureWramInit

  ; Common activation guards: not already holding Y, not hurt/doorway/submodule.
  BIT.b $3A : BVS .exit_pop
  LDA.b $46 : ORA.b $6C : ORA.b $11 : BNE .exit_pop
  JSR Col21_IsPlayableModule : BCC .exit_pop

  ; Check new Y or X press via unified dual-binding hook (sets A=$40 on press).
  JSL ItemBindings_UsePress
  BEQ .exit_pop

  PLA                           ; A = logical item ID ($1F..$22)
  CMP.b #$1F : BNE + : JSR Col21_UseBeetle      : BRA .done : +
  CMP.b #$20 : BNE + : JSR Col21_UseThunderRod  : BRA .done : +
  CMP.b #$21 : BNE + : JSR Col21_UseLensOfTruth : BRA .done : +
  CMP.b #$22 : BNE .done : JSR Col21_UseFaroresWind
.done
  PLB : RTL
.exit_pop
  PLA : PLB : RTL
}

; =============================================================================
; 5. ITEM $1F — CLOCKWORK BEETLE
; =============================================================================
; Press Y/X: costs 2 MP, launches steerable flying golden scarab from Link's
; facing offset, locks Link in stance ($02E4=1, $50|=1, $3A|=$40) for up to
; 180 frames. D-pad steers 8 directions @ 2 px/frame ignoring pits/water;
; collects overlapping pickups ($D8..$E5), triggers crystal switches ($1E ->
; PEGCOLOR $7EC172), damages/stuns light foes, cancels on B / damage / room
; change / timer expiry.

Col21_SpawnOffX:
  dw  $0000, $0000, $FFF4, $0010 ; Up, Down, Left, Right
Col21_SpawnOffY:
  dw  $FFF4, $0010, $0004, $0004 ; Up, Down, Left, Right

Col21_UseBeetle:
{
  LDA.l ClockworkBeetleOwned : CMP.b #$01 : BNE .reject
  LDA.l Beetle_Active : BNE .reject
  LDA.b $5D : BNE .reject       ; require normal ground stance

  ; Deduct 2 MP (buzz if insufficient).
  LDA.l MagicPower : CMP.b #!Col21_BeetleMpCost : BCS .mp_ok
    LDA.b #$3C : STA.w $012E
.reject
    RTS
.mp_ok
  SEC : SBC.b #!Col21_BeetleMpCost : STA.l MagicPower

  ; Initial spawn at Link facing offset.
  LDA.b $2F : AND.b #$06 : STA.l Beetle_Dir : TAX
  REP #$20
  LDA.b $22 : CLC : ADC.l Col21_SpawnOffX, X : STA.l Beetle_XLo
  LDA.b $20 : CLC : ADC.l Col21_SpawnOffY, X : STA.l Beetle_YLo
  SEP #$20

  JSR Col21_GetRoomStamp
  LDA.b $00 : STA.l Beetle_SavedRoomLo
  LDA.b $01 : STA.l Beetle_SavedRoomHi
  LDA.l CurrentHealth : STA.l Beetle_PrevHp

  LDA.b #!Col21_BeetleFlightMax : STA.l Beetle_Timer
  LDA.b #$00 : STA.l Beetle_Anim
  LDA.b #$01 : STA.l Beetle_Active

  ; Lock Link in stance while steering the beetle.
  LDA.b #$40 : TSB.b $3A
  LDA.b #$01 : TSB.b $50 : STA.w $02E4
  LDA.b #$02 : STA.w $02E3      ; suppress accidental sword swing
  LDA.b #$2C : STA.w $012F      ; SFX3.2C (Bee_Bzzt) clockwork beetle buzz launch
  RTS
}

; Cleanly end Beetle flight and release Link stance lock.
; M8/X8, DBR=$7E. Preserves X, Y.
Col21_CancelBeetle:
{
  LDA.l Beetle_Active : BEQ .done
    LDA.b #$00
    STA.l Beetle_Active
    STA.l Beetle_Timer
    STZ.w $02E4
    LDA.b #$40 : TRB.b $3A
    LDA.b #$01 : TRB.b $50
.done
  RTS
}

; Per-frame Beetle flight & interaction tick (M8/X8, DBR=$7E).
Col21_TickBeetle:
{
  LDA.l Beetle_Active : BNE .running
    RTS
.running
  ; 1. Cancel checks: module, transition, room change, damage, B press, timer.
  JSR Col21_IsPlayableModule : BCC .cancel_near
  LDA.b $11 : ORA.b $46 : BNE .cancel_near
  JSR Col21_GetRoomStamp
  LDA.b $00 : CMP.l Beetle_SavedRoomLo : BNE .cancel_near
  LDA.b $01 : CMP.l Beetle_SavedRoomHi : BNE .cancel_near
  LDA.l CurrentHealth : CMP.l Beetle_PrevHp : BCC .cancel_near
  ; Update PrevHp in case Link collected a heart pickup while flying!
  STA.l Beetle_PrevHp
  LDA.b $F4 : BIT.b #$80 : BEQ .no_b_cancel
    LDA.b #$80 : TRB.b $F4      ; consume B press so Link doesn't swing sword
.cancel_near
    JMP Col21_CancelBeetle
.no_b_cancel
  LDA.l Beetle_Timer : BEQ .cancel_near
  DEC A : STA.l Beetle_Timer
  BEQ .cancel_near

  ; 2. Maintain Link stance lock & advance wing flap animation.
  LDA.b #$01 : TSB.b $50 : STA.w $02E4
  LDA.b #$02 : STA.w $02E3
  LDA.l Beetle_Anim : INC A : STA.l Beetle_Anim

  ; 3. 8-direction D-pad steering @ 2 px/frame (ignores pits & water!).
  ;    $F0 bits: 0=Right, 1=Left, 2=Down, 3=Up
  LDA.b $F0 : AND.b #$0F : BEQ .after_steer
    BIT.b #$01 : BEQ .chk_left
      REP #$20 : LDA.l Beetle_XLo : CLC : ADC.w #$0002 : STA.l Beetle_XLo : SEP #$20
      LDA.b #$06 : STA.l Beetle_Dir
.chk_left
    LDA.b $F0 : BIT.b #$02 : BEQ .chk_down
      REP #$20 : LDA.l Beetle_XLo : SEC : SBC.w #$0002 : STA.l Beetle_XLo : SEP #$20
      LDA.b #$04 : STA.l Beetle_Dir
.chk_down
    LDA.b $F0 : BIT.b #$04 : BEQ .chk_up
      REP #$20 : LDA.l Beetle_YLo : CLC : ADC.w #$0002 : STA.l Beetle_YLo : SEP #$20
      LDA.b #$02 : STA.l Beetle_Dir
.chk_up
    LDA.b $F0 : BIT.b #$08 : BEQ .after_steer
      REP #$20 : LDA.l Beetle_YLo : SEC : SBC.w #$0002 : STA.l Beetle_YLo : SEP #$20
      LDA.b #$00 : STA.l Beetle_Dir
.after_steer

  ; Clamp beetle to visible camera viewport (ScrollX+8..+240, ScrollY+16..+208).
  ; Uses signed delta against bounds so underflow ($FFFE) clamps to lo cleanly.
  REP #$20
  LDA.b $E2 : CLC : ADC.w #$0008 : STA.b $00
  LDA.b $E2 : CLC : ADC.w #$00F0 : STA.b $02
  LDA.l Beetle_XLo : SEC : SBC.b $00 : BPL + : LDA.b $00 : BRA .store_bx : +
  LDA.l Beetle_XLo : SEC : SBC.b $02 : BMI + : LDA.b $02 : BRA .store_bx : +
  LDA.l Beetle_XLo
.store_bx
  STA.l Beetle_XLo

  LDA.b $E8 : CLC : ADC.w #$0010 : STA.b $00
  LDA.b $E8 : CLC : ADC.w #$00D0 : STA.b $02
  LDA.l Beetle_YLo : SEC : SBC.b $00 : BPL + : LDA.b $00 : BRA .store_by : +
  LDA.l Beetle_YLo : SEC : SBC.b $02 : BMI + : LDA.b $02 : BRA .store_by : +
  LDA.l Beetle_YLo
.store_by
  STA.l Beetle_YLo
  SEP #$20

  ; 4. Contact scan vs sprites (pickups $D8..$E5, crystal switches $1E, light foes).
  LDY.b #$0F
.spr_loop
  LDA.w SprState, Y
  CMP.b #$09 : BEQ .spr_alive
  CMP.b #$0B : BEQ .spr_alive
    BRL .spr_next
.spr_alive
  ; Compute 16-bit center distance: |SprX - BeetleX| <= 14
  LDA.w SprX, Y : STA.b $04 : LDA.w SprXH, Y : STA.b $05
  LDA.w SprY, Y : STA.b $06 : LDA.w SprYH, Y : STA.b $07
  REP #$20
  LDA.b $04 : SEC : SBC.l Beetle_XLo : JSR Col21_Abs16
  CMP.w #$000F : BCS .spr_next16
  LDA.b $06 : SEC : SBC.l Beetle_YLo : JSR Col21_Abs16
  CMP.w #$000F : BCS .spr_next16
  SEP #$20

  ; 4a. Floor pickups/drops ($D8..$E5: heart, rupees, bombs, magic, arrows, fairy, keys).
  LDA.w SprType, Y
  CMP.b #$D8 : BCC .not_pickup
  CMP.b #$E6 : BCS .not_pickup
    LDA.b $22 : STA.w SprX, Y  : LDA.b $23 : STA.w SprXH, Y
    LDA.b $20 : STA.w SprY, Y  : LDA.b $21 : STA.w SprYH, Y
    LDA.b $EE : STA.w SprFloor, Y
    LDA.b #$0B : STA.w $012F    ; pickup chime SFX
    BRA .spr_next
.not_pickup

  ; 4b. Crystal Switch ($1E): toggle PEGCOLOR ($7EC172) & bounce beetle cleanly!
  CMP.b #$1E : BNE .not_switch
    LDA.w SprTimerA, Y : BNE .spr_next
    LDA.l $7EC172 : EOR.b #$01 : STA.l $7EC172
    LDA.b #$18 : STA.w SprTimerA, Y
    LDA.b #$25 : STA.w $012F    ; SFX3.25 (Sprite_1E_CrystalSwitch) crystal switch toggle
    JMP Col21_CancelBeetle
.not_switch

  ; 4c. Damageable enemy: deal 2 damage + stun & pop beetle cleanly!
  JSR Col21_IsDamageableEnemy : BCC .spr_next
    LDA.b #$30 : STA.b $0E      ; 48-frame stun
    LDA.b #$02
    JSR Col21_DamageAndStunSpriteY
    LDA.b #$08 : STA.w $012F    ; SFX3.08 (Sprite_ApplyCalculatedDamage) enemy hit
    JMP Col21_CancelBeetle

.spr_next16
  SEP #$20
.spr_next
  DEY : BMI .spr_done
  BRL .spr_loop
.spr_done
  RTS
}

; =============================================================================
; 6. ITEM $20 — THUNDER ROD
; =============================================================================
; Press Y/X: costs 4 MP, launches directional crackling lightning bolt @ 4 px/f
; (~36-frame range). On hitting an enemy: deals 4 shock damage + stun AND arcs
; secondary chain-lightning (3 shock damage + stun) to up to 2 nearby live
; enemies within 48 px (expanded to 72 px in shallow water $5B/$0359/$0345 or rain!).

Col21_UseThunderRod:
{
  LDA.l ThunderRodOwned : CMP.b #$01 : BNE .done
  LDA.l Thunder_Active : CMP.b #$01 : BEQ .done ; one bolt in flight at a time
  LDA.l MagicPower : CMP.b #!Col21_ThunderMpCost : BCS .mp_ok
    LDA.b #$3C : STA.w $012E
    RTS
.mp_ok
  SEC : SBC.b #!Col21_ThunderMpCost : STA.l MagicPower

  LDA.b $2F : AND.b #$06 : STA.l Thunder_Dir : TAX
  REP #$20
  LDA.b $22 : CLC : ADC.l Col21_SpawnOffX, X : STA.l Thunder_XLo
  LDA.b $20 : CLC : ADC.l Col21_SpawnOffY, X : STA.l Thunder_YLo
  SEP #$20

  LDA.b #$00 : STA.l Thunder_ArcCount
  LDA.b #!Col21_ThunderFlightMax : STA.l Thunder_Timer
  LDA.b #$01 : STA.l Thunder_Active
  LDA.b #$26 : STA.w $012F      ; SFX3.26 (AncillaAdd_EtherSpell) electric bolt cast
.done
  RTS
}

; Per-frame Thunder Rod bolt flight & chain-lightning arc tick (M8/X8, DBR=$7E).
Col21_TickThunder:
{
  LDA.l Thunder_Active : BNE .active
    RTS
.active
  CMP.b #$02 : BNE .in_flight
    ; State 2: chain-lightning spark visual countdown.
    LDA.l Thunder_Timer : BEQ .clear
    DEC A : STA.l Thunder_Timer
    BEQ .clear
    RTS
.clear
  LDA.b #$00 : STA.l Thunder_Active : STA.l Thunder_Timer
  RTS

.in_flight
  JSR Col21_IsPlayableModule : BCC .clear
  LDA.b $11 : BNE .clear
  LDA.l Thunder_Timer : BEQ .clear
  DEC A : STA.l Thunder_Timer
  BEQ .clear

  ; Advance bolt 4 px/frame along Thunder_Dir (0=U, 2=D, 4=L, 6=R).
  LDA.l Thunder_Dir
  BEQ .mv_up
  CMP.b #$02 : BEQ .mv_down
  CMP.b #$04 : BEQ .mv_left
    REP #$20 : LDA.l Thunder_XLo : CLC : ADC.w #$0004 : STA.l Thunder_XLo : SEP #$20
    BRA .scan_hit
.mv_left
    REP #$20 : LDA.l Thunder_XLo : SEC : SBC.w #$0004 : STA.l Thunder_XLo : SEP #$20
    BRA .scan_hit
.mv_down
    REP #$20 : LDA.l Thunder_YLo : CLC : ADC.w #$0004 : STA.l Thunder_YLo : SEP #$20
    BRA .scan_hit
.mv_up
    REP #$20 : LDA.l Thunder_YLo : SEC : SBC.w #$0004 : STA.l Thunder_YLo : SEP #$20

.scan_hit
  LDY.b #$0F
.hit_loop
  JSR Col21_IsDamageableEnemy : BCS .hit_dmg_ok
    BRL .hit_next
.hit_dmg_ok
  LDA.w SprX, Y : STA.b $04 : LDA.w SprXH, Y : STA.b $05
  LDA.w SprY, Y : STA.b $06 : LDA.w SprYH, Y : STA.b $07
  REP #$20
  LDA.b $04 : SEC : SBC.l Thunder_XLo : JSR Col21_Abs16
  CMP.w #$000F : BCC + : BRL .hit_next16 : +
  LDA.b $06 : SEC : SBC.l Thunder_YLo : JSR Col21_Abs16
  CMP.w #$000F : BCC + : BRL .hit_next16 : +
  SEP #$20

  ; Primary enemy struck! Save primary slot ($0A) and center ($00/$02).
  STY.b $0A
  LDA.b $04 : STA.b $00 : LDA.b $05 : STA.b $01
  LDA.b $06 : STA.b $02 : LDA.b $07 : STA.b $03
  ; Snap bolt coords to primary target for spark OAM anchor.
  LDA.b $00 : STA.l Thunder_XLo : LDA.b $01 : STA.l Thunder_XHi
  LDA.b $02 : STA.l Thunder_YLo : LDA.b $03 : STA.l Thunder_YHi

  ; Deal 4 primary shock damage + 36-frame stun.
  LDA.b #$24 : STA.b $0E
  LDA.b #$04
  JSR Col21_DamageAndStunSpriteY
  LDA.b #$01 : STA.w $012F      ; SFX3.01 (MagicBat_SpawnLightning) thunderbolt strike

  ; Compute secondary chain-lightning arc radius: 48 px normal, 72 px wet/rain.
  ; Checks $5B (prompt shallow-water/slip), $0359 (TACTSHALLOW), $0345 (DEEPWATER),
  ; and StoryProgress2 !Story2_Part0Storm (rain).
  LDA.b $5B : ORA.w $0359 : ORA.w $0345 : BNE .wet_radius
  LDA.l StoryProgress2 : AND.b #!Story2_Part0Storm : BNE .wet_radius
    REP #$20 : LDA.w #!Col21_ThunderArcNorm : STA.b $0C : SEP #$20
    BRA .do_chain
.wet_radius
    REP #$20 : LDA.w #!Col21_ThunderArcWet  : STA.b $0C : SEP #$20

.do_chain
  LDA.b #$00 : STA.l Thunder_ArcCount
  LDY.b #$0F
.arc_loop
  CPY.b $0A : BNE + : BRL .arc_next : + ; skip primary target
  JSR Col21_IsDamageableEnemy : BCS + : BRL .arc_next : +
  LDA.w SprX, Y : STA.b $04 : LDA.w SprXH, Y : STA.b $05
  LDA.w SprY, Y : STA.b $06 : LDA.w SprYH, Y : STA.b $07
  REP #$20
  LDA.b $04 : SEC : SBC.b $00 : JSR Col21_Abs16
  CMP.b $0C : BEQ + : BCS .arc_next16 : +
  LDA.b $06 : SEC : SBC.b $02 : JSR Col21_Abs16
  CMP.b $0C : BEQ + : BCS .arc_next16 : +
  SEP #$20

  ; Secondary chain-lightning hit! Deal 3 damage + 32-frame stun.
  LDA.b #$20 : STA.b $0E
  LDA.b #$03
  JSR Col21_DamageAndStunSpriteY

  ; Record secondary arc target coords for OAM spark display (up to 2 targets).
  LDA.l Thunder_ArcCount : BNE .store_arc2
    LDA.b $04 : STA.l Thunder_Arc1XLo : LDA.b $05 : STA.l Thunder_Arc1XHi
    LDA.b $06 : STA.l Thunder_Arc1YLo : LDA.b $07 : STA.l Thunder_Arc1YHi
    LDA.b #$01 : STA.l Thunder_ArcCount
    BRA .arc_next
.store_arc2
    LDA.b $04 : STA.l Thunder_Arc2XLo : LDA.b $05 : STA.l Thunder_Arc2XHi
    LDA.b $06 : STA.l Thunder_Arc2YLo : LDA.b $07 : STA.l Thunder_Arc2YHi
    LDA.b #$02 : STA.l Thunder_ArcCount
    BRA .chain_done             ; capped at 2 secondary targets

.arc_next16
  SEP #$20
.arc_next
  DEY : BMI .chain_done
  BRL .arc_loop

.chain_done
  LDA.b #$02 : STA.l Thunder_Active
  LDA.b #!Col21_ThunderArcFrames : STA.l Thunder_Timer
  RTS

.hit_next16
  SEP #$20
.hit_next
  DEY : BMI .hit_done
  BRL .hit_loop
.hit_done
  RTS
}

; =============================================================================
; 7. ITEM $21 — LENS OF TRUTH
; =============================================================================
; Press Y/X: toggles Lens_Active (requires >= 1 MP on activation; chime SFX).
; While active: drains 1 MP every 16 frames; auto-deactivates at 0 MP, second
; press, pause, damage ($46 != 0), room/area transition, or Save & Quit.
; Applies SNES PPU true-sight effect cleanly (disables BG2 top-occlusion mask
; in $1C indoors + subscreen translucency in $1D/$9A) and restores EXACT saved
; $1C/$1D/$9A on deactivation.

Col21_UseLensOfTruth:
{
  LDA.l LensOfTruthOwned : CMP.b #$01 : BNE .done
  LDA.l Lens_Active : BEQ .activate
    JSR Col21_DeactivateLens
    LDA.b #$15 : STA.w $012E    ; SFX2.15 (LinkItem_Cape off) mystical true-sight off
    RTS
.activate
  LDA.l MagicPower : BNE .mp_ok
    LDA.b #$3C : STA.w $012E    ; SFX2.3C no MP buzz
    RTS
.mp_ok
  ; Save exact PPU mirrors before applying true-sight.
  LDA.b $1C : STA.l Lens_SavedTM
  LDA.b $1D : STA.l Lens_SavedTS
  LDA.b $9A : STA.l Lens_SavedCGWSEL
  LDA.b #$01 : STA.l Lens_PpuSaved

  JSR Col21_GetRoomStamp
  LDA.b $00 : STA.l Lens_SavedRoomLo
  LDA.b $01 : STA.l Lens_SavedRoomHi

  LDA.b #$01 : STA.l Lens_Active
  LDA.b #!Col21_LensDrainPeriod : STA.l Lens_DrainTimer
  JSR Col21_ApplyLensPpu
  LDA.b #$14 : STA.w $012E      ; SFX2.14 (LinkItem_Cape on) mystical true-sight shimmer
.done
  RTS
}

; Apply true-sight PPU layer/color-math flags from saved baseline (M8, DBR=$7E).
Col21_ApplyLensPpu:
{
  LDA.b $1B : BEQ .outdoors
    ; Indoors: strip BG2 top-occlusion mask ($1C &= $FD) like Book of Secrets,
    ; and enable subtle BG2 subscreen transparency ($1D |= $02, $9A |= $42).
    LDA.l Lens_SavedTM     : AND.b #$FD : STA.b $1C
    LDA.l Lens_SavedTS     : ORA.b #$02 : STA.b $1D
    LDA.l Lens_SavedCGWSEL : ORA.b #$42 : STA.b $9A
    RTS
.outdoors
  ; Outdoors: keep BG2 ground visible in $1C, highlight OBJ subscreen subtly.
  LDA.l Lens_SavedTM     : STA.b $1C
  LDA.l Lens_SavedTS     : ORA.b #$10 : STA.b $1D
  LDA.l Lens_SavedCGWSEL : ORA.b #$10 : STA.b $9A
  RTS
}

; Restore exact saved $1C/$1D/$9A and clear Lens state (M8, DBR=$7E).
Col21_DeactivateLens:
{
  LDA.l Lens_PpuSaved : BEQ .clear_flags
    LDA.l Lens_SavedTM     : STA.b $1C
    LDA.l Lens_SavedTS     : STA.b $1D
    LDA.l Lens_SavedCGWSEL : STA.b $9A
    LDA.b #$00 : STA.l Lens_PpuSaved
.clear_flags
  LDA.b #$00
  STA.l Lens_Active
  STA.l Lens_DrainTimer
  RTS
}

; Per-frame Lens of Truth tick (M8/X8, DBR=$7E).
Col21_TickLens:
{
  LDA.l Lens_Active : BNE .active
    RTS
.active
  ; Auto-deactivate on non-gameplay module, submodule transition, room/area change, or damage.
  JSR Col21_IsPlayableModule : BCC .turn_off
  LDA.b $11 : ORA.b $46 : BNE .turn_off
  JSR Col21_GetRoomStamp
  LDA.b $00 : CMP.l Lens_SavedRoomLo : BNE .turn_off
  LDA.b $01 : CMP.l Lens_SavedRoomHi : BNE .turn_off

  ; Keep PPU true-sight state enforced while active.
  JSR Col21_ApplyLensPpu

  ; Drain 1 MP every 16 frames; deactivate cleanly on reaching 0 MP.
  LDA.l Lens_DrainTimer : BEQ .drain_now
  DEC A : STA.l Lens_DrainTimer
  BNE .still_on
.drain_now
  LDA.b #!Col21_LensDrainPeriod : STA.l Lens_DrainTimer
  LDA.l MagicPower : BEQ .turn_off
  DEC A : STA.l MagicPower
  BEQ .turn_off
.still_on
  RTS
.turn_off
  JMP Col21_DeactivateLens
}

; =============================================================================
; 8. ITEM $22 — FARORE'S WIND
; =============================================================================
; Outdoors ($1B == 0): error buzz SFX2.$3C (dungeon-only warp crystal).
; Indoors ($1B != 0):
;   - If no valid anchor for current DungeonID ($040C), OR holding L/R ($F2&$30),
;     OR standing within 12 px of the existing anchor in the same room (reset):
;     costs 8 MP, stores RoomID ($A0/$A1), DungeonID ($040C), LinkX ($22/$23),
;     LinkY ($20/$21), Layer ($EE << 1 | bit0 valid) in FaroresWindAnchor ($7EF45E..$7EF465).
;   - Otherwise (valid anchor exists for current DungeonID):
;     costs 4 MP and warps Link back to (RoomID, LinkX, LinkY, Layer):
;       * Same room: instant reposition + layer restore + chime SFX.
;       * Different room: native Submode $15 room transition ($A0/$A1/$A2/$11=$15)
;         + Farore_WarpPending=1 so Col21_TickFaroresWind snaps exact (X, Y, Layer)
;         the moment Submode returns to $00!
;   - Auto-clears anchor on leaving the dungeon ($1B == 0 or $040C changes) or Game Over.

Col21_ClearFaroreAnchor:
{
  PHX
  LDX.b #$07
  LDA.b #$00
.loop
  STA.l FaroresWindAnchor, X
  DEX : BPL .loop
  STA.l Farore_WarpPending
  PLX
  RTS
}

Col21_UseFaroresWind:
{
  LDA.l FaroresWindOwned : CMP.b #$01 : BNE .reject
  ; Outdoors -> dungeon-only error buzz.
  LDA.b $1B : BNE .indoors
    LDA.b #$3C : STA.w $012E
.reject
    RTS
.indoors
  ; Require playable dungeon module $07.
  LDA.b $10 : CMP.b #$07 : BNE .reject

  ; Check whether a valid anchor ALREADY exists for the current DungeonID ($040C).
  LDA.l FaroresWindAnchorFlags : BIT.b #!FaroresWind_FlagValid : BEQ .set_anchor
  LDA.l FaroresWindAnchorDungeon : CMP.w $040C : BNE .set_anchor

  ; Holding L or R ($F2 & $30) explicitly resets/relocates the anchor.
  LDA.b $F2 : AND.b #$30 : BNE .set_anchor

  ; Standing right on top of the anchor in the same room (|dx|<=12, |dy|<=12) resets it.
  LDA.l FaroresWindAnchorRoomLo : CMP.b $A0 : BEQ + : BRL .do_warp : +
  LDA.l FaroresWindAnchorRoomHi : CMP.b $A1 : BEQ + : BRL .do_warp : +
  REP #$20
  LDA.b $22 : SEC : SBC.l FaroresWindAnchorXLo : JSR Col21_Abs16
  CMP.w #$000D : BCS .do_warp_m8
  LDA.b $20 : SEC : SBC.l FaroresWindAnchorYLo : JSR Col21_Abs16
  CMP.w #$000D : BCC .set_anchor_m8
.do_warp_m8
  SEP #$20
  BRL .do_warp
.set_anchor_m8
  SEP #$20

.set_anchor
  LDA.l MagicPower : CMP.b #!Col21_FaroreSetMpCost : BCS .set_mp_ok
    LDA.b #$3C : STA.w $012E
    RTS
.set_mp_ok
  SEC : SBC.b #!Col21_FaroreSetMpCost : STA.l MagicPower

  LDA.b $A0 : STA.l FaroresWindAnchorRoomLo
  LDA.b $A1 : STA.l FaroresWindAnchorRoomHi
  LDA.w $040C : STA.l FaroresWindAnchorDungeon
  LDA.b $22 : STA.l FaroresWindAnchorXLo
  LDA.b $23 : STA.l FaroresWindAnchorXHi
  LDA.b $20 : STA.l FaroresWindAnchorYLo
  LDA.b $21 : STA.l FaroresWindAnchorYHi
  LDA.b $EE : AND.b #$03 : ASL A : ORA.b #!FaroresWind_FlagValid
  STA.l FaroresWindAnchorFlags
  LDA.b #$00 : STA.l Farore_WarpPending
  LDA.b #$2A : STA.w $012F      ; SFX3.2A (EtherSpell_HandleRadialSpin) wind crystal anchor chime
  RTS

.do_warp
  LDA.l MagicPower : CMP.b #!Col21_FaroreWarpMpCost : BCS .warp_mp_ok
    LDA.b #$3C : STA.w $012E
    RTS
.warp_mp_ok
  SEC : SBC.b #!Col21_FaroreWarpMpCost : STA.l MagicPower

  ; Same room -> instant reposition; different room -> native Submode $15 transition.
  LDA.l FaroresWindAnchorRoomLo : CMP.b $A0 : BNE .cross_room
  LDA.l FaroresWindAnchorRoomHi : CMP.b $A1 : BNE .cross_room
    JSR Col21_SnapLinkToFaroreAnchor
    LDA.b #$33 : STA.w $012E    ; SFX2.33 (Mirror_SaveRoomData) magic warp swoosh
    RTS

.cross_room
  LDA.b $A0 : STA.b $A2
  LDA.l FaroresWindAnchorRoomLo : STA.b $A0
  LDA.l FaroresWindAnchorRoomHi : STA.b $A1
  LDA.b #$10 : STA.b $5C        ; brief descent animation timer
  LDA.b #$01 : STA.b $5D        ; falling/warp arrival state
  LDA.l FaroresWindAnchorFlags : AND.b #!FaroresWind_LayerMask : LSR A : STA.b $EE
  LDA.b #$15 : STA.b $11        ; vanilla Submode $15 dungeon room transition
  LDA.b #$01 : STA.l Farore_WarpPending
  LDA.b #$15 : STA.l Farore_SavedPrevSub
  LDA.b #$33 : STA.w $012E      ; SFX2.33 (Mirror_SaveRoomData) magic warp swoosh
.done
  RTS
}

; Snap Link's exact (X, Y, Layer) to saved Farore's Wind anchor and clear fall state.
; M8/X8, DBR=$7E.
Col21_SnapLinkToFaroreAnchor:
{
  LDA.l FaroresWindAnchorXLo : STA.b $22
  LDA.l FaroresWindAnchorXHi : STA.b $23
  LDA.l FaroresWindAnchorYLo : STA.b $20
  LDA.l FaroresWindAnchorYHi : STA.b $21
  LDA.l FaroresWindAnchorFlags : AND.b #!FaroresWind_LayerMask : LSR A : STA.b $EE
  STZ.b $5C : STZ.b $5D
  STZ.b $2A : STZ.b $2B
  RTS
}

; Per-frame Farore's Wind anchor & pending cross-room warp tick (M8/X8, DBR=$7E).
Col21_TickFaroresWind:
{
  ; 1. Complete pending cross-room warp once Submode $11 returns to $00.
  LDA.l Farore_WarpPending : BEQ .chk_clear
    LDA.b $10 : CMP.b #$07 : BNE .cancel_pending
    LDA.b $11 : BNE .still_loading
      ; Submode reached $00 in target room: apply exact saved (X, Y, Layer)!
      JSR Col21_SnapLinkToFaroreAnchor
      LDA.b #$00 : STA.l Farore_WarpPending : STA.l Farore_SavedPrevSub
      BRA .chk_clear
.still_loading
    STA.l Farore_SavedPrevSub
    RTS
.cancel_pending
    LDA.b #$00 : STA.l Farore_WarpPending

.chk_clear
  LDA.l FaroresWindAnchorFlags : BIT.b #!FaroresWind_FlagValid : BEQ .done
  ; Clear on Game Over ($10 == #$12) or Link death (CurrentHealth == 0 in gameplay).
  LDA.b $10 : CMP.b #$12 : BEQ .clear_now
  JSR Col21_IsPlayableModule : BCC .done ; preserve anchor while in Pause menu ($0E)
  LDA.l CurrentHealth : BEQ .clear_now
  ; Clear when leaving dungeon ($1B == 0) or entering a different DungeonID ($040C).
  LDA.b $1B : BEQ .clear_now
  LDA.w $040C : CMP.l FaroresWindAnchorDungeon : BNE .clear_now
.done
  RTS
.clear_now
  JMP Col21_ClearFaroreAnchor
}

; =============================================================================
; 9. PER-FRAME MASTER TICK (CALLED FROM LinkMain_FrameHook IN Masks/mask_routines.asm)
; =============================================================================
; In:  M8, X inherited (8 or 16), DBR any.
; Out: Preserves X/Y/DBR/P (A is caller-saved by LinkMain_FrameHook).
Col21Items_FrameTick:
{
  PHP : PHB : REP #$30 : PHX : PHY
  SEP #$30
  LDA.b #$7E : PHA : PLB
  JSR Col21_EnsureWramInit

  JSR Col21_TickBeetle
  JSR Col21_TickThunder
  JSR Col21_TickLens
  JSR Col21_TickFaroresWind

  REP #$30 : PLY : PLX : PLB : PLP
  RTL
}

; =============================================================================
; 10. POST-ANCILLA OAM RENDERER (CALLED FROM GustJar_LinkPoseOamHook)
; =============================================================================
; Renders OAM via OAM_AllocateFromRegionC ($0DBA88) using always-resident
; Page-0 sprite tiles so every item has unmistakable, clean visuals in every
; room/area without VRAM conflict:
;   - Clockwork Beetle: 2-sprite animated flapping golden scarab
;   - Thunder Rod:      2-sprite crackling zig-zag lightning bolt + chain sparks
;   - Lens of Truth:    shimmering true-sight sparkle markers on hidden/special
;                       sprites in range + subtle active eye halo on Link
;   - Farore's Wind:    gentle floating emerald crystal marker in anchor room
;
; In:  M8/X8, DBR=$0D (caller preserves X/Y).
; Out: Preserves full $00..$0F scratch, DBR, M8/X8.
Col21Items_RenderOam:
{
  ; Ultra-fast idle check before touching stack/DP (~16 cycles when all inactive).
  LDA.l Col21_Magic : CMP.b #(!Col21_MagicWord&$FF) : BNE .fast_exit
  LDA.l Beetle_Active : ORA.l Thunder_Active : ORA.l Lens_Active : BNE .need_draw
  LDA.b $1B : BEQ .fast_exit
  LDA.l FaroresWindAnchorFlags : BIT.b #!FaroresWind_FlagValid : BNE .need_draw
.fast_exit
  RTL

.need_draw
  PHB
  REP #$20
  LDA.b $00 : PHA : LDA.b $02 : PHA : LDA.b $04 : PHA : LDA.b $06 : PHA
  LDA.b $08 : PHA : LDA.b $0A : PHA : LDA.b $0C : PHA : LDA.b $0E : PHA
  SEP #$20
  LDA.b #$7E : PHA : PLB

  LDA.b $11 : BNE .exit
  JSR Col21_IsPlayableModule : BCC .exit

  JSR Col21_DrawBeetleOam
  JSR Col21_DrawThunderOam
  JSR Col21_DrawLensOam
  JSR Col21_DrawFaroreOam

.exit
  REP #$20
  PLA : STA.b $0E : PLA : STA.b $0C : PLA : STA.b $0A : PLA : STA.b $08
  PLA : STA.b $06 : PLA : STA.b $04 : PLA : STA.b $02 : PLA : STA.b $00
  SEP #$20
  PLB
  RTL
}

; Priority byte from $EE (matches GustJar_OamPrioTbl).
Col21_OamPrioTbl:
  db $20, $10, $30, $20

; Bobbing offset table for floating crystal & wing shimmer.
Col21_BobTbl:
  db $00, $01, $02, $01, $00, $FF, $FE, $FF

; Convert 16-bit world ($00=X, $02=Y) to screen ($04=sx, $05=sy).
; C=1 if onscreen (0 <= sx < 248, 0 <= sy < 224), C=0 if clipped. M8, DBR=$7E.
Col21_WorldToScreen:
{
  REP #$20
  LDA.b $00 : SEC : SBC.b $E2
  CMP.w #$00F8 : BCS .off
  STA.b $04
  LDA.b $02 : SEC : SBC.b $E8
  CMP.w #$00E0 : BCS .off
  SEP #$20
  STA.b $05
  SEC : RTS
.off
  SEP #$20
  CLC : RTS
}

; Emit one 8x8 OAM entry at slot Y (Y=idx*4), X=idx (0..N-1).
; In: $04=sx, $05=sy, A=tile, $06=attr. Advances Y+=4, X+=1. M8/X8.
Col21_EmitOam8:
{
  PHA
  LDA.b $04 : STA.b ($90), Y : INY
  LDA.b $05 : STA.b ($90), Y : INY
  PLA       : STA.b ($90), Y : INY
  LDA.b $06 : STA.b ($90), Y : INY
  PHY : TXY : LDA.b #$00 : STA.b ($92), Y : PLY
  INX
  RTS
}

; Clockwork Beetle: 2-sprite animated flapping golden scarab (OAM Region C).
Col21_DrawBeetleOam:
{
  LDA.l Beetle_Active : BNE + : RTS : +
  REP #$20
  LDA.l Beetle_XLo : STA.b $00
  LDA.l Beetle_YLo : STA.b $02
  SEP #$20
  JSR Col21_WorldToScreen : BCS + : RTS : +

  LDA.b #$08                    ; 2 OAM sprites (8 bytes)
  JSL !Col21_OamAllocC
  LDA.b $EE : AND.b #$03 : TAX
  LDA.l Col21_OamPrioTbl, X : ORA.b #$04 : STA.b $06 ; Pal 2 bright gold/yellow
  LDX.b #$00 : LDY.b #$00

  ; Sprite 0: Scarab body (flips by facing dir).
  LDA.l Beetle_Dir : CMP.b #$04 : BNE + : LDA.b #$40 : TSB.b $06 : +
  LDA.b #$8C                    ; crisp 8x8 orb/scarab core (Page 0)
  JSR Col21_EmitOam8

  ; Sprite 1: Animated flapping golden wings (oscillates +/- 2 px every 2 frames).
  LDA.l Beetle_Anim : AND.b #$02 : BEQ .wing_up
    LDA.b $05 : CLC : ADC.b #$02 : STA.b $05
    LDA.b #$40 : TSB.b $06
    BRA .wing_emit
.wing_up
    LDA.b $05 : SEC : SBC.b #$02 : STA.b $05
.wing_emit
  LDA.b $04 : CLC : ADC.b #$04 : STA.b $04
  LDA.b #$8D                    ; crisp 8x8 fluttering wing glint
  JSR Col21_EmitOam8
  RTS
}

; Thunder Rod: 2-sprite zig-zag bolt (state 1) or chain-lightning sparks (state 2).
Col21_DrawThunderOam:
{
  LDA.l Thunder_Active : BNE + : RTS : +
  CMP.b #$02 : BEQ .draw_arcs

  ; State 1: flying crackling bolt (2 zig-zag 8x8 sparks).
  REP #$20
  LDA.l Thunder_XLo : STA.b $00
  LDA.l Thunder_YLo : STA.b $02
  SEP #$20
  JSR Col21_WorldToScreen : BCS + : RTS : +

  LDA.b #$08
  JSL !Col21_OamAllocC
  LDA.b $EE : AND.b #$03 : TAX
  LDA.l Col21_OamPrioTbl, X : ORA.b #$04 : STA.b $06 ; electric gold
  LDX.b #$00 : LDY.b #$00
  LDA.b #$B7                    ; crackling star head
  JSR Col21_EmitOam8

  ; Trailing zig-zag spark jitters +/- 3 px every frame.
  LDA.b $1A : AND.b #$01 : BEQ .zig_pos
    LDA.b $04 : SEC : SBC.b #$03 : STA.b $04
    LDA.b $05 : CLC : ADC.b #$03 : STA.b $05
    BRA .zig_emit
.zig_pos
    LDA.b $04 : CLC : ADC.b #$03 : STA.b $04
    LDA.b $05 : SEC : SBC.b #$03 : STA.b $05
.zig_emit
  LDA.b #$40 : EOR.b $06 : STA.b $06
  LDA.b #$8D                    ; trailing zig-zag spark
  JSR Col21_EmitOam8
  RTS

.draw_arcs
  ; State 2: draw primary hit spark + up to 2 secondary chain-arc sparks (3 slots = 12B).
  LDA.b #$0C
  JSL !Col21_OamAllocC
  LDA.b $EE : AND.b #$03 : TAX
  LDA.l Col21_OamPrioTbl, X : ORA.b #$04 : STA.b $06
  LDX.b #$00 : LDY.b #$00

  ; Primary spark
  REP #$20
  LDA.l Thunder_XLo : STA.b $00
  LDA.l Thunder_YLo : STA.b $02
  SEP #$20
  JSR Col21_WorldToScreen : BCC .try_arc1
  LDA.b #$B7 : JSR Col21_EmitOam8

.try_arc1
  LDA.l Thunder_ArcCount : BEQ .arcs_pad
  REP #$20
  LDA.l Thunder_Arc1XLo : STA.b $00
  LDA.l Thunder_Arc1YLo : STA.b $02
  SEP #$20
  JSR Col21_WorldToScreen : BCC .try_arc2
  LDA.b #$B7 : JSR Col21_EmitOam8

.try_arc2
  LDA.l Thunder_ArcCount : CMP.b #$02 : BCC .arcs_pad
  REP #$20
  LDA.l Thunder_Arc2XLo : STA.b $00
  LDA.l Thunder_Arc2YLo : STA.b $02
  SEP #$20
  JSR Col21_WorldToScreen : BCC .arcs_pad
  LDA.b #$B7 : JSR Col21_EmitOam8

.arcs_pad
  ; Hide any unused allocated slots offscreen ($F0).
  CPX.b #$03 : BCS .arcs_done
  LDA.b #$F0 : STA.b $05
  LDA.b #$8D : JSR Col21_EmitOam8
  BRA .arcs_pad
.arcs_done
  RTS
}

; Lens of Truth: subtle active halo on Link + shimmering markers on hidden/special sprites.
Col21_DrawLensOam:
{
  LDA.l Lens_Active : BNE + : RTS : +
  LDA.b #$10                    ; up to 4 shimmer markers (16 bytes)
  JSL !Col21_OamAllocC
  LDA.b $EE : AND.b #$03 : TAX
  LDA.l Col21_OamPrioTbl, X : ORA.b #$08 : STA.b $06 ; mystical pal 4
  LDX.b #$00 : LDY.b #$00

  ; Slot 0: orbiting eye-level shimmer around Link confirming Lens active.
  LDA.b $1A : LSR A : AND.b #$07 : PHX : TAX
  LDA.l Col21_BobTbl, X : PLX : STA.b $07
  REP #$20
  LDA.b $22 : CLC : ADC.w #$0004 : STA.b $00
  LDA.b $20 : SEC : SBC.w #$0004 : STA.b $02
  SEP #$20
  JSR Col21_WorldToScreen : BCC .scan_hidden
  LDA.b $04 : CLC : ADC.b $07 : STA.b $04
  LDA.b #$8D : JSR Col21_EmitOam8

.scan_hidden
  ; Slots 1..3: highlight hidden/impervious/stasis/special sprites within 96 px of Link.
  LDA.b #$0F : STA.b $0D        ; sprite scan index
.h_loop
  CPX.b #$04 : BCS .h_done
  PHX : LDX.b $0D
  LDA.w SprState, X : CMP.b #$09 : BEQ .h_chk
  CMP.b #$0B : BNE .h_next
.h_chk
  ; Highlight sprites with impervious/hidden/pause/special flags.
  LDA.w SprProps, X : BIT.b #$40 : BNE .h_mark
  LDA.w SprGfxProps, X : BIT.b #$40 : BNE .h_mark
  LDA.w SprPause, X : BNE .h_mark
  BRA .h_next
.h_mark
  LDA.w SprX, X : STA.b $00 : LDA.w SprXH, X : STA.b $01
  LDA.w SprY, X : STA.b $02 : LDA.w SprYH, X : STA.b $03
  REP #$20
  LDA.b $00 : SEC : SBC.b $22 : JSR Col21_Abs16
  CMP.w #$0060 : BCS .h_next16
  LDA.b $02 : SEC : SBC.b $20 : JSR Col21_Abs16
  CMP.w #$0060 : BCS .h_next16
  SEP #$20
  PLX
  JSR Col21_WorldToScreen : BCC .h_step
  LDA.b #$B7 : JSR Col21_EmitOam8
  BRA .h_step
.h_next16
  SEP #$20
.h_next
  PLX
.h_step
  DEC.b $0D : BPL .h_loop

.h_pad
  CPX.b #$04 : BCS .h_done
  LDA.b #$F0 : STA.b $05
  LDA.b #$8D : JSR Col21_EmitOam8
  BRA .h_pad
.h_done
  RTS
}

; Farore's Wind: floating bobbing emerald crystal OAM marker when in anchor room.
Col21_DrawFaroreOam:
{
  LDA.b $1B : BEQ .done
  LDA.l FaroresWindAnchorFlags : BIT.b #!FaroresWind_FlagValid : BEQ .done
  LDA.l FaroresWindAnchorDungeon : CMP.w $040C : BNE .done
  LDA.l FaroresWindAnchorRoomLo  : CMP.b $A0   : BNE .done
  LDA.l FaroresWindAnchorRoomHi  : CMP.b $A1   : BNE .done

  REP #$20
  LDA.l FaroresWindAnchorXLo : CLC : ADC.w #$0004 : STA.b $00
  LDA.l FaroresWindAnchorYLo : STA.b $02
  SEP #$20
  JSR Col21_WorldToScreen : BCC .done

  ; Gentle vertical bob from frame counter $1A.
  LDA.b $1A : LSR #3 : AND.b #$07 : TAX
  LDA.b $05 : CLC : ADC.l Col21_BobTbl, X : STA.b $05

  LDA.b #$08                    ; 2 OAM sprites: crystal core + shimmer halo
  JSL !Col21_OamAllocC
  LDA.b $EE : AND.b #$03 : TAX
  LDA.l Col21_OamPrioTbl, X : ORA.b #$06 : STA.b $06 ; Pal 3 emerald green
  LDX.b #$00 : LDY.b #$00
  LDA.b #$8C : JSR Col21_EmitOam8

  LDA.b $05 : SEC : SBC.b #$05 : STA.b $05
  LDA.b #$8D : JSR Col21_EmitOam8
.done
  RTS
}

Col21Items_Bank69End:
print "Bank69 Col21 Items End: ", pc, " (", dec($6A0000-pc()), " bytes free in $69C000..$69FFFF)"
assert pc() <= $6A0000, "Items/col21_items.asm exceeded Bank $69 slice ($69C000..$69FFFF)"
pullpc

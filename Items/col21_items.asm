; =============================================================================
; Col 21 Main Items — Polished Quartet & Menu/HUD/Ownership Helpers (Bank $69)
; =============================================================================
; Logical Item IDs ($1F..$22) occupying col 21 of the 6x4 + Bottles Items Menu:
;   $1F  Clockwork Beetle  (row 11, col 21) — ClockworkBeetleOwned ($7EF45A)
;        4BPP horned flapping scarab + multi-quadrant camera pan & return
;   $20  Switch Hook       (row 14, col 21) — SwitchHookCol21Owned ($7EF45B)
;        Native Action $0E routed through Items/switch_hook.asm (Ages swap beat)
;   $21  Lens of Truth     (row 17, col 21) — LensOfTruthOwned     ($7EF45C)
;        SNES HDMA Ch5 circular Window 1 ($2126/$2127) color-math true-sight
;   $22  Tempest Harp      (row 20, col 18) — TempestHarpOwned     ($7EF45D)
;        Medallion-style 3-act Prayer pose ($0B) harp prelude, convergence & storm
;
; Resides in ColorSub-reclaimed Bank $69:C000..$69:FFFF (16 KiB, FastROM $E9).
; Bank $69 (>= $40) does NOT mirror low WRAM ($0000-$1FFF) or hardware regs:
;   - Every entry saves caller DBR, switches DBR=$7E when using .w low-WRAM,
;     accesses PPU/DMA hardware registers via 24-bit .l ($004350..), reads all
;     Bank $69 ROM tables & high WRAM/SRAM via 24-bit .l, and restores exact
;     caller DBR/M/X before RTL.
; =============================================================================

pushpc
org $69C000 ; @manifest-org-bank=$69

Col21Items_Bank69Start:

!Col21_MagicWord        = $3231 ; "21" WRAM cold-init sentinel
!Col21_OamAllocC        = $0DBA88 ; vanilla OAM_AllocateFromRegionC (top priority)
!Col21_BeetleMpCost     = $02
!Col21_BeetleFlightMax  = $F0   ; 240 frames (~4s) for multi-quadrant scouting
!Col21_BeetleReturnMax  = $3C   ; 60-frame safety cap on smooth camera return
!Col21_BeetleEndFrames  = 14    ; 14-frame end-of-flight burst animation
!Col21_BeetleSwoopFrames = 12   ; 12-frame Y-button swoop dive
!Col21_BeetleSwoopCost  = 20    ; 20-frame battery cost per swoop dive
!Col21_LensDrainPeriod  = $10   ; 16 frames per 1 MP drain
!Col21_LensRadius       = 44    ; 44 px radius (89-scanline circular HDMA window)
!Col21_TempestMpCost    = $06   ; 6 MP for Tempest Harp thunder invocation
!Col21_TempestPrelude   = 72    ; 72 frames Act 1 Desert Prayer melody & progressive twilight
!Col21_TempestCrescendo = 36    ; 36 frames Act 2 inward energy convergence & crescendo
!Col21_TempestStrike    = 60    ; 60 frames Act 3 descending forked lightning & radial vortex
!Col21_TempestRadNorm   = $0060 ; 96 px normal thunder radius
!Col21_TempestRadWet    = $0078 ; 120 px shallow-water / storm radius
!Col21_TempestDamage    = $08   ; 8 shock damage per struck enemy (dry)
!Col21_TempestDamageWet = $0A   ; 10 shock damage per struck enemy (wet/storm)
!Col21_TempestStun      = $3C   ; 60-frame shock stun
!Col21_GoldstarOrHookshot = $7E1E79 ; 2 when Goldstar Ball & Chain is active shot

if not(defined("COL21_SLOT09_DIRTY_DEFINED"))
  !COL21_SLOT09_DIRTY_DEFINED = 1
  Col21_Slot09Dirty = $7F5AD4
endif

; =============================================================================
; 1. SHARED 2BPP ICON TILEMAP WORDS & FOOTER LABELS (SINGLE SOURCE OF TRUTH)
; =============================================================================
; Audited 11 2bpp tiles via Data/graphics/menu_icons.json & build_col21_items_tiles.py:
;   $1F Clockwork Beetle (2t H-flip, Pal 5 top / Pal 3 bot): $052, $053
;   $20 Switch Hook      (3t centered TR/BL/BR + $0F5 TL, Pal 3 Blue): $0A7, $0A9, $04B
;   $21 Lens of Truth    (2t H-flip, Pal 3):                 $05C, $05D
;   $22 Tempest Harp A   (4t Oracle Harp, Pal 2):            $054, $058, $059, $05B
Col21_IconWords:
  dw $3452, $7452, $2C53, $6C53 ; $1F Clockwork Beetle
  dw $20F5, $2CA7, $2CA9, $2C4B ; $20 Switch Hook (centered Ages Blue twin-pincer, Pal 3)
  dw $2C5C, $6C5C, $2C5D, $6C5D ; $21 Lens of Truth
  dw $2854, $2858, $2859, $285B ; $22 Tempest Harp Option A (Oracle Harp, Pal 2)

; DrawMenuItem tilemap offsets into $7E1108 for $1F..$22 (swapped $22 with Portal Rod):
;   $1F..$21: rows [11, 14, 17] col 21 -> DrawMenuItem rows [7, 10, 13] col 17
;   $22:      row 20 col 18            -> DrawMenuItem row 16 col 14
Col21_MenuOffsets:
  dw (7*64)+(17*2)              ; $1F Clockwork Beetle (row 11, col 21)
  dw (10*64)+(17*2)             ; $20 Switch Hook      (row 14, col 21)
  dw (13*64)+(17*2)             ; $21 Lens of Truth    (row 17, col 21)
  dw (16*64)+(14*2)             ; $22 Tempest Harp     (row 20, col 18)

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
  dw "_SWITCH_HOOK__"           ; $20
  dw "LENS_OF_TRUTH_"           ; $21
  dw "_TEMPEST_HARP_"           ; $22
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

; Ensure volatile WRAM block ($7F5FC2..$7F5FF3) is cleanly initialized once.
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
  LDA.b #$00 : STA.l Col21_Slot09Dirty
  JSR Lens_ResetV25Wram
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
  LDA.l Col21_Magic   : CMP.b #(!Col21_MagicWord&$FF) : BNE .reset_all
  LDA.l Col21_Magic+1 : CMP.b #(!Col21_MagicWord>>8)  : BNE .reset_all
    JSR Col21_DeactivateLens
    JSR Col21_CancelBeetle
    JSR Col21_CancelTempest
.reset_all
  LDX.b #(Col21_WramEnd-Col21_WramStart-1)
  LDA.b #$00
.zero
  STA.l Col21_WramStart, X
  DEX : BPL .zero
  STA.l Col21_Slot09Dirty
  LDA.b #(!Col21_MagicWord&$FF) : STA.l Col21_Magic
  LDA.b #(!Col21_MagicWord>>8)  : STA.l Col21_Magic+1
  JSR Lens_ResetV25Wram
  REP #$30 : PLY : PLX : PLA : PLB : PLP
  RTL
}

; Called when Pause Menu opens (Menu_InitGraphics). Cancels airborne Beetle,
; Tempest Harp cast, and restores exact Lens of Truth PPU/HDMA state cleanly.
; Any widths/DBR; preserves all registers & P.
Col21Items_OnMenuOpen:
{
  PHP : PHB : REP #$30 : PHA : PHX : PHY
  SEP #$30
  LDA.b #$7E : PHA : PLB
  JSR Col21_EnsureWramInit
  LDA.l Beetle_Active : BEQ + : JSR Col21_CancelBeetle  : +
  LDA.l Tempest_State : BEQ + : JSR Col21_CancelTempest : +
  LDA.l Lens_Active   : BEQ .lens_off
  JSR Col21_DeactivateLens : BRA .done
.lens_off
  ; A busy uploader can leave the Shrine cover outstanding after deactivation.
  LDA.l Lens_PowerFloorShown : BEQ .done
  JSR Lens_SyncPowerFloor
.done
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

; Helper: C=1 if sprite Y is a live, damageable enemy.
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
  LDA.w SprNbrOAM, Y   : BMI .no             ; bit 7 = harmless / NPC
  LDA.w SprGfxProps, Y : BIT.b #$40 : BNE .no ; bit 6 = impervious / clink
  LDA.w SprProps, Y    : BIT.b #$40 : BNE .no ; bit 6 = impervious to all attacks
  LDA.w SprHitbox, Y   : BIT.b #$40 : BNE .no ; bit 6 = stasis / not alive
  LDA.w SprHealth, Y   : BEQ .no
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
; Note: $20 Switch Hook uses Action $0E (Items/switch_hook.asm), so only
; $1F (Beetle), $21 (Lens of Truth), and $22 (Tempest Harp) arrive here via $0D.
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
  CMP.b #$21 : BNE + : JSR Col21_UseLensOfTruth : BRA .done : +
  CMP.b #$22 : BNE .done : JSR Col21_UseTempestHarp
.done
  PLB : RTL
.exit_pop
  PLA : PLB : RTL
}

; =============================================================================
; 5. ITEM $1F — CLOCKWORK BEETLE (4BPP HORNED SCARAB + MULTI-QUADRANT CAMERA PAN)
; =============================================================================
; Press Y/X: costs 2 MP, launches steerable flying horned scarab (clockwork_beetle.4bpp
; streamed into VRAM $4090/$4190) from Link's facing offset, locks Link in stance for
; up to 240 frames (~4s). Camera smoothly pans across dungeon quadrants and large
; overworld areas via vanilla Underworld_HandleCamera / Overworld_OperateCameraScroll
; (hooked in Items/switch_hook.asm), and smoothly glides back to Link (State 2) on
; B press / hit / timer expiry!

Col21_SpawnOffX:
  dw  $0000, $0000, $FFF4, $0010 ; Up, Down, Left, Right
Col21_SpawnOffY:
  dw  $FFF4, $0010, $0004, $0004 ; Up, Down, Left, Right

Col21_UseBeetle:
{
  LDA.l ClockworkBeetleOwned : CMP.b #$01 : BNE .reject
  LDA.l Beetle_Active : BNE .reject
  LDA.l Tempest_State : BNE .reject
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
  LDA.b #$00 : STA.l Beetle_Anim : STA.l Beetle_Flags : STA.l Beetle_AuxTimer
  LDA.b #$01 : STA.l Beetle_Active

  ; Lock Link in stance while steering the beetle.
  LDA.b #$40 : TSB.b $3A
  LDA.b #$01 : TSB.b $50 : STA.w $02E4
  LDA.b #$02 : STA.w $02E3      ; suppress accidental sword swing
  LDA.b #$2C : STA.w $012F      ; SFX3.2C (Bee_Bzzt) clockwork beetle buzz launch
  RTS
}

; Transition Beetle flight into State 3 end-of-flight burst (14 frames before State 2 return).
; M8/X8, DBR=$7E. Preserves X, Y.
Col21_StartBeetleReturn:
{
  LDA.l Beetle_Active : CMP.b #$01 : BNE .done
    LDA.b #$03 : STA.l Beetle_Active
    LDA.b #!Col21_BeetleEndFrames : STA.l Beetle_AuxTimer
    LDA.b #$00 : STA.l Beetle_Flags
    LDA.b #$1F : STA.w $012E    ; SFX2.1F mechanical unwind burst
.done
  RTS
}

; Immediately end Beetle flight/return and release Link stance lock.
; M8/X8, DBR=$7E. Preserves X, Y.
Col21_CancelBeetle:
{
  LDA.l Beetle_Active : BEQ .done
    LDA.b #$00
    STA.l Beetle_Active
    STA.l Beetle_Timer
    STA.l Beetle_Flags
    STA.l Beetle_AuxTimer
    STZ.w $02E4
    LDA.b #$40 : TRB.b $3A
    LDA.b #$01 : TRB.b $50
.done
  RTS
}

; Per-frame Beetle flight, button abilities, end burst & camera-return tick (M8/X8, DBR=$7E).
Col21_TickBeetle:
{
  LDA.l Beetle_Active : BNE .active
    RTS
.active
  ; Common abort checks: non-playable module, transition, room change, damage.
  JSR Col21_IsPlayableModule : BCC .cancel_now
  LDA.b $11 : ORA.b $46 : BNE .cancel_now
  JSR Col21_GetRoomStamp
  LDA.b $00 : CMP.l Beetle_SavedRoomLo : BNE .cancel_now
  LDA.b $01 : CMP.l Beetle_SavedRoomHi : BNE .cancel_now
  LDA.l CurrentHealth : CMP.l Beetle_PrevHp : BCC .cancel_now
  STA.l Beetle_PrevHp

  LDA.l Beetle_Active
  CMP.b #$02 : BEQ .state_return
  CMP.b #$03 : BEQ .state_end_anim
  BRL .flying

.state_return
  ; State 2: smooth camera return back to Link (Wait until $E2/$E8 settle or timer=0).
  LDA.b #$01 : TSB.b $50 : STA.w $02E4
  LDA.b #$02 : STA.w $02E3
  LDA.b $E2 : CMP.l Beetle_CamPrevX : BNE .ret_tick
  LDA.b $E8 : CMP.l Beetle_CamPrevY : BEQ .cancel_now
.ret_tick
  LDA.b $E2 : STA.l Beetle_CamPrevX
  LDA.b $E8 : STA.l Beetle_CamPrevY
  LDA.l Beetle_Timer : BEQ .cancel_now
  DEC A : STA.l Beetle_Timer
  BEQ .cancel_now
  RTS

.cancel_now
  JMP Col21_CancelBeetle

.state_end_anim
  ; State 3: 14-frame spin-down + gear-spark burst, then camera glides back (or cancels in $0B).
  LDA.b #$01 : TSB.b $50 : STA.w $02E4
  LDA.b #$02 : STA.w $02E3
  LDA.l Beetle_Anim : INC A : STA.l Beetle_Anim
  LDA.l Beetle_AuxTimer : BEQ .end_to_ret
  DEC A : STA.l Beetle_AuxTimer
  BEQ .end_to_ret
    AND.b #$06 : STA.l Beetle_Dir
    RTS
.end_to_ret
  LDA.b #$00 : STA.l Beetle_Flags : STA.l Beetle_AuxTimer
  LDA.b $10 : CMP.b #$07 : BEQ .enter_cam_ret
  CMP.b #$09 : BNE .cancel_now
.enter_cam_ret
  LDA.b #$02 : STA.l Beetle_Active
  LDA.b #!Col21_BeetleReturnMax : STA.l Beetle_Timer
  LDA.b $E2 : EOR.b #$FF : STA.l Beetle_CamPrevX
  LDA.b $E8 : EOR.b #$FF : STA.l Beetle_CamPrevY
  RTS

.flying
  ; B button -> recall / trigger end-of-flight burst immediately.
  LDA.b $F4 : BIT.b #$80 : BEQ .no_b_cancel
    LDA.b #$80 : TRB.b $F4      ; consume B press so Link doesn't swing sword
    JMP Col21_StartBeetleReturn
.no_b_cancel

  ; Y button (when not mid-swoop) -> 12f Swoop-Bash dive (24px hitbox, 3 dmg, costs 20f battery).
  LDA.l Beetle_AuxTimer : BNE .tick_swoop
    LDA.b $F4 : BIT.b #$40 : BEQ .chk_boost
      LDA.b #$40 : TRB.b $F4
      LDA.l Beetle_Flags : ORA.b #$02 : STA.l Beetle_Flags
      LDA.b #!Col21_BeetleSwoopFrames : STA.l Beetle_AuxTimer
      LDA.l Beetle_Timer : CMP.b #(!Col21_BeetleSwoopCost+1) : BCC .swoop_min
        SEC : SBC.b #!Col21_BeetleSwoopCost : BRA .swoop_tmr
.swoop_min
        LDA.b #$01
.swoop_tmr
      STA.l Beetle_Timer
      LDA.b #$06 : STA.w $012F  ; SFX3.06 swoop swoosh!
      BRA .chk_boost
.tick_swoop
  DEC A : STA.l Beetle_AuxTimer
  BNE .chk_boost
    LDA.l Beetle_Flags : AND.b #$FD : STA.l Beetle_Flags

.chk_boost
  ; Hold A -> Turbo Boost (3 px/f, double wing flap cadence, extra battery drain).
  LDA.b $F2 : BIT.b #$80 : BEQ .boost_off
    LDA.l Beetle_Flags : BIT.b #$01 : BNE .boost_sfx_chk
      ORA.b #$01 : STA.l Beetle_Flags
      LDA.b #$1E : STA.w $012F  ; SFX3.1E turbo wing-flap start
      BRA .boost_drain
.boost_sfx_chk
    LDA.b $F6 : BIT.b #$80 : BEQ .boost_drain
      LDA.b #$1E : STA.w $012F
.boost_drain
    LDA.b $1A : AND.b #$01 : BEQ .tick_main_tmr
      LDA.l Beetle_Timer : CMP.b #$02 : BCC .tick_main_tmr
        DEC A : STA.l Beetle_Timer
    BRA .tick_main_tmr
.boost_off
  LDA.l Beetle_Flags : AND.b #$FE : STA.l Beetle_Flags

.tick_main_tmr
  LDA.l Beetle_Timer : BEQ .ret_near
  DEC A : STA.l Beetle_Timer
  BNE .chk_low_tick
.ret_near
    JMP Col21_StartBeetleReturn

.chk_low_tick
  ; Subtle low-battery tick when <= 60f (12f cadence; 6f cadence <= 24f).
  CMP.b #61 : BCS .keep_flying
    LDX.w $012F : BNE .keep_flying
    CMP.b #25 : BCS .low_12
      LDA.b #$06 : BRA .low_mod
.low_12
      LDA.b #$0C
.low_mod
    STA.b $00
    LDA.b $1A : SEC
.mod_loop
    SBC.b $00 : BCS .mod_loop
    ADC.b $00 : BNE .keep_flying
      LDA.b #$20 : STA.w $012F  ; SFX3.20 clockwork tick

.keep_flying
  ; Maintain Link stance lock & advance wing flap animation (+2 when A-boosting).
  LDA.b #$01 : TSB.b $50 : STA.w $02E4
  LDA.b #$02 : STA.w $02E3
  LDA.l Beetle_Flags : AND.b #$01 : BEQ .anim_norm
    LDA.l Beetle_Anim : CLC : ADC.b #$02 : STA.l Beetle_Anim
    REP #$20 : LDA.w #$0003 : STA.b $08 : SEP #$20 ; $08 = step speed 3 px/f
    BRA .steer_now
.anim_norm
  LDA.l Beetle_Anim : INC A : STA.l Beetle_Anim
  REP #$20 : LDA.w #$0002 : STA.b $08 : SEP #$20   ; $08 = step speed 2 px/f

.steer_now
  ; 8-direction D-pad steering @ 2 px/frame (3 px/frame when A-boost held).
  ; $F0 bits: 0=Right, 1=Left, 2=Down, 3=Up
  LDA.b $F0 : AND.b #$0F : BEQ .after_steer
    BIT.b #$01 : BEQ .chk_left
      REP #$20 : LDA.l Beetle_XLo : CLC : ADC.b $08 : STA.l Beetle_XLo : SEP #$20
      LDA.b #$06 : STA.l Beetle_Dir
.chk_left
    LDA.b $F0 : BIT.b #$02 : BEQ .chk_down
      REP #$20 : LDA.l Beetle_XLo : SEC : SBC.b $08 : STA.l Beetle_XLo : SEP #$20
      LDA.b #$04 : STA.l Beetle_Dir
.chk_down
    LDA.b $F0 : BIT.b #$04 : BEQ .chk_up
      REP #$20 : LDA.l Beetle_YLo : CLC : ADC.b $08 : STA.l Beetle_YLo : SEP #$20
      LDA.b #$02 : STA.l Beetle_Dir
.chk_up
    LDA.b $F0 : BIT.b #$08 : BEQ .after_steer
      REP #$20 : LDA.l Beetle_YLo : SEC : SBC.b $08 : STA.l Beetle_YLo : SEP #$20
      LDA.b #$00 : STA.l Beetle_Dir
.after_steer

  ; Clamp beetle to current visible camera viewport (which dynamically pans across
  ; multi-quadrant rooms & large overworld areas while stopping at room/area edges!).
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

  ; Contact radius: 15 px normal, 24 px during Y Swoop-Bash ($0A/$0B word).
  REP #$20
  LDA.w #$000F : STA.b $0A
  SEP #$20
  LDA.l Beetle_Flags : BIT.b #$02 : BEQ .scan_start
    REP #$20 : LDA.w #$0018 : STA.b $0A : SEP #$20

.scan_start
  ; Contact scan vs sprites (pickups $D8..$E5, crystal switches $1E, light foes).
  LDY.b #$0F
.spr_loop
  LDA.w SprState, Y
  CMP.b #$09 : BEQ .spr_alive
  CMP.b #$0B : BEQ .spr_alive
    BRL .spr_next
.spr_alive
  LDA.w SprX, Y : STA.b $04 : LDA.w SprXH, Y : STA.b $05
  LDA.w SprY, Y : STA.b $06 : LDA.w SprYH, Y : STA.b $07
  REP #$20
  LDA.b $04 : SEC : SBC.l Beetle_XLo : JSR Col21_Abs16
  CMP.b $0A : BCC + : BRL .spr_next16 : +
  LDA.b $06 : SEC : SBC.l Beetle_YLo : JSR Col21_Abs16
  CMP.b $0A : BCC + : BRL .spr_next16 : +
  SEP #$20

  ; 4a. Floor pickups/drops ($D8..$E5): warp pickup straight to Link!
  LDA.w SprType, Y
  CMP.b #$D8 : BCC .not_pickup
  CMP.b #$E6 : BCS .not_pickup
    LDA.b $22 : STA.w SprX, Y  : LDA.b $23 : STA.w SprXH, Y
    LDA.b $20 : STA.w SprY, Y  : LDA.b $21 : STA.w SprYH, Y
    LDA.b $EE : STA.w SprFloor, Y
    LDA.b #$0B : STA.w $012F
    BRA .spr_next
.not_pickup

  ; 4b. Crystal Switch ($1E): toggle PEGCOLOR ($7EC172) & end burst!
  CMP.b #$1E : BNE .not_switch
    LDA.w SprTimerA, Y : BNE .spr_next
    LDA.l $7EC172 : EOR.b #$01 : STA.l $7EC172
    LDA.b $1B : BEQ + : LDA.b #$16 : STA.b $11 : +
    LDA.b #$18 : STA.w SprTimerA, Y
    LDA.b #$25 : STA.w $012F
    JMP Col21_StartBeetleReturn
.not_switch
if defined("PORTAL_V2_DEFINED")
  ; 4b2. Portal Rod node ($03): warp Beetle cleanly through portal and continue flight!
  CMP.b #$03 : BNE .not_portal
    JSL Portal_CheckBeetleWarp_Long : BCC .spr_next
      JMP .spr_done
.not_portal
endif

  ; 4c. Damageable enemy: deal 2 dmg (3 during Swoop-Bash) + stun & end burst!
  JSR Col21_IsDamageableEnemy : BCC .spr_next
    LDA.b #$30 : STA.b $0E
    LDA.l Beetle_Flags : BIT.b #$02 : BEQ .dmg_norm
      LDA.b #$03 : BRA .do_dmg
.dmg_norm
    LDA.b #$02
.do_dmg
    JSR Col21_DamageAndStunSpriteY
    LDA.b #$08 : STA.w $012F
    JMP Col21_StartBeetleReturn

.spr_next16
  SEP #$20
.spr_next
  DEY : BMI .spr_done
  BRL .spr_loop
.spr_done
  RTS
}

; =============================================================================
; 6. ITEM $21 — LENS OF TRUTH (SNES HDMA CIRCULAR WINDOW 1 COLOR-MATH REVEAL)
; =============================================================================
; Press Y/X: toggles Lens_Active (requires >= 1 MP; drains 1 MP every 16 frames).
; Uses HDMA Channel 5 ($4350 -> $2126/$2127 WH0/WH1, table at $7ED000) to carve
; a crisp 88 px diameter circular true-sight aperture centered on Link:
;   - Outside the circle: mystical twilight indigo tint via Fixed Color Subtract
;     (COLDATA $2B/$4E/$82, CGWSEL=$20 outside-only, CGADSUB=$B3 leaving BG3 HUD crisp!).
;   - Inside the circle: 100% bright crystal-clear true-sight (zero washed-out Link!)
;     + indoors ($1B!=0) masks BG1 OUTSIDE Win2 via W12SEL ($0C) & TMW ($01), keeping
;     BG2 (main dungeon floor, List 0) visible everywhere while revealing hidden BG1/List 1!
;   - Lamp-safe: when dark-room Lamp ($0458!=0) or Ch7 HDMA ($9B&$80) is active,
;     falls back cleanly without stripping BG2 or contending with HDMA Ch7.

; Quarter-circle half-width lookup for Radius = 44 (dy = 0..44 -> round(sqrt(44^2 - dy^2))).
Lens_CircleHalfW:
  db 44, 44, 44, 44, 44, 44, 44, 43, 43, 43, 43, 43
  db 42, 42, 42, 41, 41, 41, 40, 40, 39, 39, 38, 38
  db 37, 36, 35, 35, 34, 33, 32, 31, 30, 29, 28, 27
  db 25, 24, 22, 20, 18, 16, 13,  9,  0

if not(defined("LENS_TRUESIGHT_API"))
  !LENS_TRUESIGHT_API = 1
endif
!LENS_MODE_DEFAULT     = $00
!LENS_MODE_REVEAL_BG1  = $01
!LENS_MODE_PEEL_BG1    = $02
!Col21_LensChimeDelay  = $3C   ; 60 frames between discovery shimmer chimes
!Col21_LensSfxReveal   = $31   ; SFX2.31 Fairy crystalline chime

if not(defined("LENS_V2_WRAM_DEFINED"))
  !LENS_V2_WRAM_DEFINED = 1
  Lens_RoomMode       = $7ECF33
  Lens_SavedTSW       = $7ECF34
  Lens_ChimeCooldown  = $7ECF35
  Lens_RevealHit      = $7ECF36
  Lens_LoadedItemId   = $7ECF37
  Lens_RevealArtReady = $7ECF38
  Lens_RevealArtWidth = $7ECF39
  Lens_RevealArtProp  = $7ECF3A
  Lens_ChestGameWin   = $7ECF3B
  Lens_ChestGameSeen  = $7ECF3C
  Lens_HoleShown      = $7ECF3D
endif
if not(defined("SHRINE_POWER_FLOOR_WRAM"))
  Lens_PowerFloorShown = $7ECF3E
endif

Col21_UseLensOfTruth:
{
  LDA.l LensOfTruthOwned : CMP.b #$01 : BEQ + : RTS : +
  LDA.l Lens_Active : BEQ .activate
    JSR Col21_DeactivateLens
    LDA.b #$15 : STA.w $012E    ; SFX2.15 mystical true-sight off
    RTS
.activate
  LDA.l MagicPower : BNE .mp_ok
    LDA.b #$3C : STA.w $012E    ; SFX2.3C no MP buzz
    RTS
.mp_ok
  ; Cancel any active Tempest Harp storm tint BEFORE saving clean PPU mirrors!
  LDA.l Tempest_State : BEQ + : JSR Col21_CancelTempest : +
  ; Save exact PPU & HDMA mirrors before activating circular true-sight.
  LDA.b $1C : STA.l Lens_SavedTM
  LDA.b $1D : STA.l Lens_SavedTS
  LDA.b $1E : STA.l Lens_SavedTMW
  LDA.b $1F : STA.l Lens_SavedTSW
  LDA.b $96 : STA.l Lens_SavedW12
  LDA.b $98 : STA.l Lens_SavedWOBJ
  LDA.b $99 : STA.l Lens_SavedCGWSEL
  LDA.b $9A : STA.l Lens_SavedCGADSUB
  LDA.b $9B : STA.l Lens_SavedHDMAEN
  LDA.b $9C : STA.l Lens_SavedColR
  LDA.b $9D : STA.l Lens_SavedColG
  LDA.b $9E : STA.l Lens_SavedColB
  LDA.b #$01 : STA.l Lens_PpuSaved
  LDA.b #$00 : STA.l Lens_HdmaActive
  STA.l Lens_RoomMode
  STA.l Lens_ChimeCooldown
  STA.l Lens_RevealHit

  JSR Col21_GetRoomStamp
  LDA.b $00 : STA.l Lens_SavedRoomLo
  LDA.b $01 : STA.l Lens_SavedRoomHi

  LDA.b #$01 : STA.l Lens_Active
  JSR Col21_GetLensDrainPeriod : STA.l Lens_DrainTimer
  JSR Col21_ApplyLensPpu
  LDA.b #$14 : STA.w $012E      ; SFX2.14 mystical true-sight shimmer
.done
  RTS
}

; Build circular Window 1 Direct HDMA table (WH0/WH1) at Lens_HdmaTable ($7ED000)
; centered on Link's screen center (LinkX - $E2 + 8, LinkY - $E8 + 8).
; In:  M8/X8, DBR=$7E. Clobbers $00..$0B, A, X, Y.
Col21_BuildLensCircleHdma:
{
  ; Compute clamped screen center cx ($00, 0..255) and cy ($01, 0..223).
  REP #$20
  LDA.b $22 : SEC : SBC.b $E2 : CLC : ADC.w #$0008
  BPL + : LDA.w #$0000 : BRA .cx_ok : +
  CMP.w #$00FF : BCC .cx_ok : LDA.w #$00FF
.cx_ok
  SEP #$20 : STA.b $00          ; $00 = cx

  REP #$20
  LDA.b $20 : SEC : SBC.b $E8 : CLC : ADC.w #$0008
  BPL + : LDA.w #$0000 : BRA .cy_ok : +
  CMP.w #$00DF : BCC .cy_ok : LDA.w #$00DF
.cy_ok
  SEP #$20 : STA.b $01          ; $01 = cy

  ; Compute circle top scanline sy ($02) = max(0, cy - R) and bottom ey ($03) = min(223, cy + R).
  LDA.b $01 : SEC : SBC.b #!Col21_LensRadius
  BCS + : LDA.b #$00 : +
  STA.b $02                     ; $02 = sy (also number of empty scanlines above circle!)

  LDA.b $01 : CLC : ADC.b #!Col21_LensRadius
  BCS .clamp_ey
  CMP.b #$DF : BCC +
.clamp_ey
  LDA.b #$DF
+ STA.b $03                     ; $03 = ey

  ; Switch X/Y to 16-bit for clean linear writes into $7ED000.
  REP #$10
  LDX.w #$0000                  ; X = write cursor in Lens_HdmaTable

  ; 1. Empty scanlines above circle (WH0=$FF, WH1=$00).
  LDA.b $02 : BEQ .emit_circle
  CMP.b #$80 : BCC .top_single
    ; Split > 127 into 127 + remainder
    SEC : SBC.b #$7F : PHA
    LDA.b #$7F : STA.l Lens_HdmaTable, X : INX
    LDA.b #$FF : STA.l Lens_HdmaTable, X : INX
    LDA.b #$00 : STA.l Lens_HdmaTable, X : INX
    PLA : BEQ .emit_circle
.top_single
    STA.l Lens_HdmaTable, X : INX
    LDA.b #$FF : STA.l Lens_HdmaTable, X : INX
    LDA.b #$00 : STA.l Lens_HdmaTable, X : INX

.emit_circle
  ; 2. Continuous mode block for circle body (count = ey - sy + 1, always 1..89 <= 127).
  LDA.b $03 : SEC : SBC.b $02 : INC A
  ORA.b #$80                    ; bit 7 = repeat/continuous per-scanline pair
  STA.l Lens_HdmaTable, X : INX

  LDA.b $02 : STA.b $04         ; $04 = current scanline y
.row_loop
  ; dy = |y - cy| (0..44)
  LDA.b $04 : SEC : SBC.b $01
  BCS + : EOR.b #$FF : INC A : +
  CMP.b #(!Col21_LensRadius+1) : BCC + : LDA.b #!Col21_LensRadius : +
  PHX
  REP #$20 : AND.w #$00FF : TAX : SEP #$20
  LDA.l Lens_CircleHalfW, X : STA.b $05 ; $05 = half_w
  PLX

  ; WH0 (left) = max(0, cx - half_w)
  LDA.b $00 : SEC : SBC.b $05
  BCS + : LDA.b #$00 : +
  STA.l Lens_HdmaTable, X : INX

  ; WH1 (right) = min(255, cx + half_w)
  LDA.b $00 : CLC : ADC.b $05
  BCC + : LDA.b #$FF : +
  STA.l Lens_HdmaTable, X : INX

  LDA.b $04 : CMP.b $03 : BCS .emit_footer
  INC A : STA.b $04
  BRA .row_loop

.emit_footer
  ; 3. Close Window 1 below circle + HDMA terminator ($00).
  LDA.b #$01 : STA.l Lens_HdmaTable, X : INX
  LDA.b #$FF : STA.l Lens_HdmaTable, X : INX
  LDA.b #$00 : STA.l Lens_HdmaTable, X : INX
  STA.l Lens_HdmaTable, X
  SEP #$10
  RTS
}

; Apply Lens of Truth PPU & HDMA circular Window 2 state (M8/X8, DBR=$7E).
; Uses SNES Hardware Window 2 ($2128 WH2 / $2129 WH3) via HDMA Channel 5 ($20) so it
; coexists 100% cleanly with vanilla ALTTP HDMA Channel 7 ($80 -> Window 1 $2126/$2127)!
Col21_ApplyLensPpu:
{
  ; The Shrine's lava is BG1 on the subscreen. Keep its normal color math.
  JSR Lens_InGloveRoom : BCC + : RTS : +
  ; Guard dark-room Lamp spotlight ($0458 != 0) so dark rooms stay untouched.
  LDA.w $0458 : BEQ + : BRL .lamp_fallback : +

  JSR Col21_BuildLensCircleHdma

  ; Program HDMA Channel 5 hardware regs ($004350..$004354) via 24-bit long writes!
  ; Mode $01 = 2 bytes -> 2 consecutive regs ($2128 WH2, $2129 WH3 = Window 2!).
  LDA.b #$01 : STA.l $004350
  LDA.b #$28 : STA.l $004351
  LDA.b #(Lens_HdmaTable&$FF)      : STA.l $004352
  LDA.b #((Lens_HdmaTable>>8)&$FF) : STA.l $004353
  LDA.b #(Lens_HdmaTable>>16)      : STA.l $004354

  ; Enable HDMA Ch5 ($20) alongside vanilla Ch7 ($80) without touching Ch7!
  LDA.l Lens_SavedHDMAEN : ORA.b #$20 : STA.b $9B
  LDA.b #$01 : STA.l Lens_HdmaActive

  ; Configure Window 2 Color Math: deep twilight indigo OUTSIDE circle, bright clear INSIDE!
  ; BG3 HUD bit ($04) is omitted from CGADSUB ($B3) so HUD stays 100% razor-sharp!
  LDA.l Lens_SavedWOBJ : AND.b #$0F : ORA.b #$80 : STA.b $98 ; WOBJSEL: pure Win2 on Color Math
  LDA.b #$20 : STA.b $99        ; CGWSEL: prevent color math INSIDE Win2, Fixed Color
  LDA.b #$B3 : STA.b $9A        ; CGADSUB: Subtract Fixed Color on BG1+BG2+OBJ+Backdrop
  LDA.b #$2D : STA.b $9C        ; COLDATA R = -13/31
  LDA.b #$4E : STA.b $9D        ; COLDATA G = -14/31
  LDA.b #$83 : STA.b $9E        ; COLDATA B =  -3/31 -> rich mystical twilight indigo!

  LDA.b $1B : BEQ .hdma_outdoors
    ; Indoors: opt-in per-room BG1 geometry via Lens_IndoorRoomTable (Mode 0/1/2).
    JSR Lens_LookupRoomMode
    STA.l Lens_RoomMode
    BEQ .in_mode0
    CMP.b #!LENS_MODE_REVEAL_BG1 : BNE .in_mode2
      ; Mode 1 (REVEAL_BG1): force BG1 on main screen and show inside Win2 only.
      LDA.l Lens_SavedTM  : ORA.b #$01 : STA.b $1C
      LDA.l Lens_SavedTS  : STA.b $1D
      LDA.l Lens_SavedW12 : AND.b #$F0 : ORA.b #$0C : STA.b $96
      LDA.l Lens_SavedTMW : ORA.b #$01 : STA.b $1E
      LDA.l Lens_SavedTSW : STA.b $1F
      RTS
.in_mode2
    ; Mode 2 (PEEL_BG1): force BG1 on main screen and mask/peel BG1 inside Win2.
    LDA.l Lens_SavedTM  : ORA.b #$01 : STA.b $1C
    LDA.l Lens_SavedTS  : STA.b $1D
    LDA.l Lens_SavedW12 : AND.b #$F0 : ORA.b #$08 : STA.b $96
    LDA.l Lens_SavedTMW : ORA.b #$01 : STA.b $1E
    LDA.l Lens_SavedTSW : STA.b $1F
    RTS
.in_mode0
    ; Mode 0 (Default): preserve all saved BG1/layer mirrors so 82 existing L1 rooms stay intact.
    LDA.l Lens_SavedTM  : STA.b $1C
    LDA.l Lens_SavedTS  : STA.b $1D
    LDA.l Lens_SavedW12 : STA.b $96
    LDA.l Lens_SavedTMW : STA.b $1E
    LDA.l Lens_SavedTSW : STA.b $1F
    RTS

.hdma_outdoors
  LDA.b #$00 : STA.l Lens_RoomMode
  ; Outdoors Fog ($97/$9D) or Canopy ($9E) on TS BG1: peel subscreen overlay inside circle.
  LDA.l Lens_SavedTS : BIT.b #$01 : BEQ .out_classic
  LDA.b $8C
  CMP.b #$97 : BEQ .out_peel
  CMP.b #$9D : BEQ .out_peel
  CMP.b #$9E : BNE .out_classic
.out_peel
  LDA.l Lens_SavedTM      : STA.b $1C
  LDA.l Lens_SavedTS      : STA.b $1D
  LDA.b #$22              : STA.b $99 ; prevent color math inside Win2 + blend subscreen
  LDA.l Lens_SavedCGADSUB : STA.b $9A
  LDA.l Lens_SavedColR    : STA.b $9C
  LDA.l Lens_SavedColG    : STA.b $9D
  LDA.l Lens_SavedColB    : STA.b $9E
  LDA.l Lens_SavedW12 : AND.b #$F0 : ORA.b #$08 : STA.b $96
  LDA.l Lens_SavedTMW : ORA.b #$01 : STA.b $1E
  LDA.l Lens_SavedTSW : ORA.b #$01 : STA.b $1F
  RTS

.out_classic
  LDA.l Lens_SavedTM  : STA.b $1C
  LDA.l Lens_SavedTS  : STA.b $1D
  LDA.l Lens_SavedW12 : STA.b $96
  LDA.l Lens_SavedTMW : STA.b $1E
  LDA.l Lens_SavedTSW : STA.b $1F
  RTS

.lamp_fallback
  ; Dark room with Lamp spotlight active: never contend with HDMA Ch7 or strip BG2 floor!
  LDA.b #$00 : STA.l Lens_HdmaActive : STA.l Lens_RoomMode
  LDA.l Lens_SavedTM : STA.b $1C
  RTS
}

; Restore EVERY saved PPU/HDMA mirror and clear Lens state (M8/X8, DBR=$7E).
Col21_DeactivateLens:
{
  LDA.l Lens_PpuSaved : BEQ .clear_flags
    LDA.l Lens_SavedTM      : STA.b $1C
    LDA.l Lens_SavedTS      : STA.b $1D
    LDA.l Lens_SavedTMW     : STA.b $1E
    LDA.l Lens_SavedTSW     : STA.b $1F
    LDA.l Lens_SavedW12     : STA.b $96
    LDA.l Lens_SavedWOBJ    : STA.b $98
    LDA.l Lens_SavedCGWSEL  : STA.b $99
    LDA.l Lens_SavedCGADSUB : STA.b $9A
    LDA.l Lens_SavedHDMAEN  : STA.b $9B
    LDA.l Lens_SavedColR    : STA.b $9C
    LDA.l Lens_SavedColG    : STA.b $9D
    LDA.l Lens_SavedColB    : STA.b $9E
    LDA.b #$00 : STA.l Lens_PpuSaved : STA.l Lens_HdmaActive
.clear_flags
  LDA.b #$00
  STA.l Lens_Active
  STA.l Lens_DrainTimer
  STA.l Lens_RoomMode
  STA.l Lens_ChimeCooldown
  STA.l Lens_RevealHit
  STA.l Lens_RevealArtReady
  STA.l Lens_RevealArtWidth
  STA.l Lens_RevealArtProp
  LDA.b #$FF
  STA.l Lens_LoadedItemId
  LDA.l Lens_PowerFloorShown : BEQ + : JSR Lens_SyncPowerFloor : +
  RTS
}

; Per-frame Lens of Truth tick (M8/X8, DBR=$7E).
Col21_TickLens:
{
  JSR Lens_SyncHiddenHole
  LDA.l Lens_Active : BNE .active
    RTS
.active
  ; Auto-deactivate on non-gameplay module, submodule transition, room/area change, or damage.
  JSR Col21_IsPlayableModule : BCC .turn_off
  LDA.b $11 : ORA.b $46 : BNE .turn_off
  JSR Col21_GetRoomStamp
  LDA.b $00 : CMP.l Lens_SavedRoomLo : BNE .turn_off
  LDA.b $01 : CMP.l Lens_SavedRoomHi : BNE .turn_off

  ; Rebuild circular HDMA centered on Link's current screen coords every frame!
  JSR Col21_ApplyLensPpu

  ; Play rate-limited crystalline reveal chime if true-sight revealed something last frame.
  LDA.l Lens_ChimeCooldown : BEQ .chk_reveal
    DEC A : STA.l Lens_ChimeCooldown
    BRA .clr_hit
.chk_reveal
  LDA.l Lens_RevealHit : BEQ .clr_hit
    LDA.w $012E : BNE .clr_hit
      LDA.b #!Col21_LensSfxReveal  : STA.w $012E
      LDA.b #!Col21_LensChimeDelay : STA.l Lens_ChimeCooldown
.clr_hit
  LDA.b #$00 : STA.l Lens_RevealHit

  ; Drain 1 MP at 16f / 32f (Half) / 64f (Quarter) interval; deactivate cleanly at 0 MP.
  LDA.l Lens_DrainTimer : BEQ .drain_now
  DEC A : STA.l Lens_DrainTimer
  BNE .still_on
.drain_now
  JSR Col21_GetLensDrainPeriod : STA.l Lens_DrainTimer
  LDA.l MagicPower : BEQ .turn_off
  DEC A : STA.l MagicPower
  BEQ .turn_off
.still_on
  RTS
.turn_off
  JMP Col21_DeactivateLens
}

; =============================================================================
; 7. ITEM $22 — TEMPEST HARP (3-ACT MEDALLION PRAYER + STORM VORTEX)
; =============================================================================
; Press Y/X (6 MP, grounded):
;   Act 1 (44f Prelude): Link faces front ($2F=2) in Desert Prayer pose ($0B),
;     ducks BGM ($F2->$012C), plays sanctuary choir + harp SFX, dims world in 3
;     twilight steps (BG3 HUD crisp), strums harp close to chest + 6 rising sparks.
;   Act 2 (18f Crescendo): Medallion chime + gale wind, 6 motes converge inward
;     onto the harp from 42->8 px, sign-extended +-1 px tremor + pre-flash.
;   Act 3 (46f Tempest Release): Thunder crash (SFX2.2E + SFX3.01), 2-beat sky
;     flash + sign-extended +-2 px rumble, descending sky-to-ground forked bolts
;     striking foes (8 dmg dry / 10 wet + 60f stun) & crystal switches, followed by
;     ground starbursts & a 6-orb rotating stereo-crackling storm vortex, then fade.

Col21_UseTempestHarp:
{
  LDA.l TempestHarpOwned : CMP.b #$01 : BNE .reject
  LDA.l Tempest_State : BNE .reject
  LDA.l Beetle_Active : BNE .reject
  LDA.b $5D : BNE .reject       ; require grounded stance

  LDA.l MagicPower : CMP.b #!Col21_TempestMpCost : BCS .mp_ok
    LDA.b #$3C : STA.w $012E    ; SFX2.3C no MP buzz
.reject
    RTS
.mp_ok
  SEC : SBC.b #!Col21_TempestMpCost : STA.l MagicPower

  JSR Col21_GetRoomStamp
  LDA.b $00 : STA.l Tempest_SavedRoomLo
  LDA.b $01 : STA.l Tempest_SavedRoomHi

  ; Turn Link forward ($2F = $02) for Desert Prayer harp performance.
  LDA.b $2F : STA.l Tempest_SavedDir
  LDA.b #$02 : STA.b $2F

  ; Save & apply twilight storm tint only when Lens of Truth and Lamp spotlight are inactive.
  LDA.b #$00 : STA.l Tempest_PpuSaved
  LDA.l Lens_Active : ORA.w $0458 : BNE .skip_tint
    LDA.b $99 : STA.l Tempest_SavedCGWSEL
    LDA.b $9A : STA.l Tempest_SavedCGADSUB
    LDA.b $9C : STA.l Tempest_SavedColR
    LDA.b $9D : STA.l Tempest_SavedColG
    LDA.b $9E : STA.l Tempest_SavedColB
    LDA.b #$01 : STA.l Tempest_PpuSaved
    LDA.b #$00 : STA.b $99      ; CGWSEL: fixed color, full-screen math
    LDA.b #$24 : LDX.b #$45 : LDY.b #$81
    JSR Col21_SetTempestTwilight
.skip_tint

  LDA.b #$01 : STA.l Tempest_State
  LDA.b #!Col21_TempestPrelude : STA.l Tempest_Timer
  LDA.b #$00
  STA.l Tempest_BoltCount
  STA.l Tempest_SubPhase
  STA.l Tempest_RingRad
  STA.l Tempest_RingAng

  ; Duck BGM ($F2 -> $012C) and launch Sanctuary melody + harp shimmer.
  LDA.b #$F2 : STA.w $012C
  LDA.b #$01 : STA.l Tempest_BgmDucked
  LDA.b #$11 : STA.w $012D      ; SFX1.11 Desert Prayer / Choir melody
  LDA.b #$2A : STA.w $012F      ; SFX3.2A harp chord shimmer

  ; Lock stance cleanly during performance.
  LDA.b #$40 : TSB.b $3A
  LDA.b #$01 : TSB.b $50 : STA.w $02E4
  LDA.b #$02 : STA.w $02E3
  RTS
}

; Write signed 8-bit A to 16-bit BG1/BG2 shake ($011A..$011D). M8/X8, DBR=$7E. Keeps X, Y.
Col21_SetTempestShake:
{
  STA.w $011A : STA.w $011C
  BPL .pos
    LDA.b #$FF : STA.w $011B : STA.w $011D
    RTS
.pos
  STZ.w $011B : STZ.w $011D
  RTS
}

; Apply additive storm flash tint (BG3 HUD bit $04 omitted). M8/X8, DBR=$7E. Keeps X, Y.
Col21_SetTempestFlash:
{
  LDA.l Tempest_PpuSaved : BEQ .skip
  LDA.l Lens_Active : BNE .skip
    LDA.b #$33 : STA.b $9A
    LDA.b #$2C : STA.b $9C
    LDA.b #$4E : STA.b $9D
    LDA.b #$92 : STA.b $9E
.skip
  RTS
}

; Apply subtractive storm twilight tint (A=ColR, X=ColG, Y=ColB; BG3 HUD untouched). M8/X8, DBR=$7E.
Col21_SetTempestTwilight:
{
  PHA
  LDA.l Tempest_PpuSaved : BEQ .pop_skip
  LDA.l Lens_Active : BNE .pop_skip
    LDA.b #$B3 : STA.b $9A
    PLA : STA.b $9C
    STX.b $9D
    STY.b $9E
    RTS
.pop_skip
  PLA
  RTS
}

; Cleanly cancel Tempest Harp cast and restore BGM, stance, facing, shake, & color math.
; M8/X8, DBR=$7E. Preserves X, Y.
Col21_CancelTempest:
{
  LDA.l Tempest_BgmDucked : BEQ .chk_state
    LDA.b #$F3 : STA.w $012C    ; restore BGM volume
    LDA.b #$00 : STA.l Tempest_BgmDucked
.chk_state
  LDA.l Tempest_State : BEQ .done
    LDA.b #$00
    STA.l Tempest_State
    STA.l Tempest_Timer
    STA.l Tempest_BoltCount
    STA.l Tempest_SubPhase
    STA.l Tempest_RingRad
    STA.l Tempest_RingAng
    JSR Col21_SetTempestShake   ; zeroes $011A..$011D
    LDA.l Tempest_SavedDir : STA.b $2F
    LDA.l Tempest_PpuSaved : BEQ .no_ppu
      LDA.l Tempest_SavedCGWSEL  : STA.b $99
      LDA.l Tempest_SavedCGADSUB : STA.b $9A
      LDA.l Tempest_SavedColR    : STA.b $9C
      LDA.l Tempest_SavedColG    : STA.b $9D
      LDA.l Tempest_SavedColB    : STA.b $9E
      LDA.b #$00 : STA.l Tempest_PpuSaved
.no_ppu
    STZ.w $02E4
    LDA.b #$40 : TRB.b $3A
    LDA.b #$01 : TRB.b $50
.done
  RTS
}

; Fallback sky-bolt strike offsets around Link when no enemies are in range.
Tempest_FallbackOffX: dw $FFD4, $002C, $0000 ; -44, +44, 0
Tempest_FallbackOffY: dw $FFF0, $FFF0, $0024 ; -16, -16, +36
Tempest_StereoSfx:    db $2A, $6A, $AA       ; center, right, left storm crackles

; Per-frame Tempest Harp 3-act tick (M8/X8, DBR=$7E).
Col21_TickTempest:
{
  LDA.l Tempest_State : BNE .active
    RTS
.cancel_near
  JMP Col21_CancelTempest
.active
  JSR Col21_IsPlayableModule : BCC .cancel_near
  LDA.b $46 : BNE .cancel_near
  LDA.b $11 : BEQ .sub_ok
  CMP.b #$16 : BNE .cancel_near ; allow dungeon UpdatePegs ($16) after crystal-switch strike
.sub_ok
  JSR Col21_GetRoomStamp
  LDA.b $00 : CMP.l Tempest_SavedRoomLo : BNE .cancel_near
  LDA.b $01 : CMP.l Tempest_SavedRoomHi : BNE .cancel_near

  ; Maintain forward-facing Desert Prayer stance lock throughout all 3 acts.
  LDA.b #$02 : STA.b $2F
  LDA.b #$01 : TSB.b $50 : STA.w $02E4
  LDA.b #$02 : STA.w $02E3

  LDA.l Tempest_State
  CMP.b #$01 : BEQ .act1_prelude
  CMP.b #$02 : BNE + : BRL .act2_crescendo : +
  BRL .act3_strike

.act1_prelude
  ; Act 1 audio cues & 3-step progressive storm twilight darkening (72 frames).
  LDA.l Tempest_Timer
  CMP.b #40 : BNE +
    LDA.b #$23 : STA.w $012F    ; SFX3.23 medallion wind swoosh
    BRA .a1_tint
  +
  CMP.b #22 : BNE .a1_tint
    LDA.b #$2A : STA.w $012F    ; SFX3.2A harp chord shimmer
.a1_tint
  LDA.l Tempest_Timer
  CMP.b #50 : BCC .a1_mid
    LDA.b #$24 : LDX.b #$45 : LDY.b #$81
    JSR Col21_SetTempestTwilight
    BRL .tick_timer
.a1_mid
  CMP.b #24 : BCC .a1_deep
    LDA.b #$27 : LDX.b #$48 : LDY.b #$82
    JSR Col21_SetTempestTwilight
    BRL .tick_timer
.a1_deep
  LDA.b #$2A : LDX.b #$4B : LDY.b #$83
  JSR Col21_SetTempestTwilight
  BRL .tick_timer

.act2_crescendo
  ; Building +-1 px tremor on final 20 frames (Timer <= 20 of 36).
  LDA.l Tempest_Timer : CMP.b #21 : BCS .a2_no_shake
    AND.b #$01 : BEQ .a2_neg
      LDA.b #$01 : JSR Col21_SetTempestShake
      BRA .a2_tint
.a2_neg
      LDA.b #$FF : JSR Col21_SetTempestShake
      BRA .a2_tint
.a2_no_shake
  LDA.b #$00 : JSR Col21_SetTempestShake
.a2_tint
  LDA.l Tempest_Timer
  CMP.b #$04 : BEQ .a2_preflash
  CMP.b #$03 : BEQ .a2_preflash
  CMP.b #$02 : BEQ .a2_preflash
    LDA.b #$2A : LDX.b #$4B : LDY.b #$83
    JSR Col21_SetTempestTwilight
    BRL .tick_timer
.a2_preflash
  LDA.l Tempest_PpuSaved : BEQ .a2_done
  LDA.l Lens_Active : BNE .a2_done
    LDA.b #$33 : STA.b $9A
    LDA.b #$28 : STA.b $9C
    LDA.b #$4A : STA.b $9D
    LDA.b #$8E : STA.b $9E
.a2_done
  BRL .tick_timer

.act3_strike
  ; 16-bit sign-extended +-2 px thunder rumble while Timer >= 36.
  LDA.l Tempest_Timer : CMP.b #36 : BCC .a3_no_shake
    AND.b #$02 : BEQ .a3_neg
      LDA.b #$02 : JSR Col21_SetTempestShake
      BRA .a3_vortex
.a3_neg
      LDA.b #$FE : JSR Col21_SetTempestShake
      BRA .a3_vortex
.a3_no_shake
  LDA.b #$00 : JSR Col21_SetTempestShake

.a3_vortex
  ; Expand rotating storm vortex from Timer <= 45 & emit stereo crackles every 6f.
  LDA.l Tempest_Timer : CMP.b #46 : BCS .a3_tint
    LDA.l Tempest_RingRad : CLC : ADC.b #$03
    CMP.b #89 : BCC + : LDA.b #88 : +
    STA.l Tempest_RingRad
    LDA.l Tempest_RingAng : CLC : ADC.b #$02 : AND.b #$1F
    STA.l Tempest_RingAng

    LDA.l Tempest_SubPhase
    BEQ .a3_sfx0
    CMP.b #$06 : BEQ .a3_sfx1
    CMP.b #$0C : BEQ .a3_sfx2
    BRA .a3_sfx_next
.a3_sfx0 : LDX.b #$00 : BRA .a3_sfx_emit
.a3_sfx1 : LDX.b #$01 : BRA .a3_sfx_emit
.a3_sfx2 : LDX.b #$02
.a3_sfx_emit
    LDA.l Tempest_StereoSfx, X : STA.w $012F
.a3_sfx_next
    LDA.l Tempest_SubPhase : INC A : CMP.b #$12 : BCC + : LDA.b #$00 : +
    STA.l Tempest_SubPhase

.a3_tint
  ; 2-beat electric sky flash + fadeout over final 11 frames.
  LDA.l Tempest_Timer
  CMP.b #56 : BCS .a3_flash
  CMP.b #47 : BEQ .a3_flash
  CMP.b #46 : BEQ .a3_flash
  CMP.b #12 : BCS .a3_twilight
  CMP.b #6  : BCS .a3_fade_hi
    LDA.b #$21 : LDX.b #$42 : LDY.b #$80
    JSR Col21_SetTempestTwilight
    BRA .tick_timer
.a3_fade_hi
    LDA.b #$23 : LDX.b #$44 : LDY.b #$81
    JSR Col21_SetTempestTwilight
    BRA .tick_timer
.a3_twilight
    LDA.b #$2A : LDX.b #$4B : LDY.b #$83
    JSR Col21_SetTempestTwilight
    BRA .tick_timer
.a3_flash
  JSR Col21_SetTempestFlash

.tick_timer
  LDA.l Tempest_Timer : BEQ .phase_end
  DEC A : STA.l Tempest_Timer
  BEQ .phase_end
  RTS

.phase_end
  LDA.l Tempest_State
  CMP.b #$01 : BEQ .to_crescendo
  CMP.b #$02 : BEQ .to_strike
    JMP Col21_CancelTempest

.to_crescendo
  ; Act 1 -> Act 2 (18f inward convergence crescendo).
  LDA.b #$02 : STA.l Tempest_State
  LDA.b #!Col21_TempestCrescendo : STA.l Tempest_Timer
  LDA.b #$2C : STA.w $012E      ; SFX2.2C medallion chime
  LDA.b #$09 : STA.w $012D      ; SFX1.09 storm wind
  RTS

.to_strike
  ; Act 2 -> Act 3 (46f thunder strike + radial storm vortex).
  LDA.b #$03 : STA.l Tempest_State
  LDA.b #!Col21_TempestStrike : STA.l Tempest_Timer
  LDA.b #$08 : STA.l Tempest_RingRad
  LDA.b #$00
  STA.l Tempest_BoltCount
  STA.l Tempest_RingAng
  STA.l Tempest_SubPhase
  LDA.b #$2E : STA.w $012E      ; SFX2.2E thunder boom
  LDA.b #$01 : STA.w $012F      ; SFX3.01 (MagicBat_SpawnLightning) thunderbolt crash
  LDA.b #$02 : JSR Col21_SetTempestShake
  JSR Col21_SetTempestFlash
if defined("SKY_D8_GATE_DEFINED")
  JSL SkyD8Gate_OnTempestStrike|$800000
endif

.rad_calc
  ; Strike radius & damage: 96px/8dmg normal, 120px/10dmg wet or rain storm.
  LDA.b $5B : ORA.w $0359 : ORA.w $0345 : BNE .wet_rad
  LDA.l StoryProgress2 : AND.b #!Story2_Part0Storm : BNE .wet_rad
    LDA.b #!Col21_TempestDamage : STA.b $0B
    REP #$20 : LDA.w #!Col21_TempestRadNorm : STA.b $0C : SEP #$20
    BRA .scan_targets
.wet_rad
    LDA.b #!Col21_TempestDamageWet : STA.b $0B
    REP #$20 : LDA.w #!Col21_TempestRadWet  : STA.b $0C : SEP #$20

.scan_targets
  REP #$20
  LDA.b $22 : CLC : ADC.w #$0008 : STA.b $00 ; Link center X
  LDA.b $20 : CLC : ADC.w #$0008 : STA.b $02 ; Link center Y
  SEP #$20

  LDY.b #$0F
.loop
  LDA.w SprState, Y
  CMP.b #$09 : BEQ .alive
  CMP.b #$0B : BEQ .alive
    BRL .next
.alive
  LDA.w SprX, Y : STA.b $04 : LDA.w SprXH, Y : STA.b $05
  LDA.w SprY, Y : STA.b $06 : LDA.w SprYH, Y : STA.b $07
  REP #$20
  LDA.b $04 : CLC : ADC.w #$0008 : SEC : SBC.b $00 : JSR Col21_Abs16
  CMP.b $0C : BCC + : BRL .next16 : +
  LDA.b $06 : CLC : ADC.w #$0008 : SEC : SBC.b $02 : JSR Col21_Abs16
  CMP.b $0C : BCC + : BRL .next16 : +
  SEP #$20

  ; Toggle crystal switches ($1E) in thunder radius!
  LDA.w SprType, Y : CMP.b #$1E : BNE .chk_enemy
    LDA.w SprTimerA, Y : BNE .next
    LDA.l $7EC172 : EOR.b #$01 : STA.l $7EC172
    LDA.b $1B : BEQ + : LDA.b #$16 : STA.b $11 : +
    LDA.b #$18 : STA.w SprTimerA, Y
    JSR Col21_RecordTempestBolt
    BRA .next

.chk_enemy
  JSR Col21_IsDamageableEnemy : BCC .next
    LDA.b #!Col21_TempestStun : STA.b $0E ; 60-frame shock stun
    LDA.b $0B                             ; 8 dmg dry / 10 dmg wet
    JSR Col21_DamageAndStunSpriteY
    JSR Col21_RecordTempestBolt
    BRA .next

.next16
  SEP #$20
.next
  DEY : BMI .after_scan
  BRL .loop

.after_scan
  ; If zero targets were nearby, spawn 3 dramatic sky bolts in a triangle around Link!
  LDA.l Tempest_BoltCount : BNE .done
  LDY.b #$00
.fb_loop
  TYA : ASL A : TAX
  REP #$20
  LDA.b $22 : CLC : ADC.l Tempest_FallbackOffX, X : STA.b $04
  LDA.b $20 : CLC : ADC.l Tempest_FallbackOffY, X : STA.b $06
  SEP #$20
  JSR Col21_RecordTempestBolt
  INY : CPY.b #$03 : BCC .fb_loop
.done
  RTS
}

; Record bolt strike world coord ($04=X16, $06=Y16) into Tempest_Bolt0..2 if < 3 stored.
; M8/X8, DBR=$7E. Preserves Y.
Col21_RecordTempestBolt:
{
  LDA.l Tempest_BoltCount : CMP.b #$03 : BCS .full
  ASL #2 : TAX
  LDA.b $04 : STA.l Tempest_Bolt0XLo, X
  LDA.b $05 : STA.l Tempest_Bolt0XHi, X
  LDA.b $06 : STA.l Tempest_Bolt0YLo, X
  LDA.b $07 : STA.l Tempest_Bolt0YHi, X
  LDA.l Tempest_BoltCount : INC A : STA.l Tempest_BoltCount
.full
  RTS
}

; =============================================================================
; 8. PER-FRAME MASTER TICK (CALLED FROM LinkMain_FrameHook IN Masks/mask_routines.asm)
; =============================================================================
; In:  M8, X inherited (8 or 16), DBR any.
; Out: Preserves X/Y/DBR/P (A is caller-saved by LinkMain_FrameHook).
Col21Items_FrameTick:
{
  PHP : SEP #$20 : PHA
  ; Fast idle exit before PHB/PHX/PHY when WRAM initialized and all items idle.
  LDA.l Col21_Magic   : CMP.b #(!Col21_MagicWord&$FF) : BNE .full
  LDA.l Col21_Magic+1 : CMP.b #(!Col21_MagicWord>>8)  : BNE .full
  LDA.l Beetle_Active : ORA.l Lens_Active : ORA.l Tempest_State : ORA.l Lens_ChestGameSeen : ORA.l Lens_HoleShown : ORA.l Lens_PowerFloorShown : BNE .full
if defined("SKY_D8_GATE_DEFINED")
  ; Sky ceremony halo / $87 shatter timers outlive the Harp song: keep ticking them.
  LDA.l SkyD8Gate_ShatterTmr : ORA.l SkyD8Gate_CeremonyTmr : BNE .full
endif
  PLA : PLP
  RTL
.full
  PHB : REP #$30 : PHX : PHY
  SEP #$30
  LDA.b #$7E : PHA : PLB
  JSR Col21_EnsureWramInit

  JSR Col21_TickBeetle
  JSR Col21_TickLens
  JSR Lens_SyncPowerFloor
  JSR Lens_MaintainChestGameState
  JSR Col21_TickTempest
if defined("SKY_D8_GATE_DEFINED")
  JSL SkyD8Gate_FrameTick|$800000
endif

  REP #$30 : PLY : PLX : PLB : SEP #$20 : PLA : PLP
  RTL
}

; =============================================================================
; 9. POST-ANCILLA OAM RENDERER (CALLED FROM GustJar_LinkPoseOamHook)
; =============================================================================
; In:  M8/X8, DBR=$0D (caller preserves X/Y).
; Out: Preserves full $00..$0F scratch, DBR, M8/X8.
Col21Items_RenderOam:
{
  ; Ultra-fast idle check before touching stack/DP (~16 cycles when all inactive).
  LDA.l Col21_Magic : CMP.b #(!Col21_MagicWord&$FF) : BNE .fast_exit
  LDA.l Beetle_Active : ORA.l Tempest_State : ORA.l Lens_Active : BNE .need_draw
.fast_exit
  RTL

.need_draw
  PHB
  REP #$20
  LDA.b $00 : PHA : LDA.b $02 : PHA : LDA.b $04 : PHA : LDA.b $06 : PHA
  LDA.b $08 : PHA : LDA.b $0A : PHA : LDA.b $0C : PHA : LDA.b $0E : PHA
  SEP #$20
  LDA.b #$7E : PHA : PLB

  LDA.b $11 : BEQ .render_sub_ok
  CMP.b #$16 : BNE .exit        ; keep lightning bolts visible during peg-toggle ($16)!
.render_sub_ok
  JSR Col21_IsPlayableModule : BCC .exit

  JSR Col21_DrawBeetleOam
  JSR Col21_DrawLensOam
  JSR Col21_DrawTempestOam

.exit
  REP #$20
  PLA : STA.b $0E : PLA : STA.b $0C : PLA : STA.b $0A : PLA : STA.b $08
  PLA : STA.b $06 : PLA : STA.b $04 : PLA : STA.b $02 : PLA : STA.b $00
  SEP #$20
  PLB
  RTL
}

Col21_OamPrioTbl:
  db $20, $10, $30, $20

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

; Emit one 16x16 OAM entry (high-table size bit $02) at slot Y, X.
; In: $04=sx, $05=sy, A=tile, $06=attr. Advances Y+=4, X+=1. M8/X8.
Col21_EmitOam16:
{
  PHA
  LDA.b $04 : STA.b ($90), Y : INY
  LDA.b $05 : STA.b ($90), Y : INY
  PLA       : STA.b ($90), Y : INY
  LDA.b $06 : STA.b ($90), Y : INY
  PHY : TXY : LDA.b #$02 : STA.b ($92), Y : PLY
  INX
  RTS
}

; Clockwork Beetle: 16x16 approved horned flapping scarab (clockwork_beetle.4bpp at $09,
; SP-1 pal 1) + 8x8 oval shadow + 4-pip battery arc + A-boost trail + State 3 pop!
Col21_BeetleDirFlip:
  db $00, $80, $40, $00         ; 0=U, 2=D(V-flip), 4=L(H-flip), 6=R
Col21_BeetlePipOffX:
  db $FC, $02, $08, $0E         ; -4, +2, +8, +14
Col21_BeetlePipOffY:
  db $F6, $F4, $F4, $F6         ; -10, -12, -12, -10
Col21_BeetleTrailX:
  db $04, $04, $10, $F8         ; U:+4, D:+4, L:+16, R:-8
Col21_BeetleTrailY:
  db $0E, $F8, $04, $04         ; U:+14, D:-8, L:+4, R:+4
Col21_BeetleEndDiagX:
  db $00, $08, $00, $08
Col21_BeetleEndDiagY:
  db $00, $00, $08, $08

Col21_DrawBeetleOam:
{
  LDA.l Beetle_Active
  CMP.b #$01 : BEQ .draw_fly
  CMP.b #$03 : BNE + : BRL .draw_end : +
  RTS

.draw_fly
  REP #$20
  LDA.l Beetle_XLo : STA.b $00
  LDA.l Beetle_YLo : STA.b $02
  SEP #$20
  JSR Col21_WorldToScreen : BCS + : RTS : +

  LDA.b #$07                    ; up to 7 OAM sprites (beetle + shadow + 4 pips + boost trail)
  JSR Col21_AllocC_Clamped : BCS + : RTS : +
  STA.b $0D                     ; $0D = allocated slot cap (1..7)
  LDX.b #$00 : LDY.b #$00

  ; Save base screen (sx, sy) for shadow, pips, and boost trail
  LDA.b $04 : STA.b $08
  LDA.b $05 : STA.b $09

  ; Sprite 0: 16x16 Clockwork Beetle hovering -4px (+5px dip during Y swoop dive)
  LDA.l Beetle_Anim : LSR #2 : AND.b #$07 : PHX : TAX
  LDA.l Col21_BobTbl, X : PLX : CLC : ADC.b $05 : SEC : SBC.b #$04
  PHA
  LDA.l Beetle_Flags : BIT.b #$02 : BEQ .no_swoop_dip
    PLA : CLC : ADC.b #$05 : BRA .st_bs_y
.no_swoop_dip
    PLA
.st_bs_y
  STA.b $05
  ; Base priority ($65 & $30, fallback $EE) + Pal 2 ($04), flashing Pal 1 ($02) in final 48 frames
  LDA.b #$04 : STA.b $0A
  LDA.l Beetle_Timer : CMP.b #49 : BCS .b_pal_ok
    LDA.b $1A : AND.b #$04 : BEQ .b_pal_ok
      LDA.b #$02 : STA.b $0A
.b_pal_ok
  JSR Col21_GetLinkPrio : ORA.b $0A : STA.b $06
  PHX
  LDA.l Beetle_Dir : LSR A : AND.b #$03 : TAX
  LDA.l Col21_BeetleDirFlip, X : ORA.b $06 : STA.b $06
  PLX
  LDA.b #$09                    ; custom 16x16 clockwork_beetle.4bpp at VRAM $4090/$4190
  JSR Col21_EmitOam16

  ; Sprite 1: complete vanilla 8x8 oval ground drop-shadow ($38, Pal 4 = $28)
  CPX.b $0D : BCC + : BRL .fly_pad : +
  LDA.b $08 : CLC : ADC.b #$04 : STA.b $04
  LDA.b $09 : CLC : ADC.b #$0D : STA.b $05
  LDA.b #$28 : STA.b $06
  LDA.b #$38
  JSR Col21_EmitOam8

  ; Sprites 2..5: 4-pip flight battery gauge arc above beetle
  LDA.l Beetle_Timer
  CMP.b #181 : BCC + : LDA.b #$04 : BRA .got_pips : +
  CMP.b #121 : BCC + : LDA.b #$03 : BRA .got_pips : +
  CMP.b #61  : BCC + : LDA.b #$02 : BRA .got_pips : +
  LDA.b #$01
.got_pips
  STA.b $0A                     ; $0A = active pip count (1..4)
  LDA.b #$34 : STA.b $0B        ; default cyan/gold Pal 2
  LDA.l Beetle_Timer : CMP.b #61 : BCS .pips_draw
    CMP.b #25 : BCC .pip_fast_blink
      LDA.b $1A : AND.b #$04 : BEQ .pips_draw
        LDA.b #$32 : STA.b $0B : BRA .pips_draw
.pip_fast_blink
    LDA.b $1A : AND.b #$02 : BEQ .pips_draw
      LDA.b #$32 : STA.b $0B
.pips_draw
  LDA.b #$00 : STA.b $0C
.pip_loop
  CPX.b $0D : BCS .fly_pad
  LDA.b $0C : CMP.b $0A : BCS .chk_trail
  PHX : TAX
  LDA.l Col21_BeetlePipOffY, X : STA.b $05
  LDA.l Col21_BeetlePipOffX, X
  PLX
  JSR Col21_BeetleAddOffsetXY : BCC .pip_next ; 16-bit clip: no left/right/top wrap!
    LDA.b $0B : STA.b $06
    LDA.b #$8D : JSR Col21_EmitOam8
.pip_next
  INC.b $0C
  BRA .pip_loop

.chk_trail
  ; Sprite 6: A-boost golden exhaust spark opposite facing
  CPX.b $0D : BCS .fly_pad
  LDA.l Beetle_Flags : BIT.b #$01 : BEQ .fly_pad
    LDA.l Beetle_Dir : LSR A : AND.b #$03 : PHX : TAX
    LDA.l Col21_BeetleTrailY, X : STA.b $05
    LDA.l Col21_BeetleTrailX, X
    PLX
    JSR Col21_BeetleAddOffsetXY : BCC .fly_pad
      LDA.b $1A : AND.b #$01 : BEQ + : INC.b $04 : +
      LDA.b #$32 : STA.b $06
      LDA.b #$8D : JSR Col21_EmitOam8

.fly_pad
  CPX.b $0D : BCS .fly_done
  LDA.b #$F0 : STA.b $05
  LDA.b #$8D : JSR Col21_EmitOam8
  BRA .fly_pad
.fly_done
  RTS

.draw_end
  ; State 3 (14f): spinning beetle fade + 4 expanding radial gear-spark bursts
  REP #$20
  LDA.l Beetle_XLo : STA.b $00
  LDA.l Beetle_YLo : STA.b $02
  SEP #$20
  JSR Col21_WorldToScreen : BCS + : RTS : +

  LDA.b #$06                    ; up to 6 OAM sprites
  JSR Col21_AllocC_Clamped : BCS + : RTS : +
  STA.b $0D                     ; $0D = allocated slot cap (1..6)
  LDX.b #$00 : LDY.b #$00
  LDA.b $04 : STA.b $08
  LDA.b $05 : STA.b $09

  LDA.l Beetle_AuxTimer : CMP.b #$07 : BCC .end_sparks
    LDA.b $09 : SEC : SBC.b #$04 : STA.b $05
    LDA.b #$04 : STA.b $0A
    LDA.l Beetle_AuxTimer : AND.b #$02 : BEQ + : LDA.b #$02 : STA.b $0A : +
    JSR Col21_GetLinkPrio : ORA.b $0A : STA.b $06
    PHX
    LDA.l Beetle_Dir : LSR A : AND.b #$03 : TAX
    LDA.l Col21_BeetleDirFlip, X : ORA.b $06 : STA.b $06
    PLX
    LDA.b #$09 : JSR Col21_EmitOam16

.end_sparks
  ; Radial burst dist = (14 - AuxTimer) * 2 (0..26 px)
  LDA.b #!Col21_BeetleEndFrames : SEC : SBC.l Beetle_AuxTimer : ASL A : STA.b $0A
  LDA.b #$00 : STA.b $0C
.end_loop
  LDA.b $0C : CMP.b #$04 : BCS .end_pad
  CPX.b $0D : BCS .end_pad
  ; X: odd indices (+8 + dist), even indices (-dist)
  LDA.b $0C : BIT.b #$01 : BNE .es_right
    LDA.b $08 : CMP.b $0A : BCC .es_next
    SEC : SBC.b $0A : STA.b $04 : BRA .es_y
.es_right
    LDA.b $08 : CLC : ADC.b #$08 : ADC.b $0A
    BCS .es_next
    CMP.b #$F8 : BCS .es_next
    STA.b $04
.es_y
  ; Y: indices 0..1 (-dist), indices 2..3 (+8 + dist)
  LDA.b $0C : BIT.b #$02 : BNE .es_down
    LDA.b $09 : CMP.b $0A : BCC .es_next
    SEC : SBC.b $0A : BRA .es_clipy
.es_down
    LDA.b $09 : CLC : ADC.b #$08 : ADC.b $0A
    BCS .es_next
.es_clipy
  CMP.b #$2A : BCC .es_next
  CMP.b #$E0 : BCS .es_next
  STA.b $05
  LDA.b $0C : EOR.b $1A : AND.b #$01 : BEQ .es_pal2
    LDA.b #$32 : BRA .es_emit
.es_pal2
    LDA.b #$34
.es_emit
  STA.b $06
  LDA.l Beetle_AuxTimer : CMP.b #$08 : BCS .es_star
    LDA.b #$8D : BRA .es_do
.es_star
    LDA.b #$B7
.es_do
  JSR Col21_EmitOam8
.es_next
  INC.b $0C
  BRA .end_loop

.end_pad
  CPX.b $0D : BCS .end_done
  LDA.b #$F0 : STA.b $05
  LDA.b #$8D : JSR Col21_EmitOam8
  BRA .end_pad
.end_done
  RTS
}

; =============================================================================
; 5B. LINK OAM 16-BIT CLIPPER DURING BEETLE FLIGHT ($0DAA18 HOOK, BANK $69)
; =============================================================================
; Prevents vanilla 8-bit ($22-$E2, $20-$E8) wrapping Link's body/head/shadow
; into visible screen corners when Clockwork Beetle pans the camera offscreen.
; Entry from $0DAA18: any M/X, DBR=$0D. Exit: M=8, X=8, $0E=1, DBR=$0D.
Col21_BeetleClipLinkOam:
{
  SEP #$30
  LDA.b #$01 : STA.b $0E
  LDA.l Col21_Magic : CMP.b #(!Col21_MagicWord&$FF) : BNE .fast_exit
  LDA.l Beetle_Active : BNE .clip
.fast_exit
  RTL

.clip
  PHB
  REP #$20
  LDA.b $02 : PHA : LDA.b $04 : PHA : LDA.b $06 : PHA : LDA.b $08 : PHA
  LDA.b $22 : SEC : SBC.b $E2 : STA.b $02 ; 16-bit Link screen X
  LDA.b $20 : SEC : SBC.b $E8 : STA.b $04 ; 16-bit Link screen Y
  SEP #$20
  LDA.b #$7E : PHA : PLB        ; DBR=$7E for .w OAM ($0800/$0A20) & $0352
  REP #$30
  LDA.w $0352 : TAX             ; X = base byte offset in $0800
  LSR #2 : TAY                  ; Y = base slot index in $0A20
  SEP #$20
  LDA.b #$0C : STA.b $09        ; Link uses 12 OAM slots

.slot_loop
  LDA.w $0801, X : CMP.b #$F0 : BEQ .next_slot
    ; Signed 8-bit dy = oam_y - $01 -> 16-bit part_y = link_sy + dy
    SEC : SBC.b $01
    REP #$20
    AND.w #$00FF
    CMP.w #$0080 : BCC + : ORA.w #$FF00 : +
    CLC : ADC.b $04 : STA.b $06
    ; Visible Y range: [-15 .. 223] (part_y + 15 < 239)
    CLC : ADC.w #$000F
    CMP.w #$00EF : BCS .hide_slot

    ; Signed 8-bit dx = oam_x - $00 -> 16-bit part_x = link_sx + dx
    SEP #$20
    LDA.w $0800, X : SEC : SBC.b $00
    REP #$20
    AND.w #$00FF
    CMP.w #$0080 : BCC + : ORA.w #$FF00 : +
    CLC : ADC.b $02
    PHA
    ; Visible X range: [-15 .. 255] (part_x + 15 < 271)
    CLC : ADC.w #$000F
    CMP.w #$010F : BCS .hide_pop

    PLA                         ; A = visible 16-bit part_x
    SEP #$20
    XBA : AND.b #$01 : PHA : XBA ; 1,S = bit 0 of X high byte (1 if < 0)
    STA.w $0800, X
    LDA.b $06 : STA.w $0801, X
    LDA.w $0A20, Y : AND.b #$FE : ORA 1, S : STA.w $0A20, Y
    PLA
    BRA .next_slot

.hide_pop
  PLA
.hide_slot
  SEP #$20
  LDA.b #$F0 : STA.w $0801, X
  LDA.b #$00 : STA.w $0800, X
  LDA.w $0A20, Y : ORA.b #$01 : STA.w $0A20, Y
.next_slot
  INX #4 : INY
  DEC.b $09 : BEQ .done_clip
  BRL .slot_loop

.done_clip
  REP #$20
  PLA : STA.b $08 : PLA : STA.b $06 : PLA : STA.b $04 : PLA : STA.b $02
  SEP #$30
  PLB
  RTL
}

pushpc
org $0DAA18 ; @hook module=Items name=Col21_BeetleClipLinkOam kind=jsl target=Col21_BeetleClipLinkOam expected_m=8 expected_x=8 protected_size=6
  assert read4($0DAA18) == $01A930E2 && read2($0DAA1C) == $0E85, "PlayerOam_RunFinalAdjustments moved"
  JSL Col21_BeetleClipLinkOam|$800000
  NOP #2
assert pc() == $0DAA1E
pullpc

; Lens of Truth: true-sight glints, wisps, chest X-ray, secret glints, & spectral sprites.
Col21_DrawLensOam:
{
  LDA.l Lens_Active : BNE + : RTS : +
  ; Only the Lens orbit accompanies the floor. The four torches own chest reveal.
  JSR Lens_InGloveRoom : BCS .orbit_only
  REP #$20
  LDA.w $0FE4 : CLC : ADC.w #$0018 : CMP.w #$0031
  SEP #$20
  BCC .alloc_full
.orbit_only
    ; Region C has < 6 free slots: degrade cleanly to 1-slot glint (or skip if full).
    LDA.b #$01 : JSR Col21_AllocC_Clamped : BCS + : RTS : +
    JSR Col21_GetLinkPrio : ORA.b #$08 : STA.b $06
    LDX.b #$00 : LDY.b #$00
    JSR Col21_DrawLensSlot0
    CPX.b #$01 : BCS .slot0_done
      LDA.b #$F0 : STA.b $05
      LDA.b #$8D : JSR Col21_EmitOam8
.slot0_done
    RTS

.alloc_full
  LDA.b #$18                    ; up to 6 shimmer markers (24 bytes)
  JSL !Col21_OamAllocC
  JSR Col21_GetLinkPrio : ORA.b #$08 : STA.b $06 ; mystical pal 4
  LDX.b #$00 : LDY.b #$00

  ; Slot 0: subtle orbiting glint above Link confirming Lens active (16-bit clipped).
  JSR Col21_DrawLensSlot0

.draw_extras
  ; Arbitrate shared VRAM $4090 / tile $09: $07 = 0 iff free for Lens item reveal.
  LDA.l Beetle_Active : ORA.l Tempest_State : ORA.w $0301 : ORA.w $037A : BNE .slot09_busy
    JSR Lens_CheckReceiptBusy : BCS .slot09_busy
      STZ.b $07
      BRA .run_extras
.slot09_busy
  LDA.b #$FF : STA.l Lens_LoadedItemId
  LDA.b #$00 : STA.l Lens_RevealArtReady
  INC A : STA.b $07
.run_extras
  JSR Col21_DrawLensWispAndChests
  LDA.b $07 : BNE .reload_mystic
    LDA.b #$00 : STA.l Lens_RevealArtReady
.reload_mystic
  JSR Col21_GetLinkPrio : ORA.b #$08 : STA.b $06

.scan_hidden
  LDA.b #$0F : STA.b $0D
.h_loop
  CPX.b #$06 : BCC + : JMP .h_done : +
  PHX : LDX.b $0D
  LDA.w SprState, X : CMP.b #$09 : BEQ .h_chk
  CMP.b #$0B : BNE .h_next
.h_chk
  LDA.w SprProps, X : BIT.b #$40 : BNE .h_range
  LDA.w SprGfxProps, X : BIT.b #$40 : BNE .h_range
  LDA.w SprPause, X : BNE .h_range
  LDA.w SprType, X
  CMP.b #$B4 : BEQ .h_range     ; Night Poe
  CMP.b #$4D : BEQ .h_range     ; They / Ghost
  CMP.b #$CD : BEQ .h_range     ; Thunder Ghost
  CMP.b #$9B : BEQ .h_range     ; Wizzrobe
  CMP.b #$C1 : BEQ .h_range     ; Dark Link
  CMP.b #$83 : BEQ .h_range     ; Shiro
  CMP.b #$F2 : BNE .h_next      ; Goron Cast: Darmani Spirit ($05 / Role $09) only
  LDA.w $0E30, X : CMP.b #$05 : BNE .h_next
  LDA.w $0DB0, X : CMP.b #$09 : BNE .h_next
.h_range
  JSL Lens_IsSpriteRevealed
  BCC .h_next
  LDA.w SprX, X : STA.b $00 : LDA.w SprXH, X : STA.b $01
  LDA.w SprY, X : STA.b $02 : LDA.w SprYH, X : STA.b $03
  PLX
  JSR Col21_WorldToScreen : BCC .h_step
  LDA.b #$B7 : JSR Col21_EmitOam8
  BRA .h_step
.h_next
  PLX
.h_step
  DEC.b $0D : BMI + : JMP .h_loop : +

.h_pad
  CPX.b #$06 : BCS .h_done
  LDA.b #$F0 : STA.b $05
  LDA.b #$8D : JSR Col21_EmitOam8
  BRA .h_pad
.h_done
  RTS
}

; 32-step signed unit circle table [-127..+127] (40 B so Tempest_Cos32 = +8).
Tempest_Sin32:
  db $00, $19, $31, $47, $5A, $6A, $75, $7D
Tempest_Cos32:
  db $7F, $7D, $75, $6A, $5A, $47, $31, $19
  db $00, $E7, $CF, $B9, $A6, $96, $8B, $83
  db $81, $83, $8B, $96, $A6, $B9, $CF, $E7
  db $00, $19, $31, $47, $5A, $6A, $75, $7D
Tempest_VortexAngOff:
  db 0, 5, 11, 16, 21, 27
Tempest_SegOffY:
  dw $FFD2, $FFE0, $FFEE, $FFFC ; -46, -32, -18, -4 (top-down sky descent onto target center)

; Multiply signed 8-bit A (-127..+127) by unsigned radius $0D (0..127) >> 7.
; Entry: M8/X8, A = signed trig value, $0D = unsigned radius (0..88).
; Exit:  M16/X8, A = signed 16-bit (s * r) >> 7. Clobbers $00..$03, Y. Keeps X, $04..$0F.
Col21_ScaleByR:
{
  TAY                           ; capture sign of A into P.N before PHP
  PHP
  BPL + : EOR.b #$FF : INC A : +
  REP #$20
  AND.w #$00FF : STA.b $00
  LDA.w #$0000 : STA.b $02
  LDA.b $0D : AND.w #$00FF
  BEQ .done
  LDY.b #$07
.bit
  LSR A : BCC .skip_add
    PHA
    LDA.b $02 : CLC : ADC.b $00 : STA.b $02
    PLA
.skip_add
  ASL.b $00
  DEY : BNE .bit
.done
  LDA.b $02 : ASL A : XBA : AND.w #$00FF
  PLP                           ; restores M8/X8 & N=sign(s) while preserving B=0, A_lo=mag
  BPL .pos
    REP #$20
    EOR.w #$FFFF : INC A
    RTS
.pos
  REP #$20
  RTS
}

; Store 16-bit Link screen center into $08..$09 (X) and $0A..$0B (Y).
; In/Out: M8/X8, DBR=$7E. Keeps X, Y.
Col21_LinkCenterScreen16:
{
  REP #$20
  LDA.b $22 : SEC : SBC.b $E2 : CLC : ADC.w #$0008 : STA.b $08
  LDA.b $20 : SEC : SBC.b $E8 : CLC : ADC.w #$0008 : STA.b $0A
  SEP #$20
  RTS
}

; Draw 16x16 Oracle Harp close to Link's praying hands/chest at (LinkX+1, LinkY+2+pulse).
; Entry: M8/X8, DBR=$7E, A = Y strum pulse (0 or 1), X/Y = OAM cursors. Preserves/updates X, Y.
Col21_DrawCloseHarpOam:
{
  STA.b $0A
  REP #$20
  LDA.b $22 : INC A : STA.b $00
  LDA.b $20 : CLC : ADC.w #$0002 : STA.b $02
  SEP #$20
  JSR Col21_WorldToScreen : BCC .skip
    LDA.b $05 : CLC : ADC.b $0A : STA.b $05
    LDA.b #$34 : STA.b $06      ; prio 3, Pal 2 (exempt from twilight subtract)
    LDA.b #$09                  ; tempest_harp.4bpp at $4090/$4190
    JSR Col21_EmitOam16
.skip
  RTS
}

; Emit one 8x8 Tempest sparkle/mote/orb around ($08..$09, $0A..$0B).
; Entry: M8/X8, DBR=$7E, $0C=orb idx, $0D=radX, $0E=radY, $0F=angle (0..31).
; Exit: M8/X8, updates OAM cursors X/Y if onscreen (0<=sx<248, 42<=sy<224).
Col21_EmitSparkleAt:
{
  PHX : PHY
  LDX.b $0F
  LDA.l Tempest_Cos32, X : JSR Col21_ScaleByR ; M16 A=dx
  CLC : ADC.b $08 : STA.b $04
  SEP #$20
  LDA.b $0E : STA.b $0D
  LDX.b $0F
  LDA.l Tempest_Sin32, X : JSR Col21_ScaleByR ; M16 A=dy
  CLC : ADC.b $0A : STA.b $06
  SEP #$20
  PLY : PLX

  REP #$20
  LDA.b $04 : CMP.w #$00F8 : BCS .off16
  LDA.b $06 : CMP.w #$002A : BCC .off16
  CMP.w #$00E0 : BCS .off16
  SEP #$20
  LDA.b $06 : STA.b $05
  LDA.b $0C : EOR.b $1A : AND.b #$01 : BEQ .pal1
    LDA.b #$34 : STA.b $06
    LDA.b #$8D : JSR Col21_EmitOam8
    RTS
.pal1
  LDA.b #$32 : STA.b $06
  LDA.b #$B7 : JSR Col21_EmitOam8
  RTS
.off16
  SEP #$20
  RTS
}

; Tempest Harp OAM Renderer (Region C):
;   Act 1 (7 sprites): 16x16 harp close to chest/hands + 6 rising 3D helical sparkles.
;   Act 2 (7 sprites): 16x16 harp close to chest/hands + 6 motes converging 42->8 px.
;   Act 3 Timer >= 26 (15 sprites): staggered descending sky-to-ground forked bolts.
;   Act 3 Timer < 26  (12 sprites): 16x16 ground bursts + 6-orb expanding storm vortex.
Col21_DrawTempestOam:
{
  LDA.l Tempest_State : BNE + : RTS : +
  CMP.b #$01 : BEQ .draw_act1
  CMP.b #$02 : BNE + : BRL .draw_act2 : +
  BRL .draw_act3

.draw_act1
  LDA.b #$07                    ; up to 7 OAM sprites (1 close harp + 6 rising helical sparkles)
  JSR Col21_AllocC_Clamped : BCS + : RTS : +
  PHA                           ; 1,S = allocated slot cap (1..7)
  LDX.b #$00 : LDY.b #$00
  LDA.l Tempest_Timer : LSR #3 : AND.b #$01
  JSR Col21_DrawCloseHarpOam

  JSR Col21_LinkCenterScreen16
  LDA.b #!Col21_TempestPrelude : SEC : SBC.l Tempest_Timer
  LSR #2                        ; gentle upward drift 0..17 px across 72f prelude
  REP #$20
  AND.w #$00FF : STA.b $00
  LDA.b $0A : SEC : SBC.b $00 : STA.b $0A
  SEP #$20
  LDA.b #$00 : STA.b $0C
.a1_loop
  TXA : CMP 1, S : BCS .a1_pad
  LDA.b $0C : CMP.b #$06 : BCS .a1_pad
  LDA.b #15 : STA.b $0D         ; 15 px horizontal spiral radius
  LDA.b #5  : STA.b $0E         ; 5 px vertical perspective radius
  LDA.b #!Col21_TempestPrelude : SEC : SBC.l Tempest_Timer : LSR A
  PHX : LDX.b $0C
  CLC : ADC.l Tempest_VortexAngOff, X
  AND.b #$1F : STA.b $0F
  PLX
  JSR Col21_EmitSparkleAt
  INC.b $0C
  BRA .a1_loop
.a1_pad
  TXA : CMP 1, S : BCS .a1_done
  LDA.b #$F0 : STA.b $05
  LDA.b #$8D : JSR Col21_EmitOam8
  BRA .a1_pad
.a1_done
  PLA
  RTS

.draw_act2
  LDA.b #$07                    ; up to 7 OAM sprites (1 close glowing harp + 6 converging motes)
  JSR Col21_AllocC_Clamped : BCS + : RTS : +
  PHA                           ; 1,S = allocated slot cap (1..7)
  LDX.b #$00 : LDY.b #$00
  LDA.l Tempest_Timer : LSR #2 : AND.b #$01
  JSR Col21_DrawCloseHarpOam

  REP #$20
  LDA.b $22 : SEC : SBC.b $E2 : CLC : ADC.w #$0009 : STA.b $08
  LDA.b $20 : SEC : SBC.b $E8 : CLC : ADC.w #$000A : STA.b $0A
  SEP #$20
  LDA.b #$00 : STA.b $0C
.a2_loop
  TXA : CMP 1, S : BCS .a2_pad
  LDA.b $0C : CMP.b #$06 : BCS .a2_pad
  LDA.l Tempest_Timer : CLC : ADC.b #$06
  STA.b $0D : STA.b $0E         ; 42 -> 7 px smooth radial convergence over 36f
  LDA.b #!Col21_TempestCrescendo : SEC : SBC.l Tempest_Timer : LSR A
  PHX : LDX.b $0C
  CLC : ADC.l Tempest_VortexAngOff, X
  AND.b #$1F : STA.b $0F
  PLX
  JSR Col21_EmitSparkleAt
  INC.b $0C
  BRA .a2_loop
.a2_pad
  TXA : CMP 1, S : BCS .a2_done
  LDA.b #$F0 : STA.b $05
  LDA.b #$8D : JSR Col21_EmitOam8
  BRA .a2_pad
.a2_done
  PLA
  RTS

.draw_act3
  LDA.l Tempest_Timer : CMP.b #34 : BCS .draw_pillars
  BRL .draw_vortex

.draw_pillars
  JMP Col21_DrawTempestPillars_Bank69Tail

.draw_vortex
  ; Ground bursts (Timer 33..20) + 6-orb rotating expanding storm vortex (up to 12 sprites).
  LDA.b #$0C
  JSR Col21_AllocC_Clamped : BCS + : RTS : +
  PHA                           ; 1,S = allocated slot cap (1..12)
  LDX.b #$00 : LDY.b #$00

  LDA.l Tempest_Timer : CMP.b #20 : BCC .vx_ring
    LDA.b #$00 : STA.b $0C
.br_loop
    LDA.b $0C : CMP.l Tempest_BoltCount : BCS .vx_ring
    TXA : CMP 1, S : BCS .vx_ring
    LDA.b $0C : ASL #2 : PHX : TAX
    LDA.l Tempest_Bolt0XLo, X : STA.b $00
    LDA.l Tempest_Bolt0XHi, X : STA.b $01
    LDA.l Tempest_Bolt0YLo, X : STA.b $02
    LDA.l Tempest_Bolt0YHi, X : STA.b $03
    PLX
    JSR Col21_WorldToScreen : BCC .br_next
      LDA.b $05 : CMP.b #$2A : BCC .br_next
        LDA.b #$34 : STA.b $06
        LDA.b $1A : AND.b #$02 : BEQ + : LDA.b #$74 : STA.b $06 : +
        LDA.b #$09 : JSR Col21_EmitOam16
.br_next
    INC.b $0C
    BRA .br_loop

.vx_ring
  JSR Col21_LinkCenterScreen16
  LDA.b #$00 : STA.b $0C
.vx_loop
  TXA : CMP 1, S : BCS .vx_pad
  LDA.b $0C : CMP.b #$06 : BCS .vx_pad
  LDA.l Tempest_RingRad : STA.b $0D : STA.b $0E
  PHX : TAX
  LDA.l Tempest_VortexAngOff, X
  PLX
  CLC : ADC.l Tempest_RingAng : AND.b #$1F : STA.b $0F
  JSR Col21_EmitSparkleAt
  INC.b $0C
  BRA .vx_loop

.vx_pad
  TXA : CMP 1, S : BCS .vx_done
  LDA.b #$F0 : STA.b $05
  LDA.b #$8D : JSR Col21_EmitOam8
  BRA .vx_pad
.vx_done
  PLA
  RTS
}

; =============================================================================
; 9B. SWITCH HOOK 16x16 AGES PINCER CLAW OAM CENTERING HELPER (BANK $69)
; =============================================================================
; Entered via JML from BallChain_ExtraCollisionLogic ($08BF0C) when Switch Hook
; ($07F8 == #$A5) is active. Skips second 8x8 tile ($0A) and centers the single
; 16x16 claw tile ($09) cleanly on the 8px chain axis ($04/$06 stay untouched!).
; In: M8/X8, DBR=$08 (mirrors $0000-$1FFF), X = Hookshot_char, 1,S = ancilla slot.
Col21_SwitchHookTipDraw:
{
  TXA
  CMP.b #$0A : BEQ .skip
  CMP.b #$FF : BEQ .skip
  LDA 1,S : TAX
  LDA.w $0C72, X : CMP.b #$02 : BCS .horiz
    REP #$20
    LDA.b $00 : SEC : SBC.w #$0004 : STA.b $00
    SEP #$20
    JML $08BF10
.horiz
  REP #$20
  LDA.b $02 : SEC : SBC.w #$0004 : STA.b $02
  SEP #$20
  JML $08BF10
.skip
  JML $08BF32
}

; =============================================================================
; 10. NMI VRAM STREAMER (Switch Hook Claw, Clockwork Beetle, Tempest Harp/Bolts)
; =============================================================================
; Chained from GustJar_NmiUpload when !GustJarState == 0.
; Entry: M=8, X=16, DBR=$00; DMA0=$1801, VMAIN=$80.
; Exit:  A, X, Y, P, DBR preserved; $4304=#$7E & $4302=$0ADC cleanly restored.
; Fast-exits in ~18 cycles when Switch Hook, Beetle flight, and Tempest Harp are idle.
Col21Items_NmiUpload:
{
  PHP : PHA
  ; 1. Switch Hook active shot ($07F8 == #$A5) overrides vanilla Hookshot $4090/$4190
  ;    even though vanilla Hookshot sets $037A = $04!
  LDA.w $07F8 : CMP.b #$A5 : BEQ .try_switch_hook
  LDA.l Tempest_State : BNE .chk_mod
  LDA.l Beetle_Active : CMP.b #$01 : BEQ .chk_mod
  CMP.b #$03 : BEQ .chk_mod
  LDA.l Lens_Active : BEQ .chk_restore
  LDA.l Lens_RevealArtReady : BNE .chk_mod
.chk_restore
  LDA.l Col21_Slot09Dirty : BEQ .fast_exit
  BRL .try_restore
.fast_exit
  PLA : PLP
  RTL

.try_switch_hook
  LDA.b $10 : CMP.b #$07 : BEQ .sh_mod_ok
  CMP.b #$09 : BEQ .sh_mod_ok
  CMP.b #$0B : BNE .fast_exit
.sh_mod_ok
  SEP #$20 : REP #$10
  PHX : PHY
  ; Locate active $1F Hookshot ancilla (slots 4..0) to read its direction $0C72, X
  LDX.w #$0004
.sh_scan
  LDA.w $0C4A, X : CMP.b #$1F : BEQ .sh_found
  DEX : BPL .sh_scan
  PLY : PLX
  BRA .fast_exit
.sh_found
  ; Frame index: 0=V_OPEN, 1=V_CLAMP, 2=H_OPEN, 3=H_CLAMP
  LDA.w $0C72, X : CMP.b #$02 : BCC .sh_vert
    LDA.b #$02 : BRA .sh_chk_clamp
.sh_vert
    LDA.b #$00
.sh_chk_clamp
  PHA
  LDA.w $0268 : BEQ .sh_open    ; !SwitchHookBeat != 0 -> clamping Ages claw!
    PLA : INC A : BRA .sh_addr
.sh_open
    PLA
.sh_addr
if defined("SWITCH_HOOK_LW_GFX_DEFINED")
  BRL .sh_addr_split
else
  REP #$20
  AND.w #$00FF : ASL #7
  CLC : ADC.w #(SwitchHookClawGfx&$FFFF) : TAY
  SEP #$20
  LDA.b #SwitchHookClawGfx>>16 : STA.w $4304
  BRL .do_dma16
endif

.chk_mod
  LDA.b $10 : CMP.b #$07 : BEQ .mod_ok
  CMP.b #$09 : BEQ .mod_ok
  CMP.b #$0B : BNE .fast_exit
.mod_ok
  ; Respect active vanilla item-prop DMA owners of VRAM $4090 ($0301/$037A).
  LDA.w $0301 : ORA.w $037A : BNE .fast_exit

  SEP #$20 : REP #$10
  PHX : PHY

  ; Tempest Harp takes priority if casting:
  ;   Act 1/2 (State 1/2): 2-frame glowing Oracle Harp (TempestHarpGfx)
  ;   Act 3 (State 3): Timer >= 34 -> alternating cyan/gold forked bolt (TempestBoltGfx F0/F1),
  ;                    Timer < 34  -> 16x16 ground impact starburst (TempestBoltGfx F2)
  LDA.l Tempest_State : BEQ .upload_beetle
  PHA
  LDA.b #ClockworkBeetleGfx>>16 : STA.w $4304
  PLA
  CMP.b #$03 : BEQ .upload_tempest_strike
  CMP.b #$02 : BEQ .upload_harp_fast
    LDA.l Tempest_Timer : LSR #3 : BRA .upload_harp_idx
.upload_harp_fast
    LDA.l Tempest_Timer : LSR #2
.upload_harp_idx
    AND.b #$01
    REP #$20
    AND.w #$00FF : ASL #7
    CLC : ADC.w #(TempestHarpGfx&$FFFF) : TAY
    SEP #$20
    JMP .do_dma16
.upload_tempest_strike
    LDA.l Tempest_Timer : CMP.b #34 : BCS .upload_bolt
      LDY.w #((TempestBoltGfx+$0100)&$FFFF) ; Frame 2: 16x16 Ground Impact Burst
      BRL .do_dma16
.upload_bolt
    LSR A : AND.b #$01          ; toggle cyan-white (F0) / gold-white (F1) every 2 frames!
    REP #$20
    AND.w #$00FF : ASL #7
    CLC : ADC.w #(TempestBoltGfx&$FFFF) : TAY
    SEP #$20
    BRL .do_dma16

.upload_beetle
  LDA.l Beetle_Active : CMP.b #$01 : BEQ .beetle_ok
  CMP.b #$03 : BNE .upload_lens
.beetle_ok
  ; Select Clockwork Beetle frame (0=UP0, 1=UP1, 2=RT0, 3=RT1):
  ;   side L/R ($04/$06) -> base 2, vertical U/D ($00/$02) -> base 0
  ;   flap frame = (Beetle_Anim >> 2) & 1
  LDA.l Beetle_Anim : LSR #2 : AND.b #$01 : PHA
  LDA.l Beetle_Dir : AND.b #$04 : BEQ .b_vert
    PLA : CLC : ADC.b #$02 : BRA .b_frame_ok
.b_vert
    PLA
.b_frame_ok
if defined("PORTAL_V2_DEFINED")
  PHA
  LDA.l SavedWorld : CMP.b #$40 : BEQ .b_abyss
    LDA.b #ClockworkBeetleGfx>>16 : STA.w $4304
    PLA
    REP #$20
    AND.w #$00FF : ASL #7
    CLC : ADC.w #(ClockworkBeetleGfx&$FFFF) : TAY
    SEP #$20
    BRA .do_dma16
.b_abyss
  LDA.b #ClockworkBeetleGbcGfx>>16 : STA.w $4304
  PLA
  REP #$20
  AND.w #$00FF : ASL #7
  CLC : ADC.w #(ClockworkBeetleGbcGfx&$FFFF) : TAY
  SEP #$20
  BRA .do_dma16
else
  PHA
  LDA.b #ClockworkBeetleGfx>>16 : STA.w $4304
  PLA
  REP #$20
  AND.w #$00FF : ASL #7
  CLC : ADC.w #(ClockworkBeetleGfx&$FFFF) : TAY
  SEP #$20
  BRA .do_dma16
endif

.upload_lens
  ; Guard against vanilla receipt / item-hold races during NMI.
  LDA.w $02E4 : BNE .lens_nmi_abort
  LDA.l Lens_RevealArtReady : BEQ .lens_nmi_abort
  LDA.b #$7E : STA.w $4304
  LDY.w #$BD40
  BRA .do_dma16

.lens_nmi_abort
  LDA.b #$7E : STA.w $4304
  PLY : PLX
  PLA : PLP
  RTL

.do_dma16
  LDA.b #$01 : STA.l Col21_Slot09Dirty
.dma16_transfer
  ; Top row (64 B: TL + TR) -> VRAM $4090 (OAM tile $09 top)
  LDX.w #$4090 : STX.w $2116
  STY.w $4302
  LDX.w #$0040 : STX.w $4305
  LDA.b #$01 : STA.w $420B

  ; Bottom row (64 B: BL + BR) -> VRAM $4190 (OAM tile $09 bottom)
  LDX.w #$4190 : STX.w $2116
  REP #$20
  TYA : CLC : ADC.w #$0040 : STA.w $4302
  SEP #$20
  LDX.w #$0040 : STX.w $4305
  LDA.b #$01 : STA.w $420B
if defined("NMI_CUSTOM_DMA_WRAM_DEFINED")
  STA.l Nmi_CustomDmaUsed
endif

  ; Restore DMA0 bank ($7E) and animated BG tile source ($0ADC).
  LDA.b #$7E : STA.w $4304
  REP #$20
  LDA.w $0ADC : STA.w $4302
  SEP #$20
  PLY : PLX
  PLA : PLP
  RTL

if defined("SWITCH_HOOK_LW_GFX_DEFINED")
.sh_addr_split
  PHA
  LDA.l SavedWorld : CMP.b #$40 : BEQ .sh_abyss_src
    PLA
    REP #$20
    AND.w #$00FF : ASL #7
    CLC : ADC.w #(SwitchHookClawLwGfx&$FFFF) : TAY
    SEP #$20
    LDA.b #SwitchHookClawLwGfx>>16 : STA.w $4304
    BRL .do_dma16
.sh_abyss_src
  PLA
  REP #$20
  AND.w #$00FF : ASL #7
  CLC : ADC.w #(SwitchHookClawGfx&$FFFF) : TAY
  SEP #$20
  LDA.b #SwitchHookClawGfx>>16 : STA.w $4304
  BRL .do_dma16
endif

.try_restore
  LDA.b $10 : CMP.b #$07 : BEQ .rest_mod_ok
  CMP.b #$09 : BEQ .rest_mod_ok
  CMP.b #$0B : BNE .rest_exit
.rest_mod_ok
  ; Restore vanilla 128B Hookshot claw/shaft tiles into VRAM $4090/$4190 when
  ; all 4 custom owners are idle: immediately if regular Hookshot is firing
  ; ($037A & #$04 with GoldstarOrHookshot != 2), or once $0301/$037A & Portal idle.
  LDA.w $037A : AND.b #$04 : BEQ .rest_chk_idle
    LDA.l !Col21_GoldstarOrHookshot : CMP.b #$02 : BEQ .rest_exit
    BRA .rest_do
.rest_chk_idle
  LDA.w $0301 : ORA.w $037A : BNE .rest_exit
if defined("PORTAL_V2_WRAM_DEFINED")
  LDA.l Portal_AimState : ORA.l Portal_BloomTimer : BNE .rest_exit
endif
.rest_do
  SEP #$20 : REP #$10
  PHX : PHY
  LDA.b #$00 : STA.l Col21_Slot09Dirty
  LDA.b #HookshotClawVanillaGfx>>16 : STA.w $4304
  LDY.w #(HookshotClawVanillaGfx&$FFFF)
  LDA.b $2F : AND.b #$04 : BEQ .rest_ud
    LDY.w #((HookshotClawVanillaGfx+$80)&$FFFF)
.rest_ud
  BRL .dma16_transfer
.rest_exit
  BRL .fast_exit
}

; =============================================================================
; 12. LENS OF TRUTH V2 HELPERS, TRUE-SIGHT API & OPT-IN TABLES
; =============================================================================

; Drain period in frames from $7EF37B (0=16f, 1=Half 32f, 2+=Quarter 64f).
; Entry/Exit: M8, preserves X/Y/DBR. Returns frame count in A.
Col21_GetLensDrainPeriod:
{
  LDA.l $7EF37B
  BEQ .normal
  CMP.b #$01 : BEQ .half
    LDA.b #$40 : RTS
.half
  LDA.b #$20 : RTS
.normal
  LDA.b #!Col21_LensDrainPeriod : RTS
}

; Lookup current 16-bit room ID ($A0) in Lens_IndoorRoomTable.
; Entry/Exit: M8/X8, preserves Y/DBR, returns mode (0/1/2) in A.
Lens_LookupRoomMode:
{
  PHX
  LDX.b #$00
.loop
  REP #$20
  LDA.l Lens_IndoorRoomTable, X
  CMP.w #$FFFF : BEQ .default16
  CMP.b $A0 : BEQ .found16
  SEP #$20
  INX #3
  BRA .loop
.found16
  SEP #$20
  LDA.l Lens_IndoorRoomTable+2, X
  PLX
  AND.b #$FF
  RTS
.default16
  SEP #$20
  PLX
  LDA.b #!LENS_MODE_DEFAULT
  RTS
}

; Test if world point ($00/$01 = X16, $02/$03 = Y16) lies inside active Lens circle (44px).
; Dark-room safe ($0458 != 0). Entry/Exit: M8/X8. Preserves X, Y, DBR, DP $00..$05.
Lens_IsPointRevealed_Local:
{
  LDA.l Lens_Active : BNE .active
    CLC : RTS
.active
  PHX : PHY
  LDA.b $04 : PHA : LDA.b $05 : PHA

  REP #$20
  LDA.b $20 : CLC : ADC.w #$0008
  SEC : SBC.b $02
  BPL + : EOR.w #$FFFF : INC A : +
  CMP.w #(!Col21_LensRadius+1) : BCS .miss16
  SEP #$20
  TAX                           ; X = dy (0..44)

  REP #$20
  LDA.b $22 : CLC : ADC.w #$0008
  SEC : SBC.b $00
  BPL + : EOR.w #$FFFF : INC A : +
  CMP.w #$0100 : BCS .miss16
  SEP #$20
  STA.b $04

  LDA.l Lens_CircleHalfW, X
  CMP.b $04                     ; C=1 iff half_w >= dx
  BCC .miss8
    LDA.b #$01 : STA.l Lens_RevealHit
    PLA : STA.b $05 : PLA : STA.b $04
    PLY : PLX
    SEC : RTS
.miss16
  SEP #$20
.miss8
  PLA : STA.b $05 : PLA : STA.b $04
  PLY : PLX
  CLC : RTS
}

Lens_IsPointRevealed:
{
  JSR Lens_IsPointRevealed_Local
  RTL
}

; Test if sprite slot X (center = SprX+8, SprY+8) lies inside active Lens circle.
; Safe from any DBR (sets DBR=$00 internally). Entry/Exit: M8/X8. Preserves X, Y, DBR, $00..$05.
Lens_IsSpriteRevealed:
{
  LDA.l Lens_Active : BNE .active
    CLC : RTL
.active
  PHB
  LDA.b $00 : PHA : LDA.b $01 : PHA : LDA.b $02 : PHA : LDA.b $03 : PHA
  LDA.b #$00 : PHA : PLB
  SEP #$20
  LDA.w SprX, X  : STA.b $00 : LDA.w SprXH, X : STA.b $01
  LDA.w SprY, X  : STA.b $02 : LDA.w SprYH, X : STA.b $03
  REP #$20
  LDA.b $00 : CLC : ADC.w #$0008 : STA.b $00
  LDA.b $02 : CLC : ADC.w #$0008 : STA.b $02
  SEP #$20
  JSR Lens_IsPointRevealed_Local
  PLA : STA.b $03 : PLA : STA.b $02 : PLA : STA.b $01 : PLA : STA.b $00
  PLB
  RTL
}

; Draw Glacier Mist / Lost Sea ($BD) path wisp, Chest X-Ray v2.5, Pot Secrets, Bombable Floors,
; and Lens_SecretGlintTable markers within OAM slot budget (X < 6, M8/X8, DBR=$7E).
Col21_DrawLensWispAndChests:
{
  JSR Lens_DrawLostPathWisp
  JSR Lens_DrawChestXRay_V25
  JSR Lens_DrawPotSecrets
  JSR Lens_DrawBombableFloors
  JSR Col21_GetLinkPrio : ORA.b #$08 : STA.b $06
  JMP Lens_DrawSecretGlints
}

; Glacier Mist / Lost Sea ($BD) directional path wisp only (Lost Woods $29 uses early NPC warning per scawful 2026-11-24).
Lens_DrawLostPathWisp:
{
  LDA.b $1B : BNE .done
  LDA.b $8A : CMP.b #$BD : BNE .done
  LDA.w $1CF7 : AND.b #$03
  PHX : TAX : LDA.l Lens_LostSeaDirOff, X : PLX
  CPX.b #$06 : BCS .done
  PHX : TAX                     ; X = delta index (0=N, 2=W, 4=S, 6=E)
  REP #$20
  LDA.b $22 : CLC : ADC.w #$0008 : CLC : ADC.l Lens_WispDx, X : STA.b $00
  LDA.b $20 : CLC : ADC.w #$0008 : CLC : ADC.l Lens_WispDy, X : STA.b $02
  SEP #$20
  PLX
  JSR Col21_WorldToScreen : BCC .done
  LDA.b #$01 : STA.l Lens_RevealHit
  LDA.b #$B7 : JSR Col21_EmitOam8
.done
  RTS
}

Lens_DrawSecretGlints:
{
  LDA.b #$00 : STA.b $0D        ; byte index into 10-byte Lens_SecretGlintTable rows
.g_loop
  CPX.b #$06 : BCC + : RTS : +
  PHX
  LDX.b $0D
  LDA.l Lens_SecretGlintTable, X : CMP.b #$FF : BEQ .g_pop_done
  CMP.b $1B : BEQ .g_match_domain
    TAX : BEQ .g_next_pop
    LDA.b $1B : BEQ .g_next_pop
.g_match_domain
  LDX.b $0D
  REP #$20
  LDA.b $1B : AND.w #$00FF : BNE .g_chk_room
    LDA.b $8A : AND.w #$00FF
    BRA .g_cmp_id
.g_chk_room
  LDA.b $A0
.g_cmp_id
  CMP.l Lens_SecretGlintTable+1, X : BNE .g_next16
  LDA.l Lens_SecretGlintTable+7, X : STA.b $0A ; SRAM $7EFxxx offset
  SEP #$20
  LDA.b #$7E : STA.b $0C
  LDA.l Lens_SecretGlintTable+9, X : BEQ .g_pos
    PHY : PHX : PHA
    LDY.b #$00 : LDA [$0A], Y
    AND 1, S
    STA.b $0F
    PLA : PLX : PLY
    LDA.b $0F : BNE .g_next_pop
.g_pos
  REP #$20
  LDA.l Lens_SecretGlintTable+3, X : STA.b $00
  LDA.l Lens_SecretGlintTable+5, X : STA.b $02
  SEP #$20
  PLX
  JSR Lens_IsPointRevealed_Local : BCC .g_step
  JSR Col21_WorldToScreen : BCC .g_step
  LDA.b #$B7 : JSR Col21_EmitOam8
  BRA .g_step
.g_next16
  SEP #$20
.g_next_pop
  PLX
.g_step
  LDA.b $0D : CLC : ADC.b #$0A : STA.b $0D
  JMP .g_loop
.g_pop_done
  PLX
.g_done
  RTS
}

Lens_LostSeaDirOff:
  db $06, $02, $02, $06         ; E(6), W(2), W(2), E(6) on $BD Glacier Mist
Lens_WispDx:
  dw $0000, $FFE8, $0000, $0018
Lens_WispDy:
  dw $FFE8, $0000, $0018, $0000
Lens_MinigameChestX:
  dw $0058, $0080, $00A8, $0158, $0180, $01A8
Lens_MinigameChestY:
  dw $0188, $0188, $0188, $0180, $0180, $0180

; 10-byte rows: [db indoors, dw area_or_room, dw wx, dw wy, dw sram_addr_lo, db bit_mask]
Lens_SecretGlintTable:
  db $00 : dw $000F, $0EC8, $02A8, $F227, $01 ; Graveyard Shadow Crypt stairs (clears on Crypt room 0x113 chest)
  db $00 : dw $000F, $0E78, $0238, $0000, $00 ; Graveyard northern crypt stairs
  db $01 : dw $0065, !LensHole65_WorldX, !LensHole65_WorldY, $0000, $00 ; Kalyxo Prison Cell ($65) north wall Minish hole (entry)
  db $01 : dw $0065, $0A44, $0CE4, $0000, $00 ; Kalyxo Prison Cell ($65) west cell Minish hole (exit)
  db $FF

; =============================================================================
; 12B. BOUNDED OAM HELPERS (BANK $69 MAIN SLICE, SAME BANK AS TEMPEST PILLARS)
; =============================================================================
; Resolve Link's finalized BG priority ($65 & $30), falling back to $EE table when $65==0.
; Entry/Exit: M8/X8, DBR=$7E. Preserves X, Y. Returns priority bits ($10/$20/$30) in A.
Col21_GetLinkPrio:
{
  LDA.b $65 : AND.b #$30 : BNE .done
    PHX
    LDA.b $EE : AND.b #$03 : TAX
    LDA.l Col21_OamPrioTbl, X
    PLX
.done
  RTS
}

; Clamped Region C allocator: allocates min(A_slots, ($0030 - $0FE4) >> 2) slots via !Col21_OamAllocC.
; Entry: M8/X8, DBR=$7E, A = desired slot count (1..12).
; Exit:  M8/X8, A = actual allocated slot count (0..desired), C=1 if >0 else C=0.
Col21_AllocC_Clamped:
{
  PHA                           ; 1,S = desired slots
  REP #$20
  LDA.w #$0030 : SEC : SBC.w $0FE4
  BMI .zero16
  BEQ .zero16
  LSR #2                        ; avail_slots (1..12)
  SEP #$20
  CMP 1, S : BCC .use_avail
    PLA : BRA .do_alloc
.use_avail
  TAX : PLA : TXA
.do_alloc
  PHA
  ASL #2
  JSL !Col21_OamAllocC
  PLA
  SEC : RTS
.zero16
  SEP #$20
  PLA
  LDA.b #$00
  CLC : RTS
}

; 16-bit signed ($08 + s8(A), $09 + s8($05)) clipped to [0..247] x [$2A..$DF].
; In: M8/X8, DBR=$7E, $08=base_sx, $09=base_sy, A=s8(dx), $05=s8(dy).
; Out: C=1 ($04=sx, $05=sy) or C=0 (clipped). Clobbers $00..$03; preserves X, Y, $06..$0F.
Col21_BeetleAddOffsetXY:
{
  STA.b $00
  LDA.b $05 : STA.b $02
  REP #$20
  LDA.b $00 : AND.w #$00FF
  BIT.w #$0080 : BEQ + : ORA.w #$FF00 : +
  STA.b $00
  LDA.b $08 : AND.w #$00FF : CLC : ADC.b $00
  CMP.w #$00F8 : BCS .off16
  STA.b $00
  LDA.b $02 : AND.w #$00FF
  BIT.w #$0080 : BEQ + : ORA.w #$FF00 : +
  STA.b $02
  LDA.b $09 : AND.w #$00FF : CLC : ADC.b $02
  CMP.w #$002A : BCC .off16
  CMP.w #$00E0 : BCS .off16
  SEP #$20
  STA.b $05
  LDA.b $00 : STA.b $04
  SEC : RTS
.off16
  SEP #$20
  CLC : RTS
}

; Emit Lens Slot 0 orbiting glint above Link with signed 16-bit X clip (no edge wrap).
; In/Out: M8/X8, DBR=$7E, $06=attr, X/Y=OAM cursors.
Col21_DrawLensSlot0:
{
  LDA.b $1A : LSR A : AND.b #$07 : PHX : TAX
  LDA.l Col21_BobTbl, X : PLX
  REP #$20
  AND.w #$00FF
  BIT.w #$0080 : BEQ + : ORA.w #$FF00 : +
  CLC : ADC.b $22 : CLC : ADC.w #$0004 : STA.b $00
  LDA.b $20 : SEC : SBC.w #$0006 : STA.b $02
  SEP #$20
  JSR Col21_WorldToScreen : BCC .done
  LDA.b #$8D : JSR Col21_EmitOam8
.done
  RTS
}

; The end of the Shrine lava allocation holds the room-specific Lens drawing.
pushpc
org $698D00 ; @manifest-org-bank=$69
incsrc "Items/lens_power_floor.asm"
assert pc() <= $699000, "Power Glove Lens code overlaps Abyss sprite data"
pullpc

; Opt-in indoor Lens table: [dw room_id, db mode] terminated by $FFFF.
; Kept immediately before Col21Items_Bank69End so test/preview harnesses can append entries.
; Room $65 is not listed: its walls are BG1, so PEEL erased the crawl mouth and
; REVEAL would drop the walls outside the circle. Lens_SyncHiddenHole handles it.
Lens_IndoorRoomTable:
  dw $FFFF

Col21Items_Bank69End:
print "Bank69 Col21 Items End: ", pc, " (", dec($69E000-pc()), " bytes free in $69C000..$69DFFF)"
assert pc() <= $69E000, "Items/col21_items.asm exceeded $69C000..$69DFFF slice before OOSI"

; =============================================================================
; 13. LENS REVEAL V2.5: CHEST X-RAY, POT SECRETS, BOMBABLE FLOORS & $0100 HOOK
; =============================================================================
; Placed in free Bank $69 tail ($69:EF00..$69:F7FF, 2,304 B) after OOSI ($69ED99).
org $69EF00 ; @manifest-org-bank=$69
LensReveal_Bank69Start:

; Reset Lens Reveal v2.5 WRAM state ($7ECF37..$7ECF3C).
; Entry/Exit: M8/X8, preserves X, Y, DBR.
Lens_ResetV25Wram:
{
  LDA.b #$FF : STA.l Lens_LoadedItemId
  LDA.b #$00
  STA.l Lens_RevealArtReady
  STA.l Lens_RevealArtWidth
  STA.l Lens_RevealArtProp
  STA.l Lens_ChestGameWin
  STA.l Lens_ChestGameSeen
  STA.l Lens_PowerFloorShown
  RTS
}

; D3 cell $65 crawl mouth: show it in VRAM while the Lens circle covers it, else
; put the buffer's wall cover back. The room draw never writes the mouth, so the
; buffer always holds the cover; collision is the room's custom map (unchanged).
; Queues one native $14=1 stripe (4 rows x 3 words, 41 B) per state change.
; Entry/Exit: M8/X8, DBR=$7E. Clobbers A, X, Y, $00..$0F.
Lens_SyncHiddenHole:
{
  LDA.b $1B : BEQ .forget
  REP #$20
  LDA.b $A0 : CMP.w #!LensHole65_Room
  SEP #$20
  BNE .forget
  ; Same room, mid-transition or not in play: wait (a reload redraws the cover).
  LDA.b $11 : BNE .done
  LDA.b $10 : CMP.b #$07 : BNE .done
  LDA.l Lens_Active : BEQ .want
    REP #$20
    LDA.w #!LensHole65_WorldX : STA.b $00
    LDA.w #!LensHole65_WorldY : STA.b $02
    SEP #$20
    JSR Lens_IsPointRevealed_Local
    LDA.b #$00 : ROL A
.want
  CMP.l Lens_HoleShown : BEQ .done
  STA.b $04                     ; $04 = wanted state (0 cover, 1 mouth)
  LDA.b $14 : CMP.b #$02 : BCS .done
  JSR Lens_QueueHoleStripe
.done
  RTS
.forget
  LDA.b #$00 : STA.l Lens_HoleShown
  RTS
}

; Append the 4x3 mouth/cover stripe at $1002+$1000 and set $14=1.
; In: $04 = 0 cover / 1 mouth. M8/X8, DBR=$7E. Clobbers A, X, Y, $00..$0F.
Lens_QueueHoleStripe:
{
  REP #$30
  LDA.w $1000 : CMP.w #$00B0 : BCC + : SEP #$30 : RTS : + ; queue full: retry next frame
  TAX                           ; X = stripe write cursor ($1002+X)
  LDA.w #!LensHole65_Vram   : STA.b $00 ; VRAM word address of this row
  LDA.w #!LensHole65_Offset : STA.b $02 ; buffer byte offset of this row
  LDA.w #CustomObjectHandler3_MinishWallHole : STA.b $0A
  LDA.w #CustomObjectHandler3_MinishWallHole>>16 : STA.b $0C
  LDY.w #$0000                  ; Y = byte index into the object data
  LDA.w #$0004 : STA.b $0E      ; rows
.row
  LDA.b $00 : XBA : STA.w $1002,X ; big-endian VRAM address
  LDA.w #$0500 : STA.w $1004,X    ; 6 data bytes, increment 1
  INX #4
  INY #2                        ; skip the row's count/stride word
  LDA.w #$0003 : STA.b $06      ; cells per row
.cell
  PHX
  LDX.b $02 : LDA.l !LensHole65_Buf,X : STA.b $08
  PLX
  LDA.b $04 : AND.w #$00FF : BEQ .put
  LDA [$0A],Y : BEQ .put        ; 0 = object leaves the cell alone
  STA.b $08
.put
  LDA.b $08 : STA.w $1002,X
  INX #2 : INY #2
  INC.b $02 : INC.b $02
  DEC.b $06 : BNE .cell
  LDA.b $00 : CLC : ADC.w #$0020 : STA.b $00
  LDA.b $02 : CLC : ADC.w #($0080-6) : STA.b $02
  DEC.b $0E : BNE .row
  SEP #$20
  LDA.b #$FF : STA.w $1002,X
  REP #$20
  TXA : STA.w $1000
  SEP #$30
  LDA.b #$01 : STA.b $14
  LDA.b $04 : STA.l Lens_HoleShown
  RTS
}

; Maintain Room $0100 chest game state and clear stale reveal DMA if a live receipt starts.
; Entry/Exit: M8/X8, DBR=$7E, preserves X, Y.
Lens_MaintainChestGameState:
{
  LDA.b $1B : BEQ .clear_game
  REP #$20
  LDA.b $A0 : CMP.w #$0100
  SEP #$20
  BEQ .chk_active
.clear_game
  LDA.b #$00 : STA.l Lens_ChestGameSeen
.chk_active
  LDA.l Lens_Active : BEQ .done
  JSR Lens_CheckReceiptBusy : BCC .done
    LDA.b #$00 : STA.l Lens_RevealArtReady
    LDA.b #$FF : STA.l Lens_LoadedItemId
.done
  RTS
}

; C=1 if vanilla held-item hold/receipt ($02E4 != 0 or Ancilla22_ItemReceipt $22 active).
; Entry/Exit: M8/X8, DBR=$7E, preserves X, Y.
Lens_CheckReceiptBusy:
{
  LDA.w $02E4 : BNE .busy
  PHX
  LDX.b #$04
.scan
  LDA.w $0C4A, X : CMP.b #$22 : BEQ .busy_x
  DEX : BPL .scan
  PLX
  CLC : RTS
.busy_x
  PLX
.busy
  SEC : RTS
}

; Convert 16-bit dungeon tile/pos_word in A to top-left 16-bit world ($00/$02).
; Format: bits 6..1 ($007E) -> x8<<1, bits 12..7 ($1F80) -> y8<<7.
; Entry: M16. Exit: M16, writes $00/$02, preserves X, Y, DBR.
Lens_PosWordToWorld:
{
  PHA
  AND.w #$007E : ASL #2 : STA.b $00
  LDA.b $22 : AND.w #$FE00 : CLC : ADC.b $00 : STA.b $00
  PLA
  AND.w #$1F80 : LSR #4 : STA.b $02
  LDA.b $20 : AND.w #$FE00 : CLC : ADC.b $02 : STA.b $02
  RTS
}

; Look up receipt GFX ID ($08), width ($09), prop ($0A) for item ID in A ($00..$4B or OOSI).
; Entry/Exit: M8/X8, DBR=$7E. Returns C=1 if valid, C=0 if unsupported.
Lens_LookupItemMeta:
{
  CMP.b #$4C : BCS .oosi
  PHX
  TAX
  LDA.l $098404, X : STA.b $08
  LDA.l $098450, X : STA.b $09
  LDA.l $09849C, X : STA.b $0A
  PLX
  SEC : RTS
.oosi
  PHA
  LDA.l $69E000 : CMP.b #$4F : BNE .bad_pop
  LDA.l $69E001 : CMP.b #$4F : BNE .bad_pop
  LDA.l $69E002 : CMP.b #$53 : BNE .bad_pop
  LDA.l $69E003 : CMP.b #$49 : BNE .bad_pop
  LDA.l $69E006 : STA.b $08      ; oosi_base ($4C)
  LDA.l $69E007 : BEQ .bad_pop   ; oosi_count
  STA.b $09
  PLA
  SEC : SBC.b $08
  CMP.b $09 : BCS .bad
  PHX
  REP #$30
  AND.w #$00FF : STA.b $0A       ; idx
  LDA.b $09 : AND.w #$00FF : STA.b $0C ; count
  ASL A : CLC : ADC.b $0A : TAX  ; 2*count + idx -> Gfx
  SEP #$20
  LDA.l $69E010, X : STA.b $08
  REP #$20
  TXA : CLC : ADC.b $0C : TAX    ; 3*count + idx -> Width
  SEP #$20
  LDA.l $69E010, X : PHA
  REP #$20
  TXA : CLC : ADC.b $0C : TAX    ; 4*count + idx -> Prop
  SEP #$20
  LDA.l $69E010, X : STA.b $0A
  PLA : STA.b $09
  SEP #$10
  PLX
  SEC : RTS
.bad_pop
  PLA
.bad
  CLC : RTS
}

; Load 128 B 4BPP receipt art for A = item_id into $7E:BD40 via $00:D4ED when $07 == 0.
; Entry/Exit: M8/X8, DBR=$7E. Preserves X, Y, DBR and DP $00..$0F (updates $07=1 on success).
Lens_EnsureItemArtLoaded:
{
  PHA
  LDA.b $07 : BEQ + : PLA : CLC : RTS : +
  PLA
  PHX : PHY
  TAX
  REP #$20
  LDA.b $00 : PHA : LDA.b $02 : PHA : LDA.b $04 : PHA : LDA.b $06 : PHA
  LDA.b $08 : PHA : LDA.b $0A : PHA : LDA.b $0C : PHA : LDA.b $0E : PHA
  SEP #$20
  TXA : PHA
  JSR Lens_LookupItemMeta : BCC .fail_restore
  LDA 1, S
  CMP.l Lens_LoadedItemId : BNE .load_art
  LDA.l Lens_RevealArtReady : BEQ .load_art
    LDA.b $09 : STA.l Lens_RevealArtWidth
    LDA.b $0A : STA.l Lens_RevealArtProp
    PLA
    BRA .ok_restore
.load_art
  PLA
  STA.l Lens_LoadedItemId
  LDA.b $09 : STA.l Lens_RevealArtWidth
  LDA.b $0A : STA.l Lens_RevealArtProp
  LDA.b #$01 : STA.l Lens_RevealArtReady
  LDA.b $72 : PHA
  LDA.b $08
  PHB : PHP
  SEP #$30
  PHA
  LDA.b #$00 : PHA : PLB
  PLA
  STA.b $72
  JSL $00D4ED                    ; writes 128 B into $7E:BD40..$7E:BDBF
  PLP : PLB
  SEP #$30
  PLA : STA.b $72
.ok_restore
  REP #$20
  PLA : STA.b $0E : PLA : STA.b $0C : PLA : STA.b $0A : PLA : STA.b $08
  PLA : STA.b $06 : PLA : STA.b $04 : PLA : STA.b $02 : PLA : STA.b $00
  SEP #$20
  PLY : PLX
  LDA.b #$01 : STA.b $07
  SEC : RTS
.fail_restore
  PLA
  REP #$20
  PLA : STA.b $0E : PLA : STA.b $0C : PLA : STA.b $0A : PLA : STA.b $08
  PLA : STA.b $06 : PLA : STA.b $04 : PLA : STA.b $02 : PLA : STA.b $00
  SEP #$20
  PLY : PLX
  CLC : RTS
}

; Emit real 16x16 or 8x16 revealed item OAM for A = item_id at onscreen ($04=sx, $05=sy).
; Falls back to subtle #$8D glint when another item owns slot $09 or OAM is tight.
; Entry/Exit: M8/X8, DBR=$7E, X/Y = OAM cursor. Preserves $00..$03.
Lens_EmitRevealedItem:
{
  PHA
  LDA.b $07 : BNE .already_claimed
    PLA
    JSR Lens_EnsureItemArtLoaded : BCC .fallback
    BRA .draw
.already_claimed
  PLA
  CMP.l Lens_LoadedItemId : BNE .fallback
  LDA.l Lens_RevealArtReady : BEQ .fallback
.draw
  LDA.l Lens_RevealArtProp : ASL A : ORA.b #$30 : STA.b $06
  LDA.l Lens_RevealArtWidth : BEQ .narrow8x16
    CPX.b #$06 : BCS .done
    LDA.b #$09 : JSR Col21_EmitOam16
    RTS
.narrow8x16
  CPX.b #$05 : BCS .fallback        ; require 2 OAM slots ($09 top + $19 bottom)
  LDA.b $04 : CMP.b #$F4 : BCS + : CLC : ADC.b #$04 : STA.b $04 : +
  LDA.b #$09 : JSR Col21_EmitOam8
  LDA.b $05 : CMP.b #$D8 : BCS .done
  CLC : ADC.b #$08 : STA.b $05
  LDA.b #$19 : JSR Col21_EmitOam8
  RTS
.fallback
  CPX.b #$06 : BCS .done
  JSR Col21_GetLinkPrio : ORA.b #$08 : STA.b $06
  LDA.b #$8D : JSR Col21_EmitOam8
.done
  RTS
}

; Look up chest item ID for room $A0 ordinal A (0..4) using live $01:EBF6 / $01:EBFB ptrs.
; Entry/Exit: M8/X8, DBR=$7E. Preserves X, Y, DBR and DP $00..$07. Returns C=1 + A=item_id.
Lens_LookupDungeonChestItem:
{
  PHX : PHY
  INC A : STA.b $0F
  REP #$30
  LDA.l $01EBF6 : BEQ .not_found
  CMP.w #$0601 : BCS .not_found
  STA.b $08
  LDA.l $01EBFB : STA.b $0A
  SEP #$20
  LDA.l $01EBFD : STA.b $0C
  REP #$20
  LDY.w #$0000
.loop
  CPY.b $08 : BCS .not_found
  LDA.b [$0A], Y
  CMP.w #$FFFF : BEQ .not_found
  AND.w #$7FFF
  CMP.b $A0 : BNE .next
    SEP #$20
    DEC.b $0F : BEQ .found
    REP #$20
.next
  INY : INY : INY
  BRA .loop
.found
  INY : INY
  LDA.b [$0A], Y
  SEP #$30
  PLY : PLX
  SEC : RTS
.not_found
  SEP #$30
  PLY : PLX
  CLC : RTS
}

; Dungeon chest X-Ray ($06E0/$0496/$0403) + Village Chest Game ($0100) + Chest Hut ($0118).
Lens_DrawChestXRay_V25:
{
  LDA.b $1B : BNE + : RTS : +
  LDA.b $11 : BEQ + : RTS : +
  LDA.w $0496 : BNE + : JMP .chk_minigame : +
  LDA.b #$00 : STA.b $0D        ; byte offset into $06E0 (0,2,4,6,8)
  LDA.b #$01 : STA.b $0E        ; $0403 opened mask bit (1<<i)
.c_loop
  CPX.b #$06 : BCC + : RTS : +
  LDA.b $0D : CMP.w $0496 : BCC + : RTS : +
  CMP.b #$0A : BCC + : RTS : +
  LDA.b $0E : BIT.w $0403 : BNE .c_next
  PHX
  LDX.b $0D
  REP #$20
  LDA.w $06E0, X : BEQ .c_skip16
  PHA                           ; keep bit 15 ($8000) hidden-tag flag
  JSR Lens_PosWordToWorld
  LDA.b $00 : CLC : ADC.w #$0008 : STA.b $00
  LDA.b $02 : CLC : ADC.w #$0004 : STA.b $02
  PLA
  XBA : AND.w #$00FF
  SEP #$20
  PLX                           ; X = OAM cursor
  PHA                           ; stash hidden-tag hi byte on stack
  JSR Lens_IsPointRevealed_Local : BCC .c_miss_pop
  LDA.b $0D : LSR A
  JSR Lens_LookupDungeonChestItem : BCC .c_fallback_pop
    STA.b $0F
    PLA                         ; discard hidden-tag hi byte
    REP #$20
    LDA.b $00 : SEC : SBC.w #$0008 : STA.b $00
    LDA.b $02 : SEC : SBC.w #$0008 : STA.b $02
    SEP #$20
    JSR Col21_WorldToScreen : BCC .c_next
    LDA.b $0F
    JSR Lens_EmitRevealedItem
    BRA .c_next
.c_fallback_pop
  JSR Col21_GetLinkPrio : ORA.b #$08 : STA.b $06
  JSR Col21_WorldToScreen : BCC .c_miss_pop
  PLA
  BMI .c_big_tile
    LDA.b #$8D : BRA .c_emit
.c_big_tile
    LDA.b #$B7
.c_emit
  JSR Col21_EmitOam8
  BRA .c_next
.c_miss_pop
  PLA
  BRA .c_next
.c_skip16
  SEP #$20
  PLX
.c_next
  ASL.b $0E
  INC.b $0D : INC.b $0D
  JMP .c_loop
.done
  RTS

.chk_minigame
  LDA.w $0403 : AND.b #$40 : BNE .done
  REP #$20
  LDA.b $A0
  CMP.w #$0100 : BEQ .mg_100
  CMP.w #$0118 : BNE .mg_done16
  SEP #$20
  ; Chest Hut ($0118): keep 3 subtle glints ($01:EEFF stays with chest_hut_game.asm)
  LDA.b #$03 : STA.b $0D
  LDA.b #$03 : STA.b $0E
.mg118_loop
  CPX.b #$06 : BCS .done
  LDA.b $0D : ASL A : PHX : TAX
  REP #$20
  LDA.b $22 : AND.w #$FE00 : CLC : ADC.l Lens_MinigameChestX, X : STA.b $00
  LDA.b $20 : AND.w #$FE00 : CLC : ADC.l Lens_MinigameChestY, X : STA.b $02
  SEP #$20
  PLX
  JSR Lens_IsPointRevealed_Local : BCC .mg118_next
  JSR Col21_WorldToScreen : BCC .mg118_next
  LDA.b #$8D : JSR Col21_EmitOam8
.mg118_next
  INC.b $0D
  DEC.b $0E : BNE .mg118_loop
  RTS

.mg_done16
  SEP #$20
  RTS

.mg_100
  SEP #$20
  LDA.l Lens_ChestGameSeen : BNE .mg100_draw
    PHX
    LDA.b $1A : EOR.b $22 : EOR.b $20 : AND.b #$07 : TAX
    LDA.l Lens_ChestGameMod3, X : STA.l Lens_ChestGameWin
    LDA.b #$01 : STA.l Lens_ChestGameSeen
    PLX
.mg100_draw
  ; Pass $0E = 0 tests Lens_ChestGameWin FIRST so 300 Rupees ($46) wins slot $09.
  LDA.b #$00 : STA.b $0E
.mg100_loop
  CPX.b #$06 : BCC + : RTS : +
  LDA.l Lens_ChestGameWin : CLC : ADC.b $0E
  CMP.b #$03 : BCC + : SEC : SBC.b #$03 : +
  ASL A : PHX : TAX
  REP #$20
  LDA.b $22 : AND.w #$FE00 : CLC : ADC.l Lens_MinigameChestX, X : STA.b $00
  LDA.b $20 : AND.w #$FE00 : CLC : ADC.l Lens_MinigameChestY, X : STA.b $02
  SEP #$20
  PLX
  JSR Lens_IsPointRevealed_Local : BCC .mg100_next
    REP #$20
    LDA.b $00 : SEC : SBC.w #$0008 : STA.b $00
    LDA.b $02 : SEC : SBC.w #$000C : STA.b $02
    SEP #$20
    JSR Col21_WorldToScreen : BCC .mg100_next
    LDA.b $0E : BEQ .mg100_win_prize
      LDA.b #$34 : BRA .mg100_emit
.mg100_win_prize
      LDA.b #$46
.mg100_emit
    JSR Lens_EmitRevealedItem
.mg100_next
  INC.b $0E
  LDA.b $0E : CMP.b #$03 : BCC .mg100_loop
  RTS
}

; Reveal hidden Small Keys ($08->$24), Switches (>=$80), Fairies ($14->$3D),
; and Magic ($0D/$0E->$45) beneath intact dungeon pots ($7F:2000 & $F0 == $70).
Lens_DrawPotSecrets:
{
  LDA.b $1B : BNE + : RTS : +
  LDA.b $11 : BEQ + : RTS : +
  CPX.b #$06 : BCC + : RTS : +
  LDA.l $01E6C8 : BNE + : RTS : +
  STA.b $0C
  PHX
  REP #$30
  LDA.b $A0 : ASL A : TAX
  LDA.l $01DB69, X : STA.b $0A
  SEP #$30
  PLX
  LDA.b #$00 : STA.b $0D : STA.b $0E
.pot_loop
  CPX.b #$06 : BCC + : RTS : +
  LDA.b $0E : CMP.b #$20 : BCC + : RTS : +
  PHX : PHY
  REP #$30
  LDA.b $0D : AND.w #$00FF : TAY
  LDA.b [$0A], Y
  CMP.w #$FFFF : BNE + : JMP .pot_done16 : +
  PHA                           ; stash pos_word
  INY : INY
  SEP #$20
  LDA.b [$0A], Y                ; raw pot item ID (M8, X16)
  CMP.b #$08 : BNE .not_key
    LDA.b $0E : CMP.b #$10 : BCS .key_ok
    REP #$20
    AND.w #$000F : TAY
    LDA.w #$0001
.k_shift
    DEY : BMI .k_test
    ASL A : BRA .k_shift
.k_test
    PHA
    LDA.b $A0 : ASL A : TAX
    LDA.l $7EF580, X
    AND 1, S
    BEQ + : JMP .key_taken16 : +
    PLA
    SEP #$20
.key_ok
    LDA.b #$24 : BRA .check_intact
.not_key
  CMP.b #$80 : BCC .not_switch
    LDA.b #$FE : BRA .check_intact
.not_switch
  CMP.b #$14 : BNE .not_fairy
    LDA.b #$3D : BRA .check_intact
.not_fairy
  CMP.b #$0D : BEQ .is_magic
  CMP.b #$0E : BEQ .is_magic
    JMP .pot_skip16_poppos
.is_magic
  LDA.b #$45
.check_intact
  STA.b $0F
  REP #$20
  LDA 1, S : AND.w #$3FFF : LSR A : TAX
  SEP #$20
  LDA.l $7F2000, X
  AND.b #$F0 : CMP.b #$70 : BEQ + : JMP .pot_skip16_poppos : +
  REP #$20
  PLA                           ; pos_word -> A (M16)
  JSR Lens_PosWordToWorld
  LDA.b $00 : CLC : ADC.w #$0008 : STA.b $00
  LDA.b $02 : CLC : ADC.w #$0008 : STA.b $02
  SEP #$30
  PLY : PLX                     ; restore OAM cursor
  JSR Lens_IsPointRevealed_Local : BCC .pot_next
  LDA.b $0F : CMP.b #$FE : BEQ .draw_switch
    REP #$20
    LDA.b $00 : SEC : SBC.w #$0008 : STA.b $00
    LDA.b $02 : SEC : SBC.w #$0008 : STA.b $02
    SEP #$20
    JSR Col21_WorldToScreen : BCC .pot_next
    LDA.b $0F
    JSR Lens_EmitRevealedItem
    BRA .pot_next
.draw_switch
  REP #$20
  LDA.b $00 : SEC : SBC.w #$0004 : STA.b $00
  LDA.b $02 : SEC : SBC.w #$0004 : STA.b $02
  SEP #$20
  JSR Col21_WorldToScreen : BCC .pot_next
  LDA.b #$38 : STA.b $06
  LDA.b $1A : AND.b #$08 : BEQ + : LDA.b #$34 : STA.b $06 : +
  LDA.b #$B7 : JSR Col21_EmitOam8
  BRA .pot_next
.key_taken16
  PLA
.pot_skip16_poppos
  REP #$20
  PLA
  SEP #$30
  PLY : PLX
.pot_next
  LDA.b $0D : CLC : ADC.b #$03 : STA.b $0D
  INC.b $0E
  JMP .pot_loop
.pot_done16
  SEP #$30
  PLY : PLX
.pot_exit
  RTS
}

; Reveal unbombed bombable floor secrets ($7E:0500, X == $3030) with Bomb sprite ($27).
Lens_DrawBombableFloors:
{
  LDA.b $1B : BNE + : RTS : +
  LDA.b $11 : BEQ + : RTS : +
  CPX.b #$06 : BCC + : RTS : +
  LDA.w $042C : BNE + : RTS : +
  CMP.b #$21 : BCC + : LDA.b #$20 : +
  STA.b $0E
  LDA.b #$00 : STA.b $0D
.bf_loop
  CPX.b #$06 : BCS .bf_done
  LDA.b $0D : CMP.b $0E : BCS .bf_done
  PHX
  REP #$30
  AND.w #$00FF : TAX
  LDA.w $0500, X : CMP.w #$3030 : BNE .bf_skip16
  LDA.w $0540, X
  JSR Lens_PosWordToWorld
  LDA.b $00 : CLC : ADC.w #$0010 : STA.b $00
  LDA.b $02 : CLC : ADC.w #$0010 : STA.b $02
  SEP #$30
  PLX
  JSR Lens_IsPointRevealed_Local : BCC .bf_next
    REP #$20
    LDA.b $00 : SEC : SBC.w #$0008 : STA.b $00
    LDA.b $02 : SEC : SBC.w #$0008 : STA.b $02
    SEP #$20
    JSR Col21_WorldToScreen : BCC .bf_next
    LDA.b #$27
    JSR Lens_EmitRevealedItem
    BRA .bf_next
.bf_skip16
  SEP #$30
  PLX
.bf_next
  INC.b $0D : INC.b $0D
  JMP .bf_loop
.bf_done
  RTS
}

Lens_ChestGameMod3:
  db $00, $01, $02, $00, $01, $02, $00, $01

; Room $0100 Village Chest Game honest roll override ($01:EEF7..$01:EEFE).
; Preserves $01:EEFF (Chest Hut Room $0118 in chest_hut_game.asm) untouched.
Lens_ChestGame100Roll:
{
  PHP : SEP #$30
  LDA.l Lens_ChestGameSeen : BEQ .vanilla_rng
    LDA.b #$00 : STA.l Lens_ChestGameSeen
    LDA.b $22 : CLC : ADC.b #$08
    CMP.b #$74 : BCC .chest0
    CMP.b #$9C : BCC .chest1
      LDA.b #$02 : BRA .chk_win
.chest0
    LDA.b #$00 : BRA .chk_win
.chest1
    LDA.b #$01
.chk_win
    CMP.l Lens_ChestGameWin : BEQ .winner
      PLP
      LDA.b #$01               ; $01EED7[1] -> $34 (1 Rupee)
      JML $01EF08
.winner
    PLP
    LDA.b #$02                 ; $01EED7[2] -> $46 (300 Rupees)
    JML $01EF08
.vanilla_rng
  PLP
  JSL $0DBA71
  AND.b #$0F
  JML $01EF08
}

; =============================================================================
; 13B. TEMPEST PILLAR 2-BATCH RENDERER (BANK $69 TAIL)
; =============================================================================
; Open Batch 2 for remaining Tempest Pillar slots ($0D > 0) without overflowing Region C.
; Uses Region C only while $0FE4 + rem*4 <= $0030; on real SNES (Region C full), uses free
; Region A tail ($0FE0 < $0170) strictly after Boss/Sprite OAM, else returns C=0.
; Entry/Exit: M8/X8, DBR=$7E. Preserves $00..$06, $08..$0C, $0E..$0F. Sets $07=cap, X=0, Y=0, $0D=0.
Col21_PillarOpenBatch2:
{
  LDA.b $0D : BNE .have_rem
    CLC : RTS
.have_rem
  STZ.b $0D
  PHA                           ; 3,S after $0E/$0F push
  REP #$20
  LDA.b $0E : PHA               ; preserve $0E/$0F across $0DBA80/$0DBA88
  LDA 3, S : AND.w #$00FF : ASL #2
  CLC : ADC.w $0FE4 : CMP.w #$0031
  SEP #$20
  BCS .try_region_a
    LDA 3, S : ASL #2
    JSL !Col21_OamAllocC
    REP #$20 : PLA : STA.b $0E : SEP #$20
    PLA : STA.b $07
    LDX.b #$00 : LDY.b #$00
    SEC : RTS
.try_region_a
  REP #$20
  LDA.w #$0170 : SEC : SBC.w $0FE0
  BMI .fail16
  BEQ .fail16
  LSR #2
  SEP #$20
  CMP 3, S : BCC .use_avail_a
    LDA 3, S
.use_avail_a
  STA.b $07
  ASL #2
  JSL $0DBA80
  REP #$20 : PLA : STA.b $0E : SEP #$20
  PLA
  LDX.b #$00 : LDY.b #$00
  SEC : RTS
.fail16
  PLA : STA.b $0E
  SEP #$20
  PLA
  CLC : RTS
}

Col21_PillarEnsureSlot:
{
  CPX.b $07 : BCS .need_b2
    SEC : RTS
.need_b2
  JMP Col21_PillarOpenBatch2
}

; Staggered descending sky-to-ground forked lightning pillars (up to 15 sprites across 2 bounded batches).
Col21_DrawTempestPillars_Bank69Tail:
{
  LDA.b #12 : JSR Col21_AllocC_Clamped
  STA.b $07                     ; Batch 1 cap (0..12)
  LDA.b #15 : SEC : SBC.b $07 : STA.b $0D ; remaining slots for Batch 2 (3..15)
  LDX.b #$00 : LDY.b #$00
  LDA.b $07 : BNE .have_b1
    JSR Col21_PillarOpenBatch2 : BCS .have_b1
      RTS
.have_b1
  LDA.b #$00 : STA.b $0C        ; bolt index c = 0..Tempest_BoltCount-1
.pil_bolt_loop
  LDA.b $0C : CMP.l Tempest_BoltCount : BCC + : BRL .pil_pad : +

  ; Stagger: elapsed = (60 - Tempest_Timer) - c*2; skip until >= 0.
  LDA.b $0C : ASL A : STA.b $0E
  LDA.b #!Col21_TempestStrike : SEC : SBC.l Tempest_Timer
  SEC : SBC.b $0E : BCS + : BRL .pil_bolt_next : +
  LSR A : INC A
  CMP.b #$05 : BCC + : LDA.b #$04 : +
  STA.b $0E                     ; $0E = max descending segments (1..4)

  LDA.b $0C : ASL #2 : PHX : TAX
  LDA.l Tempest_Bolt0XLo, X : STA.b $00
  LDA.l Tempest_Bolt0XHi, X : STA.b $01
  LDA.l Tempest_Bolt0YLo, X : STA.b $02
  LDA.l Tempest_Bolt0YHi, X : STA.b $03
  PLX
  JSR Col21_WorldToScreen : BCS + : BRL .pil_bolt_next : +
    LDA.b $04 : STA.b $08 : STZ.b $09
    LDA.b $05 : STA.b $0A : STZ.b $0B

    ; Once bolt reaches ground (4 segments), draw ground starburst $B7!
    LDA.b $0E : CMP.b #$04 : BCC .pil_segs
      LDA.b $08 : CLC : ADC.b #$04 : CMP.b #$F8 : BCS .pil_segs
        STA.b $04
        LDA.b $0A : CLC : ADC.b #$02
        CMP.b #$2A : BCC .pil_segs
        CMP.b #$E0 : BCS .pil_segs
        STA.b $05
        LDA.b $1A : AND.b #$02 : BEQ .base_cyan
          LDA.b #$32 : BRA .base_emit
.base_cyan
          LDA.b #$34
.base_emit
        STA.b $06
        JSR Col21_PillarEnsureSlot : BCC .pil_pad
        LDA.b #$B7 : JSR Col21_EmitOam8

.pil_segs
    LDA.b #$00 : STA.b $0F      ; segment index s = 0..$0E-1 (top-down!)
.seg_loop
    LDA.b $0F : CMP.b $0E : BCS .pil_bolt_next
    ASL A : PHX : TAX
    REP #$20
    LDA.b $0A : CLC : ADC.l Tempest_SegOffY, X
    CMP.w #$002A : BCC .seg_skip16
    CMP.w #$00E0 : BCS .seg_skip16
    SEP #$20
    PLX
    STA.b $05
    LDA.b $08 : STA.b $04
    LDA.b $1A : LSR A : EOR.b $0F : EOR.b $0C : AND.b #$01 : BEQ .seg_noflip
      LDA.b #$74 : STA.b $06
      LDA.b $04 : CMP.b #$F6 : BCS .seg_emit
        INC.b $04
        BRA .seg_emit
.seg_noflip
      LDA.b #$34 : STA.b $06
      LDA.b $04 : BEQ .seg_emit
        DEC.b $04
.seg_emit
    JSR Col21_PillarEnsureSlot : BCC .pil_pad
    LDA.b #$09 : JSR Col21_EmitOam16
    BRA .seg_next
.seg_skip16
    SEP #$20
    PLX
.seg_next
    INC.b $0F
    BRA .seg_loop

.pil_bolt_next
  INC.b $0C
  BRL .pil_bolt_loop

.pil_pad
  CPX.b $07 : BCS .pil_chk_mock_b2
  LDA.b #$F0 : STA.b $05
  LDA.b #$8D : JSR Col21_EmitOam8
  BRA .pil_pad
.pil_chk_mock_b2
  LDA.b $0D : BEQ .pil_done
  REP #$20
  AND.w #$00FF : ASL #2 : CLC : ADC.w $0FE4
  CMP.w #$0031
  SEP #$20
  BCS .pil_done
  JSR Col21_PillarOpenBatch2 : BCC .pil_done
  BRA .pil_pad
.pil_done
  RTS
}

LensReveal_Bank69End:
print "Bank69 Lens Reveal End: ", pc, " (", dec($69F800-pc()), " bytes free in $69EF00..$69F7FF)"
assert pc() <= $69F800, "Lens Reveal v2.5 exceeded $69EF00..$69F7FF slice"

; Approved 4BPP world action sprites (1,664 B in upper ColorSub Bank $69 tail after OOSI $69ED99)
org $69F800 ; @manifest-org-bank=$69
Col21Items_GfxBank69Start:
ClockworkBeetleGfx:
  incbin "Data/graphics/items/clockwork_beetle.4bpp"
ClockworkBeetleGfxEnd:
assert ClockworkBeetleGfxEnd-ClockworkBeetleGfx == $0200, "clockwork_beetle.4bpp must be 512 B (4x 16x16)"

TempestHarpGfx:
  incbin "Data/graphics/items/tempest_harp.4bpp"
TempestHarpGfxEnd:
assert TempestHarpGfxEnd-TempestHarpGfx == $0100, "tempest_harp.4bpp must be 256 B (2x 16x16)"

TempestBoltGfx:
  incbin "Data/graphics/items/tempest_bolt.4bpp"
TempestBoltGfxEnd:
assert TempestBoltGfxEnd-TempestBoltGfx == $0180, "tempest_bolt.4bpp must be 384 B (3x 16x16)"

SwitchHookClawGfx:
  incbin "Data/graphics/items/switch_hook_claw.4bpp"
SwitchHookClawGfxEnd:
assert SwitchHookClawGfxEnd-SwitchHookClawGfx == $0200, "switch_hook_claw.4bpp must be 512 B (4x 16x16)"

HookshotClawVanillaGfx:
  incbin "Data/graphics/items/hookshot_claw_vanilla.4bpp"
HookshotClawVanillaGfxEnd:
assert HookshotClawVanillaGfxEnd-HookshotClawVanillaGfx == $0100, "hookshot_claw_vanilla.4bpp must be 256 B (U/D + L/R 128 B pairs)"
assert (ClockworkBeetleGfx>>16) == ((HookshotClawVanillaGfxEnd-1)>>16), "Col21 4BPP DMA source crossed Bank $69"
assert pc() <= $6A0000, "Items/col21_items.asm GFX tail exceeded Bank $69"
print "Bank69 Col21 GFX End:   ", pc, " (", dec($6A0000-pc()), " bytes free in $69F800..$69FFFF)"
pullpc

; Room $0100 Village Chest Game honest Lens hook (8 bytes strictly before $01:EEFF Chest Hut)
pushpc
org $01EEF7 ; @hook module=Items name=Lens_ChestGame100Roll kind=jml target=Lens_ChestGame100Roll expected_m=8 expected_x=8 protected_size=8
  assert read4($01EEF7) == $0DBA7122 && read4($01EEFB) == $09800F29
  JML Lens_ChestGame100Roll
  NOP #4
  assert pc() == $01EEFF
pullpc

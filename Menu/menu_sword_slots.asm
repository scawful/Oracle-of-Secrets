; Two-slot sword helpers, called with JSL from the Equipment page (bank $2D)
; and Menu_Exit. Assembled in Items bank $2B: Menu bank $2D is full with
; the four-page menu on, and $2E reaches the D8 code slot.
; Heavy sword = Greatblade, found broken (decisions.org 2026-11-16). Broken:
; level 1. Reforged (bit2): level 3. Name and smith text are not approved.
!HEAVY_SWORD_LEVEL        = 3
!HEAVY_SWORD_BROKEN_LEVEL = 1
!HEAVY_SWORD_ICON         = 3
DecompressSwordGraphics_Long = $00D2C8
Palettes_Load_Sword_Long     = $1BED03

; Idempotent; 8-bit A/X/Y, keeps X/Y. Old saves (bit7 clear) copy a 1-4
; Sword into SwordStoryBlade and never grant the heavy sword. Afterwards any
; 1-4 Sword written outside this menu (receipt, pedestal, smith) is a story
; blade, except the heavy level while the heavy sword is equipped.
; 0 and the smith-held $FF leave both slots unchanged.
SwordSlots_Sync:
{
  PHX
  LDA.l SwordSlotFlags : BMI .initialized
  LDA.l Sword : DEC : CMP.b #$04 : BCC +
  LDA.b #$FF                          ; 0, $FF, garbage -> story 0
+
  INC : STA.l SwordStoryBlade
  LDA.b #!SwordSlot_Initialized : STA.l SwordSlotFlags
  BRA .done
.initialized
  LDA.l Sword : DEC : CMP.b #$04 : BCS .done
  INC : TAX
  LDA.l SwordSlotFlags : AND.b #!SwordSlot_HeavyEquipped : BEQ .story
  JSL SwordSlots_IsHeavyLevel : BEQ .done
  LDA.l SwordSlotFlags : AND.b #!SwordSlot_HeavyEquipped^$FF : STA.l SwordSlotFlags
.story
  TXA : STA.l SwordStoryBlade
.done
  PLX
  RTL
}

; Menu_Exit: refresh Link's sword tiles and palette for the equipped level.
; Only the heavy sword can change Sword in this menu, so saves without it
; skip this and keep vanilla exit behavior. 8-bit A/X/Y.
SwordSlots_ExitReload:
{
  SEP #$30
  LDA.l SwordSlotFlags : AND.b #!SwordSlot_HeavyOwned : BEQ .done
  LDA.l Sword : DEC : CMP.b #$04 : BCS .done
  JSL DecompressSwordGraphics_Long
  JSL Palettes_Load_Sword_Long
.done
  SEP #$30
  RTL
}

; Menu_Equipment_Owned for slots 24-28. A = slot; returns the icon variant,
; zero when unavailable (unarmed Sword=0, smith-held $FF, or captured in D3
; castle prison before blade reclaim hides both swords). Caller saved X.
; Slots 26-28 are the green/blue/red tunics (Menu/menu_tunic.asm): colour
; n is owned when n <= Armor and Armor is 0-2; variant = n+1. M/X=8.
SwordSlots_Variant:
{
  CMP.b #$1A : BCS .tunic
  TAX
  LDA.l Sword : BEQ .none : CMP.b #$FF : BEQ .none
  LDA.l CastleAmbushFlags
  AND.b #!CastleAmbush_HasBeenCaptured|!CastleAmbush_HasEscaped|!CastleAmbush_BladeReclaimed
  CMP.b #!CastleAmbush_HasBeenCaptured : BEQ .none
  CPX.b #$19 : BEQ .heavy
  LDA.l SwordStoryBlade : CMP.b #$05 : BCS .none
  RTL                                 ; 0 = no story blade; 1-4 = SwordGFX variant
.heavy
  LDA.l SwordSlotFlags : AND.b #!SwordSlot_HeavyOwned : BEQ .done
  LDA.b #!HEAVY_SWORD_ICON
.done
  RTL
.none
  LDA.b #$00
  RTL
.tunic
  SEC : SBC.b #$1A : TAX              ; colour 0-2
  LDA.l Armor : CMP.b #$03 : BCS .none
  TXA : CMP.l Armor : BEQ + : BCS .none
+
  INC
  RTL
}

; A on an owned GEAR slot. A = 24 story / 25 heavy / 26-28 tunic. M/X=8.
SwordSlots_Select:
{
  CMP.b #$1A : BCC +
  SEC : SBC.b #$1A
  JMP Tunic_SetWorn                     ; wear that colour
+
  PHA
  LDA.l Sword : BEQ .blocked : CMP.b #$FF : BEQ .blocked
  LDA.l CastleAmbushFlags
  AND.b #!CastleAmbush_HasBeenCaptured|!CastleAmbush_HasEscaped|!CastleAmbush_BladeReclaimed
  CMP.b #!CastleAmbush_HasBeenCaptured : BEQ .blocked
  PLA
  CMP.b #$19 : BEQ .heavy
  LDA.l SwordSlotFlags : AND.b #!SwordSlot_HeavyEquipped^$FF : STA.l SwordSlotFlags
  LDA.l SwordStoryBlade : STA.l Sword
  RTL
.heavy
  LDA.l SwordSlotFlags : ORA.b #!SwordSlot_HeavyEquipped : STA.l SwordSlotFlags
  JSL SwordSlots_HeavyLevel : STA.l Sword
  RTL
.blocked
  PLA
  RTL
}

; A = heavy-sword level: reforged 3, broken 1. M=8; keeps X/Y.
SwordSlots_HeavyLevel:
{
  LDA.l SwordSlotFlags : AND.b #!SwordSlot_HeavyReforged : BEQ +
  LDA.b #!HEAVY_SWORD_LEVEL
  RTL
+
  LDA.b #!HEAVY_SWORD_BROKEN_LEVEL
  RTL
}

; Z set when X (8-bit) is the heavy-sword level. M/X=8; clobbers A.
SwordSlots_IsHeavyLevel:
{
  LDA.l SwordSlotFlags : AND.b #!SwordSlot_HeavyReforged : BEQ +
  CPX.b #!HEAVY_SWORD_LEVEL
  RTL
+
  CPX.b #!HEAVY_SWORD_BROKEN_LEVEL
  RTL
}

; Heavy icon = the level-3 SwordGFX icon with its blade (top two tiles)
; colored orange (Menu palette 1: $248A, $2465) when reforged into the
; Goronblade, or grey (Menu palette 4: $308A, $30CE) while broken (the
; top-right tile is the level-1 icon's shorter blade $CE, so the tip is missing).
; Bank $2D has no room for a new SwordGFX row, so the tiles are written
; into the tilemap buffer.
!HEAVY_ICON_POS       = $018E         ; menu_offset(6,7), asserted in menu_equipment.asm
!HEAVY_ICON_TL        = $248A
!HEAVY_ICON_TR        = $2465
!HEAVY_ICON_BROKEN_TL = $308A
!HEAVY_ICON_BROKEN_TR = $30CE

; Called after the gear icons are drawn. Recolors the heavy icon, or draws
; an empty frame on its cell while the heavy sword is not owned, then
; returns A = equipped sword slot (24 story, 25 heavy) for the red marker.
; M/X=8.
!HEAVY_EMPTY_FRAME    = $2060         ; bracket corner, flipped per corner
assert !SwordSlot_HeavyEquipped == $02, "MarkerSlot shifts bit1 into bit0"
SwordSlots_MarkerSlot:
{
  LDA.l SwordSlotFlags : AND.b #!SwordSlot_HeavyOwned : BNE .owned
  REP #$20
  LDA.w #!HEAVY_EMPTY_FRAME
  STA.l $7E1108+!HEAVY_ICON_POS         ; corners on the icon's own 2x2 tiles:
  ORA.w #$4000 : STA.l $7E110A+!HEAVY_ICON_POS ; one column left is the story
  ORA.w #$8000 : STA.l $7E114A+!HEAVY_ICON_POS ; sword's red marker, drawn later
  EOR.w #$4000 : STA.l $7E1148+!HEAVY_ICON_POS
  SEP #$20
  BRA .marker
.owned
  LDA.l Sword : BEQ .marker : CMP.b #$FF : BEQ .marker
  LDA.l CastleAmbushFlags
  AND.b #!CastleAmbush_HasBeenCaptured|!CastleAmbush_HasEscaped|!CastleAmbush_BladeReclaimed
  CMP.b #!CastleAmbush_HasBeenCaptured : BEQ .marker
  LDA.l SwordSlotFlags : AND.b #!SwordSlot_HeavyReforged
  REP #$20
  BEQ .broken
  LDA.w #!HEAVY_ICON_TL : STA.l $7E1108+!HEAVY_ICON_POS
  LDA.w #!HEAVY_ICON_TR : BRA +
.broken
  LDA.w #!HEAVY_ICON_BROKEN_TL : STA.l $7E1108+!HEAVY_ICON_POS
  LDA.w #!HEAVY_ICON_BROKEN_TR
+
  STA.l $7E110A+!HEAVY_ICON_POS
  SEP #$20
.marker
  LDA.l SwordSlotFlags : AND.b #!SwordSlot_HeavyEquipped : LSR : ORA.b #$18
  RTL
}

; Footer name for X = $30 story / $32 heavy / $34-$38 green/blue/red tunic
; (slot*2): 14 cells to $1692. DBR = $2D; $1692 is the WRAM mirror.
; Returns M/X=8.
SwordSlots_Name:
{
  CPX.b #$34 : BCC .sword
  TXA : SEC : SBC.b #$34 : LSR : TAX
  LDA.l .tunic_rows,X : BRA .copy
.sword
  CPX.b #$32 : BNE .story_sword
    LDA.l SwordSlotFlags : AND.b #!SwordSlot_HeavyReforged : BNE .heavy_reforged
    LDA.b #28 : BRA .copy               ; broken heavy sword -> BROKEN BLADE
  .heavy_reforged
    LDA.b #168 : BRA .copy              ; reforged heavy sword -> GORONBLADE
  .story_sword
  LDA.l SwordStoryBlade
  CMP.b #$02 : BCC .fighter_sword     ; level 1: Fighter Sword
  CMP.b #$04 : BCC .meadow_blade      ; level 2-3: Meadow Blade
  LDA.b #56 : BRA .copy               ; level 4: Master Sword
.fighter_sword
  LDA.b #196 : BRA .copy
.meadow_blade
  LDA.b #$00
.copy
  REP #$30
  AND.w #$00FF : TAX
  LDY.w #$0000
.loop
  LDA.l .names,X : STA.w $1692,Y
  INX #2 : INY #2 : CPY.w #$001C : BCC .loop
  SEP #$30
  RTL
.tunic_rows
  db 84,112,140                       ; GREEN/BLUE/RED_TUNIC rows below
.names
  ; Items assemble before Menu/menu_text.asm defines the menu font map, so
  ; map only these letters here and restore the table for later Items code.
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
  'K' = $255A
  'L' = $255B
  'M' = $255C
  'N' = $255D
  'O' = $255E
  'R' = $2561
  'S' = $2562
  'T' = $2563
  'U' = $2564
  'W' = $2566
  '_' = $20F5
  dw "MEADOW_BLADE__" ;   0
  dw "_BROKEN_BLADE_" ;  28
  dw "MASTER_SWORD__" ;  56
  dw "GREEN_TUNIC___" ;  84
  dw "BLUE_TUNIC____" ; 112
  dw "RED_TUNIC_____" ; 140
  dw "__GORONBLADE__" ; 168
  dw "FIGHTER_SWORD_" ; 196
  pulltable
}

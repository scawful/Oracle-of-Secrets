; =========================================================
; Minish Form Link
;
; Reacts to Tile ID 64 to transform into Minish Link
; =========================================================

; Overworld Collision Tables
assert read2($07DA2C) == $DC50 && read2($07DA2E) == $DC50 && read2($07DA30) == $DC50
org $07DA2C
  dw LinkState_CheckOWStumpHopRim ; Tile ID 01 OW
  dw LinkState_CheckOWStumpHopRim ; Tile ID 02 OW
  dw LinkState_CheckOWStumpHopRim ; Tile ID 03 OW

org $07DAF2
  dw LinkState_CheckForMinishForm ; Tile ID 64
  dw LinkState_CheckMinishTile    ; Tile ID 65

; Underworld Collision Tables
assert read2($07D826) == $DDE1
org $07D826
  dw LinkState_CheckForMinishPotRim

org $07D8A0
  dw LinkState_CheckForMinishForm
  dw LinkState_CheckMinishTile

; LinkState_Bunny.not_moving
org $078427 : JSR $9BAA ; Link_HandleAPress ; @hook module=Masks name=$9BAA kind=jsr target=$9BAA

pullpc
; Overworld solid $01/$02/$03 becomes passable ONLY while leaping over a stump rim
; (MinishHop_Kind == 0 && MinishHop_State == 2); normal collisions stay intact.
; Entry: M=16, X=16, DBR=$07.
LinkState_CheckOWStumpHopRim:
{
  LDA.l MinishHop_State : AND.w #$00FF
  CMP.w #$0002 : BNE .solid
  LDA.l MinishHop_Kind : AND.w #$00FF
  BNE .solid
    RTS
  .solid
  JMP $DC50
}

; Walk onto the portal to shrink or grow: both UW ($27/$64) and OW ($64) route
; into the unified multi-directional portal hop engine.
LinkState_CheckForMinishForm:
{
  LDA.b $1B : AND.w #$00FF : BEQ .old_portal
    JSL MinishPot_Contact|$800000
    RTS
  .old_portal
  SEP #$30
  JSL MinishPortal_Tick
  REP #$30
  RTS
}

; =========================================================

; Tile $27 is a solid hookshot block; any room with a nearby $64 pot cluster
; yields during hop launch/flight/dismount, while unrelated $27 stays solid.
LinkState_CheckForMinishPotRim:
{
  JSL MinishPot_Contact|$800000 : BCC .solid
  JMP $DDE5 ; native hookshot detection, no solid response while using a pot
  .solid
  JMP $DDE1 ; native TileBehavior_Hookshottables
}

; Tile $65. MinishTile_AllQuadrants (e7a65fd68) admits a 16x16 with at least
; two walkable quadrants ($65/$48/$00) and only solid $01/$02 in the rest, so
; Minish and Moosh can pass e.g. $093 [$65,$65,$01,$01]. A single-corner tile
; such as $330 (one $65 corner, three solid) blocks every form, so the corner
; cannot flicker open under one probe.
; Entry and exit are M=16, X=16. Restores $00-$07.
LinkState_CheckMinishTile:
{
  ; The quadrant walk lives in bank $3A. This hook is in the bank-$07 gap.
  JSL MinishTile_AllQuadrants : BCC .blocked
  ; 16-bit A here: mask off $02B3 (item-binding RAM) so only the form byte counts.
  LDA $02B2 : AND.w #$00FF : BEQ .blocked ; no form
  ; Bank-$55 helper checks Minish ($05) and Moosh ($07) vs D3 prison gap,
  ; staying smaller than inline branching inside the tight Bank-$07 window.
  JSL D3Prison_AllowMinishOrMooshTile : BCC .blocked
      .allowed
        LDA $0A : TSB $0343
        JSL MinishTile_PassThroughCue
        RTS

  .blocked
  LDA $0A : TSB $0E ; Blocked
  RTS
}

; Per-form AbilityFlags ($7EF379) gate at $079C32 (Lift/Boots/Grab/Signs/Chests).
; Keeps Deku ($01) Lift enabled; disables Pegasus Boots on masked forms and Lift on
; Minish ($05), Wolf ($03), and Moosh ($07). Preserves X, Y, DBR, M=8, X=8.
CheckForMinishLift:
if defined("FORM_ABILITIES_DEFINED")
FormAbilities_MaskAbilityFlags:
{
  PHA : PHY : PHX                       ; stack: 3,S = orig A, 2,S = Y, 1,S = X
  LDA.l $7E02E0 : BNE .bunny_state
  JSL ExtraMasks_ZoraDiveAbilityMask|$800000 ; diving Zora Link (!ZoraDiving): C=1 => A=#$C0 (indoors Zora) or #$80
  BCS .apply
  LDA.l $7E02B2 : CMP.b #$0F : BCS .unmasked
  TAX
  LDA.l FormAbilities_AbilityFlagsMask, X
  BRA .apply
.unmasked
  LDA.b #$FF
  BRA .apply
.bunny_state
  LDA.b #$80
.apply
  AND.l $7EF379
  AND 3, S
  STA 3, S
  PLX : PLY : PLA                       ; PLA sets N/Z from final masked A
  RTL
}

; Per-form AbilityFlags ($7EF379) bitmask indexed by CurrentMask ($7E02B2, $00..$0E).
; Bit 6 ($40) = Lift pots/bushes/sprites, Bit 2 ($04) = Pegasus Boots ($7EF379 & $04),
; Bit 7 ($80) = Prayer/Grab/Sign/Chest/Statue/Rupee ($E0 & $80 != 0).
; Deku ($01) keeps Lift ($FB) to protect Cursed Deku Village & Deku Flower/Lift flow.
FormAbilities_AbilityFlagsMask:
  ;  00:Human 01:Deku 02:Zora 03:Wolf 04:Bunny 05:Minish 06:GBC 07:Moosh
  db $FF,     $FB,    $FB,    $80,    $FB,     $80,      $FF,    $80
  ;  08:Garo  09:Horse 0A:Farore 0B:Goron  0C:Frog 0D:FD 0E:Mermaid
  db $FB,     $FB,     $FF,      $80,      $FB,    $FF,   $FF
else
{
  PHA
  LDA.w $02E0 : BNE .no_lift ; bunny form
  LDA.w $0AAB : BNE .zora_diving ; diving Zora Link (!ZoraDiving)
  LDA.w $02B2 : CMP.b #$05 : BNE .return
  .no_lift
    PLA
    AND.l $7EF379 : AND.b #$80
    RTL
  .zora_diving
    LDA.l $7E02B2 : CMP.b #$02 : BNE .no_lift
    LDA.l $7E001B : BEQ .no_lift
    PLA
    AND.l $7EF379 : AND.b #$C0
    RTL
  .return
  PLA
  AND.l $7EF379
  RTL
}
endif

print  "End of Masks/minish_form.asm      ", pc
assert pc() <= $07FA80, "Masks/minish_form.asm overlapped Items/all_items.asm at $07FA80"
pushpc

org $079C32 ; @hook module=Masks
  JSL CheckForMinishLift

; Link_HandleToss throw completion ($07B20B): preserve dungeon Zora-dive speed ($5E=$08)
; across indoor dungeon dives. Replaces STZ.w $0308 : STZ.b $48 : STZ.b $5E (7 bytes).
org $07B20B ; @hook module=Masks name=ExtraMasks_ZoraDiveThrowSpeed kind=jsl target=ExtraMasks_ZoraDiveThrowSpeed expected_m=8 expected_x=8 protected_size=7
  assert read4($07B20B) == $6403089C && read3($07B20F) == $5E6448, "Link_HandleToss throw cleanup moved"
  JSL ExtraMasks_ZoraDiveThrowSpeed|$800000
  NOP #3
assert pc() == $07B212

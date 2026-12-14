; =========================================================
; Early-game balance (!ENABLE_EARLY_GAME_BALANCE)
;
; scawful + Chris playtest 2026-09-25: early enemies hit too hard, healing is
; hard to afford. Proposal and decisions:
; Docs/Planning/Plans/enemy_balance_proposal_2026-09-26.md.
;
; 1. Damage classes (SpriteData_Bump $0DB266, low nibble). Damage per class,
;    green/blue/red mail, in 1/8 hearts (Sprite_BumpDamageGroups $06F427):
;      1 = 4/4/4 (half heart)   3 = 8/4/2 (1 heart on green)
;      4 = 8/8/8 (1 heart)      5 = 16/8/4 (2 hearts on green)
;      6 = 32/16/8 (4 hearts on green)
;    These are per sprite ID, so they apply everywhere the sprite is placed.
;    Sea Urchin ($AE) is an Oracle sprite: its HP/damage change is in
;    Sprites/Enemies/sea_urchin.asm under the same flag.
; 1b. Prize packs (SpriteData_Prize $0DB632, low nibble; high-nibble flags kept):
;    Fixes Pack 0 (0% drop) combat enemies and assigns Pack 3 (magic: full/small
;    magic + blue rupee + heart) to magic-themed enemies.
; 2. Per-location HP overrides: EnemyBalance_HPOverrides below. Add a row to
;    give one sprite ID a different HP in one room, area or dungeon.
; 3. Potion pricing: Red Potion (Standard Stock) 150 -> 100 rupees; Witch Hut
;    Green Potion 60 -> 50 rupees; Witch Hut Blue Potion 160 -> 120 rupees.
; 4. Shops: the Standard Stock middle item is the vanilla Heart again
;    (10 rupees; Core/patches.asm skips its Banana patch under this flag), except
;    in shop room !ShopBananaRoom, which sells Bananas
;    (10 rupees; was 30, scawful 2026-12-01) as the new shop item type !ShopItemBanana.
; =========================================================

pushpc

; ---------------------------------------------------------
; 1. Damage classes (bump byte: high-nibble flags preserved)
assert read1($0DB266+$9B) == $06 : org $0DB266+$9B : db $03   ; Wizzrobe (D1): class 6 -> 3 @org-override
assert read1($0DB266+$20) == $06 : org $0DB266+$20 : db $04   ; Sluggula (D1): class 6 -> 4 @org-override
assert read1($0DB266+$23) == $03 : org $0DB266+$23 : db $01   ; Red Bari (D1/D2): class 3 -> 1 @org-override
assert read1($0DB266+$58) == $03 : org $0DB266+$58 : db $01   ; Crab (Loom Beach): class 3 (1H) -> 1 (0.5H) @org-override
assert read1($0DB266+$99) == $05 : org $0DB266+$99 : db $03   ; Pengator (D5): class 5 (2H/1H/0.5H) -> 3 (1H/0.5H/0.25H) @org-override
assert read1($0DB266+$9D) == $05 : org $0DB266+$9D : db $03   ; VRat (D5 only): class 5 (2H/1H/0.5H) -> 3 (1H/0.5H/0.25H) @org-override
assert read1($0DB266+$A1) == $06 : org $0DB266+$A1 : db $05   ; Freezor (D5): class 6 (4H/2H/1H) -> 5 (2H/1H/0.5H) @org-override
assert read1($0DB266+$C7) == $06 : org $0DB266+$C7 : db $05   ; FuzzyStack (D4/D7/Fort): class 6 (4H/2H/1H) -> 5 (2H/1H/0.5H) @org-override
assert read1($0DB266+$C9) == $05 : org $0DB266+$C9 : db $03   ; Tektite/Firebat: class 5 (2H) -> 3 (1H/0.5H/0.25H) @org-override
assert read1($0DB266+$18) == $03 : org $0DB266+$18 : db $01   ; Mini-Moldorm (D1/D2): class 3 (1H/0.5H/0.25H) -> 1 (0.5H) @org-override
assert read1($0DB266+$19) == $85 : org $0DB266+$19 : db $83   ; Poe (LW/DW OW): class 5 (2H) -> 3 (1H/0.5H/0.25H), keeps $80 flag @org-override
assert read1($0DB266+$8B) == $05 : org $0DB266+$8B : db $03   ; Gibdo (D1 rm $32): class 5 (2H) -> 3 (1H/0.5H/0.25H) @org-override
assert read1($0DB266+$8F) == $05 : org $0DB266+$8F : db $03   ; Blob/Zol (D1/D2): class 5 (2H) -> 3 (1H/0.5H/0.25H) @org-override
; D1 Fun Pass 2026-12-09 (delegated 2026-12-13): half-heart contact (per sprite ID, applies in all dungeons).
assert read1($0DB266+$83) == $04 : org $0DB266+$83 : db $01   ; Green Eyegore/Mimic (all dungeons): class 4 (1H) -> 1 (0.5H) @org-override
assert read1($0DB266+$8A) == $04 : org $0DB266+$8A : db $01   ; Spike Block (all dungeons, incl. D1/D4/Abyss): class 4 (1H) -> 1 (0.5H) @org-override
assert read1($0DB266+$70) == $06 : org $0DB266+$70 : db $05   ; Helmasaur/King Dodongo fireball (D6 boss $C8): class 6 (4H) -> 5 (2H/1H/0.5H), vanilla value; KingDodongo_SpitFireball also sets 5 at runtime @org-override

; 1b. Prize packs (SpriteData_Prize $0DB632, low nibble; high-nibble flags kept).
;     Restores heart/magic drops on custom Oracle sprites (D2 0% heart-drop drought,
;     D1/D5/S2 attrition) while keeping standalone sprite unit tests untouched, and
;     assigns Pack 3 (magic: full/small magic + blue rupee + heart) to magic enemies.
assert read1($0DB632+$05) == $81 : org $0DB632+$05 : db $01   ; Helmet Chuchu (D1/D2): Pack 0 -> 1 (hearts/rupees) @org-override
assert read1($0DB632+$1D) == $11 : org $0DB632+$1D : db $01   ; Darknut (S2/D2/D3/D7): Pack 2 (rupees) -> 1 (hearts/rupees) @org-override
assert read1($0DB632+$86) == $06 : org $0DB632+$86 : db $86   ; Deku Baba (D1/D2/OW): Pack 0 -> 6 (keeps !Interaction=1 $80 + Deku Stick drop) @org-override
assert read1($0DB632+$B4) == $00 : org $0DB632+$B4 : db $86   ; Night Poe (D5/OW): Pack 2 -> 6 (keeps !Interaction=1 $80 ghost flag) @org-override
assert read1($0DB632+$9B) == $11 : org $0DB632+$9B : db $13   ; Wizzrobe (D1): Pack 1 -> 3 (magic; keeps !Sound=1 $10) @org-override
assert read1($0DB632+$19) == $96 : org $0DB632+$19 : db $93   ; Poe (OW): Pack 6 -> 3 (magic; keeps !Interaction+$10 = $90) @org-override
assert read1($0DB632+$4D) == $81 : org $0DB632+$4D : db $83   ; TheyGhost (Eon Abyss): Pack 2 -> 3 (magic; keeps !Interaction=1 $80) @org-override
assert read1($0DB632+$CC) == $01 : org $0DB632+$CC : db $03   ; Booki (LW night ghost): Pack 0 -> 3 (magic) @org-override
assert read1($0DB632+$B1) == $01 : org $0DB632+$B1 : db $01   ; Puffstool (D1/OW): Pack 0 -> 1 (hearts/rupees) @org-override
assert read1($0DB632+$A1) == $10 : org $0DB632+$A1 : db $13   ; Freezor (D5): Pack 0 -> 3 (magic; keeps !Sound=1 $10) @org-override
assert read1($0DB632+$9D) == $80 : org $0DB632+$9D : db $81   ; VRat/Babasu (D5): Pack 0 -> 1 (hearts/rupees; keeps !Interaction=1 $80) @org-override

; ---------------------------------------------------------
; 3. Potion pricing parity:
;    - Standard Stock Red Potion (ShopItem_RedPotion150): 150 -> 100 rupees
;      (SpriteDraw_ShopItem group 0: "1" "5" "0" -> "1" "0" "0").
;    - Witch Hut Green Potion (Sprite_GreenCauldron): 60 -> 50 rupees
;      (SpriteDraw_GreenCauldron: "6" "0" -> "5" "0").
;    - Witch Hut Blue Potion (Sprite_BlueCauldron): 160 -> 120 rupees
;      (SpriteDraw_BlueCauldron: "1" "6" "0" -> "1" "2" "0").
assert read2($1EF183) == $96A9
org $1EF183 : LDA.b #100
assert read1($1EF3C2) == $13
org $1EF3C2 : db $30       ; middle digit tile: $13 "5" -> $30 "0"

assert read3($05F6C0) == $003CC9
org $05F6C0 : CMP.w #50    ; GreenCauldron affordability check: 60 -> 50
assert read3($05F6DF) == $003CE9
org $05F6DF : SBC.w #50    ; GreenCauldron deduction: 60 -> 50
assert read1($05F714) == $22
org $05F714 : db $13       ; GreenCauldron tens digit tile: $22 "6" -> $13 "5"

assert read3($05F75D) == $00A0C9
org $05F75D : CMP.w #120   ; BlueCauldron affordability check: 160 -> 120
assert read3($05F77C) == $00A0E9
org $05F77C : SBC.w #120   ; BlueCauldron deduction: 160 -> 120
assert read1($05F7B1) == $22
org $05F7B1 : db $02       ; BlueCauldron tens digit tile: $22 "6" -> $02 "2"

; ---------------------------------------------------------
; 2. HP overrides. SpritePrep_LoadProperties ($0DB818) loads HP from
;    SpriteData_Health with DBR = $0D, Y = sprite ID, X = slot.
;    LDA.w SpriteData_Health,Y : STA.w $0E50,X (6 bytes)
org $0DB829 ; @hook module=Core name=EnemyBalance_LoadHealth kind=jsl target=EnemyBalance_LoadHealth
  JSL EnemyBalance_LoadHealth
  NOP #2
assert pc() == $0DB82F

; ---------------------------------------------------------
; 4. Shops (see the header). Standard Stock rooms: $011F (Wayward Village
;    shop, entrance $46), $0112 (Eon Abyss shop, entrance $58, DW $46), $00FF.
;    Entrance $6B (Tail Pond) opens the Mask Salesman half of $011F, where the
;    counter cannot be reached.
!ShopBananaRoom     = $0112
!ShopItemBanana     = $0E

; SpritePrep_Shopkeeper_StandardStock: LDA.b #$00 : LDY.b #$07 (4 bytes)
org $068C72 ; @hook module=Core name=ShopBalance_StandardStock kind=jml target=ShopBalance_StandardStock
  JML ShopBalance_StandardStock
assert pc() == $068C76

; Sprite_BB_Shopkeeper: LDA.w $0E80,X (3 bytes); the JSL JumpTableLocal
; after it stays, so every other type runs vanilla.
org $1EEEEF ; @hook module=Core name=ShopBalance_Dispatch1E kind=patch
  JMP.w ShopBalance_Dispatch1E
assert pc() == $1EEEF2

; Bank $1E free space ($FF in the base ROM). The shop helpers end in RTS, so
; bank $3A code reaches them through these JSL stubs (DBR stays $1E).
org $1EFFDE
ShopBalance_Dispatch1E:
if !ENABLE_LYRA_TALKERS == 1
  ; Types >= $0E are Oracle types: $0E Banana, $0F Lyra talker
  ; (Sprites/NPCs/lyra_talker.asm). Same size as the Banana-only form.
  LDA.w $0E80,X : CMP.b #!ShopItemBanana : BCS .oracle
  JMP.w $EEF2                              ; JSL JumpTableLocal, A = type
  .oracle
  JSL ShopBalance_OracleType
  RTS
else
  LDA.w $0E80,X : CMP.b #!ShopItemBanana : BEQ .banana
  JMP.w $EEF2                              ; JSL JumpTableLocal, A = type
  .banana
  JSL ShopBalance_Banana
  RTS
endif
ShopBalance_CheckForAPress: JSR $F391 : RTL   ; ShopItem_CheckForAPress
ShopBalance_HandleCost:     JSR $F39E : RTL   ; ShopItem_HandleCost
ShopBalance_HandleReceipt:  JSR $F366 : RTL   ; ShopItem_HandleReceipt
ShopBalance_FailureMessage: JSR $F1A1 : RTL   ; ShopItem_GiveFailureMessage
assert pc() <= $1F0000, "Shop stubs crossed the end of bank $1E"

org $3AEC00
; Bank $3A: text box shade ends below $3AEC00; 2P PoC main block starts at $3AF000.

; Out: $0E50,X = HP. Keeps A/X/Y widths (8-bit), DBR = $0D.
; Sprites whose own Prep writes $0E50 later ignore these overrides.
EnemyBalance_LoadHealth:
{
  LDA.w $B173,Y : STA.w $0E50,X          ; replaced code (SpriteData_Health)
  PHX
  LDX.b #$00
  .next
    LDA.l EnemyBalance_HPOverrides, X : CMP.b #$FF : BEQ .done
    TYA : CMP.l EnemyBalance_HPOverrides, X : BNE .skip
    LDA.l EnemyBalance_HPOverrides+1, X
    BEQ .room
    DEC A : BEQ .area
    ; scope 2: dungeon ($040C)
      LDA.w $040C : CMP.l EnemyBalance_HPOverrides+2, X : BNE .skip
      BRA .match
    .area
      LDA.b $1B : BNE .skip                ; overworld only
      LDA.b $8A : CMP.l EnemyBalance_HPOverrides+2, X : BNE .skip
      BRA .match
    .room
      LDA.b $1B : BEQ .skip                ; underworld only
      REP #$20
      LDA.b $A0 : CMP.l EnemyBalance_HPOverrides+2, X
      SEP #$20
      BNE .skip
    .match
    LDA.l EnemyBalance_HPOverrides+4, X
    PLX
    STA.w $0E50,X
    RTL
    .skip
    INX #5
    BRA .next
  .done
  PLX
  RTL
}

; Standard Stock prep: Red Potion, Banana (10R, +2 hearts & Kiki), Bombs.
ShopBalance_StandardStock:
{
  LDA.b #$00 : LDY.b #$07 : JSL $1EF1B3    ; ShopKeeper_SpawnShopItem: Red Potion
  LDY.b #!ShopItemBanana                   ; Banana (sold in Wayward $011F, Abyss $0112, $00FF)
  JML $068C7C                              ; SpritePrep_Shopkeeper_SpawnItemAndBombs
}

; Shop item $0E: Bananas (was ShopItem_Banana at $1EF27D in Core/patches.asm).
; In: X = sprite slot, DBR = $1E.
ShopBalance_Banana:
{
  ; SpriteDraw_ShopItem indexes its OAM groups by type - 7 (7 groups), so
  ; draw our own group. The tabulated draw reads ($08) through DBR.
  PHB : PHK : PLB
  REP #$20
  LDA.w #ShopBalance_BananaOAM&$FFFF : STA.b $08
  LDA.w #$0005 : STA.b $06
  SEP #$30
  JSL $05DF75                              ; SpriteDraw_Tabulated_player_deferred
  PLB

  ; Sprite_CheckIfActive_Bank1E ($1EFE78), inline.
  LDA.w $0DD0,X : CMP.b #$09 : BNE .exit
  LDA.w $0FC1 : BNE .exit
  LDA.b $11 : BNE .exit
  LDA.w $0CAA,X : BMI .active
  LDA.w $0F00,X : BNE .exit
  .active
  JSL $1EF4F3                              ; Sprite_BehaveAsBarrier
  JSL ShopBalance_CheckForAPress : BCC .exit
  LDA.l Bananas : CMP.b #$0A : BCS .error
  LDA.b #10 : LDY.b #$00
  JSL ShopBalance_HandleCost : BCC .error
  STZ.w $0DD0,X
  LDA.l Bananas : INC A : STA.l Bananas    ; old code did INC.b $8B (direct page)
  LDA.b #$0A : STA.w $0E80,X               ; receipt message table is type - 7
  LDY.b #$42 : JSL ShopBalance_HandleReceipt
  .exit
  RTL
  .error
  JSL ShopBalance_FailureMessage
  RTL
}

ShopBalance_BananaOAM:
  dw  -4,  16 : db $31, $02, $00, $00 ; 1
  dw  -4,  16 : db $31, $02, $00, $00 ; 1
  dw   4,  16 : db $30, $02, $00, $00 ; 0
  dw   0,   0 : db $E5, $03, $00, $02 ; banana
  dw   4,  11 : db $38, $03, $00, $00 ; shadow

; First matching row wins. Sprite ID $FF ends the table.
;   db sprite ID, scope : dw scope ID : db HP
;   scope 0 = underworld room ($A0), 1 = overworld area ($8A),
;         2 = dungeon ($040C)
EnemyBalance_HPOverrides:
  db $91, 0 : dw $0033 : db 24   ; Stalfos Knight, D1 room $33 (D2 keeps 64)
  db $8B, 0 : dw $0032 : db 12   ; Gibdo, D1 room $32 (32 -> 12 HP; later dungeons keep 32)
  db $09, 0 : dw $00DE : db 18   ; Moldorm, D2 boss room $DE (12 -> 18; other Moldorms keep 12)
  db $FF

print "End of early-game balance         ", pc
assert pc() <= $3AED80, "Early-game balance crossed $3AED80 (stalfos_patrol.asm overflow)"
assert pc() <= $3AF000, "Early-game balance crossed $3AF000 (2P PoC)"
pullpc

; =============================================================================
; The Wind Tribe — Sky Islands & Temple Interior NPCs (PROTOTYPE — Preview-First)
;
; STATUS: Prototype ready for Bank $30/$31/$32 inclusion once scawful approves the
;         3-Column Proof Boards and @gfx-expansion's OOSG W2/W3 sheet_overrides fix merges.
;         Zero Bank $2B bytes used.
;
; SPRITE ID (Proposed): $3E (Sprite_WindTribe — 0 OW/UW/ASM conflicts in base_rom.sfc)
; GRAPHICS SHEET:       OOSG v1 Global $F8 (spr-rel $85), Worlds [2, 3], Slot 2 ($80-$BF)
;                       Source: Data/graphics/sprites/gF8_wind_tribe.{txt, _editable.png}
; SPRITESETS:           OW $3F ($84+$85 Wind Tribe Island), OW $3E ($86/$8D/$8E),
;                       UW $7B (hdr $3B — Wind Tribe Temple Interior Room $00F7!)
; PALETTE:              Universal LW SP4 ($08, attr $29/$69) — 100% identical Outdoors
;                       (Day/Night) and Indoors (Room $00F7), 0 B custom palette DMA!
;
; SUBTYPES (SprSubtype, X):
;   $00 : Elder Gregal    (D/U/R/L, 2 OAM tiles + shadow)
;   $01 : Maiden Hailey   (D/U/R/L, 2 OAM tiles + shadow)
;   $02 : Matriarch Siroc (Front/Mirrored w/ wooden sage staff, 5 OAM tiles + shadow)
;   $03 : Sky Scholar     (D/U, 3 OAM tiles + shadow — reuses Hailey's cloak blocks!)
;
; OAM BUDGET:
;   !NbrTiles = $05 (6 OAM slots max: 5 sprite tiles for Matriarch Siroc + 1 shadow)
; =============================================================================

!SPRID              = $3E ; Sprite_WindTribe (proposed; see Docs/Technical/Sky_NPCs_Loomi_WindTribe_Spec.md)
!NbrTiles           = 05  ; Zero-based: max 5 tiles (Siroc) + 1 shadow = 6 OAM slots
!Harmless           = 01
!HVelocity          = 00
!Health             = 00
!Damage             = 00
!DeathAnimation     = 00
!ImperviousAll      = 01
!SmallShadow        = 01
!Shadow             = 01
!Palette            = 04  ; Universal LW SP4 ($08)
!Hitbox             = 02
!Persist            = 00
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
!ImperviousArrow    = 01
!ImpervSwordHammer  = 01
!Boss               = 00

%Set_Sprite_Properties(Sprite_WindTribe_Prep, Sprite_WindTribe_Long)

Sprite_WindTribe_Prep:
{
  PHB : PHK : PLB
  LDA.w SprSubtype, X : CMP.b #$04 : BCC +
    LDA.b #$00 : STA.w SprSubtype, X
  +
  STZ.w SprAction, X                     ; Facing: 0=Down, 1=Up, 2=Right, 3=Left
  STZ.w SprFrame, X
  PLB
  RTL
}

Sprite_WindTribe_Long:
{
  PHB : PHK : PLB
  JSR Sprite_WindTribe_Draw
  BCS .skip_shadow
    JSL Sprite_DrawShadow
  .skip_shadow
  JSL Sprite_CheckActive : BCC .inactive
    JSR Sprite_WindTribe_Main
  .inactive
  PLB
  RTL
}

Sprite_WindTribe_Main:
{
  JSL Sprite_PlayerCantPassThrough
  JSL Sprite_DirectionToFacePlayer ; Y = 0:Right, 1:Left, 2:Down, 3:Up
  LDA.w .dir_map, Y : STA.w SprAction, X
  ; Dialogue hook placeholder (canon text gated per scawful approval)
  ; JSL Sprite_ShowMessageOnContact
  RTS

  .dir_map
  db $02, $03, $00, $01
}

; =============================================================================
; Draw — Decodes directly from Slot 2 ($80-$BF, Global $F8 / spr $85), Universal LW SP4.
; =============================================================================
Sprite_WindTribe_Draw:
{
  JSL Sprite_PrepOamCoord : BCC .on_screen
    SEC
    RTS
  .on_screen
  JSL Sprite_OAM_AllocateDeferToPlayer

  ; Pose index -> Y:
  ;   0..3 = Gregal  (D, U, R, L)
  ;   4..7 = Hailey  (D, U, R, L)
  ;   8..9 = Siroc   (Staff-Left, Staff-Right)
  ;  10..11 = Scholar (D, U)
  LDA.w SprSubtype, X
  BEQ .pose_gregal
  CMP.b #$01 : BEQ .pose_hailey
  CMP.b #$02 : BEQ .pose_siroc
    ; Scholar ($03): Down unless Link is north (Action==1 -> Up)
    LDA.w SprAction, X : CMP.b #$01 : BEQ .schol_up
      LDY.b #$0A : BRA .emit
    .schol_up
      LDY.b #$0B : BRA .emit
  .pose_gregal
    LDA.w SprAction, X : TAY : BRA .emit
  .pose_hailey
    LDA.w SprAction, X : CLC : ADC.b #$04 : TAY : BRA .emit
  .pose_siroc
    LDA.w SprAction, X : CMP.b #$02 : BEQ .siroc_r
      LDY.b #$08 : BRA .emit
    .siroc_r
      LDY.b #$09

  .emit
  LDA.w .start_index, Y : STA.b $06
  PHX
  LDA.w .nbr_of_tiles, Y : TAX
  LDY.b #$00
  .nextTile
    PHX
    TXA : CLC : ADC.b $06
    PHA
    ASL A : TAX

    REP #$20
    LDA.b $00 : CLC : ADC.w .x_offsets, X : STA.b ($90), Y
    AND.w #$0100 : STA.b $0E
    INY
    LDA.b $02 : CLC : ADC.w .y_offsets, X : STA.b ($90), Y
    CLC : ADC.w #$0010 : CMP.w #$0100
    SEP #$20
    BCC .on_screen_y
      LDA.b #$F0 : STA.b ($90), Y
      STA.b $0E
    .on_screen_y

    PLX
    INY
    LDA.w .chr, X : STA.b ($90), Y
    INY
    LDA.w .properties, X : STA.b ($90), Y

    PHY
    TYA : LSR #2 : TAY
    LDA.w .sizes, X : ORA.b $0F : STA.b ($92), Y
    PLY : INY

    PLX : DEX : BPL .nextTile
  PLX
  CLC
  RTS

  .start_index
  ;  0   1   2   3   4   5   6   7   8   9  10  11
  db 0,  2,  4,  6,  8, 10, 12, 14, 16, 21, 26, 29

  .nbr_of_tiles ; zero-based count per pose
  ;  0   1   2   3   4   5   6   7   8   9  10  11
  db 1,  1,  1,  1,  1,  1,  1,  1,  4,  4,  2,  1

  .x_offsets
  dw 0, 0              ; 0: Gregal D  (Body $82, Head $80)
  dw 0, 0              ; 1: Gregal U  (Body $8A, Head $88)
  dw 0, 0              ; 2: Gregal R  (Body $86 H, Head $84 H)
  dw 0, 0              ; 3: Gregal L  (Body $86, Head $84)
  dw 0, 0              ; 4: Hailey D  (Cloak $8E, Head $8C)
  dw 0, 0              ; 5: Hailey U  (Cloak $A6, Head $A4)
  dw 0, 0              ; 6: Hailey R  (Cloak $A2 H, Head $A0 H)
  dw 0, 0              ; 7: Hailey L  (Cloak $A2, Head $A0)
  dw 0, 0, 3, -5, -5   ; 8: Siroc L   (Robe $AA, Head $A8, Bun $AF, Staff $AE/$BE)
  dw 0, 0, 6, 12, 12   ; 9: Siroc R   (Robe $AA H, Head $A8 H, Bun $AF H, Staff $AE/$BE H)
  dw 0, 4, 0           ; 10: Scholar D (Cloak $8E, Topknot $BF, Head $AC)
  dw 0, 0              ; 11: Scholar U (Cloak $A6, Head $A4)

  .y_offsets
  dw 0, -10            ; 0: Gregal D
  dw 0, -11            ; 1: Gregal U
  dw 0, -10            ; 2: Gregal R
  dw 0, -10            ; 3: Gregal L
  dw 0, -10            ; 4: Hailey D
  dw 0, -10            ; 5: Hailey U
  dw 0, -10            ; 6: Hailey R
  dw 0, -10            ; 7: Hailey L
  dw 0, -4, -10, -2, 6 ; 8: Siroc L
  dw 0, -4, -10, -2, 6 ; 9: Siroc R
  dw 0, -13, -7        ; 10: Scholar D
  dw 0, -10            ; 11: Scholar U

  .chr ; Slot 2 ($80-$BF) tile indices from Data/graphics/sprites/gF8_wind_tribe.txt
  db $82, $80
  db $8A, $88
  db $86, $84
  db $86, $84
  db $8E, $8C
  db $A6, $A4
  db $A2, $A0
  db $A2, $A0
  db $AA, $A8, $AF, $AE, $BE
  db $AA, $A8, $AF, $AE, $BE
  db $8E, $BF, $AC
  db $A6, $A4

  .properties ; $29 = pri 2, LW SP4 ($08), nametable 1; $69 = H-flipped LW SP4!
  db $29, $29
  db $29, $29
  db $69, $69
  db $29, $29
  db $29, $29
  db $29, $29
  db $69, $69
  db $29, $29
  db $29, $29, $29, $29, $29
  db $69, $69, $69, $69, $69
  db $29, $29, $29
  db $29, $29

  .sizes ; $02 = 16x16, $00 = 8x8
  db $02, $02
  db $02, $02
  db $02, $02
  db $02, $02
  db $02, $02
  db $02, $02
  db $02, $02
  db $02, $02
  db $02, $02, $00, $00, $00
  db $02, $02, $00, $00, $00
  db $02, $00, $02
  db $02, $02
}

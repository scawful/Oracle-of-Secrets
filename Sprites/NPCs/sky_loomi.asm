; =============================================================================
; The Loomi — Sky Islands Picori NPCs & Lakitu Cloud-Riders (PROTOTYPE — Preview-First)
;
; STATUS: Prototype ready for Bank $30/$31/$32 inclusion once scawful approves the
;         3-Column Proof Boards and @gfx-expansion's OOSG W2/W3 sheet_overrides fix merges.
;         Zero Bank $2B bytes used.
;
; SPRITE ID (Proposed): $2F (Sprite_Loomi — 0 OW/UW/ASM conflicts in base_rom.sfc)
; GRAPHICS SHEET:       OOSG v1 Global $F7 (spr-rel $84), Worlds [2, 3], Slot 1 ($40-$7F)
;                       Source: Data/graphics/sprites/gF7_loomi.{txt, _editable.png}
; SPRITESETS:           OW $3E (Loomi Sky $86/$8D/$8E), OW $3F ($84+$85), UW $7C (hdr $3C)
; SPRITE PALETTE SET:   OW SprPal $01 (SP5=aux3[$03] Green+Farore, SP6=aux3[$0A] Gold)
;                       + Universal LW SP4 (Sky-Blue), SP3 (Dawn-Pink), SP2 (Cloud/Feather)
;                       -> 0 B custom CGRAM/palette DMA, 100% Day/Night & interior safe!
;
; SUBTYPES (SprSubtype, X):
;   $00 : Ground Loomi Villager — Sky-Blue   (SP4 $08)
;   $01 : Ground Loomi Villager — Dawn-Pink  (SP3 $06)
;   $02 : Ground Loomi Villager — Sun-Gold   (SP6 $0C)
;   $03 : Ground Loomi Villager — Meadow-Grn (SP5 $0A)
;   $04 : Lakitu Cloud-Rider    — Sky-Blue   (SP4 head + SP2 $04 ice-cyan cloud, bobbing!)
;   $05 : Lakitu Cloud-Rider    — Dawn-Pink  (SP3 head + SP2 $04 ice-cyan cloud, bobbing!)
;   $06 : Lakitu Cloud-Rider    — Sun-Gold   (SP6 head + SP2 $04 ice-cyan cloud, bobbing!)
;   $07 : Sky Elder Gentari     — Royal Sky  (SP4 $08, idle + talking wave sleeve)
;   $08 : Feather-Carrier Loomi — Sky-Blue   (SP4 Picori + SP2 $04 giant white sky-feather)
;
; OAM BUDGET:
;   !NbrTiles = $04 (5 OAM slots max: 4 sprite tiles for Feather Loomi + 1 shadow)
;   Ground Loomi: 2 tiles + shadow | Elder: 2 tiles + shadow | Lakitu: 3 tiles (no ground shadow)
; =============================================================================

!SPRID              = $2F ; Sprite_Loomi (proposed; see Docs/Technical/Sky_NPCs_Loomi_WindTribe_Spec.md)
!NbrTiles           = 04  ; Zero-based: max 4 body/prop tiles + 1 shadow = 5 OAM slots
!Harmless           = 01
!HVelocity          = 00
!Health             = 00
!Damage             = 00
!DeathAnimation     = 00
!ImperviousAll      = 01
!SmallShadow        = 01
!Shadow             = 01
!Palette            = 00  ; Per-instance palette stored in SprMiscG, X (pal << 1)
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

%Set_Sprite_Properties(Sprite_Loomi_Prep, Sprite_Loomi_Long)

Sprite_Loomi_Prep:
{
  PHB : PHK : PLB
  ; Resolve subtype palette -> SprMiscG, X (OAM palette bits ppp << 1)
  LDA.w SprSubtype, X : CMP.b #$09 : BCC +
    LDA.b #$00 : STA.w SprSubtype, X
  +
  TAY
  LDA.w .subtype_palette, Y : STA.w SprMiscG, X
  LDA.b #$00 : STA.w SprAction, X        ; Facing: 0=Down, 1=Up, 2=Right, 3=Left
  STA.w SprFrame, X
  STA.w SprMiscC, X                      ; Bobbing / wave phase counter
  ; Lakitu Cloud-Riders ($04..$06) suppress ground shadow ($0E60 bit 4 = 0)
  TYA : CMP.b #$04 : BCC .ground
  CMP.b #$07 : BCS .ground
    LDA.w $0E60, X : AND.b #$CF : STA.w $0E60, X
  .ground
  PLB
  RTL

  .subtype_palette
  ;     $00  $01  $02  $03  $04  $05  $06  $07  $08
  ;     SP4  SP3  SP6  SP5  SP4  SP3  SP6  SP4  SP4
  db    $08, $06, $0C, $0A, $08, $06, $0C, $08, $08
}

Sprite_Loomi_Long:
{
  PHB : PHK : PLB
  JSR Sprite_Loomi_Draw
  BCS .skip_shadow
    ; Ground subtypes ($00-$03, $07-$08) draw vanilla small shadow
    LDA.w SprSubtype, X : CMP.b #$04 : BCC .draw_shd
    CMP.b #$07 : BCC .skip_shadow
    .draw_shd
    JSL Sprite_DrawShadow
  .skip_shadow
  JSL Sprite_CheckActive : BCC .inactive
    JSR Sprite_Loomi_Main
  .inactive
  PLB
  RTL
}

Sprite_Loomi_Main:
{
  JSL Sprite_PlayerCantPassThrough
  INC.w SprMiscC, X

  ; Face Link gently when within 40 px
  JSL Sprite_DirectionToFacePlayer ; Y = 0:Right, 1:Left, 2:Down, 3:Up
  LDA.w .dir_map, Y : STA.w SprAction, X

  ; Subtle idle bob / wave animation cadence (every 32 frames)
  LDA.w SprMiscC, X : LSR #5 : AND.b #$01 : STA.w SprFrame, X

  ; Dialogue hook placeholder (canon text gated per scawful approval)
  ; JSL Sprite_ShowMessageOnContact
  RTS

  .dir_map
  ;     0:R  1:L  2:D  3:U  -> internal: 0=Down, 1=Up, 2=Right, 3=Left
  db    $02, $03, $00, $01
}

; =============================================================================
; Draw — Decodes directly from Slot 1 ($40-$7F, Global $F7 / spr $84).
; Uses per-instance palette in SprMiscG, X for Loomi pieces while forcing
; Universal LW SP2 ($04) on Lakitu cumulus clouds and the giant sky feather!
; =============================================================================
Sprite_Loomi_Draw:
{
  JSL Sprite_PrepOamCoord : BCC .on_screen
    SEC
    RTS
  .on_screen
  JSL Sprite_OAM_AllocateDeferToPlayer

  ; Compute Lakitu vertical hover sine offset -> $0A (signed 8-bit pixels)
  STZ.b $0A
  LDA.w SprSubtype, X : CMP.b #$04 : BCC .select_pose
  CMP.b #$07 : BCS .select_pose
    LDA.w SprMiscC, X : LSR #3 : AND.b #$07 : TAY
    LDA.w .hover_sine, Y : STA.b $0A

  .select_pose
  ; Pose index -> Y:
  ;   0=Ground Down, 1=Ground Up, 2=Ground Right, 3=Ground Left
  ;   4=Lakitu Front, 5=Lakitu Back, 6=Lakitu Right, 7=Lakitu Left
  ;   8=Elder Idle, 9=Elder Wave, 10=Feather Carrier
  LDA.w SprSubtype, X
  CMP.b #$08 : BEQ .pose_feather
  CMP.b #$07 : BEQ .pose_elder
  CMP.b #$04 : BCS .pose_lakitu
    LDA.w SprAction, X : TAY : BRA .emit
  .pose_lakitu
    LDA.w SprAction, X : CLC : ADC.b #$04 : TAY : BRA .emit
  .pose_elder
    LDA.w SprFrame, X : AND.b #$01 : CLC : ADC.b #$08 : TAY : BRA .emit
  .pose_feather
    LDY.b #$0A

  .emit
  LDA.w .start_index, Y : STA.b $06
  LDA.w SprMiscG, X : STA.b $08          ; Instance OAM palette bits (ppp << 1)
  PHX
  LDA.w .nbr_of_tiles, Y : TAX
  LDY.b #$00
  .nextTile
    PHX
    TXA : CLC : ADC.b $06
    PHA
    ASL A : TAX

    ; X position
    REP #$20
    LDA.b $00 : CLC : ADC.w .x_offsets, X : STA.b ($90), Y
    AND.w #$0100 : STA.b $0E
    INY

    ; Y position (+ signed hover bob $0A)
    LDA.b $0A : AND.w #$00FF
    BIT.w #$0080 : BEQ +
      ORA.w #$FF00
    +
    CLC : ADC.b $02 : CLC : ADC.w .y_offsets, X : STA.b ($90), Y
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
    ; If prop byte has bit 3..1 == 0 ($0E mask == 0), OR in instance palette $08;
    ; otherwise keep fixed SP2 ($04) for pure-white/ice-cyan cloud & sky-feather!
    LDA.w .properties, X
    BIT.b #$0E : BNE .fixed_pal
      ORA.b $08
    .fixed_pal
    STA.b ($90), Y

    PHY
    TYA : LSR #2 : TAY
    LDA.w .sizes, X : ORA.b $0F : STA.b ($92), Y
    PLY : INY

    PLX : DEX : BPL .nextTile
  PLX
  CLC
  RTS

  .hover_sine
  db $FE, $FD, $FE, $00, $02, $03, $02, $00 ; gentle +-3 px cumulus float

  .start_index
  ;  0   1   2   3   4   5   6   7   8   9  10
  db 0,  2,  4,  6,  8, 11, 14, 17, 20, 22, 24

  .nbr_of_tiles ; zero-based count per pose
  ;  0   1   2   3   4   5   6   7   8   9  10
  db 1,  1,  1,  1,  2,  2,  2,  2,  1,  1,  3

  ; OAM piece arrays (highest index in each pose draws FRONTMOST!)
  .x_offsets
  dw 0, 0           ; 0: Ground Down  (Body $42, Head $40)
  dw 0, 0           ; 1: Ground Up    (Body $48, Head $46)
  dw 0, 0           ; 2: Ground Right (Body $4C, Head $4A)
  dw 0, 0           ; 3: Ground Left  (Body $4C H, Head $4A H)
  dw 0, -3, 13      ; 4: Lakitu Front (Head $40, CloudCore $6A, CloudCap $6E)
  dw 0, -3, 13      ; 5: Lakitu Back  (Head $46, CloudCore $6A, CloudCap $6E)
  dw 0, -3, 13      ; 6: Lakitu Right (Head $4A, CloudCore $6C, CloudCap $6F)
  dw 0, -3, -3      ; 7: Lakitu Left  (Head $4A H, CloudCore $6C H, CloudCap $6F H)
  dw 0, 0           ; 8: Elder Idle   (Robe $62, Head $60)
  dw 0, 0           ; 9: Elder Wave   (Robe $64, Head $60)
  dw -11, -7, 4, 0  ; 10: Feather     (Tip $68 SP2, Taper $7E SP2, CapTip $7F, Body $66)

  .y_offsets
  dw 0, -10         ; 0: Ground Down
  dw 0, -6          ; 1: Ground Up
  dw 0, -8          ; 2: Ground Right
  dw 0, -8          ; 3: Ground Left
  dw -11, 4, 4      ; 4: Lakitu Front (cloud overlaps collar snugly at dy=+4!)
  dw -11, 4, 4      ; 5: Lakitu Back
  dw -11, 4, 4      ; 6: Lakitu Right
  dw -11, 4, 4      ; 7: Lakitu Left
  dw 0, -11         ; 8: Elder Idle
  dw 0, -11         ; 9: Elder Wave
  dw -16, -1, -8, 0 ; 10: Feather

  .chr ; Slot 1 ($40-$7F) tile indices from Data/graphics/sprites/gF7_loomi.txt
  db $42, $40
  db $48, $46
  db $4C, $4A
  db $4C, $4A
  db $40, $6A, $6E
  db $46, $6A, $6E
  db $4A, $6C, $6F
  db $4A, $6C, $6F
  db $62, $60
  db $64, $60
  db $68, $7E, $7F, $66

  .properties ; $21 = pri 2, nametable 1, pal=0 (replaced by SprMiscG); $25 = fixed LW SP2 ($04)!
  db $21, $21
  db $21, $21
  db $21, $21
  db $61, $61
  db $21, $25, $25
  db $21, $25, $25
  db $21, $25, $25
  db $61, $65, $65
  db $21, $21
  db $21, $21
  db $25, $25, $21, $21

  .sizes ; $02 = 16x16, $00 = 8x8
  db $02, $02
  db $02, $02
  db $02, $02
  db $02, $02
  db $02, $02, $00
  db $02, $02, $00
  db $02, $02, $00
  db $02, $02, $00
  db $02, $02
  db $02, $02
  db $02, $00, $00, $02
}

; =========================================================
; Minish Cap Temple of Droplets Ice Block 4BPP Art & Overlay
; Lives in Bank $6B ($6BA000..$6BBFFF) to keep Bank $3A
; ($3AA000..$3AA800) strictly within Boss Director bounds.
;
; BANK $6B NOTE (>= $40): LoROM hardware registers ($21xx)
; are NOT mirrored in Bank $6B; use explicit 24-bit long
; addresses ($002115, $002116, $002118) even with DBR=$6B.
; =========================================================

; Fallback GFX_C6 hooks when Farore's Bank $02/$0A room-load wrapper is disabled.
; Active builds (!ENABLE_D8_FARORE_GRAPHICS == 1) chain from Sprites/NPCs/farore_d8_graphics.asm.
if !ENABLE_D8_FARORE_GRAPHICS == 0
pushpc
assert read1($028A97) == $22 && read3($028A98) == $00E031, "IceBlock transition preimage changed"
org $028A97 ; @hook module=Sprites name=IceBlock_Transition028A97 kind=jsl target=IceBlock_LoadSet expected_m=8 expected_x=8 expected_exit_m=8 expected_exit_x=8
  JSL IceBlock_LoadSet
assert read1($028D10) == $22 && read3($028D11) == $00E031, "IceBlock transition preimage changed"
org $028D10 ; @hook module=Sprites name=IceBlock_Transition028D10 kind=jsl target=IceBlock_LoadSet expected_m=8 expected_x=8 expected_exit_m=8 expected_exit_x=8
  JSL IceBlock_LoadSet
assert read1($0294E6) == $22 && read3($0294E7) == $00E031, "IceBlock transition preimage changed"
org $0294E6 ; @hook module=Sprites name=IceBlock_Transition0294E6 kind=jsl target=IceBlock_LoadSet expected_m=8 expected_x=8 expected_exit_m=8 expected_exit_x=8
  JSL IceBlock_LoadSet
assert read1($028286) == $22 && read3($028287) == $00E19B, "IceBlock full-load preimage changed"
org $028286 ; @hook module=Sprites name=IceBlock_Full028286 kind=jsl target=IceBlock_InitializeTilesets expected_m=8 expected_x=8 expected_exit_m=8 expected_exit_x=8
  JSL IceBlock_InitializeTilesets
assert read1($029BA7) == $22 && read3($029BA8) == $00E19B, "IceBlock full-load preimage changed"
org $029BA7 ; @hook module=Sprites name=IceBlock_Full029BA7 kind=jsl target=IceBlock_InitializeTilesets expected_m=8 expected_x=8 expected_exit_m=8 expected_exit_x=8
  JSL IceBlock_InitializeTilesets
assert read1($0AEF48) == $22 && read3($0AEF49) == $00E19B, "IceBlock map-return preimage changed"
org $0AEF48 ; @hook module=Sprites name=IceBlock_MapReturn kind=jsl target=IceBlock_InitializeTilesets expected_m=8 expected_x=8 expected_exit_m=8 expected_exit_x=8
  JSL IceBlock_InitializeTilesets
pullpc
endif

; Entry: M=16, X=16, DBR=$6B. Exit: Carry set iff indoors ($1B != 0) and active
; spriteset ($0AA3) loads raw sheet $53 (GFX_C6) in Slot 3 ($00DB57 + ss*4 + 3).
; Preserves Y.
IceBlock_UsesGfxC6:
{
  SEP #$20
  LDA.l $7E001B : BEQ .no
  LDA.l $7E0AA3
  REP #$20
  AND.w #$00FF
  ASL #2
  TAX
  SEP #$20
  LDA.l $00DB57+3, X
  CMP.b #$53 : BNE .no
  REP #$20
  SEC
  RTS
.no
  REP #$20
  CLC
  RTS
}

; Overlay 6 4BPP ice block tiles into Slot 3 WRAM conversion buffer ($7F1800-$7F1FFF)
; during transition LoadNewSpriteGFXSet. Preserves P, A, X, Y, DBR.
IceBlock_OverlayBuffer:
{
  PHP : REP #$30 : PHA : PHX : PHY : PHB
  PHK : PLB
  JSR IceBlock_UsesGfxC6 : BCC .done
  LDX.w #$003E
.row_top
  LDA.w IceBlock_Art4bpp+$00, X : STA.l $7F1D00, X ; $E8/$E9 -> VRAM $5E80
  LDA.w IceBlock_Art4bpp+$40, X : STA.l $7F1F00, X ; $F8/$F9 -> VRAM $5F80
  DEX : DEX : BPL .row_top
  LDX.w #$001E
.row_bot
  LDA.w IceBlock_Art4bpp+$80, X : STA.l $7F1C00, X ; $E0     -> VRAM $5E00
  LDA.w IceBlock_Art4bpp+$A0, X : STA.l $7F1E00, X ; $F0     -> VRAM $5F00
  DEX : DEX : BPL .row_bot
.done
  PLB : REP #$30 : PLY : PLX : PLA : PLP
  RTL
}

; Overlay 6 4BPP ice block tiles directly into VRAM during forced-blank InitializeTilesets.
; Preserves P, A, X, Y, DBR.
IceBlock_OverlayVram:
{
  PHP : REP #$30 : PHA : PHX : PHY : PHB
  PHK : PLB
  JSR IceBlock_UsesGfxC6 : BCC .done
  SEP #$20
  LDA.l $7E0013 : AND.b #$80 : BEQ .done ; Forced blank only
  LDA.b #$80 : STA.l $002115
  REP #$20

  LDA.w #$5E80 : STA.l $002116
  LDX.w #$0000
.v_top
  LDA.w IceBlock_Art4bpp+$00, X : STA.l $002118
  INX : INX
  CPX.w #$0040 : BCC .v_top

  LDA.w #$5F80 : STA.l $002116
  LDX.w #$0000
.v_mid
  LDA.w IceBlock_Art4bpp+$40, X : STA.l $002118
  INX : INX
  CPX.w #$0040 : BCC .v_mid

  LDA.w #$5E00 : STA.l $002116
  LDX.w #$0000
.v_bl
  LDA.w IceBlock_Art4bpp+$80, X : STA.l $002118
  INX : INX
  CPX.w #$0020 : BCC .v_bl

  LDA.w #$5F00 : STA.l $002116
  LDX.w #$0000
.v_br
  LDA.w IceBlock_Art4bpp+$A0, X : STA.l $002118
  INX : INX
  CPX.w #$0020 : BCC .v_br

.done
  PLB : REP #$30 : PLY : PLX : PLA : PLP
if defined("CATS_CUCCOS_4BPP_NMI_UPLOAD")
  JML Cucco_PreloadForcedBlank|$800000
else
  RTL
endif
}

if !ENABLE_D8_FARORE_GRAPHICS == 0
IceBlock_LoadSet:
  JSL $00E031
  JSL IceBlock_OverlayBuffer
  RTL

IceBlock_InitializeTilesets:
  JSL $00E19B
  JSL Syrup_ShopVram
  JSL IceBlock_OverlayVram
  RTL
endif

IceBlock_Art4bpp:
  incbin "Data/graphics/sprites/mc_ice_block.4bpp"
assert pc()-IceBlock_Art4bpp == $00C0, "IceBlock_Art4bpp must be 192 B (6 x 4BPP tiles)"

; =========================================================
; Multi-IceBlock Collision & Occupancy Helpers (Bank $6B)
; LowRAM tables ($0D00-$0FFF) are addressed with DBR=$00
; pushed/restored around each _Long entry point (PLB preserves Carry).
; =========================================================

; M8/X8. Carry set if any other active $D5 slot has SprTimerA != 0.
IceBlock_AnyOtherPushed:
{
  PHY
  TXA : STA.b $0E
  LDY.b #$0F
.scan
  CPY.b $0E : BEQ .next
  LDA.w SprState, Y : CMP.b #$09 : BNE .next
  LDA.w SprType, Y : CMP.b #$D5 : BNE .next
  LDA.w SprTimerA, Y : BNE .found
.next
  DEY : BPL .scan
  PLY : CLC : RTS
.found
  PLY : SEC : RTS
}

IceBlock_AnyOtherPushed_Long:
  PHB : LDA.b #$00 : PHA : PLB
  JSR IceBlock_AnyOtherPushed
  PLB
  RTL

; Input: M8/X8, DBR=$00, DP $00/$01 = testX, $02/$03 = testY, X = self slot.
; Output: Carry set if active, non-falling, same-floor sibling $D5 or Statue $1C
; overlaps the 16x16 box at (testX, testY), with Y = slot, $04/$05 = otherX,
; $06/$07 = otherY.
IceBlock_FindOverlappingSibling:
{
  TXA : STA.b $0E
  LDY.b #$0F
.scan
  CPY.b $0E : BEQ .next
  LDA.w SprState, Y : CMP.b #$09 : BNE .next
  LDA.w SprFloor, Y : CMP.w SprFloor, X : BNE .next
  LDA.w SprType, Y : CMP.b #$D5 : BEQ .check_d5
  CMP.b #$1C : BNE .next
  BRA .check_box
.check_d5
  LDA.w SprMiscB, Y : BNE .next
.check_box
  LDA.w SprX, Y : STA.b $04
  LDA.w SprXH, Y : STA.b $05
  LDA.w SprY, Y : STA.b $06
  LDA.w SprYH, Y : STA.b $07
  REP #$20
  LDA.b $00 : SEC : SBC.b $04 : CLC : ADC.w #$000F : CMP.w #$001F : BCS .miss16
  LDA.b $02 : SEC : SBC.b $06 : CLC : ADC.w #$000F : CMP.w #$001F : BCS .miss16
  SEP #$20
  SEC
  RTS
.miss16
  SEP #$20
.next
  DEY : BPL .scan
  CLC
  RTS
}

IceBlock_FindOverlappingSibling_Long:
  PHB : LDA.b #$00 : PHA : PLB
  JSR IceBlock_FindOverlappingSibling
  PLB
  RTL

; M8/X8. Carry set if stepping 1px in Link facing ($26) overlaps a sibling $D5/$1C.
IceBlock_IsBlockedAhead_Long:
{
  PHB : LDA.b #$00 : PHA : PLB
  LDA.w SprX, X : STA.b $00
  LDA.w SprXH, X : STA.b $01
  LDA.w SprY, X : STA.b $02
  LDA.w SprYH, X : STA.b $03
  LDA.b $26
  CMP.b #$01 : BEQ .right
  CMP.b #$02 : BEQ .left
  CMP.b #$04 : BEQ .down
  CMP.b #$08 : BEQ .up
  CLC
  PLB
  RTL
.right
  REP #$20 : INC.b $00 : SEP #$20
  BRA .check
.left
  REP #$20 : DEC.b $00 : SEP #$20
  BRA .check
.down
  REP #$20 : INC.b $02 : SEP #$20
  BRA .check
.up
  REP #$20 : DEC.b $02 : SEP #$20
.check
  JSR IceBlock_FindOverlappingSibling
  PLB
  RTL
}

; M8/X8. While sliding, stop flush (+/-16px) if overlapping a sibling $D5 or $1C.
IceBlock_CheckSiblingCollision_Long:
{
  PHB : LDA.b #$00 : PHA : PLB
  LDA.w SprXSpeed, X : ORA.w SprYSpeed, X : BNE +
    PLB : RTL
  +
  LDA.w SprX, X : STA.b $00
  LDA.w SprXH, X : STA.b $01
  LDA.w SprY, X : STA.b $02
  LDA.w SprYH, X : STA.b $03
  JSR IceBlock_FindOverlappingSibling : BCS +
    PLB : RTL
  +
    LDA.w SprXSpeed, X : BEQ .vertical
    BMI .left
      REP #$20 : LDA.b $04 : SEC : SBC.w #$0010 : STA.b $00 : SEP #$20
      LDA.b $00 : STA.w SprX, X : LDA.b $01 : STA.w SprXH, X
      BRA .stop
    .left
      REP #$20 : LDA.b $04 : CLC : ADC.w #$0010 : STA.b $00 : SEP #$20
      LDA.b $00 : STA.w SprX, X : LDA.b $01 : STA.w SprXH, X
      BRA .stop
    .vertical
    LDA.w SprYSpeed, X : BMI .up
      REP #$20 : LDA.b $06 : SEC : SBC.w #$0010 : STA.b $02 : SEP #$20
      LDA.b $02 : STA.w SprY, X : LDA.b $03 : STA.w SprYH, X
      BRA .stop
    .up
      REP #$20 : LDA.b $06 : CLC : ADC.w #$0010 : STA.b $02 : SEP #$20
      LDA.b $02 : STA.w SprY, X : LDA.b $03 : STA.w SprYH, X
  .stop
    STZ.w SprXSpeed, X : STZ.w SprYSpeed, X
    STZ.w SprXRound, X : STZ.w SprYRound, X
    STZ.w SprMiscA, X : STZ.w SprTimerA, X
    JSL Sprite_Get_16_bit_Coords
    LDA.b #$0B : JSL SpriteSFX_QueueSFX2WithPan
  PLB
  RTL
}

; Cross-floor drop (D5 B1 $00CE -> B2 $00AF) using persistent RMFLG0CE bit $1000.
; Keeps room $00CE active unconditionally across feature profiles so dropping
; the NE B1 ice block into a $20 pit removes it from B1 and reveals the
; subtype-1 sibling in B2 $00AF.
IceBlock_CrossFloorPrep_Long:
{
  PHB
  LDA.b #$00 : PHA : PLB
  STZ.w SprMiscB, X
  STZ.w SprTimerC, X
  LDA.b $A1 : BNE .done
  LDA.b $A0
  CMP.b #$CE : BEQ .room_ce
  CMP.b #$AF : BNE .done
    ; In $00AF, subtype 1 is the block dropped from $00CE above.
    LDA.w SprSubtype, X : CMP.b #$01 : BNE .done
    LDA.l RMFLG0CE+1 : AND.b #$10 : BNE .done
      STZ.w SprState, X
      BRA .done
  .room_ce
    LDA.l RMFLG0CE+1 : AND.b #$10 : BEQ .ce_active
      STZ.w SprState, X
      BRA .done
  .ce_active
    LDA.w SprDefl, X : ORA.b #$04 : STA.w SprDefl, X
  .done
  PLB
  RTL
}

; In room $00CE, temporarily allow pit collision passthrough ($08) so a sliding
; ice block moves over $20 pit edges until its center enters the pit.
IceBlock_CE_ChuteCollision_Long:
{
  PHB
  LDA.b #$00 : PHA : PLB
  LDA.b $A1 : BNE .normal
  LDA.b $A0 : CMP.b #$CE : BNE .normal
    LDA.w SprDefl, X : PHA
    ORA.b #$08 : STA.w SprDefl, X
    PHX
    JSL Sprite_CheckTileCollision
    PLX
    PLA : STA.w SprDefl, X
    PLB
    RTL
  .normal
  PHX
  JSL Sprite_CheckTileCollision
  PLX
  PLB
  RTL
}

; Handles falling into $20 pit tiles in $00CE. Returns C=1 while falling or on drop.
IceBlock_CE_PitDrop_Long:
{
  PHB
  LDA.b #$00 : PHA : PLB
  LDA.b $A1 : BNE .not_ce
  LDA.b $A0 : CMP.b #$CE : BNE .not_ce
  LDA.w SprState, X : BEQ .not_ce
  LDA.w SprMiscB, X : BNE .falling
    LDA.w SprY, X : CLC : ADC.b #$08 : STA.b $00
    LDA.w SprYH, X : ADC.b #$00 : STA.b $01
    LDA.w SprX, X : CLC : ADC.b #$08 : STA.b $02
    LDA.w SprXH, X : ADC.b #$00 : STA.b $03
    PHX
    LDA.w SprFloor, X
    JSL Sprite_GetTileAttr
    PLX
    LDA.w $0FA5 : CMP.b #$20 : BEQ .start_fall
  .not_ce
    CLC
    PLB
    RTL
  .start_fall
    LDA.b #$01 : STA.w SprMiscB, X
    LDA.b #$10 : STA.w SprTimerC, X
    STZ.w SprXSpeed, X : STZ.w SprYSpeed, X
    STZ.w SprXRound, X : STZ.w SprYRound, X
    STZ.w SprMiscA, X
    LDA.w SprTimerA, X : BEQ .no_link_unlock
      STZ.w SprTimerA, X
      JSL IceBlock_AnyOtherPushed_Long : BCS .no_link_unlock
        STZ.b $48
        STZ.b LinkSpeedTbl
  .no_link_unlock
    PHX
    LDA.b #$20 : JSL SpriteSFX_QueueSFX2WithPan
    PLX
    SEC
    PLB
    RTL
  .falling
    LDA.w SprTimerC, X : BNE .waiting
      LDA.w $0401 : ORA.b #$10 : STA.w $0401
      LDA.l RMFLG0CE+1 : ORA.b #$10 : STA.l RMFLG0CE+1
      PHX
      JSL Sprite_SpawnPoofGarnish
      LDA.b #$1B : JSL SpriteSFX_QueueSFX3WithPan
      PLX
      STZ.w SprState, X
      STZ.w SprMiscB, X
  .waiting
    SEC
    PLB
    RTL
}

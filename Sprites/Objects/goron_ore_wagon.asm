; Ore wagon cargo draw + Goron rubble helpers (moved out of Masks/goron_mask.asm
; Bank $7B tail, which had no room left after the Dodongo strike path).
; Included in the Bank $6C ExtraMasks slice (Masks/extra_masks.asm), after
; minecart.asm and dungeon_web.asm define !OreWagonTrack and !GoronRubbleEnabled.
; Bank-agnostic: entered with the caller's DBR; the barrier sets DBR=$00 itself.
if defined("OreWagonTrack")

; Draw cargo above the rim, plus the removable stone at the east wheel.
; Entry from the cart with its original DBR (low WRAM mirror).
Goron_DrawOreWagon:
{
  JSL Sprite_PrepOamCoord
  LDA.b #$08 : JSL OAM_AllocateFromRegionC
  LDY.b #$00
  REP #$20
  LDA.b $00 : SEC : SBC.w #$0005 : STA.b $04
  LDA.b $02 : SEC : SBC.w #$0013 : STA.b $06
  SEP #$20
  LDA.b #$02 : JSR Goron_DrawStone
  LDA.b $A0 : CMP.b #$99 : BNE .done
  LDA.w $0403 : BIT.b #(GoronOreExpressFlag>>8) : BNE .done
  LDA.w SprMiscG,X : BNE .done
if defined("GoronRubbleEnabled")
  JSR Goron_FindBerthRubble : BCS .done
endif
  REP #$20
  LDA.b $00 : CLC : ADC.w #$000D : STA.b $04
  LDA.b $02 : CLC : ADC.w #$0006 : STA.b $06
  SEP #$20
  LDY.b #$04
  LDA.b #$00 : JSR Goron_DrawStone
.done
  RTL
}

; One rock using scenery CHR. A = OAM size, Y = byte offset, $04/$06 = screen X/Y.
Goron_DrawStone:
{
  STA.b $08
  LDA.b $04 : STA ($90),Y : INY
  REP #$20
  LDA.b $06 : CLC : ADC.w #$0010 : CMP.w #$0100
  SEP #$20
  LDA.b $06 : BCC + : LDA.b #$F0 : +
  STA ($90),Y : INY
  ; LASTSPRSET1 caches the relative sheet currently loaded in OBJ slot 1.
  ; Elsewhere the common dungeon sheet provides a smaller pile of rock chips.
  LDA.l $7EC2FD : CMP.b #$0F : BNE .chips
  LDA.b #$46 : STA ($90),Y : INY
  LDA.b #$3D : BRA .property ; cart sheet, SP-6 stone ramp (5,2,3,4)
.chips
  LDA.b #$4E : STA ($90),Y : INY
  LDA.b #$30
.property
  STA ($90),Y
  TYA : LSR #2 : TAY
  LDA.b $05 : AND.b #$01
  ORA.b $08
  STA ($92),Y
  RTS
}

if defined("GoronRubbleEnabled")
incsrc "Sprites/Objects/goron_rubble.asm"

; Long entries for the Bank $7B Goron mask (Goron_StrikeOreWagon / hit scan).
; Same register contract as the near routines; carry is preserved by RTL.
Goron_StrikeRubble_Long:
  JSR Goron_StrikeRubble
  RTL

Goron_FindBerthRubble_Long:
  JSR Goron_FindBerthRubble
  RTL
endif
endif

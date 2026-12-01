; Hot Floor (underworld tile type $DE)
;
; Hurts Link like spike floor, except:
;   - Garo Master form ($02B2 == $08, Masks/all_masks.asm mask list)
;   - Goron Link form ($02B2 == $0B, Masks/goron_mask.asm)
;   - airborne: feather / cape hop ($5D == $02)
;   - Deku hover ($5D == $0A, set by PrepareQuakeSpell in Masks/mask_routines.asm)
;   - riding a minecart ($35, !LinkInCart in Sprites/Objects/minecart.asm)
; Masks and Sprites are included after Dungeons, so raw addresses are used.
;
; Allocation: fixed bank $07 tail $07FFD4-$07FFFF (strictly past SkyElev
; Bank $07 bridges at $07FFC0-$07FFD3; Items/ocarina.asm stays <= $07FFA0).
; Placing HotFloor at $07FFA0 (35 B -> $07FFC2) caused SkyElev_Bank07Bridges
; at $07FFC0 to overwrite .safe (REP #$20 : RTS), crashing any cart/Goron/
; Garo/airborne contact with $DE hot floor into an infinite loop.

pushpc

; Underworld tile behavior vector for type $DE (vanilla TileBehavior_Nothing).
org $07D7D8+($DE*2) ; @hook module=Dungeons name=HotFloor_Vector kind=data
  dw TileBehavior_HotFloor

; Sprite tile class: $00 = sprites walk on hot floor (was $01, wall).
org $1DF6CF+$DE ; @hook module=Dungeons name=HotFloor_SpriteClass kind=data
  db $00

org $07FFD4 ; @hook module=Dungeons name=TileBehavior_HotFloor kind=code protected_size=35
; Entered from TileDetection_Execute_underworld with 16-bit A and X/Y.
TileBehavior_HotFloor:
{
  SEP #$20
  LDA.w $02B2 : CMP.b #$08 : BEQ .safe ; Garo Master form
                CMP.b #$0B : BEQ .safe ; Goron Link form
  LDA.b $5D   : CMP.b #$02 : BEQ .safe ; feather / cape hop
                CMP.b #$0A : BEQ .safe ; Deku hover
  LDA.b $35   : BNE .safe              ; minecart rider
  REP #$20
  JMP $DDCA                            ; TileBehavior_SpikeFloor

  .safe
  REP #$20
  RTS
}
assert pc() <= $080000, "HotFloor overflows bank $07"

pullpc

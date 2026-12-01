; ==========================================================
; Special Warp room tag
; Written by Jared_Brian_
; 11-19-2022
;
; Makes it so that what room the player will warp to when
; falling in a hole or using a warp pad will change
; depending on the player's position in the room. This uses
; the 4 "stairs" properties in the room header.

org $01CC1C : JML WarpTag ; @hook module=Dungeons name=WarpTag kind=jml target=WarpTag

WarpTag_Return = $01CC5A

org ObjectHandler_CodeResume ; @manifest-org-bank=$2C
WarpTag:
{
  PHX

  ; Get a value 0-3 that represents where we are in the room
  ; -----------
  ; | 0  | 1  |
  ; |    |    |
  ; -----------
  ; | 2  | 3  |
  ; |    |    |
  ; -----------
  ; D1 $3A west arm always uses slot 0 (Sprites/Objects/stretch_mushroom.asm)
  JSL D1Warp_Quadrant : TAX
  LDA $7EC001, X : STA $7EC000

  PLX
  JML WarpTag_Return
}
print  "End of together_warp_tag.asm      ", pc
; custom_tag.asm continues the bank $2C cursor from here.
TogetherWarp_CodeResume = pc()


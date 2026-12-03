; Bank $32. Only fire and ice enter this initializer. Keep the other $CE
; properties, including the main witch's native boss-death dispatch.
Twinrova_InitPrismHealth:
  STA.w SprHealth, Y
  LDA.w SprTileDie, Y : AND.b #$FD : STA.w SprTileDie, Y
  RTS

; Native damage resolves before the active sprite AI. A lethal prism hit
; enters state $06 and calls the sprite again from SpriteModule_Die.
; Its shatter must run here, before Sprite_CheckActive rejects state $06.
Twinrova_Dispatch:
  LDA.l $7E0DD0, X : CMP.b #$06 : BNE .normal
  LDA.l $7E0E30, X : CMP.b #$02 : BCC .normal
  CMP.b #$04 : BCS .normal
  LDA.l $7E0DD0 : CMP.b #$09 : BNE .normal
  LDA.l $7E0E20 : CMP.b #Sprite_Twinrova : BNE .normal
  PHB : PHK : PLB
  JSR Twinrova_SubSprite_Main_shattered
  PLB
  RTL
.normal
  JML Sprite_Twinrova_Long

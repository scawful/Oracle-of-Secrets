; M/X=8, DBR=$30, X=sprite slot. A = 0 for the sword tip, 1 for the middle of
; the blade. Keeps X/Y and processor widths. $0FAB=$80 is vanilla's invalid sentinel.
Sprite_Darknut_WeaponHitbox:
{
  PHY
  STA.b $00
  LDA.w SprAction, X : AND.b #$03 : ASL A : ORA.b $00 : TAY
  LDA.w DarknutWeaponBoxX, Y : STA.w $0FAB
  LDA.w DarknutWeaponBoxY, Y : STA.w $0FAA
  PLY
  RTL
}

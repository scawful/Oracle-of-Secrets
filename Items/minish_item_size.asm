; Minish can carry small items. Gate bulky equipment by logical menu cell:
; the Lens and Beetle share a vanilla action with rods, and the Slingshot
; shares its cell with an upgraded Bow. Ownership is checked by the caller.
; M8 near helper; preserves A, X, Y, DBR.
ItemBindings_IsMinishAllowed:
{
  CMP.b #$01 : BNE .lookup
if defined("SLINGSHOT_BOW_FLAGS_DEFINED")
    JSL Slingshot_IsActiveLong
    RTS
else
    CLC : RTS
endif
.lookup
  CMP.b #(.size_end-.carryable) : BCS .invalid
  PHX
  PHA : TAX : LDA.l .carryable, X : CMP.b #$01 : PLA : PLX : RTS
.invalid
  CLC : RTS
.carryable
  db $00,$00,$01,$00,$00,$01,$01 ; none, Bow tier, Boomerang, Hookshot, carried Bomb, Powder, Bottle
  db $00,$01,$00,$00,$01,$01     ; Hammer, Lamp, Fire/Ice Rod, Mirror, Bottle
  db $01,$01,$00,$00,$01,$01     ; Ocarina, Book, Somaria, Fishing Rod, Feather, Bottle
  db $00,$00,$00,$00,$00,$01     ; R-bound masks, Bottle
  db $00,$00,$00,$01,$00,$00     ; Portal Rod, Goldstar, Byrna, Bombchu, Gust Jar, R-bound Garo
  db $01,$00,$01,$01             ; Clockwork Beetle, Switch Hook, Lens, Tempest Harp
.size_end
  assert .size_end-.carryable == ItemBindings_Owner_End-ItemBindings_Owner
}

; Long wrapper for Bank $54 / $66 / $3A callers: any M/X, A low = logical item ID, C=1 allowed.
; Switches M/X=8 internally; preserves full A, DBR, and caller widths except C.
ItemBindings_IsMinishAllowed_Long:
{
  PHP : REP #$10 : PHX : PHY : SEP #$30
  JSR ItemBindings_IsMinishAllowed : BCC .no
  REP #$10 : PLY : PLX : PLP : SEC : RTL
.no
  REP #$10 : PLY : PLX : PLP : CLC : RTL
}

; ==============================================================================
; Core/Generated/npc_roster_tables.asm
; GENERATED FILE — DO NOT EDIT DIRECTLY.
; Source: Data/npcs/npc_roster.json via Scripts/Generate/gen_npc_roster.py
; ==============================================================================

WaywardRoster_MaxSubtype = $14
WaywardRoster_TradeNone  = $FF

; Subtype fallback equates for newly added roster actors
if not(defined("Sub_Wayward_MilkCart"))
  !Sub_Wayward_MilkCart = $00
endif
if not(defined("Sub_Wayward_MalonMarket"))
  !Sub_Wayward_MalonMarket = $01
endif
if not(defined("Sub_Wayward_PackPeddler"))
  !Sub_Wayward_PackPeddler = $02
endif
if not(defined("Sub_Wayward_Postman"))
  !Sub_Wayward_Postman = $03
endif
if not(defined("Sub_Wayward_Carpenter"))
  !Sub_Wayward_Carpenter = $04
endif
if not(defined("Sub_Wayward_Anju"))
  !Sub_Wayward_Anju = $06
endif
if not(defined("Sub_Wayward_SweetGranny"))
  !Sub_Wayward_SweetGranny = $0B
endif
if not(defined("Sub_Wayward_WiseElder"))
  !Sub_Wayward_WiseElder = $0F
endif
if not(defined("Sub_Wayward_Talon"))
  !Sub_Wayward_Talon = $10
endif
if not(defined("Sub_Wayward_McElder"))
  !Sub_Wayward_McElder = $11
endif
if not(defined("Sub_Wayward_RanchHand"))
  !Sub_Wayward_RanchHand = $12
endif
if not(defined("Sub_Wayward_MalonDriver"))
  !Sub_Wayward_MalonDriver = $13
endif

macro WaywardRoster_EmitBank6BTables()
WaywardRoster_PackLut:
  db $00, $00, $01, $01, $01, $01, $02, $01, $01, $01, $01, $02, $01, $01, $01, $01, $02, $02, $03, $05
assert pc()-WaywardRoster_PackLut == WaywardRoster_MaxSubtype

WaywardRoster_OamCountLut:
  db $0A, $05, $08, $05, $05, $05, $05, $05, $05, $05, $05, $05, $05, $05, $05, $05, $08, $05, $05, $07
assert pc()-WaywardRoster_OamCountLut == WaywardRoster_MaxSubtype

; Solid body half-width beyond the 16 px barrier box: (size_px w - 16) / 2, max 16
WaywardRoster_BodyHalfLut:
  db $10, $00, $08, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $04, $00, $00, $10
assert pc()-WaywardRoster_BodyHalfLut == WaywardRoster_MaxSubtype

WaywardRoster_TradeReqLut:
  db $FF, $FF, $FF, $FF, $FF, $FF, $FF, $FF, $FF, $FF, $FF, $FF, $FF, $FF, $FF, $FF, $01, $02, $FF, $FF
assert pc()-WaywardRoster_TradeReqLut == WaywardRoster_MaxSubtype

WaywardRoster_TradeGiveLut:
  db $FF, $FF, $FF, $FF, $FF, $FF, $FF, $FF, $FF, $FF, $FF, $FF, $FF, $FF, $FF, $FF, $02, $03, $FF, $FF
assert pc()-WaywardRoster_TradeGiveLut == WaywardRoster_MaxSubtype

; 8-byte stride (4 x 16-bit msg IDs: pre, offer, thanks, post)
WaywardRoster_TradeMsgTable:
  dw $0019, $0019, $0019, $0019 ; $00 milk_cart
  dw $0187, $0187, $0187, $0187 ; $01 malon_market
  dw $01B0, $0187, $0188, $0189 ; $02 pack_peddler
  dw $00AD, $001B, $0188, $0019 ; $03 postman
  dw $00AD, $00AD, $0019, $0019 ; $04 carpenter
  dw $0019, $0019, $0019, $0019 ; $05 unassigned $05
  dw $00AD, $00AD, $0019, $0019 ; $06 anju
  dw $0019, $0019, $0019, $0019 ; $07 unassigned $07
  dw $0019, $0019, $0019, $0019 ; $08 unassigned $08
  dw $0019, $0019, $0019, $0019 ; $09 unassigned $09
  dw $0019, $0019, $0019, $0019 ; $0A unassigned $0A
  dw $0188, $0188, $0019, $0019 ; $0B sweet_granny
  dw $0019, $0019, $0019, $0019 ; $0C unassigned $0C
  dw $0019, $0019, $0019, $0019 ; $0D unassigned $0D
  dw $0019, $0019, $0019, $0019 ; $0E unassigned $0E
  dw $0019, $0019, $0019, $0019 ; $0F wise_elder
  dw $025C, $00AD, $0188, $025C ; $10 talon
  dw $0019, $00AD, $0188, $0019 ; $11 mc_elder
  dw $025B, $025B, $025B, $025B ; $12 ranch_hand
  dw $0187, $0187, $0187, $0187 ; $13 malon_driver
assert pc()-WaywardRoster_TradeMsgTable == (WaywardRoster_MaxSubtype*8)
endmacro

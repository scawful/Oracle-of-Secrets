; Functional Equipment: slots 0-5 legacy masks, 6-11 legacy rings, 12-17 songs,
; 18-23 supplies, 24 story blade, 25 heavy sword, 26-28 green/blue/red tunic
; (GEAR band, row 0), 29-31 Row-3 Masks (Stalfos, Frog, Fierce Deity), 32-34
; Row-3 Rings (Mana, Charge, Whisp). 35 slots ($23).
; Bands, top to bottom: GEAR (swords left, owned tunics right), 3x3 MASKS | 3x3 RINGS.
; No group labels; one empty tile row between bands holds the full cursor box.
; Songs live on the Quest page with the four-page menu; supplies are hidden
; (scawful 2026-11-18: supplies move to the Map page).
; $020B is only the cursor; BoundMask, RingSlot1 and CurrentSong are selections.
; No preview fixture or ownership spoof controls availability. DBR = $2D.
; A build may predefine MENU_EQUIPMENT_SUPPLIES_VISIBLE = 1 to show supplies
; again in band 3 (old position, under the rings).
if not(defined("MENU_EQUIPMENT_SUPPLIES_VISIBLE"))
  !MENU_EQUIPMENT_SUPPLIES_VISIBLE = 0
endif
; Two-slot swords: Sword ($7EF359) is the equipped combat/graphics level.
; Sword-slot logic, names and placeholders live in menu_sword_slots.asm
; (Items bank $2B; Menu banks $2D/$2E are full).

Menu_Equipment_Init:
{
  SEP #$30
  JSL SwordSlots_Sync
  JSL UpdateFluteSong_Long
  STZ.w $0207
  JSL MenuFlow_EquipRestore : BCS .done ; D-pad cross or remembered slot
  LDA.l BoundMask : BEQ .first
  CMP.b #$07 : BCC .bound_legacy
  CMP.b #$0A : BCS .first
  CLC : ADC.b #$16                      ; BoundMask 7..9 -> slots 29..31 ($1D..$1F)
  BRA .check_bound
.bound_legacy
  DEC                                   ; BoundMask 1..6 -> slots 0..5
.check_bound
  STA.w $020B
  JSR Menu_Equipment_Owned : BNE .done
.first
  LDA.b #$00
.scan
  STA.w $020B
  JSR Menu_Equipment_Owned : BNE .done
  LDA.w $020B : INC : CMP.b #$23 : BCC .scan
  LDA.b #$FF : STA.w $020B             ; no valid owned entry has no cursor
.done
  RTS
}

; A = slot; returns the bounded icon variant, zero when unavailable.
; Keeps X/Y, 8-bit A/X/Y. Rings require appraisal; hidden supplies are unavailable.
Menu_Equipment_Owned:
{
  PHX
  CMP.b #$06 : BCS .ring
  TAX
  CPX.b #$05 : BNE .legacy_mask
  LDA.l GaroMaskOwned : CMP.b #$01 : BNE .none
  BRA .done
.legacy_mask
  LDA.w .mask_address,X : TAX
  LDA.l $7EF300,X : BEQ .done
  LDA.b #$01 : BRA .done
.ring
  CMP.b #$0C : BCS .song
  SEC : SBC.b #$06 : TAX
  LDA.w Menu_Page3_RingBits,X : AND.l MAGICRINGS : BEQ .done
  TXA : INC #2 : BRA .done
.song
  CMP.b #$12 : BCS .supplies
  BRA .none                          ; songs live on the Quest page
  INC : BRA .done                    ; colored note variants 2-7
.supplies
  CMP.b #$18 : BCS .sword
if !MENU_EQUIPMENT_SUPPLIES_VISIBLE == 1
  LDA.b #$01 : BRA .done             ; count never indexes the one-variant icon
else
  BRA .none
endif
.sword
  CMP.b #$1D : BCS .ext_slot
  JSL SwordSlots_Variant : BRA .done
.ext_slot
if defined("EXTRA_MASKS_DEFINED")
  CMP.b #$23 : BCS .none
  JSL EquipExt_Owned|$800000 : BRA .done
else
  BRA .none
endif
.none
  LDA.b #$00
.done
  PLX
  ORA.b #$00                         ; PLX must not determine caller's Z
  RTS
.mask_address
  db $49,$47,$58,$48,$52,$AF
}

; A = valid supply slot 18-23; returns its byte quantity. Keeps X/Y, M/X=8.
Menu_Equipment_SupplyCount:
{
  PHX
  SEC : SBC.b #$12 : TAX
  LDA.w Menu_Equipment_CountLow,X : TAX
  LDA.l $7EF300,X
  PLX
  ORA.b #$00                         ; report count's Z, not restored X's Z
  RTS
}

; Horizontal movement steps through the 3 visual rows of E2 (Gear 5 slots,
; Mid 3 Masks + 3 Rings = 6 slots, Bot 3 Masks + 3 Rings = 6 slots), skipping
; unowned entries and turning the page at the row edge.
; Vertical movement finds the nearest owned column in the next nonempty row.
Menu_Equipment_Move:
{
  SEP #$30
  LDA.w $020B : CMP.b #$23 : BCC .valid
  LDA.b $F4 : AND.b #$03 : BNE .turn
  JMP Menu_Equipment_Init
.valid
  LDA.b $F4 : AND.b #$0F : BNE +
  RTS
+
  STA.b $04
  LDX.w $020B
  LDA.w Menu_Equipment_Rows,X : STA.b $05 ; visual row 0..3
  LDA.b $04 : AND.b #$03 : BEQ .vertical
  ; Locate current slot in Menu_Equipment_VisualOrder (0..22)
  LDX.b $05
  LDA.w .starts,X : TAY
  LDA.w .ends,X : STA.b $09
.find_cur
  LDA.w Menu_Equipment_VisualOrder,Y : CMP.w $020B : BEQ .horizontal
  INY : CPY.b $09 : BCC .find_cur
  BRA .turn
.horizontal
  LDA.b $04 : AND.b #$01 : BEQ .left
  INY : CPY.b $09 : BCS .turn
  BRA .candidate
.left
  TYA : CMP.w .starts,X : BEQ .turn
  DEY
.candidate
  LDA.w Menu_Equipment_VisualOrder,Y : STA.b $02
  JSR Menu_Equipment_Owned : BEQ .horizontal ; Owned keeps X/Y
  BRA .accept
.turn
  LDA.b $F4 : AND.b #$01 : BNE .right
  LDA.b #$FF
.right
  JMP Menu_Page3_Turn
.vertical
  LDA.w Menu_Equipment_Columns,X : STA.b $06
  LDA.b #$03 : STA.b $07              ; inspect other three visual rows
.next_row
  LDA.b $04 : AND.b #$04 : BEQ .up
  LDA.b $05 : INC : CMP.b #$04 : BCC .row
  LDA.b #$00 : BRA .row
.up
  LDA.b $05 : DEC : BPL .row
  LDA.b #$03
.row
  STA.b $05 : TAX
  LDA.b #$FF : STA.b $08 : STA.b $02
  LDA.w .starts,X : TAY
  LDA.w .ends,X : STA.b $09
.scan_row
  LDA.w Menu_Equipment_VisualOrder,Y : JSR Menu_Equipment_Owned : BEQ .next_cell
  LDA.w Menu_Equipment_VisualOrder,Y : TAX
  LDA.w Menu_Equipment_Columns,X : SEC : SBC.b $06 : BCS .distance
  EOR.b #$FF : INC
.distance
  CMP.b $08 : BCS .next_cell
  STA.b $08 : STX.b $02
.next_cell
  INY : CPY.b $09 : BCC .scan_row
  LDA.b $02 : CMP.b #$FF : BNE .accept
  DEC.b $07 : BNE .next_row
  RTS
.accept
  LDA.b $02 : STA.w $020B
  STZ.w $0207
  LDA.b #$20 : STA.w $012F
.done
  RTS
.starts
  db 0,5,11,17
.ends
  db 5,11,17,23
}
; Visual left-to-right slot order per 3x3 E2 row:
;   Row 0 (Gear):  Story(24), Heavy(25), Green(26), Blue(27), Red(28)
;   Row 1 (Top):   Deku(0), Zora(1), Wolf(2) | Power(6), Armor(7), Heart(8)
;   Row 2 (Mid):   Bunny(3), Stone(4), Garo(5) | Light(9), Blast(10), Steadfast(11)
;   Row 3 (Bot):   Stalfos(29), Frog(30), FierceDeity(31) | Mana(32), Charge(33), Whisp(34)
Menu_Equipment_VisualOrder:
  db 24,25,26,27,28
  db 0,1,2,6,7,8
  db 3,4,5,9,10,11
  db 29,30,31,32,33,34
; Visual row (0=Gear, 1=Top, 2=Mid, 3=Bot) per logical slot 0..34.
Menu_Equipment_Rows:
  db 1,1,1,2,2,2, 1,1,1,2,2,2, 2,2,2,2,2,2, 2,2,2,2,2,2, 0,0,0,0,0
  db 3,3,3, 3,3,3
; Absolute tile column of each icon (menu_offset column + 4), for vertical moves.
Menu_Equipment_Columns:
  db 6,9,12,6,9,12, 18,21,24,18,21,24, 6,9,12,18,21,24, 6,9,12,18,21,24, 7,11,17,20,23
  db 6,9,12, 18,21,24

Menu_Equipment_Select:
{
  BIT.b $F6 : BMI .pressed
  LDA.b $F4 : BIT.b #$40 : BEQ .done
.pressed
  LDA.w $020B : JSR Menu_Equipment_Owned : BEQ .error
  LDA.w $020B : CMP.b #$1D : BCS .ext_select
  CMP.b #$18 : BCS .sword
  CMP.b #$06 : BCS .ring
  INC : STA.l BoundMask               ; binding does not transform
  BRA .sound
.ring
  CMP.b #$0C : BCS .song
  SEC : SBC.b #$04                    ; slots 6-11 -> ring IDs 2-7
  JMP Menu_Page3_ToggleRing
.song
  CMP.b #$12 : BCS .supplies
  SEC : SBC.b #$0B : STA.w CurrentSong
  STA.l SavedOcarinaSong              ; survives save/reload ($030F does not)
  LDA.b #$0D : STA.w $0202            ; normal Y item, independent of mask
.sound
  LDA.b #$20 : STA.w $012F
  LDA.b #$20 : STA.w $0207
.done
  RTS
.supplies
  LDA.b $F6 : BIT.b #$80 : BEQ .done ; Y may select above, but never consumes
  LDA.w $020B : PHA
  SEC : SBC.b #$12 : STA.w $020B     ; existing handlers use indices 0-5
  JSR MagicBag_ConsumeItem
  SEP #$30
  PLA : STA.w $020B                  ; restore Equipment's cursor after use
  RTS
.error
  LDA.b #$3C : STA.w $012E
  RTS
.sword                               ; Owned already refused the smith-held $FF
  JSL SwordSlots_Select : BRA .sound
.ext_select
  CMP.b #$20 : BCS .ext_ring
  SEC : SBC.b #$16 : STA.l BoundMask  ; slots 29..31 ($1D..$1F) -> BoundMask 7..9
  BRA .sound
.ext_ring
  SEC : SBC.b #$18                    ; slots 32..34 ($20..$22) -> ring IDs $08..$0A
  JMP Menu_Page3_ToggleRing
}

Menu_Equipment_Draw:
{
  JSR Menu_DrawBackground
  REP #$30
  LDX.w #$0010
.title
  LDA.w .title_text,X : STA.w $1000+menu_offset(6,11),X
  DEX #2 : BPL .title
  ; E2 divider: horizontal wood divider at row 13, cols 6..25.
  LDX.w #$0026
  LDA.w #$217A
.hdiv
  STA.w $1000+menu_offset(13,6),X
  DEX #2 : BPL .hdiv
  SEP #$30
  JSL SwordSlots_Sync
  LDA.b #$7E : STA.b $0A              ; DrawMenuItem reads the variant from $7E
  LDY.b #$00
.icons
  CPY.b #$0C : BCC .draw_icon
  CPY.b #$1D : BCS .draw_ext_icon     ; Row-3 Extra Masks & Rings (29..34)
  CPY.b #$18 : BCS .draw_icon         ; GEAR row
  CPY.b #$12 : BCC .next_icon         ; songs live on the Quest page
if !MENU_EQUIPMENT_SUPPLIES_VISIBLE == 0
  CPY.b #$12 : BCS .next_icon         ; supplies are hidden
endif
.draw_icon
  PHY
  TYA : JSR Menu_Equipment_Owned
  STA.w MenuItemValueSpoof
  REP #$30
  TYA : AND.w #$00FF : ASL : TAX
  LDA.w Menu_Equipment_Gfx,X : TAY
  LDA.w Menu_Equipment_Pos,X : TAX
  LDA.w #MenuItemValueSpoof
  JSR DrawMenuItem
  SEP #$30
  PLY
  BRA .next_icon
.draw_ext_icon
if defined("EXTRA_MASKS_DEFINED")
  PHY
  TYA : JSR Menu_Equipment_Owned
  JSL EquipExt_DrawSlotIcon|$800000
  SEP #$30
  PLY
endif
.next_icon
  INY : CPY.b #$23 : BCC .icons

  JSR Menu_Equipment_UsePrompt

  LDA.l BoundMask : BEQ .no_mask
  CMP.b #$07 : BCC .mask_legacy_mk
  CMP.b #$0A : BCS .no_mask
  CLC : ADC.b #$16 : BRA .do_mask_mk  ; BoundMask 7..9 -> slots 29..31
.mask_legacy_mk
  DEC
.do_mask_mk
  JSR .marker
.no_mask
  LDA.l RingSlot1 : CMP.b #$02 : BCC .no_ring
  CMP.b #$08 : BCC .ring_legacy_mk
  CMP.b #$0B : BCS .no_ring
  CLC : ADC.b #$18 : BRA .do_ring_mk  ; RingSlot1 $08..$0A -> slots 32..34 ($20..$22)
.ring_legacy_mk
  CLC : ADC.b #$04                    ; RingSlot1 $02..$07 -> slots 6..11
.do_ring_mk
  JSR .marker
.no_ring
  JSL UpdateFluteSong_Long
  LDA.w CurrentSong : BEQ .no_song
  CLC : ADC.b #$0B : JSR .marker
.no_song
  JSL SwordSlots_MarkerSlot : JSR .marker                        ; Owned hides it while the smiths hold Sword
  JSL Tunic_GetWorn : CLC : ADC.b #$1A : JSR .marker               ; worn tunic 26-28
  LDA.w $020B : JSR Menu_Equipment_Owned : BEQ .no_cursor
  LDA.w $0207 : AND.b #$20 : BNE .no_cursor
  LDA.w $020B : ASL : TAX
  REP #$30
  LDA.w Menu_Equipment_Pos,X : TAX
  JSR Menu_Equipment_Cursor
.no_cursor
  SEP #$30
  JSR Menu_Equipment_Name
  RTS
.marker
  TAX
  JSR Menu_Equipment_Owned : BEQ .return
  TXA : ASL : TAX
  REP #$30
  LDA.w Menu_Equipment_Pos,X : TAX
  LDA.w #$2400 : JSR Menu_Equipment_Box
  SEP #$30
.return
  RTS
.title_text
  dw "EQUIPMENT"
}

; Only the three implemented foods advertise Use, and only with stock.
; Menu_DrawBackground clears the prompt when another cell is selected.
Menu_Equipment_UsePrompt:
{
if !MENU_EQUIPMENT_SUPPLIES_VISIBLE == 0
  RTS
endif
  LDA.w $020B : SEC : SBC.b #$12 : CMP.b #$06 : BCS .done
  CMP.b #$02 : BCC .count
  CMP.b #$04 : BNE .done
.count
  LDA.w $020B : JSR Menu_Equipment_SupplyCount : BEQ .done
  REP #$30
  LDX.w #$0008
.text
  LDA.w .prompt,X : STA.w $1000+menu_offset(21,20),X
  DEX #2 : BPL .text
  SEP #$30
.done
  RTS
.prompt
  dw "A:USE"
}

; Full 4x4 Cursor C4 box around the icon (X = DrawMenuItem offset).
; Menu_Equipment_Box: thin rounded 12-tile C4 frame (A = priority+palette bits,
; e.g. $2400 red for currently equipped sword/tunic/mask/ring).
; Menu_Equipment_Cursor: crisp Gold ($34) active C4 L-brackets on the 4 corners.
; M/X=16.
Menu_Equipment_Box:
{
  JSL Menu_C4_DrawEquipBox_Long
  RTS
}

Menu_Equipment_Cursor:
{
  JSL Menu_C4_DrawEquipCursor_Long
  RTS
}

; Footer has exactly 14 interior cells. Never overwrite its end caps.
; When hovering an owned Ring (slots 6..11), also display its concise effect
; centered on row 23 (clear of all E2 cursor boxes, which end at row 21).
Menu_Equipment_Name:
{
  LDA.w $020B : JSR Menu_Equipment_Owned : BEQ .done
  LDA.w $020B : CMP.b #$1D : BCC .legacy_name
if defined("EXTRA_MASKS_DEFINED")
  JSL EquipExt_DrawNameAndDesc|$800000
endif
  BRA .done
.legacy_name
  ASL : TAX
  CPX.b #$30 : BCC .name
  JSL SwordSlots_Name : BRA .done    ; sword/tunic names live in bank $2B
.name
  REP #$30
  LDA.w Menu_Equipment_Names,X : TAX
  LDY.w #$0000
.loop
  LDA.w $0000,X : STA.w $1692,Y
  INX #2 : INY #2 : CPY.w #$001C : BCC .loop
  SEP #$30
  LDA.w $020B : CMP.b #$06 : BCC .done
  CMP.b #$0C : BCS .check_supply
  ; Owned ring effect on row 23, cols 8..23 (16 tiles)
  SEC : SBC.b #$06
  REP #$30
  AND.w #$00FF : ASL #5 : TAX
  LDY.w #$0000
.ring_desc
  LDA.w Menu_RingDescriptions,X : STA.w $1000+menu_offset(23,8),Y
  INX #2 : INY #2 : CPY.w #$0020 : BCC .ring_desc
  BRA .done
.check_supply
  LDA.w $020B : CMP.b #$12 : BCC .done
  JSR Menu_Equipment_SupplyCount
  REP #$30
  AND.w #$00FF
  LDX.w #$06A6                       ; $1692 + 10 name cells, relative to $1000
  JSR Menu_Quest_Number3
.done
  SEP #$30
  RTS
}
; Ten name cells, three quantity cells (drawn above), one final blank.
Menu_Equipment_SupplyNames:
  dw "BANANA________"
  dw "PINEAPPLE_____"
  dw "ROCK_MEAT_____"
  dw "SEASHELL______"
  dw "HONEYCOMB_____"
  dw "DEKU_STICK____"
Menu_Equipment_CountLow:
  db $8B,$8D,$8F,$91,$93,$95
Menu_Equipment_Names:
  dw Menu_ItemNames+(18*32),Menu_ItemNames+(19*32),Menu_ItemNames+(20*32) ; asar math is left to right: keep the parentheses
  dw Menu_ItemNames+(21*32),Menu_ItemNames+(22*32),Menu_GaroLabel
  dw Menu_RingNames,Menu_RingNames+32,Menu_RingNames+64
  dw Menu_RingNames+96,Menu_RingNames+128,Menu_RingNames+160
  dw Menu_SongNames,Menu_SongNames+32,Menu_SongNames+64,Menu_SongNames+96
  dw Menu_SongNames+128,Menu_SongNames+160
  dw Menu_Equipment_SupplyNames,Menu_Equipment_SupplyNames+28,Menu_Equipment_SupplyNames+56
  dw Menu_Equipment_SupplyNames+84,Menu_Equipment_SupplyNames+112,Menu_Equipment_SupplyNames+140
Menu_Equipment_Gfx:
  dw DekuMaskGFX,ZoraMaskGFX,WolfMaskGFX,BunnyHoodGFX,StoneMaskGFX,GaroMaskGFX
  dw RingGFX,RingGFX,RingGFX,RingGFX,RingGFX,RingGFX
  dw QuarterNoteGFX,QuarterNoteGFX,QuarterNoteGFX,QuarterNoteGFX,QuarterNoteGFX,QuarterNoteGFX
  dw BananaGFX,PineappleGFX,RockMeatGFX,SeashellGFX,HoneycombGFX,DekuStickGFX
  dw SwordGFX,SwordGFX,TunicGFX,TunicGFX,TunicGFX
; E2 3x3 layout (DrawMenuItem adds +4,+4):
;   Gear (row 10): Story (10,7), Heavy (10,11) | Green (10,17), Blue (10,20), Red (10,23)
;   Masks 3x3 (rows 14, 17, 20; cols 6,9,12): Deku,Zora,Wolf / Bunny,Stone,Garo / Stalfos,Frog,FD
;   Rings 3x3 (rows 14, 17, 20; cols 18,21,24): Power,Armor,Heart / Light,Blast,Steadfast / Mana,Charge,Whisp
Menu_Equipment_Pos:
  dw menu_offset(10,2),menu_offset(10,5),menu_offset(10,8),menu_offset(13,2),menu_offset(13,5),menu_offset(13,8)
  dw menu_offset(10,14),menu_offset(10,17),menu_offset(10,20),menu_offset(13,14),menu_offset(13,17),menu_offset(13,20)
  dw menu_offset(17,2),menu_offset(17,5),menu_offset(17,8),menu_offset(17,14),menu_offset(17,17),menu_offset(17,20)
  dw menu_offset(19,2),menu_offset(19,5),menu_offset(19,8)
  dw menu_offset(19,14),menu_offset(19,17),menu_offset(19,20)
  dw menu_offset(6,3),menu_offset(6,7)                       ; story (10,7), heavy (10,11)
  dw menu_offset(6,13),menu_offset(6,16),menu_offset(6,19)   ; green (10,17), blue (10,20), red (10,23)
  dw menu_offset(16,2),menu_offset(16,5),menu_offset(16,8)   ; 29..31: Stalfos, Frog, Fierce Deity (row 20)
  dw menu_offset(16,14),menu_offset(16,17),menu_offset(16,20) ; 32..34: Mana, Charge, Whisp (row 20)
assert menu_offset(6,7) == !HEAVY_ICON_POS, "SwordSlots_MarkerSlot recolors the heavy icon at menu_offset(6,7)"

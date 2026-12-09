; Sky Tower void falls use the damage-pit rule (scawful 2026-11-11 "yes pit
; damage": one heart, back to the room entry, no floor drop; same rule as
; Glacia AF/BF and D6 $79/$97/$B8). Rooms listed in RoomsWithPitDamage never use
; their holewarp byte.
;
; RoomsWithPitDamage ($00:990C, 57 words) is scanned with a fixed LDX #$0070
; at $07:94A5. After D6 $97/$B8 (Core/patches.asm) three $0123 filler slots
; remain and Glacia AF/BF take two, so nine sky rooms cannot fit. The scan is
; retargeted to an extended copy of the table (same lookup, one shared table
; with room to grow). The 52 base rooms are asserted against the base ROM so
; a base-table edit cannot drift from this copy.

if !ENABLE_D5_GLACIA_CHUTES == 1
  !PIT_DAMAGE_EXT_WORDS = 89
else
  ; AF + BF pit-damage always shipped (DNG-01); was (65+flags). +7 Sky Tower/Wind Tribe + D1 $0009 + Garrison $0147 + LW Keep $012C + $2A $0015 + Sanctum $0000 + D5 $00BB + D9 $005C.
  !PIT_DAMAGE_EXT_WORDS = 86
endif
!PIT_DAMAGE_EXT_BYTES = (!PIT_DAMAGE_EXT_WORDS*2)

; Bind the opt-in to the five staged object streams, including headers,
; drawing order, all three layers, and doors. The checksum covers only this
; room; both the object stream and its door pointer may relocate together.
; The pot payload and sprite streams use their own vanilla loader operands.
if !ENABLE_D5_GLACIA_CHUTES == 1
macro require_glacia_bay(room,length,doors,layout,spawn,goalpot,altpot)
  !glacia_start #= read3(read3($01874C)+(<room>*3))
  !glacia_door #= read3(read3($01B6CC)+(<room>*3))
  assert (!glacia_door&$7FFFFF) == ((!glacia_start+<doors>)&$7FFFFF), "Glacia room <room> door pointer mismatch"
  !glacia_hash = 0
  !glacia_cursor #= !glacia_start
  while !glacia_cursor < !glacia_start+<length>
    !glacia_hash #= ((!glacia_hash*31)+read1(!glacia_cursor))&$03FFFFFF
    !glacia_cursor #= !glacia_cursor+1
  endwhile
  assert !glacia_hash == <layout> && read2(!glacia_cursor-2) == $FFFF, "Glacia room <room> layout mismatch"

  !glacia_sprites #= $090000|read2($09C298)
  !glacia_cursor #= ($090000|read2(!glacia_sprites+(<room>*2)))+1
  !glacia_limit #= !glacia_cursor+$C0
  !glacia_blocks = 0
  while read1(!glacia_cursor) != $FF && !glacia_cursor < !glacia_limit
    if read1(!glacia_cursor+2) == $D5
      assert read3(!glacia_cursor) == <spawn>, "Glacia room <room> ice block moved"
      !glacia_blocks #= !glacia_blocks+1
    endif
    !glacia_cursor #= !glacia_cursor+3
  endwhile
  assert !glacia_blocks == 1 && read1(!glacia_cursor) == $FF, "Glacia room <room> needs one ice block"

  !glacia_pots #= (read2($01E6C8)<<16)|read2(read3($01E6C2)+(<room>*2))
  if <goalpot> != 0
    assert read3(!glacia_pots) == <goalpot> || read3(!glacia_pots) == <altpot>, "Glacia room <room> goal pot mismatch"
    !glacia_pots #= !glacia_pots+3
  endif
  assert read2(!glacia_pots) == $FFFF, "Glacia room <room> pot layout changed"
endmacro

; room, object bytes, door offset, layout checksum, raw block, raw goal pot, post-audit trimmed pot
%require_glacia_bay($AE,200,188,$03BE3693,$D51418,$881450,$881450)
%require_glacia_bay($AF,326,314,$0369ADF6,$D5110C,$000000,$000000)
%require_glacia_bay($BF,221,215,$032F5C51,$D5100C,$880450,$0E0450)
%require_glacia_bay($CF,226,218,$0090FE5C,$D51206,$88070C,$0C070C)
%require_glacia_bay($DD,246,236,$0040FBBA,$D51617,$881970,$0C1970)
endif

pushpc
if !ENABLE_D5_GLACIA_CHUTES == 1
  org $33F860 ; @hook module=Dungeons kind=data protected_size=178 name=RoomsWithPitDamageExt
else
  org $33F860 ; @hook module=Dungeons kind=data protected_size=172 name=RoomsWithPitDamageExt
endif
for pit_byte = $33F860..($33F860+!PIT_DAMAGE_EXT_BYTES)
  assert read1(!pit_byte) == 0, "Extended pit table in bank $33 is not free"
endfor
RoomsWithPitDamage_Ext:
  ; base ROM table (oos168 $00:990C..$00:9972), order preserved
  dw $000B, $000E, $0014, $001A, $001C, $001E, $003C, $003F
  dw $0045, $0047, $0048, $0049, $0056, $0059, $005F, $0066
  dw $0067, $0069, $006E, $0071, $0073, $0074, $0075, $0076
  dw $0077, $007B, $007D, $007E, $007F, $0083, $0084, $0085
  dw $0086, $0087, $0089, $008C, $008E, $008F, $00AC, $00B1
  dw $00B4, $00B5, $00B9, $00C4, $00C6, $00C7, $00CB, $00D6
  dw $00D7, $00D8, $00DE, $010B
  ; D6 (Core/patches.asm $00997A/$00997C)
  dw $0097, $00B8
  dw $00C8  ; King Dodongo lava chamber.
  dw $0079  ; Goron Mines NE hall has walk-in pits and no room below.
  dw $0099, $00A8, $00D9, $00DA  ; Goron Mines empty shafts return Link to the entrance.
  ; One room list serves Link's room-entry recovery and the ice-block test.
if !ENABLE_D5_GLACIA_CHUTES == 1
Glacia_PitRooms:
  dw $00AE, $00AF, $00BF, $00CF, $00DD
Glacia_PitRooms_end:
else
  ; D5 Glacia AF/BF (Core/patches.asm $009976/$009978) — shipped DNG-01
  dw $00AF, $00BF
endif
  ; Sky Tower (SkyRoom_List order)
  dw $0090, $0091, $0092, $0093, $0094, $0095, $00A0, $00B0, $00A7, $00A6, $0096, $00F7, $012E, $013B, $013F
  ; Root Nexus log room $012B and vent room $012D: a fall costs a heart
  ; and Link returns to the room entry.
  dw $012B, $012D
  ; D1 Mushroom Grotto chasm room $0009: holewarp $4A drops full-size Link into
  ; $4A's sealed center Minish tunnel (hard softlock); pit damage returns to $09 entry.
  dw $0009
  ; Royal Garrison Wind-Bell Gallery ($0147): chasm fall uses Module07_14 pit recovery
  ; so GarrisonBell_ResetToAccessibleGround restores Link & Farore cleanly.
  dw $0147
  ; LW Upper Kalyxo Castle Keep ($012C): Ganondorf's crumbling arena pits deal 1 heart
  ; and respawn Link safely inside $012C at his South Shutter S6 entry tile.
  dw $012C
  ; Abyss Volcanic Cave System ($2A) East Lava Causeway $0015: 240 lava-pit cells
  ; with holewarp $00 (Beast Ganon Sanctum); pit damage returns safely to $0015 entry.
  dw $0015
  ; Sanctum $0000 (Ganondorf -> Beast): the collapse/stomp pits cost 1 heart and
  ; respawn Link in $0000, like the Keep's $012C; its holewarp ($10) would drop
  ; Link out of the finale to the Fortress shaft (finale proof 2026-12-09).
  dw $0000
  ; D5 Glacia $00BB: its pit holewarp ($0A) drops Link into D1 $000A. A fall costs
  ; a heart and returns Link to the $00BB entry (scawful 2026-12-09, act23 batch).
  dw $00BB
  ; D9 Fortress Portal Rod hall $005C: holewarp $00 dropped Link into the Sanctum
  ; arena from the rod-gate pit ring and the SW bombable floor. A fall costs one
  ; heart and respawns Link in $5C, which also refills its magic pots.
  dw $005C
RoomsWithPitDamage_Ext_end:
assert pc() <= $340000, "Extended pit-damage table overflows bank $33"
assert pc() == $33F860+!PIT_DAMAGE_EXT_BYTES, "Extended pit-damage table size mismatch; update protected_size and the LDX"
assert RoomsWithPitDamage_Ext_end-RoomsWithPitDamage_Ext == !PIT_DAMAGE_EXT_BYTES, "Extended pit-damage table extent mismatch"

; base ROM guard: each copied entry must still match $00:990C (read functions see the input ROM)
assert read2($00990C) == $000B, "Base RoomsWithPitDamage entry 0 changed; update the extended copy"
assert read2($00990E) == $000E, "Base RoomsWithPitDamage entry 1 changed; update the extended copy"
assert read2($009910) == $0014, "Base RoomsWithPitDamage entry 2 changed; update the extended copy"
assert read2($009912) == $001A, "Base RoomsWithPitDamage entry 3 changed; update the extended copy"
assert read2($009914) == $001C, "Base RoomsWithPitDamage entry 4 changed; update the extended copy"
assert read2($009916) == $001E, "Base RoomsWithPitDamage entry 5 changed; update the extended copy"
assert read2($009918) == $003C, "Base RoomsWithPitDamage entry 6 changed; update the extended copy"
assert read2($00991A) == $003F, "Base RoomsWithPitDamage entry 7 changed; update the extended copy"
assert read2($00991C) == $0045, "Base RoomsWithPitDamage entry 8 changed; update the extended copy"
assert read2($00991E) == $0047, "Base RoomsWithPitDamage entry 9 changed; update the extended copy"
assert read2($009920) == $0048, "Base RoomsWithPitDamage entry 10 changed; update the extended copy"
assert read2($009922) == $0049, "Base RoomsWithPitDamage entry 11 changed; update the extended copy"
assert read2($009924) == $0056, "Base RoomsWithPitDamage entry 12 changed; update the extended copy"
assert read2($009926) == $0059, "Base RoomsWithPitDamage entry 13 changed; update the extended copy"
assert read2($009928) == $005F, "Base RoomsWithPitDamage entry 14 changed; update the extended copy"
assert read2($00992A) == $0066, "Base RoomsWithPitDamage entry 15 changed; update the extended copy"
assert read2($00992C) == $0067, "Base RoomsWithPitDamage entry 16 changed; update the extended copy"
assert read2($00992E) == $0069, "Base RoomsWithPitDamage entry 17 changed; update the extended copy"
assert read2($009930) == $006E, "Base RoomsWithPitDamage entry 18 changed; update the extended copy"
assert read2($009932) == $0071, "Base RoomsWithPitDamage entry 19 changed; update the extended copy"
assert read2($009934) == $0073, "Base RoomsWithPitDamage entry 20 changed; update the extended copy"
assert read2($009936) == $0074, "Base RoomsWithPitDamage entry 21 changed; update the extended copy"
assert read2($009938) == $0075, "Base RoomsWithPitDamage entry 22 changed; update the extended copy"
assert read2($00993A) == $0076, "Base RoomsWithPitDamage entry 23 changed; update the extended copy"
assert read2($00993C) == $0077, "Base RoomsWithPitDamage entry 24 changed; update the extended copy"
assert read2($00993E) == $007B, "Base RoomsWithPitDamage entry 25 changed; update the extended copy"
assert read2($009940) == $007D, "Base RoomsWithPitDamage entry 26 changed; update the extended copy"
assert read2($009942) == $007E, "Base RoomsWithPitDamage entry 27 changed; update the extended copy"
assert read2($009944) == $007F, "Base RoomsWithPitDamage entry 28 changed; update the extended copy"
assert read2($009946) == $0083, "Base RoomsWithPitDamage entry 29 changed; update the extended copy"
assert read2($009948) == $0084, "Base RoomsWithPitDamage entry 30 changed; update the extended copy"
assert read2($00994A) == $0085, "Base RoomsWithPitDamage entry 31 changed; update the extended copy"
assert read2($00994C) == $0086, "Base RoomsWithPitDamage entry 32 changed; update the extended copy"
assert read2($00994E) == $0087, "Base RoomsWithPitDamage entry 33 changed; update the extended copy"
assert read2($009950) == $0089, "Base RoomsWithPitDamage entry 34 changed; update the extended copy"
assert read2($009952) == $008C, "Base RoomsWithPitDamage entry 35 changed; update the extended copy"
assert read2($009954) == $008E, "Base RoomsWithPitDamage entry 36 changed; update the extended copy"
assert read2($009956) == $008F, "Base RoomsWithPitDamage entry 37 changed; update the extended copy"
assert read2($009958) == $00AC, "Base RoomsWithPitDamage entry 38 changed; update the extended copy"
assert read2($00995A) == $00B1, "Base RoomsWithPitDamage entry 39 changed; update the extended copy"
assert read2($00995C) == $00B4, "Base RoomsWithPitDamage entry 40 changed; update the extended copy"
assert read2($00995E) == $00B5, "Base RoomsWithPitDamage entry 41 changed; update the extended copy"
assert read2($009960) == $00B9, "Base RoomsWithPitDamage entry 42 changed; update the extended copy"
assert read2($009962) == $00C4, "Base RoomsWithPitDamage entry 43 changed; update the extended copy"
assert read2($009964) == $00C6, "Base RoomsWithPitDamage entry 44 changed; update the extended copy"
assert read2($009966) == $00C7, "Base RoomsWithPitDamage entry 45 changed; update the extended copy"
assert read2($009968) == $00CB, "Base RoomsWithPitDamage entry 46 changed; update the extended copy"
assert read2($00996A) == $00D6, "Base RoomsWithPitDamage entry 47 changed; update the extended copy"
assert read2($00996C) == $00D7, "Base RoomsWithPitDamage entry 48 changed; update the extended copy"
assert read2($00996E) == $00D8, "Base RoomsWithPitDamage entry 49 changed; update the extended copy"
assert read2($009970) == $00DE, "Base RoomsWithPitDamage entry 50 changed; update the extended copy"
assert read2($009972) == $010B, "Base RoomsWithPitDamage entry 51 changed; update the extended copy"

assert read2($0794A6) == $0070, "Unexpected RoomsWithPitDamage scan length"
assert read2($0794A8) == $A0A5, "Unexpected RoomsWithPitDamage room load"
org $0794A5 ; @hook module=Dungeons name=SkyElev_PitRule kind=jml target=SkyElev_PitRule expected_m=16 expected_x=16 protected_size=5
  if !DISABLE_ITEMS == 0
    JML SkyElev_PitRule
  else
    JML D6HubGate_PitRule
  endif
  NOP
assert pc() == $0794AA
assert read4($0794AA) == $00990CDF, "Unexpected RoomsWithPitDamage scan compare"
org $0794AA : CMP.l RoomsWithPitDamage_Ext,X ; @hook module=Dungeons kind=data protected_size=4 name=PitDamageScanTable
pullpc

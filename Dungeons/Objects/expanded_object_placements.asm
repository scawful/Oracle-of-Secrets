; =============================================================================
; Expanded object placements from ASM (OOSO $F7 records outside the room streams)
; Decision: decisions.org 2026-11-30 "D1 Minish pots/roots ... ASM build step".
;
; Each room listed in ExpandedObjPlacement_Rooms gets one extra object list. It
; is drawn on the upper layer right after the room's third list, and the room-
; load collision pass stamps it as layer 0 ($7F2000). The list uses the 5-byte
; OOSO record format (see expanded_objects.asm) and ends with $FFFF.
; The base ROM room streams stay unchanged; yaze/z3ed renders do not show these.
;
; Included from expanded_objects.asm inside the Bank $73 OOSO slice.
; =============================================================================

; %ExpandedObjPlace(x, y, expanded_id, param, flags)
;   x 0..62, y 0..63 (tile8), param 0..15, flags: 1=H_FLIP 2=V_FLIP 4=BOTH_BGS 8=NO_COL
macro ExpandedObjPlace(x, y, id, param, flags)
  assert <x> >= 0 && <x> <= 62 && <y> >= 0 && <y> <= 63, "ExpandedObjPlace x/y out of range"
  db ((<x>)<<2)|(((<param>)>>2)&3), ((<y>)<<2)|((<param>)&3), $F7
  db (<id>)&$FF, (((<flags>)&$0F)<<4)|(((<id>)>>8)&$0F)
endmacro

!EOP_POT_UPRIGHT = $011
!EOP_ARCH_NS     = $013          ; param 0 north wall, 1 south wall
!EOP_ARCH_EW     = $014          ; param 0 west wall, 1 east wall
!EOP_ROOTS       = $017
!EOP_GIANT_ACORN = $01F          ; 6x5 solid (room $5B slot-5 props sheet only)
!EOP_GIANT_LEAF  = $020          ; 8x6 walkable (room $5B slot-5 props sheet only)
!EOP_GIANT_TABLE        = $021   ; 10x6 BG2_UNDERLAY (room $014D slot-5)
!EOP_GIANT_BOOK_STACK   = $022   ; 8x6 OrientedVariants (room $014D slot-6)
!EOP_GIANT_TEACUP       = $023   ; 6x6 solid (room $014D slot-6)
!EOP_GIANT_SPOOL_TABLE  = $024   ; 6x6 solid (room $014D slot-6)
!EOP_GIANT_BARREL_WALL  = $025   ; 8x6 solid (room $014D slot-5)
!EOP_GIANT_THIMBLE_POT  = $026   ; 4x4 solid (room $014D slot-6)
!EOP_GIANT_FLOOR_PLANKS = $027   ; 8x4 walkable (room $014D slot-5)
!EOP_GIANT_RAFTER_BEAM  = $028   ; 12x4 BG2_UNDERLAY (room $014D slot-5)
!EOP_H_FLIP      = $01
!EOP_NO_COL      = $08

; dw room, list address (Bank $73); $FFFF ends the table.
ExpandedObjPlacement_Rooms:
  dw $003B, ExpandedObjPlacement_Room03B
  dw $004A, ExpandedObjPlacement_Room04A
  dw $004B, ExpandedObjPlacement_Room04B
  dw $005B, ExpandedObjPlacement_Room05B
  dw $014D, ExpandedObjPlacement_Room14D
  dw $FFFF

; Mushroom Grotto (D1) v4 Minish route.
ExpandedObjPlacement_Room04A:
  ; Native Minish pot already sits at (30,48); roots fill the key alcove mouth (x51-58, rows 15-17).
  %ExpandedObjPlace(51, 15, !EOP_ROOTS, 0, 0)
  %ExpandedObjPlace(55, 15, !EOP_ROOTS, 0, 0)
  dw $FFFF

ExpandedObjPlacement_Room04B:
  ; Lamp room (NW) pot, arch through its east wall to NE (warp pair in minish_warps.asm).
  %ExpandedObjPlace(19, 15, !EOP_POT_UPRIGHT, 0, 0)
  %ExpandedObjPlace(25, 16, !EOP_ARCH_EW, 1, 0)
  %ExpandedObjPlace(37, 16, !EOP_ARCH_EW, 0, 0)
  ; NE south wall -> SE Magic Mushroom chamber (walled N8 doorway, x46-49).
  %ExpandedObjPlace(46, 26, !EOP_ARCH_NS, 1, 0)
  %ExpandedObjPlace(46, 36, !EOP_ARCH_NS, 0, 0)
  dw $FFFF

ExpandedObjPlacement_Room03B:
  ; NE: pot inside the block ring, arch in the south wall below the ring's opening -> $5B arena.
  %ExpandedObjPlace(42, 17, !EOP_POT_UPRIGHT, 0, 0)
  %ExpandedObjPlace(46, 26, !EOP_ARCH_NS, 1, 0)
  dw $FFFF

ExpandedObjPlacement_Room05B:
  ; Giant ChuChu arena (east half x32-63): Minish-scale props from the slot-5 sheet room $5B loads.
  ; Solid acorns flank the path below the shrine steps; walkable leaves lie on open grass
  ; clear of the trees, the path (x45-50) and the ChuChu's spawn (48,40).
  %ExpandedObjPlace(38, 23, !EOP_GIANT_ACORN, 0, 0)
  %ExpandedObjPlace(52, 23, !EOP_GIANT_ACORN, 0, !EOP_H_FLIP)
  %ExpandedObjPlace(37, 37, !EOP_GIANT_LEAF, 0, 0)  ; x37 = first floor column (x34-36 wall)
  %ExpandedObjPlace(51, 48, !EOP_GIANT_LEAF, 0, !EOP_H_FLIP)
  ; Arena exit cue on the bottom wall; full-size Link walks into it, so no Minish-only collision.
  %ExpandedObjPlace(46, 57, !EOP_ARCH_NS, 1, !EOP_NO_COL)
  dw $FFFF

ExpandedObjPlacement_Room14D:
  ; Canopy Minish House ($014D) Literal GBA Minish Cap Barrel House PoC layout.
  ; Fits strictly inside $014D's octagonal lw_houses_timber 4-tile wall bevels (0 wall overlap):
  ; - Main floor (10,44, 12x8) covers x=10..21, y=44..51 (leaving W x=9 & E x=22 wall bevels 100% uncovered)
  ; - N/S alcove strips (11,43 & 11,52, 10x2) cover x=11..20, y=43 & y=52..53 (leaving all 4 corner bevels uncovered!)
  ; - Centered MC rich blue swirl carpet (13,43)/(13,48) aligned directly on south doorway (15..16)
  ; - North wall: MC button shelf (10,40) + MC curtained arched window (14,40, param 0) flush on wall face
  ; - South exit: MC glowing south doorway (14,53, param 1) seated cleanly into south timber wall
  ; - Interior furniture strictly inside floor: nut bed (10,44), button plates (10,48), teacup (15,43), leaf table (17,48)
  ; - Keeps arrival (15..16,51..52) & south return warp (14..17,54..55) 100% unobstructed.
  %ExpandedObjPlace(10, 44, !EOP_GIANT_FLOOR_PLANKS, 0, 0)
  %ExpandedObjPlace(11, 43, !EOP_GIANT_FLOOR_PLANKS, 1, 0)
  %ExpandedObjPlace(11, 52, !EOP_GIANT_FLOOR_PLANKS, 1, 0)
  %ExpandedObjPlace(13, 43, !EOP_GIANT_BARREL_WALL,  0, 0)
  %ExpandedObjPlace(13, 48, !EOP_GIANT_BARREL_WALL,  0, 0)
  %ExpandedObjPlace(10, 40, !EOP_GIANT_BOOK_STACK,   0, 0)
  %ExpandedObjPlace(14, 40, !EOP_GIANT_RAFTER_BEAM,  0, 0)
  %ExpandedObjPlace(14, 53, !EOP_GIANT_RAFTER_BEAM,  1, 0)
  %ExpandedObjPlace(10, 44, !EOP_GIANT_SPOOL_TABLE,  0, 0)
  %ExpandedObjPlace(10, 48, !EOP_GIANT_THIMBLE_POT,  0, 0)
  %ExpandedObjPlace(15, 43, !EOP_GIANT_TEACUP,       0, 0)
  %ExpandedObjPlace(17, 48, !EOP_GIANT_TABLE,        0, 0)
  dw $FFFF

; Returns C set and X = table offset when room $A0 has a list. M16/X16, any DBR.
ExpandedObjPlacement_Find:
{
  LDX.w #$0000
.loop
  LDA.l ExpandedObjPlacement_Rooms,X
  CMP.w #$FFFF : BEQ .miss
  CMP.b $A0 : BEQ .hit
  INX #4
  BRA .loop
.miss
  CLC
  RTS
.hit
  SEC
  RTS
}

; Hook at $018874 (Underworld_LoadRoom): replaces JSR RoomDraw_DrawAllObjects : STZ.b $BA.
; Draws the room's third list as before, then this room's placement list with the same
; upper-layer tilemap pointers. $B7-$BA are restored before the displaced STZ.b $BA.
ExpandedObjPlacement_DrawThirdList:
{
  JSL ExpandedObj_DrawAllObjectsBridge
  PHP
  REP #$30
  PHX
  JSR ExpandedObjPlacement_Find : BCC .none
  LDA.b $B7 : PHA
  LDA.b $B9 : PHA
  LDA.l ExpandedObjPlacement_Rooms+2,X : STA.b $B7
  SEP #$20
  LDA.b #ExpandedObjPlacement_Rooms>>16 : STA.b $B9
  REP #$20
  STZ.b $BA
  JSL ExpandedObj_DrawAllObjectsBridge
  REP #$30
  PLA : STA.b $B9
  PLA : STA.b $B7
.none
  PLX
  PLP
  STZ.b $BA
  RTL
}

; Called from MinecartTrack_ApplyCollision after the room's three lists.
; Entry/exit: M16/X16, DBR=$7F, DP=$0000. Preserves $00-$0F (except $04 auto-stop bit), X, Y.
ExpandedObjPlacement_StampCollision:
{
  PHX : PHY
  LDA.b $00 : PHA : LDA.b $02 : PHA
  LDA.b $06 : PHA : LDA.b $08 : PHA
  JSR ExpandedObjPlacement_Find : BCC .done
  LDA.l ExpandedObjPlacement_Rooms+2,X : STA.b $00
  LDA.w #ExpandedObjPlacement_Rooms>>16 : STA.b $02
  LDA.w #$2000 : STA.b $06      ; layer 0 base ($7F2000)
  LDY.w #$0000
.next
  LDA.b [$00],Y
  CMP.w #$FFFF : BEQ .done
  STA.b $08                     ; [b1|b0]
  INY #3
  LDA.b [$00],Y                 ; [b4|b3]
  INY #2
  JSL ExpandedObj_StampCollisionEntry
  BRA .next
.done
  PLA : STA.b $08 : PLA : STA.b $06
  PLA : STA.b $02 : PLA : STA.b $00
  PLY : PLX
  RTL
}

; Hook at $01:8879 (Underworld_LoadRoom pushable-block scan loop, M=16, X=16).
; 1. Room $0126 (Lyra Ship Captain's Cabin) is ZScream's pushable-block graveyard
;    (62 unused entries in $7EF940). Skip the entire scan so none spawn or overflow.
; 2. Cap $042C < #$0020 (16 slots max = $05C0..$05DF) so NO room can ever overflow
;    $05C0,X into camera clamps $0600..$061A (matches Dungeons/Objects/loose_rubble.asm:6).
; Preserves caller DBR and M=16/X=16; JML preserves Z flag from CMP.b $A0 for $01:8881.
RoomLoad_CheckPushableBlock:
{
  LDA.b $A0 : CMP.w #$0126 : BEQ .skip_all
  LDA.l $7E042C : CMP.w #$0020 : BCS .skip_all
  LDX.b $BA
  LDA.l $7EF940, X
  CMP.b $A0
  JML $018881
.skip_all
  JML $01889A
}

pushpc
; JSL-able bridge to RoomDraw_DrawAllObjects in dead vanilla bytes UNREACHABLE_01B1E1.
assert read4($01B1E1) == $0007A9AA, "UNREACHABLE_01B1E1 preimage changed"
org $01B1E1 ; @hook module=Dungeons name=ExpandedObj_DrawAllObjectsBridge kind=patch protected_size=4
ExpandedObj_DrawAllObjectsBridge:
  JSR $88E4                     ; RoomDraw_DrawAllObjects
  RTL
assert pc() <= $01B1E7

; Underworld_LoadRoom third object list: JSR RoomDraw_DrawAllObjects : STZ.b $BA.
assert read3($018874) == $88E420 && read2($018877) == $BA64, "LoadRoom third-list draw moved"
org $018874 ; @hook module=Dungeons name=ExpandedObjPlacement_DrawThirdList kind=jsl target=ExpandedObjPlacement_DrawThirdList expected_m=16 expected_x=16 expected_exit_m=16 expected_exit_x=16 protected_size=5
  JSL ExpandedObjPlacement_DrawThirdList
  NOP
assert pc() == $018879

; Underworld_LoadRoom pushable-block scan: LDX.b $BA : LDA.l $7EF940,X : CMP.b $A0.
assert read2($018879) == $BAA6 && read4($01887B) == $7EF940BF && read2($01887F) == $A0C5, "LoadRoom pushable-block scan moved"
org $018879 ; @hook module=Dungeons name=RoomLoad_CheckPushableBlock kind=jml target=RoomLoad_CheckPushableBlock expected_m=16 expected_x=16 expected_exit_m=16 expected_exit_x=16 protected_size=8
  JML RoomLoad_CheckPushableBlock
  NOP #4
assert pc() == $018881
pullpc

; =========================================================
; Sky room sky layer (open-air Sky Tower rooms; see SkyRoom_List below)
;
; The room header selects layer type 1 (editor-owned, private input), which
; puts BG1 on the subscreen. CGADSUB stays $20 (add on the backdrop only), so
; a pit pixel = backdrop $0000 + subscreen BG1 pixel. BG2 pits are char $1E9
; (all colour 0); their collision ($20) is untouched.
;
; After Underworld_LoadRoom has drawn the BG2 buffer ($7E2000), this fills the
; BG1 buffer ($7E4000): under each BG2 $1E9 cell, pit-lip cell ($1DB-$1DF,
; palette and flip bits ignored), sky-crack cell, and open-sky pipe corner
; ($180-$1A7) a sky word from a 32x32 lattice (World-3 sheet EB in slot 4,
; palette 7 colours 1-3); floor-seated pipe corners copy the adjacent even-
; parity floor tile so rounded pipe mouths sit seamlessly on stone floors;
; every other cell gets the blank $01E9. The fill runs before any tilemap
; upload in every caller.
;
; Layer type 1 (the open-room header value) leaves BG1 on the subscreen but
; Underworld_HandleCamera does not copy BG2 scroll onto BG1 ($02BB66 skips
; types 1 and 5). Door scrolls only rewrite the axis that is moving, so the
; other axis stays at the old parallax offset. Open rooms promote the RAM
; copy of $0414 from 1 to 6 (subscreen on, and the camera takes
; UnderworldSyncBG1and2Scroll). The header byte is not written.
;
; Every open room and every enclosed D8 room ($8C $96 $A6 $9B-$9D) also
; re-applies CGWSEL/CGADSUB and TM/TS from that layer value. Entrance $29 is
; the only vanilla path that does this; stairs, pits and door loads keep the
; previous room's registers.
;
; Scope: rooms $93-$95, $A0, $A7, $A6, $96, $B0 (open) and $8C, $90-$92,
; $9B-$9D (enclosed).
; World-3 sheet EB rides Sky secondary group 0A slot 4 (preserving all 13 used
; Sheet $0E tiles + 25 BG1 clouds); World-3 sheet ED rides slot 6 (preserving
; $1B $28-$3F + vanilla Sheet $16 golden pipes -> Q-OOS-03 coexistence). The
; sky colours use global palette14 row 7 entries 1-3 ($1BE1A2); row 6 is
; retained for chests and common objects. Existing row 7 room graphics use
; entries 13-14, outside the sky entries.
; =========================================================


; Colour defines + SkyRoom_Clouds + Q-OOS-03 pipe-backing helper.
; Lives in the free tail of bank $33 (after Moosh, $33F073) so bank $2C/$2B
; layouts stay 100% invariant (0 B Bank $2B delta).
pushpc
org $33F400 ; @hook module=Dungeons kind=data protected_size=1110 name=SkyRoomClouds
assert read4($33F400) == 0 && read4($33F800) == 0, "Sky cloud table slot in bank $33 is not free"
incsrc "Dungeons/sky_room_sky_data.asm"
assert pc() <= $33F860, "Sky cloud table collided with RoomsWithPitDamageExt ($33F860)"

; Q-OOS-03 pipe-backing helper in Bank $33 free tail past RoomsWithPitDamageExt ($33F860..$33F8F4).
org $33F980 ; @hook module=Dungeons kind=code protected_size=192 name=SkyRoomPipeBacking
assert read4($33F980) == 0 && read4($33FA00) == 0, "SkyRoomPipeBacking slot in bank $33 is not free"

; A = BG2 char ($0000..$03FF), Y = BG2 byte offset ($0000..$1FFE), DBR = $7E, M=16, X=16.
; If char is a Slot-6 pipe ($0180..$01A7), returns BG1 backing word ($1D00 over open sky,
; adjacent even-parity floor word when seated on floor, fallback $01E9). Else returns $01E9.
; Preserves Y.
SkyRoom_BlankOrPipe:
{
  CMP.w #$0180 : BCC .plain_blank
  CMP.w #$01A8 : BCS .plain_blank

  ; Step A: immediate cardinal neighbors (-$80, +$80, -2, +2) -> if sky, return $1D00
  LDX.w #$0000
  .card_loop
    TYA : CLC : ADC.l SkyRoom_PipeCardDeltas,X
    CMP.w #$2000 : BCS .card_next
    PHX : TAX
    LDA.w $2000,X : JSR SkyRoom_IsSkyWord
    PLX : BCS .ret_sky
  .card_next
    INX #2 : CPX.w #$0008 : BCC .card_loop

  ; Step B: 2-tile even-parity neighbors (-4, +4, -$100, +$100) -> first non-pipe word
  LDX.w #$0000
  .par_loop
    TYA : CLC : ADC.l SkyRoom_PipeParDeltas,X
    CMP.w #$2000 : BCS .par_next
    PHX : TAX
    LDA.w $2000,X
    PLX
    PHA : AND.w #$03FF
    CMP.w #$0180 : BCC .use_sample
    CMP.w #$01A8 : BCS .use_sample
    PLA
  .par_next
    INX #2 : CPX.w #$0008 : BCC .par_loop
  .plain_blank
  LDA.w #$01E9
  RTL

  .use_sample
    PLA
    PHA : JSR SkyRoom_IsSkyWord : BCC .ret_floor
    PLA
  .ret_sky
    LDA.w #$1D00
    RTL
  .ret_floor
    PLA
    RTL
}

; A = BG2 word (M=16). Returns Carry=1 if pit/cliff/sky-crack char, else Carry=0.
SkyRoom_IsSkyWord:
{
  AND.w #$03FF
  CMP.w #$01E9 : BEQ .yes
  CMP.w #$01DA : BCC .crack
  CMP.w #$01E0 : BCC .yes
  CLC : RTS
  .crack
  CMP.w #$00C7 : BCC .no
  CMP.w #$00CB : BCC .yes
  CMP.w #$00D4 : BCC .no
  CMP.w #$00DC : BCC .yes
  CMP.w #$00E9 : BCC .no
  CMP.w #$00EB : BCC .yes
  CMP.w #$00F9 : BEQ .yes
  .no
  CLC : RTS
  .yes
  SEC : RTS
}

SkyRoom_PipeCardDeltas:
  dw $FF80, $0080, $FFFE, $0002
SkyRoom_PipeParDeltas:
  dw $FFFC, $0004, $FF00, $0100

assert pc() <= $340000, "Sky cloud table + pipe helper overflows bank $33"
pullpc

pushpc

; Q-OOS-03 coexistence:
;   - Secondary group 0A slot 4: $00 (inherit $0E) -> $EB (World-3: $0E preserved + 25 BG1 clouds).
;   - Secondary group 0A slot 6: legacy $1B -> $ED (World-3: $1B $28-$3F preserved + Sheet $16 pipes).
assert read1($00DDC0) == $00, "Sky secondary group0A slot4 changed"
org $00DDC0 ; @hook module=Dungeons kind=data protected_size=1 name=SkyRoomSkySheetSlot4
  db $EB

assert read1($00DDC2) == $1B, "Sky secondary group0A slot6 changed"
org $00DDC2 ; @hook module=Dungeons kind=data protected_size=1 name=SkyRoomSkySheetSlot6
  db $ED

; Sky palette14 row 7 colours 1-3 (word index 75-77 of the 90-word clone).
; Keep row 6 colours 1-3 from the global2 clone: ordinary chests use them.
org $1BE1A2 ; @hook module=Dungeons kind=data protected_size=6 name=SkyRoomSkyColors
  dw !SKY_ROOM_COLOR1, !SKY_ROOM_COLOR2, !SKY_ROOM_COLOR3

; Callers of Underworld_LoadRoom. $028A5B belongs to followers.asm, whose tail
; (or vanilla branch) jumps to SkyRoom_LoadRoom under this flag.
assert read4($028CE5) == $01873A22, "Underworld_InitializeRoomFromSpecial LoadRoom call moved"
org $028CE5 : JSL SkyRoom_LoadRoom ; @hook module=Dungeons name=SkyRoom_LoadRoom_Special kind=jsl target=SkyRoom_LoadRoom expected_m=8 expected_x=8
assert read4($029407) == $01873A22, "Module07_11_02 LoadRoom call moved"
org $029407 : JSL SkyRoom_LoadRoom ; @hook module=Dungeons name=SkyRoom_LoadRoom_Stairs kind=jsl target=SkyRoom_LoadRoom expected_m=8 expected_x=8
assert read4($02C583) == $01873A22, "Underworld_LoadAndDrawRoom LoadRoom call moved"
org $02C583 : JSL SkyRoom_LoadRoom ; @hook module=Dungeons name=SkyRoom_LoadRoom_Draw kind=jsl target=SkyRoom_LoadRoom expected_m=8 expected_x=8

pullpc

; Width-transparent: P, A, X, Y and DBR return as Underworld_LoadRoom left them.
SkyRoom_LoadRoom:
{
  JSL $01873A ; Underworld_LoadRoom
  PHP
  REP #$30
  PHA : PHX : PHY
  if defined("SKY_ELEV_WRAM_DEFINED")
    SEP #$20
    LDA.l Elev_Flags : AND.b #$04 : STA.l Elev_Flags ; preserve only ascent_pending across load
    LDA.b #$00 : STA.l Elev_UpdraftZ : STA.l Elev_LayerGrace
    REP #$20
  endif
  ; Open-air Sky Tower & Wind Tribe rooms: every room with a sky opening.
  LDA.b $A0
  JSR SkyRoom_Classify
  BNE + : BRL .done : +
  JSR SkyRoom_ArmLayer
  CMP.w #$0001 : BEQ + : BRL .done : +

  if defined("SKY_ELEV_DEFINED")
    JSL SkyElev_FillRoomBG1
  else
  PHB
  SEP #$20 : LDA.b #$7E : PHA : PLB : REP #$20

  ; Pass 1:
  ;   1) Replace vanilla dark-brown pit-lip BG2 chars $1DA-$1DF (sheet 0F,
  ;      Pal 2) with our sunlit Sky sandstone cliff-edge chars in $E9
  ;      (Pal 3 HIGH = $0C00). Top-down lighting requires distinct outer
  ;      convex corners: $1DF with V=0 -> sunlit top-outer $0CEA; $1DF
  ;      with V=1 -> unflipped overhanging bottom-outer $0CF9 (keeping H/O).
  ;   2) Paint plain sky ($1D00, Slot 4 $EB) on BG1 under BG2 $1E9 pits,
  ;      remapped cliff edges, and D8 sky-crack chars $0C7-$0CA, $0D4-$0DB,
  ;      $0E9-$0EA, $0F9.
  ;   3) For Slot-6 pipe chars ($180-$1A7), paint $1D00 when over open sky
  ;      or copy the adjacent even-parity floor tile when seated on floor.
  ; Solid cobalt inlay $0CB and every other cell get blank $01E9.
  LDY.w #$1FFE
  .cell
    LDA.w $2000,Y : AND.w #$03FF : CMP.w #$01E9 : BEQ .sky
    CMP.w #$01DA : BCC .check_crack
    CMP.w #$01E0 : BCS .blank
    SEC : SBC.w #$01DA : ASL : TAX
    LDA.w $2000,Y : BPL .cliff_keep_v
    CPX.w #$000A : BNE .cliff_keep_v
    AND.w #$6000 : ORA.w #$0CF9 : STA.w $2000,Y
    BRA .sky
  .cliff_keep_v
    AND.w #$E000 : ORA.l SkyRoom_CliffRemap,X : STA.w $2000,Y
    BRA .sky
  .check_crack
    CMP.w #$00C7 : BCC .blank
    CMP.w #$00CB : BCC .sky
    CMP.w #$00D4 : BCC .blank
    CMP.w #$00DC : BCC .sky
    CMP.w #$00E9 : BCC .blank
    CMP.w #$00EB : BCC .sky
    CMP.w #$00F9 : BEQ .sky
  .blank
    JSL SkyRoom_BlankOrPipe : BRA .put
  .sky
    LDA.w #$1D00
  .put
    STA.w $4000,Y
    DEY : DEY : BPL .cell

  ; Pass 2: cloud cells, four copies of the 32x32 period, only over PLAIN_SKY ($1D00).
  ; Quadrant deltas match RoomDraw_QuadrantDataOffset ($00/$40/$1000/$1040).
  ; Tiles live in Slot 4 ($EB, base $100 -> Pal 7 LOW word base $1D00).
  LDX.w #$0000
  .cloud
    LDA.l SkyRoom_Clouds+2,X : AND.w #$003F : ORA.w #$1D00 : PHA
    LDA.l SkyRoom_Clouds+2,X : AND.w #$00C0 : XBA : ORA 1,S : STA 1,S
    LDA.l SkyRoom_Clouds,X : TAY
    JSR .stamp
    TYA : CLC : ADC.w #$0040 : TAY : JSR .stamp
    TYA : CLC : ADC.w #$0FC0 : TAY : JSR .stamp
    TYA : CLC : ADC.w #$0040 : TAY : JSR .stamp
    PLA
    INX #3
    CPX.w #SkyRoom_CloudsEnd-SkyRoom_Clouds : BCC .cloud

  PLB
  endif
  .done
  PLY : PLX : PLA
  PLP
  RTL

  if not(defined("SKY_ELEV_DEFINED"))
  ; Y = BG1 buffer offset; word at 3,S (under the return address).
  ; Only stamp clouds onto plain sky ($1D00), preserving blank ($01E9) and floor-backed pipes.
  .stamp
    LDA.w $4000,Y : CMP.w #$1D00 : BNE ..skip
    LDA 3,S : STA.w $4000,Y
    ..skip
    RTS
  endif
}

; A = room id. Returns A = 1 open, 2 enclosed, 0 neither. X clobbered. M=16.
SkyRoom_Classify:
{
  LDX.w #SkyRoom_List_end-SkyRoom_List-2
  .open
    CMP.l SkyRoom_List,X : BEQ .is_open
    DEX #2 : BPL .open
  LDX.w #SkyRoom_Enclosed_end-SkyRoom_Enclosed-2
  .enclosed
    CMP.l SkyRoom_Enclosed,X : BEQ .is_enclosed
    DEX #2 : BPL .enclosed
  LDA.w #$0000
  RTS
  .is_open
  LDA.w #$0001
  RTS
  .is_enclosed
  LDA.w #$0002
  RTS
}

; A = 1 open or 2 enclosed, M=16. Arms subscreen, color math and scroll.
; Returns the same A, M=16. Long stores: absolute ops follow DBR, and a
; door load can arrive with DBR pointing at a code bank.
SkyRoom_ArmLayer:
{
  SEP #$30
  PHA
  CMP.b #$01 : BNE .layer_kept
  LDA.b #$06 : STA.l $7E0414
  .layer_kept
  LDA.l $7E0414 : TAX
  CPX.b #$08 : BCS .math
  LDA.l SkyRoom_Subscreen,X : BPL .sub_on
  LDA.b #$00
  LDY.b #$17
  BRA .sub_store
  .sub_on
  LDY.b #$16
  .sub_store
  STY.b $1C
  STA.b $1D
  .math
  LDA.b #$02 : STA.b $99
  LDA.b #$20
  CPX.b #$00 : BEQ .math_store
  LDA.b #$32
  CPX.b #$07 : BEQ .math_store
  LDA.b #$62
  CPX.b #$04 : BEQ .math_store
  LDA.b #$20
  .math_store
  STA.b $9A
  ; Drop the half-scroll fraction so the next camera step cannot add one
  ; pixel before the type-6 sync copies BG2 onto BG1.
  REP #$20
  LDA.w #$0000
  STA.l $7E0620
  STA.l $7E0622
  ; Open rooms only. Enclosed $96 keeps the header effect in $0428.
  SEP #$30
  LDA 1,S : CMP.b #$01 : BNE .scroll
  LDA.b #$00 : STA.l $7E0428
  REP #$20
  LDA.w #$0000
  STA.l $7E0422
  STA.l $7E0424
  .scroll
  REP #$20
  LDA.b $E2 : STA.b $E0 : STA.l $7E0120
  LDA.b $E8 : STA.b $E6 : STA.l $7E0124
  SEP #$30
  PLA
  REP #$30
  AND.w #$00FF
  RTS
}

pushpc
org $33FB00 ; @hook module=Dungeons kind=data protected_size=80 name=SkyRoomTables
assert read4($33FB00) == 0 && read4($33FB40) == 0, "SkyRoomTables slot in bank $33 is not free"

; Vanilla Underworld_SubscreenEnable ($02894C). $FF -> TM $17, TS $00.
SkyRoom_Subscreen:
  db $00, $01, $01, $FF, $01, $01, $01, $01

SkyRoom_List:
  dw $0090, $0091, $0092, $0093, $0094, $0095, $00A0, $00B0, $00A7, $00A6, $0096, $00F7, $012E, $013B, $013F
SkyRoom_List_end:

SkyRoom_Enclosed:
  ; $0090-$0092 moved to SkyRoom_List (open sky). Room $0059 (Kalyxo Castle Royal
  ; Throne Hall) uses header bg2=6 (TM=$16, TS=$01, CGADSUB=$20) for its paired-arch
  ; subscreen underlay across all door/stair loads.
  dw $008C, $009B, $009C, $009D, $0059, $00C8 ; Dodongo uses the same type-6 backdrop math.
SkyRoom_Enclosed_end:

; Vanilla pit-lip chars $1DA-$1DF -> sunlit Sky sandstone cliff chars (Pal 3 HIGH).
; Note: $1DF with V=1 is handled above and maps to unflipped $0CF9 (bottom overhang).
SkyRoom_CliffRemap:
  dw $0CD9 ; $1DA -> $0D9 inner NW/NE cliff corner
  dw $0CDA ; $1DB -> $0DA north overhang cliff edge
  dw $0CE9 ; $1DC -> $0E9 inner SW/SE cliff corner
  dw $0CC7 ; $1DD -> $0C7 south sunlit cliff lip
  dw $0CDB ; $1DE -> $0DB west/east cliff edge
  dw $0CEA ; $1DF (V=0) -> $0EA top-outer convex cliff corner
SkyRoom_CliffRemap_end:
assert pc() <= $33FB50, "SkyRoomTables exceeded $33FB00..$33FB50"
pullpc

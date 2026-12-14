; =========================================================
; Kydrog's Ship D7 ($C3) Persistent Somaria Teach Plate
;
; Room $C3 has an octagonal cargo weighing deck with a $FD0 pressure plate
; at Tile8 (15, 16) whose upper-layer tile type is $24. Vanilla room tag $24
; (RoomTag_SomariaSocketDoor at $01CC89) is reserved for reversible Somaria
; shutter doors and MUST NOT be shared with permanent chest reveals or tile
; types. Room $C3 keeps tag1=0, tag2=0, and this handler triggers solely on
; room $00C3 when a real, grounded Ancilla2C Somaria block rests on the
; (15, 16) plate ($24).
;
; Once revealed, !ShipC3_PlateSolved in ShipC3PlateFlags ($7EF44C, inside
; the vanilla five-page save/checksum block $7EF000-$7EF4FF) keeps the chest
; present at Tile8 (20, 17) across room exits and save reloads. Opening the
; chest records vanilla chest slot 0 in $0402 ($0100 -> $7EF186 bit 4) and
; awards a Piece of Heart ($17) via OpenItemChest.
;
; Big Key stays the $A2 Stalfos Knight drop (sole D7 BK source). The west
; cabin shutter is a normal door so bursting the Somaria block cannot soft-lock.
;
; Code & constants live strictly in Bank $62 high half ($62C000..$62FFFF);
; 0 B in Bank $2B and 0 B in Bank $2C.
; =========================================================

!SHIP_C3_ROOM          = $00C3
!SHIP_C3_CHEST_OFFSET  = $08A8  ; ((17 * 64) + 20) * 2 = Tile8 (20, 17) BG1
!SHIP_C3_CHEST_TYPE_LO = $7F2454 ; $7F2000 + ($08A8 >> 1)
!SHIP_C3_CHEST_TYPE_HI = $7F2494 ; $7F2040 + ($08A8 >> 1)
!SHIP_C3_CHEST_ITEM    = $0017  ; Piece of Heart (Somaria teach reward; not Big Key)

!SHIP_C3_PLATE_NW      = $7F240F ; Tile8 (15, 16)
!SHIP_C3_PLATE_NE      = $7F2410 ; Tile8 (16, 16)
!SHIP_C3_PLATE_SW      = $7F244F ; Tile8 (15, 17)
!SHIP_C3_PLATE_SE      = $7F2450 ; Tile8 (16, 17)

!SHIP_C3_BANK01_RTL    = $0188E3 ; RTL at end of Underworld_LoadRoom
!SHIP_C3_REVEAL_CHEST  = $01C7DE ; RoomTag_OperateChestReveal + 6 (REP #$30 entry)
!SHIP_C3_OBJ_CLOSED    = $00AFEE ; obj149C (4 BG1 tilemap words: TL, BL, TR, BR)
!SHIP_C3_OBJ_OPENED    = $00AFF6 ; obj14A4 (4 BG1 tilemap words: TL, BL, TR, BR)

; ---- Vanilla hook preimage guards ----
assert read1(!SHIP_C3_BANK01_RTL) == $6B, "Bank $01 RTL trampoline moved"
assert read4(!SHIP_C3_REVEAL_CHEST) == $009C30C2 && read2(!SHIP_C3_REVEAL_CHEST+4) == $9C10, "RoomTag_OperateChestReveal moved"
assert read4(!SHIP_C3_OBJ_CLOSED) == $19F119E1, "obj149C closed chest tilemap moved"
assert read4(!SHIP_C3_OBJ_OPENED) == $19F219E2, "obj14A4 opened chest tilemap moved"

; Underworld_HandleRoomTags .ignore_tags: STZ.w $04C7 : RTL
assert read4($01C31B) == $6B04C79C, "Underworld_HandleRoomTags tail moved"

; RoomDraw_DrawAllObjects after Underworld_SetChestAttributes: CPY.w $0498 : BEQ .hidden_chests
assert read4($01BD01) == $F00498CC && read1($01BD05) == $25, "RoomDraw_DrawAllObjects chest restore site moved"

; OpenItemChest RoomData_ChestItems tail: CPX.w #<table_end> : BEQ .no_chest_found
; Supports both native ($01:E96E, <= $01F8) and OOSX 512-chest ($6D:9880, <= $0600)
; lengths while keeping $01:EBF6 / $01:EBFB clean for Yaze/z3ed.
!SHIP_C3_CHEST_TABLE_END #= read2($01EBF6)
!SHIP_C3_CHEST_BEQ #= read2($01EBF8)
assert read1($01EBF5) == $E0, "OpenItemChest CPX opcode moved"
assert !SHIP_C3_CHEST_BEQ == $E6F0 || !SHIP_C3_CHEST_BEQ == $44F0, "OpenItemChest loop end moved"
assert !SHIP_C3_CHEST_TABLE_END > 0 && !SHIP_C3_CHEST_TABLE_END <= $0600 && (!SHIP_C3_CHEST_TABLE_END%3) == 0, "Invalid RoomData_ChestItems size"
assert read4($01EC3E) == $8D990019 || read1($01EC3E) == $5C, "OpenItemChest .small_chest continuation moved"

; Verify target Bank $62 high-half slot is unoccupied before writing.
for ship_c3_probe = $62C000..$62C280
  assert read1(!ship_c3_probe) == 0, "Bank $62 high-half slot for Ship C3 is already occupied"
endfor

pushpc
org $01C31B ; @hook module=Dungeons name=ShipC3_FrameTick kind=jml target=ShipC3_FrameTick expected_m=8 expected_x=8 expected_exit_m=8 expected_exit_x=8 protected_size=4
  JML ShipC3_FrameTick
assert pc() == $01C31F

org $01BD01 ; @hook module=Dungeons name=ShipC3_RoomLoadRestore kind=jml target=ShipC3_RoomLoadRestore expected_m=16 expected_x=16 expected_exit_m=16 expected_exit_x=16 protected_size=5
  JML ShipC3_RoomLoadRestore
  NOP
assert pc() == $01BD06

org $01EC3E ; @hook module=Dungeons name=ShipC3_ChestLookup kind=jml target=ShipC3_ChestLookup expected_m=16 expected_x=16 expected_exit_m=16 expected_exit_x=16 protected_size=4
  JML ShipC3_ChestLookup
assert pc() == $01EC42
pullpc

pushpc
org $62C000 ; @manifest-org-bank=$62

; Entry from $01C31B (Underworld_HandleRoomTags tail). Preserves caller P, DBR, D.
; Always clears $04C7 like the replaced vanilla STZ.w $04C7 before RTL.
ShipC3_FrameTick:
{
  PHP
  PHB
  PHD
  SEP #$30
  LDA.b #$00 : PHA : PLB
  REP #$20
  LDA.w #$0000 : TCD
  SEP #$20

  STZ.w $04C7

  ; Crow-nest cue (room $D5) shares this underworld frame tick.
  JSL D7CrowsNest_FrameTick

  LDA.b $1B : BEQ .early_exit           ; indoors only
  LDA.b $A1 : BNE .early_exit
  LDA.b $A0 : CMP.b #$C3 : BNE .early_exit ; room $00C3 only

  LDA.l ShipC3PlateFlags
  AND.b #!ShipC3_PlateSolved : BNE .early_exit

  LDA.w $0403 : AND.b #$01 : BNE .early_exit ; already opened chest 0

  LDA.b $11 : ORA.b $14 : BNE .early_exit ; idle gameplay + NMI stripe queue free
  LDA.w $03F4 : BNE .early_exit         ; never trigger in Somaria transit rooms
  LDA.w $0646 : BEQ .early_exit         ; pressure-plate latch must be non-zero
  BIT.w $0308 : BPL .check_plate
  .early_exit
  JMP .exit
  .check_plate

  ; Require the staged $FD0 plate (tile type $24) at Tile8 (15, 16)..(16, 17).
  LDA.l !SHIP_C3_PLATE_NW : CMP.b #$24 : BNE .exit
  LDA.l !SHIP_C3_PLATE_NE : CMP.b #$24 : BNE .exit
  LDA.l !SHIP_C3_PLATE_SW : CMP.b #$24 : BNE .exit
  LDA.l !SHIP_C3_PLATE_SE : CMP.b #$24 : BNE .exit

  ; Scan the 5 normal Ancilla slots for a real grounded Somaria cube over the plate.
  LDX.b #$04
  .next_slot
    LDA.w $0C4A,X : CMP.b #$2C : BNE .skip_slot
    LDA.w $0394,X : ORA.w $03C5,X : ORA.w $0380,X : BNE .skip_slot
    LDA.w $03DB,X : CMP.b #$04 : BNE .skip_slot
    LDA.w $03E4,X : CMP.b #$24 : BNE .skip_slot
    LDA.w $029E,X : BEQ .check_coords
    CMP.b #$FF : BNE .skip_slot
    .check_coords
    LDA.w $0C18,X : AND.b #$01 : BNE .skip_slot
    LDA.w $0C04,X : CMP.b #$74 : BCC .skip_slot
    CMP.b #$8C : BCS .skip_slot
    LDA.w $0C0E,X : AND.b #$01 : BNE .skip_slot
    LDA.w $0BFA,X : CMP.b #$7C : BCC .skip_slot
    CMP.b #$94 : BCS .skip_slot
    BRA .reveal
  .skip_slot
    DEX : BPL .next_slot

  .exit
  PLD
  PLB
  PLP
  RTL

  .reveal
  LDA.l ShipC3PlateFlags
  ORA.b #!ShipC3_PlateSolved
  STA.l ShipC3PlateFlags

  REP #$30
  LDA.w $0496 : BNE .run_reveal_fx
    LDA.w #!SHIP_C3_CHEST_OFFSET
    STA.w $06E0
    LDA.w #$0002
    STA.w $0496
    STA.w $0498
  .run_reveal_fx
  SEP #$30
  ; DBR is already $00; call vanilla RoomTag_OperateChestReveal+6 via Bank $01 RTL.
  PHK : PEA.w .after_reveal-1
  PEA.w !SHIP_C3_BANK01_RTL-1
  JML !SHIP_C3_REVEAL_CHEST
  .after_reveal
  BRA .exit
}

; Entry from $01BD01 (RoomDraw_DrawAllObjects after Underworld_SetChestAttributes).
; Entered with M=16, X=16. Rebuilds chest 0 tilemap/attributes in $C3 when
; ShipC3PlateFlags bit 0 is set and the room stream itself had no chest row.
ShipC3_RoomLoadRestore:
{
  PHA : PHB
  SEP #$20 : LDA.b #$00 : PHA : PLB : REP #$20
  LDA.b $A0 : CMP.w #!SHIP_C3_ROOM : BNE .not_ours
  LDA.l ShipC3PlateFlags : AND.w #!ShipC3_PlateSolved : BEQ .not_ours
  LDA.w $0496 : BEQ .inject
  .not_ours
  JMP .done
  .inject

  LDA.w #$0002
  STA.w $0496
  STA.w $0498
  PHX

  LDA.w $0402 : AND.w #$0100 : BNE .restore_opened

  ; Revealed but unopened: restore closed small chest at Tile8 (20, 17).
  LDA.w #!SHIP_C3_CHEST_OFFSET
  STA.w $06E0
  LDX.w #!SHIP_C3_CHEST_OFFSET
  LDA.l !SHIP_C3_OBJ_CLOSED+0 : STA.l $7E2000,X
  LDA.l !SHIP_C3_OBJ_CLOSED+2 : STA.l $7E2080,X
  LDA.l !SHIP_C3_OBJ_CLOSED+4 : STA.l $7E2002,X
  LDA.l !SHIP_C3_OBJ_CLOSED+6 : STA.l $7E2082,X
  LDA.w #$5858
  STA.l !SHIP_C3_CHEST_TYPE_LO
  STA.l !SHIP_C3_CHEST_TYPE_HI
  BRA .restore_regs

  .restore_opened
  STZ.w $06E0
  LDX.w #!SHIP_C3_CHEST_OFFSET
  LDA.l !SHIP_C3_OBJ_OPENED+0 : STA.l $7E2000,X
  LDA.l !SHIP_C3_OBJ_OPENED+2 : STA.l $7E2080,X
  LDA.l !SHIP_C3_OBJ_OPENED+4 : STA.l $7E2002,X
  LDA.l !SHIP_C3_OBJ_OPENED+6 : STA.l $7E2082,X
  LDA.w #$2727
  STA.l !SHIP_C3_CHEST_TYPE_LO
  STA.l !SHIP_C3_CHEST_TYPE_HI

  .restore_regs
  PLX
  PLB : PLA
  LDY.w $0498
  JML $01BD2B

  .done
  PLB : PLA
  CPY.w $0498 : BEQ .to_hidden
  JML $01BD06

  .to_hidden
  JML $01BD2B
}

; Entry from $01EC3E (OpenItemChest table scan end via BEQ $01EC3E at $01EBF8).
; M=16, X=16, DBR=$00. If no table entry matched room $00C3 and chest slot 0 is
; solved, award Piece of Heart ($17) through $01EC3A (OOSX_SmallChest_Open).
ShipC3_ChestLookup:
{
  LDA.b $A0 : CMP.w #!SHIP_C3_ROOM : BNE .not_found
  LDA.b $0E : CMP.w #$0001 : BNE .not_found
  LDA.l ShipC3PlateFlags : AND.w #!ShipC3_PlateSolved : BEQ .not_found
  LDA.w #!SHIP_C3_CHEST_ITEM
  STA.b $0C
  CLC
  JML $01EC3A

  .not_found
  JML $01EBE0
}

ShipC3_End:
assert pc() <= $62C800 && ShipC3_End <= $62C800, "Ship C3 handler overflowed into WSR3 Bank $62 slice ($62C800)"
assert ShipC3_End <= $62C700, "Ship C3 handler reached the D7 crow-nest cue at $62C700 (Dungeons/d7_crows_nest.asm)"
pullpc

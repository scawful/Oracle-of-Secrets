; =============================================================================
; Resizable Straight Minecart Track Objects (Type-1 IDs $57-$5A)
;
; Compacts straight 2x2 minecart track runs into resizable Type-1 objects:
;   $57: Horizontal straight pit track   (track_LR,       tiles $1D58/$1D59/$1D68/$1D69) -> col $B0
;   $58: Vertical straight pit track     (track_UD,       tiles $1D78/$1D79/$1D76/$1D77) -> col $B1
;   $59: Horizontal straight floor track (track_floor_LR, tiles $1D62/$1D62/$1D63/$1D63) -> col $B0
;   $5A: Vertical straight floor track   (track_floor_UD, tiles $1D74/$1D75/$1D74/$1D75) -> col $B1
;
; Type-1 size nibble (0..15) selects count = size + 1 segments (1..16 segments,
; i.e. 2..32 Tile8 cells along the track axis by 2 Tile8 cells thick).
;
; Exclusive resources:
;   - ROM Bank $6C ($6C8000..$6CFFFF)
;   - WRAM $7F5F82..$7F5F85 (inside UNUSED_7F5F02 slice $7F5F82-$7F5FA1)
;
; Collision integration:
;   Hooks the tail of the Bank $01 tilemap->collision builder loop ($01:B955)
;   right BEFORE CustomRoomCollision ($01:B95B). When $B4 == #$2000 (full
;   COLMAPA/COLMAPB populated) and the current room drew at least one $57-$5A
;   object, scans the room's object stream and writes $B0/$B1 for every $57-$5A
;   segment, then lets CustomRoomCollision ($01:B95B) overlay authored stops,
;   corners, junctions, and switches on top.
; =============================================================================

if not(defined("OOSR_ROOM_COUNT"))
  !OOSR_ROOM_COUNT = $0150
endif

pushpc

assert read4($01B955) == $00C6B285 && read2($01B959) == $9FD0, "Underworld collision loop tail moved"
org $01B955 ; @hook module=Dungeons name=MinecartTrack_CollisionHook kind=jml target=MinecartTrack_LoopTail expected_m=16 expected_x=16 expected_exit_m=16 expected_exit_x=16 protected_size=6
  JML MinecartTrack_LoopTail
  NOP #2
assert pc() == $01B95B

org $6C8000
assert read4($6C8000) == $00000000 || read4($6C8000) == $FFFFFFFF, "Bank $6C preimage at $6C8000 is non-empty"

; =============================================================================
; Type-1 Draw Routine ($01:B551 -> JSL MinecartTrack_Draw : RTS)
; Entry: M=16, X=16, DBR=$00, DP=$0000
;   $04 = object ID ($0057..$005A)
;   $B2 = size high 2 bits, $B4 = size low 2 bits
;   Y   = tilemap byte offset (y*64 + x)*2
;   $BF = 24-bit pointer to BG1 ($7E2000) or BG2 ($7E4000) tilemap buffer
; Exit: M=16, X=16, DBR=$00, DP=$0000; preserves X, $00, $02
; =============================================================================
MinecartTrack_Draw:
{
  PHB : PHK : PLB
  PHX
  LDA.b $00 : PHA
  LDA.b $02 : PHA

  ; Arm collision stamping for this room load.
  LDA.w #$5452 : STA.l MinecartTrack_Magic
  LDA.b $A0 : STA.l MinecartTrack_RoomTag

  LDA.b $04 : SEC : SBC.w #$0057
  CMP.w #$0004 : BCC +
    BRL .done
+
  STA.b $02

  ; count = (($B2 << 2) | $B4) + 1 (1..16 segments)
  LDA.b $B2 : ASL #2 : ORA.b $B4 : INC A : STA.b $00

  ; X = kind * 8 (offset into .Tiles table)
  LDA.b $02 : ASL #3 : TAX
  LDA.b $02 : AND.w #$0001 : BNE .vertical

.horizontal
  PHY
  LDA.b $00 : STA.b $02
.h_row0
  CPY.w #$2000 : BCS .h_row0_done
  LDA.w .Tiles,X : STA [$BF],Y : INY : INY
  CPY.w #$2000 : BCS .h_row0_done
  LDA.w .Tiles+2,X : STA [$BF],Y : INY : INY
  DEC.b $02 : BNE .h_row0
.h_row0_done
  PLA : CLC : ADC.w #$0080 : TAY
  LDA.b $00 : STA.b $02
.h_row1
  CPY.w #$2000 : BCS .done
  LDA.w .Tiles+4,X : STA [$BF],Y : INY : INY
  CPY.w #$2000 : BCS .done
  LDA.w .Tiles+6,X : STA [$BF],Y : INY : INY
  DEC.b $02 : BNE .h_row1
  BRA .done

.vertical
  LDA.b $00 : STA.b $02
.v_loop
  CPY.w #$2000 : BCS .done
  LDA.w .Tiles,X : STA [$BF],Y : INY : INY
  CPY.w #$2000 : BCS .done
  LDA.w .Tiles+2,X : STA [$BF],Y
  TYA : CLC : ADC.w #$007E : TAY
  CPY.w #$2000 : BCS .done
  LDA.w .Tiles+4,X : STA [$BF],Y : INY : INY
  CPY.w #$2000 : BCS .done
  LDA.w .Tiles+6,X : STA [$BF],Y
  TYA : CLC : ADC.w #$007E : TAY
  DEC.b $02 : BNE .v_loop

.done
  PLA : STA.b $02
  PLA : STA.b $00
  PLX
  PLB
  RTL

; Tile words [topL, topR, botL, botR] matching Dungeons/Objects/Data/track_*.bin
.Tiles:
  dw $1D58, $1D59, $1D68, $1D69 ; $57: track_LR (pit)
  dw $1D78, $1D79, $1D76, $1D77 ; $58: track_UD (pit)
  dw $1D62, $1D62, $1D63, $1D63 ; $59: track_floor_LR (floor)
  dw $1D74, $1D75, $1D74, $1D75 ; $5A: track_floor_UD (floor)
}

; =============================================================================
; Collision Hook Tail ($01:B955..$01:B95A -> $01:B8FA or $01:B95B)
; Entry: M=16, X=16, DBR=$7E, DP=$0000, A = next $B2 value
; =============================================================================
MinecartTrack_LoopTail:
{
  STA.b $B2
  DEC.b $00
  BEQ .loop_done
  JML $01B8FA
.loop_done:
  LDA.b $B4 : CMP.w #$2000 : BNE .done
  JSL LooseRubble_PrimeCollision
  LDA.l MinecartTrack_Magic : CMP.w #$5452 : BNE .done
  LDA.b $A0 : CMP.l MinecartTrack_RoomTag : BNE .disarm
  JSL MinecartTrack_ApplyCollision
  BRA .done
.disarm:
  LDA.w #$0000 : STA.l MinecartTrack_Magic
.done:
  JML $01B95B
}

; =============================================================================
; Room-Load Collision Stamping for Objects $57-$5A
; Entry: M=16, X=16, DBR=$7E, DP=$0000, $B4 == #$2000
; Exit:  M=16, X=16, DBR=$7E, DP=$0000, $B4 == #$2000 preserved
; =============================================================================
MinecartTrack_ApplyCollision:
{
  PHB
  LDA.b $00 : PHA : LDA.b $02 : PHA
  LDA.b $04 : PHA : LDA.b $06 : PHA
  LDA.b $08 : PHA : LDA.b $0A : PHA
  LDA.b $0C : PHA : LDA.b $0E : PHA
  LDA.b $B7 : PHA : LDA.b $B8 : PHA

  LDA.b $A0 : CMP.w #!OOSR_ROOM_COUNT : BCC +
    BRL .exit_pop
+
  ASL : CLC : ADC.b $A0 : TAX

  ; Same object stream the room draw used, including D4 water-state and OOSR v2 streams.
  ; $B7-$B9 are saved above and restored at .exit_pop.
  JSL D4Water_SelectObjects
  JSL OOSR2_SelectObjects
  LDA.b $B7 : STA.b $00
  LDA.b $B8 : STA.b $01

  ; DBR=$7F gives fast 16-bit absolute writes to $7F2000 (COLMAPA) / $7F3000 (COLMAPB).
  PEA.w $7F7F
  PLB
  PLB

  STZ.b $04                 ; layer = 0; bit 15 = deferred auto-stop flag
  LDA.w #$2000 : STA.b $06  ; layer 0 base ($7F2000)
  LDY.w #$0002              ; skip floor + layout bytes

.stream_next
  LDA.b [$00],Y
  CMP.w #$FFFF : BEQ .end_layer
  CMP.w #$FFF0 : BEQ .skip_doors
  STA.b $08
  AND.w #$00FC : CMP.w #$00FC : BEQ .advance_3 ; Type 2 (b0 >= $FC)
  INY #2
  LDA.b [$00],Y : AND.w #$00FF
  INY
  CMP.w #$00F7 : BEQ .expanded_obj             ; Type 1 $F7 (5-byte expanded object)
  CMP.w #$00F8 : BCS .stream_next              ; Type 3 (b2 >= $F8)
  CMP.w #$0031 : BNE .resizable
    JSR MinecartTrack_StampFixedStraight
    BRA .stream_next
.resizable
  SEC : SBC.w #$0057
  CMP.w #$0004 : BCS .stream_next
  PHY
  JSR MinecartTrack_StampObject
  PLY
  BRA .stream_next

.expanded_obj
  LDA.b [$00],Y
  INY #2
  PHY
  JSL ExpandedObj_StampCollisionEntry
  PLY
  BRA .stream_next

.advance_3
  INY #3
  BRA .stream_next

.skip_doors
  INY #2
.door_loop
  LDA.b [$00],Y
  INY #2
  CMP.w #$FFFF : BNE .door_loop
  BRA .next_layer

.end_layer
  INY #2
.next_layer
  INC.b $04
  LDA.b $04 : AND.w #$00FF
  CMP.w #$0003 : BCS .finish_layers
  CMP.w #$0001 : BNE .layer2_base
  LDA.w #$3000 : STA.b $06  ; layer 1 base ($7F3000)
  BRA .stream_next
.layer2_base
  LDA.w #$2000 : STA.b $06  ; layer 2 base ($7F2000)
  BRL .stream_next

.finish_layers
  JSL ExpandedObjPlacement_StampCollision ; ASM placement lists (expanded_object_placements.asm)
  LDA.b $04 : BPL .exit_pop
  JSL ExpandedObj_ResolveAutoStop

.exit_pop
  PLA : STA.b $B8 : PLA : STA.b $B7
  PLA : STA.b $0E : PLA : STA.b $0C
  PLA : STA.b $0A : PLA : STA.b $08
  PLA : STA.b $06 : PLA : STA.b $04
  PLA : STA.b $02 : PLA : STA.b $00
  PLB
  RTL
}

; Fixed $31 size 0/1 draws a single 2x2 suspended straight. Goron group
; 04 gives its four graphics $BB/$BC, also used by actual T-junctions.
; Only normalize an entire matching straight. Intersecting graphics can
; replace part of a stamp (a true T uses mixed attributes). Explicit room
; collision is applied later and stays authoritative. DBR=$7F, M/X=16.
MinecartTrack_StampFixedStraight:
{
  ; Size = (b0 low 2 bits << 2) | b1 low 2 bits. Only 0 and 1 qualify.
  LDA.b $08 : AND.w #$0203 : BNE .done
  LDA.b $08 : AND.w #$00FC : LSR #2
  CMP.w #$003F : BEQ .done
  STA.b $0A
  LDA.b $08 : XBA : AND.w #$00FC : CMP.w #$00FC : BEQ .done
  ASL #4 : ORA.b $0A : CLC : ADC.b $06 : TAX
  LDA.b $08 : AND.w #$0100 : BEQ .horizontal
  LDA.w #$BCBC : CMP.w $0000,X : BNE .done
  CMP.w $0040,X : BNE .done
  LDA.w #$B1B1 : BRA .stamp
.horizontal
  LDA.w #$BBBB : CMP.w $0000,X : BNE .done
  CMP.w $0040,X : BNE .done
  LDA.w #$B0B0
.stamp
  STA.w $0000,X : STA.w $0040,X
.done
  RTS
}

; =============================================================================
; Stamp one $57-$5A object's $B0/$B1 collision into COLMAP ($7F2000/$7F3000)
; Entry: M=16, X=16, DBR=$7F, DP=$0000
;   A   = kind (0..3)
;   $06 = layer collision base ($2000 or $3000)
;   $08 = packed [b1:8 | b0:8]
; Exit: M=16, X=16, preserves $00..$08
; =============================================================================
MinecartTrack_StampObject:
{
  AND.w #$0001 : PHA                       ; [is_vert]

  ; x = (b0 >> 2) & $3F, y = (b1 >> 2) & $3F
  LDA.b $08 : LSR #2 : AND.w #$003F : STA.b $0A
  LDA.b $08 : XBA : LSR #2 : AND.w #$003F : STA.b $0C

  ; span = ((((b0 & 3) << 2) | (b1 & 3)) + 1) * 2  (2..32 cells)
  LDA.b $08 : AND.w #$0003 : ASL #2 : STA.b $0E
  LDA.b $08 : XBA : AND.w #$0003 : ORA.b $0E : INC A : ASL : STA.b $0E

  ; X = layer_base ($06) + (y << 6) + x
  LDA.b $0C : ASL #6 : CLC : ADC.b $0A : CLC : ADC.b $06 : TAX

  PLA : BNE .stamp_vert

.stamp_horiz
  LDA.w #$0040 : SEC : SBC.b $0A           ; 64 - x (>= 1)
  CMP.b $0E : BCS +
    STA.b $0E                              ; clamp cols to right edge
+
  LDY.b $0E
  LDA.b $0C : CMP.w #$003F : BCS .h_single_row
  SEP #$20
  LDA.b #$B0
.h2_loop
  STA.w $0000,X : STA.w $0040,X
  INX : DEY : BNE .h2_loop
  REP #$20
  RTS

.h_single_row
  SEP #$20
  LDA.b #$B0
.h1_loop
  STA.w $0000,X
  INX : DEY : BNE .h1_loop
  REP #$20
  RTS

.stamp_vert
  LDA.w #$0040 : SEC : SBC.b $0C           ; 64 - y (>= 1)
  CMP.b $0E : BCS +
    STA.b $0E                              ; clamp rows to bottom edge
+
  LDY.b $0E
  LDA.b $0A : CMP.w #$003F : BCS .v_single_col
  SEP #$20
.v2_loop
  LDA.b #$B1
  STA.w $0000,X : STA.w $0001,X
  REP #$20
  TXA : CLC : ADC.w #$0040 : TAX
  SEP #$20
  DEY : BNE .v2_loop
  REP #$20
  RTS

.v_single_col
  SEP #$20
.v1_loop
  LDA.b #$B1
  STA.w $0000,X
  REP #$20
  TXA : CLC : ADC.w #$0040 : TAX
  SEP #$20
  DEY : BNE .v1_loop
  REP #$20
  RTS
}

assert pc() <= $6CC000, "MinecartTrack objects overlapped ColorSub LUT ($6CC000)"
print "End of minecart_track_objects.asm ", pc

pullpc

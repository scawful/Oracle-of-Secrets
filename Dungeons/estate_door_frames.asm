; Native door records still own room transitions, locks, room flags and animation.
; The estate material provides the complete visible footprint of each physical face.
; Entry is at the last DEC/BNE of the vanilla copy, M/X=16, DP=0. Keeping the
; original copy first also preserves native side effects and alternate entry points.
; Frame art can change without changing what the underlying room does. Keep the
; original tile word and the last word drawn by this door for each covered cell.
; Up to 16 native door slots plus their opposite faces. Each 256-byte record fits
; the 10x6 grand exit (8-byte header + 60 pairs of 16-bit words).
!EstateDoor_Records = $7FB900
!EstateDoor_Count = $7FD900
assert !EstateDoor_Records+$2000 == !EstateDoor_Count
assert !EstateDoor_Count+2 < $7FDD80 ; before PALSAVE, above the storybook buffer


macro estate_door_body(name, again, done, face, moving)
EstateDoor_<name>:
  DEC.b $0E
  BEQ +
  JML <again>
+ PHP : PHA : PHX : PHY
  LDA.w #<face>+(4*<moving>)
  JSR EstateDoor_Finish
  PLY : PLX : PLA : PLP
  JML <done>
endmacro

pushpc
assert read2($01A97F) == $0EC6 && read1($01A981) == $D0
assert (($01A97F+4+read1($01A97F+3)-$100)&$FFFFFF) == $01A968
org $01A97F ; @hook module=Dungeons name=EstateDoor_North kind=jml target=EstateDoor_North protected_size=4
  JML EstateDoor_North
assert read2($01AAD2) == $0EC6 && read1($01AAD4) == $D0
assert (($01AAD2+4+read1($01AAD2+3)-$100)&$FFFFFF) == $01AABB
org $01AAD2 ; @hook module=Dungeons name=EstateDoor_South kind=jml target=EstateDoor_South protected_size=4
  JML EstateDoor_South
assert read2($01AB94) == $0EC6 && read1($01AB96) == $D0
assert (($01AB94+4+read1($01AB94+3)-$100)&$FFFFFF) == $01AB78
org $01AB94 ; @hook module=Dungeons name=EstateDoor_West kind=jml target=EstateDoor_West protected_size=4
  JML EstateDoor_West
assert read2($01AC36) == $0EC6 && read1($01AC38) == $D0
assert (($01AC36+4+read1($01AC36+3)-$100)&$FFFFFF) == $01AC1A
org $01AC36 ; @hook module=Dungeons name=EstateDoor_East kind=jml target=EstateDoor_East protected_size=4
  JML EstateDoor_East
assert read2($01FB06) == $0EC6 && read1($01FB08) == $D0
assert (($01FB06+4+read1($01FB06+3)-$100)&$FFFFFF) == $01FAE9
org $01FB06 ; @hook module=Dungeons name=EstateDoor_MoveNorth kind=jml target=EstateDoor_MoveNorth protected_size=4
  JML EstateDoor_MoveNorth
assert read2($01FBBD) == $0EC6 && read1($01FBBF) == $D0
assert (($01FBBD+4+read1($01FBBD+3)-$100)&$FFFFFF) == $01FBA0
org $01FBBD ; @hook module=Dungeons name=EstateDoor_MoveSouth kind=jml target=EstateDoor_MoveSouth protected_size=4
  JML EstateDoor_MoveSouth
assert read2($01FC7B) == $0EC6 && read1($01FC7D) == $D0
assert (($01FC7B+4+read1($01FC7B+3)-$100)&$FFFFFF) == $01FC57
org $01FC7B ; @hook module=Dungeons name=EstateDoor_MoveWest kind=jml target=EstateDoor_MoveWest protected_size=4
  JML EstateDoor_MoveWest
assert read2($01FD39) == $0EC6 && read1($01FD3B) == $D0
assert (($01FD39+4+read1($01FD39+3)-$100)&$FFFFFF) == $01FD15
org $01FD39 ; @hook module=Dungeons name=EstateDoor_MoveEast kind=jml target=EstateDoor_MoveEast protected_size=4
  JML EstateDoor_MoveEast
pullpc

%estate_door_body(North,$01A968,$01A983,0,0)
%estate_door_body(South,$01AABB,$01AAD6,1,0)
%estate_door_body(West,$01AB78,$01AB98,2,0)
%estate_door_body(East,$01AC1A,$01AC3A,3,0)
%estate_door_body(MoveNorth,$01FAE9,$01FB0A,0,1)
%estate_door_body(MoveSouth,$01FBA0,$01FBC1,1,1)
%estate_door_body(MoveWest,$01FC57,$01FC7F,2,1)
%estate_door_body(MoveEast,$01FD15,$01FD3D,3,1)

!EstateDoor_UseDfr1 = 0
if defined("WALLSEL_GFX")
  if !WALLSEL_GFX == 1
    !EstateDoor_UseDfr1 = 1
  endif
endif

EstateDoor_GetStyle:
  PHX
  LDA.l $7EF3CA : AND.w #$00FF : CMP.w #$0040 : BEQ .none
  if !EstateDoor_UseDfr1 == 1
    PHY
    SEP #$30
    JSL WallSel_GetSyncStyle
    REP #$30
    PLY
    PLX
    AND.w #$00FF
    RTS
  endif
  LDA.b $A0
  CMP.w #$012F : BEQ .cave12f
  SEC : SBC.w #$009E : CMP.w #$0040 : BCS .none
  TAX
  LDA.l GlaciaCave_RoomStyle,X
  PLX
  AND.w #$00FF
  RTS
.cave12f
  PLX
  LDA.w #$0081
  RTS
.none
  PLX
  LDA.w #$0000
  RTS

if !EstateDoor_UseDfr1 == 1
  ; Entry: M=16, X=16, A = 16-bit sync_style ($0080+).
  ; Exit: SEC + X = byte offset into WallSel_DoorFrameStyleTable (13 B/entry), or CLC if style has no DFR1 kit.
  EstateDoor_FindStyleEntry:
    AND.w #$00FF
    BEQ .ret_clc
    PHA
    LDX.w #$0000
  .scan
    pushns
    namespace off
    LDA.l WallSel_DoorFrameStyleTable,X
    pullns
    AND.w #$00FF
    BEQ .not_found
    CMP $01,S
    BEQ .found
    TXA : CLC : ADC.w #13 : TAX
    BRA .scan
  .found
    PLA : SEC : RTS
  .not_found
    PLA
  .ret_clc
    CLC : RTS
endif

macro estate_save_dp()
  LDA.b $00 : PHA : LDA.b $02 : PHA : LDA.b $04 : PHA : LDA.b $06 : PHA
  LDA.b $08 : PHA : LDA.b $0A : PHA : LDA.b $0C : PHA
endmacro
macro estate_restore_dp()
  PLA : STA.b $0C : PLA : STA.b $0A : PLA : STA.b $08 : PLA : STA.b $06
  PLA : STA.b $04 : PLA : STA.b $02 : PLA : STA.b $00
endmacro

pushpc
assert read3($0187EE) == $001EA2 && read3($0187F1) == $04609C
org $0187EE ; @hook module=Dungeons name=DoorFrame_ClearTerrain kind=jsl target=EstateDoor_ClearTerrain protected_size=6
  JSL EstateDoor_ClearTerrain : NOP #2
assert read2($01B967) == $30C2 && read3($01B969) == $0432AE
org $01B967 ; @hook module=Dungeons name=DoorFrame_RestoreTerrain kind=jsl target=EstateDoor_RestoreTerrain protected_size=5
  JSL EstateDoor_RestoreTerrain : NOP
pullpc
EstateDoor_ClearTerrain:
  PHA : LDA.w #0 : STA.l !EstateDoor_Count : PLA
  LDX.w #$001E : STZ.w $0460 : RTL

EstateDoor_FindTerrain:
  ; $08 is relative to the native plane, $00 is its tilemap base.
  LDA.b $00 : CLC : ADC.b $08 : SEC : SBC.w #$2000 : STA.b $04
  LDX.w #0
.search
  CPX.w #$2000 : BCS .full
  TXA : CMP.l !EstateDoor_Count : BEQ .new
  LDA.l !EstateDoor_Records,X : CMP.b $04 : BEQ .found
  TXA : CLC : ADC.w #$0100 : TAX : BRA .search
.new
  TXA : CLC : ADC.w #$0100 : STA.l !EstateDoor_Count
  LDA.b $04 : STA.l !EstateDoor_Records,X
  LDA.b $0A : STA.l !EstateDoor_Records+2,X
  LDA.b $0C : STA.l !EstateDoor_Records+4,X
  LDA.w #$FFFF : BRA .ready
.found
  LDA.w #0
.ready
  STA.b $06
  TXA : CLC : ADC.w #8 : STA.b $04
  SEC : RTS
.full
  CLC : RTS

EstateDoor_RestoreTerrain:
  REP #$30
  PHA : PHY
  LDA.l !EstateDoor_Count : BNE + : JMP .return
+
  JSR EstateDoor_GetStyle : BNE + : JMP .return
+
  if !EstateDoor_UseDfr1 == 1
    JSR EstateDoor_FindStyleEntry : BCS + : JMP .return
  +
  endif
  %estate_save_dp()
  STZ.b $00
.record
  LDX.b $00
  LDA.l !EstateDoor_Records,X : STA.b $08
  LDA.l !EstateDoor_Records+2,X : STA.b $0A
  LDA.l !EstateDoor_Records+4,X : STA.b $0C
  TXA : CLC : ADC.w #8 : STA.b $04
.row
  LDA.b $08 : STA.b $02 : LDY.b $0A
.cell
  ; A later authored object remains the final writer at this cell,
  ; except Grandexit_S (10x6), which re-asserts over late Layer-1 overlaps (e.g. 0x0DB 0x0B7/0x034).
  LDX.b $04 : LDA.l !EstateDoor_Records+2,X
  LDX.b $02 : CMP.l $7E2000,X : BEQ .restore_type
  PHX : LDX.b $00 : LDA.l !EstateDoor_Records+2,X : CMP.w #10 : BNE .skip_restore
  LDA.l !EstateDoor_Records+4,X : CMP.w #6 : BNE .skip_restore
  PLX : LDX.b $04 : LDA.l !EstateDoor_Records+2,X
  CMP.w #$FFFF : BEQ .next
  LDX.b $02 : STA.l $7E2000,X
.restore_type
  LDX.b $04 : LDA.l !EstateDoor_Records,X
  STA.b $06 : AND.w #$03FF : TAX
  LDA.l $7EFE00,X : AND.w #$00FF
  CMP.w #$0010 : BCC .write : CMP.w #$001C : BCS .write
  PHA : LDA.b $06 : XBA : LSR #6 : AND.w #3 : ORA $01,S : STA $01,S : PLA
.write
  PHA : LDA.b $02 : LSR : TAX : PLA
  SEP #$20 : STA.l $7F2000,X : REP #$20
  BRA .next
.skip_restore
  PLX
.next
  INC.b $02 : INC.b $02
  LDA.b $04 : CLC : ADC.w #4 : STA.b $04
  DEY : BEQ + : JMP .cell : +
  LDA.b $08 : CLC : ADC.w #$0080 : STA.b $08
  DEC.b $0C : BEQ + : JMP .row : +
  LDA.b $00 : CLC : ADC.w #$0100 : STA.b $00
  CMP.l !EstateDoor_Count : BCS + : JMP .record
+
  %estate_restore_dp()
.return
  PLY : PLA : LDX.w $0432 : RTL

EstateDoor_Finish:
  PHA : JSR EstateDoor_GetStyle : BNE + : PLA : RTS
+
  if !EstateDoor_UseDfr1 == 1
    PHX : JSR EstateDoor_FindStyleEntry : PLX : BCS + : PLA : RTS
  +
  endif
  PLA
  ; Source and destination registers differ between the room loader and redraw.
  PHX : PHY : PHA
  %estate_save_dp()
  LDA $0F,S : STA.b $06
  CMP.w #$0004 : BCS .moving
  LDA.b $BF : STA.b $00 : LDA.b $C1 : STA.b $02
  LDA $13,S : SEC : SBC.w #$0018 : STA.b $04
  LDA $11,S : BRA .origin
.moving
  STZ.b $00 : LDA.w #$007E : STA.b $02
  LDA.w #$2000 : STA.b $00
  LDA $11,S : SEC : SBC.w #$0018 : STA.b $04
  LDA $13,S
.origin
  LDX.b $06
  PHX : PHA : TXA : ASL : TAX : PLA
  CLC : ADC.l EstateDoor_Origins,X : STA.b $08
  PLX : TXA : AND.w #$0002 : BEQ .vertical
  LDA.w #4 : STA.b $0A : LDA.w #6 : BRA .height
.vertical
  LDA.w #6 : STA.b $0A : LDA.w #4
.height
  STA.b $0C
  if !EstateDoor_UseDfr1 == 1
    JSR EstateDoor_GetStyle : JSR EstateDoor_FindStyleEntry
    PHB
    pushns
    namespace off
    SEP #$20
    LDA.l WallSel_DoorFrameStyleTable+3,X : PHA : PLB
    REP #$20
    LDA.l WallSel_DoorFrameStyleTable+1,X : TAY
    pullns
  .lookup
    LDA.w $0000,Y : CMP.w #$FFFF : BNE + : PLB : JMP .done
  +
    CMP.b $04 : BEQ .found
    INY #4 : BRA .lookup
  .found
    LDA.w $0002,Y : TAX
    LDA.b $04 : PHA
    JSR EstateDoor_Stamp
    BCS +
      PLA : PLB : JMP .done
  +
    PLA
    PLB
  else
    JSR EstateDoor_GetStyle : CMP.w #$0082 : BEQ .estate_lookup
    LDX.w #0
  .cave_lookup
    LDA.l CaveDoor_PatternLookup,X : CMP.w #$FFFF : BNE + : JMP .done
  +
    CMP.b $04 : BEQ .cave_found
    INX #4 : BRA .cave_lookup
  .cave_found
    LDA.l CaveDoor_PatternLookup+2,X : TAX
    SEP #$20 : LDA.b #$45 : PHB : PHA : PLB : REP #$20
    BRA .do_stamp
  .estate_lookup
    LDX.w #0
  .lookup
    LDA.l EstateDoor_PatternLookup,X : CMP.w #$FFFF : BNE + : JMP .done
  +
    CMP.b $04 : BEQ .found
    INX #4 : BRA .lookup
  .found
    LDA.l EstateDoor_PatternLookup+2,X : TAX
    SEP #$20 : LDA.b #$45 : PHB : PHA : PLB : REP #$20
  .do_stamp
    LDA.b $04 : PHA
    JSR EstateDoor_Stamp : BCS + : PLA : PLB : JMP .done
  +
    PLA : PLB
  endif
  ; For a breakable wall, the room-facing pair of cells belongs to walking
  ; floor in both states. The native door attributes still gate the throat.
  CMP.w #$281E : BEQ .northLip : CMP.w #$290E : BEQ .northLip
  CMP.w #$2AE0 : BEQ .southLip : CMP.w #$2BD0 : BEQ .southLip
  CMP.w #$2D2A : BEQ .westLip  : CMP.w #$2E1A : BEQ .westLip
  CMP.w #$2F2A : BEQ .eastLip  : CMP.w #$301A : BEQ .eastLip
  JMP .done
.eastLip
  LDX.b $04 : LDA.w #$00EC
  STA.l !EstateDoor_Records-96+32,X : STA.l !EstateDoor_Records-96+48,X : BRA .done
.westLip
  LDX.b $04 : LDA.w #$00EC
  STA.l !EstateDoor_Records-96+44,X : STA.l !EstateDoor_Records-96+60,X : BRA .done
.southLip
  LDX.b $04 : LDA.w #$00EC
  STA.l !EstateDoor_Records-96+8,X : STA.l !EstateDoor_Records-96+12,X : BRA .done
.northLip
  LDX.b $04 : LDA.w #$00EC
  STA.l !EstateDoor_Records-96+80,X : STA.l !EstateDoor_Records-96+84,X
.done
  %estate_restore_dp()
  PLA : PLY : PLX : RTS

; Relative to the native post-copy cursor. Horizontal faces have a 32px
; depth, vertical faces a 48px span. Dynamic east already adds +2 on store.
EstateDoor_Origins:
  dw $FFF6,$FFF6,$FF7A,$FF78,$FFF6,$FFF6,$FF7A,$FF7A

EstateDoor_Stamp:
  ; The signed roomward sample offset is fixed for this physical face.
  LDA.b $06 : AND.w #3 : ASL : PHX : TAX
  LDA.l EstateDoor_FloorOffset,X : PLX : PHA
  PHX : JSR EstateDoor_FindTerrain : PLX : BCS .row : PLA : CLC : RTS
.row
  LDY.b $08 : LDA.b $0A : PHA
.col
  PHX : LDX.b $04
  LDA.b $06 : BNE .capture
  LDA.b [$00],Y : CMP.l !EstateDoor_Records+2,X : BEQ .paint
.capture
  LDA.b [$00],Y : STA.l !EstateDoor_Records,X
.paint
  PLX : LDA.w $0000,X : CMP.w #$FFFF : BNE .store
  ; Each source is two tile8s inside the room, preserving the local repeat
  ; phase. Both stack words are 16-bit (column counter, then sample offset).
  TYA : CLC : ADC $03,S : PHY : TAY : LDA.b [$00],Y : PLY
.store
  STA.b [$00],Y
  PHX : LDX.b $04 : STA.l !EstateDoor_Records+2,X
  TXA : CLC : ADC.w #4 : STA.b $04 : PLX
  INX #2 : INY #2
  PLA : DEC : BEQ .next
  PHA : BRA .col
.next
  LDA.b $08 : CLC : ADC.w #$0080 : STA.b $08
  DEC.b $0C : BNE .row
  PLA : SEC : RTS

EstateDoor_FloorOffset:
  dw $0100,$FF00,$0004,$FFFC

pushpc
assert read3($01A9DB) == $2656A0 && read3($01A9E1) == $9DA24C
org $01A9DB
  JML EstateDoor_GrandExit
EstateDoor_GrandExitVanilla:
  JSR $9DA2 : RTL
  NOP
pullpc
EstateDoor_GrandExit:
  if !EstateDoor_UseDfr1 == 1
    JSR EstateDoor_GetStyle : BNE + : JMP .vanilla
  +
    JSR EstateDoor_FindStyleEntry : BCS + : JMP .vanilla
  +
    pushns : namespace off
    LDA.l WallSel_DoorFrameStyleTable+5,X
    pullns
    BNE + : JMP .vanilla
  +
    ; Skip vanilla 10x8 obj2656 so rows 0..1 never stamp remapped vanilla tiles above our 10x6 frame.
    PHP : PHX : PHY : PHA
    %estate_save_dp()
    LDA.b $BF : STA.b $00 : LDA.b $C1 : STA.b $02
    LDA.b $08 : CLC : ADC.w #$0100 : STA.b $08
    LDA.w #10 : STA.b $0A : LDA.w #6 : STA.b $0C
    LDA.w #1 : STA.b $06
    JSR EstateDoor_GetStyle : JSR EstateDoor_FindStyleEntry
    PHB
    pushns : namespace off
    SEP #$20
    LDA.l WallSel_DoorFrameStyleTable+6,X : PHA : PLB
    REP #$20
    LDA.l WallSel_DoorFrameStyleTable+4,X : TAX
    pullns
    JSR EstateDoor_Stamp
    PLB
    %estate_restore_dp()
    PLA : PLY : PLX : PLP
    JML $01AAD6
  .vanilla
    LDY.w #$2656 : LDA.w #10 : JML $019DA2
  else
    JSR EstateDoor_GetStyle : CMP.w #$0082 : BEQ .estate
    LDY.w #$2656 : LDA.w #10 : JML $019DA2
  .estate
    LDA.b $08 : PHA
    LDY.w #$2656 : LDA.w #10 : JSL EstateDoor_GrandExitVanilla
    PLA
    PHP : PHX : PHY : PHA
    %estate_save_dp()
    LDA.b $BF : STA.b $00 : LDA.b $C1 : STA.b $02
    LDA $0F,S : CLC : ADC.w #$0100 : STA.b $08
    LDA.w #10 : STA.b $0A : LDA.w #6 : STA.b $0C
    LDA.w #1 : STA.b $06
    SEP #$20 : LDA.b #EstateArt_Grandexit_S>>16 : PHB : PHA : PLB : REP #$20
    LDX.w #EstateArt_Grandexit_S : JSR EstateDoor_Stamp
    PLB
    %estate_restore_dp()
    PLA : PLY : PLX : PLP
    JML $01AAD6
  endif

; South cave exits ($0E/$10, BG1) draw obj26F6 with RoomDraw_4x4 and never reach the
; copy-loop hooks. A kit opts in through EstateDoor_CaveExitStamps: the native
; mouth is drawn first (records keep its words, so collision stays native), then
; the kit's 6x4 frame is stamped one column wider on each side.
pushpc
assert read3($01AA42) == $26F6A2 && read3($01AA45) == $000AA9 && read3($01AA48) == $97ED4C
org $01AA42 ; @hook module=Dungeons name=EstateDoor_CaveExit kind=jml target=EstateDoor_CaveExit expected_m=16 expected_x=16 protected_size=9
  JML EstateDoor_CaveExit
EstateDoor_CaveExitVanilla:
  JSR $97ED : RTL
  NOP
assert pc() <= $01AA4B
pullpc

EstateDoor_CaveExit:
  ; Entry M=16, X=16, Y = $08 = 4x4 origin, DB = RoomDrawObjectData bank.
  if !EstateDoor_UseDfr1 == 1
    ; Exit doors ($04) reach this through RoomDraw_HighPriorityExitLight with
    ; $08 |= $2000 (BG2 plane); only the BG1 cave mouths ($0E/$10) are framed.
    LDA.b $08 : AND.w #$2000 : BEQ + : JMP .vanilla
  +
    PHB : JSR EstateDoor_CaveExitFind : PLB : BCS + : JMP .vanilla
  +
    LDY.b $08 : LDX.w #$26F6 : JSL EstateDoor_CaveExitVanilla
    PHP : PHX : PHY : PHA
    %estate_save_dp()
    LDA.b $BF : STA.b $00 : LDA.b $C1 : STA.b $02
    LDA.b $08 : DEC : DEC : STA.b $08
    LDA.w #6 : STA.b $0A : LDA.w #4 : STA.b $0C
    LDA.w #1 : STA.b $06
    PHB : JSR EstateDoor_CaveExitFind : BCC +
    JSR EstateDoor_Stamp
  + PLB
    %estate_restore_dp()
    PLA : PLY : PLX : PLP
    JML $01AAD6
  .vanilla
  endif
  LDY.b $08 : LDX.w #$26F6 : JML $0197ED

if !EstateDoor_UseDfr1 == 1
  ; Entry M=16, X=16. Exit: SEC + X = 6x4 stamp + DB = its bank when the room's
  ; sync style is listed below, else CLC. Callers bracket with PHB/PLB.
  EstateDoor_CaveExitFind:
    JSR EstateDoor_GetStyle : BEQ .miss
    PHA
    LDX.w #0
  .scan
    LDA.l EstateDoor_CaveExitStamps,X : AND.w #$00FF : BEQ .miss_pla
    CMP $01,S : BEQ .hit
    INX #4 : BRA .scan
  .hit
    PLA
    SEP #$20 : LDA.l EstateDoor_CaveExitStamps+3,X : PHA : PLB : REP #$20
    LDA.l EstateDoor_CaveExitStamps+1,X : TAX : SEC : RTS
  .miss_pla
    PLA
  .miss
    CLC : RTS

  ; sync_style, 6x4 south-face stamp. Only built kits whose south cave exit
  ; reads as a rock mouth opt in; caves keep the native lit mouth.
  EstateDoor_CaveExitStamps:
    db $8B : dl S2PowerArt_CaveExit_S
    db $00
endif

; Spiral staircases (0x0138 UP / 0x0139 DOWN): run vanilla 4x3 copy + priority
; writes, then upgrade to 6x4 Minish Cap frames in Estate ($82) & Caves ($81/$89).
pushpc
assert read3($01A563) == $0004A9 && read3($01A566) == $8D8020 && read1($01A583) == $60
org $01A563 ; @hook module=Dungeons name=EstateDoor_SpiralStair kind=jml target=EstateDoor_SpiralStair expected_m=16 expected_x=16 expected_exit_m=16 expected_exit_x=16 protected_size=11
  JML EstateDoor_SpiralStair
EstateDoor_SpiralStairVanilla:
  LDA.w #$0004 : JSR $8D80 : RTL
assert pc() <= $01A583
pullpc

EstateDoor_SpiralStair:
  PHX                              ; preserve #$1148 (UP) / #$1160 (DOWN)
  JSL EstateDoor_SpiralStairVanilla
  LDX.b $08 : DEX : DEX
  LDA.l $7E2000,X : ORA.w #$2000 : STA.l $7E2000,X
  LDA.l $7E200A,X : ORA.w #$2000 : STA.l $7E200A,X
  JSR EstateDoor_GetStyle : BNE +
  PLX : JML $01A583
+
  ; Act 1 guard for $00DC (52,36) ($08 == #$1268) when $00AF is unsolved so
  ; GlaciaProto_CopyDCWallSeal stays sealed cleanly with zero jamb bleed.
  TAY
  LDA.b $A0 : CMP.w #$00DC : BNE .pick
  LDA.b $08 : CMP.w #$1268 : BNE .pick
  LDA.w #$00AF : JSL RoomState_TestRoom_Long : BCS .pick
  PLX : JML $01A583
.pick
  if !EstateDoor_UseDfr1 == 1
    TYA : JSR EstateDoor_FindStyleEntry : BCS +
    PLX : JML $01A583
  +
    LDA $01,S
    CMP.w #$1148 : BEQ +
      INX #3
    +
    pushns : namespace off
    LDA.l WallSel_DoorFrameStyleTable+8,X
    pullns
    BNE +
    PLX : JML $01A583
  +
    PLA
    PHB
    pushns : namespace off
    SEP #$20
    LDA.l WallSel_DoorFrameStyleTable+9,X : PHA : PLB
    REP #$20
    LDA.l WallSel_DoorFrameStyleTable+7,X : TAX
    pullns
  .do_stamp
    %estate_save_dp()
    LDA.b $BF : STA.b $00 : LDA.b $C1 : STA.b $02
    LDA.b $08 : DEC : DEC : STA.b $08
    LDA.w #6 : STA.b $0A : LDA.w #4 : STA.b $0C
    LDA.w #0 : STA.b $06
    JSR EstateDoor_Stamp
    %estate_restore_dp()
    PLB
    JML $01A583
  else
    PLA                              ; A = #$1148 (UP) or #$1160 (DOWN)
    CPY.w #$0082 : BEQ .estate_stair
    CMP.w #$1148 : BEQ +
    LDX.w #CaveArt_StairDown_N : BRA .do_stamp
  + LDX.w #CaveArt_StairUp_N : BRA .do_stamp
  .estate_stair
    CMP.w #$1148 : BEQ +
    LDX.w #EstateArt_StairDown_N : BRA .do_stamp
  + LDX.w #EstateArt_StairUp_N
  .do_stamp
    SEP #$20 : LDA.b #$45 : PHB : PHA : PLB : REP #$20
    %estate_save_dp()
    LDA.b $BF : STA.b $00 : LDA.b $C1 : STA.b $02
    LDA.b $08 : DEC : DEC : STA.b $08
    LDA.w #6 : STA.b $0A : LDA.w #4 : STA.b $0C
    LDA.w #0 : STA.b $06
    JSR EstateDoor_Stamp
    %estate_restore_dp()
    PLB
    JML $01A583
  endif

; Sealed-wall decor objects $FE7/$FE8 (4x3, N/S) and $FE9/$FEA (3x4, W/E) draw
; the bombable door's own tile data ($281E/$2AE0/$2D2A/$2F2A). In a room whose
; kit has DFR1 stamps they draw the kit's Sealed_* face instead, so they match
; the kit's bombable door. Other rooms keep the vanilla draw.
if !EstateDoor_UseDfr1 == 1
  pushpc
  assert read1($0199E6) == $A9 && read2($0199E7) == $0004 && read1($0199E9) == $4C && read2($0199EA) == $8D80
  assert read1($0199EC) == $A9 && read2($0199ED) == $0003 && read1($0199EF) == $4C && read2($0199F0) == $97F0
  assert read1($018D9D) == $60
  org $0199E6 ; @hook module=Dungeons name=EstateDoor_SealedDecorNS kind=jml target=EstateDoor_SealedDecorNS expected_m=16 expected_x=16 protected_size=6
    JML EstateDoor_SealedDecorNS : NOP #2
  org $0199EC ; @hook module=Dungeons name=EstateDoor_SealedDecorWE kind=jml target=EstateDoor_SealedDecorWE expected_m=16 expected_x=16 protected_size=6
    JML EstateDoor_SealedDecorWE : NOP #2
  pullpc

  ; Entry: M=16, X=16, X = object data offset, Y = tilemap offset, rows at [$BF]/[$CB]/[$D7]/[$DA].
  ; Exit: RTS through bank $01 (the object loop JSR'd the vanilla entry).
  EstateDoor_SealedDecorNS:
    PHY : PHX : LDA.w #$0000 : PHA : BRA EstateDoor_SealedDecor
  EstateDoor_SealedDecorWE:
    PHY : PHX : LDA.w #$0002 : PHA
  EstateDoor_SealedDecor:
    ; 1,S = shape (0 N/S, 2 W/E), 3,S = data offset, 5,S = tilemap offset
    JSR EstateDoor_GetStyle : BEQ .vanilla
    JSR EstateDoor_FindStyleEntry : BCC .vanilla
    PHB                              ; shape 2,S, data offset 4,S, tilemap 6,S
    pushns
    namespace off
    SEP #$20
    LDA.l WallSel_DoorFrameStyleTable+3,X : PHA : PLB
    REP #$20
    LDA.l WallSel_DoorFrameStyleTable+1,X : TAY
    pullns
  .lookup
    LDA.w $0000,Y : CMP.w #$FFFF : BEQ .vanilla_plb
    CMP $04,S : BEQ .found
    INY #4 : BRA .lookup
  .found
    ; First stamp word of the 4x3 / 3x4 window: N rows 0-2 cols 1-4, S rows 1-3
    ; cols 1-4 (6-word rows); W rows 1-4 cols 0-2, E rows 1-4 cols 1-3 (4-word rows).
    LDA $04,S
    CMP.w #$281E : BNE + : LDA.w #2 : BRA .start
  + CMP.w #$2AE0 : BNE + : LDA.w #14 : BRA .start
  + CMP.w #$2D2A : BNE + : LDA.w #8 : BRA .start
  + CMP.w #$2F2A : BNE .vanilla_plb : LDA.w #10
  .start
    CLC : ADC.w $0002,Y : TAX
    LDA $06,S : TAY
    LDA $02,S : BNE .we
    LDA.w #4 : STA.b $0E
  .ns_col
    LDA.w $0000,X : CMP.w #$FFFF : BEQ + : STA.b [$BF],Y
  + LDA.w $000C,X : CMP.w #$FFFF : BEQ + : STA.b [$CB],Y
  + LDA.w $0018,X : CMP.w #$FFFF : BEQ + : STA.b [$D7],Y
  + INX #2 : INY #2
    DEC.b $0E : BNE .ns_col
    BRA .done
  .we
    LDA.w #3 : STA.b $0E
  .we_col
    LDA.w $0000,X : CMP.w #$FFFF : BEQ + : STA.b [$BF],Y
  + LDA.w $0008,X : CMP.w #$FFFF : BEQ + : STA.b [$CB],Y
  + LDA.w $0010,X : CMP.w #$FFFF : BEQ + : STA.b [$D7],Y
  + LDA.w $0018,X : CMP.w #$FFFF : BEQ + : STA.b [$DA],Y
  + INX #2 : INY #2
    DEC.b $0E : BNE .we_col
  .done
    PLB : PLA : PLA : PLA
    JML $018D9D                      ; RTS in bank $01
  .vanilla_plb
    PLB
  .vanilla
    PLA : BNE .vanilla_we
    PLX : PLY : LDA.w #$0004 : JML $0199E9
  .vanilla_we
    PLX : PLY : LDA.w #$0003 : JML $0199EF
endif

incsrc "Dungeons/Data/mc_kits/glacia_estate_timber/estate_door_patterns.asm"
incsrc "Dungeons/Data/mc_kits/glacia_droplets_cave/cave_door_patterns.asm"
incsrc "Dungeons/Data/mc_kits/d6_goron_timber/d6_timber_door_patterns.asm"
incsrc "Dungeons/Data/mc_kits/d6_goron_faceted/d6_faceted_door_patterns.asm"
incsrc "Dungeons/Data/mc_kits/d1_grotto_v6/d1_grotto_door_patterns.asm"
incsrc "Dungeons/Data/mc_kits/s3_courage/s3_courage_door_patterns.asm"
incsrc "Dungeons/Data/mc_kits/d8_spire_marble/d8_spire_door_patterns.asm"
incsrc "Dungeons/Data/mc_kits/d8_aether_sandstone/wind_tribe_door_patterns.asm"
incsrc "Dungeons/Data/mc_kits/dragon_ship_timber/dragon_ship_door_patterns.asm"
incsrc "Dungeons/Data/mc_kits/d2_tail_palace/d2_tail_door_patterns.asm"
incsrc "Dungeons/Data/mc_kits/d4_zora_temple/d4_zora_door_patterns.asm"
incsrc "Dungeons/Data/mc_kits/d3_kalyxo_castle/d3_castle_door_patterns.asm"
incsrc "Dungeons/Data/mc_kits/d3_kalyxo_dungeon/d3_dungeon_door_patterns.asm"
incsrc "Dungeons/Data/mc_kits/d3_kalyxo_prison4f/d3_prison4f_door_patterns.asm"
incsrc "Dungeons/Data/mc_kits/s1_shrine_wisdom/s1_wisdom_door_patterns.asm"
incsrc "Dungeons/Data/mc_kits/s2_shrine_power/s2_power_door_patterns.asm"
incsrc "Dungeons/Data/mc_kits/d3_kalyxo_throne_059/d3_throne_door_patterns.asm"
incsrc "Dungeons/Data/mc_kits/hos_timber_a/hos_timber_a_door_patterns.asm"
incsrc "Dungeons/Data/mc_kits/kalyxo_regional_caves/kalyxo_regional_caves_door_patterns.asm"
incsrc "Dungeons/Data/mc_kits/graveyard_cavern/graveyard_cavern_door_patterns.asm"
incsrc "Dungeons/Data/mc_kits/lw_houses_timber/lw_houses_timber_door_patterns.asm"
incsrc "Dungeons/Data/mc_kits/zora_jabu_chambers/zora_jabu_chambers_door_patterns.asm"
incsrc "Dungeons/Data/mc_kits/triforce_sanctuary/triforce_sanctuary_door_patterns.asm"

; Moon Pearl ($1F) receipt handler in Girl Maku Dream-Root (OOSR $014C).
; Canon (decisions.org 2026-11-26 Option 1): Room $00F7 returned to Wind Tribe
; Temple; Room $0005 stays an optional Temporal Pyramid vault.
; Placed in Bank $62 low half ($628000..$62BFFF); entry points switch DBR=$00.

pushpc
; Native receipt $1F has written the Pearl before reaching this hook.
assert read4($098642) == $02D01FC0 && read2($098646) == $5664, "Pearl receipt hook moved"
org $098642 ; @hook module=Masks name=ShrinePearl_Receipt kind=jsl target=ShrinePearl_Receipt expected_m=8 expected_x=8
  JSL ShrinePearl_Receipt
  NOP #2
assert pc() == $098648
pullpc

ShrinePearl_Receipt:
{
  CPY.b #$1F : BNE .fast_done
  PHB : PEA.w $0000 : PLB : PLB
  PHP : SEP #$30
  STZ.b $56                          ; original Pearl receipt behavior
  LDA.b $1B : BEQ .done
  REP #$20
  LDA.b RoomIndex : CMP.w #$014C
  SEP #$20
  BNE .done
  LDA.w !CurrentMask : CMP.b #$05 : BEQ .mask_ok
  CMP.b #$06 : BNE .done
  .mask_ok
  LDA.l MoonPearl : BEQ .done
  LDA.l SavedWorld : BEQ .done
  STZ.w $02E0                        ; clear native bunny state, keep item pose
  PHX : PHY
  LDX.b #$0F
  .save
    LDA.b $00,X : PHA
  DEX : BPL .save
  JSL ResetToLinkGraphics
  JSL PlayerTransform
  SEP #$30
  LDX.b #$00
  .restore
    PLA : STA.b $00,X
  INX : CPX.b #$10 : BNE .restore
  PLY : PLX
  JSR ShrinePearl_OpenNorthDoor_Live
  .done
  PLP : PLB
  .fast_done
  RTL
}

; Room $014C north Forest tree-mouth open BG1 tilemap words (4x4 at x=28..31, y=38..41):
;   y=38 ($1338): 0x12A arch brow top     ($0968, $0969, $4969, $4968)
;   y=39 ($13B8): 0x12A arch brow inner   ($0958, $0959, $4959, $4958)
;   y=40 ($1438): N-wall jambs + 0x0E8    ($08A3, $1577, $1576, $08A2)
;   y=41 ($14B8): floor edges + glow sill ($4CAC, $1579, $1578, $0CAC)
ShrinePearl_OpenDoorTiles:
  dw $0968, $0969, $4969, $4968
  dw $0958, $0959, $4959, $4958
  dw $08A3, $1577, $1576, $08A2
  dw $4CAC, $1579, $1578, $0CAC

; Big-endian PPU BG1 VRAM word addresses for (28,38)..(28,41) in Q2 ($08DC/$08FC/$091C/$093C).
ShrinePearl_OpenDoorVram:
  dw $DC08, $FC08, $1C09, $3C09

; Internal helper (M=16, X=16; preserves X/Y/DBR): writes the 4x4 open north door
; tilemap words into $7E2000 at (28..31, 38..41).
ShrinePearl_WriteOpenDoorTiles:
{
  PHB : PHK : PLB
  PHX : PHY
  LDY.w #$0000
  LDX.w #$1338
.row
  LDA.w ShrinePearl_OpenDoorTiles+0, Y : STA.l $7E2000, X
  LDA.w ShrinePearl_OpenDoorTiles+2, Y : STA.l $7E2002, X
  LDA.w ShrinePearl_OpenDoorTiles+4, Y : STA.l $7E2004, X
  LDA.w ShrinePearl_OpenDoorTiles+6, Y : STA.l $7E2006, X
  TXA : CLC : ADC.w #$0080 : TAX
  TYA : CLC : ADC.w #$0008 : TAY
  CMP.w #$0020 : BCC .row
  PLY : PLX
  PLB
  RTS
}

; Room-load hook (called from RoomState_RestoreStarFloor, M=16 X=16, before
; Underworld_BuildAttributes builds COLMAPA and uploads BG1 to VRAM).
; When loading $014C after taking the Moon Pearl, opens the north tree-mouth so
; both BG1 tilemap and COLMAPA reflect the open passage on every re-entry.
ShrinePearl_OnRoomLoad:
{
  PHP
  REP #$30
  PHA
  LDA.b $A0 : CMP.w #$014C : BNE .done
  SEP #$20
  LDA.l MoonPearl : BEQ .done
  REP #$20
  JSR ShrinePearl_WriteOpenDoorTiles
.done
  REP #$20
  PLA
  PLP
  RTL
}

; Live mid-room reveal called from ShrinePearl_Receipt in $014C (DBR=$00, DP=$0000).
; Updates $7E2000 BG1 tilemap, $7F2000 COLMAPA, queues 4 NMI VRAM stripes into
; $7E1000, arms $14=1, and plays SFX3 #$1B (secret revealed chime).
ShrinePearl_OpenNorthDoor_Live:
{
  PHP
  PHB : PHK : PLB
  REP #$30
  PHA : PHX : PHY
  JSR ShrinePearl_WriteOpenDoorTiles
  ; Patch COLMAPA ($7F2000) for (28..31, 39..41):
  ;   row 39 ($09DC): 02 02 02 02 (solid arch brow)
  ;   row 40 ($0A1C): 04 00 00 04 (solid jambs + walkable mouth at 29..30)
  ;   row 41 ($0A5C): 00 00 00 00 (walkable threshold sill)
  LDA.w #$0202
  STA.l $7F2000+$09DC
  STA.l $7F2000+$09DE
  LDA.w #$0004 : STA.l $7F2000+$0A1C
  LDA.w #$0400 : STA.l $7F2000+$0A1E
  LDA.w #$0000
  STA.l $7F2000+$0A5C
  STA.l $7F2000+$0A5E

  ; Queue 4 VRAM stripes (12 B each = $30 B) into $7E1000 buffer.
  LDY.w #$0000
.vram_row
  TYA : LSR #2 : TAX
  LDA.w ShrinePearl_OpenDoorVram, X : PHA
  LDA.l $7E1000 : TAX
  PLA : STA.l $7E1002, X
  LDA.w #$0700 : STA.l $7E1004, X
  LDA.w ShrinePearl_OpenDoorTiles+0, Y : STA.l $7E1006, X
  LDA.w ShrinePearl_OpenDoorTiles+2, Y : STA.l $7E1008, X
  LDA.w ShrinePearl_OpenDoorTiles+4, Y : STA.l $7E100A, X
  LDA.w ShrinePearl_OpenDoorTiles+6, Y : STA.l $7E100C, X
  TXA : CLC : ADC.w #$000C : STA.l $7E1000
  TYA : CLC : ADC.w #$0008 : TAY
  CMP.w #$0020 : BCC .vram_row

  LDA.l $7E1000 : TAX
  LDA.w #$FFFF : STA.l $7E1002, X
  SEP #$20
  LDA.b #$01 : STA.l $7E0014
  LDA.b #$1B : STA.l $7E012F
  REP #$30
  PLY : PLX : PLA
  PLB
  PLP
  RTS
}

; Retired no-op: Masks/mask_routines.asm still JSLs this from LinkMain_FrameHook.
; The $00F7 $6C hop-gap frame is gone ($00F7 returned to Wind Tribe Temple).
Origins_PlatformFrame:
{
  RTL
}

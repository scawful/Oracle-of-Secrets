; Type-1 custom object 0x6E handler in Bank $73 tail (invoked via ExpandedObject3 in Bank $01).
; Subtype 0: prison wood table (room $64). Subtype 1: Minish cell wall hole (room $65).
; Subtype 2 is two-hit mine rubble; subtype 3 accepts earlier placements.

; Entered M16/X16 from Bank $01 RoomDraw via ExpandedObject3 (JSL).
; [$BF] is a 24-bit DP pointer to the tilemap buffer; Y is current offset.
; Must restore M16/X16, $00/$02, X, DB and return with RTL.
CustomObjectHandler3:
{
  PHB : PHK : PLB
  PHX

  LDA $B2 : ASL #2 : ORA $B4
  CMP.w #$0002 : BCC .prison
  CMP.w #$0004 : BCC .rubble
  CMP.w #$0007 : BCS .unused
  BRA .draw
.rubble
  ; Registration returns the current visual subtype for this visit.
  JSL LooseRubble_Register : BCC .unused
  BRA .draw
.prison
  CMP.w #$0001 : BNE .draw
  ; The $65 crawl mouth is a Lens secret: leave the wall cover in the buffer.
  ; Lens_SyncHiddenHole (Items/col21_items.asm) puts the mouth in VRAM.
  LDA $A0 : CMP.w #!LensHole65_Room : BNE .hole
  CPY.w #!LensHole65_Offset : BEQ .unused
.hole
  LDA.w #$0001
  BRA .draw
.unused
  PLX : PLB : RTL
.draw
  ASL : TAX
  STZ $03
  LDA $00 : PHA
  LDA $02 : PHA
  LDA .ObjOffset, X
  TAX

  .lineLoop
    LDA .ObjData, X : BNE .continue
      BRA .Done
    .continue
    PHY
    STA $00

    -- ; Tiles loop
      INX : INX
      LDA .ObjData, X : BEQ +
        STA [$BF], Y
      +

      INY : INY
      LDA $00 : DEC : STA $00 : AND #$001F : BNE +
        LDA $00 : XBA : AND #$00FF : STA $00
        PLA
        CLC : ADC $00 : TAY
        INX : INX
        BRA .lineLoop
      +

    BRA --

  .Done

  PLA : STA $02
  PLA : STA $00

  PLX
  PLB
  RTL

  pushpc
  org $73F400 ; @manifest-org-bank=$73
  .ObjOffset
    dw .PrisonTable-.ObjData    ; 00: room $64 wood table
    dw .MinishWallHole-.ObjData ; 01: room $65 Minish wall hole

    dw .LooseRubble-.ObjData    ; 02: intact
    dw .CrackedRubble-.ObjData  ; 03: damage frame

    dw .ZoraRimWest-.ObjData   ; 04: Zora Temple BG2 rim
    dw .ZoraRimPlatform-.ObjData   ; 05: Zora Temple BG2 rim
    dw .ZoraRimEast-.ObjData   ; 06: Zora Temple BG2 rim

  .ObjData
    .PrisonTable
      incbin Objects/Data/prison_table.bin
    .MinishWallHole
      incbin Objects/Data/minish_wall_hole.bin
    .LooseRubble
      incbin Objects/Data/loose_rubble.bin
    .CrackedRubble
      incbin Objects/Data/cracked_rubble.bin
    .ZoraRimWest
      incbin Objects/Data/zora_rim_west.bin
    .ZoraRimPlatform
      incbin Objects/Data/zora_rim_platform.bin
    .ZoraRimEast
      incbin Objects/Data/zora_rim_east.bin
}
assert pc() <= $73F600
pullpc

; =========================================================
; Wayward Village Bar pass-through exit router (Bank $2B, Items/all_items.asm)
;
; Room $0103 left half ($22 < $0700) connects two overworld doorways on OW $23:
;   - South Front Door ($42): $20 >= $2100 inside room $0103
;   - North Backdoor   ($43): $20 <  $2100 inside room $0103
; Right half ($22 >= $0700) belongs to Cottage $44 and stays untouched.
;
; Vanilla LoadOverworldFromUnderworld ($02E4BD) unconditionally restores
; $7EC140-$7EC171 and $0696 from whichever entrance Link entered, sending
; pass-through exits back out the entry door. This precheck refreshes the
; exit cache and $0696/$0698 by the door half Link is leaving before
; LoadCachedEntranceProperties runs.
; Also supplies the OW $23 closed-door cell ($1112) for Room $0106 (Richard
; Shed, Entrance $48) when $0696 is unset so OverworldDoor_ExitOpen opens the
; wooden door cleanly on exit.
; =========================================================

pushpc
org $02E4BD ; @hook module=Overworld name=VillageBar_ExitPrecheck kind=jsl target=VillageBar_ExitPrecheck expected_m=16 expected_x=8
  JSL VillageBar_ExitPrecheck
  NOP
assert pc() == $02E4C2
pullpc

; Entry/Exit: M=16, X=8, DB=$02 (restored on return), N/Z/C matching `LDA $A0 : CMP #$0104`.
VillageBar_ExitPrecheck:
{
  LDA.b $A0 : CMP.w #$0103 : BNE .check_shed
  LDA.b $22 : CMP.w #$0700 : BCS .exit ; Right half ($44 cottage): keep caller cache

  PHB : PHK : PLB
  PHX : PHY

  ; Preserve live sprite sheets ($7EC164-$7EC167) if cache already tracks OW $23.
  LDY.b #$00
  LDA.l $7EC140 : CMP.w #$0023 : BNE .no_preserve
    LDY.b #$01
    LDA.l $7EC164 : PHA
    LDA.l $7EC166 : PHA
  .no_preserve

  LDA.b $20 : CMP.w #$2100 : BCS .front_door

  ; North exit -> Backdoor $43 (back alley)
  LDA.w #$FFFF : STA.w $0696
  STZ.w $0698
  LDX.b #$30
  .copy_back
    LDA.w BarBackdoor_Cache, X
    STA.l $7EC140, X
    DEX : DEX
    BPL .copy_back
  BRA .after_copy

  .front_door
  ; South exit -> Front door $42 (village street)
  ; R24 raised the front door one row: entrance cell $13DA, closed pair $145A.
  LDA.w #$145A : STA.w $0696
  STZ.w $0698
  LDX.b #$30
  .copy_front
    LDA.w BarFrontdoor_Cache, X
    STA.l $7EC140, X
    DEX : DEX
    BPL .copy_front

  .after_copy
  TYA : AND.w #$00FF : BEQ .no_restore
    PLA : STA.l $7EC166
    PLA : STA.l $7EC164
  .no_restore

  PLY : PLX
  PLB

  .exit
  LDA.b $A0 : CMP.w #$0104
  RTL

  .check_shed
  ; Room $0106 (Richard Shed, Entrance $48): $0F:9D90 is $0000 in current
  ; base ROM, skipping OverworldDoor_ExitOpen on OW $23 exit. Supply the
  ; closed door map16 cell $1112 ((9,34) = $00FB/$00FC) only when unset.
  CMP.w #$0106 : BNE .check_hall_of_secrets
    LDA.l $7EC140 : CMP.w #$0023 : BNE .exit
    LDA.w $0696 : BNE .exit
    LDA.w #$1112 : STA.w $0696
    STZ.w $0698
    BRA .exit

  .check_hall_of_secrets
  ; Room $0012 (Hall of Secrets -> Exit #1 -> SW $80 Old Maku Tree Grove):
  ; Unconditionally re-seed $7EC100-$7EC131 and clear SpecialOverworld_MapSavedFlag
  ; ($7EC137). Opening the World Map on Light/Dark World overwrites $7EC108/$7EC10A
  ; for Link's blinking dot while leaving $7EC100 == $002A, so skipping on
  ; `$7EC100 == $002A` would keep clobbered return coordinates when leaving SW $80.
  CMP.w #$0012 : BNE .check_tail_palace
    PHB : PHK : PLB
    PHX
    LDX.b #$30
    .copy_sw80_return
      LDA.w SW80_MakuReturnCache, X
      STA.l $7EC100, X
      DEX : DEX
      BPL .copy_sw80_return
    SEP #$20
    LDA.b #$00 : STA.l $7EC137 ; Clear SpecialOverworld_MapSavedFlag
    REP #$20
    PLX
    PLB
    BRA .exit

  .check_tail_palace
  ; Room $005F (D2 Tail Palace entrance -> Exit #4 -> OW $2F):
  ; Ensure OW $2F overlay bit 5 ($20) in $7EF2AF is set before
  ; Overworld_LoadOverlay runs so exiting Rm $005F never traps Link inside
  ; the closed purple doorway tiles ($0A91/$0A96 at $0328/$03A8). Never runs
  ; when approaching OW $2F on the overworld, preserving earned D2 opening.
  CMP.w #$005F : BNE .exit
    SEP #$20
    LDA.l $7EF2AF : ORA.b #$20 : STA.l $7EF2AF
    REP #$20
    BRA .exit
}

; Captured live $7EC100-$7EC131 (25 words / 50 bytes) on OW $2A -> SW $80.
SW80_MakuReturnCache:
  dw $002A, $0016, $0A00, $04A0, $0A63, $0518, $002A, $0014
  dw $0A6F, $051F, $0A00, $0B1E, $0400, $0500, $0920, $0C00
  dw $0300, $0600, $2000, $0A3F, $0000, $0000, $0000, $0000
  dw $0000

; Captured live $7EC140-$7EC171 (25 words / 50 bytes) on OW $23 -> room $0103.
; R24: door one row higher, so scroll Y / Link Y / trigger Y are -$10 and the
; tilemap origin ($84 = (vramY&$FFF0)<<3 | (vramX&$FFF0)>>3) is -$80.
BarFrontdoor_Cache:
  dw $0023, $0016, $0A18, $0860, $0A78, $08D8, $0023, $10CC
  dw $0A87, $08DF, $0800, $0B1E, $0600, $0900, $0720, $0C00
  dw $0500, $0A00, $2000, $0A3F, $0000, $000B, $FFF5, $0000
  dw $0000

BarBackdoor_Cache:
  dw $0023, $0016, $09C9, $0860, $0A29, $08D8, $0023, $0DCC
  dw $0A38, $08DF, $0800, $0B1E, $0600, $0900, $0720, $0C00
  dw $0500, $0A00, $2000, $0A3F, $0000, $FFFA, $0006, $0000
  dw $0000

print "End of village_bar_exit.asm        ", pc

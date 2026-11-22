; =========================================================
; Wolf Mask
; Dig for treasure ability (shovel)
; =========================================================

UpdateWolfPalette:
{
  PHP : REP #$10 : SEP #$20
  LDX.w #WolfPalette&$FFFF
  LDA.b #WolfPalette>>16
  JSL Mask_LoadSp7PaletteTimed
  PLP
  RTL
}

; =========================================================

WolfPalette:
  dw $7BDE, $7FFF, $2F7D, $19B5, $3A9C, $14A5, $1A3D, $14B6
  dw $4650, $362A, $3F4E, $162B, $318A, $39CC, $1CE7, $76D1
  dw $6565, $7271, $14B5, $459B, $3D95, $22D0, $567C, $1890
  dw $7616, $0000

; =========================================================

; Multi-spot Wolf Mask guaranteed dig caches (Ranch + Mt. Crenel & Volcanic Caldera).
; Uses reserved bits 1..4 of WolfDigFlags ($7EF3A0, Core/sram.asm); other digs retain RNG.
!WolfDig_CrenelVine     = $02  ; LW $36 (21, 5) NW Vine/Climb Overlook -> 20 Rupees ($36)
!WolfDig_GaroSwitchback = $04  ; LW $3F (57,36) East Switchback Ruin Alcove -> 50 Rupees ($41)
!WolfDig_CalderaRidge   = $08  ; SW $B0 ( 9, 1) NW Volcanic Terrace Alcove -> 10 Bombs ($31)
!WolfDig_CalderaShore   = $10  ; SW $B9 (50,55) SE Volcanic Shore Ruin Alcove -> 100 Rupees ($40)
!WolfDig_CustomTile16   = $0FF2

; 7-byte records: db area_parent : dw x_px, y_px : db flag_mask, item_id (terminated by $FF)
WolfDig_CacheTable:
  db $00 : dw $0130, $0090 : db !WolfDig_RanchCache,     $36 ; Ranch cache (20 Rupees)
  db $36 : dw $0150, $0050 : db !WolfDig_CrenelVine,     $36 ; Mt. Crenel NW Vine Overlook (20 Rupees)
  db $36 : dw $0390, $0240 : db !WolfDig_GaroSwitchback, $41 ; Garo Desert East Ruin Alcove (50 Rupees)
  db $B0 : dw $0090, $0010 : db !WolfDig_CalderaRidge,   $31 ; Caldera NW Ridge Alcove (10 Bombs)
  db $B0 : dw $0320, $0370 : db !WolfDig_CalderaShore,   $40 ; Caldera SE Volcanic Shore Alcove (100 Rupees)
  db $FF

; Admit custom Mt. Crenel soft-ash Wolf Dig Tile16 ($0FF2) into Overworld_ShovelCheck
; without overlapping Liftables_SwordSkip072A ($1BBE36) or SkyTileType_GuardVoidDig ($1BBE3E).
; Entry: M=16, X=16, X = map16 offset. Exit: M=16, X=16.
WolfDig_CheckCustomTile:
{
  LDA.l $7E2000, X
  CMP.w #!WolfDig_CustomTile16 : BNE .vanilla
  PHA
  JML $1BBE3E
  .vanilla
  JML $1BBDF3
}

; Guaranteed table-driven Wolf Dig caches; other digs retain the original RNG and carry gate.
; Entry: M=8/X=8, DBR=$07, C from AncillaAdd_ShovelDirt (set = full).
; The vanilla shovel caller saves its phase X across this JSL.
WolfDig_SpawnPrize:
{
  PHP
  BCS .random
  LDA $02B2 : CMP.b #$03 : BNE .random
  LDA $1B : BNE .random
  LDA.l WORLDFLAG : BNE .random ; ordinary Light World ($00-$3F) & Special OW ($80-$BF)
  BRA .target

  .random
  PLP
  JML $1DFD4B ; DigGame_SpawnPrize; preserve incoming C/M/X/DBR

  .target
  PHX : PHY
  REP #$20
  LDA $2F : AND.w #$00FF : TAX
  ; Same Y=2 probe offsets as TileDetect_MainHandler, indexed by facing.
  LDA.l $07D02C, X : CLC : ADC $22 : AND.w #$FFF0 : PHA ; 3,S = target_x
  LDA.l $07CFDC, X : CLC : ADC $20 : AND.w #$FFF0 : PHA ; 1,S = target_y

  LDX.b #$00
  .loop
  SEP #$20
  LDA.l WolfDig_CacheTable, X
  CMP.b #$FF : BEQ .other_tile
  CMP $8A : BNE .next
  REP #$20
  LDA.l WolfDig_CacheTable+1, X
  CMP $03, S : BNE .next
  LDA.l WolfDig_CacheTable+3, X
  CMP $01, S : BEQ .matched
  .next
  SEP #$20
  TXA : CLC : ADC.b #$07 : TAX
  BRA .loop

  .matched
  PLA : PLA ; drop target_y & target_x (M=16)
  SEP #$20
  LDA.l WolfDigFlags : AND.l WolfDig_CacheTable+5, X : BNE .done

  ; Item receipt needs one of the first five ancilla slots. A full pool
  ; leaves the cache unclaimed so it can be dug again after effects clear.
  LDY.b #$04
  .slot
  LDA $0C4A, Y : BEQ .grant
  DEY : BPL .slot
  BRA .done

  .grant
  LDA.l WolfDigFlags : ORA.l WolfDig_CacheTable+5, X : STA.l WolfDigFlags
  STZ $02E9
  LDA.l WolfDig_CacheTable+6, X
  TAY
  JSL Link_ReceiveItem

  .done
  PLY : PLX : PLP
  RTL

  .other_tile
  REP #$20
  PLA : PLA
  SEP #$20
  PLY : PLX : PLP
  JML $1DFD4B
}
assert pc() <= $398000 ; do not cross the Wolf bank

; =========================================================

LinkItem_Flute = $07A3DB
LinkItem_Shovel =  $07A32C

; Admit custom Mt. Crenel soft-ash Wolf Dig spot Tile16 ($0FF2) into vanilla Overworld_ShovelCheck.
assert read4($1BBDEF) == $7E2000BF, "Overworld_ShovelCheck tile16 load moved"
org $1BBDEF ; @hook module=Masks name=WolfDig_CheckCustomTile kind=jml target=WolfDig_CheckCustomTile expected_m=16 expected_x=16 protected_size=4
  JML WolfDig_CheckCustomTile
assert pc() == $1BBDF3

; LinkItem_Shovel
org $07A3B2
  NOP #5

; Replace only the vanilla prize call; the dirt/tile checks stay intact.
org $07A3B7 ; @hook module=Masks name=WolfDig_SpawnPrize kind=jsl target=WolfDig_SpawnPrize expected_m=8 expected_x=8
  JSL WolfDig_SpawnPrize
assert pc() == $07A3BB

; DigGame_SpawnPrize
org $1DFD5E
  NOP #5

; =========================================================

org $07A313
LinkItem_ShovelAndFlute:
{
  ; Play flute or use the Wolf Mask
  JSL MaskBinding_IsOcarina : NOP
  BNE .use_wolf_mask
    BRL LinkItem_Flute
  .use_wolf_mask
  JMP LinkItem_WolfMask
}
; assert pc() <= $07A31F

; =========================================================

; Bank 07 Free Space
pullpc

LinkItem_WolfMask:
{
  LDA $02B2 : CMP #$03 : BNE .equip
    JSR LinkItem_Shovel
  .equip
  LDA.b #$03
  JSL Link_TransformMask
  .return
  RTS
}

print "End of Masks/wolf_mask.asm        ", pc
pushpc


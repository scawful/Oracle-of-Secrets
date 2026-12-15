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
!WolfDig_CalderaRidge   = $08  ; SW $B0 (10,12) NW Volcanic Terrace pocket -> 10 Bombs ($31)
!WolfDig_CalderaShore   = $10  ; SW $B9 (50,55) SE Volcanic Shore Ruin Alcove -> 100 Rupees ($40)
!WolfDig_CustomTile16   = $0FF2

; 7-byte records: db area_parent : dw world_x_px, world_y_px : db flag_mask, item_id
; (terminated by $FF). WolfDig_SpawnPrize and the Wolf Scent beacon in
; Masks/form_abilities.asm compare these words with Link's world position
; ($22/$20) and the camera ($E2/$E8). An overworld screen's world origin is
; X = (screen & 7) * $200, Y = ((screen & $3F) >> 3) * $200, so area-local tile
; coordinates (the 64x64 x,y that z3ed overworld-get-tile and map plans use)
; must be offset by the parent screen's origin. Before this macro the $36 and
; $B0 rows stored area-local pixels, which no Link position can reach there.
macro WolfDigCache(parent, tile_x, tile_y, flag, item)
  db <parent>
  dw ((<parent>&$07)<<9)+(<tile_x><<4)
  dw (((<parent>&$3F)>>3)<<9)+(<tile_y><<4)
  db <flag>, <item>
endmacro

WolfDig_CacheTable:
  %WolfDigCache($00, 19,  9, !WolfDig_RanchCache,     $36) ; Ranch cache (20 Rupees), world ($0130,$0090)
  %WolfDigCache($36, 21,  5, !WolfDig_CrenelVine,     $36) ; Mt. Crenel NW Vine Overlook (20 Rupees), world ($0D50,$0C50)
  %WolfDigCache($36, 57, 36, !WolfDig_GaroSwitchback, $41) ; Garo Desert East Ruin Alcove (50 Rupees), world ($0F90,$0E40)
  %WolfDigCache($B0, 10, 12, !WolfDig_CalderaRidge,   $31) ; Caldera NW terrace pocket (10 Bombs), world ($00A0,$0CC0); was (9,1) inside the north cliff
  %WolfDigCache($B0, 50, 55, !WolfDig_CalderaShore,   $40) ; Caldera SE Volcanic Shore Alcove (100 Rupees), world ($0320,$0F70)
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

; Suppress vanilla weapon OAM for forms that must not draw one:
;   Wolf Link digging with Mole Mitts claws ($037A == 1): vanilla floating brown Shovel.
;   Deku Link in hover/launch/drop ($5D == $0A) or burrowed in a flower ($4B == $0C):
;     LinkOAM_NoAux still routes here when $3A.7 / $037A / $0301 / $0308 / $0360 are set and
;     the Recoil pose ($05, dropped freefall) carries real sword tiles; $4B == $0C hides the body
;     but the weapon path never checks it, so a lone sword piece drew with no Link (J-02).
; Entry: M=16, X=16 from $0DA635 JSR LinkOAM_SetWeaponVRAMOffsets.
WolfDig_FilterShovelWeapon:
{
  SEP #$20
  LDA.l $7E02B2 : CMP.b #$01 : BEQ .deku
                  CMP.b #$03 : BNE .normal
  LDA.l $7E037A : CMP.b #$01 : BNE .normal
  .suppress
    REP #$30
    JML $0DABC8 ; LinkOAM_SetWeaponVRAMOffsets.fail -> SEC : RTS
  .deku
  LDA.l $7E005D : CMP.b #$0A : BEQ .suppress
  LDA.l $7E004B : CMP.b #$0C : BEQ .suppress
  .normal:
  REP #$30
  LDY.b $02
  JML $0DAB72
}

; When Wolf Link digs Facing Up ($2F=0) or Down ($2F=2), swap Pose $0C sideways head/flip
; cleanly to upright Up/Down Wolf Head ($000/$005) while preserving all non-Wolf/Side steps.
; Entry: M=16, X=16 from $0DA964. Sets $0E and returns 16-bit step ID in A.
WolfDig_ResolvePoseStep:
{
  PHX : TYX
  LDA.l $0D85FB,X ; LinkOAM_AnimationSteps,Y
  PLX
  PHA
  SEP #$20
  LDA.l $7E02B2 : CMP.b #$03 : BNE .passthrough
  LDA.l $7E0354 : CMP.b #$0C : BNE .passthrough
  LDA.l $7E002F
  BEQ .up
  CMP.b #$02 : BEQ .down
  .passthrough:
  REP #$20
  PLA
  STA.b $0E
  RTL
  .up:
  REP #$20
  PLA
  LDA.w #$0000 ; H=R00C2 Up Wolf Head, PoseData=(0,0,$00)
  STA.b $0E
  RTL
  .down:
  REP #$20
  PLA
  LDA.w #$0005 ; H=R00C1 Down Wolf Head, PoseData=(0,0,$00)
  STA.b $0E
  RTL
}

; Redirect Wolf Down/Up Dig body DMA to Mole Mitts Down (R22 C0..C2) & Up (R22 C3..C5).
; Side Dig (L/R) stays on vanilla Shovel steps (R03C7 -> R05C5 -> R02C7).
; Entry: M=16, X=16 from $00866D. Stores Body DMA offset in $0AD0 and preserves A/X width.
WolfDig_SelectBodyDma:
{
  SEP #$20
  ; Never redirect Link body DMA to Mole Mitts during Boot/Title/FileSelect ($00..$05).
  LDA.l $7E0010 : CMP.b #$06 : BCC .vanilla
  LDA.l $7E02B2 : CMP.b #$03 : BNE .vanilla
  LDA.l $7E0354 : CMP.b #$0C : BNE .vanilla
  LDA.l $7E002F
  BEQ .up_dig
  CMP.b #$02 : BEQ .down_dig
  .vanilla:
  REP #$20
  LDA.l $0095F4,X ; LinkOAM_BodyAddresses,X
  STA.w $0AD0
  RTL
  .down_dig:
  LDA.l $7E0300
  CMP.b #$03 : BCC +
    LDA.b #$02
  +
  ASL #6
  REP #$20
  AND.w #$00FF
  CLC : ADC.w #$D800 ; R22 C0/C1/C2 ($8000 + $5800)
  STA.w $0AD0
  RTL
  .up_dig:
  LDA.l $7E0300
  CMP.b #$03 : BCC +
    LDA.b #$02
  +
  ASL #6
  REP #$20
  AND.w #$00FF
  CLC : ADC.w #$D8C0 ; R22 C3/C4/C5 ($8000 + $58C0)
  STA.w $0AD0
  RTL
}
assert pc() <= $390000 ; keep Wolf bank strictly within $388000..$38FFFF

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

; Suppress wooden Shovel weapon OAM while Wolf Link digs with Mole Mitts claws
assert read4($0DAB6E) == $02A430C2, "LinkOAM_SetWeaponVRAMOffsets preamble moved"
org $0DAB6E ; @hook module=Masks name=WolfDig_FilterShovelWeapon kind=jml target=WolfDig_FilterShovelWeapon expected_m=16 expected_x=16 protected_size=4
  JML WolfDig_FilterShovelWeapon
assert pc() == $0DAB72

; Use directional Up/Down head & upright pose for Wolf Dig (Pose $0C)
assert read4($0DA964) == $8585FBB9 && read1($0DA968) == $0E, "LinkOAM_DrawPose step fetch moved"
org $0DA964 ; @hook module=Masks name=WolfDig_ResolvePoseStep kind=jsl target=WolfDig_ResolvePoseStep expected_m=16 expected_x=16 protected_size=5
  JSL WolfDig_ResolvePoseStep
  NOP
assert pc() == $0DA969

; Redirect Down/Up Wolf Dig body DMA to Mole Mitts R22 cells
assert read4($00866D) == $8D95F4BD && read2($008671) == $0AD0, "NMI BodyAddresses load moved"
org $00866D ; @hook module=Masks name=WolfDig_SelectBodyDma kind=jsl target=WolfDig_SelectBodyDma expected_m=16 expected_x=16 protected_size=6
  JSL WolfDig_SelectBodyDma
  NOP #2
assert pc() == $008673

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


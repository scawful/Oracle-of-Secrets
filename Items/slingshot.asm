; =============================================================================
; Conn's Slingshot -> Full Bow & Arrow -> Silver Arrows Progression
; =============================================================================
; Authentic reconstruction from Conn's Zelda 3 custom item archive
; (`24_all/slingshot4bit.bin`, `ball_n_chain_applied.sfc`, `Stargate` HUD icon):
;
;   1. D1 Mushroom Grotto (`Rm $002A` Big Chest `slot[13]`) grants Conn's
;      Slingshot (`$4E`), sharing the `$7EF340` Bow slot (`$01`/`$02`) and
;      `$7EF377` ammo counter while `SlingshotBowFlags ($7EF3C3)` keeps
;      `!Slingshot_Owned` distinct from `!FullBow_Owned`.
;   2. Firing while in Slingshot tier renders Conn's tunic-invariant in-hand
;      Slingshot tiles (`$7E:9800..$7E:98BF`), VBlank-streams shaded stone
;      pebbles (`$42A0/$43A0`) and floor pebble drops (`$4630/$4730`), halves
;      positive arrow damage (`2 <= A < $40`, min 1) while preserving crystal
;      switches, eye statues, and enemy deflections, caps pebble flight at 64
;      frames (~192 px / 12 tiles), and cleanly despawns on impact (no wall
;      arrow `$0A`).
;   3. D3 Kalyxo Castle (`Rm $0066` Small Chest `slot[37]`) grants Full Bow &
;      Arrow (`$0B`), setting `!FullBow_Owned`, restoring `MinishCapLinkSheet`
;      hand tiles + `HorseItemRestore` / arrow drops, unlocking Mounted Epona
;      Bow, and leaving Silver Arrows (`$3B` / `$7EF340 >= $03`) 100% intact.
;   4. Legacy saves / tests with `$7EF340 != 0` and `$7EF3C3 == 0` lazy-migrate
;      to `!SlingshotBow_Init | !FullBow_Owned` for full backward compatibility.
;
; Proposed D1 Slingshot pickup text (HELD for Scawful's OK; zero Core/messages.org edits):
;   "You got the Slingshot! Press Y to fire stone pebbles at switches and enemies."
;
; Memory & Bank budget:
;   - Bank $2B delta = 0 B (code & 4bpp assets live in Bank $68: $689000-$689FFF).
;   - SRAM: `SlingshotBowFlags` = $7EF3C3 (1 B).
;   - WRAM: $7F5F29..$7F5F35 (13 B inside MidframeGuards slice).
; =============================================================================

!SLINGSHOT_NMI_UPLOAD = 1
!SLINGSHOT_MENU_HOOKS = 1

!Slingshot_ReceiptId        = $4E
!Slingshot_GfxReceiptId     = $3B
!Slingshot_PebbleMaxFrames  = 64
!Slingshot_AncillaSlots     = 10

pushpc

; -----------------------------------------------------------------------------
; Graphics & Room-Entry Sync Hooks
; -----------------------------------------------------------------------------

; Graphics_LoadCommonSprLong ($00:E387): clear VRAM cache, sync hand RAM & queue
; Slingshot pebble/drop NMI DMA when reloading common sprite sheet SP-0/SP-1.
org $00E387 ; @hook module=Items name=Slingshot_CommonSprHook kind=jml target=Slingshot_OnCommonSprLoad expected_m=8 expected_x=8
  assert read4($00E387) == $158D80A9 && read1($00E38B) == $21, "Unexpected Graphics_LoadCommonSprLong preimage at $00E387"
  JML Slingshot_OnCommonSprLoad|$800000
  NOP
assert pc() == $00E38C

; Graphics_LoadChrHalfSlot ($00:E3FA): sync Slingshot/Bow hand RAM & VRAM across
; all dungeon/overworld/doorway room CHR transitions before running half-slot.
org $00E3FA ; @hook module=Items name=Slingshot_RoomGfxHook kind=jml target=Slingshot_OnRoomGfxLoad expected_m=8 expected_x=8
  assert read4($00E3FA) == $F00AAAAE && read1($00E3FE) == $D2, "Unexpected Graphics_LoadChrHalfSlot preimage at $00E3FA"
  JML Slingshot_OnRoomGfxLoad|$800000
  NOP
assert pc() == $00E3FF

; LinkItem_Bow ($07:A013): replay LDA #$01 : TSB $50 and sync Link hand + VRAM.
org $07A013 ; @hook module=Items name=Slingshot_ShootBowHook kind=jsl target=Slingshot_OnShootBow expected_m=8 expected_x=8
  assert read4($07A013) == $500401A9, "Unexpected LinkItem_Bow preimage at $07A013"
  JSL Slingshot_OnShootBow
assert pc() == $07A017

; -----------------------------------------------------------------------------
; Pebble Projectile Lifecycle & Damage Hooks (Ancilla $09 / Class $06)
; -----------------------------------------------------------------------------

; AncillaAdd_Arrow ($09:90C5): set pebble 64-frame cap when Slingshot is active.
org $0990C5 ; @hook module=Items name=Slingshot_AddArrowHook kind=jsl target=Slingshot_OnAddArrow expected_m=8 expected_x=8
  assert read4($0990C5) == $5E9D08A9 && read1($0990C9) == $0C, "Unexpected AncillaAdd_Arrow preimage at $0990C5"
  JSL Slingshot_OnAddArrow
  NOP
assert pc() == $0990CA

; Ancilla09_Arrow ($08:A152): decrement pebble range timer & suppress Silver sparkles.
org $08A152 ; @hook module=Items name=Slingshot_TickPebbleHook kind=jml target=Slingshot_TickPebble expected_m=8 expected_x=8
  assert read4($08A152) == $7EF340AF && read2($08A156) == $0429, "Unexpected Ancilla09_Arrow sparkle preimage at $08A152"
  JML Slingshot_TickPebble
  NOP #2
assert pc() == $08A158

; Ancilla09_Arrow wall/sprite impact ($08:A206): despawn pebble instead of arrow $0A.
org $08A206 ; @hook module=Items name=Slingshot_ImpactHook kind=jml target=Slingshot_OnPebbleImpact expected_m=8 expected_x=8
  assert read4($08A206) == $C90E20B9 && read1($08A20A) == $1B, "Unexpected Ancilla09_Arrow impact preimage at $08A206"
  JML Slingshot_OnPebbleImpact
  NOP
assert pc() == $08A20B

; Ancilla_CheckDamageToSprite Silver Arrow check ($06:ECC9): block Silver check in Slingshot tier.
org $06ECC9 ; @hook module=Items name=Slingshot_SilverCheckHook kind=jsl target=Slingshot_CheckSilverArrow expected_m=8 expected_x=8
  assert read4($06ECC9) == $7EF340AF && read2($06ECCD) == $03C9, "Unexpected Silver Arrow check preimage at $06ECC9"
  JSL Slingshot_CheckSilverArrow
  NOP #2
assert pc() == $06ECCF

; Ancilla_CheckDamageToSprite damage compare ($06:EE0D): halve positive pebble damage < $40.
org $06EE0D ; @hook module=Items name=Slingshot_DamageScaleHook kind=jsl target=Slingshot_ScaleDamage expected_m=8 expected_x=8
  assert read4($06EE0D) == $900CE2DD && read4($06EE11) == $0CE29D03, "Unexpected Damage compare preimage at $06EE0D"
  JSL Slingshot_ScaleDamage
  NOP #4
assert pc() == $06EE15

; -----------------------------------------------------------------------------
; Item Receipt ($4E Slingshot, $0B Full Bow, $3B Silver Arrows) Hooks
; (Disjoint from all BombchuReceipt hooks at $07B594, $098617.., $08C5C1, $08C6A4, $00D4ED)
; -----------------------------------------------------------------------------

; Link_Chest ($07:B590): skip Link_ReceiveItemAlternates when chest yields $4E.
org $07B590 ; @hook module=Items name=Slingshot_ChestOverflowHook kind=jml target=Slingshot_ChestOverflowCheck expected_m=8 expected_x=8
  assert read4($07B590) == $28300CA4, "Unexpected Link_Chest overflow preimage at $07B590"
  JML Slingshot_ChestOverflowCheck
assert pc() == $07B594

; AncillaAdd_ItemReceipt entry ($09:8600): handle $4E directly & snapshot $7EF340.
org $098600 ; @hook module=Items name=Slingshot_ReceiptEntryHook kind=jml target=Slingshot_ReceiptEntry expected_m=8 expected_x=8
  assert read4($098600) == $D8AD01A0 && read1($098604) == $02, "Unexpected AncillaAdd_ItemReceipt entry at $098600"
  JML Slingshot_ReceiptEntry
  NOP
assert pc() == $098605

; AncillaAdd_ItemReceipt post-SRAM write ($09:8648): preserve Silver & mark !FullBow_Owned on $0B/$3B.
org $098648 ; @hook module=Items name=Slingshot_PostReceiptHook kind=jsl target=Slingshot_PostReceiptSram expected_m=8 expected_x=8
  assert read4($098648) == $4BC004A9 && read2($09864C) == $06F0, "Unexpected AncillaAdd_ItemReceipt $098648 preimage"
  JSL Slingshot_PostReceiptSram
assert pc() == $09864C

; AncillaAdd_ItemReceipt chest coordinates ($09:885D): place $4E above chest (-4 Y, 0 X).
org $09885D ; @hook module=Items name=Slingshot_ReceiptOffsetHook kind=jml target=Slingshot_ReceiptChestOffset expected_m=8 expected_x=8
  assert read4($09885D) == $20C20385, "Unexpected AncillaAdd_ItemReceipt chest offset preimage at $09885D"
  JML Slingshot_ReceiptChestOffset
assert pc() == $098861

; Ancilla22_ItemReceipt message ($08:C5BA): hold $4E receipt dialogue pending Scawful's OK.
org $08C5BA ; @hook module=Items name=Slingshot_ReceiptMsgHook kind=jml target=Slingshot_ReceiptMessageCheck expected_m=8 expected_x=8
  assert read4($08C5BA) == $0A0C5EBD && read1($08C5BE) == $A8, "Unexpected Ancilla22_ItemReceipt msg preimage at $08C5BA"
  JML Slingshot_ReceiptMessageCheck
  NOP
assert pc() == $08C5BF

; Ancilla22_ItemReceipt draw ($08:C696): draw 16x16 SP1 wide Slingshot icon for $4E.
org $08C696 ; @hook module=Items name=Slingshot_ReceiptDrawHook kind=jml target=Slingshot_ReceiptDrawCheck expected_m=8 expected_x=8
  assert read4($08C696) == $AA0C5EBD && read2($08C69A) == $00A0, "Unexpected Ancilla22_ItemReceipt draw preimage at $08C696"
  JML Slingshot_ReceiptDrawCheck
  NOP #2
assert pc() == $08C69C

; WriteTo4BPPBuffer_item_gfx ($00:D4F1): copy SlingshotReceiptGfx for GFX ID $3B.
org $00D4F1 ; @hook module=Items name=Slingshot_LoadReceiptGfxHook kind=jml target=Slingshot_LoadReceiptGfx expected_m=8 expected_x=8
  assert read4($00D4F1) == $23C95DA0 && read2($00D4F5) == $10F0, "Unexpected WriteTo4BPPBuffer_item_gfx preimage at $00D4F1"
  JML Slingshot_LoadReceiptGfx
  NOP #2
assert pc() == $00D4F7

; Pre-verified branch/return targets asserted against base ROM
assert read1($08A24A) == $60, "Expected RTS at end of Ancilla09_Arrow ($08A24A)"
assert read2($07B5B4) == $03A4 && read4($07B5B6) == $0799AD22, "Expected LDY $03 : JSL Link_ReceiveItem at $07B5B4"
assert read3($07B5BC) == $02E99C, "Expected STZ $02E9 at $07B5BC"
assert read4($0987BB) == $02D8ADFA, "Expected PLX : LDA $02D8 at $0987BB"
assert read4($098929) == $20E20285, "Expected STA $02 : SEP #$20 at $098929"
assert read4($08C5F9) == $C90C5EBD && read1($08C5FD) == $20, "Expected LDA $0C5E,X : CMP #$20 at $08C5F9"
assert read2($08C6F0) == $60FA, "Expected PLX : RTS at $08C6F0"

; -----------------------------------------------------------------------------
; Bank $68 Code & 4bpp Asset Payload ($689000..$689FFF)
; -----------------------------------------------------------------------------
org $689000 ; @manifest-org-bank=$68
Slingshot_CodeStart:

; Returns active tier in 8-bit A (Z flag reflects A):
;   0 = none ($7EF340 == 0)
;   1 = Conn's Slingshot (!Slingshot_Owned without !FullBow_Owned)
;   2 = Full Bow & Arrow
;   3 = Silver Arrows ($7EF340 >= 3)
; Preserves X, Y, DBR; forces M=8.
Slingshot_GetActiveTier:
{
  SEP #$20
  LDA.l $7EF340 : BEQ .none
  PHA
  LDA.l SlingshotBowFlags : BNE .flags_init
    ; Legacy save or existing Bow test ($7EF340 != 0, $7EF3C3 == 0): migrate to Full Bow.
    LDA.b #(!SlingshotBow_Init|!FullBow_Owned)
    STA.l SlingshotBowFlags
  .flags_init
  BIT.b #!FullBow_Owned : BNE .full_bow
  BIT.b #!Slingshot_Owned : BNE .slingshot
  PLA
  .none
  LDA.b #$00
  RTS
  .slingshot
  PLA
  LDA.b #$01
  RTS
  .full_bow
  PLA
  CMP.b #$03 : BCS .silver
  LDA.b #$02
  RTS
  .silver
  LDA.b #$03
  RTS
}

; Long query: Carry=1 iff Slingshot tier (1) is active. Preserves A/X/Y/M/X/DBR.
Slingshot_IsActiveLong:
{
  PHP
  REP #$20 : PHA
  SEP #$20
  JSR Slingshot_GetActiveTier
  CMP.b #$01 : BEQ .active
  REP #$20 : PLA
  PLP
  CLC
  RTL
.active
  REP #$20 : PLA
  PLP
  SEC
  RTL
}

; Copies 192 B Slingshot in-hand tiles -> $7E:9800..$7E:98BF. Preserves all registers & DBR.
Slingshot_UploadHandRam:
{
  PHB : PHP
  REP #$30 : PHA : PHX : PHY
  LDA.w #$00BF
  LDX.w #SlingshotHandGfx
  LDY.w #$9800
  MVN $7E, (SlingshotHandGfx>>16)
  PLY : PLX : PLA
  PLP : PLB
  RTS
}

; Restores 192 B native OoS 4bpp Bow hand tiles -> $7E:9800..$7E:98BF.
Slingshot_RestoreHandRam:
{
  PHB : PHP
  REP #$30 : PHA : PHX : PHY
  LDA.w #$00BF
  LDX.w #Slingshot_BowHandRestore
  LDY.w #$9800
  MVN $7E, (Slingshot_BowHandRestore>>16)
  PLY : PLX : PLA
  PLP : PLB
  RTS
}

; Sync Link hand WRAM + queue VBlank pebble/bow VRAM swap when tier changes.
Slingshot_SyncTierGfx:
{
  PHP : SEP #$20
  JSR Slingshot_GetActiveTier
  BEQ .done
  CMP.b #$01 : BNE .bow_tier
    JSR Slingshot_UploadHandRam
    LDA.l Slingshot_VramTier : CMP.b #$01 : BEQ .done
    LDA.b #$01 : STA.l Slingshot_VramTier : STA.l Slingshot_NmiPending
    BRA .done
  .bow_tier
  JSR Slingshot_RestoreHandRam
  LDA.l Slingshot_VramTier : CMP.b #$02 : BEQ .done
    CMP.b #$01 : BNE .mark_bow
    LDA.b #$02 : STA.l Slingshot_NmiPending
  .mark_bow
  LDA.b #$02 : STA.l Slingshot_VramTier
  .done
  PLP
  RTS
}

Slingshot_OnCommonSprLoad:
{
  LDA.b #$80 : STA.w $2115
  LDA.b #$00 : STA.l Slingshot_VramTier
  LDA.b $10 : CMP.b #$05 : BCC .done
  JSR Slingshot_SyncTierGfx
  .done
  LDA.b #$80
  JML $00E38C|$800000
}

Slingshot_OnRoomGfxLoad:
{
  PHP : SEP #$20
  PHA
  LDA.l $7E0AAA : BNE .chr_load
  LDA.l $7E0010 : CMP.b #$05 : BCC .skip_chr
  JSR Slingshot_GetActiveTier
  BEQ .skip_chr
  CMP.b #$01 : BEQ .check_tier
    LDA.b #$02
  .check_tier
  CMP.l Slingshot_VramTier : BEQ .skip_chr
  JSR Slingshot_SyncTierGfx
.skip_chr
  PLA : PLP
  RTL

.chr_load
  LDA.b #$00 : STA.l Slingshot_VramTier
  JSR Slingshot_SyncTierGfx
  PLA : PLP
  LDX.w $0AAA
  JML $00E3FF|$800000
}

Slingshot_OnShootBow:
{
  LDA.b #$01 : TSB.b $50
  PHP : SEP #$20
  PHA
  JSR Slingshot_GetActiveTier
  BEQ .done
  CMP.b #$01 : BNE .bow_shot
    JSR Slingshot_UploadHandRam
    LDA.b #$01 : STA.l Slingshot_VramTier : STA.l Slingshot_NmiPending
    BRA .done
  .bow_shot
  LDA.l Slingshot_VramTier : CMP.b #$02 : BEQ .done
    JSR Slingshot_RestoreHandRam
    LDA.b #$02 : STA.l Slingshot_NmiPending : STA.l Slingshot_VramTier
  .done
  PLA : PLP
  RTL
}

; VBlank NMI DMA handler invoked from MidframeGuards_NmiDispatch (Bank $69).
; Entry: M=8, X=16, DBR=$00, X=$0040, $4304=$7E.
; Exit:  M=8, X=16, DBR=$00, X=$0040, $4304=$7E, $4300/$4301=$1801, $2115=$80;
;        Carry=1 if DMA executed, Carry=0 if aborted.
Slingshot_NmiUpload:
{
  PHX : PHY
  LDA.l Slingshot_NmiPending : BNE +
    BRL .abort
  +
  if defined("NMI_ARBITER_DEFINED")
    REP #$20 : LDA.w #352 : JSL NmiArbiter_TrySpend|$800000 : SEP #$20
    BCC +
      PLY : PLX
      CLC
      RTL
    +
  endif
  LDA.l Slingshot_NmiPending
  PHA
  LDA.b #$80 : STA.w $2115
  REP #$20
  LDA.w #$1801 : STA.w $4300
  SEP #$20
  PLA
  CMP.b #$01 : BNE .restore_bow

  ; Upload Conn's Slingshot pebbles ($42A0/$43A0, 256B) + floor drops ($4630/$4730, 64B).
  LDA.b #(SlingshotPebblesGfx>>16) : STA.w $4304
  LDX.w #$42A0 : LDY.w #SlingshotPebblesGfx     : JSR Slingshot_Dma128
  LDX.w #$43A0 : LDY.w #SlingshotPebblesGfx+128 : JSR Slingshot_Dma128
  LDX.w #$4630 : LDY.w #SlingshotPebblesGfx+256 : JSR Slingshot_Dma32
  LDX.w #$4730 : LDY.w #SlingshotPebblesGfx+288 : JSR Slingshot_Dma32
  BRA .finish

.restore_bow
  if !ENABLE_HORSE_FORM == 1
    LDA.b #(HorseItemRestore>>16) : STA.w $4304
    LDX.w #$42A0 : LDY.w #HorseItemRestore+64  : JSR Slingshot_Dma128
    LDX.w #$43A0 : LDY.w #HorseItemRestore+256 : JSR Slingshot_Dma128
  endif
  LDA.b #(Slingshot_ArrowDropRestore>>16) : STA.w $4304
  LDX.w #$4630 : LDY.w #Slingshot_ArrowDropRestore    : JSR Slingshot_Dma32
  LDX.w #$4730 : LDY.w #Slingshot_ArrowDropRestore+32 : JSR Slingshot_Dma32

.finish
  LDA.b #$00 : STA.l Slingshot_NmiPending
  LDA.b #$80 : STA.w $2115
  REP #$20
  LDA.w #$1801 : STA.w $4300
  SEP #$20
  LDA.b #$7E : STA.w $4304
  PLY : PLX
  SEC
  RTL

.abort
  LDA.b #$00 : STA.l Slingshot_NmiPending
  PLY : PLX
  CLC
  RTL
}

Slingshot_Dma128:
{
  STX.w $2116
  STY.w $4302
  LDX.w #$0080 : STX.w $4305
  LDA.b #$01 : STA.w $420B
  RTS
}

Slingshot_Dma32:
{
  STX.w $2116
  STY.w $4302
  LDX.w #$0020 : STX.w $4305
  LDA.b #$01 : STA.w $420B
  RTS
}

; -----------------------------------------------------------------------------
; Pebble Range, Impact & Damage Scaling
; -----------------------------------------------------------------------------

Slingshot_OnAddArrow:
{
  LDA.b #$08 : STA.w $0C5E, X
  JSR Slingshot_GetActiveTier
  CMP.b #$01 : BNE .unlimited
    LDA.b #!Slingshot_PebbleMaxFrames
    BRA .store
  .unlimited
  LDA.b #$00
  .store
  STA.l Slingshot_PebbleTimers, X
  RTL
}

Slingshot_TickPebble:
{
  LDA.l Slingshot_PebbleTimers, X : BEQ .bow_arrow
    DEC A : STA.l Slingshot_PebbleTimers, X : BNE .alive
      LDA.b #$00 : STA.w $0C5E, X : STA.w $0C4A, X
      JML $08A24A
    .alive
    JML $08A166
  .bow_arrow
  JSR Slingshot_GetActiveTier
  CMP.b #$03 : BCC .no_sparkle
  LDA.l $7EF340 : AND.b #$04 : BEQ .no_sparkle
    JML $08A15A
  .no_sparkle
  JML $08A166
}

Slingshot_OnPebbleImpact:
{
  LDA.l Slingshot_PebbleTimers, X : BNE .pebble_hit
    LDA.w $0E20, Y : CMP.b #$1B
    JML $08A20B
  .pebble_hit
  LDA.b #$00
  STA.l Slingshot_PebbleTimers, X
  STA.w $0C5E, X
  STA.w $0C4A, X
  LDA.w $03A9, X : CMP.b #$FF : BEQ .clink
  LDA.w $0E20, Y : CMP.b #$1B : BEQ .no_sfx
  .clink
  LDA.b #$08 : STA.w $012E
  .no_sfx
  JML $08A24A
}

Slingshot_CheckSilverArrow:
{
  JSR Slingshot_GetActiveTier
  CMP.b #$03
  RTL
}

Slingshot_ScaleDamage:
{
  PHA
  LDA.w $0CF2 : CMP.b #$06 : BNE .keep
  JSR Slingshot_GetActiveTier
  CMP.b #$01 : BNE .keep
    PLA
    CMP.b #$02 : BCC .apply
    CMP.b #$40 : BCS .apply
      LSR A
    BRA .apply
  .keep
  PLA
  .apply
  CMP.w $0CE2, X : BCC .done
    STA.w $0CE2, X
  .done
  RTL
}

; -----------------------------------------------------------------------------
; Chest Receipt ($4E Slingshot, $0B Full Bow, $3B Silver Arrows)
; -----------------------------------------------------------------------------

Slingshot_ChestOverflowCheck:
{
  LDY.b $0C : BMI .cant_open
  CPY.b #!Slingshot_ReceiptId : BEQ .slingshot
  JML $07B594
.slingshot
  STY.b $03
  JML $07B5B4
.cant_open
  JML $07B5BC
}

Slingshot_ReceiptEntry:
{
  LDA.l $7EF340 : STA.l Slingshot_PrevBowTmp
  LDA.w $02D8 : CMP.b #!Slingshot_ReceiptId : BEQ .handle_slingshot
    LDY.b #$01
    JML $098605
.handle_slingshot
  LDA.b #$01 : STA.w $02E4
  PHX
  LDA.l SlingshotBowFlags
  ORA.b #(!Slingshot_Owned|!SlingshotBow_Init)
  STA.l SlingshotBowFlags
  LDA.l $7EF377 : CMP.b #10 : BCS .ammo_ok
    LDA.b #10 : STA.l $7EF377
  .ammo_ok
  LDA.l $7EF340 : CMP.b #$02 : BCS .bow_ok
    LDA.b #$02 : STA.l $7EF340
  .bow_ok
  LDA.b #$00 : STA.l Slingshot_VramTier
  JSR Slingshot_SyncTierGfx
  LDA.b #!Slingshot_GfxReceiptId : STA.b $72
  JSL $00D4ED
  if !DISABLE_MENU == 0
    JSL HUD_RefreshLong
  endif
  JML $0987BB
}

Slingshot_PostReceiptSram:
{
  CPY.b #$0B : BEQ .full_bow
  CPY.b #$3B : BEQ .silver_bow
  BRA .exit
.full_bow
  LDA.l SlingshotBowFlags
  ORA.b #(!FullBow_Owned|!SlingshotBow_Init)
  STA.l SlingshotBowFlags
  LDA.l Slingshot_PrevBowTmp : CMP.b #$03 : BCC .bow_starter_ammo
    STA.l $7EF340
  .bow_starter_ammo
  LDA.l $7EF377 : CMP.b #10 : BCS .bow_count_ok
    LDA.b #10 : STA.l $7EF377
  .bow_count_ok
  LDA.l $7EF340 : BIT.b #$01 : BEQ .bow_sync
    INC A : STA.l $7EF340
  .bow_sync
  JSR Slingshot_RestoreHandRam
  LDA.b #$02 : STA.l Slingshot_NmiPending : STA.l Slingshot_VramTier
  if !DISABLE_MENU == 0
    JSL HUD_RefreshLong
  endif
  BRA .exit
.silver_bow
  LDA.l SlingshotBowFlags
  ORA.b #(!FullBow_Owned|!SlingshotBow_Init)
  STA.l SlingshotBowFlags
  JSR Slingshot_RestoreHandRam
  LDA.b #$02 : STA.l Slingshot_NmiPending : STA.l Slingshot_VramTier
  if !DISABLE_MENU == 0
    JSL HUD_RefreshLong
  endif
.exit
  LDA.b #$04 : CPY.b #$4B
  RTL
}

Slingshot_ReceiptChestOffset:
{
  STA.b $03
  REP #$20
  LDA.w $02D8 : AND.w #$00FF : CMP.w #!Slingshot_ReceiptId : BNE .not_slingshot
    LDA.w #$FFFC : CLC : ADC.b $00 : STA.b $00
    LDA.b $02
    JML $098929
  .not_slingshot
  JML $098861
}

Slingshot_ReceiptMessageCheck:
{
  LDA.w $0C5E, X : CMP.b #!Slingshot_ReceiptId : BEQ .skip_msg
    ASL A : TAY
    JML $08C5BF
  .skip_msg
  JML $08C5F9
}

Slingshot_ReceiptDrawCheck:
{
  LDA.w $0C5E, X : CMP.b #!Slingshot_ReceiptId : BEQ .draw_slingshot
    TAX : LDY.b #$00
    JML $08C69C
.draw_slingshot
  LDY.b #$00
  JSR Slingshot_SetOamXY
  LDA.b #$24 : STA.b ($90), Y : INY
  LDA.b #$32 : STA.b ($90), Y : INY ; SP1 palette 1 + highest priority
  TYA : SEC : SBC.b #$04 : LSR #2 : TAY
  LDA.b #$02 : STA.b ($92), Y
  JML $08C6F0
}

Slingshot_SetOamXY:
{
  PHX : LDX.b #$F0
  LDA.b $01 : BNE .off_y
  LDA.b $03 : BNE .off_y
  LDA.b $02 : STA.b ($90), Y
  LDA.b $00 : CMP.b #$F0 : BCS .off_y
    TAX
  .off_y
  INY : TXA : STA.b ($90), Y : INY
  PLX
  RTS
}

Slingshot_LoadReceiptGfx:
{
  CMP.b #!Slingshot_GfxReceiptId : BEQ .load_slingshot
    LDY.b #$5D : CMP.b #$23 : BEQ .is_pendant
    JML $00D4F7
  .is_pendant
  JML $00D507
.load_slingshot
  REP #$30
  PHX : PHY : PHB
  LDA.w #$007F
  LDX.w #SlingshotReceiptGfx
  LDY.w #$BD40
  MVN $7E, (SlingshotReceiptGfx>>16)
  PLB : PLY : PLX
  SEP #$30
  PLA : PLB
  RTL
}

; -----------------------------------------------------------------------------
; Menu & HUD Display Integration
; -----------------------------------------------------------------------------

; Entry from HUD_Update_Impl (M=8): pack Slingshot tier flags (bits 4-5) with $7EF340.
Slingshot_GetCodexBowKey:
{
  LDA.l SlingshotBowFlags : AND.b #$03 : ASL #4 : ORA.l $7EF340
  RTL
}

; Entry from HUD_DrawItem (M=16, X=16): draw Slingshot tiles on Y-button box.
; Returns Carry=1 if Slingshot drew $7EC776/$7EC778/$7EC7B6/$7EC7B8, else Carry=0.
Slingshot_TryDrawHudY:
{
  PHP : REP #$30 : PHA : PHX
  SEP #$20
  JSR Slingshot_GetActiveTier
  CMP.b #$01 : BNE .no
  REP #$20
  LDA.w #$2925 : STA.l $7EC776
  LDA.w #$2926 : STA.l $7EC778
  LDA.w #$2927 : STA.l $7EC7B6
  LDA.w #$2928 : STA.l $7EC7B8
  REP #$30 : PLX : PLA : PLP
  SEC
  RTL
.no
  REP #$30 : PLX : PLA : PLP
  CLC
  RTL
}

; Entry from HUD_CodexCells (M=16, X=16): draw Slingshot tiles on X-button box.
Slingshot_TryDrawHudX:
{
  PHP : REP #$30 : PHA : PHX
  SEP #$20
  JSR Slingshot_GetActiveTier
  CMP.b #$01 : BNE .no
  REP #$20
  LDA.w #$2925 : STA.l $7EC770
  LDA.w #$2926 : STA.l $7EC772
  LDA.w #$2927 : STA.l $7EC7B0
  LDA.w #$2928 : STA.l $7EC7B2
  REP #$30 : PLX : PLA : PLP
  SEC
  RTL
.no
  REP #$30 : PLX : PLA : PLP
  CLC
  RTL
}

; Entry from Menu_DrawItemName (M=8, X=8 or M=16, X=16; preserves DBR/X/Y/M/X).
; Writes "__SLINGSHOT___" (14 words) into $7E:1692..$7E:16AD if Slingshot active.
Slingshot_TryDrawMenuName:
{
  PHB : PHP
  REP #$30 : PHA : PHX : PHY
  SEP #$20
  JSR Slingshot_GetActiveTier
  CMP.b #$01 : BNE .no
  REP #$20
  LDA.w #$001B
  LDX.w #SlingshotMenuNameWords
  LDY.w #$1692
  MVN $7E, (SlingshotMenuNameWords>>16)
  PLY : PLX : PLA
  PLP : PLB
  SEC
  RTL
.no
  REP #$20
  PLY : PLX : PLA
  PLP : PLB
  CLC
  RTL
}

; 14 encoded BG3 menu item-name tile words: "__SLINGSHOT___" ($20F5='_', $2550+='A'..)
SlingshotMenuNameWords:
  dw $20F5, $20F5, $2562, $255B, $2558, $255D, $2556, $2562
  dw $2557, $255E, $2563, $20F5, $20F5, $20F5

; -----------------------------------------------------------------------------
; Yaze-Editable 4bpp Asset Payloads
; -----------------------------------------------------------------------------
SlingshotReceiptGfx:
  incbin "Data/graphics/items/slingshot_receipt.4bpp"
assert pc()-SlingshotReceiptGfx == 128

SlingshotHandGfx:
  incbin "Data/graphics/items/slingshot_hand.4bpp"
assert pc()-SlingshotHandGfx == 192

SlingshotPebblesGfx:
  incbin "Data/graphics/items/slingshot_pebbles.4bpp"
assert pc()-SlingshotPebblesGfx == 320

; Vanilla OoS 64 B Arrow Pickup restore for VRAM $4630/$4730 (from GfxSheet $7D/$7E)
Slingshot_ArrowDropRestore:
  db $10,$00,$38,$00,$4C,$30,$28,$10,$28,$10,$28,$10,$28,$10,$28,$10
  db $10,$10,$28,$38,$74,$7C,$38,$38,$38,$38,$38,$38,$38,$38,$38,$38
  db $28,$10,$6C,$10,$AA,$10,$EE,$54,$EE,$54,$EE,$10,$92,$00,$00,$00
  db $38,$38,$7C,$7C,$FE,$FE,$BA,$FE,$BA,$FE,$FE,$FE,$92,$92,$00,$00

; Exact 192 B native OoS 4bpp GFX_BOW ($7E:9800..$7E:98BF) produced by $00:D231
Slingshot_BowHandRestore:
  db $00,$00,$00,$00,$00,$00,$00,$00,$00,$00,$00,$00,$00,$01,$00,$02
  db $00,$00,$00,$00,$00,$00,$00,$00,$00,$00,$00,$00,$01,$01,$02,$02
  db $00,$00,$10,$00,$38,$00,$18,$20,$14,$48,$14,$88,$14,$08,$28,$10
  db $00,$00,$10,$10,$28,$38,$28,$38,$54,$5C,$94,$9C,$14,$1C,$28,$38
  db $0C,$00,$1E,$00,$2C,$12,$50,$22,$50,$22,$A0,$42,$A0,$42,$E0,$42
  db $0C,$0C,$12,$1E,$2E,$3E,$52,$72,$52,$72,$A2,$E2,$A2,$E2,$A2,$E2
  db $00,$04,$00,$08,$21,$10,$7E,$01,$31,$0E,$0E,$00,$00,$00,$00,$00
  db $04,$04,$08,$08,$31,$31,$4E,$7F,$31,$3F,$0E,$0E,$00,$00,$00,$00
  db $28,$10,$70,$20,$F0,$60,$60,$80,$80,$00,$00,$00,$00,$00,$00,$00
  db $28,$38,$50,$70,$90,$F0,$60,$E0,$80,$80,$00,$00,$00,$00,$00,$00
  db $00,$00,$40,$3F,$E0,$00,$E0,$00,$58,$20,$27,$18,$19,$07,$07,$00
  db $00,$00,$7F,$7F,$A0,$E0,$A0,$E0,$58,$78,$27,$3F,$18,$1F,$07,$07

Slingshot_CodeEnd:
assert pc() <= $68A000, "Slingshot Bank $68 allocation exceeded $689000..$689FFF"

pullpc

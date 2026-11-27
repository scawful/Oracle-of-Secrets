; ==============================================================================
; Eon Abyss GBC Items, Swords, Pickups & FX (Lane 6: abyss-gbc-items-fx)
; ==============================================================================
; Bank $6E ($6EA000..$6EFFFF; strictly above Menu/menu_debug.asm $6E8000..$6E9FFF).
; Zero edits to Bank $23, $2B, $2C, $34, Core/gfx_sheet_table.asm,
; Dungeons/abyss_gbc_sprites.asm, or Items/mirror_shield_palette.asm.
;
; Gate: SavedWorld ($7EF3CA) == #$40 (outdoors AND indoors), active gameplay
;       modules ($10 >= #$05, $10 != #$14 Attract, $10 != #$1A Credits).
;
; Covers:
;   - 4bpp GFX_SWORD ($7E9000..$7E92FF): L1 Hero, L2 Meadow, L3 Greatblade, L4 Master
;   - Raw 3bpp ($73/$79/$7D/$7E): Rods/Bow/Hammer/Hook/Arrows/Beam, Combat/Fire FX,
;     Dungeon & Abyss Pickups via the 5 Bank $00 GfxSheet pad sites
;   - LZ2 3bpp ($D1/$D2/$D3): Sword Slash, Shovel/Quaver/Powder/Book, Somaria/Rupees/Bomb
;     via Decompress_sprite_arbitrary pad ($00E776)
;   - World-crossing sync (Boot/FileLoad, Overworld/Underworld Load, MirrorWarp,
;     Sword upgrades, Heavy Sword equip, Crescent custody return)
; ==============================================================================

assert defined("GfxSheet_TableDone"), "Items/abyss_gbc_items_fx.asm must be included after Core/gfx_sheet_table.asm"
assert !GfxSheet_TableDone == 1, "Core/gfx_sheet_table.asm must finish before Items/abyss_gbc_items_fx.asm"

!ABYSS_ITEMS_FX_NMI_UPLOAD = 1

; Transient WRAM inside UNUSED_7F5A58..$7F5AFF ($7F5A90..$7F5A9D, after MapleEvent $7F5A58..$7F5A88)
AbyssGbc_ItemsFx_WramTag    = $7F5A90 ; #$A6 once WRAM (GFX_SWORD + GFX_ITEMS) synced
AbyssGbc_ItemsFx_WramWorld  = $7F5A91 ; #$00 (LW/SW) or #$40 (Eon Abyss)
AbyssGbc_ItemsFx_VramTag    = $7F5A92 ; #$A6 once VRAM ($4000..$43FF) synced
AbyssGbc_ItemsFx_VramWorld  = $7F5A93 ; #$00 (LW/SW) or #$40 (Eon Abyss)
AbyssGbc_ItemsFx_NmiPending = $7F5A94 ; $00=idle, $80..$9F=32x4-tile NMI upload ($73+$79)
AbyssGbc_ItemsFx_WramSword  = $7F5A95 ; last Sword ($7EF359) level synced to $7E9000 in Abyss
AbyssGbc_ItemsFx_PlaneOr    = $7F5A96 ; 8B scratch ($7F5A96..$7F5A9D) for 3bpp->4bpp conversion
assert AbyssGbc_ItemsFx_PlaneOr+8 <= $7F5AA0, "AbyssGbc_ItemsFx WRAM overlapped AbyssGbcEnm ($7F5AA0)"

!AbyssGbc_GfxSheetBank = $23FD00
!AbyssGbc_GfxSheetHigh = $23FE00
!AbyssGbc_GfxSheetLow  = $23FF00

; ------------------------------------------------------------------------------
; Vanilla Bank $00 / $02 / $1B Hooks (conflict-free pad & exit sites)
; ------------------------------------------------------------------------------
pushpc

; 1. LoadItemGFX_sheet0 ($00D53B..$00D54B): 9B NOP pad at $00D543..$00D54B.
org $00D543 ; @hook module=Items name=AbyssGbc_ItemsFx_Sheet0 kind=jsl target=AbyssGbc_ItemsFx_RemapSpr00And05 expected_m=8 expected_x=8 expected_exit_m=8 expected_exit_x=8 protected_size=9
  JSL AbyssGbc_ItemsFx_RemapSpr00And05|$800000
  NOP #5
assert pc() == $00D54C

; 2. LoadDefaultGraphics ($00E2D8..$00E2E6): 11B NOP pad at $00E2DC..$00E2E6.
org $00E2DC ; @hook module=Items name=AbyssGbc_ItemsFx_Default kind=jsl target=AbyssGbc_ItemsFx_RemapDefault expected_m=8 expected_x=8 expected_exit_m=8 expected_exit_x=8 protected_size=11
  JSL AbyssGbc_ItemsFx_RemapDefault|$800000
  NOP #7
assert pc() == $00E2E7

; 3. Graphics_LoadChrHalfSlot ($00E462..$00E472): 9B NOP pad at $00E46A..$00E472.
org $00E46A ; @hook module=Items name=AbyssGbc_ItemsFx_ChrHalfSlot kind=jsl target=AbyssGbc_ItemsFx_RemapSprAnd05 expected_m=8 expected_x=8 expected_exit_m=8 expected_exit_x=8 protected_size=9
  JSL AbyssGbc_ItemsFx_RemapSprAnd05|$800000
  NOP #5
assert pc() == $00E473

; 4. LoadCommonSprites_a ($00E6BA..$00E6C8): 11B NOP pad at $00E6BE..$00E6C8.
org $00E6BE ; @hook module=Items name=AbyssGbc_ItemsFx_CommonA kind=jsl target=AbyssGbc_ItemsFx_RemapCommonA expected_m=8 expected_x=8 expected_exit_m=8 expected_exit_x=8 protected_size=11
  JSL AbyssGbc_ItemsFx_RemapCommonA|$800000
  NOP #7
assert pc() == $00E6C9

; 5. LoadCommonSprites_b ($00E72E..$00E73C): 11B NOP pad at $00E732..$00E73C.
org $00E732 ; @hook module=Items name=AbyssGbc_ItemsFx_CommonB kind=jsl target=AbyssGbc_ItemsFx_RemapSprOnly expected_m=8 expected_x=8 expected_exit_m=8 expected_exit_x=8 protected_size=11
  JSL AbyssGbc_ItemsFx_RemapSprOnly|$800000
  NOP #7
assert pc() == $00E73D

; 6. Decompress_sprite_arbitrary ($00E772..$00E780): 11B NOP pad at $00E776..$00E780.
org $00E776 ; @hook module=Items name=AbyssGbc_ItemsFx_DecompSpr kind=jsl target=AbyssGbc_ItemsFx_RemapDecompCA expected_m=8 expected_x=8 expected_exit_m=8 expected_exit_x=8 protected_size=11
  JSL AbyssGbc_ItemsFx_RemapDecompCA|$800000
  NOP #7
assert pc() == $00E781

; 7. DecompressSwordGraphics ($00D2C8) exit at $00D2FC (4B: SEP #$30 : PLB : RTL).
assert read4($00D2FC) == $6BAB30E2, "DecompressSwordGraphics exit at $00D2FC moved"
org $00D2FC ; @hook module=Items name=AbyssGbc_ItemsFx_SwordExit kind=jml target=AbyssGbc_ItemsFx_OnDecompressSwordExit expected_m=16 expected_x=16 expected_exit_m=8 expected_exit_x=8 protected_size=4
  JML AbyssGbc_ItemsFx_OnDecompressSwordExit|$800000
assert pc() == $00D300

; 8. Palettes_Load_Sword ($1BED03) exit at $1BED24 (5B: SEP #$30 : INC $15 : RTL).
assert read4($1BED24) == $15E630E2 && read1($1BED28) == $6B, "Palettes_Load_Sword exit at $1BED24 moved"
org $1BED24 ; @hook module=Items name=AbyssGbc_ItemsFx_PalSwordExit kind=jml target=AbyssGbc_ItemsFx_OnPalettesLoadSwordExit expected_m=16 expected_x=16 expected_exit_m=8 expected_exit_x=8 protected_size=5
  JML AbyssGbc_ItemsFx_OnPalettesLoadSwordExit|$800000
  NOP
assert pc() == $1BED29

; 9. MirrorWarp_Initialize ($02B256): replaces JSL $00EE78 (4B: 22 78 EE 00).
assert read4($02B256) == $00EE7822, "MirrorWarp_Initialize JSL $00EE78 at $02B256 moved"
org $02B256 ; @hook module=Items name=AbyssGbc_ItemsFx_MirrorWarp kind=jsl target=AbyssGbc_ItemsFx_OnMirrorWarpInit expected_m=8 expected_x=8 expected_exit_m=8 expected_exit_x=8 protected_size=4
  JSL AbyssGbc_ItemsFx_OnMirrorWarpInit|$800000
assert pc() == $02B25A

; ------------------------------------------------------------------------------
; Bank $6E Code & Generated Binary Assets ($6EA000..$6EFFFF)
; ------------------------------------------------------------------------------
org $6EA000 ; @manifest-org-bank=$6E
AbyssGbc_ItemsFx_Bank6EStart:

; Helper: check if active gameplay module ($10 >= $05, != $14 Attract, != $1A Credits).
; Out: C=1 and A = #$40 (Eon Abyss) or #$00 (LW/SW); C=0 if non-gameplay module.
; Clobbers A (forces M=8); preserves X, Y, DBR, D.
AbyssGbc_ItemsFx_QueryWorld:
{
  SEP #$20
  LDA.l $7E0010
  CMP.b #$05 : BCC .inactive
  CMP.b #$14 : BEQ .inactive
  CMP.b #$1A : BEQ .inactive
  LDA.l SavedWorld : CMP.b #$40 : BEQ .abyss
  LDA.b #$00
  SEC
  RTS
.abyss
  LDA.b #$40
  SEC
  RTS
.inactive
  CLC
  RTS
}

; Lookup raw 3BPP sheet replacement pointer offset for sprite-relative sheet Y.
; In:  M=8, X=8, Y = sprite-relative sheet ($00..$FF).
; Out: C=1 and X = table byte offset (0, 3, 6, 9, 12) for $00/$06/$0A/$0B/$07; C=0 otherwise.
; Preserves Y, DBR, D.
AbyssGbc_ItemsFx_MatchRawSpr:
{
  TYA
  BEQ .spr00
  CMP.b #$06 : BEQ .spr06
  CMP.b #$07 : BEQ .spr07
  CMP.b #$0A : BEQ .spr0a
  CMP.b #$0B : BEQ .spr0b
  CLC
  RTS
.spr00
  LDX.b #$00 : SEC : RTS
.spr06
  LDX.b #$03 : SEC : RTS
.spr0a
  LDX.b #$06 : SEC : RTS
.spr0b
  LDX.b #$09 : SEC : RTS
.spr07
  LDX.b #$0C : SEC : RTS
}

AbyssGbc_ItemsFx_RawPtrs:
  dl AbyssGbc_Spr00_Default
  dl AbyssGbc_Spr06_Fx
  dl AbyssGbc_Spr0A_DungeonPickups
  dl AbyssGbc_Spr0B_AbyssPickups
  dl AbyssGbc_Spr07_Fx2

; Entry: M=8, X=8, Y = sprite-relative sheet ID -> updates $7E0000..$7E0002 when gated.
; Preserves A, X, Y, P, DBR, D.
AbyssGbc_ItemsFx_RemapSprOnly:
{
  PHP : SEP #$30 : PHA : PHX
  JSR AbyssGbc_ItemsFx_QueryWorld : BCC .done
  CMP.b #$40 : BNE .done
  JSR AbyssGbc_ItemsFx_MatchRawSpr : BCC .done
  LDA.l AbyssGbc_ItemsFx_RawPtrs, X   : STA.l $7E0000
  LDA.l AbyssGbc_ItemsFx_RawPtrs+1, X : STA.l $7E0001
  LDA.l AbyssGbc_ItemsFx_RawPtrs+2, X : STA.l $7E0002
.done
  PLX : PLA : PLP
  RTL
}

; Entry: M=8, X=8, Y = sprite-relative sheet ID -> updates $7E0000..$7E0002 AND $7E0005.
; Preserves A, X, Y, P, DBR, D.
AbyssGbc_ItemsFx_RemapSprAnd05:
{
  PHP : SEP #$30 : PHA : PHX
  JSR AbyssGbc_ItemsFx_QueryWorld : BCC .done
  CMP.b #$40 : BNE .done
  JSR AbyssGbc_ItemsFx_MatchRawSpr : BCC .done
  LDA.l AbyssGbc_ItemsFx_RawPtrs, X   : STA.l $7E0000
  LDA.l AbyssGbc_ItemsFx_RawPtrs+1, X : STA.l $7E0001
  LDA.l AbyssGbc_ItemsFx_RawPtrs+2, X : STA.l $7E0002
  STA.l $7E0005
.done
  PLX : PLA : PLP
  RTL
}

; Entry: M=8, X=8 -> unconditionally remaps sheet $00 ($73) into $7E0000..$7E0002 + $7E0005.
; Preserves A, X, Y, P, DBR, D.
AbyssGbc_ItemsFx_RemapSpr00And05:
{
  PHP : SEP #$30 : PHA
  JSR AbyssGbc_ItemsFx_QueryWorld : BCC .done
  CMP.b #$40 : BNE .done
  LDA.b #AbyssGbc_Spr00_Default     : STA.l $7E0000
  LDA.b #AbyssGbc_Spr00_Default>>8  : STA.l $7E0001
  LDA.b #AbyssGbc_Spr00_Default>>16 : STA.l $7E0002
  STA.l $7E0005
.done
  PLA : PLP
  RTL
}

; Entry: M=8, X=8 (LoadDefaultGraphics) -> remaps sheet $73 in $7E0000..$7E0002 and caches VramWorld.
; Preserves A, X, Y, P, DBR, D.
AbyssGbc_ItemsFx_RemapDefault:
{
  PHP : SEP #$30 : PHA
  JSR AbyssGbc_ItemsFx_QueryWorld : BCC .done
  STA.l AbyssGbc_ItemsFx_VramWorld
  PHA
  LDA.b #$A6 : STA.l AbyssGbc_ItemsFx_VramTag
  PLA
  CMP.b #$40 : BNE .done
  LDA.b #AbyssGbc_Spr00_Default     : STA.l $7E0000
  LDA.b #AbyssGbc_Spr00_Default>>8  : STA.l $7E0001
  LDA.b #AbyssGbc_Spr00_Default>>16 : STA.l $7E0002
.done
  PLA : PLP
  RTL
}

; Entry: M=8, X=8, Y = sprite-relative sheet ID (Decompress_sprite_arbitrary $00E776).
; Remaps $5E ($D1), $5F ($D2), $60 ($D3) in $7E00C8..$7E00CA when in Eon Abyss.
; Preserves A, X, Y, P, DBR, D.
AbyssGbc_ItemsFx_RemapDecompCA:
{
  PHP : SEP #$30 : PHA
  JSR AbyssGbc_ItemsFx_QueryWorld : BCC .done
  CMP.b #$40 : BNE .done
  TYA
  CMP.b #$5E : BEQ .spr5e
  CMP.b #$5F : BEQ .spr5f
  CMP.b #$60 : BEQ .spr60
  BRA .done
.spr5e
  LDA.b #AbyssGbc_Spr5E_SwordSlash     : STA.l $7E00C8
  LDA.b #AbyssGbc_Spr5E_SwordSlash>>8  : STA.l $7E00C9
  LDA.b #AbyssGbc_Spr5E_SwordSlash>>16 : STA.l $7E00CA
  BRA .done
.spr5f
  LDA.b #AbyssGbc_Spr5F_Items2     : STA.l $7E00C8
  LDA.b #AbyssGbc_Spr5F_Items2>>8  : STA.l $7E00C9
  LDA.b #AbyssGbc_Spr5F_Items2>>16 : STA.l $7E00CA
  BRA .done
.spr60
  LDA.b #AbyssGbc_Spr60_Items3     : STA.l $7E00C8
  LDA.b #AbyssGbc_Spr60_Items3>>8  : STA.l $7E00C9
  LDA.b #AbyssGbc_Spr60_Items3>>16 : STA.l $7E00CA
.done
  PLA : PLP
  RTL
}

; Convert 3BPP tiles from [$00] directly into PPU VMDATA ($2118) during forced blank or VBlank.
; Entry: D=$0000, DBR=$00, VMAIN=$80, $2116 already set,
;        $00..$02 = 24-bit 3BPP source pointer, A = tile count (8-bit, 1..64),
;        Carry=1 for Do3To4High (bp3 = bp0|bp1|bp2) or Carry=0 for Do3To4Low (bp3 = 0).
; Preserves D, DBR. Clobbers A, X, Y, DP $00..$05.
AbyssGbc_ItemsFx_Stream3BppToVram:
{
  SEP #$30
  STZ.b $05
  BCC +
    INC.b $05                           ; $05 = 1 -> High converter (never touched by $03 16-bit store)
  +
  TAY                                   ; Y = remaining tiles
.tile_loop
  REP #$20
  SEP #$10
  LDX.b #$00
.bp01_loop
  LDA.b [$00]
  STA.w $2118
  XBA
  ORA.b [$00]
  SEP #$20
  STA.l AbyssGbc_ItemsFx_PlaneOr, X
  REP #$20
  INC.b $00 : INC.b $00
  INX
  CPX.b #$08 : BCC .bp01_loop

  LDX.b #$00
  LDA.b $05 : AND.w #$00FF : BEQ .bp23_low_loop
.bp23_high_loop
  LDA.b [$00]
  AND.w #$00FF
  STA.b $03                             ; writes $03 (bp2) & $04 (0); $05 stays intact
  SEP #$20
  LDA.l AbyssGbc_ItemsFx_PlaneOr, X
  ORA.b $03
  XBA
  REP #$20
  AND.w #$FF00
  ORA.b $03
  STA.w $2118
  INC.b $00
  INX
  CPX.b #$08 : BCC .bp23_high_loop
  BRA .next_tile

.bp23_low_loop
  LDA.b [$00]
  AND.w #$00FF
  STA.w $2118
  INC.b $00
  INX
  CPX.b #$08 : BCC .bp23_low_loop

.next_tile
  SEP #$10
  DEY : BNE .tile_loop
  SEP #$30
  RTS
}

; Entry: M=8, X=8, Y = $0AA4 (LoadCommonSprites_a at $00E6BE during forced blank).
; Ensures VRAM $4000..$43FF (sheet $73) matches current world when world changed,
; then remaps $7E0000..$7E0002 for Y ($0A / $0B).
; Preserves A, X, Y, P, DBR, D.
AbyssGbc_ItemsFx_RemapCommonA:
{
  PHP : SEP #$30 : PHA : PHX : PHY : PHB : PHD
  JSR AbyssGbc_ItemsFx_QueryWorld : BCS + : JMP .finish : +
  TAX                                   ; X = desired world ($00 or $40)
  LDA.l AbyssGbc_ItemsFx_VramTag : CMP.b #$A6 : BNE .sync_vram
  TXA : CMP.l AbyssGbc_ItemsFx_VramWorld : BNE + : JMP .remap_only : +
.sync_vram
  ; Save DP $00..$05 before streaming 64 tiles of sheet $73 -> VRAM $4000..$43FF
  PEA.w $0000 : PLD
  LDA.b #$00 : PHA : PLB                ; DBR = $00 for $2115..$2118
  LDA.b $00 : PHA : LDA.b $01 : PHA : LDA.b $02 : PHA
  LDA.b $03 : PHA : LDA.b $04 : PHA : LDA.b $05 : PHA

  TXA : CMP.b #$40 : BEQ .src_abyss
    LDA.l !AbyssGbc_GfxSheetLow+$73  : STA.b $00
    LDA.l !AbyssGbc_GfxSheetHigh+$73 : STA.b $01
    LDA.l !AbyssGbc_GfxSheetBank+$73 : STA.b $02
    BRA .upload73
.src_abyss
  LDA.b #AbyssGbc_Spr00_Default     : STA.b $00
  LDA.b #AbyssGbc_Spr00_Default>>8  : STA.b $01
  LDA.b #AbyssGbc_Spr00_Default>>16 : STA.b $02
.upload73
  LDA.b #$80 : STA.w $2115
  STZ.w $2116
  LDA.b #$40 : STA.w $2117              ; VRAM $4000
  LDA.b #$40                            ; 64 tiles
  SEC                                   ; Do3To4High
  JSR AbyssGbc_ItemsFx_Stream3BppToVram
  STZ.w $2116
  LDA.b #$44 : STA.w $2117              ; restore VRAM $4400 for LoadCommonSprites_a

  PLA : STA.b $05 : PLA : STA.b $04 : PLA : STA.b $03
  PLA : STA.b $02 : PLA : STA.b $01 : PLA : STA.b $00

  JSR AbyssGbc_ItemsFx_QueryWorld : BCC .finish
  STA.l AbyssGbc_ItemsFx_VramWorld
  LDA.b #$A6 : STA.l AbyssGbc_ItemsFx_VramTag
  LDA.b #$00 : STA.l AbyssGbc_ItemsFx_NmiPending

.remap_only
  ; Stack layout (from top): saved D (2B), saved DBR (1B), saved Y (1B at 4,S)
  LDA 4, S
  TAY
  JSR AbyssGbc_ItemsFx_QueryWorld : BCC .finish
  CMP.b #$40 : BNE .finish
  JSR AbyssGbc_ItemsFx_MatchRawSpr : BCC .finish
  LDA.l AbyssGbc_ItemsFx_RawPtrs, X   : STA.l $7E0000
  LDA.l AbyssGbc_ItemsFx_RawPtrs+1, X : STA.l $7E0001
  LDA.l AbyssGbc_ItemsFx_RawPtrs+2, X : STA.l $7E0002
.finish
  PLD : PLB : PLY : PLX : PLA : PLP
  RTL
}

AbyssGbc_ItemsFx_SwordPtrs:
  dw AbyssGbc_SwordTiles_L1
  dw AbyssGbc_SwordTiles_L2
  dw AbyssGbc_SwordTiles_L3
  dw AbyssGbc_SwordTiles_L4

; Exit tail of DecompressSwordGraphics ($00D2FC).
; Entry: M=16, X=16; stack has [caller DBR (1B), JSL retaddr (3B)].
; Copies 768 B GBC Sword L1..L4 into GFX_SWORD ($7E9000..$7E92FF) when in Eon Abyss.
AbyssGbc_ItemsFx_OnDecompressSwordExit:
{
  SEP #$20
  JSR AbyssGbc_ItemsFx_QueryWorld : BCC .done
  CMP.b #$40 : BNE .done
  LDA.l Sword
  BEQ .use_l1
  CMP.b #$05 : BCS .done                ; smith-held ($FF) or out-of-range: leave untouched
  DEC A
  BRA .copy
.use_l1
  LDA.b #$00
.copy
  REP #$30
  AND.w #$0003
  ASL A
  TAX
  LDA.l AbyssGbc_ItemsFx_SwordPtrs, X
  TAY                                   ; Y = source offset in Bank $6E
  SEP #$20
  LDA.b #$6E : PHA : PLB                ; DBR = $6E (restored by PLB at .done)
  REP #$20
  LDX.w #$0000
.loop
  LDA.w $0000, Y
  STA.l $7E9000, X
  INY #2
  INX #2
  CPX.w #$0300 : BCC .loop
  SEP #$20
  LDA.l Sword : STA.l AbyssGbc_ItemsFx_WramSword
.done
  SEP #$30
  PLB
  RTL
}

; Synchronize GFX_SWORD ($7E9000..$7E92FF), and optionally GFX_ITEMS ($7E9480..$7EB33F), with SavedWorld.
; Entry: SyncSwordAndItemWRAM syncs both; SyncSwordOnly syncs GFX_SWORD only.
; Preserves A, X, Y, P, DBR, D, DP $00..$0F, DP $C8..$CB, and Slingshot $7E9800..$7E98BF.
AbyssGbc_ItemsFx_SyncSwordAndItemWRAM:
  SEC
  BRA AbyssGbc_ItemsFx_SyncCommon
AbyssGbc_ItemsFx_SyncSwordOnly:
  CLC
AbyssGbc_ItemsFx_SyncCommon:
{
  PHP : REP #$30 : PHA : PHX : PHY : PHB : PHD
  PEA.w $0000 : PLD
  SEP #$30
  LDA.b #$00 : BCC + : INC A : +
  PHA                                   ; 21,S after DP save (1=full sync, 0=sword only)
  LDA.b #$00 : PHA : PLB                ; DBR = $00 for vanilla Bank $00 loaders

  ; Save DP $00..$0F and $C8..$CB
  LDX.b #$00
.save_dp
  LDA.b $00, X : PHA
  INX : CPX.b #$10 : BCC .save_dp
  LDA.b $C8 : PHA : LDA.b $C9 : PHA : LDA.b $CA : PHA : LDA.b $CB : PHA

  ; Preserve NMI_HandleArbitraryTilemap VRAM target table ($7F4000..$7F407F)
  ; across DecompressSwordGraphics / LoadItemGFX (which decompress to $7F4000..$7F4BFF).
  ; Safe scratch $7F4CC0..$7F4D3F sits above Slingshot backup ($7F4C00..$7F4CBF) and below $7F5000.
  REP #$30
  LDX.w #$0000
.save_vram_tbl
  LDA.l $7F4000, X : STA.l $7F4CC0, X
  INX : INX
  CPX.w #$0080 : BCC .save_vram_tbl
  SEP #$30

  ; Sync GFX_SWORD ($7E9000..$7E92FF)
  JSL $00D2C8                           ; DecompressSwordGraphics (exits via our hook)

  SEP #$30
  LDA 21, S
  BEQ .skip_items

  ; Preserve Slingshot hand WRAM ($7E9800..$7E98BF) across LoadItemGFX when active
  JSL Slingshot_IsActiveLong
  BCC .no_slingshot_save
    REP #$30
    LDX.w #$0000
  .save_sling
    LDA.l $7E9800, X : STA.l $7F4C00, X
    INX : INX
    CPX.w #$00C0 : BCC .save_sling
    SEP #$30
    LDA.b #$01 : PHA
    BRA .run_items
.no_slingshot_save
  LDA.b #$00 : PHA

.run_items
  JSL $00D231                           ; LoadItemGFX (reloads $7E9480..$7EBFFF using Hooks 1 & 6)
  SEP #$30
  PLA
  BEQ .no_slingshot_restore
    REP #$30
    LDX.w #$0000
  .rest_sling
    LDA.l $7F4C00, X : STA.l $7E9800, X
    INX : INX
    CPX.w #$00C0 : BCC .rest_sling
    SEP #$30
.no_slingshot_restore
  JSR AbyssGbc_ItemsFx_QueryWorld : BCC .skip_items
  STA.l AbyssGbc_ItemsFx_WramWorld
  LDA.b #$A6 : STA.l AbyssGbc_ItemsFx_WramTag

.skip_items
  REP #$30
  LDX.w #$0000
.rest_vram_tbl
  LDA.l $7F4CC0, X : STA.l $7F4000, X
  INX : INX
  CPX.w #$0080 : BCC .rest_vram_tbl
  SEP #$30
  PLA : STA.b $CB : PLA : STA.b $CA : PLA : STA.b $C9 : PLA : STA.b $C8
  LDX.b #$0F
.rest_dp
  PLA : STA.b $00, X
  DEX : BPL .rest_dp
  PLA                                   ; discard mode byte
  PLD : PLB : REP #$30 : PLY : PLX : PLA : PLP
  RTL
}

; Exit tail of Palettes_Load_Sword ($1BED24).
; Entry: M=16, X=16, D=$0000. Fast-path skips unless WramTag/WramWorld or Abyss Sword changed.
AbyssGbc_ItemsFx_OnPalettesLoadSwordExit:
{
  SEP #$30
  JSR AbyssGbc_ItemsFx_QueryWorld : BCC .done
  TAX                                   ; X (8-bit) = world ($00 or $40)
  LDA.l AbyssGbc_ItemsFx_WramTag : CMP.b #$A6 : BNE .sync_full
  TXA : CMP.l AbyssGbc_ItemsFx_WramWorld : BNE .sync_full
  CMP.b #$40 : BNE .done
  LDA.l Sword : CMP.l AbyssGbc_ItemsFx_WramSword : BEQ .done
    JSL AbyssGbc_ItemsFx_SyncSwordOnly
    BRA .done
.sync_full
  JSL AbyssGbc_ItemsFx_SyncSwordAndItemWRAM
  LDA.l $7E0010 : CMP.b #$15 : BNE .done
    LDA.b #$80 : STA.l AbyssGbc_ItemsFx_NmiPending
.done
  SEP #$30
  INC.b $15
  RTL
}

; Hook at MirrorWarp_Initialize ($02B256, replaces JSL $00EE78).
; Entry/Exit: M=8, X=8, D=$0000, DBR=$02.
AbyssGbc_ItemsFx_OnMirrorWarpInit:
{
  JSL $00EE78                           ; displaced Mirror_InitHdma call
  JSL AbyssGbc_ItemsFx_SyncSwordAndItemWRAM
  PHP : SEP #$20
  LDA.b #$80 : STA.l AbyssGbc_ItemsFx_NmiPending
  PLP
  RTL
}

; VBlank NMI DMA streamer for MirrorWarp world flips (32 stages x 4 tiles = 128 B/frame).
; Stages $00..$0F: sheet $73 -> VRAM $4000..$43FF (Do3To4High).
; Stages $10..$1F: sheet $79 -> VRAM $4800..$4BFF (Do3To4Low).
; Entry: M=8, X=16, DBR=$00, D=$0000, $2115=$80, $4300=$1801, $4304=$7E, X=$0040.
; Exit:  Carry=1 if chunk uploaded (custom DMA used), Carry=0 if yielded/idle.
AbyssGbc_ItemsFx_NmiUpload:
{
  LDA.l AbyssGbc_ItemsFx_NmiPending : BMI .active
    CLC : RTL
.active
  REP #$20
  LDA.w #$0080
  JSL NmiArbiter_TrySpend|$800000 : BCC .granted
    SEP #$20
    CLC : RTL
.granted
  SEP #$20
  ; Preserve DP $00..$05
  LDA.b $00 : PHA : LDA.b $01 : PHA : LDA.b $02 : PHA
  LDA.b $03 : PHA : LDA.b $04 : PHA : LDA.b $05 : PHA

  JSR AbyssGbc_ItemsFx_QueryWorld : BCS + : JMP .abort_pop : +
  STA.b $04                             ; $04 = $00 (LW) or $40 (Abyss)

  LDA.l AbyssGbc_ItemsFx_NmiPending
  AND.b #$1F
  PHA                                   ; 1,S = stage 0..31 (1 byte; AND #$000F used when M=16)
  AND.b #$0F
  ; Source byte offset = (stage & $0F) * 96 = (idx * 3) * 32
  REP #$20
  AND.w #$000F
  STA.b $00
  ASL A : CLC : ADC.b $00               ; *3
  ASL #5                                ; *96 (max 15*96 = 1440 = $05A0)
  STA.b $02                             ; $02 = 16-bit byte offset inside sheet
  SEP #$20

  LDA 1, S                              ; stage 0..31
  AND.b #$10 : BNE .sheet79
    ; Sheet $73 -> VRAM $4000 + (stage & $0F) * $40 words
    LDA.b $04 : CMP.b #$40 : BEQ .abyss73
      LDA.l !AbyssGbc_GfxSheetLow+$73  : STA.b $00
      LDA.l !AbyssGbc_GfxSheetHigh+$73 : STA.b $01
      LDA.l !AbyssGbc_GfxSheetBank+$73 : STA.b $04
      BRA .add_off73
  .abyss73
    LDA.b #AbyssGbc_Spr00_Default     : STA.b $00
    LDA.b #AbyssGbc_Spr00_Default>>8  : STA.b $01
    LDA.b #AbyssGbc_Spr00_Default>>16 : STA.b $04
  .add_off73
    REP #$20
    LDA.b $00 : CLC : ADC.b $02 : STA.b $00
    LDA 1, S : AND.w #$000F : ASL #6 : CLC : ADC.w #$4000 : STA.w $2116
    SEP #$20
    LDA.b $04 : STA.b $02
    LDA.b #$80 : STA.w $2115
    LDA.b #$04                          ; 4 tiles
    SEC                                 ; Do3To4High
    JSR AbyssGbc_ItemsFx_Stream3BppToVram
    BRA .stage_done

.sheet79
    ; Sheet $79 -> VRAM $4800 + (stage & $0F) * $40 words
    LDA.b $04 : CMP.b #$40 : BEQ .abyss79
      LDA.l !AbyssGbc_GfxSheetLow+$79  : STA.b $00
      LDA.l !AbyssGbc_GfxSheetHigh+$79 : STA.b $01
      LDA.l !AbyssGbc_GfxSheetBank+$79 : STA.b $04
      BRA .add_off79
  .abyss79
    LDA.b #AbyssGbc_Spr06_Fx     : STA.b $00
    LDA.b #AbyssGbc_Spr06_Fx>>8  : STA.b $01
    LDA.b #AbyssGbc_Spr06_Fx>>16 : STA.b $04
  .add_off79
    REP #$20
    LDA.b $00 : CLC : ADC.b $02 : STA.b $00
    LDA 1, S : AND.w #$000F : ASL #6 : CLC : ADC.w #$4800 : STA.w $2116
    SEP #$20
    LDA.b $04 : STA.b $02
    LDA.b #$80 : STA.w $2115
    LDA.b #$04                          ; 4 tiles
    CLC                                 ; Do3To4Low
    JSR AbyssGbc_ItemsFx_Stream3BppToVram

.stage_done
  PLA                                   ; discard stage
  LDA.l AbyssGbc_ItemsFx_NmiPending : INC A
  CMP.b #$A0 : BCC .more
    LDA.b #$00
    STA.l AbyssGbc_ItemsFx_NmiPending
    JSR AbyssGbc_ItemsFx_QueryWorld : BCC .done_nmi
    STA.l AbyssGbc_ItemsFx_VramWorld
    LDA.b #$A6 : STA.l AbyssGbc_ItemsFx_VramTag
    JSL Slingshot_IsActiveLong : BCC .done_nmi
      LDA.b #$01 : STA.l Slingshot_NmiPending
    BRA .done_nmi
.more
  STA.l AbyssGbc_ItemsFx_NmiPending
.done_nmi
  PLA : STA.b $05 : PLA : STA.b $04 : PLA : STA.b $03
  PLA : STA.b $02 : PLA : STA.b $01 : PLA : STA.b $00
  SEP #$20
  REP #$10
  LDA.b #$80 : STA.w $2115
  REP #$20
  LDA.w #$1801 : STA.w $4300
  SEP #$20
  LDA.b #$7E : STA.w $4304
  LDX.w #$0040
  SEC
  RTL

.abort_pop
  LDA.b #$00 : STA.l AbyssGbc_ItemsFx_NmiPending
  PLA : STA.b $05 : PLA : STA.b $04 : PLA : STA.b $03
  PLA : STA.b $02 : PLA : STA.b $01 : PLA : STA.b $00
  SEP #$20
  REP #$10
  CLC
  RTL
}

; Generated Bank $6E binaries (4 x 768 B swords + 5 x 1,536 B raw 3bpp + 3 LZ2 sheets)
incsrc "Data/graphics/editable/abyss_gbc_items_fx/abyss_gbc_items_fx_data.asm"
assert AbyssGbc_Spr07_Fx2 == AbyssGbc_Spr06_Fx+$0600, "LoadCommonSprites_b requires AbyssGbc_Spr07_Fx2 immediately after AbyssGbc_Spr06_Fx"

AbyssGbc_ItemsFx_Bank6EEnd:
assert (AbyssGbc_SwordTiles_L4+$0300)>>16 == $6E, "AbyssGbc Sword L4 crossed Bank $6E"
print "AbyssGbc_ItemsFx Bank $6E end: ", pc, " (free: ", dec($6EE000-AbyssGbc_ItemsFx_Bank6EEnd), " bytes before $6EE000)"
assert pc() <= $6EE000, "Items/abyss_gbc_items_fx.asm exceeded $6EA000..$6EDFFF (Bank $6E tail $6EE000..$6EFFFF owned by Masks/form_abilities.asm)"
pullpc

; =============================================================================
; Village Cats ($28 Action 3) & Cuccos ($0B) 4BPP NMI VRAM Uploader & OAM Hooks
;
; Bank $73 slice ($739E00..$73DFFF, between ExpandedObjects and D3Prison $73E000):
;   - 0 bytes added to Bank $30 / $32 / $55 / $5C / $70 / $71.
;   - Uses Universal LW SP4 ($08, attr $29 / $69 H-flip) -> 0 B CGRAM DMA.
;   - Streams via NmiArbiter_TrySpend (256 B/f):
;       * Village Cuccos ($0B, Data/graphics/npcs/village_cuccos_4bpp.4bpp, 2,048 B):
;           - OW $00 (Toto Ranch, coexisting w/ Epona Slot 0 low & RunningMan Slot 3):
;             1,024 B (4x256 B/f, Row 0+1) -> VRAM $5200..$53FF (CHR $20..$3F)
;           - OW $22, Room $0108:
;             2,048 B (8x256 B/f) -> VRAM $5C00..$5FFF (CHR $C0..$FF), or
;             1,024 B -> $5C00..$5DFF (CHR $C0..$DF) if co-located w/ Cat $28
;           - Room $0119 (Town Hall, coexisting w/ Blind's Hut Guy $29 $CA/$DA):
;             1,024 B (4x256 B/f, Row 0+1) -> VRAM $5E00..$5FFF (CHR $E0..$FF)
;           - OW $23 (Wayward Village, coexisting w/ OldSnitch/RichardLady $3D Slot 3
;             $C0/$C2/$E0..$E8 & Village Dog $25 Slot 0 $00..$3F):
;             Mode 4 tile-carved 768 B (256+256+128+128 B/f) -> VRAM $5C40..$5CFF &
;             $5D40..$5DFF (CHR $C4..$CF / $D4..$DF) — 0 overlap w/ $3D, $25, $28, $EA/$EC!
;       * Village Cats ($28 Action 3, Data/graphics/npcs/village_cats_4bpp.4bpp, 8,192 B):
;           - Active coat slice (Grey/White/Brown/Orange) streamed WITHOUT Slot 1
;             ($5400..$57FF), so HylianGuard / WaywardNpc DMA NEVER overwrites Cats!
;           - Cat-only scenes ($00F2/$0102/$0104/$0106/$0107/$010E/$0112/$0114/$011F):
;             1,536 B (6x256 B/f, coat Rows 1..3) -> VRAM $5D00..$5FFF (CHR $D0..$FF)
;           - Co-located w/ Cucco $0B or Slot-3-low NPCs (OW $23 / Room $0103 / Room $0119):
;             1,024 B (4x256 B/f, coat Rows 2..3) -> VRAM $5E00..$5FFF (CHR $E0..$FF)
;   - Safely preserves Abyss GBC ($7EF3CA == #$40) and non-village/credits scenes.
; =============================================================================

if not(defined("CATS_CUCCOS_4BPP_NMI_UPLOAD"))
  !CATS_CUCCOS_4BPP_NMI_UPLOAD = 1
endif

if not(defined("MINECART_CUCCO_CAT_WRAM_DEFINED"))
  Cat_VramState        = $7F5AE6
  Cat_LastArea         = $7F5AE7
  Cat_LastRoomHi       = $7F5AE8
  Cat_LastInd          = $7F5AE9
  Cat_CoatPage         = $7F5AEA
  Cat_StageMask        = $7F5AEB
  Cucco_VramState      = $7F5AEC
  Cucco_LastArea       = $7F5AED
  Cucco_LastInd        = $7F5AEE
  Cucco_LayoutMode     = $7F5AEF
endif

; ---- Vanilla Bank $06 Cucco ($0B) draw hook ($06:A5D7..$06:A5DC, 6 bytes) ----
; Guarded by preimage bytes so vanilla/abyss fallback ($06:DBF0) stays exact.
assert read3($06A5D7) == $DC1020 && read3($06A5DA) == $0EB0BD, "Sprite_0B_Cucco Draw site ($06:A5D7) changed"
assert read4($06DBF0) == $20AB4B8B, "SpriteDraw_SingleLarge_long ($06:DBF0) preimage changed"

pushpc
org $06A5D7 ; @hook module=Sprites name=Cucco_Draw4BppHook kind=jsl target=Cucco_Draw4BppHook expected_m=8 expected_x=8 expected_exit_m=8 expected_exit_x=8 protected_size=6
  JSL Cucco_Draw4BppHook|$800000
  NOP #2
assert pc() == $06A5DD, "Cucco_Draw4BppHook hook size mismatch"

; ---- Bank $73 code + 4BPP sheets ($73A800..$73DFFF) ----
if defined("ExpandedObj_Bank73_End")
  assert ExpandedObj_Bank73_End <= $73A800, "ExpandedObjects overlapped CatsCuccos Bank $73 slice ($73A800)"
endif
assert read4($73A800) == $00000000 || read4($73A800) == $FFFFFFFF, "Bank $73 ($73A800) preimage is non-empty"

org $73A800 ; @manifest-org-bank=$73
CatsCuccos4Bpp_Bank73Start:

; -----------------------------------------------------------------------------
; Context Predicates (M=8, X=8, any DBR; preserve X, Y)
; -----------------------------------------------------------------------------

; Out: C=1 if a live $28 sprite exists in active SprState[0..15]; C=0 otherwise.
; Width-safe under caller X=8 or X=16 (expects M=8). Preserves X, Y, X-width.
CatCucco_HasLiveCat:
{
  PHP
  REP #$10
  PHX
  SEP #$10
  LDX.b #$0F
.loop
  LDA.l $7E0DD0, X : BEQ .next
    LDA.l $7E0E20, X : CMP.b #$28 : BEQ .found
.next
  DEX : BPL .loop
  REP #$10
  PLX
  PLP
  CLC
  RTS
.found
  REP #$10
  PLX
  PLP
  SEC
  RTS
}

; Out: C=1 if a live $0B sprite exists in active SprState[0..15]; C=0 otherwise.
; Width-safe under caller X=8 or X=16 (expects M=8). Preserves X, Y, X-width.
CatCucco_HasLiveCucco:
{
  PHP
  REP #$10
  PHX
  SEP #$10
  LDX.b #$0F
.loop
  LDA.l $7E0DD0, X : BEQ .next
    LDA.l $7E0E20, X : CMP.b #$0B : BEQ .found
.next
  DEX : BPL .loop
  REP #$10
  PLX
  PLP
  CLC
  RTS
.found
  REP #$10
  PLX
  PLP
  SEC
  RTS
}

; Out: C=1 if current scene supports 4BPP Cuccos ($0B), with A = desired Cucco_LayoutMode:
;      0 = Slot 3 full ($5C00..$5FFF, 8 stages)
;      1 = OW $00 Slot 0 high ($5200..$53FF, 4 stages, disjoint from Epona & RunningMan Slot 3)
;      2 = Slot 3 low ($5C00..$5DFF, 4 stages, co-located w/ Cat $28)
;      3 = Slot 3 high ($5E00..$5FFF, 4 stages, preserves Slot-3-low NPCs in Room $0119)
;      4 = OW $23 tile-carved Slot 3 cols 4..15 ($5C40..$5CFF + $5D40..$5DFF, 4 stages = 768 B,
;          preserves OldSnitch/RichardLady $3D $C0/$C2/$E0..$E8, Dog $25 Slot 0, Cat $28, & $EA/$EC)
Cucco_IsActiveContext:
{
  LDA.l $7EF3CA : CMP.b #$40 : BEQ .no
  LDA.l $7E001B : BNE .indoors
  LDA.l $7E008A
  CMP.b #$00 : BEQ .ow00
  CMP.b #$22 : BEQ .check_cat
  CMP.b #$23 : BEQ .ow23
.no
  CLC
  RTS

.ow00
  LDA.b #$01
  SEC
  RTS

.ow23
  ; Wayward Village: Slot 0 belongs to Village Dog ($25, sheet $9E), Slot 3 cols 0..3 & rows 2..3
  ; belong to OldSnitch/RichardLady ($3D: $C0/$C2/$E0..$E8); carve Slot 3 cols 4..15 ($C4..$CF/$D4..$DF).
  LDA.b #$04
  SEC
  RTS

.indoors
  REP #$20
  LDA.l $7E00A0
  CMP.w #$0108 : BEQ .uw_ok
  CMP.w #$0119 : BEQ .uw_119
  SEP #$20
  CLC
  RTS
.uw_119
  SEP #$20
  ; Room $0119 (Town Hall) hosts Blind's Hut Guy ($29, body $CA/$DA in $5C00..$5DFF);
  ; place 4BPP Cuccos in Slot 3 high ($5E00..$5FFF) so $29 is never overwritten.
  LDA.b #$03
  SEC
  RTS
.uw_ok
  SEP #$20
.check_cat
  JSR CatCucco_HasLiveCat : BCS .shared_w_cat
    LDA.b #$00
    SEC
    RTS
.shared_w_cat
  LDA.b #$02
  SEC
  RTS
}

; Out: C=1 if current scene supports 4BPP Village Cats ($28), with A = desired Cat_StageMask:
;      0 = Rows 1..3 -> $5D00..$5FFF (6 stages)
;      1 = Rows 2..3 -> $5E00..$5FFF (4 stages, co-located w/ Cucco $0B or Slot-3-low NPCs)
Cat_IsActiveContext:
{
  LDA.l $7EF3CA : CMP.b #$40 : BEQ .no
  LDA.l $7E001B : BNE .indoors
  LDA.l $7E008A : CMP.b #$23 : BEQ .shared_w_cucco ; always use Mode 1 on OW $23 so Cucco spawn/despawn never re-arms Cat VRAM DMA
.no
  CLC
  RTS

.indoors
  REP #$20
  LDA.l $7E00A0
  CMP.w #$00F2 : BEQ .uw_ok
  CMP.w #$0102 : BEQ .uw_ok
  CMP.w #$0103 : BEQ .uw_high_only ; Tavern hosts Innkeeper ($35: $C4/$D4,$CA/$DA) & $29 ($CA/$DA) in $5C00..$5DFF
  CMP.w #$0104 : BEQ .uw_ok
  CMP.w #$0106 : BEQ .uw_ok
  CMP.w #$0107 : BEQ .uw_ok
  CMP.w #$010E : BEQ .uw_ok
  CMP.w #$0112 : BEQ .uw_ok
  CMP.w #$0114 : BEQ .uw_ok
  CMP.w #$0119 : BEQ .uw_ok
  CMP.w #$011F : BEQ .uw_ok
  SEP #$20
  CLC
  RTS
.uw_high_only
  SEP #$20
  BRA .shared_w_cucco
.uw_ok
  SEP #$20
.check_cucco
  JSR CatCucco_HasLiveCucco : BCS .shared_w_cucco
    LDA.b #$00
    SEC
    RTS
.shared_w_cucco
  LDA.b #$01
  SEC
  RTS
}

; Selects active coat (0..3) deterministically from SprSubtype or room/area.
; Entry: M=8, X=8. Preserves X, Y. Out: A = 0..3.
Cat_SelectCoat:
{
  LDA.l SprSubtype, X : BEQ .by_room
  CMP.b #$05 : BCS .by_room
    DEC A
    RTS
.by_room
  LDA.l $7E001B : BEQ .grey
  REP #$20
  LDA.l $7E00A0
  CMP.w #$0107 : BEQ .white  ; Library: White Emerald-Eyes
  CMP.w #$00F2 : BEQ .brown  ; Twin Cottage West: Brown Tabby
  CMP.w #$0103 : BEQ .orange ; Wayward House: Orange Ginger
  SEP #$20
.grey
  LDA.b #$00
  RTS
.white
  SEP #$20 : LDA.b #$01 : RTS
.brown
  SEP #$20 : LDA.b #$02 : RTS
.orange
  SEP #$20 : LDA.b #$03 : RTS
}

; -----------------------------------------------------------------------------
; Lazy-Arm Helpers (0 DP clobber; preserve A, X, Y, P, DBR)
; -----------------------------------------------------------------------------

Cucco_EnsureVramLoaded:
{
  PHP
  REP #$30
  PHA : PHX : PHY : PHB
  PHK : PLB
  SEP #$30

  ; Defer during transitions ($11 != 0) EXCEPT Spotlight Open ($10 == #$10, where $11 == $01
  ; while the iris opens and vanilla is NOT reloading sprite sheets); always defer on $19 != 0.
  LDA.l $7E0011 : BEQ .sub_ok
    LDA.l $7E0010 : CMP.b #$10 : BNE .done
.sub_ok
  LDA.l $7E0019 : BNE .done

  JSR Cucco_IsActiveContext : BCC .done
  TAY ; Y = desired Cucco_LayoutMode (0..4)

  LDA.l Cucco_VramState : BEQ .arm
  TYA : CMP.l Cucco_LayoutMode : BNE .arm
  LDA.l $7E001B : CMP.l Cucco_LastInd : BNE .arm
  LDA.l $7E001B : BNE .chk_room
    LDA.l $7E008A : CMP.l Cucco_LastArea : BNE .arm
    BRA .done
.chk_room
  LDA.l $7E00A0 : CMP.l Cucco_LastArea : BEQ .done

.arm
  TYA : STA.l Cucco_LayoutMode
  LDA.l $7E001B : STA.l Cucco_LastInd : BNE .arm_uw
    LDA.l $7E008A : BRA .arm_store_area
.arm_uw
  LDA.l $7E00A0
.arm_store_area
  STA.l Cucco_LastArea
  LDA.b #$80 : STA.l Cucco_VramState

.done
  REP #$30
  PLB : PLY : PLX : PLA
  PLP
  RTL
}

; Entry: X = sprite slot (M=8, X=8). Preserves A, X, Y, P, DBR.
Cat_EnsureVramLoaded:
{
  PHP
  REP #$30
  PHA : PHX : PHY : PHB
  PHK : PLB
  SEP #$30

  ; Defer during transitions ($11 != 0) EXCEPT Spotlight Open ($10 == #$10); always defer on $19 != 0.
  LDA.l $7E0011 : BEQ .cat_sub_ok
    LDA.l $7E0010 : CMP.b #$10 : BEQ .cat_sub_ok
      BRL .done
.cat_sub_ok
  LDA.l $7E0019 : BEQ +
    BRL .done
  +

  JSR Cat_IsActiveContext : BCS +
    BRL .done
  +
  TAY                                      ; Y = desired Cat_StageMask (0/1)
  JSR Cat_SelectCoat
  PHA                                      ; 1,S = desired coat (0..3)

  LDA.l Cat_VramState : BEQ .arm
  TYA : CMP.l Cat_StageMask : BNE .arm
  LDA $01, S : CMP.l Cat_CoatPage : BNE .arm
  LDA.l $7E001B : CMP.l Cat_LastInd : BNE .arm
  LDA.l $7E001B : BNE .chk_room
    LDA.l $7E008A : CMP.l Cat_LastArea : BNE .arm
    BRA .done_pop
.chk_room
  LDA.l $7E00A0 : CMP.l Cat_LastArea   : BNE .arm
  LDA.l $7E00A1 : CMP.l Cat_LastRoomHi : BEQ .done_pop

.arm
  TYA : STA.l Cat_StageMask
  PLA : STA.l Cat_CoatPage
  LDA.l $7E001B : STA.l Cat_LastInd : BNE .arm_uw
    LDA.l $7E008A : STA.l Cat_LastArea
    LDA.b #$00 : STA.l Cat_LastRoomHi
    BRA .arm_kick
.arm_uw
  LDA.l $7E00A0 : STA.l Cat_LastArea
  LDA.l $7E00A1 : STA.l Cat_LastRoomHi
.arm_kick
  LDA.b #$80 : STA.l Cat_VramState
  BRA .done

.done_pop
  PLA
.done
  REP #$30
  PLB : PLY : PLX : PLA
  PLP
  RTL
}

; -----------------------------------------------------------------------------
; NMI Uploaders (called from MidframeGuards_NmiDispatch at $008B25)
; Entry: M=8, X=16, DBR=$00, VMAIN=$80, DMA0=$1801. 0 DP writes.
; Out: C=1 if 256 B DMA executed (caller restores $4304=#$7E, X=#$0040); C=0 else.
; -----------------------------------------------------------------------------

Cucco_NmiUpload:
{
  JSR Cucco_IsActiveContext : BCC .abort_near
  CMP.l Cucco_LayoutMode : BNE .abort_near
  LDA.b $1B : CMP.l Cucco_LastInd : BNE .abort_near
  LDA.b $1B : BNE .chk_uw
    LDA.b $8A : CMP.l Cucco_LastArea : BEQ .ctx_ok
.abort_near
    BRL .abort
.chk_uw
  LDA.b $A0 : CMP.l Cucco_LastArea : BNE .abort_near

.ctx_ok
  ; Abort to $00 if vanilla incremental sprite GFX reload ($19) is active so we restart cleanly from stage 0.
  LDA.b $19 : BNE .abort_near
  ; Defer during screen transitions/scrolls ($11 != 0) EXCEPT Spotlight Open ($10 == #$10).
  LDA.b $11 : BEQ .sub_ok
    LDA.b $10 : CMP.b #$10 : BNE .ret_near
.sub_ok
  LDA.l Cucco_VramState : BPL .ret_near

  ; Mode 4 (OW $23 tile-carved Slot 3 cols 4..15): 4 stages (256+256+128+128 = 768 B)
  ; Writes ONLY $5C40..$5CFF and $5D40..$5DFF, preserving OldSnitch ($3D) & vanilla $EA/$EC.
  LDA.l Cucco_LayoutMode : CMP.b #$04 : BNE .std_upload
    REP #$20
    LDA.l Cucco_VramState : AND.w #$0003 : ASL A : TAX
    LDA.l .mode4_len, X
    JSL NmiArbiter_TrySpend|$800000
    SEP #$20
    BCS .ret_near
    LDA.b #Cuccos_GfxStart>>16 : STA.w $4304
    REP #$20
    LDA.l .mode4_src, X : CLC : ADC.w #Cuccos_GfxStart&$FFFF : STA.w $4302
    LDA.l .mode4_vram, X : STA.w $2116
    LDA.l .mode4_len, X : STA.w $4305
    SEP #$20
    LDA.b #$01 : STA.w $420B
    BRL .post_dma
.ret_near
  BRL .ret_clc

.std_upload
  REP #$20
  LDA.w #$0100
  JSL NmiArbiter_TrySpend|$800000
  SEP #$20
  BCS .ret_near

  LDA.b #Cuccos_GfxStart>>16 : STA.w $4304

  ; Stage s = Cucco_VramState & #$07 (0..7 or 0..3)
  ; Mode 0: VRAM = $5C00 + s*$80 (8 stages -> 2,048 B)
  ; Mode 1: VRAM = $5200 + s*$80 (4 stages -> 1,024 B)
  ; Mode 2: VRAM = $5C00 + s*$80 (4 stages -> 1,024 B)
  ; Mode 3: VRAM = $5E00 + s*$80 (4 stages -> 1,024 B)
  REP #$20
  LDA.l Cucco_VramState : AND.w #$0007
  PHA
  XBA
  CLC : ADC.w #Cuccos_GfxStart&$FFFF : STA.w $4302
  PLA
  ASL #7
  PHA
  SEP #$20
  LDA.l Cucco_LayoutMode
  CMP.b #$01 : BEQ .base_5200
  CMP.b #$03 : BEQ .base_5e00
    REP #$20 : PLA : CLC : ADC.w #$5C00 : BRA .set_vram
.base_5200
  REP #$20 : PLA : CLC : ADC.w #$5200 : BRA .set_vram
.base_5e00
  REP #$20 : PLA : CLC : ADC.w #$5E00
.set_vram
  STA.w $2116
  SEP #$20

  LDX.w #$0100 : STX.w $4305
  LDA.b #$01   : STA.w $420B

.post_dma
  LDA.b #$7E   : STA.w $4304
  REP #$20
  LDA.w #$0ADC : STA.w $4302
  SEP #$20

  ; Mode 0 finishes after stage 7 ($88 -> $01); Modes 1..4 finish after stage 3 ($84 -> $01)
  LDA.l Cucco_LayoutMode : BEQ .limit_8
    LDA.l Cucco_VramState : INC A
    CMP.b #$84 : BCC .more
    LDA.b #$01 : BRA .more
.limit_8
  LDA.l Cucco_VramState : INC A
  CMP.b #$88 : BCC .more
    LDA.b #$01
.more
  STA.l Cucco_VramState
  SEC
  RTL

.abort
  LDA.b #$00 : STA.l Cucco_VramState
.ret_clc
  CLC
  RTL

  ; Mode 4 (OW $23) tile-carved Slot 3 Row 0+1 cols 4..15 ($C4..$CF / $D4..$DF):
  ;   Stage 0/1: White Idle/Peck/Flap1/Flap2 (256 B top -> $5C40, 256 B bot -> $5D40)
  ;   Stage 2/3: Gold Idle/Flap              (128 B top -> $5CC0, 128 B bot -> $5DC0)
  .mode4_src  : dw $0000, $0200, $0140, $0340
  .mode4_vram : dw $5C40, $5D40, $5CC0, $5DC0
  .mode4_len  : dw $0100, $0100, $0080, $0080
}

Cat_NmiUpload:
{
  JSR Cat_IsActiveContext : BCC .abort_near
  CMP.l Cat_StageMask : BNE .abort_near
  LDA.b $1B : CMP.l Cat_LastInd : BNE .abort_near
  LDA.b $1B : BNE .chk_uw
    LDA.b $8A : CMP.l Cat_LastArea : BEQ .ctx_ok
.abort_near
    BRL .abort
.chk_uw
  LDA.b $A0 : CMP.l Cat_LastArea : BNE .abort_near
  LDA.b $A1 : CMP.l Cat_LastRoomHi : BNE .abort_near

.ctx_ok
  LDA.b $19 : BNE .abort_near
  LDA.b $11 : BEQ .cat_nmi_sub_ok
    LDA.b $10 : CMP.b #$10 : BNE .ret_near
.cat_nmi_sub_ok
  LDA.l Cat_VramState : BPL .ret_near

  REP #$20
  LDA.w #$0100
  JSL NmiArbiter_TrySpend|$800000
  SEP #$20
  BCC .do_dma
.ret_near
  BRL .ret_clc
.do_dma

  LDA.b #Cats_GfxStart>>16 : STA.w $4304

  ; Coat base offset = coat * $0800 (2,048 B per coat row)
  ; Mode 0 (Cat_StageMask == 0): Rows 1..3 (src +$0200 + s*256 -> VRAM $5D00 + s*$80, 6 stages)
  ; Mode 1 (Cat_StageMask == 1): Rows 2..3 (src +$0400 + s*256 -> VRAM $5E00 + s*$80, 4 stages)
  LDA.l Cat_StageMask : BEQ .mode0_offs
    LDA.b #$04 : BRA .have_row_hi
.mode0_offs
  LDA.b #$02
.have_row_hi
  REP #$20
  AND.w #$00FF
  XBA                                      ; A_16 = $0200 or $0400
  PHA                                      ; 1,S = row_off (16-bit)
  LDA.l Cat_CoatPage : AND.w #$0003
  XBA : ASL #3                             ; A_16 = coat * $0800
  CLC : ADC $01, S
  STA $01, S                               ; 1,S = coat*$0800 + row_off ($03,S after next PHA)
  LDA.l Cat_VramState : AND.w #$0007
  PHA                                      ; 1,S = stage s (16-bit)
  XBA                                      ; s * 256
  CLC : ADC $03, S                         ; + coat*$0800 + row_off
  CLC : ADC.w #Cats_GfxStart&$FFFF
  STA.w $4302
  PLA                                      ; s
  ASL #7                                   ; s * 128 words
  PHA
  SEP #$20
  LDA.l Cat_StageMask : BEQ .vram_5d00
    REP #$20 : PLA : CLC : ADC.w #$5E00 : BRA .set_vram
.vram_5d00
  REP #$20 : PLA : CLC : ADC.w #$5D00
.set_vram
  STA.w $2116
  PLA                                      ; discard coat_row_off (16-bit)
  SEP #$20

  LDX.w #$0100 : STX.w $4305
  LDA.b #$01   : STA.w $420B

  LDA.b #$7E   : STA.w $4304
  REP #$20
  LDA.w #$0ADC : STA.w $4302
  SEP #$20

  LDA.l Cat_StageMask : BEQ .limit_6
    LDA.l Cat_VramState : INC A
    CMP.b #$84 : BCC .more
    LDA.b #$01 : BRA .more
.limit_6
  LDA.l Cat_VramState : INC A
  CMP.b #$86 : BCC .more
    LDA.b #$01
.more
  STA.l Cat_VramState
  SEC
  RTL

.abort
  LDA.b #$00 : STA.l Cat_VramState
.ret_clc
  CLC
  RTL
}

; -----------------------------------------------------------------------------
; Cucco ($0B) 4BPP OAM Draw Hook ($06:A5D7)
; Entry: M=8, X=8, DBR=$06, X=sprite slot. Preserves X.
; Exit: A = SprProps ($0EB0,X) with matching Z flag; M=8, X=8, DBR=$06.
; -----------------------------------------------------------------------------
Cucco_Draw4BppHook:
{
  JSR Cucco_IsActiveContext : BCS +
    BRL .fallback
  +
  JSL Cucco_EnsureVramLoaded|$800000
  LDA.l Cucco_VramState : CMP.b #$01 : BEQ .draw_4bpp
    ; Active 4BPP Cucco context still streaming ($80..$87) or awaiting room-entry
    ; settle ($00): hide the body tile rather than flashing the wrong-color vanilla
    ; 3BPP Cucco before snapping into 4BPP White/Yellow/Gold!
  .hide_partial
    JSL Sprite_PrepOamCoord|$800000
    BRL .skip_tile

.draw_4bpp
  JSL Sprite_PrepOamCoord|$800000
  BCC +
    BRL .skip_tile
  +

  ; Select Cucco tile CHR from Cucco_LayoutMode + variant (X&3) + pose (0..3)
  ; Pose bit 0 = vanilla SprGfx ($0DC0,X) & 1 (Idle/Peck),
  ; bit 1 = Flap when carried ($0DD0=#$0A) / fleeing ($0D80=#$02) / airborne ($0F70!=0).
  ; Unflipped 4BPP Cuccos face LEFT (matching vanilla .h_flip db $40, $00).
  LDA.w SprGfx, X : AND.b #$01 : STA.b $06
  LDA.w SprState, X : CMP.b #$0A : BEQ .flapping
  LDA.w SprAction, X : CMP.b #$02 : BEQ .flapping
  LDA.w SprHeight, X : BEQ .pose_ok
.flapping
  LDA.b $06 : ORA.b #$02 : STA.b $06
.pose_ok

  PHX
  TXA : AND.b #$03 : ASL #2 : ORA.b $06
  TAX
  LDA.l Cucco_LayoutMode : BEQ .tbl_full
  CMP.b #$04 : BEQ .tbl_mode4
    ; Modes 1 ($20), 2 ($C0), & 3 ($E0) carry Row 0+1 only (White 0/1/3, Gold 2)
    LDA.l .chr_row0_only, X
    PHA
    LDA.l Cucco_LayoutMode
    CMP.b #$01 : BEQ .base_20
    CMP.b #$03 : BEQ .base_e0
      PLA : CLC : ADC.b #$C0 : BRA .have_chr
  .base_20
    PLA : CLC : ADC.b #$20 : BRA .have_chr
  .base_e0
    PLA : CLC : ADC.b #$E0 : BRA .have_chr
.tbl_mode4
  LDA.l .chr_mode4, X
  BRA .have_chr
.tbl_full
  LDA.l .chr_full, X
.have_chr
  STA.b $07
  PLX

  ; Preserve vanilla H-flip ($40) from SprProps and layer/swarm priority ($30) from $05
  LDA.w SprProps, X : AND.b #$40 : STA.b $08
  LDA.b $05 : AND.b #$30 : ORA.b $08 : ORA.b #$09 : STA.b $08 ; SP4 ($08), page 1

  LDY.b #$00
  REP #$20
  LDA.b $00 : STA.b ($90), Y
  INY
  LDA.b $02 : CLC : ADC.w #$0010 : CMP.w #$0100
  SEP #$20
  BCS .clip_y
    LDA.b $02 : BRA .write_y
.clip_y
  LDA.b #$F0
.write_y
  STA.b ($90), Y
  INY
  LDA.b $07 : STA.b ($90), Y
  INY
  LDA.b $08 : STA.b ($90), Y

  LDA.b $01 : AND.b #$01 : ORA.b #$02
  STA.b ($92)

.skip_tile
  LDA.w SprGfxProps, X : AND.b #$10 : BEQ .no_shadow
    JSL Sprite_DrawShadow|$800000
.no_shadow
  LDA.w $0EB0, X
  RTL

.fallback
  JSL $06DBF0 ; SpriteDraw_SingleLarge_long
  LDA.w $0EB0, X
  RTL

  ; 4 variants x 4 left-facing frames (Idle, Peck, Flap1, Flap2):
  ;   v0: White  ($C0/$C2/$C4/$C6)
  ;   v1: Yellow ($E0/$E2/$E4/$E6)
  ;   v2: Gold   ($CA/$CA/$CC/$CC)
  ;   v3: White  ($C0/$C2/$C4/$C6) — avoids backwards right-facing $E8/$EA morphing on hop
  .chr_full
  db $C0, $C2, $C4, $C6
  db $E0, $E2, $E4, $E6
  db $CA, $CA, $CC, $CC
  db $C0, $C2, $C4, $C6

  ; Relative tile offsets inside Row 0+1 (added to $20, $C0, or $E0)
  .chr_row0_only
  db $00, $02, $04, $06
  db $00, $02, $04, $06
  db $0A, $0A, $0C, $0C
  db $00, $02, $04, $06

  ; Mode 4 (OW $23) tile-carved Slot 3 cols 4..15 ($C4..$CF / $D4..$DF):
  ;   White ($C4/$C6/$C8/$CA), Gold ($CC/$CC/$CE/$CE)
  .chr_mode4
  db $C4, $C6, $C8, $CA
  db $C4, $C6, $C8, $CA
  db $CC, $CC, $CE, $CE
  db $C4, $C6, $C8, $CA
}

; -----------------------------------------------------------------------------
; Village Cat ($28 Action 3) 4BPP OAM Draw Hook (called from VillageCat_Draw)
; Entry: M=8, X=8, DBR=$06, X=sprite slot. Preserves X.
; Out: C=1 if 4BPP Cat drawn; C=0 if caller should fall back to vanilla/3BPP.
; -----------------------------------------------------------------------------
Cat_TryDraw4Bpp:
{
  JSR Cat_IsActiveContext : BCS +
    BRL .fallback
  +
  JSL Cat_EnsureVramLoaded|$800000
  LDA.l Cat_VramState : CMP.b #$01 : BEQ +
    BRL .fallback
  +

  JSL Sprite_PrepOamCoord|$800000
  BCC .on_screen
    JSL Sprite_DrawShadow|$800000
    SEC
    RTL

.on_screen
  LDA.b #$14 : JSL OAM_AllocateFromRegionB|$800000 ; 4 cat pieces (slots 0..3) + 1 shadow (slot 4)

  ; Choose pose (0=Walk1, 1=Walk2, 2=Sit, 3=Sleep)
  LDA.w SprHeight, X : BNE .walk
  LDA.w SprXSpeed, X : ORA.w SprYSpeed, X : BEQ .idle
.walk
  LDA.b $1A : LSR #3 : AND.b #$01
  BRA .have_pose
.idle
  LDA.w SprTimerA, X : BNE .sit
  TXA : EOR.b $A0 : AND.b #$01 : BEQ .sit
    LDA.b #$03 ; Sleep curled
    BRA .have_pose
.sit
  LDA.b #$02
.have_pose
  STA.b $06

  ; Attributes: $29 right-facing unflipped, $69 H-flipped left-facing (LW SP4 $08)
  LDA.w SprProps, X : AND.b #$40 : ORA.b #$29 : STA.b $08

  ; Piece index = (pose << 1) | flip_bit (0..7) -> body 2x 16x16 at Row 2 ($E0/$E4/$E8/$EC)
  LDA.b $06 : ASL A
  PHA
  LDA.b $08 : AND.b #$40 : BEQ .no_flip_idx
    PLA : ORA.b #$01 : BRA .have_body_idx
.no_flip_idx
  PLA
.have_body_idx
  PHX
  TAX
  LDA.l .body_l_dx, X : STA.b $09
  LDA.l .body_r_dx, X : STA.b $0A
  LDA.l .body_l_chr, X : STA.b $0B
  LDA.l .body_r_chr, X : STA.b $0C
  PLX

  ; Emit OAM Slot 0: Left 16x16 (y=0)
  LDY.b #$00
  LDA.b $09 : JSR Cat_SignExt16
  REP #$20
  CLC : ADC.b $00 : STA.b ($90), Y
  AND.w #$0100 : STA.b $0E
  INY
  LDA.b $02 : STA.b ($90), Y
  CLC : ADC.w #$0010 : CMP.w #$0100
  SEP #$20
  BCC .l_y_ok
    LDA.b #$F0 : STA.b ($90), Y
.l_y_ok
  INY
  LDA.b $0B : STA.b ($90), Y
  INY
  LDA.b $08 : STA.b ($90), Y
  LDY.b #$00 : LDA.b $0F : ORA.b #$02 : STA.b ($92), Y

  ; Emit OAM Slot 1: Right 16x16 (y=0)
  LDY.b #$04
  LDA.b $0A : JSR Cat_SignExt16
  REP #$20
  CLC : ADC.b $00 : STA.b ($90), Y
  AND.w #$0100 : STA.b $0E
  INY
  LDA.b $02 : STA.b ($90), Y
  CLC : ADC.w #$0010 : CMP.w #$0100
  SEP #$20
  BCC .r_y_ok
    LDA.b #$F0 : STA.b ($90), Y
.r_y_ok
  INY
  LDA.b $0C : STA.b ($90), Y
  INY
  LDA.b $08 : STA.b ($90), Y
  LDY.b #$01 : LDA.b $0F : ORA.b #$02 : STA.b ($92), Y

  ; Emit optional Row 1 ear-tip 8x8 tile(s) only when Cat_StageMask == 0 ($5D00..$5FFF live)
  LDA.l Cat_StageMask : BNE .hide_ears
  LDA.b $06 : CMP.b #$03 : BEQ .hide_ears

  ; Ear index = (pose << 1) | flip_bit (0..5)
  LDA.b $06 : ASL A
  PHA
  LDA.b $08 : AND.b #$40 : BEQ .ear_idx_ok
    PLA : ORA.b #$01 : BRA .have_ear_idx
.ear_idx_ok
  PLA
.have_ear_idx
  PHX
  TAX
  LDA.l .ear1_dx, X : STA.b $09
  LDA.l .ear1_chr, X : STA.b $0B
  LDA.l .ear2_dx, X : STA.b $0A
  LDA.l .ear2_chr, X : STA.b $0C
  PLX

  LDY.b #$08
  JSR Cat_EmitEar8x8

  ; Ear B ($D3 on Walk1; $FF=none for Walk2/Sit)
  LDA.b $0C : CMP.b #$FF : BEQ .hide_ear2
    LDA.b $0A : STA.b $09
    LDA.b $0C : STA.b $0B
    LDY.b #$0C
    JSR Cat_EmitEar8x8
    BRA .draw_shadow

.hide_ears
  LDY.b #$09 : LDA.b #$F0 : STA.b ($90), Y
.hide_ear2
  LDY.b #$0D : LDA.b #$F0 : STA.b ($90), Y

.draw_shadow
  ; Place Sprite_DrawShadow at OAM slot 4 ($10 bytes into $90) so slots 0..3 stay intact
  LDA.w SprNbrOAM, X : PHA
  AND.b #$E0 : ORA.b #$04 : STA.w SprNbrOAM, X
  JSL Sprite_DrawShadow|$800000
  PLA : STA.w SprNbrOAM, X
  SEC
  RTL

.fallback
  CLC
  RTL

  ; Unflipped body halves sit at dx=-8 (left 16x16) and dx=+8 (right 16x16);
  ; H-flipped mirrors swap left/right halves around x=+8.
  .body_l_dx  : db $F8, $08, $F8, $08, $F8, $08, $F8, $08
  .body_r_dx  : db $08, $F8, $08, $F8, $08, $F8, $08, $F8
  .body_l_chr : db $E0, $E0, $E4, $E4, $E8, $E8, $EC, $EC
  .body_r_chr : db $E2, $E2, $E6, $E6, $EA, $EA, $EE, $EE

  ; Row 1 ear-tip 8x8 offsets (y=-8) for poses 0..2 (normal / H-flipped):
  ;   Walk1: r1c2 ($D2 at +8 -> flip 0), r1c3 ($D3 at +16 -> flip -8)
  ;   Walk2: r1c7 ($D7 at +16 -> flip -8), none
  ;   Sit  : r1c10 ($DA at +8 -> flip 0), none
  .ear1_dx    : db $08, $00, $10, $F8, $08, $00
  .ear1_chr   : db $D2, $D2, $D7, $D7, $DA, $DA
  .ear2_dx    : db $10, $F8, $00, $00, $00, $00
  .ear2_chr   : db $D3, $D3, $FF, $FF, $FF, $FF
}

; Sign-extends 8-bit A to 16-bit A (exit M=16). Preserves X, Y.
Cat_SignExt16:
{
  BPL .pos
    REP #$20 : ORA.w #$FF00 : RTS
.pos
  REP #$20 : AND.w #$00FF : RTS
}

; Emits an 8x8 OAM tile at Y (8 or 12), using dx=$09, dy=-8, chr=$0B, props=$08.
; Entry/Exit: M=8. Clobbers $0E/$0F. Preserves X.
Cat_EmitEar8x8:
{
  PHY
  LDA.b $09 : JSR Cat_SignExt16
  REP #$20
  CLC : ADC.b $00 : STA.b ($90), Y
  AND.w #$0100 : STA.b $0E
  INY
  LDA.b $02 : CLC : ADC.w #$FFF8 : STA.b ($90), Y
  CLC : ADC.w #$0008 : CMP.w #$0100
  SEP #$20
  BCC .y_ok
    LDA.b #$F0 : STA.b ($90), Y
.y_ok
  INY
  LDA.b $0B : STA.b ($90), Y
  INY
  LDA.b $08 : STA.b ($90), Y
  PLA
  LSR #2 : TAY
  LDA.b $0F : STA.b ($92), Y ; 8x8 (bit 1 clear) | X_msb
  RTS
}

; -----------------------------------------------------------------------------
; 4BPP Linear Assets (Bank $73)
; -----------------------------------------------------------------------------

; 8,192 bytes: 128x128 linear 4BPP (4 coats x 2,048 B: Grey, White, Brown, Orange)
Cats_GfxStart:
  incbin "Data/graphics/npcs/village_cats_4bpp.4bpp"
Cats_GfxEnd:

assert Cats_GfxEnd-Cats_GfxStart == $2000, "village_cats_4bpp.4bpp must be 8192 bytes"
assert (Cats_GfxStart>>16) == ((Cats_GfxEnd-1)>>16), "Cats GFX DMA source crossed bank"

CatsCuccos4Bpp_Bank73End:
print "CatsCuccos4Bpp Bank $73 end PC: ", pc, " (", dec(CatsCuccos4Bpp_Bank73End-CatsCuccos4Bpp_Bank73Start), " bytes)"
assert pc() <= $73D000, "CatsCuccos4Bpp exceeded Bank $73 ($73A800..$73CFFF before Dodongo chamber $73D000)"

; 2,048 bytes: 128x32 linear 4BPP (White, Gold, Yellow, Red, Brown + Chicks + Feathers)
; Placed in Bank $73 tail ($73F600..$73FDFF, strictly after D3Prison $73E000..$73F5FF)
; so King Dodongo chamber ($73D000..$73DFFF) cannot overwrite Cuccos_GfxStart.
org $73F600 ; @manifest-org-bank=$73
assert read4($73F600) == $00000000 || read4($73F600) == $FFFFFFFF, "Bank $73 Cuccos_GfxStart ($73F600) preimage is non-empty"
Cuccos_GfxStart:
  incbin "Data/graphics/npcs/village_cuccos_4bpp.4bpp"
Cuccos_GfxEnd:

assert Cuccos_GfxEnd-Cuccos_GfxStart == $0800, "village_cuccos_4bpp.4bpp must be 2048 bytes"
assert (Cuccos_GfxStart>>16) == ((Cuccos_GfxEnd-1)>>16), "Cuccos GFX DMA source crossed bank"

; Forced-Blank Indoor Cucco Preload ($73FE00..$73FFFF tail, 512 B free after Cuccos_GfxEnd).
; Called from IceBlock_OverlayVram tail ($028286 / $029BA7 / $0AEF48) while INIDISP=$80
; so Room $0108 (Chicken House) and Room $0119 (Town Hall) have Cucco_VramState == $01
; BEFORE Frame 1 of the Iris Open! Entry/Exit: any M/X, any DBR. Preserves A, X, Y, P, DBR.
Cucco_PreloadForcedBlank:
{
  PHP : REP #$30 : PHA : PHX : PHY : PHB
  PHK : PLB
  SEP #$30

  LDA.l $7E0013 : AND.b #$80 : BEQ .done
  LDA.l $7E009B : AND.b #$01 : BNE .done
  LDA.l $7E001B : BEQ .done
  JSR Cucco_IsActiveContext : BCC .done
  TAY                                    ; Y = layout mode (0 for $0108, 3 for $0119)

  LDA.b #$80 : STA.l $002115             ; VMAIN = word-inc
  LDA.b #Cuccos_GfxStart>>16 : STA.l $004304
  REP #$20
  LDA.w #$1801 : STA.l $004300           ; DMA0 -> VMDATAL
  LDA.w #Cuccos_GfxStart&$FFFF : STA.l $004302
  CPY.b #$03 : BEQ .mode3
    LDA.w #$5C00 : STA.l $002116         ; Mode 0 ($0108): 2,048 B -> $5C00..$5FFF
    LDA.w #$0800 : STA.l $004305
    BRA .kick
.mode3
  LDA.w #$5E00 : STA.l $002116           ; Mode 3 ($0119): 1,024 B -> $5E00..$5FFF
  LDA.w #$0400 : STA.l $004305
.kick
  SEP #$20
  LDA.b #$01 : STA.l $00420B

  TYA : STA.l Cucco_LayoutMode
  LDA.l $7E001B : STA.l Cucco_LastInd
  LDA.l $7E00A0 : STA.l Cucco_LastArea
  LDA.b #$01 : STA.l Cucco_VramState

.done
  REP #$30
  PLB : PLY : PLX : PLA
  PLP
  RTL
}
assert pc() <= $740000, "Cuccos_GfxStart exceeded Bank $73 tail ($73F600..$73FFFF)"
pullpc

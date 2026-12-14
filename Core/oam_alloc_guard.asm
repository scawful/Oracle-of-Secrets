; =========================================================
; Sprite OAM allocation guard (no overlapping allocations, nothing past slot 127)
;
; Vanilla SpriteDraw_AllocateOAMFromRegion ($0DBA96/.execute $0DBB0A) hands a
; full region one of eight rotating "backup" offsets ($0DBAAA). Those overlap
; whatever already owns them, and region B's ($01E4..$01F8) run past $0200
; (slot 127) for any 8+ slot request: parked Epona at the OW $23 stand wrote
; $0A00 (2026-12-08). Three rules, covering every caller (vanilla and Oracle):
;
; 0. Regions D/E/F share A's range and are only for layered rooms ($0FB3 != 0,
;    as vanilla picks them). Unsorted, a D/E/F request is served from A
;    (Kydreeok's region-E wings overlapped region A at $0120).
; 1. SpriteDraw_AllocateOAMDeferToPlayer ($06F893): the sprite already owns
;    its ($0E40&$1F)+1 slots from Sprite_TimersAndOAM. If region B/C cannot fit
;    the same count, keep those slots (same result as "Link not near") instead
;    of taking a backup that overlaps another sprite.
; 2. Region full for a direct region call ($0DBB1E): spill into region A's
;    free tail while the engine is unsorted ($0FB3 = 0; A owns $0030..$0170).
;    Only when A is full too does a backup remain, clamped to end by $0200.
; 3. SpritePrep_Soldier / _TrooperAndArcherSoldier ($41-$45) run
;    SpriteActive_Main twice on the spawn frame ($069025). Sprite_TimersAndOAM
;    sized that frame's window from the slot's previous $0E40, before
;    Sprite_LoadProperties, so the draw and shadow overran it. Re-allocate
;    with the loaded count before those draws.
;
; 4. ExecuteCachedSprites ($1DE9DA, JSL from Sprite_Main $0683B5) re-runs the
;    previous room's cached sprites ($1D00 table, $0FFA set by
;    Underworld_CacheTransSprites) after the live sprites on every submodule
;    except $00 and $0E. That is for the scroll/stair transitions, which still
;    show the old room. The warp landing (Module07_15_WarpPad, $11 = $15; the
;    D1 $3A turnstile into $09) loads the new room's tiles and sprites on top
;    of the old room; its cached sprites are not on screen, but each one still
;    allocates a window from the same region A. With the live room's sprites
;    already in A, eight cached sprites (two Puffstools at 32 B, three spores
;    at 32 B, ...) overfilled A and took backup offsets over live windows
;    (tester p6 f134961: $B1 $030+32 over $030+4). The warp landing now skips
;    the cached run and clears $0FFA, as the $0E case does.
;
; LakeSnes `oam_alloc_overlap` / `oam_alloc_overrun` tripwires
; (Scripts/QA/gauntlet_shim.c) check both rules at runtime.
; =========================================================

pushpc
org $06F893 ; @hook module=Core name=OamAlloc_DeferToPlayerFit kind=jsl target=OamAlloc_DeferToPlayerFit expected_m=8 expected_x=8 expected_exit_m=8 expected_exit_x=8 protected_size=14
  assert read4($06F893) == $06F000C0, "DeferToPlayer region pick (CPY #0 : BEQ) moved"
  assert read1($06F8A1) == $60, "DeferToPlayer .exit RTS moved"
  JSL OamAlloc_DeferToPlayerFit
  RTS

org $0DBB0A ; @hook module=Core name=OamAlloc_SortedRegionsOnly kind=jsl target=OamAlloc_SortedRegionsOnly expected_m=8 expected_exit_m=8 protected_size=5
  assert read4($0DBB0A) == $0F9C0E85, "Allocator .execute entry (STA $0E : STZ $000F) moved"
  JSL OamAlloc_SortedRegionsOnly
  NOP

org $0DBB44
OamAlloc_VanillaContinue: ; .continue: $90 = raw offset -> $90/$92 pointers

org $0DBB1E ; @hook module=Core name=OamAlloc_RegionFull kind=jsl target=OamAlloc_RegionFull expected_m=16 expected_x=8 expected_exit_m=16 expected_exit_x=8 protected_size=6
  assert read4($0DBB1E) == $0D640C84, "Allocator backup path (STY $0C : STZ $0D) moved"
  assert read2($0DBB41) == $E099, "Allocator .in_range (STA $0FE0,Y) moved"
  JSL OamAlloc_RegionFull
  BRA OamAlloc_VanillaContinue

org $06902A ; @hook module=Core name=OamAlloc_SoldierPrepWindow kind=jsl target=OamAlloc_SoldierPrepWindow expected_m=8 expected_x=8 expected_exit_m=8 expected_exit_x=8 protected_size=4
  assert read4($069025) == $644811A5 && read1($069029) == $11, "Soldier prep (LDA $11 : PHA : STZ $11) moved"
  assert read4($06902A) == $0CAA7E38, "Soldier prep (SEC : ROR $0CAA,X) moved"
  assert read4($06902E) == $20927120, "Soldier prep double SpriteActive_Main moved"
  JSL OamAlloc_SoldierPrepWindow

org $1DE9DE ; @hook module=Core name=OamAlloc_CachedSpritesWarpGuard kind=jml target=OamAlloc_CachedSpritesWarpGuard expected_m=8 expected_x=8 protected_size=4
  assert read4($1DE9DE) == $1AF011A5, "ExecuteCachedSprites (LDA $11 : BEQ .exit) moved"
  assert read2($1DE9E2) == $0EC9 && read4($1DE9FC) == $6B0FFA9C, "ExecuteCachedSprites .exit / CMP #$0E moved"
  JML OamAlloc_CachedSpritesWarpGuard
pullpc

; In: M=8 X=8 (Sprite_Main), JML from $1DE9DE. Replaces LDA.b $11 : BEQ .exit.
; Out: continues at CMP.b #$0E (A = $11), or at .exit (STZ.w $0FFA : RTL) for
; submodule $00 and the warp landing $15.
OamAlloc_CachedSpritesWarpGuard:
{
  LDA.b $11 : BEQ .exit
  CMP.b #$15 : BEQ .exit
  JML $1DE9E2 ; CMP.b #$0E : BEQ .exit
  .exit
  JML $1DE9FC ; STZ.w $0FFA : RTL
}

; In: M=8, any X width, A = bytes, Y = region*2, DBR=$0D. Replaces STA $0E : STZ $0F.
; D/E/F ($0030/$0120/$0140) are layered-room regions that share region A's
; range; vanilla only picks them while $0FB3 != 0. Unsorted, serve them from A.
OamAlloc_SortedRegionsOnly:
{
  STA.b $0E : STZ.b $0F
  TYA : CMP.b #$06 : BCC .done
  LDA.l $7E0FB3 : BNE .done
    PHP : SEP #$10 : LDY.b #$00 : PLP ; Y = 0 in either index width
  .done
  RTL
}

; In: M=8 X=8, A = bytes, Y = 0 -> region B (below Link), else C; X = sprite.
OamAlloc_DeferToPlayerFit:
{
  PHA
  REP #$20
  AND.w #$00FF
  CPY.b #$00 : BNE .region_c
    CLC : ADC.l $7E0FE2 : CMP.w #$0201 ; vanilla in-range test: end < limit
    BRA .test
  .region_c
    CLC : ADC.l $7E0FE4 : CMP.w #$0031
  .test
  SEP #$20
  PLA
  BCS .keep
  CPY.b #$00 : BNE +
    JML OAM_AllocateFromRegionB
  +
  JML OAM_AllocateFromRegionC
  .keep
  RTL
}

; In: M=16, DBR=$0D, Y = region*2, $0E = bytes. Out: $90 = raw OAM offset.
; Clobbers $0C (vanilla clobbers $0C..$0F here too).
OamAlloc_RegionFull:
{
  TYA : BEQ .backup ; region A itself is full
  LDA.w $0FB3 : AND.w #$00FF : BNE .backup ; sorted mode: A's range is D/F's
  LDA.w $0FE0 : STA.b $90
  CLC : ADC.b $0E : CMP.w #$0171 : BCS .backup
    STA.w $0FE0
    RTL
  .backup
  PHX
  TYA : ASL #3 : STA.b $0C
  LDA.w $0FEC,Y : INC : STA.w $0FEC,Y : DEC
  AND.w #$0007 : ASL : CLC : ADC.b $0C : TAX
  LDA.l $0DBAAA,X : STA.b $90 ; vanilla .backup_offset
  LDA.w #$0200 : SEC : SBC.b $0E ; last start that still ends by slot 127
  CMP.b $90 : BCS +
    STA.b $90
  +
  PLX
  RTL
}

; In: M=8 X=8, DBR=$06, X = sprite (spawn frame, $0E40 just loaded).
; Replaces SEC : ROR.w $0CAA,X. Allocates exactly as Sprite_TimersAndOAM
; ($0683F5) does; the stale-count window from earlier this frame stays unused.
; Out: $90/$92 = the new window; A, Y clobbered (the prep reloads both).
OamAlloc_SoldierPrepWindow:
{
  SEC : ROR.w $0CAA, X
  LDA.w $0E40, X : AND.b #$1F : INC A : ASL #2
  LDY.w $0FB3 : BEQ .region_a
    LDY.w $0F20, X : BEQ .region_d
      JML OAM_AllocateFromRegionF
    .region_d
    JML OAM_AllocateFromRegionD
  .region_a
  JML OAM_AllocateFromRegionA
}

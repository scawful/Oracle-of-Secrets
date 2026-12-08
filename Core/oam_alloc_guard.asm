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
pullpc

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

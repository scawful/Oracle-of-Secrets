; =========================================================
; Test-only RNG seed pin (!ENABLE_RNG_PIN, default 0).
;
; Vanilla GetRandomInt ($0DBA71) mixes the PPU H-counter (OPHCT, $213C) into
; the seed at $7E0FA1. The H-counter depends on exact CPU cycle timing, so any
; code change that shifts cycles (e.g. +44 cycles per NMI) changes every later
; random draw and desyncs recorded controller tapes before they reach a
; dungeon (handoffs/route_gate_segments_2026-12-05/).
;
; With the pin on, the H-counter read becomes a read of the seed itself:
;   new = old + old + $1A + carry
; which depends only on game state, so tapes stay in sync across builds and
; cold-boot resumes replay identically. Replay/QA builds only: shipping and
; tester builds keep the flag at 0 (zero byte change). This is a permanent
; test flag, not a WIP flag, so the "delete WIP flags at ship" rule does not
; apply to it.
; =========================================================

if !ENABLE_RNG_PIN == 1
pushpc
org $0DBA74 ; @hook module=Core name=RngPin_GetRandomInt kind=patch note=replace_LDA_OPHCT_with_LDA_seed
  assert read3($0DBA74) == $213CAD, "GetRandomInt H-counter read (LDA.w $213C) moved"
  assert read3($0DBA79) == $0FA16D, "GetRandomInt seed ADC.w $0FA1 moved"
  LDA.w $0FA1 ; same size/addressing as LDA.w $213C; width-agnostic
pullpc
endif

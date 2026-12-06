; =============================================================================
; Items/korl_unlock.asm — Canonical King of Red Lions unlock writers
; =============================================================================
; Persistent SRAM: KORL_Unlocked ($7EF439) bit 0 (!KORL_Flag_Unlocked = $01).
; Callers must JSL these routines instead of scattering raw ORA/STA against
; $7EF439. Masks/korl_mount.asm still owns the KORL_Unlocked label.
;
; Call site (canonical story unlock, ruling 2026-12-06):
;   - Dungeons/d7_cove_ship.asm    Farore Lyra Ship meeting -> KORL_GrantUnlock
;
; Flippers alone let Link swim without unlocking King of Red Lions.
;
; Bank: Items free space in Bank $2B (via Items/all_items.asm).
; =============================================================================

; Masks/korl_mount.asm owns the KORL_Unlocked label when assembled in
; Oracle_main (Masks before Items). Asar label equates cannot be gated with
; defined(), so this module always writes the canonical SRAM byte directly.
; !KORL_Flag_Unlocked may already be set by Masks; keep a local fallback.
if not(defined("KORL_Flag_Unlocked"))
  !KORL_Flag_Unlocked = $01
endif
!KORL_Unlocked_Sram = $7EF439

; Permanent in-game unlock. Any M/X; preserves A/X/Y and P (except the
; PHP/PLP window). Idempotent: ORA bit 0, never clears other bits.
KORL_GrantUnlock:
{
  PHP
  SEP #$30
  PHA
  LDA.l !KORL_Unlocked_Sram
  ORA.b #!KORL_Flag_Unlocked
  STA.l !KORL_Unlocked_Sram
  PLA
  PLP
  RTL
}

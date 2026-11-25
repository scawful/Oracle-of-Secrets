; =============================================================================
; Sprites/Objects/korl_sea_dock.asm — Lyra Sea dock map helpers (KORL)
; =============================================================================
; Thin long-callable predicates for King of Red Lions docked-boat behavior on
; Sea / Special Overworld maps ($A0-$BF). The visible moored hull itself is
; owned by Masks/korl_mount.asm (KORL_InitDockedMoored / KORL_FrameEndDockedOam);
; this module only answers "is this a Sea map where docked KORL should stay
; visible?" so QA and future sea-object call sites share one range check.
;
; Bank: Sprites (via Sprites/all_sprites.asm). Bank-neutral; outward RTL.
; =============================================================================

; Entry: A = overworld area ($8A). Any M/X.
; Exit:  C=1 if area is in the Lyra Sea / Special OW Sea band [$A0, $C0).
;        Preserves A/X/Y.
KORL_IsSeaDockMap:
{
  PHP
  SEP #$30
  PHA
  CMP.b #$A0
  BCC .no
  CMP.b #$C0
  BCS .no
    PLA
    PLP
    SEC
    RTL
  .no
  PLA
  PLP
  CLC
  RTL
}

; Entry: none. Reads $8A. Any M/X.
; Exit:  C=1 if current area is a Sea dock map [$A0, $C0). Preserves A/X/Y.
KORL_CurrentIsSeaDockMap:
{
  PHP
  SEP #$30
  PHA
  LDA.b $8A
  CMP.b #$A0
  BCC .no
  CMP.b #$C0
  BCS .no
    PLA
    PLP
    SEC
    RTL
  .no
  PLA
  PLP
  CLC
  RTL
}

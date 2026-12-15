; =============================================================================
; Captain Phantom ($B9, D3 Room $0029) -- Variant A (Spectral Phantom Commander)
; 15-Color OBJ0 BGR555 Palette (32 B, C0=$0000 transparent, C1..C15 = 30 B)
;
; Hardware Contract (CastleFull_Nmi / CastleFull_OrWindTribe_Nmi):
;   - While in Room $0029, CastleFull_Nmi uploads CaptainPhantom_Colors+2 (30 B)
;     to CGRAM $81 (OBJ0 indices 1..15) instead of CastleFull_Colors+2.
;   - On room exit or boss inactive, CastleFull_OrWindTribe_Nmi .release runs
;     the existing 30 B DMA from $7E:C602 -> $2121=$81, restoring Room $29's
;     original OBJ0 palette cleanly with ZERO leak to $70/$71 or other rooms.
; =============================================================================

CaptainPhantom_Colors:
  ; C0..C7:  trans, outline, void, cloak-dk, cloak-mid, cloak-hi, plate-mid, plate-hi
  dw $0000, $0821, $1442, $2CA4, $4927, $61CD, $592B, $7654
  ; C8..C15: white, teal-dk, cyan-mid, ice-cyan, blade-dk, blade-mid, blade-hi, lightning
  dw $7FFF, $41C2, $6305, $7BEF, $4DC6, $7350, $7FFB, $7FFC
assert pc()-CaptainPhantom_Colors == 32

; =========================================================
; Twin Cloud Mantas: defines + precomputed pose, geometry, orbit & deck tables (Bank $2E)
; Included from Sprites/Bosses/d8_boss.asm in the $2EB800 core slot; read with .w under DBR=$2E.
; =========================================================

; d8_gyorg_obj.4bpp (MC Gyorg hybrid, 128x128) cell map:
;   Gale Manta poses: 32x48 left halves H-mirrored to 64x48 (bank pose is a full 24x45 side view).
;   Pose ids index Manta_PoseFirst/Manta_PoseCount below.
!MPose_Hover      = $00 ; Blue Male Gyorg front hover (half at chr $00)
!MPose_Spread     = $01 ; wings spread (half at chr $04)
!MPose_Bank       = $02 ; banking side view (full at chr $08)
!MPose_Under      = $03 ; silver underbelly, flipped over (half at chr $0C)
; Green Mini Gyorgs: 24x24 poses at chr $60/$63/$66 (3 tile columns each, rows 6-8); see Manta_DrawMinisAndCharge.
; MC orbs (16x16, bleed-free): $69 Gale shot (SP-3), $6B Mother shot (SP-6), $6D small charge flicker.

!MTile_PuffA      = $A0
!MTile_PuffB      = $A2
!MTile_PuffPull   = $A4
!MTile_OrbA       = $A6
!MTile_OrbRefl    = $A8
!MTile_WingDraft  = $AA
!MTile_TailSpine  = $AC
!MTile_Debris     = $AE
!MTile_SancTL     = $C0
!MTile_SancTC     = $C2
!MTile_SancBL     = $C4
!MTile_SancBC     = $C6
!MTile_SancSL     = $CA
!MTile_SancSC     = $CC
!MTile_Blast      = $C8
!MTile_MiniA      = $60
!MTile_OrbGale    = $69
!MTile_OrbSolar   = $6B
!MTile_OrbCharge  = $6D
!MTile_StrikeBolt   = $89 ; storm strike bolt segment (16x16, stacks)
!MTile_StrikeFlash  = $8B ; storm strike ground flash
!MTile_StrikeRing   = $8D ; storm strike tell ring
!MTile_StrikeCorner = $8F ; storm strike tell corner bracket (8x8)
!MTile_ShieldSpark  = $9F ; Mirror Shield glint (8x8)

!MProp_Solar      = $2D ; OAM pal 6 (SP-6) | NT1 | prio 2
!MProp_Gale       = $27 ; OAM pal 3 (SP-3) | NT1 | prio 2
!MProp_MiniViolet = $21 ; odd Mini Gyorgs: OAM pal 0 (SP-0, D8Boss_MiniVioletPal) | NT1 | prio 2 (keeps SP-4 vanilla for Link shadow + Gust Jar)
!MProp_Flash      = $27 ; white flash: OAM pal 3 (SP-3 white/ice) | NT1 | prio 2 (SP-5 is the room's vanilla row: green/red)
!MProp_Draft      = $27 ; OAM pal 3 (SP-3) | NT1 | prio 2
!MProp_Strike     = $27 ; storm strike + shield glint: SP-3 (white/ice cyan) | NT1 | prio 2
!MProp_SancLeft   = $1D ; behind Link prio 1 | SP-6 NT1
!MProp_SancRight  = $5D
!MProp_CloudL     = $17 ; Sanctuary cloud: SP-3 (gale) NT1, behind Link prio 1
!MProp_CloudR     = $57

; =========================================================

; Gale Manta 1 pose pieces (16x16 OAM cells, center-relative). Blank top-left cells of
; the hover/spread/under halves are skipped, so a pose costs <= 10 of the 28 OAM slots.
Manta_PoseFirst:    db   0,  10,  20,  26
Manta_PoseCount:    db  10,  10,   6,  10

Manta_PieceDX:
  db  -16,    0,  -32,  -16,    0,   16,  -32,  -16,    0,   16 ; Hover
  db  -16,    0,  -32,  -16,    0,   16,  -32,  -16,    0,   16 ; Spread
  db  -12,    4,  -12,    4,  -12,    4 ; Bank
  db  -16,    0,  -32,  -16,    0,   16,  -32,  -16,    0,   16 ; Under
Manta_PieceDY:
  db  -24,  -24,   -8,   -8,   -8,   -8,    8,    8,    8,    8 ; Hover
  db  -24,  -24,   -8,   -8,   -8,   -8,    8,    8,    8,    8 ; Spread
  db  -24,  -24,   -8,   -8,    8,    8 ; Bank
  db  -24,  -24,   -8,   -8,   -8,   -8,    8,    8,    8,    8 ; Under
Manta_PieceChr:
  db $02, $02, $20, $22, $22, $20, $40, $42, $42, $40 ; Hover
  db $06, $06, $24, $26, $26, $24, $44, $46, $46, $44 ; Spread
  db $08, $0A, $28, $2A, $48, $4A ; Bank
  db $0E, $0E, $2C, $2E, $2E, $2C, $4C, $4E, $4E, $4C ; Under
Manta_PieceFlip:
  db $00, $40, $00, $00, $40, $40, $00, $00, $40, $40 ; Hover
  db $00, $40, $00, $00, $40, $40, $00, $00, $40, $40 ; Spread
  db $00, $00, $00, $00, $00, $00 ; Bank
  db $00, $40, $00, $00, $40, $40, $00, $00, $40, $40 ; Under

Manta_SancDX:       db -24,  -8,   8,  24
                    db -24,  -8,   8,  24
                    db -24,  -8,   8,  24
Manta_SancDY:       db   4,   4,   4,   4
                    db  20,  20,  20,  20
                    db  36,  36,  36,  36
Manta_SancChr:      db !MTile_SancTL, !MTile_SancTC, !MTile_SancTC, !MTile_SancTL
                    db !MTile_SancSL, !MTile_SancSC, !MTile_SancSC, !MTile_SancSL
                    db !MTile_SancBL, !MTile_SancBC, !MTile_SancBC, !MTile_SancBL
Manta_SancProps:    db !MProp_CloudL, !MProp_CloudL, !MProp_CloudR, !MProp_CloudR
                    db !MProp_CloudL, !MProp_CloudL, !MProp_CloudR, !MProp_CloudR
                    db !MProp_CloudL, !MProp_CloudL, !MProp_CloudR, !MProp_CloudR

Manta_DeckLocalX:   dw $0054, $0080, $00AC
Manta_DeckLocalY:   dw $008E, $005C, $008E

Manta_SwordOffX:    dw   0,   0, -18,  18
Manta_SwordOffY:    dw -18,  20,   0,   0

Manta_BitMask:      db $01, $02, $04
Manta_PuffPhaseOff: db   0,  85, 170,  42, 127, 212

Manta_OrbitDX:
  db   0,  10,  20,  30,  40,  49,  58,  66,  74,  80,  86,  92,  96,  99, 102, 103
  db 104, 103, 102,  99,  96,  92,  86,  80,  74,  66,  58,  49,  40,  30,  20,  10
  db   0, -10, -20, -30, -40, -49, -58, -66, -74, -80, -86, -92, -96, -99,-102,-103
  db -104,-103,-102, -99, -96, -92, -86, -80, -74, -66, -58, -49, -40, -30, -20, -10

Manta_OrbitDY:
  db  56,  56,  55,  54,  52,  49,  47,  43,  40,  36,  31,  26,  21,  16,  11,   5
  db   0,  -5, -11, -16, -21, -26, -31, -36, -40, -43, -47, -49, -52, -54, -55, -56
  db -56, -56, -55, -54, -52, -49, -47, -43, -40, -36, -31, -26, -21, -16, -11,  -5
  db   0,   5,  11,  16,  21,  26,  31,  36,  40,  43,  47,  49,  52,  54,  55,  56

Manta_PuffOrbitX:
  db   0,   3,   6,   9,  11,  14,  17,  19,  21,  23,  25,  26,  28,  29,  29,  30
  db  30,  30,  29,  29,  28,  26,  25,  23,  21,  19,  17,  14,  11,   9,   6,   3
  db   0,  -3,  -6,  -9, -11, -14, -17, -19, -21, -23, -25, -26, -28, -29, -29, -30
  db -30, -30, -29, -29, -28, -26, -25, -23, -21, -19, -17, -14, -11,  -9,  -6,  -3

Manta_PuffOrbitY:
  db  22,  22,  22,  21,  20,  19,  18,  17,  16,  14,  12,  10,   8,   6,   4,   2
  db   0,  -2,  -4,  -6,  -8, -10, -12, -14, -16, -17, -18, -19, -20, -21, -22, -22
  db -22, -22, -22, -21, -20, -19, -18, -17, -16, -14, -12, -10,  -8,  -6,  -4,  -2
  db   0,   2,   4,   6,   8,  10,  12,  14,  16,  17,  18,  19,  20,  21,  22,  22

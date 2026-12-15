; =============================================================================
; Captain Phantom ($B9, Room $0029) -- Production CastleFull Boss Pose Tables
; Bank $79 (FastROM mirror $F9; 6,225 B free -> uses ~2,450 B total incl code).
;
; ZERO edits to CastleFull_Art0..13, CastleFull_Colors, or CastleFull_Count[0..13]:
;   - Keeps Kalyxo Castle $70/$71 Darknuts & Tests/test_castle_darknut_pack.py 100% GREEN.
;   - Shares CastleFull_Art0..13 (0 B duplicated base art!) + overlays 16x16 Spectral Plume
;     uploaded once to Slot 1 VRAM $5400/$5500 (CHR $40=Front, $42=Side; 256 B = 1 VBlank).
;   - Adds 2 Boss-Exclusive Charged Lightning Guard Tell poses (Pose 14 South, Pose 15 Side)
;     with Spectral Plume baked directly into their <=7 OAM tiles (896 B each, exact CastleFull
;     2x14-tile row stride compatible with all 3 rotating DMA windows $5A00/$5C00/$5E00).
;
; Room $0029 Spriteset & Contract:
;   - Room $0029 uses spriteset 0x21 (table $61: slots [$46, $49, $1C, $52]).
;   - Slot 3 raw ID == $52 (global $C5) and $0AA3 == $61 (identical to Castle Room $71!).
;   - Extend CastleDarknut_IsRoom: accept ROOM==$0029 when $0AA3==$61 and $7EC2FF==$52.
;   - Update Data/qa/sprite_requirements.json 0xB9 Room 0x0029 override: exempt:true +
;     dynamic_vram vram_slots:[1,2,3] (matching 0x1D Darknut_ShrinePower pattern).
;   - Bump !NbrTiles in captain_phantom.asm from 07 -> 08 (max 8 OAM + 1 shadow = 9 slots;
;     Room $29 is a 1-sprite solo boss chamber).
; =============================================================================

incsrc "Data/graphics/enemies/captain_phantom/captain_phantom_pal.asm"

; --- Semantic Pose Map: index = (SprMiscA * 4) + (SprMiscC & 3) [0=E,1=W,2=S,3=N] ---
; Bit 7 = H-flip ($80), Bits 3..0 = Pose ID (0..13 shared CastleFull, 14..15 Captain Guard).
CaptainPhantom_PoseMap:
  db $81, $01, $00, $02 ; Stalk (0): E, W, S, N
  db $8F, $0F, $0E, $0E ; Windup (1): E, W, S, N
  db $89, $09, $06, $05 ; Dash (2): E, W, S, N
  db $8C, $0C, $0D, $0B ; Recover (3): E, W, S, N
  db $8A, $0A, $0A, $0B ; Stagger (4): E, W, S, N
  db $8F, $0F, $0E, $02 ; Phase (5): E, W, S, N

; --- Spectral Plume Overlay Table for Shared Poses 0..13 (Poses 14..15 have plume baked in) ---
; Uploaded once on room entry: 128 B -> $5400 (CHR $40..$43), 128 B -> $5500 (CHR $50..$53).
; Plume OAM is emitted FIRST (OAM slot 0) using 16x16 size ($02) and same prop byte ($08) as body.
CaptainPhantom_PlumeChr: ; $40=Front Plume, $42=Side Plume, $00=None (baked into Pose 14/15)
  db $40, $42, $40, $40, $42, $40, $40, $40, $42, $42, $42, $40, $42, $40, $00, $00
CaptainPhantom_PlumeDX: ; signed 16-bit X offset from SprX (unflipped)
  dw 3, 0, 2, 3, 0, 2, 1, 3
  dw 3, -2, -1, 2, -4, 3, 0, 0
CaptainPhantom_PlumeFlipDX: ; signed 16-bit X offset from SprX (H-flipped: dx + fdx + 16 == 16)
  dw -3, 0, -2, -3, 0, -2, -1, -3
  dw -3, 2, 1, -2, 4, -3, 0, 0
CaptainPhantom_PlumeDY: ; signed 16-bit Y offset from SprY
  dw -28, -30, -30, -28, -29, -30, -45, -30
  dw -27, -24, -31, -31, -26, -27, 0, 0

; --- Boss-Exclusive Charged Guard Tell Metadata (Pose 14=South, Pose 15=Side W/E) ---
; Identical 8-entry stride to CastleFull_* (keep CastleFull_Count/DX/DY/Size/Chr0..2[0..13] untouched
; OR index into these 2 rows whenever pose >= 14!).
CaptainPhantom_ExtraCount:
  db 28, 28 ; Pose 14 (7 OAM), Pose 15 (7 OAM)
CaptainPhantom_ExtraDX:
  dw -13, -13, 3, 19, -13, 3, 19, -13 ; Pose 14 South Guard
  dw -12, 4, -12, 4, -3, 4, 20, -12 ; Pose 15 Side Guard (W)
CaptainPhantom_ExtraFlipDX:
  dw 13, 13, -3, -11, 13, -3, -11, 13 ; Pose 14 Flip
  dw 12, -4, 12, -4, 11, -4, -12, 12 ; Pose 15 Side Guard (E)
CaptainPhantom_ExtraDY:
  dw -33, -17, -17, -8, -1, -1, -1, -33 ; Pose 14
  dw -28, -28, -12, -12, 4, 4, 5, -28 ; Pose 15
CaptainPhantom_ExtraSize:
  db 2, 2, 2, 0, 2, 2, 0, 0 ; Pose 14 (2=16x16, 0=8x8)
  db 2, 2, 2, 2, 0, 2, 0, 0 ; Pose 15
CaptainPhantom_ExtraChr0:
  db $A0, $A4, $A6, $A8, $AA, $AC, $AE, $00
  db $A0, $A4, $A6, $A8, $AA, $AC, $AE, $00
CaptainPhantom_ExtraChr1:
  db $C0, $C2, $C4, $C6, $C8, $CA, $CC, $00
  db $C0, $C2, $C4, $C6, $C8, $CA, $CC, $00
CaptainPhantom_ExtraChr2:
  db $E0, $E2, $E6, $E8, $EA, $EC, $EE, $00
  db $E0, $E2, $E6, $E8, $EA, $EC, $EE, $00
CaptainPhantom_ExtraSource:
  dw CaptainPhantom_Art14&$FFFF, CaptainPhantom_Art15&$FFFF

; --- Production 4BPP Binary Payloads (all inside Bank $79 / FastROM $F9) ---
CaptainPhantom_PlumeGfx: ; 256 B: $00..$7F -> VRAM $5400, $80..$FF -> VRAM $5500
  incbin "Data/graphics/enemies/captain_phantom/captain_phantom_plume.bin"
assert pc()-CaptainPhantom_PlumeGfx == $0100

CaptainPhantom_Art14: ; 896 B ($0380): South Charged Lightning Guard Tell (plume baked in)
  incbin "Data/graphics/enemies/captain_phantom/captain_phantom_extra_poses.bin":$0000..$0380
assert pc()-CaptainPhantom_Art14 == $0380

CaptainPhantom_Art15: ; 896 B ($0380): Side Charged Lightning Guard Tell (W; H-flip E, plume baked in)
  incbin "Data/graphics/enemies/captain_phantom/captain_phantom_extra_poses.bin":$0380..$0700
assert pc()-CaptainPhantom_Art15 == $0380

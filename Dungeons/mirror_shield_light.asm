; =============================================================================
; Mirror Shield Light-Beam & SNES Color-Math Engine (MECH-07, Bank $70)
; =============================================================================
; Implements the verified 3-Case S-PPU2 Color-Math Matrix for D8 Tower of the
; Triforce ($0090-$0092) and future multi-tier / open-sky light puzzles:
;   - Case 1 (Single-Tier Enclosed/Open Skylight Rooms, e.g. D8 $0090-$0092):
;       TM=$16, TS=$01, CGWSEL=$02, CGADSUB=$22 (Backdrop | BG2 Add; OBJ bit4=0,
;       BG3 HUD bit2=0), COLDATA=$0000. Skylight shafts & floor sun-pools live
;       in BG1 ($7E4000 / VRAM $1000-$1FFF) using verified-free Slot-4 $EB
;       locals $32..$37, $39..$3B, $3D (VRAM $3320..$33DF) and BG Pal 7 LOW
;       C4..C6 = CGRAM $74..$76 (WRAM $7EC3E8..$7EC3ED / $7EC5E8..$7EC5ED).
;   - Case 2 (Dual-Tier Enclosed Rooms, TM=$17, TS=$00):
;       Window-1 HDMA Ch4 ($10) at $7ED300..$7ED3FF using HDMA Transfer Mode 1
;       ($01 -> $2126/$2127 WH0/WH1) with explicit run-length spans + $00
;       terminator, guarded per-frame by Lens_Active==0 && $0458==0 && ($9B&$80)==0.
;   - Case 3 (Dual-Tier Open-Sky Rooms, e.g. $0093-$0096/$00A0/$00A6/$00A7/$00B0):
;       Preserves CGWSEL=$02, CGADSUB=$20 cleanly (zero cloud bleed); supports
;       OAM Sun-Crystal emitters & viewport-clipped OAM reflected beams.
;
; Resides in verified-free Bank $70:C000..$70:EFFF (0 B Bank $2B/$2C delta).
; High LoROM bank (>= $40) does NOT mirror low WRAM or PPU/DMA hardware regs:
;   - Every entry saves/restores caller DBR, uses DBR=$7E for .w low-WRAM,
;     24-bit .l for PPU/DMA regs ($002115/$004300..$004344/$00420B), and 24-bit
;     .l for all Bank $70 tables and high WRAM/SRAM.
; =============================================================================

!MIRROR_SHIELD_LIGHT_DEFINED = 1

if not(defined("MIRROR_SHIELD_LIGHT_WRAM_DEFINED"))
  !MIRROR_SHIELD_LIGHT_WRAM_DEFINED = 1
  ; Exclusive 24-byte volatile runtime slice strictly after RocsCape_MantleUploadedTag ($7ECFCA)
  ; and strictly below Lens_HdmaTable ($7ED000). Zero touch to $7F5F82..$7F5FC1.
  MirrorLight_WramStart   = $7ECFCB
  MirrorLight_Magic       = $7ECFCB ; 2B: $4D4C ("ML") cold-init sentinel
  MirrorLight_RoomLo      = $7ECFCD ; 1B: cached room low byte ($A0)
  MirrorLight_RoomHi      = $7ECFCE ; 1B: cached room high byte ($A1)
  MirrorLight_Mode        = $7ECFCF ; 1B: 0=off, 1=Case1(BG1 $22), 2=Case2(Win1 HDMA4), 3=Case3(OAM Sky)
  MirrorLight_Active      = $7ECFD0 ; 1B: 0=off, 1=Mirror Shield catching & reflecting light
  MirrorLight_Dir         = $7ECFD1 ; 1B: beam direction (0=N, 2=S, 4=W, 6=E)
  MirrorLight_LenPx       = $7ECFD2 ; 1B: raycast length in pixels (0..240)
  MirrorLight_EndXLo      = $7ECFD3 ; 2B: beam impact room-local X
  MirrorLight_EndXHi      = $7ECFD4
  MirrorLight_EndYLo      = $7ECFD5 ; 2B: beam impact room-local Y
  MirrorLight_EndYHi      = $7ECFD6
  MirrorLight_HitKind     = $7ECFD7 ; 1B: 0=none, 1=wall, 2=receptor
  MirrorLight_Charge      = $7ECFD8 ; 1B: receptor charge frames (0..24)
  MirrorLight_SolvedMask  = $7ECFD9 ; 1B: bit0=$90, bit1=$91, bit2=$92 solved latch
  MirrorLight_NmiStage    = $7ECFDA ; 1B: 0=idle, 1=tiles, 2..5=clear BG1 VRAM, 6=stamp shaft, $80=live
  MirrorLight_PalLoaded   = $7ECFDB ; 1B: 1 when BG Pal 7 LOW C4..C6 synced
  MirrorLight_HdmaActive  = $7ECFDC ; 1B: 1 while Case-2 HDMA Ch4 ($10) is armed
  MirrorLight_RoomIdx     = $7ECFDD ; 1B: matched MirrorLight_RoomTable index ($FF=none)
  MirrorLight_OriginXLo   = $7ECFDE ; 2B: beam origin room-local X (Link shield)
  MirrorLight_OriginXHi   = $7ECFDF
  MirrorLight_OriginYLo   = $7ECFE0 ; 2B: beam origin room-local Y (Link shield)
  MirrorLight_OriginYHi   = $7ECFE1
  MirrorLight_Flags       = $7ECFE2 ; 1B: bit0=shutter open pending/done, bit1=mode2 test
  MirrorLight_WramEnd     = $7ECFE3
  assert MirrorLight_WramEnd <= $7ED000, "MirrorLight WRAM overlapped Lens_HdmaTable ($7ED000)"

  ; Mode-2 Window-1 HDMA Ch4 direct table ($7ED300..$7ED3FF, 256 B) strictly past
  ; Antigravity-Minish MinishReturn_Ctx ($7ED200..$7ED20F) and below TimeState ($7EE000).
  MirrorLight_HdmaTable    = $7ED300
  MirrorLight_HdmaTableEnd = $7ED400
  assert MirrorLight_HdmaTable >= $7ED300 && MirrorLight_HdmaTableEnd <= $7EE000
endif

!MirrorLight_MagicWord  = $4D4C ; "ML"
!MirrorLight_ChargeMax  = 24    ; 24 frames sustained light to solve receptor
!MirrorLight_OamAllocA  = $0DBA80 ; vanilla OAM_AllocateFromRegionA (limit $0171, 80+ slots)

; BG Pal 7 LOW C4..C6 (CGRAM $74..$76, WRAM $7EC3E8..$7EC3ED / $7EC5E8..$7EC5ED)
; Tuned additive warm-gold ramp so BG2 marble veins/cracks shine through cleanly.
!MirrorLight_Col4       = $08E6 ; soft warm ambient sun-haze (R=6,  G=7,  B=2)
!MirrorLight_Col5       = $158D ; golden sunlight shaft body (R=13, G=12, B=5)
!MirrorLight_Col6       = $2675 ; luminous solar core glow   (R=21, G=19, B=9)

pushpc
org $70C000 ; @manifest-org-bank=$70

MirrorLight_Bank70Start:

; =============================================================================
; 1. ROOM CONFIGURATION TABLE (16 BYTES PER ENTRY, TERMINATED BY $FFFF)
; =============================================================================
; Offset +0..+1: dw room_id
; Offset +2:     db mode (1=Case1 BG1 add $22, 2=Case2 Win1 HDMA4, 3=Case3 Sky OAM)
; Offset +3:     db solved_bit (bitmask in MirrorLight_SolvedMask)
; Offset +4:     db shaft_tx (top-left Tile8 X of 10x12 BG1 diagonal shaft stamp)
; Offset +5:     db shaft_ty (top-left Tile8 Y of 10x12 BG1 diagonal shaft stamp)
; Offset +6..+7: dw receptor_x (room-local pixel X of Sun Receptor center, 0..511)
; Offset +8..+9: dw receptor_y (room-local pixel Y of Sun Receptor center, 0..511)
; Offset +10..11: dw pool_xmin (room-local catchable sun-pool X min)
; Offset +12..13: dw pool_xmax (room-local catchable sun-pool X max)
; Offset +14:    db pool_ymin_div2 (room-local Y min >> 1)
; Offset +15:    db pool_ymax_div2 (room-local Y max >> 1)
MirrorLight_RoomTable:
  ; Entry 0: D8 $0090 1F Entrance Foyer (SE quadrant)
  ;   12x12 shaft stamps tx=39..50, ty=38..49 -> Floor Pool tx=45..48, ty=46..49 (x=$168..$187, y=$170..$18F)
  ;   Sun Receptor straight East at tx=54, ty=47 -> room (432, 376) = ($01B0, $0178)
  dw $0090 : db $01, $01, 39, 38 : dw $01B0, $0178, $0164, $018C : db ($016C>>1), ($0194>>1)

  ; Entry 1: D8 $0091 1F Shutter Hall (SE quadrant, real East 0x18 Shutter at tx=58,ty=47!)
  ;   12x12 shaft stamps tx=39..50, ty=38..49 -> Floor Pool tx=45..48, ty=46..49
  ;   Sun Receptor straight East at tx=54, ty=47 -> room (432, 376) = ($01B0, $0178)
  dw $0091 : db $01, $02, 39, 38 : dw $01B0, $0178, $0164, $018C : db ($016C>>1), ($0194>>1)

  ; Entry 2: D8 $0092 1F Mirror Shield Big Chest Chamber (NE quadrant, clear corridor below dais torches)
  ;   12x12 shaft stamps tx=40..51, ty=14..25 -> Floor Pool tx=46..49, ty=22..25 (x=$170..$18F, y=$0B0..$0CF)
  ;   Sun Receptor straight West at tx=39, ty=23 -> room (312, 184) = ($0138, $00B8), clearing lower-left torch!
  dw $0092 : db $01, $04, 40, 14 : dw $0138, $00B8, $016C, $0194 : db ($00AC>>1), ($00D4>>1)

  ; Entry 3: D8 $0093 B1 Fractured Spire — First Open-Sky Room (Case 3: preserves CGADSUB=$20 & Hera parallax!)
  ;   OAM Radiant Sun-Crystal Emitter at NW Sun-Altar Dais mosaic (29,17) -> center ($00F4, $0098)
  ;   Catchable sun-pool: x=$00E0..$0108 (center $00F4), y=$0084..$00AC (center $0098)
  ;   Fires EAST across 8-Tile8 open-sky chasm into NE Spire Carved Sun-Emblem Receptor ($0164, $0098) -> opens East Shutter!
  dw $0093 : db $03, $08,  0,  0 : dw $0164, $0098, $00E0, $0108 : db ($0084>>1), ($00AC>>1)

  dw $FFFF

; 12x12 BG1 Tilemap Stamp (144 words = 288 B, Pal 7 LOW = $1C00 | char)
; Smooth 45-degree diagonal golden sunlight shaft (rows 2..7, exact +1 col/row)
; pouring seamlessly into a rounded 4x4 luminous floor sun-pool at cols 6..9, rows 8..11!
; Uses ONLY verified-free Slot-4 $EB locals $32..$37, $39..$3B, $3D
; (0 overlap with SLOT4_USED_LOCALS or SkyRoom_Clouds).
!ML_B  = $01E9 ; blank transparent BG1 cell
!ML_DL = $1D32 ; 45-deg left diagonal feather edge
!ML_B1 = $1D33 ; 45-deg left-inner shaft body
!ML_CR = $1D34 ; 45-deg bright solar core
!ML_B2 = $1D35 ; 45-deg right-inner shaft body
!ML_DR = $1D3B ; 45-deg right diagonal feather edge
!ML_MT = $1D3D ; 45-deg left-inner shaft with sunlit dust motes
!ML_SW = $9D36 ; floor sun-pool SW rounded corner (V-flip)
!ML_SE = $DD36 ; floor sun-pool SE rounded corner (HV-flip)
!ML_TS = $9D37 ; floor sun-pool South rounded edge (V-flip)
!ML_LW = $1D39 ; floor sun-pool West edge
!ML_RE = $5D39 ; floor sun-pool East edge (H-flip)
!ML_PC = $1D3A ; floor sun-pool radiant solar center core

MirrorLight_ShaftStamp:
  ; Row 0..1 (ty+0..1): clear North wall cornice / HUD headroom
  dw !ML_B,  !ML_B,  !ML_B,  !ML_B,  !ML_B,  !ML_B,  !ML_B,  !ML_B,  !ML_B,  !ML_B,  !ML_B,  !ML_B
  dw !ML_B,  !ML_B,  !ML_B,  !ML_B,  !ML_B,  !ML_B,  !ML_B,  !ML_B,  !ML_B,  !ML_B,  !ML_B,  !ML_B
  ; Row 2 (ty+2): smooth 45-deg shaft entry
  dw !ML_DL, !ML_B1, !ML_CR, !ML_B2, !ML_DR, !ML_B,  !ML_B,  !ML_B,  !ML_B,  !ML_B,  !ML_B,  !ML_B
  ; Row 3 (ty+3)
  dw !ML_B,  !ML_DL, !ML_MT, !ML_CR, !ML_B2, !ML_DR, !ML_B,  !ML_B,  !ML_B,  !ML_B,  !ML_B,  !ML_B
  ; Row 4 (ty+4)
  dw !ML_B,  !ML_B,  !ML_DL, !ML_B1, !ML_CR, !ML_B2, !ML_DR, !ML_B,  !ML_B,  !ML_B,  !ML_B,  !ML_B
  ; Row 5 (ty+5)
  dw !ML_B,  !ML_B,  !ML_B,  !ML_DL, !ML_MT, !ML_CR, !ML_B2, !ML_DR, !ML_B,  !ML_B,  !ML_B,  !ML_B
  ; Row 6 (ty+6)
  dw !ML_B,  !ML_B,  !ML_B,  !ML_B,  !ML_DL, !ML_B1, !ML_CR, !ML_B2, !ML_DR, !ML_B,  !ML_B,  !ML_B
  ; Row 7 (ty+7): shaft pouring seamlessly into floor sun-pool cols 6..9
  dw !ML_B,  !ML_B,  !ML_B,  !ML_B,  !ML_B,  !ML_DL, !ML_B1, !ML_CR, !ML_B2, !ML_DR, !ML_B,  !ML_B
  ; Row 8..10 (ty+8..10): floor sun-pool glowing body (cols 6..9)
  dw !ML_B,  !ML_B,  !ML_B,  !ML_B,  !ML_B,  !ML_B,  !ML_LW, !ML_PC, !ML_PC, !ML_RE, !ML_B,  !ML_B
  dw !ML_B,  !ML_B,  !ML_B,  !ML_B,  !ML_B,  !ML_B,  !ML_LW, !ML_PC, !ML_PC, !ML_RE, !ML_B,  !ML_B
  dw !ML_B,  !ML_B,  !ML_B,  !ML_B,  !ML_B,  !ML_B,  !ML_LW, !ML_PC, !ML_PC, !ML_RE, !ML_B,  !ML_B
  ; Row 11 (ty+11): floor sun-pool rounded south edge
  dw !ML_B,  !ML_B,  !ML_B,  !ML_B,  !ML_B,  !ML_B,  !ML_SW, !ML_TS, !ML_TS, !ML_SE, !ML_B,  !ML_B

MirrorLight_BlankWord:
  dw $01E9

; =============================================================================
; 2. WRAM COLD-INIT & CLEANUP HELPERS
; =============================================================================

; Ensure MirrorLight WRAM ($7ECFCB..$7ECFE2) is cold-initialized once.
; In/Out: M8/X8, preserves X, Y, DBR.
MirrorLight_EnsureInit:
{
  LDA.l MirrorLight_Magic   : CMP.b #(!MirrorLight_MagicWord&$FF) : BNE .clear
  LDA.l MirrorLight_Magic+1 : CMP.b #(!MirrorLight_MagicWord>>8)  : BNE .clear
    RTS
.clear
  PHX
  LDX.b #(MirrorLight_WramEnd-MirrorLight_WramStart-1)
  LDA.b #$00
.loop
  STA.l MirrorLight_WramStart, X
  DEX : BPL .loop
  LDA.b #(!MirrorLight_MagicWord&$FF) : STA.l MirrorLight_Magic
  LDA.b #(!MirrorLight_MagicWord>>8)  : STA.l MirrorLight_Magic+1
  LDA.b #$FF
  STA.l MirrorLight_RoomLo
  STA.l MirrorLight_RoomHi
  STA.l MirrorLight_RoomIdx
  PLX
  RTS
}

; Disable Case-2 HDMA Ch4 ($10) cleanly if active (M8/X8, DBR=$7E).
MirrorLight_DisableHdmaCh4:
{
  LDA.l MirrorLight_HdmaActive : BEQ .done
    LDA.b #$10 : TRB.b $9B
    LDA.b #$00 : STA.l MirrorLight_HdmaActive
.done
  RTS
}

; Clear active beam/room state when leaving a skylight room or non-gameplay mode.
; In/Out: M8/X8, DBR=$7E.
MirrorLight_ResetRoomState:
{
  JSR MirrorLight_DisableHdmaCh4
  LDA.b #$00
  STA.l MirrorLight_Mode
  STA.l MirrorLight_Active
  STA.l MirrorLight_LenPx
  STA.l MirrorLight_HitKind
  STA.l MirrorLight_Charge
  STA.l MirrorLight_NmiStage
  STA.l MirrorLight_PalLoaded
  STA.l MirrorLight_Flags
  LDA.b #$FF
  STA.l MirrorLight_RoomIdx
  RTS
}

; =============================================================================
; 3. ROOM LOOKUP & CASE-1 / CASE-2 SETUP
; =============================================================================

; Lookup current room ($A0/$A1) in MirrorLight_RoomTable.
; In:  M8/X8, DBR=$7E.
; Out: C=1 matched (A = entry index 0..N, X = byte offset = idx*16); C=0 not found.
MirrorLight_FindRoom:
{
  LDX.b #$00
  LDY.b #$00
.loop
  REP #$20
  LDA.l MirrorLight_RoomTable, X
  CMP.w #$FFFF : BEQ .not_found
  CMP.b $A0 : BEQ .found
  SEP #$20
  TXA : CLC : ADC.b #$10 : TAX
  INY
  BRA .loop
.found
  SEP #$20
  TYA
  SEC : RTS
.not_found
  SEP #$20
  CLC : RTS
}

; Write BG Pal 7 LOW C4..C6 = CGRAM $74..$76 ($7EC3E8..$7EC3ED & $7EC5E8..$7EC5ED).
; In/Out: M8/X8, DBR=$7E. Preserves X, Y.
MirrorLight_LoadPalette:
{
  REP #$20
  LDA.w #!MirrorLight_Col4 : STA.l $7EC3E8 : STA.l $7EC5E8
  LDA.w #!MirrorLight_Col5 : STA.l $7EC3EA : STA.l $7EC5EA
  LDA.w #!MirrorLight_Col6 : STA.l $7EC3EC : STA.l $7EC5EC
  SEP #$20
  INC.b $15
  LDA.b #$01 : STA.l MirrorLight_PalLoaded
  RTS
}

; Stage 4 custom 4bpp OBJ tiles (128 B) into $7EBD40..$7EBDBF, which vanilla
; NMI_UpdateLinkGraphics ($008AF3/$008B19) automatically DMAs every VBlank into
; OBJ VRAM $4240 ($24 H-beam, $25 V-beam) & $4340 ($34 Sun-Emblem, $35 Starburst)
; at ZERO extra VBlank DMA cost!
; In/Out: M8/X8, DBR=$7E. Preserves X, Y.
MirrorLight_LoadObjTiles:
{
  PHX
  LDX.b #$7E
  REP #$20
.copy
  LDA.l MirrorLight_ObjGfx4bpp, X
  STA.l $7EBD40, X
  DEX : DEX : BPL .copy
  SEP #$20
  PLX
  RTS
}

; Clear $7EBD40..$7EBDBF back to $00 when leaving a light room.
; In/Out: M8/X8, DBR=$7E. Preserves X, Y.
MirrorLight_ClearObjTiles:
{
  PHX
  LDX.b #$7E
  REP #$20
  LDA.w #$0000
.zero
  STA.l $7EBD40, X
  DEX : DEX : BPL .zero
  SEP #$20
  PLX
  RTS
}

; Populate $7E4000 (BG1 buffer) with blank $01E9 everywhere, then stamp the
; 10x12 diagonal sunlight shaft + floor sun-pool at (shaft_tx, shaft_ty).
; In:  M8/X8, X = byte offset into MirrorLight_RoomTable, DBR=$7E.
; Out: M8/X8, DBR=$7E. Clobbers $00..$07, A, X, Y.
MirrorLight_PopulateBg1Buffer:
{
  LDA.l MirrorLight_RoomTable+4, X : STA.b $00 ; shaft_tx (0..54)
  LDA.l MirrorLight_RoomTable+5, X : STA.b $01 ; shaft_ty (0..52)

  ; Pass 1: Clear all 4096 cells of $7E4000..$7E5FFF to blank $01E9
  REP #$30
  LDA.w #$01E9
  LDY.w #$1FFE
.clr_loop
  STA.w $4000, Y
  DEY : DEY : BPL .clr_loop

  ; Pass 2: Stamp 12x12 MirrorLight_ShaftStamp at (shaft_tx, shaft_ty)
  ; base_off = (shaft_ty * 64 + shaft_tx) * 2 = (shaft_ty << 7) + (shaft_tx << 1)
  LDA.b $01 : AND.w #$00FF : ASL #7 : STA.b $02
  LDA.b $00 : AND.w #$00FF : ASL A  : CLC : ADC.b $02 : TAY ; Y = row start in $7E4000

  LDX.w #$0000                  ; X = read cursor in MirrorLight_ShaftStamp (0..286)
  LDA.w #$000C : STA.b $04      ; 12 rows
.row_loop
  PHY
  LDA.w #$000C : STA.b $06      ; 12 cols
.col_loop
  LDA.l MirrorLight_ShaftStamp, X
  CMP.w #$01E9 : BEQ .skip_blank
    STA.w $4000, Y
.skip_blank
  INX : INX
  INY : INY
  DEC.b $06 : BNE .col_loop
  PLY
  TYA : CLC : ADC.w #$0080 : TAY ; next row (+64 tiles = +128 B)
  DEC.b $04 : BNE .row_loop

  SEP #$30
  RTS
}

; Enforce Case-1 S-PPU2 registers (TM=$16, TS=$01, CGWSEL=$02, CGADSUB=$22, COLDATA=$0000)
; and lock BG1 scroll 1:1 to BG2 ($0414=$06) unless Lens of Truth or Lamp owns PPU.
; In/Out: M8/X8, DBR=$7E.
MirrorLight_EnforceCase1Ppu:
{
  ; Respect Lens of Truth ($7F5FE2), Tempest Harp ($7F5FD1), and Dark-Room Lamp ($0458).
  if defined("COL21_ITEMS_DEFINED")
    LDA.l Lens_Active : ORA.l Tempest_State : BNE .skip
  endif
  LDA.w $0458 : BNE .skip
    LDA.b #$06 : STA.w $0414    ; promote layer mode -> 6 so camera syncs BG1=BG2
    LDA.b #$16 : STA.b $1C      ; TM = BG2 | BG3 | OBJ (BG1 off Main)
    LDA.b #$01 : STA.b $1D      ; TS = BG1 ONLY on Subscreen
    LDA.b #$02 : STA.b $99      ; CGWSEL = Subscreen color math, no clip/prevent
    LDA.b #$22 : STA.b $9A      ; CGADSUB = Add Backdrop | BG2 (OBJ=0, BG3=0, No-Half)
    LDA.b #$20 : STA.b $9C      ; COLDATA R=0
    LDA.b #$40 : STA.b $9D      ; COLDATA G=0
    LDA.b #$80 : STA.b $9E      ; COLDATA B=0 (transparent BG1 $01E9 adds +0!)
    ; Sync BG1 scroll directly to BG2 scroll
    REP #$20
    LDA.b $E2 : STA.b $E0 : STA.w $0120
    LDA.b $E8 : STA.b $E6 : STA.w $0124
    SEP #$20
.skip
  RTS
}

; =============================================================================
; 4. CASE-2 DUAL-TIER ENCLOSED MODE: WINDOW-1 HDMA CH4 ($7ED300, MODE 1 = $01)
; =============================================================================
; Builds a diagonal trapezoidal Window-1 sunlight shaft targeting $2126/$2127
; (WH0/WH1) via HDMA Transfer Mode 1 ($01) with explicit run-length spans and
; $00 terminator. Strictly guarded by Lens_Active==0 && $0458==0 && ($9B&$80)==0.
; In:  M8/X8, DBR=$7E, $00=top_left_x, $01=width_px, $02=top_y, $03=height_px (<=96).
; Out: M8/X8, DBR=$7E.
MirrorLight_ApplyCase2Hdma:
{
  ; Mandatory hardware coexistence guard: never contend with Lens (Ch5) or Lamp/Iris (Ch7).
  if defined("COL21_ITEMS_DEFINED")
    LDA.l Lens_Active : BEQ + : BRL .abort : +
  endif
  LDA.w $0458 : BEQ + : BRL .abort : +
  LDA.b $9B : BIT.b #$80 : BEQ + : BRL .abort : +

  REP #$10
  LDX.w #$0000

  ; 1. Closed span above shaft (WH0=$FF, WH1=$00), split if top_y > 127.
  LDA.b $02 : BEQ .emit_body
  CMP.b #$80 : BCC .top_one
    SEC : SBC.b #$7F : PHA
    LDA.b #$7F : STA.l MirrorLight_HdmaTable, X : INX
    LDA.b #$FF : STA.l MirrorLight_HdmaTable, X : INX
    LDA.b #$00 : STA.l MirrorLight_HdmaTable, X : INX
    PLA : BEQ .emit_body
.top_one
    STA.l MirrorLight_HdmaTable, X : INX
    LDA.b #$FF : STA.l MirrorLight_HdmaTable, X : INX
    LDA.b #$00 : STA.l MirrorLight_HdmaTable, X : INX

.emit_body
  ; 2. Continuous per-scanline diagonal shaft (count <= 96 < 127; bit 7 = repeat mode).
  LDA.b $03 : BEQ .emit_footer
  CMP.b #$61 : BCC + : LDA.b #$60 : STA.b $03 : +
  ORA.b #$80 : STA.l MirrorLight_HdmaTable, X : INX

  LDA.b #$00 : STA.b $04        ; row counter 0..height-1
.row
  ; left = clamp(top_left_x + (row >> 1), 0..254)
  LDA.b $04 : LSR A : CLC : ADC.b $00
  BCC + : LDA.b #$FE : +
  STA.b $05 : STA.l MirrorLight_HdmaTable, X : INX
  ; right = clamp(left + width_px, left..255)
  LDA.b $05 : CLC : ADC.b $01
  BCC + : LDA.b #$FF : +
  STA.l MirrorLight_HdmaTable, X : INX
  INC.b $04
  LDA.b $04 : CMP.b $03 : BCC .row

.emit_footer
  ; 3. Close Window 1 below shaft (1 scanline WH0=$FF, WH1=$00) + $00 HDMA terminator!
  LDA.b #$01 : STA.l MirrorLight_HdmaTable, X : INX
  LDA.b #$FF : STA.l MirrorLight_HdmaTable, X : INX
  LDA.b #$00 : STA.l MirrorLight_HdmaTable, X : INX
  STA.l MirrorLight_HdmaTable, X
  SEP #$10

  ; Program HDMA Channel 4 ($004340..$004344): Mode 1 ($01) -> $2126 (WH0) / $2127 (WH1).
  LDA.b #$01 : STA.l $004340
  LDA.b #$26 : STA.l $004341
  LDA.b #(MirrorLight_HdmaTable&$FF)      : STA.l $004342
  LDA.b #((MirrorLight_HdmaTable>>8)&$FF) : STA.l $004343
  LDA.b #(MirrorLight_HdmaTable>>16)      : STA.l $004344

  ; Enable Window-1 Fixed-Color Add inside shaft (BG1|BG2|Backdrop, OBJ=0, BG3 HUD=0).
  LDA.b #$20 : STA.b $98        ; WOBJSEL: Window 1 on Color Math
  LDA.b #$10 : STA.b $99        ; CGWSEL: Prevent Color Math OUTSIDE Win1, Fixed Color
  LDA.b #$23 : STA.b $9A        ; CGADSUB: Add BG1 | BG2 | Backdrop
  LDA.b #$2B : STA.b $9C        ; COLDATA R=+11
  LDA.b #$49 : STA.b $9D        ; COLDATA G=+9
  LDA.b #$83 : STA.b $9E        ; COLDATA B=+3 (warm golden sunlight)
  LDA.b #$10 : TSB.b $9B        ; HDMAENQ |= Ch4 ($10)
  LDA.b #$01 : STA.l MirrorLight_HdmaActive
  RTS

.abort
  JMP MirrorLight_DisableHdmaCh4
}

; =============================================================================
; 5. INTERACTIVE MIRROR SHIELD RAYCAST & SUN RECEPTOR LOOP
; =============================================================================

; Shield beam origin offsets relative to Link's room-local (X, Y), indexed by $2F (0,2,4,6).
MirrorLight_OriginOffX: dw $0008, $0008, $FFFE, $0012 ; U, D, L, R
MirrorLight_OriginOffY: dw $0002, $0014, $000C, $000C ; U, D, L, R
MirrorLight_StepDX:     dw $0000, $0000, $FFF8, $0008 ; 0, 0, -8, +8
MirrorLight_StepDY:     dw $FFF8, $0008, $0000, $0000 ; -8, +8, 0, 0

; Test if room-local pixel (bx=$04/$05, by=$06/$07) is blocked by COLMAPA ($7F2000).
; Passable to light: $00 floor, $20 pit/sky, $08/$09 water, $0C/$1C mask,
; $23-$25 switches, and scoped D8 Aether-Glass ($26, rooms $0090..$00B0).
; In:  M8/X8, DBR=$7E, $04/$05=bx(0..511), $06/$07=by(0..511).
; Out: C=1 blocked, C=0 passable. Preserves X, Y.
MirrorLight_IsCellBlocked:
{
  PHX
  REP #$30
  ; tile_index = ((by & $01F8) << 3) | ((bx & $01F8) >> 3)
  LDA.b $06 : AND.w #$01F8 : ASL #3 : STA.b $08
  LDA.b $04 : AND.w #$01F8 : LSR #3 : ORA.b $08 : TAX
  SEP #$20
  LDA.l $7F2000, X
  SEP #$10
  PLX

  CMP.b #$00 : BEQ .pass        ; $00 normal floor (explicit CMP because PLX clobbers Z!)
  CMP.b #$20 : BEQ .pass        ; $20 pit / open sky
  CMP.b #$08 : BEQ .pass        ; $08 deep water
  CMP.b #$09 : BEQ .pass        ; $09 shallow water
  CMP.b #$0C : BEQ .pass        ; $0C overlay mask
  CMP.b #$1C : BEQ .pass        ; $1C overlay mask
  CMP.b #$23 : BEQ .pass        ; $23 floor switch
  CMP.b #$24 : BEQ .pass        ; $24 floor switch
  CMP.b #$25 : BEQ .pass        ; $25 floor switch
  CMP.b #$3B : BEQ .pass        ; $3B star tile / passable floor
  CMP.b #$E0 : BCC .chk_glass   ; $E0..$E3 custom Sky Elevation tiles (Updraft/CloudLedge/Drop)
  CMP.b #$E4 : BCC .pass
.chk_glass
  CMP.b #$26 : BNE .blocked     ; $26 scoped D8 Aether-Glass (solid body, light-pass!)
    ; Scope $26 light-pass strictly to D8 spire rooms ($0090..$00B0) per Codex Q3
    LDA.b $A1 : BNE .blocked
    LDA.b $A0 : CMP.b #$90 : BCC .blocked
    CMP.b #$B1 : BCC .pass
.blocked
  SEC : RTS
.pass
  CLC : RTS
}

; Per-frame Mirror Shield raycast & Sun Receptor update (M8/X8, DBR=$7E).
; Entry: MirrorLight_RoomIdx != $FF.
MirrorLight_TickRaycast:
{
  ; Require Mirror Shield ($7EF35A == 3), Human form ($02B2 == 0), grounded ($5D == 0),
  ; not swinging sword ($3C == 0).
  LDA.l $7EF35A : CMP.b #$03 : BEQ + : BRL .extinguish : +
  LDA.w $02B2 : BEQ + : BRL .extinguish : +
  LDA.b $5D : BEQ + : BRL .extinguish : +
  LDA.b $3C : BEQ + : BRL .extinguish : +

  ; Load room table byte offset into X (= RoomIdx * 16).
  LDA.l MirrorLight_RoomIdx : ASL #4 : TAX

  ; Check whether Link center (room-local X+8, Y+12) stands inside this room's sun-pool.
  REP #$20
  LDA.b $22 : CLC : ADC.w #$0008 : AND.w #$01FF : STA.b $00 ; link_cx
  LDA.b $20 : CLC : ADC.w #$000C : AND.w #$01FF : STA.b $02 ; link_cy

  ; Bounds check against room table sun-pool rect
  LDA.b $00
  CMP.l MirrorLight_RoomTable+10, X : BCS + : BRL .extinguish16 : +
  CMP.l MirrorLight_RoomTable+12, X : BCC + : BRL .extinguish16 : +
  LDA.b $02 : LSR A
  SEP #$20
  CMP.l MirrorLight_RoomTable+14, X : BCS + : BRL .extinguish : +
  CMP.l MirrorLight_RoomTable+15, X : BCC + : BRL .extinguish : +

  ; Link IS in the skylight sun-pool with Mirror Shield equipped!
  LDA.b #$01 : STA.l MirrorLight_Active
  ; Load receptor (rx, ry) into ($0A, $0C) and save solved_bit in $01 while X = room offset
  REP #$20
  LDA.l MirrorLight_RoomTable+6, X : STA.b $0A
  LDA.l MirrorLight_RoomTable+8, X : STA.b $0C
  SEP #$20
  LDA.l MirrorLight_RoomTable+3, X : STA.b $01 ; $01 = solved_bit

  ; Now switch X to dir index (0=U, 2=D, 4=L, 6=R) for 24-bit ADC.l ..., X!
  LDA.b $2F : AND.b #$06 : STA.l MirrorLight_Dir : TAX

  ; Compute beam origin at Link's Mirror Shield (room-local 0..511)
  REP #$20
  LDA.b $22 : AND.w #$01FF : CLC : ADC.l MirrorLight_OriginOffX, X
  STA.b $04 : STA.l MirrorLight_OriginXLo
  LDA.b $20 : AND.w #$01FF : CLC : ADC.l MirrorLight_OriginOffY, X
  STA.b $06 : STA.l MirrorLight_OriginYLo
  SEP #$20

  ; Cardinal raycast: step 8 px up to 30 steps (240 px max)
  LDA.b #$00 : STA.b $0E        ; $0E = len_px
  STA.b $0F                     ; $0F = hit_kind (0=max, 1=wall, 2=receptor)

.step_loop
  ; Advance (bx, by) by 8 px along dir X
  REP #$20
  LDA.b $04 : CLC : ADC.l MirrorLight_StepDX, X : STA.b $04
  CMP.w #$0200 : BCS .hit_wall16
  LDA.b $06 : CLC : ADC.l MirrorLight_StepDY, X : STA.b $06
  CMP.w #$0200 : BCS .hit_wall16

  ; Check Sun Receptor hit box (|bx - rx| < 14 && |by - ry| < 14)
  LDA.b $04 : SEC : SBC.b $0A
  BPL + : EOR.w #$FFFF : INC A : +
  CMP.w #$000E : BCS .not_rec16
  LDA.b $06 : SEC : SBC.b $0C
  BPL + : EOR.w #$FFFF : INC A : +
  CMP.w #$000E : BCC .hit_receptor16

.not_rec16
  SEP #$20
  LDA.b $0E : CLC : ADC.b #$08 : STA.b $0E

  ; Check COLMAPA wall collision (passing floor/$20/water/scoped $26 glass)
  JSR MirrorLight_IsCellBlocked : BCS .hit_wall

  LDA.b $0E : CMP.b #240 : BCC .step_loop
  BRA .store_end

.hit_receptor16
  SEP #$20
  LDA.b $0E : CLC : ADC.b #$08 : STA.b $0E
  ; Snap beam endpoint neatly to receptor center
  REP #$20
  LDA.b $0A : STA.b $04
  LDA.b $0C : STA.b $06
  SEP #$20
  LDA.b #$02 : STA.b $0F
  BRA .store_end

.hit_wall16
  SEP #$20
.hit_wall
  LDA.b #$01 : STA.b $0F

.store_end
  LDA.b $0E : STA.l MirrorLight_LenPx
  LDA.b $0F : STA.l MirrorLight_HitKind
  REP #$20
  LDA.b $04 : STA.l MirrorLight_EndXLo
  LDA.b $06 : STA.l MirrorLight_EndYLo
  SEP #$20

  ; Update Sun Receptor charge & trigger solve at Charge == 24!
  LDA.b $0F : CMP.b #$02 : BNE .decay_charge
    LDA.l MirrorLight_Charge
    CMP.b #!MirrorLight_ChargeMax : BCS .already_max
      INC A : STA.l MirrorLight_Charge
      ; Subtle rising crystalline tick every 8 frames while charging
      AND.b #$07 : BNE .chk_solve
        LDA.b #$31 : STA.w $012E ; SFX2.31 crystalline shimmer
.chk_solve
      LDA.l MirrorLight_Charge : CMP.b #!MirrorLight_ChargeMax : BCC .done
        ; Just reached full charge -> latch solved bit + reward!
        LDA.l MirrorLight_SolvedMask : BIT.b $01 : BNE .already_max
          ORA.b $01 : STA.l MirrorLight_SolvedMask
          LDA.w $0403 : ORA.b #$40 : STA.w $0403 ; room secret latch
          LDA.b #$1B : STA.w $012F               ; SFX3.1B secret solved chime!
          ; If this room has closed shutter doors ($0468 != 0, e.g. $0091 East Shutter),
          ; neutralize RoomTag1 (e.g. $24 SomariaSocketDoor which re-closes $0468 each frame)
          ; and slam shutters open immediately via vanilla Module07 Submodule $05!
          LDA.w $0468 : BEQ .already_max
            STZ.b $AE
            LDA.b $AF : CMP.b #$24 : BNE +
              STZ.b $AF
+
            REP #$20
            STZ.w $0468
            STZ.w $068E
            STZ.w $0690
            SEP #$20
            LDA.b #$25 : STA.w $012F             ; SFX3.25 shutter slam
            LDA.b #$05 : STA.b $11               ; trigger Underworld shutter open
.already_max
  RTS

.extinguish16
  SEP #$20
.extinguish
  LDA.b #$00
  STA.l MirrorLight_Active
  STA.l MirrorLight_LenPx
  STA.l MirrorLight_HitKind
.decay_charge
  LDA.l MirrorLight_Charge : BEQ .done
    DEC A : STA.l MirrorLight_Charge
.done
  RTS
}

; =============================================================================
; 6. MASTER PER-FRAME TICK (CALLED FROM LinkMain_FrameHook IN Masks/mask_routines.asm)
; =============================================================================
; In:  M8, X inherited (8 or 16), DBR any.
; Out: Preserves X, Y, DBR, P.
MirrorLight_FrameTick:
{
  PHP : PHB : REP #$30 : PHX : PHY
  SEP #$30
  LDA.b #$7E : PHA : PLB
  JSR MirrorLight_EnsureInit

  ; Only run in active Dungeon gameplay ($10 == $07, indoors $1B != 0)
  LDA.b $10 : CMP.b #$07 : BEQ + : BRL .leave : +
  LDA.b $1B : BNE + : BRL .leave : +
  ; Wait cleanly across room transitions ($11 != 0) without clobbering fade/scroll
  LDA.b $11 : BEQ + : BRL .transition_hold : +

  ; Detect room entry / room change ($A0/$A1)
  LDA.b $A0 : CMP.l MirrorLight_RoomLo : BNE .room_changed
  LDA.b $A1 : CMP.l MirrorLight_RoomHi : BNE .room_changed
  BRA .same_room

.room_changed
  JSR MirrorLight_ResetRoomState
  LDA.b $A0 : STA.l MirrorLight_RoomLo
  LDA.b $A1 : STA.l MirrorLight_RoomHi

  JSR MirrorLight_FindRoom : BCS .matched_room
    JSR MirrorLight_ClearObjTiles
    BRL .done
.matched_room
  STA.l MirrorLight_RoomIdx
  ; X = entry byte offset
  LDA.l MirrorLight_RoomTable+2, X : STA.l MirrorLight_Mode
  JSR MirrorLight_LoadObjTiles
  LDA.l MirrorLight_Mode
  CMP.b #$01 : BNE .chk_mode2_init
    ; Case 1: Enclosed single-tier skylight room ($0090-$0092)
    JSR MirrorLight_PopulateBg1Buffer
    JSR MirrorLight_LoadPalette
    JSR MirrorLight_EnforceCase1Ppu
    LDA.b #$01 : STA.l MirrorLight_NmiStage ; arm VBlank NMI DMA stages 1..6
    BRA .same_room

.chk_mode2_init
  ; Case 2 or Case 3 init handled per-frame below
  BRA .same_room

.same_room
  LDA.l MirrorLight_Mode : BNE + : BRL .done : +
  ; Guard $7EBD40..$7EBDBF OBJ staging buffer (first word of $34 Sun-Emblem == $003F)
  REP #$20
  LDA.l $7EBD80 : CMP.w #$003F
  SEP #$20
  BEQ .obj_ok
    JSR MirrorLight_LoadObjTiles
.obj_ok
  LDA.l MirrorLight_Mode
  CMP.b #$01 : BNE .chk_mode2_tick
    ; Detect any same-room reload (warp-room, pit respawn, stairs): Underworld_LoadRoom
    ; overwrites $7E4000 with vanilla BG1 tilemap, clearing our $01E9 blank fill!
    REP #$20
    LDA.l $7E4000 : CMP.w #$01E9
    SEP #$20
    BEQ .bg1_ok
      BRL .room_changed
.bg1_ok
    ; Re-assert Case-1 PPU registers & verify live CGRAM mirror wasn't clobbered
    JSR MirrorLight_EnforceCase1Ppu
    LDA.l MirrorLight_PalLoaded : BEQ .reload_pal
    REP #$20
    LDA.l $7EC3E8 : CMP.w #!MirrorLight_Col4
    SEP #$20
    BEQ .pal_ok
.reload_pal
      JSR MirrorLight_LoadPalette
.pal_ok
    JSR MirrorLight_TickRaycast
    BRA .done

.chk_mode2_tick
  CMP.b #$02 : BNE .mode3_tick
    ; Case 2 (Dual-Tier Enclosed): dynamic screen-anchored Window-1 HDMA Ch4
    LDA.l MirrorLight_RoomIdx : ASL #4 : TAX
    LDA.b #$48 : STA.b $00      ; default screen top_left_x
    LDA.b #$28 : STA.b $01      ; width 40 px
    LDA.b #$38 : STA.b $02      ; top_y 56
    LDA.b #$48 : STA.b $03      ; height 72 scanlines
    JSR MirrorLight_ApplyCase2Hdma
    JSR MirrorLight_TickRaycast
    BRA .done

.mode3_tick
  ; Case 3 (Dual-Tier Open-Sky): never touch CGWSEL/CGADSUB ($02/$20); OAM raycast only!
  JSR MirrorLight_TickRaycast
  BRA .done

.transition_hold
  ; Keep beam extinguished during submodule transitions. For real room reloads/warps
  ; (anything other than $05 shutter-open or $16 peg-toggle), invalidate cached RoomLo/Hi
  ; so same-room reloads (e.g. warp-room 0x0090 from $0090) cleanly re-init BG1 & palette!
  LDA.b #$00 : STA.l MirrorLight_Active
  LDA.b $11
  CMP.b #$05 : BEQ .done
  CMP.b #$16 : BEQ .done
    LDA.b #$FF : STA.l MirrorLight_RoomLo : STA.l MirrorLight_RoomHi
    LDA.b #$00 : STA.l MirrorLight_NmiStage : STA.l MirrorLight_PalLoaded
  BRA .done

.leave
  ; Non-dungeon module (Overworld, Pause Menu $0E, Title): cleanly release Ch4 HDMA.
  ; On Pause Menu ($0E), invalidate PalLoaded/RoomLo so menu close refreshes Case-1 PPU.
  JSR MirrorLight_DisableHdmaCh4
  LDA.b $10 : CMP.b #$0E : BNE .full_clear
    LDA.b #$00 : STA.l MirrorLight_Active : STA.l MirrorLight_PalLoaded
    BRA .done
.full_clear
  JSR MirrorLight_ClearObjTiles
  JSR MirrorLight_ResetRoomState
  LDA.b #$FF : STA.l MirrorLight_RoomLo : STA.l MirrorLight_RoomHi

.done
  REP #$30 : PLY : PLX : PLB : PLP
  RTL
}

; =============================================================================
; 7. STAGED VBLANK NMI VRAM UPLOADER (CHAINED FROM GustJar_NmiUpload)
; =============================================================================
; Entry: M=8, X=16, DBR=$00; DMA0=$1801, VMAIN=$80.
; Exit:  A, X, Y, P, DBR preserved; $4304=$7E, $4302=$0ADC restored cleanly.
;
; Stage 1: Upload 10 pre-baked 4bpp skylight tiles (320 B total) to verified-free
;          Slot-4 $EB VRAM locals $32..$37 ($3320), $39..$3B ($3390), $3D ($33D0).
; Stage 2..5: Fixed-source DMA0 ($09) clears BG1 VRAM quadrants $1000/$1400/$1800/$1C00
;          to blank $01E9 (2048 B/frame, 100% inside VBlank, zero forced blanking).
; Stage 6: Upload the 10x12 diagonal sunlight shaft rows (240 B) directly into
;          the active BG1 VRAM quadrant so VRAM matches $7E4000 bit-for-bit!
MirrorLight_NmiUpload:
{
  ; Ultra-fast idle check when inactive or already live ($00 or $80)
  LDA.l MirrorLight_NmiStage : BEQ .fast_exit
  BMI .fast_exit
  LDA.l $7E0010 : CMP.b #$07 : BEQ .run
.fast_exit
  RTL

.run
  PHP : PHB : PHA
  REP #$10 : PHX : PHY
  SEP #$20
  LDA.b #$00 : PHA : PLB        ; DBR=$00 for fast PPU/DMA0 writes ($2115/$2116/$4300/$420B)

  LDA.b #$80 : STA.w $2115      ; VMAIN increment by 1 word after high byte

  LDA.l MirrorLight_NmiStage
  CMP.b #$01 : BEQ .stage1_tiles
  CMP.b #$06 : BCC + : BRL .stage6_shaft : +
  BRL .stage2_5_clear

.stage1_tiles
  ; Upload 10 4bpp BG1 skylight tiles (320 B total) from Bank $70 -> VRAM $3320/$3390/$33D0
  ; (The 4 custom OBJ tiles $24/$25/$34/$35 live in $7EBD40..$7EBDBF and are streamed
  ; into OBJ VRAM $4240/$4340 automatically every frame by vanilla NMI_UpdateLinkGraphics!)
  LDA.b #$01 : STA.w $4300      ; 2-reg write ($2118/$2119), incrementing source
  LDA.b #$18 : STA.w $4301
  LDA.b #(MirrorLight_Gfx4bpp>>16) : STA.w $4304

  ; Chunk A: 6 BG1 tiles ($132..$137 = 192 B) -> VRAM $3320
  LDX.w #$3320 : STX.w $2116
  LDX.w #(MirrorLight_Gfx4bpp) : STX.w $4302
  LDX.w #$00C0 : STX.w $4305
  LDA.b #$01 : STA.w $420B

  ; Chunk B: 3 BG1 tiles ($139..$13B = 96 B) -> VRAM $3390
  LDX.w #$3390 : STX.w $2116
  LDX.w #(MirrorLight_Gfx4bpp+$00C0) : STX.w $4302
  LDX.w #$0060 : STX.w $4305
  LDA.b #$01 : STA.w $420B

  ; Chunk C: 1 BG1 tile ($13D = 32 B) -> VRAM $33D0
  LDX.w #$33D0 : STX.w $2116
  LDX.w #(MirrorLight_Gfx4bpp+$0120) : STX.w $4302
  LDX.w #$0020 : STX.w $4305
  LDA.b #$01 : STA.w $420B

  LDA.b #$02 : STA.l MirrorLight_NmiStage
  BRL .restore_dma

.stage2_5_clear
  ; Stages 2, 3, 4, 5 -> clear BG1 VRAM quadrants $1000, $1400, $1800, $1C00 to $01E9
  ; using incrementing DMA0 (DMAP0=$01 -> $2118/$2119) from MirrorLight_BlankQuad (2048 B
  ; of $01E9 words; fixed-source DMAP=$09 would duplicate the low byte as $E9E9!).
  SEC : SBC.b #$02
  REP #$20
  AND.w #$00FF : ASL A : TAX    ; X = 0, 2, 4, 6 (16-bit masked so B never leaks!)
  LDA.l MirrorLight_QuadVramBases, X : STA.w $2116
  SEP #$20
  LDA.b #$01 : STA.w $4300      ; incrementing 2-reg write ($2118/$2119)
  LDA.b #$18 : STA.w $4301
  LDA.b #(MirrorLight_BlankQuad>>16) : STA.w $4304
  LDY.w #MirrorLight_BlankQuad : STY.w $4302
  LDY.w #$0800 : STY.w $4305    ; 2048 bytes (32x32 tilemap quadrant)
  LDA.b #$01 : STA.w $420B

  LDA.l MirrorLight_NmiStage : INC A : STA.l MirrorLight_NmiStage
  BRL .restore_dma

.stage6_shaft
  ; Stage 6: Upload the 10x12 diagonal shaft rows (240 B total) directly to the
  ; exact BG1 VRAM quadrant containing (shaft_tx, shaft_ty). Preserve DP $00..$03!
  LDA.l MirrorLight_RoomIdx : CMP.b #$FF : BNE + : BRL .finish_nmi : +
  REP #$20
  LDA.b $00 : PHA : LDA.b $02 : PHA
  LDA.l MirrorLight_RoomIdx : AND.w #$00FF : ASL #4 : TAX ; 16-bit masked X!
  SEP #$20
  LDA.l MirrorLight_RoomTable+4, X : STA.b $00 ; shaft_tx (0..54)
  LDA.l MirrorLight_RoomTable+5, X : STA.b $01 ; shaft_ty (0..52)

  ; Compute VRAM screen base strictly in $02: $1000 | ((tx>=32)<<10) | ((ty>=32)<<11)
  ; (Never ORA into A while A holds $00/$01!)
  REP #$20
  LDA.w #$1000 : STA.b $02
  SEP #$20
  LDA.b $00 : CMP.b #32 : BCC .tx_lo
    SEC : SBC.b #32 : STA.b $00
    REP #$20 : LDA.b $02 : ORA.w #$0400 : STA.b $02 : SEP #$20
.tx_lo
  LDA.b $01 : CMP.b #32 : BCC .ty_lo
    SEC : SBC.b #32 : STA.b $01
    REP #$20 : LDA.b $02 : ORA.w #$0800 : STA.b $02 : SEP #$20
.ty_lo
  REP #$20
  ; vram_row_addr = screen_base($02) + (local_ty * 32) + local_tx
  LDA.b $01 : AND.w #$001F : ASL #5 : CLC : ADC.b $02 : STA.b $02
  LDA.b $00 : AND.w #$001F : CLC : ADC.b $02 : STA.b $02 ; $02 = exact VRAM word addr of row 0
  SEP #$20

  ; Stream 12 rows x 24 bytes (12 tiles/row) from MirrorLight_ShaftStamp -> VRAM
  LDA.b #$01 : STA.w $4300
  LDA.b #$18 : STA.w $4301
  LDA.b #(MirrorLight_ShaftStamp>>16) : STA.w $4304
  LDX.w #MirrorLight_ShaftStamp
  LDY.w #$000C                  ; 12 rows
.stamp_row
  REP #$20
  LDA.b $02 : STA.w $2116
  CLC : ADC.w #$0020 : STA.b $02 ; advance +32 words (next VRAM row)
  SEP #$20
  STX.w $4302
  REP #$20
  TXA : CLC : ADC.w #$0018 : TAX ; +24 bytes (next 12-tile stamp row)
  LDA.w #$0018 : STA.w $4305
  SEP #$20
  LDA.b #$01 : STA.w $420B
  DEY : BNE .stamp_row

  REP #$20
  PLA : STA.b $02 : PLA : STA.b $00
  SEP #$20

.finish_nmi
  LDA.b #$80 : STA.l MirrorLight_NmiStage

.restore_dma
  ; Restore vanilla DMA0 defaults expected by GustJar_NmiUpload / Bombchu_NmiUpload
  LDA.b #$01 : STA.w $4300
  LDA.b #$18 : STA.w $4301
  LDA.b #$7E : STA.w $4304
  LDX.w $0ADC : STX.w $4302

  REP #$10 : PLY : PLX
  SEP #$20 : PLA : PLB : PLP
  RTL
}

MirrorLight_QuadVramBases:
  dw $1000, $1400, $1800, $1C00

; =============================================================================
; 8. POST-ANCILLA OAM RENDERER (RECEPTOR + CATCH FLARE + REFLECTED BEAM)
; =============================================================================
; Called from GustJar_LinkPoseOamHook (M8/X8, DBR=$0D).
; Preserves $00..$0F, DBR, M8/X8. Budget: <= 20 OAM slots, viewport-clipped!
MirrorLight_RenderOam:
{
  ; Ultra-fast idle check (~16 cycles outside D8 light rooms)
  LDA.l MirrorLight_Magic : CMP.b #(!MirrorLight_MagicWord&$FF) : BNE .fast_exit
  LDA.l MirrorLight_Mode : BEQ .fast_exit
  LDA.l $7E0010 : CMP.b #$07 : BEQ .draw_start
.fast_exit
  RTL

.draw_start
  PHB
  REP #$20
  LDA.b $00 : PHA : LDA.b $02 : PHA : LDA.b $04 : PHA : LDA.b $06 : PHA
  LDA.b $08 : PHA : LDA.b $0A : PHA : LDA.b $0C : PHA : LDA.b $0E : PHA
  SEP #$30
  LDA.b #$7E : PHA : PLB

  ; Allocate 36 OAM sprites ($90 bytes) from Region A ($0DBA80, limit $0171 = 80+ slots,
  ; zero overflow into Region D/sprites — Region C $0DBA88 caps at $0031 = 12 sprites!):
  ;   Slots 0..3:  16x16 Carved Sun-Emblem Receptor (tile $34 mirrored 4 ways)
  ;   Slots 4..8:  (Case 3 Open-Sky only) OAM Radiant Sun-Crystal Emitter on Sun-Altar Dais
  ;   Slot  +1:    8-ray Shield Catch-Flare starburst (tile $35)
  ;   Slots ..34:  Up to 25 zero-gap continuous 8x8 beam strips ($24 H / $25 V, 200 px)
  ;   Slot  35:    8-ray Impact Starburst (tile $35)
  LDA.b #$90
  JSL !MirrorLight_OamAllocA
  LDX.b #$00                    ; X = OAM slot index (0..35)
  LDY.b #$00                    ; Y = OAM byte offset (0..140)

  ; Compute room pixel base = ($E2 & $FE00, $E8 & $FE00) -> convert room-local (rx,ry)
  ; directly to screen (sx, sy): sx = rx - ($E2 & $01FF), sy = ry - ($E8 & $01FF)!
  REP #$20
  LDA.b $E2 : AND.w #$01FF : STA.b $08 ; cam_local_x
  LDA.b $E8 : AND.w #$01FF : STA.b $0A ; cam_local_y
  SEP #$20

  ; --- A. Draw 16x16 Carved Sun-Emblem Receptor (4 mirrored 8x8 quadrants of tile $34) ---
  LDA.l MirrorLight_RoomIdx : CMP.b #$FF : BNE + : BRL .chk_beam : +
  ASL #4 : PHX : TAX
  REP #$20
  LDA.l MirrorLight_RoomTable+6, X : STA.b $00 ; receptor_x
  LDA.l MirrorLight_RoomTable+8, X : STA.b $02 ; receptor_y
  SEP #$20
  LDA.l MirrorLight_RoomTable+3, X : STA.b $0C ; solved_bit
  PLX

  ; Choose Receptor palette: solved -> radiant marble & blazing gold ($32);
  ; charging -> pulsing ($32/$34); idle -> antique bronze & cool sapphire ($34)!
  LDA.l MirrorLight_SolvedMask : BIT.b $0C : BNE .rec_gold
  LDA.l MirrorLight_Charge : BEQ .rec_idle
    LDA.b $1A : AND.b #$02 : BNE .rec_gold
.rec_idle
  LDA.b #$34 : STA.b $0F        ; Pal 2 antique bronze + cool sapphire (unlit)
  BRA .rec_draw
.rec_gold
  LDA.b #$32 : STA.b $0F        ; Pal 1 carved silver-marble + blazing sun-gold (solved!)

.rec_draw
  JSR MirrorLight_RoomToScreen : BCC .chk_emitter
  LDA.b $04 : STA.b $0D         ; save rec_sx
  LDA.b $05 : STA.b $0E         ; save rec_sy

  ; Quadrant NW: (rec_sx - 8, rec_sy - 8), normal
  LDA.b $0D : SEC : SBC.b #$08 : STA.b $04
  LDA.b $0E : SEC : SBC.b #$08 : STA.b $05
  LDA.b $0F : STA.b $06
  LDA.b #$34 : JSR MirrorLight_EmitOam8

  ; Quadrant NE: (rec_sx, rec_sy - 8), H-flip ($40)
  LDA.b $0D : STA.b $04
  LDA.b $0E : SEC : SBC.b #$08 : STA.b $05
  LDA.b $0F : ORA.b #$40 : STA.b $06
  LDA.b #$34 : JSR MirrorLight_EmitOam8

  ; Quadrant SW: (rec_sx - 8, rec_sy), V-flip ($80)
  LDA.b $0D : SEC : SBC.b #$08 : STA.b $04
  LDA.b $0E : STA.b $05
  LDA.b $0F : ORA.b #$80 : STA.b $06
  LDA.b #$34 : JSR MirrorLight_EmitOam8

  ; Quadrant SE: (rec_sx, rec_sy), HV-flip ($C0)
  LDA.b $0D : STA.b $04
  LDA.b $0E : STA.b $05
  LDA.b $0F : ORA.b #$C0 : STA.b $06
  LDA.b #$34 : JSR MirrorLight_EmitOam8

  ; --- A2. Case-3 Open-Sky OAM Radiant Sun-Crystal Emitter (zero BG1 cloud conflict!) ---
  ; Placed at center of the Sun-Altar Dais: cx = (pool_xmin+pool_xmax)>>1, cy = ymin_div2+ymax_div2.
  ; Idle: blazing central golden starburst + 4 breathing diagonal corona rays.
  ; Active (Link standing on dais): 4 corner altar sparkles framing Link while shield flares!
.chk_emitter
  LDA.l MirrorLight_Mode : CMP.b #$03 : BEQ + : BRL .chk_beam : +
  LDA.l MirrorLight_RoomIdx : CMP.b #$FF : BNE + : BRL .chk_beam : +
  ASL #4 : PHX : TAX
  REP #$20
  LDA.l MirrorLight_RoomTable+10, X : CLC : ADC.l MirrorLight_RoomTable+12, X : LSR A : STA.b $00
  LDA.l MirrorLight_RoomTable+14, X : AND.w #$00FF : STA.b $02
  LDA.l MirrorLight_RoomTable+15, X : AND.w #$00FF : CLC : ADC.b $02 : STA.b $02
  SEP #$20
  PLX

  JSR MirrorLight_RoomToScreen : BCS + : BRL .chk_beam : +
  LDA.b $04 : STA.b $0D         ; emit_sx
  LDA.b $05 : STA.b $0E         ; emit_sy

  ; Pulsing corona radius: 7..9 px when idle, 11 px framing altar when Link is catching light
  LDA.l MirrorLight_Active : BNE .emit_active
    ; Center blazing solar core ($35, shimmering HV-flip)
    LDA.b $0D : SEC : SBC.b #$04 : STA.b $04
    LDA.b $0E : SEC : SBC.b #$04 : STA.b $05
    LDA.b #$32 : STA.b $06
    LDA.b $1A : AND.b #$04 : BEQ +
      LDA.b #$F2 : STA.b $06
+
    LDA.b #$35 : JSR MirrorLight_EmitOam8
    LDA.b $1A : LSR #3 : AND.b #$03 : CLC : ADC.b #$06 : STA.b $0F ; radius 6..9 px
    LDA.b #$35 : STA.b $0C      ; golden starburst corona rays
    BRA .emit_corona

.emit_active
    LDA.b #$0B : STA.b $0F      ; 11 px corner frame around Link on dais
    LDA.b #$8D : STA.b $0C      ; clean golden altar sparkles

.emit_corona
  ; 4 symmetrical diagonal corona flares around (emit_sx, emit_sy)
  LDA.b #$32 : STA.b $06
  ; NW flare
  LDA.b $0D : SEC : SBC.b $0F : SEC : SBC.b #$04 : STA.b $04
  LDA.b $0E : SEC : SBC.b $0F : SEC : SBC.b #$04 : STA.b $05
  LDA.b $0C : JSR MirrorLight_EmitOam8
  ; NE flare
  LDA.b $0D : CLC : ADC.b $0F : SEC : SBC.b #$04 : STA.b $04
  LDA.b $0E : SEC : SBC.b $0F : SEC : SBC.b #$04 : STA.b $05
  LDA.b #$72 : STA.b $06
  LDA.b $0C : JSR MirrorLight_EmitOam8
  ; SW flare
  LDA.b $0D : SEC : SBC.b $0F : SEC : SBC.b #$04 : STA.b $04
  LDA.b $0E : CLC : ADC.b $0F : SEC : SBC.b #$04 : STA.b $05
  LDA.b #$B2 : STA.b $06
  LDA.b $0C : JSR MirrorLight_EmitOam8
  ; SE flare
  LDA.b $0D : CLC : ADC.b $0F : SEC : SBC.b #$04 : STA.b $04
  LDA.b $0E : CLC : ADC.b $0F : SEC : SBC.b #$04 : STA.b $05
  LDA.b #$F2 : STA.b $06
  LDA.b $0C : JSR MirrorLight_EmitOam8

  ; --- B. Draw Mirror Shield Catch-Flare + Continuous Golden Light Beam ---
.chk_beam
  LDA.l MirrorLight_Active : BNE + : BRL .pad_rest : +

  ; Shield Catch-Flare starburst ($35) at (OriginX, OriginY)
  REP #$20
  LDA.l MirrorLight_OriginXLo : STA.b $00
  LDA.l MirrorLight_OriginYLo : STA.b $02
  SEP #$20
  JSR MirrorLight_RoomToScreen : BCC .beam_segs
    LDA.b $04 : SEC : SBC.b #$04 : STA.b $04
    LDA.b $05 : SEC : SBC.b #$04 : STA.b $05
    LDA.b #$32
    BIT.b $1A : BVC +           ; subtle scintillation via HV-flip
      EOR.b #$C0
+
    STA.b $06
    LDA.b #$35 : JSR MirrorLight_EmitOam8

.beam_segs
  ; Tile continuous 8x8 glowing beam strips ($24 H / $25 V) every 8 px (ZERO GAPS!)
  ; starting at dist=4 up to MirrorLight_LenPx (max 22 segments = 176 px).
  LDA.l MirrorLight_Dir : AND.b #$06 : STA.b $0C ; dir offset 0=U, 2=D, 4=L, 6=R
  LDA.b #$04 : STA.b $0D                         ; $0D = current dist along beam (starts at 4)
  LDA.l MirrorLight_LenPx : STA.b $0E            ; $0E = max dist

.seg_loop
  CPX.b #35 : BCC + : BRL .impact_flare : + ; reserve slot 35 for impact burst
  LDA.b $0D : CMP.b $0E : BCC + : BRL .impact_flare : +

  ; Compute world point = Origin + dist * unit(dir)
  REP #$20
  LDA.l MirrorLight_OriginXLo : STA.b $00
  LDA.l MirrorLight_OriginYLo : STA.b $02
  LDA.b $0D : AND.w #$00FF : STA.b $04           ; temp dist16
  SEP #$20
  LDA.b $0C
  BEQ .dir_up
  CMP.b #$02 : BEQ .dir_down
  CMP.b #$04 : BEQ .dir_left
  ; Right (+X)
  REP #$20 : LDA.b $00 : CLC : ADC.b $04 : STA.b $00 : SEP #$20 : BRA .seg_emit
.dir_left
  REP #$20 : LDA.b $00 : SEC : SBC.b $04 : STA.b $00 : SEP #$20 : BRA .seg_emit
.dir_up
  REP #$20 : LDA.b $02 : SEC : SBC.b $04 : STA.b $02 : SEP #$20 : BRA .seg_emit
.dir_down
  REP #$20 : LDA.b $02 : CLC : ADC.b $04 : STA.b $02 : SEP #$20

.seg_emit
  JSR MirrorLight_RoomToScreen : BCC .seg_next
    LDA.b $04 : SEC : SBC.b #$04 : STA.b $04
    LDA.b $05 : SEC : SBC.b #$04 : STA.b $05
    ; Horizontal ($0C >= 4) uses $24 (V-flip ripple); Vertical ($0C < 4) uses $25 (H-flip ripple)
    LDA.b $0C : CMP.b #$04 : BCC .seg_vert
      LDA.b #$32 : STA.b $06
      LDA.b $1A : LSR A : STA.b $0F
      TXA : EOR.b $0F : AND.b #$01 : BEQ +
        LDA.b #$B2 : STA.b $06  ; Pal 1 + V-flip shimmer ripple
+
      LDA.b #$24 : JSR MirrorLight_EmitOam8
      BRA .seg_next
.seg_vert
      LDA.b #$32 : STA.b $06
      LDA.b $1A : LSR A : STA.b $0F
      TXA : EOR.b $0F : AND.b #$01 : BEQ +
        LDA.b #$72 : STA.b $06  ; Pal 1 + H-flip shimmer ripple
+
      LDA.b #$25 : JSR MirrorLight_EmitOam8
.seg_next
  LDA.b $0D : CLC : ADC.b #$08 : STA.b $0D ; step +8 px (continuous zero-gap beam!)
  BCS + : BRL .seg_loop : +

.impact_flare
  ; Final slot: radiant 8-ray impact starburst ($35) at (EndX, EndY)
  CPX.b #36 : BCS .pad_rest
  REP #$20
  LDA.l MirrorLight_EndXLo : STA.b $00
  LDA.l MirrorLight_EndYLo : STA.b $02
  SEP #$20
  JSR MirrorLight_RoomToScreen : BCC .pad_rest
    LDA.b $04 : SEC : SBC.b #$04 : STA.b $04
    LDA.b $05 : SEC : SBC.b #$04 : STA.b $05
    LDA.b #$32 : STA.b $06
    LDA.b $1A : AND.b #$02 : BEQ +
      LDA.b #$F2 : STA.b $06    ; shimmering HV-flip starburst
+
    LDA.b #$35 : JSR MirrorLight_EmitOam8

.pad_rest
  ; Hide all unused allocated OAM slots cleanly offscreen ($F0)
  CPX.b #36 : BCS .done_oam
  LDA.b #$F0 : STA.b $05
  LDA.b #$35 : JSR MirrorLight_EmitOam8
  BRA .pad_rest

.done_oam
  REP #$20
  PLA : STA.b $0E : PLA : STA.b $0C : PLA : STA.b $0A : PLA : STA.b $08
  PLA : STA.b $06 : PLA : STA.b $04 : PLA : STA.b $02 : PLA : STA.b $00
  SEP #$30
  PLB
  RTL
}

; Convert room-local ($00=x16, $02=y16) to screen ($04=sx, $05=sy) using cam ($08,$0A).
; Viewport-clips strictly below top HUD ($22) and above bottom HUD ($D8).
; Out: C=1 visible, C=0 clipped. Preserves X, Y.
MirrorLight_RoomToScreen:
{
  REP #$20
  LDA.b $00 : SEC : SBC.b $08
  BMI .clip : CMP.w #$00F8 : BCS .clip
  STA.b $04
  LDA.b $02 : SEC : SBC.b $0A
  CMP.w #$0022 : BCC .clip
  CMP.w #$00D8 : BCS .clip
  SEP #$20
  STA.b $05
  SEC : RTS
.clip
  SEP #$20
  CLC : RTS
}

; Emit 1 small (8x8) OAM sprite: $04=sx, $05=sy, $06=attr, A=tile.
; Advances X (+1 slot) and Y (+4 bytes).
MirrorLight_EmitOam8:
{
  PHA
  LDA.b $04 : STA.b ($90), Y : INY
  LDA.b $05 : STA.b ($90), Y : INY
  PLA       : STA.b ($90), Y : INY
  LDA.b $06 : STA.b ($90), Y : INY
  PHY : TXY : LDA.b #$00 : STA.b ($92), Y : PLY
  INX
  RTS
}

; =============================================================================
; 9. PRE-BAKED 4BPP SKYLIGHT SHAFT & FLOOR SUN-POOL TILES (10 TILES = 320 B)
; =============================================================================
; Uses ONLY color indices 0 (transparent), 4 (soft golden haze), 5 (shaft body),
; and 6 (solar core) in BG Pal 7 LOW (CGRAM $74..$76).
; In SNES 4bpp planar format:
;   color 4 = 0100b -> bp0=0, bp1=0, bp2=1, bp3=0
;   color 5 = 0101b -> bp0=1, bp1=0, bp2=1, bp3=0
;   color 6 = 0110b -> bp0=0, bp1=1, bp2=1, bp3=0
; Note: bp3 is always $00; bp2 is the union mask of all lit pixels (colors 4|5|6)!
MirrorLight_Gfx4bpp:
  ; Tile 0 -> $132 (!ML_DL): Smooth 45-deg left diagonal feather edge (C4->C5)
  db $07, $00, $03, $00, $01, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00
  db $FF, $00, $7F, $00, $3F, $00, $1F, $00, $0F, $00, $07, $00, $03, $00, $01, $00

  ; Tile 1 -> $133 (!ML_B1): Smooth 45-deg left-inner shaft body (C4->C5->C6)
  db $E0, $1F, $F0, $0F, $F8, $07, $FC, $03, $7E, $01, $3F, $00, $1F, $00, $0F, $00
  db $FF, $00, $FF, $00, $FF, $00, $FF, $00, $FF, $00, $FF, $00, $FF, $00, $FF, $00

  ; Tile 2 -> $134 (!ML_CR): Smooth 45-deg bright solar core (C5->C6->C5)
  db $07, $F8, $03, $FC, $01, $FE, $00, $FF, $00, $FF, $00, $FF, $80, $7F, $C0, $3F
  db $FF, $00, $FF, $00, $FF, $00, $FF, $00, $FF, $00, $FF, $00, $FF, $00, $FF, $00

  ; Tile 3 -> $135 (!ML_B2): Smooth 45-deg right-inner shaft body (C6->C5->C4)
  db $E0, $00, $F0, $00, $F8, $00, $FC, $00, $7E, $80, $3F, $C0, $1F, $E0, $0F, $F0
  db $FF, $00, $FF, $00, $FF, $00, $FF, $00, $FF, $00, $FF, $00, $FF, $00, $FF, $00

  ; Tile 4 -> $136 (!ML_NW): Floor sun-pool rounded corner (V/HV-flip -> SW/SE)
  db $00, $00, $00, $00, $03, $00, $0F, $00, $1C, $03, $38, $07, $30, $0F, $18, $07
  db $00, $00, $07, $00, $1F, $00, $3F, $00, $7F, $00, $FF, $00, $FF, $00, $FF, $00

  ; Tile 5 -> $137 (!ML_TN): Floor sun-pool rounded edge (V-flip -> TS)
  db $00, $00, $00, $00, $00, $00, $FF, $00, $FF, $00, $00, $FF, $00, $FF, $00, $FF
  db $00, $00, $FF, $00, $FF, $00, $FF, $00, $FF, $00, $FF, $00, $FF, $00, $FF, $00

  ; Tile 6 -> $139 (!ML_LW): Floor sun-pool West edge (H-flip -> RE, blends row 7 -> row 8)
  db $18, $07, $18, $07, $18, $07, $18, $07, $18, $07, $18, $07, $18, $07, $18, $07
  db $FF, $00, $FF, $00, $FF, $00, $FF, $00, $FF, $00, $FF, $00, $FF, $00, $FF, $00

  ; Tile 7 -> $13A (!ML_PC): Floor sun-pool radiant solar center core (solid luminous C6)
  db $00, $FF, $00, $FF, $00, $FF, $00, $FF, $00, $FF, $00, $FF, $00, $FF, $00, $FF
  db $FF, $00, $FF, $00, $FF, $00, $FF, $00, $FF, $00, $FF, $00, $FF, $00, $FF, $00

  ; Tile 8 -> $13B (!ML_DR): Smooth 45-deg right diagonal feather edge (C5->C4)
  db $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $80, $00, $C0, $00
  db $00, $00, $80, $00, $C0, $00, $E0, $00, $F0, $00, $F8, $00, $FC, $00, $FE, $00

  ; Tile 9 -> $13D (!ML_MT): Smooth 45-deg left-inner shaft with sunlit floating dust motes
  db $E0, $1F, $F0, $0F, $F8, $07, $FC, $03, $5E, $21, $3F, $00, $1D, $02, $0F, $00
  db $FF, $00, $FF, $00, $FF, $00, $FF, $00, $FF, $00, $FF, $00, $FF, $00, $FF, $00

MirrorLight_Gfx4bppEnd:
assert MirrorLight_Gfx4bppEnd-MirrorLight_Gfx4bpp == 320, "MirrorLight_Gfx4bpp must be 10 tiles"

; 4 custom 4bpp OBJ tiles (128 B) uploaded in Stage 1 to verified-empty OBJ Page 0
; VRAM $4240 ($24/$25) and $4340 ($34/$35) using universal OBJ Pal 1 ($32) & Pal 2 ($34).
MirrorLight_ObjGfx4bpp:
  ; OBJ $24 ($4240): Continuous horizontal glowing golden light beam (8x6px, zero gap)
  db $00, $00, $99, $FF, $20, $DF, $FF, $00, $FF, $00, $04, $FB, $99, $FF, $00, $00
  db $00, $00, $FF, $00, $DF, $00, $00, $00, $00, $00, $FB, $00, $FF, $00, $00, $00

  ; OBJ $25 ($4250): Continuous vertical glowing golden light beam (6x8px, zero gap)
  db $5A, $66, $18, $66, $38, $46, $5A, $66, $5A, $66, $1C, $62, $18, $66, $5A, $66
  db $66, $00, $66, $00, $46, $00, $66, $00, $66, $00, $62, $00, $66, $00, $66, $00

  ; OBJ $34 ($4340): Carved 16x16 Sun-Emblem Receptor NW quadrant (mirrored 4 ways)
  db $3F, $00, $41, $3F, $BE, $73, $BC, $6F, $B8, $6F, $B1, $6E, $B3, $5C, $C7, $78
  db $3F, $00, $7F, $3E, $FF, $70, $FF, $60, $FF, $60, $FE, $60, $FC, $40, $F8, $00

  ; OBJ $35 ($4350): Radiant 8-ray Shield Catch-Flare & Impact Starburst
  db $00, $18, $4A, $52, $18, $24, $3C, $C3, $3C, $C3, $18, $24, $52, $4A, $00, $18
  db $18, $00, $52, $00, $24, $00, $C3, $00, $C3, $00, $24, $00, $4A, $00, $18, $00

MirrorLight_ObjGfx4bppEnd:
assert MirrorLight_ObjGfx4bppEnd-MirrorLight_ObjGfx4bpp == 128, "MirrorLight_ObjGfx4bpp must be 4 tiles"

; 2048-byte (1024-word) blank $01E9 tilemap quadrant for incrementing DMAP0=$01 BG1 clears.
MirrorLight_BlankQuad:
  fillword $01E9 : fill $0800
MirrorLight_BlankQuadEnd:
assert MirrorLight_BlankQuadEnd-MirrorLight_BlankQuad == $0800, "MirrorLight_BlankQuad must be 2048 B"

MirrorLight_Bank70End:
assert pc() <= $70F000, "MirrorLight Bank $70 exceeded $70F000 cap"
print "MirrorLight Bank $70 end:         ", pc
pullpc

; =============================================================================
; Mirror Shield Light-Beam & SNES Color-Math Engine (MECH-07, Bank $20)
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
;       terminator, guarded by Lens_Active==0 && Tempest_State==0 && $0458==0 && ($9B&$80)==0,
;       saving/restoring PPU $98/$99/$9A/$9C/$9D/$9E cleanly.
;   - Case 3 (Dual-Tier Open-Sky Rooms, e.g. $0093-$0096/$00A0/$00A6/$00A7/$00B0):
;       Preserves CGWSEL=$02, CGADSUB=$20 cleanly (zero cloud bleed); supports
;       OAM Sun-Crystal emitters & viewport-clipped OAM reflected beams.
;
; Resides in Bank $20:8900..$20:A8FF after the underworld music extension (0 B Bank $2B/$2C delta).
; Bank $20 mirrors low WRAM and hardware. Entries keep explicit data-bank handling:
;   - Every entry saves/restores caller DBR, uses DBR=$7E for .w low-WRAM,
;     24-bit .l for PPU/DMA regs ($002115/$004300..$004344/$00420B), and 24-bit
;     .l for all code-bank tables and high WRAM/SRAM.
; =============================================================================

!MIRROR_SHIELD_LIGHT_DEFINED = 1

if not(defined("MIRROR_SHIELD_LIGHT_WRAM_DEFINED"))
  !MIRROR_SHIELD_LIGHT_WRAM_DEFINED = 1
  ; Exclusive volatile runtime slice strictly after RocsCape_MantleUploadedTag ($7ECFCA)
  ; and strictly below Lens_HdmaTable ($7ED000). Zero touch to $7F5F82..$7F5FC1.
  MirrorLight_WramStart       = $7ECFCB
  MirrorLight_Magic           = $7ECFCB ; 2B: $4D4C ("ML") cold-init sentinel
  MirrorLight_RoomLo          = $7ECFCD ; 1B: cached room low byte ($A0)
  MirrorLight_RoomHi          = $7ECFCE ; 1B: cached room high byte ($A1)
  MirrorLight_Mode            = $7ECFCF ; 1B: 0=off, 1=Case1(BG1 $22), 2=Case2(Win1 HDMA4), 3=Case3(OAM Sky)
  MirrorLight_Active          = $7ECFD0 ; 1B: 0=off, 1=Mirror Shield catching & reflecting light
  MirrorLight_Dir             = $7ECFD1 ; 1B: beam direction (0=N, 2=S, 4=W, 6=E)
  MirrorLight_LenPx           = $7ECFD2 ; 1B: raycast length in pixels (0..240)
  MirrorLight_EndXLo          = $7ECFD3 ; 2B: beam impact room-local X
  MirrorLight_EndXHi          = $7ECFD4
  MirrorLight_EndYLo          = $7ECFD5 ; 2B: beam impact room-local Y
  MirrorLight_EndYHi          = $7ECFD6
  MirrorLight_HitKind         = $7ECFD7 ; 1B: 0=none, 1=wall, 2=receptor
  MirrorLight_Charge          = $7ECFD8 ; 1B: receptor charge frames (0..24)
  MirrorLight_SolvedMask      = $7ECFD9 ; 1B: cached solved mask synced with $7EF000,X / OOSR2
  MirrorLight_NmiStage        = $7ECFDA ; 1B: 0=idle, 1=tiles, 2..7/9..$12=16x512B BG1 quarter-quads, 8=restore OBJ, $80=live
  MirrorLight_PalLoaded       = $7ECFDB ; 1B: 1 when BG Pal 7 LOW C4..C6 synced
  MirrorLight_HdmaActive      = $7ECFDC ; 1B: 1 while Case-2 HDMA Ch4 ($10) is armed
  MirrorLight_RoomIdx         = $7ECFDD ; 1B: matched MirrorLight_RoomTable index ($FF=none)
  MirrorLight_OriginXLo       = $7ECFDE ; 2B: beam origin room-local X (Link shield)
  MirrorLight_OriginXHi       = $7ECFDF
  MirrorLight_OriginYLo       = $7ECFE0 ; 2B: beam origin room-local Y (Link shield)
  MirrorLight_OriginYHi       = $7ECFE1
  MirrorLight_Flags           = $7ECFE2 ; 1B: flags
  MirrorLight_SourceLit       = $7ECFE3 ; 1B: 1 when current skylight/window gate is open
  MirrorLight_PrevSrcLit      = $7ECFE4 ; 1B: last rendered SourceLit state
  MirrorLight_QuadTop         = $7ECFE5 ; 1B: 0 or 32 (pool_ty & $20)
  MirrorLight_Case2SavedValid = $7ECFE6 ; 1B: 1 if PPU $98/$99/$9A/$9C/$9D/$9E saved
  MirrorLight_Case2SavedPpu   = $7ECFE7 ; 6B: saved $98, $99, $9A, $9C, $9D, $9E
  MirrorLight_ObjUploaded     = $7ECFED ; 1B: 1 when static OBJ $DF & $FA..$FD are loaded
  MirrorLight_WramEnd         = $7ECFEE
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
; Bank $20 $8900..$A8FF, between underworld music and Bunny Hood.
!MirrorLight_InputOffset = 0
while !MirrorLight_InputOffset < $2000
  assert read4($208900+!MirrorLight_InputOffset) == 0, "MirrorLight allocation is occupied in the editable ROM"
  !MirrorLight_InputOffset #= !MirrorLight_InputOffset+4
endwhile
org $208900 ; @manifest-org-bank=$20

MirrorLight_CodeStart:

; =============================================================================
; 1. ROOM CONFIGURATION TABLE (32 BYTES PER ENTRY, TERMINATED BY $FFFF)
; =============================================================================
; Offset +0..+1:   dw room_id
; Offset +2:       db mode (1=Case1 BG1 add $22, 2=Case2 Win1 HDMA4, 3=Case3 Sky OAM)
; Offset +3:       db solved_bit (bitmask in MirrorLight_SolvedMask)
; Offset +4:       db source_kind (0=CeilingSkylight45 from quad_top, 1=NorthWallWindow45,
;                                  2=NorthWallWindowVert, 3=Case3SunCrystalOam)
; Offset +5:       db shaft_layer (0=$EE==0 COLMAPA, 1=$EE==1 COLMAPB, 2=both tiers)
; Offset +6:       db pool_tx (0..60, Tile8 top-left of 4x4 floor sun-pool)
; Offset +7:       db pool_ty (4..60, Tile8 top-left of 4x4 floor sun-pool)
; Offset +8:       db src_tx (0..63, window aperture X for source_kind 1/2)
; Offset +9:       db src_ty (0..63, window aperture Y >= quad_top for source_kind 1/2)
; Offset +10..+11: dw receptor_x (0..511)
; Offset +12..+13: dw receptor_y (0..511)
; Offset +14..+15: dw pool_xmin (0..511)
; Offset +16..+17: dw pool_xmax (0..511)
; Offset +18:      db pool_ymin_div2 (0..255)
; Offset +19:      db pool_ymax_div2 (0..255)
; Offset +20:      db gate_kind (0=AlwaysLit, 1=Room0403, 2=BlastWall_0400_068C,
;                                3=Door0402, 4=LinkedRoomSram)
; Offset +21..+22: dw gate_param (linked room ID for gate_kind==4, else 0)
; Offset +23..+24: dw gate_mask (16-bit flag/door mask)
; Offset +25..+31: 7 reserved pad bytes (0)
MirrorLight_RoomTable:
  ; Entry 0: D8 $0090 1F Entrance Foyer (SE quadrant, quad_top=32 -> spans tx=31->32..48)
  dw $0090 : db $01, $01, $00, $00, 45, 46, 0, 0
  dw $01B0, $0178, $0164, $018C : db ($016C>>1), ($0194>>1), $00 : dw $0000, $0000
  db $00, $00, $00, $00, $00, $00, $00

  ; Entry 1: D8 $0091 1F Shutter Hall (SE quadrant, quad_top=32, East 0x18 Shutter at tx=58,ty=47)
  dw $0091 : db $01, $02, $00, $00, 45, 46, 0, 0
  dw $01B0, $0178, $0164, $018C : db ($016C>>1), ($0194>>1), $00 : dw $0000, $0000
  db $00, $00, $00, $00, $00, $00, $00

  ; Entry 2: D8 $0092 1F Mirror Shield Big Chest Chamber (NE quadrant, quad_top=0)
  dw $0092 : db $01, $04, $00, $00, 46, 22, 0, 0
  dw $0138, $00B8, $016C, $0194 : db ($00AC>>1), ($00D4>>1), $00 : dw $0000, $0000
  db $00, $00, $00, $00, $00, $00, $00

  ; Entry 3: D8 $0093 B1 Fractured Spire — First Open-Sky Room (Case 3 OAM Sun-Crystal)
  ; Link stands on $93 TR south platform (tx=45..50, ty=22..25) and reflects North across
  ; the open-sky chasm (ty=19..21, tile $20 light-passable) onto receptor (47.5, 17).
  dw $0093 : db $03, $08, $03, $00,  0,  0, 0, 0
  dw $017C, $0088, $0168, $0190 : db ($00B4>>1), ($00D4>>1), $00 : dw $0000, $0000
  db $00, $00, $00, $00, $00, $00, $00

  dw $FFFF

; BG1 tilemap constants (Pal 7 LOW = $1C00 | char) using verified-free Slot-4 $EB locals $32..$3D.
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

; 4x4 rounded floor sun-pool pattern (rows 0..3 x cols 0..3 = 16 words)
MirrorLight_FloorPool4x4:
  dw !ML_LW, !ML_PC, !ML_PC, !ML_RE
  dw !ML_LW, !ML_PC, !ML_PC, !ML_RE
  dw !ML_LW, !ML_PC, !ML_PC, !ML_RE
  dw !ML_SW, !ML_TS, !ML_TS, !ML_SE

; =============================================================================
; 2. WRAM COLD-INIT & CLEANUP HELPERS
; =============================================================================

; Ensure MirrorLight WRAM ($7ECFCB..$7ECFED) is cold-initialized once.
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

; Disable Case-2 HDMA Ch4 ($10) and restore PPU $98/$99/$9A/$9C/$9D/$9E (M8/X8, DBR=$7E).
MirrorLight_DisableHdmaCh4:
{
  LDA.l MirrorLight_HdmaActive : BEQ .chk_restore
    LDA.b #$10 : TRB.b $9B
    LDA.b #$00 : STA.l MirrorLight_HdmaActive
.chk_restore
  LDA.l MirrorLight_Case2SavedValid : BEQ .done
    LDA.l MirrorLight_Case2SavedPpu+0 : STA.b $98
    LDA.l MirrorLight_Case2SavedPpu+1 : STA.b $99
    LDA.l MirrorLight_Case2SavedPpu+2 : STA.b $9A
    LDA.l MirrorLight_Case2SavedPpu+3 : STA.b $9C
    LDA.l MirrorLight_Case2SavedPpu+4 : STA.b $9D
    LDA.l MirrorLight_Case2SavedPpu+5 : STA.b $9E
    LDA.b #$00 : STA.l MirrorLight_Case2SavedValid
.done
  RTS
}

; Clear active beam/room state when leaving a skylight room or non-gameplay mode.
; Preserves SolvedMask (synced from $7EF000,X) and ObjUploaded (checked for Stage 8).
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
  STA.l MirrorLight_SourceLit
  STA.l MirrorLight_PrevSrcLit
  STA.l MirrorLight_QuadTop
  LDA.b #$FF
  STA.l MirrorLight_RoomIdx
  RTS
}

; =============================================================================
; 3. ROOM LOOKUP & CASE-1 / CASE-2 SETUP
; =============================================================================

; Lookup current room ($A0/$A1) in 32-byte MirrorLight_RoomTable.
; In:  M8/X8, DBR=$7E.
; Out: C=1 matched (A = entry index 0..N); C=0 not found.
MirrorLight_FindRoom:
{
  REP #$30
  LDX.w #$0000
  LDY.w #$0000
.loop
  LDA.l MirrorLight_RoomTable, X
  CMP.w #$FFFF : BEQ .not_found
  CMP.b $A0 : BEQ .found
  TXA : CLC : ADC.w #$0020 : TAX
  INY
  BRA .loop
.found
  TYA
  SEP #$30
  SEC : RTS
.not_found
  SEP #$30
  CLC : RTS
}

; Open shutters in the current room immediately when solved or re-entered solved.
; Preserves X, Y. In/Out: M8, X unchanged, DBR=$7E.
MirrorLight_OpenRoomShutters:
{
  LDA.w $0468 : BEQ .done
    STZ.b $AE
    LDA.b $AF : CMP.b #$24 : BNE +
      STZ.b $AF
+
    REP #$20
    STZ.w $0468
    STZ.w $068E
    STZ.w $0690
    SEP #$20
    LDA.b #$25 : STA.w $012F
    LDA.b #$05 : STA.b $11
.done
  RTS
}

; Read persistent 16-bit room flags ($7EF000,X or OOSR2) for room A ($A0/$A1).
; In:  M8/X16, DBR=$7E. Out: M16/X16, A = 16-bit flags. Preserves X, Y.
MirrorLight_ReadRoomFlags16:
{
  PHX
  REP #$30
  LDA.b $A0 : ASL A : TAX
  if defined("OOSR_VERSION")
    JSL OOSR2_ReadRoomFlags
  else
    CPX.w #$0250 : BCC +
      LDA.w #$0000 : BRA .done
+
    LDA.l $7EF000, X
  endif
.done
  PLX
  RTS
}

; Persist room secret flag bit $0400 ($0403 & #$40) to $7EF000,X / OOSR2.
; In/Out: M8, X unchanged, DBR=$7E. Preserves X, Y.
MirrorLight_PersistRoomSolved:
{
  PHP : REP #$30 : PHX : PHA
  LDA.b $A0 : ASL A : TAX
  if defined("OOSR_VERSION")
    JSL OOSR2_ReadRoomFlags
    ORA.w #$0400
    JSL OOSR2_WriteRoomFlags
  else
    CPX.w #$0250 : BCS .skip
      LDA.l $7EF000, X
      ORA.w #$0400
      STA.l $7EF000, X
  .skip
  endif
  PLA : PLX : PLP
  RTS
}

; Sync MirrorLight_SolvedMask's solved_bit with persistent room SRAM ($7EF000,X / OOSR2).
; If solved in SRAM on room re-entry, keep $0403 & #$40 set and open any closed shutters.
; If NOT solved in SRAM, clear stale solved_bit in MirrorLight_SolvedMask.
; In:  M8/X16, X = room table offset (idx * 32), DBR=$7E.
; Out: M8/X16, preserves X, Y.
MirrorLight_SyncRoomSolved:
{
  LDA.l MirrorLight_RoomTable+3, X : PHA ; 1,S = solved_bit (8-bit)
  JSR MirrorLight_ReadRoomFlags16        ; M16/X16, A = persistent room flags
  AND.w #$0400 : BEQ .not_solved
    SEP #$20
    PLA
    ORA.l MirrorLight_SolvedMask : STA.l MirrorLight_SolvedMask
    LDA.w $0403 : ORA.b #$40 : STA.w $0403
    JMP MirrorLight_OpenRoomShutters
.not_solved
  SEP #$20
  PLA
  EOR.b #$FF : AND.l MirrorLight_SolvedMask : STA.l MirrorLight_SolvedMask
  RTS
}

; Evaluate room light gate (gate_kind 0..4) for current RoomIdx entry.
; In:  M8/X16, X = room table offset (idx * 32), DBR=$7E.
; Out: M8/X16, A = 1 (lit) or 0 (blocked). Preserves X, Y.
MirrorLight_EvalGate:
{
  LDA.l MirrorLight_RoomTable+20, X
  BEQ .always_lit
  CMP.b #$01 : BEQ .room_0403
  CMP.b #$02 : BEQ .blast_wall
  CMP.b #$03 : BEQ .door_0402
  CMP.b #$04 : BEQ .linked_sram
.unlit
  LDA.b #$00 : RTS
.always_lit
  LDA.b #$01 : RTS

.room_0403
  REP #$20
  LDA.w $0403 : AND.w #$00FF
  AND.l MirrorLight_RoomTable+23, X
  BRA .ret_nz

.blast_wall
  REP #$20
  LDA.w $0400 : ORA.w $068C
  AND.l MirrorLight_RoomTable+23, X
  BRA .ret_nz

.door_0402
  REP #$20
  LDA.w $0402
  AND.l MirrorLight_RoomTable+23, X
.ret_nz
  BEQ .ret_zero
    SEP #$20 : LDA.b #$01 : RTS
.ret_zero
  SEP #$20 : LDA.b #$00 : RTS

.linked_sram
  PHX
  REP #$20
  LDA.l MirrorLight_RoomTable+23, X : PHA ; 1,S = gate_mask
  LDA.l MirrorLight_RoomTable+21, X : ASL A : TAX
  if defined("OOSR_VERSION")
    JSL OOSR2_ReadRoomFlags
  else
    CPX.w #$0250 : BCC +
      LDA.w #$0000 : BRA .g4_masked
+
    LDA.l $7EF000, X
  .g4_masked
  endif
  AND 1,S
  BEQ .g4_zero
    PLA : SEP #$20 : PLX : LDA.b #$01 : RTS
.g4_zero
  PLA : SEP #$20 : PLX : LDA.b #$00 : RTS
}

; Write BG Pal 7 LOW C4..C6 = CGRAM $74..$76 ($7EC3E8..$7EC3ED & $7EC5E8..$7EC5ED).
; In/Out: M8/X8/X16 preserved, DBR=$7E. Preserves X, Y.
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

; Write word A to $7E4000 at (col=$0E, row=$04) if 0 <= col < 64 && 0 <= row < 64.
; In:  M16/X16, DBR=$7E, A=tile word, $04=row, $0E=col. Clobbers Y.
MirrorLight_PlotBg1Word:
{
  PHA
  LDA.b $04 : CMP.w #$0040 : BCS .skip
  LDA.b $0E : CMP.w #$0040 : BCS .skip
  LDA.b $04 : ASL #7 : STA.b $08
  LDA.b $0E : ASL A : ORA.b $08 : TAY
  PLA
  STA.w $4000, Y
  RTS
.skip
  PLA
  RTS
}

; Procedurally populate $7E4000 (BG1 buffer) with blank $01E9 everywhere, then
; build diagonal/vertical skylight/window shaft from quad_top (or src_ty) to pool_ty,
; ending in the rounded 4x4 floor sun-pool at (pool_tx, pool_ty) when SourceLit != 0.
; In:  M8, X16, X = RoomIdx * 32 into MirrorLight_RoomTable, DBR=$7E.
; Out: M8, X preserved? (Note: caller re-derives X if needed). Clobbers $00..$0F, A, X, Y.
MirrorLight_PopulateBg1Buffer:
{
  LDA.l MirrorLight_RoomTable+4, X  : STA.b $0A ; source_kind (0..3)
  LDA.l MirrorLight_RoomTable+6, X  : STA.b $00 ; pool_tx
  LDA.l MirrorLight_RoomTable+7, X  : STA.b $02 ; pool_ty
  AND.b #$20 : STA.l MirrorLight_QuadTop
  LDA.l MirrorLight_RoomTable+8, X  : STA.b $0C ; src_tx
  LDA.l MirrorLight_RoomTable+9, X  : STA.b $06 ; src_ty

  ; Pass 1: Clear all 4096 cells of $7E4000..$7E5FFF to blank $01E9
  REP #$30
  LDA.w #$01E9
  LDY.w #$1FFE
.clr_loop
  STA.w $4000, Y
  DEY : DEY : BPL .clr_loop

  SEP #$20
  LDA.l MirrorLight_SourceLit : BNE + : BRL .exit_m8 : +
  LDA.b $0A : CMP.b #$03 : BCC + : BRL .exit_m8 : +

  ; Expand 8-bit parameters cleanly to 16-bit
  REP #$20
  LDA.b $00 : AND.w #$00FF : STA.b $00 ; pool_tx
  LDA.b $02 : AND.w #$00FF : STA.b $02 ; pool_ty
  LDA.b $0C : AND.w #$00FF : STA.b $0C ; src_tx
  LDA.b $06 : AND.w #$00FF : STA.b $06 ; src_ty
  LDA.b $0A : AND.w #$00FF : STA.b $0A ; source_kind

  ; Determine start_r -> $04: quad_top for CeilingSkylight45 (0), src_ty for Window (1/2)
  LDA.b $0A : BNE .win_start
    LDA.l MirrorLight_QuadTop : AND.w #$00FF : STA.b $04
    BRA .chk_shaft_rows
.win_start
  LDA.b $06 : STA.b $04

.chk_shaft_rows
  LDA.b $04 : CMP.b $02 : BCC .shaft_loop
  BRL .draw_pool

.shaft_loop
  LDA.b $0A : CMP.w #$0002 : BEQ .vert_row

  ; Diagonal 45-deg shaft slice: col_base = pool_tx - (pool_ty - r)
  LDA.b $02 : SEC : SBC.b $04 : STA.b $0E
  LDA.b $00 : SEC : SBC.b $0E : STA.b $0E ; $0E = col_base (signed)

  LDA.w #!ML_DL : JSR MirrorLight_PlotBg1Word
  INC.b $0E
  ; Odd rows use sunlit dust mote tile (!ML_MT), keeping row (pool_ty - 1) solid !ML_B1
  LDA.b $02 : DEC A : CMP.b $04 : BEQ .use_b1
  LDA.b $04 : BIT.w #$0001 : BEQ .use_b1
    LDA.w #!ML_MT : BRA +
.use_b1
  LDA.w #!ML_B1
+
  JSR MirrorLight_PlotBg1Word
  INC.b $0E
  LDA.w #!ML_CR : JSR MirrorLight_PlotBg1Word
  INC.b $0E
  LDA.w #!ML_B2 : JSR MirrorLight_PlotBg1Word
  INC.b $0E
  LDA.w #!ML_DR : JSR MirrorLight_PlotBg1Word
  BRA .next_shaft_row

.vert_row
  ; Straight-south Blind-style window column at col = (src_tx ? src_tx : pool_tx)
  LDA.b $0C : BNE + : LDA.b $00 : + : STA.b $0E
  LDA.w #!ML_LW : JSR MirrorLight_PlotBg1Word : INC.b $0E
  LDA.w #!ML_PC : JSR MirrorLight_PlotBg1Word : INC.b $0E
  LDA.w #!ML_PC : JSR MirrorLight_PlotBg1Word : INC.b $0E
  LDA.w #!ML_RE : JSR MirrorLight_PlotBg1Word

.next_shaft_row
  INC.b $04
  LDA.b $04 : CMP.b $02 : BCS .draw_pool
  BRL .shaft_loop

.draw_pool
  ; Stamp 4x4 rounded floor sun-pool at (pool_tx..+3, pool_ty..+3)
  LDX.w #$0000
  LDA.b $02 : STA.b $04         ; $04 = pool_ty + dr
  LDA.w #$0004 : STA.b $06      ; 4 rows
.pool_row
  LDA.b $00 : STA.b $0E         ; $0E = pool_tx + dc
  LDA.w #$0004 : STA.b $0A      ; 4 cols
.pool_col
  LDA.l MirrorLight_FloorPool4x4, X
  JSR MirrorLight_PlotBg1Word
  INX : INX
  INC.b $0E
  DEC.b $0A : BNE .pool_col
  INC.b $04
  DEC.b $06 : BNE .pool_row

  SEP #$20
.exit_m8
  RTS
}

; Enforce Case-1 S-PPU2 registers (TM=$16, TS=$01, CGWSEL=$02, CGADSUB=$22, COLDATA=$0000)
; and lock BG1 scroll 1:1 to BG2 ($0414=$06) unless Lens of Truth, Tempest Harp, or Lamp owns PPU.
; Keeps BG1 off Subscreen (TS=$00, CGADSUB=$20) while NmiStage != $80 so stale incoming-room
; BG1 VRAM tiles never flash solid white on room entry before all 16 quarter-quadrants stream!
; In/Out: M8/X8 or X16 preserved, DBR=$7E.
MirrorLight_EnforceCase1Ppu:
{
  if defined("SKY_ELEV_WRAM_DEFINED")
    ; Never let SkyElev open-sky 0.5x parallax shift a Mode-1 BG1 skylight shaft/pool!
    LDA.l Elev_Flags : AND.b #$DF : STA.l Elev_Flags
  endif
  if defined("COL21_ITEMS_DEFINED")
    LDA.l Lens_Active : ORA.l Tempest_State : BNE .skip
  endif
  LDA.w $0458 : BNE .skip
    LDA.b #$06 : STA.w $0414    ; promote layer mode -> 6 so camera syncs BG1=BG2
    REP #$20
    LDA.b $E2 : STA.b $E0 : STA.w $0120
    LDA.b $E8 : STA.b $E6 : STA.w $0124
    SEP #$20
    LDA.l MirrorLight_NmiStage : BPL .wait_vram
      LDA.b #$16 : STA.b $1C    ; TM = BG2 | BG3 | OBJ (BG1 off Main)
      LDA.b #$01 : STA.b $1D    ; TS = BG1 ONLY on Subscreen
      LDA.b #$02 : STA.b $99    ; CGWSEL = Subscreen color math, no clip/prevent
      LDA.b #$22 : STA.b $9A    ; CGADSUB = Add Backdrop | BG2 (OBJ=0, BG3=0, No-Half)
      LDA.b #$20 : STA.b $9C    ; COLDATA R=0
      LDA.b #$40 : STA.b $9D    ; COLDATA G=0
      LDA.b #$80 : STA.b $9E    ; COLDATA B=0 (transparent BG1 $01E9 adds +0!)
      RTS
.wait_vram
    LDA.b #$16 : STA.b $1C
    STZ.b $1D                   ; keep BG1 off Subscreen until NmiStage == $80
    LDA.b #$02 : STA.b $99
    LDA.b #$20 : STA.b $9A      ; backdrop-only math while VRAM clears/streams
.skip
  RTS
}

; =============================================================================
; 4. CASE-2 DUAL-TIER ENCLOSED MODE: WINDOW-1 HDMA CH4 ($7ED300, MODE 1 = $01)
; =============================================================================
; Builds a diagonal trapezoidal Window-1 sunlight shaft targeting $2126/$2127
; (WH0/WH1) via HDMA Transfer Mode 1 ($01) with explicit run-length spans and
; $00 terminator. Guarded by Lens_Active==0 && Tempest_State==0 && $0458==0 && ($9B&$80)==0.
; Saves pre-Case-2 $98/$99/$9A/$9C/$9D/$9E and restores cleanly on disable/abort.
; Splits repeat blocks at <= 127 lines inside $7ED300..$7ED3FF (supports height > 96).
; In:  M8/X8 or X16, DBR=$7E, $00=top_left_x, $01=width_px, $02=top_y, $03=height_px.
; Out: M8, X preserved? (restores caller X width). Clobbers $04..$08.
MirrorLight_ApplyCase2Hdma:
{
  if defined("COL21_ITEMS_DEFINED")
    LDA.l Lens_Active : ORA.l Tempest_State : BEQ + : BRL .abort : +
  endif
  LDA.w $0458 : BEQ + : BRL .abort : +
  LDA.b $9B : BIT.b #$80 : BEQ + : BRL .abort : +

  ; Snapshot pre-Case-2 PPU mirrors once before enabling Window-1 color math
  LDA.l MirrorLight_Case2SavedValid : BNE .saved_ok
    LDA.b $98 : STA.l MirrorLight_Case2SavedPpu+0
    LDA.b $99 : STA.l MirrorLight_Case2SavedPpu+1
    LDA.b $9A : STA.l MirrorLight_Case2SavedPpu+2
    LDA.b $9C : STA.l MirrorLight_Case2SavedPpu+3
    LDA.b $9D : STA.l MirrorLight_Case2SavedPpu+4
    LDA.b $9E : STA.l MirrorLight_Case2SavedPpu+5
    LDA.b #$01 : STA.l MirrorLight_Case2SavedValid
.saved_ok

  PHP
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
  ; 2. Per-scanline diagonal shaft (supports heights > 96; chunks <= 127 lines
  ;    while strictly reserving 4 bytes at tail for $01/$FF/$00/$00 terminator).
  LDA.b $03 : BEQ .emit_footer
  STA.b $07                     ; $07 = remaining lines
  LDA.b #$00 : STA.b $04        ; $04 = global row counter 0..height-1
.chunk_loop
  ; Remaining buffer room for pairs: max_pairs = (256 - 4 - 1 - X) >> 1
  REP #$20
  TXA : EOR.w #$FFFF : CLC : ADC.w #$00FC ; 251 - X
  BMI .emit_footer16
  LSR A
  SEP #$20
  BEQ .emit_footer
  CMP.b #$80 : BCC + : LDA.b #$7F : + ; cap at 127 lines per HDMA repeat chunk
  CMP.b $07 : BCC + : LDA.b $07 : +   ; min(rem, max_chunk)
  BEQ .emit_footer
  STA.b $08                     ; $08 = chunk line count (1..127)
  PHA
  LDA.b $07 : SEC : SBC.b $08 : STA.b $07
  PLA
  ORA.b #$80 : STA.l MirrorLight_HdmaTable, X : INX

.row
  LDA.b $04 : LSR A : CLC : ADC.b $00
  BCC + : LDA.b #$FE : +
  STA.b $05 : STA.l MirrorLight_HdmaTable, X : INX
  LDA.b $05 : CLC : ADC.b $01
  BCC + : LDA.b #$FF : +
  STA.l MirrorLight_HdmaTable, X : INX
  INC.b $04
  DEC.b $08 : BNE .row
  LDA.b $07 : BNE .chunk_loop
  BRA .emit_footer

.emit_footer16
  SEP #$20
.emit_footer
  ; 3. Close Window 1 below shaft (1 scanline WH0=$FF, WH1=$00) + $00 HDMA terminator!
  LDA.b #$01 : STA.l MirrorLight_HdmaTable, X : INX
  LDA.b #$FF : STA.l MirrorLight_HdmaTable, X : INX
  LDA.b #$00 : STA.l MirrorLight_HdmaTable, X : INX
  STA.l MirrorLight_HdmaTable, X
  PLP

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

; Test if room-local pixel (bx=$04/$05, by=$06/$07) is blocked by COLMAPA ($7F2000) or COLMAPB ($7F3000) per $EE.
; Passable to light: $00 floor, $20 pit/sky, $08/$09 water, $0C/$1C mask,
; $23-$25 switches, $3B star tile, $E0-$E3 Sky Elevation tiles, and scoped D8 Aether-Glass ($26, $0090..$00B0).
; In:  M8, X8/X16, DBR=$7E, $04/$05=bx(0..511), $06/$07=by(0..511).
; Out: C=1 blocked, C=0 passable. Preserves X, Y.
MirrorLight_IsCellBlocked:
{
  PHP : REP #$30 : PHX
  ; tile_index = ((by & $01F8) << 3) | ((bx & $01F8) >> 3)
  LDA.b $06 : AND.w #$01F8 : ASL #3 : STA.b $08
  LDA.b $04 : AND.w #$01F8 : LSR #3 : ORA.b $08 : TAX
  SEP #$20
  LDA.b $EE : BNE .colmap_b
    LDA.l $7F2000, X
    BRA .got_tile
.colmap_b
    LDA.l $7F3000, X
.got_tile
  PLX
  ; Restore M/X width (still 8-bit A, X back to caller width before PLP) is handled by PLP below;
  ; keep M=8 here so 8-bit CMP checks match tile values cleanly.
  CMP.b #$00 : BEQ .pass        ; $00 normal floor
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
    LDA.b $A1 : BNE .blocked
    LDA.b $A0 : CMP.b #$90 : BCC .blocked
    CMP.b #$B1 : BCC .pass
.blocked
  PLP : SEC : RTS
.pass
  PLP : CLC : RTS
}

; Per-frame Mirror Shield raycast & Sun Receptor update (M8/X8, DBR=$7E).
; Entry: MirrorLight_RoomIdx != $FF.
MirrorLight_TickRaycast:
{
  LDA.l MirrorLight_SourceLit : BNE + : BRL .extinguish : +
  ; Require Mirror Shield ($7EF35A == 3), Human form ($02B2 == 0), grounded ($5D == 0),
  ; not swinging sword ($3C == 0).
  LDA.l $7EF35A : CMP.b #$03 : BEQ + : BRL .extinguish : +
  LDA.w $02B2 : BEQ + : BRL .extinguish : +
  LDA.b $5D : BEQ + : BRL .extinguish : +
  LDA.b $3C : BEQ + : BRL .extinguish : +

  ; Load 32-byte room table byte offset into 16-bit X (= RoomIdx * 32).
  REP #$30
  LDA.l MirrorLight_RoomIdx : AND.w #$00FF : ASL #5 : TAX
  SEP #$20

  ; Gate pool catch on shaft_layer (0=$EE==0, 1=$EE==1, 2=both tiers)
  LDA.l MirrorLight_RoomTable+5, X
  CMP.b #$02 : BEQ .layer_ok
  CMP.b $EE : BEQ .layer_ok
    BRL .extinguish_sep30
.layer_ok

  ; Check whether Link center (room-local X+8, Y+12) stands inside this room's sun-pool.
  REP #$20
  LDA.b $22 : CLC : ADC.w #$0008 : AND.w #$01FF : STA.b $00 ; link_cx
  LDA.b $20 : CLC : ADC.w #$000C : AND.w #$01FF : STA.b $02 ; link_cy

  ; Bounds check against 32-byte room table sun-pool rect
  LDA.b $00
  CMP.l MirrorLight_RoomTable+14, X : BCS + : BRL .extinguish16 : +
  CMP.l MirrorLight_RoomTable+16, X : BCC + : BRL .extinguish16 : +
  LDA.b $02 : LSR A
  SEP #$20
  CMP.l MirrorLight_RoomTable+18, X : BCS + : BRL .extinguish_sep30 : +
  CMP.l MirrorLight_RoomTable+19, X : BCC + : BRL .extinguish_sep30 : +

  ; Link IS in the skylight sun-pool with Mirror Shield equipped!
  LDA.b #$01 : STA.l MirrorLight_Active
  ; Load receptor (rx, ry) into ($0A, $0C) and save solved_bit in $01 while X = room offset
  REP #$20
  LDA.l MirrorLight_RoomTable+10, X : STA.b $0A
  LDA.l MirrorLight_RoomTable+12, X : STA.b $0C
  SEP #$20
  LDA.l MirrorLight_RoomTable+3, X : STA.b $01 ; $01 = solved_bit

  ; Now switch to M8/X8 and load dir index (0=U, 2=D, 4=L, 6=R) for 24-bit ADC.l ..., X!
  SEP #$10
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

  ; Check COLMAPA/B wall collision (per $EE, passing floor/$20/water/$E0-$E3/scoped $26 glass)
  JSR MirrorLight_IsCellBlocked : BCS .hit_wall

  LDA.b $0E : CMP.b #240 : BCC .step_loop
  BRA .store_end

.hit_receptor16
  SEP #$20
  LDA.b $0E : CLC : ADC.b #$08 : STA.b $0E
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
      AND.b #$07 : BNE .chk_solve
        LDA.b #$31 : STA.w $012E ; SFX2.31 crystalline shimmer
.chk_solve
      LDA.l MirrorLight_Charge : CMP.b #!MirrorLight_ChargeMax : BCC .done
        ; Just reached full charge -> latch solved bit + persist $7EF000,X + reward!
        LDA.l MirrorLight_SolvedMask : BIT.b $01 : BNE .already_max
          ORA.b $01 : STA.l MirrorLight_SolvedMask
          LDA.w $0403 : ORA.b #$40 : STA.w $0403 ; room secret latch
          JSR MirrorLight_PersistRoomSolved
          LDA.b #$1B : STA.w $012F               ; SFX3.1B secret solved chime!
          JSR MirrorLight_OpenRoomShutters
.already_max
  RTS

.extinguish16
  SEP #$20
.extinguish_sep30
  SEP #$10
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
  BRL .same_room

.room_changed
  JSR MirrorLight_ResetRoomState
  LDA.b $A0 : STA.l MirrorLight_RoomLo
  LDA.b $A1 : STA.l MirrorLight_RoomHi

  JSR MirrorLight_FindRoom : BCS .matched_room
    ; Left into a non-light room: restore vanilla static OBJ tiles if previously loaded
    LDA.l MirrorLight_ObjUploaded : BEQ +
      LDA.b #$08 : STA.l MirrorLight_NmiStage
+
    BRL .done
.matched_room
  STA.l MirrorLight_RoomIdx
  REP #$30
  AND.w #$00FF : ASL #5 : TAX   ; X = room table offset (16-bit)
  SEP #$20                      ; M8, X16
  LDA.l MirrorLight_RoomTable+2, X : STA.l MirrorLight_Mode
  JSR MirrorLight_SyncRoomSolved
  JSR MirrorLight_EvalGate
  STA.l MirrorLight_SourceLit
  STA.l MirrorLight_PrevSrcLit
  SEP #$30

  LDA.l MirrorLight_Mode
  CMP.b #$01 : BNE .chk_mode2_init
    ; Case 1: Enclosed single-tier skylight/window room
    REP #$10
    LDA.l MirrorLight_RoomIdx
    REP #$20 : AND.w #$00FF : ASL #5 : TAX : SEP #$20
    JSR MirrorLight_PopulateBg1Buffer
    SEP #$10
    JSR MirrorLight_LoadPalette
    LDA.b #$01 : STA.l MirrorLight_NmiStage ; arm VBlank NMI Stages 1..$12 -> $80
    JSR MirrorLight_EnforceCase1Ppu
    BRA .same_room

.chk_mode2_init
  ; Case 2 / Case 3: ensure static OBJ tiles ($FA..$FD & $DF) upload in Stage 1
  LDA.l MirrorLight_ObjUploaded : BNE .same_room
    LDA.b #$01 : STA.l MirrorLight_NmiStage

.same_room
  LDA.l MirrorLight_Mode : BNE + : BRL .done : +

  ; Live gate polling (supports bombing exploding walls or dynamic shutters/switches)
  REP #$30
  LDA.l MirrorLight_RoomIdx : AND.w #$00FF : ASL #5 : TAX
  SEP #$20
  JSR MirrorLight_EvalGate
  STA.l MirrorLight_SourceLit
  CMP.l MirrorLight_PrevSrcLit : BEQ .gate_unchanged
    STA.l MirrorLight_PrevSrcLit
    LDA.l MirrorLight_Mode : CMP.b #$01 : BNE .gate_not_m1
      JSR MirrorLight_PopulateBg1Buffer
      LDA.b #$02 : STA.l MirrorLight_NmiStage ; re-clear & re-stream BG1 Stages 2..7
      BRA .gate_unchanged
.gate_not_m1
    LDA.l MirrorLight_SourceLit : BNE .gate_unchanged
      SEP #$10
      JSR MirrorLight_DisableHdmaCh4
.gate_unchanged
  ; Re-derive 16-bit room table offset unconditionally (PopulateBg1Buffer clobbers X;
  ; DisableHdmaCh4 runs after SEP #$10) so RoomIdx >= 8 (>256B) and gate transitions stay safe.
  REP #$30
  LDA.l MirrorLight_RoomIdx : AND.w #$00FF : ASL #5 : TAX
  SEP #$20
  ; Keep solved MirrorLight shutters open if vanilla intra-room quadrant scroll
  ; ($0289F8) incremented $0468 (e.g. $92 TR->BR or $93 TR->BR after solving).
  LDA.l MirrorLight_RoomTable+3, X
  AND.l MirrorLight_SolvedMask : BEQ .shutter_ok
    LDA.w $0468 : BEQ .shutter_ok
      JSR MirrorLight_OpenRoomShutters
.shutter_ok
  SEP #$30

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
    BRL .done

.chk_mode2_tick
  CMP.b #$02 : BNE .mode3_tick
    ; Case 2 (Dual-Tier Enclosed): dynamic screen-anchored Window-1 HDMA Ch4
    LDA.l MirrorLight_SourceLit : BEQ .mode2_skip_hdma
      LDA.b #$48 : STA.b $00      ; default screen top_left_x
      LDA.b #$28 : STA.b $01      ; width 40 px
      LDA.b #$38 : STA.b $02      ; top_y 56
      LDA.b #$48 : STA.b $03      ; height 72 scanlines
      JSR MirrorLight_ApplyCase2Hdma
      BRA .mode2_ray
.mode2_skip_hdma
    JSR MirrorLight_DisableHdmaCh4
.mode2_ray
    JSR MirrorLight_TickRaycast
    BRA .done

.mode3_tick
  ; Case 3 (Dual-Tier Open-Sky): never touch CGWSEL/CGADSUB ($02/$20); OAM raycast only!
  JSR MirrorLight_TickRaycast
  BRA .done

.transition_hold
  LDA.b #$00 : STA.l MirrorLight_Active
  LDA.b $11
  CMP.b #$01 : BEQ .done        ; intra-room scroll stays in same room (no re-upload!)
  CMP.b #$05 : BEQ .done
  CMP.b #$16 : BEQ .done
    LDA.b #$FF : STA.l MirrorLight_RoomLo : STA.l MirrorLight_RoomHi
    LDA.b #$00 : STA.l MirrorLight_NmiStage : STA.l MirrorLight_PalLoaded
  BRA .done

.leave
  JSR MirrorLight_DisableHdmaCh4
  LDA.b $10 : CMP.b #$0E : BNE .full_clear
    LDA.b #$00 : STA.l MirrorLight_Active : STA.l MirrorLight_PalLoaded
    BRA .done
.full_clear
  JSR MirrorLight_ResetRoomState
  LDA.b #$FF : STA.l MirrorLight_RoomLo : STA.l MirrorLight_RoomHi
  LDA.l MirrorLight_ObjUploaded : BEQ .done
    LDA.b #$08 : STA.l MirrorLight_NmiStage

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
; Stage 1: Upload 128 B OBJ ($FA..$FD -> $4FA0) + 32 B sparkle ($DF -> $4DF0) cleanly
;          outside $7EBD40 (GFX_ITEMGET), plus 320 B BG1 skylight tiles ($3320/$3390/$33D0)
;          when Mode == 1.
; Stages 2..7, 9..$12: Direct 8-row x 64 B (= 512 B, ~4.8 scanlines, ZERO scan, 0 overrun!)
;          DMA0 stream from $7E4000..$7E5FFF -> BG1 VRAM $1000..$1FFF (16 quarter-quadrants;
;          skips stage $08 so $08 stays reserved for vanilla OBJ restore on exit).
; Stage 8: Restore exact vanilla 4bpp OBJ bytes ($FA..$FD -> $4FA0, $DF -> $4DF0) on exit.
MirrorLight_NmiUpload:
{
  LDA.l MirrorLight_NmiStage : BEQ .fast_exit
  BMI .fast_exit
  CMP.b #$08 : BNE .not_stage8
  ; Stage 8 restores dungeon OBJ tiles on room/overworld exit ($10 >= $06);
  ; on Boot/Title/FileSelect ($00..$05), drop stale Stage 8 without DMA.
  LDA.l $7E0010 : CMP.b #$06 : BCS .run
    LDA.b #$00 : STA.l MirrorLight_NmiStage : STA.l MirrorLight_ObjUploaded
    RTL
.not_stage8
  LDA.l $7E0010 : CMP.b #$07 : BEQ .run
.fast_exit
  RTL

.run
  PHP : PHB : PHA
  REP #$10 : PHX : PHY
  SEP #$20
  LDA.b #$00 : PHA : PLB        ; DBR=$00 for fast PPU/DMA0 writes
  if defined("NMI_ARBITER_DEFINED")
    REP #$20 : LDA.w #512 : JSL NmiArbiter_TrySpend|$800000 : SEP #$20
    BCC +
      BRL .yield_exit
    +
    LDA.b #$01 : STA.l Nmi_CustomDmaUsed
  endif
  LDA.b #$80 : STA.w $2115      ; VMAIN increment by 1 word after high byte

  LDA.l MirrorLight_NmiStage
  CMP.b #$01 : BEQ .stage1_tiles
  CMP.b #$08 : BNE + : BRL .stage8_restore_obj : +
  BRL .stage_bg1_quarter_quad

.stage1_tiles
  ; Upload custom static OBJ tiles: $FA..$FD (128 B -> $4FA0) and $DF sparkle (32 B -> $4DF0)
  LDA.b #$01 : STA.w $4300
  LDA.b #$18 : STA.w $4301
  LDA.b #(MirrorLight_ObjGfx4bpp>>16) : STA.w $4304

  LDX.w #$4FA0 : STX.w $2116
  LDX.w #MirrorLight_ObjGfx4bpp : STX.w $4302
  LDX.w #$0080 : STX.w $4305
  LDA.b #$01 : STA.w $420B

  LDX.w #$4DF0 : STX.w $2116
  LDX.w #MirrorLight_SparkleGfx4bpp : STX.w $4302
  LDX.w #$0020 : STX.w $4305
  LDA.b #$01 : STA.w $420B

  LDA.b #$01 : STA.l MirrorLight_ObjUploaded

  ; Only Mode 1 (Case 1 BG1 light shaft) uploads BG1 tiles and clears BG1 VRAM
  LDA.l MirrorLight_Mode : CMP.b #$01 : BEQ .stage1_bg1
    LDA.b #$80 : STA.l MirrorLight_NmiStage
    BRL .restore_dma

.stage1_bg1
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

.stage_bg1_quarter_quad
  ; Map stage ($02..$07 -> slot 0..5, $09..$12 -> slot 6..15)
  CMP.b #$02 : BCC .bad_stage
  CMP.b #$08 : BCC .idx_low
  CMP.b #$13 : BCS .bad_stage
    DEC A                       ; $09..$12 -> $08..$11 -> after SBC #$02 becomes 6..15
.idx_low
  SEC : SBC.b #$02              ; A = slot 0..15
  PHA                           ; save slot 0..15
  REP #$20
  AND.w #$00FF : ASL A : TAX    ; X16 = slot * 2
  LDA.l MirrorLight_QuarterQuadVram, X : TAY ; Y16 = VRAM word base ($1000..$1F00)
  LDA.l MirrorLight_QuarterQuadWram, X : TAX ; X16 = $7E WRAM byte base ($4000..$5C40)
  SEP #$20

  LDA.b $00 : PHA               ; preserve caller DP $00
  LDA.b #$01 : STA.w $4300      ; DMA0: 2-reg word write (VMDATAL/H)
  LDA.b #$18 : STA.w $4301      ; $2118
  LDA.b #$7E : STA.w $4304      ; bank $7E
  LDA.b #$08 : STA.b $00        ; 8 rows x 64 B = 512 B (~4.8 scanlines, 0 overrun!)
.qq_row
  STY.w $2116
  STX.w $4302
  LDA.b #$40 : STA.w $4305
  STZ.w $4306
  LDA.b #$01 : STA.w $420B
  REP #$20
  TXA : CLC : ADC.w #$0080 : TAX
  TYA : CLC : ADC.w #$0020 : TAY
  SEP #$20
  DEC.b $00 : BNE .qq_row

  PLA : STA.b $00               ; restore DP $00
  PLA                           ; restore slot 0..15
  REP #$20 : AND.w #$00FF : TAX : SEP #$20
  LDA.l MirrorLight_QuarterQuadNext, X
  STA.l MirrorLight_NmiStage
  BRL .restore_dma

.bad_stage
  LDA.b #$80 : STA.l MirrorLight_NmiStage
  BRL .restore_dma

.stage8_restore_obj
  LDA.b #$01 : STA.w $4300
  LDA.b #$18 : STA.w $4301
  LDA.b #(MirrorLight_VanillaObjRestore>>16) : STA.w $4304

  LDX.w #$4FA0 : STX.w $2116
  LDX.w #MirrorLight_VanillaObjRestore : STX.w $4302
  LDX.w #$0080 : STX.w $4305
  LDA.b #$01 : STA.w $420B

  LDX.w #$4DF0 : STX.w $2116
  LDX.w #(MirrorLight_VanillaObjRestore+$0080) : STX.w $4302
  LDX.w #$0020 : STX.w $4305
  LDA.b #$01 : STA.w $420B

  LDA.b #$00
  STA.l MirrorLight_ObjUploaded
  STA.l MirrorLight_NmiStage

.restore_dma
  LDA.b #$01 : STA.w $4300
  LDA.b #$18 : STA.w $4301
  LDA.b #$7E : STA.w $4304
  LDX.w $0ADC : STX.w $4302

.yield_exit
  REP #$10 : PLY : PLX
  SEP #$20 : PLA : PLB : PLP
  RTL
}

MirrorLight_QuarterQuadVram:
  dw $1000, $1100, $1200, $1300
  dw $1400, $1500, $1600, $1700
  dw $1800, $1900, $1A00, $1B00
  dw $1C00, $1D00, $1E00, $1F00
MirrorLight_QuarterQuadWram:
  dw $4000, $4400, $4800, $4C00
  dw $4040, $4440, $4840, $4C40
  dw $5000, $5400, $5800, $5C00
  dw $5040, $5440, $5840, $5C40
MirrorLight_QuarterQuadNext:
  db $03, $04, $05, $06, $07, $09, $0A, $0B
  db $0C, $0D, $0E, $0F, $10, $11, $12, $80

; =============================================================================
; 8. POST-ANCILLA OAM RENDERER (RECEPTOR + CATCH FLARE + REFLECTED BEAM)
; =============================================================================
; Called from GustJar_LinkPoseOamHook (M8/X8, DBR=$0D).
; Preserves $00..$0F, DBR, M8/X8. Budget: <= 36 OAM slots, viewport-clipped!
; Uses dedicated static OBJ tiles $FA (H-beam), $FB (V-beam), $FC (Receptor),
; $FD (Catch/Impact starburst), $DF (Altar sparkle). Zero touch to $7EBD40!
MirrorLight_RenderOam:
{
  LDA.l MirrorLight_Magic : CMP.b #(!MirrorLight_MagicWord&$FF) : BNE .fast_exit
  LDA.l MirrorLight_Mode : BEQ .fast_exit
  LDA.l $7E0010 : CMP.b #$07 : BNE .fast_exit
  ; Only render in same-room submodules ($00 gameplay, $01 intra-room scroll,
  ; $05 shutter, $16 pegs). Never emit stale/wrapped OAM or claim 36 Region-A
  ; slots during inter-room transitions ($02 door, $06/$0E/$11 stairs, $07 fall,
  ; $14 pit recovery, $15 warp).
  LDA.l $7E0011
  BEQ .draw_start
  CMP.b #$01 : BEQ .draw_start
  CMP.b #$05 : BEQ .draw_start
  CMP.b #$16 : BEQ .draw_start
.fast_exit
  RTL

.draw_start
  PHB
  REP #$20
  LDA.b $00 : PHA : LDA.b $02 : PHA : LDA.b $04 : PHA : LDA.b $06 : PHA
  LDA.b $08 : PHA : LDA.b $0A : PHA : LDA.b $0C : PHA : LDA.b $0E : PHA
  SEP #$30
  LDA.b #$7E : PHA : PLB

  LDA.b #$90
  JSL !MirrorLight_OamAllocA
  LDX.b #$00                    ; X = OAM slot index (0..35)
  LDY.b #$00                    ; Y = OAM byte offset (0..140)

  REP #$20
  LDA.b $E2 : AND.w #$01FF : STA.b $08 ; cam_local_x
  LDA.b $E8 : AND.w #$01FF : STA.b $0A ; cam_local_y
  SEP #$20

  ; --- A. Draw 16x16 Carved Sun-Emblem Receptor (4 mirrored 8x8 quadrants of tile $FC) ---
  LDA.l MirrorLight_RoomIdx : CMP.b #$FF : BNE + : BRL .chk_beam : +
  PHX                           ; save 8-bit OAM slot X
  REP #$30
  AND.w #$00FF : ASL #5 : TAX   ; X16 = room table offset
  LDA.l MirrorLight_RoomTable+10, X : STA.b $00 ; receptor_x
  LDA.l MirrorLight_RoomTable+12, X : STA.b $02 ; receptor_y
  SEP #$20
  LDA.l MirrorLight_RoomTable+3, X : STA.b $0C  ; solved_bit
  SEP #$10
  PLX                           ; restore 8-bit OAM slot X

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

  ; Quadrant NW: (rec_sx - 8, rec_sy - 8), normal (clip if rec_sx < 8 to prevent X wrap)
  LDA.b $0D : CMP.b #$08 : BCC .rec_ne
    SEC : SBC.b #$08 : STA.b $04
    LDA.b $0E : SEC : SBC.b #$08 : STA.b $05
    LDA.b $0F : STA.b $06
    LDA.b #$FC : JSR MirrorLight_EmitOam8

.rec_ne
  ; Quadrant NE: (rec_sx, rec_sy - 8), H-flip ($40)
  LDA.b $0D : STA.b $04
  LDA.b $0E : SEC : SBC.b #$08 : STA.b $05
  LDA.b $0F : ORA.b #$40 : STA.b $06
  LDA.b #$FC : JSR MirrorLight_EmitOam8

  ; Quadrant SW: (rec_sx - 8, rec_sy), V-flip ($80) (clip if rec_sx < 8)
  LDA.b $0D : CMP.b #$08 : BCC .rec_se
    SEC : SBC.b #$08 : STA.b $04
    LDA.b $0E : STA.b $05
    LDA.b $0F : ORA.b #$80 : STA.b $06
    LDA.b #$FC : JSR MirrorLight_EmitOam8

.rec_se
  ; Quadrant SE: (rec_sx, rec_sy), HV-flip ($C0)
  LDA.b $0D : STA.b $04
  LDA.b $0E : STA.b $05
  LDA.b $0F : ORA.b #$C0 : STA.b $06
  LDA.b #$FC : JSR MirrorLight_EmitOam8

  ; --- A2. Case-3 Open-Sky OAM Radiant Sun-Crystal Emitter (when SourceLit != 0) ---
.chk_emitter
  LDA.l MirrorLight_SourceLit : BNE + : BRL .chk_beam : +
  LDA.l MirrorLight_Mode : CMP.b #$03 : BEQ + : BRL .chk_beam : +
  LDA.l MirrorLight_RoomIdx : CMP.b #$FF : BNE + : BRL .chk_beam : +
  PHX                           ; save 8-bit OAM slot X
  REP #$30
  AND.w #$00FF : ASL #5 : TAX   ; X16 = room table offset
  LDA.l MirrorLight_RoomTable+14, X : CLC : ADC.l MirrorLight_RoomTable+16, X : LSR A : STA.b $00
  LDA.l MirrorLight_RoomTable+18, X : AND.w #$00FF : STA.b $02
  LDA.l MirrorLight_RoomTable+19, X : AND.w #$00FF : CLC : ADC.b $02 : STA.b $02
  SEP #$30
  PLX                           ; restore 8-bit OAM slot X

  JSR MirrorLight_RoomToScreen : BCS + : BRL .chk_beam : +
  LDA.b $04 : STA.b $0D         ; emit_sx
  LDA.b $05 : STA.b $0E         ; emit_sy

  LDA.l MirrorLight_Active : BNE .emit_active
    ; Center blazing solar core ($FD, shimmering HV-flip)
    LDA.b $0D : CMP.b #$04 : BCC .emit_core_skip
    SEC : SBC.b #$04 : STA.b $04
    LDA.b $0E : SEC : SBC.b #$04 : STA.b $05
    LDA.b #$32 : STA.b $06
    LDA.b $1A : AND.b #$04 : BEQ +
      LDA.b #$F2 : STA.b $06
+
    LDA.b #$FD : JSR MirrorLight_EmitOam8
.emit_core_skip
    LDA.b $1A : LSR #3 : AND.b #$03 : CLC : ADC.b #$06 : STA.b $0F ; radius 6..9 px
    LDA.b #$FD : STA.b $0C      ; golden starburst corona rays
    BRA .emit_corona

.emit_active
    LDA.b #$0B : STA.b $0F      ; 11 px corner frame around Link on dais
    LDA.b #$DF : STA.b $0C      ; clean golden altar sparkles ($DF static VRAM $4DF0!)

.emit_corona
  ; NW & SW flares (left x = emit_sx - radius - 4; skip on borrow to avoid right-edge wrap)
  LDA.b $0D : SEC : SBC.b $0F : BCC .corona_right
  SEC : SBC.b #$04 : BCC .corona_right
  STA.b $04
  LDA.b #$32 : STA.b $06
  LDA.b $0E : SEC : SBC.b $0F : SEC : SBC.b #$04 : STA.b $05
  LDA.b $0C : JSR MirrorLight_EmitOam8
  LDA.b #$B2 : STA.b $06
  LDA.b $0E : CLC : ADC.b $0F : SEC : SBC.b #$04 : STA.b $05
  LDA.b $0C : JSR MirrorLight_EmitOam8
.corona_right
  ; NE & SE flares (right x = emit_sx + radius - 4; skip if >= $F8 or carry)
  LDA.b $0D : CLC : ADC.b $0F : BCS .chk_beam
  SEC : SBC.b #$04 : CMP.b #$F8 : BCS .chk_beam
  STA.b $04
  LDA.b #$72 : STA.b $06
  LDA.b $0E : SEC : SBC.b $0F : SEC : SBC.b #$04 : STA.b $05
  LDA.b $0C : JSR MirrorLight_EmitOam8
  LDA.b #$F2 : STA.b $06
  LDA.b $0E : CLC : ADC.b $0F : SEC : SBC.b #$04 : STA.b $05
  LDA.b $0C : JSR MirrorLight_EmitOam8

  ; --- B. Draw Mirror Shield Catch-Flare + Continuous Golden Light Beam ---
.chk_beam
  LDA.l MirrorLight_Active : BNE + : BRL .pad_rest : +

  ; Shield Catch-Flare starburst ($FD) at (OriginX, OriginY)
  REP #$20
  LDA.l MirrorLight_OriginXLo : STA.b $00
  LDA.l MirrorLight_OriginYLo : STA.b $02
  SEP #$20
  JSR MirrorLight_RoomToScreen : BCC .beam_segs
    LDA.b $04 : CMP.b #$04 : BCC .beam_segs
    SEC : SBC.b #$04 : STA.b $04
    LDA.b $05 : SEC : SBC.b #$04 : STA.b $05
    LDA.b #$32
    BIT.b $1A : BVC +
      EOR.b #$C0
+
    STA.b $06
    LDA.b #$FD : JSR MirrorLight_EmitOam8

.beam_segs
  ; Tile continuous 8x8 glowing beam strips ($FA H / $FB V) every 8 px (ZERO GAPS!)
  LDA.l MirrorLight_Dir : AND.b #$06 : STA.b $0C
  LDA.b #$04 : STA.b $0D
  LDA.l MirrorLight_LenPx : STA.b $0E

.seg_loop
  CPX.b #35 : BCC + : BRL .impact_flare : +
  LDA.b $0D : CMP.b $0E : BCC + : BRL .impact_flare : +

  REP #$20
  LDA.l MirrorLight_OriginXLo : STA.b $00
  LDA.l MirrorLight_OriginYLo : STA.b $02
  LDA.b $0D : AND.w #$00FF : STA.b $04
  SEP #$20
  LDA.b $0C
  BEQ .dir_up
  CMP.b #$02 : BEQ .dir_down
  CMP.b #$04 : BEQ .dir_left
  REP #$20 : LDA.b $00 : CLC : ADC.b $04 : STA.b $00 : SEP #$20 : BRA .seg_emit
.dir_left
  REP #$20 : LDA.b $00 : SEC : SBC.b $04 : STA.b $00 : SEP #$20 : BRA .seg_emit
.dir_up
  REP #$20 : LDA.b $02 : SEC : SBC.b $04 : STA.b $02 : SEP #$20 : BRA .seg_emit
.dir_down
  REP #$20 : LDA.b $02 : CLC : ADC.b $04 : STA.b $02 : SEP #$20

.seg_emit
  JSR MirrorLight_RoomToScreen : BCC .seg_next
    LDA.b $04 : CMP.b #$04 : BCC .seg_next
    SEC : SBC.b #$04 : STA.b $04
    LDA.b $05 : SEC : SBC.b #$04 : STA.b $05
    LDA.b $0C : CMP.b #$04 : BCC .seg_vert
      LDA.b #$32 : STA.b $06
      LDA.b $1A : LSR A : STA.b $0F
      TXA : EOR.b $0F : AND.b #$01 : BEQ +
        LDA.b #$B2 : STA.b $06
+
      LDA.b #$FA : JSR MirrorLight_EmitOam8
      BRA .seg_next
.seg_vert
      LDA.b #$32 : STA.b $06
      LDA.b $1A : LSR A : STA.b $0F
      TXA : EOR.b $0F : AND.b #$01 : BEQ +
        LDA.b #$72 : STA.b $06
+
      LDA.b #$FB : JSR MirrorLight_EmitOam8
.seg_next
  LDA.b $0D : CLC : ADC.b #$08 : STA.b $0D
  BCS + : BRL .seg_loop : +

.impact_flare
  CPX.b #36 : BCS .pad_rest
  REP #$20
  LDA.l MirrorLight_EndXLo : STA.b $00
  LDA.l MirrorLight_EndYLo : STA.b $02
  SEP #$20
  JSR MirrorLight_RoomToScreen : BCC .pad_rest
    LDA.b $04 : CMP.b #$04 : BCC .pad_rest
    SEC : SBC.b #$04 : STA.b $04
    LDA.b $05 : SEC : SBC.b #$04 : STA.b $05
    LDA.b #$32 : STA.b $06
    LDA.b $1A : AND.b #$02 : BEQ +
      LDA.b #$F2 : STA.b $06
+
    LDA.b #$FD : JSR MirrorLight_EmitOam8

.pad_rest
  CPX.b #36 : BCS .done_oam
  LDA.b #$F0 : STA.b $05
  LDA.b #$FD : JSR MirrorLight_EmitOam8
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

; 4 custom 4bpp OBJ tiles (128 B) uploaded in Stage 1 to static Page-0 OBJ VRAM
; $4FA0..$4FDF ($FA/$FB/$FC/$FD) using universal OBJ Pal 1 ($32) & Pal 2 ($34).
MirrorLight_ObjGfx4bpp:
  ; OBJ $FA ($4FA0): Continuous horizontal glowing golden light beam (8x6px, zero gap)
  db $00, $00, $99, $FF, $20, $DF, $FF, $00, $FF, $00, $04, $FB, $99, $FF, $00, $00
  db $00, $00, $FF, $00, $DF, $00, $00, $00, $00, $00, $FB, $00, $FF, $00, $00, $00

  ; OBJ $FB ($4FB0): Continuous vertical glowing golden light beam (6x8px, zero gap)
  db $5A, $66, $18, $66, $38, $46, $5A, $66, $5A, $66, $1C, $62, $18, $66, $5A, $66
  db $66, $00, $66, $00, $46, $00, $66, $00, $66, $00, $62, $00, $66, $00, $66, $00

  ; OBJ $FC ($4FC0): Carved 16x16 Sun-Emblem Receptor NW quadrant (mirrored 4 ways)
  db $3F, $00, $41, $3F, $BE, $73, $BC, $6F, $B8, $6F, $B1, $6E, $B3, $5C, $C7, $78
  db $3F, $00, $7F, $3E, $FF, $70, $FF, $60, $FF, $60, $FE, $60, $FC, $40, $F8, $00

  ; OBJ $FD ($4FD0): Radiant 8-ray Shield Catch-Flare & Impact Starburst
  db $00, $18, $4A, $52, $18, $24, $3C, $C3, $3C, $C3, $18, $24, $52, $4A, $00, $18
  db $18, $00, $52, $00, $24, $00, $C3, $00, $C3, $00, $24, $00, $4A, $00, $18, $00

MirrorLight_ObjGfx4bppEnd:
assert MirrorLight_ObjGfx4bppEnd-MirrorLight_ObjGfx4bpp == 128, "MirrorLight_ObjGfx4bpp must be 4 tiles"

; OBJ $DF ($4DF0): Clean 4-point golden altar sparkle (32 B, replaces CHR $8D)
MirrorLight_SparkleGfx4bpp:
  db $18, $00, $00, $18, $3C, $18, $BD, $7E, $BD, $7E, $3C, $18, $00, $18, $18, $00
  db $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00
assert pc()-MirrorLight_SparkleGfx4bpp == 32, "MirrorLight_SparkleGfx4bpp must be 32 B"

; Exact vanilla 4bpp restore bytes extracted from oos168.sfc GFX_7A ($119A00)
; for Stage 8 room exit: tiles $FA..$FD (128 B -> $4FA0) + $DF (32 B -> $4DF0).
MirrorLight_VanillaObjRestore:
  ; $FA (GFX_7A+$3A)
  db $05, $06, $0D, $06, $1E, $07, $37, $0B, $38, $00, $00, $00, $00, $00, $00, $00
  db $06, $00, $0E, $00, $17, $00, $2F, $00, $38, $00, $00, $00, $00, $00, $00, $00
  ; $FB (GFX_7A+$3B)
  db $A0, $60, $B0, $60, $78, $E0, $EC, $D0, $1C, $00, $00, $00, $00, $00, $00, $00
  db $60, $00, $70, $00, $E8, $00, $F4, $00, $1C, $00, $00, $00, $00, $00, $00, $00
  ; $FC (GFX_7A+$3C)
  db $3D, $06, $05, $06, $06, $07, $0F, $03, $0E, $00, $0A, $04, $06, $00, $00, $00
  db $3E, $00, $06, $00, $07, $00, $0B, $00, $0A, $00, $0E, $00, $06, $00, $00, $00
  ; $FD (GFX_7A+$3D)
  db $BC, $60, $A0, $60, $60, $E0, $F0, $C0, $70, $00, $50, $20, $60, $00, $00, $00
  db $7C, $00, $60, $00, $E0, $00, $D0, $00, $50, $00, $70, $00, $60, $00, $00, $00
  ; $DF (GFX_7A+$1F)
  db $00, $00, $00, $00, $04, $00, $40, $00, $00, $00, $00, $00, $08, $00, $00, $00
  db $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00
assert pc()-MirrorLight_VanillaObjRestore == 160, "MirrorLight_VanillaObjRestore must be 160 B"

MirrorLight_CodeEnd:
assert pc()-MirrorLight_CodeStart <= $2000, "MirrorLight exceeded its Bank $20 slot ($208900..$20A8FF)"
print "MirrorLight Bank $20 end:         ", pc
pullpc

; =============================================================================
; GBC Dungeon Mechanics Engine — Bank $62 ($62:9800..$62:A7FF, 4 KiB)
; =============================================================================
; Reusable table-driven GBC dungeon mechanics for Inside Lord Jabu-Jabu
; ($0130..$0134) and any expanded/GBC chamber opting into its tables:
;
;   1. GBC Water Currents (GbcMech_CurrentTable):
;      Directional Tile8 water-stream boxes that push surface-swimming Link
;      ($5D == $04, Mermaid $0E / GBC $06 / Zora $02) via !SeaCurrentDir ($0AB9)
;      while Zora Dive ($0AAB != 0) or materialized dry bridges ($00) bypass them.
;
;   2. GBC Crystal/Floor Switch-Bridge (GbcMech_BridgeTable):
;      Hitting a Crystal/Peg Switch (Sprite $1E -> $7EC172 toggle) or stepping
;      on a floor switch ($0646 != 0) plays the puzzle chime ($012F = #$1B),
;      materializes a stepping bridge across deep water (writing $7E2000 BG1
;      tilemap + $7F2000/$7F3000 COLMAPA/B walkable $00 + NmiArbiter-budgeted
;      BG1 VRAM DMA split cleanly across the x=32 nametable boundary), and
;      persists per-bridge in GbcDungeonBridgeFlags ($7EF487).
;
;   3. Expanded-Room (>= $0128) Solved Persistence & $048E 16-bit Sync:
;      Extends RoomState ($000..$127) to all 40 OOSR v1+v2 expanded rooms
;      ($0128..$014F) via GbcExpandedSolvedBits ($7EF488..$7EF48C, 5 B) and
;      guards $048E/$048F against vanilla 8-bit room-ID truncation.
;
; Hardware constraint (SNES LoROM Bank $62):
;   Bank $62 does NOT mirror LowRAM ($0000-$1FFF) or hardware I/O ($21xx/$42xx/$43xx).
;   All routines set DBR = $00 (or $7E) explicitly and read Bank $62 tables via `.l`.
;   Zero bytes consumed in Bank $2B or Bank $2C.
; =============================================================================

!GBC_DUNGEON_MECH_DEFINED    = 1
!GBC_DUNGEON_MECH_NMI_UPLOAD = 1

if not(defined("GBC_DUNGEON_MECH_SRAM_DEFINED"))
  !GBC_DUNGEON_MECH_SRAM_DEFINED = 1
  GbcDungeonBridgeFlags = $7EF487
  GbcExpandedSolvedBits = $7EF488
endif

if not(defined("GBC_DUNGEON_MECH_WRAM_DEFINED"))
  !GBC_DUNGEON_MECH_WRAM_DEFINED = 1
  GbcMech_WramStart     = $7EDD80
  GbcMech_LastRoomLo    = $7EDD80
  GbcMech_LastRoomHi    = $7EDD81
  GbcMech_PrevCrystal   = $7EDD82
  GbcMech_NmiPending    = $7EDD83
  GbcMech_NmiBridgeIdx  = $7EDD84
  GbcMech_FlashTimer    = $7EDD85
  GbcMech_PrevShutter   = $7EDD86
  GbcMech_CurrentRipple = $7EDD87
  GbcMech_WramEnd       = $7EDD88
endif

!GbcMech_DirNorth     = $81
!GbcMech_DirSouth     = $82
!GbcMech_DirWest      = $83
!GbcMech_DirEast      = $84

!GbcMech_CurFlagWater = $01

!GbcMech_TrigCrystal  = $01
!GbcMech_TrigFloor    = $02

!GbcMech_ExpBase      = $0128
!GbcMech_ExpEnd       = $0150

; Vanilla Bank $07 Link_ResetSwimmingState ($07:983A: PHB : PHK : PLB : STZ $02CB ...)
!GbcMech_ResetSwim    = $07983A

pushpc
org $629800 ; @manifest-org-bank=$62
GbcMech_Bank62Start:

; -----------------------------------------------------------------------------
; Table 1: GBC Water Current Zones (8 bytes/record, terminated by dw $FFFF)
; Format: dw room_id : db x0, x1_excl, y0, y1_excl, dir_or_80, flags
; Coordinates are Tile8 (0..63). flags bit 0 = require COLMAPA == $08 deep water.
; -----------------------------------------------------------------------------
GbcMech_CurrentTable:
  ; $0130 Entry Gullet: North Channel x=26..37, y=12..19 -> WEST
  dw $0130 : db 26, 38, 12, 20, !GbcMech_DirWest,  !GbcMech_CurFlagWater
  ; $0131 Sluice Canal: Central Canal x=28..35, y=24..45 -> SOUTH
  dw $0131 : db 28, 36, 24, 46, !GbcMech_DirSouth, !GbcMech_CurFlagWater
  ; $0132 Siphon Vault: East Moat x=38..45, y=28..45 -> NORTH
  dw $0132 : db 38, 46, 28, 46, !GbcMech_DirNorth, !GbcMech_CurFlagWater
  ; $0133 Whirlpool Arena: Dual opposing basin currents (Upper EAST, Lower WEST)
  dw $0133 : db 28, 36, 22, 30, !GbcMech_DirEast,  !GbcMech_CurFlagWater
  dw $0133 : db 24, 40, 36, 44, !GbcMech_DirWest,  !GbcMech_CurFlagWater
  dw $FFFF

; -----------------------------------------------------------------------------
; Table 2: GBC Switch-Bridge Definitions (16 bytes/record, terminated by dw $FFFF)
; Format:
;   +00: dw room_id
;   +02: db sram_bit      (mask in GbcDungeonBridgeFlags $7EF487)
;   +03: db trigger_kind  ($01=CrystalSwitch $7EC172 edge, $02=FloorSwitch $0646)
;   +04: db x0, y0        (Tile8 top-left, even-aligned)
;   +06: db width, height (Tile8 size, even-aligned; e.g. 8x4 = 64 B VRAM DMA)
;   +08: dw tile_tl, tile_tr, tile_bl, tile_br (2x2 BG1 tilemap words; $08D0 = 0x0C7 checker dais)
; -----------------------------------------------------------------------------
GbcMech_BridgeTable:
  ; Entry 0 (+$00): $0131 Sluice Canal — PegSwitch (24..25,36..37) -> 8x4 bridge x=28..35, y=34..37
  dw $0131 : db $01, !GbcMech_TrigCrystal, 28, 34, 8, 4 : dw $08D0, $08D0, $08D0, $08D0
  ; Entry 1 (+$10): $0132 Siphon Vault — PegSwitch (32..33,36..37) -> 8x4 bridge x=38..45, y=34..37
  dw $0132 : db $02, !GbcMech_TrigCrystal, 38, 34, 8, 4 : dw $08D0, $08D0, $08D0, $08D0
  dw $FFFF

; -----------------------------------------------------------------------------
; Table 3: Expanded RoomState Modes for OOSR v1+v2 ($0128..$014F, 40 bytes)
; Mode 0 = none, 1 = code-owned solved bit, 2 = shutters stay open permanently.
; -----------------------------------------------------------------------------
GbcMech_ExpandedRoomMode:
  db $00, $00, $00, $00, $12, $00, $00, $00 ; $0128..$012F ($12C LW Ganondorf Keep: mode-2 + clear $AE)
  db $00, $02, $02, $02, $01, $00, $00, $00 ; $0130..$0137 (Jabu $131/$132/$133 mode-2, $134 mode-1)
  db $00, $00, $00, $00, $00, $00, $00, $00 ; $0138..$013F
  db $00, $00, $00, $00, $00, $00, $00, $00 ; $0140..$0147
  db $00, $00, $00, $00, $00, $00, $00, $00 ; $0148..$014F
assert pc()-GbcMech_ExpandedRoomMode == 40, "GbcMech_ExpandedRoomMode must cover 40 rooms ($0128..$014F)"

GbcMech_BitMask:
  db $01, $02, $04, $08, $10, $20, $40, $80

; =============================================================================
; Mechanic 3: Expanded-Room ($0128..$014F) Solved-Bit API (RoomState extension)
; =============================================================================

; Called from RoomState_ModeOf when room A >= $0128.
; Entry: M=16, X=16, A = 16-bit room ID.
; Exit:  M=16, X=16, A = mode byte ($0000..$00FF). Clobbers X only.
GbcMech_ExpandedModeOf:
{
  CMP.w #!GbcMech_ExpBase : BCC .none
  CMP.w #!GbcMech_ExpEnd  : BCS .none
  SEC : SBC.w #!GbcMech_ExpBase
  TAX
  LDA.l GbcMech_ExpandedRoomMode,X
  AND.w #$00FF
  RTL
.none
  LDA.w #$0000
  RTL
}

; Called from RoomState_TestRoom when room A >= $0128.
; Entry: M=16, X=16, A = 16-bit room ID.
; Exit:  M=16, X=16, Carry set iff expanded room bit is set. Clobbers A/X only.
GbcMech_TestExpandedRoom:
{
  CMP.w #!GbcMech_ExpBase : BCC .no
  CMP.w #!GbcMech_ExpEnd  : BCS .no
  SEC : SBC.w #!GbcMech_ExpBase
  PHA                                   ; 3,S after mask push = room_idx
  AND.w #$0007 : TAX
  LDA.l GbcMech_BitMask,X : AND.w #$00FF
  PHA                                   ; 1,S = bit mask
  LDA 3,S : LSR #3 : TAX
  LDA.l GbcExpandedSolvedBits,X
  AND 1,S
  CMP.w #$0001                          ; Carry = 1 iff bit set
  PLA : PLA                             ; PLA preserves Carry
  RTL
.no
  CLC
  RTL
}

; Called from RoomState_SetRoom when room A >= $0128.
; Entry: M=16, X=16, A = 16-bit room ID.
; Exit:  M=16, X=16. Clobbers A/X only.
GbcMech_SetExpandedRoom:
{
  CMP.w #!GbcMech_ExpBase : BCC .out
  CMP.w #!GbcMech_ExpEnd  : BCS .out
  SEC : SBC.w #!GbcMech_ExpBase
  PHA
  AND.w #$0007 : TAX
  LDA.l GbcMech_BitMask,X : AND.w #$00FF
  PHA
  LDA 3,S : LSR #3 : TAX
  SEP #$20
  LDA.l GbcExpandedSolvedBits,X
  ORA 1,S
  STA.l GbcExpandedSolvedBits,X
  REP #$20
  PLA : PLA
.out
  RTL
}

; Public width/register-preserving wrappers for external callers/tests.
; In: A (16-bit if M=16) or reads $A0 in GbcMech_IsCurrentExpandedSolved.
; Out: Carry set iff solved; preserves A/X/Y/DBR and caller M/X flags.
GbcMech_IsExpandedSolved:
{
  PHP : REP #$30 : PHA : PHX
  JSL GbcMech_TestExpandedRoom
  PLX : PLA
  BCC .clr
  PLP : SEC
  RTL
.clr
  PLP : CLC
  RTL
}

GbcMech_MarkExpandedSolved:
{
  PHP : REP #$30 : PHA : PHX
  JSL GbcMech_SetExpandedRoom
  PLX : PLA : PLP
  RTL
}

; =============================================================================
; Mechanic 2 Helpers: Bridge Tilemap ($7E2000) & Collision ($7F2000/$7F3000)
; =============================================================================

; Local helper (M=16, X=16, D=$0000).
; In:  X = byte offset into GbcMech_BridgeTable.
; Uses DP $00..$0F (caller MUST preserve caller DP $00..$0F). Preserves X.
GbcMech_StampBridgeTilemap_Near:
{
  PHX : PHY
  ; Load 2x2 tilemap words into DP $08..$0E
  LDA.l GbcMech_BridgeTable+8,X  : STA.b $08
  LDA.l GbcMech_BridgeTable+10,X : STA.b $0A
  LDA.l GbcMech_BridgeTable+12,X : STA.b $0C
  LDA.l GbcMech_BridgeTable+14,X : STA.b $0E

  ; Compute start offset = (y0 << 7) | (x0 << 1) -> $00
  LDA.l GbcMech_BridgeTable+5,X : AND.w #$00FF : ASL #7 : STA.b $00
  LDA.l GbcMech_BridgeTable+4,X : AND.w #$00FF : ASL A  : ORA.b $00 : STA.b $00

  ; col_pairs = width >> 1 -> $04, row_pairs = height >> 1 -> $02
  LDA.l GbcMech_BridgeTable+6,X : AND.w #$00FF : LSR A : STA.b $04
  LDA.l GbcMech_BridgeTable+7,X : AND.w #$00FF : LSR A : STA.b $02
  BEQ .done
  LDA.b $04 : BEQ .done

.row_loop
  LDX.b $00
  LDY.b $04
.col_loop
  LDA.b $08 : STA.l $7E2000,X
  LDA.b $0A : STA.l $7E2002,X
  LDA.b $0C : STA.l $7E2080,X
  LDA.b $0E : STA.l $7E2082,X
  TXA : CLC : ADC.w #$0004 : TAX
  DEY : BNE .col_loop

  LDA.b $00 : CLC : ADC.w #$0100 : STA.b $00 ; advance 2 tile rows (256 B)
  DEC.b $02 : BNE .row_loop

.done
  PLY : PLX
  RTS
}

; Local helper (M=16, X=16, D=$0000).
; In:  X = byte offset into GbcMech_BridgeTable.
; Writes walkable dry floor ($00) to BOTH COLMAPA ($7F2000) & COLMAPB ($7F3000).
; Uses DP $00..$05 (caller MUST preserve). Preserves X.
GbcMech_StampBridgeCollision_Near:
{
  PHX : PHY
  ; Compute start cell offset = (y0 << 6) | x0 -> $00
  LDA.l GbcMech_BridgeTable+5,X : AND.w #$00FF : ASL #6 : STA.b $00
  LDA.l GbcMech_BridgeTable+4,X : AND.w #$00FF : ORA.b $00 : STA.b $00

  LDA.l GbcMech_BridgeTable+6,X : AND.w #$00FF : STA.b $04 ; width
  LDA.l GbcMech_BridgeTable+7,X : AND.w #$00FF : STA.b $02 ; height
  BEQ .done
  LDA.b $04 : BEQ .done

.row_loop
  LDX.b $00
  LDY.b $04
  SEP #$20
  LDA.b #$00
.col_loop
  STA.l $7F2000,X
  STA.l $7F3000,X
  INX
  DEY : BNE .col_loop
  REP #$20
  LDA.b $00 : CLC : ADC.w #$0040 : STA.b $00 ; advance 1 collision row (64 B)
  DEC.b $02 : BNE .row_loop

.done
  PLY : PLX
  RTS
}

; =============================================================================
; Room-Load Hooks: Pre-Upload BG1 Tilemap & Post-Attribute Collision Restore
; =============================================================================

; Called from RoomState_RestoreStarFloor (M=16, X=16, DBR=LowRAM).
; Resets volatile per-room tracking and pre-stamps already-solved bridges into $7E2000.
; Preserves P, A, X, Y, DBR, D, and DP $00..$0F.
GbcMech_OnRoomLoad:
{
  PHP : REP #$30
  PHA : PHX : PHY : PHB : PHD
  LDA.w #$0000 : TCD
  SEP #$20
  LDA.b #$00 : PHA : PLB

  ; Reset volatile per-room latches cleanly on every room load
  LDA.b $A0 : STA.l GbcMech_LastRoomLo
  LDA.b $A1 : STA.l GbcMech_LastRoomHi
  LDA.l $7EC172 : AND.b #$01 : STA.l GbcMech_PrevCrystal
  LDA.b #$00
  STA.l GbcMech_NmiPending
  STA.l GbcMech_FlashTimer
  STA.l GbcMech_CurrentRipple
  LDA.w $0468 : STA.l GbcMech_PrevShutter

  ; Preserve caller DP $00..$0F
  REP #$30
  LDA.b $00 : PHA : LDA.b $02 : PHA : LDA.b $04 : PHA : LDA.b $06 : PHA
  LDA.b $08 : PHA : LDA.b $0A : PHA : LDA.b $0C : PHA : LDA.b $0E : PHA

  LDX.w #$0000
.scan
  LDA.l GbcMech_BridgeTable,X : CMP.w #$FFFF : BEQ .pop_done
  CMP.b $A0 : BNE .next
  SEP #$20
  LDA.l GbcMech_BridgeTable+2,X
  AND.l GbcDungeonBridgeFlags
  REP #$20
  BEQ .next
    JSR GbcMech_StampBridgeTilemap_Near
.next
  TXA : CLC : ADC.w #$0010 : TAX
  BRA .scan

.pop_done
  PLA : STA.b $0E : PLA : STA.b $0C : PLA : STA.b $0A : PLA : STA.b $08
  PLA : STA.b $06 : PLA : STA.b $04 : PLA : STA.b $02 : PLA : STA.b $00
  PLD : PLB : PLY : PLX : PLA : PLP
  RTL
}

; Called from GlaciaProto_AfterColLoad (M=16, X=16) right after Underworld_LoadDoorAttribute.
; Restores COLMAPA/B = $00 for any solved bridge in current room $A0.
; Preserves P, A, X, Y, DBR, D, and DP $00..$05.
GbcMech_AfterColLoad:
{
  PHP : REP #$30
  PHA : PHX : PHY : PHB : PHD
  LDA.w #$0000 : TCD
  SEP #$20
  LDA.b #$00 : PHA : PLB
  REP #$30

  LDA.b $00 : PHA : LDA.b $02 : PHA : LDA.b $04 : PHA

  LDX.w #$0000
.scan
  LDA.l GbcMech_BridgeTable,X : CMP.w #$FFFF : BEQ .pop_done
  CMP.b $A0 : BNE .next
  SEP #$20
  LDA.l GbcMech_BridgeTable+2,X
  AND.l GbcDungeonBridgeFlags
  REP #$20
  BEQ .next
    JSR GbcMech_StampBridgeCollision_Near
.next
  TXA : CLC : ADC.w #$0010 : TAX
  BRA .scan

.pop_done
  PLA : STA.b $04 : PLA : STA.b $02 : PLA : STA.b $00
  PLD : PLB : PLY : PLX : PLA : PLP
  RTL
}

; =============================================================================
; NMI BG1 Tilemap Uploader (NmiArbiter-budgeted, splits cleanly at x=32!)
; =============================================================================
; Called from Core/nmi_uploads.asm MidframeGuards_NmiDispatch:
;   Entry: M=8, X=16, DBR=$00, VMAIN=$80, DMA0=$1801, X=$0040.
;   Exit : M=8, X=16, DBR=$00, $4304=$7E, X=$0040 restored.
;          C=1 if DMA ran, C=0 if skipped/aborted/yielded by NmiArbiter.
; =============================================================================
GbcMech_BridgeNmiUpload:
{
  LDA.l GbcMech_NmiPending : CMP.b #$80 : BEQ +
    BRL .skip
  +
  LDA.b $1B : BNE +
    BRL .abort
  +
  LDA.b $10 : CMP.b #$07 : BEQ +
    BRL .abort
  +

  ; Preserve caller DP $00..$0D (14 bytes) so NMI never disturbs main-thread DP
  REP #$20
  LDA.b $00 : PHA : LDA.b $02 : PHA : LDA.b $04 : PHA : LDA.b $06 : PHA
  LDA.b $08 : PHA : LDA.b $0A : PHA : LDA.b $0C : PHA

  ; Load bridge table byte offset into X
  LDA.l GbcMech_NmiBridgeIdx : AND.w #$00FF : TAX
  LDA.l GbcMech_BridgeTable,X : CMP.w #$FFFF : BNE +
    BRL .abort_pop
  +
  CMP.b $A0 : BEQ +
    BRL .abort_pop
  +

  ; Load x0 -> $00, y -> $02, width -> $04, height -> $06
  LDA.l GbcMech_BridgeTable+4,X : AND.w #$00FF : STA.b $00
  LDA.l GbcMech_BridgeTable+5,X : AND.w #$00FF : STA.b $02
  LDA.l GbcMech_BridgeTable+6,X : AND.w #$00FF : STA.b $04
  LDA.l GbcMech_BridgeTable+7,X : AND.w #$00FF : STA.b $06
  BNE +
    BRL .abort_pop
  +
  LDA.b $04 : BNE +
    BRL .abort_pop
  +

  ; Compute total bytes = width * 2 * height for NmiArbiter budget request
  LDA.b $04 : ASL A : STA.b $08         ; $08 = row_bytes (width * 2)
  LDY.b $06
  LDA.w #$0000
.mul_budget
  CLC : ADC.b $08
  DEY : BNE .mul_budget

if defined("NMI_ARBITER_DEFINED")
  JSL NmiArbiter_TrySpend|$800000
  BCC +
    BRL .yield_pop
  +
endif

  ; Configure DMA0 common registers (DBR = $00)
  LDA.w #$1801 : STA.w $4300
  SEP #$20
  LDA.b #$80 : STA.w $2115
  LDA.b #$7E : STA.w $4304              ; source bank = $7E ($7E2000 BG1 buffer)
  REP #$20

  ; Precompute split parameters: does x0 < 32 AND (x0 + width) > 32?
  ; $0A = left_bytes (0 if no split), $0C = right_bytes
  STZ.b $0A
  STZ.b $0C
  LDA.b $00 : CMP.w #$0020 : BCS .row_loop
  CLC : ADC.b $04 : CMP.w #$0021 : BCC .row_loop
    LDA.w #$0020 : SEC : SBC.b $00 : ASL A : STA.b $0A ; left_bytes
    LDA.b $08 : SEC : SBC.b $0A : STA.b $0C            ; right_bytes

.row_loop
  ; Compute WRAM source offset = $2000 + (y << 7) + (x0 << 1) -> Y
  LDA.b $02 : ASL #7
  CLC : ADC.w #$2000
  PHA
  LDA.b $00 : ASL A
  CLC : ADC 1,S : TAY
  PLA

  ; Compute VRAM row base vram_y = ((y & $20) << 6) | ((y & $1F) << 5) -> X
  LDA.b $02 : AND.w #$0020 : ASL #6 : PHA
  LDA.b $02 : AND.w #$001F : ASL #5 : ORA 1,S : TAX
  PLA

  ; Compute starting VRAM word address = vram_y | ((x0 & $20) << 5) | (x0 & $1F)
  LDA.b $00 : AND.w #$0020 : ASL #5 : PHA
  LDA.b $00 : AND.w #$001F : ORA 1,S : PHA
  TXA : ORA 1,S : STA.w $2116
  PLA : PLA

  LDA.b $0A : BNE .split_row

  ; Single-nametable row DMA
  STY.w $4302
  LDA.b $08 : STA.w $4305
  SEP #$20
  LDA.b #$01 : STA.w $420B
  REP #$20
  BRA .next_row

.split_row
  ; Left chunk (SW/NW nametable, x0..31)
  STY.w $4302
  LDA.b $0A : STA.w $4305
  SEP #$20
  LDA.b #$01 : STA.w $420B
  REP #$20

  ; Right chunk (SE/NE nametable, x=32..32+right-1 -> col 0 of right nametable!)
  TXA : ORA.w #$0400 : STA.w $2116
  TYA : CLC : ADC.b $0A : STA.w $4302
  LDA.b $0C : STA.w $4305
  SEP #$20
  LDA.b #$01 : STA.w $420B
  REP #$20

.next_row
  INC.b $02
  DEC.b $06 : BEQ +
    BRL .row_loop
  +

  SEP #$20
  LDA.b #$00 : STA.l GbcMech_NmiPending
  REP #$20
  PLA : STA.b $0C : PLA : STA.b $0A : PLA : STA.b $08 : PLA : STA.b $06
  PLA : STA.b $04 : PLA : STA.b $02 : PLA : STA.b $00
  SEP #$20
  LDA.b #$7E : STA.w $4304
  LDX.w #$0040
  SEC
  RTL

.yield_pop
  PLA : STA.b $0C : PLA : STA.b $0A : PLA : STA.b $08 : PLA : STA.b $06
  PLA : STA.b $04 : PLA : STA.b $02 : PLA : STA.b $00
  SEP #$20
  LDA.b #$7E : STA.w $4304
  LDX.w #$0040
  CLC
  RTL

.abort_pop
  PLA : STA.b $0C : PLA : STA.b $0A : PLA : STA.b $08 : PLA : STA.b $06
  PLA : STA.b $04 : PLA : STA.b $02 : PLA : STA.b $00
  SEP #$20
  LDA.b #$7E : STA.w $4304
  LDX.w #$0040
.abort
  LDA.b #$00 : STA.l GbcMech_NmiPending
.skip
  CLC
  RTL
}

; =============================================================================
; Main Per-Frame Tick (called from D4Water_PlayerControl right after JabuWater_Tick)
; Preserves full P, A, X, Y, DBR, D, and DP $00..$0F.
; =============================================================================
GbcMech_Tick:
{
  PHP : REP #$30
  PHA : PHX : PHY : PHB : PHD
  LDA.w #$0000 : TCD
  SEP #$20
  LDA.b #$00 : PHA : PLB

  ; Indoors active underworld gameplay only ($1B != 0, $10 == $07, $11 == 0, $02E4 == 0)
  LDA.b $1B : BEQ .exit_near
  LDA.b $10 : CMP.b #$07 : BNE .exit_near
  LDA.b $11 : ORA.w $02E4 : BEQ .active
.exit_near
  JMP .exit

.active
  ; Preserve caller DP $00..$0F
  REP #$30
  LDA.b $00 : PHA : LDA.b $02 : PHA : LDA.b $04 : PHA : LDA.b $06 : PHA
  LDA.b $08 : PHA : LDA.b $0A : PHA : LDA.b $0C : PHA : LDA.b $0E : PHA

  ; --- 0. Expanded-room 16-bit $048E sync guard (prevents vanilla 8-bit truncation) ---
  LDA.b $A0
  CMP.w #!GbcMech_ExpBase : BCC .after_sync_048e
  CMP.w #!GbcMech_ExpEnd  : BCS .after_sync_048e
    CMP.w $048E : BEQ .after_sync_048e
      STA.w $048E
.after_sync_048e

  ; --- 1. Room-change edge detector (cold-init & fallback warp safety) ---
  SEP #$20
  LDA.b $A0 : CMP.l GbcMech_LastRoomLo : BNE .room_changed
  LDA.b $A1 : CMP.l GbcMech_LastRoomHi : BEQ .after_room_edge
.room_changed
  LDA.b $A0 : STA.l GbcMech_LastRoomLo
  LDA.b $A1 : STA.l GbcMech_LastRoomHi
  LDA.l $7EC172 : AND.b #$01 : STA.l GbcMech_PrevCrystal
  LDA.w $0468 : STA.l GbcMech_PrevShutter
  LDA.b #$00 : STA.l GbcMech_CurrentRipple

  ; Ensure any already-solved bridge collision is stamped even on direct warps
  REP #$20
  LDX.w #$0000
.reenter_col_loop
  LDA.l GbcMech_BridgeTable,X : CMP.w #$FFFF : BEQ .after_room_edge_16
  CMP.b $A0 : BNE .reenter_col_next
  SEP #$20
  LDA.l GbcMech_BridgeTable+2,X : AND.l GbcDungeonBridgeFlags
  REP #$20
  BEQ .reenter_col_next
    JSR GbcMech_StampBridgeCollision_Near
.reenter_col_next
  TXA : CLC : ADC.w #$0010 : TAX
  BRA .reenter_col_loop

.after_room_edge_16
  SEP #$20
.after_room_edge

  ; Decrement optional shimmer & dive-bubble timers
  LDA.l GbcMech_FlashTimer : BEQ +
    DEC A : STA.l GbcMech_FlashTimer
  +
if defined("MERMAID_FORM_WRAM_DEFINED")
  LDA.l Mermaid_BubbleTimer : BEQ +
    DEC A : STA.l Mermaid_BubbleTimer
  +
endif

  ; --- 2. Mechanic 2: Crystal / Floor Switch-Bridge Materialization ---
  ; Compute crystal_toggled ($00 low byte = 1 iff ($7EC172 & 1) != GbcMech_PrevCrystal)
  LDA.l $7EC172 : AND.b #$01
  EOR.l GbcMech_PrevCrystal
  STA.b $00

  REP #$20
  LDX.w #$0000
.bridge_loop
  LDA.l GbcMech_BridgeTable,X : CMP.w #$FFFF : BNE +
    BRL .after_bridges
  +
  CMP.b $A0 : BEQ +
    BRL .bridge_next
  +

  ; Check if already materialized in SRAM
  SEP #$20
  LDA.l GbcMech_BridgeTable+2,X
  AND.l GbcDungeonBridgeFlags
  BEQ .bridge_check_trigger
    ; Already materialized: keep sentinel COLMAPA cell = $00 (idempotent guard)
    REP #$20
    LDA.l GbcMech_BridgeTable+5,X : AND.w #$00FF : ASL #6 : STA.b $02
    LDA.l GbcMech_BridgeTable+4,X : AND.w #$00FF : ORA.b $02 : TAY
    SEP #$20
    PHX : TYX : LDA.l $7F2000,X : PLX
    REP #$20
    AND.w #$00FF : BEQ .bridge_next
      JSR GbcMech_StampBridgeCollision_Near
      BRA .bridge_next

.bridge_check_trigger
  LDA.l GbcMech_BridgeTable+3,X
  CMP.b #!GbcMech_TrigCrystal : BNE .chk_floor_trig
    LDA.b $00 : BEQ .bridge_next_8
    BRA .materialize_bridge
.chk_floor_trig
  CMP.b #!GbcMech_TrigFloor : BNE .bridge_next_8
    LDA.w $0646 : BEQ .bridge_next_8

.materialize_bridge
  ; Persist bit in GbcDungeonBridgeFlags ($7EF487)
  LDA.l GbcMech_BridgeTable+2,X
  ORA.l GbcDungeonBridgeFlags
  STA.l GbcDungeonBridgeFlags

  ; Queue puzzle chime SFX3.1B + arm NMI BG1 VRAM upload + shimmer timer
  LDA.b #$1B : STA.w $012F
  TXA : STA.l GbcMech_NmiBridgeIdx
  LDA.b #$80 : STA.l GbcMech_NmiPending
  LDA.b #$0C : STA.l GbcMech_FlashTimer

  ; Update WRAM BG1 tilemap ($7E2000) & COLMAPA/B ($7F2000/$7F3000 -> $00) immediately
  REP #$20
  LDA.b $00 : PHA
  JSR GbcMech_StampBridgeTilemap_Near
  JSR GbcMech_StampBridgeCollision_Near
  PLA : STA.b $00
  BRA .bridge_next

.bridge_next_8
  REP #$20
.bridge_next
  TXA : CLC : ADC.w #$0010 : TAX
  BRL .bridge_loop

.after_bridges
  SEP #$20
  LDA.l $7EC172 : AND.b #$01 : STA.l GbcMech_PrevCrystal

  ; --- 3. Mechanic 3: Expanded-Room Shutter-Open Persistence & Clear Chime ---
  REP #$20
  LDA.b $A0
  CMP.w #!GbcMech_ExpBase : BCC .after_shutter_persist
  CMP.w #!GbcMech_ExpEnd  : BCS .after_shutter_persist
    JSL GbcMech_ExpandedModeOf
    AND.w #$000F : CMP.w #$0002 : BNE .after_shutter_persist
    SEP #$20
    LDA.w $0468 : BNE .sync_shutter_prev
    LDA.l GbcMech_PrevShutter : BEQ .sync_shutter_prev
      ; Shutter just opened ($0468: nonzero -> 0) in a mode-2 expanded room!
      REP #$20
      LDA.b $A0 : JSL GbcMech_TestExpandedRoom : BCS .already_marked
        LDA.b $A0 : JSL GbcMech_SetExpandedRoom
        SEP #$20
        LDA.w $012F : BNE .sync_shutter_prev
          LDA.b #$1B : STA.w $012F      ; puzzle/clear chime if caller didn't queue one
        BRA .sync_shutter_prev
      .already_marked
        SEP #$20
.sync_shutter_prev
  SEP #$20
  LDA.w $0468 : STA.l GbcMech_PrevShutter
.after_shutter_persist

  ; --- 4. Mechanic 1: GBC Water Currents & Jabu Dry/Shallow Swim Exit ---
  ; Compute Link's body-center Tile8: tx -> $00, ty -> $02, col_off -> $04
  REP #$30
  LDA.b $22 : CLC : ADC.w #$0008 : AND.w #$01FF : LSR #3 : STA.b $00
  LDA.b $20 : CLC : ADC.w #$000C : AND.w #$01FF : LSR #3 : STA.b $02
  ASL #6 : ORA.b $00 : STA.b $04

  ; 4a. Jabu dry/shallow swim exit ($0130..$0134 / $0140..$0144):
  ; Vanilla ALTTP LinkState_Swimming indoors only exits $5D=$04 on water-stairs
  ; ($30..$37), leaving Link stuck land-swimming in Mermaid ($0E) after crossing
  ; from 0x0C9 ($08) onto 0x0C8 shallow ($09), 0x0C7/0x0C5 dry floor ($00), or
  ; 0xFD0 floor switch ($24). Cleanly exit swimming & restore GBC ($06) here.
  LDA.b $A0
  CMP.w #$0130 : BCC .after_swim_exit
  CMP.w #$0135 : BCC .chk_jabu_swim_exit
  CMP.w #$0140 : BCC .after_swim_exit
  CMP.w #$0145 : BCS .after_swim_exit
.chk_jabu_swim_exit
  SEP #$20
  LDA.b $5D : CMP.b #$04 : BNE .after_swim_exit_m16
  LDA.w $0AAB : ORA.b $4D : BNE .after_swim_exit_m16
  LDX.b $04
  LDA.l $7F2000,X
  BEQ .do_swim_exit                     ; $00 dry floor / dais / materialized bridge
  CMP.b #$09 : BEQ .do_swim_exit        ; $09 shallow wading water (0x0C8)
  CMP.b #$24 : BNE .after_swim_exit_m16 ; $24 floor switch (0xFD0)
.do_swim_exit
  STZ.b $5D
  STZ.w $0345
  STZ.w $0351
  STZ.b $5E
  LDA.b #$00 : STA.l GbcMech_CurrentRipple
  LDA.w $0AB9 : BPL +
    STZ.w $0AB9
  +
  JSL !GbcMech_ResetSwim                ; Link_ResetSwimmingState (clears $02CB/$034F/$032A + accel)
if !DISABLE_MASKS == 0
  JSL Mermaid_Maintain|$800000          ; immediately restore GBC ($06) on same frame
endif
.after_swim_exit_m16
  REP #$20
.after_swim_exit

  STZ.b $06                             ; $06 low = room_has_zones flag
  LDX.w #$0000
.cur_loop
  LDA.l GbcMech_CurrentTable,X : CMP.w #$FFFF : BEQ .cur_none
  CMP.b $A0 : BNE .cur_next

  ; This room participates in GbcMech_CurrentTable
  SEP #$20
  LDA.b #$01 : STA.b $06

  ; Only push while surface-swimming ($5D == $04) and NOT Zora diving ($0AAB == 0)
  LDA.w $0AAB : BNE .cur_next_m16
  LDA.b $5D : CMP.b #$04 : BNE .cur_next_m16

  ; Box test: x0 <= tx < x1 and y0 <= ty < y1
  LDA.b $00
  CMP.l GbcMech_CurrentTable+2,X : BCC .cur_next_m16
  CMP.l GbcMech_CurrentTable+3,X : BCS .cur_next_m16
  LDA.b $02
  CMP.l GbcMech_CurrentTable+4,X : BCC .cur_next_m16
  CMP.l GbcMech_CurrentTable+5,X : BCS .cur_next_m16

  ; Optional deep-water COLMAPA == $08 guard (so materialized bridges are calm!)
  LDA.l GbcMech_CurrentTable+7,X : AND.b #!GbcMech_CurFlagWater : BEQ .cur_apply
    PHX : LDX.b $04 : LDA.l $7F2000,X : PLX
    CMP.b #$08 : BNE .cur_next_m16

.cur_apply
  LDA.l GbcMech_CurrentTable+6,X
  STA.w $0AB9                           ; !SeaCurrentDir (dir | $80)
  LDA.l GbcMech_CurrentRipple : BNE .cur_done
    LDA.b #$01 : STA.l GbcMech_CurrentRipple
    LDA.w $012E : BNE .cur_done
      LDA.b #$28 : STA.w $012E          ; subtle splash cue on entering stream
  BRA .cur_done

.cur_next_m16
  REP #$20
.cur_next
  TXA : CLC : ADC.w #$0008 : TAX
  BRA .cur_loop

.cur_none
  SEP #$20
  LDA.b $06 : BEQ .cur_done             ; never clear $0AB9 in non-table rooms (D4/$141/RootNexus)
  LDA.b #$00 : STA.l GbcMech_CurrentRipple
  LDA.w $0AB9 : BPL .cur_done           ; only clear bit-7 dungeon current latches
    STZ.w $0AB9

.cur_done
  REP #$30
  PLA : STA.b $0E : PLA : STA.b $0C : PLA : STA.b $0A : PLA : STA.b $08
  PLA : STA.b $06 : PLA : STA.b $04 : PLA : STA.b $02 : PLA : STA.b $00

.exit
  REP #$30
  PLD : PLB : PLY : PLX : PLA : PLP
  RTL
}

; =============================================================================
; Post-Ancilla 8x8 OAM FX: Directional Current Streaks & Rising Dive Bubbles
; =============================================================================
; Called every frame from Items/gust_jar.asm post-Ancilla OAM chain (0 B DMA).
; Draws crisp, subtle 8x8 SP2 sprites strictly outside Link's body silhouette:
;   - Current streaks (indoors $1B!=0, $5D==$04, $0AAB==0, $0AB9&$7F in 1..4):
;       3 staggered 8x8 tiles ($C2/$D3 + $CF + $DF) streaming downstream along
;       Link's flanks (flank = -11/+11/-9 px; never covers Mermaid Link!).
;   - Rising dive bubbles ($0AAB != 0 or Mermaid_BubbleTimer > 0):
;       2 tiny 8x8 rising bubbles ($D7, $CF->$DF) drifting softly upward.
; Preserves full P, A, X, Y, DBR, D, and DP $00..$0D.
; =============================================================================
GbcMech_StreamPos:
  db $F3, $F7, $FB, $FF, $03, $07, $0B, $0E ; -13,-9,-5,-1,+3,+7,+11,+14 (S / E)
GbcMech_StreamNeg:
  db $0D, $09, $05, $01, $FD, $F9, $F5, $F2 ; +13,+9,+5,+1,-3,-7,-11,-14 (N / W)
GbcMech_StreamPhaseOff:
  db 0, 3, 5
GbcMech_StreamFlank:
  db $F5, $0B, $F7                          ; -11, +11, -9 px flanks (clear of body)
GbcMech_StreamTilesH:
  db $C2, $CF, $DF                          ; horizontal streak, shimmer, foam dots
GbcMech_StreamTilesV:
  db $D3, $CF, $DF                          ; vertical streak, shimmer, foam dots
GbcMech_BubbleRiseY:
  db $FC, $FA, $F8, $F6, $F4, $F2, $F0, $EE ; -4..-18 px rising upward
GbcMech_BubbleSwayX:
  db $FE, $FF, $00, $01, $02, $01, $00, $FF ; gentle +-2 px sway

; Local helper (M=8, X=16, D=$0000, DBR=$00).
; Inputs: $04 (16-bit X), $06 (16-bit Y), $08 (tile), $09 (attr), $0A (OAM scan cursor).
; Allocates next free OAM slot ($7E0801,X == $F0) from $01EC down to $0100 (below KORL_DockOam).
GbcMech_EmitOam8x8_Near:
{
  PHX : PHY
  REP #$20
  LDA.b $04 : CMP.w #$0004 : BCC .done_m16
              CMP.w #$00F5 : BCS .done_m16
  LDA.b $06 : CMP.w #$0008 : BCC .done_m16
              CMP.w #$00DD : BCS .done_m16
  LDX.b $0A
  SEP #$20
.scan
  CPX.w #$0100 : BCC .done
  LDA.w $0801,X : CMP.b #$F0 : BEQ .write
  DEX #4
  BRA .scan
.write
  LDA.b $04 : STA.w $0800,X
  LDA.b $06 : STA.w $0801,X
  LDA.b $08 : STA.w $0802,X
  LDA.b $09 : STA.w $0803,X
  REP #$20
  TXA : LSR #2 : TAY
  TXA : SEC : SBC.w #$0004 : STA.b $0A
  SEP #$20
  LDA.b #$00 : STA.w $0A20,Y            ; 8x8 size, X-high=0
  BRA .done
.done_m16
  SEP #$20
.done
  PLY : PLX
  RTS
}

; Local helper (M=16, X=16): returns Y + sign_extend_8(A) in A.
GbcMech_AddSigned8ToY_Near:
{
  AND.w #$00FF
  BIT.w #$0080 : BEQ +
    ORA.w #$FF00
  +
  STY.b $0C
  CLC : ADC.b $0C
  RTS
}

GbcMech_RenderCurrentAndDiveOam:
{
  PHP
  SEP #$20
  ; Fast exit unless active underworld ($07) or overworld ($09) gameplay
  LDA.l $7E0010
  CMP.b #$07 : BEQ .mod_ok
  CMP.b #$09 : BNE .fast_exit
.mod_ok
  ; Active if: (indoors & swimming & !diving & current 1..4) OR diving OR BubbleTimer > 0
  LDA.l $7E0AAB : BNE .do_render
if defined("MERMAID_FORM_WRAM_DEFINED")
  LDA.l Mermaid_BubbleTimer : BNE .do_render
endif
  LDA.l $7E001B : BEQ .fast_exit
  LDA.l $7E005D : CMP.b #$04 : BNE .fast_exit
  LDA.l $7E0AB9 : AND.b #$7F : BEQ .fast_exit
  CMP.b #$05 : BCC .do_render
.fast_exit
  PLP
  RTL

.do_render
  REP #$30
  PHA : PHX : PHY : PHB : PHD
  LDA.w #$0000 : TCD
  LDA.b $00 : PHA : LDA.b $02 : PHA : LDA.b $04 : PHA : LDA.b $06 : PHA
  LDA.b $08 : PHA : LDA.b $0A : PHA : LDA.b $0C : PHA
  SEP #$20
  LDA.b #$00 : PHA : PLB                ; DBR = $00 for LowRAM/OAM ($0800/$0A20)

  ; Compute Link 8x8-centered screen coords: cx = ($22-$E2)+4, cy = ($20-$E8)+6
  REP #$30
  LDA.b $22 : SEC : SBC.b $E2 : CLC : ADC.w #$0004 : STA.b $00
  CMP.w #$0108 : BCS .pop_done_near
  LDA.b $20 : SEC : SBC.b $E8 : CLC : ADC.w #$0006 : STA.b $02
  CMP.w #$00F0 : BCC .coords_ok
.pop_done_near
  JMP .pop_done

.coords_ok
  ; Start scanning free OAM slots below KORL_DockOam ($01F0)
  LDA.w #$01EC : STA.b $0A

  ; --- Pass A: Crisp 8x8 Directional Water Current Streaks (3 sprites) ---
  SEP #$20
  LDA.b $1B : BEQ .pass_bubbles_jmp
  LDA.w $0AAB : BNE .pass_bubbles_jmp
  LDA.b $5D : CMP.b #$04 : BNE .pass_bubbles_jmp
  LDA.w $0AB9 : AND.b #$7F : BEQ .pass_bubbles_jmp
  CMP.b #$05 : BCC .draw_currents
.pass_bubbles_jmp
  JMP .pass_bubbles

.draw_currents
  PHA                                   ; 1,S = dir (1=N, 2=S, 3=W, 4=E)
  LDX.w #$0000                          ; X = particle index 0..2
.cur_p_loop
  ; Compute staggered phase index Y = ((($1A >> 2) + StreamPhaseOff[X]) & 7)
  LDA.b $1A : LSR #2
  CLC : ADC.l GbcMech_StreamPhaseOff,X
  AND.b #$07
  REP #$20 : AND.w #$00FF : TAY : SEP #$20

  ; Select stream offset along flow axis -> push on stack
  LDA 1,S                               ; dir (1=N, 2=S, 3=W, 4=E)
  CMP.b #$02 : BEQ .use_pos
  CMP.b #$04 : BEQ .use_pos
    ; Negative flow (North -Y or West -X)
    PHX : TYX : LDA.l GbcMech_StreamNeg,X : PLX
    BRA .got_stream
.use_pos
    PHX : TYX : LDA.l GbcMech_StreamPos,X : PLX
.got_stream
  PHA                                   ; 1,S = stream_off (8-bit signed), 2,S = dir

  ; Determine vertical (1,2) vs horizontal (3,4)
  LDA 2,S
  CMP.b #$03 : BCS .horiz_cur

  ; Vertical current (N/S): dx = flank[X], dy = stream_off, tile = StreamTilesV[X]
  LDA.l GbcMech_StreamTilesV,X : STA.b $08
  LDA.b #$24 : STA.b $09                ; SP2, prio 2
  CPX.w #$0000 : BNE .v_attr_ok
  LDA 2,S : CMP.b #$02 : BNE .v_attr_ok
    LDA.b #$A4 : STA.b $09              ; V-flip $D3 for Southward flow
.v_attr_ok
  REP #$20
  LDA.l GbcMech_StreamFlank,X
  LDY.b $00 : JSR GbcMech_AddSigned8ToY_Near : STA.b $04
  SEP #$20 : PLA : REP #$20             ; pop stream_off -> A
  LDY.b $02 : JSR GbcMech_AddSigned8ToY_Near : STA.b $06
  SEP #$20
  JSR GbcMech_EmitOam8x8_Near
  BRA .cur_p_next

.horiz_cur
  ; Horizontal current (W/E): dx = stream_off, dy = flank[X], tile = StreamTilesH[X]
  LDA.l GbcMech_StreamTilesH,X : STA.b $08
  LDA.b #$24 : STA.b $09                ; SP2, prio 2 (Westward)
  CPX.w #$0000 : BNE .h_attr_ok
  LDA 2,S : CMP.b #$04 : BNE .h_attr_ok
    LDA.b #$64 : STA.b $09              ; H-flip $C2 for Eastward flow
.h_attr_ok
  SEP #$20 : PLA : REP #$20             ; pop stream_off -> A
  LDY.b $00 : JSR GbcMech_AddSigned8ToY_Near : STA.b $04
  LDA.l GbcMech_StreamFlank,X
  LDY.b $02 : JSR GbcMech_AddSigned8ToY_Near : STA.b $06
  SEP #$20
  JSR GbcMech_EmitOam8x8_Near

.cur_p_next
  INX
  CPX.w #$0003 : BCS .cur_p_done
    BRL .cur_p_loop
.cur_p_done
  PLA                                   ; pop dir

  ; --- Pass B: Crisp 8x8 Rising Dive / Transition Bubbles (2 sprites) ---
.pass_bubbles
  SEP #$20
  LDA.w $0AAB : BNE .draw_bubbles
if defined("MERMAID_FORM_WRAM_DEFINED")
  LDA.l Mermaid_BubbleTimer : BNE .draw_bubbles
endif
  BRA .pop_done

.draw_bubbles
  ; Bubble 0 (right flank, $D7 crisp single bubble)
  LDA.b $1A : LSR #2 : AND.b #$07
  REP #$20 : AND.w #$00FF : TAX
  LDA.l GbcMech_BubbleSwayX,X : CLC : ADC.w #$0006
  LDY.b $00 : JSR GbcMech_AddSigned8ToY_Near : STA.b $04
  LDA.l GbcMech_BubbleRiseY,X
  LDY.b $02 : JSR GbcMech_AddSigned8ToY_Near : STA.b $06
  SEP #$20
  LDA.b #$D7 : STA.b $08
  LDA.b #$24 : STA.b $09
  JSR GbcMech_EmitOam8x8_Near

  ; Bubble 1 (left flank, staggered +4 phase: $CF lower -> $DF upper fade)
  LDA.b $1A : LSR #2 : CLC : ADC.b #$04 : AND.b #$07
  PHA
  REP #$20 : AND.w #$00FF : TAX
  LDA.l GbcMech_BubbleSwayX,X : EOR.w #$00FF : INC A : SEC : SBC.w #$0006
  LDY.b $00 : JSR GbcMech_AddSigned8ToY_Near : STA.b $04
  LDA.l GbcMech_BubbleRiseY,X
  LDY.b $02 : JSR GbcMech_AddSigned8ToY_Near : STA.b $06
  SEP #$20
  PLA : CMP.b #$04 : BCS .b1_fade
    LDA.b #$CF : BRA .b1_tile
.b1_fade
    LDA.b #$DF
.b1_tile
  STA.b $08
  LDA.b #$24 : STA.b $09
  JSR GbcMech_EmitOam8x8_Near

.pop_done
  REP #$30
  PLA : STA.b $0C : PLA : STA.b $0A : PLA : STA.b $08 : PLA : STA.b $06
  PLA : STA.b $04 : PLA : STA.b $02 : PLA : STA.b $00
  PLD : PLB : PLY : PLX : PLA : PLP
  RTL
}

GbcMech_Bank62End:
print "GbcMech Bank62 End:               ", pc, " (", dec($62A800-GbcMech_Bank62End), " B left before $62A800)"
assert pc() <= $62A800, "GbcMech exceeded Bank $62 slice ($629800..$62A7FF before Minish warps)"
pullpc

; =============================================================================
; Fortress of Secrets (D9) Mechanics — Color Floor Puzzle & GBC Minecart Guard
;
; Included from Dungeons/dungeons.asm in Bank $2A upper tail ($2AF820-$2AFFFF,
; 2,016 B after Sprites/NPCs/dream_wisdom.asm DreamMemory_ZeldaPal_end).
; Zero bytes added to Bank $2C (except 10 B dispatch in CustomTag) and minimal
; JSL guards in Sprites/Objects/minecart.asm (Bank $31).
;
; Exclusive WRAM ($7ECFF8-$7ECFFB, 4 B):
;   $7ECFF8 D9ColorFloor_RoomLo   - low byte of last initialized D9 room ($FF=none)
;   $7ECFF9 D9ColorFloor_LastCell - packed (ty & $F0) | ((tx >> 4) & $0F) ($FF=none)
;   $7ECFFA D9ColorFloor_State    - bit 0: solved flag (1 = solved this visit)
;   $7ECFFB D9ColorFloor_ToggleCt - step-toggle count this visit
;
; Room Scope (strictly Eon Abyss SavedWorld == $40, indoors $1B != 0, $A1/$048F == 0):
;   Main D9 Fortress: $00C, $01C, $06D, $05C, $05D, $04D, $03D, $06B, $02D, $01D, $00D
;   Frost Wing:       $08B, $08C, $09B, $09C, $09D
;   EXCLUDED:         $04C (held for ItemForge), Sanctum ($000/$002/$010), all LW rooms
;                     (D6 Goron Mines $77..$DA, D3/D4/D5/D7/D8).
; =============================================================================

D9ColorFloor_RoomLo   = $7ECFF8
D9ColorFloor_LastCell = $7ECFF9
D9ColorFloor_State    = $7ECFFA
D9ColorFloor_ToggleCt = $7ECFFB

; Oracle-style 3-color floor cycle (BG1 16-bit tilemap words at $7E2000):
;   Blue ($0DED) -> Yellow ($11EE) -> Red ($19EE, target) -> Blue ($0DED)
!D9CF_TileBlue   = $0DED
!D9CF_TileYellow = $11EE
!D9CF_TileRed    = $19EE
!D9CF_QueueLimit = $01E0

; GBC Fortress Minecart OAM palette bits (SP-2 metallic steel/blue; replaces D6 SP-6)
!FortressD9_CartPalBits = $04

FortressD9_MechanicsStart:

; -----------------------------------------------------------------------------
; Room membership guards (M=8, X=8; preserve A, X, Y, DBR; return C=1 in D9).
; -----------------------------------------------------------------------------
FortressD9_IsRoom:
{
  PHA
  LDA.b $1B : BEQ .no
  LDA.l SavedWorld : CMP.b #$40 : BNE .no
  LDA.b $A1 : BNE .no
  LDA.b $A0
  JSR FortressD9_CheckRoomByte : BCC .no
  PLA : SEC : RTL
  .no
  PLA : CLC : RTL
}

; Sprite prep runs during room transitions when $048E/$048F names the incoming room.
FortressD9_IsLoadedRoom:
{
  PHA
  LDA.b $1B : BEQ .no
  LDA.l SavedWorld : CMP.b #$40 : BNE .no
  LDA.w $048F : BNE .no
  LDA.w $048E
  JSR FortressD9_CheckRoomByte : BCC .no
  PLA : SEC : RTL
  .no
  PLA : CLC : RTL
}

; Entry: M=8, X=8, A = room low byte. Preserves X, Y, DBR. C=1 if in D9 roster.
FortressD9_CheckRoomByte:
{
  PHB : PHK : PLB
  PHX : PHY
  LDX.b #$00
  .scan
    LDY.w FortressD9_RoomTable, X
    CPY.b #$FF : BEQ .miss
    CMP.w FortressD9_RoomTable, X : BEQ .hit
    INX
    BRA .scan
  .hit
  PLY : PLX
  PLB
  SEC
  RTS
  .miss
  PLY : PLX
  PLB
  CLC
  RTS
}

; Owned Fortress D9 rooms (16 rooms; Room $04C intentionally excluded for ItemForge).
FortressD9_RoomTable:
  db $0C, $1C, $6D, $5C, $5D, $4D, $3D, $6B, $2D, $1D, $0D
  db $8B, $8C, $9B, $9C, $9D
  db $FF

; -----------------------------------------------------------------------------
; GBC Fortress Minecart OAM palette mapper.
; Entry: M=8, X=8, A = base OAM property byte ($3D/$7D). Preserves X, Y, DBR.
; Outside Fortress D9 (e.g. D6 Goron Mines), returns A byte-for-byte unchanged.
; Inside Fortress D9, preserves V/H flip + priority + name table and selects SP-2.
; -----------------------------------------------------------------------------
FortressD9_MinecartOamProps:
{
  JSL FortressD9_IsRoom : BCC .keep
    AND.b #$F1
    ORA.b #!FortressD9_CartPalBits
  .keep
  RTL
}

; -----------------------------------------------------------------------------
; Reset Color Floor transient WRAM for room low byte A.
; Entry/Exit: M=8, X=8, A = room low byte ($FF to force invalidate).
; -----------------------------------------------------------------------------
FortressD9_ColorFloor_Reset:
{
  STA.l D9ColorFloor_RoomLo
  LDA.b #$FF : STA.l D9ColorFloor_LastCell
  LDA.b #$00 : STA.l D9ColorFloor_State
  STA.l D9ColorFloor_ToggleCt
  RTL
}

; -----------------------------------------------------------------------------
; RoomTag $39 (CustomTag) handler for Fortress D9 Color Floor puzzles.
; Entry: M=8, X=8, D=0, WRAM-mirrored DBR. Preserves P, DBR, X, Y, and DP $0E.
; Clobbers A and DP $00-$0B.
; -----------------------------------------------------------------------------
; Vanilla room-flag persistence for solved Color Floor rooms (0 new SRAM bytes):
;   live $0403 bit 5 ($20, SetRoomFlag) <-> SRAM $7EF001 + (room*2) bit 1 ($02).
FortressD9_ColorFloor_IsRoomFlagSet:
{
  LDA.w $0403 : BIT.b #$20 : BNE .set
  REP #$30
  LDA.b $A0 : AND.w #$00FF : ASL A : TAX
  SEP #$20
  LDA.l $7EF001, X : BIT.b #$02
  SEP #$10
  BNE .set
  CLC : RTS
.set
  SEC : RTS
}

FortressD9_ColorFloor_SetRoomFlag:
{
  LDA.w $0403 : ORA.b #$20 : STA.w $0403
  REP #$30
  LDA.b $A0 : AND.w #$00FF : ASL A : TAX
  SEP #$20
  LDA.l $7EF001, X : ORA.b #$02 : STA.l $7EF001, X
  SEP #$10
  RTS
}

FortressD9_ColorFloor_Main:
{
  PHB : PHK : PLB
  PHP : PHX : PHY

  ; 1. Persistent solved check: if this D9 room was solved on an earlier visit,
  ;    re-open any closed trap shutters immediately on re-entry (zero softlock)
  ;    and skip tile toggles.
  JSR FortressD9_ColorFloor_IsRoomFlagSet : BCC .not_persisted
    JSR FortressD9_ColorFloor_SetRoomFlag
    LDA.b $A0 : STA.l D9ColorFloor_RoomLo
    LDA.l D9ColorFloor_State : ORA.b #$01 : STA.l D9ColorFloor_State
    LDA.w $0468 : ORA.w $068E : ORA.w $0690 : BEQ .persisted_open
      STZ.w $0468 : STZ.w $068E : STZ.w $0690
      LDA.b #$05 : STA.b $11 ; visibly open trap shutters on re-entry
  .persisted_open
    LDA.b #$01 : STA.w $0466
    BRL .exit
  .not_persisted

  ; 2. Unsolved room: reset transient WRAM whenever $A0 changed OR a stale
  ;    transient solved bit ($01) survived exiting to a non-Tag-$39 room.
  LDA.b $A0 : CMP.l D9ColorFloor_RoomLo : BNE .do_reset
  LDA.l D9ColorFloor_State : BIT.b #$01 : BEQ .same_room
  .do_reset
    LDA.b $A0 : JSL FortressD9_ColorFloor_Reset
  .same_room

  ; Already solved on this visit -> no further tile toggles.
  LDA.l D9ColorFloor_State : BIT.b #$01 : BEQ .active
    BRL .exit
  .active

  ; Pack Link's feet 16x16 cell: (ty & $F0) | ((tx & $F0) >> 4).
  LDA.b $20 : CLC : ADC.b #$10 : AND.b #$F0 : STA.b $00
  LDA.b $22 : CLC : ADC.b #$08 : AND.b #$F0
  LSR A : LSR A : LSR A : LSR A
  ORA.b $00
  CMP.l D9ColorFloor_LastCell : BNE .new_cell
    BRL .exit
  .new_cell
  STA.l D9ColorFloor_LastCell

  ; Compute BG1 tilemap word offset ($7E2000) for Link's feet 16x16 cell.
  REP #$30
  LDA.b $22 : CLC : ADC.w #$0008 : AND.w #$01F0 : LSR #2 : STA.b $00
  LDA.b $20 : CLC : ADC.w #$0010 : AND.w #$01F0 : ASL #4 : CLC : ADC.b $00 : STA.b $06
  TAX

  LDA.l $7E2000, X
  CMP.w #!D9CF_TileBlue : BEQ .to_yellow
  CMP.w #!D9CF_TileYellow : BEQ .to_red
  CMP.w #!D9CF_TileRed : BEQ .to_blue
    BRL .exit_sep

  .to_yellow
    LDA.w #!D9CF_TileYellow : BRA .apply
  .to_red
    LDA.w #!D9CF_TileRed : BRA .apply
  .to_blue
    LDA.w #!D9CF_TileBlue
  .apply
  STA.b $04

  ; Update all four 8x8 quadrants in live BG1 tilemap ($7E2000).
  LDX.b $06
  LDA.b $04 : STA.l $7E2000, X
  ORA.w #$8000 : STA.l $7E2080, X
  LDA.b $04 : ORA.w #$4000 : STA.l $7E2002, X
  ORA.w #$8000 : STA.l $7E2082, X

  ; Queue 4x 1-word VRAM uploads into NMI queue ($1000) if headroom permits.
  LDA.w $1000 : CMP.w #!D9CF_QueueLimit : BCS .skip_nmi
    TAX
    LDA.b $04 : STA.w $1006, X
    ORA.w #$8000 : STA.w $100C, X
    LDA.b $04 : ORA.w #$4000 : STA.w $1012, X
    ORA.w #$8000 : STA.w $1018, X

    LDA.w #$0000 : JSR FortressD9_DrawOneCorner : STA.w $1002, X
    LDA.w #$0080 : JSR FortressD9_DrawOneCorner : STA.w $1008, X
    LDA.w #$0002 : JSR FortressD9_DrawOneCorner : STA.w $100E, X
    LDA.w #$0082 : JSR FortressD9_DrawOneCorner : STA.w $1014, X

    LDA.w #$0100
    STA.w $1004, X : STA.w $100A, X : STA.w $1010, X : STA.w $1016, X
    LDA.w #$FFFF : STA.w $101A, X

    TXA : CLC : ADC.w #$0018 : STA.w $1000
  .skip_nmi

  SEP #$30
  LDA.b #$01 : STA.b $14      ; request NMI BG1 queue upload
  LDA.b #$0C : STA.w $012F    ; step-toggle click SFX
  LDA.l D9ColorFloor_ToggleCt : INC A : STA.l D9ColorFloor_ToggleCt

  JSR FortressD9_ColorFloor_CheckSolved
  BRA .exit

  .exit_sep
  SEP #$30
  .exit
  PLY : PLX : PLP : PLB
  RTL
}

; Convert BG1 tilemap word offset ($06 + A) to big-endian VRAM word address
; expected by the $1000 NMI queue (uses DP $08/$0A only; preserves $0E and X).
; Entry/Exit: M=16, X=16.
FortressD9_DrawOneCorner:
{
  CLC : ADC.b $06 : STA.b $0A
  AND.w #$0040
  LSR A : LSR A : LSR A : LSR A
  XBA : STA.b $08

  LDA.b $0A : AND.w #$303F : LSR A : ORA.b $08 : STA.b $08
  LDA.b $0A : AND.w #$0F80 : LSR A : LSR A : ORA.b $08
  XBA
  RTS
}

; Scan all 32x32 16x16 top-left cells of $7E2000 (row*0x100 + col*4).
; Solved iff at least one !D9CF_TileRed exists AND zero !D9CF_TileBlue/Yellow remain.
; Entry/Exit: M=8, X=8. Clobbers A, X, Y, DP $00-$09.
FortressD9_ColorFloor_CheckSolved:
{
  REP #$30
  STZ.b $08                  ; $08 = count/flag of target Red tiles found
  LDA.w #$1F00 : STA.b $00   ; row base ($1F00 down to $0000)

  .row_loop
    LDA.b $00 : ORA.w #$007C : TAX ; col 31 top-left ($00 + $7C) down to col 0
    LDY.w #$0020                   ; 32 16x16 columns per row (zero wrap risk)
    .col_loop
      LDA.l $7E2000, X
      CMP.w #!D9CF_TileBlue : BEQ .unsolved
      CMP.w #!D9CF_TileYellow : BEQ .unsolved
      CMP.w #!D9CF_TileRed : BNE .next_col
        INC.b $08
      .next_col
      DEX #4
      DEY : BNE .col_loop
    LDA.b $00 : BEQ .scan_done
    SEC : SBC.w #$0100 : STA.b $00
    BRA .row_loop

  .scan_done
  LDA.b $08 : BEQ .unsolved  ; room has 0 puzzle tiles -> never false-solve

  SEP #$30
  LDA.l D9ColorFloor_State : ORA.b #$01 : STA.l D9ColorFloor_State
  JSR FortressD9_ColorFloor_SetRoomFlag
  ; Trigger standard ALTTP shutter/chest puzzle-solve completion!
  STZ.w $0468
  STZ.w $068E
  STZ.w $0690
  LDA.b #$05 : STA.b $11     ; animate shutters open
  LDA.b #$1B : STA.w $012F   ; puzzle-solved chime
  LDA.b #$01 : STA.w $0466   ; room puzzle-chest / switch trigger flag
  RTS

  .unsolved
  SEP #$30
  RTS
}

FortressD9_MechanicsEnd:

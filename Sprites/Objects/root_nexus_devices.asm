; =========================================================
; Root Nexus devices (Hall of Secrets heartwood network, rooms $0129-$012F)
;
; Dungeon subtypes of the Deku Leaf sprite. Sprite_DekuLeaf_Long/_Prep JML
; here when SprSubtype != 0; subtype 0 stays the Deku flower / whirlpool.
;
;   1-4  spore vent, phase 0-3: re-lifts a gliding Deku Link while its phase
;        is active. Phase = (FrameCounter >> 6) & 3, so vents 1..4 pulse in
;        sequence (64 frames each, 256-frame cycle).
;   5    spore vent, always on.
;   8-11 sap current emitter, dir N/S/W/E: while a surface swimmer is in the
;        emitter's lane, writes !SeaCurrentDir = dir | $80. The Zora swim latch
;        turns that into the normal sea-current push (Masks/zora_mask.asm).
;   12   root curtain: walls the deep-water column below it on collision map b
;        (surface swimmers), leaves map a open (divers pass under), and blocks
;        resurfacing under it via !RootCurtainOverhead (Dungeons/dive_gate.asm).
;   13   rolling log: lies E-W (48x16, solid). A + Power Glove while facing it
;        tips it N-S (16x48 south of its west end), writing a floor bridge.
;        Not persistent: resets on room entry.
;
; Placeholder graphics only (log reuses the cloud bridge chars); vents and
; currents draw no OAM. Room visuals are authored separately.
;
; Entry (both): M=8, X=8, X = sprite slot. Exit: RTL, X preserved.
; =========================================================

!RootNexus_SubVentFirst   = $01
!RootNexus_SubVentAlways  = $05
!RootNexus_SubCurrentN    = $08
!RootNexus_SubCurrentE    = $0B
!RootNexus_SubCurtain     = $0C
!RootNexus_SubLog         = $0D

!RootNexus_CurtainMaxRows = 48
!RootNexus_LogTipFrames   = 24
; Same byte as !SeaCurrentDir (Masks/zora_mask.asm, assembled after Sprites;
; it asserts the two match).
!RootNexus_SeaCurrentDir  = $0AB9

RootNexus_Device_Prep:
{
  PHB : PHK : PLB
  STZ.w SprAction, X
  STZ.w SprMiscB, X               ; curtain rows / log timer
  STZ.w SprMiscF, X               ; curtain sized flag
  LDA.b #$04 : STA.w SprNbrOAM, X
  PLB
  RTL
}

RootNexus_Device_Long:
{
  PHB : PHK : PLB
  LDA.w SprSubtype, X : CMP.b #!RootNexus_SubLog : BNE +
    JSR RootNexus_Log_Draw
  +
  JSL Sprite_CheckActive : BCC .done
  JSR RootNexus_CacheXY

  LDA.w SprSubtype, X
  CMP.b #!RootNexus_SubLog : BNE +
    JSR RootNexus_Log : BRA .done
  +
  CMP.b #!RootNexus_SubCurtain : BNE +
    JSR RootNexus_Curtain : BRA .done
  +
  CMP.b #!RootNexus_SubCurtain : BCS .done   ; 14+ unused
  CMP.b #!RootNexus_SubCurrentN : BCC +
    JSR RootNexus_Current : BRA .done
  +
  CMP.b #!RootNexus_SubVentAlways+1 : BCS .done
    JSR RootNexus_Vent
  .done
  PLB
  RTL
}

; SprCachedX/Y = sprite X/Y (16-bit). Vents/currents/curtains never call
; Sprite_PrepOamCoord, so the cache is filled here.
RootNexus_CacheXY:
{
  LDA.w SprX, X  : STA.w SprCachedX
  LDA.w SprXH, X : STA.w SprCachedX+1
  LDA.w SprY, X  : STA.w SprCachedY
  LDA.w SprYH, X : STA.w SprCachedY+1
  RTS
}

; Carry set when Link's ground point is within the sprite's 16x16 cell plus
; a small margin (same window as the Deku flower check).
RootNexus_CheckPlayerOn:
{
  REP #$20
  LDA.b $22 : CLC : ADC.w #$0009 : CMP.w SprCachedX : BCC .out
  LDA.b $22 : SEC : SBC.w #$0009 : CMP.w SprCachedX : BCS .out
  LDA.b $20 : CLC : ADC.w #$0012 : CMP.w SprCachedY : BCC .out
  LDA.b $20 : SEC : SBC.w #$0012 : CMP.w SprCachedY : BCS .out
  SEP #$21
  RTS
  .out
  SEP #$20
  CLC
  RTS
}

; $00 (16-bit) = collision cell index (0-$0FFF) of the sprite origin.
RootNexus_SpriteCell:
{
  REP #$20
  LDA.w SprCachedX : AND.w #$01FF : LSR #3 : STA.b $00
  LDA.w SprCachedY : AND.w #$01F8 : ASL #3 : CLC : ADC.b $00 : STA.b $00
  SEP #$20
  RTS
}

; =========================================================
; Spore vent (subtypes 1-5)

RootNexus_Vent:
{
  ; Active? Subtype 5 always; 1-4 when (FrameCounter >> 6) & 3 == subtype - 1.
  LDA.w SprSubtype, X : CMP.b #!RootNexus_SubVentAlways : BEQ .active
  DEC A : STA.b $00
  LDA.b $1A : ROL #3 : AND.b #$03 : CMP.b $00 : BEQ .active
  ; Telegraph: last 16 frames of the previous phase, sparkle every 8 frames.
  INC A : AND.b #$03 : CMP.b $00 : BNE .return
  LDA.b $1A : AND.b #$3F : CMP.b #$30 : BCC .return
  AND.b #$07 : BNE .return
    PHX : JSL Sprite_SpawnSparkleGarnish : PLX
  .return
  RTS

  .active
  LDA.b $1A : AND.b #$0F : BNE +
    PHX : JSL Sprite_SpawnPoofGarnish : PLX
  +
  ; Re-lift a gliding Deku Link over the vent (same boost as a chained flower).
  ; Never touches $71 (on-flower flag): vents are not burrow spots.
  LDA.w $02B2 : CMP.b #$01 : BNE .return
  LDA.b $5D : CMP.b #$0A : BNE .return
  LDA.b $70 : CMP.b #$01 : BNE .return
  LDA.b $5C : CMP.b #$E0 : BCS .return
  JSR RootNexus_CheckPlayerOn : BCC .return
    LDA.b #$FF : STA.b $5C
    LDA.b #$12 : STA.b $24
    STZ.b $25
    PHX
    LDA.b #$21 : JSL SpriteSFX_QueueSFX2WithPan
    PLX
  RTS
}

; =========================================================
; Sap current emitter (subtypes 8-11 = N/S/W/E)
; Lane: E/W emitters cover a 32 px band centred on the emitter row, the full
; room width; N/S emitters cover a 32 px column band, the full room height.

RootNexus_Current:
{
  LDA.b $5D : CMP.b #$04 : BNE .return
  LDA.w SprSubtype, X : CMP.b #!RootNexus_SubCurrentN+2 : BCS .east_west
    ; N/S: |($22 + 8) - (SprX + 8)| < 16
    REP #$20
    LDA.b $22 : SEC : SBC.w SprCachedX
    BRA .lane
  .east_west
    ; E/W: |($20 + 12) - (SprY + 8)| < 16
    REP #$20
    LDA.b $20 : CLC : ADC.w #$0004 : SEC : SBC.w SprCachedY
  .lane
  BPL + : EOR.w #$FFFF : INC A : +
  CMP.w #$0010
  SEP #$20
  BCS .return
    ; Push only while the cell ahead is open. A swimmer pinned against a wall
    ; loses all swim speed to the wall check each frame and cannot steer out.
    JSR RootNexus_CurrentAheadOpen : BCC .return
    LDA.w SprSubtype, X : SEC : SBC.b #!RootNexus_SubCurrentN-1
    ORA.b #$80 : STA.w !RootNexus_SeaCurrentDir
  .return
  RTS
}

; Carry set when the collision cell just ahead of Link in the emitter's push
; direction is floor ($00), deep water ($08) or shallow water ($09) on Link's
; collision map ($EE: 0 = map a $7F2000, 1 = map b $7F3000).
; Entry: M=8, X=8, X = sprite slot, DBR = this bank. Preserves X; clobbers A, Y, $00.
RootNexus_CurrentAheadOpen:
{
  PHX
  LDA.w SprSubtype, X : SEC : SBC.b #!RootNexus_SubCurrentN
  ASL A : TAY                     ; 0/2/4/6 = N/S/W/E
  REP #$30
  LDA.b $22 : CLC : ADC.w .dx, Y : AND.w #$01FF : LSR #3 : STA.b $00
  LDA.b $20 : CLC : ADC.w .dy, Y : AND.w #$01F8 : ASL #3
  CLC : ADC.b $00 : TAX
  SEP #$20
  LDA.b $EE : BNE .map_b
    LDA.l $7F2000, X : BRA .test
  .map_b
    LDA.l $7F3000, X
  .test
  SEP #$10
  PLX
  CMP.b #$00 : BEQ .open
  CMP.b #$08 : BEQ .open
  CMP.b #$09 : BEQ .open
  CLC
  RTS
  .open
  SEC
  RTS

  ; Probe offsets from Link's origin ($22, $20), one pixel past his body.
  .dx
  dw $0008, $0008, $FFFF, $0010   ; N, S, W, E
  .dy
  dw $0007, $0018, $000C, $000C
}

; =========================================================
; Root curtain (subtype 12)
; First active frame: count deep-water ($08) cells on map b straight down from
; the sprite origin (max 48 rows). Every frame: write those rows, 2 cells wide,
; as wall ($01) on map b only. Map a is untouched, so the diver walks under.

RootNexus_Curtain:
{
  JSR RootNexus_SpriteCell
  LDA.w SprMiscF, X : BNE .sized
    PHX : PHB
    PEA.w $7F7F : PLB : PLB
    REP #$10
    LDX.b $00
    LDY.w #$0000
    .measure
      LDA.w $3000, X : CMP.b #$08 : BNE .measured
      INY : CPY.w #!RootNexus_CurtainMaxRows : BEQ .measured
      REP #$20
      TXA : CLC : ADC.w #$0040 : TAX
      SEP #$20
      CPX.w #$1000 : BCC .measure
    .measured
    STY.b $02
    SEP #$10
    PLB : PLX
    LDA.b $02 : STA.w SprMiscB, X
    LDA.b #$01 : STA.w SprMiscF, X
  .sized

  LDA.w SprMiscB, X : BEQ .return
  STA.b $02 : STZ.b $03
  ; Wall the column on map b.
  PHX : PHB
  PEA.w $7F7F : PLB : PLB
  REP #$10
  LDX.b $00
  LDY.b $02
  .row
    LDA.b #$01 : STA.w $3000, X : STA.w $3001, X
    REP #$20
    TXA : CLC : ADC.w #$0040 : TAX
    SEP #$20
    DEY : BNE .row
  SEP #$10
  PLB : PLX

  ; Diver under the curtain? Mark it for DiveGate_CanSurface (consumed there).
  LDA.l $7E0AAB : BEQ .return     ; !ZoraDiving
  REP #$20
  ; x: |$22 - SprX| < 16
  LDA.b $22 : SEC : SBC.w SprCachedX
  BPL + : EOR.w #$FFFF : INC A : +
  CMP.w #$0010 : BCS .out
  ; y: Link body ($20+8 .. $20+23) overlaps [SprY, SprY + rows*8)
  LDA.b $20 : CLC : ADC.w #$0017 : CMP.w SprCachedY : BCC .out
  LDA.b $02 : AND.w #$00FF : ASL #3 : CLC : ADC.w SprCachedY : STA.b $04
  LDA.b $20 : CLC : ADC.w #$0008 : CMP.b $04 : BCS .out
    SEP #$20
    LDA.b #$01 : STA.l !RootCurtainOverhead
    RTS
  .out
  SEP #$20
  .return
  RTS
}

; =========================================================
; Rolling log (subtype 13)
; SprAction 0 = E-W (cells 6x2 at origin are wall), 1 = tipping (timer in
; SprMiscB), 2 = N-S bridge (cells 2x6 from origin+16 px are floor).

RootNexus_Log:
{
  JSR RootNexus_SpriteCell
  LDA.w SprAction, X : BEQ .east_west
  CMP.b #$01 : BEQ .tipping
    JMP RootNexus_Log_WriteBridge

  .tipping
  DEC.w SprMiscB, X : BNE +
    LDA.b #$02 : STA.w SprAction, X
    PHX
    LDA.b #$21 : JSL SpriteSFX_QueueSFX2WithPan
    PLX
    JSR RootNexus_Log_ClearEastWest
    JMP RootNexus_Log_WriteBridge
  +
  RTS

  .east_west
  JSR RootNexus_Log_WriteEastWest
  ; A new press, Power Glove or better, on foot, not recoiling.
  LDA.b $F6 : BPL .return
  LDA.l $7EF354 : BEQ .return
  LDA.b $5D : BNE .return
  LDA.b $4D : BNE .return
  ; Probe one step in front of Link: up (x+8,y+4), down (x+8,y+28),
  ; left (x-4,y+16), right (x+20,y+16). Must land in [x, x+48) x [y, y+16).
  REP #$20
  LDA.b $22 : CLC : ADC.w #$0008 : STA.b $04
  LDA.b $20 : CLC : ADC.w #$0010 : STA.b $06
  LDA.b $2F : AND.w #$00FF : TAY
  LDA.b $04 : CLC : ADC.w RootNexus_Log_ProbeX, Y : SEC : SBC.w SprCachedX
  CMP.w #$0030 : BCS .miss
  LDA.b $06 : CLC : ADC.w RootNexus_Log_ProbeY, Y : SEC : SBC.w SprCachedY
  CMP.w #$0010 : BCS .miss
    SEP #$20
    LDA.b #$01 : STA.w SprAction, X
    LDA.b #!RootNexus_LogTipFrames : STA.w SprMiscB, X
    PHX
    LDA.b #$1D : JSL SpriteSFX_QueueSFX2WithPan
    PLX
    RTS
  .miss
  SEP #$20
  .return
  RTS
}

; Indexed by facing $2F (0 up, 2 down, 4 left, 6 right).
RootNexus_Log_ProbeX:
  dw $0000, $0000, $FFF4, $000C
RootNexus_Log_ProbeY:
  dw $FFF4, $000C, $0000, $0000

; Write A to the E-W footprint (6 cells x 2 rows at $00) on map a.
RootNexus_Log_WriteEastWest:
{
  LDA.b #$01
  BRA RootNexus_Log_FillEastWest
}

RootNexus_Log_ClearEastWest:
{
  LDA.b #$00
}

RootNexus_Log_FillEastWest:
{
  STA.b $02
  PHX : PHB
  PEA.w $7F7F : PLB : PLB
  REP #$10
  LDX.b $00
  LDY.w #$0002
  .row
    LDA.b $02
    STA.w $2000, X : STA.w $2001, X : STA.w $2002, X
    STA.w $2003, X : STA.w $2004, X : STA.w $2005, X
    REP #$20
    TXA : CLC : ADC.w #$0040 : TAX
    SEP #$20
    DEY : BNE .row
  SEP #$10
  PLB : PLX
  RTS
}

; Bridge: cells 2 wide x 6 rows starting 2 rows below the origin = floor ($00).
RootNexus_Log_WriteBridge:
{
  PHX : PHB
  PEA.w $7F7F : PLB : PLB
  REP #$30
  LDA.b $00 : CLC : ADC.w #$0080 : TAX
  SEP #$20
  LDY.w #$0006
  .row
    LDA.b #$00 : STA.w $2000, X : STA.w $2001, X
    REP #$20
    TXA : CLC : ADC.w #$0040 : TAX
    SEP #$20
    DEY : BNE .row
  SEP #$10
  PLB : PLX
  RTS
}

; ---------------------------------------------------------
; Log draw: 3 tiles 16x16. Placeholder chars (cloud bridge set).

RootNexus_Log_TileX:
  dw 0, 16, 32                    ; E-W
  dw 0, 10, 20                    ; tipping (diagonal)
  dw 0,  0,  0                    ; N-S
RootNexus_Log_TileY:
  dw 0,  0,  0
  dw 4, 14, 24
  dw 16, 32, 48
RootNexus_Log_Props:
  db $12, $12, $52                ; E-W
  db $12, $12, $52                ; tipping
  db $12, $92, $92                ; N-S

RootNexus_Log_Draw:
{
  JSL Sprite_PrepOamCoord : BCC .on_screen
    RTS
  .on_screen
  LDA.b #$0C
  JSL OAM_AllocateFromRegionB

  ; $06 = base row index (0, 3, 6) for the current state.
  LDA.w SprAction, X : CMP.b #$03 : BCC + : LDA.b #$02 : +
  STA.b $06 : ASL A : CLC : ADC.b $06 : STA.b $06

  PHX
  LDX.b #$02
  LDY.b #$00
  .tile
    PHX
    TXA : CLC : ADC.b $06 : PHA   ; table index
    ASL A : TAX
    REP #$20
    LDA.b $00 : CLC : ADC.w RootNexus_Log_TileX, X : STA.b ($90), Y
    AND.w #$0100 : STA.b $0E
    INY
    LDA.b $02 : CLC : ADC.w RootNexus_Log_TileY, X : STA.b ($90), Y
    CLC : ADC.w #$0010 : CMP.w #$0100
    SEP #$20
    BCC +
      LDA.b #$F0 : STA.b ($90), Y : STA.b $0E
    +
    PLX
    INY
    LDA.b #$42 : STA.b ($90), Y
    INY
    LDA.w RootNexus_Log_Props, X : STA.b ($90), Y
    PHY
    TYA : LSR #2 : TAY
    LDA.b #$02 : ORA.b $0F : STA.b ($92), Y
    PLY : INY
    PLX : DEX : BPL .tile
  PLX
  RTS
}

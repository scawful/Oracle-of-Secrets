; ==============================================================================
; Sprites/NPCs/great_fairy.asm — Custom Green Great Fairy (Sprite $C8)
; ==============================================================================
; Modular custom wrapper + 29x48 2-frame emerald Great Fairy renderer + 3-stage
; NMI VRAM streamer in Bank $32 (0 bytes in Bank $2B, 0 spriteset edits, 0
; conflict with Arrghus on g=$AC).
;
; Architecture:
;   - Hooks $06:BFF4 (vanilla Sprite $C8 main trampoline -> $1DC21A) and
;     $1D:C5D0 (vanilla BigFairy_Draw), and bumps $0DB080+$C8 OAM slots $04->$07
;     (6 x 16x16 body tiles + shadow headroom).
;   - Subtype 0 (default — existing Fairy Fountain rooms $008, $02C, $114, $115,
;     $116 and $72 Wishing Pond spawns): preserves 100% of vanilla healing,
;     Wishing Pond upgrade, sparkle spawning, and dialogue flow via JML $1DC21A,
;     while rendering our 29x48 emerald Green Great Fairy via $1D:C5D0 hook!
;   - Subtype 1 (Custom OOS Fountain Blessing): standalone custom state machine
;     with animated 2-frame wings, solicited dialogue (room-extensible via
;     GreatFairy_CustomMsgTable), full HP + full Magic restore, and Fairy chime.
;   - Subtype 2 (Custom OOS Event Hook): extensible subtype slot for future
;     custom Great Fairy story/reward events.
;
; Palette: Exact 7-for-7 match with live ROM aux3[$03] (OBJ5, attr $2B/$6B).
; GreatFairy_SyncPalette copies the 7 BGR555 words into PALB_SPR5A+2
; ($7EC4A2..$7EC4AF) and PAL_SPR5A+2 ($7EC6A2..$7EC6AF) + INC $15 once per room,
; leaving PALB_SPR5B ($7EC4B0, Mirror Shield C8/C12-C15) completely untouched.
;
; VRAM: 768 bytes (6 x 16x16 mirrored left-half blocks) streamed into Page 1
; Slot 2 ($5800-$59BF, CHR $80/$82/$84 F1, $86/$88/$8A F2) in 3 VBlank frames
; (<= 256 B/frame).
; ==============================================================================

!GREAT_FAIRY_NMI_UPLOAD = 1

pushpc

; Bump Sprite $C8 OAM slot budget from 4 -> 8 (6 mirrored 16x16 body tiles + 2x 8x8 shadow)
assert read1($0DB080+$C8) == $04, "Vanilla Sprite $C8 OAM count moved"
org $0DB080+$C8 ; @hook module=Sprites name=GreatFairy_OamSlots kind=data protected_size=1
  db $08

; Intercept Sprite $C8 main trampoline ($06:BFF4: JSL $1DC21A : RTS)
assert read4($06BFF4) == $1DC21A22 && read1($06BFF8) == $60, "Vanilla Sprite $C8 main trampoline moved"
org $06BFF4 ; @hook module=Sprites name=GreatFairy_MainHook kind=jsl target=GreatFairy_Long expected_m=8 expected_x=8 expected_exit_m=8 expected_exit_x=8 protected_size=5
  JSL GreatFairy_Long
  RTS

; Intercept vanilla BigFairy_Draw ($1D:C5D0) to draw 29x48 Green Great Fairy
assert read4($1DC5D0) == $BDEB00A9, "Vanilla BigFairy_Draw moved"
org $1DC5D0 ; @hook module=Sprites name=GreatFairy_DrawHook kind=jsl target=GreatFairy_DrawLong expected_m=8 expected_x=8 expected_exit_m=8 expected_exit_x=8 protected_size=5
  JSL GreatFairy_DrawLong
  RTS

pullpc

GreatFairy_CodeStart:

!GreatFairy_VanillaMain   = $1DC21A
!GreatFairy_VanillaShadow = $06DC54

; ------------------------------------------------------------------------------
; Main entry intercepted from $06:BFF4 (M=8, X=8).
; Arms VRAM & OBJ5 emerald palette, then dispatches Subtype 0 -> vanilla $1DC21A
; or Subtype 1..2 -> custom OOS Great Fairy event handlers.
; ------------------------------------------------------------------------------
GreatFairy_Long:
{
  PHB : PHK : PLB
  JSR GreatFairy_EnsureVram
  JSR GreatFairy_SyncPalette

  ; Subtype 0 = preserve vanilla Fairy Fountain / Wishing Pond ($72) behavior
  LDA.w SprSubtype, X : BEQ .vanilla
    JSR GreatFairy_CustomEventDispatch
    PLB
    RTL

.vanilla
  PLB
  JML !GreatFairy_VanillaMain
}

; ------------------------------------------------------------------------------
; Ensure GreatFairy 4BPP VRAM upload is armed for current room/area.
; Preserves X.
; ------------------------------------------------------------------------------
GreatFairy_EnsureVram:
{
  LDA.l GreatFairy_VramState : BEQ .need
  JSR WorkspaceNpc_GetAreaKey
  CMP.l GreatFairy_LastArea : BNE .need
  TYA : CMP.l GreatFairy_LastInd : BNE .need
  RTS

.need
  JSR WorkspaceNpc_GetAreaKey
  STA.l GreatFairy_LastArea
  TYA : STA.l GreatFairy_LastInd
  LDA.b #$80 : STA.l GreatFairy_VramState
  ; Force OBJ5 emerald palette sync on the new room/area
  LDA.b #$FF : STA.l GreatFairy_PalSynced
  RTS
}

; ------------------------------------------------------------------------------
; Sync OBJ5 C1..C7 ($7EC4A2..$7EC4AF & $7EC6A2..$7EC6AF) to live ROM aux3[$03]
; once per room/area so all 5 Fairy Fountains ($008/$02C/$114/$115/$116) glow
; radiant emerald without touching PALB_SPR5B ($7EC4B0, Mirror Shield).
; Preserves X.
; ------------------------------------------------------------------------------
GreatFairy_SyncPalette:
{
  JSR WorkspaceNpc_GetAreaKey
  CMP.l GreatFairy_PalSynced : BEQ .already_synced
  STA.l GreatFairy_PalSynced

  PHX
  LDX.b #$00
.pal_loop
  LDA.w GreatFairy_EmeraldPal, X
  STA.l PALB_SPR5A+2, X
  STA.l PAL_SPR5A+2, X
  INX : CPX.b #14 : BNE .pal_loop
  PLX
  INC.b $15 ; NMICGRAM: request CGRAM DMA on next VBlank

.already_synced
  RTS
}

; Exact live ROM aux3[$03] BGR555 words (PC 0x0DD50A / SNES $1BD50A):
;   1=#FFFFFF, 2=#F6DE41, 3=#AC5A20, 4=#F6A46A, 5=#292929, 6=#8BDE31, 7=#009C39
GreatFairy_EmeraldPal:
  dw $7FFF, $237E, $1175, $369E, $14A5, $1B71, $1E60

; ------------------------------------------------------------------------------
; Modular Custom Event Dispatcher (SprSubtype,X >= 1).
;   Subtype 1: Custom Fountain Blessing (full HP + full Magic + custom msg table)
;   Subtype 2: Extensible Custom Event Hook (story/reward trigger slot)
; ------------------------------------------------------------------------------
GreatFairy_CustomEventDispatch:
{
  ; Always draw custom Green Great Fairy + shadow first
  JSR GreatFairy_DrawCore

  ; Gate AI logic on Sprite_CheckActive
  JSL Sprite_CheckActive : BCC .inactive

  ; Smooth 16-frame wingbeat animation in SprGfx,X ($0DC0,X — matches vanilla $1D:C4DF)
  LDA.b $1A : LSR #3 : AND.b #$03 : STA.w SprGfx, X

  ; Dispatch by clamped subtype (1 -> index 0, 2 -> index 1, >=3 -> index 0)
  LDA.w SprSubtype, X : DEC A
  CMP.b #$02 : BCC .idx_ok
    LDA.b #$00
.idx_ok
  JSL JumpTableLocal

  dw GreatFairy_Sub1_Blessing
  dw GreatFairy_Sub2_CustomEvent

.inactive
  RTS
}

; Subtype 1: Interactive emerald Great Fairy blessing (full HP + full Magic)
GreatFairy_Sub1_Blessing:
{
  JSL Sprite_PlayerCantPassThrough
  LDA.w SprAction, X : BNE .already_blessed

  ; Resolve room-specific message ID (default $015A) and solicit talk
  JSR GreatFairy_ResolveCustomMessage ; A = low byte, Y = high byte
  JSL Sprite_ShowSolicitedMessageIfPlayerFacing : BCC .done
    JSR GreatFairy_GrantFullRestore
    LDA.b #$01 : STA.w SprAction, X
.done
  RTS

.already_blessed
  ; Subsequent talk still greets Link and tops off HP/Magic cleanly
  JSR GreatFairy_ResolveCustomMessage
  JSL Sprite_ShowSolicitedMessageIfPlayerFacing : BCC .done
    JSR GreatFairy_GrantFullRestore
  RTS
}

; Subtype 2: Extensible custom event hook (greets + sets SprMiscB=1 event latch)
GreatFairy_Sub2_CustomEvent:
{
  JSL Sprite_PlayerCantPassThrough
  JSR GreatFairy_ResolveCustomMessage
  JSL Sprite_ShowSolicitedMessageIfPlayerFacing : BCC .done
    JSR GreatFairy_GrantFullRestore
    LDA.b #$01 : STA.w SprMiscB, X ; Event completed latch for custom quest hooks
.done
  RTS
}

; Restore Link's HP ($7EF36C -> $7EF36D & $7EF372 fill) + full Magic ($7EF36E = $80)
; and trigger the Fairy healing chime SFX2 $31. Preserves X.
GreatFairy_GrantFullRestore:
{
  LDA.l $7EF36C : STA.l $7EF36D ; Current HP = Max HP
  LDA.b #$00 : STA.l $7EF372    ; Clear pending heart refill delta
  LDA.b #$80 : STA.l $7EF36E    ; Full Magic meter
  LDA.b #$31 : JSL Sound_SetSfx2PanLong
  RTS
}

; Look up custom message ID for current room ($A0/$A1) in GreatFairy_CustomMsgTable.
; Out: A = message low byte, Y = message high byte (defaults to $015A). Preserves X.
GreatFairy_ResolveCustomMessage:
{
  PHX
  LDX.b #$00
.scan
  LDA.w GreatFairy_CustomMsgTable, X
  CMP.b #$FF : BEQ .default_msg
  CMP.b $A0 : BNE .next
  LDA.w GreatFairy_CustomMsgTable+1, X
  CMP.b $A1 : BNE .next
    LDA.w GreatFairy_CustomMsgTable+2, X
    LDY.w GreatFairy_CustomMsgTable+3, X
    PLX
    RTS
.next
  INX : INX : INX : INX
  BRA .scan

.default_msg
  PLX
  LDA.b #$5A
  LDY.b #$01 ; Default vanilla Great Fairy greeting ($015A)
  RTS
}

; Extensible room -> message table: db room_lo, room_hi, msg_lo, msg_hi ... $FF
GreatFairy_CustomMsgTable:
  db $FF ; Add per-room entries here as custom Great Fairy events expand!

; ------------------------------------------------------------------------------
; Draw entrypoint called from $1D:C5D0 hook (preserves caller DBR!).
; ------------------------------------------------------------------------------
GreatFairy_DrawLong:
{
  PHB : PHK : PLB
  JSR GreatFairy_DrawCore
  PLB
  RTL
}

; ------------------------------------------------------------------------------
; Core 29x48 2-Frame Green Great Fairy renderer (6 x 16x16 mirrored OAM tiles).
; Left column: x-6, prop $2B (OBJ5); Right column: x+7, prop $6B (H-flip OBJ5).
; Rows: y-24+bob, y-8+bob, y+8+bob. Calls vanilla Sprite_DrawShadow ($06DC54).
; ------------------------------------------------------------------------------
GreatFairy_DrawCore:
{
  ; Gate on completed 3-stage NMI VRAM upload (zero garbage flash).
  LDA.l GreatFairy_VramState : CMP.b #$01 : BNE .skip
  JSL Sprite_PrepOamCoord : BCC .on_screen
.skip
  RTS

.on_screen
  JSL Sprite_OAM_AllocateDeferToPlayer

  ; Compute screen coords ($00/$01 = X, $02/$03 = Y) = SprWorld - Camera ($E2/$E8)
  ; Save ground-plane screen Y on stack before applying hover elevation/bob so the
  ; 2x 8x8 shadow oval stays anchored smoothly on the fountain water surface!
  LDA.w SprX, X : STA.b $00
  LDA.w SprXH, X : STA.b $01
  LDA.w SprY, X : STA.b $02
  LDA.w SprYH, X : STA.b $03
  REP #$20
  LDA.b $00 : SEC : SBC.b $E2 : STA.b $00
  LDA.b $02 : SEC : SBC.b $E8 : STA.b $02
  PHA ; Save un-elevated ground screen Y for shadow
  SEP #$20

  ; Subtract SprHeight,X ($0F70,X) so rising/floating fairies elevate smoothly
  LDA.w SprHeight, X : STA.b $04 : STZ.b $05
  REP #$20
  LDA.b $02 : SEC : SBC.b $04 : STA.b $02
  SEP #$20

  ; Add gentle 8-step vertical hover bob (-2..+1 px)
  LDA.b $1A : LSR #3 : AND.b #$07 : TAY
  LDA.w .hover_bob, Y
  STA.b $04 : STZ.b $05
  BPL .bob_pos
    DEC.b $05
.bob_pos
  REP #$20
  LDA.b $02 : CLC : ADC.b $04 : STA.b $02
  SEP #$20

  ; Pick Frame 0 ($80/$82/$84) or Frame 1 ($86/$88/$8A) from SprGfx,X ($0DC0,X) bit 1
  LDA.w SprGfx, X : AND.b #$02 : BEQ .frame0
    LDA.b #$03 : STA.b $06 ; Offset into .row_chr for Frame 1
    BRA .emit_rows
.frame0
  STZ.b $06

.emit_rows
  LDA.b #$02 : STA.b $0C ; 16x16 OAM size
  PHX
  LDY.b #$00
  LDX.b #$00 ; Row counter 0..2 (Top, Mid, Bot)

.row_loop
  ; Compute row Y = $02 + .row_dy[X] -> ($0A/$0B)
  PHX
  TXA : ASL A : TAX
  REP #$20
  LDA.b $02 : CLC : ADC.w .row_dy, X : STA.b $0A
  SEP #$20
  PLX

  ; Lookup row CHR byte -> $0E
  PHX
  TXA : CLC : ADC.b $06 : TAX
  LDA.w .row_chr, X : STA.b $0E
  PLX

  ; Left 16x16 tile (x - 6, prop $2B = Prio 2 | OBJ5 | Page 1)
  REP #$20
  LDA.b $00 : CLC : ADC.w #$FFFA : STA.b $08
  SEP #$20
  LDA.b #$2B : STA.b $0D
  JSR WorkspaceNpc_EmitOam

  ; Right 16x16 mirrored tile (x + 7, prop $6B = H-flip | Prio 2 | OBJ5 | Page 1)
  ; 15-col left half (0..14) + H-flipped at +13 -> exact 29px centered silhouette!
  REP #$20
  LDA.b $00 : CLC : ADC.w #$0007 : STA.b $08
  SEP #$20
  LDA.b #$6B : STA.b $0D
  JSR WorkspaceNpc_EmitOam

  INX : CPX.b #$03 : BNE .row_loop
  PLX

  ; Emit crisp 16x8 oval ground shadow as 2 x 8x8 Page-0 tiles ($6C left, $6D right)
  ; with fixed Prio 2 ($28) so it stays rock-steady above blue fountain water and
  ; never draws the indoor lower row ($7C/$7D) of vanilla's 16x16 $6C shadow tile!
  REP #$20
  PLA : CLC : ADC.w #$000A : STA.b $0A ; Y = groundY + 10 (matches vanilla $06DC54)
  LDA.b $00 : STA.b $08                ; Left shadow half at baseX
  SEP #$20
  STZ.b $0C                            ; 8x8 OAM size
  LDA.b #$28 : STA.b $0D               ; Prio 2 | SP4 ($08) | Page 0 ($00)
  LDA.b #$6C : STA.b $0E               ; Page-0 shadow oval left 8x8
  JSR WorkspaceNpc_EmitOam

  REP #$20
  LDA.b $00 : CLC : ADC.w #$0008 : STA.b $08 ; Right shadow half at baseX + 8
  SEP #$20
  LDA.b #$6D : STA.b $0E               ; Page-0 shadow oval right 8x8
  JSR WorkspaceNpc_EmitOam
  RTS

.hover_bob
  db 0, 1, 1, 0, $FF, $FE, $FF, 0
.row_dy
  dw -24, -8, 8
.row_chr
  db $80, $82, $84 ; Frame 0: Wings Up
  db $86, $88, $8A ; Frame 1: Wings Sweep & Dress Flare
}

; ------------------------------------------------------------------------------
; 3-Frame Staged NMI VRAM Streamer — tail-called from DekuBaba_NmiUpload.
; Entry: M=8, X=16, DBR=$00; DMA0=$1801, VMAIN=$80. Peak DMA <= 256 B/frame.
; Exit : A, X, Y, P, DBR preserved; $4304=$7E, $4302=$0ADC restored cleanly.
; ------------------------------------------------------------------------------
GreatFairy_NmiUpload:
{
  PHP : PHA
  LDA.l GreatFairy_VramState : BPL .fast_exit

  LDA.b $10 : CMP.b #$07 : BEQ .mod_ok
  CMP.b #$09 : BEQ .mod_ok
  CMP.b #$0B : BEQ .mod_ok
.fast_exit
  PLA : PLP
  if defined("GBC_TINGLE_NMI_UPLOAD")
    JML GbcTingle_NmiUpload
  else
    RTL
  endif

.mod_ok
  PHX : PHY
  LDA.b #GreatFairy_GfxStart>>16 : STA.w $4304

  LDA.l GreatFairy_VramState
  CMP.b #$81 : BEQ .stage2
  CMP.b #$82 : BEQ .stage3

  ; Stage 1 ($80 -> $81): Frame 1 Top ($80) + Mid ($82)
  LDX.w #$5800 : LDY.w #GreatFairy_GfxStart+$0000 : JSR .dma_row
  LDX.w #$5900 : LDY.w #GreatFairy_GfxStart+$0040 : JSR .dma_row
  LDX.w #$5820 : LDY.w #GreatFairy_GfxStart+$0080 : JSR .dma_row
  LDX.w #$5920 : LDY.w #GreatFairy_GfxStart+$00C0 : JSR .dma_row
  LDA.b #$81 : STA.l GreatFairy_VramState
  BRA .restore

.stage2
  ; Stage 2 ($81 -> $82): Frame 1 Bot ($84) + Frame 2 Top ($86)
  LDX.w #$5840 : LDY.w #GreatFairy_GfxStart+$0100 : JSR .dma_row
  LDX.w #$5940 : LDY.w #GreatFairy_GfxStart+$0140 : JSR .dma_row
  LDX.w #$5860 : LDY.w #GreatFairy_GfxStart+$0180 : JSR .dma_row
  LDX.w #$5960 : LDY.w #GreatFairy_GfxStart+$01C0 : JSR .dma_row
  LDA.b #$82 : STA.l GreatFairy_VramState
  BRA .restore

.stage3
  ; Stage 3 ($82 -> $01): Frame 2 Mid ($88) + Frame 2 Bot ($8A)
  LDX.w #$5880 : LDY.w #GreatFairy_GfxStart+$0200 : JSR .dma_row
  LDX.w #$5980 : LDY.w #GreatFairy_GfxStart+$0240 : JSR .dma_row
  LDX.w #$58A0 : LDY.w #GreatFairy_GfxStart+$0280 : JSR .dma_row
  LDX.w #$59A0 : LDY.w #GreatFairy_GfxStart+$02C0 : JSR .dma_row
  LDA.b #$01 : STA.l GreatFairy_VramState

.restore
  LDA.b #$7E : STA.w $4304
  REP #$20
  LDA.w $0ADC : STA.w $4302
  SEP #$20
  PLY : PLX : PLA : PLP
  RTL

.dma_row
  STX.w $2116
  STY.w $4302
  REP #$20
  LDA.w #$0040 : STA.w $4305
  SEP #$20
  LDA.b #$01 : STA.w $420B
  RTS
}

; 768 bytes = 6 x 16x16 blocks (Frame 1 & Frame 2 mirrored left halves, aux3[$03]).
; Generated & verified by Scripts/Generate/build_great_fairy_art.py.
GreatFairy_GfxStart:
  incbin "Data/graphics/npcs/great_fairy.4bpp"
GreatFairy_GfxEnd:

assert GreatFairy_GfxEnd-GreatFairy_GfxStart == $0300, "GreatFairy GFX must be 768 bytes (6 x 16x16)"
assert (GreatFairy_GfxStart>>16) == ((GreatFairy_GfxEnd-1)>>16), "GreatFairy DMA source crossed bank"

GreatFairy_CodeEnd:
print "Great Fairy bytes: ", dec(GreatFairy_CodeEnd-GreatFairy_CodeStart)

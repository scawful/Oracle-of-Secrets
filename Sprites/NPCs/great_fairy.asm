; ==============================================================================
; Sprites/NPCs/great_fairy.asm — Custom Green Great Fairy (Sprite $C8)
; ==============================================================================
; Modular custom wrapper + 29x48 2-frame emerald Great Fairy renderer backed by
; NATIVE 3BPP Sheet $AC (spr39, cols 10-15: $8A/$8C/$8E F0, $AA/$AC/$AE F1) via
; Data/graphics/source_sprite_sheets.json — ZERO NMI DMA, ZERO Bank $32 GFX art,
; ZERO Bank $2B bytes, ZERO conflict with Arrghus (cols 0-9 preserved bit-exact!).
;
; Architecture:
;   - Hooks $06:BFF4 (vanilla Sprite $C8 main trampoline -> $1DC21A) and
;     $1D:C5D0 (vanilla BigFairy_Draw), and sets $0DB080+$C8 OAM slots $04->$08
;     (exact 6 mirrored 16x16 body tiles + 2x 8x8 oval water shadow tiles).
;   - Subtype 0 (default — existing Fairy Fountain rooms $008, $02C, $114, $115,
;     $116 and $72 Wishing Pond spawns, all spriteset $07 -> Slot 2 = spr39/$AC):
;     preserves 100% of vanilla healing, Wishing Pond upgrade, sparkle spawning,
;     and dialogue flow via JML $1DC21A while rendering the 29x48 emerald Great
;     Fairy directly from native 3BPP Slot 2 on Frame 1!
;   - Subtype 1 (Custom OOS Fountain Blessing): standalone custom state machine
;     with animated 2-frame wings, solicited dialogue (room-extensible via
;     GreatFairy_CustomMsgTable), full HP + full Magic restore, and Fairy chime.
;   - Subtype 2 (Custom OOS Event Hook): extensible subtype slot for future
;     custom Great Fairy story/reward events.
;
; Palette: Exact 7-for-7 3BPP match with live ROM aux3[$03] (OBJ5, attr $2B/$6B).
; GreatFairy_SyncPalette copies the 7 BGR555 words into PALB_SPR5A+2
; ($7EC4A2..$7EC4AF) and PAL_SPR5A+2 ($7EC6A2..$7EC6AF) + INC $15 once per room,
; leaving PALB_SPR5B ($7EC4B0, Mirror Shield C8/C12-C15) completely untouched.
; ==============================================================================

pushpc

; Set Sprite $C8 OAM slot budget from 4 -> 8 (exact 6 mirrored 16x16 body + 2x 8x8 shadow)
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
; Syncs OBJ5 emerald palette once per room/area, then dispatches Subtype 0 ->
; vanilla $1DC21A or Subtype 1..2 -> custom OOS Great Fairy event handlers.
; ------------------------------------------------------------------------------
GreatFairy_Long:
{
  ; $06:BFF4 is shared by all Bank $1D sprites ($BD-$DF), not only BigFairy ($C8).
  ; Pass non-$C8 sprites straight to vanilla Bank $1D dispatch without touching OBJ5.
  LDA.l $7E0E20, X : CMP.b #$C8 : BEQ .is_fairy
    JML !GreatFairy_VanillaMain

.is_fairy
  PHB : PHK : PLB
  JSR GreatFairy_SyncPalette

  ; Subtype 0 = preserve vanilla Fairy Fountain / Wishing Pond ($72) behavior
  LDA.w SprSubtype, X : BEQ .vanilla
    JSR GreatFairy_CustomEventDispatch
    PLB
    RTL

.vanilla
  ; Act III Quarter Magic (1/4) Great Fairy Fountain blessing:
  ; In Fairy Fountain rooms ($0008, $002C, $0115), after the main emerald Great
  ; Fairy ($0EB0,X == 0) finishes her healing ceremony (SprAction,X == 1 and
  ; $02E4 == 0), upgrade 1/2 Magic ($7EF37B == 1) -> Quarter Magic ($5B -> 2)
  ; once Link has reached Eon Abyss / Act III (GameState >= 2).
  JSR GreatFairy_TryQuarterMagicFountain
  PLB
  JML !GreatFairy_VanillaMain
}

; ------------------------------------------------------------------------------
; Sync OBJ5 C1..C7 ($7EC4A2..$7EC4AF & $7EC6A2..$7EC6AF) to live ROM aux3[$03]
; once per room/area via shared WorkspaceNpc_SyncObj5Pal so all 5 Fairy Fountains
; glow radiant emerald without touching PALB_SPR5B ($7EC4B0, Mirror Shield).
; Preserves X.
; ------------------------------------------------------------------------------
GreatFairy_SyncPalette:
{
  LDA.b #!WorkspaceNpc_PalEmerald
  JMP WorkspaceNpc_SyncObj5Pal
}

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

; Subtype 2: Extensible custom event hook (greets + sets SprMiscB=1 event latch,
; and grants Quarter Magic $5B if Link holds 1/2 Magic in Act III+)
GreatFairy_Sub2_CustomEvent:
{
  JSL Sprite_PlayerCantPassThrough
  JSR GreatFairy_ResolveCustomMessage
  JSL Sprite_ShowSolicitedMessageIfPlayerFacing : BCC .done
    JSR GreatFairy_GrantFullRestore
    JSR GreatFairy_TryQuarterMagicGrant
    LDA.b #$01 : STA.w SprMiscB, X ; Event completed latch for custom quest hooks
.done
  RTS
}

; ------------------------------------------------------------------------------
; Check if a vanilla Fairy Fountain Great Fairy ($0008, $002C, $0115) has just
; finished healing Link and should bestow Quarter Magic (OOSI_Receipt_QuarterMagic).
; Called with M=8, X=8, DBR=Bank $32 (WRAM-mirrored). Preserves X.
; ------------------------------------------------------------------------------
GreatFairy_TryQuarterMagicFountain:
{
  ; Only run during active indoor gameplay ($10 == $07, $11 == $00)
  LDA.b $10 : CMP.b #$07 : BNE .skip
  LDA.b $11 : BNE .skip

  ; Only the main Great Fairy (not the spawned sparkle helper with $0EB0,X != 0)
  LDA.w $0EB0, X : BNE .skip

  ; Wait until the healing ceremony has started (SprAction == 1) and finished
  ; releasing Link ($02E4 == 0, not busy)
  LDA.w SprAction, X : CMP.b #$01 : BNE .skip
  LDA.w $02E4 : BNE .skip
  JSL CheckIfLinkIsBusy : BCS .skip

  ; Restrict to the 3 Great Fairy Fountain rooms: $0008, $002C, $0115
  LDA.b $A1 : BEQ .bank0_room
  CMP.b #$01 : BNE .skip
    LDA.b $A0 : CMP.b #$15 : BEQ .room_ok
    BRA .skip
.bank0_room
  LDA.b $A0 : CMP.b #$08 : BEQ .room_ok
  CMP.b #$2C : BNE .skip

.room_ok
  JMP GreatFairy_TryQuarterMagicGrant

.skip
  RTS
}

; ------------------------------------------------------------------------------
; Grant Quarter Magic (OOSI_Receipt_QuarterMagic = $5B -> MagicUsage $7EF37B = 2,
; msg $029A) if Link already holds 1/2 Magic ($7EF37B == 1) and has reached
; Eon Abyss / Act III (GameState $7EF3C5 >= !GameState_KydrogComplete).
; Called with M=8, X=8, DBR=Bank $32 (WRAM-mirrored). Preserves X.
; ------------------------------------------------------------------------------
GreatFairy_TryQuarterMagicGrant:
{
  LDA.l MagicUsage : CMP.b #$01 : BNE .no_grant
  LDA.l GameState : CMP.b #!GameState_KydrogComplete : BCC .no_grant
    STZ.w $02E9
    LDY.b #OOSI_Receipt_QuarterMagic
    PHX : JSL Link_ReceiveItem : PLX
.no_grant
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
  ; Native 3BPP Sheet $AC (spr39, Slot 2) is loaded by room/area load — draws on Frame 1!
  JSL Sprite_PrepOamCoord : BCC .on_screen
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

  ; Pick Frame 0 ($8A/$8C/$8E) or Frame 1 ($AA/$AC/$AE) from SprGfx,X ($0DC0,X) bit 1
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
  db $8A, $8C, $8E ; Frame 0: Wings Up (native 3BPP spr39/$AC cols 10-15)
  db $AA, $AC, $AE ; Frame 1: Wings Sweep & Dress Flare
}

GreatFairy_CodeEnd:
print "Great Fairy bytes: ", dec(GreatFairy_CodeEnd-GreatFairy_CodeStart)

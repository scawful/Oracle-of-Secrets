; ==============================================================================
; Sprites/NPCs/punching_goron_gfx.asm — Minish Cap Punching Goron ($F2 Subtype 2)
; ==============================================================================
; Bank-neutral shared native 3BPP Slot-3 loader, shared OBJ5 Low palette sync,
; true 9-bit OAM emitter, and Punching Goron renderer (Bank $32, 0 B Bank $2B).
;
; Native 3BPP Sheet: Global $FA (sprite-relative $87, Data/graphics/sprites/
; gFA_punching_goron.txt -> LZ2 compressed in Bank $47/$62 via source_sprite_sheets.json).
; Loaded on demand into OBJ Page 1 Slot 3 ($5C00-$5FFF) via vanilla ALTTP:
;   Decompress_sprite_arbitrary ($00E772) -> $7E7800
;   Do3To4Low16Bit ($00DFB8)              -> $7F1800 (Slot 3 upload buffer)
;   Graphics_IncrementalVRAMUpload ($00DEFF) -> 4 x 512 B vanilla NMI chunks!
; ZERO custom NMI streamer, ZERO raw 4BPP art in Bank $32!
;
; Dispatched from Sprites/NPCs/goron.asm ($F2) ONLY when SprSubtype,X == #$02
; (leaving existing OW $36 Rock Meat guard, D6 Room $0D7 Bombchu Goron, and
; all Eon Abyss $55/$57/$5E Gorons 100% untouched).
;
; Animation cycle (58 frames):
;   00..19 (20f): Frame 0 = Ready stance ($C0/$C2/$C4/$C6 — workspace match)
;   20..33 (14f): Frame 1 = Wide wind-up ($C8/$CA/$CC/$CE)
;   34..45 (12f): Frame 2 = Mega smash + golden sparks & boulders ($E0/$E2/$E4/$E6)
;   46..57 (12f): Frame 3 = Follow-through + floating rock dust ($E8 -> $EA)
;
; Palette: Exact 7/7 lossless Goron ramp synced into OBJ5 Low (PALB_SPR5A+2,
; attr $2B), leaving PALB_SPR5B ($7EC4B0, Mirror Shield) 100% untouched.
; ==============================================================================

!WorkspaceNpc_Bank00RTL  = $00E33A ; RTL at end of InitializeTilesets
!PunchGoron_SprSheet     = $87     ; Global $FA ($87 + $73 = $FA)
!GbcTingle_SprSheet      = $88     ; Global $FB ($88 + $73 = $FB)
!WorkspaceNpc_PalEmerald = $01     ; aux3[$03] (GreatFairy + GbcTingle)
!WorkspaceNpc_PalGoron   = $02     ; 7/7 lossless Goron (PunchingGoron)

assert read1($00E33A) == $6B, "Bank $00 RTL trampoline moved"
assert read1($00E772) == $B9 || read1($00E772) == $5C || read1($00E772) == $22, "Decompress_sprite_arbitrary moved"
assert read2($00DFB8) == $0C84, "Do3To4Low16Bit moved"
assert read1($00DEFF) == $AE, "Graphics_IncrementalVRAMUpload moved"

PunchGoron_CodeStart:

; ------------------------------------------------------------------------------
; Shared Bank $32 area-key helper (used by PunchGoron, GbcTingle, GreatFairy).
; Out: A = area ($8A) outdoors or room low ($A0) indoors;
;      Y = $00 outdoors or ($80 | ($A1 & $01)) indoors. Preserves X.
; ------------------------------------------------------------------------------
WorkspaceNpc_GetAreaKey:
{
  LDA.b $1B : BNE .indoors
    LDA.b $8A
    LDY.b #$00
    RTS
.indoors
  LDA.b $A1 : AND.b #$01 : ORA.b #$80 : TAY
  LDA.b $A0
  RTS
}

; ------------------------------------------------------------------------------
; Shared Bank $32 OBJ5 Low (C1..C7) palette sync (leaves PALB_SPR5B untouched!).
; In:  A = palette tag (!WorkspaceNpc_PalEmerald=1 or !WorkspaceNpc_PalGoron=2).
; Preserves X.
; ------------------------------------------------------------------------------
WorkspaceNpc_SyncObj5Pal:
{
  PHY
  PHA ; 1,S = requested tag
  CMP.l WorkspaceNpc_Obj5PalTag : BNE .do_sync
  JSR WorkspaceNpc_GetAreaKey
  CMP.l GreatFairy_PalSynced : BNE .do_sync
  TYA : CMP.l GreatFairy_PalInd : BNE .do_sync
  LDA.b $1B : BNE .done
  LDA.l TimeState.Hours : CMP.l WorkspaceNpc_Obj5PalHour : BEQ .done

.do_sync
  LDA.b 1, S : STA.l WorkspaceNpc_Obj5PalTag
  JSR WorkspaceNpc_GetAreaKey
  STA.l GreatFairy_PalSynced
  TYA : STA.l GreatFairy_PalInd
  LDA.l TimeState.Hours : STA.l WorkspaceNpc_Obj5PalHour

  ; Select palette table offset: tag 1 -> 0 (Emerald), tag 2 -> 14 (Goron), routed through Day/Night tint
  PHX
  LDA.b $00 : PHA : LDA.b $01 : PHA
  LDA.b 4, S : CMP.b #!WorkspaceNpc_PalGoron : BEQ .use_goron
    LDA.b #$00 : BRA .base_ok
.use_goron
  LDA.b #14
.base_ok
  REP #$30
  AND.w #$00FF : STA.b $00
  LDY.w #$0000
.pal_loop
  TYA : CLC : ADC.b $00 : TAX
  LDA.l WorkspaceNpc_Obj5PalTables, X : PHA
  TYA : CLC : ADC.w #$01A2 : TAX
  PLA
  JSL LoadDayNightPaletteEffect
  TYX
  STA.l PAL_SPR5A+2, X
  INY #2 : CPY.w #14 : BNE .pal_loop
  SEP #$30
  PLA : STA.b $01 : PLA : STA.b $00
  PLX
  INC.b $15 ; NMICGRAM: request CGRAM DMA on next VBlank

.done
  PLA : PLY
  RTS
}

; Shared 7-color OBJ5 Low tables (14 bytes each):
;   [0..13]  Tag 1 — Live ROM aux3[$03] Emerald (GreatFairy $C8 + GbcTingle $22):
;     1=#FFFFFF, 2=#F6DE41, 3=#AC5A20, 4=#F6A46A, 5=#292929, 6=#8BDE31, 7=#009C39
;   [14..27] Tag 2 — 7/7 Lossless Minish Cap Goron (PunchingGoron $F2 Sub 2):
;     1=#FFFFFF, 2=#FFD539, 3=#B46229, 4=#F6A46A, 5=#292929, 6=#BD8B20, 7=#000000
WorkspaceNpc_Obj5PalTables:
GreatFairy_EmeraldPal:
  dw $7FFF, $237E, $1175, $369E, $14A5, $1B71, $1E60
PunchGoron_Obj5Pal:
  dw $7FFF, $1F5F, $1596, $369E, $14A5, $1237, $0000

; ------------------------------------------------------------------------------
; Shared Native 3BPP Slot-3 Loader (mirrors Dungeons/d7_farore_rescue.asm!).
; Decompresses native 3BPP LZ2 sprite sheet A ($87=$FA or $88=$FB) via vanilla
; $00E772 -> $7E7800, converts 3BPP->4BPP via $00DFB8 -> $7F1800, sets
; LASTSPRSET3 ($7EC2FF) & $0412=$0C, and steps vanilla $00DEFF (1 chunk/frame
; when $19|$16|$14 == 0).
; In:  A = sprite-relative sheet ID ($87 or $88); M=8, X=8, DBR = Bank $32.
; Preserves A, X, Y, P, DBR.
; ------------------------------------------------------------------------------
WorkspaceNpc_Ensure3bppSlot3:
{
  PHP : SEP #$30 : PHX : PHY
  PHA ; 1,S = desired sprite-relative sheet ID
  CMP.l LASTSPRSET3 : BEQ .step_upload

  ; Wait until submodule $11 == 0 (steady gameplay) so area transitions finish cleanly
  LDA.b $11 : BNE .exit

  ; Bank $00 decompression + 3BPP->4BPP conversion needs DBR = $00
  PHB
  LDA.b #$00 : PHA : PLB

  ; Decompress_sprite_arbitrary ($00E772, RTS): sheet Y -> $7E7800 (1,536 B 3BPP)
  STZ.b $00
  LDA.b #$78 : STA.b $01
  LDA.b #$7E : STA.b $02
  LDA.b 2, S : TAY ; desired sheet ID (1,S=saved DBR, 2,S=pushed A)
  PHK : PEA.w .decoded-1
  PEA.w !WorkspaceNpc_Bank00RTL-1
  JML $00E772
.decoded
  ; Do3To4Low16Bit ($00DFB8, RTS): 64 tiles, plane 3 = 0 -> Slot 3 buffer $7F1800
  LDA.b #$7E : STA.b $02 : STA.b $05
  REP #$31
  LDA.w #$7800 : LDX.w #$1800 : LDY.w #$0040
  PHK : PEA.w .converted-1
  PEA.w !WorkspaceNpc_Bank00RTL-1
  JML $00DFB8
.converted
  SEP #$30
  PLB

  ; Update Slot 3 sheet cache ($7EC2FF) & arm vanilla 4-chunk upload ($0412=$0C..$0F)
  LDA.b 1, S : STA.l LASTSPRSET3
  LDA.b #$0C : STA.w $0412

.step_upload
  ; Queue at most one 512B chunk per frame when $19 (NMI CHR), $16 (HUD), $14 (BG) are idle
  LDA.w $0412 : CMP.b #$10 : BCS .exit
  LDA.b $19 : ORA.b $16 : ORA.b $14 : BNE .exit
    JSL $00DEFF ; Graphics_IncrementalVRAMUpload

.exit
  PLA : PLY : PLX : PLP
  RTS
}

; ------------------------------------------------------------------------------
; Shared Bank $32 true 9-bit SNES OAM emitter (supports 16x16 and 8x8 tiles).
; In:  Y     = OAM buffer byte offset (0, 4, 8, ...); preserved/advanced +4 by caller
;      $08/9 = 16-bit signed screen X
;      $0A/B = 16-bit signed screen Y
;      $0C   = OAM high-table size bit ($02 = 16x16, $00 = 8x8)
;      $0D   = OAM property byte (VHOOPPPN)
;      $0E   = OAM tile CHR byte
; Out: Y advanced by 4; preserves X.
; ------------------------------------------------------------------------------
WorkspaceNpc_EmitOam:
{
  LDA.b $09 : BEQ .x_pos
  CMP.b #$FF : BNE .hide_tile
  ; Negative X clip: >= -15 ($F1) for 16x16, >= -7 ($F9) for 8x8
  LDA.b $0C : BNE .clip16
    LDA.b $08 : CMP.b #$F9 : BCC .hide_tile
    BRA .x_neg_ok
.clip16
  LDA.b $08 : CMP.b #$F1 : BCC .hide_tile
.x_neg_ok
  STA.b ($90), Y
  LDA.b $0C : ORA.b #$01 : STA.b $0F
  BRA .check_y
.x_pos
  LDA.b $08 : STA.b ($90), Y
  LDA.b $0C : STA.b $0F
.check_y
  INY
  LDA.b $0B : BNE .hide_y
  LDA.b $0A : CMP.b #$E0 : BCS .hide_y
  STA.b ($90), Y
  BRA .write_chr
.hide_tile
  LDA.b #$00 : STA.b ($90), Y
  INY
.hide_y
  LDA.b #$F0 : STA.b ($90), Y
  STZ.b $0F
.write_chr
  INY
  LDA.b $0E : STA.b ($90), Y
  INY
  LDA.b $0D : STA.b ($90), Y
  PHY
  TYA : LSR #2 : TAY
  LDA.b $0F : STA.b ($92), Y
  PLY
  INY
  RTS
}

; ------------------------------------------------------------------------------
; Ensure PunchGoron native 3BPP Sheet $FA (spr $87) + OBJ5 palette are live.
; Preserves A, X, Y, P, DBR.
; ------------------------------------------------------------------------------
PunchGoron_EnsureVram:
{
  PHP : PHA : PHY
  PHB : PHK : PLB
  SEP #$30

  LDA.b #!WorkspaceNpc_PalGoron : JSR WorkspaceNpc_SyncObj5Pal
  LDA.b #!PunchGoron_SprSheet   : JSR WorkspaceNpc_Ensure3bppSlot3

  PLB : PLY : PLA : PLP
  RTL
}

; ------------------------------------------------------------------------------
; Step 58-frame punch rhythm in SprMiscA,X and derive visual frame SprFrame,X.
;   0..19 -> 0 (Ready), 20..33 -> 1 (Wind-Up), 34..45 -> 2 (Smash), 46..57 -> 3 (Dust)
; ------------------------------------------------------------------------------
PunchGoron_TickAnim:
{
  PHB : PHK : PLB
  LDA.w SprMiscA, X : INC A
  CMP.b #58 : BCC .no_wrap
    LDA.b #$00
.no_wrap
  STA.w SprMiscA, X

  CMP.b #20 : BCC .f0
  CMP.b #34 : BCC .f1
  CMP.b #46 : BCC .f2
    LDA.b #$03 : STA.w SprFrame, X
    PLB : RTL
.f0
  STZ.w SprFrame, X
  PLB : RTL
.f1
  LDA.b #$01 : STA.w SprFrame, X
  PLB : RTL
.f2
  LDA.b #$02 : STA.w SprFrame, X
  PLB : RTL
}

; ------------------------------------------------------------------------------
; Draw Minish Cap Punching Goron (2x2 16x16 body + optional floating rock dust).
; Native 3BPP Sheet $FA ($87) + 7/7 lossless OBJ5 Low ($2B = Prio 2 | Pal 5 | Page 1).
; ------------------------------------------------------------------------------
PunchGoron_Draw:
{
  PHB : PHK : PLB

  ; Gate until native 3BPP Slot-3 upload finishes (never flash uninitialized tiles).
  LDA.l LASTSPRSET3 : CMP.b #!PunchGoron_SprSheet : BNE .skip
  LDA.w $0412 : CMP.b #$10 : BCC .skip
  LDA.b $19 : BNE .skip
  JSL Sprite_PrepOamCoord : BCC .on_screen
.skip
  PLB : SEC : RTL

.on_screen
  JSL Sprite_OAM_AllocateDeferToPlayer

  ; Screen base ($00/$01 = X, $02/$03 = Y) = SprWorld - Camera ($E2/$E8)
  LDA.w SprX, X : STA.b $00
  LDA.w SprXH, X : STA.b $01
  LDA.w SprY, X : STA.b $02
  LDA.w SprYH, X : STA.b $03
  REP #$20
  LDA.b $00 : SEC : SBC.b $E2 : STA.b $00
  LDA.b $02 : SEC : SBC.b $E8 : STA.b $02
  SEP #$20

  ; Select 4-tile base index: Frame 0->0, 1->4, 2->8, 3->0 (Ready + Dust overlay)
  LDA.w SprFrame, X : AND.b #$03 : TAY
  LDA.w .frame_base, Y : STA.b $06

  LDA.b #$02 : STA.b $0C ; 16x16 OAM size
  LDA.b #$2B : STA.b $0D ; Prio 2 | OBJ5 Low ($0A) | Page 1 ($01)

  PHX
  LDY.b #$00
  LDX.b #$00
.quad_loop
  PHX
  ; Compute X = $00 + quad_dx[X], Y = $02 + quad_dy[X]
  TXA : ASL A : TAX
  REP #$20
  LDA.b $00 : CLC : ADC.w .quad_dx, X : STA.b $08
  LDA.b $02 : CLC : ADC.w .quad_dy, X : STA.b $0A
  SEP #$20
  PLX
  PHX
  TXA : CLC : ADC.b $06 : TAX
  LDA.w .quad_chr, X : STA.b $0E
  PLX
  JSR WorkspaceNpc_EmitOam
  INX : CPX.b #$04 : BNE .quad_loop
  PLX

  ; Frame 3: emit rising rock-dust overlay ($E8 first 6f, $EA last 6f)
  LDA.w SprFrame, X : CMP.b #$03 : BNE .done
    LDA.w SprMiscA, X : CMP.b #52 : BCS .dust_b
      ; Dust A ($E8) at (x + 14, y - 14)
      REP #$20
      LDA.b $00 : CLC : ADC.w #$000E : STA.b $08
      LDA.b $02 : CLC : ADC.w #$FFF2 : STA.b $0A
      SEP #$20
      LDA.b #$E8 : STA.b $0E
      JSR WorkspaceNpc_EmitOam
      BRA .done
.dust_b
    ; Dust B ($EA) drifting up-right at (x + 18, y - 18)
    REP #$20
    LDA.b $00 : CLC : ADC.w #$0012 : STA.b $08
    LDA.b $02 : CLC : ADC.w #$FFEE : STA.b $0A
    SEP #$20
    LDA.b #$EA : STA.b $0E
    JSR WorkspaceNpc_EmitOam

.done
  PLB : CLC : RTL

.frame_base
  db 0, 4, 8, 0
.quad_dx
  dw -8, 8, -8, 8
.quad_dy
  dw -16, -16, 0, 0
.quad_chr
  db $C0, $C2, $C4, $C6 ; Frame 0 / 3: Ready
  db $C8, $CA, $CC, $CE ; Frame 1: Wide Wind-Up
  db $E0, $E2, $E4, $E6 ; Frame 2: Mega Smash + Sparks
}

PunchGoron_CodeEnd:
print "Punching Goron bytes: ", dec(PunchGoron_CodeEnd-PunchGoron_CodeStart)

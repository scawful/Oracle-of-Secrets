; =========================================================
; Eon Abyss Indoor GBC Sprite-Sheet Remapper
;
; Remaps selected global sprite sheets ($8F, $91, $92, $93, $98, $9A, $9C, $9F,
; $AC, $AD, $C5, $C6) to authentic Oracle GBC-styled 3bpp LC-LZ2 overlays
; strictly when indoors in the Eon Abyss ($7E001B != 0 && $7EF3CA == $40).
;
; Light World ($00), Special Overworld ($80), and all Overworld areas
; ($1B == 0) remain 100% untouched.
;
; Allocation contract:
;   - Code & lookup tables live in Bank $6B strictly above $6BF000
;     (outside $6B:8000..$6B:EFFF reserved by all_sprites/garo/wayward/ranch).
;   - Compressed sheets live in Bank $69 strictly within $69:9000..$69:BFFF
;     (above MidframeGuards and below ColorSub LUT $69:C000).
;   - Zero bytes consumed in Bank $2B or Bank $2C.
; =========================================================

!_AbyssGbcSpr_EntryPC = pc()

incsrc "Dungeons/Data/abyss_gbc_sprites/abyss_gbc_sprites_data.asm"

pushpc

; Guard room-placed upgraded GBC indoor enemies ($05/$08/$2C/$B4/$CC) from
; Core/sprite_macros.asm's hardcoded $0CAA bit 6 ($40) offscreen cull at
; room load, strictly indoors in Eon Abyss ($1B != 0 && $7EF3CA == $40).
org $09F1F8 ; @hook module=Dungeons name=AbyssGbc_OffscreenGuard kind=jml target=AbyssGbc_OffscreenGuard expected_m=8 expected_x=8 expected_exit_m=8 expected_exit_x=8 protected_size=5
  JML AbyssGbc_OffscreenGuard
  NOP
assert pc() == $09F1FD

org $6BF000 ; @manifest-org-bank=$6B

AbyssGbcSpr_Bank6BStart:

; Shared exit tail jumped to via JML from GfxSheet_GetPtr_Spr / SprCA.
; Entry: M=8, X=16, D=$0000 (Spr) or $00C8 (SprCA), Y=rel_sheet,
;        stack has [saved D (2B), saved X (2B), saved P (1B), RTL addr (3B)].
; Checks Eon Abyss indoor gate ($1B != 0 && $7EF3CA == $40), remaps DP+$00..02
; if applicable, sets A = DP+$02 (bank byte), restores D/X/P and returns via RTL.
AbyssGbc_SprTail:
{
  LDA.l $7E001B : BEQ .exit
  LDA.l $7EF3CA : CMP.b #$40 : BNE .exit
    TYA : CLC : ADC.b #$73
    JSL Oracle_AbyssGbc_RemapSpr
.exit
  LDA.b $02
  PLD : REP #$10 : PLX : PLP
  RTL
}

; Remap DP+0..2 sprite pointer in-place when indoors in Eon Abyss.
; Entry: M=8, X=16, D=$0000 (Spr) or $00C8 (SprCA), A=global_sheet ($00..$FE)
; Exit : DP+0..2 updated iff gated & mapped; preserves Y, D, M/X, DB, stack.
AbyssGbc_RemapSpr:
{
  PHY
  TAY
  LDA.l $7E001B : BEQ .done
  LDA.l $7EF3CA : CMP.b #$40 : BNE .done

  TYA
  CMP.b #$80 : BCC .done
  SEC : SBC.b #$80
  REP #$20
  AND.w #$007F
  TAX
  SEP #$20
  LDA.l AbyssGbcSpr_SheetMap, X
  BEQ .done

  DEC A
  REP #$20
  AND.w #$00FF
  TAX
  ASL A
  STX.b $00
  CLC : ADC.b $00
  TAX
  SEP #$20
  LDA.l AbyssGbcSpr_Ptrs, X   : STA.b $00
  LDA.l AbyssGbcSpr_Ptrs+1, X : STA.b $01
  LDA.l AbyssGbcSpr_Ptrs+2, X : STA.b $02

.done
  PLY
  RTL
}

; Offscreen kill guard entered from $09:F1F8 (M=8, X=8/16 with high byte 0).
; Preserves X, Y, D, DB, M/X. Routes back into $09:F1FF / $09:F203 / $09:F24A.
AbyssGbc_OffscreenGuard:
{
  LDA.l $7E001B : BEQ .vanilla
  LDA.l $7EF3CA : CMP.b #$40 : BNE .vanilla
  LDA.l $7E0BC0, X : BMI .vanilla        ; dynamically spawned/child ($FF) stays vanilla
  LDA.l $7E0E20, X
  CMP.b #$05 : BEQ .keep_indoor          ; HelmetChuchu
  CMP.b #$08 : BEQ .keep_indoor          ; Octorok
  CMP.b #$2C : BEQ .check_goriya
  CMP.b #$B4 : BEQ .keep_indoor          ; NightPoe
  CMP.b #$CC : BEQ .keep_indoor          ; Booki
.vanilla
  LDA.l $7E0CAA, X
  AND.b #$40
  BNE .kill_now
  JML $09F1FF
.check_goriya
  LDA.l $7E0E30, X : CMP.b #$01 : BEQ .vanilla ; Goriya boomerang projectile stays vanilla
.keep_indoor
  JML $09F24A
.kill_now
  JML $09F203
}

; 128-byte lookup for global sprite sheets $80..$FF (0 = passthrough, 1..12 = ptr index)
AbyssGbcSpr_SheetMap:
  ; $80-$8F (idx 1 @ $8F)
  db $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $01
  ; $90-$9F (idx 2 @ $91, 3 @ $92, 4 @ $93, 5 @ $98, 6 @ $9A, 10 @ $9C, 7 @ $9F)
  db $00, $02, $03, $04, $00, $00, $00, $00, $05, $00, $06, $00, $0A, $00, $00, $07
  ; $A0-$AF (idx 8 @ $AC Arrghus, idx 9 @ $AD KingDodongo)
  db $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $08, $09, $00, $00
  ; $B0-$BF passthrough
  fillbyte $00 : fill $10
  ; $C0-$CF (idx 11 @ $C5, 12 @ $C6: GBC CrystalSwitch $1E + SpikeBlock $8A)
  db $00, $00, $00, $00, $00, $0B, $0C, $00, $00, $00, $00, $00, $00, $00, $00, $00
  ; $D0-$FF passthrough
  fillbyte $00 : fill $30

AbyssGbcSpr_Ptrs:
  dl AbyssGbcSpr_Sheet_8F
  dl AbyssGbcSpr_Sheet_91
  dl AbyssGbcSpr_Sheet_92
  dl AbyssGbcSpr_Sheet_93
  dl AbyssGbcSpr_Sheet_98
  dl AbyssGbcSpr_Sheet_9A
  dl AbyssGbcSpr_Sheet_9F
  dl AbyssGbcSpr_Sheet_AC
  dl AbyssGbcSpr_Sheet_AD
  dl AbyssGbcSpr_Sheet_9C
  dl AbyssGbcSpr_Sheet_C5
  dl AbyssGbcSpr_Sheet_C6

AbyssGbcSpr_Bank6BEnd:
assert pc() <= $6BF200, "AbyssGbcSpr overlapped Waveblade art"

pullpc

pushpc
org $72F000 ; @manifest-org-bank=$72
AbyssGbcSpr_Sheet_AC:
  incbin "Data/graphics/editable/abyss_gbc_minibosses/abyss_gbc_sheet_AC.lz2"
AbyssGbcSpr_Sheet_AD:
  incbin "Data/graphics/editable/abyss_gbc_minibosses/abyss_gbc_sheet_AD.lz2"
assert pc() <= $72F700, "AbyssGbcSpr Bank $72 boss sheets overflowed into $72F700 GBC sprite overflow"
pullpc

assert pc() == !_AbyssGbcSpr_EntryPC, "AbyssGbcSpr leaked Bank $2C cursor bytes"

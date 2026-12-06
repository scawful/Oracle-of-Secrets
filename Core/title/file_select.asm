; =========================================================
; Oracle file select, BG1 restyle (option E, "Maku Hollow"):
; bark walls with a leaf canopy and vines, a gold carved header
; plate, a dark heartwood panel. Layout, text and the fairy cursor
; are unchanged. Default on (Util/macros.asm).
;
; Data comes from fileselect_build.py (AFS handoff
; oracle_title_filemenu_2026-11-17/gen/). Regenerate the fs_* files
; in this folder with that script; do not hand-edit them.
;
; What this replaces:
; - FileSelect_UploadLinoleum ($0CCE1B) now copies a 32x32 bark map
;   instead of the linoleum pattern. File select, copy, erase and name
;   entry all call it.
; - FileSelect_InitializeGFX ($0CCDE6) still runs LoadFileSelectGraphics,
;   then uploads the bark, frame and plate chars into BG1 char slots
;   (VRAM $2000-$3FFF) and writes CGRAM rows 2 and 5 plus BG3 text
;   colours 25-26 into both palette buffers.
; - Four FancyBackgroundTileMap words: the header interior fill (rows 3
;   and 4) and the header's bottom corners (row 6).
;
; The plate face and the panel are transparent BG1 pixels. BG3 text is
; priority 0, so in mode 1 any opaque BG1 pixel hides it. The gold and
; heartwood colours come from the backdrop instead: colour math adds
; the fixed colour to a black CGRAM 0, and HDMA channels 6 and 7 set
; the fixed colour per scanline (gold gradient on the plate lines,
; heartwood grain on the panel lines). HDMA to CGRAM itself is not
; used: a palette DMA that overruns vblank would land at the wrong
; CGRAM address. EnableForceBlank clears $9B, so the HDMA stops on its
; own when a file loads; OracleFS_Linoleum turns it back on for file
; select, copy, erase and name entry. The COLDATA mirrors stay black,
; so a leftover backdrop-add in $9A adds nothing.
; =========================================================

pushpc

org $0CCE1B ; FileSelect_UploadLinoleum ; @hook module=Core
  JSL OracleFS_Linoleum
  RTS

org $0CCDE6 ; FileSelect_InitializeGFX, JSL LoadFileSelectGraphics ; @hook module=Core
  JSL OracleFS_LoadGfx

assert read4($0CCEC0) == $0CCEDC22 || read1($0CCEC0) == $22, "FileSelect_Main HandleInput JSL moved"
org $0CCEC0 ; FileSelect_Main, JSL FileSelect_HandleInput ; @hook module=Core name=OracleFS_HandleInputWithBadges kind=jsl target=OracleFS_HandleInputWithBadges expected_m=8 expected_x=8 protected_size=4
  JSL OracleFS_HandleInputWithBadges
assert pc() == $0CCEC4

; FancyBackgroundTileMap words (vanilla value in the comment).
org $0CE200 : dw $35AF                ; header row 3 fill ($347F)
org $0CE216 : dw $3587                ; header row 4 fill ($347F)
org $0CE250 : dw $35AE                ; header row 6, col 2 ($35AB)
org $0CE276 : dw $75AE                ; header row 6, col 21 ($75AC)

org $598000
OracleFS_Tiles:
  incbin "fs_tiles.bin"

; dw vram_word, tiles_offset, size (one row per contiguous char run)
OracleFS_Runs:
  incsrc "fs_runs.asm"
.end

OracleFS_Map:
  incbin "fs_map.bin"                 ; 1024 BG1 map words, VRAM $1000

OracleFS_Pal:
  incbin "fs_pal.bin"                 ; CGRAM row 2 (bark, leaves), row 5 (frame)

OracleFS_TextPal:
  incbin "fs_text_pal.bin"            ; CGRAM 25 outline, 26 fill (BG3 palette 6)

; Fixed colour per scanline: channel 6 mode 2 (count, R|$20, G|$40),
; channel 7 mode 0 (count, B|$80). Both target COLDATA ($2132).
OracleFS_HdmaRG:
  incbin "fs_hdma_rg.bin"
OracleFS_HdmaB:
  incbin "fs_hdma_b.bin"

; ---------------------------------------------------------
; Callers enter with REP #$30 and DB $0C. They append stripes at
; $1006,X, so return X = $0800 like the vanilla routine.
OracleFS_Linoleum:
{
  LDA.w #$0010 : STA.l $7E1002        ; stripe to VRAM word $1000
  LDA.w #$FF07 : STA.l $7E1004        ; 2048 bytes
  LDX.w #$0000
  - : LDA.l OracleFS_Map,X : STA.l $7E1006,X
  INX : INX : CPX.w #$0800 : BNE -
  ; Backdrop: add the fixed colour, set per line by HDMA channels 6-7
  ; (the NMI copies $9B to HDMAEN and $99/$9A/$9C-$9E to colour math).
  LDA.w #$3202 : STA.l $004360        ; mode 2, B bus $2132
  LDA.w #OracleFS_HdmaRG : STA.l $004362
  LDA.w #$3200 : STA.l $004370        ; mode 0, B bus $2132
  LDA.w #OracleFS_HdmaB : STA.l $004372
  SEP #$20
  LDA.b #OracleFS_HdmaRG>>16 : STA.l $004364 : STA.l $004374
  STZ.b $99                           ; CGWSEL: math always on, add fixed colour
  LDA.b #$20 : STA.b $9A              ; CGADSUB: add on the backdrop only
  STA.b $9C                           ; COLDATA mirrors: black
  LDA.b #$40 : STA.b $9D
  LDA.b #$80 : STA.b $9E
  LDA.b #$C0 : TSB.b $9B
  REP #$20
  LDX.w #$0800                        ; vanilla exit values
  LDA.w #$0400 : STA.b $00
  RTL
}

; ---------------------------------------------------------
; Force blank is on: LoadFileSelectGraphics writes VRAM directly.
OracleFS_LoadGfx:
{
  JSL $00E4E9                         ; LoadFileSelectGraphics (replaced)
  PHP : PHB
  SEP #$30
  LDA.b #$00 : PHA : PLB              ; DB $00: PPU and DMA registers

  ; Start right after vblank so the NMI cannot land between VMADDR and DMA.
  - : LDA.w $4212 : BPL -
  - : LDA.w $4212 : BMI -
  LDA.b #$80 : STA.w $2100            ; force blank
  STA.w $2115                         ; VMAIN: word increment

  REP #$20
  LDX.b #$00
.run
  LDA.l OracleFS_Runs+0,X : STA.w $2116
  LDA.l OracleFS_Runs+2,X : CLC : ADC.w #OracleFS_Tiles&$FFFF : STA.w $4302
  LDA.l OracleFS_Runs+4,X : STA.w $4305
  LDA.w #$1801 : STA.w $4300          ; A->B, two registers, $2118/$2119
  SEP #$20
  LDA.b #OracleFS_Tiles>>16 : STA.w $4304
  LDA.b #$01 : STA.w $420B
  REP #$20
  TXA : CLC : ADC.w #$0006 : TAX
  CPX.b #OracleFS_Runs_end-OracleFS_Runs : BNE .run

  ; Rows 2 and 5 into both buffers (fade target and live).
  LDX.b #$1E
  - : LDA.l OracleFS_Pal,X : STA.l $7EC340,X : STA.l $7EC540,X
  LDA.l OracleFS_Pal+$20,X : STA.l $7EC3A0,X : STA.l $7EC5A0,X
  DEX : DEX : BPL -

  ; Black backdrop: the fixed colour supplies the plate and panel.
  LDA.w #$0000 : STA.l $7EC300 : STA.l $7EC500

  ; BG3 palette 6 colours 1-2: file names, labels and header text.
  LDA.l OracleFS_TextPal+0 : STA.l $7EC332 : STA.l $7EC532
  LDA.l OracleFS_TextPal+2 : STA.l $7EC334 : STA.l $7EC534

  ; Upload Golden Triforce clear-file badge tiles ($EC/$ED/$FC/$FD) & OBJ pal 6 colors 12-15.
  JSL OracleFS_LoadBadgeGfx

  SEP #$20
  INC.b $15                           ; upload palettes this NMI
  PLB : PLP
  RTL
}

assert pc() <= $59AB00, "File Select overlaps the Syrup room pages"

; =========================================================
; File Select Clear-File Badge (Bank $6A slice $6A9300..$6A97FF,
; strictly after Credits save/exit $6A9160..$6A92FF and before @act3-routes $6A9800).
; Draws an 8x8 Golden Triforce Crest in OAM slots 25-27 ($0864/$0868/$086C)
; at X=$E0, Y=$48/$68/$88 (exact 8px column between 10th heart $DF and gold frame $E8)
; for every valid save slot with !MakuTree_GameCleared set.
; =========================================================
org $6A9300 ; @manifest-org-bank=$6A

!OracleFS_BadgeX     = $E0
!OracleFS_BadgeChar  = $EC            ; 8x8 OBJ sprite using char $EC (VRAM $4EC0)
!OracleFS_BadgeProps = $3C            ; priority 3, OBJ palette 6, name table 0

; Called from OracleFS_LoadGfx while force blank ($2100=$80) and VMAIN=$80 are active.
; Entry/Exit: M=16, X=8, DB=$00.
OracleFS_LoadBadgeGfx:
{
  ; Char $EC -> VRAM word $4EC0 (32 bytes, 1 4BPP tile)
  LDA.w #$4EC0 : STA.w $2116
  LDA.w #OracleFS_BadgeTiles&$FFFF : STA.w $4302
  LDA.w #$0020 : STA.w $4305
  LDA.w #$1801 : STA.w $4300
  SEP #$20
  LDA.b #OracleFS_BadgeTiles>>16 : STA.w $4304
  LDA.b #$01 : STA.w $420B

  ; Gold ramp in OBJ palette 6 colors 1-4 ($7EC4C2/$7EC6C2, strictly untouched by
  ; Palettes_LoadForFileSelect which only writes Pal 0-5 plus Pal 6/7 colors 8-14).
  REP #$20
  LDX.b #$06
  .pal
    LDA.l OracleFS_BadgePal, X
    STA.l $7EC4C2, X
    STA.l $7EC6C2, X
    DEX : DEX : BPL .pal
  RTL
}

; Replaces `JSL FileSelect_HandleInput` at $0CCEC0 (M=8, X=8, DB=$0C).
; Runs vanilla input/drawing first, then overlays Golden Triforce clear badges
; on OAM slots 25-27 for any valid save slot with !MakuTree_GameCleared set.
OracleFS_HandleInputWithBadges:
{
  JSL $0CCEDC                         ; FileSelect_HandleInput (exits M=8, X=8, DB=$0C)
  LDA.b $10 : CMP.b #$01 : BNE .done  ; stay idle if player just left FileSelect

  ; Check all 3 save slots (Y = 0, 1, 2 -> SRAM offsets $0000, $0500, $0A00).
  LDY.b #$00
  .slot_loop
    PHY
    TYA : ASL A : TAX
    REP #$30
    LDA.l OracleFS_SlotOffsets, X : TAX
    LDA.l $7003E5, X : CMP.w #$55AA : BNE .skip_slot
    SEP #$20
    LDA.l $7003D4, X : AND.b #!MakuTree_GameCleared : BEQ .skip_slot8
      SEP #$10
      PLY : PHY
      TYA : TAX
      LDA.l OracleFS_BadgeY, X : STA.b $00
      TYA : ASL A : ASL A : TAX       ; OAM low byte offset from $0864 (0, 4, 8)
      LDA.b #!OracleFS_BadgeX : STA.w $0864, X
      LDA.b $00 : STA.w $0865, X
      LDA.b #!OracleFS_BadgeChar : STA.w $0866, X
      LDA.b #!OracleFS_BadgeProps : STA.w $0867, X
      LDA.b #$00 : STA.w $0A39, Y     ; 8x8 sprite (OAM slots 25..27)
      BRA .next_slot
    .skip_slot
    SEP #$20
    .skip_slot8
    SEP #$10
    .next_slot
    PLY
    INY
    CPY.b #$03 : BNE .slot_loop
  .done
  RTL
}

OracleFS_SlotOffsets:
  dw $0000, $0500, $0A00

OracleFS_BadgeY:
  db $48, $68, $88

; OBJ Palette 6 colors 1-4 (BGR555): bronze outline, deep gold, Triforce gold, highlight.
OracleFS_BadgePal:
  dw $08A7, $0DD2, $173E, $4BFF

; 8x8 Golden Triforce Crest (4BPP, 1 tile = 32 bytes: char $EC, palette indices 1-4).
OracleFS_BadgeTiles:
  db $08, $08, $14, $18, $24, $38, $1C, $20
  db $22, $22, $55, $66, $99, $EE, $77, $88
  db $10, $00, $20, $00, $00, $00, $00, $00
  db $44, $00, $88, $00, $00, $00, $00, $00

assert pc() <= $6A9800, "File Select clear badge exceeded Bank $6A slice ($6A9300..$6A97FF)"
pullpc

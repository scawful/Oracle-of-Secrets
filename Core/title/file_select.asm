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

; Name Entry ($04) stripe table ($0CE819..$0CE9C0):
; - Complete REGISTER YOUR NAME bottom corners (R08 C02/C27) to match PLAYER SELECT.
; - Restyle Name Box (R10..R14) & Keyboard Box (R14..R25) to Maku Hollow gold bevel
;   frame ($3583..$3596, Priority 1) instead of vanilla studded-brick chars ($187/$1AE/$1AF
;   were repurposed by OracleFS_LoadGfx, causing missing studs & backwards L-corners).
; - Clear leftover JP Hiragana/Katakana center divider ($158D -> $147F) at R15..R23 C16.
assert read2($0CE8AD) == $15AB && read2($0CE8DF) == $15AC, "Name Entry R08 corners moved"
org $0CE8AD : dw $35AE                ; @hook module=Core name=OracleFS_NameHeaderBL kind=data
org $0CE8DF : dw $75AE                ; @hook module=Core name=OracleFS_NameHeaderBR kind=data

assert read2($0CE8E5) == $1587 && read2($0CE901) == $1587, "Name Entry R10 top bar moved"
org $0CE8E5                           ; @hook module=Core name=OracleFS_NameBoxTop kind=data
  dw $3583
  dw $3585, $3585, $3585, $3585, $3585, $3585, $3585, $3585, $3585, $3585, $3585, $3585, $3585
  dw $3584
assert pc() == $0CE903

assert read2($0CE907) == $15AF && read2($0CE921) == $15A7, "Name Entry C02 left wall moved"
org $0CE907                           ; @hook module=Core name=OracleFS_NameBoxLeft kind=data
  dw $3586, $3586, $3586, $3583, $3586, $3586, $3586
  dw $3586, $3586, $3586, $3586, $3586, $3586, $3586
assert pc() == $0CE923

assert read2($0CE927) == $15A8 && read2($0CE92B) == $15A8, "Name Entry C16 right wall moved"
org $0CE927                           ; @hook module=Core name=OracleFS_NameBoxRight kind=data
  dw $3596, $3596, $3596
assert pc() == $0CE92D

assert read2($0CE931) == $1588 && read2($0CE965) == $1588, "Name Entry R14 divider moved"
org $0CE931                           ; @hook module=Core name=OracleFS_NameMidBar kind=data
  dw $3585, $3585, $3585, $3585, $3585, $3585, $3585, $3585, $3585, $3585, $3585, $3585, $3585
  dw $3585, $3585, $3585, $3585, $3585, $3585, $3585, $3585, $3585, $3585, $3585, $3585, $3585
  dw $3584
assert pc() == $0CE967

assert read2($0CE96B) == $15A8 && read2($0CE97D) == $15AE, "Name Entry C29 right wall moved"
org $0CE96B                           ; @hook module=Core name=OracleFS_NameKeyRight kind=data
  dw $3596, $3596, $3596, $3596, $3596, $3596, $3596, $3596, $3596, $3596
assert pc() == $0CE97F

assert read2($0CE983) == $1597 && read2($0CE9B9) == $1598, "Name Entry R25 bottom bar moved"
org $0CE983                           ; @hook module=Core name=OracleFS_NameKeyBot kind=data
  dw $3593
  dw $3595, $3595, $3595, $3595, $3595, $3595, $3595, $3595, $3595, $3595, $3595, $3595, $3595
  dw $3595, $3595, $3595, $3595, $3595, $3595, $3595, $3595, $3595, $3595, $3595, $3595, $3595
  dw $3594
assert pc() == $0CE9BB

assert read2($0CE9BF) == $158D, "Name Entry C16 divider RLE moved"
org $0CE9BF : dw $147F                ; @hook module=Core name=OracleFS_NameClearDivider kind=data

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
  ; Module $04 (Name Entry) places REGISTER YOUR NAME 16px lower (y=37..66)
  ; and exposes bark rows R02..R03 & R09..R13: use the shifted HDMA tables
  ; and replace repeating left-edge vine placeholders with organic bark.
  LDA.w #$3202 : STA.l $004360        ; mode 2, B bus $2132
  LDA.w #$3200 : STA.l $004370        ; mode 0, B bus $2132
  SEP #$20
  LDA.b $10 : CMP.b #$04 : BEQ .name_entry
  REP #$20
  LDA.w #OracleFS_HdmaRG : STA.l $004362
  LDA.w #OracleFS_HdmaB : STA.l $004372
  SEP #$20
  LDA.b #OracleFS_HdmaRG>>16 : STA.l $004364 : STA.l $004374
  BRA .hdma_common
.name_entry
  JSL OracleFS_PatchNameBark
  REP #$20
  LDA.w #OracleFS_NameHdmaRG : STA.l $004362
  LDA.w #OracleFS_NameHdmaB : STA.l $004372
  SEP #$20
  LDA.b #OracleFS_NameHdmaRG>>16 : STA.l $004364 : STA.l $004374
.hdma_common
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

  ; Upload Golden Triforce clear-file badge tile ($EC) & OBJ pal 6 colors 1-4.
  JSL OracleFS_LoadBadgeGfx

  SEP #$20
  INC.b $15                           ; upload palettes this NMI
  PLB : PLP
  RTL
}

assert pc() <= $59AB00, "File Select overlaps the Syrup room pages"

; =========================================================
; Name Entry ($04) Visual Polish (Bank $58 slice $58D600..$58D7FF,
; directly after Core/title/title_screen.asm and before $58D800 Wind Tribe art).
; - Exact 30-scanline gold gradient shifted +16 scanlines (y=37..66) for
;   REGISTER YOUR NAME (R04..R08), plus exact 8-line heartwood grain (y=88..199).
; - Replaces repeating left-edge vine placeholders in exposed Name Entry bark
;   rows (R02..R03 cols 2..21, R09 cols 2..29, R10..R13 cols 17..29) using
;   organic vine-free bark columns (cols 22..29) already in OracleFS_Map.
; =========================================================
org $58D600 ; @manifest-org-bank=$58

OracleFS_NameHdmaRG:
  db 37, $26, $43                     ; y=  0.. 36 (bark/top bevel)
  db  3, $3F, $5C                     ; y= 37.. 39 gold ramp (matches fs_hdma_rg y=21..50)
  db  2, $3F, $5B                     ; y= 40.. 41
  db  3, $3E, $5B                     ; y= 42.. 44
  db  4, $3E, $5A                     ; y= 45.. 48
  db  1, $3E, $59                     ; y= 49
  db  2, $3D, $59                     ; y= 50.. 51
  db  2, $3D, $58                     ; y= 52.. 53
  db  1, $3C, $58                     ; y= 54
  db  3, $3C, $57                     ; y= 55.. 57
  db  1, $3C, $56                     ; y= 58
  db  3, $3B, $56                     ; y= 59.. 61
  db  2, $3B, $55                     ; y= 62.. 63
  db  1, $3A, $55                     ; y= 64
  db  2, $3A, $54                     ; y= 65.. 66
  db 21, $26, $43                     ; y= 67.. 87 (bark/frame)
  db  7, $26, $43 : db 1, $27, $43    ; y= 88.. 95 heartwood grain
  db  7, $26, $43 : db 1, $27, $43    ; y= 96..103
  db  7, $26, $43 : db 1, $27, $43    ; y=104..111
  db  7, $26, $43 : db 1, $27, $43    ; y=112..119
  db  7, $26, $43 : db 1, $27, $43    ; y=120..127
  db  7, $26, $43 : db 1, $27, $43    ; y=128..135
  db  7, $26, $43 : db 1, $27, $43    ; y=136..143
  db  7, $26, $43 : db 1, $27, $43    ; y=144..151
  db  7, $26, $43 : db 1, $27, $43    ; y=152..159
  db  7, $26, $43 : db 1, $27, $43    ; y=160..167
  db  7, $26, $43 : db 1, $27, $43    ; y=168..175
  db  7, $26, $43 : db 1, $27, $43    ; y=176..183
  db  7, $26, $43 : db 1, $27, $43    ; y=184..191
  db  7, $26, $43 : db 1, $27, $43    ; y=192..199
  db 24, $26, $43                     ; y=200..223
  db $00

OracleFS_NameHdmaB:
  db 37, $81                          ; y=  0.. 36
  db  2, $92                          ; y= 37.. 38 gold B ramp (matches fs_hdma_b y=21..50)
  db  2, $91                          ; y= 39.. 40
  db  3, $90                          ; y= 41.. 43
  db  2, $8F                          ; y= 44.. 45
  db  2, $8E                          ; y= 46.. 47
  db  3, $8D                          ; y= 48.. 50
  db  2, $8C                          ; y= 51.. 52
  db  3, $8B                          ; y= 53.. 55
  db  3, $8A                          ; y= 56.. 58
  db  5, $89                          ; y= 59.. 63
  db  3, $88                          ; y= 64.. 66
  db 127, $81                         ; y= 67..193
  db 30, $81                          ; y=194..223
  db $00

OracleFS_PatchNameBark:
{
  PHB : PHK : PLB
  LDY.w #$0000
  .row_loop
    SEP #$20
    LDA.w .rows+0, Y : BEQ .done      ; dst row (0 = end)
    REP #$20
    AND.w #$00FF
    PHA
    ASL #6                            ; dst_row * 64
    STA.b $00
    LDA.w .rows+1, Y : AND.w #$00FF : ASL A : CLC : ADC.b $00 : TAX
    PLA                               ; src row: R02->2, R03->3, R09..13->4+(row&1)
    CMP.w #$0004 : BCC +
      AND.w #$0001 : CLC : ADC.w #$0004
    +
    ASL #6 : CLC : ADC.w #44 : STA.b $00  ; src base = src_row*64 + 22*2
    LDA.w .rows+2, Y : AND.w #$00FF : STA.b $02
    PHY
    LDY.w #$0000
    .col_loop
      PHX
      TYA : AND.w #$000E : CLC : ADC.b $00 : TAX
      LDA.l OracleFS_Map, X
      PLX
      STA.l $7E1006, X
      INX : INX : INY : INY
      CPY.b $02 : BCC .col_loop
    PLY
    INY #3
    BRA .row_loop
  .done
  REP #$20
  PLB
  RTL
  ; db dst_row, start_col, byte_count
  .rows
    db  2,  2, 40                     ; R02 cols  2..21 <- R02 cols 22..29
    db  3,  2, 40                     ; R03 cols  2..21 <- R03 cols 22..29
    db  9,  2, 56                     ; R09 cols  2..29 <- R05 cols 22..29
    db 10, 17, 26                     ; R10 cols 17..29 <- R04 cols 22..29
    db 11, 17, 26                     ; R11 cols 17..29 <- R05 cols 22..29
    db 12, 17, 26                     ; R12 cols 17..29 <- R04 cols 22..29
    db 13, 17, 26                     ; R13 cols 17..29 <- R05 cols 22..29
    db  0
}

assert pc() <= $58D800, "Name Entry HDMA/bark exceeded Bank $58 slice ($58D600..$58D7FF)"

; =========================================================
; File Select Clear-File Badge (Bank $6A slice $6A9240..$6A931F,
; strictly after Credits save/exit $6A9160..$6A923F and before PigMoblin Siege $6A9320).
; Draws an 8x8 Golden Triforce Crest in OAM slots 25-27 ($0864/$0868/$086C)
; at X=$E0, Y=$48/$68/$88 (exact 8px column between 10th heart $DF and gold frame $E8)
; for every valid save slot with !MakuTree_GameCleared set.
; =========================================================
org $6A9240 ; @manifest-org-bank=$6A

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

assert pc() <= $6A9320, "File Select clear badge exceeded Bank $6A slice ($6A9240..$6A931F)"
pullpc

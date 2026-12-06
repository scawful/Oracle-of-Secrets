; =============================================================================
; Option 2 Gameplay HUD — Contoured X/Y Headers & Form Action Icons (Bank $66)
; =============================================================================
; Removes worn mask portraits from the gameplay HUD Y box (keeping only
; Stone Mask $55 toggle indicator on Y). Shows honest active X | Y items or
; form ability icons with 1/2-meter style contoured top-left 'X' & 'Y' tabs:
;   - Headers ($1FE / $1FF -> VRAM $7FF0, Pal 2 $29FE / $29FF): uploaded once
;     per gameplay scene transition via HudChrCache bit 2 ($04).
;   - X Form Action ($121/$122/$13B/$13C -> VRAM $7908 & $79D8): 64 B dirty-cached
;     (including Field Map icon whenever X defaults to Field Map). Preserves Menu
;     v5 Cursor C4 selector tiles ($12E/$12F) and invalidates JournalIconChrCache
;     so Pause Menu restores the Journal Book icon automatically on open.
;   - Y Form Action ($138/$13A/$132/$133 -> VRAM $79C0/$79D0/$7990): 64 B dirty-cached
;     (including restored authentic ALTTP Shovel on Wolf Y), clear of dialogue
;     border tile $0C8.
;   - Zero Pause Menu collision: all X/Y slots either avoid Pause Menu tiles
;     ($132/$133/$138/$13A/$1FE/$1FF) or cleanly invalidate JournalIconChrCache
;     ($121/$122/$13B/$13C) for automatic reload on Pause Menu entry.
;
; LoROM Bank $66 ($668000-$66FFFF) does NOT mirror low WRAM or PPU/DMA regs into
; $0000-$7FFF. Never PHK : PLB; every WRAM/SRAM/PPU/DMA/ROM access is 24-bit .l.
; =============================================================================

!FORM_HUD_ICONS_DEFINED = 1

pushpc
org $669000 ; @manifest-org-bank=$66

FormHud_Bank66Start:

; -----------------------------------------------------------------------------
; FormHud_ResolveSlots_Near (M=8, X=8; preserves X, Y, DBR)
; Out: A = packed (x_icon_id << 4) | y_icon_id, where each nibble is 0..14
;      (0 = use regular HUD_ItemBoxItem / blank, $E = Field Map when X empty,
;      $D = restored vanilla Shovel on Wolf Y).
; -----------------------------------------------------------------------------
FormHud_ResolveSlots_Near:
{
  PHX : PHY
  LDA.l $7E02B2
  CMP.b #$01 : BEQ .deku
  CMP.b #$02 : BEQ .zora
  CMP.b #$03 : BEQ .wolf
  CMP.b #$04 : BEQ .bunny
  CMP.b #$07 : BEQ .moosh
  CMP.b #$08 : BEQ .garo
  CMP.b #$0B : BEQ .goron
  CMP.b #$0C : BEQ .frog
  CMP.b #$0D : BEQ .fd
  LDA.b #$E0                            ; default X fallback = Field Map ($E), Y = 0
  BRA .done

.deku
if defined("FORM_ABILITIES_DEFINED")
  LDX.b #$20                            ; x_id = 2 (Deku Nut Flash)
else
  LDX.b #$E0
endif
if defined("TAIL_POND_WITCHES_DEFINED")
  LDA.l DekuVillageQuestFlags : BIT.b #!DekuVillage_Cursed : BEQ +
  LDA.l $7E0202 : CMP.b #$0D : BEQ .deku_oca
+
endif
  TXA : ORA.b #$03                      ; y_id = 3 (Deku Bubble)
  BRA .done
.deku_oca
  TXA                                   ; y_id = 0 (show equipped Y Ocarina)
  BRA .done

.zora
if defined("FORM_ABILITIES_DEFINED")
  LDX.b #$40                            ; x_id = 4 (Electric Barrier)
else
  LDX.b #$E0
endif
if defined("JABU_WATER_DEFINED")
  JSL JabuWater_IsJabuRoom : BCC +
  JSL JabuWater_IsSwitchHookSelected : BCS .zora_hook
+
endif
  TXA : ORA.b #$05                      ; y_id = 5 (Zora Fin / Dive)
  BRA .done
.zora_hook
  TXA                                   ; y_id = 0 (show Switch Hook)
  BRA .done

.wolf
if defined("FORM_ABILITIES_DEFINED")
  LDA.b #$1D                            ; x_id = 1 (Howl), y_id = $D (Restored Shovel)
else
  LDA.b #$ED                            ; x_id = $E (Field Map), y_id = $D (Restored Shovel)
endif
  BRA .done

.bunny
if defined("FORM_ABILITIES_DEFINED")
  LDA.b #$60                            ; x_id = 6 (Sprint Leap), y_id = 0 (blank)
else
  LDA.b #$E0                            ; x_id = $E (Field Map), y_id = 0 (blank)
endif
  BRA .done

.moosh
  LDA.b #$E7                            ; x_id = $E (Field Map), y_id = 7 (Flutter)
  BRA .done

.garo
  LDA.b #$E8                            ; x_id = $E (Field Map), y_id = 8 (Parry)
  BRA .done

.goron
if defined("EXTRA_MASKS_DEFINED")
  LDA.b #$E9                            ; x_id = $E (Field Map), y_id = 9 (Goron Roll)
else
  LDA.b #$E0
endif
  BRA .done

.frog
if defined("EXTRA_MASKS_DEFINED")
  LDA.b #$EA                            ; x_id = $E (Field Map), y_id = 10 (Tongue Lash)
else
  LDA.b #$E0
endif
  BRA .done

.fd
if defined("EXTRA_MASKS_DEFINED")
  LDA.b #$EB                            ; x_id = $E (Field Map unless Feather X), y_id = 11 (Tempest)
else
  LDA.b #$E0
endif

.done
  PLY : PLX
  RTS
}

; -----------------------------------------------------------------------------
; FormHud_ItemBoxItem_Long (M=16, X=16, any DBR -> Out: X = item ID, Z from X)
; Replaces HUD_ItemBoxItem's old mask-face return ($13-$16/$1E/$23-$25) with 0
; so HUD_UpdateItemBox delegates to FormHud_TryDrawY_Long and clears stale ammo.
; Keeps Stone Mask ($55 != 0) on $00/$06/$0E as $0017 so Cape toggle stays clear.
; -----------------------------------------------------------------------------
FormHud_ItemBoxItem_Long:
{
  LDA.l $7E02B2 : AND.w #$00FF
  BEQ .stone_check
  CMP.w #$0006 : BEQ .stone_check
if defined("MERMAID_FORM_DEFINED")
  CMP.w #$000E : BEQ .stone_check
endif
  BRA .form_check

.stone_check
  LDA.l $7E0055 : AND.w #$00FF : BNE + : BRL .y_item : +
    LDX.w #$0017
    CPX.w #$0000
    RTL

.form_check
  CMP.w #$0005 : BNE .not_minish        ; use the same size rule as item dispatch
    LDA.l $7E0202 : AND.w #$00FF : BNE + : BRL .zero : +
    SEP #$20
    JSL ItemBindings_IsMinishAllowed_Long
    REP #$20
    BCS + : BRL .zero : +
    BRL .y_item
  .not_minish
  CMP.w #$000A : BNE + : BRL .y_item : + ; Playable Farore uses regular Y item

if defined("TAIL_POND_WITCHES_DEFINED")
  CMP.w #$0001 : BNE +
    LDA.l DekuVillageQuestFlags : BIT.w #!DekuVillage_Cursed : BEQ .zero
    LDA.l $7E0202 : AND.w #$00FF : CMP.w #$000D : BNE .zero
    LDX.w #$000D
    CPX.w #$0000
    RTL
+
endif

if defined("JABU_WATER_DEFINED")
  CMP.w #$0002 : BNE +
    JSL JabuWater_IsJabuRoom : BCC .zero
    JSL JabuWater_IsSwitchHookSelected : BCC .zero
    if defined("COL21_ITEMS_SRAM_DEFINED")
      LDA.l SwitchHookCol21Owned : AND.w #$00FF : CMP.w #$0001 : BNE .zora_legacy_hook
        LDX.w #$0020
        CPX.w #$0000
        RTL
      .zora_legacy_hook
    endif
    LDX.w #$0003
    CPX.w #$0000
    RTL
+
endif

if !ENABLE_HORSE_FORM == 1
  CMP.w #$0009 : BNE +
    LDA.l $7EF3CC : AND.w #$00FF : BNE .zero
    LDA.l $7E0202 : AND.w #$00FF : CMP.w #$0001 : BNE .zero
    LDA.l $7EF340 : AND.w #$00FF : BEQ .zero
    if defined("SLINGSHOT_BOW_FLAGS_DEFINED")
      LDA.l SlingshotBowFlags : AND.w #$00FF : BEQ .horse_bow_ok
      BIT.w #!FullBow_Owned : BEQ .zero
    .horse_bow_ok
    endif
    LDX.w #$0001
    CPX.w #$0000
    RTL
+
endif

.zero
  LDX.w #$0000
  CPX.w #$0000
  RTL

.y_item
  LDA.l $7E0202 : AND.w #$00FF : TAX
  CPX.w #$0000
  RTL
}

; -----------------------------------------------------------------------------
; FormHud_CodexFormAllowed_Long (M=16, X=16, any DBR; A low = !CurrentMask)
; Evaluates non-human forms $05/$0A/$0D/$09 for X-box admission in HUD_CodexCells.
; Out: C=1 show equipped X item (.form_ok), C=0 show Field Map/empty (.empty).
; Preserves X, Y, DBR, M=16, X=16.
; -----------------------------------------------------------------------------
FormHud_CodexFormAllowed_Long:
{
  CMP.w #$0005 : BNE .not_minish
    LDA.l ItemBindingSavedVersion : AND.w #$00FF : CMP.w #$0001 : BNE .no
    LDA.l ItemBindingSavedX : AND.w #$00FF : BEQ .no
    SEP #$20
    JSL ItemBindings_IsMinishAllowed_Long
    REP #$20
    BCS .yes
    BRA .no
.not_minish
  CMP.w #$000A : BEQ .yes
if defined("EXTRA_MASKS_DEFINED")
  CMP.w #$000D : BNE .not_fd
    LDA.l FierceDeityMaskOwned : AND.w #$00FF : CMP.w #$0001 : BNE .no
    LDA.l ItemBindingSavedX : AND.w #$00FF : CMP.w #$0011 : BEQ .yes
    BRA .no
.not_fd
endif
if !ENABLE_HORSE_FORM == 1
  CMP.w #$0009 : BNE .no
    LDA.l $7EF3CC : AND.w #$00FF : BNE .no
    if defined("SLINGSHOT_BOW_FLAGS_DEFINED")
      LDA.l SlingshotBowFlags : AND.w #$00FF : BEQ +
      BIT.w #!FullBow_Owned : BEQ .no
    +
    endif
    LDA.l ItemBindingSavedX : AND.w #$00FF : CMP.w #$0001 : BEQ .yes
endif
.no
  CLC : RTL
.yes
  SEC : RTL
}

; -----------------------------------------------------------------------------
; Shared quadrant blitter: A = 1-based icon ID (1..12), Y = 0 for X box or
; nonzero for Y box. Entry M=16, X=16. Preserves nothing; caller restores.
; Uses X for long-indexed FormHud_IconPalWords ($BF LDA long,X / $1F ORA long,X).
; -----------------------------------------------------------------------------
FormHud_WriteQuadIcon_Near:
{
  CPY.w #$0000 : BNE .not_field_map_x
  CMP.w #$000E : BNE .not_field_map_x   ; Field Map reuses vanilla MapGFX ($136/$137/$146/$147, Pal 2)
    LDA.w #$2936 : STA.l $7EC770
    LDA.w #$2937 : STA.l $7EC772
    LDA.w #$2946 : STA.l $7EC7B0
    LDA.w #$2947 : STA.l $7EC7B2
    RTS
.not_field_map_x
  DEC : ASL #3 : TAX                    ; X = (id - 1) * 8 -> FormHud_IconPalWords
  CPY.w #$0000 : BNE .to_y

  LDA.w #$0121 : ORA.l FormHud_IconPalWords+0, X : STA.l $7EC770
  LDA.w #$0122 : ORA.l FormHud_IconPalWords+2, X : STA.l $7EC772
  LDA.w #$013B : ORA.l FormHud_IconPalWords+4, X : STA.l $7EC7B0
  LDA.w #$013C : ORA.l FormHud_IconPalWords+6, X : STA.l $7EC7B2
  RTS

.to_y
  LDA.w #$0138 : ORA.l FormHud_IconPalWords+0, X : STA.l $7EC776
  LDA.w #$013A : ORA.l FormHud_IconPalWords+2, X : STA.l $7EC778
  LDA.w #$0132 : ORA.l FormHud_IconPalWords+4, X : STA.l $7EC7B6
  LDA.w #$0133 : ORA.l FormHud_IconPalWords+6, X : STA.l $7EC7B8
  RTS
}

; -----------------------------------------------------------------------------
; FormHud_TryDrawX_Long (M=16, X=16, any DBR)
; Draws form X ability icon into $7EC770/$7EC772/$7EC7B0/$7EC7B2 if active.
; Out: C=1 drew form icon, C=0 leave X box blank ($20AA). Preserves X/Y/DBR.
; -----------------------------------------------------------------------------
FormHud_TryDrawX_Long:
{
  PHP : REP #$10 : PHX : PHY
  SEP #$30
  JSR FormHud_ResolveSlots_Near
  LSR #4
  BEQ .none
  REP #$30
  AND.w #$000F
  LDY.w #$0000
  JSR FormHud_WriteQuadIcon_Near
  REP #$10 : PLY : PLX : PLP : SEC : RTL
.none
  REP #$10 : PLY : PLX : PLP : CLC : RTL
}

; -----------------------------------------------------------------------------
; FormHud_TryDrawY_Long (M=16, X=16, any DBR)
; Draws form Y ability icon (including restored Shovel on Wolf Y) into
; $7EC776/$7EC778/$7EC7B6/$7EC7B8 when HUD_ItemBoxItem returned 0.
; Out: C=1 drew Y icon, C=0 leave Y box blank ($20AA). Preserves X/Y/DBR.
; -----------------------------------------------------------------------------
FormHud_TryDrawY_Long:
{
  PHP : REP #$10 : PHX : PHY
  SEP #$30
  JSR FormHud_ResolveSlots_Near
  AND.b #$0F
  BEQ .none
  REP #$30
  AND.w #$000F
  LDY.w #$0001
  JSR FormHud_WriteQuadIcon_Near
  REP #$10 : PLY : PLX : PLP : SEC : RTL
.none
  REP #$10 : PLY : PLX : PLP : CLC : RTL
}

; -----------------------------------------------------------------------------
; FormHud_DmaCopy_Near (M=8, X=16, any DBR)
; In: X = 16-bit source offset in Bank $66, Y = VRAM word dest, A = byte len (<256)
; Sets $004300=$1801, $004304=#$66, $002115=#$80 before issuing DMA0.
; Preserves X=16 mode; clobbers A, X, Y.
; -----------------------------------------------------------------------------
FormHud_DmaCopy_Near:
{
  STA.l $004305
  LDA.b #$00 : STA.l $004306
  LDA.b #$80 : STA.l $002115
  LDA.b #FormHud_HeaderXYChr>>16 : STA.l $004304
  REP #$20
  LDA.w #$1801 : STA.l $004300
  TYA : STA.l $002116
  TXA : STA.l $004302
  SEP #$20
  LDA.b #$01 : STA.l $00420B
  RTS
}

; -----------------------------------------------------------------------------
; FormHud_NmiUpload_Long (called from HUD_NMIUpload in Overworld/time_system.asm)
; Entry: M=8, any X width, DBR=$00.
; Out: Preserves X/Y/DBR/P; restores $004304=#$7E.
; -----------------------------------------------------------------------------
FormHud_NmiUpload_Long:
{
  PHP : REP #$10 : PHX : PHY : SEP #$20

  ; 1. Upload contoured X & Y top-left header tiles ($1FE-$1FF -> VRAM $7FF0) once per scene.
  LDA.l HudChrCache : BIT.b #$04 : BNE .headers_ok
    ORA.b #$04 : STA.l HudChrCache
    LDX.w #FormHud_HeaderXYChr&$FFFF
    LDY.w #$7FF0
    LDA.b #32
    JSR FormHud_DmaCopy_Near
if defined("NMI_ARBITER_DEFINED")
    REP #$20 : LDA.w #32 : JSL NmiArbiter_ForceSpend|$800000 : SEP #$20
endif

.headers_ok
  ; 2. Dirty-check packed (x_id << 4) | y_id action icon CHR in gameplay VRAM.
  SEP #$10
  JSR FormHud_ResolveSlots_Near
  REP #$10
  CMP.l HudActionChrCache : BNE + : BRL .exit : +
  STA.l HudActionChrCache
  TAX                                   ; save packed ID in X low byte

  ; Check X-box icon (high nibble)
  LSR #4 : AND.b #$0F : BEQ .chk_y_chr
  CMP.b #$0E : BEQ .chk_y_chr           ; Field Map reuses MapGFX; keep Journal VRAM/cache intact
    PHX
    REP #$20
    AND.w #$000F : DEC : ASL #6
    CLC : ADC.w #FormHud_ActionIconChr&$FFFF
    PHA                                 ; stack: 1,S = 16-bit src
    TAX
    SEP #$20
    LDY.w #$7908                        ; $121-$122 (TL/TR) -> 32 B
    LDA.b #32
    JSR FormHud_DmaCopy_Near
    REP #$20
    PLA : CLC : ADC.w #32 : TAX
    SEP #$20
    LDY.w #$79D8                        ; $13B-$13C (BL/BR) -> 32 B
    LDA.b #32
    JSR FormHud_DmaCopy_Near
if defined("TRADING_QUEST_CHR_CACHE_DEFINED")
    LDA.b #$00 : STA.l JournalIconChrCache
endif
if defined("NMI_ARBITER_DEFINED")
    REP #$20 : LDA.w #64 : JSL NmiArbiter_ForceSpend|$800000 : SEP #$20
endif
    PLX

.chk_y_chr
  TXA : AND.b #$0F : BEQ .exit
    REP #$20
    AND.w #$000F : DEC : ASL #6
    CLC : ADC.w #FormHud_ActionIconChr&$FFFF
    PHA                                 ; stack: 1,S = 16-bit src + 0
    TAX : SEP #$20
    LDY.w #$79C0                        ; $138 (TL) -> 16 B
    LDA.b #16
    JSR FormHud_DmaCopy_Near
    REP #$20 : LDA 1, S : CLC : ADC.w #16 : STA 1, S : TAX : SEP #$20
    LDY.w #$79D0                        ; $13A (TR) -> 16 B
    LDA.b #16
    JSR FormHud_DmaCopy_Near
    REP #$20 : PLA : CLC : ADC.w #16 : TAX : SEP #$20
    LDY.w #$7990                        ; $132-$133 (BL/BR) -> 32 B
    LDA.b #32
    JSR FormHud_DmaCopy_Near
if defined("NMI_ARBITER_DEFINED")
    REP #$20 : LDA.w #64 : JSL NmiArbiter_ForceSpend|$800000 : SEP #$20
endif

.exit
  SEP #$20
  LDA.b #$7E : STA.l $004304
  REP #$10 : PLY : PLX : PLP
  RTL
}

; -----------------------------------------------------------------------------
; FormHud_DmaFast_Near (M=8, X=16, DBR=$00, VMAIN=$80, DMA0=$1801, $4304=#$66)
; In: X = 16-bit source offset in Bank $66, Y = VRAM word dest, A = byte len (<256)
; Fast .w I/O helper for staged HUD_NMIUpload_Dispatch (DBR=$00 guaranteed).
; -----------------------------------------------------------------------------
FormHud_DmaFast_Near:
{
  STA.w $4305
  STZ.w $4306
  STY.w $2116
  STX.w $4302
  LDA.b #$01 : STA.w $420B
  RTS
}

; -----------------------------------------------------------------------------
; FormHud_NmiUploadStep_Long (staged <= 64 B/frame FormHud CHR uploader)
; Entry: M=8, X=16, DBR=$00, VMAIN=$80, DMA0=$1801.
; Uploads AT MOST ONE dirty piece per VBlank:
;   1. Headers ($7FF0, 32 B) if HudChrCache bit 2 clear, OR
;   2. X-icon ($7908/$79D8, 64 B) if X nibble dirty & not 0/$E, OR
;   3. Y-icon ($79C0/$79D0/$7990, 64 B) if Y nibble dirty & not 0.
; Out: C=1 if a DMA ran, C=0 if all FormHud CHR is already resident.
;      Preserves X, Y, DBR, caller P (except Carry); restores $4304=#$7E.
; -----------------------------------------------------------------------------
FormHud_NmiUploadStep_Long:
{
  PHP : REP #$10 : PHX : PHY : SEP #$20

  ; 1. Upload contoured X & Y top-left header tiles ($1FE-$1FF -> VRAM $7FF0, 32 B).
  LDA.l HudChrCache : BIT.b #$04 : BNE .headers_ok
    ORA.b #$04 : STA.l HudChrCache
    LDA.b #FormHud_HeaderXYChr>>16 : STA.w $4304
    LDX.w #FormHud_HeaderXYChr&$FFFF
    LDY.w #$7FF0
    LDA.b #32
    JSR FormHud_DmaFast_Near
if defined("NMI_ARBITER_DEFINED")
    REP #$20 : LDA.w #32 : JSL NmiArbiter_ForceSpend|$800000 : SEP #$20
endif
    BRL .did_dma

.headers_ok
  ; 2. Resolve packed (x_id << 4) | y_id.
  SEP #$10
  JSR FormHud_ResolveSlots_Near
  REP #$10
  CMP.l HudActionChrCache : BNE + : BRL .clean : +
  TAX                                   ; X low = desired packed (x<<4)|y

  ; 2a. Check X-box high nibble.
  EOR.l HudActionChrCache : AND.b #$F0 : BEQ .chk_y
    LDA.l HudActionChrCache : AND.b #$0F : STA.l HudActionChrCache
    TXA : AND.b #$F0 : ORA.l HudActionChrCache : STA.l HudActionChrCache
    TXA : LSR #4 : AND.b #$0F : BEQ .chk_y
    CMP.b #$0E : BEQ .chk_y             ; Field Map reuses MapGFX (0 DMA)
      REP #$20
      AND.w #$000F : DEC : ASL #6
      CLC : ADC.w #FormHud_ActionIconChr&$FFFF
      PHA : TAX                         ; 1,S = 16-bit src
      SEP #$20
      LDA.b #FormHud_HeaderXYChr>>16 : STA.w $4304
      LDY.w #$7908 : LDA.b #32 : JSR FormHud_DmaFast_Near
      REP #$20 : PLA : CLC : ADC.w #32 : TAX : SEP #$20
      LDY.w #$79D8 : LDA.b #32 : JSR FormHud_DmaFast_Near
if defined("TRADING_QUEST_CHR_CACHE_DEFINED")
      LDA.b #$00 : STA.l JournalIconChrCache
endif
if defined("NMI_ARBITER_DEFINED")
      REP #$20 : LDA.w #64 : JSL NmiArbiter_ForceSpend|$800000 : SEP #$20
endif
      BRL .did_dma

.chk_y
  ; 2b. Check Y-box low nibble (X low still holds desired packed byte).
  TXA : EOR.l HudActionChrCache : AND.b #$0F : BEQ .clean
    LDA.l HudActionChrCache : AND.b #$F0 : STA.l HudActionChrCache
    TXA : AND.b #$0F : ORA.l HudActionChrCache : STA.l HudActionChrCache
    TXA : AND.b #$0F : BEQ .clean
      REP #$20
      AND.w #$000F : DEC : ASL #6
      CLC : ADC.w #FormHud_ActionIconChr&$FFFF
      PHA : TAX                         ; 1,S = 16-bit src
      SEP #$20
      LDA.b #FormHud_HeaderXYChr>>16 : STA.w $4304
      LDY.w #$79C0 : LDA.b #16 : JSR FormHud_DmaFast_Near
      REP #$20 : LDA 1, S : CLC : ADC.w #16 : STA 1, S : TAX : SEP #$20
      LDY.w #$79D0 : LDA.b #16 : JSR FormHud_DmaFast_Near
      REP #$20 : PLA : CLC : ADC.w #16 : TAX : SEP #$20
      LDY.w #$7990 : LDA.b #32 : JSR FormHud_DmaFast_Near
if defined("NMI_ARBITER_DEFINED")
      REP #$20 : LDA.w #64 : JSL NmiArbiter_ForceSpend|$800000 : SEP #$20
endif

.did_dma
  SEP #$20
  LDA.b #$7E : STA.w $4304
  REP #$10 : PLY : PLX : PLP
  SEC : RTL

.clean
  SEP #$20
  REP #$10 : PLY : PLX : PLP
  CLC : RTL
}

; Per-quadrant BG3 palette/priority high words: ((pal << 10) | $2000)
; Generated alongside build_hud_form_icons.py (4 words per icon ID 1..14).
FormHud_IconPalWords:
  dw $3000, $2C00, $3000, $2C00 ;  1: wolf_howl      (Pal 4, 3, 4, 3)
  dw $2800, $2800, $3400, $3400 ;  2: deku_nut       (Pal 2, 2, 5, 5)
  dw $3C00, $3C00, $3C00, $3C00 ;  3: deku_bubble    (Pal 7, 7, 7, 7)
  dw $2C00, $2C00, $2C00, $2C00 ;  4: zora_barrier   (Pal 3, 3, 3, 3)
  dw $2C00, $2C00, $2C00, $2C00 ;  5: zora_fin       (Pal 3, 3, 3, 3)
  dw $2800, $2800, $3C00, $3C00 ;  6: bunny_leap     (Pal 2, 2, 7, 7)
  dw $2C00, $2C00, $2C00, $2C00 ;  7: moosh_flutter  (Pal 3, 3, 3, 3)
  dw $3000, $3000, $3400, $3400 ;  8: garo_parry     (Pal 4, 4, 5, 5)
  dw $2800, $2800, $2800, $2800 ;  9: goron_roll     (Pal 2, 2, 2, 2)
  dw $2400, $2400, $2400, $2400 ; 10: frog_tongue    (Pal 1, 1, 1, 1)
  dw $2C00, $2800, $2800, $2C00 ; 11: fd_tempest     (Pal 3, 2, 2, 3)
  dw $3000, $3000, $2800, $2800 ; 12: wolf_dig_claws (Pal 4, 4, 2, 2)
  dw $3000, $3400, $3000, $3000 ; 13: wolf_shovel    (Pal 4, 5, 4, 4)
  dw $2800, $2400, $2800, $2800 ; 14: field_map      (Pal 2, 1, 2, 2)

FormHud_HeaderXYChr:
  incbin "gfx/hud_form_icons.2bpp":$00..$20
FormHud_ActionIconChr:
  incbin "gfx/hud_form_icons.2bpp":$20..$3A0
assert pc()-FormHud_HeaderXYChr == 928, "hud_form_icons.2bpp size mismatch"

FormHud_Bank66End:
assert pc() <= $66C000, "Menu/hud_form_icons.asm exceeded Bank $66 slice before $66C000"
assert pc() <= $669A00, "Menu/hud_form_icons.asm reached Overworld_ProximityScan ($669A00, Overworld/sprite_proximity_fast.asm)"
pullpc

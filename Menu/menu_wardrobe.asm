; =========================================================
; Link's House Back-Room Wardrobe Runtime & Full-Screen BG3 UI (Bank $6C)
; =========================================================
; Lives in Bank $6C ($6CC000..$6CFFFF, ColorSub-reclaimed 16 KiB free slice) —
; 0 B Bank $2B / Bank $2D / Bank $2E / Bank $6E delta!
;
; Features:
;   1. Human Link Outfit Runtime:
;      - WardrobeOutfitID ($7EF459, covered by vanilla $7EF000..$7EF4FF checksum;
;        leaves $7EF457..$7EF458 clear for agy/maple-event-20261122)
;        selects Human Link's sprite sheet & SP-7 mail palettes via Wardrobe_BankTable:
;          00      = Default Minish Cap Link (Bank $10, vanilla SP-7 palettes)
;          01..06  = Banks $75..$7A (ALTTP Link, Parallel Worlds, Awakening, NES Link,
;                    TP Zelda, Classic Zelda)
;          07..08  = FastROM Banks $FE..$FF (Tetra PC 0x3F0000, Tingle PC 0x3F8000)
;                    ($XX:8000..EFFF = 28 KiB 4BPP sheet,
;                     $XX:F000..F05F = Green/Blue/Red Mail 3x32 B SP-7 palettes).
;      - Out-of-range SRAM values (>= 9) clamp safely to 0.
;      - Respects Tunic_GetWorn (Green/Blue/Red) and outdoor Day/Night tinting
;        via Mask_LoadSp7PaletteTimed.
;      - Never disturbs Masks ($01..$05, $07..$0A), GBC ($06), Minish ($39),
;        Epona ($09), KORL, Bunny ($02E0 != 0), Save & Quit ($10 == $17), or
;        Armor defense ($7EF35B).
;
;   2. Link's House (Room $0104) Back-Room Cupboard Interactable:
;      - Standing in front of the upper-right loft standing cupboard (obj $004D
;        at tiles x=54..57, y=0..3 -> locX $01B0..$01CF, locY $0000..$001F),
;        room-local X in [$01A8..$01DC], room-local Y in [$0010..$0038],
;        facing UP ($2F == 0), grounded ($5D == 0), not carrying/grabbing/cutscene,
;        pressing A ($F6 & $80) opens the full-screen 32x28 BG3 Wardrobe menu.
;      - Zero base-ROM room edits and zero new 2bpp tiles (reuses $150-$179 ASCII
;        font & Oracle double frame tiles on BG3 VRAM $6800, leaving gameplay HUD
;        at VRAM $6000 untouched).
;      - Controls: Up/Down select outfit (0..8), A equips immediately ($BC + SP-7
;        + SRAM + confirm SFX), B / Start closes cleanly restoring BG3 HUD/palette.
;
; Bank $6C (>= $40) does NOT mirror low WRAM ($0000-$1FFF), so every $7E0100..$7E1FFF
; WRAM and $7E1000..$7E17FF tilemap access uses 24-bit long addressing, and calls to
; Palette_ArmorAndGloves explicitly switch DBR=$00 first.
; =========================================================

if not(defined("WARDROBE_OUTFIT_COUNT"))
  !WARDROBE_OUTFIT_COUNT = 9
  !WARDROBE_PAL_OFFSET   = $F000
endif

if not(defined("WARDROBE_WRAM_DEFINED"))
  !WARDROBE_WRAM_DEFINED = 1
  WardrobeMenu_Active    = $7EC9F1
  WardrobeMenu_Cursor    = $7EC9F2
  WardrobeMenu_Status    = $7EC9F3
endif

!WRD_PAL_WHITE  = $2400                 ; Pal 1 crisp white on opaque black
!WRD_PAL_GRAY   = $3000                 ; Pal 4 muted silver-gray
!WRD_PAL_GOLD   = $3400                 ; Pal 5 bright gold
!WRD_PAL_GREEN  = $3C00                 ; Pal 7 emerald green
!WRD_PIP_WORN   = $3D7B                 ; Pal 7 green beveled pip
!WRD_PIP_CUR    = $356A                 ; Pal 5 gold bullet dot
!WRD_PIP_OFF    = $316A                 ; Pal 4 muted silver dot
!WRD_ARROW_R    = $7419                 ; Pal 5 gold right-pointing triangle
!WRD_ARROW_L    = $3419                 ; Pal 5 gold left-pointing triangle

; Link's House (Room $0104) back-room loft cupboard (obj $004D) trigger box
; in room-local pixels (LinkX & $01FF, LinkY & $01FF).
; Cupboard occupies locX=$01B0..$01CF, locY=$0000..$001F; crates end at $01AF;
; east wall begins at $01D0; walkable loft floor begins at locY=$0020 (Link
; flush against cupboard stops at locY=$0018, or $0014..$0020).
!WRD_HOUSE_ROOM_LO = $04
!WRD_HOUSE_ROOM_HI = $01
!WRD_TRIG_X_MIN    = $01A8
!WRD_TRIG_X_MAX    = $01DC
!WRD_TRIG_Y_MIN    = $0010
!WRD_TRIG_Y_MAX    = $0038

pushpc

; Module RunInterface 0E.01 wrapper: passes straight through to Menu_Entry (Bank $2D)
; whenever WardrobeMenu_Active != 1 (0 B Bank $2D delta!).
org $00F877 : db WardrobeMenu_Module0E01Entry>>0
org $00F883 : db WardrobeMenu_Module0E01Entry>>8
org $00F88F : db WardrobeMenu_Module0E01Entry>>16

org $6CC000 ; @manifest-org-bank=$6C
Wardrobe_Bank6CStart:

; 9-byte outfit-slot -> Link GFX bank table (non-contiguous to avoid $6E..$74 and $7B..$7D):
;   00 MINISH LINK     ($10) | 01 ALTTP LINK      ($75) | 02 PARALLEL WORLDS ($76)
;   03 AWAKENING       ($77) | 04 NES LINK        ($78) | 05 TP ZELDA        ($79)
;   06 CLASSIC ZELDA   ($7A) | 07 TETRA           ($FE) | 08 TINGLE          ($FF)
Wardrobe_BankTable:
  db $10, $75, $76, $77, $78, $79, $7A, $FE, $FF
assert (pc()-Wardrobe_BankTable) == !WARDROBE_OUTFIT_COUNT

; ---------------------------------------------------------
; Returns active Human Link GFX bank ($10 or $75..$7A, $FE, $FF) in A.
; Clamps out-of-range WardrobeOutfitID (>= 9) to 0.
; Entry/Exit: M=8; preserves X (16-bit), Y (16-bit), DBR, P (except A).
; ---------------------------------------------------------
Wardrobe_GetHumanBank:
{
  PHP : REP #$10 : PHX : SEP #$20
  LDA.l WardrobeOutfitID
  CMP.b #!WARDROBE_OUTFIT_COUNT : BCC .valid
    LDA.b #$00 : STA.l WardrobeOutfitID
.valid
  REP #$20 : AND.w #$00FF : TAX : SEP #$20
  LDA.l Wardrobe_BankTable, X
  PLX : PLP
  RTL
}

; ---------------------------------------------------------
; Returns Carry SET (C=1) iff A is one of the 8 custom Wardrobe banks
; ($75..$7A, $FE, $FF). Returns C=0 for default $10, masks, and all other banks.
; Entry: M=8, any X, any DBR; A = bank byte to test.
; Exit:  Preserves A, X (16-bit), Y (16-bit), DBR, and caller P (except Carry).
; ---------------------------------------------------------
Wardrobe_IsCustomBank:
{
  PHP : REP #$10 : PHX : SEP #$20
  LDX.w #(!WARDROBE_OUTFIT_COUNT-1)
.loop
  CMP.l Wardrobe_BankTable, X : BEQ .yes
  DEX : BNE .loop                       ; stops before slot 0 ($10)
  PLX : PLP : CLC : RTL
.yes
  PLX : PLP : SEC : RTL
}

; ---------------------------------------------------------
; Applies active Human Link Wardrobe GFX bank ($BC) + worn-mail SP-7 palette.
; Entry: any M/X, any DBR.
; Exit:
;   - Carry SET  (C=1): custom Wardrobe outfit 1..8 applied ($BC=$75..$7A/$FE/$FF,
;                       SP-7 loaded via Mask_LoadSp7PaletteTimed, $15++).
;   - Carry CLEAR (C=0): not custom (either masked !CurrentMask != 0, Bunny
;                        $02E0 != 0, Save & Quit $10 == $17, or outfit 0 / OOB -> $BC=$10).
; Preserves X (16-bit), Y (16-bit), DBR, and caller P (except Carry).
; ---------------------------------------------------------
Wardrobe_ApplyHumanGfxAndPalette:
{
  PHP : REP #$30 : PHX : PHY : PHB
  SEP #$30

  ; Never disturb Masks ($01..$05, $07..$0A), GBC ($06), Minish ($05/$39),
  ; Epona ($09), vanilla Bunny ($02E0 != 0), or Save & Quit ($10 == $17).
  LDA.l $7E02B2 : BNE .not_custom
  LDA.l $7E02E0 : BNE .not_custom
  LDA.l $7E0010 : CMP.b #$17 : BEQ .default_slot

  LDA.l WardrobeOutfitID
  BEQ .default_slot
  CMP.b #!WARDROBE_OUTFIT_COUNT : BCC .custom_slot
    ; Out-of-range SRAM garbage: clamp safely to 0 (Default Minish Cap Link)
    LDA.b #$00 : STA.l WardrobeOutfitID
.default_slot
  LDA.b #$10 : STA.l $7E00BC
.not_custom
  REP #$30 : PLB : PLY : PLX : PLP
  CLC
  RTL

.custom_slot
  TAX
  LDA.l Wardrobe_BankTable, X           ; 1..8 -> $75..$7A, $FE, $FF
  STA.l $7E00BC                         ; set active Link sprite bank ($BC)

if defined("KORL_MOUNT_DEFINED")
  REP #$21
  JSL KORL_RefreshPaletteIfMounted      ; preserve KORL SP-3 boat palette if mounted
  SEP #$20
endif

  ; Select Green (0), Blue (1), or Red (2) worn tunic palette inside the outfit's bank.
  JSL Tunic_GetWorn                     ; A = 0, 1, or 2 (Armor $7EF35B stays untouched!)
  REP #$30
  AND.w #$00FF
  CMP.w #$0003 : BCC .mail_ok
    LDA.w #$0000
.mail_ok
  ASL #5                                ; 0->$0000, 1->$0020, 2->$0040
  CLC : ADC.w #!WARDROBE_PAL_OFFSET     ; $F000 / $F020 / $F040
  TAX                                   ; X = 16-bit source palette offset in outfit bank
  SEP #$20
  LDA.l $7E00BC                         ; A = 8-bit outfit bank ($75..$7A, $FE, $FF)
  JSL Mask_LoadSp7PaletteTimed          ; Day/Night + Indoor aware SP-7 upload + INC $15

  REP #$30 : PLB : PLY : PLX : PLP
  SEC
  RTL
}

; ---------------------------------------------------------
; Per-frame Room $0104 Back-Room Cupboard A-button trigger.
; Called from LinkMain_FrameHook (before Link_ControlHandler / TapRoll).
; Entry/Exit: preserves A (16-bit), X (16-bit), Y (16-bit), P, DBR.
; ---------------------------------------------------------
Wardrobe_CheckRoomTrigger:
{
  PHP : REP #$20 : PHA : SEP #$20

  ; Fast-path exit outside Link's House ($1B != 0, $10 == $07, $11 == 0, Room $0104)
  LDA.b $1B : BEQ .fast_exit
  LDA.b $10 : CMP.b #$07 : BNE .fast_exit
  LDA.b $11 : BNE .fast_exit
  LDA.b $A0 : CMP.b #!WRD_HOUSE_ROOM_LO : BNE .fast_exit
  LDA.b $A1 : CMP.b #!WRD_HOUSE_ROOM_HI : BNE .fast_exit

  ; Must be facing UP ($2F == 0) with a new A button press ($F6 bit 7)
  LDA.b $2F : BNE .fast_exit
  LDA.b $F6 : BMI .in_range
.fast_exit
  REP #$20 : PLA : PLP
  RTL
.in_range
  REP #$10 : PHX : PHY : PHB
  SEP #$30
  BRA .chk_state
.exit_early
  BRL .done_near

.chk_state
  ; Grounded default state, not carrying/grabbing/using item/in cutscene/already open
  LDA.b $5D : ORA.b $4D : ORA.b $46 : ORA.b $6C : ORA.b $3C : BNE .done_near
  LDA.l $7E0308 : ORA.l $7E0376 : ORA.l $7E0377 : BNE .done_near
  LDA.l $7E0301 : ORA.l $7E037A : ORA.l $7E02E4 : BNE .done_near
  LDA.l $7E0FFC : ORA.l $7E02E1 : ORA.l InCutScene : BNE .done_near
  LDA.l WardrobeMenu_Active : BNE .done_near

  ; Verify room-local coordinates in front of the upper-right back-room cupboard
  REP #$20
  LDA.b $22 : AND.w #$01FF
  CMP.w #!WRD_TRIG_X_MIN : BCC .done_near
  CMP.w #(!WRD_TRIG_X_MAX+1) : BCS .done_near
  LDA.b $20 : AND.w #$01FF
  CMP.w #!WRD_TRIG_Y_MIN : BCC .done_near
  CMP.w #(!WRD_TRIG_Y_MAX+1) : BCS .done_near

  ; Consume A button so Link_HandleAPress (wall grab / TapRoll) does not fire
  SEP #$20
  LDA.b $F6 : AND.b #$7F : STA.b $F6
  LDA.b $F2 : AND.b #$7F : STA.b $F2
  JSL WardrobeMenu_Open_Long|$800000

.done_near
  REP #$30 : PLB : PLY : PLX : PLA : PLP
  RTL
}

; ---------------------------------------------------------
; Module0E.01 wrapper: dispatches Wardrobe when active, else vanilla Menu_Entry.
; ---------------------------------------------------------
WardrobeMenu_Module0E01Entry:
{
  SEP #$30
  LDA.l WardrobeMenu_Active : CMP.b #$01 : BEQ .wardrobe
    JML Menu_Entry
.wardrobe
  JSL WardrobeMenu_Handler_Long|$800000
  ; VBlank-safe $0710 = 1 whenever $17 == 1 (exact match to Menu_Entry)
  SEP #$20
  LDA.b $17 : CMP.b #$01 : BNE .dma_ready
  LDA.l $7E0710 : BNE .dma_ready
    LDA.b #$01 : STA.l $7E0710
.dma_ready
  RTL
}

; ---------------------------------------------------------
; Open Full-Screen 32x28 BG3 Wardrobe Menu directly from gameplay.
; In: any M/X, any DBR. Out: SEP #$30, Carry set, DBR preserved.
; ---------------------------------------------------------
WardrobeMenu_Open_Long:
{
  PHB : PHK : PLB
  SEP #$30

  ; Save caller module ($07) and enter Module0E.01
  LDA.b $10 : STA.l $7E010C
  LDA.b #$0E : STA.b $10
  LDA.b #$01 : STA.b $11
  LDA.b #$00 : STA.l $7E0200
  STA.l WardrobeMenu_Status
  LDA.b #$01 : STA.l WardrobeMenu_Active

  ; Seed cursor on currently equipped outfit (clamped 0..8)
  LDA.l WardrobeOutfitID
  CMP.b #!WARDROBE_OUTFIT_COUNT : BCC .cur_ok
    LDA.b #$00 : STA.l WardrobeOutfitID
.cur_ok
  STA.l WardrobeMenu_Cursor

  ; Load Menu_Palette into live BG3 CGRAM $7EC502..$7EC53F (31 words; aux $7EC300 untouched!)
  REP #$30
  LDX.w #$003C
.pal_loop
  LDA.l Menu_Palette, X
  STA.l $7EC502, X
  DEX : DEX : BPL .pal_loop

  ; Full-screen 32x28 BG3 origin at VRAM $6800 (gameplay HUD at VRAM $6000 untouched!)
  LDA.w #$0000 : STA.b $E4
  LDA.w #$FF00 : STA.b $EA

  SEP #$30
  JSL WardrobeMenu_Draw_Long|$800000

  SEP #$30
  LDA.b #$22 : STA.l $7E0116            ; VRAM $6800 target
  LDA.b #$01 : STA.b $17                ; trigger 2 KiB BG3 tilemap DMA
  STA.l $7E0710                         ; skip Link/sprite DMA for 1 frame so 2 KiB fits VBlank
  INC.b $15                             ; upload Menu_Palette to CGRAM
  LDA.b #$11 : STA.l $7E012F            ; crisp menu open SFX
  STZ.b $F4 : STZ.b $F6                 ; prevent frame-0 button bleed
  PLB
  SEC
  RTL
}

; ---------------------------------------------------------
; Per-frame input handler while WardrobeMenu_Active == 1.
; Controls: Up/Down select (0..8), A equips immediately, B/Start closes.
; Out: SEP #$30, DBR preserved.
; ---------------------------------------------------------
WardrobeMenu_Handler_Long:
{
  PHB : PHK : PLB
  SEP #$30

  ; Safety guard if external transition left Module0E.01
  LDA.b $10 : CMP.b #$0E : BNE .force_clear
  LDA.b $11 : CMP.b #$01 : BEQ .live
.force_clear
  LDA.b #$00 : STA.l WardrobeMenu_Active : STA.l WardrobeMenu_Status
  PLB : RTL

.live
  ; B ($F4 bit 7) or Start ($F4 bit 4) closes cleanly
  LDA.b $F4 : BIT.b #$90 : BEQ .chk_nav
    JSR WardrobeMenu_Close_Near
    PLB : RTL

.chk_nav
  ; Up ($F4 bit 3) / Down ($F4 bit 2)
  LDA.b $F4 : BIT.b #$08 : BNE .move_up
  BIT.b #$04 : BNE .move_down

  ; A ($F6 bit 7): equip selected outfit immediately
  LDA.b $F6 : BPL .idle
    LDA.l WardrobeMenu_Cursor
    CMP.b #!WARDROBE_OUTFIT_COUNT : BCC .equip_ok
      LDA.b #$00 : STA.l WardrobeMenu_Cursor
  .equip_ok
    STA.l WardrobeOutfitID
    LDA.b #$01 : STA.l WardrobeMenu_Status
    LDA.b #$2B : STA.l $7E012F          ; positive equip confirm chime
    ; Apply $BC + SP-7 immediately so Link visibly changes as soon as menu closes!
    ; Set DBR=$00 first because Palette_ArmorAndGloves reads !CurrentMask ($02B2) abs.
    PHB : LDA.b #$00 : PHA : PLB
    JSL Palette_ArmorAndGloves
    PLB
    SEP #$30
    BRA .redraw

.move_up
  LDA.l WardrobeMenu_Cursor : BEQ .wrap_bottom
    DEC : BRA .store_cur
.wrap_bottom
  LDA.b #(!WARDROBE_OUTFIT_COUNT-1)
  BRA .store_cur

.move_down
  LDA.l WardrobeMenu_Cursor : INC
  CMP.b #!WARDROBE_OUTFIT_COUNT : BCC .store_cur
  LDA.b #$00

.store_cur
  STA.l WardrobeMenu_Cursor
  LDA.b #$00 : STA.l WardrobeMenu_Status
  LDA.b #$20 : STA.l $7E012F            ; cursor move SFX

.redraw
  JSL WardrobeMenu_Draw_Long|$800000
  SEP #$30
  LDA.b #$22 : STA.l $7E0116
  LDA.b #$01 : STA.b $17
.idle
  PLB
  RTL
}

; ---------------------------------------------------------
; Close Wardrobe cleanly, restoring BG3 scroll, HUD CGRAM palette,
; and gameplay module with zero BG3 artifacts.
; Entry: DBR = $6C, M/X = 8. Exit: SEP #$30.
; ---------------------------------------------------------
WardrobeMenu_Close_Near:
{
  LDA.b #$00
  STA.l WardrobeMenu_Active
  STA.l WardrobeMenu_Status
  STA.l $7E0200

  ; Restore BG3 scroll to (0, 0) -> gameplay HUD at VRAM $6000
  REP #$30
  LDA.w #$0000
  STA.b $E4
  STA.b $EA

  ; Restore BG3/HUD palettes from aux CGRAM buffer ($7EC300..$7EC33E -> $7EC500..$7EC53E)
  LDX.w #$003E
.pal_restore
  LDA.l $7EC300, X
  STA.l $7EC500, X
  DEX : DEX : BPL .pal_restore

  SEP #$30
  ; Return to saved gameplay module ($010C, typically $07 Underworld)
  LDA.l $7E010C : STA.b $10
  STZ.b $11
  STZ.b $F4
  STZ.b $F6

  ; Force HUD, clock, and CGRAM sync; keep $17 = 0 so $0710 stays 0 and NMI
  ; immediately DMAs Link's new $BC outfit tiles on Frame 0 back in gameplay!
  LDA.b #$FF : STA.l HudClockLastMinutes
if defined("HUD_DIRTY_WRAM_DEFINED")
  LDA.b #$01 : STA.l HudBufferDirty
endif
  INC.b $15
  INC.b $16
  STZ.b $17
  LDA.b #$12 : STA.l $7E012F            ; menu close SFX
  RTS
}

; =========================================================
; Master 32x28 BG3 Renderer for Wardrobe (Bank $6C)
; Writes $7E1000..$7E17FF completely using existing $150-$179 font & frame tiles.
; Out: SEP #$30, DBR preserved.
; =========================================================
WardrobeMenu_Draw_Long:
{
  PHB : PHK : PLB
  SEP #$30

  ; Sanitize cursor & saved outfit ID for display
  LDA.l WardrobeMenu_Cursor : CMP.b #!WARDROBE_OUTFIT_COUNT : BCC .cur_ok
    LDA.b #$00 : STA.l WardrobeMenu_Cursor
.cur_ok
  LDA.l WardrobeOutfitID : CMP.b #!WARDROBE_OUTFIT_COUNT : BCC .id_ok
    LDA.b #$00 : STA.l WardrobeOutfitID
.id_ok

  ; 1. Draw opaque 32x28 Oracle double frame + dividers (rows 3, 19, 22)
  JSR WardrobeMenu_DrawFrame_Near

  ; 2. Header Row 2: "> WARDROBE <" + "XX-09"
  REP #$30
  LDA.w #!WRD_ARROW_R : STA.l $7E1000+menu_offset(2,3)
  LDA.w #!WRD_PAL_GOLD : STA.b $06
  LDX.w #menu_offset(2,5) : LDY.w #Wrd_TitleStr : JSR WardrobeMenu_DrawCStr_Near
  LDA.w #!WRD_ARROW_L : STA.l $7E1000+menu_offset(2,14)

  LDA.w #!WRD_PAL_GRAY : STA.b $06
  LDX.w #menu_offset(2,23)
  SEP #$20
  LDA.l WardrobeMenu_Cursor : INC A     ; 1..9
  JSR WardrobeMenu_DrawDec2_Near
  LDY.w #Wrd_Of09Str : JSR WardrobeMenu_DrawCStr_Near

  ; 3. Draw all 9 outfit rows (rows 7..15, symmetrically centered — zero hidden items!)
  SEP #$30
  STZ.b $0F                             ; slot index 0..8
.row_loop
  REP #$30
  ; Row offset = menu_offset(7 + slot, 0) = (7 + slot) * 64
  LDA.b $0F : AND.w #$00FF : CLC : ADC.w #$0007
  ASL #6 : STA.b $02                    ; $02 = row byte offset

  SEP #$20
  LDA.b $0F : CMP.l WardrobeMenu_Cursor : BNE .not_sel
    REP #$20
    LDX.b $02
    LDA.w #!WRD_ARROW_R : STA.l $7E1006, X ; col 3: gold cursor arrow
    LDA.w #!WRD_PAL_GOLD : STA.b $06
    BRA .draw_pip
.not_sel
  REP #$20
  LDA.w #!WRD_PAL_WHITE : STA.b $06

.draw_pip
  LDX.b $02
  SEP #$20
  LDA.b $0F : CMP.l WardrobeOutfitID : BEQ .pip_worn
  CMP.l WardrobeMenu_Cursor : BEQ .pip_cur
    REP #$20 : LDA.w #!WRD_PIP_OFF : BRA .store_pip
.pip_cur
    REP #$20 : LDA.w #!WRD_PIP_CUR : BRA .store_pip
.pip_worn
    REP #$20 : LDA.w #!WRD_PIP_WORN
.store_pip
  STA.l $7E1008, X                      ; col 4: status pip

  ; Outfit name at col 6 ($02 + 12)
  LDA.b $02 : CLC : ADC.w #12 : TAX
  LDA.b $0F : AND.w #$00FF : ASL : TAY
  LDA.w Wardrobe_NamePtrs, Y : TAY
  JSR WardrobeMenu_DrawCStr_Near

  ; Right-side "WORN" green badge at col 24 ($02 + 48) for active outfit
  SEP #$20
  LDA.b $0F : CMP.l WardrobeOutfitID : BNE .next_row
    REP #$20
    LDA.w #!WRD_PAL_GREEN : STA.b $06
    LDA.b $02 : CLC : ADC.w #48 : TAX
    LDY.w #Wrd_WornBadgeStr
    JSR WardrobeMenu_DrawCStr_Near

.next_row
  SEP #$30
  INC.b $0F
  LDA.b $0F : CMP.b #!WARDROBE_OUTFIT_COUNT : BCS .rows_done
  BRL .row_loop

.rows_done
  ; 4. Info panel: Row 20 "WORN: <NAME>", Row 21 "MAIL: <GREEN/BLUE/RED TUNIC>"
  REP #$30
  LDA.w #!WRD_PAL_GOLD : STA.b $06
  LDX.w #menu_offset(20,3) : LDY.w #Wrd_LblWorn : JSR WardrobeMenu_DrawCStr_Near
  LDA.w #!WRD_PAL_WHITE : STA.b $06
  LDA.l WardrobeOutfitID : AND.w #$00FF : ASL : TAY
  LDA.w Wardrobe_NamePtrs, Y : TAY
  JSR WardrobeMenu_DrawCStr_Near

  LDA.w #!WRD_PAL_GOLD : STA.b $06
  LDX.w #menu_offset(21,3) : LDY.w #Wrd_LblMail : JSR WardrobeMenu_DrawCStr_Near
  LDA.w #!WRD_PAL_WHITE : STA.b $06
  JSL Tunic_GetWorn
  AND.w #$00FF : CMP.w #$0003 : BCC .tunic_ok
    LDA.w #$0000
.tunic_ok
  ASL : TAY
  LDA.w Wrd_TunicPtrs, Y : TAY
  JSR WardrobeMenu_DrawCStr_Near

  ; 5. Status Row 23 + Control Legend Row 25
  LDA.w #!WRD_PAL_GOLD : STA.b $06
  LDX.w #menu_offset(23,3)
  SEP #$20
  LDA.l WardrobeMenu_Status : BNE .st_equipped
    REP #$20 : LDY.w #Wrd_PromptStr : BRA .draw_st
.st_equipped
    REP #$20 : LDY.w #Wrd_EquippedStr
.draw_st
  JSR WardrobeMenu_DrawCStr_Near

  LDA.w #!WRD_PAL_GRAY : STA.b $06
  LDX.w #menu_offset(25,3) : LDY.w #Wrd_LegendStr : JSR WardrobeMenu_DrawCStr_Near

  SEP #$30
  PLB
  RTL
}

; ---------------------------------------------------------
; Opaque 32x28 Oracle Double Frame + Dividers (Rows 3, 19, 22)
; ---------------------------------------------------------
WardrobeMenu_DrawFrame_Near:
{
  REP #$30
  LDA.w #$3417
  LDX.w #$00FE
.fill
  STA.l $7E1000, X : STA.l $7E1100, X : STA.l $7E1200, X : STA.l $7E1300, X
  STA.l $7E1400, X : STA.l $7E1500, X : STA.l $7E1600, X : STA.l $7E1700, X
  DEX #2 : BPL .fill

  LDX.w #$0036
.top_bot
  LDA.w #$3831 : STA.l $7E1000+menu_offset(0,2), X
  LDA.w #$3821 : STA.l $7E1000+menu_offset(1,2), X
  LDA.w #$B821 : STA.l $7E1000+menu_offset(26,2), X
  LDA.w #$B831 : STA.l $7E1000+menu_offset(27,2), X
  LDA.w #$303F
  STA.l $7E1000+menu_offset(3,2), X
  STA.l $7E1000+menu_offset(19,2), X
  STA.l $7E1000+menu_offset(22,2), X
  DEX #2 : BPL .top_bot

  ; Corners
  LDA.w #$3800 : STA.l $7E1000+menu_offset(0,0)
  LDA.w #$3801 : STA.l $7E1000+menu_offset(0,1)
  LDA.w #$7801 : STA.l $7E1000+menu_offset(0,30)
  LDA.w #$7800 : STA.l $7E1000+menu_offset(0,31)

  LDA.w #$3810 : STA.l $7E1000+menu_offset(1,0)
  LDA.w #$3811 : STA.l $7E1000+menu_offset(1,1)
  LDA.w #$7811 : STA.l $7E1000+menu_offset(1,30)
  LDA.w #$7810 : STA.l $7E1000+menu_offset(1,31)

  LDA.w #$B810 : STA.l $7E1000+menu_offset(26,0)
  LDA.w #$B811 : STA.l $7E1000+menu_offset(26,1)
  LDA.w #$F811 : STA.l $7E1000+menu_offset(26,30)
  LDA.w #$F810 : STA.l $7E1000+menu_offset(26,31)

  LDA.w #$B800 : STA.l $7E1000+menu_offset(27,0)
  LDA.w #$B801 : STA.l $7E1000+menu_offset(27,1)
  LDA.w #$F801 : STA.l $7E1000+menu_offset(27,30)
  LDA.w #$F800 : STA.l $7E1000+menu_offset(27,31)

  ; Vertical edges (rows 2..25)
  LDX.w #menu_offset(2,0)
  LDY.w #24
.sides
  LDA.w #$3832 : STA.l $7E1000, X
  LDA.w #$3820 : STA.l $7E1002, X
  LDA.w #$7820 : STA.l $7E103C, X
  LDA.w #$7832 : STA.l $7E103E, X
  TXA : CLC : ADC.w #$0040 : TAX
  DEY : BNE .sides
  RTS
}

; In: M/X=16, X = tilemap offset, Y = Bank $6C null-terminated ASCII string, $06 = pal word.
; Out: M/X=16, X advanced past string.
WardrobeMenu_DrawCStr_Near:
{
  SEP #$20
.loop
  LDA.w $0000, Y : BEQ .done
  INY
  JSR WardrobeMenu_AsciiToTile_Near
  STA.l $7E1000, X
  INX #2
  SEP #$20
  BRA .loop
.done
  REP #$20
  RTS
}

; In: M=8, X=16, $06 = pal word. Out: M=16, X=16, A = tile word.
WardrobeMenu_AsciiToTile_Near:
{
  CMP.b #$41 : BCC .not_alpha
  CMP.b #$5B : BCS .not_alpha
    SEC : SBC.b #$41
    REP #$20 : AND.w #$00FF : CLC : ADC.w #$0150 : ORA.b $06 : RTS
.not_alpha
  CMP.b #$30 : BCC .not_digit
  CMP.b #$3A : BCS .not_digit
    SEC : SBC.b #$30
    REP #$20 : AND.w #$00FF : CLC : ADC.w #$0170 : ORA.b $06 : RTS
.not_digit
  CMP.b #$3A : BNE .not_colon           ; ':'
    REP #$20 : LDA.w #$016B : ORA.b $06 : RTS
.not_colon
  CMP.b #$2E : BNE .not_dot             ; '.'
    REP #$20 : LDA.w #$016A : ORA.b $06 : RTS
.not_dot
  CMP.b #$2D : BNE .space               ; '-'
    REP #$20 : LDA.w #$003F : ORA.b $06 : RTS
.space
  REP #$20 : LDA.w #$0017 : ORA.b $06 : RTS
}

; Draw 2-digit zero-padded decimal (00..99). In: M=8, X=16, A=val, $06=pal. Out: M=16, X+=4.
WardrobeMenu_DrawDec2_Near:
{
  LDY.w #$0000
.tens
  CMP.b #10 : BCC .done_tens
  SEC : SBC.b #10 : INY : BRA .tens
.done_tens
  STA.b $00
  REP #$20
  TYA : AND.w #$00FF : CLC : ADC.w #$0170 : ORA.b $06
  STA.l $7E1000, X : INX #2
  LDA.b $00 : AND.w #$00FF : CLC : ADC.w #$0170 : ORA.b $06
  STA.l $7E1000, X : INX #2
  RTS
}

; =========================================================
; Roster Names & UI Strings (Bank $6C, cleartable ASCII)
; =========================================================
pushtable
cleartable

Wrd_TitleStr:     db "WARDROBE",0
Wrd_Of09Str:      db "-09",0
Wrd_WornBadgeStr: db "WORN",0
Wrd_LblWorn:      db "WORN: ",0
Wrd_LblMail:      db "MAIL: ",0
Wrd_PromptStr:    db "PRESS A TO EQUIP OUTFIT",0
Wrd_EquippedStr:  db "OUTFIT EQUIPPED  B:EXIT",0
Wrd_LegendStr:    db "U.D:MOVE  A:EQUIP  B:EXIT",0

Wrd_TunicPtrs:
  dw .t0, .t1, .t2
.t0 db "GREEN TUNIC",0
.t1 db "BLUE TUNIC",0
.t2 db "RED TUNIC",0

Wardrobe_NamePtrs:
  dw .n00, .n01, .n02, .n03, .n04, .n05, .n06, .n07, .n08
assert (pc()-Wardrobe_NamePtrs) == (!WARDROBE_OUTFIT_COUNT*2)

.n00 db "MINISH LINK",0
.n01 db "ALTTP LINK",0
.n02 db "PARALLEL WORLDS",0
.n03 db "AWAKENING",0
.n04 db "NES LINK",0
.n05 db "TP ZELDA",0
.n06 db "CLASSIC ZELDA",0
.n07 db "TETRA",0
.n08 db "TINGLE",0

pulltable

Wardrobe_Bank6CEnd:
if defined("MINECART_WAVE2_BANK6C")
  assert pc() <= $6CCA00, "Menu/menu_wardrobe.asm exceeded $6CCA00 (Minecart Wave 2A Bank $6C slice)"
endif
assert pc() <= $6D0000, "Menu/menu_wardrobe.asm exceeded Bank $6C slice ($6CC000..$6CFFFF)"
print "Bank6C Wardrobe End:              ", pc, " (", dec($6D0000-pc()), " B free in slice, used ", dec(Wardrobe_Bank6CEnd-Wardrobe_Bank6CStart), " B)"
pullpc

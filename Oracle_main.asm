; =========================================================
;           The Legend of Zelda: Oracle of Secrets
;                   Composed by: Scawful
;
; Custom Code and Data Memory Map:
;
;   Bank $20 ($208000): Expanded Music (Music/all_music.asm)
;   Bank $21-$27: Editor reserved; bank $23 split in Core/ZS ROM MAP.txt
;   Bank $28 ($288000): ZSCustomOverworld (Overworld/ZSCustomOverworld.asm)
;   Bank $29-$2A: Editor reserved; selected D3 streams remain Yaze-owned
;   Bank $2B ($2B8000): Items (Items/all_items.asm)
;   Bank $2C ($2C8000): Underworld/Dungeons (Dungeons/dungeons.asm)
;   Bank $2D ($2D8000): Menu (Menu/menu.asm)
;   Bank $2E ($2E8000): HUD (Menu/menu.asm)
;   Bank $2F ($2F8000): Expanded Message Bank (Core/message.asm)
;   Bank $30 ($308000): Sprites (Sprites/all_sprites.asm)
;   Bank $31 ($318000): Sprites (Sprites/all_sprites.asm)
;   Bank $32 ($328000): Sprites (Sprites/all_sprites.asm)
;   Bank $33 ($338000): Moosh Form Gfx and Palette (Masks/all_masks.asm)
;   Bank $34 ($348000): Time System, Custom Overworld Overlays, Gfx (Masks/all_masks.asm)
;   Bank $35 ($358000): Deku Link Gfx and Palette (Masks/all_masks.asm)
;   Bank $36 ($368000): Zora Link Gfx and Palette (Masks/all_masks.asm)
;   Bank $37 ($378000): Bunny Link Gfx and Palette (Masks/all_masks.asm)
;   Bank $38 ($388000): Wolf Link Gfx and Palette (Masks/all_masks.asm)
;   Bank $39 ($398000): Minish Link Gfx (Masks/all_masks.asm)
;   Bank $3A ($3A8000): Mask Routines, Custom Ancillae (Deku Bubble) (Masks/all_masks.asm)
;   Bank $3B ($3B8000): GBC Link Gfx (Masks/all_masks.asm)
;   Bank $3C: Unused
;   Bank $3D: ZS Tile16
;   Bank $3E: LW ZS Tile32
;   Bank $3F: DW ZS Tile32
;   Bank $40 ($408000): LW World Map (Overworld/overworld.asm)
;   Bank $41 ($418000): DW World Map (Overworld/overworld.asm)
;
;   Patches: Core/patches.asm and Util/item_cheat.asm use pushpc/pullpc and org
;            for targeted modifications within vanilla ROM addresses.
; =========================================================

incsrc    "Util/macros.asm"
incsrc    "Config/module_flags.asm"
incsrc    "Config/feature_flags.asm"
; Resource bodies remain opt-in until the saved-ROM compiler binds them.
if not(defined("SPECIAL_OVERWORLD_RESOURCES_ENABLED"))
  !SPECIAL_OVERWORLD_RESOURCES_ENABLED = 0
endif
; Palette lifecycle remains opt-in until the resident palette compiler binds it.
if not(defined("SPECIAL_OVERWORLD_PALETTE_ENABLED"))
  !SPECIAL_OVERWORLD_PALETTE_ENABLED = 0
endif
assert !SPECIAL_OVERWORLD_PALETTE_ENABLED == 0 || !SPECIAL_OVERWORLD_PALETTE_ENABLED == 1
; The input descriptor selects native readers; stale cache files cannot
; activate them for a direct legacy assembly. Build regenerates this include.
if read4($28F000) == $4F534F4F && read4($28F004) == $32393157
if read2($28F008) == $0003 || read2($28F008) == $0004 || read2($28F008) == $0005
  assert canreadfile1(".cache/special_overworld_reader_constants.asm", 0), "Run build_rom.sh to generate native reader constants"
  incsrc ".cache/special_overworld_reader_constants.asm"
  assert !SPECIAL_OVERWORLD_NATIVE == 1, "Native reader constants do not match the selected ROM"
  assert read4($28F01C) == !SPECIAL_OVERWORLD_DIRECTORY_CRC, "Native reader constants are stale; run build_rom.sh"
  if read2($28F008) == $0005
    assert !SPECIAL_OVERWORLD_SEMANTIC_ENABLED == 1, "Revision5 requires explicit semantic Build admission"
    assert defined("SPECIAL_OVERWORLD_SEMANTIC_REVISION"), "Revision5 semantic bindings are missing"
    assert !SPECIAL_OVERWORLD_SEMANTIC_REVISION == 5, "Revision5 semantic bindings have the wrong format"
  endif
endif
endif
if !SPECIAL_OVERWORLD_PALETTE_ENABLED == 1
  assert !SPECIAL_OVERWORLD_NATIVE == 1, "Native palette lifecycle requires native readers"
  assert !DISABLE_OVERWORLD == 0, "Native palette lifecycle requires the overworld module"
endif
incsrc    "Core/structs.asm"

; Vanilla WRAM and SRAM
incsrc    "Core/ram.asm"

namespace Oracle
{
  ; Core always included — symbols, RAM, SRAM, message system
  incsrc "Core/link.asm"
  incsrc "Core/sram.asm"
  incsrc "Core/symbols.asm"
  assert !DISABLE_OVERWORLD == 0, "Kalyxo ferry requires the overworld module"
  incsrc "Core/message.asm"
  incsrc "Core/progression.asm"
  !OCARINA_SONGS_ENGINE_INCLUDED = 1
  incsrc "Items/ocarina_songs_engine.asm"
  !NMI_ARBITER_DEFINED = 1
  if !DISABLE_ITEMS == 0
    !LENS_TRUESIGHT_API = 1
  endif

  if !DISABLE_SPRITES == 0 && !DISABLE_MASKS == 0 && !DISABLE_ITEMS == 0 && !DISABLE_MENU == 0
    !TAIL_POND_SCENE_ENABLED = 1
  endif
  if !DISABLE_MENU == 0
    !WARDROBE_DEFINED = 1
  endif
  if !DISABLE_MENU == 0 && !DISABLE_ITEMS == 0
    !FORM_HUD_ICONS_DEFINED = 1
  endif
  !PART00_POLISH_DEFINED = 1
  if !DISABLE_ITEMS == 0
    !COL21_ITEMS_DEFINED = 1
    !OOSI_EXTENDED_RECEIPTS = 1
  endif

  ; --- Conditionally included modules ---
  ; Toggle !DISABLE_* flags in Util/macros.asm for bug isolation.
  ; Dependencies:
  ;   Music     — standalone, no cross-module deps
  ;   Overworld — uses Core symbols; ZSCustomOverworld also loaded separately
  ;   Dungeon   — uses Core symbols, some Sprite symbols
  ;   Sprites   — uses Core symbols, Items symbols (ForcePrizeDrop, etc.)
  ;   Masks     — uses Core + Sprites symbols
  ;   Items     — uses Core symbols, some Sprite symbols
  ;   Menu      — uses Core symbols, some Items symbols
  ;   Patches   — uses Core symbols, modifies vanilla ROM addresses

  if !DISABLE_MUSIC == 0
    %log_section("Music", !LOG_MUSIC)
    incsrc "Music/all_music.asm"
  else
    print "*** MUSIC DISABLED ***"
  endif

  if !DISABLE_OVERWORLD == 0
    !ABYSS_TILE16_BANK_ACTIVE = 1
    %log_section("Overworld", !LOG_OVERWORLD)
    incsrc "Overworld/colorsub_lut.asm"
    incsrc "Overworld/overworld.asm"
    incsrc "Core/credits_text.asm" ; staff-roll names (generate_credits_text.py)
  else
    print "*** OVERWORLD DISABLED ***"
  endif

  if !DISABLE_DUNGEON == 0
    %log_section("Dungeon", !LOG_DUNGEON)
    incsrc "Dungeons/dungeons.asm"
  else
    print "*** DUNGEON DISABLED ***"
  endif

  if !DISABLE_SPRITES == 0
    %log_section("Sprites", !LOG_SPRITES)
    incsrc "Sprites/all_sprites.asm"
    incsrc "Sprites/NPCs/abyss_gbc_npcs.asm"
  else
    print "*** SPRITES DISABLED ***"
  endif

  if !DISABLE_MASKS == 0
    %log_section("Masks", !LOG_MASKS)
    incsrc "Masks/all_masks.asm"
  else
    print "*** MASKS DISABLED ***"
  endif

  if !DISABLE_ITEMS == 0
    %log_section("Items", !LOG_ITEMS)
    !TAP_ROLL_DEFINED = 1
    incsrc "Items/rocs_cape.asm"
    incsrc "Items/all_items.asm"
    if !DISABLE_DUNGEON == 0
      incsrc "Dungeons/sky_elevation.asm"
    endif
    incsrc "Items/col21_items.asm"
    incsrc "Core/Generated/extended_receipts.asm"
    if defined("SpecialSoaring_Count") && defined("FEATHER_FLIP_DEFINED")
      assert SpecialSoaring_CodeEnd <= FeatherFlip_Bank5FStart, "SpecialSoaring_CodeEnd overruns FeatherFlip_Bank5FStart ($5FE800)"
    endif
  else
    print "*** ITEMS DISABLED ***"
  endif

  if !DISABLE_MENU == 0
    %log_section("Menu", !LOG_MENU)
    incsrc "Menu/menu.asm"
    incsrc "Menu/menu_debug.asm"
    incsrc "Core/Generated/wardrobe_sheets.asm"
    incsrc "Menu/menu_wardrobe.asm"
  else
    print "*** MENU DISABLED ***"
  endif

  ; Finale cutscenes (Lane B: Bank $6D, decoupled from Ganondorf Bank $2A)
  if !DISABLE_SPRITES == 0 && !DISABLE_ITEMS == 0
    incsrc "Core/finale_cutscenes.asm"
  endif

  ; RC opening sequence
    incsrc "Core/Cutscene/opening.asm"

  ; Intro Scene 0 storybook art engine
    incsrc "Core/Cutscene/attract_storybook.asm"

  ; Oracle title screen BG2 (default on; see Util/macros.asm).
    incsrc "Core/title/title_screen.asm"

  ; Oracle file select restyle, option E (default on; see Util/macros.asm).
    incsrc "Core/title/file_select.asm"

  ; Native 2-player feature
    incsrc "Sprites/Players/player2.asm"

  ; Part00 villager lines and checkpoint (default on; see Util/macros.asm).
  ; The Wisdom dream scene shares its room-sprites hook ($09C2C3), and so does
  ; the dream return (shows Link after Link_WarpToRoom hides him).
  incsrc "Core/part00.asm"

  ; Dream entry effect in Maple's hut (default on; see Util/macros.asm).
  ; Own region $2BF000; Part00_RoomSprites restores its colour math.
  if !DISABLE_SPRITES == 0
    incsrc "Sprites/NPCs/dream_entry_fx.asm"
  endif

  if !ENABLE_DEBUG_TOOLS == 1
    incsrc "Util/item_cheat.asm"
  endif

  if !DISABLE_PATCHES == 0
    incsrc "Core/patches.asm"

; Bank $6B: Post-Beta-1 Quest Custody ($6BA000..$6BFFFF, zero bytes in Bank $2B)
pushpc
if !DISABLE_SPRITES == 0
  assert Garo_Bank6B_End <= $6BA000, "Garo overran CrescentThieves Bank $6B slice ($6BA000)"
endif
org $6BA000 ; @manifest-org-bank=$6B
  incsrc "Items/crescent_thieves.asm"
  EonJabu_Sheet:
    incbin "Data/graphics/npcs/eon_jabu_bg.lz2"
  EonJabu_Sheet5:
    incbin "Data/graphics/npcs/eon_jabu_bg5.lz2"
  if !DISABLE_SPRITES == 0
    incsrc "Sprites/Objects/ice_block_gfx.asm"
  endif
  incsrc "Dungeons/glacia_proto_gates.asm"
  incsrc "Overworld/sea_zora_region_doors.asm"
  Bank6B_FreeSpaceStart:
  print "Bank6B Free Space: ", dec($6C0000-Bank6B_FreeSpaceStart), " bytes"
  if !DISABLE_SPRITES == 0
    assert pc() <= $6BC000, "CrescentThieves overran Wayward MC Cast Bank $6B slice ($6BC000)"
  endif
  assert pc() <= $6C0000, "Bank $6B allocations exceeded $6BFFFF!"
pullpc
; Boss overflow in the unused wardrobe/mask bank tails. Each wardrobe sheet and its
; mail palettes end at $xxF060 (Core/Generated/wardrobe_sheets.asm), leaving
; $xxF060..$xxFFFF (4000 B) per bank. Bank $73 $D000 is King Dodongo's chamber.
pushpc
if !DISABLE_SPRITES == 0
org $75F060 ; @manifest-org-bank=$75
  ; HDMA ch6 wave/twist, palette seek, mosaic, ch5 window-2 light column.
  incsrc "Sprites/Bosses/boss_fx.asm"
  assert pc() <= $760000, "BossFx exceeded the Bank $75 tail ($75F060..$75FFFF)"
org $77F060 ; @manifest-org-bank=$77
  ; Twin Cloud Mantas ground rule + Sanctuary Cloud finale (JSL from bank $2E). Defines !MPat_*, so it comes first.
  incsrc "Sprites/Bosses/d8_boss_ground.asm"
  print "Bank77 D8 ground End:            ", hex(pc()), " (", dec($780000-pc()), " B free in Bank $77 tail)"
  assert pc() <= $780000, "D8 ground exceeded the Bank $77 tail ($77F060..$77FFFF)"
org $76F060 ; @manifest-org-bank=$76
  ; Twin Cloud Mantas helpers (the D8 bank $2E slots are full).
  incsrc "Sprites/Bosses/d8_boss_bank73.asm"
  print "Bank76 D8 helpers End:           ", hex(pc()), " (", dec($770000-pc()), " B free in Bank $76 tail)"
  assert pc() <= $770000, "D8 helpers exceeded the Bank $76 tail ($76F060..$76FFFF)"
org $79F060 ; @manifest-org-bank=$79
  ; Twin Cloud Mantas eclipse helpers + storm strike (the $76/$77 tails are full).
  incsrc "Sprites/Bosses/d8_boss_storm.asm"
  print "Bank79 D8 storm End:             ", hex(pc()), " (", dec($7A0000-pc()), " B free in Bank $79 tail)"
  assert pc() <= $7A0000, "D8 storm exceeded the Bank $79 tail ($79F060..$79FFFF)"
org $7AF060 ; @manifest-org-bank=$7A
  ; Twin Cloud Mantas Round-5 AI, Solo Aggro spacing, CGRAM cache, Cloud Pad/glide & Gale bank helpers (Bank $7A tail).
  incsrc "Sprites/Bosses/d8_boss_bank7a.asm"
  print "Bank7A D8 bank7a End:            ", hex(pc()), " (", dec($7B0000-pc()), " B free in Bank $7A tail)"
  assert pc() <= $7B0000, "D8 bank7a exceeded the Bank $7A tail ($7AF060..$7AFFFF)"
endif
pullpc
  else
    print "*** PATCHES DISABLED ***"
  endif

  ; incsrc "Core/capture.asm"
  incsrc "Core/nmi_arbiter.asm"

  ; Selective High-Bank FastROM ($420D = #$01, header $7FD5 = $30, $7FD7 = $0C).
  ; Keeps vanilla banks $00-$3F at 2.68 MHz while running $80+ high banks at 3.58 MHz.
  pushpc
  assert read1($00FFD5) == $20 && read1($00FFD7) == $0A, "Unexpected ROM header $FFD5/$FFD7 before FastROM patch"
  org $00FFD5 : db $30 ; FastROM LoROM
  org $00FFD7 : db $0C ; 4 MB (32 Mbit)

  org $00802F ; @hook module=Core name=Reset_EnableFastROM kind=jsl target=FastRom_BootInit expected_m=8 expected_x=8 expected_exit_m=8 expected_exit_x=8 protected_size=5
    assert read4($00802F) == $008D81A9 && read1($008033) == $42, "Reset $4200 init at $00802F moved"
    JSL FastRom_BootInit|$800000
    NOP
    assert pc() == $008034

  org $688800 ; @manifest-org-bank=$68
  assert NmiArbiter_Bank68End <= $688800, "NmiArbiter Bank $68 overlapped $688800 allocation"
  FastRom_BootInit:
  {
    LDA.b #$01 : STA.l $00420D
    LDA.b #$81 : STA.l $004200
    RTL
  }
  assert pc() <= $688900, "FastRom_BootInit exceeded $688800..$6888FF"
  pullpc

  if !DISABLE_ITEMS == 0
    !ABYSS_GBC_ITEMS_FX_NMI_UPLOAD = 1
  endif
  !ABYSS_MINIBOSS_NMI_UPLOAD = 1
  if defined("GOLDSTAR_NMI_UPLOAD") || defined("WOLFOS_NMI_UPLOAD") || defined("D8BOSS_NMI_UPLOAD") || defined("ABYSS_MINIBOSS_NMI_UPLOAD") || defined("ABYSS_GBC_ITEMS_FX_NMI_UPLOAD") || defined("GLACIA_WITCHES_NMI_UPLOAD") || defined("RUNNING_MAN_NMI_UPLOAD") || defined("MINECART_4BPP_NMI_UPLOAD") || defined("CATS_CUCCOS_4BPP_NMI_UPLOAD") || defined("KING_DODONGO_NMI_UPLOAD") || defined("KYDROG_NMI_UPLOAD") || defined("D1BOSS_GFX_NMI_UPLOAD")
    pushpc
    org $008B25 ; @hook module=Core name=MidframeGuards_NmiDispatch kind=jml target=MidframeGuards_NmiDispatch
      assert read4($008B25) == $F00AF4AD && read1($008B29) == $26, "Expected LDA $0AF4 : BEQ $008B50 at $008B25"
      JML MidframeGuards_NmiDispatch|$800000
      NOP

    org $698000 ; @manifest-org-bank=$69
    MidframeGuards_Bank69Start:

    ; Entry from $008B25 inside NMI_DoUpdates:
    ;   M=8, X=16, DBR=$00, VMAIN=$80, DMA0=$1801, X=$0040.
    ; Keep DBR=$00 throughout so direct $21xx/$42xx/$43xx register accesses
    ; remain valid (Bank $69 does not mirror hardware I/O) and exit with exact
    ; $008B50 / $008B2A state ($4304=#$7E, X=#$0040, M=8, X=16).
    MidframeGuards_NmiDispatch:
    {
      if defined("KING_DODONGO_NMI_UPLOAD")
        LDA.l KD_QueueBytes : BEQ +
          JSL KD_FlushWake
        +
      endif
      if defined("GOLDSTAR_NMI_UPLOAD")
        LDA.l Goldstar_NmiPending : BNE .check_module
      endif
      if defined("WOLFOS_NMI_UPLOAD")
        LDA.l Wolfos_VramState : BMI .check_module
      endif
      if defined("D8BOSS_NMI_UPLOAD")
        LDA.l D8Boss_NmiState : BMI .check_module
      endif
      if defined("SLINGSHOT_NMI_UPLOAD")
        LDA.l Slingshot_NmiPending : BNE .check_module
      endif
      if defined("ABYSS_GBC_ITEMS_FX_NMI_UPLOAD")
        LDA.l AbyssGbc_ItemsFx_NmiPending : BMI .check_module
      endif
      if defined("ABYSS_MINIBOSS_NMI_UPLOAD")
        LDA.l AbyssBoss_NmiState : BMI .check_module
      endif
      if defined("GLACIA_WITCHES_NMI_UPLOAD")
        LDA.l GlaciaWitches_VramState : BMI .check_module
      endif
      if defined("WIND_TRIBE_NMI_UPLOAD")
        LDA.l WindTribe_VramState : BMI .check_module
      endif
      if defined("SKY_LOOMI_NMI_UPLOAD")
        LDA.l SkyLoomi_VramState : BMI .check_module
      endif
      if defined("RUNNING_MAN_NMI_UPLOAD")
        LDA.l RunningMan_VramState : BMI .check_module
      endif
      if defined("MINECART_4BPP_NMI_UPLOAD")
        LDA.l Minecart_VramState : BMI .check_module
      endif
      if defined("CATS_CUCCOS_4BPP_NMI_UPLOAD")
        LDA.l Cucco_VramState : BMI .check_module
        LDA.l Cat_VramState : BMI .check_module
      endif
      if defined("GROTTO_MANHANDLA_NMI")
        LDA.l GrottoManhandla_VramState : BMI .check_module
      endif
      if defined("KING_DODONGO_NMI_UPLOAD")
        LDA.l KingDodongo_VramState : BMI .check_module
      endif
      if defined("KYDROG_NMI_UPLOAD")
        LDA.l Kydrog4bpp_VramState : BMI .check_module
      endif
      if defined("STRETCH_MUSHROOM_NMI_UPLOAD")
        LDA.l StretchMushroom_VramState : BMI .check_module
      endif
      if defined("PUFFSTOOL_NMI_UPLOAD")
        LDA.l Puffstool_VramState : BMI .check_module
      endif
      if defined("D1BOSS_GFX_NMI_UPLOAD")
        LDA.l D1BossGfx_VramState : BMI .check_module
      endif
    .vanilla_continue
      LDA.w $0AF4 : BNE .bird
        JML $008B50
      .bird
        JML $008B2A

    .check_module
      LDA.b $10
      CMP.b #$07 : BEQ .module_ok
      CMP.b #$09 : BEQ .module_ok
      CMP.b #$0B : BNE .vanilla_continue
    .module_ok
      if defined("GOLDSTAR_NMI_UPLOAD")
        LDA.l Goldstar_NmiPending : BEQ .try_wolfos
          JSR Goldstar_NmiUpload
          BRL .done_custom_dma
      endif
    .try_wolfos
      if defined("WOLFOS_NMI_UPLOAD")
        LDA.l Wolfos_VramState : BPL .try_d8boss
          JSR Wolfos_NmiUpload
          BCC + : BRL .done_custom_dma : +
      endif
    .try_d8boss
      if defined("D8BOSS_NMI_UPLOAD")
        LDA.l D8Boss_NmiState : BPL .try_slingshot
          JSR D8Boss_NmiUpload
          BCC + : BRL .done_custom_dma : +
      endif
    .try_slingshot
      if defined("SLINGSHOT_NMI_UPLOAD")
        LDA.l Slingshot_NmiPending : BEQ .try_abyss_items_fx
          JSL Slingshot_NmiUpload|$800000
          BCC + : BRL .done_custom_dma : +
      endif
    .try_abyss_items_fx
      if defined("ABYSS_GBC_ITEMS_FX_NMI_UPLOAD")
        LDA.l AbyssGbc_ItemsFx_NmiPending : BPL .try_abyss_boss
          JSL AbyssGbc_ItemsFx_NmiUpload|$800000
          BCS .done_custom_dma
      endif
    .try_abyss_boss
      if defined("ABYSS_MINIBOSS_NMI_UPLOAD")
        LDA.l AbyssBoss_NmiState : BPL .try_glacia_witches
          JSL AbyssBoss_NmiUpload
          BCS .done_custom_dma
      endif
    .try_glacia_witches
      if defined("GLACIA_WITCHES_NMI_UPLOAD")
        LDA.l GlaciaWitches_VramState : BPL +
          JSL GlaciaWitches_NmiUpload|$800000
          BCS .done_custom_dma
        +
      endif
    .try_wind_tribe
      if defined("WIND_TRIBE_NMI_UPLOAD")
        LDA.l WindTribe_VramState : BPL +
          JSL WindTribe_NmiUpload|$800000
          BCS .done_custom_dma
        +
      endif
    .try_sky_loomi
      if defined("SKY_LOOMI_NMI_UPLOAD")
        LDA.l SkyLoomi_VramState : BPL +
          JSL SkyLoomi_NmiUpload|$800000
          BCS .done_custom_dma
        +
      endif
    .try_running_man
      if defined("RUNNING_MAN_NMI_UPLOAD")
        LDA.l RunningMan_VramState : BPL +
          JSL RunningMan_NmiUpload|$800000
          BCS .done_custom_dma
        +
      endif
    .try_manhandla
      if defined("GROTTO_MANHANDLA_NMI")
        LDA.l GrottoManhandla_VramState : BPL +
          JSL GrottoManhandla_NmiUpload|$800000
          BCS .done_custom_dma
        +
      endif
    .try_king_dodongo
      if defined("KING_DODONGO_NMI_UPLOAD")
        LDA.l KingDodongo_VramState : BPL +
          JSL KingDodongo_NmiUpload|$800000
          BCS .done_custom_dma
        +
      endif
    .try_kydrog
      if defined("KYDROG_NMI_UPLOAD")
        LDA.l Kydrog4bpp_VramState : BPL +
          JSL Kydrog4bpp_NmiUpload|$800000
          BCS .done_custom_dma
        +
      endif
    .try_stretch_mushroom
      if defined("STRETCH_MUSHROOM_NMI_UPLOAD")
        LDA.l StretchMushroom_VramState : BPL +
          JSL StretchMushroom_NmiUpload|$800000
          BCS .done_custom_dma
        +
      endif
    .try_puffstool
      if defined("PUFFSTOOL_NMI_UPLOAD")
        LDA.l Puffstool_VramState : BPL +
          JSL Puffstool_NmiUpload|$800000
          BCS .done_custom_dma
        +
      endif
      BRA .try_minecart
    .done_custom_dma
      if defined("NMI_CUSTOM_DMA_WRAM_DEFINED")
        LDA.b #$01 : STA.l Nmi_CustomDmaUsed
      endif
      SEP #$20
      REP #$10
      LDA.b #$7E : STA.w $4304
      LDX.w #$0040
      BRL .vanilla_continue
    .try_minecart
      if defined("MINECART_4BPP_NMI_UPLOAD")
        LDA.l Minecart_VramState : BPL +
          JSL Minecart_NmiUpload|$800000
          BCC +
            BRL .done_custom_dma
        +
      endif
    .try_cats_cuccos
      if defined("CATS_CUCCOS_4BPP_NMI_UPLOAD")
        LDA.l Cucco_VramState : BPL +
          JSL Cucco_NmiUpload|$800000
          BCC +
            BRL .done_custom_dma
        +
        LDA.l Cat_VramState : BPL +
          JSL Cat_NmiUpload|$800000
          BCC +
            BRL .done_custom_dma
        +
      endif
    .try_d1_boss_gfx
      if defined("D1BOSS_GFX_NMI_UPLOAD")
        LDA.l D1BossGfx_VramState : BPL +
          JSL D1BossGfx_NmiUpload|$800000
          BCC +
            BRL .done_custom_dma
        +
      endif
      BRL .vanilla_continue
    }

    if defined("GOLDSTAR_NMI_UPLOAD")
      Goldstar_NmiUpload:
      {
        LDA.b #$80 : STA.w $2115
        LDA.b #GFX_D680>>16 : STA.w $4304
        REP #$20
        LDA.w #$1801 : STA.w $4300
        LDA.w #$41E0 : STA.w $2116
        LDA.l Goldstar_HandleSrc : STA.w $4302
        LDA.w #$0020 : STA.w $4305
        SEP #$20
        LDA.b #$01 : STA.w $420B

        REP #$20
        LDA.w #$40E0 : STA.w $2116
        LDA.w #GFX_D680 : STA.w $4302
        LDA.w #$0020 : STA.w $4305
        SEP #$20
        LDA.b #$01 : STA.w $420B
        if defined("NMI_ARBITER_DEFINED")
          REP #$20 : LDA.w #64 : JSL NmiArbiter_ForceSpend|$800000 : SEP #$20
        endif

        LDA.b #$00 : STA.l Goldstar_NmiPending
        RTS
      }
    endif

    if defined("WOLFOS_NMI_UPLOAD")
      ; Stream ice_wolfos.4bpp (4,096 B) across 16 VBlanks (256 B/f -> VRAM $5800..$5FFF).
      ; Returns Carry set if DMA executed, Carry clear if area changed and aborted.
      Wolfos_NmiUpload:
      {
        LDA.b $1B : BNE .indoors_key
          LDA.l Wolfos_LastArea : CMP.b $8A : BNE .abort
          LDA.l Wolfos_LastInd  : BNE .abort
          BRA .key_ok
        .indoors_key
          LDA.l Wolfos_LastArea : CMP.b $A0 : BNE .abort
          LDA.b $A1 : AND.b #$01 : ORA.b #$80
          CMP.l Wolfos_LastInd : BNE .abort
        .key_ok

        REP #$20
        LDA.l Wolfos_VramState : AND.w #$000F
        XBA
        PHA
        CLC : ADC.w #Wolfos_Art4bpp : STA.w $4302
        PLA : LSR : CLC : ADC.w #$5800 : STA.w $2116
        LDA.w #$1801 : STA.w $4300
        LDA.w #$0100 : STA.w $4305
        SEP #$20
        LDA.b #$80 : STA.w $2115
        LDA.b #Wolfos_Art4bpp>>16 : STA.w $4304
        LDA.b #$01 : STA.w $420B
        if defined("NMI_ARBITER_DEFINED")
          REP #$20 : LDA.w #256 : JSL NmiArbiter_ForceSpend|$800000 : SEP #$20
        endif

        LDA.l Wolfos_VramState : INC A
        CMP.b #$90 : BCC .more
          LDA.b #$01
        .more
        STA.l Wolfos_VramState
        SEC
        RTS

      .abort
        LDA.b #$00 : STA.l Wolfos_VramState
        CLC
        RTS
      }
    endif

    if defined("D8BOSS_NMI_UPLOAD")
      ; Stream Break2 ($80..$93: 20x256B -> $5600..$5FFF) or Death ($C0..$C8:
      ; 8x256B+160B -> $5000..$544F). Returns Carry set on DMA, clear on room abort.
      D8Boss_NmiUpload:
      {
        LDA.b $1B : BEQ .abort
        LDA.b $A0 : CMP.b #$96 : BNE .abort
        LDA.b $A1 : BEQ .in_room
      .abort
        LDA.b #$00 : STA.l D8Boss_NmiState
        CLC
        RTS

      .in_room
        LDA.l D8Boss_NmiState : BIT.b #$40 : BNE .death

        ; Break2 + Stage 3 (5,120 B = 20 x 256 B)
        REP #$20
        AND.w #$001F
        XBA
        PHA
        CLC : ADC.w #D8Boss_Break2Gfx : STA.w $4302
        PLA : LSR : CLC : ADC.w #$5600 : STA.w $2116
        LDA.w #$1801 : STA.w $4300
        LDA.w #$0100 : STA.w $4305
        SEP #$20
        LDA.b #$80 : STA.w $2115
        LDA.b #D8Boss_Break2Gfx>>16 : STA.w $4304
        LDA.b #$01 : STA.w $420B
        if defined("NMI_ARBITER_DEFINED")
          REP #$20 : LDA.w #256 : JSL NmiArbiter_ForceSpend|$800000 : SEP #$20
        endif

        LDA.l D8Boss_NmiState : INC A
        CMP.b #$94 : BCC .stage3_more
          LDA.b #$01
        .stage3_more
        STA.l D8Boss_NmiState
        SEC
        RTS

      .death
        ; Death sequence (2,208 B = 8 x 256 B + 160 B -> $5000..$544F)
        REP #$20
        AND.w #$000F
        PHA
        XBA
        PHA
        CLC : ADC.w #D8Boss_DeathGfx : STA.w $4302
        PLA : LSR : CLC : ADC.w #$5000 : STA.w $2116
        LDA.w #$1801 : STA.w $4300
        PLA : CMP.w #$0008 : BCC .full_death_chunk
          LDA.w #$00A0 : BRA .set_death_size
        .full_death_chunk
          LDA.w #$0100
        .set_death_size
        STA.w $4305
        if defined("NMI_ARBITER_DEFINED")
          PHA
        endif
        SEP #$20
        LDA.b #$80 : STA.w $2115
        LDA.b #D8Boss_DeathGfx>>16 : STA.w $4304
        LDA.b #$01 : STA.w $420B
        if defined("NMI_ARBITER_DEFINED")
          REP #$20 : PLA : JSL NmiArbiter_ForceSpend|$800000 : SEP #$20
        endif

        LDA.l D8Boss_NmiState : INC A
        CMP.b #$C9 : BCC .death_more
          LDA.b #$02
        .death_more
        STA.l D8Boss_NmiState
        SEC
        RTS


      }
    endif

    MidframeGuards_Bank69End:
    assert pc() <= $69C000, "MidframeGuards Bank $69 NMI streamer overlapped ColorSub LUT ($69C000)"
    pullpc
  endif

  print ""
  print "Finished applying patches"
}
namespace off

; ZSCustomOverworld operates outside Oracle namespace (global scope)
if !DISABLE_OVERWORLD == 0
  incsrc    "Overworld/ZSCustomOverworld.asm"
  %log_end("ZSCustomOverworld.asm", !LOG_OVERWORLD)
  ; QUEUE152: Ranch exit $2E landing beside DefaultNpc (vG XY).
  incsrc "Overworld/ranch_exit_2e_landing.asm"
else
  print "*** ZSCustomOverworld DISABLED ***"
endif

; OOSX v1 Stage A data tables & runtime hooks ($6D:8000..$6D:9FFF, 0 B Bank $2B delta).
namespace Oracle
  incsrc "Core/oosx_expansion.asm"
namespace off

; Relocated graphics sheet pointer table (copies the base ROM rows).
incsrc "Core/gfx_sheet_table.asm"
incsrc "Core/link_sheet_patch.asm"

; OOST v1 dedicated World-1 (Eon Abyss) Tile16 bank header & hooks ($0F:FF10, Banks $64/$67, code $6A:F000).
if !DISABLE_OVERWORLD == 0
  incsrc "Overworld/abyss_tile16_bank.asm"
endif

; Source-owned compressed sheets patch their streams and rows of the table above.
incsrc "Core/Generated/source_sprite_sheets/sheet_overrides.asm"
if !DISABLE_MENU == 0
  incsrc "Core/Generated/menu_icons/menu_icon_overrides.asm"
endif
if !DISABLE_DUNGEON == 0
  incsrc "Core/Generated/dungeon_bg_sheets/bg_sheet_overrides.asm"
endif
  if !WALLSEL_GFX == 1
    incsrc "Dungeons/wall_profile_gfx.asm"
  endif
if !DISABLE_ITEMS == 0
  namespace Oracle
    incsrc "Items/abyss_gbc_items_fx.asm"
  namespace off
endif

; Readers are emitted after the current source callers and graphics overrides.
if !SPECIAL_OVERWORLD_NATIVE == 1
  assert !DISABLE_OVERWORLD == 0, "Native special overworld requires the overworld module"
  incsrc "Overworld/lyra_native_loaders.asm"
  incsrc "Overworld/special_overworld_resident.asm"
  incsrc "Overworld/special_overworld_graphics.asm"
  incsrc "Overworld/special_overworld_palette.asm"
  if read2($28F008) == $0004 || read2($28F008) == $0005
    assert defined("SPECIAL_OVERWORLD_NATIVE_COMPILED"), "Run build_rom.sh to compile saved native resources"
    assert !SPECIAL_OVERWORLD_NATIVE_COMPILED == 1
  endif
  if !SPECIAL_OVERWORLD_NATIVE_COMPILED == 1
    incsrc ".cache/special_overworld_native_data.asm"
  endif
endif

; FastROM Overworld_GetTileTypeAtLocation ($00882E) in Bank $68 ($E8) for hot callers.
; Leaves $00882E bytes intact for tests/hooks; skips Semantic/Sky JSLs on < $80 and indoors.
if !DISABLE_OVERWORLD == 0
  pushpc
  assert Oracle_TimeSystem_Bank68LutEnd <= $688D60, "TimeSystem Bank $68 overran $688D60"
  org $688D60 ; @manifest-org-bank=$68
  Overworld_GetTileTypeAtLocation_Fast:
  {
    REP #$30
    LDA.b $00 : SEC : SBC.l $7E0708 : AND.l $7E070A
    ASL #3 : STA.b $06
    LDA.b $02 : SEC : SBC.l $7E070C : AND.l $7E070E
    ORA.b $06 : TAX
    LDA.l $7E2000, X : ASL #2 : STA.b $06
    LDA.b $00 : AND.w #$0008 : LSR #2 : TSB.b $06
    LDA.b $02 : AND.w #$0001 : ORA.b $06 : ASL : TAX

    ; Fast lower-world (< $80) & indoor ($1B != 0) paths skip Lyra_SemanticCollisionWord & SkyTileType.
    LDA.l $7E008A : AND.w #$00C0 : BEQ .world0_map16
    EOR.w #$0040 : BNE .upper_map16
    ; $40..$7F: Eon Abyss (OOST World 1 when $1B == 0 and WORLD1_ACTIVE)
    LDA.l $7E001B : AND.w #$00FF : BNE .world0_map16
    LDA.l (!OOST_META_ADDR+$06)|$800000 : AND.w #!OOST_FLAG_WORLD1_ACTIVE : BEQ .world0_map16
    TXA : AND.w #$4000 : BNE .w1_hi
    LDA.l !OOST_WORLD1_LO_FAST, X
    BRA .got_lower_word
  .w1_hi
    LDA.l !OOST_WORLD1_HI_BASE_FAST, X
    BRA .got_lower_word
  .upper_map16
    ; $C0..$FF cannot be Sky ($84-$8F), Seashore ($90), Currents ($90-$BF), or Swamp ($2E/$2F/$A8/$A9).
    EOR.w #$00C0 : BNE .world0_upper
    ; $80..$BF indoors ($1B != 0) uses World 0 Map16 and vanilla $8E9459 directly.
    LDA.l $7E001B : AND.w #$00FF : BNE .world0_map16
    if !SPECIAL_OVERWORLD_NATIVE == 1
      if !SPECIAL_OVERWORLD_RESIDENT_ENABLED == 1
        if !SPECIAL_OVERWORLD_SEMANTIC_ENABLED == 1
          JSL Lyra_SemanticCollisionWord|$800000
        else
          LDA.l !OOST_WORLD0_MAP16_FAST, X
        endif
      else
        LDA.l !OOST_WORLD0_MAP16_FAST, X
      endif
    else
      LDA.l !OOST_WORLD0_MAP16_FAST, X
    endif
    STA.b $06 : AND.w #$01FF : TAX
    if !ENABLE_SKY_OVERWORLD_ROUTE == 1
      JSL Oracle_SkyTileType|$800000
    else
      if !SPECIAL_OVERWORLD_SOURCE_ATTRIBUTES_ENABLED == 1
        JSL Oracle_SkyTileType|$800000
      else
        LDA.l $8E9459, X
      endif
    endif
    BRA .have_tt
  .world0_upper
    LDA.l !OOST_WORLD0_MAP16_FAST, X
    STA.b $06 : AND.w #$01FF : TAX
    BRA .fast_vanilla_tt
  .world0_map16
    LDA.l !OOST_WORLD0_MAP16_FAST, X
  .got_lower_word
    STA.b $06 : AND.w #$01FF : TAX
    CPX.w #$0153 : BEQ .maybe_swamp_bog
  .fast_vanilla_tt
    LDA.l $8E9459, X
  .have_tt
    SEP #$30
    CMP.b #$10 : BCC .exit
    CMP.b #$1C : BCS .exit
    PHA : LDA.b $07 : AND.b #$40
    ASL : ROL : ROL : ORA $01, S
    PLX : AND.b #$FF
  .exit
    RTL
  .maybe_swamp_bog
    LDA.l $7E001B : AND.w #$00FF : BNE .fast_vanilla_tt
    LDA.l $7E008A : AND.w #$00FE : CMP.w #$002E : BNE .fast_vanilla_tt
    LDA.w #$0008
    BRA .have_tt
  }
  Link_LookupTileType_Fast:
  {
    JSL Overworld_GetTileTypeAtLocation_Fast|$800000
    CMP.b #$02 : BEQ .filter
    CMP.b #$1A : BEQ .filter
    CMP.b #$1B : BNE .done
  .filter
    JML Oracle_DekuHover_FilterWaterEdge|$800000
  .done
    RTL
  }
  Overworld_GetTileTypeAtLocation_Fast_End:
  print "Bank68 GetTileTypeFast End:       ", pc, " (used ", dec(Overworld_GetTileTypeAtLocation_Fast_End-Overworld_GetTileTypeAtLocation_Fast), " B, free ", dec($689000-Overworld_GetTileTypeAtLocation_Fast_End), " B before $689000)"
  assert pc() <= $689000, "Overworld_GetTileTypeAtLocation_Fast overlapped Slingshot ($689000)"

  assert read4($07DC2A) == $00882E22, "Link Overworld_GetTileTypeAtLocation call moved"
  org $07DC2A ; @hook module=Overworld name=Link_LookupTileType_Fast kind=jsl target=Link_LookupTileType_Fast
    JSL Link_LookupTileType_Fast|$800000
  assert pc() == $07DC2E

  assert read4($06E8CA) == $00882E22, "Sprite Overworld_GetTileTypeAtLocation call moved"
  org $06E8CA ; @hook module=Overworld name=Sprite_LookupTileType_Fast kind=jsl target=Overworld_GetTileTypeAtLocation_Fast
    JSL Overworld_GetTileTypeAtLocation_Fast|$800000
  assert pc() == $06E8CE

  assert read4($088A4F) == $00882E22, "Ancilla8A Overworld_GetTileTypeAtLocation call moved"
  org $088A4F ; @hook module=Overworld name=Ancilla8A_LookupTileType_Fast kind=jsl target=Overworld_GetTileTypeAtLocation_Fast
    JSL Overworld_GetTileTypeAtLocation_Fast|$800000
  assert pc() == $088A53

  assert read4($088C91) == $00882E22, "Ancilla8C Overworld_GetTileTypeAtLocation call moved"
  org $088C91 ; @hook module=Overworld name=Ancilla8C_LookupTileType_Fast kind=jsl target=Overworld_GetTileTypeAtLocation_Fast
    JSL Overworld_GetTileTypeAtLocation_Fast|$800000
  assert pc() == $088C95
  pullpc
endif

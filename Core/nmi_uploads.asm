if defined("GOLDSTAR_NMI_UPLOAD") || defined("WOLFOS_NMI_UPLOAD") || defined("D8BOSS_NMI_UPLOAD") || defined("ABYSS_MINIBOSS_NMI_UPLOAD") || defined("ABYSS_GBC_ITEMS_FX_NMI_UPLOAD") || defined("GLACIA_WITCHES_NMI_UPLOAD") || defined("RUNNING_MAN_NMI_UPLOAD") || defined("MINECART_4BPP_NMI_UPLOAD") || defined("CATS_CUCCOS_4BPP_NMI_UPLOAD") || defined("KING_DODONGO_NMI_UPLOAD") || defined("KYDROG_NMI_UPLOAD") || defined("D1BOSS_GFX_NMI_UPLOAD") || defined("D4_ROOM37_SPIKES_NMI") || defined("GBC_DUNGEON_MECH_NMI_UPLOAD") || defined("GANONDORF_NMI_UPLOAD") || defined("FROG_CHOIR_NMI_UPLOAD")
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

    ; Title/FileSelect/Copy/Erase/NameEntry ($10 = 1..4): none of these
    ; screens ever raise the custom-sprite NMI-upload flags this dispatcher
    ; checks (goldstar/wolfos/d8boss/.../king dodongo/kydrog/etc. all stay
    ; clear here -- those are gameplay-only sprites). The measured 14,730-
    ; clock gap between the last Link DMA and the sprite transfer on this
    ; screen range is almost entirely these per-frame guard checks and the
    ; vanilla HUD_NMIUpload_Dispatch call they fall through to at $008B67
    ; (only ~1,540 clocks of that gap is real transfer work). Jump straight
    ; past both on this range; Link's picture still uploads every frame via
    ; the separate NmiArbiter_BeginVBlank Link-DMA path, which this does not
    ; touch. $10=0 (Title) and $10=5 (load/gameplay) are excluded: DEC A then
    ; CMP #$04/BCS takes the branch for A-1 >= 4 unsigned ($10=0 -> A=$FF,
    ; $10>=5 -> A>=4), i.e. the jump fires only for $10 in 1..4.
    LDA.b $10 : DEC A : CMP.b #$04 : BCS +
      JML $808B67
    +

    if defined("GOLDSTAR_NMI_UPLOAD")
      LDA.l Goldstar_NmiPending : BEQ + : BRL .check_module : +
    endif
    if defined("WOLFOS_NMI_UPLOAD")
      LDA.l Wolfos_VramState : BPL + : BRL .check_module : +
    endif
    if defined("D8BOSS_NMI_UPLOAD")
      LDA.l D8Boss_NmiState : BPL + : BRL .check_module : +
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
    if defined("FROG_CHOIR_NMI_UPLOAD")
      LDA.l FrogChoir_VramState : BMI .check_module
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
    if defined("BLADE_BROTHERS_NMI")
      LDA.l Blade_Pending : BNE .check_module
    endif
    if defined("GBC_DUNGEON_MECH_NMI_UPLOAD")
      LDA.l GbcMech_NmiPending : BMI .check_module
    endif
    if defined("GANONDORF_NMI_UPLOAD")
      LDA.l BossReinject : BMI .check_module
    endif
  .vanilla_continue
    BRL .vanilla_tail

  .check_module
    LDA.b $10
    CMP.b #$07 : BEQ .module_ok
    CMP.b #$09 : BEQ .module_ok
    if defined("BLADE_BROTHERS_NMI") || defined("CATS_CUCCOS_4BPP_NMI_UPLOAD")
      ; Spotlight open ($10=$10) after leaving a building, or room/area load ($06/$08):
      ; let Blade first-load and Cucco/Cat 4BPP stream finish BEFORE control/fade-in completes.
      CMP.b #$10 : BEQ .preload_ok
      CMP.b #$06 : BEQ .preload_cats_cuccos
      CMP.b #$08 : BEQ .preload_cats_cuccos
      BRA .chk_mod_0b
    .preload_ok
      if defined("BLADE_BROTHERS_NMI")
        LDA.l Blade_Pending : BEQ .preload_cats_cuccos
          JSL Blade_SwiftTimingUpload|$800000
          BCC .preload_cats_cuccos
          BRL .done_custom_dma
      endif
    .preload_cats_cuccos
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
      BRL .vanilla_continue
    .chk_mod_0b
    endif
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
        BCC + : BRL .done_custom_dma : +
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
if defined("CASTLE_DARKNUT_LAYOUT")
        JSL CastleFull_OrWindTribe_Nmi|$800000
else
        JSL WindTribe_NmiUpload|$800000
endif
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
    if defined("BLADE_BROTHERS_NMI")
      LDA.l Blade_Pending : BEQ +
        JSL Blade_SwiftTimingUpload|$800000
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
  .try_gbc_mech_bridge
    if defined("GBC_DUNGEON_MECH_NMI_UPLOAD")
      LDA.l GbcMech_NmiPending : BPL +
        JSL GbcMech_BridgeNmiUpload|$800000
        BCC +
          BRL .done_custom_dma
      +
    endif
  .try_ganondorf
    if defined("GANONDORF_NMI_UPLOAD")
      LDA.l BossReinject : BPL +
        JSL Ganondorf_NmiUpload|$800000
        BCC +
          BRL .done_custom_dma
      +
    endif
  .try_frog_choir
    if defined("FROG_CHOIR_NMI_UPLOAD")
      LDA.l FrogChoir_VramState : BPL +
        JSL FrogChoir_NmiUpload|$800000
        BCC +
          BRL .done_custom_dma
      +
    endif
  .vanilla_tail
    if defined("D4_ROOM37_SPIKES_NMI")
      LDA.b $1B : BEQ +
      LDA.b $A1 : BNE +
      LDA.b $A0 : CMP.b #$37 : BNE +
      if defined("NMI_CUSTOM_DMA_WRAM_DEFINED")
        LDA.l Nmi_CustomDmaUsed : BNE +
      endif
        JSL D4Room37_SpikeNmiUpload|$800000
      +
    endif
    LDA.w $0AF4 : BNE .bird
      JML $008B50
    .bird
      JML $008B2A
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
        LDA.l Wolfos_LastArea : CMP.b $8A : BEQ + : BRL .abort : +
        LDA.l Wolfos_LastInd  : BEQ + : BRL .abort : +
        BRA .key_ok
      .indoors_key
        LDA.l Wolfos_LastArea : CMP.b $A0 : BEQ + : BRL .abort : +
        LDA.b $A1 : AND.b #$01 : ORA.b #$80
        CMP.l Wolfos_LastInd : BEQ + : BRL .abort : +
      .key_ok
      if defined("NMI_ARBITER_DEFINED")
        REP #$20 : LDA.w #256 : JSL NmiArbiter_TrySpend|$800000 : SEP #$20
        BCC +
          CLC : RTS
        +
      endif

      ; Each stage runs the Wolfos_StageSegs entries tagged with its stage number,
      ; found via Wolfos_StageIdx (no table scan). Every stage moves exactly 256 B in
      ; one to three DMAs (stages 12/14 skip the crystal-switch tiles $E4/$E5/$F4/$F5
      ; and add the 64 B copies to $8C../$9C..; see wolfos.asm). X=16 on entry.
      PHX
      REP #$20
      LDA.l Wolfos_VramState : AND.w #$000F : PHA   ; stage on stack (1,S)
      ASL : TAX
      LDA.l Wolfos_StageIdx, X : TAX
      LDA.w #$1801 : STA.w $4300
      SEP #$20
      LDA.b #$80 : STA.w $2115
      LDA.b #Wolfos_Art4bpp>>16 : STA.w $4304
    .seg_loop
      REP #$20
      LDA.l Wolfos_StageSegs, X : CMP $01,S : BNE .seg_done
        LDA.l Wolfos_StageSegs+2, X : STA.w $4302
        LDA.l Wolfos_StageSegs+4, X : STA.w $2116
        LDA.l Wolfos_StageSegs+6, X : STA.w $4305
        SEP #$20
        LDA.b #$01 : STA.w $420B
        REP #$20
        TXA : CLC : ADC.w #$0008 : TAX
        BRA .seg_loop
    .seg_done
      PLA                                             ; M=16 here (pops the stage word)
      SEP #$20
      PLX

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
      if defined("NMI_ARBITER_DEFINED")
        REP #$20 : LDA.w #256 : JSL NmiArbiter_TrySpend|$800000 : SEP #$20
        BCC +
          CLC : RTS
        +
      endif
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
      SEP #$20
      LDA.b #$80 : STA.w $2115
      LDA.b #D8Boss_DeathGfx>>16 : STA.w $4304
      LDA.b #$01 : STA.w $420B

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

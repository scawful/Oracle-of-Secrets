; ---------------------[ Time system ]---------------------

; Sprite_Main.dont_reset_drag
; Executes every frame to update the clock.
; Stack contract: HUD_ClockDisplay uses PHP/PLP only; RunClock and DrawClockToHud
; must not perform unbalanced PHA/PLA/PHX/PLX/PHY/PLY so that PLP restores the same P.
org $068361 ; @hook module=Overworld
  JSL HUD_ClockDisplay|$800000
pullpc
HUD_ClockDisplay:
{
  PHP ; Preserve caller M/X flags
  JSR RunClock
    JSL KydrogLanding_Tick ; Abyss landing pan (Sprites/Bosses/kydrog.asm)
  JSL SongTintTick|$800000 ; After RunClock: repaints over an hourly palette refresh
    JSL DreamWisdom_HUDHidden|$800000 : BCS .no_clock ; Wisdom scene: HUD blank
  JSR DrawClockToHud
    .no_clock
  ; Vanilla calls Garnish_ExecuteUpperSlots_long from Sprite_Main with 8-bit
  ; A/X/Y (LDX.b #$1D / CPX.b #$0E). With 16-bit X the upper slots ($0F-$1D)
  ; never ran: thrown pot/bush debris (garnish $16) froze invisibly (2026-09-26).
  SEP #$30
    JSL RichardQuest_Tick|$800000 ; Overworld/richard_quest.asm
  if !DISABLE_SPRITES == 0
    JSL WaywardTravel_Tick|$800000 ; Sprites/NPCs/wayward_villager.asm (Bank $34)
    JSL CuccoRoundup_Tick ; Sprites/NPCs/ranch_cucco_roundup.asm (Bank $6B)
  endif
  JSL $09B06E ; Restore Garnish_ExecuteUpperSlots_long
  PLP
  RTL
}

; Zarby Intro and Credits fix
pushpc
org $0CC265 ; Intro_FadeLogoIn ; @hook module=Overworld
  JSL LogoFadeInSetClock|$800000
pullpc
LogoFadeInSetClock:
{
  if !SPECIAL_OVERWORLD_PALETTE_ENABLED == 1
  JSL Oracle_SpecialOverworldPaletteReset
  endif
  LDA.b #$00 : STA.l SpecialOverworld_VortexWorld
  JSL $00ED7C ; IntroLogoPaletteFadeIn
  LDA.b #$08 : STA.l TimeState.Hours ; Set the time to 6:00am
  LDA.b #$3F : STA.l TimeState.Speed ; Set the time speed
  LDA.b #$01 : STA.l TimeState.GfxDirty
  RTL
}

pushpc
org $0CCA59 ; @hook module=Overworld
  JSL ResetClockTriforceRoom|$800000
pullpc
ResetClockTriforceRoom:
{
  if !SPECIAL_OVERWORLD_PALETTE_ENABLED == 1
  JSL Oracle_SpecialOverworldPaletteReset
  endif
  LDA.b #$00 : STA.l SpecialOverworld_VortexWorld
  JSL $00E384 ; LoadCommonSprites_long
  LDA.b #$00 : STA.l TimeState.Hours ; low hours for palette?
  LDA.b #$00 : STA.l TimeState.Minutes ; high hours for palette?
  LDA.b #$01 : STA.l TimeState.GfxDirty
  RTL
}

DrawClockToHudLong:
{
  JSR DrawClockToHud
  RTL
}

; Format TimeState.Hours (0..23) and TimeState.Minutes (0..59) into the
; 6-tile bottom-center BG3 row-26 clock buffer HudClockBuffer ($7EC858..$7EC863,
; VRAM $634D cols 13-18) using 12-hour time with leading-zero suppression and
; Majora's Mask-style Sun (06:00..17:59, Pal 5 gold $3415) / Moon (18:00..05:59,
; Pal 3 cool blue/silver $2C15) icon on CHR tile $015.
; Sets $16 = 1 only when the displayed time actually changes during active
; gameplay ($10 in {$07, $09, $0B}); skips $16 on menu/dialogue/map ($0E) and
; marks HudClockLastMinutes = $FF so the first frame back in gameplay syncs.
; Contract: preserves caller P, X, Y and DBR; A clobbered.
DrawClockToHud:
{
  PHP
  REP #$10 : PHX : PHY
  SEP #$30

  ; Fast-path: skip rebuild + $16 upload when Hours/Minutes are unchanged
  ; and the colon sentinel ($24AB at +6) confirms HudClockBuffer is valid.
  LDA.l HudClockBuffer+6 : CMP.b #$AB : BNE .rebuild
  LDA.l HudClockBuffer+7 : CMP.b #$24 : BNE .rebuild
  LDA.l TimeState.Hours : CMP.l HudClockLastHours : BNE .rebuild
  LDA.l TimeState.Minutes : CMP.l HudClockLastMinutes : BNE .rebuild
    JMP .done

  .rebuild
  LDA.l TimeState.Hours
  STA.l HudClockLastHours
  CMP.b #$18 : BCC .hours_ok
    LDA.b #$00
  .hours_ok

  ; Day (06..17) -> Sun ($34 = Pal 5 gold), Night (00..05, 18..23) -> Moon ($2C = Pal 3 blue/silver).
  ; Matches CheckIfNight ($06 <= Hours < $12).
  LDY.b #$2C
  CMP.b #$06 : BCC .icon_pal_ready
  CMP.b #$12 : BCS .icon_pal_ready
    LDY.b #$34
  .icon_pal_ready

  ; Convert 24-hour (0..23) -> 12-hour (1..12): 0->12, 1..12->1..12, 13..23->1..11.
  CMP.b #$00 : BNE .not_midnight
    LDA.b #$0C
    BRA .hour12_ready
  .not_midnight
  CMP.b #$0D : BCC .hour12_ready
    SEC : SBC.b #$0C
  .hour12_ready

  ; Format hour digits + icon without leading zero on single-digit hours (1..9).
  CMP.b #$0A : BCC .single_digit_hour
    ; Two-digit hour (10..12): cols 13-15 = [Icon][1][0..2]
    SEC : SBC.b #$0A
    ORA.b #$90 : STA.l HudClockBuffer+4
    LDA.b #$24 : STA.l HudClockBuffer+5
    LDA.b #$91 : STA.l HudClockBuffer+2
    LDA.b #$24 : STA.l HudClockBuffer+3
    LDA.b #$15 : STA.l HudClockBuffer+0
    TYA        : STA.l HudClockBuffer+1
    BRA .draw_colon_and_mins

  .single_digit_hour
    ; Single-digit hour (1..9): cols 13-15 = [blank $207F][Icon][1..9]
    ORA.b #$90 : STA.l HudClockBuffer+4
    LDA.b #$24 : STA.l HudClockBuffer+5
    LDA.b #$15 : STA.l HudClockBuffer+2
    TYA        : STA.l HudClockBuffer+3
    LDA.b #$7F : STA.l HudClockBuffer+0
    LDA.b #$20 : STA.l HudClockBuffer+1

  .draw_colon_and_mins
  ; Col 16 (+6): white HUD colon ':' ($24AB)
  LDA.b #$AB : STA.l HudClockBuffer+6
  LDA.b #$24 : STA.l HudClockBuffer+7

  ; Minutes (0..59) -> always two digits (e.g. :05, :34) at cols 17-18
  LDA.l TimeState.Minutes
  STA.l HudClockLastMinutes
  CMP.b #$3C : BCC .mins_ok
    LDA.b #$00
  .mins_ok

  LDX.b #$00
  .div10
    CMP.b #$0A : BCC .mins_split
    SEC : SBC.b #$0A
    INX
    BRA .div10
  .mins_split
  ORA.b #$90 : STA.l HudClockBuffer+$0A
  LDA.b #$24 : STA.l HudClockBuffer+$0B
  TXA : ORA.b #$90 : STA.l HudClockBuffer+8
  LDA.b #$24 : STA.l HudClockBuffer+9

  ; Trigger NMI HUD upload only in active gameplay ($07/$09/$0B).
  ; Outside gameplay (menu/dialogue/map $0E, transitions), defer VRAM upload
  ; by invalidating HudClockLastMinutes so the first gameplay frame syncs.
  LDA.b $10
  CMP.b #$07 : BEQ .upload
  CMP.b #$09 : BEQ .upload
  CMP.b #$0B : BEQ .upload
    LDA.b #$FF : STA.l HudClockLastMinutes
    BRA .done
  .upload
if defined("NMI_ARBITER_DEFINED")
  JSL HUD_RequestClockOnly_Long|$800000
else
  LDA.b #$01 : STA.b $16
endif

  .done
  REP #$10 : PLY : PLX
  PLP
  RTS
}

; ---------------------------------------------------------
; NMI: after the HUD rows 0-4 DMA, stream bottom row 26 from contiguous WRAM
; (HudCornerBuffer rupees cols 2-6 + keys cols 28-29 + HudClockBuffer 12h clock
; cols 13-18) and upload 2bpp HUD CHR tiles $014 (item-box strip) + $015
; (Sun during 06:00..17:59 or Moon during 18:00..05:59) in one 32-byte DMA.
; Hidden HUD ($7EC73A == #$7F: Opening_HideHUD, Dream Wisdom): stream 26 bytes
; of $207F blank cells from $7EC700 to all three bottom segments and skip CHR.
; In: from $008B82, A 8-bit, X/Y 16-bit, DBR $00, DMA0 mode $01 -> $2118,
; VMAIN $80. Out: A = $01; X/Y clobbered (the NMI reloads them).
HUD_NMIUpload:
{
  LDA.b #$01 : STA.w $420B                      ; replaced: HUD rows 0-4

  ; Dialogue / sign / menu ($10 == #$0E) or MirrorWarp / full-screen NMI
  ; ($10 == #$15 or $17 >= #$0C): skip extra BG3 row-26 & CHR DMAs so
  ; VBlank stays clear during BG3 text streaming and MirrorWarp uploads.
  LDA.b $10 : CMP.b #$0E : BEQ .skip_extra
              CMP.b #$15 : BEQ .skip_extra
  LDA.b $17 : CMP.b #$0C : BCC .not_overlay
  .skip_extra
    LDA.b #$00 : STA.l HudChrCache
if defined("TRADING_QUEST_CHR_CACHE_DEFINED")
    STA.l HudTradeChrCache
endif
if defined("FORM_HUD_CHR_CACHE_DEFINED")
    STA.l HudActionChrCache
endif
if defined("ENABLE_HORSE_FORM")
if !ENABLE_HORSE_FORM == 1
    LDA.l Horse_HudState : BPL .overlay_ret
      LDA.b #$8F : STA.l Horse_HudState         ; force frame-1 repaint when dialogue/menu closes
  .overlay_ret
endif
endif
if defined("HUD_DIRTY_WRAM_DEFINED")
    LDA.b $10 : STA.l HudNmiLastMode
    LDA.b $11 : STA.l HudNmiLastSub
    LDA.l $7EC73A : STA.l HudNmiLastHide
    LDA.b #$00 : STA.l HudBufferDirty
endif
    LDA.b #$01 : RTL

  .not_overlay
  ; Invalidate static CHR cache on module change ($10) or submodule transition ($11 != 0).
  LDA.b $10 : CMP.l HudChrContext : BNE .invalidate_chr
  LDA.b $11 : BEQ .chr_ctx_ok
  .invalidate_chr
    LDA.b #$00 : STA.l HudChrCache
if defined("TRADING_QUEST_CHR_CACHE_DEFINED")
    STA.l HudTradeChrCache
endif
if defined("FORM_HUD_CHR_CACHE_DEFINED")
    STA.l HudActionChrCache
endif
    LDA.b $10 : STA.l HudChrContext
  .chr_ctx_ok

  assert HudClockBuffer == HudCornerBufferEnd
  LDX.w #HudCornerBuffer&$FFFF
  LDA.l $7EC73A : CMP.b #$7F : BNE .shown
    LDA.b #$00 : STA.l HudChrCache              ; hidden HUD: force CHR re-upload on unhide
if defined("TRADING_QUEST_CHR_CACHE_DEFINED")
    STA.l HudTradeChrCache
endif
if defined("FORM_HUD_CHR_CACHE_DEFINED")
    STA.l HudActionChrCache
endif
    LDX.w #$C700                                ; hidden HUD: blank cells
  .shown
  STX.w $4302
  LDA.b #$7E : STA.w $4304
  LDY.w #$6342 : STY.w $2116                    ; BG3 row 26, cols 2-6 (rupees)
  LDY.w #$000A : STY.w $4305
  LDA.b #$01 : STA.w $420B
  LDY.w #$635C : STY.w $2116                    ; BG3 row 26, cols 28-29 (keys)
  LDY.w #$0004 : STY.w $4305                    ; continues at HudCornerBuffer+$0A
  STA.w $420B
  LDY.w #$634D : STY.w $2116                    ; BG3 row 26, cols 13-18 (clock)
  LDY.w #$000C : STY.w $4305                    ; continues at HudClockBuffer ($7EC858)
  STA.w $420B

  CPX.w #$C700 : BNE +
    BRL .maybe_carrots_hidden
  +
    ; Dirty-flagged 32B Sun/Moon CHR upload ($70A0): skips DMA on steady HUD ticks.
    LDY.w #HUD_StripAndMoonTiles&$FFFF          ; default: night (Moon, tag 2)
    LDX.w #$0002
    LDA.l TimeState.Hours
    CMP.b #$06 : BCC .check_icon_cache
    CMP.b #$12 : BCS .check_icon_cache
      LDY.w #HUD_StripAndSunTiles&$FFFF         ; day 06:00..17:59 (Sun, tag 1)
      LDX.w #$0001
    .check_icon_cache
    TXA
    EOR.l HudChrCache : AND.b #$03 : BEQ .icon_chr_ok
      LDA.l HudChrCache : AND.b #$FC : STA.l HudChrCache
      TXA : ORA.l HudChrCache : STA.l HudChrCache
      LDX.w #$70A0 : STX.w $2116                ; HUD CHR tiles $014-$015
      STY.w $4302
      LDA.b #HUD_StripAndSunTiles>>16 : STA.w $4304
      LDY.w #$0020 : STY.w $4305                ; 32 bytes ($014 strip + $015 icon)
      LDA.b #$01 : STA.w $420B
if defined("NMI_ARBITER_DEFINED")
      REP #$20 : LDA.w #32 : JSL NmiArbiter_ForceSpend|$800000 : SEP #$20
endif
    .icon_chr_ok
if defined("TRADING_QUEST_CHR_CACHE_DEFINED")
if defined("DISABLE_ITEMS")
if !DISABLE_ITEMS == 0
    JSL TradingQuest_NmiHudChr_Long
endif
endif
endif
if defined("FORM_HUD_ICONS_DEFINED")
    JSL FormHud_NmiUpload_Long|$800000
endif
if !DISABLE_ITEMS == 0 && !DISABLE_MENU == 0
    JSL RocsCape_HudIconNmiUpload|$800000
endif
if defined("ENABLE_HORSE_FORM")
if !ENABLE_HORSE_FORM == 1
    LDA.l Horse_HudState : BNE +
      JMP .done
    +
    BMI +
      BRL .carrots_blank
    +
    LDA.l $7E02B2 : CMP.b #$09 : BEQ +
      BRL .carrots_blank
    +
      LDA.b #$7E : STA.w $4304
      LDY.w #HudCarrotTopBuffer&$FFFF : STY.w $4302
      LDY.w #$630E : STY.w $2116                ; BG3 row 24, cols 14-18 (carrot leaves)
      LDY.w #$000A : STY.w $4305
      LDA.b #$01 : STA.w $420B
      LDY.w #$632E : STY.w $2116                ; BG3 row 25, cols 14-18 (carrot bodies, contiguous)
      LDY.w #$000A : STY.w $4305
      STA.w $420B
if defined("NMI_ARBITER_DEFINED")
      REP #$20 : LDA.w #20 : JSL NmiArbiter_ForceSpend|$800000 : SEP #$20
endif
      ; Dirty-flagged 64B Carrot CHR upload ($7A48/$7A10): once per mount/transition.
      LDA.l HudChrCache : BPL +
        JMP .done
      +
        ORA.b #$80 : STA.l HudChrCache
        LDA.b #Horse_CarrotFullChr>>16 : STA.w $4304
        LDY.w #Horse_CarrotFullChr&$FFFF : STY.w $4302
        LDY.w #$7A48 : STY.w $2116              ; BG3 tiles $0149-$014A (full carrot top/bot)
        LDY.w #$0020 : STY.w $4305
        LDA.b #$01 : STA.w $420B
        LDY.w #Horse_CarrotEmptyChr&$FFFF : STY.w $4302
        LDY.w #$7A10 : STY.w $2116              ; BG3 tiles $0142-$0143 (empty carrot top/bot)
        LDY.w #$0020 : STY.w $4305
        STA.w $420B
if defined("NMI_ARBITER_DEFINED")
        REP #$20 : LDA.w #64 : JSL NmiArbiter_ForceSpend|$800000 : SEP #$20
endif
      JMP .done

  .maybe_carrots_hidden
    LDA.l Horse_HudState : BEQ .done
    BPL .carrots_blank
      LDA.b #$8F : STA.l Horse_HudState         ; repaint once HUD unhides
    BRA .carrots_blank_keep_state

  .carrots_blank
    LDA.b #$00 : STA.l Horse_HudState
  .carrots_blank_keep_state
    LDA.b #$7E : STA.w $4304
    LDY.w #$C700 : STY.w $4302
    LDY.w #$630E : STY.w $2116
    LDY.w #$000A : STY.w $4305
    LDA.b #$01 : STA.w $420B
    LDY.w #$C700 : STY.w $4302
    LDY.w #$632E : STY.w $2116
    LDY.w #$000A : STY.w $4305
    STA.w $420B
if defined("NMI_ARBITER_DEFINED")
    REP #$20 : LDA.w #20 : JSL NmiArbiter_ForceSpend|$800000 : SEP #$20
endif
else
  .maybe_carrots_hidden
endif
else
  .maybe_carrots_hidden
endif
  .done
if defined("HUD_DIRTY_WRAM_DEFINED")
  LDA.b $10 : STA.l HudNmiLastMode
  LDA.b $11 : STA.l HudNmiLastSub
  LDA.l $7EC73A : STA.l HudNmiLastHide
  LDA.b $1B : BNE .timer_off                    ; $02:8339 zeroes $04B4 on dungeon load; no OW timer indoors
  LDA.w $04B4 : BMI .timer_off
    LDA.b #$01 : BRA .store_dirty
  .timer_off
  LDA.b #$00
  .store_dirty
  STA.l HudBufferDirty
endif
  LDA.b #$01
  RTL
}

; Contiguous 32-byte 2bpp CHR bundles for VRAM $70A0-$70AF (tiles $014-$015).
; Tile $014: item-box border strip (top edge $2014 / V-flipped bottom $A014).
; Tile $015: Majora's Mask-inspired 8x8 Sun (Pal 5 gold) or Crescent Moon (Pal 3 blue/silver).
HUD_StripAndSunTiles:
HUD_StripTile:
  incbin "Menu/gfx/hud_clock.2bpp":$0..$10
HUD_SunTile:
  incbin "Menu/gfx/hud_clock.2bpp":$10..$20

HUD_StripAndMoonTiles:
  incbin "Menu/gfx/hud_clock.2bpp":$0..$10
HUD_MoonTile:
  incbin "Menu/gfx/hud_clock.2bpp":$20..$30
assert (HUD_StripAndSunTiles>>16) == (HUD_StripAndMoonTiles>>16)

if defined("ENABLE_HORSE_FORM")
if !ENABLE_HORSE_FORM == 1
; Two-tone 2-row OoT-tilt Epona HUD carrot 2bpp CHR bundles (Bank $34).
; Full Top ($0149, Pal 7 emerald leaf) + Full Bot ($014A, Pal 2 warm amber body)
; Empty Top ($0142, Pal 4 grey leaf) + Empty Bot ($0143, Pal 4 shaded grey silhouette)
!HORSE_CARROT_CHR_DEFINED = 1
Horse_CarrotFullChr:
  incbin "Menu/gfx/horse_carrots.2bpp":$0..$20
Horse_CarrotEmptyChr:
  incbin "Menu/gfx/horse_carrots.2bpp":$20..$40
assert pc()-Horse_CarrotFullChr == 64
assert (Horse_CarrotFullChr>>16) == (Horse_CarrotEmptyChr>>16)
endif
endif

; =========================================================

Overworld_SetFixedColAndScroll = $0BFE70
Overworld_SetFixedColAndScroll_AltEntry = $0BFE72

RunClock:
{
  JSR TimeSystem_CheckCanRun : BCC .return

  JSR TimeSystem_UpdateGBCLink
  JSR CheckForSongOfTime

  if defined("COLORSUB_LUT_DEFINED")
    LDA.l AbyssFastRom_PalStage : BEQ .normal_tick
    LDA.b $1B : BNE .abort_stage
    LDA.b $10 : CMP.b #$09 : BEQ .check_stage
                CMP.b #$0B : BEQ .check_stage
  .abort_stage
    LDA.b #$00 : STA.l AbyssFastRom_PalStage
    BRA .normal_tick
  .check_stage
    ; Advance clock during staged reload; restart at Stage 1 if a new active hour starts.
    JSR TimeSystem_IncrementTime : BCC .dispatch_stage
      LDA.l TimeState.Hours
      BEQ .dispatch_stage
      CMP.b #$05 : BCC .dispatch_stage
      CMP.b #$09 : BCC .start_stage1
      CMP.b #$11 : BCC .dispatch_stage
      CMP.b #$17 : BEQ .dispatch_stage
      BRA .start_stage1
  .dispatch_stage
    JSL TimeSystem_PalStageStep|$800000
    RTS
  .normal_tick
    JSR TimeSystem_IncrementTime : BCC .return
    ; Skip redundant full-CGRAM reloads on hours that keep identical
    ; ColorSub LUT phase and CheckIfNight boundary ({22,23,0..4}, {8..16}).
    LDA.l TimeState.Hours
    BEQ .return
    CMP.b #$05 : BCC .return
    CMP.b #$09 : BCC .start_stage1
    CMP.b #$11 : BCC .return
    CMP.b #$17 : BEQ .return
  .start_stage1
    JSL TimeSystem_PalStage1|$800000
    RTS
  else
    JSR TimeSystem_IncrementTime : BCC .return
    JSR TimeSystem_UpdatePalettes
  endif

  .return
  RTS
}

TimeSystem_CheckCanRun:
{
  ; checks current event in game
  LDA $10 : CMP #$07 : BEQ .non_ow_increasing ; dungeon/building?
            CMP #$09 : BEQ .overworld ; overworld?
            CMP #$0B : BEQ .overworld ; special overworld?
            CMP #$0E : BEQ .dialog  ; dialog box?
              STA.l TimeState.GfxLastMode
              CLC : RTS
    .non_ow_increasing
    STA.l TimeState.GfxLastMode
    BRA .counter_increasing

    .overworld
    ; Pause sprite-GFX reloads and hourly palette/clock ticks during ANY active
    ; overworld transition ($11 != 0: scroll $01-$0C, mosaic $0D+, mirror/warp
    ; $23+). Resumes cleanly on the first frame back at $11 == 0.
    LDA.b $11 : BEQ .ow_idle
      CLC : RTS
    .ow_idle
    ; Sprite gfx reload gate: TimeSystem_GfxGate (Items/ocarina.asm, bank $2B;
    ; bank $34 has no room). M=8 in and out, X width kept, A clobbered.
    JSL TimeSystem_GfxGate|$800000
    BRA .counter_increasing

    .dialog
    ; Keep TimeState.GfxLastMode intact during NPC/sign text boxes ($11 == #$02)
    ; so closing dialogue does not trigger a spurious $00FC62 reload and blank
    ; live NMI-streamed sprites (Wayward villagers, Cuccos, Cats). Menus/maps
    ; ($11 != #$02) still record $0E so returning to the overworld reloads.
    LDA $11 : CMP #$02 : BEQ .counter_increasing ; NPC/signs speech
      LDA #$0E : STA.l TimeState.GfxLastMode
      CLC : RTS

  .counter_increasing
  SEC : RTS
}

TimeSystem_UpdateGBCLink:
{
  ; Fast-exit before D8 lookup when in LW ($00) or already transformed ($02B2 != 0).
  LDA.l SavedWorld : BEQ .light_world
  LDA.l $7E02B2 : BNE .already_gbc_or_minish
  ; The clock also runs indoors. Match the dungeon loader and mask-removal
  ; base-form policy instead of reapplying GBC art from the return's world.
  JSL LinkGraphics_ApplyD8Base : BCS .light_world
    JSL UpdateGbcPalette|$800000
    LDA.b #$3B : STA.b $BC   ; change link's sprite
    LDA.b #$06 : STA.l $7E02B2 ; set the form id
  .light_world
  .already_gbc_or_minish
  RTS
}

TimeSystem_IncrementTime:
{
  ; time speed (1,3,5,7,F,1F,3F,7F,FF)
  ; #$3F is almost 1 sec = 1 game minute
  LDA $1A : AND TimeState.Speed : BEQ .increase_minutes ; 05
    CLC : RTS

  .increase_minutes
  LDA.l TimeState.Minutes : INC A : STA.l TimeState.Minutes
  CMP #$3C : BPL .increase_hours ; minutes = 60 ?
    CLC : RTS

  .increase_hours
  LDA #$00 : STA.l TimeState.Minutes
  LDA.l TimeState.Hours : INC A
  CMP #$18 : BMI .store_hours ; hours < 24 ?
    JSR CheckForDailyQuests ; Magic Bean growth only; does not read Hours
    LDA.b #$00
  .store_hours
  STA.l TimeState.Hours
  ; Dynamic weather hour rollover (Overworld/weather_dynamic.asm). Runs here
  ; so every caller (COLORSUB stage paths too) ticks once per new hour.
  JSL Weather_HourTick
  SEC : RTS
}

TimeSystem_UpdatePalettes:
{
    ; Begin also restores reference holes before an indoor departure.
    if !SPECIAL_OVERWORLD_PALETTE_ENABLED == 1
    JSL Oracle_SpecialOverworldPaletteBegin
    endif
    ; check indoors/outdoors
    LDA $1B	: BEQ .outdoors
      ; Rejected indoor Begin is balanced without touching the fade buffer.
      if !SPECIAL_OVERWORLD_PALETTE_ENABLED == 1
      JSL Oracle_SpecialOverworldPaletteCompleteBuffer
      endif
      RTS
    .outdoors

    if defined("COLORSUB_LUT_DEFINED")
      LDA.b #$01 : STA.l AbyssFastRom_BatchFlag
      LDA.b #$00 : STA.l AbyssFastRom_BatchFlag+1
      JSL RomToPaletteBuffer	; load raw buffer palette; batch-tint below
      if !SPECIAL_OVERWORLD_PALETTE_ENABLED == 1
      JSL Oracle_SpecialOverworldPaletteCompleteBuffer
      endif
      LDA.b #$00 : STA.l AbyssFastRom_BatchFlag
      JSL BatchTintAuxBuffer|$800000
    else
      JSL RomToPaletteBuffer	; update buffer palette
      if !SPECIAL_OVERWORLD_PALETTE_ENABLED == 1
      JSL Oracle_SpecialOverworldPaletteCompleteBuffer
      endif
    endif
    JSL PaletteBufferToEffective	; update effective palette
    if defined("COLORSUB_LUT_DEFINED")
      JSL Weather_SyncSprLowDim|$800000
    endif
    if !DISABLE_MASKS == 0
      ; Hourly dusk/dawn transitions: OverworldLoadScreensPaletteSet ($02C692)
      ; already ran Palette_ArmorAndGloves ($1BEDF9); for GBC Link ($06),
      ; UpdateGbcPalette already wrote tinted SP-7 into both $7EC4E0 and
      ; $7EC6E0 (preserved across PaletteBufferToEffective), so skip a 2nd pass.
      LDA.l $7E02B2 : BEQ .skip_mask_tint
      CMP.b #$09 : BEQ .skip_mask_tint
      CMP.b #$06 : BEQ .skip_mask_tint
        PHP : PHX : PHY
        SEP #$30
        JSL Palette_ArmorAndGloves
        PLY : PLX : PLP
      .skip_mask_tint
    endif

    ; Refresh explicitly even in diagnostic builds with Masks disabled.
    ; An hourly tint change does not change overlays: keep $1C/$1D, $99/$9A,
    ; fixed color and BG scroll exactly as the active overlay configured them.
    JSL RefreshOverworldBackdrop|$800000
    LDA.b #$01 : STA.l TimeState.GfxDirty
    INC.b $15
    RTS
}

CheckForSongOfTime:
{
  ; Check if Song of Time was activated
  LDA.b SongFlag : CMP.b #$02 : BEQ .song_of_time
    ; Speed 0 is only valid while the song is active. A song listener or
    ; Save & Quit can clear SongFlag before 6am/6pm; without this, time
    ; stays fast for the rest of the session (Discord 2024-08-25).
    LDA.l TimeState.Speed : BNE +
      LDA.b #$3F : STA.l TimeState.Speed
    BRA +
  .song_of_time
    ; Speed up the time
    LDA.b #$00 : STA.l TimeState.Speed

    ; If we reached 6am
    LDA.l TimeState.Hours : CMP.b #$06 : BNE ++
      LDA.l TimeState.Minutes : BNE ++
        LDA.b #$3F : STA.l TimeState.Speed
        STZ.b SongFlag
    ++

    ; If we reached 6pm
    LDA.l TimeState.Hours : CMP.b #$12 : BNE ++
      LDA.l TimeState.Minutes : BNE ++
        LDA.b #$3F : STA.l TimeState.Speed
        STZ.b SongFlag
    ++
  +
  RTS
}

CheckForDailyQuests:
{
  JSL MagicBean_AdvanceDailyGrowth_Long
  RTS
}

; Contract: Does NOT preserve P. Callers must set REP/SEP as needed after JSL.
; Return: A = game state / phase (0, 1, 2, or 3). P state unspecified.
; Callers: LoadOverworldSprites_Interupt (ZSCustomOverworld.asm) does REP #$30 after JSL.
CheckIfNight:
{
  JSR LoadPeacetimeSprites : BCS +
    RTL
  +
  LDA.l GameState : CMP.b #$02 : BCC .day_time
    ; Farore met (GameState 2) but Kydrog's ambush not played yet: keep the
    ; day list. Only it holds Farore and Kydrog in the Forest Glade ($80);
    ; the night list has neither, so at night Link auto-walked into the Maku
    ; Tree's $20 with InCutScene still 1 (input locked): softlock.
    LDA.l KydrogFaroreRemoved : BEQ .day_time
    ; Post-game peacetime (!MakuTree_GameCleared): stay in peaceful daytime phase
    ; rather than switching to the hostile nighttime monster list (phase 3).
    LDA.l MakuTreeQuest : AND.b #!MakuTree_GameCleared : BNE .day_time
    LDA TimeState.Hours : CMP.b #$12 : BCS .night_time
      LDA TimeState.Hours : CMP.b #$06 : BCC .night_time
      .day_time
      LDA.l GameState
      ; GameState 3 uses the GameState-2 day list until the ending
      ; (decisions.org: GameState 3 changes nothing in the overworld yet).
      CMP.b #!GameState_FaroreRescued : BCC +
        LDA.b #!GameState_KydrogComplete
      +
      RTL
  .night_time
  LDA.b #$03
  RTL
}

; Contract: Does NOT preserve P. Sets SEP #$30 on entry; returns with REP #$30 on all paths.
; Return: A = game state / phase (16-bit). Currently no active callers (hook sites commented out for ZSOWv3).
CheckIfNight16Bit:
{
  SEP #$30
  JSR LoadPeacetimeSprites : BCS +
    REP #$30
    RTL
  +
  REP #$30
  ; Don't change the spriteset during the intro sequence
  LDA.l GameState : AND.w #$00FF : CMP.w #$0002 : BCC .day_time
    ; 0x12 = 18 hours or 6 pm
    LDA TimeState.Hours : AND.w #$00FF : CMP.w #$0012 : BCS .night_time
      ; If it's less than 6 am, jump to night time
      LDA TimeState.Hours : AND.w #$00FF : CMP.w #$0006 : BCC .night_time
      .day_time
      LDA.l GameState
      RTL
  .night_time
  ; Load the gamestate 03 spritesets, but don't change the save ram
  LDA.l GameState : CLC : ADC #$0001
  RTL
}

pushpc

; Overworld_LoadSprites
; Temporarily commented out while porting to ZSOWv3
; org $09C4E3 : JSL CheckIfNight

; Sprite_LoadGraphicsProperties_light_world_only
; Temporarily commented out while porting to ZSOWv3
; org $00FC6A : JSL CheckIfNight16Bit

; =========================================================
; ----[ Day / Night system * palette effect ]----
; =========================================================

Overworld_CopyPalettesToCache = $02C769

org $02FF80 ; free space on bank $02 ; @hook module=Overworld
PaletteBufferToEffective:
  ; JSR $C769	; $02:C65F -> palette buffer to effective routine
  JSR $C65F
  RTL

OverworldPalettesScreenToSet_New           = $09C635 ; $04C635
OverworldPalettesLoader = $0ED5A8

; rom to palette buffer for other colors
OverworldLoadScreensPaletteSet = $02C692

; From OverworldHandleTransitions.change_palettes $02AAF4
; Change buffer palette of trees,houses,rivers,etc.
RomToPaletteBuffer:
{
  JSR RomToPaletteBuffer_Stage1_Local
  JSR OverworldLoadScreensPaletteSet
  RTL
}

RomToPaletteBuffer_Stage1_Local:
{
  LDX.b $8A
  if !SPECIAL_OVERWORLD_NATIVE == 1
  LyraCall_SpritePalette_0 = pc()
  JSL.l Lyra_ReadSpritePalette
  else
  LDA.l $7EFD40,X
  endif
  STA.b $00

  if !SPECIAL_OVERWORLD_NATIVE == 1
  LyraCall_PaletteSet_0 = pc()
  JSL.l Lyra_ReadPaletteSet
  else
  LDA.l OverworldPalettesScreenToSet_New,X
  endif
  JSL OverworldPalettesLoader
  RTS
}

RomToPaletteBuffer_Stage1:
  JSR RomToPaletteBuffer_Stage1_Local
  RTL

RomToPaletteBuffer_Stage2:
  JSR OverworldLoadScreensPaletteSet
  RTL

assert pc() <= $030000, "Bank $02 RomToPaletteBuffer helpers exceeded $02FFFF"

PalBuf300_HUD = $7EC300
PalBuf340_BG = $7EC340
PalBuf400_Spr = $7EC400

PalCgram500_HUD = $7EC500
PalCgram540_BG = $7EC540
PalCgram600_Spr = $7EC600

; Palettes_LoadSingle.next_color
org $1BEF3D : JSL LoadDayNightPaletteEffect|$800000 ; @hook module=Overworld name=LoadDayNightPaletteEffect kind=jsl target=LoadDayNightPaletteEffect

; Palettes_LoadMultiple.next_color
org $1BEF61 : JSL LoadDayNightPaletteEffect|$800000 ; @hook module=Overworld name=LoadDayNightPaletteEffect kind=jsl target=LoadDayNightPaletteEffect

; Palettes_LoadMultiple_Arbitrary.next_color
org $1BEF84 : JSL LoadDayNightPaletteEffect|$800000 ; @hook module=Overworld name=LoadDayNightPaletteEffect kind=jsl target=LoadDayNightPaletteEffect

pullpc
AbyssFastRom_PalSubColor = $7F5F42 ; 2B scratch within W3 WRAM $7F5F42..$7F5F51
AbyssFastRom_BatchFlag   = $7F5F44 ; 2B batch-tint bypass flag ($0001 during UpdatePalettes)
AbyssFastRom_PalStage    = $7F5F46 ; 1B staged hourly palette pipeline (0=idle, 2..4=pending)
Weather_SprLowDimMode    = $7F5F47 ; 1B active SP0..SP3 weather dim mode (0=clear, 1=half $72, 2=overcast $B3)
Weather_SprLowDimHash    = $7F5F48 ; 2B expected XOR sentinel of SP0..SP3 live CGRAM ($7EC602^$622^$642^$662^$67E)
!WEATHER_SPR_LOW_DIM_DEFINED = 1
assert Weather_SprLowDimHash+2 <= $7F5F52

LoadDayNightPaletteEffect:
{
  CPX.w #$0041 : BCC .write_direct
  STA.l AbyssFastRom_PalSubColor
  if defined("COLORSUB_LUT_DEFINED")
    CPX.w #$01E0 : BCS .no_batch
    LDA.l AbyssFastRom_BatchFlag : BNE .restore_a
  .no_batch
  endif
  LDA.b $1B : AND.w #$00FF : BNE .restore_a
  LDA.b $10 : AND.w #$00FF
  SEC : SBC.w #$0005
  CMP.w #$000D : BCS .restore_a
  if defined("COLORSUB_LUT_DEFINED")
    JML LoadDayNight_LutFast|$800000
  else
    LDA.l AbyssFastRom_PalSubColor
    STA.l TimeState.SubColor
    PHX
    JSL ColorSubEffect
    PLX
    STA.l PalBuf300_HUD, X
    RTL
  endif
.restore_a
  LDA.l AbyssFastRom_PalSubColor
.write_direct
  STA.l PalBuf300_HUD, X
  RTL
}

if defined("COLORSUB_LUT_DEFINED")
; FastROM ($E8) Split-Channel (BG10 + R5) ColorSub LUT dispatch for LoadDayNightPaletteEffect.
; Entry: M=16, X=16, X = CGRAM byte offset,
;        AbyssFastRom_PalSubColor = input BGR555 color.
; Exit:  A = tinted BGR555 color written to PalBuf300_HUD, X;
;        preserves P, X, Y, DBR, DP, and all TimeState fields (2B stack slot only).
macro AbyssLoadDayNightSplitPhase(bg10_tbl, r5_tbl)
  LDA.l AbyssFastRom_PalSubColor
  AND.w #$001F : ASL : TAX
  LDA.l <r5_tbl>, X
  PHA
  LDA.l AbyssFastRom_PalSubColor
  LSR #4 : AND.w #$07FE : TAX
  LDA.l <bg10_tbl>, X
  ORA 1, S
  PLX
  PLX
  STA.l PalBuf300_HUD, X
  RTL
endmacro

pushpc
org $688900 ; @manifest-org-bank=$68

LoadDayNight_LutFast:
{
  LDA.l TimeState.Hours : AND.w #$00FF
  CMP.w #$0018 : BCS .identity
  ASL
  PHX
  TAX
  JMP (.hour_dispatch, X)
.identity:
  LDA.l AbyssFastRom_PalSubColor : AND.w #$7FFF
  STA.l PalBuf300_HUD, X
  RTL
.phase0: %AbyssLoadDayNightSplitPhase(ColorSubLut_Phase0_BG10, ColorSubLut_Phase0_R5)
.phase1: %AbyssLoadDayNightSplitPhase(ColorSubLut_Phase1_BG10, ColorSubLut_Phase1_R5)
.phase2: %AbyssLoadDayNightSplitPhase(ColorSubLut_Phase2_BG10, ColorSubLut_Phase2_R5)
.phase3: %AbyssLoadDayNightSplitPhase(ColorSubLut_Phase3_BG10, ColorSubLut_Phase3_R5)
.phase4: %AbyssLoadDayNightSplitPhase(ColorSubLut_Phase4_BG10, ColorSubLut_Phase4_R5)
.phase5: %AbyssLoadDayNightSplitPhase(ColorSubLut_Phase5_BG10, ColorSubLut_Phase5_R5)
.phase6: %AbyssLoadDayNightSplitPhase(ColorSubLut_Phase6_BG10, ColorSubLut_Phase6_R5)
.phase7: %AbyssLoadDayNightSplitPhase(ColorSubLut_Phase7_BG10, ColorSubLut_Phase7_R5)
.phase8: %AbyssLoadDayNightSplitPhase(ColorSubLut_Phase8_BG10, ColorSubLut_Phase8_R5)
.day:
  PLX
  LDA.l AbyssFastRom_PalSubColor : AND.w #$7FFF
  STA.l PalBuf300_HUD, X : RTL
.hour_dispatch:
  dw .phase0&$FFFF, .phase0&$FFFF, .phase0&$FFFF, .phase0&$FFFF
  dw .phase0&$FFFF, .phase1&$FFFF, .phase2&$FFFF, .phase3&$FFFF
  dw .day&$FFFF, .day&$FFFF, .day&$FFFF, .day&$FFFF
  dw .day&$FFFF, .day&$FFFF, .day&$FFFF, .day&$FFFF
  dw .day&$FFFF, .phase4&$FFFF, .phase5&$FFFF, .phase6&$FFFF
  dw .phase7&$FFFF, .phase8&$FFFF, .phase0&$FFFF, .phase0&$FFFF
}

macro AbyssBatchSplitPhase(base_addr, bg10_tbl, r5_tbl)
?loop:
  LDA.w <base_addr>, Y
  AND.w #$001F : ASL : TAX
  LDA.l <r5_tbl>, X
  STA 1, S
  LDA.w <base_addr>, Y
  LSR #4 : AND.w #$07FE : TAX
  LDA.l <bg10_tbl>, X
  ORA 1, S
  STA.w <base_addr>, Y
  DEY #2 : BPL ?loop
  JMP .done_plb
endmacro

; Batch-tints $7EC342..$7EC3FF (95 colors, BG + lower aux) outdoors in $05..$11.
; Second half of the two-frame hourly tint split (pairs with BatchTintAuxBuffer_Half1).
; Preserves P, X, Y, DBR, DP, and all TimeState fields (NMI-safe 2B stack slot).
BatchTintAuxBuffer_Half2:
{
  PHP : REP #$30 : PHX : PHY
  LDY.w #$00BC
  BRA BatchTintAuxBuffer_Common
}

; Batch-tints $7EC342..$7EC4DF (207 colors) outdoors in $05..$11 (<= 88,180 mc exact).
; Falls straight into BatchTintAuxBuffer_Common with zero dispatch overhead.
; Preserves P, X, Y, DBR, DP, and all TimeState fields (NMI-safe 2B stack slot).
BatchTintAuxBuffer:
{
  PHP : REP #$30 : PHX : PHY
  LDY.w #$019C
}

BatchTintAuxBuffer_Common:
{
  LDA.b $1B : AND.w #$00FF : BNE .done
  LDA.b $10 : AND.w #$00FF
  SEC : SBC.w #$0005
  CMP.w #$000D : BCS .done
  LDA.l TimeState.Hours : AND.w #$00FF
  CMP.w #$0008 : BCC .active
  CMP.w #$0011 : BCC .done
.active
  CMP.w #$0018 : BCS .done
  ASL : TAX
  PHB : PEA.w $7E7E : PLB : PLB
  PHA
  JMP (.batch_dispatch, X)
.done_plb:
  PLX
  PLB
.done:
  PLY : PLX : PLP
  RTL
.p0: %AbyssBatchSplitPhase($C342, ColorSubLut_Phase0_BG10, ColorSubLut_Phase0_R5)
.p1: %AbyssBatchSplitPhase($C342, ColorSubLut_Phase1_BG10, ColorSubLut_Phase1_R5)
.p2: %AbyssBatchSplitPhase($C342, ColorSubLut_Phase2_BG10, ColorSubLut_Phase2_R5)
.p3: %AbyssBatchSplitPhase($C342, ColorSubLut_Phase3_BG10, ColorSubLut_Phase3_R5)
.p4: %AbyssBatchSplitPhase($C342, ColorSubLut_Phase4_BG10, ColorSubLut_Phase4_R5)
.p5: %AbyssBatchSplitPhase($C342, ColorSubLut_Phase5_BG10, ColorSubLut_Phase5_R5)
.p6: %AbyssBatchSplitPhase($C342, ColorSubLut_Phase6_BG10, ColorSubLut_Phase6_R5)
.p7: %AbyssBatchSplitPhase($C342, ColorSubLut_Phase7_BG10, ColorSubLut_Phase7_R5)
.p8: %AbyssBatchSplitPhase($C342, ColorSubLut_Phase8_BG10, ColorSubLut_Phase8_R5)
.batch_dispatch:
  dw .p0&$FFFF, .p0&$FFFF, .p0&$FFFF, .p0&$FFFF
  dw .p0&$FFFF, .p1&$FFFF, .p2&$FFFF, .p3&$FFFF
  dw .done_plb&$FFFF, .done_plb&$FFFF, .done_plb&$FFFF, .done_plb&$FFFF
  dw .done_plb&$FFFF, .done_plb&$FFFF, .done_plb&$FFFF, .done_plb&$FFFF
  dw .done_plb&$FFFF, .p4&$FFFF, .p5&$FFFF, .p6&$FFFF
  dw .p7&$FFFF, .p8&$FFFF, .p0&$FFFF, .p0&$FFFF
}

TimeSystem_PalStage1:
{
  if !SPECIAL_OVERWORLD_PALETTE_ENABLED == 1
  JSL Oracle_SpecialOverworldPaletteBegin
  endif
  LDA.b $1B : BEQ .outdoors
    if !SPECIAL_OVERWORLD_PALETTE_ENABLED == 1
    JSL Oracle_SpecialOverworldPaletteCompleteBuffer
    endif
    LDA.b #$00 : STA.l AbyssFastRom_PalStage
    RTL
  .outdoors
  LDA.b #$01 : STA.l AbyssFastRom_BatchFlag
  LDA.b #$00 : STA.l AbyssFastRom_BatchFlag+1
  JSL RomToPaletteBuffer_Stage1
  LDA.b #$00 : STA.l AbyssFastRom_BatchFlag
  LDA.b #$02 : STA.l AbyssFastRom_PalStage
  RTL
}

; Stage 2 reloads sword, shield and Link (SP-5/SP-7). Vanilla
; Palettes_LoadMultiple_Arbitrary ($1BEF88) and Oracle's mask/shield loaders
; also store those colors straight into the CGRAM mirror ($7EC5xx) and
; INC $15, so NMI would show them 2 frames before Stage 4 commits BG/HUD
; (F10). Hold $15 at its entry value: Stage 4's copy + INC $15 uploads all
; 512 colors on one frame. Requests made before Stage 2 stay pending.
TimeSystem_PalStage2:
{
  LDA.b $15 : PHA
  LDA.b #$01 : STA.l AbyssFastRom_BatchFlag
  LDA.b #$00 : STA.l AbyssFastRom_BatchFlag+1
  JSL RomToPaletteBuffer_Stage2
  LDA.b #$00 : STA.l AbyssFastRom_BatchFlag
  LDA.b #$03 : STA.l AbyssFastRom_PalStage
  PLA : STA.b $15
  RTL
}

TimeSystem_PalStage3:
{
  if !SPECIAL_OVERWORLD_PALETTE_ENABLED == 1
  LDA.b #$01 : STA.l AbyssFastRom_BatchFlag
  LDA.b #$00 : STA.l AbyssFastRom_BatchFlag+1
  JSL Oracle_SpecialOverworldPaletteCompleteBuffer
  LDA.b #$00 : STA.l AbyssFastRom_BatchFlag
  endif
  JSL BatchTintAuxBuffer_Half1|$800000
  LDA.b #$04 : STA.l AbyssFastRom_PalStage
  RTL
}
TimeSystem_Bank68LutEnd:
assert pc() <= $688D60, "LoadDayNight_LutFast/BatchTintAuxBuffer exceeded Bank $68 slice ($688900..$688D5F, before tile_type_fast $688D60)"
print "Bank68 TimeSystem LUT Slice End:  ", pc, " (used ", dec(TimeSystem_Bank68LutEnd-LoadDayNight_LutFast), " B, free ", dec($688D60-TimeSystem_Bank68LutEnd), " B before $688D60)"

; Registered Bank $68 split slice ($68F400..$68F7FF): sits strictly between
; ColorSubLut_DispatcherEnd ($68F353) and WaywardTileTypes ($68F800).
assert ColorSubLut_DispatcherEnd <= $68F400, "ColorSubLut_DispatcherEnd overlapped TimeSystem Bank $68 split slice ($68F400)"
org $68F400 ; @manifest-org-bank=$68
TimeSystem_Bank68SplitStart:

; Batch-tints $7EC400..$7EC4DF (112 colors, sprites + upper aux) outdoors in $05..$11.
; First half of the two-frame hourly tint split (pairs with BatchTintAuxBuffer_Half2).
; Direct $C400,Y indexing avoids page crossings, DP relocation, and CPY overhead.
; Preserves P, X, Y, DBR, DP, and all TimeState fields (NMI-safe 2B stack slot).
BatchTintAuxBuffer_Half1:
{
  PHP : REP #$30 : PHX : PHY
  LDY.w #$00DE
  LDA.b $1B : AND.w #$00FF : BNE .done
  LDA.b $10 : AND.w #$00FF
  SEC : SBC.w #$0005
  CMP.w #$000D : BCS .done
  LDA.l TimeState.Hours : AND.w #$00FF
  CMP.w #$0008 : BCC .active
  CMP.w #$0011 : BCC .done
.active
  CMP.w #$0018 : BCS .done
  ASL : TAX
  PHB : PEA.w $7E7E : PLB : PLB
  PHA
  JMP (.batch_dispatch, X)
.done_plb:
  PLX
  PLB
.done:
  PLY : PLX : PLP
  RTL
.p0: %AbyssBatchSplitPhase($C400, ColorSubLut_Phase0_BG10, ColorSubLut_Phase0_R5)
.p1: %AbyssBatchSplitPhase($C400, ColorSubLut_Phase1_BG10, ColorSubLut_Phase1_R5)
.p2: %AbyssBatchSplitPhase($C400, ColorSubLut_Phase2_BG10, ColorSubLut_Phase2_R5)
.p3: %AbyssBatchSplitPhase($C400, ColorSubLut_Phase3_BG10, ColorSubLut_Phase3_R5)
.p4: %AbyssBatchSplitPhase($C400, ColorSubLut_Phase4_BG10, ColorSubLut_Phase4_R5)
.p5: %AbyssBatchSplitPhase($C400, ColorSubLut_Phase5_BG10, ColorSubLut_Phase5_R5)
.p6: %AbyssBatchSplitPhase($C400, ColorSubLut_Phase6_BG10, ColorSubLut_Phase6_R5)
.p7: %AbyssBatchSplitPhase($C400, ColorSubLut_Phase7_BG10, ColorSubLut_Phase7_R5)
.p8: %AbyssBatchSplitPhase($C400, ColorSubLut_Phase8_BG10, ColorSubLut_Phase8_R5)
.batch_dispatch:
  dw .p0&$FFFF, .p0&$FFFF, .p0&$FFFF, .p0&$FFFF
  dw .p0&$FFFF, .p1&$FFFF, .p2&$FFFF, .p3&$FFFF
  dw .done_plb&$FFFF, .done_plb&$FFFF, .done_plb&$FFFF, .done_plb&$FFFF
  dw .done_plb&$FFFF, .done_plb&$FFFF, .done_plb&$FFFF, .done_plb&$FFFF
  dw .done_plb&$FFFF, .p4&$FFFF, .p5&$FFFF, .p6&$FFFF
  dw .p7&$FFFF, .p8&$FFFF, .p0&$FFFF, .p0&$FFFF
}

; Dispatch pending staged hourly palette step (M=8, X=8; FastROM bank $E8).
TimeSystem_PalStageStep:
{
  LDA.l AbyssFastRom_PalStage
  CMP.b #$02 : BNE .not_s2
    JMP TimeSystem_PalStage2
.not_s2
  CMP.b #$03 : BNE .not_s3
    JMP TimeSystem_PalStage3
.not_s3
  CMP.b #$04 : BEQ TimeSystem_PalStage4
  LDA.b #$00 : STA.l AbyssFastRom_PalStage
  RTL
}

TimeSystem_PalStage4:
{
  LDA.b #$00 : STA.l AbyssFastRom_PalStage
  JSL BatchTintAuxBuffer_Half2|$800000
  JSL PaletteBufferToEffective
  JSL Weather_SyncSprLowDim|$800000
  if !DISABLE_MASKS == 0
    LDA.l $7E02B2 : BEQ .skip_mask_tint
    CMP.b #$09 : BEQ .skip_mask_tint
    CMP.b #$06 : BEQ .skip_mask_tint
      PHP : PHX : PHY
      SEP #$30
      JSL Palette_ArmorAndGloves
      PLY : PLX : PLP
    .skip_mask_tint
  endif
  JSL RefreshOverworldBackdrop|$800000
  LDA.b #$01 : STA.l TimeState.GfxDirty
  INC.b $15
  RTL
}

; Synchronize SP0..SP3 live CGRAM ($7EC600..$7EC67F) with active SNES CGADSUB ($9A)
; weather/overlay darkening (Rain $72, Fog $97/$9D, Canopy $9E, Overcast $B3)
; because S-PPU2 hardware strictly exempts OAM palettes 0..3 from OBJ color math.
; Source of truth stays lossless ToD-tinted PALB ($7EC400..$7EC47F), so Lightning
; flashes ($32) and Rain-end restore 100% exact 5-bit BGR555 colors.
; Entry/Exit: any M/X, any DBR. Preserves A, X, Y, P, DBR, DP (0 DP writes).
Weather_SyncSprLowDim:
{
  PHP : REP #$30 : PHA : PHX : PHY : PHB
  SEP #$30

  LDA.b $1B : BEQ .outdoors
    LDA.b #$00 : STA.l Weather_SprLowDimMode
    BRL .exit
.outdoors
  LDA.b $10
  CMP.b #$09 : BEQ .mode_ok
  CMP.b #$0B : BEQ .mode_ok
    BRL .exit
.mode_ok
  LDA.l $7EC005 : ORA.l $7EC007 : BEQ .no_fade
    LDA.b #$00 : STA.l Weather_SprLowDimMode
    BRL .exit
.no_fade
  ; Mode 1 (Half-Add OBJ): any overlay with Half ($40) + OBJ ($10) set ($72/$73/$F2/$F3).
  ; Lightning flash ($32) clears bit 6 ($40) -> automatically selects Mode 0 (restore full ToD)!
  LDA.b $9A : AND.b #$50 : CMP.b #$50 : BEQ .want_half
  ; Mode 2 (Tier 1 Overcast): exact $9A=$B3 + COLDATA R-4/G-3/B-1 ($24/$43/$81).
  LDA.b $9A : CMP.b #$B3 : BNE .want_clear
  LDA.b $9C : CMP.b #$24 : BNE .want_clear
  LDA.b $9D : CMP.b #$43 : BNE .want_clear
  LDA.b $9E : CMP.b #$81 : BNE .want_clear
    LDY.b #$02 : BRA .have_want
.want_half
  LDY.b #$01 : BRA .have_want
.want_clear
  LDY.b #$00

.have_want
  TYA : CMP.l Weather_SprLowDimMode : BNE .apply
  CPY.b #$00 : BNE +
    BRL .exit
  +
  REP #$20
  LDA.l $7EC602
  EOR.l $7EC622
  EOR.l $7EC642
  EOR.l $7EC662
  EOR.l $7EC67E
  CMP.l Weather_SprLowDimHash : BNE +
    BRL .exit
  +
  SEP #$20

.apply
  TYA : STA.l Weather_SprLowDimMode
  PEA.w $7E7E : PLB : PLB
  REP #$30
  LDX.w #$007E
  CPY.w #$0001 : BEQ .loop_half
  CPY.w #$0002 : BEQ .loop_overcast

.loop_clear
  LDA.w $C400, X : STA.w $C600, X
  DEX : DEX : BPL .loop_clear
  BRA .finish_hash

.loop_half
  LDA.w $C400, X : LSR A : AND.w #$3DEF : STA.w $C600, X
  DEX : DEX : BPL .loop_half
  BRA .finish_hash

.loop_overcast
  PHA
.ov_next
  LDA.w $C400, X : AND.w #$001F : SEC : SBC.w #$0004 : BPL + : LDA.w #$0000 : + : STA $01, S
  LDA.w $C400, X : AND.w #$03E0 : SEC : SBC.w #$0060 : BPL + : LDA.w #$0000 : + : ORA $01, S : STA $01, S
  LDA.w $C400, X : AND.w #$7C00 : SEC : SBC.w #$0400 : BPL + : LDA.w #$0000 : + : ORA $01, S : STA.w $C600, X
  DEX : DEX : BPL .ov_next
  PLA

.finish_hash
  LDA.w $C602
  EOR.w $C622
  EOR.w $C642
  EOR.w $C662
  EOR.w $C67E
  STA.l Weather_SprLowDimHash
  SEP #$20
  INC.b $15

.exit
  REP #$30
  PLB : PLY : PLX : PLA : PLP
  RTL
}
TimeSystem_Bank68SplitEnd:
assert pc() <= $68F800, "TimeSystem Bank $68 split slice exceeded $68F400..$68F7FF (before WaywardTileTypes $68F800)"
print "Bank68 TimeSystem Split Slice:    ", pc, " (used ", dec(TimeSystem_Bank68SplitEnd-TimeSystem_Bank68SplitStart), " B, free ", dec($68F800-TimeSystem_Bank68SplitEnd), " B before $68F800)"
pullpc
endif

; =========================================================

!SmallestBlue = #$0400
!SmallestGreen = #$0020
!SmallestRed = #$0001

ColorSubEffect:
{
if defined("COLORSUB_LUT_DEFINED")
  JML ColorSubEffect_Full64KLUT|$800000
else
  LDA.l TimeState.Hours : AND #$00FF : CLC : ADC.l TimeState.Hours	; hours * 2
  AND #$00FF : TAX

  ; Subtract amount to blue field based on a table
  LDA.l TimeState.SubColor : AND #$7C00 : STA.l TimeState.BlueVal
  SEC : SBC.l .blue, X : STA.l TimeState.TempColor

  ; mask out everything except the blue bits
  AND #$7C00 : CMP.l TimeState.TempColor : BEQ .no_blue_sign_change ; overflow ?
    LDA.w !SmallestBlue
  .no_blue_sign_change
  STA.l TimeState.BlueVal

  ; Subtract amount to green field based on a table
  LDA.l TimeState.SubColor : AND #$03E0 : STA.l TimeState.GreenVal
  SEC : SBC.l .green, X : STA.l TimeState.TempColor

  ; Mask out everything except the green bits
  AND #$03E0 : CMP.l TimeState.TempColor : BEQ .no_green_sign_change ; overflow ?
    LDA.w !SmallestGreen
  .no_green_sign_change
  STA.l TimeState.GreenVal

  ; substract amount to red field based on a table
  LDA.l TimeState.SubColor : AND #$001F : STA.l TimeState.RedVal
  SEC : SBC.l .red, X : STA.l TimeState.TempColor

  ; mask out everything except the red bits
  AND #$001F : CMP.l TimeState.TempColor : BEQ .no_red_sign_change ; overflow ?
    LDA.w !SmallestRed
  .no_red_sign_change
  STA.l TimeState.RedVal

  LDA.l TimeState.BlueVal : ORA.l TimeState.GreenVal : ORA.l TimeState.RedVal
  RTL
endif

  ; color_sub_tables : 24 * 2 bytes each = 48 bytes
  ; (2 bytes = 1 color sub for each hour)

  .blue:
    dw $1000, $1000, $1000, $1000
    dw $1000, $1000, $1000, $0800
    dw $0000, $0000, $0000, $0000
    dw $0000, $0000, $0000, $0000
    dw $0000, $0400, $0800, $0800
    dw $0800, $1000, $1000, $1000

  .green:
    dw $0100, $0100, $0100, $0100
    dw $0100, $00C0, $0080, $0040
    dw $0000, $0000, $0000, $0000
    dw $0000, $0000, $0000, $0000
    dw $0000, $0020, $0040, $0080
    dw $00C0, $0100, $0100, $0100

  .red:
    dw $0008, $0008, $0008, $0008
    dw $0008, $0006, $0004, $0002
    dw $0000, $0000, $0000, $0000
    dw $0000, $0000, $0000, $0000
    dw $0000, $0000, $0000, $0002
    dw $0004, $0006, $0008, $0008
}

; Contract: any M/X width; caller has established outdoors. Preserve P/X/Y/DBR.
; A and TimeState color scratch are clobbered. Upload scheduling stays with caller.
RefreshOverworldBackdrop:
{
  PHP
  REP #$30
  PHX
  JSL ReadOverworldBackdropColor|$800000
  JSL BackgroundFix|$800000
  PLX
  PLP
  RTL
}

; Contract: M=16, X=16. Returns raw BGR555 in A, clobbers X.
; ZS has 160 word entries; $80-$9F require offsets $0100-$013E.
; The bridge shares area $80 and is distinguished by fake exit room $0181.
ReadOverworldBackdropColor:
{
  LDA.b $8A : AND.w #$00FF
Lyra_CurrentBackdropLegacy:
  CMP.w #$00A0 : BCS .invalid_area
  CMP.w #$0080 : BNE .area_color
    LDA.b $A0 : CMP.w #$0181 : BNE .reload_area
      LDA.l $288149|$800000 ; Pool_BGColorTable_Bridge
      RTL
  .reload_area
  LDA.b $8A : AND.w #$00FF
  .area_color
  ASL : TAX
  LDA.l $288000|$800000, X ; Pool_BGColorTable
  RTL
  .invalid_area
  LDA.w #$0000
  RTL
}

; Contract: M=16, any X width. Raw color in A; tinted color out.
; Preserve X for palette loaders. Zero is black, not a request to retain
; the previous area's color. Seed SubColor here, never inherit old scratch.
TintBackdropColor:
{
  STA.l TimeState.SubColor
  CMP.w #$0000 : BEQ .black
    PHX
    if defined("COLORSUB_LUT_DEFINED")
      JSL ColorSubEffect_Full64KLUT|$800000
    else
      JSL ColorSubEffect
    endif
    PLX
  .black
  RTL
}

BackgroundFix:
{
  JSL TintBackdropColor
  STA.l PalCgram500_HUD
  STA.l PalBuf300_HUD
  STA.l PalCgram540_BG
  STA.l PalBuf340_BG
  RTL
}

MosaicFix:
{
  ; Fade targets only: writing the main buffer here doubles PaletteFilter.
  JSL TintBackdropColor
  STA.l PalBuf300_HUD
  STA.l PalBuf340_BG
  RTL
}

SubAreasFix:
{
  BEQ .no_effect
  STA.l TimeState.SubColor
  PHX
    REP #$20
      JSL ColorSubEffect
    SEP #$20
  PLX
  .no_effect
  STA.l PalBuf300_HUD
  STA.l PalBuf340_BG
  RTL
}

GlovePalettePosition = $7EC4FA

GlovesFix:
{
  STA.l TimeState.SubColor
  LDA $1B : AND #$00FF : BEQ .outdoors3
    LDA.l TimeState.SubColor
    STA GlovePalettePosition
    RTL

  .outdoors3:
  PHX
  if defined("COLORSUB_LUT_DEFINED")
    JSL ColorSubEffect_Full64KLUT|$800000
  else
    JSL ColorSubEffect
  endif
  PLX
  STA GlovePalettePosition
  PHA : SEP #$20 : LDA.b #$01 : STA.l TimeState.GfxDirty : REP #$20 : PLA
  RTL
}

ColorBgFix:
{
  ; $0ED618 already tinted A through InitColorLoad2/MosaicFix. The other
  ; active entry, $0ED5F4, supplies literal black. Replay the displaced store
  ; without tinting again; vanilla $0ED5FD-$0ED605 writes the other buffers.
  ; Contract: M=16. Preserve A, X, Y, P and DBR.
  STA.l PalCgram500_HUD
  RTL
}

; Contract: Does NOT modify P explicitly. Return P = entry P. Stack: no push/pull; JSR-safe.
; Return: C clear = use peacetime sprites (A=$01); C set = use normal phase. A clobbered.
LoadPeacetimeSprites:
{
  ; Map 2E, 2F (Tail Palace) and 1E (Zora Sanctuary): peacetime once their
  ; dungeon essence is earned OR after game completion (!MakuTree_GameCleared).
  LDA $8A : CMP.b #$2E : BEQ .tail_palace
            CMP.b #$2F : BEQ .tail_palace
            CMP.b #$1E : BEQ .zora_sanctuary
    SEC : RTS
  .tail_palace
  LDA.l Crystals : AND #$10 : BNE .load_peacetime
  BRA .check_cleared
  .zora_sanctuary
  LDA.l Crystals : AND #$20 : BNE .load_peacetime
  .check_cleared
  LDA.l MakuTreeQuest : AND.b #!MakuTree_GameCleared : BNE .load_peacetime
  SEC : RTS
  .load_peacetime
  LDA.b #$01
  CLC
  RTS
}

FixSaveAndQuit:
{
  LDA.b #$00 : STA.l SpecialOverworld_VortexWorld
               STA.l FinaleContinueCheckpoint
  LDA.b #$08 : STA.l TimeState.Hours
  LDA.b #$01 : STA.l TimeState.GfxDirty
  ; Clear Dark World GBC / mask form across both Pause and Game Over Save & Quit.
  LDA.b #$00 : STA.l $7E02B2
  LDA.b #$10 : STA.l $7E00BC
  LDA.l GameState
  RTL
}

; Replaces STA.l $7EC300,X at $0ED745 (RefreshLinkEquipmentPalettes.next_color).
; Entry/Exit: M=16, X=16, A = 16-bit palette color, X = CGRAM byte offset ($01B2..$01FF).
; Keeps $7EC300,X (unfiltered/tinted base buffer) updated and returns the color
; in A for STA.l $7EC500,X ($0ED749). Tints outdoors in modules $05..$11 only.
FixShockPalette:
{
  PHA
  LDA.b $1B : AND.w #$00FF : BNE .untinted
  LDA.b $10 : AND.w #$00FF : CMP.w #$0005 : BCC .untinted
  CMP.w #$0012 : BCS .untinted
    PLA
    STA.l TimeState.SubColor
    PHX
    if defined("COLORSUB_LUT_DEFINED")
      JSL ColorSubEffect_Full64KLUT|$800000
    else
      JSL ColorSubEffect
    endif
    PLX
    STA.l PalBuf300_HUD, X
    RTL
  .untinted
  PLA
  STA.l PalBuf300_HUD, X
  RTL
}

if not(defined("TIMESTATE_MAP_SAVED_WRAM"))
  !TIMESTATE_MAP_SAVED_WRAM = 1
  TimeState_MapSavedHours   = $7EC9DB
  TimeState_MapSavedMinutes = $7EC9DC
endif

FixDungeonMapColors:
{
  PHA
  ; Cache the current time without aliasing M16CHTMAPX+$100 / MovieEffect ($7EF900)
  LDA TimeState.Hours : STA.l TimeState_MapSavedHours
  LDA TimeState.Minutes : STA.l TimeState_MapSavedMinutes
  ; Set the time to 8:00am while map is open
  LDA.b #$08 : STA TimeState.Hours
  LDA.b #$00 : STA TimeState.Minutes
  PLA
  STA.l $7EC229
  RTL
}

RestoreTimeForDungeonMap:
{
  LDA.l TimeState_MapSavedHours : STA TimeState.Hours
  LDA.l TimeState_MapSavedMinutes : STA TimeState.Minutes
  LDA.b #$01 : STA.l TimeState.GfxDirty
  LDA.l $7EC017
  RTL
}

; Tail hook for RefillLogic ($0DDD24): skips $16 HUD tilemap DMA on steady frames
; when HudBufferDirty == 0 and module/submodule/hide-HUD/big-timer state matches.
Refill_MaybeSetHudDirty:
{
  SEP #$30
  LDA.l HudBufferDirty : BNE .set_16
  LDA.b $10 : CMP.l HudNmiLastMode : BNE .set_16
  LDA.b $11 : CMP.l HudNmiLastSub  : BNE .set_16
  LDA.l $7EC73A : CMP.l HudNmiLastHide : BNE .set_16
  LDA.b $1B : BNE .skip_16                      ; $02:8339 zeroes $04B4 on dungeon load; no OW timer indoors
  LDA.l $7E04B4 : BMI .skip_16
.set_16
  INC.b $16
.skip_16
  PLB
  RTL
}

pushpc

; SetBGColorMainBuffer
org $0ED5F9 : JSL ColorBgFix|$800000 ; @hook module=Overworld name=ColorBgFix kind=jsl target=ColorBgFix
assert pc() <= $0ED5FD ; The remaining vanilla stores must stay intact.

; OverworldMosaicTransition_HandleScreensAndLoadShroom
org $02AE92 : NOP #6

; =========================================================

; Subareas background color fix (under the bridge; zora...)
; $0E/D601 8F 00 C3 7E STA $7EC300[$7E:C300]
; $0E/D605 8F 40 C3 7E STA $7EC340[$7E:C340]

; Temporarily commented out while porting to ZSOWv3
; org $0ED601 : JSL SubAreasFix

; =========================================================
; Gloves color loading routine
; $1B/EE1B C2 30       REP #$30
; $1B/EE1D AF 54 F3 7E LDA $7EF354[$7E:F354]
; $1B/EE21 29 FF 00    AND #$00FF
; $1B/EE24 F0 0F       BEQ $0F    [$EE35]
; $1B/EE26 3A          DEC A
; $1B/EE27 0A          ASL A
; $1B/EE28 AA          TAX
; $1B/EE29 BF F5 ED 1B LDA $1BEDF5,x[$1B:EDF7]
; $1B/EE2D 8F FA C4 7E STA $7EC4FA[$7E:C4FA]
; $1B/EE31 8F FA C6 7E STA $7EC6FA[$7E:C6FA]
; $1B/EE35 E2 30       SEP #$30
; $1B/EE37 E6 15       INC $15    [$00:0015]
; $1B/EE39 6B          RTL

; Palettes_Load_LinkGloves
org $1BEE2D : JSL GlovesFix|$800000 ; @hook module=Overworld name=GlovesFix kind=jsl target=GlovesFix

; org $0ABA5A
; TODO: Handle overworld map palette for flashing icons

; Module0E_03_00_DarkenAndPrep
org $0ED956 : JSL FixDungeonMapColors|$800000 ; @hook module=Overworld name=FixDungeonMapColors kind=jsl target=FixDungeonMapColors

; UnderworldMap_RecoverGFX
org $0AEFA6 : JSL RestoreTimeForDungeonMap|$800000 ; @hook module=Overworld name=RestoreTimeForDungeonMap kind=jsl target=RestoreTimeForDungeonMap

; RefreshLinkEquipmentPalettes
org $0ED745 : JSL FixShockPalette|$800000 ; @hook module=Overworld name=FixShockPalette kind=jsl target=FixShockPalette

; GameOver_SaveAndQuit:
org $09F604 : JSL FixSaveAndQuit|$800000 ; @hook module=Overworld name=FixSaveAndQuit kind=jsl target=FixSaveAndQuit

; Vanilla NMI_UploadGameOverText ($009038, triggered by $09F430 $17=#$16)
; DMAs TILEMAPA ($7E2000/$7E3400) over BG3 CHR $7800-$7BFF (sheet $69,
; tiles $100-$17F), corrupting the HUD X|Y wood divider ($214F) and custom
; item icons ($130-$17F: Gust Jar, Ball & Chain, Portal Rod) during Game Over.
; Game Over menu text lives in $180-$1FD ($7C00-$7FEF), uploaded cleanly by
; RenderText_PostDeathSaveOptions ($17=#$02, NMI_UploadBG3Text).
org $009038 ; @hook module=Overworld name=HUD_GameOverPreserveSheet69 kind=patch expected_m=8 expected_x=8
  assert read1($009038) == $C2 && read1($009039) == $20 && read1($00903A) == $A9 && read2($00903B) == $7800, "Expected NMI_UploadGameOverText at $009038"
  STZ.w $0710
  RTS
assert pc() == $00903C

org $0DDD24 ; @hook module=Menu name=Refill_MaybeSetHudDirtyHook kind=jml target=Refill_MaybeSetHudDirty expected_m=16 expected_x=16
  assert read1($0DDD24) == $E2 && read1($0DDD25) == $30 && read1($0DDD26) == $E6 && read1($0DDD27) == $16 && read1($0DDD28) == $AB && read1($0DDD29) == $6B, "Expected RefillLogic tail SEP #$30 : INC $16 : PLB : RTL at $0DDD24"
  JML Refill_MaybeSetHudDirty|$800000
  NOP #2
assert pc() == $0DDD2A

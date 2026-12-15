; =============================================================================
; Weather System — Phase 1 Intro Weather Arc (Bank $6D, $6DD800-$6DD87F)
;
; Boat-room rain: during the Part 0 storm before Link exits the boat
; (!Story2_Part0Storm set, GameState < 2, !Part00_BoatExited clear), the boat
; rooms $00AB (two-deck hold) and $00E9 (cabin) play muffled indoor rain
; (SFX1 = $03). Two writers share Weather_IsBoatRain:
;   - Weather_UnderworldRainSFX ($02838C UnderworldAdjustRainSFX hook): room
;     loads. Outside the boat rooms it returns without touching SFX1 ($012D),
;     like the master patch (vanilla write always skipped), so post-intro
;     ambience such as Song of Storms rain is never changed by interior loads.
;   - Weather_FloorIndicatorSFX1 (Menu/menu_hud.asm FloorIndicator, 1F while
;     GameState < 2): $03 in the boat rooms, otherwise the existing $05 stop,
;     so spiral-stair entry into $00E9 keeps the rain.
;
; Kept out of Bank $34 (<64 B headroom), $6CA000-$6CA7FF (SkyArc) and the
; reserved $6DE000-$6DFFFF (Data/resource_claims.json, Lane B).
; =============================================================================

!WEATHER_SYSTEM_6D = 1
if not(defined("OverworldMusicCache"))
  !Weather_MusicCache = $7EC900
  !Weather_MusicLightCount = $0040
  !Weather_MusicSpecialIndex = $0080
else
  !Weather_MusicCache = !OverworldMusicCache
  !Weather_MusicLightCount = !OverworldMusicLightCount
  !Weather_MusicSpecialIndex = !OverworldMusicSpecialIndex
endif

; Carry set when the boat-room rain applies. Entry/exit M=8; X/Y, DBR and
; the caller's X width are untouched (A clobbered). D must be 0.
Weather_IsBoatRain:
{
  LDA.l GameState : CMP.b #$02 : BCS .no
  LDA.l StoryProgress2 : BPL .no ; bit 7 = !Story2_Part0Storm
  LDA.l Part00Flags : AND.b #!Part00_BoatExited : BNE .no

  PHP
  REP #$20
  LDA.b $A0
  CMP.w #$00AB : BEQ .yes
  CMP.w #$00E9 : BEQ .yes
  PLP
.no
  CLC
  RTS
.yes
  PLP
  SEC
  RTS
}

; Entry: M=8, X=8/16, DBR any, reached from $02:9BCF via JML at $02:838C.
; Exit:  M=8, X/Y/DBR preserved, RTL.
Weather_UnderworldRainSFX:
{
  JSR Weather_IsBoatRain : BCC .ambient
    LDA.b #$03 : STA.l $7E012D ; SFX1.03 muffled indoor rain
    RTL
  .ambient
  JSL Weather_UnderworldAmbientSFX_Long
  RTL
}

; Called from FloorIndicator ($0AFD0C) in place of LDA #$05 : STA $012D.
; Entry: M=8, X=16, DBR=$0A. Exit: M=8, X/Y/DBR preserved, RTL.
Weather_FloorIndicatorSFX1:
{
  JSR Weather_IsBoatRain
  BCS .boat_rain
    ; Preserve active Tier 1/2 Dungeon Drips ($1E) across floor banners (1F/B1)
    LDA.l $7E0131 : CMP.b #$1E : BEQ .keep_drips
    LDA.b #$05 ; SFX1.05 stop ambient (existing behavior)
    BRA .store
  .boat_rain
    LDA.b #$03 ; SFX1.03 muffled indoor rain in the boat rooms
  .store
  STA.l $7E012D
.keep_drips
  RTL
}

; -----------------------------------------------------------------------------
; Bank $6B ($6BB600-$6BBFFF) extended 4-stage intro weather taper handlers:
;   - Weather_AdjustAmbience_Long: Part 0 cave/boat exit flag transitions,
;     per-tier rain SFX ($10 storm / $30 light rain / stripped post-boat), and
;     Phase 0 -> Phase 1 non-storm song sync after boat exit.
;   - Weather_OverworldTail ($02A4C9): Horon/Maku Glade approach detection
;     (!Part00_HoronReached), Tier 1 Overcast COLDATA tint/cleanup, and Tier 2
;     RainAnimation lightning ($32 -> $9A) / thunder ($36 -> $012E) suppression.
; -----------------------------------------------------------------------------
pushpc
org $6BB600 ; @manifest-org-bank=$6B

Weather_AdjustAmbience_Long:
{
  PHP
  SEP #$20
  REP #$10
  LDA.b $00 : STA.l !Weather_MusicCache+!Weather_MusicSpecialIndex

  ; Clear Part0Storm and strip rain SFX once back on Kalyxo after the Abyss.
  LDA.l StoryProgress2 : BMI +
    BRL .check_village
  +
  AND.b #!Story2_KydrogEncounter : BEQ .not_post_abyss
  LDA.l SavedWorld : BNE .not_post_abyss
    LDA.l StoryProgress2 : AND.b #$FF^!Story2_Part0Storm : STA.l StoryProgress2
    JSR Weather_StripRainCache_Bank6D
    BRA .check_village

.not_post_abyss:
  ; Detect Underworld -> Harbor ($30) exits (Module $08):
  ;   Room $00E9 (boat cabin) -> !Part00_BoatExited ($20)
  ;   Room $00FD (cave exit 0x1B, GameState < 2) -> !Part00_CaveExited ($40)
  ; Room $00FE bailout exits to OW $23 and intentionally keeps Tier 3 Storm.
  LDA.b $10 : CMP.b #$08 : BNE .check_flags
  LDA.b $8A : CMP.b #$30 : BNE .check_flags
  LDA.b $A1 : BNE .check_flags
  LDA.b $A0
  CMP.b #$E9 : BNE .not_boat_exit
    LDA.l Part00Flags : ORA.b #!Part00_BoatExited : STA.l Part00Flags
    BRA .check_flags
.not_boat_exit:
  CMP.b #$FD : BNE .check_flags
  LDA.l GameState : CMP.b #$02 : BCS .check_flags
    LDA.l Part00Flags : ORA.b #!Part00_CaveExited : STA.l Part00Flags

.check_flags:
  LDA.l Part00Flags
  BIT.b #!Part00_BoatExited : BNE .post_boat

  ; Pre-boat rain: Tier 3 Storm uses SFX1=$01 ($10), Tier 2 Light Rain uses $03 ($30).
  LDA.b $00 : PHA
  LDA.l Part00Flags : AND.b #!Part00_CaveExited : BEQ .tier3_rain
    LDA.b #$30
    BRA .stamp_sfx
.tier3_rain:
  LDA.b #$10
.stamp_sfx:
  STA.b $00
  LDX.w #!Weather_MusicLightCount-1
.fill_loop:
    LDA.l !Weather_MusicCache, X : AND.b #$0F : ORA.b $00 : STA.l !Weather_MusicCache, X
    DEX : BPL .fill_loop
  PLA : STA.b $00

.check_village:
  ; Keep Wayward ($23/$24/$2B/$2C) on !Song_Rain ($03) before boat exit while GameState < 2.
  LDA.l GameState : CMP.b #$02 : BCS .done
    LDX.w #$0023 : JSR .force_village_pair
    LDX.w #$002B : JSR .force_village_pair
.done:
  PLP
  RTL

.post_boat:
  JSR Weather_StripAndSyncPostBoat_Bank6D
  PLP
  RTL

.force_village_pair:
  JSR .force_village_rain
  INX
.force_village_rain:
  LDA.l !Weather_MusicCache, X : TAY
  AND.b #$0F : CMP.b #$07 : BNE +
    TYA : EOR.b #$04 ; $07 -> $03 (!Song_Rain), preserving high SFX nibble
    STA.l !Weather_MusicCache, X
  +
  RTS
}

; Strip $10 and $30 rain SFX nibbles from LW cache $00-$3F (M=8, X=16).
Weather_StripRainCache_Bank6D:
{
  LDX.w #!Weather_MusicLightCount-1
.loop:
  LDA.l !Weather_MusicCache, X : TAY
  AND.b #$F0
  CMP.b #$10 : BEQ .clear
  CMP.b #$30 : BNE .next
.clear:
  TYA : AND.b #$0F : STA.l !Weather_MusicCache, X
.next:
  DEX : BPL .loop
  RTS
}

; Post-boat: strip $10/$30 rain SFX and swap Phase 0 !Song_Rain ($03) entries
; to authored Phase 1 non-storm songs ($02C343) when valid (< $0F).
Weather_StripAndSyncPostBoat_Bank6D:
{
  LDA.b $00 : PHA
  LDX.w #!Weather_MusicLightCount-1
.loop:
  LDA.l !Weather_MusicCache, X : TAY
  AND.b #$F0
  CMP.b #$10 : BEQ .clear_hi
  CMP.b #$30 : BNE .check_song
.clear_hi:
  TYA : AND.b #$0F : TAY
  STA.l !Weather_MusicCache, X
.check_song:
  TYA : AND.b #$0F : CMP.b #$03 : BNE .next
    LDA.l $02C343, X : AND.b #$0F : CMP.b #$0F : BCS .next
      STA.b $00
      TYA : AND.b #$F0 : ORA.b $00 : STA.l !Weather_MusicCache, X
.next:
  DEX : BPL .loop
  PLA : STA.b $00
  RTS
}

if defined("WEATHER_DYNAMIC_6D")
; Hooked at $02A4C9 (JSL RefillLogic_long in Module09_Overworld, M=8, X=8, DBR=$02).
; Calls RefillLogic_long, advances !Part00_HoronReached on $2A/$80 post-boat,
; manages Tier 1 Overcast COLDATA tint, normalizes Tier 2 calm rain SFX1 ($03),
; and suppresses Tier 2 RainAnimation lightning/thunder before falling into $02A4CD.
Weather_OverworldTail:
{
  JSL $0DDB75 ; RefillLogic_long (returns M=8, X=8, DBR preserved)

  LDA.b $1B : BNE .skip_flags
  LDA.l StoryProgress2 : BPL .sync_weather
  LDA.l Part00Flags
  AND.b #(!Part00_BoatExited|!Part00_HoronReached)
  CMP.b #!Part00_BoatExited : BNE .sync_weather
    LDA.b $8A
    CMP.b #$2A : BEQ .set_horon
    CMP.b #$80 : BNE .sync_weather
.set_horon:
    LDA.l Part00Flags : ORA.b #!Part00_HoronReached : STA.l Part00Flags
.sync_weather:
  JSL Weather_ResolveEffective_Long
.skip_flags:

  ; Apply subtle cool Overcast tint ONLY in Module $09 outdoors during Tier 1
  ; Overcast when no subscreen overlay is active ($8C=$FF, $1D=0, SoS off),
  ; cleanly in normal play & scroll steps 5..8.
  LDA.b $10 : CMP.b #$09 : BNE .clear_overcast
  LDA.b $1B : BNE .clear_overcast
  LDA.b $1D : BNE .clear_overcast
  LDA.b $8C : CMP.b #$FF : BNE .clear_overcast
  LDA.l $7EE00E : BNE .clear_overcast
  LDA.l Weather_Source : CMP.b #$01 : BNE .clear_overcast
  LDA.l Weather_Current : CMP.b #$01 : BNE .clear_overcast
  LDA.b $11 : BEQ .apply_overcast
  CMP.b #$05 : BCC .clear_overcast
  CMP.b #$09 : BCS .clear_overcast
.apply_overcast:
  STZ.b $99                     ; CGWSEL: Fixed Color everywhere
  LDA.b #$B3 : STA.b $9A        ; CGADSUB: Subtract Fixed Color on Backdrop+OBJ+BG2+BG1 (BG3 HUD crisp)
  LDA.b #$24 : STA.b $9C        ; COLDATA R -4/31
  LDA.b #$43 : STA.b $9D        ; COLDATA G -3/31
  LDA.b #$81 : STA.b $9E        ; COLDATA B -1/31 (subtle cool overcast)
  LDA.w $012D : BNE .after_tint
  LDA.w $0131
  CMP.b #$01 : BEQ .stop_sfx
  CMP.b #$03 : BNE .after_tint
.stop_sfx:
  LDA.b #$05 : STA.w $012D
  BRA .after_tint

.clear_overcast:
  ; Only clear if our exact Overcast signature ($B3, $24, $43, $81) is active.
  LDA.b $9A : CMP.b #$B3 : BNE .after_tint
  LDA.b $9C : CMP.b #$24 : BNE .after_tint
  LDA.b $9D : CMP.b #$43 : BNE .after_tint
  LDA.b $9E : CMP.b #$81 : BNE .after_tint
    LDA.b #$82 : STA.b $99
    STZ.b $9A
    LDA.b #$20 : STA.b $9C
    LDA.b #$40 : STA.b $9D
    LDA.b #$80 : STA.b $9E

.after_tint:
  if defined("OOSV_ENABLED")
    JSL OverlayHdma_Update
  endif
  ; Story Tier 2 Light Rain: convert reload/LoadAmbientSound SFX1=$01 -> calmer $03.
  LDA.b $1B : BNE .check_light_rain
  LDA.l Weather_Source : CMP.b #$01 : BNE .check_light_rain
  LDA.l Weather_Current : CMP.b #$02 : BNE .check_light_rain
    LDA.w $012D
    BEQ .check_last_sfx1
    CMP.b #$01 : BNE .check_light_rain
    BRA .set_calm_sfx
.check_last_sfx1:
    LDA.w $0131 : CMP.b #$01 : BNE .check_light_rain
.set_calm_sfx:
    LDA.b #$03 : STA.w $012D

.check_light_rain:
  ; Tier 1 single-voice biome/night ambiance (Clear/Overcast outdoors only)
  JSL Weather_UpdateBiomeAmbiance_Long

  ; Tier 2 Light Rain (Weather_Current == 2): suppress RainAnimation lightning
  ; ($32 -> $9A) and thunder ($36 -> $012E) while keeping rain blend & drift.
  LDA.l Weather_Current : CMP.b #$02 : BNE .vanilla_rain
  LDA.b $8C : CMP.b #$9F : BEQ .light_rain_anim
  JSL Weather_IsRainSfxActive : BCC .vanilla_rain
.light_rain_anim:
  LDA.b $1D : BEQ .move_only
    LDA.b #$72 : STA.b $9A
.move_only:
  LDA.b $1A : AND.b #$03 : BNE .light_done
    LDA.w $0494 : INC A : AND.b #$03 : STA.w $0494
    TAX
    LDA.b $E1 : CLC : ADC.l $02A46D, X : STA.b $E1
    LDA.b $E7 : CLC : ADC.l $02A471, X : STA.b $E7
.light_done:
  if defined("COLORSUB_LUT_DEFINED")
    JML Weather_SyncSprLowDim|$800000
  else
    RTL
  endif

.vanilla_rain:
  if defined("COLORSUB_LUT_DEFINED")
    PHK
    PER .after_rain-1
    JML $02A4CD ; RainAnimation updates $9A ($72/$32) and RTLs back here
.after_rain:
    JML Weather_SyncSprLowDim|$800000
  else
    JML $02A4CD ; RainAnimation (exits Module09_Overworld via $02A52C RTL)
  endif
}

assert pc() <= $6BB880, "weather_system.asm Bank $6B slice crossed $6BB880 (FrogChoir)"

if read4($02A4C9) == $0DDB7522
  org $02A4C9 ; @hook module=Overworld name=Weather_OverworldTail kind=jml target=Weather_OverworldTail expected_m=8 expected_x=8 protected_size=4
    JML Weather_OverworldTail
  assert pc() == $02A4CD
endif
endif

pullpc

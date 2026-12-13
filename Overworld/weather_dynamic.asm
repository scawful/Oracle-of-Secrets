; =============================================================================
; Weather System — Phase 2 Lightweight Dynamic Weather
; (Bank $6D, $6DD400-$6DD7FF; scope: AFS scratchpad/handoffs/
;  weather_system_scope_2026-11-27.md, approved by scawful 2026-11-27)
;
; State (Core/symbols.asm, $7ECFF1-$7ECFF6):
;   Weather_Target   global ambient tier rolled on TimeState.Hours rollover
;   Weather_Current  effective tier for the current area (set on area load)
;   Weather_Source   0 = ambient, 1 = story (Part 0 storm / pre-clear Mire),
;                    2 = Song of Storms ($7EE00E != 0)
;   Weather_HoursLeft / Weather_LastHour / Weather_OverlaySubState
; Tiers: 0 = Clear, 1 = Overcast, 2 = Rain, 3 = Storm.
;
; How the sky changes:
;   - Weather_HourTick (JSL from TimeSystem_IncrementTime on a new hour) only
;     rolls Weather_Target. Nothing is redrawn mid-walk.
;   - Weather_CarryClearIfRain replaces Part0Storm_CarryClearIfStorm at the
;     ZSCustomOverworld overlay readers (ActivateSubScreen,
;     Overworld_ReloadSubscreenOverlay, docks subscreen). It resolves the
;     area's Source/Current there, so a new tier appears on the next area load
;     or screen transition and uses the existing rain overlay ($9F) and rain
;     SFX1 ($01) paths. Rain and Storm both use the vanilla rain overlay, which
;     already animates lightning and thunder. Alpine snow (tiers 2-3) selects
;     the Falling Snow overlay ($9D) without rain SFX or lightning/thunder.
;     Overcast carries no new visuals yet: the tier is tracked so a later pass
;     can add a tint without changing this state model.
;   - Weather_IsRainSfxActive replaces the $7EE00E-only checks in the
;     ZSCustomOverworld ambient-SFX restore and RainAnimation backup.
;   - Ambient weather never runs during the intro: it needs GameState >= 2 and
;     the Part 0 storm bit (StoryProgress2 bit 7) clear, outdoors ($1B = 0).
;   - Song of Storms (Items/ocarina.asm): playing it while ambient rain falls
;     dismisses that rain too and grants Weather_HoursLeft = 4 hours of sun.
;   - Weather_SwapSpriteID ($09C54F, Overworld_LoadSprites) swaps sprite IDs
;     from Weather_SpriteSwapTable only when ambient rain applies here and the
;     entry's required sheet is in the active SpriteBlockset
;     ($00DB57 + $0AA3 * 4). Scripts/Build/check_sprite_sheet_compat.py
;     validates every entry against all 192 OW areas x 3 phases.
; =============================================================================

!WEATHER_DYNAMIC_6D = 1

!WB_NONE      = 0 ; no ambient weather (Abyss, Sky, special OW, permanent-rain areas)
!WB_TEMPERATE = 1 ; Clear / Overcast / Rain / Storm
!WB_COASTAL   = 2 ; Clear / Overcast / Rain / Storm
!WB_ALPINE    = 3 ; Clear / Overcast / Falling Snow ($9D overlay on tiers 2-3, no rain SFX)
!WB_ARID      = 4 ; Clear / Overcast only
!WB_SHELTERED = 5 ; Clear / Overcast only (canopy keeps Lost Woods mist/sunbeams)

Weather_Bank6DDynamicStart:

; ---------------------------------------------------------
; Biome class per overworld area $00-$BF (192 bytes).
; Kalyxo light world $00-$3F follows the Song of Storms exclusions already
; in Items/ocarina.asm ($05-$07, $10, $18, $28, $29) and the Zora areas with
; their own rain ($2E, $2F). Abyss $40-$7F, special OW $80-$9F and the Lyra
; tail $A0-$BF stay NONE in Phase 2: the Lyra native overlay reader
; (Overworld/lyra_overlay_fix.asm) does not consult Weather yet.
; @table name=Weather_BiomeClass stride=1 count=192 fields=biome_class:u8 note="Biome class per overworld area $00-$BF"
Weather_BiomeClass:
  ;  $x0 $x1 $x2 $x3 $x4 $x5 $x6 $x7 $x8 $x9 $xA $xB $xC $xD $xE $xF
  db $01,$01,$01,$01,$01,$03,$03,$03,$01,$01,$01,$01,$01,$01,$01,$01 ; $00
  db $04,$01,$01,$01,$01,$01,$01,$01,$04,$01,$01,$01,$01,$01,$01,$01 ; $10
  db $01,$01,$01,$01,$01,$01,$01,$01,$05,$05,$01,$01,$01,$01,$00,$00 ; $20
  db $02,$02,$02,$02,$02,$01,$01,$01,$01,$01,$01,$01,$02,$01,$01,$01 ; $30
  db $00,$00,$00,$00,$00,$00,$00,$00,$00,$00,$00,$00,$00,$00,$00,$00 ; $40
  db $00,$00,$00,$00,$00,$00,$00,$00,$00,$00,$00,$00,$00,$00,$00,$00 ; $50
  db $00,$00,$00,$00,$00,$00,$00,$00,$00,$00,$00,$00,$00,$00,$00,$00 ; $60
  db $00,$00,$00,$00,$00,$00,$00,$00,$00,$00,$00,$00,$00,$00,$00,$00 ; $70
  db $00,$00,$00,$00,$00,$00,$00,$00,$00,$00,$00,$00,$00,$00,$00,$00 ; $80
  db $00,$00,$00,$00,$00,$00,$00,$00,$00,$00,$00,$00,$00,$00,$00,$00 ; $90
  db $00,$00,$00,$00,$00,$00,$00,$00,$00,$00,$00,$00,$00,$00,$00,$00 ; $A0
  db $00,$00,$00,$00,$00,$00,$00,$00,$00,$00,$00,$00,$00,$00,$00,$00 ; $B0
Weather_BiomeClassEnd:
assert Weather_BiomeClassEnd-Weather_BiomeClass == $C0, "Weather_BiomeClass must cover OW $00-$BF"

; ---------------------------------------------------------
; Rain sprite swaps. 4-byte entries, $FF-terminated:
;   db req_sheet, src_sprite, dst_sprite, min_tier
; req_sheet is a global sprite sheet ID (SpriteBlockset byte + $73) that must
; be loaded in the area's active spriteset; dst must draw from that sheet.
; min_tier: 2 = Rain, 3 = Storm. Validated by check_sprite_sheet_compat.py.
; @table name=Weather_SpriteSwapTable stride=4 terminator=$FF fields=req_sheet:u8,src_sprite:u8,dst_sprite:u8,min_tier:u8 note="Rain/storm overworld sprite swaps"
Weather_SpriteSwapTable:
  db $7F, $08, $0F, $02 ; Octorok -> Octoballoon (Slot 2 sheet $7F) in rain
  db $8B, $08, $0F, $02 ; Octorok -> Octoballoon (Slot 2 sheet $8B) in rain
  db $FF

; ---------------------------------------------------------
; Internal helpers: JSR, M=8 and X=8 unless noted, D=0. All state reads are
; long, so callers may run with any DBR.

; Reset garbage state (power-on WRAM) to Clear with a 4-hour first roll.
Weather_Validate:
{
  LDA.l Weather_Target : CMP.b #$04 : BCS .reset
  LDA.l Weather_Current : CMP.b #$04 : BCS .reset
  LDA.l Weather_Source : CMP.b #$03 : BCS .reset
  LDA.l Weather_HoursLeft : CMP.b #$07 : BCS .reset
  RTS
.reset
  LDA.b #$00
  STA.l Weather_Target : STA.l Weather_Current
  STA.l Weather_Source : STA.l Weather_OverlaySubState
  LDA.b #$04 : STA.l Weather_HoursLeft
  LDA.b #$FF : STA.l Weather_LastHour
  RTS
}

; C=1 when ambient weather may apply here: outdoors, Kalyxo/overworld area,
; past the intro (GameState >= 2) and no Part 0 storm bit.
Weather_AmbientEligible:
{
  LDA.b $1B : BNE .no
  LDA.b $8A : CMP.b #$C0 : BCS .no
  LDA.l GameState : CMP.b #$02 : BCC .no
  LDA.l StoryProgress2 : BMI .no ; bit 7 = !Story2_Part0Storm
  SEC
  RTS
.no
  CLC
  RTS
}

; Out: A = Weather_Target clamped by the biome of $8A (0 when ineligible).
Weather_ComputeAmbient:
{
  JSR Weather_AmbientEligible : BCC .clear
  LDX.b $8A
  LDA.l Weather_BiomeClass, X : TAX
  LDA.l Weather_Target
  CPX.b #!WB_NONE : BEQ .clear
  CPX.b #!WB_ARID : BEQ .cap_overcast
  CPX.b #!WB_SHELTERED : BEQ .cap_overcast
  RTS ; TEMPERATE / COASTAL / ALPINE keep the full tier
.cap_overcast
  CMP.b #$02 : BCC +
    LDA.b #$01
  +
  RTS
.clear
  LDA.b #$00
  RTS
}

; Sets Weather_Source / Weather_Current for the current area (implementation in $6DDF00 slice).
Weather_ResolveEffective:
  JMP Weather_ResolveEffective_Bank6D

; C=1 when the resolved ambient tier shows rain here (not story, not Song of
; Storms, which keep their own paths).
Weather_IsAmbientRainHere:
{
  LDA.l $7EE00E : BNE .no
  LDA.l Weather_Source : BNE .no
  JSR Weather_AmbientEligible : BCC .no
  LDA.l Weather_Current : CMP.b #$02 : BCC .no
  LDX.b $8A
  LDA.l Weather_BiomeClass, X
  CMP.b #!WB_TEMPERATE : BEQ .yes
  CMP.b #!WB_COASTAL : BEQ .yes
.no
  CLC
  RTS
.yes
  SEC
  RTS
}

; C=1 when the resolved ambient tier shows falling snow here (Alpine tiers 2-3,
; not story, not Song of Storms).
Weather_IsAmbientSnowHere:
{
  LDA.l $7EE00E : BNE .no
  LDA.l Weather_Source : BNE .no
  JSR Weather_AmbientEligible : BCC .no
  LDA.l Weather_Current : CMP.b #$02 : BCC .no
  LDX.b $8A
  LDA.l Weather_BiomeClass, X
  CMP.b #!WB_ALPINE : BEQ .yes
.no
  CLC
  RTS
.yes
  SEC
  RTS
}

; A = global sheet ID. C=1 when it is one of the 4 sheets of the active
; overworld spriteset (SpriteBlockset $00DB57 + $0AA3 * 4). Keeps X.
Weather_IsSheetLoaded:
{
  PHX
  SEC : SBC.b #$73
  PHA
  LDA.l $7E0AA3 : CMP.b #$90 : BCS .no
  REP #$30
  AND.w #$00FF : ASL A : ASL A : TAX
  SEP #$20
  LDA.l $00DB57+0, X : CMP.b $01, S : BEQ .yes
  LDA.l $00DB57+1, X : CMP.b $01, S : BEQ .yes
  LDA.l $00DB57+2, X : CMP.b $01, S : BEQ .yes
  LDA.l $00DB57+3, X : CMP.b $01, S : BEQ .yes
.no
  SEP #$30
  PLA : PLX
  CLC
  RTS
.yes
  SEP #$30
  PLA : PLX
  SEC
  RTS
}

; ---------------------------------------------------------
; Public long entries.

; Overlay readers (replaces Part0Storm_CarryClearIfStorm in ZSCustomOverworld).
; C=0 when it rains here (story, Song of Storms or ambient), C=1 otherwise.
; When ambient Alpine snow (tiers 2-3) is active, returns C=1 (no rain SFX/$9F)
; and selects the Falling Snow overlay ($009D) in X for Overworld_ReloadSubscreenOverlay.
; Keeps the caller's M/X and Y (and X except on Alpine snow); clobbers A.
Weather_CarryClearIfRain:
{
  PHP
  REP #$10
  PHX : PHY
  SEP #$30
  JSR Weather_ResolveEffective
  LDA.l Weather_Source : BEQ .check_ambient
    ; Tier 1 (Overcast) keeps rain overlay/SFX off; Tiers 2-3 (Rain/Storm) rain.
    LDA.l Weather_Current : CMP.b #$02 : BCS .rain
    BRA .not_rain
  .check_ambient
  JSR Weather_IsAmbientRainHere : BCS .rain
  JSR Weather_IsAmbientSnowHere : BCC .not_rain
    REP #$10
    PLY : PLX
    LDX.w #$009D
    PLP
    SEC
    RTL
  .not_rain
  REP #$10
  PLY : PLX
  PLP
  SEC
  RTL
.rain
  REP #$10
  PLY : PLX
  PLP
  CLC
  RTL
}

; Rain SFX restore / RainAnimation backup (replaces LDA.l $7EE00E checks).
; C=1 when Song of Storms or ambient rain is active here. Keeps M/X, X, Y.
Weather_IsRainSfxActive:
{
  PHP
  REP #$10
  PHX : PHY
  SEP #$30
  LDA.l $7EE00E : BNE .yes
  JSR Weather_IsAmbientRainHere : BCS .yes
  REP #$10
  PLY : PLX
  PLP
  CLC
  RTL
.yes
  REP #$10
  PLY : PLX
  PLP
  SEC
  RTL
}

; Song of Storms: C=1 when ambient rain falls here (dismissable).
Weather_IsAmbientRainHere_Long:
{
  PHP
  REP #$10
  PHX : PHY
  SEP #$30
  JSR Weather_IsAmbientRainHere
  REP #$10
  PLY : PLX
  BCS .yes
  PLP
  CLC
  RTL
.yes
  PLP
  SEC
  RTL
}

; Song of Storms summon check. C=1 allowed. Light world areas use the biome
; table (same set as the old hardcoded list: alpine, arid, sheltered and the
; Zora permanent-rain areas refuse). Areas $40+ keep the old behavior
; (allowed): Sky cloud bridges depend on Song of Storms there.
Weather_CanSummonHere:
{
  PHP
  SEP #$30
  PHX
  LDA.b $8A : CMP.b #$40 : BCS .yes
  TAX
  LDA.l Weather_BiomeClass, X
  CMP.b #!WB_TEMPERATE : BEQ .yes
  CMP.b #!WB_COASTAL : BEQ .yes
  PLX
  PLP
  CLC
  RTL
.yes
  PLX
  PLP
  SEC
  RTL
}

; Song of Storms summoned: Song owns the sky until dismissed.
Weather_OnSongSummon:
{
  PHP
  SEP #$20
  LDA.b #$02 : STA.l Weather_Source
  LDA.b #$03 : STA.l Weather_Current
  PLP
  RTL
}

; Song of Storms dismissed (Song rain or ambient rain): guaranteed sunny
; grace window of 4 in-game hours.
Weather_OnSongDismiss:
{
  PHP
  SEP #$20
  LDA.b #$00
  STA.l Weather_Target : STA.l Weather_Current : STA.l Weather_Source
  LDA.b #$04 : STA.l Weather_HoursLeft
  PLP
  RTL
}

; New in-game hour (JSL from TimeSystem_IncrementTime). Rolls the global
; ambient tier when its timer runs out. Story / Song of Storms ownership
; (as resolved at the last area load) pauses the ambient cycle.
; Keeps M/X, X and Y; clobbers A.
Weather_HourTick:
{
  PHP
  REP #$10
  PHX : PHY
  SEP #$30
  JSR Weather_Validate
  LDA.l TimeState.Hours : CMP.l Weather_LastHour : BEQ .done
  STA.l Weather_LastHour
  LDA.l Weather_Source : BNE .done
  LDA.l Weather_HoursLeft : BEQ .roll
  DEC A : STA.l Weather_HoursLeft : BNE .done
  .roll
  JSR Weather_Random
  AND.b #$1F
  LDX.b #$00 : CMP.b #19 : BCC .set  ; Clear    19/32 ~ 59%
  INX        : CMP.b #25 : BCC .set  ; Overcast  6/32 ~ 19%
  INX        : CMP.b #30 : BCC .set  ; Rain      5/32 ~ 16%
  INX                                ; Storm     2/32 ~  6%
  .set
  TXA : STA.l Weather_Target
  ; HoursLeft = base + random 0..spread: Clear 3-6, Overcast 2-4,
  ; Rain 1-3, Storm 1-2.
  JSR Weather_Random
  AND.b #$03
  CMP.l .spread, X : BCC +
    LDA.l .spread, X
  +
  CLC : ADC.l .base, X
  STA.l Weather_HoursLeft
  .done
  REP #$10
  PLY : PLX
  PLP
  RTL

.base   db 3, 2, 1, 1
.spread db 3, 2, 2, 1
}

; A = vanilla GetRandomInt ($0DBA71). It reads PPU counters with absolute
; addressing, so run it with DBR = $00. Keeps X/Y.
Weather_Random:
{
  PHB
  LDA.b #$00 : PHA : PLB
  JSL GetRandomInt
  PLB
  RTS
}

; ---------------------------------------------------------
; Overworld_LoadSprites ($09C54F): replaces LDA ($00),Y : LDX.b $05.
; Entry/exit: M=8, X=16, Y = list index at the sprite ID byte, DBR = list bank.
; Swaps the sprite ID before it is written to the $7FDF80 load grid.
Weather_SwapSpriteID:
{
  LDA ($00), Y
  PHA            ; sprite ID (4,S after PHY/PHP)
  PHY
  PHP
  SEP #$30
  JSR Weather_ResolveEffective
  JSR Weather_IsAmbientRainHere : BCC .keep
  LDX.b #$00
  .scan
    LDA.l Weather_SpriteSwapTable, X : CMP.b #$FF : BEQ .keep
    LDA.l Weather_SpriteSwapTable+1, X : CMP.b $04, S : BNE .next
    LDA.l Weather_Current : CMP.l Weather_SpriteSwapTable+3, X : BCC .next
    LDA.l Weather_SpriteSwapTable, X
    JSR Weather_IsSheetLoaded : BCC .next
      LDA.l Weather_SpriteSwapTable+2, X : STA.b $04, S
      BRA .keep
  .next
    INX #4
    BRA .scan
  .keep
  PLP
  PLY
  PLA
  LDX.b $05
  RTL
}

Weather_Bank6DDynamicEnd:

pushpc
org $6DDF00 ; @manifest-org-bank=$6D
; Same-bank ($6D) resolver & 4-stage Part 0 weather helpers.
Weather_ResolveEffective_Bank6D:
{
  JSR Weather_Validate
  JSL Part0Storm_CarryClearIfStorm : BCS .not_p0 ; keeps M/X and X
    LDA.b #$01 : STA.l Weather_Source
    LDY.b $8A : CPY.b #$40 : BCS .storm_tier3
      LDA.l Part00Flags : AND.b #!Part00_CaveExited : BEQ .storm_tier3
        LDA.b #$02
        BRA .store_p0
    .storm_tier3
    LDA.b #$03
    .store_p0
    STA.l Weather_Current
    BRA .tag
  .not_p0
  LDA.b $8A : CMP.b #$70 : BNE .not_mire
  LDA.l Pool_EnableRainMireEvent : BEQ .not_mire
  LDA.l $7EF2F0 : AND.b #$20 : BEQ .story ; Misery Mire not yet opened
  .not_mire
  LDA.l $7EE00E : BEQ .check_overcast
    LDA.b #$02 : BRA .forced
  .check_overcast
  ; Tier 1 Overcast: !Story2_Part0Storm + $8A < $40 + BoatExited && !HoronReached
  LDA.l StoryProgress2 : BPL .ambient
  LDA.b $8A : CMP.b #$40 : BCS .ambient
  LDA.l Part00Flags
  AND.b #(!Part00_BoatExited|!Part00_HoronReached)
  CMP.b #!Part00_BoatExited : BNE .ambient
    LDA.b #$01 : STA.l Weather_Source : STA.l Weather_Current
    BRA .tag
  .story
  LDA.b #$01
  .forced
  STA.l Weather_Source
  LDA.b #$03 : STA.l Weather_Current
  BRA .tag
  .ambient
  LDA.b #$00 : STA.l Weather_Source
  JSR Weather_ComputeAmbient : STA.l Weather_Current
  .tag
  ; Sync tag: Source in bits 4-5, Current in bits 0-1 (debug/readback).
  LDA.l Weather_Source : ASL #4 : ORA.l Weather_Current
  STA.l Weather_OverlaySubState
  RTS
}

Weather_ResolveEffective_Long:
{
  PHP
  REP #$10
  PHX : PHY
  SEP #$30
  JSR Weather_ResolveEffective
  REP #$10
  PLY : PLX
  PLP
  RTL
}
assert pc() <= $6DE000, "weather_dynamic.asm Bank $6D overflow crossed $6DE000"
pullpc

; Bank $6C ($6C8700..$6C87FF, 256 B in verified empty gap $6C831F..$6C87FF):
; Tier 1 single-voice (Voice 7) biome & night ambient soundscape router.
; Called from Weather_OverworldTail (M=8, X=8, DBR=$02). Preserves X, Y, DBR.
pushpc
org $6C8700 ; @manifest-org-bank=$6C
Weather_UpdateBiomeAmbiance_Long:
{
  LDA.b $10 : CMP.b #$09 : BNE .done_early
  LDA.b $1B : BNE .done_early
  LDA.b $11 : BNE .done_early
  LDA.l GameState : CMP.b #$02 : BCC .done_early
  LDA.l StoryProgress2 : BMI .done_early
  LDA.l $7EE00E : BNE .done_early
  LDA.l Weather_Current : CMP.b #$02 : BCS .done_early
  LDA.w $012D : BNE .done_early

  ; Only manage idle ($00), silence ($05), or our own Tier 1 ambient loops ($1A/$1C/$1D/$1F).
  LDA.w $0131
  BEQ .can_manage
  CMP.b #$05 : BEQ .can_manage
  CMP.b #$1A : BEQ .can_manage
  CMP.b #$1C : BEQ .can_manage
  CMP.b #$1D : BEQ .can_manage
  CMP.b #$1E : BEQ .can_manage
  CMP.b #$1F : BEQ .can_manage
.done_early
  RTL

.can_manage
  LDA.b $8A
  CMP.b #$C0 : BCS .want_silence
  CMP.b #$A0 : BCS .want_surf           ; Lyra Sea ($A0..$BF)
  CMP.b #$80 : BCS .want_silence        ; Special OW ($80..$9F)
  CMP.b #$40 : BCS .want_cavern         ; Eon Abyss ($40..$7F)
  PHX
  TAX
  LDA.l Weather_BiomeClass, X
  PLX
  CMP.b #!WB_COASTAL : BEQ .want_surf
  CMP.b #!WB_ALPINE : BEQ .want_wind
  CMP.b #!WB_TEMPERATE : BEQ .check_night
  CMP.b #!WB_SHELTERED : BNE .want_silence
.check_night
  LDA.l TimeState.Hours
  CMP.b #20 : BCS .want_crickets
  CMP.b #5 : BCS .want_silence
.want_crickets
  LDA.b #$1C : BRA .apply               ; !AmbientSfx_NightCricket
.want_surf
  LDA.b #$1A : BRA .apply               ; !AmbientSfx_OceanSurf
.want_wind
  LDA.b #$1D : BRA .apply               ; !AmbientSfx_AlpineWind
.want_cavern
  LDA.b #$1F : BRA .apply               ; !AmbientSfx_CavernHum
.want_silence
  LDA.b #$05

.apply
  CMP.w $0131 : BEQ .done
  CMP.b #$05 : BNE .queue
    ; Smoothly fade out our active ambient loop ($80 -> 1.1s fade to $05)
    LDA.w $0131 : BEQ .done
    LDA.b #$80
.queue
  STA.w $012D
.done
  RTL
}

; Called via JSL from Weather_UnderworldRainSFX on underworld room load when
; Weather_IsBoatRain is clear. Entry/exit: M=8, X/Y/DBR preserved, D=0.
Weather_UnderworldAmbientSFX_Long:
{
  LDA.l GameState : CMP.b #$02 : BCC .done
  LDA.l $7E012D : BNE .done
  LDA.l $7E0131
  BEQ .can_manage
  CMP.b #$05 : BEQ .can_manage
  CMP.b #$1E : BEQ .can_manage
  RTL

.can_manage
  LDA.l $7E040C                          ; DUNGEON ID
  BEQ .want_drips                        ; $00 = Sewers
  CMP.b #$0A : BEQ .want_drips           ; $0A = D2 Tail Palace (Swamp)
  CMP.b #$12 : BEQ .want_drips           ; $12 = D6 Ice Palace
  CMP.b #$16 : BEQ .want_drips           ; $16 = D4 Zora Temple
  ; Not a damp dungeon: fade out drips if they were active
  LDA.l $7E0131 : CMP.b #$1E : BNE .done
  LDA.b #$80 : STA.l $7E012D
  RTL

.want_drips
  LDA.l $7E0131 : CMP.b #$1E : BEQ .done
  LDA.b #$1E : STA.l $7E012D             ; !AmbientSfx_DungeonDrips
.done
  RTL
}
assert pc() <= $6C8800, "Weather_UpdateBiomeAmbiance_Long overran Bank $6C ($6C8700..$6C87FF)"
pullpc

pushpc
assert read4($09C54F) == $05A600B1, "Overworld_LoadSprites sprite-ID read at $09C54F moved"
org $09C54F ; @hook module=Overworld name=Weather_SwapSpriteID kind=jsl target=Weather_SwapSpriteID expected_m=8 expected_x=16 protected_size=4
  JSL Weather_SwapSpriteID
assert pc() == $09C553
pullpc

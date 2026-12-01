; =========================================================
; Part 0 storm (!ENABLE_PART0_STORM)
;
; One saved story bit drives the Part 0 weather: the rain overlay, the rain
; sound and the dimmed world map. scawful's ruling (2026-09-25): keep the
; rain; a sunny first morning is wrong for this opening.
;
;   Bit:   StoryProgress2 ($7EF3C6) bit 7, !Story2_Part0Storm (Core/sram.asm).
;   Set:   HouseTag_WakeUpPlayer (Dungeons/custom_tag.asm), new-game wake-up.
;   Clear: Part0Storm_EndIfBackOnKalyxo, when Link is back on Kalyxo after
;          the Abyss: storm bit set, Story2_KydrogEncounter set (Kydrog's
;          banishment, Sprites/Bosses/kydrog.asm) and saved world
;          $7EF3CA = $00 (light world): the first light world arrival
;          after the banishment, whatever the exit. Primary intro escape is
;          Girl Maku on $5A -> LW $2A (AbyssIntro_ReturnHome_Step sets
;          SavedWorld=$00; decisions.org 2026-11-22). MirrorWarp_Initialize
;          $02B236 and DW $6A pads also clear it. Checked by every reader
;          below, so any route back (portal, continue in the light world)
;          ends the storm. A failed warp (mirror bonk) also ends it; no
;          visible effect, since the storm never shows in the Abyss.
;          Playtest 2026-09-26 (scawful): "rain dismisses when we meet
;          farore" - the storm now lasts through the Farore beat and the
;          Abyss and ends when Link is back on Kalyxo.
;
; The storm is Kalyxo weather: no rain overlay, rain sound or dim map in the
; Abyss (areas $40-$7F) or Special Overworld ($80-$BF). Readers check $8A < $40.
;
; Readers (all replace a "GameState < 2" check):
;   - Overworld_ReloadSubscreenOverlay, ActivateSubScreen
;     (Overworld/ZSCustomOverworld.asm): rain overlay $9F, SFX1 $01.
;   - Overworld_ScrollTransition step 4 ($02AC12): skips
;     Overworld_SetFixedColorAndScroll ($0BFE70) only while the Part 0 storm is
;     active on Kalyxo, decoupling from GameState < 2.
;   - AdjustOverworldAmbiance ($02C4B6): every light world area gets the rain
;     ambience nibble, so area transitions, map exit and bird travel
;     (LoadAmbientSound) keep playing rain. The music nibble is unchanged.
;   - WorldMap_FadeOut ($0ABA04): half-blended dark map ($99=$80, $9A=$61).
;     Map exit runs Overworld_ReloadSubscreenOverlay, which restores rain.
; Interiors stay silent: UnderworldAdjustRainSFX ($02838C) keeps the 09-14
; patch in Overworld/overworld.asm (scawful ruling 2026-09-25).
;
; Included from Overworld/overworld.asm (bank $34 free space) only when the
; flag is on.
; =========================================================

; ---------------------------------------------------------
; Carry clear while the storm is active here, set otherwise.
; Active = storm bit set and the current area is on Kalyxo Light World ($8A < $40).
; Excludes both Eon Abyss ($40-$7F) and Special Overworld ($80-$BF) so Sky/Lyra
; overlay reloads and ActivateSubScreen never inherit Kalyxo Part 0 rain.
; Ends the storm first if Link is back on Kalyxo after the Abyss.
; Replaces "LDA.l GameState : CMP.b #$02" in front of a vanilla BCS, so the
; storm takes the old "GameState < 2" path. Clobbers A (low byte).
; Keeps the caller's M/X and X. DB is not used.
; !Part00_BoatExited (Part00Flags bit 5) is defined in Core/sram.asm.
Part0Storm_CarryClearIfStorm:
{
  PHP
  REP #$10
  PHX
  SEP #$20
  JSR Part0Storm_EndIfBackOnKalyxo
  LDA.b $8A : CMP.b #$40 : BCS .no_storm
  LDA.l StoryProgress2 : BPL .no_storm ; bit 7 = !Story2_Part0Storm
  LDA.l Part00Flags : AND.b #!Part00_BoatExited : BNE .no_storm
    PLX
    PLP
    CLC
    RTL
  .no_storm
  PLX
  PLP
  SEC
  RTL
}

; ---------------------------------------------------------
; AdjustOverworldAmbiance tail ($02C4B6, M=8 X=16).
; Replaced code: LDA.b $00 : STA.l !OverworldMusicCache+!OverworldMusicSpecialIndex.
; Marks !Part00_BoatExited on exiting boat cabin ($00E9 -> OW $30, Module $08)
; so outdoor rain clears across $30 -> $32 -> $2A -> $80 while keeping
; !Story2_Part0Storm intact for progression/edge guards until post-Kydrog return.
Part0Storm_AdjustAmbience:
if defined("WEATHER_SYSTEM_6D")
  ; Host full 4-stage intro ambience logic in Bank $6D ($6DDC00) so Bank $34
  ; gains >100 B of free space before Wayward_Bank34 ($34BC00).
  JML Weather_AdjustAmbience_Long
else
{
  PHP
  SEP #$20
  REP #$10
  LDA.b $00 : STA.l !OverworldMusicCache+!OverworldMusicSpecialIndex
  JSR Part0Storm_EndIfBackOnKalyxo
  LDA.l StoryProgress2 : BPL .done ; bit 7 = !Story2_Part0Storm
  LDA.l Part00Flags : AND.b #!Part00_BoatExited : BNE .strip_and_done

  ; Boat cabin ($00E9) exit -> Harbor ($30) in Module $08 clears visual/audio rain.
  LDA.b $10 : CMP.b #$08 : BNE .fill_rain
  LDA.b $8A : CMP.b #$30 : BNE .fill_rain
  LDX.b $A0 : CPX.w #$00E9 : BNE .fill_rain
    LDA.l Part00Flags : ORA.b #!Part00_BoatExited : STA.l Part00Flags
  .strip_and_done
    JSR Part0Storm_StripRainCache
    BRA .village_done

  .fill_rain
    LDX.w #!OverworldMusicLightCount-1
    .next_area
      LDA.l !OverworldMusicCache, X : AND.b #$0F : ORA.b #$10 : STA.l !OverworldMusicCache, X
    DEX : BPL .next_area
  .done
  ; $02C326 (Wayward $23 phase 0) holds $17 (Kakariko $07). Keep Wayward Village
  ; ($23/$24/$2B/$2C) on intro/rain music ($03) while GameState < 2 (and before
  ; boat exit, which takes .strip_and_done directly to .village_done).
  LDA.l GameState : CMP.b #$02 : BCS .village_done
    LDX.w #$0023 : JSR .force_village_pair ; $23, $24
    LDX.w #$002B : JSR .force_village_pair ; $2B, $2C
  .village_done
  PLP
  RTL

  .force_village_pair
    JSR .force_village_rain
    INX
  .force_village_rain
    LDA.l !OverworldMusicCache, X : TAY
    AND.b #$0F : CMP.b #$07 : BNE +
      TYA : EOR.b #$04 ; $07 -> $03 (!Song_Rain), preserving high SFX nibble
      STA.l !OverworldMusicCache, X
    +
    RTS
}
endif

; ---------------------------------------------------------
; Back on Kalyxo after the Abyss: clear the storm bit and strip the rain
; nibble from the light world ambience table, so the next area transition
; does not restart the rain sound.
; Needs M=8, X=16. Clobbers A and X (never Y). Local (JSR) helper.
Part0Storm_EndIfBackOnKalyxo:
{
  LDA.l StoryProgress2 : BPL .done ; bit 7 = !Story2_Part0Storm
  AND.b #!Story2_KydrogEncounter : BEQ .done
  LDA.l SavedWorld : BEQ .clear_and_strip
  .done
  RTS
.clear_and_strip
  LDA.l StoryProgress2 : AND.b #$FF^!Story2_Part0Storm : STA.l StoryProgress2
}

; Shared helper (M=8, X=16): strips $10 (storm) and $30 (light rain) SFX
; nibbles from LW cache $00-$3F. Preserves Y.
Part0Storm_StripRainCache:
{
  LDX.w #!OverworldMusicLightCount-1
  .next_area
    LDA.l !OverworldMusicCache, X : AND.b #$F0
    CMP.b #$10 : BEQ .strip_sfx
    CMP.b #$30 : BNE .keep_area
    .strip_sfx
      LDA.l !OverworldMusicCache, X : AND.b #$0F : STA.l !OverworldMusicCache, X
    .keep_area
  DEX : BPL .next_area
  RTS
}

pushpc

; Overworld_ScrollTransition step 4: LDA.l $7EF3C5 : CMP.b #$02 (6 bytes),
; BCS at $02AC18 kept. Decouples Overworld_SetFixedColorAndScroll ($0BFE70)
; skip from GameState < 2 so Farore's GameState = 2 keeps the active storm
; consistent while non-storm / Abyss / Special OW transitions run $0BFE70.
assert read4($02AC12) == $7EF3C5AF && read2($02AC16) == $02C9, "Overworld_ScrollTransition storm skip moved"
org $02AC12 ; @hook module=Overworld name=Part0Storm_ScrollSkip kind=jsl target=Part0Storm_CarryClearIfStorm expected_m=8 expected_x=8
  JSL Part0Storm_CarryClearIfStorm : NOP #2
assert pc() == $02AC18

; AdjustOverworldAmbiance: LDA.b $00 : STA.l !OverworldMusicCache+!OverworldMusicSpecialIndex (6 bytes).
org $02C4B6 ; @hook module=Overworld name=Part0Storm_AdjustAmbience kind=jsl target=Part0Storm_AdjustAmbience expected_m=8 expected_x=16
  JSL Part0Storm_AdjustAmbience : NOP #2
assert pc() == $02C4BC

; WorldMap_FadeOut: LDA.l $7EF3C5 : CMP.b #$02 (6 bytes), BCS at $0ABA0A kept.
org $0ABA04 ; @hook module=Overworld name=Part0Storm_MapTint kind=jsl target=Part0Storm_CarryClearIfStorm expected_m=8 expected_x=8
  JSL Part0Storm_CarryClearIfStorm : NOP #2
assert pc() == $0ABA0A

pullpc

print  "End of storm.asm                  ", pc

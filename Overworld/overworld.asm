; Overworld.asm

incsrc "Overworld/music_cache.asm"
incsrc "Overworld/aux_palette_extension.asm"
incsrc "Overworld/oosv_overlays.asm"
; Gated: writes vanilla ow_aux[18]/[19] + ow_animated[11], which palette set $17
; (Eon Abyss $4B/$4C/$4D/$53/$54/$55) also reads (80k+ px recolor per map).
; minish_village_sheets.asm feeds the sheet $58 repoint gated in Core/gfx_sheet_table.asm.
; Move to Overworld Palette Extension slots before enabling (2026-12-08).
if !ENABLE_MINISH_WORLD_CONTENT == 1
incsrc "Overworld/minish_village_palette.asm"
incsrc "Overworld/minish_village_sheets.asm"
endif

; Random chance of hearts, small magic jars, and bombs from bushes instead of guards/excess rupees/retired bush stal
; Table: Overworld_SubstituteAlternateSecret.secret_index ($1AFBBB-$1AFBC2 LW, $1AFBC3-$1AFBCA DW)
; Prize masks for slots 2, 4, 6 (LW) and 8, 10, 12, 14 (DW) are $00, so small magic ($0C -> Sprite $DF),
; hearts ($0B), and DW 1-bomb ($05 -> Sprite $DC) drop on all overworld screens.
assert read1($1AFBBD) == $01 && read1($1AFBC1) == $01, "LW bush drop table moved"
assert read1($1AFBC5) == $01 && read1($1AFBC9) == $01, "DW bush drop table moved"
assert read1($1AFBCD) == $00 && read1($1AFBD1) == $00, "LW bush drop mask moved"
assert read1($1AFBD5) == $00 && read1($1AFBD9) == $00, "DW bush drop mask moved"
assert read1($1AFBCF) == $02, "LW bush heart mask moved"
assert read1($1AFBC3) == $10 && read1($1AFBD3) == $10, "DW bush stal slot/mask moved"
org $1AFBBD : db $0C ; Small Magic (LW slot 2) ; @hook module=Overworld kind=data protected_size=1 name=BushDropSmallMagicLW2
org $1AFBBF : db $0B ; Heart Index
org $1AFBC1 : db $0C ; Small Magic (LW slot 6) ; @hook module=Overworld kind=data protected_size=1 name=BushDropSmallMagicLW6
org $1AFBC3 : db $05 ; 1 Bomb (DW slot 8, replaces retired Bush Stal) ; @hook module=Overworld kind=data protected_size=1 name=BushDropBombDW8
org $1AFBC5 : db $0C ; Small Magic (DW slot 10) ; @hook module=Overworld kind=data protected_size=1 name=BushDropSmallMagicDW10
org $1AFBC7 : db $0B ; Heart Index
org $1AFBC9 : db $0C ; Small Magic (DW slot 14) ; @hook module=Overworld kind=data protected_size=1 name=BushDropSmallMagicDW14
org $1AFBCF : db $00 ; Unblock LW Heart (slot 4) ; @hook module=Overworld kind=data protected_size=1 name=BushDropHeartMaskLW
org $1AFBD3 : db $00 ; Unblock DW 1 Bomb (slot 8) ; @hook module=Overworld kind=data protected_size=1 name=BushDropBombMaskDW8
org $1AFBD7 : db $00

; Boat rooms ($00AB/$00E9) play muffled indoor rain SFX during the Part 0
; storm; other interiors keep the old no-write behavior (scawful, 2026-09-25
; & 2026-11-27).
pushpc
; Phase 2 dynamic weather: $6DD400-$6DD77F (after GlaciaWitches, before
; Wayward_CheckR7Doors_Long at $6DD780; check_org_overlap guards boundaries).
org $6DD400 ; @manifest-org-bank=$6D
incsrc "Overworld/weather_dynamic.asm"
assert pc() <= $6DD780, "Overworld/weather_dynamic.asm exceeded Bank $6D slice ($6DD400-$6DD77F)"
org $6DD800 ; @manifest-org-bank=$6D
incsrc "Overworld/weather_system.asm"
assert pc() <= $6DD880, "Overworld/weather_system.asm exceeded Bank $6D slice ($6DD800-$6DD87F)"
pullpc
org $02838C ; @hook module=Overworld name=Weather_UnderworldRainSFX kind=jml target=Weather_UnderworldRainSFX expected_m=8 expected_x=8 protected_size=6
  JML Weather_UnderworldRainSFX : NOP #2
assert pc() == $028392

; Phase-00 outdoor ambience still comes from LightWorldAmbiance, independently
; of Pool_EnableBeginningRain. Its high nibble is SFX1; preserve the base ROM's
; low music nibble and replace rain ($1) with explicit silence ($5), not $0.
; @source usdasm/bank_02.asm:LightWorldAmbiance, AdjustOverworldAmbiance
; Only the intro table changes; later phases, Mire, and Song of Storms remain.
org $02C316 : db (read1($02C316)&$0F)|$50 ; Area $13: Kalyxo Castle ; @hook module=Overworld kind=data name=IntroAmbience02C316
org $02C317 : db (read1($02C317)&$0F)|$50 ; Area $14: Kalyxo Castle ; @hook module=Overworld kind=data name=IntroAmbience02C317
org $02C31E : db (read1($02C31E)&$0F)|$50 ; Area $1B: Kalyxo Castle ; @hook module=Overworld kind=data name=IntroAmbience02C31E
org $02C31F : db (read1($02C31F)&$0F)|$50 ; Area $1C: Kalyxo Road ; @hook module=Overworld kind=data name=IntroAmbience02C31F
org $02C326 : db (read1($02C326)&$0F)|$50 ; Area $23: Wayward Village ; @hook module=Overworld kind=data name=IntroAmbience02C326
org $02C327 : db (read1($02C327)&$0F)|$50 ; Area $24: Wayward Village ; @hook module=Overworld kind=data name=IntroAmbience02C327
org $02C32E : db (read1($02C32E)&$0F)|$50 ; Area $2B: Wayward Village ; @hook module=Overworld kind=data name=IntroAmbience02C32E
org $02C32F : db (read1($02C32F)&$0F)|$50 ; Area $2C: Wayward Village ; @hook module=Overworld kind=data name=IntroAmbience02C32F

; RoomTag_GanonDoor
; Replace SprState == 04 -> .exit
org $01C769 : LDA.w SprState, X : CMP.b #$02

; OW $4D (DW Lava Lands / Lupo north) sprite graphics set ($00:FA41 + $80 + $4D = $00:FB0E, PC $007B0E):
; Switch $19 (slots $89/$80/$8B/$83) -> $04 (slots $BB/$BC/$7F/$84) so Phase 1 Octorok $08
; gets Slot 2 sheet $7F AND Phase 2 Collectible $52 at (27,5) gets Slot 3 sheet $84
; ($00:FB0E is shared across DW phases 1 & 2, so $24's Slot 2 $BF would break Phase 1 Octorok).
assert read1($00FB0E) == $19 || read1($00FB0E) == $04, "OW $4D spr_gfx byte at $00FB0E drifted"
org $00FB0E : db $04 ; @hook module=Overworld kind=data protected_size=1 name=Lupo4DSprGfx00FB0E

; Credits_LoadNextScene_Overworld: Oracle scenes (Overworld/credits_scenes.asm)

; =========================================================
; Special Area Properties
;
; Vanilla Overworld_CheckForSpecialOverworldTrigger ($0EDE49) compares the
; top-left Tile8 char (AND $01FF) of the Tile16 under Link (X+8, Y+12) with
; these tables. Derive the OW $2A entry from the base ROM's ZScream Map16
; dictionary ($3D8000) so a sheet repack cannot silently break the walk-in
; (the 2026-11-27 ow-gfx-phase2 landing moved the old door char $01EF ->
; $01EE).
!MakuArchTriggerChar #= read2($3D8000+($0247*8))&$01FF
assert !MakuArchTriggerChar == $01EE || !MakuArchTriggerChar == $01EF, "OW $2A Maku door Tile16 $0247 lost its door Tile8"

org $0EDE29
{
  ; corresponding warp types that lead to special overworld areas
  ; Row 1: the OW $17 Korok door tree (Tile16 $0247 at (26,7)) is the Glade-style
  ; door to Korok Cove ($81). It replaces the dead $01EF/$0018 row: no OW $18 Tile16
  ; carries $01EF since the 11-27 repack, and the $18 door tree is now the
  ; dungeon-style Root Nexus entrance (Overworld/entrances.asm, Ent $87).
  dw !MakuArchTriggerChar, !MakuArchTriggerChar, $00AD, $00B9

  ; Retire the legacy cemetery-water -> Zora Falls entry (exit $0182) and
  ; Zora-waterfall stair -> Triforce entry (exit $0189). Oracle uses $81 for
  ; Korok Cove, entered through the $17 door above; cemetery $00AD water and
  ; Cove $00B9 stairs are ordinary terrain. Impossible areas disable only
  ; those entry rows; the Cove return table remains separate and unchanged.
  dw $002A, $0017, $FFFF, $FFFF

  ; Direction Link will face when he enters the special area
  dw $0008, $0008, $0008, $0008

  ; Exit room IDs, not map numbers. $0181 also resolves to $80 (Tree House).
  ; The $17 tree uses Cove exit #77 ($0182 -> $81). Row 2 stays disabled.
  dw $0180, $0182, $0182, $0189
}

; =========================================================

incsrc "Overworld/lost_woods.asm"
%log_end("Overworld/lost_woods.asm", !LOG_OVERWORLD)

org $348000 ; Free space
pushpc
incsrc "Overworld/time_system.asm"
%log_end("Overworld/time_system.asm", !LOG_OVERWORLD)

incsrc "Overworld/overlays.asm"
%log_end("Overworld/overlays.asm", !LOG_OVERWORLD)

incsrc "Overworld/entrances.asm"
%log_end("Overworld/entrances.asm", !LOG_OVERWORLD)

incsrc "Overworld/sky_tile_types.asm"
%log_end("Overworld/sky_tile_types.asm", !LOG_OVERWORLD)

incsrc "Overworld/custom_gfx.asm"
%log_end("Overworld/custom_gfx.asm", !LOG_OVERWORLD)

incsrc "Overworld/credits_scenes.asm"
%log_end("Overworld/credits_scenes.asm", !LOG_OVERWORLD)

; Overworld/travel_destinations.asm is included from Items/all_items.asm
; (bank $2B): bank $34 has no room once storm/Lupo/Lyra code is on.

pushpc

incsrc "Overworld/world_map.asm"
%log_end("Overworld/world_map.asm", !LOG_OVERWORLD)
incsrc "Overworld/special_overworld_transitions.asm"
%log_end("Overworld/special_overworld_transitions.asm", !LOG_OVERWORLD)
incsrc "Overworld/special_overworld_quality.asm"
%log_end("Overworld/special_overworld_quality.asm", !LOG_OVERWORLD)

; =========================================================
; Get Lv2 Sword from chest
; Get Lv4 Sword from pedestal

; At 04/87CA, change D0 into 80
org $0987CA : db $80

; Disable wind blowing sfx:
; At 04/45D4, change 09 into 00
org $08C5D4 : db $00

; MasterSword_HandleReceipt
org $0589AF : LDY.b #$03 ; ITEMGET 03

; Module15_0C
; Prevent the game from setting $7EF3C7 to 06
org $029E58 : NOP #6

pullpc
incsrc "Overworld/goron_checkpoint.asm"
; Overworld/abyss_spawn_menu.asm is included from Items/all_items.asm
; (bank $2B): bank $34 is full.

LoadDarkWorldIntro:
{
  ; If we have the old man, set us indoors and dark world
  LDA.l $7EF3C8 : CMP.b #$05 : BNE .not_dw_spawn
    LDA.b #$01 : STA.b $1B
    LDA.b #$40 : STA.l $7EF3CA
    RTL
  .not_dw_spawn
  ; Dungeon/cave death continues must rebuild the current underworld room.
  ; Apply story-specific overworld routing only to outdoor loads.
  LDA.b $1B : BNE .indoors
  ; Abyss respawn lock (decisions.org, scawful 2026-09-26): from Kydrog's
  ; banishment until the escape, outdoor deaths and continues load the Abyss.
  ; The saved world is the lock: Kydrog_WarpPlayerAway sets $7EF3CA = $40 with
  ; Story2_KydrogEncounter; the first light world arrival after that sets it
  ; to $00. MirrorWarp_Initialize ($02B236) still clears SavedWorld on that
  ; path. Tile type $6A is the west strong sea current (Masks/zora_mask.asm
  ; $68/$69/$6A/$6B = N/S/W/E), not a Dark World warp tile. The same
  ; condition ends the Part 0 storm (storm.asm).
  ; GameOver keeps $7EF3CA while GameState >= 2 ($09F520 patch below). The
  ; old OOSPROG < 2 force is not used: it ended at the Maku Tree and sent a
  ; death or continue after the escape back to the Abyss.
  .intro_sequence
  LDA.l $7EF3CA
  .indoors
  RTL
}
pushpc

; Module05_LoadFile
org $028192 : JML FinaleContinue_LoadCheckpointOrWorld ; @hook module=Overworld name=LoadCheckpointOrWorld kind=jml target=FinaleContinue_LoadCheckpointOrWorld expected_m=8 expected_x=8
assert pc() == $028196

; [W3 owner: Overworld] USDASM Module05_LoadFile ($0281E2): check GoldstarOwned ($7EF3A9 >= #$01, matching abyss_spawn_menu.asm) for mountain spawn so Hookshot/Switch Hook trade-back stays stable.
org $0281E2 : LDA.l GoldstarOwned : CMP.b #$01

; [W3 owner: Overworld] USDASM Module05_LoadFile ($0281CD): test Hall of Secrets spawn bit ($7EF3D6 & !Story_PendantQuest, bit 2 = $04; was whole-byte CMP #$04 / BCC which Village Elder bit 4 $10 satisfied prematurely).
assert read2($0281D3) == $3390, "Module05_LoadFile Hall of Secrets BCC $028208 moved"
org $0281CD : LDA.l $7EF3D6 : AND.b #!Story_PendantQuest : db $F0 ; BCC -> BEQ $028208 (keeps +$33 displacement)
assert pc() == $0281D4

; [W3 owner: Overworld] USDASM GameOver_FadeAndRevive ($09F520): compare GameState == #$02 (was $7EF3C5 == #$03) so GameState 2/3 follow $7EF3CA.
org $09F520 : LDA.l GameState : CMP.b #$02

; GameState 3 (Farore rescued) behaves like 2 for these vanilla readers until
; the ending (decisions.org: GameState 3 changes nothing in the overworld yet).
; A future GameState 4 would behave like vanilla 3 here; the ending rewrites this.
org $00FC79 : CMP.w #$0004 ; LW sprite GFX/palette row ; @hook module=Overworld kind=patch name=GS3Cap00FC79
org $02C476 : CMP.b #$04   ; AdjustOverworldAmbiance row ; @hook module=Overworld kind=patch name=GS3Cap02C476
org $1EEACB : CMP.b #$04   ; OldMan_Home: no $A0 line yet ; @hook module=Overworld kind=patch name=GS3Cap1EEACB
org $05CC56 : db $90       ; BoltGuard chase theme: BNE -> BCC (GameState >= 2) ; @hook module=Overworld kind=patch name=GS3Cap05CC56
org $06F962 : db $90       ; snitch guard death song: BNE -> BCC (GameState >= 2) ; @hook module=Overworld kind=patch name=GS3Cap06F962

pullpc
  incsrc "Overworld/storm.asm"
  incsrc "Overworld/finale_breach_portal.asm"
  incsrc "Sprites/Bosses/finale_boss_checkpoint.asm"
  incsrc "Overworld/lupo_pad_gate.asm"

LoadOverworldPitAreas:
{
  LDA $8A : CMP.b #$0F : BEQ .allow_transition
            CMP.b #$11 : BEQ .allow_transition
            CMP.b #$23 : BEQ .allow_transition
            CMP.b #$30 : BEQ .allow_transition
            CMP.b #$4D : BEQ .check_sanctum_gate
    SEC ; fall in the pit
    RTL
  .check_sanctum_gate
  ; DW $4D (Final Sanctum pit -> Ent $7B -> Room $0002 Kydreeok):
  ; refuse early entry until Fortress of Secrets is cleared (Dark Link sets
  ; OOSPROG bit 7 = !Story_FortressComplete).
  LDA.l OOSPROG : AND.b #!Story_FortressComplete : BNE .allow_transition
    LDA.b #$3C : STA.l SFX2 ; SFX2.$3C error buzz
    SEC ; vanilla pit bounce-back (TakeDamageFromPit at $0794DF)
    RTL
  .allow_transition
  CLC ; allow transition
  RTL
}

; DetermineConsequencesOfFalling replaces Link's Y ($20) with ($E8 - $10) before
; calling Overworld_GetPitDestination ($1BB860). If camera scroll $E8 is desynced
; or clamped on Final Sanctum (OW $4D), $1BB860 can miss the four hole rows and
; fall back to Chris Houlihan ($82) while clearing $7EF3CA to Light World ($00).
; OW $4D only has one pit destination (Entrance $7B -> Room $0002 in Dark World),
; OW $30 only has one pit destination (Entrance $08 -> Room $00AB east boat hole),
; and OW $23 only has one pit destination (Entrance $80 -> Room $00FE).
; Jumping off the cliff north of $80 drops Link before $E8 catches up, which
; can also hit the $82 Chris Houlihan fallback.
Overworld_ResolvePitDestination:
{
  JSL Overworld_GetPitDestination
  LDA.w $010E : CMP.b #$82 : BNE .done
  LDA.b $8A
  CMP.b #$11 : BNE +
    JML Overworld_ResolveRanchFieldsHole
  +
  CMP.b #$23 : BEQ .wayward_hole
  CMP.b #$30 : BEQ .docks_boat_hole
  CMP.b #$4D : BNE .done
    LDA.b #$7B : STA.w $010E
    LDA.b #$40 : STA.l $7EF3CA
  .done
  RTL

  .wayward_hole
  LDA.b #$80 : STA.w $010E
  STZ.w $010F
  RTL

  .docks_boat_hole
  LDA.b #$08 : STA.w $010E
  STZ.w $010F
  RTL
}

; Returned from Bank $2B (Items/all_items.asm) once custom_gfx DMA blobs moved to $57/$59.
incsrc "Overworld/richard_quest.asm"
if !SPECIAL_OVERWORLD_NATIVE == 1
incsrc "Overworld/special_overworld/edge_guard.asm"
endif
incsrc "Overworld/village_bar_exit.asm"
pushpc
; Keep Bank $34 pre-$34BC00 headroom comfortable by hosting Liftables and Bank-$34
; JSL helpers in unused Bank $6C ($6C:A000..$6C:A7FF, between OOSX $6C:9800..$6C:99FF
; and ExpandedRooms $6C:A800).
org $6CA000 ; @manifest-org-bank=$6C
  incsrc "Overworld/liftables_palette_fix.asm"

; Compact 16x16 overworld pit trigger (OW $30 East Boat H1-B open square drop hole
; at cols 43..44, rows 24..25 -> 0x1EE inner pixels X=[$02B8..$02C7], Y=[$0D88..$0D97]).
; Vanilla $07:885F requires all 4 TileDetect_BigArea corners ($59&$0F == #$0F) inside
; tt=$20, leaving only a 1x1-px fall window for a 16x16 hole. On OW $30 outdoors,
; enter LinkState_Pits whenever Link touches 0x1EE ($59&$0F != 0) and his foot center
; (X+8, Y+16) is inside the open shaft ($22 in [$02B0..$02BF], $20 in [$0D78..$0D87]),
; matching LinkState_Pits ($07:9316) center-probe $59&$01.
; In/Out: M=8, X=8, DB=$07; returns Z=1 -> fall, Z=0 -> skip.
Overworld_CheckCompactPitFall:
{
  LDA.b $59 : AND.b #$0F
  BEQ .skip
  CMP.b #$0F : BEQ .fall
  LDA.b $1B : BNE .skip
  LDA.b $8A : CMP.b #$30 : BNE .skip
  REP #$20
  LDA.b $22 : SEC : SBC.w #$02B0 : CMP.w #$0010 : BCS .skip16
  LDA.b $20 : SEC : SBC.w #$0D78 : CMP.w #$0010 : BCS .skip16
  SEP #$20
.fall
  LDA.b #$00
  RTL
.skip16
  SEP #$20
.skip
  LDA.b #$01
  RTL
}

; OverworldScrollTransition target clamp ($02C057, M=16, X=8, DB=$02).
; Mosaic transitions ($11=$0D..$14) skip smooth pre-alignment ($02F200),
; and smooth alignment leaves Up/Left unaligned. When $E2/$E8 is not
; congruent to $0610,Y (mod 8) -- e.g. $0D2B exiting Link's house ($104),
; $0C1B exiting cave $2F, or $0B1E left by Up's -2 nudge when returning
; south -- stepping +/-8 misses `CMP $0610,Y` forever and scrolls off-map.
; Clamp any overshoot cleanly to $0610,Y. Preserves X ($20,X idx), Y (dir*2).
Overworld_ClampScrollTarget:
{
  LDA.b $00
  CMP.w $0610, Y
  BEQ .reached

  TYA
  BIT.w #$0002                    ; bit 1: 0/4 (Up/Left) = -8, 2/6 (Down/Right) = +8
  BNE .positive_step

  LDA.b $00
  SEC : SBC.w $0610, Y
  BEQ .clamp
  BMI .clamp
  BRA .keep_scrolling

  .positive_step
  LDA.b $00
  SEC : SBC.w $0610, Y
  BPL .clamp

  .keep_scrolling
  LDA.b $00
  CMP.w $0610, Y                  ; preserve camera coord A (for $02ABE5 AND #$0F) with Z=0
  RTL

  .clamp
  PHX                             ; preserve Link coord X (0=V, 2=H)
  LDX.b #$00                      ; H ($E0/$E2)
  CPY.b #$04
  BCS +
    LDX.b #$06                    ; V ($E6/$E8)
  +
  LDA.w $0610, Y
  STA.b $E2, X
  LDA.b $E0, X                    ; keep Pyramid $96 / Snow relative BG1 intact
  CMP.b $00
  BNE +
    LDA.w $0610, Y
    STA.b $E0, X
  +
  LDA.w $0610, Y
  STA.b $00
  PLX

  .reached
  LDA.w #$0000                    ; Z=1 -> scroll target reached
  RTL
}

  incsrc "Overworld/door_pattern_lookup.asm"
  incsrc "Overworld/ganondorf_keep_gate.asm"

; $11 bush secret $80 at (2,7) is above the first encodable hole row.
; On a lookup miss, use the original feet (X+8,Y+16) in this one cell.
; $0794CC saves Y in $51 before $20 becomes camera-relative. The ordinary
; $38 door enters the other half of $008. Leave all other $82 paths alone.
; Tail call from Overworld_ResolvePitDestination, M=8, X=8, DB=$07.
Overworld_ResolveRanchFieldsHole:
{
  REP #$20
  LDA.b $22 : SEC : SBC.w #$0218 : CMP.w #$0010 : BCS .done
  LDA.b $51 : AND.w #$FFF0 : CMP.w #$0460 : BNE .done
    LDA.w #$007F : STA.w $010E
  .done
  SEP #$20
  RTL
}

  print "Bank6C overworld slice free ($6CA800): ", dec($6CA800-pc()), " bytes"
  assert pc() <= $6CA800, "Liftables/Bank6C overworld slice exceeded $6CA000-$6CA7FF"
pullpc
incsrc "Overworld/courage_island_gate.asm"
incsrc "Overworld/mermaids_cave_music.asm"

Overworld_Bank34CodeEnd:
; Wayward Villager (Sprites/NPCs/wayward_villager.asm) owns $34BC00-$34DFFF and
; assembles later, so an overrun here is silently overwritten (b68: the bush-cut
; hook landed in Wayward code and crashed). asar defined() only sees !defines.
!OVERWORLD_BANK34_END_DEFINED = 1
print "Bank34 Free Space: ", dec($34BC00-pc()), " bytes (before Wayward slice $34BC00)"
assert pc() <= $34BC00, "Overworld bank $34 code overlaps Wayward Villager slice ($34BC00)"

incsrc "Overworld/great_sea_music.asm"

Overworld_GetPitDestination = $1BB860

; LinkState_Default pit entry ($07:885F): allow compact 16x16 OW $30 H1-B boat drop hole
assert read4($07885F) == $0F2959A5 && read2($078863) == $0FC9, "LinkState_Default pit check moved"
org $07885F ; @hook module=Overworld name=Overworld_CheckCompactPitFall kind=jsl target=Overworld_CheckCompactPitFall expected_m=8 expected_x=8 protected_size=6
  JSL Overworld_CheckCompactPitFall
  NOP #2
assert pc() == $078865

; DetermineConsequencesOfFalling
org $0794D9 ; @hook module=Overworld
  JSL LoadOverworldPitAreas : BCC .overworld_pit_transition
    JSL $01FFD9 ; TakeDamageFromPit
    RTS
  .overworld_pit_transition
  JSL Overworld_ResolvePitDestination
  assert pc() == $0794E8

org $1AF5C3 : CMP.b #$4B ; Fortress ceremony waterfall (Fortress moved $5E -> $4B)

; Clamp off-phase camera overshoot in OverworldScrollTransition ($02C057)
pushpc
org $02BFFA
OverworldScrollTransition_KeepScrolling:
pullpc

assert read4($02C057) == $10D900A5 && read3($02C05B) == $9CD006, "OverworldScrollTransition clamp hook site changed"
org $02C057 ; @hook module=Overworld name=Overworld_ClampScrollTarget kind=jsl target=Overworld_ClampScrollTarget expected_m=16 expected_x=8 protected_size=7
  JSL Overworld_ClampScrollTarget
  BNE OverworldScrollTransition_KeepScrolling
  NOP
assert pc() == $02C05E

; [W3 owner: Overworld] USDASM #EXIT_0EF581 ($0EF581) & FlashGanonTowerPalette ($0EF587): flash on DW areas $73/$75/$7D (was $43/$45/$47); see W3 audit #_0EF622 note.
org $0EF581
EXIT_0EF581:

org $0EF587
  LDA.b $8A : CMP.b #$73 : BEQ .on_dark_dm
              CMP.b #$75 : BEQ .on_dark_dm
              CMP.b #$7D : BNE EXIT_0EF581
  .on_dark_dm

; #_0EF622 (.bright_white) still compared vanilla Death Mountain $43/$45, so
; Oracle areas $73/$75 fell through with fixed Y=#$40 and never reached
; .main_mountain. $7D stays on that fixed row, matching vanilla $47.
; Immediates sit one byte after each CMP opcode ($0EF625/$0EF629).
assert read1($0EF624) == $C9 && read1($0EF628) == $C9, "FlashGanonTowerPalette $0EF622 compares moved"
org $0EF624 : CMP.b #$73
org $0EF628 : CMP.b #$75

org $0EF531
Palettes_GanonTowerFlash:
  dw  $7FFF,  $0884,  $1CC8,  $1DCE,  $3694,  $4718,  $1D4A,  $18AC
  dw  $7FFF,  $1908,  $2D2F,  $3614,  $4EDA,  $471F,  $1D4A,  $390F
  dw  $7FFF,  $34CD,  $5971,  $5635,  $7F1B,  $7FFF,  $1D4A,  $3D54
  dw  $7FFF,  $1908,  $2D2F,  $3614,  $4EDA,  $471F,  $1D4A,  $390F
  dw  $7FFF,  $0884,  $052A,  $21EF,  $3AB5,  $4B39,  $1D4C,  $18AC
; dw  $7FFF,  $0C63,  $40A5,  $5D67, $7EAE, $7F18, $7A6B, $7B5C

; =============================================================================
; Core/beta1_temp_unlocks.asm — Temporary Beta 1 In-Game Activation & Grant Rules
; [BETA1_TEMP_REMOVE_FOR_1_0]
;
; Purpose:
;   Self-contained Beta 1 progression/feature activation hooks so playtesters can
;   exercise gameplay mechanics whose full story/quest gates are WIP/unplaced.
;   All Phase 1 & Phase 2 rules are strictly non-downgrading (CMP/BCS or ORA)
;   and gated on natural area/room/milestone conditions so New Game / Frame 1
;   and Save/Quit smoke tests remain undisturbed.
;
; Clean Removal for 1.0:
;   1. Flip `!ENABLE_BETA1_TEMP_UNLOCKS = 0` in Util/macros.asm (and run
;      `python3 Scripts/Build/set_feature_flags.py --profile defaults`), OR
;   2. Delete this file and every line tagged `; [BETA1_TEMP_REMOVE_FOR_1_0]`.
;   Zero bytes are emitted into Bank $2B; this module lives in Bank $60 free
;   space ($60C000-$60C3FF; wall-kit streams follow) and wires via one guarded JSL in LinkMain_FrameHook.
;
; Phase 1 + Phase 2 Rules:
;   1. King of Red Lions (KORL_Unlocked $7EF439, Masks/korl_mount.asm):
;      - On OW $30 (Kalyxo Docks), when KORL_HasAnchor == 0 and KORL_Mounted == 0,
;        automatically seed the boat visibly moored beside the West Pier
;        (tx=14, ty=20; X=$00E4, Y=$0D40; facing Down $02) on verified deep
;        water (Tile16 $2CD, tt=$08) adjacent (<= 20 px) to walkable pier edge
;        tx=13 ($00D0, Tile16 $FC7, tt=$00), call KORL_InitDockedMoored, and
;        set KORL_Unlocked |= #$01.
;      - Unlock KORL_Unlocked ($7EF439 |= #$01) whenever:
;          * $7EF356 != 0 (Flippers owned), OR
;          * $8A >= #$80 (< $C0, Lyra Sea / Special Overworld), OR
;          * $8A == #$33 (Loom Beach), OR
;          * $8A == #$30 (Kalyxo Docks).
;   2. Cane of Byrna (ByrnaOwned $7EF3AC = $01):
;      - Grant when in Rm $0117 (Spike Cave) or outdoors on Map $76 AND
;        CustomRods ($7EF351) != 0 (compensates for Item $18 writing Fishing Rod;
;        preserves $7EF351 for Maple -> Portal Rod).
;   3. Song of Time / Song of Secrets ($7EF34C -> >= $06) + SkySoaringLearned ($7EF3B2 = $A5):
;      - Grant ONLY when Flute ($7EF34C) >= $04 (Song of Soaring or later learned)
;        AND in Rm $0012 (Hall of Secrets), OW $23 (Wayward Village), or
;        $8A >= #$80 (< $C0, Lyra/Sky). Ensures SkySoaringLearned=$A5 and
;        raises Flute to at least $06 without downgrading $07.
;   4. Bow Lv1 ($7EF340 = $01, plus >= 10 Arrows $7EF377 if 0):
;      - Grant ONLY when Bow ($7EF340) == 0 AND (Pendants != 0 OR Crystals != 0).
;        Never downgrades Silver Bow ($03/$04).
;   5. Titan's Mitt ($7EF354 = $02):
;      - Grant ONLY when Gloves ($7EF354) == $01 (Power Glove) AND Hammer ($7EF34B) != 0.
;   6. HeavySword (Goronblade):
;      - ONLY inside Rm $0121 (Swordsmiths Hut) when Sword >= $02 (excluding $FF):
;        call HeavySword_GrantBroken if unowned, and HeavySword_Reforge if
;        Sword >= $03 or Hammer ($7EF34B) != 0 (and not yet reforged).
;   7. Mirror Shield ($7EF35A = $03):
;      - ONLY outdoors in Eon Abyss ($8A in $40..$7F) when Shield == $02 (Fire Shield).
;   8. Red Boomerang ($7EF341 = $02):
;      - ONLY inside Great Fairy Fountains (Rm $0008/$002C/$0114/$0115/$0116) when
;        Boomerang ($7EF341) == $01 (Blue Boomerang).
;   9. Bottles #2..#4 ($7EF35D..$7EF35F):
;      - ONLY when Bottle1 ($7EF35C) != 0 AND inside Rm $0109 (Potion Shop) or
;        outdoors on OW $23, upgrade any $00 empty bottle slot in $7EF35D..$7EF35F
;        to $02 (Empty Bottle). Never overwrites non-zero bottle contents.
; =============================================================================

; Retire each temporary reward when its real source exists on the editor ROM.
; Every original chest record is a little-endian room word and item byte.
!Beta1_JabuHasByrna = 0
!Beta1_ChestLen #= read2($01EBF6)
if !Beta1_ChestLen > 0 && !Beta1_ChestLen <= (168*3)
  !Beta1_ChestCount #= !Beta1_ChestLen/3
else
  !Beta1_ChestCount = 168
endif
!Beta1_ChestSlot = 0
while !Beta1_ChestSlot < !Beta1_ChestCount
  if read3($01E96E+(3*!Beta1_ChestSlot)) == $180134
    !Beta1_JabuHasByrna = 1
  endif
  !Beta1_ChestSlot #= !Beta1_ChestSlot+1
endwhile

; The staged church roster begins with its priest. The room pointer can move
; when another room is saved. A zero pointer is valid on a ROM-less fixture.
!Beta1_ChurchHasPriest = 0
!Beta1_ChurchRoster #= read2($09D2B2+($011A*2))
if !Beta1_ChurchRoster >= $8000
  if read1($090000+!Beta1_ChurchRoster+1) != $FF
    if read1($090000+!Beta1_ChurchRoster+3) == $16
      !Beta1_ChurchHasPriest = 1
    endif
  endif
endif

; Verified Kalyxo Docks (OW $30) West Pier deep-water mooring coordinates
; (Oracle-of-Secrets.yazeproj/rom: Page $30 tile tx=14, ty=20 -> Tile16 $2CD tt=$08;
; walkable pier tx=13, ty=20 -> Tile16 $FC7 tt=$00 at $00D0..$00DF, distance <= 20 px).
!BETA1_KORL_DOCKS_AREA = $30 ; [BETA1_TEMP_REMOVE_FOR_1_0]
!BETA1_KORL_DOCKS_X    = $00E4 ; [BETA1_TEMP_REMOVE_FOR_1_0]
!BETA1_KORL_DOCKS_Y    = $0D40 ; [BETA1_TEMP_REMOVE_FOR_1_0]
!BETA1_KORL_DOCKS_DIR  = $02   ; [BETA1_TEMP_REMOVE_FOR_1_0] Facing Down toward open harbor

; Table rule condition kinds
!B1RULE_END            = $FF ; [BETA1_TEMP_REMOVE_FOR_1_0] Terminator
!B1RULE_AREA_EQ        = $00 ; [BETA1_TEMP_REMOVE_FOR_1_0] $8A == cond_arg
!B1RULE_AREA_GE        = $01 ; [BETA1_TEMP_REMOVE_FOR_1_0] $8A >= cond_arg && $8A < $C0
!B1RULE_SRAM_NZ        = $02 ; [BETA1_TEMP_REMOVE_FOR_1_0] ($7E0000 + cond_sram16) != 0
!B1RULE_ALWAYS         = $03 ; [BETA1_TEMP_REMOVE_FOR_1_0] Always true in outdoor gameplay

; Table grant modes
!B1MODE_ORA_BITS       = $00 ; [BETA1_TEMP_REMOVE_FOR_1_0] target |= grant_val
!B1MODE_SET_MIN        = $01 ; [BETA1_TEMP_REMOVE_FOR_1_0] target = max(target, grant_val)

macro Beta1_Rule(cond_kind, cond_arg, cond_sram, target_sram, grant_mode, grant_val) ; [BETA1_TEMP_REMOVE_FOR_1_0]
  if <cond_sram> != 0
    assert (<cond_sram>&$FF0000) == $7E0000, "Beta1_Rule cond_sram must live in bank $7E"
  endif
  assert (<target_sram>&$FF0000) == $7E0000, "Beta1_Rule target_sram must live in bank $7E"
  db <cond_kind>, <cond_arg>
  dw <cond_sram>&$FFFF, <target_sram>&$FFFF
  db <grant_mode>, <grant_val>
endmacro

; -----------------------------------------------------------------------------
; Per-Frame Hook from LinkMain_FrameHook (M=8, X=inherited, DP=$0000)
; Preserves X/Y, DBR, DP, and P (A is caller-saved by LinkMain_FrameHook).
; -----------------------------------------------------------------------------
Beta1_TempUnlocks_Tick: ; [BETA1_TEMP_REMOVE_FOR_1_0]
{
  PHP
  SEP #$20
  ; Fast early-out: settled gameplay ($11 == 0) in Overworld ($1B == 0 && $10 in {$09,$0B})
  ; or Underworld ($1B != 0 && $10 == $07). Menus, fades, and title exit immediately!
  LDA.b $11 : BNE .fast_exit
  LDA.b $1B : BNE .chk_indoor_mod
    LDA.b $10 : CMP.b #$09 : BEQ .active_ow
    CMP.b #$0B : BEQ .active_ow
    .fast_exit
    PLP
    RTL

  .chk_indoor_mod
  LDA.b $10 : CMP.b #$07 : BNE .fast_exit
  BRA .active_uw

  .active_ow
  REP #$10
  PHX : PHY : PHB
  SEP #$30

if defined("KORL_MOUNT_DEFINED")
  REP #$20
  LDA.l KORL_Marker : CMP.w #!KORL_MagicMarker
  SEP #$20
  BEQ +
    JSL KORL_EnsureInit|$800000
  +
  JSR Beta1_CheckKorlDocksMooring
endif
  JSR Beta1_EvalUnlockRules
  JSR Beta1_EvalOutdoorRules
  JSR Beta1_EvalSharedRules

  PLB
  REP #$10
  PLY : PLX
  PLP
  RTL

  .active_uw
  REP #$10
  PHX : PHY : PHB
  SEP #$30

  JSR Beta1_EvalIndoorRules
  JSR Beta1_EvalSharedRules

  PLB
  REP #$10
  PLY : PLX
  PLP
  RTL
}

if defined("KORL_MOUNT_DEFINED")
; -----------------------------------------------------------------------------
; Auto-moor King of Red Lions at Kalyxo Docks (OW $30) when unanchored/unmounted.
; Entry: M=8, X=8, DP=$0000. Preserves nothing except stack/DP.
; -----------------------------------------------------------------------------
Beta1_CheckKorlDocksMooring: ; [BETA1_TEMP_REMOVE_FOR_1_0]
{
  LDA.b $8A : CMP.b #!BETA1_KORL_DOCKS_AREA : BNE .done
  LDA.l KORL_HasAnchor : ORA.l KORL_Mounted : BNE .done
    LDA.b #$01 : STA.l KORL_HasAnchor
    LDA.b #!BETA1_KORL_DOCKS_AREA : STA.l KORL_AnchorArea
    LDA.b #!BETA1_KORL_DOCKS_DIR : STA.l KORL_AnchorDir
    REP #$20
    LDA.w #!BETA1_KORL_DOCKS_X : STA.l KORL_AnchorX
    LDA.w #!BETA1_KORL_DOCKS_Y : STA.l KORL_AnchorY
    SEP #$30
    LDA.b #$00 : PHA : PLB            ; KORL_InitDockedMoored requires DBR=$00
    JSR KORL_InitDockedMoored
    ; Canonical permanent bit writer (Items/korl_unlock.asm).
    JSL KORL_GrantUnlock
  .done
  RTS
}
endif

; -----------------------------------------------------------------------------
; Outdoor Compound Rules ($1B == 0, $10 in {$09,$0B}, $11 == 0)
; Entry: M=8, X=8, DP=$0000. Zero DP scratch clobbered.
; -----------------------------------------------------------------------------
Beta1_EvalOutdoorRules: ; [BETA1_TEMP_REMOVE_FOR_1_0]
{
  ; Rule 2 (OW): Map $76 + CustomRods != 0 -> ByrnaOwned = $01
  LDA.b $8A : CMP.b #$76 : BNE .chk_songs
    JSR Beta1_GrantByrnaIfRod

  .chk_songs
  ; Rule 3 (OW): OW $23 or Special OW ($8A in $80..$BF) + Flute >= $04 -> Songs 4-5 + SkySoaring
  LDA.b $8A : CMP.b #$23 : BEQ .songs_loc_ok
  CMP.b #$80 : BCC .chk_abyss_shield
  CMP.b #$C0 : BCS .chk_abyss_shield
  .songs_loc_ok
    JSR Beta1_GrantLateSongsAndSky

  .chk_abyss_shield
  ; Rule 7 (OW): Eon Abyss ($8A in $40..$7F) + Fire Shield ($02) -> Mirror Shield ($03)
  LDA.b $8A : SEC : SBC.b #$40 : CMP.b #$40 : BCS .chk_bottles
    LDA.l Shield : CMP.b #$02 : BNE .chk_bottles
      LDA.b #$03 : STA.l Shield

  .chk_bottles
  ; Rule 9 (OW): OW $23 + Bottle1 != 0 -> fill empty Bottle2..4 ($00 -> $02)
  LDA.b $8A : CMP.b #$23 : BNE .done
    JSR Beta1_FillExtraBottles

  .done
  RTS
}

; -----------------------------------------------------------------------------
; Indoor Compound Rules ($1B != 0, $10 == $07, $11 == 0)
; Fast-exits immediately when ROOMH ($A1) >= $02 (all target rooms are $0008..$0121).
; Entry: M=8, X=8, DP=$0000. Preserves DP $00-$0F.
; -----------------------------------------------------------------------------
Beta1_EvalIndoorRules: ; [BETA1_TEMP_REMOVE_FOR_1_0]
{
  LDA.b $A1 : CMP.b #$02 : BCS .done_fast

  REP #$20
  LDA.b $A0
  CMP.w #$0117 : BEQ .rm_spike_cave
  CMP.w #$0012 : BEQ .rm_hall_secrets
  CMP.w #$0121 : BEQ .rm_smiths
  CMP.w #$0109 : BEQ .rm_potion_shop
  CMP.w #$0008 : BEQ .rm_fairy
  CMP.w #$002C : BEQ .rm_fairy
  CMP.w #$0114 : BEQ .rm_fairy
  CMP.w #$0115 : BEQ .rm_fairy
  CMP.w #$0116 : BEQ .rm_fairy
  SEP #$20
  .done_fast
  RTS

  .rm_spike_cave
  SEP #$20
  JSR Beta1_GrantByrnaIfRod
  RTS

  .rm_hall_secrets
  SEP #$20
  JSR Beta1_GrantLateSongsAndSky
  RTS

  .rm_smiths
  SEP #$20
if !DISABLE_ITEMS == 0
  JSR Beta1_HandleHeavySwordSmith
endif
  RTS

  .rm_potion_shop
  SEP #$20
  JSR Beta1_FillExtraBottles
  RTS

  .rm_fairy
  SEP #$20
  ; Rule 8: Fairy Fountains + Blue Boomerang ($01) -> Red Boomerang ($02)
  LDA.l Boomerang : CMP.b #$01 : BNE .fairy_done
    LDA.b #$02 : STA.l Boomerang
  .fairy_done
  RTS
}

; -----------------------------------------------------------------------------
; Shared Milestone Rules (Settled Overworld $09/$0B OR Underworld $07)
; Strictly non-downgrading; never triggers on New Game / Frame 1.
; Entry: M=8, X=8, DP=$0000.
; -----------------------------------------------------------------------------
Beta1_EvalSharedRules: ; [BETA1_TEMP_REMOVE_FOR_1_0]
{
  ; Rule 4: Bow Lv1 ($7EF340 = $01, >= 10 Arrows $7EF377 if 0) when Bow == 0 AND
  ;         at least 1 Pendant ($7EF374 != 0) or Crystal ($7EF37A != 0) earned.
  LDA.l Bow : BNE .after_bow
  LDA.l Pendants : ORA.l Crystals : BEQ .after_bow
    LDA.b #$01 : STA.l Bow
    LDA.l Arrows : BNE .after_bow
      LDA.b #$0A : STA.l Arrows
  .after_bow

  ; Rule 5: Titan's Mitt ($7EF354 = $02) when Power Glove ($01) AND Hammer ($7EF34B != 0).
  LDA.l Gloves : CMP.b #$01 : BNE .after_mitts
  LDA.l Hammer : BEQ .after_mitts
    LDA.b #$02 : STA.l Gloves
  .after_mitts

  RTS
}

; -----------------------------------------------------------------------------
; Rule Helpers (M=8, X=8, DP=$0000)
; -----------------------------------------------------------------------------
Beta1_GrantByrnaIfRod: ; [BETA1_TEMP_REMOVE_FOR_1_0]
{
if !Beta1_JabuHasByrna == 0
  LDA.l ByrnaOwned : BNE .done
  LDA.l CustomRods : BEQ .done
    LDA.b #$01 : STA.l ByrnaOwned
  .done
endif
  RTS
}

; Gate: the Kaepora beat (six essences) with Soaring learned. Was Flute >= 4,
; which Soaring after D1 (decisions.org 2026-11-23) now reaches far earlier.
Beta1_GrantLateSongsAndSky: ; [BETA1_TEMP_REMOVE_FOR_1_0]
{
  LDA.l Crystals : AND.b #$77 : CMP.b #$77 : BNE .done
  LDA.b #$03 : JSL Ocarina_SongLearned_Long : BCC .done
    LDA.b #!SKY_SOARING_LEARNED : STA.l SkySoaringLearned
if defined("OCARINA_SONGS_ENGINE_INCLUDED")
    LDA.b #$04 : JSL Ocarina_GrantSong_Long
    LDA.b #$05 : JSL Ocarina_GrantSong_Long
endif
    LDA.l Flute : CMP.b #$06 : BCS .done
      LDA.b #$06 : STA.l Flute
  .done
  RTS
}

Beta1_FillExtraBottles: ; [BETA1_TEMP_REMOVE_FOR_1_0]
{
  LDA.l Bottle1 : BEQ .done
  LDA.l Bottle2 : BNE + : LDA.b #$02 : STA.l Bottle2 : +
  LDA.l Bottle3 : BNE + : LDA.b #$02 : STA.l Bottle3 : +
if !Beta1_ChurchHasPriest == 0
  LDA.l Bottle4 : BNE + : LDA.b #$02 : STA.l Bottle4 : +
endif
  .done
  RTS
}

if !DISABLE_ITEMS == 0
Beta1_HandleHeavySwordSmith: ; [BETA1_TEMP_REMOVE_FOR_1_0]
{
  ; Require Sword ($7EF359) in [2..4] (or owned broken HeavySword w/ story blade in [2..4]).
  ; Excludes 0, 1 (Fighter without HeavyOwned), and $FF (vanilla smith temp value).
  LDA.l Sword : CMP.b #$02 : BCC .chk_equipped_broken
  CMP.b #$05 : BCC .sword_ok
  .chk_equipped_broken
  CMP.b #$01 : BNE .done
  LDA.l SwordSlotFlags : AND.b #!SwordSlot_HeavyOwned : BEQ .done
  LDA.l SwordStoryBlade : CMP.b #$02 : BCC .done
  CMP.b #$05 : BCS .done

  .sword_ok
  LDA.l SwordSlotFlags : AND.b #!SwordSlot_HeavyOwned : BNE .chk_reforge
    LDA.b #$00 : PHA : PLB              ; ensure DBR=$00 before Bank $2B JSL
    JSL HeavySword_GrantBroken

  .chk_reforge
  LDA.l SwordSlotFlags : AND.b #!SwordSlot_HeavyReforged : BNE .done
  LDA.l Hammer : BNE .do_reforge
  LDA.l Sword : CMP.b #$03 : BCC .chk_story_lvl3
  CMP.b #$05 : BCC .do_reforge
  .chk_story_lvl3
  LDA.l SwordStoryBlade : CMP.b #$03 : BCC .done
  CMP.b #$05 : BCS .done

  .do_reforge
  ; HeavySword_Reforge -> SwordSlots_ExitReload -> DecompressSwordGraphics /
  ; Palettes_Load_Sword clobbers DP $00-$07 and expects DBR=$00, DP=$0000.
  REP #$20
  LDA.b $00 : PHA : LDA.b $02 : PHA : LDA.b $04 : PHA : LDA.b $06 : PHA
  SEP #$30
  LDA.b #$00 : PHA : PLB
  JSL HeavySword_Reforge
  REP #$20
  PLA : STA.b $06 : PLA : STA.b $04 : PLA : STA.b $02 : PLA : STA.b $00
  SEP #$30

  .done
  RTS
}
endif

; -----------------------------------------------------------------------------
; Data-driven Beta 1 unlock rule table evaluator.
; Entry: M=8, X=8, DP=$0000. Zero DP scratch clobbered.
; -----------------------------------------------------------------------------
Beta1_EvalUnlockRules: ; [BETA1_TEMP_REMOVE_FOR_1_0]
{
  PHK : PLB                             ; DBR = Bank $60 for table reads
  SEP #$20
  REP #$10                              ; M=8, X=16, Y=16
  LDY.w #$0000

  .loop
  LDA.w Beta1_UnlockRules+0, Y
  CMP.b #!B1RULE_END : BEQ .done
  CMP.b #!B1RULE_AREA_EQ : BEQ .chk_area_eq
  CMP.b #!B1RULE_AREA_GE : BEQ .chk_area_ge
  CMP.b #!B1RULE_SRAM_NZ : BEQ .chk_sram_nz
  CMP.b #!B1RULE_ALWAYS  : BEQ .apply
    BRA .next

  .chk_area_eq
  LDA.b $8A
  CMP.w Beta1_UnlockRules+1, Y
  BEQ .apply
  BRA .next

  .chk_area_ge
  LDA.b $8A
  CMP.w Beta1_UnlockRules+1, Y
  BCC .next
  CMP.b #$C0
  BCS .next
  BRA .apply

  .chk_sram_nz
  REP #$20
  LDA.w Beta1_UnlockRules+2, Y : TAX    ; cond_sram16 in bank $7E
  SEP #$20
  LDA.l $7E0000, X
  BEQ .next

  .apply
  REP #$20
  LDA.w Beta1_UnlockRules+4, Y : TAX    ; target_sram16 in bank $7E
  SEP #$20
  LDA.w Beta1_UnlockRules+6, Y          ; grant_mode
  BNE .mode_min
    ; !B1MODE_ORA_BITS: set bits if not already set (avoids redundant SRAM writes)
    LDA.l $7E0000, X
    AND.w Beta1_UnlockRules+7, Y
    CMP.w Beta1_UnlockRules+7, Y
    BEQ .next
    LDA.l $7E0000, X
    ORA.w Beta1_UnlockRules+7, Y
    STA.l $7E0000, X
    BRA .next

  .mode_min
  ; !B1MODE_SET_MIN: raise target byte to at least grant_val
  LDA.l $7E0000, X
  CMP.w Beta1_UnlockRules+7, Y
  BCS .next
    LDA.w Beta1_UnlockRules+7, Y
    STA.l $7E0000, X

  .next
  INY #8
  BRA .loop

  .done
  SEP #$30
  RTS
}

; -----------------------------------------------------------------------------
; Extensible Beta 1 Activation & Grant Rules Table (8 bytes per entry)
; Add single-condition rows here for any Beta 1 unobtainable/WIP-gated items.
; -----------------------------------------------------------------------------
Beta1_UnlockRules: ; [BETA1_TEMP_REMOVE_FOR_1_0]
if defined("KORL_MOUNT_DEFINED")
  ; Flippers owned ($7EF356 != 0) -> unlock King of Red Lions summon ($7EF439 |= $01)
  %Beta1_Rule(!B1RULE_SRAM_NZ, $00, $7EF356, KORL_Unlocked, !B1MODE_ORA_BITS, !KORL_Flag_Unlocked)
  ; Lyra Sea / Special Overworld ($8A >= $80) -> unlock King of Red Lions
  %Beta1_Rule(!B1RULE_AREA_GE, $80, $000000, KORL_Unlocked, !B1MODE_ORA_BITS, !KORL_Flag_Unlocked)
  ; Loom Beach ($8A == $33) -> unlock King of Red Lions
  %Beta1_Rule(!B1RULE_AREA_EQ, $33, $000000, KORL_Unlocked, !B1MODE_ORA_BITS, !KORL_Flag_Unlocked)
  ; Kalyxo Docks ($8A == $30) -> unlock King of Red Lions
  %Beta1_Rule(!B1RULE_AREA_EQ, $30, $000000, KORL_Unlocked, !B1MODE_ORA_BITS, !KORL_Flag_Unlocked)
endif
  ; Terminator
  db !B1RULE_END, $00
  dw $0000, $0000
  db $00, $00
Beta1_UnlockRules_End:

; =========================================================
; Impa (Intro Guide / Zelda Replacement)
;
; NARRATIVE ROLE: Replaces Zelda's ALTTP role as the intro guide who
;   leads Link through the early game. In Oracle of Secrets, Impa serves
;   as the Sheikah guide who introduces Link to the island. At the Kydrog
;   ambush Farore is kidnapped and Kydrog spares Impa as a messenger to
;   Zelda (msg $35); she stops following ($7EF3CC = 0) and stays at the Hall
;   of Secrets as guide (decisions.org, 2026-09-26).
;
; TERMINOLOGY: "Impa" = Zelda (code) / Impa (narrative)
;   - Uses vanilla ALTTP Zelda sprite code with hooks
;   - Follower system (follower cleared by Kydrog at $7EF3CC = 0)
;   - SPAWNPT tracks player spawn location
;
; SPAWN POINT VALUES:
;   0x00 - Link's house
;   0x01 - Sanctuary (Hall of Secrets)
;   0x02 - Castle Prison
;   0x03 - Castle Basement
;   0x04 - Throne
;   0x05 - Old man cave
;   0x06 - Old man home
;
; ROM HOOKS:
;   $05EE46 - Zelda_AtSanctuary: Set spawn point flag
;   $05EBCF - Sword check modification
;   $029E2E - Module15_0C: Overlay activation
;   $05ED43 - Zelda_BecomeFollower: Prevent spawn point set
;   $05ED63 - NOP padding
;   $05ED10 - Zelda_ApproachHero: Prevent song change
;
; FLAGS WRITTEN:
;   $7EF372 - Spawn point data
;   $7EF3D6 |= 0x04 - OOSPROG bit 2 (intro progress)
;   $7EF3C8 = 0 - SPAWNPT reset
;   $7EF2A3 |= 0x20 - Overlay flag
;
; RELATED:
;   - kydrog.asm (clears the Impa follower)
;   - followers.asm (follower system)
;   - farore.asm (kidnapped in the same scene; Impa stays the guide)
;
; NOTE: The code repurposes vanilla ALTTP Zelda behavior.
;   Comments like "Zelda_AtSanctuary" refer to original ALTTP labels.
; =========================================================

; SPAWN POINT VALUES:
; 0x00 - Link's house
; 0x01 - Sanctuary (Hall of Secrets)
; 0x02 - Castle Prison
; 0x03 - Castle Basement
; 0x04 - Throne
; 0x05 - Old man cave
; 0x06 - Old man home
SPAWNPT         = $7EF3C8

; set spawn point flag for hall of secrets by impa
Impa_SetSpawnPointFlag:
{
  STA.l $7EF372
  LDA.l $7EF3D6 : ORA.b #$04 : STA.l $7EF3D6
  RTL
}

; Progression-aware Hall of Secrets hint dispatch for Impa (Room $0012).
; Mirrors MakuTreeReactionTable via Core/progression.asm SelectReactionMessage.
; Entry: M=8, X=8, DBR=$05 (from Zelda_AtSanctuary $05EE15), X = sprite slot.
; Exit:  A = message lo, Y = message hi; X, DBR, M/X preserved for
;        Sprite_ShowSolicitedMessage ($05EE38) and Impa_SetSpawnPointFlag ($05EE46).
Impa_SelectSanctuaryMessage:
{
  REP #$20
  LDA.w #ImpaSanctuaryReactionTable : STA.b $00
  SEP #$20
  LDA.b #ImpaSanctuaryReactionTable>>16 : STA.b $02
  JSL SelectReactionMessage
  RTL
}

; Descending crystal-count thresholds (db threshold : dw msg_id).
; Uses safe existing/placeholder message IDs until scawful approves the exact
; new Hall of Secrets text drafted in maku_impa_dialogue_drafts.md.
ImpaSanctuaryReactionTable:
  db $07 : dw $0027 ; 7+ essences: Master Sword / Shrine of Courage endgame (draft tier 7)
  db $06 : dw $0026 ; 6 essences:  post-D6 -> Kydrog's Dragon Ship (draft tier 6)
  db $05 : dw $0026 ; 5 essences:  post-D5 -> Goron Mines / Desert (draft tier 5)
  db $04 : dw $0026 ; 4 essences:  post-D4 -> Glacia Estate (draft tier 4)
  db $03 : dw $0026 ; 3 essences:  post-D3 -> Kalyxo Docks & Sea Zora (draft tier 3)
  db $02 : dw $0026 ; 2 essences:  post-D2 -> Kalyxo Castle garrison unrest (draft tier 2)
  db $01 : dw $01CB ; 1 essence:   post-D1 -> Toto Ranch & Magic Powder (draft tier 1)
  db $00 : dw $001E ; 0 essences:  post-Abyss greeting + Toadstool Woods/Grotto (draft tier 0)

; Record follower join in Part00Flags so dying before the village hole retains Impa.
; M = 8, X = 8. Called from Zelda_BecomeFollower ($05ED50).
Impa_SetFollowerAndFlag:
{
  LDA.b #$01 : STA.l FollowerId
  LDA.l Part00Flags : ORA.b #!Part00_ImpaJoined : STA.l Part00Flags
  RTL
}

pushpc

; Zelda_AtSanctuary ($05EE06 table / $05EE0C entry):
; Replace vanilla pendant/MapIcon selector ($05EE15-$05EE37) with progression-aware
; Hall of Secrets dispatch while preserving face-Link ($05EE0C-$05EE14),
; Sprite_ShowSolicitedMessage ($05EE38), and Impa_SetSpawnPointFlag ($05EE46).
assert read4($05EE15) == $74AF00A0 || read1($05EE15) == $22, "Zelda_AtSanctuary selector bytes moved"
org $05EE15 ; @hook module=Sprites name=Impa_SelectSanctuaryMessage kind=jsl target=Impa_SelectSanctuaryMessage expected_m=8 expected_x=8 protected_size=7
  JSL Impa_SelectSanctuaryMessage
  JMP.w $EE38 ; continue at vanilla JSL Sprite_ShowSolicitedMessage ($05EE38)
assert pc() == $05EE1C

; Zelda_AtSanctuary
org $05EE46 : JSL Impa_SetSpawnPointFlag ; @hook module=Sprites name=Impa_SetSpawnPointFlag kind=jsl target=Impa_SetSpawnPointFlag

; TODO: Figure out what to do with this
org $05EBCF : LDA $7EF359 : CMP.b #$05

; Module15_0C
; Change overlay that Impa activates after intro
org $029E2E : LDA.l $7EF2A3 : ORA.b #$20 : STA.l $7EF2A3

; Prevent Impa from setting spawn point
org $05ED43
Zelda_BecomeFollower:
STZ.w $02E4
LDA.b #$00 : STA.l $7EF3C8

assert read4($05ED50) == $CC8F01A9 && read2($05ED54) == $7EF3, "Zelda_BecomeFollower FollowerId store moved"
org $05ED50 ; @hook module=Sprites name=Impa_SetFollowerAndFlag kind=jsl target=Impa_SetFollowerAndFlag expected_m=8 expected_x=8 protected_size=6
  JSL Impa_SetFollowerAndFlag
  NOP #2
assert pc() == $05ED56

org $05ED63 : NOP #5

; Prevent Impa from changing the song
org $05ED10
Zelda_ApproachHero:
  NOP #5

pullpc

; Position-triggered follower hints (default off; see Util/macros.asm).
  incsrc "impa_hints.asm"

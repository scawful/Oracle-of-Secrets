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

; set spawn point flag for hall of secrets by impa (+ commit Impa->Zelda reveal on actual talk)
Impa_SetSpawnPointFlag:
{
  STA.l $7EF372
  LDA.l $7EF3D6 : ORA.b #$04 : STA.l $7EF3D6
  JML ImpaZelda_CommitRevealOnTalk
}

; Progression-aware Hall of Secrets / Wayward hint & Impa=Zelda reveal dispatch (Q4 Opt A).
; Named placeholder constants default to existing safe IDs (zero unapproved prose).
!ImpaZelda_MsgReveal     = $02A6 ; approved Act III Impa=Zelda reveal (scawful 2026-12-07)
!ImpaZelda_MsgPostReveal = $02A7 ; approved post-reveal guidance tier in HoS $0012
!ImpaZelda_MsgPeacetime  = $02AB ; approved peacetime greeting after !MakuTree_GameCleared

; Entry: M=8, X=8, DBR=$05 (from Zelda_AtSanctuary $05EE15), X = sprite slot.
; Exit:  A = message lo, Y = message hi; X, DBR, M/X preserved for
;        Sprite_ShowSolicitedMessage ($05EE38) and Impa_SetSpawnPointFlag ($05EE46).
Impa_SelectSanctuaryMessage:
{
  JML Impa_SelectSanctuaryMessage_Long
}

; Descending crystal-count thresholds (db threshold : dw msg_id).
; Approved 2026-11-28 (maku_impa_dialogue_drafts.md -> expanded bank $0240..$0247).
ImpaSanctuaryReactionTable:
  db $07 : dw $0247 ; 7+ essences: Master Sword / Shrine of Courage endgame (tier 7)
  db $06 : dw $0246 ; 6 essences:  post-D6 -> Kydrog's Dragon Ship (tier 6)
  db $05 : dw $0245 ; 5 essences:  post-D5 -> Goron Mines / Desert (tier 5)
  db $04 : dw $0244 ; 4 essences:  post-D4 -> Glacia Estate (tier 4)
  db $03 : dw $0243 ; 3 essences:  post-D3 -> Kalyxo Docks & Sea Zora (tier 3)
  db $02 : dw $0242 ; 2 essences:  post-D2 -> Kalyxo Castle garrison unrest (tier 2)
  db $01 : dw $0241 ; 1 essence:   post-D1 -> Toto Ranch & Magic Powder (tier 1)
  db $00 : dw $0240 ; 0 essences:  post-Abyss greeting + Toadstool Woods/Grotto (tier 0)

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

if defined("DW_Room")
; Sprite_76_Zelda ($05EC9E): swap to mc_impa_zelda_4bpp Revealed Princess Zelda
; in Hall of Secrets ($0012) / Wayward ($23) once !MakuTree_ZeldaRevealed is set.
assert read4($05EC9E) == $0DCE5F22 || read1($05EC9E) == $22, "Sprite_76_Zelda SpriteDraw_Maiden JSL moved"
org $05EC9E ; Sprite_76_Zelda ; @hook module=Sprites name=Impa_DrawOrRevealedZelda kind=jsl target=Impa_DrawOrRevealedZelda expected_m=8 expected_x=8 protected_size=4
  JSL Impa_DrawOrRevealedZelda
assert pc() == $05ECA2
endif

; =========================================================
; Impa = Zelda Reveal & 4BPP Swap (Q4 Opt A, Bank $6A $6A95E0..$6A97FF)
; Reuses existing DreamMemory_ZeldaGfx ($2AF000) & DreamMemory_ZeldaPal ($2AF800)
; from Sprites/NPCs/dream_wisdom.asm without duplicating art bytes.
; =========================================================
org $6A95E0 ; @manifest-org-bank=$6A

; Check whether current map is Hall of Secrets (Indoors $0012) or Wayward Village (OW $23).
; On OW $23 outdoors, yield VRAM $5C60-$5FC0 + PAL_SPR4A to PigMoblin while Moblin Siege
; is active (pre-peacetime) so Revealed Zelda and Siege Moblins never collide.
; Indoors in Hall of Secrets ($0012) PigMoblin never spawns, so reveal always works there.
; Entry/Exit: M=8, X=8, X/Y/DBR preserved; C=1 if at reveal site, C=0 otherwise.
ImpaZelda_IsRevealSite:
{
  LDA.b $1B : BEQ .outdoors
    LDA.b $A0 : CMP.b #$12 : BNE .no
    LDA.b $A1 : BNE .no
    SEC
    RTS
  .outdoors
  LDA.l SavedWorld : BNE .no
  LDA.b $8A : CMP.b #$23 : BNE .no
  LDA.l MakuTreeQuest
  BIT.b #!MakuTree_GameCleared : BNE .allow_ow23
  BIT.b #!MakuTree_SiegeActive : BNE .no
  .allow_ow23
  SEC
  RTS
  .no
  CLC
  RTS
}

; Full progression + reveal + peacetime dispatch for Impa/Zelda at HoS/Wayward.
; Runs EVERY FRAME before Sprite_ShowSolicitedMessage ($05EE38): must NOT commit
; !MakuTree_ZeldaRevealed during active Siege (that happens in ImpaZelda_CommitRevealOnTalk
; after Sprite_ShowSolicitedMessage returns C=1, so $02A6 plays first and Impa does not
; morph prematurely on room entry).
; Entry: M=8, X=8, DBR=$05, X = sprite slot.
; Exit:  A = msg_lo, Y = msg_hi; X, DBR, M=8, X=8 preserved.
Impa_SelectSanctuaryMessage_Long:
{
  LDA.l MakuTreeQuest
  BIT.b #!MakuTree_GameCleared : BNE .peacetime
  BIT.b #!MakuTree_OldMakuDead : BEQ .normal_hints

  ; Old Maku has fallen: handle Q4 Opt A reveal in Hall of Secrets ($0012) / Wayward ($23)
  JSR ImpaZelda_IsRevealSite : BCC .normal_hints
    LDA.l MakuTreeQuest : BIT.b #!MakuTree_ZeldaRevealed : BNE .post_reveal
      ; Pure read-only: return $02A6; ImpaZelda_CommitRevealOnTalk flips the flag on A-press
      LDA.b #(!ImpaZelda_MsgReveal&$FF)
      LDY.b #(!ImpaZelda_MsgReveal>>8)
      RTL
    .post_reveal
    LDA.b #(!ImpaZelda_MsgPostReveal&$FF)
    LDY.b #(!ImpaZelda_MsgPostReveal>>8)
    RTL

  .peacetime
  ; Only flip !MakuTree_ZeldaRevealed & reset SprMiscD ONCE (never per-frame, so 6-stage upload completes!)
  BIT.b #!MakuTree_ZeldaRevealed : BNE .peacetime_msg
    JSR ImpaZelda_CommitReveal
  .peacetime_msg
  LDA.b #(!ImpaZelda_MsgPeacetime&$FF)
  LDY.b #(!ImpaZelda_MsgPeacetime>>8)
  RTL

  .normal_hints
  REP #$20
  LDA.w #ImpaSanctuaryReactionTable : STA.b $00
  SEP #$20
  LDA.b #ImpaSanctuaryReactionTable>>16 : STA.b $02
  JSL SelectReactionMessage
  RTL
}

; Called ONLY from Impa_SetSpawnPointFlag ($05EE46) after Sprite_ShowSolicitedMessage ($05EE38)
; returns C=1 (player actually pressed A to talk to Impa/Zelda).
; Entry/Exit: M=8, X=8, DBR=$05, X = sprite slot preserved.
ImpaZelda_CommitRevealOnTalk:
{
  LDA.l MakuTreeQuest
  BIT.b #!MakuTree_OldMakuDead : BEQ .done
  BIT.b #!MakuTree_ZeldaRevealed : BNE .done
  JSR ImpaZelda_IsRevealSite : BCC .done
    JSR ImpaZelda_CommitReveal
  .done
  RTL
}

; Flip !MakuTree_ZeldaRevealed ($20) and reset SprMiscD,X = 0 once to trigger 6-stage 4BPP swap.
; Entry/Exit: M=8, X=8, DBR & X preserved.
ImpaZelda_CommitReveal:
{
  LDA.l MakuTreeQuest
  ORA.b #!MakuTree_ZeldaRevealed : STA.l MakuTreeQuest
  PHB
  LDA.b #$7E : PHA : PLB
  STZ.w SprMiscD, X
  PLB
  RTS
}

if defined("DW_Room")
; Hook replacing `JSL SpriteDraw_Maiden` ($05EC9E).
; Pre-reveal or outside HoS/Wayward (or OW $23 during active Siege): tail-calls vanilla
; SpriteDraw_Maiden ($0DCE5F). Post-reveal in HoS ($0012) or peacetime Wayward ($23):
; streams Revealed Zelda 4BPP Head+Body poses from DreamMemory_ZeldaGfx + DreamMemory_ZeldaPal
; via the shared $7E1000 NMI stripe queue and renders 2x 16x16 OAM metatiles.
; Entry/Exit: M=8, X=8, DBR=$05, X = sprite slot preserved.
Impa_DrawOrRevealedZelda:
{
  LDA.l MakuTreeQuest : AND.b #!MakuTree_ZeldaRevealed : BEQ .vanilla
  JSR ImpaZelda_IsRevealSite : BCC .vanilla
    PHB
    LDA.b #$7E : PHA : PLB              ; DB=$7E so Spr* / PPU mirrors (.w) hit WRAM
    JSR ImpaZelda_EnsureGfxAndPal
    JSR ImpaZelda_DrawOam
    PLB
    RTL
  .vanilla
  JML $0DCE5F                           ; SpriteDraw_Maiden (vanilla Impa)
}

; Stream Revealed Zelda palette (OBJ Pal 4) and all 6 16x16 metatiles (Down/Up/Side
; Head + Body, 128 B data + 8 B headers = $88 B/frame over 6 frames) by properly
; appending to the shared $7E1000/$7E1002 NMI stripe queue (+ !DW_SprBufSlot3 sync).
; Entry/Exit: M=8, X=8, DB=$7E, X (sprite slot) preserved.
ImpaZelda_EnsureGfxAndPal:
{
  PHX
  ; 1. Ensure DreamMemory_ZeldaPal is loaded into OBJ Palette 4 ($7EC480/$7EC680).
  REP #$20
  LDA.l PAL_SPR4A+$1C : CMP.l DreamMemory_ZeldaPal+$1C : BEQ .pal_ok
    LDX.b #$1E
    .pal_loop
      LDA.l DreamMemory_ZeldaPal, X
      STA.l PALB_SPR4A, X
      STA.l PAL_SPR4A, X
      DEX : DEX : BPL .pal_loop
    SEP #$20
    INC.b $15
    BRA .check_gfx
  .pal_ok
  SEP #$20

  .check_gfx
  PLX
  ; 2. Append 1 metatile ($88 stripe bytes) per frame while $14 <= 1 and SprMiscD,X < 6.
  ;    Skip without advancing SprMiscD if $14 >= 2 (ROM preset) or $1000 >= $0074 (full).
  LDA.b $14 : CMP.b #$02 : BCC +
    RTS
  +
  LDA.w SprMiscD, X : CMP.b #$06 : BCC +
    RTS
  +
    PHX
    REP #$20
    LDA.w $1000 : CMP.w #$0074 : BCC +                ; need $88 + 1 <= $FE bytes in $1002..$10FF
      SEP #$20 : PLX : RTS
    +
    STA.b $02                                         ; $02-$03 = existing $1000 cursor
    SEP #$20

    LDA.w SprMiscD, X
    ASL A : STA.b $00 : ASL A : CLC : ADC.b $00 : TAX ; stage * 6
    REP #$20
    LDA.l ImpaZelda_UploadTable+0, X : STA.b $00      ; src offset (top row) in DreamMemory_ZeldaGfx
    LDA.l ImpaZelda_UploadTable+2, X : STA.b $04      ; VRAM big-endian top
    LDA.l ImpaZelda_UploadTable+4, X : STA.b $06      ; VRAM big-endian bot

    REP #$10
    LDY.b $02                                         ; Y = $1000 cursor
    LDA.b $04 : STA.w $1002, Y                        ; top row VRAM address (BE)
    LDA.w #$3F00 : STA.w $1004, Y                     ; 64 bytes horizontal
    LDA.b $06 : STA.w $1046, Y                        ; bot row VRAM address (BE)
    LDA.w #$3F00 : STA.w $1048, Y                     ; 64 bytes horizontal

    ; Copy 64 B top half + 64 B bottom half (+$0200) to stripe queue AND !DW_SprBufSlot3.
    TYA : CLC : ADC.w #$0040 : STA.b $08              ; Y end = cursor + $40
    LDX.b $00
    .copy_loop
      LDA.l DreamMemory_ZeldaGfx, X
      STA.w $1006, Y
      STA.l !DW_SprBufSlot3, X
      LDA.l DreamMemory_ZeldaGfx+$0200, X
      STA.w $104A, Y
      STA.l !DW_SprBufSlot3+$0200, X
      INX : INX
      INY : INY
      CPY.b $08 : BNE .copy_loop

    ; Advance $1000 cursor by $88 bytes and write $FF terminator at $1002 + new_cursor.
    LDA.b $02 : CLC : ADC.w #$0088 : STA.w $1000 : TAY
    SEP #$20
    LDA.b #$FF : STA.w $1002, Y
    LDA.b #$01 : STA.b $14                            ; arm NMI $7E1002 stripe drain (keep 1 if set)
    SEP #$10
    PLX
    INC.w SprMiscD, X
    RTS
}

; Render 2x 16x16 OAM metatiles for Revealed Princess Zelda (head at Y-12, body at Y-4;
; matches hyrule_dream.asm:254). Entry/Exit: M=8, X=8, DB=$7E, X preserved.
ImpaZelda_DrawOam:
{
  LDA.b #$08 : JSL Sprite_OAM_AllocateDeferToPlayer
  JSL Sprite_PrepOamCoord : BCS .offscreen

  PHX
  LDA.w SprMiscE, X : AND.b #$03 : TAX                ; 0=Up, 1=Down, 2=Left, 3=Right
  LDA.l ImpaZelda_HeadChr, X : STA.b $06
  LDA.l ImpaZelda_BodyChr, X : STA.b $07
  LDA.l ImpaZelda_Props, X   : STA.b $08

  ; Piece 0: Head (X = $00, Y = $02 - 12)
  LDY.b #$00
  REP #$20
  LDA.b $00 : STA.b ($90), Y
  AND.w #$0100 : XBA : ORA.w #$0002 : STA.b $0A
  INY
  LDA.b $02 : SEC : SBC.w #$000C : STA.b ($90), Y
  SEP #$20
  INY
  LDA.b $06 : STA.b ($90), Y
  INY
  LDA.b $08 : STA.b ($90), Y
  LDY.b #$00 : LDA.b $0A : STA.b ($92), Y

  ; Piece 1: Body (X = $00, Y = $02 - 4)
  LDY.b #$04
  REP #$20
  LDA.b $00 : STA.b ($90), Y
  INY
  LDA.b $02 : SEC : SBC.w #$0004 : STA.b ($90), Y
  SEP #$20
  INY
  LDA.b $07 : STA.b ($90), Y
  INY
  LDA.b $08 : STA.b ($90), Y
  LDY.b #$01 : LDA.b $0A : STA.b ($92), Y

  PLX
  .offscreen
  RTS
}

; 6 bytes per upload stage (all 6 Head + Body metatiles): dw src_offset_top, vram_be_top, vram_be_bot
ImpaZelda_UploadTable:
  dw $00C0, $605C, $605D ; Stage 0: Head Down ($C6/$D6) -> VRAM $5C60/$5D60
  dw $04C0, $605E, $605F ; Stage 1: Body Down ($E6/$F6) -> VRAM $5E60/$5F60
  dw $0140, $A05C, $A05D ; Stage 2: Head Up   ($CA/$DA) -> VRAM $5CA0/$5DA0
  dw $0540, $A05E, $A05F ; Stage 3: Body Up   ($EA/$FA) -> VRAM $5EA0/$5FA0
  dw $0180, $C05C, $C05D ; Stage 4: Head Side ($CC/$DC) -> VRAM $5CC0/$5DC0
  dw $0580, $C05E, $C05F ; Stage 5: Body Side ($EC/$FC) -> VRAM $5EC0/$5FC0

; Facing tables indexed by (SprMiscE & 3): 0=Up, 1=Down, 2=Left, 3=Right
ImpaZelda_HeadChr:
  db $CA, $C6, $CC, $CC
ImpaZelda_BodyChr:
  db $EA, $E6, $EC, $EC
ImpaZelda_Props:
  db $39, $39, $39, $79  ; OBJ Pal 4, prio 3, NT1 ($79 = H-flip Right)
endif

assert pc() <= $6A9800, "Impa=Zelda reveal/draw exceeded Bank $6A slice ($6A95E0..$6A97FF)"

pullpc

; Position-triggered follower hints (default off; see Util/macros.asm).
  incsrc "impa_hints.asm"

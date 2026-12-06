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

; Progression-aware Hall of Secrets / Wayward hint & Impa=Zelda reveal dispatch (Q4 Opt A).
; Named placeholder constants default to existing safe IDs (zero unapproved prose).
!ImpaZelda_MsgReveal     = $0247 ; placeholder until scawful approves Impa=Zelda reveal prose
!ImpaZelda_MsgPostReveal = $0247 ; placeholder post-reveal guidance tier in HoS/Wayward
!ImpaZelda_MsgPeacetime  = $0240 ; placeholder peacetime greeting after !MakuTree_GameCleared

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
; Impa = Zelda Reveal & 4BPP Swap (Q4 Opt A, Bank $6A $6A9600..$6A97FF)
; Reuses existing DreamMemory_ZeldaGfx ($2AF000) & DreamMemory_ZeldaPal ($2AF800)
; from Sprites/NPCs/dream_wisdom.asm without duplicating art bytes.
; =========================================================
org $6A9600 ; @manifest-org-bank=$6A

; Check whether current map is Hall of Secrets (Indoors $0012) or Wayward Village (OW $23).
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
  SEC
  RTS
  .no
  CLC
  RTS
}

; Full progression + reveal + peacetime dispatch for Impa/Zelda at HoS/Wayward.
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
      ORA.b #!MakuTree_ZeldaRevealed : STA.l MakuTreeQuest
      ; Reset per-sprite 4BPP upload stage (SprMiscD,X = $7E0E90,X) to trigger swap immediately
      PHB
      LDA.b #$7E : PHA : PLB
      STZ.w SprMiscD, X
      PLB
      LDA.b #(!ImpaZelda_MsgReveal&$FF)
      LDY.b #(!ImpaZelda_MsgReveal>>8)
      RTL
    .post_reveal
    LDA.b #(!ImpaZelda_MsgPostReveal&$FF)
    LDY.b #(!ImpaZelda_MsgPostReveal>>8)
    RTL

  .peacetime
  ORA.b #!MakuTree_ZeldaRevealed : STA.l MakuTreeQuest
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

if defined("DW_Room")
; Hook replacing `JSL SpriteDraw_Maiden` ($05EC9E).
; Pre-reveal or outside HoS/Wayward: tail-calls vanilla SpriteDraw_Maiden ($0DCE5F).
; Post-reveal in HoS ($0012) or Wayward ($23): streams Revealed Zelda 4BPP poses from
; DreamMemory_ZeldaGfx + DreamMemory_ZeldaPal and renders 2x 16x16 OAM metatiles.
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

; Stream Revealed Zelda palette (OBJ Pal 4) and 3 directional 16x16 poses (Down/Up/Side,
; 128 B/frame over 3 frames via $7E1002 VRAM stripe + !DW_SprBufSlot3 sync) with 0 new WRAM.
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
  ; 2. Upload 1 directional 16x16 pose (128 B) per frame while $14 == 0 and SprMiscD,X < 3.
  LDA.b $14 : BNE .done
  LDA.w SprMiscD, X : CMP.b #$03 : BCS .done
    PHX
    ASL A : STA.b $00 : ASL A : CLC : ADC.b $00 : TAX ; stage * 6
    REP #$20
    LDA.l ImpaZelda_UploadTable+0, X : STA.b $00      ; src offset (top) in DreamMemory_ZeldaGfx
    LDA.l ImpaZelda_UploadTable+2, X : STA.l $7E1002  ; VRAM big-endian top
    LDA.w #$3F00 : STA.l $7E1004                      ; 64 bytes
    LDA.l ImpaZelda_UploadTable+4, X : STA.l $7E1046  ; VRAM big-endian bot
    LDA.w #$3F00 : STA.l $7E1048                      ; 64 bytes

    ; Copy 64 B top half + 64 B bottom half (+$0200) to stripe buffer AND !DW_SprBufSlot3.
    REP #$10
    LDX.b $00
    LDY.w #$0000
    .copy_loop
      LDA.l DreamMemory_ZeldaGfx, X
      STA.w $1006, Y
      STA.l !DW_SprBufSlot3, X
      LDA.l DreamMemory_ZeldaGfx+$0200, X
      STA.w $104A, Y
      STA.l !DW_SprBufSlot3+$0200, X
      INX : INX
      INY : INY
      CPY.w #$0040 : BNE .copy_loop
    SEP #$30
    LDA.b #$FF : STA.l $7E108A                        ; stripe terminator
    INC.b $14                                         ; trigger NMI VRAM DMA
    PLX
    INC.w SprMiscD, X
  .done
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

; 6 bytes per upload stage: dw src_offset_top, vram_be_top, vram_be_bot
ImpaZelda_UploadTable:
  dw $00C0, $605C, $605D ; Stage 0: Col 3 Down ($C6/$E6) -> VRAM $5C60/$5D60
  dw $0140, $A05C, $A05D ; Stage 1: Col 5 Up   ($CA/$EA) -> VRAM $5CA0/$5DA0
  dw $0180, $C05C, $C05D ; Stage 2: Col 6 Side ($CC/$EC) -> VRAM $5CC0/$5DC0

; Facing tables indexed by (SprMiscE & 3): 0=Up, 1=Down, 2=Left, 3=Right
ImpaZelda_HeadChr:
  db $CA, $C6, $CC, $CC
ImpaZelda_BodyChr:
  db $EA, $E6, $EC, $EC
ImpaZelda_Props:
  db $39, $39, $39, $79  ; OBJ Pal 4, prio 3, NT1 ($79 = H-flip Right)
endif

assert pc() <= $6A9800, "Impa=Zelda reveal/draw exceeded Bank $6A slice ($6A9600..$6A97FF)"

pullpc

; Position-triggered follower hints (default off; see Util/macros.asm).
  incsrc "impa_hints.asm"

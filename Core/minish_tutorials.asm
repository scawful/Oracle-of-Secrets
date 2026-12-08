; Source-built replacements for the three Minish walk-on tutorials.
; Included after the expanded bank's $FF, so the sequential walker ignores
; this helper/data and all existing expanded message IDs remain unchanged.
; Core/messages.org and Core/messages_es.org retain the readable references.

pushpc
; Replace only the original CreateMessagePointers epilogue. The routine has
; already built every three-byte pointer, with M/X=16 and the caller DBR saved.
assert read4($0ED447) == $6BAB30E2, "CreateMessagePointers epilogue moved"
org $0ED447 ; @hook module=Core name=MinishTutorialPointers kind=jml target=MinishTutorialPointers expected_m=16 expected_x=16 expected_exit_m=8 expected_exit_x=8
  JML MinishTutorialPointers
assert pc() == $0ED44B, "Minish tutorial hook exceeded vanilla epilogue"
pullpc

; Relocated from tight Bank $2F tail into Wave 1 Bank $6A slice ($6A9800-$6A9FFF)
; so expanded messages ($0281-$0288+) stay cleanly below $2FFE00.
; RenderText_ParseMessage reads 24-bit pointers via LDA [$04],Y from any bank.
pushpc
org $6A9800 ; @manifest-org-bank=$6A

MinishTutorialPointers:
{
  ; Preserve the accumulator; X/Y and the direct-page scratch stay untouched.
  ; RenderText_ParseMessage reads the offset at +0 and bank at +2, then uses
  ; LDA [$04],Y ($0EC50B), so each override must replace all three bytes.
  PHA
  ; Keep the Fortune Teller's original fortune index and window position.
  LDA.l $7F71C0+($26B*3) : STA.l $7F71C0+($0EC*3)
  LDA.w #MinishTutorial_038 : STA.l $7F71C0+($038*3)
  LDA.w #ImpaTelepathy_036 : STA.l $7F71C0+($036*3)
  LDA.w #EonOwl_0E6 : STA.l $7F71C0+($0E6*3)
  LDA.w #MinishTutorial_15B : STA.l $7F71C0+($15B*3)
  LDA.w #MinishTutorial_15C : STA.l $7F71C0+($15C*3)
  LDA.w #Kaepora_146 : STA.l $7F71C0+($146*3)
  LDA.w #MasterSword_06F : STA.l $7F71C0+($06F*3)
  LDA.w #FinaleTriforceSpeech_173 : STA.l $7F71C0+($173*3) ; Core/finale_triforce_speech.asm
  LDA.w #FaroreMeadowBlade_070 : STA.l $7F71C0+($070*3) ; Core/farore_meadow_blade_070.asm
  LDA.w #FaroreCrystalRescue_138 : STA.l $7F71C0+($138*3) ; Core/farore_crystal_rescue_138.asm (bank $6A)
  LDA.w #QuarterMagic_29A : STA.l $7F71C0+($29A*3) ; Abyss Volcanic $2A Quarter Magic receipt (bank $6A)
  LDA.w #AbyssConnectorSign_0C2 : STA.l $7F71C0+($0C2*3) ; OW $51 Crossroads + Minish Stump sign (bank $6A)
  LDA.w #KikiBanana_11B : STA.l $7F71C0+($11B*3) ; Kiki Tail Palace 5-Banana offer (bank $2E)
  LDA.w #KikiBanana_11D : STA.l $7F71C0+($11D*3) ; Kiki Tail Palace 5-Banana thanks (bank $2E)
  LDA.w #KikiBanana_11E : STA.l $7F71C0+($11E*3) ; Kiki 1-Banana follow offer (bank $2E)
  SEP #$20
  LDA.l $7F71C2+($26B*3) : STA.l $7F71C2+($0EC*3)
  LDA.b #MinishTutorial_038>>16 : STA.l $7F71C2+($038*3)
  LDA.b #ImpaTelepathy_036>>16 : STA.l $7F71C2+($036*3)
  LDA.b #EonOwl_0E6>>16 : STA.l $7F71C2+($0E6*3)
  LDA.b #MinishTutorial_15B>>16 : STA.l $7F71C2+($15B*3)
  LDA.b #MinishTutorial_15C>>16 : STA.l $7F71C2+($15C*3)
  LDA.b #Kaepora_146>>16 : STA.l $7F71C2+($146*3)
  LDA.b #MasterSword_06F>>16 : STA.l $7F71C2+($06F*3)
  LDA.b #FinaleTriforceSpeech_173>>16 : STA.l $7F71C2+($173*3)
  LDA.b #FaroreMeadowBlade_070>>16 : STA.l $7F71C2+($070*3)
  LDA.b #FaroreCrystalRescue_138>>16 : STA.l $7F71C2+($138*3)
  LDA.b #QuarterMagic_29A>>16 : STA.l $7F71C2+($29A*3)
  LDA.b #AbyssConnectorSign_0C2>>16 : STA.l $7F71C2+($0C2*3)
  LDA.b #KikiBanana_11B>>16 : STA.l $7F71C2+($11B*3)
  LDA.b #KikiBanana_11D>>16 : STA.l $7F71C2+($11D*3)
  LDA.b #KikiBanana_11E>>16 : STA.l $7F71C2+($11E*3)
  REP #$20
  JSL CrescentThieves_InstallMessagePointers
  JSL Act3Dialogue_InstallMessagePointers
  JSL GoronDialogue_InstallMessagePointers
if !ENABLE_MINISH_WORLD_CONTENT == 1
  JSL MinishWorld_InstallMessagePointers
endif
  PLA
  ; Replay SEP #$30 / PLB / RTL; PLB consumes the original routine's PHB.
  SEP #$30
  PLB
  RTL
}

MinishTutorial_038:
; Shrine of Origins[2][3][K][V]The True Hero will reveal the[V]path forward by stepping onto[V]the magical pot.
  db $12, $21, $2B, $22, $27, $1E, $59, $28, $1F, $59, $0E, $2B, $22, $20, $22, $27
  db $2C, $75, $76, $7E, $73, $13, $21, $1E, $59, $13, $2B, $2E, $1E, $59, $07, $1E
  db $2B, $28, $59, $30, $22, $25, $25, $59, $2B, $1E, $2F, $1E, $1A, $25, $59, $2D
  db $21, $1E, $73, $29, $1A, $2D, $21, $59, $1F, $28, $2B, $30, $1A, $2B, $1D, $59
  db $1B, $32, $59, $2C, $2D, $1E, $29, $29, $22, $27, $20, $59, $28, $27, $2D, $28
  db $73, $2D, $21, $1E, $59, $26, $1A, $20, $22, $1C, $1A, $25, $59, $29, $28, $2D
  db $41, $7F

MinishTutorial_15B:
; Oh? Who are you, stranger?[2]This place is the Eon Abyss,[3]a dark reflection of Kalyxo.[K][V]Evil magic has twisted it[V]into something sinister and[V]dangerous.[K][V]The Golden Power here can[V]change your form to match[V]your heart and mind.[K][V]I am always changing my mind,[V]so I turned into a ball.[...][V]But if you find a magic stump,[K][V]step onto it to shrink[V]and navigate through small[V]spaces in this dark world.[K]
  db $0E, $21, $3F, $59, $16, $21, $28, $59, $1A, $2B, $1E, $59, $32, $28, $2E, $42
  db $59, $2C, $2D, $2B, $1A, $27, $20, $1E, $2B, $3F, $75, $13, $21, $22, $2C, $59
  db $29, $25, $1A, $1C, $1E, $59, $22, $2C, $59, $2D, $21, $1E, $59, $04, $28, $27
  db $59, $00, $1B, $32, $2C, $2C, $42, $76, $1A, $59, $1D, $1A, $2B, $24, $59, $2B
  db $1E, $1F, $25, $1E, $1C, $2D, $22, $28, $27, $59, $28, $1F, $59, $0A, $1A, $25
  db $32, $31, $28, $41, $7E, $73, $04, $2F, $22, $25, $59, $26, $1A, $20, $22, $1C
  db $59, $21, $1A, $2C, $59, $2D, $30, $22, $2C, $2D, $1E, $1D, $59, $22, $2D, $73
  db $22, $27, $2D, $28, $59, $2C, $28, $26, $1E, $2D, $21, $22, $27, $20, $59, $2C
  db $22, $27, $22, $2C, $2D, $1E, $2B, $59, $1A, $27, $1D, $73, $1D, $1A, $27, $20
  db $1E, $2B, $28, $2E, $2C, $41, $7E, $73, $13, $21, $1E, $59, $06, $28, $25, $1D
  db $1E, $27, $59, $0F, $28, $30, $1E, $2B, $59, $21, $1E, $2B, $1E, $59, $1C, $1A
  db $27, $73, $1C, $21, $1A, $27, $20, $1E, $59, $32, $28, $2E, $2B, $59, $1F, $28
  db $2B, $26, $59, $2D, $28, $59, $26, $1A, $2D, $1C, $21, $73, $32, $28, $2E, $2B
  db $59, $21, $1E, $1A, $2B, $2D, $59, $1A, $27, $1D, $59, $26, $22, $27, $1D, $41
  db $7E, $73, $08, $59, $1A, $26, $59, $1A, $25, $30, $1A, $32, $2C, $59, $1C, $21
  db $1A, $27, $20, $22, $27, $20, $59, $26, $32, $59, $26, $22, $27, $1D, $42, $73
  db $2C, $28, $59, $08, $59, $2D, $2E, $2B, $27, $1E, $1D, $59, $22, $27, $2D, $28
  db $59, $1A, $59, $1B, $1A, $25, $25, $41, $43, $73, $01, $2E, $2D, $59, $22, $1F
  db $59, $32, $28, $2E, $59, $1F, $22, $27, $1D, $59, $1A, $59, $26, $1A, $20, $22
  db $1C, $59, $2C, $2D, $2E, $26, $29, $42, $7E, $73, $2C, $2D, $1E, $29, $59, $28
  db $27, $2D, $28, $59, $22, $2D, $59, $2D, $28, $59, $2C, $21, $2B, $22, $27, $24
  db $73, $1A, $27, $1D, $59, $27, $1A, $2F, $22, $20, $1A, $2D, $1E, $59, $2D, $21
  db $2B, $28, $2E, $20, $21, $59, $2C, $26, $1A, $25, $25, $73, $2C, $29, $1A, $1C
  db $1E, $2C, $59, $22, $27, $59, $2D, $21, $22, $2C, $59, $1D, $1A, $2B, $24, $59
  db $30, $28, $2B, $25, $1D, $41, $7E, $7F

MinishTutorial_15C:
; You didn't change your shape?[2]Well, don't forget, if you want[3]to get through tight spaces, [K][V]step onto a magic stump![V]Step off and back on to grow.
  db $18, $28, $2E, $59, $1D, $22, $1D, $27, $51, $2D, $59, $1C, $21, $1A, $27, $20
  db $1E, $59, $32, $28, $2E, $2B, $59, $2C, $21, $1A, $29, $1E, $3F, $75, $16, $1E
  db $25, $25, $42, $59, $1D, $28, $27, $51, $2D, $59, $1F, $28, $2B, $20, $1E, $2D
  db $42, $59, $22, $1F, $59, $32, $28, $2E, $59, $30, $1A, $27, $2D, $76, $2D, $28
  db $59, $20, $1E, $2D, $59, $2D, $21, $2B, $28, $2E, $20, $21, $59, $2D, $22, $20
  db $21, $2D, $59, $2C, $29, $1A, $1C, $1E, $2C, $42, $59, $7E, $73, $2C, $2D, $1E
  db $29, $59, $28, $27, $2D, $28, $59, $1A, $59, $26, $1A, $20, $22, $1C, $59, $2C
  db $2D, $2E, $26, $29, $3E, $73, $12, $2D, $1E, $29, $59, $28, $1F, $1F, $59, $1A
  db $27, $1D, $59, $1B, $1A, $1C, $24, $59, $28, $27, $59, $2D, $28, $59, $20, $2B
  db $28, $30, $41, $7F

EonOwl_0E6:
; Approved 3-box $50 Eon Abyss Owl text (scawful 2026-11-29, DECISIONS_2026-11-29.md §2; mirrors Core/messages.org ** E6):
; Hoo hoo! The Moon Pearl has[2]lifted the curse, [L], yet[3]you are not alone here.[K][V]Tiny critters dwell in the[V]Forest of Dreams, using paths[V]and doors too small for you.[K][V]Stand still on a hollow stump[V]to walk as they do. The blade[V]waits at the forest's heart.
  db $07, $28, $28, $59, $21, $28, $28, $3E, $59, $13, $21, $1E, $59, $0C, $28, $28
  db $27, $59, $0F, $1E, $1A, $2B, $25, $59, $21, $1A, $2C, $75, $25, $22, $1F, $2D
  db $1E, $1D, $59, $2D, $21, $1E, $59, $1C, $2E, $2B, $2C, $1E, $42, $59, $6A, $42
  db $59, $32, $1E, $2D, $76, $32, $28, $2E, $59, $1A, $2B, $1E, $59, $27, $28, $2D
  db $59, $1A, $25, $28, $27, $1E, $59, $21, $1E, $2B, $1E, $41, $7E, $73, $13, $22
  db $27, $32, $59, $1C, $2B, $22, $2D, $2D, $1E, $2B, $2C, $59, $1D, $30, $1E, $25
  db $25, $59, $22, $27, $59, $2D, $21, $1E, $73, $05, $28, $2B, $1E, $2C, $2D, $59
  db $28, $1F, $59, $03, $2B, $1E, $1A, $26, $2C, $42, $59, $2E, $2C, $22, $27, $20
  db $59, $29, $1A, $2D, $21, $2C, $73, $1A, $27, $1D, $59, $1D, $28, $28, $2B, $2C
  db $59, $2D, $28, $28, $59, $2C, $26, $1A, $25, $25, $59, $1F, $28, $2B, $59, $32
  db $28, $2E, $41, $7E, $73, $12, $2D, $1A, $27, $1D, $59, $2C, $2D, $22, $25, $25
  db $59, $28, $27, $59, $1A, $59, $21, $28, $25, $25, $28, $30, $59, $2C, $2D, $2E
  db $26, $29, $73, $2D, $28, $59, $30, $1A, $25, $24, $59, $1A, $2C, $59, $2D, $21
  db $1E, $32, $59, $1D, $28, $41, $59, $13, $21, $1E, $59, $1B, $25, $1A, $1D, $1E
  db $73, $30, $1A, $22, $2D, $2C, $59, $1A, $2D, $59, $2D, $21, $1E, $59, $1F, $28
  db $2B, $1E, $2C, $2D, $51, $2C, $59, $21, $1E, $1A, $2B, $2D, $41, $7F

Kaepora_146:
; Approved Kaepora Song of Soaring text (scawful 2026-11-29, decisions.org Kaepora/Soaring entry item 7;
; mirrors Core/messages.org ** 146). Drops the outdated L/R song-switch and Kydrog's-lair lines.
; The closing [CH2I] ($68) choice is unchanged: KaeporaGaebora_Respond reads the answer.
; Hoo hoot! [L]...[2]Look up here![3]You have done well to make it[K][V]this far. Hoo hoot![V]That Ocarina of yours holds[V]the Song of Soaring. Play it[K][V]to fly back to any place[V]you have already been.[V]Hoo hoot![K][V]But Abyss skies are wild.[V]There, seek the owl who[V]waits by the windmill.[K][V]Did you get all that?[V]    > Nope, tell me again.[V]       Yes, totally![CH2I]
  db $07, $28, $28, $59, $21, $28, $28, $2D, $3E, $59, $6A, $41, $41, $41, $75, $0B
  db $28, $28, $24, $59, $2E, $29, $59, $21, $1E, $2B, $1E, $3E, $76, $18, $28, $2E
  db $59, $21, $1A, $2F, $1E, $59, $1D, $28, $27, $1E, $59, $30, $1E, $25, $25, $59
  db $2D, $28, $59, $26, $1A, $24, $1E, $59, $22, $2D, $7E, $73, $2D, $21, $22, $2C
  db $59, $1F, $1A, $2B, $41, $59, $07, $28, $28, $59, $21, $28, $28, $2D, $3E, $73
  db $13, $21, $1A, $2D, $59, $0E, $1C, $1A, $2B, $22, $27, $1A, $59, $28, $1F, $59
  db $32, $28, $2E, $2B, $2C, $59, $21, $28, $25, $1D, $2C, $73, $2D, $21, $1E, $59
  db $12, $28, $27, $20, $59, $28, $1F, $59, $12, $28, $1A, $2B, $22, $27, $20, $41
  db $59, $0F, $25, $1A, $32, $59, $22, $2D, $7E, $73, $2D, $28, $59, $1F, $25, $32
  db $59, $1B, $1A, $1C, $24, $59, $2D, $28, $59, $1A, $27, $32, $59, $29, $25, $1A
  db $1C, $1E, $73, $32, $28, $2E, $59, $21, $1A, $2F, $1E, $59, $1A, $25, $2B, $1E
  db $1A, $1D, $32, $59, $1B, $1E, $1E, $27, $41, $73, $07, $28, $28, $59, $21, $28
  db $28, $2D, $3E, $7E, $73, $01, $2E, $2D, $59, $00, $1B, $32, $2C, $2C, $59, $2C
  db $24, $22, $1E, $2C, $59, $1A, $2B, $1E, $59, $30, $22, $25, $1D, $41, $73, $13
  db $21, $1E, $2B, $1E, $42, $59, $2C, $1E, $1E, $24, $59, $2D, $21, $1E, $59, $28
  db $30, $25, $59, $30, $21, $28, $73, $30, $1A, $22, $2D, $2C, $59, $1B, $32, $59
  db $2D, $21, $1E, $59, $30, $22, $27, $1D, $26, $22, $25, $25, $41, $7E, $73, $03
  db $22, $1D, $59, $32, $28, $2E, $59, $20, $1E, $2D, $59, $1A, $25, $25, $59, $2D
  db $21, $1A, $2D, $3F, $73, $59, $59, $59, $59, $44, $59, $0D, $28, $29, $1E, $42
  db $59, $2D, $1E, $25, $25, $59, $26, $1E, $59, $1A, $20, $1A, $22, $27, $41, $73
  db $59, $59, $59, $59, $59, $59, $59, $18, $1E, $2C, $42, $59, $2D, $28, $2D, $1A
  db $25, $25, $32, $3E, $68, $7F

MasterSword_06F:
; Approved Q6 Opt A Master Sword receipt (scawful 2026-12-06; mirrors Core/messages.org ** 6F).
; [W:02][S:03]You've obtained the legendary[2]Master Sword! With it, you can[3]shatter the veil of the[K][V]Eon Abyss!
; Verified VWF widths: 162 / 161 / 124 / 56 px (all <= 168 px).
  db $6B, $02, $7A, $03, $18, $28, $2E, $51, $2F, $1E, $59, $28, $1B, $2D, $1A, $22
  db $27, $1E, $1D, $59, $2D, $21, $1E, $59, $25, $1E, $20, $1E, $27, $1D, $1A, $2B
  db $32, $75, $0C, $1A, $2C, $2D, $1E, $2B, $59, $12, $30, $28, $2B, $1D, $3E, $59
  db $16, $22, $2D, $21, $59, $22, $2D, $42, $59, $32, $28, $2E, $59, $1C, $1A, $27
  db $76, $2C, $21, $1A, $2D, $2D, $1E, $2B, $59, $2D, $21, $1E, $59, $2F, $1E, $22
  db $25, $59, $28, $1F, $59, $2D, $21, $1E, $7E, $73, $04, $28, $27, $59, $00, $1B
  db $32, $2C, $2C, $3E, $7F

; Keep inside $6A9800-$6A9EFF ($6A9F00-$6A9FFF reserved for DreamRoom_CourageStage).
assert pc() <= $6A9F00, "Minish tutorials crossed Bank $6A slice ($6A9800-$6A9EFF)"

; Tail of Bank $6A OcarinaEngine slice ($6AA000-$6AAFFF; engine ends ~$6AA37F).
org $6AAD40 ; @manifest-org-bank=$6A
AbyssConnectorSign_0C2:
; Approved OW $51 Crossroads + SW Minish secret sign (scawful 2026-12-07).
; North - Temporal Pyramid[2]East - Lupo Foothills[3]South - Forest of Dreams[K][V]Shrink at the stump to[V]slip between the west[V]twin stones.
  db $0D, $28, $2B, $2D, $21, $59, $40, $59, $13, $1E, $26, $29, $28, $2B, $1A, $25
  db $59, $0F, $32, $2B, $1A, $26, $22, $1D, $75, $04, $1A, $2C, $2D, $59, $40, $59
  db $0B, $2E, $29, $28, $59, $05, $28, $28, $2D, $21, $22, $25, $25, $2C, $76, $12
  db $28, $2E, $2D, $21, $59, $40, $59, $05, $28, $2B, $1E, $2C, $2D, $59, $28, $1F
  db $59, $03, $2B, $1E, $1A, $26, $2C, $7E, $73, $12, $21, $2B, $22, $27, $24, $59
  db $1A, $2D, $59, $2D, $21, $1E, $59, $2C, $2D, $2E, $26, $29, $59, $2D, $28, $73
  db $2C, $25, $22, $29, $59, $1B, $1E, $2D, $30, $1E, $1E, $27, $59, $2D, $21, $1E
  db $59, $30, $1E, $2C, $2D, $73, $2D, $30, $22, $27, $59, $2C, $2D, $28, $27, $1E
  db $2C, $41, $7F
assert pc() <= $6AAE00, "AbyssConnectorSign_0C2 crossed $6AAE00"

org $6AAE00 ; @manifest-org-bank=$6A
ImpaTelepathy_036:
; Source-owned override for vanilla $0036 (Impa Telepathic Abyss on Module $15 landing).
; Replaces stale "Shrine of Origins, west of the great pyramid" text in Roms/oos168.sfc
; with directions to Girl Maku's roots ($5A <-> $014C) for the Moon Pearl.
; [W:02][S:03]I sense your despair[...][2]Kydrog has cast you into the[3]Eon Abyss, a place where time[K][V]stands still. You must find the[V]Moon Pearl. It will protect you[V]against the dark magic here.[K][V]Seek the young Maku Tree to[V]the south - its roots shelter[V]the Pearl. Once you return to[K][V]Kalyxo, seek the Great Maku[V]Tree. Good luck, [L][...]
  db $6B, $02, $7A, $03, $08, $59, $2C, $1E, $27, $2C, $1E, $59, $32, $28, $2E, $2B
  db $59, $1D, $1E, $2C, $29, $1A, $22, $2B, $43, $75, $0A, $32, $1D, $2B, $28, $20
  db $59, $21, $1A, $2C, $59, $1C, $1A, $2C, $2D, $59, $32, $28, $2E, $59, $22, $27
  db $2D, $28, $59, $2D, $21, $1E, $76, $04, $28, $27, $59, $00, $1B, $32, $2C, $2C
  db $42, $59, $1A, $59, $29, $25, $1A, $1C, $1E, $59, $30, $21, $1E, $2B, $1E, $59
  db $2D, $22, $26, $1E, $7E, $73, $2C, $2D, $1A, $27, $1D, $2C, $59, $2C, $2D, $22
  db $25, $25, $41, $59, $18, $28, $2E, $59, $26, $2E, $2C, $2D, $59, $1F, $22, $27
  db $1D, $59, $2D, $21, $1E, $73, $0C, $28, $28, $27, $59, $0F, $1E, $1A, $2B, $25
  db $41, $59, $08, $2D, $59, $30, $22, $25, $25, $59, $29, $2B, $28, $2D, $1E, $1C
  db $2D, $59, $32, $28, $2E, $73, $1A, $20, $1A, $22, $27, $2C, $2D, $59, $2D, $21
  db $1E, $59, $1D, $1A, $2B, $24, $59, $26, $1A, $20, $22, $1C, $59, $21, $1E, $2B
  db $1E, $41, $7E, $73, $12, $1E, $1E, $24, $59, $2D, $21, $1E, $59, $32, $28, $2E
  db $27, $20, $59, $0C, $1A, $24, $2E, $59, $13, $2B, $1E, $1E, $59, $2D, $28, $73
  db $2D, $21, $1E, $59, $2C, $28, $2E, $2D, $21, $59, $40, $59, $22, $2D, $2C, $59
  db $2B, $28, $28, $2D, $2C, $59, $2C, $21, $1E, $25, $2D, $1E, $2B, $73, $2D, $21
  db $1E, $59, $0F, $1E, $1A, $2B, $25, $41, $59, $0E, $27, $1C, $1E, $59, $32, $28
  db $2E, $59, $2B, $1E, $2D, $2E, $2B, $27, $59, $2D, $28, $7E, $73, $0A, $1A, $25
  db $32, $31, $28, $42, $59, $2C, $1E, $1E, $24, $59, $2D, $21, $1E, $59, $06, $2B
  db $1E, $1A, $2D, $59, $0C, $1A, $24, $2E, $73, $13, $2B, $1E, $1E, $41, $59, $06
  db $28, $28, $1D, $59, $25, $2E, $1C, $24, $42, $59, $6A, $43, $7F

QuarterMagic_29A:
; Approved Q9 Option A Quarter Magic pickup (scawful 2026-12-07; mirrors Core/messages.org ** 29A).
; You obtained Quarter Magic![2]Your magic consumption is[3]cut to a quarter!
  db $18, $28, $2E, $59, $28, $1B, $2D, $1A, $22, $27, $1E, $1D, $59, $10, $2E, $1A
  db $2B, $2D, $1E, $2B, $59, $0C, $1A, $20, $22, $1C, $3E, $75, $18, $28, $2E, $2B
  db $59, $26, $1A, $20, $22, $1C, $59, $1C, $28, $27, $2C, $2E, $26, $29, $2D, $22
  db $28, $27, $59, $22, $2C, $76, $1C, $2E, $2D, $59, $2D, $28, $59, $1A, $59, $2A
  db $2E, $1A, $2B, $2D, $1E, $2B, $3E, $7F
assert pc() <= $6AB000, "ImpaTelepathy_036 + QuarterMagic_29A crossed Bank $6A tail ($6AAE00-$6AAFFF)"

; Kiki Banana dialogue overrides ($011B/$011D/$011E) in Bank $6C gap ($6CC800..$6CCFFF,
; strictly after Menu/menu_wardrobe.asm ~$6CC710 and before Masks/extra_masks.asm $6CD000).
org $6CC800 ; @manifest-org-bank=$6C
KikiBanana_11E:
; $011E Kiki follow offer (1 Banana, scawful 2026-12-07)
; I'm Kiki the monkey, ki ki![2]I love Bananas more than[3]anything! Spare 1 Banana?[K][V]  What will you do?[V]    > Give him 1 Banana[V]      Never give him any[CH2I]
  db $08, $51, $26, $59, $0A, $22, $24, $22, $59, $2D, $21, $1E, $59, $26, $28, $27
  db $24, $1E, $32, $42, $59, $24, $22, $59, $24, $22, $3E, $75, $08, $59, $25, $28
  db $2F, $1E, $59, $01, $1A, $27, $1A, $27, $1A, $2C, $59, $26, $28, $2B, $1E, $59
  db $2D, $21, $1A, $27, $76, $1A, $27, $32, $2D, $21, $22, $27, $20, $3E, $59, $12
  db $29, $1A, $2B, $1E, $59, $35, $59, $01, $1A, $27, $1A, $27, $1A, $3F, $7E, $73
  db $59, $59, $16, $21, $1A, $2D, $59, $30, $22, $25, $25, $59, $32, $28, $2E, $59
  db $1D, $28, $3F, $73, $59, $59, $59, $59, $44, $59, $06, $22, $2F, $1E, $59, $21
  db $22, $26, $59, $35, $59, $01, $1A, $27, $1A, $27, $1A, $73, $59, $59, $59, $59
  db $59, $59, $0D, $1E, $2F, $1E, $2B, $59, $20, $22, $2F, $1E, $59, $21, $22, $26
  db $59, $1A, $27, $32, $68, $7F

KikiBanana_11B:
; $011B Kiki Tail Palace open offer (5 Bananas, scawful 2026-12-07)
; Ki ki! Give me 5 Bananas[2]and I will open Tail Palace[3]for you! Try shops or palms![K][V]  What will you do?[V]    > Give him 5 Bananas[V]      Try to open it yourself[CH2I]
  db $0A, $22, $59, $24, $22, $3E, $59, $06, $22, $2F, $1E, $59, $26, $1E, $59, $39
  db $59, $01, $1A, $27, $1A, $27, $1A, $2C, $75, $1A, $27, $1D, $59, $08, $59, $30
  db $22, $25, $25, $59, $28, $29, $1E, $27, $59, $13, $1A, $22, $25, $59, $0F, $1A
  db $25, $1A, $1C, $1E, $76, $1F, $28, $2B, $59, $32, $28, $2E, $3E, $59, $13, $2B
  db $32, $59, $2C, $21, $28, $29, $2C, $59, $28, $2B, $59, $29, $1A, $25, $26, $2C
  db $3E, $7E, $73, $59, $59, $16, $21, $1A, $2D, $59, $30, $22, $25, $25, $59, $32
  db $28, $2E, $59, $1D, $28, $3F, $73, $59, $59, $59, $59, $44, $59, $06, $22, $2F
  db $1E, $59, $21, $22, $26, $59, $39, $59, $01, $1A, $27, $1A, $27, $1A, $2C, $73
  db $59, $59, $59, $59, $59, $59, $13, $2B, $32, $59, $2D, $28, $59, $28, $29, $1E
  db $27, $59, $22, $2D, $59, $32, $28, $2E, $2B, $2C, $1E, $25, $1F, $68, $7F

KikiBanana_11D:
; $011D Kiki Tail Palace paid thanks (5 Bananas, scawful 2026-12-07)
; Ki ki! Good choice! Thanks[2]for the 5 Bananas! Kik ki ki!
  db $0A, $22, $59, $24, $22, $3E, $59, $06, $28, $28, $1D, $59, $1C, $21, $28, $22
  db $1C, $1E, $3E, $59, $13, $21, $1A, $27, $24, $2C, $75, $1F, $28, $2B, $59, $2D
  db $21, $1E, $59, $39, $59, $01, $1A, $27, $1A, $27, $1A, $2C, $3E, $59, $0A, $22
  db $24, $59, $24, $22, $59, $24, $22, $3E, $7F
assert pc() <= $6CD000, "KikiBanana dialogue crossed Bank $6C slice ($6CC800-$6CCFFF)"
pullpc

incsrc "Core/act3_dialogue_pack.asm"
incsrc "Core/goron_dialogue_pack.asm"

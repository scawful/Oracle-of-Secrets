; ==============================================================================
; Core/goron_dialogue_pack.asm - Kalyxo Goron cast lines ($02B8..$02C3)
; ==============================================================================
; One line per Goron speaker, approved by scawful 2026-12-08 ("Use the drafts",
; AFS handoffs/goron_dialogue_fix_2026-12-08/OPTIONS.md). Bytes come from
; `z3ed message-encode`; the readable text is the comment above each message.
; Data/dialogue/expanded_messages.json holds empty placeholders for these IDs
; (registry owner goron-cast-dialogue); MinishTutorialPointers installs the real
; 24-bit pointers into $7F71C0+(id*3), keeping Bank $2F headroom.
; Hosted in the Bank $6A goron-region slice after heavy_sword.asm
; ($6A8380..$6A87FF; AbyssGbcSpr starts at $6A8800).
; ==============================================================================

!GoronDialogue_FirstId = $02B8
!GoronDialogue_Count   = 12

pushpc
org $6A8380 ; @manifest-org-bank=$6A
GoronDialogue_Bank6AStart:

; Install the 12 pointers ($02B8..$02C3) into $7F71C0+(id*3).
; Entry: M=16, X=16 (called from MinishTutorialPointers). Preserves A, X, Y, P, DBR.
GoronDialogue_InstallMessagePointers:
{
  PHP : PHB : REP #$30 : PHA : PHX : PHY
  SEP #$20
  LDA.b #$7F : PHA : PLB                ; DB=$7F -> $71C0,Y writes $7F:71C0,Y
  REP #$20
  LDX.w #$0000
  LDY.w #$0000
.loop
  LDA.l GoronDialogue_PtrTable, X
  STA.w $71C0+(!GoronDialogue_FirstId*3), Y
  SEP #$20
  LDA.b #(GoronDialogue_Bank6AStart>>16)
  STA.w $71C2+(!GoronDialogue_FirstId*3), Y
  REP #$20
  INX : INX
  INY : INY : INY
  CPX.w #(!GoronDialogue_Count*2)
  BCC .loop
  REP #$30 : PLY : PLX : PLA : PLB : PLP
  RTL
}

GoronDialogue_PtrTable:
  dw GoronCastMsg_2B8 ; $02B8 Mine Foreman ($36, beside the entrance)
  dw GoronCastMsg_2B9 ; $02B9 Desert Guide ($36 NW trail)
  dw GoronCastMsg_2BA ; $02BA Outpost Camp Elder ($B8)
  dw GoronCastMsg_2BB ; $02BB Young Goron ($3E / $B8)
  dw GoronCastMsg_2BC ; $02BC Curled Boulder ($37 / $B9)
  dw GoronCastMsg_2BD ; $02BD Garo-rumor Scout ($3E)
  dw GoronCastMsg_2BE ; $02BE Punch Trainer, no Glove ($B8)
  dw GoronCastMsg_2BF ; $02BF Punch Trainer, Glove ($B8)
  dw GoronCastMsg_2C0 ; $02C0 Cliff Scout ($B1)
  dw GoronCastMsg_2C1 ; $02C1 Darmani spirit ($B1 altar)
  dw GoronCastMsg_2C2 ; $02C2 D6 Foreman ($98)
  dw GoronCastMsg_2C3 ; $02C3 D6 B2 crew ($D7/$D9)
assert GoronDialogue_PtrTable+(!GoronDialogue_Count*2) == pc(), "Goron dialogue pointer table count drifted"

GoronCastMsg_2B8:
; The railhead caved in on my[2]crew! Shift that rubble and[3]we can dig them out.
  db $13, $21, $1E, $59, $2B, $1A, $22, $25, $21, $1E, $1A, $1D, $59, $1C, $1A, $2F
  db $1E, $1D, $59, $22, $27, $59, $28, $27, $59, $26, $32, $75, $1C, $2B, $1E, $30
  db $3E, $59, $12, $21, $22, $1F, $2D, $59, $2D, $21, $1A, $2D, $59, $2B, $2E, $1B
  db $1B, $25, $1E, $59, $1A, $27, $1D, $76, $30, $1E, $59, $1C, $1A, $27, $59, $1D
  db $22, $20, $59, $2D, $21, $1E, $26, $59, $28, $2E, $2D, $41, $7F

GoronCastMsg_2B9:
; This trail runs south to the[2]mines. Watch for hooded Garo[3]after dark, traveler.
  db $13, $21, $22, $2C, $59, $2D, $2B, $1A, $22, $25, $59, $2B, $2E, $27, $2C, $59
  db $2C, $28, $2E, $2D, $21, $59, $2D, $28, $59, $2D, $21, $1E, $75, $26, $22, $27
  db $1E, $2C, $41, $59, $16, $1A, $2D, $1C, $21, $59, $1F, $28, $2B, $59, $21, $28
  db $28, $1D, $1E, $1D, $59, $06, $1A, $2B, $28, $76, $1A, $1F, $2D, $1E, $2B, $59
  db $1D, $1A, $2B, $24, $42, $59, $2D, $2B, $1A, $2F, $1E, $25, $1E, $2B, $41, $7F

GoronCastMsg_2BA:
; Our camp keeps the coast road.[2]The Shrine of Power waits[3]past the lava ridge.
  db $0E, $2E, $2B, $59, $1C, $1A, $26, $29, $59, $24, $1E, $1E, $29, $2C, $59, $2D
  db $21, $1E, $59, $1C, $28, $1A, $2C, $2D, $59, $2B, $28, $1A, $1D, $41, $75, $13
  db $21, $1E, $59, $12, $21, $2B, $22, $27, $1E, $59, $28, $1F, $59, $0F, $28, $30
  db $1E, $2B, $59, $30, $1A, $22, $2D, $2C, $76, $29, $1A, $2C, $2D, $59, $2D, $21
  db $1E, $59, $25, $1A, $2F, $1A, $59, $2B, $22, $1D, $20, $1E, $41, $7F

GoronCastMsg_2BB:
; The big Gorons say the Shrine[2]makes you super strong![3]I'm gonna go when I'm big!
  db $13, $21, $1E, $59, $1B, $22, $20, $59, $06, $28, $2B, $28, $27, $2C, $59, $2C
  db $1A, $32, $59, $2D, $21, $1E, $59, $12, $21, $2B, $22, $27, $1E, $75, $26, $1A
  db $24, $1E, $2C, $59, $32, $28, $2E, $59, $2C, $2E, $29, $1E, $2B, $59, $2C, $2D
  db $2B, $28, $27, $20, $3E, $76, $08, $51, $26, $59, $20, $28, $27, $27, $1A, $59
  db $20, $28, $59, $30, $21, $1E, $27, $59, $08, $51, $26, $59, $1B, $22, $20, $3E
  db $7F

GoronCastMsg_2BC:
; Mmf? I'm not a boulder![2]Just napping in the sun.[3]Roll along, friend.
  db $0C, $26, $1F, $3F, $59, $08, $51, $26, $59, $27, $28, $2D, $59, $1A, $59, $1B
  db $28, $2E, $25, $1D, $1E, $2B, $3E, $75, $09, $2E, $2C, $2D, $59, $27, $1A, $29
  db $29, $22, $27, $20, $59, $22, $27, $59, $2D, $21, $1E, $59, $2C, $2E, $27, $41
  db $76, $11, $28, $25, $25, $59, $1A, $25, $28, $27, $20, $42, $59, $1F, $2B, $22
  db $1E, $27, $1D, $41, $7F

GoronCastMsg_2BD:
; Hooded watchmen haunt the[2]valley past the gorge. They[3]vanish in a burst of flame.
  db $07, $28, $28, $1D, $1E, $1D, $59, $30, $1A, $2D, $1C, $21, $26, $1E, $27, $59
  db $21, $1A, $2E, $27, $2D, $59, $2D, $21, $1E, $75, $2F, $1A, $25, $25, $1E, $32
  db $59, $29, $1A, $2C, $2D, $59, $2D, $21, $1E, $59, $20, $28, $2B, $20, $1E, $41
  db $59, $13, $21, $1E, $32, $76, $2F, $1A, $27, $22, $2C, $21, $59, $22, $27, $59
  db $1A, $59, $1B, $2E, $2B, $2C, $2D, $59, $28, $1F, $59, $1F, $25, $1A, $26, $1E
  db $41, $7F

GoronCastMsg_2BE:
; Hup! Hah! Bare hands won't[2]budge that mine rubble. Try[3]the Shrine of Power.
  db $07, $2E, $29, $3E, $59, $07, $1A, $21, $3E, $59, $01, $1A, $2B, $1E, $59, $21
  db $1A, $27, $1D, $2C, $59, $30, $28, $27, $51, $2D, $75, $1B, $2E, $1D, $20, $1E
  db $59, $2D, $21, $1A, $2D, $59, $26, $22, $27, $1E, $59, $2B, $2E, $1B, $1B, $25
  db $1E, $41, $59, $13, $2B, $32, $76, $2D, $21, $1E, $59, $12, $21, $2B, $22, $27
  db $1E, $59, $28, $1F, $59, $0F, $28, $30, $1E, $2B, $41, $7F

GoronCastMsg_2BF:
; Now that's a grip! Go show[2]the mine rubble who's boss!
  db $0D, $28, $30, $59, $2D, $21, $1A, $2D, $51, $2C, $59, $1A, $59, $20, $2B, $22
  db $29, $3E, $59, $06, $28, $59, $2C, $21, $28, $30, $75, $2D, $21, $1E, $59, $26
  db $22, $27, $1E, $59, $2B, $2E, $1B, $1B, $25, $1E, $59, $30, $21, $28, $51, $2C
  db $59, $1B, $28, $2C, $2C, $3E, $7F

GoronCastMsg_2C0:
; From up here you can see the[2]whole coast. Old stairs climb[3]the northeast mesa.
  db $05, $2B, $28, $26, $59, $2E, $29, $59, $21, $1E, $2B, $1E, $59, $32, $28, $2E
  db $59, $1C, $1A, $27, $59, $2C, $1E, $1E, $59, $2D, $21, $1E, $75, $30, $21, $28
  db $25, $1E, $59, $1C, $28, $1A, $2C, $2D, $41, $59, $0E, $25, $1D, $59, $2C, $2D
  db $1A, $22, $2B, $2C, $59, $1C, $25, $22, $26, $1B, $76, $2D, $21, $1E, $59, $27
  db $28, $2B, $2D, $21, $1E, $1A, $2C, $2D, $59, $26, $1E, $2C, $1A, $41, $7F

GoronCastMsg_2C1:
; You can see me? My spirit is[2]bound to this altar. Ease my[3]grief, and let me rest.
  db $18, $28, $2E, $59, $1C, $1A, $27, $59, $2C, $1E, $1E, $59, $26, $1E, $3F, $59
  db $0C, $32, $59, $2C, $29, $22, $2B, $22, $2D, $59, $22, $2C, $75, $1B, $28, $2E
  db $27, $1D, $59, $2D, $28, $59, $2D, $21, $22, $2C, $59, $1A, $25, $2D, $1A, $2B
  db $41, $59, $04, $1A, $2C, $1E, $59, $26, $32, $76, $20, $2B, $22, $1E, $1F, $42
  db $59, $1A, $27, $1D, $59, $25, $1E, $2D, $59, $26, $1E, $59, $2B, $1E, $2C, $2D
  db $41, $7F

GoronCastMsg_2C2:
; My crew is trapped below![2]Get them out, and we'll get[3]this line running again.
  db $0C, $32, $59, $1C, $2B, $1E, $30, $59, $22, $2C, $59, $2D, $2B, $1A, $29, $29
  db $1E, $1D, $59, $1B, $1E, $25, $28, $30, $3E, $75, $06, $1E, $2D, $59, $2D, $21
  db $1E, $26, $59, $28, $2E, $2D, $42, $59, $1A, $27, $1D, $59, $30, $1E, $51, $25
  db $25, $59, $20, $1E, $2D, $76, $2D, $21, $22, $2C, $59, $25, $22, $27, $1E, $59
  db $2B, $2E, $27, $27, $22, $27, $20, $59, $1A, $20, $1A, $22, $27, $41, $7F

GoronCastMsg_2C3:
; You came for us! The rails[2]past here are buried deep.[3]Watch your step, friend.
  db $18, $28, $2E, $59, $1C, $1A, $26, $1E, $59, $1F, $28, $2B, $59, $2E, $2C, $3E
  db $59, $13, $21, $1E, $59, $2B, $1A, $22, $25, $2C, $75, $29, $1A, $2C, $2D, $59
  db $21, $1E, $2B, $1E, $59, $1A, $2B, $1E, $59, $1B, $2E, $2B, $22, $1E, $1D, $59
  db $1D, $1E, $1E, $29, $41, $76, $16, $1A, $2D, $1C, $21, $59, $32, $28, $2E, $2B
  db $59, $2C, $2D, $1E, $29, $42, $59, $1F, $2B, $22, $1E, $27, $1D, $41, $7F

assert pc() <= $6A8800, "Goron dialogue pack overran $6A87FF before AbyssGbcSpr Bank $6A overflow"
pullpc

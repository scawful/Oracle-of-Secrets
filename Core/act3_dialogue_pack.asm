; ==============================================================================
; Core/act3_dialogue_pack.asm — Approved Act III Story & Peacetime Dialogue Pack
; ==============================================================================
; All 20 message slots ($029B..$02AE) approved verbatim by scawful (2026-12-07).
; Hosted in Bank $2E ($2E9E00..$2EA7FF; 2,560 B slice strictly after
; Menu/menu.asm / Menu/menu_journal.asm <= $2E9DFF and before Manhandla/Impa
; at $2EA800) and installed into $7F71C0+($029B..$02AE)*3 via
; MinishTutorialPointers (Core/minish_tutorials.asm) to preserve Bank $2F
; headroom.
;
; All WRAM/SRAM/ROM accesses in helpers use explicit .l or caller DBR ($00/$05/$7E).
; ==============================================================================

!ACT3_DIALOGUE_PACK_INCLUDED  = 1
!Act3Dialogue_FirstId         = $029B
!Act3Dialogue_Count           = 20
!WaywardMsg_SiegeVillager     = $02A3
!WaywardMsg_SiegeElder        = $02A4
!CastleMsg_SiegeGuard         = $02A5
!LinksHouseMsg_Peacetime      = $02AC
!WaywardMsg_PeacetimeVillager = $02AD
!CastleMsg_PeacetimeGuard     = $02AE

pushpc
org $2E9E00 ; @manifest-org-bank=$2E
Act3Dialogue_Bank2EStart:

; Install all 20 24-bit pointers ($029B..$02AE) into $7F71C0+(id*3).
; Entry: M=16, X=16 (called from MinishTutorialPointers). Preserves A, X, Y, P, DBR.
Act3Dialogue_InstallMessagePointers:
{
  PHP : PHB : REP #$30 : PHA : PHX : PHY
  SEP #$20
  LDA.b #$7F : PHA : PLB                ; DB=$7F -> $71C0,Y writes $7F:71C0,Y cleanly
  REP #$20
  LDX.w #$0000
  LDY.w #$0000
.loop
  LDA.l Act3Dialogue_PtrTable, X
  STA.w $71C0+(!Act3Dialogue_FirstId*3), Y
  SEP #$20
  LDA.b #(Act3Dialogue_Bank2EStart>>16)
  STA.w $71C2+(!Act3Dialogue_FirstId*3), Y
  REP #$20
  INX : INX
  INY : INY : INY
  CPX.w #(!Act3Dialogue_Count*2)
  BCC .loop
  REP #$30 : PLY : PLX : PLA : PLB : PLP
  RTL
}

; WaywardQuest_ShowSolicitedIdx wrapper: ONLY override completed-idle / elder
; indices so Postman ($03), Carpenter ($04), Anju ($06) side quests & rewards
; and Sweet Granny ($0B) +2 heart heal NEVER lock out during Siege or Peacetime.
; Entry: M=8, X=8, A = WaywardQuest_MsgTable index, X = sprite slot, DBR = $00.
; Exit:  C=1 -> override ready (A = msg_lo, Y = msg_hi); C=0 -> normal quest/heal.
Act3Dialogue_CheckWaywardQuestIdx:
{
  CMP.b #9  : BEQ Act3Dialogue_CheckWaywardOverride ; !WMsg_PostDone
  CMP.b #12 : BEQ Act3Dialogue_CheckWaywardOverride ; !WMsg_CarpDone
  CMP.b #15 : BEQ Act3Dialogue_CheckWaywardOverride ; !WMsg_AnjuDone
  CMP.b #17 : BEQ Act3Dialogue_CheckWaywardOverride ; !WMsg_GrannyChat
  CMP.b #18 : BEQ Act3Dialogue_CheckWaywardOverride ; !WMsg_ElderChat
  CLC : RTL
}

; Wayward Village ($23) Siege / Peacetime dialogue override for Sprite_WaywardVillager.
; Entry: M=8, X=8, X = sprite slot, DBR = $00 (mirrors Low WRAM).
; Exit:  C=1 -> override ready (A = msg_lo, Y = msg_hi); C=0 -> normal villager chat.
; Precedence: !MakuTree_GameCleared ($04) beats !MakuTree_SiegeActive ($08).
; Preserves X, DBR, M=8, X=8.
Act3Dialogue_CheckWaywardOverride:
{
  LDA.b $1B : BNE .no                   ; outdoors only
  LDA.l SavedWorld : BNE .no            ; Light World only
  LDA.b $8A : CMP.b #$23 : BNE .no      ; OW $23 Wayward Village only
  LDA.w SprSubtype, X
  CMP.b #$03 : BCC .no                  ; keep MilkCart ($00) / Malon ($01) / Peddler ($02) intact
  LDA.l MakuTreeQuest
  BIT.b #!MakuTree_GameCleared : BNE .peacetime
  BIT.b #!MakuTree_SiegeActive : BEQ .no
  ; Siege active: Wise Elder ($0F) & McElder ($11) -> $02A4; townsfolk -> $02A3
  LDA.w SprSubtype, X
  CMP.b #$0F : BEQ .siege_elder
  CMP.b #$11 : BEQ .siege_elder
    LDA.b #(!WaywardMsg_SiegeVillager&$FF)
    LDY.b #(!WaywardMsg_SiegeVillager>>8)
    SEC : RTL
.siege_elder
  LDA.b #(!WaywardMsg_SiegeElder&$FF)
  LDY.b #(!WaywardMsg_SiegeElder>>8)
  SEC : RTL
.peacetime
  LDA.b #(!WaywardMsg_PeacetimeVillager&$FF)
  LDY.b #(!WaywardMsg_PeacetimeVillager>>8)
  SEC : RTL
.no
  CLC : RTL
}

; Check if OW $0B Kalyxo Castle Courtyard Guards ($41-$45) are allied (Siege or Peacetime).
; Entry/Exit: M=8, X=8; preserves X, Y, DBR. Out: C=1 allied, C=0 hostile/normal.
Act3Dialogue_IsCastleGuardAllied:
{
  LDA.b $1B : BNE .no
  LDA.l SavedWorld : BNE .no
  LDA.b $8A : CMP.b #$0B : BNE .no
  LDA.l MakuTreeQuest : AND.b #(!MakuTree_GameCleared|!MakuTree_SiegeActive) : BEQ .no
  SEC : RTL
.no
  CLC : RTL
}

; Combined parry skip check for HylianGuard_ParryWeapon (saves Bank $5E bytes).
; Entry: M=8, X=8, X = slot, DBR=$05. Exit: C=1 skip parry (friendly unarmed OR allied OW $0B).
Act3Dialogue_HylianGuardSkipParry:
{
  LDA.w SprSubtype, X : AND.b #$08 : BNE .skip
  JSL Act3Dialogue_IsCastleGuardAllied : BCS .skip
  CLC : RTL
.skip
  SEC : RTL
}

; Allied OW $0B Castle Courtyard Guard interaction (called via JML from HylianGuard_CheckContact).
; Entry: M=8, X=8, X = sprite slot, DBR = $05 (mirrors Low WRAM).
; Returns directly to caller (RTL): C=0 skips hostile contact; JML $06F121 for hostile.
; Precedence: !MakuTree_GameCleared ($04 -> $02AE) beats !MakuTree_SiegeActive ($08 -> $02A5).
; Preserves X and DBR.
Act3Dialogue_CastleGuardInteract:
{
  JSL Act3Dialogue_IsCastleGuardAllied : BCC .hostile
  ; Keep allied courtyard guard calm (do not chase/alert) and impervious to weapons
  LDA.w SprDefl, X : ORA.b #$06 : STA.w SprDefl, X
  LDA.w SprGfxProps, X : ORA.b #$40 : STA.w SprGfxProps, X
  LDA.w SprAction, X : CMP.b #$03 : BCC .calm
    LDA.b #$01 : STA.w SprAction, X
.calm
  JSL Sprite_PlayerCantPassThrough
  LDA.l MakuTreeQuest : BIT.b #!MakuTree_GameCleared : BNE .peacetime
    LDA.b #(!CastleMsg_SiegeGuard&$FF)
    LDY.b #(!CastleMsg_SiegeGuard>>8)
    BRA .show
.peacetime
  LDA.b #(!CastleMsg_PeacetimeGuard&$FF)
  LDY.b #(!CastleMsg_PeacetimeGuard>>8)
.show
  JSL Sprite_ShowSolicitedMessageIfPlayerFacing
  CLC : RTL
.hostile
  JML $06F121 ; Sprite_CheckDamageToLink_long
}

; Link's House (OW $33 signpost at (10,10)) Peacetime override.
; Called from Link_Read_Interupt (Overworld/ZSCustomOverworld.asm, global scope).
; Entry/Exit: M=16, X=16, A = 16-bit sign message ID, Y = $8A * 2. Preserves X, Y, DBR.
Act3Dialogue_CheckLinksHouseSign:
{
  CPY.w #$0066 : BNE .keep              ; OW $33 ($33 * 2 = $66) only
  PHA
  SEP #$20
  LDA.l SavedWorld : BNE .restore
  LDA.l MakuTreeQuest : BIT.b #!MakuTree_GameCleared : BEQ .restore
  REP #$20
  PLA
  LDA.w #!LinksHouseMsg_Peacetime
  RTL
.restore
  REP #$20
  PLA
.keep
  RTL
}

Act3Dialogue_PtrTable:
  dw Act3Msg_29B ; $029B !PedestalMsg_CastleMoat
  dw Act3Msg_29C ; $029C !PedestalMsg_GoronDesert
  dw Act3Msg_29D ; $029D !PedestalMsg_Fortress
  dw Act3Msg_29E ; $029E !PedestalMsg_ShrineWisdom
  dw Act3Msg_29F ; $029F !PedestalMsg_ShrinePower
  dw Act3Msg_2A0 ; $02A0 !PedestalMsg_ShrineCourage
  dw Act3Msg_2A1 ; $02A1 !PedestalMsg_ZoraTemple
  dw Act3Msg_2A2 ; $02A2 !BookMsg_D8_SkyTower / !LibrarianMsg_ScrollD8
  dw Act3Msg_2A3 ; $02A3 !WaywardMsg_SiegeVillager
  dw Act3Msg_2A4 ; $02A4 !WaywardMsg_SiegeElder
  dw Act3Msg_2A5 ; $02A5 !CastleMsg_SiegeGuard
  dw Act3Msg_2A6 ; $02A6 !ImpaZelda_MsgReveal
  dw Act3Msg_2A7 ; $02A7 !ImpaZelda_MsgPostReveal
  dw Act3Msg_2A8 ; $02A8 !OldMaku_MsgFallenDormant
  dw Act3Msg_2A9 ; $02A9 !OldMaku_MsgDyingBreathSeed (optional upgrade for State 3)
  dw Act3Msg_2AA ; $02AA !OldMaku_MsgRebornPeace
  dw Act3Msg_2AB ; $02AB !ImpaZelda_MsgPeacetime
  dw Act3Msg_2AC ; $02AC !LinksHouseMsg_Peacetime
  dw Act3Msg_2AD ; $02AD !WaywardMsg_PeacetimeVillager
  dw Act3Msg_2AE ; $02AE !CastleMsg_PeacetimeGuard

Act3Msg_29B:
; $029B !PedestalMsg_CastleMoat (OW $1B — Kalyxo Castle Moat (drawbridge seal))
; [S:02]By Kalyxo's oath,[2]this moat bars[3]the restless sea.[K][V]Read the old seal[V]with true eyes,[V]and let it wake.
  db $7A, $02, $01, $32, $59, $0A, $1A, $25, $32, $31, $28, $51, $2C, $59, $28, $1A
  db $2D, $21, $42, $75, $2D, $21, $22, $2C, $59, $26, $28, $1A, $2D, $59, $1B, $1A
  db $2B, $2C, $76, $2D, $21, $1E, $59, $2B, $1E, $2C, $2D, $25, $1E, $2C, $2C, $59
  db $2C, $1E, $1A, $41, $7E, $73, $11, $1E, $1A, $1D, $59, $2D, $21, $1E, $59, $28
  db $25, $1D, $59, $2C, $1E, $1A, $25, $73, $30, $22, $2D, $21, $59, $2D, $2B, $2E
  db $1E, $59, $1E, $32, $1E, $2C, $42, $73, $1A, $27, $1D, $59, $25, $1E, $2D, $59
  db $22, $2D, $59, $30, $1A, $24, $1E, $41, $7F

Act3Msg_29C:
; $029C !PedestalMsg_GoronDesert (OW $36 — Goron Desert (Red Rock / D6 Mines approach))
; [S:02]Beneath red stone[2]sleep crystals of[3]the first Mirror.[K][V]Goron hammers dug[V]too deep, and the[V]Abyss answered.
  db $7A, $02, $01, $1E, $27, $1E, $1A, $2D, $21, $59, $2B, $1E, $1D, $59, $2C, $2D
  db $28, $27, $1E, $75, $2C, $25, $1E, $1E, $29, $59, $1C, $2B, $32, $2C, $2D, $1A
  db $25, $2C, $59, $28, $1F, $76, $2D, $21, $1E, $59, $1F, $22, $2B, $2C, $2D, $59
  db $0C, $22, $2B, $2B, $28, $2B, $41, $7E, $73, $06, $28, $2B, $28, $27, $59, $21
  db $1A, $26, $26, $1E, $2B, $2C, $59, $1D, $2E, $20, $73, $2D, $28, $28, $59, $1D
  db $1E, $1E, $29, $42, $59, $1A, $27, $1D, $59, $2D, $21, $1E, $73, $00, $1B, $32
  db $2C, $2C, $59, $1A, $27, $2C, $30, $1E, $2B, $1E, $1D, $41, $7F

Act3Msg_29D:
; $029D !PedestalMsg_Fortress (OW $4B — Fortress of Secrets (Eon Abyss gate))
; [S:02]Here sleeps the[2]prisoner of the[3]Eon Abyss.[K][V]Only a Maku Seed[V]of eight Essences[V]unseals this gate.
  db $7A, $02, $07, $1E, $2B, $1E, $59, $2C, $25, $1E, $1E, $29, $2C, $59, $2D, $21
  db $1E, $75, $29, $2B, $22, $2C, $28, $27, $1E, $2B, $59, $28, $1F, $59, $2D, $21
  db $1E, $76, $04, $28, $27, $59, $00, $1B, $32, $2C, $2C, $41, $7E, $73, $0E, $27
  db $25, $32, $59, $1A, $59, $0C, $1A, $24, $2E, $59, $12, $1E, $1E, $1D, $73, $28
  db $1F, $59, $1E, $22, $20, $21, $2D, $59, $04, $2C, $2C, $1E, $27, $1C, $1E, $2C
  db $73, $2E, $27, $2C, $1E, $1A, $25, $2C, $59, $2D, $21, $22, $2C, $59, $20, $1A
  db $2D, $1E, $41, $7F

Act3Msg_29E:
; $029E !PedestalMsg_ShrineWisdom (OW $91 — Shrine of Wisdom (Sea Zora islet))
; [S:02]Calm waters keep[2]the Shrine of[3]Wisdom.[K][V]Zora sages carved[V]this trial to[V]test clear sight.
  db $7A, $02, $02, $1A, $25, $26, $59, $30, $1A, $2D, $1E, $2B, $2C, $59, $24, $1E
  db $1E, $29, $75, $2D, $21, $1E, $59, $12, $21, $2B, $22, $27, $1E, $59, $28, $1F
  db $76, $16, $22, $2C, $1D, $28, $26, $41, $7E, $73, $19, $28, $2B, $1A, $59, $2C
  db $1A, $20, $1E, $2C, $59, $1C, $1A, $2B, $2F, $1E, $1D, $73, $2D, $21, $22, $2C
  db $59, $2D, $2B, $22, $1A, $25, $59, $2D, $28, $73, $2D, $1E, $2C, $2D, $59, $1C
  db $25, $1E, $1A, $2B, $59, $2C, $22, $20, $21, $2D, $41, $7F

Act3Msg_29F:
; $029F !PedestalMsg_ShrinePower (OW $B0 — Shrine of Power (Goron Coast east))
; [S:02]Stone yields only[2]to an unbending[3]arm.[K][V]Claim the strength[V]within to earn[V]Power's Pendant.
  db $7A, $02, $12, $2D, $28, $27, $1E, $59, $32, $22, $1E, $25, $1D, $2C, $59, $28
  db $27, $25, $32, $75, $2D, $28, $59, $1A, $27, $59, $2E, $27, $1B, $1E, $27, $1D
  db $22, $27, $20, $76, $1A, $2B, $26, $41, $7E, $73, $02, $25, $1A, $22, $26, $59
  db $2D, $21, $1E, $59, $2C, $2D, $2B, $1E, $27, $20, $2D, $21, $73, $30, $22, $2D
  db $21, $22, $27, $59, $2D, $28, $59, $1E, $1A, $2B, $27, $73, $0F, $28, $30, $1E
  db $2B, $51, $2C, $59, $0F, $1E, $27, $1D, $1A, $27, $2D, $41, $7F

Act3Msg_2A0:
; $02A0 !PedestalMsg_ShrineCourage (OW $A6 — Shrine of Courage (Jungle Island, post-D7))
; [S:02]Step where shadow[2]grows deepest,[3]without turning.[K][V]The final Pendant[V]wakes the sacred[V]blade of Kalyxo.
  db $7A, $02, $12, $2D, $1E, $29, $59, $30, $21, $1E, $2B, $1E, $59, $2C, $21, $1A
  db $1D, $28, $30, $75, $20, $2B, $28, $30, $2C, $59, $1D, $1E, $1E, $29, $1E, $2C
  db $2D, $42, $76, $30, $22, $2D, $21, $28, $2E, $2D, $59, $2D, $2E, $2B, $27, $22
  db $27, $20, $41, $7E, $73, $13, $21, $1E, $59, $1F, $22, $27, $1A, $25, $59, $0F
  db $1E, $27, $1D, $1A, $27, $2D, $73, $30, $1A, $24, $1E, $2C, $59, $2D, $21, $1E
  db $59, $2C, $1A, $1C, $2B, $1E, $1D, $73, $1B, $25, $1A, $1D, $1E, $59, $28, $1F
  db $59, $0A, $1A, $25, $32, $31, $28, $41, $7F

Act3Msg_2A1:
; $02A1 !PedestalMsg_ZoraTemple (OW $1E — Zora Temple (non-Song Book of Secrets read))
; [S:02]These temple[2]waters answer no[3]mortal hand.[K][V]Play the Zora's[V]song here to part[V]the hidden way.
  db $7A, $02, $13, $21, $1E, $2C, $1E, $59, $2D, $1E, $26, $29, $25, $1E, $75, $30
  db $1A, $2D, $1E, $2B, $2C, $59, $1A, $27, $2C, $30, $1E, $2B, $59, $27, $28, $76
  db $26, $28, $2B, $2D, $1A, $25, $59, $21, $1A, $27, $1D, $41, $7E, $73, $0F, $25
  db $1A, $32, $59, $2D, $21, $1E, $59, $19, $28, $2B, $1A, $51, $2C, $73, $2C, $28
  db $27, $20, $59, $21, $1E, $2B, $1E, $59, $2D, $28, $59, $29, $1A, $2B, $2D, $73
  db $2D, $21, $1E, $59, $21, $22, $1D, $1D, $1E, $27, $59, $30, $1A, $32, $41, $7F

Act3Msg_2A2:
; $02A2 !BookMsg_D8_SkyTower / !LibrarianMsg_ScrollD8 (D8 Tower of the Triforce Scroll (8th $00B6 placeholder))
; [S:02]Above the clouds[2]rises the Tower[3]of the Triforce.[K][V]Loomi and Wind[V]Tribe kept the[V]eighth Essence[K][V]beyond reach of[V]any shadow from[V]the Abyss below.
  db $7A, $02, $00, $1B, $28, $2F, $1E, $59, $2D, $21, $1E, $59, $1C, $25, $28, $2E
  db $1D, $2C, $75, $2B, $22, $2C, $1E, $2C, $59, $2D, $21, $1E, $59, $13, $28, $30
  db $1E, $2B, $76, $28, $1F, $59, $2D, $21, $1E, $59, $13, $2B, $22, $1F, $28, $2B
  db $1C, $1E, $41, $7E, $73, $0B, $28, $28, $26, $22, $59, $1A, $27, $1D, $59, $16
  db $22, $27, $1D, $73, $13, $2B, $22, $1B, $1E, $59, $24, $1E, $29, $2D, $59, $2D
  db $21, $1E, $73, $1E, $22, $20, $21, $2D, $21, $59, $04, $2C, $2C, $1E, $27, $1C
  db $1E, $7E, $73, $1B, $1E, $32, $28, $27, $1D, $59, $2B, $1E, $1A, $1C, $21, $59
  db $28, $1F, $73, $1A, $27, $32, $59, $2C, $21, $1A, $1D, $28, $30, $59, $1F, $2B
  db $28, $26, $73, $2D, $21, $1E, $59, $00, $1B, $32, $2C, $2C, $59, $1B, $1E, $25
  db $28, $30, $41, $7F

Act3Msg_2A3:
; $02A3 !WaywardMsg_SiegeVillager (OW $23 — Wayward Village townsfolk (during Moblin Siege))
; [S:02]Moblins raided[2]the square! Stay[3]sharp, [L]![K][V]Impa still waits[V]inside the Hall[V]of Secrets.
  db $7A, $02, $0C, $28, $1B, $25, $22, $27, $2C, $59, $2B, $1A, $22, $1D, $1E, $1D
  db $75, $2D, $21, $1E, $59, $2C, $2A, $2E, $1A, $2B, $1E, $3E, $59, $12, $2D, $1A
  db $32, $76, $2C, $21, $1A, $2B, $29, $42, $59, $6A, $3E, $7E, $73, $08, $26, $29
  db $1A, $59, $2C, $2D, $22, $25, $25, $59, $30, $1A, $22, $2D, $2C, $73, $22, $27
  db $2C, $22, $1D, $1E, $59, $2D, $21, $1E, $59, $07, $1A, $25, $25, $73, $28, $1F
  db $59, $12, $1E, $1C, $2B, $1E, $2D, $2C, $41, $7F

Act3Msg_2A4:
; $02A4 !WaywardMsg_SiegeElder (OW $23 — Wayward Village Wise Elder (during Moblin Siege))
; [S:02]Dark beasts pour[2]across Kalyxo[3]since dusk fell.[K][V]Even the Maku[V]glade has fallen[V]eerily silent[...]
  db $7A, $02, $03, $1A, $2B, $24, $59, $1B, $1E, $1A, $2C, $2D, $2C, $59, $29, $28
  db $2E, $2B, $75, $1A, $1C, $2B, $28, $2C, $2C, $59, $0A, $1A, $25, $32, $31, $28
  db $76, $2C, $22, $27, $1C, $1E, $59, $1D, $2E, $2C, $24, $59, $1F, $1E, $25, $25
  db $41, $7E, $73, $04, $2F, $1E, $27, $59, $2D, $21, $1E, $59, $0C, $1A, $24, $2E
  db $73, $20, $25, $1A, $1D, $1E, $59, $21, $1A, $2C, $59, $1F, $1A, $25, $25, $1E
  db $27, $73, $1E, $1E, $2B, $22, $25, $32, $59, $2C, $22, $25, $1E, $27, $2D, $43
  db $7F

Act3Msg_2A5:
; $02A5 !CastleMsg_SiegeGuard (OW $0B — Kalyxo Castle Courtyard Guard (during Moblin Siege))
; [S:02]Moblins breached[2]the outer wall![3]We hold the gate![K][V]A dread power[V]stirs inside the[V]upper keep now[...]
  db $7A, $02, $0C, $28, $1B, $25, $22, $27, $2C, $59, $1B, $2B, $1E, $1A, $1C, $21
  db $1E, $1D, $75, $2D, $21, $1E, $59, $28, $2E, $2D, $1E, $2B, $59, $30, $1A, $25
  db $25, $3E, $76, $16, $1E, $59, $21, $28, $25, $1D, $59, $2D, $21, $1E, $59, $20
  db $1A, $2D, $1E, $3E, $7E, $73, $00, $59, $1D, $2B, $1E, $1A, $1D, $59, $29, $28
  db $30, $1E, $2B, $73, $2C, $2D, $22, $2B, $2C, $59, $22, $27, $2C, $22, $1D, $1E
  db $59, $2D, $21, $1E, $73, $2E, $29, $29, $1E, $2B, $59, $24, $1E, $1E, $29, $59
  db $27, $28, $30, $43, $7F

Act3Msg_2A6:
; $02A6 !ImpaZelda_MsgReveal (Room $0012 — Hall of Secrets (Impa drops disguise -> Zelda 4BPP))
; [W:02][S:03]Forgive my guise,[2][L]. I am[3]Princess Zelda.[K][V]I came in secret[V]to aid Farore.[V]Now Maku fell[...][K][V]Claim the eighth[V]Essence in the[V]Sky for his Seed.
  db $6B, $02, $7A, $03, $05, $28, $2B, $20, $22, $2F, $1E, $59, $26, $32, $59, $20
  db $2E, $22, $2C, $1E, $42, $75, $6A, $41, $59, $08, $59, $1A, $26, $76, $0F, $2B
  db $22, $27, $1C, $1E, $2C, $2C, $59, $19, $1E, $25, $1D, $1A, $41, $7E, $73, $08
  db $59, $1C, $1A, $26, $1E, $59, $22, $27, $59, $2C, $1E, $1C, $2B, $1E, $2D, $73
  db $2D, $28, $59, $1A, $22, $1D, $59, $05, $1A, $2B, $28, $2B, $1E, $41, $73, $0D
  db $28, $30, $59, $0C, $1A, $24, $2E, $59, $1F, $1E, $25, $25, $43, $7E, $73, $02
  db $25, $1A, $22, $26, $59, $2D, $21, $1E, $59, $1E, $22, $20, $21, $2D, $21, $73
  db $04, $2C, $2C, $1E, $27, $1C, $1E, $59, $22, $27, $59, $2D, $21, $1E, $73, $12
  db $24, $32, $59, $1F, $28, $2B, $59, $21, $22, $2C, $59, $12, $1E, $1E, $1D, $41
  db $7F

Act3Msg_2A7:
; $02A7 !ImpaZelda_MsgPostReveal (Room $0012 — Hall of Secrets (Zelda repeat guidance during Siege))
; [W:02][S:03]I will guard this[2]Hall while the[3]siege endures.[K][V]Unite all eight[V]Essences, then[V]wake Maku's Seed!
  db $6B, $02, $7A, $03, $08, $59, $30, $22, $25, $25, $59, $20, $2E, $1A, $2B, $1D
  db $59, $2D, $21, $22, $2C, $75, $07, $1A, $25, $25, $59, $30, $21, $22, $25, $1E
  db $59, $2D, $21, $1E, $76, $2C, $22, $1E, $20, $1E, $59, $1E, $27, $1D, $2E, $2B
  db $1E, $2C, $41, $7E, $73, $14, $27, $22, $2D, $1E, $59, $1A, $25, $25, $59, $1E
  db $22, $20, $21, $2D, $73, $04, $2C, $2C, $1E, $27, $1C, $1E, $2C, $42, $59, $2D
  db $21, $1E, $27, $73, $30, $1A, $24, $1E, $59, $0C, $1A, $24, $2E, $51, $2C, $59
  db $12, $1E, $1E, $1D, $3E, $7F

Act3Msg_2A8:
; $02A8 !OldMaku_MsgFallenDormant (SW $80 — Fallen Old Maku Tree (< 8 Essences or post-Seed hushed hollow))
; [W:02][S:03]The scarred trunk[2]is still[...][3]A soft voice hums.[K][V]A golden Seed[V]sleeps within me.[V]Bring all eight[K][V]Essences to wake[V]my last light.[V]My kin stays safe.
  db $6B, $02, $7A, $03, $13, $21, $1E, $59, $2C, $1C, $1A, $2B, $2B, $1E, $1D, $59
  db $2D, $2B, $2E, $27, $24, $75, $22, $2C, $59, $2C, $2D, $22, $25, $25, $43, $76
  db $00, $59, $2C, $28, $1F, $2D, $59, $2F, $28, $22, $1C, $1E, $59, $21, $2E, $26
  db $2C, $41, $7E, $73, $00, $59, $20, $28, $25, $1D, $1E, $27, $59, $12, $1E, $1E
  db $1D, $73, $2C, $25, $1E, $1E, $29, $2C, $59, $30, $22, $2D, $21, $22, $27, $59
  db $26, $1E, $41, $73, $01, $2B, $22, $27, $20, $59, $1A, $25, $25, $59, $1E, $22
  db $20, $21, $2D, $7E, $73, $04, $2C, $2C, $1E, $27, $1C, $1E, $2C, $59, $2D, $28
  db $59, $30, $1A, $24, $1E, $73, $26, $32, $59, $25, $1A, $2C, $2D, $59, $25, $22
  db $20, $21, $2D, $41, $73, $0C, $32, $59, $24, $22, $27, $59, $2C, $2D, $1A, $32
  db $2C, $59, $2C, $1A, $1F, $1E, $41, $7F

Act3Msg_2A9:
; $02A9 !OldMaku_MsgDyingBreathSeed (optional upgrade for State 3) (SW $80 — Old Maku Dying-Breath Spirit awakens at 8 Essences ($FF))
; [W:02][S:03][L][...] All[2]eight Essences[3]warm my roots.[K][V]Take my last gift[V]- the Maku Seed.[V]Unseal the gate[K][V]of the Fortress,[V]and let Kalyxo[V]bloom once more.
  db $6B, $02, $7A, $03, $6A, $43, $59, $00, $25, $25, $75, $1E, $22, $20, $21, $2D
  db $59, $04, $2C, $2C, $1E, $27, $1C, $1E, $2C, $76, $30, $1A, $2B, $26, $59, $26
  db $32, $59, $2B, $28, $28, $2D, $2C, $41, $7E, $73, $13, $1A, $24, $1E, $59, $26
  db $32, $59, $25, $1A, $2C, $2D, $59, $20, $22, $1F, $2D, $73, $40, $59, $2D, $21
  db $1E, $59, $0C, $1A, $24, $2E, $59, $12, $1E, $1E, $1D, $41, $73, $14, $27, $2C
  db $1E, $1A, $25, $59, $2D, $21, $1E, $59, $20, $1A, $2D, $1E, $7E, $73, $28, $1F
  db $59, $2D, $21, $1E, $59, $05, $28, $2B, $2D, $2B, $1E, $2C, $2C, $42, $73, $1A
  db $27, $1D, $59, $25, $1E, $2D, $59, $0A, $1A, $25, $32, $31, $28, $73, $1B, $25
  db $28, $28, $26, $59, $28, $27, $1C, $1E, $59, $26, $28, $2B, $1E, $41, $7F

Act3Msg_2AA:
; $02AA !OldMaku_MsgRebornPeace (SW $80 — Reborn Maku Tree (Peacetime))
; [W:02][S:03]Ah, [L]! Feel[2]the warm breeze[3]in my new leaves![K][V]Old roots sleep,[V]yet Kalyxo blooms[V]bright once more.
  db $6B, $02, $7A, $03, $00, $21, $42, $59, $6A, $3E, $59, $05, $1E, $1E, $25, $75
  db $2D, $21, $1E, $59, $30, $1A, $2B, $26, $59, $1B, $2B, $1E, $1E, $33, $1E, $76
  db $22, $27, $59, $26, $32, $59, $27, $1E, $30, $59, $25, $1E, $1A, $2F, $1E, $2C
  db $3E, $7E, $73, $0E, $25, $1D, $59, $2B, $28, $28, $2D, $2C, $59, $2C, $25, $1E
  db $1E, $29, $42, $73, $32, $1E, $2D, $59, $0A, $1A, $25, $32, $31, $28, $59, $1B
  db $25, $28, $28, $26, $2C, $73, $1B, $2B, $22, $20, $21, $2D, $59, $28, $27, $1C
  db $1E, $59, $26, $28, $2B, $1E, $41, $7F

Act3Msg_2AB:
; $02AB !ImpaZelda_MsgPeacetime (OW $23 / Room $0012 — Revealed Princess Zelda (Peacetime))
; [W:02][S:03]You did it, [L]![2]Farore and Kalyxo[3]are safe at last.[K][V]Hyrule owes you[V]its peace again.[V]Thank you, hero.
  db $6B, $02, $7A, $03, $18, $28, $2E, $59, $1D, $22, $1D, $59, $22, $2D, $42, $59
  db $6A, $3E, $75, $05, $1A, $2B, $28, $2B, $1E, $59, $1A, $27, $1D, $59, $0A, $1A
  db $25, $32, $31, $28, $76, $1A, $2B, $1E, $59, $2C, $1A, $1F, $1E, $59, $1A, $2D
  db $59, $25, $1A, $2C, $2D, $41, $7E, $73, $07, $32, $2B, $2E, $25, $1E, $59, $28
  db $30, $1E, $2C, $59, $32, $28, $2E, $73, $22, $2D, $2C, $59, $29, $1E, $1A, $1C
  db $1E, $59, $1A, $20, $1A, $22, $27, $41, $73, $13, $21, $1A, $27, $24, $59, $32
  db $28, $2E, $42, $59, $21, $1E, $2B, $28, $41, $7F

Act3Msg_2AC:
; $02AC !LinksHouseMsg_Peacetime (OW $33 / Room $0104 — Link's House (Peacetime))
; [S:02]Dawn breaks calm[2]over Kalyxo's[3]quiet shore.[K][V]Rest well, [L],[V]or roam the isle[V]in newfound peace.
  db $7A, $02, $03, $1A, $30, $27, $59, $1B, $2B, $1E, $1A, $24, $2C, $59, $1C, $1A
  db $25, $26, $75, $28, $2F, $1E, $2B, $59, $0A, $1A, $25, $32, $31, $28, $51, $2C
  db $76, $2A, $2E, $22, $1E, $2D, $59, $2C, $21, $28, $2B, $1E, $41, $7E, $73, $11
  db $1E, $2C, $2D, $59, $30, $1E, $25, $25, $42, $59, $6A, $42, $73, $28, $2B, $59
  db $2B, $28, $1A, $26, $59, $2D, $21, $1E, $59, $22, $2C, $25, $1E, $73, $22, $27
  db $59, $27, $1E, $30, $1F, $28, $2E, $27, $1D, $59, $29, $1E, $1A, $1C, $1E, $41
  db $7F

Act3Msg_2AD:
; $02AD !WaywardMsg_PeacetimeVillager (OW $23 — Wayward Village townsfolk (Peacetime))
; [S:02]The Moblins fled[2]at sunrise! Our[3]square is lively![K][V]Three cheers for[V][L], the hero[V]of Kalyxo!
  db $7A, $02, $13, $21, $1E, $59, $0C, $28, $1B, $25, $22, $27, $2C, $59, $1F, $25
  db $1E, $1D, $75, $1A, $2D, $59, $2C, $2E, $27, $2B, $22, $2C, $1E, $3E, $59, $0E
  db $2E, $2B, $76, $2C, $2A, $2E, $1A, $2B, $1E, $59, $22, $2C, $59, $25, $22, $2F
  db $1E, $25, $32, $3E, $7E, $73, $13, $21, $2B, $1E, $1E, $59, $1C, $21, $1E, $1E
  db $2B, $2C, $59, $1F, $28, $2B, $73, $6A, $42, $59, $2D, $21, $1E, $59, $21, $1E
  db $2B, $28, $73, $28, $1F, $59, $0A, $1A, $25, $32, $31, $28, $3E, $7F

Act3Msg_2AE:
; $02AE !CastleMsg_PeacetimeGuard (OW $0B — Kalyxo Castle Courtyard Guard (Peacetime))
; [S:02]The shadow left[2]the upper keep[3]and our moat![K][V]Walk tall, [L].[V]Kalyxo Castle[V]salutes you!
  db $7A, $02, $13, $21, $1E, $59, $2C, $21, $1A, $1D, $28, $30, $59, $25, $1E, $1F
  db $2D, $75, $2D, $21, $1E, $59, $2E, $29, $29, $1E, $2B, $59, $24, $1E, $1E, $29
  db $76, $1A, $27, $1D, $59, $28, $2E, $2B, $59, $26, $28, $1A, $2D, $3E, $7E, $73
  db $16, $1A, $25, $24, $59, $2D, $1A, $25, $25, $42, $59, $6A, $41, $73, $0A, $1A
  db $25, $32, $31, $28, $59, $02, $1A, $2C, $2D, $25, $1E, $73, $2C, $1A, $25, $2E
  db $2D, $1E, $2C, $59, $32, $28, $2E, $3E, $7F

Act3Dialogue_Bank2EEnd:
print "Bank2E Act3Dialogue End:          ", pc, " (", dec($2EA800-pc()), " B free before $2EA800, used ", dec(Act3Dialogue_Bank2EEnd-Act3Dialogue_Bank2EStart), " B)"
assert pc() <= $2EA800, "Act3Dialogue Bank $2E slice ($2E9E00..$2EA7FF) overflowed before $2EA800"
pullpc

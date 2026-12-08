; =============================================================================
; Overworld/lyra_sea_quests.asm — Lyra Sea Option 1 Four-Isle Quest Arc
; =============================================================================
; Host bank: Bank $6B ($6B:8500..$6B:8FFF, 2,816 B budget; cleanly after
; Ferryman_Bank6B_End <= $6B8500 and strictly below Garo Watchman $6B9000).
;
; High-Bank LoROM rule ($6B >= $40): Bank $6B does NOT mirror LowRAM
; ($0000-$1FFF). Every public entry preserves caller P/DBR/DP/A/X/Y, forces
; DBR=$00 & DP=$0000 when accessing LowRAM, and reads Bank $6B ROM tables via
; 24-bit .l addressing.
;
; Quests (Option 1 — "The Twins' Sea Chart & Four-Isle Arc", approved 2026-12-06):
;   Q1. $BD Pearl-Slate Stele + 3 Zora Dive Spots ($BD, $A3, $AC):
;       - A facing Up on $BD Stele -> unread glyph hint (or re-read once decoded).
;       - Book of Secrets ($0E) at $BD Stele -> decipher ($7EF487|$01); once all
;         3 dives ($0E) are claimed, awards Mana Ring ($57) ($7EF487|$10).
;       - Zora Mask diving (!ZoraDiving != 0) inside $BD / $A3 / $AC dive spot
;         cleanly surfaces Link BEFORE item/reward award:
;           $BD -> Heart Piece ($17) ($7EF487|$02)
;           $A3 -> +50 Rupees + 1 Seashell ($7EF487|$04)
;           $AC -> +100 Rupees + 1 Seashell ($7EF487|$08)
;   Q2. $AA Outflow Skerry Rain-Spring -> Frog Mask ($54):
;       - A on dry salt basin -> dry hint.
;       - Song of Storms ($7EE00E != 0) on $AA -> sets $7EF487|$20 and swaps
;         4 dry-basin Tile16s to shallow water ($02BC) via viewport-guarded
;         Overworld_DrawMap16_Persist (re-applied cleanly on re-entry!).
;       - A at Frog Stone post-Storms -> filled spring hint.
;       - Song of Healing (SongFlag == $01) near Frog Stone post-Storms ->
;         awards Frog Mask ($54 / FrogMaskOwned $7EF467) ($7EF487|$40).
;   Q3. $B6 Frost-Sealed Wreck -> Empty Bottle #3 ($16) (or fallback):
;       - Fire Rod Ancilla ($02) hitting frost wreck -> halts fireball, plays
;         SFX2.$2A + SFX3.$1B, sets $7EF488|$04 (persists melted tiles on
;         re-entry!), swaps wreck tiles to thawed chest.
;       - A on frost wreck: pre-melt shows frost hint; post-melt sets $7EF487|$80,
;         swaps to opened tile, awards Empty Bottle ($16) if any bottle slot
;         $7EF35C..$7EF35F == $00, else Whisp Ring ($59) if unowned, else +100r.
;   Q4. $A2 -> $A3 -> $AC -> $AB -> $A2 KoRL Wind-Run Regatta:
;       - Hooks existing $A2 (14,23) $B8 Sea Zora Citizen (0 new NPC slots).
;       - Pre-KoRL: Act II hint. Post-KoRL: Regatta offer (works with both
;         placeholder $01A4 and approved [CH2I] Race / Not now via $1CE8).
;       - 45s countdown (2700 frames), pauses cleanly on $10 == $0E overlay,
;         aborts if leaving Lyra Sea ($A0..$BF) or going indoors.
;       - Must pass Gates 0..3 while KORL_Mounted != 0. Passing Gate 3 ($A2)
;         cleanly moors KoRL via KORL_DockAtShore before Link_ReceiveItem:
;           1st win (<=45s)       -> Charge Ring ($58) ($7EF488|$01)
;           Gold win (<30s, 2nd+) -> Whisp Ring ($59) ($7EF488|$02)
;           Repeat win            -> +100 Rupees + win message.
;
; Dialogue gate: uses placeholder-safe message IDs ($00B6/$01A4/$01A6) until
; scawful approves final copy for Messages.org (0x289+). Zero prose commits.
; =============================================================================

; -----------------------------------------------------------------------------
; Guarded SRAM Symbols ($7EF48D..$7EF48E, FreeBlock_Dreams checksummed $7EF000-$7EF4FF)
; Canonical definitions live in Core/sram.asm (strictly after GbcExpandedSolvedBits $7EF488..$7EF48C).
; -----------------------------------------------------------------------------
if not(defined("LYRA_SEA_QUESTS_SRAM_DEFINED"))
  !LYRA_SEA_QUESTS_SRAM_DEFINED = 1
  LyraSeaQuestFlags   = $7EF48D
  LyraSeaQuestFlags2  = $7EF48E
endif
assert LyraSeaQuestFlags == $7EF48D && LyraSeaQuestFlags2 == $7EF48E, "LyraSeaQuestFlags drifted from $7EF48D..$7EF48E"

; LyraSeaQuestFlags ($7EF48D) bits
!LyraQ1_SteleRead     = $01 ; bit 0: Book deciphered $BD Pearl-Slate Stele
!LyraQ1_DiveBD        = $02 ; bit 1: $BD east shelf dive claimed (Heart Piece)
!LyraQ1_DiveA3        = $04 ; bit 2: $A3 twin-palm dive claimed (+50r + 1 Seashell)
!LyraQ1_DiveAC        = $08 ; bit 3: $AC hooked cove dive claimed (+100r + 1 Seashell)
!LyraQ1_AllDivesMask  = $0E ; bits 1..3: all 3 salvage dives claimed
!LyraQ1_Capstone      = $10 ; bit 4: $BD Stele Capstone claimed (Mana Ring $57)
!LyraQ2_SpringFilled  = $20 ; bit 5: $AA Dry Salt Basin filled by Song of Storms
!LyraQ2_FrogMask      = $40 ; bit 6: $AA Frog Stone healed -> Frog Mask ($54)
!LyraQ3_WreckOpened   = $80 ; bit 7: $B6 Frost-Sealed Wreck opened (Bottle #3 / fallback)

; LyraSeaQuestFlags2 ($7EF48E) bits
!LyraQ4_RegattaWon    = $01 ; bit 0: $A2 KoRL Regatta cleared (<=45s -> Charge Ring $58)
!LyraQ4_RegattaGold   = $02 ; bit 1: $A2 KoRL Regatta Gold (<30s -> Whisp Ring $59)
!LyraQ3_WreckMelted   = $04 ; bit 2: $B6 Frost-Sealed Wreck melted by Fire Rod

; -----------------------------------------------------------------------------
; Guarded Transient WRAM Block ($7ED240..$7ED25F, inside 192B free $7ED240..$7ED2FF)
; Strictly after MinishReturn_WramEnd ($7ED23F) and below MirrorLight_HdmaTable ($7ED300).
; -----------------------------------------------------------------------------
if not(defined("LYRA_SEA_QUESTS_WRAM_DEFINED"))
  !LYRA_SEA_QUESTS_WRAM_DEFINED = 1
  LyraQuest_WramStart      = $7ED240
  LyraQuest_Marker         = $7ED240 ; 2B: $514C ('LQ') cold-init sentinel
  LyraQuest_RegattaState   = $7ED242 ; 1B: 0=idle, 1=racing
  LyraQuest_RegattaGate    = $7ED243 ; 1B: active gate index 0..3 ($A3,$AC,$AB,$A2)
  LyraQuest_RegattaTimerLo = $7ED244 ; 1B: countdown lo (2700 = $0A8C = 45s @60Hz)
  LyraQuest_RegattaTimerHi = $7ED245 ; 1B: countdown hi
  LyraQuest_RegattaChoice  = $7ED246 ; 1B: 1=awaiting $A2 Zora offer textbox close
  LyraQuest_Cooldown       = $7ED247 ; 1B: interaction debounce frames
  FrogChoir_PalSynced      = $7ED248 ; 1B: $AA when SP-6 synced for $AA, else 0
  FrogChoir_PalHour        = $7ED249 ; 1B: cached TimeState.Hours ($FF=unset)
  LyraQuest_WramEnd        = $7ED24A
endif
assert LyraQuest_WramStart == $7ED240 && LyraQuest_WramEnd <= $7ED260, "LyraQuest WRAM escaped $7ED240..$7ED25F"
!LyraQuest_MagicMarker = $514C ; 'LQ'

; -----------------------------------------------------------------------------
; Placeholder Message IDs (ZERO canon prose until scawful approves 0x289+)
; -----------------------------------------------------------------------------
!LyraQ1_Msg_SteleUnread    = $00B6 ; Undeciphered Ancient Hylian glyphs
!LyraQ1_Msg_SteleRead      = $01A4 ; Twins' chronicle & bearings placeholder
!LyraQ1_Msg_SteleCapstone  = $01A4 ; Capstone placeholder
!LyraQ2_Msg_DryBasin       = $01A4 ; Dry salt spring placeholder
!LyraQ2_Msg_FilledSpring   = $01A4 ; Filled creek / Frog Stone placeholder
!LyraQ3_Msg_FrostSealed    = $01A4 ; Glacier frost hint placeholder
!LyraQ4_Msg_PreKorl        = $01A6 ; Sea Zora Citizen Act II hint placeholder
!LyraQ4_Msg_RegattaOffer   = $01A4 ; Regatta offer placeholder
!LyraQ4_Msg_RegattaWin     = $01A4 ; Regatta win placeholder
!LyraQ4_Msg_RegattaTimeout = $01A4 ; Regatta timeout placeholder

; -----------------------------------------------------------------------------
; Reward Receipt IDs (Vanilla + OOSI Extended Receipts)
; -----------------------------------------------------------------------------
!LyraReward_HeartPiece = $17 ; Vanilla Heart Piece
!LyraReward_Bottle     = $16 ; Vanilla Empty Bottle
!LyraReward_FrogMask   = $54 ; OOSI_Receipt_FrogMask  ($7EF467 = $01)
!LyraReward_ManaRing   = $57 ; OOSI_Receipt_ManaRing  ($7EF469 |= $01)
!LyraReward_ChargeRing = $58 ; OOSI_Receipt_ChargeRing($7EF469 |= $02)
!LyraReward_WhispRing  = $59 ; OOSI_Receipt_WhispRing ($7EF469 |= $04)

; Shared fallback symbols for isolated unit tests
if not(defined("ZoraDiving"))
  !ZoraDiving = $0AAB
endif
if not(defined("KORL_Flag_Unlocked"))
  !KORL_Flag_Unlocked = $01
endif
if not(defined("Sub_SeaZora_Citizen"))
  !Sub_SeaZora_Citizen = $09
endif
!Lyra_SramStormsRain = $7EE00E
!Lyra_SramRupees     = $7EF360
!Lyra_SramSeashells  = $7EF391
!Lyra_SramBottles    = $7EF35C ; 4 bytes: $7EF35C..$7EF35F
!Lyra_SramFoundEx    = $7EF469 ; FOUNDRINGS_EX
!Lyra_SramMagicEx    = $7EF46A ; MAGICRINGS_EX
!Lyra_RingEx_Whisp   = $04
!Lyra_SeashellCap    = $0A
!Lyra_RupeeMax       = 999

; Vanilla routines (long addresses)
LyraQuest_ShowMsgUncond  = $05E219 ; Sprite_ShowMessageUnconditional (A=lo, Y=hi)
LyraQuest_ShowMsgSolicit = $05E1A7 ; Sprite_ShowSolicitedMessageIfPlayerFacing (A=lo, Y=hi, X=slot -> C=1 if talked)
LyraQuest_ReceiveItem    = $0799AD ; Link_ReceiveItem (Y=item_id, $02E9=0)
LyraQuest_AddSplash      = $0998FC ; AddTransitionSplash (A=$15, Y=$00)

; =============================================================================
; SYNCABLE WORLD COORDINATES & TILE16 CONSTANTS (sync with @island-builder!)
; Special Overworld 1x1 origin: X0 = (area & 7) * $0200, Y0 = ((area - $80) >> 3) * $0200
; Map16 buffer offset in $7E2000: (ty * 64 + tx) * 2
; =============================================================================

; --- Q1: $BD Pearl-Slate Stele (origin $0A00, $0E00; 4x4 Stele at tiles 14..17, 9..12) ---
!LyraQ1_SteleArea      = $BD
!LyraQ1_SteleMinX      = $0AD0 ; col 13..18 full 64px front approach [$0AD0..$0B2F]
!LyraQ1_SteleSpanX     = $0060
!LyraQ1_SteleMinY      = $0EB4 ; rows 11.25..14.9 in front of row-12 stele base [$0EB4..$0EEF]
!LyraQ1_SteleSpanY     = $003C

; --- Q1: 3 Zora Dive Spots (synced with @island-builder #38, 0xAFE ribs, +/-24 px) ---
!LyraQ1_Dive0_Area     = $BD
!LyraQ1_Dive0_X        = $0BD8 ; $BD east shelf deep water (tile 29, 14)
!LyraQ1_Dive0_Y        = $0EE8
!LyraQ1_Dive1_Area     = $A3
!LyraQ1_Dive1_X        = $0728 ; $A3 sheltered bay deep water (tile 18, 25)
!LyraQ1_Dive1_Y        = $0998
!LyraQ1_Dive2_Area     = $AC
!LyraQ1_Dive2_X        = $09A8 ; $AC hooked east bay deep water (tile 26, 21)
!LyraQ1_Dive2_Y        = $0B58
!LyraQ1_DiveHalfSize   = $0018 ; +/- 24 px
!LyraQ1_DiveFullSize   = $0031 ; 49 px inclusive

; --- Q2: $AA Outflow Skerry Rain-Spring (origin $0400, $0A00; synced #38) ---
!LyraQ2_Area           = $AA
!LyraQ2_BasinCenterX   = $04E0 ; 2x2 dry salt basin at tiles (13..14, 11..12)
!LyraQ2_BasinCenterY   = $0AC0
!LyraQ2_BasinOff0      = $059A ; (11*64 + 13)*2
!LyraQ2_BasinOff1      = $059C ; (11*64 + 14)*2
!LyraQ2_BasinOff2      = $061A ; (12*64 + 13)*2
!LyraQ2_BasinOff3      = $061C ; (12*64 + 14)*2
!LyraQ2_BasinWorldX    = $04D0 ; top-left world X of basin (13*16)
!LyraQ2_BasinWorldY    = $0AB0 ; top-left world Y of basin (11*16)
!LyraQ2_FilledTile     = $02BC ; verified Std shallow water Tile16 (pinned)
!LyraQ2_FrogX          = $0598 ; secluded Frog Stone perch across creek (tile 25, 16)
!LyraQ2_FrogY          = $0B08
!LyraQ2_FrogHalfSize   = $0024 ; +/- 36 px forgiving Song of Healing radius
!LyraQ2_FrogFullSize   = $0049 ; 73 px inclusive

; --- Q2: $AA 5-Color Frog Choir world coordinates (syncable with @island-builder!) ---
; Origin $0400, $0A00: 1:1 MM.png / majoras_mask_npcs.xcf 5-Color Frog Choir:
;   - E Perch (clear of Link (25,16), overhead Frog Mask (25,15), & conch (26,14)):
;       Frog 0 Teal/Cyan-Green ($46, SP-6), Frog 1 Grey/White ($40, SP-6)
;   - 2x2 Salt Basin perimeter (high-contrast triad framing the rain-spring):
;       Frog 2 Purple/Magenta ($48, SP-6), Frog 3 Red ($44, SP-1), Frog 4 Yellow/Gold ($42, SP-6)
!LyraQ2_Frog0_X        = $05A4 ; Teal/Cyan-Green Frog (SP-6, E Perch open sand tile 26,16 +4px)
!LyraQ2_Frog0_Y        = $0B00
!LyraQ2_Frog1_X        = $05B4 ; Grey/White Frog      (SP-6, E Perch open sand tile 27,17 +4px)
!LyraQ2_Frog1_Y        = $0B0E
!LyraQ2_Frog2_X        = $04BE ; Purple/Magenta Frog  (SP-6, Basin SW grass tile 12,12 -2px)
!LyraQ2_Frog2_Y        = $0AC0
!LyraQ2_Frog3_X        = $04D8 ; Red Frog             (SP-1, Basin N-center grass tile 13.5,10 -2px)
!LyraQ2_Frog3_Y        = $0A9E
!LyraQ2_Frog4_X        = $04F2 ; Yellow/Gold Frog     (SP-6, Basin SE grass tile 15,12 +2px)
!LyraQ2_Frog4_Y        = $0AC0

; Frog Choir Slot-1 NMI upload enable + isolated-test WRAM fallbacks
!FROG_CHOIR_NMI_UPLOAD = 1
if not(defined("FROG_CHOIR_WRAM_DEFINED"))
  !FROG_CHOIR_WRAM_DEFINED = 1
  FrogChoir_VramState = $7F5ADE
  FrogChoir_LastArea  = $7F5ADF
endif
if not(defined("Slot1Owner_FrogChoir"))
  !Slot1Owner_FrogChoir = $0A
endif
!FrogChoir_ChrNote1    = $4A ; 8x8 single eighth note (♪), Page 1 Slot 1 (SP-6)
!FrogChoir_ChrNote2    = $4B ; 8x8 beamed double eighth note (♫), Page 1 Slot 1 (SP-6)
!FrogChoir_ChrShadow   = $5A ; 8x8 oval hop ground shadow, Page 1 Slot 1 (SP-6)
!FrogChoir_AttrAccent  = $3D ; Priority 3, SP-6 (MM gold/white/#282828 outline), Page 1

; --- Q3: $B6 Frost-Sealed Wreck (origin $0C00, $0C00; synced to live $B6 lockbox 0x0AFD @ (17, 15)) ---
!LyraQ3_Area           = $B6
!LyraQ3_WreckX         = $0D10 ; inlaid stone lockbox 0x0AFD above palm (tile 17, 15)
!LyraQ3_WreckY         = $0CF0
!LyraQ3_WreckOff       = $07A2 ; (15*64 + 17)*2
!LyraQ3_ThawedTile     = $0AFD ; verified Std inlaid stone/lockbox (pinned)
!LyraQ3_OpenedTile     = $0C82 ; verified Std opened sand/deck tile (pinned)

; --- Q4: $A2 -> $A3 -> $AC -> $AB -> $A2 KoRL Wind-Run Regatta (synced #38) ---
!LyraQ4_StartArea      = $A2
!LyraQ4_TimerMax       = 2700  ; 45.0 seconds @ 60 Hz ($0A8C)
!LyraQ4_GoldRemain     = 900   ; >= 15.0s left => finished in <= 30.0s (<30s Gold!)
!LyraQ4_GateHalfSize   = $0028 ; +/- 40 px (exact 5-tile open channel between buoys)
!LyraQ4_GateFullSize   = $0051 ; 81 px inclusive
!LyraQ4_Gate0_Area     = $A3
!LyraQ4_Gate0_X        = $06D8 ; $A3 H-buoys (10,27) & (16,27) -> center (13, 27)
!LyraQ4_Gate0_Y        = $09B8
!LyraQ4_Gate1_Area     = $AC
!LyraQ4_Gate1_X        = $0828 ; $AC V-buoys (2,12) & (2,18) -> center (2, 15)
!LyraQ4_Gate1_Y        = $0AF8
!LyraQ4_Gate2_Area     = $AB
!LyraQ4_Gate2_X        = $0628 ; $AB V-buoys (2,12) & (2,18) -> center (2, 15)
!LyraQ4_Gate2_Y        = $0AF8
!LyraQ4_Gate3_Area     = $A2
!LyraQ4_Gate3_X        = $04E8 ; $A2 H-buoys (11,29) & (17,29) -> center (14, 29)
!LyraQ4_Gate3_Y        = $09D8

; OAM marker tiles (safe vanilla Page 0 sparkle/pip tiles; zero VRAM conflict)
!LyraOam_SparkleChr    = $B7   ; crisp 8x8 diamond sparkle (verified col21_items.asm:2736)
!LyraOam_BubbleAttr    = $24   ; Priority 2, SP-2 (cool cyan/white water sparkle), Page 0
!LyraOam_FrogAttr      = $2A   ; Priority 2, SP-5 (bright emerald/gold), Page 0
!LyraOam_BuoyAttr      = $26   ; Priority 2, SP-3 (bright red/gold buoy flare), Page 0

; =============================================================================
; BANK $6B CODE & TABLES ($6B:8500..$6B:8FFF)
; =============================================================================
pushpc
if not(defined("LYRA_SEA_QUESTS_ISOLATED_TEST"))
  assert Ferryman_Bank6B_End <= $6B8500, "Ferryman overran LyraSeaQuests Bank $6B slice ($6B8500)"
endif
org $6B8500 ; @manifest-org-bank=$6B
LyraSeaQuests_Bank6BStart:

; -----------------------------------------------------------------------------
; Cold-init WRAM guard (preserves all registers & flags, M8/X8, DBR=$00)
; -----------------------------------------------------------------------------
LyraQuest_EnsureInit:
{
  REP #$20
  LDA.l LyraQuest_Marker : CMP.w #!LyraQuest_MagicMarker : BEQ .ok
    SEP #$20
    PHA : PHX
    LDX.b #(LyraQuest_WramEnd-LyraQuest_RegattaState)-1
    LDA.b #$00
    .clr
      STA.l LyraQuest_RegattaState, X
      DEX : BPL .clr
    LDA.b #$FF : STA.l FrogChoir_PalHour
    PLX : PLA
    REP #$20
    LDA.w #!LyraQuest_MagicMarker : STA.l LyraQuest_Marker
  .ok
  SEP #$20
  RTS
}

; -----------------------------------------------------------------------------
; Public Entry 1: LyraQuests_FrameTick
; Chained from LinkMain_FrameHook (after KORL_FrameTick).
; Preserves full A/X/Y, DBR, DP, and P on every exit path!
; -----------------------------------------------------------------------------
LyraQuests_FrameTick:
{
  PHP
  REP #$30
  PHA : PHX : PHY : PHB : PHD
  PEA.w $0000 : PLB : PLB
  PEA.w $0000 : PLD
  SEP #$30

  JSR LyraQuest_EnsureInit

  ; Tick debounce cooldown whenever on live OW module ($09)
  LDA.b $10 : CMP.b #$09 : BNE .chk_non_ow
  LDA.b $1B : BNE .chk_non_ow

  ; Check pending Q4 Regatta offer choice after textbox closes ($10==$09, $11==$00)
  LDA.b $11 : BNE .exit_near
  LDA.l LyraQuest_RegattaChoice : BEQ .no_choice_pending
    LDA.b #$00 : STA.l LyraQuest_RegattaChoice
    LDA.w $1CE8 : BNE .no_choice_pending ; non-zero = player chose "Not now"
      JSR LyraQ4_StartRegatta
  .no_choice_pending

  ; Tick Regatta if active (runs on any Lyra Sea map $A0..$BF, including aboard KoRL!)
  LDA.l LyraQuest_RegattaState : BEQ .not_racing
    JSR LyraQ4_TickRegatta
  .not_racing

  ; Decrement interaction cooldown
  LDA.l LyraQuest_Cooldown : BEQ .cd_zero
    DEC A : STA.l LyraQuest_Cooldown
  .cd_zero

  ; Fast area dispatch: skip non-quest maps immediately!
  LDA.b $8A
  CMP.b #!LyraQ2_Area : BEQ .do_aa
  ; Leaving $AA invalidates SP-6 cache so re-entering $AA always re-syncs cleanly
  PHA : LDA.b #$00 : STA.l FrogChoir_PalSynced : PLA
  CMP.b #!LyraQ1_SteleArea : BEQ .do_bd
  CMP.b #!LyraQ1_Dive1_Area : BEQ .do_a3
  CMP.b #!LyraQ1_Dive2_Area : BEQ .do_ac
  CMP.b #!LyraQ3_Area : BEQ .do_b6
  BRA .exit_near

.chk_non_ow
  ; Keep SP-6 palette cache & Regatta paused during $0E menu/textbox overlay; clear otherwise
  LDA.b $10 : CMP.b #$0E : BEQ .chk_non_ow_regatta
    LDA.b #$00 : STA.l FrogChoir_PalSynced
.chk_non_ow_regatta
  LDA.l LyraQuest_RegattaState : BEQ .exit_near
  LDA.b $10 : CMP.b #$0E : BEQ .exit_near
  LDA.b #$00 : STA.l LyraQuest_RegattaState
  LDA.b #$3C : STA.w $012E ; gentle abort buzz if player warped indoors/menu-quit
.exit_near
  REP #$30
  PLD : PLB : PLY : PLX : PLA
  PLP
  RTL

.do_bd
  JSR LyraQ1_TickSteleInteract
  LDX.b #$00 : JSR LyraQ1_CheckDiveSpot
  BRA .exit_near

.do_a3
  LDX.b #$01 : JSR LyraQ1_CheckDiveSpot
  BRA .exit_near

.do_ac
  LDX.b #$02 : JSR LyraQ1_CheckDiveSpot
  BRA .exit_near

.do_aa
  JSR LyraQ2_TickSpring
  BRA .exit_near

.do_b6
  JSR LyraQ3_TickWreck
  BRA .exit_near
}

; =============================================================================
; SHARED HELPER ROUTINES (M8/X8, DBR=$00, DP=$0000)
; =============================================================================

; Check Link ($22, $20) inside Stele front-approach box and facing Up ($2F == 0).
; Out: C=1 inside & facing Up, C=0 otherwise. Clobbers A.
LyraQ1_InSteleFrontBox:
{
  LDA.b $2F : BNE .no                  ; must face Up toward monument
  REP #$20
  LDA.b $22 : SEC : SBC.w #!LyraQ1_SteleMinX
  CMP.w #!LyraQ1_SteleSpanX : BCS .no16
  LDA.b $20 : SEC : SBC.w #!LyraQ1_SteleMinY
  CMP.w #!LyraQ1_SteleSpanY : BCS .no16
  SEP #$20
  SEC : RTS
.no16
  SEP #$20
.no
  CLC : RTS
}

; Check if Link can perform a shore A-button quest inspect this frame.
; Rejects menus/cutscene ($0FFC/$02E4), cooldown, carrying ($0308), swinging ($3C),
; mounted KoRL, or standing within +/-28 px of moored KoRL (so boat re-board wins).
; Out: C=1 if fresh A-press eligible (consumes $F6 bit 7!), C=0 otherwise.
LyraQuest_CheckShoreAPress:
{
  LDA.l LyraQuest_Cooldown : BNE .no
  LDA.w $0FFC : ORA.w $02E4 : BNE .no
  LDA.w $0308 : ORA.b $3C : BNE .no
  LDA.l KORL_Mounted : BNE .no
  LDA.b $F6 : BIT.b #$80 : BEQ .no
  ; Respect +/-28 px around moored KoRL on same map
  LDA.l KORL_HasAnchor : BEQ .anchor_clear
  LDA.b $8A : CMP.l KORL_AnchorArea : BNE .anchor_clear
    REP #$20
    LDA.b $22 : SEC : SBC.l KORL_AnchorX : CLC : ADC.w #28 : CMP.w #57 : BCS .anchor_clear16
    LDA.b $20 : SEC : SBC.l KORL_AnchorY : CLC : ADC.w #28 : CMP.w #57 : BCC .no16
  .anchor_clear16
    SEP #$20
  .anchor_clear
  LDA.b #$80 : TRB.b $F6
  LDA.b #$10 : STA.l LyraQuest_Cooldown
  SEC : RTS
.no16
  SEP #$20
.no
  CLC : RTS
}

; Surface Zora Link cleanly before Link_ReceiveItem so Link is visible overhead!
LyraQuest_SurfaceZoraIfDiving:
{
  LDA.w !ZoraDiving : BEQ .done
    STZ.w !ZoraDiving
    STZ.b $55
    STZ.w $037B
    STZ.w $0351
    STZ.b $5E
    PHX : PHY
    LDA.b #$15 : LDY.b #$00 : JSL LyraQuest_AddSplash
    PLY : PLX
  .done
  RTS
}

; Award item receipt ID in Y via Link_ReceiveItem (M8/X8, DBR=$00).
LyraQuest_AwardReceiptY:
{
  JSR LyraQuest_SurfaceZoraIfDiving
  STZ.w $02E9
  PHX : PHY
  JSL LyraQuest_ReceiveItem
  PLY : PLX
  RTS
}

; Add 16-bit rupees in A (M=16 on entry/exit) to $7EF360, clamping at 999.
LyraQuest_AddRupees16:
{
  CLC : ADC.l !Lyra_SramRupees
  CMP.w #!Lyra_RupeeMax : BCC +
    LDA.w #!Lyra_RupeeMax
  +
  STA.l !Lyra_SramRupees
  RTS
}

; Increment Seashells ($7EF391) up to cap 10 (M8).
LyraQuest_AddSeashell8:
{
  LDA.l !Lyra_SramSeashells : CMP.b #!Lyra_SeashellCap : BCS +
    INC A : STA.l !Lyra_SramSeashells
  +
  RTS
}

; Viewport-guarded Map16 tile swap (prevents 512px VRAM tilemap aliasing off-screen!).
; In:  M=16, X=16, DBR=$00, DP=$0000:
;      A = target Tile16 ID, X = $7E2000 buffer offset,
;      $08 = tile world X, $0A = tile world Y.
; Out: M=8, X=8. Preserves DP $00/$02/$0C across Overworld_DrawMap16_Persist.
LyraQuest_DrawTileGuarded:
{
  PHA : PHX
  ; Check visible window: (tileX - $E2 + $10) < $0120 AND (tileY - $E8 + $10) < $0100
  LDA.b $08 : SEC : SBC.b $E2 : CLC : ADC.w #$0010 : CMP.w #$0120 : BCS .offscreen
  LDA.b $0A : SEC : SBC.b $E8 : CLC : ADC.w #$0010 : CMP.w #$0100 : BCS .offscreen
    ; Visible: queue persisted VRAM stripe cleanly!
    LDA.b $00 : PHA : LDA.b $02 : PHA : LDA.b $0C : PHA
    LDA $07, S : TAX                   ; saved $7E2000 offset
    LDA $09, S                         ; saved Tile16 ID
    JSL Overworld_DrawMap16_Persist
    REP #$30
    PLA : STA.b $0C : PLA : STA.b $02 : PLA : STA.b $00
    PLX : PLA
    SEP #$30
    LDA.b #$01 : STA.b $14
    RTS
.offscreen
  ; Skip off-screen tiles without mutating $7E2000 so re-entry persistence
  ; redraws BOTH $7E2000 and BG1 VRAM cleanly as soon as the tile scrolls in!
  PLX : PLA
  SEP #$30
  RTS
}

; =============================================================================
; Q1: $BD PEARL-SLATE STELE + 3 ZORA DIVE SPOTS ($BD, $A3, $AC)
; =============================================================================

; A-button inspection of $BD Stele (called from FrameTick on $8A == $BD).
LyraQ1_TickSteleInteract:
{
  ; Clear Book-reading pose ($037A bit 5) once textbox/cutscene finishes (matches $05:F313).
  LDA.w $0FFC : ORA.w $02E4 : BNE .keep_pose
    LDA.w $037A : AND.b #$DF : STA.w $037A
.keep_pose
  JSR LyraQ1_InSteleFrontBox : BCC .done
  JSR LyraQuest_CheckShoreAPress : BCC .done

  LDA.l LyraSeaQuestFlags
  BIT.b #!LyraQ1_SteleRead : BEQ .unread
  AND.b #!LyraQ1_AllDivesMask : CMP.b #!LyraQ1_AllDivesMask : BNE .reread
  LDA.l LyraSeaQuestFlags : BIT.b #!LyraQ1_Capstone : BNE .reread
    ; Already decoded + all 3 dives claimed -> award Mana Ring Capstone on A too!
    ORA.b #!LyraQ1_Capstone : STA.l LyraSeaQuestFlags
    LDA.b #$1B : STA.w $012F
    LDY.b #!LyraReward_ManaRing
    JSR LyraQuest_AwardReceiptY
    RTS
.reread
  LDA.b #!LyraQ1_Msg_SteleRead&$FF
  LDY.b #!LyraQ1_Msg_SteleRead>>8
  JSL LyraQuest_ShowMsgUncond
  RTS
.unread
  LDA.b #!LyraQ1_Msg_SteleUnread&$FF
  LDY.b #!LyraQ1_Msg_SteleUnread>>8
  JSL LyraQuest_ShowMsgUncond
.done
  RTS
}

; Public Entry 2: LyraQ1_TryBookOfSecrets
; Called from Items/book_of_secrets.asm before .fallback_sfx (outdoors $1B == 0).
; Entry: M=8, X=8. Out: C=1 handled (Book read/capstone fired), C=0 not on Stele.
; Preserves X, Y, DBR, DP, M/X width.
LyraQ1_TryBookOfSecrets:
{
  PHP : PHB : PHD
  REP #$30 : PHA : PHX : PHY
  PEA.w $0000 : PLB : PLB
  PEA.w $0000 : PLD
  SEP #$30

  LDA.b $1B : BNE .not_stele
  LDA.b $8A : CMP.b #!LyraQ1_SteleArea : BNE .not_stele
  JSR LyraQ1_InSteleFrontBox : BCC .not_stele

  ; If all 3 dives are already claimed and Capstone not yet claimed -> award Mana Ring!
  ; Do NOT set $037A=$20 here so Link holds the Mana Ring overhead cleanly.
  LDA.l LyraSeaQuestFlags
  AND.b #!LyraQ1_AllDivesMask : CMP.b #!LyraQ1_AllDivesMask : BNE .decipher
  LDA.l LyraSeaQuestFlags : BIT.b #!LyraQ1_Capstone : BNE .decipher
    ORA.b #(!LyraQ1_SteleRead|!LyraQ1_Capstone) : STA.l LyraSeaQuestFlags
    LDA.b #$1B : STA.w $012F
    LDY.b #!LyraReward_ManaRing
    JSR LyraQuest_AwardReceiptY
    BRA .handled

.decipher
  ; Reading pose on Book textbox ($037A = #$20); cleared by LyraQ1_TickSteleInteract on close.
  LDA.b #$20 : STA.w $037A
  LDA.l LyraSeaQuestFlags
  BIT.b #!LyraQ1_SteleRead : BNE .already_read
    ORA.b #!LyraQ1_SteleRead : STA.l LyraSeaQuestFlags
    LDA.b #$1B : STA.w $012F
.already_read
  LDA.b #!LyraQ1_Msg_SteleRead&$FF
  LDY.b #!LyraQ1_Msg_SteleRead>>8
  JSL LyraQuest_ShowMsgUncond

.handled
  REP #$30 : PLY : PLX : PLA
  PLD : PLB : PLP
  SEC
  RTL

.not_stele
  REP #$30 : PLY : PLX : PLA
  PLD : PLB : PLP
  CLC
  RTL
}

; Check Zora Mask diving inside dive spot index X (0=$BD, 1=$A3, 2=$AC).
; Entry: M=8, X=8, DBR=$00, DP=$0000.
LyraQ1_CheckDiveSpot:
{
  LDA.l LyraSeaQuestFlags
  AND.l LyraQ1_DiveBitTbl, X : BNE .done_top ; already claimed
  LDA.w $0FFC : ORA.w $02E4 : BNE .done_top
  LDA.l KORL_Mounted : BNE .done_top
  LDA.b $5D : CMP.b #$04 : BNE .done_top     ; swimming state only
  LDA.w $02B2 : CMP.b #$02 : BNE .done_top   ; Zora Mask form only
  LDA.w !ZoraDiving : BNE .diving_ok         ; actively diving underwater
.done_top
  RTS
.diving_ok

  PHX
  TXA : ASL A : TAX                      ; word index (0, 2, 4)
  REP #$20
  LDA.b $22 : CLC : ADC.w #$0008         ; Link center X
  SEC : SBC.l LyraQ1_DiveXTbl, X
  CLC : ADC.w #!LyraQ1_DiveHalfSize
  CMP.w #!LyraQ1_DiveFullSize : BCS .miss16
  LDA.b $20 : CLC : ADC.w #$000C         ; Link center Y
  SEC : SBC.l LyraQ1_DiveYTbl, X
  CLC : ADC.w #!LyraQ1_DiveHalfSize
  CMP.w #!LyraQ1_DiveFullSize : BCS .miss16
  SEP #$20
  PLX

  ; Claimed! Surface Zora Link cleanly BEFORE item receipt / reward!
  LDA.l LyraSeaQuestFlags : ORA.l LyraQ1_DiveBitTbl, X : STA.l LyraSeaQuestFlags
  LDA.b #$1B : STA.w $012F
  JSR LyraQuest_SurfaceZoraIfDiving

  CPX.b #$00 : BEQ .reward_bd
  CPX.b #$01 : BEQ .reward_a3
    ; $AC: +100 Rupees + 1 Seashell (SFX3.$1B already queued above)
    REP #$20 : LDA.w #100 : JSR LyraQuest_AddRupees16 : SEP #$20
    JSR LyraQuest_AddSeashell8
    RTS
.reward_a3
    ; $A3: +50 Rupees + 1 Seashell (SFX3.$1B already queued above)
    REP #$20 : LDA.w #50 : JSR LyraQuest_AddRupees16 : SEP #$20
    JSR LyraQuest_AddSeashell8
    RTS
.reward_bd
    ; $BD: Budgeted Kotake Heart Piece ($17)
    LDY.b #!LyraReward_HeartPiece
    JSR LyraQuest_AwardReceiptY
    RTS

.miss16
  SEP #$20
  PLX
.done
  RTS
}

LyraQ1_DiveAreaTbl:
  db !LyraQ1_Dive0_Area, !LyraQ1_Dive1_Area, !LyraQ1_Dive2_Area
LyraQ1_DiveBitTbl:
  db !LyraQ1_DiveBD, !LyraQ1_DiveA3, !LyraQ1_DiveAC
LyraQ1_DiveXTbl:
  dw !LyraQ1_Dive0_X, !LyraQ1_Dive1_X, !LyraQ1_Dive2_X
LyraQ1_DiveYTbl:
  dw !LyraQ1_Dive0_Y, !LyraQ1_Dive1_Y, !LyraQ1_Dive2_Y

; =============================================================================
; Q2: $AA OUTFLOW SKERRY RAIN-SPRING (STORMS -> TILE SWAP -> HEALING -> FROG MASK)
; =============================================================================
LyraQ2_TickSpring:
{
  ; Always ensure 5-Color Frog Choir 4BPP art is resident in Slot 1 while on $AA!
  JSL FrogChoir_EnsureVram|$800000

  LDA.l LyraSeaQuestFlags : BIT.b #!LyraQ2_SpringFilled : BNE .spring_filled

  ; --- Pre-Storms: check if Song of Storms rain ($7EE00E != 0) is active on $AA! ---
  LDA.l !Lyra_SramStormsRain : BEQ .chk_dry_hint
    LDA.l LyraSeaQuestFlags : ORA.b #!LyraQ2_SpringFilled : STA.l LyraSeaQuestFlags
    LDA.b #$00 : STA.l FrogChoir_PalSynced ; re-sync SP-6 for rain/post-rain tint
    LDA.b #$1B : STA.w $012F
    JSR LyraQ2_ApplyBasinTiles
    RTS

.chk_dry_hint
  ; A-press near dry basin shows dry hint
  REP #$20
  LDA.b $22 : CLC : ADC.w #$0008 : SEC : SBC.w #!LyraQ2_BasinCenterX
  CLC : ADC.w #$0020 : CMP.w #$0041 : BCS .done16
  LDA.b $20 : CLC : ADC.w #$000C : SEC : SBC.w #!LyraQ2_BasinCenterY
  CLC : ADC.w #$0020 : CMP.w #$0041 : BCS .done16
  SEP #$20
  JSR LyraQuest_CheckShoreAPress : BCC .done
    LDA.b #!LyraQ2_Msg_DryBasin&$FF
    LDY.b #!LyraQ2_Msg_DryBasin>>8
    JSL LyraQuest_ShowMsgUncond
.done
  RTS
.done16
  SEP #$20
  RTS

.spring_filled
  ; Re-entry persistence: check all 4 basin tiles whenever $14 == 0 so off-screen
  ; or partially-visible tiles draw into BOTH $7E2000 & VRAM on scroll-in!
  LDA.b $14 : BNE .after_persist
    JSR LyraQ2_ApplyBasinTiles
.after_persist

  ; If Frog Mask already claimed, nothing left to do on $AA
  LDA.l LyraSeaQuestFlags : BIT.b #!LyraQ2_FrogMask : BNE .done

  ; Check proximity to mossy Frog Stone perch (25, 16) OR filled basin (13..14, 11..12)
  REP #$20
  LDA.b $22 : CLC : ADC.w #$0008 : SEC : SBC.w #!LyraQ2_FrogX
  CLC : ADC.w #!LyraQ2_FrogHalfSize : CMP.w #!LyraQ2_FrogFullSize : BCS .chk_basin_heal16
  LDA.b $20 : CLC : ADC.w #$000C : SEC : SBC.w #!LyraQ2_FrogY
  CLC : ADC.w #!LyraQ2_FrogHalfSize : CMP.w #!LyraQ2_FrogFullSize : BCC .in_heal_zone16
.chk_basin_heal16
  LDA.b $22 : CLC : ADC.w #$0008 : SEC : SBC.w #!LyraQ2_BasinCenterX
  CLC : ADC.w #!LyraQ2_FrogHalfSize : CMP.w #!LyraQ2_FrogFullSize : BCS .done16
  LDA.b $20 : CLC : ADC.w #$000C : SEC : SBC.w #!LyraQ2_BasinCenterY
  CLC : ADC.w #!LyraQ2_FrogHalfSize : CMP.w #!LyraQ2_FrogFullSize : BCS .done16
.in_heal_zone16
  SEP #$20

  ; Check Song of Healing (SongFlag == $01, matches deku_scrub.asm / garo.asm)
  LDA.w $0FFC : ORA.w $02E4 : BNE .done
  LDA.b SongFlag : CMP.b #$01 : BNE .chk_frog_hint
    STZ.b SongFlag
    LDA.l LyraSeaQuestFlags : ORA.b #!LyraQ2_FrogMask : STA.l LyraSeaQuestFlags
    LDA.b #$1B : STA.w $012F
    LDY.b #!LyraReward_FrogMask
    JSR LyraQuest_AwardReceiptY
    RTS

.chk_frog_hint
  JSR LyraQuest_CheckShoreAPress : BCC .done_bot
    LDA.b #!LyraQ2_Msg_FilledSpring&$FF
    LDY.b #!LyraQ2_Msg_FilledSpring>>8
    JSL LyraQuest_ShowMsgUncond
.done_bot
  RTS
}

; Swaps any unfilled dry-basin tiles on $AA to shallow water ($02BC), viewport-guarded!
; Skips already-filled tiles & off-screen tiles (partial-viewport scroll-in safe).
; Preserves DP $08..$0B.
LyraQ2_ApplyBasinTiles:
{
  REP #$20
  LDA.b $08 : PHA : LDA.b $0A : PHA
  SEP #$20
  LDY.b #$00
.loop
  PHY
  TYA : ASL A : TAX
  REP #$30
  LDA.l LyraQ2_BasinOff_Tbl, X : TAX
  LDA.l $7E2000, X : CMP.w #!LyraQ2_FilledTile : BEQ .skip_tile16
    TYA : ASL A : TAX
    LDA.l LyraQ2_BasinX_Tbl, X : STA.b $08
    LDA.l LyraQ2_BasinY_Tbl, X : STA.b $0A
    LDA.l LyraQ2_BasinOff_Tbl, X : TAX
    LDA.w #!LyraQ2_FilledTile
    JSR LyraQuest_DrawTileGuarded
    BRA .next_tile
.skip_tile16
  SEP #$30
.next_tile
  PLY
  INY : CPY.b #$04 : BCC .loop
  REP #$20
  PLA : STA.b $0A : PLA : STA.b $08
  SEP #$20
  RTS
}

LyraQ2_BasinOff_Tbl:
  dw !LyraQ2_BasinOff0, !LyraQ2_BasinOff1, !LyraQ2_BasinOff2, !LyraQ2_BasinOff3
LyraQ2_BasinX_Tbl:
  dw !LyraQ2_BasinWorldX, !LyraQ2_BasinWorldX+16, !LyraQ2_BasinWorldX, !LyraQ2_BasinWorldX+16
LyraQ2_BasinY_Tbl:
  dw !LyraQ2_BasinWorldY, !LyraQ2_BasinWorldY, !LyraQ2_BasinWorldY+16, !LyraQ2_BasinWorldY+16

; =============================================================================
; Q3: $B6 FROST-SEALED WRECK (FIRE ROD MELT -> PERSIST -> BOTTLE #3 / FALLBACK)
; =============================================================================
LyraQ3_TickWreck:
{
  ; Preserve DP $00..$03 and $08..$0B across Ancilla scan & guarded tile swap
  REP #$20
  LDA.b $00 : PHA : LDA.b $02 : PHA : LDA.b $08 : PHA : LDA.b $0A : PHA
  SEP #$20

  LDA.l LyraSeaQuestFlags2 : BIT.b #!LyraQ3_WreckMelted : BEQ +
    BRL .melted
  +

  ; --- Pre-Melt: scan Ancilla 4..0 for Fire Rod shot ($0C4A == $02) ---
  LDY.b #$04
.anc_loop
  LDA.w $0C4A, Y : CMP.b #$02 : BNE .next_anc
  LDA.w $0C04, Y : STA.b $00
  LDA.w $0C18, Y : STA.b $01
  LDA.w $0BFA, Y : STA.b $02
  LDA.w $0C0E, Y : STA.b $03
  REP #$20
  LDA.b $00 : SEC : SBC.w #(!LyraQ3_WreckX-12) : CMP.w #$0029 : BCS .anc_miss16
  LDA.b $02 : SEC : SBC.w #(!LyraQ3_WreckY-12) : CMP.w #$0029 : BCS .anc_miss16
  SEP #$20
    ; Fire Rod hit! Halt fireball (glacia_proto_gates.asm pattern) & melt!
    LDA.b #$01 : STA.w $0C54, Y
    LDA.b #$1F : STA.w $0C68, Y
    LDA.b #$08 : STA.w $0C90, Y
    LDA.b #$2A : STA.w $012E            ; SFX2.$2A fire melt sizzle
    LDA.b #$1B : STA.w $012F            ; SFX3.$1B puzzle chime
    LDA.l LyraSeaQuestFlags2 : ORA.b #!LyraQ3_WreckMelted : STA.l LyraSeaQuestFlags2
    REP #$30
    LDA.w #!LyraQ3_WreckX : STA.b $08
    LDA.w #!LyraQ3_WreckY : STA.b $0A
    LDX.w #!LyraQ3_WreckOff
    LDA.w #!LyraQ3_ThawedTile
    JSR LyraQuest_DrawTileGuarded
    BRL .done
.anc_miss16
  SEP #$20
.next_anc
  DEY : BPL .anc_loop

  ; A-press on frozen wreck shows frost hint
  JSR LyraQ3_InWreckBox : BCC .done_tramp
  JSR LyraQuest_CheckShoreAPress : BCC .done_tramp
    LDA.b #!LyraQ3_Msg_FrostSealed&$FF
    LDY.b #!LyraQ3_Msg_FrostSealed>>8
    JSL LyraQuest_ShowMsgUncond
.done_tramp
  BRL .done

.melted
  ; Re-entry persistence: keep thawed or opened Tile16 intact on $B6 reload
  LDA.b $14 : BNE .after_persist
  LDA.l LyraSeaQuestFlags : BIT.b #!LyraQ3_WreckOpened : BNE .want_opened
    REP #$20
    LDA.l $7E2000+!LyraQ3_WreckOff : CMP.w #!LyraQ3_ThawedTile : BEQ .persist_ok16
    LDA.w #!LyraQ3_ThawedTile
    BRA .redraw_wreck
.want_opened
    REP #$20
    LDA.l $7E2000+!LyraQ3_WreckOff : CMP.w #!LyraQ3_OpenedTile : BEQ .persist_ok16
    LDA.w #!LyraQ3_OpenedTile
.redraw_wreck
    PHA
    LDA.w #!LyraQ3_WreckX : STA.b $08
    LDA.w #!LyraQ3_WreckY : STA.b $0A
    PLA
    REP #$10 : LDX.w #!LyraQ3_WreckOff
    JSR LyraQuest_DrawTileGuarded
    BRA .after_persist
.persist_ok16
  SEP #$20
.after_persist

  ; If already opened, done!
  LDA.l LyraSeaQuestFlags : BIT.b #!LyraQ3_WreckOpened : BNE .done

  ; A-press on thawed chest -> claim Bottle #3 (or Whisp Ring / +100r fallback)!
  JSR LyraQ3_InWreckBox : BCC .done
  JSR LyraQuest_CheckShoreAPress : BCC .done
    LDA.l LyraSeaQuestFlags : ORA.b #!LyraQ3_WreckOpened : STA.l LyraSeaQuestFlags
    LDA.b #$1B : STA.w $012F
    REP #$30
    LDA.w #!LyraQ3_WreckX : STA.b $08
    LDA.w #!LyraQ3_WreckY : STA.b $0A
    LDX.w #!LyraQ3_WreckOff
    LDA.w #!LyraQ3_OpenedTile
    JSR LyraQuest_DrawTileGuarded

    ; Scan Bottle1..4 ($7EF35C..$7EF35F) for an empty slot ($00)
    LDX.b #$03
    .chk_bottle
      LDA.l !Lyra_SramBottles, X : BEQ .award_bottle
      DEX : BPL .chk_bottle
    ; All 4 bottles full -> Whisp Ring ($59) if unowned, else +100 Rupees!
    LDA.l !Lyra_SramFoundEx : ORA.l !Lyra_SramMagicEx
    AND.b #!Lyra_RingEx_Whisp : BNE .award_rupees
      LDY.b #!LyraReward_WhispRing
      JSR LyraQuest_AwardReceiptY
      BRA .done
.award_rupees
    REP #$20 : LDA.w #100 : JSR LyraQuest_AddRupees16 : SEP #$20
    BRA .done
.award_bottle
    LDY.b #!LyraReward_Bottle
    JSR LyraQuest_AwardReceiptY
.done
  REP #$20
  PLA : STA.b $0A : PLA : STA.b $08 : PLA : STA.b $02 : PLA : STA.b $00
  SEP #$20
  RTS
}

; Check Link center within +/-24 px of $B6 Wreck center ($WreckX+8, $WreckY+8).
LyraQ3_InWreckBox:
{
  REP #$20
  LDA.b $22 : CLC : ADC.w #$0008 : SEC : SBC.w #(!LyraQ3_WreckX+8)
  CLC : ADC.w #$0018 : CMP.w #$0031 : BCS .no16
  LDA.b $20 : CLC : ADC.w #$000C : SEC : SBC.w #(!LyraQ3_WreckY+8)
  CLC : ADC.w #$0018 : CMP.w #$0031 : BCS .no16
  SEP #$20
  SEC : RTS
.no16
  SEP #$20
  CLC : RTS
}

; =============================================================================
; Q4: $A2 -> $A3 -> $AC -> $AB -> $A2 KoRL WIND-RUN REGATTA
; =============================================================================

; Public Entry 3: LyraQ4_TrySeaZoraTalk
; Hooked from Sprites/NPCs/sea_zora_cast.asm ($09 Sea Zora Citizen tail, M=8, X=8, DBR=$00, X=slot).
; On $A2 outdoors: pre-KoRL shows $01A6 hint; post-KoRL offers Regatta ($01A4 + choice latch).
; On all other maps / indoors: runs standard Citizen %ShowSolicitedMessage($01A6) cleanly.
; Out: C=1 if $A2 Regatta handler ran, C=0 if default $01A6 Citizen fallback ran.
LyraQ4_TrySeaZoraTalk:
{
  PHP : PHB
  SEP #$30
  PHX
  PEA.w $0000 : PLB : PLB

  LDA.b $1B : BNE .default_citizen
  LDA.b $8A : CMP.b #!LyraQ4_StartArea : BNE .default_citizen
  LDA.w SprSubtype, X : CMP.b #!Sub_SeaZora_Citizen : BNE .default_citizen

  JSR LyraQuest_EnsureInit

  ; Pre-KoRL (Act II): maritime hint to $BD / $B3
  LDA.l KORL_Unlocked : AND.b #!KORL_Flag_Unlocked : BNE .post_korl
    LDA.b #!LyraQ4_Msg_PreKorl&$FF
    LDY.b #!LyraQ4_Msg_PreKorl>>8
    JSL LyraQuest_ShowMsgSolicit
    BRA .handled

.post_korl
  ; Act III: offer KoRL Regatta (arm choice latch only if textbox actually opened!)
  LDA.b #!LyraQ4_Msg_RegattaOffer&$FF
  LDY.b #!LyraQ4_Msg_RegattaOffer>>8
  JSL LyraQuest_ShowMsgSolicit
  BCC .handled
    LDA.l LyraQuest_RegattaState : BNE .handled
      LDA.b #$00 : STA.l $7E1CE8 ; DBR-proof default 0 for placeholder $01A4; [CH2I] overwrites 0/1
      LDA.b #$01 : STA.l LyraQuest_RegattaChoice

.handled
  PLX : PLB : PLP
  SEC
  RTL

.default_citizen
  LDA.b #$A6
  LDY.b #$01
  JSL LyraQuest_ShowMsgSolicit
  PLX : PLB : PLP
  CLC
  RTL
}

; Initialize a fresh 45-second 4-gate Regatta run.
LyraQ4_StartRegatta:
{
  LDA.b #$01 : STA.l LyraQuest_RegattaState
  LDA.b #$00 : STA.l LyraQuest_RegattaGate
  LDA.b #(!LyraQ4_TimerMax&$FF) : STA.l LyraQuest_RegattaTimerLo
  LDA.b #(!LyraQ4_TimerMax>>8)  : STA.l LyraQuest_RegattaTimerHi
  LDA.b #$1B : STA.w $012F ; crisp race-start chime
  RTS
}

; Tick active Q4 Regatta (M8/X8, DBR=$00, DP=$0000).
LyraQ4_TickRegatta:
{
  ; Abort cleanly if Link left Lyra Sea ($A0..$BF)
  LDA.b $8A
  CMP.b #$A0 : BCC .abort_top
  CMP.b #$C0 : BCS .abort_top

  ; Pause timer during cutscenes/text/receipts without aborting
  LDA.w $0FFC : ORA.w $02E4 : BNE .done_top

  ; Decrement 16-bit frame timer
  REP #$20
  LDA.l LyraQuest_RegattaTimerLo
  BEQ .timeout16_top
  DEC A
  STA.l LyraQuest_RegattaTimerLo
  BEQ .timeout16_top
  ; Subtle urgency tick in final 5 seconds (<300 frames, every 32f)
  CMP.w #300 : BCS .no_tick16
  AND.w #$001F : BNE .no_tick16
    SEP #$20
    LDA.b #$20 : STA.w $012F
    BRA .chk_gate
.timeout16_top
  BRL .timeout16
.abort_top
  LDA.b #$00 : STA.l LyraQuest_RegattaState
  LDA.b #$3C : STA.w $012E
.done_top
  RTS
.no_tick16
  SEP #$20

.chk_gate
  ; Gates require actively sailing King of Red Lions!
  LDA.l KORL_Mounted : BEQ .done_top
  LDA.l LyraQuest_RegattaGate : CMP.b #$04 : BCS .abort_top
  TAX
  LDA.b $8A : CMP.l LyraQ4_GateAreaTbl, X : BNE .done_top

  TXA : ASL A : TAX                      ; word offset (0, 2, 4, 6)
  REP #$20
  LDA.b $22 : CLC : ADC.w #$0008
  SEC : SBC.l LyraQ4_GateXTbl, X
  CLC : ADC.w #!LyraQ4_GateHalfSize
  CMP.w #!LyraQ4_GateFullSize : BCS .done16_top
  LDA.b $20 : CLC : ADC.w #$000C
  SEC : SBC.l LyraQ4_GateYTbl, X
  CLC : ADC.w #!LyraQ4_GateHalfSize
  CMP.w #!LyraQ4_GateFullSize : BCS .done16_top
  SEP #$20
  BRA .gate_cleared
.done16_top
  SEP #$20
  RTS
.gate_cleared

  ; Gate cleared!
  LDA.l LyraQuest_RegattaGate : INC A : STA.l LyraQuest_RegattaGate
  CMP.b #$04 : BCS .finish_race
    LDA.b #$1B : STA.w $012F ; gate-pass fanfare
    RTS

.finish_race
  LDA.b #$00 : STA.l LyraQuest_RegattaState
  LDA.b #$1B : STA.w $012F

  ; Tier 1: First Win (<=45s) -> Charge Ring ($58)
  LDA.l LyraSeaQuestFlags2 : BIT.b #!LyraQ4_RegattaWon : BNE .chk_gold
    ORA.b #!LyraQ4_RegattaWon : STA.l LyraSeaQuestFlags2
    JSL KORL_DockAtShore|$800000       ; moor KoRL cleanly so overhead ring pose renders!
    LDY.b #!LyraReward_ChargeRing
    JSR LyraQuest_AwardReceiptY
    RTS

.chk_gold
  ; Tier 2: Gold Win (<30s => Timer >= 900 frames remaining) -> Whisp Ring ($59)
  LDA.l LyraSeaQuestFlags2 : BIT.b #!LyraQ4_RegattaGold : BNE .repeat_win
  REP #$20
  LDA.l LyraQuest_RegattaTimerLo : CMP.w #!LyraQ4_GoldRemain
  SEP #$20
  BCC .repeat_win
    LDA.l LyraSeaQuestFlags2 : ORA.b #!LyraQ4_RegattaGold : STA.l LyraSeaQuestFlags2
    JSL KORL_DockAtShore|$800000
    LDY.b #!LyraReward_WhispRing
    JSR LyraQuest_AwardReceiptY
    RTS

.repeat_win
  ; Repeat win: +100 Rupees + win message (SFX3.$1B already queued above)
  REP #$20 : LDA.w #100 : JSR LyraQuest_AddRupees16 : SEP #$20
  LDA.b #!LyraQ4_Msg_RegattaWin&$FF
  LDY.b #!LyraQ4_Msg_RegattaWin>>8
  JSL LyraQuest_ShowMsgUncond
  RTS

.timeout16
  SEP #$20
  LDA.b #$00 : STA.l LyraQuest_RegattaState
  LDA.b #$3C : STA.w $012E ; timeout buzz
  LDA.b #!LyraQ4_Msg_RegattaTimeout&$FF
  LDY.b #!LyraQ4_Msg_RegattaTimeout>>8
  JSL LyraQuest_ShowMsgUncond
  RTS

.abort
  LDA.b #$00 : STA.l LyraQuest_RegattaState
  LDA.b #$3C : STA.w $012E
  RTS

.done16
  SEP #$20
.done
  RTS
}

LyraQ4_GateAreaTbl:
  db !LyraQ4_Gate0_Area, !LyraQ4_Gate1_Area, !LyraQ4_Gate2_Area, !LyraQ4_Gate3_Area
LyraQ4_GateVertTbl:
  db $00, $01, $01, $00 ; 0=Horizontal buoys (X +/-48), 1=Vertical buoys (Y +/-48)
LyraQ4_GateXTbl:
  dw !LyraQ4_Gate0_X, !LyraQ4_Gate1_X, !LyraQ4_Gate2_X, !LyraQ4_Gate3_X
LyraQ4_GateYTbl:
  dw !LyraQ4_Gate0_Y, !LyraQ4_Gate1_Y, !LyraQ4_Gate2_Y, !LyraQ4_Gate3_Y

; =============================================================================
; PUBLIC ENTRY 4: LyraQuests_FrameEndOam
; Chained from Horse_FrameEndScan after KORL_FrameEndDockedOam.
; Draws zero-sprite-slot OAM cues:
;   - Q1 Dive-spot rising water bubbles on $BD / $A3 / $AC (while unclaimed)
;   - Q2 Frog-spirit shimmer on $AA Frog Stone (after Storms, before Frog Mask)
;   - Q4 Active Regatta left/right floating buoy flares on active gate map
; Preserves all registers, M/X widths, DBR, DP, and DP $00-$0F!
; =============================================================================
LyraQuests_FrameEndOam:
{
  PHP : PHB : PHD
  REP #$30 : PHA : PHX : PHY
  PEA.w $0000 : PLB : PLB
  PEA.w $0000 : PLD
  SEP #$30

  ; Fast exit unless outdoor live Overworld ($10==$09, $1B==0, $11==0, not cutscene)
  LDA.b $10 : CMP.b #$09 : BNE .fast_exit_top
  LDA.b $1B : ORA.b $11 : BNE .fast_exit_top
  LDA.l InCutScene : BNE .fast_exit_top
  LDA.b $8A : CMP.b #$A0 : BCC .fast_exit_top
  CMP.b #$C0 : BCC .ow_live_ok
.fast_exit_top
  BRL .fast_exit
.ow_live_ok

  JSR LyraQuest_EnsureInit

  ; Preserve DP $00..$0B before OAM math
  REP #$20
  LDA.b $00 : PHA : LDA.b $02 : PHA : LDA.b $04 : PHA
  LDA.b $06 : PHA : LDA.b $08 : PHA : LDA.b $0A : PHA
  SEP #$20

  ; 1) Q1 Dive-spot rising bubbles (if on $BD/$A3/$AC and unclaimed)
  LDX.b #$02
.dive_scan
  LDA.b $8A : CMP.l LyraQ1_DiveAreaTbl, X : BEQ .dive_found
  DEX : BPL .dive_scan
  BRA .chk_frog_oam

.dive_found
  LDA.l LyraSeaQuestFlags : AND.l LyraQ1_DiveBitTbl, X : BNE .chk_frog_oam
    TXA : ASL A : TAX
    REP #$20
    LDA.l LyraQ1_DiveXTbl, X : STA.b $00
    LDA.l LyraQ1_DiveYTbl, X : STA.b $02
    ; Gentle rising bob (-0..-7 px on frame counter $1A)
    LDA.b $1A : LSR #2 : AND.w #$0007 : EOR.w #$FFFF : INC A
    CLC : ADC.b $02 : STA.b $02
    SEP #$20
    LDA.b #!LyraOam_BubbleAttr : STA.b $04
    JSR LyraQuest_EmitOam8
    ; Second staggered bubble (+6 px X, +4 px Y phase-shifted)
    REP #$20
    LDA.b $00 : CLC : ADC.w #$0006 : STA.b $00
    LDA.b $02 : CLC : ADC.w #$0004 : STA.b $02
    SEP #$20
    JSR LyraQuest_EmitOam8

.chk_frog_oam
  ; 2) Q2 5-Color Frog Choir animated OAM sprites on $AA (all 3 quest states!)
  LDA.b $8A : CMP.b #!LyraQ2_Area : BNE .chk_regatta_oam
    JSL FrogChoir_DrawOam|$800000

.chk_regatta_oam
  ; 3) Q4 Regatta active gate buoy flares (Horizontal: X +/-48, Vertical: Y +/-48)
  LDA.l LyraQuest_RegattaState : CMP.b #$01 : BNE .regatta_skip
  LDA.l LyraQuest_RegattaGate : CMP.b #$04 : BCS .regatta_skip
  TAX
  LDA.b $8A : CMP.l LyraQ4_GateAreaTbl, X : BEQ .regatta_draw
.regatta_skip
  BRL .pop_dp_exit
.regatta_draw
    LDA.l LyraQ4_GateVertTbl, X : PHA
    TXA : ASL A : TAX
    LDA.b #!LyraOam_BuoyAttr : STA.b $04
    PLA : BNE .regatta_vert
      ; Horizontal gate ($A3, $A2): buoy pair at (X-48, Y-6) and (X+48, Y-6)
      REP #$20
      LDA.b $1A : LSR #3 : AND.w #$0001 : CLC : ADC.l LyraQ4_GateYTbl, X : SEC : SBC.w #6 : STA.b $02
      LDA.l LyraQ4_GateXTbl, X : SEC : SBC.w #48 : STA.b $00
      SEP #$20
      JSR LyraQuest_EmitOam8
      REP #$20
      LDA.b $00 : CLC : ADC.w #96 : STA.b $00
      SEP #$20
      JSR LyraQuest_EmitOam8
      BRA .pop_dp_exit
.regatta_vert
      ; Vertical gate ($AC, $AB): buoy pair at (X, Y-54) and (X, Y+42)
      REP #$20
      LDA.l LyraQ4_GateXTbl, X : STA.b $00
      LDA.b $1A : LSR #3 : AND.w #$0001 : CLC : ADC.l LyraQ4_GateYTbl, X : SEC : SBC.w #54 : STA.b $02
      SEP #$20
      JSR LyraQuest_EmitOam8
      REP #$20
      LDA.b $02 : CLC : ADC.w #96 : STA.b $02
      SEP #$20
      JSR LyraQuest_EmitOam8

.pop_dp_exit
  REP #$20
  PLA : STA.b $0A : PLA : STA.b $08 : PLA : STA.b $06
  PLA : STA.b $04 : PLA : STA.b $02 : PLA : STA.b $00

.fast_exit
  REP #$30 : PLY : PLX : PLA
  PLD : PLB : PLP
  RTL
}

; Emit one 8x8 OAM marker at world ($00, $02) with attribute $04.
; Scans backwards from slot 123 ($09EC, below KoRL docked slots $09F0..$09FC) to slot 64 ($0900).
; Clips strictly to [0..247] x [$18..$D8] (zero HUD overlap, zero X-high wrap).
; Entry/Exit: M=8, X=8, DBR=$00, DP=$0000. Preserves $00..$04.
LyraQuest_EmitOam8:
{
  REP #$20
  LDA.b $00 : SEC : SBC.b $E2 : CMP.w #248 : BCS .skip16
  STA.b $06
  LDA.b $02 : SEC : SBC.b $E8 : CMP.w #$0018 : BCC .skip16
  CMP.w #$00D9 : BCS .skip16
  STA.b $08
  SEP #$20

  REP #$10
  LDY.w #$01EC                         ; $0800 + $01EC = $09EC (slot 123, strictly below KoRL $09F0)
.find_slot
  LDA.w $0801, Y : CMP.b #$F0 : BEQ .write_slot
  DEY #4
  CPY.w #$0100 : BCS .find_slot        ; floor at $0900 (slot 64)
  SEP #$10
  RTS

.write_slot
  LDA.b $06 : STA.w $0800, Y
  LDA.b $08 : STA.w $0801, Y
  LDA.b #!LyraOam_SparkleChr : STA.w $0802, Y
  LDA.b $04 : STA.w $0803, Y
  REP #$20
  TYA : LSR #2 : TAX
  SEP #$20
  STZ.w $0A20, X                       ; 8x8 size (0), X-high = 0
  SEP #$10
  RTS

.skip16
  SEP #$20
  RTS
}

LyraSeaQuests_Bank6BEnd:
print "LyraSeaQuests Bank $6B end PC:    ", pc, " (", dec(LyraSeaQuests_Bank6BEnd-LyraSeaQuests_Bank6BStart), " bytes, ", dec($6B9000-pc()), " B free)"
assert pc() <= $6B9000, "Overworld/lyra_sea_quests.asm exceeded Bank $6B slice ($6B8500..$6B8FFF)"

; =============================================================================
; BANK $6B SLICE 2 ($6B:B880..$6B:BFFF, 1,920 B) — $AA 5-Color Frog Choir
; Cleanly after weather_system.asm ($6BB600..$6BB847) and strictly before
; Wayward MC Cast ($6BC000). High-Bank DBR=$00 invariant throughout.
; =============================================================================
org $6BB880 ; @manifest-org-bank=$6B
FrogChoir_Bank6BStart:

; -----------------------------------------------------------------------------
; FrogChoir_EnsureVram: Acquire Slot-1 ($5400..$57FF) on $AA, arm 8x256B DMA,
; and sync dedicated 15-color MM.png Frog Choir SP-6 palette via Day/Night.
; Preserves full 16-bit A, X, Y, caller P, and DBR. Pure stack+Long (0 DP writes).
; -----------------------------------------------------------------------------
FrogChoir_EnsureVram:
{
  PHP
  REP #$30
  PHA : PHX : PHY
  SEP #$30

  LDA.b $1B : BNE .done
  LDA.b $8A : CMP.b #!LyraQ2_Area : BNE .done

if defined("NMI_ARBITER_DEFINED")
  REP #$30
  LDX.w #!LyraQ2_Area                      ; (ind=0 << 8) | $AA
  LDY.w #$0000                             ; substate = 0
  SEP #$20
  LDA.b #!Slot1Owner_FrogChoir
  JSL Slot1_Acquire|$800000
  BCC .check_reload
    LDA.b #!LyraQ2_Area : STA.l FrogChoir_LastArea
    LDA.b #$00 : STA.l FrogChoir_PalSynced
    BRA .sync_pal
.check_reload
  SEP #$20
  LDA.b $19 : BNE .rearm
  LDA.l $7E0412 : BEQ .sync_pal
  CMP.b #$10 : BCC .rearm
  BRA .sync_pal
.rearm
  LDA.b #$80
  STA.l FrogChoir_VramState
  STA.l Slot1_Stage
  STA.l Slot1_LaneVramMirror+!Slot1Owner_FrogChoir
  LDA.b #!LyraQ2_Area : STA.l FrogChoir_LastArea
  LDA.b #$00 : STA.l FrogChoir_PalSynced
else
  LDA.b $19 : BNE .arm_local
  LDA.l $7E0412 : BEQ +
  CMP.b #$10 : BCC .arm_local
+
  LDA.l FrogChoir_VramState : BEQ .arm_local
  LDA.l FrogChoir_LastArea : CMP.b #!LyraQ2_Area : BEQ .sync_pal
.arm_local
  LDA.b #!LyraQ2_Area : STA.l FrogChoir_LastArea
  LDA.b #$80 : STA.l FrogChoir_VramState
  LDA.b #$00 : STA.l FrogChoir_PalSynced
endif

.sync_pal
  JSR FrogChoir_SyncPalette

.done
  REP #$30
  PLY : PLX : PLA
  PLP
  RTL
}

; -----------------------------------------------------------------------------
; FrogChoir_SyncPalette: Sync 15 exact MM.png BGR555 words into SP-6
; (PALB_SPR6A+2 / PAL_SPR6A+2) through LoadDayNightPaletteEffect once per $AA
; entry or TimeState.Hours change. Safe on $AA (only Raven $00, Crab $58, and
; Docked KoRL $C6 appear here; none use SP-6).
; Entry: M=8, DBR=$00. Exit: M=8. Preserves caller stack frame.
; -----------------------------------------------------------------------------
FrogChoir_SyncPalette:
{
  SEP #$20
  LDA.l FrogChoir_PalSynced : CMP.b #!LyraQ2_Area : BNE .do_sync
  LDA.l TimeState.Hours : CMP.l FrogChoir_PalHour : BEQ .already_synced

.do_sync
  LDA.b #!LyraQ2_Area : STA.l FrogChoir_PalSynced
  LDA.l TimeState.Hours : STA.l FrogChoir_PalHour

  REP #$30
  LDY.w #$0000
.pal_loop
  TYX
  LDA.l FrogChoir_PaletteTable, X : PHA
  TYA : CLC : ADC.w #$01C2 : TAX           ; $7EC300 + $01C2 = PALB_SPR6A+2 (SP-6 C1)
  PLA
  JSL LoadDayNightPaletteEffect
  TYX
  STA.l PAL_SPR6A+2, X                     ; mirror into fade/restore buffer $7EC6C2..$7EC6DE
  INY #2
  CPY.w #30 : BNE .pal_loop
  SEP #$20
  INC.b $15                                ; request CGRAM DMA on next NMI

.already_synced
  RTS
}

; Dedicated 15 exact BGR555 words from MM.png / majoras_mask_npcs.xcf Frog Choir union (C1..C15)
FrogChoir_PaletteTable:
  dw $14A5, $7FFF, $42DB, $150E            ; C1-C4 : #282828 outline, #F8F8F8 eyes, #D8B080 throat, #704028 belly/gold-dark
  dw $29A5, $4ACA, $67B4                   ; C5-C7 : Teal/Cyan-Green (#286850, #50B090, #A0E8C8)
  dw $40B0, $6CBB, $7D7F                   ; C8-C10: Purple/Magenta  (#802880, #D828D8, #F858F8)
  dw $254B, $35CF, $4E95                   ; C11-13: Grey/White      (#585048, #787068, #A8A098)
  dw $1639, $171E                          ; C14-15: Yellow/Gold     (#C88828, #F0C028) + ♪/♫ notes

; Verify active outdoor $AA location & cached area (M=8, X=16, DBR=$00).
; Out: C=1 valid, C=0 abort.
FrogChoir_CheckCtx:
{
  LDA.b $1B : BNE .bad
  LDA.b $8A : CMP.b #!LyraQ2_Area : BNE .bad
  CMP.l FrogChoir_LastArea : BNE .bad
    SEC : RTS
.bad
  CLC : RTS
}

; Stream one 256-byte linear chunk -> Slot 1 ($5400 + s*$80), 8 stages ($80..$87 -> $01).
; Entry/Exit: M=8, X=16, DBR=$00. Restores $4304=#$7E, $4302=$0ADC for $008B5C.
FrogChoir_DmaOneStage:
{
  PHX : PHY
  LDA.b #$80 : STA.w $2115
  LDA.b #FrogChoir_GfxStart>>16 : STA.w $4304

  REP #$20
  LDA.w #$1801 : STA.w $4300
  LDA.l FrogChoir_VramState : AND.w #$0007
  XBA                                      ; s << 8 ($0000..$0700)
  PHA
  CLC : ADC.w #FrogChoir_GfxStart&$FFFF : STA.w $4302
  PLA
  LSR A                                    ; s << 7 ($0000..$0380)
  CLC : ADC.w #$5400 : STA.w $2116
  LDA.w #$0100 : STA.w $4305               ; 256 B linear burst
  SEP #$20
  LDA.b #$01 : STA.w $420B

  LDA.l FrogChoir_VramState : INC A
  CMP.b #$88 : BCC +
    LDA.b #$01                             ; Stage 7 complete -> live ($5400..$57FF)!
  +
  STA.l FrogChoir_VramState
if defined("NMI_ARBITER_DEFINED")
  STA.l Slot1_LaneVramMirror+!Slot1Owner_FrogChoir
  BPL .stage_done
    STA.l Slot1_Stage
    BRA .stage_sync_end
.stage_done
  PHA
  LDA.b #$00 : STA.l Slot1_Stage
  PLA
.stage_sync_end
endif

  ; Restore animated BG DMA defaults for $008B5C
  LDA.b #$7E : STA.w $4304
  REP #$20
  LDA.w $0ADC : STA.w $4302
  SEP #$20
  PLY : PLX
  RTS
}

; Priority-2 MidframeGuards NMI entry (M=8, X=16, DBR=$00).
; Out: M=8, X=16, DBR=$00, $4304=#$7E, $4302=$0ADC; C=1 if DMA ran.
FrogChoir_NmiUpload:
{
  SEP #$20
  REP #$10
if defined("NMI_ARBITER_DEFINED")
  LDA.l Slot1_ActiveOwner : CMP.b #!Slot1Owner_FrogChoir : BNE .abort
endif
  JSR FrogChoir_CheckCtx : BCC .abort

  LDA.l FrogChoir_VramState
  BPL .idle
  CMP.b #$88 : BCS .abort
  LDA.b $19 : BNE .yield
  LDA.w $0412 : BEQ +
  CMP.b #$10 : BCC .yield
+
if defined("NMI_ARBITER_DEFINED")
  REP #$20
  LDA.w #256
  JSL NmiArbiter_TrySpend|$800000
  SEP #$20
  BCS .yield
endif
  JSR FrogChoir_DmaOneStage
  SEC
  RTL

.abort
  LDA.b #$00 : STA.l FrogChoir_VramState
.yield
.idle
  CLC
  RTL
}

; Priority-3 NmiArbiter_RunSlot1 entry (M=8, X=16, DBR=$00; 256 B already spent).
; Out: A = updated FrogChoir_VramState (M=8, X=16, DBR=$00).
FrogChoir_ArbiterStage:
{
  SEP #$20
  REP #$10
  JSR FrogChoir_CheckCtx : BCC .abort
  LDA.l FrogChoir_VramState
  BPL .ret_state
  CMP.b #$88 : BCS .abort
  LDA.b $19 : BNE .ret_state
  LDA.w $0412 : BEQ +
  CMP.b #$10 : BCC .ret_state
+
  JSR FrogChoir_DmaOneStage
  LDA.l FrogChoir_VramState
.ret_state
  RTL
.abort
  LDA.b #$00 : STA.l FrogChoir_VramState
  RTL
}

; -----------------------------------------------------------------------------
; FrogChoir_DrawOam: Draw all 5 canonical MM.png Frog Choir sprites on $AA.
; Entry from LyraQuests_FrameEndOam: M=8, X=8, DBR=$00, DP=$0000, $00..$0B saved.
; Never emits a single OAM tile until FrogChoir_VramState == #$01 AND SP-6 is
; synced (0 garbage flash).
;   - Pre-Storms ($7EF48D & $20 == 0): quiet seated frogs gently alternating
;     literal MM.png Sit (+$00) and Croak (+$20).
;   - Post-Storms ($7EF48D & $20 != 0): joyful parabolic hop + singing croak
;     (+$20) with ground shadow ($5A) and rising MM-gold ♪/♫ notes ($4A/$4B).
; -----------------------------------------------------------------------------
FrogChoir_DrawOam:
{
  LDA.l FrogChoir_VramState : CMP.b #$01 : BNE .exit_early
  LDA.l FrogChoir_PalSynced : CMP.b #!LyraQ2_Area : BNE .exit_early
if defined("NMI_ARBITER_DEFINED")
  LDA.l Slot1_ActiveOwner : CMP.b #!Slot1Owner_FrogChoir : BNE .exit_early
endif
  LDA.b $19 : BEQ .ready
.exit_early
  RTL
.ready

  ; $09 = singing mode (0 = quiet pre-Storms, non-zero = joyful post-Storms/post-Healing)
  LDA.l LyraSeaQuestFlags : AND.b #!LyraQ2_SpringFilled : STA.b $09

  LDX.b #$04
.frog_loop
  STX.b $0A                                ; $0A = frog index (4 down to 0)
  STZ.b $07                                ; $07 = hop offset (0..8 px)

  ; Compute staggered 64-frame phase: $0B = ($1A + phase[i]) & #$3F
  LDA.b $1A : CLC : ADC.l FrogChoir_PhaseTbl, X : AND.b #$3F : STA.b $0B

  ; Load frog world X ($00) and base Y ($02) (65816 long-indexed requires X!)
  TXA : ASL A : TAX
  REP #$20
  LDA.l FrogChoir_XTbl, X : STA.b $00
  LDA.l FrogChoir_YTbl, X : STA.b $02
  SEP #$20

  ; Select pose offset ($00 = literal MM.png Sit, $20 = faithful MM.png Croak/Sing)
  LDA.b $09 : BEQ .quiet_pose

  ; --- Post-Storms Joyful Singing Choir ---
  LDA.b $0B
  CMP.b #16 : BCC .do_hop
  CMP.b #36 : BCC .do_croak
    LDA.b #$00 : BRA .have_pose            ; Sit (frames 36..63)

.do_croak
  LDA.b #$20 : BRA .have_pose              ; Singing/Croak (frames 16..35)

.do_hop
  ; Frames 0..15: Parabolic 8px hop + ground shadow + singing croak + ♪/♫ note!
  TAX
  LDA.l FrogChoir_HopArcTbl, X : STA.b $07
  ; 1) Emit 8x8 ground shadow FIRST (higher OAM slot = renders BEHIND frog!)
  REP #$20
  LDA.b $00 : PHA : CLC : ADC.w #$0004 : STA.b $00
  LDA.b $02 : PHA : CLC : ADC.w #$000B : STA.b $02
  SEP #$20
  LDA.b #!FrogChoir_ChrShadow : STA.b $04
  LDA.b #!FrogChoir_AttrAccent : STA.b $05
  JSR FrogChoir_EmitOam8
  REP #$20
  PLA : STA.b $02 : PLA : STA.b $00
  SEP #$20
  LDA.b #$20                               ; Singing/Croak pose while hopping
  BRA .have_pose

.quiet_pose
  ; --- Pre-Storms Thirsty Basin: stationary Sit (0..47) / slow Croak (48..63) ---
  LDA.b $0B : CMP.b #48 : BCS .quiet_croak
    LDA.b #$00 : BRA .have_pose
.quiet_croak
  LDA.b #$20

.have_pose
  ; 2) Emit 16x16 Frog body at (X, Y - hop) without touching $07/$09
  LDX.b $0A
  CLC : ADC.l FrogChoir_BaseChrTbl, X : STA.b $04
  LDA.l FrogChoir_AttrTbl, X : STA.b $05
  LDA.b $07 : BEQ .emit_body
    REP #$20
    AND.w #$00FF : EOR.w #$FFFF : INC A : CLC : ADC.b $02 : STA.b $02
    SEP #$20
.emit_body
  JSR FrogChoir_EmitOam16

  ; Post-Storms rising golden music note ♪/♫ during hop frames 0..15
  LDA.b $09 : BEQ .next_frog
  LDA.b $0B : CMP.b #16 : BCS .next_frog
    LSR A
    REP #$20
    AND.w #$00FF : CLC : ADC.w #$0008
    EOR.w #$FFFF : INC A : CLC : ADC.b $02 : STA.b $02
    LDA.b $00 : CLC : ADC.w #$000A : STA.b $00
    SEP #$20
    LDA.b $0A : AND.b #$01 : BNE .note_double
      LDA.b #!FrogChoir_ChrNote1 : BRA .emit_note
.note_double
      LDA.b #!FrogChoir_ChrNote2
.emit_note
    STA.b $04
    LDA.b #!FrogChoir_AttrAccent : STA.b $05
    JSR FrogChoir_EmitOam8

.next_frog
  LDX.b $0A
  DEX : BMI .exit_done
    BRL .frog_loop

.exit_done
  RTL
}

; Emit one 16x16 OAM sprite at world ($00, $02), CHR $04, attr $05.
; Strictly clips to [0..239] x [$18..$D0]; scans slots 123 ($09EC) down to 64 ($0900).
; Entry/Exit: M=8, X=8, DBR=$00, DP=$0000. Preserves $00..$05, $07, $09..$0B.
FrogChoir_EmitOam16:
{
  REP #$20
  LDA.b $00 : SEC : SBC.b $E2 : CMP.w #240 : BCS .skip16
  SEP #$20 : STA.b $06 : REP #$20
  LDA.b $02 : SEC : SBC.b $E8 : CMP.w #$0018 : BCC .skip16
  CMP.w #$00D1 : BCS .skip16
  SEP #$20 : STA.b $08
  LDA.b #$02                               ; 16x16 size bit
  BRA FrogChoir_EmitOamCommon
.skip16
  SEP #$20
  RTS
}

; Emit one 8x8 OAM accent at world ($00, $02), CHR $04, attr $05.
; Strictly clips to [0..247] x [$18..$D8]; scans slots 123 ($09EC) down to 64 ($0900).
FrogChoir_EmitOam8:
{
  REP #$20
  LDA.b $00 : SEC : SBC.b $E2 : CMP.w #248 : BCS .skip8
  SEP #$20 : STA.b $06 : REP #$20
  LDA.b $02 : SEC : SBC.b $E8 : CMP.w #$0018 : BCC .skip8
  CMP.w #$00D9 : BCS .skip8
  SEP #$20 : STA.b $08
  LDA.b #$00                               ; 8x8 size bit
  BRA FrogChoir_EmitOamCommon
.skip8
  SEP #$20
  RTS
}

FrogChoir_EmitOamCommon:
{
  PHA                                      ; save size byte (0 or 2)
  REP #$10
  LDY.w #$01EC                             ; slot 123 (strictly below KoRL $09F0..$09FC)
.find_slot
  LDA.w $0801, Y : CMP.b #$F0 : BEQ .write_slot
  DEY #4
  CPY.w #$0100 : BCS .find_slot
  SEP #$10
  PLA
  RTS
.write_slot
  LDA.b $06 : STA.w $0800, Y
  LDA.b $08 : STA.w $0801, Y
  LDA.b $04 : STA.w $0802, Y
  LDA.b $05 : STA.w $0803, Y
  REP #$20 : TYA : LSR #2 : TAX : SEP #$20
  PLA : STA.w $0A20, X                     ; size (0=8x8, 2=16x16), X-high = 0
  SEP #$10
  RTS
}

; --- 5-Color MM.png Frog Choir Data Tables (index 0..4: Teal, Grey, Purple, Red, Gold) ---
FrogChoir_XTbl:
  dw !LyraQ2_Frog0_X, !LyraQ2_Frog1_X, !LyraQ2_Frog2_X, !LyraQ2_Frog3_X, !LyraQ2_Frog4_X
FrogChoir_YTbl:
  dw !LyraQ2_Frog0_Y, !LyraQ2_Frog1_Y, !LyraQ2_Frog2_Y, !LyraQ2_Frog3_Y, !LyraQ2_Frog4_Y
FrogChoir_BaseChrTbl:
  db $46, $40, $48, $44, $42               ; Teal, Grey/White, Purple/Magenta, Red, Yellow/Gold (Croak = +$20)
FrogChoir_AttrTbl:
  db $3D, $3D, $3D, $33, $3D               ; SP-6 ($3D) for Teal/Grey/Purple/Gold; Global SP-1 ($33) for Red
FrogChoir_PhaseTbl:
  db 0, 12, 24, 36, 48                     ; Staggered choir animation phases across 64-frame bar
FrogChoir_HopArcTbl:
  db 1, 3, 5, 6, 7, 8, 8, 8, 8, 8, 7, 6, 5, 3, 1, 0

FrogChoir_Bank6BEnd:
print "FrogChoir Bank $6B end PC:        ", pc, " (", dec(FrogChoir_Bank6BEnd-FrogChoir_Bank6BStart), " bytes, ", dec($6BC000-pc()), " B free)"
assert pc() <= $6BC000, "FrogChoir exceeded Bank $6B slice ($6BB880..$6BBFFF)"

; =============================================================================
; BANK $6C GFX SLICE ($6C:F800..$6C:FFFF, exact 2,048 B) — 1:1 MM.png Frog Choir
; Cleanly after ExtraMasks ($6C:D000..$6C:F405, >1 KB headroom) at the tail of
; Bank $6C. Page-aligned for 8 x 256 B Slot-1 DMA.
; =============================================================================
org $6CF800 ; @manifest-org-bank=$6C
FrogChoir_GfxStart:
  incbin "../Data/graphics/npcs/lyra_frog_choir.4bpp"
FrogChoir_GfxEnd:
assert FrogChoir_GfxEnd-FrogChoir_GfxStart == $0800, "FrogChoir 4BPP sheet must be 2048 bytes"
assert (FrogChoir_GfxStart>>16) == ((FrogChoir_GfxEnd-1)>>16), "FrogChoir DMA source crossed bank"
assert pc() == $6D0000, "FrogChoir GFX slice drifted from $6CF800..$6CFFFF"
pullpc

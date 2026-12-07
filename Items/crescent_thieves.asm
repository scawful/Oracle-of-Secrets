; ==============================================================================
; Items/crescent_thieves.asm — Crescent Island Thieves Save-Safe Gear Custody
; ==============================================================================
; Bank $6B gameplay & custody module (Q-OOS-12, decisions.org:4320-4430).
; Zero Bank $2B bytes. All code runs with DBR=$00 (LowRAM safe from Bank $6B).
;
; Exclusive SRAM ($7EF441..$7EF447, Core/sram.asm):
;   CrescentGearFlags         ($7EF441): stolen / returned / complete bits
;   CrescentStashedSword      ($7EF442): exact $7EF359 level
;   CrescentStashedStoryBlade ($7EF443): exact SwordStoryBlade ($7EF3BC)
;   CrescentStashedSwordFlags ($7EF444): exact SwordSlotFlags ($7EF3BD)
;   CrescentStashedShield     ($7EF445): exact $7EF35A level
;   CrescentStashedFeather    ($7EF446): exact $7EF34D level
;   CrescentCustodyGuard      ($7EF447): $C7 active custody / $CE settled
;
; Exclusive WRAM ($7F5F62..$7F5F81 inside UNUSED_7F5F02):
;   Shared post-b1 block defined once across all four Bank $6B modules.
;
; Decided return order (strictly enforced):
;   1. Trade          -> Shield ($7EF35A)
;   2. Camp Game      -> Roc's Feather ($7EF34D)
;   3. Fist-Fight Duel-> Sword ($7EF359 + SwordStoryBlade + SwordSlotFlags)
; ==============================================================================

if not(defined("POST_B1_WRAM_DEFINED"))
  !POST_B1_WRAM_DEFINED = 1
  Ferryman_MenuState        = $7F5F62
  Ferryman_DestStop         = $7F5F63
  Ferryman_OriginStop       = $7F5F64
  Ferryman_StagedArea       = $7F5F65
  Ferryman_SprSlot          = $7F5F66
  GaroDuel_State            = $7F5F67
  GaroDuel_Hits             = $7F5F68
  GaroDuel_Timer            = $7F5F69
  GaroDuel_IFrames          = $7F5F6A
  GaroDuel_AreaStamp        = $7F5F6B
  Crescent_DuelState        = $7F5F6C
  Crescent_DuelHits         = $7F5F6D
  Crescent_TempScratch      = $7F5F6E
  FaroreSwap_Active         = $7F5F6F
  FaroreSwap_PartnerReady   = $7F5F70
  FaroreSwap_Cooldown       = $7F5F71
  FaroreSwap_SavedMask      = $7F5F72
  FaroreSwap_SavedGfx       = $7F5F73
  FaroreSwap_AnchorX        = $7F5F74 ; 2 bytes
  FaroreSwap_AnchorY        = $7F5F76 ; 2 bytes
  FaroreSwap_AnchorRoom     = $7F5F78 ; 2 bytes
  FaroreSwap_AllowOverride  = $7F5F7A
  FaroreSwap_InputPrev      = $7F5F7B
endif

!Crescent_SramSword         = $7EF359
!Crescent_SramShield        = $7EF35A
!Crescent_SramFeather       = $7EF34D
!Crescent_SramStoryBlade    = $7EF3BC
!Crescent_SramSwordFlags    = $7EF3BD

!Crescent_FistDuelMaxHits   = 3

; Approved Crescent Island Thieves + Minish Boat Stash message IDs ($028C..$0298)
; Text data lives in Bank $6B below and is installed into $7F71C0+($28C..$298)*3
; by CrescentThieves_InstallMessagePointers (called from MinishTutorialPointers).
!CrescentMsg_Ambush         = $028C
!CrescentMsg_ChiefTaunt     = $028D
!CrescentMsg_ChiefRespect   = $028E
!CrescentMsg_TradeOffer     = $028F
!CrescentMsg_TradePost      = $0290
!CrescentMsg_CampOffer      = $0291
!CrescentMsg_CampPost       = $0292
!CrescentMsg_DuelOffer      = $0293
!CrescentMsg_DuelVictory    = $0294
!CrescentMsg_DuelPost       = $0295
!CrescentMsg_CampLocked     = $0296
!CrescentMsg_DuelLocked     = $0297
!CrescentMsg_BoatStash      = $0298
!CrescentMsg_Settled        = $028E

; ---------------------------------------------------------
; Hook Module05_LoadFile ($028164) right after SRAM->WRAM load
; and before Sword/Shield graphics decompression so Save & Quit / Reload
; invariants always reconcile before Link enters the world.
; ---------------------------------------------------------
pushpc
assert read4($028164) == $00D2C822, "CrescentThieves: Module05_LoadFile DecompressSwordGraphics site moved"
org $028164 ; @hook module=Items name=CrescentThieves_OnFileLoad kind=jsl target=CrescentThieves_OnFileLoad expected_m=8 expected_x=8 protected_size=4
  JSL CrescentThieves_OnFileLoad
assert pc() == $028168
pullpc

; ---------------------------------------------------------
; PostB1_ResetTransientWram
; Clears the 32-byte exclusive runtime block ($7F5F62..$7F5F81).
; Safe from any M/X/DBR state.
; ---------------------------------------------------------
PostB1_ResetTransientWram:
{
  PHP : REP #$10 : SEP #$20
  PHA : PHX
  LDX.w #$001F
  LDA.b #$00
.clr
  STA.l $7F5F62, X
  DEX : BPL .clr
  PLX : PLA
  PLP
  RTL
}

; ---------------------------------------------------------
; CrescentThieves_OnFileLoad
; Invoked at $028164 from Module05_LoadFile.
; ---------------------------------------------------------
CrescentThieves_OnFileLoad:
{
  PHP : SEP #$30
  JSL PostB1_ResetTransientWram
  JSL CrescentThieves_ReconcileSaveState
  PLP
  JML $00D2C8                            ; DecompressSwordGraphics_Long (RTL)
}

; ---------------------------------------------------------
; CrescentThieves_ReconcileSaveState
; Enforces Save & Quit / Reload invariance across $7EF441..$7EF447:
; - Non-custody or settled saves are left completely untouched.
; - Active custody ($C7 + StolenActive) ensures unreturned items stay 0
;   (no duplication/leak) and seals quest if all 3 return bits are set.
; Any M/X/DBR; preserves all registers.
; ---------------------------------------------------------
CrescentThieves_ReconcileSaveState:
{
  PHP : SEP #$20 : PHA
  LDA.l CrescentCustodyGuard : CMP.b #!Crescent_GuardActive : BNE .done
  LDA.l CrescentGearFlags : AND.b #!Crescent_StolenActive : BEQ .done

  LDA.l CrescentGearFlags
  BIT.b #!Crescent_ShieldReturned : BNE .shield_ok
    LDA.b #$00 : STA.l !Crescent_SramShield
.shield_ok
  LDA.l CrescentGearFlags
  BIT.b #!Crescent_FeatherReturned : BNE .feather_ok
    LDA.b #$00 : STA.l !Crescent_SramFeather
.feather_ok
  LDA.l CrescentGearFlags
  BIT.b #!Crescent_SwordReturned : BNE .sword_ok
    LDA.b #$00
    STA.l !Crescent_SramSword
    STA.l !Crescent_SramStoryBlade
    LDA.l !Crescent_SramSwordFlags
    AND.b #(!SwordSlot_Initialized|!SwordSlot_TunicMask)
    STA.l !Crescent_SramSwordFlags
.sword_ok

  ; If all three items have return flags set, seal custody cleanly.
  LDA.l CrescentGearFlags
  AND.b #(!Crescent_ShieldReturned|!Crescent_FeatherReturned|!Crescent_SwordReturned)
  CMP.b #(!Crescent_ShieldReturned|!Crescent_FeatherReturned|!Crescent_SwordReturned)
  BNE .done
    LDA.l CrescentGearFlags
    AND.b #($FF^!Crescent_StolenActive)
    ORA.b #!Crescent_QuestComplete
    STA.l CrescentGearFlags
    LDA.b #!Crescent_GuardDone : STA.l CrescentCustodyGuard
.done
  PLA : PLP
  RTL
}

; ---------------------------------------------------------
; CrescentThieves_RefreshVisuals (internal helper)
; Refreshes Sword/Shield tiles & CGRAM buffer cleanly.
; Preserves DBR. Requires M/X=8.
; ---------------------------------------------------------
CrescentThieves_RefreshVisuals:
{
  PHP : SEP #$30
  PHX : PHY : PHB
  LDA.b #$00 : PHA : PLB
  JSL $00D2C8                            ; DecompressSwordGraphics_Long (requires M=8, X=8)
  JSL $00D308                            ; DecompressShieldGraphics_Long (requires M=8, X=8)
  JSL $1BED03                            ; Palettes_Load_Sword_Long
  if defined("HUD_DIRTY_WRAM_DEFINED")
    LDA.b #$01 : STA.l HudBufferDirty
  endif
  INC.b $16                              ; Trigger HUD refresh without touching $020B
  PLB : PLY : PLX : PLP
  RTS
}

; ---------------------------------------------------------
; CrescentThieves_CaptureAndStrip
; Stashes exact Sword/StoryBlade/SwordSlotFlags/Shield/Feather levels
; into SRAM $7EF442..$7EF446 and strips them cleanly.
; Idempotent: no-op (C=0) if already stolen or already completed.
; Exit: C=1 captured, C=0 refused/already active or settled. Preserves X/Y/DBR.
; ---------------------------------------------------------
CrescentThieves_CaptureAndStrip:
{
  PHP : REP #$10 : SEP #$20
  PHA : PHX : PHY : PHB
  LDA.b #$00 : PHA : PLB

  ; Refuse double-capture or re-robbery once complete
  LDA.l CrescentCustodyGuard
  CMP.b #!Crescent_GuardActive : BEQ .refuse
  CMP.b #!Crescent_GuardDone : BEQ .refuse
  LDA.l CrescentGearFlags
  AND.b #(!Crescent_StolenActive|!Crescent_QuestComplete)
  BNE .refuse

  ; Ensure SwordSlots has initialized story-blade slot parity before capture
  LDA.l !Crescent_SramSwordFlags
  BMI .slots_ready
    JSL SwordSlots_Sync
.slots_ready

  ; Snapshot exact values into exclusive SRAM custody block
  LDA.l !Crescent_SramSword      : STA.l CrescentStashedSword
  LDA.l !Crescent_SramStoryBlade : STA.l CrescentStashedStoryBlade
  LDA.l !Crescent_SramSwordFlags : STA.l CrescentStashedSwordFlags
  LDA.l !Crescent_SramShield     : STA.l CrescentStashedShield
  LDA.l !Crescent_SramFeather    : STA.l CrescentStashedFeather

  ; Strip live inventory cleanly (preserve !SwordSlot_Initialized + tunic bits)
  LDA.b #$00
  STA.l !Crescent_SramSword
  STA.l !Crescent_SramStoryBlade
  STA.l !Crescent_SramShield
  STA.l !Crescent_SramFeather
  LDA.l !Crescent_SramSwordFlags
  AND.b #(!SwordSlot_Initialized|!SwordSlot_TunicMask)
  STA.l !Crescent_SramSwordFlags

  ; Latch custody guard & active flag (preserve upper bits such as !Crescent_BoatStashFound)
  LDA.l CrescentGearFlags : ORA.b #!Crescent_StolenActive : STA.l CrescentGearFlags
  LDA.b #!Crescent_GuardActive  : STA.l CrescentCustodyGuard
  LDA.b #$00
  STA.l Crescent_DuelState
  STA.l Crescent_DuelHits

  JSR CrescentThieves_RefreshVisuals

  PLB : PLY : PLX : PLA : PLP
  SEC
  RTL

.refuse
  PLB : PLY : PLX : PLA : PLP
  CLC
  RTL
}

; ---------------------------------------------------------
; CrescentThieves_ReturnByTrade (Step 1: Trade -> Shield)
; Exit: C=1 restored Shield, C=0 invalid state or already returned.
; ---------------------------------------------------------
CrescentThieves_ReturnByTrade:
{
  PHP : REP #$10 : SEP #$20
  PHA : PHX : PHY : PHB
  LDA.b #$00 : PHA : PLB

  LDA.l CrescentCustodyGuard : CMP.b #!Crescent_GuardActive : BNE .refuse
  LDA.l CrescentGearFlags
  AND.b #!Crescent_StolenActive : BEQ .refuse
  LDA.l CrescentGearFlags
  AND.b #!Crescent_ShieldReturned : BNE .refuse

  LDA.l CrescentStashedShield : STA.l !Crescent_SramShield
  LDA.b #$00 : STA.l CrescentStashedShield

  LDA.l CrescentGearFlags : ORA.b #!Crescent_ShieldReturned : STA.l CrescentGearFlags
  JSR CrescentThieves_RefreshVisuals

  PLB : PLY : PLX : PLA : PLP
  SEC
  RTL

.refuse
  PLB : PLY : PLX : PLA : PLP
  CLC
  RTL
}

; ---------------------------------------------------------
; CrescentThieves_ReturnByCampGame (Step 2: Camp Game -> Roc's Feather)
; Enforces strict order: Shield MUST have been returned first.
; Exit: C=1 restored Feather, C=0 invalid order/state.
; ---------------------------------------------------------
CrescentThieves_ReturnByCampGame:
{
  PHP : REP #$10 : SEP #$20
  PHA : PHX : PHY : PHB
  LDA.b #$00 : PHA : PLB

  LDA.l CrescentCustodyGuard : CMP.b #!Crescent_GuardActive : BNE .refuse
  LDA.l CrescentGearFlags
  AND.b #!Crescent_StolenActive : BEQ .refuse
  LDA.l CrescentGearFlags
  AND.b #!Crescent_ShieldReturned : BEQ .refuse ; Order guard: Trade first
  LDA.l CrescentGearFlags
  AND.b #!Crescent_FeatherReturned : BNE .refuse

  LDA.l CrescentStashedFeather : STA.l !Crescent_SramFeather
  LDA.b #$00 : STA.l CrescentStashedFeather

  LDA.l CrescentGearFlags : ORA.b #!Crescent_FeatherReturned : STA.l CrescentGearFlags

  PLB : PLY : PLX : PLA : PLP
  SEC
  RTL

.refuse
  PLB : PLY : PLX : PLA : PLP
  CLC
  RTL
}

; ---------------------------------------------------------
; CrescentThieves_ReturnByFistDuel (Step 3: Fist-Fight Duel -> Sword)
; Enforces strict order: Shield AND Roc's Feather MUST already be returned.
; Restores exact Sword, StoryBlade, and SwordSlotFlags levels cleanly.
; Exit: C=1 restored Sword & settled custody, C=0 invalid order/state.
; ---------------------------------------------------------
CrescentThieves_ReturnByFistDuel:
{
  PHP : REP #$10 : SEP #$20
  PHA : PHX : PHY : PHB
  LDA.b #$00 : PHA : PLB

  LDA.l CrescentCustodyGuard : CMP.b #!Crescent_GuardActive : BNE .refuse
  LDA.l CrescentGearFlags
  AND.b #!Crescent_StolenActive : BEQ .refuse
  LDA.l CrescentGearFlags
  AND.b #(!Crescent_ShieldReturned|!Crescent_FeatherReturned)
  CMP.b #(!Crescent_ShieldReturned|!Crescent_FeatherReturned) : BNE .refuse
  LDA.l CrescentGearFlags
  AND.b #!Crescent_SwordReturned : BNE .refuse

  ; Restore exact sword + two-slot sword parity
  LDA.l CrescentStashedSword      : STA.l !Crescent_SramSword
  LDA.l CrescentStashedStoryBlade : STA.l !Crescent_SramStoryBlade
  LDA.l CrescentStashedSwordFlags : STA.l !Crescent_SramSwordFlags

  ; Scrub stashed sword bytes to preclude duplicate restore
  LDA.b #$00
  STA.l CrescentStashedSword
  STA.l CrescentStashedStoryBlade
  STA.l CrescentStashedSwordFlags
  STA.l Crescent_DuelState
  STA.l Crescent_DuelHits

  ; Settle custody flags permanently
  LDA.l CrescentGearFlags
  AND.b #($FF^!Crescent_StolenActive)
  ORA.b #(!Crescent_SwordReturned|!Crescent_QuestComplete)
  STA.l CrescentGearFlags
  LDA.b #!Crescent_GuardDone : STA.l CrescentCustodyGuard

  JSR CrescentThieves_RefreshVisuals

  PLB : PLY : PLX : PLA : PLP
  SEC
  RTL

.refuse
  PLB : PLY : PLX : PLA : PLP
  CLC
  RTL
}

; ---------------------------------------------------------
; Fist-Fight Duel runtime helpers (unarmed fist-punch duel for final Sword return)
; Requires active custody with Shield & Feather already returned and Sword == 0.
; ---------------------------------------------------------
CrescentThieves_StartFistDuel:
{
  PHP : SEP #$20 : PHA
  LDA.l CrescentCustodyGuard : CMP.b #!Crescent_GuardActive : BNE .refuse
  LDA.l CrescentGearFlags
  AND.b #(!Crescent_StolenActive|!Crescent_ShieldReturned|!Crescent_FeatherReturned|!Crescent_SwordReturned)
  CMP.b #(!Crescent_StolenActive|!Crescent_ShieldReturned|!Crescent_FeatherReturned)
  BNE .refuse
  LDA.l !Crescent_SramSword : BNE .refuse ; Must fight unarmed
  LDA.b #$01 : STA.l Crescent_DuelState
  LDA.b #$00 : STA.l Crescent_DuelHits
  PLA : PLP : SEC : RTL
.refuse
  PLA : PLP : CLC : RTL
}

; Records one unarmed punch hit in Fist-Fight Duel; at 3 hits completes duel
; and restores Sword cleanly via CrescentThieves_ReturnByFistDuel.
; Exit: C=1 duel finished & Sword restored, C=0 still in progress or invalid.
CrescentThieves_HitFistDuel:
{
  PHP : SEP #$20 : PHA
  LDA.l Crescent_DuelState : CMP.b #$01 : BNE .no_finish
  LDA.l !Crescent_SramSword : BNE .no_finish ; Disallow if sword bypassed
  LDA.l Crescent_DuelHits : INC : STA.l Crescent_DuelHits
  CMP.b #!Crescent_FistDuelMaxHits : BCC .no_finish
    LDA.b #$02 : STA.l Crescent_DuelState
    JSL CrescentThieves_ReturnByFistDuel
    BCC .no_finish
    PLA : PLP
    SEC
    RTL
.no_finish
  PLA : PLP
  CLC
  RTL
}

; ---------------------------------------------------------
; CrescentThieves_LyraTalkerInteract
; Hook target for Lyra crescent talker NPCs ($B3/$B4/$BB/$BC) when wired.
; In: A = talker index (0..3 Crescent thieves camp NPCs).
; Placeholder dialogue IDs used exclusively (zero invented prose).
; ---------------------------------------------------------
CrescentThieves_LyraTalkerInteract:
{
  PHP : SEP #$30 : PHB
  PHA
  LDA.b #$00 : PHA : PLB
  PLA
  ; Dispatch by talker slot (0: Ambush/Chief, 1: Trade/Shield, 2: Camp/Feather, 3: Duel/Sword)
  CMP.b #$00 : BEQ .ambush
  CMP.b #$01 : BEQ .trade
  CMP.b #$02 : BEQ .camp
  CMP.b #$03 : BEQ .duel
  BRA .done_msg

.ambush
  JSL CrescentThieves_CaptureAndStrip
  LDA.b #!CrescentMsg_Ambush&$FF : LDY.b #!CrescentMsg_Ambush>>8
  JSL $05E1A7
  BRA .exit

.trade
  JSL CrescentThieves_ReturnByTrade
  LDA.b #!CrescentMsg_TradeOffer&$FF : LDY.b #!CrescentMsg_TradeOffer>>8
  JSL $05E1A7
  BRA .exit

.camp
  JSL CrescentThieves_ReturnByCampGame
  BCS .camp_ok
    LDA.b #!CrescentMsg_CampLocked&$FF : LDY.b #!CrescentMsg_CampLocked>>8
    JSL $05E1A7
    BRA .exit
.camp_ok
  LDA.b #!CrescentMsg_CampOffer&$FF : LDY.b #!CrescentMsg_CampOffer>>8
  JSL $05E1A7
  BRA .exit

.duel
  JSL CrescentThieves_StartFistDuel
  BCS .duel_ready
    LDA.b #!CrescentMsg_DuelLocked&$FF : LDY.b #!CrescentMsg_DuelLocked>>8
    JSL $05E1A7
    BRA .exit
.duel_ready
  LDA.b #!CrescentMsg_DuelOffer&$FF : LDY.b #!CrescentMsg_DuelOffer>>8
  JSL $05E1A7
  BRA .exit

.done_msg
  LDA.b #!CrescentMsg_Settled&$FF : LDY.b #!CrescentMsg_Settled>>8
  JSL $05E1A7

.exit
  PLB : PLP
  RTL
}

; =========================================================
; Crescent Island Thieves Dialogue & Option A Boat Stash
; Placed in Bank $6E free tail ($6EDB00..$6EDFFF, strictly after
; Items/abyss_gbc_items_fx.asm $6EDAC9 and before Masks/form_abilities.asm $6EE000)
; so Core/quest_bank6b.asm ($6BA000..$6BB5FF) stays at zero net delta.
; =========================================================
pushpc
org $6EDB00 ; @manifest-org-bank=$6E

; ---------------------------------------------------------
; CrescentThieves_SelectTalkerMessage
; Selects the state-aware message ID ($028C..$0297) for Crescent talker T0..T3.
; In:  A = talker index (0..3), M=8, X=8, any DBR.
; Out: A = message ID lo, Y = message ID hi (Sprite_ShowSolicitedMessage ABI).
; Preserves X and DBR.
; ---------------------------------------------------------
CrescentThieves_SelectTalkerMessage:
{
  CMP.b #$00 : BEQ .t0
  CMP.b #$01 : BEQ .t1
  CMP.b #$02 : BEQ .t2
  CMP.b #$03 : BEQ .t3
  LDA.b #!CrescentMsg_Settled&$FF : LDY.b #!CrescentMsg_Settled>>8
  RTL

.t0
  LDA.l CrescentGearFlags
  BIT.b #!Crescent_QuestComplete : BNE .t0_respect
  BIT.b #!Crescent_StolenActive : BNE .t0_taunt
  LDA.b #!CrescentMsg_Ambush&$FF : LDY.b #!CrescentMsg_Ambush>>8
  RTL
.t0_taunt
  LDA.b #!CrescentMsg_ChiefTaunt&$FF : LDY.b #!CrescentMsg_ChiefTaunt>>8
  RTL
.t0_respect
  LDA.b #!CrescentMsg_ChiefRespect&$FF : LDY.b #!CrescentMsg_ChiefRespect>>8
  RTL

.t1
  LDA.l CrescentGearFlags
  BIT.b #!Crescent_StolenActive : BEQ .t1_post
  BIT.b #!Crescent_ShieldReturned : BNE .t1_post
  LDA.b #!CrescentMsg_TradeOffer&$FF : LDY.b #!CrescentMsg_TradeOffer>>8
  RTL
.t1_post
  LDA.b #!CrescentMsg_TradePost&$FF : LDY.b #!CrescentMsg_TradePost>>8
  RTL

.t2
  LDA.l CrescentGearFlags
  BIT.b #(!Crescent_FeatherReturned|!Crescent_QuestComplete) : BNE .t2_post
  AND.b #(!Crescent_StolenActive|!Crescent_ShieldReturned)
  CMP.b #(!Crescent_StolenActive|!Crescent_ShieldReturned) : BNE .t2_locked
  LDA.b #!CrescentMsg_CampOffer&$FF : LDY.b #!CrescentMsg_CampOffer>>8
  RTL
.t2_locked
  LDA.b #!CrescentMsg_CampLocked&$FF : LDY.b #!CrescentMsg_CampLocked>>8
  RTL
.t2_post
  LDA.b #!CrescentMsg_CampPost&$FF : LDY.b #!CrescentMsg_CampPost>>8
  RTL

.t3
  LDA.l CrescentGearFlags
  BIT.b #(!Crescent_SwordReturned|!Crescent_QuestComplete) : BNE .t3_post
  AND.b #(!Crescent_StolenActive|!Crescent_ShieldReturned|!Crescent_FeatherReturned)
  CMP.b #(!Crescent_StolenActive|!Crescent_ShieldReturned|!Crescent_FeatherReturned) : BNE .t3_locked
  LDA.b #!CrescentMsg_DuelOffer&$FF : LDY.b #!CrescentMsg_DuelOffer>>8
  RTL
.t3_locked
  LDA.b #!CrescentMsg_DuelLocked&$FF : LDY.b #!CrescentMsg_DuelLocked>>8
  RTL
.t3_post
  LDA.b #!CrescentMsg_DuelPost&$FF : LDY.b #!CrescentMsg_DuelPost>>8
  RTL
}

; ---------------------------------------------------------
; CrescentThieves_CheckBoatStash (Option A: Overturned Rowboat $65 crawlway)
; Called from MinishWarp_Tick when $10 == $09, $8A == $B3, $02B2 == $05.
; Tile16 (16,40) on parent $B3 ($0600,$0C00) => X=$0700..$070F, Y=$0E80..$0E8F.
; Foot probe matches MinishWarp_CheckAndTrigger: X = $22+8, Y = $20+16.
; One-time reward: +50 Rupees (capped at 999), full heart refill, chime $1B,
; and message $0298. Preserves A/X/Y/DBR/P.
; ---------------------------------------------------------
CrescentThieves_CheckBoatStash:
{
  PHP : SEP #$30
  PHA : PHX : PHY : PHB
  LDA.b #$00 : PHA : PLB

  LDA.l CrescentGearFlags : BIT.b #!Crescent_BoatStashFound : BNE .done

  REP #$20
  LDA.b $22 : CLC : ADC.w #$0008
  CMP.w #$0700 : BCC .done_m16
  CMP.w #$0710 : BCS .done_m16
  LDA.b $20 : CLC : ADC.w #$0010
  CMP.w #$0E80 : BCC .done_m16
  CMP.w #$0E90 : BCS .done_m16

  ; Award 50 Rupees (capped at 999)
  LDA.l $7EF360 : CLC : ADC.w #$0032
  CMP.w #$03E7 : BCC .rupees_ok
    LDA.w #$03E7
.rupees_ok
  STA.l $7EF360
  SEP #$20

  ; Full heart refill + secret chime + persistent flag
  LDA.l $7EF36C : STA.l $7EF372
  LDA.l CrescentGearFlags : ORA.b #!Crescent_BoatStashFound : STA.l CrescentGearFlags
  LDA.b #$1B : STA.l $7E012F

  ; Display boat stash message ($0298)
  LDA.b #!CrescentMsg_BoatStash&$FF
  LDY.b #!CrescentMsg_BoatStash>>8
  JSL $05E219 ; Sprite_ShowMessageUnconditional
  BRA .done

.done_m16
  SEP #$20
.done
  PLB : PLY : PLX : PLA
  PLP
  RTL
}

; ---------------------------------------------------------
; CrescentThieves_InstallMessagePointers
; Installs 24-bit pointers for $028C..$0298 into $7F71C0+(id*3) from Bank $6B.
; Called from MinishTutorialPointers ($0ED447) with M=16, X=16. Preserves all.
; ---------------------------------------------------------
CrescentThieves_InstallMessagePointers:
{
  PHP : REP #$30
  PHA : PHX : PHY : PHB
  PHK : PLB
  LDX.w #$0000
  LDY.w #$0000
.loop
  LDA.w CrescentMsgPtrs_Lo, Y
  STA.l $7F71C0+($28C*3), X
  SEP #$20
  LDA.b #CrescentMsgData_28C>>16
  STA.l $7F71C2+($28C*3), X
  REP #$20
  INX #3
  INY #2
  CPY.w #(13*2)
  BCC .loop
  PLB : PLY : PLX : PLA
  PLP
  RTL
}

CrescentMsgPtrs_Lo:
  dw CrescentMsgData_28C, CrescentMsgData_28D, CrescentMsgData_28E
  dw CrescentMsgData_28F, CrescentMsgData_290, CrescentMsgData_291
  dw CrescentMsgData_292, CrescentMsgData_293, CrescentMsgData_294
  dw CrescentMsgData_295, CrescentMsgData_296, CrescentMsgData_297
  dw CrescentMsgData_298

; Encoded via `z3ed message-encode` + $7F terminator (approved 2026-12-07).
; $28C: [S:02]Easy, mainlander![2]Nice blade. Nice[3]shield. Feather too![K][V]Our camp, our rules.[V]Want them back? Deal[V]with my crew first!
CrescentMsgData_28C:
  db $7A, $02, $04, $1A, $2C, $32, $42, $59, $26, $1A, $22, $27, $25, $1A, $27, $1D
  db $1E, $2B, $3E, $75, $0D, $22, $1C, $1E, $59, $1B, $25, $1A, $1D, $1E, $41, $59
  db $0D, $22, $1C, $1E, $76, $2C, $21, $22, $1E, $25, $1D, $41, $59, $05, $1E, $1A
  db $2D, $21, $1E, $2B, $59, $2D, $28, $28, $3E, $7E, $73, $0E, $2E, $2B, $59, $1C
  db $1A, $26, $29, $42, $59, $28, $2E, $2B, $59, $2B, $2E, $25, $1E, $2C, $41, $73
  db $16, $1A, $27, $2D, $59, $2D, $21, $1E, $26, $59, $1B, $1A, $1C, $24, $3F, $59
  db $03, $1E, $1A, $25, $73, $30, $22, $2D, $21, $59, $26, $32, $59, $1C, $2B, $1E
  db $30, $59, $1F, $22, $2B, $2C, $2D, $3E, $7F
; $28D: [S:02]Empty hands suit you![2]Check by the fire if[3]you want your gear.
CrescentMsgData_28D:
  db $7A, $02, $04, $26, $29, $2D, $32, $59, $21, $1A, $27, $1D, $2C, $59, $2C, $2E
  db $22, $2D, $59, $32, $28, $2E, $3E, $75, $02, $21, $1E, $1C, $24, $59, $1B, $32
  db $59, $2D, $21, $1E, $59, $1F, $22, $2B, $1E, $59, $22, $1F, $76, $32, $28, $2E
  db $59, $30, $1A, $27, $2D, $59, $32, $28, $2E, $2B, $59, $20, $1E, $1A, $2B, $41
  db $7F
; $28E: [S:02]Won it all back with[2]bare fists? Not bad.[3]Try the north cave!
CrescentMsgData_28E:
  db $7A, $02, $16, $28, $27, $59, $22, $2D, $59, $1A, $25, $25, $59, $1B, $1A, $1C
  db $24, $59, $30, $22, $2D, $21, $75, $1B, $1A, $2B, $1E, $59, $1F, $22, $2C, $2D
  db $2C, $3F, $59, $0D, $28, $2D, $59, $1B, $1A, $1D, $41, $76, $13, $2B, $32, $59
  db $2D, $21, $1E, $59, $27, $28, $2B, $2D, $21, $59, $1C, $1A, $2F, $1E, $3E, $7F
; $28F: [S:02]That shield's heavy[2]for a thief. Take it[3]and call us even!
CrescentMsgData_28F:
  db $7A, $02, $13, $21, $1A, $2D, $59, $2C, $21, $22, $1E, $25, $1D, $51, $2C, $59
  db $21, $1E, $1A, $2F, $32, $75, $1F, $28, $2B, $59, $1A, $59, $2D, $21, $22, $1E
  db $1F, $41, $59, $13, $1A, $24, $1E, $59, $22, $2D, $76, $1A, $27, $1D, $59, $1C
  db $1A, $25, $25, $59, $2E, $2C, $59, $1E, $2F, $1E, $27, $3E, $7F
; $290: [S:02]Fair trade, pal. Try[2]the trickster east[3]of camp next!
CrescentMsgData_290:
  db $7A, $02, $05, $1A, $22, $2B, $59, $2D, $2B, $1A, $1D, $1E, $42, $59, $29, $1A
  db $25, $41, $59, $13, $2B, $32, $75, $2D, $21, $1E, $59, $2D, $2B, $22, $1C, $24
  db $2C, $2D, $1E, $2B, $59, $1E, $1A, $2C, $2D, $76, $28, $1F, $59, $1C, $1A, $26
  db $29, $59, $27, $1E, $31, $2D, $3E, $7F
; $291: [S:02]Quick hands! You[2]beat my camp game.[3]Here's your Feather!
CrescentMsgData_291:
  db $7A, $02, $10, $2E, $22, $1C, $24, $59, $21, $1A, $27, $1D, $2C, $3E, $59, $18
  db $28, $2E, $75, $1B, $1E, $1A, $2D, $59, $26, $32, $59, $1C, $1A, $26, $29, $59
  db $20, $1A, $26, $1E, $41, $76, $07, $1E, $2B, $1E, $51, $2C, $59, $32, $28, $2E
  db $2B, $59, $05, $1E, $1A, $2D, $21, $1E, $2B, $3E, $7F
; $292: [S:02]Feather's yours. Our[2]brawler up north[3]still has your blade!
CrescentMsgData_292:
  db $7A, $02, $05, $1E, $1A, $2D, $21, $1E, $2B, $51, $2C, $59, $32, $28, $2E, $2B
  db $2C, $41, $59, $0E, $2E, $2B, $75, $1B, $2B, $1A, $30, $25, $1E, $2B, $59, $2E
  db $29, $59, $27, $28, $2B, $2D, $21, $76, $2C, $2D, $22, $25, $25, $59, $21, $1A
  db $2C, $59, $32, $28, $2E, $2B, $59, $1B, $25, $1A, $1D, $1E, $3E, $7F
; $293: [S:02]Want your sword back?[2]No blades! Land three[3]punches on me first!
CrescentMsgData_293:
  db $7A, $02, $16, $1A, $27, $2D, $59, $32, $28, $2E, $2B, $59, $2C, $30, $28, $2B
  db $1D, $59, $1B, $1A, $1C, $24, $3F, $75, $0D, $28, $59, $1B, $25, $1A, $1D, $1E
  db $2C, $3E, $59, $0B, $1A, $27, $1D, $59, $2D, $21, $2B, $1E, $1E, $76, $29, $2E
  db $27, $1C, $21, $1E, $2C, $59, $28, $27, $59, $26, $1E, $59, $1F, $22, $2B, $2C
  db $2D, $3E, $7F
; $294: [S:02]Oof! Three good hits![2]You earned this back.[3]Take your sword, kid!
CrescentMsgData_294:
  db $7A, $02, $0E, $28, $1F, $3E, $59, $13, $21, $2B, $1E, $1E, $59, $20, $28, $28
  db $1D, $59, $21, $22, $2D, $2C, $3E, $75, $18, $28, $2E, $59, $1E, $1A, $2B, $27
  db $1E, $1D, $59, $2D, $21, $22, $2C, $59, $1B, $1A, $1C, $24, $41, $76, $13, $1A
  db $24, $1E, $59, $32, $28, $2E, $2B, $59, $2C, $30, $28, $2B, $1D, $42, $59, $24
  db $22, $1D, $3E, $7F
; $295: [S:02]My jaw still aches.[2]You're tougher than[3]Kydrog's whole crew!
CrescentMsgData_295:
  db $7A, $02, $0C, $32, $59, $23, $1A, $30, $59, $2C, $2D, $22, $25, $25, $59, $1A
  db $1C, $21, $1E, $2C, $41, $75, $18, $28, $2E, $51, $2B, $1E, $59, $2D, $28, $2E
  db $20, $21, $1E, $2B, $59, $2D, $21, $1A, $27, $76, $0A, $32, $1D, $2B, $28, $20
  db $51, $2C, $59, $30, $21, $28, $25, $1E, $59, $1C, $2B, $1E, $30, $3E, $7F
; $296: [S:02]Not so fast! Trade[2]for your shield by[3]the fire first.
CrescentMsgData_296:
  db $7A, $02, $0D, $28, $2D, $59, $2C, $28, $59, $1F, $1A, $2C, $2D, $3E, $59, $13
  db $2B, $1A, $1D, $1E, $75, $1F, $28, $2B, $59, $32, $28, $2E, $2B, $59, $2C, $21
  db $22, $1E, $25, $1D, $59, $1B, $32, $76, $2D, $21, $1E, $59, $1F, $22, $2B, $1E
  db $59, $1F, $22, $2B, $2C, $2D, $41, $7F
; $297: [S:02]Too early, kid. Win[2]your shield and[3]Feather back first!
CrescentMsgData_297:
  db $7A, $02, $13, $28, $28, $59, $1E, $1A, $2B, $25, $32, $42, $59, $24, $22, $1D
  db $41, $59, $16, $22, $27, $75, $32, $28, $2E, $2B, $59, $2C, $21, $22, $1E, $25
  db $1D, $59, $1A, $27, $1D, $76, $05, $1E, $1A, $2D, $21, $1E, $2B, $59, $1B, $1A
  db $1C, $24, $59, $1F, $22, $2B, $2C, $2D, $3E, $7F
; $298: [S:02]You found a thief's[2]hidden hull stash![3]Fifty Rupees inside!
CrescentMsgData_298:
  db $7A, $02, $18, $28, $2E, $59, $1F, $28, $2E, $27, $1D, $59, $1A, $59, $2D, $21
  db $22, $1E, $1F, $51, $2C, $75, $21, $22, $1D, $1D, $1E, $27, $59, $21, $2E, $25
  db $25, $59, $2C, $2D, $1A, $2C, $21, $3E, $76, $05, $22, $1F, $2D, $32, $59, $11
  db $2E, $29, $1E, $1E, $2C, $59, $22, $27, $2C, $22, $1D, $1E, $3E, $7F

assert pc() <= $6EE000, "CrescentThieves Bank $6E dialogue slice crossed $6EE000"
pullpc

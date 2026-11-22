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

; Placeholder message IDs (existing harmless vanilla/stub IDs; zero invented canon prose)
!CrescentMsg_Ambush         = $0165
!CrescentMsg_TradeOffer     = $0165
!CrescentMsg_CampOffer      = $0165
!CrescentMsg_CampLocked     = $0165
!CrescentMsg_DuelOffer      = $0165
!CrescentMsg_DuelLocked     = $0165
!CrescentMsg_Settled        = $0165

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

  ; Latch custody guard & active flag
  LDA.b #!Crescent_StolenActive : STA.l CrescentGearFlags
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

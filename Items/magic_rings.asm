; =========================================================
; Magic Rings

; ..pa hlbs  (bit order used by the ring menu: RingMenu_Controls .rings,
;             Menu_DrawMagicRingsInBox, Menu_RingNames)
;   p - power      $20  ring ID 2
;   a - armor      $10  ring ID 3
;   h - heart      $08  ring ID 4
;   l - light      $04  ring ID 5
;   b - blast      $02  ring ID 6
;   s - steadfast  $01  ring ID 7
; (Before 2026-09-25 this comment said ..pa slbh; the menu names bit $08
;  HEART and bit $01 STEADFAST.)
;
; FOUNDRINGS   - rings found, not yet appraised (Eon Zora, Error NPC)
; MAGICRINGS   - rings appraised and owned (Vasu ORs FOUNDRINGS in)
; RingSlot1-3  - equipped ring IDs (0 = empty, 2-7 = ring menu index + 2).
;                Only RingSlot1 is worn.
;
; Save bytes: see RingSaveBlock in Core/sram.asm.
FOUNDRINGS     = RingSaveBlock+0   ; $7EF3A1
MAGICRINGS     = RingSaveBlock+1   ; $7EF3A2

RingSlot1      = RingSaveBlock+2   ; $7EF3A3
RingSlot2      = RingSaveBlock+3   ; $7EF3A4
RingSlot3      = RingSaveBlock+4   ; $7EF3A5
; RingSaveBlock+5 ($7EF3A6) was RingSlotsNum (never read or written); it is
; PortalRodOwned now (Core/sram.asm).

DamageSubclassValue = $0DB8F1

; Ring IDs stored in RingSlot1-3: ring menu cursor index + 2
; (RingMenu_Controls in Menu/menu.asm; names in Menu_RingNames).
!RingID_Power     = $02
!RingID_Armor     = $03
!RingID_Heart     = $04
!RingID_Light     = $05
!RingID_Blast     = $06
!RingID_Steadfast = $07

; In: A = ring ID, 8-bit A. Out: C set = the ring is in any equipped slot
; (the ring is RingSlot1, the only worn ring).
; Keeps A, X, Y. Called with JSR from the checks below (same bank).
MagicRing_IsEquipped:
{
  CMP.l RingSlot1 : BEQ .equipped
    CLC
    RTS
  .equipped
  SEC
  RTS
}

; Ring grant (Eon Zora message $1AE, Error/Vasu path message $121). Marks one
; ring as found (FOUNDRINGS), picked at random among the rings that are neither
; found nor owned (MAGICRINGS). Grants nothing while a found ring still waits
; for Vasu's appraisal (one ring per appraisal, as Vasu's price is per ring),
; or when every ring is found or owned. Replaces GetRandomInt AND #$06 STA
; FOUNDRINGS, which could only give Blast ($02) and/or Light ($04), or none,
; and overwrote a ring that was not appraised yet.
; Callers: Sprites/NPCs/eon_zora.asm, Sprites/NPCs/vasu.asm (Error_Idle).
; In: 8-bit A/X/Y. Out: C set = a ring was granted. Keeps X, Y.
MagicRing_GrantUnfound:
{
  PHX : PHY
  ; A found ring still waits for appraisal: grant nothing.
  LDA.l MAGICRINGS : EOR.b #$FF : AND.l FOUNDRINGS : AND.b #$3F : BNE .none
if defined("EQUIP_EXTRA_SRAM_DEFINED")
  LDA.l MAGICRINGS_EX : EOR.b #$FF : AND.l FOUNDRINGS_EX : AND.b #!RingEx_AllMask : BNE .none
endif
  ; Candidates: neither found nor owned.
  LDA.l FOUNDRINGS : ORA.l MAGICRINGS : EOR.b #$FF : AND.b #$3F : BEQ .try_ex
  PHA                                    ; $01,S = candidate bits
  LDX.b #$00                             ; X = number of candidates
  .count
    LSR A : BCC .count_next
      INX
    .count_next
  CMP.b #$00 : BNE .count
  PHX                                    ; $01,S = count, $02,S = candidates
  JSL GetRandomInt
  .mod
    CMP $01,S : BCC .have_index
    SBC $01,S
    BRA .mod
  .have_index
  TAY                                    ; Y = pick (0 to count-1)
  PLX                                    ; drop the count
  LDX.b #$01                             ; X = ring bit
  .scan
    TXA : AND $01,S : BEQ .scan_next
      DEY : BMI .grant
    .scan_next
    TXA : ASL A : TAX
    BRA .scan
  .grant
  PLA                                    ; drop the candidates
  TXA : ORA.l FOUNDRINGS : STA.l FOUNDRINGS
  PLY : PLX
  SEC
  RTL

  .try_ex
if defined("EXTRA_MASKS_DEFINED")
  JSL ExtraRings_GrantUnfoundEx|$800000
  PLY : PLX
  RTL
endif
  .none
  PLY : PLX
  CLC
  RTL
}

; Archery mini game ring prize (sprite $65 ArcheryGame, room $0111).
; A game is 5 shots for 20 rupees. $0B88 is the hit streak: the host zeroes
; it when it takes the money, a wall or a non-target hit zeroes it, and the
; host deletes arrows fired without credits, so $0B88 = 5 means all 5 shots
; of this game hit a target. The vanilla prize index (Y) cannot stand in for
; the streak: ArcheryGame_Octo forces it to 6 once one target has 5 hits.
; The ring is given once: the ring bit in FOUNDRINGS or MAGICRINGS is the
; record. It arrives as a found ring; Vasu's appraisal makes it owned.
!ArcheryRing_Streak   = $05   ; hits in a row needed (1 to 5)
!ArcheryRing_PrizeBit = $20   ; DECIDED reward (decisions.org 2026-11-16): Power Ring (..pa hlbs)
!ArcheryRing_SFX3     = $0F   ; SFX3.0F item fanfare, played with the grant

ArcheryGame_PrizesM1 = $0583CE ; vanilla ArcheryGame_Prizes-1 (rupees by Y)

pushpc
; ArcheryGame_Octo payout. Replaces 6 bytes:
;   LDA.b #$00 : XBA : LDA.w ArcheryGame_Prizes-1, Y
org $058436 ; @hook module=Items name=ArcheryGame_RingPrize kind=jsl target=ArcheryGame_RingPrize
  assert read4($058436) == $B9EB00A9 && read2($05843A) == $83CE, "Expected vanilla ArcheryGame_Octo payout load at $058436"
  JSL ArcheryGame_RingPrize
  NOP : NOP
pullpc

; In: M=8, X=8, DB=$05, X = target sprite slot, Y = prize index (1-9).
; Out: B = 0, A = rupee prize for Y, as the replaced code. Keeps X, Y.
ArcheryGame_RingPrize:
{
  LDA.w $0B88 : CMP.b #!ArcheryRing_Streak : BCC .rupees
  LDA.l FOUNDRINGS : ORA.l MAGICRINGS
  AND.b #!ArcheryRing_PrizeBit : BNE .rupees
    LDA.l FOUNDRINGS : ORA.b #!ArcheryRing_PrizeBit : STA.l FOUNDRINGS
    LDA.b #!ArcheryRing_SFX3 : STA.w $012F
    JSL ArcheryRing_ShowWinMsg
  .rupees
  LDA.b #$00 : XBA
  LDA.w ArcheryGame_PrizesM1, Y
  RTL
}

pushpc
; Sprite_ApplyCalculatedDamage
org $06EDC0 ; @hook module=Items
JSL MagicRing_CheckForPower
pullpc

; Power     - Attack Up: sword damage classes 1-5 deal +$10 (clamped <= $E8).
;             "Defense Down" is not implemented.
; Replaces LDA.l DamageSubclassValue, X (M=8, X=8). Out: A = damage.
MagicRing_CheckForPower:
{
  LDA.b #!RingID_Power : JSR MagicRing_IsEquipped : BCC .vanilla
  LDA.w $0CF2 : CMP.b #$06 : BCS .vanilla
                CMP.b #$01 : BCC .vanilla
  LDA.l DamageSubclassValue, X
  ; Keep immunity ($00) and the special codes ($E9-$FF) unchanged.
  CMP.b #$01 : BCC .done
  CMP.b #$E9 : BCS .done
    CLC : ADC.b #$10
    CMP.b #$E9 : BCC .boosted
      LDA.b #$E8
  .boosted
if defined("EXTRA_MASKS_DEFINED")
    JSL Ring_OnPowerStrike_Long|$800000
endif
  .done
if defined("EXTRA_MASKS_DEFINED")
  JSL ExtraMasks_FierceDeityMeleeBoost|$800000
endif
  RTL

  .vanilla
  LDA.l DamageSubclassValue, X
if defined("EXTRA_MASKS_DEFINED")
  JSL ExtraMasks_FierceDeityMeleeBoost|$800000
endif
  RTL
}

pushpc
; Sprite_AttemptDamageToLinkPlusRecoil
org $06F400 ; @hook module=Items
  JSL MagicRing_CheckForArmor
  ; The hook replaces LDA.w $F427,Y : STA.w $0373 (6 bytes). Without these
  ; NOPs the last 2 bytes ($73 $03) run as ADC ($03,S),Y after the RTL.
  NOP #2
pullpc

; $0373 - Damage queue for Link
Sprite_BumpDamageGroups = $06F427

; Armor     - Defense Up: contact damage to Link (Sprite_AttemptDamageToLink-
;             PlusRecoil) is halved. "Attack Down" is not implemented.
MagicRing_CheckForArmor:
{
  LDA.w Sprite_BumpDamageGroups, Y : STA.w $0373
  LDA.b #!RingID_Armor : JSR MagicRing_IsEquipped : BCC .done
    LDA.w $0373 : BEQ .done
      LSR : STA.w $0373
if defined("EXTRA_MASKS_DEFINED")
      JSL Ring_OnArmorParry_Long|$800000
endif
  .done
if !DISABLE_MASKS == 0
  JSL GaroMask_ParryContact
endif
  RTL
}


; =========================================================
; Steadfast - Less knockback

MagicRing_CheckForSteadfast:
{
  ; Steadfast reduces knockback only. Feather jumps and ledge hops also run
  ; Link_HandleRecoiling with $4D = 2; keep their speed.
  LDA.b $4D : CMP.b #$02 : BEQ .done
  LDA.b #!RingID_Steadfast : JSR MagicRing_IsEquipped : BCC .done
    LDA.b LinkRecoilX : ORA.b LinkRecoilY : BEQ .done
      STZ.b LinkRecoilX
      STZ.b LinkRecoilY
if defined("EXTRA_MASKS_DEFINED")
      JSL Ring_OnSteadfastBrace_Long|$800000
endif
  .done
  STZ.b $67                 ; replaced vanilla code ($07E1BE)
  LDY.b #$08                ; replaced vanilla code ($07E1C0)
  RTL
}

pushpc
org $07E1BE ; @hook module=Items
  JSL MagicRing_CheckForSteadfast
pullpc

; =========================================================
; Light     - Sword beam at -2 hearts

; In: A = MaxHP - 4 (vanilla). Out: C from CMP CurrentHealth (C set = no beam).
MagicRing_CheckForLight:
{
  PHA
if defined("EXTRA_MASKS_DEFINED")
  JSL ExtraMasks_TryFireHelixBeam|$800000
  BCC .no_helix
    PLA
    SEC
    RTL
.no_helix
endif
  LDA.b #!RingID_Light : JSR MagicRing_IsEquipped
  PLA                       ; keeps C
  BCC .compare
    CMP.l $7EF36D
    PHP                     ; 1,S bit 0 = 1 iff CurrentHP <= MaxHP - 4
    SEC : SBC.b #$10 : BCS .light_cmp
      LDA.b #$00            ; MaxHP < 20: do not wrap
  .light_cmp
    CMP.l $7EF36D
    BCS .light_no_beam
if defined("EXTRA_MASKS_DEFINED")
    PLA : BIT.b #$01 : BEQ .light_beam_ok
    LDA.l $7EF359 : CMP.b #$02 : BCC .light_beam_ok
      JSL Ring_OnLightBeam_Long|$800000
  .light_beam_ok
else
    PLA
endif
    CLC
    RTL
  .light_no_beam
    PLA
    SEC
    RTL
  .compare
  CMP.l $7EF36D
  RTL
}

pushpc
org $079C77 ; @hook module=Items
  JSL MagicRing_CheckForLight
pullpc

; =========================================================
; Blast     - Bomb Damage up

; In: X = ancilla ID (8-bit). Bomb/Bombchu ($07) uses damage class $0D instead of $08.
MagicRing_CheckForBlast:
{
  CPX.b #$07 : BNE .vanilla
    LDA.b #!RingID_Blast : JSR MagicRing_IsEquipped : BCC .vanilla
if defined("EXTRA_MASKS_DEFINED")
      JSL Ring_OnBlastHit_Long|$800000
endif
      LDA.b #$0D
      RTL
  .vanilla
  LDA.l AncillaDamageClasses, X
  RTL
}

AncillaDamageClasses = $06EC7E

pushpc
org $06ECBF ; @hook module=Items
  JSL MagicRing_CheckForBlast
pullpc

; =========================================================
; Heart     - Slowly regenerate hearts

; Heart & Mana regen run inside ExtraMasks_FrameTick across all active Link states
; when EXTRA_MASKS_DEFINED is active (no double-ticking at $07810C).
MagicRings_CheckForHeart:
{
if defined("EXTRA_MASKS_DEFINED")
  LDA.b $F5                 ; replaced vanilla code ($07810C)
  AND.b #$80
  RTL
else
  LDA.b #!RingID_Heart : JSR MagicRing_IsEquipped : BCC .done
  LDA.l CURHP : BEQ .done
  CMP.l MAXHP : BCS .done
  LDA.l FrameCounter : AND.b #$3F : BNE .done
    LDA.l CURHP : INC A : STA.l CURHP
  .done
  LDA.b $F5                 ; replaced vanilla code ($07810C)
  AND.b #$80
  RTL
endif
}

pushpc
org $07810C ; @hook module=Items
  JSL MagicRings_CheckForHeart
pullpc

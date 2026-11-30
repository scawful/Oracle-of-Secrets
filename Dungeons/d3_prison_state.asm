; D3 capture transactions. Diagnostic-only until the cell, actors and continue
; contract are authored. No helper chooses an entrance or rewrites room data.
; Dungeon code is included before Core/sprite_macros.asm, so use SEP #$20.
; Caller: native mode, DP=0. All helpers preserve X/Y, DB and M/X; A is scratch.
; Capture/Reclaim/CompleteEscape return C=1 only when a transaction committed.
; The receipt hook only arms the later hall ambush and retains Farore's callout.

if !ENABLE_D3_PRISON_SEQUENCE == 1

; Ancilla22_ItemReceipt .check_if_hp, native M8/X8, X=item ancilla slot.
; Chest receipts bypass .not_in_water; this common completion runs after text.
; @source usdasm/bank_08.asm:$08C43B-$08C440
Oracle_PrisonSequence_PostMeadowBlade:
{
  PHP
  SEP #$20
  JSR D3Prison_InDungeon : BCC .done
  LDA.l $7E0C5E, X : CMP.b #$01 : BNE .done ; exact sword receipt
  LDA.l Sword : CMP.b #$02 : BNE .done
  JSR D3Prison_TryArmPendingAmbush
  .done
  PLP
  STZ.w $02E9
  LDA.w $0C5E, X ; replay native A/N/Z after restoring the caller status (DB=$08)
  RTL
}

; Shared room-$56 ambush-pending latch (internal M8 helper, caller checked
; D3Prison_InDungeon). Preserves X/Y/DB; returns C=1 if AmbushPending was armed.
D3Prison_TryArmPendingAmbush:
{
  LDA.l $7E00A0 : CMP.b #$56 : BNE .no
  LDA.l CastleAmbushFlags
  AND.b #!CastleAmbush_HasBeenCaptured|!CastleAmbush_HasEscaped|!CastleAmbush_BladeReclaimed|!CastleAmbush_AmbushPending
  BNE .no
  LDA.l CastleAmbushFlags : ORA.b #!CastleAmbush_AmbushPending
  STA.l CastleAmbushFlags
  SEC
  RTS
  .no
  CLC
  RTS
}

; Direct pickup entry point for a room-$56 blade actor alongside
; Ancilla22_ItemReceipt. Unused while the blade is the $56 big chest. Grants Meadow Blade (Sword=$02, preserving
; higher story swords) and arms !CastleAmbush_AmbushPending cleanly.
; Native mode, DP=0; preserves X/Y, DB and M/X. Returns C=1 when armed.
D3Prison_PickupMeadowBlade:
{
  PHP
  SEP #$20
  JSR D3Prison_InPlayerControl : BCC .no
  LDA.l Sword : CMP.b #$05 : BCS .no ; includes smith-held $FF
  JSR D3Prison_TryArmPendingAmbush : BCC .no
  LDA.l SwordStoryBlade : CMP.b #$02 : BCS .story_ok
    LDA.b #$02 : STA.l SwordStoryBlade
  .story_ok
  LDA.l SwordSlotFlags : BIT.b #!SwordSlot_HeavyEquipped : BEQ .equip_story
    AND.b #!SwordSlot_HeavyEquipped^$FF : STA.l SwordSlotFlags
    LDA.l SwordStoryBlade : STA.l Sword
    BRA .ok
  .equip_story
  LDA.l Sword : CMP.b #$02 : BCS .ok
    LDA.l SwordStoryBlade : STA.l Sword
  .ok
  PLP
  SEC
  RTL
  .no
  PLP
  CLC
  RTL
}

; The hall scene calls this only after its arrest staging is ready. This leaf
; commits ownership atomically; the scene must then use its validated cell load.
; Repeated contact cannot overwrite the stored blade with Sword=0.
D3Prison_Capture:
{
  PHP
  SEP #$20
  JSR D3Prison_InPlayerControl : BCC .no
  LDA.l $7E00A0 : CMP.b #$56 : BNE .no
  LDA.l CastleAmbushFlags : AND.b #$0F
  CMP.b #!CastleAmbush_AmbushPending : BNE .no
  LDA.l Sword : BEQ .no : CMP.b #$05 : BCS .no
  LDA.l CastleAmbushFlags : AND.b #$80 : PHA ; unrelated bit retained
  LDA.l Sword : ASL #4
  ORA.b #!CastleAmbush_HasBeenCaptured
  ORA $01, S
  STA.l CastleAmbushFlags
  PLA
  LDA.b #$00 : STA.l Sword
  PLP
  SEC
  RTL
  .no
  PLP
  CLC
  RTL
}

; Called by the room-$54 blade-table actor after interaction is accepted.
; No ordinary item receipt: that would repeat Farore's first-chest telepathy.
; The actor owns the silent pose/HUD refresh. Never downgrade a later sword.
D3Prison_Reclaim:
{
  PHP
  SEP #$20
  JSR D3Prison_InPlayerControl : BCC .no
  LDA.l $7E00A0 : CMP.b #$54 : BNE .no
  LDA.l CastleAmbushFlags : AND.b #$0F
  CMP.b #!CastleAmbush_HasBeenCaptured : BNE .no
  LDA.l CastleAmbushFlags : AND.b #!CastleAmbush_SwordMask
  LSR #4
  BEQ .no
  CMP.b #$05 : BCS .no
  PHA
  LDA.l Sword : CMP.b #$05 : BCS .bad_sword ; includes smith-held $FF
  CMP $01, S : BCS .keep_better_sword
  PLA : STA.l Sword
  BRA .commit
  .keep_better_sword
  PLA
  .commit
  LDA.l CastleAmbushFlags : ORA.b #!CastleAmbush_BladeReclaimed
  STA.l CastleAmbushFlags
  PLP
  SEC
  RTL
  .bad_sword
  PLA
  .no
  PLP
  CLC
  RTL
}

; Only the outward room-$55 exit calls this after selecting Module08, while
; the old room/dungeon context still exists. Merely entering room55, changing
; rooms or running a Minish tag cannot complete the escape.
D3Prison_CompleteEscape:
{
  PHP
  SEP #$20
  JSR D3Prison_InDungeon : BCC .no
  LDA.l $7E0010 : CMP.b #$08 : BNE .no
  LDA.l $7E00A0 : CMP.b #$55 : BNE .no
  LDA.l CastleAmbushFlags : AND.b #$0F
  CMP.b #!CastleAmbush_HasBeenCaptured|!CastleAmbush_BladeReclaimed
  BNE .no
  LDA.l CastleAmbushFlags : AND.b #!CastleAmbush_SwordMask
  LSR #4
  BEQ .no
  CMP.b #$05 : BCS .no
  PHA
  LDA.l Sword : CMP.b #$05 : BCS .bad_sword
  CMP $01, S : BCC .bad_sword
  PLA
  LDA.l CastleAmbushFlags : ORA.b #!CastleAmbush_HasEscaped
  STA.l CastleAmbushFlags
  PLP
  SEC
  RTL
  .bad_sword
  PLA
  .no
  PLP
  CLC
  RTL
}

D3Prison_InPlayerControl:
{
  LDA.l $7E0010 : CMP.b #$07 : BNE .no
  LDA.l $7E0011 : BNE .no
  JSR D3Prison_InDungeon
  RTS
  .no
  CLC
  RTS
}

D3Prison_InDungeon:
{
  LDA.l $7E001B : CMP.b #$01 : BNE .no
  LDA.l $7E040C : CMP.b #$10 : BNE .no ; actual Kalyxo Castle slot
  LDA.l $7E00A1 : BNE .no              ; full room ID, not low-byte alias
  SEC
  RTS
  .no
  CLC
  RTS
}

pushpc
assert read4($08C43B) == $BD02E99C && read2($08C43F) == $0C5E, "D3 receipt completion preimage changed"
org $08C43B ; @hook module=Dungeons name=Oracle_PrisonSequence_PostMeadowBlade kind=jsl target=Oracle_PrisonSequence_PostMeadowBlade expected_m=8 expected_x=8
  JSL Oracle_PrisonSequence_PostMeadowBlade
  NOP #2
assert pc() == $08C441
pullpc

endif

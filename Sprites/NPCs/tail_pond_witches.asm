; Tail Pond E6. The existing $A0 actor at (10,18) draws the husk and the
; two witches. No extra actor slots or room-stream writes are required.
; Bank $65, M/X=8, DBR=low WRAM mirror unless otherwise indicated.
!TAIL_POND_WITCHES_DEFINED = 1
!WitchUpload = $E6 ; Slot1_SubState of the MM Deku owner; normal cast uses 0

TailPond_IsHusk:
{
  LDA.b $1B : BEQ .no
  LDA.b $A0 : CMP.b #$E6 : BNE .no
  LDA.b $A1 : BNE .no
  LDA.w $010F : BNE .no
  LDA.w $010E : CMP.b #$2E : BEQ .check
  CMP.b #$2F : BNE .no
.check
  LDA.w SprSubtype,X : CMP.b #$01 : BNE .no
  SEC : RTL
.no
  CLC : RTL
}

TailPond_WitchScene:
{
  ; Only this actor owns these three locks, and only while its timer runs.
  LDA.b $10 : CMP.b #$07 : BEQ +
  BRL .interrupted
  + LDA.b $11 : BEQ +
  BRL .interrupted
  +
  LDA.w SprMiscC,X : BNE .playing
  ; Owning the Magic Mushroom (1) or the Powder traded for it (2) arms the
  ; curse (scawful 2026-11-30), so Deku Link can trade for Powder at once.
  LDA.l MagicPowder : BNE +
  RTL
  +
  LDA.l DekuMaskQuestDone : ORA.l DekuMask : BNE .done
  LDA.l DekuVillageQuestFlags : BIT.b #!DekuVillage_Cursed : BNE .done
  LDA.w $02E4 : ORA.w $037B : ORA.w $0FFC : ORA.b $6C : ORA.b $5D : BNE .done
  ; Both witches stand ahead of Link. Start only when both are on camera.
  JSR MMDeku_CalcScreenXY
  REP #$20
  LDA.b $00 : SEC : SBC.w #40 : CMP.w #160 : BCS .offscreen
  LDA.b $02 : CMP.w #155 : BCS .offscreen
  SEP #$20
  REP #$30 : PHX : PHY
  LDX.w #$80E6 : LDY.w #!WitchUpload
  SEP #$20 : LDA.b #!Slot1Owner_MmDeku : JSL Slot1_Acquire
  REP #$30 : PLY : PLX : SEP #$30
  LDA.l MmDeku_VramState : CMP.b #$01 : BNE .done
  ; Tail Pond subtracts fixed colour outside the lamp cone. The blue
  ; witch uses OBJ palette 4, so colour math otherwise hides only her.
  ; Preserve the room's setting and exempt OBJ during the shared spell.
  LDA.b $9A : AND.b #$10 : STA.w SprMiscA,X
  LDA.b #$10 : TRB.b $9A
  LDA.b #$01 : STA.w $02E4 : STA.w $037B : STA.w $0FFC
.playing
  INC.w SprMiscC,X
  LDA.w SprMiscC,X : CMP.b #48 : BCS .cast
  JSR TailPond_DrawPair
.done
  RTL
.offscreen
  SEP #$20 : RTL
.interrupted
  LDA.w SprMiscC,X : BEQ .done
  BRA .release
.cast
  LDA.l DekuVillageQuestFlags : ORA.b #!DekuVillage_Cursed : STA.l DekuVillageQuestFlags
  PHX : JSL PlayerTransform : JSL TailPond_RestoreForm : PLX
.release
  LDA.w SprMiscA,X : TSB.b $9A
  STZ.w SprMiscC,X
  STZ.w $02E4 : STZ.w $037B : STZ.w $0FFC
  RTL
}

TailPond_DrawPair:
{
  ; Eight 16x16 OBJ entries use one shared pose. The world positions are
  ; (8,21) and (12,21). Kotake hovers one tile lower than the initial
  ; study so her head clears the HUD. Each 32x32 canvas has 7px padding.
  LDA.b #$20 : JSL OAM_AllocateFromRegionC
  JSR MMDeku_CalcScreenXY
  PHX : LDX.b #$00 : LDY.b #$00
.loop
  REP #$20
  TXA : AND.w #$00FF : ASL : PHX : TAX
  LDA.b $00 : CLC : ADC.l .dx,X : STA.b $08
  LDA.b $02 : CLC : ADC.l .dy,X : STA.b $0A
  SEP #$20 : PLX
  LDA.b #$02 : STA.b $0C
  LDA.l .attr,X : STA.b $0D
  LDA.l .tile,X : STA.b $0E
  JSR MMDeku_EmitOam
  INX : CPX.b #8 : BNE .loop
  PLX : RTS
.dx
  dw -40,-24,-40,-24,24,40,24,40
.dy
  dw 32,32,48,48,32,32,48,48
.attr
  db $27,$27,$27,$27,$29,$29,$29,$29
.tile
  db $60,$62,$64,$66,$60,$62,$64,$66
}

; LinkMain_FrameHook calls this after load/continue. The file select and
; game-over modules keep their own graphics. The active flag lives in SRAM.
TailPond_RestoreForm:
{
  LDA.l DekuVillageQuestFlags : BIT.b #!DekuVillage_Cursed : BEQ .done
  LDA.b $10 : CMP.b #$07 : BEQ .game
  CMP.b #$09 : BNE .done
.game
  LDA.b $11 : BNE .done
  LDA.w $02B2 : CMP.b #$01 : BNE .restore
  LDA.b $BC : CMP.b #$35 : BEQ .done
.restore
  PHX : PHY
  LDA.b #$01 : STA.w $02B2
  LDA.b #$35 : STA.b $BC
  JSL Palette_ArmorAndGloves
  PLY : PLX
.done
  RTL
}

; MaskBinding_Tick, cursed Deku form only. The curse keeps two Y items:
; the Ocarina ($0D) for the Song of Healing and the Magic Powder ($05) for
; the Ranch Cucco. Out: C set + A = $0303 action, else C clear. Clobbers X.
TailPond_CursedYAction:
{
  LDA.w $0202 : CMP.b #$0D : BEQ .item
  CMP.b #$05 : BEQ .item
  CLC : RTL
.item
  TAX : LDA.l Menu_ItemIndex, X
  SEC : RTL
}

; Entered on the validated Song of Healing cast, including legacy save
; song migration. Learning the song alone does not release the player.
TailPond_OnHealingCast:
{
  ; The legacy flute dispatcher also lands here for unrecognized songs.
  LDA.w CurrentSong : CMP.b #$01 : BNE .sound
  LDA.l DekuVillageQuestFlags : BIT.b #!DekuVillage_Cursed : BEQ .sound
  ; Elsewhere the existing portable cure still resolves on the cast itself.
  LDA.w $02E4 : BNE .heal_now ; leave other control locks with their owner
  LDA.b $1B : BEQ .heal_now
  REP #$20
  LDA.b $A0 : CMP.w #$011F
  SEP #$20 : BNE .heal_now
  PHX
  LDX.b #$0F
.find_salesman
  LDA.w SprState,X : CMP.b #$09 : BNE .next
  LDA.w SprType,X : CMP.b #Sprite_MaskSalesman : BNE .next
  LDA.w SprSubtype,X : BNE .next
  ; Room $011F also contains the village shop. Use full world coordinates.
  LDA.w SprXH,X : XBA : LDA.w SprX,X
  REP #$20 : SEC : SBC.b $22 : CLC : ADC.w #48 : CMP.w #97
  SEP #$20 : BCS .next
  LDA.w SprYH,X : XBA : LDA.w SprY,X
  REP #$20 : SEC : SBC.b $20 : CLC : ADC.w #48 : CMP.w #97
  SEP #$20 : BCS .next
  LDA.b #$0B : STA.w SprAction,X
  LDA.l Ocarina_CooldownTable : STA.w SprTimerD,X
  LDA.b #$01 : STA.w $02E4
  PLX : BRA .sound
.next
  DEX : BPL .find_salesman
  PLX
.heal_now
  JSL TailPond_HealCurse
.sound
  LDA.b #$13 : STA.w $012E
  LDA.b #$01 : STA.b SongFlag
  RTL
}

TailPond_HealCurse:
{
  LDA.l DekuVillageQuestFlags : BIT.b #!DekuVillage_Cursed : BEQ .done
  AND.b #$FF^!DekuVillage_Cursed : STA.l DekuVillageQuestFlags
  LDA.b #$01 : STA.l DekuMask : STA.l DekuMaskQuestDone
  LDA.l SideQuestProg : ORA.b #$04 : STA.l SideQuestProg
  LDA.l SideQuestProg2 : ORA.b #$10 : STA.l SideQuestProg2
  PHX : PHY
  JSL ResetToLinkGraphics
  JSL PlayerTransform
  JSL HUD_RefreshLong
  PLY : PLX
.done
  RTL
}

; Potion shop witch, Witch_DiscussMushroom .give_me_shroom (vanilla 0x4A).
; Cursed Link who already has the Powder hears hint 2 ($024C) instead.
; In: A = $4A. Keeps X.
TailPond_WitchPowderMessage:
{
  LDY.b #$00
  PHA
  LDA.l DekuVillageQuestFlags : AND.b #!DekuVillage_Cursed : BEQ .vanilla
  LDA.l MagicPowder : CMP.b #$02 : BNE .vanilla
    PLA
    LDA.b #$4C : LDY.b #$02
    BRA .show
  .vanilla
  PLA
  .show
  JSL Sprite_ShowSolicitedMessage
  RTL
}

pushpc
; Witch_DiscussMushroom .give_me_shroom: LDA #$4A / LDY #$00 / JSL Sprite_ShowSolicitedMessage
org $05E484 ; @hook module=Sprites name=Witch_CursedPowderHint kind=inline target=TailPond_WitchPowderMessage expected_m=8 expected_x=8
  assert read1($05E484) == $A9 && read1($05E485) == $4A, "Witch 0x4A message moved"
  LDA.b #$4A
  JSL TailPond_WitchPowderMessage
  NOP #2
pullpc

; User-supplied Southern Swamp sheet, Kotake (139,27)-(157,54); identical
; indices as the 2026-11-20 Koume/Kotake SP3/SP4 study. Four 16x16 blocks.
TailPond_WitchGfx:
  incbin "Sprites/NPCs/tail_pond_witches.4bpp"
assert pc()-TailPond_WitchGfx == $0200

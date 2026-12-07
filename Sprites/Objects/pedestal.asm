; Magic Pedestal Sprite
;
; Kalyxo Castle Moat (Map 1B)
; Zora Temple (Map 1E)
; Goron Desert (Map 36)
; Fortress of Secrets (Map 4B)
; Three Shrines (Maps 91 / B0 / A6)
;
; Plaque text is not written yet. Each translated plaque shows the vanilla
; undeciphered Ancient Hylian glyph message ($00B6) until scawful approves its
; copy; then append it at next_append_id in Data/dialogue/message_registry.json
; and point the define at the new ID. ($023D-$0247 belong to Act 1 Maku/Impa.)
; Plaques: Kalyxo Castle ($1B) drawbridge seal, Goron Desert ($36), Fortress of
; Secrets ($4B), Shrine of Wisdom ($91), Shrine of Power ($B0), Shrine of
; Courage ($A6), Zora Temple ($1E, non-Song read).

!PedestalMsg_CastleMoat     = $029B
!PedestalMsg_GoronDesert    = $029C
!PedestalMsg_Fortress       = $029D
!PedestalMsg_ShrineWisdom   = $029E
!PedestalMsg_ShrinePower    = $029F
!PedestalMsg_ShrineCourage  = $02A0
!PedestalMsg_ZoraTemple     = $02A1
!PedestalMsg_Hylian         = $00B6

pushpc
; Sprite_B3_PedestalPlaque
org $1EE05F ; @hook module=Sprites
  JSL CheckForBook
org $1EE065 ; @hook module=Sprites name=Pedestal_SkipVanillaNonMountain kind=data protected_size=1
  RTS
pullpc

CheckForBook:
{
  LDA.b $2F : BNE .exit
    JSL Sprite_CheckDamageToPlayer : BCC .exit
      PHX
      JSL ItemBindings_EffectiveItem
      CMP.b #$0E : BNE .check_x_binding
        JSL ItemBindings_UsePress : BNE .holding_book
        BIT.b $F6 : BMI .holding_book
        BRA .not_holding_book
      .check_x_binding
      ; If X latch owns the running action, EffectiveItem already chose X's item.
      LDA.l ItemBindingButton : CMP.b #$02 : BNE .try_saved_x
        LDA.w $0303 : CMP.l ItemBindingAction : BEQ .not_holding_book
      .try_saved_x
      LDA.l ItemBindingSavedVersion : CMP.b #$01 : BNE .not_holding_book
      LDA.l ItemBindingSavedX : CMP.b #$0E : BNE .not_holding_book
      LDA.l Book : BEQ .not_holding_book
      LDA.b $F6 : AND.b #$40 : BNE .holding_book
    .not_holding_book
      LDY.b #$00
      BRA .after_book_check
    .holding_book
      LDY.b #$01
      STZ.w $0300
      LDA.b #$20
      STA.w $037A
      STZ.w $012E
    .after_book_check
      JSR PedestalPlaque
      PLX
  .exit
  LDA.b AreaIndex : CMP.b #$30
  RTL
}

PedestalPlaque:
{
  LDA.b AreaIndex
  LDX.b #(PedestalPlaque_Areas_End-PedestalPlaque_Areas)-1
.find_area
  CMP.l PedestalPlaque_Areas, X : BEQ .matched
  DEX : BPL .find_area
  BRA .check_unread_only

.matched
  ; Area-specific plaque triggers (Zora Temple song gate, Castle Moat drawbridge).
  CMP.b #$1E : BNE .check_castle_moat
    LDA.l $7EF29E : AND.b #$20 : BNE .plaque_read
      LDA.b SongFlag : CMP.b #$03 : BNE .plaque_read
        LDA.b #$01 : STA.w $04C6
        STZ.b SongFlag
        BRA .return

.check_castle_moat
  CMP.b #$1B : BNE .plaque_read
    LDA.b #$01 : STA.w $02ED
    CPY.b #$01 : BNE .check_unread_only
    LDA.w $04C6 : BNE .lookup_msg
    LDA.l $7EF280+$1B : AND.b #$20 : BNE .lookup_msg
      LDA.b #$02 : STA.w $04C6
      STZ.b $B0 : STZ.b $C8
      REP #$20
      LDA.w $0618 : STA.w CameraCache
      SEP #$20
      BRA .lookup_msg

.plaque_read
  LDA.b #$01 : STA.w $02ED
  CPY.b #$01 : BNE .check_unread_only

.lookup_msg
  TXA : ASL A : TAX
  LDA.l PedestalPlaque_Messages+1, X : TAY
  LDA.l PedestalPlaque_Messages, X
  BRA .show_msg

.check_unread_only
  CPY.b #$01 : BEQ .return
  BIT.b $F6 : BPL .return
  LDA.b #!PedestalMsg_Hylian&$FF
  LDY.b #!PedestalMsg_Hylian>>8

.show_msg
  JSL Sprite_ShowMessageUnconditional

.return
  RTS
}

; Indexed plaque area -> message table (indices 0..6; unread fallback uses !PedestalMsg_Hylian).
PedestalPlaque_Areas:
  db $1B, $36, $4B, $91, $B0, $A6, $1E
PedestalPlaque_Areas_End:

PedestalPlaque_Messages:
  dw !PedestalMsg_CastleMoat     ; 0: Kalyxo Castle Moat ($1B)
  dw !PedestalMsg_GoronDesert    ; 1: Goron Desert ($36)
  dw !PedestalMsg_Fortress       ; 2: Fortress of Secrets ($4B)
  dw !PedestalMsg_ShrineWisdom   ; 3: Shrine of Wisdom ($91)
  dw !PedestalMsg_ShrinePower    ; 4: Shrine of Power ($B0)
  dw !PedestalMsg_ShrineCourage  ; 5: Shrine of Courage ($A6)
  dw !PedestalMsg_ZoraTemple     ; 6: Zora Temple ($1E)


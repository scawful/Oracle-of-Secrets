; Magic Pedestal Sprite
;
; Kalyxo Castle Moat (Map 1B)
; Zora Temple (Map 1E)
; Goron Desert (Map 36)
; Fortress of Secrets (Map 4B)
; Three Shrines (Maps 91 / B0 / A6)
;
; Documented placeholder message IDs pending scawful/ridoyie copy
; (next free ID in Data/dialogue/message_registry.json: $023D+):
;   $023E - Kalyxo Castle ($1B) Drawbridge Kalyxian Seal plaque
;   $023F - Goron Desert ($36) Kalyxian plaque (translated)
;   $0240 - Fortress of Secrets ($4B) Kalyxian plaque (translated)
;   $0241 - Shrine of Wisdom ($91) Kalyxian plaque (translated)
;   $0242 - Shrine of Power ($B0) Kalyxian plaque (translated)
;   $0243 - Shrine of Courage ($A6) Kalyxian plaque (translated)
;   $0244 - Zora Temple ($1E) Kalyxian plaque (translated, non-Song read)
;   $00B6 - Undeciphered Ancient Hylian (vanilla glyph message on A-press)

!PedestalMsg_CastleMoat     = $023E
!PedestalMsg_GoronDesert    = $023F
!PedestalMsg_Fortress       = $0240
!PedestalMsg_ShrineWisdom   = $0241
!PedestalMsg_ShrinePower    = $0242
!PedestalMsg_ShrineCourage  = $0243
!PedestalMsg_ZoraTemple     = $0244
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
  LDA.b AreaIndex : CMP.b #$1E : BEQ .zora_temple
                    CMP.b #$36 : BEQ .goron_desert
                    CMP.b #$4B : BEQ .fortress_secrets
                    CMP.b #$1B : BEQ .castle_moat
  LDX.b #(.shrine_areas_end-.shrine_areas)-1
.find_shrine
  CMP.l .shrine_areas, X : BEQ .shrine_matched
  DEX : BPL .find_shrine
  JMP .check_unread_only

.zora_temple
  LDA.l $7EF29E : AND.b #$20 : BNE .zora_plaque
    LDA.b SongFlag : CMP.b #$03 : BNE .zora_plaque
      LDA.b #$01 : STA.w $04C6
      STZ.b SongFlag
      JMP .return
.zora_plaque
  LDA.b #$01 : STA.w $02ED
  CPY.b #$01 : BNE .check_unread_only
  LDA.b #!PedestalMsg_ZoraTemple&$FF
  LDY.b #!PedestalMsg_ZoraTemple>>8
  JMP .show_msg

.castle_moat
  LDA.b #$01 : STA.w $02ED
  CPY.b #$01 : BNE .check_unread_only
  LDA.w $04C6 : BNE .castle_msg
  LDA.l $7EF280+$1B : AND.b #$20 : BNE .castle_msg
    LDA.b #$02 : STA.w $04C6
    STZ.b $B0 : STZ.b $C8
    REP #$20
    LDA.w $0618 : STA.w CameraCache
    SEP #$20
.castle_msg
  LDA.b #!PedestalMsg_CastleMoat&$FF
  LDY.b #!PedestalMsg_CastleMoat>>8
  BRA .show_msg

.goron_desert
  LDA.b #$01 : STA.w $02ED
  CPY.b #$01 : BNE .check_unread_only
  LDA.b #!PedestalMsg_GoronDesert&$FF
  LDY.b #!PedestalMsg_GoronDesert>>8
  BRA .show_msg

.fortress_secrets
  LDA.b #$01 : STA.w $02ED
  CPY.b #$01 : BNE .check_unread_only
  LDA.b #!PedestalMsg_Fortress&$FF
  LDY.b #!PedestalMsg_Fortress>>8
  BRA .show_msg

.shrine_matched
  LDA.b #$01 : STA.w $02ED
  CPY.b #$01 : BNE .check_unread_only
  TXA : ASL A : TAX
  LDA.l .shrine_messages+1, X : TAY
  LDA.l .shrine_messages, X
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

.shrine_areas
  db $91, $B0, $A6
.shrine_areas_end
.shrine_messages
  dw !PedestalMsg_ShrineWisdom
  dw !PedestalMsg_ShrinePower
  dw !PedestalMsg_ShrineCourage
}


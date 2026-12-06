; =========================================================
; Book of Secrets (replaces vanilla Book of Mudora)
;
; Note: The legacy L-button BG2 reveal toggle was retired on 2026-11-25
; because Lens of Truth ($21, Items/col21_items.asm) now owns true-sight
; secret reveal. LinkItem_BookOfSecrets owns the $07A484 LinkItem_Book
; hook and dispatches:
;   1. Indoors ($1B != 0): Field Secret Scroll lookup ($040C vs ScrollsFound).
;   2. Outdoors ($1B == 0) on OW $1B: Kalyxo Castle drawbridge activation
;      ($04C6 = #$02, $037A = #$20) anchored to $02ED plaque proximity OR
;      tight moat/bridge-approach bounds (X $06C8-$0728, Y $06B8-$0718).
;   3. Away from plaques or unlocked scrolls: soft cursor chime (SFX3.$20).
;
; Preserves exact pullpc/pushpc Bank $2B pairing with Items/jump_feather.asm
; and Items/sword_collect.asm.
;
; D8 Sky Tower Secret Scroll translation: text not written yet; shows the
; undeciphered Ancient Hylian glyph message ($00B6) until approved copy gets
; its own ID at next_append_id (matches Sprites/NPCs/mermaid.asm).
;
; Originally by XaserLE, updated by scawful

!BookMsg_D8_SkyTower    = $00B6

; Tight moat/bridge-approach coordinate box on OW $1B (Small 32x32, origin $0600,$0600):
; Covers south bank posts (cols 14-17, row 12) and the two flanking wooden signs
; and approach walkway (cols 14-17, rows 13-17 -> $06D0..$071F).
!CastleBridge_MinX      = $06C8
!CastleBridge_SpanX     = $0061 ; inclusive [$06C8, $0728]
!CastleBridge_MinY      = $06B8
!CastleBridge_SpanY     = $0061 ; inclusive [$06B8, $0718]

!Book_FallbackSFX3      = $20   ; SFX3.$20 short cursor chime (non-error page cue)

; LinkItem_Book
; Desert Book activation trigger
org $07A484 ; LDA $02ED : BNE BRANCH_BETA
  NOP #01
  JML LinkItem_BookOfSecrets
  return_pos:


pullpc
LinkItem_BookOfSecrets:
{
  ; Indoors ($1B != 0): check Field Secret Scroll for current dungeon ($040C).
  LDA.b $1B : BNE .check_field_scroll

  ; Outdoors ($1B == 0): anchor OW $1B Castle bridge to moat approach or $02ED plaque.
  LDA.b $8A : CMP.b #$1B : BNE .chk_lyra_book
    LDA.w $02ED : BNE .check_bridge_idle
    REP #$20
    LDA.b $22 : SEC : SBC.w #!CastleBridge_MinX
    CMP.w #!CastleBridge_SpanX : BCS .out_of_moat_range
    LDA.b $20 : SEC : SBC.w #!CastleBridge_MinY
    CMP.w #!CastleBridge_SpanY : BCS .out_of_moat_range
    SEP #$20
  .check_bridge_idle
    LDA.w $04C6 : BNE .fallback_sfx
    LDA.l $7EF280+$1B : AND.b #$20 : BNE .fallback_sfx
      ; Restore reading pose ($037A = #$20) and start Castle_EntranceAnimation ($04C6 = #$02)
      LDA.b #$20 : STA.w $037A
      LDA.b #$02 : STA.w $04C6
      STZ.b $B0 : STZ.b $C8
      REP #$20
      LDA.w $0618 : STA.w CameraCache
      SEP #$20
      JML $07A493

.chk_lyra_book
if defined("LYRA_SEA_QUESTS_DEFINED")
  JSL LyraQ1_TryBookOfSecrets|$800000
  BCC .fallback_sfx
  JML $07A493
else
  BRA .fallback_sfx
endif

.out_of_moat_range
  SEP #$20
  BRA .fallback_sfx

.check_field_scroll
  LDA.w $040C
  LDX.b #(.dungeon_ids_end-.dungeon_ids)-1
.find_dungeon
  CMP.l .dungeon_ids, X : BEQ .matched_dungeon
  DEX : BPL .find_dungeon
  BRA .fallback_sfx

.matched_dungeon
  LDA.l ScrollsFound
  AND.l .scroll_bits, X
  BEQ .fallback_sfx
    LDA.b #$20 : STA.w $037A
    TXA : ASL A : TAX
    LDA.l .scroll_messages+1, X : TAY
    LDA.l .scroll_messages, X
    JSL Sprite_ShowMessageUnconditional
    JML $07A493

.fallback_sfx
  LDA.b #!Book_FallbackSFX3 : STA.w $012F
  JML $07A493

.dungeon_ids
  db $0C, $0A, $10, $16, $12, $0E, $18, $04
.dungeon_ids_end

.scroll_bits
  db !Scroll_D1_MushroomGrotto
  db !Scroll_D2_TailPalace
  db !Scroll_D3_KalyxoCastle
  db !Scroll_D4_ZoraTemple
  db !Scroll_D5_GlaciaEstate
  db !Scroll_D6_GoronMines
  db !Scroll_D7_DragonShip
  db !Scroll_D8_SkyTower

.scroll_messages
  dw $0199 ; D1 Mushroom Grotto
  dw $019A ; D2 Tail Palace
  dw $019B ; D3 Kalyxo Castle
  dw $019C ; D4 Zora Temple
  dw $019D ; D5 Glacia Estate
  dw $019E ; D6 Goron Mines
  dw $019F ; D7 Dragon Ship
  dw !BookMsg_D8_SkyTower ; D8 Sky Tower (placeholder)
}

%log_end("Items/book_of_secrets.asm", !LOG_ITEMS)
pushpc

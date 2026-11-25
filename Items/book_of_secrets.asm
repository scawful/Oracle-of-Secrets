; =========================================================
; Book of Secrets (replaces vanilla Book of Mudora)
;
; Note: The legacy L-button BG2 reveal toggle was retired on 2026-11-25
; because Lens of Truth ($21, Items/col21_items.asm) now owns true-sight secret reveal. LinkItem_BookOfSecrets retains the
; $07A484 LinkItem_Book hook and $1B castle bridge activation while
; preserving exact pullpc/pushpc Bank $2B pairing with Items/jump_feather.asm.
;
; Originally by XaserLE, updated by scawful

; LinkItem_Book
; Desert Book activation trigger
org $07A484 ; LDA $02ED : BNE BRANCH_BETA
  NOP #01
  JML LinkItem_BookOfSecrets
  return_pos:


pullpc
LinkItem_BookOfSecrets:
{
  ; set link in praying mode
  ; LDA.b #$02 : STA.w $037A
  ; LDA #$FF : STA $8C
  ; LDA #$00 : STA $7EE00E
  ; STZ $1D : STZ $9A
  ; STZ.w $012D

  ; Are we on the castle map?
  LDA $8A : CMP.b #$1B : BNE +
    ; Is there an overlay playing?
    LDA $04C6 : BNE +
      ; If not, start the castle entrance animation
      LDA.b #$02 : STA.w $04C6 ; Set the overlay
      STZ.b $B0 : STZ.b $C8
      ; Cache the camera
      REP #$20
      LDA.w $0618 : STA.w CameraCache
      SEP #$20
  +
  JML $07A493 ; return do not !
}

%log_end("Items/book_of_secrets.asm", !LOG_ITEMS)
pushpc

; Expanded Message Bank
; Special thanks to Zarby89

!addr = $0EF3FF
!looprun = $00
while !looprun == $00
  if read1(!addr) == $7F
    !addr #= !addr+1
    ;print hex(!addr) ; DEBUG LINE
    !looprun = $01

  endif
  !addr #= !addr-1
endwhile

; Temporary fix for the message bank
; ZS does not clear message data when bank is changed
; So the end of the data bank is not as easily searchable.
org $0EEE75 : db $80

org !addr+1 : assert ((!addr+1)>>16) == $0E, "Expanded message terminator left bank $0E" : db $80 ; @manifest-org-bank=$0E

org $0ED436
  JML MessageExpand
  NOP #$06

org $2F8000
MessageExpand:
{
  ; are we already in expanded bank?
  LDA.b $02 : AND.w #$00FF : CMP.w #$000E : BNE +
    LDA.w #MessageExpandedData : STA.b $00
    LDA.w #MessageExpandedData>>16 : STA.b $02
    JML $0ED3FC ; go back to original read message code pointers
  +
  ; Restore vanilla code
  LDA.w #$DF40 : STA.b $00
  LDA.w #$000E : STA.b $02
  JML $0ED3FC ; go back to original read message code pointers
}

; Keep the loader below the source-sync boundary. This fails the build if a
; future loader change would overwrite the fixed expanded-message data start.
assert pc() <= $2F8026, "MessageExpand loader crossed fixed data start $2F8026"
org $2F8026
MessageExpandedData:
  ; Allocation notes retained from the former inline message table:
  ; $1BC: Maku Seed receipt (maku_tree.asm !MakuSeed_Message)
  ; $1BD: Bombchu receipt (Items/bombchu_receipt.asm)
  ; $21A: Switch Hook receipt $4D (Items/bombchu_receipt.asm), DRAFT text
  ; $21B: Abyss load spawn menu (Overworld/abyss_spawn_menu.asm), DRAFT text
  ; $21C-$226: Eon Goron Roll Call + Meat Feast, DRAFT text
  ; $227-$229: Toto Ranch Kid post-cure & mounted target practice (Masks/horse_minigame.asm)
  ; $22A-$22B: Toadstool Woods Forager Elder ($00F3) & Archery intro ($0111) (Sprites/NPCs/toadstool_inhabitants.asm)
  ; $22C-$22D: Lyra Sea Chest Hut 30r/2-chest offer ($0118) & Archery 5/5 Power Ring win line ($0111)
  ; $22E: Shrine of Wisdom Room $009A Sea Zora Keeper Flippers gift line (Sprites/NPCs/zora.asm)
  ; $22F-$232: Richard quest lady pacing/delivery/reward/thanks (Overworld/richard_quest.asm)
  ; $233: Girl Maku Tree glade ($5A, !GirlMakuArea), A-press at the tree (Sprites/NPCs/maku_tree.asm)
  ; $1BE-$1C4, $1C8-$1C9, $1CB: sequential-walker/reserved padding
  ; $1C5/$1C6/$1C7/$1CA: Maku Tree hints at 1+/3+/5+/7 crystals
  ; $1CC/$1CF/$1D1: D3 capture taunt, cellmate hint and exit notice
  ; $1CD/$1CE/$1D0: unused D3 wake/reclaim message reservations
  ; $1D2-$1D4: Gossip Stone placeholders
  ; $1D5-$1D8: Windmill Guy / Song of Storms quest
  ; $1D9-$1DF: reserved for future use
  ; $1E0-$1E4: Goron Elder; $1E5-$1E7: River Zora Elder
  ; $1E8-$1EA: Magic Bean Vendor; $1EB-$1EF: Cartographer
  ; $1F0-$1F9: Korok lore
  ; $1FA: Eon Owl arrival line (Abyss map $40, before the Pearl)
  ; $1FB-$1FF: Abyss area signs ($40, $50, $58, $5D, $6A; ZS area message table)
  ; $200: Yesterwind villager reveal line (not wired to an NPC yet)
  ; $201-$203: Part00 arrival lines: $201 Impa's voice on black (A), $202/$203
  ;   house villager on first wake (B) and after a death (B2)
  ; $204-$205: Wisdom pendant dream (D1): $204 D1.01 narration in the hut,
  ;   $205 D1.02 Farore in the great hall
  ; $206-$20B: Power pendant dream (D2): $206-$209 D2.01-D2.04 Farore and
  ;   the king, $20A D2.05 Farore's remembered voice, $20B D2.06 Maple in the hut
  ; $20C-$20E: Wisdom pendant dream (D1), shots 4-6: $20C D1.03 and $20D D1.04
  ;   the prison's voice in the great hall, $20E D1.05 Maple in the hut
  ; $20F-$210: Kydreeok finale, Kydrog's voice after the Song of Healing
  ; $1BE: Ranch Girl Ocarina gift (replaces vanilla $17D)
  ; $1CB: Village Elder post-D1 ranch hint (replaces vanilla $177)
  ; Vanilla text region 2 ($0E:DF40, $167-$18C) is length-pinned by the
  ; $0EEE75 chain byte, so longer rewrites there move to this bank.
  incsrc "Core/Generated/expanded_messages.asm"

; These three vanilla IDs remain stable while their source-owned tutorials
; replace base-ROM text after the pointer walker reaches the generated $FF.
incsrc "Core/minish_tutorials.asm"
incsrc "Core/finale_triforce_speech.asm"
incsrc "Core/farore_meadow_blade_070.asm"
incsrc "Core/farore_crystal_rescue_138.asm"

print "End of expanded dialogue          ", pc

; Keep message source-sync inside its fixed allocation. Core/progression.asm
; owns the reserved tail beginning at $2FFE00. Nothing else may emit into
; $2F8026-$2FFDFF: sprite code that used to share the bank lives in $2B/$2E.
assert pc() <= $2FFE00, "Expanded messages crossed fixed allocation end $2FFDFF"

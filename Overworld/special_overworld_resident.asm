; =========================================================
; File: Overworld/special_overworld_resident.asm
; Purpose: Physical-page Tile16 words for a resident gameplay-area atlas.
; Retained from606 resident atlas; Lyra_* labels remain searchable aliases.
; =========================================================
; Source: usdasm bank_02.asm $02F435/$02F50A/$02FDF7;
;         bank_1B.asm Overworld_DrawMap16_Anywhere/Overworld_AlterTileHardcore.
; Verification: Source ABI only; native activation remains unbound.
;
; ABI v1 directory: physical pages80..END-1,8 bytes per record:
; index pointer24, word pointer24, area index8, remap row count8.
; Index:128 block IDs for Tile16>>5, then packed32-byte nonzero blocks.
; Block0 and row0 mean an unqualified native fallback; target word0 is valid.
; Word rows are8 bytes in TL/TR/BL/BR order, including unused zero row0.
; Each directory/index/word extent must remain within one LoROM bank.
; Missing dynamic Tile16 rows do not establish appearance or build readiness.

if not(defined("SPECIAL_OVERWORLD_RESIDENT_ENABLED"))
  !SPECIAL_OVERWORLD_RESIDENT_ENABLED = 0
endif
assert !SPECIAL_OVERWORLD_RESIDENT_ENABLED == 0 || !SPECIAL_OVERWORLD_RESIDENT_ENABLED == 1
if !SPECIAL_OVERWORLD_RESIDENT_ENABLED == 1
assert !SPECIAL_OVERWORLD_NATIVE == 1
assert defined("SPECIAL_OVERWORLD_RESIDENT_FIRST"), "Resident map origin is unbound"
assert defined("SPECIAL_OVERWORLD_RESIDENT_END"), "Resident map capacity is unbound"
assert !SPECIAL_OVERWORLD_RESIDENT_FIRST == $0080
assert !SPECIAL_OVERWORLD_RESIDENT_END == $00A0 || !SPECIAL_OVERWORLD_RESIDENT_END == $00C0
assert defined("LYRA_CURRENT_RESIDENT_ABI_VERSION"), "Resident atlas ABI is unbound"
assert defined("LYRA_CURRENT_RESIDENT_CODE_BASE"), "Resident atlas code origin is unbound"
assert defined("LYRA_CURRENT_RESIDENT_CODE_END"), "Resident atlas code bound is unbound"
assert defined("LYRA_CURRENT_RESIDENT_DIRECTORY"), "Resident atlas directory is unbound"
assert defined("LYRA_CURRENT_RESIDENT_TILE16_COUNT"), "Resident atlas Tile16 extent is unbound"
assert !LYRA_CURRENT_RESIDENT_ABI_VERSION == 1
assert !LYRA_CURRENT_RESIDENT_TILE16_COUNT > 0
assert !LYRA_CURRENT_RESIDENT_TILE16_COUNT <= 4096
assert !LYRA_CURRENT_RESIDENT_CODE_BASE&$8000
assert !LYRA_CURRENT_RESIDENT_CODE_BASE >= $008000 && !LYRA_CURRENT_RESIDENT_CODE_BASE <= $FFFFFF
assert (!LYRA_CURRENT_RESIDENT_CODE_BASE>>16) != $7E && (!LYRA_CURRENT_RESIDENT_CODE_BASE>>16) != $7F
assert !LYRA_CURRENT_RESIDENT_CODE_END > !LYRA_CURRENT_RESIDENT_CODE_BASE
assert !LYRA_CURRENT_RESIDENT_CODE_END-!LYRA_CURRENT_RESIDENT_CODE_BASE <= $0600
assert (!LYRA_CURRENT_RESIDENT_CODE_BASE>>16) == ((!LYRA_CURRENT_RESIDENT_CODE_END-1)>>16)
assert !LYRA_CURRENT_RESIDENT_DIRECTORY&$8000
assert !LYRA_CURRENT_RESIDENT_DIRECTORY >= $008000 && !LYRA_CURRENT_RESIDENT_DIRECTORY <= $FFFFFF
assert (!LYRA_CURRENT_RESIDENT_DIRECTORY>>16) != $7E && (!LYRA_CURRENT_RESIDENT_DIRECTORY>>16) != $7F
assert (!LYRA_CURRENT_RESIDENT_DIRECTORY&$FFFF)+((!SPECIAL_OVERWORLD_RESIDENT_END-!SPECIAL_OVERWORLD_RESIDENT_FIRST)*8) < $10000
if defined("LYRA_CURRENT_RESIDENT_OVERLAY_DIRECTORY")
if !LYRA_CURRENT_RESIDENT_OVERLAY_DIRECTORY != 0
assert !LYRA_CURRENT_RESIDENT_OVERLAY_DIRECTORY&$8000
assert (!LYRA_CURRENT_RESIDENT_OVERLAY_DIRECTORY>>16) != $7E && (!LYRA_CURRENT_RESIDENT_OVERLAY_DIRECTORY>>16) != $7F
assert (!LYRA_CURRENT_RESIDENT_OVERLAY_DIRECTORY&$FFFF)+((!SPECIAL_OVERWORLD_RESIDENT_END-!SPECIAL_OVERWORLD_RESIDENT_FIRST)*16) <= $10000
endif
endif
assert (!LYRA_CURRENT_MAP16_DEFINITIONS&$7FFFFF) == $3D8000, "Resident fallback dictionary differs from this engine"

!_RES_PARENT #= !LYRA_CURRENT_TABLE_parent|$800000
!_RES_SIZE   #= !LYRA_CURRENT_TABLE_area_size|$800000
!_RES_DIR    #= !LYRA_CURRENT_RESIDENT_DIRECTORY|$800000
if defined("LYRA_CURRENT_RESIDENT_OVERLAY_DIRECTORY")
if !LYRA_CURRENT_RESIDENT_OVERLAY_DIRECTORY != 0
!_RES_OVL_DIR #= !LYRA_CURRENT_RESIDENT_OVERLAY_DIRECTORY|$800000
endif
endif

; Stripe stash (claim lyra_stripe_stash_7f80b4 / lyra_stripe_stash_code_4dc100).
!LyraStripe_Key  = $7F80B4 ; (Tile16*8)+1 of the stashed tile (0 = empty)
!LyraStripe_W    = $7F80B6 ; 4 words, quadrant 0/1/2/3, ends $7F80BE
!LyraStripe_Req  = $7F80BE ; 1 = quadrant-0 read in flight, 2 = row stashed, 0 = idle
!LYRA_STRIPE_STASH_CODE     = $4DC100
!LYRA_STRIPE_STASH_CODE_END = $4DC200
assert !LYRA_STRIPE_STASH_CODE_END == $4DC200
assert (!LYRA_CURRENT_RESIDENT_CODE_BASE&$7FFFFF) >= !LYRA_STRIPE_STASH_CODE_END, "Resident code overlaps the stripe stash slice"
assert (!LYRA_CURRENT_RESIDENT_CODE_BASE&$7F0000) == (!LYRA_STRIPE_STASH_CODE&$7F0000), "Stripe stash helpers must share the resident code bank (JSR)"

; Every hook enters M16/X16. Preserve X/Y/DBR/D and all caller flags except
; loaded-word N/Z. Capture the native word before classification, so every
; refused lookup retains its original operand. Use DP0 and binary arithmetic
; internally; restore caller D and decimal state before returning.
; Full hooks also replace the following four-byte native long store.
macro LyraResidentWord(name, old, quadrant, source, full, destination, stash)
<name>:
    ; Fast native bypass for LW/DW (< $80) and $C0..$FF: preserves C/V/D/I, sets N/Z from A.
    LDA.l $7E008A : AND.w #$00C0 : EOR.w #$0080 : BEQ ?special
if defined("ABYSS_TILE16_BANK_ACTIVE")
if <full> == 1
  if <quadrant> == $0000
    JML AbyssTile16_Full0_NonW2|$800000
  elseif <quadrant> == $0002
    JML AbyssTile16_Full1_NonW2|$800000
  elseif <quadrant> == $0004
    JML AbyssTile16_Full2_NonW2|$800000
  else
    JML AbyssTile16_Full3_NonW2|$800000
  endif
else
  if <quadrant> == $0000
    JML AbyssTile16_Read0_NonW2|$800000
  elseif <quadrant> == $0002
    JML AbyssTile16_Read2_NonW2|$800000
  elseif <quadrant> == $0004
    JML AbyssTile16_Read4_NonW2|$800000
  else
    JML AbyssTile16_Read6_NonW2|$800000
  endif
endif
else
if <full> == 1
    LDA.w <old>, Y
    STA.l <destination>, X
else
    LDA.l <old>, X
endif
    RTL
endif
?special:
if <full> == 1
if <stash> == 1
  if <quadrant> == $0000
    ; Quadrant 0 opens a full-screen tile: ask the lookup to stash all four words.
    LDA.w #$0001 : STA.l !LyraStripe_Req
  else
    ; Quadrants 1-3 of the tile quadrant 0 just resolved (same Y, same $02/$04/$84/$86).
    PHP
    TYA : INC : CMP.l !LyraStripe_Key : BNE ?slow
    LDA.l !LyraStripe_W+<quadrant>
  if <destination> == $7F2000
    JMP Lyra_ResidentFull2000Ret
  else
    JMP Lyra_ResidentFull2040Ret
  endif
?slow:
    PLP
  endif
endif
    PHP : PHD
if defined("ABYSS_TILE16_BANK_ACTIVE")
  if <quadrant> == $0000
    JSL AbyssTile16_ReadW2Y_0|$800000
  elseif <quadrant> == $0002
    JSL AbyssTile16_ReadW2Y_2|$800000
  elseif <quadrant> == $0004
    JSL AbyssTile16_ReadW2Y_4|$800000
  else
    JSL AbyssTile16_ReadW2Y_6|$800000
  endif
    PHA
else
    LDA.w <old>, Y : PHA
endif
    LDA.w #<quadrant>
  if <destination> == $7F2000
    JML Lyra_ResidentFull2000Tail|$800000
  else
    JML Lyra_ResidentFull2040Tail|$800000
  endif
else
if <stash> == 1
  if <quadrant> == $0000
    ; Quadrant 0 opens a stripe tile: ask the lookup to stash all four words.
    LDA.w #$0001 : STA.l !LyraStripe_Req
  else
    ; Quadrants 1-3 of the tile quadrant 0 just resolved (same X, same $02).
    PHP
    TXA : INC : CMP.l !LyraStripe_Key : BNE ?slow
    LDA.l !LyraStripe_W+<quadrant>
    JMP Lyra_ResidentStripeRet
?slow:
    PLP
  endif
endif
    PHP : PHD
if defined("ABYSS_TILE16_BANK_ACTIVE")
  if <quadrant> == $0000
    JSL AbyssTile16_ReadW2X_0|$800000
  elseif <quadrant> == $0002
    JSL AbyssTile16_ReadW2X_2|$800000
  elseif <quadrant> == $0004
    JSL AbyssTile16_ReadW2X_4|$800000
  else
    JSL AbyssTile16_ReadW2X_6|$800000
  endif
    PHA
else
    LDA.l <old>, X : PHA
endif
    LDA.w #<quadrant>
    JML <source>Tail|$800000
endif
<name>_End:
endmacro

pushpc
org !LYRA_CURRENT_RESIDENT_CODE_BASE
Lyra_ResidentAtlasCodeStart:
Lyra_ResidentFull2000Tail:
    PEA.w $0000 : PLD : CLD
    PHX : PHY : PHA
    JSR Lyra_ResidentFullWord
    BCC .restore
    STA $07,S
.restore:
    LDA.l !LyraStripe_Req : BEQ .no_stash
    TAY : LDA $03,S : TAX
    JSR Lyra_StripeStashCommit
.no_stash:
    PLA : PLY : PLX : PLA : PLD
Lyra_ResidentFull2000Ret:
    PLP : PHA : PLA
    STA.l $7F2000, X
    RTL
Lyra_ResidentFull2040Tail:
    PEA.w $0000 : PLD : CLD
    PHX : PHY : PHA
    JSR Lyra_ResidentFullWord
    BCC .restore
    STA $07,S
.restore:
    PLA : PLY : PLX : PLA : PLD
Lyra_ResidentFull2040Ret:
    PLP : PHA : PLA
    STA.l $7F2040, X
    RTL
Lyra_ResidentHorizontalWordTail:
    PEA.w $0000 : PLD : CLD
    PHX : PHY : PHA
    JSR Lyra_ResidentHorizontalWord
    BRA Lyra_ResidentStripeFinish
Lyra_ResidentVerticalWordTail:
    PEA.w $0000 : PLD : CLD
    PHX : PHY : PHA
    JSR Lyra_ResidentVerticalWord
    BRA Lyra_ResidentStripeFinish
Lyra_ResidentMutableWordTail:
    PEA.w $0000 : PLD : CLD
    PHX : PHY : PHA
    JSR Lyra_ResidentMutableWord
Lyra_ResidentStripeFinish:
    BCC Lyra_ResidentStripeRestore
    STA $07,S
Lyra_ResidentStripeRestore:
    LDA.l !LyraStripe_Req : BEQ .no_stash
    TAY : LDA $05,S : TAX
    JSR Lyra_StripeStashCommit
.no_stash:
    PLA : PLY : PLX : PLA : PLD
Lyra_ResidentStripeRet:
    PLP : PHA : PLA
    RTL
%LyraResidentWord(Lyra_ResidentFull0, $8000, $0000, Lyra_ResidentFullWord, 1, $7F2000, 1)
%LyraResidentWord(Lyra_ResidentFull1, $8002, $0002, Lyra_ResidentFullWord, 1, $7F2000, 1)
%LyraResidentWord(Lyra_ResidentFull2, $8004, $0004, Lyra_ResidentFullWord, 1, $7F2040, 1)
%LyraResidentWord(Lyra_ResidentFull3, $8006, $0006, Lyra_ResidentFullWord, 1, $7F2040, 1)
%LyraResidentWord(Lyra_ResidentHorizontal0, (!LYRA_CURRENT_MAP16_DEFINITIONS|$800000)+$0000, $0000, Lyra_ResidentHorizontalWord, 0, $000000, 1)
%LyraResidentWord(Lyra_ResidentHorizontal1, (!LYRA_CURRENT_MAP16_DEFINITIONS|$800000)+$0002, $0002, Lyra_ResidentHorizontalWord, 0, $000000, 1)
%LyraResidentWord(Lyra_ResidentHorizontal2, (!LYRA_CURRENT_MAP16_DEFINITIONS|$800000)+$0004, $0004, Lyra_ResidentHorizontalWord, 0, $000000, 1)
%LyraResidentWord(Lyra_ResidentHorizontal3, (!LYRA_CURRENT_MAP16_DEFINITIONS|$800000)+$0006, $0006, Lyra_ResidentHorizontalWord, 0, $000000, 1)
%LyraResidentWord(Lyra_ResidentVertical0, (!LYRA_CURRENT_MAP16_DEFINITIONS|$800000)+$0000, $0000, Lyra_ResidentVerticalWord, 0, $000000, 1)
%LyraResidentWord(Lyra_ResidentVertical1, (!LYRA_CURRENT_MAP16_DEFINITIONS|$800000)+$0002, $0002, Lyra_ResidentVerticalWord, 0, $000000, 1)
%LyraResidentWord(Lyra_ResidentVertical2, (!LYRA_CURRENT_MAP16_DEFINITIONS|$800000)+$0004, $0004, Lyra_ResidentVerticalWord, 0, $000000, 1)
%LyraResidentWord(Lyra_ResidentVertical3, (!LYRA_CURRENT_MAP16_DEFINITIONS|$800000)+$0006, $0006, Lyra_ResidentVerticalWord, 0, $000000, 1)
%LyraResidentWord(Lyra_ResidentMutable0, (!LYRA_CURRENT_MAP16_DEFINITIONS|$800000)+$0000, $0000, Lyra_ResidentMutableWord, 0, $000000, 0)
%LyraResidentWord(Lyra_ResidentMutable1, (!LYRA_CURRENT_MAP16_DEFINITIONS|$800000)+$0002, $0002, Lyra_ResidentMutableWord, 0, $000000, 0)
%LyraResidentWord(Lyra_ResidentMutable2, (!LYRA_CURRENT_MAP16_DEFINITIONS|$800000)+$0004, $0004, Lyra_ResidentMutableWord, 0, $000000, 0)
%LyraResidentWord(Lyra_ResidentMutable3, (!LYRA_CURRENT_MAP16_DEFINITIONS|$800000)+$0006, $0006, Lyra_ResidentMutableWord, 0, $000000, 0)

; Internal M16/X16 helpers return C set only for a qualified remap word.
; At entry:3,S=quadrant,5,S=native Y,7,S=native X,9,S=native word.
; $02 is already two bytes beyond the current $0500 entry.
Lyra_ResidentFullWord:
if !ENABLE_SKY_OVERWORLD_ROUTE == 1
    LDA.b $04 : CMP.w #$2000 : BEQ .foreground
    ; The full renderer also builds BG1 from $7E4000. Its temporary $8A
    ; identifies the overlay, while ZS retains the actual host at $7EC213.
    CMP.w #$4000 : BNE .native_near
    LDA.b $06 : AND.w #$00FF : CMP.w #$007E : BNE .native_near
    LDA.b $1B : AND.w #$00FF : BNE .native_near
    LDA.b $8A : CMP.w #!SKY_CLOUD_OVERLAY : BEQ .overlay
    CMP.w #$009F : BEQ .overlay
    CMP.w #$0096 : BNE .native_near
    LDA.l $7EC213 : CMP.w #$00B2 : BEQ .overlay
    CMP.w #$00BA : BNE .native_near
.overlay:
    LDA $05,S : ORA $03,S : TAY
    TYA : CMP.w #(!LYRA_CURRENT_RESIDENT_TILE16_COUNT*8) : BCS .native_near
if defined("LYRA_CURRENT_RESIDENT_OVERLAY_DIRECTORY")
if !LYRA_CURRENT_RESIDENT_OVERLAY_DIRECTORY != 0
    JMP Lyra_ResidentOverlayLookup
endif
endif
.native_near:
    CLC : RTS
.foreground:
else
    LDA.b $04 : CMP.w #$2000 : BNE .native
endif
    LDA.b $06 : AND.w #$00FF : CMP.w #$007E : BNE .native
    LDA $05,S : ORA $03,S : CMP.w #(!LYRA_CURRENT_RESIDENT_TILE16_COUNT*8) : BCS .native
    TAY                                ; Y = validated Tile16*8 + quadrant*2
    LDA.b $86 : ASL : JSR Lyra_ResidentBufferDelta
    CLC : ADC.b $84 : SEC : SBC.w #$0410 : AND.w #$1FFF
    JSR Lyra_ResidentPhysicalPage
    BCS .page_ok
.native:
    CLC : RTS
.page_ok:
    JMP Lyra_ResidentPageLookup
Lyra_ResidentFullWord_End:

Lyra_ResidentHorizontalWord:
    LDA.b $8A
    CMP.w #!SPECIAL_OVERWORLD_RESIDENT_FIRST : BCC .native
    CMP.w #!SPECIAL_OVERWORLD_RESIDENT_END : BCS .native
    LDA.b $88 : ASL : JSR Lyra_ResidentBufferDelta
    XBA : LSR : LSR
    CLC : ADC.b $84 : PHA
    LDA.w $0416 : AND.w #$0002 : TAX
    LDA.l Lyra_ResidentHorizontalOffsets|$800000, X
    EOR.w #$FFFF : INC : CLC : ADC $01,S
    STA $01,S : PLA
    CMP.w #$2000 : BCS .native
    PHA
    LDA $09,S : ORA $05,S : TAY
    PLA
    JSR Lyra_ResidentLookup
    RTS
.native:
    CLC : RTS
Lyra_ResidentHorizontalWord_End:

Lyra_ResidentVerticalWord:
    LDA.b $8A
    CMP.w #!SPECIAL_OVERWORLD_RESIDENT_FIRST : BCC .native
    CMP.w #!SPECIAL_OVERWORLD_RESIDENT_END : BCS .native
    LDA.b $86 : ASL : JSR Lyra_ResidentBufferDelta
    CLC : ADC.b $84 : PHA
    LDA.w $0416 : AND.w #$0004 : LSR : TAX
    LDA.l Lyra_ResidentVerticalOffsets|$800000, X
    EOR.w #$FFFF : INC : CLC : ADC $01,S
    STA $01,S : PLA
    CMP.w #$2000 : BCS .native
    PHA
    LDA $09,S : ORA $05,S : TAY
    PLA
    JSR Lyra_ResidentLookup
    RTS
.native:
    CLC : RTS
Lyra_ResidentVerticalWord_End:

; Both mutable renderers retain the actual terrain byte offset in $00.
; Native X is Tile16*8, while native Y indexes the output stripe buffer.
; Refuse nonterrain offsets instead of wrapping them onto a resident page.
Lyra_ResidentMutableWord:
    LDA.b $8A
    CMP.w #!SPECIAL_OVERWORLD_RESIDENT_FIRST : BCC .native
    CMP.w #!SPECIAL_OVERWORLD_RESIDENT_END : BCS .native
    LDA.b $00 : CMP.w #$2000 : BCS .native
    LDA $07,S : ORA $03,S : TAY
    LDA.b $00
    JSR Lyra_ResidentLookup
    RTS
.native:
    CLC : RTS
Lyra_ResidentMutableWord_End:

; A=twice the native buffer origin ($86 for rows, $88 for columns).
; Return (($02-2)-A)&$003F without changing any live native scratch.
Lyra_ResidentBufferDelta:
    PHA
    LDA.b $02 : SEC : SBC.w #$0002 : SEC : SBC $01,S
    AND.w #$003F : STA $01,S : PLA
    RTS
Lyra_ResidentBufferDelta_End:

; A=raw terrain byte offset; Y=Tile16*8+quadrant*2. The full source
; wraps to $1FFF before entry; stripe callers refuse raw offsets >=$2000.
; Physical page uses saved parent/size, independently of Link's $0700.
Lyra_ResidentPhysicalPage:
    PHA
    LDA.b $8A
    CMP.w #!SPECIAL_OVERWORLD_RESIDENT_FIRST : BCC .native_source
    CMP.w #!SPECIAL_OVERWORLD_RESIDENT_END : BCS .native_source
    TAX
    LDA.l !_RES_PARENT, X : AND.w #$00FF
    CMP.w #!SPECIAL_OVERWORLD_RESIDENT_FIRST : BCC .native_source
    CMP.w #!SPECIAL_OVERWORLD_RESIDENT_END : BCS .native_source
    PHA
    LDA.l !_RES_SIZE, X : AND.w #$00FF
    BNE .sized
    PLA : PLX                          ; Small 32x32: parent already validated
    SEC : RTS
.sized:
    CMP.w #$0004 : BCS .native_parent
    ASL : TAX
    LDA.l Lyra_ResidentQuadrantMasks|$800000, X : PHA
    LDA $05,S : AND.w #$1000 : XBA : LSR : PHA
    LDA $07,S : AND.w #$0040 : BEQ .qx0
    LDA.w #$0001
.qx0:
    ORA $01,S : AND $03,S : CLC : ADC $05,S
    STA $07,S
    PLA : PLA : PLA : PLA
    CMP.w #!SPECIAL_OVERWORLD_RESIDENT_FIRST : BCC .native
    CMP.w #!SPECIAL_OVERWORLD_RESIDENT_END : BCS .native
    SEC : RTS
.native_parent:
    PLA
.native_source:
    PLA
.native:
    CLC : RTS
Lyra_ResidentPhysicalPage_End:

; Same qualified physical-page ABI for semantic consumers in another bank.
if defined("SPECIAL_OVERWORLD_SEMANTIC_ENABLED")
if !SPECIAL_OVERWORLD_SEMANTIC_ENABLED == 1
Lyra_ResidentPhysicalPageLong:
    JML .fast|$800000
.fast:
    JSR Lyra_ResidentPhysicalPage
    RTL
endif
endif

; Two-level ABI v1 lookup. The saved $00/$02 words cover every byte
; written by the temporary long pointer. No other caller scratch is written.
Lyra_ResidentLookup:
    PHA
    TYA : CMP.w #(!LYRA_CURRENT_RESIDENT_TILE16_COUNT*8) : BCC .tile_valid
    PLA : CLC : RTS
.tile_valid:
    PLA : JSR Lyra_ResidentPhysicalPage
    BCS .page_valid
    RTS
.page_valid:
    JMP Lyra_ResidentPageLookup
; A=qualified physical page; Y=validated Tile16*8+quadrant*2. The
; foreground path uses the terrain directory; BG1 has a separate context.
if defined("LYRA_CURRENT_RESIDENT_OVERLAY_DIRECTORY")
if !LYRA_CURRENT_RESIDENT_OVERLAY_DIRECTORY != 0
; BG1: temporary $8A selects the cloud picture (!SKY_CLOUD_OVERLAY) or 9F; C213 is the physical host.
; Separate index directories prevent an overlay ID from taking the host's
; page-local terrain meaning (notably bridge862 versus transparent fill862).
Lyra_ResidentOverlayLookup:
    LDA.l $7EC213
    CMP.w #!SPECIAL_OVERWORLD_RESIDENT_FIRST : BCC .native
    CMP.w #!SPECIAL_OVERWORLD_RESIDENT_END : BCS .native
    SEC : SBC.w #!SPECIAL_OVERWORLD_RESIDENT_FIRST
    ASL #4 : TAX
    LDA.b $8A : CMP.w #$009F : BNE .selected_context
    TXA : CLC : ADC.w #$0008 : TAX
.selected_context:
    LDA.l !_RES_OVL_DIR+7, X : AND.w #$00FF : BNE .has_rows
.native:
    CLC : RTS
.has_rows:
    LDA.b $00 : PHA : LDA.b $02 : PHA
    LDA.l !_RES_OVL_DIR, X : STA.b $00
    LDA.l !_RES_OVL_DIR+2, X : AND.w #$00FF : ORA.w #$0080 : STA.b $02
    JSR Lyra_ResidentIndexToRow : BCC .miss
    STA.b $00
    LDA.l !_RES_OVL_DIR+7, X : AND.w #$00FF : CMP.b $00 : BCC .miss
    LDA.b $00 : ASL #3 : STA.b $00
    TYA : AND.w #$0006 : ORA.b $00 : TAY
    LDA.l !_RES_OVL_DIR+3, X : STA.b $00
    LDA.l !_RES_OVL_DIR+5, X : AND.w #$00FF : ORA.w #$0080 : STA.b $02
    LDA.l !LyraStripe_Req : BEQ .read
    JSR Lyra_StripeStashFill
.read:
    LDA.b [$00], Y : TAX
    PLA : STA.b $02 : PLA : STA.b $00
    TXA : SEC : RTS
.miss:
    PLA : STA.b $02 : PLA : STA.b $00
    CLC : RTS
endif
endif

; Fast terrain-directory lookup (FastROM + lazy wordPtr load + zero SEP/REP).
; In: A = physical page, Y = validated Tile16*8 + quadrant*2. Out: C=1 + A=word, or C=0.
Lyra_ResidentPageLookup:
    SEC : SBC.w #!SPECIAL_OVERWORLD_RESIDENT_FIRST : ASL #3 : TAX
    ; Untouched native pages (row count 0) return immediately with 0 stack writes.
    LDA.l !_RES_DIR+7, X : AND.w #$00FF : BEQ .native
    LDA.b $00 : PHA : LDA.b $02 : PHA
    LDA.l !_RES_DIR, X : STA.b $00
    LDA.l !_RES_DIR+2, X : AND.w #$00FF : ORA.w #$0080 : STA.b $02
    JSR Lyra_ResidentIndexToRow : BCC .miss
    STA.b $00                          ; $00 = row_id (indexPtr no longer needed)
    LDA.l !_RES_DIR+7, X : AND.w #$00FF : CMP.b $00 : BCC .miss
    LDA.b $00 : ASL #3 : STA.b $00     ; row_id * 8
    TYA : AND.w #$0006 : ORA.b $00 : TAY ; row_id * 8 + quad * 2
    LDA.l !_RES_DIR+3, X : STA.b $00
    LDA.l !_RES_DIR+5, X : AND.w #$00FF : ORA.w #$0080 : STA.b $02
    LDA.l !LyraStripe_Req : BEQ .read
    JSR Lyra_StripeStashFill
.read:
    LDA.b [$00], Y : TAX
    PLA : STA.b $02 : PLA : STA.b $00
    TXA : SEC : RTS
.miss:
    PLA : STA.b $02 : PLA : STA.b $00
.native:
    CLC : RTS
Lyra_ResidentLookup_End:


Lyra_ResidentQuadrantMasks:
    dw $0000, $0009, $0001, $0008 ; small, large, wide, tall
Lyra_ResidentHorizontalOffsets:
    dw $03D0, $0410
Lyra_ResidentVerticalOffsets:
    dw $0410, $F410
Lyra_ResidentAtlasCodeEnd:
assert pc() <= !LYRA_CURRENT_RESIDENT_CODE_END, "Resident atlas code exceeds explicit origin"
assert Lyra_ResidentAtlasCodeEnd-Lyra_ResidentAtlasCodeStart <= $0600
pullpc

; Stripe stash helpers and the item query adapter, in the free slice just
; below the resident word code (same bank: plain JSR in both directions).
pushpc
org !LYRA_STRIPE_STASH_CODE
Lyra_StripeStashCodeStart:
; Camera stripes read the four quadrant words of one Tile16 back to back
; (BufferAndBuildMap16Stripes_Horizontal/Vertical). Quadrant 0 resolves the
; resident row once; these helpers keep all four words so quadrants 1-3 skip
; the buffer-delta, physical-page and two-level index work (same words,
; same refusals: every refusal reason is quadrant-independent).
;
; From Lyra_ResidentPageLookup when a quadrant-0 stripe read is in flight.
; M16/X16, D=0, [$00]=row word table, Y=row*8+quadrant*2. Keeps A/X/Y.
Lyra_StripeStashFill:
    PHA : PHY
    TYA : AND.w #$FFF8 : TAY
    LDA.b [$00], Y : STA.l !LyraStripe_W+0 : INY : INY
    LDA.b [$00], Y : STA.l !LyraStripe_W+2 : INY : INY
    LDA.b [$00], Y : STA.l !LyraStripe_W+4 : INY : INY
    LDA.b [$00], Y : STA.l !LyraStripe_W+6
    LDA.w #$0002 : STA.l !LyraStripe_Req
    PLY : PLA
    RTS
Lyra_StripeStashFill_End:

; From Full2000Tail / StripeRestore with Y=!LyraStripe_Req (1 or 2) and
; X=native Tile16*8. Req=2: resident row stashed. Req=1: refused/miss,
; so every quadrant is the native fallback word. X/Y restored by caller.
Lyra_StripeStashCommit:
    CPY.w #$0002 : BEQ .commit
if defined("ABYSS_TILE16_BANK_ACTIVE")
    JSL AbyssTile16_ReadW2X_0|$800000 : STA.l !LyraStripe_W+0
    JSL AbyssTile16_ReadW2X_2|$800000 : STA.l !LyraStripe_W+2
    JSL AbyssTile16_ReadW2X_4|$800000 : STA.l !LyraStripe_W+4
    JSL AbyssTile16_ReadW2X_6|$800000 : STA.l !LyraStripe_W+6
else
    LDA.l (!LYRA_CURRENT_MAP16_DEFINITIONS|$800000)+0, X : STA.l !LyraStripe_W+0
    LDA.l (!LYRA_CURRENT_MAP16_DEFINITIONS|$800000)+2, X : STA.l !LyraStripe_W+2
    LDA.l (!LYRA_CURRENT_MAP16_DEFINITIONS|$800000)+4, X : STA.l !LyraStripe_W+4
    LDA.l (!LYRA_CURRENT_MAP16_DEFINITIONS|$800000)+6, X : STA.l !LyraStripe_W+6
endif
.commit:
    TXA : INC : STA.l !LyraStripe_Key
    LDA.w #$0000 : STA.l !LyraStripe_Req
    RTS
Lyra_StripeStashCommit_End:

; Item query adapter. M16/X16; X=validated even terrain byte offset (<$2000),
; Y=validated Tile16*8+quarter*2 (<$8000). A returns the same word
; as the mutable renderer, Y its physical page (or $FFFF for native terrain),
; C=an explicit resident row supplied the word. C clear still returns the
; native fallback word: consumers creating new terrain may require a row.
; Preserve X, D, DBR and P except C/N/Z; no caller scratch survives changed.
; The caller owns bounds validation, just as the mutable renderer does.
Lyra_ResidentReadTerrainWord:
    JML .fast|$800000
.fast:
    PHP : PHD : PEA.w $0000 : PLD : CLD
    PHY : PHX
    LDA.w #$0000 : PHA                 ; explicit-row result
    TYX
if defined("ABYSS_TILE16_BANK_ACTIVE")
    JSL AbyssTile16_Read0|$800000
else
    LDA.l !LYRA_CURRENT_MAP16_DEFINITIONS|$800000, X
endif
    PHA
    LDA $05,S                         ; terrain offset
    JSR Lyra_ResidentLookup
    BCC .fallback
    STA $01,S
    LDA.w #$0001 : STA $03,S
.fallback:
    LDA $05,S : JSR Lyra_ResidentPhysicalPage
    BCS .page
    LDA.w #$FFFF
.page:
    TAY
    PLA : STA $05,S                   ; replace saved input Y with output word
    PLA : BEQ .native
    PLX : PLA : PLD : PLP
    SEC : RTL
.native:
    PLX : PLA : PLD : PLP
    CLC : RTL
Lyra_ResidentReadTerrainWord_End:

; Shared two-level block->row index lookup (same bank $4D: plain JSR).
; In: [$00] = FastROM index table, Y = origY (Tile16*8 + quad*2).
; Out: C=1, A = nonzero row_id (1..255), Y = origY; or C=0 on miss. Preserves X.
Lyra_ResidentIndexToRow:
    PHY                                ; 1,S = origY
    TYA : XBA : AND.w #$00FF : TAY
    LDA.b [$00], Y : AND.w #$00FF : BEQ .miss
    CMP.w #$0081 : BCS .miss
    DEC : ASL #5 : CLC : ADC.w #$0080 : PHA
    LDA $03,S : LSR #3 : AND.w #$001F : CLC : ADC $01,S : TAY
    PLA
    LDA.b [$00], Y : AND.w #$00FF : BEQ .miss
    PLY
    SEC : RTS
.miss:
    PLY
    CLC : RTS
Lyra_ResidentIndexToRow_End:
Lyra_StripeStashCodeEnd:
assert pc() <= !LYRA_STRIPE_STASH_CODE_END, "Stripe stash code exceeds its slice"
pullpc

; Full: a three-byte LDA.w plus four-byte STA.l. Each stripe replaces
; only its four-byte LDA.l, leaving the native following store untouched.
pushpc
assert read3($02FE1B) == (($8000<<8)|$B9), "Native full Tile16 reader moved"
assert read4($02FE1B+3) == (($7F2000<<8)|$9F), "Native full Tile16 store moved"
org $02FE1B ; @hook module=Overworld kind=jsl target=Lyra_ResidentFull0 expected_m=16 expected_x=16 protected_size=7
    JSL Lyra_ResidentFull0 : NOP #3
assert pc() == $02FE1B+7
assert read3($02FE22) == (($8004<<8)|$B9), "Native full Tile16 reader moved"
assert read4($02FE22+3) == (($7F2040<<8)|$9F), "Native full Tile16 store moved"
org $02FE22 ; @hook module=Overworld kind=jsl target=Lyra_ResidentFull2 expected_m=16 expected_x=16 protected_size=7
    JSL Lyra_ResidentFull2 : NOP #3
assert pc() == $02FE22+7
assert read3($02FE2B) == (($8002<<8)|$B9), "Native full Tile16 reader moved"
assert read4($02FE2B+3) == (($7F2000<<8)|$9F), "Native full Tile16 store moved"
org $02FE2B ; @hook module=Overworld kind=jsl target=Lyra_ResidentFull1 expected_m=16 expected_x=16 protected_size=7
    JSL Lyra_ResidentFull1 : NOP #3
assert pc() == $02FE2B+7
assert read3($02FE32) == (($8006<<8)|$B9), "Native full Tile16 reader moved"
assert read4($02FE32+3) == (($7F2040<<8)|$9F), "Native full Tile16 store moved"
org $02FE32 ; @hook module=Overworld kind=jsl target=Lyra_ResidentFull3 expected_m=16 expected_x=16 protected_size=7
    JSL Lyra_ResidentFull3 : NOP #3
assert pc() == $02FE32+7
assert read4($02F456) == (((!LYRA_CURRENT_MAP16_DEFINITIONS+$0000)<<8)|$BF) || read4($02F456) == ((((!LYRA_CURRENT_MAP16_DEFINITIONS|$800000)+$0000)<<8)|$BF), "Native stripe Tile16 reader moved"
org $02F456 ; @hook module=Overworld kind=jsl target=Lyra_ResidentHorizontal0 expected_m=16 expected_x=16 protected_size=4
    JSL Lyra_ResidentHorizontal0
assert pc() == $02F456+4
assert read4($02F45D) == (((!LYRA_CURRENT_MAP16_DEFINITIONS+$0002)<<8)|$BF) || read4($02F45D) == ((((!LYRA_CURRENT_MAP16_DEFINITIONS|$800000)+$0002)<<8)|$BF), "Native stripe Tile16 reader moved"
org $02F45D ; @hook module=Overworld kind=jsl target=Lyra_ResidentHorizontal1 expected_m=16 expected_x=16 protected_size=4
    JSL Lyra_ResidentHorizontal1
assert pc() == $02F45D+4
assert read4($02F466) == (((!LYRA_CURRENT_MAP16_DEFINITIONS+$0004)<<8)|$BF) || read4($02F466) == ((((!LYRA_CURRENT_MAP16_DEFINITIONS|$800000)+$0004)<<8)|$BF), "Native stripe Tile16 reader moved"
org $02F466 ; @hook module=Overworld kind=jsl target=Lyra_ResidentHorizontal2 expected_m=16 expected_x=16 protected_size=4
    JSL Lyra_ResidentHorizontal2
assert pc() == $02F466+4
assert read4($02F46D) == (((!LYRA_CURRENT_MAP16_DEFINITIONS+$0006)<<8)|$BF) || read4($02F46D) == ((((!LYRA_CURRENT_MAP16_DEFINITIONS|$800000)+$0006)<<8)|$BF), "Native stripe Tile16 reader moved"
org $02F46D ; @hook module=Overworld kind=jsl target=Lyra_ResidentHorizontal3 expected_m=16 expected_x=16 protected_size=4
    JSL Lyra_ResidentHorizontal3
assert pc() == $02F46D+4
assert read4($02F51E) == (((!LYRA_CURRENT_MAP16_DEFINITIONS+$0000)<<8)|$BF) || read4($02F51E) == ((((!LYRA_CURRENT_MAP16_DEFINITIONS|$800000)+$0000)<<8)|$BF), "Native stripe Tile16 reader moved"
org $02F51E ; @hook module=Overworld kind=jsl target=Lyra_ResidentVertical0 expected_m=16 expected_x=16 protected_size=4
    JSL Lyra_ResidentVertical0
assert pc() == $02F51E+4
assert read4($02F525) == (((!LYRA_CURRENT_MAP16_DEFINITIONS+$0004)<<8)|$BF) || read4($02F525) == ((((!LYRA_CURRENT_MAP16_DEFINITIONS|$800000)+$0004)<<8)|$BF), "Native stripe Tile16 reader moved"
org $02F525 ; @hook module=Overworld kind=jsl target=Lyra_ResidentVertical2 expected_m=16 expected_x=16 protected_size=4
    JSL Lyra_ResidentVertical2
assert pc() == $02F525+4
assert read4($02F52E) == (((!LYRA_CURRENT_MAP16_DEFINITIONS+$0002)<<8)|$BF) || read4($02F52E) == ((((!LYRA_CURRENT_MAP16_DEFINITIONS|$800000)+$0002)<<8)|$BF), "Native stripe Tile16 reader moved"
org $02F52E ; @hook module=Overworld kind=jsl target=Lyra_ResidentVertical1 expected_m=16 expected_x=16 protected_size=4
    JSL Lyra_ResidentVertical1
assert pc() == $02F52E+4
assert read4($02F535) == (((!LYRA_CURRENT_MAP16_DEFINITIONS+$0006)<<8)|$BF) || read4($02F535) == ((((!LYRA_CURRENT_MAP16_DEFINITIONS|$800000)+$0006)<<8)|$BF), "Native stripe Tile16 reader moved"
org $02F535 ; @hook module=Overworld kind=jsl target=Lyra_ResidentVertical3 expected_m=16 expected_x=16 protected_size=4
    JSL Lyra_ResidentVertical3
assert pc() == $02F535+4
; Mutable draws replace only their four-byte global word loads. Keep the
; following stripe stores, target coordinates and native update scheduling.
assert read4($1BC9B2) == (((!LYRA_CURRENT_MAP16_DEFINITIONS+$0000)<<8)|$BF) || read4($1BC9B2) == ((((!LYRA_CURRENT_MAP16_DEFINITIONS|$800000)+$0000)<<8)|$BF), "Native stripe Tile16 reader moved"
org $1BC9B2 ; @hook module=Overworld kind=jsl target=Lyra_ResidentMutable0 expected_m=16 expected_x=16 protected_size=4
    JSL Lyra_ResidentMutable0
assert pc() == $1BC9B2+4
assert read4($1BC9B9) == (((!LYRA_CURRENT_MAP16_DEFINITIONS+$0002)<<8)|$BF) || read4($1BC9B9) == ((((!LYRA_CURRENT_MAP16_DEFINITIONS|$800000)+$0002)<<8)|$BF), "Native stripe Tile16 reader moved"
org $1BC9B9 ; @hook module=Overworld kind=jsl target=Lyra_ResidentMutable1 expected_m=16 expected_x=16 protected_size=4
    JSL Lyra_ResidentMutable1
assert pc() == $1BC9B9+4
assert read4($1BC9C0) == (((!LYRA_CURRENT_MAP16_DEFINITIONS+$0004)<<8)|$BF) || read4($1BC9C0) == ((((!LYRA_CURRENT_MAP16_DEFINITIONS|$800000)+$0004)<<8)|$BF), "Native stripe Tile16 reader moved"
org $1BC9C0 ; @hook module=Overworld kind=jsl target=Lyra_ResidentMutable2 expected_m=16 expected_x=16 protected_size=4
    JSL Lyra_ResidentMutable2
assert pc() == $1BC9C0+4
assert read4($1BC9C7) == (((!LYRA_CURRENT_MAP16_DEFINITIONS+$0006)<<8)|$BF) || read4($1BC9C7) == ((((!LYRA_CURRENT_MAP16_DEFINITIONS|$800000)+$0006)<<8)|$BF), "Native stripe Tile16 reader moved"
org $1BC9C7 ; @hook module=Overworld kind=jsl target=Lyra_ResidentMutable3 expected_m=16 expected_x=16 protected_size=4
    JSL Lyra_ResidentMutable3
assert pc() == $1BC9C7+4
assert read4($1BCA3F) == (((!LYRA_CURRENT_MAP16_DEFINITIONS+$0000)<<8)|$BF) || read4($1BCA3F) == ((((!LYRA_CURRENT_MAP16_DEFINITIONS|$800000)+$0000)<<8)|$BF), "Native stripe Tile16 reader moved"
org $1BCA3F ; @hook module=Overworld kind=jsl target=Lyra_ResidentMutable0 expected_m=16 expected_x=16 protected_size=4
    JSL Lyra_ResidentMutable0
assert pc() == $1BCA3F+4
assert read4($1BCA46) == (((!LYRA_CURRENT_MAP16_DEFINITIONS+$0002)<<8)|$BF) || read4($1BCA46) == ((((!LYRA_CURRENT_MAP16_DEFINITIONS|$800000)+$0002)<<8)|$BF), "Native stripe Tile16 reader moved"
org $1BCA46 ; @hook module=Overworld kind=jsl target=Lyra_ResidentMutable1 expected_m=16 expected_x=16 protected_size=4
    JSL Lyra_ResidentMutable1
assert pc() == $1BCA46+4
assert read4($1BCA4D) == (((!LYRA_CURRENT_MAP16_DEFINITIONS+$0004)<<8)|$BF) || read4($1BCA4D) == ((((!LYRA_CURRENT_MAP16_DEFINITIONS|$800000)+$0004)<<8)|$BF), "Native stripe Tile16 reader moved"
org $1BCA4D ; @hook module=Overworld kind=jsl target=Lyra_ResidentMutable2 expected_m=16 expected_x=16 protected_size=4
    JSL Lyra_ResidentMutable2
assert pc() == $1BCA4D+4
assert read4($1BCA54) == (((!LYRA_CURRENT_MAP16_DEFINITIONS+$0006)<<8)|$BF) || read4($1BCA54) == ((((!LYRA_CURRENT_MAP16_DEFINITIONS|$800000)+$0006)<<8)|$BF), "Native stripe Tile16 reader moved"
org $1BCA54 ; @hook module=Overworld kind=jsl target=Lyra_ResidentMutable3 expected_m=16 expected_x=16 protected_size=4
    JSL Lyra_ResidentMutable3
assert pc() == $1BCA54+4
pullpc
endif

; Independent source-word prototype; default OFF and unbound.
incsrc "special_overworld_semantic.asm"

; =============================================================================
; Expanded Dungeon Rooms ($0128..$013F, 320 rooms total = $0140)
; -----------------------------------------------------------------------------
; Extends the 296-room dungeon table capacity ($000..$127) by 24 rooms
; ($128..$13F) using existing SRAM headroom ($7EF250..$7EF27E), Bank $22 header
; pointer headroom ($22:8250..$22:827F), Bank $1F object pointer headroom
; ($1F:8378..$1F:83BF), Bank $01 pot-item pointer headroom ($01:DDB9..$01:DDE8),
; fixed Bank $09 sprite pointer extension ($09:EABC..$09:EAED), and fixed
; Bank $0F message ID + OOSR metadata header ($0F:FE80..$0F:FECF).
; =============================================================================

!EXPANDED_ROOMS_BASE  = $0128
!EXPANDED_ROOMS_END   = $0140
!EXPANDED_ROOMS_COUNT = 24

!OOSR_META_ADDR       = $0FFE80
!OOSR_VERSION         = $0001
!OOSR_ROOM_COUNT      = $0140          ; 320 rooms ($000..$13F)
!OOSR_ENT_COUNT       = $00FF          ; 255 regular dungeon entrances ($00..$FE)

ExpandedRooms_SpritePtrs      = $09EABC  ; 24 x 16-bit Bank-$09 pointers ($09:EABC..$09:EAEB)
ExpandedRooms_EmptySpriteList = $09EAEC  ; Shared 2-byte empty sprite list ($00, $FF)
ExpandedRooms_MessageIds      = $0FFEA0  ; 24 x 16-bit room message IDs ($0F:FEA0..$0F:FECF)

;------------------------------------------------------------------------------
; ExpandedRooms_LoadSpritePtr
; Hooked at $09:C29A replacing `STA $00 : LDA $048E` (5 bytes), preserving
; $09:C297..$09:C299 (`LDA.w $D2B2,Y` operand `read2($09C298) == $D2B2`) for
; Core/patches.asm and Dungeons/sky_pit_damage.asm.
;
; Entry: M=16 X=16, A = vanilla sprite list pointer, Y = room*2, $048E = room ID.
; Exit:  M=16 X=16, $00 = Bank-$09 16-bit sprite list ptr, A = $048E, X/Y intact.
;------------------------------------------------------------------------------
ExpandedRooms_LoadSpritePtr:
{
  STA.b $00
  LDA.l $7E048E
  CMP.w #!EXPANDED_ROOMS_BASE
  BCC .done
  CMP.w #!EXPANDED_ROOMS_END
  BCS .done
  PHX
  SEC
  SBC.w #!EXPANDED_ROOMS_BASE
  ASL
  TAX
  LDA.l ExpandedRooms_SpritePtrs,X
  STA.b $00
  PLX
  LDA.l $7E048E
.done
  RTL
}

;------------------------------------------------------------------------------
; ExpandedRooms_LoadMessageId
; Hooked at $07:B4FB replacing `LDA $A0 : ASL : TAY : LDA $F61D,Y` (7 bytes).
; Entry: M=16 X=16, $A0 = room ID, DBR = $07.
; Exit:  M=16 X=16, A = 16-bit room entry message ID, X preserved.
;------------------------------------------------------------------------------
ExpandedRooms_LoadMessageId:
{
  LDA.b $A0
  CMP.w #!EXPANDED_ROOMS_BASE
  BCC .vanilla
  CMP.w #!EXPANDED_ROOMS_END
  BCS .vanilla
  PHX
  SEC
  SBC.w #!EXPANDED_ROOMS_BASE
  ASL
  TAX
  LDA.l ExpandedRooms_MessageIds,X
  PLX
  RTL
.vanilla
  ASL
  TAY
  LDA.w $F61D,Y
  RTL
}

;------------------------------------------------------------------------------
; ExpandedRooms_CheckSkipExitY
; Hooked at $02:E60B replacing `LDA $A0 : CMP.w #$0124` (5 bytes) right before
; `BCS .skip_adjust`. Preserves vanilla skip behavior for $0124..$0127 and
; $0140+ (including Overworld sentinel room IDs like $0151) while ensuring
; expanded rooms ($0128..$013F) apply the standard -$0010 Overworld doorway Y
; offset just like $0000..$0123 houses/interiors.
;
; Entry: M=16 X=8, $A0 = room ID.
; Exit:  M=16 X=8, Carry clear for $0000..$0123 and $0128..$013F; Carry set for
;        $0124..$0127 and >= $0140.
;------------------------------------------------------------------------------
ExpandedRooms_CheckSkipExitY:
{
  LDA.b $A0
  CMP.w #$0124
  BCC .apply_offset
  CMP.w #!EXPANDED_ROOMS_BASE
  BCC .skip_offset
  CMP.w #!EXPANDED_ROOMS_END
  BCC .apply_offset
.skip_offset
  SEC
  RTL
.apply_offset
  CLC
  RTL
}

;------------------------------------------------------------------------------
; Runtime hooks & conditional initialization of fixed metadata/tables
;------------------------------------------------------------------------------
pushpc

assert read2($09C298) == $D2B2, "Room sprite table operand at $09:C298 moved"
assert read4($09C29A) == $8EAD0085 && read1($09C29E) == $04, "Underworld_LoadSprites hook bytes at $09:C29A moved"
org $09C29A ; @hook module=Dungeons name=ExpandedRooms_LoadSpritePtr kind=jsl target=ExpandedRooms_LoadSpritePtr expected_m=16 expected_x=16 expected_exit_m=16 expected_exit_x=16 protected_size=5
  JSL ExpandedRooms_LoadSpritePtr : NOP
assert pc() == $09C29F

assert read4($07B4FB) == $A80AA0A5 && read3($07B4FF) == $F61DB9, "Underworld room message hook bytes at $07:B4FB moved"
org $07B4FB ; @hook module=Dungeons name=ExpandedRooms_LoadMessageId kind=jsl target=ExpandedRooms_LoadMessageId expected_m=16 expected_x=16 expected_exit_m=16 expected_exit_x=16 protected_size=7
  JSL ExpandedRooms_LoadMessageId : NOP #3
assert pc() == $07B502

assert read4($02E60B) == $24C9A0A5 && read1($02E60F) == $01, "Overworld exit Y-adjust CMP #$0124 bytes at $02:E60B moved"
org $02E60B ; @hook module=Dungeons name=ExpandedRooms_CheckSkipExitY kind=jsl target=ExpandedRooms_CheckSkipExitY expected_m=16 expected_x=8 expected_exit_m=16 expected_exit_x=8 protected_size=5
  JSL ExpandedRooms_CheckSkipExitY : NOP
assert pc() == $02E610

; Ensure slot $13F pot-item pointer terminates cleanly at $5C:FFFE unless Yaze owns it.
if read2($01DDE7) == $FFFF
  org $01DDE7 ; @hook module=Dungeons name=ExpandedRooms_PotPtr13FTerm kind=data expected_m=none expected_x=none protected_size=2
    dw $FFFE
  assert pc() == $01DDE9
endif

; Initialize fixed Bank $09 expanded sprite pointers ($09:EABC..$09:EAEB) + shared
; empty list ($09:EAEC..$09:EAED) only if uninitialized, so editor edits persist.
if read2($09EABC) == $0000 && read2($09EAEC) == $0000
  assert read4($09EAEC) == $00000000, "Unexpected data at $09:EAEC before expanded sprite init"
  org $09EABC ; @hook module=Dungeons name=ExpandedRooms_SpritePtrsInit kind=data expected_m=none expected_x=none protected_size=50
    !er_i = 0
    while !er_i < !EXPANDED_ROOMS_COUNT
      dw ExpandedRooms_EmptySpriteList
      !er_i #= !er_i+1
    endwhile
    assert pc() == $09EAEC
    db $00, $FF
    assert pc() == $09EAEE
endif

; Initialize discoverable OOSR metadata header ($0F:FE80..$0F:FE9F) and default
; message table ($0F:FEA0..$0F:FECF) only if OOSR header is not yet present.
if read4(!OOSR_META_ADDR) != $52534F4F
  assert read4(!OOSR_META_ADDR) == $FFFFFFFF && read4($0FFEA0) == $FFFFFFFF && read4($0FFECC) == $FFFFFFFF, "Unexpected data in $0F:FE80..$0F:FECF before OOSR init"
  org !OOSR_META_ADDR ; @hook module=Dungeons name=ExpandedRooms_MetadataInit kind=data expected_m=none expected_x=none protected_size=80
    db "OOSR"                     ; +0x00: fixed discoverable magic
    dw !OOSR_VERSION              ; +0x04: schema version ($0001)
    dw !OOSR_ROOM_COUNT           ; +0x06: total room capacity ($0140 = 320)
    dl ExpandedRooms_SpritePtrs   ; +0x08..+0x0A: Bank-$09 extended sprite ptrs
    db $00                        ; +0x0B: padding
    dl ExpandedRooms_MessageIds   ; +0x0C..+0x0E: Bank-$0F extended message IDs
    db $00                        ; +0x0F: padding
    dw !OOSR_ENT_COUNT            ; +0x10: regular entrance capacity ($00FF = 255)
    fillbyte $00 : fill 14        ; +0x12..+0x1F: reserved zero
    assert pc() == $0FFEA0

    !er_i = 0
    while !er_i < !EXPANDED_ROOMS_COUNT
      dw $0000
      !er_i #= !er_i+1
    endwhile
    assert pc() == $0FFED0
endif

pullpc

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

;------------------------------------------------------------------------------
; OOSS v1 — 16-Bit OOSR Forward-Stair & Return-Stair/Warp Hook ($6C:9E00..$6C:9FFF)
; 0 bytes consumed in Bank $2C or Bank $2B.
;
; Solves BOTH directions of 8-bit room header ($7EC000..$7EC004) limitations:
;   1. Forward (< $0100 -> >= $0100): 5-byte OOSR_StairOverrides table lookup
;      writes full 16-bit destination room to $A0/$A1 (guarded by Bank $22 room
;      header pointer >= $8000 so unstaged target rooms fall back safely).
;   2. Return (>= $0128 -> < $0100): unmatched transitions leaving expanded OOSR
;      rooms ($0128..$013F) clear stale $A1 -> $00 so 8-bit returns (e.g. 0x13C
;      -> 0xFD, 0x135 -> 0x22, 0x13A -> 0x12) never land in $01xx. Vanilla rooms
;      $0000..$0127 leave $A1 untouched (preserving cave-to-cave $01xx stairs).
;
; DBR INVARIANT: Bank $6C (>= $40) does NOT mirror $0000-$1FFF. Keep caller DBR
; untouched; use direct page (.b) and 24-bit long (.l) addressing exclusively.
;------------------------------------------------------------------------------
org $6C9E00 ; @manifest-org-bank=$6C

OOSR_StairsHeader:
  db $4F, $4F, $53, $53                   ; +0x00: ASCII "OOSS"
  dw $0001                                ; +0x04: schema version (1)
  db 15                                   ; +0x06: total override table slot capacity
  db $00                                  ; +0x07: reserved
  dl OOSR_StairOverrides : db $00         ; +0x08: 24-bit pointer to 5-byte override rows
assert pc() == $6C9E0C

; $01:C3D0 (Spiral Stairs, X = 0..3 -> slot X+1 in 1..4). Width-agnostic (preserves X/Y/DBR/P).
ExpandedRooms_LoadSpiralStair:
{
  PHP : REP #$30 : PHX : PHY
  TXA : AND.w #$0003 : INC A
  JSR OOSR_ResolveStairSlot
  PLY : PLX : PLP
  LDA.b $A0
  RTL
}

; $02:B670 (Straight Stairs UP, slot 4 = $7EC004). Returns A = $A0 (caller runs DEC A).
ExpandedRooms_LoadStraightUp:
{
  PHP : REP #$30 : PHX : PHY
  LDA.w #$0004
  JSR OOSR_ResolveStairSlot
  PLY : PLX : PLP
  LDA.b $A0
  RTL
}

; $02:B711 (Straight Stairs DOWN, slot 3 = $7EC003). Returns A = $A0 (caller runs INC A).
ExpandedRooms_LoadStraightDown:
{
  PHP : REP #$30 : PHX : PHY
  LDA.w #$0003
  JSR OOSR_ResolveStairSlot
  PLY : PLX : PLP
  LDA.b $A0
  RTL
}

; $07:94BA (Pit/Holewarp, M=8 X=16!) & $07:D146 (Warp Tile, M=8 X=8), slot 0 = $7EC000.
ExpandedRooms_LoadHoleWarp:
{
  PHP : REP #$30 : PHX : PHY
  LDA.w #$0000
  JSR OOSR_ResolveStairSlot
  PLY : PLX : PLP
  LDA.b $A0
  RTL
}

; Local Bank $6C resolver.
; Entry: M=16, X=16, A = slot ($0000..$0004), $A0/$A1 = 16-bit source room ID.
; Exit:  M=16, X=16, $A0/$A1 = 16-bit destination room ID. Touches zero DP/WRAM scratch.
OOSR_ResolveStairSlot:
{
  TAY                         ; Y = 16-bit slot ($0000..$0004)
  LDX.w #$0000
.scan
  LDA.l OOSR_StairOverrides, X
  CMP.w #$FFFF : BEQ .unmatched
  CMP.b $A0 : BNE .next
  SEP #$20
  TYA
  CMP.l OOSR_StairOverrides+2, X
  REP #$20
  BNE .next
  ; Matched (src_room_16, slot)! Load 16-bit destination room ID.
  LDA.l OOSR_StairOverrides+3, X
  CMP.w #!EXPANDED_ROOMS_BASE : BCC .apply_override
  CMP.w #!EXPANDED_ROOMS_END  : BCS .next
  ; Guard: only follow expanded target >= $0128 if Bank $22 header pointer >= $8000 (staged).
  PHA
  ASL A : TAX
  LDA.l $228000, X
  CMP.w #$8000
  PLA
  BCC .unmatched
.apply_override
  STA.b $A0
  RTS
.next
  TXA : CLC : ADC.w #$0005 : TAX
  BRA .scan

.unmatched
  TYX                         ; X = 16-bit slot ($0000..$0004)
  LDA.b $A0                   ; 16-bit source room ID
  CMP.w #!EXPANDED_ROOMS_BASE : BCC .keep_hi
  CMP.w #!EXPANDED_ROOMS_END  : BCS .keep_hi
  SEP #$20
  LDA.l $7EC000, X
  STA.b $A0
  STZ.b $A1                   ; clear stale high byte when returning from $0128..$013F
  REP #$20
  RTS
.keep_hi
  SEP #$20
  LDA.l $7EC000, X
  STA.b $A0
  REP #$20
  RTS
}

; 5-byte entries: dw src_room_16 : db slot (0=hole, 1..4=stair0..3) : dw dst_room_16
; Terminated by dw $FFFF. Pre-populated forward links auto-activate once target room is staged.
OOSR_StairOverrides:
  dw $00FD : db $03 : dw $013C ; Intro Docks (0x0FD stair2 -> 0x13C; preserves stair0/1 $ED)
  dw $0022 : db $02 : dw $0135 ; HoS Root Nexus (0x022 stair1 -> 0x135; preserves stair0 $12)
  dw $0065 : db $01 : dw $012E ; Wind Tribe Temple (0x065 stair0 -> 0x12E; preserves hole $66)
  ; 12 reserved expansion slots + terminator (62 bytes)
  fillbyte $FF : fill 62

OOSR_Stairs_Bank6C_End:
print "OOSR Stairs Bank6C Free Space ($6CA000): ", dec($6CA000-OOSR_Stairs_Bank6C_End), " bytes"
assert pc() <= $6CA000, "OOSR 16-bit stair hooks exceeded $6C:9E00..$6C:9FFF slice"

; Hook all 5 vanilla 6-byte $7EC000..$7EC004 room-load sites
assert read4($01C3D0) == $7EC001BF && read2($01C3D4) == $A085, "Spiral stair $7EC001,X hook bytes at $01:C3D0 moved"
org $01C3D0 ; @hook module=Dungeons name=ExpandedRooms_LoadSpiralStair kind=jsl target=ExpandedRooms_LoadSpiralStair expected_m=8 expected_x=8 expected_exit_m=8 expected_exit_x=8 protected_size=6
  JSL ExpandedRooms_LoadSpiralStair : NOP #2
assert pc() == $01C3D6

assert read4($02B670) == $7EC004AF && read2($02B674) == $A085, "Straight stair UP $7EC004 hook bytes at $02:B670 moved"
org $02B670 ; @hook module=Dungeons name=ExpandedRooms_LoadStraightUp kind=jsl target=ExpandedRooms_LoadStraightUp expected_m=8 expected_x=8 expected_exit_m=8 expected_exit_x=8 protected_size=6
  JSL ExpandedRooms_LoadStraightUp : NOP #2
assert pc() == $02B676

assert read4($02B711) == $7EC003AF && read2($02B715) == $A085, "Straight stair DOWN $7EC003 hook bytes at $02:B711 moved"
org $02B711 ; @hook module=Dungeons name=ExpandedRooms_LoadStraightDown kind=jsl target=ExpandedRooms_LoadStraightDown expected_m=8 expected_x=8 expected_exit_m=8 expected_exit_x=8 protected_size=6
  JSL ExpandedRooms_LoadStraightDown : NOP #2
assert pc() == $02B717

assert read4($0794BA) == $7EC000AF && read2($0794BE) == $A085, "Holewarp $7EC000 hook bytes at $07:94BA moved"
org $0794BA ; @hook module=Dungeons name=ExpandedRooms_LoadHoleWarp_Pit kind=jsl target=ExpandedRooms_LoadHoleWarp expected_m=8 expected_x=16 expected_exit_m=8 expected_exit_x=16 protected_size=6
  JSL ExpandedRooms_LoadHoleWarp : NOP #2
assert pc() == $0794C0

assert read4($07D146) == $7EC000AF && read2($07D14A) == $A085, "Warp tile $7EC000 hook bytes at $07:D146 moved"
org $07D146 ; @hook module=Dungeons name=ExpandedRooms_LoadHoleWarp_Tile kind=jsl target=ExpandedRooms_LoadHoleWarp expected_m=8 expected_x=8 expected_exit_m=8 expected_exit_x=8 protected_size=6
  JSL ExpandedRooms_LoadHoleWarp : NOP #2
assert pc() == $07D14C

pullpc

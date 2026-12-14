; =============================================================================
; Expanded Dungeon Rooms — OOSR v2 ($0128..$014F, 336 rooms total = $0150)
; -----------------------------------------------------------------------------
; v1 ($0128..$013F, 24 rooms): uses existing SRAM headroom ($7EF250..$7EF27E),
;   Bank $22 header ptrs ($22:8250..$22:827F), Bank $1F obj ptrs ($1F:8378..$1F:83BF),
;   Bank $01 pot ptrs ($01:DDB9..$01:DDE8 -> $FFFE), Bank $09 sprite ptrs
;   ($09:EABC..$09:EAED), and Bank $0F message/meta ($0F:FE80..$0F:FECF).
;
; v2 ($0140..$014F, +16 rooms = 336 total, strictly < $0151 OW sentinel):
;   - ExtendedRoomFlags_140 ($7EF320..$7EF33D, $0140..$014E) & _14F ($7EF4E2)
;   - Bank $22 ext header/obj/door ptrs ($22:FE00 / $22:FE20 / $22:FE50)
;   - Bank $09 ext sprite ptrs ($09:EC00..$09:EC1F)
;   - Bank $0F ext message IDs ($0F:FEF0..$0F:FF0F, strictly past OOSG $0FFED0)
;   - Zero bytes in Bank $2B or Bank $2C; handlers live in $6C:9E00..$6C:AFFF.
; =============================================================================

!EXPANDED_ROOMS_BASE  = $0128
!EXPANDED_ROOMS_END   = $0150          ; 336 rooms ($000..$14F)
!EXPANDED_ROOMS_COUNT = 24             ; legacy v1 $0128..$013F count

!OOSR2_EXT_BASE       = $0140
!OOSR2_EXT_COUNT      = 16             ; $0140..$014F

!OOSR_META_ADDR       = $0FFE80
!OOSR_VERSION         = $0002
!OOSR_ROOM_COUNT      = $0150          ; 336 rooms ($000..$14F)
!OOSR_ENT_COUNT       = $00FF          ; 255 regular dungeon entrances ($00..$FE)

ExpandedRooms_SpritePtrs      = $09EABC  ; 24 x 16-bit Bank-$09 ptrs ($09:EABC..$09:EAEB)
ExpandedRooms_EmptySpriteList = $09EAEC  ; Shared 2-byte empty sprite list ($00, $FF)
ExpandedRooms_MessageIds      = $0FFEA0  ; 24 x 16-bit room message IDs ($0F:FEA0..$0F:FECF)

ExpandedRooms_ExtHeaderPtrs   = $22FE00  ; 16 x 16-bit Bank-$22 header ptrs ($22:FE00..$22:FE1F)
ExpandedRooms_ExtObjPtrs      = $22FE20  ; 16 x 24-bit object ptrs ($22:FE20..$22:FE4F)
ExpandedRooms_ExtDoorPtrs     = $22FE50  ; 16 x 24-bit door ptrs ($22:FE50..$22:FE7F)
ExpandedRooms_ExtSpritePtrs   = $09EC00  ; 16 x 16-bit Bank-$09 sprite ptrs ($09:EC00..$09:EC1F)
ExpandedRooms_ExtMessageIds   = $0FFEF0  ; 16 x 16-bit room message IDs ($0F:FEF0..$0F:FF0F)

pushpc

;------------------------------------------------------------------------------
; OOSR v2 Core Dispatchers ($6C:A800..$6C:AFFF, 0 bytes in Bank $2C/$2B)
;------------------------------------------------------------------------------
org $6CA800 ; @manifest-org-bank=$6C

;------------------------------------------------------------------------------
; ExpandedRooms_LoadSpritePtr
; Hooked at $09:C29A replacing `STA $00 : LDA $048E` (5 bytes), preserving
; $09:C297..$09:C299 (`LDA.w $D2B2,Y` operand `read2($09C298) == $D2B2`).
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
  CMP.w #!OOSR2_EXT_BASE
  BCS .v2
  SEC
  SBC.w #!EXPANDED_ROOMS_BASE
  ASL
  TAX
  LDA.l ExpandedRooms_SpritePtrs,X
  BRA .store
.v2
  SEC
  SBC.w #!OOSR2_EXT_BASE
  ASL
  TAX
  LDA.l ExpandedRooms_ExtSpritePtrs,X
.store
  STA.b $00
  PLX
  LDA.l $7E048E
.done
  RTL
}

;------------------------------------------------------------------------------
; ExpandedRooms_LoadSpriteYBase
; Hooked at $09:C29F replacing `LSR A : LSR A : LSR A : SEP #$30 : AND.b #$FE :
; STA.w $0FB1` (10 bytes). Preserves $09:C2A9+ verbatim.
; Entry: M=16 X=16, A = 16-bit $048E, DBR = $09 (mirrored WRAM).
; Exit:  M=8 X=8, $0FB1 = room Y-base high byte, X/Y/DBR intact.
; For $0128..$014F, masks room ID to low byte (`AND.w #$00FF` -> $04/$06/$08)
; and preserves bit 5 (`$20`) from BG1 VScroll hi `$7E:0021` so both `<$0100`
; spiral stairs (`$21=$04..$09`) and `$2x` entrance/door rooms match camera.
;------------------------------------------------------------------------------
ExpandedRooms_LoadSpriteYBase:
{
  CMP.w #!EXPANDED_ROOMS_BASE
  BCC .vanilla
  CMP.w #!EXPANDED_ROOMS_END
  BCS .vanilla
  AND.w #$00FF
  LSR #3
  SEP #$30
  AND.b #$FE
  STA.l $7E0FB1
  LDA.l $7E0021
  AND.b #$20
  ORA.l $7E0FB1
  STA.l $7E0FB1
  RTL
.vanilla
  LSR #3
  SEP #$30
  AND.b #$FE
  STA.l $7E0FB1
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
  CMP.w #!OOSR2_EXT_BASE
  BCS .v2
  SEC
  SBC.w #!EXPANDED_ROOMS_BASE
  ASL
  TAX
  LDA.l ExpandedRooms_MessageIds,X
  PLX
  RTL
.v2
  SEC
  SBC.w #!OOSR2_EXT_BASE
  ASL
  TAX
  LDA.l ExpandedRooms_ExtMessageIds,X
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
; Hooked at $02:E60B replacing `LDA $A0 : CMP.w #$0124` (5 bytes).
; Preserves $0124..$0127 and >= $0150 (incl. OW sentinel $0151) skip behavior
; while applying standard -$0010 doorway Y adjust to $0128..$014F.
; Entry/Exit: M=16 X=8; Carry clear for $0000..$0123 & $0128..$014F.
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
; OOSR2_LoadHeaderPtr ($01:B5DC, replaces `LDA.l $228000,X`)
; Entry: M=16 X=16, X = room*2. Exit: A = 16-bit Bank-$22 ptr; X/Y/DBR intact.
;------------------------------------------------------------------------------
OOSR2_LoadHeaderPtr:
{
  CPX.w #(!OOSR2_EXT_BASE*2)
  BCC .base_v1
  CPX.w #(!EXPANDED_ROOMS_END*2)
  BCS .oob
  LDA.l ExpandedRooms_ExtHeaderPtrs-(!OOSR2_EXT_BASE*2),X
  RTL
.oob
  LDA.w #$0000
  RTL
.base_v1
  LDA.l $228000,X
  RTL
}

;------------------------------------------------------------------------------
; OOSR2_SelectObjects (post-hook at $01:8846 after D4Water_SelectObjects)
; Entry: M=16 X=16, X = room*3 ($0110). Overrides $B7/$B8 only for $0140..$014F;
; preserves X/Y/DBR/P. (Leaves $50:8000 bit-identical for Yaze & gen_wall_profiles.)
;------------------------------------------------------------------------------
OOSR2_SelectObjects:
{
  CPX.w #(!OOSR2_EXT_BASE*3)
  BCC .done
  CPX.w #(!EXPANDED_ROOMS_END*3)
  BCS .done
  LDA.l ExpandedRooms_ExtObjPtrs-(!OOSR2_EXT_BASE*3)+1,X : STA.b $B8
  LDA.l ExpandedRooms_ExtObjPtrs-(!OOSR2_EXT_BASE*3),X   : STA.b $B7
.done
  RTL
}

;------------------------------------------------------------------------------
; OOSR2_PostSelectObjects (hooked at $01:8751 right after D4Water_SelectObjects)
; Entry: M=16 X=16, X = room*3. Overrides $B7/$B8 for $0140..$014F, then replays
; vanilla `LDA.b $AD : STA.w $0428` (5 bytes at $01:8751..$01:8755).
;------------------------------------------------------------------------------
OOSR2_PostSelectObjects:
{
  CPX.w #(!OOSR2_EXT_BASE*3)
  BCC .replay
  CPX.w #(!EXPANDED_ROOMS_END*3)
  BCS .replay
  LDA.l ExpandedRooms_ExtObjPtrs-(!OOSR2_EXT_BASE*3)+1,X : STA.b $B8
  LDA.l ExpandedRooms_ExtObjPtrs-(!OOSR2_EXT_BASE*3),X   : STA.b $B7
.replay
  LDA.b $AD
  STA.w $0428
  RTL
}

;------------------------------------------------------------------------------
; OOSR2_LoadDoorPtr ($01:B6C5 & $01:B7F7, preserves `$01:B6CB..$01:B6D0` bytes)
; Entry: M=16 X=16, X = room*3 ($A0*3 or $0E*3). Sets $B7/$B8; X/Y/DBR intact.
;------------------------------------------------------------------------------
OOSR2_LoadDoorPtr:
{
  CPX.w #(!OOSR2_EXT_BASE*3)
  BCC .base_v1
  CPX.w #(!EXPANDED_ROOMS_END*3)
  BCS .base_v1
  LDA.l ExpandedRooms_ExtDoorPtrs-(!OOSR2_EXT_BASE*3)+1,X : STA.b $B8
  LDA.l ExpandedRooms_ExtDoorPtrs-(!OOSR2_EXT_BASE*3),X   : STA.b $B7
  RTL
.base_v1
  LDA.l $1F83C1,X : STA.b $B8
  LDA.l $1F83C0,X : STA.b $B7
  RTL
}

;------------------------------------------------------------------------------
; OOSR2_LoadPotPtr ($01:E6B4, preserves `$01:E6C1..$01:E6C9` for sky_pit_damage)
; Entry: M=16 X=16. Replays $0B9C mask, sets $00 = Bank-$5C pot ptr or #$FFFE.
;------------------------------------------------------------------------------
OOSR2_LoadPotPtr:
{
  LDA.l $7E0B9C : AND.w #$FF00 : STA.l $7E0B9C
  LDA.b $A0
  CMP.w #!OOSR2_EXT_BASE
  BCS .ext_empty
  ASL A
  TAX
  LDA.l $01DB69,X
  STA.b $00
  RTL
.ext_empty
  LDA.w #$FFFE
  STA.b $00
  RTL
}

;------------------------------------------------------------------------------
; OOSR2_ReadRoomFlags (replaces `LDA.l $7EF000,X` across 10 read sites)
; Entry: M=16 X=16, X = room*2. Exit: A = 16-bit flags; X/Y/DBR intact.
;------------------------------------------------------------------------------
OOSR2_ReadRoomFlags:
{
  CPX.w #(!OOSR2_EXT_BASE*2)
  BCC .base_v1
  CPX.w #(!EXPANDED_ROOMS_END*2)
  BCS .oob
  CPX.w #($014F*2)
  BEQ .room_14f
  LDA.l ExtendedRoomFlags_140-(!OOSR2_EXT_BASE*2),X
  RTL
.room_14f
  LDA.l ExtendedRoomFlags_14F
  RTL
.oob
  LDA.w #$0000
  RTL
.base_v1
  LDA.l $7EF000,X
  RTL
}

;------------------------------------------------------------------------------
; OOSR2_WriteRoomFlags (replaces `STA.l $7EF000,X` across 3 write sites)
; Entry: M=16 X=16, A = 16-bit flags, X = room*2. Preserves A/X/Y/DBR.
;------------------------------------------------------------------------------
OOSR2_WriteRoomFlags:
{
  CPX.w #(!OOSR2_EXT_BASE*2)
  BCC .base_v1
  CPX.w #(!EXPANDED_ROOMS_END*2)
  BCS .done
  CPX.w #($014F*2)
  BEQ .room_14f
  STA.l ExtendedRoomFlags_140-(!OOSR2_EXT_BASE*2),X
  RTL
.room_14f
  STA.l ExtendedRoomFlags_14F
  RTL
.base_v1
  STA.l $7EF000,X
.done
  RTL
}

;------------------------------------------------------------------------------
; ExpandedRooms_SyncRoomCopy
; Hooked at $02:8A6F, $02:8CF5, $02:9202, $02:9431 replacing M=8
; `LDA.b $A0 : STA.w $048E` (5 bytes: A5 A0 8D 8E 04), which truncated
; high byte $A1 when transitioning into expanded rooms >= $0100/$0128.
; Entry/Exit: M=8, X preserved, $048E/$048F = $A0/$A1, A(low) = $A0 (N/Z set).
;------------------------------------------------------------------------------
ExpandedRooms_SyncRoomCopy:
{
  PHP : REP #$20
  LDA.b $A0 : STA.l $7E048E
  PLP
  LDA.b $A0
  RTL
}

;------------------------------------------------------------------------------
; OOSR_ResolveCardinalDoor & OOSR_DoorOverrides ($6C:A800..$6C:AFFF slice)
; Hooked at the 4 unhooked Bank $02 cardinal door scroll sites:
;   East  $02:B67E (dir=0), West $02:B71F (dir=1),
;   South $02:B7C8 (dir=2), North $02:B869 (dir=3).
; Preserves $02:B670/$02:B711 (StraightUp/Down).
; Entry: M=8 X=8 D=$0000 DBR=$02, A(low) = dir (0=E, 1=W, 2=S, 3=N).
; Exit:  M=8 X=8 D=$0000 DBR=$02 preserved, X/Y/P preserved.
;------------------------------------------------------------------------------
!OOSR_DOOR_EAST       = $00
!OOSR_DOOR_WEST       = $01
!OOSR_DOOR_SOUTH      = $02
!OOSR_DOOR_NORTH      = $03
!OOSR_DOOR_QUAD_HI    = $04 ; Lower (E/W $AA!=0) or Right (N/S $A9!=0)
!OOSR_DOOR_ANY_QUAD   = $80 ; Wildcard quadrant half (centered N1/S7 doors)

; 7-byte records: dw src_room16 : db dir_quad : dw dst_room16 : dw flags
; Terminated by dw $FFFF. Pre-populated >= $0128 entries auto-activate once staged in Bank $22.
OOSR_DoorOverrides:
  dw $012A : db !OOSR_DOOR_EAST                      : dw $0038 : dw $0000 ; 0x12A E6 Upper -> 0x038 W0
  dw $0038 : db !OOSR_DOOR_WEST                      : dw $012A : dw $0000 ; 0x038 W0 Upper -> 0x12A E6 (keeps W2->0x037)
  dw $0147 : db !OOSR_DOOR_NORTH                     : dw $0148 : dw $0000 ; 0x147 N0 Shutter -> 0x148 S6 Vault
  dw $0148 : db !OOSR_DOOR_SOUTH                     : dw $0147 : dw $0000 ; 0x148 S6 Door -> 0x147 N0 Gallery
  dw $0030 : db !OOSR_DOOR_NORTH|!OOSR_DOOR_ANY_QUAD : dw $012C : dw $0000 ; 0x030 N1 Curtain -> 0x12C S7 Shutter (LW Ganondorf)
  dw $012C : db !OOSR_DOOR_SOUTH|!OOSR_DOOR_ANY_QUAD : dw $0030 : dw $0000 ; 0x12C S7 Shutter -> 0x030 N1 Curtain
  ; 9 reserved expansion slots + terminator (65 bytes)
  fillbyte $FF : fill 65

OOSR_ResolveCardinalDoor:
{
  PHP : PHB : PHK : PLB
  REP #$30 : PHX : PHY
  AND.w #$0003 : STA.b $02          ; $02 = dir (0..3)

  LDX.w #$0000
  CMP.w #$0002 : BCS .ns_quad
  LDA.b $AA : AND.w #$00FF : BRA .chk_q
.ns_quad
  LDA.b $A9 : AND.w #$00FF
.chk_q
  BEQ +
  LDX.w #$0004
+
  TXA : ORA.b $02 : STA.b $00       ; $00 = dir_quad (dir | $00/$04)

  LDX.w #$0000
.scan
  LDA.w OOSR_DoorOverrides,X
  CMP.w #$FFFF : BEQ .unmatched
  CMP.b $A0 : BNE .next
  LDA.w OOSR_DoorOverrides+2,X
  AND.w #$00FF
  BIT.w #!OOSR_DOOR_ANY_QUAD : BNE .any_quad
  CMP.b $00 : BEQ .matched
.next
  TXA : CLC : ADC.w #$0007 : TAX
  BRA .scan
.any_quad
  AND.w #$0003 : CMP.b $02 : BNE .next

.matched
  LDA.w OOSR_DoorOverrides+3,X      ; 16-bit dst_room
  CMP.w #!EXPANDED_ROOMS_BASE : BCC .apply_override
  PHA
  PHX
  CMP.w #!OOSR2_EXT_BASE : BCS .chk_v2_hdr
    ASL A : TAX
    LDA.l $228000,X                 ; Bank $22 staging gate for v1 $0128..$013F
    BRA .chk_hdr_done
.chk_v2_hdr
  SEC : SBC.w #!OOSR2_EXT_BASE
  ASL A : TAX
  LDA.l ExpandedRooms_ExtHeaderPtrs,X ; Bank $22 staging gate for v2 $0140..$014F
.chk_hdr_done
  PLX
  CMP.w #$8000
  PLA
  BCC .unmatched

.apply_override
  STA.b $04                         ; $04 = 16-bit dst_room
  LDA.l $7E048E : STA.b $A2         ; 16-bit old room ($048E/$048F)
  LDY.b $02                         ; dir bias (0=E, 1=W, 2=S, 3=N)
  JSR OOSR_DoorAdjustCamera
  REP #$20
  LDA.b $04 : STA.b $A0             ; full 16-bit $A0/$A1 (clears $A1 when dst < $0100)
  REP #$30 : PLY : PLX : PLB : PLP
  RTL

.unmatched
  SEP #$20
  LDA.l $7E048E : CMP.b $A0 : BEQ .unmatched_step
  STA.b $A2                         ; preserve $A3; old room lo -> $A2 (8-bit write)
  REP #$20
  LDA.b $A0 : AND.w #$00FF : STA.b $04
  LDY.w #$0004                      ; dir=4 => zero directional bias (vanilla AdjustCameraArbitrary)
  JSR OOSR_DoorAdjustCamera
  SEP #$20
.unmatched_step
  ; Preserve $A1 for vanilla $0100..$0127 caves; clear $A1 if leaving $0128..$014F unmatched.
  LDA.b $02
  BEQ .step_east
  CMP.b #$01 : BEQ .step_west
  CMP.b #$02 : BEQ .step_south
  LDA.b $A0 : SEC : SBC.b #$10 : STA.b $A0
  BRA .done_unmatched
.step_east
  INC.b $A0
  BRA .done_unmatched
.step_west
  DEC.b $A0
  BRA .done_unmatched
.step_south
  LDA.b $A0 : CLC : ADC.b #$10 : STA.b $A0
.done_unmatched
  REP #$30 : PLY : PLX : PLB : PLP
  RTL
}

; Adjusts $23/$E3/$0609..$060F and $21/$E9/$0601..$0607 from $A2 (old) to $04 (dst).
; Entry: M=16 X=16 DBR=$6C, $02 = dir (0=E, 1=W, 2=S, 3=N, 4=none), $04 = dst, $A2 = old.
OOSR_DoorAdjustCamera:
{
  LDA.b $A2 : AND.w #$000F : STA.b $06
  LDA.b $04 : AND.w #$000F : SEC : SBC.b $06
  LDY.b $02
  CPY.w #$0000 : BNE + : DEC A : BRA .dx_ready
+ CPY.w #$0001 : BNE .dx_ready : INC A
.dx_ready
  ASL A
  SEP #$20
  STA.b $06
  BEQ .skip_dx
  CLC : LDA.b $23 : ADC.b $06 : STA.b $23
  CLC : LDA.b $E3 : ADC.b $06 : STA.b $E3
  CLC : LDA.l $7E0609 : ADC.b $06 : STA.l $7E0609
  CLC : LDA.l $7E060B : ADC.b $06 : STA.l $7E060B
  CLC : LDA.l $7E060D : ADC.b $06 : STA.l $7E060D
  CLC : LDA.l $7E060F : ADC.b $06 : STA.l $7E060F
.skip_dx
  REP #$20
  LDA.b $A2 : AND.w #$00F0 : LSR #4 : STA.b $06
  LDA.b $04 : AND.w #$00F0 : LSR #4 : SEC : SBC.b $06
  LDY.b $02
  CPY.w #$0002 : BNE + : DEC A : BRA .dy_ready
+ CPY.w #$0003 : BNE .dy_ready : INC A
.dy_ready
  ASL A
  SEP #$20
  STA.b $06
  BEQ .skip_dy
  CLC : LDA.b $21 : ADC.b $06 : STA.b $21
  CLC : LDA.b $E9 : ADC.b $06 : STA.b $E9
  CLC : LDA.l $7E0601 : ADC.b $06 : STA.l $7E0601
  CLC : LDA.l $7E0603 : ADC.b $06 : STA.l $7E0603
  CLC : LDA.l $7E0605 : ADC.b $06 : STA.l $7E0605
  CLC : LDA.l $7E0607 : ADC.b $06 : STA.l $7E0607
.skip_dy
  REP #$20
  RTS
}

; Allow upper-half South Fancy Exit Doors (TILETYPE $8E at S pos=0, e.g. $0147
; Wind-Bell Gallery NW quad) to trigger PrepForOverworldExit cleanly while
; preserving 100% vanilla behavior for lower-half exits and intra-room doors.
; Entry from $02:B79A: M=8, X=8, DBR=$02, $AA already toggled by EOR #$02.
OOSR_CheckNorthHalfSouthExit:
{
  LDA.b $AA : BEQ .lower_half
  LDA.w $0114 : CMP.b #$8E : BEQ .exit_ow
    JML $02B7FA ; intra-room north-half -> south-half scroll (.continue)
.exit_ow
  JML $02B7A3   ; STA.b $A2 -> CMP #$8E -> PrepForOverworldExit
.lower_half
  JML $02B79E   ; vanilla lower-half South exit / inter-room transition
}

;------------------------------------------------------------------------------
; OOSR_NextDoorPartner (called in loop from $01:B744 in Underworld_LoadDoors)
; Entry: M=16 X=16, Y = iterator (0 = vanilla South $A0+$10, 1+ = OOSR_DoorOverrides row Y-1).
; Exit:  M=16 X=16, DBR preserved.
;        C=1: A = Underworld_CheckAdjacentRoomsForOpenDoors dir offset ($0000 S/$000C N/$0018 E/$0024 W),
;             X = partner room ID, Y = next iterator index.
;        C=0: iteration complete.
;------------------------------------------------------------------------------
OOSR_DirToDoorCheckOff:
  dw $0018 ; !OOSR_DOOR_EAST  (0) -> East adjacent check
  dw $0024 ; !OOSR_DOOR_WEST  (1) -> West adjacent check
  dw $0000 ; !OOSR_DOOR_SOUTH (2) -> South adjacent check
  dw $000C ; !OOSR_DOOR_NORTH (3) -> North adjacent check

OOSR_NextDoorPartner:
{
  PHB : PHK : PLB
  TYA : BNE .scan_overrides
  ; Step 0: vanilla South neighbor ($A0 + $10 < $0140)
  INY                                ; next step = 1 (first override row)
  LDA.b $A0 : CLC : ADC.w #$0010 : TAX
  CMP.w #$0140 : BCS .scan_overrides
  LDA.w #$0000                       ; South door check offset
  PLB : SEC : RTL

.scan_overrides
  ; Byte offset X = (Y - 1) * 7 = (Y - 1) * 8 - (Y - 1)
  TYA : DEC A : STA.b $00
  ASL #3 : SEC : SBC.b $00 : TAX
.loop
  LDA.w OOSR_DoorOverrides,X
  CMP.w #$FFFF : BEQ .done
  INY                                ; advance Y past this row for next call
  CMP.b $A0 : BNE .next
  ; Matched src_room == $A0; enforce Bank $22 staging guard when dst >= $0128
  LDA.w OOSR_DoorOverrides+3,X       ; 16-bit dst_room
  CMP.w #!EXPANDED_ROOMS_BASE : BCC .yield
  PHA
  PHX
  CMP.w #!OOSR2_EXT_BASE : BCS .chk_v2_hdr
    ASL A : TAX
    LDA.l $228000,X
    BRA .chk_hdr_done
.chk_v2_hdr
  SEC : SBC.w #!OOSR2_EXT_BASE
  ASL A : TAX
  LDA.l ExpandedRooms_ExtHeaderPtrs,X
.chk_hdr_done
  PLX
  CMP.w #$8000
  PLA
  BCC .next
.yield
  PHA                                ; save dst_room
  LDA.w OOSR_DoorOverrides+2,X : AND.w #$0003 : ASL A : TAX
  LDA.w OOSR_DirToDoorCheckOff,X     ; A = dir offset ($0000/$000C/$0018/$0024)
  PLX                                ; X = dst_room
  PLB : SEC : RTL
.next
  TXA : CLC : ADC.w #$0007 : TAX
  BRA .loop
.done
  PLB : CLC : RTL
}

OOSR2_Bank6C_End:
print "OOSR2 Core Bank6C Free Space ($6CB000): ", dec($6CB000-OOSR2_Bank6C_End), " bytes"
assert pc() <= $6CB000, "OOSR2 Core exceeded $6C:A800..$6C:AFFF slice"

;------------------------------------------------------------------------------
; OOSS v1 — 16-Bit OOSR Forward-Stair & Return-Stair/Warp Hook ($6C:9E00..$6C:9FFF)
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
  CMP.w #!OOSR2_EXT_BASE : BCS .chk_v2_hdr
    ASL A : TAX
    LDA.l $228000, X
    BRA .got_hdr_ptr
.chk_v2_hdr
  SEC : SBC.w #!OOSR2_EXT_BASE
  ASL A : TAX
  LDA.l ExpandedRooms_ExtHeaderPtrs, X
.got_hdr_ptr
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
  STZ.b $A1                   ; clear stale high byte when returning from $0128..$014F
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
  dw $00F7 : db $01 : dw $012E ; Wind Tribe 1F -> 2F (0x0F7 stair0 -> 0x12E)
  dw $012E : db $01 : dw $013B ; Wind Tribe 2F -> 3F (0x12E stair0 -> 0x13B; preserves stair1 $F7)
  dw $013B : db $01 : dw $012E ; Wind Tribe 3F -> 2F (0x13B stair0 -> 0x12E)
  dw $013B : db $00 : dw $012E ; Wind Tribe 3F hole -> 2F (0x13B hole -> 0x12E safety)
  dw $00CC : db $02 : dw $012F ; Glacia Fire Rod Gallery (0x0CC stair1 -> 0x12F)
  dw $00BB : db $01 : dw $012F ; Glacia Maiden Threshold (0x0BB stair0 -> 0x12F)
  dw $0028 : db $01 : dw $012A ; Zora Temple Entrance (0x028 stair0 0x139@(30,34) -> 0x12A Rotunda)
  dw $012A : db $00 : dw $012B ; 0x12A Rotunda holewarp chute -> 0x12B Main Drain (when staged)
  dw $0134 : db $00 : dw $0130 ; Jabu-Jabu Sanctuary warp pad (0x134 0xFCA -> 0x130 Entry Gullet)
  ; 4 reserved expansion slots + terminator (22 bytes)
  fillbyte $FF : fill 22

OOSR_Stairs_Bank6C_End:
print "OOSR Stairs Bank6C Free Space ($6CA000): ", dec($6CA000-OOSR_Stairs_Bank6C_End), " bytes"
assert pc() <= $6CA000, "OOSR 16-bit stair hooks exceeded $6C:9E00..$6C:9FFF slice"

;------------------------------------------------------------------------------
; Runtime hooks & conditional initialization of fixed metadata/tables
;------------------------------------------------------------------------------

assert read2($09C298) == $D2B2, "Room sprite table operand at $09:C298 moved"
assert read4($09C29A) == $8EAD0085 && read1($09C29E) == $04, "Underworld_LoadSprites hook bytes at $09:C29A moved"
org $09C29A ; @hook module=Dungeons name=ExpandedRooms_LoadSpritePtr kind=jsl target=ExpandedRooms_LoadSpritePtr expected_m=16 expected_x=16 expected_exit_m=16 expected_exit_x=16 protected_size=5
  JSL ExpandedRooms_LoadSpritePtr : NOP
assert pc() == $09C29F

assert read4($09C29F) == $E24A4A4A && read4($09C2A3) == $8DFE2930 && read2($09C2A7) == $0FB1, "Underworld_LoadSprites Y-base bytes at $09:C29F moved"
org $09C29F ; @hook module=Dungeons name=ExpandedRooms_LoadSpriteYBase kind=jsl target=ExpandedRooms_LoadSpriteYBase expected_m=16 expected_x=16 expected_exit_m=8 expected_exit_x=8 protected_size=10
  JSL ExpandedRooms_LoadSpriteYBase : NOP #6
assert pc() == $09C2A9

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

; Initialize fixed Bank $09 expanded sprite pointers ($09:EABC..$09:EAEB, editor-writable)
; + shared empty list ($09:EAEC..$09:EAED, protected) only if uninitialized, so editor edits persist.
if read2($09EABC) == $0000 && read2($09EAEC) == $0000
  assert read4($09EAEC) == $00000000, "Unexpected data at $09:EAEC before expanded sprite init"
  org $09EABC ; one-time seed for editor-writable OOSR v1 sprite pointer table ($09:EABC..$09:EAEB)
    !er_i = 0
    while !er_i < !EXPANDED_ROOMS_COUNT
      dw ExpandedRooms_EmptySpriteList
      !er_i #= !er_i+1
    endwhile
    assert pc() == $09EAEC
  org $09EAEC ; @hook module=Dungeons name=ExpandedRooms_EmptySpriteListInit kind=data expected_m=none expected_x=none protected_size=2
    db $00, $FF
    assert pc() == $09EAEE
endif

; Initialize Bank $09 v2 extended sprite pointers ($09:EC00..$09:EC1F, editor-writable) if empty.
if read2($09EC00) == $0000
  org $09EC00 ; one-time seed for editor-writable OOSR v2 sprite pointer table ($09:EC00..$09:EC1F)
    !er_i = 0
    while !er_i < !OOSR2_EXT_COUNT
      dw ExpandedRooms_EmptySpriteList
      !er_i #= !er_i+1
    endwhile
    assert pc() == $09EC20
endif

; Initialize or upgrade discoverable OOSR v2 metadata header ($0F:FE80..$0F:FE9F)
; while preserving existing v1 room message IDs ($0F:FEA0..$0F:FECF) and OOSG ($0F:FED0..$0F:FEEF).
if read4(!OOSR_META_ADDR) != $52534F4F || read2(!OOSR_META_ADDR+4) < !OOSR_VERSION
  !er_had_v1 = 0
  if read4(!OOSR_META_ADDR) == $52534F4F
    !er_had_v1 = 1
  else
    assert read4(!OOSR_META_ADDR) == $FFFFFFFF && read4($0FFEA0) == $FFFFFFFF && read4($0FFECC) == $FFFFFFFF, "Unexpected data in $0F:FE80..$0F:FECF before OOSR init"
  endif
  org !OOSR_META_ADDR ; @hook module=Dungeons name=ExpandedRooms_MetadataInit kind=data expected_m=none expected_x=none protected_size=32
    db "OOSR"                              ; +0x00: fixed discoverable magic
    dw !OOSR_VERSION                       ; +0x04: schema version ($0002)
    dw !OOSR_ROOM_COUNT                    ; +0x06: total room capacity ($0150 = 336)
    dl ExpandedRooms_SpritePtrs   : db $00 ; +0x08: Bank-$09 v1 sprite ptrs ($09EABC)
    dl ExpandedRooms_MessageIds   : db $00 ; +0x0C: Bank-$0F v1 message IDs ($0FFEA0)
    dw !OOSR_ENT_COUNT                     ; +0x10: regular entrance capacity ($00FF = 255)
    dw !OOSR2_EXT_BASE                     ; +0x12: v2 room base ($0140)
    dl ExpandedRooms_ExtHeaderPtrs : db $00 ; +0x14: Bank-$22 v2 hdr ptrs ($22FE00; obj=+$20, door=+$50)
    dl ExpandedRooms_ExtSpritePtrs : db $00 ; +0x18: Bank-$09 v2 sprite ptrs ($09EC00)
    dl ExpandedRooms_ExtMessageIds : db $00 ; +0x1C: Bank-$0F v2 message IDs ($0FFEF0)
    assert pc() == $0FFEA0

  if !er_had_v1 == 0
    org $0FFEA0 ; @hook module=Dungeons name=ExpandedRooms_MessageIdsInit kind=data expected_m=none expected_x=none protected_size=48
      !er_i = 0
      while !er_i < !EXPANDED_ROOMS_COUNT
        dw $0000
        !er_i #= !er_i+1
      endwhile
      assert pc() == $0FFED0
  endif
endif

; Initialize Bank $0F v2 message table ($0F:FEF0..$0F:FF0F, strictly past OOSG $0F:FED0..$0F:FEEF).
if read4($0FFEF0) == $FFFFFFFF
  assert read4($0FFF0C) == $FFFFFFFF, "Unexpected data in $0F:FEF0..$0F:FF0F before OOSR v2 message init"
  org $0FFEF0 ; @hook module=Dungeons name=ExpandedRooms_ExtMessageIdsInit kind=data expected_m=none expected_x=none protected_size=32
    !er_i = 0
    while !er_i < !OOSR2_EXT_COUNT
      dw $0000
      !er_i #= !er_i+1
    endwhile
    assert pc() == $0FFF10
endif

;------------------------------------------------------------------------------
; OOSR v2 Room Header / Door / Pot / Saved Room-Flag Hooks ($01/$02)
;------------------------------------------------------------------------------
assert read2($018751) == $ADA5 && read3($018753) == $04288D, "RoomLoad post-SelectObjects bytes at $01:8751 moved"
org $018751 ; @hook module=Dungeons name=OOSR2_PostSelectObjects kind=jsl target=OOSR2_PostSelectObjects expected_m=16 expected_x=16 expected_exit_m=16 expected_exit_x=16 protected_size=5
  JSL OOSR2_PostSelectObjects : NOP
assert pc() == $018756

assert read4($01B5DC) == $228000BF, "RoomHeader_RoomToPointer lookup at $01:B5DC moved"
org $01B5DC ; @hook module=Dungeons name=OOSR2_LoadHeaderPtr kind=jsl target=OOSR2_LoadHeaderPtr expected_m=16 expected_x=16 expected_exit_m=16 expected_exit_x=16 protected_size=4
  JSL OOSR2_LoadHeaderPtr
assert pc() == $01B5E0

assert read4($01B6C5) == $1F83C1BF && read4($01B6CB) == $1F83C0BF, "RoomData_DoorDataPointers lookup at $01:B6C5 moved"
org $01B6C5 ; @hook module=Dungeons name=OOSR2_LoadDoorPtr_1 kind=jsl target=OOSR2_LoadDoorPtr expected_m=16 expected_x=16 expected_exit_m=16 expected_exit_x=16 protected_size=6
  JSL OOSR2_LoadDoorPtr
  db $80, $06 ; BRA $01:B6D1 (leaves $01:B6CB..$01:B6D0 intact for d6_chu_gate_97/sky_pit_damage)
assert pc() == $01B6CB

; Partner-door lookup at Underworld_LoadDoors tail ($01:B744..$01:B755):
; checks vanilla South neighbor ($A0+$10) plus any OOSR_DoorOverrides partners for $A0.
assert read4($01B744) == $6918A0A5 && read4($01B752) == $B7592000, "Underworld_LoadDoors South partner check at $01:B744 moved"
org $01B744 ; @hook module=Dungeons name=OOSR_CheckAdjacentDoors kind=jsl target=OOSR_NextDoorPartner expected_m=16 expected_x=16 expected_exit_m=16 expected_exit_x=16 protected_size=18
  LDY.w #$0000
.oosr_adj_loop
  JSL OOSR_NextDoorPartner
  BCC .oosr_adj_done
  PHY
  JSR $B759 ; Underworld_CheckAdjacentRoomsForOpenDoors
  PLY
  BRA .oosr_adj_loop
.oosr_adj_done
  NOP #2
assert pc() == $01B756

assert read4($01B7F7) == $1F83C1BF && read4($01B7FD) == $1F83C0BF, "RoomData_DoorDataPointers lookup at $01:B7F7 moved"
org $01B7F7 ; @hook module=Dungeons name=OOSR2_LoadDoorPtr_2 kind=jsl target=OOSR2_LoadDoorPtr expected_m=16 expected_x=16 expected_exit_m=16 expected_exit_x=16 protected_size=6
  JSL OOSR2_LoadDoorPtr
  db $80, $06 ; BRA $01:B803
assert pc() == $01B7FD

assert read4($01E6B4) == $290B9CAD && read3($01E6C2) == $01DB69, "RevealPotItem lookup at $01:E6B4 moved"
org $01E6B4 ; @hook module=Dungeons name=OOSR2_LoadPotPtr kind=jsl target=OOSR2_LoadPotPtr expected_m=16 expected_x=16 expected_exit_m=16 expected_exit_x=16 protected_size=6
  JSL OOSR2_LoadPotPtr
  db $80, $0D ; BRA $01:E6C7 (leaves $01:E6C1..$01:E6C9 intact for Core/patches & sky_pit_damage)
assert pc() == $01E6BA

; All 10 $7EF000,X room-flag read sites in Banks $01 and $02
assert read4($019B2C) == $7EF000BF, "Room flag read at $01:9B2C moved"
org $019B2C ; @hook module=Dungeons name=OOSR2_ReadRoomFlags_019B2C kind=jsl target=OOSR2_ReadRoomFlags expected_m=16 expected_x=16 expected_exit_m=16 expected_exit_x=16 protected_size=4
  JSL OOSR2_ReadRoomFlags
assert pc() == $019B30

assert read4($019D37) == $7EF000BF, "Room flag read at $01:9D37 moved"
org $019D37 ; @hook module=Dungeons name=OOSR2_ReadRoomFlags_019D37 kind=jsl target=OOSR2_ReadRoomFlags expected_m=16 expected_x=16 expected_exit_m=16 expected_exit_x=16 protected_size=4
  JSL OOSR2_ReadRoomFlags
assert pc() == $019D3B

assert read4($01A2ED) == $7EF000BF, "Room flag read at $01:A2ED moved"
org $01A2ED ; @hook module=Dungeons name=OOSR2_ReadRoomFlags_01A2ED kind=jsl target=OOSR2_ReadRoomFlags expected_m=16 expected_x=16 expected_exit_m=16 expected_exit_x=16 protected_size=4
  JSL OOSR2_ReadRoomFlags
assert pc() == $01A2F1

assert read4($01A38F) == $7EF000BF, "Room flag read at $01:A38F moved"
org $01A38F ; @hook module=Dungeons name=OOSR2_ReadRoomFlags_01A38F kind=jsl target=OOSR2_ReadRoomFlags expected_m=16 expected_x=16 expected_exit_m=16 expected_exit_x=16 protected_size=4
  JSL OOSR2_ReadRoomFlags
assert pc() == $01A393

assert read4($01B6D5) == $7EF000BF, "Room flag read at $01:B6D5 moved"
org $01B6D5 ; @hook module=Dungeons name=OOSR2_ReadRoomFlags_01B6D5 kind=jsl target=OOSR2_ReadRoomFlags expected_m=16 expected_x=16 expected_exit_m=16 expected_exit_x=16 protected_size=4
  JSL OOSR2_ReadRoomFlags
assert pc() == $01B6D9

assert read4($01B6E5) == $7EF000BF, "Room flag read at $01:B6E5 moved"
org $01B6E5 ; @hook module=Dungeons name=OOSR2_ReadRoomFlags_01B6E5 kind=jsl target=OOSR2_ReadRoomFlags expected_m=16 expected_x=16 expected_exit_m=16 expected_exit_x=16 protected_size=4
  JSL OOSR2_ReadRoomFlags
assert pc() == $01B6E9

assert read4($01B6F3) == $7EF000BF, "Room flag read at $01:B6F3 moved"
org $01B6F3 ; @hook module=Dungeons name=OOSR2_ReadRoomFlags_01B6F3 kind=jsl target=OOSR2_ReadRoomFlags expected_m=16 expected_x=16 expected_exit_m=16 expected_exit_x=16 protected_size=4
  JSL OOSR2_ReadRoomFlags
assert pc() == $01B6F7

assert read4($01B807) == $7EF000BF, "Room flag read at $01:B807 moved"
org $01B807 ; @hook module=Dungeons name=OOSR2_ReadRoomFlags_01B807 kind=jsl target=OOSR2_ReadRoomFlags expected_m=16 expected_x=16 expected_exit_m=16 expected_exit_x=16 protected_size=4
  JSL OOSR2_ReadRoomFlags
assert pc() == $01B80B

assert read4($02B8EB) == $7EF000BF && read4($02B8F2) == $7EF0009F, "SaveVisitedQuadrantFlags bytes at $02:B8EB moved"
org $02B8EB ; @hook module=Dungeons name=OOSR2_ReadRoomFlags_02B8EB kind=jsl target=OOSR2_ReadRoomFlags expected_m=16 expected_x=16 expected_exit_m=16 expected_exit_x=16 protected_size=4
  JSL OOSR2_ReadRoomFlags
assert pc() == $02B8EF
org $02B8F2 ; @hook module=Dungeons name=OOSR2_WriteRoomFlags_02B8F2 kind=jsl target=OOSR2_WriteRoomFlags expected_m=16 expected_x=16 expected_exit_m=16 expected_exit_x=16 protected_size=4
  JSL OOSR2_WriteRoomFlags
assert pc() == $02B8F6

assert read4($02B961) == $7EF0009F, "Room flag write at $02:B961 moved"
org $02B961 ; @hook module=Dungeons name=OOSR2_WriteRoomFlags_02B961 kind=jsl target=OOSR2_WriteRoomFlags expected_m=16 expected_x=16 expected_exit_m=16 expected_exit_x=16 protected_size=4
  JSL OOSR2_WriteRoomFlags
assert pc() == $02B965

assert read4($02C11E) == $7EF000BF && read4($02C125) == $7EF0009F, "Intraroom room flag bytes at $02:C11E moved"
org $02C11E ; @hook module=Dungeons name=OOSR2_ReadRoomFlags_02C11E kind=jsl target=OOSR2_ReadRoomFlags expected_m=16 expected_x=16 expected_exit_m=16 expected_exit_x=16 protected_size=4
  JSL OOSR2_ReadRoomFlags
assert pc() == $02C122
org $02C125 ; @hook module=Dungeons name=OOSR2_WriteRoomFlags_02C125 kind=jsl target=OOSR2_WriteRoomFlags expected_m=16 expected_x=16 expected_exit_m=16 expected_exit_x=16 protected_size=4
  JSL OOSR2_WriteRoomFlags
assert pc() == $02C129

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

; Ensure 16-bit $048E/$048F stays synchronized with $A0/$A1 across M=8 transitions
assert read4($028A6F) == $8E8DA0A5 && read1($028A73) == $04, "Door room-copy bytes at $02:8A6F moved"
org $028A6F ; @hook module=Dungeons name=ExpandedRooms_SyncRoomCopy_Door kind=jsl target=ExpandedRooms_SyncRoomCopy expected_m=8 expected_x=8 expected_exit_m=8 expected_exit_x=8 protected_size=5
  JSL ExpandedRooms_SyncRoomCopy : NOP
assert pc() == $028A74

assert read4($028CF5) == $8E8DA0A5 && read1($028CF9) == $04, "Warp room-copy bytes at $02:8CF5 moved"
org $028CF5 ; @hook module=Dungeons name=ExpandedRooms_SyncRoomCopy_Warp kind=jsl target=ExpandedRooms_SyncRoomCopy expected_m=8 expected_x=8 expected_exit_m=8 expected_exit_x=8 protected_size=5
  JSL ExpandedRooms_SyncRoomCopy : NOP
assert pc() == $028CFA

assert read4($029202) == $8E8DA0A5 && read1($029206) == $04, "Spiral stair room-copy bytes at $02:9202 moved"
org $029202 ; @hook module=Dungeons name=ExpandedRooms_SyncRoomCopy_Spiral kind=jsl target=ExpandedRooms_SyncRoomCopy expected_m=8 expected_x=8 expected_exit_m=8 expected_exit_x=8 protected_size=5
  JSL ExpandedRooms_SyncRoomCopy : NOP
assert pc() == $029207

assert read4($029431) == $8E8DA0A5 && read1($029435) == $04, "Straight stair room-copy bytes at $02:9431 moved"
org $029431 ; @hook module=Dungeons name=ExpandedRooms_SyncRoomCopy_Straight kind=jsl target=ExpandedRooms_SyncRoomCopy expected_m=8 expected_x=8 expected_exit_m=8 expected_exit_x=8 protected_size=5
  JSL ExpandedRooms_SyncRoomCopy : NOP
assert pc() == $029436

; 16-bit OOSR cardinal door scroll hooks (preserve $02:B670/$02:B711 StraightUp/Down)
assert read4($02B79A) == $5CD0AAA5, "South exit quadrant check at $02:B79A moved"
org $02B79A ; @hook module=Dungeons name=OOSR_CheckNorthHalfSouthExit kind=jml target=OOSR_CheckNorthHalfSouthExit expected_m=8 expected_x=8 expected_exit_m=8 expected_exit_x=8 protected_size=4
  JML OOSR_CheckNorthHalfSouthExit
assert pc() == $02B79E

assert read4($02B67E) == $C5048EAD && read2($02B68A) == $A0E6, "East door scroll bytes at $02:B67E moved"
org $02B67E ; @hook module=Dungeons name=OOSR_DoorScroll_East kind=jsl target=OOSR_ResolveCardinalDoor expected_m=8 expected_x=8 expected_exit_m=8 expected_exit_x=8 protected_size=14
  LDA.b #$00
  JSL OOSR_ResolveCardinalDoor
  NOP #8
assert pc() == $02B68C

assert read4($02B71F) == $C5048EAD && read2($02B72B) == $A0C6, "West door scroll bytes at $02:B71F moved"
org $02B71F ; @hook module=Dungeons name=OOSR_DoorScroll_West kind=jsl target=OOSR_ResolveCardinalDoor expected_m=8 expected_x=8 expected_exit_m=8 expected_exit_x=8 protected_size=14
  LDA.b #$01
  JSL OOSR_ResolveCardinalDoor
  NOP #8
assert pc() == $02B72D

assert read4($02B7C8) == $C5048EAD && read2($02B7D9) == $A085, "South door scroll bytes at $02:B7C8 moved"
org $02B7C8 ; @hook module=Dungeons name=OOSR_DoorScroll_South kind=jsl target=OOSR_ResolveCardinalDoor expected_m=8 expected_x=8 expected_exit_m=8 expected_exit_x=8 protected_size=19
  LDA.b #$02
  JSL OOSR_ResolveCardinalDoor
  NOP #13
assert pc() == $02B7DB

assert read4($02B869) == $C5048EAD && read2($02B87A) == $A085, "North door scroll bytes at $02:B869 moved"
org $02B869 ; @hook module=Dungeons name=OOSR_DoorScroll_North kind=jsl target=OOSR_ResolveCardinalDoor expected_m=8 expected_x=8 expected_exit_m=8 expected_exit_x=8 protected_size=19
  LDA.b #$03
  JSL OOSR_ResolveCardinalDoor
  NOP #13
assert pc() == $02B87C

pullpc

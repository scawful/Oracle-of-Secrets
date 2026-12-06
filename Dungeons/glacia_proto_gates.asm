; ==============================================================================
; Dungeons/glacia_proto_gates.asm — Glacia Estate (D5) Fire Rod Prototype ASM
; ==============================================================================
; Included inside Bank $6B (after Sprites/Objects/ice_block_gfx.asm, before
; Bank6B_FreeSpaceStart <= $6BC000).
;
; Contents:
;   1. Skylight fix at $01:A7D3 (check RMFLG0AD $7EF15A instead of vanilla $7EF0CA)
;   2. GlaciaProto_OnRoomLoad (called from RoomState_RestoreStarFloor, M16 X16):
;        - $00BB unsolved: copy y=53 curb across [14..17, 53]
;        - $00CC solved:   restore floor across [46..49, 36..43]
;        - $00DC if $00AF unsolved: seal Option B2 throat (44,36..39) & stair (52..55,36..39)
;   3. GlaciaProto_IsRoom / GlaciaProto_Main (CustomTag tag1/2=$39):
;        - $00CC: unlit brazier (51,46) -> lightable bit in $0540/$8000 opens gate
;        - $00BB: floor latch 0x011F (20,50) (TileType $3B) -> marks solved & opens [14..17, 53]
;        - $012F: Option B1 AND-gate ($0642 != 0 && ($0540 & $8000) != 0) -> N6 (14,36) 0x38
;   4. Policy A Universal Fire Rod ($02) IceBlock Reset + Link-at-Spawn Guard:
;        - IceBlock_CheckFireRodReset_Long
;        - IceBlock_LinkAtSpawn_Long
; ==============================================================================

pushpc
assert read4($01A7D3) == $7EF0CAAF, "Skylight check at $01:A7D3 moved"
org $01A7D3 ; @hook module=Dungeons name=GlaciaProto_Skylight0AD kind=patch expected_m=16 expected_x=16 protected_size=4
  LDA.l RMFLG0AD
assert pc() == $01A7D7

assert read4($01BE31) == $600200EE, "Underworld_LoadDoorAttribute exit at $01:BE31 moved"
assert read1($01BE16) == $60, "Bank $01 RTS trampoline at $01:BE16 moved"
org $01BE31 ; @hook module=Dungeons name=GlaciaProto_AfterColLoad kind=jml target=GlaciaProto_AfterColLoad expected_m=16 expected_x=16 expected_exit_m=16 expected_exit_x=16 protected_size=4
  JML GlaciaProto_AfterColLoad
assert pc() == $01BE35
pullpc

; ------------------------------------------------------------------------------
; Room Load Hook (M16, X16 on entry from RoomState_RestoreStarFloor, DBR=LowRAM)
; Runs after objects/doors populate $7E2000 and before Underworld_BuildAttributes.
; ------------------------------------------------------------------------------
GlaciaProto_OnRoomLoad:
{
  LDA.b $A1 : AND.w #$00FF : BNE .done
  LDA.b $A0
  CMP.w #$00BB : BEQ .load_bb
  CMP.w #$00CC : BEQ .load_cc
  CMP.w #$00DC : BEQ .load_dc
.done
  RTL

.load_bb
  JSL RoomState_IsSolved : BCS .done
    ; Stamp 0x0022 curb word at (12,53) [$1A98] across [14..17, 53] [$1A9C..$1AA2]
    LDA.l $7E2000+$1A98
    STA.l $7E2000+$1A9C
    STA.l $7E2000+$1A9E
    STA.l $7E2000+$1AA0
    STA.l $7E2000+$1AA2
    RTL

.load_cc
  JSL RoomState_IsSolved : BCC .done
    JSR GlaciaProto_WriteCCFloorBuf
    RTL

.load_dc
  LDA.w #$00AF
  JSL RoomState_TestRoom_Long : BCS .done
    ; $00AF unsolved: seal throat (44..45, 36..39) with 0x005E crates and
    ; mask 0x0139 (52..55, 36..39) using solid north-wall tiles from (48..51, 6..9).
    PHX
    LDX.w #$1258 : JSR GlaciaProto_StampBlock2x2  ; (44,36)
    LDX.w #$1358 : JSR GlaciaProto_StampBlock2x2  ; (44,38)
    JSR GlaciaProto_CopyDCWallSeal
    PLX
    RTL
}

; M16, X16: copies 2x2 0x005E stone block from (30,43) into $7E2000+X (TL, TR, BL, BR).
GlaciaProto_StampBlock2x2:
{
  LDA.l $7E2000+$15BC : STA.l $7E2000, X
  LDA.l $7E2000+$15BE : STA.l $7E2002, X
  LDA.l $7E2000+$163C : STA.l $7E2080, X
  LDA.l $7E2000+$163E : STA.l $7E2082, X
  RTS
}

; M16, X16: copies 4x4 north-wall slice (48..51, 6..9) [$0360+] over (52..55, 36..39) [$1268+].
GlaciaProto_CopyDCWallSeal:
{
  PHX : PHY
  LDX.w #$0360
  LDY.w #$0004
.row
  LDA.l $7E2000, X   : STA.l $7E2000+$0F08, X
  LDA.l $7E2002, X   : STA.l $7E2000+$0F0A, X
  LDA.l $7E2004, X   : STA.l $7E2000+$0F0C, X
  LDA.l $7E2006, X   : STA.l $7E2000+$0F0E, X
  TXA : CLC : ADC.w #$0080 : TAX
  DEY : BNE .row
  PLY : PLX
  RTS
}

; M16, X16: fills (46..49, 36..43) in $7E2000 with 2x2 diamond stone floor from (42..43, 44..45).
GlaciaProto_WriteCCFloorBuf:
{
  PHX : PHY
  LDX.w #$125C
  LDY.w #$0004
.row_loop
  LDA.l $7E2000+$1654
  STA.l $7E2000, X
  STA.l $7E2000+4, X
  LDA.l $7E2000+$1656
  STA.l $7E2000+2, X
  STA.l $7E2000+6, X
  LDA.l $7E2000+$16D4
  STA.l $7E2000+$80, X
  STA.l $7E2000+$84, X
  LDA.l $7E2000+$16D6
  STA.l $7E2000+$82, X
  STA.l $7E2000+$86, X
  TXA : CLC : ADC.w #$0100 : TAX
  DEY : BNE .row_loop
  PLY : PLX
  RTS
}

; ------------------------------------------------------------------------------
; CustomTag Dispatch (called from Dungeons/custom_tag.asm, M=8, X=8, DBR=$2C)
; ------------------------------------------------------------------------------
GlaciaProto_IsRoom:
{
  LDA.b $1B : BEQ .no
  REP #$20
  LDA.b $A0
  CMP.w #$00CC : BEQ .yes
  CMP.w #$00BB : BEQ .yes
  CMP.w #$012F : BEQ .yes
  SEP #$20
.no
  CLC
  RTL
.yes
  SEP #$20
  SEC
  RTL
}

GlaciaProto_Main:
{
  PHB
  LDA.b #$00 : PHA : PLB ; mirror LowRAM ($0000-$1FFF) while executing in Bank $6B
  LDA.b $11 : BNE .done  ; do not fight room/scroll submodules
  REP #$20
  LDA.b $A0
  CMP.w #$00CC : BNE +
    JSR GlaciaProto_HandleCC
    BRA .exit_8
  +
  CMP.w #$00BB : BNE +
    JSR GlaciaProto_HandleBB
    BRA .exit_8
  +
  CMP.w #$012F : BNE .exit_8
    JSR GlaciaProto_Handle12F
.exit_8
  SEP #$30
.done
  PLB
  RTL
}

; --- $00CC: unlit brazier (51,46) sets $0540+$0478 bit 15 -> opens (46..49, 36..43) ---
; Entry: M=16, X=8, DBR=$00. Exits M/X arbitrary (caller runs SEP #$30).
GlaciaProto_HandleCC:
{
  SEP #$20
  JSL RoomState_IsSolved : BCC +
    RTS
  +
  REP #$30
  LDX.w $0478
  LDA.w $0540, X : BMI +
    RTS
  +
    SEP #$20
    JSL RoomState_MarkSolved
    REP #$30
    JSR GlaciaProto_WriteCCFloorBuf
    LDX.w #((36*64)+46)
    LDY.w #$0008
  .cc_col_loop
    LDA.w #$0000
    STA.l $7F2000, X
    STA.l $7F2000+2, X
    TXA : CLC : ADC.w #$0040 : TAX
    DEY : BNE .cc_col_loop

    LDA.w #$125C : STA.b $06
    LDY.w #$0008
  .cc_vram_loop
    LDX.w $1000
    LDA.b $06 : JSR GlaciaProto_ToVramAddr
    STA.l $7E1002, X
    LDA.w #$0700 : STA.l $7E1004, X
    PHX : LDX.b $06
    LDA.l $7E2000, X : PHX : LDX.w $1000 : STA.l $7E1006, X : PLX
    LDA.l $7E2002, X : PHX : LDX.w $1000 : STA.l $7E1008, X : PLX
    LDA.l $7E2004, X : PHX : LDX.w $1000 : STA.l $7E100A, X : PLX
    LDA.l $7E2006, X : PHX : LDX.w $1000 : STA.l $7E100C, X : PLX
    PLX
    TXA : CLC : ADC.w #$000C : STA.w $1000
    LDA.b $06 : CLC : ADC.w #$0080 : STA.b $06
    DEY : BNE .cc_vram_loop

    LDX.w $1000
    LDA.w #$FFFF : STA.l $7E1002, X
    SEP #$30
    LDA.b #$01 : STA.b $14
    LDA.b #$1B : STA.w $012F
.cc_done
  RTS
}

; --- $00BB: far-side latch 0x011F (20,50) (TileType $3B) opens [14..17, 53] carpet gate ---
; Entry: M=16, X=8, DBR=$00.
GlaciaProto_HandleBB:
{
  SEP #$20
  JSL RoomState_IsSolved : BCC +
    RTS
  +
  LDA.b $EE : BEQ +
    RTS
  +
  REP #$30
  LDA.b $20 : CLC : ADC.w #$0010 : AND.w #$01F8 : ASL #3 : STA.b $00
  LDA.b $22 : CLC : ADC.w #$0008 : AND.w #$01F8 : LSR #3 : ORA.b $00 : TAX
  LDA.l $7F2000, X : AND.w #$00FF : CMP.w #$003B : BEQ +
    RTS
  +
    JSL RoomState_MarkSolved
    LDA.l $7E2000+$1A1C : STA.l $7E2000+$1A9C
    LDA.l $7E2000+$1A1E : STA.l $7E2000+$1A9E
    LDA.l $7E2000+$1A20 : STA.l $7E2000+$1AA0
    LDA.l $7E2000+$1A22 : STA.l $7E2000+$1AA2
    LDA.w #$0000
    STA.l $7F2000+((53*64)+14)
    STA.l $7F2000+((53*64)+16)
    LDX.w $1000
    LDA.w #$1A9C : JSR GlaciaProto_ToVramAddr
    STA.l $7E1002, X
    LDA.w #$0700 : STA.l $7E1004, X
    LDA.l $7E2000+$1A9C : STA.l $7E1006, X
    LDA.l $7E2000+$1A9E : STA.l $7E1008, X
    LDA.l $7E2000+$1AA0 : STA.l $7E100A, X
    LDA.l $7E2000+$1AA2 : STA.l $7E100C, X
    LDA.w #$FFFF : STA.l $7E100E, X
    TXA : CLC : ADC.w #$000C : STA.w $1000
    SEP #$30
    LDA.b #$01 : STA.b $14
    LDA.b #$1B : STA.w $012F
.bb_done
  RTS
}

; --- $012F: Option B1 AND-gate: ($0642 != 0 && ($0540+$0478 & $8000) != 0) ---
; Entry: M=16, X=8, DBR=$00.
GlaciaProto_Handle12F:
{
  SEP #$20
  LDA.w $0642 : BEQ .want_closed
  REP #$30
  LDX.w $0478
  LDA.w $0540, X : BPL .want_closed_8
    SEP #$30
    LDA.b #$00
    BRA .apply_shutter
.want_closed_8
  SEP #$30
.want_closed
    LDA.b #$01
.apply_shutter
  CMP.w $0468 : BEQ .gate_done
    STA.w $0468
    STZ.w $0469
    STZ.w $068E : STZ.w $068F
    STZ.w $0690 : STZ.w $0691
    LDA.b #$05 : STA.b $11
    LDA.b #$25 : STA.w $012F
.gate_done
  RTS
}

; Convert $7E2000 byte offset in A (M16) into big-endian PPU VRAM BG1 word address.
; Exact port of floor_puzzle.asm:215-245 (`$01:E899`). Clobbers $08, $0E.
GlaciaProto_ToVramAddr:
{
  STA.b $0E
  AND.w #$0040
  LSR #4
  XBA
  STA.b $08
  LDA.b $0E : AND.w #$303F : LSR A : ORA.b $08 : STA.b $08
  LDA.b $0E : AND.w #$0F80 : LSR #2 : ORA.b $08
  XBA
  RTS
}

; ------------------------------------------------------------------------------
; Policy A Universal Fire Rod ($02) Reset + Link-at-Spawn Guard (M=8, X=8)
; Preserves X (sprite slot). Caller passes DBR=$3A; we briefly switch DBR=$00
; for clean LowRAM indexing and restore DBR before RTL.
; ------------------------------------------------------------------------------
IceBlock_CheckFireRodReset_Long:
{
  PHB : LDA.b #$00 : PHA : PLB
  LDA.w SprX, X  : STA.b $04
  LDA.w SprXH, X : STA.b $05
  LDA.w SprY, X  : STA.b $06
  LDA.w SprYH, X : STA.b $07
  REP #$20
  LDA.b $04 : CLC : ADC.w #$0012 : STA.b $08
  LDA.b $04 : SEC : SBC.w #$0002 : STA.b $04
  LDA.b $06 : CLC : ADC.w #$0012 : STA.b $0A
  LDA.b $06 : SEC : SBC.w #$0002 : STA.b $06
  SEP #$20

  LDY.b #$04
.anc_loop
  LDA.w $0C4A, Y : CMP.b #$02 : BNE .next_anc
  LDA.w $0C7C, Y : CMP.w SprFloor, X : BNE .next_anc
  LDA.w $0C04, Y : STA.b $00
  LDA.w $0C18, Y : STA.b $01
  LDA.w $0BFA, Y : STA.b $02
  LDA.w $0C0E, Y : STA.b $03
  REP #$20
  LDA.b $00 : SEC : SBC.w #$0004 : CMP.b $08 : BCS .anc_miss
  LDA.b $00 : CLC : ADC.w #$0010 : CMP.b $04 : BCC .anc_miss : BEQ .anc_miss
  LDA.b $02 : SEC : SBC.w #$0004 : CMP.b $0A : BCS .anc_miss
  LDA.b $02 : CLC : ADC.w #$0010 : CMP.b $06 : BCC .anc_miss : BEQ .anc_miss
  SEP #$20
  BRA .hit_fireball
.anc_miss
  SEP #$20
.next_anc
  DEY : BPL .anc_loop
  PLB
  CLC
  RTL

.hit_fireball
  LDA.w $0C54, Y : BNE .already_halted
    LDA.b #$01 : STA.w $0C54, Y
    LDA.b #$1F : STA.w $0C68, Y
    LDA.b #$08 : STA.w $0C90, Y
    LDA.b #$2A : JSL SpriteSFX_QueueSFX2WithPan
.already_halted
  LDA.w SprXSpeed, X : ORA.w SprYSpeed, X : BNE .trigger
  LDA.w SprX, X  : CMP.w SprMiscD, X : BNE .trigger
  LDA.w SprXH, X : CMP.w SprMiscF, X : BNE .trigger
  LDA.w SprY, X  : CMP.w SprMiscE, X : BNE .trigger
  LDA.w SprYH, X : CMP.w SprMiscG, X : BNE .trigger
    PLB
    CLC
    RTL
.trigger
  PLB
  SEC
  RTL
}

; Checks whether Link's 16x16 body hitbox [LinkX..+16) x [LinkY+8..+24) overlaps
; cached spawn [$00..$00+16) x [$02..$02+16). Entry M=8, X=8. Returns SEC if occupied.
IceBlock_LinkAtSpawn_Long:
{
  REP #$20
  LDA.b $22 : CLC : ADC.w #$0010 : CMP.b $00 : BCC .clear : BEQ .clear
  LDA.b $00 : CLC : ADC.w #$0010 : CMP.b $22 : BCC .clear : BEQ .clear
  LDA.b $20 : CLC : ADC.w #$0018 : CMP.b $02 : BCC .clear : BEQ .clear
  LDA.b $02 : CLC : ADC.w #$0010 : STA.b $04
  LDA.b $20 : CLC : ADC.w #$0008 : CMP.b $04 : BCS .clear
    SEP #$20
    SEC
    RTL
.clear
  SEP #$20
  CLC
  RTL
}

; ------------------------------------------------------------------------------
; IceBlock reset execution + sibling/Link spawn guard (offloaded from Bank $3A).
; Entry: M=8, X=8, X = sprite slot. Switches DBR=$00 for LowRAM access and
; restores DBR before RTL. Preserves X.
; ------------------------------------------------------------------------------
IceBlock_PerformReset_Long:
{
  PHB : LDA.b #$00 : PHA : PLB
  LDA.w SprMiscD, X : STA.b $00
  LDA.w SprMiscF, X : STA.b $01
  LDA.w SprMiscE, X : STA.b $02
  LDA.w SprMiscG, X : STA.b $03
  JSL IceBlock_FindOverlappingSibling_Long : BCS .done
  JSL IceBlock_LinkAtSpawn_Long : BCS .done
  ; Poof at the old location before restoring the cached spawn. Both native
  ; helpers preserve X; SFX3 keeps the short reset cue separate from the slash.
  JSL Sprite_SpawnPoofGarnish
  LDA.b #$13 : JSL SpriteSFX_QueueSFX3WithPan ; native object toss cue
  LDA.w SprTimerA, X : ORA.w SprMiscC, X : BEQ .no_link_unlock
    JSL IceBlock_AnyOtherPushed_Long : BCS .no_link_unlock
      STZ.b $48
      STZ.b LinkSpeedTbl
  .no_link_unlock
  LDA.w SprMiscD, X : STA.w SprX, X
  LDA.w SprMiscE, X : STA.w SprY, X
  LDA.w SprMiscF, X : STA.w SprXH, X
  LDA.w SprMiscG, X : STA.w SprYH, X
  STZ.w SprXSpeed, X : STZ.w SprYSpeed, X
  STZ.w SprXRound, X : STZ.w SprYRound, X
  STZ.w SprTimerA, X : STZ.w SprMiscA, X : STZ.w SprMiscC, X
  JSL Sprite_Get_16_bit_Coords
.done
  PLB
  RTL
}

GlaciaProto_AfterColLoad:
{
  INC.w $0200
  PHP : REP #$30 : PHA : PHX : PHY
  LDA.b $A0
  CMP.w #$00CC : BEQ .cc_curb
  CMP.w #$00DC : BEQ .dc_seal
  BRA .done
.cc_curb
  LDX.w #((44*64)+45)
  LDY.w #$0009
.cc_loop
  SEP #$20
  LDA.b #$02
  STA.l $7F2000, X
  REP #$20
  TXA : CLC : ADC.w #$0040 : TAX
  DEY : BNE .cc_loop
  BRA .done
.dc_seal
  LDA.w #$00AF
  JSL RoomState_TestRoom_Long : BCS .done
  LDX.w #((36*64)+52)
  LDY.w #$0004
.dc_loop
  LDA.w #$2727
  STA.l $7F2000, X
  STA.l $7F2000+2, X
  TXA : CLC : ADC.w #$0040 : TAX
  DEY : BNE .dc_loop
.done
if defined("GBC_DUNGEON_MECH_DEFINED")
  JSL GbcMech_AfterColLoad
endif
  REP #$30 : PLY : PLX : PLA : PLP
  JML $01BE16
}

GlaciaProto_Bank6BEnd:
assert pc() <= $6BC000, "GlaciaProto exceeded Bank $6B slice ($6BC000)"
print "Bank6B GlaciaProto End:           ", pc, " (", dec($6BC000-pc()), " B left before $6BC000)"

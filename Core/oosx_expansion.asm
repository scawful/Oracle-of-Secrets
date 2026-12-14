; ============================================================================
; OOSX v1 — Stage A Expansion Tables & Runtime Hooks ($68:A000..$68:BFFF)
;
; Locked Bank $68 Stage A Layout (#180, PC 0x342000..0x343FFF, 0 B Bank $2B delta):
;   1. OOSX v1 64-byte header              @ $68:A000..$68:A03F
;   2. 256 Overworld Exits ($00..$FF)       @ $68:A040..$68:B73F (5,888 B SOA)
;   3.  64 Overworld Holes ($00..$3F)       @ $68:B740..$68:B87F (320 B SOA)
;   4. 512 Chest Items ($000..$1FF)         @ $68:B880..$68:BE7F (1,536 B records)
;   5.  16 Full Dungeon IDs ($00..$1E)      @ $68:BE80..$68:BE9F (masks) + $7EF450..$7EF455
;   6. Stage A Runtime Helpers              @ $68:BEA0..$68:BFFF (DBR invariant: keep caller DBR!)
;   Plus 256 Overworld Entrances ($00..$FF) @ $1B:B96F (0..128) + $5E:8000 (129..255)
;
; Bank $68:C000..$68:EFFF is allocated to WallSel_SlotSrc/WallSel_SlotLen (wall_profiles.asm, assert <= $68F000);
; Stage B (OOSR v2) has not been placed in $68:C000..$68:EFFF.
; $68:F000..$68:FFFF is Overworld/colorsub_lut.asm dispatcher.
; Conditional-init preserves editor-saved OOSX tables and chest counts across rebuilds.
; ============================================================================

!OOSX_META_ADDR      = $68A000
!OOSX_MAGIC_32       = $58534F4F ; "OOSX" little-endian
!OOSX_VERSION        = $0001
!OOSX_FLAGS_STAGE_A  = $001F
!OOSX_EXIT_CAP       = 256
!OOSX_OW_ENT_CAP     = 256
!OOSX_HOLE_CAP       = 64
!OOSX_CHEST_CAP      = 512
!OOSX_DUNGEON_ID_CAP = 16
!OOSX_OW_BASE_COUNT  = 129
!OOSX_OW_EXT_STRIDE  = $0100

!OOSX_VANILLA_EXITS  = 79
; Appended exit rows (matched by room id in OOSX_CheckExpandedExit).
; Row 79 ($4F): Sea Zora hall room $0145 -> OW $90 gate (Ent $88, tile16 (15,6)).
; Not $0140: rooms $0140..$0144 are Jabu-Jabu B1 (JabuWater_IsJabuRoom).
!OOSX_SEA_ZORA_HALL_EXIT   = 79
; Row 80 ($50): Lyra Ship Captain's Cabin room $0126 -> OW $AD upper cabin dais
; (Ent $8A, tile16 (15..16,21) cells $0A9E/$0AA0; lands at $0AF8, $0B5C facing south).
!OOSX_LYRA_SHIP_CABIN_EXIT = 80
; Row 81 ($51): Royal Garrison Wind-Bell Gallery room $0147 -> OW $83/$8B Gatehouse Arch
; (Ent $8B, tile16 (15..16,33) cell $109E; lands at $06F8, $0220 facing south).
!OOSX_GARRISON_BELL_EXIT   = 81
; Row 82 ($52): Loomi Temple room $0129 -> OW $84 temple door (Ent $89, tile16 (15..16,7)
; cell $039E; lands at $08F8, $0080 facing south). Only once $0129 has a header
; (OOSR v1 ptr $22:8252 != 0); otherwise the row stays unused ($FFFF).
!OOSX_LOOMI_TEMPLE_EXIT    = 82
if read2($228252) != $0000
  !OOSX_LOOMI_ROW = !OOSX_LOOMI_TEMPLE_EXIT
else
  !OOSX_LOOMI_ROW = $FFFF
endif
!OOSX_VANILLA_HOLES  = 19

; Stage A Overworld Exit SOA tables ($68:A040..$68:B73F = 5,888 B)
OOSX_ExitRoomId      = $68A040 ; u16[256] ($FFFF = unused)
OOSX_ExitMapId       = $68A240 ; u8[256]
OOSX_ExitVram        = $68A340 ; u16[256]
OOSX_ExitYScroll     = $68A540 ; u16[256]
OOSX_ExitXScroll     = $68A740 ; u16[256]
OOSX_ExitYPlayer     = $68A940 ; u16[256] ($FFFF = unused)
OOSX_ExitXPlayer     = $68AB40 ; u16[256] ($FFFF = unused)
OOSX_ExitYCam        = $68AD40 ; u16[256]
OOSX_ExitXCam        = $68AF40 ; u16[256]
OOSX_ExitScrollModY  = $68B140 ; u8[256]
OOSX_ExitScrollModX  = $68B240 ; u8[256]
OOSX_ExitDoorType1   = $68B340 ; u16[256]
OOSX_ExitDoorType2   = $68B540 ; u16[256]

; Stage A Overworld Hole SOA tables ($68:B740..$68:B87F = 320 B)
OOSX_HolePos         = $68B740 ; u16[64] stored -0x400 ($FFFF = unused)
OOSX_HoleArea        = $68B7C0 ; u16[64] ($FFFF = unused)
OOSX_HoleEntrance    = $68B840 ; u8[64]  ($FF = unused)

; Stage A Chest Records ($68:B880..$68:BE7F = 1,536 B)
OOSX_Chests          = $68B880 ; 512 x 3-byte records ($FF,$FF,$FF = unused)

pushpc

; ----------------------------------------------------------------------------
; Conditional-init of OOSX v1 Header + Bank $68 Stage A Tables ($68:A000..$68:BE7F)
; ----------------------------------------------------------------------------
if read4(!OOSX_META_ADDR) != !OOSX_MAGIC_32
  for oosx_chk = $68A000..$68C000
    assert read1(!oosx_chk) == $00 || read1(!oosx_chk) == $FF, "Bank $68 Stage A slice ($68:A000..$68:BFFF) already occupied before OOSX v1 init"
  endfor

  !oosx_chest_len #= read2($01EBF6)
  !oosx_chest_src #= read3($01EBFB)
  assert !oosx_chest_src == $01E96E || !oosx_chest_src == $68B880, "Unexpected chest source pointer before OOSX v1 init"
  assert !oosx_chest_len > 0 && !oosx_chest_len <= $0600 && (!oosx_chest_len%3) == 0, "Invalid chest table size before OOSX v1 init"

  ; Single org spans $68:A000..$68:BE7F ($1E80 / 7,808 B: 64 B header + 5,888 B exits + 320 B holes + 1,536 B chests).
  org !OOSX_META_ADDR ; @manifest-org-bank=$68 ; @hook module=Core name=OOSX_HeaderInit kind=data expected_m=none expected_x=none protected_size=7808
    db $4F, $4F, $53, $58         ; +0x00: ASCII "OOSX" (immune to active Asar char tables)
    dw !OOSX_VERSION               ; +0x04: schema version ($0001)
    dw !OOSX_FLAGS_STAGE_A         ; +0x06: Stage A feature bits ($001F)
    dw !OOSX_EXIT_CAP              ; +0x08: exit_capacity (256)
    dw !OOSX_OW_ENT_CAP            ; +0x0A: ow_ent_capacity (256)
    dw !OOSX_HOLE_CAP              ; +0x0C: hole_capacity (64)
    dw !OOSX_CHEST_CAP             ; +0x0E: chest_capacity (512)
    db !OOSX_DUNGEON_ID_CAP        ; +0x10: dungeon_id_capacity (16)
    db !OOSX_OW_BASE_COUNT         ; +0x11: ow_ent_base_count (129)
    dw !OOSX_OW_EXT_STRIDE         ; +0x12: ow_ent_ext_plane_bytes (256)
    dl OOSX_ExitRoomId : db $00    ; +0x14: exits_base_snes ($0068A040)
    dl $1BB96F         : db $00    ; +0x18: ow_ent_base_snes ($001BB96F)
    dl $5E8000         : db $00    ; +0x1C: ow_ent_ext_snes ($005E8000)
    dl OOSX_HolePos    : db $00    ; +0x20: holes_base_snes ($0068B740)
    dl OOSX_Chests     : db $00    ; +0x24: chests_snes ($0068B880)
    dd $00000000                   ; +0x28: oosr_v2_header_snes (Stage B $0068C000)
    dd $00000000                   ; +0x2C: oosr_v2_tables_snes (Stage B $0068C040)
    dw $0140                       ; +0x30: oosr_v2_room_count (320 Stage A)
    dw $0008                       ; +0x32: oosr_v2_sram_kb (8 KB Stage A)
    dd $00000000                   ; +0x34: oosr_v2_ext_save_sram_snes (Stage B $00702000)
    fillbyte $00 : fill 8          ; +0x38..+0x3F: reserved zero
    assert pc() == $68A040

    ; --- 13 SOA Overworld Exit Tables ($68:A040..$68:B73F) ---
    ; 1. RoomId u16[256]
    !oosx_i = 0
    while !oosx_i < !OOSX_VANILLA_EXITS
      dw read2($02DD8A+(!oosx_i*2))
      !oosx_i #= !oosx_i+1
    endwhile
    while !oosx_i < !OOSX_EXIT_CAP
      if !oosx_i == !OOSX_SEA_ZORA_HALL_EXIT
        dw $0145
      elseif !oosx_i == !OOSX_LYRA_SHIP_CABIN_EXIT
        dw $0126
      elseif !oosx_i == !OOSX_GARRISON_BELL_EXIT
        dw $0147
      elseif !oosx_i == !OOSX_LOOMI_ROW
        dw $0129
      else
        dw $FFFF
      endif
      !oosx_i #= !oosx_i+1
    endwhile
    assert pc() == $68A240

    ; 2. MapId u8[256]
    !oosx_i = 0
    while !oosx_i < !OOSX_VANILLA_EXITS
      db read1($02DE28+!oosx_i)
      !oosx_i #= !oosx_i+1
    endwhile
    while !oosx_i < !OOSX_EXIT_CAP
      if !oosx_i == !OOSX_SEA_ZORA_HALL_EXIT
        db $90
      elseif !oosx_i == !OOSX_LYRA_SHIP_CABIN_EXIT
        db $AD
      elseif !oosx_i == !OOSX_GARRISON_BELL_EXIT
        db $83
      elseif !oosx_i == !OOSX_LOOMI_ROW
        db $84
      else
        db $00
      endif
      !oosx_i #= !oosx_i+1
    endwhile
    assert pc() == $68A340

    ; 3. Vram u16[256]
    !oosx_i = 0
    while !oosx_i < !OOSX_VANILLA_EXITS
      if !oosx_i == $2E && !DISABLE_OVERWORLD == 0
        dw $11AA
      else
        dw read2($02DE77+(!oosx_i*2))
      endif
      !oosx_i #= !oosx_i+1
    endwhile
    while !oosx_i < !OOSX_EXIT_CAP
      if !oosx_i == !OOSX_SEA_ZORA_HALL_EXIT
        dw $000E
      elseif !oosx_i == !OOSX_LYRA_SHIP_CABIN_EXIT
        dw $0810
      elseif !oosx_i == !OOSX_GARRISON_BELL_EXIT
        dw $0810
      elseif !oosx_i == !OOSX_LOOMI_ROW
        dw $0190
      else
        dw $0000
      endif
      !oosx_i #= !oosx_i+1
    endwhile
    assert pc() == $68A540

    ; 4. YScroll u16[256]
    !oosx_i = 0
    while !oosx_i < !OOSX_VANILLA_EXITS
      if !oosx_i == $2E && !DISABLE_OVERWORLD == 0
        dw $0239
      else
        dw read2($02DF15+(!oosx_i*2))
      endif
      !oosx_i #= !oosx_i+1
    endwhile
    while !oosx_i < !OOSX_EXIT_CAP
      if !oosx_i == !OOSX_SEA_ZORA_HALL_EXIT
        dw $0408
      elseif !oosx_i == !OOSX_LYRA_SHIP_CABIN_EXIT
        dw $0B0C
      elseif !oosx_i == !OOSX_GARRISON_BELL_EXIT
        dw $01D0
      elseif !oosx_i == !OOSX_LOOMI_ROW
        dw $0030
      else
        dw $0000
      endif
      !oosx_i #= !oosx_i+1
    endwhile
    assert pc() == $68A740

    ; 5. XScroll u16[256]
    !oosx_i = 0
    while !oosx_i < !OOSX_VANILLA_EXITS
      if !oosx_i == $2E && !DISABLE_OVERWORLD == 0
        dw $0150
      else
        dw read2($02DFB3+(!oosx_i*2))
      endif
      !oosx_i #= !oosx_i+1
    endwhile
    while !oosx_i < !OOSX_EXIT_CAP
      if !oosx_i == !OOSX_SEA_ZORA_HALL_EXIT
        dw $0078
      elseif !oosx_i == !OOSX_LYRA_SHIP_CABIN_EXIT
        dw $0A80
      elseif !oosx_i == !OOSX_GARRISON_BELL_EXIT
        dw $0680
      elseif !oosx_i == !OOSX_LOOMI_ROW
        dw $0880
      else
        dw $0000
      endif
      !oosx_i #= !oosx_i+1
    endwhile
    assert pc() == $68A940

    ; 6. YPlayer u16[256]
    !oosx_i = 0
    while !oosx_i < !OOSX_VANILLA_EXITS
      if !oosx_i == $2E && !DISABLE_OVERWORLD == 0
        dw $0289
      else
        dw read2($02E051+(!oosx_i*2))
      endif
      !oosx_i #= !oosx_i+1
    endwhile
    while !oosx_i < !OOSX_EXIT_CAP
      if !oosx_i == !OOSX_SEA_ZORA_HALL_EXIT
        dw $0458
      elseif !oosx_i == !OOSX_LYRA_SHIP_CABIN_EXIT
        dw $0B5C
      elseif !oosx_i == !OOSX_GARRISON_BELL_EXIT
        dw $0220
      elseif !oosx_i == !OOSX_LOOMI_ROW
        dw $0080
      else
        dw $FFFF
      endif
      !oosx_i #= !oosx_i+1
    endwhile
    assert pc() == $68AB40

    ; 7. XPlayer u16[256]
    !oosx_i = 0
    while !oosx_i < !OOSX_VANILLA_EXITS
      if !oosx_i == $2E && !DISABLE_OVERWORLD == 0
        dw $01C8
      else
        dw read2($02E0EF+(!oosx_i*2))
      endif
      !oosx_i #= !oosx_i+1
    endwhile
    while !oosx_i < !OOSX_EXIT_CAP
      if !oosx_i == !OOSX_SEA_ZORA_HALL_EXIT
        dw $00F0
      elseif !oosx_i == !OOSX_LYRA_SHIP_CABIN_EXIT
        dw $0AF8
      elseif !oosx_i == !OOSX_GARRISON_BELL_EXIT
        dw $06F8
      elseif !oosx_i == !OOSX_LOOMI_ROW
        dw $08F8
      else
        dw $FFFF
      endif
      !oosx_i #= !oosx_i+1
    endwhile
    assert pc() == $68AD40

    ; 8. YCam u16[256]
    !oosx_i = 0
    while !oosx_i < !OOSX_VANILLA_EXITS
      if !oosx_i == $2E && !DISABLE_OVERWORLD == 0
        dw $02A8
      else
        dw read2($02E18D+(!oosx_i*2))
      endif
      !oosx_i #= !oosx_i+1
    endwhile
    while !oosx_i < !OOSX_EXIT_CAP
      if !oosx_i == !OOSX_SEA_ZORA_HALL_EXIT
        dw $0477
      elseif !oosx_i == !OOSX_LYRA_SHIP_CABIN_EXIT
        dw $0B7B
      elseif !oosx_i == !OOSX_GARRISON_BELL_EXIT
        dw $023F
      elseif !oosx_i == !OOSX_LOOMI_ROW
        dw $009F
      else
        dw $0000
      endif
      !oosx_i #= !oosx_i+1
    endwhile
    assert pc() == $68AF40

    ; 9. XCam u16[256]
    !oosx_i = 0
    while !oosx_i < !OOSX_VANILLA_EXITS
      if !oosx_i == $2E && !DISABLE_OVERWORLD == 0
        dw $01CF
      else
        dw read2($02E22B+(!oosx_i*2))
      endif
      !oosx_i #= !oosx_i+1
    endwhile
    while !oosx_i < !OOSX_EXIT_CAP
      if !oosx_i == !OOSX_SEA_ZORA_HALL_EXIT
        dw $00F7
      elseif !oosx_i == !OOSX_LYRA_SHIP_CABIN_EXIT
        dw $0AFF
      elseif !oosx_i == !OOSX_GARRISON_BELL_EXIT
        dw $06FF
      elseif !oosx_i == !OOSX_LOOMI_ROW
        dw $08FF
      else
        dw $0000
      endif
      !oosx_i #= !oosx_i+1
    endwhile
    assert pc() == $68B140

    ; 10. ScrollModY u8[256]
    !oosx_i = 0
    while !oosx_i < !OOSX_VANILLA_EXITS
      db read1($02E2C9+!oosx_i)
      !oosx_i #= !oosx_i+1
    endwhile
    while !oosx_i < !OOSX_EXIT_CAP
      if !oosx_i == !OOSX_SEA_ZORA_HALL_EXIT
        db $00
      else
        db $00
      endif
      !oosx_i #= !oosx_i+1
    endwhile
    assert pc() == $68B240

    ; 11. ScrollModX u8[256]
    !oosx_i = 0
    while !oosx_i < !OOSX_VANILLA_EXITS
      db read1($02E318+!oosx_i)
      !oosx_i #= !oosx_i+1
    endwhile
    while !oosx_i < !OOSX_EXIT_CAP
      if !oosx_i == !OOSX_SEA_ZORA_HALL_EXIT
        db $00
      else
        db $00
      endif
      !oosx_i #= !oosx_i+1
    endwhile
    assert pc() == $68B340

    ; 12. DoorType1 u16[256]
    !oosx_i = 0
    while !oosx_i < !OOSX_VANILLA_EXITS
      dw read2($02E367+(!oosx_i*2))
      !oosx_i #= !oosx_i+1
    endwhile
    while !oosx_i < !OOSX_EXIT_CAP
      if !oosx_i == !OOSX_SEA_ZORA_HALL_EXIT
        dw $0000
      else
        dw $0000
      endif
      !oosx_i #= !oosx_i+1
    endwhile
    assert pc() == $68B540

    ; 13. DoorType2 u16[256]
    !oosx_i = 0
    while !oosx_i < !OOSX_VANILLA_EXITS
      dw read2($02E405+(!oosx_i*2))
      !oosx_i #= !oosx_i+1
    endwhile
    while !oosx_i < !OOSX_EXIT_CAP
      if !oosx_i == !OOSX_SEA_ZORA_HALL_EXIT
        dw $0000
      else
        dw $0000
      endif
      !oosx_i #= !oosx_i+1
    endwhile
    assert pc() == $68B740

    ; --- 3 SOA Overworld Hole Tables ($68:B740..$68:B87F = 320 B) ---
    !oosx_i = 0
    while !oosx_i < !OOSX_VANILLA_HOLES
      dw read2($1BB800+(!oosx_i*2))
      !oosx_i #= !oosx_i+1
    endwhile
    while !oosx_i < !OOSX_HOLE_CAP
      dw $FFFF
      !oosx_i #= !oosx_i+1
    endwhile
    assert pc() == $68B7C0

    !oosx_i = 0
    while !oosx_i < !OOSX_VANILLA_HOLES
      dw read2($1BB826+(!oosx_i*2))
      !oosx_i #= !oosx_i+1
    endwhile
    while !oosx_i < !OOSX_HOLE_CAP
      dw $FFFF
      !oosx_i #= !oosx_i+1
    endwhile
    assert pc() == $68B840

    !oosx_i = 0
    while !oosx_i < !OOSX_VANILLA_HOLES
      db read1($1BB84C+!oosx_i)
      !oosx_i #= !oosx_i+1
    endwhile
    while !oosx_i < !OOSX_HOLE_CAP
      db $FF
      !oosx_i #= !oosx_i+1
    endwhile
    assert pc() == $68B880

    ; --- 512 Chest Records ($68:B880..$68:BE7F = 1,536 B) ---
    !oosx_off = 0
    while !oosx_off < !oosx_chest_len
      !oosx_rec #= read2(!oosx_chest_src+!oosx_off)
      !oosx_itm #= read1(!oosx_chest_src+!oosx_off+2)
      if !DISABLE_PATCHES == 0
        if !oosx_rec == $8073
          !oosx_itm #= $39
        elseif !oosx_rec == $809A
          !oosx_itm #= $17
        elseif !oosx_rec == $807A
          !oosx_itm #= $38
        endif
      endif
      dw !oosx_rec
      db !oosx_itm
      !oosx_off #= !oosx_off+3
    endwhile
    while !oosx_off < (!OOSX_CHEST_CAP*3)
      db $FF, $FF, $FF
      !oosx_off #= !oosx_off+3
    endwhile
    assert pc() == $68BE80
else
  assert read2(!OOSX_META_ADDR+$04) == !OOSX_VERSION, "Unexpected OOSX version"
  assert read2(!OOSX_META_ADDR+$08) == !OOSX_EXIT_CAP, "Unexpected OOSX exit_capacity"
  assert read2(!OOSX_META_ADDR+$0A) == !OOSX_OW_ENT_CAP, "Unexpected OOSX ow_ent_capacity"
  assert read2(!OOSX_META_ADDR+$0C) == !OOSX_HOLE_CAP, "Unexpected OOSX hole_capacity"
  assert read2(!OOSX_META_ADDR+$0E) == !OOSX_CHEST_CAP, "Unexpected OOSX chest_capacity"
  assert read3($01EBFB) == $68B880, "Unexpected chest table pointer at $01:EBFB"
  !oosx_cur_len #= read2($01EBF6)
  assert !oosx_cur_len > 0 && !oosx_cur_len <= $0600 && (!oosx_cur_len%3) == 0, "Invalid OOSX chest table length at $01:EBF6"
endif

; ----------------------------------------------------------------------------
; Stage A Constant LUT & Compact Helpers ($68:BE80..$68:BFFF; 384 B <= $68C000)
; DBR INVARIANT: Bank $68 does NOT mirror $0000-$1FFF or hardware I/O. Never run
; PHK : PLB here; preserve caller DBR and access Stage A tables with 24-bit .l.
; ----------------------------------------------------------------------------
org $68BE80 ; @manifest-org-bank=$68

OOSX_ItemReceiptMasks:
  dw $8000, $4000, $2000, $1000, $0800, $0400, $0200, $0100
  dw $0080, $0040, $0020, $0010, $0008, $0004, $0002, $0001
assert pc() == $68BEA0

; 2. Overworld Holes ($00..$3F)
; Entered from $1B:B88E inside Overworld_GetPitDestination with M=16, X=16, DBR=$1B.
OOSX_FindHoleDestination:
{
  LDX.w #$007E ; hole 63 * 2
  .next_hole
    LDA.b $00 : CMP.l OOSX_HolePos, X : BNE .mismatch
    LDA.w $040A : CMP.l OOSX_HoleArea, X : BEQ .found
  .mismatch
    DEX : DEX
    BPL .next_hole

  SEP #$30 ; M=8, X=8
  LDA.b #$00 : STA.l $7EF3CA
  LDA.b #$82
  BRA .commit

  .found
  TXA : LSR A : TAX
  SEP #$20 ; M=8, X=16
  LDA.l OOSX_HoleEntrance, X
  SEP #$10 ; M=8, X=8

  .commit
  STA.w $010E
  STZ.w $010F
  JML $1BB8BD ; PLB : RTL
}

; 3. 512 Chest Items — Relocated .small_chest body ($01:EC3A..$01:EC64)
; Entered from $01:EC3A with M=16, X=16, DBR=$00.
OOSX_SmallChest_Open:
{
  PLX
  LDA.w $0402
  ORA.w $9900, Y
  STA.w $0402
  LDY.w #$14A4
  LDA.w $9B52, Y
  STA.l $7E2000, X
  STA.b $02
  LDA.w $9B54, Y
  STA.l $7E2080, X
  STA.b $04
  LDA.w $9B56, Y
  STA.l $7E2002, X
  STA.b $06
  LDA.w $9B58, Y
  JML $01EC65
}

; 4. Dungeon IDs ($00..$3E even IDs = 32 dungeons) Helpers — delegated to Bank $6C OOSD ($6C:9A00)
; Entry: M=8, X=8, X = $040C. Exit: M=16, X=8, A = DungeonMask (0 if X >= $40 or odd).
OOSX_LoadItemReceiptMask:
  JML OOSD_LoadItemReceiptMask

; Exit: A = small key count for $040C ($00..$3E even; $FF if outside dungeon), P/X preserved.
OOSX_LoadDungeonKeys:
  JML OOSD_LoadDungeonKeys

; Stores $7EF36F into $040C's own slot ($00..$1A -> $7EF37C+ID/2, no $02 alias; $1C/$1E -> $7EF450/51; $20..$3E -> $7EF46B..$7EF47A).
OOSX_SaveDungeonKeys:
  JML OOSD_SaveDungeonKeys

; SaveDeathCount replacement ($00:F9DD..$00:F9F9). Entry: M=8, X=8.
OOSX_SaveDeathCount:
{
  PHX
  REP #$20
  LDX.w $040C
  LDA.l $7EF403
  CPX.b #$1C : BCS .ext_or_skip
    STA.l $7EF3E7, X
    BRA .zero_check
  .ext_or_skip
  CPX.b #$1C : BNE +
    STA.l GamesDungeon1C
    BRA .zero_check
  +
  CPX.b #$1E : BNE .zero_check
    STA.l GamesDungeon1E
  .zero_check
  CPX.b #$08 : BEQ .aga_tower
    LDA.w #$0000
    STA.l $7EF403
  .aga_tower
  SEP #$20
  PLX
  RTL
}

OOSX_StageA_CodeEnd:
print "OOSX Bank68 Free Tail ($68BFFF): ", dec($68C000-OOSX_StageA_CodeEnd), " bytes"
assert pc() <= $68C000, "Stage A OOSX tail/helpers exceeded $68:BFFF (Stage B starts at $68:C000)"

; 1. Overworld Exits ($00..$FF) Dispatcher ($6C:9800..$6C:9BFF)
; Above horse_park_anywhere.asm ($6C:9000..$6C:97FF) and well below colorsub_lut ($6C:C000).
; Entered from $02:E4C2 (after VillageBar_ExitPrecheck) with M=16, X=8, DBR=$02, A=$A0.
if read4(!OOSX_META_ADDR) != !OOSX_MAGIC_32
  for oosx_p6c = $6C9800..$6C9A00
    assert read1(!oosx_p6c) == $00, "Bank $6C:9800..$6C:99FF slot already occupied"
  endfor
endif

org $6C9800 ; @manifest-org-bank=$6C

OOSX_CheckExpandedExit:
{
  LDX.b $10 : CPX.b #$1A : BNE OOSX_CheckExpandedExit_NotCredits
    JML $02E4D4 ; OracleCredits_ExitHook (.credits) expects M=16, X=8, DBR=$02
}

OOSX_CheckExpandedExit_NotCredits:
{
  ; Shared 2-half Room $0102 (SW: Ent $40 Bug Net Kid; SE: Ent $7C Vasu Ring Shop):
  ; bypass legacy fixed Exit #55 -> OW $23 so both halves return cleanly via the
  ; cached OW doorway ($7EC140-$7EC171) in whichever world Link entered from.
  CMP.w #$0102 : BNE .scan_exits
    JML $02E4CE  ; M=16, X=8, DBR=$02 -> LoadCachedEntranceProperties
  .scan_exits
  REP #$10     ; M=16, X=16
  LDX.w #$01FE ; row 255 * 2
  .next_exit
    CMP.l OOSX_ExitRoomId, X
    BEQ .found_exit
    DEX : DEX
    BPL .next_exit

  SEP #$10     ; M=16, X=8, DBR=$02
  JML $02E4CE  ; LoadCachedEntranceProperties -> Overworld_LoadNewScreenProperties_pre

  .found_exit
  LDA.l OOSX_ExitYScroll, X
  STA.b $E6 : STA.b $E8 : STA.w $0122 : STA.w $0124

  LDA.l OOSX_ExitXScroll, X
  STA.b $E0 : STA.b $E2 : STA.w $011E : STA.w $0120

  ; Also seed Link_Main's start-of-frame position cache ($0FC2/$0FC4). It still
  ; holds the dungeon position: Link_Main does not run during the load or the
  ; door walk-out, and the transition refusal that ends the walk-out restores
  ; $20/$22 from it (Link landed off-map at the room coords and fell; Loomi
  ; Temple $0129 -> $84, LakeSnes 2026-12-09).
  LDA.l OOSX_ExitYPlayer, X : STA.b $20 : STA.l $7E0FC4
  LDA.l OOSX_ExitXPlayer, X : STA.b $22 : STA.l $7E0FC2

  LDA.l OOSX_ExitVram, X : STA.b $84
  SEC : SBC.w #$0400 : AND.w #$0F80 : ASL A : XBA : STA.b $88
  LDA.b $84 : SEC : SBC.w #$0010 : AND.w #$003E : LSR A : STA.b $86

  LDA.l OOSX_ExitYCam, X : STA.w $0618 : DEC A : DEC A : STA.w $061A
  LDA.l OOSX_ExitXCam, X : STA.w $061C : DEC A : DEC A : STA.w $061E

  LDA.w #$0002 : STA.b $2F
  LDA.l OOSX_ExitDoorType1, X : STA.w $0696
  LDA.l OOSX_ExitDoorType2, X : STA.w $0698

  TXA : LSR A : TAX
  SEP #$20 ; M=8, X=16

  LDA.l OOSX_ExitMapId, X
  STA.b $8A : STA.w $040A
  STZ.b $8B : STZ.w $040B

  LDA.l OOSX_ExitScrollModY, X
  STA.w $0624 : STZ.w $0625
  ASL A : BCC + : DEC.w $0625 : +

  LDA.l OOSX_ExitScrollModX, X
  STA.w $0628 : STZ.w $0629
  ASL A : BCC + : DEC.w $0629 : +

  REP #$20 ; M=16, X=16
  LDA.w #$0000 : SEC : SBC.w $0624 : STA.w $0626
  LDA.w #$0000 : SEC : SBC.w $0628 : STA.w $062A

  SEP #$10 ; M=16, X=8, DBR=$02
  JML $02E58A ; Overworld_LoadNewScreenProperties_pre (PLB, then M=16)
}

assert pc() <= $6C9A00, "OOSX_CheckExpandedExit exceeded $6C:9800..$6C:99FF slice"

; ----------------------------------------------------------------------------
; OOSD v1 — Expanded Dungeon IDs ($00..$3E even IDs = 32 dungeons, $6C:9A00..$6C:9DFF)
; DBR INVARIANT: Bank $6C (>= $40) does NOT mirror $0000-$1FFF. Keep caller DBR
; untouched and read WRAM/SRAM/ROM tables via 24-bit .l addressing!
; ----------------------------------------------------------------------------
org $6C9A00 ; @manifest-org-bank=$6C

OOSD_Header:
  db $4F, $4F, $53, $44                   ; +0x00: ASCII "OOSD"
  dw $0001                                ; +0x04: schema version (1)
  db $20                                  ; +0x06: total even dungeon capacity (32)
  db $40                                  ; +0x07: max exclusive even dungeon ID ($40 => $00..$3E)
  dl ExtendedDungeonKeys    : db $00      ; +0x08: 16B Small Key slots ($20..$3E)
  dl ExtendedDungeonCompass : db $00      ; +0x0C: 2B Chest Key / Compass bitmask ($20..$3E)
  dl ExtendedDungeonBigKey  : db $00      ; +0x10: 2B Boss Key / Big Key bitmask ($20..$3E)
  dl ExtendedDungeonMap     : db $00      ; +0x14: 2B Dungeon Map bitmask ($20..$3E)
assert pc() == $6C9A18

; Entry: M=8, X=8, X = $040C. Exit: M=16, X=8, A = 16-bit bitmask (0 if X >= $40 or odd).
; When $20 <= X < $40 and direct-page pointer [$00..$02] points at $7EF364/$7EF366/$7EF368
; (AncillaAdd_ItemReceipt for Compass $25, Big Key $32, Map $33), transparently redirects
; [$00..$01] to ExtendedDungeonCompass / ExtendedDungeonBigKey / ExtendedDungeonMap.
; Note: Item $33 (Oracle Secret Scroll) is intercepted earlier at $09:86A7 by
; ItemReceipt_SecretScroll (Items/ocarina.asm), which writes ScrollsFound ($7EF3BF)
; for D1-D8 only and jumps to $09:86B9 (clean no-op) for dungeon IDs >= $20; $7EF47F
; remains available for direct map writers and future non-scroll map receipts.
OOSD_LoadItemReceiptMask:
{
  CPX.b #$40 : BCS .oob
  TXA : BIT.b #$01 : BNE .oob
  CPX.b #$20 : BCS .ext
  REP #$20
  LDA.l OOSX_ItemReceiptMasks, X
  RTL
.ext
  LDA.b $02 : CMP.b #$7E : BNE .ext_mask_only
  REP #$20
  LDA.b $00
  CMP.w #$F364 : BNE .chk_bk
    LDA.w #ExtendedDungeonCompass&$FFFF : STA.b $00 : BRA .ext_load
.chk_bk
  CMP.w #$F366 : BNE .chk_map
    LDA.w #ExtendedDungeonBigKey&$FFFF  : STA.b $00 : BRA .ext_load
.chk_map
  CMP.w #$F368 : BNE .ext_load
    LDA.w #ExtendedDungeonMap&$FFFF     : STA.b $00
.ext_load
  PHX
  SEP #$20
  TXA : SEC : SBC.b #$20 : TAX
  REP #$20
  LDA.l OOSX_ItemReceiptMasks, X
  PLX
  RTL
.ext_mask_only
  REP #$20
  BRA .ext_load
.oob
  REP #$20
  LDA.w #$0000
  RTL
}

; Exit: A = small key count for $040C ($00..$3E even; $FF if outside dungeon), P/X/DBR preserved.
; Every even ID owns one slot. Vanilla aliased $02 (Hyrule Castle) onto $00's slot
; $7EF37C; Oracle's $00 is S3 Shrine of Courage (scawful 2026-10-19: "give S3 its own
; dungeon ID $00 so keys and maps stop leaking"), so $02 now uses $7EF37D.
OOSD_LoadDungeonKeys:
{
  PHP : SEP #$30
  PHX
  LDA.l $7E040C
  CMP.b #$40 : BCS .not_dungeon
  BIT.b #$01 : BNE .not_dungeon
  CMP.b #$20 : BCS .slot_ext
  CMP.b #$1C : BEQ .slot_1c
  CMP.b #$1E : BEQ .slot_1e
  LSR A : TAX ; $02 keeps its own slot $7EF37D (no vanilla $02->$00 alias)
  LDA.l $7EF37C, X
  BRA .done
.slot_1c
  LDA.l KeysDungeon1C
  BRA .done
.slot_1e
  LDA.l KeysDungeon1E
  BRA .done
.slot_ext
  SEC : SBC.b #$20
  LSR A : TAX
  LDA.l ExtendedDungeonKeys, X
  BRA .done
.not_dungeon
  LDA.b #$FF
.done
  PLX
  PLP
  RTL
}

; Stores $7EF36F into $040C's slot ($00..$3E even); safe no-op for >= $40 or odd.
OOSD_SaveDungeonKeys:
{
  PHP : SEP #$30
  PHX
  LDA.l $7E040C
  CMP.b #$40 : BCS .done
  BIT.b #$01 : BNE .done
  CMP.b #$20 : BCS .slot_ext
  CMP.b #$1C : BEQ .slot_1c
  CMP.b #$1E : BEQ .slot_1e
  LSR A : TAX ; $02 keeps its own slot $7EF37D (no vanilla $02->$00 alias)
  LDA.l $7EF36F
  STA.l $7EF37C, X
  BRA .done
.slot_1c
  LDA.l $7EF36F
  STA.l KeysDungeon1C
  BRA .done
.slot_1e
  LDA.l $7EF36F
  STA.l KeysDungeon1E
  BRA .done
.slot_ext
  SEC : SBC.b #$20
  LSR A : TAX
  LDA.l $7EF36F
  STA.l ExtendedDungeonKeys, X
.done
  PLX
  PLP
  RTL
}

; Shared 32-dungeon ownership checks ($00..$3E even IDs).
; Entry: M=16, X=16. Exit: M=16, X=16, A = masked 16-bit bit (Z=1 if missing, Z=0 if owned).
; Preserves X, Y, DBR, Carry, V, I, D (PHP/PLP + ORA #$0000 refreshes N/Z cleanly).
OOSD_CheckCompass_Long:
{
  PHP : PHX
  LDA.l $7E040C : AND.w #$00FF
  CMP.w #$0040 : BCS .no
  BIT.w #$0001 : BNE .no
  CMP.w #$0020 : BCS .ext
  TAX
  LDA.l CompassSet1
  AND.l OOSX_ItemReceiptMasks, X
  PLX : PLP : ORA.w #$0000 : RTL
.ext
  SEC : SBC.w #$0020 : TAX
  LDA.l ExtendedDungeonCompass
  AND.l OOSX_ItemReceiptMasks, X
  PLX : PLP : ORA.w #$0000 : RTL
.no
  LDA.w #$0000
  PLX : PLP : ORA.w #$0000 : RTL
}

; Big chest key hook ($01:EC19). Wind Tribe Tower rooms have no dungeon id
; ($040C >= $40), so their big chest (2F $012E Roc's Cape) opens without a key
; (scawful 2026-12-09: "Big chest, no key"). Every other room and both menus
; keep OOSD_CheckCompass_Long unchanged. Entry/exit as OOSD_CheckCompass_Long.
OOSD_BigChestKeyCheck_Long:
{
  PHP
  LDA.l $7E040C : AND.w #$00FF : CMP.w #$0040 : BCC .compass
  LDA.l $7E00A0
  CMP.w #$00F7 : BEQ .keyless
  CMP.w #$012E : BEQ .keyless
  CMP.w #$013B : BEQ .keyless
  CMP.w #$013F : BEQ .keyless
.compass
  PLP
  JML OOSD_CheckCompass_Long
.keyless
  LDA.w #$0001
  PLP : ORA.w #$0000 : RTL
}

OOSD_CheckBigKey_Long:
{
  PHP : PHX
  LDA.l $7E040C : AND.w #$00FF
  CMP.w #$0040 : BCS .no
  BIT.w #$0001 : BNE .no
  CMP.w #$0020 : BCS .ext
  TAX
  LDA.l BigKeySet1
  AND.l OOSX_ItemReceiptMasks, X
  PLX : PLP : ORA.w #$0000 : RTL
.ext
  SEC : SBC.w #$0020 : TAX
  LDA.l ExtendedDungeonBigKey
  AND.l OOSX_ItemReceiptMasks, X
  PLX : PLP : ORA.w #$0000 : RTL
.no
  LDA.w #$0000
  PLX : PLP : ORA.w #$0000 : RTL
}

OOSD_CheckMap_Long:
{
  PHP : PHX
  LDA.l $7E040C : AND.w #$00FF
  CMP.w #$0040 : BCS .no
  BIT.w #$0001 : BNE .no
  CMP.w #$0020 : BCS .ext
  TAX
  LDA.l DungeonMapSet1
  AND.l OOSX_ItemReceiptMasks, X
  PLX : PLP : ORA.w #$0000 : RTL
.ext
  SEC : SBC.w #$0020 : TAX
  LDA.l ExtendedDungeonMap
  AND.l OOSX_ItemReceiptMasks, X
  PLX : PLP : ORA.w #$0000 : RTL
.no
  LDA.w #$0000
  PLX : PLP : ORA.w #$0000 : RTL
}

OOSD_Bank6C_End:
print "OOSD Bank6C Free Space ($6C9E00): ", dec($6C9E00-OOSD_Bank6C_End), " bytes"
assert pc() <= $6C9E00, "OOSD Bank $6C routines exceeded $6C:9A00..$6C:9DFF slice"

; ----------------------------------------------------------------------------
; Vanilla Runtime Hook Sites (Banks $00, $01, $02, $09, $1B)
; ----------------------------------------------------------------------------

; 256 Exits hook right after VillageBar_ExitPrecheck ($02:E4BD..$02:E4C1)
!oosx_exit_site_ok = 0
if read1($02E4C2) == $5C
  !oosx_exit_site_ok #= 1
elseif read2($02E4C2) == $10F0
  if read3($02E4C4) == $0180C9
    !oosx_exit_site_ok #= 1
  endif
endif
assert !oosx_exit_site_ok == 1, "LoadOverworldFromUnderworld exit branch moved"
org $02E4C2 ; @hook module=Overworld name=OOSX_CheckExpandedExit kind=jml target=OOSX_CheckExpandedExit expected_m=16 expected_x=8 expected_exit_m=16 expected_exit_x=8 protected_size=4
  JML OOSX_CheckExpandedExit
assert pc() == $02E4C6

; 64 Holes hook inside Overworld_GetPitDestination
assert read4($1BB88E) == $A50024A2 || read1($1BB88E) == $5C, "Overworld_GetPitDestination loop start moved"
org $1BB88E ; @hook module=Overworld name=OOSX_FindHoleDestination kind=jml target=OOSX_FindHoleDestination expected_m=16 expected_x=16 expected_exit_m=8 expected_exit_x=8 protected_size=4
  JML OOSX_FindHoleDestination
assert pc() == $1BB892

; 512 Chests hooks inside OpenItemChest (leaving $01:EBF5 CPX length clean)
!oosx_chest_beq #= read2($01EBF8)
assert read1($01EBF5) == $E0, "OpenItemChest CPX moved"
assert !oosx_chest_beq == $E6F0 || !oosx_chest_beq == $44F0, "OpenItemChest BEQ moved"
assert read3($01EBFB) == $01E96E || read3($01EBFB) == $68B880, "OpenItemChest chest pointer 1 moved"
assert read3($01EC0A) == $01E970 || read3($01EC0A) == $68B882, "OpenItemChest chest pointer 2 moved"
assert read3($01EC10) == $01E96E || read3($01EC10) == $68B880, "OpenItemChest chest pointer 3 moved"
assert read4($01EC3A) == $0402ADFA || read1($01EC3A) == $5C, "OpenItemChest .small_chest moved"

org $01EBF8 ; @hook module=Dungeons name=OOSX_OpenItemChest_Branch kind=data expected_m=none expected_x=none protected_size=2
  db $F0, $44 ; BEQ $01EC3E (ShipC3_ChestLookup)
org $01EBFB ; @hook module=Dungeons name=OOSX_OpenItemChest_Ptr1 kind=data expected_m=none expected_x=none protected_size=3
  dl OOSX_Chests
org $01EC0A ; @hook module=Dungeons name=OOSX_OpenItemChest_Ptr2 kind=data expected_m=none expected_x=none protected_size=3
  dl OOSX_Chests+2
org $01EC10 ; @hook module=Dungeons name=OOSX_OpenItemChest_Ptr3 kind=data expected_m=none expected_x=none protected_size=3
  dl OOSX_Chests
org $01EC3A ; @hook module=Dungeons name=OOSX_SmallChest_Open kind=jml target=OOSX_SmallChest_Open expected_m=16 expected_x=16 expected_exit_m=16 expected_exit_x=16 protected_size=4
  JML OOSX_SmallChest_Open
assert pc() == $01EC3E

; 16 Dungeon IDs hooks
!oosx_receipt_ok = 0
if read1($0986AE) == $22
  !oosx_receipt_ok #= 1
elseif read4($0986AE) == $CCBD20C2
  if read1($0986B2) == $85
    !oosx_receipt_ok #= 1
  endif
endif
assert !oosx_receipt_ok == 1, "AncillaAdd_ItemReceipt dungeon mask load moved"
org $0986AE ; @hook module=Dungeons name=OOSX_LoadItemReceiptMask kind=jsl target=OOSX_LoadItemReceiptMask expected_m=8 expected_x=8 expected_exit_m=16 expected_exit_x=8 protected_size=5
  JSL OOSX_LoadItemReceiptMask
  NOP
assert pc() == $0986B3

assert read4($02824D) == $C9040CAD || read1($02824D) == $22, "Underworld_Load key restore 1 moved"
org $02824D ; @hook module=Dungeons name=OOSX_LoadDungeonKeys_A kind=jsl target=OOSX_LoadDungeonKeys expected_m=8 expected_x=8 expected_exit_m=8 expected_exit_x=8 protected_size=19
  JSL OOSX_LoadDungeonKeys
  BRA .after_02824D
  NOP #13
.after_02824D:
assert pc() == $028260

assert read4($029B27) == $C9040CAD || read1($029B27) == $22, "Underworld_Load key restore 2 moved"
org $029B27 ; @hook module=Dungeons name=OOSX_LoadDungeonKeys_B kind=jsl target=OOSX_LoadDungeonKeys expected_m=8 expected_x=8 expected_exit_m=8 expected_exit_x=8 protected_size=19
  JSL OOSX_LoadDungeonKeys
  BRA .after_029B27
  NOP #13
.after_029B27:
assert pc() == $029B3A

assert read4($02A1C7) == $C9040CAD || read1($02A1C7) == $5C, "SaveDungeonKeys moved"
org $02A1C7 ; @hook module=Dungeons name=OOSX_SaveDungeonKeys_A kind=jml target=OOSX_SaveDungeonKeys expected_m=8 expected_x=8 expected_exit_m=8 expected_exit_x=8 protected_size=4
  JML OOSX_SaveDungeonKeys
assert pc() == $02A1CB

assert read4($09F571) == $C9040CAD || read1($09F571) == $22, "GameOver SaveDungeonKeys site moved"
org $09F571 ; @hook module=Dungeons name=OOSX_SaveDungeonKeys_GameOver kind=jsl target=OOSX_SaveDungeonKeys expected_m=8 expected_x=8 expected_exit_m=8 expected_exit_x=8 protected_size=23
  JSL OOSX_SaveDungeonKeys
  BRA .after_09F571
  NOP #17
.after_09F571:
assert pc() == $09F588

assert read4($00F9DD) == $AE20C2DA || read1($00F9DD) == $5C, "SaveDeathCount moved"
org $00F9DD ; @hook module=Dungeons name=OOSX_SaveDeathCount kind=jml target=OOSX_SaveDeathCount expected_m=8 expected_x=8 expected_exit_m=8 expected_exit_x=8 protected_size=4
  JML OOSX_SaveDeathCount
assert pc() == $00F9E1

pullpc

; =========================================================
; Crash handler: native BRK/COP -> SRAM crash record + crash screen
;
; Vanilla ALTTP never executes BRK or COP. Its native BRK vector points at
; $00:FFFF and its COP vector at an RTI ($00:822C), so a runaway PC that hits
; a $00 or $02 byte either runs garbage or silently continues. With
; !ENABLE_CRASH_HANDLER both native vectors enter this handler, which records
; the CPU and game state in cartridge SRAM and halts on a red screen.
;
; Emulation-mode vectors are not hooked: the CPU is in emulation mode only for
; the first instructions of Reset (SEI already set), and emulation BRK shares
; $FFFE with IRQ, so changing it would alter the IRQ path for no reachable case.
;
; Entry contract (both entries): reached by JML from the bank $00 stubs, with
; the BRK/COP frame (P, PCL, PCH, PB) on the stack. No assumption is made about
; M/X, D, DBR or whether SP points at WRAM. The handler never returns; only
; reset leaves the halt loop.
;
; ROM: stubs at $0089C2..$0089C9 (vanilla NULL_0089C2, $0089C2-$0089DF);
;      handler at $6E9C00..$6E9FFF (tail of the bank $6E debug console bank,
;      after DebugMenu_Bank6EEnd).
; SRAM: crash record at $701E00..$701E3F, inside FREESRAM ($701E00-$701FFD;
;      see Core/ram.asm). No save slot, slot mirror, checksum, copy or erase
;      routine reaches $701E00: slots and mirrors end at $701DFF and the only
;      write above them is SRAMOFF ($701FFE).
; Decoder: Scripts/QA/crash_record.py (offsets below must match it).
; =========================================================

; --- Crash record layout (64 bytes, little-endian) ---
!CrashRecordVersion = $01

CrashRecord             = $701E00 ; 4 B  magic "OOCR"
CrashRecord_Version     = $701E04 ; u8   !CrashRecordVersion
CrashRecord_Cause       = $701E05 ; u8   1 = BRK, 2 = COP
CrashRecord_Count       = $701E06 ; u16  crashes since the record was valid (saturates)
CrashRecord_A           = $701E08 ; u16
CrashRecord_X           = $701E0A ; u16
CrashRecord_Y           = $701E0C ; u16
CrashRecord_SP          = $701E0E ; u16  SP after the CPU pushed the 4-byte frame
CrashRecord_D           = $701E10 ; u16
CrashRecord_DBR         = $701E12 ; u8
CrashRecord_P           = $701E13 ; u8   stacked P
CrashRecord_PC          = $701E14 ; u16  stacked PC (= BRK/COP address + 2)
CrashRecord_PB          = $701E16 ; u8   stacked PB
CrashRecord_Module      = $701E17 ; u8   $7E0010
CrashRecord_Submodule   = $701E18 ; u8   $7E0011
CrashRecord_Indoor      = $701E19 ; u8   $7E001B
CrashRecord_Room        = $701E1A ; u16  $7E00A0
CrashRecord_Area        = $701E1C ; u8   $7E008A
CrashRecord_Frame       = $701E1D ; u8   $7E001A
CrashRecord_Stack       = $701E1E ; 16 B $00:(SP+5)..(SP+20), above the frame
CrashRecord_Reserved    = $701E2E ; 16 B zero
CrashRecord_Checksum    = $701E3E ; u16  sum of the 31 words $701E00..$701E3D
CrashRecord_End         = $701E40

assert CrashRecord_End <= $701FFE, "Crash record overlaps SRAMOFF ($701FFE)"

if !ENABLE_CRASH_HANDLER == 1

pushpc

; Bank $00 stubs: vectors are 16-bit, so the entry must live in bank $00.
org $0089C2 ; @hook module=Core name=CrashHandler_Stubs kind=jml target=CrashHandler_BrkEntry note=vanilla_NULL_0089C2
  assert read4($0089C2) == $FFFFFFFF && read4($0089C6) == $FFFFFFFF, "NULL_0089C2 free space occupied"
CrashHandler_BrkStub:
  JML CrashHandler_BrkEntry|$800000
CrashHandler_CopStub:
  JML CrashHandler_CopEntry|$800000
assert pc() <= $0089E0, "Crash handler stubs exceeded NULL_0089C2 ($0089C2-$0089DF)"

org $00FFE4 ; @hook module=Core name=CrashHandler_Vectors kind=data note=native_COP_BRK
  assert read2($00FFE4) == $822C && read2($00FFE6) == $FFFF, "Native COP/BRK vectors are not vanilla"
  dw CrashHandler_CopStub&$FFFF ; native COP
  dw CrashHandler_BrkStub&$FFFF ; native BRK

if !DISABLE_MENU == 0
  assert DebugMenu_Bank6EEnd <= $6E9C00, "Debug console overlapped the crash handler slice ($6E9C00)"
endif

org $6E9C00 ; @manifest-org-bank=$6E
CrashHandler_Bank6EStart:

CrashHandler_BrkEntry:
{
  REP #$30
  STA.l CrashRecord_A
  TXA : STA.l CrashRecord_X
  LDX.w #$0001
  BRA CrashHandler_Capture
}

CrashHandler_CopEntry:
{
  REP #$30
  STA.l CrashRecord_A
  TXA : STA.l CrashRecord_X
  LDX.w #$0002
  ; fall through
}

; X = cause, M=16 X=16. Long addressing only until D and SP are known.
CrashHandler_Capture:
{
  SEI
  ; Mask NMI first: an NMI taken here with an overflowed SP would RTI from
  ; bank $00 ROM and never reach the capture (review 2026-12-05). A and X
  ; are already saved; X (cause) survives the 8-bit stores.
  SEP #$20
  LDA.b #$00
  STA.l $004200 ; NMI, IRQ and auto-joypad off
  STA.l $00420C ; HDMA off
  REP #$20
  TYA : STA.l CrashRecord_Y
  TSC : STA.l CrashRecord_SP
  TDC : STA.l CrashRecord_D
  SEP #$20
  LDA.b #$80 : STA.l $002100 ; force blank
  TXA : STA.l CrashRecord_Cause
  LDA $01,S : STA.l CrashRecord_P
  LDA $04,S : STA.l CrashRecord_PB
  REP #$20
  LDA $02,S : STA.l CrashRecord_PC

  ; Copy 16 bytes above the frame through a pointer at WRAM $00-$02.
  ; Known limit: if the crashed SP is $FFFA-$FFFD the snapshot window covers
  ; $0000-$0002, so those 3 stack bytes show the pointer instead. Registers,
  ; P, PC and PB are unaffected (review 2026-12-05).
  LDA.w #$0000 : TCD
  TSC : CLC : ADC.w #$0005 : STA.b $00
  SEP #$20
  STZ.b $02
  LDY.w #$0000
  .stack
    LDA.b [$00], Y
    TYX
    STA.l CrashRecord_Stack, X
    INY
  CPY.w #$0010 : BNE .stack

  ; The stack bytes are saved; now use a known stack for PHB/PLB/JSR.
  REP #$30
  LDX.w #$01FF : TXS
  SEP #$20
  PHB : PLA : STA.l CrashRecord_DBR

  LDA.l $7E0010 : STA.l CrashRecord_Module
  LDA.l $7E0011 : STA.l CrashRecord_Submodule
  LDA.l $7E001B : STA.l CrashRecord_Indoor
  LDA.l $7E008A : STA.l CrashRecord_Area
  LDA.l $7E001A : STA.l CrashRecord_Frame
  REP #$20
  LDA.l $7E00A0 : STA.l CrashRecord_Room

  ; DBR = SRAM bank for the record header, counter and checksum.
  SEP #$20
  LDA.b #CrashRecord>>16 : PHA : PLB
  REP #$20
  LDX.w #$0001
  LDA.w CrashRecord&$FFFF : CMP.w #$4F4F : BNE .fresh
  LDA.w (CrashRecord+2)&$FFFF : CMP.w #$5243 : BNE .fresh
  LDA.w CrashRecord_Version&$FFFF : AND.w #$00FF : CMP.w #!CrashRecordVersion : BNE .fresh
    LDA.w CrashRecord_Count&$FFFF : INC : BNE .count
      DEC ; saturate at $FFFF
    .count
    TAX
  .fresh
  TXA : STA.w CrashRecord_Count&$FFFF
  LDA.w #$4F4F : STA.w CrashRecord&$FFFF       ; "OO"
  LDA.w #$5243 : STA.w (CrashRecord+2)&$FFFF   ; "CR"
  SEP #$20
  LDA.b #!CrashRecordVersion : STA.w CrashRecord_Version&$FFFF
  REP #$20
  LDX.w #CrashRecord_Reserved-CrashRecord
  .reserved
    STZ.w CrashRecord&$FFFF, X
    INX : INX
  CPX.w #CrashRecord_Checksum-CrashRecord : BNE .reserved
  LDA.w #$0000
  LDX.w #$0000
  .sum
    CLC : ADC.w CrashRecord&$FFFF, X
    INX : INX
  CPX.w #CrashRecord_Checksum-CrashRecord : BNE .sum
  STA.w CrashRecord_Checksum&$FFFF

  ; Crash screen: mode 0, BG1 only, own 2bpp hex font at VRAM $0000,
  ; tilemap at VRAM $7C00. Direct page = $2100 for the PPU registers.
  LDA.w #$2100 : TCD
  SEP #$20
  STZ.b $05 ; BGMODE 0
  STZ.b $06 ; MOSAIC
  LDA.b #$7C : STA.b $07 ; BG1SC = $7C00, 32x32
  STZ.b $0B ; BG12NBA: BG1 chars at $0000
  STZ.b $0D : STZ.b $0D ; BG1HOFS
  STZ.b $0E : STZ.b $0E ; BG1VOFS
  STZ.b $23 : STZ.b $24 : STZ.b $25 ; window masks
  LDA.b #$01 : STA.b $2C ; TM = BG1
  STZ.b $2D : STZ.b $2E : STZ.b $2F
  STZ.b $30 : STZ.b $31 ; color math off
  STZ.b $33 ; SETINI
  LDA.b #$80 : STA.b $15 ; VMAIN: increment after $2119
  REP #$20
  STZ.b $16
  LDX.w #$0008
  .blank_tile
    STZ.b $18
    DEX
  BNE .blank_tile
  LDX.w #$0000
  .font
    LDA.l CrashHandler_Font, X : AND.w #$00FF : STA.b $18
    INX
  CPX.w #$0080 : BNE .font
  LDA.w #$7C00 : STA.b $16
  LDX.w #$0400
  .clear_map
    STZ.b $18
    DEX
  BNE .clear_map
  SEP #$20
  STZ.b $21
  LDA.b #$10 : STA.b $22 : STZ.b $22 ; color 0 (backdrop): dark red
  LDA.b #$FF : STA.b $22 : LDA.b #$7F : STA.b $22 ; color 1: white

  ; Row 2: cause  PB:PC  room  module sub  area  indoor
  REP #$20
  LDA.w #$7C42 : STA.b $16
  LDX.w #$0000
  .header
    LDA.l CrashHandler_HeaderBytes, X : AND.w #$00FF
    CMP.w #$00FF : BEQ .header_done
    CMP.w #$00FE : BNE .header_byte
      STZ.b $18
      BRA .header_next
    .header_byte
    TAY
    SEP #$20
    LDA.w CrashRecord&$FFFF, Y
    JSR CrashHandler_PutHex
    REP #$20
  .header_next
    INX
  BRA .header
  .header_done

  ; Rows 4-11: the whole 64-byte record, 8 bytes per row.
  LDX.w #$0000
  .dump
    TXA : AND.w #$0007 : BNE .dump_byte
      TXA : ASL #2 : CLC : ADC.w #$7C82 : STA.b $16
    .dump_byte
    SEP #$20
    LDA.w CrashRecord&$FFFF, X
    JSR CrashHandler_PutHex
    REP #$20
    STZ.b $18
    INX
  CPX.w #CrashRecord_End-CrashRecord : BNE .dump

  SEP #$20
  LDA.b #$0F : STA.b $00 ; screen on, full brightness

  ; NMI and IRQ are off and I is set: only reset leaves this loop.
  .halt
    WAI
  BRA .halt
}

; A (8-bit) -> two tiles; tile n+1 is hex digit n. D = $2100.
CrashHandler_PutHex:
{
  PHA
  LSR #4 : INC : STA.b $18 : STZ.b $19
  PLA
  AND.b #$0F : INC : STA.b $18 : STZ.b $19
  RTS
}

; Record offsets for the header row; $FE = blank, $FF = end.
CrashHandler_HeaderBytes:
  db $05, $FE
  db $16, $15, $14, $FE
  db $1B, $1A, $FE
  db $17, $18, $FE
  db $1C, $FE
  db $19, $FF

; 1bpp glyphs for 0-9, A-F (bitplane 0; bitplane 1 written as zero).
CrashHandler_Font:
  db $3C, $66, $6E, $76, $66, $66, $3C, $00 ; 0
  db $18, $38, $18, $18, $18, $18, $7E, $00 ; 1
  db $3C, $66, $06, $0C, $30, $60, $7E, $00 ; 2
  db $3C, $66, $06, $1C, $06, $66, $3C, $00 ; 3
  db $0C, $1C, $3C, $6C, $7E, $0C, $0C, $00 ; 4
  db $7E, $60, $7C, $06, $06, $66, $3C, $00 ; 5
  db $3C, $60, $7C, $66, $66, $66, $3C, $00 ; 6
  db $7E, $06, $0C, $18, $30, $30, $30, $00 ; 7
  db $3C, $66, $66, $3C, $66, $66, $3C, $00 ; 8
  db $3C, $66, $66, $3E, $06, $0C, $38, $00 ; 9
  db $18, $3C, $66, $66, $7E, $66, $66, $00 ; A
  db $7C, $66, $66, $7C, $66, $66, $7C, $00 ; B
  db $3C, $66, $60, $60, $60, $66, $3C, $00 ; C
  db $78, $6C, $66, $66, $66, $6C, $78, $00 ; D
  db $7E, $60, $60, $7C, $60, $60, $7E, $00 ; E
  db $7E, $60, $60, $7C, $60, $60, $60, $00 ; F

CrashHandler_Bank6EEnd:
assert pc() <= $6EA000, "Crash handler exceeded its $6E9C00-$6E9FFF slice"
print "Bank6E CrashHandler End:        ", pc, " (", dec($6EA000-pc()), " B free in slice)"

pullpc

endif

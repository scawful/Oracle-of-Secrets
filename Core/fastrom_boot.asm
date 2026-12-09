; Selective High-Bank FastROM ($420D = #$01, header $7FD5 = $30, $7FD7 = $0C).
; Keeps vanilla banks $00-$3F at 2.68 MHz while running $80+ high banks at 3.58 MHz.
pushpc
assert read1($00FFD5) == $20 && read1($00FFD7) == $0A, "Unexpected ROM header $FFD5/$FFD7 before FastROM patch"
org $00FFD5 : db $30 ; FastROM LoROM
org $00FFD7 : db $0C ; 4 MB (32 Mbit)

org $00802F ; @hook module=Core name=Reset_EnableFastROM kind=jsl target=FastRom_BootInit expected_m=8 expected_x=8 expected_exit_m=8 expected_exit_x=8 protected_size=5
  assert read4($00802F) == $008D81A9 && read1($008033) == $42, "Reset $4200 init at $00802F moved"
  JSL FastRom_BootInit|$800000
  NOP
  assert pc() == $008034

org $688800 ; @manifest-org-bank=$68
assert NmiArbiter_Bank68End <= $688800, "NmiArbiter Bank $68 overlapped $688800 allocation"
FastRom_BootInit:
{
  LDA.b #$01 : STA.l $00420D
  ; InitializeMemoryAndSRAM clears $7E0000-$7E1FFF only; zero !LyraStripe_Req
  ; ($7F80BE/$7F80BF) before NMI enable so non-zero RAM power-on cannot trigger
  ; Lyra_StripeStashFill/Commit before the first stripe scroll.
  ; Same for CsDir_HitStopTmr ($7FF79E): a stale count would freeze sprites.
  LDA.b #$00 : STA.l $7F80BE : STA.l $7F80BF : STA.l $7FF79E
  LDA.b #$81 : STA.l $004200
  RTL
}
FastRom_BootInit_End:
; $688820-$6888FF: Overworld_LyraWordMemo (Overworld/tile_type_fast.asm).
assert pc() <= $688820, "FastRom_BootInit exceeded $688800..$68881F"
assert pc() <= $688900, "FastRom_BootInit exceeded $688800..$6888FF"
pullpc

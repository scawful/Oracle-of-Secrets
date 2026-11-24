; D3 scene staging now lives in Dungeons/d3_prison.asm (Bank $55).
; Keep Guard_CheckDamageToLink_CaptureWrapper as a clean pass-through so
; Sprites/Enemies/stalfos_patrol.asm still links without custom_guard.asm
; claiming $08C43B (Ancilla22_ItemReceipt).
if !ENABLE_D3_PRISON_SEQUENCE == 1

Guard_CheckDamageToLink_CaptureWrapper:
{
  JML $06F121 ; Sprite_CheckDamageToLink_long: preserve native Carry/$0FDC
}

endif

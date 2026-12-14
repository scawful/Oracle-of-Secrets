; Static OBJ metadata and DMA spans from the Yaze sprite-pose-pack layout.
; Eight entries per pose, including padding. The count excludes padding.
CastleFull_Count:
  db 28,28,28,28,28,28,28,28
  db 24,28,28,16,24,24
CastleFull_DX:
  dw -2,-10,6,22,-10,-2,14,-10
  dw -1,-1,7,-9,7,-9,7,-8
  dw 14,14,-10,6,22,-10,6,-12
  dw -2,-2,6,-10,22,-2,14,-10
  dw -8,-8,0,-8,16,-8,8,-8
  dw 11,-13,-5,11,-13,-5,11,-12
  dw -3,13,-11,-11,-3,13,-3,-10
  dw -6,2,-30,-14,18,2,18,-30
  dw -14,2,-22,18,2,18,-21,-21
  dw -11,5,-43,-27,21,-3,13,-42
  dw 4,-4,4,-4,-4,4,-4,-4
  dw -8,8,-8,8,-8,-8,-8,-8
  dw -8,0,-8,16,-8,8,-8,-8
  dw -8,0,8,-8,8,0,-8,-8
CastleFull_FlipDX:
  dw 10,10,-6,-14,18,2,-14,18
  dw 9,9,1,9,-7,9,-7,16
  dw -6,-6,10,-6,-14,10,-6,20
  dw 10,10,-6,10,-14,2,-14,18
  dw 8,16,0,16,-8,8,-8,16
  dw -11,21,5,-11,21,5,-11,20
  dw 3,-13,19,19,3,-13,3,18
  dw 14,-2,30,14,-18,-2,-18,38
  dw 14,-2,30,-10,-2,-18,29,29
  dw 11,-5,43,27,-13,3,-13,50
  dw 4,12,-4,12,12,-4,12,12
  dw 8,-8,8,-8,16,16,16,16
  dw 16,0,16,-8,8,-8,16,16
  dw 16,8,-8,8,-8,8,16,16
CastleFull_DY:
  dw -24,-16,-16,-8,0,0,0,-24
  dw -32,-24,-24,-16,-16,0,0,-32
  dw -32,-24,-16,-16,-8,0,0,-32
  dw -24,-16,-16,-8,-8,0,0,-24
  dw -32,-16,-16,-8,-8,0,0,-32
  dw -32,-16,-16,-16,-8,0,0,-32
  dw -32,-32,-24,-16,-16,-16,0,-32
  dw -19,-19,-11,-11,-11,-3,5,-24
  dw -16,-16,-8,-8,0,0,-16,-16
  dw -14,-14,-14,-6,-6,2,2,-16
  dw -24,-16,-16,-8,0,0,8,-24
  dw -16,-16,0,0,-16,-16,-16,-16
  dw -16,-16,-8,-8,0,0,-16,-16
  dw -14,-14,-14,-6,2,10,-16,-16
CastleFull_Size:
  db 0,2,2,0,0,2,2,0
  db 0,0,0,2,2,2,2,0
  db 0,0,2,2,0,2,2,0
  db 0,0,2,2,0,2,2,0
  db 2,0,2,0,0,2,2,0
  db 2,0,2,2,0,2,2,0
  db 2,2,0,0,2,2,2,0
  db 0,2,2,2,2,2,2,0
  db 2,2,0,0,2,2,0,0
  db 2,2,2,2,0,2,2,0
  db 0,0,2,0,0,2,0,0
  db 2,2,2,2,0,0,0,0
  db 0,2,0,0,2,2,0,0
  db 0,0,2,2,2,0,0,0
CastleFull_Chr0:
  db $AA,$A0,$A4,$AB,$BA,$A6,$A8,$00
  db $AA,$AB,$BA,$A0,$A4,$A6,$A8,$00
  db $AA,$AB,$A0,$A4,$BA,$A6,$A8,$00
  db $AA,$AB,$A0,$A4,$BA,$A6,$A8,$00
  db $A0,$AA,$A4,$AB,$BA,$A6,$A8,$00
  db $A0,$AC,$A4,$A6,$AD,$A8,$AA,$00
  db $A0,$A4,$AC,$AD,$A6,$A8,$AA,$00
  db $AE,$A0,$A4,$A6,$A8,$AA,$AC,$00
  db $A0,$A4,$AA,$AB,$A6,$A8,$00,$00
  db $A0,$A4,$A6,$A8,$AE,$AA,$AC,$00
  db $A6,$A7,$A0,$B6,$B7,$A4,$A8,$00
  db $A0,$A4,$A6,$A8,$00,$00,$00,$00
  db $A8,$A0,$A9,$B8,$A4,$A6,$00,$00
  db $A8,$A9,$A0,$A4,$A6,$B8,$00,$00
CastleFull_Chr1:
  db $C8,$C0,$C2,$C9,$D8,$C4,$C6,$00
  db $C8,$C9,$D8,$C0,$C2,$C4,$C6,$00
  db $C8,$C9,$C0,$C2,$D8,$C4,$C6,$00
  db $C8,$C9,$C0,$C2,$D8,$C4,$C6,$00
  db $C0,$C8,$C2,$C9,$D8,$C4,$C6,$00
  db $C0,$CA,$C2,$C4,$CB,$C6,$C8,$00
  db $C0,$C2,$CA,$CB,$C4,$C6,$C8,$00
  db $CC,$C0,$C2,$C4,$C6,$C8,$CA,$00
  db $C0,$C2,$C8,$C9,$C4,$C6,$00,$00
  db $C0,$C2,$C4,$C6,$CC,$C8,$CA,$00
  db $C4,$C5,$C0,$D4,$D5,$C2,$C6,$00
  db $C0,$C2,$C4,$C6,$00,$00,$00,$00
  db $C6,$C0,$C7,$D6,$C2,$C4,$00,$00
  db $C6,$C7,$C0,$C2,$C4,$D6,$00,$00
CastleFull_Chr2:
  db $EA,$E0,$E2,$EB,$FA,$E6,$E8,$00
  db $EA,$EB,$FA,$E0,$E2,$E6,$E8,$00
  db $EA,$EB,$E0,$E2,$FA,$E6,$E8,$00
  db $EA,$EB,$E0,$E2,$FA,$E6,$E8,$00
  db $E0,$EA,$E2,$EB,$FA,$E6,$E8,$00
  db $E0,$EC,$E2,$E6,$ED,$E8,$EA,$00
  db $E0,$E2,$EC,$ED,$E6,$E8,$EA,$00
  db $EE,$E0,$E2,$E6,$E8,$EA,$EC,$00
  db $E0,$E2,$EA,$EB,$E6,$E8,$00,$00
  db $E0,$E2,$E6,$E8,$EE,$EA,$EC,$00
  db $E6,$E7,$E0,$F6,$F7,$E2,$E8,$00
  db $E0,$E2,$E6,$E8,$00,$00,$00,$00
  db $E8,$E0,$E9,$F8,$E2,$E6,$00,$00
  db $E8,$E9,$E0,$E2,$E6,$F8,$00,$00
CastleFull_Source:
  dw CastleFull_Art0&$FFFF,CastleFull_Art1&$FFFF,CastleFull_Art2&$FFFF
  dw CastleFull_Art3&$FFFF,CastleFull_Art4&$FFFF,CastleFull_Art5&$FFFF
  dw CastleFull_Art6&$FFFF,CastleFull_Art7&$FFFF,CastleFull_Art8&$FFFF
  dw CastleFull_Art9&$FFFF,CastleFull_Art10&$FFFF,CastleFull_Art11&$FFFF
  dw CastleFull_Art12&$FFFF,CastleFull_Art13&$FFFF
CastleFull_Offset:
  dw $0000,$0100,$01C0,$02C0
  dw $0000,$0100,$01C0,$02C0
  dw $0000,$0100,$01C0,$02C0
CastleFull_Dst:
  dw $5A00,$5AA0,$5B00,$5BA0
  dw $5C00,$5C80,$5D00,$5D80
  dw $5E00,$5EA0,$5F00,$5FA0
CastleFull_Len:
  dw $0040,$00C0,$0040,$00C0
  dw $0100,$00C0,$0100,$00C0
  dw $0080,$00C0,$0080,$00C0
CastleFull_Dst2:
  dw $5A40,$5000,$5B40,$5000
  dw $5000,$5000,$5000,$5000
  dw $5E60,$5000,$5F60,$5000
CastleFull_Len2:
  dw $00C0,$0000,$00C0,$0000
  dw $0000,$0000,$0000,$0000
  dw $0080,$0000,$0080,$0000
CastleFull_Colors:
  incbin "Data/graphics/enemies/castle/colors.pal"
CastleFull_Art0: ; down0
  incbin "Data/graphics/enemies/castle/sheet.bin":$0000..$0100
  incbin "Data/graphics/enemies/castle/sheet.bin":$1CC0..$1D00
  fillbyte $00 : fill $0080
  incbin "Data/graphics/enemies/castle/sheet.bin":$0200..$0300
  incbin "Data/graphics/enemies/castle/sheet.bin":$1D00..$1D20
  fillbyte $00 : fill $00A0
  assert pc()-CastleFull_Art0 == $0380
CastleFull_Art1: ; side0
  incbin "Data/graphics/enemies/castle/sheet.bin":$0100..$0200
  incbin "Data/graphics/enemies/castle/sheet.bin":$1D20..$1D60
  fillbyte $00 : fill $0080
  incbin "Data/graphics/enemies/castle/sheet.bin":$0300..$0400
  incbin "Data/graphics/enemies/castle/sheet.bin":$1D60..$1D80
  fillbyte $00 : fill $00A0
  assert pc()-CastleFull_Art1 == $0380
CastleFull_Art2: ; up0
  incbin "Data/graphics/enemies/castle/sheet.bin":$0400..$0480
  incbin "Data/graphics/enemies/castle/sheet.bin":$04C0..$0540
  incbin "Data/graphics/enemies/castle/sheet.bin":$1D80..$1DC0
  fillbyte $00 : fill $0080
  incbin "Data/graphics/enemies/castle/sheet.bin":$0600..$0680
  incbin "Data/graphics/enemies/castle/sheet.bin":$06C0..$0740
  incbin "Data/graphics/enemies/castle/sheet.bin":$1DC0..$1DE0
  fillbyte $00 : fill $00A0
  assert pc()-CastleFull_Art2 == $0380
CastleFull_Art3: ; down1
  incbin "Data/graphics/enemies/castle/sheet.bin":$0540..$0600
  incbin "Data/graphics/enemies/castle/sheet.bin":$0800..$0840
  incbin "Data/graphics/enemies/castle/sheet.bin":$1DE0..$1E00
  incbin "Data/graphics/enemies/castle/sheet.bin":$1EC0..$1EE0
  fillbyte $00 : fill $0080
  incbin "Data/graphics/enemies/castle/sheet.bin":$0740..$0800
  incbin "Data/graphics/enemies/castle/sheet.bin":$0A00..$0A40
  incbin "Data/graphics/enemies/castle/sheet.bin":$1EE0..$1F00
  fillbyte $00 : fill $00A0
  assert pc()-CastleFull_Art3 == $0380
CastleFull_Art4: ; side1
  incbin "Data/graphics/enemies/castle/sheet.bin":$0840..$0940
  incbin "Data/graphics/enemies/castle/sheet.bin":$1F00..$1F40
  fillbyte $00 : fill $0080
  incbin "Data/graphics/enemies/castle/sheet.bin":$0A40..$0B40
  incbin "Data/graphics/enemies/castle/sheet.bin":$1F40..$1F60
  fillbyte $00 : fill $00A0
  assert pc()-CastleFull_Art4 == $0380
CastleFull_Art5: ; up1
  incbin "Data/graphics/enemies/castle/sheet.bin":$0940..$0A00
  incbin "Data/graphics/enemies/castle/sheet.bin":$0C00..$0C80
  incbin "Data/graphics/enemies/castle/sheet.bin":$1F60..$1FA0
  fillbyte $00 : fill $0040
  incbin "Data/graphics/enemies/castle/sheet.bin":$0B40..$0C00
  incbin "Data/graphics/enemies/castle/sheet.bin":$0E00..$0E80
  fillbyte $00 : fill $0080
  assert pc()-CastleFull_Art5 == $0380
CastleFull_Art6: ; downlunge
  incbin "Data/graphics/enemies/castle/sheet.bin":$0C80..$0DC0
  incbin "Data/graphics/enemies/castle/sheet.bin":$1FA0..$1FE0
  fillbyte $00 : fill $0040
  incbin "Data/graphics/enemies/castle/sheet.bin":$0E80..$0FC0
  fillbyte $00 : fill $0080
  assert pc()-CastleFull_Art6 == $0380
CastleFull_Art7: ; downslash
  incbin "Data/graphics/enemies/castle/sheet.bin":$0DC0..$0E00
  incbin "Data/graphics/enemies/castle/sheet.bin":$1000..$1140
  incbin "Data/graphics/enemies/castle/sheet.bin":$1FE0..$2000
  fillbyte $00 : fill $0020
  incbin "Data/graphics/enemies/castle/sheet.bin":$0FC0..$1000
  incbin "Data/graphics/enemies/castle/sheet.bin":$1200..$1340
  fillbyte $00 : fill $0040
  assert pc()-CastleFull_Art7 == $0380
CastleFull_Art8: ; windup
  incbin "Data/graphics/enemies/castle/sheet.bin":$1140..$1200
  incbin "Data/graphics/enemies/castle/sheet.bin":$1400..$1440
  incbin "Data/graphics/enemies/castle/sheet.bin":$2000..$2040
  fillbyte $00 : fill $0080
  incbin "Data/graphics/enemies/castle/sheet.bin":$1340..$1400
  incbin "Data/graphics/enemies/castle/sheet.bin":$1600..$1640
  fillbyte $00 : fill $00C0
  assert pc()-CastleFull_Art8 == $0380
CastleFull_Art9: ; sidelunge
  incbin "Data/graphics/enemies/castle/sheet.bin":$1440..$15C0
  incbin "Data/graphics/enemies/castle/sheet.bin":$2040..$2060
  fillbyte $00 : fill $0020
  incbin "Data/graphics/enemies/castle/sheet.bin":$1640..$17C0
  fillbyte $00 : fill $0040
  assert pc()-CastleFull_Art9 == $0380
CastleFull_Art10: ; dazed
  incbin "Data/graphics/enemies/castle/sheet.bin":$15C0..$1600
  incbin "Data/graphics/enemies/castle/sheet.bin":$1800..$1840
  incbin "Data/graphics/enemies/castle/sheet.bin":$2060..$20A0
  incbin "Data/graphics/enemies/castle/sheet.bin":$20E0..$2100
  fillbyte $00 : fill $00E0
  incbin "Data/graphics/enemies/castle/sheet.bin":$17C0..$1800
  incbin "Data/graphics/enemies/castle/sheet.bin":$1A00..$1A40
  incbin "Data/graphics/enemies/castle/sheet.bin":$20A0..$20E0
  fillbyte $00 : fill $0100
  assert pc()-CastleFull_Art10 == $0380
CastleFull_Art11: ; upstun
  incbin "Data/graphics/enemies/castle/sheet.bin":$1840..$1940
  fillbyte $00 : fill $00C0
  incbin "Data/graphics/enemies/castle/sheet.bin":$1A40..$1B40
  fillbyte $00 : fill $00C0
  assert pc()-CastleFull_Art11 == $0380
CastleFull_Art12: ; sidestun
  incbin "Data/graphics/enemies/castle/sheet.bin":$1940..$1A00
  incbin "Data/graphics/enemies/castle/sheet.bin":$2100..$2140
  fillbyte $00 : fill $00C0
  incbin "Data/graphics/enemies/castle/sheet.bin":$1B40..$1C00
  incbin "Data/graphics/enemies/castle/sheet.bin":$2140..$2160
  fillbyte $00 : fill $00E0
  assert pc()-CastleFull_Art12 == $0380
CastleFull_Art13: ; downstun
  incbin "Data/graphics/enemies/castle/sheet.bin":$1C00..$1CC0
  incbin "Data/graphics/enemies/castle/sheet.bin":$2160..$21A0
  fillbyte $00 : fill $00C0
  incbin "Data/graphics/enemies/castle/sheet.bin":$1E00..$1EC0
  incbin "Data/graphics/enemies/castle/sheet.bin":$21A0..$21C0
  fillbyte $00 : fill $00E0
  assert pc()-CastleFull_Art13 == $0380

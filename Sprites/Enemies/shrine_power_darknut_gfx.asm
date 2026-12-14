; Shrine rooms $0075, $0084, $0085, and $0086 use the authored Light World
; Darknut draw layout and SP4. Put only its 22 existing sheet $8E characters
; into the resident $C5 sheet after the ordinary load. Preserve the other 42
; characters, including the $9C Pig Moblin streams at $C0..$DF/$EA..$ED/
; $FA..$FD. $084's $91 and $085's $8F (via Overlord $08) live in slot 1,
; $086's $7E/$80 live in slots 0/2, and $075's $EB uses page 0.
;
; Carry signals a match. Keep P except C and restore A in the callers.
ShrinePowerDarknut_IsRoom:
{
  PHP : SEP #$20
  LDA.l $7E001B : BEQ .no
  LDA.l $7EF3CA : BNE .no
  LDA.l $7E0AA3 : CMP.b #$5E : BNE .no
  LDA.l $7EC2FF : CMP.b #$52 : BNE .no
  REP #$20
  LDA.l $7E00A0 : CMP.w #$0084 : BEQ .yes
  CMP.w #$0075 : BEQ .yes
  CMP.w #$0085 : BEQ .yes
  CMP.w #$0086 : BNE .no
.yes
  PLP : SEC : RTL
.no
  PLP : CLC : RTL
}

; Transition room loads use the converted sprite buffer. Existing transfer
; code moves it to VRAM at its usual time. Full and map-return loads have
; already installed the native tiles in VRAM and instead use the second path.
ShrinePowerDarknut_OverlayBuffer:
{
  PHP : REP #$30 : PHA : PHX
  JSL ShrinePowerDarknut_IsRoom : BCC .done

  LDX.w #$013E
.bodies
  LDA.l ShrinePowerDarknut_Art,X      : STA.l $7F1C00,X ; E0..E9
  LDA.l ShrinePowerDarknut_Art+$160,X : STA.l $7F1E00,X ; F0..F9
  DEX : DEX : BPL .bodies

  LDX.w #$001E
.swords
  LDA.l ShrinePowerDarknut_Art+$140,X : STA.l $7F1DE0,X ; EF
  LDA.l ShrinePowerDarknut_Art+$2A0,X : STA.l $7F1FE0,X ; FF
  DEX : DEX : BPL .swords

.done
  PLX : PLA : PLP
  JML IceBlock_OverlayBuffer
}

macro ShrinePowerDarknut_CopyToVram(word_address, start, end)
  LDA.w #<word_address> : STA.l $002116
  LDX.w #<start>
?copy
  LDA.l ShrinePowerDarknut_Art,X : STA.l $002118
  INX : INX : CPX.w #<end> : BCC ?copy
endmacro

ShrinePowerDarknut_OverlayVram:
{
  PHP : REP #$30 : PHA : PHX
  JSL ShrinePowerDarknut_IsRoom : BCC .done
  SEP #$20
  LDA.l $7E0013 : AND.b #$80 : BEQ .done
  LDA.b #$80 : STA.l $002115
  REP #$20

  %ShrinePowerDarknut_CopyToVram($5E00, $000, $140)
  %ShrinePowerDarknut_CopyToVram($5EF0, $140, $160)
  %ShrinePowerDarknut_CopyToVram($5F00, $160, $2A0)
  %ShrinePowerDarknut_CopyToVram($5FF0, $2A0, $2C0)

.done
  REP #$30 : PLX : PLA : PLP
  JML IceBlock_OverlayVram
}

; Source: project sheet $8E, exported using z3ed gfx-export from matched
; editable 52254625 and independently read back from compiled 55a59bf0.
; Index 0..7, so plane 3 stays zero as for a native light-world $8E load.
ShrinePowerDarknut_Art:
  incbin "Data/graphics/enemies/shrine_power_084_darknut.4bpp"
assert pc()-ShrinePowerDarknut_Art == $02C0, "Shrine knight needs exactly 22 OBJ tiles"

;=====================================================================================
; The Legend of Zelda: A Link to the Past (Custom Music Track)
; The Legend of Zelda: Majora's Mask - Stone Tower Temple Theme v1.30
; Original Song by Koji Kondo
; Midi by Aaron Ritchie
; ASM Framework by Zarby89
; Ported by Letterbomb on 1/3/2023, Last Updated on 2/16/2026.
; Size 0x029D (669 Decimal)
;
; Oracle of Secrets integration (2026-12-07):
; - Placed in UW aux chain (after ww_ganondorf.asm), Song UW $0F (D8 Sky, ent $29).
; - Mastering pass calibrated to Oracle dungeon mix: MV $C8 -> $98, Trumpet $DC -> $A8,
;   Tympani/Snare tamed ($88/$84) and kept strictly DRY via EchoVBits $3E (ch1-ch5 warm
;   reverb $12/$12, EDL=$02, EFB=$1E, FIR=$02). All notes, rhythms, and phrases verbatim.
;=====================================================================================

StoneTowerTempleTheme:
!ARAMAddr = uwaux_aram(StoneTowerTempleTheme)
dw !ARAMAddr+$0A ; Intro
dw !ARAMAddr+$1A ; Looping
dw $00FF
dw !ARAMAddr+$02 ; Looping Section
dw $0000

.ChannelsIntro
!ARAMC = !ARAMAddr-StoneTowerTempleTheme
dw .Channel0Intro+!ARAMC
dw $0000
dw $0000
dw $0000
dw $0000
dw $0000
dw .Channel6Intro+!ARAMC
dw $0000

.Channels
!ARAMC = !ARAMAddr-StoneTowerTempleTheme
dw .Channel0+!ARAMC
dw .Channel1+!ARAMC
dw .Channel2+!ARAMC
dw .Channel3+!ARAMC
dw .Channel4+!ARAMC
dw .Channel5+!ARAMC
dw .Channel6+!ARAMC
dw $0000



.Channel0Intro
%PercussionPatchBass($19)
%EchoVBits($3E, $12, $12) ; melodic ch1-ch5 warm reverb; ch0 & ch6 percussion dry
%EchoParams($02, $1E, $02)
%SetMasterVolume($98)
%SetChannelVolume($7C)
%SetTempo(62)
%SetDurationN($48, $6A)
%CallSubroutine(.sub001+!ARAMC, 1)
db $00 ; END

.Channel6Intro
%SetChannelVolume($50)
%SetDurationN($48, $6A)
%SetPan($0B)
%SetInstrument($02) ; TYMPANI
%CallSubroutine(.sub601+!ARAMC, 1)
db $00 ; END



.Channel0
%SetChannelVolume($88)
%CallSubroutine(.sub001+!ARAMC, 1)
%CallSubroutine(.sub002+!ARAMC, 23)
%CallSubroutine(.subA01+!ARAMC, 64)
db $00 ; END

.sub001
%SetPan($0C)
%SetInstrument($02) ; TYMPANI
db B2, B2, $24, Tie
%SetPan($0A)
%SetChannelVolume($84)
%SetInstrument($13) ; SNARE A
db A3
%SetPan($08)
db $48, G4s
%SetChannelVolume($88)
db $00 ; END

.sub002
%SetPan($0C)
%SetInstrument($02) ; TYMPANI
db B2, $24, B2, G3, Tie
%SetPan($0A)
%SetChannelVolume($84)
%SetInstrument($13) ; SNARE A
db A3
%SetPan($08)
db $48, G4s
%SetChannelVolume($88)
db $00 ; END



.Channel1
%SetPan($0D)
%SetChannelVolume($94)
%SetDurationN($48, $7D)
%SetInstrument($09) ; STRINGS A
%CallSubroutine(.subA01+!ARAMC, 8)
%CallSubroutine(.sub101+!ARAMC, 1)
%CallSubroutine(.sub102+!ARAMC, 1)
%CallSubroutine(.sub101+!ARAMC, 1)
%CallSubroutine(.sub103+!ARAMC, 5)
%CallSubroutine(.sub101+!ARAMC, 1)
db E3, Tie, Tie, Tie, Rest, Tie, Tie, Tie
db $00 ; END

.sub101
db E3, Tie, Tie, Tie, F3, Tie, D3, Tie
db $00 ; END

.sub102
db E3, Tie, Tie, Tie, F3, Tie, E3, Tie
db $00 ; END

.sub103
db E3, Tie, Tie, Tie, F3, Tie, D3, Tie, E3, Tie, Tie, Tie, F3, Tie, E3, Tie
db $00 ; END



.Channel2
%SetPan($0B)
%SetChannelVolume($A8)
%SetInstrument($11) ; TRUMPET
%SetDurationN($24, $6A)
%CallSubroutine(.subA01+!ARAMC, 48)
%CallSubroutine(.sub201+!ARAMC, 5)
%CallSubroutine(.subA01+!ARAMC, 32)
%CallSubroutine(.sub201+!ARAMC, 4)
%CallSubroutine(.subA01+!ARAMC, 32)
db $00 ; END

.sub201
db A2, E3, A2, E3, A2, E3, F3, Tie, A2, E3, A2, E3, A2, E3, D3, Tie
db $00 ; END



.Channel3
%SetPan($0B)
%SetChannelVolume($82)
%VibratoOn($12, $1C, $26)
%SetInstrument($16) ; FLUTE
%SetDurationN($48, $7D)
%CallSubroutine(.subA01+!ARAMC, 32)
db A4, C5, B4, $24, Tie, G4, A4, C5, $09, B4, C5, B4, Tie, $24, A4, $48, G4, E4, A4, C5, B4, $24, Tie, G4, A4, C5, $09, B4, C5, $12, B4, G4, Tie, $48, A4, Tie
%CallSubroutine(.sub3n401+!ARAMC, 1)
%CallSubroutine(.sub3n402+!ARAMC, 1)
%CallSubroutine(.sub3n401+!ARAMC, 1)
%CallSubroutine(.sub3n403+!ARAMC, 1)
%CallSubroutine(.subA01+!ARAMC, 16)
%SetChannelVolume($78)
%CallSubroutine(.sub304+!ARAMC, 1)
db B4, E5, Tie
%CallSubroutine(.sub305+!ARAMC, 1)
%CallSubroutine(.sub304+!ARAMC, 1)
db C5, $48, B4, B4, A4, Tie
%CallSubroutine(.sub304+!ARAMC, 1)
db Tie, E5, Tie
%CallSubroutine(.sub305+!ARAMC, 1)
db $24, E5, F5, E5, D5, $48, C5, B4, A4, Tie, Tie, Tie
%CallSubroutine(.sub306+!ARAMC, 2)
db $00 ; END

.sub3n401
db A4, C5, $09, B4, C5, B4, Tie, $24, Tie, Tie, G4, A4, C5, $09, B4, C5, B4, Tie
db $00 ; END

.sub3n402
db $24, A4, $48, G4, E4
db $00 ; END

.sub3n403
db $24, G4, $48, A4, Tie
db $00 ; END

.sub304
db E5, E5, $24, D5, Tie, Tie
db $00 ; END

.sub305
db D5, C5, $48, B4, Tie
db $00 ; END

.sub306
%SetChannelVolume($78)
db E5, $24, A5, C6, $09, B5, C6, B5, Tie, $48, Tie, G5, $24, E5, A5, C6, $09, B5, C6
%SetChannelVolume($64)
db $36, B5, $48, Tie
db $00 ; END



.Channel4
%SetPan($0F)
%SetChannelVolume($94)
%VibratoOff()
%SetInstrument($18) ; GUITAR
%SetDurationN($48, $6A) ; 1/4 NOTE
%CallSubroutine(.subA01+!ARAMC, 48)
%CallSubroutine(.sub3n401+!ARAMC, 1)
%CallSubroutine(.sub3n402+!ARAMC, 1)
%CallSubroutine(.sub3n401+!ARAMC, 1)
%CallSubroutine(.sub3n403+!ARAMC, 1)
%CallSubroutine(.subA01+!ARAMC, 16)
%SetPan($0D)
%VibratoOn($12, $1C, $26)
%SetChannelVolume($78)
%SetDurationN($48, $7D)
%SetInstrument($16) ; FLUTE
%CallSubroutine(.sub404+!ARAMC, 1)
db E4, A4, Tie
%CallSubroutine(.sub405+!ARAMC, 1)
%CallSubroutine(.sub404+!ARAMC, 1)
db F4, $48, E4, E4, D4, Tie
%CallSubroutine(.sub404+!ARAMC, 1)
db Tie, A4, Tie
%CallSubroutine(.sub405+!ARAMC, 1)
db $24, A4, A4s, A4, G4, $48, F4, E4, D4, Tie, Tie, Tie
%CallSubroutine(.subA01+!ARAMC, 16)
db $00 ; END

.sub404
db A4, A4, $24, G4, Tie, Tie
db $00 ; END

.sub405
db G4, F4, $48, E4, Tie
db $00 ; END



.Channel5
%SetPan($08)
%SetChannelVolume($8C)
%SetDurationN($48, $7D)
%SetInstrument($0A) ; STRINGS B
%CallSubroutine(.subA01+!ARAMC, 8)
%CallSubroutine(.sub501+!ARAMC, 1)
%CallSubroutine(.sub502+!ARAMC, 1)
%CallSubroutine(.sub501+!ARAMC, 1)
%CallSubroutine(.sub503+!ARAMC, 5)
%CallSubroutine(.sub501+!ARAMC, 1)
db E2, Tie, Tie, Tie, Rest, Tie, Tie, Tie
db $00 ; END

.sub501
db E2, Tie, Tie, Tie, F2, Tie, D2, Tie
db $00 ; END

.sub502
db E2, Tie, Tie, Tie, F2, Tie, E2, Tie
db $00 ; END

.sub503
db E2, Tie, Tie, Tie, F2, Tie, D2, Tie, E2, Tie, Tie, Tie, F2, Tie, E2, Tie
db $00 ; END



.Channel6
%SetChannelVolume($78)
%CallSubroutine(.sub601+!ARAMC, 1)
%CallSubroutine(.sub602+!ARAMC, 23)
%CallSubroutine(.subA01+!ARAMC, 64)
db $00 ; END

.sub601
db B1, B1, Rest, Rest
db $00 ; END

.sub602
db B1, $24, B1, G2, Tie, Rest, $48, Rest
db $00 ; END



.subA01
db Rest
db $00 ; END

; Placement asserts: Music/all_music.asm

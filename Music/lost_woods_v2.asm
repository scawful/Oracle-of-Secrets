;=====================================================================================
; The Legend of Zelda: A Link to the Past (Custom Music Track)
; The Legend of Zelda: Ocarina of Time - Lost Woods Theme v1.21
; Original Song by Koji Kondo
; Midi by John Kuzma
; ASM Framework by Zarby89
; Ported by Letterbomb on 12/29/2022, Last Updated on 2/4/2026.
; Split into OW $05 main slot ($20BEE9 / ARAM $DEE5) + OW aux tail (Channel 4)
; so the full 699-byte v1.21 port fits without touching adjacent vanilla tracks.
; Note, mix, pan, vibrato, and echo commands are preserved verbatim from v1.21.
;=====================================================================================

org $20BEE9 : assert pc() == owrom($1AADDE)

LostWoodsTheme:
!ARAMAddr = $DEE5
dw !ARAMAddr+$0A ; Intro
dw !ARAMAddr+$1A ; Looping
dw $00FF
dw !ARAMAddr+$02 ; Looping Section
dw $0000


.ChannelsIntro
!ARAMC = !ARAMAddr-LostWoodsTheme
dw .Channel0Intro+!ARAMC
dw $0000
dw $0000
dw $0000
dw $0000
dw .Channel5Intro+!ARAMC
dw $0000
dw $0000

.Channels
!ARAMC = !ARAMAddr-LostWoodsTheme
dw .Channel0+!ARAMC
dw .Channel1+!ARAMC
dw .Channel2+!ARAMC
dw .Channel3+!ARAMC
dw owaux_aram(LostWoodsThemeAux_Channel4)
dw .Channel5+!ARAMC
dw .Channel6+!ARAMC
dw $0000



.Channel0Intro
%PercussionPatchBass($17)
%SetTempo(85);
%SetMasterVolume($C8)
%SetChannelVolume($C8)
%SetPan($07)
%SetInstrument($08) ; TWEET
%SetDurationN($12, $6D)
%EchoVBits($FF, $00, $00)
%EchoParams($02, $1E, $02)
%EchoVolumeFade($32, $28, $28)
db F5s, Tie, F5s, F5s, F5s, Tie, F5s, F5s, F5s, Tie, $24, F5s, Tie, Rest
db $00 ; END

.Channel5Intro
%SetChannelVolume($B4)
%SetInstrument($13) ; SNARE A
%SetPan($0A)
%SetDurationN($24, $7D)
%EchoVBits($FF, $00, $00) ; switch, left, right
%EchoParams($02, $50, $02) ; delay, feedback, filter
%EchoVolumeFade($32, $32, $32) ; length, left, right
db C5, $48, Rest, Rest, Rest, $24, C5
db $00 ; END



.Channel0
%SetPan($07)
db $12
%CallSubroutine(.sub001+!ARAMC, 16)
%CallSubroutine(.sub002+!ARAMC, 25)
%CallSubroutine(.sub003+!ARAMC, 4)
%CallSubroutine(.sub002+!ARAMC, 3)
db F5s, Tie, F5s, F5s, Tie, Tie, F5s, Tie, $48, F5s, F5s
db $00 ; END

.sub001
db F5s, Tie, F5s, F5s, F5s, Tie, F5s, Tie
db $00 ; END

.sub002
db F5s, Tie, F5s, F5s
db $00 ; END

.sub003
db $48, Rest, $12, F5s, Tie, F5s, F5s
db $00 ; END



.Channel1
%SetChannelVolume($C8)
%SetInstrument($0F) ; HARP
%SetPan($0E)
%SetDurationN($48, $6C)
%CallSubroutine(.sub1n601+!ARAMC, 2)
db $24
%CallSubroutine(.sub1n602+!ARAMC, 3)
%CallSubroutine(.sub1n603+!ARAMC, 2)
%CallSubroutine(.sub1n604+!ARAMC, 2)
%CallSubroutine(.sub1n605+!ARAMC, 1)
db B3
db $00 ; END

.sub1n601
db F2, Tie, F2, Tie, F2, Tie, F2, Tie, C2, Tie, C2, Tie, C2, Tie, C2, Tie
db $00 ; END

.sub1n602
db D2, F2, D2, F2, G1, D2, G1, G2, C2, G2, C2, G2, A1, E2, A1, E2
db $00 ; END

.sub1n603
db D2, A2, F2, Tie
db $00 ; END

.sub1n604
db C2, G2, G2, Tie
db $00 ; END

.sub1n605
db E2, A2, Tie, A2, E2, B2, Tie, A2, E2, G2s, G2s, G2s, $48, G2s
db $00 ; END



.Channel2
%SetChannelVolume($AA)
%SetInstrument($16) ; FLUTE
%SetPan($08)
%VibratoOn($10, $12, $10)
%SetDurationN($24, $58)
%CallSubroutine(.sub201+!ARAMC, 1)
db B4, G4, E4, $48, Tie, Tie, $24, D4, E4, G4, $48, E4, Tie, Tie, $24
%CallSubroutine(.sub201+!ARAMC, 1)
db E5, B4, G4, $48, Tie, Tie, $24, B4, G4, D4, E4, Tie, $48, Tie, Tie
%CallSubroutine(.subA01+!ARAMC, 8)
db $24, F4, G4, A4, Tie, B4, C5, D5, Tie, E5, F5, $48, G5, Tie, Tie
%CallSubroutine(.subA01+!ARAMC, 8)
db $24, F4, E4, A4, G4, B4, A4, C5, B4, D5, C5, E5, D5, F5, E5, $12, B4, C5, Tie, A4, $48, B4, Tie, Tie, Tie
%CallSubroutine(.subA01+!ARAMC, 4)
db $00 ; END

.sub201
db F4, A4, B4, Tie, F4, A4, B4, Tie, F4, A4, B4, E5, D5, Tie, B4, C5
db $00 ; END



.Channel3
%SetChannelVolume($B4)
%SetInstrument($0D) ; OCARINA
%SetPan($07)
%VibratoOn($10, $12, $10)
%SetDurationN($24, $68)
%CallSubroutine(.sub301+!ARAMC, 1)
db B5, G5, E5, $48, Tie, Tie, $24, D5, E5, G5, $48, E5, Tie, Tie, $24
%CallSubroutine(.sub301+!ARAMC, 1)
db E6, B5, G5, $48, Tie, Tie, $24, B5, G5, D5, E5, Tie, $48, Tie, Tie
%CallSubroutine(.subA01+!ARAMC, 8)
db $24, F5, G5, A5, Tie, B5, C6, D6, Tie, E6, F6, $48, G6, Tie, Tie
%CallSubroutine(.subA01+!ARAMC, 8)
db $24, F5, E5, A5, G5, B5, A5, C6, B5, D6, C6, E6, D6, F6, E6, $12, B5, C6, Tie, A5, $48, B5, Tie, Tie, Tie
%CallSubroutine(.subA01+!ARAMC, 4)
db $00 ; END

.sub301
db F5, A5, B5, Tie, F5, A5, B5, Tie, F5, A5, B5, E6, D6, Tie, B5, C6
db $00 ; END



.Channel5
%SetPan($0A)
%CallSubroutine(.sub501+!ARAMC, 8)
db $48
%CallSubroutine(.subA01+!ARAMC, 17)
%CallSubroutine(.sub502+!ARAMC, 8)
%CallSubroutine(.subA01+!ARAMC, 6)
db C5
db $00 ; END

.sub501
db $48, Rest, Rest, Rest, $24, C5, Rest
db $00 ; END

.sub502
db C5, Rest
db $00 ; END



.Channel6
%SetChannelVolume($8C)
%SetInstrument($18) ; GUITAR
%SetPan($0F)
%SetDurationN($48, $58)
%CallSubroutine(.sub1n601+!ARAMC, 2)
db $24
%CallSubroutine(.sub1n602+!ARAMC, 3)
%CallSubroutine(.sub1n603+!ARAMC, 2)
%CallSubroutine(.sub1n604+!ARAMC, 2)
%CallSubroutine(.sub1n605+!ARAMC, 1)
%SetChannelVolume($A0)
%SetInstrument($16) ; FLUTE
db B4
db $00 ; END

.subA01
db Rest
db $00 ; END

assert pc() <= $20BEE9+$246, "Lost Woods v1.21 main block overruns OW $05 slot"

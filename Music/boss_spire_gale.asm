; =========================================================
; Spire Gale (boss theme, candidate B: GBC chip style)
; Original Oracle of Secrets boss theme in the Oracle of Ages/Seasons
; boss style: square-wave lead with a delayed "echo" copy, 32nd-note
; chord arpeggios, octave saw bass, snare backbeat and short hats.
; E minor, tempo 98 (~160 BPM). Intro 2 bars, loop 16 bars (A 8 + B 8).
;   A: Em  C   D   B  | Em  C   Am  B
;   B: C   D   Em  Em | C   D   B   B
; Bass and arpeggio bars are one-bar or one-beat subroutines on E; the
; channel transpose before each call picks the chord root.
;
; Channels: 0 saw bass, 1 square lead, 2 square lead delayed one 8th,
; 3 snare, 4 square arpeggio, 5 cymbal hats.
; Echo on 1, 2, 4 only; percussion (3, 5) stays dry.
; Song UW $09, UW extension block (Music/song_banks.asm).
; =========================================================

BossSpireGale:
{
  !ARAMAddr = uwextaux_aram(BossSpireGale)
  !ARAMC = !ARAMAddr-BossSpireGale
  dw !ARAMAddr+$0A ; intro
  dw !ARAMAddr+$1A ; loop
  dw $00FF
  dw !ARAMAddr+$02
  dw $0000

  .ChannelsIntro
    dw .IntroBass+!ARAMC
    dw .IntroLead+!ARAMC
    dw .IntroEcho+!ARAMC
    dw .IntroSnare+!ARAMC
    dw .IntroArp+!ARAMC
    dw .IntroHat+!ARAMC
    dw $0000
    dw $0000

  .Channels
    dw .Bass+!ARAMC
    dw .Lead+!ARAMC
    dw .Echo+!ARAMC
    dw .Snare+!ARAMC
    dw .Arp+!ARAMC
    dw .Hat+!ARAMC
    dw $0000
    dw $0000

  ; ---------------------------------------------
  ; Intro: two bars of unison 16th stabs on the dominant (B)

  .IntroBass
    %SetMasterVolume($A0)
    %SetTempo(98)
    %EchoVBits($16, $14, $14)
    %EchoParams($02, $14, $02)
    %Sawtooth()
    %SetChannelVolume($78)
    %SetPan($0A)
    db !8th, $5E
    %ChannelTranspose($00) : %CallSubroutine(.bassbar+!ARAMC, 1)
    %ChannelTranspose($FB) : %CallSubroutine(.bassbar+!ARAMC, 1)
    db $00

  .IntroLead
    %SetInstrument($03) ; square wave
    %SetChannelVolume($80)
    %SetPan($08)
    %CallSubroutine(.intro+!ARAMC, 1)
    db $00

  .IntroEcho
    %SetInstrument($03) ; square wave
    %SetChannelVolume($50)
    %SetPan($0E)
    %ChannelTranspose($F4)
    %CallSubroutine(.intro+!ARAMC, 1)
    %ChannelTranspose($00)
    db $00

  .IntroSnare
    %Snare()
    %SetChannelVolume($70)
    %SetPan($0B)
    db !4th, Rest, Tie, Tie, Tie
    db !16th, $5C
    %CallSubroutine(.snarefill+!ARAMC, 4)
    db $00

  .IntroArp
    %SetInstrument($03) ; square wave
    %SetChannelVolume($48)
    %SetPan($0C)
    db !32nd, $3B
    %ChannelTranspose($FB) : %CallSubroutine(.majbeat+!ARAMC, 8)
    db $00

  .IntroHat
    %Cymbal()
    %SetChannelVolume($50)
    %SetPan($07)
    db !4th, Rest, Tie, Tie, Tie, Rest, Tie, Tie, Tie
    db $00

  ; ---------------------------------------------
  ; Loop

  .Bass
    db !8th, $5E
    ; A: Em C D B | Em C Am B
    %ChannelTranspose($00) : %CallSubroutine(.bassbar+!ARAMC, 1)
    %ChannelTranspose($FC) : %CallSubroutine(.bassbar+!ARAMC, 1)
    %ChannelTranspose($FE) : %CallSubroutine(.bassbar+!ARAMC, 1)
    %ChannelTranspose($FB) : %CallSubroutine(.bassbar+!ARAMC, 1)
    %ChannelTranspose($00) : %CallSubroutine(.bassbar+!ARAMC, 1)
    %ChannelTranspose($FC) : %CallSubroutine(.bassbar+!ARAMC, 1)
    %ChannelTranspose($05) : %CallSubroutine(.bassbar+!ARAMC, 1)
    %ChannelTranspose($FB) : %CallSubroutine(.bassbar+!ARAMC, 1)
    ; B: C D Em Em | C D B B
    %ChannelTranspose($FC) : %CallSubroutine(.bassbar+!ARAMC, 1)
    %ChannelTranspose($FE) : %CallSubroutine(.bassbar+!ARAMC, 1)
    %ChannelTranspose($00) : %CallSubroutine(.bassbar+!ARAMC, 2)
    %ChannelTranspose($FC) : %CallSubroutine(.bassbar+!ARAMC, 1)
    %ChannelTranspose($FE) : %CallSubroutine(.bassbar+!ARAMC, 1)
    %ChannelTranspose($FB) : %CallSubroutine(.bassbar+!ARAMC, 2)
    db $00

  .Lead
    %VibratoOn($20, $18, $10)
    %CallSubroutine(.melA+!ARAMC, 1)
    %CallSubroutine(.melB+!ARAMC, 1)
    db $00

  .Echo
    ; The same line one 8th late, quieter and panned across: the Game Boy
    ; "echo channel" trick. The phrase ends with channel 0, cutting its tail.
    %VibratoOn($20, $18, $10)
    db !8th, Rest
    %CallSubroutine(.melA+!ARAMC, 1)
    %CallSubroutine(.melB+!ARAMC, 1)
    db $00

  .Snare
    %CallSubroutine(.snarebar+!ARAMC, 7)
    db !4th, $5C, Rest, E5, Rest
    db !16th, E5, E5, E5, E5
    %CallSubroutine(.snarebar+!ARAMC, 7)
    db !16th, $5C
    %CallSubroutine(.snarefill+!ARAMC, 4)
    db $00

  .Arp
    db !32nd, $3B
    ; A: Em C D B | Em C Am B
    %ChannelTranspose($00) : %CallSubroutine(.minbeat+!ARAMC, 4)
    %ChannelTranspose($FC) : %CallSubroutine(.majbeat+!ARAMC, 4)
    %ChannelTranspose($FE) : %CallSubroutine(.majbeat+!ARAMC, 4)
    %ChannelTranspose($FB) : %CallSubroutine(.majbeat+!ARAMC, 4)
    %ChannelTranspose($00) : %CallSubroutine(.minbeat+!ARAMC, 4)
    %ChannelTranspose($FC) : %CallSubroutine(.majbeat+!ARAMC, 4)
    %ChannelTranspose($05) : %CallSubroutine(.minbeat+!ARAMC, 4)
    %ChannelTranspose($FB) : %CallSubroutine(.majbeat+!ARAMC, 4)
    ; B: C D Em Em | C D B B
    %ChannelTranspose($FC) : %CallSubroutine(.majbeat+!ARAMC, 4)
    %ChannelTranspose($FE) : %CallSubroutine(.majbeat+!ARAMC, 4)
    %ChannelTranspose($00) : %CallSubroutine(.minbeat+!ARAMC, 8)
    %ChannelTranspose($FC) : %CallSubroutine(.majbeat+!ARAMC, 4)
    %ChannelTranspose($FE) : %CallSubroutine(.majbeat+!ARAMC, 4)
    %ChannelTranspose($FB) : %CallSubroutine(.majbeat+!ARAMC, 8)
    db $00

  .Hat
    db !8th, $2B
    %CallSubroutine(.hatbar+!ARAMC, 16)
    db $00

  ; ---------------------------------------------
  ; Subroutines

  .intro ; unison 16th stabs on B, then a run up to the tonic
    db !16th, $5D, B4, B4, Rest, B4, Rest, B4, B4, Rest
    db B4, Rest, B4, B4, A4s, B4, C5, C5s
    db D5, D5s, E5, F5s, G5, A5, A5s, B5
    db !4th, $7D, B5, Rest
    db $00

  .bassbar ; 1 bar of octave 8ths on E with a b7 kick-back
    db E2, E3, E2, E3, E2, E3, D3, E3
    db $00

  .minbeat ; 1 beat of 32nds: two minor sweeps on E
    db E4, G4, B4, E5, E4, G4, B4, E5
    db $00

  .majbeat ; 1 beat of 32nds: two major sweeps on E
    db E4, G4s, B4, E5, E4, G4s, B4, E5
    db $00

  .snarebar ; backbeat on 2 and 4
    db !4th, $5C, Rest, E5, Rest, E5
    db $00

  .snarefill
    db E5, E5, E5, E5
    db $00

  .hatbar ; 8 short 8th hats a bar
    db C6, C6, C6, C6, C6, C6, C6, C6
    db $00

  .melA ; 8 bars over Em C D B | Em C Am B
    db !8th, $7E, B4, E5, G5, B5, !4th, A5, G5
    db !4thD, E5, !8th, C5, E5, G5, !4th, F5s
    db !4thD, F5s, !8th, D5, F5s, A5, !4th, G5
    db !4th, F5s, Tie, !16th, D5s, E5, F5s, G5, A5, G5, F5s, D5s
    db !8th, B4, E5, G5, B5, !4th, E6, D6
    db !4thD, C6, !8th, B5, A5, G5, !4th, E5
    db !4thD, A5, !8th, C6, B5, A5, !4th, G5
    db !4th, F5s, Tie, D5s, Tie
    db $00

  .melB ; 8 bars over C D Em Em | C D B B
    db !4th, $7E
    db G5, E5, G5, C6
    db A5, Tie, F5s, Tie
    db G5, F5s, E5, B4
    db E5, Tie, Tie, Tie
    db G5, E5, G5, C6
    db D6, Tie, A5, Tie
    db B5, A5, F5s, D5s
    db F5s, Tie, Tie, Tie
    db $00
}
BossSpireGaleEnd:

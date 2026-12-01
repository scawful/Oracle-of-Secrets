; =========================================================
; Sky Mother (boss theme, candidate A: orchestral)
; Original Oracle of Secrets boss theme in the Minish Cap boss style:
; octave-jumping piano ostinato, rushing string arpeggios, trumpet lead.
; D minor, tempo 92 (~150 BPM). Intro 2 bars, loop 16 bars (A 8 + B 8).
;   A: Dm  Bb  C   A  | Dm  Bb  Gm  A
;   B: Bb  C   Dm  Dm | Bb  C   Eb  A
; Bass, arpeggio and timpani bars are one-bar subroutines on D; the
; channel transpose before each call picks the chord root.
;
; Channels: 0 piano bass, 1 trumpet lead, 2 horn (pad in A, melody an
; octave down in B), 3 strings arpeggio, 4 timpani, 5 snare/cymbal.
; Echo on 1-3 only; percussion (4, 5) stays dry.
; Song UW $0A, UW extension block (Music/song_banks.asm).
; =========================================================

BossSkyMother:
{
  !ARAMAddr = uwextaux_aram(BossSkyMother)
  !ARAMC = !ARAMAddr-BossSkyMother
  dw !ARAMAddr+$0A ; intro
  dw !ARAMAddr+$1A ; loop
  dw $00FF
  dw !ARAMAddr+$02
  dw $0000

  .ChannelsIntro
    dw .IntroBass+!ARAMC
    dw .IntroLead+!ARAMC
    dw .IntroHorn+!ARAMC
    dw .IntroArp+!ARAMC
    dw .IntroTimpani+!ARAMC
    dw .IntroSnare+!ARAMC
    dw $0000
    dw $0000

  .Channels
    dw .Bass+!ARAMC
    dw .Lead+!ARAMC
    dw .Horn+!ARAMC
    dw .Arp+!ARAMC
    dw .Timpani+!ARAMC
    dw .Snare+!ARAMC
    dw $0000
    dw $0000

  ; ---------------------------------------------
  ; Intro: chromatic brass climb onto the dominant (A)

  .IntroBass
    %SetMasterVolume($A0)
    %SetTempo(92)
    %EchoVBits($0E, $16, $16)
    %EchoParams($02, $18, $02)
    %Piano()
    %SetChannelVolume($B0)
    %SetPan($0A)
    db !8th, $4E
    %ChannelTranspose($00) : %CallSubroutine(.bassbar+!ARAMC, 1)
    %ChannelTranspose($FB) : %CallSubroutine(.bassbar+!ARAMC, 1)
    db $00

  .IntroLead
    %Trumpet()
    %SetChannelVolume($A8)
    %SetPan($08)
    db !4th, $5D, A4, A4s, B4, C5
    db !4th, $7F, C5s, Tie, Tie, Tie
    db $00

  .IntroHorn
    %Horn()
    %SetChannelVolume($88)
    %SetPan($0D)
    db !4th, $5C, F4, F4s, G4, G4s
    db !4th, $7C, A4, Tie, Tie, Tie
    db $00

  .IntroArp
    %Strings()
    %SetChannelVolume($70)
    %SetPan($0C)
    db !16th, $3C
    %ChannelTranspose($00) : %CallSubroutine(.arpbeat+!ARAMC, 4)
    %ChannelTranspose($FB) : %CallSubroutine(.arpbeat+!ARAMC, 4)
    db $00

  .IntroTimpani
    %Tympani()
    %SetChannelVolume($7C)
    %SetPan($09)
    db !4th, $7E, D2, Rest, D2, Rest
    db !16th
    %CallSubroutine(.roll+!ARAMC, 4)
    db $00

  .IntroSnare
    %Snare()
    %SetChannelVolume($40)
    %SetPan($0B)
    db !4th, Rest, Tie, Tie, Tie
    %ChannelVolumeFade($90, $7C)
    db !16th, $7C
    %CallSubroutine(.snareroll+!ARAMC, 4)
    db $00

  ; ---------------------------------------------
  ; Loop

  .Bass
    %SetMasterVolume($A0)
    db !8th, $4E
    ; A: Dm Bb C A | Dm Bb Gm A
    %ChannelTranspose($00) : %CallSubroutine(.bassbar+!ARAMC, 1)
    %ChannelTranspose($FC) : %CallSubroutine(.bassbar+!ARAMC, 1)
    %ChannelTranspose($FE) : %CallSubroutine(.bassbar+!ARAMC, 1)
    %ChannelTranspose($FB) : %CallSubroutine(.bassbar+!ARAMC, 1)
    %ChannelTranspose($00) : %CallSubroutine(.bassbar+!ARAMC, 1)
    %ChannelTranspose($FC) : %CallSubroutine(.bassbar+!ARAMC, 1)
    %ChannelTranspose($05) : %CallSubroutine(.bassbar+!ARAMC, 1)
    %ChannelTranspose($FB) : %CallSubroutine(.bassbar+!ARAMC, 1)
    ; B: Bb C Dm Dm | Bb C Eb A
    %ChannelTranspose($FC) : %CallSubroutine(.bassbar+!ARAMC, 1)
    %ChannelTranspose($FE) : %CallSubroutine(.bassbar+!ARAMC, 1)
    %ChannelTranspose($00) : %CallSubroutine(.bassbar+!ARAMC, 2)
    %ChannelTranspose($FC) : %CallSubroutine(.bassbar+!ARAMC, 1)
    %ChannelTranspose($FE) : %CallSubroutine(.bassbar+!ARAMC, 1)
    %ChannelTranspose($01) : %CallSubroutine(.bassbar+!ARAMC, 1)
    %ChannelTranspose($FB) : %CallSubroutine(.bassbar+!ARAMC, 1)
    db $00

  .Lead
    %SetChannelVolume($A8)
    %VibratoOn($18, $14, $18)
    %CallSubroutine(.melA+!ARAMC, 1)
    %CallSubroutine(.melB+!ARAMC, 1)
    db $00

  .Horn
    %SetChannelVolume($80)
    ; A: sustained chord tones under the trumpet
    db !4th, $7C
    db F4, Tie, Tie, Tie,  F4, Tie, Tie, Tie,  G4, Tie, Tie, Tie,  E4, Tie, Tie, Tie
    db F4, Tie, Tie, Tie,  D4, Tie, Tie, Tie,  D4, Tie, Tie, Tie,  C4s, Tie, Tie, Tie
    ; B: the trumpet melody one octave down
    %SetChannelVolume($90)
    %ChannelTranspose($F4)
    %CallSubroutine(.melB+!ARAMC, 1)
    %ChannelTranspose($00)
    db $00

  .Arp
    db !16th, $3C
    %ChannelTranspose($00) : %CallSubroutine(.arpbeat+!ARAMC, 4)
    %ChannelTranspose($FC) : %CallSubroutine(.arpbeat+!ARAMC, 4)
    %ChannelTranspose($FE) : %CallSubroutine(.arpbeat+!ARAMC, 4)
    %ChannelTranspose($FB) : %CallSubroutine(.arpbeat+!ARAMC, 4)
    %ChannelTranspose($00) : %CallSubroutine(.arpbeat+!ARAMC, 4)
    %ChannelTranspose($FC) : %CallSubroutine(.arpbeat+!ARAMC, 4)
    %ChannelTranspose($05) : %CallSubroutine(.arpbeat+!ARAMC, 4)
    %ChannelTranspose($FB) : %CallSubroutine(.arpbeat+!ARAMC, 4)
    %ChannelTranspose($FC) : %CallSubroutine(.arpbeat+!ARAMC, 4)
    %ChannelTranspose($FE) : %CallSubroutine(.arpbeat+!ARAMC, 4)
    %ChannelTranspose($00) : %CallSubroutine(.arpbeat+!ARAMC, 8)
    %ChannelTranspose($FC) : %CallSubroutine(.arpbeat+!ARAMC, 4)
    %ChannelTranspose($FE) : %CallSubroutine(.arpbeat+!ARAMC, 4)
    %ChannelTranspose($01) : %CallSubroutine(.arpbeat+!ARAMC, 4)
    %ChannelTranspose($FB) : %CallSubroutine(.arpbeat+!ARAMC, 4)
    db $00

  .Timpani
    ; A: tonic and dominant only, like a real pair of drums.
    %ChannelTranspose($00) : %CallSubroutine(.timpbar+!ARAMC, 3)
    %ChannelTranspose($FB) : %CallSubroutine(.timpbar+!ARAMC, 1)
    %ChannelTranspose($00) : %CallSubroutine(.timpbar+!ARAMC, 3)
    %ChannelTranspose($FB) : %CallSubroutine(.timpbar+!ARAMC, 1)
    ; B: follow the roots (Bb C Dm Dm | Bb C Eb A)
    %ChannelTranspose($FC) : %CallSubroutine(.timpbar+!ARAMC, 1)
    %ChannelTranspose($FE) : %CallSubroutine(.timpbar+!ARAMC, 1)
    %ChannelTranspose($00) : %CallSubroutine(.timpbar+!ARAMC, 2)
    %ChannelTranspose($FC) : %CallSubroutine(.timpbar+!ARAMC, 1)
    %ChannelTranspose($FE) : %CallSubroutine(.timpbar+!ARAMC, 1)
    %ChannelTranspose($01) : %CallSubroutine(.timpbar+!ARAMC, 1)
    %ChannelTranspose($FB) : %CallSubroutine(.timpbar+!ARAMC, 1)
    db $00

  .Snare
    %SetChannelVolume($7C)
    %Cymbal()
    db !4th, $7A, G2
    %Snare()
    db !4th, $7C, E5, Rest, E5
    %CallSubroutine(.snarebar+!ARAMC, 7)
    %Cymbal()
    db !4th, $7A, G2
    %Snare()
    db !4th, $7C, E5, Rest, E5
    %CallSubroutine(.snarebar+!ARAMC, 6)
    db !16th, E5, E5, E5, E5, E5, E5, E5, E5
    db E5, E5, E5, E5, E5, E5, E5, E5
    db $00

  ; ---------------------------------------------
  ; Subroutines

  .bassbar ; 1 bar of 8ths on D: low low high low low high b7 high
    db D2, D2, D3, D2, D2, D3, C3, D3
    db $00

  .arpbeat ; 1 beat of 16ths: root, fifth, octave, fifth
    db D4, A4, D5, A4
    db $00

  .timpbar ; dotted quarter, 8th, rest, two 8ths
    db !4thD, $7E, D2, !8th, D2, !4th, Rest, !8th, D2, D2
    db $00

  .roll
    db A1, A1, A1, A1
    db $00

  .snareroll
    db E5, E5, E5, E5
    db $00

  .snarebar ; rest, two 8ths, rest, 8th + two 16ths
    db !4th, Rest, !8th, E5, E5, !4th, Rest, !8th, E5, !16th, E5, E5
    db $00

  .melA ; 8 bars over Dm Bb C A | Dm Bb Gm A
    db !4thD, $7F, D5, !8th, A4, D5, E5, !4th, F5
    db !4thD, G5, !8th, F5, !4th, D5, Tie
    db !4thD, E5, !8th, D5, C5, E5, !4th, G5
    db !4th, A5, Tie, !8th, G5, F5, !4th, E5
    db !4thD, F5, !8th, E5, F5, A5, !4th, D6
    db !4thD, C6, !8th, A5s, A5, F5, !4th, D5
    db !4thD, A5s, !8th, A5, G5, A5s, !4th, D6
    db !4th, C6s, Tie, A5, E5
    db $00

  .melB ; 8 bars over Bb C Dm Dm | Bb C Eb A, broad quarters
    db !4th, $7F
    db F5, Tie, D5, F5
    db G5, Tie, Tie, E5
    db A5, Tie, Tie, Tie
    db A5, A5s, A5, F5
    db D6, Tie, C6, A5s
    db C6, Tie, Tie, G5
    db G5, A5s, D6s, Tie
    db C6s, Tie, E6, Tie
    db $00
}
BossSkyMotherEnd:

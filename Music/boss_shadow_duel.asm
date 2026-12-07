; =========================================================
; Shadow Duel (rival / miniboss battle theme)
; Original Oracle of Secrets boss/duel theme for Dark Link, Twinrova,
; and high-stakes rival encounters that previously fell back to vanilla $15.
; A Phrygian / A minor, tempo 96 (~156 BPM). 16-bar loop (A 8 + B 8).
;   A: Am  Bb  Am  E  | Am  Bb  Am  E
;   B: F   G   Am  E  | F   G   Am  E
;
; Channels: 0 Strings B bass (dry), 1 Ocarina lead, 2 Strings A counter-harmony
; (pad in A, melody an octave down in B), 3 Harp ostinato (+2 octaves over bass),
; 4 Timpani (dry), 5 Snare/Cymbal (dry). Echo on 1-3 only.
; Song UW $07, UW extension aux block (Music/song_banks.asm).
; =========================================================

BossShadowDuel:
{
  !ARAMAddr = uwextaux_aram(BossShadowDuel)
  !ARAMC = !ARAMAddr-BossShadowDuel
  dw !ARAMAddr+$08 ; loop
  dw $00FF
  dw !ARAMAddr
  dw $0000

  .Channels
    dw .Bass+!ARAMC
    dw .Lead+!ARAMC
    dw .Harm+!ARAMC
    dw .Arp+!ARAMC
    dw .Timp+!ARAMC
    dw .Snare+!ARAMC
    dw $0000
    dw $0000

  ; ---------------------------------------------
  ; Loop (16 bars = 4608 ticks)

  .Bass
    %SetMasterVolume($9E)
    %SetTempo(96)
    %EchoVBits($0E, $14, $14) ; ch1-3 reverb; ch0 bass & ch4-5 percussion dry
    %EchoParams($02, $18, $02)
    %SetInstrument($0A) ; Strings B
    %SetChannelVolume($A0)
    %SetPan($0A)
    db !8th, $5E
    %CallSubroutine(.bassA+!ARAMC, 2)
    db !4th
    %CallSubroutine(.bassB+!ARAMC, 2)
    db $00

  .Lead
    %Ocarina()
    %SetChannelVolume($A8)
    %SetPan($08)
    %VibratoOn($14, $16, $18)
    %CallSubroutine(.melA+!ARAMC, 1)
    %CallSubroutine(.melB+!ARAMC, 1)
    db $00

  .Harm
    %Strings()
    %SetChannelVolume($7E)
    %SetPan($0D)
    db !4th, $7C
    %CallSubroutine(.harmA+!ARAMC, 2)
    %SetChannelVolume($86)
    %ChannelTranspose($F4)
    %CallSubroutine(.melB+!ARAMC, 1)
    %ChannelTranspose($00)
    db $00

  .Arp
    %Harp()
    %SetChannelVolume($74)
    %SetPan($06)
    %ChannelTranspose($18) ; +2 octaves sparkling harp ostinato
    db !8th, $3E
    %CallSubroutine(.bassA+!ARAMC, 2)
    db !4th
    %CallSubroutine(.bassB+!ARAMC, 2)
    db $00

  .Timp
    %Tympani()
    %SetChannelVolume($76)
    %SetPan($09)
    db !4th, $7E
    %CallSubroutine(.timpA+!ARAMC, 2)
    %CallSubroutine(.timpB+!ARAMC, 2)
    db $00

  .Snare
    %SetChannelVolume($74)
    %SetPan($0B)
    %CallSubroutine(.crashbar+!ARAMC, 1)
    %CallSubroutine(.snarebar+!ARAMC, 7)
    %CallSubroutine(.crashbar+!ARAMC, 1)
    %CallSubroutine(.snarebar+!ARAMC, 6)
    db !16th, $7C
    %CallSubroutine(.sroll+!ARAMC, 4)
    db $00

  ; ---------------------------------------------
  ; Subroutines

  .sroll ; 1 beat = 72 ticks
    db E5, E5, E5, E5
    db $00

  .crashbar ; 1 bar = 288 ticks
    %Cymbal()
    db !4th, $7A, G2
    %Snare()
    db !4th, $7C, E5, Rest, E5
    db $00

  .snarebar ; 1 bar = 288 ticks
    db !4th, Rest, !8th, E5, E5, !4th, Rest, !8th, E5, !16th, E5, E5
    db $00

  .bassA ; 4 bars of 8ths: Am | Bb | Am | E
    db A2, A2, A3, A2, G2, A2, E3, A2
    db A2s, A2s, A3s, A2s, F2, A2s, F3, A2s
    db A2, A2, A3, A2, G2, A2, E3, A2
    db E2, E2, E3, E2, G2s, B2, E3, B2
    db $00

  .bassB ; 4 bars of quarters: F | G | Am | E
    db F2, F3, C3, F2
    db G2, G3, D3, G2
    db A2, A3, E3, A2
    db E2, E3, B2, G2s
    db $00

  .harmA ; 4 bars: Am | Bb | Am | E
    db C4, Tie, Tie, Tie, D4, Tie, Tie, Tie
    db E4, Tie, Tie, Tie, G4s, Tie, Tie, Tie
    db $00

  .timpA ; 4 bars: Am | Bb | Am | E
    db A2, Tie, A2, Rest
    db A2s, Tie, A2s, Rest
    db A2, Tie, A2, Rest
    db E2, Tie, E2, E2
    db $00

  .timpB ; 4 bars: F | G | Am | E
    db F2, Tie, F2, Rest
    db G2, Tie, G2, Rest
    db A2, Tie, A2, Rest
    db E2, Tie, E2, E2
    db $00

  .melA ; 8 bars: Am | Bb | Am | E | Am | Bb | Am | E
    db !4th, $7F, E5, !8th, C5, A4, !4th, C5, E5
    db F5, E5, D5, A4s
    db C5, !8th, A4, C5, !4th, E5, A5
    db G5s, Tie, E5, B4
    db A5, !8th, G5, F5, !4th, E5, C5
    db D5, F5, A5s, F5
    db E5, !8th, C5, A4, !4th, C5, E5
    db G5s, Tie, B5, E5
    db $00

  .melB ; 8 bars: F | G | Am | E | F | G | Am | E
    db !4th, $7F
    db C6, Tie, A5, F5
    db B5, Tie, G5, D5
    db A5, Tie, E5, C5
    db G5s, Tie, E5, B4
    db A5, C6, F6, C6
    db B5, D6, G6, D6
    db E6, Tie, C6, A5
    db G5s, Tie, E6, Tie
    db $00
}
BossShadowDuelEnd:

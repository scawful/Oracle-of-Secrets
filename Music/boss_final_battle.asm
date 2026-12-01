; =========================================================
; Final Battle (finale boss theme)
; Original Oracle of Secrets theme for the finale chain (Kydreeok, then
; Ganondorf and the beast). The choir sings the "Dies irae" chant incipit
; (public domain Gregorian chant) over a moaning Ab-G trombone drone;
; the B half turns it into a march with a trombone line and string drive.
; C minor, tempo 80 (~130 BPM). Intro 2 bars, loop 16 bars (A 8 + B 8).
;   A: Cm  Ab  Fm  G  | Cm  Ab  Db  G
;   B: Ab  Bb  Cm  Cm | Ab  Bb  Db  G
;
; Channels: 0 low strings bass, 1 choir, 2 trombone, 3 strings
; arpeggio (B only), 4 timpani, 5 cymbal/snare.
; Echo on 1-3 only; percussion (4, 5) stays dry.
; Song UW $08, UW extension main block (Music/song_banks.asm).
; =========================================================

BossFinalBattle:
{
  !ARAMAddr = uwextmain_aram(BossFinalBattle)
  !ARAMC = !ARAMAddr-BossFinalBattle
  dw !ARAMAddr+$0A ; intro
  dw !ARAMAddr+$1A ; loop
  dw $00FF
  dw !ARAMAddr+$02
  dw $0000

  .ChannelsIntro
    dw .IntroBass+!ARAMC
    dw .IntroChoir+!ARAMC
    dw .IntroTrombone+!ARAMC
    dw .IntroArp+!ARAMC
    dw .IntroTimpani+!ARAMC
    dw .IntroCymbal+!ARAMC
    dw $0000
    dw $0000

  .Channels
    dw .Bass+!ARAMC
    dw .Choir+!ARAMC
    dw .Trombone+!ARAMC
    dw .Arp+!ARAMC
    dw .Timpani+!ARAMC
    dw .Cymbal+!ARAMC
    dw $0000
    dw $0000

  ; ---------------------------------------------
  ; Intro: timpani roll under a low choir and trombone C

  .IntroBass
    %SetMasterVolume($A0)
    %SetTempo(80)
    %EchoVBits($0E, $18, $18)
    %EchoParams($02, $1C, $02)
    %SetInstrument($0A) ; strings B
    %SetChannelVolume($B4)
    %SetPan($0A)
    %CallSubroutine(.restbar+!ARAMC, 1)
    db !8th, $5E
    %ChannelTranspose($00) : %CallSubroutine(.bassbar+!ARAMC, 1)
    db $00

  .IntroChoir
    %Choir()
    %SetChannelVolume($60)
    %SetPan($08)
    %ChannelVolumeFade($C0, $A8)
    db !4th, $7E, C4, Tie, Tie, Tie, Tie, Tie, Tie, Tie
    db $00

  .IntroTrombone
    %Trombone()
    %SetChannelVolume($60)
    %SetPan($0C)
    %ChannelVolumeFade($C0, $A0)
    db !4th, $7E, C3, Tie, Tie, Tie, Tie, Tie, Tie, Tie
    db $00

  .IntroArp
    %Strings()
    %SetChannelVolume($70)
    %SetPan($0D)
    %CallSubroutine(.restbar+!ARAMC, 2)
    db $00

  .IntroTimpani
    %Tympani()
    %SetChannelVolume($50)
    %SetPan($09)
    %ChannelVolumeFade($C0, $80)
    db !16th, $7C
    %CallSubroutine(.roll+!ARAMC, 8)
    db $00

  .IntroCymbal
    %Cymbal()
    %SetChannelVolume($80)
    %SetPan($0B)
    %CallSubroutine(.restbar+!ARAMC, 2)
    db $00

  ; ---------------------------------------------
  ; Loop

  .Bass
    db !8th, $5E
    ; A: Cm Ab Fm G | Cm Ab Db G
    %ChannelTranspose($00) : %CallSubroutine(.bassbar+!ARAMC, 1)
    %ChannelTranspose($FC) : %CallSubroutine(.bassbar+!ARAMC, 1)
    %ChannelTranspose($05) : %CallSubroutine(.bassbar+!ARAMC, 1)
    %ChannelTranspose($FB) : %CallSubroutine(.bassbar+!ARAMC, 1)
    %ChannelTranspose($00) : %CallSubroutine(.bassbar+!ARAMC, 1)
    %ChannelTranspose($FC) : %CallSubroutine(.bassbar+!ARAMC, 1)
    %ChannelTranspose($01) : %CallSubroutine(.bassbar+!ARAMC, 1)
    %ChannelTranspose($FB) : %CallSubroutine(.bassbar+!ARAMC, 1)
    ; B: Ab Bb Cm Cm | Ab Bb Db G
    %ChannelTranspose($FC) : %CallSubroutine(.bassbar+!ARAMC, 1)
    %ChannelTranspose($FE) : %CallSubroutine(.bassbar+!ARAMC, 1)
    %ChannelTranspose($00) : %CallSubroutine(.bassbar+!ARAMC, 2)
    %ChannelTranspose($FC) : %CallSubroutine(.bassbar+!ARAMC, 1)
    %ChannelTranspose($FE) : %CallSubroutine(.bassbar+!ARAMC, 1)
    %ChannelTranspose($01) : %CallSubroutine(.bassbar+!ARAMC, 1)
    %ChannelTranspose($FB) : %CallSubroutine(.bassbar+!ARAMC, 1)
    db $00

  .Choir
    %SetChannelVolume($A8)
    ; A: the chant
    db !4th, $7E
    db C5, A4s, C5, G4s,  A4s, G4, G4s, Tie
    db C5, C5, C5s, C5,   B4, Tie, G4, Tie
    db D5s, D5, C5, G4,   G4s, Tie, C5, Tie
    db F5, Tie, C5s, Tie, D5, Tie, B4, Tie
    ; B: the trombone line one octave up
    %ChannelTranspose($0C)
    %CallSubroutine(.melB+!ARAMC, 1)
    %ChannelTranspose($00)
    db $00

  .Trombone
    %SetChannelVolume($A0)
    ; A: Ab-G drone, half a step that never resolves
    db !4th, $7E
    %CallSubroutine(.drone+!ARAMC, 2)
    ; B: the march line
    %SetChannelVolume($B0)
    %CallSubroutine(.melB+!ARAMC, 1)
    db $00

  .Arp
    ; A: silent (half-time feel)
    %CallSubroutine(.restbar+!ARAMC, 8)
    ; B: Ab Bb Cm Cm | Ab Bb Db G
    db !16th, $3C
    %ChannelTranspose($FC) : %CallSubroutine(.arpbeat+!ARAMC, 4)
    %ChannelTranspose($FE) : %CallSubroutine(.arpbeat+!ARAMC, 4)
    %ChannelTranspose($00) : %CallSubroutine(.arpbeat+!ARAMC, 8)
    %ChannelTranspose($FC) : %CallSubroutine(.arpbeat+!ARAMC, 4)
    %ChannelTranspose($FE) : %CallSubroutine(.arpbeat+!ARAMC, 4)
    %ChannelTranspose($01) : %CallSubroutine(.arpbeat+!ARAMC, 4)
    %ChannelTranspose($FB) : %CallSubroutine(.arpbeat+!ARAMC, 4)
    db $00

  .Timpani
    %SetChannelVolume($80)
    ; A: tonic, dominant on the G bars
    %ChannelTranspose($00) : %CallSubroutine(.timpbar+!ARAMC, 3)
    %ChannelTranspose($FB) : %CallSubroutine(.timpbar+!ARAMC, 1)
    %ChannelTranspose($00) : %CallSubroutine(.timpbar+!ARAMC, 3)
    %ChannelTranspose($FB) : %CallSubroutine(.timpbar+!ARAMC, 1)
    ; B: follow the roots
    %ChannelTranspose($FC) : %CallSubroutine(.timpbar+!ARAMC, 1)
    %ChannelTranspose($FE) : %CallSubroutine(.timpbar+!ARAMC, 1)
    %ChannelTranspose($00) : %CallSubroutine(.timpbar+!ARAMC, 2)
    %ChannelTranspose($FC) : %CallSubroutine(.timpbar+!ARAMC, 1)
    %ChannelTranspose($FE) : %CallSubroutine(.timpbar+!ARAMC, 1)
    %ChannelTranspose($01) : %CallSubroutine(.timpbar+!ARAMC, 1)
    %ChannelTranspose($FB) : %CallSubroutine(.timpbar+!ARAMC, 1)
    db $00

  .Cymbal
    ; A: a crash every 4 bars
    %Cymbal()
    %SetChannelVolume($80)
    db !4th, $7A, G2, Tie, Tie, Tie
    %CallSubroutine(.restbar+!ARAMC, 3)
    db !4th, $7A, G2, Tie, Tie, Tie
    %CallSubroutine(.restbar+!ARAMC, 3)
    ; B: snare march
    %Snare()
    %SetChannelVolume($70)
    %CallSubroutine(.marchbar+!ARAMC, 7)
    db !16th, $7C, E5, E5, E5, E5, E5, E5, E5, E5
    db E5, E5, E5, E5, E5, E5, E5, E5
    db $00

  ; ---------------------------------------------
  ; Subroutines

  .restbar
    db !4th, Rest, Tie, Tie, Tie
    db $00

  .bassbar ; 1 bar of 8ths on C: low low high low low high b7 high
    db C2, C2, C3, C2, C2, C3, A2s, C3
    db $00

  .arpbeat ; 1 beat of 16ths: root, fifth, octave, fifth
    db C4, G4, C5, G4
    db $00

  .timpbar ; half note, two 8ths, rest
    db !4th, $7E, C2, Tie, !8th, C2, C2, !4th, Rest
    db $00

  .roll
    db C2, C2, C2, C2
    db $00

  .drone ; 4 bars: G, Ab, Ab, G as whole notes
    db G3, Tie, Tie, Tie, G3s, Tie, Tie, Tie
    db G3s, Tie, Tie, Tie, G3, Tie, Tie, Tie
    db $00

  .marchbar ; accented 8th march
    db !8th, $7C, E5, Rest, E5, E5, E5, Rest, E5, E5
    db $00

  .melB ; 8 bars over Ab Bb Cm Cm | Ab Bb Db G
    db !4th, $7E
    db C4, Tie, D4s, C4
    db D4, Tie, F4, D4
    db D4s, D4, C4, G3
    db C4, Tie, Tie, Tie
    db D4s, Tie, G4s, D4s
    db F4, Tie, A4s, F4
    db G4s, Tie, F4, C4s
    db B3, D4, G4, Tie
    db $00
}
BossFinalBattleEnd:

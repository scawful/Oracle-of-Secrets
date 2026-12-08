; =========================================================
; Tarm Ruins (Oracle of Seasons style — OW $13)
; Arranged for Oracle of Secrets (OWExtSongChain, ARAM $FDB0+).
;
; Key: A minor / Dorian, tempo 74 (~118 BPM). 16-bar seamless loop (A 8 + B 8).
; Channels: 0 Strings/Saw bass (dry), 1 Flute/Ocarina lead (echo),
;           2 Horn warm harmony (echo), 3 Harp mystic arpeggio (echo).
; Mix: Master $98, echo on Ch 1-3 ($0E), warm LPF ($02).
; =========================================================

TarmRuins:
{
  !ARAMAddr = owextmain_aram(TarmRuins)
  !ARAMC = !ARAMAddr-TarmRuins

  dw .Channels+!ARAMC ; Section 0: 16-bar loop (!ARAMAddr+$08)
  dw $00FF
  dw !ARAMAddr+$00 ; Loop back to Section 0
  dw $0000

  .Channels
    dw .Ch0_Bass+!ARAMC
    dw .Ch1_Lead+!ARAMC
    dw .Ch2_Harmony+!ARAMC
    dw .Ch3_Harp+!ARAMC
    dw $0000
    dw $0000
    dw $0000
    dw $0000

  .Ch0_Bass
    %SetMasterVolume($98)
    %SetTempo(74)
    %EchoVBits($0E, $1A, $1A)
    %EchoParams($02, $1C, $02)
    %Trombone()
    %SetChannelVolume($94)
    %SetPan($0A)
    %SetDurationN(!4th, $6E)
    ; A: Am, G, F, Em, Am, G, Dm, E7 (8 bars)
    %ChannelTranspose(0)  : %CallSubroutine(.bass_bar+!ARAMC, 1)
    %ChannelTranspose(-2) : %CallSubroutine(.bass_bar+!ARAMC, 1)
    %ChannelTranspose(-4) : %CallSubroutine(.bass_bar+!ARAMC, 1)
    %ChannelTranspose(-5) : %CallSubroutine(.bass_bar+!ARAMC, 1)
    %ChannelTranspose(0)  : %CallSubroutine(.bass_bar+!ARAMC, 1)
    %ChannelTranspose(-2) : %CallSubroutine(.bass_bar+!ARAMC, 1)
    %ChannelTranspose(-7) : %CallSubroutine(.bass_bar+!ARAMC, 1)
    %ChannelTranspose(-5) : %CallSubroutine(.bass_bar+!ARAMC, 1)
    ; B: Dm, Am, F, G, Dm, Em, F, E7 (8 bars)
    %ChannelTranspose(-7) : %CallSubroutine(.bass_bar+!ARAMC, 1)
    %ChannelTranspose(0)  : %CallSubroutine(.bass_bar+!ARAMC, 1)
    %ChannelTranspose(-4) : %CallSubroutine(.bass_bar+!ARAMC, 1)
    %ChannelTranspose(-2) : %CallSubroutine(.bass_bar+!ARAMC, 1)
    %ChannelTranspose(-7) : %CallSubroutine(.bass_bar+!ARAMC, 1)
    %ChannelTranspose(-5) : %CallSubroutine(.bass_bar+!ARAMC, 1)
    %ChannelTranspose(-4) : %CallSubroutine(.bass_bar+!ARAMC, 1)
    %ChannelTranspose(-5) : %CallSubroutine(.bass_bar+!ARAMC, 1)
    %ChannelTranspose(0)
    db $00

  .Ch1_Lead
    %Ocarina()
    %SetChannelVolume($B4)
    %SetPan($0D)
    %SetDurationN(!4th, $6E)
    %CallSubroutine(.lead_a+!ARAMC, 1)
    %CallSubroutine(.lead_b+!ARAMC, 1)
    db $00

  .Ch2_Harmony
    %Horn()
    %SetChannelVolume($90)
    %SetPan($07)
    %SetDurationN(!4th, $6E)
    %CallSubroutine(.harm_a+!ARAMC, 1)
    %CallSubroutine(.harm_b+!ARAMC, 1)
    db $00

  .Ch3_Harp
    %Harp()
    %SetChannelVolume($98)
    %SetPan($0B)
    %SetDurationN(!8th, $6E)
    ; A: Am, G, F, Em, Am, G, Dm, E (8 bars)
    %ChannelTranspose(0)  : %CallSubroutine(.arp_min+!ARAMC, 1)
    %ChannelTranspose(-2) : %CallSubroutine(.arp_maj+!ARAMC, 1)
    %ChannelTranspose(-4) : %CallSubroutine(.arp_maj+!ARAMC, 1)
    %ChannelTranspose(-5) : %CallSubroutine(.arp_min+!ARAMC, 1)
    %ChannelTranspose(0)  : %CallSubroutine(.arp_min+!ARAMC, 1)
    %ChannelTranspose(-2) : %CallSubroutine(.arp_maj+!ARAMC, 1)
    %ChannelTranspose(-7) : %CallSubroutine(.arp_min+!ARAMC, 1)
    %ChannelTranspose(-5) : %CallSubroutine(.arp_maj+!ARAMC, 1)
    ; B: Dm, Am, F, G, Dm, Em, F, E (8 bars)
    %ChannelTranspose(-7) : %CallSubroutine(.arp_min+!ARAMC, 1)
    %ChannelTranspose(0)  : %CallSubroutine(.arp_min+!ARAMC, 1)
    %ChannelTranspose(-4) : %CallSubroutine(.arp_maj+!ARAMC, 1)
    %ChannelTranspose(-2) : %CallSubroutine(.arp_maj+!ARAMC, 1)
    %ChannelTranspose(-7) : %CallSubroutine(.arp_min+!ARAMC, 1)
    %ChannelTranspose(-5) : %CallSubroutine(.arp_min+!ARAMC, 1)
    %ChannelTranspose(-4) : %CallSubroutine(.arp_maj+!ARAMC, 1)
    %ChannelTranspose(-5) : %CallSubroutine(.arp_maj+!ARAMC, 1)
    %ChannelTranspose(0)
    db $00

  ; --- Subroutines (every bar = 4q) ---
  .bass_bar ; 1 bar on A2
    db !4thD, A2, !8th, E3, !4th, A2, E2
    db $00

  .arp_min ; 1 bar minor arpeggio on A3
    db !8th, A3, C4, E4, C4, A3, C4, E4, C4
    db $00

  .arp_maj ; 1 bar major arpeggio on A3
    db !8th, A3, C4s, E4, C4s, A3, C4s, E4, C4s
    db $00

  .lead_a ; 8 bars (32q)
    db !4th, E4, !8th, A4, B4, !4th, C5, B4
    db !4thD, A4, !8th, G4, !4th, D4, Tie
    db !4th, C4, !8th, F4, G4, !4th, A4, G4
    db !4thD, E4, !8th, D4, !4th, E4, Tie
    db !4th, E4, !8th, A4, B4, !4th, C5, D5
    db !4thD, B4, !8th, A4, !4th, G4, E4
    db !4th, F4, !8th, E4, D4, !4th, A4, F4
    db !4th, E4, Tie, G4s, E4
    db $00

  .lead_b ; 8 bars (32q)
    db !4thD, D5, !8th, C5, !4th, A4, F4
    db !4thD, E5, !8th, D5, !4th, C5, A4
    db !4th, C5, !8th, B4, A4, !4th, F4, A4
    db !4th, B4, Tie, G4, Tie
    db !4thD, D5, !8th, C5, !4th, A4, F4
    db !4thD, B4, !8th, A4, !4th, G4, E4
    db !4th, A4, !8th, G4, F4, !4th, E4, D4
    db !4th, E4, Tie, G4s, Tie
    db $00

  .harm_a ; 8 bars (32q)
    db !4th, C4, Tie, E4, Tie,  B3, Tie, D4, Tie
    db A3, Tie, C4, Tie,        B3, Tie, G3, Tie
    db C4, Tie, E4, Tie,        B3, Tie, D4, Tie
    db A3, Tie, F3, Tie,        G3s, Tie, B3, Tie
    db $00

  .harm_b ; 8 bars (32q)
    db !4th, F3, Tie, A3, Tie,  A3, Tie, C4, Tie
    db A3, Tie, C4, Tie,        G3, Tie, B3, Tie
    db F3, Tie, A3, Tie,        G3, Tie, B3, Tie
    db A3, Tie, F3, Tie,        G3s, Tie, B3, Tie
    db $00
}

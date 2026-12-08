; =========================================================
; Mermaid's Cave (Oracle of Ages style — UW $06)
; Arranged for Oracle of Secrets (Permanent ARAM $0560+, cold-boot resident).
;
; Key: E minor / Aeolian, tempo 76 (~122 BPM). 8-bar hypnotic water-temple loop.
; Channels: 0 Strings deep bass (dry), 1 Ocarina melody (echo),
;           2 Harp watery arpeggios (echo), 3 Choir ethereal pad (echo).
; Mix: Master $98, echo on Ch 1-3 ($0E), warm LPF ($02; pairs with live $F9 underwater FIR).
; =========================================================

MermaidsCave:
{
  !ARAMAddr = uwperm_aram(MermaidsCave)
  !ARAMC = !ARAMAddr-MermaidsCave

  dw .Channels+!ARAMC ; Section 0: 8-bar hypnotic loop (!ARAMAddr+$08)
  dw $00FF
  dw !ARAMAddr+$00 ; Loop back to Section 0
  dw $0000

  .Channels
    dw .Ch0_Bass+!ARAMC
    dw .Ch1_Ocarina+!ARAMC
    dw .Ch2_Harp+!ARAMC
    dw .Ch3_Choir+!ARAMC
    dw $0000
    dw $0000
    dw $0000
    dw $0000

  .Ch0_Bass
    %SetMasterVolume($98)
    %SetTempo(76)
    %EchoVBits($0E, $1C, $1C)
    %EchoParams($02, $22, $02)
    %Strings()
    %SetChannelVolume($94)
    %SetPan($0A)
    %SetDurationN(!4th, $6E)
    ; Em, D, C, Bm, Am, Bm, C, B7 (8 bars)
    %ChannelTranspose(0)  : %CallSubroutine(.bass_bar+!ARAMC, 1)
    %ChannelTranspose(-2) : %CallSubroutine(.bass_bar+!ARAMC, 1)
    %ChannelTranspose(-4) : %CallSubroutine(.bass_bar+!ARAMC, 1)
    %ChannelTranspose(-5) : %CallSubroutine(.bass_bar+!ARAMC, 1)
    %ChannelTranspose(-7) : %CallSubroutine(.bass_bar+!ARAMC, 1)
    %ChannelTranspose(-5) : %CallSubroutine(.bass_bar+!ARAMC, 1)
    %ChannelTranspose(-4) : %CallSubroutine(.bass_bar+!ARAMC, 1)
    %ChannelTranspose(-5) : %CallSubroutine(.bass_bar+!ARAMC, 1)
    %ChannelTranspose(0)
    db $00

  .Ch1_Ocarina
    %Ocarina()
    %SetChannelVolume($B4)
    %SetPan($0E)
    %SetDurationN(!4th, $6E)
    %CallSubroutine(.melody+!ARAMC, 1)
    db $00

  .Ch2_Harp
    %Harp()
    %SetChannelVolume($9C)
    %SetPan($06)
    %SetDurationN(!8th, $6E)
    ; Em, D, C, Bm, Am, Bm, C, B (8 bars)
    %ChannelTranspose(0)  : %CallSubroutine(.arp_min+!ARAMC, 1)
    %ChannelTranspose(-2) : %CallSubroutine(.arp_maj+!ARAMC, 1)
    %ChannelTranspose(-4) : %CallSubroutine(.arp_maj+!ARAMC, 1)
    %ChannelTranspose(-5) : %CallSubroutine(.arp_min+!ARAMC, 1)
    %ChannelTranspose(-7) : %CallSubroutine(.arp_min+!ARAMC, 1)
    %ChannelTranspose(-5) : %CallSubroutine(.arp_min+!ARAMC, 1)
    %ChannelTranspose(-4) : %CallSubroutine(.arp_maj+!ARAMC, 1)
    %ChannelTranspose(-5) : %CallSubroutine(.arp_maj+!ARAMC, 1)
    %ChannelTranspose(0)
    db $00

  .Ch3_Choir
    %Choir()
    %SetChannelVolume($8C)
    %SetPan($0A)
    %SetDurationN(!4th, $6E)
    db !4th, B3, Tie, G3, Tie,   A3, Tie, F3s, Tie
    db G3, Tie, E3, Tie,         F3s, Tie, D3, Tie
    db E3, Tie, C3, Tie,         F3s, Tie, D3, Tie
    db G3, Tie, E3, Tie,         F3s, Tie, D3s, Tie
    db $00

  ; --- Subroutines (1 bar = 4q) ---
  .bass_bar ; on E2
    db !4thD, E2, !8th, B2, !4th, E2, B1
    db $00

  .arp_min ; watery minor arpeggio on E3
    db !8th, E3, G3, B3, E4, B3, G3, E3, B3
    db $00

  .arp_maj ; watery major arpeggio on E3
    db !8th, E3, G3s, B3, E4, B3, G3s, E3, B3
    db $00

  .melody ; 8 bars (32q)
    db !4th, B4, !8th, E5, F5s, !4th, G5, F5s
    db !4thD, D5, !8th, B4, !4th, A4, Tie
    db !4th, G4, !8th, C5, D5, !4th, E5, D5
    db !4thD, B4, !8th, A4, !4th, F4s, Tie
    db !4th, A4, !8th, C5, B4, !4th, A4, G4
    db !4th, F4s, !8th, B4, A4, !4th, F4s, D4
    db !4th, E4, !8th, G4, B4, !4th, C5, G4
    db !4th, F4s, Tie, B4, D4s
    db $00
}

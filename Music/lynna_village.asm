; =========================================================
; Lynna / Horon Village (Oracle of Ages/Seasons style — OW $14)
; Arranged for Oracle of Secrets (OWExtSongChain, ARAM $3B00..$3BFF).
;
; Key: G major, tempo 88 (~142 BPM). 8-bar lively town loop.
; Channels: 0 Piano bouncy bass (dry), 1 Ocarina melody (echo),
;           2 Harp sparkle chords (echo), 3 Snare light brush (dry).
; Mix: Master $98, echo on Ch 1-2 ($06), warm LPF ($02).
; =========================================================

LynnaVillage:
{
  !ARAMAddr = owextaux_aram(LynnaVillage)
  !ARAMC = !ARAMAddr-LynnaVillage

  dw .Channels+!ARAMC ; Section 0: 8-bar loop (!ARAMAddr+$08)
  dw $00FF
  dw !ARAMAddr+$00
  dw $0000

  .Channels
    dw .Ch0_Bass+!ARAMC
    dw .Ch1_Lead+!ARAMC
    dw .Ch2_Harp+!ARAMC
    dw .Ch3_Snare+!ARAMC
    dw $0000, $0000, $0000, $0000

  .Ch0_Bass
    %SetMasterVolume($98)
    %SetTempo(88)
    %EchoVBits($06, $16, $16)
    %EchoParams($02, $14, $02)
    %Piano()
    %SetChannelVolume($94)
    %SetPan($0A)
    %SetDurationN(!4th, $6E)
    ; G, D, Em, Bm, C, G, Am, D (8 bars)
    db G2, D3, G2, D3,   D2, A2, D2, A2
    db E2, B2, E2, B2,         B2, F2s, B2, F2s
    db C2, G2, C2, G2,         G2, D3, G2, D3
    db A2, E3, A2, E3,         D2, A2, D2, A2
    db $00

  .Ch1_Lead
    %Ocarina()
    %SetChannelVolume($B4)
    %SetPan($0D)
    %SetDurationN(!8th, $6E)
    db B4, D5, !4th, G5, !8th, F5s, E5, !4th, D5
    db !8th, A4, D5, !4th, F5s, !8th, E5, D5, !4th, B4
    db !8th, E5, G5, !4th, B5, !8th, A5, G5, !4th, F5s
    db !8th, D5, F5s, !4th, B4, !8th, D5, B4, !4th, A4
    db !8th, C5, E5, !4th, G5, !8th, F5s, E5, !4th, D5
    db !8th, B4, D5, !4th, G5, !8th, E5, D5, !4th, B4
    db !8th, A4, C5, !4th, E5, !8th, D5, C5, !4th, B4
    db !8th, A4, D5, !4th, F5s, D5, Tie
    db $00

  .Ch2_Harp
    %Harp()
    %SetChannelVolume($98)
    %SetPan($07)
    %SetDurationN(!8th, $6E)
    ; G, D, Em, Bm, C, G, Am, D (8 bars)
    %CallSubroutine(.arp_maj+!ARAMC, 1)
    %ChannelTranspose(-5) : %CallSubroutine(.arp_maj+!ARAMC, 1)
    %ChannelTranspose(-3) : %CallSubroutine(.arp_min+!ARAMC, 1)
    %ChannelTranspose(4)  : %CallSubroutine(.arp_min+!ARAMC, 1)
    %ChannelTranspose(-7) : %CallSubroutine(.arp_maj+!ARAMC, 1)
    %ChannelTranspose(0)  : %CallSubroutine(.arp_maj+!ARAMC, 1)
    %ChannelTranspose(2)  : %CallSubroutine(.arp_min+!ARAMC, 1)
    %ChannelTranspose(-5) : %CallSubroutine(.arp_maj+!ARAMC, 1)
    db $00

  .Ch3_Snare
    %Snare()
    %SetChannelVolume($68)
    %SetPan($0C)
    %SetDurationN(!4th, $6E)
    %CallSubroutine(.snare_bar+!ARAMC, 8)
    db $00

  .arp_maj ; on G3 (4q)
    db !8th, Rest, G3, B3, D4, Rest, G3, B3, D4, $00
  .arp_min ; on G3 (4q)
    db !8th, Rest, G3, A3s, D4, Rest, G3, A3s, D4, $00
  .snare_bar ; (4q)
    db !4th, Rest, !8th, E5, Rest, !4th, Rest, !8th, E5, E5, $00
}

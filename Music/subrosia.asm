; =========================================================
; Subrosia (Oracle of Seasons style — UW $05)
; Arranged for Oracle of Secrets (Permanent ARAM $0560+, cold-boot resident).
;
; Key: D harmonic minor, tempo 96 (~154 BPM). 8-bar quirky subterranean groove.
; Channels: 0 Piano bouncy bass (dry), 1 Trumpet/Ocarina quirky lead (echo),
;           2 Harp off-beat chords (echo), 3 Timpani/Snare groove (dry).
; Mix: Master $9A, echo on Ch 1-2 ($06), warm LPF ($02).
; =========================================================

SubrosiaTheme:
{
  !ARAMAddr = uwperm_aram(SubrosiaTheme)
  !ARAMC = !ARAMAddr-SubrosiaTheme

  dw .Channels+!ARAMC ; Section 0: 8-bar bouncy loop (!ARAMAddr+$08)
  dw $00FF
  dw !ARAMAddr+$00 ; Loop back to Section 0
  dw $0000

  .Channels
    dw .Ch0_Bass+!ARAMC
    dw .Ch1_Lead+!ARAMC
    dw .Ch2_Harp+!ARAMC
    dw .Ch3_Drums+!ARAMC
    dw $0000
    dw $0000
    dw $0000
    dw $0000

  .Ch0_Bass
    %SetMasterVolume($9A)
    %SetTempo(96)
    %EchoVBits($06, $14, $14)
    %EchoParams($02, $14, $02)
    %Piano()
    %SetChannelVolume($96)
    %SetPan($0A)
    %SetDurationN(!4th, $6E)
    ; Dm, A7, Dm, A7, Gm, Dm, Bb, A7 (8 bars)
    db D2, A2, F2, A2,   A1, E2, C2s, E2
    db D2, A2, F2, A2,         A1, E2, C2s, E2
    db G1, D2, A1s, D2,        D2, A2, F2, A2
    db A1s, F2, D2, F2,        A1, E2, C2s, E2
    db $00

  .Ch1_Lead
    %Ocarina()
    %SetChannelVolume($B4)
    %SetPan($0E)
    %SetDurationN(!8th, $6E)
    %CallSubroutine(.melody+!ARAMC, 1)
    db $00

  .Ch2_Harp
    %Harp()
    %SetChannelVolume($96)
    %SetPan($06)
    %SetDurationN(!8th, $6E)
    ; Dm, A, Dm, A, Gm, Dm, Bb, A (8 bars)
    %ChannelTranspose(0)  : %CallSubroutine(.chk_min+!ARAMC, 1)
    %ChannelTranspose(-5) : %CallSubroutine(.chk_maj+!ARAMC, 1)
    %ChannelTranspose(0)  : %CallSubroutine(.chk_min+!ARAMC, 1)
    %ChannelTranspose(-5) : %CallSubroutine(.chk_maj+!ARAMC, 1)
    %ChannelTranspose(-7) : %CallSubroutine(.chk_min+!ARAMC, 1)
    %ChannelTranspose(0)  : %CallSubroutine(.chk_min+!ARAMC, 1)
    %ChannelTranspose(-4) : %CallSubroutine(.chk_maj+!ARAMC, 1)
    %ChannelTranspose(-5) : %CallSubroutine(.chk_maj+!ARAMC, 1)
    %ChannelTranspose(0)
    db $00

  .Ch3_Drums
    %SetPan($0C)
    %SetDurationN(!4th, $6E)
    %CallSubroutine(.drum_bar+!ARAMC, 8)
    db $00

  ; --- Subroutines (1 bar = 4q) ---
  .chk_min ; off-beat staccato Dm
    db !8th, Rest, D3, F3, A3, Rest, D3, F3, A3
    db $00

  .chk_maj ; off-beat staccato D
    db !8th, Rest, D3, F3s, A3, Rest, D3, F3s, A3
    db $00

  .drum_bar ; bouncy timpani + snare groove (4q)
    %Tympani() : %SetChannelVolume($76)
    db !4th, D2
    %Snare()   : %SetChannelVolume($72)
    db !8th, E5, Rest
    %Tympani() : %SetChannelVolume($76)
    db !8th, D2, A1
    %Snare()   : %SetChannelVolume($72)
    db !8th, E5, E5
    db $00

  .melody ; 8 bars (32q)
    db !8th, D4, F4, !4th, A4, !8th, A4s, A4, !4th, F4
    db !8th, E4, C4s, !4th, A3, !8th, E4, G4, !4th, E4
    db !8th, D4, F4, !4th, A4, !8th, D5, C5s, !4th, A4
    db !8th, A4s, A4, !4th, G4, !8th, F4, E4, !4th, C4s
    db !8th, G4, A4s, !4th, D5, !8th, C5, A4s, !4th, G4
    db !8th, F4, A4, !4th, D5, !8th, A4, F4, !4th, D4
    db !8th, A4s, G4, !4th, F4, !8th, E4, D4, !4th, F4
    db !8th, E4, C4s, !4th, A4, !4th, G4, E4
    db $00
}

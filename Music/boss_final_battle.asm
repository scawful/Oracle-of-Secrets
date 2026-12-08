; =========================================================
; Oracle of Ages / Seasons — Ganon Final Boss (SNES Arrangement)
; Song UW $08, UW extension main block (ARAM $FCC0..$FF1F, 608 B max).
; Used for the finale chain (Kydreeok & Ganondorf Sanctum).
;
; Key: C minor / Phrygian tension, tempo 102 (~164 BPM).
; Structure: 2-bar frantic fanfare intro + 16-bar seamless loop (A 8 + B 8).
;   A (8 bars): Driving Oracle octave bass (Cm - Bb - Ab - G x2) under
;               rapid-fire Trumpet lead, Horn counter-chords, Timpani & Snare.
;   B (8 bars): Soaring tragic climax (Fm - Gm - Ab - Bb | Cm - Bb - Ab - G)
;               where urgent 16th-note Strings arpeggios burst in over the
;               full ensemble, ending with a double-time Timpani/Snare fill.
;
; Channels: 0 Trombone bass (dry), 1 Trumpet lead (echo), 2 Horn harmony (echo),
;           3 Strings 16th arp (echo), 4 Timpani (dry), 5 Snare/Cymbal (dry).
; Echo on Ch 1-3 ($0E), warm low-pass filter ($02).
; =========================================================

BossFinalBattle:
{
  !ARAMAddr = uwextmain_aram(BossFinalBattle)
  !ARAMC = !ARAMAddr-BossFinalBattle

  dw .ChannelsIntro+!ARAMC ; Section 0: 2-bar intro
  dw .ChannelsMain+!ARAMC  ; Section 1: 16-bar loop
  dw $00FF
  dw !ARAMAddr+$02         ; Loop back to Section 1
  dw $0000

  .ChannelsIntro
    dw .Intro0_Bass+!ARAMC
    dw .Intro1_Trumpet+!ARAMC
    dw .Intro2_Horn+!ARAMC
    dw .Intro3_Strings+!ARAMC
    dw .Intro4_Timpani+!ARAMC
    dw .Intro5_Snare+!ARAMC
    dw $0000
    dw $0000

  .ChannelsMain
    dw .Main0_Bass+!ARAMC
    dw .Main1_Trumpet+!ARAMC
    dw .Main2_Horn+!ARAMC
    dw .Main3_Strings+!ARAMC
    dw .Main4_Timpani+!ARAMC
    dw .Main5_Perc+!ARAMC
    dw $0000
    dw $0000

  ; -------------------------------------------------------
  ; Section 0: 2-Bar Frantic Fanfare Intro (8 quarter notes / ch)
  ; -------------------------------------------------------
  .Intro0_Bass
    %SetMasterVolume($A2)
    %SetTempo(102)
    %EchoVBits($0E, $18, $18)
    %EchoParams($02, $1A, $02)
    %Trombone()
    %SetChannelVolume($B4)
    %SetPan($0A)
    %SetDurationN(!8th, $6E)
    db C2, C3, C2, C3, C2s, C3s, C2s, C3s
    db C2, C3, B1, B2, G1, G2, G2, G2
    db $00

  .Intro1_Trumpet
    %Trumpet()
    %SetChannelVolume($B8)
    %SetPan($0D)
    %SetDurationN(!8th, $6E)
    db C5, B4, A4s, A4, G4s, G4, F4s, F4
    db G4, !16th, F4s, G4, !8th, G4s, G4, !4th, B4, Tie
    db $00

  .Intro2_Horn
    %Horn()
    %SetChannelVolume($A2)
    %SetPan($06)
    %SetDurationN(!4th, $6E)
    db C4, Tie, C4s, Tie, D4s, D4, G3, Tie
    db $00

  .Intro3_Strings
    %Strings()
    %SetChannelVolume($8E)
    %SetPan($0C)
    %SetDurationN(!16th, $6E)
    %CallSubroutine(.arp_cm+!ARAMC, 4)
    %CallSubroutine(.arp_g+!ARAMC, 4)
    db $00

  .Intro4_Timpani
    %Tympani()
    %SetChannelVolume($94)
    %SetPan($09)
    %SetDurationN(!16th, $6E)
    %CallSubroutine(.roll_c+!ARAMC, 6)
    %ChannelTranspose($FB) : %CallSubroutine(.roll_c+!ARAMC, 2)
    %ChannelTranspose($00)
    db $00

  .Intro5_Snare
    %Cymbal()
    %SetChannelVolume($84)
    %SetPan($0B)
    %SetDurationN(!4th, $6E)
    %CallSubroutine(.cym_bar+!ARAMC, 1)
    %Snare()
    %SetChannelVolume($7A)
    %SetDurationN(!16th, $6E)
    %CallSubroutine(.snare_16+!ARAMC, 4)
    db $00

  ; -------------------------------------------------------
  ; Section 1: 16-Bar Main Loop (64 quarter notes / ch)
  ; -------------------------------------------------------
  .Main0_Bass
    %SetDurationN(!8th, $6E)
    ; A: Cm-Bb-Ab-G x2 (8 bars)
    %CallSubroutine(.bass_a+!ARAMC, 2)
    ; B1: Fm-Gm-Ab-Bb (4 bars)
    %ChannelTranspose($05) : %CallSubroutine(.bass_bar+!ARAMC, 1)
    %ChannelTranspose($07) : %CallSubroutine(.bass_bar+!ARAMC, 1)
    %ChannelTranspose($FC) : %CallSubroutine(.bass_bar+!ARAMC, 1)
    %ChannelTranspose($FE) : %CallSubroutine(.bass_bar+!ARAMC, 1)
    %ChannelTranspose($00)
    ; B2: Cm-Bb-Ab-G (4 bars)
    %CallSubroutine(.bass_a+!ARAMC, 1)
    db $00

  .Main1_Trumpet
    %SetChannelVolume($B8)
    %SetDurationN(!8th, $6E)
    ; A (8 bars): rapid-fire Oracle Ganon battle hook
    %CallSubroutine(.lead_a1+!ARAMC, 1)
    db G4, B4, D5, G5, F5, D5, B4, Tie
    %CallSubroutine(.lead_a1+!ARAMC, 1)
    db G4, B4, D5, F5, G5, Tie, Tie, Tie
    ; B (8 bars): soaring dramatic climb & turnaround
    db F5, Tie, G5s, G5, F5, D5s, C5, G4s
    db G5, Tie, A5s, G5, F5, D5, B4, G4
    db G5s, Tie, G5, F5, D5s, Tie, C5, D5s
    db F5, Tie, D5, A4s, F4, A4s, D5, F5
    db G5, Tie, D5s, C5, G5, F5s, G5, A5s
    db F5, Tie, D5, A4s, F5, D5, A4s, F4
    db G4s, C5, D5s, G5, F5, D5s, C5, G4s
    db B5, G5, D5, B4, G4, B4, D5, G5
    db $00

  .Main2_Horn
    %SetChannelVolume($A0)
    %SetDurationN(!4th, $6E)
    ; A (8 bars)
    %CallSubroutine(.horn_a+!ARAMC, 2)
    ; B1 (4 bars: Fm-Gm-Ab-Bb)
    db F4, Tie, G4s, F4,  G4, Tie, A4s, G4
    db G4s, Tie, D4s, C4, A4s, Tie, F4, D4
    ; B2 (4 bars: Cm-Bb-Ab-G)
    %CallSubroutine(.horn_a+!ARAMC, 1)
    db $00

  .Main3_Strings
    %SetChannelVolume($8A)
    ; A (8 bars): dramatic rests so B bursts in with full 16th-note urgency
    %SetDurationN(!4th, $6E)
    %CallSubroutine(.rest_bar+!ARAMC, 8)
    ; B (8 bars: Fm-Gm-Ab-Bb | Cm-Bb-Ab-G in driving 16ths)
    %SetDurationN(!16th, $6E)
    %ChannelTranspose($05) : %CallSubroutine(.arp_cm+!ARAMC, 4)
    %ChannelTranspose($07) : %CallSubroutine(.arp_cm+!ARAMC, 4)
    %ChannelTranspose($FC) : %CallSubroutine(.arp_maj+!ARAMC, 4)
    %ChannelTranspose($FE) : %CallSubroutine(.arp_maj+!ARAMC, 4)
    %ChannelTranspose($00) : %CallSubroutine(.arp_cm+!ARAMC, 4)
    %ChannelTranspose($FE) : %CallSubroutine(.arp_maj+!ARAMC, 4)
    %ChannelTranspose($FC) : %CallSubroutine(.arp_maj+!ARAMC, 4)
    %ChannelTranspose($00) : %CallSubroutine(.arp_g+!ARAMC, 4)
    db $00

  .Main4_Timpani
    %SetChannelVolume($90)
    %SetDurationN(!8th, $6E)
    %CallSubroutine(.timp_bar+!ARAMC, 15)
    %SetDurationN(!16th, $6E)
    %ChannelTranspose($FB) : %CallSubroutine(.roll_c+!ARAMC, 4)
    %ChannelTranspose($00)
    db $00

  .Main5_Perc
    %SetChannelVolume($7A)
    %Cymbal() : %CallSubroutine(.cym_bar+!ARAMC, 1)
    %Snare()  : %CallSubroutine(.snare_bar+!ARAMC, 3)
    %Cymbal() : %CallSubroutine(.cym_bar+!ARAMC, 1)
    %Snare()  : %CallSubroutine(.snare_bar+!ARAMC, 3)
    %Cymbal() : %CallSubroutine(.cym_bar+!ARAMC, 1)
    %Snare()  : %CallSubroutine(.snare_bar+!ARAMC, 6)
    %SetDurationN(!16th, $6E)
    %CallSubroutine(.snare_16+!ARAMC, 4)
    db $00

  ; -------------------------------------------------------
  ; Subroutines (zero nesting!)
  ; -------------------------------------------------------
  .rest_bar ; 1 bar rest
    db Rest, Rest, Rest, Rest
    db $00

  .bass_bar ; 1 bar driving octave 8ths on C2/C3
    db C2, C3, C2, C3, C2, C2, C3, C2
    db $00

  .bass_a ; 4 bars: Cm - Bb - Ab - G
    db C2, C3, C2, C3, C2, C2, C3, C2
    db A1s, A2s, A1s, A2s, A1s, A1s, A2s, A1s
    db G1s, G2s, G1s, G2s, G1s, G1s, G2s, G1s
    db G1, G2, G1, G2, G1, G1, G2, G1
    db $00

  .lead_a1 ; 3 bars of iconic Oracle Ganon hook (Cm - Bb - Ab)
    db C5, D5s, G5, F5s, G5, D5s, C5, G4
    db A4s, D5, F5, D5, A4s, Tie, F4, A4s
    db G4s, C5, D5s, C5, G4s, Tie, D4s, G4s
    db $00

  .horn_a ; 4 bars: Cm - Bb - Ab - G
    db C4, G3, C4, D4s,  A3s, F3, A3s, D4
    db G3s, D3s, G3s, C4, G3, B3, D4, Tie
    db $00

  .arp_cm ; 1 beat C minor 16ths
    db C4, D4s, G4, D4s
    db $00

  .arp_maj ; 1 beat C major 16ths
    db C4, E4, G4, E4
    db $00

  .arp_g ; 1 beat G major 16ths
    db G3, B3, D4, B3
    db $00

  .roll_c ; 1 beat timpani roll
    db C2, C2, C2, C2
    db $00

  .timp_bar ; 1 bar boss timpani
    db C2, Rest, C2, C2, G2, Rest, C2, Rest
    db $00

  .cym_bar ; 1 bar cymbal crash + rests
    db !4th, G2, Rest, Rest, Rest
    db $00

  .snare_bar ; 1 bar driving boss snare
    db !8th, E5, Rest, E5, E5, E5, Rest, E5, E5
    db $00

  .snare_16 ; 1 beat double-time snare
    db E5, E5, E5, E5
    db $00
}
BossFinalBattleEnd:

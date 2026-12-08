; =========================================================
; Oracle of Ages / Seasons — Ganon Final Boss (SNES Arrangement)
; Song UW $08, UW extension main block (ARAM $FCC0..$FF1F, 608 B max).
; Used for the finale chain (Kydreeok & Ganondorf Sanctum).
;
; Key: C minor / Phrygian tension, tempo 100 (~160 BPM).
; Structure: 4-bar ominous build & fanfare intro + 16-bar seamless loop (A 8 + B 8).
;   Intro (4 bars): Dark Choir + Timpani swell over low Strings pedal (bars 1-2),
;                   leading into Trumpet fanfare & accelerating snare roll (bars 3-4).
;   A (8 bars): Driving low Strings octave bass (Cm - Bb - Ab - G x2) under
;               balanced Trumpet lead, atmospheric Choir harmony, Timpani & Snare.
;   B (8 bars): Soaring tragic climax (Fm - Gm - Ab - Bb | Cm - Bb - Ab - G)
;               with urgent 16th-note Strings arpeggios bursting in.
;
; Mix: Master $9E, warm Strings/Choir body, softer Trumpet ($94) — no blaring horns.
; Echo on Ch 1-3 ($0E), warm low-pass filter ($02).
; =========================================================

BossFinalBattle:
{
  !ARAMAddr = uwextmain_aram(BossFinalBattle)
  !ARAMC = !ARAMAddr-BossFinalBattle

  dw .ChannelsIntro+!ARAMC ; Section 0: 4-bar intro
  dw .ChannelsMain+!ARAMC  ; Section 1: 16-bar loop
  dw $00FF
  dw !ARAMAddr+$02         ; Loop back to Section 1
  dw $0000

  .ChannelsIntro
    dw .Intro0_Bass+!ARAMC
    dw .Intro1_Trumpet+!ARAMC
    dw .Intro2_Choir+!ARAMC
    dw .Intro3_Strings+!ARAMC
    dw .Intro4_Timpani+!ARAMC
    dw .Intro5_Snare+!ARAMC
    dw $0000
    dw $0000

  .ChannelsMain
    dw .Main0_Bass+!ARAMC
    dw .Main1_Trumpet+!ARAMC
    dw .Main2_Choir+!ARAMC
    dw .Main3_Strings+!ARAMC
    dw .Main4_Timpani+!ARAMC
    dw .Main5_Perc+!ARAMC
    dw $0000
    dw $0000

  ; -------------------------------------------------------
  ; Section 0: 4-Bar Ominous Build & Fanfare Intro (16 quarter notes / ch)
  ; -------------------------------------------------------
  .Intro0_Bass
    %SetMasterVolume($9E)
    %SetTempo(100)
    %EchoVBits($0E, $18, $18)
    %EchoParams($02, $1A, $02)
    %SetInstrument($0A) ; Low Strings B (growling, defined bass)
    %SetChannelVolume($D4)
    %SetPan($0A)
    %SetDurationN(!4th, $7C)
    db C2, Tie, Tie, Tie,  C2s, Tie, Tie, Tie
    %SetDurationN(!8th, $7C)
    %CallSubroutine(.bass_bar+!ARAMC, 1)
    %ChannelTranspose($FB) : %CallSubroutine(.bass_bar+!ARAMC, 1)
    %ChannelTranspose($00)
    db $00

  .Intro1_Trumpet
    %Trumpet()
    %SetChannelVolume($94) ; Balanced lead (no blaring brass)
    %SetPan($0D)
    %SetDurationN(!4th, $62)
    %CallSubroutine(.rest_bar+!ARAMC, 2) ; Let choir + timpani build first!
    db !8th, C5, Tie, G4, C5, D5s, Tie, F5s, G5
    db !4th, B4, Tie, G5, Tie
    db $00

  .Intro2_Choir
    %Choir()
    %SetChannelVolume($44)
    %SetPan($06)
    %ChannelVolumeFade($C0, $64) ; Subtle eerie gothic swell
    %SetDurationN(!4th, $66)
    db C4, Tie, Tie, Tie,  C4s, Tie, Tie, Tie
    %Horn()
    %SetChannelVolume($82) ; Warm brass enters for bars 3-4 fanfare!
    db D4s, Tie, D4, Tie,  B3, Tie, Tie, Tie
    db $00

  .Intro3_Strings
    %Strings()
    %SetChannelVolume($A4) ; Smooth, balanced strings (never hot on intro entry)
    %SetPan($0C)
    %SetDurationN(!4th, $64)
    %CallSubroutine(.rest_bar+!ARAMC, 2)
    %SetDurationN(!16th, $64)
    %CallSubroutine(.arp_cm+!ARAMC, 4)
    %CallSubroutine(.arp_g+!ARAMC, 4)
    db $00

  .Intro4_Timpani
    %Tympani()
    %SetChannelVolume($66)
    %SetPan($09)
    %ChannelVolumeFade($C0, $94)
    %SetDurationN(!16th, $6E)
    %CallSubroutine(.roll_c+!ARAMC, 12)
    %ChannelTranspose($FB) : %CallSubroutine(.roll_c+!ARAMC, 4)
    %ChannelTranspose($00)
    db $00

  .Intro5_Snare
    %SetChannelVolume($78)
    %SetPan($0B)
    %SetDurationN(!4th, $6E)
    %CallSubroutine(.rest_bar+!ARAMC, 2)
    %CallSubroutine(.cym_bar+!ARAMC, 1)
    %SetDurationN(!16th, $6A)
    %CallSubroutine(.snare_16+!ARAMC, 4)
    db $00

  ; -------------------------------------------------------
  ; Section 1: 16-Bar Main Loop (64 quarter notes / ch)
  ; -------------------------------------------------------
  .Main0_Bass
    %SetDurationN(!8th, $7C)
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
    %SetDurationN(!8th, $60)
    ; A (8 bars): Oracle Ganon battle hook
    %CallSubroutine(.lead_a1+!ARAMC, 1)
    db G4, B4, D5, G5, F5, D5, B4, Tie
    %CallSubroutine(.lead_a1+!ARAMC, 1)
    db G4, B4, D5, F5, G5, Tie, Tie, Tie
    ; B (8 bars): soaring climb + triumphant return of main hook over 16th strings
    db F5, Tie, G5s, G5, F5, D5s, C5, G4s
    db G5, Tie, A5s, G5, F5, D5, B4, G4
    db G5s, Tie, G5, F5, D5s, Tie, C5, D5s
    db F5, Tie, D5, A4s, F4, A4s, D5, F5
    %CallSubroutine(.lead_a1+!ARAMC, 1)
    db B5, G5, D5, B4, G4, B4, D5, G5
    db $00

  .Main2_Choir
    %Choir()
    %SetChannelVolume($62) ; A1 (4 bars): subtle choir lets bass & strings shine
    %SetDurationN(!4th, $66)
    %CallSubroutine(.choir_a+!ARAMC, 1)
    %Horn()
    %SetChannelVolume($86) ; A2 + B (12 bars): warm brass swells in for the big moments!
    %CallSubroutine(.choir_a+!ARAMC, 1)
    ; B1 (4 bars: Fm-Gm-Ab-Bb)
    db F4, Tie, G4s, F4,  G4, Tie, A4s, G4
    db G4s, Tie, D4s, C4, A4s, Tie, F4, D4
    ; B2 (4 bars: Cm-Bb-Ab-G)
    %CallSubroutine(.choir_a+!ARAMC, 1)
    db $00

  .Main3_Strings
    ; A (8 bars): rests so B bursts in with urgency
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
    %SetDurationN(!8th, $6A)
    %CallSubroutine(.timp_bar+!ARAMC, 15)
    %SetDurationN(!16th, $6A)
    %ChannelTranspose($FB) : %CallSubroutine(.roll_c+!ARAMC, 4)
    %ChannelTranspose($00)
    db $00

  .Main5_Perc
    %CallSubroutine(.cym_bar+!ARAMC, 1)
    %CallSubroutine(.snare_bar+!ARAMC, 3)
    %CallSubroutine(.cym_bar+!ARAMC, 1)
    %CallSubroutine(.snare_bar+!ARAMC, 3)
    %CallSubroutine(.cym_bar+!ARAMC, 1)
    %CallSubroutine(.snare_bar+!ARAMC, 6)
    %SetDurationN(!16th, $6A)
    %CallSubroutine(.snare_16+!ARAMC, 4)
    db $00

  ; -------------------------------------------------------
  ; Subroutines (zero nesting!)
  ; -------------------------------------------------------
  .rest_bar ; 1 bar rest
    db Rest, Rest, Rest, Rest
    db $00

  .bass_bar ; 1 bar syncopated Oracle bassline (root, oct, 5th, root, m3, oct, 5th, b7)
    db C2, C3, G2, C2, D2s, C3, G2, A2s
    db $00

  .bass_a ; 4 bars with melodic bass character: Cm - Bb - Ab - G (chromatic push)
    db C2, C3, G2, C2, D2s, C3, G2, A2s
    db A1s, A2s, F2, A1s, D2, A2s, F2, G2s
    db G1s, G2s, D2s, G1s, C2, G2s, D2s, F2s
    db G1, G2, D2, G1, B1, D2, F2, F2s
    db $00

  .lead_a1 ; 3 bars of Oracle Ganon hook (Cm - Bb - Ab)
    db C5, D5s, G5, F5s, G5, D5s, C5, G4
    db A4s, D5, F5, D5, A4s, Tie, F4, A4s
    db G4s, C5, D5s, C5, G4s, Tie, D4s, G4s
    db $00

  .choir_a ; 4 bars: Cm - Bb - Ab - G
    db C4, Tie, D4s, C4,  A3s, Tie, D4, A3s
    db G3s, Tie, C4, G3s, G3, B3, D4, Tie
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

  .cym_bar ; 1 bar cymbal crash + rests, switches back to Snare
    %Cymbal()
    db !4th, G2, Rest, Rest, Rest
    %Snare()
    db $00

  .snare_bar ; 1 bar driving boss snare
    db !8th, E5, Rest, E5, E5, E5, Rest, E5, E5
    db $00

  .snare_16 ; 1 beat double-time snare
    db E5, E5, E5, E5
    db $00
}
BossFinalBattleEnd:

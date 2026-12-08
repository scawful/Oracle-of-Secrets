; =========================================================
; The Legend of Zelda: Wind Waker - Ganondorf Battle (Rewrite)
; Re-arranged for Oracle of Secrets (UW $0C, UW aux block).
;
; Key: C minor / chromatic Phrygian tension, tempo 94 (~150 BPM).
; Structure: 2-bar dramatic intro + 16-bar seamless loop (A 8 + B 8).
;   A (8 bars): Iconic driving piano ostinato (Cm -> C#m -> Cm -> C#m -> cadence)
;               with trumpet duel lead, horn counterline, strings pulse, and drums.
;   B (8 bars): Tragic soaring choir melody over trombone bass, horn harmony,
;               urgent string arpeggios, and relentless timpani/snare.
;
; Mix: Master $A0, echo on Ch 1-3 only (Horn, Trumpet/Choir, Strings);
;      Ch 0 (Piano/Bass), Ch 4 (Timpani), and Ch 5 (Snare/Cymbal) stay dry.
; =========================================================

GanondorfBattle:
{
  !ARAMAddr = uwaux_aram(GanondorfBattle)
  !ARAMC = !ARAMAddr-GanondorfBattle

  dw !ARAMAddr+$0A ; Section 0: Intro (2 bars)
  dw !ARAMAddr+$1A ; Section 1: Main Loop (16 bars)
  dw $00FF
  dw !ARAMAddr+$02 ; Loop back to Section 1
  dw $0000

  .ChannelsIntro
    dw .Intro0_Trombone+!ARAMC
    dw .Intro1_Horn+!ARAMC
    dw .Intro2_Trumpet+!ARAMC
    dw .Intro3_Strings+!ARAMC
    dw .Intro4_Timpani+!ARAMC
    dw .Intro5_Snare+!ARAMC
    dw $0000
    dw $0000

  .ChannelsMain
    dw .Main0_PianoBass+!ARAMC
    dw .Main1_Horn+!ARAMC
    dw .Main2_LeadChoir+!ARAMC
    dw .Main3_Strings+!ARAMC
    dw .Main4_Timpani+!ARAMC
    dw .Main5_Percussion+!ARAMC
    dw $0000
    dw $0000

  ; -------------------------------------------------------
  ; Section 0: Dramatic 2-Bar Intro (8 quarter notes / ch)
  ; -------------------------------------------------------
  .Intro0_Trombone
    %SetMasterVolume($9E)
    %SetTempo(94)
    %EchoVBits($0E, $18, $18)
    %EchoParams($02, $18, $02)
    %Trombone()
    %SetChannelVolume($AC)
    %SetPan($0A)
    %SetDurationN(!8th, $6E)
    %CallSubroutine(.intro_motif+!ARAMC, 1)
    db $00

  .Intro1_Horn
    %Horn()
    %SetChannelVolume($A8)
    %SetPan($06)
    %SetDurationN(!8th, $6E)
    %ChannelTranspose(12)
    %CallSubroutine(.intro_motif+!ARAMC, 1)
    %ChannelTranspose(0)
    db $00

  .Intro2_Trumpet
    %Trumpet()
    %SetChannelVolume($B4)
    %SetPan($0E)
    %SetDurationN(!4th, $6E)
    db Rest, !8th, D4s, D4, !4th, F4s, F4
    db !8th, D4s, D4, !4th, F4s, G4, Tie
    db $00

  .Intro3_Strings
    %Strings()
    %SetChannelVolume($A0)
    %SetPan($09)
    %SetDurationN(!4th, $6E)
    db C3, Tie, D3s, Tie, D3, Tie, G3, Tie
    db $00

  .Intro4_Timpani
    %Tympani()
    %SetChannelVolume($80)
    %SetPan($08)
    %SetDurationN(!4th, $6E)
    db G1, C2, G1, C2, !8th, G1, G1, C2, C2, !4th, G1, G1
    db $00

  .Intro5_Snare
    %Snare()
    %SetChannelVolume($7C)
    %SetPan($0C)
    %SetDurationN(!4th, $6E)
    db Rest, Rest, Rest, !8th, E5, E5, E5, E5, E5, E5, !4th, E5, E5
    db $00

  ; -------------------------------------------------------
  ; Section 1: Main 16-Bar Loop (A 8 bars + B 8 bars = 64q)
  ; -------------------------------------------------------

  ; Ch 0: Piano ostinato in A (8 bars), Trombone pedal bass in B (8 bars)
  .Main0_PianoBass
    %SetMasterVolume($A0)
    %EchoVBits($0E, $18, $18)
    %EchoParams($02, $18, $02)
    %Piano()
    %SetChannelVolume($9A)
    %SetPan($0A)
    %SetDurationN(!8th, $6E)
    ; A: bars 1-8
    %ChannelTranspose(0)  : %CallSubroutine(.ost_bar+!ARAMC, 2)
    %ChannelTranspose(1)  : %CallSubroutine(.ost_bar+!ARAMC, 2)
    %ChannelTranspose(0)  : %CallSubroutine(.ost_bar+!ARAMC, 1)
    %ChannelTranspose(1)  : %CallSubroutine(.ost_bar+!ARAMC, 1)
    %ChannelTranspose(0)  : %CallSubroutine(.ost_cad+!ARAMC, 1)
    ; B: bars 9-16 (Trombone bass: Ab x2, Gm, Fm, Ab, Bb, G7 x2)
    %Trombone()
    %SetChannelVolume($A8)
    %ChannelTranspose(-4) : %CallSubroutine(.bass_bar+!ARAMC, 2)
    %ChannelTranspose(-5) : %CallSubroutine(.bass_bar+!ARAMC, 1)
    %ChannelTranspose(-7) : %CallSubroutine(.bass_bar+!ARAMC, 1)
    %ChannelTranspose(-4) : %CallSubroutine(.bass_bar+!ARAMC, 1)
    %ChannelTranspose(-2) : %CallSubroutine(.bass_bar+!ARAMC, 1)
    %ChannelTranspose(-5) : %CallSubroutine(.bass_bar+!ARAMC, 1)
    %ChannelTranspose(0)
    db !4th, G2, F2, D2, B1
    db $00

  ; Ch 1: Horn harmony in A (8 bars) + countermelody in B (8 bars)
  .Main1_Horn
    %Horn()
    %SetChannelVolume($A6)
    %SetPan($06)
    %SetDurationN(!4th, $6E)
    %CallSubroutine(.horn_a+!ARAMC, 1)
    %CallSubroutine(.horn_b+!ARAMC, 1)
    db $00

  ; Ch 2: Trumpet duel lead in A (8 bars) -> Choir anthem in B (8 bars)
  .Main2_LeadChoir
    %Trumpet()
    %SetChannelVolume($B4)
    %SetPan($0E)
    %SetDurationN(!8th, $6E)
    %CallSubroutine(.lead_a+!ARAMC, 1)
    %Choir()
    %SetChannelVolume($B6)
    %CallSubroutine(.choir_b+!ARAMC, 1)
    db $00

  ; Ch 3: Driving strings pulse across all 16 bars via transposed 1-bar arpeggio
  .Main3_Strings
    %Strings()
    %SetChannelVolume($94)
    %SetPan($09)
    %SetDurationN(!8th, $6E)
    ; A: Cm x2, C#m x2, Cm, C#m, Eb/C#, G x1
    %ChannelTranspose(0)  : %CallSubroutine(.str_min+!ARAMC, 2)
    %ChannelTranspose(1)  : %CallSubroutine(.str_min+!ARAMC, 2)
    %ChannelTranspose(0)  : %CallSubroutine(.str_min+!ARAMC, 1)
    %ChannelTranspose(1)  : %CallSubroutine(.str_min+!ARAMC, 1)
    %ChannelTranspose(3)  : %CallSubroutine(.str_maj+!ARAMC, 1)
    %ChannelTranspose(-5) : %CallSubroutine(.str_maj+!ARAMC, 1)
    ; B: Ab x2, Gm, Fm, Ab, Bb, G x2
    %ChannelTranspose(-4) : %CallSubroutine(.str_maj+!ARAMC, 2)
    %ChannelTranspose(-5) : %CallSubroutine(.str_min+!ARAMC, 1)
    %ChannelTranspose(-7) : %CallSubroutine(.str_min+!ARAMC, 1)
    %ChannelTranspose(-4) : %CallSubroutine(.str_maj+!ARAMC, 1)
    %ChannelTranspose(-2) : %CallSubroutine(.str_maj+!ARAMC, 1)
    %ChannelTranspose(-5) : %CallSubroutine(.str_maj+!ARAMC, 2)
    %ChannelTranspose(0)
    db $00

  ; Ch 4: Taiko-style Timpani across all 16 bars (dry)
  .Main4_Timpani
    %Tympani()
    %SetChannelVolume($7E)
    %SetPan($08)
    %SetDurationN(!8th, $6E)
    %CallSubroutine(.timp_bar+!ARAMC, 7)
    %CallSubroutine(.timp_fill+!ARAMC, 1)
    %CallSubroutine(.timp_bar+!ARAMC, 7)
    %CallSubroutine(.timp_fill+!ARAMC, 1)
    db $00

  ; Ch 5: Dry Snare march + Cymbal downbeat accents across all 16 bars
  .Main5_Percussion
    %SetPan($0C)
    %SetDurationN(!4th, $6E)
    %CallSubroutine(.perc_4bars+!ARAMC, 4)
    db $00

  ; -------------------------------------------------------
  ; Subroutines (every bar = exact 4 quarter notes)
  ; -------------------------------------------------------

  .intro_motif ; 2 bars (8q)
    db !8th, D2s, D2, !4th, F2s, !8th, F2, D2s, !4th, D2
    db !8th, F2s, F2, !4th, D2s, D2, G2
    db $00

  .ost_bar ; 1 bar (4q)
    db !8th, G1, C2, A1s, G1, !4th, C2, C2
    db $00

  .ost_cad ; 2 bars (8q)
    db !8th, D2s, G2, F2, D2s, !4th, C2s, C2
    db !8th, B1, D2, G1, B1, !4th, G1, G1
    db $00

  .bass_bar ; 1 bar (4q)
    db !4th, C2, Tie, G2, C2
    db $00

  .str_min ; 1 bar minor arpeggio (4q)
    db !8th, C3, D3s, G3, D3s, C3, D3s, G3, D3s
    db $00

  .str_maj ; 1 bar major arpeggio (4q)
    db !8th, C3, E3, G3, E3, C3, E3, G3, E3
    db $00

  .horn_a ; 8 bars (32q)
    db !4th, C3, Tie, D3s, D3,   C3, Tie, G2, Tie
    db C3s, Tie, E3, D3s,        C3s, Tie, G2s, Tie
    db C3, Tie, D3s, F3,         E3, Tie, C3s, Tie
    db D3s, Tie, C3s, Tie,       D3, Tie, G3, Tie
    db $00

  .horn_b ; 8 bars (32q)
    db !4th, D3s, Tie, C3, D3s,  C3, Tie, G2s, Tie
    db D3, Tie, A2s, D3,         C3, Tie, G2s, Tie
    db D3s, Tie, F3, D3s,        F3, Tie, D3, Tie
    db D3, Tie, F3, Tie,         G3, Tie, F3, D3
    db $00

  .lead_a ; 8 bars (32q)
    db !8th, G3, !4th, A3s, !8th, G3, !4th, F3s, G3
    db !8th, A3s, B3, !4th, C4, !8th, A3s, G3, !4th, F3s
    db !8th, G3s, !4th, B3, !8th, G3s, !4th, G3, G3s
    db !8th, B3, C4, !4th, C4s, !8th, B3, G3s, !4th, E3
    db !8th, G3, !4th, C4, !8th, A3s, !4th, G3, D3s
    db !8th, G3s, !4th, C4s, !8th, B3, !4th, G3s, E3
    db !4th, D4s, !8th, C4s, B3, !4th, A3s, G3s
    db !4th, G3, !8th, F3s, G3, !4th, B3, G3
    db $00

  .choir_b ; 8 bars (32q)
    db !4thD, G3s, !8th, D3s, !4th, G3s, A3s
    db !4thD, C4,  !8th, A3s, !4th, G3s, Tie
    db !4thD, G3,  !8th, D3,  !4th, G3,  A3s
    db !4thD, G3s, !8th, G3,  !4th, F3,  Tie
    db !4thD, D3s, !8th, F3,  !4th, G3s, C4
    db !4thD, A3s, !8th, G3s, !4th, F3,  A3s
    db !4th,  G3,  Tie,       F3s,       G3
    db !4th,  B3,  Tie,       D4,        B3
    db $00

  .timp_bar ; 1 bar (4q)
    db !8th, G1, !4th, C2, !8th, G1, !4th, C2, C2
    db $00

  .timp_fill ; 1 bar (4q)
    db !8th, G1, G1, C2, C2, G1, G1, !4th, G1
    db $00

  .perc_4bars ; 4 bars (16q)
    %Cymbal()
    %SetChannelVolume($94)
    db !4th, G2
    %Snare()
    %SetChannelVolume($7C)
    db !8th, E5, E5, !4th, E5, !8th, E5, E5
    %CallSubroutine(.snare_bar+!ARAMC, 2)
    db !8th, E5, Rest, E5, E5, E5, E5, !4th, E5
    db $00

  .snare_bar ; 1 bar (4q)
    db !4th, Rest, !8th, E5, E5, !4th, E5, !8th, E5, E5
    db $00
}

print "End of WW Ganondorf ", pc

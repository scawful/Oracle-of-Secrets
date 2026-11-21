;=====================================================================================
; Lost Woods Theme v1.21 - Overworld Auxiliary Tail (Channel 4 + Subroutines)
; Placed in the expanded OW aux block (ARAM $2B00-$3BFF) so the full 699-byte
; Letterbomb v1.21 port fits without overflowing the 582-byte OW $05 slot.
;=====================================================================================

LostWoodsThemeAux:
!ARAMAux = owaux_aram(LostWoodsThemeAux)-LostWoodsThemeAux

LostWoodsThemeAux_Channel4:
%SetChannelVolume($B4)
%SetInstrument($11) ; TRUMPET
%SetPan($09)
%SetDurationN($24, $4B)
%CallSubroutine(.sub401+!ARAMAux, 1)
%CallSubroutine(.sub402+!ARAMAux, 3)
%CallSubroutine(.sub403+!ARAMAux, 1)
%CallSubroutine(.sub401+!ARAMAux, 1)
%CallSubroutine(.sub402+!ARAMAux, 3)
%CallSubroutine(.sub403+!ARAMAux, 1)
%SetChannelVolume($AA)
%SetDurationN($24, $6B)
%SetPan($0D)
%SetInstrument($09) ; STRINGS A
%CallSubroutine(.sub404+!ARAMAux, 1)
db B4, $48, E4, Tie, Tie, $24
%CallSubroutine(.sub404+!ARAMAux, 1)
db D5, $48, E5, Tie, Tie, $24
%CallSubroutine(.sub404+!ARAMAux, 1)
db B4, $48, E4, Tie, Tie, $24, D4, C4, F4, E4, G4, F4, A4, G4, B4, A4, C5, B4, D5, C5, $12, E5, F5, Tie, D5, $48, E5, Tie, Tie, Tie
%CallSubroutine(.subA01+!ARAMAux, 4)
db $00 ; END

.sub401
db F3, C4, C4, C4
db $00 ; END

.sub402
db F3, A3, A3, A3
db $00 ; END

.sub403
db E3, G3, G3, G3, E3, G3, G3, C3, F3, C4, G3, G3, E3, G3, G3, C3
db $00 ; END

.sub404
db D4, E4, F4, Tie, G4, A4, B4, Tie, C5
db $00 ; END

.subA01
db Rest
db $00 ; END

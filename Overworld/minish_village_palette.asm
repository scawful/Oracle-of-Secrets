; =============================================================================
; Minish Village (Lake) Dedicated Overworld Palette ($95 only; group $1E)
; Uses 100% unused palette slots: ow_aux[18], ow_aux[19], ow_animated[11].
; Zero impact on any other map $00-$BF (verified 0 px diff).
; =============================================================================
pushpc

org $1BEB60 ; ow_aux[18] (42 bytes: Pal 2 wood/clearing, Pal 3 clovers/white, Pal 4 pink blossoms)
    dw $0887, $112F, $1DD5, $2A79, $3B3B, $26F2, $53BE
    dw $0D23, $11E5, $1AC9, $2370, $33D8, $6FBB, $7FFF
    dw $0D23, $11E5, $1AC9, $34B3, $5DBD, $6EBF, $4BFF
assert pc() == $1BEB8A

org $1BEB8A ; ow_aux[19] (42 bytes: Pal 5 cobalt lake/pilings, Pal 6 clover-over-water, Pal 7 clover-over-meadow)
    dw $0865, $112F, $1DD5, $38A3, $4CE5, $72AB, $7FFB
    dw $0D23, $11E5, $1AC9, $2370, $33D8, $4CE5, $38A3
    dw $0D23, $11E5, $1AC9, $2370, $33D8, $26F2, $1DD5
assert pc() == $1BEBB4

org $1BE69E ; ow_animated[11] (14 bytes: Pal 7 pink & yellow-spotted Giant Mushroom House)
    dw $1C69, $3CD4, $557C, $665F, $3BBF, $6B3B, $7FDF
assert pc() == $1BE6AC

pullpc

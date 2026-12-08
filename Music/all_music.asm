incsrc "Core/music_macros.asm"

; Chain layout, loader patch and address functions. Must come first: the
; songs below overwrite bytes of the copied overworld chain.
incsrc "Music/song_banks.asm"

; ---------------------------------------------------------
; Overworld main block (ROM owrom($1A9EF9)+, ARAM $D000+)

incsrc "Music/lost_woods_v2.asm"
print  "End of Music/lost_woods_v2.asm    ", pc

; ---------------------------------------------------------
; Overworld auxiliary block (ARAM $2B00+): new songs after the old data.

org $20E43E : assert pc() == owrom($1AD333)
incsrc "Music/frozen_hyrule.asm"
print  "End of Music/frozen_hyrule.asm    ", pc

incsrc "Music/deku_theme.asm"
print  "End of Music/deku_theme.asm       ", pc

incsrc "Music/great_sea.asm"
print  "End of Music/great_sea.asm        ", pc

incsrc "Music/lost_woods_v2_aux.asm"
print  "End of Music/lost_woods_v2_aux.asm", pc

OWSongChainEnd:
  dw $0000, $0800
assert owaux_aram(OWSongChainEnd) <= !SongAuxAramOWLimit, "OW aux block overruns sample-pointer ARAM"
assert pc() <= $20F000, "OW chain overruns $20F000 (ZS lost woods data)"
assert pc() <= $20EE00, "OW aux songs overrun the NMI area-song remap"
assert pc() <= LoadIntroSongBankExpanded, "OW aux songs overrun cold-loader reservation"

org $20DDB2 : assert pc() == owrom($1ACCA7)
  dw OWSongChainEnd-owrom($1ACCAB)

org $20B022 : assert pc() == owrom($1A9F17)
  dw owaux_aram(GreatSea) ; OW $10

org $20B024 : assert pc() == owrom($1A9EF9+$20)
   dw owaux_aram(FrozenHyruleTheme) ; OW $11

org $20B026 : assert pc() == owrom($1A9EF9+$22)
  dw owaux_aram(GreatDekuTreeTheme) ; OW $12

; ---------------------------------------------------------
; Overworld extension chain (Bank $6C $6C8C90..$6C8FFF, uploaded by
; LoadOverworldSongsExpanded): Tarm Ruins (OW $13) + Lynna Village (OW $14).
pushpc
org $6C8C90 ; @manifest-org-bank=$6C
OWExtSongChain:
  dw OWExtMainEnd-OWExtMainData, !OWExtMainAram
OWExtMainData:
  incsrc "Music/tarm_ruins.asm"
OWExtMainEnd:
assert owextmain_aram(OWExtMainEnd) <= !OWExtMainLimit, "OWExtMain overruns ARAM $FFC0"

  dw OWExtAuxEnd-OWExtAuxData, !OWExtAuxAram
OWExtAuxData:
  incsrc "Music/lynna_village.asm"
OWExtAuxEnd:
assert owextaux_aram(OWExtAuxEnd) <= !OWExtAuxLimit, "OWExtAux overruns ARAM $3C00"

  dw $0000, $0800
assert pc() <= $6C9000, "OWExtSongChain overruns Bank $6C gap ($6C8C20..$6C8FFF)"
pullpc

org $20B028 : assert pc() == owrom($1A9EF9+$24)
  dw owextmain_aram(TarmRuins)      ; OW $13

org $20B02A : assert pc() == owrom($1A9EF9+$26)
  dw owextaux_aram(LynnaVillage)    ; OW $14

; OW $15: Mermaid's Cave shares the permanent ARAM copy with UW $06 (uploaded once
; at cold boot by the Tier 2 chain, never overwritten by OW/UW bank loads).
org $20B02C : assert pc() == owrom($1A9EF9+$28)
  dw uwperm_aram(MermaidsCave)      ; OW $15

; ---------------------------------------------------------
; Underworld main block (ROM $1B8004+, ARAM $D000+)

incsrc "Music/color_dungeon_theme.asm"
print  "End of color_dungeon_theme.asm    ", pc

; Song $0D: tail of the song $16 slot (song $17 starts at ARAM $F1D1).
incsrc "Music/dungeon_theme.asm"
assert pc() <= $1B9C0F+$5C6, "Dungeon Theme overruns song $17"
print  "End of Music/dungeon_theme.asm    ", pc

incsrc "Music/song_of_healing.asm"
assert pc() <= $1BA584, "Song of Healing overruns song $1A (ARAM $F580)"
print  "End of Music/song_of_healing.asm  ", pc

; ---------------------------------------------------------
; Underworld auxiliary block (ARAM $2B00+): new songs in the free run
; after the old data, over the old terminator.

org $1BB1D3
incsrc "Music/ww_ganondorf.asm"
incsrc "Music/stone_tower_temple_v2.asm"
print  "End of stone_tower_temple_v2.asm  ", pc
UWSongChainEnd:
  dw $0000, $0800
assert uwaux_aram(UWSongChainEnd) <= !SongAuxAramLimit, "UW aux block overruns ARAM"
assert pc() <= $1BB800, "UW aux songs overrun the bank $1B free run"

org $1BACC3
  dw UWSongChainEnd-$1BACC7

; ---------------------------------------------------------
; Underworld extension chain (boss music): second upload after the UW chain,
; sent by LoadUnderworldSongsExpanded (Music/song_banks.asm). Fixed-size
; blocks; the zero padding is uploaded too.

assert uwaux_aram(UWSongChainEnd) <= !UWExtAuxAram, "UW aux block reaches the UW extension block"
org $208000
UWExtSongChain:
  dw !UWExtAuxSize, !UWExtAuxAram
assert pc() == $208004
incsrc "Music/boss_sky_mother.asm"
print  "End of Music/boss_sky_mother.asm  ", pc
incsrc "Music/boss_spire_gale.asm"
print  "End of Music/boss_spire_gale.asm  ", pc
incsrc "Music/boss_shadow_duel.asm"
print  "End of Music/boss_shadow_duel.asm ", pc
UWExtAuxEnd:
assert pc() <= $208004+!UWExtAuxSize, "UW ext aux songs overrun ARAM $3C00"
padbyte $00 : pad $208004+!UWExtAuxSize
  dw !UWExtMainSize, !UWExtMainAram
assert pc() == $208668
incsrc "Music/boss_final_battle.asm"
print  "End of Music/boss_final_battle.asm", pc
UWExtMainEnd:
assert pc() <= $208668+!UWExtMainSize, "UW ext main songs overrun ARAM $FFC0"
padbyte $00 : pad $208668+!UWExtMainSize
UWExtSongChainEnd:
  dw $0000, $0800
assert pc() <= $208900, "UW extension chain overlaps Mirror Shield lighting"

org $1B8004+$08 : dw uwperm_aram(SubrosiaTheme)            ; UW $05
org $1B8004+$0A : dw uwperm_aram(MermaidsCave)             ; UW $06
org $1B8004+$12 : dw uwextaux_aram(BossSkyMother)         ; UW $0A
org $1B8004+$10 : dw uwextaux_aram(BossSpireGale)         ; UW $09
org $1B8004+$0E : dw uwextmain_aram(BossFinalBattle)      ; UW $08
org $1B8004+$0C : dw uwextaux_aram(BossShadowDuel)        ; UW $07
org $1B8004+$16 : dw uwaux_aram(GanondorfBattle)          ; UW $0C
org $1B8004+$18 : dw uwmain_aram(DungeonTheme)            ; UW $0D
org $1B8004+$1C : dw uwaux_aram(StoneTowerTempleTheme)    ; UW $0F

; ---------------------------------------------------------
; Entrance songs: base table $0F9F00, one byte per entrance ID.
; The songs are authored in yaze; these asserts fail the build if they change.

; D8 Sky (entrance $29, room $90): vanilla dungeon $11 -> Stone Tower $0F.
assert read1($0F9F00+$29) == $0F, "entrance $29 song is no longer Stone Tower $0F"

; Tier 2 SPC700 patch (DSP hardware noise + SFX echo + expanded instruments)
incsrc "Music/spc_tier2_patch.asm"

; Single-voice (Voice 7) Tier 1+2 ambient soundscapes (SFX1.$1A, $1C..$1F)
incsrc "Music/ambient_sfx1.asm"

; Fortress of Secrets (entrance $37, room $00C): Color Dungeon $16 -> Z1
; Dungeon Theme $0D. The planned move to OW $4B will need this byte re-checked.
assert read1($0F9F00+$37) == $0D, "entrance $37 song is no longer Dungeon Theme $0D"

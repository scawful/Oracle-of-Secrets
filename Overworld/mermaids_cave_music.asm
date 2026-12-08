; Mermaid's Cave music for the Eon Abyss underwater areas and Jabu-Jabu.
;
; Underwater areas ($70-$75, $78-$7D; Mermaid_IsUnderwaterArea) author area music
; $19 (Tarm Ruins slot $09), the same slot as the beaches around them, so an edge
; transition never asks for a new song. UnderwaterMusic_ApplyCacheSlot rewrites
; their !OverworldMusicCache slot to $0E (keeps ambience) after the cache fill;
; vanilla never requests $0E outdoors (Minigame is indoor-only).
;
; NMI_GreatSeaSongRemap (Overworld/great_sea_music.asm) JMLs here for $0E and $F2:
;   - $0E outdoors in an underwater area with the OW bank loaded: APUIO0 gets OW $15,
;     which points at the permanent ARAM copy of Mermaid's Cave (Music/all_music.asm).
;   - $F2 (Jabu entrance $9E: keep song, half volume) in a Jabu room: Mermaid's Cave
;     at full volume from whichever bank is loaded (UW $06 / OW $15). Exit keeps it
;     (vanilla sends $F3 when $0132 == $F2); the maw opens onto $75.
; Underwater keeps $0E in $0133/$0130; Jabu stores the song id there, so a later
; $0130 replay indoors restores Mermaid's Cave. D4 Zora Temple plays its authored song.
;
; Lives in the Overworld bank $34 slice (before Overworld_Bank34CodeEnd).

!MermaidsCaveSongId   = $06 ; UW bank id: Mermaid's Cave in permanent ARAM ($0560+)
!MermaidsCaveOWSongId = $15 ; OW bank id for the same permanent ARAM song
!UnderwaterSongAlias  = $0E ; underwater cache slot (UnderwaterMusic_ApplyCacheSlot)
!JabuSongRequest      = $F2 ; Jabu entrance $9E music byte, rooms $0130-$0134/$0140-$0144

; JSL from SpecialOverworld_InitMusicTail after the cache fill. Any M/X; preserves A/X/P.
UnderwaterMusic_ApplyCacheSlot:
{
  PHP : SEP #$20 : REP #$10
  PHA : PHX
  LDX.w #$0070
  .loop
    LDA.l !OverworldMusicCache, X : AND.b #$F0 : ORA.b #!UnderwaterSongAlias
    STA.l !OverworldMusicCache, X
    INX
    CPX.w #$0076 : BNE + : LDX.w #$0078 : +
    CPX.w #$007E : BCC .loop
  PLX : PLA : PLP
  RTL
}

; JML from NMI_GreatSeaSongRemap (JSL'd from $0080F3): A = request ($0E or $F2),
; M=8, X=8, DBR=$00. Ends with the remap's APUIO0/$0133 write and RTL.
UnderwaterMusic_Remap:
{
  PHX : PHA
  LDX.b $1B
  CMP.b #!JabuSongRequest : BEQ .jabu
  CPX.b #$00 : BNE .plain                 ; $0E indoors: plain
  LDX.w $0136 : BNE .plain                ; OW song bank only ($0136 == 0)
  LDX.b $8A
  LDA.l !OverworldMusicCache, X : AND.b #$0F
  CMP.b #!UnderwaterSongAlias : BNE .plain
    LDA.b #!MermaidsCaveOWSongId
    BRA .hit

  .jabu
  CPX.b #$00 : BEQ .plain                 ; $F2 outdoors: plain
  JSL JabuWater_IsJabuRoom : BCC .plain
    PLA                                   ; request the song itself, not $F2
    LDA.b #!MermaidsCaveOWSongId
    LDX.w $0136 : BEQ .send
      LDA.b #!MermaidsCaveSongId
    BRA .send

  .hit
  STA.w $2140
  PLA : STA.w $0133                       ; $0133/$0130 keep alias $0E
  PLX
  RTL

  .plain
  PLA
  .send
  PLX
  STA.w $2140 : STA.w $0133
  RTL
}

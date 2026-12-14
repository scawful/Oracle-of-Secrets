; Song bank layout (2026-11-05): give every custom song its own ID.
;
; Overworld chain: moved from $1A9EF5 to $20B000 so its auxiliary block can
; grow. The old chain is copied byte for byte from the base ROM (read1 reads
; the unpatched input ROM), then the custom songs re-org on top of the copy.
; Underworld chain: stays at $1B8000; its auxiliary block grows into the
; free run $1BB1D3-$1BB7FF (usdasm bank_1B "FREE ROM").
;
; Upload stream = blocks of (size word, ARAM word, data), ended by size $0000.
;   OW main  ROM $1A9EF5 -> ARAM $D000, size $2DAE (data $1A9EF9)
;   OW aux   ROM $1ACCA7 -> ARAM $2B00, size $0688 (data $1ACCAB)
;   UW main  ROM $1B8000 -> ARAM $D000, size $2CBF (data $1B8004)
;   UW aux   ROM $1BACC3 -> ARAM $2B00, size $050C (data $1BACC7)
; Auxiliary blocks may end at ARAM $3938 (the credits aux block uses that).
; OW-only custom aux may grow up to ARAM $3C00 (sample-pointer block).
;
; Song IDs added here (pointer table = ARAM $D000 + 2*(id-1)):
;   OW $10 Great Sea           OW aux (after Frozen Hyrule / Deku)
;   OW $11 Frozen Hyrule       OW aux tail
;   OW $12 Deku theme          OW aux (intro exposition)
;   UW $0C WW Ganondorf       UW aux tail
;   UW $0D Dungeon Theme      UW aux tail
;   UW $0F Stone Tower v2     UW song $16 slot tail
; Pointer offset = 2*(id-1). asar evaluates math left to right here, so
; the offsets are written as literals.
; UW $0E stays vanilla (v1 songs dropped 2026-11-05).
; OW $11 plays outdoors where area music is alias $06 (Overworld/great_sea_music.asm).
; @source usdasm/bank_00.asm:008901 (LoadIntroSongBank), :008913 (LoadOverworldSongs)
;
; Cold boot ($008901): full SamplePointers chain (incl. vanilla OW), then resend
; $FF until SPC posts $BBAA on $2140/$2141 (Engine_Start clears ports once),
; then LoadOverworldSongs ($008913) for the relocated $20B000 OW bank.

;
; Underworld extension chain (2026-11-29, boss music): the UW chain's ROM run
; is full, so LoadUnderworldSongs ($008925) now sends a second upload stream
; right after it, the same way the cold loader does: resend $FF until the SPC
; posts $BBAA, then upload from $208000 (bank $20 zero run before the bunny
; hood code at $20AF20). Both blocks have a fixed size, so the ARAM functions
; below are constants.
;   UW ext aux   ROM $208000 -> ARAM $35A0-$3BFF, size $0660 (data $208004)
;   UW ext main  ROM $208664 -> ARAM $FCC0-$FF1F, size $0260 (data $208668)
; ARAM $35A0-$3BFF: after the UW aux block (ends at ARAM $359B), before
; the sample pointers at $3C00. ARAM $FCC0-$FF1F: after the UW main block,
; before the IPL ROM. The echo buffer is ESA = $D0 - EDL*8, always below $D000.
; @source usdasm/resources/spc.asm:1404 (EDL/ESA)
; Song IDs: UW $0A Sky Mother, UW $09 Spire Gale, UW $08 Final Battle,
; UW $07 Shadow Duel (Music/all_music.asm).

function owrom(a) = a-$1A9EF5+$20B000
function owmain_aram(x) = x-owrom($1A9EF9)+$D000
function owaux_aram(x) = x-owrom($1ACCAB)+$2B00
function owextmain_aram(x) = x-OWExtMainData+$FDB0
function owextaux_aram(x) = x-OWExtAuxData+$3AFA
function uwperm_aram(x) = x-UWPermSongData+$0560
function uwmain_aram(x) = x-$1B8004+$D000
function uwaux_aram(x) = x-$1BACC7+$2B00
function uwextaux_aram(x) = x-$208004+$35A0
function uwextmain_aram(x) = x-$208668+$FCC0

!SongAuxAramLimit = $3938
!SongAuxAramOWLimit = $3AFA
!OWExtMainAram = $FDB0
!OWExtMainLimit = $FFC0
!OWExtAuxAram = $3AFA
!OWExtAuxLimit = $3C00
!UWPermAram = $0560
!UWPermLimit = $0800
!UWExtAuxAram = $35A0
!UWExtAuxSize = $0660
!UWExtMainAram = $FCC0
!UWExtMainSize = $0260

SamplePointers = $198000

pushpc

assert read4($008901) == $008500A9, "LoadIntroSongBank header moved"
assert read4($008905) == $018580A9, "LoadIntroSongBank header moved"
assert read4($008909) == $028519A9, "LoadIntroSongBank header moved"
assert read4($00890D) == $88882078, "LoadIntroSongBank header moved"
assert read2($008911) == $6058, "LoadIntroSongBank header moved"

org $008901
  JSL LoadIntroSongBankExpanded
  RTS
  NOP #13
assert pc() == $008913, "Cold intro hook must end immediately before LoadOverworldSongs"

; LoadOverworldSongs ($008913..$00891C): hook to upload OWSongChain + OWExtSongChain
assert read1($008913) == $A9 && read1($008914) == $F5, "LoadOverworldSongs moved"
assert read1($008918) == $9E && read1($00891C) == $1A, "LoadOverworldSongs moved"
org $008913
  JML LoadOverworldSongsExpanded
  NOP #6
assert pc() == $00891D, "LoadOverworldSongs hook must end at PrepareAPUTransfer"

; Old chain, header through last aux byte. The old terminator is rewritten
; after the new aux songs (Music/all_music.asm).
assert read2($1A9EF5) == $2DAE && read2($1A9EF7) == $D000, "OW main header moved"
assert read2($1ACCA7) == $0688 && read2($1ACCA9) == $2B00, "OW aux header moved"
assert read2($1AD333) == $0000, "OW chain terminator moved"
org $20B000
OWSongChain:
for i = 0..$343E
  db read1($1A9EF5+!i)
endfor
assert pc() == owrom($1AD333)

assert read2($1BACC3) == $050C && read2($1BACC5) == $2B00, "UW aux header moved"
assert read2($1BB1D3) == $0000, "UW chain terminator moved"

org $20EF80
LoadIntroSongBankExpanded:
{
  ; M=8, DB=$00, DP=$00 — entered by JSL from $008901, exits RTL.
  LDA.b #SamplePointers>>0 : STA.b $00
  LDA.b #SamplePointers>>8 : STA.b $01
  LDA.b #SamplePointers>>16
  JSL $00891D ; apu-rearm: exempt (cold boot: the IPL ROM posts $BBAA itself)

  ; Repeated $FF survives SPC Engine_Start port clear ($F0); stop when Data_Loader
  ; advertises $BBAA (warm SongCommand_FF / LoadSongBank handshake), then $008913.
.restart_wait
  REP #$20
  LDA.w $2140
  CMP.w #$BBAA
  BEQ .restart_ready
  SEP #$20
  LDA.b #$FF : STA.w $2140
  BRA .restart_wait
.restart_ready
  SEP #$20

  JSL $008913
  JSL LoadTier2SpcPatch_Long
  RTL
}

; LoadUnderworldSongs: LDA #$00 : STA $00 : LDA #$80 : STA $01 : LDA #$1B : BRA PrepareAPUTransfer
assert read4($008925) == $008500A9, "LoadUnderworldSongs moved"
assert read4($008929) == $018580A9, "LoadUnderworldSongs moved"
assert read4($00892D) == $EC801BA9, "LoadUnderworldSongs moved"
LoadUnderworldSongsExpanded:
{
  ; JML from $008925. Caller: Underworld_LoadSongBankIfNeeded ($029C02, JSL)
  ; with NMI/IRQ off and $FF already on $2140. M=8; exits RTL.
  ; The caller's single $FF is ignored when the SPC's last command ($08) is
  ; already $FF, so re-arm before each transfer (ApuRearmLoader_Long).
  JSL ApuRearmLoader_Long
  LDA.b #$1B8000>>0 : STA.b $00
  LDA.b #$1B8000>>8 : STA.b $01
  LDA.b #$1B8000>>16
  JSL $00891D ; vanilla UW chain

  JSL ApuRearmLoader_Long
  LDA.b #UWExtSongChain>>0 : STA.b $00
  LDA.b #UWExtSongChain>>8 : STA.b $01
  LDA.b #UWExtSongChain>>16
  JSL $00891D ; boss-song extension blocks
  RTL
}
assert pc() <= $20F000, "Cold intro loader overruns $20F000"

org $008925
  JML LoadUnderworldSongsExpanded
  NOP #8
assert pc() == $008931, "LoadUnderworldSongs hook must end at LoadCreditsSongs"

; Credits entry (Module19_02_LoadMusicAndScreen, after the Sanctum $0000 finale)
; writes one $FF to $2140 and calls LoadCreditsSongs, which falls into $00891D.
; If the SPC's last command is already $FF it never posts $BBAA and the game
; spins at $008891 (the hang Sprites/Bosses/ganondorf.asm guards against).
; Replace that single write with the shared re-arm; NMI is already off here.
; Found by Astra review QUEUE 516 (astra-queue516-20261213T231217Z/REPORT.md).
pushpc
assert read4($02A03D) == $408DFFA9 && read1($02A041) == $21, "Credits transfer command moved"
assert read4($02A042) == $00893122, "LoadCreditsSongs call moved"
org $02A03D
  JSL ApuRearmLoader_Long ; replaces LDA.b #$FF : STA.w $2140
  NOP
assert pc() == $02A042
pullpc

; Overworld extension loader + ApuRearmLoader_Long (Bank $6C $6C8C30..$6C8C8F;
; OWExtSongChain follows at $6C8C90, Music/all_music.asm)
org $6C8C30 ; @manifest-org-bank=$6C
LoadOverworldSongsExpanded:
{
  ; JML from $008913. Uploads relocated OWSongChain ($20B000), then warm-uploads
  ; OWExtSongChain (Tarm Ruins OW $13 in $FDB0+, Lynna Village OW $14 in $3B00+).
  ; Callers (Overworld_LoadMusicIfNeeded, credits exit) write one $FF to
  ; $2140 and jump here. That $FF is ignored when the SPC's last command ($08)
  ; is already $FF, and LoadSongBank then spins at $008891 forever (suspected
  ; cause of the cave-mouth freeze, 2026-12-12). Re-arm before the first
  ; transfer as well.
  JSL ApuRearmLoader_Long
  LDA.b #OWSongChain>>0 : STA.b $00
  LDA.b #OWSongChain>>8 : STA.b $01
  LDA.b #OWSongChain>>16
  JSL $00891D

  JSL ApuRearmLoader_Long
  LDA.b #OWExtSongChain>>0 : STA.b $00
  LDA.b #OWExtSongChain>>8 : STA.b $01
  LDA.b #OWExtSongChain>>16
  JSL $00891D
  RTL
}

; Put the SPC engine's Data_Loader in its $BBAA wait before a warm
; LoadSongBank ($00891D) transfer. Every warm JSL $00891D in Music/ calls this
; first (Tests/test_tier2_spc_audio.py checks it).
;
; The engine's Data_Loader (SongCommand_FF) returns to the main loop; it does
; not restart at $0800. Synchronize only acts when port 0 differs from the last
; command in $08, so a repeated $FF is ignored. Present $00 (a no-op command)
; for ~20 ms, then $FF, and wait for the loader's $BBAA. Retry the pair if the
; engine missed it. If Data_Loader is already waiting, it ignores $00 and $FF
; (it only reacts to $CC) and the $BBAA check passes at once.
; @source usdasm/resources/spc.asm:189 (Synchronize), :2209 (Data_Loader)
;
; Entry: any M/X, any DBR (long addressing). Exit: P restored; A and X
; clobbered; $00-$02 untouched. Exits RTL.
ApuRearmLoader_Long:
{
  PHP
  SEP #$20
  REP #$10
.restart
  LDA.b #$00 : STA.l $002140
  LDX.w #$2000
.hold_zero
  DEX : BNE .hold_zero
  LDA.b #$FF : STA.l $002140
  LDX.w #$0000
.restart_wait
  LDA.l $002140 : CMP.b #$AA : BNE .not_ready
  LDA.l $002141 : CMP.b #$BB : BEQ .restart_ready
.not_ready
  DEX : BNE .restart_wait
  BRA .restart
.restart_ready
  PLP
  RTL
}
assert pc() <= $6C8C90, "Song loaders overrun OWExtSongChain at $6C8C90"

pullpc

; =============================================================================
; Tier 2 SPC700 / N-SPC Engine Patch (ARAM $040F+, $3DAE+, $3EE1+)
; =============================================================================
; Extends the vanilla ALTTP N-SPC driver with zero changes to song banks or
; BRR samples, using verified free ARAM:
;   - $040F..$056F: Tier 2/3 SPC700 routines + 8-preset FIR filter table
;                   (Tier2_ChangeSfxInstrument, Tier2_SfxEchoGuard,
;                    Tier2_ResumeCleanup, Tier2_AllocUpperVoice,
;                    Tier3_SongCommandExt, Tier3_WriteSfx1Vol,
;                    Tier3_EchoFilterPresets)
;   - $3DAE..$3DC5: 4 BGM hardware-noise instruments ($1D..$20, 24 B)
;   - $3EE1..$3F1F: 7 SFX hardware-noise & echo instruments ($19..$1F, 63 B)
;
; Engine hooks patched in Block 0 ($19FBCA -> ARAM $0800..$179D):
;   - ROM $19FE41 (ARAM $0A73): Song_Commands -> jmp Tier3_SongCommandExt ($F4-$FD)
;   - ROM $1A81E0 (ARAM $0E12): EchoFilterParameters -> Tier3_EchoFilterPresets (8 presets)
;   - ROM $1A8661 (ARAM $1293): SFX2/3 voice alloc -> jmp Tier2_AllocUpperVoice (V4..V7 cap)
;   - ROM $1A89CA (ARAM $15FC): call $12C3 -> call Tier2_SfxEchoGuard
;   - ROM $1A897E (ARAM $15B0): call $0C66 -> call Tier2_ResumeCleanup
;   - ROM $1A8A1B/$2D/$37     : SFX1 volume WriteToDSP -> call Tier3_WriteSfx1Vol (auto-duck)
;   - ROM $1A8B18 (ARAM $174A): SFXControl.change_instrument -> jmp Tier2_ChangeSfxInstrument
;   - ROM $1A86F1 (ARAM $1323): InitSFX1 1-voice claim -> call Tier2_Sfx1ClaimV7 (F5)
;
; VxSRCN flag convention for SFX instruments ($3E00, 9 bytes each):
;   - Bit 7 ($80): Hardware DSP Noise (FLG.NCK = SRCN & $1F, NON |= voice_bit)
;   - Bit 6 ($40): Allow Echo/Reverb on this SFX voice (EON |= voice_bit)
;   - Bits 5..0  : Normal BRR sample index ($00..$3F) when Bit 7 == 0
; All vanilla SFX instruments ($00..$18) have SRCN < $20 (bits 7 & 6 clear),
; so vanilla SFX behavior is 100% preserved.
; =============================================================================

pushpc

; -----------------------------------------------------------------------------
; 1. Verify & patch 3-byte hooks inside Block 0 ($19FBCA -> ARAM $0800..$179D)
; -----------------------------------------------------------------------------
assert read1($19FE41) == $68 && read1($19FE42) == $F0,   "SPC Song_Commands $F0 check moved"
assert read1($1A81DF) == $F5 && read2($1A81E0) == $118D, "SPC EchoFilterParameters load moved"
assert read1($1A8661) == $60 && read2($1A8662) == $1ACD, "SPC SFX2/3 voice allocator moved"
assert read1($1A89CA) == $3F && read2($1A89CB) == $12C3, "SPC SFXControl echo call moved"
assert read1($1A897E) == $3F && read2($1A897F) == $0C66, "SPC ResumeMusic E0 call moved"
assert read1($1A8A1B) == $3F && read2($1A8A1C) == $09F7, "SPC SFX1 volL WriteToDSP moved"
assert read1($1A8A2D) == $3F && read2($1A8A2E) == $09F7, "SPC SFX1 volR1 WriteToDSP moved"
assert read1($1A8A37) == $3F && read2($1A8A38) == $09F7, "SPC SFX1 volR2 WriteToDSP moved"
assert read1($1A8B18) == $CD && read1($1A8B19) == $00,   "SPC SFXControl.change_instrument moved"
assert read1($1A86F1) == $C5 && read2($1A86F2) == $03CF, "SPC InitSFX1 1-voice $03CF claim moved"

; -----------------------------------------------------------------------------
; 2. Cold-boot warm uploader + SPC upload chain in Bank $6C ($6C8400..$6C86FF)
;    Verified empty gap $6C831E..$6C8700 (Weather_UpdateBiomeAmbiance at $6C8700).
; -----------------------------------------------------------------------------
org $6C8400 ; @manifest-org-bank=$6C

LoadTier2SpcPatch_Long:
{
  ; Called via JSL from LoadIntroSongBankExpanded after LoadOverworldSongs.
  ; M=8, DB=$00, DP=$00. Uses the same $00 -> $FF -> $BBAA warm handshake
  ; as LoadUnderworldSongsExpanded (Music/song_banks.asm).
  PHP
  SEP #$20
  REP #$10
.restart
  STZ.w $2140
  LDX.w #$2000
.hold_zero
  DEX : BNE .hold_zero
  LDA.b #$FF : STA.w $2140
  LDX.w #$0000
.restart_wait
  LDA.w $2140 : CMP.b #$AA : BNE .not_ready
  LDA.w $2141 : CMP.b #$BB : BEQ .restart_ready
.not_ready
  DEX : BNE .restart_wait
  BRA .restart
.restart_ready
  PLP

  LDA.b #Tier2SpcPatchChain>>0 : STA.b $00
  LDA.b #Tier2SpcPatchChain>>8 : STA.b $01
  LDA.b #Tier2SpcPatchChain>>16
  JSL $00891D
  RTL
}

; Edge-triggered live Tier 3 FIR reverb for Zora diving (!ZoraDiving = $7E0AAB).
; Uses $7E0133 (last port-0 command) as zero-WRAM state:
;   diving (!ZoraDiving != 0) & $0133 != $F9 -> queue $F9 (Muffled Underwater)
;   surface (!ZoraDiving == 0) & $0133 == $F9 -> queue $F6 (Warm Low-pass)
; Entry/exit: M=8, X/Y/DBR preserved.
Tier3_SyncZoraDiveReverb_Long:
{
  LDA.l $7E012C : BNE .done
  LDA.l $7E0AAB : BEQ .surface
    LDA.l $7E0133 : CMP.b #$F9 : BEQ .done
    LDA.b #$F9 : STA.l $7E012C
    RTL
.surface
  LDA.l $7E0133 : CMP.b #$F9 : BNE .done
    LDA.b #$F6 : STA.l $7E012C
.done
  RTL
}
assert pc() <= $6C8700, "LoadTier2SpcPatch_Long overruns Weather_UpdateBiomeAmbiance at $6C8700"

; Upload chain placed in verified Bank $6C gap $6CF408..$6CF7FF (1,016 B free)
org $6CF408 ; @manifest-org-bank=$6C
Tier2SpcPatchChain:
  ; --- Block A: ARAM $040F..$049B (Tier2_SfxEchoMask + SPC700 routines) ---
  dw Tier2SpcCodeEnd-Tier2SpcCodeStart, $040F
Tier2SpcCodeStart:
  arch spc700
  base $040F

Tier2_SfxEchoMask:
  db $00

Tier2_ChangeSfxInstrument:
  ; 1. Read SFX instrument ID from ($2C+1)
  mov.b X, #$00
  incw.b $2C
  mov.b A, ($2C+X)

  ; 2. 16-bit table lookup: ($14/$15) = $3E00 + ID * 9 (unlocks 56 SFX slots)
  mov.b Y, #$09
  mul YA
  movw.b $14, YA
  clrc
  adc.b $15, #$3E

  ; 3. Write 8 DSP voice registers ($x0..$x7)
  mov.w X, $03C2
  mov.b Y, #$00
.write_loop:
  mov.b A, ($14)+Y
  cmp.b Y, #$04
  bne .write_dsp

  ; Offset +4: VxSRCN (bit 7 = DSP noise, bit 6 = SFX echo)
  mov.b $10, A
  asl A
  bpl .no_sfx_echo
  mov.w A, $03C1
  tset.w Tier2_SfxEchoMask, A
  tset.w $004A, A
  bra .check_noise
.no_sfx_echo:
  mov.w A, $03C1
  tclr.w Tier2_SfxEchoMask, A

.check_noise:
  mov.b A, $10
  bpl .normal_sample
  ; Hardware DSP noise: NCK = SRCN & $1F -> FLG ($48), NON ($49) |= voice_bit
  and.b A, #$1F
  and.b $48, #$20
  tset.w $0048, A
  mov.w A, $03C1
  tset.w $0049, A
  mov.b A, #$00
  bra .write_dsp

.normal_sample:
  mov.w A, $03C1
  tclr.w $0049, A
  mov.b A, $10
  and.b A, #$3F

.write_dsp:
  mov.b $F2, X
  mov.b $F3, A
  inc X
  inc Y
  cmp.b Y, #$08
  bne .write_loop

  ; 4. Offset +8: pitch multiplier -> $0221+voice*2, $0220+voice*2 = 0
  mov.b A, ($14)+Y
  mov.w Y, $03C0
  mov.w $0221+Y, A
  mov.b A, #$00
  mov.w $0220+Y, A
  jmp $1617 ; SFXControl.next_byte

Tier2_SfxEchoGuard:
  ; Keep EON enabled if this voice is marked in Tier2_SfxEchoMask
  mov.w A, $03C1
  and.w A, Tier2_SfxEchoMask
  bne .keep_echo
  jmp $12C3 ; vanilla SFX3_HandleEcho_disabled
.keep_echo:
  ret

Tier2_ResumeCleanup:
  ; Clear Tier 2 SFX echo state before restoring BGM voice instrument & EON
  push A
  mov.w A, $03C1
  and.w A, Tier2_SfxEchoMask
  beq .not_sfx_echo
  ; $03C1 is a single voice bit, so A already equals $03C1 here.
  tclr.w Tier2_SfxEchoMask, A
  tclr.w $004A, A
.not_sfx_echo:
  pop A
  jmp $0C66 ; vanilla TrackCommand_E0_ChangeInstrument

Tier2_AllocUpperVoice:
  ; Cap SFX2/SFX3 voice-stealing to Voices 4..7 ($10..$80) so BGM core
  ; Voices 0..3 (melody/bass/chords) are never interrupted during combat.
  mov.b A, #$80
  mov.w $03C1, A
  mov.b Y, #$0E
.scan_loop:
  mov.w A, $03C1
  and.b A, $1A
  beq .found
  cmp.b Y, #$08
  beq .recycle_v4
  dec Y
  dec Y
  lsr.w $03C1
  bra .scan_loop
.recycle_v4:
  ; All 4 SFX voices (V4..V7) busy -> recycle Voice 4 ($10) cleanly
  mov.b A, #$10
  tclr.w $03CB, A
  tclr.w $03CD, A
  tclr.w Tier2_SfxEchoMask, A
.found:
  jmp $12A8 ; SFX3_HandleEcho.enabled

Tier3_AmbientDuck:
  db $00

Tier3_SongCommandExt:
  ; Live port-0 ($2140) command extension:
  ;   $F0       : vanilla SongCommand_F0_Mute
  ;   $F4..$FB  : load FIR echo filter preset 0..7 live without stopping song
  ;   $FC / $FD : explicit ambient SFX1 50% duck on / off
  cmp.b A, #$F0
  beq .do_mute
  cmp.b A, #$F4
  bcc .do_new_jam
  cmp.b A, #$FC
  bcc .set_fir_preset
  beq .duck_on ; Z is still from cmp #$FC
  cmp.b A, #$FD
  beq .duck_off
.do_new_jam:
  jmp $0A9D ; vanilla Song_NewJam
.do_mute:
  jmp $0A81 ; vanilla SongCommand_F0_Mute
.duck_on:
  mov.b A, #$01
  mov.w Tier3_AmbientDuck, A
  jmp $0B00 ; HandleInput_Song_no_new_song
.duck_off:
  mov.b A, #$00
  mov.w Tier3_AmbientDuck, A
  jmp $0B00
.set_fir_preset:
  setc
  sbc.b A, #$F4 ; A = 0..7
  mov.b Y, #$08
  mul YA
  mov X, A
  mov.b Y, #$0F ; DSP FIR0 ($0F, $1F, ..., $7F)
.fir_loop:
  mov.w A, Tier3_EchoFilterPresets+X
  mov.b $F2, Y
  mov.b $F3, A
  inc X
  mov A, Y
  clrc
  adc.b A, #$10
  mov Y, A
  bpl .fir_loop
  jmp $0B00 ; HandleInput_Song_no_new_song

Tier3_WriteSfx1Vol:
  ; Softly halve SFX1 volume when menu/dialogue half-volume ($03E1 != 0)
  ; or explicit $FC duck (Tier3_AmbientDuck != 0) is active. Preserves X & Y.
  ; POP A leaves the flags alone, so BEQ still tests the OR result.
  push A
  mov.w A, $03E1
  or.w A, Tier3_AmbientDuck
  pop A
  beq .full_vol
  lsr A
.full_vol:
  jmp $09F7 ; WriteToDSP

Tier2_Sfx1ClaimV7:
  ; Called from InitSFX1's 1-voice path (ARAM $1323) with A = $80.
  ; Vanilla claims Voice 7 for SFX1 without clearing an SFX2/SFX3 already
  ; playing there (the 2-voice path does clear them, ARAM $135C..$1369).
  ; Two handlers then share Voice 7. When the SFX2 sound ends, ResumeMusic
  ; zeroes the SFX1 ID; the next SFX2 sound (e.g. low-HP beep SFX2.$2B)
  ; takes Voice 7 again, and the ambient loop's $FF restart reads
  ; SFX1_Pointers[$2B] = $0016 (zero page). The SPC700 then loops in
  ; SFXControl forever and stops answering port 0 (blocker F5, 2026-12-14).
  ; All Oracle ambient loops are 1-voice, so release Voice 7 the same way.
  mov.w $03CF, A
  tclr.w $03CB, A
  tclr.w $03CD, A
  ret

Tier3_EchoFilterPresets:
  ; 8 FIR echo filter presets ($00..$07), 8 bytes each (sum(|c|) <= 127):
  ; $00..$03: vanilla ALTTP presets (byte-for-byte preserved)
  db $7F, $00, $00, $00, $00, $00, $00, $00 ; $00 Flat
  db $58, $BF, $DB, $F0, $FE, $07, $0C, $0C ; $01 High-pass
  db $0C, $21, $2B, $2B, $13, $FE, $F3, $F9 ; $02 Warm low-pass
  db $34, $33, $00, $D9, $E5, $01, $FC, $EB ; $03 Band-pass
  ; $04..$07: Oracle Tier 3 custom reverb presets
  db $06, $0E, $18, $1C, $18, $0E, $06, $02 ; $04 Deep Cavern (sum=118)
  db $0C, $10, $12, $12, $10, $0E, $0A, $06 ; $05 Muffled Underwater (sum=110)
  db $48, $EC, $F6, $04, $06, $04, $FE, $FE ; $06 Shimmering Sky (sum|c|=120)
  db $18, $1C, $18, $10, $08, $04, $00, $FC ; $07 Wide Storm / Hall (sum|c|=108)

  base off
  arch 65816
Tier2SpcCodeEnd:
assert $040F+(Tier2SpcCodeEnd-Tier2SpcCodeStart) <= !UWPermAram, "Tier 2 SPC code overruns permanent UW song ARAM"

  ; --- Block B: ARAM $3EE1..$3F1F (SFX instruments $19..$1F, 9 bytes each) ---
  ; Format: VOLL, VOLR, PITCHL, PITCHH, SRCN(bit7=noise, bit6=echo), ADSR1, ADSR2, GAIN, MULT
  dw Tier2SfxInstEnd-Tier2SfxInstStart, $3EE1
Tier2SfxInstStart:
  ; $19: Ocean Surf (filtered rain/wind BRR $01 + Echo $40 -> $41, smooth wave pitch slides!)
  db $08, $08, $00, $10, $41, $86, $E0, $B8, $02
  ; $1A: Alpine Wind (filtered rain/wind BRR $01 + Echo $40 -> $41, airy breeze pitch slides!)
  db $08, $08, $00, $10, $41, $87, $E0, $B8, $02
  ; $1B: Deep Rumble / Thunder (DSP Noise NCK $07 + Echo $40 -> $C7)
  db $10, $10, $00, $10, $C7, $8A, $6C, $B8, $01
  ; $1C: Crisp Rain / Waterfall (DSP Noise NCK $16 + Echo $40 -> $D6)
  db $0C, $0C, $00, $10, $D6, $8E, $E0, $B8, $01
  ; $1D: Echoing Water Drip (splash.brr $04 + Echo $40 -> $44)
  db $0A, $0A, $00, $10, $44, $FE, $6A, $7F, $03
  ; $1E: Echoing Cavern Hum (ocarina.brr $0D + Echo $40 -> $4D)
  db $08, $08, $00, $10, $4D, $87, $E0, $B8, $03
  ; $1F: Soft Night Crickets (tweet.brr $08 + Echo $40 -> $48)
  db $0A, $0A, $00, $10, $48, $FA, $6A, $70, $03
Tier2SfxInstEnd:

  ; --- Block C: ARAM $3DAE..$3DC5 (BGM noise instruments $1D..$20, 6 bytes each) ---
  ; Format: SRCN(bit7=noise|NCK), ADSR1, ADSR2, GAIN, PITCH_HI, PITCH_LO
  dw Tier2BgmInstEnd-Tier2BgmInstStart, $3DAE
Tier2BgmInstStart:
  ; $1D: Crisp Hi-Hat / Shaker (NCK $1A)
  db $9A, $FF, $12, $B8, $04, $00
  ; $1E: Airy Wind / Surf Pad (NCK $0E)
  db $8E, $86, $E0, $B8, $04, $00
  ; $1F: Noise Snare / Clap (NCK $14)
  db $94, $FF, $6C, $B8, $04, $00
  ; $20: Deep Thunder / Timpani Rumble (NCK $06)
  db $86, $8B, $68, $B8, $04, $00
Tier2BgmInstEnd:

  ; --- Block D: Permanent ARAM $0560..$07FF (Mermaid's Cave UW $06 + Subrosia UW $05) ---
  dw UWPermSongEnd-UWPermSongData, !UWPermAram
UWPermSongData:
  incsrc "Music/mermaids_cave.asm"
  incsrc "Music/subrosia.asm"
UWPermSongEnd:
assert uwperm_aram(UWPermSongEnd) <= !UWPermLimit, "UWPermSongData overruns ARAM $0800"

  ; End of warm upload chain
  dw $0000, $0800

assert pc() <= $6CF800, "Tier2SpcPatchChain overruns Bank $6C gap ($6CF410..$6CF7FF)"

; -----------------------------------------------------------------------------
; 3. Patch the Block 0 ($19FBCA) engine hooks
; -----------------------------------------------------------------------------
org $19FE41
  db $5F : dw Tier3_SongCommandExt
  db $00, $00, $00 ; 3x SPC NOP padding over old cmp/beq/bra (6 bytes total)

org $1A81E0
  dw Tier3_EchoFilterPresets

org $1A8661
  db $5F : dw Tier2_AllocUpperVoice

org $1A89CA
  db $3F : dw Tier2_SfxEchoGuard

org $1A897E
  db $3F : dw Tier2_ResumeCleanup

org $1A8A1B
  db $3F : dw Tier3_WriteSfx1Vol
org $1A8A2D
  db $3F : dw Tier3_WriteSfx1Vol
org $1A8A37
  db $3F : dw Tier3_WriteSfx1Vol

org $1A8B18
  db $5F : dw Tier2_ChangeSfxInstrument
org $1A86F1
  db $3F : dw Tier2_Sfx1ClaimV7

pullpc

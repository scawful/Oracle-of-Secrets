; =============================================================================
; Tier 2 SPC700 / N-SPC Engine Patch (ARAM $040F+, $3DAE+, $3EE1+)
; =============================================================================
; Extends the vanilla ALTTP N-SPC driver with zero changes to song banks or
; BRR samples, using verified free ARAM:
;   - $040F      : Tier2_SfxEchoMask (bitmask of voices with SFX echo enabled)
;   - $0410..$049B: Tier2_ChangeSfxInstrument, Tier2_SfxEchoGuard,
;                   Tier2_ResumeCleanup (140 B in $040F..$07FF free ARAM)
;   - $3DAE..$3DC5: 4 BGM hardware-noise instruments ($1D..$20, 24 B)
;   - $3EE1..$3F1F: 7 SFX hardware-noise & echo instruments ($19..$1F, 63 B)
;
; Engine hooks patched in Block 0 ($19FBCA -> ARAM $0800..$179D):
;   - ROM $1A8661 (ARAM $1293): SFX2/3 voice alloc -> jmp Tier2_AllocUpperVoice (V4..V7 cap)
;   - ROM $1A89CA (ARAM $15FC): call $12C3 -> call Tier2_SfxEchoGuard
;   - ROM $1A897E (ARAM $15B0): call $0C66 -> call Tier2_ResumeCleanup
;   - ROM $1A8B18 (ARAM $174A): SFXControl.change_instrument -> jmp Tier2_ChangeSfxInstrument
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
assert read1($1A8661) == $60 && read2($1A8662) == $1ACD, "SPC SFX2/3 voice allocator moved"
assert read1($1A89CA) == $3F && read2($1A89CB) == $12C3, "SPC SFXControl echo call moved"
assert read1($1A897E) == $3F && read2($1A897F) == $0C66, "SPC ResumeMusic E0 call moved"
assert read1($1A8B18) == $CD && read1($1A8B19) == $00,   "SPC SFXControl.change_instrument moved"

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
  mov.w A, $03C1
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

  base off
  arch 65816
Tier2SpcCodeEnd:

  ; --- Block B: ARAM $3EE1..$3F1F (SFX instruments $19..$1F, 9 bytes each) ---
  ; Format: VOLL, VOLR, PITCHL, PITCHH, SRCN(bit7=noise, bit6=echo), ADSR1, ADSR2, GAIN, MULT
  dw Tier2SfxInstEnd-Tier2SfxInstStart, $3EE1
Tier2SfxInstStart:
  ; $19: Ocean Surf (DSP Noise NCK $09 + Echo $40 -> $C9, gentle swell)
  db $70, $70, $00, $10, $C9, $86, $E0, $B8, $01
  ; $1A: Alpine Wind (DSP Noise NCK $0F + Echo $40 -> $CF, airy sustain)
  db $70, $70, $00, $10, $CF, $87, $E0, $B8, $01
  ; $1B: Deep Rumble / Thunder (DSP Noise NCK $06 + Echo $40 -> $C6)
  db $70, $70, $00, $10, $C6, $8A, $6C, $B8, $01
  ; $1C: Crisp Rain / Waterfall (DSP Noise NCK $16 + Echo $40 -> $D6)
  db $70, $70, $00, $10, $D6, $8E, $E0, $B8, $01
  ; $1D: Echoing Water Drip (splash.brr $04 + Echo $40 -> $44)
  db $70, $70, $00, $10, $44, $FE, $6A, $7F, $03
  ; $1E: Echoing Cavern Hum (ocarina.brr $0D + Echo $40 -> $4D)
  db $70, $70, $00, $10, $4D, $87, $E0, $B8, $03
  ; $1F: Soft Night Crickets (tweet.brr $08 + Echo $40 -> $48)
  db $70, $70, $00, $10, $48, $FA, $6A, $70, $03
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

  ; End of warm upload chain
  dw $0000, $0800

assert pc() <= $6C8700, "Tier2SpcPatchChain overruns Weather_UpdateBiomeAmbiance at $6C8700"

; -----------------------------------------------------------------------------
; 3. Patch the 4 engine call/jump sites in Block 0 ($19FBCA)
; -----------------------------------------------------------------------------
org $1A8661
  db $5F : dw Tier2_AllocUpperVoice

org $1A89CA
  db $3F : dw Tier2_SfxEchoGuard

org $1A897E
  db $3F : dw Tier2_ResumeCleanup

org $1A8B18
  db $5F : dw Tier2_ChangeSfxInstrument

pullpc

; =============================================================================
; Items/ocarina_songs_engine.asm — Ocarina Audio Cooldown Guard & SongBits Engine
;
; Lives strictly in Bank $6A ($6AA000..$6AAFFF; 0 B in Bank $2B, 0 B in Bank $34).
; High-Bank LoROM rule ($6A >= $40): Bank $6A does NOT mirror low WRAM ($0000-$1FFF).
; All WRAM/SRAM accesses use 24-bit .l or Direct Page .b addressing; DBR is never
; changed to $6A and all routines preserve caller DBR, X, Y, and M/X width unless
; noted explicitly in their contract.
;
; Solves:
;   1. SPC700 InitSFX1 Voice-7 dual-ownership corruption (spc.asm:2447-2486) when
;      SFX1.$19 (Secrets) / SFX1.$1B (Epona) fire while SFX2/SFX3 still hold Voice 7.
;   2. Cross-channel (SFX1/SFX2/SFX3) & multi-ID SFX2 simultaneous melody overlap.
;   3. Hardcoded 128-frame $03F0 shortfall (Songs 1, 2, 4, 6 outlast 128 frames)
;      and permanent BGM $F2 duck leaks on item swap, mask swap, or knockback.
;   4. External $03F0 clears ($09ACB8) wrapping $00 -> $FF or leaking $3A bit 6.
;   5. Monotonic $7EF34C out-of-order song skipping via SongBits ($7EF3B1).
;   6. Canon-grounded Song of Time (Maple) & Song of Secrets (Librarian) grants.
; =============================================================================

pushpc
org $6AA000 ; @manifest-org-bank=$6A
OcarinaEngine_Bank6A_Start:

; Per-song safe cooldown durations in NTSC frames (16.639 ms/frame), calibrated
; from exact Bank $1A SPC700 stream ticks (9.142857 ms/tick) + 6-8 frame release tail:
;   1 Healing : SFX2.$13, 280 ticks = 2.560s (153.85f) -> 160f (2.66s)
;   2 Storms  : SFX2.$2F, 294 ticks = 2.688s (161.55f) -> 168f (2.80s)
;   3 Soaring : SFX2.$3E, 230 ticks = 2.103s (126.38f) -> 134f (2.23s)
;   4 Time    : SFX3.$27, 340 ticks = 3.109s (186.82f) -> 194f (3.23s)
;   5 Secrets : SFX1.$19, 232 ticks = 2.121s (127.48f) -> 136f (2.26s)
;   6 Epona   : SFX1.$1B, 296 ticks = 2.706s (162.64f) -> 170f (2.83s)
Ocarina_CooldownTable:
  db 160, 168, 134, 194, 136, 170

Ocarina_SongMasks:
  db !SongBit_Healing, !SongBit_Storms, !SongBit_Soaring
  db !SongBit_Time, !SongBit_Secrets, !SongBit_Epona

; -----------------------------------------------------------------------------
; Ocarina_SongLearned_Bank6A
; Entry: A = song 1..6 (M=8, any X, any DBR).
; Exit:  C=1 if learned, C=0 if not learned. Preserves A, X, Y, DBR, M/X width.
; -----------------------------------------------------------------------------
Ocarina_SongLearned_Bank6A:
{
  PHP
  REP #$10
  PHX
  SEP #$30
  PHA
  CMP.b #$01 : BCC .no
  CMP.b #$07 : BCS .no

  ; If SongBits bit 7 (!SongBit_Active) is set, SongBits is authoritative.
  LDA.l SongBits : BIT.b #!SongBit_Active : BEQ .legacy
    PLA : PHA
    CMP.b #$06 : BNE .bit_check
      ; Song 6 (Epona): accept either SongBits bit 5 or SideQuestProg2 bit 1.
      LDA.l SideQuestProg2 : AND.b #!SideQuest2_EponaSong : BNE .yes
      LDA.l SongBits : AND.b #!SongBit_Epona : BNE .yes
      BRA .no
    .bit_check
    TAX
    LDA.l SongBits
    AND.l Ocarina_SongMasks-1, X
    BNE .yes
    BRA .no

  .legacy
  PLA : PHA
  CMP.b #$06 : BEQ .legacy_epona
  CMP.l Flute : BCC .yes
  BRA .no

  .legacy_epona
  LDA.l SideQuestProg2 : AND.b #!SideQuest2_EponaSong : BNE .yes

  .no
  PLA
  REP #$10
  PLX
  PLP
  CLC
  RTL

  .yes
  PLA
  REP #$10
  PLX
  PLP
  SEC
  RTL
}

; -----------------------------------------------------------------------------
; Ocarina_GrantSong_Long
; Grants song A (1..6) cleanly via SongBits ($7EF3B1) without skipping unlearned
; songs or downgrading Flute ($7EF34C).
; Entry: A = song 1..6 (M=8, any X, any DBR).
; Exit:  Preserves A, X, Y, DBR, M/X width.
; -----------------------------------------------------------------------------
Ocarina_GrantSong_Long:
{
  PHP
  REP #$10
  PHX : PHY
  SEP #$30
  PHA

  CMP.b #$01 : BCC .invalid
  CMP.b #$07 : BCC .valid
  .invalid
    JMP .done
  .valid

  ; Step 1: Migrate legacy save into SongBits if !SongBit_Active (bit 7) is 0.
  LDA.l SongBits : BIT.b #!SongBit_Active : BNE .migrated
    LDA.b #!SongBit_Active
    STA.l SongBits
    LDA.l Flute
    CMP.b #$02 : BCC .mig_epona
      LDA.l SongBits : ORA.b #!SongBit_Healing : STA.l SongBits
    LDA.l Flute : CMP.b #$03 : BCC .mig_epona
      LDA.l SongBits : ORA.b #!SongBit_Storms : STA.l SongBits
    LDA.l Flute : CMP.b #$04 : BCC .mig_epona
      LDA.l SongBits : ORA.b #!SongBit_Soaring : STA.l SongBits
    LDA.l Flute : CMP.b #$05 : BCC .mig_epona
      LDA.l SongBits : ORA.b #!SongBit_Time : STA.l SongBits
    LDA.l Flute : CMP.b #$06 : BCC .mig_epona
      LDA.l SongBits : ORA.b #!SongBit_Secrets : STA.l SongBits
  .mig_epona
    LDA.l SideQuestProg2 : AND.b #!SideQuest2_EponaSong : BEQ .migrated
      LDA.l SongBits : ORA.b #!SongBit_Epona : STA.l SongBits
  .migrated

  ; Step 2: Set the requested song bit in SongBits and mirror SideQuestProg2.
  PLA : PHA
  TAX
  LDA.l SongBits
  ORA.l Ocarina_SongMasks-1, X
  ORA.b #!SongBit_Active
  STA.l SongBits

  CPX.b #$01 : BNE .chk_epona_sq
    LDA.l SideQuestProg2 : ORA.b #!SideQuest2_SongOfHealing : STA.l SideQuestProg2
    BRA .sync_flute
  .chk_epona_sq
  CPX.b #$06 : BNE .sync_flute
    LDA.l SideQuestProg2 : ORA.b #!SideQuest2_EponaSong : STA.l SideQuestProg2

  ; Step 3: Non-downgrading Flute ($7EF34C) milestone sync:
  ;   - >= 1 (owns Ocarina)
  ;   - >= 2 if Healing learned; >= 3 if Healing+Storms learned
  ;   - >= 4 ONLY if Soaring learned (after D1 since 2026-11-23, so Flute is
  ;     not a story-beat signal: read songs with Ocarina_SongLearned)
  ;   - >= 5 if Soaring+Time learned; >= 6 if Soaring+Time+Secrets learned
  .sync_flute
  LDY.b #$01
  LDA.l SongBits : BIT.b #!SongBit_Healing : BEQ .chk_soar_tier
    LDY.b #$02
    BIT.b #!SongBit_Storms : BEQ .chk_soar_tier
      LDY.b #$03
  .chk_soar_tier
  LDA.l SongBits : BIT.b #!SongBit_Soaring : BEQ .apply_flute
    LDY.b #$04
    BIT.b #!SongBit_Time : BEQ .apply_flute
      LDY.b #$05
      BIT.b #!SongBit_Secrets : BEQ .apply_flute
        LDY.b #$06
  .apply_flute
  TYA
  CMP.l Flute : BCC .sync_selection : BEQ .sync_selection
    STA.l Flute

  ; Step 4: If no song was bound yet, select the newly learned song cleanly.
  .sync_selection
  LDA.l SavedOcarinaSong : BNE .done
    PLA : PHA
    STA.l SavedOcarinaSong
    STA.l $7E0000+CurrentSong

  .done
  PLA
  REP #$10
  PLY : PLX
  PLP
  RTL
}

; -----------------------------------------------------------------------------
; Ocarina_ArmCast_Long
; Arms flute hold ($03F0=$80 for Garo/VillageDog fresh-cast contract), per-song
; SPC700 audio cooldown, and half-volume BGM ducking ($F2).
; Entry: A = song 1..6 (M=8, any X, any DBR).
; Exit:  Preserves A, X, Y, DBR, P.
; -----------------------------------------------------------------------------
Ocarina_ArmCast_Long:
{
  PHP
  REP #$10
  PHX
  SEP #$30
  PHA

  CMP.b #$01 : BCC .clamp_1
  CMP.b #$07 : BCC .idx_ok
  .clamp_1
    LDA.b #$01
  .idx_ok
  STA.l Ocarina_ActiveSong
  TAX
  LDA.l Ocarina_CooldownTable-1, X
  STA.l Ocarina_Cooldown

  LDA.b #$80 : STA.l $7E03F0          ; exact fresh-cast frame contract (garo/village_dog)
  LDA.b #$01 : STA.l Ocarina_BgmDucked
  LDA.l $7E012C : BNE .keep_bgm_cmd
    LDA.b #$F2 : STA.l $7E012C        ; duck BGM to half volume
  .keep_bgm_cmd

  PLA
  REP #$10
  PLX
  PLP
  RTL
}

; -----------------------------------------------------------------------------
; Ocarina_Sfx2AndRestoreDuck_Bank6A / Ocarina_RestoreBgmDuck_Bank6A
; Emits SFX2 error chime (optional entry), clears SongFlag/hold/cooldown state,
; and restores BGM ($F3) unless another track/fade command is already queued.
; Entry: A = SFX2 ID (for Sfx2 entry), M=8, any X, any DBR.
; Exit:  Preserves X, Y, DBR, M/X width.
; -----------------------------------------------------------------------------
Ocarina_Sfx2AndRestoreDuck_Bank6A:
{
  PHP : SEP #$20
  STA.l $7E012E
  STZ.b SongFlag
  PLP
  ; fall through into Ocarina_RestoreBgmDuck_Bank6A
}
Ocarina_RestoreBgmDuck_Bank6A:
{
  PHP : SEP #$20
  LDA.b #$00
  STA.l $7E03F0
  STA.l Ocarina_Cooldown
  STA.l Ocarina_ActiveSong
  STA.l Ocarina_BgmDucked
  LDA.b #$40 : TRB.b $3A
  LDA.l $7E012C
  BEQ .restore
  CMP.b #$F2 : BNE .keep
  .restore
    LDA.b #$F3 : STA.l $7E012C
  .keep
  PLP
  RTL
}

; -----------------------------------------------------------------------------
; Ocarina_ResetState_Long
; Transition / FileLoad / GameOver / Soaring cancel cleanup.
; Clears cooldown, active song, $03F0, and $3A bit 6; restores BGM ($F3) ONLY
; if a song hold or BGM duck was actually active (never clobbers idle $012C).
; Entry: any M/X/DBR. Exit: preserves A, X, Y, DBR, P.
; -----------------------------------------------------------------------------
Ocarina_ResetState_Long:
{
  PHP
  SEP #$20
  PHA

  ; Remember whether a song hold or BGM duck was active before clearing.
  LDA.l $7E03F0 : ORA.l Ocarina_BgmDucked : PHA

  LDA.b #$00
  STA.l $7E03F0
  STA.l Ocarina_Cooldown
  STA.l Ocarina_ActiveSong
  STA.l Ocarina_BgmDucked
  LDA.b #$40 : TRB.b $3A

  PLA : BEQ .done
    LDA.l $7E012C
    BEQ .restore
    CMP.b #$F2 : BNE .done
    .restore
      LDA.b #$F3 : STA.l $7E012C

  .done
  PLA
  PLP
  RTL
}

; -----------------------------------------------------------------------------
; Ocarina_FrameTick_Long
; Per-frame lifecycle tick called from LinkMain_FrameHook (Masks/mask_routines.asm).
; Runs regardless of currently equipped Y/X item or transformation mask.
; Entry: M=8, X=inherited, DP=$0000. Preserves X, Y, DBR, P (A caller-saved).
; -----------------------------------------------------------------------------
Ocarina_FrameTick_Long:
{
  PHP
  SEP #$20

  ; Fast early-out (~16 cycles) when idle.
  LDA.l $7E03F0 : ORA.l Ocarina_Cooldown : ORA.l Ocarina_BgmDucked : BEQ .exit

  ; 1) Flute-hold animation timer ($03F0) & knockback release.
  LDA.l $7E03F0 : BEQ .chk_external_zero
    ; If Link took damage/knockback ($4D == $01), free Y-hold immediately so
    ; Link can react/move while Ocarina_Cooldown continues protecting SPC700 audio.
    LDA.b $4D : CMP.b #$01 : BEQ .release_hold
    LDA.l $7E03F0 : DEC : STA.l $7E03F0 : BNE .tick_cooldown
    .release_hold
    LDA.b #$00 : STA.l $7E03F0
    LDA.b #$40 : TRB.b $3A
    BRA .tick_cooldown

  .chk_external_zero
  ; Guard: if $03F0 was zeroed externally ($09ACB8 Ancilla_TerminateSelectInteractives)
  ; while an Ocarina song was active, ensure $3A bit 6 is released (prevents $00->$FF wrap).
  LDA.l Ocarina_ActiveSong : BEQ .tick_cooldown
    LDA.b #$40 : TRB.b $3A

  ; 2) Per-song SPC700 audio cooldown timer.
  .tick_cooldown
  LDA.l Ocarina_Cooldown : BEQ .chk_bgm_restore
    DEC : STA.l Ocarina_Cooldown : BNE .exit
    ; Cooldown just expired!
    LDA.b #$00 : STA.l Ocarina_ActiveSong
    LDA.l $7E03F0 : BEQ .chk_bgm_restore
      LDA.b #$00 : STA.l $7E03F0
      LDA.b #$40 : TRB.b $3A

  ; 3) Restore full BGM volume ($F3) once cooldown hits 0 and BGM was ducked.
  .chk_bgm_restore
  LDA.l Ocarina_BgmDucked : BEQ .exit
    LDA.b #$00 : STA.l Ocarina_BgmDucked
    LDA.l $7E012C
    BEQ .do_restore
    CMP.b #$F2 : BNE .exit
    .do_restore
      LDA.b #$F3 : STA.l $7E012C

  .exit
  PLP
  RTL
}

; =============================================================================
; Song Quest Grant Helpers (Bank $6A — zero Bank $2B/$30-$32 bloat)
; =============================================================================

; -----------------------------------------------------------------------------
; WindmillGuy_QuestStep_Long (Room $00C9, Song of Storms)
; Uses SprMiscD ($0E90,X) — NEVER SprAction ($0D80,X) or SprMiscE ($0EB0,X) —
; so Honeycomb bee multiplexing keeps SprAction==0 and SprGoodBee==0 intact.
; Entry: M=8, X=8 sprite slot.
; Exit:  A = outcome code for WindmillGuy_Main:
;          0 = done / idle (no dialogue needed)
;          1 = show $1D5 (no Ocarina)
;          2 = show $1D6 (need Song of Healing OR prompt to play Song of Healing)
;          3 = show $1D7 unconditionally (Song of Healing just calmed the windmill!)
;          4 = show $1D8 (Song of Storms already learned)
; -----------------------------------------------------------------------------
WindmillGuy_QuestStep_Long:
{
  PHP
  SEP #$30

  ; Post-$1D7 dialogue completion: grant Song of Storms + play centered SFX2.$2F
  ; cleanly on the first active frame after the dialogue box closes.
  LDA.l $7E0000+SprMiscD, X : BEQ .not_pending
    LDA.b #$00 : STA.l $7E0000+SprMiscD, X
    JSL Ocarina_ResetState_Long
    LDA.b #$02 : JSL Ocarina_GrantSong_Long
    LDA.b #$2F : STA.l $7E012E          ; centered Song of Storms jingle
    LDA.b #$00
    PLP : RTL

  .not_pending
  ; Must own Ocarina ($7EF34C >= 1)
  LDA.l Flute : BNE .has_ocarina
    LDA.b #$01                          ; $1D5 no Ocarina
    PLP : RTL

  .has_ocarina
  ; Already learned Song of Storms (Song 2)?
  LDA.b #$02 : JSL Ocarina_SongLearned_Bank6A : BCC .need_storms
    LDA.b #$04                          ; $1D8 already learned
    PLP : RTL

  .need_storms
  ; Must know Song of Healing (Song 1) first
  LDA.b #$01 : JSL Ocarina_SongLearned_Bank6A : BCC .need_healing
    ; Player knows Song of Healing! Watch for Song of Healing played in Room $00C9.
    LDA.b SongFlag : CMP.b #$01 : BNE .need_healing
      STZ.b SongFlag
      LDA.b #$01 : STA.l $7E0000+SprMiscD, X
      LDA.b #$03                        ; $1D7 unconditional: "You... you played the song!"
      PLP : RTL

  .need_healing
  LDA.b #$02                            ; $1D6 hint to calm gears with Song of Healing
  PLP : RTL
}

; -----------------------------------------------------------------------------
; Maple_CanTeachSongOfTime_Long (Room $000F, Dream Hut)
; Eligible when: Flute >= 1 (owns Ocarina) AND Dreams ($7EF410) != 0 (>= 1
; Pendant Dream completed) AND Song 4 (Song of Time) not yet learned.
; Entry: M=8, any X. Exit: C=1 eligible, C=0 not eligible. Preserves X, Y.
; -----------------------------------------------------------------------------
Maple_CanTeachSongOfTime_Long:
{
  PHP
  SEP #$20
  LDA.l Flute : BEQ .no
  LDA.l Dreams : BEQ .no
  LDA.b #$04 : JSL Ocarina_SongLearned_Bank6A : BCS .no
  PLP : SEC : RTL
  .no
  PLP : CLC : RTL
}

; -----------------------------------------------------------------------------
; Maple_CanDreamMemory_Long (Dream 0, Zelda's memory, Dream Hut)
; Eligible when: Flute >= 1 (ocarina owned) AND no Pendant owned ($7EF374 == 0)
; AND !DreamMemory_AmbushSeen set AND !DreamMemory_Done clear AND Song 4 not
; learned. Pendant owners never get Dream 0: their Song of Time comes from
; Maple_CanTeachSongOfTime_Long (Dreams != 0), so the two paths never overlap.
; Entry: M=8, any X. Exit: C=1 eligible, C=0 not eligible. Preserves X, Y.
; -----------------------------------------------------------------------------
Maple_CanDreamMemory_Long:
{
  PHP
  SEP #$20
  LDA.l Flute : BEQ .no
  LDA.l Pendants : BNE .no
  LDA.l DreamMemoryFlags
  AND.b #(!DreamMemory_AmbushSeen|!DreamMemory_Done)
  CMP.b #!DreamMemory_AmbushSeen : BNE .no
  LDA.b #$04 : JSL Ocarina_SongLearned_Bank6A : BCS .no
  PLP : SEC : RTL
  .no
  PLP : CLC : RTL
}

; Grants Song of Time (Song 4) + plays centered SFX3.$27 cleanly.
; Entry: M=8, any X. Preserves X, Y.
Maple_FinishSongOfTime_Long:
{
  PHP
  SEP #$20
  JSL Ocarina_ResetState_Long
  LDA.b #$04 : JSL Ocarina_GrantSong_Long
  LDA.b #$27 : STA.l $7E012F            ; centered Song of Time jingle
  PLP
  RTL
}

; -----------------------------------------------------------------------------
; Librarian_CanTeachSongOfSecrets_Long (Room $0107, Library)
; Eligible when: Flute >= 1 (owns Ocarina) AND Scrolls ($7EF398) != 0 (>= 1
; Secret Scroll translated) AND Song 5 (Song of Secrets) not yet learned.
; Entry: M=8, any X. Exit: C=1 eligible, C=0 not eligible. Preserves X, Y.
; -----------------------------------------------------------------------------
Librarian_CanTeachSongOfSecrets_Long:
{
  PHP
  SEP #$20
  LDA.l Flute : BEQ .no
  LDA.l Scrolls : BEQ .no
  LDA.b #$05 : JSL Ocarina_SongLearned_Bank6A : BCS .no
  PLP : SEC : RTL
  .no
  PLP : CLC : RTL
}

; Grants Song of Secrets (Song 5) + plays centered SFX1.$19 cleanly.
; Entry: M=8, any X. Preserves X, Y.
Librarian_FinishSongOfSecrets_Long:
{
  PHP
  SEP #$20
  JSL Ocarina_ResetState_Long
  LDA.b #$05 : JSL Ocarina_GrantSong_Long
  LDA.b #$19 : STA.l $7E012D            ; centered Song of Secrets jingle
  PLP
  RTL
}

OcarinaEngine_Bank6A_End:
print "Bank6A OcarinaEngine End:         ", hex(OcarinaEngine_Bank6A_End), " (", dec($6AB000-OcarinaEngine_Bank6A_End), " B free in slice)"
assert pc() <= $6AB000, "Bank $6A OcarinaEngine overran horse_mounted_helpers ($6AB000)!"
pullpc

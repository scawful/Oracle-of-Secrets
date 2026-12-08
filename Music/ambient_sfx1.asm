; ==============================================================================
; Music/ambient_sfx1.asm — Tier 1 Single-Voice Ambient Soundscapes (SFX1)
; ==============================================================================
; Claims 5 verified-unused SFX1 slots ($1A, $1C, $1D, $1E, $1F) as 1-voice
; (Voice 7 only, SFX1_Accomp = $00) looping ambient soundscapes so BGM and
; SFX2/SFX3 keep Voices 0..6 completely free.
;
; Placed inside two verified-unreferenced Bank $1A SFX blocks already uploaded
; to ARAM $17C0..$284F on cold boot (zero extra APU upload code, zero conflicts
; with Items/ocarina.asm SFX1.$19/$1B at $1A9B2E..$1A9B91):
;   - Block A: $1A9A52..$1A9AE5 (148 B, ARAM $26A2..$2735, SFXU26A2)
;   - Block B: $1A9BA6..$1A9BF3 ( 78 B, ARAM $27F6..$2843, SFXU27F6..$2831)
;
; SFX1 Stream Format (usdasm/resources/spc.asm):
;   $E0 <inst>                       Select SFX instrument ($00..$18)
;   <dur> <volL> <volR>              Duration + stereo L/R volume
;   $F9 <note> <delay> <len> <end>   Key-on + pitch slide (skips KOFF -> clickless)
;   $F1 <delay> <len> <end>          Continue pitch slide without re-keying
;   $C9                              Rest (silence)
;   $FF                              Seamless loop to start of SFX1 stream
; ==============================================================================

!AMBIENT_SFX1_INCLUDED = 1

!AmbientSfx_OceanSurf    = $1A ; Coastal beaches & Lyra Sea ($A0-$BF)
!AmbientSfx_NightCricket = $1C ; Clear night in Temperate / Sheltered biomes
!AmbientSfx_AlpineWind   = $1D ; Alpine / Snowpeak / mountain wind (1-voice!)
!AmbientSfx_DungeonDrips = $1E ; Wet caves / water dungeons
!AmbientSfx_CavernHum    = $1F ; Eon Abyss / deep caverns

pushpc

; ------------------------------------------------------------------------------
; Block A ($1A9A52..$1A9AE5, 148 B, ARAM $26A2..$2735)
; ------------------------------------------------------------------------------
org $1A9A52

; SFX1.$1A — Coastal Ocean Surf (32 B, 1-voice V7)
; Slow rhythmic tide swells using Tier 2 DSP Noise ($19: NCK $0D + Echo), subtle under BGM.
AmbientSfx_OceanSurf:
  db $E0, $19
  db $60, $06, $05, $F9, $8E, $00, $60, $94 ; incoming swell
  db $60, $0B, $09, $F1, $00, $60, $95      ; crest (slightly left)
  db $60, $0D, $0E, $F1, $00, $60, $91      ; wash across shore (right)
  db $60, $09, $0B, $F1, $00, $60, $8C      ; receding foam
  db $60, $05, $06, $F1, $00, $60, $8E      ; calm trough
  db $FF

; SFX1.$1C — Night Crickets (33 B, 1-voice V7)
; Sparse high-pitched 3-chirp bursts using Tier 2 Echo Tweet ($1F) separated by quiet rests.
AmbientSfx_NightCrickets:
  db $E0, $1F
  db $58, $00, $00, $C9                     ; quiet night gap
  db $03, $0A, $0E, $C4, $C6, $C4           ; 3-chirp burst (right)
  db $06, $00, $00, $C9
  db $03, $0A, $0E, $C4, $C6, $C4           ; echo burst
  db $70, $00, $00, $C9                     ; longer pause
  db $03, $0D, $09, $C5, $C7, $C5           ; distant cricket (left)
  db $60, $00, $00, $C9
  db $FF

; SFX1.$1D — Alpine / Sky Wind (32 B, 1-voice V7)
; Airy high-altitude breeze using Tier 2 DSP Noise ($1A: NCK $11 + Echo) with drifting pan.
AmbientSfx_AlpineWind:
  db $E0, $1A
  db $60, $0B, $07, $F9, $9A, $00, $60, $A0 ; rising gust (left)
  db $60, $09, $0C, $F1, $00, $60, $A2      ; high whistle (right)
  db $60, $07, $0B, $F1, $00, $60, $9D      ; easing
  db $60, $09, $08, $F1, $00, $60, $98      ; low lull
  db $60, $0A, $07, $F1, $00, $60, $9A      ; return to loop start
  db $FF

; SFX1.$1E — Dungeon Water Drips (28 B, 1-voice V7)
; Occasional resonant water drops using Tier 2 Echo Splash ($1D) with upward pitch plink.
AmbientSfx_DungeonDrips:
  db $E0, $1D
  db $78, $00, $00, $C9                     ; cavern silence
  db $06, $0F, $0C, $F9, $B2, $00, $04, $BC ; crisp drop (left)
  db $68, $00, $00, $C9
  db $06, $0B, $10, $F9, $AC, $00, $04, $B6 ; deeper drop (right)
  db $50, $00, $00, $C9
  db $FF

assert pc() <= $1A9AE6, "AmbientSfx Block A ($1A9A52..$1A9AE5) overflowed into SFX1.08 ($1A9AE6)"

; ------------------------------------------------------------------------------
; Block B ($1A9BA6..$1A9BF3, 78 B, ARAM $27F6..$2843)
; ------------------------------------------------------------------------------
org $1A9BA6

; SFX1.$1F — Cavern / Abyss Hum (25 B, 1-voice V7)
; Low subtle resonant drone using Tier 2 Echo Ocarina ($1E) with slow breathing pan.
AmbientSfx_CavernHum:
  db $E0, $1E
  db $60, $06, $09, $F9, $82, $00, $60, $83 ; subtle low swell
  db $60, $09, $06, $F1, $00, $60, $82      ; slow breath back
  db $60, $07, $08, $F1, $00, $60, $81      ; gentle dip
  db $60, $06, $09, $F1, $00, $60, $82      ; return to loop start
  db $FF

assert pc() <= $1A9BF4, "AmbientSfx Block B ($1A9BA6..$1A9BF3) overflowed into SFX2.26 ($1A9BF4)"

; ------------------------------------------------------------------------------
; Wire SFX1_Pointers ($1A8B70 + 2*(id-1)) & SFX1_Accomp ($1A8BB0 + (id-1) = $00)
; Leaves SFX1.$19 ($1A8BA0/$1A8BC8) and SFX1.$1B ($1A8BA4/$1A8BCA) untouched!
; ------------------------------------------------------------------------------
org $1A8BA2 : dw AmbientSfx_OceanSurf-$1A73B0     ; SFX1.$1A
org $1A8BA6 : dw AmbientSfx_NightCrickets-$1A73B0 ; SFX1.$1C
org $1A8BA8 : dw AmbientSfx_AlpineWind-$1A73B0    ; SFX1.$1D
org $1A8BAA : dw AmbientSfx_DungeonDrips-$1A73B0  ; SFX1.$1E
org $1A8BAC : dw AmbientSfx_CavernHum-$1A73B0     ; SFX1.$1F

org $1A8BC9 : db $00 ; SFX1.$1A 1-voice (V7 only)
org $1A8BCB : db $00 ; SFX1.$1C 1-voice (V7 only)
org $1A8BCC : db $00 ; SFX1.$1D 1-voice (V7 only)
org $1A8BCD : db $00 ; SFX1.$1E 1-voice (V7 only)
org $1A8BCE : db $00 ; SFX1.$1F 1-voice (V7 only)

pullpc

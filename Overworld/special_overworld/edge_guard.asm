; =========================================================
; Overworld Edge Guard (LW invalid seams, Part 0 Intro, Special OW $80-$BF)
;
; 1) Part 0 Intro Light World ($00-$3F) containment:
;    While GameState ($7EF3C5) < $02 or StoryProgress2 ($7EF3C6) still has
;    !Story2_Part0Storm ($80) without !Story2_KydrogEncounter ($04), edge
;    crossings are clamped to the approved Part 0 cluster via .IntroPermissions
;    (blocking east exits off Loom Beach $34/$3C -> Goron Mines $35-$37 ->
;    Tail Palace $2F -> Deku Maze $2E, north off Wayward $23/$24, etc.).
;
; 2) Special Overworld ($80-$BF) is an 8x8 grid (rows 0-7 of the screen-id space).
; OverworldHandleTransitions (ZSCustomOverworld.asm, .transition) adds
; +2 / -2 / +$10 / -$10 to the screen id with no row, column, or region clamp,
; so an open outer edge or unlinked seam loads the wrong map or an overlay:
;   north off row 0 ($80-$87) -> Dark World ($78-$7F)
;   south off row 7 ($B8-$BF) -> $C0-$C7 (no page)
;   west off column 0         -> column 7 of the row above
;   east off column 7         -> column 0 of the row below
;   internal unlinked seams   -> overlays ($93-$97, $9C-$9F), curtain room
;                                ($88), unlinked Sky drafts ($84-$86), isolated
;                                Tail Woods ($80), walled North Reef ($92), or
;                                reserved Fortress slot ($9B).
;
; SpecialOverworldEdgeGuard replaces the JSL target at $02A9C4 (.transition).
; LyraEdgeGuard is a searchable alias and exports Oracle_LyraEdgeGuard.
; The guard runs vanilla Player_IsScreenTransitionPermitted ($07F439) first and returns its
; refusal unchanged. On Light World maps during Part 0 intro, or any Special Overworld
; map ($80-$BF), it looks up the physical cell's 4-direction permission mask (indexed via
; ($7E0700 & $7E) >> 1) and refuses disallowed transitions the same way vanilla
; refuses one ($07F452-$07F469): clear Link's Y/X velocity and restore the
; position Link_Main saved at the start of the frame ($0FC2/$0FC4). Both axes
; are restored because the caller tests the vertical edge first and skips the
; horizontal test on that frame.
;
; $0700 is Link's own cell * 2, low byte (row << 4) | (column << 1), set from
; $20/$22 every frame at $02A5B1. It is not the parent area, so the guard
; holds inside large, wide, and tall areas ($33/$23/$30 in Part 0; $8A in Lyra).
;
; Included from Overworld/overworld.asm (bank $34).
; JSL entry, RTL exit; operands are direct page, long or immediate.
; =========================================================

!EG_NONE = $00
!EG_R    = $01 ; Y = $00 (Right / East)
!EG_L    = $02 ; Y = $02 (Left / West)
!EG_D    = $04 ; Y = $04 (Down / South)
!EG_U    = $08 ; Y = $06 (Up / North)
!EG_ALL  = $0F

!EG_SRAM_GAMESTATE     = $7EF3C5 ; GameState ($00/$01 = Part 0 intro, $02+ = post-Farore)
!EG_SRAM_STORY2        = $7EF3C6 ; StoryProgress2 (bit 7 = Part0Storm, bit 2 = KydrogEncounter)
!EG_STORY2_PART0_STORM = $80
!EG_STORY2_KYDROG_DONE = $04

; ---------------------------------------------------------
; Entry:  M=8, X=8, D=$0000. Y = direction (0 right, 2 left, 4 down, 6 up).
; Exit:   M=8, X=8. X, Y, D and the data bank untouched. A, N, Z clobbered.
;         C clear = transition permitted, C set = refused.
;         On a guard refusal: $27 = $28 = 0, $22 = $0FC2, $20 = $0FC4.
; LyraEdgeGuard shares this entry. The brace binds sublabels to
; SpecialOverworldEdgeGuard. Inside namespace Oracle both entry names
; export, and ZSCustomOverworld.asm still enters through JSL.l Oracle_LyraEdgeGuard.
LyraEdgeGuard:
SpecialOverworldEdgeGuard:
{
  JSL $07F439 : BCS .done                 ; Player_IsScreenTransitionPermitted

  LDA.b $8A
  CMP.b #$40 : BCC .check_lw_intro        ; LW ($00-$3F): enforce Part 0 intro perimeter
  CMP.b #$80 : BCC .allow                 ; DW / Eon Abyss ($40-$7F): unchecked
  CMP.b #$C0 : BCS .allow                 ; >= $C0: outside Special Overworld

  PHX
  LDA.l $7E0700                           ; ((row << 4) | (col << 1)) for $80-$BF
  AND.b #$7E                              ; 64-map offset * 2
  LSR
  TAX                                     ; X = map_id - $80 (0..63)
  LDA.l .Permissions, X
  BRA .test_dir

  .check_lw_intro
  ; Cemetery $0F has no authored north seam: the entire south edge of $07
  ; is Glacia cliff. Its old waterfall trigger is retired in overworld.asm;
  ; ordinary north scrolling must not strand Link inside that cliff either.
  ; Preserve the water approach and all other cemetery directions.
  CMP.b #$0F : BNE .check_intro_state
  CPY.b #$06 : BEQ .block
  .check_intro_state
  LDA.l !EG_SRAM_GAMESTATE : CMP.b #$02 : BCC .intro_active
  LDA.l !EG_SRAM_STORY2
  AND.b #(!EG_STORY2_PART0_STORM|!EG_STORY2_KYDROG_DONE)
  CMP.b #!EG_STORY2_PART0_STORM : BNE .allow

  .intro_active
  PHX
  LDA.l $7E0700                           ; ((row << 4) | (col << 1)) for $00-$3F
  AND.b #$7E                              ; 64-map offset * 2
  LSR
  TAX                                     ; X = physical LW map_id ($00..$3F)
  LDA.l .IntroPermissions, X

  .test_dir
  TYX                                     ; X = Y (0, 2, 4, 6)
  AND.l .DirMask, X
  BNE .permit_pop
    PLX
    BRA .block

  .permit_pop
  PLX

  .allow
  CLC
  .done
  RTL

  .block
  STZ.b $27 : STZ.b $28                   ; Link Y / X velocity
  REP #$20
  LDA.l $7E0FC2 : STA.b $22               ; X saved at the start of Link_Main
  LDA.l $7E0FC4 : STA.b $20               ; Y saved at the start of Link_Main
  SEP #$20
  SEC
  RTL

  .DirMask
  db !EG_R, $00, !EG_L, $00, !EG_D, $00, !EG_U, $00

  ; Per-map allowed screen-transition bitmasks for Light World ($00-$3F) during
  ; Part 0 intro (before Kydrog's ambush sets !Story2_KydrogEncounter).
  ; Placed BEFORE .Permissions so check_overworld_seams.py still parses
  ; .Permissions cleanly up to the closing brace.
  .IntroPermissions
  ; Rows 0-3 ($00-$1F): blocked during Part 0 intro
  db !EG_NONE, !EG_NONE, !EG_NONE, !EG_NONE, !EG_NONE, !EG_NONE, !EG_NONE, !EG_NONE ; $00-$07
  db !EG_NONE, !EG_NONE, !EG_NONE, !EG_NONE, !EG_NONE, !EG_NONE, !EG_NONE, !EG_NONE ; $08-$0F
  db !EG_NONE, !EG_NONE, !EG_NONE, !EG_NONE, !EG_NONE, !EG_NONE, !EG_NONE, !EG_NONE ; $10-$17
  db !EG_NONE, !EG_NONE, !EG_NONE, !EG_NONE, !EG_NONE, !EG_NONE, !EG_NONE, !EG_NONE ; $18-$1F

  ; Row 4 ($20-$27): Wayward NW ($23) <-> Wayward NE ($24) <-> South ($2B/$2C)
  db !EG_NONE                             ; $20: outside Part 0
  db !EG_NONE                             ; $21: outside Part 0
  db !EG_NONE                             ; $22: outside Part 0 ($23 W blocked)
  db !EG_R|!EG_D                          ; $23: Wayward NW <-> $24 E, $2B S ($22 W / $1B N blocked)
  db !EG_L|!EG_D                          ; $24: Wayward NE <-> $23 W, $2C S ($25 E / $1C N blocked)
  db !EG_NONE                             ; $25: outside Part 0
  db !EG_NONE                             ; $26: outside Part 0
  db !EG_NONE                             ; $27: outside Part 0

  ; Row 5 ($28-$2F): Maku Meadow ($2A), Wayward SW ($2B), Wayward SE ($2C)
  db !EG_NONE                             ; $28: outside Part 0 ($30 N blocked)
  db !EG_NONE                             ; $29: outside Part 0 ($2A W blocked)
  db !EG_R|!EG_D                          ; $2A: Maku Meadow <-> $2B E, $32 S (SW $80 via trigger; $29 W blocked)
  db !EG_ALL                              ; $2B: Wayward SW <-> $2C E, $2A W, $33 S, $23 N
  db !EG_L|!EG_D|!EG_U                    ; $2C: Wayward SE <-> $2B W, $34 S, $24 N ($2D E Tail Pond blocked)
  db !EG_NONE                             ; $2D: Tail Pond (outside Part 0)
  db !EG_NONE                             ; $2E: Deku Maze (outside Part 0)
  db !EG_NONE                             ; $2F: Tail Palace (outside Part 0)

  ; Row 6 ($30-$37): Kalyxo Docks ($30-$31), Maku Beach ($32), Loom Beach N ($33-$34)
  db !EG_R                                ; $30: Kalyxo Docks W <-> $31 E ($28 N / col 0 W blocked)
  db !EG_R|!EG_L                          ; $31: Kalyxo Docks E <-> $32 E, $30 W
  db !EG_R|!EG_L|!EG_U                    ; $32: Maku Beach <-> $33 E, $31 W, $2A N
  db !EG_ALL                              ; $33: Loom Beach NW <-> $34 E, $32 W, $3B S, $2B N
  db !EG_L|!EG_D|!EG_U                    ; $34: Loom Beach NE <-> $33 W, $3C S, $2C N ($35 E Goron blocked)
  db !EG_NONE                             ; $35: East Road to Goron Mines (outside Part 0)
  db !EG_NONE                             ; $36: Goron Mines / Desert (outside Part 0)
  db !EG_NONE                             ; $37: East Mountain (outside Part 0)

  ; Row 7 ($38-$3F): Loom Beach S ($3A-$3C)
  db !EG_NONE                             ; $38: outside Part 0
  db !EG_NONE                             ; $39: outside Part 0
  db !EG_R                                ; $3A: Loom Beach SW Sandbar <-> $3B E
  db !EG_R|!EG_L|!EG_U                    ; $3B: Loom Beach SW <-> $3C E, $3A W, $33 N
  db !EG_L|!EG_U                          ; $3C: Loom Beach SE <-> $3B W, $34 N ($3D E Goron blocked)
  db !EG_NONE                             ; $3D: outside Part 0
  db !EG_NONE                             ; $3E: outside Part 0
  db !EG_NONE                             ; $3F: outside Part 0

  ; Per-map allowed screen-transition bitmasks for Special Overworld ($80-$BF).
  ; Indexed by (physical_map_id - $80) via ($7E0700 & $7E) >> 1.
  ; Overlays ($93-$97, $9C-$9F), curtain room ($88), unlinked Sky drafts
  ; ($84-$86), isolated Tail Woods ($80), walled North Reef ($92), reserved
  ; Fortress slot ($9B), outer borders, and unlinked seams are hard-blocked.
  .Permissions
  ; Row 0 ($80-$87): Korok N ($81-$82), Garrison N ($83), Sky Islands Upper ($84-$87)
  db !EG_NONE                             ; $80: Tail Woods/Swamp (triggers only)
  db !EG_R|!EG_D                          ; $81: Korok Cove NW <-> $82, $89
  db !EG_L|!EG_D                          ; $82: Korok Cove NE <-> $81, $8A (dead east cliff to $83 closed)
  db !EG_D                                ; $83: Garrison Top <-> $8B (dead west cliff to $82 closed)
  db !EG_R                                ; $84: Wind Tribe Sacred Basin (Wide W <-> $85)
  db !EG_L|!EG_R|!EG_D                    ; $85: Wind Tribe Temple (Wide E <-> $84, E <-> $86, S <-> $8D)
  db !EG_L|!EG_D                          ; $86: Loomi Sky Village (W <-> $85, S <-> $8E)
  db !EG_D                                ; $87: Aether Spire / D8 <-> $8F

  ; Row 1 ($88-$8F): Korok S ($89-$8A), Garrison S ($8B), Sky Islands Lower ($8C-$8F)
  db !EG_NONE                             ; $88: Dark curtain indoor room
  db !EG_R|!EG_U                          ; $89: Korok Cove SW <-> $81, $8A
  db !EG_ALL                              ; $8A: Korok Cove SE <-> $82, $89, $8B (Garrison), $92 (North Reef channel)
  db !EG_L|!EG_U                          ; $8B: Garrison Bottom <-> $8A, $83 ($8C/$93 blocked)
  db !EG_R                                ; $8C: Sky Soaring Sanctuary <-> $8D ($94 overlay blocked)
  db !EG_R|!EG_L|!EG_U                    ; $8D: Sky West Hub <-> $8C, $8E, $85 ($95 overlay blocked)
  db !EG_R|!EG_L|!EG_U                    ; $8E: Sky Crossroads Hub <-> $8D, $8F, $86 ($96 overlay blocked)
  db !EG_L|!EG_U                          ; $8F: Sky Spire Approach <-> $8E, $87 ($97 overlay blocked)

  ; Row 2 ($90-$97): Sea Zora N ($90), Wisdom ($91), Reef ($92), Overlays ($93-$97)
  db !EG_D                                ; $90: Sea Zora N <-> $98 ($88/$91/col 0 W blocked)
  db !EG_R|!EG_D                          ; $91: Shrine of Wisdom W <-> $92 (Wide E), $99 ($89/$90 blocked)
  db !EG_L|!EG_U                          ; $92: Shrine of Wisdom E / North Reef <-> $91 (Wide W), $8A N channel ($9A S / $93 E blocked)
  db !EG_NONE                             ; $93: Overlay (triforce curtain)
  db !EG_NONE                             ; $94: Overlay (under bridge)
  db !EG_NONE                             ; $95: Minish Village (Lake) (Minish warp-only entry/exit)
  db !EG_NONE                             ; $96: Overlay (pyramid bg)
  db !EG_NONE                             ; $97: Overlay (fog 1)

  ; Row 3 ($98-$9F): Sea Zora S ($98), Quay ($99), C-Island ($9A), Reserved/Overlays ($9B-$9F)
  db !EG_ALL                              ; $98: Sea Zora S <-> $90, $99, $A0, and LW $1F West cross-world
  db !EG_R|!EG_L|!EG_D|!EG_U              ; $99: Zora Quay <-> $91, $98, $9A, $A1
  db !EG_L|!EG_D                          ; $9A: C-Island <-> $99, $A2 ($92 C80 N / $9B E blocked)
  db !EG_NONE                             ; $9B: Reserved Fortress slot ($93/$9C overlays N/E)
  db !EG_NONE                             ; $9C: Overlay (lava bg / Fortress reserved)
  db !EG_NONE                             ; $9D: Overlay (fog 2 / Fortress reserved)
  db !EG_NONE                             ; $9E: Overlay (tree canopy)
  db !EG_NONE                             ; $9F: Overlay (rain)

  ; Row 4 ($A0-$A7): Zora Coast ($A0-$A1), Lyra Sea ($A2-$A7)
  db !EG_R|!EG_L|!EG_U                    ; $A0: Zora Coast W <-> $98, $A1, and LW $27 West cross-world ($A8 S blocked)
  db !EG_R|!EG_L|!EG_U                    ; $A1: Zora Coast E <-> $A0, $99, $A2 ($A9 C80 S blocked)
  db !EG_R|!EG_L|!EG_D|!EG_U              ; $A2: Lyra Sea <-> $9A, $A1, $A3, $AA
  db !EG_R|!EG_L|!EG_D                    ; $A3: Twin-Tree Island <-> $A2, $A4, $AB ($9B N blocked)
  db !EG_R|!EG_L|!EG_D                    ; $A4: Twin Sandbars <-> $A3, $A5, $AC ($9C overlay N blocked)
  db !EG_R|!EG_L|!EG_D                    ; $A5: Archipelago E <-> $A4, $A6, $AD ($9D overlay N blocked; Lost Sea moved to $BD)
  db !EG_R|!EG_L|!EG_D                    ; $A6: Shrine of Courage NW <-> $A5, $A7, $AE ($9E overlay N blocked)
  db !EG_L|!EG_D                          ; $A7: Shrine of Courage NE <-> $A6, $AF ($9F overlay N / col 7 E blocked)

  ; Row 5 ($A8-$AF): Deku ($A8-$A9), Lyra Sea ($AA-$AF)
  db !EG_R|!EG_L                          ; $A8: Deku W <-> $A9, and LW $2F West cross-world ($B0 S sealed)
  db !EG_L                                ; $A9: Deku E <-> $A8 ($B1 S / $AA E / $A1 N sealed)
  db !EG_R|!EG_U                          ; $AA: Square Island: north to $A2 or east to $AB for Crescent
  db !EG_R|!EG_L|!EG_D|!EG_U              ; $AB: Hut Island <-> $A3, $AA, $AC, $B3
  db !EG_R|!EG_L|!EG_D|!EG_U              ; $AC: Green Island W <-> $A4, $AB, $AD, $B4
  db !EG_R|!EG_L|!EG_D|!EG_U              ; $AD: Green Island E <-> $A5, $AC, $AE, $B5
  db !EG_R|!EG_L|!EG_D|!EG_U              ; $AE: Shrine of Courage SW <-> $A6, $AD, $AF, $B6
  db !EG_L|!EG_D|!EG_U                    ; $AF: Shrine of Courage SE <-> $A7, $AE, $B7 (col 7 E blocked)

  ; Row 6 ($B0-$B7): Goron Desert N ($B0-$B1), Lyra Sea ($B2-$B7)
  db !EG_R|!EG_L|!EG_D                    ; $B0: Goron Coast NW <-> $B1, $B8, and LW $37 West ($A8 N sealed)
  db !EG_R|!EG_L|!EG_D                    ; $B1: Goron Coast NE <-> $B0, $B9, $B2 bridge ($A9 N sealed)
  db !EG_L                                ; $B2: Biggoron ridge: west to $B1
  db !EG_R|!EG_D|!EG_U                    ; $B3: Crescent NW: from $AB by sea, east to $B4 or south to $BB
  db !EG_R|!EG_L|!EG_D|!EG_U              ; $B4: Crescent NE <-> $AC, $B3, $B5, $BC
  db !EG_R|!EG_L|!EG_D|!EG_U              ; $B5: Tower Island N <-> $AD, $B4, $B6, $BD
  db !EG_R|!EG_L|!EG_U                    ; $B6: Frost Wreck Sandbar <-> $AE, $B5, $B7 ($BE Glacier N reef S blocked)
  db !EG_L|!EG_U                          ; $B7: Crescent Sandbar <-> $AF, $B6 ($BF Glacier N reef S / col 7 E blocked)

  ; Row 7 ($B8-$BF): Goron Desert S ($B8-$B9), Lyra Sea S ($BA-$BF)
  db !EG_R|!EG_L|!EG_U                    ; $B8: Goron Desert SW <-> $B0, $B9, and LW $3F West cross-world (row 7 S blocked)
  db !EG_R|!EG_L|!EG_U                    ; $B9: Goron Desert SE <-> $B1, $B8, $BA (Harbor stairs E)
  db !EG_L                                ; $BA: Garo valley: west to $B9
  db !EG_R|!EG_U                          ; $BB: Crescent SW: north to $B3 or east to $BC ($BA W blocked)
  db !EG_R|!EG_L|!EG_U                    ; $BC: Crescent SE <-> $B4, $BB, $BD
  db !EG_R|!EG_L|!EG_U                    ; $BD: Twin-Isle / Glacier Mist <-> $B5, $BC, $BE (E->W->W->E mist route)
  db !EG_R|!EG_L                          ; $BE: Snow Island W <-> $BD, $BF ($B6 N glacial reef / row 7 S blocked)
  db !EG_L                                ; $BF: Snow Island E <-> $BE ($B7 N glacial reef / col 7 E / row 7 S blocked)
}

print  "End of special_overworld/edge_guard.asm ", pc

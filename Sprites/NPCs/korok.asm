; =========================================================
; Korok NPCs (Forest Spirits)
;
; NARRATIVE ROLE: Friendly forest spirits who inhabit Korok Cove and
;   East Kalyxo regions. They provide hints and side content. Multiple
;   visual variants
;   add personality to the forest areas.
;
; TERMINOLOGY: "Korok" = Korok
;   - "Makar" - Subtype 0, musician Korok (Wind Waker reference)
;   - "Hollo" - Subtype 1, potion-making Korok
;   - "Rown" - Subtype 2, gardener Korok
;
; VARIANTS (via SprSubtype, randomly assigned in Prep):
;   0x00: Makar - Uses Sprite_Korok_DrawMakar
;   0x01: Hollo - Uses Sprite_Korok_DrawHollo
;   0x02: Rown - Uses Sprite_Korok_DrawRown
;
; STATES (Sprite_Korok_PolishMain):
;   0: Idle - face front, variant bob/hop/glance, talk turns toward Link
;   1: StrollLeft
;   2: StrollRight
;   3: StrollUp
;   4: StrollDown
;
; MESSAGES:
;   $001D - Generic Korok greeting (non-Cove / unmatched home)
;   $01F0..$01F4 - SW $81 Cove lore placeholders (Hide-and-Seek indices 0..4)
;     Final spoken text still awaits scawful OK; IDs stay as placeholders.
;
; NIGHT / PHASE-2 PARITY (decisions.org, 2026-09-26):
;   Map $81 phase-2 OW sprite pointer must equal phase-1 (shared list).
;   Expanded tables: OW_SPR_PTRS_EXPANDED[1/2] + $81*2 (PC $1417BA for phase-2).
;   Child maps $82/$89/$8A stay empty ($C881); the 2x2 large area loads from $81.
;
; GRAPHICS:
;   Uses custom sprite sheets loaded via ApplyKorokSpriteSheets
;   Flag $0AA5 tracks if sheets are loaded
;   Packed frame props carry OBJ palette 3 ($27 / hflip $67) for all variants
;
; MOVEMENT:
;   KorokPolishWalkSpeed = 4, leash 16px from the home stashed in Prep
;   SprTimerA is the idle/stroll duration; SprTimerB is the step animation
;
; RELATED:
;   - East Kalyxo region (planned Korok minigame)
;   - Korok Cove (maps 0x81-8A)
;   - Korok minigame: single special map (beat sheet, 2026-02-12 ruling)
;
; TODO:
;   - Korok music minigame / Heart Piece (Q-OOS-01) beyond Hide-and-Seek
; =========================================================

!SPRID              = Sprite_Korok
!NbrTiles           = 08  ; Number of tiles used in a frame
!Harmless           = 01  ; 00 = Sprite is Harmful,  01 = Sprite is Harmless
!HVelocity          = 00  ; Is your sprite going super fast? put 01 if it is
!Health             = 00  ; Number of Health the sprite have
!Damage             = 00  ; Bump damage class 0-9 ($06F427; harmless sprite)
!DeathAnimation     = 00  ; 00 = normal death, 01 = no death animation
!ImperviousAll      = 01  ; 00 = Can be attack, 01 = attack will clink on it
!SmallShadow        = 00  ; 01 = small shadow, 00 = no shadow
!Shadow             = 01  ; 00 = don't draw shadow, 01 = draw a shadow
!Palette            = 00  ; Unused in this template (can be 0 to 7)
!Hitbox             = 03  ; 00 to 31, can be viewed in sprite draw tool
!Persist            = 01  ; 01 = your sprite continue to live offscreen
!Statis             = 00  ; 00 = is sprite is alive?, (kill all enemies room)
!CollisionLayer     = 00  ; 01 = will check both layer for collision
!CanFall            = 00  ; 01 sprite can fall in hole, 01 = can't fall
!DeflectArrow       = 00  ; 01 = deflect arrows
!WaterSprite        = 00  ; 01 = can only walk shallow water
!Blockable          = 00  ; 01 = can be blocked by link's shield?
!Prize              = 00  ; 00-15 = the prize pack the sprite will drop from
!Sound              = 00  ; 01 = Play different sound when taking damage
!Interaction        = 00  ; ?? No documentation
!Statue             = 00  ; 01 = Sprite is statue
!DeflectProjectiles = 00  ; 01 = Sprite will deflect ALL projectiles
!ImperviousArrow    = 00  ; 01 = Impervious to arrows
!ImpervSwordHammer  = 00  ; 01 = Impervious to sword and hammer attacks
!Boss               = 00  ; 00 = normal sprite, 01 = sprite is a boss

%Set_Sprite_Properties(Sprite_Korok_Prep, Sprite_Korok_Long)

Sprite_Korok_Long:
{
  ; Execute Bank $30 Korok draw/AI via FastROM mirror ($B0: 6 mc vs 8 mc).
  JML .fast_entry|$800000
.fast_entry
  PHB : PHK : PLB
    ; Load the sheets before the first draw, and again after the world map
    ; replaced them (FixMaskPaletteOnExit clears $0AA5, world_map.asm).
    JSR Sprite_Korok_EnsureSheets
  LDA $0AA5 : BEQ .done
    LDA.w SprSubtype, X : BEQ .draw_makar
                          CMP.b #$01 : BEQ .draw_hollo
                          CMP.b #$02 : BEQ .draw_rown
    .draw_makar
      JSR Sprite_Korok_DrawMakar
      BRA .after_draw
    .draw_hollo
      JSR Sprite_Korok_DrawHollo
      BRA .after_draw
    .draw_rown
      JSR Sprite_Korok_DrawRown
  .after_draw
  BCS .done
    JSL Sprite_DrawShadow
  .done
  JSL Sprite_CheckActive : BCC .SpriteIsNotActive
      JSR Sprite_Korok_PolishMain
  .SpriteIsNotActive
  PLB
  RTL
}

Sprite_Korok_Prep:
{
  PHB : PHK : PLB
    ; Variant from the placement, so each Korok keeps its look between
    ; visits: ((X + Y) low byte >> 5) & 3, with 3 folded to Hollo.
    ; Map $81 today: (688,480) Makar, (784,544) Hollo, (880,736) Rown on the
    ; west island; (1152,608) Hollo, (1328,592) Makar on the east island.
    LDA.w SprX, X : CLC : ADC.w SprY, X : LSR #5 : AND.b #$03
    CMP.b #$03 : BNE +
      LDA.b #$01
    +
    STA.w SprSubtype, X
    ; Home position (low bytes) for the wander leash.
    LDA.w SprX, X : STA.w SprMiscA, X
    LDA.w SprY, X : STA.w SprMiscB, X
    STZ.w SprMiscD, X
    JSL GetRandomInt : AND.b #$3F : ORA.b #$40 : STA.w SprTimerA, X
  PLB
  RTL
}

; Contract: X = sprite slot, M/X 8-bit. Preserves X.
Sprite_Korok_EnsureSheets:
{
  LDA.w $0AA5 : BNE +
    PHX
    JSL ApplyKorokSpriteSheets
    PLX
  +
  RTS
}

KorokPolishWalkSpeed = $04
KorokPolishLeash     = $10 ; px from home before the next stroll turns back

; Friendly-spirit loop: idle in place, stroll a few pixels on a timer, stay
; near home, stop at walls. Talking faces Link and holds that pose until the
; text box closes, then idle resumes. SprTimerA = time left in this state.
; SprMiscC = 1 while the talk pose is latched. $10 = $0E while text is up.
Sprite_Korok_PolishMain:
{
  JSR Sprite_Korok_SolicitDialogue : BCC .no_talk
    STZ.w SprAction, X
    STZ.w SprMiscD, X
    STZ.w SprXSpeed, X
    STZ.w SprYSpeed, X
    LDA.b #$01 : STA.w SprMiscC, X
    LDA.b #$10 : STA.w SprTimerD, X
    LDA.b #$80 : STA.w SprTimerA, X
    JSL Sprite_DirectionToFacePlayer
    LDA.w Sprite_Korok_FaceFrame, Y : STA.w SprFrame, X
    RTS
  .no_talk
  JSL Sprite_PlayerCantPassThrough

  LDA.w SprAction, X
  JSL JumpTableLocal

  dw Sprite_Korok_PolishIdle
  dw Sprite_Korok_PolishStrollLeft
  dw Sprite_Korok_PolishStrollRight
  dw Sprite_Korok_PolishStrollUp
  dw Sprite_Korok_PolishStrollDown

  ; DirectionToFacePlayer Y: 0 right, 1 left, 2 down, 3 up.
  ; Still frame is the first pose of that walk cycle.
  Sprite_Korok_FaceFrame:
    db $09, $06, $00, $03

  Sprite_Korok_PolishIdle:
  {
    LDA.w SprMiscC, X : BEQ .free
      LDA.b $10 : CMP.b #$0E : BEQ .hold
      LDA.w SprTimerD, X : BNE .hold
        STZ.w SprMiscC, X
        STZ.w SprFrame, X
        LDA.w SprTimerA, X : BNE .flavor
          LDA.b #$18 : STA.w SprTimerA, X
        BRA .flavor
      .hold
      RTS
    .free
    LDA.w SprTimerA, X : BEQ .choose
    .flavor
    ; Proximity reactivity:
    ;   - Wearing Deku Mask ($02B2=1):
    ;     - Unfound SW $81 Hide-and-Seek Korok expands radar radius to $60px.
    ;     - Otherwise (or already found) hops excitedly within $30px and chirps.
    ;   - Shy Rown (Sub 2) unmasked within 1..$30px: turn toward approaching Link.
    ; Fast-skip GetDistance8bit_Long for unmasked Makar/Hollo (4/5 SW $81 Koroks).
    LDY.w $02B2 : CPY.b #$01 : BEQ .deku_prox
      STZ.w SprMiscD, X
      LDA.w SprSubtype, X : CMP.b #$02 : BNE .use_flavor
        JSL GetDistance8bit_Long
        CMP.b #$00 : BEQ .use_flavor
        CMP.b #$31 : BCS .use_flavor
          JSL Sprite_DirectionToFacePlayer
          LDA.w Sprite_Korok_FaceFrame, Y : STA.w SprFrame, X
          RTS
    .deku_prox
    JSL GetDistance8bit_Long
    PHA
    JSR Sprite_Korok_GetCoveBit : BCC .radar_default
    AND.l KorokCoveQuestFlags : BNE .radar_default
      PLA
      CMP.b #$61 : BCS .clear_excited
      BRA .deku_excited
    .radar_default
    PLA
    CMP.b #$31 : BCS .clear_excited
    .deku_excited
      LDA.b #$01 : STA.w SprMiscD, X
      JSL Sprite_DirectionToFacePlayer
      LDA.w Sprite_Korok_FaceFrame, Y : STA.w SprFrame, X
      LDA.w SprTimerD, X : BNE .done_flavor
        PHX
        LDA.b #$2A : JSL SpriteSFX_QueueSFX2WithPan
        PLX
        LDA.b #$60 : STA.w SprTimerD, X
      .done_flavor
      RTS
    .clear_excited
      STZ.w SprMiscD, X
    .use_flavor
    JSR Sprite_Korok_PolishIdleFlavor
    RTS
    .choose
    STZ.w SprXSpeed, X
    STZ.w SprYSpeed, X
    JSL GetRandomInt : AND.b #$01 : BNE .vertical
      ; Signed offset from home (low bytes; the leash is far below 128 px).
      LDA.w SprX, X : SEC : SBC.w SprMiscA, X
      JSR Sprite_Korok_PolishPickDir : BCS .go_left
        LDA.b #$02 : STA.w SprAction, X
        LDA.b #$09 : STA.w SprFrame, X
        LDA.b #KorokPolishWalkSpeed : STA.w SprXSpeed, X
        BRA .start_stroll
      .go_left
        LDA.b #$01 : STA.w SprAction, X
        LDA.b #$06 : STA.w SprFrame, X
        LDA.b #-KorokPolishWalkSpeed : STA.w SprXSpeed, X
        BRA .start_stroll
    .vertical
      LDA.w SprY, X : SEC : SBC.w SprMiscB, X
      JSR Sprite_Korok_PolishPickDir : BCS .go_up
        LDA.b #$04 : STA.w SprAction, X
        STZ.w SprFrame, X
        LDA.b #KorokPolishWalkSpeed : STA.w SprYSpeed, X
        BRA .start_stroll
      .go_up
        LDA.b #$03 : STA.w SprAction, X
        STA.w SprFrame, X
        LDA.b #-KorokPolishWalkSpeed : STA.w SprYSpeed, X
    .start_stroll
    LDA.b #$0A : STA.w SprTimerB, X
    JSL GetRandomInt : AND.b #$1F : ORA.b #$18 : STA.w SprTimerA, X
    RTS
  }

  Sprite_Korok_PolishStrollLeft:
  {
    %PlayAnimation(6, 8, 10)
    BRA Sprite_Korok_PolishStroll
  }

  Sprite_Korok_PolishStrollRight:
  {
    %PlayAnimation(9, 11, 10)
    BRA Sprite_Korok_PolishStroll
  }

  Sprite_Korok_PolishStrollUp:
  {
    %PlayAnimation(3, 5, 10)
    BRA Sprite_Korok_PolishStroll
  }

  Sprite_Korok_PolishStrollDown:
  {
    %PlayAnimation(0, 2, 10)
  }

  Sprite_Korok_PolishStroll:
  {
    JSL Sprite_Move
    JSL Sprite_CheckTileCollision
    LDA.w SprCollision, X : BNE .stop
    LDA.w SprTimerA, X : BNE .keep_walking
    .stop
    STZ.w SprAction, X
    STZ.w SprFrame, X
    STZ.w SprXSpeed, X
    STZ.w SprYSpeed, X
    JSL GetRandomInt : AND.b #$3F : ORA.b #$40 : STA.w SprTimerA, X
    .keep_walking
    RTS
  }
}

; In:  A = signed offset from home on one axis (low bytes).
; Out: C set = step toward negative (left/up), C clear = positive (right/down).
;      Past the leash the step always points home; otherwise it is random.
Sprite_Korok_PolishPickDir:
{
  BMI .negative
    CMP.b #KorokPolishLeash : BCS .done
    BRA .random
  .negative
    CMP.b #-KorokPolishLeash : BCC .done
  .random
  JSL GetRandomInt : LSR A
  .done
  RTS
}

; Matches SW $81 Korok Cove placements by home X low byte (SprMiscA, X).
; Exit: C=1 and Y = 0..4 on match; C=0 otherwise. Preserves X and DBR.
Sprite_Korok_MatchCoveIndex:
{
  LDA.b $1B : BNE .miss
  LDA.b $8A : CMP.b #$81 : BNE .miss
    LDY.b #$04
    LDA.w SprMiscA, X
  .scan
    CMP.w Sprite_Korok_CoveXLow, Y : BEQ .hit
    DEY : BPL .scan
  .miss
  CLC
  RTS
  .hit
  SEC
  RTS
}

; Returns Cove Hide-and-Seek bitmask in A ($01/$02/$04/$08/$10) and C=1 when in SW $81.
; Exit: C=0 and A=0 outside SW $81 or on unmatched coordinates. Preserves X.
Sprite_Korok_GetCoveBit:
{
  JSR Sprite_Korok_MatchCoveIndex : BCC .none
    LDA.w Sprite_Korok_CoveBits, Y
    SEC
    RTS
  .none
  LDA.b #$00
  CLC
  RTS
}

; Records Cove Korok index Y (0..4) in KorokCoveQuestFlags ($7EF43C). When all 5
; Koroks are found for the first time, awards +100 Rupees (capped at 999),
; refills Magic & HP, plays SFX3.$1B chime, and spawns celebration sparkles.
; Entry: M=8, X=8, Y=0..4, X=sprite slot. Preserves X and returns C=1.
Sprite_Korok_MarkCoveFound:
{
  LDA.w Sprite_Korok_CoveBits, Y
  ORA.l KorokCoveQuestFlags
  STA.l KorokCoveQuestFlags
  AND.b #!KorokCove_FoundMask : CMP.b #!KorokCove_FoundMask : BNE .done
  LDA.l KorokCoveQuestFlags : BIT.b #!KorokCove_RewardClaimed : BNE .done
    ORA.b #!KorokCove_RewardClaimed : STA.l KorokCoveQuestFlags
    LDA.b #$1B : STA.w $012F
    PHX
    JSL Sprite_SpawnSparkleGarnish
    PLX
    REP #$20
    LDA.l $7EF360 : CLC : ADC.w #$0064
    CMP.w #$03E8 : BCC .rupees_ok
      LDA.w #$03E7
    .rupees_ok
    STA.l $7EF360
    SEP #$20
    LDA.b #$80 : STA.l $7EF36E
    LDA.l $7EF36C : STA.l $7EF36D
  .done
  SEC
  RTS
}

; SW $81 placements: (688,480), (784,544), (880,736), (1152,608), (1328,592)
Sprite_Korok_CoveXLow:
  db $B0, $10, $70, $80, $30
Sprite_Korok_CoveBits:
  db $01, $02, $04, $08, $10

; Routes the 5 SW $81 Korok Grove placements (matched by home X low byte) to
; their pre-authored lore messages $01F0..$01F4 and tracks Hide-and-Seek flags;
; falls back to $001D elsewhere.
Sprite_Korok_SolicitDialogue:
{
  JSR Sprite_Korok_MatchCoveIndex : BCS .cove_hit
  .default_msg
  %ShowSolicitedMessage($001D)
  RTS

  .cove_hit
  TYA : PHA
  CLC : ADC.b #$F0
  LDY.b #$01
  JSL Sprite_ShowSolicitedMessageIfPlayerFacing
  PLA : TAY
  BCC .not_spoken
    JSR Sprite_Korok_MarkCoveFound
    SEC
    RTS
  .not_spoken
  CLC
  RTS
}

; Idle poses while SprTimerA is running. One branch on subtype, no tile loop.
; Makar rocks the two front frames. Hollo lifts the crest for a short hop.
; Rown glances to his left, then back to the front.
Sprite_Korok_PolishIdleFlavor:
{
  LDA.w SprSubtype, X : BEQ .makar
  CMP.b #$01 : BEQ .hollo
    LDA.b $1A : LSR #5 : AND.b #$01 : BEQ .front
      LDA.b #$06 : STA.w SprFrame, X
      RTS
  .hollo
    LDA.b $1A : AND.b #$3F : CMP.b #$08 : BCC .hop
  .front
    STZ.w SprFrame, X
    RTS
  .hop
    LDA.b #$01 : STA.w SprFrame, X
    RTS
  .makar
    LDA.b $1A : LSR #4 : AND.b #$01 : STA.w SprFrame, X
    RTS
}

; In: $02 = 16-bit screen Y from Sprite_PrepOamCoord, M/X 8-bit, X = slot.
; A 1px bob (Makar) or 2px hop (Hollo) while idling. Rown only glances.
; Skipped during stroll and while the talk pose is latched. Preserves X.
Sprite_Korok_ApplyIdleBob:
{
  LDA.w SprAction, X : BNE .done
  LDA.w SprMiscC, X : BNE .done
  LDA.w SprMiscD, X : BEQ .normal_bob
    LDA.b $1A : AND.b #$08 : BEQ .done
      REP #$20
      LDA.b $02 : SEC : SBC.w #$0002 : STA.b $02
      SEP #$20
      RTS
  .normal_bob
  LDA.w SprSubtype, X : BEQ .makar
  CMP.b #$01 : BNE .done
    LDA.b $1A : AND.b #$3F : CMP.b #$08 : BCS .done
      REP #$20
      LDA.b $02 : SEC : SBC.w #$0002 : STA.b $02
      SEP #$20
      RTS
  .makar
    LDA.b $1A : AND.b #$10 : BEQ .done
      REP #$20
      LDA.b $02 : DEC : STA.b $02
      SEP #$20
  .done
  RTS
}

; =========================================================
; Korok Draw Codes

; 0-2 : Walking Down
; 3-5 : Walking Up
; 6-8 : Walking Left
; 9-11 : Walking Right

; In: 16-bit A = screen X, Y = OAM cursor, M=16.
; Visible span for a 16px tile is [-16, 256). Farther than that, the 9-bit
; OAM X would wrap the tile onto the opposite edge of the screen.
; Out: Y points at the Y byte. C set and M=8 when the tile was hidden.
;      C clear and M=16 when X was stored ($0F = bit 8).
macro Korok_StoreScreenX()
  PHA
  CLC : ADC.w #$0010 : CMP.w #$0110 : BCC ?visible
    PLA
    SEP #$20
    LDA.b #$00 : STA ($90), Y
    INY
    LDA.b #$F0 : STA ($90), Y
    STZ.b $0E
    STZ.b $0F
    SEC
    BRA ?done
  ?visible
    PLA
    STA ($90), Y
    AND.w #$0100 : STA.b $0E
    INY
    CLC
  ?done
endmacro

; Packed 16-byte frame record (in OAM slot emission order: slot0, slot1[, slot2]):
;   +$00: dw (sz2<<8)|count    ($0002 = 2 tiles, $0203 = 3 tiles)
;   +$02: dw (sz1<<8)|sz0      ($0202 = 2 tiles, $0000 = 3 tiles)
;   +$04: db dx0, dy0          +$06: db chr0, prop0
;   +$08: db dx1, dy1          +$0A: db chr1, prop1
;   +$0C: db dx2, dy2          +$0E: db chr2, prop2
macro Korok_F2(dx1, dy1, c1, p1, dx0, dy0, c0, p0)
  dw $0002, $0202
  db <dx1>, (<dy1>)&$FF, <c1>, <p1>
  db <dx0>, (<dy0>)&$FF, <c0>, <p0>
  dw $0000, $0000
endmacro

macro Korok_F3(dx2, dy2, c2, p2, dx1, dy1, c1, p1, dx0, dy0, c0, p0)
  dw $0203, $0000
  db <dx2>, (<dy2>)&$FF, <c2>, <p2>
  db <dx1>, (<dy1>)&$FF, <c1>, <p1>
  db <dx0>, (<dy0>)&$FF, <c0>, <p0>
endmacro

; Shared draw: honor Sprite_PrepOamCoord Carry (C=1 = off-screen). Returning
; SEC skips Sprite_DrawShadow in Sprite_Korok_Long so 9-bit X cannot wrap a
; ghost tile onto the opposite edge. Palette/chr come from the packed tables
; (no per-variant AND #$F1 : ORA #$06 override).
Sprite_Korok_DrawMakar:
  LDY.b #$00
  BRA Korok_DrawShared

Sprite_Korok_DrawHollo:
  LDY.b #$02
  BRA Korok_DrawShared

Sprite_Korok_DrawRown:
  LDY.b #$04

Korok_DrawShared:
{
  STY.b $0B
  JSL Sprite_PrepOamCoord : BCC .on_screen
    SEC
    RTS
  .on_screen
  JSR Sprite_Korok_ApplyIdleBob
  JSL Sprite_OAM_AllocateDeferToPlayer

  ; Build 24-bit pointer [$08] to variant packed table in current bank.
  LDY.b $0B
  LDA.w Korok_TablePtrs, Y     : STA.b $08
  LDA.w Korok_TablePtrs+1, Y   : STA.b $09
  PHK : PLA : STA.b $0A

  ; Clamp frame to [0..11] and compute frame * 16 in $0B.
  LDA $0DC0, X : CLC : ADC $0D90, X
  CMP.b #$0C : BCC .frame_ok
    LDA.b #$00
  .frame_ok
  ASL #4 : STA.b $0B

  ; Interior bounding-box fast path: 0 <= SX <= 247 && 8 <= SY <= 215
  ; covers all dx in {0, +8} and dy in {-8, 0, +8} with zero clipping.
  REP #$20
  LDA.b $00 : CMP.w #$00F8 : BCS .to_slow
  LDA.b $02 : SEC : SBC.w #$0008 : CMP.w #$00D0 : BCC .fast_interior
.to_slow
  SEP #$20
  JMP .slow_path

.fast_interior
  LDA.b $02 : XBA : ORA.b $00 : STA.b $04 ; baseXY = (SY<<8)|SX
  PHX
  PHB : PEA $0000 : PLB : PLB               ; DBR=$00 so STA.w $0000, X hits OAM directly
  REP #$30
  LDA.b $0B : AND.w #$00FF : TAY          ; Y = frame * 16
  LDA [$08], Y : STA.b $0C                ; $0C = count (2/3), $0D = sz2 ($00/$02)
  INY : INY
  LDA [$08], Y : STA.b $0E                ; $0E/$0F = (sz1<<8)|sz0
  LDX.b $90

  ; Slot 0 & Slot 1
  INY : INY
  LDA.b $04 : CLC : ADC [$08], Y : STA.w $0000, X
  INY : INY
  LDA [$08], Y : STA.w $0002, X
  INY : INY
  LDA.b $04 : CLC : ADC [$08], Y : STA.w $0004, X
  INY : INY
  LDA [$08], Y : STA.w $0006, X

  ; Optional Slot 2 (count == 3)
  LDA.b $0C : BIT.w #$0001 : BEQ .fast_two
    INY : INY
    LDA.b $04 : CLC : ADC [$08], Y : STA.w $0008, X
    INY : INY
    LDA [$08], Y : STA.w $000A, X
    LDX.b $92
    LDA.b $0E : STA.w $0000, X
    SEP #$20
    LDA.b $0D : STA.w $0002, X
    PLB
    SEP #$30
    PLX
    CLC
    RTS

  .fast_two
  LDX.b $92
  LDA.b $0E : STA.w $0000, X
  PLB
  SEP #$30
  PLX
  CLC
  RTS

.slow_path
  ; Edge / offscreen-wrap clipping path preserving exact %Korok_StoreScreenX behavior.
  ; Reads the same 16-byte packed record at [$08]+$0B without duplicate tables.
  LDA.b $0B : TAY                         ; Y = frame * 16
  LDA [$08], Y : STA.b $0D                ; $0D = tile count (2 or 3)
  INY : LDA [$08], Y : STA.b $07          ; sz2
  INY : LDA [$08], Y : STA.b $05          ; sz0
  INY : LDA [$08], Y : STA.b $06          ; sz1
  INY : STY.b $0B                         ; $0B = frame*16 + 4 (slot 0 offset)
  STZ.b $0C                               ; $0C = tile_idx (0..count-1)
  PHX
  LDY.b #$00                              ; OAM write cursor

.slow_loop
  PHY
  LDA.b $0C : ASL #2 : CLC : ADC.b $0B : TAY
  LDA [$08], Y                            ; dx in {0, 8}
  REP #$20
  AND.w #$00FF
  CLC : ADC.b $00
  PLY
  PHA
  CLC : ADC.w #$0010 : CMP.w #$0110 : BCC .slow_x_vis
    PLA
    SEP #$20
    LDA.b #$00 : STA ($90), Y
    INY
    LDA.b #$F0 : STA ($90), Y
    STZ.b $0F
    BRA .slow_chr
  .slow_x_vis
  PLA
  STA ($90), Y
  AND.w #$0100 : STA.b $0E                ; $0E=0, $0F=X8 bit (0 or 1)
  INY
  PHY
  LDA.b $0C : AND.w #$00FF : ASL #2
  SEP #$20
  CLC : ADC.b $0B : INC : TAY             ; tile record + 1 (dy byte)
  LDA [$08], Y
  REP #$20
  AND.w #$00FF
  BIT.w #$0080 : BEQ .slow_dy_pos
    ORA.w #$FF00
  .slow_dy_pos
  CLC : ADC.b $02
  PLY
  STA ($90), Y
  CLC : ADC.w #$0010 : CMP.w #$0100
  SEP #$20
  BCC .slow_chr
    LDA.b #$F0 : STA ($90), Y
    STA.b $0E
  .slow_chr
  INY
  PHY
  LDA.b $0C : ASL #2 : CLC : ADC.b $0B : CLC : ADC.b #$02 : TAY
  LDA [$08], Y : STA.b $04                ; chr
  INY
  LDA [$08], Y                            ; prop
  PLY
  PHA
  LDA.b $04 : STA ($90), Y
  INY
  PLA : STA ($90), Y
  PHY
  LDX.b $0C
  LDA.b $05, X : ORA.b $0F : PHA
  TXA : TAY
  PLA : STA ($92), Y
  PLY : INY
  INC.b $0C
  LDA.b $0C : CMP.b $0D : BCS .slow_done
    JMP .slow_loop
.slow_done

  PLX
  CLC
  RTS
}

Korok_TablePtrs:
  dw Korok_MakarTable
  dw Korok_HolloTable
  dw Korok_RownTable

; OBJ palette 3 ($27/$67), Korok Cove row (ordered slot0, slot1[, slot2] = reverse of old loop).
Korok_MakarTable:
  %Korok_F2(0,  0, $10, $27,  0, -8, $00, $27) ; 0: Stand down
  %Korok_F2(0,  0, $02, $27,  0, -8, $00, $27) ; 1: Walk down 1
  %Korok_F3(8,  8, $21, $27,  0,  8, $20, $27,  0, -8, $00, $27) ; 2: Walk down 2
  %Korok_F3(8, -8, $69, $27,  0, -8, $68, $27,  0,  0, $44, $27) ; 3: Walk up 0
  %Korok_F3(8, -8, $79, $27,  0, -8, $78, $27,  0,  0, $46, $27) ; 4: Walk up 1
  %Korok_F3(8, -8, $69, $27,  0, -8, $68, $27,  0,  0, $48, $27) ; 5: Walk up 2
  %Korok_F3(8, -8, $29, $27,  0, -8, $28, $27,  0,  0, $22, $27) ; 6: Walk left 0
  %Korok_F3(8, -8, $29, $27,  0, -8, $28, $27,  0,  0, $24, $27) ; 7: Walk left 1
  %Korok_F3(8, -8, $29, $27,  0, -8, $28, $27,  0,  0, $26, $27) ; 8: Walk left 2
  %Korok_F3(0, -8, $29, $67,  8, -8, $28, $67,  0,  0, $22, $67) ; 9: Walk right 0
  %Korok_F3(0, -8, $29, $67,  8, -8, $28, $67,  0,  0, $24, $67) ; 10: Walk right 1
  %Korok_F3(0, -8, $29, $67,  8, -8, $28, $67,  0,  0, $26, $67) ; 11: Walk right 2

Korok_HolloTable:
  %Korok_F2(0,  0, $50, $27,  0, -8, $40, $27) ; 0: Stand down
  %Korok_F3(8, -8, $69, $27,  0, -8, $68, $27,  0,  0, $42, $27) ; 1: Walk down 1
  %Korok_F3(8, -8, $79, $27,  0, -8, $78, $27,  0,  0, $42, $27) ; 2: Walk down 2
  %Korok_F3(8, -8, $69, $27,  0, -8, $68, $27,  0,  0, $44, $27) ; 3: Walk up 0
  %Korok_F3(8, -8, $79, $27,  0, -8, $78, $27,  0,  0, $46, $27) ; 4: Walk up 1
  %Korok_F3(8, -8, $69, $27,  0, -8, $68, $27,  0,  0, $48, $27) ; 5: Walk up 2
  %Korok_F3(8, -8, $71, $27,  0, -8, $70, $27,  0,  0, $62, $27) ; 6: Walk left 0
  %Korok_F3(8, -8, $71, $27,  0, -8, $70, $27,  0,  0, $64, $27) ; 7: Walk left 1
  %Korok_F3(8, -8, $71, $27,  0, -8, $70, $27,  0,  0, $66, $27) ; 8: Walk left 2
  %Korok_F3(0, -8, $71, $67,  8, -8, $70, $67,  0,  0, $62, $67) ; 9: Walk right 0
  %Korok_F3(0, -8, $71, $67,  8, -8, $70, $67,  0,  0, $64, $67) ; 10: Walk right 1
  %Korok_F3(0, -8, $71, $67,  8, -8, $70, $67,  0,  0, $66, $67) ; 11: Walk right 2

Korok_RownTable:
  %Korok_F3(8, -8, $41, $27,  0, -8, $40, $27,  0,  0, $42, $27) ; 0: Stand down
  %Korok_F2(0,  0, $50, $27,  0, -8, $40, $27) ; 1: Walk down 1
  %Korok_F3(8, -8, $41, $27,  0, -8, $40, $27,  0,  0, $42, $27) ; 2: Walk down 2
  %Korok_F2(0,  0, $9A, $27,  0, -8, $8A, $27) ; 3: Walk up 0
  %Korok_F2(0,  0, $9C, $27,  0, -8, $8C, $27) ; 4: Walk up 1
  %Korok_F2(0,  0, $9E, $27,  0, -8, $8E, $27) ; 5: Walk up 2
  %Korok_F2(0,  0, $94, $27,  0, -8, $84, $27) ; 6: Walk left 0
  %Korok_F2(0,  0, $96, $27,  0, -8, $86, $27) ; 7: Walk left 1
  %Korok_F2(0,  0, $98, $27,  0, -8, $88, $27) ; 8: Walk left 2
  %Korok_F2(0,  0, $94, $67,  0, -8, $84, $67) ; 9: Walk right 0
  %Korok_F2(0,  0, $96, $67,  0, -8, $86, $67) ; 10: Walk right 1
  %Korok_F2(0,  0, $98, $67,  0, -8, $88, $67) ; 11: Walk right 2

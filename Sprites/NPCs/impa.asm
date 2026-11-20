; =========================================================
; Impa (Intro Guide / Zelda Replacement)
;
; NARRATIVE ROLE: Replaces Zelda's ALTTP role as the intro guide who
;   leads Link through the early game. In Oracle of Secrets, Impa serves
;   as the Sheikah guide who introduces Link to the island. At the Kydrog
;   ambush Farore is kidnapped and Kydrog spares Impa as a messenger to
;   Zelda (msg $35); she stops following ($7EF3CC = 0) and stays at the Hall
;   of Secrets as guide (decisions.org, 2026-09-26).
;
; TERMINOLOGY: "Impa" = Zelda (code) / Impa (narrative)
;   - Uses vanilla ALTTP Zelda sprite code with hooks
;   - Follower system (follower cleared by Kydrog at $7EF3CC = 0)
;   - SPAWNPT tracks player spawn location
;
; SPAWN POINT VALUES:
;   0x00 - Link's house
;   0x01 - Sanctuary (Hall of Secrets)
;   0x02 - Castle Prison
;   0x03 - Castle Basement
;   0x04 - Throne
;   0x05 - Old man cave
;   0x06 - Old man home
;
; ROM HOOKS:
;   $05EE46 - Zelda_AtSanctuary: Set spawn point flag
;   $05EBCF - Sword check modification
;   $029E2E - Module15_0C: Overlay activation
;   $05ED43 - Zelda_BecomeFollower: Prevent spawn point set
;   $05ED63 - NOP padding
;   $05ED10 - Zelda_ApproachHero: Prevent song change
;
; FLAGS WRITTEN:
;   $7EF372 - Spawn point data
;   $7EF3D6 |= 0x04 - OOSPROG bit 2 (intro progress)
;   $7EF3C8 = 0 - SPAWNPT reset
;   $7EF2A3 |= 0x20 - Overlay flag
;
; RELATED:
;   - kydrog.asm (clears the Impa follower)
;   - followers.asm (follower system)
;   - farore.asm (kidnapped in the same scene; Impa stays the guide)
;
; NOTE: The code repurposes vanilla ALTTP Zelda behavior.
;   Comments like "Zelda_AtSanctuary" refer to original ALTTP labels.
; =========================================================

; SPAWN POINT VALUES:
; 0x00 - Link's house
; 0x01 - Sanctuary (Hall of Secrets)
; 0x02 - Castle Prison
; 0x03 - Castle Basement
; 0x04 - Throne
; 0x05 - Old man cave
; 0x06 - Old man home
SPAWNPT         = $7EF3C8

; set spawn point flag for hall of secrets by impa
Impa_SetSpawnPointFlag:
{
  STA.l $7EF372
  LDA.l $7EF3D6 : ORA.b #$04 : STA.l $7EF3D6
  RTL
}

; =========================================================
; Classic Sheik Blue OBJ3B Graphics Converter (Impa $01 / NPC $76)
; Hooked at LoadFollowerGraphics ($00:D45F, replacing LDX #$2940 : JSR $D5CE).
; Entry: M=16, X=16, A=src offset in bank $7F ($02/$05=$7F), Y=#$0020 (32 tiles), DB=$00.
; - For non-Impa followers ($7EF3CC != $01): delegates unchanged to vanilla linear
;   Do3To4LeftPal ($00:D5CE), returning via Bank $00 RTS -> $00:D465.
; - For Impa ($7EF3CC == $01, covering Follower $01 AND Sprite $76 prep at $05:EBF2):
;   converts all 32 contiguous 3bpp tiles linearly into 4bpp RightPal (1..7 -> 9..15,
;   0 -> 0 via bp3 = bp0 | bp1 | bp2) so Impa renders in OBJ3B (SP-3[9..15]) without
;   touching shared OBJ4. Vanilla $00:D61C skips $0180 every 16 tiles for item strips,
;   so we loop linearly across all 32 follower tiles.
; Preserves DP $08/$0A; exits via JML $00D465 (SEP #$30 : PLB : RTL).
; =========================================================
Impa_ConvertFollowerGfx:
{
  LDX.w #$2940                ; dst offset from $7E:9000 -> $7E:B940 (GFX_FOLLOWER)
  PHA
  LDA.l $7EF3CC : AND.w #$00FF : CMP.w #$0001 : BEQ .impa_right_pal
    PLA
    PEA.w $D465-1             ; Bank $00 RTS returns to $00:D465 (SEP #$30 : PLB : RTL)
    JML $00D5CE               ; vanilla linear Do3To4LeftPal

  .impa_right_pal
  PLA
  STY.b $0E                   ; tile count = 32
  TAY                         ; stash src offset in Y while preserving DP $08/$0A
  LDA.b $08 : PHA
  LDA.b $0A : PHA
  TYA
  .next_tile
    STA.b $00                 ; [$00] -> tile bp0/bp1 (bank $02 = $7F)
    CLC : ADC.w #$0010 : STA.b $03 ; [$03] -> tile bp2 (bank $05 = $7F)
    LDY.w #$0007              ; 8 rows per tile
    .next_row
      LDA.b [$00]             ; lo = bp0, hi = bp1
      STA.l $7E9000, X
      XBA : ORA.b [$00]       ; lo = bp0 | bp1
      AND.w #$00FF : STA.b $08
      INC.b $00 : INC.b $00
      LDA.b [$03] : AND.w #$00FF : STA.b $0A ; lo = bp2
      ORA.b $08               ; lo = bp0 | bp1 | bp2 = bp3
      XBA : ORA.b $0A         ; lo = bp2, hi = bp3
      STA.l $7E9010, X
      INC.b $03
      INX : INX
      DEY : BPL .next_row
    TXA : CLC : ADC.w #$0010 : TAX
    LDA.b $03
    DEC.b $0E : BNE .next_tile
  PLA : STA.b $0A
  PLA : STA.b $08
  JML $00D465                 ; SEP #$30 : PLB : RTL
}

pushpc

; LoadFollowerGraphics ($00:D45F): route Impa ($01) to linear RightPal -> OBJ3B.
assert read4($00D45F) == $202940A2 && read2($00D463) == $D5CE, "LoadFollowerGraphics converter call moved"
org $00D45F ; @hook module=Sprites name=Impa_ConvertFollowerGfx kind=jml target=Impa_ConvertFollowerGfx expected_m=16 expected_x=16 protected_size=6
  JML Impa_ConvertFollowerGfx
  NOP #2

; Classic Sheik Blue palette for Impa Follower ($01) & NPC ($76) in unused SP-3[9..15] (OBJ3B).
; Palettes_Load_SpriteMain ($1B:EC9E) loads OBJ3B automatically through LoadDayNightPaletteEffect
; across OW transitions, hole drops, interiors, Day/Night ticks, and the intro sequence.
assert read4($1BD264) == $14A514A5 && read4($1BD268) == $14A514A5 && read4($1BD26C) == $14A514A5 && read2($1BD270) == $14A5, "SpriteMain LW OBJ3B moved"
org $1BD264 ; @hook module=Sprites name=Impa_SheikBluePalLW kind=data protected_size=14
Impa_SheikBluePalLW:
  dw $7FFF, $20FC, $19B7, $471F, $14A5, $7AD1, $5525

assert read4($1BD2DC) == $14A514A5 && read4($1BD2E0) == $14A514A5 && read4($1BD2E4) == $14A514A5 && read2($1BD2E8) == $14A5, "SpriteMain DW OBJ3B moved"
org $1BD2DC ; @hook module=Sprites name=Impa_SheikBluePalDW kind=data protected_size=14
Impa_SheikBluePalDW:
  dw $7FFF, $20FC, $19B7, $471F, $14A5, $7AD1, $5525

; Route Follower $01 (Impa) from OBJ4 ($04) to OBJ3 ($03 -> SP-3[9..15] via RightPal).
assert read1($09A8FA) == $04, "Follower_Draw.palette[$01] moved"
org $09A8FA ; @hook module=Sprites name=Impa_FollowerPaletteRow kind=data protected_size=1
  db $03

; Route Sprite $76 (Beach & Hall of Secrets Impa NPC) from OBJ4 ($49) to OBJ3 ($47).
; SpriteDraw_Maiden EORs attr ($01/$41) with SprOamProp -> ($47 ^ $01) & $0E = $06 (OBJ3).
; Crystal Maidens ($B6) keep their own $0DB359[$B6] entry ($58) untouched.
assert read1($0DB359+$76) == $49, "SpriteProperties_oam[$76] moved"
org $0DB359+$76 ; @hook module=Sprites name=Impa_NpcPaletteRow kind=data protected_size=1
  db $47

; Zelda_AtSanctuary
org $05EE46 : JSL Impa_SetSpawnPointFlag ; @hook module=Sprites name=Impa_SetSpawnPointFlag kind=jsl target=Impa_SetSpawnPointFlag

; TODO: Figure out what to do with this
org $05EBCF : LDA $7EF359 : CMP.b #$05

; Module15_0C
; Change overlay that Impa activates after intro
org $029E2E : LDA.l $7EF2A3 : ORA.b #$20 : STA.l $7EF2A3

; Prevent Impa from setting spawn point
org $05ED43
Zelda_BecomeFollower:
STZ.w $02E4
LDA.b #$00 : STA.l $7EF3C8

org $05ED63 : NOP #5

; Prevent Impa from changing the song
org $05ED10
Zelda_ApproachHero:
  NOP #5

pullpc

; Position-triggered follower hints (default off; see Util/macros.asm).
  incsrc "impa_hints.asm"

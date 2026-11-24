; =========================================================
; Goron NPCs (Kalyxo & Eon Abyss Variants)
;
; NARRATIVE ROLE: Dual-world Goron NPCs. In Kalyxo (Light World), Gorons
;   guard the mines and require Rock Meat trade to open access. In the
;   Eon Abyss (Dark World), the Eon Gorons give Shrine of Power hints
;   (beat 19; decisions.org "Beat sheet crux 5").
;
; TERMINOLOGY: "Goron" = Goron
;   - "Kalyxo Goron" - Light World variant, mine guards
;   - "Eon Goron" - Dark World variant (Shrine of Power hints)
;
; CONTEXT-DEPENDENT BEHAVIOR:
;   - WORLDFLAG = 0 (Kalyxo): Uses KalyxoGoron_Draw, Rock Meat quest
;   - WORLDFLAG = 1 (Eon Abyss): Uses EonGoron_Draw, lore dialogue
;
; STATES (Kalyxo):
;   0: Main - Check Rock Meat, show appropriate message
;   1: OpenMines - Animation, set flag $04C6
;   2: MinesOpened - Post-quest idle
;
; STATES (Eon Abyss):
;   3: Main - Default dialogue (0x1B0)
;   4: Sing - Singing animation, area 0x55 (0x1B2)
;   5: Punch - Punching animation (0x1B1)
;
; MESSAGES:
;   0x1A7 - Kalyxo: No Rock Meat ("We're hungry...")
;   0x1A8 - Kalyxo: Some Rock Meat (1-4 pieces)
;   0x1A9 - Kalyxo: Enough Rock Meat (5+), opens mines
;   0x1B0 - Eon: Default lore dialogue
;   0x1B1 - Eon: Punch animation dialogue
;   0x1B2 - Eon: Singing dialogue (area 0x55)
;
; FLAGS READ:
;   WORLDFLAG - Determines Kalyxo vs Eon variant
;   AreaIndex - Special behavior at 0x55 (singing)
;   RockMeat - Trade item count (0-5+)
;   $7EF280,X - Room flag check for mines state
;
; FLAGS WRITTEN:
;   $04C6 = 4 - Triggers mine opening sequence
;
; RELATED:
;   - Sprites/Objects/collectible.asm (Rock Meat pickup)
;   - goron_mines (D6 dungeon)
;   - Docs/Planning/Status/decisions.org (story rulings)
; =========================================================

!SPRID              = $F2
!NbrTiles           = 05  ; Max 5 Punching Goron OAM slots (2x2 body + rock dust; shadow is +1); Prep trims LW=4 / DW=2
!Harmless           = 01  ; 00 = Sprite is Harmful,  01 = Sprite is Harmless
!HVelocity          = 00  ; Is your sprite going super fast? put 01 if it is
!Health             = 00  ; Number of Health the sprite have
!Damage             = 00  ; (08 is a whole heart), 04 is half heart
!DeathAnimation     = 00  ; 00 = normal death, 01 = no death animation
!ImperviousAll      = 00  ; 00 = Can be attack, 01 = attack will clink on it
!SmallShadow        = 00  ; 01 = small shadow, 00 = no shadow
!Shadow             = 00  ; 00 = don't draw shadow, 01 = draw a shadow
!Palette            = 00  ; Unused in this template (can be 0 to 7)
!Hitbox             = 02  ; 00 to 31, can be viewed in sprite draw tool
!Persist            = 00  ; 01 = your sprite continue to live offscreen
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

%Set_Sprite_Properties(Sprite_Goron_Prep, Sprite_Goron_Long)

Sprite_Goron_Long:
{
  PHB : PHK : PLB
  JSL D6ChuActor_IsRoom : BCS .kalyxo
  if defined("GORON_CAST_NMI_UPLOAD")
    JSL GoronCast_IsD6CrewRoom : BCS .kalyxo
  endif
  LDA.w SprSubtype, X : CMP.b #$02 : BNE .not_punch_sub
    JSL PunchGoron_EnsureVram
    JSL PunchGoron_Draw
    JMP +
  .not_punch_sub
  if defined("GORON_CAST_NMI_UPLOAD")
    LDA.w SprSubtype, X : CMP.b #$03 : BCC .not_cast_sub
    CMP.b #$08 : BCS .not_cast_sub
      JSL GoronCast_LongHook
      PLB
      RTL
    .not_cast_sub
  endif
  LDA.w WORLDFLAG : BEQ .kalyxo
    JSR Sprite_EonGoron_Draw
    JMP +
  .kalyxo
  JSR Sprite_KalyxoGoron_Draw
  +
  BCS + : JSL Sprite_DrawShadow : +
  JSL Sprite_CheckActive : BCC .SpriteIsNotActive
    JSR Sprite_Goron_Main
  .SpriteIsNotActive
  PLB
  RTL
}

Sprite_Goron_Prep:
{
  PHB : PHK : PLB
  JSL D6ChuActor_IsLoadedRoom : BCS .d6_crew_prep
  if defined("GORON_CAST_NMI_UPLOAD")
    JSL GoronCast_IsD6CrewLoadedRoom : BCS .d6_crew_prep
  endif
  BRA .ordinary_prep
  .d6_crew_prep
    LDA.b #$04 : JSR Goron_SetOamSlots
    LDA.w $0E60,X : ORA.b #$40 : STA.w $0E60,X
    LDA.w SprDefl,X : ORA.b #$80 : STA.w SprDefl,X
    LDA.w $0F60,X : ORA.b #$20 : STA.w $0F60,X
    STZ.w SprAction,X
    STZ.w SprFrame,X
    STZ.w SprMiscC,X
    PLB : RTL
  .ordinary_prep
  if defined("GORON_CAST_NMI_UPLOAD")
    LDA.w SprSubtype, X : CMP.b #$02 : BEQ .do_punch_prep
    JSL GoronCast_PrepHook : BCC .not_cast_prep
      PLB : RTL
    .not_cast_prep
    ; OW selector can resolve an unlisted OW $F2 into Subtype 2 (Punching Trainer)
    LDA.w SprSubtype, X : CMP.b #$02 : BNE .not_punch_prep
  else
    LDA.w SprSubtype, X : CMP.b #$02 : BNE .not_punch_prep
  endif
  .do_punch_prep
    LDA.b #$05 : JSR Goron_SetOamSlots
    STZ.w SprMiscA, X
    STZ.w SprFrame, X
    LDA.b #$06 : STA.w SprAction, X
    JSL PunchGoron_EnsureVram
    PLB : RTL
  .not_punch_prep
  LDA.w WORLDFLAG : BEQ +
    LDA.b #$02 : JSR Goron_SetOamSlots
    LDA.w AreaIndex : CMP.b #$55 : BNE .not_sing
      LDA.b #$04 : STA.w SprAction, X
      JMP ++
    .not_sing
    ; Lupo Mountain ($5E) north Goron (SprYH < $07) owns the post-rescue
    ; Broken Greatblade gift (HeavySword_LupoGoronTalk) — always start in
    ; Action 3 (EonGoron_Main) so the gift check never randomly skips!
    CMP.b #$5E : BNE .eon_rand
    LDA.w SprYH, X : CMP.b #$07 : BCS .eon_rand
      LDA.b #$03 : STA.w SprAction, X
      JMP ++
    .eon_rand
    JSL GetRandomInt : AND.b #$01 : BEQ .rand
      LDA.b #$05 : STA.w SprAction, X
      JMP ++
    .rand
    LDA.b #$03 : STA.w SprAction, X
    JMP ++
  +
  LDA.b #$04 : JSR Goron_SetOamSlots
  STZ.w SprMiscC, X
  STZ.w SprMiscD, X
  PHX
  LDX $8A
  if !SPECIAL_OVERWORLD_NATIVE == 1
  JSL Lyra_TailEvent_Load
  else
  LDA.l $7EF280, X
  endif
  AND.b #$20
  BNE +++
    PLX
    STZ.w SprAction, X
  ++
  PLB
  RTL
  +++
  PLX
  LDA.b #$02 : STA.w SprAction, X
  PLB
  RTL
}

; Set exact per-variant OAM slot count in $0E40,X (preserving top 3 flags $E0):
;   EonGoron (DW) = 2, KalyxoGoron (LW/D6) = 4, PunchingGoron (Sub 2) = 5.
Goron_SetOamSlots:
{
  STA.b $00
  LDA.w SprNbrOAM, X : AND.b #$E0 : ORA.b $00 : STA.w SprNbrOAM, X
  RTS
}

Sprite_Goron_Main:
{
  JSL Sprite_PlayerCantPassThrough
  if defined("GORON_CAST_NMI_UPLOAD")
    JSL D6ChuActor_IsRoom : BCS .d6_crew_action
    JSL GoronCast_IsD6CrewRoom : BCC .ordinary_action
  .d6_crew_action
    JSL GoronCast_D6CrewMainHook
    RTS
  else
    JSL D6ChuActor_IsRoom : BCC .ordinary_action
      STZ.w SprFrame,X
      STZ.w SprMiscC,X
      RTS
  endif
  .ordinary_action

  LDA.w SprAction, X
  JSL JumpTableLocal

  dw KalyxoGoron_Main
  dw KalyxoGoron_OpenMines
  dw KalyxoGoron_MinesOpened
  dw EonGoron_Main
  dw EonGoron_Sing
  dw EonGoron_Punch
  dw KalyxoGoron_Punching

  KalyxoGoron_Main:
  {
    STZ.w SprFrame, X
    LDA.l RockMeat : BEQ .zero_meat
    CMP.b #$05 : BCC .some_meat
      ; 5+ Rock Meat: excited joyful cheer hop (2px every 8f)!
      LDA.b $1A : LSR #3 : AND.b #$01 : ASL A : STA.w SprMiscC, X
      %ShowSolicitedMessage($01A9) : BCC .done
        INC.w SprAction, X
    .done
      RTS
    .zero_meat
    ; 0 Rock Meat: slow hungry breathe bob (1px every 32f)
    LDA.b $1A : LSR #5 : AND.b #$01 : STA.w SprMiscC, X
    %ShowSolicitedMessage($01A7)
    RTS
    .some_meat
    ; 1-4 Rock Meat: eager faster bob (1px every 16f)
    LDA.b $1A : LSR #4 : AND.b #$01 : STA.w SprMiscC, X
    %ShowSolicitedMessage($01A8)
    RTS
  }

  KalyxoGoron_OpenMines:
  {
    STZ.w SprFrame, X
    LDA.b #$02 : STA.w SprMiscC, X
    LDA.b #$50 : STA.w SprMiscD, X ; 80f joyful celebration hop while mines open
    LDA.b #$04 : STA $04C6
    INC.w SprAction, X
    RTS
  }

  KalyxoGoron_MinesOpened:
  {
    ; Face Link warmly with celebration cheer while opening, then steady idle bob
    ; and post-open solicited response (never replays $01A9 or re-triggers $04C6).
    STZ.w SprFrame, X
    LDA.w SprMiscD, X : BEQ .post_idle
      DEC A : STA.w SprMiscD, X
      LDA.b $1A : LSR #2 : AND.b #$01 : ASL A : STA.w SprMiscC, X
      RTS
    .post_idle
    LDA.b $1A : LSR #5 : AND.b #$01 : STA.w SprMiscC, X
    if defined("GORON_CAST_NMI_UPLOAD")
      JSL GoronCast_OutsideMinesTalk
    else
      %ShowSolicitedMessage($01E2)
    endif
    RTS
  }

  EonGoron_Main:
  {
    %PlayAnimation(0, 1, 10)
    JSL HeavySword_LupoGoronTalk
    RTS
  }

  EonGoron_Sing:
  {
    %PlayAnimation(2, 3, 10)
    %ShowSolicitedMessage($01B2)
    RTS
  }

  EonGoron_Punch:
  {
    %PlayAnimation(4, 5, 10)
    %ShowSolicitedMessage($01B1)
    RTS
  }

  KalyxoGoron_Punching:
  {
    JSL PunchGoron_EnsureVram
    JSL PunchGoron_TickAnim
    if defined("GORON_CAST_NMI_UPLOAD")
      JSL GoronCast_PunchTalkHook
    else
      %ShowSolicitedMessage($01B1)
    endif
    RTS
  }
}

Sprite_KalyxoGoron_Draw:
{
  JSL Sprite_PrepOamCoord : BCC .draw_on_screen
    SEC
    RTS
  .draw_on_screen
  JSL Sprite_OAM_AllocateDeferToPlayer

  ; Apply vertical idle/cheer lift (SprMiscC, X = 0..2 px upward) without
  ; disturbing grounded $02/$03 so Sprite_DrawShadow never jitters!
  LDA.b $02 : PHA
  LDA.b $03 : PHA
  LDA.w SprMiscC, X : BEQ .no_bob
    REP #$20
    AND.w #$00FF
    EOR.w #$FFFF : INC A
    CLC : ADC.b $02 : STA.b $02
    SEP #$20
  .no_bob

  LDA $0DC0, X : CLC : ADC $0D90, X : TAY;Animation Frame
  LDA .start_index, Y : STA $06


  PHX
  LDX .nbr_of_tiles, Y ;amount of tiles -1
  LDY.b #$00
  .nextTile

  PHX ; Save current Tile Index?

  TXA : CLC : ADC $06 ; Add Animation Index Offset

  PHA ; Keep the value with animation index offset?

  ASL A : TAX

  REP #$20

  LDA $00 : CLC : ADC .x_offsets, X : STA ($90), Y
  AND.w #$0100 : STA $0E
  INY
  LDA $02 : CLC : ADC .y_offsets, X : STA ($90), Y
  CLC : ADC #$0010 : CMP.w #$0100
  SEP #$20
  BCC .on_screen_y

  LDA.b #$F0 : STA ($90), Y ;Put the sprite out of the way
  STA $0E
  .on_screen_y

  PLX ; Pullback Animation Index Offset (without the *2 not 16bit anymore)
  INY
  LDA .chr, X : STA ($90), Y
  INY
  LDA .properties, X : STA ($90), Y

  PHY

  TYA : LSR #2 : TAY

  LDA .sizes, X : ORA $0F : STA ($92), Y ; store size in oam buffer

  PLY : INY

  PLX : DEX : BPL .nextTile

  PLX

  PLA : STA.b $03
  PLA : STA.b $02
  CLC
  RTS

  .start_index
  db $00, $04
  .nbr_of_tiles
  db 3, 3
  .x_offsets
  dw -8, -8, 8, 8
  dw -8, -8, 8, 8
  .y_offsets
  dw -8, 8, -8, 8
  dw -8, 8, -8, 8
  .chr
  db $8C, $AC, $8C, $AC
  db $8A, $AA, $8A, $AA
  .properties
  db $37, $37, $77, $77
  db $37, $37, $77, $77
  .sizes
  db $02, $02, $02, $02
  db $02, $02, $02, $02

}

Sprite_EonGoron_Draw:
{
  JSL Sprite_PrepOamCoord : BCC .draw_on_screen
    SEC
    RTS
  .draw_on_screen
  JSL Sprite_OAM_AllocateDeferToPlayer

  LDA $0DC0, X : CLC : ADC $0D90, X : TAY;Animation Frame
  LDA .start_index, Y : STA $06


  PHX
  LDX .nbr_of_tiles, Y ;amount of tiles -1
  LDY.b #$00
  .nextTile

  PHX ; Save current Tile Index?

  TXA : CLC : ADC $06 ; Add Animation Index Offset

  PHA ; Keep the value with animation index offset?

  ASL A : TAX

  REP #$20

  LDA $00 : CLC : ADC .x_offsets, X : STA ($90), Y
  AND.w #$0100 : STA $0E
  INY
  LDA $02 : CLC : ADC .y_offsets, X : STA ($90), Y
  CLC : ADC #$0010 : CMP.w #$0100
  SEP #$20
  BCC .on_screen_y

  LDA.b #$F0 : STA ($90), Y ;Put the sprite out of the way
  STA $0E
  .on_screen_y

  PLX ; Pullback Animation Index Offset (without the *2 not 16bit anymore)
  INY
  LDA .chr, X : STA ($90), Y
  INY
  LDA .properties, X : STA ($90), Y

  PHY

  TYA : LSR #2 : TAY

  LDA .sizes, X : ORA $0F : STA ($92), Y ; store size in oam buffer

  PLY : INY

  PLX : DEX : BPL .nextTile

  PLX

  CLC
  RTS

  .start_index
  db $00, $01, $02, $03, $04, $06
  .nbr_of_tiles
  db 0, 0, 0, 0, 1, 1
  .x_offsets
  dw 0
  dw 0
  dw 0
  dw 0
  dw 0, 0
  dw 0, 8
  .y_offsets
  dw 0
  dw 0
  dw 0
  dw 0
  dw 0, -8
  dw 0, -8
  .chr
  db $8C
  db $8C
  db $AC
  db $AC
  db $AA, $B9
  db $AA, $B9
  .properties
  db $37
  db $77
  db $37
  db $77
  db $37, $37
  db $77, $77
  .sizes
  db $02
  db $02
  db $02
  db $02
  db $02, $00
  db $02, $00
}

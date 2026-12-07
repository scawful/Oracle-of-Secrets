; =========================================================
; Goron NPCs (Kalyxo & Eon Abyss Variants)
;
; Red Rock: subtype 0 stands beside the open entrance. Actions 0..2
; share his talk routine so earlier loaded sprite states remain valid.
; Eon Abyss: actions 3..5 handle Lupo Mountain villagers, singing and
; punching Gorons. The cook and chief use the feast in eon_goron_feast.asm.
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
  JML .fast|$800000
.fast
  PHB : PHK : PLB
  LDA.b $1B : BEQ .not_d6_room
    JSL D6ChuActor_IsRoom : BCS .kalyxo
    if defined("GORON_CAST_NMI_UPLOAD")
      JSL GoronCast_IsD6CrewRoom : BCS .kalyxo
    endif
  .not_d6_room
  LDA.w SprSubtype, X : CMP.b #$02 : BNE .not_punch_sub
    JSL PunchGoron_EnsureVram
    JSL PunchGoron_Draw
    JMP +
  .not_punch_sub
  if defined("GORON_CAST_NMI_UPLOAD")
    LDA.w SprSubtype, X : CMP.b #$03 : BCC .not_cast_sub
    CMP.b #$08 : BCS .not_cast_sub
      JSL GoronCast_LongHook|$800000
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
    JSL GoronCast_PrepHook|$800000 : BCC .not_cast_prep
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
    JSL EonGoron_LupoRole : NOP : BEQ .eon_rand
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
  LDA.b #$02 : STA.w SprAction, X
  ++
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
  ; Proximity fast-reject before Bank $1E barrier check (>32px away -> no contact).
  REP #$20
  LDA.b $22 : SEC : SBC.w SprCachedX : CLC : ADC.w #$0020 : CMP.w #$0040 : BCS .skip_barrier
  LDA.b $20 : SEC : SBC.w SprCachedY : CLC : ADC.w #$0020 : CMP.w #$0040 : BCS .skip_barrier
  SEP #$20
  JSL Sprite_PlayerCantPassThrough
  BRA .after_barrier
.skip_barrier
  SEP #$20
.after_barrier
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

  ; Older in-room states may still carry either of the two former gate actions.
  dw KalyxoGoron_Foreman
  dw KalyxoGoron_Foreman
  dw KalyxoGoron_Foreman
  dw EonGoron_Main
  dw EonGoron_Sing
  dw EonGoron_Punch
  dw KalyxoGoron_Punching

  KalyxoGoron_Foreman:
  {
    STZ.w SprFrame, X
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

  ; Fast interior 4-tile emit when strictly on-screen (8<=sx<=232, 8<=sy<=215).
  REP #$20
  LDA.b $00 : SEC : SBC.w #$0008 : CMP.w #$00E1 : BCS .slow_oam_sep
  LDA.b $02 : SEC : SBC.w #$0008 : CMP.w #$00D0 : BCS .slow_oam_sep
  SEP #$20
  PHX
  LDA.b $06 : CLC : ADC.b #$03 : TAX
  LDY.b #$00
  LDA.b #$03 : STA.b $08
.fast_kalyxo
  LDA.b $00 : CLC : ADC.w .fast_dx, X : STA ($90), Y : INY
  LDA.b $02 : CLC : ADC.w .fast_dy, X : STA ($90), Y : INY
  LDA.w .chr, X : STA ($90), Y : INY
  LDA.w .properties, X : STA ($90), Y : INY
  DEX : DEC.b $08 : BPL .fast_kalyxo
  REP #$20
  LDA.w #$0202 : LDY.b #$00 : STA ($92), Y : LDY.b #$02 : STA ($92), Y
  SEP #$20
  PLX
  PLA : STA.b $03
  PLA : STA.b $02
  CLC
  RTS
.fast_dx
  db -8, -8, 8, 8, -8, -8, 8, 8
.fast_dy
  db -8, 8, -8, 8, -8, 8, -8, 8

.slow_oam_sep
  SEP #$20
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

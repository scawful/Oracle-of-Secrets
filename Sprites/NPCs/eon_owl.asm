; =========================================================
; Kaepora Gaebora and Eon Owl

!SPRID              = Sprite_EonOwl
!NbrTiles           = 03  ; Number of tiles used in a frame
!Harmless           = 01  ; 00 = Sprite is Harmful,  01 = Sprite is Harmless
!HVelocity          = 00  ; Is your sprite going super fast? put 01 if it is
!Health             = 00  ; Number of Health the sprite have
!Damage             = 00  ; Bump damage class 0-9 ($06F427; harmless sprite)
!DeathAnimation     = 00  ; 00 = normal death, 01 = no death animation
!ImperviousAll      = 00  ; 00 = Can be attack, 01 = attack will clink on it
!SmallShadow        = 00  ; 01 = small shadow, 00 = no shadow
!Shadow             = 00  ; 00 = don't draw shadow, 01 = draw a shadow
!Palette            = 00  ; Unused in this template (can be 0 to 7)
!Hitbox             = 00  ; 00 to 31, can be viewed in sprite draw tool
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
!DeflectProjectiles = 01  ; 01 = Sprite will deflect ALL projectiles
!ImperviousArrow    = 01  ; 01 = Impervious to arrows
!ImpervSwordHammer  = 01  ; 01 = Impervious to sword and hammer attacks
!Boss               = 00  ; 00 = normal sprite, 01 = sprite is a boss

%Set_Sprite_Properties(Sprite_EonOwl_Prep, Sprite_EonOwl_Long)

; Eon Owl talk distance (!ENABLE_EON_OWL_NEAR_TRIGGER): the Owl talks when
; Link is within this many pixels on both axes (16-bit positions).
; scawful 2026-09-26: about 5 tiles. Tune by feel.
!EonOwl_TalkDistance = 80
!EonOwl_ArrivalTalkDistance = $20 ; two tiles; let Link take in the landing
; Arrival map $40 landing spot (scawful 2026-11-22): on top of the statue
; at tile (45,35), the bottom-left of the four statues at the corners of
; the pedestal Link lands on. Y is 10 px above the statue tile so the owl
; perches on it. (Was spot B, tile (44,34).)
!EonOwl_SpotB_X = $02D0 ; pixel 720
!EonOwl_SpotB_Y = $0226 ; pixel 550

; Windmill Owl ($63) approved Text C (scawful 2026-11-29, decisions.org).
!EonOwl_Windmill_AbyssMsg = $0288

Sprite_EonOwl_Long:
{
  PHB : PHK : PLB
  ; Light World map $0E, the church crypt (formerly the Hall of Secrets):
  ; Kaepora teaches the Song of Soaring once Link owns the Ocarina, with no
  ; dungeon gate (scawful 2026-11-28). Link comes here after D2 for the
  ; Lens of Truth. One talk per save (EonOwl_KaeporaTalked); saves that
  ; learned Soaring before that flag existed also skip him.
  LDA.b $8A : CMP.b #$0E : BNE .NotGaebora
     LDA.l Flute : BEQ .Despawn
        LDA.l EonOwlFlags : AND.b #!EonOwl_KaeporaTalked : BNE .Despawn
        LDA.b #$03 : JSL Ocarina_SongLearned_Long : BCS .Despawn
          LDA.b #$01 : STA.w SprSubtype, X
          JSR Sprite_KaeporaGaebora_Draw
          JMP .HandleSprite
  .NotGaebora
  ; Arrival owl is not drawn until it flies in.
  LDA.w SprAction, X : CMP.b #$07 : BEQ .HandleSprite
  JSR Sprite_EonOwl_Draw
  .HandleSprite
  JSL Sprite_CheckActive : BCC .SpriteIsNotActive
    JSR Sprite_EonOwl_Main
  .SpriteIsNotActive
  PLB
  RTL
  .Despawn
  STZ.w SprState, X
  PLB
  RTL
}

; Arrival graphics: preserve the Zora/Master Sword sheets in slots 1-3.
; Area $40 places no Eon Scrub, so replace only slot 0's sheet $16 with the
; existing Eon Owl sheet $42. Area $7A shares spriteset $18 and is untouched.
; All vanilla sprite load paths reach this decompressor, including room exits
; and mosaic transitions. Do not write VRAM from the per-frame sprite draw.

; Called by GfxSheet_GetPtr_SprCA (Core/gfx_sheet_table.asm), the pointer
; lookup in Decompress_sprite_arbitrary, before the lookup.
; Entry: M=8, X=8, Y=sheet, DB=$00, DP destination=$00-$02. Only Y changes.
EonOwl_ArrivalSheet:
{
  TYA : CMP.b #$16 : BNE .check_garrison
  LDA.w $0AA3 : CMP.b #$18 : BNE .check_ow63
  LDA.b $8A : CMP.b #$40 : BNE .original
  LDA.b $00 : BNE .original
  LDA.b $02 : CMP.b #$7E : BEQ .area_buffer
  CMP.b #$7F : BNE .original
  ; Mirror warp converts its temporary $7F4000 buffer directly into VRAM.
  LDA.b $01 : CMP.b #$40 : BNE .original
  BRA .replace
  .area_buffer
  ; Ordinary loads and the post-warp cache reload use $7E7800.
  LDA.b $01 : CMP.b #$78 : BNE .original
  .replace
    LDY.b #$42
    LDA.b #$42 : STA.l $7EC2FC
  .original
  RTL
  .check_garrison
  JML OW3A_CatfishOrGarrisonSheet
  .check_ow63
  ; Uses the 4 former pad bytes to keep later sprite code at exact $37:F283.
  JML EonOwl_SwampSheet
}

; =========================================================

Sprite_EonOwl_Prep:
{
  PHB : PHK : PLB

  STZ.w SprHitbox, X

  LDA.b $8A : CMP.b #$0E : BNE .NotGaebora
    LDA.b #$20 : STA.w SprTimerA, X
    LDA.b #$03 : STA.w SprAction, X
    STZ.w SprMiscB, X ; tellings this screen entry (KaeporaGaebora)
  .NotGaebora
  ; Second Abyss appearance (msg $E6): Forest of Dreams north ($50, scawful
  ; 2026-11-28). Requires Moon Pearl; once per save; hidden once Link has the
  ; sword or while already Minish (!CurrentMask == #$05).
  LDA.w AreaIndex : CMP.b #$50 : BNE .not_intro
    LDA.l MoonPearl : BEQ .hide_intro
    LDA.l Sword : CMP.b #$01 : BCS .hide_intro
    LDA.l EonOwlFlags : AND.b #!EonOwl_SwordTalked : BNE .hide_intro
    LDA.w $02B2 : CMP.b #$05 : BNE .not_intro ; !CurrentMask == Minish
    .hide_intro
      STZ.w SprState, X
  .not_intro
  ; First Abyss appearance: arrival map $40 (sprite $0A placed in the base
  ; ROM; decisions.org "Abyss segment: fix direction"). Before the Pearl
  ; only, and once per save (EonOwl_ArrivalTalked).
  LDA.w AreaIndex : CMP.b #$40 : BNE .not_arrival
    LDA.l MoonPearl : BNE .no_arrival_owl
    LDA.l EonOwlFlags : AND.b #!EonOwl_ArrivalTalked : BNE .no_arrival_owl
      ; Hidden until Link has control on the map, then flies in to spot B.
      LDA.b #$07 : STA.w SprAction, X
      BRA .not_arrival
    .no_arrival_owl
      STZ.w SprState, X
  .not_arrival
  ; Windmill appearance (Abyss large area $63, Yesterwind): Kaepora gives the
  ; Song of Soaring; this Owl then teaches flying to Eon Abyss spots
  ; (scawful 2026-11-28). Shown once Soaring is learned, once per save
  ; (EonOwl_AbyssSoaringTaught). Eon Owl $0A is placed on large area $63 at
  ; tile (44,8), phases 1 and 2 (decisions.org 2026-11-28 item 5, master
  ; 6b337de7c). $8A holds the parent ID of a large area, so this #$63
  ; compare covers all four quadrants $63/$64/$6B/$6C -- the owl physically
  ; stands in quadrant $64.
  LDA.w AreaIndex : CMP.b #$63 : BNE .not_windmill
    LDA.l EonOwlFlags : AND.b #!EonOwl_AbyssSoaringTaught : BNE .no_windmill_owl
    LDA.b #$03 : JSL Ocarina_SongLearned_Long : BCS .not_windmill
    .no_windmill_owl
      STZ.w SprState, X
  .not_windmill : JSL EonOwl_Garrison_Prep
  PLB
  RTL
}

; =========================================================

Sprite_EonOwl_Main:
{
  LDA.w SprAction, X
  JSL   JumpTableLocal

  dw EonOwl_Idle
  dw EonOwl_IntroDialogue
  dw EonOwl_FlyingAway

  dw KaeporaGaebora
  dw KaeporaGaebora_Respond
  dw KaeporaGaebora_FlyAway : dw EonOwl_Garrison

  dw EonOwl_ArrivalWait
  dw EonOwl_ArrivalFlyIn
  dw EonOwl_ArrivalLanded

  EonOwl_Idle:
  {
    %PlayAnimation(0,1,16)
    JSR EonOwl_CarrySetIfLinkFree : BCC .not_too_close
    JSR EonOwl_CarrySetIfLinkNear : BCC .not_too_close
      %GotoAction(1)
    .not_too_close
    RTS
  }

  EonOwl_IntroDialogue:
  {
    %PlayAnimation(0,1,16)
    ; First appearance (arrival map $40): message $1FA points to the Shrine
    ; of Origins. Marked done now, so the Owl does not come back.
    LDA.w AreaIndex : CMP.b #$40 : BNE .not_arrival_owl
      LDA.l EonOwlFlags : ORA.b #!EonOwl_ArrivalTalked : STA.l EonOwlFlags
      %ShowUnconditionalMessage($01FA)
      BRA .message_shown
    .not_arrival_owl
    ; Windmill appearance ($63): unlock Abyss Soaring (no song grant).
    LDA.w AreaIndex : CMP.b #$63 : BNE .not_windmill_owl
      LDA.l EonOwlFlags : ORA.b #!EonOwl_AbyssSoaringTaught : STA.l EonOwlFlags
      ; Windmill Eon Owl approved Text C ($0288, decisions.org 2026-11-29).
      %ShowUnconditionalMessage(!EonOwl_Windmill_AbyssMsg)
      LDA.b #$3E : STA.w $012E ; Centered Song of Soaring sound
      BRA .message_shown
    .not_windmill_owl
    ; Mark the $50 Forest-of-Dreams Owl cue as done now, so leaving during the
    ; fly-away does not bring the Owl back. Msg $E6 text is dialogue-gated.
    LDA.w AreaIndex : CMP.b #$50 : BNE .not_maku_owl
      LDA.l EonOwlFlags : ORA.b #!EonOwl_SwordTalked : STA.l EonOwlFlags
    .not_maku_owl
    %ShowUnconditionalMessage($00E6)
    .message_shown
    LDA.b #$C0 : STA.w SprTimerA, X
    %GotoAction(2)
    RTS
  }

  EonOwl_FlyingAway:
  {
    %PlayAnimation(2,3,10)
    LDA.b #$F8 : STA.w SprYSpeed, X
    JSL   Sprite_Move

    LDA.w SprTimerA, X : CMP.b #$80 : BNE +
      LDA.b #$40 : STA.w SprXSpeed, X
    +

    LDA.w SprTimerA, X : BNE .not_done
      STZ.w SprState, X
    .not_done

    RTS
  }

  ; 0x03 - Kaepora Gaebora
  KaeporaGaebora:
  {
    %PlayAnimation(0,0,1)
    ; Tester 2026-12-09 (b95): each "Nope, tell me again" reopened $146 after
    ; one frame of control, so Link crept 1-2 px per box; at the door the box
    ; opened during the entry spotlight (module $0F) and the game hit BRK.
    ; Talk only in normal overworld play, and at most twice per screen entry
    ; (the telling and one retelling); then wait silently for the next entry.
    JSR EonOwl_CarrySetIfLinkFree : BCC .not_ready
    LDA.w SprMiscB, X : CMP.b #$02 : BCS .not_ready
    JSR EonOwl_DistToPlayer : CMP.b #$50 : BCC .not_ready
      LDA.w SprTimerA, X : BNE .not_ready
        INC.w SprMiscB, X
        %ShowUnconditionalMessage($146)
        %GotoAction(4)
    .not_ready
    RTS
  }

  KaeporaGaebora_Respond:
  {
    LDA $1CE8 : BNE .player_said_no
      %GotoAction(3)
      RTS
    .player_said_no
    %GotoAction(5)
    LDA.b #$60 : STA.w SprTimerA, X
    LDA.l EonOwlFlags : ORA.b #!EonOwl_KaeporaTalked : STA.l EonOwlFlags
if defined("OCARINA_SONGS_ENGINE_INCLUDED")
    LDA.b #$03 : JSL Ocarina_GrantSong_Long
else
    LDA.b #$04 : STA.l $7EF34C
endif
    LDA.b #$3E : STA.w $012E ; Centered Song of Soaring learned sound
    RTS
  }

  FlyAwaySpeed = 10
  KaeporaGaebora_FlyAway:
  {
    LDA.b #-FlyAwaySpeed : STA.w SprYSpeed, X
    JSL Sprite_Move
    LDA.w SprTimerA, X : BNE .not_ready
      STZ.w SprState, X
    .not_ready
    RTS
  }

  ; 0x07 - Arrival (map $40), hidden. The warp hands control to module $09
  ; after any arrival text, so the first active frame in module $09 is the
  ; cue. Start 32 px left of the camera. (0x06 is EonOwl_Garrison.)
  EonOwl_ArrivalWait:
  {
    LDA.b $10 : CMP.b #$09 : BNE .wait
      REP #$20
      ; Stay hidden until spot B is on screen (camera X 464-703, Y 336-520),
      ; so the whole descent from the top edge is visible.
      LDA.b $E2 : SEC : SBC.w #!EonOwl_SpotB_X-$F0 : CMP.w #$00F0 : BCS .wait16
      LDA.b $E8 : SEC : SBC.w #!EonOwl_SpotB_Y-$D0 : CMP.w #$00B9 : BCS .wait16
      ; Start above the top screen edge, a little left of spot B.
      LDA.w #!EonOwl_SpotB_X-$20
      SEP #$20
      STA.w SprX, X : XBA : STA.w SprXH, X
      REP #$20
      LDA.b $E8 : SEC : SBC.w #$0020
      SEP #$20
      STA.w SprY, X : XBA : STA.w SprYH, X
      LDA.b #$07 : STA.w SprXSpeed, X
      LDA.b #$18 : STA.w SprYSpeed, X
      LDA.b #$02 : STA.w SprFrame, X
      %GotoAction(8)
    .wait16
    SEP #$20
    .wait
    RTS
  }

  ; 0x08 - Swoop down from above the screen onto spot B, then land.
  EonOwl_ArrivalFlyIn:
  {
    %PlayAnimation(2,3,10)
    JSL Sprite_Move

    LDA.w SprY, X : STA.b $00
    LDA.w SprYH, X : STA.b $01
    REP #$20
    LDA.b $00 : CMP.w #!EonOwl_SpotB_Y
    SEP #$20
    BCC .y_above
      STZ.w SprYSpeed, X
      LDA.b #!EonOwl_SpotB_Y&$FF : STA.w SprY, X
      LDA.b #!EonOwl_SpotB_Y>>8 : STA.w SprYH, X
    .y_above

    LDA.w SprX, X : STA.b $00
    LDA.w SprXH, X : STA.b $01
    REP #$20
    LDA.b $00 : CMP.w #!EonOwl_SpotB_X
    SEP #$20
    BCC .flying
      LDA.b #!EonOwl_SpotB_X&$FF : STA.w SprX, X
      LDA.b #!EonOwl_SpotB_X>>8 : STA.w SprXH, X
      STZ.w SprXSpeed, X
      ; X may finish first on re-entry. Keep descending until Y is clamped.
      LDA.w SprYSpeed, X : BNE .flying
      STZ.w SprFrame, X
      LDA.b #$20 : STA.w SprTimerA, X
      %GotoAction(9)
    .flying
    RTS
  }

  ; 0x09 - Landed: a short pause, then $1FA by itself (no near trigger).
  EonOwl_ArrivalLanded:
  {
    %PlayAnimation(0,1,16)
    LDA.w SprTimerA, X : BNE .wait
      %GotoAction(1)
    .wait
    RTS
  }
}

; Carry set only in normal overworld play (module $09, submodule $00). A box
; opened in any other module (door spotlight $0F, area load, transition)
; returns to a broken module state; from $0F it crashed the game.
; M=8, keeps X.
EonOwl_CarrySetIfLinkFree:
{
  LDA.b $10 : CMP.b #$09 : BNE .busy
  LDA.b $11 : BNE .busy
    SEC
    RTS
  .busy
  CLC
  RTS
}

; Carry set when Link is within !EonOwl_TalkDistance px of the Owl on both
; axes. GetDistance8bit_Long uses only the low position bytes, so it fired
; from 248 px away (playtest: the Owl talked on area entry).
; M=8, X=8 (sprite index), keeps X. Uses $00-$03.
EonOwl_CarrySetIfLinkNear:
{
  LDA.w SprX, X : STA.b $00
  LDA.w SprXH, X : STA.b $01
  LDA.w SprY, X : STA.b $02
  LDA.w SprYH, X : STA.b $03
  REP #$20
  LDA.w #!EonOwl_TalkDistance : STA.b $04
  LDA.b $8A : AND.w #$00FF : CMP.w #$0040 : BNE .distance_ready
    LDA.w #!EonOwl_ArrivalTalkDistance : STA.b $04
  .distance_ready
  LDA.b $22 : SEC : SBC.b $00 : BPL +
    EOR.w #$FFFF : INC A
  +
  CMP.b $04 : BCS .far
  LDA.b $20 : SEC : SBC.b $02 : BPL +
    EOR.w #$FFFF : INC A
  +
  CMP.b $04 : BCS .far
    SEP #$20
    SEC
    RTS
  .far
  SEP #$20
  CLC
  RTS
}

; =========================================================

Sprite_EonOwl_Draw:
{
  JSL Sprite_PrepOamCoord : BCC .draw_on_screen
    RTS
  .draw_on_screen
  JSL Sprite_OAM_AllocateDeferToPlayer

  LDA.w SprFrame,     X : TAY     ;Animation Frame
  LDA   .start_index, Y : STA $06

  PHX
  LDX   .nbr_of_tiles, Y ;amount of tiles -1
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
  CLC   : ADC #$0010 : CMP.w #$0100
  SEP   #$20
  BCC   .on_screen_y

  LDA.b #$F0 : STA ($90), Y ;Put the sprite out of the way
  STA   $0E
  .on_screen_y

  PLX ; Pullback Animation Index Offset (without the *2 not 16bit anymore)
  INY
  LDA.w AreaIndex : CMP.b #$40 : BEQ .check_slot0_18
  CMP.b #$63 : BNE .usual_sheet
  LDA.w $0AA3 : CMP.b #$16 : BEQ .use_slot0
  BRA .usual_sheet
  .check_slot0_18
  LDA.w $0AA3 : CMP.b #$18 : BNE .usual_sheet
  .use_slot0
    LDA .chr, X : AND.b #$3F ; arrival/$63 sheet $42 is in slot 0, not slot 3
    BRA .store_chr
  .usual_sheet
  LDA .chr, X
  .store_chr
  STA ($90), Y
  INY
  LDA .properties, X : STA ($90), Y

  PHY
  TYA : LSR #2 : TAY
  LDA .sizes, X : ORA $0F : STA ($92), Y ; store size in oam buffer
  PLY : INY
  PLX : DEX : BPL .nextTile

  PLX

  RTS

  .start_index
  db $00, $04, $06, $08
  .nbr_of_tiles
  db 3, 1, 1, 1
  .x_offsets
  dw 0, 0, 8, 8
  dw 8, -8
  dw -8, 8
  dw 8, -8
  .y_offsets
  dw 0, 8, 0, 8
  dw 0, 0
  dw 0, 0
  dw 0, 0
  .chr
  db $C2, $D2, $C2, $D2
  db $C3, $C3
  db $C7, $C7
  db $C9, $C9
  .properties
  db $37, $37, $77, $77
  db $37, $77
  db $37, $77
  db $37, $77
  .sizes
  db $00, $00, $00, $00
  db $02, $02
  db $02, $02
  db $02, $02
}

Sprite_KaeporaGaebora_Draw:
{
  JSL Sprite_PrepOamCoord : BCC .draw_on_screen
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

  RTS

  .start_index
  db $00
  .nbr_of_tiles
  db 3
  .x_offsets
  dw -8, -8, 8, 8
  .y_offsets
  dw 0, -16, 0, -16
  .chr
  db $AE, $8E, $AE, $8E
  .properties
  db $3B, $3B, $7B, $7B
  .sizes
  db $02, $02, $02, $02
}

  EonOwl_Garrison:
  {
    %PlayAnimation(0,1,16)
    JSL EonOwl_Garrison_Main
    RTS
  }

; 16-bit clamped Manhattan distance: A = min($FF, |SprX16 - POSX16| + |SprY16 - POSY16|).
EonOwl_DistToPlayer:
{
  LDA.w SprXH, X : XBA : LDA.w SprX, X
  REP #$20
  SEC : SBC.b POSX
  BPL +
    EOR.w #$FFFF : INC A
  +
  CMP.w #$0100 : BCS .far_ff
  STA.b $00
  SEP #$20
  LDA.w SprYH, X : XBA : LDA.w SprY, X
  REP #$20
  SEC : SBC.b POSY
  BPL +
    EOR.w #$FFFF : INC A
  +
  CLC : ADC.b $00
  CMP.w #$0100 : BCC .ok
  .far_ff
    LDA.w #$00FF
  .ok
  SEP #$20
  RTS
}

; =========================================================
; Garrison Owl ($8B) Bank $6A Helpers (decisions.org:280-302)
; =========================================================
!EonOwl_Garrison_SoaringMsg     = $0287 ; Approved Garrison Owl Text A (scawful 2026-11-15, decisions.org)
!EonOwl_Garrison_NeedSoaringMsg = $00E6 ; placeholder until Garrison pre-Soaring hint is bound

pushpc
org $6A9100
; Called from Sprite_EonOwl_Prep (.not_arrival), M=8, X=8, DB=$37.
EonOwl_Garrison_Prep:
{
  LDA.b $8A : CMP.b #$8B : BEQ .is_garrison
  CMP.b #$83 : BNE .not_garrison
.is_garrison
  LDA.b #$06 : STA.w SprAction, X
.not_garrison
  RTL
}

; Called from EonOwl_Garrison (SprAction 6), M=8, X=8, X=sprite slot.
; Grants SkySoaringLearned ($7EF3B2 = $A5) when the Song of Soaring is
; learned (Ocarina_SongLearned, song 3), with NO Sword Lv4 guard.
EonOwl_Garrison_Main:
{
  LDA.b $8A : CMP.b #$8B : BEQ .area_ok
  CMP.b #$83 : BNE .done
  ; Both $8A and $040A hold parent $83. $0700 is the world-local cell * 2.
  LDA.w $0700 : CMP.b #$16 : BNE .done ; lower $8B only (upper $83 = $06)
.area_ok
if defined("OCARINA_SONGS_ENGINE_INCLUDED")
  LDA.b #$03 : JSL Ocarina_SongLearned_Bank6A : BCC .need_soaring
else
  LDA.l Flute : CMP.b #$04 : BCC .need_soaring
endif
  LDY.b #(!EonOwl_Garrison_SoaringMsg>>8)
  LDA.b #(!EonOwl_Garrison_SoaringMsg&$FF)
  JSL Sprite_ShowSolicitedMessage
  BCC .done
    JSL SkyWatchLog_GrantFromGarrisonOwl
  RTL
.need_soaring
  LDY.b #(!EonOwl_Garrison_NeedSoaringMsg>>8)
  LDA.b #(!EonOwl_Garrison_NeedSoaringMsg&$FF)
  JSL Sprite_ShowSolicitedMessage
.done
  RTL
}

; OW $83/$8B Garrison Owl sheet override (M=8, X=8, DB=$00, A=Y=sheet):
; Swaps spriteset $0E Slot 3 sheet $44 -> $42 (Eon Owl) ONLY on OW $83/$8B.
EonOwl_GarrisonSheet:
{
  CMP.b #$44 : BNE .original
  LDA.w $0AA3 : CMP.b #$0E : BNE .original
  LDA.b $8A : CMP.b #$83 : BEQ .replace
  CMP.b #$8B : BNE .original
.replace
  LDY.b #$42
  LDA.b #$42 : STA.l $7EC2FF
.original
  RTL
}
assert pc() <= $6A9160, "EonOwl Bank $6A slice exceeded $6A9100-$6A915F"
pullpc

; OW $63 Swamp Windmill Owl sheet override (M=8, X=8, DB=$00, A=Y=sheet=$16):
; Swaps spriteset $16 Slot 0 sheet $16 -> $42 (Eon Owl) ONLY on OW $63,
; preserving Slot 3 ($8C) for SeaUrchin/Raven.
EonOwl_SwampSheet:
{
  LDA.w $0AA3 : CMP.b #$16 : BNE .original
  LDA.b $8A : CMP.b #$63 : BNE .original
  LDA.b $00 : BNE .original
  LDA.b $02 : CMP.b #$7E : BEQ .area_buffer
  CMP.b #$7F : BNE .original
  LDA.b $01 : CMP.b #$40 : BNE .original
  BRA .replace
.area_buffer
  LDA.b $01 : CMP.b #$78 : BNE .original
.replace
  LDY.b #$42
  LDA.b #$42 : STA.l $7EC2FC
.original
  RTL
}

; OW $3A ph2 Catfish sheet override (M=8, X=8, DB=$00, A=Y=sheet):
; Swaps spriteset $04 Slot 2 sheet $0C ($7F) -> $38 ($AB, Catfish) ONLY on
; OW $3A (Catfish Island), preserving Slot 3 ($84) for FireBallZora/Crab
; and leaving ph0 ($00) / ph1 ($1B) untouched. Chains to EonOwl_GarrisonSheet.
OW3A_CatfishOrGarrisonSheet:
{
  CMP.b #$0C : BNE .garrison
  LDA.w $0AA3 : CMP.b #$04 : BNE .original
  LDA.b $8A : CMP.b #$3A : BNE .original
  LDY.b #$38
  LDA.b #$38 : STA.l $7EC2FE
.original
  RTL
.garrison
  JML EonOwl_GarrisonSheet
}

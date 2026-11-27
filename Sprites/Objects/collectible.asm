; =========================================================
; Collectible Sprites 
; (Pineapple, Seashell, Sword/Shield, Rock Meat)

!SPRID              = $52
!NbrTiles           = 04  ; Number of tiles used in a frame
!Harmless           = 01  ; 00 = Sprite is Harmful,  01 = Sprite is Harmless
!HVelocity          = 00  ; Is your sprite going super fast? put 01 if it is
!Health             = 00  ; Number of Health the sprite have
!Damage             = 00  ; (08 is a whole heart), 04 is half heart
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
!DeflectProjectiles = 00  ; 01 = Sprite will deflect ALL projectiles
!ImperviousArrow    = 00  ; 01 = Impervious to arrows
!ImpervSwordHammer  = 00  ; 01 = Impervious to sword and hammer attacks
!Boss               = 00  ; 00 = normal sprite, 01 = sprite is a boss

%Set_Sprite_Properties(Sprite_Collectible_Prep, Sprite_Collectible_Long)

; Abyss intro return home (DW $5A Girl Maku -> LW $2A).
; decisions.org 2026-11-22: Girl Maku sends Link home; sword pickup is items only.
; SprMiscB steps: 0 spin, 1 sword-up, 2 hold, 3 flash, 4 go.
AbyssIntro_VictorySpinLong       = $07A7B0 ; Link_AnimateVictorySpin_long
AbyssIntro_TerminateInteractives = $09AC6B ; Ancilla_TerminateSelectInteractives
!AbyssIntro_CacheRoom = $0150              ; any room $0128-$017F (not an entrance)
; Legacy aliases (mid-warp SprAction 4..8 still reach the shared engine).
SwordWarp_VictorySpinLong       = AbyssIntro_VictorySpinLong
SwordWarp_TerminateInteractives = AbyssIntro_TerminateInteractives
!SwordWarp_CacheRoom = !AbyssIntro_CacheRoom
; Direct ROM entry points for in-scene Fighter Sword + Shield sync on pickup.
!SwordShield_DecompressSwordGfx  = $00D2C8
!SwordShield_DecompressShieldGfx = $00D308
!SwordShield_PalettesLoadSword   = $1BED03

Sprite_Collectible_Long:
{
  PHB : PHK : PLB

  ; The sword is taken: the scene actions (4..8) draw nothing.
  LDA.w SprAction, X : CMP.b #$04 : BCC .do_draw
  CMP.b #$09 : BCC .skip_draw
  .do_draw
  LDA.b $8A : CMP.b #$58 : BNE .not_intro_sword
    JSR Sprite_SwordShield_Draw
    BRA +
  .not_intro_sword
  JSR Collectible_IsRockMeatArea : BCC .not_lupo_mountain
    JSR Sprite_RockSirloin_Draw
    BRA +
  .not_lupo_mountain
  JSR Collectible_IsGustJarArea : BCC .not_gust_jar_area
    JSR Sprite_GustJarPickup_Draw
    BRA +
  .not_gust_jar_area
  JSR Sprite_Pineapple_Draw
  +
  BCS .skip_shadow
    JSL Sprite_DrawShadow
  .skip_shadow
  .skip_draw
  JSL Sprite_CheckActive
  BCC .SpriteIsNotActive

  JSR Sprite_Collectible_Main

  .SpriteIsNotActive
  PLB
  RTL
}

Sprite_Collectible_Prep:
{
  PHB : PHK : PLB

  ; Don't spawn the sword if we have it.
  LDA.b $8A : CMP.b #$58 : BNE .not_intro_sword
    LDA.l $7EF359 : BEQ +
      STZ.w SprState, X
    +
    LDA.b #$02 : STA.w SprAction, X
  .not_intro_sword
  JSR Collectible_IsRockMeatArea : BCC .not_lupo_mountain
    LDA.b #$03 : STA.w SprAction, X
  .not_lupo_mountain
  JSR Collectible_IsGustJarArea : BCC .not_gust_jar_area
    LDA.l SwitchHookOwned : BEQ +
      STZ.w SprState, X
    +
    LDA.b #$09 : STA.w SprAction, X
  .not_gust_jar_area

  PLB
  RTL
}

; Returns C=1 when the current overworld area ($8A) swaps Collectible ($52)
; for the early Lyra Sea Gust Jar pickup (SW $A4 Twin Sandbars).
; Expects 8-bit A; preserves X/Y.
Collectible_IsGustJarArea:
{
  LDA.b $1B : BNE .no
  LDA.b $8A
  CMP.b #$A4 : BEQ .yes
.no
  CLC
  RTS
.yes
  SEC
  RTS
}

; Returns C=1 when the current overworld area ($8A) swaps Pineapple ($52) for
; Rock Meat (Lupo Mountain $5E or Lyra Shrine of Power 64x64 group $B0/$B1/$B8/$B9).
; Expects 8-bit A; preserves X/Y.
Collectible_IsRockMeatArea:
{
  LDA.b $1B : BNE .no
  LDA.b $8A
  CMP.b #$5E : BEQ .yes
  CMP.b #$B0 : BEQ .yes
  CMP.b #$B1 : BEQ .yes
  CMP.b #$B8 : BEQ .yes
  CMP.b #$B9 : BEQ .yes
.no
  CLC
  RTS
.yes
  SEC
  RTS
}

Sprite_Collectible_Main:
{
  LDA.w SprAction, X
  JSL   JumpTableLocal

  dw Pineapple
  dw Seashell
  dw SwordShield
  dw RockSirloin
  dw SwordWarp_Spin       ; 4
  dw SwordWarp_SwordUp    ; 5
  dw SwordWarp_Hold       ; 6
  dw SwordWarp_Flash      ; 7
  dw SwordWarp_Go         ; 8
  dw GustJarPickup        ; 9

  Pineapple:
  {
    JSL Sprite_Move
    JSL Sprite_CheckDamageToPlayer : BCC +
      LDA.l Pineapples : INC A : STA.l Pineapples
      STZ.w SprState, X
    +
    RTS
  }

  Seashell:
  {
    JSL Sprite_Move
    JSL Sprite_CheckDamageToPlayer : BCC +
      LDA.l Seashells : INC A : STA.l Seashells
      STZ.w SprState, X
    +
    RTS
  }

  SwordShield:
  {
    %PlayAnimation(0,0,1)
    JSL Sprite_Move
    JSL Sprite_CheckDamageToPlayer : BCC +
      LDY.b #$00 : STZ $02E9
      JSL Link_ReceiveItem
      JSR SwordShield_SyncEquippedGear
      ; Items only (decisions.org 2026-11-22). Girl Maku on $5A sends Link home.
      STZ.w SprState, X
    +
    RTS
  }

  ; Legacy SprAction 4..8 trampolines (mid-warp saves). SprMiscB owns the step.
  SwordWarp_Spin:
  SwordWarp_SwordUp:
  SwordWarp_Hold:
  SwordWarp_Flash:
  SwordWarp_Go:
  {
    JSL AbyssIntro_ReturnHome_Step
    RTS
  }

  RockSirloin:
  {
    JSL Sprite_Move
    ; Any Glove (decisions.org 2026-11-10: Rock Meat uses the basic Glove;
    ; the Mitt comes after the Meat Feast, so a Mitt gate would lock D6).
    LDA.l $7EF354 : BEQ .do_you_even_lift_bro
      JSL Sprite_CheckDamageToPlayer : BCC +
        JSL ThrownSprite_TileAndSpriteInteraction_long
        LDA.l RockMeat : INC A : STA.l RockMeat
        STZ.w SprState, X
    +
    .do_you_even_lift_bro
    RTS
  }

  ; 9: Early Gust Jar pickup on Lyra Sea SW $A4 Twin Sandbars.
  ; Grants GustJarOwned ($7EF3AE = 1) via SwitchHookReceipt_Id ($4D, msg $021A).
  GustJarPickup:
  {
    JSL Sprite_Move
    JSL Sprite_CheckDamageToPlayer : BCC +
      LDY.b #SwitchHookReceipt_Id : STZ $02E9
      JSL Link_ReceiveItem
      STZ.w SprState, X
    +
    RTS
  }

}

; Sync Fighter Sword + world Shield (DW GBC Wooden Shield / LW Fighter Shield)
; immediately on pickup. AncillaAdd_ItemReceipt ($09:877A) skips Decompress*
; and Palettes_Load_* for ITEMGET $00 ($02D8=$00, $72=$06), which leaves in-scene
; tiles, palette, and SwordStoryBlade stale now that Sprite $52 stays in OW $58.
; Entry: M/X=8, DP=$0000; preserves X/Y/DBR/P.
SwordShield_SyncEquippedGear:
{
  PHP : SEP #$30 : PHB : PHX : PHY
  LDA.b #$00 : PHA : PLB
  JSL !SwordShield_DecompressSwordGfx
  JSL !SwordShield_DecompressShieldGfx
  JSL !SwordShield_PalettesLoadSword
if !DISABLE_ITEMS == 0
  JSL ShieldWorld_SyncBoth
  JSL SwordSlots_Sync
endif
  INC.b $16
  PLY : PLX : PLB : PLP
  RTS
}

; -------------------------------------------------------
; Abyss intro return home (decisions.org 2026-11-22):
; Girl Maku on $5A drives SprMiscB through spin -> sword-up -> hold ->
; white flash -> Module $08 reload onto LW $2A. Shared with any sprite
; slot (Girl Maku $9E or legacy collectible $52). M=8, X=sprite index.
; No vanilla bytes.
; JSL from Girl Maku ($9E) or legacy collectible SprAction 4..8.
; PHB so AbyssIntro_Cache and local code resolve from this bank under any DBR.
AbyssIntro_ReturnHome_Step:
{
  PHB : PHK : PLB
  LDA.w SprMiscB, X
  CMP.b #$01 : BCC .spin
  CMP.b #$02 : BCC .sword_up
  CMP.b #$03 : BCC .hold
  CMP.b #$04 : BCC .flash
  BRL .go

  ; 0: Link spins (Underworld_StartVictorySpin $029C93 without its module).
  .spin
  {
    LDA.b $10 : CMP.b #$09 : BNE .spin_done
    LDA.b $5D : ORA.b $4D : BNE .spin_done
      LDA.b #$01 : STA.w $0FFC
      STZ.w $02E4
      LDA.b #$02 : STA.b $2F
      PHX
      JSL AbyssIntro_VictorySpinLong
      JSL AbyssIntro_TerminateInteractives
      JSL AncillaAdd_VictorySpin
      PLX
      INC.w SprMiscB, X
    .spin_done
    PLB
    RTL
  }

  ; 1: hold the sword up (Underworld_RunVictorySpin $029CAD).
  .sword_up
  {
    LDA.b $5D : BNE .up_done
      LDA.b #$01 : STA.w $02E4
      STA.w $03EF
      STA.w $037B
      LDA.b #$2C : STA.w $012E
      LDA.b #$20 : STA.w SprTimerA, X
      INC.w SprMiscB, X
    .up_done
    PLB
    RTL
  }

  ; 2: hold, then slash + flash.
  .hold
  {
    LDA.w SprTimerA, X : BNE .hold_done
      LDA.b $9A : STA.w SprMiscA, X
      LDA.b #$01 : STA.w $012E
      LDA.b #$20 : STA.w SprTimerA, X
      INC.w SprMiscB, X
    .hold_done
    PLB
    RTL
  }

  ; 3: white ramp on every layer + backdrop.
  .flash
  {
    LDA.b #$20 : SEC : SBC.w SprTimerA, X : CMP.b #$20 : BCC +
      LDA.b #$1F
    +
    STA.b $00
    LDA.b #$3F : STA.b $9A
    LDA.b $00 : ORA.b #$20 : STA.b $9C
    LDA.b $00 : ORA.b #$40 : STA.b $9D
    LDA.b $00 : ORA.b #$80 : STA.b $9E
    LDA.w SprTimerA, X : BNE .flash_done
      LDA.b #$08 : STA.w SprTimerA, X
      INC.w SprMiscB, X
    .flash_done
    PLB
    RTL
  }

  ; 4: Module $08 cache-room load onto LW $2A.
  .go
  {
    LDA.w SprTimerA, X : BEQ .do_go
      PLB
      RTL
    .do_go
    PHX
    REP #$20
    LDX.b #$30
    .copy
      LDA.l AbyssIntro_Cache, X : STA.l $7EC140, X
    DEX #2 : BPL .copy
    STZ.w $0696
    STZ.w $0698
    LDA.w #!AbyssIntro_CacheRoom : STA.b $A0
    SEP #$20
    PLX

    ; SavedWorld = $00 unlocks respawn lock + Part0Storm_EndIfBackOnKalyxo.
    LDA.b #$00 : STA.l SavedWorld
    STZ.w $0FFF
    LDA.w $02B2 : CMP.b #$06 : BNE .not_gbc
      LDA.b #$10 : STA.b $BC
      STZ.w $02B2
    .not_gbc

    STZ.w $03EF
    STZ.w $02E4
    STZ.w $037B
    STZ.w $0FFC
    LDA.w SprMiscA, X : STA.b $9A
    LDA.b #$20 : STA.b $9C
    LDA.b #$40 : STA.b $9D
    LDA.b #$80 : STA.b $9E

    STZ.w $010A
    STZ.w $04AA
    LDA.b #$80 : STA.b $13
    STZ.b $9B
    STZ.b $11
    STZ.b $B0
    LDA.b #$08 : STA.b $10
    STZ.w SprState, X
    PLB
    RTL
  }
}

; Overworld cache image ($7EC140-$7EC171, LoadCachedEntranceProperties
; $02E5D4) for the arrival on LW $2A: Link at X $0530, Y $0AB0 (the old DW
; $6A pad spot); the house-exit walk then steps him ~19 px down the path.
; Scroll/trigger/VRAM words follow the ZScream exit formula
; (scroll = pos - 120/80, trigger = pos + 7/31); camera bounds and $0AA0-3
; as read in play on $2A (b29 flags, 2026-09-27). Recapture if $2A's size,
; graphics or palette change.
AbyssIntro_Cache:
SwordWarp_Cache:
  dw $002A, $0016               ; $040A area, $1C main screen
  dw $0A60, $04B8               ; $E8/$E6 Y scroll, $E2/$E0 X scroll
  dw $0AB0, $0530               ; $20 Y, $22 X
  dw $002A, $0316               ; $8A area, $84 tilemap position
  dw $0ACF, $0537               ; $0618 / $061C camera triggers
  dw $0A00, $0B1E, $0400, $0500 ; $0600-$0606 camera bounds
  dw $0920, $0C00, $0300, $0600 ; $0610-$0616
  dw $2000, $043F               ; $0AA0-$0AA3 graphics bytes
  dw $0000                      ; $7EC168 (unused)
  dw $0000, $0000, $0000, $0000 ; $0624-$062A scroll offsets

Sprite_Pineapple_Draw:
{
  JSL   Sprite_PrepOamCoord : BCC .draw_on_screen
    SEC
    RTS
  .draw_on_screen
  JSL   Sprite_OAM_AllocateDeferToPlayer

  LDA.w SprFrame,         X : TAY        ;Animation Frame
  LDA   .start_index,     Y : STA $06

  PHX
  LDX   .nbr_of_tiles,    Y              ;amount of tiles -1
  LDY.b #$00
  .nextTile

  PHX                                    ; Save current Tile Index?

  TXA   : CLC : ADC $06                  ; Add Animation Index Offset

  PHA                                    ; Keep the value with animation index offset?

  ASL   A : TAX

  REP   #$20

  LDA $00 : CLC : ADC .x_offsets, X : STA ($90), Y
  AND.w #$0100 : STA $0E
  INY
  LDA $02 : CLC : ADC .y_offsets, X : STA ($90), Y
  CLC   : ADC #$0010 : CMP.w #$0100
  SEP   #$20
  BCC   .on_screen_y

  LDA.b #$F0 : STA ($90), Y              ;Put the sprite out of the way
  STA   $0E
  .on_screen_y

  PLX                                    ; Pullback Animation Index Offset (without the *2 not 16bit anymore)
  INY
  LDA .chr, X : STA ($90), Y
  INY
  LDA .properties, X : STA ($90), Y

  PHY

  TYA   : LSR #2 : TAY

  LDA .sizes, X : ORA $0F : STA ($92), Y ; store size in oam buffer

  PLY   : INY

  PLX   : DEX : BPL .nextTile

  PLX

  CLC
  RTS

  .start_index
  db $00
  .nbr_of_tiles
  db 0
  .x_offsets
  dw 0
  .y_offsets
  dw 0
  .chr
  db $EE
  .properties
  db $33
  .sizes
  db $02
}

Sprite_SwordShield_Draw:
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
  db $00
  .nbr_of_tiles
  db 3
  .x_offsets
  dw 0, 0, 8, 8
  .y_offsets
  dw 0, 8, 0, 8
  .chr
  db $EF, $FF, $EC, $FC
  .properties
  db $35, $35, $35, $35
  .sizes
  db $00, $00, $00, $00
}

Sprite_RockSirloin_Draw:
{
  JSL Sprite_PrepOamCoord : BCC .draw_on_screen
    SEC
    RTS
  .draw_on_screen
  JSL Sprite_OAM_AllocateDeferToPlayer

  LDA.w SprFrame, X : TAY ;Animation Frame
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
  db $00
  .nbr_of_tiles
  db 0
  .x_offsets
  dw 0
  .y_offsets
  dw 0
  .chr
  db $86
  .properties
  db $37
  .sizes
  db $02
}

; Draws the early Gust Jar pickup on SW $A4 using always-resident common OBJ
; Sheet 0x73 tile $0E (16x16 upright lidded jar) with Priority 3, Universal
; OAM Palette 1 (emerald/gold/cream, table 0 = $32). Zero spriteset dependency.
Sprite_GustJarPickup_Draw:
{
  JSL Sprite_PrepOamCoord : BCC .draw_on_screen
    SEC
    RTS
  .draw_on_screen
  JSL Sprite_OAM_AllocateDeferToPlayer

  LDA.w SprFrame, X : TAY
  LDA .start_index, Y : STA $06

  PHX
  LDX .nbr_of_tiles, Y
  LDY.b #$00
  .nextTile

  PHX
  TXA : CLC : ADC $06
  PHA
  ASL A : TAX

  REP #$20
  LDA $00 : CLC : ADC .x_offsets, X : STA ($90), Y
  AND.w #$0100 : STA $0E
  INY
  LDA $02 : CLC : ADC .y_offsets, X : STA ($90), Y
  CLC : ADC #$0010 : CMP.w #$0100
  SEP #$20
  BCC .on_screen_y

  LDA.b #$F0 : STA ($90), Y
  STA $0E
  .on_screen_y

  PLX
  INY
  LDA .chr, X : STA ($90), Y
  INY
  LDA .properties, X : STA ($90), Y

  PHY
  TYA : LSR #2 : TAY
  LDA .sizes, X : ORA $0F : STA ($92), Y
  PLY : INY

  PLX : DEX : BPL .nextTile
  PLX

  CLC
  RTS

  .start_index
  db $00
  .nbr_of_tiles
  db 0
  .x_offsets
  dw 0
  .y_offsets
  dw 0
  .chr
  db $0E
  .properties
  db $32
  .sizes
  db $02
}

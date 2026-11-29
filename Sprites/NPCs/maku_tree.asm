; =========================================================
; Maku Tree
;
; NARRATIVE ROLE: Central quest hub NPC who guides Link through the main
;   story. Gives dungeon guidance after Link returns from the Abyss
;   (beat 8).
;
; TERMINOLOGY: "Maku Tree" = MakuTree
;   - Kalyxo's great tree
;   - Provides dungeon map hints (MapIcon system)
;   - First NPC after the Abyss escape (sword warp to LW 0x2A)
;
; TRIGGER: Spawns at Maku Tree area (LW 0x2A) after intro sequence
;   - Plays Maku Song on entry if OOSPROG2 bit 2 is set
; Girl Maku (OW $5A): after the sword, her magic sends Link home to LW $2A
;   (decisions.org 2026-11-22; AbyssIntro_ReturnHome_Step in collectible.asm).
;
; STATES:
;   0: Handler - Check if met before, branch accordingly
;   1: MeetLink - First briefing, show message 0x20 and mark Mushroom Grotto
;   2: Legacy post-briefing state - resume through Handler
;   3: HasMetLink - Threshold-based reaction table via SelectReactionMessage
;
; MESSAGES:
;   0x20  - First meeting (introduces quest, dungeon guidance)
;   0x22  - Subsequent visits (0 crystals, vanilla revisit)
;   0x1C5 - 1+ crystals: calm encouragement
;   0x1C6 - 3+ crystals: senses deeper threat
;   0x1C7 - 5+ crystals: urgency rising
;   0x1CA - 7 crystals: endgame; sets !Story_PendantQuest (Shrine of Courage)
;   0x1C8/0x1C9 - used by impa_hints.asm (not Maku)
;   0x1CB - Village Elder post-D1 ranch hint (not Maku)
;   0x1BC - !MakuSeed_Message: Seed receipt at 8 essences (text approved
;     by scawful 2026-10-22)
;
; FLAGS WRITTEN:
;   MakuTreeQuest = 1 - Met Maku Tree
;   MakuTreeQuest |= !MakuTree_HasSeed - Maku Seed (once, 8 essences)
;   MapIcon = count+1 - Progressive marker reveal (via UpdateMapIcon)
;   $7EF3D6 |= 0x02 - OOSPROG bit 1 (Hall of Secrets flag)
;
; FLAGS READ:
;   MakuTreeQuest - Check if already met
;   OOSPROG2 bit 2 - Check if Kydrog encounter done (for music)
;
; DEPENDS ON:
;   - Core/progression.asm (SelectReactionMessage, UpdateMapIcon)
;
; RELATED:
;   - farore.asm (leads Link to Maku area)
;   - kydrog.asm (sets OOSPROG2 bit 2)
;   - Docs/Planning/Status/decisions.org (story rulings)
;
; QUEST REWARD:
;   Maku Seed after all eight essences
; =========================================================

!SPRID              = Sprite_MakuTree
!NbrTiles           = 00  ; Number of tiles used in a frame
!Harmless           = 01  ; 00 = Sprite is Harmful,  01 = Sprite is Harmless
!HVelocity          = 00  ; Is your sprite going super fast? put 01 if it is
!Health             = 0   ; Number of Health the sprite have
!Damage             = 0   ; (08 is a whole heart), 04 is half heart
!DeathAnimation     = 00  ; 00 = normal death, 01 = no death animation
!ImperviousAll      = 00  ; 00 = Can be attack, 01 = attack will clink on it
!SmallShadow        = 00  ; 01 = small shadow, 00 = no shadow
!Shadow             = 00  ; 00 = don't draw shadow, 01 = draw a shadow
!Palette            = 0   ; Unused in this template (can be 0 to 7)
!Hitbox             = $0D ; 00 to 31, can be viewed in sprite draw tool
!Persist            = 00  ; 01 = your sprite continue to live offscreen
!Statis             = 00  ; 00 = is sprite is alive?, (kill all enemies room)
!CollisionLayer     = 00  ; 01 = will check both layer for collision
!CanFall            = 00  ; 01 sprite can fall in hole, 01 = can't fall
!DeflectArrow       = 00  ; 01 = deflect arrows
!WaterSprite        = 00  ; 01 = can only walk shallow water
!Blockable          = 00  ; 01 = can be blocked by link's shield?
!Prize              = 0   ; 00-15 = the prize pack the sprite will drop from
!Sound              = 00  ; 01 = Play different sound when taking damage
!Interaction        = 00  ; ?? No documentation
!Statue             = 00  ; 01 = Sprite is statue
!DeflectProjectiles = 00  ; 01 = Sprite will deflect ALL projectiles
!ImperviousArrow    = 00  ; 01 = Impervious to arrows
!ImpervSwordHammer  = 00  ; 01 = Impervious to sword and hammer attacks
!Boss               = 00  ; 00 = normal sprite, 01 = sprite is a boss

; Maku Seed receipt (see MESSAGES above).
!MakuSeed_Message   = $01BC
!GirlMakuCount      = 27 ; pieces per pose in Data/girl_maku/poses.asm
; The body is BG tiles on $5A (sheet $F3); the sprite draws only the face.
!GirlMakuFaceCount  = 12

%Set_Sprite_Properties(Sprite_MakuTree_Prep, Sprite_MakuTree_Long)

Sprite_MakuTree_Long:
{
  PHB : PHK : PLB
  LDA.b $1B : BNE .old_tree
  LDA.b $8A : CMP.b #!GirlMakuArea : BNE .old_tree
    JSR GirlMaku_Draw
    JSL Sprite_CheckActive : BCC .SpriteIsNotActive
    JSR GirlMaku_Interact
    BRA .SpriteIsNotActive
  .old_tree
  JSL Sprite_CheckActive : BCC .SpriteIsNotActive
    JSR Sprite_MakuTree_Main
  .SpriteIsNotActive
  PLB
  RTL
}

Sprite_MakuTree_Prep:
{
  PHB : PHK : PLB
  LDA.b $1B : BNE .old_tree
  LDA.b $8A : CMP.b #!GirlMakuArea : BNE .old_tree
    LDA.b #($80|(!GirlMakuFaceCount-1)) : STA.w SprNbrOAM, X
    STZ.w SprMiscB, X
    STZ.w SprMiscE, X
    BRA .done
  .old_tree
  ; Play the Maku Song
  LDA.l OOSPROG2 : AND.b #$04 : BEQ +
    LDA.b #$03 : STA.w $012C
  +
  .done
  PLB
  RTL
}

PaletteFilter_StartBlindingWhite = $00EEF1
ApplyPaletteFilter = $00E914

; Girl Maku footprint, in pixels from her origin (SprX/SprY = bottom center
; between the roots). The 27-tile pose spans x -56..+56, y -64..+16; the
; roots reach x -50..+50 and the art ends at y +5. The test point is Link's
; body center x ($22+8) and feet y ($20+16). The vanilla barrier
; (Sprite_PlayerCantPassThrough) only blocks a fixed ~24 px box at the
; origin, so Link walked through her art and off the north edge of $50 (her first map).
!GirlMaku_BoxL    = -56
!GirlMaku_BoxR    = 56
!GirlMaku_BoxT    = -60
!GirlMaku_BoxB    = 8
; TalkPad 12: Link walking straight up stops at feet dy=+16 (root tiles block
; him), so the talk band must reach past BoxB+16. Push-out box is unchanged.
; TalkMaxX +16 excludes the right-hand stair doorway (Tile8 x34-35, dx=+16..+31)
; so pressing A at the stair step never opens Girl Maku dialogue.
!GirlMaku_TalkPad  = 12
!GirlMaku_TalkMaxX = 16
!GirlMaku_PushMax  = 4

GirlMaku_Interact:
{
  LDA.b $EE : CMP.w SprFloor, X : BNE .done
  ; SprMiscB != 0, or pending-after-talk (SprMiscE), runs the shared home warp.
  LDA.w SprMiscB, X : ORA.w SprMiscE, X : BEQ .idle
    JSR GirlMaku_ReturnHome
    RTS
  .idle
  JSR GirlMaku_LinkOffset
  JSR GirlMaku_BlockLink
  JSR GirlMaku_TryTalk
  .done
  RTS
}

; After msg $0233 closes, if Link still holds the Abyss lock (SavedWorld=$40)
; and has the sword, drive AbyssIntro_ReturnHome_Step (spin/flash -> Old Maku Grove $80).
; SprMiscE: 1 = wait for message close, 2 = FSM running (keeps Interact here
; while SprMiscB is still 0 during the spin wait).
GirlMaku_ReturnHome:
{
  LDA.w SprMiscE, X : CMP.b #$01 : BNE .step
    LDA.b $10 : CMP.b #$0E : BEQ .wait
    LDA.l SavedWorld : CMP.b #$40 : BNE .cancel
    LDA.l Sword : BEQ .cancel
      STZ.w SprMiscB, X
      LDA.b #$02 : STA.w SprMiscE, X
      BRA .step
    .cancel
    STZ.w SprMiscE, X
    .wait
    RTS
  .step
  JSL AbyssIntro_ReturnHome_Step
  RTS
}

; Out: $04 = Link x - SprX, $06 = Link y - SprY (16-bit, signed).
GirlMaku_LinkOffset:
{
  LDA.w SprXH, X : XBA : LDA.w SprX, X
  REP #$20
  STA.b $08
  LDA.b $22 : CLC : ADC.w #$0008 : SEC : SBC.b $08 : STA.b $04
  SEP #$20
  LDA.w SprYH, X : XBA : LDA.w SprY, X
  REP #$20
  STA.b $08
  LDA.b $20 : CLC : ADC.w #$0010 : SEC : SBC.b $08 : STA.b $06
  SEP #$20
  RTS
}

; Push Link out of the footprint through the drag offsets $0B7C/$0B7E.
; Link applies them next frame in Link_HandleVelocityAndSandDrag, before his
; tile collision, and updates $30/$31, so the camera follows and walls still
; hold. Sprite_Main clears both offsets every frame.
GirlMaku_BlockLink:
{
  REP #$20
  LDA.b $04 : SEC : SBC.w #((!GirlMaku_BoxL)&$FFFF)
  CMP.w #(!GirlMaku_BoxR-(!GirlMaku_BoxL)) : BCC .inside_x
  .outside
  SEP #$20
  RTS

  .inside_x
  LDA.b $06 : SEC : SBC.w #((!GirlMaku_BoxT)&$FFFF)
  CMP.w #(!GirlMaku_BoxB-(!GirlMaku_BoxT)) : BCS .outside

  ; Distance to each edge: $08 left, $0A right, $0C up, $0E down.
  LDA.b $04 : SEC : SBC.w #((!GirlMaku_BoxL)&$FFFF) : INC A : STA.b $08
  LDA.w #!GirlMaku_BoxR : SEC : SBC.b $04 : STA.b $0A
  LDA.b $06 : SEC : SBC.w #((!GirlMaku_BoxT)&$FFFF) : INC A : STA.b $0C
  LDA.w #!GirlMaku_BoxB : SEC : SBC.b $06 : STA.b $0E

  ; Y = nearest edge: 0 up, 1 down, 2 left, 3 right. $00 = its distance.
  LDY.b #$00 : LDA.b $0C : STA.b $00
  LDA.b $0E : CMP.b $00 : BCS .not_down
    STA.b $00 : LDY.b #$01
  .not_down
  LDA.b $08 : CMP.b $00 : BCS .not_left
    STA.b $00 : LDY.b #$02
  .not_left
  LDA.b $0A : CMP.b $00 : BCS .not_right
    STA.b $00 : LDY.b #$03
  .not_right

  LDA.b $00 : CMP.w #(!GirlMaku_PushMax+1) : BCC .clamped
    LDA.w #!GirlMaku_PushMax : STA.b $00
  .clamped

  ; Up and left push by a negative amount.
  TYA : AND.w #$0001 : BNE .positive
    LDA.w #$0000 : SEC : SBC.b $00 : STA.b $00
  .positive
  LDA.b $00
  CPY.b #$02 : BCS .horizontal
    CLC : ADC.w $0B7E : STA.w $0B7E
    BRA .pushed
  .horizontal
    CLC : ADC.w $0B7C : STA.w $0B7C
  .pushed
  SEP #$20
  JSL Link_CancelDash
  RTS
}

; Talk when A is pressed just outside the footprint. The vanilla solicited
; check uses the small !Hitbox at her origin, which Link can no longer reach.
; Placeholder msg $0233 (dialogue gated). With sword + Abyss lock, arm return.
GirlMaku_TryTalk:
{
  LDA.b $F6 : BPL .done
  LDA.w $0F10, X : BNE .done
  JSL CheckIfLinkIsBusy : BCS .done
  REP #$20
  LDA.b $04 : SEC : SBC.w #(((!GirlMaku_BoxL)-!GirlMaku_TalkPad)&$FFFF)
  CMP.w #(!GirlMaku_TalkMaxX-((!GirlMaku_BoxL)-!GirlMaku_TalkPad)) : BCS .far
  LDA.b $06 : SEC : SBC.w #(((!GirlMaku_BoxT)-!GirlMaku_TalkPad)&$FFFF)
  CMP.w #(!GirlMaku_BoxB-(!GirlMaku_BoxT)+!GirlMaku_TalkPad+!GirlMaku_TalkPad) : BCS .far
  SEP #$20
  %ShowUnconditionalMessage($0233)
  LDA.b #$40 : STA.w $0F10, X
  LDA.l SavedWorld : CMP.b #$40 : BNE .done
  LDA.l Sword : BEQ .done
    LDA.b #$01 : STA.w SprMiscE, X
  RTS
  .far
  SEP #$20
  .done
  RTS
}

GirlMaku_Draw:
{
  JSL Sprite_PrepOamCoord : BCC .visible
    RTS
  .visible
  JSR GirlMaku_SelectFace
  STA.w SprFrame, X : TAY
  LDA.w .frame_offsets, Y : STA.b $06 : STZ.b $07

  ; Sprite_TimersAndOAM already reserved the face allocation.
  PHX
  LDX.b #$00
  LDY.b #$00
  .next
    PHX
    LDA.w .face, X : TAX
    REP #$20
    LDA.b $00 : CLC : ADC.w .x, X : STA.b ($90), Y
    AND.w #$0100 : XBA : ORA.w #$0002 : STA.b $08
    INY
    LDA.b $02 : CLC : ADC.w .y, X : STA.b ($90), Y
    CLC : ADC.w #$000F : CMP.w #$00EF
    SEP #$20
    BCC .valid_y
      LDA.b #$F0 : STA.b ($90), Y
    .valid_y
    INY

    PHX
    TXA
    REP #$30
    AND.w #$00FF : CLC : ADC.b $06 : TAX
    LDA.w .oam, X : STA.b ($90), Y
    SEP #$30
    PLX

    PHY
    TYA : LSR #2 : TAY
    LDA.b $08 : STA.b ($92), Y
    PLY
    INY #2
    PLX : INX
    CPX.b #!GirlMakuFaceCount : BNE .next
  PLX
  RTS

  ; Pose piece index * 2 for the face pieces. The body pieces
  ; (0, 10, 11, 15-26) are BG tiles on the map.
  .face
  db 1*2, 2*2, 3*2, 4*2, 5*2, 6*2, 7*2, 8*2, 9*2, 12*2, 13*2, 14*2
  assert pc()-.face == !GirlMakuFaceCount, "Girl Maku face list size"

  incsrc "Data/girl_maku/poses.asm"
}

GirlMaku_SelectFace:
{
  LDA.b $10 : CMP.b #$0E : BNE .idle
  LDA.b $11 : CMP.b #$02 : BNE .idle
  LDA.w $1CF0 : CMP.b #$33 : BNE .idle
  LDA.w $1CF1 : CMP.b #$02 : BNE .idle
    LDA.b $1A : AND.b #$30 : LSR #4 : TAY
    LDA.w .greeting, Y
    RTS
  .idle
  LDA.b $1A : AND.b #$7F : CMP.b #$70 : BCC .neutral
  CMP.b #$78 : BCC .blink
  LDA.l Sword : BNE .blink
    LDA.b #$04  ; sigh; uses the strip reserved for Epona after the sword
    RTS
  .blink
    LDA.b #$02
    RTS
  .neutral
    LDA.b #$00
    RTS

  .greeting
  db $01, $03, $01, $02
}

Sprite_MakuTree_Main:
{
  JSL Sprite_PlayerCantPassThrough

  LDA.w SprAction, X
  JSL JumpTableLocal

  dw MakuTree_Handler
  dw MakuTree_MeetLink
  dw MakuTree_Handler         ; Old emulator states can resume here after the briefing.
  dw MakuTree_HasMetLink

  MakuTree_Handler:
  {
    ; Check the progress flags
    LDA.l MakuTreeQuest : AND.b #$01 : BNE .has_met_link
      %GotoAction(1)
      RTS
    .has_met_link
    %GotoAction(3)
    RTS
  }

  MakuTree_MeetLink:
  {
    JSR MakuTree_DistToPlayer : CMP #$28 : BCS .not_too_close
      %ShowUnconditionalMessage($20)
      LDA.b #$01 : STA.l MakuTreeQuest
      LDA.b #$01 : STA.l MapIcon ; Mushroom Grotto
      LDA.l $7EF3D6 : ORA.b #$02 : STA.l $7EF3D6
      %GotoAction(3)
    .not_too_close
    RTS
  }

  MakuTree_HasMetLink:
  {
    ; Threshold-based reaction using crystal count.
    ; SelectReactionMessage walks MakuTreeReactionTable (descending
    ; thresholds) and returns A/Y pre-loaded for the message JSL.
    ; UpdateMapIcon sets MapIcon = crystal_count + 1 (progressive
    ; marker reveal, not "go here next").
    ; Clobbers $00-$02 (table pointer), $04 (temp) — safe in sprite context.

    ; All 8 essences and no Seed yet: grant the Maku Seed once.
    LDA.l Crystals : CMP.b #$FF : BNE .reaction
      LDA.l MakuTreeQuest : AND.b #!MakuTree_HasSeed : BNE .reaction
        %ShowSolicitedMessage(!MakuSeed_Message) : BCC .no_talk
        LDA.l MakuTreeQuest : ORA.b #!MakuTree_HasSeed : STA.l MakuTreeQuest
        BRA .talked_common
    .reaction

    ; Set up 24-bit pointer to reaction table
    REP #$20
    LDA.w #MakuTreeReactionTable : STA $00
    SEP #$20
    LDA.b #MakuTreeReactionTable>>16 : STA $02

    ; Select message by crystal count threshold
    JSL SelectReactionMessage
    JSL Sprite_ShowSolicitedMessageIfPlayerFacing
    BCC .no_talk
    ; 7-crystal endgame ($01CA): open pendant / Shrine of Courage guidance.
    ; Read $1CF0/$1CF1 directly because Sprite_ShowSolicitedMessageIfPlayerFacing
    ; calls Sprite_SetupHitBox (!Hitbox = $0D), which clobbers DP $04-$09.
    LDA.w $1CF0 : CMP.b #$CA : BNE .talked_common
    LDA.w $1CF1 : CMP.b #$01 : BNE .talked_common
      LDA.l OOSPROG : ORA.b #!Story_PendantQuest : STA.l OOSPROG

    .talked_common
    JSL UpdateMapIcon
    LDA.l $7EF3D6 : ORA.b #$02 : STA.l $7EF3D6

    .no_talk
    RTS
  }

  ; Descending thresholds, sentinel-terminated.
  ; Format: db threshold : dw message_id
  ; First entry where crystal_count >= threshold wins.
  MakuTreeReactionTable:
    db $07 : dw $01CA  ; 7 crystals → endgame (Shrine of Courage latch)
    db $05 : dw $01C7  ; 5+ → urgency
    db $03 : dw $01C6  ; 3+ → mid-game
    db $01 : dw $01C5  ; 1+ → early
    db $00 : dw $0022  ; 0  → vanilla revisit
}

; 16-bit clamped Manhattan distance: A = min($FF, |SprX16 - POSX16| + |SprY16 - POSY16|).
MakuTree_DistToPlayer:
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

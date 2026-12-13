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
!Damage             = 0   ; Bump damage class 0-9 ($06F427; harmless sprite)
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

; Maku Seed receipt (see MESSAGES above) + Wave 2 Old/Reborn Maku placeholders.
; Named placeholder constants default to existing safe IDs (zero unapproved prose).
!MakuSeed_Message          = $01BC
!OldMaku_MsgFallenDormant  = $02A8 ; approved Act III fallen-dormant prose (scawful 2026-12-07)
!OldMaku_MsgDyingBreathSeed = $02A9 ; approved Act III State 3 dying-breath 8-Essence Maku Seed
!OldMaku_MsgRebornPeace    = $02AA ; approved Act III Reborn Maku peacetime prose
!GirlMakuCount            = 27 ; pieces per pose in Data/girl_maku/poses.asm
; The body is BG tiles on $5A (sheet $F3); the sprite draws only the face.
!GirlMakuFaceCount  = 12

; Old Maku Tree SW $80 presentation: smooth camera pan to face + sealed mouth before $20.
; GladeCameraTargetY ($7E02B9) holds target_y_cam / 2; $1A -> $0034 (52px) frames
; Maku's crown, eyes, nose, and upper mouth cleanly above the bottom [W:02] box.
!MakuCameraTargetY  = $1A
!MakuMouth_OffTL    = $058E ; SW $80 (7,11)
!MakuMouth_OffTR    = $0590 ; SW $80 (8,11)
!MakuMouth_OffBL    = $060E ; SW $80 (7,12)
!MakuMouth_OffBR    = $0610 ; SW $80 (8,12)
!MakuMouth_ClosedTL = $0C02 ; solid vertical bark
!MakuMouth_ClosedTR = $0C00 ; solid vertical bark
!MakuMouth_ClosedBL = $0C03 ; solid trunk-to-root base (left)
!MakuMouth_ClosedBR = $0C07 ; solid trunk-to-root base (right)
!MakuOverlay_Mouth  = $06   ; $04C6 = 6 -> MakuTree_MouthOpenAnimation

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
  ; Clear Old Maku transient dialogue/pan scratch bytes
  STZ.w SprMiscA, X
  STZ.w SprMiscB, X
  STZ.w SprMiscC, X
  STZ.w SprMiscD, X
  STZ.w SprMiscE, X
  ; SW $80 Old/Reborn Maku state & music selection (Bank $6A; keeps $5A Girl Maku untouched)
  JSL MakuTree_PrepSw80State
  ; Seal mouth doorway on SW $80 until first briefing $20 opens it
  LDA.b $1B : BNE .done
  LDA.b $8A : CMP.b #$80 : BNE .done
    JSR MakuTree_EnsureMouthSealed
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

; Girl Maku ($5A) message slots:
;   $0233: post-Abyss / revisit greeting
;   $028A: Abyss stranded (SavedWorld=$40, MoonPearl=0) -> point to right-root stairs ($014C)
;   $028B: Abyss stranded (SavedWorld=$40, MoonPearl!=0, Sword=0) -> point to Forest of Dreams ($58)
;   $023D: post-Sword Abyss return ("The eight Essences keep the Abyss sealed. Their light is fading.")
!GirlMaku_MsgIntro          = $0233
!GirlMaku_MsgNeedPearl      = $028A
!GirlMaku_MsgNeedSword      = $028B
!GirlMaku_MsgReturnEssences = $023D
!OldMaku_MsgFirstBriefing   = $023E

; Talk when A is pressed just outside the footprint. The vanilla solicited
; check uses the small !Hitbox at her origin, which Link can no longer reach.
; While stranded in the Abyss (SavedWorld=$40):
;   - Sword != 0: post-Sword Essence message + arm GirlMaku_ReturnHome
;   - MoonPearl == 0: direct Link to the stairs by her right root ($014C)
;   - MoonPearl != 0: direct Link to the Forest of Dreams ($58) for his blade
; Otherwise (revisits after returning home): show standard greeting ($0233).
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
  LDA.l SavedWorld : CMP.b #$40 : BNE .intro_msg
  LDA.l Sword : BEQ .stranded_no_sword
    %ShowUnconditionalMessage(!GirlMaku_MsgReturnEssences)
    LDA.b #$40 : STA.w $0F10, X
    LDA.b #$01 : STA.w SprMiscE, X
    RTS
  .stranded_no_sword
  LDA.l MoonPearl : BNE .stranded_need_sword
    %ShowUnconditionalMessage(!GirlMaku_MsgNeedPearl)
    LDA.b #$40 : STA.w $0F10, X
    RTS
  .stranded_need_sword
    %ShowUnconditionalMessage(!GirlMaku_MsgNeedSword)
    LDA.b #$40 : STA.w $0F10, X
    RTS
  .intro_msg
  %ShowUnconditionalMessage(!GirlMaku_MsgIntro)
  LDA.b #$40 : STA.w $0F10, X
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
  LDA.w $1CF0 : CMP.b #(!GirlMaku_MsgIntro&$FF) : BNE .chk_return_msg
  LDA.w $1CF1 : CMP.b #((!GirlMaku_MsgIntro>>8)&$FF) : BEQ .animate_talk
  .chk_return_msg
  LDA.w $1CF0 : CMP.b #(!GirlMaku_MsgReturnEssences&$FF) : BNE .idle
  LDA.w $1CF1 : CMP.b #((!GirlMaku_MsgReturnEssences>>8)&$FF) : BNE .idle
  .animate_talk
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
  ; On SW $80, Maku's trunk, roots, and sealed mouth are solid BG tiles; calling
  ; Sprite_PlayerCantPassThrough with !Hitbox=$0D at (96,192) creates an invisible
  ; barrier across x=96..128, y=192..232 blocking Link from entering the open mouth.
  LDA.b $1B : BNE .solid_sprite
  LDA.b $8A : CMP.b #$80 : BEQ .skip_solid
  .solid_sprite
    JSL Sprite_PlayerCantPassThrough
  .skip_solid

  LDA.w SprAction, X
  JSL JumpTableLocal

  dw MakuTree_Handler
  dw MakuTree_MeetLink
  dw MakuTree_Handler         ; Old emulator states can resume here after the briefing.
  dw MakuTree_HasMetLink
  dw MakuTree_PanToFace
  dw MakuTree_AfterDialogue
  dw MakuTree_WaitMouthOpen
  dw MakuTree_PanBackToLink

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
    LDA.b $1B : BNE .skip_seal
    LDA.b $8A : CMP.b #$80 : BNE .skip_seal
      JSR MakuTree_EnsureMouthSealed
    .skip_seal
    ; Do not interrupt active cutscene locks (e.g. Kydrog ambush) or overlays
    LDA.w $02E4 : ORA.w $04C6 : BNE .not_too_close
    JSR MakuTree_DistToPlayer : CMP.b #$34 : BCS .not_too_close
      LDA.b $1B : BNE .direct_briefing
      LDA.b $8A : CMP.b #$80 : BNE .direct_briefing
        LDA.b #(!OldMaku_MsgFirstBriefing&$FF) : STA.w SprMiscA, X
        LDA.b #(!OldMaku_MsgFirstBriefing>>8) : STA.w SprMiscB, X
        LDA.b #$01 : STA.w SprMiscD, X ; arm mouth-open overlay after briefing closes
        JSR MakuTree_StartCameraPanUp
        RTS
      .direct_briefing
      %ShowUnconditionalMessage(!OldMaku_MsgFirstBriefing)
      LDA.b #$01 : STA.l MakuTreeQuest
      LDA.b #$01 : STA.l MapIcon ; Mushroom Grotto
      LDA.l $7EF3D6 : ORA.b #$02 : STA.l $7EF3D6
      %GotoAction(3)
    .not_too_close
    RTS
  }

  MakuTree_HasMetLink:
  {
    ; On SW $80 outdoors, pan smoothly up to Maku's face before displaying the
    ; dialogue box, then pan smoothly back to Link when the box closes.
    LDA.b $1B : BNE .go_legacy
    LDA.b $8A : CMP.b #$80 : BEQ .sw80_talk
    .go_legacy
    JMP .legacy_talk

    .sw80_talk
    ; --- SW $80 smooth camera-pan talk path ---
    LDA.b $F6 : BPL .sw80_no_talk
    LDA.w $02E4 : ORA.w $04C6 : BNE .sw80_no_talk
    JSL CheckIfLinkIsBusy : BCS .sw80_no_talk
    LDA.b $2F : BNE .sw80_no_talk ; Link must face north toward Maku Tree
    JSR MakuTree_DistToPlayer : CMP.b #$34 : BCS .sw80_no_talk

    ; Select message: Peacetime Reborn / Fallen Dying-Breath Seed (Q5 Opt A) / normal
    JSL MakuTree_SelectSw80StateMessage
    BCS .sw80_commit
    ; Normal alive path: Maku Seed at 8 essences once, else crystal reaction table
    LDA.l Crystals : CMP.b #$FF : BNE .sw80_reaction
      LDA.l MakuTreeQuest : AND.b #!MakuTree_HasSeed : BNE .sw80_reaction
        LDA.l MakuTreeQuest : ORA.b #!MakuTree_HasSeed : STA.l MakuTreeQuest
        LDA.b #(!MakuSeed_Message&$FF)
        LDY.b #(!MakuSeed_Message>>8)
        BRA .sw80_commit
    .sw80_reaction
    REP #$20
    LDA.w #MakuTreeReactionTable : STA.b $00
    SEP #$20
    LDA.b #MakuTreeReactionTable>>16 : STA.b $02
    JSL SelectReactionMessage
    CMP.b #$CA : BNE .sw80_commit
    CPY.b #$01 : BNE .sw80_commit
      PHA
      LDA.l OOSPROG : ORA.b #!Story_PendantQuest : STA.l OOSPROG
      PLA
    .sw80_commit
    STA.w SprMiscA, X
    TYA : STA.w SprMiscB, X
    STZ.w SprMiscD, X ; revisit: do not replay mouth-open overlay
    JSL UpdateMapIcon
    LDA.l $7EF3D6 : ORA.b #$02 : STA.l $7EF3D6
    JSR MakuTree_StartCameraPanUp
    .sw80_no_talk
    RTS

    .legacy_talk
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

  ; Action 4: Wait for smooth vertical camera pan to reach Maku's face, then open dialogue.
  MakuTree_PanToFace:
  {
    LDA.w SprTimerA, X : BEQ .arrived
    REP #$20
    LDA.b $E8
    CMP.w #(!MakuCameraTargetY*2) : BEQ .arrived16
    CMP.w $0600 : BEQ .arrived16
    SEP #$20
    RTS
  .arrived16
    SEP #$20
  .arrived
    LDA.w SprMiscA, X
    LDY.w SprMiscB, X
    JSL Sprite_ShowMessageUnconditional
    %GotoAction(5)
    RTS
  }

  ; Action 5: Runs on first Module $09 frame after dialogue box closes.
  ; First briefing ($20, SprMiscD != 0) launches the mouth-open overlay ($04C6 = 6);
  ; revisits ease the camera straight back down to Link.
  MakuTree_AfterDialogue:
  {
    LDA.b $10 : CMP.b #$0E : BEQ .still_open
    LDA.w SprMiscD, X : BEQ .revisit_done
      STZ.w SprMiscD, X
      LDA.l MakuTreeQuest : ORA.b #$01 : STA.l MakuTreeQuest
      LDA.b #$01 : STA.l MapIcon ; Mushroom Grotto
      LDA.l $7EF3D6 : ORA.b #$02 : STA.l $7EF3D6
      STZ.b $B0
      STZ.b $C8
      LDA.b #!MakuOverlay_Mouth : STA.w $04C6
      %GotoAction(6)
      RTS
    .revisit_done
    JSR MakuTree_StartCameraPanDown
    .still_open
    RTS
  }

  ; Action 6: Hold until MakuTree_MouthOpenAnimation ($04C6 = 6) finishes.
  MakuTree_WaitMouthOpen:
  {
    LDA.w $04C6 : BNE .wait
      JSR MakuTree_StartCameraPanDown
    .wait
    RTS
  }

  ; Action 7: Ease camera smoothly back to Link's pre-talk $E8, then unlock control.
  MakuTree_PanBackToLink:
  {
    LDA.w SprTimerA, X : BEQ .done
    LDA.w SprMiscC, X
    REP #$20
    AND.w #$00FF : ASL A : STA.b $00
    LDA.b $E8
    CMP.b $00 : BEQ .done16
    CMP.w $0602 : BEQ .done16
    SEP #$20
    RTS
  .done16
    SEP #$20
  .done
    LDA.b #$00 : STA.l GladeCameraTargetY
    STZ.w $02E4
    STZ.w $0FFC
    %GotoAction(3)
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

; Start smooth upward camera pan to Maku's face on SW $80.
; Saves return target ($E8 >> 1, clamped >= 1) in SprMiscC, X and locks Link.
MakuTree_StartCameraPanUp:
{
  REP #$20
  LDA.b $E8 : LSR A
  SEP #$20
  BNE +
    LDA.b #$01
  +
  STA.w SprMiscC, X
  LDA.b #$01 : STA.w $02E4 : STA.w $0FFC
  STZ.b $2F ; face Link north toward Maku Tree
  LDA.b #!MakuCameraTargetY : STA.l GladeCameraTargetY
  LDA.b #$40 : STA.w SprTimerA, X
  %GotoAction(4)
  RTS
}

; Start smooth return camera pan back to Link's saved SprMiscC, X target.
MakuTree_StartCameraPanDown:
{
  LDA.b #$01 : STA.w $02E4 : STA.w $0FFC
  LDA.w SprMiscC, X : BNE +
    LDA.b #$38 ; fallback $0070 if saved camera was unset
    STA.w SprMiscC, X
  +
  STA.l GladeCameraTargetY
  LDA.b #$40 : STA.w SprTimerA, X
  %GotoAction(7)
  RTS
}

; Keep SW $80 Maku mouth doorway sealed with solid bark until first briefing $20
; completes (MakuTreeQuest bit 0 == 0 and OWFLG80/$7EF300 bit $20 == 0).
; Preserves X (sprite slot) and M/X=8.
MakuTree_EnsureMouthSealed:
{
  LDA.l MakuTreeQuest : AND.b #$01 : BNE .open
  LDA.l $7EF300 : AND.b #$20 : BNE .open
  LDA.w $04C6 : BNE .open ; do not re-seal while mouth-open overlay is running
  REP #$20
  LDA.l $7E2000+!MakuMouth_OffTL : CMP.w #!MakuMouth_ClosedTL : BNE .seal
  LDA.l $7E2000+!MakuMouth_OffTR : CMP.w #!MakuMouth_ClosedTR : BNE .seal
  LDA.l $7E2000+!MakuMouth_OffBL : CMP.w #!MakuMouth_ClosedBL : BNE .seal
  LDA.l $7E2000+!MakuMouth_OffBR : CMP.w #!MakuMouth_ClosedBR : BNE .seal
  SEP #$20
.open
  RTS
.seal
  SEP #$20
  LDA.b $14 : BNE .open ; wait until active VRAM stripe upload finishes
  PHX
  REP #$30
  LDA.w #!MakuMouth_ClosedTL : LDX.w #!MakuMouth_OffTL : JSL Overworld_DrawMap16_Persist
  LDA.w #!MakuMouth_ClosedTR : LDX.w #!MakuMouth_OffTR : JSL Overworld_DrawMap16_Persist
  LDA.w #!MakuMouth_ClosedBL : LDX.w #!MakuMouth_OffBL : JSL Overworld_DrawMap16_Persist
  LDA.w #!MakuMouth_ClosedBR : LDX.w #!MakuMouth_OffBR : JSL Overworld_DrawMap16_Persist
  SEP #$30
  INC.b $14
  PLX
  RTS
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

; =========================================================
; Old Maku Death / Dying-Breath Seed (Q5 Opt A) & Reborn Maku Peacetime
; Hosted in Bank $6A ($6A9500..$6A95DF) to preserve Bank $30 headroom.
; Invariant: OW $5A Girl Maku dispatches BEFORE Old Maku and NEVER calls these.
; =========================================================
pushpc
org $6A9500 ; @manifest-org-bank=$6A

; Query Old Maku's current lifecycle state on SW $80 (never applies to $5A Girl Maku).
; Exit: A = 0 (Alive/normal), 1 (Fallen/dormant-Seed, Crystals < $FF),
;           2 (Reborn Maku peacetime, !MakuTree_GameCleared set),
;           3 (Dying-breath spirit awakening, !MakuTree_OldMakuDead & Crystals == $FF).
; Preserves X, Y, DBR.
MakuTree_GetOldMakuState:
{
  LDA.l MakuTreeQuest
  BIT.b #!MakuTree_GameCleared : BNE .reborn
  BIT.b #!MakuTree_OldMakuDead : BEQ .alive
    LDA.l Crystals : CMP.b #$FF : BEQ .dying_seed
      LDA.b #$01                        ; Fallen / dormant-Seed state
      RTL
  .dying_seed
    LDA.b #$03                          ; Dying-breath 8-Essence Seed awakening
    RTL
  .reborn
  LDA.b #$02                            ; Reborn Maku peacetime state
  RTL
  .alive
  LDA.b #$00                            ; Normal alive Old Maku
  RTL
}

; Prep SW $80 Old/Reborn Maku music & SprMiscE state tag (0=alive, 1=fallen, 2=reborn, 3=dying-seed).
; Also auto-arms !MakuTree_OldMakuDead on post-D7 (GameState >= 3) entry when Siege is active,
; Master Sword is held, LW Keep ($012C) Ganondorf is defeated (GanondorfKeepBossSram bit 3), or 8 Essences held.
; Entry/Exit: M=8, X=8, X preserved, DBR preserved.
MakuTree_PrepSw80State:
{
  PHB
  LDA.b #$7E : PHA : PLB
  LDA.l MakuTreeQuest
  BIT.b #(!MakuTree_GameCleared|!MakuTree_OldMakuDead) : BNE .state_ready
  LDA.l GameState : CMP.b #!GameState_FaroreRescued : BCC .state_ready
    LDA.l MakuTreeQuest : BIT.b #!MakuTree_SiegeActive : BNE .arm_fallen
    LDA.l Sword : CMP.b #$02 : BCS .arm_fallen
    LDA.l Crystals : CMP.b #$FF : BEQ .arm_fallen
    LDA.l GanondorfKeepBossSram : BIT.b #!GanondorfKeep_Won : BEQ .state_ready
  .arm_fallen
    LDA.l MakuTreeQuest : ORA.b #!MakuTree_OldMakuDead : STA.l MakuTreeQuest
  .state_ready
  JSL MakuTree_GetOldMakuState
  STA.w SprMiscE, X
  CMP.b #$02 : BEQ .play_maku_song      ; Reborn Maku peacetime: peaceful Maku Song
  CMP.b #$03 : BEQ .play_maku_song      ; Dying-breath awakening: Maku Song
  CMP.b #$01 : BEQ .somber_silence      ; Fallen/dormant (< 8 Essences): silence cheerful theme
    ; Normal alive state: preserve legacy OOSPROG2 bit 2 music gate
    LDA.l OOSPROG2 : AND.b #$04 : BEQ .done
  .play_maku_song
    LDA.b #$03 : STA.w $012C
    BRA .done
  .somber_silence
    LDA.b #$F1 : STA.w $012C            ; fade out music for fallen Old Maku
  .done
  PLB
  RTL
}

; Select SW $80 dialogue for Reborn Peacetime or Old Maku Fallen/Dying-Breath states.
; Entry: M=8, X=8, X = sprite slot.
; Exit:  C=1 -> handled (A = msg_lo, Y = msg_hi); C=0 -> fall through to normal MakuTreeReactionTable.
; Preserves X and DBR.
MakuTree_SelectSw80StateMessage:
{
  PHB
  LDA.b #$7E : PHA : PLB
  JSL MakuTree_GetOldMakuState
  STA.w SprMiscE, X
  BEQ .fallthrough                      ; 0 = Alive -> normal reaction / Seed flow
  CMP.b #$02 : BEQ .reborn_peace
  CMP.b #$03 : BEQ .dying_breath_seed

  ; State 1: Fallen / dormant-Seed (Crystals < $FF)
  .fallen_dormant
  LDA.b #(!OldMaku_MsgFallenDormant&$FF)
  LDY.b #(!OldMaku_MsgFallenDormant>>8)
  PLB
  SEC
  RTL

  ; State 3: Q5 Opt A Dying-Breath Spirit awakens at 8 Essences ($FF) to grant Maku Seed once!
  .dying_breath_seed
  LDA.l MakuTreeQuest : AND.b #!MakuTree_HasSeed : BNE .fallen_dormant
    LDA.l MakuTreeQuest : ORA.b #!MakuTree_HasSeed : STA.l MakuTreeQuest
    LDA.b #(!OldMaku_MsgDyingBreathSeed&$FF)
    LDY.b #(!OldMaku_MsgDyingBreathSeed>>8)
    PLB
    SEC
    RTL

  ; State 2: Peacetime Reborn Maku (!MakuTree_GameCleared set)
  .reborn_peace
  LDA.b #(!OldMaku_MsgRebornPeace&$FF)
  LDY.b #(!OldMaku_MsgRebornPeace>>8)
  PLB
  SEC
  RTL

  .fallthrough
  PLB
  CLC
  RTL
}

assert pc() <= $6A95E0, "MakuTree Old/Reborn state logic exceeded Bank $6A slice ($6A9500..$6A95DF)"
pullpc
